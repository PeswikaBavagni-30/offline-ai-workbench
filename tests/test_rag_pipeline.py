from unittest.mock import MagicMock, patch

import chromadb
import pytest
from fastapi.testclient import TestClient

from backend import vector_store
from backend.chunker import create_chunks
from backend.main import app

client = TestClient(app)


def test_chunks_overlap_and_cover_text():
    text = " ".join(f"word{i}" for i in range(2000))
    chunks = create_chunks(text, chunk_size=500, overlap=100)
    assert all(len(c) <= 500 for c in chunks)
    assert chunks[0].split()[0] == "word0" and chunks[-1].split()[-1] == "word1999"
    # consecutive chunks share text
    assert chunks[0].split()[-1] in chunks[1]


def test_chunker_handles_empty_text():
    assert create_chunks("") == []


@pytest.fixture
def temp_collection(tmp_path, monkeypatch):
    collection = chromadb.PersistentClient(path=str(tmp_path)).get_or_create_collection("test")
    monkeypatch.setattr(vector_store, "_collection", collection)
    monkeypatch.setattr("backend.main.config.DOCUMENTS_DIR", str(tmp_path / "docs"))
    return collection


def fake_embeddings(texts):
    return [[float(len(t)), 1.0, 0.5] for t in texts]


@patch("backend.routes.srs.create_embeddings", side_effect=fake_embeddings)
def test_reupload_replaces_previous_version(_mock, temp_collection):
    long_text = ("The system shall do things. " * 200).encode()
    first = client.post("/upload-srs", files={"file": ("spec.txt", long_text, "text/plain")})
    assert first.status_code == 200, first.text
    assert first.json()["chunks"] > 1

    second = client.post("/upload-srs", files={"file": ("spec.txt", b"Short new version of the SRS.", "text/plain")})
    assert second.status_code == 200, second.text  # used to fail with duplicate IDs
    assert temp_collection.count() == 1


def test_upload_rejects_unsupported_type(temp_collection):
    response = client.post("/upload-srs", files={"file": ("virus.exe", b"MZ", "application/octet-stream")})
    assert response.status_code == 400


@patch("backend.rag.create_embedding", return_value=[1.0, 1.0, 0.5])
@patch("backend.ai.chat")
def test_ask_filters_by_document(mock_chat, _emb, temp_collection):
    vector_store.replace_document("a.txt", ["Alpha requirement"], [[1.0, 1.0, 0.5]])
    vector_store.replace_document("b.txt", ["Beta requirement"], [[1.0, 1.0, 0.5]])
    mock_chat.return_value.message = MagicMock(content="Answer")

    data = client.post("/ask", json={"question": "What?", "source": "b.txt"}).json()
    assert data["sources"] == ["b.txt"]
    prompt = mock_chat.call_args.kwargs["messages"][0]["content"]
    assert "Beta requirement" in prompt and "Alpha requirement" not in prompt
    assert mock_chat.call_args.kwargs["think"] is False


@patch("backend.rag.create_embedding", return_value=[1.0, 1.0, 0.5])
def test_ask_without_documents(_emb, temp_collection):
    data = client.post("/ask", json={"question": "Anything?"}).json()
    assert "No SRS content" in data["answer"]
