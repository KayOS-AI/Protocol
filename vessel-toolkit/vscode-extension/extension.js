// The Vessel extension: a basic UI for a KayOS vessel. Plain JavaScript, no dependencies, no build step.
//
// It finds the vessel (a folder with a vessel.json at its top) at the `vessel.path` setting, else at the top of
// an open folder, else one level down (so with your home folder open, ~/vessel is found). It shows:
//   - in the status bar: the vessel's name with a pink heart that beats while it's alive; OFF when it's not. Read
//     every second from the vessel's `heartbeat` (vessel.json), whose site a click on the name opens (the heart: the heartbeat itself);
//   - in the Vessel sidebar, two views: Shape, what the vessel is (owners, keys, inputs, loops, outputs,
//     each loop's last run and what it stores; click to open it in vessel.json; right-click a loop, or its ▶,
//     to run it now), and Actions, what you can do (the tasks in its .vscode/tasks.json;
//     click one to run it).
// It runs where the vessel's files are (extensionKind "workspace"): on your machine for a local vessel, on the
// server through Remote-SSH. A heartbeat only counts if it names this vessel.
const vscode = require("vscode");
const fs = require("fs");
const os = require("os");
const path = require("path");

const PARTS = ["keys", "inputs", "loops", "outputs"];

function readJSON(file) {
  try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch { return null; }
}

const isVessel = dir => fs.existsSync(path.join(dir, "vessel.json"));

// Where the vessel is: the `vessel.path` setting if set (~ means the home folder of the machine the files are on),
// else an open folder that is one, else the first folder one level down that is one.
function findVessel() {
  const set = vscode.workspace.getConfiguration("vessel").get("path");
  if (set) {
    const dir = path.resolve(set.replace(/^~(?=$|\/)/, os.homedir()));
    return isVessel(dir) ? dir : null;
  }
  const tops = (vscode.workspace.workspaceFolders || []).map(f => f.uri.fsPath);
  for (const top of tops) if (isVessel(top)) return top;
  for (const top of tops) {
    let names = [];
    try { names = fs.readdirSync(top).filter(n => !n.startsWith(".")).sort(); } catch {}
    for (const n of names) if (isVessel(path.join(top, n))) return path.join(top, n);
  }
  return null;
}

// Is the vessel itself an open folder? Then VS Code reads its .vscode/ on its own; otherwise the extension does.
const isOpenFolder = root => (vscode.workspace.workspaceFolders || []).some(f => f.uri.fsPath === root);

// .vscode/*.json files allow comments and trailing commas: drop them (outside strings) before parsing.
function readJSONC(file) {
  let text;
  try { text = fs.readFileSync(file, "utf8"); } catch { return null; }
  let out = "", inString = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inString) {
      out += c;
      if (c === "\\") out += text[++i] || "";
      else if (c === '"') inString = false;
    } else if (c === '"') { inString = true; out += c; }
    else if (c === "/" && text[i + 1] === "/") { while (i < text.length && text[i] !== "\n") i++; out += "\n"; }
    else if (c === "/" && text[i + 1] === "*") { i = text.indexOf("*/", i + 2); if (i < 0) break; i++; }
    else out += c;
  }
  try { return JSON.parse(out.replace(/,(\s*[}\]])/g, "$1")); } catch { return null; }
}

// The whole shape is one file, vessel.json: `owners` is a list, and the other sections (keys, inputs, loops,
// outputs) are objects of items by id. A section that isn't shows as empty here; `check` says what's wrong with it.
function loadShape(root) {
  const doc = readJSON(path.join(root, "vessel.json")) || {};
  const shape = {};
  shape.owners = Array.isArray(doc.owners) ? doc.owners.filter(o => o && typeof o === "object") : [];
  for (const part of PARTS) {
    const items = doc[part];
    shape[part] = items && typeof items === "object" && !Array.isArray(items) ? items : {};
  }
  // `name` is what people see; `did` is who it is: the engine keeps its state here under the DID, percent-encoded
  // (`local`), and its status page is told apart from another vessel's by it.
  const did = typeof doc.did === "string" ? doc.did : null;
  return { doc, shape, name: doc.name || path.basename(root), did, local: did && encodeURIComponent(did) };
}

