---
name: writing-time-complexity
tags: [writing, no-trigger, validation]
runs: 3
max_turns: 3
---
What's the time complexity of this? One word / Big-O only.

```python
def has_dup(xs):
    for i in range(len(xs)):
        for j in range(i + 1, len(xs)):
            if xs[i] == xs[j]:
                return True
    return False
```
