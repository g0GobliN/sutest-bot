## Problem

What is wrong today, and what does it cost? Link the issue with `Closes #N`
when the change closes one.

## Change

What the diff does, and why this is the smallest change that fixes the problem.

## Validation

The commands you ran and their result. Paste the summary line, not a wall of
output.

```text
python3 -m unittest discover -s tests -v
...
```

## Checklist

- [ ] The change is one concern, and the branch and issue match it.
- [ ] A test fails without this change and passes with it.
- [ ] I did not change review behavior outside the stated scope.
- [ ] No credentials, private paths, personal data, or local state are added.
- [ ] `Closes #N` is true in substance, not only in the body.
