# Beads tracker

Beads (`bd`, version 1.3.4): a local issue tracker. Its data lives in the project's `.beads/`, which stays out of git. Prerequisites: the project root is a git repository, and only the main session runs these commands, because the tracker must have a single writer.
Every command is shown with `BD_DISABLE_METRICS=1` because bd sends usage metrics by default. Run each command from the project root. Each command exits non-zero on failure.

## setup

Skip this when `.beads/` already exists. `<prefix>`: a short lowercase project name, used to build issue ids such as `<prefix>-a1b`.
```bash
test -d .beads || BD_DISABLE_METRICS=1 bd init --stealth --non-interactive --skip-hooks --skip-agents -p <prefix>
```
`--stealth` adds `.beads/` and related patterns to `.git/info/exclude`, so `git status` stays clean. It also writes `no-git-ops: true` to the user-global `~/.config/bd/config.yaml`.
On failure: stop and report stderr. Never retry with `--force`, `--reinit-local` or `--destroy-token`.

## create-graph

Write the plan JSON outside the project, in the session scratchpad, as `<scratch>/<slug>-graph.json`. Field mapping:
- `description`: the user story (or "Enabler for <issue>"), a blank line, then "What to build".
- `acceptance_criteria`: one criterion per line.
- `design`: the design text; `""` when there is none.
- `edges`: `from_key` is the blocked issue and `to_key` is its blocker.
```json
{"commit_message": "<slug>: create epic",
 "nodes": [
  {"key": "epic", "title": "<epic title>", "type": "epic", "description": "<problem and solution in a few lines>", "design": "", "acceptance_criteria": "All child issues closed."},
  {"key": "a", "title": "<imperative title>", "type": "task", "parent_key": "epic", "description": "As a <actor>, I want <feature>, so that <benefit>.\n\n<what to build>", "design": "<decision candidates and options>", "acceptance_criteria": "<criterion 1>\n<criterion 2>"},
  {"key": "b", "title": "<imperative title>", "type": "task", "parent_key": "epic", "description": "Enabler for <issue>.\n\n<what to build>", "design": "", "acceptance_criteria": "<criterion 1>"}],
 "edges": [{"from_key": "b", "to_key": "a", "type": "blocks"}]}
```
Run the dry run first, then the real run exactly once:
```bash
BD_DISABLE_METRICS=1 bd create --graph <scratch>/<slug>-graph.json --dry-run
BD_DISABLE_METRICS=1 bd create --graph <scratch>/<slug>-graph.json --json
```
Read `.ids`, a map from each `key` to its issue id; `.ids.epic` is the epic reference. Then run `gate` once for each gated issue.
On failure: this command is NOT idempotent, because a second run duplicates the graph. Never re-run it. Run `bd children <epic> --json` (see `show`), report what exists, and stop.

## show

```bash
BD_DISABLE_METRICS=1 bd show <id> --json
BD_DISABLE_METRICS=1 bd children <epic> --json
```
`bd show` prints an array with one object. Read `.[0]`:
- `title`, `description` (the user story and what to build), `acceptance_criteria`, `design`, `parent` (the epic id).
- `status`: `open`, `in_progress` or `closed`. `assignee`: who claimed it. `close_reason`.
- `dependencies[]`: each entry carries `id`, `issue_type`, `status` and `dependency_type`.

How to read the state:
- Closed: `status == "closed"`.
- Gated: a dependency with `dependency_type == "blocks"`, `issue_type == "gate"` and `status != "closed"`.
- Blocked by an open issue: any other dependency with `dependency_type == "blocks"` and `status != "closed"`.

`bd children <epic> --json` lists all of the epic's issues, closed ones included, each with `id`, `title` and `status`.
On failure (an unknown id exits non-zero): report the id as not found, and do not claim.

## fingerprint

