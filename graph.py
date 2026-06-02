"""
Multi-Agent RAG Graph
─────────────────────
Architecture:
    START
      │
  supervisor_node  ← LLM decides: which dept, complexity, approval needed
      │
      ├─ hr_agent_node
      ├─ finance_agent_node
      ├─ engineering_agent_node
      ├─ exec_agent_node
      └─ sales_agent_node
               │
         generate_node  ← respects approval_status, uses routing context
               │
             END

Human-in-the-Loop:
  The supervisor flags `requires_approval=True` for sensitive queries.
  The Streamlit app intercepts this before the second (full) invoke and
  shows an Approve / Deny card to the user. On the approval re-run the
  graph receives `approval_status="approved"` and the supervisor skips
  re-routing (already seeded), so only retrieval + generation execute.

Query Decomposition:
  For complex multi-topic questions the supervisor generates 2–3 focused
  sub-questions. Each department agent retrieves docs for the main question
  AND every sub-question, then deduplicates before passing to generate_node.
"""

import os
import sys
import logging
from typing import TypedDict, List, Literal
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, AIMessage
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from pydantic import BaseModel, Field

# pyrefly: ignore [missing-import]
from retrieval import secure_retrieve

env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
load_dotenv(env_path)
logger = logging.getLogger(__name__)

_llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

SENTINEL_PENDING = "__PENDING_APPROVAL__"


# ── State ──────────────────────────────────────────────────────────────────────

class RAGState(TypedDict):
    # Core fields (Phase 1 / 2)
    question:        str
    user_role:       str
    chat_history:    List[dict]
    documents:       List[Document]
    answer:          str
    confidence_score: str
    traceability:    List[str]
    # Multi-agent fields (Phase 3)
    routed_to:          str    # which dept agent handled the query
    query_complexity:   str    # "simple" | "complex"
    sub_questions:      List[str]   # decomposed sub-questions (complex only)
    requires_approval:  bool   # human-in-the-loop flag
    approval_status:    str    # "pending" | "approved" | "denied"
    approval_reason:    str    # why approval is needed
    routing_reason:     str    # one-line explanation of why supervisor chose this agent


# ── Supervisor ─────────────────────────────────────────────────────────────────

class SupervisorDecision(BaseModel):
    route_to: Literal["hr", "finance", "engineering", "exec", "sales"] = Field(
        description="Best-fit department agent for this query."
    )
    query_complexity: Literal["simple", "complex"] = Field(
        description=(
            "'complex' when the question spans ≥2 topics or needs multi-hop reasoning. "
            "'simple' otherwise."
        )
    )
    requires_approval: bool = Field(
        description=(
            "True if the query involves: sensitive financial figures, "
            "security incidents, or executive-only data."
        )
    )
    approval_reason: str = Field(
        description="One sentence explaining why approval is needed. Empty string if not required."
    )
    sub_questions: List[str] = Field(
        description=(
            "For complex queries: 2–3 focused sub-questions that together answer "
            "the full question. Empty list for simple queries."
        )
    )
    routing_reason: str = Field(
        description=(
            "One sentence explaining why this specific agent was chosen. "
            "e.g. 'Query involves server logs and system health metrics.'"
        )
    )


_SUPERVISOR_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "You are a supervisor for an enterprise RAG system with five department agents:\n"
        "  • hr           — HR policies, PTO, leave, benefits, performance reviews, remote work\n"
        "  • finance      — Q3 financials, revenue, expenses, profit by department/region\n"
        "  • engineering  — server logs, database events, service errors, system health\n"
        "  • exec         — cross-department questions, multi-domain, executive summaries\n"
        "  • sales        — Asdon CRM documentation, business-management solutions\n\n"
        "User's RBAC role: {user_role}\n\n"
        "Instructions:\n"
        "1. Route to the most appropriate agent (use 'exec' for multi-domain queries).\n"
        "2. Mark 'complex' if the query spans ≥2 topics; 'simple' otherwise.\n"
        "3. Set requires_approval=True for sensitive financials, security incidents, "
        "or C-suite-level data.\n"
        "4. For complex queries decompose into 2–3 focused sub-questions.\n",
    ),
    ("human", "Query: {question}"),
])


