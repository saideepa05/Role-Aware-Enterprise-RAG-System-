"""
Monitoring & Observability Utilities
─────────────────────────────────────
Loads audit_log.jsonl, computes KPI metrics, and detects threshold alerts.
Used by the Monitoring tab in app.py — no Streamlit dependency here so this
module can also be used in CLI scripts or future API endpoints.
"""

import json
import os
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

AUDIT_LOG = Path(__file__).parent / "audit_log.jsonl"

# ── Alert thresholds ──────────────────────────────────────────────────────────
P95_LATENCY_WARN_MS     = 5_000
P95_LATENCY_CRITICAL_MS = 10_000
ERROR_RATE_WARN_PCT     = 0.10   # 10 %
COST_WARN_USD           = 0.50   # $ 0.50 total

# ── OpenAI gpt-4o-mini pricing (USD / token) ─────────────────────────────────
# Kept here so the table is auditable in one place.
PRICE_INPUT_PER_TOKEN  = 0.150 / 1_000_000   # $0.150 / 1M
PRICE_OUTPUT_PER_TOKEN = 0.600 / 1_000_000   # $0.600 / 1M


# ── Data loading ──────────────────────────────────────────────────────────────

def load_audit_logs() -> pd.DataFrame:
    """
    Parse audit_log.jsonl into a tidy DataFrame.
    Returns an empty DataFrame if the file does not exist or has no valid rows.
    Missing columns are filled with sensible defaults so callers don't need
    to null-check every field.
    """
    if not AUDIT_LOG.exists():
        return pd.DataFrame()

    rows: list[dict] = []
    with open(AUDIT_LOG, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)

    # Timestamps
    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")

    # Numeric fields — coerce and zero-fill
    for col in [
        "latency_ms", "docs_retrieved",
        "prompt_tokens", "completion_tokens", "total_tokens",
        "estimated_cost_usd",
    ]:
        if col not in df.columns:
            df[col] = 0.0
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    # String fields — empty-string fill
    for col in [
        "user_name", "user_id", "role", "department",
        "routed_to", "query_complexity", "question", "answer",
        "confidence", "error",
    ]:
        if col not in df.columns:
            df[col] = ""
        else:
            df[col] = df[col].fillna("")

    # Derive status
    df["status"] = df["error"].apply(lambda e: "error" if e else "success")

    # Sort by time ascending
    if "timestamp" in df.columns:
        df = df.sort_values("timestamp", ascending=True).reset_index(drop=True)

    return df


# ── Metrics ───────────────────────────────────────────────────────────────────

def compute_metrics(df: pd.DataFrame) -> Dict[str, Any]:
    """Compute a flat dict of KPI summary statistics from the audit log."""
    empty: Dict[str, Any] = dict(
        total_queries=0,
        total_cost_usd=0.0,
        avg_cost_usd=0.0,
        avg_latency_ms=0,
        p50_latency_ms=0,
        p95_latency_ms=0,
        p99_latency_ms=0,
        error_rate=0.0,
        success_count=0,
        error_count=0,
        total_tokens=0,
        total_prompt_tokens=0,
        total_completion_tokens=0,
        avg_tokens_per_query=0,
    )
    if df.empty:
        return empty

    success_df = df[df["status"] == "success"]
    error_df   = df[df["status"] == "error"]

    return dict(
        total_queries          = len(df),
        total_cost_usd         = round(float(df["estimated_cost_usd"].sum()), 6),
        avg_cost_usd           = round(float(df["estimated_cost_usd"].mean()), 7),
        avg_latency_ms         = int(df["latency_ms"].mean()),
        p50_latency_ms         = int(df["latency_ms"].quantile(0.50)),
        p95_latency_ms         = int(df["latency_ms"].quantile(0.95)),
        p99_latency_ms         = int(df["latency_ms"].quantile(0.99)),
        error_rate             = round(len(error_df) / len(df), 4),
        success_count          = len(success_df),
        error_count            = len(error_df),
        total_tokens           = int(df["total_tokens"].sum()),
        total_prompt_tokens    = int(df["prompt_tokens"].sum()),
        total_completion_tokens= int(df["completion_tokens"].sum()),
        avg_tokens_per_query   = int(df["total_tokens"].mean()),
    )


# ── Alert detection ───────────────────────────────────────────────────────────

def detect_alerts(
    df: pd.DataFrame, metrics: Dict[str, Any]
) -> List[Dict[str, str]]:
    """
    Return a list of alert dicts: {level, icon, title, message}.
    Levels: "critical" | "warning" | "info"
    """
    alerts: List[Dict[str, str]] = []

    if df.empty:
        return alerts

    # ── Latency ───────────────────────────────────────────────────────────────
    p95 = metrics.get("p95_latency_ms", 0)
    if p95 >= P95_LATENCY_CRITICAL_MS:
        alerts.append(dict(
            level="critical", icon="🔴",
            title="Critical Latency",
            message=(
                f"p95 latency = **{p95:,} ms** exceeds critical threshold "
                f"({P95_LATENCY_CRITICAL_MS:,} ms). "
                "Check vector store index size and API rate limits."
            ),
        ))
    elif p95 >= P95_LATENCY_WARN_MS:
        alerts.append(dict(
            level="warning", icon="🟡",
            title="High Latency",
            message=(
                f"p95 latency = **{p95:,} ms** exceeds warning threshold "
                f"({P95_LATENCY_WARN_MS:,} ms)."
            ),
        ))

    # ── Error rate ────────────────────────────────────────────────────────────
    err_rate = metrics.get("error_rate", 0)
    if err_rate >= ERROR_RATE_WARN_PCT and metrics["total_queries"] >= 5:
        alerts.append(dict(
            level="warning", icon="🟡",
            title="High Error Rate",
            message=(
                f"**{err_rate:.1%}** of queries returned errors "
                f"({metrics['error_count']} / {metrics['total_queries']})."
            ),
        ))

    # ── Cost ──────────────────────────────────────────────────────────────────
    cost = metrics.get("total_cost_usd", 0)
    if cost >= COST_WARN_USD:
        alerts.append(dict(
            level="info", icon="💰",
            title="Spend Notice",
            message=(
                f"Total logged spend: **${cost:.4f}** "
                f"(notice threshold: ${COST_WARN_USD})."
            ),
        ))

    # ── Recent error spike ────────────────────────────────────────────────────
    recent = df.tail(10)
    recent_errors = (recent["status"] == "error").sum()
    if recent_errors >= 3:
        alerts.append(dict(
            level="warning", icon="⚠️",
            title="Recent Error Spike",
            message=(
                f"**{recent_errors} errors** in the last 10 queries. "
                "May indicate an API or configuration problem."
            ),
        ))

    return alerts
