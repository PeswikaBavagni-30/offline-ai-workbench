"""Root and health endpoints (public)."""

from fastapi import APIRouter

from backend import config, runner_client
from backend.languages import LANGUAGES
from backend.llm import ollama_client

router = APIRouter(tags=["system"])


@router.get("/")
def home():
    return {"message": "Offline AI Workbench is running"}


@router.get("/health")
def health():
    ollama_status = "unavailable"
    models_available: list[str] = []
    try:
        response = ollama_client.list()
        ollama_status = "connected"
        models = getattr(response, "models", None)
        if models is None and isinstance(response, dict):
            models = response.get("models", [])
        for model in models or []:
            name = getattr(model, "model", None) or (
                model.get("model") or model.get("name") if isinstance(model, dict) else None
            )
            if name:
                models_available.append(name)
    except Exception as error:
        ollama_status = f"unreachable ({error})"

    def has_model(required: str) -> bool:
        wanted = required if ":" in required else f"{required}:latest"
        return any(m == required or m == wanted for m in models_available)

    missing = [m for m in config.REQUIRED_MODELS if not has_model(m)] if ollama_status == "connected" else []
    sandbox = runner_client.status()

    return {
        "status": "healthy" if ollama_status == "connected" and not missing else "degraded",
        "backend": "running",
        "ollama": ollama_status,
        "models": models_available,
        "missing_models": missing,
        "auth_required": bool(config.API_KEY),
        "auth_mode": config.AUTH_MODE,
        "languages": {
            lang: {"label": spec.label, **sandbox["languages"].get(lang, {"run": False, "test": False})}
            for lang, spec in LANGUAGES.items()
        },
        "security": {
            "code_execution_enabled": config.ENABLE_CODE_EXECUTION,
            "sandboxed_execution": True,
            "sandbox_mode": sandbox["mode"],
            "sandbox_reachable": sandbox["reachable"],
            "sandbox_runtime": sandbox.get("runtime", ""),
            "sandbox_error": sandbox.get("error", ""),
            "isolation_level": (
                "separate_container" if sandbox["mode"] == "container"
                else "ast_validation_process_isolation_and_resource_limits"
            ),
        },
    }
