import os
import stat

from helpers import AiTestCase


class LaunchTest(AiTestCase):
    def setUp(self):
        super().setUp()
        self.ai("init")

    def test_isolation_between_profiles(self):
        homes = {}
        for prov, var in (("codex", "CODEX_HOME"), ("claude", "CLAUDE_CONFIG_DIR"),
                          ("gemini", "GEMINI_CLI_HOME")):
            names = ["personal"] if prov == "gemini" else ["personal", "formacion", "caminomedio"]
            for name in names:
                self.ai("use", prov, name)
                rec = self.last()
                self.assertEqual(rec["name"], prov)
                homes[f"{prov}/{name}"] = rec["env"][var]
                self.assertEqual(rec["env"]["AI_PROFILE"], f"{prov}/{name}")
        self.assertEqual(len(set(homes.values())), len(homes), "cada perfil debe tener su directorio")
        self.assertEqual(self.last()["env"].get("GEMINI_FORCE_FILE_STORAGE"), "true")

    def test_default_uses_native_configuration(self):
        self.ai("use", "claude", "default", env={"CLAUDE_CONFIG_DIR": "/otro"})
        rec = self.last()
        self.assertNotIn("CLAUDE_CONFIG_DIR", rec["env"])

    def test_inherited_profile_vars_and_credentials_are_removed(self):
        env = {"CODEX_HOME": "/x", "CLAUDE_CONFIG_DIR": "/y", "OPENAI_API_KEY": "sk-filtrada123456",
               "ANTHROPIC_API_KEY": "sk-ant-filtrada", "CLAUDE_CODE_SESSION_ID": "abc",
               "CLAUDE_CODE_MESSAGING_TOKEN": "t"}
        res = self.ai("use", "codex", "caminomedio", env=env)
        rec = self.last()
        self.assertEqual(rec["env"]["CODEX_HOME"], str(self.data / "codex/caminomedio"))
        for var in ("CLAUDE_CONFIG_DIR", "OPENAI_API_KEY", "CLAUDE_CODE_SESSION_ID",
                    "CLAUDE_CODE_MESSAGING_TOKEN"):
            self.assertNotIn(var, rec["env"])
        self.assertIn("OPENAI_API_KEY", res.stderr)  # se avisa por nombre
        self.assertNotIn("filtrada", res.stderr + res.stdout)  # nunca el valor

    def test_arguments_and_cwd_passed_through(self):
        work = self.tmp / "carpeta con espacios"
        work.mkdir()
        self.ai("use", "claude", "caminomedio", "--model", "opus", "hola mundo", cwd=str(work))
        rec = self.last()
        self.assertEqual(rec["argv"], ["--model", "opus", "hola mundo"])
        self.assertEqual(rec["cwd"], str(work))
        self.ai("use", "--cwd", str(work), "codex", "personal", "--", "--help")
        self.assertEqual(self.last()["argv"], ["--help"])
        self.assertEqual(self.last()["cwd"], str(work))

    def test_continue_and_resume(self):
        cases = [
            (("continue", "claude", "caminomedio"), ["--continue"]),
            (("resume", "claude", "caminomedio"), ["--resume"]),
            (("resume", "claude", "caminomedio", "abc-123"), ["--resume", "abc-123"]),
            (("continue", "codex", "caminomedio"), ["resume", "--last"]),
            (("resume", "codex", "formacion", "019a"), ["resume", "019a"]),
            (("continue", "gemini", "personal"), ["--resume", "latest"]),
            (("resume", "gemini", "personal", "3"), ["--resume", "3"]),
            (("use", "--continue", "claude", "personal"), ["--continue"]),
        ]
        for args, expected in cases:
            self.ai(*args)
            self.assertEqual(self.last()["argv"], expected, args)

    def test_login_logout_commands(self):
        self.ai("login", "claude", "caminomedio")
        self.assertEqual(self.last()["argv"], ["auth", "login"])
        self.ai("logout", "-y", "claude", "caminomedio")
        self.assertEqual(self.last()["argv"], ["auth", "logout"])
        self.ai("login", "codex", "formacion", "--device-auth")
        self.assertEqual(self.last()["argv"], ["login", "--device-auth"])

    def test_codex_api_key_goes_through_stdin_not_argv(self):
        self.ai("login", "--api-key", "codex", "formacion", input="sk-proj-secreta999999\n")
        rec = self.last()
        self.assertEqual(rec["argv"], ["login", "--with-api-key"])
        self.assertNotIn("secreta", " ".join(rec["argv"]))
        auth = self.data / "codex/formacion/auth.json"
        self.assertTrue(auth.exists())

    def test_claude_api_profile_secret_file(self):
        self.ai("login", "--api-key", "claude", "formacion", input="sk-ant-api-clave\n")
        secret = self.data / "secrets/claude-formacion.env"
        self.assertEqual(stat.S_IMODE(secret.stat().st_mode), 0o600)
        self.ai("use", "claude", "formacion", env={"ANTHROPIC_API_KEY": "otra-heredada"})
        self.assertEqual(self.last()["env"]["ANTHROPIC_API_KEY"], "sk-ant-api-clave")
        # Otro perfil no recibe esa clave.
        self.ai("use", "claude", "caminomedio")
        self.assertNotIn("ANTHROPIC_API_KEY", self.last()["env"])
        self.ai("logout", "-y", "claude", "formacion")
        self.assertFalse(secret.exists())

    def test_gemini_logout_only_removes_its_own_files(self):
        gdir = self.data / "gemini/personal/.gemini"
        (gdir / "oauth_creds.json").write_text("{}")
        native = self.home / ".gemini"
        native.mkdir()
        (native / "oauth_creds.json").write_text("{}")
        self.ai("logout", "-y", "gemini", "personal")
        self.assertFalse((gdir / "oauth_creds.json").exists())
        self.assertTrue((native / "oauth_creds.json").exists())

    def test_missing_assistant(self):
        os.unlink(self.bin / "gemini")
        res = self.ai("use", "gemini", "personal", check=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("no está instalado", res.stderr)

    def test_unknown_profile(self):
        res = self.ai("use", "claude", "inexistente", check=False)
        self.assertIn("ai add claude inexistente", res.stderr)

    def test_status_shows_auth_without_secrets(self):
        (self.data / "claude/caminomedio/.credentials.json").write_text('{"accessToken":"sk-ant-oat-zzz"}')
        (self.data / "codex/caminomedio/auth.json").write_text('{"tokens":"zzz"}')
        out = self.ai("status").stdout
        self.assertNotIn("zzz", out)
        lines = {l.split()[1]: l for l in out.splitlines() if l.strip().startswith(("✔", "✘", "?"))
                 and len(l.split()) > 1}
        self.assertIn("✔", [l for l in out.splitlines() if "caminomedio" in l][0])
        self.assertTrue(lines)

    def test_simultaneous_caminomedio_codex_and_claude(self):
        import subprocess
        import sys
        from helpers import AI
        env = dict(self.env)
        procs = [subprocess.Popen([sys.executable, str(AI), "use", p, "caminomedio"], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                 for p in ("codex", "claude")]
        for p in procs:
            self.assertEqual(p.wait(timeout=30), 0)
        recs = {r["name"]: r for r in self.records()}
        self.assertEqual(recs["codex"]["env"]["CODEX_HOME"], str(self.data / "codex/caminomedio"))
        self.assertEqual(recs["claude"]["env"]["CLAUDE_CONFIG_DIR"], str(self.data / "claude/caminomedio"))
        self.assertNotIn("CLAUDE_CONFIG_DIR", recs["codex"]["env"])
        self.assertNotIn("CODEX_HOME", recs["claude"]["env"])
