"""Making vessels: `seed`, a copy of a vessel's structure, and `new`, which plants a seed."""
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
    core/common.py, the version it came from. Run from a vessel's own engine, it's that engine: the one that plants."""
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
    seed = a.seed_file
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
        ("Engine", "none: only the shape (--shape-only)" if a.shape_only else
                   f"`{a.engine_version or 'unrecorded'}`, the engine that planted it" +
                   (": the seed's own" if a.own_engine else "")),
        ("Seed's engine", "none" if not a.carried else "used" if a.own_engine else
                          "carried by the seed, not used"),
        ("Toolkit", f"none: made by a vessel's own engine, `{ENGINE}`" if ENGINE_FROM else
                    f"`{KIT}`, commit `{commit or 'unknown'}`" + (f" on `{git('rev-parse', '--abbrev-ref', 'HEAD')}`"
                    if commit else "") + (", with uncommitted changes" if dirty else "")),
        ("Toolkit remote", "—" if ENGINE_FROM else f"`{git('remote', 'get-url', 'origin')}`" if git("remote") else "none"),
        ("Template", f"`{TEMPLATE}`"),
    ]
    out = ["Made by `vessel new`" + (", planted from a seed." if seed else "."), "",
           "| | |", "|---|---|"] + [f"| {k} | {v.replace('|', chr(92) + '|')} |" for k, v in rows]
    if seed:
        out += ["", "<details><summary>Original seed JSON file</summary>", "", "```json",
                seed.read_text().rstrip("\n"), "```", "", "</details>"]
    return "\n".join(out)


# --- seed --------------------------------------------------------------------------------------------------------

# A parent's files that are neither its shape nor its engine: made fresh for every vessel, or not the vessel's.
FRESH = {".git", "README.md", "AGENTS.md", ".vscode"}
# What's this one vessel's own, not its shape: a seed never carries it. A planted vessel gets its own `did`, its own
# `home` (or none), its own `heartbeat`, and its own `owners`: who can act on the parent isn't who can act on the child.
OWN = ("did", "home", "heartbeat", "owners")
# A seed that carries its engine is a folder, <name>.seed/, holding its vessel.json and engine/. Without, <name>.json.
SEED_DIR = ".seed"


def seed_name(path):
    """A seed's vessel name: its file's name less .json, or its folder's less .seed."""
    name = Path(path).name
    for ext in (".json", SEED_DIR):
        if name.endswith(ext):
            return name[:-len(ext)]
    return name


