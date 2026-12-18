# Add an owner

An owner is anyone who can act on the vessel: run anything, read its private data, or replace its software, by any route. Making someone an owner means giving them that access, in the world. vessel.json only records it, and must never claim access that isn't real.

1. **Give them access**, the way they'll actually use it. For example:
   - SSH: add their public key to `~/.ssh/authorized_keys` of the vessel's user on its `home` (or root's).
   - A hosting account (DigitalOcean, …): invite them there.
   - The vessel's own login: add them where it keeps its people.
2. **Record them** in vessel.json's `owners`: `name`, `type` (`person` or `company`: someone who can be held to account, never a group), `contact`, and one `entry` per way in. An SSH key's entry is `{"public-key": "ssh-ed25519 AAAA… comment"}`; anything else is described in its own fields or a `note`.
3. **Check:** `python3 engine/vessel check`, then commit. Once it's running, the engine compares the machine's `authorized_keys` with the owners' `public-key`s every hour, and `python3 engine/vessel status` reports any key no owner declares.

Removing an owner is the same, the other way round: take their access away first, then remove them from `owners`.
