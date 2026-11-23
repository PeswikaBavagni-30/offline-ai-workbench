import chromadb

from backend.config import CHROMA_PATH

_client = None
_collection = None


def get_collection():
    """Open the ChromaDB collection lazily (keeps imports cheap and testable)."""
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(path=CHROMA_PATH)
        _collection = _client.get_or_create_collection(name="src_documents")
    return _collection


def replace_document(source: str, chunks: list[str], embeddings: list[list[float]]) -> None:
    """Index a document, replacing any previous version with the same name.

    Re-uploading a file used to fail because chunk IDs already existed; now the
    old chunks are deleted first (also removes leftovers when the new version
    is shorter).
    """
    collection = get_collection()
    collection.delete(where={"source": source})
    if not chunks:
        return
    collection.add(
        ids=[f"{source}::{index}" for index in range(len(chunks))],
        documents=chunks,
        embeddings=embeddings,
        metadatas=[{"source": source, "chunk": index} for index in range(len(chunks))],
    )


def search_chunks(query_embedding, n_results: int = 4, source: str | None = None) -> list[dict]:
    """Return the closest chunks as [{"text", "source", "chunk"}], optionally
    restricted to one uploaded document."""
    collection = get_collection()
    kwargs = {"query_embeddings": [query_embedding], "n_results": n_results}
    if source:
        kwargs["where"] = {"source": source}
    results = collection.query(**kwargs)
    documents = (results.get("documents") or [[]])[0]
    metadatas = (results.get("metadatas") or [[]])[0] or [{}] * len(documents)
    return [
        {"text": text, "source": (meta or {}).get("source", ""), "chunk": (meta or {}).get("chunk")}
        for text, meta in zip(documents, metadatas)
    ]


def list_sources() -> list[str]:
    collection = get_collection()
    metadatas = collection.get(include=["metadatas"]).get("metadatas") or []
    return sorted({m.get("source") for m in metadatas if m and m.get("source")})
