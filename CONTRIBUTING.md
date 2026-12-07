# Contributing

Thanks for taking the time to improve `sutest-bot`.

## Development setup

Requirements:

- Python 3.9 or newer;
- the `gh` CLI, authenticated (`gh auth status`);
- Git.

There is nothing to install. The two executables are standard-library Python
scripts; clone the repository and run them from the checkout:

```bash
git clone https://github.com/g0GobliN/sutest-bot.git
cd sutest-bot
chmod +x sutest-bot sutest-watch
./sutest-bot --help
./sutest-watch --help
```

A model key is optional. Without one, only the deterministic checks run:

```bash
export COMMANDCODE_API_KEY=YOUR_API_KEY
```

## Project structure

| Path | Purpose |
|---|---|
| `sutest-bot` | Pull-request review and issue triage for one number |
| `sutest-watch` | Polls repositories and calls `sutest-bot` for new work |
| `sutest-tui` | Read-only terminal dashboard over the state |
| `tests/test_sutest_bot.py` | Unit tests for the reviewer |
| `tests/test_sutest_watch.py` | Unit tests for watcher registration |
| `tests/test_sutest_tui.py` | Unit tests for the dashboard's data layer |
| `.github/workflows/` | CI and release automation |

`sutest-watch` locates `sutest-bot` through `PATH`; when developing, put the
checkout directory first on `PATH` or edit the constant at the top of the
watcher.

## Tests

Run the whole suite the way CI does:

```bash
python3 -m unittest discover -s tests -v
```

With pytest installed, the same suite also runs as:

```bash
python3 -m pytest tests/ -q
```

The test module loads the extension-less `sutest-bot` file directly, so no
packaging step is needed. Run it directly as well when you add a class:

```bash
python3 tests/test_sutest_bot.py
```

Keep `if __name__ == "__main__": unittest.main()` as the last statement in the
file, or a direct run exits before the classes below it are defined.

## What a change needs

- A test that fails without the change and passes with it.
- No change to review behavior unless the change is about that behavior. The
  review engine is the product; prove a refactor does not alter it.
- No new third-party dependency without a reason in the pull request.
- A description that states the problem, the change and how it was validated.

## Branches, commits and pull requests

- One issue, one branch, one pull request. A second concern gets its own.
- Branch from `main`; rebase rather than merge.
- Commit subjects are imperative and scoped, for example
  `review: a cancelled check is not a blocker`.
- Reference the issue in the pull request body with `Closes #N`, and make sure
  the change really closes it.
- Every push gets a comment on the pull request saying what changed and why.
- Do not commit credentials, local state, private paths or personal data.

## Review

Pull requests are reviewed by `sutest-bot` itself plus a human maintainer. A
review that reports `BLOCK` or `NEEDS_REVISION` is not ready; a skipped check is
not a pass. When the checks are green and the review passes, the pull request is
merged.

## License

By contributing you agree that your contribution is licensed under the MIT
License in `LICENSE`.
