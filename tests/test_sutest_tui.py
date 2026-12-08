"""Tests for the dashboard's data layer; the curses drawing itself is not tested."""

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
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
            # The hint depends on the machine, not on the code: a host with a key
            # file and `gh` installed has no next step to print. Pin every input
            # so the test asserts the hint, not this laptop's configuration.
            old = (tui.REPOS, tui.PAUSED, tui.service_state, tui.key_present,
                   tui.shutil_which, tui.detected_projects)
            tui.REPOS, tui.PAUSED = repos, paused
            tui.service_state = lambda: "active"
            tui.key_present = lambda: False
            tui.shutil_which = lambda name: "/usr/bin/gh"
            tui.detected_projects = lambda: []
            try:
                lines = tui.summary({})
            finally:
                (tui.REPOS, tui.PAUSED, tui.service_state, tui.key_present,
                 tui.shutil_which, tui.detected_projects) = old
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


ANSI = None


def plain_text(text: str) -> str:
    """The frame without its escape sequences, for width assertions."""
    global ANSI
    if ANSI is None:
        import re as _re
        ANSI = _re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
    return ANSI.sub("", text)


class Offline(unittest.TestCase):
    """Screen tests never reach a subprocess or the user's real state."""

    def setUp(self):
        detected = mock.patch.object(tui, "detected_projects", return_value=[])
        service = mock.patch.object(tui, "service_state", return_value="active")
        key = mock.patch.object(tui, "key_present", return_value=True)
        detected.start()
        service.start()
        key.start()
        self.addCleanup(detected.stop)
        self.addCleanup(service.stop)
        self.addCleanup(key.stop)

    def view(self, **extra) -> dict:
        view = {"panel": 0, "offset": 0, "selected": 0, "message": "",
                "prompt": None, "buffer": "", "body": ["line one", "line two"],
                "state": {}}
        view.update(extra)
        return view


class Screen(Offline):
    """The frame is a grid: every line the same width, boxes on both sides."""

    def test_the_frame_is_exactly_the_terminal_size(self):
        text = tui.render(self.view(), 90, 24, colour=False)
        lines = plain_text(text).split("\r\n")
        self.assertEqual(len(lines), 24)
        for line in lines:
            self.assertEqual(len(line), 90, line)

    def test_it_is_a_box_with_a_title_a_panel_list_and_keys(self):
        text = plain_text(tui.render(self.view(), 80, 20, colour=False))
        self.assertTrue(text.startswith("┌"))
        self.assertIn("SUTEST BOT", text)
        self.assertIn("Dashboard", text)
        self.assertIn("▸", text, "the open panel has to be marked")
        self.assertIn("q quit", text)
        self.assertIn("? keys", text, "the help hint survives a narrow window")

    def test_a_body_line_longer_than_the_pane_is_cut_not_wrapped(self):
        text = plain_text(tui.render(self.view(body=["x" * 400]), 70, 18, colour=False))
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line), 70)

    def test_a_small_window_still_draws_a_whole_frame(self):
        text = tui.render(self.view(), 20, 5, colour=False)
        self.assertGreaterEqual(len(plain_text(text).split("\r\n")), 12)

    def test_a_prompt_replaces_the_key_line(self):
        view = self.view(prompt="add a project: ", buffer="own")
        self.assertIn("add a project: own",
                      plain_text(tui.render(view, 80, 20, colour=False)))

    def test_a_message_replaces_the_key_line(self):
        view = self.view(message="paused owner/name")
        self.assertIn("paused owner/name",
                      plain_text(tui.render(view, 80, 20, colour=False)))

    def test_colour_is_opt_out(self):
        coloured = tui.render(self.view(), 80, 20, colour=True)
        bare = tui.render(self.view(), 80, 20, colour=False)
        self.assertIn("38;", coloured)
        self.assertIn("48;", coloured, "the frame paints the indigo field")
        self.assertNotIn("38;", bare)
        self.assertNotIn("48;", bare)
        self.assertIn("\x1b[H", bare, "the frame still goes to the home position")

    def test_the_header_carries_the_seal_and_the_family_name(self):
        text = plain_text(tui.render(self.view(), 90, 20, colour=False))
        self.assertIn("● SUTEST BOT", text)
        self.assertIn("sutra alive", text)
        self.assertIn("Always reviewed", text)

    def test_the_selection_mark_is_the_only_brass_in_the_body(self):
        view = self.view(panel=tui.PROJECTS_PANEL, body=["owner/one", "owner/two"],
                         selected=1)
        with mock.patch.object(tui, "truecolour", return_value=True):
            drawn = tui.render(view, 90, 20, colour=True)
        self.assertIn("\x1b[0;1;38;2;214;178;94", drawn, "the mark is brass, bold")
        self.assertIn("▸", plain_text(drawn))

    def test_the_projects_panel_marks_the_selected_row(self):
        view = self.view(panel=tui.PROJECTS_PANEL,
                         body=["owner/one  pinned", "owner/two  detected"], selected=1)
        text = plain_text(tui.render(view, 90, 20, colour=False))
        marked = [line for line in text.split("\r\n") if "▸" in line]
        self.assertEqual(len(marked), 1)
        self.assertIn("owner/two", marked[0])


