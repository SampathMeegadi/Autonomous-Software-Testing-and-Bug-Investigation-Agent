from __future__ import annotations
"""
Shared RAG retrieval for all agents (FR19, FR20).

Retrieval is scoped to the target under test: a document is eligible when its
`applies_to` origin matches the target's origin or is "*" (general knowledge).
"""

import logging
from urllib.parse import urlparse

from config.settings import settings

logger = logging.getLogger(__name__)


_LOOPBACK = {"127.0.0.1", "[::1]", "::1"}


def origin_of(url: str | None) -> str | None:
    """scheme://host[:port], lower-cased; loopback addresses are normalized to 'localhost'."""
    if not url:
        return None
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if host in _LOOPBACK:
        host = "localhost"
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme.lower()}://{host}{port}"


def retrieve(query: str, target_url: str | None = None, top_k: int | None = None,
             doc_types: list[str] | None = None, max_chars: int = 2600) -> dict:
    """
    Return {"chunks": [...], "has_stale": bool, "rag_enabled": bool, "error"?: str}.
    Each chunk: content, source, doc_type, applies_to, score, is_stale, staleness_warning.
    """
    try:
        from rag.vector_store import get_vector_store

        store = get_vector_store()
        if store.count() == 0:
            return {"chunks": [], "has_stale": False, "rag_enabled": False}

        filters: dict = {}
        origin = origin_of(target_url)
        if origin:
            filters["applies_to"] = [origin, "*"]
        if doc_types:
            filters["doc_type"] = list(doc_types)

        results = store.query(query_text=query or "test", top_k=top_k or settings.RAG_TOP_K,
                              filters=filters or None)
        chunks = []
        for r in results:
            meta = r.get("metadata", {})
            chunk = {
                "content": (r.get("content") or "")[:max_chars],
                "source": meta.get("source", "unknown"),
                "doc_type": meta.get("doc_type", "general"),
                "applies_to": meta.get("applies_to", "*"),
                "score": r.get("score", 0.0),
                "is_stale": bool(r.get("is_stale")),
            }
            if r.get("staleness_warning"):
                chunk["staleness_warning"] = r["staleness_warning"]
            chunks.append(chunk)
        return {
            "chunks": chunks,
            "has_stale": any(c["is_stale"] for c in chunks),
            "rag_enabled": True,
        }
    except Exception as e:
        logger.warning(f"RAG retrieval failed (non-fatal): {e}")
        return {"chunks": [], "has_stale": False, "rag_enabled": False, "error": str(e)}


def format_for_prompt(chunks: list[dict], per_chunk_chars: int = 2600) -> str:
    """Render retrieved chunks for an LLM prompt, labelled by source so the model can cite them."""
    from llm.redactor import truncate_for_llm

    parts = []
    for c in chunks:
        stale = " [POSSIBLY STALE]" if c.get("is_stale") else ""
        parts.append(f"--- source: {c['source']} ({c['doc_type']}){stale} ---\n"
                     f"{truncate_for_llm(c['content'], max_chars=per_chunk_chars)}")
    return "\n".join(parts)


def summarize(rag_context: dict) -> dict:
    chunks = rag_context.get("chunks", [])
    return {
        "chunks_used": len(chunks),
        "has_stale": rag_context.get("has_stale", False),
        "rag_enabled": rag_context.get("rag_enabled", False),
        "chunk_sources": sorted({c.get("source", "unknown") for c in chunks}),
        "chunks": chunks,
    }