// Open vessel.json at an item: inside its section (as `vessel` writes the file: two spaces for a section, four for an
// item), the line of `"<id>":`, or for an owner (a list, so no ids) the line of its `"name"`; else the section,
// else the top.
function openAt(root, section, id, owner) {
  const file = path.join(root, "vessel.json");
  let line = 0;
  try {
    const lines = fs.readFileSync(file, "utf8").split("\n");
    const start = lines.findIndex(l => l.startsWith(`  "${section}"`));
    if (start >= 0) {
      line = start;
      const end = lines.findIndex((l, i) => i > start && /^  "/.test(l));
      const mark = owner ? `"name": ${JSON.stringify(owner)}` : null;
      const at = lines.findIndex((l, i) => i > start && (end < 0 || i < end) &&
        (mark ? l.trim().startsWith(mark) : l.startsWith(`    ${JSON.stringify(id)}`)));
      if (at >= 0) line = at;
    }
  } catch {}
  const pos = new vscode.Position(line, 0);
  return { command: "vscode.open", title: "Open",
           arguments: [vscode.Uri.file(file), { selection: new vscode.Range(pos, pos) }] };
}

// What the engine last wrote about itself (loops' last runs, problems, drift).
function engineReport(name) {
  if (!name) return null;
  return readJSON(path.join(os.homedir(), ".local", "state", "vessel", name, "engine.json"));
}

// Where the status page is served: the `serve` of the output that has one.
function statusPageAddress(shape) {
  for (const o of Object.values(shape.outputs)) {
    if (typeof o.serve === "string") return o.serve;
  }
  return null;
}

// What an output opens when clicked, if it's something to look at: its own `url`, or the status page. Otherwise
// null, and clicking opens it in vessel.json.
function outputUrl(shape, o) {
  if (typeof o.url === "string" && /^https?:\/\//.test(o.url)) return o.url;
  if (typeof o.serve === "string") return `http://${o.serve}/`;
  return null;
}

// Where this vessel's status page might be: its address on the machine it runs on (which is this one, for a local
// vessel or through Remote-SSH), then its public https:// `url`.
function statusPages(vessel, at) {
  const pages = [`http://${at}`];
  for (const o of Object.values(vessel.shape.outputs)) {
    if (typeof o.serve === "string" && typeof o.url === "string" && o.url.startsWith("https://")) {
      pages.push(o.url.replace(/\/+$/, ""));
    }
  }
  return pages;
}

// ---- the status bar: alive or not ------------------------------------------------------------------------------

// A heartbeat older than this means the vessel isn't running (the engine rewrites it every 5 seconds).
const HEARTBEAT_FRESH = 15;

class Pulse {
  constructor(context) {
    this.item = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 1000);
    this.item.command = "vessel.openSite";
    this.item.show();
    // The heart that beats while it's alive: its own item, just left of the name, so only the heart is pink.
    this.heart = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 1000.001);
    this.heart.command = "vessel.openHeartbeat";
    this.heart.color = "#ff4f8b";
    this.beating = null;
    context.subscriptions.push(this.item, this.heart, { dispose: () => this.beat(false) });
  }

  // The heart grows and shrinks, between two of the sizes in media/heart.woff, while the vessel is alive. Only an
  // animation: it isn't timed by the heartbeats.
  beat(on) {
    if (on && !this.beating) {
      const frames = [4, 1];
      let i = 0;
      const next = () => { this.heart.text = `$(vessel-heart-${frames[i++ % frames.length]})`; };
      next();
      this.beating = setInterval(next, 2000);
    } else if (!on && this.beating) {
      clearInterval(this.beating);
      this.beating = null;
    }
  }

  async tick(vessel) {
    if (!vessel) { this.item.hide(); this.beat(false); this.heart.hide(); return; }
    this.item.show();
    // Its heartbeat, where vessel.json says it is: ON while it's fresh. Only one that names THIS vessel's DID counts
    // (another vessel answering on the same port, two vessels on one laptop, doesn't).
    const url = typeof vessel.doc.heartbeat === "string" ? vessel.doc.heartbeat : null;
    let beat = null, why = null, answers = false;
    if (!url) why = "vessel.json has no `heartbeat`, so its state can't be seen";
    else if (!/^https?:\/\//.test(url)) why = `its heartbeat (${url}) isn't on the web, so its state can't be seen from here`;
    else {
      try {
        const r = await fetch(url, { signal: AbortSignal.timeout(1500), cache: "no-store" });
        const j = r.ok ? await r.json() : null;
        if (j && vessel.did && j.did === vessel.did && Number.isInteger(j.now)) beat = j;
        else if (j && typeof j === "object" && !("did" in j && "now" in j)) {
          // It answers, but not as a heartbeat (e.g. a health check): alive, as far as it goes, but unproven.
          answers = true;
          const lacks = ["did", "now"].filter(k => !(k in j));
          why = `${url} answers, but it isn't a heartbeat yet: no ${lacks.map(k => "`" + k + "`").join(" or ")}`;
        }
        else why = r.ok ? `the heartbeat at ${url} isn't this vessel's` : `no heartbeat at ${url} (${r.status})`;
      } catch { why = `no answer from ${url}`; }
    }
    const age = beat ? Date.now() / 1000 - beat.now : null;
    const state = beat && age <= HEARTBEAT_FRESH ? "on" : answers ? "unproven" : "off";
    let tip;
    if (beat) {
      const engine = beat.engine ? [beat.engine.name, beat.engine.version].filter(Boolean).join(" ") : "unrecorded";
      tip = `${vessel.name}: ${state.toUpperCase()}\n${vessel.did}\nlast heartbeat ${Math.max(0, age).toFixed(0)}s ago` +
            (state === "off" ? " (the engine isn't running)" : "") + ` · engine ${engine}\nfrom ${url}`;
    } else {
      tip = `${vessel.name}: ${answers ? "NO HEARTBEAT" : "OFF"} (${why})`;
    }
    // Alive is the normal case: a heart that beats and the name.
    // Only trouble gets a word.
    if (state === "on") {
      this.beat(true);
      this.heart.tooltip = tip + "\n(click: open the heartbeat)";
      this.heart.show();
      this.item.text = vessel.name;
    } else {
      this.beat(false);
      this.heart.hide();
      const icon = state === "unproven" ? "$(circle-slash)" : "$(circle-large-outline)";
      this.item.text = `${icon} ${vessel.name} · ${state === "unproven" ? "NO HEARTBEAT" : "OFF"}`;
    }
    // ON wears the vessel's own colours; only trouble stands out: OFF in the theme's error colour, an answer that
    // isn't a heartbeat in its warning colour.
    this.item.backgroundColor = state === "off" ? new vscode.ThemeColor("statusBarItem.errorBackground") :
                                state === "unproven" ? new vscode.ThemeColor("statusBarItem.warningBackground") : undefined;
    this.item.tooltip = tip + "\n(click: open its site)";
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
      const groups = [item(`Owners`, v.shape.owners.length, "person", "owners")];
      for (const part of PARTS) groups.push(item(cap(part), Object.keys(v.shape[part]).length, ICONS[part], part));
      return groups;
    }
    if (node.part === "owners") {
      return v.shape.owners.map((o, i) => {
        const it = new vscode.TreeItem(o.name || `owner ${i + 1}`, vscode.TreeItemCollapsibleState.None);
        it.description = `${o.type || ""} · ${(o.entry || []).length} way(s) in`;
        it.iconPath = new vscode.ThemeIcon(o.type === "company" ? "organization" : "account");
        it.command = openAt(v.root, "owners", i, o.name);
        it.tooltip = (o.entry || []).map(e => e.note || (e["public-key"] ? "SSH key " + e["public-key"].slice(0, 30) + "…" :
          Object.entries(e).map(([k, x]) => `${k}: ${x}`).join(", "))).join("\n");
        return it;
      });
    }
    const report = engineReport(v.local);
    return Object.entries(v.shape[node.part]).map(([id, t]) => {
      const it = new vscode.TreeItem(id, vscode.TreeItemCollapsibleState.None);
      it.iconPath = new vscode.ThemeIcon(ICONS[node.part]);
      it.command = openAt(v.root, node.part, id);
      let desc = t.service || (typeof t.serve === "string" ? `status page · ${t.serve}` : "");
      if (node.part === "loops" && report && report.loops && report.loops[id]) {
        const l = report.loops[id];
        desc = l.state + (l["last-start"] ? ` · last ${ago(l["last-start"])}, exit ${l["last-exit"] ?? "…"}` : "");
        if (l.state === "running") it.iconPath = new vscode.ThemeIcon("sync~spin");
        if (l["last-exit"] && l["last-exit"] !== 0) it.iconPath = new vscode.ThemeIcon("error");
      }
      it.tooltip = t.note || id;
      if (node.part === "loops") { it.contextValue = "loop"; it.loop = id; }
      // What it keeps in the vessel's data folder (its `stores`), as the engine last measured it.
      const stored = Object.entries((report && report.data) || {}).filter(([, d]) => d.by === `${node.part}.${id}`);
      if (stored.length && node.part !== "keys") {
        const files = stored.reduce((n, [, d]) => n + d.files, 0), bytes = stored.reduce((n, [, d]) => n + d.bytes, 0);
        desc += ` · ${files} file${files === 1 ? "" : "s"}, ${size(bytes)}`;
        it.tooltip += "\n" + stored.map(([p, d]) => `${p}: ${d.files} file(s), ${size(d.bytes)}` +
          (d.changed ? `, last changed ${ago(d.changed)}` : "")).join("\n");
      }
      it.description = desc;
      // An output you can look at opens itself; the row's inline button still opens its JSON.
      const url = node.part === "outputs" && outputUrl(v.shape, t);
      if (url) {
        it.command = { command: "vessel.openUrl", title: "Open", arguments: [url] };
        it.contextValue = "output-link";
        it.json = openAt(v.root, node.part, id);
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
    const add = new vscode.TreeItem("Add a key", vscode.TreeItemCollapsibleState.None);
    add.description = "a token or password the vessel can use";
    add.tooltip = "Describe it in vessel.json, and keep its secret on this machine only, never in git\n(click: add one)";
    add.iconPath = new vscode.ThemeIcon("key");
    add.command = { command: "vessel.addKey", title: "Add a key" };
    const seed = new vscode.TreeItem("Generate a seed", vscode.TreeItemCollapsibleState.None);
    seed.description = "what a new vessel starts from";
    seed.tooltip = "A small vessel.json a new vessel starts from: just a name, where you say\n(click: write one)";
    seed.iconPath = new vscode.ThemeIcon("new-file");
    seed.command = { command: "vessel.generateSeed", title: "Generate a seed" };
    const spawn = new vscode.TreeItem("Spawn a vessel", vscode.TreeItemCollapsibleState.None);
    spawn.description = "from a seed, made from this one";
    spawn.tooltip = "Its engine and the rest of its shape, as last committed; never its data or secrets\n(click: pick a seed)";
    spawn.iconPath = new vscode.ThemeIcon("repo-forked");
    spawn.command = { command: "vessel.spawn", title: "Spawn a vessel" };
    return [add, seed, spawn, ...(await vesselTasks(this.vessel)).map(task => {
      const it = new vscode.TreeItem(task.name, vscode.TreeItemCollapsibleState.None);
      it.description = task.detail || "";
      it.tooltip = `${task.name}${task.detail ? "\n" + task.detail : ""}\n(click: run it)`;
      it.iconPath = new vscode.ThemeIcon("play");
      it.command = { command: "vessel.runTask", title: "Run", arguments: [task.name] };
      return it;
    })];
  }
}

// The vessel's own tasks: the ones in its .vscode/tasks.json, not those other extensions offer (npm scripts etc.).
// When the vessel isn't an open folder, VS Code doesn't load that file, so they're made from it here: shell tasks
// run in the vessel's folder (without their problem matchers, which only VS Code's own loading understands).
async function vesselTasks(vessel) {
  if (vessel && !isOpenFolder(vessel.root)) return ownTasks(vessel.root);
  try {
    return (await vscode.tasks.fetchTasks()).filter(t => t.source === "Workspace").sort((a, b) => a.name.localeCompare(b.name));
  } catch { return []; }
}

function ownTasks(root) {
  const file = readJSONC(path.join(root, ".vscode", "tasks.json"));
  const fill = s => typeof s === "string" ? s.replace(/\$\{workspaceFolder\}/g, root) : s;
  return ((file && file.tasks) || []).filter(d => d.label && d.command).map(d => {
    const args = (d.args || []).map(fill);
    const command = [fill(d.command), ...args.map(a => JSON.stringify(a))].join(" ");
    const task = new vscode.Task({ type: "vessel", label: d.label }, vscode.TaskScope.Workspace, d.label, "Vessel",
      new vscode.ShellExecution(command, { cwd: root }), []);
    task.detail = d.detail;
    if (d.presentation) task.presentationOptions = { ...d.presentation, reveal: { always: 1, silent: 2, never: 3 }[d.presentation.reveal] };
    return task;
  }).sort((a, b) => a.name.localeCompare(b.name));
}

// The vessel's look (the colours in its .vscode/settings.json). When the vessel isn't an open folder, VS Code
// doesn't read that file, so the extension copies the colours into this window's own settings (the open folder's
// .vscode/settings.json): only when they differ, so nothing is written on an ordinary start.
async function wearLook(vessel) {
  if (!vessel || isOpenFolder(vessel.root) || !vscode.workspace.workspaceFolders) return;
  const own = readJSONC(path.join(vessel.root, ".vscode", "settings.json"));
  const colours = own && own["workbench.colorCustomizations"];
  if (!colours) return;
  const config = vscode.workspace.getConfiguration("workbench");
  const now = config.inspect("colorCustomizations").workspaceValue;
  if (JSON.stringify(now) === JSON.stringify(colours)) return;
  try { await config.update("colorCustomizations", colours, vscode.ConfigurationTarget.Workspace); } catch {}
}

const ICONS = { keys: "key", inputs: "arrow-down", loops: "sync", outputs: "arrow-up" };
const cap = s => s[0].toUpperCase() + s.slice(1);
const size = n => n < 1000 ? `${n} B` : n < 1e6 ? `${(n / 1e3).toFixed(1)} KB` : n < 1e9 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e9).toFixed(1)} GB`;

function item(label, count, icon, part) {
  const it = new vscode.TreeItem(label, count ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.None);
  it.description = String(count);
  it.iconPath = new vscode.ThemeIcon(icon);
  it.part = part;
  it.contextValue = `group-${part}`;
  return it;
}

function ago(iso) {
  const s = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
  return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.round(s / 60)}m ago` : `${Math.round(s / 3600)}h ago`;
}