class Palette(unittest.TestCase):
    def test_true_colour_uses_the_mark_itself(self):
        with mock.patch.object(tui, "truecolour", return_value=True):
            colours = tui.palette()
        self.assertEqual(colours["bg"], "48;2;25;25;47")
        self.assertEqual(colours["ink"], "38;2;236;229;205")
        self.assertEqual(colours["brass"], "38;2;214;178;94")

    def test_a_256_colour_console_gets_the_nearest_three(self):
        with mock.patch.object(tui, "truecolour", return_value=False):
            colours = tui.palette()
        self.assertEqual(colours["bg"], "48;5;17")
        for role in ("ink", "brass", "muted"):
            self.assertTrue(colours[role].startswith("38;5;"), role)

    def test_the_console_is_asked_before_the_palette_is_chosen(self):
        with mock.patch.dict(os.environ, {"COLORTERM": "truecolor",
                                         "TERM": "xterm-256color"}):
            self.assertTrue(tui.truecolour())
        with mock.patch.dict(os.environ, {"COLORTERM": "", "TERM": "xterm-256color"}):
            self.assertFalse(tui.truecolour())


class Keys(unittest.TestCase):
    def test_arrows_are_named(self):
        self.assertEqual(tui.decode_key("\x1b[A")[0], "up")
        self.assertEqual(tui.decode_key("\x1b[B")[0], "down")
        self.assertEqual(tui.decode_key("\x1b[C")[0], "right")
        self.assertEqual(tui.decode_key("\x1b[D")[0], "left")

    def test_page_keys_and_a_lone_escape(self):
        self.assertEqual(tui.decode_key("\x1b[5~")[0], "pageup")
        self.assertEqual(tui.decode_key("\x1b[6~")[0], "pagedown")
        self.assertEqual(tui.decode_key("\x1b")[0], "escape")

    def test_enter_tab_and_letters(self):
        self.assertEqual(tui.decode_key("\r")[0], "enter")
        self.assertEqual(tui.decode_key("\t")[0], "tab")
        self.assertEqual(tui.decode_key("a")[0], "a")
        self.assertEqual(tui.decode_key("\x7f")[0], "backspace")

    def test_the_windows_arrow_table_covers_the_four_directions(self):
        self.assertEqual(set(tui.windows_keys().values()),
                         {"up", "down", "left", "right", "pageup", "pagedown",
                          "home", "end"})


