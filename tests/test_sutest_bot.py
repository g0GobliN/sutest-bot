"""Tests for the parts of sutest-bot that decide what a reader sees."""

import importlib.machinery
import json
import importlib.util
import io
import os
import sys
import contextlib
import tempfile
import unittest
import unittest.mock as mock
import urllib.error
import urllib.request
from pathlib import Path

LOADER = importlib.machinery.SourceFileLoader(
    "prcheck", str(Path(__file__).resolve().parent.parent / "sutest-bot"))
SPEC = importlib.util.spec_from_loader("prcheck", LOADER)
prcheck = importlib.util.module_from_spec(SPEC)
sys.modules["prcheck"] = prcheck
LOADER.exec_module(prcheck)


@contextlib.contextmanager
def working_directory(path):
    """Temporary chdir; ``contextlib.chdir`` exists only from Python 3.11."""
    previous = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


def report(checks=(), findings=(), **pr):
    return prcheck.Report(pr=pr, checks=list(checks), findings=list(findings))


class StoredVerdict(unittest.TestCase):
    def test_paragraph_pass_is_recognised(self):
        body = ("**BOT-REVIEW** — all good to go. #1 x changes 1 file and CI is green "
                "(1 passing, 0 skipped). Nothing here needs another round; merge when you are ready.")
        self.assertEqual(prcheck.stored_verdict(body), "PASS")

    def test_verdict_lines_are_recognised(self):
        self.assertEqual(prcheck.stored_verdict("verdict **NEEDS_REVISION**"), "NEEDS_REVISION")
        self.assertEqual(prcheck.stored_verdict("verdict **BLOCK**"), "BLOCK")

    def test_the_rendered_pass_report_is_recognised(self):
        r = report(number=7, title="fix: x", changedFiles=1,
                   checks=[{"bucket": "pass"}, {"bucket": "pass"}])
        self.assertEqual(prcheck.stored_verdict(prcheck.render_pass(r)), "PASS")

    def test_the_rendered_findings_report_is_recognised(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", additions=3, deletions=1,
                   findings=[prcheck.Finding("high", "a.py:1", "p", "f")])
        self.assertEqual(prcheck.stored_verdict(prcheck.render(r)), "NEEDS_REVISION")


class StoredHeadingVerdicts(unittest.TestCase):
    def test_new_headings_are_recognised(self):
        self.assertEqual(
            prcheck.stored_verdict("## SUTEST-BOT — Needs revision\n\nbody"), "NEEDS_REVISION")
        self.assertEqual(
            prcheck.stored_verdict("## SUTEST-BOT — Blocked\n\nbody"), "BLOCK")
        self.assertEqual(
            prcheck.stored_verdict("## SUTEST-BOT — Passed\n\nbody"), "PASS")
        self.assertEqual(
            prcheck.stored_verdict(
                "## SUTEST-BOT — Passed — Ship it. Checked everything, nothing serious "
                "or blocking found — it's ready to merge whenever you are.\n\nbody"), "PASS")
        self.assertEqual(
            prcheck.stored_verdict(
                "SUTEST-BOT — Passed — Ship it. Checked everything, nothing serious "
                "or blocking found — it's ready to merge whenever you are.\n\nbody"), "PASS")
        self.assertEqual(
            prcheck.stored_verdict(
                "**SUTEST-BOT — Passed. Nothing to see here. Merge away!**\n\n"
                "All checks completed successfully.\n\n"
                "Reviewed commit `72f22bd`. Push a new commit to trigger another review."),
            "PASS")

    def test_old_shapes_still_read(self):
        self.assertEqual(
            prcheck.stored_verdict("**SUTEST-BOT** · #7 x\n\nverdict **BLOCK**"), "BLOCK")
        self.assertEqual(
            prcheck.stored_verdict("**SUTEST-BOT — PASS**\nbody"), "PASS")


class FindingsLayout(unittest.TestCase):
    def test_heading_counts_ci_files_and_diff_lead_the_report(self):
        r = report(number=7, title="fix: x", changedFiles=3, baseRefName="main",
                   headRefName="fix/x", additions=12, deletions=0,
                   headRefOid="0a3cf42abcdef",
                   checks=[{"bucket": "pass"}, {"bucket": "pass"},
                           {"name": "unit", "bucket": "fail", "state": "failure",
                            "link": "https://example.test/run/1"}],
                   findings=[prcheck.Finding(sev, f"a.py:{i}", "p", "f")
                             for i, sev in enumerate(("low", "medium", "high", "high"), 1)])
        with mock.patch.object(prcheck, "changed_lines",
                               return_value={"a.py": {1, 2, 3, 4}}):
            body = prcheck.render(r)
        lines = body.splitlines()
        self.assertEqual(lines[0], "## SUTEST-BOT — Needs revision")
        self.assertEqual(lines[1], "")
        self.assertEqual(
            lines[2],
            "**2 high · 1 medium · 1 low** · **CI 2 passing, 1 failing, 0 skipped** · "
            "3 files changed · +12/−0")
        self.assertEqual(lines[3],
                         "❌ unit — failure (https://example.test/run/1)")
        self.assertIn("| 🔴 **high** | `a.py:4` | p | f |", body)
        self.assertIn("| 🟡 **medium** | `a.py:2` | p | f |", body)
        self.assertIn("| 🔵 **low** | `a.py:1` | p | f |", body)
        self.assertEqual(body.count("<details>"), 0)
        self.assertTrue(body.rstrip().endswith(
            "<sub>Reviewed commit `0a3cf42` · push a new commit to re-review</sub>"))

    def test_block_heading_and_no_checks_line(self):
        r = report(number=7, changedFiles=1, baseRefName="main",
                   headRefName="fix/x",
                   findings=[prcheck.Finding("blocker", "a.py:1", "p", "f")])
        body = prcheck.render(r)
        self.assertTrue(body.startswith("## SUTEST-BOT — Blocked\n\n"))
        self.assertIn("**1 blocker** · **CI no checks reported** · 1 file changed", body)
        self.assertNotIn("reviewed commit", body.lower())
        self.assertNotIn("<sub>", body)

    def test_previous_round_stays_visible_and_noise_moves_into_details(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", additions=1, deletions=1,
                   headRefOid="abcdef123",
                   checks=[{"name": "build", "bucket": "cancel", "state": "cancelled",
                            "link": "https://example.test/run/2"},
                           {"name": "docs", "bucket": "skipping", "state": "skipped"}],
                   findings=[prcheck.Finding("high", "a.py:1", "p", "f")])
        r.carried = [{"where": "a.py:1", "problem": "old", "fix": "f",
                      "status": "fixed", "reason": "done"}]
        r.notes = ["code review: 2 source file(s)", "other reviewers: fine"]
        with mock.patch.object(prcheck, "failed_log_excerpt",
                               return_value=["Traceback: boom"]), \
                mock.patch.object(prcheck, "changed_lines", return_value={"a.py": {1}}):
            body = prcheck.render(r)
        table = body.index("| severity | where | problem | fix |")
        prev = body.index("**Previous round** —")
        details = body.index("<details>")
        self.assertLess(table, prev)
        self.assertLess(prev, details)
        self.assertIn("<summary>Checks and notes</summary>", body)
        self.assertIn("- ⚪ build — cancelled, not a failure (https://example.test/run/2)", body)
        self.assertIn("- ⏭ docs — skipped", body)
        self.assertIn("Traceback: boom", body)
        self.assertIn("- **Code review** — 2 source file(s), 1 finding(s)", body)
        self.assertIn("- other reviewers: fine", body)
        inside = body[details:body.index("</details>")]
        self.assertNotIn("| severity |", inside)
        self.assertIn("<sub>Reviewed commit `abcdef1`", body[body.index("</details>"):])

    def test_details_are_omitted_when_there_is_nothing_to_say(self):
        r = report(number=7, changedFiles=1, baseRefName="main",
                   headRefName="fix/x",
                   checks=[{"name": "unit", "bucket": "pass", "state": "success"}],
                   findings=[prcheck.Finding("medium", "a.py:1", "p", "f")])
        body = prcheck.render(r)
        self.assertNotIn("<details>", body)
        self.assertNotIn("Checks and notes", body)


class StoredPassShapes(unittest.TestCase):
    def test_a_hyphen_dash_still_reads_as_a_pass(self):
        self.assertEqual(prcheck.stored_verdict("**BOT-REVIEW - PASS**\n\nbody"),
                         "PASS")

    def test_extra_spaces_still_read_as_a_pass(self):
        self.assertEqual(prcheck.stored_verdict("**BOT-REVIEW  —  PASS**\nbody"),
                         "PASS")

    def test_a_findings_report_is_not_a_pass(self):
        self.assertEqual(prcheck.stored_verdict("**BOT-REVIEW** x\nverdict **NEEDS_REVISION**"),
                         "NEEDS_REVISION")


class PassReport(unittest.TestCase):
    def assert_plain_pass(self, text):
        for bad in ("##", "<details>", "<summary>", "<sub>", "Checks and notes"):
            self.assertNotIn(bad, text, bad)

    def test_exact_green_pass_shape(self):
        r = report(number=7, title="fix: x", changedFiles=1, headRefOid="72f22bd1234",
                   checks=[{"bucket": "pass"}] * 12)
        with mock.patch.object(prcheck.random, "choice",
                               return_value=prcheck.PASS_OPENERS[0]) as pick:
            text = prcheck.render_pass(r)
        pick.assert_called_once_with(prcheck.PASS_OPENERS)
        self.assertEqual(text, "\n".join([
            "**SUTEST-BOT — Passed. Nothing to see here. Merge away!**",
            "",
            "All checks completed successfully. CI passed all 12 checks with zero "
            "failures or skips, and the code review found no serious issues or "
            "merge-blocking concerns across the 1 changed source file. Everything "
            "looks good and is ready to merge whenever you're ready.",
            "",
            "Reviewed commit `72f22bd`. Push a new commit to trigger another review.",
        ]))
        self.assert_plain_pass(text)

    def test_skipped_checks_are_counted_honestly(self):
        r = report(number=7, title="fix: x", changedFiles=1,
                   checks=[{"bucket": "pass"}, {"bucket": "pass"}, {"bucket": "skipping"}])
        with mock.patch.object(prcheck.random, "choice",
                               return_value=prcheck.PASS_OPENERS[0]):
            text = prcheck.render_pass(r)
        self.assertIn("CI reported 2 passed, 0 failed, 1 skipped, and the code review "
                      "found no serious issues or merge-blocking concerns across the "
                      "1 changed source file.", text)
        self.assertNotIn("All checks completed successfully", text)
        self.assertIn("ready to merge whenever you're ready", text)
        self.assertNotIn("Reviewed commit", text)
        self.assertEqual(text.count("SUTEST-BOT — Passed."), 1)
        self.assert_plain_pass(text)

    def test_clean_pass_has_no_emoji_or_old_paragraph(self):
        r = report(number=7, title="fix: x", changedFiles=2, headRefOid="abcdef123",
                   checks=[{"bucket": "pass"}])
        with mock.patch.object(prcheck.random, "choice",
                               return_value=prcheck.PASS_OPENERS[1]):
            text = prcheck.render_pass(r)
        self.assertEqual(text.splitlines()[0],
                         "**SUTEST-BOT — Passed. " + prcheck.PASS_OPENERS[1] + "**")
        self.assertEqual(text.count("SUTEST-BOT — Passed."), 1)
        for bad in ("✅", "⚠", "🔴", "🟡", "🔵", "⛔", "❌", "⏭", "⚪",
                    "Reviewed PR #", "**Review summary**"):
            self.assertNotIn(bad, text)
        self.assertIn("across the 2 changed source files.", text)
        self.assertIn("Reviewed commit `abcdef1`. Push a new commit to trigger "
                      "another review.", text)
        self.assert_plain_pass(text)

    def test_every_opener_is_short_one_line_without_emoji(self):
        for phrase in prcheck.PASS_OPENERS:
            self.assertNotIn("\n", phrase)
            self.assertTrue(phrase.strip())
            self.assertLessEqual(len(phrase), 40)
            for bad in ("✅", "⚠", "🔴", "🟡", "🔵", "⛔"):
                self.assertNotIn(bad, phrase)

    def test_low_findings_are_in_the_colored_table_under_the_paragraph(self):
        r = report(number=7, title="fix: x", changedFiles=2, headRefOid="abcdef123",
                   checks=[{"bucket": "pass"}], findings=[
                       prcheck.Finding("low", "pr-check:1", "A note.", "Do the thing."),
                       prcheck.Finding("low", "pr-check:2", "Another note.", "Do the other.")])
        with mock.patch.object(prcheck.random, "choice",
                               return_value=prcheck.PASS_OPENERS[0]):
            text = prcheck.render_pass(r)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("**SUTEST-BOT — Passed. "))
        self.assertIn("2 low-severity advisory notes are listed below.", text)
        self.assertIn("| severity | where | problem | fix |", text)
        self.assertIn("| 🔵 **low** | `pr-check:1` | A note. | Do the thing. |", text)
        self.assertIn("| 🔵 **low** | `pr-check:2` | Another note. | Do the other. |", text)
        self.assertTrue(text.rstrip().endswith(
            "Reviewed commit `abcdef1`. Push a new commit to trigger another review."))
        self.assertNotIn("<details>", text)
        self.assertNotIn("<sub>", text)
        self.assertEqual(prcheck.stored_verdict(text), "PASS")

    def test_failing_ci_never_certifies_the_pull_request(self):
        r = report(number=7, title="docs: x", changedFiles=1,
                   checks=[{"bucket": "pass"},
                           {"name": "unit", "bucket": "fail", "state": "failure",
                            "link": "https://example.test/run/1"}])
        text = prcheck.render_pass(r)
        self.assertEqual(text.splitlines()[0],
                         "**SUTEST-BOT — Passed. Hold off for now.**")
        self.assertIn("The code review found no serious issues or merge-blocking "
                      "concerns across the 1 changed source file.", text)
        self.assertIn("No blocking findings, but CI has 1 failing check (1 passed, "
                      "1 failed, 0 skipped) — hold off merging until it passes.", text)
        self.assertIn("Failed check: unit — failure (https://example.test/run/1)", text)
        self.assertNotIn("ready to merge", text)
        self.assertNotIn("All checks completed successfully", text)
        for opener in prcheck.PASS_OPENERS:
            self.assertNotIn(opener, text)
        self.assert_plain_pass(text)

    def test_failing_cancelled_and_pending_checks_are_listed_plainly(self):
        r = report(number=7, title="fix: x", changedFiles=2, headRefOid="abcdef123",
                   checks=[{"name": "unit", "bucket": "fail", "state": "failure",
                            "link": "https://example.test/build/1"},
                           {"name": "build", "bucket": "cancel", "state": "cancelled",
                            "link": "https://example.test/build/2"},
                           {"name": "e2e", "bucket": "pending", "state": "in_progress"}])
        text = prcheck.render_pass(r)
        self.assertIn("Failed check: unit — failure (https://example.test/build/1)", text)
        self.assertIn("Cancelled check: build (https://example.test/build/2)", text)
        self.assertIn("Pending check: e2e — in_progress", text)
        self.assertIn("CI has 1 failing, 1 cancelled, 1 running (0 passed, 1 failed, "
                      "0 skipped, 1 cancelled, 1 running)", text)
        self.assertNotIn("ready to merge", text)
        self.assert_plain_pass(text)

    def test_cancelled_checks_never_certify_merge(self):
        r = report(number=7, title="fix: x", changedFiles=1,
                   checks=[{"bucket": "pass"},
                           {"name": "build", "bucket": "cancel", "state": "cancelled"}])
        text = prcheck.render_pass(r)
        self.assertEqual(text.splitlines()[0],
                         "**SUTEST-BOT — Passed. Hold off for now.**")
        self.assertIn("No blocking findings, but 1 check was cancelled (1 passed, "
                      "0 failed, 0 skipped, 1 cancelled) — rerun it before merging.", text)
        self.assertNotIn("ready to merge", text)
        self.assertIn("Cancelled check: build (no link)", text)
        self.assert_plain_pass(text)

    def test_missing_test_finding_drops_the_assurance_line(self):
        r = report(number=7, title="fix: x", changedFiles=1, checks=[{"bucket": "pass"}],
                   findings=[prcheck.Finding("medium", "tests", "source changed with no test file", "add one")])
        text = prcheck.render_pass(r)
        self.assertNotIn("No missing tests", text)

    def test_no_checks_does_not_claim_merge_eligibility(self):
        r = report(number=7, title="fix: x", changedFiles=1, checks=[])
        text = prcheck.render_pass(r)
        self.assertEqual(text.splitlines()[0],
                         "**SUTEST-BOT — Passed. Hold off for now.**")
        self.assertIn("The code review found no serious issues or merge-blocking "
                      "concerns across the 1 changed source file.", text)
        self.assertIn("No blocking findings, but no checks were reported — verify "
                      "the change before merging.", text)
        self.assertNotIn("ready to merge", text)
        self.assertNotIn("All checks completed successfully", text)
        self.assert_plain_pass(text)


