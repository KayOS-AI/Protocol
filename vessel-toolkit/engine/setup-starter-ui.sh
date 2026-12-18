#!/usr/bin/env bash
# setup-starter-ui.sh: put this vessel on the web (its status page, and, for a did:web, its DID document) and on email. Run it once, as
# root, on the machine the vessel lives on:
#
#   ssh root@HOST 'bash /home/USER/vessel/engine/setup-starter-ui.sh'
#
# It installs Caddy (which gets HTTPS certificates on its own) and points the status page's `url` (the output with
# `serve`) at the engine's status page. While the engine runs, it answers: ● ON. When it doesn't,
# Caddy answers for it: ○ OFF. For a did:web, it writes the DID document (`engine/vessel did`, from vessel.json) to
# /var/lib/vessel/<its did, as a file name>/ and serves it where the DID says: /.well-known/did.json, or
# /<path>/did.json for did:web:host:path. Run it again after changing the status page or its url, the DID or
# the owners' keys; it only rewrites this vessel's own files: its Caddy file, /etc/caddy/vessel-<…>.caddy, and its
# DID document.
#
# Mail: for each input whose `url` is mailto:<address>, it installs a mail server (OpenSMTPD) that takes mail for that
# address from the owners' `contact` addresses only, and hands each message to `engine/vessel mail-in`, which keeps
# it (in the input's `stores`) only if it's DKIM-signed by the sender's domain. Receive only: it sends nothing. The
# mail server is the machine's, so one vessel per machine can have mail: /etc/smtpd.conf is written for it. Until the
# address's domain has an MX record pointing here, nobody's mail comes: it's set up, and unused. Run it again after
# changing the owners or the mail inputs.
set -euo pipefail

die() { echo "setup-starter-ui.sh: $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || die "run it as root: ssh root@HOST 'bash $(realpath "$0")'"
vessel=$(cd "$(dirname "$0")/.." && pwd)
[[ -f $vessel/vessel.json ]] || die "no vessel.json in $vessel"

# What to serve, from the shape: the vessel's display name, a file name from its DID, the domain of the status page's
# `url` (the output with `serve`), where the engine serves the page, and where its heartbeat goes (an https://
# `heartbeat`: host, then path). Separated by \x1f, which read doesn't merge when a field is empty, as it does tabs.
IFS=$'\x1f' read -r name did slug domains serve beat_host beat_path < <(python3 -I - "$vessel" <<'EOF'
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
beat = urllib.parse.urlparse(vessel.get("heartbeat") or "")
beat_host, beat_path = (beat.hostname, beat.path or "/") if beat.scheme == "https" and beat.hostname else ("", "")
print(name, vessel.get("did") or root, slug, ", ".join(d for d in domains if d), serve, beat_host, beat_path, sep="\x1f")
EOF
)
# The first line of each file this writes: the vessel it belongs to (by its DID; its folder can move).
user=$(stat -c %U "$vessel")
owned="# Belongs to the vessel $did"
mark="$owned ($vessel). Made from its shape (vessel.json): change that, not this file."

# Mail, from the shape: the mail inputs (id, address, folder) and the owners' addresses.
inputs=() owners=()
while IFS=$'\t' read -r what a b c; do
  case $what in
    input) inputs+=("$a"$'\t'"$b"$'\t'"$c") ;;
    owner) owners+=("$a") ;;
  esac
done < <(python3 -I "$vessel/engine/vessel" mail-owners "$vessel")