class Actions(Offline):
    def test_a_number_jumps_to_that_panel(self):
        view = tui.apply_key(self.view(), "3")
        self.assertEqual(tui.PANELS[view["panel"]], "Reviews")

    def test_question_mark_opens_the_help_panel(self):
        view = tui.apply_key(self.view(), "?")
        self.assertEqual(tui.PANELS[view["panel"]], "Help")
        self.assertTrue(any("pause" in line for line in view["body"]))
        self.assertTrue(any("Windows" in line for line in view["body"]))

    def test_a_opens_a_prompt_and_escape_cancels_it(self):
        view = tui.apply_key(self.view(), "a")
        self.assertIsNotNone(view["prompt"])
        view = tui.apply_key(view, "o")
        self.assertEqual(view["buffer"], "o")
        view = tui.apply_key(view, "escape")
        self.assertIsNone(view["prompt"])

    def test_a_typed_project_goes_through_the_watcher(self):
        view = self.view()
        with mock.patch.object(tui, "watcher",
                               return_value=(True, "watching owner/name")) as run:
            view = tui.apply_key(view, "a")
            for char in "owner/name":
                view = tui.apply_key(view, char)
            view = tui.apply_key(view, "enter")
        run.assert_called_once_with("add", "owner/name")
        self.assertIn("watching owner/name", view["message"])

    def test_p_with_no_project_selected_says_so(self):
        view = tui.apply_key(self.view(), "p")
        self.assertIn("Projects panel", view["message"])

    def test_r_reads_the_state_again(self):
        with mock.patch.object(tui, "read_json", return_value={"owner/one#1": "abc"}):
            view = tui.apply_key(self.view(), "r")
        self.assertEqual(view["message"], "read again")
        self.assertTrue(any("#1" in line for line in tui.panel_lines("Reviews", view["state"])))

    def test_q_quits(self):
        self.assertTrue(tui.apply_key(self.view(), "q").get("quit"))


class NotATerminal(Offline):
    def test_a_pipe_gets_the_plain_panels(self):
        out = io.StringIO()
        with mock.patch.object(sys, "stdout", out), \
                mock.patch.object(sys, "stdin", io.StringIO()):
            self.assertEqual(tui.main([]), 0)
        text = out.getvalue()
        self.assertIn("== Dashboard ==", text)
        self.assertIn("== Settings ==", text)


class Privacy(unittest.TestCase):
    def test_the_home_directory_is_shown_as_a_tilde(self):
        with mock.patch.object(tui, "HOME", Path("C:/Users/someone")):
            self.assertEqual(tui.short_path("C:/Users/someone"), "~")
            self.assertEqual(tui.short_path("C:/Users/someone/AppData/Local/x"),
                             "~/AppData/Local/x")
            self.assertEqual(tui.short_path("C:\\Users\\someone\\repos"),
                             "~\\repos")
            # A mixed spelling is one path: shorten the prefix, keep the tail.
            self.assertEqual(tui.short_path("C:/Users/someone/repos/x"), "~/repos/x")
            self.assertEqual(tui.short_path("C:/Users/someone"), "~")
            # A path outside the home directory is untouched.
            self.assertEqual(tui.short_path("/srv/data"), "/srv/data")
            self.assertEqual(tui.short_path("D:/work"), "D:/work")

    def test_a_settings_panel_never_carries_the_user_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            old = (tui.HOME, tui.STATE, tui.REPOS, tui.PAUSED, tui.LOG, tui.CONFIG)
            tui.HOME = home
            tui.STATE = home / "data" / "state.json"
            tui.REPOS, tui.PAUSED = home / "repos", home / "paused"
            tui.LOG, tui.CONFIG = home / "reviewer.log", home / "config.json"
            try:
                body = "\n".join(tui.settings_lines(0))
            finally:
                (tui.HOME, tui.STATE, tui.REPOS, tui.PAUSED, tui.LOG,
                 tui.CONFIG) = old
        self.assertNotIn(str(home), body)
        self.assertIn("~", body)