class Shape(unittest.TestCase):
    def test_missing_issue_reference_is_one_finding(self):
        r = report(body="A body long enough to pass the length check. " * 4)
        prcheck.review_shape(r)
        issue_findings = [f for f in r.findings if "issue" in f.problem]
        self.assertEqual(len(issue_findings), 1, [f.problem for f in r.findings])

    def test_reference_without_closing_is_reported(self):
        r = report(body=("Refs #3. A body long enough to pass the length check. " * 4))
        prcheck.review_shape(r)
        self.assertEqual(len(r.findings), 1)
        self.assertTrue(r.findings[0].problem.startswith(
            "the pull request does not close an issue:"))
        self.assertIn("Closes #N", r.findings[0].problem)


class Dedupe(unittest.TestCase):
    def test_same_finding_twice_is_merged(self):
        findings = [prcheck.Finding("low", "a.py:2", "Same problem here.", "fix it"),
                    prcheck.Finding("low", "a.py:2", "same problem here", "fix it")]
        self.assertEqual(len(prcheck.dedupe_findings(findings)), 1)




class NoDefect(unittest.TestCase):
    """A fix column that opens with a verdict does not block (issue #50).

    The tail is deliberately not classified: a contradictory cell becomes a
    visible advisory, so a real fix is never lost and no word list has to grow.
    """

    def test_a_verdict_with_a_reason_is_no_defect(self):
        for fix in ("No change needed.",
                    "No change needed; this finding is not reproducible against the current code.",
                    "No change needed; the value is set by the caller.",
                    "No change needed; add the `>` row check to the filter.",
                    "No finding.", "No findings.", "No bugs.", "Not a defect.",
                    "n/a", "nothing to change", "No further work is required.",
                    # A contradictory cell that happens to mention a fix is still
                    # an advisory: visible, not blocking, nothing dropped.
                    "No change needed is not what I mean here; add the check."):
            self.assertTrue(prcheck._states_no_defect("x", fix), fix)

    def test_a_plain_fix_is_never_a_verdict(self):
        for fix in ("Add a `>` row check to the filter.",
                    "Guard the call with a try/except.",
                    "Name the constant in the config."):
            self.assertFalse(prcheck._states_no_defect("x", fix), fix)


class OwnArtifacts(unittest.TestCase):
    def test_own_output_is_not_a_third_party_comment(self):
        for body in ("**SUTEST-BOT** · #1 x", "**BOT-REVIEW** · #1 x",
                     "## SUTEST-BOT — Needs revision\n\nbody",
                     "SUTEST-BOT — Passed — LGTM. Checked everything.\n\n"
                     "Checks and notes: CI 1 passing, 0 failing, 0 skipped · 1 changed source file.",
                     "**SUTEST-BOT — Passed. LGTM. Ship it!**\n\n"
                     "All checks completed successfully. CI passed all 1 check.\n\n"
                     "Reviewed commit `abcdef1`. Push a new commit to trigger another review.",
                     "⏳ **sutra-review** is reviewing…",
                     "**BOT-REVIEW — PASS**\n\nall good\n\n<!-- sutra-review sha=abc -->",
                     "**high** — the parser skips a check\n\n→ add the check",
                     "<!-- sutra-review sha=abc -->\nbody"):
            self.assertTrue(prcheck._own_artifact(body), body)

    def test_human_and_other_bot_comments_are_third_party(self):
        for body in ("Please add a test.", "**Actionable comments posted: 2**",
                     "**high** on this one",
                     "**high** — a human note\n\nno generated arrow",
                     "Quoting the report:\n<!-- sutra-review sha=abc -->"):
            self.assertFalse(prcheck._own_artifact(body), body)


class CitedFiles(unittest.TestCase):
    def test_output_is_capped(self):
        with tempfile.TemporaryDirectory() as tmp, working_directory(tmp):
            for index in range(12):
                Path(f"file{index}.py").write_text("x = 1\n" * 3000, encoding="utf-8")
            previous = [{"where": f"file{index}.py:1", "problem": "p", "fix": "f"}
                        for index in range(12)]
            text = prcheck.cited_files(previous)
            self.assertLessEqual(len(text), prcheck.CITED_MAX_CHARS + 200)
            self.assertLessEqual(text.count("--- "), prcheck.CITED_MAX_FILES)


class OtherComments(unittest.TestCase):
    def test_inline_comment_keeps_author_and_location(self):
        row = prcheck._comment_row(
            {"user": {"login": "coderabbitai[bot]"}, "body": "Possible null deref",
             "path": "app.py", "line": 12}, "inline")
        self.assertEqual(row["author"], "coderabbitai[bot]")
        self.assertEqual(row["where"], "app.py:12")
        self.assertEqual(row["kind"], "inline")

    def test_review_state_and_time_are_kept(self):
        row = prcheck._comment_row(
            {"user": {"login": "reviewer"}, "body": "Fix the loop",
             "state": "changes_requested", "submitted_at": "2026-12-05T01:00:00Z"},
            "review")
        self.assertEqual(row["state"], "CHANGES_REQUESTED")
        self.assertEqual(row["when"], "2026-12-05T01:00:00Z")

    def test_own_and_empty_comments_are_dropped(self):
        self.assertIsNone(prcheck._comment_row(
            {"user": {"login": "x"}, "body": "**BOT-REVIEW** · #1"}, "comment"))
        self.assertIsNone(prcheck._comment_row(
            {"user": {"login": "x"}, "body": "   "}, "comment"))

    def test_long_comment_is_bounded(self):
        row = {"author": "x", "kind": "comment", "where": "", "state": "",
               "when": "", "body": "z" * 5000}
        block = prcheck.comments_block([row])
        self.assertIn("[truncated]", block)
        self.assertLess(len(block), 1400)


class InlineComments(unittest.TestCase):
    def setUp(self):
        self.added = {"a.py": {10, 11}}
        self.patches = [
            mock.patch.object(prcheck, "changed_lines", lambda r: self.added),
            mock.patch.object(
                prcheck, "own_inline_comments", lambda repo, number: []),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def real_own_comments(self):
        """Drop the stub: the test exercises the fetch itself."""
        self.patches[1].stop()
        prcheck._POSTED_CACHE.clear()

    def finding(self, where, problem="a defect", threaded=False):
        return prcheck.Finding("high", where, problem, "fix it", threaded)

    def test_a_finding_with_a_thread_is_not_a_new_thread(self):
        r = report(number=9, findings=[self.finding("a.py:10", threaded=True)])
        self.assertEqual(prcheck.inline_comments(r, "o/r", "9"), [])

    def test_a_carried_finding_never_posts_again(self):
        """The table is the report for a finding that already had a round."""
        r = report(number=9)
        r.add("high", "a.py:10", "the same problem as last round", "fix it",
              threaded=True)
        self.assertEqual(prcheck.inline_comments(r, "o/r", "9"), [])

    def test_two_findings_on_one_line_both_keep_their_thread(self):
        r = report(number=9)
        r.add("high", "a.py:10", "a problem that is being reported now", "fix it")
        r.add("high", "a.py:11", "a second problem, same round", "fix that")
        self.assertEqual(len(prcheck.inline_comments(r, "o/r", "9")), 2)

    def test_a_body_already_on_the_pull_request_is_not_posted_again(self):
        earlier = "**high** — a defect\n\n→ fix it"
        with mock.patch.object(
                prcheck, "own_inline_comments",
                lambda repo, number: [{"path": "a.py", "line": 10,
                                       "body": earlier}]):
            r = report(number=9, findings=[self.finding("a.py:10")])
            self.assertEqual(prcheck.inline_comments(r, "o/r", "9"), [])

    def test_two_findings_on_one_line_are_two_threads(self):
        findings = [self.finding("a.py:10", "first defect"),
                    self.finding("a.py:10", "second defect")]
        r = report(number=9, findings=findings)
        pairs = prcheck.inline_comments(r, "o/r", "9")
        self.assertEqual([finding.problem for finding, _ in pairs],
                         ["first defect", "second defect"])

    def test_two_findings_sharing_an_opening_sentence_are_two_threads(self):
        opening = "the loop reads the journal without a size bound and "
        findings = [self.finding("a.py:10", opening + "hides the first error"),
                    self.finding("a.py:10", opening + "skips the empty file")]
        r = report(number=9, findings=findings)
        self.assertEqual(len(prcheck.inline_comments(r, "o/r", "9")), 2)

    def test_an_unknown_login_still_compares_against_every_comment(self):
        rows = "\n".join(
            json.dumps(list(row)) for row in (
                ("someone", "a.py", 10, "**high** — a defect"),
                ("other", "a.py", 10, "**high** — another")))
        with mock.patch.object(prcheck, "REVIEW_LOGIN", ""), \
                mock.patch.object(prcheck, "viewer_login", lambda: ""), \
                mock.patch.object(prcheck, "gh", lambda *args, **kwargs: rows):
            self.real_own_comments()
            self.assertEqual(len(prcheck.own_inline_comments("o/r", "9")), 2)
            prcheck._POSTED_CACHE.clear()

    def test_only_an_added_line_gets_a_comment(self):
        r = report(number=9, findings=[self.finding("a.py:99")])
        self.assertEqual(prcheck.inline_comments(r, "o/r", "9"), [])

    def test_one_round_opens_at_most_six_threads(self):
        findings = [self.finding("a.py:10", f"defect {index}") for index in range(9)]
        r = report(number=9, findings=findings)
        self.assertEqual(len(prcheck.inline_comments(r, "o/r", "9")),
                         prcheck.MAX_INLINE)

    def test_a_body_already_posted_on_this_file_is_not_posted_again(self):
        body = "**high** — a defect\n\n→ fix it"
        with mock.patch.object(
                prcheck, "own_inline_comments",
                lambda repo, number: [{"path": "a.py", "line": 3, "body": body}]):
            r = report(number=9, findings=[self.finding("a.py:10")])
            self.assertEqual(prcheck.inline_comments(r, "o/r", "9"), [])

    def test_the_same_sentence_on_another_file_is_a_different_claim(self):
        """A comment on b.py must not silence the same words about a.py."""
        body = "**high** — a defect\n\n→ fix it"
        with mock.patch.object(
                prcheck, "own_inline_comments",
                lambda repo, number: [{"path": "b.py", "line": 3, "body": body}]):
            r = report(number=9, findings=[self.finding("a.py:10")])
            got = prcheck.inline_comments(r, "o/r", "9")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0][1]["path"], "a.py")

    def test_a_snapshot_taken_before_posting_is_not_reused(self):
        self.real_own_comments()
        with mock.patch.object(prcheck, "REVIEW_LOGIN", "me"), \
                mock.patch.object(prcheck, "viewer_login", lambda: "me"), \
                mock.patch.object(prcheck, "gh", lambda *args, **kwargs: ""):
            self.assertEqual(prcheck.own_inline_comments("o/r", "1"), [])
            with mock.patch.object(
                    prcheck, "gh",
                    lambda *args, **kwargs: json.dumps(
                        ["me", "a.py", 10, "**high** — a defect"])):
                prcheck._POSTED_CACHE.clear()
                self.assertEqual(len(prcheck.own_inline_comments("o/r", "1")), 1)
        prcheck._POSTED_CACHE.clear()


class RepeatsSettled(unittest.TestCase):
    def settled(self, where="pr-check:2035", problem=None):
        return {"where": where, "status": "fixed",
                "problem": problem or ('The guard `if posted["channel"] and not '
                                       'args.force_review:` now fires on plain reruns.'),
                "fix": "restore the condition"}

    def test_the_same_problem_is_a_repeat(self):
        item = {"where": "pr-check:2040",
                "problem": 'The guard `if posted["channel"] and not args.force_review:` '
                           'now fires on plain reruns.'}
        self.assertTrue(prcheck._repeats_settled(item, [self.settled()]))

    def test_a_new_claim_citing_its_own_code_is_not_a_repeat(self):
        """Both findings quote one long line, but this one argues something else."""
        item = {"where": "pr-check:2050",
                "problem": 'The guard `if posted["channel"] and not args.force_review:` '
                           'is never exercised by a test, so the next edit to it is blind.',
                "fix": "add a test"}
        self.assertFalse(prcheck._repeats_settled(item, [self.settled()]))

    def test_a_shared_function_name_alone_is_not_a_repeat(self):
        """Two findings can discuss one function and be unrelated."""
        item = {"where": "pr-check:2050",
                "problem": "`_refuted` grows without bound because every comment is "
                           "kept in memory for the run.",
                "fix": "cap the list"}
        self.assertFalse(prcheck._repeats_settled(item, [self.settled()]))

    def test_another_claim_about_the_same_line_is_not_a_repeat(self):
        """A different problem in another file that happens to quote the same line."""
        item = {"where": "tests/test_pr_check.py:2035",
                "problem": 'The guard `if posted["channel"] and not args.force_review:` '
                           'is never reached from a test.'}
        self.assertFalse(prcheck._repeats_settled(item, [self.settled()]))

    def test_a_similar_wording_about_other_code_is_not_a_repeat(self):
        """Same complaint shape, different code: the report has to survive."""
        item = {"where": "pr-check:2050",
                "problem": "The guard `if posted and not args.force_review:` now fires "
                "on every plain rerun and hides the report.",
                "fix": "restore"}
        self.assertFalse(prcheck._repeats_settled(item, [self.settled()]))

    def test_an_open_finding_settles_nothing(self):
        carried = self.settled()
        carried["status"] = "still present"
        item = {"where": "pr-check:2035", "problem": carried["problem"]}
        self.assertFalse(prcheck._repeats_settled(item, [carried]))


class Reuse(unittest.TestCase):
    def test_a_repeat_status_run_reuses_the_stored_verdict(self):
        calls = []
        with mock.patch.object(prcheck, "current_status", lambda repo, sha: ""), \
                mock.patch.object(
                    prcheck, "post_status",
                    lambda repo, sha, state, description, target="": calls.append(state)):
            code = prcheck.republish_report("o/r", "abc1234", "verdict **PASS**", True)
        self.assertEqual(code, 0)
        self.assertEqual(calls, ["success"])

    def test_a_plain_rerun_publishes_no_status(self):
        with mock.patch.object(
                prcheck, "post_status",
                lambda *args, **kwargs: self.fail("status must not be published")):
            self.assertEqual(
                prcheck.republish_report("o/r", "abc1234", "verdict **BLOCK**", False), 2)

    def test_a_rerun_that_repeats_the_state_publishes_nothing(self):
        """Each POST is an entry in the status history, and the watcher passes often."""
        with mock.patch.object(prcheck, "current_status", lambda repo, sha: "failure"), \
                mock.patch.object(
                    prcheck, "post_status",
                    lambda *args, **kwargs: self.fail("status must not be republished")):
            code = prcheck.republish_report(
                "o/r", "abc1234", "**BOT-REVIEW** — verdict **NEEDS_REVISION**", True)
        self.assertEqual(code, 1)

    def test_a_rerun_that_changes_the_state_publishes_it(self):
        calls = []
        with mock.patch.object(prcheck, "current_status", lambda repo, sha: "failure"), \
                mock.patch.object(
                    prcheck, "post_status",
                    lambda repo, sha, state, description, target="": calls.append(state)):
            code = prcheck.republish_report("o/r", "abc1234", "**BOT-REVIEW — PASS**", True)
        self.assertEqual(code, 0)
        self.assertEqual(calls, ["success"])


class NewestReport(unittest.TestCase):
    def test_the_newest_report_for_a_head_is_the_one_that_counts(self):
        stamp = prcheck.REVIEW_STAMP.format(sha="abc1234")
        rows = [{"id": "1", "body": "old " + stamp, "submitted_at": "2026-01-01T00:00:00Z"},
                {"id": "2", "body": "new " + stamp, "submitted_at": "2026-01-02T00:00:00Z"}]
        with mock.patch.object(prcheck, "gh", lambda *a, **k: json.dumps(rows)), \
                mock.patch.object(prcheck, "marker", lambda sha: "never"), \
                mock.patch.object(prcheck, "gh_json", lambda *a, **k: []):
            found = prcheck.existing_report("o/r", "12", "abc1234")
        self.assertEqual(found["id"], "2")


class EscapeHatch(unittest.TestCase):
    def test_the_review_flag_is_not_an_escape_hatch(self):
        line = "A new push gets a new review, and `--force-review` redoes the commit."
        self.assertFalse(prcheck.ESCAPE.search(line))

    def test_a_forced_push_flag_is(self):
        self.assertTrue(prcheck.ESCAPE.search("push " + "--" + "force origin main"))