if ((${#inputs[@]})); then
  ((${#owners[@]})) || die "the vessel takes mail, but no owner's \`contact\` is an email address: nobody could write to it"
  [[ $vessel =~ ^[A-Za-z0-9/._-]+$ ]] || die "the mail server can't run the engine from $vessel: give it a path without spaces or quotes"
  conf=/etc/smtpd.conf
  fresh=""
  if ! command -v smtpd >/dev/null; then
    ! command -v sendmail >/dev/null || die "another mail server is installed here (there's a sendmail): setup-starter-ui.sh sets up OpenSMTPD, and won't replace it"
    echo "Installing OpenSMTPD…"
    apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends opensmtpd python3-dkim
    fresh=1
  fi
  python3 -I -c 'import dkim' 2>/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends python3-dkim
  # Whose the config is: its first line names the vessel it belongs to.
  first=$(head -n1 "$conf" 2>/dev/null || true)
  if [[ -f $conf && -z $fresh && $first != "$owned "* ]]; then
    [[ $first != "# Belongs to the vessel "* ]] || die "$conf belongs to another vessel (${first#\# Belongs to the vessel }): one vessel per machine can have mail"
    die "$conf doesn't belong to a vessel: move it aside (mv $conf $conf.mine) and run this again"
  fi

  # The owners: the mail server takes mail only from these (the envelope's sender, at the door). mail-in then
  # checks the message's From and its DKIM signature, against vessel.json as it is when the mail comes.
  printf '%s\n' "${owners[@]}" >/etc/smtpd.vessel-owners.new
  mv /etc/smtpd.vessel-owners.new /etc/smtpd.vessel-owners

  {
    echo "$mark"
    echo "# Mail for the vessel's mail inputs, from its owners only; and this machine's own mail, as Ubuntu sets it up."
    echo "table aliases file:/etc/aliases"
    echo "table vessel_owners file:/etc/smtpd.vessel-owners"
    echo "table vessel_user { \"@\" = \"$user\" }   # the vessel's mail goes to its user, who runs mail-in"
    echo "listen on 0.0.0.0   # every IPv4 address, this machine's own (127.0.0.1) included"
    echo 'action "local" mbox alias <aliases>'
    echo 'action "relay" relay'
    for i in "${inputs[@]}"; do
      IFS=$'\t' read -r id address folder <<<"$i"
      echo "action \"vessel-$id\" mda \"/usr/bin/python3 -I $vessel/engine/vessel mail-in $id $vessel\" virtual <vessel_user>"
    done
    for i in "${inputs[@]}"; do
      IFS=$'\t' read -r id address folder <<<"$i"
      echo "match from any mail-from <vessel_owners> for domain \"${address#*@}\" rcpt-to \"$address\" action \"vessel-$id\""
    done
    echo 'match for local action "local"'
    echo 'match from local for any action "relay"'
  } >"$conf.new"
  out=$(smtpd -n -f "$conf.new" 2>&1) || die "OpenSMTPD doesn't accept the config it was given ($conf.new): $out"
  mv "$conf.new" "$conf"
  if command -v ufw >/dev/null && ufw status | grep -q "^Status: active"; then ufw allow 25/tcp >/dev/null; fi
  systemctl restart opensmtpd
  sleep 2
  if command -v ss >/dev/null && [[ -z $(ss -Hltn 'sport = :25') ]]; then
    die "OpenSMTPD didn't start: nothing listens on port 25 (see: journalctl -u opensmtpd)"
  fi

  for i in "${inputs[@]}"; do
    IFS=$'\t' read -r id address folder <<<"$i"
    domain=${address#*@}
    echo "Taking mail for $address from ${owners[*]}, into \$VESSEL_DATA/$folder/new/ (log: inputs.$id.log)."
    mx=$(command -v dig >/dev/null && dig +short MX "$domain" | sort -n | head -n1 | awk '{print $2}' | sed 's/\.$//' || true)
    if [[ -n $mx ]]; then
      echo "  $domain's mail goes to $mx (its MX record). If that isn't this machine, mail for it won't come here."
    else
      echo "  It comes once $domain's DNS sends mail here, with these records (until then, nothing comes):"
      echo "    $domain.  MX  10 $domain."
      echo "    $domain.  A   <this machine's IP>"
    fi
  done
fi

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
# The heartbeat: a folder the engine (running as the vessel's user) rewrites it in, served from there as a static file.
if [[ -n $beat_host ]]; then
  [[ $beat_path =~ ^/[A-Za-z0-9/._-]*$ ]] || die "the heartbeat's path ($beat_path) has characters Caddy would misread"
  [[ ", $domains, " == *", $beat_host, "* ]] || domains=${domains:+$domains, }$beat_host
  live=/var/lib/vessel/$slug/live
  install -d -m 755 "/var/lib/vessel" "/var/lib/vessel/$slug"
  install -d -m 755 -o "$user" -g "$(id -gn "$user")" "$live"
fi
if [[ -z $serve && -z $did_path && -z $beat_host ]]; then
  ((${#inputs[@]})) && exit 0
  die "nothing to put on the web: no output has \`serve\`, the DID isn't a did:web, and there's no https:// heartbeat"
fi
[[ -n $domains ]] || die "no domain to serve at: give the status page (the output with \`serve\`) an https:// \`url\`, or the vessel a did:web"

if ! command -v caddy >/dev/null; then
  echo "Installing Caddy…"
  apt-get update -q && apt-get install -y -q caddy
fi

site=/etc/caddy/vessel-$slug.caddy
did_block="" beat_block="" page_block="	respond 404"
if [[ -n $beat_host ]]; then
  beat_block="	# The heartbeat, a static file the engine rewrites every few seconds: cacheable for a few seconds, readable
	# from anywhere. Served whether or not the engine runs: how old it is says whether the vessel is alive.
	handle $beat_path {
		root * $live
		rewrite * /heartbeat.json
		header Content-Type application/json
		header Cache-Control \"public, max-age=5\"
		header Access-Control-Allow-Origin *
		file_server
	}"
fi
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
$mark
$domains {
$did_block
$beat_block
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
[[ -z $beat_host ]] || echo "Serving its heartbeat at: https://$beat_host$beat_path (the engine rewrites it while it runs)"
echo "(Caddy file: $site)"
