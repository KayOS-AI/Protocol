#!/usr/bin/env bash
# starter-ui.sh: put this vessel's status page on the web. Run it once, as root, on the machine the vessel lives on:
#
#   ssh root@HOST 'bash /home/USER/vessel/engine/starter-ui.sh'
#
# It installs Caddy (which gets HTTPS certificates on its own) and points each https:// address in identity.json
# at the engine's status page (the `status-page` output). While the engine runs, it answers: ● ON. When it doesn't,
# Caddy answers for it: ○ OFF. Run it again after changing the addresses or the status page; it only rewrites this
# vessel's own Caddy file, /etc/caddy/vessel-<name>.caddy.
set -euo pipefail

die() { echo "starter-ui.sh: $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || die "run it as root: ssh root@HOST 'bash $(realpath "$0")'"
vessel=$(cd "$(dirname "$0")/.." && pwd)
[[ -f $vessel/identity.json ]] || die "no identity.json in $vessel"

# What to serve, from the shape: the vessel's name, its https:// addresses, and where the engine serves the page.
IFS=$'\t' read -r name domains serve < <(python3 -I - "$vessel" <<'EOF'
import glob, json, os, sys, urllib.parse
root = sys.argv[1]
identity = json.load(open(os.path.join(root, "identity.json")))
name = identity.get("name") or os.path.basename(root)
domains = [urllib.parse.urlparse(a).hostname for a in identity.get("addresses") or [] if a.startswith("https://")]
serve = ""
for f in sorted(glob.glob(os.path.join(root, "outputs", "*.json"))):
    o = json.load(open(f))
    if o.get("kind") == "status-page":
        serve = o.get("serve") or "127.0.0.1:8740"
        break
print(name, ", ".join(d for d in domains if d), serve, sep="\t")
EOF
)
[[ -n $domains ]] || die "identity.json has no https:// address to serve the page at"
[[ -n $serve ]] || die "no status-page output in outputs/: nothing to serve"

if ! command -v caddy >/dev/null; then
  echo "Installing Caddy…"
  apt-get update -q && apt-get install -y -q caddy
fi

site=/etc/caddy/vessel-$name.caddy
cat >"$site" <<EOF
# Written by $vessel/engine/starter-ui.sh from the vessel's shape. Don't edit: change the shape and run it again.
$domains {
	reverse_proxy $serve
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
echo "Serving $name's status page at: $(sed 's/, / /g; s/[^ ]*/https:\/\/&/g' <<<"$domains")"
echo "(Caddy file: $site)"