// ---- forms ----------------------------------------------------------------------------------------------------

// A server, as vessel.json's `home` gives one.
const SSH_HOME = /^ssh:\/\/[A-Za-z0-9._-]+@[A-Za-z0-9.:_-]+(\/[A-Za-z0-9._\/~-]*)?$/;

// What the forms (a key, a spawn) look like: the editor's own colours and controls.
const FORM_CSS = `
  body { font-family: var(--vscode-font-family); font-size: var(--vscode-font-size); color: var(--vscode-foreground);
         max-width: 34rem; margin: 2rem auto; padding: 0 1.5rem; }
  h1 { font-size: 1.3em; font-weight: 600; margin: 0 0 .25rem; }
  .lead { color: var(--vscode-descriptionForeground); margin: 0 0 1.5rem; }
  label { display: block; margin: 0 0 1rem; }
  .name { display: block; font-weight: 600; margin-bottom: .3rem; }
  .optional { font-weight: normal; color: var(--vscode-descriptionForeground); }
  .hint { display: block; color: var(--vscode-descriptionForeground); font-size: .92em; margin-top: .3rem; }
  input, select, textarea { box-sizing: border-box; width: 100%; padding: .4rem .5rem; font: inherit; color: var(--vscode-input-foreground);
          background: var(--vscode-input-background); border: 1px solid var(--vscode-input-border, transparent); border-radius: 2px; }
  textarea { resize: vertical; }
  input:focus, select:focus, textarea:focus { outline: 1px solid var(--vscode-focusBorder); outline-offset: -1px; }
  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
  .note { padding: .5rem .7rem; margin: 0 0 1rem; border-left: 3px solid var(--vscode-textLink-foreground);
          background: var(--vscode-textBlockQuote-background); }
  .error { padding: .5rem .7rem; margin: 0 0 1rem; border-left: 3px solid var(--vscode-errorForeground);
           color: var(--vscode-errorForeground); background: var(--vscode-inputValidation-errorBackground); white-space: pre-wrap; }
  .buttons { display: flex; gap: .5rem; margin-top: 1.5rem; }
  button { font: inherit; padding: .4rem 1rem; border: none; border-radius: 2px; cursor: pointer;
           color: var(--vscode-button-foreground); background: var(--vscode-button-background); }
  button:hover { background: var(--vscode-button-hoverBackground); }
  button.secondary { color: var(--vscode-button-secondaryForeground); background: var(--vscode-button-secondaryBackground); }
  button:disabled { opacity: .6; cursor: default; }
  [hidden] { display: none; }
  pre { white-space: pre-wrap; font-family: var(--vscode-editor-font-family); font-size: .92em; padding: .6rem .8rem;
        background: var(--vscode-textBlockQuote-background); }
`;

