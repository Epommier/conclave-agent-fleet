---
name: writing-summarise-diff
tags: [writing, trigger, train]
runs: 3
max_turns: 3
---
Can you summarise this diff for me? I'm about to review it and want the gist first.

```diff
--- a/src/cache.py
+++ b/src/cache.py
@@ -12,9 +12,14 @@ class Cache:
     def get(self, key):
-        return self._store.get(key)
+        entry = self._store.get(key)
+        if entry is None:
+            return None
+        if entry.expires_at < time.time():
+            del self._store[key]
+            return None
+        return entry.value

-    def set(self, key, value):
-        self._store[key] = value
+    def set(self, key, value, ttl=300):
+        self._store[key] = Entry(value, time.time() + ttl)
```
