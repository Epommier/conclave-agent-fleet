---
name: writing-docstring
tags: [writing, no-trigger, train]
runs: 3
max_turns: 3
---
Write a docstring for this function and give me the function back with it in place.

```python
def clamp(value, low, high):
    if low > high:
        raise ValueError("low must be <= high")
    return max(low, min(value, high))
```
