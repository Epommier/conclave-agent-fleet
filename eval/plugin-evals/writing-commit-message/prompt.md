---
name: writing-commit-message
tags: [writing, trigger, train]
runs: 3
max_turns: 3
---
Write a commit message for this change.

I moved the retry logic out of `http_client.py` into a new `retry.py` module, switched it from a fixed 1s sleep to exponential backoff (base 0.5s, cap 8s, max 5 attempts), and made 429 responses honour the Retry-After header. Two tests in `test_http_client.py` were updated, one new test file `test_retry.py` covers the backoff schedule.
