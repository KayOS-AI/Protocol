# This folder is a KayOS vessel

- `vessel.json`: its shape, everything the vessel is. A public record: never put a secret in it.
- `engine/`: what runs it. `python3 engine/vessel --help` for its commands.
- Its data and secrets are in `$VESSEL_DATA`, on the machine it runs on, never in git.

To do something to the vessel, follow its actions, in `engine/actions/`:

- [Add a key](engine/actions/add-key.md)
- [Add an owner](engine/actions/add-owner.md)
- [Power off](engine/actions/power-off.md): stop it running, keep everything
- [Reflect](engine/actions/reflect.md): make vessel.json match what's really there
- [Spawn a vessel](engine/actions/spawn.md)

After any change, run `python3 engine/vessel check`.
