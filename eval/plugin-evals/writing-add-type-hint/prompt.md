---
name: writing-add-type-hint
tags: [writing, no-trigger, train]
runs: 3
max_turns: 3
---
Add type hints to this function. Return only the code.

```python
def merge_counts(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = out.get(k, 0) + v
    return out
```
