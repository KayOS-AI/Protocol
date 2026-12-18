"""Reading vessel.json and checking it: against its JSON Schema, and for what the schema can't say."""
import json
import re
from .common import DATA, PARTS, PUBLIC_KEY, SCHEMA, SHAPE, cron_next, cron_parse, cron_schedule, fingerprint, schema_file, stored_paths, strings

def ssh_drift(identity, authorized_keys):
    """Keys that can log in but no owner declares. Returns problem lines."""
    found = {}
    for line in authorized_keys.splitlines():
        parts = line.split()
        key = next((" ".join(parts[i:i + 2]) for i in range(len(parts)) if PUBLIC_KEY.fullmatch(" ".join(parts[i:i + 2]))), None)
        if key:
            found[fingerprint(key)] = parts[-1] if parts[-1] != key.split()[1] else ""
    owners = identity.get("owners")
    declared = {fingerprint(e["public-key"]) for o in (owners if isinstance(owners, list) else [])
                if isinstance(o, dict) for e in o.get("entry") or []
                if isinstance(e, dict) and e.get("public-key")}
    return [f"{fp} can log in but no owner declares it ({comment or 'no comment'}): add its public key to its "
            f"owner's `entry` in vessel.json, or remove it from ~/.ssh/authorized_keys"
            for fp, comment in found.items() if fp not in declared]


# --- check -------------------------------------------------------------------------------------------------------

SECRETISH = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|^[A-Za-z0-9_\-+/=]{40,}$")


def load_shape(root):
    """Return (vessel, shape, problems): all of vessel.json; its sections, `owners` a list and the rest
    {id: item} (only the items that are objects; `check` reports the rest); and why it can't be read, if it can't."""
    shape = {"owners": [], **{s: {} for s in PARTS}}
    try:
        doc = json.loads((root / SHAPE).read_text())
    except json.JSONDecodeError as e:
        return None, shape, [f"isn't valid JSON: {e}"]
    except OSError as e:
        return None, shape, [f"can't be read: {e.strerror}"]
    if not isinstance(doc, dict):
        return None, shape, ['is one JSON object: {"version": …, "did": …, "owners": […], …}']
    problems = []
    if isinstance(doc.get("owners"), list):   # anything else is the schema's to report
        shape["owners"] = [o for o in doc["owners"] if isinstance(o, dict)]
    for s in PARTS:
        items = doc.get(s, {})
        if isinstance(items, dict):
            shape[s] = {k: v for k, v in items.items() if isinstance(v, dict)}
    return doc, shape, problems


def schema_problems(doc):
    """Check vessel.json against its JSON Schema (vessel.schema.json). Returns problem lines, each starting with
    where in the file it is. Any JSON Schema validator would do; this one is the `jsonschema` package."""
    try:
        import jsonschema
    except ImportError:
        return ["can't be checked: the `jsonschema` Python package isn't installed here (on Ubuntu: "
                "apt-get install python3-jsonschema; elsewhere: pip install jsonschema)"]
    f = schema_file()
    if not f:
        return [f"can't be checked: no {SCHEMA} beside the engine (copy it from a fresh vessel's engine/: vessel new)"]
    schema = json.loads(f.read_text())
    validator = jsonschema.Draft202012Validator(schema)
    problems = []
    for e in sorted(validator.iter_errors(doc), key=lambda e: list(map(str, e.absolute_path))):
        where = ".".join(map(str, e.absolute_path)) or "(top)"
        # For "none of these shapes" errors the message alone says little: add what the schema says it should be.
        hint = e.schema.get("description") if e.validator in ("oneOf", "anyOf", "not", "pattern", "const") else None
        problems.append(f"{where}: {e.message}" + (f" ({hint})" if hint else ""))
    return problems


