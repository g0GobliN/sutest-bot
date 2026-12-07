"""Entry points for the three installed commands.

The executables are self-contained standard-library scripts. A build step copies
them next to this module, and these functions run the copy with the interpreter
that installed the package, so a virtual environment or pipx stays isolated.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _run(name: str) -> None:
    """Replace this wrapper with the script, under the installing interpreter.

    ``execv`` gives the script its real ``__file__`` and a real ``argv[0]``, so
    sibling lookups resolve next to the packaged copy and no state leaks from
    the wrapper process.
    """
    path = Path(__file__).resolve().parent / name
    if not path.exists():
        raise SystemExit(f"{name} is missing from the installed package; reinstall sutest-bot")
    os.execv(sys.executable, [sys.executable, str(path), *sys.argv[1:]])


def bot() -> None:
    _run("sutest-bot")


def watch() -> None:
    _run("sutest-watch")


def tui() -> None:
    _run("sutest-tui")
