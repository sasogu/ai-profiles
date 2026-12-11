"""Entorno de pruebas: directorios temporales y asistentes simulados."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AI = ROOT / "bin" / "ai"

FAKE = r"""#!/usr/bin/env python3
# Asistente simulado: registra argv, cwd y variables relevantes.
import json, os, sys
name = os.path.basename(sys.argv[0])
keys = [k for k in os.environ if k.startswith(("CODEX", "CLAUDE", "GEMINI", "ANTHROPIC",
        "OPENAI", "GOOGLE", "AI_PROFILE"))]
rec = {"name": name, "argv": sys.argv[1:], "cwd": os.getcwd(),
       "env": {k: os.environ[k] for k in keys}}
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(json.dumps(rec) + "\n")
if name == "claude" and sys.argv[1:3] == ["auth", "status"]:
    home = os.environ.get("CLAUDE_CONFIG_DIR", "")
    logged = os.path.exists(os.path.join(home, ".credentials.json")) if home else False
    print(json.dumps({"loggedIn": logged, "email": "x@example.org" if logged else None,
                      "authMethod": "claude.ai"}))
elif name == "codex" and sys.argv[1:3] == ["login", "status"]:
    home = os.environ.get("CODEX_HOME", "")
    if home and os.path.exists(os.path.join(home, "auth.json")):
        print("Logged in using ChatGPT")
    else:
        print("Not logged in"); sys.exit(1)
elif os.environ.get("FAKE_SLEEP"):
    import time; time.sleep(float(os.environ["FAKE_SLEEP"]))
elif "--version" in sys.argv:
    print(name + " 9.9.9-fake")
elif name == "codex" and "--with-api-key" in sys.argv:
    key = sys.stdin.readline().strip()
    with open(os.path.join(os.environ["CODEX_HOME"], "auth.json"), "w") as fh:
        fh.write(json.dumps({"OPENAI_API_KEY": key}))
"""


class AiTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ai profiles test "))  # con espacios
        self.home = self.tmp / "home dir"
        self.bin = self.tmp / "bin"
        for d in (self.home, self.bin):
            d.mkdir(parents=True)
        for name in ("codex", "claude", "gemini"):
            p = self.bin / name
            p.write_text(FAKE)
            p.chmod(0o755)
        self.log = self.tmp / "fake.log"
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "AI_PROFILES_CONFIG_DIR": str(self.tmp / "config"),
            "AI_PROFILES_DATA_DIR": str(self.tmp / "data"),
            "FAKE_LOG": str(self.log),
            "NO_COLOR": "1",
            "LANG": "C.UTF-8",
        }
        self.tmux_socket = None

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ai(self, *args, env=None, input=None, cwd=None, check=True):
        full_env = dict(self.env)
        full_env.update(env or {})
        res = subprocess.run([sys.executable, str(AI), *args], env=full_env, input=input,
                             capture_output=True, text=True, cwd=cwd or str(self.home), timeout=60)
        if check and res.returncode != 0:
            self.fail(f"ai {' '.join(args)} → {res.returncode}\n{res.stdout}\n{res.stderr}")
        return res

    def records(self):
        if not self.log.exists():
            return []
        return [json.loads(l) for l in self.log.read_text().splitlines() if l.strip()]

    def last(self):
        recs = self.records()
        self.assertTrue(recs, "el asistente simulado no se ejecutó")
        return recs[-1]

    @property
    def data(self):
        return self.tmp / "data"
