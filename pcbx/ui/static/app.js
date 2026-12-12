/*
 * pcbx - the page inside KiCad (pcbx/ui/static/app.js).
 *
 * One screen (ROUND UI-3): a toolbar (what to run, the time limit, Start / Stop), a notebook of tabs with counts (Board,
 * Run, Result, Pictures, Fab, Tools, Values, History, Log - kit.js) and a status bar; the page itself never scrolls.
 * The health check of the saved board, what to run, the live progress of a run, its result as pictures and numbers
 * (with `Copy report for AI`), the earlier runs - each in its tab. A tab file (static/tabs/<id>.js) can take a tab over.
 * Plain JavaScript, no external file: it works offline. The server is pcbx/ui/server.py:
 *   GET  /api/hello  /api/facts  /api/runs  /api/run?name=  /api/blocks?run=  /api/board.svg  /api/schematic.svg
 *   POST /api/start  /api/stop  /api/open          GET /run/<name>/<file>: a file of a run's folder
 */
"use strict";

/* ---------------------------------------------------------------------------------------------- constants */
const PARAMS = new URLSearchParams(location.search);
const TOKEN = PARAMS.get("t") || "";
const KICAD_THEME = PARAMS.get("theme") || "";

const COMMANDS = [
  {id: "check", label: "Check", help: "KiCad's design check, the board against the schematic, and pcbx's engineering checks. Changes nothing."},
  {id: "rules", label: "Rules", help: "Works out the track width, clearance and current of every connection, on a copy of your board."},
  {id: "route", label: "Route", help: "Routes the board as it is placed: every part stays where it is."},
  {id: "place", label: "Place", help: "Places the parts group by group and routes inside each group. The connections between the groups are left for Route."},
  {id: "all", label: "Place + route", help: "Rules, placement and routing in one run: the whole board."},
];
const TIMED = new Set(["route", "place", "all"]);
const PLACING = new Set(["place", "all"]);
const LIMITS = [[300, "5 minutes"], [1200, "20 minutes"], [3600, "1 hour"], [0, "No limit"]];
const LEVELS = ["stop", "warn", "info", "ok"];
const LEVEL_WORDS = {stop: ["to fix", "to fix"], warn: ["warning", "warnings"], info: ["note", "notes"], ok: ["fine", "fine"]};
const ICON_PATHS = {
  stop: '<path d="M5.2 5.2l5.6 5.6M10.8 5.2l-5.6 5.6"/>',
  warn: '<path d="M8 3.9v5.2"/><circle cx="8" cy="12" r=".5"/>',
  info: '<circle cx="8" cy="4.3" r=".5"/><path d="M8 7.2v5"/>',
  ok: '<path d="M4.3 8.4l2.5 2.5 4.9-5.1"/>',
  stopped: '<rect x="5.3" y="5.3" width="5.4" height="5.4" rx="0.8" fill="currentColor" stroke="none"/>',
  ask: '<path d="M6.2 6.3a1.9 1.9 0 1 1 2.6 1.8c-.5.2-.8.6-.8 1.1v.5"/><circle cx="8" cy="12" r=".5"/>',
};
const PALETTE = ["#e5a50a", "#2ec27e", "#c061cb", "#3584e4", "#e66100", "#33c7de", "#f66151", "#9a9996"];
const LOG_LINE = /^(\d\d:\d\d:\d\d)\s+([\d.]+)s\s+(.*)$/;

/* ---------------------------------------------------------------------------------------------- state */
const S = {
  hello: null,
  facts: null,
  factsError: "",
  factsLoading: false,
  factsStamp: 0,
  runs: [],
  online: true,
  pinned: "",          // the run picked in the history; else the newest finished run is shown
  details: {},         // run name -> /api/run answer
  extras: {},          // run name -> {blocks, colours, placement, deviations, openNets, stamp}
  fab: {},             // run name -> /api/ext/fab answer ("Ready for the fab?"), {loading} or {error, at}
  changes: {},         // run name -> /api/ext/changes answer ("What changed"), {loading} or {error, at}
  order: {},           // run name -> /api/ext/order answer (the order files' job)
  shown: new Set(),    // the parts a "Show on board" asked for: marked on every board picture
  schPage: {},         // run name -> schematic page shown
  stopArmed: "",
  starting: false,
  startError: "",
  logHtml: "",
  estimates: {},       // command -> /api/estimate answer (the time limit preselected, the time expected)
  values: {},          // command -> /api/values answer, asked when the Values panel opens
  valuesOpen: false,
  valuesFilter: "",
  valuesOwn: true,
  valuesLimit: 300,
  pages: null,         // /api/schematic/pages
  svgs: {},            // address -> {text} or {error, at}: the pictures as SVG text
  selected: new Set(), // the parts selected in KiCad (GET /api/selection)
  selectedKey: "",
  point: "",           // the block pointed at in a legend
  pinnedBlock: "",     // ... or clicked there: it stays lit until clicked again
  layers: new Set(),   // the copper layers shown on the board pictures (empty = all); offered above 2 layers
  keys: {},            // what each part of the page was last drawn from
  ui: {
    command: storedCommand(),
    limit: 1200,         // seconds; 0 = no limit; preselected by /api/estimate until the user picks one
    limitTouched: false,
    again: false,
    againMode: "all",
    againTouched: false,
    outline: false,
    outlineTouched: false,
    width: 0,
    height: 0,
    logAll: false,
  },
};

/* ---------------------------------------------------------------------------------------------- small helpers */
function $(selector, root) {
  return (root || document).querySelector(selector);
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[character]));
}

/* the facts' and the reports' own marks: `code` and **bold** */
function inline(value) {
  return esc(value)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
}

function enc(value) {
  return encodeURIComponent(value);
}

/* the user's choices: in a cookie (KiCad's page gets a new port each time, and a cookie - unlike localStorage - is
   kept per host, not per port), and in localStorage as well */
function remember(key, value) {
  const inCookie = key === "theme" || key === "command";
  if (value === undefined) {
    const found = inCookie ? document.cookie.match(new RegExp(`(?:^|;\\s*)pcbx_${key}=([\\w-]+)`)) : null;
    if (found) {
      return found[1];
    }
    try {
      return localStorage.getItem("pcbx." + key) || "";
    } catch (error) {
      return "";
    }
  }
  if (inCookie) {
    document.cookie = `pcbx_${key}=${encodeURIComponent(String(value))}; path=/; max-age=31536000; SameSite=Strict`;
  }
  try {
    localStorage.setItem("pcbx." + key, String(value));
  } catch (error) {
    /* no storage in this web view: the cookie keeps it */
  }
  return value;
}

function storedCommand() {
  const value = remember("command");
  return COMMANDS.some(command => command.id === value) ? value : "all";
}

function plural(count, one, many) {
  return `${count} ${count === 1 ? one : (many || one + "s")}`;
}

function capital(text) {
  text = String(text || "");
  return text ? text[0].toUpperCase() + text.slice(1) : "";
}

function round(value) {
  const number = Number(value);
  return Number.isFinite(number) ? String(Math.round(number * 10) / 10) : String(value ?? "");
}

function two(number) {
  return String(number).padStart(2, "0");
}

/* 83 -> "1:23", 3725 -> "1:02:05" */
function clock(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const rest = total % 60;
  return hours ? `${hours}:${two(minutes)}:${two(rest)}` : `${minutes}:${two(rest)}`;
}

/* 27.4 -> "27 s", 412 -> "6 min 52 s" */
function duration(seconds) {
  const value = Number(seconds) || 0;
  if (value < 60) {
    return `${value < 10 ? value.toFixed(1) : Math.round(value)} s`;
  }
  const minutes = Math.floor(value / 60);
  const rest = Math.round(value % 60);
  if (minutes < 60) {
    return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
  }
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

function limitWord(seconds) {
  if (!Number(seconds)) {
    return "no limit";
  }
  const known = LIMITS.find(([value]) => value === Number(seconds));
  return known ? known[1] : duration(seconds);
}

function stamp(date) {
  const time = `${two(date.getHours())}:${two(date.getMinutes())}`;
  if (date.toDateString() === new Date().toDateString()) {
    return time;
  }
  return `${date.toLocaleDateString([], {day: "numeric", month: "short"})} ${time}`;
}

function when(epoch) {
  const value = Number(epoch);
  return value ? stamp(new Date(value * 1000)) : "";
}

function savedWhen(iso) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? String(iso) : stamp(date);
}

function commandLabel(id) {
  return (COMMANDS.find(command => command.id === id) || {label: id || "?"}).label;
}

function cleanVerdict(text) {
  return capital(String(text || "").replace(/^exit code -?\d+:\s*/i, ""));
}

function levelOf(level) {
  return LEVELS.includes(level) ? level : "info";
}

function icon(level) {
  const kit = {stop: "error", warn: "warning", info: "note", ok: "ok"}[level] || (ICON_PATHS[level] ? "" : {stop: "error", warn: "warning",
    info: "note", ok: "ok"}[levelOf(level)]);
  if (kit && window.pcbx && pcbx.ui && pcbx.ui.icon) {         // ROUND UI-3: KiCad's filled severity icons (kit.js)
    return `<span class="icon" aria-hidden="true">${pcbx.ui.icon(kit)}</span>`;
  }
  const path = ICON_PATHS[level] || ICON_PATHS[levelOf(level)];
  return `<span class="icon" aria-hidden="true"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.9" `
    + `stroke-linecap="round" stroke-linejoin="round">${path}</svg></span>`;
}

function changed(part, key) {
  if (S.keys[part] === key) {
    return false;
  }
  S.keys[part] = key;
  return true;
}

function runningRun() {
  return S.runs.find(run => run.state === "running") || null;
}

function shownRun() {
  const finished = S.runs.filter(run => run.state !== "running");
  return finished.find(run => run.name === S.pinned) || finished[0] || null;
}

function sleep(milliseconds) {
  return new Promise(resolve => setTimeout(resolve, milliseconds));
}

let toastTimer = 0;
function toast(message) {
  const box = $("#toast");
  box.textContent = message;
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    box.hidden = true;
  }, 3800);
}

function reveal(selector) {
  const node = $(selector);
  if (!node) {
    return;
  }
  const tab = window.pcbx && pcbx.tabOf ? pcbx.tabOf(node) : "";
  if (tab) {
    pcbx.select(tab);
  }
  if (node.hidden) {
    return;
  }
  node.scrollIntoView({behavior: "smooth", block: "nearest"});
  node.classList.remove("flash");
  void node.offsetWidth;
  node.classList.add("flash");
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (error) {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    let copied = false;
    try {
      copied = document.execCommand("copy");
    } catch (failure) {
      copied = false;
    }
    area.remove();
    return copied;
  }
}

/* ---------------------------------------------------------------------------------------------- the server */
function address(path) {
  if (!TOKEN) {
    return path;
  }
  return path + (path.includes("?") ? "&" : "?") + "t=" + enc(TOKEN);
}

async function api(path, body) {
  const options = body === undefined
    ? {cache: "no-store"}
    : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)};
  const response = await fetch(address(path), options);
  let data = {};
  try {
    data = await response.json();
  } catch (error) {
    data = {};
  }
  if (!response.ok && !(data && data.error)) {
    data = {error: `${response.status} ${response.statusText}`.trim()};
  }
  return data;
}

async function fetchText(path) {
  const response = await fetch(address(path), {cache: "no-store"});
  if (!response.ok) {
    throw new Error(String(response.status));
  }
  return response.text();
}

/* ---------------------------------------------------------------------------------------------- the pictures, inline */
/*
 * The board and schematic pictures are put into the page as SVG (not <img>) so that what is pointed at can be lit:
 * the parts selected in KiCad (data-ref, GET /api/selection) get a box, a block pointed at in a legend (data-block)
 * stays bright while the others fade. BUILDER-B's pictures carry no scripts and no url(#id) references.
 */
const SVG_NS = "http://www.w3.org/2000/svg";
const POINTABLE = "[data-legend][data-block], .legend [data-block], tr[data-block]";

async function svgText(path) {
  const known = S.svgs[path];
  if (known && (!known.error || Date.now() - known.at < 20000)) {
    return known;
  }
  let found;
  try {
    const response = await fetch(address(path), {cache: "no-store"});
    if (response.ok) {
      found = {text: await response.text()};
    } else {
      let message = `${response.status} ${response.statusText}`.trim();
      try {
        message = (await response.json()).error || message;
      } catch (error) {
        /* not JSON */
      }
      found = {error: message, at: Date.now()};
    }
  } catch (error) {
    found = {error: "no answer from the server", at: Date.now()};
  }
  S.svgs[path] = found;
  return found;
}

