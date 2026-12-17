#!/usr/bin/env bash
# starter-ui.sh: put this vessel on the web: its status page, and, for a did:web, its DID document. Run it once, as
# root, on the machine the vessel lives on:
#
#   ssh root@HOST 'bash /home/USER/vessel/engine/starter-ui.sh'
#
# It installs Caddy (which gets HTTPS certificates on its own) and points the status page's `url` (the output with
# `serve`) at the engine's status page. While the engine runs, it answers: ● ON. When it doesn't,
# Caddy answers for it: ○ OFF. For a did:web, it writes the DID document (`engine/vessel did`, from vessel.json) to
# /var/lib/vessel/<its did, as a file name>/ and serves it where the DID says: /.well-known/did.json, or
# /<path>/did.json for did:web:host:path. Run it again after changing the status page or its url, the DID or
# the owners' keys; it only rewrites this vessel's own files: its Caddy file, /etc/caddy/vessel-<…>.caddy, and its
# DID document.
set -euo pipefail

die() { echo "starter-ui.sh: $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || die "run it as root: ssh root@HOST 'bash $(realpath "$0")'"
vessel=$(cd "$(dirname "$0")/.." && pwd)
[[ -f $vessel/vessel.json ]] || die "no vessel.json in $vessel"

# What to serve, from the shape: the vessel's display name, a file name from its DID, the domain of the status page's
# `url` (the output with `serve`), and where the engine serves the page.
IFS=$'\t' read -r name slug domains serve < <(python3 -I - "$vessel" <<'EOF'
import html, json, os, re, sys, urllib.parse
root = sys.argv[1]
vessel = json.load(open(os.path.join(root, "vessel.json")))
# The display name goes into the Caddy file's page: escaped for HTML, and without what Caddy would read itself.
name = re.sub(r"[`{}\t\n]", "", html.escape(vessel.get("name") or os.path.basename(root)))
slug = re.sub(r"[^a-z0-9]+", "-", (vessel.get("did") or os.path.basename(root)).lower()).strip("-")
domains, serve = [], ""
for o in (vessel.get("outputs") or {}).values():
    if isinstance(o.get("serve"), str):
        serve = o["serve"]
        url = o.get("url") or ""
        if url.startswith("https://") and urllib.parse.urlparse(url).hostname:
            domains.append(urllib.parse.urlparse(url).hostname)
        break
print(name, slug, ", ".join(d for d in domains if d), serve, sep="\t")
EOF
)

# A did:web: where its document goes (host, then path), and the document itself, made from vessel.json.
did_host="" did_path=""
if where=$(python3 -I "$vessel/engine/vessel" did --where "$vessel" 2>/dev/null); then
  IFS=$'\t' read -r did_host did_path <<<"$where"
  [[ $did_host != *:* ]] || die "the DID names a port ($did_host): Caddy here serves 443 only"
  [[ ", $domains, " == *", $did_host, "* ]] || domains=${domains:+$domains, }$did_host
  docroot=/var/lib/vessel/$slug
  mkdir -p "$docroot$(dirname "$did_path")"
  python3 -I "$vessel/engine/vessel" did "$vessel" >"$docroot$did_path.new"
  mv "$docroot$did_path.new" "$docroot$did_path"
  chmod -R a+rX /var/lib/vessel
fi
[[ -n $serve || -n $did_path ]] || die "nothing to put on the web: no output has \`serve\`, and the DID isn't a did:web"
[[ -n $domains ]] || die "no domain to serve at: give the status page (the output with \`serve\`) an https:// \`url\`, or the vessel a did:web"

if ! command -v caddy >/dev/null; then
  echo "Installing Caddy…"
  apt-get update -q && apt-get install -y -q caddy
fi

site=/etc/caddy/vessel-$slug.caddy
did_block="" page_block="	respond 404"
if [[ -n $did_path ]]; then
  did_block="	# The vessel's DID document (did:web), readable from anywhere, as the did:web spec asks.
	handle $did_path {
		root * $docroot
		header Content-Type application/json
		header Access-Control-Allow-Origin *
		file_server
	}"
fi
[[ -z $serve ]] || page_block="	reverse_proxy $serve"
cat >"$site" <<EOF
# Written by $vessel/engine/starter-ui.sh from the vessel's shape. Don't edit: change the shape and run it again.
$domains {
$did_block
	handle {
	$page_block
	}
	# The engine didn't answer, so the vessel is OFF: say so here, since the engine can't.
	# (No braces in the page: Caddy would read {…} as placeholders. Hence the inline styles.)
	handle_errors {
		header Content-Type "text/html; charset=utf-8"
		respond \`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="10"><title>$name · OFF</title></head><body style="font:16px/1.5 system-ui,sans-serif;margin:0;min-height:100vh;display:grid;place-items:center;background:#141212;color:#efe8e8"><main style="text-align:center;padding:2rem"><h1 style="font-size:1.25rem;font-weight:500;margin:0 0 1rem">$name</h1><div style="font-size:4rem;font-weight:700;letter-spacing:.05em;color:#9a8f8f"><span style="display:inline-block;width:.6em;height:.6em;border-radius:50%;border:.08em solid currentColor;box-sizing:border-box;vertical-align:.08em;margin-right:.25em"></span>OFF</div><p style="color:#b0a5a5;font-size:.9rem">The engine isn't running.</p></main></body></html>\` 503
	}
}
EOF

# The main Caddyfile only imports the vessels' files. On a fresh install it's Caddy's welcome page: replace it
# (kept as Caddyfile.default). Anything else is left alone and only gets the import line added.
caddyfile=/etc/caddy/Caddyfile
line='import /etc/caddy/vessel-*.caddy'
if ! grep -qxF "$line" "$caddyfile" 2>/dev/null; then
  if grep -q "The Caddyfile is an easy way" "$caddyfile" 2>/dev/null; then
    mv "$caddyfile" "$caddyfile.default"
    printf '%s\n' "$line" >"$caddyfile"
  else
    printf '\n%s\n' "$line" >>"$caddyfile"
  fi
fi

caddy validate --config "$caddyfile" --adapter caddyfile >/dev/null
systemctl reload caddy 2>/dev/null || systemctl restart caddy
[[ -z $serve ]] || echo "Serving $name's status page at: $(sed 's/, / /g; s/[^ ]*/https:\/\/&/g' <<<"$domains")"
[[ -z $did_path ]] || echo "Serving its DID document at: https://$did_host$did_path"
echo "(Caddy file: $site)"
