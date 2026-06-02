import os
import sys
import json
import logging
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import pandas as pd
from dotenv import load_dotenv
from langchain_community.document_loaders import TextLoader, CSVLoader, PyPDFLoader, Docx2txtLoader
from langchain_community.vectorstores import FAISS
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
load_dotenv(env_path)

DATA_DIR   = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
FAISS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "faiss_db")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

ALL_ROLES = {
    "access_hr": True, "access_finance": True,
    "access_engineering": True, "access_exec": True,
    "access_sales": True, "access_admin": True,
}
FINANCE_EXEC = {"access_finance": True, "access_exec": True, "access_admin": True}
ENG_EXEC     = {"access_engineering": True, "access_exec": True, "access_admin": True}
EXEC_ONLY    = {"access_exec": True, "access_admin": True}


def _load_csv(filename: str, rbac: dict, source_type: str) -> list[Document]:
    path = os.path.join(DATA_DIR, filename)
    if not os.path.exists(path):
        logger.warning(f"File not found: {filename}")
        return []
    try:
        docs = CSVLoader(path).load()
        for doc in docs:
            doc.metadata.update({**rbac, "source_type": source_type})
        logger.info(f"Loaded {len(docs)} row(s) from {filename}.")
        return docs
    except Exception as e:
        logger.error(f"Failed to load {filename}: {e}")
        return []


def _load_text(filename: str, rbac: dict, source_type: str) -> list[Document]:
    path = os.path.join(DATA_DIR, filename)
    if not os.path.exists(path):
        logger.warning(f"File not found: {filename}")
        return []
    try:
        docs = TextLoader(path, encoding="utf-8").load()
        for doc in docs:
            doc.metadata.update({**rbac, "source_type": source_type})
        logger.info(f"Loaded {len(docs)} doc(s) from {filename}.")
        return docs
    except Exception as e:
        logger.error(f"Failed to load {filename}: {e}")
        return []


def _load_json_logs(filename: str, rbac: dict, source_type: str) -> list[Document]:
    path = os.path.join(DATA_DIR, filename)
    if not os.path.exists(path):
        logger.warning(f"File not found: {filename}")
        return []
    try:
        with open(path, "r") as f:
            logs = json.load(f)
        docs = []
        for log in logs:
            fields = {k: log.get(k, "N/A") for k in
                      ["timestamp", "level", "service", "message", "resolution",
                       "affected_users", "downtime_minutes"]}
            content = (
                f"Time: {fields['timestamp']} | Level: {fields['level']} | "
                f"Service: {fields['service']} | Msg: {fields['message']} | "
                f"Resolution: {fields['resolution']} | "
                f"Affected users: {fields['affected_users']} | "
                f"Downtime: {fields['downtime_minutes']} min"
            )
            docs.append(Document(
                page_content=content,
                metadata={**rbac, "source_type": source_type, "source": path},
            ))
        logger.info(f"Loaded {len(docs)} log entries from {filename}.")
        return docs
    except Exception as e:
        logger.error(f"Failed to load {filename}: {e}")
        return []


def _load_xlsx(filename: str, rbac: dict, source_type: str) -> list[Document]:
    path = os.path.join(DATA_DIR, filename)
    if not os.path.exists(path):
        logger.warning(f"File not found: {filename}")
        return []
    try:
        xl = pd.ExcelFile(path)
        docs = []
        for sheet in xl.sheet_names:
            df = xl.parse(sheet).fillna("")
            for _, row in df.iterrows():
                content = f"[Sheet: {sheet}] " + " | ".join(
                    f"{col}: {val}" for col, val in row.items() if val != ""
                )
                docs.append(Document(
                    page_content=content,
                    metadata={**rbac, "source_type": source_type,
                               "source": path, "sheet": sheet},
                ))
        logger.info(f"Loaded {len(docs)} row(s) from {filename} ({len(xl.sheet_names)} sheet(s)).")
        return docs
    except Exception as e:
        logger.error(f"Failed to load {filename}: {e}")
        return []


