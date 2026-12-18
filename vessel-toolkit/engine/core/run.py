"""The running engine: loops, drift, data, the status page; and on, off, status."""
import calendar
import glob
import html
import http.server
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from .common import DATA, ENGINE_FROM, HEARTBEAT_FRESH, PARTS, SHAPE, cron_next, cron_parse, data_dir, engine_version, published_dir, die, display_of, expand, find_root, is_on, lock, name_of, now_iso, seconds, server_of, state_dir, stored_paths, write_json
from .shape import check, load_shape, located, ssh_drift
from .cron import CronStuck, cron_mark, ours_in_cron, set_cron

# --- the engine: run, on, off, status (where the vessel lives) -----------------------------------------------------
#
# The engine is one process, `vessel run`. It runs every loop itself, so the vessel needs nothing from the machine
# but python3 and something that keeps that one process alive. `vessel on` uses cron for that (no root, any Unix);
# a systemd unit, launchd, a container or a terminal tab work just as well. While it runs, it holds a lock: the lock
# being held IS the vessel being ON. It writes what it's doing to engine.json every few seconds.

TICK = 1                     # seconds between looks at the loops (and between heartbeats)
WRITE_EVERY = 5              # seconds between engine.json writes
DRIFT_EVERY = 3600           # seconds between SSH drift checks
DATA_EVERY = 60              # seconds between looks at what's in $VESSEL_DATA
LOG_MAX = 1_000_000          # bytes per loop log before it's cut in half
HOOK = """#!/bin/sh
# Installed by `engine/vessel on`. After each push: is the shape sound, and is the engine ON? (The engine itself
# notices the new files within a few seconds and picks them up.) Its output shows in the pusher's terminal.
cd "$GIT_DIR/.." && unset GIT_DIR
python3 engine/vessel check
sleep 3
exec python3 engine/vessel status --here
"""


def tree_signature(root):
    """Changes whenever any file of the vessel changes (a push, or an edit on the machine)."""
    sig = []
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in (".git", "__pycache__"))
        for f in sorted(files):
            try:
                st = os.stat(os.path.join(d, f))
                sig.append((os.path.join(d, f), st.st_mtime_ns, st.st_size))
            except FileNotFoundError:
                pass
    return hash(tuple(sig))


def paths_signature(paths):
    sig = []
    for p in paths:
        try:
            st = os.stat(p)
            sig.append((p, st.st_mtime_ns, st.st_size))
        except FileNotFoundError:
            sig.append((p, None, None))
    return tuple(sig)


