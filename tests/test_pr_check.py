"""Tests for the parts of pr-check that decide what a reader sees."""

import importlib.machinery
import importlib.util
import sys
import unittest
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




class CancelledCheck(unittest.TestCase):
    def test_a_cancelled_check_is_not_a_blocker(self):
        r = report(number=9, title="x", changedFiles=1,
                   checks=[{"name": "macos", "bucket": "cancel", "state": "cancelled",
                            "link": "https://example/runs/1/job/2"}])
        prcheck.check_ci(r)
        self.assertNotEqual(r.verdict(), "BLOCK")
        notes = " ".join(r.notes)
        self.assertIn("cancelled before it finished", notes)
        self.assertIn("gh run rerun", notes)

    def test_a_failed_check_is_still_a_blocker(self):
        r = report(number=9, title="x", changedFiles=1,
                   checks=[{"name": "tests", "bucket": "fail", "state": "failure",
                            "link": "https://example/runs/1/job/2"}])
        prcheck.check_ci(r)
        self.assertEqual(r.verdict(), "BLOCK")


class PreviousRound(unittest.TestCase):
    def test_a_fixed_finding_is_counted_not_quoted(self):
        r = report(number=4, title="x", changedFiles=1)
        r.add("medium", "core.py:3", "a real gap", "close it")
        r.carried = [
            {"severity": "high", "where": "core.py:1", "problem": "the rule name is unmeasured",
             "fix": "use the reason name", "status": "fixed", "reason": "now matches"},
            {"severity": "low", "where": "core.py:2", "problem": "the reuse baseline differs",
             "fix": "document it", "status": "still present"},
        ]
        body = prcheck.render(r)
        self.assertIn("1 of 2 fixed", body)
        self.assertNotIn("the rule name is unmeasured", body)
        self.assertIn("the reuse baseline differs", body)



class CarriedFinding(unittest.TestCase):
    TEXTS = {"tests/test_x.py": "def test_a():\n    pass\n\n"
                               "if __name__ == \"__main__\":\n    unittest.main()\n"}

    def test_a_quoted_line_that_is_there_keeps_it_open_and_verified(self):
        item = {"where": "tests/test_x.py:3", "problem": "x", "fix": "y"}
        answer = {"status": "not_fixed", "reason": "still there",
                  "quote": "if __name__ == \"__main__\":"}
        is_open, _, verified, _ = prcheck.carried_is_open(answer, item, self.TEXTS)
        self.assertTrue(is_open)
        self.assertTrue(verified)

    def test_indentation_does_not_hide_the_quote(self):
        item = {"where": "tests/test_x.py:3", "problem": "x", "fix": "y"}
        answer = {"status": "not_fixed",
                  "quote": "if __name__ == \"__main__\":   unittest.main()"}
        _, _, verified, _ = prcheck.carried_is_open(answer, item, self.TEXTS)
        self.assertTrue(verified)

    def test_a_quote_that_is_gone_leaves_it_open_but_unverified(self):
        item = {"where": "tests/test_x.py:3", "problem": "x", "fix": "y"}
        answer = {"status": "not_fixed", "reason": "still there",
                  "quote": "class New\n    pass"}
        is_open, why, verified, explicit = prcheck.carried_is_open(
            answer, item, self.TEXTS)
        self.assertTrue(is_open)
        self.assertFalse(verified)
        self.assertTrue(explicit)
        self.assertIn("unverified", why)

    def test_an_unanswered_finding_is_not_demoted(self):
        item = {"where": "tests/test_x.py:3", "problem": "x", "fix": "y"}
        is_open, why, verified, explicit = prcheck.carried_is_open({}, item, self.TEXTS)
        self.assertTrue(is_open)
        self.assertFalse(verified)
        self.assertFalse(explicit)
        self.assertIn("unanswered", why)

    def test_a_fixed_verdict_closes_it(self):
        item = {"where": "tests/test_x.py:3", "problem": "x", "fix": "y"}
        is_open, _, _, _ = prcheck.carried_is_open({"status": "fixed", "reason": "done"},
                                                   item, self.TEXTS)
        self.assertFalse(is_open)


class CitedFiles(unittest.TestCase):
    def test_a_long_file_is_cut_with_a_marker(self, tmp_path=None):
        import tempfile
        handle = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False)
        handle.write("x = 1\n" * 50)
        handle.close()
        path = handle.name
        try:
            texts = prcheck.current_files(
                [{"where": f"{path}:1", "problem": "p", "fix": "f"}], limit=20)
            text = texts[path]
            self.assertIn("x = 1", text)
            self.assertIn("longer than 20 characters", text)
        finally:
            import os
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
