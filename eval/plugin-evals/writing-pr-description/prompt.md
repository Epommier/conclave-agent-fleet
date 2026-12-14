---
name: writing-pr-description
tags: [writing, trigger, validation]
runs: 3
max_turns: 3
---
Draft the PR description for this branch. Commits on it:

- Add `--dry-run` flag to the `migrate` command
- Print the SQL each migration would run instead of executing it
- Skip the lock table write when dry-run is set
- Add tests for dry-run on empty and non-empty migration lists

Context: ops asked for this after last week's bad migration on staging (ticket OPS-412). Nothing changes when the flag is absent.
