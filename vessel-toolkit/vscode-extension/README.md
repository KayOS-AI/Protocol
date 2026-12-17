# vessel-toolkit/vscode

A basic UI for a vessel: a VS Code extension that shows the vessel's state, using the shape defined in
[the protocol](../../RFC-1.md).

Open a vessel's folder (locally, or on its server through Remote-SSH) and VS Code becomes that vessel:
- **The shape:** owners, keys, inputs, loops and outputs, with problems from `check`.
- **Whether it's alive:** the vessel's name with a dot that blinks on each heartbeat; STUCK or OFF when it isn't.
- **Its own look:** each vessel sets its own colours in its `.vscode/settings.json`, so switching windows is
  switching context.

Like the engine, it's a reference implementation: a starting point, extended as needed.

## What it shows

- **The status bar:** `● omar-kayos`, the dot blinking with each heartbeat. It says **◐ STUCK** when the beat goes
  stale, and **○ OFF** when the engine doesn't answer. Click it to open the status page.
- **The Vessel sidebar** (the ◉ icon in the activity bar) has two views:
  - **Shape**, what the vessel is: owners, keys, inputs, loops and outputs, with each loop's state and last run.
    Clicking an item opens its file, except an output you can look at, which opens in a VS Code tab (the Simple Browser): the status
    page, a `page` output's `file` as the engine serves it (`/pages/<file name>`, beside the status page), or any
    output with a `url`. Its JSON is still one click away, on the row's `{}` button. Its title bar has buttons for the **Status Page** and **Refresh**.
  - **Actions**, what you can do: every task in the vessel's `.vscode/tasks.json`; click one to run it. Add a task
    there and it shows up.

It switches on by itself in any folder with an `identity.json` at its top. It's plain JavaScript (`extension.js`),
with no dependencies and no build step.

## Install

Link this folder into VS Code's extensions, then reload VS Code (⇧⌘P → "Developer: Reload Window"):

```sh
ln -s ~/Workspace/Protocol/vessel-toolkit/vscode-extension ~/.vscode/extensions/kayos.vessel-0.0.1
```

It's a link, so when `extension.js` or `package.json` changes, the extension notices and offers **Reload** to run the
new version. To remove it, delete the link.

For a vessel on a server (opened with Remote-SSH), the extension has to be on the server, because it runs next to
the vessel's files. Copy this folder to `~/.vscode-server/extensions/kayos.vessel-0.0.1` there.
