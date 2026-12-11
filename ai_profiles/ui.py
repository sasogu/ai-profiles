"""Salida de texto con colores discretos y desactivables."""

from __future__ import annotations

import os
import sys

_enabled = True

CODES = {"dim": "2", "bold": "1", "green": "32", "red": "31", "yellow": "33", "cyan": "36", "blue": "34"}


def setup(color: bool) -> None:
    global _enabled
    _enabled = bool(color) and sys.stdout.isatty() and not os.environ.get("NO_COLOR") \
        and os.environ.get("TERM") != "dumb"


def c(text: str, *styles: str) -> str:
    if not _enabled or not styles:
        return text
    seq = ";".join(CODES[s] for s in styles if s in CODES)
    return f"\033[{seq}m{text}\033[0m"


AUTH_MARK = {"ok": ("✔", "green"), "no": ("✘", "red"), "desconocido": ("?", "yellow"),
             "no-instalado": ("–", "dim")}


def auth_badge(state: str, reliable: bool = True) -> str:
    mark, color = AUTH_MARK.get(state, ("?", "yellow"))
    if state == "ok" and not reliable:
        mark = "✔?"
    return c(mark, color) + (" " if len(mark) == 1 else "")


def ask(prompt: str) -> str:
    try:
        return input(prompt)
    except EOFError:
        return ""


def confirm(prompt: str) -> bool:
    return ask(f"{prompt} [s/N] ").strip().lower() in ("s", "si", "sí", "y", "yes")
