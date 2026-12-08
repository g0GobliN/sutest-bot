"""Tests for project registration in sutest-watch."""

import importlib.machinery
import importlib.util
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock as mock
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


class Discovery(unittest.TestCase):
    def repo(self, root: Path, name: str, remote: str, old: bool = False) -> Path:
        project = root / name
        project.mkdir(parents=True)
        git(project, "init", "-q")
        git(project, "config", "user.email", "test@example.com")
        git(project, "config", "user.name", "Test")
        (project / "README.md").write_text("x\n", encoding="utf-8")
        git(project, "add", "README.md")
        env = dict(os.environ)
        if old:
            stamp = "2000-01-01T00:00:00"
            env.update({"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
        subprocess.run(["git", "-C", str(project), "commit", "-qm", "init"],
                       check=True, capture_output=True, text=True, env=env)
        git(project, "remote", "add", "origin", remote)
        return project

    def test_nested_repositories_are_found_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.repo(root, "project-a", "git@github.com:owner/a.git")
            self.repo(root, "work/app", "https://github.com/owner/b.git")
            self.repo(root, "work/tools/dup", "https://github.com/owner/a.git")
            names = {name for name, _ in watch.discover_repos([root])}
        self.assertEqual(names, {"owner/a", "owner/b"})

    def test_an_excluded_directory_is_not_walked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.repo(root, "node_modules/ignored", "https://github.com/owner/hidden.git")
            self.repo(root, "real", "https://github.com/owner/real.git")
            names = {name for name, _ in watch.discover_repos([root])}
        self.assertEqual(names, {"owner/real"})

    def test_a_host_that_merely_contains_github_is_rejected(self):
        self.assertEqual(watch.repo_name("https://evil.test/github.com/owner/name"), "")
        self.assertEqual(watch.repo_name("https://github.com/owner/name"), "owner/name")
        self.assertEqual(watch.repo_name("ssh://git@github.com/owner/name.git"), "owner/name")

    def test_a_worktree_git_file_is_a_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = self.repo(root, "base", "git@github.com:owner/wt.git")
            worktree = root / "worktree"
            git(base, "worktree", "add", str(worktree), "-b", "wt")
            self.assertTrue(watch.is_checkout(worktree))
            names = {name for name, _ in watch.discover_repos([root])}
        self.assertIn("owner/wt", names)

    def test_a_hidden_project_directory_is_still_discovered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.repo(root, ".hidden/project", "https://github.com/owner/hidden.git")
            names = {name for name, _ in watch.discover_repos([root])}
        self.assertEqual(names, {"owner/hidden"})

    def test_uncommitted_tracked_work_is_recent_activity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = self.repo(root, "old", "https://github.com/owner/old.git", old=True)
            self.assertFalse(watch.work_is_recent(old, time.time() - 3600))
            (old / "README.md").write_text("changed\n", encoding="utf-8")
            self.assertTrue(watch.work_is_recent(old, time.time() - 3600))

    def test_recent_commits_are_active_and_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.repo(root, "now", "https://github.com/owner/now.git")
            old_cache = watch.DISCOVERY_CACHE
            watch.DISCOVERY_CACHE = root / "cache.json"
            try:
                with mock.patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("SUTEST_NO_DISCOVERY_CACHE", None)
                    self.assertEqual(watch.discover_active(1, [root]), ["owner/now"])
                    self.assertTrue(watch.DISCOVERY_CACHE.exists())
            finally:
                watch.DISCOVERY_CACHE = old_cache


class Lifecycle(unittest.TestCase):
    def run_pass(self, state, pulls, *, review=None):
        with mock.patch.object(watch, "active_repos", return_value=[]), \
                mock.patch.object(watch, "discover_active", return_value=[]), \
                mock.patch.object(watch, "paused_repos", return_value=[]), \
                mock.patch.object(watch, "workspace_config",
                                  return_value={"owners": ["owner", "maybe", "upstream"],
                                                "require_push": True}), \
                mock.patch.object(watch, "can_review", return_value=True), \
                mock.patch.object(watch, "open_pulls", return_value=pulls), \
                mock.patch.object(watch, "save_state"), \
                mock.patch.object(watch, "review", side_effect=review or (lambda *a: "PASS")) as called:
            watch.pass_once(state, dry_run=False, limit=5, bots=False, hours=24,
                            auto=True, issues=False)
        return called

    def test_a_quiet_repository_with_an_open_pull_is_still_polled(self):
        state = {"owner/one#1": "old"}
        called = self.run_pass(state, [{"number": 1, "headRefOid": "new"}])
        self.assertTrue(called.called)
        self.assertEqual(state["owner/one#1"], "new")

    def test_a_repository_with_no_open_pull_is_forgotten(self):
        state = {"owner/one#1": "old"}
        called = self.run_pass(state, [])
        self.assertFalse(called.called)
        self.assertEqual(state, {})

    def test_an_unchanged_head_is_not_reviewed_again(self):
        state = {"owner/one#1": "same"}
        called = self.run_pass(state, [{"number": 1, "headRefOid": "same"}])
        self.assertFalse(called.called)

    def test_an_unreadable_pull_list_keeps_the_repository(self):
        state = {"owner/one#1": "old"}
        called = self.run_pass(state, None)
        self.assertFalse(called.called)
        self.assertEqual(state["owner/one#1"], "old")

    def test_repeated_unreadable_pulls_eventually_drop_the_repository(self):
        watch._pull_failures.clear()
        self.addCleanup(watch._pull_failures.clear)
        state = {"owner/one#1": "old"}
        for _ in range(watch.FAIL_AFTER):
            self.run_pass(state, None)
        self.assertEqual(state, {})

    def test_a_remembered_repo_under_a_removed_owner_is_forgotten(self):
        state = {"gone/repo#1": "old"}
        with mock.patch.object(watch, "active_repos", return_value=[]), \
                mock.patch.object(watch, "paused_repos", return_value=[]), \
                mock.patch.object(watch, "workspace_config",
                                  return_value={"owners": ["owner"], "require_push": True}), \
                mock.patch.object(watch, "open_pulls") as pulls, \
                mock.patch.object(watch, "save_state"):
            watch.pass_once(state, dry_run=False, limit=5, bots=False, hours=24,
                            auto=False, issues=False)
        self.assertFalse(pulls.called)

    def test_auto_discovery_is_off_without_an_owner(self):
        state = {}
        with mock.patch.object(watch, "active_repos", return_value=[]), \
                mock.patch.object(watch, "discover_active", return_value=["any/repo"]) as found, \
                mock.patch.object(watch, "paused_repos", return_value=[]), \
                mock.patch.object(watch, "workspace_config",
                                  return_value={"owners": [], "require_push": True}), \
                mock.patch.object(watch, "open_pulls") as pulls, \
                mock.patch.object(watch, "save_state"):
            watch.pass_once(state, dry_run=False, limit=5, bots=False, hours=24,
                            auto=True, issues=False)
        self.assertFalse(found.called)
        self.assertFalse(pulls.called)

    def test_an_auto_discovered_repo_without_push_access_is_skipped(self):
        state = {}
        with mock.patch.object(watch, "active_repos", return_value=[]), \
                mock.patch.object(watch, "discover_active", return_value=["upstream/repo"]), \
                mock.patch.object(watch, "paused_repos", return_value=[]), \
                mock.patch.object(watch, "workspace_config",
                                  return_value={"owners": ["upstream"], "require_push": True}), \
                mock.patch.object(watch, "can_review", return_value=False), \
                mock.patch.object(watch, "open_pulls") as pulls, \
                mock.patch.object(watch, "save_state"):
            watch.pass_once(state, dry_run=False, limit=5, bots=False, hours=24,
                            auto=True, issues=False)
        self.assertFalse(pulls.called)

    def test_a_pinned_repo_bypasses_the_push_check(self):
        state = {}
        with mock.patch.object(watch, "active_repos", return_value=["upstream/repo"]), \
                mock.patch.object(watch, "discover_active", return_value=[]), \
                mock.patch.object(watch, "paused_repos", return_value=[]), \
                mock.patch.object(watch, "workspace_config",
                                  return_value={"owners": [], "require_push": True}), \
                mock.patch.object(watch, "can_review", return_value=False), \
                mock.patch.object(watch, "open_pulls", return_value=[]) as pulls, \
                mock.patch.object(watch, "save_state"):
            watch.pass_once(state, dry_run=False, limit=5, bots=False, hours=24,
                            auto=False, issues=False)
        self.assertTrue(pulls.called)

    def test_an_undecidable_push_check_keeps_the_repository(self):
        state = {}
        with mock.patch.object(watch, "active_repos", return_value=[]), \
                mock.patch.object(watch, "discover_active", return_value=["maybe/repo"]), \
                mock.patch.object(watch, "paused_repos", return_value=[]), \
                mock.patch.object(watch, "workspace_config",
                                  return_value={"owners": ["maybe"], "require_push": True}), \
                mock.patch.object(watch, "can_review", return_value=None), \
                mock.patch.object(watch, "open_pulls", return_value=[]) as pulls, \
                mock.patch.object(watch, "save_state"):
            watch.pass_once(state, dry_run=False, limit=5, bots=False, hours=24,
                            auto=True, issues=False)
        self.assertTrue(pulls.called)

    def test_an_empty_gh_answer_is_unknown_not_denied(self):
        watch._push_access.clear()
        self.addCleanup(watch._push_access.clear)
        with mock.patch.object(watch, "gh", return_value=""):
            self.assertIsNone(watch.can_review("owner/name"))
        self.assertNotIn("owner/name", watch._push_access)

    def test_an_owner_outside_the_allowlist_is_skipped(self):
        state = {}
        with mock.patch.object(watch, "active_repos", return_value=[]), \
                mock.patch.object(watch, "discover_active", return_value=["other/repo"]), \
                mock.patch.object(watch, "paused_repos", return_value=[]), \
                mock.patch.object(watch, "workspace_config",
                                  return_value={"owners": ["g0goblin"], "require_push": False}), \
                mock.patch.object(watch, "open_pulls") as pulls, \
                mock.patch.object(watch, "save_state"):
            watch.pass_once(state, dry_run=False, limit=5, bots=False, hours=24,
                            auto=True, issues=False)
        self.assertFalse(pulls.called)

    def test_an_owner_inside_the_allowlist_is_kept(self):
        state = {}
        with mock.patch.object(watch, "active_repos", return_value=[]), \
                mock.patch.object(watch, "discover_active", return_value=["g0goblin/repo"]), \
                mock.patch.object(watch, "paused_repos", return_value=[]), \
                mock.patch.object(watch, "workspace_config",
                                  return_value={"owners": ["g0goblin"], "require_push": False}), \
                mock.patch.object(watch, "open_pulls", return_value=[]) as pulls, \
                mock.patch.object(watch, "save_state"):
            watch.pass_once(state, dry_run=False, limit=5, bots=False, hours=24,
                            auto=True, issues=False)
        self.assertTrue(pulls.called)


class ConsoleEncoding(unittest.TestCase):
    """A console that cannot encode the log line must not kill the watcher."""

    def test_an_em_dash_does_not_raise_on_a_cp932_console(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "reviewer.log"
            narrow = io.TextIOWrapper(io.BytesIO(), encoding="cp932", errors="strict")
            with mock.patch.object(sys, "stdout", narrow), \
                    mock.patch.object(watch, "LOG", log):
                watch.log("no repository has a commit in the last 24h — nothing to watch")
            self.assertIn("—", log.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
