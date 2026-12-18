// The Vessel extension: a basic UI for a KayOS vessel. Plain JavaScript, no dependencies, no build step.
//
// It finds the vessel (a folder with a vessel.json at its top) at the `vessel.path` setting, else at the top of
// an open folder, else one level down (so with your home folder open, ~/vessel is found). It shows:
//   - in the status bar: the vessel's name with a pink heart that beats while it's alive; OFF when it's not. Read
//     every second from the vessel's `heartbeat` (vessel.json), whose site a click on the name opens (the heart: the heartbeat itself);
//   - in the Vessel sidebar, two views: Shape, what the vessel is (owners, keys, inputs, loops, outputs,
//     each loop's last run and what it stores; click to open it in vessel.json), and Actions, what you can do (the tasks in its .vscode/tasks.json;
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
    return [add, ...(await vesselTasks(this.vessel)).map(task => {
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

// ---- adding a key ----------------------------------------------------------------------------------------------

// A form, on one screen, for a key: its name, the service, what it can do, when it expires, and its secret. It's
// handed to the vessel's engine, `vessel key`, which writes it into vessel.json's keys and keeps the secret in
// $VESSEL_DATA/keys/<id>. The secret goes on the engine's stdin, never on its command line, and isn't kept here.
let keyForm = null;

function addKey(vessel, done) {
  if (keyForm) return keyForm.reveal();
  const panel = vscode.window.createWebviewPanel("vessel.addKey", `Add a key · ${vessel.name}`, vscode.ViewColumn.Active,
    { enableScripts: true, retainContextWhenHidden: true });
  keyForm = panel;
  panel.onDidDispose(() => { keyForm = null; });
  // What's there already, so typing an existing key's name fills in its fields (and says its secret is replaced).
  const existing = {};
  for (const [id, k] of Object.entries(vessel.shape.keys)) {
    existing[id] = { service: k.service || "", grants: k.grants || "", expires: k.expires || "" };
  }
  panel.webview.html = keyFormHtml(panel.webview, vessel.name, existing);
  panel.webview.onDidReceiveMessage(m => {
    if (m.type === "cancel") return panel.dispose();
    if (m.type !== "save") return;
    const args = [path.join(vessel.root, "engine", "vessel"), "key", m.id, vessel.root];
    for (const flag of ["service", "grants", "expires"]) if (m[flag]) args.push(`--${flag}`, m[flag]);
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
<style nonce="${nonce}">
  body { font-family: var(--vscode-font-family); font-size: var(--vscode-font-size); color: var(--vscode-foreground);
         max-width: 34rem; margin: 2rem auto; padding: 0 1.5rem; }
  h1 { font-size: 1.3em; font-weight: 600; margin: 0 0 .25rem; }
  .lead { color: var(--vscode-descriptionForeground); margin: 0 0 1.5rem; }
  label { display: block; margin: 0 0 1rem; }
  .name { display: block; font-weight: 600; margin-bottom: .3rem; }
  .hint { display: block; color: var(--vscode-descriptionForeground); font-size: .92em; margin-top: .3rem; }
  input { box-sizing: border-box; width: 100%; padding: .4rem .5rem; font: inherit; color: var(--vscode-input-foreground);
          background: var(--vscode-input-background); border: 1px solid var(--vscode-input-border, transparent); border-radius: 2px; }
  input:focus { outline: 1px solid var(--vscode-focusBorder); outline-offset: -1px; }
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
</style></head><body>
<h1>Add a key to ${esc(name)}</h1>
<p class="lead">A token or password the vessel can use. Its description goes in <code>vessel.json</code> (in git); the secret
stays on this machine only.</p>
<form id="f" autocomplete="off">
  <label><span class="name">Name</span>
    <input id="id" required pattern="[a-z0-9][a-z0-9_\\-]*" placeholder="cloudflare" autofocus>
    <span class="hint">Lowercase letters, digits, - or _. It's the key's id in <code>vessel.json</code>.</span></label>
  <p class="note" id="replacing" hidden>There's already a key with this name: saving replaces its secret, and updates
  the fields below.</p>
  <label><span class="name">Service</span><input id="service" placeholder="Cloudflare"></label>
  <label><span class="name">What it can do</span>
    <input id="grants" placeholder="Read all resources, all accounts and zones"></label>
  <div class="row">
    <label><span class="name">Expires</span><input id="expires" placeholder="YYYY-MM-DD, or never"></label>
    <span></span>
  </div>
  <label><span class="name">Secret</span><input id="secret" type="password" required placeholder="Paste the token">
    <span class="hint">Kept in ${esc(name)}'s data folder on this machine, readable only by its user. Never in git.</span></label>
  <div class="error" id="error" hidden></div>
  <div class="buttons"><button id="save" type="submit">Add key</button>
    <button class="secondary" type="button" id="cancel">Cancel</button></div>
</form>
<script nonce="${nonce}">
  const vscode = acquireVsCodeApi();
  const existing = ${JSON.stringify(existing).replace(/</g, "\\u003c")};
  const $ = id => document.getElementById(id);
  let shown = null;
  $("id").addEventListener("input", () => {
    const k = existing[$("id").value.trim()];
    $("replacing").hidden = !k;
    $("save").textContent = k ? "Replace secret" : "Add key";
    if (k && shown !== $("id").value) { for (const f of ["service", "grants", "expires"]) $(f).value = k[f]; }
    shown = k ? $("id").value : null;
  });
  $("cancel").addEventListener("click", () => vscode.postMessage({ type: "cancel" }));
  $("f").addEventListener("submit", e => {
    e.preventDefault();
    $("error").hidden = true;
    $("save").disabled = true;
    vscode.postMessage({ type: "save", id: $("id").value.trim(), service: $("service").value.trim(),
      grants: $("grants").value.trim(), expires: $("expires").value.trim(), secret: $("secret").value.trim() });
  });
  window.addEventListener("message", e => {
    if (e.data.type !== "error") return;
    $("error").textContent = e.data.text; $("error").hidden = false; $("save").disabled = false;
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
