---
name: writing-rename-variable
tags: [writing, no-trigger, validation]
runs: 3
max_turns: 3
---
Rename `x` to `total` in this snippet and return only the code, no explanation.

```go
x := 0
for _, item := range cart {
    x += item.Price * item.Qty
}
return x
```
