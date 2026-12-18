"""Keys: described in vessel.json, the secret only on this machine."""
import os
import sys
from .common import ITEM_ID, SHAPE, data_dir, die, find_root, in_order, name_of, SHAPE_LEVELS, write_json
from .shape import SECRETISH, load_shape

def cmd_key(a):
    """Give the vessel a key: its description in vessel.json's `keys`, its secret in $VESSEL_DATA/keys/<id>."""
    import getpass
    root = find_root(a.dir)
    if not ITEM_ID.fullmatch(a.id):
        die(f"`{a.id}`: a key's id is lowercase letters, digits, '_' or '-' (it becomes a file name)")
    file = root / SHAPE
    doc, shape, problems = load_shape(root)
    broken = [p for p in problems if doc is None or p.startswith("keys:")]
    if broken:
        die(f"{file}: {broken[0]}: fix it first")
    key = dict(shape["keys"].get(a.id) or {})
    new = not key

    # The secret: from stdin when it's piped (the editor passes it so), else asked for without showing it. Never
    # an argument, which other users on the machine could see in the process list.
    secret = (sys.stdin.read() if not sys.stdin.isatty() else getpass.getpass(f"Secret for {a.id} (not shown): ")).strip()
    if not secret:
        die("no secret given: nothing changed")
    if SECRETISH.search(a.id) or any(SECRETISH.search(v or "") for v in (a.service, a.account, a.grants, a.note)):
        die("one of the fields looks like a secret: the secret goes on stdin, never in vessel.json")

    store = data_dir(name_of(root)) / "keys"
    store.mkdir(parents=True, exist_ok=True)
    store.chmod(0o700)
    path = store / a.id
    tmp = store / f".{a.id}.new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(secret + "\n")
    os.replace(tmp, path)

    given = {"service": a.service, "account": a.account, "grants": a.grants,
             "expires": a.expires, "note": a.note}
    if new:
        key = {"service": a.service or a.id, "account": a.account or "",
               "grants": a.grants or "", "expires": a.expires or "", "secret": f"$VESSEL_DATA/keys/{a.id}",
               "note": a.note or "The secret lives only on this machine, never in git."}
        key = {k: v for k, v in key.items() if v != "" or k in ("grants", "expires")}
    else:
        key.update({k: v for k, v in given.items() if v})
        key["secret"] = f"$VESSEL_DATA/keys/{a.id}"
    doc["keys"] = {**shape["keys"], a.id: key}
    write_json(file, in_order(doc), SHAPE_LEVELS)

    print(f"{'Added' if new else 'Updated'} keys.{a.id} in {SHAPE}; its secret is in {path} (only you can read it).")
    for field, what in (("grants", "what it can do"), ("expires", "when it expires (YYYY-MM-DD, or never)")):
        if not key.get(field):
            print(f"  → Say {what} in `{field}`: keys.{a.id} in {SHAPE}")
    print(f"Loops read it from $VESSEL_DATA/keys/{a.id}. Commit {SHAPE}: the secret isn't in it.")