```bash
set -o pipefail; BD_DISABLE_METRICS=1 bd show <id> --json | jq -r '.[0] | [.title, .description, .acceptance_criteria, .design] | map(. // "") | join("\n")' | sha256sum | cut -d' ' -f1
```
Read the one line it prints: 64 hex characters, a SHA-256 over the issue's `title`, `description`, `acceptance_criteria` and `design` as `bd show` returns them, a missing field counting as empty.
On failure: the operation has failed when the command exits non-zero (`pipefail` makes any failing stage count) or prints `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (the hash of empty input). Output on stderr alone is not a failure: bd may print warnings there. Report stderr; the issue has no fingerprint. `/conclave:prd` then records `none` as its fingerprint, and the issue is not pre-approved.

## ready

```bash
BD_DISABLE_METRICS=1 bd ready --parent <epic> --exclude-type epic --json
```
Read `[].id` and `[].title`. The list holds open issues of the epic that have no open blocker or gate and are not claimed. Gate issues are never children of the epic and never appear here, so no extra filter is needed. `[]` means nothing is ready.
On failure: report stderr, and treat the issue as not ready.

## claim

```bash
BD_DISABLE_METRICS=1 bd update <id> --claim --json
```
Read `.[0].status` (`in_progress`), `.[0].assignee` and `.[0].lease_expires_at`. Running it again as the same actor succeeds and changes nothing.
The claim's lease lasts 5 minutes; there is no TTL flag, and `bd heartbeat <id>` also extends it by only 5 minutes. When the lease expires, nothing changes on its own: the issue stays `in_progress` with its assignee, stays out of `ready`, and can still take `note` and `close`. Only `bd reclaim` reverts an expired claim. So this one command holds a claim for a run of any length, provided nobody runs `bd reclaim`. Never run `bd reclaim` or `bd unclaim`.
On failure (the issue is claimed by another actor, or closed): do not take it over with `--force`. Report the issue as unavailable and end the run.

## note

Write the text to a file outside the project, then:
```bash
BD_DISABLE_METRICS=1 bd comment <id> --file <scratch>/<id>-note.md
BD_DISABLE_METRICS=1 bd comments <id> --json
```
The file form keeps multi-line text and quotes intact. Read the note back with `bd comments <id> --json` (`[].text`, `[].created_at`).
On failure: report stderr, and keep the note's text in the run report instead.

## close

Only on a CONFIRMED verdict. Write the reason to a file whose first line begins with `CONFIRMED`, followed by one line of evidence per criterion, then:
```bash
BD_DISABLE_METRICS=1 bd close <id> --reason-file <scratch>/<id>-close.md --json
```
Read `.[0].status` (`closed`) and `.[0].close_reason`. `--reason "<text>"` also keeps newlines, but the file form avoids quoting problems.
On failure: the issue stays open. Report stderr, and never retry with `--force`.

## gate

```bash
BD_DISABLE_METRICS=1 bd gate create --type=human --blocks <id> --reason "<trigger or question>" --json
```
Read `.id` (the gate issue, `issue_type` `gate`). The gate keeps `<id>` out of `ready`, even when `<id>` is already claimed. A human releases it with `bd gate resolve <gate-id> --reason "<why>"`. Agents never run `gate resolve`.
On failure: the issue is not gated. Report stderr, and do not work the issue.

## Mapping

| Concept | In Beads |
|---|---|
| epic | issue with `issue_type` `epic`; its id is the epic reference |
| issue | issue with `issue_type` `task` and `parent` = the epic id |
| user story | first paragraph of `description` |
| acceptance criteria | `acceptance_criteria`, one per line |
| design text | `design` |
| blocked by | `dependencies[]` entry with `dependency_type` `blocks` |
| human gate | issue with `issue_type` `gate` that blocks the issue; resolved by a human |
| claimed | `status` `in_progress` plus `assignee` |
| closed with verdict | `status` `closed`; `close_reason` begins with `CONFIRMED` |
