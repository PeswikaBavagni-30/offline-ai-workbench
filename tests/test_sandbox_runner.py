"""The runner service, started in-process and used through SANDBOX_URL."""

import threading
from http.server import ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.main import app
from sandbox_runner import server as runner

client = TestClient(app)


@pytest.fixture
def runner_url(monkeypatch):
    monkeypatch.setattr(runner, "TOKEN", "s3cret-token")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), runner.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    monkeypatch.setattr(config, "SANDBOX_URL", url)
    monkeypatch.setattr(config, "SANDBOX_TOKEN", "s3cret-token")
    yield url
    httpd.shutdown()


def test_code_runs_in_the_runner(runner_url):
    result = client.post("/run-code", json={"code": "print(6 * 7)"}).json()
    assert result["output"].strip() == "42"
    assert result["sandbox"] == "container"


def test_tests_run_in_the_runner(runner_url):
    result = client.post("/run-tests", json={
        "code": "def double(x):\n    return 2 * x\n",
        "tests": "from main import double\n\ndef test_double():\n    assert double(2) == 4\n",
    }).json()
    assert result["passed"] == 1 and result["sandbox"] == "container"


def test_health_reports_container_mode(runner_url):
    security = client.get("/health").json()["security"]
    assert security["sandbox_mode"] == "container" and security["sandbox_reachable"] is True


def test_wrong_token_is_rejected(runner_url, monkeypatch):
    monkeypatch.setattr(config, "SANDBOX_TOKEN", "wrong")
    result = client.post("/run-code", json={"code": "print(1)"}).json()
    assert "HTTP 401" in result["error"]
    assert result["output"] == ""


def test_unreachable_runner_is_reported(monkeypatch):
    monkeypatch.setattr(config, "SANDBOX_URL", "http://127.0.0.1:9")
    result = client.post("/run-code", json={"code": "print(1)"}).json()
    assert "unreachable" in result["error"]
    assert client.get("/health").json()["security"]["sandbox_reachable"] is False
