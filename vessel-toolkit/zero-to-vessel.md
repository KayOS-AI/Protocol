# Zero to a vessel: a runbook for an agent

You are an agent. Follow this to give a person a vessel of their own: a new DigitalOcean droplet, with a vessel on it,
at their domain, on the web, with its status page and DID document. You need only what's on any developer machine:
`bash`, `curl`, `ssh`, `ssh-keygen`, `git`, `python3` and `dig`, and a clone of this repo
(`git clone https://github.com/KayOS-AI/Protocol`). Nothing to install.

What you end with:

- a droplet (Ubuntu 24.04), with a user for the vessel, who logs in with the owner's SSH key;
- DNS records in DigitalOcean: an A record for the vessel's host, and an MX record if it takes mail;
- the vessel, in `~/vessel` on the droplet, ON, kept on by cron, with a copy on this machine
  (`<work>/<folder>`) that pushes to it;
- `https://<host>`: its status page, and `https://<host>/.well-known/did.json`: its DID document (`did:web:<host>`);
- if wanted, `vessel@<host>`: mail from the owner, kept by the vessel (receive only: it sends nothing).

## Rules

1. **The token is never yours to see.** The person saves it in a file themselves (step 0). You use it only through
   `do-api` (below). Never print it, echo it, paste it into a command, or ask them to paste it into the chat. If they
   do, tell them to revoke it and make another.
2. **Spend money only after a "yes".** Step 2 is the only step that costs anything. Show the price and wait.
3. **Check before you do.** Every step first checks whether it's done already (the state file says what you made). A
   rerun picks up where the last one stopped. It never makes a second droplet or a second record.
4. **Stop on what you didn't expect, and ask.** Some examples: a record already on the host, a droplet or folder with
   the same name, a zone that isn't on DigitalOcean, a check that fails. Don't work around any of it: don't delete or
   overwrite anything you didn't make in this run.
5. **Undo is part of the job.** If a step fails after the droplet exists, say what exists now, what it costs, and
   offer to undo it (step 9 lists how). Don't undo without a "yes".
6. **Nothing about the person leaves this machine** except what DigitalOcean needs and what the vessel publishes by
   design (its name, its owners and their public keys, in its DID document and vessel.json).

## The helper: `do-api`

Write this to `<work>/do-api`, then `chmod +x` it. It's the only thing that reads the token. It prints the response
body, and exits non-zero on an HTTP error, after printing the error body (which never holds the token).

```bash
#!/usr/bin/env bash
# do-api METHOD PATH [JSON]: call the DigitalOcean API (https://api.digitalocean.com/v2/PATH).
# The token is read from $DO_TOKEN_FILE (default ~/.config/vessel/digitalocean-token), never from the command line.
set -euo pipefail
method=$1 path=$2 body=${3:-}
token_file=${DO_TOKEN_FILE:-$HOME/.config/vessel/digitalocean-token}
[[ -r $token_file ]] || { echo "do-api: no token at $token_file" >&2; exit 2; }
args=(-sS --fail-with-body -X "$method" -H "Content-Type: application/json" "https://api.digitalocean.com/v2/$path")
[[ -z $body ]] || args+=(--data "$body")
{ printf 'header = "Authorization: Bearer '; tr -d '\r\n' <"$token_file"; printf '"\n'; } | curl -K - "${args[@]}"
```

Read fields out of responses with `python3 -c`, for example:

```bash
./do-api GET account | python3 -c 'import json,sys; a=json.load(sys.stdin)["account"]; print(a["status"], a["droplet_limit"])'
```

## The state file

`<work>/<folder>.provision` holds what this run made: one `name=value` per line, never a secret. Write each line
as soon as the thing exists. It's how a rerun knows where it stopped, and how undo knows what to remove.

```
host=vessel.example.org
zone=example.org
droplet_id=…
ip=…
ssh_key_id=…            (only if this run added the key to the DigitalOcean account)
record_a=…
record_mx=…             (only with mail)
```

## 0. Ask for everything, once

Ask these together, in one message, with the defaults filled in, so the person answers once:

| What | Default | Becomes |
|---|---|---|
| The vessel's name | | `name`, and (lowercased, `-` for spaces) the seed file's and the folder's name: `<folder>` |
| The owner: name, email | | `owners[0]`: `name`, `contact` |
| Person or company | person | `owners[0].type` |
| The host: a name under a domain they have on DigitalOcean DNS | | `did:web:<host>`, the status page `https://<host>`, the A record |
| The user on the droplet | the owner's first name, lowercase | `home: ssh://<user>@<host>/~/vessel` |
| Their SSH public key | `~/.ssh/id_ed25519.pub` | the way in: root's and the user's `authorized_keys`, and `owners[0].entry` |
| Region | `nyc3` | the droplet's region |
| Size | `s-1vcpu-1gb` (1 vCPU, 1 GB, about $6/month) | the droplet's size |
| Mail to the vessel? | no | `inputs.mail`: `mailto:vessel@<host>`, and an MX record |
| Where to keep the vessel's folder on this machine | `~/vessels` | `<work>` |