function placeSvg(holder, text, kind) {
  holder.innerHTML = String(text).replace(/<\?xml[^>]*\?>/, "").replace(/\sid="/g, ' data-id="');
  const svg = holder.querySelector("svg");
  if (!svg) {
    return null;
  }
  svg.classList.add("pic");
  svg.setAttribute("data-kind", kind || "board");
  layerSvg(svg);
  lightSvg(svg);
  for (const box of document.querySelectorAll(".layer-box")) {
    if (kind !== "paper" && copperLayers().length > 2 && !box.querySelector(".sw")) {
      box.innerHTML = layerChooser();
    }
  }
  return svg;
}

/* the copper layers shown: tracks, zones and pads of the other layers are hidden (through-hole pads and vias stay) */
function layerSvg(svg) {
  if (svg.getAttribute("data-kind") === "paper") {
    return;
  }
  for (const node of svg.querySelectorAll("[data-layer]")) {
    const layer = node.getAttribute("data-layer");
    node.classList.toggle("off-layer", S.layers.size > 0 && layer !== "through" && !S.layers.has(layer));
  }
}

function copperLayers() {
  const layers = ((S.facts || {}).board || {}).copper_layers;
  return Array.isArray(layers) ? layers : [];
}

function layerColour(layer) {
  const node = document.querySelector(`svg.pic g[data-layer="${CSS.escape(layer)}"][stroke], svg.pic [data-layer="${CSS.escape(layer)}"][fill]`);
  const colour = node ? node.getAttribute("stroke") || node.getAttribute("fill") : "";
  return /^#[0-9a-fA-F]{3,8}$/.test(colour || "") ? colour : "";
}

function layerChooser() {
  const layers = copperLayers();
  if (layers.length <= 2) {
    return "";
  }
  return `<span class="layer-chooser seg small" role="group" aria-label="Copper layers shown">`
    + `<button data-act="layer" data-value="" aria-pressed="${!S.layers.size}">All layers</button>`
    + layers.map(layer => {
      const colour = layerColour(layer);
      return `<button data-act="layer" data-value="${esc(layer)}" aria-pressed="${S.layers.has(layer)}">`
        + `${colour ? `<i class="sw" style="background:${colour}"></i>` : ""}${esc(layer)}</button>`;
    }).join("") + "</span>";
}

function chooseLayer(layer) {
  if (!layer) {
    S.layers.clear();
  } else if (S.layers.has(layer)) {
    S.layers.delete(layer);
  } else {
    S.layers.add(layer);
  }
  for (const svg of document.querySelectorAll("svg.pic")) {
    layerSvg(svg);
  }
  for (const box of document.querySelectorAll(".layer-box")) {
    box.innerHTML = layerChooser();
  }
}

function lightPictures() {
  for (const svg of document.querySelectorAll("svg.pic")) {
    lightSvg(svg);
  }
  for (const item of document.querySelectorAll(".legend [data-block], tr[data-block]")) {
    item.classList.toggle("on", Boolean(S.point) && item.getAttribute("data-block") === S.point);
  }
}

function lightSvg(svg) {
  const point = S.point || "";
  svg.classList.toggle("pointing", Boolean(point));
  for (const node of svg.querySelectorAll("[data-block]")) {
    node.classList.toggle("on", Boolean(point) && node.getAttribute("data-block") === point);
  }
  const old = svg.querySelector("g.pcbx-lit");
  if (old) {
    old.remove();
  }
  const rootMatrix = S.selected.size || S.shown.size ? svg.getScreenCTM() : null;
  if (!rootMatrix) {
    return;
  }
  const toRootSpace = rootMatrix.inverse();
  const view = svg.viewBox && svg.viewBox.baseVal;
  const pad = view && view.width ? Math.max(view.width, view.height) * 0.006 : 0.5;
  const paper = svg.getAttribute("data-kind") === "paper";
  const overlay = document.createElementNS(SVG_NS, "g");
  overlay.setAttribute("class", "pcbx-lit");
  overlay.setAttribute("pointer-events", "none");
  const boxes = [];
  for (const node of svg.querySelectorAll("[data-ref]")) {
    const ref = node.getAttribute("data-ref");
    const outer = node.parentElement ? node.parentElement.closest("[data-ref]") : null;
    if (!(S.selected.has(ref) || S.shown.has(ref)) || (outer && outer.getAttribute("data-ref") === ref) || node.closest("[data-legend]")) {
      continue;
    }
    let box;
    try {
      box = node.getBBox();
    } catch (error) {
      continue;
    }
    const matrix = node.getScreenCTM();
    if (!matrix || (!box.width && !box.height)) {
      continue;
    }
    const toRoot = toRootSpace.multiply(matrix);
    const corners = [[box.x, box.y], [box.x + box.width, box.y], [box.x, box.y + box.height], [box.x + box.width, box.y + box.height]]
      .map(([x, y]) => new DOMPoint(x, y).matrixTransform(toRoot));
    const found = {
      ref,
      asked: S.shown.has(ref) && !S.selected.has(ref),
      left: Math.min(...corners.map(point => point.x)) - pad,
      top: Math.min(...corners.map(point => point.y)) - pad,
      right: Math.max(...corners.map(point => point.x)) + pad,
      bottom: Math.max(...corners.map(point => point.y)) + pad,
    };
    const inside = (a, b) => a.left >= b.left - pad && a.top >= b.top - pad && a.right <= b.right + pad && a.bottom <= b.bottom + pad;
    const same = boxes.findIndex(other => other.ref === ref && (inside(found, other) || inside(other, found)));
    if (same < 0) {
      boxes.push(found);
    } else if (inside(boxes[same], found)) {
      boxes[same] = found;
    }
  }
  for (const found of boxes) {
    const rect = document.createElementNS(SVG_NS, "rect");
    rect.setAttribute("x", found.left);
    rect.setAttribute("y", found.top);
    rect.setAttribute("width", found.right - found.left);
    rect.setAttribute("height", found.bottom - found.top);
    rect.setAttribute("rx", pad);
    const colour = found.asked ? (paper ? "#0072b2" : "#56b4e9") : (paper ? "#0067c0" : "#ffe14d");
    rect.setAttribute("fill", colour);
    rect.setAttribute("fill-opacity", found.asked ? "0.10" : "0.16");
    rect.setAttribute("stroke", colour);
    rect.setAttribute("stroke-width", found.asked ? "3" : "2.5");
    if (found.asked) {
      rect.setAttribute("stroke-dasharray", "6 4");
    }
    rect.setAttribute("vector-effect", "non-scaling-stroke");
    overlay.appendChild(rect);
  }
  svg.appendChild(overlay);
}

/* the parts selected in KiCad, asked every 1.5 s while the page is seen */
async function pollSelection() {
  if (document.hidden) {
    return;
  }
  let answer;
  try {
    answer = await api("/api/selection");
  } catch (error) {
    return;
  }
  const refs = Array.isArray(answer.refs) ? answer.refs.map(String) : [];
  const key = refs.slice().sort().join(",");
  if (key === S.selectedKey) {
    return;
  }
  S.selectedKey = key;
  S.selected = new Set(refs);
  const chip = $("#sel-chip");
  chip.hidden = !refs.length;
  chip.textContent = refs.length ? `Selected in KiCad: ${refs.slice(0, 8).join(", ")}${refs.length > 8 ? ` and ${refs.length - 8} more` : ""}` : "";
  lightPictures();
}

function pointAt(block) {
  if (block !== S.point) {
    S.point = block;
    lightPictures();
  }
}

function csv(text) {
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;
  for (let index = 0; index < text.length; index += 1) {
    const character = text[index];
    if (quoted) {
      if (character === '"' && text[index + 1] === '"') {
        cell += '"';
        index += 1;
      } else if (character === '"') {
        quoted = false;
      } else {
        cell += character;
      }
    } else if (character === '"') {
      quoted = true;
    } else if (character === ",") {
      row.push(cell);
      cell = "";
    } else if (character === "\n" || character === "\r") {
      if (character === "\r" && text[index + 1] === "\n") {
        index += 1;
      }
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else {
      cell += character;
    }
  }
  if (cell || row.length) {
    row.push(cell);
    rows.push(row);
  }
  const filled = rows.filter(entry => entry.some(value => value !== ""));
  if (!filled.length) {
    return [];
  }
  const head = filled[0];
  return filled.slice(1).map(entry => Object.fromEntries(head.map((name, column) => [name, entry[column] ?? ""])));
}

/* a small reader of pcbx's report.md: headings, tables, lists, paragraphs (the pictures are shown above) */
function markdown(text) {
  const lines = String(text || "").split(/\r?\n/);
  const out = [];
  let paragraph = [];
  const flush = () => {
    if (paragraph.length) {
      out.push(`<p>${inline(paragraph.join(" "))}</p>`);
      paragraph = [];
    }
  };
  const cells = line => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(cell => cell.trim());
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (!line.trim()) {
      flush();
      index += 1;
    } else if (heading) {
      flush();
      const level = Math.min(heading[1].length + 2, 6);
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`);
      index += 1;
    } else if (/^\s*\|/.test(line) && /^\s*\|?\s*:?-{2,}/.test(lines[index + 1] || "")) {
      flush();
      const head = cells(line);
      const body = [];
      index += 2;
      while (index < lines.length && /^\s*\|/.test(lines[index])) {
        body.push(`<tr>${cells(lines[index]).map(cell => `<td>${inline(cell)}</td>`).join("")}</tr>`);
        index += 1;
      }
      out.push(`<div class="table-wrap"><table class="data"><thead><tr>${head.map(cell => `<th>${inline(cell)}</th>`).join("")}`
        + `</tr></thead><tbody>${body.join("")}</tbody></table></div>`);
    } else if (/^\s*[-*]\s+/.test(line)) {
      flush();
      const items = [];
      while (index < lines.length && /^\s*[-*]\s+/.test(lines[index])) {
        items.push(`<li>${inline(lines[index].replace(/^\s*[-*]\s+/, ""))}</li>`);
        index += 1;
      }
      out.push(`<ul>${items.join("")}</ul>`);
    } else if (/^-{3,}\s*$/.test(line)) {
      flush();
      out.push("<hr>");
      index += 1;
    } else if (/^!\[/.test(line)) {
      index += 1;
    } else {
      paragraph.push(line);
      index += 1;
    }
  }
  flush();
  return out.join("\n");
}

function logHtml(lines) {
  return lines.map(line => {
    const found = String(line).match(LOG_LINE);
    const text = found ? found[3] : String(line);
    let tone = "";
    if (/\b(NOT LOCKED|not locked|failed|error|Traceback)\b/.test(text)) {
      tone = "bad";
    } else if (/\bLOCKED\b|exit code 0\b|gate passed|: ok, 0 breaks/.test(text)) {
      tone = "good";
    }
    const body = tone ? `<span class="${tone}">${esc(text)}</span>` : esc(text);
    return found ? `<span class="t">${found[1]} ${found[2].padStart(6)}s</span>  ${body}` : body;
  }).join("\n");
}

/* ---------------------------------------------------------------------------------------------- theme */
function applyTheme(choice, keep) {
  const pick = ["auto", "light", "dark"].includes(choice) ? choice : "auto";
  if (keep) {
    remember("theme", pick);
  }
  const theme = pick === "auto" ? KICAD_THEME : pick;
  if (theme === "dark" || theme === "light") {
    document.documentElement.setAttribute("data-theme", theme);
  } else {
    document.documentElement.removeAttribute("data-theme");
  }
  for (const button of document.querySelectorAll('[data-act="theme"]')) {
    button.setAttribute("aria-pressed", String(button.dataset.value === pick));
  }
  const box = $("#tb-theme");
  if (box) {
    box.value = pick;
  }
}

/* ---------------------------------------------------------------------------------------------- header */
function renderHeader() {
  const project = (S.facts && S.facts.project) || {};
  const name = S.hello ? `${S.hello.name}.kicad_pcb` : (project.name ? `${project.name}.kicad_pcb` : "reading ...");
  const nameNode = $("#board-name");
  nameNode.textContent = name;
  nameNode.title = (S.hello && S.hello.board) || project.board || "";
  const parts = [];
  if (project.saved) {
    parts.push(`saved ${savedWhen(project.saved)}${project.saved_ago ? ` (${project.saved_ago})` : ""}`);
  }
  if (project.kicad) {
    parts.push(`KiCad ${project.kicad}`);
  }
  $("#board-meta").textContent = project.saved ? `saved ${savedWhen(project.saved)}` : "";
  nameNode.title = [(S.hello && S.hello.board) || project.board || "", parts.join(" · ")].filter(Boolean).join("\n");
  document.title = `pcbx - ${name}`;
  const refresh = $("#refresh");
  refresh.disabled = S.factsLoading;
  refresh.textContent = S.factsLoading ? "Reading ..." : "Refresh";
}

/* ---------------------------------------------------------------------------------------------- health */
function card(item, facts, compact) {
  const level = levelOf(item.level);
  const actions = cardActions(item, facts || {});
  const text = item.text ? `<div class="text">${inline(item.text)}</div>` : "";
  const fix = item.fix ? `<div class="fix"><b>What to do:</b> ${inline(item.fix)}</div>` : "";
  const items = (Array.isArray(item.items) ? item.items : []).map(entry => (typeof entry === "string" ? entry : fabWords(entry)));
  const list = items.length ? `<details class="r-all"><summary>Show the ${esc(item.count || items.length)}</summary><ul>`
    + `${items.map(entry => `<li>${inline(entry)}</li>`).join("")}</ul></details>` : "";
  const details = detailsBox(item.details);
  const folded = compact && (text || fix) && !list && !actions;
  return `<div class="card t-${level}${folded ? " compact" : ""}" data-said${folded ? ' title="click for the whole note"' : ""}>${icon(level)}`
    + `<div><div class="title">${inline(item.title)}${folded ? ' <span class="more-mark">(more)</span>' : ""}</div>`
    + `${text}${fix}${list}${details}<div class="said" hidden></div></div>`
    + `${actions ? `<div class="acts">${actions}</div>` : ""}</div>`;
}

function cardActions(item, facts) {
  const buttons = [];
  const offer = ((facts.suggest || {}).place_again || {}).offer;
  if (item.action === "place_again" && offer !== false) {
    buttons.push(S.ui.again
      ? '<button data-act="goto-actions">Ticked below</button>'
      : '<button data-act="place-again">Place all parts again</button>');
  }
  if (item.action === "outline") {
    buttons.push('<button data-act="outline">Draw an outline</button>');
  }
  for (const button of [item.button, item.button_all]) {
    if (button && button.label) {
      buttons.push(`<button data-act="health-do" data-action="${esc(JSON.stringify(button))}">${esc(button.label)}</button>`);
    }
  }
  if (String(item.id || "").startsWith("missing:") && !item.button) {
    const entry = (facts.missing || []).find(missing => missing.ref === item.ref) || {};
    const library = (entry.found_in || [])[0];
    const footprint = String(entry.footprint || "").split(":").pop();
    if (library && footprint) {
      const full = `${library}:${footprint}`;
      buttons.push(`<button data-act="copy" data-text="${esc(full)}" title="Paste it as ${esc(item.ref)}'s footprint in the schematic">`
        + `Copy ${esc(full)}</button>`);
    }
  }
  const refs = (Array.isArray(item.refs) ? item.refs : []).map(String);
  if (refs.length && !String(item.id || "").startsWith("missing:")) {
    buttons.push(`<button data-act="health-do" data-action="${esc(JSON.stringify({label: "Show on board", kind: "show", args: {refs}}))}">`
      + "Show on board</button>");
  }
  if (/\bRefresh\b/.test(item.fix || "")) {
    buttons.push('<button data-act="refresh">Refresh</button>');
  }
  return buttons.join("");
}

/* a health check's button: "Add U1 (Valve:Valve_ECC-83-2) to the copy" makes pcbx's copy now (BUILDER-A's
   /api/ext/prepare) and the next Start runs on it; "Show on board" marks the parts on the board as saved */
async function healthAction(action, button) {
  if (action.kind === "show") {
    showOnBoard((action.args || {}).refs || [], button);
    return;
  }
  if (action.kind !== "prepare") {
    await runAction(action, "", button);
    return;
  }
  const args = action.args || {};
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "Making the copy ...";
  const answer = await PANEL_CONTEXT.api("/api/ext/prepare", {refs: args.refs || [], ...(args.lib_ids ? {lib_ids: args.lib_ids} : {}),
    ...(S.ui.input ? {base: S.ui.input} : {})});
  button.disabled = false;
  button.textContent = label;
  if (!answer || !answer.input) {
    say(`The copy could not be made: ${(answer && (answer.message || answer.error)) || "no answer"}`, "stop", button);
    return;
  }
  S.ui.input = answer.input;
  S.ui.inputNote = answer.message || `pcbx's copy with ${refList(args.refs || [], 4)} added`;
  S.ui.inputRefs = [...new Set([...(S.ui.inputRefs || []), ...((answer.added || []).map(entry => entry.ref || entry)), ...(args.refs || [])])];
  say(`${S.ui.inputNote}${/not touched/i.test(S.ui.inputNote) ? "" : " Your board is not touched."} The next Start runs on that copy.`, "ok", button);
  S.keys.actions = "";
  renderActions();
}

function factChips(facts) {
  const board = facts.board || {};
  const parts = facts.parts || {};
  const chips = [];
  if (parts.total !== undefined) {
    chips.push(`<b>${esc(parts.total)}</b> parts`);
  }
  if (Array.isArray(parts.to_place) && parts.to_place.length) {
    chips.push(`<b>${parts.to_place.length}</b> to place`);
  }
  if (board.connections !== undefined) {
    chips.push(`<b>${esc(board.connections)}</b> connections`);
  }
  if (Array.isArray(board.size_mm) && board.size_mm.length === 2) {
    chips.push(`<b>${round(board.size_mm[0])} × ${round(board.size_mm[1])}</b> mm`);
  }
  if (Array.isArray(board.copper_layers)) {
    chips.push(`<b>${board.copper_layers.length}</b> copper layers`);
  }
  if (board.tracks) {
    chips.push(`<b>${esc(board.tracks)}</b> track pieces`);
  }
  if (board.vias) {
    chips.push(`<b>${esc(board.vias)}</b> vias`);
  }
  return chips.map(chip => `<span class="chip">${chip}</span>`).join("");
}

function renderHealth() {
  const facts = S.facts;
  if (!changed("health", [S.factsStamp, S.factsLoading, S.factsError, S.ui.again].join("|"))) {
    return;
  }
  const body = $("#health-body");
  const meta = $("#health-meta");
  if (!facts) {
    meta.textContent = "";
    body.innerHTML = S.factsError && !S.factsLoading
      ? `<div class="cards">${card({level: "stop", title: "pcbx could not read the board", text: S.factsError,
        fix: "Save the board in KiCad (Ctrl+S), then press Refresh."})}</div>`
      : '<div class="loading">Reading the board ...</div>';
    return;
  }
  const items = (facts.items || []).slice().sort((a, b) => LEVELS.indexOf(levelOf(a.level)) - LEVELS.indexOf(levelOf(b.level)));
  const counts = {};
  for (const item of items) {
    counts[levelOf(item.level)] = (counts[levelOf(item.level)] || 0) + 1;
  }
  meta.innerHTML = LEVELS.filter(level => counts[level]).map(level => {
    const words = LEVEL_WORDS[level];
    return `<span class="count t-${level}"><i></i>${counts[level]} ${counts[level] === 1 ? words[0] : words[1]}</span>`;
  }).join("");
  const stale = S.factsError
    ? card({level: "warn", title: "The board could not be read again", text: S.factsError, fix: "What follows is the last reading."})
    : "";
  const outline = ((facts.board || {}).outline || {}).detail || "";
  body.innerHTML = `<div class="health-grid with-pic" id="health-grid">
      <div><div class="chips">${factChips(facts)}</div><div class="cards">${stale}${items.map(item => card(item, facts, levelOf(item.level) === "info" || levelOf(item.level) === "ok")).join("")}</div></div>
      <figure id="now-fig" class="loading">
        <figcaption><b>The board as saved</b><span>${esc(outline)}</span></figcaption>
        <div class="layer-box">${layerChooser()}</div>
        <div class="canvas" id="now-pic" data-act="view" data-title="The board as saved" data-kind="board" data-wait="drawing the board ..."></div>
        <div class="why"></div>
      </figure>
    </div>`;
  const wanted = S.factsStamp;
  svgText(`/api/board.svg?v=${wanted}`).then(found => {
    const figure = $("#now-fig");
    if (!figure || wanted !== S.factsStamp) {
      return;
    }
    figure.classList.remove("loading");
    if (found.error) {
      figure.classList.add("missing");
      figure.querySelector(".why").textContent = `The board could not be drawn: ${found.error}. Save the board in KiCad and press Refresh; `
        + "the health check above does not need the picture.";
      return;
    }
    placeSvg($("#now-pic"), found.text, "board");
  });
}

async function loadFacts(refresh) {
  if (S.factsLoading) {
    return;
  }
  S.factsLoading = true;
  if (refresh) {
    S.estimates = {};
    S.values = {};
    S.pages = null;
    S.svgs = {};
  }
  renderHeader();
  renderHealth();
  updateStart();
  try {
    const facts = await api(refresh ? "/api/facts?refresh=1" : "/api/facts");
    if (facts && !facts.error && Array.isArray(facts.items)) {
      S.facts = facts;
      S.factsError = "";
      adoptFacts(facts);
    } else {
      S.factsError = (facts && facts.error) || "the answer holds no facts";
    }
  } catch (error) {
    S.factsError = "no answer from the server";
  }
  S.factsStamp = Date.now();
  S.factsLoading = false;
  renderAll();
  document.dispatchEvent(new CustomEvent("pcbx:facts", {detail: S.facts}));
  loadEstimate(S.ui.command);
  if (refresh) {
    loadPages();
    if (S.valuesOpen) {
      loadValues(S.ui.command);
    }
  }
}

function adoptFacts(facts) {
  const ui = S.ui;
  const suggest = facts.suggest || {};
  if (!ui.width && suggest.size && suggest.size.width_mm) {
    ui.width = Number(suggest.size.width_mm);
    ui.height = Number(suggest.size.height_mm);
  }
  if (!ui.againTouched && suggest.place_again) {
    ui.againMode = suggest.place_again.default === "parts" ? "parts" : "all";
  }
  if (!ui.outlineTouched) {
    ui.outline = (facts.items || []).some(item => item.action === "outline" && item.level === "stop");
  }
  if (!suggest.place_again || !suggest.place_again.offer) {
    ui.again = false;
  }
}

/* the time limit preselected for this board and command, with its reason, and the time such a board takes */
async function loadEstimate(command) {
  if (!TIMED.has(command) || S.estimates[command]) {
    return;
  }
  S.estimates[command] = {loading: true};
  let answer;
  try {
    answer = await api(`/api/estimate?command=${enc(command)}`);
  } catch (error) {
    answer = {error: "no answer from the server"};
  }
  S.estimates[command] = answer && !answer.error ? answer : {error: (answer && answer.error) || "no answer"};
  const estimate = S.estimates[command];
  if (!estimate.error && !S.ui.limitTouched && command === S.ui.command) {
    S.ui.limit = estimate.time_limit_s ? Number(estimate.time_limit_s) : 0;
  }
  S.keys.actions = "";
  S.keys.result = "";
  renderActions();
  renderResult();
  tickClock();
}

function limitChoices() {
  const estimate = S.estimates[S.ui.command] || {};
  if (Array.isArray(estimate.limits) && estimate.limits.length) {
    return estimate.limits.map(entry => [Number(entry.seconds) || 0, capital(entry.label || limitWord(entry.seconds))]);
  }
  return LIMITS;
}

async function loadPages() {
  try {
    const answer = await api("/api/schematic/pages");
    S.pages = Array.isArray(answer) ? answer : [];
  } catch (error) {
    S.pages = [];
  }
  S.keys.result = "";
  renderResult();
}

/* ---------------------------------------------------------------------------------------------- actions */
/* ROUND UI-3 (C-933): the Run tab's form, as a KiCad dialog lays one out - labels on the left, a drop-down or a tick box
   on the right, the reason in a short line under it; Start at the bottom. The toolbar's drop-downs say the same. */
function formRow(label, control, hint) {
  return `<div class="k-label">${esc(label)}</div><div class="k-control">${control}${hint ? `<div class="k-hint">${hint}</div>` : ""}</div>`;
}

function renderActions() {
  const ui = S.ui;
  const facts = S.facts || {};
  const suggest = facts.suggest || {};
  const again = suggest.place_again || {};
  const size = suggest.size || {};
  const estimate = S.estimates[ui.command] || {};
  const key = JSON.stringify([ui.command, ui.limit, ui.again, ui.againMode, ui.outline, ui.input || "", S.factsStamp,
    estimate.why || estimate.error || ""]);
  if (!changed("actions", key)) {
    return;
  }
  const command = COMMANDS.find(entry => entry.id === ui.command) || COMMANDS[COMMANDS.length - 1];
  const placing = PLACING.has(command.id);
  const rows = [];
  rows.push(formRow("What to run", `<select id="run-command" data-act="tb-command" aria-label="What to run">${COMMANDS.map(entry =>
    `<option value="${entry.id}" ${entry.id === command.id ? "selected" : ""}>${esc(entry.label)}</option>`).join("")}</select>`,
  esc(command.help.replace(/\.$/, ""))));
  if (TIMED.has(command.id)) {
    const limits = limitChoices();
    if (!limits.some(([seconds]) => seconds === ui.limit)) {
      ui.limit = limits[0][0];
    }
    rows.push(formRow("Time limit", `<select id="run-limit" data-act="tb-limit" aria-label="Time limit">${limits.map(([seconds, word]) =>
      `<option value="${seconds}" ${seconds === ui.limit ? "selected" : ""}>${esc(word)}</option>`).join("")}</select>`,
    esc(String(estimate.why || "pcbx plans its stages to end within this time").replace(/\.$/, ""))));
  }
  if (placing && again.offer) {
    const choices = Array.isArray(again.choices) ? again.choices : [];
    const options = choices.length
      ? choices.map(choice => `<label class="tick sub ${ui.again ? "" : "off"}"><input type="radio" name="again-mode" data-act="again-mode"
          value="${esc(choice.mode)}" ${ui.againMode === choice.mode ? "checked" : ""} ${ui.again ? "" : "disabled"}>
          <span>${esc(choice.label)} <span class="hint">- ${esc(choice.text || plural(Number(choice.count) || 0, "part"))}</span></span></label>`).join("")
      : `<label class="tick sub ${ui.again ? "" : "off"}"><input type="checkbox" data-act="again-all" ${ui.againMode === "all" ? "checked" : ""}
          ${ui.again ? "" : "disabled"}><span>Connectors, switches and edge parts too <span class="hint">(a locked part always keeps its place)</span></span></label>`;
    rows.push(formRow("Parts", `<label class="tick"><input type="checkbox" data-act="again" ${ui.again ? "checked" : ""}>
        <span>Place all parts again</span></label>${ui.again ? options : ""}`,
    esc(`In a copy, the parts are lifted off the board and placed anew${again.why ? `: ${String(again.why).replace(/\.$/, "")}` : ""}`)));
  }
  if (placing) {
    rows.push(formRow("Outline", `<label class="tick"><input type="checkbox" data-act="outline-on" ${ui.outline ? "checked" : ""}>
        <span>Draw a new outline</span></label>
      <span class="dims ${ui.outline ? "" : "off"}">
        <input type="number" min="5" max="2000" step="0.5" data-input="width" value="${esc(ui.width || "")}" aria-label="width in mm"
          ${ui.outline ? "" : "disabled"}> ×
        <input type="number" min="5" max="2000" step="0.5" data-input="height" value="${esc(ui.height || "")}" aria-label="height in mm"
          ${ui.outline ? "" : "disabled"}> mm</span>`,
    esc(size.width_mm ? `A rectangle on the copy; suggested ${size.width_mm} × ${size.height_mm} mm${size.why ? `: ${String(size.why).replace(/\.$/, "")}` : ""}`
      : "A rectangle of this size, on the copy")));
  }
  if (ui.input) {
    rows.push(formRow("Works on", `<div class="copy-note">${icon("info")}<span>pcbx's copy with `
      + `${esc(refList(ui.inputRefs || [], 6) || "your fixes")} added - your board is not touched</span>`
      + '<button data-act="input-clear">Use My Board as It Is</button></div>', ""));
  }
  $("#actions-body").innerHTML = `<div class="k-form run-form">${rows.join("")}</div>`
    + '<div class="start-row"><button class="primary" id="start" data-act="start">Start</button><span class="note hint" id="start-note"></span></div>';
  updateStart();
}

function updateStart() {
  const button = $("#start");
  const note = $("#start-note");
  if (!button || !note) {
    return;
  }
  const ui = S.ui;
  const facts = S.facts;
  const running = runningRun();
  const placing = PLACING.has(ui.command);
  const preparing = placing && (ui.again || ui.outline);
  const stops = facts ? (facts.items || []).filter(item => item.level === "stop") : [];
  const parts = (facts && facts.parts) || {};
  const offer = facts && ((facts.suggest || {}).place_again || {}).offer;
  const sizeOk = ui.width >= 5 && ui.height >= 5 && ui.width <= 2000 && ui.height <= 2000;
  let text = "";
  let tone = "";
  let blocked = false;
  if (S.starting) {
    blocked = true;
    text = preparing ? "pcbx makes the copy of the project first ..." : "starting ...";
  } else if (running) {
    blocked = true;
    text = `${commandLabel(running.command)} is running: wait for it, or stop it.`;
  } else if (!facts && S.factsLoading) {
    blocked = true;
    text = "Reading the board ...";
  } else if (facts && facts.can_run === false) {
    blocked = true;
    tone = "t-stop";
    text = `Not yet: ${stops.length ? stops[0].title : "see the red card above"}.`;
  } else if (placing && ui.outline && !sizeOk) {
    blocked = true;
    tone = "t-stop";
    text = "Give the outline a width and a height of at least 5 mm.";
  } else if (S.startError) {
    tone = "t-stop";
    text = S.startError;
  } else if (placing && !ui.again && offer && Array.isArray(parts.to_place) && !parts.to_place.length) {
    tone = "t-warn";
    text = "Nothing to place as the board stands: tick 'Place all parts again', or the run only routes.";
  } else if (stops.length) {
    tone = "t-warn";
    text = "It runs, but read the red card above first.";
  } else {
    text = "The result is a copy in pcbx_out beside the board: your board is never written.";
  }
  button.disabled = blocked;
  button.textContent = S.starting ? (preparing ? "Preparing ..." : "Starting ...") : "Start";
  note.className = `note hint ${tone}`;
  note.textContent = text;
  stripSoon();
}

async function startRun() {
  const ui = S.ui;
  const placing = PLACING.has(ui.command);
  const offer = ((S.facts && S.facts.suggest) || {}).place_again || {};
  const body = {
    command: ui.command,
    time_limit: TIMED.has(ui.command) && ui.limit ? ui.limit : null,
    place_again: placing && ui.again && offer.offer ? ui.againMode : "no",
    outline: placing && ui.outline ? {width: ui.width, height: ui.height} : null,
    ...(ui.input ? {input: ui.input} : {}),
  };
  S.starting = true;
  S.startError = "";
  updateStart();
  let answer;
  try {
    answer = await api("/api/start", body);
  } catch (error) {
    answer = {error: "no answer from the server"};
  }
  S.starting = false;
  if (answer.error || !answer.name) {
    S.startError = `Could not start: ${answer.error || "the server named no run"}`;
    updateStart();
    return;
  }
  S.pinned = "";
  await pollNow();
  reveal("#progress");
}

/* ---------------------------------------------------------------------------------------------- progress */
function blockProgress(lines) {
  let names = [];
  const states = {};
  for (const raw of lines) {
    const found = String(raw).match(LOG_LINE);
    const text = found ? found[3] : String(raw);
    const order = text.match(/^place: \d+ blocks in this order: ([^;]+)/);
    if (order) {
      names = order[1].split(",").map(name => name.trim()).filter(Boolean);
    }
    const lock = text.match(/^([^\s:]+): (LOCKED|NOT LOCKED|not locked|taken back for good)/);
    if (lock) {
      states[lock[1]] = lock[2] === "LOCKED" ? "done" : "bad";
    }
  }
  return {names, states, current: names.find(name => !states[name]) || ""};
}

/* a group's id from the log in a user's words: U1_unknown -> "Group around U1", P2_conn -> "Group around P2 (connector)" */
function groupName(id) {
  const found = String(id || "").match(/^([A-Z]{1,4}\d{1,5}[A-Za-z]?)_([a-z_]+)$/);
  if (!found) {
    return String(id || "");
  }
  const kinds = {conn: "connector", connector: "connector", mcu: "microcontroller", power: "power", regulator: "regulator",
    crystal: "crystal", usb: "USB"};
  return `Group around ${found[1]}${kinds[found[2]] ? ` (${kinds[found[2]]})` : ""}`;
}

function noticeOf(entry) {
  if (typeof entry === "string") {
    return {level: "info", text: entry};
  }
  return {level: levelOf((entry && entry.level) || "info"), text: String((entry && (entry.text || entry.title)) || "")};
}

/* ROUND UI-2 (C-924): the run card - its stages, the work done, the time with an estimate that updates, what a person
   should know as plain lines (newest first), and what Stop and the time limit are doing */
function renderProgress() {
  const section = $("#progress");
  const run = runningRun();
  $("#actions").hidden = Boolean(run);            // while a run runs, its card takes the form's place
  if (!run) {
    section.hidden = true;
    section.dataset.run = "";
    return;
  }
  section.hidden = false;
  if (section.dataset.run !== run.name) {
    section.dataset.run = run.name;
    S.logHtml = null;
    S.eta = {};
    section.innerHTML = `
      <div class="run-card" data-said>
        <div class="run-head"><span class="k-spin"></span><b id="p-title"></b><span class="h-meta" id="p-meta"></span>
          <span class="spacer"></span><button data-act="stop" id="p-stop">Stop</button></div>
        <ol class="stages" id="p-stages" aria-label="Stages of the run"></ol>
        <div class="prog-line"><div class="bar live"><i id="p-bar"></i></div><span class="pct" id="p-pct"></span></div>
        <div class="prog-numbers">
          <span id="p-work"></span>
          <span>Time <b id="p-elapsed"></b> <span id="p-limit"></span></span>
          <span id="p-eta"></span>
        </div>
        <div class="said" id="p-limit-said" hidden></div>
        <div class="said" hidden></div>
        <ul class="notices" id="p-notices"></ul>
        <div class="bchips" id="p-chips"></div>
        <div class="run-more"><button data-act="goto-log">Show the Log</button></div>
      </div>`;
    loadEstimate(run.command);
    refreshLive();
    setTimeout(() => reveal("#progress"), 50);
  }
  const progress = run.progress || {};
  const detail = S.details[run.name] || {};
  const percent = Math.max(0, Math.min(100, Number(progress.percent) || 0));
  const stopping = Boolean(progress.stopping) || S.stopping === run.name;
  $("#p-title").textContent = stopping ? `Stopping ${commandLabel(run.command).toLowerCase()} ...` : `${commandLabel(run.command)} is running`;
  $("#p-meta").textContent = `started ${when(run.started)}${run.time_limit ? ` · limit ${limitWord(run.time_limit)}` : " · no limit"}`;
  $("#p-bar").style.width = `${Math.max(2, percent)}%`;
  $("#p-pct").textContent = `${Math.round(percent)} %`;
  const stages = Array.isArray(progress.stages) ? progress.stages : [];
  $("#p-stages").innerHTML = stages.map(stage => {
    const state = ["done", "now", "todo"].includes(stage.state) ? stage.state : "todo";
    const mark = state === "done" ? icon("ok") : (state === "now" ? '<span class="spinner"></span>' : '<span class="dot"></span>');
    const word = state === "done" ? "done" : (state === "now" ? "now" : "to come");
    return `<li class="st-${state}" title="${word}">${mark}<span>${esc(stage.name)}</span><span class="sr">(${word})</span></li>`;
  }).join("");
  const blocks = blockProgress(detail.log || []);
  const groupsTotal = Number(progress.blocks_total) || blocks.names.length;
  const groupsDone = Math.min(groupsTotal, Number(progress.blocks_done) || Object.keys(blocks.states).length);
  const work = [];
  if (groupsTotal) {
    work.push(`Groups placed <b>${groupsDone} of ${groupsTotal}</b>`);
  }
  if (Number(progress.nets_total)) {
    work.push(`Signals routed <b>${Math.min(Number(progress.nets_done) || 0, Number(progress.nets_total))} of ${progress.nets_total}</b>`);
  }
  if (!work.length) {
    work.push(`Stage <b>${esc(progress.stage || "starting")}</b>`);
  }
  $("#p-work").innerHTML = work.join(" &nbsp;·&nbsp; ");
  if (progress.eta_s !== null && progress.eta_s !== undefined) {
    S.eta = {seconds: Number(progress.eta_s), at: Date.now(), run: run.name};
  }
  const notices = (Array.isArray(progress.notices) ? progress.notices : []).map(noticeOf).filter(entry => entry.text);
  const shown = notices.slice(0, 3);
  const more = notices.slice(3);
  const line = entry => `<li class="t-${entry.level}">${icon(entry.level)}<span>${esc(entry.text)}</span></li>`;
  $("#p-notices").innerHTML = shown.map(line).join("") + (more.length
    ? `<li class="more-line"><details class="r-all"><summary>Show ${more.length} more</summary><ul class="notices">${more.map(line).join("")}</ul></details></li>` : "");
  const chips = blocks.names.length && blocks.names.length <= 12 ? blocks.names.map(name => {
    const state = blocks.states[name] || (progress.stage === "Placing parts" && name === blocks.current ? "now" : "");
    const mark = state === "done" ? icon("ok") : (state === "bad" ? icon("warn") : "");
    const word = state === "done" ? "placed and routed" : (state === "bad" ? "not proven" : (state === "now" ? "now" : "to come"));
    return `<span class="bchip ${state} ${state === "done" ? "t-ok" : (state === "bad" ? "t-warn" : "")}" title="${word}">${mark}${esc(groupName(name))}</span>`;
  }).join("") : "";
  $("#p-chips").innerHTML = chips;
  const stopButton = $("#p-stop");
  if (stopping && stopButton && S.stopArmed !== run.name) {
    stopButton.disabled = true;
    stopButton.textContent = "Stopping ...";
  }
  tickClock();
}

/* the time: elapsed, of the limit, the estimate counting down between two answers, and what happens at the limit */
function tickClock() {
  const run = runningRun();
  const elapsedNode = $("#p-elapsed");
  if (!run || !elapsedNode) {
    return;
  }
  const started = Number(run.started);
  const elapsed = started ? Math.max(Number(run.seconds) || 0, Date.now() / 1000 - started) : Number(run.seconds) || 0;
  const limit = Number(run.time_limit) || 0;
  const grace = limit ? Math.max(30, 0.1 * limit) : 0;
  elapsedNode.textContent = clock(elapsed);
  $("#p-limit").textContent = limit ? `of ${clock(limit)}` : "(no limit)";
  const eta = S.eta && S.eta.run === run.name ? Math.max(0, S.eta.seconds - (Date.now() - S.eta.at) / 1000) : null;
  const etaNode = $("#p-eta");
  if (limit && elapsed > limit) {
    etaNode.textContent = "";
  } else if (eta !== null) {
    etaNode.textContent = eta < 60 ? "less than a minute left" : `about ${duration(60 * Math.round(eta / 60))} left`;
  } else {
    etaNode.textContent = elapsed < 15 ? "working out the time left ..." : "";
  }
  const said = $("#p-limit-said");
  let message = "";
  let tone = "warn";
  if ((run.progress || {}).stopping || S.stopping === run.name) {
    message = "Stopping: pcbx ends the run and everything it started within a few seconds; the result shows what was done so far.";
    tone = "info";
  } else if (limit && elapsed > limit + grace) {
    message = "The time limit is over: the run is being ended now. The result shows what was done so far.";
    tone = "stop";
  } else if (limit && elapsed > limit) {
    message = `The time limit is reached: pcbx finishes the step it is on and writes what it has (at most ${duration(grace)} more).`;
  }
  said.hidden = !message;
  if (message && said.dataset.text !== message) {
    said.dataset.text = message;
    said.className = `said t-${tone}`;
    said.innerHTML = `${icon(tone)}<span>${esc(message)}</span>`;
  }
}

/* ROUND UI-3 (C-933): the Run tab is a split - the form (or the running run's card) on the left, the board on the
   right: as saved in KiCad before a run, the board as the run has it now while it runs (asked again every 3 s) */
const RUNTAB = {split: null, view: null, url: ""};

function runFrame() {
  if (RUNTAB.split) {
    return;
  }
  const page = $("#tab-run");
  const progress = $("#progress");
  const actions = $("#actions");
  RUNTAB.split = pcbx.ui.split(page, {ratio: 0.5, key: "run"});
  RUNTAB.split.left.classList.add("run-left");
  RUNTAB.split.right.classList.add("run-right");
  RUNTAB.split.left.append(progress, actions);
  RUNTAB.split.right.innerHTML = '<div class="r-pic-head"><b id="run-pic-title">Board as Saved</b><span class="h-meta" id="run-pic-meta"></span></div>'
    + '<div class="r-pic" id="run-pic"></div>';
}

function runPicture(force) {
  if (!RUNTAB.split) {
    return;
  }
  const running = runningRun();
  const url = running ? `/api/board.svg?run=${enc(running.name)}&which=live` : `/api/board.svg?v=${S.factsStamp}`;
  $("#run-pic-title").textContent = running ? "The Board Now" : "Board as Saved";
  if (!running) {
    $("#run-pic-meta").textContent = "your board as saved in KiCad: what a run starts from";
  }
  if (url === RUNTAB.url && !force) {
    return;
  }
  RUNTAB.url = url;
  const holder = $("#run-pic");
  if (!pcbx.ui.picture) {
    holder.className = "r-pic canvas";
    svgText(url).then(found => {
      if (RUNTAB.url === url && !found.error) {
        placeSvg(holder, found.text, "board");
      }
    });
    return;
  }
  const missing = error => (runningRun()
    ? `The board of the run is not there yet: ${error}. The card on the left still runs; the Result shows the board when the run ends`
    : `The board could not be drawn: ${error}. Save the board in KiCad and press Refresh`);
  if (!RUNTAB.view) {
    RUNTAB.view = pcbx.ui.picture(holder, url, {kind: "board", wait: "Drawing the board ...", missing});
  } else {
    RUNTAB.view.load(url);
  }
}

let liveBusy = false;
async function refreshLive() {
  const run = runningRun();
  if (!run || liveBusy || document.hidden || !RUNTAB.split || (pcbx.current && pcbx.current() !== "run")) {
    return;
  }
  liveBusy = true;
  try {
    const url = `/api/board.svg?run=${enc(run.name)}&which=live`;
    if (!RUNTAB.view || !RUNTAB.view.load) {
      runPicture(true);
    } else {
      RUNTAB.url = url;
      $("#run-pic-title").textContent = "The Board Now";
      await RUNTAB.view.load(url);
    }
    const now = new Date();
    $("#run-pic-meta").textContent = `as of ${two(now.getHours())}:${two(now.getMinutes())}:${two(now.getSeconds())}`;
  } catch (error) {
    /* the next round draws it */
  } finally {
    liveBusy = false;
  }
}

async function stopRun(button) {
  const run = runningRun();
  if (!run) {
    return;
  }
  if (S.stopArmed !== run.name) {
    S.stopArmed = run.name;
    button.textContent = "Stop now?";
    button.classList.add("danger");
    setTimeout(() => {
      if (S.stopArmed === run.name) {
        S.stopArmed = "";
        button.textContent = "Stop";
        button.classList.remove("danger");
      }
    }, 3000);
    return;
  }
  S.stopArmed = "";
  button.disabled = true;
  button.textContent = "Stopping ...";
  button.classList.remove("danger");
  let answer;
  try {
    answer = await api("/api/stop", {name: run.name});
  } catch (error) {
    answer = {error: "no answer from the server"};
  }
  if (answer.error || answer.stopped === false) {
    button.disabled = false;
    button.textContent = "Stop";
    say(answer.error ? `Could not stop it: ${answer.error}` : "This run was not started from this window: it cannot be stopped here.",
      "stop", button);
    return;
  }
  S.stopping = run.name;
  say(answer.message || "Stopping: pcbx ends the run within a few seconds and keeps what it did so far.", "info", button);
  tickClock();
  pollNow();
}

/* ---------------------------------------------------------------------------------------------- result */
/*
 * ROUND UI-2 (C-921): ONE verdict at the top of the Result - the server's result.verdict (runs.py) when it has one, else
 * read from the run here (a check, a rules run, a run that left no result). Green only when everything asked is done AND
 * checked; amber: done, with things to check; red: not done, failed, stopped. Never colour alone: every state shows its
 * icon and its word. Every problem says what to do and, where the page can, carries the button that does it.
 */
const VERDICT_LOOK = {
  ready: {tone: "ok", icon: "ok", word: "Ready"},
  check: {tone: "warn", icon: "warn", word: "Check"},
  not_ready: {tone: "stop", icon: "stop", word: "Not ready"},
  failed: {tone: "stop", icon: "stop", word: "Failed"},
  stopped: {tone: "stop", icon: "stopped", word: "Stopped"},
};
const REASON_WORDS = {stop: "To fix", warn: "To check", info: "Note"};
const REASON_ORDER = {stop: 0, warn: 1, info: 2};
const LEADING_REF = /^([A-Z]{1,4}\d{1,5}[A-Za-z]?):\s+/;
const ANY_REF = /\b[A-Z]{1,4}\d{1,5}[A-Za-z]?\b/g;

function bare(text) {
  return String(text || "").replace(/[.\s]+$/, "").trim().toLowerCase();
}

function refList(refs, most) {
  const list = [...new Set((refs || []).map(String))];
  const limit = Math.max(3, most || 8);
  return list.length > limit ? `${list.slice(0, limit - 1).join(", ")} and ${list.length - limit + 1} more` : list.join(", ");
}

function verdictOf(run, detail) {
  const given = ((detail || {}).result || {}).verdict;
  return withFab(run, given && VERDICT_LOOK[given.level] ? given : fallbackVerdict(run, detail || {}));
}

/* the fab check's problems the verdict does not name yet join it: a green "Ready" above an amber "Ready for the fab?"
   would disagree (rule 1) */
function withFab(run, verdict) {
  const fab = S.fab[run.name];
  if (!fab || fab.loading || fab.error || verdict.level !== "ready") {
    return verdict;
  }
  const said = (verdict.reasons || []).map(reason => bare(reason.text)).filter(Boolean);
  const extra = (fab.problems || []).filter(problem => problem && (problem.level === "warn" || problem.level === "stop"))
    .filter(problem => {
      const mine = bare(fabWords(problem));
      return mine && !said.some(other => other === mine || other.startsWith(mine) || mine.startsWith(other));
    });
  if (!extra.length) {
    return verdict;
  }
  const reasons = [...(verdict.reasons || []), ...extra.map(problem => {
    const refs = onBoard(run, problem.refs || []);
    let action = problem.action && problem.action.label ? problem.action : null;
    if (!action && refs.length) {
      action = {label: "Show on board", kind: "show", args: {refs}};
    }
    return {level: "warn", text: fabWords(problem), fix: problem.fix || "", action, count: 1, fromFab: true};
  })];
  return {...verdict, level: "check", title: "", reasons};       // the run did what was asked: things to check, not red
}

function nextLimit(seconds) {
  const current = Number(seconds) || 0;
  const steps = LIMITS.map(([value]) => value).filter(Boolean);
  return steps.find(step => step > current * 1.2) || Math.max(current * 2, steps[steps.length - 1]);
}

function rerunStep(run) {
  if (!TIMED.has(run.command)) {
    return {label: `Run ${commandLabel(run.command).toLowerCase()} again`, kind: "rerun", command: run.command, time_limit: null};
  }
  const limit = nextLimit(run.time_limit || run.seconds);
  return {label: `Run again with ${limitWord(limit)}`, kind: "rerun", command: run.command, time_limit: limit};
}

/* the verdict of a run the server judged not: a check (check.json), a rules run, a run that ended without a result */
function fallbackVerdict(run, detail) {
  const details = [];
  if (run.exit_code !== null && run.exit_code !== undefined) {
    details.push(`exit code ${run.exit_code}`);
  }
  const lastLine = (detail.log || []).slice(-1)[0] || (run.progress || {}).last || "";
  if (run.state === "failed" || run.state === "unknown") {
    if (lastLine) {
      details.push(`its last line: ${lastLine}`);
    }
    return {
      level: "failed",
      title: run.state === "unknown" ? "The run ended without a result: its process is gone."
        : "The run ended with an error before it had a result.",
      reasons: [{level: "stop", text: "", fix: "Run it again. If it happens again, press Copy report for AI and paste the text "
        + "into your AI chat.", action: null}],
      next: rerunStep(run),
      details,
    };
  }
  if (run.state === "stopped") {
    if (lastLine) {
      details.push(`its last line: ${lastLine}`);
    }
    return {
      level: "stopped",
      title: run.stopped_by === "time limit" ? "Stopped at the time limit. Below is what was done so far."
        : "Stopped by you. Below is what was done so far.",
      reasons: [],
      next: rerunStep(run),
      details,
    };
  }
  const check = detail.check;
  if (run.command === "rules") {
    return {level: "ready", word: "Done", title: "Done: the rules of every connection are worked out, on a copy of your board.",
      reasons: [], next: null, details};
  }
  if (run.command !== "check" || !check) {
    return {level: "check", word: "Done", title: "Done, but this run left no result to judge it by: look at the pictures and the log below.",
      reasons: [], next: null, details};
  }
  const reasons = [];
  const kicad = check.kicad || {};
  const errors = Number(kicad.errors) || 0;
  const unconnected = Number(kicad.unconnected) || 0;
  const parity = Number(kicad.parity) || 0;
  const totals = check.totals || {};
  if (kicad.errors === undefined || kicad.errors === null) {
    reasons.push({level: "warn", text: "KiCad's design check did not run.", fix: "Check again; Details below say why.", action: null});
  }
  if (errors) {
    reasons.push({level: "stop", text: `KiCad's design check finds ${plural(errors, "error")}.`,
      fix: "Open the board in KiCad: Inspect > Design Rules Checker shows where they are.", action: null, count: errors});
  }
  if (unconnected) {
    reasons.push({level: "warn", text: `${plural(unconnected, "connection")} ${unconnected === 1 ? "is" : "are"} not routed yet.`,
      fix: "Let pcbx route them, or route them in KiCad.", action: {label: "Route them", kind: "command", args: {command: "route"}},
      count: unconnected});
  }
  if (parity) {
    reasons.push({level: "warn", text: `The board and the schematic differ in ${plural(parity, "place")}.`,
      fix: "In KiCad: Tools > Update PCB from Schematic (F8), save, and check again.", action: null, count: parity});
  }
  const failing = (Number(totals.items) || 0) - (Number(totals.passed) || 0);
  if (failing > 0) {
    reasons.push({level: "warn", text: `${failing} of ${totals.items} engineering checks found something.`,
      fix: "The Checks tab lists each one with what to do.",
      action: PANELS.some(panel => panel.id === "check") ? {label: "Show the checks", kind: "tool", args: {id: "check"}} : null,
      count: failing});
  }
  const stops = reasons.filter(reason => reason.level === "stop");
  const warns = reasons.filter(reason => reason.level === "warn");
  if (stops.length) {
    return {level: "not_ready", title: stops[0].text, reasons, next: null, details};
  }
  if (warns.length) {
    return {level: "check", title: "", reasons, next: null, details};
  }
  return {level: "ready", title: "KiCad's design check finds no errors and every connection is made.", reasons, next: null, details};
}

/* identical reasons collapse into ONE line with their count (rule 3): "U602, U503 and L301: no legal place was found ..." */
function reasonGroups(reasons) {
  const groups = new Map();
  for (const reason of reasons || []) {
    if (!reason || (!reason.text && !reason.fix)) {
      continue;
    }
    const level = REASON_ORDER[reason.level] === undefined ? "info" : reason.level;
    const text = String(reason.text || "");
    const lead = text.match(LEADING_REF);
    const rest = lead ? text.slice(lead[0].length) : "";
    const shape = lead ? `ref|${rest}` : `text|${text.replace(ANY_REF, "#").replace(/\d+(?:\.\d+)?/g, "#")}`;
    const key = [level, (reason.action || {}).kind || "", shape].join("|");
    if (!groups.has(key)) {
      groups.set(key, {level, members: [], refs: [], rest, lead: Boolean(lead)});
    }
    const group = groups.get(key);
    group.members.push(reason);
    if (lead) {
      group.refs.push(lead[1]);
    }
  }
  return [...groups.values()].sort((a, b) => REASON_ORDER[a.level] - REASON_ORDER[b.level]);
}

/* one button for a group: every part of it shown at once, or the first member's own action */
function groupAction(group) {
  const actions = group.members.map(member => member.action).filter(action => action && action.label);
  if (!actions.length) {
    return null;
  }
  if (actions.length === group.members.length && actions.every(action => action.kind === "show")) {
    const refs = onBoard(group.run || {}, actions.flatMap(action => ((action.args || {}).refs || []).map(String)));
    return refs.length ? {label: "Show on board", kind: "show", args: {refs: [...new Set(refs)]}} : null;
  }
  const first = actions[0];
  if (first.kind === "show") {
    const refs = onBoard(group.run || {}, (first.args || {}).refs || []);
    return refs.length ? {...first, args: {...(first.args || {}), refs}} : null;
  }
  return first;
}

function actionButton(action, runName, primary) {
  if (!action || !action.label) {
    return "";
  }
  return `<button class="${primary ? "primary" : ""}" data-act="do" data-name="${esc(runName)}" `
    + `data-action="${esc(JSON.stringify(action))}">${esc(action.label)}</button>`;
}

function detailsBox(lines, summary) {
  const list = (lines || []).map(line => (typeof line === "string" ? line : JSON.stringify(line))).filter(Boolean);
  return list.length ? `<details class="det"><summary>${esc(summary || "Details")}</summary><ul class="det-list">`
    + `${list.map(line => `<li>${esc(line)}</li>`).join("")}</ul></details>` : "";
}

/* the title under the word: the server's sentence without the word the pill already says ("Not ready: ...") */
function verdictTitle(verdict, warns) {
  const title = String(verdict.title || "");
  if (verdict.level === "check") {
    return warns ? "Done - look at these before you order." : (title.replace(/^done\s*[-:]\s*/i, "") ? capital(title) : "Done.");
  }
  if (verdict.level === "ready" || verdict.level === "not_ready") {
    return capital(title.replace(/^(not ready|ready)\s*:\s*/i, ""));
  }
  return title;
}

/* the refs of a list that are on the run's board: a part missing from the board cannot be shown on it */
function onBoard(run, refs) {
  const detail = S.details[run.name] || {};
  const missing = new Set((((detail.result || {}).missing_parts) || []).map(String));
  return (refs || []).map(String).filter(ref => !missing.has(ref));
}

function sameAction(one, other) {
  if (!one || !other) {
    return false;
  }
  return one.label === other.label || (one.kind === other.kind && one.kind !== "show"
    && JSON.stringify(one.args || {}) === JSON.stringify(other.args || {}));
}

function reasonHtml(group, title, runName, next) {
  const first = group.members[0];
  const count = group.members.length;
  const level = group.level;
  const echoed = count === 1 && first.text && (bare(title).includes(bare(first.text))
    || (first.short && bare(title).includes(bare(first.short))));
  const action = groupAction(group);
  const button = action && !sameAction(action, next) ? actionButton(action, runName) : "";
  const fix = first.fix ? `<div class="fix"><b>What to do:</b> ${esc(first.fix)}</div>` : "";
  const opens = /\bnot routed\b/.test(String(first.text || "")) && Number(first.count) > 1
    ? `<button data-act="reveal-open">Show the ${esc(first.count)}</button>` : "";
  if (echoed) {
    const why = bare(title).includes(bare(first.text)) ? "" : (String(first.text).match(/\(([^()]+)\)\.?$/) || [])[1] || "";
    if (!why && !fix && !button && !opens) {
      return "";
    }
    return `<li class="reason echo">${why ? `<div class="why-line">${esc(capital(why))}.</div>` : ""}${fix}`
      + `${button || opens ? `<div class="acts">${button}${opens}</div>` : ""}</li>`;
  }
  let line = String(first.text || "");
  if (count > 1 && group.lead) {
    line = `${refList(group.refs)}: ${group.rest}`;
  }
  const more = count > 1 && !group.lead ? ` <span class="hint">- and ${count - 1} more like it</span>` : "";
  const items = (Array.isArray(first.items) ? first.items : []).map(String).filter(item => item && !line.includes(item));
  const refsHere = new Set(onBoard(group.run || {}, items.filter(item => /^[A-Z]{1,4}\d{1,5}[A-Za-z]?$/.test(item))));
  const itemChip = item => (refsHere.has(item)
    ? `<button class="chip chip-btn" data-act="do" data-name="${esc(runName)}" title="Show ${esc(item)} on the board" `
      + `data-action="${esc(JSON.stringify({label: "Show on board", kind: "show", args: {refs: [item]}}))}">${esc(item)}</button>`
    : `<span class="chip">${esc(item)}</span>`);
  const itemLine = count === 1 && items.length && items.length <= 12 && !opens
    ? `<div class="r-items">${items.map(itemChip).join("")}</div>` : "";
  const all = count > 1 ? `<details class="r-all"><summary>Show the ${count}</summary><ul>`
    + `${group.members.map(member => `<li>${esc(member.text)}</li>`).join("")}</ul></details>` : "";
  return `<li class="reason t-${level}">${icon(level)}<div class="r-body"><div class="r-text"><b class="r-word">`
    + `${REASON_WORDS[level] || "Note"}</b> ${esc(line)}${more}</div>${itemLine}${fix}${all}</div>`
    + `${button || opens ? `<div class="acts">${button}${opens}</div>` : ""}</li>`;
}

/* the one step after this result: the server's `next`, else what this result asks for */
function nextStep(run, verdict, hasBoard) {
  const byYou = verdict.level === "stopped" && (run.stopped_by || ((S.details[run.name] || {}).result || {}).stopped_by) !== "time limit";
  if (byYou && TIMED.has(run.command)) {                      // you stopped it: the same limit again, not a longer one
    return {label: run.time_limit ? `Run again with ${limitWord(run.time_limit)}` : "Run again", kind: "rerun", command: run.command,
      time_limit: run.time_limit || null};
  }
  if (verdict.next && verdict.next.label) {
    const estimate = S.estimates[verdict.next.command] || {};
    const wanted = Number(estimate.time_limit_s) || 0;
    if (verdict.next.kind === "rerun" && wanted && Number(verdict.next.time_limit) && wanted > Number(verdict.next.time_limit)) {
      return {...verdict.next, time_limit: wanted, label: `Run again with ${limitWord(wanted)}`};   // the limit the Run panel preselects
    }
    return verdict.next;
  }
  if (!hasBoard || run.command === "check" || run.command === "rules") {
    return null;
  }
  if (verdict.level === "ready" && (run.command === "all" || run.command === "route")) {
    return {label: "Make order files", kind: "order"};
  }
  if (verdict.level === "ready" || verdict.level === "check") {
    return {label: "Open the result in KiCad", kind: "open", args: {what: "board"}};
  }
  return null;
}

function verdictHtml(run, verdict, next) {
  const look = VERDICT_LOOK[verdict.level] || VERDICT_LOOK.check;
  const warns = (verdict.reasons || []).filter(reason => reason.level === "warn").length;
  const word = verdict.word || (verdict.level === "check" && warns ? `Check ${plural(warns, "thing")}` : look.word);
  const title = verdictTitle(verdict, warns);
  const lines = reasonGroups(verdict.reasons).map(group => reasonHtml(Object.assign(group, {run}), title, run.name, next)).filter(Boolean);
  const echoes = lines.filter(line => line.startsWith('<li class="reason echo">'));
  const others = lines.filter(line => !line.startsWith('<li class="reason echo">'));
  const shown = others.slice(0, 5);
  const hidden = others.slice(5);
  return `<div class="verdict t-${look.tone}" id="r-verdict" data-said>
      <div class="v-head"><span class="v-pill">${icon(look.icon)}<b>${esc(word)}</b></span>`
    + `${title ? `<span class="big">${esc(title)}</span>` : ""}</div>
      ${echoes.length ? `<ul class="reasons echoes">${echoes.join("")}</ul>` : ""}
      ${shown.length ? `<ul class="reasons">${shown.join("")}</ul>` : ""}
      ${hidden.length ? `<details class="r-more"><summary>Show ${hidden.length} more</summary><ul class="reasons">${hidden.join("")}</ul></details>` : ""}
      ${next ? `<div class="next-row">${actionButton(next, run.name, true)}</div>` : ""}
      <div class="said" hidden></div>
    </div>`;
}

function runSeconds(run, detail) {
  return Number(run.seconds) || Number(((detail || {}).check || {}).seconds) || Number(((detail || {}).run || {}).seconds) || 0;
}

/* a tile: its number, and - when it has a colour - an icon and a word beside it (never colour alone) */
function tile(label, value, sub, tone, word) {
  const words = {ok: "Fine", warn: "To check", stop: "To fix"};
  const said = word || (tone && words[tone]) || "";
  if (TILE_SINK) {                             // the Result tab's summary row takes the numbers, not the tiles
    TILE_SINK.push({label, value, sub, tone, word: said});
    return "";
  }
  const state = said ? `<div class="state">${icon(tone || "info")}<span>${esc(said)}</span></div>` : "";
  return `<div class="tile ${tone ? `t-${tone}` : ""}"><div class="lab">${esc(label)}</div><div class="num">${value}</div>${state}`
    + `${sub ? `<div class="sub">${esc(sub)}</div>` : ""}</div>`;
}

function tiles(run, detail) {
  if (run.command === "check" && detail.check) {
    return checkTiles(run, detail.check);
  }
  if (run.command === "rules") {
    return rulesTiles(run, S.extras[run.name] || {});
  }
  if (detail.result && (detail.result.connections_total !== undefined || detail.result.placed !== undefined)) {
    return resultTiles(run, detail.result);
  }
  const progress = run.progress || {};
  const list = [];
  if (progress.parts_total) {
    list.push(tile("Parts placed", `${esc(Math.min(progress.parts_placed || 0, progress.parts_total))}<small> of ${esc(progress.parts_total)}</small>`,
      "when it ended", progress.parts_placed >= progress.parts_total ? "ok" : "stop",
      progress.parts_placed >= progress.parts_total ? "All placed" : `${progress.parts_total - (progress.parts_placed || 0)} not placed`));
  }
  if (progress.blocks_total) {
    list.push(tile("Groups done", `${esc(Math.min(progress.blocks_done || 0, progress.blocks_total))}<small> of ${esc(progress.blocks_total)}</small>`,
      "placed and routed when it ended"));
  }
  if (progress.stage && !/^(finished|starting)$/i.test(progress.stage)) {
    list.push(tile("Stage", esc(progress.stage), "where it was when it ended"));
  }
  const stoppedBy = run.stopped_by || (run.state === "stopped" ? "user" : "");
  list.push(tile("Time", esc(duration(run.seconds)), run.time_limit ? `limit ${limitWord(run.time_limit)}` : "",
    stoppedBy ? "stop" : "", stoppedBy === "time limit" ? "Stopped at the limit" : (stoppedBy ? "Stopped by you" : "")));
  return list.join("");
}

/* the tiles from /api/run's `result`: the same totals as the verdict (missing parts counted, nothing negative) */
function resultTiles(run, result) {
  const list = [];
  const has = value => value !== undefined && value !== null && value !== "";
  const count = value => Math.max(0, Math.round(Number(value) || 0));
  const routing = run.command === "route";
  const missing = Array.isArray(result.missing_parts) ? result.missing_parts.map(String) : [];
  if (!routing && has(result.to_place) && (count(result.to_place) || missing.length)) {
    const asked = count(result.to_place);
    const placed = Math.min(count(result.placed), asked);
    const total = asked + missing.length;
    const left = asked - placed;
    const over = result.over_a_limit || [];
    let tone = "ok";
    let word = "All placed";
    if (missing.length) {
      tone = "stop";
      word = `${refList(missing, 4)} missing${left ? `, ${left} more not placed` : ""}`;
    } else if (left) {
      tone = "stop";
      word = `${left} not placed`;
    }
    const sub = missing.length ? "in the schematic, not on the board" : (over.length ? `outside your placement rules: ${refList(over, 6)}` : "");
    list.push(tile("Parts placed", `${placed}<small> of ${total}</small>`, sub, tone, word));
  }
  if (has(result.connections_total)) {
    const total = count(result.connections_total);
    const open = Math.min(count(result.connections_open), total);
    const routed = has(result.connections_routed) ? Math.min(count(result.connections_routed), total) : total - open;
    list.push(tile("Connections routed", `${routed}<small> of ${total}</small>`, "", open ? "stop" : "ok",
      open ? `${open} not routed` : "All routed"));
  }
  if (has(result.drc_errors)) {
    const errors = count(result.drc_errors);
    const before = has(result.drc_errors_before) ? count(result.drc_errors_before) : null;
    let tone = "ok";
    let word = "No errors";
    if (errors && before !== null && errors <= before) {
      tone = "warn";
      word = errors === 1 ? "It was there before" : `All ${errors} were there before`;
    } else if (errors) {
      tone = "stop";
      word = before ? `${errors - before} new` : (errors === 1 ? "To fix" : `${errors} to fix`);
    }
    list.push(tile("KiCad's design check", `${errors}<small> ${errors === 1 ? "error" : "errors"}</small>`, "", tone, word));
  }
  if (has(result.tracks)) {
    const tracks = count(result.tracks);
    const vias = count(result.vias);
    const byZones = !tracks && has(result.connections_total) && count(result.connections_total) > count(result.connections_open)
      && run.command !== "place";
    list.push(tile("New copper", `${tracks}<small> ${tracks === 1 ? "track" : "tracks"}</small>`,
      byZones ? `${plural(vias, "via")} - the routed connections are made by zones or by pads that touch` : plural(vias, "via")));
  }
  const seconds = Number(result.seconds ?? run.seconds) || Number(run.seconds) || 0;
  const limit = Number(run.time_limit || result.time_limit) || 0;
  const stoppedBy = result.stopped_by || run.stopped_by || (run.state === "stopped" ? "user" : "");
  let tone = "";
  let word = "";
  if (stoppedBy === "time limit") {
    tone = "stop";
    word = "Stopped at the limit";
  } else if (stoppedBy) {
    tone = "stop";
    word = "Stopped by you";
  } else if (limit && seconds > limit * 1.1) {
    tone = "warn";
    word = "Took longer than its limit";
  }
  list.push(tile("Time", esc(duration(seconds)), limit ? `limit ${limitWord(limit)}` : "no limit", tone, word));
  return list.join("");
}

/* a check: KiCad's own numbers; the engineering checks are the Checks tab's */
function checkTiles(run, check) {
  const kicad = check.kicad || {};
  const errors = Number(kicad.errors) || 0;
  const unconnected = Number(kicad.unconnected) || 0;
  const parity = kicad.parity;
  const checked = parity !== null && parity !== undefined;
  const differ = Number(parity) || 0;
  return [
    tile("KiCad's design check", `${esc(kicad.errors ?? "?")}<small> ${errors === 1 ? "error" : "errors"}</small>`,
      plural(Number(kicad.warnings) || 0, "warning"), errors ? "stop" : "ok", errors ? `${errors} to fix` : "No errors"),
    tile("Not routed yet", `${esc(kicad.unconnected ?? "?")}<small> ${unconnected === 1 ? "connection" : "connections"}</small>`, "",
      unconnected ? "warn" : "ok", unconnected ? "Still to route" : "Every connection made"),
    tile("Board and schematic", checked ? `${esc(differ)}<small> ${differ === 1 ? "difference" : "differences"}</small>` : "-",
      checked ? "" : "not compared: no schematic beside the board", checked ? (differ ? "warn" : "ok") : "",
      checked ? (differ ? "They differ" : "The same") : ""),
    tile("Time", esc(duration(check.seconds ?? run.seconds)), ""),
  ].join("");
}

/* a rules run: what the rules are, from classes.json, rules.json and currents.yaml of its folder */
function rulesTiles(run, extras) {
  const list = [];
  const rules = extras.rules;
  if (rules && rules.nets) {
    const nets = Object.values(rules.nets);
    const byClass = {};
    for (const entry of nets) {
      byClass[entry.class || "?"] = (byClass[entry.class || "?"] || 0) + 1;
    }
    const numbers = values => values.map(Number).filter(Number.isFinite);
    const widths = numbers(nets.flatMap(entry => Object.values(entry.width_mm || {})));
    const least = numbers(nets.flatMap(entry => Object.values(entry.width_min_mm || {})));
    const clearances = numbers(nets.map(entry => entry.clearance_mm));
    const span = values => (Math.max(...values) > Math.min(...values) ? `${round(Math.min(...values))} - ${round(Math.max(...values))}` : round(values[0]));
    const withCurrent = nets.filter(entry => Number(entry.amps)).length;
    const without = ((extras.currents || {}).not_estimated || []).length;
    list.push(tile("Nets classified", esc(nets.length), Object.entries(byClass).map(([name, count]) => `${count} ${name}`).join(" · ")));
    list.push(tile("Track width", widths.length ? `${span(widths)}<small> mm</small>` : "-", least.length ? `least ${round(Math.min(...least))} mm` : ""));
    list.push(tile("Clearance", clearances.length ? `${span(clearances)}<small> mm</small>` : "-", ""));
    list.push(tile("Currents known", esc(withCurrent), without ? `${plural(without, "net")} without one` : (withCurrent ? "" : "none estimated")));
    list.push(tile("Profile", esc(rules.profile || "-"), rules.board_mm ? `a ${rules.board_mm} mm board` : ""));
  } else if (extras.loading !== false) {
    list.push(tile("Rules", "...", "reading the run folder"));
  }
  list.push(tile("Time", esc(duration(run.seconds)), ""));
  return list.join("");
}

function perLayer(values) {
  const entries = Object.entries(values || {});
  if (!entries.length) {
    return "";
  }
  const unique = [...new Set(entries.map(([, value]) => value))];
  return unique.length === 1 ? round(unique[0]) : entries.map(([layer, value]) => `${layer} ${round(value)}`).join(" · ");
}

function rulesHtml(extras) {
  const rules = extras.rules;
  if (!rules || !rules.nets) {
    return '<div class="empty">This run left no rules.json.</div>';
  }
  const classes = (extras.classes || {}).nets || {};
  const currents = extras.currents || {};
  const known = currents.nets && typeof currents.nets === "object" ? currents.nets : {};
  const missing = {};
  for (const entry of currents.not_estimated || []) {
    if (entry && entry.net) {
      missing[entry.net] = entry.reason || "";
    }
  }
  const notes = (rules.notes || []).map(text => card({level: "info", title: String(text)}));
  const findings = [...(rules.findings || []), ...((extras.classes || {}).findings || [])]
    .map(text => card({level: "warn", title: typeof text === "string" ? text : JSON.stringify(text)}));
  const groups = new Map();
  for (const [net, entry] of Object.entries(rules.nets)) {
    const name = entry.class || (classes[net] || {}).class || "other";
    if (!groups.has(name)) {
      groups.set(name, []);
    }
    groups.get(name).push([net, entry]);
  }
  const order = [...groups.keys()].sort((a, b) => (a === "gnd" || a === "power" ? -1 : 0) - (b === "gnd" || b === "power" ? -1 : 0) || a.localeCompare(b));
  const rows = order.map(name => `<tr class="group"><td colspan="7">${esc(name)} <span class="hint">${groups.get(name).length}</span></td></tr>`
    + groups.get(name).sort((a, b) => a[0].localeCompare(b[0])).map(([net, entry]) => {
      const via = entry.via && entry.via.diameter ? `${round(entry.via.diameter)} / ${round(entry.via.drill)}` : "";
      const basis = known[net] && typeof known[net] === "object" ? known[net].basis || known[net].reason || "" : "";
      const current = Number(entry.amps) ? `${round(entry.amps)} A${basis ? ` <span class="hint">(${esc(basis)})</span>` : ""}` : "-";
      const why = (classes[net] || {}).reason || "";
      return `<tr><td>${esc(net)}</td><td class="n">${esc(perLayer(entry.width_mm))}</td><td class="n">${esc(perLayer(entry.width_min_mm))}</td>`
        + `<td class="n">${esc(entry.clearance_mm ?? "")}</td><td class="n">${esc(via)}</td><td>${current}</td>`
        + `<td class="why">${esc(why)}${entry.clearance_reason ? `<div class="hint">clearance: ${esc(entry.clearance_reason)}</div>` : ""}`
        + `${missing[net] ? `<div class="hint">current: ${esc(missing[net])}</div>` : ""}</td></tr>`;
    }).join("")).join("");
  return `${notes.join("")}${findings.join("")}<div class="table-wrap"><table class="data values rules"><thead><tr><th>Net</th>`
    + `<th class="n">Track mm</th><th class="n">Least mm</th><th class="n">Clearance mm</th><th class="n">Via mm</th><th>Current</th>`
    + `<th>Why</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

/* a small reader of the YAML pcbx writes (currents.yaml): mappings, lists, plain and quoted scalars */
function yaml(text) {
  const lines = String(text || "").split(/\r?\n/)
    .filter(line => line.trim() && !line.trim().startsWith("#"))
    .map(line => ({indent: line.search(/\S/), text: line.trim()}));
  let index = 0;
  const keyEnd = value => {
    const match = value.match(/^('[^']*'|"[^"]*"|[^:'"][^:]*):(\s|$)/);
    return match ? match[1].length : -1;
  };
  const unquote = value => (/^(['"]).*\1$/.test(value) ? value.slice(1, -1) : value);
  const scalar = raw => {
    const value = raw.trim();
    if (value === "" || value === "~" || value === "null") {
      return null;
    }
    if (value === "{}") {
      return {};
    }
    if (value === "[]") {
      return [];
    }
    if (value === "true" || value === "false") {
      return value === "true";
    }
    if (/^-?\d+(\.\d+)?([eE][-+]?\d+)?$/.test(value)) {
      return Number(value);
    }
    if (/^'.*'$/.test(value)) {
      return value.slice(1, -1).replace(/''/g, "'");
    }
    if (/^".*"$/.test(value)) {
      try {
        return JSON.parse(value);
      } catch (error) {
        return value.slice(1, -1);
      }
    }
    return value;
  };
  const isItem = line => line.text === "-" || line.text.startsWith("- ");
  function block() {
    if (index >= lines.length) {
      return null;
    }
    return isItem(lines[index]) ? sequence(lines[index].indent) : mapping(lines[index].indent);
  }
  function mapping(indent) {
    const out = {};
    while (index < lines.length && lines[index].indent === indent && !isItem(lines[index])) {
      const text = lines[index].text;
      const end = keyEnd(text);
      index += 1;
      if (end < 0) {
        continue;
      }
      const key = unquote(text.slice(0, end).trim());
      let rest = text.slice(end + 1).trim();
      if (rest) {
        while (index < lines.length && lines[index].indent > indent && keyEnd(lines[index].text) < 0 && !isItem(lines[index])) {
          rest += ` ${lines[index].text}`;
          index += 1;
        }
        out[key] = scalar(rest);
      } else if (index < lines.length && (lines[index].indent > indent || (lines[index].indent === indent && isItem(lines[index])))) {
        out[key] = block();
      } else {
        out[key] = null;
      }
    }
    return out;
  }
  function sequence(indent) {
    const out = [];
    while (index < lines.length && lines[index].indent === indent && isItem(lines[index])) {
      const text = lines[index].text.slice(1).trim();
      if (!text) {
        index += 1;
        out.push(block());
      } else if (keyEnd(text) >= 0) {
        lines[index] = {indent: indent + 2, text};
        out.push(mapping(indent + 2));
      } else {
        out.push(scalar(text));
        index += 1;
      }
    }
    return out;
  }
  return block() || {};
}

function outputTail(detail) {
  const lines = (detail.output || []).filter(line => !String(line).startsWith('{"argv"')).slice(-14);
  return lines.length ? `<pre class="log">${esc(lines.join("\n"))}</pre>` : "";
}

function table(head, rows, numeric) {
  const right = new Set(numeric || []);
  return `<div class="table-wrap"><table class="data"><thead><tr>${head.map((cell, column) => `<th class="${right.has(column) ? "n" : ""}">`
    + `${esc(cell)}</th>`).join("")}</tr></thead><tbody>${rows.map(row => `<tr>${row.map((cell, column) => `<td class="${right.has(column)
    ? "n" : ""}">${esc(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function checksHtml(check) {
  const applicable = (check.checks || []).filter(entry => entry.applicable);
  const others = (check.checks || []).length - applicable.length;
  if (!applicable.length) {
    return `<div class="empty">None of the ${plural(others, "check")} applies to this board.</div>`;
  }
  const rows = applicable.map(entry => {
    const findings = (entry.items || []).length;
    const tone = findings ? (entry.critical ? "stop" : "warn") : "ok";
    return `<tr><td>${esc(entry.id)}</td><td>${esc(entry.name)}${entry.critical ? ' <span class="hint">(critical)</span>' : ""}</td>`
      + `<td><span class="badge t-${tone}">${findings ? plural(findings, "finding") : "passed"}</span></td><td class="parts">${esc(entry.note || "")}</td></tr>`;
  }).join("");
  return `<div class="table-wrap"><table class="data"><thead><tr><th>Id</th><th>Check</th><th>Result</th><th>Note</th></tr></thead>`
    + `<tbody>${rows}</tbody></table></div>${others ? `<div class="hint">${plural(others, "more check")} do not apply to this board.</div>` : ""}`;
}

/* the connections not routed, grouped by their reason (runs.py open_groups): one line per reason with its count and
   its connections, not 19 copies of one sentence (rule 3) */
function openNetsHtml(run, detail) {
  const extras = S.extras[run.name] || {};
  const record = detail.run;
  const check = detail.check;
  const result = detail.result || {};
  const groups = Array.isArray(result.open_groups) ? result.open_groups.filter(group => group && Number(group.count)) : [];
  if (groups.length) {
    return `<ul class="open-groups">${groups.map(group => {
      const nets = (group.nets || []).map(String);
      return `<li><div><b>${esc(group.count)}</b> ${esc(group.reason || "Not routed")}</div>`
        + `${nets.length ? `<div class="nets">${nets.map(net => `<span class="chip">${esc(net)}</span>`).join("")}</div>` : ""}</li>`;
    }).join("")}</ul>`;
  }
  const rows = Array.isArray(result.open_nets) && result.open_nets.length ? result.open_nets : extras.openNets;
  if (rows && rows.length) {
    return table(["Connection", "Gap mm", "Between", "Why it is open"], rows.map(row => [
      row.net, row.gap_mm, [row.end_a, row.end_b].filter(Boolean).join("  -  "), row.blocker || row.fix_1 || "",
    ]), [1]);
  }
  const listed = (Array.isArray(result.nets_open) && result.nets_open.length ? result.nets_open : (record && record.nets_open) || []);
  if (listed.length) {
    return `<div class="nets">${listed.map(net => `<span class="chip">${esc(typeof net === "string" ? net : (net.net || JSON.stringify(net)))}</span>`)
      .join("")}</div>`;
  }
  if (check) {
    const byNet = (check.kicad || {}).unconnected_by_net || {};
    if (Object.keys(byNet).length) {
      return table(["Connection", "Items not connected"], Object.entries(byNet).map(([net, count]) => [net, count]), [1]);
    }
    return (check.kicad || {}).unconnected ? '<div class="empty">KiCad names none of them.</div>'
      : '<div class="empty ok-text">None: every connection is made.</div>';
  }
  return record && Number(record.connections_open)
    ? '<div class="empty">The run counted connections not routed but wrote no list of them: the log below names them.</div>'
    : '<div class="empty ok-text">None: every connection is made.</div>';
}

function openCount(run, detail) {
  const result = detail.result || {};
  if (result.connections_open !== undefined && result.connections_open !== null) {
    return Math.max(0, Number(result.connections_open) || 0);
  }
  const check = detail.check;
  if (check) {
    return Math.max(0, Number((check.kicad || {}).unconnected) || 0);
  }
  return Math.max(0, Number((detail.run || {}).connections_open) || 0);
}

/*
 * ROUND UI-3 (C-932): the Result tab is KiCad's Design Rules Checker dialog. On top the verdict's pill and its one
 * sentence, under it ONE summary row; then a split: on the left the list of the verdict's reasons and the fab check's
 * lines (one line each with its severity icon), the selected line's What to do and its button under the list, the
 * filters with their counts and the buttons row; on the right the After picture, where the selected line's parts are
 * lit and centred (data-ref), as the DRC dialog moves the board to a marker. A click on a part selects its line.
 */
const RESULT = {run: "", list: null, view: null, split: null, pictureUrl: "", pictureKind: "", items: [], tone: ""};
const LIST_LEVEL = {stop: "error", warn: "warning", info: "note", ok: "ok"};
const SUMMARY_LABELS = {"Parts placed": "Parts", "Connections routed": "Connections", "KiCad's design check": "KiCad check",
  "Not routed yet": "Not routed", "Board and schematic": "Board vs schematic", "Groups done": "Groups"};
const MINOR_WORDS = new Set(["a", "an", "the", "and", "or", "but", "nor", "for", "in", "of", "on", "to", "at", "by", "as", "per"]);
let TILE_SINK = null;

/* KiCad's header capitalization for a button or a title: "Run again with 20 minutes" -> "Run Again With 20 Minutes" */
function titleCase(text) {
  return String(text || "").split(" ").map((word, index, words) => {
    if (!word || !/^[a-z]/.test(word)) {
      return word;
    }
    if (index && index < words.length - 1 && MINOR_WORDS.has(word)) {
      return word;
    }
    if (/^(mm|mil|s|ms|kB|min)$/.test(word)) {
      return word;
    }
    return word[0].toUpperCase() + word.slice(1);
  }).join(" ");
}

/* a line of the list in sentence case, without its trailing period (KiCad: no period on a list line) */
function lineText(text) {
  return capital(String(text || "").trim().replace(/\.$/, ""));
}

function htmlNode(html, className) {
  const node = document.createElement("div");
  if (className) {
    node.className = className;
  }
  node.innerHTML = html;
  return node;
}

/* the summary row: the same numbers as the tiles were (missing parts counted, nothing negative), on one line */
function summaryItems(run, detail) {
  TILE_SINK = [];
  try {
    tiles(run, detail);
    return TILE_SINK;
  } finally {
    TILE_SINK = null;
  }
}

function summaryHtml(run, detail) {
  return summaryItems(run, detail).map(entry => {
    const value = String(entry.value || "").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();
    const tone = entry.tone === "stop" || entry.tone === "warn" ? entry.tone : "";
    const state = tone && entry.word ? `<span class="rs-state">${icon(tone)}${esc(entry.word)}</span>` : "";
    const sub = String(entry.sub || "").replace(/<[^>]+>/g, "");
    return `<span class="rs-item ${tone ? `t-${tone}` : ""}" title="${esc([entry.label, value, entry.word, sub].filter(Boolean).join(" - "))}">`
      + `<span class="rs-lab">${esc(SUMMARY_LABELS[entry.label] || entry.label)}</span> <b class="rs-num">${esc(value)}</b>${state}</span>`;
  }).join("");
}

/* the parts a line is about: its Show on board, its parts, the reference it starts with - only those on the board */
function lineRefs(run, members, action) {
  const refs = [];
  for (const member of members) {
    const own = member.action && member.action.kind === "show" ? ((member.action.args || {}).refs || []) : [];
    refs.push(...own.map(String), ...(Array.isArray(member.refs) ? member.refs.map(String) : []));
    const lead = String(member.text || "").match(LEADING_REF);
    if (lead) {
      refs.push(lead[1]);
    }
    for (const item of Array.isArray(member.items) ? member.items : []) {
      if (/^[A-Z]{1,4}\d{1,5}[A-Za-z]?$/.test(String(item))) {
        refs.push(String(item));
      }
    }
  }
  if (action && action.kind === "show") {
    refs.push(...((action.args || {}).refs || []).map(String));
  }
  return onBoard(run, [...new Set(refs)]);
}

function lineAction(action, run) {
  if (!action || !action.label || action.kind === "show") {
    return null;                               // selecting the line shows its parts already
  }
  return {label: titleCase(action.label), run: (item, button) => runAction(action, run.name, button)};
}

/* the technical words of a run (rule 2): only in this line's detail, when it is selected */
function technicalNode(run, detail, verdict) {
  const files = new Set(detail.files || []);
  const placing = PLACING.has(run.command);
  const routing = run.command === "route";
  const checking = run.command === "check";
  const check = detail.check;
  const checksPanel = PANELS.some(panel => panel.id === "check");
  const technical = [...(verdict.details || []), `run ${run.name}`, `started ${when(run.started)}`,
    ...(run.exit_code !== null && run.exit_code !== undefined && !(verdict.details || []).some(line => /exit code/.test(line))
      ? [`exit code ${run.exit_code}`] : []),
    ...(run.verdict ? [`its last words: ${run.verdict}`] : []),
    ...(files.size ? [`its files: ${[...files].join(", ")}`] : [])];
  const inner = [`<ul class="det-list">${technical.map(line => `<li>${esc(line)}</li>`).join("")}</ul>`];
  if ((placing || routing) && detail.run && (files.has("deviations.csv") || ((detail.result || {}).deviations || []).length)) {
    const listed = detail.result && Array.isArray(detail.result.deviations) ? deviationsHtml(detail.result.deviations) : "";
    inner.push(`<details class="det"><summary>Its deviation list</summary><div id="r-devs">${listed || '<div class="loading">reading ...</div>'}</div></details>`);
  }
  if (checking && check && !checksPanel) {
    inner.push(`<details class="det"><summary>Its engineering checks</summary>${checksHtml(check)}</details>`);
  }
  if (detail.report_md) {
    inner.push(`<details class="det"><summary>Its report</summary><div class="md">${markdown(detail.report_md)}</div></details>`);
  }
  inner.push(`<div class="r-tech-acts">${files.size ? `<button data-act="open" data-what="folder" data-name="${esc(run.name)}">Open the Run's Folder</button>` : ""}`
    + '<button data-act="goto-log">Show the Log</button></div>');
  return htmlNode(inner.join(""), "r-tech");
}

/* every line of the list, the most severe first */
function resultItems(run, detail, verdict) {
  const lines = [];
  for (const group of reasonGroups(verdict.reasons)) {
    group.run = run;
    const first = group.members[0];
    const count = group.members.length;
    let text = String(first.text || "");
    if (count > 1 && group.lead) {
      text = `${refList(group.refs)}: ${group.rest}`;
    } else if (count > 1) {
      text = `${text.replace(/\.$/, "")} (and ${count - 1} more like it)`;
    }
    if (!text) {
      text = verdict.title || "The run did not finish";
    }
    const action = groupAction(group);
    const items = (Array.isArray(first.items) ? first.items : []).map(String).filter(item => item && !text.includes(item));
    const parts = [];
    if (count > 1) {
      parts.push(`<ul class="det-list">${group.members.map(member => `<li>${esc(member.text)}</li>`).join("")}</ul>`);
    }
    if (items.length) {
      parts.push(`<div class="nets">${items.slice(0, 40).map(item => `<span class="chip">${esc(item)}</span>`).join("")}`
        + `${items.length > 40 ? `<span class="hint">and ${items.length - 40} more</span>` : ""}</div>`);
    }
    if (/\bnot routed\b/i.test(text)) {
      parts.push(`<div class="r-open" id="r-open">${openNetsHtml(run, detail)}</div>`);
    }
    lines.push({level: LIST_LEVEL[group.level] || "note", text: lineText(text), detail: parts.length ? htmlNode(parts.join("")) : "",
      fix: first.fix || "", action: lineAction(action, run), refs: lineRefs(run, group.members, action)});
  }
  const fab = S.fab[run.name];
  if (fab && !fab.loading && !fab.error) {
    /* a fab problem the verdict already says (its words, or its button) is not said twice - and never redder */
    const said = (verdict.reasons || []).map(reason => bare(reason.text)).filter(Boolean);
    const labels = new Set([...(verdict.reasons || []).map(reason => (reason.action || {}).label), (verdict.next || {}).label].filter(Boolean));
    for (const problem of (fab.problems || []).filter(entry => entry && fabWords(entry))) {
      const mine = bare(fabWords(problem));
      if (said.some(other => other === mine || other.startsWith(mine) || mine.startsWith(other))
        || (problem.action && problem.action.kind !== "show" && labels.has(problem.action.label))) {
        continue;
      }
      const level = ["stop", "warn", "info"].includes(problem.level) ? problem.level : "stop";
      lines.push({level: LIST_LEVEL[level], text: lineText(fabWords(problem)), detail: problem.text && problem.title ? problem.text : "",
        fix: problem.fix || "", action: lineAction(problem.action, run), refs: lineRefs(run, [problem], problem.action)});
    }
    for (const item of (fab.not_checked || []).map(fabWords).filter(Boolean)) {
      lines.push({level: "note", text: lineText(`Not checked: ${item.charAt(0).toLowerCase()}${item.slice(1)}`), detail: "", fix: "", action: null, refs: []});
    }
    for (const item of (fab.proven || []).map(fabWords).filter(Boolean)) {
      lines.push({level: "ok", text: lineText(item), detail: "", fix: "", action: null, refs: []});
    }
  }
  const order = {error: 0, warning: 1, note: 2, ok: 3};
  lines.sort((a, b) => order[a.level] - order[b.level]);
  lines.push({level: "note", text: "Technical details of this run (for an AI or a bug report)", detail: technicalNode(run, detail, verdict),
    fix: "", action: null, refs: [], technical: true});
  return lines;
}

/* the buttons under the list: the next step first (the primary one), then Open in KiCad, Make Order Files, Copy Report */
function resultButtons(run, verdict, next, hasBoard) {
  const name = esc(run.name);
  const placing = PLACING.has(run.command);
  const routing = run.command === "route";
  const checking = run.command === "check";
  const buttons = [];
  if (next) {
    buttons.push(`<button class="primary" data-act="do" data-name="${name}" data-action="${esc(JSON.stringify(next))}">`
      + `${esc(titleCase(next.label))}</button>`);
  }
  if (TIMED.has(run.command) && ["stopped", "failed"].includes(verdict.level) && (!next || next.kind !== "rerun")) {
    const again = rerunStep(run);
    buttons.push(`<button data-act="do" data-name="${name}" data-action="${esc(JSON.stringify(again))}">${esc(titleCase(again.label))}</button>`);
  }
  if (hasBoard && !checking && !(next && next.kind === "open")) {
    buttons.push(`<button data-act="open" data-what="board" data-name="${name}" title="${run.command === "rules"
      ? "The copy of your board with its rules" : "The result opens in KiCad - a copy; your board is not touched"}">Open in KiCad</button>`);
  }
  if ((placing || routing) && hasBoard && run.state !== "failed" && !(next && next.kind === "order")) {
    buttons.push(`<button data-act="result-order" data-name="${name}" title="Gerbers, drill, positions and the parts list in one zip: the Fab tab">`
      + "Make Order Files</button>");
  }
  if (routing && hasBoard) {
    buttons.push('<span id="r-push"></span>');
  }
  if (checking && PANELS.some(panel => panel.id === "check")) {
    buttons.push('<button data-act="goto-tool" data-id="check">Show the Checks</button>');
  }
  buttons.push(`<button data-act="copy-report" data-name="${name}">Copy Report for AI</button>`);
  return buttons.join("");
}

/* the right side: the After picture (a place or route run), the board as saved (a check), the rules (a rules run) */
function resultPicture(run, detail, hasBoard) {
  const right = RESULT.split.right;
  const placing = PLACING.has(run.command);
  const routing = run.command === "route";
  if (run.command === "rules") {
    if (RESULT.pictureKind !== "rules") {
      RESULT.view = destroyView(RESULT.view);
      RESULT.pictureKind = "rules";
      RESULT.pictureUrl = "";
      right.innerHTML = '<div class="r-pic-head"><b>Net Classes</b><span class="h-meta">the width, clearance, via and current of every '
        + 'connection, with the reason</span></div><div class="r-rules k-scroll" id="r-rules"><div class="loading">Reading the rules ...</div></div>';
    }
    return;
  }
  const after = (placing || routing) && hasBoard && detail.run;
  const url = after ? `/api/board.svg?run=${enc(run.name)}&which=after` : `/api/board.svg?v=${S.factsStamp}`;
  const title = after ? "After" : "Board as Saved";
  const meta = after ? "the board as this run left it · click a part to find its line" : "your board, as saved in KiCad";
  if (RESULT.pictureKind !== "board") {
    RESULT.view = destroyView(RESULT.view);
    RESULT.pictureKind = "board";
    RESULT.pictureUrl = "";
    right.innerHTML = '<div class="r-pic-head"><b id="r-pic-title"></b><span class="h-meta" id="r-pic-meta"></span></div>'
      + '<div class="r-pic" id="r-pic"></div>';
  }
  $("#r-pic-title").textContent = title;
  $("#r-pic-meta").textContent = meta;
  if (RESULT.pictureUrl === url) {
    return;
  }
  RESULT.pictureUrl = url;
  const holder = $("#r-pic");
  const selected = RESULT.list && RESULT.list.selected;
  const refs = selected ? selected.refs || [] : [];
  if (pcbx.ui.picture) {
    if (RESULT.view) {
      RESULT.view.load(url);
    } else {
      RESULT.view = pcbx.ui.picture(holder, url, {
        highlight: refs,
        kind: "board",
        wait: "Drawing the board ...",
        missing: error => `The board could not be drawn: ${error}. The list on the left does not need the picture.`,
        onPick: hit => pickLine(hit && hit.ref),
        onLoad: view => {
          const now = RESULT.list && RESULT.list.selected;
          view.highlight(now ? now.refs || [] : [...S.shown], {centre: Boolean(now && (now.refs || []).length)});
        },
      });
    }
    return;
  }
  holder.className = "r-pic canvas";                 // no viewer: the picture as it is drawn, without zoom
  svgText(url).then(found => {
    if (RESULT.pictureUrl === url && !found.error) {
      placeSvg(holder, found.text, "board");
      lightPictures();
    }
  });
}

function destroyView(view) {
  if (view && typeof view.destroy === "function") {
    view.destroy();
  }
  return null;
}

/* a click on a part of the After picture selects the first line about it, as KiCad's DRC dialog does both ways */
function pickLine(ref) {
  if (!ref || !RESULT.list) {
    return;
  }
  const index = RESULT.list.items.findIndex(item => (item.refs || []).includes(ref));
  if (index >= 0) {
    RESULT.list.select(index);
  } else {
    pcbx.status(`${ref}: no line of this result is about it`);
    if (RESULT.view) {
      RESULT.view.highlight([ref], {centre: false});
    }
  }
}

function resultSelected(item) {
  const refs = item ? item.refs || [] : [];
  S.shown = new Set(refs);
  if (RESULT.view) {
    RESULT.view.highlight(refs, {centre: refs.length > 0});
  } else {
    lightPictures();
  }
}

/* the frame of the tab, made once: head, summary, split (list | picture) */
function resultFrame() {
  if (RESULT.split) {
    return;
  }
  const holder = $("#r-split");
  RESULT.split = pcbx.ui.split(holder, {ratio: 0.5, key: "result"});
  RESULT.split.left.classList.add("r-left");
  RESULT.split.right.classList.add("r-right");
  const listBox = document.createElement("div");
  listBox.className = "r-list";
  RESULT.split.left.appendChild(listBox);
  const footer = htmlNode('<div class="r-buttons" id="r-buttons"></div><div class="said" hidden></div>', "r-foot");
  footer.setAttribute("data-said", "");
  RESULT.list = pcbx.ui.list(listBox, [], {onSelect: resultSelected, footer, empty: "Nothing to fix or check"});
}

function renderResult() {
  const page = $("#result-page");
  const empty = $("#result-empty");
  const run = shownRun();
  if (!run) {
    page.hidden = true;
    empty.hidden = false;
    S.keys.result = "";
    otherTabs([], []);
    return;
  }
  page.hidden = false;
  empty.hidden = true;
  const detail = S.details[run.name];
  const fab = S.fab[run.name];
  const fabKey = fab ? (fab.loading ? "loading" : (fab.error ? "error" : "fab")) : "";
  if (!changed("result", [run.name, run.state, detail ? detail._key : "", PANELS.length, fabKey].join("|"))) {
    fillExtras(run);
    return;
  }
  resultFrame();
  if (!detail) {
    $("#r-head").innerHTML = `<span class="k-spin"></span><span class="r-title">Reading the run ...</span>`
      + `<span class="r-meta">${esc(commandLabel(run.command))} · ${esc(when(run.started))}</span>`;
    $("#r-summary").innerHTML = "";
    RESULT.list.set([]);
    $("#r-buttons").innerHTML = "";
    otherTabs([], [], true);
    return;
  }
  const command = run.command;
  const placing = PLACING.has(command);
  const routing = command === "route";
  const checking = command === "check";
  const ruling = command === "rules";
  const files = new Set(detail.files || []);
  const record = detail.run;
  const check = detail.check;
  const checksPanel = PANELS.some(panel => panel.id === "check");
  const hasBoard = [...files].some(file => file.endsWith(".kicad_pcb"));
  const page0 = S.schPage[run.name] || 0;
  const verdict = verdictOf(run, detail);
  const next = nextStep(run, verdict, hasBoard);
  const look = VERDICT_LOOK[verdict.level] || VERDICT_LOOK.check;
  const warns = (verdict.reasons || []).filter(reason => reason.level === "warn").length;
  const word = verdict.word || (verdict.level === "check" && warns ? `Check ${plural(warns, "thing")}` : look.word);
  const title = verdictTitle(verdict, warns).replace(new RegExp(`^${word}\\s*[:-]\\s*`, "i"), "");
  const limit = run.time_limit ? ` (limit ${limitWord(run.time_limit)})` : "";
  RESULT.tone = look.tone;
  $("#r-head").className = `r-head t-${look.tone}`;
  $("#r-head").innerHTML = `${pcbx.ui.pill(look.tone, word).outerHTML}<span class="r-title" id="r-title">${esc(lineText(title))}</span>`
    + `<span class="r-meta">${esc(commandLabel(command))} · started ${esc(when(run.started))} · ${esc(duration(runSeconds(run, detail)))}${esc(limit)}</span>`;
  $("#r-summary").innerHTML = summaryHtml(run, detail)
    + (detail.error ? `<span class="rs-item t-warn">${icon("warn")}<span>Not all of this run could be read: ${esc(detail.error)}</span></span>` : "");
  RESULT.items = resultItems(run, detail, verdict);
  const keep = RESULT.run === run.name && RESULT.list.selected ? RESULT.list.selected.text : "";
  RESULT.list.set(RESULT.items);
  const again = keep ? RESULT.items.findIndex(item => item.text === keep) : -1;
  RESULT.list.select(again >= 0 ? again : 0);
  RESULT.run = run.name;
  $("#r-buttons").innerHTML = resultButtons(run, verdict, next, hasBoard);
  resultPicture(run, detail, hasBoard);
  /* the Pictures and Fab tabs keep the run's own pictures and fab check until their tab files take them over */
  const taken = new Set(pcbx.tabs().filter(tab => tab.file).map(tab => tab.id));
  const fabParts = [];
  const picParts = [];
  if (!taken.has("fab") && (placing || routing) && hasBoard && run.state !== "failed") {
    fabParts.push(`<div id="r-fab">${fabHtml(run, verdict)}</div>`);
    fabParts.push(`<div id="r-order">${orderHtml(run, verdict)}</div>`);
    fabParts.push(`<div id="r-changes">${changesHtml(run)}</div>`);
  }
  if (!taken.has("pictures") && (placing || routing) && record && hasBoard) {
    picParts.push(`<h3>The board <span class="h-meta">${files.has("blocks.json") ? "point at a group in a legend to light it · " : ""}click a picture to zoom</span></h3>
      <div class="layer-box">${layerChooser()}</div>
      <div class="pics">
        <figure class="loading"><figcaption><b>Before</b><span id="c-before"></span></figcaption>
          <div class="canvas" id="r-before" data-act="view" data-title="Before" data-kind="board" data-wait="drawing the board ..."></div><div class="why"></div></figure>
        <figure class="loading"><figcaption><b>After</b><span id="c-after"></span></figcaption>
          <div class="canvas" id="r-after" data-act="view" data-title="After" data-kind="board" data-wait="drawing the board ..."></div><div class="why"></div></figure>
      </div><div class="hint pic-hint">Click a part to see why it is where it is.</div><div class="said" id="r-part" hidden></div>`);
  }
  if (!taken.has("pictures") && placing && record) {
    const pages = Array.isArray(S.pages) ? S.pages : [];
    let pager = "";
    if (pages.length > 1) {
      pager = `<div class="tabs" role="group" aria-label="Schematic pages">${pages.map(entry => `<button data-act="sch-tab" `
        + `data-index="${esc(entry.index)}" aria-pressed="${Number(entry.index) === page0}" title="${esc((entry.refs || []).join(", "))}">`
        + `${esc(pageLabel(entry))}</button>`).join("")}</div>`;
    } else if (!pages.length) {
      pager = `<div class="pager"><button data-act="sch-page" data-step="-1" id="sch-prev" ${page0 ? "" : "disabled"}>‹</button>
          <span id="sch-label">page ${page0 + 1}</span><button data-act="sch-page" data-step="1" id="sch-next">›</button></div>`;
    }
    picParts.push(`<h3>The schematic <span class="h-meta">${files.has("blocks.json") ? "the groups in the board's colours" : ""}</span></h3>
      <div class="legend" id="r-legend"></div>${pages.length > 1 ? pager : ""}
      <figure class="loading"><div class="paper" id="r-sch" data-act="view" data-title="The schematic" data-kind="paper" data-wait="drawing the schematic ..."></div>
        <div class="why"></div>${pages.length > 1 ? "" : pager}</figure>`);
    if (files.has("blocks.json")) {
      picParts.push('<details class="det" id="r-blocks-box"><summary>The groups of parts, one by one</summary><div id="r-blocks"><div class="loading">reading ...</div></div></details>');
    }
  }
  otherTabs(picParts, fabParts);
  loadResultPictures(run);
  if (run.state !== "running") {
    aiText(run.name);
    if (routing) {
      loadPush(run);
    }
    if ((placing || routing) && hasBoard) {
      loadFab(run);                            // the Result's list takes the fab check's lines too
      if (!taken.has("fab")) {
        loadChanges(run);
        loadOrder(run);
      }
    }
  }
  if (checking && check && checksPanel) {
    openTool("check", false);
  }
  S.keys.extras = "";
  fillExtras(run);
  updateStrip();
}

/* ROUND UI-3: the run's pictures in the Pictures tab, its fab check, order files and what changed in the Fab tab */
function otherTabs(picParts, fabParts, reading) {
  const pictures = $("#pictures-body");
  const fab = $("#fab-body");
  if (pictures) {
    pictures.innerHTML = picParts.length ? picParts.join("\n") : `<div class="nb-empty">${reading ? "Reading the run ..."
      : "No pictures yet: a Place or Route run draws the board before and after, and the schematic in its groups"}</div>`;
  }
  if (fab) {
    fab.innerHTML = fabParts.length ? fabParts.join("\n") : `<div class="nb-empty">${reading ? "Reading the run ..."
      : "Nothing for the fab yet: after a Place or Route run, this tab says if the board is ready and makes the order files"}</div>`;
  }
}

/* "Ready for the fab?" (BUILDER-A's /api/ext/fab): what is proven, what is not checked, what must change. Never "yes"
   while the verdict above is red; a problem the verdict already lists is not said twice. */
function fabWords(item) {
  if (typeof item === "string") {
    return item;
  }
  return item ? String(item.text || item.title || item.what || JSON.stringify(item)) : "";
}

function fabHtml(run, verdict) {
  const fab = S.fab[run.name];
  if (!fab || fab.loading) {
    return '<div class="fab"><div class="fab-head"><h3>Ready for the fab?</h3><span class="loading">checking ...</span></div></div>';
  }
  if (fab.error) {
    return "";
  }
  const blocked = ["not_ready", "failed", "stopped"].includes(verdict.level);
  const problems = (fab.problems || []).filter(problem => problem && fabWords(problem));
  const said = (verdict.reasons || []).map(reason => bare(reason.text)).filter(Boolean);
  const labels = new Set([...(verdict.reasons || []).map(reason => (reason.action || {}).label), (verdict.next || {}).label].filter(Boolean));
  const repeats = problem => {
    const mine = bare(fabWords(problem));
    return said.some(other => other === mine || other.startsWith(mine) || mine.startsWith(other))
      || Boolean(problem.action && problem.action.kind !== "show" && labels.has(problem.action.label));
  };
  const fresh = problems.filter(problem => !repeats(problem));
  const ready = (Boolean(fab.ready) || fab.level === "ready" || fab.level === "check") && !blocked
    && !problems.some(problem => !problem.level || problem.level === "stop");
  const careful = ready && (fab.level === "check" || verdict.level === "check" || problems.some(problem => problem.level === "warn"));
  const tone = ready ? (careful ? "warn" : "ok") : "stop";
  let title = fab.title || "";
  if (!ready && (fab.ready || !title)) {
    title = blocked ? "Not yet: the run is not finished (see the Result tab)." : "Not yet: the problems below must change first.";
  }
  const proven = (fab.proven || []).map(fabWords).filter(Boolean)
    .map(item => `<li class="t-ok">${icon("ok")}<span>${esc(item)}</span></li>`).join("");
  const unknown = (fab.not_checked || []).map(fabWords).filter(Boolean)
    .map(item => `<li class="t-info">${icon("ask")}<span>${esc(item)}</span></li>`).join("");
  const lines = fresh.map(problem => {
    const level = ["stop", "warn", "info"].includes(problem.level) ? problem.level : "stop";
    const refs = onBoard(run, Array.isArray(problem.refs) ? problem.refs.map(String) : []);
    let action = problem.action && problem.action.label ? problem.action : null;
    if (action && action.kind === "show") {
      action = refs.length ? {...action, args: {...(action.args || {}), refs}} : null;
    } else if (!action && refs.length) {
      action = {label: "Show on board", kind: "show", args: {refs}};
    }
    return `<li class="t-${level}">${icon(level)}<span><b class="r-word">${REASON_WORDS[level]}</b> `
      + `${esc(fabWords(problem))}${problem.fix ? `<span class="fix"><b>What to do:</b> ${esc(problem.fix)}</span>` : ""}</span>`
      + `${action ? actionButton(action, run.name) : ""}</li>`;
  }).join("");
  const elsewhere = problems.length - fresh.length;
  return `<div class="fab t-${tone}" id="r-fab-box" data-said>
      <div class="fab-head"><h3>Ready for the fab?</h3><span class="v-pill">${icon(tone)}<b>${ready ? (careful ? "Check first" : "Yes") : "Not yet"}</b></span>`
    + `<span class="fab-title">${esc(title)}</span></div>
      <div class="fab-cols">
        ${proven ? `<div><div class="fab-lab">Proven</div><ul class="fab-list">${proven}</ul></div>` : ""}
        ${unknown ? `<div><div class="fab-lab">Not checked</div><ul class="fab-list">${unknown}</ul></div>` : ""}
      </div>
      ${lines ? `<div class="fab-lab">To change before you order</div><ul class="fab-list">${lines}</ul>` : ""}
      ${elsewhere ? `<div class="hint">${elsewhere === 1 ? "One more problem is" : `${elsewhere} more problems are`} listed in the Result tab.</div>` : ""}
      <div class="said" hidden></div>
      ${detailsBox(fab.details)}
    </div>`;
}

async function loadFab(run) {
  const known = S.fab[run.name];
  if (known && (known.loading || !known.error || Date.now() - known.at < 30000)) {
    return;
  }
  S.fab[run.name] = {loading: true};
  const answer = await PANEL_CONTEXT.api(`/api/ext/fab?run=${enc(run.name)}`);
  S.fab[run.name] = answer && !answer.error && typeof answer === "object" ? answer
    : {error: (answer && answer.error) || "no answer", at: Date.now()};
  const shown = shownRun();
  if (shown && shown.name === run.name) {
    S.keys.result = "";                        // the verdict may take the fab check's problems: draw both again
    renderResult();
    renderHistory();
  }
}

function loadResultPictures(run) {
  const name = enc(run.name);
  const has = run.has || {};
  for (const which of ["before", "after"]) {
    if ($(`#r-${which}`)) {
      showPicture(`r-${which}`, `/api/board.svg?run=${name}&which=${which}`, has[`${which}.png`] ? `/run/${name}/${which}.png` : "", `c-${which}`);
    }
  }
  if ($("#r-sch")) {
    showPicture("r-sch", `/api/schematic.svg?run=${name}&page=${S.schPage[run.name] || 0}`, "", "", "paper");
  }
}

async function showPicture(id, path, fallback, captionId, kind) {
  const holder = document.getElementById(id);
  if (!holder) {
    return;
  }
  const found = await svgText(path);
  if (document.getElementById(id) !== holder) {
    return;
  }
  const figure = holder.closest("figure");
  figure.classList.remove("loading");
  const caption = captionId ? document.getElementById(captionId) : null;
  if (found.error && fallback) {
    figure.classList.remove("missing");
    holder.innerHTML = `<img src="${esc(address(fallback))}" alt="">`;
    if (caption) {
      caption.textContent = "KiCad's layers: front | back";
    }
    return;
  }
  if (found.error) {
    figure.classList.add("missing");
    figure.querySelector(".why").textContent = kind === "paper"
      ? `The schematic could not be drawn: ${found.error}. pcbx draws the .kicad_sch of the same name beside the board - keep it there, save it and press Refresh.`
      : `The board could not be drawn: ${found.error}. Save the board in KiCad and press Refresh; if it stays, Copy report for AI.`;
    return;
  }
  figure.classList.remove("missing");
  placeSvg(holder, found.text, kind || "board");
  if (caption) {
    caption.textContent = "";
  }
}

async function turnPage(step) {
  const run = shownRun();
  if (!run) {
    return;
  }
  const page = Math.max(0, (S.schPage[run.name] || 0) + step);
  const found = await svgText(`/api/schematic.svg?run=${enc(run.name)}&page=${page}`);
  if (found.error) {
    toast(page ? `The schematic has no page ${page + 1}.` : `No picture: ${found.error}`);
    const next = $("#sch-next");
    if (next && step > 0) {
      next.disabled = true;
    }
    return;
  }
  S.schPage[run.name] = page;
  placeSvg($("#r-sch"), found.text, "paper");
  $("#sch-label").textContent = `page ${page + 1}`;
  $("#sch-prev").disabled = page === 0;
  $("#sch-next").disabled = false;
}

function pageLabel(entry) {
  const name = String(entry.name || "").replace(/^\/|\/$/g, "");
  return name ? `${entry.page} ${name}` : `page ${entry.page}`;
}

async function showPage(index) {
  const run = shownRun();
  if (!run) {
    return;
  }
  const found = await svgText(`/api/schematic.svg?run=${enc(run.name)}&page=${index}`);
  if (found.error) {
    toast(`No picture of that page: ${found.error}`);
    return;
  }
  S.schPage[run.name] = index;
  placeSvg($("#r-sch"), found.text, "paper");
  for (const button of document.querySelectorAll('[data-act="sch-tab"]')) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.index) === index));
  }
}

