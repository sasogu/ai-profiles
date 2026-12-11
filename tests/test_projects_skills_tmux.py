import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

from helpers import AI, ROOT, AiTestCase

sys.path.insert(0, str(ROOT))
from ai_profiles import security  # noqa: E402
from ai_profiles.profiles import RunningProcess  # noqa: E402
from ai_profiles.projects import agents_in_path  # noqa: E402


class ProjectsTest(AiTestCase):
    def setUp(self):
        super().setUp()
        self.ai("init")
        self.repo = self.tmp / "repos" / "camino medio"
        self.repo.mkdir(parents=True)
        g = ["git", "-C", str(self.repo)]
        subprocess.run([*g, "init", "-q", "-b", "main"], check=True)
        subprocess.run([*g, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q",
                        "--allow-empty", "-m", "init"], check=True)

    def test_add_and_open_project(self):
        self.ai("project", "add", "caminomedio", "--path", str(self.repo),
                "--provider", "claude", "--profile", "caminomedio")
        self.ai("project", "open", "caminomedio", "--no-worktree")
        rec = self.last()
        self.assertEqual(rec["name"], "claude")
        self.assertEqual(rec["cwd"], str(self.repo))
        self.assertEqual(rec["env"]["CLAUDE_CONFIG_DIR"], str(self.data / "claude/caminomedio"))
        self.ai("project", "open", "caminomedio", "--provider", "codex", "--profile", "caminomedio",
                "--no-worktree")
        rec = self.last()
        self.assertEqual(rec["name"], "codex")
        self.assertEqual(rec["env"]["CODEX_HOME"], str(self.data / "codex/caminomedio"))

    def test_worktree(self):
        self.ai("project", "add", "caminomedio", "--path", str(self.repo))
        self.ai("project", "open", "caminomedio", "--provider", "codex", "--profile",
                "caminomedio", "--worktree")
        rec = self.last()
        wt = self.repo.parent / "camino medio.worktrees" / "codex-caminomedio"
        self.assertEqual(rec["cwd"], str(wt))
        self.assertTrue((wt / ".git").exists())
        # Reutiliza el existente.
        self.ai("project", "worktree", "caminomedio", "--provider", "codex", "--profile", "caminomedio")

    def test_concurrent_agent_detection(self):
        procs = [RunningProcess(1, "claude", None, str(self.repo / "sub"), "claude"),
                 RunningProcess(2, "codex", None, "/otro", "codex")]
        found = agents_in_path(self.repo, procs)
        self.assertEqual([p.pid for p in found], [1])

    def test_project_missing_path(self):
        res = self.ai("project", "add", "x", "--path", str(self.tmp / "no"), check=False)
        self.assertNotEqual(res.returncode, 0)


class SkillsTest(AiTestCase):
    def setUp(self):
        super().setUp()
        self.ai("init")
        self.repo = self.tmp / "skills repo"
        for name, fm in (("buena", "name: buena\ndescription: Una skill correcta"),
                         ("sin-nombre", "description: Falta el name"),
                         ("solo-claude", "name: solo-claude\ndescription: Solo Claude")):
            d = self.repo / name
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(f"---\n{fm}\n---\n\nCuerpo de {name}\n")
        self.ai("skills", "repo", str(self.repo))

    def test_list_search_check(self):
        out = self.ai("skills", "list").stdout
        self.assertIn("buena", out)
        self.assertIn("buena", self.ai("skills", "search", "correcta").stdout)
        res = self.ai("skills", "check", check=False)
        self.assertIn("frontmatter sin name", res.stdout)

    def test_activate_profile_symlink_and_adapter(self):
        self.ai("skills", "activate", "buena", "--profile", "claude/caminomedio")
        self.ai("skills", "activate", "sin-nombre", "--provider", "codex", "--profile", "caminomedio")
        self.ai("skills", "sync")
        link = self.data / "claude/caminomedio/skills/buena"
        self.assertTrue(link.is_symlink())
        self.assertEqual(Path(os.readlink(link)), (self.repo / "buena").resolve())
        copy = self.data / "codex/caminomedio/skills/sin-nombre"
        self.assertFalse(copy.is_symlink())
        self.assertTrue((copy / ".ai-profiles-managed").exists())
        self.assertIn("name: sin-nombre", (copy / "SKILL.md").read_text())
        # No llega a otros perfiles.
        self.assertFalse((self.data / "claude/personal/skills/buena").exists())

    def test_never_overwrites_existing(self):
        target = self.data / "claude/personal/skills/buena"
        target.mkdir(parents=True)
        (target / "SKILL.md").write_text("mía")
        self.ai("skills", "activate", "buena", "--provider", "claude", "--profile", "personal")
        out = self.ai("skills", "sync").stdout
        self.assertIn("conflicto", out)
        self.assertEqual((target / "SKILL.md").read_text(), "mía")
        self.ai("skills", "deactivate", "buena", "--provider", "claude", "--profile", "personal")
        self.assertTrue(target.exists())

    def test_provider_scope_and_index_compat(self):
        (self.repo / "SKILLS_INDEX.json").write_text(json.dumps({"skills": [
            {"name": "buena"}, {"name": "solo-claude", "providers": ["claude"]}]}))
        self.ai("skills", "activate", "solo-claude", "--provider", "codex")
        out = self.ai("skills", "sync").stdout
        self.assertIn("incompatible", out)
        self.ai("skills", "activate", "buena", "--provider", "claude")
        self.ai("skills", "sync")
        for prof in ("personal", "formacion", "caminomedio"):
            self.assertTrue((self.data / f"claude/{prof}/skills/buena").is_symlink())
        self.assertFalse((self.home / ".claude/skills/buena").exists())  # default intacto

    def test_project_scope_excluded_from_git(self):
        proj = self.tmp / "proj"
        proj.mkdir()
        subprocess.run(["git", "-C", str(proj), "init", "-q"], check=True)
        self.ai("project", "add", "demo", "--path", str(proj), "--skills", "buena")
        self.ai("skills", "sync")
        self.assertTrue((proj / ".claude/skills/buena").is_symlink())
        self.assertTrue((proj / ".agents/skills/buena").is_symlink())
        self.assertIn("/.claude/skills/", (proj / ".git/info/exclude").read_text())

    def test_index_cannot_escape_repo(self):
        (self.repo / "SKILLS_INDEX.json").write_text(json.dumps([{"name": "x", "path": "../../etc"}]))
        out = self.ai("skills", "list").stdout
        self.assertNotIn(" x ", out)


