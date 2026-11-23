"""Central configuration, read once from environment variables."""

import os


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")

# Models (override to experiment with other local models)
CHAT_MODEL = os.getenv("CHAT_MODEL", "qwen3:4b")
CODE_MODEL = os.getenv("CODE_MODEL", "qwen2.5-coder:7b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
REQUIRED_MODELS = [EMBED_MODEL, CHAT_MODEL, CODE_MODEL]

# Storage
CHROMA_PATH = os.getenv("CHROMA_PATH", "chroma_db")
DOCUMENTS_DIR = os.getenv("DOCUMENTS_DIR", "documents")
PROJECTS_DIR = os.getenv("PROJECTS_DIR", "projects")

# Security
# When API_KEY is set, every endpoint except "/" and "/health" requires the
# header "X-API-Key: <API_KEY>". Leave it empty only for local development.
API_KEY = os.getenv("API_KEY", "").strip()

# Set ENABLE_CODE_EXECUTION=false to disable /run-code and /run-tests entirely
# (strongly recommended on any server reachable by untrusted users).
ENABLE_CODE_EXECUTION = _bool_env("ENABLE_CODE_EXECUTION", True)

ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv(
        "ALLOWED_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173"
    ).split(",")
    if origin.strip()
]

# Limits
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024
RUN_CODE_TIMEOUT = float(os.getenv("RUN_CODE_TIMEOUT", "5"))
RUN_TESTS_TIMEOUT = float(os.getenv("RUN_TESTS_TIMEOUT", "20"))
# The JVM needs a compile step and starts slowly, so Java gets more time.
JAVA_TIMEOUT_FACTOR = float(os.getenv("JAVA_TIMEOUT_FACTOR", "3"))
MAX_OUTPUT_LEN = 10000
MAX_PROJECT_FILES = 200
MAX_PROJECT_BYTES = 2 * 1024 * 1024

# Code execution sandbox
# Empty: run code in a local subprocess (fine for personal use).
# Set (e.g. http://runner:8080): send every run to the separate sandbox
# container from docker-compose, which has no network and can use gVisor.
SANDBOX_URL = os.getenv("SANDBOX_URL", "").strip().rstrip("/")
SANDBOX_TOKEN = os.getenv("SANDBOX_TOKEN", "").strip()
JUNIT_JAR = os.getenv("JUNIT_JAR", "/opt/junit/junit-platform-console-standalone.jar")

# Accounts
# "none": single-user mode (default, no login).
# "accounts": users must log in; projects have owners, editors and viewers.
AUTH_MODE = os.getenv("AUTH_MODE", "none").strip().lower()
ALLOW_REGISTRATION = _bool_env("ALLOW_REGISTRATION", True)
SESSION_HOURS = float(os.getenv("SESSION_HOURS", "168"))
DATA_DIR = os.getenv("DATA_DIR", "data")
AUTH_DB = os.getenv("AUTH_DB", os.path.join(DATA_DIR, "workbench.db"))


# Sign-in sessions use an HttpOnly cookie (JavaScript can't read it).
COOKIE_NAME = os.getenv("COOKIE_NAME", "wb_session")
# "lax" when the frontend is served from the same site as the API (recommended:
# Caddy serves both, or the Vite dev proxy). "none" for a frontend on another
# site (e.g. Vercel); this requires HTTPS.
COOKIE_SAMESITE = os.getenv("COOKIE_SAMESITE", "lax").strip().lower()
# Secure cookies are used automatically for HTTPS requests; force them here.
COOKIE_SECURE = _bool_env("COOKIE_SECURE", False)
# Browsers must send this header on every state-changing request (CSRF guard).
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "workbench"

# Brute-force protection (stored in the accounts database, survives restarts)
LOGIN_MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", "5"))           # per username
LOGIN_MAX_FAILURES_PER_IP = int(os.getenv("LOGIN_MAX_FAILURES_PER_IP", "20"))
LOGIN_WINDOW_SECONDS = int(os.getenv("LOGIN_WINDOW_SECONDS", "600"))

# Per-user quotas (accounts mode only)
AI_REQUESTS_PER_HOUR = int(os.getenv("AI_REQUESTS_PER_HOUR", "200"))
RUNS_PER_MINUTE = int(os.getenv("RUNS_PER_MINUTE", "30"))

# How many AI requests Ollama works on at the same time; the rest wait in line.
LLM_CONCURRENCY = max(1, int(os.getenv("LLM_CONCURRENCY", "2")))
LLM_QUEUE_TIMEOUT = float(os.getenv("LLM_QUEUE_TIMEOUT", "600"))

# Requirement extraction reads at most this many characters of an SRS.
EXTRACT_MAX_CHARS = int(os.getenv("EXTRACT_MAX_CHARS", "400000"))

# In accounts mode, code only runs in the sandbox container unless this is set
# (process mode is meant for a single user on their own machine).
ALLOW_PROCESS_SANDBOX = _bool_env("ALLOW_PROCESS_SANDBOX", False)

# Set inside the sandbox runner image (the container is the security boundary).
IN_SANDBOX_CONTAINER = _bool_env("SANDBOX_CONTAINER", False)


def accounts_enabled() -> bool:
    return AUTH_MODE == "accounts"


def process_sandbox_allowed() -> bool:
    """May code run in a local subprocess (instead of the sandbox container)?"""
    return not accounts_enabled() or ALLOW_PROCESS_SANDBOX
