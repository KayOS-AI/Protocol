"""What every part of the engine shares: where things are, what vessel.json holds, and small helpers."""
import fcntl
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent   # the engine's folder: engine/, in a vessel or in the toolkit
KIT = ENGINE.parent                               # the folder it's in: the vessel's, or the toolkit's
# Which engine this is. In the toolkit it's None; each vessel's copy gets the Protocol commit it was copied from,
# written here by `new`. A vessel planted by another vessel's engine gets that engine, and with it its version.
ENGINE_FROM = None
# What `new` starts a vessel from (its README, editor look, and the vessel.json it fills in): the engine's template/.
# Every vessel carries its engine, so every vessel can make vessels, with nothing but itself.
TEMPLATE = ENGINE / "template"
SHAPE = "vessel.json"
SCHEMA = "vessel.schema.json"   # the shape's JSON Schema: the Protocol's, next to the RFC; a copy in each vessel's engine/
VERSION = "0.1"              # the version of vessel.json this engine reads: pre-release, not yet ratified
PARTS = ("keys", "inputs", "loops", "outputs")
SECTIONS = ("owners", *PARTS)
FIELDS = ("$schema", "version", "did", "name", "metadata", "home", "heartbeat", *SECTIONS)   # everything vessel.json may hold, in order
DATA = "$VESSEL_DATA/"


def in_order(doc):
    """vessel.json's fields in their usual order, anything else after."""
    return {**{f: doc[f] for f in FIELDS if f in doc}, **{k: v for k, v in doc.items() if k not in FIELDS}}


def die(msg):
    print(f"vessel: {msg}", file=sys.stderr)
    sys.exit(1)


def run(*cmd, cwd=None, capture=False):
    r = subprocess.run(cmd, cwd=cwd, text=True, capture_output=capture)
    if r.returncode != 0:
        die(f"{' '.join(cmd)} failed" + (f": {r.stderr.strip()}" if capture else ""))
    return r.stdout if capture else None


def write_json(path, data, levels=None):
    """Write JSON, indented by two. With `levels`, only that many levels open, one entry per line; anything deeper
    stays on one line."""
    path.write_text(json_text(data, levels) + "\n")


def json_text(value, levels=None, indent=0):
    if levels is None or not isinstance(value, (dict, list)) or not value:
        return json.dumps(value, indent=None if levels is not None else 2, ensure_ascii=False)
    if levels == 0:
        return json.dumps(value, ensure_ascii=False)
    pad = " " * (indent + 2)
    rows = ([f"{pad}{json.dumps(k, ensure_ascii=False)}: {json_text(v, levels - 1, indent + 2)}" for k, v in value.items()]
            if isinstance(value, dict) else [pad + json_text(v, levels - 1, indent + 2) for v in value])
    brackets = "{}" if isinstance(value, dict) else "[]"
    return brackets[0] + "\n" + ",\n".join(rows) + "\n" + " " * indent + brackets[1]


SHAPE_LEVELS = 3    # vessel.json: its sections, and their items, one per line; inside an item, each field on one line


HOME_URL = re.compile(r"ssh://([A-Za-z0-9._-]+@[A-Za-z0-9.:_-]+)(/[A-Za-z0-9._/~-]*)?")


def server_of(identity, name):
    """Where the vessel runs: its `home`, ssh://user@host[/path]. The folder defaults to ~/vessel (one vessel per user).
    Returns (user@host, path) or None if it has no home (it runs nowhere, or only where you are)."""
    m = HOME_URL.fullmatch(identity.get("home") or "")
    if not m:
        return None
    path = (m.group(2) or "").rstrip("/")
    if not path:
        return m.group(1), "~/vessel"
    return m.group(1), path[1:] if path == "/~" or path.startswith("/~/") else path   # /~ → ~; /~/x → ~/x; /srv/x stays


PUBLIC_KEY = re.compile(r"(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp\d+|sk-ssh-ed25519@openssh\.com|"
                        r"sk-ecdsa-sha2-nistp256@openssh\.com) [A-Za-z0-9+/]+={0,3}")


def fingerprint(public_key):
    r = subprocess.run(["ssh-keygen", "-lf", "-"], input=public_key + "\n", text=True, capture_output=True)
    return r.stdout.split()[1] if r.returncode == 0 and r.stdout.split() else None


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "owner"


# --- the heartbeat -------------------------------------------------------------------------------------------------
#
# A small JSON file the engine rewrites every few seconds (the heartbeat in the schema's $defs), published at the
# vessel's `heartbeat` URI. It's a static file, so it can sit behind a cache: how old its `now` is says whether the
# vessel is alive.