function deviationsHtml(rows) {
  return rows.length
    ? table(["Stage", "Net or part", "Kind", "Item", "Value", "Limit", "Reason"], rows.map(row => [
      row.stage, row.net_or_part, row.kind, row.item, row.value, row.limit, row.reason,
    ]))
    : '<div class="empty ok-text">None.</div>';
}

function blockTitle(extras, block) {
  const id = String(block.id ?? "");
  const known = (extras.titles || {})[id];
  if (known) {
    return known;
  }
  const found = id.match(/^([A-Z]{1,4}\d{1,5}[A-Za-z]?)_/);
  return found ? `Group around ${block.anchor || found[1]}` : id;
}

function colourOf(extras, id, index) {
  const value = String((extras.colours || {})[id] || "");
  return /^#[0-9a-fA-F]{3,8}$/.test(value) ? value : PALETTE[index % PALETTE.length];
}

function fillExtras(run) {
  const extras = S.extras[run.name];
  if (!extras || extras.loading || !changed("extras", `${run.name}|${extras.stamp}`)) {
    return;
  }
  const blocks = extras.blocks || [];
  const stats = {};
  for (const entry of (extras.placement && extras.placement.blocks) || []) {
    stats[entry.id] = entry;
  }
  const legend = $("#r-legend");
  if (legend) {
    legend.innerHTML = blocks.map((block, index) => `<span data-block="${esc(block.id)}" title="${esc((block.parts || []).join(", "))}">`
      + `<i class="sw" style="background:${colourOf(extras, block.id, index)}"></i>${esc(blockTitle(extras, block))} `
      + `<span class="hint">${plural((block.parts || []).length, "part")}</span></span>`).join("");
  }
  const blocksBox = $("#r-blocks");
  if (blocksBox) {
    blocksBox.innerHTML = blocks.length ? `<div class="table-wrap"><table class="data"><thead><tr><th>Group</th><th>Parts</th>`
      + '<th class="n">Placed</th><th class="n">Routed inside</th><th>State</th><th class="n">Time</th></tr></thead><tbody>'
      + blocks.map((block, index) => {
        const stat = stats[block.id] || {};
        const route = stat.route || {};
        const parts = (block.parts || []).map(String);
        let state = "";
        if (stat.locked === true) {
          state = `<span class="badge t-ok">${icon("ok")}Placed and routed</span>`;
        } else if (stat.locked === false) {
          state = `<span class="badge t-warn">${icon("warn")}Placed quickly - its routing is not proven</span>`;
        }
        return `<tr data-block="${esc(block.id)}"><td><i class="sw" style="background:${colourOf(extras, block.id, index)}"></i>`
          + `${esc(blockTitle(extras, block))}</td><td class="parts">${esc(parts.join(", "))}</td>`
          + `<td class="n">${stat.to_place !== undefined ? `${esc(Math.min(stat.placed || 0, stat.to_place))} of ${esc(stat.to_place)}` : ""}</td>`
          + `<td class="n">${route.connections !== undefined ? `${esc(Math.min(route.routed || 0, route.connections))} of ${esc(route.connections)}` : ""}</td>`
          + `<td>${state}</td><td class="n">${stat.seconds !== undefined ? esc(duration(stat.seconds)) : ""}</td></tr>`;
      }).join("") + "</tbody></table></div>"
      : '<div class="empty">This run names no group of parts.</div>';
  }
  const deviations = $("#r-devs");
  const detail = S.details[run.name];
  const listed = detail && detail.result && Array.isArray(detail.result.deviations) ? detail.result.deviations : extras.deviations;
  if (deviations && listed) {
    deviations.innerHTML = deviationsHtml(listed);
  }
  const open = $("#r-open");
  if (open && detail) {
    open.innerHTML = openNetsHtml(run, detail);
  }
  const rulesBox = $("#r-rules");
  if (rulesBox) {
    rulesBox.innerHTML = rulesHtml(extras);
    const summary = $("#r-summary");
    if (summary && detail) {
      summary.innerHTML = summaryHtml(run, detail);
    }
  }
}

