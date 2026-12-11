"""Registro de adaptadores. Añadir un asistente = crear su módulo y listarlo aquí."""

from .base import AuthStatus, Provider
from .claude import ClaudeProvider
from .codex import CodexProvider
from .gemini import GeminiProvider

PROVIDERS: dict[str, Provider] = {
    p.name: p for p in (CodexProvider(), ClaudeProvider(), GeminiProvider())
}


def get_provider(name: str) -> Provider:
    try:
        return PROVIDERS[name]
    except KeyError:
        raise ValueError(
            f"Asistente desconocido: «{name}». Disponibles: {', '.join(PROVIDERS)}"
        ) from None


__all__ = ["AuthStatus", "Provider", "PROVIDERS", "get_provider"]
