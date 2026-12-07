"""Build the command scripts into the package so the entry points can run them."""

from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py

SCRIPTS = ("sutest-bot", "sutest-watch", "sutest-tui")


class build_py(_build_py):
    def run(self):
        super().run()
        target = Path(self.build_lib) / "sutest_runner"
        target.mkdir(parents=True, exist_ok=True)
        for name in SCRIPTS:
            (target / name).write_bytes((Path(__file__).parent / name).read_bytes())


setup(cmdclass={"build_py": build_py})
