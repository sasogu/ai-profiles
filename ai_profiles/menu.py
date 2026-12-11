"""Menú interactivo, generado a partir de los perfiles registrados."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

from . import cli
from . import doctor as doctor_mod
from . import tmux as tmux_mod
from . import ui
from .config import Registry
from .profiles import add_profile, all_profiles, get_profile
from .providers import PROVIDERS
from .ui import c


def _header(title: str) -> None:
    print()
    print(c(title, "bold"))


def _profile_menu(reg: Registry, profile) -> int | None:
    print()
    print(c(f"{PROVIDERS[profile.provider].title} · {profile.label}", "bold") +
          c(f"   directorio: {os.getcwd()}", "dim"))
    print("  1. Conversación nueva")
    print("  2. Continuar la última")
    print("  3. Recuperar una anterior")
    if tmux_mod.available():
        print("  4. Abrir en tmux (sigue viva al cerrar SSH)")
    print("  5. Iniciar sesión en esta cuenta")
    print("  0. Volver")
    choice = ui.ask("> ").strip().lower()
    mode = {"1": "new", "2": "continue", "3": "resume"}.get(choice)
    if mode:
        return cli._launch(reg, profile.provider, profile.name, mode, [])
    if choice == "4" and tmux_mod.available():
        target, created = tmux_mod.open_window(profile.provider, profile.name, os.getcwd())
        if not created:
            print("Ya había una ventana para este perfil; se reutiliza.")
        tmux_mod.attach(target)
        return 0
    if choice == "5":
        return cli.cmd_login(reg, SimpleNamespace(provider=profile.provider, name=profile.name,
                                                  extra=[], api_key=False))
    return None


def _ns(**kw):
    base = dict(name=None, provider=None, profile=None, project=None, path=None, skills=None,
                git=None, notes=None, continue_=False, worktree=False, no_worktree=False,
                tmux=False, yes=False, extra=[], dry_run=False, target=None, cwd=None,
                providers=None, new_window=False, no_shell=False, detach=False, action=None)
    base.update(kw)
    return SimpleNamespace(**base)


def _projects_menu(reg):
    cli.cmd_project(reg, _ns(action="list"))
    print("  a. Añadir   o. Abrir   0. Volver")
    ch = ui.ask("> ").strip().lower()
    if ch == "a":
        name = ui.ask("Nombre: ").strip()
        prov = ui.ask("Asistente preferido (Intro = ninguno): ").strip() or None
        prof = ui.ask("Perfil preferido (Intro = ninguno): ").strip() or None if prov else None
        return cli.cmd_project(reg, _ns(action="add", name=name, provider=prov, profile=prof))
    if ch == "o":
        name = ui.ask("Proyecto: ").strip()
        use_tmux = tmux_mod.available() and ui.confirm("¿Abrir en tmux?")
        return cli.cmd_project(reg, _ns(action="open", name=name, tmux=use_tmux))
    return None


def _skills_menu(reg):
    cli.cmd_skills(reg, _ns(action="list"))
    print("  b. Buscar   c. Comprobar   y. Sincronizar   0. Volver")
    ch = ui.ask("> ").strip().lower()
    if ch == "b":
        return cli.cmd_skills(reg, _ns(action="search", name=ui.ask("Texto: ").strip()))
    if ch == "c":
        return cli.cmd_skills(reg, _ns(action="check"))
    if ch == "y":
        return cli.cmd_skills(reg, _ns(action="sync"))
    return None


def _tmux_menu(reg):
    if not tmux_mod.available():
        print("tmux no está instalado.")
        return None
    cli.cmd_tmux(reg, _ns(action="list"))
    print("  c. Conectar a la sesión «ai»   w. Espacio de trabajo (p. ej. caminomedio)   0. Volver")
    ch = ui.ask("> ").strip().lower()
    if ch == "c":
        return cli.cmd_tmux(reg, _ns(action="attach", target="ai"))
    if ch == "w":
        name = ui.ask("Nombre del espacio [caminomedio]: ").strip() or "caminomedio"
        return cli.cmd_tmux(reg, _ns(action="workspace", target=name))
    return None


def _manage_menu(reg):
    print("  r. Renombrar   x. Eliminar   l. Iniciar sesión   s. Cerrar sesión   0. Volver")
    ch = ui.ask("> ").strip().lower()
    if ch == "r":
        return cli.cmd_rename(reg, _ns(provider=None, old=None, new=None))
    if ch == "x":
        return cli.cmd_remove(reg, _ns())
    if ch in ("l", "s"):
        prov, name = cli._ask_target(reg, named_only=False)
        ns = _ns(provider=prov, name=name, api_key=False)
        return cli.cmd_login(reg, ns) if ch == "l" else cli.cmd_logout(reg, ns)
    return None


def run_menu(reg: Registry) -> int:
    if not sys.stdin.isatty():
        print(cli.HELP)
        return 0
    show_status = os.environ.get("AI_PROFILES_MENU_STATUS", "1") != "0"
    while True:
        profiles = all_profiles(reg)
        statuses = doctor_mod.auth_statuses(profiles) if show_status else {}
        _header("AI PROFILES")
        index = {}
        n = 0
        current = None
        for p in profiles:
            if p.provider != current:
                current = p.provider
                prov = PROVIDERS[current]
                _header(prov.title + ("" if prov.installed() else c("  (no instalado)", "yellow")))
            n += 1
            index[str(n)] = p
            st = statuses.get(p.key)
            badge = ui.auth_badge(st.state, st.reliable) if st else ""
            label = p.label if not p.is_default else c(p.label, "dim")
            print(f"  {n:>2}. {label:<28} {badge}")
        _header("ADMINISTRACIÓN")
        for key, text in (("P", "Gestionar proyectos"), ("S", "Gestionar skills"),
                          ("T", "Sesiones tmux"), ("A", "Añadir cuenta"),
                          ("G", "Gestionar cuentas"), ("D", "Estado y diagnóstico"), ("0", "Salir")):
            print(f"   {c(key, 'cyan')}. {text}")
        choice = ui.ask("\nOpción: ").strip()
        if choice in ("0", "q", ""):
            return 0
        try:
            if choice in index:
                res = _profile_menu(reg, index[choice])
                if res is not None:
                    return res
                continue
            ch = choice.upper()
            if ch == "P":
                _projects_menu(reg)
            elif ch == "S":
                _skills_menu(reg)
            elif ch == "T":
                _tmux_menu(reg)
            elif ch == "A":
                prov = ui.ask("Asistente (codex/claude/gemini): ").strip()
                name = ui.ask("Nombre del perfil (minúsculas, sin espacios): ").strip()
                label = ui.ask("Etiqueta visible (Intro = automática): ").strip() or None
                p, created = add_profile(reg, prov, name, label)
                print(("Creado " if created else "Ya existía ") + p.key)
                if created and ui.confirm("¿Iniciar sesión ahora?"):
                    return cli.cmd_login(reg, _ns(provider=prov, name=name, api_key=False))
            elif ch == "G":
                _manage_menu(reg)
            elif ch == "D":
                doctor_mod.print_status(reg, check_auth=False)
                print()
                doctor_mod.run_doctor(reg)
            else:
                print("Opción no válida.")
        except (ValueError, FileNotFoundError, RuntimeError, PermissionError) as exc:
            print(c(f"error: {exc}", "red"))
        reg = Registry.load()
        ui.ask(c("\n(Intro para volver al menú)", "dim"))
