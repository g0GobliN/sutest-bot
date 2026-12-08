<!--
  ● SUTEST BOT · sutra alive

  One issue, one branch, one pull request. Title it the way the history reads:

      scope: an imperative sentence

  e.g.  review: a cancelled check is not a blocker
        watch: never auto-review a repository without push access
        tui: the dashboard wears the SUTRA mark
        docs: the pull request template is the path to merge

  Delete this block before opening.
-->

Closes #

## Problem

What is wrong today, and what does it cost? One paragraph, quoting the issue
rather than restating it — `Closes #N` is a claim this change has to hold up.

## Change

What the diff does, and why this is the smallest change that fixes the problem.
Name the alternative you rejected if there was one worth rejecting.

## Validation

The commands you ran and the line that proves it. The summary, not a wall of
output.

```text
$ python3 -m unittest discover -s tests
Ran 301 tests in 0.9s
OK (skipped=2)
```

## Merge

- [ ] `sutest-bot <N> --repo owner/name` returns `PASS` — not `NEEDS_REVISION`, not `BLOCK`.
- [ ] CI is green, and a skipped check is not a pass.
- [ ] The title still names the diff; retitle the pull request if the change drifted.
- [ ] `Closes #N` is true in substance, and the issue closes on merge.
- [ ] `CHANGELOG.md` has an entry under `[Unreleased]` when behaviour or output changed.

## Checklist

- [ ] One concern: the branch, the issue and the title all name it.
- [ ] A test fails without this change and passes with it.
- [ ] Review behaviour is unchanged outside the stated scope.
- [ ] No credentials, private paths, personal data, or local state.