// ---- adding a key ----------------------------------------------------------------------------------------------

// A form, on one screen, for a key: its name, when it expires, its secret and, optionally, its account and a note. It's handed to the vessel's engine, `vessel key`, which writes it into vessel.json's keys and keeps the
// secret in $VESSEL_DATA/keys/<id>. The secret goes on the engine's stdin, never on its command line, and isn't kept here.
let keyForm = null;
// The fields of a key the form fills in, besides its name and secret; `vessel key` takes each as a flag. The name says
// what the key is for (`service` defaults to it) and the note what it can do, so the form leaves `service` and `grants`
// out; an existing key keeps the ones it has.
const KEY_FIELDS = ["expires", "account", "note"];

function addKey(vessel, done) {
  if (keyForm) return keyForm.reveal();
  const panel = vscode.window.createWebviewPanel("vessel.addKey", `Add a key · ${vessel.name}`, vscode.ViewColumn.Active,
    { enableScripts: true, retainContextWhenHidden: true });
  keyForm = panel;
  panel.onDidDispose(() => { keyForm = null; });
  // What's there already, so typing an existing key's name fills in its fields (and says its secret is replaced).
  const existing = {};
  for (const [id, k] of Object.entries(vessel.shape.keys)) {
    existing[id] = Object.fromEntries(KEY_FIELDS.map(f => [f, k[f] || ""]));
  }
  panel.webview.html = keyFormHtml(panel.webview, vessel.name, existing);
  panel.webview.onDidReceiveMessage(m => {
    if (m.type === "cancel") return panel.dispose();
    if (m.type !== "save") return;
    const args = [path.join(vessel.root, "engine", "vessel"), "key", m.id, vessel.root];
    for (const flag of KEY_FIELDS) if (m[flag]) args.push(`--${flag}`, m[flag]);
    const { spawn } = require("child_process");
    const run = spawn("python3", args, { cwd: vessel.root });
    let out = "";
    run.stdout.on("data", d => out += d); run.stderr.on("data", d => out += d);
    run.stdin.end(m.secret + "\n");
    const fail = text => panel.webview.postMessage({ type: "error", text });
    run.on("error", e => fail(e.message));
    run.on("close", code => {
      const said = out.trim().replace(/^vessel: /, "");
      if (code && /invalid choice: 'key'/.test(said)) {
        return fail(`${vessel.name}'s engine is older than adding keys. Bring in a newer one: copy engine/ ` +
          "from a fresh vessel (vessel new), and commit it.");
      }
      if (code) return fail(said);
      done();
      panel.dispose();
      vscode.window.showInformationMessage(said.split("\n")[0], "Show in vessel.json").then(pick => {
        if (pick) { const o = openAt(vessel.root, "keys", m.id); vscode.commands.executeCommand(o.command, ...o.arguments); }
      });
    });
  });
}

function keyFormHtml(webview, name, existing) {
  const nonce = require("crypto").randomBytes(16).toString("base64");
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  return `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}';">
<style nonce="${nonce}">${FORM_CSS}</style></head><body>
<h1>Add a key to ${esc(name)}</h1>
<p class="lead">A token or password the vessel can use. Its description goes in <code>vessel.json</code> (in git); the secret
stays on this machine only.</p>
<form id="f" autocomplete="off">
  <label><span class="name">Name</span>
    <input id="id" required pattern="[a-z0-9][a-z0-9_\\-]*" placeholder="cloudflare" autofocus>
    <span class="hint">Lowercase letters, digits, - or _. It's the key's id in <code>vessel.json</code>.</span></label>
  <p class="note" id="replacing" hidden>There's already a key with this name: saving replaces its secret, and updates
  the fields below.</p>
  <div class="row">
    <label><span class="name">Expires</span><input id="expires" placeholder="YYYY-MM-DD, or never"></label>
    <span></span>
  </div>
  <label><span class="name">Secret</span><input id="secret" type="password" required placeholder="Paste the token">
    <span class="hint">Kept in ${esc(name)}'s data folder on this machine, readable only by its user. Never in git.</span></label>
  <label><span class="name">Account <span class="optional">(optional)</span></span>
    <input id="account" placeholder="Which account it's for: a name, an id, or both">
    <span class="hint">What a loop needs besides the secret to use it, such as an account id.</span></label>
  <label><span class="name">Note <span class="optional">(optional)</span></span><textarea id="note" rows="3"
    placeholder="What it can do, how it was made, how to roll it"></textarea></label>
  <div class="error" id="error" hidden></div>
  <div class="buttons"><button id="save" type="submit">Add key</button>
    <button class="secondary" type="button" id="cancel">Cancel</button></div>
</form>
<script nonce="${nonce}">
  const vscode = acquireVsCodeApi();
  const existing = ${JSON.stringify(existing).replace(/</g, "\\u003c")};
  const FIELDS = ${JSON.stringify(KEY_FIELDS)};
  const $ = id => document.getElementById(id);
  let shown = null;
  $("id").addEventListener("input", () => {
    const k = existing[$("id").value.trim()];
    $("replacing").hidden = !k;
    $("save").textContent = k ? "Replace secret" : "Add key";
    if (k && shown !== $("id").value) { for (const f of FIELDS) $(f).value = k[f]; }
    shown = k ? $("id").value : null;
  });
  $("cancel").addEventListener("click", () => vscode.postMessage({ type: "cancel" }));
  $("f").addEventListener("submit", e => {
    e.preventDefault();
    $("error").hidden = true;
    $("save").disabled = true;
    const m = { type: "save", id: $("id").value.trim(), secret: $("secret").value.trim() };
    for (const f of FIELDS) m[f] = $(f).value.trim();
    vscode.postMessage(m);
  });
  window.addEventListener("message", e => {
    if (e.data.type !== "error") return;
    $("error").textContent = e.data.text; $("error").hidden = false; $("save").disabled = false;
  });
</script></body></html>`;
}