class Loop:
    def __init__(self, lid, spec, root):
        self.lid, self.spec, self.root = lid, spec, root
        self.proc = self.log = None
        self.last_start = self.last_end = self.last_exit = None
        self.next_due = None
        self.watch = None
        self.keys = {}          # {key id: its secret's file}, for the keys this loop reads (set by the engine)
        self.why_not = self.plan()

    def plan(self):
        """None if this engine can run the loop, otherwise why not (shown, not acted on)."""
        trig, run_ = self.spec.get("trigger"), self.spec.get("run")
        where = self.spec.get("runs-on", "server")
        if where == "cron":
            return "run by cron"
        if where != "server":
            return f"runs on {where}, not here"
        if not isinstance(trig, dict) or not isinstance(run_, str):
            return "needs a `trigger` (an object) and a `run`"
        if "every" in trig:
            self.interval = seconds(trig["every"])
            if not self.interval:
                return f"`every` must be a duration like 30s, 10m, 1h or 1d (got {trig['every']!r})"
            self.kind, self.next_due = "every", time.time() + 10
        elif "cron" in trig:
            self.cron = cron_parse(trig["cron"])
            if not self.cron:
                return f"`cron` must be five fields, minute hour day-of-month month day-of-week (got {trig['cron']!r})"
            self.next_due = cron_next(self.cron, time.time())
            if self.next_due is None:
                return f"`cron` {trig['cron']!r} never comes (no such day)"
            self.kind = "cron"
        elif "changes" in trig:
            self.kind = "changes"
            self.paths = [expand(p, self.root) for p in trig["changes"]]
            self.watch = paths_signature(self.paths)
        else:
            return (f"trigger {', '.join(trig) or '{}'} isn't supported by this engine "
                    "(it supports every, cron, changes)")
        return None

    def trigger_text(self):
        t = self.spec.get("trigger") or {}
        if not isinstance(t, dict):
            return "?"
        show = lambda v: ", ".join(map(str, v)) if isinstance(v, list) else str(v)
        return "; ".join(k if v is True else f"{k} {show(v)}" for k, v in t.items())

    def missing(self):
        """The keys this loop reads whose secret isn't on this machine yet: it waits for them."""
        return [k for k, f in self.keys.items() if not (f.is_file() and f.stat().st_size)]

    def due(self, now):
        if self.why_not or self.proc or self.missing():
            return False
        if self.kind in ("every", "cron"):
            return self.next_due is not None and now >= self.next_due
        if self.kind == "changes":
            sig = paths_signature(self.paths)
            changed, self.watch = sig != self.watch, sig
            return changed

    def start(self, now, env, logs):
        run_ = self.spec["run"]
        cmd = [sys.executable, "-I", str(self.root / run_)] if run_.endswith(".py") else [str(self.root / run_)]
        path = logs / f"{self.lid}.log"
        if path.exists() and path.stat().st_size > LOG_MAX:
            path.write_bytes(path.read_bytes()[-LOG_MAX // 2:])
        self.log = open(path, "ab")
        self.log.write(f"\n=== {now_iso(now)} start ({self.trigger_text()})\n".encode())
        self.log.flush()
        try:
            self.proc = subprocess.Popen(cmd, cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                                         stdout=self.log, stderr=subprocess.STDOUT)
        except OSError as e:
            self.log.write(f"=== couldn't start: {e}\n".encode())
            self.log.close()
            self.proc, self.last_exit, self.last_end = None, f"couldn't start: {e}", now
        self.last_start = now
        if self.kind == "every":
            self.next_due = now + self.interval
        elif self.kind == "cron":
            self.next_due = cron_next(self.cron, now)

    def reap(self, now):
        if self.proc and self.proc.poll() is not None:
            self.last_exit, self.last_end = self.proc.returncode, now
            self.log.write(f"=== {now_iso(now)} exit {self.proc.returncode}\n".encode())
            self.log.close()
            self.proc = None

    def stop(self):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.reap(time.time())

    def report(self):
        if self.why_not:
            state = self.why_not if self.why_not.startswith(("runs on", "run by")) else f"not running: {self.why_not}"
        elif not self.proc and self.missing():
            m = self.missing()
            state = (f"waiting for {'its key' if len(m) == 1 else 'its keys'} {', '.join(m)}: no secret here yet "
                     f"(vessel key {m[0]} < the-secret); it starts once there is one")
        else:
            state = "running" if self.proc else "waiting"
        return {"state": state, "trigger": self.trigger_text(),
                "last-start": self.last_start and now_iso(self.last_start),
                "last-end": self.last_end and now_iso(self.last_end), "last-exit": self.last_exit,
                "next": self.next_due and self.kind in ("every", "cron") and now_iso(self.next_due) or None}


def claimed_data(shape):
    """What the shape says lives in $VESSEL_DATA: {path in it: which item}. An item says so with `stores`; a key's
    `secret` points at its own file there."""
    claimed = {}
    for s in PARTS:
        for id_, t in shape[s].items():
            paths = stored_paths(t.get("stores", [])) or []
            if s == "keys" and isinstance(t.get("secret"), str) and t["secret"].startswith(DATA):
                paths = [*paths, t["secret"]]
            for p in paths:
                claimed[p[len(DATA):].strip("/")] = f"{s}.{id_}"
    return claimed


def data_report(data, claimed):
    """What's in the vessel's data folder, held against what the shape says is there. Returns
    ({"$VESSEL_DATA/<path>": {by, files, bytes, changed}}, drift lines for whatever no item claims)."""
    under = lambda rel, c: c == "" or rel == c or rel.startswith(c + "/")
    report = {}
    for c, by in claimed.items():
        p = data / c
        files = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file()] if p.is_dir() else []
        stats = [f.stat() for f in files]
        report[DATA + c] = {"by": by, "files": len(stats), "bytes": sum(s.st_size for s in stats),
                            "changed": now_iso(max(s.st_mtime for s in stats)) if stats else None}
    loose = {}
    for f in data.rglob("*") if data.is_dir() else []:
        rel = f.relative_to(data).as_posix()
        if f.is_file() and not any(under(rel, c) for c in claimed):
            top = rel.split("/")[0]
            loose[top] = loose.get(top, 0) + 1
    drift = [f"{DATA}{top} ({n} file{'s' if n != 1 else ''}) isn't in the shape: say which item keeps it "
             f"(`stores` in vessel.json), or remove it" for top, n in sorted(loose.items())]
    return report, drift


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000


class Engine:
    def __init__(self, root):
        self.root, self.name = root, name_of(root)
        self.state, self.data = state_dir(self.name), data_dir(self.name)
        self.logs = self.state / "logs"
        for d in (self.state, self.data, self.logs):
            d.mkdir(parents=True, exist_ok=True)
        self.env = {**os.environ, "VESSEL": self.name, "VESSEL_ROOT": str(root), "VESSEL_DATA": str(self.data)}
        self.identity = {}
        self.engine_file = root / "engine" / "vessel"
        # The engine's own code: its entry point and core/. When either changes (a new engine committed or pushed),
        # it restarts as the new one. The vessel's own code elsewhere in engine/ is the loops': it doesn't restart it.
        self.engine_code = lambda: [str(self.engine_file), *sorted(glob.glob(str(root / "engine" / "core" / "*.py")))]
        self.engine_sig = paths_signature(self.engine_code())
        self.started = self.beat = time.time()
        # What the heartbeat says about the engine and the vessel's making (its first commit), found once.
        self.version = ENGINE_FROM or engine_version()
        first = subprocess.run(["git", "log", "--reverse", "--format=%ct"], cwd=root, text=True,
                               capture_output=True).stdout.split()
        self.made = int(first[0]) if first else None
        self.loops, self.drift, self.drift_at = {}, [], 0
        self.data_report, self.data_drift, self.data_at = {}, [], 0
        self.web = self.web_at = None
        self.load()

    def load(self):
        self.signature = tree_signature(self.root)
        self.commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=self.root, text=True,
                                     capture_output=True).stdout.strip() or None
        identity, shape, problems = load_shape(self.root)
        if identity is not None:
            problems += check(identity, shape)[0]
        self.identity, self.problems = identity or {}, [located(p) for p in problems]
        self.claimed = claimed_data(shape)
        self.data_at = 0
        new = {}
        for lid, spec in shape["loops"].items():
            old = self.loops.pop(lid, None)
            if old and old.spec == spec:
                new[lid] = old              # unchanged: keep its schedule and any run in progress
            else:
                if old:
                    old.stop()
                new[lid] = Loop(lid, spec, self.root)
        for gone in self.loops.values():
            gone.stop()
        self.loops = new
        # Each key's secret, where the shape says it is. A loop that reads a key waits until its secret is here:
        # a spawned vessel is wired from the start, and runs as soon as it's given its own secrets.
        self.secrets = {kid: self.data / k["secret"][len(DATA):] for kid, k in shape["keys"].items()
                        if isinstance(k.get("secret"), str) and k["secret"].startswith(DATA)}
        for l in self.loops.values():
            reads = l.spec.get("reads") if isinstance(l.spec.get("reads"), list) else []
            l.keys = {r: self.secrets[r] for r in reads if r in self.secrets}
        self.drift_at = 0
        if ours_in_cron(self.root):     # turned on here: keep cron's loops in step with the shape
            try:
                set_cron(self.root, shape, True)
            except CronStuck as e:
                self.problems.append(f"cron: the cron loops couldn't be brought in step with the shape: {e}")
        pages = [o["serve"] for o in shape["outputs"].values() if isinstance(o.get("serve"), str)]
        self.serve_status_page(pages[0] if pages else None)

    def serve_status_page(self, at):
        """The output with `serve`: a page that says this vessel is ON. Only the living engine serves it, so when
        the engine stops, the page stops: whatever sits in front of it then says OFF."""
        if at == self.web_at:
            return
        if self.web:
            self.web.shutdown()
            self.web.server_close()
            self.web = None
        self.web_at = at
        if not at:
            return
        host, _, port = at.rpartition(":")
        engine = self

        class Page(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.split("?")[0] == "/heartbeat.json":
                    f = engine.state / "heartbeat.json"
                    data, kind, code = (f.read_bytes(), "application/json", 200) if f.is_file() else \
                        (b"{}", "application/json", 404)
                else:
                    data, kind, code = status_html(engine.public()).encode(), "text/html; charset=utf-8", 200
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        try:
            self.web = http.server.ThreadingHTTPServer((host or "127.0.0.1", int(port)), Page)
        except (OSError, ValueError) as e:
            self.problems.append(f"outputs: the status page can't be served at {at}: {e}")
            self.web_at = None
            return
        threading.Thread(target=self.web.serve_forever, daemon=True).start()

    def public(self):
        """What the status page starts from: the vessel, since when it's been on, and the engine. Times are Unix
        seconds. Loops and problems stay off it: they reveal the shape. The page then follows the heartbeat."""
        return {"vessel": display_of(self.identity, self.root), "did": self.identity.get("did"),
                "since": int(self.started), "now": int(time.time()), "engine": self.version}

    def heartbeat(self, now):
        """The heartbeat document (the schema's $defs/heartbeat)."""
        beat = {"vessel": display_of(self.identity, self.root), "did": self.identity.get("did") or self.name,
                "now": int(now), "engine": {"name": "vessel-toolkit", "version": self.version,
                                            "source": "https://github.com/KayOS-AI/Protocol"}}
        if self.made:
            beat["genesis"] = {"made": self.made}
        return beat

    def write_heartbeat(self, now):
        """Rewrite the heartbeat: here, and where the web server picks it up if setup-starter-ui.sh made a place."""
        text = json.dumps(self.heartbeat(now), ensure_ascii=False) + "\n"
        for d in (self.state, published_dir(self.identity.get("did") or self.name)):
            if d.is_dir() and os.access(d, os.W_OK):
                tmp = d / "heartbeat.json.tmp"
                tmp.write_text(text)
                tmp.replace(d / "heartbeat.json")

    def write(self, on=True):
        now = time.time()
        if now - self.drift_at >= DRIFT_EVERY:
            keys = Path.home() / ".ssh" / "authorized_keys"
            self.drift = ssh_drift(self.identity, keys.read_text()) if keys.is_file() else []
            self.drift_at = now
        if now - self.data_at >= DATA_EVERY:
            self.data_report, self.data_drift = data_report(self.data, self.claimed)
            self.data_at = now
        tmp = self.state / "engine.json.tmp"
        write_json(tmp, {"vessel": self.name, "did": self.identity.get("did"), "engine": ENGINE_FROM, "on": on, "pid": os.getpid(), "since": now_iso(self.started),
                         "heartbeat": now_iso(now), "commit": self.commit,
                         "loops": {lid: l.report() for lid, l in self.loops.items()},
                         "keys": {kid: "ready" if f.is_file() and f.stat().st_size else "no secret here yet"
                                  for kid, f in self.secrets.items()},
                         "data": self.data_report, "problems": self.problems,
                         "drift": self.drift + self.data_drift})
        tmp.replace(self.state / "engine.json")
        if on:
            self.write_heartbeat(now)

    def run(self):
        stopping = []
        signal.signal(signal.SIGTERM, lambda *_: stopping.append(1))
        signal.signal(signal.SIGINT, lambda *_: stopping.append(1))
        print(f"engine: {display_of(self.identity, self.root)} is ON (pid {os.getpid()}; logs in {self.logs})",
              flush=True)
        written = 0
        while not stopping:
            now = self.beat = time.time()
            if not (self.root / SHAPE).is_file():
                print(f"engine: {self.root / SHAPE} is gone: the vessel's folder moved, or was removed. Stopping. "
                      "Wherever it is now, `python3 engine/vessel on` turns it on there, under the same DID, with "
                      "its state and data", flush=True)
                return "stop"
            if tree_signature(self.root) != self.signature:
                if paths_signature(self.engine_code()) != self.engine_sig:
                    return "restart"        # the engine itself changed: start the new one
                if name_of(self.root) != self.name:
                    print("engine: the vessel's DID changed: a new identity, so starting again under it. What the "
                          f"old one kept stays in {self.state} and {self.data}", flush=True)
                    return "restart"
                self.load()
                print(f"engine: picked up the shape at {self.commit}", flush=True)
            for l in self.loops.values():
                l.reap(now)
                if l.due(now):
                    l.start(now, self.env, self.logs)
            if now - written >= WRITE_EVERY:
                self.write()
                written = now
            time.sleep(TICK)
        return "stop"

    def stop_all(self):
        self.serve_status_page(None)
        for l in self.loops.values():
            l.stop()
        self.write(on=False)


STATUS_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__VESSEL__</title>
<style>
  :root { --on: #4ade80; --off: #8f8a8a; }
  body { font: 16px/1.5 system-ui, sans-serif; margin: 0; min-height: 100vh; display: grid; place-items: center;
         background: #101312; color: #e8efe9; transition: background .6s; }
  body.off { background: #141212; }
  main { text-align: center; padding: 2rem; }
  h1 { font-size: 1.25rem; font-weight: 500; margin: 0 0 1rem; }
  .state { font-size: 4rem; font-weight: 700; letter-spacing: .05em; color: var(--on); transition: color .4s; }
  .off .state { color: var(--off); }
  .dot { display: inline-block; width: .6em; height: .6em; border-radius: 50%; background: currentColor;
         vertical-align: .08em; margin-right: .3em; box-shadow: 0 0 .5em currentColor; }
  .off .dot { background: transparent; border: .08em solid currentColor; box-shadow: none; box-sizing: border-box; }
  .dot.beat { animation: beat .7s ease-out; }
  @keyframes beat { 0% { transform: scale(1.45); box-shadow: 0 0 1.4em currentColor; } 100% { transform: scale(1); } }
  p { color: #9fb0a5; margin: .25rem 0; font-size: .9rem; font-variant-numeric: tabular-nums; }
  .small { font-size: .75rem; opacity: .7; margin-top: 1rem; }
</style></head>
<body><main>
  <h1>__VESSEL__</h1>
  <div class="state"><span class="dot" id="dot"></span><span id="word">ON</span></div>
  <p id="line1">&nbsp;</p>
  <p id="line2">&nbsp;</p>
  <p class="small" id="engine">&nbsp;</p>
</main>
<script>
// Follows the vessel's heartbeat (/heartbeat.json), a file the engine rewrites every few seconds: ON while it's
// fresh, OFF once it's older than __FRESH__s (or can't be read).
let s = __INITIAL__, beat = null, offset = s.now - Date.now() / 1000;
const $ = id => document.getElementById(id);
const span = sec => { let t = Math.max(0, Math.floor(sec)), d = Math.floor(t / 86400), h = Math.floor(t % 86400 / 3600),
  m = Math.floor(t % 3600 / 60), x = t % 60; return (d ? d + "d " : "") + (d || h ? h + "h " : "") + (d || h || m ? m + "m " : "") + x + "s"; };
function draw() {
  const now = Date.now() / 1000 + offset, age = beat ? now - beat.now : Infinity;
  const state = age <= __FRESH__ ? "on" : "off";
  document.body.className = state === "on" ? "" : state;
  $("word").textContent = state.toUpperCase();
  document.title = s.vessel + " · " + state.toUpperCase();
  if (state === "on") {
    $("line1").textContent = "Running for " + span(now - s.since);
    $("line2").textContent = "Last heartbeat " + span(age) + " ago";
  } else {
    $("line1").textContent = beat ? "No heartbeat for " + span(age) + "." : "No heartbeat yet.";
    $("line2").textContent = "The engine isn't running.";
  }
  $("engine").textContent = "engine " + (s.engine || "unrecorded");
}
async function poll() {
  try {
    const r = await fetch("/heartbeat.json", { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    const next = await r.json();
    if (!beat || next.now !== beat.now) { const d = $("dot"); d.classList.remove("beat"); void d.offsetWidth; d.classList.add("beat"); }
    beat = next;
  } catch (e) {}
}
poll(); setInterval(poll, 1000); setInterval(draw, 100); draw();
</script></body></html>
"""


def status_html(p):
    return (STATUS_PAGE.replace("__VESSEL__", html.escape(p["vessel"])).replace("__FRESH__", str(HEARTBEAT_FRESH))
            .replace("__INITIAL__", json.dumps(p).replace("</", "<\\/")))


def cmd_run(a):
    root = find_root(a.dir)
    name = name_of(root)
    held = lock(name)
    if not held:
        if sys.stdout.isatty():   # cron asks every minute: only a person needs the answer
            print(f"engine: {root.name} is already ON")
        return
    engine = Engine(root)
    why = engine.run()
    engine.stop_all()
    held.close()
    if why == "restart":
        print("engine: the engine changed: restarting with the new one", flush=True)
        os.execv(sys.executable, [sys.executable, "-I", str(engine.engine_file), "run", str(root)])
    print(f"engine: {root.name} is OFF")


def cmd_on(a):
    root = find_root(a.dir)
    if (root / ".git").is_dir():
        hook = root / ".git" / "hooks" / "post-receive"
        hook.write_text(HOOK)
        hook.chmod(0o755)
    _, shape, _ = load_shape(root)
    try:
        in_cron = set_cron(root, shape, True)
    except CronStuck as e:
        die(f"couldn't put the cron loops in cron: {e}")
    if in_cron is None:
        print("engine: no cron here, so its cron loops can't run. Keep `python3 engine/vessel run` running another "
              "way (a systemd unit, launchd, a container, a terminal tab)")
    elif in_cron:
        print(f"engine: cron runs {', '.join(in_cron)}. See it: crontab -l")
    if not is_on(name_of(root)):
        subprocess.Popen([sys.executable, "-I", str(root / "engine" / "vessel"), "run", str(root)],
                         cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(3)
    show_status(root)


def cmd_off(a):
    root = find_root(a.dir)
    try:
        set_cron(root, None, False)
    except CronStuck as e:
        print(f"engine: couldn't take the cron loops out of cron: {e}", file=sys.stderr)
    name = name_of(root)
    f = state_dir(name) / "engine.json"
    if is_on(name) and f.is_file():
        os.kill(json.loads(f.read_text())["pid"], signal.SIGTERM)
        for _ in range(30):
            if not is_on(name):
                break
            time.sleep(0.5)
    show_status(root)


def show_status(root):
    name = name_of(root)
    try:
        shown = display_of(json.loads((root / SHAPE).read_text()), root)
    except (OSError, json.JSONDecodeError):
        shown = root.name
    on = is_on(name)
    f = state_dir(name) / "engine.json"
    e = json.loads(f.read_text()) if f.is_file() else None
    stale = e and on and time.time() - calendar.timegm(time.strptime(e["heartbeat"], "%Y-%m-%dT%H:%M:%SZ")) > 30
    if stale:
        print(f"{shown}  ◐ STUCK  the engine is running but its last heartbeat was {e['heartbeat']}: its loops may "
              f"not be running. Restart it: python3 engine/vessel off && python3 engine/vessel on")
    elif on and e:
        print(f"{shown}  ● ON   since {e['since']} · shape at {e['commit'] or '?'} · last heartbeat {e['heartbeat']}")
        print(f"  engine {e.get('engine') or 'unrecorded'}")
    elif e:
        how = "turned off" if not e.get("on") else "stopped unexpectedly"
        print(f"{shown}  ○ OFF  {how} · last seen {e['heartbeat']}")
    else:
        print(f"{shown}  ○ OFF  never ran here. Turn it on: python3 engine/vessel on")
    if not any(l.endswith(cron_mark(root, "keep-alive")) for l in ours_in_cron(root)):
        print("  (nothing keeps it running here: `python3 engine/vessel on` has cron restart it if it stops)" if on
              else "  (not kept alive: `python3 engine/vessel on` turns it on, and cron keeps it on)")
    if not e:
        return
    for lid, l in e["loops"].items():
        mark = {"running": "▶", "waiting": "✓"}.get(l["state"], "·")
        line = f"  {mark} {lid}: {l['state']} ({l['trigger']})"
        if l.get("last-start"):
            line += f" · last run {l['last-start']}, exit {l['last-exit'] if l['last-exit'] is not None else '…'}"
        if l.get("next") and on:
            line += f" · next {l['next']}"
        print(line)
    for path, d in (e.get("data") or {}).items():
        size = f"{d['files']} file{'s' if d['files'] != 1 else ''}, {human_size(d['bytes'])}"
        print(f"  ▪ {path} ({d['by']}): " + (f"{size}, last changed {d['changed']}" if d["changed"] else "empty"))
    for p in e["problems"]:
        print(f"  ✗ {p}")
    for d in e["drift"]:
        print(f"  ✗ drift: {d}")


def cmd_status(a):
    root = find_root(a.dir)
    if not a.here:   # from an owner's machine: ask the machine the vessel lives on
        identity = json.loads((root / SHAPE).read_text())
        server = server_of(identity, name_of(root))
        if server:
            host, path = server
            sys.exit(subprocess.run(["ssh", host, f"cd {path} && python3 engine/vessel status --here"]).returncode)
    show_status(root)
