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


@unittest.skipIf(os.name == "nt", "POSIX pty test")
class PosixKeys(unittest.TestCase):
    def read_key(self, payload: bytes) -> str:
        import pty
        import tty
        master, slave = pty.openpty()
        try:
            tty.setraw(slave)
            stream = open(os.dup(slave), "r", encoding="utf-8", newline="")
            try:
                os.write(master, payload)
                terminal = tui.Terminal()
                terminal.fd = slave
                with mock.patch.object(sys, "stdin", stream):
                    return terminal._posix_key()
            finally:
                stream.close()
        finally:
            os.close(master)
            os.close(slave)

    def test_an_arrow_sent_in_one_write_is_not_escape(self):
        self.assertEqual(self.read_key(b"\x1b[A"), "up")

    def test_a_plain_letter_still_decodes(self):
        self.assertEqual(self.read_key(b"a"), "a")

    def test_a_utf8_character_still_decodes(self):
        self.assertEqual(self.read_key("é".encode("utf-8")), "é")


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
        with mock.patch.object(tui, "fetch_models", side_effect=OSError("offline")):
            view = tui.apply_key(view, "enter")
        self.assertIn("model id", view["prompt"])
        self.assertEqual(view["buffer"], "deepseek/deepseek-v4.1-flash")

    def test_a_typed_model_is_saved_to_the_config(self):
        view = tui.apply_key(tui.apply_key(self.settings(), "down"), "down")
        with mock.patch.object(tui, "fetch_models", side_effect=OSError("offline")):
            view = tui.apply_key(view, "enter")
        view = self.type_into(view, "big-model")
        self.assertEqual(self.saved()["provider"]["model"], "big-model")
        self.assertEqual(view["message"], "model saved: big-model")
        self.assertTrue(any("big-model" in line for line in view["body"]))

    def test_what_cannot_be_used_is_refused_and_nothing_is_written(self):
        view = tui.apply_key(self.settings(), "down")
        view = tui.apply_key(view, "enter")
        self.assertEqual(view["choices"]["kind"], "interface")
        self.assertEqual([item["value"] for item in view["choices"]["items"]],
                         ["openai", "anthropic"])
        # A filter that matches no offered value cannot select or save anything.
        for char in "grpc":
            view = tui.apply_key(view, char)
        view = tui.apply_key(view, "enter")
        self.assertEqual(view["choices"]["kind"], "interface")
        self.assertEqual(self.saved(), {})
        # The same refusal still holds at the data layer.
        with self.assertRaises(ValueError) as raised:
            tui.save_setting("provider", "interface", "grpc")
        self.assertIn("openai or anthropic", str(raised.exception))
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

    def test_provider_picker_updates_preset_and_keeps_key_provider(self):
        self.config.write_text(json.dumps({"provider": {
            "name": "CommandCode", "key_provider": "CommandCode"}}), encoding="utf-8")
        view = tui.apply_key(self.settings(), "enter")
        self.assertEqual(view["choices"]["kind"], "provider")
        self.assertIn("OpenCode Zen", [item["label"] for item in view["choices"]["items"]])
        self.assertIn("OpenCode Go", [item["label"] for item in view["choices"]["items"]])
        for char in "zen":
            view = tui.apply_key(view, char)
        view = tui.apply_key(view, "enter")
        provider = self.saved()["provider"]
        self.assertEqual(provider, {
            "name": "OpenCode Zen", "interface": "openai",
            "base_url": "https://opencode.ai/zen/v1", "model": "",
            "key_env": "OPENCODE_API_KEY", "key_file": "",
            "key_provider": "CommandCode"})
        self.assertIsNone(view.get("choices"))
        self.assertEqual(view["message"], "provider saved: OpenCode Zen")
        self.assertIn("https://opencode.ai/zen/v1", "\n".join(view["body"]))
        # The Go preset keeps a distinct endpoint on screen too.
        view = tui.apply_key(view, "enter")
        for char in "Go":
            view = tui.apply_key(view, char)
        view = tui.apply_key(view, "enter")
        self.assertIn("https://opencode.ai/zen/go/v1", "\n".join(view["body"]))
        self.assertEqual(self.saved()["provider"]["name"], "OpenCode Go")
        self.assertEqual(self.saved()["provider"]["model"], "deepseek-v4.1-flash")

    def test_provider_without_key_prompts_hidden_and_escape_warns(self):
        with mock.patch.object(tui, "key_present", return_value=False):
            view = tui.apply_key(self.settings(), "enter")
            for char in "openai":
                view = tui.apply_key(view, char)
            view = tui.apply_key(view, "enter")
            self.assertEqual(view["prompt"], "API key for OpenAI (hidden): ")
            self.assertTrue(view["secret"])
            self.assertEqual(view["buffer"], "")
            self.assertEqual(view["editing"], ("key", "value"))
            body = "\n".join(view["body"])
            self.assertIn("⚠ No API key for OpenAI", body)
            self.assertIn("⚠ not set (OPENAI_API_KEY; value never shown)", body)
            drawn = plain_text(tui.render(view, 100, 24, colour=False))
            self.assertIn("API key for OpenAI (hidden): ", drawn)
            view = tui.apply_key(view, "escape")
            self.assertIsNone(view["prompt"])
            self.assertEqual(
                view["message"],
                "⚠ no API key for OpenAI yet — press Enter on API key when ready")

    def test_settings_lines_warn_when_missing_and_hide_when_present(self):
        with mock.patch.object(tui, "key_present", return_value=False):
            missing = "\n".join(tui.settings_lines(0))
            self.assertIn("⚠ No API key for CommandCode", missing)
            self.assertIn("⚠ not set (COMMANDCODE_API_KEY; value never shown)", missing)
            self.assertIn("model key ⚠ missing", tui.status_line())
        with mock.patch.object(tui, "key_present", return_value=True):
            present = "\n".join(tui.settings_lines(0))
            self.assertNotIn("⚠ No API key", present)
            self.assertNotIn("⚠ not set", present)
            self.assertIn("set (COMMANDCODE_API_KEY; value never shown)", present)
            self.assertIn("model key set", tui.status_line())

    def test_interface_picker_saves_anthropic(self):
        view = tui.apply_key(self.settings(), "down")
        view = tui.apply_key(view, "enter")
        self.assertEqual(view["choices"]["kind"], "interface")
        self.assertEqual([item["label"] for item in view["choices"]["items"]],
                         ["openai", "anthropic"])
        view = tui.apply_key(tui.apply_key(view, "down"), "enter")
        self.assertEqual(self.saved()["provider"]["interface"], "anthropic")
        self.assertIsNone(view.get("choices"))
        self.assertEqual(view["message"], "interface saved: anthropic")

    def test_model_enter_without_key_warns_and_opens_nothing(self):
        view = tui.apply_key(tui.apply_key(self.settings(), "down"), "down")
        with mock.patch.object(tui, "key_present", return_value=False):
            view = tui.apply_key(view, "enter")
        self.assertIsNone(view.get("prompt"))
        self.assertIsNone(view.get("choices"))
        self.assertIn("set the API key first", view["message"])
        self.assertIn("model list needs it", view["message"])

    def test_model_picker_lists_fetched_models_and_saves_selection(self):
        self.config.write_text(json.dumps({"provider": {
            "name": "CommandCode",
            "model": "deepseek/deepseek-v4.1-flash"}}), encoding="utf-8")
        view = tui.apply_key(tui.apply_key(self.settings(), "down"), "down")
        models = ["alpha", "deepseek/deepseek-v4.1-flash", "zeta"]
        with mock.patch.object(tui, "fetch_models", return_value=models) as fetch:
            view = tui.apply_key(view, "enter")
        fetch.assert_called_once()
        self.assertEqual(view["choices"]["kind"], "model")
        items = view["choices"]["items"]
        self.assertIn("deepseek/deepseek-v4.1-flash  (current)",
                      [item["label"] for item in items])
        self.assertEqual(items[-1]["label"], "✎ type a custom model id…")
        self.assertEqual(view["choices"]["index"], 1)
        for char in "zeta":
            view = tui.apply_key(view, char)
        view = tui.apply_key(view, "enter")
        self.assertEqual(self.saved()["provider"]["model"], "zeta")
        self.assertEqual(view["message"], "model saved: zeta")
        self.assertIsNone(view.get("choices"))

    def test_model_picker_custom_item_opens_prefilled_prompt(self):
        view = tui.apply_key(tui.apply_key(self.settings(), "down"), "down")
        with mock.patch.object(tui, "fetch_models", return_value=["alpha"]):
            view = tui.apply_key(view, "enter")
        view = tui.apply_key(view, "end")
        view = tui.apply_key(view, "enter")
        self.assertIsNone(view.get("choices"))
        self.assertEqual(view["prompt"], "model id: ")
        self.assertEqual(view["buffer"], "deepseek/deepseek-v4.1-flash")
        self.assertEqual(self.saved(), {})
        view = self.type_into(view, "custom-model")
        self.assertEqual(self.saved()["provider"]["model"], "custom-model")
        self.assertIn("custom-model", view["message"])

    def test_model_fetch_failure_falls_back_to_prefilled_prompt(self):
        view = tui.apply_key(tui.apply_key(self.settings(), "down"), "down")
        with mock.patch.object(tui, "fetch_models", side_effect=TimeoutError("timed out")):
            view = tui.apply_key(view, "enter")
        self.assertIsNone(view.get("choices"))
        self.assertIn("model list failed", view["prompt"])
        self.assertIn("timed out", view["prompt"])
        self.assertEqual(view["buffer"], "deepseek/deepseek-v4.1-flash")
        self.assertIn("timed out", view["message"])
        view = self.type_into(view, "typed-model")
        self.assertEqual(self.saved()["provider"]["model"], "typed-model")

    def test_picker_navigation_filter_enter_escape_and_q_does_not_quit(self):
        view = tui.apply_key(self.settings(), "enter")
        choices = view["choices"]
        self.assertEqual(choices["index"], 0)
        for key in ("down", "j"):
            view = tui.apply_key(view, key)
        self.assertEqual(view["choices"]["index"], 2)
        for key in ("k", "up"):
            view = tui.apply_key(view, key)
        self.assertEqual(view["choices"]["index"], 0)
        view = tui.apply_key(view, "end")
        self.assertEqual(view["choices"]["index"], len(choices["items"]) - 1)
        view = tui.apply_key(view, "pageup")
        self.assertEqual(view["choices"]["index"], 0)
        view = tui.apply_key(view, "pagedown")
        self.assertEqual(view["choices"]["index"], len(choices["items"]) - 1)
        view = tui.apply_key(view, "home")
        self.assertEqual(view["choices"]["index"], 0)
        # A filter resets the highlight to the first match, case-insensitively.
        view = tui.apply_key(view, "Z")
        self.assertEqual(view["choices"]["filter"], "Z")
        self.assertEqual(view["choices"]["index"], 0)
        view = tui.apply_key(view, "e")
        self.assertEqual(view["choices"]["filter"], "Ze")
        view = tui.apply_key(view, "backspace")
        self.assertEqual(view["choices"]["filter"], "Z")
        self.assertEqual(tui.filtered_choices(view["choices"])[0]["label"],
                         "OpenCode Zen")
        # q is a filter character while the picker is open, never quit.
        view = tui.apply_key(view, "q")
        self.assertFalse(view.get("quit"))
        self.assertEqual(view["choices"]["filter"], "Zq")
        view = tui.apply_key(view, "escape")
        self.assertIsNone(view.get("choices"))
        self.assertFalse(view.get("quit"))
        self.assertEqual(view["message"], "cancelled")

    def test_picker_enter_selects_and_render_has_marker_and_hint(self):
        view = tui.apply_key(self.settings(), "enter")
        for char in "deep":
            view = tui.apply_key(view, char)
        drawn = plain_text(tui.render(view, 100, 24, colour=False))
        self.assertIn("Select provider", drawn)
        self.assertIn("filter: deep", drawn)
        self.assertIn("▸ DeepSeek", drawn)
        self.assertIn("↑↓ choose · type to filter · Enter select · Esc cancel", drawn)
        self.assertEqual(len(drawn.split("\r\n")), 24)
        for line in drawn.split("\r\n"):
            self.assertEqual(len(line), 100)
        view = tui.apply_key(view, "enter")
        self.assertEqual(self.saved()["provider"]["name"], "DeepSeek")
        self.assertEqual(self.saved()["provider"]["base_url"],
                         "https://api.deepseek.com/v1")

    def test_provider_api_key_prompt_sets_key_provider_on_enter(self):
        with mock.patch.object(tui, "key_present", return_value=False):
            view = tui.apply_key(self.settings(), "enter")
            for char in "groq":
                view = tui.apply_key(view, char)
            view = tui.apply_key(view, "enter")
            self.assertEqual(view["prompt"], "API key for Groq (hidden): ")
        for char in "gsk-test-key":
            view = tui.apply_key(view, char)
        view = tui.apply_key(view, "enter")
        self.assertEqual((self.home / "key").read_text(encoding="utf-8").strip(),
                         "gsk-test-key")
        saved = self.saved()["provider"]
        self.assertEqual(saved["name"], "Groq")
        self.assertEqual(saved["key_provider"], "Groq")
        self.assertNotIn("gsk-test-key", self.config.read_text(encoding="utf-8"))


