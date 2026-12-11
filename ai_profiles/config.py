"""Rutas XDG y registro central (sin secretos) de perfiles, proyectos y skills."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .security import ensure_private_dir, write_private_file

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
DEFAULT_PROFILE = "default"

KNOWN_LABELS = {
    "personal": "Personal",
    "formacion": "Formación",
    "caminomedio": "Camino Medio",
    "default": "Cuenta actual (default)",
}


def _xdg(var: str, fallback: str) -> Path:
    value = os.environ.get(var)
    if value and os.path.isabs(value):
        return Path(value)
    return Path.home() / fallback


def config_dir() -> Path:
    override = os.environ.get("AI_PROFILES_CONFIG_DIR")
    if override:
        return Path(override)
    return _xdg("XDG_CONFIG_HOME", ".config") / "ai-profiles"


def data_dir() -> Path:
    override = os.environ.get("AI_PROFILES_DATA_DIR")
    if override:
        return Path(override)
    return _xdg("XDG_DATA_HOME", ".local/share") / "ai-profiles"


def registry_path() -> Path:
    return config_dir() / "config.json"


def default_label(name: str) -> str:
    return KNOWN_LABELS.get(name, name.replace("-", " ").replace("_", " ").title())


def validate_name(name: str, what: str = "nombre") -> str:
    if not NAME_RE.match(name or ""):
        raise ValueError(
            f"{what} no válido: «{name}». Usa minúsculas, números, '-' o '_' (máx. 32)."
        )
    return name


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def empty_registry() -> dict:
    return {
        "version": 1,
        "profiles": {},
        "projects": {},
        "skills": {"repository": None, "activations": []},
        "ui": {"color": True},
    }


# Claves que nunca deben aparecer en el registro central.
FORBIDDEN_KEY_RE = re.compile(r"(token|secret|password|passwd|api[_-]?key|credential)", re.I)


def _check_no_secrets(obj, path="") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if FORBIDDEN_KEY_RE.search(str(k)):
                raise ValueError(f"El registro no puede contener la clave sensible «{path}{k}».")
            _check_no_secrets(v, f"{path}{k}.")
    elif isinstance(obj, list):
        for item in obj:
            _check_no_secrets(item, path)


class Registry:
    def __init__(self, data: dict | None = None, path: Path | None = None):
        self.path = path or registry_path()
        self.data = data or empty_registry()

    @classmethod
    def load(cls) -> "Registry":
        path = registry_path()
        if path.exists():
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            base = empty_registry()
            for key, value in base.items():
                data.setdefault(key, value)
            data["skills"].setdefault("activations", [])
            return cls(data, path)
        return cls(None, path)

    def save(self) -> None:
        _check_no_secrets(self.data)
        ensure_private_dir(self.path.parent)
        payload = json.dumps(self.data, indent=2, ensure_ascii=False) + "\n"
        write_private_file(self.path, payload)

    # Perfiles -------------------------------------------------------------
    def profiles(self, provider: str) -> dict:
        return self.data["profiles"].setdefault(provider, {})

    # Proyectos ------------------------------------------------------------
    @property
    def projects(self) -> dict:
        return self.data["projects"]

    @property
    def skills(self) -> dict:
        return self.data["skills"]

    @property
    def color(self) -> bool:
        return bool(self.data.get("ui", {}).get("color", True))


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
