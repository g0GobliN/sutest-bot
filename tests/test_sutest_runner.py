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

    def run_wrapper(self, code, argv=("sutest-bot", "12")):
        with mock.patch.object(runner, "_waits_for_the_script", return_value=True), \
                mock.patch.object(runner, "_script_path",
                                  return_value=Path("sutest-bot")), \
                mock.patch.object(runner.subprocess, "run") as run, \
                mock.patch.object(runner.sys, "argv", list(argv)):
            run.return_value.returncode = code
            with self.assertRaises(SystemExit) as caught:
                runner.bot()
        return caught.exception.code, run

    def test_a_block_verdict_reaches_the_caller(self):
        self.assertEqual(self.run_wrapper(2)[0], 2)

    def test_an_error_verdict_reaches_the_caller(self):
        self.assertEqual(self.run_wrapper(4)[0], 4)

    def test_the_script_runs_under_this_interpreter_with_the_same_arguments(self):
        _, run = self.run_wrapper(0, argv=("sutest-watch", "list"))
        call = run.call_args[0][0]
        self.assertEqual(call[0], sys.executable)
        self.assertTrue(call[1].endswith("sutest-bot"), call[1])
        self.assertEqual(call[2:], ["list"])


class PosixReplacesTheProcess(unittest.TestCase):
    def test_execv_runs_the_script_in_place(self):
        with mock.patch.object(runner, "_waits_for_the_script", return_value=False), \
                mock.patch.object(runner, "_script_path",
                                  return_value=Path("sutest-bot")), \
                mock.patch.object(runner.subprocess, "run") as run, \
                mock.patch.object(runner.os, "execv") as execv, \
                mock.patch.object(runner.sys, "argv", ["sutest-bot", "--help"]):
            runner.bot()
        self.assertFalse(run.called)
        self.assertEqual(execv.call_args[0][0], sys.executable)
        self.assertEqual(execv.call_args[0][1][2:], ["--help"])


class MissingScript(unittest.TestCase):
    def test_a_package_without_the_script_says_to_reinstall(self):
        with self.assertRaises(SystemExit) as caught:
            runner._script_path("sutest-not-in-this-package")
        self.assertIn("reinstall", str(caught.exception.code))


if __name__ == "__main__":
    unittest.main()