class Entities(unittest.TestCase):
    def test_provider_presets_cover_the_expected_providers(self):
        self.assertEqual(list(tui.PROVIDER_PRESETS), [
            "CommandCode", "OpenCode Zen", "OpenCode Go", "OpenAI", "Anthropic",
            "DeepSeek", "Groq", "OpenRouter", "Custom OpenAI-compatible",
            "Custom Anthropic-compatible"])
        zen = tui.PROVIDER_PRESETS["OpenCode Zen"]
        go = tui.PROVIDER_PRESETS["OpenCode Go"]
        self.assertEqual(zen["base_url"], "https://opencode.ai/zen/v1")
        self.assertEqual(go["base_url"], "https://opencode.ai/zen/go/v1")
        self.assertEqual(zen["model"], "")
        self.assertEqual(go["model"], "deepseek-v4.1-flash")
        anthropic = tui.PROVIDER_PRESETS["Anthropic"]
        self.assertEqual(anthropic["interface"], "anthropic")
        self.assertEqual(anthropic["model"], "claude-sonnet-4-5")


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.payload


class Models(unittest.TestCase):
    def test_models_url_builds_the_list_endpoint(self):
        self.assertEqual(tui.models_url("openai", "https://api.openai.com/v1/"),
                         "https://api.openai.com/v1/models")
        self.assertEqual(
            tui.models_url("openai", "https://api.example/v1/chat/completions"),
            "https://api.example/v1/models")
        self.assertEqual(
            tui.models_url("anthropic", "https://api.anthropic.com/v1/messages"),
            "https://api.anthropic.com/v1/models")
        self.assertEqual(tui.models_url("openai", "https://opencode.ai/zen/v1"),
                         "https://opencode.ai/zen/v1/models")
        self.assertEqual(tui.models_url("openai", "https://opencode.ai/zen/go/v1"),
                         "https://opencode.ai/zen/go/v1/models")

    def test_parse_model_ids_dedupes_and_sorts(self):
        payload = {"data": [{"id": "zeta"}, {"id": "alpha"}, {"id": "alpha"},
                            {"id": ""}, {"other": "x"}]}
        self.assertEqual(tui.parse_model_ids(json.dumps(payload)),
                         ["alpha", "zeta"])
        with self.assertRaises(ValueError):
            tui.parse_model_ids("{}")
        with self.assertRaises(ValueError):
            tui.parse_model_ids("not json")

    def test_fetch_models_openai_sends_bearer_and_parses_ids(self):
        payload = json.dumps({"data": [{"id": "m2"}, {"id": "m1"},
                                       {"id": "m1"}]}).encode()
        provider = {"interface": "openai", "base_url": "https://api.openai.com/v1"}
        with mock.patch("urllib.request.urlopen",
                        return_value=FakeResponse(payload)) as urlopen:
            models = tui.fetch_models(provider, "sk-secret")
        self.assertEqual(models, ["m1", "m2"])
        request = urlopen.call_args.args[0]
        headers = {k.lower(): v for k, v in request.header_items()}
        self.assertEqual(request.full_url, "https://api.openai.com/v1/models")
        self.assertEqual(headers["authorization"], "Bearer sk-secret")
        self.assertNotIn("x-api-key", headers)
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 10)

    def test_fetch_models_anthropic_sends_its_headers(self):
        payload = json.dumps({"data": [{"id": "claude-a"}]}).encode()
        provider = {"interface": "anthropic",
                    "base_url": "https://api.anthropic.com/v1/messages"}
        with mock.patch("urllib.request.urlopen",
                        return_value=FakeResponse(payload)) as urlopen:
            models = tui.fetch_models(provider, "sk-ant")
        self.assertEqual(models, ["claude-a"])
        request = urlopen.call_args.args[0]
        headers = {k.lower(): v for k, v in request.header_items()}
        self.assertEqual(request.full_url, "https://api.anthropic.com/v1/models")
        self.assertEqual(headers["x-api-key"], "sk-ant")
        self.assertEqual(headers["anthropic-version"], "2023-06-01")
        self.assertNotIn("authorization", headers)

    def test_model_fetch_through_urlopen_caches_the_list(self):
        payload = json.dumps({"data": [{"id": "alpha"}]}).encode()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = home / "config.json"
            config.write_text(json.dumps({"provider": {
                "name": "OpenAI", "interface": "openai",
                "base_url": "https://api.openai.com/v1", "model": "alpha",
                "key_env": "SUTEST_TUI_MODEL_KEY", "key_file": "",
                "key_provider": "OpenAI"}}), encoding="utf-8")
            old = (tui.HOME, tui.CONFIG, tui.CREDENTIALS)
            tui.HOME, tui.CONFIG, tui.CREDENTIALS = home, config, home / "key"
            tui._CACHE.clear()
            env = mock.patch.dict(os.environ, {"SUTEST_TUI_MODEL_KEY": "sk-env"})
            env.start()
            try:
                view = {"panel": tui.SETTINGS_PANEL, "offset": 0, "selected": 0,
                        "field": 2, "message": "", "prompt": None, "buffer": "",
                        "body": [], "state": {}}
                with mock.patch("urllib.request.urlopen",
                                return_value=FakeResponse(payload)) as urlopen:
                    view = tui.apply_key(tui.load(view), "enter")
                    self.assertEqual(view["choices"]["kind"], "model")
                    self.assertIn("models:openai:https://api.openai.com/v1",
                                  tui._CACHE)
                    view = tui.apply_key(view, "escape")
                    with mock.patch.object(tui, "fetch_models") as fetch:
                        view = tui.apply_key(view, "enter")
                    fetch.assert_not_called()
                    self.assertEqual(view["choices"]["kind"], "model")
                    self.assertEqual(urlopen.call_count, 1)
                # r clears the cache.
                view = tui.apply_key(view, "escape")
                with mock.patch.object(tui, "read_json", return_value={}):
                    view = tui.apply_key(view, "r")
                self.assertNotIn("models:openai:https://api.openai.com/v1",
                                 tui._CACHE)
            finally:
                env.stop()
                tui._CACHE.clear()
                tui.HOME, tui.CONFIG, tui.CREDENTIALS = old


