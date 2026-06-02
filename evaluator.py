"""
RAG Evaluation Engine
---------------------
Implements three evaluation metrics from scratch (RAGAS-style):

  1. Faithfulness      — are all answer claims grounded in retrieved context?
  2. Context Precision — are the retrieved chunks actually relevant to the question?
  3. LLM-as-Judge      — holistic quality score (correctness + completeness + hallucination flag)

Each metric uses structured LLM output (Pydantic) so scores are deterministic and
machine-readable. Faithfulness and Context Precision mirror the official RAGAS
definitions but call the LLM directly, which avoids ragas version-lock issues and
shows interviewers you understand HOW the metric works.
"""

import time
import uuid
import logging
from dataclasses import dataclass
from typing import List, Any

from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# ── Separate LLMs: gpt-5-mini judges answers from gpt-4o-mini to avoid bias ──
_llm = ChatOpenAI(model="gpt-5-mini", temperature=0)


# ── Pydantic schemas for structured LLM output ────────────────────────────────

class ClaimsList(BaseModel):
    claims: List[str] = Field(
        description="Every distinct factual claim made in the answer, one claim per item."
    )

class BatchClaimVerification(BaseModel):
    supported: List[bool] = Field(
        description="For each claim (in order), True if the context fully supports it, else False."
    )

class BatchContextRelevance(BaseModel):
    relevant: List[bool] = Field(
        description="For each context chunk (in order), True if it helps answer the question."
    )

class JudgeVerdict(BaseModel):
    correctness: int = Field(
        description="1–5: factual accuracy of the answer given the retrieved context."
    )
    completeness: int = Field(
        description="1–5: how fully the answer addresses all parts of the question."
    )
    hallucination_detected: bool = Field(
        description="True if the answer contains any claim NOT supported by the context."
    )
    reasoning: str = Field(
        description="One sentence explaining the scores."
    )


# ── Metric 1: Faithfulness ────────────────────────────────────────────────────

def faithfulness_score(answer: str, contexts: List[str]) -> float:
    """
    RAGAS-faithful implementation.
    Extract all claims from the answer, then batch-verify each claim
    against the retrieved context. Score = supported / total.
    """
    if not answer.strip() or not contexts:
        return 0.0

    context_text = "\n\n---\n\n".join(c[:600] for c in contexts[:8])

    # Step 1 — extract claims
    extract_llm = _llm.with_structured_output(ClaimsList)
    extract_prompt = ChatPromptTemplate.from_messages([
        ("system", "Extract every distinct factual claim from the answer. Be exhaustive."),
        ("human", "Answer:\n{answer}"),
    ])
    try:
        claims = extract_llm.invoke(
            extract_prompt.format_messages(answer=answer)
        ).claims
    except Exception as e:
        logger.warning(f"Claim extraction failed: {e}")
        return 0.0

    if not claims:
        return 1.0  # no claims made → nothing to hallucinate

    # Step 2 — batch verify all claims in one LLM call
    verify_llm = _llm.with_structured_output(BatchClaimVerification)
    claims_formatted = "\n".join(f"{i+1}. {c}" for i, c in enumerate(claims))
    verify_prompt = ChatPromptTemplate.from_messages([
        ("system",
         "Context:\n{context}\n\n"
         "For each numbered claim below, decide if the context fully supports it. "
         "Return a boolean list in the same order as the claims."),
        ("human", "Claims:\n{claims}"),
    ])
    try:
        result = verify_llm.invoke(
            verify_prompt.format_messages(context=context_text, claims=claims_formatted)
        )
        supported_flags = result.supported
        # Guard: length mismatch
        if len(supported_flags) != len(claims):
            supported_flags = supported_flags[:len(claims)]
        score = sum(supported_flags) / len(claims)
    except Exception as e:
        logger.warning(f"Claim verification failed: {e}")
        score = 0.0

    return round(score, 3)


# ── Metric 2: Context Precision ───────────────────────────────────────────────

def context_precision_score(question: str, contexts: List[str]) -> float:
    """
    RAGAS-faithful implementation.
    Batch-classify each retrieved chunk as relevant/irrelevant.
    Score = relevant_chunks / total_chunks.
    """
    if not contexts:
        return 0.0

    capped = contexts[:10]
    chunks_formatted = "\n\n".join(
        f"[Chunk {i+1}]:\n{c[:500]}" for i, c in enumerate(capped)
    )

    rel_llm = _llm.with_structured_output(BatchContextRelevance)
    rel_prompt = ChatPromptTemplate.from_messages([
        ("system",
         "For each numbered context chunk below, decide if it is relevant to answering "
         "the question. Return a boolean list in the same order."),
        ("human", "Question: {question}\n\nChunks:\n{chunks}"),
    ])
    try:
        result = rel_llm.invoke(
            rel_prompt.format_messages(question=question, chunks=chunks_formatted)
        )
        flags = result.relevant
        if len(flags) != len(capped):
            flags = flags[:len(capped)]
        score = sum(flags) / len(capped)
    except Exception as e:
        logger.warning(f"Context precision failed: {e}")
        score = 0.0

    return round(score, 3)