async function loadExtras(run) {
  if (run.state === "running" || S.extras[run.name]) {
    return;
  }
  const detail = S.details[run.name];
  if (!detail) {
    return;
  }
  const extras = {loading: true, stamp: 0};
  S.extras[run.name] = extras;
  const files = new Set(detail.files || []);
  const ready = detail.result || {};
  const name = enc(run.name);
  const jobs = [];
  if (files.has("blocks.json")) {
    jobs.push((async () => {
      const answer = await api(`/api/blocks?run=${name}`).catch(() => ({error: "no answer"}));
      if (answer && !answer.error && answer.blocks) {
        extras.blocks = answer.blocks.blocks || [];
        extras.colours = answer.colours || {};
        extras.titles = Object.fromEntries((answer.legend || []).filter(row => row && row.id !== undefined)
          .map(row => [String(row.id), String(row.title || row.id)]));
      } else {
        const own = JSON.parse(await fetchText(`/run/${name}/blocks.json`));
        extras.blocks = own.blocks || [];
        extras.colours = {};
      }
    })());
  }
  if (files.has("placement.json")) {
    jobs.push(fetchText(`/run/${name}/placement.json`).then(text => {
      extras.placement = JSON.parse(text);
    }));
  }
  if (files.has("deviations.csv") && !Array.isArray(ready.deviations)) {
    jobs.push(fetchText(`/run/${name}/deviations.csv`).then(text => {
      extras.deviations = csv(text);
    }));
  }
  if (files.has("open_nets.csv") && !Array.isArray(ready.open_nets)) {
    jobs.push(fetchText(`/run/${name}/open_nets.csv`).then(text => {
      extras.openNets = csv(text);
    }));
  }
  if (run.command === "rules") {                         // asked even when the run's details did not come
    jobs.push(fetchText(`/run/${name}/rules.json`).then(text => {
      extras.rules = JSON.parse(text);
    }));
    jobs.push(fetchText(`/run/${name}/classes.json`).then(text => {
      extras.classes = JSON.parse(text);
    }));
    jobs.push(fetchText(`/run/${name}/currents.yaml`).then(text => {
      extras.currents = yaml(text);
    }));
  }
  await Promise.allSettled(jobs);
  extras.loading = false;
  extras.stamp = Date.now();
  if (shownRun() && shownRun().name === run.name) {
    fillExtras(run);
  }
}

