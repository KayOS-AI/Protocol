# Reflect

Make vessel.json true again: look at what's actually there and bring the shape in line. Use it after changes made by hand, or to write the shape of a vessel that never had one.

Read only. Reflecting changes vessel.json and nothing else: not the machine, not its services, not its data. Never read a secret's value: only its name and where it lives.

Look at the vessel's machine (its `home`, over SSH; this machine if it has none), and for each part of the shape:

- **owners**: every way in. `authorized_keys` (root's and the vessel user's), the hosting account, the vessel's own login list, support or update channels that can replace its software. A key no one can explain is still listed: say it's unknown.
- **keys**: credential files and environment variable names (`.env`, `secrets.env`, `credentials/`), by name and location.
- **inputs**: what comes in, and from where: mail, chat, APIs it polls, other vessels. Say in `note` what fetches each one.
- **loops**: cron (`crontab -l`, `/etc/cron.d`), systemd timers, and the vessel's own schedulers. A long list of jobs kept elsewhere can be one loop that points to it.
- **outputs**: what it serves (Caddy or nginx config, listening ports) and who can reach each one.
- **heartbeat**: the URL of its heartbeat; if it has none yet, its health check, and say so.

Then `python3 engine/vessel check`, and show the operator what changed (`git diff vessel.json`) before committing. What the schema can't express goes in `metadata`, not in made-up fields.
