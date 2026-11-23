import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.main import app, parse_requirement_line
from backend.prompts import parse_fixed_files

client = TestClient(app)

BUGGY_CODE = "def add(a, b):\n    \"\"\"Implements: REQ-001\"\"\"\n    return a - b\n"
FIXED_CODE = "def add(a, b):\n    \"\"\"Implements: REQ-001\"\"\"\n    return a + b\n"
TESTS = "from main import *\n\ndef test_req_001_add():\n    assert add(2, 3) == 5\n"
MATRIX = "| Requirement ID | Requirement | Related Code Function | Related Test Case | Coverage Status |\n|---|---|---|---|---|\n| REQ-001 | Add | add() | test_req_001_add() | Covered |"


def reply(text):
    return SimpleNamespace(message=SimpleNamespace(content=text))


def fake_model(first_code):
    """Answer like the local model, based on which prompt it receives."""
    def chat(model, messages, **kwargs):
        prompt = messages[-1]["content"]
        if "Implement a Python project" in prompt:
            return reply(f"=====FILE: main.py=====\n{first_code}")
        if "project fails" in prompt:
            return reply(f"=====FILE: main.py=====\n{FIXED_CODE}")
        if "Write complete pytest unit tests" in prompt:
            return reply(f"=====FILE: test_main.py=====\n{TESTS}")
        if "traceability" in prompt:
            return reply(MATRIX)
        raise AssertionError(f"unexpected prompt: {prompt[:80]}")
    return chat


def run_auto_build(monkeypatch, first_code, **payload):
    monkeypatch.setattr("backend.ai.chat", fake_model(first_code))
    with client.stream("POST", "/auto-build", json={"requirements": "REQ-001: The system shall add two numbers.", **payload}) as response:
        assert response.status_code == 200
        return [json.loads(line) for line in response.iter_lines() if line]


def test_auto_build_happy_path(monkeypatch):
    events = run_auto_build(monkeypatch, FIXED_CODE)
    result = events[-1]
    assert result["type"] == "result"
    assert result["success"] is True
    assert result["fix_attempts"] == 0
    assert result["test_results"]["passed"] == 1
    assert "Covered" in result["traceability"]
    steps = [(e["step"], e["status"]) for e in events if e["type"] == "step"]
    assert ("code", "done") in steps and ("tests", "done") in steps and ("traceability", "done") in steps


def test_auto_build_fixes_failing_code(monkeypatch):
    events = run_auto_build(monkeypatch, BUGGY_CODE)
    statuses = [(e["step"], e["status"]) for e in events if e["type"] == "step"]
    assert ("run", "failed") in statuses
    assert ("fix", "done") in statuses
    result = events[-1]
    assert result["success"] is True
    assert result["fix_attempts"] == 1
    assert "a + b" in result["code"]


def test_auto_build_gives_up_after_max_attempts(monkeypatch):
    events = run_auto_build(monkeypatch, BUGGY_CODE, max_fix_attempts=0)
    assert events[-1]["success"] is False
    assert not any(e.get("step") == "fix" for e in events)


def test_auto_build_reports_model_errors(monkeypatch):
    def broken(**kwargs):
        raise ConnectionError("ollama down")
    monkeypatch.setattr("backend.ai.chat", broken)
    with client.stream("POST", "/auto-build", json={"requirements": "REQ-001: x"}) as response:
        events = [json.loads(line) for line in response.iter_lines() if line]
    assert events[-1]["type"] == "error"
    assert "ollama down" in events[-1]["detail"]


