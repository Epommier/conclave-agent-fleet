# Ticketing

Adapted from the `to-tickets` skill in Matt Pocock's skills repository (github.com/mattpocock/skills, MIT).

Tracker-neutral rules for turning a PRD into one epic of issues. Tracker commands live only in
`${CLAUDE_PLUGIN_ROOT}/guidance/trackers/`; this file names operations, never commands.

## Slices

- Each issue is a tracer-bullet vertical slice: a narrow but complete path through every layer
  it needs, demoable or verifiable on its own.
- Size each issue to fit one fresh agent context: one story of a `/conclave:implement` run.
- Prefactoring comes first, as its own issue: make the change easy, then make the easy change.
- A wide mechanical refactor uses expand–contract issues (add the new form, migrate the
  callers, remove the old form) instead of vertical slices.
- Prefer few issues. Do not split what one run can do.

## Issue content

Each issue, in this order:
1. **Title.** Imperative; says what exists afterwards.
2. **User story.** "As a <actor>, I want <feature>, so that <benefit>." One per issue, and
   only a story that carries a real requirement. No filler stories: a prefactor or chore issue
   says "Enabler for <issue>" instead.
3. **What to build.** Behaviour only. No file paths, no code.
4. **Acceptance criteria.** Checkable statements a verifier can confirm or refute from
   outside. Each one observable: a command, a test, or a visible behaviour.
5. **Blocked by.** Other issues of this epic, or none.
6. **Design text.** The PRD's decision candidates that belong to this issue, with their
   options. Empty when none.

## Coverage check

Before showing the draft, confirm each line; fix the draft until all hold:
- every requirement in the PRD's Solution and Implementation decisions is covered by some
  issue's acceptance criteria;
- every issue traces back to the PRD;
- the blocking edges contain no cycle;
- at least one issue is unblocked.

## Human gates

An issue gets a human gate when its work hits an independent-review trigger of the
orchestration guidance: security or trust; a destructive, irreversible or external mutation;
a data, schema or serialization migration; a release. A gated issue is never picked by an
unattended run until a human resolves the gate. The gate's reason names the trigger.

## Approval

Show the drafted issues in normal output:
- a table: key, title, user story, blocked by, gate;
- then each issue's acceptance criteria.

Then one `AskUserQuestion`, header `Tickets`, with two options: `Create the issues
(Recommended)` and `Stop here`. The question says that this is the single approval of the
epic: after it, issues are worked without a per-issue plan approval by a human, and this holds
only while an issue is unchanged since this approval. For GitHub, creating issues is visible
to others: the question names the repository the issues will be created in. End the turn on
the question.

- Free text is a revision: redraft, run the coverage check, show again, re-ask. Never re-ask
  an unchanged draft.
- `Stop here` → leave `### Tickets` empty, keep `## Next` as it was, and end with the report
  path.

## Create

On approval, read `${CLAUDE_PLUGIN_ROOT}/guidance/trackers/<tracker>.md` (`beads.md` or
`github.md`). Both files expose the same nine operations by these exact names: `setup`,
`create-graph`, `show`, `fingerprint`, `ready`, `claim`, `note`, `close`, `gate`.

Main itself runs, exactly as that file gives them, in this order:
1. `setup`.
2. `create-graph`: one epic, the issues as its children, the blocking edges, and the gates
   via `gate`.

If any command fails, stop, report what was created, and do not retry blindly.

## Record

Take the epic and issue references from the output of `create-graph`, never from a later
listing, in one canonical form per tracker: on GitHub the bare issue number (`12`: the last
path segment of the URL `create-graph` prints, no `#`, no URL); on Beads the id exactly as
`create-graph` prints it. Run `fingerprint` on each of those issues; when it fails, that
issue's fingerprint is `none`.

Fill the PRD's `### Tickets` section in exactly this form:

```markdown
### Tickets
Tracker: <beads | github>
Repository: <GitHub nameWithOwner | absolute path of the Beads project root>
Epic: <epic reference>
- <issue reference> | <fingerprint> | <gate trigger, or none> | <user story>
```

`Repository` is the `nameWithOwner` read at `setup` (GitHub) or the absolute path of the
project root (Beads). `<gate trigger>` names the independent-review trigger of an issue gated
at ticketing (see Human gates), `none` otherwise.

Then run `show` on the epic and `ready`, only to report which issues are ready.

This section is the approval record `/conclave:implement` checks. It is written once, here,
and never edited by a skill afterwards.