class Settings(Offline):
    """Settings are edited in place; the key goes to the key file, not the config."""

    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.config = self.home / "config.json"
        self.config.write_text("{}", encoding="utf-8")
        old = (tui.HOME, tui.CONFIG, tui.CREDENTIALS)
        tui.HOME, tui.CONFIG, tui.CREDENTIALS = self.home, self.config, self.home / "key"

        def restore():
            tui.HOME, tui.CONFIG, tui.CREDENTIALS = old

        self.addCleanup(restore)

    def settings(self) -> dict:
        view = self.view()
        view["panel"] = tui.SETTINGS_PANEL
        return tui.load(view)

    def type_into(self, view: dict, text: str) -> dict:
        view["buffer"] = ""
        for char in text:
            view = tui.apply_key(view, char)
        return tui.apply_key(view, "enter")

    def saved(self) -> dict:
        return json.loads(self.config.read_text(encoding="utf-8"))

    def test_the_panel_marks_exactly_one_field(self):
        body = self.settings()["body"]
        self.assertIn("▸ Provider", "\n".join(body))
        self.assertEqual(len([line for line in body if line.startswith("▸")]), 1)
        for label, _section, _key, _ask, _parse in tui.EDITABLE:
            self.assertTrue(any(line.endswith(label) or label in line for line in body), label)

    def test_the_arrows_walk_the_fields(self):
        view = tui.apply_key(self.settings(), "down")
        self.assertEqual(view["field"], 1)
        self.assertTrue(any(line.startswith("▸ Interface") for line in view["body"]))
        view = tui.apply_key(view, "up")
        self.assertTrue(any(line.startswith("▸ Provider") for line in view["body"]))

    def test_enter_prefills_the_value_that_is_there_now(self):
        view = tui.apply_key(tui.apply_key(self.settings(), "down"), "down")
        view = tui.apply_key(view, "enter")
        self.assertIn("model id", view["prompt"])
        self.assertEqual(view["buffer"], "deepseek/deepseek-v4.1-flash")

    def test_a_typed_model_is_saved_to_the_config(self):
        view = tui.apply_key(tui.apply_key(self.settings(), "down"), "down")
        view = self.type_into(tui.apply_key(view, "enter"), "big-model")
        self.assertEqual(self.saved()["provider"]["model"], "big-model")
        self.assertEqual(view["message"], "model saved: big-model")
        self.assertTrue(any("big-model" in line for line in view["body"]))

    def test_what_cannot_be_used_is_refused_and_nothing_is_written(self):
        view = tui.apply_key(self.settings(), "down")
        view = self.type_into(tui.apply_key(view, "enter"), "grpc")
        self.assertIn("not saved", view["message"])
        self.assertIn("openai or anthropic", view["message"])
        self.assertEqual(self.saved(), {})

    def test_the_interval_has_a_floor_and_a_ceiling(self):
        view = self.settings()
        for _ in range(len(tui.EDITABLE) - 1):
            view = tui.apply_key(view, "down")
        self.assertTrue(any(line.startswith("▸ Interval") for line in view["body"]))
        refused = self.type_into(tui.apply_key(view, "enter"), "5")
        self.assertIn("not saved", refused["message"])
        accepted = self.type_into(tui.apply_key(view, "enter"), "300")
        self.assertEqual(self.saved()["workspace"]["interval"], 300)
        self.assertEqual(accepted["message"], "interval saved: 300")

    def test_owners_become_a_list(self):
        view = self.settings()
        for _ in range(5):  # Owners is the sixth field
            view = tui.apply_key(view, "down")
        view = self.type_into(tui.apply_key(view, "enter"), "@alice, bob")
        self.assertEqual(self.saved()["workspace"]["owners"], ["alice", "bob"])

    def test_escape_changes_nothing(self):
        view = tui.apply_key(self.settings(), "enter")
        view = tui.apply_key(view, "zzz"[0])
        view = tui.apply_key(view, "escape")
        self.assertIsNone(view["prompt"])
        self.assertEqual(self.saved(), {})

    def test_the_api_key_is_typed_blind_and_stored_in_the_key_file(self):
        view = self.settings()
        for _ in range(4):  # the fifth field
            view = tui.apply_key(view, "down")
        self.assertTrue(any(line.startswith("▸ API key") for line in view["body"]))
        view = tui.apply_key(view, "enter")
        self.assertTrue(view["secret"])
        self.assertEqual(view["buffer"], "")
        for char in "sk-live-123":
            view = tui.apply_key(view, char)
        drawn = plain_text(tui.render(view, 110, 24, colour=False))
        self.assertNotIn("sk-live-123", drawn)
        self.assertIn("•" * 11, drawn)
        view = tui.apply_key(view, "enter")
        self.assertEqual((self.home / "key").read_text(encoding="utf-8").strip(),
                         "sk-live-123")
        self.assertNotIn("sk-live-123", self.config.read_text(encoding="utf-8"))
        self.assertIn("API key saved", view["message"])


if __name__ == "__main__":
    unittest.main()
