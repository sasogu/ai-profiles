"""Construcción del entorno y lanzamiento de los asistentes."""

from __future__ import annotations

import getpass
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .config import Registry
from .profiles import Profile, running_instances
from .providers import get_provider
from .security import clean_env, ensure_private_dir, read_env_file, write_private_file

MODES = ("new", "continue", "resume", "login", "logout")

API_KEY_VAR = {"claude": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}


class NotInstalled(RuntimeError):
    pass


@dataclass
class Launch:
    exe: str
    argv: list[str]
    env: dict[str, str]
    cwd: str
    warnings: list[str] = field(default_factory=list)


def build_env(profile: Profile, base: dict | None = None) -> tuple[dict, list[str]]:
    """Entorno para el perfil y avisos (solo nombres de variables, nunca valores)."""
    prov = get_provider(profile.provider)
    base = dict(os.environ if base is None else base)
    warnings: list[str] = []
    strip_auth = not profile.is_default
    env, removed = clean_env(base, prov.auth_env_vars, strip_auth=strip_auth)
    removed_auth = [v for v in removed if v in prov.auth_env_vars]
    if removed_auth:
        warnings.append(
            "Se han ignorado variables del entorno que sustituirían la cuenta del perfil: "
            + ", ".join(sorted(removed_auth))
        )
    if profile.is_default:
        present = [v for v in prov.auth_env_vars if base.get(v)]
        if present:
            warnings.append(
                "El perfil default usará también estas variables del entorno: " + ", ".join(present)
            )
    env.update(prov.profile_env(profile.home))
    if profile.auth_mode == "api" and not profile.is_default:
        secrets = read_env_file(profile.secrets_file)
        if not secrets:
            warnings.append(f"El perfil {profile.key} es de tipo API pero no tiene clave configurada.")
        env.update(secrets)
    env["AI_PROFILE"] = profile.key
    return env, warnings


def build_launch(reg: Registry, profile: Profile, mode: str = "new", session: str | None = None,
                 extra: list[str] | None = None, cwd: str | None = None,
                 base_env: dict | None = None) -> Launch:
    if mode not in MODES:
        raise ValueError(f"Modo desconocido: {mode}")
    prov = get_provider(profile.provider)
    exe = prov.executable()
    if not exe:
        raise NotInstalled(
            f"{prov.binary} no está instalado o no está en el PATH. "
            f"Instálalo con el método oficial y vuelve a intentarlo."
        )
    if profile.home is not None and not profile.home.exists():
        prov.prepare_home(profile.home)
    extra = list(extra or [])
    if extra and extra[0] == "--":
        extra = extra[1:]
    if mode == "new":
        argv = prov.cmd_new(extra)
    elif mode == "continue":
        argv = prov.cmd_continue(extra)
    elif mode == "resume":
        argv = prov.cmd_resume(session, extra)
    elif mode == "login":
        argv = prov.cmd_login(extra)
    else:
        argv = prov.cmd_logout(extra)
        if argv is None:
            raise ValueError(f"{prov.binary} no ofrece cierre de sesión por línea de órdenes.")
    env, warnings = build_env(profile, base_env)
    workdir = str(Path(cwd).expanduser().resolve()) if cwd else os.getcwd()
    if not os.path.isdir(workdir):
        raise FileNotFoundError(f"No existe el directorio de trabajo: {workdir}")
    if mode in ("new", "continue", "resume"):
        others = running_instances(profile.provider, profile.home)
        if others:
            warnings.append(
                f"Ya hay {len(others)} proceso(s) de {profile.key} en marcha "
                "(es compatible, pero vigila que no editen los mismos ficheros)."
            )
    return Launch(exe, argv, env, workdir, warnings)


def exec_launch(launch: Launch, show_warnings: bool = True) -> None:
    """Sustituye el proceso actual por el asistente (comportamiento nativo)."""
    if show_warnings:
        for w in launch.warnings:
            print(f"aviso: {w}", file=sys.stderr)
    os.chdir(launch.cwd)
    sys.stdout.flush()
    sys.stderr.flush()
    os.execve(launch.exe, [launch.exe, *launch.argv], launch.env)


