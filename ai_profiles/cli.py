"""Interfaz de línea de órdenes de ``ai``."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from . import doctor as doctor_mod
from . import projects as projects_mod
from . import skills as skills_mod
from . import tmux as tmux_mod
from . import ui
from .config import DEFAULT_PROFILE, Registry
from .profiles import (
    add_profile, all_profiles, ensure_initial_profiles, get_profile, list_profiles,
    remove_profile, rename_profile,
)
from .providers import PROVIDERS, get_provider
from .sessions import NotInstalled, build_launch, exec_launch, gemini_pick_session, login, logout
from .ui import c

HELP = """\
ai — gestor de perfiles de asistentes IA (Codex, Claude Code, Gemini CLI)

Uso:
  ai                                   menú interactivo
  ai list                              asistentes y perfiles
  ai status [--no-auth]                estado de autenticación y procesos
  ai add ASISTENTE PERFIL [--label T]  crear un perfil
  ai login ASISTENTE PERFIL [--api-key] iniciar sesión (o guardar clave API)
  ai logout ASISTENTE PERFIL           cerrar sesión del perfil
  ai use ASISTENTE PERFIL [args…]      abrir conversación nueva
  ai continue ASISTENTE PERFIL [args…] continuar la última conversación
  ai resume ASISTENTE PERFIL [ID]      recuperar una conversación anterior
  ai rename ASISTENTE ANTIGUO NUEVO    renombrar un perfil
  ai remove ASISTENTE PERFIL           retirar un perfil (a la papelera)
  ai doctor [--fix]                    diagnóstico
  ai tmux list|open|workspace|attach   sesiones simultáneas en tmux
  ai skills list|search|check|activate|deactivate|sync|repo
  ai project add|list|show|open|remove|worktree
  ai init                              crear los perfiles iniciales
  ai help | ai version