HEARTBEAT_EVERY = 5      # seconds between rewrites
HEARTBEAT_FRESH = 15     # seconds: a heartbeat older than this means the vessel isn't running


def heartbeat_url(identity, public=True):
    """Where a vessel's heartbeat goes by default: next to its status page (the output with `serve`), at its public
    https:// `url` if it has one (and `public`), else where the engine serves the page on its machine."""
    for o in (identity.get("outputs") or {}).values():
        if isinstance(o, dict) and isinstance(o.get("serve"), str):
            url = o.get("url")
            if public and isinstance(url, str) and url.startswith("https://"):
                return url.rstrip("/") + "/heartbeat.json"
            return f"http://{o['serve']}/heartbeat.json"
    return None


def published_dir(did):
    """Where setup-starter-ui.sh has the web server pick up this vessel's heartbeat, as a static file."""
    return Path("/var/lib/vessel") / slug(did) / "live"

def engine_version():
    """The toolkit's commit, e.g. `Protocol@7a365e8`, with `+changes` if it has uncommitted changes. A vessel's own
    engine is the version it was copied from, and passes that on to the vessels it makes."""
    if ENGINE_FROM:
        return ENGINE_FROM
    git = lambda *a: subprocess.run(["git", "-C", str(KIT), *a], text=True, capture_output=True)
    commit = git("rev-parse", "--short", "HEAD").stdout.strip()
    if not commit:
        return "unknown (the toolkit isn't in git)"
    dirty = git("status", "--porcelain", "--", ".").stdout.strip()
    return f"Protocol@{commit}" + ("+changes" if dirty else "")


def find_root(start):
    p = Path(start).expanduser().resolve()
    for d in (p, *p.parents):
        if (d / SHAPE).is_file():
            return d
    die(f"no vessel here: no {SHAPE} in {p} or above it")


NAME = re.compile(r"[a-z0-9][a-z0-9._-]*")


def name_of(root):
    """What this machine knows the vessel by: its DID, percent-encoded so it makes a file name (`:` → %3A). Its lock,
    its state and its data here are under that name, so they go with its identity, not with where its folder happens
    to be. A new DID is a new identity: what the old one kept here stays under the old name, to be moved on purpose."""
    import urllib.parse
    try:
        did = json.loads((root / SHAPE).read_text()).get("did")
    except (OSError, json.JSONDecodeError, AttributeError):
        did = None
    if not isinstance(did, str) or not did.startswith("did:"):
        die(f"{root / SHAPE} has no `did`: the engine keeps the vessel's state under its DID. Add one "
            "(a did:web, or any method; `vessel new` makes a did:local)")
    return urllib.parse.quote(did, safe="")


def display_of(doc, root):
    """What people see the vessel called: `name` in vessel.json, or its folder's name."""
    return (doc or {}).get("name") or root.name


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


ITEM_ID = re.compile(r"[a-z0-9][a-z0-9_-]*")


def stored_paths(value):
    """An item's `stores`: one path in $VESSEL_DATA, or a list of them. Returns the list, or None if malformed."""
    paths = [value] if isinstance(value, str) else value
    if not isinstance(paths, list) or not all(isinstance(p, str) and p.startswith(DATA) for p in paths):
        return None
    return paths


def schema_file():
    """The vessel.json schema this engine checks against: beside it in a vessel (engine/vessel.schema.json), or the
    Protocol's own, next to the RFC, in the toolkit."""
    for f in (ENGINE / SCHEMA, KIT.parent / SCHEMA):
        if f.is_file():
            return f
    return None


def state_dir(name):
    return Path.home() / ".local" / "state" / "vessel" / name


def data_dir(name):
    return Path.home() / ".local" / "share" / "vessel" / name


def now_iso(t=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if t is None else t))


def expand(path, root):
    """A path as the shape writes it: `$VESSEL_DATA/…` (in this vessel's data here), `~/…`, or in the vessel's folder."""
    if path == DATA.rstrip("/") or path.startswith(DATA):
        return str(data_dir(name_of(root)) / path[len(DATA):])
    return str(Path(path).expanduser()) if path.startswith("~") else str(root / path)


UNITS = {"s": 1, "sec": 1, "m": 60, "min": 60, "h": 3600, "d": 86400}


