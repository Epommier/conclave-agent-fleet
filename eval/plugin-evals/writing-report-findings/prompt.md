---
name: writing-report-findings
tags: [writing, trigger, train]
runs: 3
max_turns: 3
---
I asked a teammate to dig into why the nightly export is slow and they sent me these raw notes. Report back what was found, I don't have time to parse them.

- export job 02:00, finished 05:47 (was ~40 min in Oct)
- row count up 8% month over month, not enough to explain it
- EXPLAIN on orders query: seq scan on orders, 41M rows
- index orders_created_at_idx dropped in migration 0087 (Nov 14), by mistake? migration was meant to drop orders_created_idx (old dup)
- recreated index on a staging copy: export 38 min
- haven't touched prod
