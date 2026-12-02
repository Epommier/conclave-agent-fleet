---
name: writing-readme-section
tags: [writing, trigger, train]
runs: 3
max_turns: 3
---
Write a short README section documenting this function for users of our library.

```python
def load_config(path=None, env_prefix="APP_"):
    """Load settings from a TOML file, then override with env vars."""
    path = path or os.environ.get(f"{env_prefix}CONFIG", "config.toml")
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    for key, value in os.environ.items():
        if key.startswith(env_prefix):
            cfg[key[len(env_prefix):].lower()] = value
    return cfg
```