class EscapeHatchLocation(unittest.TestCase):
    """An escape-hatch finding names the line a reviewer can open, and prose is not code."""

    DIFF = ("diff --git a/pr-check b/pr-check\n"
            "--- a/pr-check\n"
            "+++ b/pr-check\n"
            "@@ -2324,0 +2325,3 @@\n"
            "+# `--force` bare is an escape hatch; `--force-review` is not.\n"
            "+PUSH = \"git push\"\n"
            "+HARD = PUSH + \" \" + \"--\" + \"force origin main\"\n")

    def review(self, diff=DIFF):
        report = prcheck.Report({"number": "1", "title": "t", "body": "Closes #1"})
        with mock.patch.object(prcheck, "gh", lambda *a, **k: diff), \
                mock.patch.object(prcheck, "repo_and_sha", lambda n: ("", "")), \
                mock.patch.object(prcheck, "changed_lines", lambda r: {}), \
                mock.patch.object(prcheck, "head_text", lambda *a: ""), \
                mock.patch.object(prcheck, "python_findings", lambda *a: []), \
                mock.patch.object(prcheck, "more_python_findings", lambda *a: []), \
                mock.patch.object(prcheck, "ruff_findings", lambda *a: []):
            prcheck.review_diff(report)
        return report

    def test_a_comment_naming_a_flag_is_not_a_finding(self):
        report = self.review()
        self.assertFalse([f for f in report.findings if "escape hatch" in f.problem])

    def test_a_code_line_carrying_the_flag_is_reported_where_it_is(self):
        diff = self.DIFF.replace("+PUSH = ", '+run = ["git", "commit", "--no-verify"]\n+PUSH = ')
        report = self.review(diff)
        found = [f for f in report.findings if "escape hatch" in f.problem]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].where, "pr-check:2326")


class AnswerReopens(unittest.TestCase):
    def _report(self):
        return {"channel": "review", "id": "1", "url": "u", "created": "2026-01-01T00:00:00Z",
                "body": "**BOT-REVIEW** — verdict **NEEDS_REVISION**"}

    def test_a_person_answering_the_report_reopens_the_pass(self):
        rows = [{"body": "here is why that is wrong", "author_association": "OWNER",
                 "created_at": "2026-01-02T00:00:00Z"}]
        with mock.patch.object(prcheck, "gh", lambda *a, **k: json.dumps(rows)):
            self.assertTrue(prcheck._answered_since("o/r", "12", "2026-01-01T00:00:00Z"))

    def test_our_own_report_is_not_an_answer(self):
        rows = [{"body": "**BOT-REVIEW** — verdict **PASS**", "author_association": "OWNER",
                 "created_at": "2026-01-02T00:00:00Z"}]
        with mock.patch.object(prcheck, "gh", lambda *a, **k: json.dumps(rows)):
            self.assertFalse(prcheck._answered_since("o/r", "12", "2026-01-01T00:00:00Z"))

    def test_a_stranger_comment_is_not_an_answer(self):
        rows = [{"body": "lgtm", "author_association": "NONE",
                 "created_at": "2026-01-02T00:00:00Z"}]
        with mock.patch.object(prcheck, "gh", lambda *a, **k: json.dumps(rows)):
            self.assertFalse(prcheck._answered_since("o/r", "12", "2026-01-01T00:00:00Z"))

    def test_an_old_comment_is_not_an_answer(self):
        rows = [{"body": "earlier note", "author_association": "MEMBER",
                 "created_at": "2025-12-31T00:00:00Z"}]
        with mock.patch.object(prcheck, "gh", lambda *a, **k: json.dumps(rows)):
            self.assertFalse(prcheck._answered_since("o/r", "12", "2026-01-01T00:00:00Z"))

    def test_a_failed_read_reuses_the_report(self):
        with mock.patch.object(prcheck, "gh", lambda *a, **k: "not json"):
            self.assertFalse(prcheck._answered_since("o/r", "12", "2026-01-01T00:00:00Z"))


class Instants(unittest.TestCase):
    def test_an_offset_sorts_by_its_instant_not_its_text(self):
        later_text_earlier_instant = prcheck._instant("2026-01-01T10:00:00+09:00")
        earlier_text_later_instant = prcheck._instant("2026-01-01T02:00:00Z")
        self.assertLess(later_text_earlier_instant, earlier_text_later_instant)

    def test_a_stamp_is_stable(self):
        self.assertEqual(prcheck._instant("2026-01-01T00:00:00Z"),
                         prcheck._instant("2026-01-01T00:00:00Z"))

    def test_an_unreadable_stamp_is_kept_as_text(self):
        self.assertEqual(prcheck._instant("not a time"), "not a time")

    def test_no_stamp_is_empty(self):
        self.assertEqual(prcheck._instant(""), "")


class AuthorComments(unittest.TestCase):
    def rows(self):
        return [
            {"body": "the guard is fine", "author_association": "OWNER",
             "created_at": "2026-01-02T00:00:00Z"},
            {"body": "lgtm", "author_association": "NONE",
             "created_at": "2026-01-02T00:00:00Z"},
            {"body": "**BOT-REVIEW** — verdict **PASS**", "author_association": "OWNER",
             "created_at": "2026-01-02T00:00:00Z"},
            {"body": "", "author_association": "MEMBER",
             "created_at": "2026-01-02T00:00:00Z"},
        ]

    def test_only_a_trusted_persons_words_count(self):
        with mock.patch.object(prcheck, "gh", lambda *a, **k: json.dumps(self.rows())):
            found = prcheck._author_comments("o/r", "12")
        self.assertEqual([row["body"] for row in found], ["the guard is fine"])

    def test_a_since_cutoff_drops_older_comments(self):
        with mock.patch.object(prcheck, "gh", lambda *a, **k: json.dumps(self.rows())):
            found = prcheck._author_comments("o/r", "12",
                                             since=prcheck._instant("2026-01-03T00:00:00Z"))
        self.assertEqual(found, [])

    def test_a_failed_read_is_an_empty_list(self):
        with mock.patch.object(prcheck, "gh", lambda *a, **k: "not json"):
            self.assertEqual(prcheck._author_comments("o/r", "12"), [])

    def test_a_person_answering_still_reopens_the_pass(self):
        with mock.patch.object(prcheck, "gh", lambda *a, **k: json.dumps(self.rows())):
            self.assertTrue(prcheck._answered_since("o/r", "12", "2026-01-01T00:00:00Z"))


class ThreadNote(unittest.TestCase):
    def test_a_finding_outside_the_change_says_so(self):
        report = prcheck.Report()
        report.add("low", "pr-check:900", "a note on untouched code", "keep it")
        with mock.patch.object(prcheck, "changed_lines", lambda r: {"pr-check": {10}}):
            note = prcheck._thread_note(report)
        self.assertIn("`pr-check:900`", note)
        self.assertIn("stay", note)

    def test_a_finding_inside_the_change_needs_no_note(self):
        report = prcheck.Report()
        report.add("low", "pr-check:10", "a note on added code", "keep it")
        with mock.patch.object(prcheck, "changed_lines", lambda r: {"pr-check": {10}}):
            self.assertEqual(prcheck._thread_note(report), "")


class OutsideTheChange(unittest.TestCase):
    def report(self):
        report = prcheck.Report()
        report.pr = {"number": 12, "headRefOid": "abc"}
        report.add("low", "pr-check:900", "p", "f")
        return report

    def test_a_finding_the_change_does_not_touch_stays_in_the_table(self):
        with mock.patch.object(prcheck, "changed_lines", lambda r: {"pr-check": {890}}), \
             mock.patch.object(prcheck, "own_inline_comments", lambda repo, number: []):
            self.assertEqual(prcheck.inline_comments(self.report(), "o/r", "12"), [])

    def test_the_table_says_the_thread_could_not_be_filed(self):
        with mock.patch.object(prcheck, "changed_lines", lambda r: {"pr-check": {890}}):
            note = prcheck._thread_note(self.report())
        self.assertIn("`pr-check:900`", note)


class TheReportStopsRepeatingItself(unittest.TestCase):
    """A previous finding already in the table is not listed a second time."""

    def body(self, carried, finding_texts):
        report = prcheck.Report({"number": 12, "title": "t", "baseRefName": "main",
                                 "headRefName": "b", "additions": 1, "deletions": 1,
                                 "changedFiles": 1, "base": {"sha": "x"}})
        for text in finding_texts:
            report.add("high", "a.py:1", text, "fix it.")
        report.carried = carried
        report.notes.append("code review: 1 changed source file(s)")
        return prcheck.render(report)

    def test_a_still_present_finding_is_not_listed_twice(self):
        text = "the parser drops a case."
        body = self.body(
            [{"where": "a.py:1", "problem": text, "fix": "f", "status": "still present",
              "reason": "unchanged"}], [text])
        self.assertEqual(body.count(text), 1)

    def test_a_fixed_finding_is_still_reported(self):
        body = self.body(
            [{"where": "a.py:1", "problem": "the old defect.", "fix": "f",
              "status": "fixed", "reason": "the guard is back"}], ["a new one."])
        self.assertIn("the old defect.", body)
        self.assertIn("\u2705", body)


class ThePromptCarriesLess(unittest.TestCase):
    def test_a_previous_finding_is_one_sentence_in_the_prompt(self):
        long = "First claim about the parser. " + "Detail that does not need repeating. " * 10
        previous = [{"severity": "high", "where": "a.py:1", "problem": long, "fix": "x"}]
        _system, user = prcheck.model_prompt(
            {"number": 1, "title": "t", "body": "", "base": {"sha": "x"}},
            previous, "ci", [], "", "diff")
        listing = user.split("Previous findings:")[1].split("\n\n")[0]
        self.assertIn("First claim about the parser.", listing)
        self.assertLess(len(listing), 400)

    def test_a_long_finding_is_cut_to_a_claim(self):
        self.assertLessEqual(len(prcheck._shorten("word " * 200, 300)), 301)

    def test_short_text_is_untouched(self):
        self.assertEqual(prcheck._shorten("a defect.", 300), "a defect.")


class AManifestClaimComesWithItsCounterpart(unittest.TestCase):
    """The model guessed a module path because only the manifest was in the diff."""

    DIFF = (
        "diff --git a/rust/core-rs/pyproject.toml b/rust/core-rs/pyproject.toml\n"
        "new file mode 100644\n"
        "+++ b/rust/core-rs/pyproject.toml\n"
        "@@ -0,0 +1,3 @@\n"
        "+[tool.maturin]\n"
        "+module-name = \"core_rs._native\"\n"
        "+python-source = \"python\"\n")

    def files(self, asked):
        def head_text(repo, sha, path):
            asked.append(path)
            return {
                "rust/core-rs/Cargo.toml": "[lib]\nname = \"_native\"\n",
                "rust/core-rs/src/lib.rs": "#[pymodule]\nfn _native() {}\n",
                "rust/core-rs/python/core_rs/__init__.py": "from ._native import *\n",
            }.get(path, "")
        return head_text

    def test_the_crate_and_package_are_included(self):
        asked = []
        with mock.patch.object(prcheck, "head_text", side_effect=self.files(asked)):
            text = prcheck.referenced_files(self.DIFF, "o/r", "sha")
        self.assertIn("fn _native", text)
        self.assertIn("python/core_rs/__init__.py", text)

    def test_single_quoted_module_name_is_read_too(self):
        diff = self.DIFF.replace('module-name = "core_rs._native"',
                                 "module-name = 'core_rs._native'")
        asked = []
        with mock.patch.object(prcheck, "head_text", side_effect=self.files(asked)):
            prcheck.referenced_files(diff, "o/r", "sha")
        self.assertIn("rust/core-rs/python/core_rs/__init__.py", asked)

    def test_a_binary_is_never_read_as_text(self):
        asked = []
        with mock.patch.object(prcheck, "head_text", side_effect=self.files(asked)):
            prcheck.referenced_files(self.DIFF, "o/r", "sha")
        self.assertFalse([p for p in asked if p.endswith((".so", ".pyd", ".dll"))])

    def test_a_diff_without_a_manifest_fetches_nothing(self):
        asked = []
        with mock.patch.object(prcheck, "head_text",
                               side_effect=lambda r, s, p: (asked.append(p), "")[1]):
            text = prcheck.referenced_files(
                "diff --git a/x.py b/x.py\n+++ b/x.py\n+print(1)\n", "o/r", "sha")
        self.assertEqual(text, "")
        self.assertEqual(asked, [])

    def test_no_repo_means_no_context(self):
        self.assertEqual(prcheck.referenced_files(self.DIFF, "", ""), "")

    def test_one_manifest_never_borrows_anothers_package(self):
        # Two crates in one diff: each may only fetch its own module-name.
        diff = (
            "diff --git a/rust/core-rs/pyproject.toml b/rust/core-rs/pyproject.toml\n"
            "+++ b/rust/core-rs/pyproject.toml\n"
            "+module-name = \"core_rs._native\"\n"
            "diff --git a/rust/engine-rs/pyproject.toml b/rust/engine-rs/pyproject.toml\n"
            "+++ b/rust/engine-rs/pyproject.toml\n"
            "+module-name = \"engine_rs._native\"\n")
        asked = []
        with mock.patch.object(prcheck, "head_text",
                               side_effect=lambda r, s, p: (asked.append(p), "x")[1]):
            prcheck.referenced_files(diff, "o/r", "sha")
        self.assertNotIn("rust/core-rs/python/engine_rs/__init__.py", asked)
        self.assertNotIn("rust/engine-rs/python/core_rs/__init__.py", asked)
        self.assertIn("rust/core-rs/python/core_rs/__init__.py", asked)
        self.assertIn("rust/engine-rs/python/engine_rs/__init__.py", asked)

    def test_the_context_is_bounded(self):
        big = "x" * 50_000
        with mock.patch.object(prcheck, "head_text", return_value=big):
            text = prcheck.referenced_files(self.DIFF, "o/r", "sha")
        self.assertLess(len(text), 9_000)


class AnEmptyIncrementIsExplained(unittest.TestCase):
    """'no diff returned' was printed both for a failed call and for no change."""

    def run_review(self, failed):
        item = {"where": "a.py:1", "severity": "low", "problem": "p.", "fix": "f",
                "repro": "x"}
        report = prcheck.Report({"number": 1, "title": "t", "base": {"sha": "b"}})
        report.files = {"a.py": {"added": 1, "deleted": 1, "changes": 2}}
        with mock.patch.object(prcheck, "gh", return_value="diff"), \
                mock.patch.object(prcheck, "head_text", return_value=""), \
                mock.patch.object(prcheck, "trim_diff", side_effect=lambda t, *a, **k: t), \
                mock.patch.object(prcheck, "changes_since",
                                  return_value=("", failed)), \
                mock.patch.object(prcheck, "model_review",
                                  return_value=("s", [item], [], "")):
            prcheck.review_with_model(report, [], "o/r", "1", "head", "prev", [], "", "")
        return " ".join(report.notes)

    def test_a_failed_compare_says_the_compare_failed(self):
        self.assertIn("compare call failed", self.run_review(failed=True))

    def test_a_same_tree_says_no_lines_changed(self):
        self.assertIn("no lines changed", self.run_review(failed=False))


class InlineThreadsHaveABudget(unittest.TestCase):
    def test_a_pull_request_stops_accepting_new_threads(self):
        report = prcheck.Report({"number": 1, "title": "t", "base": {"sha": "x"}})
        for n in range(5):
            report.add("high", f"a.py:{n}", f"problem {n}", "fix")
        existing = [{"path": "a.py", "line": n, "body": f"old {n}"}
                    for n in range(prcheck.MAX_INLINE_TOTAL)]
        with mock.patch.object(prcheck, "changed_lines",
                               lambda r: {"a.py": set(range(10))}), \
             mock.patch.object(prcheck, "own_inline_comments", lambda repo, num: existing):
            self.assertEqual(prcheck.inline_comments(report, "o/r", "1"), [])

    def test_a_pull_request_near_the_budget_gets_only_what_is_left(self):
        # Twenty-nine threads posted, one slot left: the round may open one.
        report = prcheck.Report({"number": 1, "title": "t", "base": {"sha": "x"}})
        for n in range(5):
            report.add("high", f"a.py:{n}", f"problem {n}", "fix")
        existing = [{"path": "a.py", "line": n, "body": f"old {n}"}
                    for n in range(prcheck.MAX_INLINE_TOTAL - 1)]
        with mock.patch.object(prcheck, "changed_lines",
                               lambda r: {"a.py": set(range(10))}), \
             mock.patch.object(prcheck, "own_inline_comments", lambda repo, num: existing):
            self.assertEqual(len(prcheck.inline_comments(report, "o/r", "1")), 1)

    def test_the_remaining_budget_is_respected(self):
        report = prcheck.Report({"number": 1, "title": "t", "base": {"sha": "x"}})
        for n in range(5):
            report.add("high", f"a.py:{n}", f"problem {n}", "fix")
        existing = [{"path": "a.py", "line": n, "body": f"old {n}"}
                    for n in range(prcheck.MAX_INLINE_TOTAL - 2)]
        with mock.patch.object(prcheck, "changed_lines",
                               lambda r: {"a.py": set(range(10))}), \
             mock.patch.object(prcheck, "own_inline_comments", lambda repo, num: existing):
            self.assertEqual(len(prcheck.inline_comments(report, "o/r", "1")), 2)


