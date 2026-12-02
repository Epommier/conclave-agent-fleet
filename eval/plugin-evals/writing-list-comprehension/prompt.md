---
name: writing-list-comprehension
tags: [writing, no-trigger, train]
runs: 3
max_turns: 3
---
Convert this loop to a list comprehension:

```python
result = []
for n in numbers:
    if n % 2 == 0:
        result.append(n * n)
```
