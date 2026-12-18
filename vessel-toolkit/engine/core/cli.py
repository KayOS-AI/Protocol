"""vessel: make and check KayOS vessels (a folder with a vessel.json, kept in git).

A vessel is three things:
  - its shape, vessel.json: a data file, all of what the vessel is (its version, DID, name and home, its owners,
    and its keys, inputs, loops and outputs). A public record, fine to copy;
  - its engine, engine/: whatever makes the shape real, this one or any other, with all the vessel's own code
    (what its loops run);
  - its contents: its data and its keys' secrets, in $VESSEL_DATA, on the machine it runs on, never in git. The
    shape says what's there (a key's `secret`, an item's `stores`).
The shape alone is enough to rebuild a vessel; the shape and its engine make one ready to run.

  vessel new [<name>.json] [--dir DIR] [--from VESSEL] [--shape-only]
      Make a new vessel from a seed: a vessel.json, as much of it as you have, named <name>.json. The file name is
      the vessel's name; the template fills in what the seed leaves out. If it has a `home` (ssh://user@host, the
      folder defaulting to ~/vessel), the
      vessel's running copy is made on that machine and pushed to (`git push vessel`), and turned on there. The SSH keys that can log in there are
      compared with the owners' ways in (their `public-key`s): any the owners don't declare is reported as drift.
      Without a file, it asks for what the file would hold. The vessel's folder, <name>/, is made next to the
      seed (or in the current folder without one), or in DIR.
      --from VESSEL (a vessel's folder, or its home: ssh://user@host[/folder]) spawns it from that vessel, as last
      committed there: the parent's vessel.json is a seed under this one, all of it but its `did` (the child gets
      its own) and `home` (the seed's, or none); and the parent's engine/, its code with it. --shape-only: the
      shape alone, no engine. Never its contents (data, secrets) or its git history. `new` lists what the child
      still needs: its own secrets, and the addresses that are still the parent's. The README records the parent.
      A vessel's own engine makes vessels too (python3 engine/vessel new <name>.json): without --from, they're
      spawned from the vessel it's in. The engine carries its template (engine/template/) for that.

  vessel run [DIR]                      (the engine)
      Run the vessel's loops until stopped: `every` on a schedule, `file-appears` and `changes` when files do,
      `always` kept running. Picks up every change to the vessel's files (a push) within seconds. While it runs,
      the vessel is ON. It writes ~/.local/state/vessel/<name>/engine.json and a log per loop next to it.

  vessel on [DIR] / vessel off [DIR]
      Turn the vessel on here and keep it on (a cron line restarts `run` if it stops), or turn it off.
      `new` turns it on on its server.

  vessel status [DIR] [--here]
      ON or OFF, each loop's last run, problems and drift. From an owner's machine it asks the server.

  Changes from elsewhere (a newer engine, someone's loop): there's no command for taking them. Spawn a fresh
  vessel from where they are (vessel new --from …, or from the toolkit, the hosted reference), and, to compare like
  with like, one from this vessel too; then bring over what you want, by hand, and commit it. A fresh vessel is
  also a place to try a change first. A running engine notices a new copy of itself and restarts.

  vessel check [DIR]
      Check the shape: vessel.json against its schema (vessel.schema.json), every reference points at something,
      no secrets. Then say what to do next.

  vessel did [DIR] [--where]
      Print the vessel's DID document, made from vessel.json: the owners' Ed25519 SSH keys, and where its outputs
      are published (each output's `url`). For a did:web, setup-starter-ui.sh serves it where the DID says (--where: host, then path).

  vessel mail-in <input> [DIR]          (the mail server's, not yours)
      Take one email on stdin, for an input whose `url` is mailto:, and keep it if it's from an owner: its From is
      an owner's `contact` address, and it carries a valid DKIM signature from that address's domain (or a parent
      of it). It's kept as one file in the input's `stores`, a maildir (new/); anything else is dropped, and every
      message, kept or not, gets a line in ~/.local/state/vessel/<name>/logs/inputs.<input>.log. setup-starter-ui.sh
      sets up the mail server (OpenSMTPD) to hand it the input's mail.

  vessel key <id> [DIR] [--service S] [--account A] [--grants G] [--expires E] [--note N]
      Give the vessel a key: `keys.<id>` in vessel.json says what it is (in git), and the secret itself, read from
      stdin (or asked for, unseen), goes in $VESSEL_DATA/keys/<id> on this machine only, readable by its user
      alone. The key's `secret` points there. For a key that exists already, the secret is replaced (a rolled
      token), and only the fields given change.
"""
import argparse
import sys
from .common import PARTS, display_of, find_root
from .shape import check, load_shape, located
from .did import cmd_did
from .mail import cmd_mail_in, cmd_mail_owners
from .keys import cmd_key
from .make import cmd_new
from .run import cmd_off, cmd_on, cmd_run, cmd_status