def run_launch(launch: Launch, input_text: str | None = None) -> int:
    for w in launch.warnings:
        print(f"aviso: {w}", file=sys.stderr)
    res = subprocess.run([launch.exe, *launch.argv], env=launch.env, cwd=launch.cwd,
                         input=input_text, text=True if input_text is not None else None)
    return res.returncode


# --- autenticación -----------------------------------------------------------

def login(reg: Registry, profile: Profile, extra: list[str], api_key: bool = False) -> int:
    prov = get_provider(profile.provider)
    if api_key:
        key = getpass.getpass(f"Clave API para {profile.key} (no se mostrará): ").strip()
        if not key:
            print("No se ha introducido ninguna clave.", file=sys.stderr)
            return 1
        if profile.provider == "codex":
            launch = build_launch(reg, profile, "login", extra=["--with-api-key", *extra])
            return run_launch(launch, input_text=key + "\n")
        if profile.is_default:
            print("Para el perfil default configura la clave con el método propio del asistente.",
                  file=sys.stderr)
            return 1
        var = API_KEY_VAR.get(profile.provider)
        if not var:
            print(f"{prov.binary} no admite perfiles API en ai-profiles.", file=sys.stderr)
            return 1
        ensure_private_dir(profile.secrets_file.parent)
        write_private_file(profile.secrets_file, f"{var}={key}\n")
        reg.profiles(profile.provider)[profile.name]["auth_mode"] = "api"
        reg.save()
        print(f"Clave guardada con permisos 600 en {profile.secrets_file}.")
        return 0
    launch = build_launch(reg, profile, "login", extra=extra)
    if profile.provider == "gemini":
        print("Gemini CLI no tiene orden de login: se abrirá la CLI con el diálogo oficial "
              "de autenticación. Elige «Login with Google» y sal con /quit al terminar.")
    exec_launch(launch)
    return 0  # no se alcanza


def logout(reg: Registry, profile: Profile, extra: list[str], assume_yes: bool = False) -> int:
    prov = get_provider(profile.provider)
    if profile.auth_mode == "api" and not profile.is_default:
        if profile.secrets_file.exists():
            profile.secrets_file.unlink()
        reg.profiles(profile.provider)[profile.name]["auth_mode"] = "oauth"
        reg.save()
        print(f"Clave API de {profile.key} eliminada.")
        if prov.cmd_logout([]) is None:
            return 0
    if prov.cmd_logout(extra) is not None:
        return run_launch(build_launch(reg, profile, "logout", extra=extra))
    # Gemini: no hay orden oficial; se borran solo los ficheros de credenciales
    # de este perfil (nunca los de default).
    if profile.is_default:
        print("Para cerrar la sesión de Gemini default usa /auth dentro de la CLI.")
        return 1
    files = prov.credentials_present(profile.home)
    if not files:
        print(f"{profile.key} no tiene credenciales guardadas.")
        return 0
    names = ", ".join(f.name for f in files)
    if not assume_yes:
        ans = input(f"Se borrarán {names} de {profile.key}. ¿Continuar? [s/N] ").strip().lower()
        if ans not in ("s", "si", "sí", "y", "yes"):
            print("Cancelado.")
            return 1
    for f in files:
        f.unlink()
    print(f"Sesión de {profile.key} cerrada.")
    return 0


def gemini_pick_session(reg: Registry, profile: Profile, cwd: str | None) -> str | None:
    """Muestra la lista oficial de sesiones de Gemini y pide un índice."""
    launch = build_launch(reg, profile, "new", extra=["--list-sessions"], cwd=cwd)
    subprocess.run([launch.exe, *launch.argv], env=launch.env, cwd=launch.cwd)
    if not sys.stdin.isatty():
        return None
    ans = input("Número de sesión (Intro = la última): ").strip()
    return ans or None
