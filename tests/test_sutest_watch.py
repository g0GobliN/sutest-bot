"""Tests for project registration in sutest-watch."""

import importlib.machinery
import importlib.util
import contextlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LOADER = importlib.machinery.SourceFileLoader(
    "sutestwatch", str(Path(__file__).resolve().parent.parent / "sutest-watch"))
SPEC = importlib.util.spec_from_loader("sutestwatch", LOADER)
watch = importlib.util.module_from_spec(SPEC)
sys.modules["sutestwatch"] = watch
LOADER.exec_module(watch)


@contextlib.contextmanager
def working_directory(path):
    previous = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True,
                   capture_output=True, text=True)


def checkout(root: Path, remote: str) -> Path:
    project = root / "project"
    project.mkdir()
    git(project, "init", "-q")
    git(project, "config", "user.email", "test@example.com")
    git(project, "config", "user.name", "Test")
    (project / "README.md").write_text("x\n", encoding="utf-8")
    git(project, "add", "README.md")
    git(project, "commit", "-qm", "init")
    git(project, "remote", "add", "origin", remote)
    return project


class RepoNames(unittest.TestCase):
    def test_https_and_ssh_forms(self):
        self.assertEqual(watch.repo_name("https://github.com/owner/name"), "owner/name")
        self.assertEqual(watch.repo_name("https://github.com/owner/name.git"), "owner/name")
        self.assertEqual(watch.repo_name("git@github.com:owner/name.git"), "owner/name")

    def test_a_non_repository_url_is_empty(self):
        self.assertEqual(watch.repo_name("https://example.test/not-a-repo"), "")


class ProjectRegistration(unittest.TestCase):
    def test_a_checkout_resolves_its_github_remote(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = checkout(Path(tmp), "git@github.com:owner/name.git")
            name, root = watch.project_repo(str(project))
            self.assertEqual(name, "owner/name")
            self.assertEqual(Path(root).resolve(), project.resolve())

    def test_a_nested_directory_resolves_to_the_checkout_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = checkout(Path(tmp), "https://github.com/owner/name")
            nested = project / "src" / "deep"
            nested.mkdir(parents=True)
            name, root = watch.project_repo(str(nested))
            self.assertEqual(name, "owner/name")
            self.assertEqual(Path(root).resolve(), project.resolve())

    def test_a_plain_name_is_not_a_folder(self):
        with tempfile.TemporaryDirectory() as tmp, working_directory(tmp):
            self.assertEqual(watch.project_repo("owner/name"), ("", ""))

    def test_a_path_like_argument_is_recognised(self):
        for value in ("/opt/example-project", "~/project", "./project", "../project"):
            self.assertTrue(watch.looks_like_path(value), value)
        self.assertFalse(watch.looks_like_path("owner/name"))

    def test_a_folder_without_a_github_remote_has_a_root_but_no_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = checkout(Path(tmp), "https://example.test/owner/name")
            name, root = watch.project_repo(str(project))
            self.assertEqual(name, "")
            self.assertEqual(Path(root).resolve(), project.resolve())

    def test_paused_file_round_trips_and_keeps_its_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paused"
            original = watch.PAUSED
            watch.PAUSED = path
            try:
                watch.write_paused(["owner/one", "owner/two"])
                self.assertEqual(watch.paused_repos(), ["owner/one", "owner/two"])
                self.assertIn("# repositories paused", path.read_text(encoding="utf-8"))
            finally:
                watch.PAUSED = original

    def test_watching_repos_excludes_paused_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            repos = Path(tmp) / "repos"
            paused = Path(tmp) / "paused"
            old_repos, old_paused = watch.REPOS, watch.PAUSED
            watch.REPOS, watch.PAUSED = repos, paused
            try:
                watch.write_repos(["owner/one", "owner/two"])
                watch.write_paused(["owner/two"])
                self.assertEqual(watch.watching_repos(), ["owner/one"])
            finally:
                watch.REPOS, watch.PAUSED = old_repos, old_paused

    def test_saving_an_empty_paused_list_does_not_create_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            paused = Path(tmp) / "paused"
            old = watch.PAUSED
            watch.PAUSED = paused
            try:
                watch.save_paused([])
                self.assertFalse(paused.exists())
                watch.write_paused(["owner/name"])
                watch.save_paused([])
                self.assertIn("# repositories paused", paused.read_text(encoding="utf-8"))
                self.assertNotIn("\nowner/name", paused.read_text(encoding="utf-8"))
            finally:
                watch.PAUSED = old


if __name__ == "__main__":
    unittest.main()
