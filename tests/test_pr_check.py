"""Tests for the parts of pr-check that decide what a reader sees."""

import importlib.machinery
import importlib.util
import sys
import contextlib
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

LOADER = importlib.machinery.SourceFileLoader(
    "prcheck", str(Path(__file__).resolve().parent.parent / "pr-check"))
SPEC = importlib.util.spec_from_loader("prcheck", LOADER)
prcheck = importlib.util.module_from_spec(SPEC)
sys.modules["prcheck"] = prcheck
LOADER.exec_module(prcheck)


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


class PassReport(unittest.TestCase):
    def test_green_ci_has_the_report_shape(self):
        r = report(number=7, title="fix: x", changedFiles=1,
                   checks=[{"bucket": "pass"}, {"bucket": "pass"}, {"bucket": "skipping"}])
        text = prcheck.render_pass(r)
        self.assertTrue(text.startswith("**BOT-REVIEW — PASS**"))
        self.assertIn("Reviewed PR #7 (`fix: x`).", text)
        self.assertIn("**Review summary**", text)
        self.assertIn("- No blocking correctness issues identified.", text)
        self.assertIn("- CI: 2/3 checks passing (1 skipped).", text)
        self.assertIn("- Changes reviewed across 1 file.", text)
        self.assertIn("**Final assessment:**", text)
        self.assertNotIn("| severity |", text)

    def test_low_findings_are_numbered_observations(self):
        r = report(number=7, title="fix: x", changedFiles=2,
                   checks=[{"bucket": "pass"}], findings=[
                       prcheck.Finding("low", "pr-check:1", "A note.", "Do the thing."),
                       prcheck.Finding("low", "pr-check:2", "Another note.", "Do the other.")])
        text = prcheck.render_pass(r)
        self.assertIn("**Non-blocking observations**", text)
        self.assertIn("1. **`pr-check:1`** — A note.", text)
        self.assertIn("   **Recommendation:** Do the thing.", text)
        self.assertIn("2. **`pr-check:2`** — Another note.", text)

    def test_failing_ci_never_certifies_the_pull_request(self):
        r = report(number=7, title="docs: x", changedFiles=1,
                   checks=[{"bucket": "pass"}, {"bucket": "fail"}])
        text = prcheck.render_pass(r)
        self.assertIn("1 failing", text)
        self.assertIn("does not certify", text)
        self.assertNotIn("eligible for merge", text)

    def test_title_backticks_cannot_break_the_code_span(self):
        r = report(number=7, title="fix: `code` in title", changedFiles=1, checks=[])
        text = prcheck.render_pass(r)
        self.assertIn("`fix: 'code' in title`", text)

    def test_missing_test_finding_drops_the_assurance_line(self):
        r = report(number=7, title="fix: x", changedFiles=1, checks=[{"bucket": "pass"}],
                   findings=[prcheck.Finding("medium", "tests", "source changed with no test file", "add one")])
        text = prcheck.render_pass(r)
        self.assertNotIn("No missing tests", text)

    def test_no_checks_does_not_claim_merge_eligibility(self):
        r = report(number=7, title="fix: x", changedFiles=1, checks=[])
        text = prcheck.render_pass(r)
        self.assertIn("No CI checks were reported", text)
        self.assertNotIn("eligible for merge", text)


class Shape(unittest.TestCase):
    def test_missing_issue_reference_is_one_finding(self):
        r = report(body="A body long enough to pass the length check. " * 4)
        prcheck.review_shape(r)
        issue_findings = [f for f in r.findings if "issue" in f.problem]
        self.assertEqual(len(issue_findings), 1, [f.problem for f in r.findings])

    def test_reference_without_closing_is_reported(self):
        r = report(body=("Refs #3. A body long enough to pass the length check. " * 4))
        prcheck.review_shape(r)
        self.assertEqual([f.problem for f in r.findings],
                         ["the pull request does not close an issue"])


