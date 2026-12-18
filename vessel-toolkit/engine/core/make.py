"""Making vessels: `new`, from the template or spawned from another vessel."""
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from .common import ENGINE, ENGINE_FROM, KIT, NAME, PARTS, PUBLIC_KEY, SCHEMA, SHAPE, TEMPLATE, VERSION, die, engine_version, find_root, in_order, run, schema_file, server_of, slug, heartbeat_url, SHAPE_LEVELS, write_json

# The colours a new vessel's editor can wear (the rim around its window, in .vscode/settings.json): one is picked at
# random, so each vessel's window looks like itself. Each is light enough for the dark text (#191817) on top of it.
PALETTE = (
    "#3ebb6d",  # KayOS green
    "#5ccf9e",  # mint
    "#3cc4c0",  # teal
    "#4cb8e6",  # sky
    "#6b9ff2",  # cornflower
    "#9b8cf2",  # lavender
    "#c77ddb",  # orchid
    "#e86a9e",  # pink
    "#e5625c",  # coral
    "#f0907a",  # salmon
    "#e8833a",  # orange
    "#f2c230",  # yellow
    "#9ccc4a",  # lime
    "#c9a27a",  # tan
    "#a3b4c7",  # slate
    "#d9d0c1",  # sand
)


# --- new ---------------------------------------------------------------------------------------------------------

def ask(question):
    try:
        return input(question).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        sys.exit(1)


def public_key_entry(path):
    """An owner's way in from a .pub file: only the key type and the key, never the comment (user@machine)."""
    parts = Path(path).expanduser().read_text().split()
    key = " ".join(parts[:2])
    if not PUBLIC_KEY.fullmatch(key):
        die(f"{path} isn't an SSH public key")
    return {"public-key": key}


def identity_from_questions():
    """No seed file: ask for what one would hold, and build it. Returns (folder, identity)."""
    name = ask("Name your vessel: ")
    owner = ask("Your name (its first owner): ")
    contact = ask("How to contact you (an email): ")
    host = ask("Server it runs on (user@host, or empty for this machine only): ")
    entry = []
    if host:
        default = "~/.ssh/id_ed25519.pub"
        pub = ask(f"Your SSH public key, which gets you in (Enter for {default}): ") or default
        entry.append(public_key_entry(pub))
    identity = {**({"home": f"ssh://{host}"} if host else {}),
                "name": name,
                "owners": [{"name": owner, "type": "person", "contact": contact, "entry": entry}]}
    return slug(name), identity


def local_did():
    """A DID for a vessel that publishes its identity nowhere: did:local, random, made once at `vessel new`. Unique
    and stable, and resolvable by no one else. Replace it with a did:web (or any method) once the vessel publishes
    one."""
    import base64
    import secrets
    return "did:local:" + base64.b32encode(secrets.token_bytes(15)).decode().lower()


def fill_look(text, colour):
    """Fill a .vscode/settings.json template's {{colour}} with `colour`."""
    return text.replace("{{colour}}", colour)


SKIP = {"__pycache__", ".DS_Store"}


def engine_files():
    """What `new` puts in a vessel's engine/ when it's made from the toolkit: {path in engine/: (bytes, mode)}.
    The whole engine folder (the entry point, core/, the template), the schema, and, written into
    core/common.py, the version it came from. A vessel spawned from another gets its parent's engine/ instead."""
    files = {}
    for f in sorted(ENGINE.rglob("*")):
        rel = f.relative_to(ENGINE)
        if f.is_file() and not SKIP & set(rel.parts):
            files[str(rel)] = (f.read_bytes(), f.stat().st_mode & 0o777)
    common = files["core/common.py"]
    files["core/common.py"] = (common[0].replace(b"\nENGINE_FROM = None\n",
                                                 f"\nENGINE_FROM = {engine_version()!r}\n".encode(), 1), common[1])
    schema = schema_file()
    if schema and SCHEMA not in files:
        files[SCHEMA] = (schema.read_bytes(), 0o644)
    return files


def copy_engine(root):
    """Put the toolkit's engine in a vessel on this machine, at engine/."""
    for name, (data, mode) in engine_files().items():
        dest = root / "engine" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        dest.chmod(mode)


def engine_version_in(engine):
    """The version an engine folder records (its ENGINE_FROM), or None: none recorded, or no engine."""
    for f in (engine / "core" / "common.py", engine / "vessel"):   # this layout; and the older, one-file engine
        if f.is_file():
            m = re.search(r"^ENGINE_FROM = '([^']*)'$", f.read_text(), re.M)
            if m:
                return m.group(1)
    return None


