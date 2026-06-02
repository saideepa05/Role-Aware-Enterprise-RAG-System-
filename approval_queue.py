"""
Persistent approval queue for Human-in-the-Loop workflow.

Flow:
  1. User submits a sensitive query → supervisor flags it → submit() called
  2. Query sits in approval_queue.jsonl with status "pending"
  3. An exec-role user opens the Approvals tab → sees pending requests → decides
  4. decide() updates the status to "approved" or "denied"
  5. Original requester sees updated status in "My Pending Queries" and can
     trigger answer generation once approved
"""

import json
import uuid
import datetime
from pathlib import Path

QUEUE_FILE = Path(__file__).parent / "approval_queue.jsonl"

# admin and exec can approve ANY query.
# Department roles can approve queries routed to their own department
# (but never their own submission — enforced in UI).
SUPERAPPROVER_ROLES = {"admin", "exec"}

# Maps the graph's routed_to value → which role can also approve it
DEPT_APPROVER_MAP = {
    "hr":          "hr",
    "finance":     "finance",
    "engineering": "engineering",
    "sales":       "sales",
    "exec":        None,   # exec-routed queries need admin/exec only
}


def submit(
    requester_id: str,
    requester_name: str,
    requester_role: str,
    question: str,
    routing: dict,
) -> str:
    """Add a query to the approval queue. Returns the new approval_id."""
    entry = {
        "approval_id":    str(uuid.uuid4()),
        "timestamp":      datetime.datetime.now().isoformat(),
        "requester_id":   requester_id,
        "requester_name": requester_name,
        "requester_role": requester_role,
        "question":       question,
        "routing":        routing,
        "status":         "pending",
        "approver_id":    None,
        "approver_name":  None,
        "decided_at":     None,
    }
    with open(QUEUE_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    return entry["approval_id"]


def _load() -> list:
    if not QUEUE_FILE.exists():
        return []
    rows = []
    with open(QUEUE_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return rows


def _save(rows: list) -> None:
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")


def decide(approval_id: str, status: str, approver_id: str, approver_name: str) -> None:
    """Update status to 'approved' or 'denied'."""
    rows = _load()
    for row in rows:
        if row["approval_id"] == approval_id:
            row["status"]        = status
            row["approver_id"]   = approver_id
            row["approver_name"] = approver_name
            row["decided_at"]    = datetime.datetime.now().isoformat()
    _save(rows)


def mark_completed(approval_id: str) -> None:
    """Mark an approved request as completed after the answer has been generated."""
    rows = _load()
    for row in rows:
        if row["approval_id"] == approval_id:
            row["status"] = "completed"
    _save(rows)


def get_pending() -> list:
    return [r for r in _load() if r["status"] == "pending"]


def get_user_requests(user_id: str) -> list:
    return [r for r in _load() if r["requester_id"] == user_id]


def can_approve(role: str) -> bool:
    """True if this role has any approval authority at all."""
    return role in SUPERAPPROVER_ROLES or role in DEPT_APPROVER_MAP.values()


def can_approve_request(approver_role: str, approver_id: str, request: dict) -> bool:
    """
    True if this specific approver can act on this specific request.
    Rules:
      - Never approve your own submission
      - admin/exec can approve anything (from someone else)
      - Department role can approve queries routed to their department (from someone else)
    """
    if approver_id == request["requester_id"]:
        return False
    if approver_role in SUPERAPPROVER_ROLES:
        return True
    routed_to = request.get("routing", {}).get("routed_to", "")
    return DEPT_APPROVER_MAP.get(routed_to) == approver_role