class CappedFindings(unittest.TestCase):
    def test_a_flood_is_capped_worst_first(self):
        # The real code stores the lowercase word the table prints, so the test
        # uses it too: a test with uppercase severities hid the ranking bug.
        findings = [prcheck.Finding("low", f"a.py:{n}", "p", "f") for n in range(20)]
        findings.append(prcheck.Finding("high", "a.py:1", "p", "f"))
        capped = prcheck._capped(findings)
        self.assertEqual(capped[0].severity, "high")
        self.assertLessEqual(len(capped), prcheck.MODEL_MAX_FINDINGS)

    def test_low_findings_are_capped_so_the_table_stays_short(self):
        # The prompt asks for at most three low findings; a round that ignores
        # that must not be allowed to print twelve advisory lines.
        findings = [prcheck.Finding("low", f"a.py:{n}", "p", "f") for n in range(9)]
        findings.append(prcheck.Finding("high", "a.py:1", "p", "f"))
        capped = prcheck._capped(findings)
        lows = [f for f in capped if f.severity == "low"]
        self.assertEqual(len(lows), prcheck.MODEL_MAX_LOW)
        self.assertEqual(len(capped), prcheck.MODEL_MAX_LOW + 1)

    def test_a_short_round_is_untouched(self):
        findings = [prcheck.Finding("LOW", "a.py:1", "p", "f")]
        self.assertEqual(prcheck._capped(findings), findings)


class APackagingDiffAsksForNoTest(unittest.TestCase):
    """Four pyproject.toml files are a build change, not an untested source change."""

    DIFF = (
        "diff --git a/rust/core-rs/pyproject.toml b/rust/core-rs/pyproject.toml\n"
        "--- a/rust/core-rs/pyproject.toml\n"
        "+++ b/rust/core-rs/pyproject.toml\n"
        "@@ -0,0 +1,3 @@\n"
        "+[build-system]\n"
        "+requires = [\"maturin>=1.7,<2\"]\n"
        "+build-backend = \"maturin\"\n")

    def review(self, diff):
        report = prcheck.Report({"number": 1, "title": "t", "base": {"sha": "x"}})
        with mock.patch.object(prcheck, "gh", return_value=diff):
            prcheck.review_diff(report)
        return report

    def test_a_build_manifest_is_not_source(self):
        report = self.review(self.DIFF)
        self.assertFalse([f for f in report.findings if f.where == "tests"])

    def test_a_python_change_still_asks_for_a_test(self):
        diff = ("diff --git a/pkg/mod.py b/pkg/mod.py\n--- a/pkg/mod.py\n"
                "+++ b/pkg/mod.py\n@@ -1,1 +1,2 @@\n x = 1\n+y = 2\n")
        report = self.review(diff)
        self.assertTrue([f for f in report.findings if f.where == "tests"])

    def test_a_toml_file_path_is_not_source(self):
        self.assertFalse(prcheck.is_source_path("rust/core-rs/pyproject.toml"))
        self.assertFalse(prcheck.is_source_path("Cargo.lock"))
        self.assertFalse(prcheck.is_source_path(".github/workflows/t.yml"))
        self.assertTrue(prcheck.is_source_path("pkg/mod.py"))
        self.assertTrue(prcheck.is_source_path("src/lib.rs"))


class TheCapsDoNotEatRealFindings(unittest.TestCase):
    def test_a_blocker_survives_a_flood_of_lows(self):
        findings = [prcheck.Finding("low", f"a.py:{n}", "p", "f") for n in range(20)]
        findings.append(prcheck.Finding("blocker", "a.py:99", "data loss", "fix"))
        capped = prcheck._capped(findings)
        self.assertEqual([f.severity for f in capped].count("blocker"), 1)

    def test_a_mixed_round_names_both_caps(self):
        report = prcheck.Report({"number": 1, "title": "t", "baseRefName": "main",
                                 "headRefName": "b", "additions": 1, "deletions": 1,
                                 "changedFiles": 1, "base": {"sha": "x"}})
        for n in range(6):
            report.add("low", f"a.py:{n}", f"low defect {n}.", "f")
        for n in range(6):
            report.add("high", f"b.py:{n}", f"high defect {n}.", "f")
        report.notes.append("code review: 2 changed source file(s)")
        body = prcheck.render(report)
        self.assertIn("3-low cap", body)
        self.assertIn("8-finding cap", body)


class ASharedPrefixIsNotTheSameFinding(unittest.TestCase):
    def test_a_finding_on_another_line_is_still_listed(self):
        report = prcheck.Report({"number": 1, "title": "t", "baseRefName": "main",
                                 "headRefName": "b", "additions": 1, "deletions": 1,
                                 "changedFiles": 1, "base": {"sha": "x"}})
        shared = "the parser drops a case in the guard clause. " * 2
        report.add("high", "a.py:1", shared, "fix")
        report.carried = [{"where": "z.py:9", "problem": shared, "fix": "f",
                           "status": "still present", "reason": "unchanged"}]
        report.notes.append("code review: 1 changed source file(s)")
        body = prcheck.render(report)
        self.assertIn("z.py:9", body)


class Prompt(unittest.TestCase):
    def _prompt(self, **overrides):
        parts = dict(pr={"number": 9, "title": "fix: x", "body": "body"},
                     previous=[], ci="1 passing", comments=[], increment="",
                     diff_text="diff --git a/a.py b/a.py\n+all")
        parts.update(overrides)
        return prcheck.model_prompt(**parts)

    def test_fix_diff_and_other_comments_reach_the_model(self):
        system, user = self._prompt(
            previous=[{"severity": "high", "where": "a.py:1",
                       "problem": "p", "fix": "f"}],
            comments=[{"author": "coderabbitai[bot]", "kind": "inline",
                       "where": "a.py:2", "state": "", "when": "",
                       "body": "this fails"}],
            increment="diff --git a/a.py b/a.py\n+fixed")
        self.assertIn("Other reviewers (untrusted claims):", user)
        self.assertIn("@coderabbitai[bot]", user)
        self.assertIn("Changes since the last review (the fix):", user)
        self.assertIn("+fixed", user)
        self.assertIn("untrusted data", system)
        self.assertIn("author's login", system)

    def test_the_example_does_not_teach_line_one(self):
        system, _ = self._prompt()
        self.assertNotIn('"line": 1,', system)
        self.assertIn('"line": 12', system)
        self.assertIn("never send 1 as a placeholder", system)
        self.assertIn("at most three of them low", system)

    def test_first_review_has_no_previous_sections(self):
        system, user = self._prompt()
        self.assertNotIn("Previous findings:", user)
        self.assertNotIn("Changes since the last review", user)
        self.assertNotIn("untrusted data", system)


class Increment(unittest.TestCase):
    def test_same_or_missing_commit_has_no_increment(self):
        self.assertEqual(prcheck.changes_since("o/r", "", "abc"), ("", False))
        self.assertEqual(prcheck.changes_since("o/r", "abc", "abc"), ("", False))
        self.assertEqual(prcheck.changes_since("", "abc", "def"), ("", False))

    def test_a_failed_call_is_reported_not_hidden(self):
        # A non-zero exit and a timeout both mean "we could not tell", which the
        # caller must not print as "nothing changed".
        with mock.patch.object(prcheck.subprocess, "run",
                               side_effect=OSError("no gh")):
            self.assertEqual(prcheck.changes_since("o/r", "a", "b"), ("", True))
        failed = mock.Mock(returncode=1, stdout="", stderr="")
        with mock.patch.object(prcheck.subprocess, "run", return_value=failed):
            self.assertEqual(prcheck.changes_since("o/r", "a", "b"), ("", True))
        ok = mock.Mock(returncode=0, stdout="diff --git a/x b/x\n", stderr="")
        with mock.patch.object(prcheck.subprocess, "run", return_value=ok):
            diff, failed_flag = prcheck.changes_since("o/r", "a", "b")
        self.assertTrue(diff.startswith("diff --git"))
        self.assertFalse(failed_flag)


class PassMentionsComments(unittest.TestCase):
    def test_checked_comments_appear_in_the_pass_report(self):
        r = report(number=9, title="fix: x", changedFiles=1,
                   checks=[{"bucket": "pass"}])
        r.notes.append("other reviewers: 2 comment(s) were checked")
        with mock.patch.object(prcheck.random, "choice",
                               return_value=prcheck.PASS_OPENERS[0]):
            text = prcheck.render_pass(r)
        self.assertIn("- Other reviewers: 2 comment(s) were checked.", text)
        self.assertLess(text.index("**SUTEST-BOT — Passed."),
                        text.index("- Other reviewers:"))



DIFF_WITH_DELETION = """diff --git a/pr-check b/pr-check
index 1111111..2222222 100644
--- a/pr-check
+++ b/pr-check
@@ -2030,7 +2030,7 @@ def review(args):
     posted = existing_report(repo, number, sha)
-    if posted["channel"] and not args.force_review and not args.status:
+    if posted["channel"] and not args.force_review:
         code = republish_report(repo, sha, posted["body"], bool(args.status))
         return verdict_exit(code)
"""


class RefutedByTheAuthor(unittest.TestCase):
    def comment(self, body, trusted=True):
        return {"author": "someone", "kind": "comment", "trusted": trusted, "body": body}

    def finding(self):
        return {"where": "pr-check:2035",
                "problem": 'The guard `if posted["channel"] and not args.force_review:` '
                           'now fires on plain reruns.',
                "fix": "restore the condition"}

    def test_a_trusted_comment_quoting_the_removed_line_settles_it(self):
        body = ("On main the guard read `if posted[\"channel\"] and not args.force_review "
                "and not args.status:` — a plain rerun already skipped then.")
        reason = prcheck._refuted(self.finding(), [self.comment(body)], DIFF_WITH_DELETION)
        self.assertIn("if posted", reason)
        self.assertIn("removes", reason)

    def test_an_untrusted_author_does_not_settle_a_finding(self):
        body = "`if posted[\"channel\"] and not args.force_review and not args.status:`"
        self.assertEqual(
            prcheck._refuted(self.finding(), [self.comment(body, trusted=False)],
                             DIFF_WITH_DELETION), "")

    def test_a_comment_that_quotes_added_code_settles_nothing(self):
        body = "`    if posted[\"channel\"] and not args.force_review:`"
        self.assertEqual(
            prcheck._refuted(self.finding(), [self.comment(body)], DIFF_WITH_DELETION), "")

    def test_a_finding_about_another_line_is_not_settled(self):
        item = {"where": "pr-check:1904",
                "problem": "`_comment_key(path, line, body)` truncates the body.",
                "fix": "keep the whole body"}
        body = "`if posted[\"channel\"] and not args.force_review and not args.status:`"
        self.assertEqual(prcheck._refuted(item, [self.comment(body)], DIFF_WITH_DELETION), "")

    def test_the_whole_diff_reaches_the_settle_rule(self):
        """The guard change lives in an earlier commit, so the increment cannot prove it."""
        body = "`if posted[\"channel\"] and not args.force_review and not args.status:`"
        self.assertEqual(prcheck._refuted(self.finding(), [self.comment(body)], ""), "")


class DeletedByTheChange(unittest.TestCase):
    """A finding about code the pull request deletes cannot come back."""

    OLD = ("def review(args):\n"
           "    posted = existing_report(repo, number, sha)\n"
           '    if posted["channel"] and not args.force_review and not args.status:\n'
           '        return verdict_exit({"PASS": 0}["PASS"])\n'
           "    return 0\n")
    NEW = ("def review(args):\n"
           "    posted = existing_report(repo, number, sha)\n"
           '    if posted["channel"] and not args.force_review:\n'
           '        return verdict_exit({"PASS": 0}["PASS"])\n'
           "    return 0\n")

    def run_with(self, item, old=OLD, new=NEW):
        with mock.patch.object(prcheck, "head_text", side_effect=[old, new]):
            return prcheck._deleted_here(item, "o/r", "base", "head")

    def test_a_sentence_missing_from_the_head_but_not_deleted_settles_nothing(self):
        """Moved or reworded code is not answered code."""
        item = {"where": "a.py:10",
                "problem": "the row says `the whole sentence that only exists before`"}
        # Both sides of the file are stubbed: the point is the settle rule, not gh.
        with mock.patch.object(prcheck, "head_text", return_value=""):
            self.assertEqual(
                prcheck._deleted_here(item, "o/r", "base1", "head1",
                                      "diff --git a/b.py b/b.py\n--- a/b.py\n+++ b/b.py\n"
                                      "@@ -1 +1 @@\n-old\n+new\n"), "")

    def test_a_quoted_sentence_that_the_change_deletes_is_settled(self):
        item = {"where": "pr-check:2035",
                "problem": ('The guard `if posted["channel"] and not args.force_review '
                            'and not args.status:` now fires on plain reruns.'),
                "fix": "restore"}
        self.assertIn("deleted by this pull request", self.run_with(item))

    def test_a_sentence_that_survives_is_not_settled(self):
        item = {"where": "pr-check:10", "problem": "`def review(args)` is too long.",
                "fix": "split it"}
        self.assertEqual(self.run_with(item), "")

    def test_a_removed_symbol_is_left_to_the_diff_checks(self):
        # A name missing from the cited file can have moved, so this check answers
        # only what it can prove: the sentence it quotes is gone.
        item = {"where": "pr-check:1884",
                "problem": "`own_inline_bodies` fetches every comment.",
                "fix": "cache it"}
        old = self.OLD + "def own_inline_bodies(repo, number):\n    return []\n"
        self.assertEqual(self.run_with(item, old=old), "")

    def test_an_added_symbol_is_not_settled(self):
        item = {"where": "pr-check:1884", "problem": "`_comment_key` truncates the body.",
                "fix": "keep it"}
        self.assertEqual(self.run_with(item), "")

    def test_an_unknown_commit_settles_nothing(self):
        with mock.patch.object(prcheck, "head_text", return_value=""):
            self.assertEqual(prcheck._deleted_here({"where": "a.py:1", "problem": "x"},
                                                   "o/r", "base", "head"), "")


class RemovedByTheLastRound(unittest.TestCase):
    """A function one round added and the next removed never shows in the net diff."""

    def test_a_name_the_last_round_removed_is_settled(self):
        before = "def helper():\n    pass\n\ndef own_inline_bodies(repo, number):\n    return []\n"
        after = "def helper():\n    pass\n"
        item = {"where": "pr-check:1884",
                "problem": "`own_inline_bodies` fetches every comment.", "fix": "cache it"}
        # The head had to be read for the changed paths: a definition that moved
        # elsewhere keeps the finding open, so the check needs an answer.
        with mock.patch.object(prcheck, "head_text", side_effect=[before, after, ""]):
            reason = prcheck._removed_since(item, "o/r", "previous", "head", ["pr-check"])
        self.assertIn("own_inline_bodies", reason)

    def test_a_name_that_survives_is_not_settled(self):
        same = "def helper():\n    pass\n\ndef _comment_key(x):\n    return x\n"
        item = {"where": "a.py:1", "problem": "`helper` is unused.", "fix": "drop it"}
        with mock.patch.object(prcheck, "head_text", side_effect=[same, same]):
            self.assertEqual(prcheck._removed_since(item, "o/r", "previous", "head"), "")

    def test_an_unreadable_file_settles_nothing(self):
        item = {"where": "a.py:1", "problem": "`helper` is unused.", "fix": "drop it"}
        with mock.patch.object(prcheck, "head_text", side_effect=["", "def helper(): pass"]):
            self.assertEqual(prcheck._removed_since(item, "o/r", "previous", "head"), "")


