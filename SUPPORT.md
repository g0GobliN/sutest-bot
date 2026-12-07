# Support

## Where to ask

- **Bug report** — open an issue with the bug template. Include the command,
  the version, the Python version, the operating system, and what you expected
  and saw.
- **Feature request** — open an issue with the feature template. Describe the
  problem first, the proposal second.
- **Question** — open an issue with the question label, or read the README
  first; installation, first-run setup, CLI commands and troubleshooting are
  covered there.
- **Security problem** — do not open an issue. Follow `SECURITY.md`.

## Before opening an issue

1. Run `sutest-bot --help` and check the option you are using.
2. Run `gh auth status` and confirm the token can read the repository, post
   reviews and comments, edit issues, and publish commit statuses.
3. Re-run with `--dry-run` to see whether the problem is in the decision or in
   the write.
4. Search existing issues; a closed one may already answer it.

## What not to include

Never paste API keys, tokens, cookies, SSH keys, private repository content, or
personal data into an issue. Redact logs before posting.

## Maintainer response

This is a small project maintained in spare time. Reports with a reproducible
case and a clear expected result are handled first. There is no paid support and
no guaranteed response time.
