"""The vessel's DID document, made from vessel.json."""
import json
from .common import SHAPE, die, find_root
from .shape import load_shape

# --- did: the vessel's DID document --------------------------------------------------------------------------------
#
# A did:web DID resolves to a DID document served over HTTPS (https://w3c-ccg.github.io/did-method-web/). It's made
# from vessel.json, so the shape stays the one source.

B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def base58(data):
    n, out = int.from_bytes(data, "big"), ""
    while n:
        n, r = divmod(n, 58)
        out = B58[r] + out
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + out


def multikey(public_key):
    """An `ssh-ed25519 AAAA…` public key as a W3C Multikey (z6Mk…), or None for other key types."""
    import base64
    import struct
    try:
        kind, blob = public_key.split()[:2]
        raw = base64.b64decode(blob)
        n = struct.unpack(">I", raw[:4])[0]
        if kind != "ssh-ed25519" or raw[4:4 + n] != b"ssh-ed25519":
            return None
        key = raw[8 + n:8 + n + 32]
        return "z" + base58(b"\xed\x01" + key) if len(key) == 32 else None
    except (ValueError, struct.error):
        return None


def did_web_location(did):
    """Where a did:web's document lives: (host, path), e.g. did:web:example.org → (example.org, /.well-known/did.json),
    did:web:example.org%3A8443:a:b → (example.org:8443, /a/b/did.json). None for any other method."""
    import urllib.parse
    if not isinstance(did, str) or not did.startswith("did:web:"):
        return None
    host, *path = did[len("did:web:"):].split(":")
    host = urllib.parse.unquote(host)
    return host, ("/" + "/".join(urllib.parse.unquote(p) for p in path) if path else "/.well-known") + "/did.json"


def did_document(doc):
    """The vessel's DID document, from vessel.json:
      verificationMethod, authentication   the owners' SSH keys that are Ed25519 (the ways they act on the vessel)
      service                              each output with a `url`: where the vessel publishes it; and its heartbeat
    (`type` is required of each service by DID Core: VesselOutput says it's one of the vessel's outputs,
    VesselHeartbeat that it's where the vessel says it's alive.)
    """
    did = doc["did"]
    methods = []
    owners = doc.get("owners") if isinstance(doc.get("owners"), list) else []
    for o in owners:
        for e in (o.get("entry") or []) if isinstance(o, dict) else []:
            mk = multikey(e.get("public-key") or "") if isinstance(e, dict) else None
            if mk:
                methods.append({"id": f"{did}#key-{len(methods) + 1}", "type": "Multikey", "controller": did,
                                "publicKeyMultibase": mk})
    outputs = doc.get("outputs") if isinstance(doc.get("outputs"), dict) else {}
    services = [{"id": f"{did}#{oid}", "type": "VesselOutput", "serviceEndpoint": o["url"]}
                for oid, o in outputs.items() if isinstance(o, dict) and isinstance(o.get("url"), str)]
    if isinstance(doc.get("heartbeat"), str):
        services.append({"id": f"{did}#heartbeat", "type": "VesselHeartbeat", "serviceEndpoint": doc["heartbeat"]})
    out = {"@context": ["https://www.w3.org/ns/did/v1", "https://w3id.org/security/multikey/v1"], "id": did}
    if methods:
        out["verificationMethod"] = methods
        out["authentication"] = [m["id"] for m in methods]
    if services:
        out["service"] = services
    return out


def cmd_did(a):
    root = find_root(a.dir)
    doc, _, problems = load_shape(root)
    if doc is None or not isinstance(doc.get("did"), str):
        die(f"{root / SHAPE}: {problems[0] if problems else 'no `did`'}")
    if a.where:
        where = did_web_location(doc["did"])
        if not where:
            die(f"{doc['did']} isn't a did:web: it isn't published at a web address")
        print(*where, sep="\t")
        return
    print(json.dumps(did_document(doc), indent=2, ensure_ascii=False))