def supervisor_node(state: RAGState) -> dict:
    """Route query to the right department agent and classify its complexity."""
    # Skip re-routing on approval re-run (routing already seeded in state)
    if state.get("routed_to") and state.get("approval_status") == "approved":
        logger.info(
            f"Approval re-run — keeping existing routing: {state['routed_to']}"
        )
        return {}

    try:
        decision: SupervisorDecision = _llm.with_structured_output(
            SupervisorDecision
        ).invoke(
            _SUPERVISOR_PROMPT.format_messages(
                user_role=state["user_role"],
                question=state["question"],
            )
        )
        logger.info(
            f"Supervisor → route={decision.route_to}, "
            f"complexity={decision.query_complexity}, "
            f"approval={decision.requires_approval}"
        )
        return {
            "routed_to":         decision.route_to,
            "query_complexity":  decision.query_complexity,
            "sub_questions":     decision.sub_questions,
            "requires_approval": decision.requires_approval,
            "approval_reason":   decision.approval_reason,
            "routing_reason":    decision.routing_reason,
        }
    except Exception as e:
        logger.error(f"Supervisor error: {e}")
        return {
            "routed_to":         state.get("user_role", "exec"),
            "query_complexity":  "simple",
            "sub_questions":     [],
            "requires_approval": False,
            "approval_reason":   "",
            "routing_reason":    "",
        }


# ── Department Agent Nodes ─────────────────────────────────────────────────────

def _retrieve_with_decomposition(state: RAGState, k: int) -> dict:
    """
    Core retrieval helper shared by all department agents.
    For simple queries: retrieve k docs for the main question.
    For complex queries: additionally retrieve for each sub-question,
    then deduplicate by page_content to avoid token bloat.
    """
    queries = [state["question"]]
    if state.get("query_complexity") == "complex" and state.get("sub_questions"):
        queries += state["sub_questions"]

    seen: set = set()
    all_docs: List[Document] = []

    for q in queries:
        try:
            docs = secure_retrieve(q, state["user_role"], k=k)
            for d in docs:
                if d.page_content not in seen:
                    seen.add(d.page_content)
                    all_docs.append(d)
        except Exception as e:
            logger.error(f"Retrieval error for '{q[:50]}': {e}")

    traceability = [
        f"[{d.metadata.get('source_type', 'unknown')}] "
        f"{os.path.basename(str(d.metadata.get('source', 'unknown')))}"
        for d in all_docs
    ]
    logger.info(
        f"{state.get('routed_to', '?')}_agent retrieved "
        f"{len(all_docs)} unique chunk(s) across {len(queries)} query/ies."
    )
    return {"documents": all_docs, "traceability": traceability}


# One function per department so the graph node map is explicit and readable.
def hr_agent_node(state: RAGState)          -> dict: return _retrieve_with_decomposition(state, k=8)
def finance_agent_node(state: RAGState)     -> dict: return _retrieve_with_decomposition(state, k=12)
def engineering_agent_node(state: RAGState) -> dict: return _retrieve_with_decomposition(state, k=12)
def exec_agent_node(state: RAGState)        -> dict: return _retrieve_with_decomposition(state, k=20)
def sales_agent_node(state: RAGState)       -> dict: return _retrieve_with_decomposition(state, k=10)


def _route_to_department(state: RAGState) -> str:
    """Conditional edge: supervisor → correct department agent."""
    return f"{state.get('routed_to', 'exec')}_agent"


# ── Generate Node ──────────────────────────────────────────────────────────────

class AnswerOutput(BaseModel):
    answer: str = Field(
        description="Grounded answer with [Source N] citations."
    )
    confidence_score: str = Field(
        description="'High (90%+)', 'Medium (50–89%)', or 'Low (<50%)'."
    )