def loop_files(shape):
    """The files the loops an engine runs (`runs-on` server or cron) name in their `run`: {loop id: [paths]}. A
    path is relative to the vessel's folder, e.g. engine/digest.py, alone or in a command."""
    out = {}
    for id_, loop in (shape.get("loops") or {}).items():
        if not isinstance(loop, dict) or loop.get("runs-on", "server") not in ("server", "cron"):
            continue
        run_ = str(loop.get("run", ""))
        try:
            words = shlex.split(run_)
        except ValueError:
            words = run_.split()
        files = [w for w in words if ("/" in w or w == run_.strip()) and "://" not in w
                 and not w.startswith(("/", "-", "$", "~"))]
        if files:
            out[id_] = files
    return out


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
            die(f"{root} has nothing committed: a seed is made from what a vessel last committed")
        if subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True).stdout:
            print(f"(Uncommitted changes in {root} aren't in the seed: only what it last committed.)")
        url, where = f"file://{root}", str(root)
    r = subprocess.run(["git", "clone", "-q", "--depth", "1", url, str(tmp)], capture_output=True, text=True)
    if r.returncode:
        die(f"can't read the vessel at {where}: {r.stderr.strip()}")
    try:
        doc = json.loads((tmp / SHAPE).read_text())
    except (OSError, json.JSONDecodeError) as e:
        die(f"the vessel at {where} has no readable {SHAPE} ({e})")
    if not isinstance(doc, dict) or doc.get("version") != VERSION:
        die(f"the vessel's {SHAPE} is version {doc.get('version') if isinstance(doc, dict) else '?'}; this engine "
            f"reads {VERSION}: make its seed with an engine that reads that")
    commit = subprocess.run(["git", "-C", str(tmp), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return doc, commit, where


def seed_shape(parent, name):
    """A vessel's vessel.json as a seed named `name`: all of it but what's the vessel's own (OWN, and the addresses
    that are its own: its outputs' `url`, a mail input's address). Returns the seed, and what was left out."""
    shape = {k: v for k, v in parent.items() if k not in OWN and k != "$schema"}
    left = [f"`{k}`" for k in OWN if k in parent]
    for section, own in (("outputs", lambda url: True), ("inputs", lambda url: str(url).lower().startswith("mailto:"))):
        if not isinstance(shape.get(section), dict):
            continue
        items = {}
        for id_, item in shape[section].items():
            if isinstance(item, dict) and "url" in item and own(item["url"]):
                item = {k: v for k, v in item.items() if k != "url"}
                left.append(f"`{section}.{id_}.url`")
            items[id_] = item
        shape[section] = items
    shape["name"] = name
    return shape, left


def cmd_seed(a):
    """Generate a seed from a vessel, as it last committed: its shape less what's its own, and with --with-engine its
    engine. Plain files, for whoever will plant it (`vessel new`) to read first: never its data, secrets or history."""
    source = a.parent_from or (str(KIT) if ENGINE_FROM else None)
    if not source:
        die("a seed is made from a vessel: run its own engine, in it (python3 engine/vessel seed …), or give --from")
    name = seed_name(a.out)
    if not NAME.fullmatch(name):
        die(f"`{name}`: a seed's name is the new vessel's folder name: lowercase letters, digits, '.', '_' or '-'")
    out = Path(a.out).expanduser().resolve().parent / (name + (SEED_DIR if a.with_engine else ".json"))
    if out.exists():
        die(f"{out} already exists")
    import tempfile
    import atexit
    tmp = Path(tempfile.mkdtemp(prefix="vessel-seed-"))
    atexit.register(shutil.rmtree, tmp, True)
    checkout = tmp / "parent"
    parent, commit, where = fetch_parent(source, checkout)
    shape, left = seed_shape(parent, name)
    template = json.loads((TEMPLATE / SHAPE).read_text())
    doc = in_order({"$schema": template["$schema"], **shape})
    if a.with_engine:
        if not (checkout / "engine").is_dir():
            die(f"the vessel at {where} has no engine/ to carry")
        out.mkdir(parents=True)
        write_json(out / SHAPE, doc, SHAPE_LEVELS)
        shutil.copytree(checkout / "engine", out / "engine", ignore=shutil.ignore_patterns(*SKIP))
    else:
        out.parent.mkdir(parents=True, exist_ok=True)
        write_json(out, doc, SHAPE_LEVELS)
    print(f"Wrote {out}: a seed of {parent.get('name') or parent.get('did')} ({where}, commit {commit[:12]}).")
    print("  In it: its shape (keys as entries, never their secrets)" + (", and its engine, engine/." if a.with_engine
          else ". No engine: whoever plants it plants it with theirs."))
    print(f"  Left out, as the vessel's own: {', '.join(left) or 'nothing'}. Never its data, secrets or git history.")
    for id_, files in loop_files(doc).items():
        for f in files:
            if not (a.with_engine and (out / f).exists()):
                print(f"  loops.{id_} runs {f}, which isn't in the seed" + (": the engine that plants it needs it"
                      if f.startswith("engine/") else ": its code isn't carried (only engine/ is, with --with-engine)"))
    print(f"Read it, then hand it over: it's planted with `vessel new {out}`.")


# --- new ---------------------------------------------------------------------------------------------------------

def read_seed(arg):
    """A seed: a <name>.json, or a <name>.seed/ folder with its vessel.json (and engine/, if it carries one).
    Returns (the vessel.json, the vessel's name, its contents, the engine it carries or None)."""
    given = Path(arg).expanduser().resolve()
    if given.is_dir() and not given.name.endswith(SEED_DIR):
        die(f"{given}: a seed folder is named <name>{SEED_DIR}, and holds the seed's {SHAPE}")
    file = given / SHAPE if given.is_dir() else given
    if not file.is_file():
        die(f"no seed at {given}")
    try:
        doc = json.loads(file.read_text())
    except json.JSONDecodeError as e:
        die(f"{file} isn't valid JSON: {e}")
    if not isinstance(doc, dict):
        die(f"{file} isn't a vessel.json: it's a JSON object")
    engine = given / "engine" if given.is_dir() and (given / "engine").is_dir() else None
    return file, seed_name(given), doc, engine


def plant_needs(seed, root):
    """What a vessel planted from `seed`, at `root`, still needs, one line each: owners, its keys' secrets, the code
    its loops name."""
    needs = []
    if not seed.get("owners"):
        needs.append("owners: none yet; say who answers for it, in vessel.json")
    for id_, key in (seed.get("keys") or {}).items():
        if isinstance(key, dict) and "secret" in key:
            needs.append(f"keys.{id_}: its own secret (vessel key {id_}, where the vessel runs: the loops that read it "
                         "start then)")
    for id_, files in loop_files(seed).items():
        for f in files:
            if not (root / f).exists():
                needs.append(f"loops.{id_}: runs {f}, which isn't here: give it the code, and commit it")
    return needs


def cmd_new(a):
    """Plant a seed: a new vessel from the seed alone, with this engine. Nothing is read from the vessel the seed was
    made from."""
    a.carried = None
    if a.identity:
        seed, folder, identity, a.carried = read_seed(a.identity)
        a.seed_file, base = seed, Path(a.identity).expanduser().resolve().parent
    elif sys.stdin.isatty():
        folder, identity = identity_from_questions()
        a.seed_file, base = None, Path.cwd()
    else:
        die("give a seed: vessel new <name>.json (or <name>.seed/)")
    seed_doc = identity

    # The template's vessel.json fills in whatever the seed leaves out (its version, the empty sections, the status
    # page); what the seed says wins, a whole field at a time. Without a `did`, the vessel gets a did:local.
    template = json.loads((TEMPLATE / SHAPE).read_text())
    a.engine_version = None if a.shape_only else engine_version()
    a.own_engine = bool(a.carried) and a.carried.resolve() == ENGINE
    identity = in_order({**template, **identity})
    a.made_did = "did" not in identity
    # Its heartbeat: next to its status page, public if that page has an https:// url, else on its own machine.
    if "heartbeat" not in identity:
        beat = heartbeat_url(identity)
        if beat:
            identity["heartbeat"] = beat
    identity.setdefault("did", local_did())
    identity["$schema"] = template["$schema"]   # the vessel's own copy, whatever schema the seed was written against
    identity = in_order(identity)
    if not NAME.fullmatch(folder):
        die(f"`{folder}`: the vessel's folder is named after its seed, so the seed's name is lowercase letters, "
            "digits, '.', '_' or '-' (then .json, or .seed for a folder)")
    # The vessel's folder goes next to its seed (or here, without one), unless --dir says otherwise.
    root = Path(a.dir or base).expanduser().resolve() / folder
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
    # server. It's the engine that planted it: this one. Shape and engine together make a vessel ready to run; the
    # shape alone, one to build an engine for.
    if not a.shape_only:
        copy_engine(root)
    run("git", "init", "-q", "-b", "main", cwd=root)
    run("git", "add", "-A", cwd=root)
    run("git", "commit", "-q", "-m", f"A new vessel: {identity.get('name') or folder}", cwd=root)
    print(f"Made {root}  ({identity['did']})")
    if a.engine_version:
        which = "the seed's own engine" if a.own_engine else "this engine"
        print(f"Planted with {which} ({a.engine_version}).")
    if a.carried and not a.own_engine:
        print(f"The seed carries an engine ({a.carried}): not used. To plant with it, read it, then run its own: "
              f"python3 {a.carried / 'vessel'} new {a.carried.parent}")
    needs = plant_needs(seed_doc, root)
    if needs:
        print("What it still needs:")
        for n in needs:
            print(f"  {n}")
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
