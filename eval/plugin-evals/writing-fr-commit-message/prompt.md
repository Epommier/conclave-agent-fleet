---
name: writing-fr-commit-message
tags: [writing, trigger, train]
runs: 3
max_turns: 3
---
Rédige le message de commit pour ce changement :

```diff
-    timeout = 30
+    timeout = int(os.environ.get("SYNC_TIMEOUT", 30))
     resp = session.get(url, timeout=timeout)
+    resp.raise_for_status()
```

On rendait le timeout configurable et on ne laissait plus passer les erreurs HTTP en silence.