function composeReport(detail) {
  const lines = [
    `# pcbx ${detail.command} - ${S.hello ? S.hello.name : ""}`,
    "",
    `State: ${detail.state}, exit code ${detail.exit_code ?? "-"}, ${duration(detail.seconds)}`,
    `Verdict: ${detail.verdict || "-"}`,
    "",
  ];
  if (detail.check) {
    lines.push("## check.json", "```json", JSON.stringify(detail.check, null, 1).slice(0, 30000), "```", "");
  }
  lines.push("## The log", "```", ...(detail.log || []).slice(-120), "```");
  return lines.join("\n");
}

function outputSection(detail) {
  const lines = (detail.output || []).filter(line => !String(line).startsWith('{"argv"')).slice(-40);
  return lines.length ? ["## What the process printed (last lines)", "```", ...lines, "```"].join("\n") : "";
}

/* Copy for AI: the server's one Markdown text of the run (/api/ai), asked as soon as the result shows so that the click
   copies at once (the clipboard wants the click's own moment); report.md or a text of our own if the server does not answer */
const AI_TEXTS = {};

function aiText(name) {
  if (!AI_TEXTS[name]) {
    AI_TEXTS[name] = fetch(address(`/api/ai?name=${enc(name)}`), {cache: "no-store"})
      .then(response => (response.ok ? response.text() : ""))
      .catch(() => "");
  }
  return AI_TEXTS[name];
}