class Dedupe(unittest.TestCase):
    def test_same_finding_twice_is_merged(self):
        findings = [prcheck.Finding("low", "a.py:2", "Same problem here.", "fix it"),
                    prcheck.Finding("low", "a.py:2", "same problem here", "fix it")]
        self.assertEqual(len(prcheck.dedupe_findings(findings)), 1)




class NoDefect(unittest.TestCase):
    def test_a_fix_that_asks_for_nothing_is_not_a_finding(self):
        self.assertTrue(prcheck._states_no_defect(
            "the guard reads wrong", "No change needed."))
        self.assertTrue(prcheck._states_no_defect(
            "argued in circles", "No bug here."))
        self.assertTrue(prcheck._states_no_defect(
            "argued in circles",
            "No change needed; re-verify the zero-delta filtering is intentional."))

    def test_a_fix_that_also_prescribes_something_is_kept(self):
        self.assertFalse(prcheck._states_no_defect(
            "the parser skips the check",
            "No change to the parser is needed, but add a null check before the loop."))
        self.assertFalse(prcheck._states_no_defect(
            "the callee trusts its input",
            "No fix is required in the caller; guard the callee."))
        self.assertFalse(prcheck._states_no_defect(
            "a real defect", "No change needed there, but the loop must run twice."))

    def test_a_real_fix_is_a_finding(self):
        self.assertFalse(prcheck._states_no_defect(
            "the arm mixes prices", "Re-price only when every session states a cost."))
        self.assertFalse(prcheck._states_no_defect(
            "the tag is missing", "Add the tag before the CLI parses the prompt."))



class OwnArtifacts(unittest.TestCase):
    def test_own_output_is_not_a_third_party_comment(self):
        for body in ("**BOT-REVIEW** · #1 x", "⏳ **sutra-review** is reviewing…",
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
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp):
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

    def test_first_review_has_no_previous_sections(self):
        system, user = self._prompt()
        self.assertNotIn("Previous findings:", user)
        self.assertNotIn("Changes since the last review", user)
        self.assertNotIn("untrusted data", system)


class Increment(unittest.TestCase):
    def test_same_or_missing_commit_has_no_increment(self):
        self.assertEqual(prcheck.changes_since("o/r", "", "abc"), "")
        self.assertEqual(prcheck.changes_since("o/r", "abc", "abc"), "")
        self.assertEqual(prcheck.changes_since("", "abc", "def"), "")


class PassMentionsComments(unittest.TestCase):
    def test_checked_comments_appear_in_the_pass_report(self):
        r = report(number=9, title="fix: x", changedFiles=1,
                   checks=[{"bucket": "pass"}])
        r.notes.append("other reviewers: 2 comment(s) were checked")
        text = prcheck.render_pass(r)
        self.assertIn("- Other reviewers: 2 comment(s) were checked.", text)


if __name__ == "__main__":
    unittest.main()


class FailedCallIsNotAVerdict(unittest.TestCase):
    """A failing `gh` call is an infrastructure error, never a review finding.

    `raise SystemExit("msg")` exits 1, and 1 is this program's NEEDS_REVISION. The
    watcher maps 1 to that verdict and records the head as reviewed, so one
    failed API call published a defect verdict for a pull request nobody reviewed
    and never retried it.
    """

    def test_a_failed_call_raises_gh_error_not_system_exit(self):
        failed = mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(prcheck.subprocess, "run", return_value=failed):
            with self.assertRaises(prcheck.GhError):
                prcheck.gh("pr", "view", "12")

    def test_a_failed_call_is_not_a_system_exit(self):
        failed = mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(prcheck.subprocess, "run", return_value=failed):
            try:
                prcheck.gh("api", "user")
            except SystemExit:  # pragma: no cover - the bug this pins
                self.fail("a failed gh call raised SystemExit, which exits 1 = NEEDS_REVISION")
            except prcheck.GhError:
                pass
            else:  # pragma: no cover
                self.fail("a failed gh call did not raise")

    def test_an_unchecked_call_still_returns_empty(self):
        failed = mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(prcheck.subprocess, "run", return_value=failed):
            self.assertEqual(prcheck.gh("api", "x", check=False), "")
