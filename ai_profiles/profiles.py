"""Gestión de perfiles: alta, renombrado, retirada y procesos en uso."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import DEFAULT_PROFILE, Registry, data_dir, default_label, now_iso, validate_name
from .providers import PROVIDERS, get_provider
from .security import ensure_private_dir

INITIAL_PROFILES = {
    "codex": ["personal", "formacion", "caminomedio"],
    "claude": ["personal", "formacion", "caminomedio"],
    "gemini": ["personal"],
}


@dataclass
class Profile:
    provider: str
    name: str
    label: str
    home: Path | None  # None = configuración nativa actual (perfil default)
    auth_mode: str = "oauth"

    @property
    def is_default(self) -> bool:
        return self.home is None

    @property
    def key(self) -> str:
        return f"{self.provider}/{self.name}"

    @property
    def secrets_file(self) -> Path:
        return data_dir() / "secrets" / f"{self.provider}-{self.name}.env"


def profile_home(provider: str, name: str) -> Path:
    return data_dir() / provider / name


def get_profile(reg: Registry, provider: str, name: str) -> Profile:
    get_provider(provider)
    if name == DEFAULT_PROFILE:
        return Profile(provider, name, default_label(name), None)
    meta = reg.profiles(provider).get(name)
    if meta is None:
        raise ValueError(
            f"No existe el perfil {provider}/{name}. Créalo con: ai add {provider} {name}"
        )
    return Profile(
        provider,
        name,
        meta.get("label") or default_label(name),
        profile_home(provider, name),
        meta.get("auth_mode", "oauth"),
    )


def list_profiles(reg: Registry, provider: str, include_default: bool = True) -> list[Profile]:
    items = [get_profile(reg, provider, n) for n in reg.profiles(provider)]
    if include_default:
        items.append(get_profile(reg, provider, DEFAULT_PROFILE))
    return items


def all_profiles(reg: Registry, include_default: bool = True) -> list[Profile]:
    out = []
    for prov in PROVIDERS:
        out.extend(list_profiles(reg, prov, include_default))
    return out


def add_profile(reg: Registry, provider: str, name: str, label: str | None = None,
                auth_mode: str = "oauth") -> tuple[Profile, bool]:
    """Crea el perfil (idempotente). Devuelve (perfil, creado_ahora)."""
    prov = get_provider(provider)
    validate_name(name, "nombre de perfil")
    if name == DEFAULT_PROFILE:
        raise ValueError("«default» está reservado para la configuración actual de cada asistente.")
    if auth_mode not in ("oauth", "api"):
        raise ValueError("auth_mode debe ser «oauth» o «api».")
    profiles = reg.profiles(provider)
    created = name not in profiles
    if created:
        profiles[name] = {"label": label or default_label(name), "created": now_iso(),
                          "auth_mode": auth_mode}
    elif label:
        profiles[name]["label"] = label
    ensure_private_dir(data_dir())
    ensure_private_dir(data_dir() / provider)
    home = profile_home(provider, name)
    prov.prepare_home(home)
    reg.save()
    return get_profile(reg, provider, name), created


def ensure_initial_profiles(reg: Registry) -> list[str]:
    created = []
    for provider, names in INITIAL_PROFILES.items():
        for name in names:
            _, new = add_profile(reg, provider, name)
            if new:
                created.append(f"{provider}/{name}")
    return created


def rename_profile(reg: Registry, provider: str, old: str, new: str) -> Profile:
    validate_name(new, "nombre de perfil")
    if DEFAULT_PROFILE in (old, new):
        raise ValueError("El perfil «default» no se puede renombrar.")
    profiles = reg.profiles(provider)
    if old not in profiles:
        raise ValueError(f"No existe el perfil {provider}/{old}.")
    if new in profiles:
        raise ValueError(f"Ya existe el perfil {provider}/{new}.")
    src, dst = profile_home(provider, old), profile_home(provider, new)
    if running_instances(provider, src):
        raise RuntimeError(f"Hay procesos usando {provider}/{old}; ciérralos antes de renombrar.")
    if dst.exists():
        raise ValueError(f"Ya existe el directorio {dst}.")
    if src.exists():
        os.rename(src, dst)
    old_secret = data_dir() / "secrets" / f"{provider}-{old}.env"
    if old_secret.exists():
        os.rename(old_secret, data_dir() / "secrets" / f"{provider}-{new}.env")
    meta = profiles.pop(old)
    if meta.get("label") == default_label(old):
        meta["label"] = default_label(new)
    profiles[new] = meta
    for proj in reg.projects.values():
        if proj.get("provider") == provider and proj.get("profile") == old:
            proj["profile"] = new
    for act in reg.skills["activations"]:
        if act.get("provider") == provider and act.get("profile") == old:
            act["profile"] = new
    reg.save()
    return get_profile(reg, provider, new)


def remove_profile(reg: Registry, provider: str, name: str) -> Path | None:
    """Retira el perfil del registro y mueve sus datos a la papelera (reversible)."""
    if name == DEFAULT_PROFILE:
        raise ValueError("El perfil «default» no se puede eliminar: es tu configuración actual.")
    profiles = reg.profiles(provider)
    if name not in profiles:
        raise ValueError(f"No existe el perfil {provider}/{name}.")
    home = profile_home(provider, name)
    if running_instances(provider, home):
        raise RuntimeError(f"Hay procesos usando {provider}/{name}; ciérralos antes.")
    trash = None
    if home.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        trash = ensure_private_dir(data_dir() / ".papelera") / f"{provider}-{name}-{stamp}"
        shutil.move(str(home), str(trash))
        secret = data_dir() / "secrets" / f"{provider}-{name}.env"
        if secret.exists():
            shutil.move(str(secret), str(trash / "ai-profiles-secret.env"))
    profiles.pop(name)
    reg.data["skills"]["activations"] = [
        a for a in reg.skills["activations"]
        if not (a.get("provider") == provider and a.get("profile") == name)
    ]
    reg.save()
    return trash


# --- procesos en ejecución --------------------------------------------------

@dataclass
class RunningProcess:
    pid: int
    provider: str
    home: str | None
    cwd: str | None
    cmd: str


def _read_proc(pid: str, what: str) -> bytes | None:
    try:
        with open(f"/proc/{pid}/{what}", "rb") as fh:
            return fh.read()
    except OSError:
        return None


INTERPRETERS = ("node", "nodejs", "bun", "deno", "python3", "python")


def _matches(provider_bin: str, argv: list[str]) -> bool:
    """El programa es el asistente (no basta con que aparezca como argumento)."""
    if not argv:
        return False
    candidates = [argv[0]]
    if os.path.basename(argv[0]) in INTERPRETERS and len(argv) > 1:
        candidates.append(argv[1])
    for arg in candidates:
        if os.path.basename(arg) == provider_bin:
            return True
        if provider_bin == "gemini" and "/@google/gemini-cli/" in arg:
            return True
        if provider_bin == "codex" and "/@openai/codex/" in arg:
            return True
    return False


def scan_processes(proc_root: str = "/proc") -> list[RunningProcess]:
    """Procesos del usuario actual que ejecutan un asistente conocido."""
    found = []
    uid = os.getuid()
    me = os.getpid()
    try:
        pids = [p for p in os.listdir(proc_root) if p.isdigit()]
    except OSError:
        return found
    for pid in pids:
        if int(pid) == me:
            continue
        try:
            if os.stat(f"{proc_root}/{pid}").st_uid != uid:
                continue
        except OSError:
            continue
        raw = _read_proc(pid, "cmdline")
        if not raw:
            continue
        argv = [a.decode(errors="replace") for a in raw.split(b"\0") if a]
        for prov in PROVIDERS.values():
            if not _matches(prov.binary, argv):
                continue
            env_raw = _read_proc(pid, "environ") or b""
            home = None
            prefix = prov.home_env.encode() + b"="
            for item in env_raw.split(b"\0"):
                if item.startswith(prefix):
                    home = item[len(prefix):].decode(errors="replace")
            try:
                cwd = os.readlink(f"{proc_root}/{pid}/cwd")
            except OSError:
                cwd = None
            # Solo el nombre del programa y el subcomando: nunca argumentos completos.
            short = " ".join(os.path.basename(a) for a in argv[:2])
            found.append(RunningProcess(int(pid), prov.name, home, cwd, short))
            break
    return found


def running_instances(provider: str, home: Path | None,
                      procs: list[RunningProcess] | None = None) -> list[RunningProcess]:
    procs = scan_processes() if procs is None else procs
    target = str(home) if home is not None else None
    return [p for p in procs if p.provider == provider and p.home == target]