def _load_pdf(filename: str, rbac: dict, source_type: str) -> list[Document]:
    path = os.path.join(DATA_DIR, filename)
    if not os.path.exists(path):
        logger.warning(f"File not found: {filename}")
        return []
    try:
        docs = PyPDFLoader(path).load()
        for doc in docs:
            doc.metadata.update({**rbac, "source_type": source_type})
        logger.info(f"Loaded {len(docs)} page(s) from {filename}.")
        return docs
    except Exception as e:
        logger.error(f"Failed to load {filename}: {e}")
        return []


def _load_docx(filename: str, rbac: dict, source_type: str) -> list[Document]:
    path = os.path.join(DATA_DIR, filename)
    if not os.path.exists(path):
        logger.warning(f"File not found: {filename}")
        return []
    try:
        docs = Docx2txtLoader(path).load()
        for doc in docs:
            doc.metadata.update({**rbac, "source_type": source_type})
        logger.info(f"Loaded {len(docs)} doc(s) from {filename}.")
        return docs
    except Exception as e:
        logger.error(f"Failed to load {filename}: {e}")
        return []


def load_and_chunk() -> list[Document]:
    docs = []

    # ── HR & People ─────────────────────────────────────────────────────────────
    docs += _load_text("hr_policies.txt",    ALL_ROLES, "hr_policy")
    docs += _load_text("employee_handbook.txt", ALL_ROLES, "employee_handbook")
    docs += _load_docx("it_policy.docx",          ALL_ROLES, "it_policy")
    docs += _load_docx("data_governance_policy.docx", ALL_ROLES, "data_governance_policy")

    # ── Finance ─────────────────────────────────────────────────────────────────
    docs += _load_csv("financial_q1.csv",    FINANCE_EXEC, "financial_report_q1")
    docs += _load_csv("financial_q2.csv",    FINANCE_EXEC, "financial_report_q2")
    docs += _load_csv("financial_q3.csv",    FINANCE_EXEC, "financial_report_q3")
    docs += _load_xlsx("budget_forecast.xlsx", FINANCE_EXEC, "budget_forecast")

    # ── Engineering & Security ──────────────────────────────────────────────────
    docs += _load_json_logs("server_logs.json",          ENG_EXEC, "server_log")
    docs += _load_json_logs("it_security_incidents.json", ENG_EXEC, "security_incident")

    # ── Executive (cross-dept) ──────────────────────────────────────────────────
    docs += _load_text("meeting_transcripts.txt", EXEC_ONLY, "meeting_transcript")

    # ── Sales / CRM ─────────────────────────────────────────────────────────────
    CRM_RBAC = {"access_sales": True, "access_finance": True,
                "access_exec": True, "access_admin": True}
    docs += _load_pdf("Asdon-CRM-Business-Management-Solutions.pdf", CRM_RBAC, "crm_pdf")

    # ── Policy PDFs (all roles) ──────────────────────────────────────────────
    docs += _load_pdf("policy-and-procedure-workbook-update.pdf", ALL_ROLES, "policy_pdf")
    docs += _load_pdf("Unternehmenspolitik_STEP_G_englisch.pdf",  ALL_ROLES, "policy_pdf")

    logger.info(f"Total documents loaded: {len(docs)}")
    if not docs:
        logger.warning("No documents loaded — check DATA_DIR path and file availability.")
        return []

    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
    chunks = splitter.split_documents(docs)
    logger.info(f"Split into {len(chunks)} chunks.")
    return chunks


def ingest_to_faiss(chunks: list[Document]) -> None:
    from langchain_openai import OpenAIEmbeddings
    try:
        embeddings = OpenAIEmbeddings()
        logger.info("Embedding and indexing chunks into FAISS...")
        vectorstore = FAISS.from_documents(chunks, embeddings)
        os.makedirs(FAISS_PATH, exist_ok=True)
        vectorstore.save_local(FAISS_PATH)
        logger.info(f"Ingestion complete. Index saved to {FAISS_PATH}")
    except Exception as e:
        logger.error(f"FAISS ingestion failed: {e}")
        raise


if __name__ == "__main__":
    chunks = load_and_chunk()
    if chunks:
        ingest_to_faiss(chunks)
    else:
        logger.warning("No chunks to ingest.")
