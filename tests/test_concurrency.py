import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import ai, config, projects
from backend.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def temp_projects(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS_DIR", str(tmp_path / "projects"))


def reply(text):
    return SimpleNamespace(message=SimpleNamespace(content=text))


def test_simultaneous_saves_from_the_same_revision_cannot_both_win():
    client.post("/save-project", json={"project_name": "race", "files": {"main.py": "v1\n"}})
    barrier = threading.Barrier(8)

    def save(i):
        barrier.wait()  # all threads fire at the same moment
        return client.post("/save-project", json={
            "project_name": "race", "files": {"main.py": f"writer {i}\n"}, "base_revision": 1,
        }).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(save, range(8)))
    assert codes.count(200) == 1 and codes.count(409) == 7
    loaded = client.get("/projects/race").json()
    assert loaded["revision"] == 2 and loaded["files"]["main.py"].startswith("writer ")


def test_saves_are_atomic_no_temp_files_left(tmp_path):
    client.post("/save-project", json={"project_name": "clean", "files": {"a.py": "x\n", "pkg/b.py": "y\n"}})
    folder = projects.project_path("clean")
    leftovers = [name for _root, _dirs, names in __import__("os").walk(folder) for name in names if name.startswith(".tmp-")]
    assert leftovers == []


def test_ai_requests_wait_in_line(monkeypatch):
    monkeypatch.setattr(ai, "_slots", threading.BoundedSemaphore(1))
    monkeypatch.setattr(config, "LLM_QUEUE_TIMEOUT", 0.2)
    started = threading.Event()

    def slow_chat(**kwargs):
        started.set()
        time.sleep(1)
        return reply("done")

    monkeypatch.setattr(ai, "chat", slow_chat)
    worker = threading.Thread(target=lambda: ai.ask_code_model("first"))
    worker.start()
    started.wait()
    with pytest.raises(HTTPException) as busy:
        ai.ask_code_model("second")  # the only slot is taken and the queue timeout is short
    assert busy.value.status_code == 503 and "busy" in busy.value.detail
    worker.join()
    assert ai.ask_code_model("third") == "done"  # the slot was released


def test_cancel_stops_a_streaming_model_call(monkeypatch):
    cancel = threading.Event()
    produced = []
    closed = threading.Event()

    class Stream:
        def __iter__(self):
            for i in range(1000):
                produced.append(i)
                if i == 3:
                    cancel.set()  # e.g. the browser disconnected
                yield reply(f"token{i} ")

        def close(self):
            closed.set()

    monkeypatch.setattr(ai, "chat", lambda **kwargs: Stream())
    with pytest.raises(ai.Cancelled):
        ai.ask_code_model("long job", cancel=cancel)
    assert len(produced) < 10  # stopped right away instead of generating 1000 tokens
    assert closed.is_set()  # the Ollama stream was closed, so the model stops generating


def test_streaming_endpoint_releases_its_slot(monkeypatch):
    monkeypatch.setattr(ai, "_slots", threading.BoundedSemaphore(1))
    monkeypatch.setattr(ai, "chat", lambda **kw: iter([reply("a"), reply("b")]))
    for _ in range(3):  # would hang/fail if the first stream kept the only slot
        assert client.post("/stream/generate-documentation", json={"code": "x = 1"}).text == "ab"