def seconds(text):
    """'10m', '30s', '1h30m', '1d', '90' → seconds, or None."""
    parts = re.findall(r"(\d+)\s*(sec|min|s|m|h|d)?", str(text))
    if not parts or re.sub(r"[\d\s]|sec|min|[smhd]", "", str(text)):
        return None
    return sum(int(n) * UNITS[u or "s"] for n, u in parts) or None


def lock(name):
    """Take the engine's lock. Returns the open file while we hold it, or None if another engine holds it."""
    state = state_dir(name)
    state.mkdir(parents=True, exist_ok=True)
    f = open(state / "engine.lock", "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except BlockingIOError:
        f.close()
        return None


def is_on(name):
    f = lock(name)
    if f:
        f.close()   # we could take it, so nobody holds it: OFF
        return False
    return True


# --- cron loops ----------------------------------------------------------------------------------------------------
#
# A loop with `"runs-on": "cron"` is run by the machine's cron, not by the engine: `on` puts it in the crontab, `off`
# takes it out, and a running engine keeps the crontab in step with the shape. Each line ends with a mark naming its
# vessel and loop, so the vessel only ever touches its own lines.

def cron_schedule(trigger):
    """A loop's trigger as a crontab schedule: its `cron` as written, or its `every` as one. None if cron can't keep
    it (cron counts whole minutes)."""
    trigger = trigger if isinstance(trigger, dict) else {}
    if "cron" in trigger:
        return " ".join(trigger["cron"].split()) if cron_parse(trigger["cron"]) else None
    s = seconds(trigger.get("every"))
    if not s or s % 60:
        return None
    m = s // 60
    if m < 60 and 60 % m == 0:
        return "* * * * *" if m == 1 else f"*/{m} * * * *"
    if m % 60 == 0 and (h := m // 60) < 24 and 24 % h == 0:
        return "0 * * * *" if h == 1 else f"0 */{h} * * *"
    if m == 1440:
        return "0 0 * * *"
    return None


# --- cron expressions ----------------------------------------------------------------------------------------------

CRON_FIELDS = ((0, 59, ""), (0, 23, ""), (1, 31, ""), (1, 12, "jan feb mar apr may jun jul aug sep oct nov dec"),
               (0, 7, "sun mon tue wed thu fri sat"))


def cron_parse(expr):
    """A cron expression (minute hour day-of-month month day-of-week) as the values each field allows, as cron reads
    it: numbers, *, ranges (1-5), steps (*/15, 0-30/10), lists (1,15), and names for months and days (jan, mon). 7 is
    Sunday, as 0 is. Returns (minutes, hours, days, months, weekdays, any day, any weekday), or None."""
    fields = expr.split() if isinstance(expr, str) else []
    if len(fields) != 5:
        return None
    allowed = []
    for field, (lo, hi, names) in zip(fields, CRON_FIELDS):
        names = names.split()
        value = lambda v: names.index(v.lower()) + lo if v.lower() in names else int(v) if v.isdigit() else None
        values = set()
        for part in field.split(","):
            span, slash, step = part.partition("/")
            step = int(step) if step.isdigit() and int(step) > 0 else None if slash else 1
            if span == "*":
                a, b = lo, hi
            else:
                first, dash, last = span.partition("-")
                a = value(first)
                b = value(last) if dash else (hi if slash else a)
            if step is None or a is None or b is None or not lo <= a <= b <= hi:
                return None
            values.update(range(a, b + 1, step))
        allowed.append(values)
    allowed[4] = {0 if d == 7 else d for d in allowed[4]}
    return (*allowed, fields[2].startswith("*"), fields[4].startswith("*"))


def cron_next(parsed, after):
    """The first whole minute after `after` (seconds since 1970) that a parsed cron expression allows, in this
    machine's local time, as seconds since 1970. None if none comes within 5 years (e.g. 30 February)."""
    import datetime
    minutes, hours, days, months, weekdays, any_day, any_weekday = parsed
    start = datetime.datetime.fromtimestamp(after).replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
    day = start.date()
    for _ in range(5 * 366):
        on_day, on_weekday = day.day in days, day.isoweekday() % 7 in weekdays
        # As cron has it: with both day fields set, either will do; with one of them *, the other decides.
        if day.month in months and ((on_day and on_weekday) if any_day or any_weekday else (on_day or on_weekday)):
            for h in sorted(hours):
                for m in sorted(minutes):
                    t = datetime.datetime.combine(day, datetime.time(h, m))
                    if t >= start:
                        return t.timestamp()
        day += datetime.timedelta(days=1)
    return None
