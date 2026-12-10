# Making a new vessel on a server

This guide is for creating a vessel on a fresh Ubuntu server you have root access on that you can access via `ssh root@example.org`. The only dependencies are:

```
apt-get update && apt-get install -y git python3 cron
```

## 1. The identity file

A vessel is created from an identity file that describes its owner(s) and where it lives. Here is what an `example.org.json` might look like:

```json
{
  "name": "example.org",
  "addresses": [
    "https://example.org"
  ],
  "home": "ssh://USER@example.org",
  "owners": [
    {
      "name": "USER", "type": "person", "contact": "USER@example.org",
      "entry": [ { "kind": "ssh-key", "public-key": "ssh-ed25519 AAAA…" } ]
    },
    {
      "name": "Example Hosting Co.", "type": "company", "contact": "ops@example.com",
      "entry": [ { "kind": "hosting-account", "issuer": "DigitalOcean" } ]
    }
  ]
}
```

## 2. `vessel new`

```sh
vessel-toolkit/bin/vessel new example.org.json
```

What it does, in order (stopping at the first failure):

1. On the server (`home`), it makes an empty repository at `~/vessel`. It fails if something is already there.
2. On your machine, it makes the folder `example.org/` next to the identity file: the template, your identity file as
   `identity.json`, and the engine as `engine/vessel`. Then it makes the first commit.
3. It pushes that commit to the server. From then on, `git push` is how you change the vessel.
4. On the server, it runs `engine/vessel on`, which **turns the vessel on**:
   - It starts the engine, `engine/vessel run`: one process that runs every loop in the shape. It picks up each
     push within seconds, and restarts itself when a push brings a new engine.
   - It adds one line to `USER`'s crontab: every minute, start the engine if it isn't running. That keeps the
     vessel on after a crash or a reboot, with no root needed. See it with `crontab -l`.
   - It installs a git hook, so every push answers back in your terminal: is the shape sound, and is the vessel
     ON?

## The engine, ON and OFF

The vessel is **ON** while its engine runs, and **OFF** otherwise. Nothing else decides it.

| Command (in the vessel's folder) | Does |
|---|---|
| `python3 engine/vessel on` | turn it on here, and keep it on |
| `python3 engine/vessel off` | turn it off here: stop the engine and its loops, and remove the cron line |
| `python3 engine/vessel run` | run the engine in this terminal, so you can watch it (Ctrl-C stops it) |
| `python3 engine/vessel status` | ON or OFF, each loop's last run, problems, drift |

- **It's self-contained.** The engine needs only python3, plus something that keeps one process alive: cron by
  default, or a systemd unit, launchd on a Mac, a container, or a terminal tab. It works the same on a droplet, a
  laptop or a Raspberry Pi.
- **What it writes,** all under `USER`'s home:
  - what it's doing: `~/.local/state/vessel/<name>/engine.json`, every few seconds;
  - each loop's output: `~/.local/state/vessel/<name>/logs/<loop>.log`;
  - the loops' data: `~/.local/share/vessel/<name>/`, which loops find as `$VESSEL_DATA`.
- **Moving a vessel** starts with `vessel off` on the old machine.

## 3. Check it

```sh
cd ~/vessels/example.org
python3 engine/vessel check      # is the shape sound, and what's next?
python3 engine/vessel status     # ON or OFF, and each loop's last run (asks the server)
```

In VS Code, open the folder and press ⇧⌘B. Problems show up in the Problems panel.

## 4. The status page

Every new vessel comes with one output, `outputs/status.json`: a public page that says whether the vessel is
**● ON** or **○ OFF**.
- **The engine serves it** on `127.0.0.1:8740` while it runs.
- **To put it on the web,** run this once as root on the server. Your vessel's domain must already point at the
  server:
  ```sh
  ssh root@example.org 'bash /home/USER/vessel/engine/starter-ui.sh'
  ```
  It installs Caddy, which gets HTTPS certificates on its own, and serves the page at every `https://` address in
  `identity.json`.
- **When the engine doesn't answer, Caddy shows ○ OFF itself.** The page is honest even when the engine is dead.
- **Run it again** whenever you change the addresses or the status page.

## Next

`check` lists the next steps: wire up an input, add a loop, add another owner, publish an output. Each one is a
file in the vessel's folder, committed and pushed.
