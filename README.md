<p align="center">
  <img src="https://raw.githubusercontent.com/g0GobliN/sutest-bot/main/assets/logo/sutest-bot.png" width="180" alt="sutest-bot — an engraved stone seal with a carved eye and one verdict bar, cream on navy.">
</p>

<h1 align="center">SUTEST BOT</h1>

<p align="center"><strong>One review per push. One thread per finding.</strong></p>

<p align="center">A pull-request reviewer and issue triager for GitHub.<br>
It runs from your own checkout, needs no hosted service, and reviews each pull request once per pushed commit.</p>

<p align="center">
  <a href="https://pypi.org/project/sutest-bot/"><img src="https://img.shields.io/pypi/v/sutest-bot.svg" alt="PyPI version"></a>
  <a href="https://pypi.org/project/sutest-bot/"><img src="https://img.shields.io/pypi/pyversions/sutest-bot.svg" alt="Python versions"></a>
  <a href="https://github.com/g0GobliN/sutest-bot/actions/workflows/tests.yml"><img src="https://github.com/g0GobliN/sutest-bot/actions/workflows/tests.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/g0GobliN/sutest-bot" alt="MIT license"></a>
</p>

**Start here:** [Install](#install) · [First run](#first-run) · [What it does](#what-it-does) · [Usage](#usage) · [Configuration](#configuration) · [Security](#security-and-privacy)

---

## Install

One command:

```bash
python -m pip install sutest-bot
```

You need Python 3.9 or newer and the `gh` CLI, authenticated once with `gh auth login`
(the token needs `repo` scope on a classic token). That is the whole prerequisite list:
the model, the API key and the projects are all set up in the next step.

If `gh` is missing, `setup` does not just tell you: it asks whether to install it, then
runs `winget` on Windows, `brew` on macOS or the system package manager on Linux, and
re-checks afterwards. It never runs a privileged command that would stop for a password —
in that case it prints the exact line to paste instead.

That one install gives you three commands:

| Command | What it is for |
|---|---|
| **`sutest-bot`** | reviews one pull request, or triages one issue |
| **`sutest-watch`** | finds your projects and reviews every new push, on a loop |
| **`sutest-tui`** | the dashboard: what was reviewed, what was labelled, the doctor report |

`sutest-tui` is a reader — it opens the same state the other two write. On a platform
without `curses` (Windows) it prints the same panels as text instead.

If you keep tools in their own environment, `pipx install sutest-bot` installs the same
three commands when you have pipx.

---

## First run

```bash
sutest-bot setup
```

The wizard is the setup. In one pass it:

1. shows `gh` authentication status, and offers to install `gh` when it is absent;
2. asks which API to use — a preset (CommandCode, OpenAI, Anthropic, DeepSeek, Groq, OpenRouter) or a custom OpenAI/Anthropic-compatible endpoint;
3. asks for the base URL, model id and key; a key can be exported instead of saved;
4. asks where you keep your projects, with your home directory as the default — every
   repository under it is found from then on, so there is no folder to register by hand;
5. asks which GitHub owner(s) to watch (default: the authenticated account);
6. writes `~/.config/sutest-bot/config.json` and offers the watcher service.

It never prints or writes the key: a key typed at the prompt is used for that run only, and the wizard prints the `export` line to make it permanent. An existing service unit is never overwritten.

Then check the installation and look at what it found:

```bash
sutest-bot doctor        # PASS / WARNING / FAIL for each piece
sutest-tui               # the dashboard over the same state
```

For a scripted install, `--service` installs and starts the unit; an interactive run asks instead:

```bash
sutest-bot setup --interface openai --provider-name Local \
  --base-url http://localhost:11434/v1 --model llama3 --key-env LOCAL_KEY \
  --workspace ~/projects --service
sutest-bot setup --interface anthropic --model claude-sonnet-4-5 \
  --key-env ANTHROPIC_API_KEY --workspace ~/projects --test-api --service
sutest-bot setup --interface openai --base-url ... --model ... --dry-run
sutest-bot setup --yes --install-gh --workspace ~/projects
```

`--no-service` registers projects without touching the service; `--yes` skips the interactive prompts; `--dry-run` validates each project and prints the plan without writing.

---

## What it does

**Reviews pull requests.** For every open pull request whose head commit has not been
reviewed yet it reads the diff, runs the deterministic checks, optionally asks a model
to read the changed lines, and posts one report: `BLOCK`, `NEEDS_REVISION` or `PASS`.
A failing check, a credential, a conflict marker or a source change without a test
blocks; real findings are listed by severity with a fix each. A cancelled check is
named as a rerun and never blocks, and an empty check list is a note rather than a
finding about the change, so a late-registering workflow does not fail a pull request.

**Answers the previous round.** A review that follows a push reads the commits added
since the review before it, so a fix is judged from the lines that changed rather than
searched for in the whole diff. It also reads the comments other reviewers left, checks
their claims against the code, and reports only those the merged code still has, naming
the author; the report says how many were considered.

**Opens one thread per finding, once.** A finding the previous round already filed keeps
the thread it opened and appears in the table with its reason instead of a second
comment. Only a finding this round files for the first time is attached to a line, on a
line the diff adds, at most six per round. A body the bot already posted is never posted
again, so a long-lived pull request does not collect the same sentence on every push.

**Says good to go in one paragraph.** When nothing blocks, the report is a single
sentence-style paragraph instead of a table — the point of a passing review is that
there is nothing to work through.

**Triages issues.** Every open issue gets one triage role (`needs-triage`, `needs-info`,
`ready-for-agent`, `ready-for-human`, `wontfix`) plus a type (`bug`, `enhancement`,
`documentation`, `question`, `performance`) and an area (`area:board`, `area:tests`,
`area:docs`, `area:cli`, `area:plugin`, `area:ci`, `area:bench`). It replies only when
the question can be answered from the repository's own documentation; otherwise the
label is the whole action.

**Publishes a commit status** named `bot-review`, so a passing review is visible even
where GitHub does not allow the bot to approve its own pull request. A run that finds a
report for the head republishes that report's verdict instead of reviewing the commit a
second time.

**Follows the work.** The watcher reviews repositories whose local checkout shows a
commit or reflog entry in the last 24 hours, so a new project needs no registration.

---

## Usage

### One pull request, one issue

```bash
sutest-bot 12 --repo owner/name                 # collect and print the report
sutest-bot 12 --repo owner/name --comment       # post it as a comment
sutest-bot 12 --repo owner/name --review        # submit it as a review, with inline comments
sutest-bot 12 --repo owner/name --status        # publish the bot-review commit status
sutest-bot 12 --repo owner/name --dry-run       # same judgement, write nothing

sutest-bot issue 7 --repo owner/name            # label the issue, answer when grounded
sutest-bot issue 7 --repo owner/name --no-comment
sutest-bot issue 7 --repo owner/name --relabel-only   # add type and area, no model call
```

### The watcher

```bash
sutest-watch --once                            # one pass over the active repositories
sutest-watch --once --dry-run                  # show what would be reviewed
sutest-watch                                   # poll every 120 seconds
sutest-watch add owner/name                    # always watch a repository
sutest-watch add ~/projects/example            # register the checkout in that folder
sutest-watch remove owner/name                 # stop watching it
sutest-watch pause owner/name                  # keep it registered, skip its reviews
sutest-watch resume owner/name                 # review it again
sutest-watch list                              # show the active repositories
```

`add`, `remove`, `pause` and `resume` accept either `owner/name` or a folder inside a Git
checkout. A folder is resolved to its checkout root and its `origin` remote; a folder
without a GitHub remote is refused instead of being silently registered. A paused
repository stays in the list but is filtered out of every pass. Only a registered
repository can be paused: `add` an auto-detected checkout first if you want to pause it.

### The dashboard

```bash
sutest-tui                                     # projects, reviews, activity, doctor
sutest-tui --plain                             # the same panels as text
```

`sutest-tui --plain` prints every panel and exits, for pipes and logs; it also falls back
to that output when stdin or stdout is not a TTY. The Doctor panel is live only in the
interactive dashboard; in plain mode it prints the command to run.

---

## How often a pull request is reviewed

Each review carries a hidden stamp with the head commit it judged, so the same commit is
never reviewed twice — a re-run posts nothing and republishes the commit status the
report already gave it, and only when that status is not the one the commit carries. A
new push gets a new review, and `--force-review` redoes the current commit on demand. A
reply from the repository's owner or a collaborator after the report also earns one more
pass, because a round cannot weigh an answer that did not exist when it ran. The stamp is
also how the tool finds its own previous review, so it can refresh that comment instead
of stacking new ones.

A carried finding is settled by evidence, not by asking again. Four checks run before
the model sees the diff, and any one of them answers the finding on the spot:

- the sentence it quotes is no longer in the file it cites;
- the author, or another collaborator, quotes a line this pull request deletes and the
  finding argues about that same line — a comment from anyone else settles nothing;
- the sentence it quotes was in the file before the change and is gone after it;
- it names a function or symbol that the change, or the round before it, removed.

The reason on a settled finding names the evidence, so a reader can check it. Read this
before answering a round: the same wrong finding can otherwise come back every push.

---

## Configuration

Any OpenAI-compatible chat-completions endpoint works, including OpenAI, DeepSeek, Groq,
Together, OpenRouter, Mistral, Fireworks, Cerebras, SiliconFlow, a self-hosted gateway
and local inference servers. Anthropic's native Messages API is supported as a second
interface. A custom endpoint and model are always allowed; no provider list is
exhaustive.

The settings live in `~/.config/sutest-bot/config.json`:

```json
{
  "provider": {
    "name": "Local",
    "interface": "openai",
    "base_url": "http://localhost:11434/v1",
    "model": "llama3",
    "key_env": "LOCAL_KEY",
    "key_file": "",
    "headers": {},
    "timeout": 120
  },
  "workspace": {
    "roots": ["/path/to/projects"],
    "discovery": true,
    "activity_hours": 24,
    "interval": 120
  }
}
```

No secret belongs in this file. The key is read from `key_env`, then a
`~/.config/sutest-bot/key` file you create yourself (mode 600, the key as its only
line), then the legacy `key_file`. An installation with no configuration keeps using
CommandCode with `COMMANDCODE_API_KEY` or `~/.dsh/.credentials.yaml`, so an upgrade does
not change provider or model.

```bash
sutest-bot config show
sutest-bot config provider --interface openai --base-url https://api.example/v1 \
  --model model-id --key-env EXAMPLE_KEY
sutest-bot config workspace add ~/work
sutest-bot config workspace list
```

`sutest-bot doctor --test-api` makes one small request to the configured endpoint and
model. Without it, Doctor validates the configuration only.

An OpenAI-compatible endpoint is called at `<base_url>/chat/completions`, an Anthropic
one at `<base_url>/messages`; a base URL that already ends in that path is used as is.
Keys, custom headers and request bodies are never printed, including in error text.

---

## Workspace and discovery

`workspace.roots` defaults to the user's home directory. The watcher discovers Git
repositories recursively, including nested projects and worktrees (a `.git` file),
validates that the `origin` host is really GitHub, and deduplicates checkouts of the
same remote. Generated directories (`node_modules`, `.venv`, `dist`, `build`, caches)
are skipped, symlinks are not followed, and a 5-minute cache keeps a 120-second pass
from rescanning the tree.

Automatic discovery only watches repositories the authenticated `gh` account can push
to (`workspace.require_push`, default on). Walking a home directory finds forks and
upstream clones too, and a review bot must never post on someone else's pull request.
An explicitly pinned repository bypasses the check, because pinning is the user's
decision.

Discovery requires an owner allowlist:

```bash
sutest-bot config workspace owners g0GobliN
```

With no owner, automatic discovery stays off. This is deliberate: walking a directory
without an allowlist would review any pushable repository it finds, including upstream
clones and forks. A repository under any other owner is skipped before an API call.
Pinned repositories still work with no owner.

Activity means a recent commit or reflog entry, or uncommitted tracked work. A quiet
repository with an open pull request stays in the rotation until that pull request is
closed; then it is forgotten. `sutest-watch add|pause|resume|remove` remains for
explicit control, and `--no-auto` disables discovery.

---

## Labels

The five triage roles are the ones used by the reviewed repository, and the bot reads
that repository's `docs/agents/triage-labels.md` as context when the file exists. Type
and area labels are created on first use with their colors and descriptions, so an issue
reads `bug, ready-for-agent, area:tests` instead of a lone status label.

---

## Dashboard

`sutest-tui` is the window on all of it, and the same screen on Linux and Windows —
it is drawn with ANSI escapes rather than `curses`, so it does not need a module
Windows Python does not ship.

The screen wears the SUTRA mark: deep indigo field, parchment ink, brass for the seal,
the name and whatever is selected (24-bit colour where the console supports it, the
nearest 256-colour values otherwise, nothing at all with `NO_COLOR`).

```text
┌ ◉ SUTEST BOT ───────────────────────────────────────────────────────────── sutra alive ┐
│  Your projects. Always reviewed.                                                       │
│  gh ok   model key set   owners g0GobliN   3 pinned   0 paused                         │
├────────────────────┼───────────────────────────────────────────────────────────────────┤
│ PANELS             │ Dashboard                                                         │
│                    │ ───────────────────────────────────────────────────────────────── │
│▸1. Dashboard       │ Sutra Bot Review — Your projects. Always reviewed.                │
│ 2. Projects        │                                                                   │
│ 3. Reviews         │ Service      active                                               │
│ 4. Issues          │ Projects     3 registered, 0 paused                               │
│ 5. Activity        │ Reviewed     40 head(s)                                           │
│ 6. Settings        │ Triaged      54 issue(s)                                          │
│ 7. Doctor          │                                                                   │
│ 8. Help            │ Press ? for every key, 1-8 or Tab to change panel, q to quit.     │
│                    │                                                                   │
│                    │                                                                   │
│                    │                                                                   │
│                    │                                                                   │
├────────────────────┴───────────────────────────────────────────────────────────────────┤
│ Tab panel  ·  r refresh  ·  d doctor  ·  ? keys  ·  q quit                             │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

Panels: **Dashboard**, **Projects**, **Reviews**, **Issues**, **Activity**, **Settings**,
**Doctor** (the live report, run on demand) and **Help**. Settings is the only panel that
writes, and it writes the same files `sutest-bot setup` does. The keys are the same on
both platforms:

| Key | What it does |
|---|---|
| `1`–`8`, Tab, ← → | change panel |
| ↑ ↓, `j`/`k`, PgUp/PgDn, `g`/`G` | scroll |
| `r` | read everything again |
| `d` | run the live Doctor report |
| `w` | run one watcher pass now |
| `a` | add a project (owner/name or a folder) |
| `p` / `x` | pause or resume, or stop watching, the selected project |
| `s` | leave the dashboard and run `sutest-bot setup` |
| ↑ ↓ then Enter | in Settings: pick a setting, change it, Enter saves |
| `?` | the key list |
| `q`, Esc | quit |

**Settings are editable in place.** In the Settings panel the arrows walk the fields —
provider, interface, model, endpoint, owners, discovery, activity window and interval —
and Enter opens the field with its current value already in it; Enter saves, Esc cancels.
A value the reviewer cannot use (an interface that is not `openai`/`anthropic`, an
interval under 30 seconds, an endpoint that is not a URL) is refused with the reason and
nothing is written. Changes go to the same `config.json` the reviewer reads, written
atomically, and `sutest-bot doctor` sees them on the next run.

The API key is the one field that is not typed visibly and not stored in the config: it
is written to the key file (`~/.config/sutest-bot/key` on Linux, `%APPDATA%\sutest-bot\key`
on Windows) as its only line, mode `600`, which is the file the reviewer reads.

Add, pause and remove go through `sutest-watch`, so the files written are the ones the
watcher reads. When nothing is configured yet the Dashboard says what is still missing
instead of showing an empty table, and a narrow window drops the key hints rather than
cutting the frame.

---

## Running it continuously

A user unit keeps the watcher alive. `~/.config/systemd/user/sutest-watch.service`:

```ini
[Unit]
Description=bot review watcher for GitHub pull requests

[Service]
ExecStart=%h/.local/bin/sutest-watch --interval 120
Restart=always
RestartSec=30

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now sutest-watch
```

One watcher per machine: it holds an exclusive lock at
`~/.cache/sutest-bot/reviewer.lock`, and a second instance exits instead of double
reviewing. State lives in `~/.local/share/sutest-bot/state.json`, the log in
`~/.local/share/sutest-bot/reviewer.log`. A state file written by the pre-rename
`pr-reviewer` is still read, so an upgrade resumes where it left off instead of
reviewing every open pull request again.

---

## Diagnose an installation

```bash
sutest-bot doctor            # diagnose and create only missing directories or files
sutest-bot doctor --check    # report only; write nothing
sutest-bot doctor --fix      # create missing directories and an empty repos file
```

Doctor checks the Python version, `git` and `gh`, GitHub authentication, the model key
(never printing it), the state, repos and lock directories, the state file, the lock
owner, the watcher service and free disk space. Every line is `PASS`, `WARNING`, `FAIL`
or `FIXED`. It exits 0 when everything is clear, 1 for warnings, and 2 for a failure, so
a script can gate on it. It never deletes user data and never overwrites a valid
configuration.

---

## Safety

- `--dry-run` prints the plan and writes nothing. `--no-comment` and `--no-label` narrow
  an issue pass, `--no-review` a pull-request pass.
- The model call never blocks a review: if the endpoint fails, the deterministic checks
  still produce the report.
- The model's own cost line (model id, token counts) goes to stderr for the operator and
  never into the public comment.

---

## Security and privacy

- Authentication is delegated: `gh` holds the GitHub token, and this project never reads
  or stores it.
- The key is read from the configured environment variable, then a
  `~/.config/sutest-bot/key` file you create yourself (mode 600), then the legacy
  `~/.dsh/.credentials.yaml` for a CommandCode install. This tool never writes a key; it
  is never printed, stored in state, posted, logged or shown.
- The deterministic checks run locally. When a model pass runs, the configured endpoint
  receives the pull-request title and body, the diff, the cited files and the other
  reviewers' comments; issue triage sends the issue title and body, its labels and the
  repository documents used as context. The model id and token counts stay on stderr.
- State, logs and locks live under your home directory, not in a repository.
- Report a vulnerability privately through the repository's Security tab; see
  [`SECURITY.md`](SECURITY.md).

---

## Architecture

Three executables share state but have separate roles:

| Part | Role |
|---|---|
| `sutest-bot` | One pull request or issue: collect, check, render, post |
| `sutest-watch` | Discover projects, poll, call `sutest-bot`, keep the state |
| `sutest-tui` | Read the state, logs and Doctor report; write nothing |

The review engine is independent of the dashboard: `sutest-watch` calls the same
`sutest-bot` command the user runs by hand, and every report carries a hidden stamp with
the head commit it judged, so a commit is reviewed once and a reply is the only thing
that reopens it. There is no hosted service and no database.

| Data | Default path |
|---|---|
| State (reviewed heads, triaged issues) | `~/.local/share/sutest-bot/state.json` |
| Log | `~/.local/share/sutest-bot/reviewer.log` |
| Pinned projects | `~/.config/sutest-bot/repos` |
| Paused projects | `~/.config/sutest-bot/paused` |
| Lock | `~/.cache/sutest-bot/reviewer.lock` |

These are the constants in `sutest-bot` and `sutest-watch`. A pre-rename install is read
from the `pr-reviewer` equivalents, and the first save writes the new path.

---

## Limitations

- Inline comments can only be placed on lines the diff adds or removes; a finding
  elsewhere in a changed file is reported in the body instead.
- Background service installation is implemented for systemd (Linux). On macOS and
  Windows run `sutest-watch` under your own supervisor (launchd, Task Scheduler, or a
  terminal); setup reports the unit as skipped rather than pretending it installed one.
- Locking and config/data paths are platform-aware (`fcntl`/`msvcrt`, XDG on Linux,
  `%APPDATA%`/`%LOCALAPPDATA%` on Windows). The automated tests run on Linux; the
  Windows branches are unit-tested through the abstraction but not executed on Windows
  in CI.
- GitHub forbids approving a pull request you authored, so on your own pull requests the
  pass signal is the `bot-review` commit status, not an approval badge.
- The interactive dashboard needs the standard library `curses` module. The Windows
  builds of Python do not ship it, so `sutest-tui` prints its panels as text there
  instead of opening the dashboard; `sutest-bot` and `sutest-watch` are unaffected.
  A cp932 console cannot encode the em dashes in the reports and log lines, so on
  Windows the scripts ask the console for UTF-8 and replace anything it still cannot
  render rather than failing.
- Group and other permission bits do not exist on Windows, so the key-file mode check
  is POSIX-only; the per-user configuration directory is the protection there.
- The deterministic checks are heuristics (credential patterns, conflict markers,
  leftover debug, tests for source changes); the model pass is what reads intent.

---

## Contributing and license

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for setup, tests and the pull-request rules,
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) for the community standard, and
[`LICENSE`](LICENSE) for the MIT terms.

```bash
git clone https://github.com/g0GobliN/sutest-bot.git
cd sutest-bot
python -m unittest discover -s tests -v
```

The suite runs on Linux and on Windows in CI, because the scripts carry Windows
branches a Linux runner never reaches: the console encoding, the POSIX-only mode
checks and the curses-less dashboard.

### Install from a checkout

```bash
python -m pip install --user .
```

Or copy the three scripts into a directory on `PATH`:

```bash
cp sutest-bot sutest-watch sutest-tui ~/.local/bin/
chmod +x ~/.local/bin/sutest-bot ~/.local/bin/sutest-watch ~/.local/bin/sutest-tui
```

`sutest-watch` runs `sutest-bot` from `~/.local/bin`, so keep the three together or put
that directory first on `PATH`. The pip and pipx installs create them as console entry
points with the scripts they run installed inside the package, so a virtual environment
or pipx stays isolated and the commands run under the interpreter that installed them.