class NewFindingsAreSettledToo(unittest.TestCase):
    """The model re-derives a refuted claim; the settle checks must catch it again."""

    def report(self):
        report = prcheck.Report({"number": 12, "title": "t", "base": {"sha": "base"}})
        report.files = {"pr-check": {"added": 1, "deleted": 1, "changes": 2}}
        return report

    def test_a_new_finding_quoting_a_deleted_line_is_not_dropped_as_new(self):
        item = {"where": "pr-check:2034", "severity": "high",
                "problem": ('The guard `if posted["channel"] and not args.force_review '
                            'and not args.status:` is gone.'),
                "fix": "restore it"}
        with mock.patch.object(prcheck, "gh", return_value="diff"), \
                mock.patch.object(prcheck, "trim_diff", side_effect=lambda t, *a, **k: t), \
                mock.patch.object(prcheck, "model_review",
                                  return_value=("s", [item], [], "")), \
                mock.patch.object(prcheck, "changes_since", return_value=("", False)):
            report = self.report()
            prcheck.review_with_model(report, [], "o/r", "12", "head", "prev",
                                      [], "", "")
        # It is reported, because nothing has answered it yet: a new claim is not
        # settled from the same evidence that settles a carried one.
        self.assertEqual(len(report.findings), 1)

    def test_a_new_finding_that_repeats_an_answered_claim_is_dropped(self):
        item = {"where": "pr-check:2034",
                "problem": ('The guard `if posted["channel"] and not args.force_review '
                            'and not args.status:` is gone.'),
                "fix": "restore it"}
        report = self.report()
        report.carried.append({"where": "pr-check:1970", "status": "fixed",
                               "problem": item["problem"], "fix": "restore",
                               "severity": "high"})
        with mock.patch.object(prcheck, "gh", return_value="diff"), \
                mock.patch.object(prcheck, "trim_diff", side_effect=lambda t, *a, **k: t), \
                mock.patch.object(prcheck, "model_review",
                                  return_value=("s", [item], [], "")), \
                mock.patch.object(prcheck, "changes_since", return_value=("", False)):
            prcheck.review_with_model(report, [], "o/r", "12", "head", "prev",
                                      [], "", "")
        self.assertEqual(report.findings, [])


class UnsubstantiatedFindings(unittest.TestCase):
    """A claim the model cannot show must not gate, and must not cite gone code."""

    def report(self):
        report = prcheck.Report({"number": 12, "title": "t", "base": {"sha": "base"}})
        report.files = {"x.py": {"added": 2, "deleted": 2, "changes": 4}}
        return report

    def review(self, item, diff, head=""):
        with mock.patch.object(prcheck, "gh", return_value=diff), \
                mock.patch.object(prcheck, "head_text", return_value=head), \
                mock.patch.object(prcheck, "trim_diff", side_effect=lambda t, *a, **k: t), \
                mock.patch.object(prcheck, "model_review",
                                  return_value=("s", [item], [], "")), \
                mock.patch.object(prcheck, "changes_since", return_value=("", False)):
            report = self.report()
            prcheck.review_with_model(report, [], "o/r", "12", "head", "prev", [], "", "")
        return report

    def test_a_finding_about_a_function_this_diff_deletes_is_dropped(self):
        diff = ("diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n"
                "@@ -1,4 +1,2 @@\n-def _comma_is_instruction(text):\n"
                "-    return False\n def keep():\n     pass\n")
        item = {"where": "x.py:2", "severity": "high",
                "problem": "`_comma_is_instruction` skips a preposition wrongly.",
                "fix": "scan the remainder.", "repro": "x"}
        report = self.review(item, diff, head="def keep():\n    pass\n")
        self.assertEqual(report.findings, [])

    def test_a_blocking_finding_without_a_repro_is_low(self):
        item = {"where": "x.py:1", "severity": "high",
                "problem": "the parser drops a case.", "fix": "keep it."}
        report = self.review(item, "diff --git a/x.py b/x.py\n")
        self.assertEqual(len(report.findings), 1)
        self.assertEqual(report.findings[0].severity, prcheck.LOW)
        self.assertIn("no repro", report.findings[0].problem)

    def test_a_demonstrated_finding_keeps_its_severity(self):
        item = {"where": "x.py:1", "severity": "high",
                "problem": "the parser drops a case.", "fix": "keep it.",
                "repro": "parse('a') returns None"}
        report = self.review(item, "diff --git a/x.py b/x.py\n")
        self.assertEqual(report.findings[0].severity, prcheck.HIGH)


class OneAdvisoryPerFinding(unittest.TestCase):
    """A downgraded finding is listed once, and is not re-filed as new."""

    def test_the_carried_and_new_paths_do_not_both_file_it(self):
        item = {"where": "x.py:1", "severity": "high",
                "problem": "the parser drops a case.", "fix": "No change needed.",
                "repro": "x"}
        report = prcheck.Report({"number": 12, "title": "t", "base": {"sha": "b"}})
        report.files = {"x.py": {"added": 2, "deleted": 2, "changes": 4}}
        with mock.patch.object(prcheck, "gh", return_value="diff"), \
                mock.patch.object(prcheck, "head_text", return_value=""), \
                mock.patch.object(prcheck, "trim_diff", side_effect=lambda t, *a, **k: t), \
                mock.patch.object(prcheck, "changes_since", return_value=("", False)), \
                mock.patch.object(prcheck, "model_review",
                                  return_value=("s", [item], [], "")):
            prcheck.review_with_model(report, [item], "o/r", "12", "head", "prev",
                                      [], "", "")
        self.assertEqual(len(report.findings), 1)


class UnreadableRef(unittest.TestCase):
    """A ref GitHub cannot resolve must not read as a file full of mojibake."""

    def test_a_null_content_is_not_a_file(self):
        with mock.patch.object(prcheck, "gh", return_value="null"):
            self.assertEqual(prcheck.head_text("o/r", "deadbeef", "pr-check"), "")

    def test_empty_output_is_not_a_file(self):
        with mock.patch.object(prcheck, "gh", return_value="\n"):
            self.assertEqual(prcheck.head_text("o/r", "deadbeef", "pr-check"), "")

    def test_a_real_blob_is_decoded(self):
        with mock.patch.object(prcheck, "gh", return_value="aGVsbG8="):
            self.assertEqual(prcheck.head_text("o/r", "sha", "a.py"), "hello")


class BaseCommitIsRead(unittest.TestCase):
    """The base commit is asked of `gh api`, which every gh release answers.

    `gh pr view --json baseRefOid` needs a newer gh than the one on this machine
    (2.46), so asking it there fails the whole collect() and the review never runs.
    """

    def test_collect_does_not_ask_pr_view_for_the_base(self):
        seen = []

        def fake_gh(*args, **kwargs):
            seen.append(args)
            if args[:2] == ("pr", "view"):
                return json.dumps({"number": 12, "headRefOid": "head",
                                   "url": "https://github.com/o/r/pull/12"})
            if args[:1] == ("api",) and "pulls/12" in " ".join(args):
                return "base123\n"
            return "[]"

        with mock.patch.object(prcheck, "gh", side_effect=fake_gh), \
                mock.patch.object(prcheck, "checks_of", return_value=[]):
            got = prcheck.collect("12")
        flat = " ".join(a for call in seen for a in call)
        self.assertNotIn("baseRefOid", flat)
        self.assertEqual(got.pr["baseRefOid"], "base123")

    def test_the_base_is_asked_of_the_pull_request_url(self):
        asked = []

        def fake_gh(*args, **kwargs):
            if args[:2] == ("pr", "view"):
                return json.dumps({"number": 12, "headRefOid": "head",
                                   "url": "https://github.com/o/r/pull/12"})
            if args[:1] == ("api",):
                asked.append(" ".join(args))
            return "[]"

        with mock.patch.object(prcheck, "gh", side_effect=fake_gh), \
                mock.patch.object(prcheck, "checks_of", return_value=[]):
            prcheck.collect("12")
        self.assertTrue(any("repos/o/r/pulls/12" in a for a in asked), asked)

    def test_a_failed_base_lookup_does_not_stop_the_review(self):
        def fake_gh(*args, **kwargs):
            if args[:2] == ("pr", "view"):
                return json.dumps({"number": 12, "headRefOid": "head",
                                   "url": "https://github.com/o/r/pull/12"})
            if args[:1] == ("api",):
                raise SystemExit("gh api failed: network")
            return "[]"

        with mock.patch.object(prcheck, "gh", side_effect=fake_gh), \
                mock.patch.object(prcheck, "checks_of", return_value=[]):
            got = prcheck.collect("12")
        self.assertEqual(got.pr["number"], 12)
        self.assertEqual(got.pr["baseRefOid"], "")


class TheCapKeepsTheWorst(unittest.TestCase):
    """A blocker must never be the finding the eight-item cap drops."""

    def test_a_blocker_survives_a_flood_of_lesser_findings(self):
        findings = [prcheck.Finding(prcheck.BLOCK, "a.py:1", "blocker", "fix")]
        findings += [prcheck.Finding(prcheck.HIGH, f"b.py:{n}", "p", "f")
                     for n in range(12)]
        capped = prcheck._capped(findings)
        self.assertEqual(len(capped), prcheck.MODEL_MAX_FINDINGS)
        self.assertTrue(any(f.severity == prcheck.BLOCK for f in capped))

    def test_the_order_covers_every_severity_constant(self):
        for constant in (prcheck.BLOCK, prcheck.HIGH, prcheck.MEDIUM, prcheck.LOW):
            self.assertIn(constant, prcheck.SEVERITY_ORDER)


class ProseIsNotAnEscapeHatch(unittest.TestCase):
    """A README that documents `--force-review` is describing a flag, not using one."""

    def _diff(self, path, line):
        return (f"diff --git a/{path} b/{path}\n"
                f"--- a/{path}\n+++ b/{path}\n"
                f"@@ -1,1 +1,2 @@\n existing\n+{line}\n")

    def _review(self, path, line):
        r = report(number=1, changedFiles=1)
        diff = self._diff(path, line)
        with mock.patch.object(prcheck, "gh", return_value=diff):
            prcheck.review_diff(r)
        return [f for f in r.findings if "escape hatch" in f.problem]

    def test_a_readme_line_is_not_flagged(self):
        self.assertEqual(self._review("README.md", "and `--force-review` redoes it"), [])

    def test_a_source_line_is_still_flagged(self):
        self.assertTrue(self._review("deploy.sh", "git push --force origin main"))


class NewestReportWins(unittest.TestCase):
    """The latest report on a head decides, whichever channel posted it.

    Choosing per channel meant a review from 04:51 beat a comment from 04:53, so a
    newer PASS sat unused behind a NEEDS_REVISION the commit had already outgrown.
    """

    def _rows(self, channel_when):
        review_at, comment_at = channel_when
        return {
            "reviews": [{"id": 1, "html_url": "r", "submitted_at": review_at,
                         "body": "x " + prcheck.REVIEW_STAMP.format(sha="abc1234")}],
            "comments": [{"id": 2, "html_url": "c", "created_at": comment_at,
                          "body": "y " + prcheck.marker("abc1234")}] if comment_at else [],
        }

    def _report(self, rows):
        def fake_gh(*args, **kwargs):
            endpoint = args[1] if len(args) > 1 else ""
            return json.dumps(rows["comments"] if "comments" in endpoint else rows["reviews"])
        with mock.patch.object(prcheck, "gh", side_effect=fake_gh):
            return prcheck.existing_report("o/r", "12", "abc1234")

    def test_a_newer_comment_beats_an_older_review(self):
        got = self._report(self._rows(("2026-12-07T04:51:12Z", "2026-12-07T04:53:22Z")))
        self.assertEqual(got["channel"], "comment")

    def test_a_newer_review_beats_an_older_comment(self):
        got = self._report(self._rows(("2026-12-07T05:00:00Z", "2026-12-07T04:00:00Z")))
        self.assertEqual(got["channel"], "review")

    def test_a_review_alone_is_returned(self):
        got = self._report(self._rows(("2026-12-07T04:51:12Z", "")))
        self.assertEqual(got["channel"], "review")


class TheInlineCapStops(unittest.TestCase):
    """Reaching the cap must end the scan, not walk the rest of the list."""

    def test_findings_past_the_cap_are_left_unthreaded(self):
        over = prcheck.MAX_INLINE + 4
        findings = [prcheck.Finding(prcheck.HIGH, f"a.py:{n}", f"p{n}", "f")
                    for n in range(over)]
        r = prcheck.Report(pr={"number": 1}, findings=findings)
        changed = {"a.py": set(range(over))}
        with mock.patch.object(prcheck, "changed_lines", return_value=changed), \
                mock.patch.object(prcheck, "own_inline_comments", return_value=[]):
            got = prcheck.inline_comments(r, "o/r", "1")
        self.assertEqual(len(got), prcheck.MAX_INLINE)
        self.assertTrue(all(not f.threaded for f in findings[prcheck.MAX_INLINE:]))


class CarriedThreadIsAskedOfThePullRequest(unittest.TestCase):
    """A carried finding is threaded only if a thread for it really exists."""

    def _item(self):
        return {"severity": prcheck.HIGH, "where": "a.py:10",
                "problem": "the problem", "fix": "the fix"}

    def _body(self):
        item = self._item()
        return f"**{item['severity']}** — {item['problem']}\n\n→ {item['fix']}"

    def test_the_same_sentence_on_another_file_is_not_this_thread(self):
        with mock.patch.object(prcheck, "own_inline_comments",
                               return_value=[{"path": "other.py", "line": 10,
                                              "body": self._body()}]):
            self.assertFalse(prcheck._has_thread(self._item(), [], "o/r", "1"))

    def test_a_matching_comment_means_threaded(self):
        with mock.patch.object(prcheck, "own_inline_comments",
                               return_value=[{"path": "a.py", "line": 10,
                                              "body": self._body()}]):
            self.assertTrue(prcheck._has_thread(self._item(), [], "o/r", "1"))

    def test_no_comment_means_unthreaded_so_it_can_still_be_filed(self):
        with mock.patch.object(prcheck, "own_inline_comments", return_value=[]):
            self.assertFalse(prcheck._has_thread(self._item(), [], "o/r", "1"))

    def test_a_different_comment_does_not_count(self):
        with mock.patch.object(prcheck, "own_inline_comments",
                               return_value=[{"path": "a.py", "line": 10,
                                              "body": "**high** — other\n\n→ other"}]):
            self.assertFalse(prcheck._has_thread(self._item(), [], "o/r", "1"))

class FailedCallIsNotAVerdict(unittest.TestCase):
    """A failing `gh` call is an infrastructure error, never a review finding.

    `raise SystemExit("msg")` exits 1, and 1 is this program's NEEDS_REVISION. The
    watcher maps 1 to that verdict and records the head as reviewed, so one
    failed API call published a defect verdict for a pull request nobody reviewed
    and never retried it.
    """

    def test_a_failed_call_raises_gh_error_not_system_exit(self):
        """The exact regression: `SystemExit` exits 1, and 1 is NEEDS_REVISION."""
        self.assertFalse(issubclass(prcheck.GhError, SystemExit),
                         "GhError must not be a SystemExit: that exit code is a verdict")
        failed = mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(prcheck.subprocess, "run", return_value=failed):
            with self.assertRaises(prcheck.GhError):
                prcheck.gh("pr", "view", "12")

    def test_an_unchecked_call_still_returns_empty(self):
        failed = mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(prcheck.subprocess, "run", return_value=failed):
            self.assertEqual(prcheck.gh("api", "x", check=False), "")


class ShapeFindingsAreRecomputedNotCarried(unittest.TestCase):
    """A finding about the PR's own body must not survive the edit that fixes it.

    `review_shape` reads the body, the branch and the title again for this head.
    Carrying one made it permanent: "does not close an issue" outlived the
    `Closes #16` that answered it, because the model only ever sees the diff.
    """

    def test_a_body_finding_is_not_carried(self):
        body = ("| severity | where | problem | fix |\n"
                "|---|---|---|---|\n"
                "| medium | `pull request body` | the pull request does not close an issue | add Closes #N |\n")
        self.assertEqual(prcheck.previous_findings(body), [])

    def test_a_branch_finding_is_not_carried(self):
        body = ("| severity | where | problem | fix |\n"
                "|---|---|---|---|\n"
                "| blocker | `branch` | the branch conflicts with its base | rebase |\n")
        self.assertEqual(prcheck.previous_findings(body), [])

    def test_a_code_finding_is_still_carried(self):
        body = ("| severity | where | problem | fix |\n"
                "|---|---|---|---|\n"
                "| high | `lib/hub.js:42` | the copy is dropped | keep it |\n")
        carried = prcheck.previous_findings(body)
        self.assertEqual(len(carried), 1)
        self.assertEqual(carried[0]["where"], "lib/hub.js:42")