Asistentes: codex, claude, gemini. «default» es tu configuración actual.
Los argumentos que sigan al perfil se pasan al asistente (usa -- si empiezan
por una opción de ai). Opciones de ai antes del asistente: --cwd DIR.
Colores: --no-color o NO_COLOR=1.
"""


# --- utilidades ----------------------------------------------------------------

def _split_target(args_provider: str, args_profile: str | None) -> tuple[str, str]:
    if args_profile is None and "/" in args_provider:
        prov, _, prof = args_provider.partition("/")
        return prov, prof
    if args_profile is None:
        raise ValueError("Falta el perfil. Ejemplo: ai use claude personal")
    return args_provider, args_profile


def _err(msg: str) -> int:
    print(c(f"error: {msg}", "red"), file=sys.stderr)
    return 2


def _tty() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


# --- órdenes ------------------------------------------------------------------

def cmd_list(reg, args):
    for prov in PROVIDERS.values():
        inst = "" if prov.installed() else c("  (no instalado)", "yellow")
        print(c(prov.title, "bold") + inst)
        for p in list_profiles(reg, prov.name):
            where = str(p.home) if p.home else "configuración nativa"
            mode = c(" [API]", "cyan") if p.auth_mode == "api" else ""
            print(f"  {p.name:<14} {p.label:<26}{mode} {c(where, 'dim')}")
    if reg.projects:
        print(c("PROYECTOS", "bold"))
        for name, pr in sorted(reg.projects.items()):
            pref = f"{pr.get('provider') or '-'}/{pr.get('profile') or '-'}"
            print(f"  {name:<14} {pref:<22} {c(pr['path'], 'dim')}")
    return 0


def cmd_add(reg, args):
    prov, name = _split_target(args.provider, args.name)
    profile, created = add_profile(reg, prov, name, args.label, "oauth")
    print(("Creado " if created else "Ya existía ") + f"{profile.key} en {profile.home}")
    if created:
        print(f"Inicia sesión con: ai login {prov} {name}")
    return 0


def cmd_login(reg, args):
    prov, name = _split_target(args.provider, args.name)
    profile = get_profile(reg, prov, name)
    return login(reg, profile, args.extra, api_key=args.api_key)


def cmd_logout(reg, args):
    prov, name = _split_target(args.provider, args.name)
    profile = get_profile(reg, prov, name)
    if not args.yes and _tty() and not ui.confirm(f"¿Cerrar la sesión de {profile.key}?"):
        print("Cancelado.")
        return 1
    return logout(reg, profile, args.extra, assume_yes=True)


def _launch(reg, provider, name, mode, extra, cwd=None, session=None, project_env=None):
    profile = get_profile(reg, provider, name)
    if mode == "resume" and session is None and extra and not extra[0].startswith("-"):
        session, extra = extra[0], extra[1:]
    if mode == "resume" and session is None and provider == "gemini":
        session = gemini_pick_session(reg, profile, cwd)
    launch = build_launch(reg, profile, mode, session=session, extra=extra, cwd=cwd)
    if project_env:
        launch.env.update({k: str(v) for k, v in project_env.items()})
    exec_launch(launch)
    return 0


def cmd_use(reg, args):
    prov, name = _split_target(args.provider, args.name)
    mode = "continue" if getattr(args, "continue_", False) else "new"
    return _launch(reg, prov, name, mode, args.extra, args.cwd)


def cmd_continue(reg, args):
    prov, name = _split_target(args.provider, args.name)
    return _launch(reg, prov, name, "continue", args.extra, args.cwd)


def cmd_resume(reg, args):
    prov, name = _split_target(args.provider, args.name)
    return _launch(reg, prov, name, "resume", args.extra, args.cwd)


def cmd_status(reg, args):
    doctor_mod.print_status(reg, check_auth=not args.no_auth)
    return 0


def _ask_target(reg, prompt="Asistente (codex/claude/gemini): ", named_only=True):
    prov = ui.ask(prompt).strip()
    get_provider(prov)
    names = [p.name for p in list_profiles(reg, prov, include_default=not named_only)]
    name = ui.ask(f"Perfil ({', '.join(names)}): ").strip()
    return prov, name


def cmd_rename(reg, args):
    if args.provider and args.old and args.new:
        prov, old, new = args.provider, args.old, args.new
    elif _tty():
        prov, old = _ask_target(reg)
        new = ui.ask("Nuevo nombre: ").strip()
    else:
        return _err("uso: ai rename ASISTENTE ANTIGUO NUEVO")
    p = rename_profile(reg, prov, old, new)
    print(f"Renombrado a {p.key} ({p.home}).")
    return 0


def cmd_remove(reg, args):
    if args.provider and args.name:
        prov, name = args.provider, args.name
    elif _tty():
        prov, name = _ask_target(reg)
    else:
        return _err("uso: ai remove ASISTENTE PERFIL")
    get_profile(reg, prov, name)
    if not args.yes:
        if not _tty():
            return _err("confirma con --yes en modo no interactivo")
        typed = ui.ask(f"Se retirará {prov}/{name} y sus datos irán a la papelera.\n"
                       f"Escribe «{name}» para confirmar: ").strip()
        if typed != name:
            print("Cancelado.")
            return 1
    trash = remove_profile(reg, prov, name)
    print(f"Perfil {prov}/{name} retirado." + (f" Datos movidos a {trash}" if trash else ""))
    return 0


def cmd_doctor(reg, args):
    return doctor_mod.run_doctor(reg, fix=args.fix)


def cmd_init(reg, args):
    created = ensure_initial_profiles(reg)
    if not reg.skills.get("repository"):
        repo = skills_mod.find_repository(reg)
        if repo:
            reg.skills["repository"] = str(repo)
            reg.save()
    print("Perfiles creados: " + (", ".join(created) if created else "ninguno (ya existían)"))
    return 0


# --- tmux -------------------------------------------------------------------------

def cmd_tmux(reg, args):
    if not tmux_mod.available():
        return _err("tmux no está instalado")
    action = args.action or "list"
    if action == "list":
        panes = tmux_mod.list_ai_panes()
        if not panes:
            print("No hay paneles de ai-profiles abiertos.")
        for p in panes:
            att = c(" (conectada)", "green") if p["attached"] else ""
            print(f"  {p['session']}:{p['window']}.{p['pane']}  {p['profile']:<34} "
                  f"{c(p['path'], 'dim')}{att}")
        others = [s for s in tmux_mod.list_sessions() if not s.startswith("ai")]
        if others:
            print(c("Otras sesiones (no se tocan): " + ", ".join(others), "dim"))
        return 0
    if action == "attach":
        target = args.target or tmux_mod.SESSION
        if not tmux_mod.session_exists(target.split(":")[0]):
            return _err(f"no existe la sesión {target}")
        tmux_mod.attach(target)
        return 0
    if action == "open":
        prov, name = _split_target(args.target, args.name)
        profile = get_profile(reg, prov, name)
        cwd = str(Path(args.cwd or os.getcwd()).resolve())
        project = args.project
        if project:
            cwd = projects_mod.get_project(reg, project)["path"] if not args.cwd else cwd
        target, created = tmux_mod.open_window(profile.provider, profile.name, cwd, project,
                                               "continue" if args.continue_ else "new",
                                               allow_duplicate=args.new_window)
        if not created:
            print(f"Ya había una ventana para {profile.key}; se reutiliza (usa --new-window para otra).")
        if not args.detach:
            tmux_mod.attach(target)
        print(f"Abierto en tmux ({target}). Conéctate con: ai tmux attach")
        return 0
    if action == "workspace":
        name = args.target
        if not name:
            return _err("uso: ai tmux workspace NOMBRE [--providers codex,claude] [--profile P]")
        proj = reg.projects.get(name)
        cwd = str(Path(args.cwd).resolve()) if args.cwd else (proj["path"] if proj else os.getcwd())
        profile_name = args.profile or name
        providers = [p.strip() for p in (args.providers or "codex,claude").split(",") if p.strip()]
        panes = []
        for prov in providers:
            get_profile(reg, prov, profile_name)  # valida que exista
            panes.append((prov, profile_name))
        session, created = tmux_mod.workspace(name, cwd, panes, with_shell=not args.no_shell)
        if created:
            print(f"Espacio de trabajo {session} creado en {cwd}.")
        else:
            print(f"El espacio {session} ya existía; no se duplica.")
        if not args.detach:
            tmux_mod.attach(session)
        return 0
    return _err(f"acción tmux desconocida: {action}")


# --- skills ------------------------------------------------------------------------

def _scope(reg, args):
    provider, profile = args.provider, args.profile
    if profile and "/" in profile:
        provider, _, profile = profile.partition("/")
    if profile and not provider:
        raise ValueError("Indica --provider o usa --profile asistente/perfil")
    return provider, profile, args.project


def cmd_skills(reg, args):
    action = args.action or "list"
    if action == "repo":
        if args.name:
            p = Path(args.name).expanduser().resolve()
            if not p.is_dir():
                return _err(f"no existe {p}")
            reg.skills["repository"] = str(p)
            reg.save()
        repo = skills_mod.find_repository(reg)
        print(f"Repositorio de skills: {repo or 'no encontrado'}")
        return 0
    repo = skills_mod.find_repository(reg)
    if repo is None:
        return _err("no se encuentra el repositorio de skills; configúralo con: ai skills repo RUTA")
    all_sk = skills_mod.load_skills(repo)
    if action in ("list", "search"):
        items = skills_mod.search(all_sk, args.name) if args.name else all_sk
        active = {}
        for a in reg.skills["activations"]:
            scope = a.get("project") and f"proyecto:{a['project']}" or \
                "/".join(x for x in (a.get("provider"), a.get("profile")) if x)
            active.setdefault(a["skill"], []).append(scope)
        for s in items:
            flag = c(" ⚠", "yellow") if s.problems else ""
            act = c(f"  [{', '.join(active[s.name])}]", "cyan") if s.name in active else ""
            print(f"  {s.name:<32}{flag}{act}\n      {c(s.description[:110], 'dim')}")
        print(c(f"{len(items)} skill(s) en {repo}", "dim"))
        return 0
    if action == "check":
        bad = 0
        for s in all_sk:
            if s.problems:
                bad += 1
                note = " (se usará copia adaptada)" if s.needs_adapter else ""
                print(f"  {c('!', 'yellow')} {s.name}: {', '.join(s.problems)}{note}")
            else:
                print(f"  {c('✔', 'green')} {s.name} → {', '.join(s.providers)}")
        return 0 if not bad else 1
    if action in ("activate", "deactivate"):
        if not args.name:
            return _err(f"uso: ai skills {action} SKILL --provider P [--profile N] | --project X")
        provider, profile, project = _scope(reg, args)
        if action == "activate":
            if args.name not in {s.name for s in all_sk}:
                return _err(f"no existe la skill «{args.name}» en {repo}")
            act = skills_mod.activate(reg, args.name, provider, profile, project)
            print(f"Activada: {act}. Aplica los cambios con: ai skills sync")
        else:
            removed = skills_mod.deactivate(reg, args.name, provider, profile, project)
            print("Desactivada." + (f" Retirados: {', '.join(removed)}" if removed else ""))
        return 0
    if action == "sync":
        report = skills_mod.sync(reg, dry_run=args.dry_run)
        if not report:
            print("No hay activaciones. Usa: ai skills activate SKILL --provider P --profile N")
        for status, name, dest in report:
            color = "yellow" if status.startswith(("conflicto", "incompatible", "no-existe")) else "green"
            print(f"  {c(status, color):<20} {name:<28} {c(dest, 'dim')}")
        return 0
    return _err(f"acción skills desconocida: {action}")


# --- proyectos --------------------------------------------------------------------

def cmd_project(reg, args):
    action = args.action or "list"
    if action == "list":
        if not reg.projects:
            print("No hay proyectos. Añade uno con: ai project add NOMBRE --path RUTA")
        for name, pr in sorted(reg.projects.items()):
            pref = f"{pr.get('provider') or '-'}/{pr.get('profile') or '-'}"
            print(f"  {name:<16} {pref:<22} {c(pr['path'], 'dim')}")
        return 0
    if not args.name:
        return _err(f"uso: ai project {action} NOMBRE")
    if action == "add":
        path = args.path
        if not path:
            guess = Path.home() / "github" / args.name
            if _tty():
                path = ui.ask(f"Ruta del proyecto [{guess}]: ").strip() or str(guess)
            else:
                path = str(guess)
        skills = [s.strip() for s in (args.skills or "").split(",") if s.strip()]
        entry = projects_mod.add_project(reg, args.name, path, args.provider, args.profile,
                                         skills, args.git, args.notes)
        print(f"Proyecto {args.name} registrado en {entry['path']}" +
              (f" (git: {entry['git']})" if entry.get("git") else ""))
        for s in skills:
            skills_mod.activate(reg, s, project=args.name)
        if skills:
            print("Skills asociadas; aplícalas con: ai skills sync")
        return 0
    if action == "show":
        pr = projects_mod.get_project(reg, args.name)
        for k in ("path", "git", "provider", "profile", "skills", "notes", "env", "args"):
            print(f"  {k:<9} {pr.get(k)}")
        return 0
    if action == "remove":
        projects_mod.get_project(reg, args.name)
        if not args.yes and not (_tty() and ui.confirm(f"¿Quitar {args.name} del registro? (no se borra nada del disco)")):
            print("Cancelado.")
            return 1
        projects_mod.remove_project(reg, args.name)
        print(f"Proyecto {args.name} quitado del registro.")
        return 0
    if action in ("open", "worktree"):
        return _project_open(reg, args, only_worktree=(action == "worktree"))
    return _err(f"acción project desconocida: {action}")


def _choose_profile(reg, proj, provider, profile):
    provider = provider or proj.get("provider")
    if not provider:
        if not _tty():
            raise ValueError("Indica --provider (el proyecto no tiene asistente preferido).")
        provider = ui.ask("Asistente (codex/claude/gemini): ").strip()
    get_provider(provider)
    if not profile:
        if proj.get("provider") == provider and proj.get("profile"):
            profile = proj["profile"]
        elif _tty():
            names = [p.name for p in list_profiles(reg, provider)]
            profile = ui.ask(f"Perfil ({', '.join(names)}): ").strip() or DEFAULT_PROFILE
        else:
            raise ValueError("Indica --profile.")
    return provider, profile


def _project_open(reg, args, only_worktree=False):
    proj = projects_mod.get_project(reg, args.name)
    provider, profile = _choose_profile(reg, proj, args.provider, args.profile)
    get_profile(reg, provider, profile)
    path = Path(proj["path"])
    cwd = path
    if only_worktree or args.worktree:
        cwd = projects_mod.ensure_worktree(path, provider, profile)
        print(f"Worktree: {cwd}")
        if only_worktree:
            return 0
    elif not args.no_worktree:
        others = projects_mod.agents_in_path(path)
        if others:
            desc = ", ".join(f"{o.provider} (pid {o.pid}{', ' + o.home if o.home else ''})" for o in others)
            print(c(f"aviso: ya hay agentes trabajando en este repositorio: {desc}", "yellow"))
            if projects_mod.git_info(path) and _tty() and ui.confirm(
                    "¿Abrir en un worktree de Git independiente para evitar conflictos?"):
                cwd = projects_mod.ensure_worktree(path, provider, profile)
                print(f"Worktree: {cwd}")
    if args.tmux:
        target, created = tmux_mod.open_window(provider, profile, str(cwd), args.name,
                                               "continue" if args.continue_ else "new")
        if not created:
            print("Ya existía esa ventana; se reutiliza.")
        tmux_mod.attach(target)
        return 0
    mode = "continue" if args.continue_ else "new"
    extra = [*proj.get("args", []), *args.extra]
    return _launch(reg, provider, profile, mode, extra, str(cwd), project_env=proj.get("env"))


# --- autocompletado ----------------------------------------------------------------

TOP = ["list", "status", "add", "login", "logout", "use", "continue", "resume", "rename",
       "remove", "doctor", "tmux", "skills", "project", "init", "help", "version"]
SUB = {"tmux": ["list", "open", "workspace", "attach"],
       "skills": ["list", "search", "check", "activate", "deactivate", "sync", "repo"],
       "project": ["add", "list", "show", "open", "remove", "worktree"]}
TARGET_CMDS = {"add", "login", "logout", "use", "continue", "resume", "rename", "remove"}


def complete(cword: int, words: list[str]) -> list[str]:
    """``words`` sin el nombre del programa; ``cword`` es el índice bash (1 = primera)."""
    try:
        reg = Registry.load()
    except Exception:
        return []
    pos = cword - 1
    args = [w for w in words[:pos] if not w.startswith("-")]
    if not args:
        return TOP
    cmd = args[0]
    if cmd in TARGET_CMDS:
        if len(args) == 1:
            return list(PROVIDERS)
        if len(args) == 2 and args[1] in PROVIDERS:
            return [p.name for p in list_profiles(reg, args[1], include_default=(cmd != "add"))]
        return []
    if cmd in SUB:
        if len(args) == 1:
            return SUB[cmd]
        sub = args[1]
        if cmd == "project" and sub in ("open", "show", "remove", "worktree") and len(args) == 2:
            return sorted(reg.projects)
        if cmd == "tmux" and sub == "open" and len(args) == 2:
            return list(PROVIDERS)
        if cmd == "tmux" and sub == "open" and len(args) == 3 and args[2] in PROVIDERS:
            return [p.name for p in list_profiles(reg, args[2])]
        if cmd == "tmux" and sub == "workspace" and len(args) == 2:
            return sorted(set(reg.projects) | {p.name for p in all_profiles(reg, False)})
        if cmd == "tmux" and sub == "attach" and len(args) == 2:
            return [s for s in tmux_mod.list_sessions() if s.startswith("ai")] if tmux_mod.available() else []
        if cmd == "skills" and sub in ("activate", "deactivate", "search") and len(args) == 2:
            repo = skills_mod.find_repository(reg)
            return [s.name for s in skills_mod.load_skills(repo)] if repo else []
    return []


# --- parser -----------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ai", add_help=False)
    p.add_argument("--no-color", action="store_true")
    p.add_argument("-h", "--help", action="store_true")
    sub = p.add_subparsers(dest="command")

    def target(sp, extra=True):
        sp.add_argument("provider")
        sp.add_argument("name", nargs="?" if not extra else None)
        if extra:
            sp.add_argument("extra", nargs=argparse.REMAINDER)

    sub.add_parser("list")
    sp = sub.add_parser("status")
    sp.add_argument("--no-auth", action="store_true")
    sp = sub.add_parser("add")
    sp.add_argument("--label")
    sp.add_argument("provider")
    sp.add_argument("name", nargs="?")
    sp = sub.add_parser("login")
    sp.add_argument("--api-key", action="store_true")
    target(sp)
    sp = sub.add_parser("logout")
    sp.add_argument("-y", "--yes", action="store_true")
    target(sp)
    for name in ("use", "continue", "resume"):
        sp = sub.add_parser(name)
        sp.add_argument("--cwd")
        if name == "use":
            sp.add_argument("--continue", dest="continue_", action="store_true")
        target(sp)
    sp = sub.add_parser("rename")
    sp.add_argument("provider", nargs="?")
    sp.add_argument("old", nargs="?")
    sp.add_argument("new", nargs="?")
    sp = sub.add_parser("remove")
    sp.add_argument("-y", "--yes", action="store_true")
    sp.add_argument("provider", nargs="?")
    sp.add_argument("name", nargs="?")
    sp = sub.add_parser("doctor")
    sp.add_argument("--fix", action="store_true")
    sub.add_parser("init")
    sub.add_parser("help")
    sub.add_parser("version")

    sp = sub.add_parser("tmux")
    sp.add_argument("action", nargs="?")
    sp.add_argument("target", nargs="?")
    sp.add_argument("name", nargs="?")
    sp.add_argument("--project")
    sp.add_argument("--cwd")
    sp.add_argument("--profile")
    sp.add_argument("--providers")
    sp.add_argument("--continue", dest="continue_", action="store_true")
    sp.add_argument("--new-window", action="store_true")
    sp.add_argument("--no-shell", action="store_true")
    sp.add_argument("--detach", action="store_true")

    sp = sub.add_parser("skills")
    sp.add_argument("action", nargs="?")
    sp.add_argument("name", nargs="?")
    sp.add_argument("--provider")
    sp.add_argument("--profile")
    sp.add_argument("--project")
    sp.add_argument("--dry-run", action="store_true")

    sp = sub.add_parser("project")
    sp.add_argument("action", nargs="?")
    sp.add_argument("name", nargs="?")
    sp.add_argument("--path")
    sp.add_argument("--provider")
    sp.add_argument("--profile")
    sp.add_argument("--skills")
    sp.add_argument("--git")
    sp.add_argument("--notes")
    sp.add_argument("--continue", dest="continue_", action="store_true")
    sp.add_argument("--worktree", action="store_true")
    sp.add_argument("--no-worktree", action="store_true")
    sp.add_argument("--tmux", action="store_true")
    sp.add_argument("-y", "--yes", action="store_true")
    return p


HANDLERS = {
    "list": cmd_list, "add": cmd_add, "login": cmd_login, "logout": cmd_logout,
    "use": cmd_use, "continue": cmd_continue, "resume": cmd_resume, "status": cmd_status,
    "rename": cmd_rename, "remove": cmd_remove, "doctor": cmd_doctor, "init": cmd_init,
    "tmux": cmd_tmux, "skills": cmd_skills, "project": cmd_project,
}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["__complete"]:
        try:
            cword = int(argv[1])
        except (IndexError, ValueError):
            return 0
        print("\n".join(complete(cword, argv[2:])))
        return 0
    parser = build_parser()
    project_extra: list[str] = []
    if argv[:1] == ["project"] and "--" in argv:
        cut = argv.index("--")
        argv, project_extra = argv[:cut], argv[cut + 1:]
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    if args.command == "project":
        args.extra = project_extra
    try:
        reg = Registry.load()
    except (OSError, ValueError) as exc:
        return _err(f"no se puede leer el registro: {exc}")
    ui.setup(reg.color and not args.no_color)
    if args.help or args.command == "help":
        print(HELP)
        return 0
    if args.command == "version":
        print(f"ai-profiles {__version__}")
        return 0
    try:
        if args.command is None:
            from .menu import run_menu
            return run_menu(reg)
        return HANDLERS[args.command](reg, args)
    except NotInstalled as exc:
        return _err(str(exc))
    except (ValueError, FileNotFoundError, RuntimeError, PermissionError) as exc:
        return _err(str(exc))
    except KeyboardInterrupt:
        print()
        return 130
