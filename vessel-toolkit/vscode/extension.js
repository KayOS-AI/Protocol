// The Vessel extension: a basic UI for a KayOS vessel. Plain JavaScript, no dependencies, no build step.
//
// It switches on in any folder with an identity.json at its top (a vessel), and shows:
//   - in the status bar: the vessel's name with a dot that blinks on each heartbeat; STUCK or OFF only when it's
//     not alive. Asked of the vessel's status page every second;
//   - in the Vessel sidebar, two views: Shape, what the vessel is (owners, keys, inputs, loops, outputs,
//     each loop's last run; click to open its file), and Actions, what you can do (the tasks in its .vscode/tasks.json;
//     click one to run it).
// It runs where the vessel's files are (extensionKind "workspace"): on your machine for a local vessel, on the
// server through Remote-SSH. An answer only counts if it names this vessel (see statusPages).
const vscode = require("vscode");
const fs = require("fs");
const os = require("os");
const path = require("path");

const PARTS = ["keys", "inputs", "loops", "outputs"];

function readJSON(file) {
  try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch { return null; }
}

function findVessel() {
  for (const f of vscode.workspace.workspaceFolders || []) {
    const root = f.uri.fsPath;
    if (fs.existsSync(path.join(root, "identity.json"))) return root;
  }
  return null;
}

function loadShape(root) {
  const identity = readJSON(path.join(root, "identity.json")) || {};
  const shape = {};
  for (const part of PARTS) {
    const dir = path.join(root, part);
    shape[part] = {};
    let files = [];
    try { files = fs.readdirSync(dir).filter(f => f.endsWith(".json")).sort(); } catch {}
    for (const f of files) shape[part][f.slice(0, -5)] = readJSON(path.join(dir, f)) || {};
  }
  return { identity, shape, name: identity.name || path.basename(root) };
}

// What the engine last wrote about itself (loops' last runs, problems, drift).
function engineReport(name) {
  return readJSON(path.join(os.homedir(), ".local", "state", "vessel", name, "engine.json"));
}

// Where the status page is served, from the shape's status-page output.
function statusPageAddress(shape) {
  for (const o of Object.values(shape.outputs)) {
    if (o.kind === "status-page") return o.serve || "127.0.0.1:8740";
  }
  return null;
}

// What an output opens when clicked, if it's something to look at: its own `url`; the status page; or, for a
// `page` output, its `file` as the engine serves it beside the status page (/pages/<file name>). Otherwise null,
// and clicking opens the output's JSON.
function outputUrl(shape, o) {
  if (typeof o.url === "string" && /^https?:\/\//.test(o.url)) return o.url;
  if (o.kind === "status-page") return `http://${o.serve || "127.0.0.1:8740"}/`;
  const at = statusPageAddress(shape);
  if (o.kind === "page" && typeof o.file === "string" && at) return `http://${at}/pages/${path.basename(o.file)}`;
  return null;
}

// Where this vessel's status page might be: its address on the machine it runs on (which is this one, for a local
// vessel or through Remote-SSH), then each public https:// address in identity.json.
function statusPages(vessel, at) {
  const pages = [`http://${at}`];
  for (const a of vessel.identity.addresses || []) {
    if (a.startsWith("https://")) pages.push(a.replace(/\/+$/, ""));
  }
  return pages;
}

// ---- the status bar: alive or not ------------------------------------------------------------------------------

class Pulse {
  constructor(context) {
    this.item = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 1000);
    this.item.command = "vessel.openStatusPage";
    this.item.show();
    this.lastBeat = null;
    this.flip = false;
    context.subscriptions.push(this.item);
  }

  async tick(vessel) {
    if (!vessel) { this.item.hide(); return; }
    this.item.show();
    const at = statusPageAddress(vessel.shape);
    let s = null;
    this.page = null;
    // Ask where this vessel might answer: on this machine first, then at its public https:// addresses. Only an
    // answer that names THIS vessel counts: another vessel on the same port (two vessels, one laptop) doesn't.
    for (const base of at ? statusPages(vessel, at) : []) {
      try {
        const r = await fetch(`${base}/status.json`, { signal: AbortSignal.timeout(1500), cache: "no-store" });
        const j = r.ok ? await r.json() : null;
        if (j && j.vessel === vessel.name) { s = j; this.page = base + "/"; break; }
      } catch {}
    }
    let state, tip;
    if (s) {
      const age = s.now - s.beat;
      state = age > 10000 ? "stuck" : "on";
      if (s.beat !== this.lastBeat) { this.lastBeat = s.beat; this.flip = !this.flip; }
      tip = `${vessel.name}: ${state.toUpperCase()}\nrunning since ${new Date(s.since).toLocaleString()}\n` +
            `last beat ${(age / 1000).toFixed(1)}s ago · engine ${s.engine || "unrecorded"}\nfrom ${this.page}`;
    } else {
      state = "off";
      tip = at ? `${vessel.name}: OFF (no answer from it at ${statusPages(vessel, at).join(" or ")})`
               : `${vessel.name}: no status-page output in outputs/, so its state can't be seen`;
    }
    const icon = { on: this.flip ? "$(circle-filled)" : "$(circle-large-filled)", stuck: "$(circle-slash)", off: "$(circle-large-outline)" }[state];
    // Alive is the normal case: just the name and the blinking dot. Only trouble gets a word.
    this.item.text = state === "on" ? `${icon} ${vessel.name}` : `${icon} ${vessel.name} · ${state.toUpperCase()}`;
    // ON wears the vessel's own colours; only trouble stands out, in the theme's warning and error colours.
    const bg = { on: undefined, stuck: "statusBarItem.warningBackground", off: "statusBarItem.errorBackground" }[state];
    this.item.backgroundColor = bg && new vscode.ThemeColor(bg);
    this.item.tooltip = tip + "\n(click: open the status page)";
  }
}

