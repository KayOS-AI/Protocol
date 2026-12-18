# Add a key

A key is a token, account or password the vessel holds. Getting it is work in the world; vessel.json only records it.

1. **Get the key.** From the service itself (Cloudflare, Anthropic, …), scoped to what the vessel needs and no more. Ask the operator for it if you can't make it yourself.
2. **Put the secret on the machine the vessel runs on** (its `home`; this machine if it has none), never in git:

   ```sh
   python3 engine/vessel key <id> --service "<who it's for>" --grants "<what it lets the vessel do>" --expires <YYYY-MM-DD|never>
   ```

   It reads the secret from stdin (pipe it in, or type it when asked), writes it to `$VESSEL_DATA/keys/<id>` (mode 600), and adds `keys.<id>` to vessel.json. For a vessel with a `home`, run it there, over SSH.
3. **Say what uses it.** If an input fetches with it, set that input's `key: "<id>"`. If a loop reads it, add `<id>` to the loop's `reads`.
4. **Check:** `python3 engine/vessel check`, then commit vessel.json (it holds where the secret is, never the secret).

A secret held somewhere else (a `.env` line, a provider like Composio) is still a key: add `keys.<id>` by hand, with `secret` saying where it lives, e.g. `".env CLOUDFLARE_TOKEN"`.