def cmd_check(a):
    root = find_root(a.dir)
    doc, shape, problems = load_shape(root)
    if doc is None:
        for p in problems:
            print(f"✗ {located(p)}")
        sys.exit(1)
    more, todos = check(doc, shape)
    problems += more

    print(f"{display_of(doc, root)}  ({doc.get('did') or 'no did'} · vessel.json {doc.get('version') or '?'})")
    print(f"  owners     {', '.join(o.get('name') or '?' for o in shape['owners']) or '—'}")
    print(f"  home       {doc.get('home') or '— (runs where this folder is)'}")
    for part in PARTS:
        print(f"  {part:<10} {', '.join(shape[part]) or '—'}")
    print()
    for p in problems:
        print(f"✗ {located(p)}")
    if not problems:
        print("✓ The shape is sound.")
    if todos:
        print("\nNext:")
        for t in todos:
            print(f"  → {t}")
    sys.exit(1 if problems else 0)


def main():
    p = argparse.ArgumentParser(prog="vessel", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="make a new vessel")
    n.add_argument("identity", nargs="?", help="the seed: a vessel.json named <name>.json")
    n.add_argument("--dir", help="where to make the vessel's folder (default: next to the seed file)")
    n.add_argument("--shape-only", action="store_true", help="spawn the shape alone: no engine")
    n.add_argument("--from", dest="parent_from", metavar="VESSEL",
                   help="spawn it from this vessel (its folder, or its home: ssh://user@host[/folder]), not the template")
    n.set_defaults(fn=cmd_new)
    c = sub.add_parser("check", help="check the shape and say what's next")
    c.add_argument("dir", nargs="?", default=".")
    c.set_defaults(fn=cmd_check)
    r = sub.add_parser("run", help="(engine) run the vessel's loops, in the foreground, until stopped")
    r.add_argument("dir", nargs="?", default=".")
    r.set_defaults(fn=cmd_run)
    on = sub.add_parser("on", help="(engine) turn the vessel on here, and keep it on")
    on.add_argument("dir", nargs="?", default=".")
    on.set_defaults(fn=cmd_on)
    off = sub.add_parser("off", help="(engine) turn the vessel off here")
    off.add_argument("dir", nargs="?", default=".")
    off.set_defaults(fn=cmd_off)
    st = sub.add_parser("status", help="(engine) ON or OFF, each loop's last run, drift; asks the server unless --here")
    st.add_argument("dir", nargs="?", default=".")
    st.add_argument("--here", action="store_true")
    st.set_defaults(fn=cmd_status)
    k = sub.add_parser("key", help="give the vessel a key: described in vessel.json, the secret only on this machine")
    k.add_argument("id", help="the key's name, e.g. cloudflare")
    k.add_argument("dir", nargs="?", default=".")
    for field in ("service", "account", "grants", "expires", "note"):
        k.add_argument(f"--{field}")
    k.set_defaults(fn=cmd_key)
    mi = sub.add_parser("mail-in", help="(the mail server's) keep one email from stdin if it's from an owner")
    mi.add_argument("input", help="the mail input's id")
    mi.add_argument("dir", nargs="?", default=".")
    mi.set_defaults(fn=cmd_mail_in)
    mo = sub.add_parser("mail-owners", help="(setup-starter-ui.sh's) the mail inputs, and the owners' addresses")
    mo.add_argument("dir", nargs="?", default=".")
    mo.set_defaults(fn=cmd_mail_owners)
    dd = sub.add_parser("did", help="print the vessel's DID document, made from vessel.json")
    dd.add_argument("dir", nargs="?", default=".")
    dd.add_argument("--where", action="store_true", help="for a did:web: where it's served (host, then path)")
    dd.set_defaults(fn=cmd_did)
    a = p.parse_args()
    a.fn(a)