The SSH key must be one this machine's `ssh` uses with no options: in `~/.ssh` under a default name, or loaded in
the ssh agent. `vessel new` runs plain `ssh` and `git push`. If they have no key, offer `ssh-keygen -t ed25519`.

And tell them to make the token themselves, in their own terminal, not in the chat:

> 1. At cloud.digitalocean.com → API → Tokens, make a token. A custom-scoped one is best:
>    `account:read`, `droplet:create/read/delete`, `ssh_key:create/read/delete`, `domain:create/read/update/delete`,
>    `regions:read`, `sizes:read`, `image:read`. If unsure, a full-access one that expires in 1 day.
> 2. Save it where the agent can use it without seeing it. Paste it at the prompt; nothing shows:
>    ```
>    mkdir -p ~/.config/vessel && (umask 077; read -rsp 'Token: ' t && printf '%s' "$t" > ~/.config/vessel/digitalocean-token; echo)
>    ```

The token stays with the person. It can make droplets on their bill, so it doesn't go on the vessel. They can revoke
it after step 9. Undo needs a token, but any one with the scopes above will do.

## 1. Preflight: read-only, nothing made yet

Run each check. On any failure, stop and tell the person what's wrong and how to fix it.

- **The token works and the account can make a droplet:** `GET account`. `status` is `active`, and
  `GET droplets?per_page=200` has fewer droplets than `droplet_limit`. If this answers 401, the token is wrong. If
  it answers 403, the error names the scope it lacks.
- **The zone is on DigitalOcean:** the zone is the longest suffix of the host that `GET domains/<suffix>` finds
  (for `vessel.example.org`, try `vessel.example.org`, then `example.org`). Then `dig +short NS <zone>` must list
  `ns1.digitalocean.com.` (or ns2/ns3). If the zone isn't there, stop. Moving a domain's DNS to DigitalOcean is the
  person's step, at their registrar, and it moves all of the domain's records. Never do it for them.
- **The host is free:** `GET domains/<zone>/records?name=<host>&per_page=200` lists nothing (no A, AAAA, CNAME or
  MX), and `dig +short <host>` returns nothing.
- **The name is free:** no droplet is named `<host>` (`GET droplets?name=<host>`). `<work>/<folder>` doesn't exist.
- **The SSH key is a key:** `ssh-keygen -lf <key.pub>` succeeds, and its fingerprint (`ssh-keygen -lf <key.pub> -E md5`,
  less the `MD5:`) is either in the account already (`GET account/keys/<fingerprint>` → 200), or will be added in step 3.
- **The region and size exist, and the price:** `GET sizes?per_page=200`: the size's `slug` is there, its
  `regions` include the region, and `available` is true. Note `price_monthly`.
- **The tools are here:** `python3 --version`, `git --version`, `dig -v`, `curl --version` (7.76 or later, for
  `--fail-with-body`).

## 2. Confirm the cost

Show the person exactly what will be made, then wait for "yes":

> A droplet `<host>`, `<size>` in `<region>`, Ubuntu 24.04: **$<price_monthly>/month**, billed by the hour until
> it's destroyed. DNS records in `<zone>`: A `<host>` (and MX `<host>`). No charge for those.
> Go ahead?

## 3. The droplet

If the state file has a `droplet_id`, skip to "wait for it".

**The SSH key in the account.** If the fingerprint isn't there:
`POST account/keys` with `{"name": "<host> owner", "public_key": "<the .pub line>"}`. Write `ssh_key_id=` to the
state file. Then use the fingerprint below.

**The cloud-init user data.** It makes the vessel's user, with the owner's key, installs what the engine needs, and
opens the firewall to SSH and the web (`setup-starter-ui.sh` opens 25 itself, if the vessel takes mail):

```yaml
#cloud-config
users:
  - name: <user>
    shell: /bin/bash
    ssh_authorized_keys:
      - <the .pub line>
package_update: true
packages: [git, python3, python3-jsonschema, cron]
runcmd:
  - [ufw, allow, OpenSSH]
  - [ufw, allow, 80/tcp]
  - [ufw, allow, 443/tcp]
  - [ufw, --force, enable]
```

**Make it.** Build the JSON with python3, so the YAML is quoted right:

```bash
python3 - <<'EOF' > droplet.json
import json
user_data = open("cloud-init.yaml").read()
print(json.dumps({"name": "<host>", "region": "<region>", "size": "<size>", "image": "ubuntu-24-04-x64",
                  "ssh_keys": ["<fingerprint>"], "user_data": user_data}))
EOF
./do-api POST droplets "$(cat droplet.json)"
```

Write `droplet_id=` (from `droplet.id`) to the state file at once.

**Wait for it.** Poll `GET droplets/<droplet_id>` every 10 seconds, until `droplet.status` is `active` and
`networks.v4` has an entry with `type` `public`. Its `ip_address` is the IP. Write `ip=`. Stop after 5 minutes.

## 4. DNS

Make each record unless the state file has it. Make them now, so they spread while the droplet finishes setting up.
`<name>` is the host relative to the zone (`vessel` for `vessel.example.org` in `example.org`; `@` if the host is
the zone itself).

