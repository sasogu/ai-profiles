"""Estado de los perfiles y diagnóstico del entorno."""

from __future__ import annotations

import hashlib
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import skills as skills_mod
from . import tmux as tmux_mod
from .config import Registry, config_dir, data_dir
from .profiles import Profile, all_profiles, running_instances, scan_processes
from .providers import PROVIDERS, AuthStatus, get_provider
from .security import PROFILE_HOME_VARS, is_too_open
from .sessions import build_env
from .ui import auth_badge, c


def auth_statuses(profiles: list[Profile], timeout: int = 25) -> dict[str, AuthStatus]:
    def check(p: Profile) -> tuple[str, AuthStatus]:
        prov = get_provider(p.provider)
        if not prov.installed():
            return p.key, AuthStatus("no-instalado")
        env, _ = build_env(p)
        if p.auth_mode == "api" and not p.is_default:
            ok = p.secrets_file.exists()
            return p.key, AuthStatus("ok" if ok else "no", "clave API configurada" if ok else "sin clave API",
                                     reliable=False)
        return p.key, prov.auth_status(env, p.home)

    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(pool.map(check, profiles, timeout=timeout))


def print_status(reg: Registry, check_auth: bool = True) -> None:
    profiles = all_profiles(reg)
    statuses = auth_statuses(profiles) if check_auth else {}
    procs = scan_processes()
    current = None
    for p in profiles:
        if p.provider != current:
            current = p.provider
            prov = get_provider(current)
            print(c(f"\n{prov.title}", "bold") + c(f"  ({prov.version()})", "dim"))
        st = statuses.get(p.key)
        badge = auth_badge(st.state, st.reliable) if st else " "
        detail = st.detail if st else ""
        n = len(running_instances(p.provider, p.home, procs))
        running = c(f"  [{n} en uso]", "cyan") if n else ""
        home = str(p.home) if p.home else f"{get_provider(p.provider).state_dir(None)} (nativo)"
        print(f"  {badge} {p.name:<14} {p.label:<24} {c(detail, 'dim')}{running}")
        print(c(f"      {home}", "dim"))
    print(c("\n✔ sesión iniciada · ✘ sin sesión · ? no comprobable · ✔? indicio no verificado", "dim"))