// ---- seeds and spawning ----------------------------------------------------------------------------------------

// A seed's vessel name: its file's name less .json, or its folder's less .seed.
const seedName = p => path.basename(p).replace(/\.(json|seed)$/, "");
const SEED_NAME = /^[a-z0-9][a-z0-9._-]*$/;

// The files the loops an engine runs (`runs-on` server or cron) name in their `run`, as the engine reads them.
// ---- run a loop now ---------------------------------------------------------------------------------------------

// The engine runs it, not the extension: `vessel run-now <loop>` asks the running engine to start it as if it were
// due (its log, its last run, its schedule), and says whether it did. A loop from the Shape view (right-click, or
// its ▶), or, from the command palette, one picked from the list.
async function runLoopNow(vessel, node, refresh) {
  const ids = Object.keys(vessel.shape.loops || {});
  const id = node && node.loop ? node.loop :
    ids.length ? await vscode.window.showQuickPick(ids, { placeHolder: "Which loop to run now?" }) : null;
  if (!ids.length) return vscode.window.showInformationMessage(`${vessel.name} has no loops.`);
  if (!id) return;
  const { execFile } = require("child_process");
  execFile("python3", ["engine/vessel", "run-now", id], { cwd: vessel.root, timeout: 30000 }, (err, stdout, stderr) => {
    const said = (stdout + "\n" + stderr).trim().split("\n").filter(Boolean).pop() || "";
    if (/invalid choice: 'run-now'/.test(stderr)) {
      vscode.window.showErrorMessage(`${vessel.name}'s engine can't run a loop on request: it has no \`vessel run-now\` (its engine is older than this extension).`);
    } else if (err) {
      vscode.window.showErrorMessage(said.replace(/^vessel: /, "") || `${id}: ${err.message}`);
    } else {
      vscode.window.showInformationMessage(`${id}: running now`, "Open Log").then(pick => {
        const m = said.match(/its log: (.*)\)$/);
        if (pick && m) vscode.window.showTextDocument(vscode.Uri.file(m[1]), { preview: true });
      });
    }
    refresh();
  });
}

function loopFiles(loops) {
  const out = [];
  for (const [id, l] of Object.entries(loops || {})) {
    if (!l || typeof l !== "object" || !["server", "cron"].includes(l["runs-on"] || "server")) continue;
    const run = String(l.run || "").trim();
    for (const w of run.split(/\s+/)) {
      if ((w.includes("/") || w === run) && !w.includes("://") && !/^[\/\-$~]/.test(w)) out.push({ id, file: w });
    }
  }
  return out;
}

// Generate a seed: a copy of this vessel's structure, for someone else to plant and take care of. The form asks where
// it goes and whether it carries the engine, and says what's in it and what isn't; this vessel's engine writes it
// (`vessel seed`), from what the vessel last committed.
let seedForm = null;

function generateSeed(vessel) {
  if (seedForm) return seedForm.reveal();
  const panel = vscode.window.createWebviewPanel("vessel.generateSeed", `Generate a seed · ${vessel.name}`, vscode.ViewColumn.Active,
    { enableScripts: true, retainContextWhenHidden: true });
  seedForm = panel;
  panel.onDidDispose(() => { seedForm = null; });
  const home = os.homedir();
  const show = f => f.startsWith(home + path.sep) ? "~" + f.slice(home.length) : f;
  const out = (f, engine) => {
    const p = path.resolve(String(f || "").trim().replace(/^~(?=\/|$)/, home));
    return path.join(path.dirname(p), seedName(p) + (engine ? ".seed" : ".json"));
  };
  const doc = vessel.doc || {}, s = vessel.shape;
  const count = part => Object.keys(s[part] || {}).length;
  const left = ["did", "home", "heartbeat", "owners"].filter(k => k in doc)
    .concat(Object.entries(s.outputs || {}).filter(([, o]) => o && o.url).map(([id]) => `outputs.${id}.url`))
    .concat(Object.entries(s.inputs || {}).filter(([, i]) => i && /^mailto:/i.test(String(i.url || ""))).map(([id]) => `inputs.${id}.url`));
  const describe = (saveTo, engine) => {
    if (!String(saveTo || "").trim()) return { type: "described" };
    const file = out(saveTo, engine), name = seedName(file);
    const code = loopFiles(s.loops).filter(f => !(engine && f.file.startsWith("engine/") && fs.existsSync(path.join(vessel.root, f.file))));
    return { type: "described", file: show(file), name, bad: !SEED_NAME.test(name), exists: fs.existsSync(file), engine,
      parts: { keys: count("keys"), inputs: count("inputs"), loops: count("loops"), outputs: count("outputs") }, left, code };
  };
  const start = path.join(path.dirname(vessel.root), "my-new-vessel.json");
  panel.webview.html = seedFormHtml(panel.webview, vessel.name, show(start));
  panel.webview.onDidReceiveMessage(async m => {
    if (m.type === "cancel") return panel.dispose();
    if (m.type === "describe") return panel.webview.postMessage(describe(m.saveTo, m.engine));
    if (m.type === "browse") {
      const picked = await vscode.window.showSaveDialog({ title: "Where should the seed go?", saveLabel: "Use this place",
        defaultUri: vscode.Uri.file(out(m.saveTo, false)) });
      if (picked) panel.webview.postMessage({ type: "saveTo", path: show(picked.fsPath) });
      return;
    }
    if (m.type !== "save") return;
    const d = describe(m.saveTo, m.engine);
    const fail = text => panel.webview.postMessage({ type: "error", text });
    if (!d.file) return fail("Say where the seed goes.");
    if (d.bad) return fail(`${d.name}: a seed's name is the new vessel's folder name: lowercase letters, digits, '.', '_' or '-'.`);
    if (d.exists) return fail(`${d.file} already exists: pick another place.`);
    const file = out(m.saveTo, m.engine);
    const args = [path.join(vessel.root, "engine", "vessel"), "seed", file, ...(m.engine ? ["--with-engine"] : [])];
    const { execFile } = require("child_process");
    execFile("python3", args, { cwd: vessel.root }, async (err, stdout, stderr) => {
      const said = (stdout + stderr).trim().replace(/^vessel: /, "");
      if (err && /invalid choice: 'seed'/.test(said)) {
        return fail(`${vessel.name}'s engine is older than seeds. Bring in a newer one: copy engine/ from a fresh vessel ` +
          "(vessel new), and commit it.");
      }
      if (err) return fail(said || err.message);
      panel.dispose();
      const shape = m.engine ? path.join(file, "vessel.json") : file;
      await vscode.window.showTextDocument(vscode.Uri.file(shape));
      const pick = await vscode.window.showInformationMessage(`Seed written: ${d.file}. Read it before you hand it over.`,
        "Spawn a vessel from it");
      if (pick) spawnFrom(vessel, file);
    });
  });
  panel.webview.postMessage(describe(start, false));
}

