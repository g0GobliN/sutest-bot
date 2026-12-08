# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

The review-engine entries below landed in #17; this branch adds the public
project files and automation.

### Distribution and identity

- Published to PyPI as `sutest-bot`, so the install is `python -m pip install
  sutest-bot`; the wheel carries the three console commands and the scripts they
  run.
- The SUTRA-family brand mark lives in `assets/logo/` — a field logo, a
  transparent mark and a 96px raster — and the README is reorganised around it.

### Provider and workspace

- `~/.config/sutest-bot/config.json` now holds the provider interface, base URL,
  model, key source and workspace roots; no secret is stored there.
- OpenAI-compatible and Anthropic-compatible adapters with normalized
  authentication, model, endpoint, rate-limit, timeout and malformed-response
  errors. CommandCode remains the default for an installation with no config.
- `sutest-bot setup` configures a preset or custom endpoint, the model, the key
  source and the workspace roots (home by default), and can test the API.
- `sutest-bot config provider|workspace|show` changes settings without editing
  files; `doctor` validates the provider and workspace and `--test-api` checks
  connectivity.
- The watcher discovers repositories recursively under the configured roots,
  handles worktrees and `.git` files, validates GitHub hosts, deduplicates
  remotes, skips generated directories, caches discovery for five minutes, and
  keeps a quiet repository with an open pull request in the rotation.
- Automatic discovery only watches repositories the authenticated account can
  push to; pinned repositories bypass the check.
- `workspace.owners` is required for automatic discovery; with no owner,
  discovery stays off. `sutest-bot config workspace owners <owner,...>` sets it,
  and setup asks for it (default: the authenticated account).
- Locking is portable: `fcntl` on POSIX, `msvcrt` on native Windows.

### Added

- Public project documentation: security policy, contribution guide, code of
  conduct, support guide, issue and pull-request templates.
- CI on Python 3.9 through 3.13, a release workflow that attaches a source
  archive to a tag, and Dependabot for GitHub Actions.
- A deterministic check for `verify=False` on `requests`/`httpx` calls.
- `sutest-bot doctor` with `--check` and `--fix`: runtime, GitHub CLI and
  authentication, model key presence, state/repos/lock permissions, state
  validity, lock ownership, watcher service and disk space, with exit codes
  0/1/2 for clear/warning/failure.
- `sutest-watch add|remove|pause|resume` accept a project folder as well as
  `owner/name`; a folder is resolved to its checkout root and GitHub remote.
- `sutest-bot setup`: checks `gh` and the model key, registers project folders,
  and installs/starts the watcher unit with `--service`. `--yes` skips prompts,
  `--dry-run` validates without writing, `--no-service` skips the unit. An
  existing unit is never overwritten and the API key is never printed or stored.
- `pyproject.toml` and `MANIFEST.in`: `pip install .` installs the three
  commands and `python -m build` produces an sdist/wheel with the tests and
  public documents.
- `sutest-tui`: a read-only terminal dashboard with Dashboard, Projects,
  Reviews, Issues, Activity, Settings and Doctor panels, keyboard navigation,
  and a `--plain` mode for pipes. It writes nothing.

### Changed

- A round may report up to 12 findings (was 8); the inline thread cap stays at 6.
- `python3 tests/test_sutest_bot.py` now runs every test class.

### Fixed

- A cancelled CI check is a note with a rerun hint, not a blocker: the job never
  decided anything about the code and has no failure log.
- An empty check rollup is no longer a high finding. Checks register late and
  path filters can leave a pull request with none; the report asks whether the
  repository defines a workflow and reports a low advisory only when it does
  not.
- A cancellation is no longer counted as a failure in the report or the model
  prompt.

## Pre-changelog (before 2026-12-07)

The state this changelog starts from, recorded rather than dated as a release:

- Pull-request review with deterministic checks, an optional model pass, one
  report per head commit, and a `bot-review` commit status.
- Issue triage with one role label, one type and one area.
- `sutest-watch` polling for repositories with recent activity.
- Migration from the pre-rename `pr-reviewer` state, log, lock and report
  stamps.
