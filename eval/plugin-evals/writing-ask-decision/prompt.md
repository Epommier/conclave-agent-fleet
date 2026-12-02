---
name: writing-ask-decision
tags: [writing, trigger, validation]
runs: 3
max_turns: 3
---
I need to pick how we store user uploads before Friday. Option A: keep them on the app server's disk and back up nightly (cheap, already works, but we can't add a second server). Option B: move to S3 (about $40/month, needs a migration script and new IAM keys, scales fine). We expect to add a second app server sometime next year, maybe.

Don't decide for me. Ask me whatever you need to know to recommend one.
