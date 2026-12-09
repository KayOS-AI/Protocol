# The KayOS Protocol: the vessel shape

_Status: (draft) · 2026-12-08_

A **vessel** is a brain that acts for someone and has a persistent identity others can interact with.

**A vessel is a computer with a vessel folder**: a folder with an `identity.json` at its top (on a server,
`~/vessel`). That folder is its **shape**:

| Part | Answers |
|---|---|
| **Owners** | Who has full access, and how do they get in? |
| **Keys** | What does this brain hold, to reach other things? |
| **Inputs** | What flows in, and who may send it? |
| **Loops** | What runs? |
| **Outputs** | What does it publish, and who may read it? |

Three rules:

1. **Owners are everyone who *can* act on the brain**: run anything, read private data, or replace its
   software, by any route. Not who it answers to on paper.
2. **The shape reflects the true state.** Anything that grants access or runs MUST be in it. Anything on the
   machine the shape doesn't explain is **drift**: reported, never silently removed.
3. **No secrets.** The shape may say where a secret lives, never what it is.

## Addresses

`identity.json` lists the vessel's **`addresses`**: one or more URIs where it can be reached or identified, in any
scheme. Like identification in the real world, none of them is "the" vessel, and each counts for as much as its
history.

```json
"addresses": [
  "https://kayos.prosocialengineering.org",
  "mailto:count@in.prosocialengineering.org"
]
```

**`home`** is separate: it says where the vessel runs, and only owners use it (to push, and to ask what's
running). It is `ssh://user@host`, with the folder defaulting to `~/vessel`. A vessel without a `home` runs
nowhere yet, or only on the machine you're on.

```json
"home": "ssh://omar@kayos.prosocialengineering.org"
```

_Note:_ the repository's first commit never changes wherever the repo lives, so it is a stable id for the
vessel's **lineage**. Clones share it, so it can't tell two copies apart on its own.

## Who gets in

There are exactly three ways in, and each is declared where it applies:

| Who | Declared in | Example |
|---|---|---|
| **Owners**: full access | `identity.json`, with how each gets in (`entry`) | an SSH key that can push, the hosting account |
| **Senders**: feed one input | the input (`accepts`) | an SSH key locked to "drop one file", mail from one address |
| **Readers**: read one output | the output (`access`) | `"public"`, or `{ "people": […], "domains": […], "vessels": […] }` |

**Anyone who can do more than feed one input or read one output is an owner.** There is no in-between.

```json
{
  "name": "Ada Lovelace", "type": "person", "contact": "ada@example.org",
  "entry": [
    { "kind": "ssh-key", "public-key": "ssh-ed25519 AAAA…" },
    { "kind": "hosting-account", "issuer": "DigitalOcean" }
  ]
}
```

**Keys** are only what the vessel holds itself, to reach something else (an API token, a mailbox, another
vessel), each saying where its secret lives.

The repository is reached the same way. **Pushing** to it changes the brain, so whoever can push is an owner.
**Pulling** it shows the whole shape, so the repository is itself an output with its own `access`; `"public"`
means an anonymous route, such as the repository served read-only over HTTPS. Any static file host can serve git,
so even a vessel without a server of its own can be public.

## Core and extensions

The core is only what's above: a git repository whose top holds `identity.json` (with its `name`, `owners` and `addresses`) and
the four folders, one file per thing (the file name is its id), and a `kind` on every file. Everything else, such as new
kinds, extra fields or extra folders, is an extension. Unknown fields are ignored and unknown kinds are shown,
not acted on. An extension joins the core once several vessels use it the same way.

## Reference vessel

TODO