def check(doc, shape):
    """Return (problems, todos). Problems are where vessel.json is wrong; todos are what the journey asks for next.
    Each problem starts with where it is in vessel.json: a field, or a section's item (`loops.digest`).

    The schema (vessel.schema.json) says what a vessel.json may hold. What it can't say is checked here: that
    references point at something, and that no secret is in the shape. Drift (what's on the machine but not in the
    shape) is the engine's to find, where the vessel runs."""
    problems = schema_problems(doc)
    todos = []
    owners = shape["owners"]

    for f in ("name", "home", "metadata"):
        if any(SECRETISH.search(s) for s in strings(doc.get(f))):
            problems.append(f"{f}: something that looks like a secret. Secrets stay out of the shape: it says where "
                            "one lives, never what it is")
    every = [(f"owners.{i}", o) for i, o in enumerate(owners)] + \
            [(f"{s}.{id_}", t) for s in PARTS for id_, t in shape[s].items()]
    for where, t in every:
        if any(SECRETISH.search(v) for v in strings(t)):
            problems.append(f"{where}: something that looks like a secret. Secrets stay out of the shape: it says "
                            "where one lives (a key's `secret`), never what it is")

    for id_, i in shape["inputs"].items():
        if isinstance(i.get("key"), str) and i["key"] not in shape["keys"]:
            problems.append(f"inputs.{id_}: key `{i['key']}` isn't in `keys`")
        if str(i.get("url", "")).lower().startswith("mailto:"):
            if not MAILTO.fullmatch(i["url"]):
                problems.append(f"inputs.{id_}: url `{i['url']}` is one address, mailto:name@domain")
            if stored_paths(i.get("stores")) is None or len(stored_paths(i["stores"])) != 1:
                problems.append(f"inputs.{id_}: mail comes in as files, so it `stores` one folder in $VESSEL_DATA "
                                "(\"$VESSEL_DATA/mail/\")")
    readable = set(shape["inputs"]) | set(shape["keys"])
    for id_, l in shape["loops"].items():
        for r in l.get("reads") if isinstance(l.get("reads"), list) else []:
            if r not in readable:
                problems.append(f"loops.{id_}: reads `{r}`, which isn't an input or a key")
        for w in l.get("writes") if isinstance(l.get("writes"), list) else []:
            if w not in shape["outputs"] and w not in shape["inputs"]:
                problems.append(f"loops.{id_}: writes `{w}`, which isn't an output or an input")

    for id_, l in shape["loops"].items():
        trigger = l.get("trigger") if isinstance(l.get("trigger"), dict) else {}
        if "cron" in trigger and not cron_parse(trigger["cron"]):
            problems.append(f"loops.{id_}: `cron` {trigger['cron']!r} isn't one cron can read: five fields, minute "
                            "(0-59) hour (0-23) day-of-month (1-31) month (1-12) day-of-week (0-7), e.g. \"0 6 * * *\"")
        elif "cron" in trigger and cron_next(cron_parse(trigger["cron"]), 0) is None:
            problems.append(f"loops.{id_}: `cron` {trigger['cron']!r} never comes (no such day)")
        elif l.get("runs-on") == "cron" and not cron_schedule(trigger):
            problems.append(f"loops.{id_}: runs on cron, so its trigger is `cron`, or `every` in whole minutes that "
                            "divide an hour, or whole hours that divide a day (1m, 5m, 1h, 6h, 1d)")

    # The journey, in order: what the shape asks for next.
    if not owners:
        todos.append('Add yourself to `owners`: {"name": …, "type": "person", "contact": …}.')
    elif not shape["inputs"]:
        todos.append("Wire up your first input in `inputs` (and in `keys` any key the vessel uses to get it).")
    elif not shape["loops"]:
        todos.append("Register your first loop in `loops`: what triggers it, what it runs, what it reads, writes "
                     "and stores.")
    elif len(owners) < 2:
        todos.append("Give someone else access: add them to `owners`, with how they get in.")
    elif not shape["outputs"]:
        todos.append("Publish your first output in `outputs`, with its `access`.")
    return problems, todos


def located(problem):
    """`loops.digest: msg` → `vessel.json: loops.digest: msg`, so editors can link each problem to the file."""
    return f"{SHAPE}: {problem}"


# --- key -----------------------------------------------------------------------------------------------------------

MAILTO = re.compile(r"mailto:([A-Za-z0-9._%+-]+)@([A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+)", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def owner_emails(shape):
    """The owners' email addresses: whatever in their `contact` is one (`omar@x.org`, `mailto:omar@x.org`)."""
    return sorted({m.lower() for o in shape["owners"] for m in EMAIL.findall(str(o.get("contact", "")))})


def mail_inputs(shape):
    """{input id: (address, folder in $VESSEL_DATA)} for the inputs that are mail."""
    found = {}
    for id_, i in shape["inputs"].items():
        m = MAILTO.fullmatch(str(i.get("url", "")))
        paths = stored_paths(i.get("stores"))
        if m and paths and len(paths) == 1:
            found[id_] = (f"{m.group(1)}@{m.group(2)}".lower(), paths[0][len(DATA):].strip("/"))
    return found
