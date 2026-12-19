# Spawn a vessel

A new vessel grows from a seed. This takes two steps, often done by two different people.

1. **Generate a seed** (the parent's side): a copy of this vessel's structure, made from what it last committed.

   ```sh
   python3 engine/vessel seed <path>/<name>.json                 # its shape
   python3 engine/vessel seed <path>/<name>.json --with-engine   # and its engine: a <name>.seed/ folder
   ```

   The seed holds the vessel's shape, named `<name>`: its keys as entries (never their secrets), and its inputs, loops and outputs. It leaves out what's this vessel's own: `did`, `home`, `heartbeat`, `owners`, its outputs' `url`s and a mail input's address. It never holds data, secrets or git history. A seed is plain files: whoever plants it can read all of it first, and doesn't need to trust this vessel. Leave the engine out unless its code is the point, because code has to be trusted, not just read.

2. **Plant it** (the side of whoever will take care of it), with their own engine:

   ```sh
   python3 engine/vessel new <path>/<name>.json      # or <path>/<name>.seed
   ```

   The new vessel is made from the seed alone, with the engine that runs `new`. It gets its own `did` and `heartbeat`. Before planting, add `owners` (who answers for it) and a `home` (`ssh://user@host`) if it should run on a server. With a `home`, the vessel is set up on that machine and turned on there. If the seed carries an engine, `new` doesn't use it. To plant with that engine, read it first, then run it yourself: `python3 <name>.seed/engine/vessel new <name>.seed`.

3. **Finish it:** `new` lists what the vessel still needs: owners, each key's own secret ([add-key.md](add-key.md)), and any code its loops name that isn't there. Then run `python3 engine/vessel check` in its folder.
