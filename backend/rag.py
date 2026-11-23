from backend.config import CHAT_MODEL
from backend.embedding import create_embedding
from backend.llm import ollama_client
from backend.vector_store import search_chunks

NO_DOCUMENT_ANSWER = (
    "No SRS content is indexed yet. Upload an SRS document first, then ask again."
)


def retrieve(question: str, source: str | None = None) -> list[dict]:
    """Return the SRS chunks most relevant to ``question``."""
    return search_chunks(create_embedding(question), source=source)


def build_prompt(question: str, chunks: list[dict]) -> str:
    context = "\n\n---\n\n".join(chunk["text"] for chunk in chunks)
    return f"""Use the following SRS context to answer the question.

SRS Context:
{context}

Question:
{question}

Answer based only on the provided SRS context, using Markdown where it helps
(lists, tables). If the context does not contain the answer, say that the SRS
does not cover it instead of guessing."""


def sources_of(chunks: list[dict]) -> list[str]:
    return sorted({chunk["source"] for chunk in chunks if chunk["source"]})


def answer_question(question: str, source: str | None = None, chat=None) -> dict:
    """Answer a question from the indexed SRS. Returns {"answer", "sources"}."""
    chunks = retrieve(question, source)
    if not chunks:
        return {"answer": NO_DOCUMENT_ANSWER, "sources": []}

    chat = chat or ollama_client.chat
    response = chat(
        model=CHAT_MODEL,
        think=False,
        messages=[{"role": "user", "content": build_prompt(question, chunks)}],
    )
    return {"answer": response.message.content.strip(), "sources": sources_of(chunks)}
