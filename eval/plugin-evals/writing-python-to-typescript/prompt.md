---
name: writing-python-to-typescript
tags: [writing, no-trigger, validation]
runs: 3
max_turns: 3
---
Translate this Python function to TypeScript:

```python
def chunk(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)]
```
