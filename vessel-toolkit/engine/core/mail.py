"""Mail inputs: what the mail server hands the engine, kept only if it's from an owner."""
import os
import random
import re
import sys
import time
from .common import DATA, SHAPE, data_dir, find_root, name_of, now_iso, state_dir
from .shape import load_shape, mail_inputs, owner_emails

def from_an_owner(raw, owners):
    """(kept, why) for one raw email: kept only if its From is one owner address, and a DKIM signature that verifies
    was made by that address's domain or a parent of it (gmail.com for @gmail.com, kayos.ai for @mail.kayos.ai). The
    From alone is whatever the sender typed; the signature is the sending domain's word for it."""
    import email.parser
    import email.policy
    import email.utils
    try:
        head = email.parser.BytesHeaderParser(policy=email.policy.compat32).parsebytes(raw)
        senders = email.utils.getaddresses(head.get_all("From") or [])
    except Exception as e:
        return False, f"unreadable headers ({e})"
    addrs = [a.lower() for _, a in senders if a]
    if len(addrs) != 1:
        return False, f"From names {len(addrs)} addresses, not one"
    sender = addrs[0]
    if sender not in owners:
        return False, f"from {sender}, not an owner"
    domain = sender.rsplit("@", 1)[1]
    try:
        import dkim
    except ImportError:
        return False, f"from {sender}, but DKIM can't be checked here (apt-get install python3-dkim)"
    signatures = len(re.findall(rb"(?im)^dkim-signature:", raw))
    if not signatures:
        return False, f"from {sender}, but not DKIM-signed"
    seen = []
    for idx in range(signatures):
        d = dkim.DKIM(raw)
        try:
            ok, error = d.verify(idx=idx), None
        except Exception as e:   # a malformed signature, or no DNS answer: that one doesn't count
            ok, error = False, e
        signer = (getattr(d, "domain", None) or b"").decode("ascii", "replace").lower()
        if ok and (domain == signer or domain.endswith("." + signer)):
            return True, f"from {sender}, DKIM-signed by {signer}"
        seen.append(f"{signer or '?'}: " + ("valid" if ok else f"invalid ({error})" if error else "invalid"))
    return False, f"from {sender}, but no valid DKIM signature from {domain} ({'; '.join(seen)})"


def cmd_mail_in(a):
    """The mail server's delivery command (starter-ui.sh puts it in /etc/smtpd.conf): one message on stdin. It exits
    0 whether it keeps the message or drops it, so a dropped message isn't bounced back to whoever it claims to be
    from; 75 (try again later) only when it couldn't decide."""
    raw = sys.stdin.buffer.read()
    try:
        root = find_root(a.dir)
        doc, shape, problems = load_shape(root)
        if doc is None:
            raise RuntimeError(f"{SHAPE} {problems[0]}")
        name = name_of(root)
        inbox = mail_inputs(shape).get(a.input)
        if not inbox:
            raise RuntimeError(f"no mail input `{a.input}` in {SHAPE} (a `url` mailto:…, and one folder it `stores`)")
    except (Exception, SystemExit) as e:
        print(f"vessel mail-in: can't take mail now: {e}", file=sys.stderr)
        sys.exit(75)
    logs = state_dir(name) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    kept, why = from_an_owner(raw, set(owner_emails(shape)))
    line = f"{now_iso()} {'kept' if kept else 'dropped'}: {why}"
    if kept:
        folder = data_dir(name) / inbox[1]
        for sub in ("tmp", "new", "cur"):
            (folder / sub).mkdir(parents=True, exist_ok=True)
        import socket
        file = f"{time.time():.6f}.P{os.getpid()}R{random.randrange(16 ** 8):08x}.{socket.gethostname()}"
        with open(folder / "tmp" / file, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.rename(folder / "tmp" / file, folder / "new" / file)
        line += f" → {DATA}{inbox[1]}/new/{file}"
    with open(logs / f"inputs.{a.input}.log", "a") as f:
        f.write(line + "\n")


def cmd_mail_owners(a):
    """For starter-ui.sh: each mail input (id, address, folder), then the owners' addresses, one per line."""
    _, shape, _ = load_shape(find_root(a.dir))
    for id_, (address, folder) in mail_inputs(shape).items():
        print("input", id_, address, folder, sep="\t")
    for e in owner_emails(shape):
        print("owner", e, sep="\t")