async function copyReport(name, button) {
  if (button) {
    button.disabled = true;
    button.textContent = "Copying ...";
  }
  let text = await aiText(name);
  if (button) {
    button.disabled = false;
    button.textContent = "Copy Report for AI";
  }
  if (!text.trim()) {
    delete AI_TEXTS[name];
    text = await ownReport(name);
  }
  if (!text) {
    toast("The report could not be read: open the run's folder and send report.md instead.");
    return;
  }
  const copied = await copyText(text);
  toast(copied ? "The report is on the clipboard: paste it into your AI chat." : "The clipboard refused the report.");
}

async function ownReport(name) {
  let detail = S.details[name];
  if (!detail) {
    detail = await api(`/api/run?name=${enc(name)}`).catch(() => null);
  }
  if (!detail || detail.error) {
    return "";
  }
  let text = detail.report_md || composeReport(detail);
  if (detail.state === "failed" || detail.state === "unknown") {
    text += `\n\n${outputSection(detail)}`;
  }
  return text;
}

/* what an action did, said in the box it was pressed in (the verdict, the buttons, the fab box), else as a toast */
function say(message, level, button) {
  const holder = button && button.closest ? button.closest("[data-said]") : null;
  const line = holder ? [...holder.querySelectorAll(".said")].find(node => node.closest("[data-said]") === holder && !node.id) : null;
  if (!line) {
    toast(message);
    return;
  }
  const tone = levelOf(level || "info");
  line.hidden = false;
  line.className = `said t-${tone}`;
  line.innerHTML = `${icon(tone)}<span>${esc(message)}</span>`;
}

async function openRun(name, what, button) {
  let answer;
  try {
    answer = await api("/api/open", {name, what});
  } catch (error) {
    answer = {error: "no answer from the server"};
  }
  if (answer.error || answer.ok === false) {
    say(`Could not open it: ${answer.error || "the server said no"}${answer.message ? ` ${answer.message}` : ""}`, "stop", button);
    return;
  }
  say(answer.message || (what === "folder" ? "The folder opens in Explorer." : "The result opens in KiCad - a copy; your board is not touched."),
    "ok", button);
}

/* the board a run worked on, when it was a prepared copy inside pcbx_out (its argv, the first line of <run>.log) */
function runInput(detail) {
  for (const line of (detail && detail.output) || []) {
    if (!String(line).startsWith('{"argv"')) {
      continue;
    }
    try {
      const argv = JSON.parse(line).argv || [];
      const board = argv.find(item => /\.kicad_pcb$/i.test(String(item)));
      return board && /[\\/]pcbx_out[\\/]/i.test(board) ? board : "";
    } catch (error) {
      return "";
    }
  }
  return "";
}

/* a button of the verdict, of a reason or of the fab box: {label, kind: rerun | open | show | prepare | tool | command, args} */
async function runAction(action, runName, button) {
  const args = action.args || {};
  const run = S.runs.find(entry => entry.name === runName) || shownRun() || {};
  if (action.kind === "rerun") {
    await startAgain({command: action.command || run.command, time_limit: action.time_limit, input: runInput(S.details[runName])}, button);
  } else if (action.kind === "open") {
    await openRun(runName, args.what || "board", button);
  } else if (action.kind === "show") {
    showOnBoard(args.refs || [], button);
  } else if (action.kind === "prepare") {
    await prepareAndRun(action, run, button);
  } else if (action.kind === "order") {
    await makeOrder(runName, button);
  } else if (action.kind === "tool") {
    openTool(args.id, true);
  } else if (action.kind === "command") {
    if (COMMANDS.some(entry => entry.id === args.command)) {
      S.ui.command = args.command;
      remember("command", S.ui.command);
      renderActions();
      loadEstimate(S.ui.command);
    }
    reveal("#actions");
  } else {
    say(`This button is not known to this page (${action.kind || "?"}): press F5 to load the page again.`, "warn", button);
  }
}

/* start a run from a result's button: the same command, its new time limit, on the same prepared copy when it had one */
async function startAgain(body, button) {
  if (runningRun()) {
    say("A run is going already: wait for it, or stop it first.", "warn", button);
    reveal("#progress");
    return false;
  }
  const command = COMMANDS.some(entry => entry.id === body.command) ? body.command : S.ui.command;
  const limit = TIMED.has(command) && body.time_limit !== null && body.time_limit !== undefined ? Number(body.time_limit) || null : null;
  S.ui.command = command;
  if (limit !== null) {
    S.ui.limit = limit;
    S.ui.limitTouched = true;
  }
  renderActions();
  const label = button ? button.textContent : "";
  if (button) {
    button.disabled = true;
    button.textContent = "Starting ...";
  }
  let answer;
  try {
    answer = await api("/api/start", {command, time_limit: limit, ...(body.input ? {input: body.input} : {})});
  } catch (error) {
    answer = {error: "no answer from the server"};
  }
  if (button) {
    button.disabled = false;
    button.textContent = label;
  }
  if (answer.error || !answer.name) {
    say(`Could not start: ${answer.error || "the server named no run"}`, "stop", button);
    return false;
  }
  say(`${commandLabel(command)} started${limit ? ` with ${limitWord(limit)}` : ""}: its progress is shown above.`, "ok", button);
  S.pinned = "";
  await pollNow();
  reveal("#progress");
  return true;
}

/* "Add U1 and run again": BUILDER-A's prepared copy with the missing parts added (your board is never written), then the run on it */
async function prepareAndRun(action, run, button) {
  const refs = ((action.args || {}).refs || []).map(String);
  if (runningRun()) {
    say("A run is going already: wait for it, or stop it first.", "warn", button);
    return;
  }
  const label = button ? button.textContent : "";
  if (button) {
    button.disabled = true;
    button.textContent = `Adding ${refList(refs, 4)} to a copy ...`;
  }
  const base = run.name ? runInput(S.details[run.name]) : "";
  const answer = await PANEL_CONTEXT.api("/api/ext/prepare", {refs, ...(action.args && action.args.lib_ids ? {lib_ids: action.args.lib_ids} : {}),
    ...(base ? {base} : {})});
  if (button) {
    button.disabled = false;
    button.textContent = label;
  }
  const path = answer && (answer.path || answer.input || answer.board);
  if (!path) {
    say(`${refList(refs, 4)} could not be added to a copy: ${(answer && (answer.message || answer.error)) || "no answer"}. `
      + "In KiCad: Tools > Update PCB from Schematic (F8), save the board, and run again.", "stop", button);
    return;
  }
  say(answer.message || `${refList(refs, 4)} added to a copy of your board; the run starts on that copy.`, "ok", button);
  await startAgain({command: action.command || run.command || S.ui.command, time_limit: action.time_limit ?? run.time_limit, input: path}, button);
}

/* "Show on board": the parts are marked on every board picture and the After picture scrolls into view */
function showOnBoard(refs, button) {
  const list = [...new Set((refs || []).map(String))];
  if (!list.length) {
    return;
  }
  S.shown = new Set(list);
  const target = $("#r-after") || $("#r-before") || $("#now-pic");
  lightPictures();
  if (target) {
    target.closest("figure").scrollIntoView({behavior: "smooth", block: "center"});
  }
  const found = [...document.querySelectorAll("svg.pic [data-ref]")].some(node => S.shown.has(node.getAttribute("data-ref")));
  say(found ? `${refList(list, 6)} ${list.length === 1 ? "is" : "are"} marked on the board pictures (a dashed box).`
    : `${refList(list, 6)} ${list.length === 1 ? "is" : "are"} not on the board pictures - ${list.length === 1 ? "it is" : "they are"} not on the board.`,
  found ? "info" : "warn", button);
}

/* Put the run's new tracks into the board open in KiCad (BUILDER-A's /api/ext/push; one Undo in KiCad takes it back) */
async function loadPush(run) {
  const answer = await PANEL_CONTEXT.api(`/api/ext/push?name=${enc(run.name)}`);
  const box = $("#r-push");
  const shown = shownRun();
  if (!box || !shown || shown.name !== run.name || !answer || answer.error) {
    return;
  }
  if (answer.can) {
    const summary = answer.changes && answer.changes.summary ? answer.changes.summary : "";
    box.innerHTML = `<button data-act="push" data-name="${esc(run.name)}" title="One Undo in KiCad takes it back">`
      + `${esc(titleCase(answer.label || "Put the new tracks into the open board"))}</button>`;
    if (summary && $("#r-push-said")) {
      $("#r-push-said").innerHTML = `<div class="hint push-why">Into the board open in KiCad: ${esc(summary)} (one Undo in KiCad takes it back).</div>`;
    }
  } else if (answer.why && $("#r-push-said")) {
    $("#r-push-said").innerHTML = `<div class="hint push-why">Putting the tracks into the open board: not for this run - ${esc(answer.why)}.</div>`;
  }
}

async function pushRun(button) {
  const name = button.dataset.name;
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "Putting the tracks into the board ...";
  const answer = await PANEL_CONTEXT.api("/api/ext/push", {name});
  button.disabled = false;
  button.textContent = label;
  const level = answer.error ? "stop" : levelOf(answer.level || (answer.pushed ? "ok" : "warn"));
  const said = answer.error ? `Not put into the board: ${answer.error}` : (answer.said || (answer.pushed ? "Done." : "Nothing was put into the board."));
  const box = $("#r-push-said");
  if (box) {
    box.innerHTML = card({level, title: said, text: answer.meaning || ""});
  }
  toast(said);
}

/* ---------------------------------------------------------------------------------------------- result actions */
/* ROUND UI-2 (C-925): what the run changed against its input (BUILDER-A's /api/ext/changes) - one line, the lists folded */
function partChange(part) {
  const words = [];
  if (part.added) {
    words.push("added");
  } else if (part.removed) {
    words.push("removed");
  } else {
    if (Number(part.moved_mm)) {
      words.push(`moved ${round(part.moved_mm)} mm`);
    }
    if (part.rotated && Number(part.turned_deg)) {
      words.push(`turned ${Math.abs(Math.round(Number(part.turned_deg)))}°`);
    }
    if (part.flipped) {
      words.push("to the other side");
    }
  }
  return `${part.ref}: ${words.join(", ") || "unchanged"}`;
}

function changesHtml(run) {
  const changes = S.changes[run.name];
  if (!changes || changes.loading) {
    return '<div class="changes"><b>What changed:</b> <span class="loading">reading ...</span></div>';
  }
  if (changes.error) {
    return "";
  }
  const parts = (Array.isArray(changes.parts) ? changes.parts : []).filter(part => part && part.ref);
  const tracks = changes.tracks || {};
  const vias = changes.vias || {};
  const nets = tracks.by_net && typeof tracks.by_net === "object" ? Object.entries(tracks.by_net) : [];
  const zones = changes.zones || {};
  const rules = (Array.isArray(changes.rules) ? changes.rules : []).map(fabWords).filter(Boolean);
  const drc = changes.drc || {};
  const blocks = [];
  if (parts.length) {
    blocks.push(`<div class="ch-lab">Parts (${parts.length})</div><div class="nets">${parts.map(part => `<span class="chip">${esc(partChange(part))}</span>`).join("")}</div>`);
  }
  if (Number(tracks.added) || Number(tracks.removed) || Number(vias.added) || Number(vias.removed)) {
    const each = nets.map(([net, count]) => {
      const added = Number((count || {}).added) || 0;
      const removed = Number((count || {}).removed) || 0;
      return `<span class="chip">${esc(net)}: ${added ? `+${added}` : ""}${added && removed ? " " : ""}${removed ? `-${removed}` : ""}</span>`;
    }).join("");
    blocks.push(`<div class="ch-lab">Copper: ${plural(Number(tracks.added) || 0, "track")} and ${plural(Number(vias.added) || 0, "via")} added, `
      + `${plural(Number(tracks.removed) || 0, "track")} and ${plural(Number(vias.removed) || 0, "via")} removed</div>`
      + `${each ? `<div class="nets">${each}</div>` : ""}`);
  }
  const zoneWords = [["refilled", "filled again"], ["added", "added"], ["removed", "removed"]]
    .filter(([key]) => (zones[key] || []).length).map(([key, word]) => `${word}: ${(zones[key] || []).map(fabWords).join(", ")}`);
  if (zoneWords.length) {
    blocks.push(`<div class="ch-lab">Copper zones</div><div>${esc(zoneWords.join(" · "))}</div>`);
  }
  blocks.push(`<div class="ch-lab">Design rules</div><div>${rules.length ? esc(rules.join(" · ")) : (changes.rules_changed ? "changed" : "not changed")}</div>`);
  if (changes.drc_text || drc.new !== undefined) {
    blocks.push(`<div class="ch-lab">KiCad's design check</div><div>${esc(changes.drc_text || `${drc.new} new, ${drc.already_there} already there`)}</div>`);
  }
  return `<details class="changes det" data-said><summary><b>What changed:</b> ${esc(changes.summary || "see the list")}</summary>`
    + `<div class="det-body">${blocks.join("")}${detailsBox(changes.details)}</div></details>`;
}

