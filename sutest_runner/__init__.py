"""Entry points for the three installed commands.

The executables are self-contained standard-library scripts. A build step copies
them next to this module, and these functions run the copy with the interpreter
that installed the package, so a virtual environment or pipx stays isolated.
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path


def _run(name: str) -> None:
    path = Path(__file__).resolve().parent / name
    if not path.exists():
        raise SystemExit(f"{name} is missing from the installed package; reinstall sutest-bot")
    sys.argv[0] = name
    runpy.run_path(str(path), run_name="__main__")


def bot() -> None:
    _run("sutest-bot")


def watch() -> None:
    _run("sutest-watch")


def tui() -> None:
    _run("sutest-tui")
