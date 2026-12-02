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


class PassParagraph(unittest.TestCase):
    def test_green_ci_is_one_paragraph(self):
        r = report(number=7, title="fix: x", changedFiles=1,
                   checks=[{"bucket": "pass"}, {"bucket": "pass"}, {"bucket": "skipping"}])
        text = prcheck.render_pass(r)
        self.assertIn("all good to go", text)
        self.assertIn("CI is green (2 passing, 1 skipped)", text)
        self.assertNotIn("| severity |", text)
        self.assertNotIn("\n", text)

    def test_unexplained_failure_is_not_called_unrelated(self):
        r = report(number=7, title="docs: x", changedFiles=1,
                   checks=[{"bucket": "pass"}, {"bucket": "fail"}])
        text = prcheck.render_pass(r)
        self.assertIn("nothing in this diff explains them", text)
        self.assertNotIn("does not touch", text)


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


if __name__ == "__main__":
    unittest.main()
