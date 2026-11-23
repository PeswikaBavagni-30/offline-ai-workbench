import shutil

import pytest
from fastapi.testclient import TestClient

from backend import executor
from backend.executor import ProjectFilesError, normalize_path, parse_junit, parse_node_tests
from backend.languages import detect_language, is_test_file
from backend.main import app
from backend.sandbox import check_security

client = TestClient(app)
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
needs_java = pytest.mark.skipif(not (shutil.which("java") and shutil.which("javac")), reason="JDK not installed")


def run(files, language, mode="run", entry=""):
    path = "/run-code" if mode == "run" else "/run-tests"
    response = client.post(path, json={"files": files, "language": language, "entry": entry})
    assert response.status_code == 200, response.text
    return response.json()


def test_python_multi_file_run_and_test():
    files = {
        "main.py": "from calc.ops import add\nprint(add(2, 3))\n",
        "calc/__init__.py": "",
        "calc/ops.py": "def add(a, b):\n    return a + b\n\ndef unused():\n    return 1\n",
        "tests/test_ops.py": "from calc.ops import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    }
    result = run(files, "python")
    assert result["output"].strip() == "5"
    tested = run(files, "python", "test")
    assert tested["passed"] == 1 and tested["failed"] == 0
    # coverage counts source files only (tests are omitted), unused() is not covered
    assert tested["coverage_percent"] is not None and tested["coverage_percent"] < 100


@needs_node
def test_javascript_run_and_tests(monkeypatch):
    files = {
        "main.js": "const { add } = require('./math');\nconsole.log(add(2, 3));\n",
        "math.js": "function add(a, b) { return a + b; }\nmodule.exports = { add };\n",
        "math.test.js": (
            "const test = require('node:test');\nconst assert = require('node:assert/strict');\n"
            "const { add } = require('./math');\n"
            "test('adds', () => assert.equal(add(2, 3), 5));\n"
            "test('wrong', () => assert.equal(add(2, 2), 5));\n"
        ),
    }
    assert run(files, "javascript")["output"].strip() == "5"
    tested = run(files, "javascript", "test")
    assert (tested["passed"], tested["failed"]) == (1, 1)
    # Local process mode runs tests under Node's permission model, which disables coverage.
    assert tested["coverage_percent"] is None

    # Inside the sandbox container, `node --test` measures coverage. Node only reports
    # files the tests loaded: math.js (fully covered); test files are excluded.
    monkeypatch.setattr("backend.executor.config.IN_SANDBOX_CONTAINER", True)
    tested = run(files, "javascript", "test")
    assert (tested["passed"], tested["failed"]) == (1, 1)
    assert tested["coverage_percent"] == 100


@needs_node
def test_node_permission_model_stops_static_check_bypass():
    # `module.constructor._load` slips past the regex rules; the runtime still blocks it.
    code = (
        "const fs = module.constructor._load('fs');\n"
        "try { fs.readFileSync('/etc/hostname'); console.log('LEAK'); }\n"
        "catch (e) { console.log(e.code); }\n"
        "try { module.constructor._load('child_process').execSync('id'); console.log('SPAWNED'); }\n"
        "catch (e) { console.log(e.code); }\n"
    )
    result = run({"main.js": code}, "javascript")
    assert "LEAK" not in result["output"] and "SPAWNED" not in result["output"]
    assert result["output"].count("ERR_ACCESS_DENIED") == 2


@needs_java
def test_java_multi_file_run():
    files = {
        "Main.java": "public class Main { public static void main(String[] a) { System.out.println(Calc.add(2, 3)); } }\n",
        "Calc.java": "public class Calc { public static int add(int a, int b) { return a + b; } }\n",
    }
    result = run(files, "java")
    assert result["returncode"] == 0, result["error"]
    assert result["output"].strip() == "5"


@needs_java
def test_java_compile_error_is_reported():
    result = run({"Main.java": "public class Main { void broken( }"}, "java")
    assert result["returncode"] != 0
    assert "Compilation failed" in result["error"]


@pytest.mark.parametrize("language,code", [
    ("javascript", "const cp = require('child_process'); cp.execSync('id');"),
    ("javascript", "const fs = require('node:fs');"),
    ("javascript", "import('fs').then(() => {});"),
    ("javascript", "console.log(process.env.SECRET);"),
    ("javascript", "fetch('http://example.com');"),
    ("java", "class A { void x() throws Exception { Runtime.getRuntime().exec(\"id\"); } }"),
    ("java", "import java.net.Socket; class A {}"),
    ("java", "class A { String s = System.getenv(\"HOME\"); }"),
    ("java", "class A { void x() throws Exception { Class.forName(\"x\"); } }"),
])
def test_dangerous_js_and_java_is_blocked(language, code):
    assert not check_security(code, language)[0]


@pytest.mark.parametrize("language,code", [
    ("javascript", "// child_process is mentioned only in a comment\nconst x = 1;"),
    ("javascript", "const test = require('node:test');\nconst assert = require('node:assert/strict');"),
    ("java", "import java.util.*;\npublic class Main { public static void main(String[] a) { System.out.println(List.of(1)); } }"),
])
def test_normal_js_and_java_is_allowed(language, code):
    assert check_security(code, language) == (True, "")


def test_blocked_file_is_named_in_the_error():
    result = run({"main.js": "require('child_process')"}, "javascript")
    assert result["security_blocked"] is True
    assert "main.js" in result["error"]


@pytest.mark.parametrize("path", ["../etc/passwd", "/abs.py", "a/../../b.py", ".git/config", "bad name.py", ""])
def test_unsafe_paths_rejected(path):
    with pytest.raises(ProjectFilesError):
        normalize_path(path)


def test_unsafe_path_in_request_is_400():
    response = client.post("/run-code", json={"files": {"../x.py": "print(1)"}, "language": "python"})
    assert response.status_code == 400


def test_missing_entry_and_unknown_language():
    direct = executor.execute({"language": "python", "files": {"a.py": "x = 1"}, "mode": "run", "entry": "main.py"})
    assert "does not exist" in direct["error"]
    # Through the API a missing entry falls back to an existing source file.
    assert run({"a.py": "print('fallback')"}, "python", entry="main.py")["output"].strip() == "fallback"
    assert client.post("/run-code", json={"files": {"a.rb": "x"}, "language": "ruby"}).status_code == 400


def test_no_tests_found_message():
    result = run({"main.py": "x = 1"}, "python", "test")
    assert "No Python test files found" in result["error"]


def test_language_conventions():
    assert is_test_file("test_calc.py", "python") and is_test_file("tests/helpers.py", "python")
    assert is_test_file("calc.test.js", "javascript") and not is_test_file("calc.js", "javascript")
    assert is_test_file("CalcTest.java", "java") and not is_test_file("Calc.java", "java")
    assert detect_language({"Main.java": "", "Calc.java": "", "notes.py": ""}) == "java"


def test_output_parsers():
    junit = "[         4 tests found           ]\n[         3 tests successful      ]\n[         1 tests failed          ]\n"
    assert parse_junit(junit) == {"passed": 3, "failed": 1, "errors": 0}
    node = (
        "ℹ tests 2\nℹ pass 2\nℹ fail 0\nℹ cancelled 0\n"
        "ℹ file         | line % | branch % | funcs % | uncovered lines\n"
        "ℹ main.js      |  50.00 |   100.00 |   50.00 | 2\n"
        "ℹ main.test.js | 100.00 |   100.00 |  100.00 | \n"
        "ℹ all files    |  75.00 |   100.00 |   75.00 |\n"
    )
    assert parse_node_tests(node) == {"passed": 2, "failed": 0, "errors": 0, "coverage_percent": 50}


def test_health_lists_languages():
    languages = client.get("/health").json()["languages"]
    assert set(languages) == {"python", "javascript", "java"}
    assert languages["python"]["run"] is True


def test_project_edit_returns_only_changed_files(monkeypatch):
    from types import SimpleNamespace

    answer = "=====FILE: utils.py=====\ndef helper():\n    return 42\n=====DELETE: old.py====="
    monkeypatch.setattr("backend.ai.chat", lambda **kw: SimpleNamespace(message=SimpleNamespace(content=answer)))
    data = client.post("/generate-code", json={
        "instruction": "add a helper", "language": "python",
        "files": {"main.py": "print(1)\n", "old.py": "x = 1\n"},
    }).json()
    assert data["files"] == {"utils.py": "def helper():\n    return 42\n"}
    assert data["deleted"] == ["old.py"]
    assert data["code"] == "print(1)\n"


def test_executor_is_importable_without_fastapi():
    # The sandbox runner container only ships the standard library + these modules.
    assert executor.known_languages() == ["python", "javascript", "java"]