def generate_node(state: RAGState) -> dict:
    """
    Generate a grounded answer.
    • Returns SENTINEL_PENDING if approval is still outstanding.
    • Returns an access-denied message if the query was rejected.
    • Otherwise: full generation with routing context + conversation history.
    """
    requires_approval = state.get("requires_approval", False)
    approval_status   = state.get("approval_status", "approved")

    # ── Approval gate ──────────────────────────────────────────────────────────
    if requires_approval and approval_status == "pending":
        return {
            "answer":           SENTINEL_PENDING,
            "confidence_score": "N/A",
        }
    if approval_status == "denied":
        return {
            "answer":           "🚫 Access to this query has been denied by an administrator.",
            "confidence_score": "N/A",
        }

    # ── No documents ───────────────────────────────────────────────────────────
    documents = state.get("documents", [])
    if not documents:
        return {
            "answer": (
                "I could not find relevant information for your query. "
                "Your role may not have access to the required documents, "
                "or the information is not in the knowledge base."
            ),
            "confidence_score": "Low (<50%)",
        }

    # ── Build context with citations ───────────────────────────────────────────
    context_str = ""
    for idx, doc in enumerate(documents):
        src = doc.metadata.get("source", doc.metadata.get("source_type", "Unknown"))
        context_str += f"[Source {idx + 1}: {src}]\n{doc.page_content}\n\n"

    # ── Conversation history → LangChain messages ──────────────────────────────
    history_msgs = []
    for msg in state.get("chat_history", [])[-6:]:
        cls = HumanMessage if msg["role"] == "user" else AIMessage
        history_msgs.append(cls(content=msg["content"]))

    # ── Routing context hints for the system prompt ────────────────────────────
    routed_to   = state.get("routed_to", "unknown")
    complexity  = state.get("query_complexity", "simple")
    sub_qs      = state.get("sub_questions", [])

    sub_q_hint = ""
    if complexity == "complex" and sub_qs:
        sub_q_hint = (
            "\n\nThis was a COMPLEX query decomposed into sub-questions:\n"
            + "\n".join(f"  {i+1}. {q}" for i, q in enumerate(sub_qs))
            + "\nAddress each sub-question clearly in your response."
        )

    prompt = ChatPromptTemplate.from_messages([
        (
            "system",
            f"You are the **{routed_to.upper()} Department Agent** — a secure enterprise AI assistant.\n"
            "Answer ONLY from the provided context. Use [Source N] citations for every claim.\n"
            "Do not hallucinate. If the context lacks the answer, say so explicitly.\n"
            f"{sub_q_hint}\n\n"
            "Context:\n{context}",
        ),
        MessagesPlaceholder(variable_name="history"),
        ("human", "{question}"),
    ])

    try:
        structured_llm = _llm.with_structured_output(AnswerOutput)
        messages = prompt.format_messages(
            context=context_str,
            history=history_msgs,
            question=state["question"],
        )
        response: AnswerOutput = structured_llm.invoke(messages)
        return {
            "answer":           response.answer,
            "confidence_score": response.confidence_score,
        }
    except Exception as e:
        logger.error(f"Generation error: {e}")
        return {
            "answer":           f"Generation error: {e}",
            "confidence_score": "Low (<50%)",
        }


# ── Build LangGraph ────────────────────────────────────────────────────────────

workflow = StateGraph(RAGState)

workflow.add_node("supervisor",        supervisor_node)
workflow.add_node("hr_agent",          hr_agent_node)
workflow.add_node("finance_agent",     finance_agent_node)
workflow.add_node("engineering_agent", engineering_agent_node)
workflow.add_node("exec_agent",        exec_agent_node)
workflow.add_node("sales_agent",       sales_agent_node)
workflow.add_node("generate",          generate_node)

workflow.add_edge(START, "supervisor")

workflow.add_conditional_edges(
    "supervisor",
    _route_to_department,
    {
        "hr_agent":          "hr_agent",
        "finance_agent":     "finance_agent",
        "engineering_agent": "engineering_agent",
        "exec_agent":        "exec_agent",
        "sales_agent":       "sales_agent",
    },
)

for dept_agent in [
    "hr_agent", "finance_agent", "engineering_agent", "exec_agent", "sales_agent"
]:
    workflow.add_edge(dept_agent, "generate")

workflow.add_edge("generate", END)

app = workflow.compile(checkpointer=MemorySaver())


# ── Exported helper ────────────────────────────────────────────────────────────

def run_supervisor(question: str, user_role: str) -> dict:
    """
    Lightweight pre-flight check: runs only the supervisor node to get
    routing decision + approval flag WITHOUT doing retrieval or generation.
    Used by Streamlit to show the approval UI before the full invoke.
    """
    empty_state: RAGState = {
        "question":         question,
        "user_role":        user_role,
        "chat_history":     [],
        "documents":        [],
        "answer":           "",
        "confidence_score": "",
        "traceability":     [],
        "routed_to":        "",
        "query_complexity": "simple",
        "sub_questions":    [],
        "requires_approval": False,
        "approval_status":  "pending",
        "approval_reason":  "",
        "routing_reason":   "",
    }
    return supervisor_node(empty_state)


# ── Quick smoke test ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=== Finance query ===")
    r = app.invoke({
        "question":         "What was the Q3 profit for the sales department?",
        "user_role":        "finance",
        "chat_history":     [],
        "documents":        [],
        "answer":           "",
        "confidence_score": "",
        "traceability":     [],
        "routed_to":        "",
        "query_complexity": "simple",
        "sub_questions":    [],
        "requires_approval": False,
        "approval_status":  "approved",
        "approval_reason":  "",
    })
    print(f"Agent: {r['routed_to']} | Complexity: {r['query_complexity']}")
    print(r["answer"])
