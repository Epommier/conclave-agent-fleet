---
name: writing-manager-status-update
tags: [writing, trigger, train]
runs: 3
max_turns: 3
---
Turn this incident timeline into a status update I can send to my manager.

09:12 alerts: checkout error rate 18%
09:15 on-call (me) paged
09:24 found payment provider returning 502 on card auth
09:31 switched to backup provider via feature flag
09:33 error rate back to 0.4%
10:05 provider confirms outage on their side, resolved 10:40
10:50 switched back to primary
Roughly 600 failed checkouts between 09:12 and 09:33. Customers were not charged.