// ---- the sidebar: the shape ------------------------------------------------------------------------------------

class Shape {
  constructor() {
    this.changed = new vscode.EventEmitter();
    this.onDidChangeTreeData = this.changed.event;
    this.vessel = null;
  }

  set(vessel) { this.vessel = vessel; this.changed.fire(); }

  getTreeItem(node) { return node; }

  getChildren(node) {
    const v = this.vessel;
    if (!v) return [];
    if (!node) {
      const owners = v.identity.owners || [];
      const groups = [item(`Owners`, owners.length, "person", "owners")];
      for (const part of PARTS) groups.push(item(cap(part), Object.keys(v.shape[part]).length, ICONS[part], part));
      return groups;
    }
    if (node.part === "owners") {
      return (v.identity.owners || []).map(o => {
        const it = new vscode.TreeItem(o.name || "(unnamed)", vscode.TreeItemCollapsibleState.None);
        it.description = `${o.type || ""} · ${(o.entry || []).length} way(s) in`;
        it.iconPath = new vscode.ThemeIcon(o.type === "company" ? "organization" : "account");
        it.command = open(path.join(v.root, "identity.json"));
        it.tooltip = (o.entry || []).map(e => `${e.kind}${e.note ? ": " + e.note : ""}`).join("\n");
        return it;
      });
    }
    const report = engineReport(v.name);
    return Object.entries(v.shape[node.part]).map(([id, t]) => {
      const it = new vscode.TreeItem(id, vscode.TreeItemCollapsibleState.None);
      it.iconPath = new vscode.ThemeIcon(ICONS[node.part]);
      it.command = open(path.join(v.root, node.part, `${id}.json`));
      let desc = t.kind || "no kind";
      if (node.part === "loops" && report && report.loops && report.loops[id]) {
        const l = report.loops[id];
        desc = l.state + (l["last-start"] ? ` · last ${ago(l["last-start"])}, exit ${l["last-exit"] ?? "…"}` : "");
        if (l.state === "running") it.iconPath = new vscode.ThemeIcon("sync~spin");
        if (l["last-exit"] && l["last-exit"] !== 0) it.iconPath = new vscode.ThemeIcon("error");
      }
      it.description = desc;
      it.tooltip = t.label || t.note || id;
      // An output you can look at opens itself; the row's inline button still opens its JSON.
      const url = node.part === "outputs" && outputUrl(v.shape, t);
      if (url) {
        it.command = { command: "vessel.openUrl", title: "Open", arguments: [url] };
        it.contextValue = "output-link";
        it.file = path.join(v.root, node.part, `${id}.json`);
        it.tooltip += `\n(click: open ${url})`;
      }
      return it;
    });
  }
}

// ---- the sidebar: what you can do (Actions) -------------------------------------------------------------------

class Tasks {
  constructor() {
    this.changed = new vscode.EventEmitter();
    this.onDidChangeTreeData = this.changed.event;
    this.vessel = null;
  }

  set(vessel) { this.vessel = vessel; this.changed.fire(); }

  getTreeItem(node) { return node; }

  async getChildren() {
    if (!this.vessel) return [];
    return (await vesselTasks()).map(task => {
      const it = new vscode.TreeItem(task.name, vscode.TreeItemCollapsibleState.None);
      it.description = task.detail || "";
      it.tooltip = `${task.name}${task.detail ? "\n" + task.detail : ""}\n(click: run it)`;
      it.iconPath = new vscode.ThemeIcon("play");
      it.command = { command: "vessel.runTask", title: "Run", arguments: [task.name] };
      return it;
    });
  }
}

