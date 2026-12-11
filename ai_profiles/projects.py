"""Registro de proyectos locales, detección de agentes concurrentes y worktrees."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .config import Registry, now_iso, validate_name
from .profiles import RunningProcess, scan_processes
from .providers import get_provider


def _git(path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)


def git_info(path: Path) -> dict:
    res = _git(path, "rev-parse", "--show-toplevel")
    if res.returncode != 0:
        return {}
    info = {"root": res.stdout.strip()}
    remote = _git(path, "remote", "get-url", "origin")
    if remote.returncode == 0:
        info["remote"] = remote.stdout.strip()
    return info


def add_project(reg: Registry, name: str, path: str, provider: str | None = None,
                profile: str | None = None, skills: list[str] | None = None,
                git: str | None = None, notes: str | None = None) -> dict:
    validate_name(name, "nombre de proyecto")
    p = Path(path).expanduser().resolve()
    if not p.is_dir():
        raise FileNotFoundError(f"No existe el directorio {p}")
    if provider:
        get_provider(provider)
    if profile and not provider:
        raise ValueError("Indica también --provider al fijar un perfil preferido.")
    if provider and profile and profile != "default" and profile not in reg.profiles(provider):
        raise ValueError(f"No existe el perfil {provider}/{profile}.")
    info = git_info(p)
    entry = reg.projects.get(name, {"created": now_iso()})
    entry.update({
        "path": str(p),
        "git": git or info.get("remote") or (info.get("root") and "local") or None,
        "provider": provider or entry.get("provider"),
        "profile": profile or entry.get("profile"),
        "skills": sorted(set(skills or entry.get("skills") or [])),
        "notes": notes if notes is not None else entry.get("notes"),
        "env": entry.get("env", {}),
        "args": entry.get("args", []),
    })
    reg.projects[name] = entry
    reg.save()
    return entry


def get_project(reg: Registry, name: str) -> dict:
    proj = reg.projects.get(name)
    if not proj:
        raise ValueError(f"No existe el proyecto «{name}». Regístralo con: ai project add {name}")
    return proj


def remove_project(reg: Registry, name: str) -> None:
    get_project(reg, name)
    reg.projects.pop(name)
    reg.data["skills"]["activations"] = [
        a for a in reg.skills["activations"] if a.get("project") != name
    ]
    reg.save()


def agents_in_path(path: Path, procs: list[RunningProcess] | None = None) -> list[RunningProcess]:
    """Asistentes en ejecución cuyo directorio de trabajo está dentro de ``path``."""
    root = str(path.resolve())
    procs = scan_processes() if procs is None else procs
    out = []
    for p in procs:
        if p.cwd and (p.cwd == root or p.cwd.startswith(root + os.sep)):
            out.append(p)
    return out


def worktree_path(project_path: Path, provider: str, profile: str) -> Path:
    return project_path.parent / f"{project_path.name}.worktrees" / f"{provider}-{profile}"


def ensure_worktree(project_path: Path, provider: str, profile: str) -> Path:
    """Crea (o reutiliza) un worktree independiente para un perfil."""
    info = git_info(project_path)
    if not info:
        raise ValueError(f"{project_path} no es un repositorio Git.")
    wt = worktree_path(Path(info["root"]), provider, profile)
    if wt.exists():
        return wt
    branch = f"ai/{provider}-{profile}"
    exists = _git(project_path, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
    args = ["worktree", "add", str(wt), branch] if exists.returncode == 0 else \
        ["worktree", "add", "-b", branch, str(wt)]
    wt.parent.mkdir(parents=True, exist_ok=True)
    res = _git(project_path, *args)
    if res.returncode != 0:
        raise RuntimeError(f"git worktree falló: {res.stderr.strip()}")
    return wt