class KeyOwnership(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.config = self.home / "config.json"
        self.credentials = self.home / "key"
        self.config.write_text(json.dumps({"provider": {
            "name": "CommandCode", "interface": "openai",
            "base_url": "https://api.commandcode.ai/provider/v1",
            "model": "deepseek/deepseek-v4.1-flash",
            "key_env": "SUTEST_TUI_OWN_KEY", "key_file": "",
            "key_provider": "CommandCode"}}), encoding="utf-8")
        self.credentials.write_text("sk-old\n", encoding="utf-8")
        os.chmod(self.credentials, 0o600)
        old = (tui.HOME, tui.CONFIG, tui.CREDENTIALS)
        tui.HOME, tui.CONFIG, tui.CREDENTIALS = self.home, self.config, self.credentials
        self.addCleanup(lambda: (setattr(tui, "HOME", old[0]),
                                 setattr(tui, "CONFIG", old[1]),
                                 setattr(tui, "CREDENTIALS", old[2])))
        tui._CACHE.clear()
        self.addCleanup(tui._CACHE.clear)
        env = mock.patch.dict(os.environ, {"SUTEST_TUI_OWN_KEY": "",
                                           "OPENCODE_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)

    def saved(self) -> dict:
        return json.loads(self.config.read_text(encoding="utf-8"))

    def test_switching_provider_ignores_stale_credentials_until_new_key_saved(self):
        self.assertTrue(tui.key_present())
        self.assertEqual(tui.configured_key_value(), "sk-old")
        tui.save_provider_preset(tui.PROVIDER_PRESETS["OpenCode Go"])
        saved = self.saved()["provider"]
        self.assertEqual(saved["name"], "OpenCode Go")
        self.assertEqual(saved["key_provider"], "CommandCode")
        self.assertFalse(tui.key_present())
        self.assertEqual(tui.configured_key_value(), "")
        tui.save_setting("key", "value", "sk-new")
        saved = self.saved()["provider"]
        self.assertEqual(saved["key_provider"], "OpenCode Go")
        self.assertTrue(tui.key_present())
        self.assertEqual(tui.configured_key_value(), "sk-new")
        self.assertEqual(self.credentials.read_text(encoding="utf-8").strip(),
                         "sk-new")
        self.assertNotIn("sk-new", self.config.read_text(encoding="utf-8"))

    def test_provider_bound_saved_key_wins_over_environment(self):
        with mock.patch.dict(os.environ, {"SUTEST_TUI_OWN_KEY": "sk-env"}):
            self.assertTrue(tui.key_present())
            self.assertEqual(tui.configured_key_value(), "sk-old")
        self.assertEqual(self.credentials.read_text(encoding="utf-8").strip(),
                         "sk-old")

    def test_environment_key_used_when_provider_bound_file_missing(self):
        self.credentials.unlink()
        with mock.patch.dict(os.environ, {"SUTEST_TUI_OWN_KEY": "sk-env"}):
            self.assertTrue(tui.key_present())
            self.assertEqual(tui.configured_key_value(), "sk-env")

    def test_environment_key_wins_when_key_provider_absent(self):
        config = self.saved()
        config["provider"].pop("key_provider", None)
        self.config.write_text(json.dumps(config), encoding="utf-8")
        with mock.patch.dict(os.environ, {"SUTEST_TUI_OWN_KEY": "sk-env"}):
            self.assertTrue(tui.key_present())
            self.assertEqual(tui.configured_key_value(), "sk-env")

    def test_shared_key_of_another_provider_is_ignored(self):
        config = self.saved()
        config["provider"]["key_provider"] = "Anthropic"
        self.config.write_text(json.dumps(config), encoding="utf-8")
        self.assertEqual(tui.configured_key_value(), "")
        with mock.patch.dict(os.environ, {"SUTEST_TUI_OWN_KEY": "sk-env"}):
            self.assertEqual(tui.configured_key_value(), "sk-env")


if __name__ == "__main__":
    unittest.main()