def _digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def run_doctor(reg: Registry, fix: bool = False) -> int:
    problems = 0

    def ok(msg):
        print(f"  {c('✔', 'green')} {msg}")

    def warn(msg):
        nonlocal problems
        problems += 1
        print(f"  {c('!', 'yellow')} {msg}")

    print(c("Asistentes", "bold"))
    for prov in PROVIDERS.values():
        if prov.installed():
            ok(f"{prov.binary}: {prov.version()} ({prov.executable()})")
        else:
            warn(f"{prov.binary} no está instalado o no está en el PATH")

    print(c("\nOrden «ai»", "bold"))
    found = []
    for d in os.environ.get("PATH", "").split(os.pathsep):
        cand = Path(d) / "ai"
        if d and cand.is_file() and os.access(cand, os.X_OK) and str(cand.resolve()) not in found:
            found.append(str(cand.resolve()))
    if len(found) > 1:
        warn("Hay varios ejecutables «ai» en el PATH: " + ", ".join(found))
    else:
        ok("sin conflictos de nombre" if found else "no instalado en el PATH (usa install.sh)")

    print(c("\nEntorno", "bold"))
    before = problems
    for var in PROFILE_HOME_VARS:
        if os.environ.get(var):
            warn(f"{var} está definida en tu shell; ai la sustituye en cada lanzamiento")
    for prov in PROVIDERS.values():
        present = [v for v in prov.auth_env_vars if os.environ.get(v)]
        if present:
            warn(f"{prov.binary}: {', '.join(present)} definidas; se ignoran en perfiles "
                 "con nombre pero afectan al perfil default")
    if problems == before:
        ok("ninguna variable de entorno sustituye la autenticación de los perfiles")

    print(c("\nPermisos", "bold"))
    before = problems
    paths = [(config_dir(), 0o700), (config_dir() / "config.json", 0o600), (data_dir(), 0o700)]
    for p in all_profiles(reg, include_default=False):
        prov = get_provider(p.provider)
        paths.append((p.home, 0o700))
        paths.append((prov.state_dir(p.home), 0o700))
        paths += [(f, 0o600) for f in prov.credentials_present(p.home)]
        if p.secrets_file.exists():
            paths.append((p.secrets_file, 0o600))
    for path, mode in paths:
        if path.exists() and is_too_open(path, mode):
            if fix:
                path.chmod(mode)
                ok(f"corregido {oct(mode)[2:]} en {path}")
            else:
                warn(f"{path} debería tener permisos {oct(mode)[2:]} (ai doctor --fix)")
    if problems == before:
        ok("permisos de perfiles y credenciales correctos")

    print(c("\nSeparación de cuentas", "bold"))
    before = problems
    seen: dict[str, str] = {}
    for p in all_profiles(reg):
        prov = get_provider(p.provider)
        for f in prov.credentials_present(p.home):
            if f.name == "google_accounts.json":
                continue
            d = _digest(f)
            if d and d in seen:
                warn(f"{p.key} y {seen[d]} tienen credenciales idénticas ({f.name}): posible copia")
            elif d:
                seen[d] = p.key
    statuses = auth_statuses(all_profiles(reg))
    owners: dict[str, list[str]] = {}
    for key, st in statuses.items():
        ident = st.detail.split(" · ")[0] if st.state == "ok" and "@" in st.detail else None
        if ident:
            owners.setdefault(f"{key.split('/')[0]}:{ident}", []).append(key)
    for ident, keys in owners.items():
        if len(keys) > 1:
            warn(f"La misma cuenta está en varios perfiles: {', '.join(keys)}")
    if problems == before:
        ok("no se detectan credenciales compartidas entre perfiles")

    print(c("\nProcesos persistentes", "bold"))
    procs = scan_processes()
    if not procs:
        ok("no hay asistentes en ejecución")
    groups: dict[tuple[str, str], list[int]] = {}
    for pr in procs:
        groups.setdefault((pr.provider, pr.home or "configuración nativa"), []).append(pr.pid)
    for (prov_name, home), pids in sorted(groups.items()):
        shown = ", ".join(map(str, pids[:6])) + ("…" if len(pids) > 6 else "")
        print(f"  · {prov_name}: {len(pids)} proceso(s) → {home}  {c('pid ' + shown, 'dim')}")
    daemons = [pr for pr in procs if "app-server" in pr.cmd]
    if daemons:
        print(c("    El demonio app-server de Codex es por CODEX_HOME; cada perfil lanza el suyo.", "dim"))

    print(c("\nHerramientas", "bold"))
    if tmux_mod.available():
        ok("tmux disponible")
    else:
        warn("tmux no está instalado (ai tmux no funcionará)")
    if Path("/usr/share/bash-completion/bash_completion").exists():
        ok("bash-completion instalado")
    else:
        warn("bash-completion no está instalado; el autocompletado no se cargará solo")
    if not shutil.which("git"):
        warn("git no está instalado (proyectos y worktrees limitados)")

    print(c("\nSkills", "bold"))
    repo = skills_mod.find_repository(reg)
    if repo:
        sk = skills_mod.load_skills(repo)
        idx = "con SKILLS_INDEX.json" if (repo / "SKILLS_INDEX.json").exists() else \
            "sin SKILLS_INDEX.json (detección por SKILL.md)"
        ok(f"repositorio {repo} · {len(sk)} skills · {idx}")
        bad = [s for s in sk if s.problems]
        for s in bad:
            warn(f"skill {s.name}: {', '.join(s.problems)}")
    else:
        warn("no se encuentra el repositorio de skills (ai skills repo RUTA)")

    print(c("\nAviso de seguridad", "bold"))
    print("  Separar directorios evita mezclar cuentas, pero no aísla a personas distintas\n"
          "  que usan la misma cuenta del sistema: cualquiera con tu usuario puede leer\n"
          "  todos los perfiles. Para separar personas, usa cuentas de sistema distintas.")
    print()
    print(c(f"{problems} aviso(s).", "yellow" if problems else "green"))
    return 0 if problems == 0 else 1
