import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.main import app
from backend.sandbox import check_security

client = TestClient(app)


@pytest.mark.parametrize("code", [
    "m = __import__('o' + 's')",
    "import os\nf = getattr(os, 'sys' + 'tem')",
    "print(().__class__.__bases__[0].__subclasses__())",
    "import os\nos.__dict__['system']('id')",
    "import sys\nsys.modules['os']",
    "import importlib\nimportlib.import_module('subprocess')",
    "from os import system",
    "import os\nprint(os.environ)",
    "eval('1+1')",
    "open('/etc/passwd').read()",
    "import urllib.request",
])
def test_escape_attempts_are_blocked(code):
    is_safe, message = check_security(code)
    assert not is_safe
    assert "Security Warning" in message


@pytest.mark.parametrize("code", [
    "# we never use subprocess or socket here\nprint('hi')",
    "class A:\n    def __repr__(self):\n        return self.__class__.__name__",
    "import math, json, os.path\nprint(math.sqrt(4))",
    "if __name__ == '__main__':\n    print('run')",
])
def test_normal_code_is_allowed(code):
    assert check_security(code) == (True, "")


def test_infinite_loop_times_out():
    data = client.post("/run-code", json={"code": "while True:\n    pass"}).json()
    assert data["returncode"] == -1
    assert "time limit exceeded" in data["error"]


def test_run_code_returns_stdout_and_stderr_and_time():
    code = "print('before')\nraise ValueError('boom')"
    data = client.post("/run-code", json={"code": code}).json()
    assert "before" in data["output"]
    assert "ValueError: boom" in data["error"]
    assert data["execution_time"] > 0


def test_child_process_has_no_secrets(monkeypatch):
    monkeypatch.setenv("SUPER_SECRET_TOKEN", "leak-me")
    code = "import json\nprint(len(open('main.py').read()) > 0)"
    data = client.post("/run-code", json={"code": code}).json()
    assert data["output"].strip() == "True"
    assert "leak-me" not in data["output"]


def test_code_execution_can_be_disabled(monkeypatch):
    monkeypatch.setattr(config, "ENABLE_CODE_EXECUTION", False)
    assert client.post("/run-code", json={"code": "print(1)"}).status_code == 403
    assert client.post("/run-tests", json={"code": "x=1", "tests": "def test_x(): pass"}).status_code == 403


def test_api_key_required_when_configured(monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "s3cret")
    assert client.get("/projects").status_code == 401
    assert client.get("/projects", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/projects", headers={"X-API-Key": "s3cret"}).status_code == 200
    # Public endpoints stay open for health checks
    assert client.get("/").status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get("/health").json()["auth_required"] is True


def test_invalid_project_names_rejected():
    for name in ["../etc", ".hidden", "a/b"]:
        response = client.post("/save-project", json={"project_name": name, "code": "x=1"})
        assert response.status_code in (400, 404), name


def test_git_requires_a_project():
    assert client.post("/git/commit", json={"project_name": "", "message": "x"}).status_code == 422
    assert client.post("/git/init", json={"project_name": "does_not_exist_123"}).status_code == 404
