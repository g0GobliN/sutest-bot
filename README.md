# sutest-bot

A pull-request reviewer and issue triager for repositories hosted on GitHub. It runs
from a local checkout, needs no hosted service, and reviews each pull request once per
pushed commit.

## What it does

- **Reviews pull requests.** For every open pull request whose head commit has not been
  reviewed yet it reads the diff, runs the deterministic checks, optionally asks a model
  to read the changed lines, and posts one report: `BLOCK`, `NEEDS_REVISION` or `PASS`.
  A failing check, a credential, a conflict marker or a source change without a test
  blocks; real findings are listed by severity with a fix each. A cancelled check is
  named as a rerun and never blocks, and an empty check list is a note rather than a
  finding about the change, so a late-registering workflow does not fail a pull request.
- **Answers the previous round.** A review that follows a push reads the commits
  added since the review before it, so a fix is judged from the lines that changed
  rather than searched for in the whole diff. It also reads the comments other
  reviewers left, checks their claims against the code, and reports only those the
  merged code still has, naming the author; the report says how many were considered.
- **Opens one thread per finding, once.** A finding the previous round already filed
  keeps the thread it opened and appears in the table with its reason instead of a
  second comment. Only a finding this round files for the first time is attached to a
  line, on a line the diff adds, at most six per round. A body the bot already posted is never posted
  again, so a long-lived pull request does not collect the same sentence on every push.
- **Says good to go in one paragraph.** When nothing blocks, the report is a single
  sentence-style paragraph instead of a table — the point of a passing review is that
  there is nothing to work through.
- **Triages issues.** Every open issue gets one triage role (`needs-triage`,
  `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`) plus a type (`bug`,
  `enhancement`, `documentation`, `question`, `performance`) and an area
  (`area:board`, `area:tests`, `area:docs`, `area:cli`, `area:plugin`, `area:ci`,
  `area:bench`). It replies only when the question can be answered from the
  repository's own documentation; otherwise the label is the whole action.
- **Publishes a commit status** named `bot-review`, so a passing review is visible even
  where GitHub does not allow the bot to approve its own pull request. A run that finds
  a report for the head republishes that report's verdict instead of reviewing the
  commit a second time.
- **Follows the work.** The watcher reviews repositories whose local checkout shows a
  commit or reflog entry in the last 24 hours, so a new project needs no registration.

## Requirements

- Python 3.9 or newer. Both scripts use the standard library only.
- The `gh` CLI, authenticated with a token that can read pull requests, post reviews,
  comments and commit statuses, and edit issues (`repo` scope on a classic token).
- A model key is optional. Set `COMMANDCODE_API_KEY`, or leave it unset and only the
  deterministic checks run. The key is never written to disk by these scripts.

## Install

```bash
cp sutest-bot sutest-watch sutest-tui ~/.local/bin/
chmod +x ~/.local/bin/sutest-bot ~/.local/bin/sutest-watch ~/.local/bin/sutest-tui
```

`sutest-watch` runs `~/.local/bin/sutest-bot`, so keep both in that directory or put it
first on `PATH`.

Or install the three commands with pip, which also registers them on `PATH`:

```bash
python3 -m pip install --user .
# or, in an isolated environment:
pipx install .
```

The install creates the three commands as console entry points, and the
scripts they run are installed inside the package with them. A virtual
environment or pipx therefore stays isolated: the commands run under the
interpreter of the environment that installed the package.

`sutest-tui` is the optional dashboard; it reads the same state and writes
nothing. `sutest-tui --plain` prints every panel and exits, for pipes and logs;
it also falls back to that output when stdin or stdout is not a TTY. The Doctor
panel is live only in the interactive dashboard; in plain mode it prints the
command to run.

## First run

```bash
sutest-bot setup
```

The wizard shows the two credentials the tool needs (`gh` authentication and an
optional model key), asks for project folders, validates each as a Git checkout
with a GitHub origin by calling `sutest-watch add`, and offers to install and
start the `sutest-watch` user service. It never prints or stores the API key, and
it leaves an existing service unit untouched.

