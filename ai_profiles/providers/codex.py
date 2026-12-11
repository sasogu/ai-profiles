"""Adaptador de OpenAI Codex CLI (aislamiento mediante CODEX_HOME)."""

from __future__ import annotations

from pathlib import Path

from ..security import redact
from .base import AuthStatus, Provider

CODEX_PROFILE_CONFIG = """# Configuración del perfil creada por ai-profiles.
# Las credenciales se guardan en un fichero dentro de este perfil (no en el
# llavero del sistema), para que cada cuenta quede separada.
cli_auth_credentials_store = "file"
"""


class CodexProvider(Provider):
    name = "codex"
    title = "CODEX"
    binary = "codex"
    home_env = "CODEX_HOME"
    auth_env_vars = ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL")
    credential_files = ("auth.json",)
    docs_url = "https://developers.openai.com/codex/config-reference"

    def native_home(self) -> Path:
        return Path.home() / ".codex"

    def prepare_home(self, home: Path) -> None:
        super().prepare_home(home)
        cfg = home / "config.toml"
        if not cfg.exists():
            cfg.write_text(CODEX_PROFILE_CONFIG, encoding="utf-8")
            cfg.chmod(0o600)

    def cmd_continue(self, extra):
        return ["resume", "--last", *extra]

    def cmd_resume(self, session, extra):
        return ["resume", *([session] if session else []), *extra]

    def cmd_login(self, extra):
        return ["login", *extra]

    def cmd_logout(self, extra):
        return ["logout", *extra]

    def auth_status(self, env, home):
        if not self.installed():
            return AuthStatus("no-instalado")
        if home is not None and not home.exists():
            return AuthStatus("no", "perfil sin crear")
        res = self._run_quiet(["login", "status"], env)
        if res is None:
            return AuthStatus("desconocido", "no se pudo ejecutar", reliable=False)
        text = redact((res.stdout + res.stderr).strip())
        first = next((l for l in text.splitlines() if l.strip() and "WARNING" not in l), "")
        if res.returncode == 0 and "logged in" in first.lower() and "not" not in first.lower():
            return AuthStatus("ok", first)
        if "not logged in" in text.lower():
            return AuthStatus("no", "sin sesión")
        return AuthStatus("desconocido", first[:80], reliable=False)
