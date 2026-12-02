---
name: writing-explain-test-failure
tags: [writing, trigger, validation]
runs: 3
max_turns: 3
---
Explain to me why this test fails:

```
def test_average_empty():
    assert average([]) == 0
```

```
def average(xs):
    return sum(xs) / len(xs)
```

Output:
```
FAILED tests/test_stats.py::test_average_empty - ZeroDivisionError: division by zero
  File "stats.py", line 2, in average
    return sum(xs) / len(xs)
```
