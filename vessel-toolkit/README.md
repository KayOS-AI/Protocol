# vessel-toolkit

This is a reference implementation that bootstraps a Vessel compatible with the KayOS Protocol (see [RFC-1.md](../RFC-1.md)). 

- `template/` is the folder structure 
- `bin/vessel/` is a CLI for setting one up 
- `vscode/` is a VS Code extension that acts as a simple UI for interacting with a vessel. 

```sh
bin/vessel new omar-kayos.json               # the identity file is the seed 
cd omar-kayos && python3 engine/vessel check 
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

The file name is the vessel's name. `home` says where it runs (the folder defaults to `~/vessel`): `new` makes its running copy there. `vessel check` then walks you through the rest: wire up an input, register a loop, give someone access, publish an output, forward email etc.
