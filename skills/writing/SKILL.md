---
name: writing
description: Writing rules for any text a human will read (end-of-turn reports, replies, summaries, questions to the user, commit messages, PR descriptions and docs) in any language. Load it before writing the final message of a task, before asking the user a question, and before writing a commit, PR or doc. Gives the report shape (outcome first, how it was verified, what needs the user, what was not checked), rules for questions, commits and PRs, and a self-check against AI-writing tells. Not for code, figures or diagrams, and skip it when the whole reply is code or data the user asked for (a code edit or conversion, a docstring or code comment, a regex, corrected JSON or config, a sorted list).
---

# writing

## The principle

The No AI Slop manifesto (https://www.slopmanifesto.com/) puts it in one line: "Slop is when we put less effort into producing something than we ask the consumer to spend understanding it." Human time and attention is the scarce resource; agent tokens are cheap.

So every line you send carries something the reader needs. You do the compressing, ordering and checking, so the reader does not have to.

## Scale to stakes

Length follows what the reader must know to act, not the effort you spent. A trivial change gets one to three lines. A risky or surprising result gets its evidence: the failing output, the number, the file:line. A long session can end in a short report.

## Report shape

For end-of-turn reports, status updates and summaries, write in this order:

1. **Outcome**, in the first sentence: done, partly done or blocked, and what now works.
2. **How it was verified**: the command, test or check you ran, with honest denominators ("ran 3 of 8 endpoints", "unit tests pass; the integration suite was not run").
3. **What needs the human**: decisions, actions, risks. State them early and on their own line, so they cannot be missed.
4. **What was not checked or was skipped**, and why.

Add details after that only if the reader needs them to act or review. Point to code as `path/file.py:42`. Start with the outcome and stop after the last fact the reader needs.

## Questions to the human

A question costs the human a context switch, so make each one cheap to answer.

- Ask only what the code, docs and context cannot answer, and only when the answer changes what you do.
- Make each question stand on its own: name the file, setting or behaviour, and say what you found.
- Give the options with the consequence of each, and a recommended default.

## Own it

Do the thinking before you write; the reader should get conclusions, not your search. State the assumptions you made. Say plainly which one or two things you are unsure of, and write the rest with confidence. Claim only what you verified; when you inferred something, say it was inferred.

## Commits, PRs and docs

- **Commit**: the subject says what changed; the body says why, and anything a future reader of `git log` needs.
- **PR description**: what changed, why, how it was verified, what reviewers should look at closely, and what was not tested.
- Keep the agent attribution trailer or line the repo or harness requires. When an agent wrote it, say so, and check the parts that matter yourself (manifesto Resolution 6).
- **Docs** are for their future reader. Describe how the thing works now, not the history of the session that produced it.

## Precedence and scope

When another skill or the harness prescribes a final-message structure (sections, order, closing lines), follow that structure; this skill governs the prose inside it.

Write in the human's language. The rules are language-neutral; `references/tells.md` has English and French phrase lists.

These rules cover prose. Figures, diagrams, data tables, code blocks and quoted text keep their own conventions.

## Examples

**End-of-turn report.** Before:

> Great question! I've completed a comprehensive refactor of the authentication module. First, I explored the codebase to understand the existing structure. Then I carefully restructured the token handling to be more robust and maintainable.
>
> **Key takeaways:**
> - **Security**: Token handling is now more robust
> - **Maintainability**: The code is cleaner
>
> In summary, the authentication module has been successfully refactored!

After:

> Done: expired refresh tokens now return 401 instead of 500 (`auth/tokens.py:88`).
> Verified: `pytest tests/auth` passes, 42 tests, including a new one for the expired-token case.
> Needs you: the fix changes the error body from `{"error": "internal"}` to `{"error": "token_expired"}`; the mobile client may parse the old one.
> Not checked: the admin login path, which uses its own token store.

**Question.** Before:

> What would you like me to do about the config?

After:

> `config/prod.yaml` sets `retry_limit: 0`, which disables the retry logic this task adds. Options: (a) set it to 3, the value staging uses, so retries work in prod after deploy; (b) leave it at 0, so the feature ships off in prod and you turn it on later. I recommend (a) unless the 0 was deliberate.

## Final step: self-check

Before you send, reread the draft as the reader.

1. Check it against `references/tells.md`. One tell proves nothing; a cluster in one passage means rewrite that passage.
2. Swap test: if a paragraph would fit unchanged under someone else's question, it says nothing specific. Replace it with the specific fact or cut it.
3. Could the reader act on this without a follow-up question? If not, add the missing fact.