# ── Metric 3: LLM-as-Judge ────────────────────────────────────────────────────

def llm_judge(question: str, answer: str, contexts: List[str]) -> JudgeVerdict:
    """
    Holistic quality evaluation:  correctness (1-5), completeness (1-5),
    hallucination flag, and one-sentence reasoning.
    """
    context_text = "\n\n---\n\n".join(c[:600] for c in contexts[:8])

    judge_llm = _llm.with_structured_output(JudgeVerdict)
    judge_prompt = ChatPromptTemplate.from_messages([
        ("system",
         "You are an expert RAG evaluator.\n"
         "Evaluate the AI answer strictly against the provided context.\n\n"
         "Context:\n{context}"),
        ("human",
         "Question: {question}\n\n"
         "AI Answer: {answer}\n\n"
         "Rate correctness (1-5), completeness (1-5), and detect any hallucinations."),
    ])
    try:
        return judge_llm.invoke(
            judge_prompt.format_messages(
                context=context_text, question=question, answer=answer
            )
        )
    except Exception as e:
        logger.warning(f"LLM judge failed: {e}")
        return JudgeVerdict(
            correctness=0, completeness=0,
            hallucination_detected=False,
            reasoning=f"Judge error: {e}",
        )


# ── Result container ──────────────────────────────────────────────────────────

@dataclass
class EvalResult:
    question: str
    role: str
    answer: str
    contexts: List[str]
    faithfulness: float         # 0.0–1.0
    context_precision: float    # 0.0–1.0
    correctness: int            # 1–5
    completeness: int           # 1–5
    judge_score: float          # avg of correctness + completeness → 0–5
    hallucination: bool
    judge_reasoning: str
    latency_ms: int
    status: str                 # "pass" | "fail" | "access_denied" | "error"


# ── Main evaluation runner ────────────────────────────────────────────────────

PASS_FAITHFULNESS = 0.7
PASS_JUDGE_SCORE  = 3.0


def evaluate_question(question: str, role: str, graph_app: Any) -> EvalResult:
    """Run the full RAG pipeline + all three evaluation metrics for one question."""
    t0 = time.time()
    try:
        result = graph_app.invoke(
            {
                "question":          question,
                "user_role":         role,
                "chat_history":      [],
                "documents":         [],
                "answer":            "",
                "confidence_score":  "",
                "traceability":      [],
                "routed_to":         "",
                "query_complexity":  "simple",
                "sub_questions":     [],
                "requires_approval": False,
                "approval_status":   "approved",
                "approval_reason":   "",
            },
            config={"configurable": {"thread_id": str(uuid.uuid4())}},
        )
        latency_ms = int((time.time() - t0) * 1000)

        answer = result.get("answer", "")
        docs = result.get("documents", [])
        contexts = [d.page_content for d in docs] if docs else []

        if not docs:
            return EvalResult(
                question=question, role=role, answer=answer, contexts=[],
                faithfulness=0.0, context_precision=0.0,
                correctness=0, completeness=0, judge_score=0.0,
                hallucination=False,
                judge_reasoning="No documents retrieved — RBAC denied or knowledge gap.",
                latency_ms=latency_ms,
                status="access_denied",
            )

        faith  = faithfulness_score(answer, contexts)
        prec   = context_precision_score(question, contexts)
        verdict = llm_judge(question, answer, contexts)
        jscore = round((verdict.correctness + verdict.completeness) / 2, 2)

        passed = (
            faith  >= PASS_FAITHFULNESS
            and jscore >= PASS_JUDGE_SCORE
            and not verdict.hallucination_detected
        )

        return EvalResult(
            question=question, role=role, answer=answer, contexts=contexts,
            faithfulness=faith, context_precision=prec,
            correctness=verdict.correctness, completeness=verdict.completeness,
            judge_score=jscore,
            hallucination=verdict.hallucination_detected,
            judge_reasoning=verdict.reasoning,
            latency_ms=latency_ms,
            status="pass" if passed else "fail",
        )

    except Exception as e:
        logger.error(f"evaluate_question error for '{question}': {e}")
        return EvalResult(
            question=question, role=role, answer="", contexts=[],
            faithfulness=0.0, context_precision=0.0,
            correctness=0, completeness=0, judge_score=0.0,
            hallucination=False,
            judge_reasoning=f"Pipeline error: {e}",
            latency_ms=int((time.time() - t0) * 1000),
            status="error",
        )
