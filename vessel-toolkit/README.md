# vessel-toolkit

Make KayOS vessels: a folder with an `identity.json` and four folders beside it (the shape, per [the protocol](../RFC-1.md)). `template/` is the structure, and `bin/vessel` is a CLI  for generating new ones / updating existing ones. 

`vscode/` contains a VS Code extension that acts as a simple UI for interacting with a given vessel (whether it's running locally or on a remote server). 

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
