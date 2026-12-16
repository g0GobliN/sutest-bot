# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.12] - 2026-12-16

### Changed

- Reviews now lead with a verdict heading and a compact summary line, followed by
  colored severity cells in the findings table (`⛔ blocker`, `🔴 high`,
  `🟡 medium`, `🔵 low`).
- Checks and notes are folded into a details block, the previous round stays
  visible, and passing reviews use a plain message with a random opener, a short
  summary paragraph, and a reviewed-commit footer.
- Deterministic findings explain their context and impact like model findings.

## [0.1.11] - 2026-12-16

### Changed

- Deterministic findings now explain context and impact like model findings,
  naming the enclosing function and the caught exception or call where known, so
  a check row says why the problem matters instead of only what matched.
- Finding table cells escape pipes and newlines so a finding containing `|` stays
  valid markdown and parses back correctly when a previous report is read.

Severity and verdict logic are unchanged.

## [0.1.10] - 2026-12-16

### Fixed

- A key saved for the current provider from the dashboard now takes precedence
  over a stale environment variable with the same name, so manual doctor and
  CLI runs use the saved key. The environment variable is still used when no
  provider-bound key is saved.

## [0.1.9] - 2026-12-16

### Fixed

- OpenCode Zen/Go requests send `reasoning_effort: "off"` by default so
  reasoning models (such as `deepseek-v4.1-flash`) return the actual answer
  instead of spending the whole token budget on internal reasoning and
  returning empty content.
- Empty model content is no longer substituted with `reasoning_content`; a
  cut-off reply now reports the finish reason and token count clearly instead
  of failing as "the reply was not JSON".
- Review and issue-triage completion budgets raised (review 2400 -> 8000,
  triage 1200 -> 4000).

## [0.1.8] - 2026-12-16

### Fixed

- OpenCode Go/Zen providers now send the required `x-opencode-session` header
  automatically, so requests stop failing with HTTP 400 MissingSessionID.
- The OpenCode Go provider preset now defaults to the valid model id
  `deepseek-v4.1-flash`.
- An empty model for a non-CommandCode provider no longer silently falls back to
  CommandCode's legacy model id; it reports "no model configured" instead.

## [0.1.7] - 2026-12-16

### Added

- Settings panel Provider, Interface and Model are selectable lists. Provider presets cover
  CommandCode, OpenCode Zen, OpenCode Go, OpenAI, Anthropic, DeepSeek, Groq and OpenRouter,
  plus custom endpoints; choosing a provider rewrites the endpoint, interface and API-key
  environment variable and asks for that provider's API key. Settings shows a warning until
  a key belonging to the current provider is set, and the reviewer ignores a shared key file
  owned by another provider (`key_provider`). The Model list is fetched from the endpoint's
  `/models` route and can be filtered, with manual typing as a fallback. The endpoint display
  includes the full base URL.

### Changed

- The commit status and every posted report are named `sutest-bot`. The status context was
  `bot-review`, so the check beside a commit and the first line of each review comment now
  carry the project's own name. Reports and statuses written under the old name are still
  recognised, so upgrading does not re-review a commit the tool already answered.
- When the model request fails, the posted review is a single checks-only notice (the model
  called in sick, the reason, and that the diff was never read and the report is not a full
  review). Inline comments are skipped for that report, and the verdict is kept in a hidden
  marker so reruns republish the correct commit status.

### Fixed

- Arrow keys no longer quit `sutest-tui` on Linux and other POSIX systems: keys are read
  from the terminal descriptor instead of buffered stdin, so an escape sequence is parsed
  whole.

## [0.1.6] - 2026-12-08

### Fixed

- The dashboard no longer prints your account name. Every path in the Settings panel is
  shown with the home directory as `~` (`~/.config/sutest-bot/config.json`,
  `~\AppData\Local\sutest-bot\state.json`), so a screen — or a screenshot of one — can be
  pasted into a bug report without carrying whose machine it came from.
- The README screenshots were regenerated from demo data: the first set showed a real
  Windows user name and a real GitHub handle in the frame, and both were published on
  the project page and inside the source archive.

## [0.1.5] - 2026-12-08

### Changed

- The dashboard wears the SUTRA mark. The frame is painted in the mark's own
  three colours — the deep indigo field, parchment for the text and brass for the seal,
  the name and whatever is selected — with the eye's seal in the header beside the name
  and `sutra alive` on the right. A console that reports 24-bit colour gets the exact
  values; everything else gets the nearest 256-colour three; `NO_COLOR` gets none of it.
  The selection mark in a list is the only brass in the body, so it reads at a glance
  without a grey reverse-video block. Width and layout are unchanged: every painted
  line is still exactly the window's width.