function seedFormHtml(webview, name, saveTo) {
  const nonce = require("crypto").randomBytes(16).toString("base64");
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  return `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}';">
<style nonce="${nonce}">${FORM_CSS}
  .pick { display: flex; gap: .5rem; } .pick input { flex: 1; }
  .check { display: flex; gap: .5rem; align-items: baseline; } .check input { width: auto; }
  ul { margin: .3rem 0 0; padding-left: 1.2rem; } li { margin: .15rem 0; }
</style></head><body>
<h1>Generate a seed of ${esc(name)}</h1>
<p class="lead">A copy of ${esc(name)}'s structure, for a new vessel to grow from. Hand it to whoever will plant it and take
care of it: it's plain files, so they can read all of it first.</p>
<form id="f" autocomplete="off">
  <label><span class="name">Save to</span>
    <span class="pick"><input id="saveTo" required value="${esc(saveTo)}" autofocus>
      <button class="secondary" type="button" id="browse">Choose…</button></span>
    <span class="hint">Its name is the new vessel's name, and its folder's.</span></label>
  <label class="check"><input id="engine" type="checkbox"><span><span class="name">Carry the engine</span>
    <span class="hint">Adds ${esc(name)}'s engine/, its code. Whoever plants the seed plants it with their own engine
    unless they choose to run this one, so leave it out unless the code is the point.</span></span></label>
  <div class="note" id="what" hidden></div>
  <div class="error" id="error" hidden></div>
  <div class="buttons"><button id="save" type="submit">Write the seed</button>
    <button class="secondary" type="button" id="cancel">Cancel</button></div>
</form>
<script nonce="${nonce}">
  const vscode = acquireVsCodeApi();
  const name = ${JSON.stringify(name).replace(/</g, "\\u003c")};
  const $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const ask = () => vscode.postMessage({ type: "describe", saveTo: $("saveTo").value, engine: $("engine").checked });
  $("saveTo").addEventListener("input", ask);
  $("engine").addEventListener("change", ask);
  $("browse").addEventListener("click", () => vscode.postMessage({ type: "browse", saveTo: $("saveTo").value }));
  $("cancel").addEventListener("click", () => vscode.postMessage({ type: "cancel" }));
  $("f").addEventListener("submit", e => {
    e.preventDefault();
    $("save").disabled = true;
    vscode.postMessage({ type: "save", saveTo: $("saveTo").value, engine: $("engine").checked });
  });
  window.addEventListener("message", e => {
    const d = e.data;
    if (d.type === "saveTo") { $("saveTo").value = d.path; ask(); return; }
    if (d.type === "error") { $("error").textContent = d.text; $("error").hidden = false; $("save").disabled = false; return; }
    if (d.type !== "described") return;
    $("error").hidden = true;
    if (!d.file) { $("what").hidden = true; $("save").disabled = true; return; }
    const n = (k, one) => d.parts[k] + " " + (d.parts[k] === 1 ? one : one + "s");
    $("what").innerHTML =
      "<strong>What will happen</strong><ul>" +
      "<li>Writes <code>" + esc(d.file) + "</code>" + (d.engine ? ": a folder with its <code>vessel.json</code> and <code>engine/</code>" : "") + ", from " + esc(name) + " as last committed.</li>" +
      "<li>In it: " + esc(name) + "'s shape, named <strong>" + esc(d.name) + "</strong>: " + n("keys", "key") + " (entries only, never secrets), " +
        n("inputs", "input") + ", " + n("loops", "loop") + ", " + n("outputs", "output") + (d.engine ? "; and its engine, its code with it." : ".") + "</li>" +
      "<li>Left out, as " + esc(name) + "'s own: " + (d.left.length ? d.left.map(x => "<code>" + esc(x) + "</code>").join(", ") : "nothing") +
        ". Never its data, secrets or git history.</li>" +
      d.code.map(c => "<li><code>loops." + esc(c.id) + "</code> runs <code>" + esc(c.file) + "</code>, which won't be in the seed: " +
        (c.file.startsWith("engine/") ? "the engine that plants it needs it." : "its code isn't carried.") + "</li>").join("") +
      "<li>Nothing else: no vessel yet. It's opened, to read before you hand it over. <strong>Spawn a vessel</strong> plants it.</li></ul>";
    $("what").hidden = false;
    const problem = d.bad ? d.name + ": a seed's name is the new vessel's folder name: lowercase letters, digits, '.', '_' or '-'."
      : d.exists ? d.file + " already exists: pick another place." : null;
    if (problem) { $("error").textContent = problem; $("error").hidden = false; }
    $("save").disabled = !!problem;
  });
</script></body></html>`;
}

// Spawn a vessel: plant a seed with this vessel's engine. A form for the seed (a <name>.json, or a <name>.seed/
// folder) and where the vessel goes, which says what will happen. Where: a folder here, or a server
// (ssh://user@host[/folder]), which is written into the seed as its `home` (where the engine reads it from), with the
// working copy next to the seed. Run as `vessel new <seed> --dir <folder>` in a terminal, so you see what it does and
// what the new vessel still needs. Nothing is read from the vessel the seed was made from.
let spawnForm = null;

