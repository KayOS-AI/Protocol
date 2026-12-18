# Spawn a vessel

Make a new vessel: from this one (it inherits this vessel's engine, and its shape as a starting point), or from the template.

1. **Write a seed**: a `<name>.json` next to where the new vessel's folder should go, with as much of its vessel.json as is known: at least its `name` and its `owners` (a child never gets its parent's), and its `home` (`ssh://user@host`) if it should run on a server.
2. **Spawn it:**

   ```sh
   python3 engine/vessel new <path>/<name>.json              # from this vessel
   python3 engine/vessel new <path>/<name>.json --from <vessel> # from another one (a folder, or ssh://user@host)
   ```

   The child gets its own `did` and `heartbeat`, and the owners and `home` its seed gives. From the parent: its engine, and the rest of its shape (its keys as entries, which keys it uses, never their secrets; its inputs, loops and outputs). Never its data, secrets or git history. With a `home`, it's set up on that machine and turned on there.
3. **Finish it:** `new` lists what the child still needs, usually its own keys ([add-key.md](add-key.md)) and the addresses still pointing at the parent. Then `python3 engine/vessel check` in its folder.