def genesis(a, identity, folder, root):
    """The genesis section of a new vessel's README: everything known about the moment it was made. Written once, by
    `vessel new`, and never updated: a record of how the vessel began."""
    import getpass
    import hashlib
    import pwd
    import platform
    import socket
    git = lambda *args, cwd=KIT: subprocess.run(["git", "-C", str(cwd), *args], text=True,
                                                capture_output=True).stdout.strip()
    sha = lambda data: hashlib.sha256(data).hexdigest()
    now = time.time()
    try:   # the account's full name, as the system has it (`id -F` on a Mac; the GECOS field on Linux)
        full = pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0].strip()
    except KeyError:
        full = ""
    try:
        import importlib.metadata
        validator = "jsonschema " + importlib.metadata.version("jsonschema")
    except Exception:
        validator = "jsonschema not installed"
    schema = schema_file() or KIT.parent / SCHEMA
    dirty = "" if ENGINE_FROM else git("status", "--porcelain", "--", ".")
    commit = "" if ENGINE_FROM else git("rev-parse", "HEAD")
    seed = Path(a.identity).expanduser().resolve() if a.identity else None
    server = server_of(identity, folder)
    rows = [
        ("When", f"{time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime(now))} "
                 f"({time.strftime('%Y-%m-%d %H:%M:%S %Z', time.localtime(now))} where it was made)"),
        ("DID", f"`{identity['did']}`" + (" (made by `vessel new`: none in the seed)" if a.made_did else "")),
        ("Name", identity.get("name") or f"(none: the folder's, `{folder}`)"),
        ("Folder", f"`{root}`"),
        ("Runs", f"on `{server[0]}`, in `{server[1]}` (its `home`)" if server else "where its folder is (no `home`)"),
        ("From", f"the seed `{seed}`" if seed else "answers to `vessel new`'s questions (no seed)"),
        ("Seed SHA-256", f"`{sha(seed.read_bytes())}`" if seed else "—"),
        ("Command", f"`{' '.join(shlex.quote(x) for x in sys.argv)}`, in `{Path.cwd()}`"),
        ("Account", f"`{getpass.getuser()}`" + (f" ({full})" if full else "") + f" on `{socket.gethostname()}`"),
        ("System", f"{platform.system()} {platform.release()} ({platform.machine()}), "
                   f"{platform.python_implementation()} {platform.python_version()}"),
        ("Shape", f"`vessel.json` version {identity.get('version') or '?'}"),
        ("Schema", f"`{SCHEMA}`, SHA-256 `{sha(schema.read_bytes())}`" if schema.is_file() else "none"),
        ("Validator", validator),
        ("Engine", "none: only the shape was copied (--shape-only)" if a.shape_only else
                   f"`{a.engine_version or 'unrecorded'}`" + (", the parent's" if a.parent else "")),
        ("Toolkit", f"none: made by a vessel's own engine, `{ENGINE}`" if ENGINE_FROM else
                    f"`{KIT}`, commit `{commit or 'unknown'}`" + (f" on `{git('rev-parse', '--abbrev-ref', 'HEAD')}`"
                    if commit else "") + (", with uncommitted changes" if dirty else "")),
        ("Toolkit remote", "—" if ENGINE_FROM else f"`{git('remote', 'get-url', 'origin')}`" if git("remote") else "none"),
        ("Template", f"`{TEMPLATE}`"),
    ]
    if a.parent:   # spawned: its parent, in place of the template's sections
        p = a.parent
        rows[-1:] = [("Parent", f"`{p['did']}`" + (f" ({p['name']})" if p["name"] else "")),
                     ("Parent commit", f"`{p['commit']}`, read from `{p['where']}`"),
                     ("Inherited", "the parent's shape, its vessel.json less its `did` and `home`, as the seed "
                                   "under this one" + ("" if a.shape_only else "; and its engine, engine/, with its "
                                   "code") + ". README and editor look: from the template")]
    out = [f"Made by `vessel new`" + (", spawned from another vessel." if a.parent else "."), "",
           "| | |", "|---|---|"] + [f"| {k} | {v.replace('|', chr(92) + '|')} |" for k, v in rows]
    if seed:
        out += ["", "<details><summary>Original seed JSON file</summary>", "", "```json",
                seed.read_text().rstrip("\n"), "```", "", "</details>"]
    return "\n".join(out)


