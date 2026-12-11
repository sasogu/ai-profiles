"""Integración con un repositorio centralizado de skills (formato SKILL.md).

Los tres asistentes usan el mismo formato: una carpeta con ``SKILL.md`` y
frontmatter con ``name`` y ``description``. Se enlazan con symlinks cuando es
seguro; si una skill necesita adaptación, se hace una copia controlada marcada
con ``.ai-profiles-managed``. Nunca se sobrescribe nada que no sea nuestro y
nunca se tocan configuraciones MCP, credenciales ni permisos.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .config import Registry
from .profiles import get_profile, list_profiles
from .providers import PROVIDERS, get_provider

MARKER = ".ai-profiles-managed"
CANDIDATE_REPOS = ("~/ClaudeSync/skills", "~/github/skills", "~/skills")
SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")

# Directorios de skills a nivel de proyecto que lee cada asistente.
PROJECT_SKILL_DIRS = {"claude": ".claude/skills", "codex": ".agents/skills", "gemini": ".gemini/skills"}


@dataclass
class Skill:
    name: str
    path: Path
    description: str = ""
    providers: list[str] = field(default_factory=lambda: list(PROVIDERS))
    frontmatter: dict = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    @property
    def needs_adapter(self) -> bool:
        return "frontmatter sin name" in self.problems or "name distinto de la carpeta" in self.problems


def find_repository(reg: Registry) -> Path | None:
    candidates = [reg.skills.get("repository"), os.environ.get("SKILLS_REPOSITORY"), *CANDIDATE_REPOS]
    for c in candidates:
        if c:
            p = Path(c).expanduser()
            if p.is_dir():
                return p.resolve()
    return None


def parse_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    data = {}
    for line in text[3:end].splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
        if m:
            data[m.group(1)] = m.group(2).strip().strip("\"'")
    return data


def _check(skill: Skill) -> None:
    md = skill.path / "SKILL.md"
    if not md.is_file():
        skill.problems.append("falta SKILL.md")
        return
    fm = skill.frontmatter
    if not fm.get("name"):
        skill.problems.append("frontmatter sin name")
    elif fm["name"] != skill.path.name:
        skill.problems.append("name distinto de la carpeta")
    if not fm.get("description"):
        skill.problems.append("frontmatter sin description")
    elif len(fm["description"]) > 1024:
        skill.problems.append("description de más de 1024 caracteres")
    if not SKILL_NAME_RE.match(skill.name):
        skill.problems.append("nombre no válido (minúsculas, números y guiones)")


def load_skills(repo: Path) -> list[Skill]:
    index = repo / "SKILLS_INDEX.json"
    skills: list[Skill] = []
    entries = None
    if index.is_file():
        data = json.loads(index.read_text(encoding="utf-8"))
        entries = data.get("skills", data) if isinstance(data, dict) else data
        if isinstance(entries, dict):
            entries = [{"name": k, **(v if isinstance(v, dict) else {})} for k, v in entries.items()]
    if entries is None:
        entries = [{"name": d.name} for d in sorted(repo.iterdir())
                   if d.is_dir() and not d.name.startswith(".") and (d / "SKILL.md").exists()]
    root = repo.resolve()
    for e in entries:
        name = e.get("name")
        if not name:
            continue
        path = (repo / e.get("path", name)).resolve()
        if not str(path).startswith(str(root) + os.sep):
            continue  # nunca seguir rutas fuera del repositorio
        md = path / "SKILL.md"
        fm = parse_frontmatter(md.read_text(encoding="utf-8")) if md.is_file() else {}
        provs = e.get("providers") or e.get("compatibility") or list(PROVIDERS)
        if isinstance(provs, str):
            provs = [p.strip() for p in provs.split(",")]
        sk = Skill(name, path, e.get("description") or fm.get("description", ""),
                   [p for p in provs if p in PROVIDERS], fm)
        _check(sk)
        skills.append(sk)
    return skills


def search(skills: list[Skill], query: str) -> list[Skill]:
    q = query.lower()
    return [s for s in skills if q in s.name.lower() or q in s.description.lower()]


# --- activación ----------------------------------------------------------------

def _activation(skill, provider=None, profile=None, project=None) -> dict:
    act = {"skill": skill}
    if project:
        act["project"] = project
    if provider:
        act["provider"] = provider
    if profile:
        act["profile"] = profile
    return act


def activate(reg: Registry, skill: str, provider=None, profile=None, project=None) -> dict:
    if not (provider or project):
        raise ValueError("Indica el ámbito: --provider, --profile o --project.")
    if provider:
        get_provider(provider)
    if profile:
        get_profile(reg, provider, profile)
    if project and project not in reg.projects:
        raise ValueError(f"No existe el proyecto «{project}».")
    act = _activation(skill, provider, profile, project)
    if act not in reg.skills["activations"]:
        reg.skills["activations"].append(act)
        reg.save()
    return act


def deactivate(reg: Registry, skill: str, provider=None, profile=None, project=None) -> list[str]:
    act = _activation(skill, provider, profile, project)
    if act in reg.skills["activations"]:
        reg.skills["activations"].remove(act)
        reg.save()
    removed = []
    repo = find_repository(reg)
    for target in _targets(reg, act):
        dest = target / skill
        if _is_ours(dest, repo):
            if dest.is_symlink():
                dest.unlink()
            else:
                shutil.rmtree(dest)
            removed.append(str(dest))
    return removed


def _targets(reg: Registry, act: dict) -> list[Path]:
    providers = [act["provider"]] if act.get("provider") else list(PROVIDERS)
    out = []
    if act.get("project"):
        root = Path(reg.projects[act["project"]]["path"])
        for prov in providers:
            out.append(root / PROJECT_SKILL_DIRS[prov])
        return out
    for prov in providers:
        p = get_provider(prov)
        if act.get("profile"):
            profs = [get_profile(reg, prov, act["profile"])]
        else:
            # Ámbito de asistente: todos sus perfiles gestionados (default queda
            # fuera; se activa explícitamente con --profile default).
            profs = list_profiles(reg, prov, include_default=False)
        out.extend(p.skills_dir(pr.home) for pr in profs)
    return out


def _is_ours(dest: Path, repo: Path | None) -> bool:
    if dest.is_symlink():
        try:
            target = Path(os.readlink(dest))
            if not target.is_absolute():
                target = (dest.parent / target)
            return repo is not None and str(target.resolve()).startswith(str(repo) + os.sep)
        except OSError:
            return False
    return dest.is_dir() and (dest / MARKER).exists()


def _adapt_copy(skill: Skill, dest: Path) -> None:
    shutil.copytree(skill.path, dest, symlinks=False,
                    ignore=shutil.ignore_patterns(".git", "__pycache__"))
    md = dest / "SKILL.md"
    text = md.read_text(encoding="utf-8")
    fm = dict(skill.frontmatter)
    fm["name"] = dest.name
    fm.setdefault("description", skill.description or dest.name)
    body = text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        body = text[end + 4:].lstrip("\n") if end != -1 else text
    head = "---\n" + "".join(f"{k}: {v}\n" for k, v in fm.items()) + "---\n\n"
    md.write_text(head + body, encoding="utf-8")
    (dest / MARKER).write_text(f"source={skill.path}\n", encoding="utf-8")


def _exclude_in_git(project_root: Path, rel: str) -> None:
    exclude = project_root / ".git" / "info" / "exclude"
    if not exclude.parent.is_dir():
        return
    line = "/" + rel.strip("/") + "/"
    current = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if line not in current.splitlines():
        with open(exclude, "a", encoding="utf-8") as fh:
            fh.write(("" if current.endswith("\n") or not current else "\n")
                     + f"# ai-profiles\n{line}\n")


def sync(reg: Registry, dry_run: bool = False) -> list[tuple[str, str, str]]:
    """Materializa las activaciones. Devuelve (estado, skill, destino)."""
    repo = find_repository(reg)
    if repo is None:
        raise FileNotFoundError("No se encuentra el repositorio de skills (ai skills repo RUTA).")
    by_name = {s.name: s for s in load_skills(repo)}
    report = []
    for act in reg.skills["activations"]:
        skill = by_name.get(act["skill"])
        if skill is None:
            report.append(("no-existe", act["skill"], "-"))
            continue
        if "falta SKILL.md" in skill.problems:
            report.append(("incompatible", skill.name, "falta SKILL.md"))
            continue
        for target in _targets(reg, act):
            prov = _provider_of_target(target, act)
            if prov and prov not in skill.providers:
                report.append(("incompatible", skill.name, f"{target} ({prov})"))
                continue
            dest = target / skill.name
            if dest.exists() or dest.is_symlink():
                status = "ok" if _is_ours(dest, repo) else "conflicto-no-se-toca"
                report.append((status, skill.name, str(dest)))
                continue
            action = "copia-adaptada" if skill.needs_adapter else "enlace"
            report.append((action if not dry_run else f"{action} (simulado)", skill.name, str(dest)))
            if dry_run:
                continue
            target.mkdir(parents=True, exist_ok=True)
            if skill.needs_adapter:
                _adapt_copy(skill, dest)
            else:
                os.symlink(skill.path, dest)
            if act.get("project"):
                root = Path(reg.projects[act["project"]]["path"])
                _exclude_in_git(root, str(target.relative_to(root)))
    return report


def _provider_of_target(target: Path, act: dict) -> str | None:
    if act.get("provider"):
        return act["provider"]
    s = str(target)
    for prov, rel in PROJECT_SKILL_DIRS.items():
        if s.endswith(rel):
            return prov
    return None
