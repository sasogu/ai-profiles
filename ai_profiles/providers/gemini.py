"""Adaptador de Google Gemini CLI (aislamiento mediante GEMINI_CLI_HOME).

Gemini CLI guarda su estado en ``$GEMINI_CLI_HOME/.gemini``. Por defecto
intenta guardar el token OAuth en el llavero del sistema con un nombre de
servicio fijo (``gemini-cli-oauth``), común a todas las cuentas. Para que cada
perfil tenga su propia credencial se fuerza el almacenamiento cifrado en
fichero con ``GEMINI_FORCE_FILE_STORAGE=true`` (mecanismo oficial del CLI).
"""

from __future__ import annotations

from pathlib import Path

from .base import AuthStatus, Provider


class GeminiProvider(Provider):
    name = "gemini"
    title = "GEMINI CLI"
    binary = "gemini"
    home_env = "GEMINI_CLI_HOME"
    auth_env_vars = (
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_GENAI_USE_VERTEXAI",
        "GOOGLE_GENAI_USE_GCA",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "GOOGLE_CLOUD_PROJECT",
    )
    credential_files = ("oauth_creds.json", "gemini-credentials.json", "google_accounts.json")
    extra_env = {"GEMINI_FORCE_FILE_STORAGE": "true"}
    docs_url = "https://geminicli.com/docs/reference/configuration/"

    def native_home(self) -> Path:
        return Path.home()

    def state_dir(self, home):
        return (home if home is not None else self.native_home()) / ".gemini"

    def prepare_home(self, home: Path) -> None:
        super().prepare_home(home)
        gdir = home / ".gemini"
        gdir.mkdir(exist_ok=True)
        gdir.chmod(0o700)

    def cmd_continue(self, extra):
        return ["--resume", "latest", *extra]

    def cmd_resume(self, session, extra):
        # Sin identificador, la CLI espera un índice: se muestra la lista antes.
        return ["--resume", session or "latest", *extra]

    def cmd_list_sessions(self):
        return ["--list-sessions"]

    def cmd_login(self, extra):
        # Gemini no tiene subcomando de login: se abre la CLI y muestra el
        # diálogo oficial de autenticación (/auth).
        return [*extra]

    def cmd_logout(self, extra):
        return None

    def auth_status(self, env, home):
        if not self.installed():
            return AuthStatus("no-instalado")
        found = self.credentials_present(home)
        if any(p.name in ("oauth_creds.json", "gemini-credentials.json") for p in found):
            return AuthStatus("ok", "credenciales presentes (no verificadas)", reliable=False)
        if home is None and any(env.get(v) for v in ("GEMINI_API_KEY", "GOOGLE_API_KEY")):
            return AuthStatus("ok", "clave API en el entorno", reliable=False)
        return AuthStatus("no", "sin credenciales guardadas", reliable=False)
