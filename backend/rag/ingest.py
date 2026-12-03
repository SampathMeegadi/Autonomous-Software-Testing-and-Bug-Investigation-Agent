from __future__ import annotations
"""
RAG Ingestion (FR19, FR20)

Indexes markdown files in RAG_CORPUS_DIR into the ChromaDB vector store.

Each document may start with YAML front matter:

    ---
    doc_type: past_bug            # app_flow | coding_standards | past_bug | general
    applies_to: http://localhost:8080   # target origin this doc describes, or "*" (default)
    ---

`applies_to` scopes retrieval: when agents work on a target origin, they only
receive documents written for that origin plus general ("*") documents, so a
knowledge base about one application never leaks into tests for another.

Each chunk stores the source file's content hash so the store can flag chunks
whose source changed after indexing (FR20).

Usage:
    python -m rag.ingest          # from backend/
"""

import logging
import os
import re
import sys

import yaml

_backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

from config.settings import settings  # noqa: E402
from rag.vector_store import file_content_hash, get_vector_store  # noqa: E402

logger = logging.getLogger(__name__)

VALID_DOC_TYPES = {"app_flow", "coding_standards", "past_bug", "general"}
_FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def normalize_origin(value: str | None) -> str:
    """Normalize an applies_to value to scheme://host[:port] (or '*')."""
    from rag.retrieval import origin_of

    value = (value or "*").strip()
    if value in ("", "*"):
        return "*"
    return origin_of(value) or value.lower().rstrip("/")


def parse_document(content: str) -> tuple[dict, str]:
    """Split optional YAML front matter from markdown body."""
    match = _FRONT_MATTER_RE.match(content)
    if not match:
        return {}, content
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        logger.warning(f"Invalid front matter ignored: {exc}")
        meta = {}
    return (meta if isinstance(meta, dict) else {}), content[match.end():]


MAX_CHUNK_CHARS = 2400
MIN_SECTION_CHARS = 400


def _chunk_markdown(content: str) -> list[str]:
    """
    Split markdown into section chunks. Every chunk is prefixed with the document's
    H1 title so it stays meaningful on its own; small sections are merged with the
    next one so short facts (e.g. a test-account table) travel with their context.
    """
    text = content.strip()
    if not text:
        return []
    title_match = re.match(r"^#\s+(.+)$", text, flags=re.MULTILINE)
    title = title_match.group(1).strip() if title_match else ""
    # split at level-2 headings only; ### subsections stay with their parent section
    sections = [s.strip() for s in re.split(r"(?=^##\s)", text, flags=re.MULTILINE) if s.strip()]

    merged: list[str] = []
    buf = ""
    for sec in sections:
        candidate = f"{buf}\n\n{sec}".strip() if buf else sec
        if len(buf) < MIN_SECTION_CHARS and len(candidate) <= MAX_CHUNK_CHARS:
            buf = candidate
        else:
            merged.append(buf)
            buf = sec
    if buf:
        merged.append(buf)

    chunks = []
    for m in merged:
        body = m if (not title or m.startswith("# ")) else f"# {title}\n{m}"
        chunks.append(body[:MAX_CHUNK_CHARS + len(title) + 4])
    return [c for c in chunks if len(c) >= 30] or [text[:MAX_CHUNK_CHARS]]


def ingest_corpus(corpus_dir: str | None = None) -> dict:
    """Ingest all markdown files from the corpus directory into the vector store."""
    corpus_dir = corpus_dir or settings.RAG_CORPUS_DIR
    if not os.path.isdir(corpus_dir):
        logger.warning(f"Corpus directory not found: {corpus_dir}")
        return {"error": f"Corpus directory not found: {corpus_dir}"}

    store = get_vector_store()
    total_chunks = 0
    files_processed = 0

    for filename in sorted(os.listdir(corpus_dir)):
        if not filename.endswith(".md"):
            continue
        filepath = os.path.join(corpus_dir, filename)
        with open(filepath, "r", encoding="utf-8") as f:
            raw = f.read()
        front, body = parse_document(raw)
        doc_type = str(front.get("doc_type", "general")).strip().lower()
        if doc_type not in VALID_DOC_TYPES:
            logger.warning(f"{filename}: unknown doc_type '{doc_type}', using 'general'")
            doc_type = "general"
        applies_to = normalize_origin(front.get("applies_to"))
        file_hash = file_content_hash(filepath) or ""

        documents = [
            {
                "content": chunk,
                "source": filename,
                "metadata": {
                    "doc_type": doc_type,
                    "applies_to": applies_to,
                    "chunk_index": i,
                    "filename": filename,
                    "file_hash": file_hash,
                },
            }
            for i, chunk in enumerate(_chunk_markdown(body))
        ]
        store.delete_source(filename)
        if documents:
            result = store.ingest(documents)
            total_chunks += result["count"]
            files_processed += 1
            logger.info(f"  [{doc_type} @ {applies_to}] {filename}: {result['count']} chunks")

    summary = {
        "files_processed": files_processed,
        "total_chunks": total_chunks,
        "collection_size": store.count(),
        "corpus_dir": corpus_dir,
    }
    logger.info(f"Ingestion complete: {summary}")
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(name)s — %(message)s")
    print(f"Ingestion complete: {ingest_corpus()}")
