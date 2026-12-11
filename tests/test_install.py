import os
import subprocess

from helpers import ROOT, AiTestCase


class InstallTest(AiTestCase):
    def run_script(self, name, *args, check=True):
        env = dict(self.env)
        env.pop("XDG_DATA_HOME", None)
        env["PATH"] = f"{self.home}/.local/bin:{env['PATH']}"
        res = subprocess.run(["bash", str(ROOT / name), *args], env=env, capture_output=True,
                             text=True, timeout=120)
        if check and res.returncode != 0:
            self.fail(f"{name}: {res.stdout}\n{res.stderr}")
        return res

    def test_install_idempotent_and_uninstall_keeps_profiles(self):
        self.run_script("install.sh")
        ai = self.home / ".local/bin/ai"
        self.assertTrue(os.access(ai, os.X_OK))
        self.assertTrue((self.home / ".local/share/bash-completion/completions/ai").exists())
        self.assertTrue((self.data / "claude/caminomedio").is_dir())
        out = subprocess.run([str(ai), "version"], env=self.env, capture_output=True, text=True)
        self.assertIn("ai-profiles", out.stdout)
        # Reinstalar no falla ni duplica.
        self.run_script("install.sh")
        (self.data / "claude/caminomedio/.credentials.json").write_text("{}")
        self.run_script("uninstall.sh")
        self.assertFalse(ai.exists())
        self.assertFalse((self.home / ".local/lib/ai-profiles").exists())
        self.assertTrue((self.data / "claude/caminomedio/.credentials.json").exists())
        self.assertTrue((self.tmp / "config/config.json").exists())

    def test_refuses_to_overwrite_foreign_ai(self):
        bindir = self.home / ".local/bin"
        bindir.mkdir(parents=True)
        (bindir / "ai").write_text("#!/bin/sh\necho otra\n")
        res = self.run_script("install.sh", check=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("no pertenece", res.stderr)
        self.assertIn("otra", (bindir / "ai").read_text())
