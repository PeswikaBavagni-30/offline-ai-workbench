from backend.config import EMBED_MODEL
from backend.llm import ollama_client


def create_embedding(text: str) -> list[float]:
    return create_embeddings([text])[0]


def create_embeddings(texts: list[str]) -> list[list[float]]:
    """Embed many texts in one request to the local embedding model."""
    if not texts:
        return []
    response = ollama_client.embed(model=EMBED_MODEL, input=texts)
    return [list(vector) for vector in response["embeddings"]]
