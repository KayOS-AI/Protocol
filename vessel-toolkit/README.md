# vessel-toolkit

Make KayOS vessels: a folder with an `identity.json` and four folders beside it (the shape, per [the protocol](../RFC-1.md)).

| Path | What |
|---|---|
| `template/` | What a new vessel starts as: an empty shape and a README |
| `bin/vessel` | The CLI (Python 3, standard library only) |

```sh
bin/vessel new omar-kayos.json                # the identity file is the seed (or: vessel new, and answer)
cd ~/vessels/omar-kayos && python3 engine/vessel check   # what's sound, and what to do next
```

A vessel starts from its identity file, `<name>.json`:

```json
{
  "name": "omar-kayos",
  "addresses": [],
  "home": "ssh://ubuntu@203.0.113.5",
  "owners": [
    { "name": "Omar", "type": "person", "contact": "omar@example.org",
      "entry": [ { "kind": "ssh-key", "public-key": "ssh-ed25519 AAAA…" } ] }
  ]
}
```

The file name is the vessel's name. `home` says where it runs (the folder defaults to `~/vessel`): `new` makes its running copy there, pushes, and reports any SSH key that can log in there but that no owner declares. `vessel check` then walks you through the rest: wire up an input, register a loop, give someone access, publish an output, forward email.