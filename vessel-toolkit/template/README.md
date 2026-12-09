# {{name}}

A KayOS vessel: a brain that acts for someone. This folder is its shape:

| File or folder | Answers |
|---|---|
| `identity.json` | The `owners` this brain belongs to, its `addresses` (how it can be reached) and its `home` (where it runs) |
| `keys/` | What this vessel has access to |
| `inputs/` | What flows in |
| `loops/` | What runs |
| `outputs/` | What it publishes, and who can access it |

Alongside the shape:
- `code/` holds what the loops run.
- `engine/` holds the engine that makes the shape real.

Run `python3 engine/vessel check` (or press ⇧⌘B in VS Code) to see whether the shape is sound and what to do next.