// The vessel's own tasks: the ones in its .vscode/tasks.json, not those other extensions offer (npm scripts etc.).
async function vesselTasks() {
  try {
    return (await vscode.tasks.fetchTasks()).filter(t => t.source === "Workspace").sort((a, b) => a.name.localeCompare(b.name));
  } catch { return []; }
}

const ICONS = { keys: "key", inputs: "arrow-down", loops: "sync", outputs: "arrow-up" };
const cap = s => s[0].toUpperCase() + s.slice(1);
const open = file => ({ command: "vscode.open", title: "Open", arguments: [vscode.Uri.file(file)] });

function item(label, count, icon, part) {
  const it = new vscode.TreeItem(label, count ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.None);
  it.description = String(count);
  it.iconPath = new vscode.ThemeIcon(icon);
  it.part = part;
  return it;
}

function ago(iso) {
  const s = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
  return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.round(s / 60)}m ago` : `${Math.round(s / 3600)}h ago`;
}

// ---- wiring ----------------------------------------------------------------------------------------------------

function activate(context) {
  const shape = new Shape();
  const tasks = new Tasks();
  const pulse = new Pulse(context);
  let vessel = null;

  const load = () => {
    const root = findVessel();
    vessel = root ? { root, ...loadShape(root) } : null;
    shape.set(vessel);
    tasks.set(vessel);
  };
  load();

  context.subscriptions.push(
    vscode.window.registerTreeDataProvider("vessel.actions", tasks),
    vscode.window.registerTreeDataProvider("vessel.shape", shape),
    vscode.commands.registerCommand("vessel.refresh", load),
    // Outputs open in a VS Code tab (the built-in Simple Browser), or in the browser if that isn't available.
    vscode.commands.registerCommand("vessel.openUrl", async url => {
      try {
        await vscode.commands.executeCommand("simpleBrowser.show", url, { viewColumn: vscode.ViewColumn.Active });
      } catch {
        vscode.env.openExternal(vscode.Uri.parse(url));
      }
    }),
    vscode.commands.registerCommand("vessel.openFile", node => node && node.file &&
      vscode.commands.executeCommand("vscode.open", vscode.Uri.file(node.file))),
    vscode.commands.registerCommand("vessel.check", () => {
      if (!vessel) return;
      const t = vscode.window.createTerminal({ name: `${vessel.name}: check`, cwd: vessel.root });
      t.show();
      t.sendText("python3 engine/vessel check");
    }),
    vscode.commands.registerCommand("vessel.runTask", async name => {
      const task = (await vesselTasks()).find(t => t.name === name);
      if (task) vscode.tasks.executeTask(task);
    }),
    vscode.commands.registerCommand("vessel.openStatusPage", () => {
      const at = vessel && statusPageAddress(vessel.shape);
      if (!at) return vscode.window.showInformationMessage("This vessel has no status-page output.");
      // Its public address if it has one (the same page anyone sees; it says OFF if the engine doesn't answer).
      // Only a vessel without one opens its local page. A local page opened through Remote-SSH would be tunnelled to
      // some port on your machine, which looks like a different vessel.
      const pages = statusPages(vessel, at);
      const page = (pages.length > 1 ? pages[1] : pages[0]) + "/";
      vscode.env.openExternal(vscode.Uri.parse(page));
    }),
  );

  // The shape changed on disk (an edit, a pull, a push to the server): read it again.
  const watcher = vscode.workspace.createFileSystemWatcher("**/*.json");
  watcher.onDidChange(load); watcher.onDidCreate(load); watcher.onDidDelete(load);
  context.subscriptions.push(watcher);

  // This extension's own files changed (it's linked from the toolkit): offer a reload to run the new version.
  let offered = null;
  try {
    const own = fs.watch(context.extensionPath, (_, file) => {
      if (!/\.(js|json)$/.test(file || "")) return;
      clearTimeout(offered);
      offered = setTimeout(async () => {
        const pick = await vscode.window.showInformationMessage("Vessel extension updated.", "Reload");
        if (pick === "Reload") vscode.commands.executeCommand("workbench.action.reloadWindow");
      }, 500);
    });
    context.subscriptions.push({ dispose: () => own.close() });
  } catch {}

  // Alive? every second. Loops' last runs: every 5 seconds.
  const beat = setInterval(() => pulse.tick(vessel), 1000);
  const runs = setInterval(() => shape.changed.fire(), 5000);
  context.subscriptions.push({ dispose: () => { clearInterval(beat); clearInterval(runs); } });
  pulse.tick(vessel);
}

function deactivate() {}

module.exports = { activate, deactivate };