async function loadChanges(run) {
  const known = S.changes[run.name];
  if (known && (known.loading || !known.error || Date.now() - known.at < 30000)) {
    return;
  }
  S.changes[run.name] = {loading: true};
  const answer = await PANEL_CONTEXT.api(`/api/ext/changes?run=${enc(run.name)}`);
  S.changes[run.name] = answer && !answer.error && typeof answer === "object" ? answer : {error: (answer && answer.error) || "no answer", at: Date.now()};
  const box = $("#r-changes");
  const shown = shownRun();
  if (box && shown && shown.name === run.name) {
    box.innerHTML = changesHtml(run);
  }
}

/* "Make order files" (BUILDER-B's /api/ext/order): Gerbers, drill, positions and the parts list in one zip, made hidden by
   kicad-cli; the page follows the job and says what came out, with what to check */
function orderHtml(run, verdict) {
  const order = S.order[run.name] || {};
  const state = order.state || "none";
  const label = verdict.level === "ready" ? "Make order files" : "Make order files anyway";
  if (state === "working" || order.starting) {
    return `<div class="order" data-said><div class="order-head"><span class="spinner"></span><b>Making the order files</b>`
      + `<span class="hint">${esc(order.step || "starting ...")}</span><button data-act="order-stop" data-name="${esc(run.name)}">Stop</button></div>`
      + '<div class="said" hidden></div></div>';
  }
  if (state === "done" || state === "failed" || state === "stopped") {
    const level = state === "done" ? (order.level === "ready" ? "ok" : (order.level === "not_ready" ? "stop" : "warn")) : "stop";
    const word = state === "done" ? (level === "ok" ? "Made" : (level === "warn" ? "Made - check" : "Made - not ready")) : (state === "stopped" ? "Stopped" : "Failed");
    const list = order.files || [];
    const chip = file => `<span class="chip">${esc(file.name || file)}${file.bytes ? ` · ${Math.max(1, Math.round(Number(file.bytes) / 1024))} kB` : ""}</span>`;
    const zip = list.find(file => /\.zip$/i.test(String(file.name || file)));
    const files = (zip ? `<div class="order-zip">${icon("ok")}<span>The zip to send to your fab: <b>${esc(String(zip.name || zip).split("/").pop())}</b>`
      + " - in the order folder inside the run's folder.</span></div>" : "")
      + (list.length ? `<details class="r-all"><summary>Show the ${list.length} files</summary><div class="nets">${list.map(chip).join("")}</div></details>` : "");
    const warnings = (order.warnings || []).map(fabWords).filter(Boolean)
      .map(item => `<li class="t-warn">${icon("warn")}<span>${esc(item)}</span></li>`).join("");
    return `<div class="order t-${level}" data-said><div class="order-head"><span class="v-pill">${icon(level === "ok" ? "ok" : level)}<b>${esc(word)}</b></span>`
      + `<span>${esc(order.title || "")}</span></div>${files}`
      + `${warnings ? `<ul class="fab-list">${warnings}</ul>` : ""}<div class="buttons-row">`
      + `<button data-act="order" data-name="${esc(run.name)}">Make them again</button></div>`
      + `<div class="said" hidden></div>${detailsBox([...(order.zip ? [`zip: ${order.zip}`] : []), ...(order.folder ? [`folder: ${order.folder}`] : []), ...(order.details || [])])}</div>`;
  }
  return `<div class="order" data-said><div class="order-head"><button class="${verdict.level === "ready" ? "primary" : ""}" data-act="order" `
    + `data-name="${esc(run.name)}">${esc(label)}</button><span class="hint">${esc(order.title || "Gerbers, drill, positions and the parts list, in one zip - for your fab.")}</span></div>`
    + '<div class="said" hidden></div></div>';
}

function drawOrder(run) {
  const box = $("#r-order");
  const shown = shownRun();
  if (box && shown && shown.name === run.name) {
    box.innerHTML = orderHtml(run, verdictOf(run, S.details[run.name]));
  }
}

async function loadOrder(run, again) {
  const known = S.order[run.name];
  if (known && !again && (known.state !== "working")) {
    return;
  }
  const answer = await PANEL_CONTEXT.api(`/api/ext/order?run=${enc(run.name)}`);
  if (answer && !answer.error) {
    S.order[run.name] = answer;
  } else if (!known) {
    S.order[run.name] = {state: "none", error: (answer && answer.error) || ""};
  }
  drawOrder(run);
  if ((S.order[run.name] || {}).state === "working") {
    setTimeout(() => loadOrder(run, true), 1500);
  }
}

async function makeOrder(runName, button) {
  const run = S.runs.find(entry => entry.name === runName) || shownRun();
  if (!run) {
    return;
  }
  S.order[run.name] = {...(S.order[run.name] || {}), starting: true, state: "working", step: "starting ..."};
  drawOrder(run);
  const box = $("#r-order");
  if (box) {
    box.scrollIntoView({behavior: "smooth", block: "center"});
  }
  const answer = await PANEL_CONTEXT.api("/api/ext/order", {run: run.name});
  if (answer && answer.error) {
    S.order[run.name] = {state: "failed", title: `The order files could not be started: ${answer.error}`, details: answer.details || []};
    drawOrder(run);
    return;
  }
  S.order[run.name] = {...(answer || {}), state: (answer && answer.state) || "working"};
  drawOrder(run);
  setTimeout(() => loadOrder(run, true), 1200);
}

async function stopOrder(runName) {
  const run = S.runs.find(entry => entry.name === runName) || shownRun();
  if (!run) {
    return;
  }
  await PANEL_CONTEXT.api("/api/ext/order", {run: run.name, do: "stop"});
  loadOrder(run, true);
}

/* a click on a part of a board picture: why it is where it is - its group, the group's main part and how far from it,
   over the edge or not, how far pcbx moved it, pcbx's own note about it */
function partWhy(ref, svg) {
  const run = shownRun();
  const selector = `[data-ref="${CSS.escape(ref)}"][data-block]`;
  const node = svg.querySelector(`g${selector}`) || svg.querySelector(selector) || svg.querySelector(`[data-ref="${CSS.escape(ref)}"]`);
  if (!node) {
    return "";
  }
  const block = node.getAttribute("data-block") || "";
  const anchor = node.getAttribute("data-anchor") || "";
  const edge = node.getAttribute("data-edge") || (svg.querySelector(`[data-ref="${CSS.escape(ref)}"][data-edge]`) || {getAttribute: () => ""}).getAttribute("data-edge");
  const extras = run ? S.extras[run.name] || {} : {};
  const group = block ? blockTitle(extras, {id: block, anchor}) : "";
  const words = [];
  if (group && /^kept/i.test(group)) {
    words.push(`${ref} was kept where it was (locked or fixed in KiCad)`);
  } else if (group) {
    let place = `${ref} belongs to ${group.replace(/^Group/, "the group")}`;
    if (anchor && anchor !== ref) {
      const other = svg.querySelector(`g[data-ref="${CSS.escape(anchor)}"][data-block]`) || svg.querySelector(`[data-ref="${CSS.escape(anchor)}"]`);
      const view = svg.viewBox && svg.viewBox.baseVal;
      const frame = svg.getBoundingClientRect();
      if (other && view && view.width && frame.width) {
        const one = node.getBoundingClientRect();
        const two = other.getBoundingClientRect();
        const pixels = Math.hypot((one.left + one.width / 2) - (two.left + two.width / 2), (one.top + one.height / 2) - (two.top + two.height / 2));
        place += `; it sits ${round(pixels * view.width / frame.width)} mm from ${anchor}, the group's main part`;
      } else {
        place += `, whose main part is ${anchor}`;
      }
    } else if (anchor === ref) {
      place += `; it is the group's main part - the other parts are placed round it`;
    }
    words.push(place);
  } else {
    words.push(`${ref} is in no group of this run`);
  }
  if (edge === "over") {
    words.push("its outline (courtyard) sticks out over the board edge");
  } else if (edge === "off") {
    words.push("it lies off the board");
  }
  const changes = run ? S.changes[run.name] : null;
  const moved = changes && Array.isArray(changes.parts) ? changes.parts.find(part => part.ref === ref) : null;
  if (moved && (Number(moved.moved_mm) || moved.rotated || moved.flipped || moved.added)) {
    words.push(`pcbx ${partChange(moved).replace(`${ref}: `, "").replace(/^moved/, "moved it").replace(/^added/, "added it")}`);
  }
  const detail = run ? S.details[run.name] : null;
  const note = detail && detail.result ? (detail.result.deviations_plain || []).find(entry => entry.part === ref) : null;
  return `${capital(words.join("; "))}.${note ? ` pcbx's note: ${note.plain}` : ""}`;
}

function showPartWhy(ref, svg) {
  const line = $("#r-part");
  const said = partWhy(ref, svg);
  if (!said) {
    return;
  }
  S.shown = new Set([ref]);
  lightPictures();
  if (line) {
    line.hidden = false;
    line.className = "said t-info";
    line.innerHTML = `${icon("info")}<span>${esc(said)}</span>`;
    line.scrollIntoView({behavior: "smooth", block: "nearest"});
  } else {
    toast(said);
  }
}

/* ---------------------------------------------------------------------------------------------- history */
/* the log's last words in a user's words (the list of runs: until the server judges every run) */
function plainVerdict(text) {
  return cleanVerdict(text)
    .replace(/\s*\(see [^)]*\)/gi, "")
    .replace(/gate passed/gi, "KiCad's design check: no errors")
    .replace(/gate failed/gi, "KiCad's design check found errors")
    .replace(/nothing open/gi, "every connection routed")
    .replace(/open connections or failed checks/gi, "connections not routed or checks that found something")
    .replace(/\b[\w-]+\.(csv|json|txt|log)\b/gi, "")
    .replace(/\s{2,}/g, " ")
    .trim();
}

function judgedOf(run) {
  const detail = S.details[run.name];
  if (detail && run.state !== "running" && !detail.error) {
    return verdictOf(run, detail);
  }
  return run.judged && VERDICT_LOOK[run.judged.level] ? run.judged : null;
}

function badge(run) {
  if (run.state === "running") {
    return '<span class="badge t-run"><span class="spinner"></span>Running</span>';
  }
  const judged = judgedOf(run);
  if (judged) {
    const look = VERDICT_LOOK[judged.level] || VERDICT_LOOK.check;
    const warns = (judged.reasons || []).filter(reason => reason.level === "warn").length;
    const word = judged.word || (judged.level === "check" && warns ? `Check ${plural(warns, "thing")}` : look.word);
    return `<span class="badge t-${look.tone}">${icon(look.icon)}${esc(word)}</span>`;
  }
  if (run.state === "stopped") {
    return `<span class="badge t-stop">${icon("stopped")}Stopped</span>`;
  }
  if (run.state === "failed" || run.state === "unknown") {
    return `<span class="badge t-stop">${icon("stop")}Failed</span>`;
  }
  return '<span class="badge plain">Finished</span>';
}

function renderHistory() {
  const shown = shownRun();
  const key = JSON.stringify([S.runs.map(run => [run.name, run.state, Math.round(run.seconds || 0), run.verdict, Boolean(judgedOf(run))]),
    shown && shown.name]);
  if (!changed("history", key)) {
    return;
  }
  $("#history-meta").textContent = S.runs.length ? `${plural(S.runs.length, "run")} · each one a copy in pcbx_out beside your board` : "";
  const body = $("#history-body");
  if (!S.runs.length) {
    body.innerHTML = '<div class="empty">No run yet. Choose what to run above and press Start.</div>';
    return;
  }
  body.innerHTML = `<div class="table-wrap"><table class="data hist"><thead><tr><th>When</th><th>What</th><th>Result</th>`
    + `<th class="n">Time</th><th>What it says</th></tr></thead><tbody>${S.runs.map(run => {
      const judged = judgedOf(run);
      const says = run.state === "running" ? ((run.progress || {}).stage || "running")
        : (judged && judged.title ? verdictTitle(judged, (judged.reasons || []).filter(reason => reason.level === "warn").length)
          : plainVerdict(run.verdict) || "");
      return `<tr data-act="pick" data-name="${esc(run.name)}" class="${shown && run.name === shown.name ? "sel" : ""}">`
        + `<td>${esc(when(run.started))}</td><td>${esc(commandLabel(run.command))}</td><td>${badge(run)}</td>`
        + `<td class="n">${Number(run.seconds) || run.state === "running" ? clock(run.seconds) : "-"}</td>`
        + `<td class="v">${esc(says)}</td></tr>`;
    }).join("")}</tbody></table></div>`;
}

function pickRun(name) {
  const run = S.runs.find(entry => entry.name === name);
  if (!run) {
    return;
  }
  if (run.state === "running") {
    reveal("#progress");
    return;
  }
  S.pinned = name;
  renderResult();
  renderHistory();
  pcbx.select("result");
  pollNow();
}

/* ---------------------------------------------------------------------------------------------- values */
async function loadValues(command) {
  if (S.values[command] && !S.values[command].error) {
    renderValues();
    return;
  }
  S.values[command] = {loading: true};
  renderValues();
  let answer;
  try {
    answer = await api(`/api/values?command=${enc(command)}`);
  } catch (error) {
    answer = {error: "no answer from the server"};
  }
  S.values[command] = Array.isArray(answer) ? answer : {error: (answer && answer.error) || "the answer holds no values"};
  renderValues();
}

function valueText(entry) {
  if (entry.shown) {
    return String(entry.shown);
  }
  if (entry.value === null || entry.value === undefined) {
    return "";
  }
  const value = typeof entry.value === "object" ? JSON.stringify(entry.value) : String(entry.value);
  return `${value}${entry.unit ? ` ${entry.unit}` : ""}`;
}

function renderValues() {
  const body = $("#values-body");
  const toggle = $("#values-toggle");
  body.hidden = !S.valuesOpen;
  toggle.textContent = S.valuesOpen ? "Hide" : "Show";
  if (!S.valuesOpen) {
    return;
  }
  const command = S.ui.command;
  const found = S.values[command];
  const box = $("#values-table");
  const count = $("#values-count");
  $("#values-meta").textContent = `for ${commandLabel(command)}: every value pcbx calculates for this board, with its reason`;
  if (!found || found.loading) {
    count.textContent = "";
    box.innerHTML = '<div class="loading">pcbx works the values out (a few seconds) ...</div>';
    return;
  }
  if (found.error) {
    count.textContent = "";
    box.innerHTML = `<div class="empty">The values could not be worked out: ${esc(found.error)}. Save the board in KiCad and press Refresh - `
      + "Values asks again.</div>";
    return;
  }
  const words = S.valuesFilter.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const fits = entry => words.every(word => `${entry.name} ${valueText(entry)} ${entry.why || ""} ${entry.group || ""} ${entry.what || ""}`
    .toLowerCase().includes(word));
  const notes = found.filter(entry => entry.group === "Notes" && fits(entry));
  const rows = found.filter(entry => entry.group !== "Notes" && (!S.valuesOwn || entry.board) && fits(entry));
  rows.sort((a, b) => Number(Boolean(b.board)) - Number(Boolean(a.board)));
  const shown = rows.slice(0, S.valuesLimit);
  const own = found.filter(entry => entry.board && entry.group !== "Notes").length;
  count.textContent = `${rows.length} shown · ${own} of this board · ${found.length} in all`;
  const groups = new Map();
  for (const entry of shown) {
    const group = entry.group || "Other";
    if (!groups.has(group)) {
      groups.set(group, []);
    }
    groups.get(group).push(entry);
  }
  const noteHtml = notes.map(entry => `<div class="value-note">${icon("warn")}<span>${inline(entry.why || entry.name)}</span></div>`).join("");
  const tableHtml = shown.length ? `<div class="table-wrap"><table class="data values"><thead><tr><th>Name</th><th>Value</th><th>Why</th>`
    + `<th>From</th></tr></thead><tbody>${[...groups].map(([group, entries]) => `<tr class="group"><td colspan="4">${esc(group)}</td></tr>`
    + entries.map(entry => {
      const items = (Array.isArray(entry.items) ? entry.items : []).map(item => (typeof item === "string" ? item : fabWords(item))).filter(Boolean);
      const list = items.length > 1 ? `<details class="r-all"><summary>Show the ${items.length}</summary><div class="nets">`
        + `${items.map(item => `<span class="chip">${esc(item)}</span>`).join("")}</div></details>` : "";
      return `<tr><td title="${esc(entry.what || "")}">${esc(entry.name)}</td><td class="val">${esc(valueText(entry))}</td>`
        + `<td>${inline(entry.why || "")}${list}${detailsBox(entry.details)}</td><td class="parts">${esc(entry.origin || "")}</td></tr>`;
    }).join("")).join("")}</tbody></table></div>`
    : '<div class="empty">No value fits the search.</div>';
  const more = rows.length > shown.length
    ? `<div class="more"><button data-act="values-more">Show ${Math.min(300, rows.length - shown.length)} more of ${rows.length - shown.length}</button></div>` : "";
  box.innerHTML = noteHtml + tableHtml + more;
}

/* ---------------------------------------------------------------------------------------------- the clock of the page */
let pollTimer = 0;
let polling = false;

async function loadDetail(run) {
  const known = S.details[run.name];
  const key = `${run.state}|${run.seconds}`;
  if (known && run.state !== "running" && known._key === key) {
    return;
  }
  if (known && run.state === "running" && Date.now() - known._at < 1500) {
    return;
  }
  try {
    const detail = await api(`/api/run?name=${enc(run.name)}`);
    if (detail && !detail.error) {
      detail._key = key;
      detail._at = Date.now();
      S.details[run.name] = detail;
    } else if (detail && detail.error && (!known || known.error)) {
      S.details[run.name] = {...run, error: detail.error, files: [], log: [], _key: `${key}|error`, _at: Date.now()};
    }
  } catch (error) {
    /* the next round asks again */
  }
}

function setOnline(online) {
  if (S.online !== online) {
    S.online = online;
    $("#offline").hidden = online;
  }
}

async function poll() {
  if (polling) {
    return;
  }
  polling = true;
  clearTimeout(pollTimer);
  let delay = 5000;
  try {
    const runs = await api("/api/runs");
    setOnline(true);
    S.runs = Array.isArray(runs) ? runs : [];
    const running = runningRun();
    const ended = S.wasRunning && (!running || running.name !== S.wasRunning) ? S.wasRunning : "";
    S.wasRunning = running ? running.name : "";
    if (ended && S.runs.some(run => run.name === ended)) {
      S.pinned = ended;
      S.endedNow = ended;
    }
    const shown = shownRun();
    await Promise.all([running, shown].filter(Boolean).map(loadDetail));
    if (shown) {
      loadExtras(shown);
    }
    renderAll();
    if (S.endedNow) {
      S.endedNow = "";
      pcbx.select("result");
    }
    delay = running ? 1000 : 5000;
  } catch (error) {
    setOnline(false);
    delay = 3000;
  } finally {
    polling = false;
    pollTimer = setTimeout(poll, document.hidden ? Math.max(delay, 15000) : delay);
  }
}

async function pollNow() {
  while (polling) {
    await sleep(50);
  }
  await poll();
}

function renderAll() {
  renderHeader();
  renderHealth();
  renderActions();
  updateStart();
  renderProgress();
  renderResult();
  renderHistory();
  renderLog();
  runPicture();
  updateStrip();
}

/* ---------------------------------------------------------------------------------------------- the notebook's tabs */
/* ROUND UI-3 (C-931): every part of the page is a tab of the notebook (kit.js), with its count like KiCad's DRC dialog.
   After Start the notebook shows Run; when the run ends, Result. A tab file with the same id takes a tab over. */
function boardBadge() {
  if (!S.facts) {
    return null;
  }
  const items = S.facts.items || [];
  const stops = items.filter(item => item.level === "stop").length;
  const warns = items.filter(item => item.level === "warn").length;
  return {count: stops + warns, level: stops ? "error" : (warns ? "warning" : "ok")};
}

function runBadge() {
  return runningRun() ? {level: "running"} : null;
}

function resultBadge() {
  const run = shownRun();
  const detail = run ? S.details[run.name] : null;
  if (!run || !detail) {
    return null;
  }
  const verdict = verdictOf(run, detail);
  const look = VERDICT_LOOK[verdict.level] || VERDICT_LOOK.check;
  const lines = reasonGroups((verdict.reasons || []).filter(reason => reason.level === "stop" || reason.level === "warn"));
  return {count: lines.length, level: look.tone};
}

function fabBadge() {
  const run = shownRun();
  const fab = run ? S.fab[run.name] : null;
  if (!fab || fab.loading || fab.error) {
    return null;
  }
  const problems = (fab.problems || []).filter(problem => problem && fabWords(problem));
  const stops = problems.filter(problem => !problem.level || problem.level === "stop").length;
  const warns = problems.filter(problem => problem.level === "warn").length;
  return {count: problems.length, level: stops ? "error" : (warns ? "warning" : "ok")};
}

function valuesShown() {
  if (!S.valuesOpen) {
    S.valuesOpen = true;
    renderValues();
    loadValues(S.ui.command);
  }
}

function toolsShown() {
  if (!S.tool && PANELS.length) {
    S.tool = PANELS[0].id;
  }
  renderTools();
}

function registerTabs() {
  const tabs = [
    {id: "board", title: "Board", order: 10, badge: boardBadge},
    {id: "run", title: "Run", order: 20, badge: runBadge, shown: () => {
      runPicture();
      refreshLive();
    }},
    {id: "result", title: "Result", order: 30, badge: resultBadge},
    {id: "pictures", title: "Pictures", order: 40},
    {id: "fab", title: "Fab", order: 50, badge: fabBadge},
    {id: "tools", title: "Tools", order: 60, shown: toolsShown},
    {id: "values", title: "Values", order: 70, shown: valuesShown},
    {id: "history", title: "History", order: 80, badge: () => ({count: S.runs.length})},
    {id: "log", title: "Log", order: 90, shown: () => renderLog(true)},
  ];
  pcbx.startTab = runningRun() ? "run" : "board";
  for (const spec of tabs) {
    pcbx.tab({...spec, builtin: true});
  }
}

/* the Log tab: the running run's log as it grows, else the shown run's */
function renderLog(force) {
  const pre = $("#log-body");
  if (!pre || (!force && pcbx.current && pcbx.current() !== "log" && !runningRun())) {
    return;
  }
  const run = runningRun() || shownRun();
  const detail = run ? S.details[run.name] || {} : {};
  const lines = run ? ((detail.log && detail.log.length) ? detail.log : (detail.output || []).filter(entry => !String(entry).startsWith("{"))) : [];
  $("#log-title").textContent = run ? `Log of ${commandLabel(run.command).toLowerCase()}` : "Log";
  $("#log-meta").textContent = run ? `${run.state === "running" ? "running, " : ""}started ${when(run.started)} · ${plural(lines.length, "line")}` : "";
  const html = run ? (logHtml(lines) || '<span class="t">No line yet</span>') : '<span class="t">No run yet: the log of a run shows here</span>';
  if (pre.dataset.html === html) {
    return;
  }
  pre.dataset.html = html;
  pre.innerHTML = html;
  if ($("#log-follow").checked) {
    pre.scrollTop = pre.scrollHeight;
  }
}

/* ---------------------------------------------------------------------------------------------- tool panels */
/*
 * Every tool beside the main run (Areas, Power, Fan-out, Lengths) is one file pcbx/ui/static/panels/<name>.js, listed by
 * GET /api/panels. It registers itself with
 *     pcbx.panel({id, title, order, render(container, ctx)})
 * and gets a tab under Tools; render runs once, when its tab is first shown. ctx:
 *     api(path, body)  GET (no body) or POST JSON to the page's server -> the answer (HTTP errors as {error})
 *     board            the board's path; boardName, out (its pcbx_out folder)
 *     theme            "light" or "dark", as the page shows now
 *     run(name)        shows that run of /api/runs in the page (progress or result) -> its /api/run answer
 *     facts            the health check as last read; toast(text), copy(text), esc(text), address(path) (with the token)
 */
const PANELS = [];