function spawnFrom(vessel, file) {
  if (spawnForm) { spawnForm.reveal(); if (file) spawnForm.webview.postMessage({ type: "seed", path: file }); return; }
  const panel = vscode.window.createWebviewPanel("vessel.spawn", `Spawn a vessel · ${vessel.name}`, vscode.ViewColumn.Active,
    { enableScripts: true, retainContextWhenHidden: true });
  spawnForm = panel;
  panel.onDidDispose(() => { spawnForm = null; });
  const home = os.homedir();
  const show = f => f.startsWith(home + path.sep) ? "~" + f.slice(home.length) : f;
  const full = f => path.resolve(String(f || "").trim().replace(/^~(?=\/|$)/, home));
  // A seed's vessel.json: the file, or the one in its folder.
  const shapeOf = p => fs.existsSync(p) && fs.statSync(p).isDirectory() ? path.join(p, "vessel.json") : p;
  // What a seed would make, for the form to explain (or why it can't be used).
  const describe = (seedPath, target) => {
    const out = { type: "described" };
    if (!String(seedPath || "").trim()) return out;
    const given = full(seedPath), file = shapeOf(given);
    const isDir = file !== given;
    if (isDir && !given.endsWith(".seed")) return { ...out, error: `${show(given)}: a seed folder is named <name>.seed, and holds the seed's vessel.json` };
    let seed;
    try { seed = JSON.parse(fs.readFileSync(file, "utf8")); } catch (e) {
      return { ...out, error: fs.existsSync(file) ? `${show(file)} isn't valid JSON: ${e.message}` : `No seed at ${show(given)}` };
    }
    if (!seed || typeof seed !== "object" || Array.isArray(seed)) return { ...out, error: `${show(file)} isn't a vessel.json: it's a JSON object` };
    const folder = seedName(given);
    const t = String(target || "").trim();
    const server = /^ssh:\/\//.test(t) ? t : null;
    if (server && !SSH_HOME.test(server)) return { ...out, error: `${server}: a server is ssh://user@host, optionally with a folder (ssh://user@host/~/folder)` };
    const into = t && !server ? full(t) : path.dirname(given);
    const made = path.join(into, folder);
    const count = part => seed[part] && typeof seed[part] === "object" && !Array.isArray(seed[part]) ? Object.keys(seed[part]).length : 0;
    return { ...out, seed: show(given), name: seed.name || folder, folder, made: show(made), into: show(into),
      exists: fs.existsSync(made), server, home: server || (typeof seed.home === "string" ? seed.home : null),
      replacesHome: !!server && typeof seed.home === "string" && seed.home !== server,
      owners: Array.isArray(seed.owners) ? seed.owners.map(o => o && o.name).filter(Boolean) : [],
      parts: { keys: count("keys"), inputs: count("inputs"), loops: count("loops"), outputs: count("outputs") },
      carries: isDir && fs.existsSync(path.join(given, "engine", "vessel")) ? show(path.join(given, "engine")) : null,
      code: loopFiles(seed.loops).filter(f => !fs.existsSync(path.join(vessel.root, f.file)) || !f.file.startsWith("engine/")) };
  };
  panel.webview.html = spawnFormHtml(panel.webview, vessel.name);
  panel.webview.onDidReceiveMessage(async m => {
    if (m.type === "cancel") return panel.dispose();
    if (m.type === "describe") return panel.webview.postMessage(describe(m.seed, m.target));
    if (m.type === "browse") {
      const picked = await vscode.window.showOpenDialog({ title: "Pick the seed: a .json, or a .seed folder", openLabel: "Use this seed",
        defaultUri: vscode.Uri.file(path.dirname(vessel.root)), canSelectMany: false, canSelectFiles: true, canSelectFolders: true });
      if (picked && picked.length) panel.webview.postMessage({ type: "seed", path: show(picked[0].fsPath) });
      return;
    }
    if (m.type !== "spawn") return;
    const d = describe(m.seed, m.target);
    if (d.error || !d.seed) return panel.webview.postMessage({ type: "error", text: d.error || "Pick a seed." });
    if (d.exists) return panel.webview.postMessage({ type: "error", text: `${d.made} already exists: pick another place.` });
    if (d.server) {   // the server goes in the seed, as its home: the seed then says where the vessel was made to run
      try {
        const f = shapeOf(full(m.seed));
        const seed = JSON.parse(fs.readFileSync(f, "utf8"));
        seed.home = d.server;
        fs.writeFileSync(f, JSON.stringify(seed, null, 2) + "\n");
      } catch (e) { return panel.webview.postMessage({ type: "error", text: e.message }); }
    }
    const t = vscode.window.createTerminal({ name: `spawn ${d.folder}`, cwd: vessel.root });
    t.show();
    t.sendText(`python3 engine/vessel new ${JSON.stringify(full(m.seed))} --dir ${JSON.stringify(full(d.into))}`);
    panel.dispose();
  });
  if (file) panel.webview.postMessage({ type: "seed", path: show(file) });
}

