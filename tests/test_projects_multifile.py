import json
import os

import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def temp_projects(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS_DIR", str(tmp_path / "projects"))
    return tmp_path / "projects"


def save(name, files, **extra):
    return client.post("/save-project", json={"project_name": name, "files": files, **extra})


def test_multi_file_project_round_trip(temp_projects):
    files = {
        "main.js": "const { add } = require('./lib/math');\n",
        "lib/math.js": "module.exports = { add: (a, b) => a + b };\n",
        "lib/math.test.js": "// tests\n",
    }
    response = save("web", files, language="javascript", entry="main.js", requirements="REQ-001: add")
    assert response.status_code == 200, response.text
    assert response.json()["revision"] == 1

    loaded = client.get("/projects/web").json()
    assert loaded["files"] == files
    assert loaded["language"] == "javascript"
    assert loaded["entry"] == "main.js"
    assert loaded["requirements"] == "REQ-001: add"
    assert loaded["code"] == files["main.js"]
    assert loaded["tests"] == "// tests\n"
    assert os.path.exists(temp_projects / "web" / "lib" / "math.js")


def test_save_removes_deleted_files_and_empty_folders(temp_projects):
    save("p", {"main.py": "x = 1\n", "pkg/util.py": "y = 2\n"})
    response = save("p", {"main.py": "x = 1\n"}, base_revision=1)
    assert response.status_code == 200, response.text
    assert client.get("/projects/p").json()["files"] == {"main.py": "x = 1\n"}
    assert not (temp_projects / "p" / "pkg").exists()


def test_concurrent_edit_is_rejected():
    save("shared", {"main.py": "v1\n"})
    assert save("shared", {"main.py": "v2 by alice\n"}, base_revision=1).status_code == 200
    stale = save("shared", {"main.py": "v2 by bob\n"}, base_revision=1)
    assert stale.status_code == 409
    assert "changed by" in stale.json()["detail"]
    assert client.get("/projects/shared").json()["files"]["main.py"] == "v2 by alice\n"


def test_reserved_and_unsafe_names_rejected():
    assert save("p", {"project.json": "{}"}).status_code == 400
    assert save("p", {"../escape.py": "x"}).status_code == 400


def test_legacy_project_still_loads(temp_projects):
    folder = temp_projects / "old"
    folder.mkdir(parents=True)
    (folder / "main.py").write_text("def add(a, b):\n    return a + b\n")
    (folder / "tests.py").write_text("from main import add\n")
    (folder / "analysis.md").write_text("# Review")
    (folder / "project.json").write_text(json.dumps({"project_name": "old", "srs_filename": "srs.pdf"}))

    loaded = client.get("/projects/old").json()
    assert loaded["language"] == "python"
    assert loaded["entry"] == "main.py"
    assert set(loaded["files"]) == {"main.py", "tests.py"}
    assert loaded["tests"].startswith("from main import add")
    assert loaded["analysis"] == "# Review"
    assert loaded["revision"] == 0


def test_saved_multi_file_project_runs_its_tests():
    files = {
        "main.py": "from shapes import area\nprint(area(2, 3))\n",
        "shapes.py": "def area(w, h):\n    return w * h\n",
        "test_shapes.py": "from shapes import area\n\ndef test_area():\n    assert area(2, 3) == 6\n",
    }
    save("shapes", files)
    loaded = client.get("/projects/shapes").json()
    result = client.post("/run-tests", json={"files": loaded["files"], "language": loaded["language"]}).json()
    assert result["passed"] == 1
    # shapes.py is fully covered; main.py is never imported by the tests.
    assert result["coverage_percent"] == 50
