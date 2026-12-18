# Power off

Stop the vessel running, and keep everything else. `python3 engine/vessel on` brings it back.

1. **Turn it off where it runs**: on this machine for a vessel without a `home`, else on its `home`, over SSH, in the vessel's folder there (`~/vessel` unless its `home` names another):

   ```sh
   python3 engine/vessel off                                   # here
   ssh <user>@<host> 'cd ~/vessel && python3 engine/vessel off'  # on its home
   ```

   It takes the vessel's lines out of cron (keep-alive, and every loop that `runs-on: cron`) and stops the engine. On a Mac, if `crontab` hangs, it's waiting for permission: allow it in System Settings → Privacy & Security, or the cron lines stay and bring the engine back within a minute.
2. **See that it's off:** `python3 engine/vessel status` says OFF, and the vessel's lines are gone from `crontab -l`. Its heartbeat stops changing, so whoever reads it sees OFF within 15 seconds.

What stays: the shape, the engine and its git history; its data and secrets in `$VESSEL_DATA`; its keys at their services; its owners' access; and on a server, what `setup-starter-ui.sh` set up (the web server keeps serving the last heartbeat, which reads as OFF).