- A: `POST domains/<zone>/records` with `{"type": "A", "name": "<name>", "data": "<ip>", "ttl": 300}`.
  Write `record_a=` (`domain_record.id`).
- MX, only with mail: `{"type": "MX", "name": "<name>", "data": "<host>.", "priority": 10, "ttl": 300}` (the
  trailing dot matters). Write `record_mx=`.

**Wait for the machine:** `ssh -o StrictHostKeyChecking=accept-new root@<ip> cloud-init status --wait`. It's done
when it prints `status: done`. Then `ssh root@<ip> 'id <user> && git --version && python3 -c "import jsonschema"'`.

**Wait for the name:** until `dig +short A <host> @1.1.1.1` prints the IP (every 15 seconds; stop after 10
minutes). First check it's right at the source: `dig +short A <host> @ns1.digitalocean.com`. Then trust the host's
key under its name: `ssh -o StrictHostKeyChecking=accept-new <user>@<host> true`.

## 5. The seed

Write `<work>/<folder>.json`. The folder `vessel new` makes is named after this file. Fill in from step 0. Leave
out `inputs` without mail. `outputs` replaces the template's whole, so keep `access` and `serve` as they are.

```json
{
  "version": "0.1",
  "name": "<name>",
  "did": "did:web:<host>",
  "home": "ssh://<user>@<host>/~/vessel",
  "owners": [
    {
      "name": "<owner name>",
      "type": "person",
      "contact": "<owner email>",
      "entry": [
        { "public-key": "<key type> <key>", "note": "<owner name>'s key" },
        { "note": "The DigitalOcean account that owns the droplet (<host>) and DNS for <zone>: console, root password reset, rebuild." }
      ]
    }
  ],
  "inputs": {
    "mail": { "url": "mailto:vessel@<host>", "stores": "$VESSEL_DATA/mail/", "note": "Mail from the owners: anyone else's is refused." }
  },
  "outputs": {
    "status": { "access": "public", "serve": "127.0.0.1:8740", "url": "https://<host>", "note": "Status page." }
  }
}
```

`public-key` is the key type and the key from the .pub line, without the comment at the end.

## 6. The vessel

If `<work>/<folder>` exists, this step is done. Otherwise:

```bash
cd <work> && <protocol>/vessel-toolkit/engine/vessel new <folder>.json
```

It makes the vessel in `<work>/<folder>`, makes `~/vessel` on the droplet, pushes to it, and turns it on there.
If it stops with `~/vessel` already there, stop and ask. If it fails after making `<work>/<folder>`, show the error
and ask before removing anything.

## 7. On the web

```bash
ssh root@<host> 'bash /home/<user>/vessel/engine/setup-starter-ui.sh'
```

It installs Caddy and serves the status page and the DID document at `https://<host>`; Caddy gets the certificate
on its own. With mail, it installs OpenSMTPD and opens port 25. It's safe to run again.

## 8. Check it's ready

It isn't ready until each of these passes. Caddy can take a minute or two to get the certificate: retry for up
to 3 minutes.

- `curl -fsS https://<host>/heartbeat.json` is JSON whose `did` is `did:web:<host>` and whose `now` (Unix seconds)
  is within 15 seconds of `date +%s`. `vessel new` set this as the vessel's `heartbeat`.
- `curl -fsS https://<host>/.well-known/did.json` is JSON whose `id` is `did:web:<host>`.
- `cd <work>/<folder> && python3 engine/vessel status` says ON, with no problems and no drift.
- With mail: `ssh root@<host> "ss -Hltn 'sport = :25'"` prints a line, and `dig +short MX <host> @1.1.1.1` prints
  `10 <host>.`.

## 9. Hand off

Tell the person, in one message:

- **What exists:** the droplet (ID, IP, size, region, and $/month), the records, and the vessel: `https://<host>`, its
  DID, and its folder here (`<work>/<folder>`) and on the droplet (`/home/<user>/vessel`).
- **How to use it:** `ssh <user>@<host>`; changes go in the folder here, then `git push`; `python3 engine/vessel
  status`. With mail: write to `vessel@<host>` from `<owner email>`, from a provider that DKIM-signs (most do).
- **The token:** it's no longer needed. Revoke it, or keep it for undo. It's at `~/.config/vessel/digitalocean-token`.
- **How to undo,** each part on its own, from `<work>`, with the IDs filled in:

```bash
./do-api DELETE droplets/<droplet_id>                    # the droplet, and with it the vessel there; billing stops
./do-api DELETE domains/<zone>/records/<record_a>        # the A record
./do-api DELETE domains/<zone>/records/<record_mx>       # the MX record (with mail)
./do-api DELETE account/keys/<ssh_key_id>                # the key, only if this run added it
ssh-keygen -R <host>; ssh-keygen -R <ip>                 # this machine's memory of the droplet's host key
rm -rf <work>/<folder>                                   # the vessel's copy here: ask first, it may hold changes
```

Keep `<work>/<folder>.provision` and `<work>/<folder>.json`: they say what was made, and with them, a rerun can make it again.
