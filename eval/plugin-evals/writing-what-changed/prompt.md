---
name: writing-what-changed
tags: [writing, trigger, train]
runs: 3
max_turns: 3
---
We paired on this earlier and I lost track. Here's where the function started and where it ended up. What did you change, and why does it matter?

Before:
```js
function getUser(id) {
  return fetch(`/api/users/${id}`).then(r => r.json());
}
```

After:
```js
async function getUser(id) {
  const r = await fetch(`/api/users/${encodeURIComponent(id)}`);
  if (!r.ok) throw new Error(`getUser ${id}: ${r.status}`);
  return r.json();
}
```