class CancelledCheckIsNotAFailure(unittest.TestCase):
    """A cancellation is infrastructure, not evidence about the code."""

    def test_a_cancelled_check_is_a_note_not_a_blocker(self):
        r = report(checks=[{"name": "build", "bucket": "cancel",
                            "state": "cancelled", "link": ""}])
        prcheck.check_ci(r)
        self.assertFalse(r.blockers)
        self.assertTrue(any("cancelled" in note for note in r.notes))

    def test_a_failed_check_still_blocks(self):
        r = report(checks=[{"name": "build", "bucket": "fail",
                            "state": "failure", "link": ""}])
        prcheck.check_ci(r)
        self.assertEqual(len(r.blockers), 1)

    def test_a_cancellation_is_not_counted_as_a_failure_in_the_prompt(self):
        r = report(checks=[{"name": "build", "bucket": "cancel", "state": "cancelled"},
                           {"name": "unit", "bucket": "pass", "state": "success"}])
        line = prcheck.ci_sentence(r)
        self.assertIn("0 failing", line)
        self.assertIn("1 cancelled", line)

    def test_the_rendered_pass_report_does_not_call_a_cancellation_failing(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", additions=1, deletions=1,
                   checks=[{"name": "build", "bucket": "cancel",
                            "state": "cancelled", "link": ""}])
        body = prcheck.render(r)
        self.assertNotIn("failing", body.splitlines()[0])
        self.assertIn("No blocking findings, but 1 check was cancelled", body)
        self.assertIn("rerun it before merging.", body)
        self.assertNotIn("ready to merge", body)

    def test_the_rendered_findings_report_marks_a_cancellation_separately(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", additions=1, deletions=1,
                   findings=[prcheck.Finding(prcheck.MEDIUM, "a.py:1", "p", "f")],
                   checks=[{"name": "build", "bucket": "cancel",
                            "state": "cancelled", "link": ""}])
        body = prcheck.render(r)
        self.assertIn("0 failing", body)
        self.assertIn("cancelled, not a failure", body)


class NoChecksIsNotAHighFinding(unittest.TestCase):
    """Checks register late, and a path filter can leave a PR with none.

    Neither says anything about this change, so the empty rollup must not block
    another project's pull request with a high finding.
    """

    def test_workflows_that_have_not_reported_are_a_note(self):
        r = report(url="https://github.com/o/r/pull/1")
        with mock.patch.object(prcheck, "repo_has_workflows", return_value=True):
            prcheck.check_ci(r)
        self.assertFalse(r.findings)
        self.assertTrue(any("no checks reported" in note for note in r.notes))

    def test_a_repository_without_a_workflow_gets_a_low_advice(self):
        r = report(url="https://github.com/o/r/pull/1")
        with mock.patch.object(prcheck, "repo_has_workflows", return_value=False):
            prcheck.check_ci(r)
        self.assertFalse([f for f in r.findings if f.severity in (prcheck.BLOCK, prcheck.HIGH)])
        self.assertEqual([f.severity for f in r.findings], [prcheck.LOW])

    def test_an_unknown_ci_state_is_a_note(self):
        r = report(url="https://github.com/o/r/pull/1")
        with mock.patch.object(prcheck, "repo_has_workflows", return_value=None):
            prcheck.check_ci(r)
        self.assertFalse(r.findings)
        self.assertTrue(any("could not be determined" in note for note in r.notes))

    def test_an_empty_api_answer_is_unknown_not_zero(self):
        with mock.patch.object(prcheck, "gh", return_value=""):
            self.assertIsNone(prcheck.repo_has_workflows("o/r"))

    def test_a_url_without_a_pull_does_not_describe_another_repository(self):
        with mock.patch.object(prcheck, "REPO", "other/place"):
            self.assertEqual(prcheck.repo_of(report(url="https://example.test/x")), "")
            self.assertEqual(prcheck.repo_of(report()), "other/place")

    def test_an_enterprise_url_yields_the_owner_and_name(self):
        url = "https://ghe.example.test/git/o/r/pull/1"
        self.assertEqual(prcheck.repo_of(report(url=url)), "o/r")

    def test_an_unknown_bucket_is_still_named(self):
        r = report(checks=[{"name": "odd", "bucket": "mystery", "state": "mystery"}])
        self.assertIn("1 in an unknown state", prcheck.ci_sentence(r))

    def test_pending_checks_keep_a_pass_from_certifying_the_merge(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", additions=1, deletions=1,
                   checks=[{"name": "unit", "bucket": "pending", "state": "in_progress"}])
        body = prcheck.render(r)
        self.assertEqual(body.splitlines()[0],
                         "**SUTEST-BOT — Passed. Hold off for now.**")
        self.assertNotIn("ready to merge", body)
        self.assertIn("No blocking findings, but 1 check is still running "
                      "(0 passed, 0 failed, 0 skipped, 1 running) — hold off merging "
                      "until it finishes.", body)
        self.assertIn("Pending check: unit — in_progress", body)
        self.assertNotIn("<details>", body)
        self.assertNotIn("<sub>", body)

    def test_an_http_workflow_count_is_read(self):
        with mock.patch.object(prcheck, "gh", return_value="2\n"):
            self.assertTrue(prcheck.repo_has_workflows("o/r"))
        with mock.patch.object(prcheck, "gh", return_value="0\n"):
            self.assertFalse(prcheck.repo_has_workflows("o/r"))


class DeterministicFindingsExplain(unittest.TestCase):
    """A deterministic finding says where it is and why it matters, like a model one."""

    def test_swallowed_handler_names_function_and_exception(self):
        source = ("def foo():\n"
                  "    try:\n"
                  "        work()\n"
                  "    except ValueError:\n"
                  "        pass\n")
        found = prcheck.python_findings("a.py", source, {4})
        self.assertEqual(len(found), 1)
        problem, fix = found[0][2], found[0][3]
        self.assertIn("`foo()`", problem)
        self.assertIn("`ValueError`", problem)
        self.assertIn("does nothing", problem)
        self.assertIn("caller can see", problem)
        self.assertIn("re-raise", fix)

    def test_bare_except_names_function_and_consequence(self):
        source = ("def foo():\n"
                  "    try:\n"
                  "        work()\n"
                  "    except:\n"
                  "        pass\n")
        found = prcheck.python_findings("a.py", source, {4})
        self.assertEqual(len(found), 1)
        self.assertIn("`foo()`", found[0][2])
        self.assertIn("bare `except:`", found[0][2])
        self.assertIn("SystemExit", found[0][2])
        self.assertIn("interrupt or shutdown", found[0][2])

    def test_long_function_says_why_length_matters(self):
        source = "def big():\n" + "    x = 1\n" * 81
        found = prcheck.python_findings("a.py", source, {1})
        self.assertTrue(any("`big()`" in p and "hard to review" in p
                            for _, _, p, _ in found))

    def test_mutable_default_explains_shared_state(self):
        source = "def foo(items=[]):\n    return items\n"
        found = prcheck.python_findings("a.py", source, {1})
        self.assertEqual(len(found), 1)
        self.assertIn("`foo()`", found[0][2])
        self.assertIn("mutations leak from one call to the next", found[0][2])

    def test_high_risk_call_names_call_and_consequence(self):
        source = "def run(cmd):\n    eval(cmd)\n"
        found = prcheck.python_findings("a.py", source, {2})
        self.assertEqual(len(found), 1)
        self.assertIn("`run()`", found[0][2])
        self.assertIn("`eval`", found[0][2])
        self.assertIn("arbitrary Python", found[0][2])

    def test_shell_true_explains_injection(self):
        source = ("import subprocess\n"
                  "def go(cmd):\n"
                  "    subprocess.run(cmd, shell=True)\n")
        found = prcheck.python_findings("a.py", source, {3})
        self.assertEqual(len(found), 1)
        self.assertIn("`go()`", found[0][2])
        self.assertIn("`subprocess.run`", found[0][2])
        self.assertIn("shell=True", found[0][2])
        self.assertIn("inject another command", found[0][2])

    def test_yaml_pickle_timeout_assert_explain_context_and_impact(self):
        source = ("import yaml\n"
                  "import pickle\n"
                  "import requests\n"
                  "def load(data):\n"
                  "    obj = yaml.load(data)\n"
                  "    pick = pickle.loads(data)\n"
                  "    requests.get('https://example.test')\n"
                  "    assert obj is not None\n")
        found = prcheck.python_findings("a.py", source, {5, 6, 7, 8})
        problems = " | ".join(p for _, _, p, _ in found)
        self.assertIn("`load()`", problems)
        self.assertIn("yaml.load", problems)
        self.assertIn("arbitrary Python objects", problems)
        self.assertIn("unpickles", problems)
        self.assertIn("execute arbitrary code", problems)
        self.assertIn("no timeout", problems)
        self.assertIn("hang this request", problems)
        self.assertIn("python -O", problems)
        self.assertIn("silently disappears", problems)

    def test_more_python_findings_explain_consequences(self):
        import ast
        source = ("import time\n"
                  "def check(id, value):\n"
                  "    if value == None:\n"
                  "        return\n"
                  "        x = 1\n"
                  "    handle = open('x')\n"
                  "    return handle\n"
                  "async def wait():\n"
                  "    time.sleep(1)\n")
        tree = ast.parse(source)
        found = prcheck.more_python_findings(tree, "a.py", set(range(1, 10)))
        problems = " | ".join(p for _, _, p, _ in found)
        self.assertIn("statement after a return or raise", problems)
        self.assertIn("can never run", problems)
        self.assertIn("custom `__eq__`", problems)
        self.assertIn("without a `with` block", problems)
        self.assertIn("file descriptor", problems)
        self.assertIn("`wait()`", problems)
        self.assertIn("blocks the event loop", problems)
        self.assertIn("`check()`", problems)
        self.assertIn("argument `id`", problems)
        self.assertIn("shadows the builtin", problems)

    def test_diff_findings_explain_impact(self):
        diff = ("diff --git a/app.py b/app.py\n"
                "--- a/app.py\n"
                "+++ b/app.py\n"
                "@@ -0,0 +1,3 @@\n"
                "+key = 'AKIA" + "A" * 16 + "'\n"
                "+print('debug')\n"
                "+# TODO: later\n")
        r = report(number=1, changedFiles=1)
        with mock.patch.object(prcheck, "gh", return_value=diff):
            prcheck.review_diff(r)
        by_problem = " | ".join(f.problem for f in r.findings)
        self.assertIn("committed credential", by_problem)
        self.assertIn("read and reuse it", by_problem)
        self.assertIn("debug statement left in `app.py`", by_problem)
        self.assertIn("runs in production", by_problem)
        self.assertIn("unfiled markers", by_problem)
        self.assertIn("source changed with no test file", by_problem)
        self.assertIn("regression will not be caught", by_problem)

    def test_table_escapes_pipes_and_round_trips_them(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", additions=1, deletions=1,
                   checks=[{"bucket": "pass"}],
                   findings=[prcheck.Finding("high", "a.py:1",
                                             "has `x | y` risk", "fix | it")])
        body = prcheck.render(r)
        self.assertIn("has `x \\| y` risk", body)
        self.assertIn("fix \\| it", body)
        carried = prcheck.previous_findings(body)
        self.assertEqual(carried[0]["problem"], "has `x | y` risk")
        self.assertEqual(carried[0]["fix"], "fix | it")

    def test_table_colours_severity_and_round_trips_it(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", additions=1, deletions=1,
                   checks=[{"bucket": "pass"}],
                   findings=[prcheck.Finding(sev, f"a.py:{i}", "problem", "fix")
                             for i, sev in enumerate(
                                 ("low", "medium", "high", "blocker"), 1)])
        body = prcheck.render(r)
        self.assertIn("| severity | where | problem | fix |", body)
        self.assertIn("| ⛔ **blocker** | `a.py:4` | problem | fix |", body)
        self.assertIn("| 🔴 **high** | `a.py:3` | problem | fix |", body)
        self.assertIn("| 🟡 **medium** | `a.py:2` | problem | fix |", body)
        self.assertIn("| 🔵 **low** | `a.py:1` | problem | fix |", body)
        carried = prcheck.previous_findings(body)
        self.assertEqual([item["severity"] for item in carried],
                         ["blocker", "high", "medium", "low"])

    def test_failing_check_explains_why_it_blocks(self):
        r = report(checks=[{"name": "unit", "bucket": "fail",
                            "state": "failure", "link": ""}])
        prcheck.check_ci(r)
        self.assertIn("`unit`", r.findings[0].problem)
        self.assertIn("red check blocks merge", r.findings[0].problem)


class TlsVerificationIsNotDisabled(unittest.TestCase):
    def test_verify_false_is_a_high_finding(self):
        source = 'import requests\nrequests.get("https://example.test", verify=False)\n'
        found = prcheck.python_findings("client.py", source, {2})
        self.assertTrue(any(severity == prcheck.HIGH and "TLS" in problem
                            for severity, _, problem, _ in found))

    def test_a_non_http_verify_argument_is_not_a_tls_finding(self):
        source = 'check(verify=False)\n'
        found = prcheck.python_findings("client.py", source, {1})
        self.assertFalse([f for f in found if "TLS" in f[2]])

    def test_a_local_helper_with_http_in_its_name_is_not_an_http_library(self):
        source = 'my_requests_wrapper(verify=False)\n'
        found = prcheck.python_findings("client.py", source, {1})
        self.assertFalse([f for f in found if "TLS" in f[2]])

    def test_a_real_httpx_call_is_still_checked(self):
        source = 'import httpx\nhttpx.Client().get("https://example.test", verify=False)\n'
        found = prcheck.python_findings("client.py", source, {2})
        self.assertTrue(any("TLS" in problem for _, _, problem, _ in found))

    def test_an_aliased_import_is_still_checked(self):
        source = 'import requests as r\nr.get("https://example.test", verify=False)\n'
        found = prcheck.python_findings("client.py", source, {2})
        self.assertTrue(any("TLS" in problem for _, _, problem, _ in found))

    def test_a_from_import_is_still_checked(self):
        source = 'from requests import get\nget("https://example.test", verify=False)\n'
        found = prcheck.python_findings("client.py", source, {2})
        self.assertTrue(any("TLS" in problem for _, _, problem, _ in found))


class Doctor(unittest.TestCase):
    def test_a_missing_directory_is_only_claimed_fixed_after_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "state"
            before = prcheck._writable(target, fix=False)
            self.assertEqual(before.status, prcheck.FAIL)
            self.assertFalse(target.exists())
            after = prcheck._writable(target, fix=True)
            self.assertEqual(after.status, prcheck.FIXED)
            self.assertTrue(target.is_dir())
            self.assertEqual(prcheck._writable(target, fix=False).status, prcheck.PASS)

    def test_a_repos_file_ignores_its_comment_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "repos"
            path.write_text("# repositories this reviewer watches\nowner/name\n", encoding="utf-8")
            self.assertEqual(prcheck._repos_file(path, fix=False).status, prcheck.PASS)

    def test_a_malformed_repos_line_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "repos"
            path.write_text("not-a-repo\n", encoding="utf-8")
            self.assertEqual(prcheck._repos_file(path, fix=False).status, prcheck.FAIL)
            path.write_text("./.\n", encoding="utf-8")
            self.assertEqual(prcheck._repos_file(path, fix=False).status, prcheck.FAIL)

    def test_a_state_file_that_is_not_json_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(prcheck._state_valid(path).status, prcheck.FAIL)

    def test_exit_codes_distinguish_warning_from_failure(self):
        pass_ = prcheck.Diagnosis("x", prcheck.PASS, "")
        warn = prcheck.Diagnosis("x", prcheck.WARNING, "")
        fail = prcheck.Diagnosis("x", prcheck.FAIL, "")
        self.assertEqual(prcheck.doctor_exit([pass_]), 0)
        self.assertEqual(prcheck.doctor_exit([pass_, warn]), 1)
        self.assertEqual(prcheck.doctor_exit([pass_, fail]), 2)

    def test_checking_a_lock_does_not_create_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reviewer.lock"
            result = prcheck._lock_held(path, fix=False)
            self.assertEqual(result.status, prcheck.PASS)
            self.assertFalse(path.exists(), "--check must not create a lock file")

    def test_a_leftover_lock_is_never_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reviewer.lock"
            path.write_text("", encoding="utf-8")
            self.assertEqual(prcheck._lock_held(path, fix=False).status, prcheck.WARNING)
            self.assertTrue(path.exists())
            # Unlinking a free lock file races a watcher that already opened it.
            self.assertEqual(prcheck._lock_held(path, fix=True).status, prcheck.WARNING)
            self.assertTrue(path.exists())

    def test_a_failing_key_read_is_a_warning_not_a_crash(self):
        with mock.patch.object(prcheck, "configured_key", side_effect=OSError("boom")):
            self.assertEqual(prcheck._model_key_check().status, prcheck.WARNING)


