---
name: writing-fr-log-summary
tags: [writing, trigger, validation]
runs: 3
max_turns: 3
---
Fais-moi un résumé de ce que montre ce log :

```
2026-11-30 03:00:01 INFO  backup started db=prod
2026-11-30 03:00:02 INFO  snapshot requested
2026-11-30 03:14:47 WARN  snapshot slow, 14m elapsed
2026-11-30 03:30:02 ERROR snapshot timeout after 30m
2026-11-30 03:30:02 INFO  retry 1/3
2026-11-30 03:41:19 INFO  snapshot complete size=212GB
2026-11-30 03:58:40 INFO  upload complete bucket=backups-eu
2026-11-30 03:58:41 INFO  backup finished status=ok duration=58m
```
