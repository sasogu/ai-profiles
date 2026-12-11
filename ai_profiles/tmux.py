"""Integración con tmux: ventanas por perfil y espacios de trabajo.

Nunca se cierran ni se modifican sesiones que no hayan sido creadas por
ai-profiles. Solo se crean sesiones con el prefijo ``ai`` y se marcan los
paneles con la opción de usuario ``@ai_profile``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

SESSION = "ai"


def available() -> bool:
    return shutil.which("tmux") is not None


def _tmux(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    res = subprocess.run(["tmux", *args], capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"tmux {args[0]}: {res.stderr.strip()}")
    return res


def self_command() -> list[str]:
    """Orden para volver a invocar ``ai`` dentro de tmux, sin pasar por una shell."""
    override = os.environ.get("AI_PROFILES_SELF")
    if override:
        return [override]
    found = shutil.which("ai")
    if found and Path(found).resolve() == Path(sys.argv[0]).resolve():
        return [found]
    pkg_parent = str(Path(__file__).resolve().parent.parent)
    return [sys.executable, "-c",
            "import sys; sys.path.insert(0, sys.argv.pop(1)); "
            "from ai_profiles.cli import main; sys.exit(main())", pkg_parent]


def session_exists(name: str) -> bool:
    return _tmux("has-session", "-t", f"={name}", check=False).returncode == 0


def list_sessions() -> list[str]:
    res = _tmux("list-sessions", "-F", "#{session_name}", check=False)
    return res.stdout.split() if res.returncode == 0 else []


def list_ai_panes() -> list[dict]:
    fmt = "#{session_name}\t#{window_index}\t#{window_name}\t#{pane_index}\t#{@ai_profile}\t#{pane_current_path}\t#{session_attached}"
    res = _tmux("list-panes", "-a", "-F", fmt, check=False)
    out = []
    if res.returncode != 0:
        return out
    for line in res.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        sess, widx, wname, pidx, prof, path, attached = parts[:7]
        if prof:
            out.append({"session": sess, "window": widx, "window_name": wname, "pane": pidx,
                        "profile": prof, "path": path, "attached": attached != "0"})
    return out


def window_name(provider: str, profile: str, project: str | None) -> str:
    return f"{provider}:{profile}" + (f"@{project}" if project else "")


def _mark_pane(target: str, label: str) -> None:
    _tmux("set-option", "-p", "-t", target, "@ai_profile", label, check=False)
    _tmux("select-pane", "-t", target, "-T", label, check=False)


def _decorate_window(target: str) -> None:
    # Opciones de ventana solo en ventanas creadas por ai-profiles.
    _tmux("set-option", "-w", "-t", target, "pane-border-status", "top", check=False)
    _tmux("set-option", "-w", "-t", target, "pane-border-format", " #{pane_title} ", check=False)
    _tmux("set-option", "-w", "-t", target, "automatic-rename", "off", check=False)


def find_window(session: str, name: str) -> str | None:
    if not session_exists(session):
        return None
    res = _tmux("list-windows", "-t", f"={session}", "-F", "#{window_id}\t#{window_name}", check=False)
    for line in res.stdout.splitlines():
        wid, _, wname = line.partition("\t")
        if wname == name:
            return wid
    return None


def open_window(provider: str, profile: str, cwd: str, project: str | None = None,
                mode: str = "new", session: str = SESSION, allow_duplicate: bool = False) -> tuple[str, bool]:
    """Abre el asistente en una ventana. Devuelve (destino, creada)."""
    name = window_name(provider, profile, project)
    existing = find_window(session, name)
    if existing and not allow_duplicate:
        return existing, False
    cmd = [*self_command(), "use", "--cwd", cwd]
    if mode == "continue":
        cmd.append("--continue")
    cmd += [provider, profile]
    if not session_exists(session):
        _tmux("new-session", "-d", "-s", session, "-n", name, "-c", cwd, "-P", "-F", "#{window_id}", *cmd)
        target = _tmux("display-message", "-p", "-t", f"={session}:", "#{window_id}").stdout.strip()
    else:
        target = _tmux("new-window", "-d", "-t", f"={session}:", "-n", name, "-c", cwd,
                       "-P", "-F", "#{window_id}", *cmd).stdout.strip()
    _decorate_window(target)
    _mark_pane(target, f"{provider}/{profile}" + (f" · {project}" if project else ""))
    return target, True


def workspace(name: str, cwd: str, panes: list[tuple[str, str]], with_shell: bool = True) -> tuple[str, bool]:
    """Sesión «ai-<name>» con un panel por (asistente, perfil) y una terminal."""
    session = f"ai-{name}"
    if session_exists(session):
        return session, False
    first = True
    for provider, profile in panes:
        cmd = [*self_command(), "use", "--cwd", cwd, provider, profile]
        label = f"{provider}/{profile} · {name}"
        if first:
            _tmux("new-session", "-d", "-s", session, "-n", name, "-c", cwd, *cmd)
            target = _tmux("display-message", "-p", "-t", f"={session}:", "#{pane_id}").stdout.strip()
            _decorate_window(f"={session}:")
            first = False
        else:
            target = _tmux("split-window", "-d", "-t", f"={session}:", "-c", cwd, "-P", "-F",
                           "#{pane_id}", *cmd).stdout.strip()
        _mark_pane(target, label)
    if with_shell:
        shell = os.environ.get("SHELL", "/bin/bash")
        if first:
            _tmux("new-session", "-d", "-s", session, "-n", name, "-c", cwd, shell)
            target = _tmux("display-message", "-p", "-t", f"={session}:", "#{pane_id}").stdout.strip()
        else:
            target = _tmux("split-window", "-d", "-t", f"={session}:", "-c", cwd, "-P", "-F",
                           "#{pane_id}", shell, "-l").stdout.strip()
        _mark_pane(target, f"terminal · {name}")
    _tmux("select-layout", "-t", f"={session}:", "tiled", check=False)
    return session, True


def attach(target: str) -> None:
    """Se une a la sesión (o cambia de cliente si ya estamos dentro de tmux)."""
    session = target.split(":")[0].lstrip("=")
    if os.environ.get("TMUX"):
        os.execvp("tmux", ["tmux", "switch-client", "-t", target if ":" in target or target.startswith("@") else f"={session}"])
    if target.startswith("@"):
        _tmux("select-window", "-t", target, check=False)
        res = _tmux("display-message", "-p", "-t", target, "#{session_name}", check=False)
        session = res.stdout.strip() or SESSION
    os.execvp("tmux", ["tmux", "attach-session", "-t", f"={session}"])
