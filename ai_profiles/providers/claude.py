"""Adaptador de Anthropic Claude Code (aislamiento mediante CLAUDE_CONFIG_DIR)."""

from __future__ import annotations

import json
from pathlib import Path

from .base import AuthStatus, Provider


class ClaudeProvider(Provider):
    name = "claude"
    title = "CLAUDE CODE"
    binary = "claude"
    home_env = "CLAUDE_CONFIG_DIR"
    auth_env_vars = (
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY",
        "ANTHROPIC_BASE_URL",
    )
    credential_files = (".credentials.json",)
    docs_url = "https://code.claude.com/docs/en/settings"

    def native_home(self) -> Path:
        return Path.home() / ".claude"

    def cmd_continue(self, extra):
        return ["--continue", *extra]

    def cmd_resume(self, session, extra):
        return ["--resume", *([session] if session else []), *extra]

    def cmd_login(self, extra):
        return ["auth", "login", *extra]

    def cmd_logout(self, extra):
        return ["auth", "logout", *extra]

    def auth_status(self, env, home):
        if not self.installed():
            return AuthStatus("no-instalado")
        res = self._run_quiet(["auth", "status"], env)
        if res is None:
            return AuthStatus("desconocido", "no se pudo ejecutar", reliable=False)
        try:
            data = json.loads(res.stdout)
        except json.JSONDecodeError:
            return AuthStatus("desconocido", "respuesta no reconocida", reliable=False)
        if not data.get("loggedIn"):
            return AuthStatus("no", "sin sesión")
        # Solo datos identificativos no secretos, útiles para no mezclar cuentas.
        parts = [data.get("email") or "", data.get("subscriptionType") or data.get("authMethod") or ""]
        return AuthStatus("ok", " · ".join(p for p in parts if p))