function currentTheme() {
  const theme = document.documentElement.getAttribute("data-theme");
  if (theme === "dark" || theme === "light") {
    return theme;
  }
  return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

async function showRun(name) {
  await pollNow();
  const run = S.runs.find(entry => entry.name === name);
  if (run && run.state === "running") {
    reveal("#progress");
  } else if (run) {
    S.pinned = name;
    renderResult();
    renderHistory();
    pcbx.select("result");
  }
  return api(`/api/run?name=${enc(name)}`);
}

const PANEL_CONTEXT = {
  api: async (path, body) => {
    try {
      return await api(path, body);
    } catch (error) {
      return {error: "no answer from the server"};
    }
  },
  get board() {
    return S.hello ? S.hello.board : "";
  },
  get boardName() {
    return S.hello ? S.hello.name : "";
  },
  get out() {
    return S.hello ? S.hello.out : "";
  },
  get theme() {
    return currentTheme();
  },
  get facts() {
    return S.facts;
  },
  run: name => showRun(name),
  set: options => setRunOptions(options || {}),
  start: () => startRun(),
  show: refs => showRefs(refs),
  get shown() {
    const run = shownRun();
    return run ? run.name : "";
  },
  get options() {
    const ui = S.ui;
    return {command: ui.command, limit: ui.limit, again: ui.again, againMode: ui.againMode, outline: ui.outline,
      input: ui.input || "", inputNote: ui.inputNote || "", inputRefs: [...(ui.inputRefs || [])]};
  },
  get runs() {
    return S.runs;
  },
  toast: message => toast(message),
  copy: text => copyText(text),
  esc: value => esc(value),
  address: path => address(path),
};

/* a tab's "Show on board": the Result tab shows those parts lit on its After picture (event pcbx:show, detail = refs) */
function showRefs(refs) {
  const list = [...new Set((refs || []).map(String))];
  S.shown = new Set(list);
  pcbx.select("result");
  lightPictures();
  if (RESULT.view) {
    RESULT.view.highlight(list, {centre: list.length > 0});
  }
  document.dispatchEvent(new CustomEvent("pcbx:show", {detail: list}));
  return list;
}

/* a tab's fix button sets what the next Start runs (BUILDER-A's Board tab): {input, inputNote, inputRefs} = pcbx's
   prepared copy; {again: true} | {outline: true} | {command} | {limit} = the Run options, as the Run tab shows them */
function setRunOptions(options) {
  const ui = S.ui;
  if (options.input !== undefined) {
    ui.input = String(options.input || "");
    ui.inputNote = String(options.inputNote || "");
    ui.inputRefs = Array.isArray(options.inputRefs) ? options.inputRefs.map(String) : [];
  }
  if (options.command && COMMANDS.some(entry => entry.id === options.command) && options.command !== ui.command) {
    ui.command = options.command;
    remember("command", ui.command);
    loadEstimate(ui.command);
  }
  if (options.again !== undefined) {
    ui.again = Boolean(options.again);
    if (ui.again && !PLACING.has(ui.command)) {
      ui.command = "all";
    }
  }
  if (options.outline !== undefined) {
    ui.outline = Boolean(options.outline);
    ui.outlineTouched = true;
    if (ui.outline && !PLACING.has(ui.command)) {
      ui.command = "all";
    }
  }
  if (options.limit !== undefined && Number.isFinite(Number(options.limit))) {
    ui.limit = Number(options.limit);
    ui.limitTouched = true;
  }
  S.startError = "";
  S.keys.actions = "";
  S.keys.health = "";
  renderActions();
  renderHealth();
  updateStrip();
  return PANEL_CONTEXT.options;
}

function registerPanel(spec) {
  if (!spec || !spec.id || typeof spec.render !== "function") {
    console.error("pcbx.panel: a panel needs an id and render(container, ctx)", spec);
    return;
  }
  const known = PANELS.findIndex(panel => panel.id === String(spec.id));
  if (known >= 0 && PANELS[known].container) {
    PANELS[known].container.remove();
  }
  const entry = {id: String(spec.id), title: String(spec.title || spec.id), order: Number(spec.order) || 0, render: spec.render,
    container: null, rendered: false};
  if (known >= 0) {
    PANELS.splice(known, 1, entry);
  } else {
    PANELS.push(entry);
  }
  PANELS.sort((a, b) => a.order - b.order || a.title.localeCompare(b.title));
  renderTools();
}

window.pcbx = Object.assign(window.pcbx || {}, {panel: registerPanel});

function panelFailed(panel, error) {
  console.error(error);
  panel.container.insertAdjacentHTML("afterbegin", card({level: "stop", title: `The ${panel.title} panel failed`,
    text: String((error && error.message) || error), fix: "Press F5 to load the page again; the rest of the page works without this panel."}));
}

function renderTools() {
  if (!PANELS.length) {
    $("#tools-meta").textContent = "No tools yet: they show here as pages, like KiCad's Board Setup";
    return;
  }
  let selected = S.tool || "";
  if (selected && !PANELS.some(panel => panel.id === selected)) {
    selected = "";
  }
  S.tool = selected;
  const page = PANELS.find(panel => panel.id === selected);
  $("#tools-meta").textContent = page ? "" : "Pick a tool on the left: nothing is read or run until you do";
  $("#tools-meta").hidden = Boolean(page);
  $("#tools-tabs").innerHTML = PANELS.map(panel => `<button data-act="tool" data-id="${esc(panel.id)}" role="option" `
    + `aria-selected="${panel.id === selected}">${esc(panel.title)}</button>`).join("");
  const body = $("#tools-body");
  for (const panel of PANELS) {
    if (!panel.container) {
      panel.container = document.createElement("div");
      panel.container.className = "tool-body";
      panel.container.dataset.panel = panel.id;
      body.appendChild(panel.container);
    }
    panel.container.hidden = panel.id !== selected;
    if (panel.id === selected && !panel.rendered) {
      panel.rendered = true;
      try {
        const answer = panel.render(panel.container, PANEL_CONTEXT);
        if (answer && typeof answer.catch === "function") {
          answer.catch(error => panelFailed(panel, error));
        }
      } catch (error) {
        panelFailed(panel, error);
      }
    }
  }
}

/* show a tool's tab (and scroll to it when asked) */
function openTool(id, scroll) {
  if (!PANELS.some(panel => panel.id === id)) {
    return;
  }
  S.tool = id;
  renderTools();
  if (scroll) {
    reveal("#tools");
  }
}

async function loadPanels() {
  for (const queued of window.pcbxPanels || []) {
    registerPanel(queued);
  }
  window.pcbxPanels = [];
  let list = [];
  try {
    const answer = await api("/api/panels");
    list = Array.isArray(answer) ? answer : [];
  } catch (error) {
    list = [];
  }
  for (const path of list) {
    if (!/^\/static\/panels\/[\w.-]+\.js$/.test(String(path))) {
      continue;
    }
    const script = document.createElement("script");
    script.src = address(path);
    script.async = false;
    script.onerror = () => console.error(`pcbx: the panel ${path} did not load`);
    document.head.appendChild(script);
  }
}


/* ---------------------------------------------------------------------------------------------- toolbar and status bar */
/* ROUND UI-3 (C-931): the toolbar always shows what to run, the time limit and Start (or Stop while a run runs); the
   status bar says the run's state in one line, or the last verdict with its pill. Both are drawn every second. */
function syncSelect(box, options, value) {
  if (!box) {
    return;
  }
  if (box.dataset.options !== options) {
    box.dataset.options = options;
    box.innerHTML = options;
  }
  if (box.value !== String(value)) {
    box.value = String(value);
  }
}

function renderToolbar() {
  const ui = S.ui;
  const command = COMMANDS.find(entry => entry.id === ui.command) || COMMANDS[COMMANDS.length - 1];
  const commandBox = $("#tb-command");
  syncSelect(commandBox, COMMANDS.map(entry => `<option value="${entry.id}">${esc(entry.label)}</option>`).join(""), command.id);
  if (commandBox) {
    commandBox.title = command.help;
  }
  const timed = TIMED.has(command.id);
  const limitField = $("#tb-limit-field");
  if (limitField) {
    limitField.hidden = !timed;
  }
  if (timed) {
    const limits = limitChoices();
    const value = limits.some(([seconds]) => seconds === ui.limit) ? ui.limit : limits[0][0];
    syncSelect($("#tb-limit"), limits.map(([seconds, word]) => `<option value="${seconds}">${esc(word)}</option>`).join(""), value);
    $("#tb-limit").title = (S.estimates[ui.command] || {}).why || "pcbx plans its stages to end within this time";
  }
  const running = runningRun();
  const start = $("#tb-start");
  const stop = $("#tb-stop");
  const formStart = $("#start");
  start.hidden = Boolean(running);
  stop.hidden = !running;
  $("#tb-command").disabled = Boolean(running);
  $("#tb-limit").disabled = Boolean(running);
  if (running) {
    const stopping = Boolean((running.progress || {}).stopping) || S.stopping === running.name;
    if (stopping) {
      stop.disabled = true;
      stop.textContent = "Stopping ...";
      stop.classList.remove("danger");
    } else if (S.stopArmed !== running.name && !stop.disabled) {
      stop.textContent = "Stop";
      stop.classList.remove("danger");
    }
    stop.title = `Stop ${commandLabel(running.command).toLowerCase()}: pcbx keeps what it did so far`;
    return;
  }
  stop.disabled = false;
  stop.textContent = "Stop";
  start.disabled = formStart ? formStart.disabled : true;
  start.textContent = S.starting ? "Starting ..." : "Start";
  start.title = (($("#start-note") || {}).textContent || "").trim();
}

function elapsedOf(run) {
  const started = Number(run.started);
  return started ? Math.max(Number(run.seconds) || 0, Date.now() / 1000 - started) : Number(run.seconds) || 0;
}

/* the run's state in one line: "Place + route · Placing parts 3 of 5 · 1:02 of 20:00 · about 2 min left" */
function runningLine(run) {
  const progress = run.progress || {};
  const stopping = Boolean(progress.stopping) || S.stopping === run.name;
  const parts = [commandLabel(run.command)];
  const detail = S.details[run.name] || {};
  const blocks = blockProgress(detail.log || []);
  const groupsTotal = Number(progress.blocks_total) || blocks.names.length;
  const groupsDone = Math.min(groupsTotal, Number(progress.blocks_done) || Object.keys(blocks.states).length);
  let stage = stopping ? "Stopping" : String(progress.stage || "Starting");
  if (!stopping && groupsTotal && /plac/i.test(stage)) {
    stage += ` ${Math.min(groupsTotal, groupsDone + 1)} of ${groupsTotal}`;
  } else if (!stopping && Number(progress.nets_total) && /rout/i.test(stage)) {
    stage += ` ${Math.min(Number(progress.nets_done) || 0, Number(progress.nets_total))} of ${progress.nets_total}`;
  }
  parts.push(stage);
  const elapsed = elapsedOf(run);
  const limit = Number(run.time_limit) || 0;
  parts.push(limit ? `${clock(elapsed)} of ${clock(limit)}` : clock(elapsed));
  const eta = S.eta && S.eta.run === run.name ? Math.max(0, S.eta.seconds - (Date.now() - S.eta.at) / 1000) : null;
  if (!stopping && eta !== null && !(limit && elapsed > limit)) {
    parts.push(eta < 60 ? "less than a minute left" : `about ${duration(60 * Math.round(eta / 60))} left`);
  } else if (limit && elapsed > limit) {
    parts.push("time limit reached: finishing the step it is on");
  }
  return parts;
}

function renderStatus() {
  if (!window.pcbx || !pcbx.statusLine) {
    return;
  }
  const running = runningRun();
  let html = "";
  if (running) {
    html = `${pcbx.ui.icon("running")}<span>${runningLine(running).map(esc).join(' <span class="sb-sep">·</span> ')}</span>`;
  } else {
    const run = shownRun();
    const detail = run ? S.details[run.name] : null;
    if (run && detail) {
      const verdict = verdictOf(run, detail);
      const look = VERDICT_LOOK[verdict.level] || VERDICT_LOOK.check;
      const warns = (verdict.reasons || []).filter(reason => reason.level === "warn").length;
      const word = verdict.word || (verdict.level === "check" && warns ? `Check ${plural(warns, "thing")}` : look.word);
      const title = verdictTitle(verdict, warns).replace(/[.\s]+$/, "");
      html = `${pcbx.ui.pill(look.tone, word).outerHTML}<span>${esc(commandLabel(run.command))} <span class="sb-sep">·</span> `
        + `${esc(when(run.started))}${title ? ` <span class="sb-sep">·</span> ${esc(title)}` : ""}</span>`;
    } else if (S.facts) {
      const stops = (S.facts.items || []).filter(item => item.level === "stop").length;
      const warns = (S.facts.items || []).filter(item => item.level === "warn").length;
      html = stops
        ? `${pcbx.ui.pill("error", `${plural(stops, "problem")} to fix`).outerHTML}<span>Before a run: see the Board tab</span>`
        : `${pcbx.ui.pill(warns ? "warning" : "ok", warns ? `${plural(warns, "warning")}` : "Ready").outerHTML}`
          + `<span>No run yet: choose what to run and press Start</span>`;
    } else {
      html = `<span>${S.factsError ? `The board could not be read: ${esc(S.factsError)}` : "Reading the board ..."}</span>`;
    }
  }
  pcbx.statusLine(html);
}

function updateStrip() {
  renderToolbar();
  renderStatus();
  if (window.pcbx && pcbx.badges) {
    pcbx.badges();
  }
}

let stripFrame = 0;
function stripSoon() {
  cancelAnimationFrame(stripFrame);
  stripFrame = requestAnimationFrame(updateStrip);
}

window.addEventListener("resize", stripSoon);

/* ---------------------------------------------------------------------------------------------- the picture viewer */
const VIEW = {scale: 1, x: 0, y: 0, dragging: false, fromX: 0, fromY: 0};

function applyView() {
  const transform = `translate(${VIEW.x}px, ${VIEW.y}px) scale(${VIEW.scale})`;
  $("#viewer-img").style.transform = transform;
  $("#viewer-svg").style.transform = transform;
}

/* a picture of the page, larger: its SVG copied (still lit by the selection and the legend) or its <img> */
function openViewer(holder) {
  const svg = holder.querySelector("svg");
  const img = holder.querySelector("img");
  if (!svg && !img) {
    return;
  }
  $("#viewer-title").textContent = holder.dataset.title || "";
  $("#viewer-stage").className = `viewer-stage ${holder.dataset.kind === "paper" ? "paper" : ""}`;
  const box = $("#viewer-svg");
  const picture = $("#viewer-img");
  box.innerHTML = "";
  box.hidden = !svg;
  picture.hidden = Boolean(svg);
  if (svg) {
    box.appendChild(svg.cloneNode(true));
  } else {
    picture.src = img.src;
  }
  VIEW.scale = 1;
  VIEW.x = 0;
  VIEW.y = 0;
  applyView();
  $("#viewer").hidden = false;
  if (svg) {
    requestAnimationFrame(() => lightSvg(box.querySelector("svg")));
  }
}

function closeViewer() {
  $("#viewer").hidden = true;
  $("#viewer-img").removeAttribute("src");
  $("#viewer-svg").innerHTML = "";
}

function installViewer() {
  const stage = $("#viewer-stage");
  stage.addEventListener("wheel", event => {
    event.preventDefault();
    const box = stage.getBoundingClientRect();
    const pointX = event.clientX - box.left - box.width / 2;
    const pointY = event.clientY - box.top - box.height / 2;
    const scale = Math.min(40, Math.max(0.5, VIEW.scale * Math.exp(-event.deltaY * 0.0015)));
    const factor = scale / VIEW.scale;
    VIEW.x = pointX - (pointX - VIEW.x) * factor;
    VIEW.y = pointY - (pointY - VIEW.y) * factor;
    VIEW.scale = scale;
    applyView();
  }, {passive: false});
  stage.addEventListener("pointerdown", event => {
    VIEW.dragging = true;
    VIEW.fromX = event.clientX - VIEW.x;
    VIEW.fromY = event.clientY - VIEW.y;
    stage.setPointerCapture(event.pointerId);
    stage.classList.add("dragging");
  });
  stage.addEventListener("pointermove", event => {
    if (VIEW.dragging) {
      VIEW.x = event.clientX - VIEW.fromX;
      VIEW.y = event.clientY - VIEW.fromY;
      applyView();
    }
  });
  const release = () => {
    VIEW.dragging = false;
    stage.classList.remove("dragging");
  };
  stage.addEventListener("pointerup", release);
  stage.addEventListener("pointercancel", release);
  stage.addEventListener("dblclick", () => {
    VIEW.scale = 1;
    VIEW.x = 0;
    VIEW.y = 0;
    applyView();
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !$("#viewer").hidden) {
      closeViewer();
    }
  });
}

/* ---------------------------------------------------------------------------------------------- what a click does */
const ACTS = {
  command(target) {
    S.ui.command = target.dataset.value;
    S.startError = "";
    remember("command", S.ui.command);
    renderActions();
    loadEstimate(S.ui.command);
    if (S.valuesOpen) {
      loadValues(S.ui.command);
    }
  },
  limit(target) {
    S.ui.limit = Number(target.dataset.value);
    S.ui.limitTouched = true;
    renderActions();
  },
  again(target) {
    S.ui.again = target.checked;
    renderActions();
    renderHealth();
  },
  "again-all"(target) {
    S.ui.againMode = target.checked ? "all" : "parts";
    S.ui.againTouched = true;
  },
  "again-mode"(target) {
    S.ui.againMode = target.value;
    S.ui.againTouched = true;
  },
  "outline-on"(target) {
    S.ui.outline = target.checked;
    S.ui.outlineTouched = true;
    renderActions();
  },
  "place-again"() {
    S.ui.again = true;
    if (!PLACING.has(S.ui.command)) {
      S.ui.command = "all";
    }
    renderActions();
    renderHealth();
    reveal("#actions");
  },
  outline() {
    S.ui.outline = true;
    S.ui.outlineTouched = true;
    if (!PLACING.has(S.ui.command)) {
      S.ui.command = "all";
    }
    renderActions();
    reveal("#actions");
  },
  "goto-actions"() {
    reveal("#actions");
  },
  "goto-progress"() {
    reveal("#progress");
  },
  "goto-log"() {
    pcbx.select("log");
  },
  "result-order"(target) {
    const run = S.runs.find(entry => entry.name === target.dataset.name);
    const verdict = run && S.details[run.name] ? verdictOf(run, S.details[run.name]) : {level: ""};
    if (run && (verdict.level === "ready" || verdict.level === "check")) {
      makeOrder(run.name, target);
    }
    pcbx.select("fab");
  },
  start() {
    startRun();
  },
  stop(target) {
    stopRun(target);
  },
  pick(target) {
    pickRun(target.dataset.name);
  },
  open(target) {
    openRun(target.dataset.name, target.dataset.what, target);
  },
  "health-do"(target) {
    let action = {};
    try {
      action = JSON.parse(target.dataset.action || "{}");
    } catch (error) {
      action = {};
    }
    healthAction(action, target);
  },
  "input-clear"() {
    S.ui.input = "";
    S.ui.inputRefs = [];
    S.ui.inputNote = "";
    renderActions();
  },
  do(target) {
    let action = {};
    try {
      action = JSON.parse(target.dataset.action || "{}");
    } catch (error) {
      action = {};
    }
    runAction(action, target.dataset.name, target);
  },
  order(target) {
    makeOrder(target.dataset.name, target);
  },
  "order-stop"(target) {
    stopOrder(target.dataset.name);
  },
  "reveal-open"() {
    const box = $("#r-open-box");
    if (box) {
      box.open = true;
      box.scrollIntoView({behavior: "smooth", block: "start"});
    }
  },
  push(target) {
    pushRun(target);
  },
  "copy-report"(target) {
    copyReport(target.dataset.name, target);
  },
  async copy(target) {
    const copied = await copyText(target.dataset.text || "");
    toast(copied ? `Copied: ${target.dataset.text}` : "The clipboard refused.");
  },
  refresh() {
    loadFacts(true);
  },
  view(target) {
    openViewer(target);
  },
  "viewer-close"() {
    closeViewer();
  },
  "sch-page"(target) {
    turnPage(Number(target.dataset.step));
  },
  "sch-tab"(target) {
    showPage(Number(target.dataset.index));
  },
  "values-toggle"() {
    S.valuesOpen = !S.valuesOpen;
    renderValues();
    if (S.valuesOpen) {
      loadValues(S.ui.command);
    }
  },
  "values-own"(target) {
    S.valuesOwn = target.checked;
    S.valuesLimit = 300;
    renderValues();
  },
  "values-more"() {
    S.valuesLimit += 300;
    renderValues();
  },
  theme(target) {
    applyTheme(target.dataset.value, true);
  },
  tool(target) {
    S.tool = target.dataset.id;
    renderTools();
  },
  "tb-command"(target) {
    if (target.value !== S.ui.command) {
      ACTS.command({dataset: {value: target.value}});
    }
    updateStrip();
  },
  "tb-limit"(target) {
    ACTS.limit({dataset: {value: target.value}});
    updateStrip();
  },
  "tb-theme"(target) {
    applyTheme(target.value, true);
  },
  "goto-tool"(target) {
    openTool(target.dataset.id, true);
  },
  layer(target) {
    chooseLayer(target.dataset.value);
  },
  "log-all"(target) {
    S.ui.logAll = target.checked;
    S.logHtml = "";
    renderProgress();
  },
};

document.addEventListener("click", event => {
  const folded = event.target.closest(".card.compact");
  if (folded && !event.target.closest("button, a, input")) {
    folded.classList.toggle("open");
    return;
  }
  const part = event.target.closest ? event.target.closest('svg.pic[data-kind="board"] [data-ref]') : null;
  if (part && part.closest("#r-before, #r-after, #viewer-svg") && !part.closest("[data-legend]")) {
    showPartWhy(part.getAttribute("data-ref"), part.closest("svg"));
    if (part.closest("#viewer-svg")) {
      toast(partWhy(part.getAttribute("data-ref"), part.closest("svg")));
    }
    return;
  }
  const pointed = event.target.closest(POINTABLE);
  if (pointed) {
    const block = pointed.getAttribute("data-block") || "";
    S.pinnedBlock = S.pinnedBlock === block ? "" : block;
    pointAt(S.pinnedBlock || block);
    return;
  }
  const target = event.target.closest("[data-act]");
  if (!target || target.tagName === "INPUT" || target.tagName === "SELECT" || target.disabled) {
    return;
  }
  const act = ACTS[target.dataset.act];
  if (act) {
    act(target, event);
  }
});

document.addEventListener("change", event => {
  const target = event.target.closest("input[data-act], select[data-act]");
  const act = target ? ACTS[target.dataset.act] : null;
  if (act) {
    act(target, event);
  }
});

document.addEventListener("input", event => {
  if (event.target.id === "values-search") {
    S.valuesFilter = event.target.value;
    S.valuesLimit = 300;
    clearTimeout(S.valuesTimer);
    S.valuesTimer = setTimeout(renderValues, 150);
    return;
  }
  const target = event.target.closest("input[data-input]");
  if (target) {
    S.ui[target.dataset.input] = Number(target.value) || 0;
    updateStart();
  }
});

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    pollNow();
  }
});

/* a block pointed at in a legend (the page's, the pictures' own, the blocks table) is lit on every picture */
document.addEventListener("mouseover", event => {
  if (S.pinnedBlock) {
    return;
  }
  const pointed = event.target.closest ? event.target.closest(POINTABLE) : null;
  pointAt(pointed ? pointed.getAttribute("data-block") || "" : "");
});

/* ---------------------------------------------------------------------------------------------- start */
function boot() {
  applyTheme(remember("theme") || "auto", false);
  pcbx.context(PANEL_CONTEXT);
  registerTabs();
  runFrame();
  pcbx.start();
  installViewer();
  renderActions();
  api("/api/hello").then(hello => {
    if (hello && !hello.error) {
      S.hello = hello;
      renderHeader();
    }
  }).catch(() => setOnline(false));
  loadFacts(false);
  loadPages();
  loadPanels();
  pcbx.loadTabs();
  poll();
  setInterval(() => {
    tickClock();
    updateStrip();
  }, 1000);
  setInterval(refreshLive, 3000);
  setInterval(pollSelection, 1500);
}

boot();