class SecurityTest(unittest.TestCase):
    def test_redact(self):
        text = "key sk-abcdefghijklmnop y AIzaSyA1234567890123456789012 y token=abc123"
        out = security.redact(text)
        self.assertNotIn("abcdefghijklmnop", out)
        self.assertNotIn("AIzaSy", out)
        self.assertNotIn("abc123", out)

    def test_clean_env(self):
        env, removed = security.clean_env({"CODEX_HOME": "a", "PATH": "p", "OPENAI_API_KEY": "k"},
                                          ("OPENAI_API_KEY",), strip_auth=True)
        self.assertEqual(env, {"PATH": "p"})
        self.assertEqual(set(removed), {"CODEX_HOME", "OPENAI_API_KEY"})


@unittest.skipUnless(shutil.which("tmux"), "tmux no instalado")
class TmuxTest(AiTestCase):
    """Usa un servidor tmux propio (socket aislado): no toca tus sesiones."""

    def setUp(self):
        super().setUp()
        self.ai("init")
        self.sock_dir = Path(f"/tmp/ai-profiles-test-{os.getpid()}")
        self.sock_dir.mkdir(exist_ok=True)
        os.chmod(self.sock_dir, 0o700)
        self.env["TMUX_TMPDIR"] = str(self.sock_dir)
        self.env["AI_PROFILES_SELF"] = str(AI)
        self.env.pop("TMUX", None)
        self.env["FAKE_SLEEP"] = "20"

    def tearDown(self):
        subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True)
        shutil.rmtree(self.sock_dir, ignore_errors=True)
        super().tearDown()

    def wait_records(self, n):
        for _ in range(100):
            if len(self.records()) >= n:
                return
            time.sleep(0.1)
        self.fail(f"esperaba {n} ejecuciones, hay {len(self.records())}")

    def test_open_window_and_no_duplicates(self):
        work = self.tmp / "dir con espacios"
        work.mkdir()
        self.ai("tmux", "open", "claude", "caminomedio", "--cwd", str(work), "--detach")
        self.wait_records(1)
        rec = self.last()
        self.assertEqual(rec["env"]["CLAUDE_CONFIG_DIR"], str(self.data / "claude/caminomedio"))
        self.assertEqual(rec["cwd"], str(work))
        out = self.ai("tmux", "open", "claude", "caminomedio", "--cwd", str(work), "--detach").stdout
        self.assertIn("se reutiliza", out)

    def test_workspace_caminomedio(self):
        sh = self.tmp / "fake-shell"
        sh.write_text("#!/bin/sh\nexec sleep 30\n")
        sh.chmod(0o755)
        self.env["SHELL"] = str(sh)
        self.ai("tmux", "workspace", "caminomedio", "--cwd", str(self.home), "--detach")
        self.wait_records(2)
        names = {r["name"]: r for r in self.records()}
        self.assertEqual(names["codex"]["env"]["CODEX_HOME"], str(self.data / "codex/caminomedio"))
        self.assertEqual(names["claude"]["env"]["CLAUDE_CONFIG_DIR"], str(self.data / "claude/caminomedio"))
        out = self.ai("tmux", "workspace", "caminomedio", "--detach").stdout
        self.assertIn("no se duplica", out)
        panes = subprocess.run(["tmux", "list-panes", "-t", "=ai-caminomedio:", "-F", "#{@ai_profile}"],
                               env=self.env, capture_output=True, text=True).stdout
        self.assertIn("terminal · caminomedio", panes)


class MatchTest(unittest.TestCase):
    def test_process_matching(self):
        from ai_profiles.profiles import _matches
        self.assertTrue(_matches("claude", ["claude"]))
        self.assertTrue(_matches("codex", ["/x/node", "/n/@openai/codex/bin/codex.js"]))
        self.assertTrue(_matches("gemini", ["node", "/n/@google/gemini-cli/bundle/gemini.js"]))
        self.assertFalse(_matches("codex", ["zellij", "attach", "codex"]))
        self.assertFalse(_matches("claude", ["tmux", "attach", "-t", "claude"]))
