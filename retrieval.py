import os
import sys
import logging
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from langchain_community.vectorstores import FAISS
from langchain_openai import OpenAIEmbeddings
from langchain_core.documents import Document

FAISS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "faiss_db")

logger = logging.getLogger(__name__)

_vectorstore_cache: FAISS | None = None


def get_vectorstore() -> FAISS:
    """Load and cache the FAISS vector store (loaded once per process)."""
    global _vectorstore_cache
    if _vectorstore_cache is not None:
        return _vectorstore_cache
    if not os.path.exists(FAISS_PATH):
        raise FileNotFoundError(
            f"FAISS index not found at {FAISS_PATH}. Run ingestion.py first."
        )
    try:
        embeddings = OpenAIEmbeddings()
        _vectorstore_cache = FAISS.load_local(
            FAISS_PATH, embeddings, allow_dangerous_deserialization=True
        )
        logger.info("FAISS vector store loaded from disk.")
        return _vectorstore_cache
    except Exception as e:
        raise RuntimeError(f"Failed to load FAISS index: {e}") from e


def secure_retrieve(query: str, user_role: str, k: int = 15) -> list[Document]:
    """Retrieve documents enforcing RBAC metadata filter."""
    try:
        vectorstore = get_vectorstore()
        rbac_filter = {f"access_{user_role}": True}
        logger.info(f"Retrieving for role='{user_role}' with filter: {rbac_filter}")
        docs = vectorstore.similarity_search(query=query, k=k, filter=rbac_filter)
        logger.info(f"Retrieved {len(docs)} document(s).")
        return docs
    except FileNotFoundError:
        raise
    except Exception as e:
        logger.error(f"Retrieval failed for role='{user_role}': {e}")
        return []


if __name__ == "__main__":
    from dotenv import load_dotenv
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    load_dotenv(env_path)

    print("Testing HR retrieval:")
    for d in secure_retrieve("What is the PTO policy?", "hr"):
        print(f"  - {d.metadata.get('source_type')}: {d.page_content[:60]}...")

    print("\nTesting Finance retrieval:")
    for d in secure_retrieve("What were the Q3 profits?", "finance"):
        print(f"  - {d.metadata.get('source_type')}: {d.page_content[:60]}...")

    print("\nHR asking finance (should return empty):")
    for d in secure_retrieve("What were the Q3 profits?", "hr"):
        print(f"  - {d.metadata.get('source_type')}: {d.page_content[:60]}...")
