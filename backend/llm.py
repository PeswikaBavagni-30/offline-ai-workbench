"""Shared Ollama client."""

from ollama import Client

from backend.config import OLLAMA_HOST

ollama_client = Client(host=OLLAMA_HOST)
