from __future__ import annotations
"""
Vector Store — ChromaDB Implementation (PRD §3.1 — FR19/FR20)

Provides retrieval-augmented generation context using a local ChromaDB
vector store. Every ingested chunk is timestamped so retrieved context
can be flagged as potentially stale (FR20).

Collection schema:
    - id: unique chunk identifier
    - document: the text content of the chunk
    - metadata:
        - source: original file path
        - doc_type: "app_flow" | "coding_standards" | "past_bug"
        - ingested_at: ISO timestamp of ingestion
        - build_version: the BUILD_VERSION at ingestion time
"""

import hashlib
import logging
import os
from datetime import datetime, timezone
from typing import Optional

import chromadb
from chromadb.config import Settings as ChromaSettings

from config.settings import settings

logger = logging.getLogger(__name__)

# ── Persist path for Chroma data ─────────────────────────────
CHROMA_PERSIST_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "rag", "chroma_data"
)
COLLECTION_NAME = "test_agent_knowledge"


class VectorStore:
    """ChromaDB-backed vector store for RAG-grounded agent queries (FR19/FR20)."""

    def __init__(self, persist_dir: str | None = None):
        persist_dir = persist_dir or settings.RAG_PERSIST_DIR or CHROMA_PERSIST_DIR
        os.makedirs(persist_dir, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=persist_dir,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
        logger.info(
            f"VectorStore initialised — collection '{COLLECTION_NAME}', "
            f"persist dir: {persist_dir}, "
            f"current count: {self._collection.count()}"
        )

    # ── Ingest ───────────────────────────────────────────────────

    def ingest(self, documents: list[dict]) -> dict:
        """
        Ingest documents into the ChromaDB vector store.

        Each document dict must have:
            content: str  — the text to embed
            metadata: dict — arbitrary metadata (will be merged with
                             auto-generated fields: ingested_at, build_version)
            source: str — file path or identifier

        Returns:
            Stats dict: count, index_version (BUILD_VERSION), timestamp.
        """
        now = datetime.now(timezone.utc).isoformat()
        build_version = settings.BUILD_VERSION

        ids = []
        texts = []
        metadatas = []

        for doc in documents:
            content = doc["content"]
            source = doc.get("source", "unknown")
            meta = dict(doc.get("metadata", {}))

            # Deterministic ID from content hash + source
            chunk_id = hashlib.sha256(
                f"{source}:{content[:200]}".encode()
            ).hexdigest()[:16]

            meta.update({
                "source": source,
                "ingested_at": now,
                "build_version": build_version,
            })

            ids.append(chunk_id)
            texts.append(content)
            metadatas.append(meta)

        # Upsert — idempotent re-ingestion
        self._collection.upsert(
            ids=ids,
            documents=texts,
            metadatas=metadatas,
        )

        logger.info(
            f"Ingested {len(ids)} chunks (build_version={build_version})"
        )

        return {
            "count": len(ids),
            "total_in_collection": self._collection.count(),
            "build_version": build_version,
            "ingested_at": now,
        }

    # ── Query ────────────────────────────────────────────────────

    def query(
        self,
        query_text: str,
        top_k: int = 5,
        filters: Optional[dict] = None,
    ) -> list[dict]:
        """
        Retrieve the most relevant documents for a query.

        Returns a list of dicts:
            content, metadata, score, is_stale, staleness_warning
        """
        where_filter = None
        if filters:
            # Build Chroma where filter from simple key=value dict
            conditions = []
            for key, value in filters.items():
                if isinstance(value, (list, tuple, set)):
                    conditions.append({key: {"$in": list(value)}})
                else:
                    conditions.append({key: {"$eq": value}})
            if len(conditions) == 1:
                where_filter = conditions[0]
            elif len(conditions) > 1:
                where_filter = {"$and": conditions}

        try:
            results = self._collection.query(
                query_texts=[query_text],
                n_results=min(top_k, self._collection.count() or 1),
                where=where_filter,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as e:
            logger.warning(f"VectorStore query failed: {e}")
            return []

        if not results or not results.get("documents"):
            return []

        documents = results["documents"][0]
        metadatas = results["metadatas"][0]
        distances = results["distances"][0]

        output = []
        current_build = settings.BUILD_VERSION

        for doc, meta, dist in zip(documents, metadatas, distances):
            # FR20: Staleness detection — two independent signals:
            #   1. the chunk was indexed under a different BUILD_VERSION
            #   2. the source document changed on disk since it was indexed
            is_stale, staleness_warning = staleness_of(meta, current_build)

            # Chroma returns cosine distance (0=identical, 2=opposite)
            # Convert to similarity score (0–1)
            similarity = max(0.0, 1.0 - dist)

            output.append({
                "content": doc,
                "metadata": meta,
                "score": round(similarity, 4),
                "is_stale": is_stale,
                "staleness_warning": staleness_warning,
            })

        return output

    # ── Admin helpers ────────────────────────────────────────────

    def delete_source(self, source: str) -> None:
        """Remove all chunks of one source document (before re-indexing it)."""
        try:
            self._collection.delete(where={"source": {"$eq": source}})
        except Exception as e:
            logger.debug(f"delete_source({source}) skipped: {e}")

    def count(self) -> int:
        """Return the number of chunks in the collection."""
        return self._collection.count()

    def reset(self) -> dict:
        """Delete and recreate the collection. Destructive."""
        self._client.delete_collection(COLLECTION_NAME)
        self._collection = self._client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
        logger.info("VectorStore reset — collection cleared.")
        return {"status": "reset", "count": 0}


def file_content_hash(path: str) -> str | None:
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:16]
    except OSError:
        return None


def staleness_of(meta: dict, current_build: str | None = None) -> tuple[bool, str | None]:
    """Return (is_stale, warning) for a chunk's metadata (FR20)."""
    current_build = settings.BUILD_VERSION if current_build is None else current_build
    reasons = []
    chunk_build = meta.get("build_version", "")
    if current_build and chunk_build != current_build:
        reasons.append(f"indexed at build '{chunk_build}' but current build is '{current_build}'")
    indexed_hash = meta.get("file_hash")
    filename = meta.get("filename") or meta.get("source")
    if indexed_hash and filename:
        current_hash = file_content_hash(os.path.join(settings.RAG_CORPUS_DIR, filename))
        if current_hash is None:
            reasons.append("source document no longer exists")
        elif current_hash != indexed_hash:
            reasons.append("source document changed since it was indexed (re-ingest needed)")
    if not reasons:
        return False, None
    return True, "⚠️ Possibly stale: " + "; ".join(reasons) + "."


# ── Module-level singleton ───────────────────────────────────
_vector_store: VectorStore | None = None


def get_vector_store() -> VectorStore:
    """Lazy singleton for the VectorStore."""
    global _vector_store
    if _vector_store is None:
        _vector_store = VectorStore()
    return _vector_store
