"""Entry points for the three installed commands.

The executables are self-contained standard-library scripts. A build step copies
them next to this module, and these functions run the copy with the interpreter
that installed the package, so a virtual environment or pipx stays isolated.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _waits_for_the_script() -> bool:
    """True where a process image cannot be replaced in place (Windows)."""
    return os.name == "nt"


def _script_path(name: str) -> Path:
    """The packaged copy of a script, or a refusal that says what to do."""
    path = Path(__file__).resolve().parent / name
    if not path.exists():
        raise SystemExit(f"{name} is missing from the installed package; reinstall sutest-bot")
    return path


def _run(name: str) -> None:
    """Run the script under the installing interpreter.

    On POSIX ``execv`` replaces this wrapper, so the script gets its real
    ``__file__`` and ``argv[0]``, sibling lookups resolve next to the packaged
    copy, and no state leaks from the wrapper process.

    Windows cannot replace a process image: ``execv`` starts the script as a
    separate process and exits 0 at once. The verdict would then be lost, which
    matters because these commands use their exit code as the answer (0 PASS,
    1 NEEDS_REVISION, 2 BLOCK, 4 ERROR) and the watcher reads it. There the
    wrapper waits for the script and exits with the code it gave.
    """
    path = _script_path(name)
    call = [sys.executable, str(path), *sys.argv[1:]]
    if _waits_for_the_script():
        raise SystemExit(subprocess.run(call).returncode)
    os.execv(sys.executable, call)


def bot() -> None:
    _run("sutest-bot")


def watch() -> None:
    _run("sutest-watch")


def tui() -> None:
    _run("sutest-tui")