For a scripted install, `--service` installs and starts the unit; an interactive
run asks instead:

```bash
sutest-bot setup --project ~/projects/example --service
sutest-bot setup --project owner/name --service --interval 300
sutest-bot setup --project ~/projects/example --dry-run
```

`--no-service` registers projects without touching the service; `--yes` skips
the interactive prompts; `--dry-run` validates each project and prints the plan
without writing.

## Usage

```bash
sutest-bot 12 --repo owner/name                 # collect and print the report
sutest-bot 12 --repo owner/name --comment       # post it as a comment
sutest-bot 12 --repo owner/name --review        # submit it as a review, with inline comments
sutest-bot 12 --repo owner/name --status        # publish the bot-review commit status
sutest-bot 12 --repo owner/name --dry-run       # same judgement, write nothing

sutest-bot issue 7 --repo owner/name            # label the issue, answer when grounded
sutest-bot issue 7 --repo owner/name --no-comment
sutest-bot issue 7 --repo owner/name --relabel-only   # add type and area, no model call

sutest-watch --once                            # one pass over the active repositories
sutest-watch --once --dry-run                  # show what would be reviewed
sutest-watch                                   # poll every 120 seconds
sutest-watch add owner/name                    # always watch a repository
sutest-watch add ~/projects/example            # register the checkout in that folder
sutest-watch remove owner/name                 # stop watching it
sutest-watch pause owner/name                  # keep it registered, skip its reviews
sutest-watch resume owner/name                 # review it again
sutest-watch list                              # show the active repositories

sutest-tui                                     # dashboard: projects, reviews, activity, doctor
sutest-tui --plain                             # the same panels as text
```

`add`, `remove`, `pause` and `resume` accept either `owner/name` or a folder
inside a Git checkout. A folder is resolved to its checkout root and its
`origin` remote; a folder without a GitHub remote is refused instead of being
silently registered. A paused repository stays in the list but is filtered out
of every pass. Only a registered repository can be paused: `add` an
auto-detected checkout first if you want to pause it.

## Diagnose an installation

```bash
sutest-bot doctor            # diagnose and create only missing directories or files
sutest-bot doctor --check    # report only; write nothing
sutest-bot doctor --fix      # create missing directories and an empty repos file
```

Doctor checks the Python version, `git` and `gh`, GitHub authentication, the
model key (never printing it), the state, repos and lock directories, the state
file, the lock owner, the watcher service and free disk space. Every line is
`PASS`, `WARNING`, `FAIL` or `FIXED`. It exits 0 when everything is clear, 1 for
warnings, and 2 for a failure, so a script can gate on it. It never deletes user
data and never overwrites a valid configuration.

## Dashboard

`sutest-tui` reads the same state and writes nothing. Panels: **Dashboard**
(service, counts, paths), **Projects** (pinned, paused, detected), **Reviews**
(repository, PR, reviewed head), **Issues** (triaged issues), **Activity** (the
watcher log), **Settings** (provider, model, key presence, interval, paths) and
**Doctor**. Keys: `q` quit, `j`/`k` scroll, `g`/`G`, Tab/arrows and `1`-`7` for
a panel, `r` refresh. `sutest-tui --plain` prints the data panels for pipes.

```text
== Dashboard ==
Sutra Bot Review — Your projects. Always reviewed.

Service      active
Projects     3 registered, 1 paused
Reviewed     40 head(s)
Triaged      54 issue(s)

== Projects ==
owner/one        pinned
owner/two        paused
owner/three      detected
```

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

## How often a pull request is reviewed

Each review carries a hidden stamp with the head commit it judged, so the same commit
is never reviewed twice — a re-run posts nothing and republishes the commit status the
report already gave it, and only when that status is not the one the commit carries.
A new push gets a new review, and `--force-review` redoes the current commit on demand.
A reply from the repository's owner or a collaborator after the report also earns one more
pass, because a round cannot weigh an answer that did not exist when it ran. The stamp is also how the tool
finds its own previous review, so it can refresh that comment instead of stacking new
ones.

