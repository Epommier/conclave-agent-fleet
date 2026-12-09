# GitHub tracker

GitHub issues on the project's own repository, through `gh` (version 2.103.3). Run every command from the project directory: `gh` targets the repository named by `gh repo view --json nameWithOwner`. To target another repository, add `-R <owner/repo>` to any `gh issue` or `gh label` command.
Creating, editing and commenting on issues is visible to everyone who can see the repository. Prerequisite: `gh auth status` succeeds.
Every flag below comes from the installed `gh --help`. Nothing has been run against GitHub; each operation that would need a real issue is marked "not exercised".

## setup

```bash
gh auth status
gh repo view --json nameWithOwner,hasIssuesEnabled
gh label create needs-human --description "Blocked until a human resolves it" --color D93F0B --force
```
Read `nameWithOwner` (the repository to name in the approval question) and `hasIssuesEnabled`, which must be `true`. With `--force`, the label command updates the label instead of failing when it already exists.
On failure (not logged in, no repository, or issues disabled): stop and report. Create nothing. Not exercised: `gh label create`.

## create-graph

There is no atomic import. Write one body file per issue outside the project, at `<scratch>/<key>.md`.
- Child issue body, with its headings written at column 0:
  ```markdown
  ## User story
  As a <actor>, I want <feature>, so that <benefit>.   (or: Enabler for #<n>.)

  ## What to build
  <behaviour, no file paths, no code>

  ## Acceptance criteria
  - [ ] <criterion 1>
  - [ ] <criterion 2>

  ## Design
  <decision candidates and their options; omit the whole section when empty>
  ```
- Epic body: the PRD's problem statement and solution in a few lines, then `Source: brainstorm-<slug>`. Never put a local absolute path in it.

Create the epic, then each child in dependency order, so that every blocker exists before the issue it blocks. Leave out `--blocked-by` when the issue has no blocker:
```bash
gh issue create --title "<epic title>" --body-file <scratch>/epic.md
gh issue create --title "<title>" --body-file <scratch>/<key>.md --parent <epic> --blocked-by <n1>,<n2>
```
Each command prints the new issue's URL; its last path segment is the issue number. Then run `gate` once for each gated issue.
On failure part-way: stop, list each issue created so far (number and URL), and delete nothing. Never re-run the sequence from the start. Not exercised.

## show

```bash
gh issue view <n> --json number,title,state,stateReason,body,labels,assignees,parent,subIssues,blockedBy,comments
```
- `state` (`OPEN` or `CLOSED`), `labels[].name`, `assignees[].login`, `parent.number` (the epic), `comments[].body`.
- `subIssues[]`: on the epic, its child issues, each with `number`, `title` and `state`.
- `blockedBy[]`: each entry has `number`, `title`, `url` and `state`.
- `body`: the acceptance criteria are under `## Acceptance criteria` and the design text under `## Design`.

State:
- Closed: `state == "CLOSED"`.
- Gated: `labels[].name` contains `needs-human`.
- Blocked: any `blockedBy` entry has `state == "OPEN"`.
On failure (unknown number, or no access): report it as not found, and do not claim.
Not exercised: the entry fields of `blockedBy` and `subIssues` come from the GraphQL query built into gh, not from a real response. If `blockedBy` comes back as an object, read its `nodes`.

## fingerprint

```bash
set -o pipefail; gh issue view <n> --json title,body --jq '.title + "\n" + .body' | sha256sum | cut -d' ' -f1
```
Read the one line it prints: 64 hex characters, a SHA-256 over the issue's `title` and `body` as `gh` returns them.
On failure: the operation has failed when the command exits non-zero (`pipefail` makes any failing stage count) or prints `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (the hash of empty input). Output on stderr alone is not a failure: gh may print warnings there. Report stderr; the issue has no fingerprint. `/conclave:prd` then records `none` as its fingerprint, and the issue is not pre-approved. Not exercised.

## ready

Open child issues of the epic that have no assignee, no `needs-human` label and no open blocker:
```bash
gh issue list --state open --limit 500 --json number,title,assignees,labels,blockedBy,parent --jq '
  def items: if type == "array" then . else (.nodes // []) end;
  [.[] | select(.parent.number == <epic>) | select((.assignees | items | length) == 0)
   | select(all(.labels | items[]; .name != "needs-human")) | select(all(.blockedBy | items[]; .state != "OPEN")) | {number, title}]'
```
Read `[].number` and `[].title`; `[]` means nothing is ready. On failure: report stderr, and treat the issue as not ready.
Not exercised against GitHub. The jq expression was checked offline with `jq` on hand-written samples, with `blockedBy` both as an array and as `{nodes: [...]}`.

## claim

```bash
gh issue edit <n> --add-assignee @me
```
Confirm with `show`: `assignees[].login` now includes you. On failure: report stderr, and end the run without working the issue. Not exercised.

## note

Write the text to a file outside the project, then run the command. Read the note back with `show` (`comments[].body`).
```bash
gh issue comment <n> --body-file <scratch>/<n>-note.md
```
On failure: report stderr, and keep the note's text in the run report instead. Not exercised.

## close

Only on a CONFIRMED verdict. `gh issue close --comment` takes the text only as a string, so post the reason from a file first, then close:
```bash
gh issue comment <n> --body-file <scratch>/<n>-close.md
gh issue close <n> --reason completed
```
The file's first line begins with `CONFIRMED`, followed by one line of evidence per criterion. Confirm with `show`: `state` is `CLOSED` and `stateReason` is `COMPLETED`.
On failure after the comment was posted: the issue stays open with the verdict on it. Report stderr, and do not post the comment again. Not exercised.

## gate

```bash
gh issue edit <n> --add-label needs-human
gh issue comment <n> --body-file <scratch>/<n>-gate.md
```
The comment gives the trigger or the question. A human releases the gate by removing the label. Agents never remove `needs-human`.
On failure: the issue is not gated. Report stderr, and do not work the issue. Not exercised.

## Mapping

| Concept | On GitHub |
|---|---|
| epic | an issue whose sub-issues are the epic's issues; its number is the epic reference |
| issue | a sub-issue of the epic (`parent.number`) |
| user story | `## User story` section of the body |
| acceptance criteria | `## Acceptance criteria` checkbox list in the body |
| design text | `## Design` section of the body (absent when empty) |
| blocked by | `blockedBy[]` (set with `--blocked-by` on create) |
| human gate | label `needs-human` plus a comment giving the reason |
| claimed | `assignees` includes the run's user |
| closed with verdict | `state` `CLOSED`, `stateReason` `COMPLETED`, a comment beginning with `CONFIRMED` |
