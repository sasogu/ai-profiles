"""Interfaz común de los adaptadores de asistentes."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..security import redact


@dataclass
class AuthStatus:
    state: str  # "ok", "no", "desconocido", "no-instalado"
    detail: str = ""
    reliable: bool = True


class Provider:
    """Adaptador de un asistente. Para añadir uno nuevo basta con heredar de
    esta clase y registrarlo en ``providers/__init__.py``."""

    name = ""
    title = ""
    binary = ""
    home_env = ""  # variable que fija el directorio del perfil
    auth_env_vars: tuple[str, ...] = ()  # variables que sustituyen el login
    credential_files: tuple[str, ...] = ()  # relativos a state_dir()
    extra_env: dict[str, str] = {}  # entorno fijo para perfiles no default
    docs_url = ""

    # --- rutas -----------------------------------------------------------
    def native_home(self) -> Path:
        raise NotImplementedError

    def state_dir(self, home: Path | None) -> Path:
        """Directorio donde el asistente guarda estado y credenciales."""
        return home if home is not None else self.native_home()

    def skills_dir(self, home: Path | None) -> Path:
        return self.state_dir(home) / "skills"

    def prepare_home(self, home: Path) -> None:
        """Crea la estructura mínima de un perfil nuevo (idempotente)."""
        home.mkdir(parents=True, exist_ok=True)
        os.chmod(home, 0o700)

    # --- ejecución -------------------------------------------------------
    def executable(self) -> str | None:
        return shutil.which(self.binary)

    def installed(self) -> bool:
        return self.executable() is not None

    def version(self) -> str:
        exe = self.executable()
        if not exe:
            return "no instalado"
        try:
            out = subprocess.run(
                [exe, "--version"], capture_output=True, text=True, timeout=15
            )
            return redact((out.stdout or out.stderr).strip().splitlines()[0])
        except (OSError, subprocess.SubprocessError, IndexError):
            return "desconocida"

    def profile_env(self, home: Path | None) -> dict[str, str]:
        if home is None:
            return {}
        env = {self.home_env: str(home)}
        env.update(self.extra_env)
        return env

    # Órdenes (argv sin el ejecutable) -------------------------------------
    def cmd_new(self, extra: list[str]) -> list[str]:
        return list(extra)

    def cmd_continue(self, extra: list[str]) -> list[str]:
        raise NotImplementedError

    def cmd_resume(self, session: str | None, extra: list[str]) -> list[str]:
        raise NotImplementedError

    def cmd_login(self, extra: list[str]) -> list[str]:
        raise NotImplementedError

    def cmd_logout(self, extra: list[str]) -> list[str] | None:
        """None si el asistente no ofrece cierre de sesión por línea de órdenes."""
        raise NotImplementedError

    def auth_status(self, env: dict[str, str], home: Path | None) -> AuthStatus:
        return AuthStatus("desconocido", "sin comprobación disponible", reliable=False)

    # Utilidad -------------------------------------------------------------
    def _run_quiet(self, argv: list[str], env: dict[str, str], timeout: int = 20):
        exe = self.executable()
        if not exe:
            return None
        try:
            return subprocess.run(
                [exe, *argv],
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            return None

    def credentials_present(self, home: Path | None) -> list[Path]:
        base = self.state_dir(home)
        return [base / f for f in self.credential_files if (base / f).exists()]