A carried finding is settled by evidence, not by asking again. Four checks run before
the model sees the diff, and any one of them answers the finding on the spot:

- the sentence it quotes is no longer in the file it cites;
- the author, or another collaborator, quotes a line this pull request deletes and the
  finding argues about that same line — a comment from anyone else settles nothing;
- the sentence it quotes was in the file before the change and is gone after it;
- it names a function or symbol that the change, or the round before it, removed.

The reason on a settled finding names the evidence, so a reader can check it. Read this
before answering a round: the same wrong finding can otherwise come back every push.

## Labels

The five triage roles are the ones used by the reviewed repository, and the bot reads
that repository's `docs/agents/triage-labels.md` as context when the file exists. Type
and area labels are created on first use with their colors and descriptions, so an
issue reads `bug, ready-for-agent, area:tests` instead of a lone status label.

## Safety

- `--dry-run` prints the plan and writes nothing. `--no-comment` and `--no-label` narrow
  an issue pass, `--no-review` a pull-request pass.
- The model call never blocks a review: if the endpoint fails, the deterministic checks
  still produce the report.
- The model's own cost line (model id, token counts) goes to stderr for the operator and
  never into the public comment.

## Security and privacy

- Authentication is delegated: `gh` holds the GitHub token, and this project never reads
  or stores it.
- The model provider's own names are used: the environment variable is
  `COMMANDCODE_API_KEY` and the fallback file is `~/.dsh/.credentials.yaml`. (The
  project's own data uses the `sutest-bot` paths below.) The key is never printed,
  written to state, or included in a report, a log message or the dashboard.
- The deterministic checks run locally. When a model pass runs, the configured endpoint
  receives the pull-request title and body, the diff, the cited files and the other
  reviewers' comments; issue triage sends the issue title and body, its labels and the
  repository documents used as context. The model id and token counts stay on stderr.
- State, logs and locks live under your home directory, not in a repository.
- Report a vulnerability privately through the repository's Security tab; see
  `SECURITY.md`.

## Architecture

Three executables share state but have separate roles:

| Part | Role |
|---|---|
| `sutest-bot` | One pull request or issue: collect, check, render, post |
| `sutest-watch` | Discover projects, poll, call `sutest-bot`, keep the state |
| `sutest-tui` | Read the state, logs and Doctor report; write nothing |

The review engine is independent of the dashboard: `sutest-watch` calls the same
`sutest-bot` command the user runs by hand, and every report carries a hidden stamp
with the head commit it judged, so a commit is reviewed once and a reply is the only
thing that reopens it. There is no hosted service and no database.

| Data | Default path |
|---|---|
| State (reviewed heads, triaged issues) | `~/.local/share/sutest-bot/state.json` |
| Log | `~/.local/share/sutest-bot/reviewer.log` |
| Pinned projects | `~/.config/sutest-bot/repos` |
| Paused projects | `~/.config/sutest-bot/paused` |
| Lock | `~/.cache/sutest-bot/reviewer.lock` |

These are the constants in `sutest-bot` and `sutest-watch`. A pre-rename install is
read from the `pr-reviewer` equivalents, and the first save writes the new path.

## Limitations

- Inline comments can only be placed on lines the diff adds or removes; a finding
  elsewhere in a changed file is reported in the body instead.
- GitHub forbids approving a pull request you authored, so on your own pull requests the
  pass signal is the `bot-review` commit status, not an approval badge.
- The deterministic checks are heuristics (credential patterns, conflict markers,
  leftover debug, tests for source changes); the model pass is what reads intent.

## Contributing and license

See `CONTRIBUTING.md` for setup, tests and the pull-request rules, `CODE_OF_CONDUCT.md`
for the community standard, and `LICENSE` for the MIT terms.