def test_extract_requirements_dedupes_and_numbers(monkeypatch):
    answers = iter([
        "- FR-1: The system shall let users register an account.\n- The system shall send a welcome email.\nIntro text",
        "- The system shall send a welcome email.\n- The system shall encrypt passwords at rest.",
    ])
    monkeypatch.setattr("backend.ai.chat", lambda **kwargs: reply(next(answers)))
    # ~12k chars = two 8k windows, both containing requirement language
    srs = ("The system shall register users. " * 250) + ("Passwords must be secure. " * 250)
    data = client.post("/extract-requirements", json={"text": srs}).json()
    assert data["count"] == 3
    lines = data["requirements"].splitlines()
    assert lines[0] == "REQ-001: The system shall let users register an account. (SRS FR-1)"
    assert lines[2].startswith("REQ-003: The system shall encrypt passwords")


def test_extract_requirements_needs_input():
    assert client.post("/extract-requirements", json={}).status_code == 400
    assert client.post("/extract-requirements", json={"source": "missing.pdf"}).status_code == 404


def test_parse_requirement_line():
    assert parse_requirement_line("Intro paragraph") is None
    assert parse_requirement_line("- NONE") is None
    assert parse_requirement_line("2. The system shall log in users.") == "The system shall log in users."


def test_parse_fixed_files():
    files = parse_fixed_files("=====FILE: main.py=====\nx = 1\n=====FILE: test_main.py=====\ndef test(): pass")
    assert files == {"main.py": "x = 1", "test_main.py": "def test(): pass"}


def test_fix_code_endpoint(monkeypatch):
    monkeypatch.setattr("backend.ai.chat", fake_model(BUGGY_CODE))
    data = client.post("/fix-code", json={"code": BUGGY_CODE, "error": "assert -1 == 5", "tests": TESTS}).json()
    assert "a + b" in data["code"]
    assert data["tests_changed"] is False


def test_streaming_endpoint_yields_text(monkeypatch):
    def streaming_chat(model, messages, stream=False, **kwargs):
        assert stream is True
        return iter([reply("# Docs"), reply("\nHello"), reply(" world")])
    monkeypatch.setattr("backend.ai.chat", streaming_chat)
    response = client.post("/stream/generate-documentation", json={"code": "x = 1"})
    assert response.status_code == 200
    assert response.text == "# Docs\nHello world"


def test_streaming_endpoint_reports_errors(monkeypatch):
    def broken(**kwargs):
        raise ConnectionError("ollama down")
    monkeypatch.setattr("backend.ai.chat", broken)
    response = client.post("/stream/analyze-code", json={"code": "x = 1"})
    assert "ollama down" in response.text


def test_extraction_skips_windows_without_requirements(monkeypatch):
    calls = []
    monkeypatch.setattr("backend.ai.chat", lambda **kw: calls.append(1) or reply("- The system shall do one thing."))
    srs = ("Background and history of the company. " * 220) + ("The system shall export reports. " * 50)
    data = client.post("/extract-requirements", json={"text": srs}).json()
    assert data["count"] == 1
    assert data["skipped_windows"] >= 1
    assert len(calls) == 1  # only the window with requirement language reached the model


def test_streaming_extraction_reports_progress(monkeypatch):
    monkeypatch.setattr("backend.ai.chat", lambda **kw: reply("- The system shall stream progress."))
    srs = "The system shall work. " * 800  # ~18k chars, three windows
    with client.stream("POST", "/stream/extract-requirements", json={"text": srs}) as response:
        events = [json.loads(line) for line in response.iter_lines() if line]
    assert events[0]["type"] == "start" and events[0]["windows"] == 3
    assert [e["window"] for e in events if e["type"] == "progress"] == [1, 2, 3]
    assert events[-1]["type"] == "result" and events[-1]["count"] == 1


def test_extraction_reads_beyond_the_old_48k_limit(monkeypatch):
    seen = []
    monkeypatch.setattr("backend.ai.chat", lambda **kw: seen.append(kw["messages"][-1]["content"]) or reply("NONE"))
    srs = ("Filler without keywords. " * 3000) + "The system shall be found at the end."
    assert len(srs) > 48_000
    client.post("/extract-requirements", json={"text": srs})
    assert any("found at the end" in prompt for prompt in seen)
