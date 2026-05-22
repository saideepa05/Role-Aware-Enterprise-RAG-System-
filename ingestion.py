import os
import sys
import json
import logging
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
from langchain_community.document_loaders import TextLoader, CSVLoader, PyPDFLoader
from langchain_community.vectorstores import FAISS
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
load_dotenv(env_path)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
FAISS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "faiss_db")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def load_and_chunk() -> list[Document]:
    docs = []

    # HR Policies (Text) — all roles
    hr_path = os.path.join(DATA_DIR, "hr_policies.txt")
    if os.path.exists(hr_path):
        try:
            hr_docs = TextLoader(hr_path, encoding="utf-8").load()
            for doc in hr_docs:
                doc.metadata.update({
                    "access_hr": True, "access_finance": True,
                    "access_engineering": True, "access_exec": True,
                    "access_sales": True, "source_type": "hr_policy",
                })
            docs.extend(hr_docs)
            logger.info(f"Loaded {len(hr_docs)} HR policy doc(s).")
        except Exception as e:
            logger.error(f"Failed to load HR policies: {e}")

    # Financial Data (CSV) — Finance + Exec only
    fin_path = os.path.join(DATA_DIR, "financial_q3.csv")
    if os.path.exists(fin_path):
        try:
            fin_docs = CSVLoader(fin_path).load()
            for doc in fin_docs:
                doc.metadata.update({
                    "access_finance": True, "access_exec": True,
                    "source_type": "financial_report",
                })
            docs.extend(fin_docs)
            logger.info(f"Loaded {len(fin_docs)} financial record(s).")
        except Exception as e:
            logger.error(f"Failed to load financial data: {e}")

    # Server Logs (JSON) — Engineering + Exec
    log_path = os.path.join(DATA_DIR, "server_logs.json")
    if os.path.exists(log_path):
        try:
            with open(log_path, "r") as f:
                logs = json.load(f)
            for log in logs:
                content = (
                    f"Time: {log.get('timestamp', 'N/A')} | "
                    f"Level: {log.get('level', 'N/A')} | "
                    f"Service: {log.get('service', 'N/A')} | "
                    f"Msg: {log.get('message', 'N/A')}"
                )
                docs.append(Document(
                    page_content=content,
                    metadata={
                        "access_engineering": True, "access_exec": True,
                        "source_type": "server_log", "source": log_path,
                    },
                ))
            logger.info(f"Loaded {len(logs)} server log entries.")
        except Exception as e:
            logger.error(f"Failed to load server logs: {e}")

    # CRM PDF — Sales + Finance + Exec
    pdf_path = os.path.join(DATA_DIR, "Asdon-CRM-Business-Management-Solutions.pdf")
    if os.path.exists(pdf_path):
        try:
            pdf_docs = PyPDFLoader(pdf_path).load()
            for doc in pdf_docs:
                doc.metadata.update({
                    "access_sales": True, "access_finance": True,
                    "access_exec": True, "source_type": "crm_pdf",
                    "source": pdf_path,
                })
            docs.extend(pdf_docs)
            logger.info(f"Loaded {len(pdf_docs)} PDF page(s).")
        except Exception as e:
            logger.error(f"Failed to load CRM PDF: {e}")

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
