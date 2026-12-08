"""Tests for the dashboard's data layer; the curses drawing itself is not tested."""

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import sys
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

LOADER = importlib.machinery.SourceFileLoader(
    "sutesttui", str(Path(__file__).resolve().parent.parent / "sutest-tui"))
SPEC = importlib.util.spec_from_loader("sutesttui", LOADER)
tui = importlib.util.module_from_spec(SPEC)
sys.modules["sutesttui"] = tui
LOADER.exec_module(tui)


class WatchList(unittest.TestCase):
    def test_pinned_paused_and_detected_rows_are_read(self):
        text = ("pinned   owner/one\n"
                "paused   owner/two\n"
                "detected owner/three  (commit within 24h)\n")
        self.assertEqual(tui.parse_watch_list(text),
                         [("owner/one", "pinned"), ("owner/two", "paused"),
                          ("owner/three", "detected")])

    def test_no_project_is_an_empty_list(self):
        self.assertEqual(tui.parse_watch_list("no active repository (file: x)"), [])

    def test_the_order_of_the_state_and_repository_is_not_assumed(self):
        text = "owner/one  pinned\nowner/two  detected  (commit within 24h)\n"
        self.assertEqual(tui.parse_watch_list(text),
                         [("owner/one", "pinned"), ("owner/two", "detected")])

    def test_a_repository_whose_owner_looks_like_a_state_is_still_the_repo(self):
        self.assertEqual(tui.parse_watch_list("pinned  pinned/foo\n"),
                         [("pinned/foo", "pinned")])

    def test_a_path_in_the_suffix_is_not_the_repository(self):
        text = "detected owner/name  (checkout /opt/example/project)\n"
        self.assertEqual(tui.parse_watch_list(text), [("owner/name", "detected")])

    def test_an_unknown_mark_keeps_the_repository_visible(self):
        self.assertEqual(tui.parse_watch_list("pinned*  owner/name\n"),
                         [("owner/name", "unknown")])


class Projects(unittest.TestCase):
    def test_pinned_paused_and_detected_are_merged_in_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            repos = Path(tmp) / "repos"
            paused = Path(tmp) / "paused"
            repos.write_text("# header\nowner/one\nowner/two\n", encoding="utf-8")
            paused.write_text("# header\nowner/two\n", encoding="utf-8")
            old_repos, old_paused = tui.REPOS, tui.PAUSED
            tui.REPOS, tui.PAUSED = repos, paused
            try:
                rows = tui.project_rows(detected=["owner/three", "owner/one"])
            finally:
                tui.REPOS, tui.PAUSED = old_repos, old_paused
        self.assertEqual(rows, [("owner/one", "pinned"), ("owner/two", "paused"),
                                ("owner/three", "detected")])

    def test_a_detected_repository_that_is_paused_is_paused(self):
        with tempfile.TemporaryDirectory() as tmp:
            repos = Path(tmp) / "repos"
            paused = Path(tmp) / "paused"
            repos.write_text("", encoding="utf-8")
            paused.write_text("owner/three\n", encoding="utf-8")
            old_repos, old_paused = tui.REPOS, tui.PAUSED
            tui.REPOS, tui.PAUSED = repos, paused
            try:
                rows = tui.project_rows(detected=["owner/three"])
            finally:
                tui.REPOS, tui.PAUSED = old_repos, old_paused
        self.assertEqual(rows, [("owner/three", "paused")])


class StateRows(unittest.TestCase):
    def test_reviews_are_newest_key_first(self):
        state = {"owner/name#1": "a" * 40, "owner/name#2": "b" * 40}
        self.assertEqual(tui.review_rows(state),
                         [("owner/name", "2", "b" * 12), ("owner/name", "1", "a" * 12)])

    def test_issues_use_the_bang_marker(self):
        state = {"owner/name!7": "c" * 40}
        self.assertEqual(tui.issue_rows(state), [("owner/name", "7", "c" * 12)])

    def test_an_unrelated_key_is_ignored(self):
        self.assertEqual(tui.review_rows({"plain": "x"}), [])
        self.assertEqual(tui.issue_rows({"owner/name#1": "x"}), [])

    def test_a_key_with_both_markers_is_in_neither_panel(self):
        both = {"owner/name#1!2": "x"}
        self.assertEqual(tui.review_rows(both), [])
        self.assertEqual(tui.issue_rows(both), [])