# A parent's files that are neither its shape nor its engine: made fresh for every vessel, or not the vessel's.
FRESH = {".git", "README.md", "AGENTS.md", ".vscode"}
# What's this one vessel's own, not its shape: a child can't share it. It gets its own `did`, its own `home` from
# its seed or none, its own `heartbeat`, and its own `owners` from its seed: who can act on the parent isn't who
# can act on the child.
OWN = ("did", "home", "heartbeat", "owners")


def fetch_parent(source, tmp):
    """Check out what `source` (a vessel's folder, or its home: ssh://user@host[/folder]) last committed, into tmp.
    Returns (its vessel.json, the commit, a description of where it came from)."""
    server = server_of({"home": source}, "")
    if server:
        host, path = server
        url = f"ssh://{host}/{path}" if path.startswith("~") else f"ssh://{host}{path}"
        where = source
    else:
        root = find_root(source)
        if subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True).returncode:
            die(f"{root} has nothing committed: a child inherits what its parent committed")
        if subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True).stdout:
            print(f"(Uncommitted changes in {root} aren't inherited: only what it last committed.)")
        url, where = f"file://{root}", str(root)
    r = subprocess.run(["git", "clone", "-q", "--depth", "1", url, str(tmp)], capture_output=True, text=True)
    if r.returncode:
        die(f"can't read the parent at {where}: {r.stderr.strip()}")
    try:
        doc = json.loads((tmp / SHAPE).read_text())
    except (OSError, json.JSONDecodeError) as e:
        die(f"the parent at {where} has no readable {SHAPE} ({e})")
    if not isinstance(doc, dict) or doc.get("version") != VERSION:
        die(f"the parent's {SHAPE} is version {doc.get('version') if isinstance(doc, dict) else '?'}; this toolkit "
            f"makes {VERSION}: spawn it with an engine that makes {doc.get('version') if isinstance(doc, dict) else 'that'}")
    commit = subprocess.run(["git", "-C", str(tmp), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return doc, commit, where


def inherit(parent, seed):
    """The parent's vessel.json as a seed: all of it but what names the parent itself (OWN). Returns it, and what
    the child still needs, one line each: its own secrets, and the addresses it has from the parent (outputs'
    `url`, a mail input's address) unless the seed gives its own."""
    shape = {k: v for k, v in parent.items() if k not in OWN and k != "$schema"}
    needs = []
    if parent.get("owners") and not seed.get("owners"):
        needs.append("owners: none yet (not the parent's); say who can act on it")
    if parent.get("home") and "home" not in seed:
        needs.append(f"home: none (the parent's: {parent['home']}); it runs where its folder is until you give it one")
    for section, field, what in (("keys", "secret", None), ("inputs", "url", "mailto:"), ("outputs", "url", "")):
        if section in seed or not isinstance(parent.get(section), dict):
            continue
        for id_, item in parent[section].items():
            if not isinstance(item, dict) or field not in item:
                continue
            if section == "keys":
                needs.append(f"keys.{id_}: its own secret (vessel key {id_}, where the vessel runs: the loops that "
                             "read it start then)")
            elif str(item[field]).lower().startswith(what):
                needs.append(f"{section}.{id_}.url: still the parent's ({item[field]})")
    return shape, needs


def cmd_new(a):
    if ENGINE_FROM and not a.parent_from:   # a vessel's own engine makes vessels like the vessel it's in
        a.parent_from = str(KIT)
    if a.identity:
        seed = Path(a.identity).expanduser()
        if not seed.is_file():
            die(f"no seed file at {seed}")
        try:
            identity = json.loads(seed.read_text())
        except json.JSONDecodeError as e:
            die(f"{seed} isn't valid JSON: {e}")
        if not isinstance(identity, dict):
            die(f"{seed} isn't a vessel.json: it's a JSON object")
        folder = seed.stem
    elif sys.stdin.isatty():
        folder, identity = identity_from_questions()
    else:
        die("give a seed file: vessel new <name>.json")

    # The template's vessel.json fills in whatever the seed leaves out (its version, the empty sections, the status
    # page); what the seed says wins, a whole field at a time. Without a `did`, the vessel gets a did:local.
    # Spawned from a parent, the parent's vessel.json is a seed too, under this one: the child is shaped like it.
    template = json.loads((TEMPLATE / SHAPE).read_text())
    a.parent = None
    if a.parent_from:
        import tempfile
        import atexit
        tmp = Path(tempfile.mkdtemp(prefix="vessel-parent-"))
        atexit.register(shutil.rmtree, tmp, True)   # gone when `new` ends, made or not
        checkout = tmp / "parent"
        parent, commit, where = fetch_parent(a.parent_from, checkout)
        shape, needs = inherit(parent, identity)
        template.update(shape)
        a.parent = {"did": parent.get("did"), "name": parent.get("name"), "commit": commit, "where": where,
                    "checkout": checkout, "needs": needs,
                    "left": sorted(f.name + ("/" if f.is_dir() else "") for f in checkout.iterdir()
                                   if f.name not in FRESH | {SHAPE, "engine"})}
    # Its engine: the parent's (as committed), or, made from the template, the toolkit's. None with --shape-only.
    if a.shape_only:
        a.engine_version = None
    elif a.parent:
        a.engine_version = engine_version_in(a.parent["checkout"] / "engine")
    else:
        a.engine_version = engine_version()
    seeded_outputs = "outputs" in identity
    identity = in_order({**template, **identity})
    a.made_did = "did" not in identity
    # Its heartbeat: next to its status page, public if the seed gave that page an https:// url of its own (a url it
    # has from its parent is still the parent's), else on its own machine.
    if "heartbeat" not in identity:
        beat = heartbeat_url(identity, public=seeded_outputs or not a.parent)
        if beat:
            identity["heartbeat"] = beat
    identity.setdefault("did", local_did())
    identity["$schema"] = template["$schema"]   # the vessel's own copy, whatever schema the seed was written against
    identity = in_order(identity)
    if not NAME.fullmatch(folder):
        die(f"`{folder}`: the vessel's folder is named after its seed file, so the file's name is lowercase letters, "
            "digits, '.', '_' or '-' (then .json)")
    # The vessel's folder goes next to its seed file (or here, without one), unless --dir says otherwise.
    base = a.dir or (Path(a.identity).expanduser().parent if a.identity else Path.cwd())
    root = Path(base).expanduser().resolve() / folder
    if root.exists():
        die(f"{root} already exists")
    server = server_of(identity, folder)
    if server:   # fail before making anything locally
        host, path = server
        run("ssh", host, f"set -e; test ! -e {path}; git init -q -b main {path}; "
                         f"git -C {path} config receive.denyCurrentBranch updateInstead")

    shutil.copytree(TEMPLATE, root)
    readme = root / "README.md"
    readme.write_text(readme.read_text().replace("{{name}}", identity.get("name") or folder)
                      .replace("{{genesis}}", genesis(a, identity, folder, root)))
    look = root / ".vscode" / "settings.json"
    look.write_text(fill_look(look.read_text(), random.choice(PALETTE)))
    write_json(root / SHAPE, identity, SHAPE_LEVELS)
    # The vessel carries its engine, in plain sight, so nothing needs installing: not in the editor, and not on the
    # server. Shape and engine together make a vessel ready to run; the shape alone, one to build an engine for.
    if not a.shape_only:
        if a.parent:
            if (a.parent["checkout"] / "engine").is_dir():
                shutil.copytree(a.parent["checkout"] / "engine", root / "engine")
        else:
            copy_engine(root)
    run("git", "init", "-q", "-b", "main", cwd=root)
    run("git", "add", "-A", cwd=root)
    run("git", "commit", "-q", "-m", f"A new vessel: {identity.get('name') or folder}", cwd=root)
    print(f"Made {root}  ({identity['did']})")
    if a.parent:
        print(f"Spawned from {a.parent['name'] or a.parent['did']} ({a.parent['where']}, commit {a.parent['commit'][:12]})."
              + ("" if not a.parent["needs"] else " What it had that this one still needs:"))
        for n in a.parent["needs"]:
            print(f"  {n}")
        if a.parent["left"]:
            print(f"Not copied: {', '.join(a.parent['left'])}: neither its shape (vessel.json) nor its engine (engine/).")
    if not (root / "engine" / "vessel").is_file():
        print("It has no engine: only its shape. Give it one (engine/), or run one against it.")

    if server and not (root / "engine" / "vessel").is_file():
        die(f"it has a home ({identity['home']}) but no engine to run there: give it one, then git push")
    if server:
        host, path = server
        run("git", "remote", "add", "vessel", f"ssh://{host}/{path}" if path.startswith("~") else f"ssh://{host}{path}", cwd=root)
        run("git", "push", "-q", "-u", "vessel", "main", cwd=root)
        print(f"Pushed to {host}:{path}  (from now on: git push)")
        run("ssh", host, f"cd {path} && python3 engine/vessel on")
    else:
        print("No `home`: it stays on this machine.")
    print(f"\nNext: cd {root} && python3 engine/vessel check")
