# Security Policy

## Supported versions

`main` is the supported line. Fixes land there first; an older copy is not
maintained once `main` has moved on.

## Reporting a vulnerability

Please report privately through GitHub:

1. Open the repository's **Security** tab.
2. Choose **Advisories** → **Report a vulnerability**.

That channel is private between you and the maintainers. Do not open a public
issue, and do not post a working exploit in a pull request.

Useful reports include:

- the affected command and the options used;
- the version or commit (`sutest-bot --version`, `git rev-parse HEAD`);
- Python version and operating system;
- the steps that reproduce the problem;
- the impact you believe it has;
- a suggested fix, if you have one.

Redact credentials, tokens and private repository content from logs. If a
credential has already been exposed, rotate it before sending the report and
say that you did.

## What to expect

- An acknowledgement within a few days.
- A private assessment of severity and impact.
- A fix on `main` with credit in the advisory when you want it.
- A public advisory after the fix is available, so users can upgrade.

Please give us a reasonable window to fix the issue before publishing details.

## Scope

This project is a local command-line tool. It talks to GitHub through the `gh`
CLI and optionally to an OpenAI-compatible model endpoint. In scope:

- credential handling and redaction;
- command execution and argument handling;
- posting or editing GitHub content on the user's behalf;
- reading pull-request content that should not leave the machine.

Out of scope: vulnerabilities in `gh`, GitHub itself, your model provider, or a
fork that has diverged from `main`.