class Summary(unittest.TestCase):
    def test_summary_counts_projects_and_reviews(self):
        with tempfile.TemporaryDirectory() as tmp:
            repos = Path(tmp) / "repos"
            paused = Path(tmp) / "paused"
            repos.write_text("owner/one\nowner/two\n", encoding="utf-8")
            paused.write_text("owner/two\n", encoding="utf-8")
            old = (tui.REPOS, tui.PAUSED, tui.service_state)
            tui.REPOS, tui.PAUSED = repos, paused
            tui.service_state = lambda: "active"
            try:
                lines = tui.summary({"owner/one#1": "a" * 40, "owner/one!2": "b" * 40})
            finally:
                tui.REPOS, tui.PAUSED, tui.service_state = old
        self.assertTrue(any("2 registered, 1 paused" in line for line in lines))
        self.assertTrue(any("1 head(s)" in line for line in lines))
        self.assertTrue(any("1 issue(s)" in line for line in lines))


class Panels(unittest.TestCase):
    def test_the_issues_panel_lists_triaged_issues(self):
        lines = tui.panel_lines("Issues", {"owner/name!7": "c" * 40})
        self.assertTrue(any("#7" in line for line in lines))

    def test_the_dashboard_hints_at_setup_when_nothing_is_registered(self):
        with tempfile.TemporaryDirectory() as tmp:
            repos = Path(tmp) / "repos"
            paused = Path(tmp) / "paused"
            repos.write_text("", encoding="utf-8")
            paused.write_text("", encoding="utf-8")
            old = (tui.REPOS, tui.PAUSED, tui.service_state)
            tui.REPOS, tui.PAUSED = repos, paused
            tui.service_state = lambda: "active"
            try:
                lines = tui.summary({})
            finally:
                tui.REPOS, tui.PAUSED, tui.service_state = old
        self.assertTrue(any("sutest-bot setup" in line for line in lines))

    def test_a_comment_or_empty_credential_is_not_a_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".dsh").mkdir()
            credentials = home / ".dsh/.credentials.yaml"
            config = home / "config.json"
            # json.dumps, not an f-string: a Windows path in JSON needs escaped
            # backslashes, and a raw one makes the config unreadable.
            config.write_text(json.dumps({"provider": {
                "key_env": "SUTEST_TEST_KEY",
                "key_file": str(credentials)}}), encoding="utf-8")
            old = (tui.HOME, tui.CONFIG, tui.CREDENTIALS)
            tui.HOME, tui.CONFIG, tui.CREDENTIALS = home, config, home / "key"
            try:
                credentials.write_text("SUTEST_TEST_KEY:\n", encoding="utf-8")
                self.assertFalse(tui.key_present())
                credentials.write_text("# SUTEST_TEST_KEY: abc\n", encoding="utf-8")
                self.assertFalse(tui.key_present())
                credentials.write_text("SUTEST_TEST_KEY: abc\n", encoding="utf-8")
                self.assertTrue(tui.key_present())
            finally:
                tui.HOME, tui.CONFIG, tui.CREDENTIALS = old

    def test_the_key_variable_and_path_come_from_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text(
                '{"provider": {"key_env": "MY_KEY", "key_file": "~/.creds/keys.yaml"}}',
                encoding="utf-8")
            old = tui.CONFIG
            tui.CONFIG = config
            try:
                name, path = tui.key_sources()
            finally:
                tui.CONFIG = old
        self.assertEqual(name, "MY_KEY")
        self.assertEqual(path, Path("~/.creds/keys.yaml").expanduser())


class Tty(io.StringIO):
    """A stream that claims to be a terminal, so main takes the interactive path."""

    def isatty(self) -> bool:
        return True


class WithoutCurses(unittest.TestCase):
    """The dashboard only reads state, so a platform without curses still gets it."""

    def test_the_plain_panels_are_printed_and_the_reason_is_said(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            state.write_text("{}", encoding="utf-8")
            out, err = Tty(), io.StringIO()
            with mock.patch.object(tui, "STATE", state), \
                    mock.patch.object(tui, "curses", None), \
                    mock.patch.object(sys, "stdout", out), \
                    mock.patch.object(sys, "stdin", Tty()), \
                    mock.patch.object(sys, "stderr", err):
                self.assertEqual(tui.main([]), 0)
        self.assertIn("Dashboard", out.getvalue())
        self.assertIn("curses", err.getvalue())


if __name__ == "__main__":
    unittest.main()