- The README shows the screen instead of describing it: `assets/screenshot/` holds real
  pictures of the dashboard and the Settings panel, rendered from the dashboard's own
  output with its own colours, and PyPI shows the same images. The selection marker is
  now `▸` and the header seal a plain `●`, both of which every console font has; the
  fancier glyphs rendered as empty boxes in Consolas.

## [0.1.4] - 2026-12-08

### Changed

- `sutest-tui` is a real dashboard on every platform. Windows Python ships no curses
  module, so the interactive screen was unavailable there and the command fell back to
  a wall of text. The screen is now drawn with ANSI escapes and keys are read with
  msvcrt on Windows and termios elsewhere, so Linux and Windows show the same frame:
  a bordered layout, a panel list that marks where you are, a status line (gh, model
  key, owners, pinned and paused counts) and a footer of keys that never pushes the
  frame off the window. Panels gained Help and a live Doctor, and the dashboard can act:
  run a watcher pass, run the doctor, add a project, pause, resume or remove the selected
  one, and hand over to `sutest-bot setup`. Those writes go through `sutest-watch`, so
  the files written are the ones the watcher reads.
- Settings are editable in the dashboard instead of read-only. The Settings panel walks
  its fields with the arrows, Enter opens the one under the cursor with its current value
  filled in, and Enter saves it to the same config the reviewer reads; a value the reviewer
  cannot use is refused with the reason and nothing is written. The API key is typed blind
  and stored in the key file (mode 600), never in the config.

### Added

- `sutest-bot setup` offers to install the GitHub CLI when it is missing: it asks first,
  then uses `winget` (Windows), `brew` (macOS) or the system package manager (Linux), and
  re-checks the result so the wizard carries on instead of printing "install it from
  cli.github.com". A privileged command is only run when it needs no password; otherwise
  the exact line to paste is printed. `--install-gh` does the same without asking.
- All three commands now find `gh` where an installer just put it
  (`C:\Program Files\GitHub CLI\gh.exe`, `/opt/homebrew/bin`, `/usr/local/bin`, `/usr/bin`)
  when the PATH this process inherited has not caught up, so a fresh install works
  without reopening the shell.

## [0.1.3] - 2026-12-08

### Fixed

- Windows: `sutest-bot setup` offered to install the watcher *service* and planned a
  systemd unit in `~/.config/systemd/user`, which nothing on Windows reads. Setup now
  says there is no user service on Windows and what to do instead — keep
  `sutest-watch` running in a terminal, or add it to Task Scheduler at logon. The
  dashboard's service panel and `sutest-bot doctor` say the same rather than reporting
  a missing install.
- Windows: all three commands switched the console to UTF-8 and never switched it back.
  The code page belongs to the console, not to the process, so the shell handed control
  afterwards could repaint its prompt over the last lines on screen. The code page is
  now changed only when it is not already UTF-8, and restored when the process ends.
- `setup --dry-run` said "would" twice: `Service: would — would write …`.

## [0.1.2] - 2026-12-08

### Fixed

- Windows: the installed commands returned success whatever the review said. Windows
  cannot replace a process image, so `os.execv` started the script separately and the
  wrapper exited 0 immediately; the verdict is in the exit code (0 PASS, 1
  NEEDS_REVISION, 2 BLOCK, 4 ERROR), and the watcher reads it, so on Windows every
  review looked like a pass. The wrapper now waits for the script and exits with its
  code.

### Changed

- This release also carries the review-engine work merged from `main` after 0.1.1 was
  cut: manifest context is matched by basename, both quote styles, the increment call
  reports its own failure, and a diff without a manifest asks for no context.

## [0.1.1] - 2026-12-08

### Fixed

- Windows: the watcher and the dashboard died with `UnicodeEncodeError` printing their
  own lines, because a cp932 console cannot encode the em dashes those lines contain.
  All three commands now ask the console for UTF-8 and replace anything it still cannot
  render; the log file stays UTF-8, so the record is exact.
- Windows: the dashboard reported no key while a key file existed — the POSIX mode
  check rejects every Windows file, which has no group or other bits. It now applies
  the same platform rule the reviewer already used.
- `sutest-tui` crashed on import on every Windows Python, which ships no `_curses`
  module. It now prints the panels as text and says why the interactive dashboard is
  unavailable.
- `sutest-bot` with no arguments ran a review and failed with `[WinError 2]` when `gh`
  was missing. It now prints the ways to start, and a missing `gh` is named with the
  install link instead of a raw `FileNotFoundError`.

### Added

- A `windows-latest` CI job (Python 3.9, 3.11 and 3.13) runs the suite and the three
  commands, so the Windows branches are exercised rather than assumed.

### Changed

- README: install, then `sutest-bot setup`, then usage. The three commands are named at
  install time, the dashboard included, and the install-from-a-checkout instructions
  moved to Contributing.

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
