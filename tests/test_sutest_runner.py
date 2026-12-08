"""Tests for the installed commands' wrapper.

The three console commands are thin wrappers around the packaged scripts. Their
exit code is the review verdict, so a wrapper that loses it breaks the watcher.
"""

import sys
import unittest
import unittest.mock as mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sutest_runner as runner  # noqa: E402  (after the path fix above)


class WindowsExitCode(unittest.TestCase):
    """Windows cannot exec in place, so the wrapper has to forward the code."""

    def run_wrapper(self, code):
        with mock.patch.object(runner.os, "name", "nt"), \
                mock.patch.object(runner.subprocess, "run") as run, \
                mock.patch.object(runner.sys, "argv", ["sutest-bot", "12"]), \
                mock.patch.object(Path, "exists", return_value=True):
            run.return_value.returncode = code
            with self.assertRaises(SystemExit) as caught:
                runner.bot()
        return caught.exception.code

    def test_a_block_verdict_reaches_the_caller(self):
        self.assertEqual(self.run_wrapper(2), 2)

    def test_an_error_verdict_reaches_the_caller(self):
        self.assertEqual(self.run_wrapper(4), 4)

    def test_the_script_runs_under_this_interpreter(self):
        with mock.patch.object(runner.os, "name", "nt"), \
                mock.patch.object(runner.subprocess, "run") as run, \
                mock.patch.object(runner.sys, "argv", ["sutest-watch", "list"]), \
                mock.patch.object(Path, "exists", return_value=True):
            run.return_value.returncode = 0
            with self.assertRaises(SystemExit):
                runner.watch()
        call = run.call_args[0][0]
        self.assertEqual(call[0], sys.executable)
        self.assertTrue(call[1].endswith("sutest-watch"), call[1])
        self.assertEqual(call[2:], ["list"])


class MissingScript(unittest.TestCase):
    def test_a_package_without_the_script_says_to_reinstall(self):
        with mock.patch.object(Path, "exists", return_value=False):
            with self.assertRaises(SystemExit) as caught:
                runner.tui()
        self.assertIn("reinstall", str(caught.exception.code))


if __name__ == "__main__":
    unittest.main()
