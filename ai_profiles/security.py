"""Permisos, saneamiento de entorno y ocultación de secretos."""

from __future__ import annotations

import os
import re
import stat
import tempfile
from pathlib import Path

# Variables que definen el directorio de perfil de cada asistente. Se eliminan
# siempre del entorno heredado para evitar mezclar perfiles.
PROFILE_HOME_VARS = ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "GEMINI_CLI_HOME")

# Variables internas de una sesión de Claude Code en curso. Si se heredan, el
# asistente lanzado podría creerse un subproceso de otra sesión.
SESSION_INTERNAL_PREFIXES = (
    "CLAUDE_CODE_SESSION",
    "CLAUDE_CODE_CHILD",
    "CLAUDE_CODE_MESSAGING",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_EXECPATH",
    "CLAUDE_CODE_STARTER",
    "CLAUDECODE",
    "CLAUDE_PID",
    "CODEX_THREAD_ID",
    "CODEX_SANDBOX",
)

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"ya29\.[0-9A-Za-z_\-\.]{10,}"),
    re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9_\-\.]{12,}"),
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[=:]\s*)\S+"),
]


def redact(text: str) -> str:
    """Oculta cadenas con aspecto de secreto antes de mostrarlas."""
    if not text:
        return text
    out = text
    for pat in SECRET_PATTERNS:
        if pat.groups:
            out = pat.sub(lambda m: m.group(1) + "«oculto»", out)
        else:
            out = pat.sub("«oculto»", out)
    return out


def ensure_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def write_private_file(path: Path, text: str) -> None:
    if not path.parent.exists():
        ensure_private_dir(path.parent)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def is_too_open(path: Path, private_mode: int) -> bool:
    """True si el fichero/directorio da más permisos que ``private_mode``."""
    try:
        return bool(mode_of(path) & ~private_mode & 0o777)
    except FileNotFoundError:
        return False


def clean_env(base: dict, auth_vars: tuple[str, ...], strip_auth: bool) -> tuple[dict, list[str]]:
    """Devuelve un entorno saneado y la lista de variables retiradas (solo nombres)."""
    env = dict(base)
    removed: list[str] = []
    for var in list(env):
        if var in PROFILE_HOME_VARS or var.startswith(SESSION_INTERNAL_PREFIXES):
            env.pop(var)
            removed.append(var)
        elif strip_auth and var in auth_vars:
            env.pop(var)
            removed.append(var)
    return env, removed


def read_env_file(path: Path) -> dict:
    """Lee un fichero KEY=VALUE privado (600). No evalúa nada con la shell."""
    if not path.exists():
        return {}
    if is_too_open(path, 0o600):
        raise PermissionError(f"{path} tiene permisos demasiado abiertos; usa chmod 600.")
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if re.match(r"^[A-Z_][A-Z0-9_]*$", key):
            values[key] = value
    return values