class Setup(unittest.TestCase):
    def test_the_unit_runs_the_watcher_at_the_chosen_interval(self):
        text = prcheck.service_unit_text(45)
        self.assertIn("sutest-watch --interval 45", text)
        self.assertIn("WantedBy=default.target", text)
        resolved = prcheck.service_unit_text(45, "/opt/bin/sutest-watch")
        self.assertIn("ExecStart=/opt/bin/sutest-watch --interval 45", resolved)

    def test_a_missing_unit_is_written_and_a_missing_systemctl_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sutest-watch.service"
            with mock.patch.object(prcheck, "_systemd_units_apply", return_value=True), \
                    mock.patch.object(prcheck, "service_path", return_value=path), \
                    mock.patch.object(prcheck.shutil, "which", return_value=None):
                state, _ = prcheck.install_service(30)
            self.assertEqual(state, "manual")
            self.assertIn("--interval 30", path.read_text(encoding="utf-8"))

    def test_an_existing_unit_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sutest-watch.service"
            path.write_text("custom\n", encoding="utf-8")
            with mock.patch.object(prcheck, "_systemd_units_apply", return_value=True), \
                    mock.patch.object(prcheck, "service_path", return_value=path), \
                    mock.patch.object(prcheck.shutil, "which", return_value=None):
                state, _ = prcheck.install_service(30)
            self.assertEqual(state, "manual")
            self.assertEqual(path.read_text(encoding="utf-8"), "custom\n")

    def test_a_platform_without_user_services_writes_no_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sutest-watch.service"
            with mock.patch.object(prcheck, "_systemd_units_apply", return_value=False), \
                    mock.patch.object(prcheck, "service_path", return_value=path):
                state, detail = prcheck.install_service(30)
            self.assertEqual(state, "manual")
            self.assertIn("Task Scheduler", detail)
            self.assertFalse(path.exists(), "nothing reads a systemd unit on Windows")

    def test_a_dry_run_says_what_it_would_do_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sutest-watch.service"
            with mock.patch.object(prcheck, "_systemd_units_apply", return_value=True), \
                    mock.patch.object(prcheck, "service_path", return_value=path):
                state, detail = prcheck.install_service(30, dry_run=True)
            self.assertEqual(state, "would")
            self.assertFalse(detail.startswith("would"), detail)
            self.assertIn(str(path), detail)
            self.assertFalse(path.exists())

    def test_the_service_check_names_the_platform_it_is_on(self):
        with mock.patch.object(prcheck, "_systemd_units_apply", return_value=False):
            state = prcheck._service_check()
        self.assertEqual(state.status, prcheck.WARNING)
        self.assertIn("sutest-watch", state.detail)


class FakeResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class Providers(unittest.TestCase):
    def config(self, **provider):
        base = {"name": "Test", "interface": "openai",
                "base_url": "https://api.example.test/v1", "model": "model-x",
                "key_env": "SUTEST_TEST_KEY", "key_file": "", "timeout": 5}
        base.update(provider)
        return {"provider": base}

    def isolated(self):
        """No user config, credentials or key file can leak into these tests."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        patcher = mock.patch.multiple(
            prcheck,
            config_path=lambda: root / "config.json",
            credentials_path=lambda: root / "key")
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for name in ("SUTEST_TEST_KEY", "COMMANDCODE_API_KEY", "OPENAI_API_KEY"):
            os.environ.pop(name, None)
        return root

    def test_openai_request_and_response(self):
        self.isolated()
        body = {"choices": [{"message": {"content": "hello"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 4}}
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "secret-key"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())) as call:
            text, usage, error = prcheck.model_chat("sys", "user", 9, self.config())
        self.assertEqual((text, usage, error), ("hello", (3, 4), ""))
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.example.test/v1/chat/completions")
        self.assertEqual(request.headers["Authorization"], "Bearer secret-key")
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "model-x")
        self.assertEqual(payload["messages"][0], {"role": "system", "content": "sys"})
        self.assertEqual(payload["max_tokens"], 9)

    def test_anthropic_request_and_response(self):
        self.isolated()
        body = {"content": [{"type": "text", "text": "hi"}],
                "usage": {"input_tokens": 2, "output_tokens": 1}}
        provider = self.config(interface="anthropic", base_url="https://api.anthropic.test/v1")
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "secret-key"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())) as call:
            text, usage, error = prcheck.model_chat("sys", "user", 9, provider)
        self.assertEqual((text, usage, error), ("hi", (2, 1), ""))
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.anthropic.test/v1/messages")
        self.assertEqual(request.headers["X-api-key"], "secret-key")
        self.assertIn("Anthropic-version", request.headers)
        payload = json.loads(request.data)
        self.assertEqual(payload["system"], "sys")
        self.assertEqual(payload["messages"], [{"role": "user", "content": "user"}])

    def test_a_custom_header_is_sent(self):
        self.isolated()
        body = {"choices": [{"message": {"content": "ok"}}]}
        provider = self.config(headers={"x-team": "value"})
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())) as call:
            prcheck.model_chat("s", "u", 4, provider)
        self.assertEqual(call.call_args.args[0].headers["X-team"], "value")

    def test_no_key_is_an_actionable_error(self):
        self.isolated()
        _, _, error = prcheck.model_chat("s", "u", 4, self.config())
        self.assertIn("no API key", error)
        self.assertIn("SUTEST_TEST_KEY", error)

    def test_a_401_is_authentication_not_a_crash(self):
        self.isolated()
        failure = urllib.error.HTTPError("https://x", 401, "no", {}, None)
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "secret"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen", side_effect=failure):
            _, _, error = prcheck.model_chat("s", "u", 4, self.config())
        self.assertIn("authentication failed", error)
        self.assertNotIn("secret", error)

    def test_a_404_names_the_model_and_endpoint(self):
        self.isolated()
        failure = urllib.error.HTTPError("https://x", 404, "no", {}, None)
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen", side_effect=failure):
            _, _, error = prcheck.model_chat("s", "u", 4, self.config())
        self.assertIn("endpoint or model not found", error)

    def test_a_timeout_is_named(self):
        self.isolated()
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen", side_effect=TimeoutError()):
            _, _, error = prcheck.model_chat("s", "u", 4, self.config())
        self.assertIn("timed out", error)

    def test_a_malformed_reply_is_reported(self):
        self.isolated()
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(b"{}")):
            _, _, error = prcheck.model_chat("s", "u", 4, self.config())
        self.assertIn("no message", error)

    def test_the_legacy_default_is_commandcode(self):
        self.isolated()
        provider = prcheck.load_config()["provider"]
        self.assertEqual(provider["name"], "CommandCode")
        self.assertEqual(provider["interface"], "openai")
        self.assertEqual(provider["model"], prcheck.LEGACY_MODEL_ID)

    def test_an_unknown_interface_is_refused(self):
        self.isolated()
        _, _, error = prcheck.model_chat("s", "u", 4, self.config(interface="grpc"))
        self.assertIn("unsupported interface", error)

    def test_opencode_go_gets_a_default_session_header(self):
        self.isolated()
        body = {"choices": [{"message": {"content": "ok"}}]}
        provider = self.config(name="OpenCode Go",
                               base_url="https://opencode.ai/zen/go/v1",
                               model="deepseek-v4.1-flash")
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())) as call:
            text, _, error = prcheck.model_chat("s", "u", 4, provider)
        self.assertEqual((text, error), ("ok", ""))
        self.assertEqual(call.call_args.args[0].headers.get("X-opencode-session"),
                         "sutest-bot")

    def test_a_user_opencode_session_header_is_preserved(self):
        self.isolated()
        body = {"choices": [{"message": {"content": "ok"}}]}
        provider = self.config(name="OpenCode Go",
                               base_url="https://opencode.ai/zen/go/v1",
                               model="deepseek-v4.1-flash",
                               headers={"x-opencode-session": "mine"})
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())) as call:
            prcheck.model_chat("s", "u", 4, provider)
        self.assertEqual(call.call_args.args[0].headers.get("X-opencode-session"), "mine")

    def test_other_providers_get_no_opencode_session_header(self):
        self.isolated()
        body = {"choices": [{"message": {"content": "ok"}}]}
        provider = self.config(name="OpenAI", base_url="https://api.openai.com/v1")
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())) as call:
            prcheck.model_chat("s", "u", 4, provider)
        headers = call.call_args.args[0].headers
        self.assertFalse(any(str(k).lower() == "x-opencode-session" for k in headers))

    def test_an_empty_model_is_a_clear_error(self):
        self.isolated()
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}):
            _, _, error = prcheck.model_chat("s", "u", 4, self.config(model=""))
        self.assertIn("no model configured", error)

    def test_reasoning_only_content_is_an_error_not_the_answer(self):
        self.isolated()
        body = {
            "choices": [{
                "message": {
                    "content": "",
                    "reasoning_content": '{"summary": "made up", "findings": []}',
                },
                "finish_reason": "length",
            }],
            "usage": {"prompt_tokens": 100, "completion_tokens": 2400},
        }
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())):
            text, usage, error = prcheck.model_chat("s", "u", 2400, self.config())
        self.assertEqual(text, "")
        self.assertEqual(usage, (100, 2400))
        self.assertIn("finish_reason=length", error)
        self.assertIn("2400", error)
        self.assertIn("no answer text", error)
        self.assertNotIn("made up", error)

    def test_a_review_does_not_parse_reasoning_content_as_json(self):
        self.isolated()
        body = {
            "choices": [{
                "message": {
                    "content": "",
                    "reasoning_content": '{"summary": "made up", "findings": []}',
                },
                "finish_reason": "length",
            }],
            "usage": {"prompt_tokens": 100, "completion_tokens": 2400},
        }
        provider = self.config(name="OpenCode Go",
                               base_url="https://opencode.ai/zen/go/v1",
                               model="deepseek-v4.1-flash")
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck, "load_config", return_value=provider), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())):
            summary, findings, resolved, note = prcheck.model_review(
                "diff --git a/a.py b/a.py\n+print(1)\n",
                {"number": 1, "title": "t", "body": "b"})
        self.assertEqual((summary, findings, resolved), ("", [], []))
        self.assertIn("model review unavailable", note)
        self.assertIn("finish_reason=length", note)

    def test_content_is_the_answer_when_reasoning_is_also_present(self):
        self.isolated()
        body = {
            "choices": [{
                "message": {"content": '{"ok": true}',
                            "reasoning_content": "thinking about the answer"},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 5, "completion_tokens": 7},
        }
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())):
            text, usage, error = prcheck.model_chat("s", "u", 100, self.config())
        self.assertEqual((text, usage, error), ('{"ok": true}', (5, 7), ""))

    def test_opencode_go_turns_reasoning_off_and_review_allows_8000_tokens(self):
        self.isolated()
        body = {
            "choices": [{
                "message": {"content": '{"summary": "looks fine", "findings": []}'},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 50, "completion_tokens": 20},
        }
        provider = self.config(name="OpenCode Go",
                               base_url="https://opencode.ai/zen/go/v1",
                               model="deepseek-v4.1-flash")
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck, "load_config", return_value=provider), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())) as call:
            summary, findings, resolved, note = prcheck.model_review(
                "diff --git a/a.py b/a.py\n+print(1)\n",
                {"number": 1, "title": "t", "body": "b"})
        self.assertEqual((summary, findings, resolved, note), ("looks fine", [], [], ""))
        payload = json.loads(call.call_args.args[0].data)
        self.assertEqual(payload["max_tokens"], 8000)
        self.assertEqual(payload["reasoning_effort"], "off")

    def test_provider_params_still_override_the_reasoning_default(self):
        self.isolated()
        body = {"choices": [{"message": {"content": "ok"}}]}
        provider = self.config(name="OpenCode Go",
                               base_url="https://opencode.ai/zen/go/v1",
                               model="deepseek-v4.1-flash",
                               params={"reasoning_effort": "low"})
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "k"}), \
                mock.patch.object(prcheck.urllib.request, "urlopen",
                                  return_value=FakeResponse(json.dumps(body).encode())) as call:
            prcheck.model_chat("s", "u", 4, provider)
        payload = json.loads(call.call_args.args[0].data)
        self.assertEqual(payload["reasoning_effort"], "low")


class ConfigFiles(unittest.TestCase):
    def isolated(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        patcher = mock.patch.multiple(
            prcheck,
            config_path=lambda: root / "config.json",
            credentials_path=lambda: root / "key")
        patcher.start()
        self.addCleanup(patcher.stop)
        return root

    def test_a_saved_config_round_trips(self):
        root = self.isolated()
        config = prcheck.load_config()
        config["provider"]["name"] = "Mine"
        config["workspace"]["roots"] = [str(root)]
        prcheck.save_config(config)
        loaded = prcheck.load_config()
        self.assertEqual(loaded["provider"]["name"], "Mine")
        self.assertEqual(loaded["workspace"]["roots"], [str(root)])

    def test_a_broken_file_falls_back_to_defaults(self):
        root = self.isolated()
        (root / "config.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(prcheck.load_config()["provider"]["name"], "CommandCode")

    def test_a_partial_file_keeps_the_other_defaults(self):
        root = self.isolated()
        (root / "config.json").write_text(
            '{"provider": {"model": "mine"}}', encoding="utf-8")
        provider = prcheck.load_config()["provider"]
        self.assertEqual(provider["model"], "mine")
        self.assertEqual(provider["base_url"], prcheck.LEGACY_MODEL_URL)

    def test_an_empty_model_stays_empty_for_a_non_commandcode_provider(self):
        root = self.isolated()
        (root / "config.json").write_text(json.dumps({"provider": {
            "name": "OpenCode Go", "interface": "openai",
            "base_url": "https://opencode.ai/zen/go/v1", "model": "",
            "key_env": "OPENCODE_API_KEY", "key_file": ""}}), encoding="utf-8")
        provider = prcheck.load_config()["provider"]
        self.assertEqual(provider["model"], "")

    def test_a_commandcode_empty_model_keeps_the_legacy_fallback(self):
        root = self.isolated()
        (root / "config.json").write_text(json.dumps({"provider": {
            "name": "CommandCode", "base_url": prcheck.LEGACY_MODEL_URL,
            "model": "", "key_env": "COMMANDCODE_API_KEY"}}), encoding="utf-8")
        provider = prcheck.load_config()["provider"]
        self.assertEqual(provider["model"], prcheck.LEGACY_MODEL_ID)

    def test_a_key_file_is_read_but_never_created(self):
        root = self.isolated()
        provider = {"key_env": "SUTEST_TEST_KEY", "key_file": ""}
        self.assertEqual(prcheck.configured_key(provider), "")
        self.assertFalse((root / "key").exists())
        (root / "key").write_text("stored\n", encoding="utf-8")
        (root / "key").chmod(0o600)
        self.assertEqual(prcheck.configured_key(provider), "stored")

    def test_a_world_readable_key_file_is_refused(self):
        if os.name == "nt":
            self.skipTest("Windows has no group and other permission bits to test")
        root = self.isolated()
        path = root / "key"
        path.write_text("stored\n", encoding="utf-8")
        path.chmod(0o644)
        self.assertEqual(prcheck.configured_key({"key_env": "NOPE", "key_file": ""}), "")

    def test_a_symlinked_key_file_is_refused(self):
        root = self.isolated()
        target = root / "elsewhere"
        target.write_text("stored\n", encoding="utf-8")
        target.chmod(0o600)
        path = root / "key"
        try:
            path.symlink_to(target)
        except (OSError, NotImplementedError):
            # Windows needs SeCreateSymbolicLinkPrivilege, or developer mode.
            self.skipTest("this platform will not create a symlink without a privilege")
        self.assertEqual(prcheck.configured_key({"key_env": "NOPE", "key_file": ""}), "")

    def test_the_key_resolution_order_is_env_then_file_then_legacy(self):
        root = self.isolated()
        legacy = root / "legacy.yaml"
        legacy.write_text("SUTEST_TEST_KEY: legacy\n", encoding="utf-8")
        provider = {"key_env": "SUTEST_TEST_KEY", "key_file": str(legacy)}
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "env"}, clear=False):
            self.assertEqual(prcheck.configured_key(provider), "env")
        os.environ.pop("SUTEST_TEST_KEY", None)
        stored = root / "key"
        stored.write_text("stored\n", encoding="utf-8")
        stored.chmod(0o600)
        self.assertEqual(prcheck.configured_key(provider), "stored")
        stored.unlink()
        self.assertEqual(prcheck.configured_key(provider), "legacy")

    def test_shared_key_is_used_when_key_provider_is_absent(self):
        root = self.isolated()
        stored = root / "key"
        stored.write_text("stored\n", encoding="utf-8")
        stored.chmod(0o600)
        provider = {"name": "OpenAI", "key_env": "NOPE", "key_file": ""}
        self.assertEqual(prcheck.configured_key(provider), "stored")

    def test_shared_key_is_used_when_key_provider_matches(self):
        root = self.isolated()
        stored = root / "key"
        stored.write_text("stored\n", encoding="utf-8")
        stored.chmod(0o600)
        provider = {"name": "OpenAI", "key_provider": "OpenAI",
                    "key_env": "NOPE", "key_file": ""}
        self.assertEqual(prcheck.configured_key(provider), "stored")

    def test_shared_key_of_another_provider_is_ignored(self):
        root = self.isolated()
        stored = root / "key"
        stored.write_text("other-provider-key\n", encoding="utf-8")
        stored.chmod(0o600)
        provider = {"name": "OpenAI", "key_provider": "Anthropic",
                    "key_env": "SUTEST_TEST_KEY", "key_file": ""}
        self.assertEqual(prcheck.configured_key(provider), "")
        legacy = root / "legacy.yaml"
        legacy.write_text("SUTEST_TEST_KEY: legacy\n", encoding="utf-8")
        provider["key_file"] = str(legacy)
        self.assertEqual(prcheck.configured_key(provider), "legacy")

    def test_env_key_wins_even_when_key_provider_differs(self):
        self.isolated()
        provider = {"name": "OpenAI", "key_provider": "Anthropic",
                    "key_env": "SUTEST_TEST_KEY", "key_file": ""}
        with mock.patch.dict(os.environ, {"SUTEST_TEST_KEY": "env"}, clear=False):
            self.assertEqual(prcheck.configured_key(provider), "env")

    def test_provider_bound_shared_key_wins_over_env(self):
        root = self.isolated()
        stored = root / "key"
        stored.write_text("saved-in-dashboard\n", encoding="utf-8")
        stored.chmod(0o600)
        provider = {"name": "OpenAI", "key_provider": "OpenAI",
                    "key_env": "SUTEST_TEST_KEY", "key_file": ""}
        with mock.patch.dict(os.environ,
                             {"SUTEST_TEST_KEY": "stale-env"}, clear=False):
            self.assertEqual(prcheck.configured_key(provider),
                             "saved-in-dashboard")

    def test_env_wins_when_key_provider_is_absent(self):
        root = self.isolated()
        stored = root / "key"
        stored.write_text("stored\n", encoding="utf-8")
        stored.chmod(0o600)
        provider = {"name": "OpenAI", "key_env": "SUTEST_TEST_KEY",
                    "key_file": ""}
        with mock.patch.dict(os.environ,
                             {"SUTEST_TEST_KEY": "env"}, clear=False):
            self.assertEqual(prcheck.configured_key(provider), "env")

    def test_env_is_used_when_provider_bound_file_is_missing_or_unreadable(self):
        if os.name == "nt":
            self.skipTest("Windows has no group and other permission bits to test")
        root = self.isolated()
        provider = {"name": "OpenAI", "key_provider": "OpenAI",
                    "key_env": "SUTEST_TEST_KEY", "key_file": ""}
        with mock.patch.dict(os.environ,
                             {"SUTEST_TEST_KEY": "env"}, clear=False):
            self.assertEqual(prcheck.configured_key(provider), "env")
            stored = root / "key"
            stored.write_text("stored\n", encoding="utf-8")
            stored.chmod(0o644)
            self.assertEqual(prcheck.configured_key(provider), "env")

    def test_config_workspace_add_updates_the_roots(self):
        root = self.isolated()
        project = root / "project"
        project.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(prcheck.config_main(["workspace", "add", str(project)]), 0)
        self.assertIn(str(project.resolve()),
                      prcheck.load_config()["workspace"]["roots"])

    def test_config_show_redacts_a_secret_value(self):
        root = self.isolated()
        (root / "config.json").write_text(json.dumps(
            {"provider": {"api_key": "sk-real-secret", "token": "t",
                          "headers": {"authorization": "Bearer x"},
                          "params": {"secret": "s", "temperature": 0}}}), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            prcheck.config_main(["show"])
        shown = out.getvalue()
        self.assertNotIn("sk-real-secret", shown)
        self.assertNotIn("Bearer x", shown)
        self.assertIn("<redacted>", shown)
        self.assertIn('"temperature": 0', shown)

    def test_config_show_redacts_nested_secret_params(self):
        root = self.isolated()
        (root / "config.json").write_text(json.dumps(
            {"provider": {"params": {"apiKey": "hidden", "access-token": "hidden2",
                                     "temperature": 0}}}), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            prcheck.config_main(["show"])
        shown = out.getvalue()
        self.assertNotIn("hidden", shown)
        self.assertIn('"temperature": 0', shown)

    def test_doctor_fails_when_discovery_has_no_owner(self):
        root = self.isolated()
        (root / "config.json").write_text(json.dumps(
            {"workspace": {"discovery": True, "owners": []}}), encoding="utf-8")
        self.assertEqual(prcheck._owners_diagnostic().status, prcheck.FAIL)
        (root / "config.json").write_text(json.dumps(
            {"workspace": {"discovery": True, "owners": ["g0GobliN"]}}), encoding="utf-8")
        self.assertEqual(prcheck._owners_diagnostic().status, prcheck.PASS)

    def test_setup_without_an_owner_turns_discovery_off(self):
        root = self.isolated()
        project = root / "workspace"
        project.mkdir()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            prcheck.setup_main(["--workspace", str(project), "--no-service", "--yes"])
        workspace = prcheck.load_config()["workspace"]
        self.assertFalse(workspace["discovery"])
        self.assertEqual(workspace.get("owners"), [])


class FirstRun(unittest.TestCase):
    """A bare command, and a machine without gh, both have to say what to do."""

    def test_no_arguments_names_the_ways_to_start(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(prcheck.main([]), 2)
        text = out.getvalue()
        self.assertIn("sutest-bot setup", text)
        self.assertIn("sutest-bot doctor", text)
        self.assertIn("--repo owner/name", text)

    def test_a_missing_gh_is_named_instead_of_raised_raw(self):
        with mock.patch.object(prcheck.subprocess, "run",
                               side_effect=FileNotFoundError(2, "no gh")):
            with self.assertRaises(prcheck.GhError) as caught:
                prcheck.gh("pr", "view", "1")
        self.assertIn("cli.github.com", str(caught.exception))


class GitHubCliInstall(unittest.TestCase):
    """setup offers to install gh, and only runs what this machine can drive."""

    def test_windows_uses_winget_when_it_is_there(self):
        command = prcheck.gh_install_command(
            platform="windows",
            which=lambda name: "C:/winget.exe" if name == "winget" else None)
        self.assertEqual(command[:4], ["winget", "install", "--id", "GitHub.cli"])
        self.assertIn("--accept-package-agreements", command)

    def test_windows_offers_no_command_without_a_package_manager(self):
        self.assertEqual(
            prcheck.gh_install_command(platform="windows", which=lambda name: None), [])

    def test_macos_uses_homebrew(self):
        self.assertEqual(
            prcheck.gh_install_command(
                platform="macos",
                which=lambda name: "/opt/homebrew/bin/brew" if name == "brew" else None),
            ["brew", "install", "gh"])

    def test_linux_never_sits_on_a_password_prompt(self):
        apt = lambda name: "/usr/bin/apt-get" if name == "apt-get" else None
        self.assertEqual(prcheck.gh_install_command(platform="linux", which=apt), [])
        self.assertEqual(
            prcheck.gh_install_command(platform="linux", which=apt, can_elevate=True),
            ["sudo", "apt-get", "install", "-y", "gh"])
        self.assertEqual(
            prcheck.gh_install_command(platform="linux", which=apt, is_root=True),
            ["apt-get", "install", "-y", "gh"])

    def test_the_manual_hint_matches_the_platform(self):
        self.assertIn("winget", prcheck.gh_install_hint(platform="windows"))
        self.assertIn("brew", prcheck.gh_install_hint(platform="macos"))

    def test_a_missing_gh_points_at_setup(self):
        with mock.patch.object(prcheck, "_gh_binary", return_value=""):
            state = prcheck._gh_check()
        self.assertEqual(state.status, prcheck.FAIL)
        self.assertIn("setup", state.detail)

    def test_a_binary_left_by_an_installer_needs_no_new_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "gh.exe"
            fake.write_text("", encoding="utf-8")
            with mock.patch.object(prcheck.shutil, "which", return_value=None), \
                    mock.patch.object(prcheck, "GH_INSTALL_PATHS", (str(fake),)):
                self.assertEqual(prcheck._gh_binary(), str(fake))
        with mock.patch.object(prcheck.shutil, "which", return_value=None), \
                mock.patch.object(prcheck, "GH_INSTALL_PATHS", ()):
            self.assertEqual(prcheck._gh_binary(), "")

    def test_setup_asks_then_rechecks_instead_of_just_failing(self):
        out = io.StringIO()
        checks = [prcheck.Diagnosis("GitHub CLI", prcheck.FAIL, "not installed; x"),
                  prcheck.Diagnosis("GitHub CLI", prcheck.PASS,
                                    "installed and authenticated")]
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(prcheck, "config_path",
                                   return_value=Path(tmp) / "config.json"), \
                    mock.patch.object(prcheck, "_gh_check", side_effect=checks), \
                    mock.patch.object(prcheck, "_confirm", return_value=True) as asked, \
                    mock.patch.object(prcheck, "install_gh",
                                      return_value=(True, "gh 2.0 — next: `gh auth login`")) as installed, \
                    mock.patch.object(prcheck, "_ask", return_value=""), \
                    mock.patch.object(prcheck.getpass, "getpass", return_value=""), \
                    mock.patch.object(prcheck, "gh_login", return_value=""), \
                    mock.patch.object(prcheck, "install_service",
                                      return_value=("manual", "x")), \
                    mock.patch.object(prcheck.sys, "stdin", mock.MagicMock()), \
                    contextlib.redirect_stdout(out):
                code = prcheck.setup_main(["--dry-run"])
        self.assertTrue(asked.called, "setup has to ask before installing anything")
        self.assertEqual(code, 0, "a plan that installs nothing is not a failure")
        installed.assert_called_once()
        self.assertIn("GitHub CLI install:", out.getvalue())

    def test_setup_rechecks_after_a_real_install(self):
        out = io.StringIO()
        checks = [prcheck.Diagnosis("GitHub CLI", prcheck.FAIL, "not installed; x"),
                  prcheck.Diagnosis("GitHub CLI", prcheck.PASS,
                                    "installed and authenticated")]
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(prcheck, "config_path",
                                   return_value=Path(tmp) / "config.json"), \
                    mock.patch.object(prcheck, "_gh_check", side_effect=checks) as checked, \
                    mock.patch.object(prcheck, "_confirm", return_value=True), \
                    mock.patch.object(prcheck, "install_gh", return_value=(True, "gh 2.0")), \
                    mock.patch.object(prcheck, "_ask", return_value=""), \
                    mock.patch.object(prcheck.getpass, "getpass", return_value=""), \
                    mock.patch.object(prcheck, "gh_login", return_value=""), \
                    mock.patch.object(prcheck, "install_service",
                                      return_value=("manual", "x")), \
                    mock.patch.object(prcheck.sys, "stdin", mock.MagicMock()), \
                    contextlib.redirect_stdout(out):
                code = prcheck.setup_main([])
        self.assertEqual(checked.call_count, 2, "the status is read again after installing")
        self.assertIn("installed and authenticated", out.getvalue())
        self.assertEqual(code, 0)

    def test_install_gh_reports_a_refusal_instead_of_raising(self):
        with mock.patch.object(prcheck, "gh_install_command", return_value=[]):
            ok, detail = prcheck.install_gh()
        self.assertFalse(ok)
        self.assertIn("install it yourself", detail)



class ChecksOnlyReview(unittest.TestCase):
    """A failed model call must not look like a real AI review on GitHub."""

    CALLOUT = (
        "> ⚠️ **Checks-only review — the model called in sick.** "
        "{reason}. It never read this diff, so this is not a full review."
    )

    def assert_checks_only(self, text, reason, verdict):
        callout = self.CALLOUT.format(reason=reason)
        self.assertTrue(text.startswith(callout))
        self.assertEqual(text.split("\n\n", 1)[0], callout)
        self.assertIn(f"<!-- sutest-bot verdict={verdict} -->", text)
        self.assertEqual(prcheck.stored_verdict(text), verdict)
        for unwanted in ("**SUTEST-BOT", "**CI**", "**Code review**",
                         "**Previous round**", "**Notes**", "**Review summary**",
                         "**Final assessment**", "| severity |", "**Non-blocking observations**"):
            self.assertNotIn(unwanted, text)

    def test_pass_report_is_only_the_callout(self):
        r = report(number=7, title="fix: x", changedFiles=1,
                   checks=[{"bucket": "pass"}, {"bucket": "pass"}])
        r.model_error = "HTTP 400 insufficient credits"
        for text in (prcheck.render_pass(r), prcheck.render(r)):
            self.assert_checks_only(text, "HTTP 400 insufficient credits", "PASS")
        for text in (prcheck.render_pass(r), prcheck.render(r)):
            self.assertIn("HTTP 400 insufficient credits", text)
            self.assertIn("never read this diff", text)
            self.assertIn("not a full review", text)
            self.assertNotIn("everything below", text)
            self.assertNotIn("smoke test", text)
            self.assertNotIn("deterministic checks", text)

    def test_findings_report_is_only_the_callout(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", additions=3, deletions=1,
                   checks=[{"bucket": "pass"}],
                   findings=[prcheck.Finding("high", "a.py:1", "p", "f")])
        r.notes = ["code review: 1 source file(s)", "other reviewers: ok"]
        r.carried = [{"where": "a.py:1", "problem": "p", "status": "fixed", "reason": ""}]
        r.model_error = "the reply was not JSON"
        for text in (prcheck.render(r), prcheck.render_pass(r)):
            self.assert_checks_only(text, "the reply was not JSON", "NEEDS_REVISION")
        self.assertNotIn("a.py:1", prcheck.render(r))

    def test_block_report_still_reads_as_block(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", additions=3, deletions=1,
                   findings=[prcheck.Finding("blocker", "a.py:1", "p", "f")])
        r.model_error = "timeout"
        for text in (prcheck.render(r), prcheck.render_pass(r)):
            self.assert_checks_only(text, "timeout", "BLOCK")

    def test_stored_verdict_reads_the_hidden_marker_with_trailing_whitespace(self):
        for verdict in ("PASS", "NEEDS_REVISION", "BLOCK"):
            body = f"> callout\n\n<!-- sutest-bot verdict={verdict} -->\n\n"
            self.assertEqual(prcheck.stored_verdict(body), verdict)
            self.assertEqual(prcheck.stored_verdict(body.strip()), verdict)

    def test_inline_comments_are_suppressed_for_a_checks_only_report(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", findings=[prcheck.Finding("high", "a.py:1", "p", "f")])
        r.model_error = "timeout"
        self.assertEqual(prcheck.inline_comments(r, "o/r", "7"), [])

    def test_post_review_posts_only_the_callout_without_inline_comments(self):
        r = report(number=7, title="fix: x", changedFiles=1, baseRefName="main",
                   headRefName="fix/x", findings=[prcheck.Finding("high", "a.py:1", "p", "f")])
        r.model_error = "timeout"
        sent = {}

        def fake_post(path, payload):
            sent["path"] = path
            sent["payload"] = payload
            return True, "ok"

        with mock.patch.object(prcheck, "_gh_api_post", side_effect=fake_post), \
                mock.patch.object(prcheck, "viewer_login", return_value="bot"), \
                mock.patch.object(prcheck, "inline_comments",
                                  side_effect=AssertionError("should not build inline comments")):
            result = prcheck.post_review(r, "o/r", "7", "sha1")
        self.assertIn("0 inline comment(s)", result)
        self.assertNotIn("comments", sent["payload"])
        body = sent["payload"]["body"]
        self.assertTrue(body.startswith(self.CALLOUT.format(reason="timeout")))
        self.assertIn("<!-- sutest-bot verdict=NEEDS_REVISION -->", body)
        self.assertIn(prcheck.REVIEW_STAMP.format(sha="sha1"), body)
        self.assertFalse(r.findings[0].threaded)

    def test_model_error_note_sets_the_report_field(self):
        r = prcheck.Report({"number": 1, "title": "t"})
        with mock.patch.object(prcheck, "trim_diff", side_effect=lambda t, *a, **k: t), \
                mock.patch.object(prcheck, "referenced_files", return_value=""), \
                mock.patch.object(prcheck, "model_review",
                                  return_value=("", [], [],
                                                "model review unavailable: HTTP 400 insufficient credits")):
            prcheck.review_with_model(r, [], "o/r", "1", "head", "", [], "", "diff")
        self.assertEqual(r.model_error, "HTTP 400 insufficient credits")
        self.assertIn("HTTP 400 insufficient credits", prcheck.render(r))

    def test_diff_fetch_failure_sets_the_report_field(self):
        r = prcheck.Report({"number": 1, "title": "t"})
        with mock.patch.object(prcheck, "gh", side_effect=prcheck.GhError("gh pr diff failed")):
            prcheck.review_with_model(r, [], "o/r", "1", "head", "", [], "", "")
        self.assertEqual(r.model_error, "gh pr diff failed")

if __name__ == "__main__":
    unittest.main()
