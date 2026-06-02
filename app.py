import os
import sys
import json
import time
import datetime
import logging
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from langchain_community.callbacks import get_openai_callback

# pyrefly: ignore [missing-import]
from graph import app as rag_app, SENTINEL_PENDING
# pyrefly: ignore [missing-import]
import approval_queue as aq
# pyrefly: ignore [missing-import]
from evaluator import evaluate_question, PASS_FAITHFULNESS, PASS_JUDGE_SCORE
# pyrefly: ignore [missing-import]
from monitor import (
    load_audit_logs, compute_metrics, detect_alerts,
    P95_LATENCY_WARN_MS, P95_LATENCY_CRITICAL_MS,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

DATA_DIR  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
AUDIT_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audit_log.jsonl")

st.set_page_config(
    page_title="Enterprise RAG Intelligence",
    layout="wide",
    page_icon="🏢",
)

# ── LangSmith detection ───────────────────────────────────────────────────────
_LS_ENABLED = (
    os.getenv("LANGCHAIN_TRACING_V2", "false").lower() == "true"
    and bool(os.getenv("LANGCHAIN_API_KEY"))
)
_LS_PROJECT = os.getenv("LANGCHAIN_PROJECT", "default")

# ── Styles ────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
    .role-badge {
        display: inline-block; padding: 3px 10px; border-radius: 12px;
        font-size: 0.8em; font-weight: 600;
        background: #1e3a5f; color: #7eb8f7; margin-left: 8px;
    }
    .agent-badge {
        display: inline-block; padding: 3px 10px; border-radius: 12px;
        font-size: 0.78em; font-weight: 700;
        background: #1a3a2a; color: #66BB6A; margin-right: 6px;
    }
    .complexity-badge {
        display: inline-block; padding: 3px 10px; border-radius: 12px;
        font-size: 0.78em; font-weight: 600;
        background: #2a2a3a; color: #9575CD;
    }
    .cost-badge {
        display: inline-block; padding: 2px 8px; border-radius: 10px;
        font-size: 0.75em; background: #2a2a1a; color: #FFC107;
    }
    .trace-box {
        background: rgba(30,30,30,0.5); border-left: 3px solid #4CAF50;
        padding: 8px 12px; border-radius: 4px;
        font-family: monospace; font-size: 0.82em;
    }
    .approval-card {
        background: rgba(255,152,0,0.1); border: 1px solid #FF9800;
        border-radius: 10px; padding: 18px 22px; margin: 10px 0;
    }
    .subq-item {
        background: rgba(100,100,200,0.08); border-left: 3px solid #7986CB;
        padding: 6px 12px; border-radius: 4px; margin: 4px 0; font-size: 0.9em;
    }
    .alert-critical { border-left: 4px solid #f44336; padding-left: 10px; }
    .alert-warning  { border-left: 4px solid #FF9800; padding-left: 10px; }
</style>
""", unsafe_allow_html=True)

ROLE_COLORS = {
    "hr": "🟢", "finance": "🔵", "engineering": "🟠",
    "exec": "🟣", "sales": "🔴",
}
AGENT_ICONS = {
    "hr": "👥", "finance": "💰", "engineering": "⚙️",
    "exec": "🎯", "sales": "📋",
}


# ── Data helpers ──────────────────────────────────────────────────────────────
@st.cache_data
def _load_users() -> dict:
    with open(os.path.join(DATA_DIR, "users.json"), "r") as f:
        return json.load(f)

@st.cache_data
def _load_benchmark_questions() -> list:
    with open(os.path.join(DATA_DIR, "benchmark_questions.json"), "r") as f:
        return json.load(f)

def write_audit_log(entry: dict) -> None:
    try:
        with open(AUDIT_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception as e:
        logger.warning(f"Audit log write failed: {e}")

def _get_token_data(cb) -> dict:
    """Extract token counts and cost from a get_openai_callback context."""
    try:
        return {
            "prompt_tokens":      cb.prompt_tokens,
            "completion_tokens":  cb.completion_tokens,
            "total_tokens":       cb.total_tokens,
            "estimated_cost_usd": round(cb.total_cost, 6),
        }
    except Exception:
        return {
            "prompt_tokens": 0, "completion_tokens": 0,
            "total_tokens":  0, "estimated_cost_usd": 0.0,
        }

def _build_invoke_state(
    question: str,
    role: str,
    chat_history: list,
    approval_status: str = "pending",
    routing_override: dict | None = None,
) -> dict:
    state = {
        "question":          question,
        "user_role":         role,
        "chat_history":      chat_history,
        "documents":         [],
        "answer":            "",
        "confidence_score":  "",
        "traceability":      [],
        "routed_to":         "",
        "query_complexity":  "simple",
        "sub_questions":     [],
        "requires_approval": False,
        "approval_status":   approval_status,
        "approval_reason":   "",
        "routing_reason":    "",
    }
    if routing_override:
        state.update(routing_override)
    return state

def _render_routing_meta(msg: dict) -> None:
    routed_to  = msg.get("routed_to", "")
    complexity = msg.get("query_complexity", "")
    sub_qs     = msg.get("sub_questions", [])
    cost       = msg.get("estimated_cost_usd", 0)

    if routed_to:
        icon = AGENT_ICONS.get(routed_to, "🤖")
        parts = [
            f"<span class='agent-badge'>{icon} {routed_to.upper()} AGENT</span>",
            f"<span class='complexity-badge'>{'🔀 Complex' if complexity == 'complex' else '▶ Simple'}</span>",
        ]
        if cost and cost > 0:
            parts.append(f"<span class='cost-badge'>💲 ${cost:.5f}</span>")
        st.markdown(" ".join(parts), unsafe_allow_html=True)

    if sub_qs:
        with st.expander(f"🔀 Decomposed into {len(sub_qs)} sub-question(s)"):
            for i, q in enumerate(sub_qs, 1):
                st.markdown(f"<div class='subq-item'>{i}. {q}</div>", unsafe_allow_html=True)

def _render_confidence_trace(msg: dict) -> None:
    conf   = msg.get("confidence", "N/A")
    traces = msg.get("traceability", [])
    c1, c2 = st.columns([1, 2])
    with c1:
        if "High" in conf:   st.success(f"Confidence: {conf}")
        elif "Medium" in conf: st.warning(f"Confidence: {conf}")
        else:                  st.error(f"Confidence: {conf}")
    with c2:
        if traces:
            with st.expander(f"🔍 {len(traces)} chunk(s) retrieved"):
                st.markdown(
                    "<div class='trace-box'>" + "<br>".join(traces) + "</div>",
                    unsafe_allow_html=True,
                )
        else:
            st.info("No documents retrieved (access denied or knowledge gap).")

def _render_pipeline_trace(msg: dict) -> None:
    """Collapsible debug expander showing the full LangGraph pipeline execution."""
    routed_to      = msg.get("routed_to", "")
    if not routed_to:
        return

    complexity     = msg.get("query_complexity", "simple")
    sub_qs         = msg.get("sub_questions", [])
    req_approval   = msg.get("requires_approval", False)
    appr_status    = msg.get("approval_status", "approved")
    appr_reason    = msg.get("approval_reason", "")
    routing_reason = msg.get("routing_reason", "")
    traceability   = msg.get("traceability", [])
    role_used      = msg.get("role_used", "")
    prompt_tok     = msg.get("prompt_tokens", 0)
    completion_tok = msg.get("completion_tokens", 0)
    total_tok      = msg.get("total_tokens", 0)
    cost           = msg.get("estimated_cost_usd", 0.0)
    latency        = msg.get("latency_ms", 0)

    with st.expander("🔬 Pipeline Trace"):
        # ── Node execution path ───────────────────────────────────────────────
        agent_node = f"{routed_to}_agent"
        st.markdown(
            f"`START` → `supervisor` → `{agent_node}` → `generate` → `END`"
        )
        st.markdown("---")

        # ── Supervisor decision ───────────────────────────────────────────────
        col_sv, col_rr = st.columns(2)
        with col_sv:
            st.markdown("**Supervisor Decision**")
            icon = AGENT_ICONS.get(routed_to, "🤖")
            st.markdown(f"- **Agent routed to:** {icon} `{routed_to.upper()}`")
            st.markdown(f"- **Query complexity:** `{complexity}`")
            if req_approval:
                status_map = {"approved": "✅ approved", "denied": "🚫 denied", "pending": "⏳ pending"}
                st.markdown(f"- **Human-in-the-Loop:** {status_map.get(appr_status, appr_status)}")
                if appr_reason:
                    st.markdown(f"- **Approval reason:** _{appr_reason}_")
            else:
                st.markdown("- **Human-in-the-Loop:** not required")
        with col_rr:
            if routing_reason:
                st.markdown("**Why this agent?**")
                st.info(routing_reason)

        if sub_qs:
            st.markdown("**Query decomposition:**")
            for i, q in enumerate(sub_qs, 1):
                st.markdown(f"&nbsp;&nbsp;{i}. _{q}_")

        st.markdown("---")

        # ── Retrieval ─────────────────────────────────────────────────────────
        col_ret, col_tok = st.columns(2)
        with col_ret:
            st.markdown("**Retrieval**")
            if role_used:
                st.code(f'{{"access_{role_used}": True}}', language="json")
            st.markdown(f"Chunks retrieved: **{len(traceability)}**")
        with col_tok:
            st.markdown("**Token Usage**")
            st.markdown(
                f"Prompt: `{prompt_tok:,}` &nbsp;·&nbsp; "
                f"Completion: `{completion_tok:,}` &nbsp;·&nbsp; "
                f"Total: `{total_tok:,}`",
                unsafe_allow_html=True,
            )
            if cost > 0:
                st.markdown(f"Cost: `${cost:.6f}`")
            if latency > 0:
                st.markdown(f"Latency: `{latency:,} ms`")


users      = _load_users()
benchmarks = _load_benchmark_questions()

# ── Session state ─────────────────────────────────────────────────────────────
for key, default in [
    ("messages",           []),
    ("chat_history",       []),
    ("active_user_id",     None),
    ("pending_approval",   None),
    ("eval_results",     []),
    ("last_audit_eval",  []),
    ("session_cost",     0.0),
    ("session_tokens",   0),
]:
    if key not in st.session_state:
        st.session_state[key] = default


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/3260/3260846.png", width=72)
    st.title("Admin Console")

    st.subheader("👤 User Emulation")
    st.caption("Switch users to test RBAC.")
    user_options = {
        uid: f"{info['name']}  ({info['role'].upper()})"
        for uid, info in users.items()
    }
    selected_user_id = st.selectbox(
        "Active User",
        options=list(user_options.keys()),
        format_func=lambda x: user_options[x],
    )
    active_user = users[selected_user_id]

    if st.session_state.active_user_id != selected_user_id:
        st.session_state.messages        = []
        st.session_state.chat_history    = []
        st.session_state.pending_approval = None
        st.session_state.active_user_id  = selected_user_id

    if st.button("🗑️ Clear Chat History", use_container_width=True):
        st.session_state.messages        = []
        st.session_state.chat_history    = []
        st.session_state.pending_approval = None
        st.rerun()

    st.markdown("---")

    # ── Session cost tracker ───────────────────────────────────────────────────
    st.subheader("💲 Session Cost")
    st.metric(
        "Tokens used",  f"{st.session_state.session_tokens:,}",
        delta=None,
    )
    st.metric(
        "Est. cost (USD)", f"${st.session_state.session_cost:.5f}",
        delta=None,
    )

    st.markdown("---")

    # ── LangSmith status ───────────────────────────────────────────────────────
    st.subheader("🔍 LangSmith")
    if _LS_ENABLED:
        st.success(f"Active — project: `{_LS_PROJECT}`")
        st.markdown("[View traces →](https://smith.langchain.com)")
    else:
        st.warning("Inactive")
        st.caption("Set `LANGCHAIN_TRACING_V2=true` in `.env` to enable full trace visibility.")

    st.markdown("---")

    # ── Approval queue badge (exec only) ───────────────────────────────────────
    if aq.can_approve(active_user["role"]):
        pending_count = len(aq.get_pending())
        if pending_count:
            st.warning(f"📋 {pending_count} approval(s) waiting — see **Approvals** tab")
        else:
            st.success("📋 No pending approvals")

    st.markdown("---")

    # ── Architecture overview ──────────────────────────────────────────────────
    st.subheader("🤖 Multi-Agent Nodes")
    st.markdown("""
| Agent | Data Sources |
|-------|-------------|
| 👥 HR | HR Policies · Employee Handbook · IT Policy · Data Governance Policy · Policy PDFs |
| 💰 Finance | + Q1/Q2/Q3 Financials · Budget Forecast (XLSX) · CRM PDF |
| ⚙️ Engineering | + Server Logs · Security Incidents |
| 🎯 Exec | All Sources + Meeting Transcripts |
| 📋 Sales | + CRM PDF |

*All agents inherit the HR/Policy docs. Rows show what each role adds on top.*
""")
    st.success("FAISS Vector Store Active")
    st.caption("Audit → `audit_log.jsonl`")


# ── Page header ───────────────────────────────────────────────────────────────
st.title("🏢 Enterprise RAG Intelligence")
role_icon = ROLE_COLORS.get(active_user["role"], "⚪")
st.markdown(
    f"**{active_user['name']}** &nbsp;·&nbsp; {active_user['department']} &nbsp;"
    f"<span class='role-badge'>{role_icon} {active_user['role'].upper()}</span>",
    unsafe_allow_html=True,
)
st.markdown("---")

tab_chat, tab_eval, tab_monitor, tab_approvals = st.tabs([
    "💬 Live Assistant",
    "📊 Evaluation Benchmark",
    "📡 Monitoring",
    "📋 Approvals",
])


# ═══════════════════════════════════════════════════════════════════════════════
#  TAB 1 — LIVE ASSISTANT
# ═══════════════════════════════════════════════════════════════════════════════
with tab_chat:

    # Render existing messages
    for msg in st.session_state.messages:
        if msg.get("type") == "approval_request":
            resolved = msg.get("resolved_status", "")
            icon = "✅" if resolved == "approved" else ("🚫" if resolved == "denied" else "⏳")
            st.info(f"{icon} Approval {'approved' if resolved == 'approved' else 'denied' if resolved == 'denied' else 'pending'} — *{msg.get('approval_reason', '')}*")
            continue

        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg["role"] == "assistant" and msg.get("confidence"):
                _render_routing_meta(msg)
                _render_confidence_trace(msg)
                _render_pipeline_trace(msg)

    # ── My Pending Queries ─────────────────────────────────────────────────────
    my_requests = aq.get_user_requests(selected_user_id)
    active_requests = [r for r in my_requests if r["status"] != "completed"]
    if active_requests:
        pending_mine  = [r for r in active_requests if r["status"] == "pending"]
        approved_mine = [r for r in active_requests if r["status"] == "approved"]
        label = f"📬 My Pending Queries ({len(pending_mine)} awaiting)"
        with st.expander(label, expanded=bool(approved_mine)):
            for req in reversed(active_requests[-10:]):
                status = req["status"]
                icon   = "⏳" if status == "pending" else ("✅" if status == "approved" else "🚫")
                st.markdown(f"**{icon} {req['question'][:80]}**")
                st.caption(f"Submitted: {req['timestamp'][:16].replace('T',' ')} · Reason: {req['routing'].get('approval_reason','')}")

                if status == "pending":
                    st.info("Awaiting approval from an exec — you'll see a Generate button here once approved.")

                elif status == "denied":
                    st.error(f"Denied by {req['approver_name']} · {req.get('decided_at','')[:16].replace('T',' ')}")

                elif status == "approved":
                    st.success(f"Approved by {req['approver_name']} · {req.get('decided_at','')[:16].replace('T',' ')}")
                    btn_key = f"gen_{req['approval_id']}"
                    if st.button("▶ Generate Answer", key=btn_key, type="primary"):
                        routing = req["routing"]
                        with st.spinner("Generating approved response…"):
                            try:
                                _t0 = time.time()
                                with get_openai_callback() as cb:
                                    result = rag_app.invoke(
                                        _build_invoke_state(
                                            question=req["question"],
                                            role=req["requester_role"],
                                            chat_history=st.session_state.chat_history,
                                            approval_status="approved",
                                            routing_override={
                                                "routed_to":         routing["routed_to"],
                                                "query_complexity":  routing["query_complexity"],
                                                "sub_questions":     routing["sub_questions"],
                                                "requires_approval": True,
                                                "approval_reason":   routing["approval_reason"],
                                                "routing_reason":    routing.get("routing_reason", ""),
                                            },
                                        ),
                                        config={"configurable": {"thread_id": selected_user_id}},
                                    )
                                _latency_ms = int((time.time() - _t0) * 1000)
                                token_data  = _get_token_data(cb)
                                answer      = result.get("answer", "No answer generated.")
                                confidence  = result.get("confidence_score", "N/A")
                                traceability = result.get("traceability", [])
                                st.session_state.messages.append({
                                    "role": "assistant", "content": answer,
                                    "confidence": confidence, "traceability": traceability,
                                    "routed_to":        routing["routed_to"],
                                    "query_complexity": routing["query_complexity"],
                                    "sub_questions":    routing["sub_questions"],
                                    "requires_approval": True,
                                    "approval_status":  "approved",
                                    "approval_reason":  routing["approval_reason"],
                                    "routing_reason":   routing.get("routing_reason", ""),
                                    "role_used":        req["requester_role"],
                                    "latency_ms":       _latency_ms,
                                    **token_data,
                                })
                                st.session_state.chat_history += [
                                    {"role": "user",      "content": req["question"]},
                                    {"role": "assistant", "content": answer},
                                ]
                                st.session_state.chat_history = st.session_state.chat_history[-10:]
                                st.session_state.session_cost   += token_data["estimated_cost_usd"]
                                st.session_state.session_tokens += token_data["total_tokens"]
                                write_audit_log({
                                    "timestamp":        datetime.datetime.now().isoformat(),
                                    "user_id":          selected_user_id,
                                    "user_name":        active_user["name"],
                                    "role":             req["requester_role"],
                                    "department":       active_user.get("department", ""),
                                    "question":         req["question"],
                                    "answer":           answer,
                                    "confidence":       confidence,
                                    "routed_to":        routing["routed_to"],
                                    "query_complexity": routing["query_complexity"],
                                    "approval":         "approved",
                                    "docs_retrieved":   len(traceability),
                                    **token_data,
                                })
                                aq.mark_completed(req["approval_id"])
                            except Exception as e:
                                st.error(f"Generation error: {e}")
                        st.rerun()
                st.markdown("---")

    # ── Chat input ─────────────────────────────────────────────────────────────
    elif query := st.chat_input("Ask a question about the enterprise data…"):
        st.session_state.messages.append({"role": "user", "content": query})
        with st.chat_message("user"):
            st.markdown(query)

        with st.chat_message("assistant"):
            with st.spinner("Routing query and retrieving documents…"):
                try:
                    _t0 = time.time()
                    with get_openai_callback() as cb:
                        result = rag_app.invoke(
                            _build_invoke_state(
                                question=query,
                                role=active_user["role"],
                                chat_history=st.session_state.chat_history,
                                approval_status="pending",
                            ),
                            config={"configurable": {"thread_id": selected_user_id}},
                        )
                    _latency_ms = int((time.time() - _t0) * 1000)
                    token_data = _get_token_data(cb)

                    answer          = result.get("answer", "")
                    requires_appr   = result.get("requires_approval", False)
                    routed_to       = result.get("routed_to", "")
                    complexity      = result.get("query_complexity", "simple")
                    sub_qs          = result.get("sub_questions", [])
                    approval_reason = result.get("approval_reason", "")
                    routing_reason  = result.get("routing_reason", "")
                    confidence      = result.get("confidence_score", "N/A")
                    traceability    = result.get("traceability", [])

                    # ── Approval gate ──────────────────────────────────────────
                    if requires_appr and answer == SENTINEL_PENDING:
                        aq.submit(
                            requester_id   = selected_user_id,
                            requester_name = active_user["name"],
                            requester_role = active_user["role"],
                            question       = query,
                            routing        = {
                                "routed_to":        routed_to,
                                "query_complexity": complexity,
                                "sub_questions":    sub_qs,
                                "approval_reason":  approval_reason,
                                "routing_reason":   routing_reason,
                            },
                        )
                        st.session_state.messages.append({
                            "type": "approval_request", "role": "assistant",
                            "content": "⏳ Your query has been queued for approval by an exec.",
                            "approval_reason": approval_reason,
                        })
                        st.info(
                            f"⏳ **Queued for approval** — {approval_reason}\n\n"
                            "An exec will review this in the **Approvals** tab. "
                            "Check **My Pending Queries** above for status updates."
                        )
                        st.rerun()

                    # ── Normal response ────────────────────────────────────────
                    icon = AGENT_ICONS.get(routed_to, "🤖")
                    badge_html = (
                        f"<span class='agent-badge'>{icon} {routed_to.upper()} AGENT</span>"
                        f"<span class='complexity-badge'>{'🔀 Complex' if complexity == 'complex' else '▶ Simple'}</span>"
                    )
                    if token_data["estimated_cost_usd"] > 0:
                        badge_html += f" <span class='cost-badge'>💲 ${token_data['estimated_cost_usd']:.5f}</span>"
                    st.markdown(badge_html, unsafe_allow_html=True)

                    if sub_qs:
                        with st.expander(f"🔀 Decomposed into {len(sub_qs)} sub-question(s)"):
                            for i, sq in enumerate(sub_qs, 1):
                                st.markdown(f"<div class='subq-item'>{i}. {sq}</div>", unsafe_allow_html=True)

                    st.markdown(answer)

                    c1, c2 = st.columns([1, 2])
                    with c1:
                        if "High" in confidence:   st.success(f"Confidence: {confidence}")
                        elif "Medium" in confidence: st.warning(f"Confidence: {confidence}")
                        else:                        st.error(f"Confidence: {confidence}")
                    with c2:
                        if traceability:
                            with st.expander(f"🔍 {len(traceability)} chunk(s) retrieved"):
                                st.markdown(
                                    "<div class='trace-box'>" + "<br>".join(traceability) + "</div>",
                                    unsafe_allow_html=True,
                                )
                        else:
                            st.info("No documents retrieved (access denied or knowledge gap).")

                    # ── Inline pipeline trace ──────────────────────────────────
                    _live_msg = {
                        "routed_to": routed_to, "query_complexity": complexity,
                        "sub_questions": sub_qs, "requires_approval": requires_appr,
                        "approval_status": "pending" if requires_appr else "approved",
                        "approval_reason": approval_reason, "routing_reason": routing_reason,
                        "traceability": traceability, "role_used": active_user["role"],
                        "latency_ms": _latency_ms, **token_data,
                    }
                    _render_pipeline_trace(_live_msg)

                    # Persist
                    st.session_state.messages.append({
                        "role": "assistant", "content": answer,
                        "confidence": confidence, "traceability": traceability,
                        "routed_to": routed_to, "query_complexity": complexity,
                        "sub_questions": sub_qs, "requires_approval": requires_appr,
                        "approval_status": "approved", "approval_reason": approval_reason,
                        "routing_reason": routing_reason, "role_used": active_user["role"],
                        "latency_ms": _latency_ms, **token_data,
                    })
                    st.session_state.chat_history += [
                        {"role": "user",      "content": query},
                        {"role": "assistant", "content": answer},
                    ]
                    st.session_state.chat_history = st.session_state.chat_history[-10:]
                    st.session_state.session_cost   += token_data["estimated_cost_usd"]
                    st.session_state.session_tokens += token_data["total_tokens"]

                    write_audit_log({
                        "timestamp":    datetime.datetime.now().isoformat(),
                        "user_id":      selected_user_id,
                        "user_name":    active_user["name"],
                        "role":         active_user["role"],
                        "department":   active_user["department"],
                        "question":     query,
                        "answer":       answer,
                        "confidence":   confidence,
                        "routed_to":    routed_to,
                        "query_complexity": complexity,
                        "docs_retrieved": len(traceability),
                        **token_data,
                    })

                except Exception as e:
                    err = f"Pipeline error: {e}"
                    st.error(err)
                    logger.error(f"Chat error for '{selected_user_id}': {e}")
                    st.session_state.messages.append({"role": "assistant", "content": err})
                    write_audit_log({
                        "timestamp": datetime.datetime.now().isoformat(),
                        "user_id":   selected_user_id,
                        "role":      active_user["role"],
                        "question":  query,
                        "error":     str(e),
                        "prompt_tokens": 0, "completion_tokens": 0,
                        "total_tokens":  0, "estimated_cost_usd": 0.0,
                    })


# ═══════════════════════════════════════════════════════════════════════════════
#  TAB 2 — EVALUATION BENCHMARK
# ═══════════════════════════════════════════════════════════════════════════════
with tab_eval:
    st.subheader("📊 RAG Evaluation")
    st.caption(
        "Pick real queries from the Live Assistant audit log, run the full evaluation "
        "pipeline, and score each answer on **Faithfulness**, **Context Precision**, and **LLM-as-Judge**."
    )

    with st.expander("ℹ️ Metric definitions"):
        st.markdown("""
| Metric | Definition | Pass threshold |
|--------|-----------|----------------|
| **Faithfulness** | Every factual claim in the answer is verified against retrieved context. Score = supported claims / total claims. | ≥ 0.70 |
| **Context Precision** | Retrieved chunks are classified as relevant/irrelevant. Score = relevant / total. | — |
| **LLM Judge Score** | Correctness (1–5) + Completeness (1–5) averaged → 0–5. | ≥ 3.0 |
| **Hallucination** | Judge flags any claim not supported by the context. | False |
        """)

    # ── Role filter (applies to results display only) ─────────────────────────
    role_filter = st.multiselect(
        "Filter results by role",
        options=["hr", "finance", "engineering", "exec", "sales"],
        default=["hr", "finance", "engineering", "exec", "sales"],
    )

    st.markdown("---")

    # ══════════════════════════════════════════════════════════════════════════
    # HERO — Evaluate from Monitored Queries
    # ══════════════════════════════════════════════════════════════════════════
    st.markdown("### 📋 Evaluate from Monitored Queries")
    st.caption(
        "Every query sent in the **Live Assistant** is recorded in the audit log. "
        "Select any of them by row number and evaluate the quality of the generated answer."
    )

    df_audit_eval = load_audit_logs()
    if df_audit_eval.empty:
        st.info("No recorded queries yet — start chatting in the **Live Assistant** tab first.")
    else:
        disp_audit = df_audit_eval[["question", "role", "timestamp", "routed_to"]].copy()
        disp_audit.insert(0, "#", range(1, len(disp_audit) + 1))
        disp_audit["question"] = disp_audit["question"].str[:80].fillna("") + "…"
        st.dataframe(disp_audit, use_container_width=True, hide_index=True)

        max_q = len(df_audit_eval)
        sel_col, btn_col = st.columns([3, 1])
        with sel_col:
            selected_rows = st.multiselect(
                f"Select query number(s) to evaluate (1 – {max_q})",
                options=list(range(1, max_q + 1)),
                placeholder="e.g. 1, 5, 25",
                key="audit_eval_select",
            )
        with btn_col:
            st.markdown("<br>", unsafe_allow_html=True)
            run_audit_eval = st.button(
                "▶️ Evaluate", type="primary",
                use_container_width=True, key="eval_audit_btn",
            )

        if run_audit_eval:
            if not selected_rows:
                st.warning("Select at least one query number above.")
            else:
                pbar  = st.progress(0, text="Starting…")
                stat  = st.empty()
                fresh = []
                for i, row_num in enumerate(selected_rows):
                    row      = df_audit_eval.iloc[row_num - 1]
                    question = row["question"]
                    role     = str(row.get("role", "hr"))
                    stat.info(f"[{i+1}/{len(selected_rows)}] **{role.upper()}** — {question[:65]}…")
                    ev = evaluate_question(question, role, rag_app)
                    fresh.append(ev)
                    st.session_state.eval_results.append(ev)
                    pbar.progress((i + 1) / len(selected_rows))
                pbar.empty()
                stat.success(f"✅ Done — {len(selected_rows)} query/queries evaluated. Results below.")
                st.session_state.last_audit_eval = fresh

    st.markdown("---")

    # ══════════════════════════════════════════════════════════════════════════
    # RESULTS
    # ══════════════════════════════════════════════════════════════════════════
    results = [r for r in st.session_state.eval_results if r.role in role_filter]

    res_hdr, clear_col = st.columns([5, 1])
    res_hdr.markdown("### Results")
    if results and clear_col.button("🗑️ Clear", use_container_width=True, key="clear_eval_results"):
        st.session_state.eval_results    = []
        st.session_state.last_audit_eval = []
        st.rerun()

    if not results:
        st.info("No results yet — select queries above and click **▶️ Evaluate**.")
    else:
        scored  = [r for r in results if r.status in ("pass", "fail")]
        passed  = [r for r in results if r.status == "pass"]

        avg_f   = round(sum(r.faithfulness      for r in scored) / len(scored), 3) if scored else 0
        avg_p   = round(sum(r.context_precision for r in scored) / len(scored), 3) if scored else 0
        avg_j   = round(sum(r.judge_score       for r in scored) / len(scored), 2) if scored else 0
        avg_lat = round(sum(r.latency_ms        for r in results) / len(results))
        prate   = round(len(passed) / len(results) * 100) if results else 0
        halluc  = sum(1 for r in results if r.hallucination)

        st.markdown("#### Summary")
        for col, val, lbl, delta in zip(
            st.columns(6),
            [f"{prate}%", f"{avg_f:.2f}", f"{avg_p:.2f}", f"{avg_j:.1f}/5", f"{avg_lat} ms", str(halluc)],
            ["Pass Rate", "Avg Faithfulness", "Avg Context Precision", "Avg Judge Score", "Avg Latency", "Hallucinations"],
            [None, f"threshold ≥ {PASS_FAITHFULNESS}", None, f"threshold ≥ {PASS_JUDGE_SCORE}", None, None],
        ):
            col.metric(lbl, val, delta=delta)

        st.markdown("---")

        df_ev = pd.DataFrame([{
            "Question":          r.question[:55] + "…",
            "Role":              r.role,
            "Faithfulness":      r.faithfulness,
            "Context Precision": r.context_precision,
            "Judge Score":       r.judge_score,
            "Latency (ms)":      r.latency_ms,
            "Hallucination":     "Yes" if r.hallucination else "No",
            "Status":            r.status,
        } for r in results])

        c1, c2 = st.columns(2)
        with c1:
            rdf = df_ev.groupby("Role").agg({"Faithfulness": "mean", "Context Precision": "mean"}).reset_index()
            fig = go.Figure()
            for m, color in [("Faithfulness", "#4CAF50"), ("Context Precision", "#2196F3")]:
                fig.add_trace(go.Bar(x=rdf["Role"], y=rdf[m], name=m, marker_color=color))
            fig.update_layout(barmode="group", yaxis_range=[0, 1],
                              legend=dict(orientation="h", yanchor="bottom", y=1.02),
                              margin=dict(l=20, r=20, t=30, b=20), height=300)
            st.markdown("##### Faithfulness & Context Precision by Role")
            st.plotly_chart(fig, use_container_width=True)

        with c2:
            fig2 = px.scatter(df_ev, x="Latency (ms)", y="Judge Score", color="Role",
                              symbol="Status", hover_data=["Question", "Hallucination"],
                              color_discrete_sequence=px.colors.qualitative.Set2, height=300)
            fig2.update_layout(margin=dict(l=20, r=20, t=30, b=20))
            st.markdown("##### Latency vs Judge Score")
            st.plotly_chart(fig2, use_container_width=True)

        c3, c4 = st.columns(2)
        with c3:
            sdf = df_ev["Status"].value_counts().reset_index(); sdf.columns = ["Status", "Count"]
            fig3 = px.pie(sdf, values="Count", names="Status", hole=0.5,
                          color="Status",
                          color_discrete_map={"pass": "#4CAF50", "fail": "#f44336",
                                              "access_denied": "#FF9800", "error": "#9E9E9E"},
                          height=280)
            fig3.update_layout(margin=dict(l=20, r=20, t=30, b=20))
            st.markdown("##### Pass / Fail Breakdown")
            st.plotly_chart(fig3, use_container_width=True)

        with c4:
            fig4 = px.histogram(df_ev[df_ev["Status"].isin(["pass", "fail"])],
                                x="Judge Score", nbins=10, color="Status",
                                color_discrete_map={"pass": "#4CAF50", "fail": "#f44336"},
                                height=280)
            fig4.add_vline(x=PASS_JUDGE_SCORE, line_dash="dash", line_color="white",
                           annotation_text="Pass threshold")
            fig4.update_layout(margin=dict(l=20, r=20, t=30, b=20))
            st.markdown("##### Judge Score Distribution")
            st.plotly_chart(fig4, use_container_width=True)

        st.markdown("---")
        st.markdown("#### Per-Question Results")
        for r in sorted(results, key=lambda x: x.role):
            si = {"pass": "✅", "fail": "❌", "access_denied": "🔒", "error": "⚠️"}.get(r.status, "?")
            with st.expander(f"{si} {ROLE_COLORS.get(r.role,'⚪')} [{r.role.upper()}] {r.question[:75]}"):
                d1, d2, d3 = st.columns(3)
                d1.metric("Faithfulness",     f"{r.faithfulness:.2f}")
                d2.metric("Context Precision", f"{r.context_precision:.2f}")
                d3.metric("Judge Score",       f"{r.judge_score:.1f}/5")
                m1, m2, m3 = st.columns(3)
                m1.metric("Correctness",  f"{r.correctness}/5")
                m2.metric("Completeness", f"{r.completeness}/5")
                m3.metric("Latency",      f"{r.latency_ms} ms")
                if r.hallucination:
                    st.error("⚠️ Hallucination detected")
                st.markdown("**Answer:**")
                st.markdown(
                    f"<div style='background:rgba(40,40,40,0.4);padding:10px;border-radius:6px'>{r.answer}</div>",
                    unsafe_allow_html=True)
                st.caption(f"🔎 {r.judge_reasoning}")

        st.markdown("---")
        export_df = pd.DataFrame([{
            "role": r.role, "question": r.question, "answer": r.answer,
            "faithfulness": r.faithfulness, "context_precision": r.context_precision,
            "judge_score": r.judge_score, "correctness": r.correctness,
            "completeness": r.completeness, "hallucination": r.hallucination,
            "latency_ms": r.latency_ms, "status": r.status,
            "judge_reasoning": r.judge_reasoning,
        } for r in results])
        st.download_button(
            "⬇️ Export Results as CSV",
            data=export_df.to_csv(index=False).encode("utf-8"),
            file_name=f"eval_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv", use_container_width=True,
        )

    st.markdown("---")

    # ── Benchmark (kept for regression testing, not as baseline) ──────────────
    with st.expander("🔬 Run Predefined Benchmark (regression testing)"):
        st.caption(
            "Runs the fixed set of benchmark questions through the pipeline. "
            "Useful after changing the model, prompt, or retriever to check for regressions."
        )
        col_run, col_filt = st.columns([2, 3])
        with col_run:
            run_all = st.button("▶️ Run Full Benchmark", type="primary", use_container_width=True, key="run_benchmark_btn")
        with col_filt:
            bench_role_filter = st.multiselect(
                "Filter by role",
                options=["hr", "finance", "engineering", "exec", "sales"],
                default=["hr", "finance", "engineering", "exec", "sales"],
                key="bench_role_filter",
            )
        if run_all:
            to_run = [q for q in benchmarks if q["role"] in bench_role_filter]
            bench_results = []
            pb = st.progress(0, text="Starting…")
            st_bench = st.empty()
            for i, bq in enumerate(to_run):
                st_bench.info(f"[{i+1}/{len(to_run)}] **{bq['role'].upper()}** — {bq['question'][:65]}…")
                ev = evaluate_question(bq["question"], bq["role"], rag_app)
                bench_results.append(ev)
                st.session_state.eval_results.append(ev)
                pb.progress((i + 1) / len(to_run))
            pb.empty()
            st_bench.success(f"✅ Benchmark complete — {len(to_run)} questions evaluated. Results appear in the section above.")


# ═══════════════════════════════════════════════════════════════════════════════
#  TAB 3 — MONITORING DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════
with tab_monitor:
    st.subheader("📡 Live Monitoring Dashboard")

    # Refresh control
    ref_col, ts_col = st.columns([1, 5])
    if ref_col.button("🔄 Refresh", use_container_width=True):
        st.rerun()
    ts_col.caption(f"Last updated: {datetime.datetime.now().strftime('%H:%M:%S')}")

    # Load data fresh (file is small — no cache needed)
    df_mon   = load_audit_logs()
    metrics  = compute_metrics(df_mon)
    alerts   = detect_alerts(df_mon, metrics)

    # ── Alerts ─────────────────────────────────────────────────────────────────
    if alerts:
        st.markdown("#### ⚠️ Active Alerts")
        for alert in alerts:
            if alert["level"] == "critical":
                st.error(f"{alert['icon']} **{alert['title']}** — {alert['message']}")
            elif alert["level"] == "warning":
                st.warning(f"{alert['icon']} **{alert['title']}** — {alert['message']}")
            else:
                st.info(f"{alert['icon']} **{alert['title']}** — {alert['message']}")
        st.markdown("---")

    if df_mon.empty:
        st.info("No data yet — start chatting to populate this dashboard.")
    else:
        # ── KPI Row ─────────────────────────────────────────────────────────────
        st.markdown("#### System KPIs")
        km = st.columns(7)
        p95 = metrics["p95_latency_ms"]
        p95_delta = (
            f"⚠️ above {P95_LATENCY_WARN_MS:,} ms"
            if p95 >= P95_LATENCY_WARN_MS else None
        )

        for col, val, lbl, delta in zip(
            km,
            [
                str(metrics["total_queries"]),
                f"${metrics['total_cost_usd']:.4f}",
                f"${metrics['avg_cost_usd']:.6f}",
                f"{metrics['avg_latency_ms']:,} ms",
                f"{p95:,} ms",
                f"{metrics['total_tokens']:,}",
                f"{metrics['error_rate']:.1%}",
            ],
            [
                "Total Queries",
                "Total Cost (USD)",
                "Avg Cost / Query",
                "Avg Latency",
                "p95 Latency",
                "Total Tokens",
                "Error Rate",
            ],
            [None, None, None, None, p95_delta, None, None],
        ):
            col.metric(lbl, val, delta=delta)

        st.markdown("---")

        # ── Charts row 1 ────────────────────────────────────────────────────────
        ch1, ch2 = st.columns(2)

        with ch1:
            st.markdown("##### Latency Trend (last 50 queries)")
            last50 = df_mon.tail(50).reset_index(drop=True)
            last50["query_idx"] = range(len(last50))
            fig_lat = px.line(
                last50, x="query_idx", y="latency_ms",
                color="role", markers=True,
                color_discrete_sequence=px.colors.qualitative.Set2,
                height=300,
            )
            fig_lat.add_hline(
                y=P95_LATENCY_WARN_MS,
                line_dash="dash", line_color="#FF9800",
                annotation_text="warn 5 s",
            )
            if P95_LATENCY_CRITICAL_MS in range(0, int(last50["latency_ms"].max()) + 1):
                fig_lat.add_hline(
                    y=P95_LATENCY_CRITICAL_MS,
                    line_dash="dot", line_color="#f44336",
                    annotation_text="critical 10 s",
                )
            fig_lat.update_layout(
                xaxis_title="Query #", yaxis_title="ms",
                legend=dict(orientation="h"),
                margin=dict(l=20, r=20, t=10, b=20),
            )
            st.plotly_chart(fig_lat, use_container_width=True)

        with ch2:
            st.markdown("##### Total Cost by Role")
            cost_df = (
                df_mon.groupby("role")["estimated_cost_usd"]
                .sum()
                .reset_index()
                .sort_values("estimated_cost_usd")
            )
            fig_cost = px.bar(
                cost_df, x="estimated_cost_usd", y="role", orientation="h",
                color="role",
                color_discrete_map={
                    "hr": "#4CAF50", "finance": "#2196F3",
                    "engineering": "#FF9800", "exec": "#9C27B0", "sales": "#f44336",
                },
                height=300, text_auto=".5f",
            )
            fig_cost.update_layout(
                showlegend=False, xaxis_title="USD",
                margin=dict(l=20, r=20, t=10, b=20),
            )
            st.plotly_chart(fig_cost, use_container_width=True)

        # ── Charts row 2 ────────────────────────────────────────────────────────
        ch3, ch4 = st.columns(2)

        with ch3:
            st.markdown("##### Agent Routing Distribution")
            routed = df_mon[df_mon["routed_to"] != ""]
            if not routed.empty:
                rdf2 = routed.groupby("routed_to").size().reset_index(name="count")
                fig_route = px.pie(
                    rdf2, values="count", names="routed_to", hole=0.45,
                    color="routed_to",
                    color_discrete_map={
                        "hr": "#4CAF50", "finance": "#2196F3",
                        "engineering": "#FF9800", "exec": "#9C27B0", "sales": "#f44336",
                    },
                    height=280,
                )
                fig_route.update_layout(margin=dict(l=20, r=20, t=10, b=20))
                st.plotly_chart(fig_route, use_container_width=True)
            else:
                st.info("No routing data yet (requires Phase 3 multi-agent queries).")

        with ch4:
            st.markdown("##### Token Usage (last 30 queries)")
            tok_df = df_mon.tail(30).copy()
            tok_df["query_idx"] = range(len(tok_df))
            fig_tok = go.Figure()
            fig_tok.add_bar(
                x=tok_df["query_idx"], y=tok_df["prompt_tokens"],
                name="Prompt", marker_color="#42A5F5",
            )
            fig_tok.add_bar(
                x=tok_df["query_idx"], y=tok_df["completion_tokens"],
                name="Completion", marker_color="#66BB6A",
            )
            fig_tok.update_layout(
                barmode="stack", height=280,
                xaxis_title="Query #", yaxis_title="Tokens",
                legend=dict(orientation="h"),
                margin=dict(l=20, r=20, t=10, b=20),
            )
            st.plotly_chart(fig_tok, use_container_width=True)

        st.markdown("---")

        # ── Percentile latency breakdown ────────────────────────────────────────
        st.markdown("#### Latency Percentiles")
        lp1, lp2, lp3, lp4 = st.columns(4)
        lp1.metric("p50", f"{metrics['p50_latency_ms']:,} ms")
        lp2.metric("p95", f"{metrics['p95_latency_ms']:,} ms",
                   delta="⚠️ above threshold" if p95 >= P95_LATENCY_WARN_MS else None)
        lp3.metric("p99", f"{metrics['p99_latency_ms']:,} ms")
        lp4.metric("Max", f"{int(df_mon['latency_ms'].max()):,} ms")

        st.markdown("---")

        # ── Recent queries table ────────────────────────────────────────────────
        st.markdown("#### Recent Queries (last 25)")
        display_cols = [
            "timestamp", "user_name", "role", "routed_to",
            "question", "latency_ms", "total_tokens",
            "estimated_cost_usd", "status",
        ]
        disp_df = df_mon[display_cols].tail(25).copy()
        disp_df["question"] = disp_df["question"].str[:60].fillna("") + "…"
        disp_df = disp_df.iloc[::-1]  # newest first

        st.dataframe(
            disp_df,
            use_container_width=True,
            column_config={
                "timestamp": st.column_config.DatetimeColumn(
                    "Time", format="MM/DD HH:mm:ss",
                ),
                "estimated_cost_usd": st.column_config.NumberColumn(
                    "Cost (USD)", format="$%.6f",
                ),
                "latency_ms": st.column_config.NumberColumn(
                    "Latency (ms)", format="%d ms",
                ),
                "total_tokens": st.column_config.NumberColumn(
                    "Tokens", format="%d",
                ),
                "status": st.column_config.TextColumn("Status"),
                "routed_to": st.column_config.TextColumn("Agent"),
            },
            hide_index=True,
        )

        # ── Export audit log ────────────────────────────────────────────────────
        st.markdown("---")
        st.download_button(
            "⬇️ Export Full Audit Log as CSV",
            data=df_mon.to_csv(index=False).encode("utf-8"),
            file_name=f"audit_log_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
            use_container_width=True,
        )


# ═══════════════════════════════════════════════════════════════════════════════
#  TAB 4 — APPROVALS  (exec-role users only can decide; anyone can view)
# ═══════════════════════════════════════════════════════════════════════════════
with tab_approvals:
    st.subheader("📋 Approval Queue")
    st.caption(
        "Sensitive queries submitted by users are held here until an **exec** approves or denies them. "
        "The requester cannot approve their own query."
    )

    is_approver = aq.can_approve(active_user["role"])
    if not is_approver:
        st.warning(
            f"You are logged in as **{active_user['name']}** ({active_user['role'].upper()}). "
            "Only **admin**, **exec**, or the relevant department role can approve requests."
        )

    if st.button("🔄 Refresh", key="refresh_approvals"):
        st.rerun()

    pending  = aq.get_pending()
    all_reqs = aq._load()
    decided  = [r for r in all_reqs if r["status"] != "pending"]

    # ── Pending requests ───────────────────────────────────────────────────────
    st.markdown(f"### ⏳ Pending ({len(pending)})")
    if not pending:
        st.info("No pending requests — all caught up.")
    else:
        for req in pending:
            routing = req["routing"]
            with st.container(border=True):
                col_info, col_btns = st.columns([3, 1])
                with col_info:
                    st.markdown(f"**{req['question']}**")
                    st.caption(
                        f"From: **{req['requester_name']}** ({req['requester_role'].upper()}) · "
                        f"Submitted: {req['timestamp'][:16].replace('T', ' ')} · "
                        f"Reason: _{routing.get('approval_reason', '')}_ · "
                        f"Agent: {routing.get('routed_to','').upper()}"
                    )
                with col_btns:
                    if aq.can_approve_request(active_user["role"], selected_user_id, req):
                        if st.button("✅ Approve", key=f"ap_{req['approval_id']}", type="primary", use_container_width=True):
                            aq.decide(req["approval_id"], "approved", selected_user_id, active_user["name"])
                            st.success("Approved.")
                            st.rerun()
                        if st.button("🚫 Deny", key=f"dn_{req['approval_id']}", use_container_width=True):
                            aq.decide(req["approval_id"], "denied", selected_user_id, active_user["name"])
                            st.error("Denied.")
                            st.rerun()
                    elif req["requester_id"] == selected_user_id:
                        st.caption("⛔ Cannot approve your own query")
                    else:
                        st.caption("No approval authority for this query")

    # ── Decision history ───────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown(f"### 📜 Decision History ({len(decided)})")
    if not decided:
        st.info("No decisions made yet.")
    else:
        for req in reversed(decided[-20:]):
            icon = "✅" if req["status"] == "approved" else "🚫"
            st.markdown(
                f"{icon} **{req['question'][:80]}** — "
                f"_{req['requester_name']}_ → decided by **{req['approver_name']}** "
                f"on {req.get('decided_at','')[:16].replace('T',' ')}"
            )
