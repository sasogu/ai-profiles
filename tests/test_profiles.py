import json
import os
import stat

from helpers import AiTestCase


class ProfilesTest(AiTestCase):
    def test_init_creates_seven_profiles_with_private_permissions(self):
        self.ai("init")
        expected = ["codex/personal", "codex/formacion", "codex/caminomedio",
                    "claude/personal", "claude/formacion", "claude/caminomedio", "gemini/personal"]
        for key in expected:
            d = self.data / key
            self.assertTrue(d.is_dir(), key)
            self.assertEqual(stat.S_IMODE(d.stat().st_mode), 0o700, key)
        cfg = self.tmp / "config" / "config.json"
        self.assertEqual(stat.S_IMODE(cfg.stat().st_mode), 0o600)
        # Codex: credenciales en fichero del perfil, no en el llavero.
        self.assertIn('cli_auth_credentials_store = "file"',
                      (self.data / "codex/caminomedio/config.toml").read_text())
        self.assertTrue((self.data / "gemini/personal/.gemini").is_dir())
        # Idempotente.
        out = self.ai("init").stdout
        self.assertIn("ninguno", out)

    def test_registry_has_no_secrets(self):
        self.ai("init")
        self.ai("login", "--api-key", "claude", "formacion", input="sk-ant-SECRETO123456789\n",
                check=False)
        text = (self.tmp / "config" / "config.json").read_text()
        self.assertNotIn("SECRETO", text)

    def test_default_profile_reserved(self):
        res = self.ai("add", "claude", "default", check=False)
        self.assertNotEqual(res.returncode, 0)
        res = self.ai("remove", "-y", "claude", "default", check=False)
        self.assertNotEqual(res.returncode, 0)

    def test_invalid_names_rejected(self):
        for bad in ("Mayus", "con espacio", "../x", ""):
            res = self.ai("add", "codex", bad, check=False)
            self.assertNotEqual(res.returncode, 0, bad)

    def test_unknown_provider(self):
        res = self.ai("add", "copilot", "x", check=False)
        self.assertIn("desconocido", res.stderr)

    def test_rename_and_remove_to_trash(self):
        self.ai("add", "claude", "pruebas")
        (self.data / "claude/pruebas/marca").write_text("x")
        self.ai("rename", "claude", "pruebas", "otra")
        self.assertTrue((self.data / "claude/otra/marca").exists())
        self.assertFalse((self.data / "claude/pruebas").exists())
        self.ai("remove", "-y", "claude", "otra")
        self.assertFalse((self.data / "claude/otra").exists())
        trash = list((self.data / ".papelera").iterdir())
        self.assertEqual(len(trash), 1)
        self.assertTrue((trash[0] / "marca").exists())
        reg = json.loads((self.tmp / "config/config.json").read_text())
        self.assertNotIn("otra", reg["profiles"]["claude"])

    def test_list_and_completion(self):
        self.ai("init")
        out = self.ai("list").stdout
        self.assertIn("Camino Medio", out)
        comp = self.ai("__complete", "3", "use", "claude", "").stdout.split()
        self.assertEqual(set(comp), {"personal", "formacion", "caminomedio", "default"})
        comp = self.ai("__complete", "1", "").stdout.split()
        self.assertIn("project", comp)