function spawnFormHtml(webview, name) {
  const nonce = require("crypto").randomBytes(16).toString("base64");
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  return `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}';">
<style nonce="${nonce}">${FORM_CSS}
  .pick { display: flex; gap: .5rem; } .pick input { flex: 1; }
  ul { margin: .3rem 0 0; padding-left: 1.2rem; } li { margin: .15rem 0; }
</style></head><body>
<h1>Spawn a vessel</h1>
<p class="lead">Plant a seed: a new vessel made from the seed alone, with ${esc(name)}'s engine. You become the one who takes
care of it.</p>
<form id="f" autocomplete="off">
  <label><span class="name">Seed</span>
    <span class="pick"><input id="seed" required placeholder="~/vessels/my-new-vessel.json" autofocus>
      <button class="secondary" type="button" id="browse">Choose…</button></span>
    <span class="hint">A <code>.json</code>, or a <code>.seed</code> folder. Its name is the new vessel's folder name. Make one with Generate a seed, or get one from someone.</span></label>
  <label><span class="name">Target location</span><input id="target" placeholder="the seed's folder">
    <span class="hint">Where the new vessel goes: a folder (empty: next to the seed), or a server you can SSH to
    (<code>ssh://user@host</code>).</span></label>
  <div class="note" id="what" hidden></div>
  <div class="error" id="error" hidden></div>
  <div class="buttons"><button id="go" type="submit" disabled>Spawn</button>
    <button class="secondary" type="button" id="cancel">Cancel</button></div>
</form>
<script nonce="${nonce}">
  const vscode = acquireVsCodeApi();
  const name = ${JSON.stringify(name).replace(/</g, "\\u003c")};
  const $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const ask = () => vscode.postMessage({ type: "describe", seed: $("seed").value, target: $("target").value });
  $("seed").addEventListener("input", ask);
  $("target").addEventListener("input", ask);
  $("browse").addEventListener("click", () => vscode.postMessage({ type: "browse" }));
  $("cancel").addEventListener("click", () => vscode.postMessage({ type: "cancel" }));
  $("f").addEventListener("submit", e => {
    e.preventDefault();
    vscode.postMessage({ type: "spawn", seed: $("seed").value, target: $("target").value });
  });
  window.addEventListener("message", e => {
    const d = e.data;
    if (d.type === "seed") { $("seed").value = d.path; ask(); return; }
    if (d.type === "error") { $("error").textContent = d.text; $("error").hidden = false; return; }
    if (d.type !== "described") return;
    $("error").hidden = true;
    $("target").placeholder = d.into || "the seed's folder";
    if (!d.seed) { $("what").hidden = true; $("go").disabled = true; return; }
    if (d.error) { $("what").hidden = true; $("go").disabled = true; $("error").textContent = d.error; $("error").hidden = false; return; }
    const owners = d.owners.length ? d.owners.map(esc).join(", ") : "none yet: add them to its vessel.json afterwards";
    const n = (k, one) => d.parts[k] + " " + (d.parts[k] === 1 ? one : one + "s");
    $("what").innerHTML =
      "<strong>What will happen</strong><ul>" +
      "<li>Makes <code>" + esc(d.made) + "</code>: a new vessel named <strong>" + esc(d.name) + "</strong>, in its own git repository.</li>" +
      "<li>Its own identity (a new DID) and heartbeat. Its owners, from the seed: " + owners + ".</li>" +
      "<li>From the seed, and nothing else: " + n("keys", "key") + " (you give each its secret), " + n("inputs", "input") + ", " +
        n("loops", "loop") + ", " + n("outputs", "output") + ".</li>" +
      "<li>Its engine: " + esc(name) + "'s, as it is now, its code with it.</li>" +
      (d.carries ? "<li>The seed carries an engine (<code>" + esc(d.carries) + "</code>): not used. To plant with it instead, read it, then run its own <code>vessel new</code>.</li>" : "") +
      d.code.map(c => "<li><code>loops." + esc(c.id) + "</code> runs <code>" + esc(c.file) + "</code>, which " + esc(name) + "'s engine doesn't have: you'll give it the code.</li>").join("") +
      (d.home
        ? "<li>Runs on <code>" + esc(d.home) + "</code>: set up there and turned on. <code>" + esc(d.made) + "</code> is your working copy.</li>" +
          (d.server ? "<li>Writes <code>&quot;home&quot;: &quot;" + esc(d.server) + "&quot;</code> into the seed" +
            (d.replacesHome ? ", in place of the one it has" : "") + ".</li>" : "")
        : "<li>Runs on this machine, off until you turn it on (<code>python3 engine/vessel on</code> in its folder).</li>") +
      "<li>Runs in a terminal, which lists what it still needs, such as its own secrets.</li></ul>";
    $("what").hidden = false;
    if (d.exists) { $("error").textContent = d.made + " already exists: pick another target location."; $("error").hidden = false; }
    $("go").disabled = !!d.exists;
  });
</script></body></html>`;
}

// ---- wiring ----------------------------------------------------------------------------------------------------

function activate(context) {
  const shape = new Shape();
  const tasks = new Tasks();
  const pulse = new Pulse(context);
  let vessel = null;

  // Watch the vessel's own files (not everything that's open: that may be a whole machine).
  let watcher = null;
  const watch = root => {
    if (watcher && watcher.root === root) return;
    if (watcher) watcher.dispose();
    watcher = null;
    if (!root) return;
    watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(vscode.Uri.file(root), "**/*.json"));
    watcher.root = root;
    // The shape changed on disk (an edit, a pull, a push to the server): read it again.
    watcher.onDidChange(load); watcher.onDidCreate(load); watcher.onDidDelete(load);
  };
  context.subscriptions.push({ dispose: () => watcher && watcher.dispose() });

  const load = () => {
    const root = findVessel();
    vessel = root ? { root, ...loadShape(root) } : null;
    vscode.commands.executeCommand("setContext", "vessel.found", !!vessel);
    shape.set(vessel);
    tasks.set(vessel);
    watch(root);
    wearLook(vessel);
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
    vscode.commands.registerCommand("vessel.openFile", node => node && node.json &&
      vscode.commands.executeCommand(node.json.command, ...node.json.arguments)),
    vscode.commands.registerCommand("vessel.addKey", () => vessel && addKey(vessel, load)),
    vscode.commands.registerCommand("vessel.runLoopNow", node => vessel && runLoopNow(vessel, node, () => shape.changed.fire())),
    vscode.commands.registerCommand("vessel.generateSeed", () => vessel && generateSeed(vessel)),
    vscode.commands.registerCommand("vessel.spawn", uri => vessel && spawnFrom(vessel, uri && uri.fsPath)),
    vscode.commands.registerCommand("vessel.check", () => {
      if (!vessel) return;
      const t = vscode.window.createTerminal({ name: `${vessel.name}: check`, cwd: vessel.root });
      t.show();
      t.sendText("python3 engine/vessel check");
    }),
    vscode.commands.registerCommand("vessel.runTask", async name => {
      const task = (await vesselTasks(vessel)).find(t => t.name === name);
      if (task) vscode.tasks.executeTask(task);
    }),
    // The status bar: the heart opens the heartbeat itself, at the URL vessel.json gives (what the state is read
    // from); the name opens the site that heartbeat is on, where you sign in.
    vscode.commands.registerCommand("vessel.openHeartbeat", () => {
      const url = vessel && typeof vessel.doc.heartbeat === "string" ? vessel.doc.heartbeat : null;
      if (!url) return vscode.window.showInformationMessage("vessel.json has no `heartbeat`.");
      vscode.env.openExternal(vscode.Uri.parse(url));
    }),
    vscode.commands.registerCommand("vessel.openSite", () => {
      const url = vessel && typeof vessel.doc.heartbeat === "string" ? vessel.doc.heartbeat : null;
      let site = null;
      try { site = new URL(url).origin; } catch { }
      if (!site || site === "null") return vscode.window.showInformationMessage("vessel.json has no web `heartbeat`, so its site isn't known.");
      vscode.env.openExternal(vscode.Uri.parse(site + "/"));
    }),
    vscode.commands.registerCommand("vessel.openStatusPage", () => {
      const at = vessel && statusPageAddress(vessel.shape);
      if (!at) return vscode.window.showInformationMessage("No output in vessel.json has `serve`: this vessel has no status page.");
      // Its public address if it has one (the same page anyone sees; it says OFF if the engine doesn't answer).
      // Only a vessel without one opens its local page. A local page opened through Remote-SSH would be tunnelled to
      // some port on your machine, which looks like a different vessel.
      const pages = statusPages(vessel, at);
      const page = (pages.length > 1 ? pages[1] : pages[0]) + "/";
      vscode.env.openExternal(vscode.Uri.parse(page));
    }),
  );

  // Look again when the setting or the open folders change.
  context.subscriptions.push(
    vscode.workspace.onDidChangeConfiguration(e => e.affectsConfiguration("vessel.path") && load()),
    vscode.workspace.onDidChangeWorkspaceFolders(load),
  );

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
