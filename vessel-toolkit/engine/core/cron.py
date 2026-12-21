"""Cron: the loops the machine's cron runs (`runs-on: cron`), and the engine's keep-alive."""
import os
import shlex
import subprocess
from .common import cron_schedule, name_of, state_dir

# The engine's own: cron starts it every minute, and it exits at once if it's already running. It isn't in the shape:
# it's how this engine stays on, not something the vessel does.
KEEP_ALIVE = {"trigger": {"every": "1m"}, "run": "python3 -I engine/vessel run"}


def cron_loops(shape):
    return {lid: l for lid, l in shape["loops"].items() if l.get("runs-on") == "cron"}


def cron_mark(root, lid=None):
    """The mark that ends each of this vessel's crontab lines: its DID (as name_of gives it, with no spaces), not its
    folder, so the vessel still knows its lines after the folder moves."""
    return f"# vessel {name_of(root)}" + (f" loop={lid}" if lid else "")


def cron_line(root, lid, loop):
    """The crontab line for a cron loop: its `run`, as a command in the vessel's folder, output to its log. It runs
    with the PATH of whoever turned the vessel on, so `python3` there is the one they use (cron's own PATH is bare:
    on a Mac, Apple's python3, without the packages the engine needs)."""
    schedule = cron_schedule(loop.get("trigger"))
    log = state_dir(name_of(root)) / "logs" / f"{lid}.log"
    path = shlex.quote(os.environ.get("PATH") or "/usr/bin:/bin")
    # cron reads % as a newline (the rest of the line becomes the command's stdin), and the log's path has one
    # wherever the vessel's name does (a DID's : is %3A): each is written \%. The mark stays as it is, the way
    # ours_in_cron finds it; a % there only cuts the shell comment short.
    command = f"cd {shlex.quote(str(root))} && PATH={path} {loop['run']} >>{shlex.quote(str(log))} 2>&1"
    command = command.replace("%", "\\%")
    return f"{schedule} {command}  {cron_mark(root, lid)}"


CRONTAB_WAIT = 10            # seconds to wait for `crontab`: on a Mac it can wait on a permission prompt forever


def crontab_lines():
    try:
        r = subprocess.run(["crontab", "-l"], text=True, capture_output=True, timeout=CRONTAB_WAIT)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    return r.stdout.splitlines() if r.returncode == 0 else []


def is_ours(line, root):
    """Is this crontab line one this vessel put there? Its mark names this vessel's DID (wherever its folder was when
    it was written: the vessel moved), or the line runs in this folder (the vessel's DID changed). Also the older
    lines, marked with the folder: `# vessel <folder>`."""
    head, sep, tail = line.partition("  # vessel ")
    if not sep:
        return False
    mine = name_of(root)
    if tail == mine or tail.startswith(f"{mine} loop="):
        return True
    if f" cd {shlex.quote(str(root))} && " in f" {head.split(None, 5)[-1]}":
        return True
    return tail == str(root) or tail.startswith(f"{root} loop=")


def ours_in_cron(root):
    return [l for l in crontab_lines() or [] if is_ours(l, root)]


def set_cron(root, shape, wanted):
    """Make the crontab hold this vessel's cron loops (wanted) or none of them. Returns the loop ids now in cron,
    or None if this machine has no cron. Lines that aren't this vessel's are left as they are."""
    lines = crontab_lines()
    if lines is None:
        return None
    loops = {lid: l for lid, l in cron_loops(shape).items() if cron_schedule(l.get("trigger"))
             and isinstance(l.get("run"), str)} if wanted else {}
    if wanted:
        loops["keep-alive"] = KEEP_ALIVE
    if loops:
        (state_dir(name_of(root)) / "logs").mkdir(parents=True, exist_ok=True)
    new = [l for l in lines if not is_ours(l, root)] + [cron_line(root, lid, l) for lid, l in loops.items()]
    if new != lines:
        try:
            subprocess.run(["crontab", "-"], input="".join(l + "\n" for l in new), text=True, check=True,
                           capture_output=True, timeout=CRONTAB_WAIT)
        except subprocess.TimeoutExpired:
            raise CronStuck(f"`crontab` didn't finish within {CRONTAB_WAIT}s. On a Mac, it may be waiting for you "
                            "to allow it in a permission prompt, or in System Settings → Privacy & Security")
        except subprocess.CalledProcessError as e:
            raise CronStuck(f"`crontab` failed: {(e.stderr or '').strip() or e.returncode}")
    return list(loops)


class CronStuck(Exception):
    pass
