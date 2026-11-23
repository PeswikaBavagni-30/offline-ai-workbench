import pytest
from fastapi.testclient import TestClient

from backend import auth, config
from backend.main import app

CSRF = {"X-Requested-With": "workbench"}


@pytest.fixture(autouse=True)
def accounts_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "accounts")
    monkeypatch.setattr(config, "AUTH_DB", str(tmp_path / "auth.db"))
    monkeypatch.setattr(config, "PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setattr(config, "DOCUMENTS_DIR", str(tmp_path / "docs"))
    monkeypatch.setattr(config, "ALLOW_REGISTRATION", True)
    monkeypatch.setattr(config, "ALLOW_PROCESS_SANDBOX", True)  # code runs locally in these tests


def browser() -> TestClient:
    """A separate client = a separate browser with its own cookie jar."""
    return TestClient(app, headers=CSRF)


def register(name, password="correct horse") -> TestClient:
    client = browser()
    response = client.post("/auth/register", json={"username": name, "password": password})
    assert response.status_code == 200, response.text
    return client


# --------------------------------------------------------------------------- #
# Sessions
# --------------------------------------------------------------------------- #

def test_requires_sign_in():
    client = browser()
    assert client.get("/projects").status_code == 401
    assert client.get("/health").status_code == 200  # public
    assert client.get("/auth/config").json() == {"auth_mode": "accounts", "registration_open": True, "first_user": True}


def test_session_is_an_httponly_cookie_not_a_token():
    client = browser()
    response = client.post("/auth/register", json={"username": "alice", "password": "correct horse"})
    assert "token" not in response.json()  # nothing for JavaScript to steal
    cookie = response.headers["set-cookie"]
    assert config.COOKIE_NAME in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
    assert client.get("/auth/me").json()["user"]["username"] == "alice"


def test_secure_cookie_over_https_and_samesite_none(monkeypatch):
    client = TestClient(app, base_url="https://testserver", headers=CSRF)
    response = client.post("/auth/register", json={"username": "alice", "password": "correct horse"})
    assert "Secure" in response.headers["set-cookie"]
    monkeypatch.setattr(config, "COOKIE_SAMESITE", "none")
    plain = browser().post("/auth/login", json={"username": "alice", "password": "correct horse"})
    assert "Secure" in plain.headers["set-cookie"] and "samesite=none" in plain.headers["set-cookie"].lower()


def test_csrf_header_required_for_changes():
    alice = register("alice")
    no_header = TestClient(app, cookies=alice.cookies)
    response = no_header.post("/save-project", json={"project_name": "p", "files": {"main.py": "x = 1"}})
    assert response.status_code == 403 and "CSRF" in response.json()["detail"]
    assert no_header.get("/projects").status_code == 200  # reads don't need it
    assert alice.post("/save-project", json={"project_name": "p", "files": {"main.py": "x = 1"}}).status_code == 200


def test_bearer_token_still_works_for_scripts():
    register("alice")
    token = auth.create_session(auth.find_user("alice"))
    script = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    assert script.get("/auth/me").json()["user"]["username"] == "alice"


def test_first_user_is_admin_and_logout():
    alice = register("alice")
    assert alice.get("/auth/me").json()["user"]["is_admin"] is True
    assert register("bob").get("/auth/me").json()["user"]["is_admin"] is False
    alice.post("/auth/logout")
    assert alice.get("/projects").status_code == 401


# --------------------------------------------------------------------------- #
# Brute-force protection
# --------------------------------------------------------------------------- #

def test_lockout_is_stored_in_the_database():
    register("alice")
    client = browser()
    for _ in range(config.LOGIN_MAX_FAILURES):
        assert client.post("/auth/login", json={"username": "alice", "password": "wrong pass"}).status_code == 401
    assert client.post("/auth/login", json={"username": "alice", "password": "correct horse"}).status_code == 429
    # Survives a "restart": nothing is kept in memory, only in SQLite.
    with auth._db() as db:
        assert db.execute("SELECT COUNT(*) FROM login_failures WHERE username = 'alice'").fetchone()[0] == 5


def test_per_ip_limit_stops_password_spraying(monkeypatch):
    monkeypatch.setattr(config, "LOGIN_MAX_FAILURES_PER_IP", 3)
    client = browser()
    for name in ("u1", "u2", "u3"):
        assert client.post("/auth/login", json={"username": name, "password": "x"}).status_code == 401
    assert client.post("/auth/login", json={"username": "u4", "password": "x"}).status_code == 429


def test_validation_duplicates_and_closed_registration(monkeypatch):
    client = browser()
    assert client.post("/auth/register", json={"username": "a", "password": "correct horse"}).status_code == 400
    assert client.post("/auth/register", json={"username": "alice", "password": "short"}).status_code == 400
    register("alice")
    assert client.post("/auth/register", json={"username": "Alice", "password": "correct horse"}).status_code == 409
    monkeypatch.setattr(config, "ALLOW_REGISTRATION", False)
    assert client.post("/auth/register", json={"username": "eve", "password": "correct horse"}).status_code == 403


def test_password_is_hashed():
    stored = auth.hash_password("correct horse")
    assert stored.startswith("scrypt$") and "correct horse" not in stored
    assert auth.verify_password("correct horse", stored) and not auth.verify_password("nope", stored)


# --------------------------------------------------------------------------- #
# Namespaces and sharing
# --------------------------------------------------------------------------- #

FILES = {"main.py": "print('hi')\n"}


def test_each_user_has_their_own_namespace():
    register("admin")
    bob, carol = register("bob"), register("carol")
    first = bob.post("/save-project", json={"project_name": "calc", "files": FILES})
    second = carol.post("/save-project", json={"project_name": "calc", "files": FILES})
    assert first.status_code == second.status_code == 200
    assert first.json()["project_id"] == "bob/calc"
    assert second.json()["project_id"] == "carol/calc"  # no collision, nothing revealed
    assert [p["id"] for p in carol.get("/projects").json()["details"]] == ["carol/calc"]
    assert carol.get("/projects/bob/calc").status_code == 404


def test_project_sharing_and_roles():
    register("admin")  # the first user (admin) sees everything, so use two regular users
    bob, carol = register("bob"), register("carol")
    assert bob.post("/save-project", json={"project_name": "bobs", "files": FILES}).status_code == 200

    # share as viewer: read-only
    assert bob.put("/projects/bob/bobs/members", json={"username": "carol", "role": "viewer"}).status_code == 200
    assert carol.get("/projects").json()["details"] == [
        {"id": "bob/bobs", "name": "bobs", "role": "viewer", "owner": "bob", "shared": True}
    ]
    loaded = carol.get("/projects/bob/bobs").json()
    assert loaded["can_edit"] is False and loaded["owner"] == "bob" and loaded["project_id"] == "bob/bobs"
    save_shared = {"project_id": "bob/bobs", "project_name": "bobs", "files": FILES}
    assert carol.post("/save-project", json=save_shared).status_code == 403
    assert carol.post("/git/init", json={"project_name": "bob/bobs"}).status_code == 403

    # upgrade to editor: can save and commit (credited to carol), but not delete or share
    bob.put("/projects/bob/bobs/members", json={"username": "carol", "role": "editor"})
    assert carol.post("/save-project", json=save_shared).status_code == 200
    assert bob.post("/git/init", json={"project_name": "bob/bobs"}).status_code == 200
    assert carol.post("/git/commit", json={"project_name": "bob/bobs", "message": "carol's change"}).json()["success"]
    assert bob.get("/git/log?project_name=bob/bobs").json()["commits"][0]["author"] == "carol"
    assert carol.delete("/projects/bob/bobs").status_code == 403
    assert carol.put("/projects/bob/bobs/members", json={"username": "admin", "role": "viewer"}).status_code == 403

    # the last owner can't be removed; carol can leave; the owner deletes
    assert bob.delete("/projects/bob/bobs/members/bob").status_code == 400
    assert carol.delete("/projects/bob/bobs/members/carol").status_code == 200
    assert carol.get("/projects/bob/bobs").status_code == 404
    assert bob.delete("/projects/bob/bobs").status_code == 200


def test_saving_under_a_name_without_id_creates_a_copy_in_own_namespace():
    register("admin")
    bob, carol = register("bob"), register("carol")
    bob.post("/save-project", json={"project_name": "plan", "files": FILES})
    bob.put("/projects/bob/plan/members", json={"username": "carol", "role": "viewer"})
    copy = carol.post("/save-project", json={"project_name": "plan", "files": {"main.py": "mine\n"}})
    assert copy.json()["project_id"] == "carol/plan"
    assert bob.get("/projects/bob/plan").json()["files"]["main.py"] == "print('hi')\n"


def test_documents_are_private_per_user(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import patch

    register("admin")
    bob, carol = register("bob"), register("carol")
    with patch("backend.routes.srs.create_embeddings", side_effect=lambda texts: [[1.0, 0.5] for _ in texts]), \
         patch("backend.routes.srs.replace_document"):
        upload = bob.post("/upload-srs", files={"file": ("spec.md", b"The system shall work.", "text/markdown")})
    assert upload.json()["filename"] == "bob/spec.md"
    assert carol.post("/extract-requirements", json={"source": "bob/spec.md"}).status_code == 404
    assert carol.post("/ask", json={"question": "x", "source": "bob/spec.md"}).status_code == 404

    # Sharing a project that uses the document gives access to it.
    bob.post("/save-project", json={"project_name": "p", "files": FILES, "srs_filename": "bob/spec.md"})
    bob.put("/projects/bob/p/members", json={"username": "carol", "role": "viewer"})
    monkeypatch.setattr("backend.ai.chat", lambda **kw: SimpleNamespace(
        message=SimpleNamespace(content="- The system shall work reliably.")))
    extracted = carol.post("/extract-requirements", json={"source": "bob/spec.md"})
    assert extracted.status_code == 200, extracted.text
    assert extracted.json()["count"] == 1


# --------------------------------------------------------------------------- #
# Quotas and the sandbox requirement
# --------------------------------------------------------------------------- #

def test_run_quota(monkeypatch):
    monkeypatch.setattr(config, "RUNS_PER_MINUTE", 2)
    alice = register("alice")
    for _ in range(2):
        assert alice.post("/run-code", json={"code": "print(1)"}).status_code == 200
    limited = alice.post("/run-code", json={"code": "print(1)"})
    assert limited.status_code == 429 and "Retry-After" in limited.headers
    # Quotas are per user.
    assert register("bob").post("/run-code", json={"code": "print(1)"}).status_code == 200


def test_ai_quota(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(config, "AI_REQUESTS_PER_HOUR", 1)
    monkeypatch.setattr("backend.ai.chat", lambda **kw: SimpleNamespace(message=SimpleNamespace(content="ok")))
    alice = register("alice")
    assert alice.post("/generate-documentation", json={"code": "x = 1"}).status_code == 200
    assert alice.post("/generate-documentation", json={"code": "x = 1"}).status_code == 429


def test_multi_user_mode_requires_the_sandbox_container(monkeypatch):
    monkeypatch.setattr(config, "ALLOW_PROCESS_SANDBOX", False)
    monkeypatch.setattr(config, "SANDBOX_URL", "")
    alice = register("alice")
    result = alice.post("/run-code", json={"code": "print('should not run')"}).json()
    assert result["output"] == "" and "sandbox container" in result["error"]
    health = alice.get("/health").json()
    assert health["languages"]["python"]["run"] is False
    assert health["security"]["sandbox_reachable"] is False
