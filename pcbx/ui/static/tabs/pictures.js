/*
 * pcbx/ui/static/tabs/pictures.js - the Pictures tab (ROUND UI-3, BUILDER-B, B-831).
 *
 * Before / After / Schematic as sub-tabs over one picture pane (static/viewer.js: wheel zoom, drag pan, Zoom to Fit),
 * and at the right an Appearance panel as KiCad's: Layers / Objects / Groups, each row a visibility checkbox, a colour
 * swatch and a name. A click on a group's name lights its parts on the picture and moves the view to them; a click on
 * a part says what it is. The run is chosen in the bar (the newest run that placed or routed, until one is picked).
 * Other tabs may call pcbx.pictures.show({refs, which, run}) to show parts here.
 */
(function () {
  "use strict";

  const PICTURE_COMMANDS = new Set(["place", "route", "all"]);
  const COMMAND_WORDS = {place: "Place", route: "Route", all: "Place + route"};
  const LIVE_EVERY_MS = 5000;
  const LAYER_COLOURS = {
    "F.Cu": "#c83434", "B.Cu": "#4d7fc4", "In1.Cu": "#7fc87f", "In2.Cu": "#ce7d2c", "In3.Cu": "#4fcbcb",
    "In4.Cu": "#db628b", "In5.Cu": "#a7a5c6", "In6.Cu": "#28ccd9", "In7.Cu": "#e8b2a7", "In8.Cu": "#f2eda1",
    "In9.Cu": "#8dcb81", "In10.Cu": "#ed7c33", "In11.Cu": "#5bc3eb", "In12.Cu": "#f76f8e",
  };
  const BOARD_OBJECTS = [
    {key: "tracks", label: "Tracks", selector: '[data-id="tracks"]', colour: "#c83434"},
    {key: "vias", label: "Vias", selector: '[data-id="vias"]', colour: "#ececec"},
    {key: "pads", label: "Pads", selector: '[data-id="pads"]', colour: "#e3b72e"},
    {key: "zones", label: "Zones", selector: '[data-id="zones"]', colour: "#7a2d3a"},
    {key: "edge", label: "Board edge", selector: '[data-id="outline"]', colour: "#d0d2cd"},
    {key: "courtyards", label: "Courtyards", selector: '[data-id="parts"] > g > path', colour: "#ff26e2"},
    {key: "references", label: "References", selector: '[data-id="parts"] text', colour: "#f2eda1"},
    {key: "tints", label: "Group colours", selector: '[data-id="tints"]', colour: "#e69f00"},
    {key: "frames", label: "Group frames", selector: '[data-id="blocks"]', colour: "#56b4e9"},
    {key: "names", label: "Group names", selector: '[data-id="block-names"]', colour: "#f1f3f4"},
    {key: "new", label: "New copper glow", selector: '[data-id="new-copper"] > path:not([data-layer]), [data-id="vias"] > [data-new]',
      found: '[data-new]', colour: "#ffffff"},
    {key: "edge-marks", label: "Over the edge marks", selector: '[data-id="edge-marks"]', colour: "#ff4d3d"},
    {key: "areas", label: "Areas", selector: '[data-id="areas"]', colour: "#f0e442"},
    {key: "legend", label: "Legend in the picture", selector: '[data-id="legend"], [data-id="layer-key"]', colour: "#d0d2cd"},
  ];
  const SHEET_OBJECTS = [
    {key: "sheet-tints", label: "Group colours", selector: '[data-id="pcbx-blocks"]', colour: "#e69f00"},
    {key: "sheet-names", label: "Group names", selector: '[data-id="pcbx-block-names"]', colour: "#ffffff"},
    {key: "sheet-tags", label: "Group of each part", selector: '[data-id="pcbx-block-tags"]', colour: "#9aa0a6"},
    {key: "sheet-legend", label: "Legend in the picture", selector: '[data-id="pcbx-legend"]', colour: "#f5f4ef"},
  ];
  const OBJECTS = Object.fromEntries([...BOARD_OBJECTS, ...SHEET_OBJECTS].map(item => [item.key, item]));

  const STYLE = `
.pt{--pt-pane:var(--k-pane,#ffffff);--pt-dialog:var(--k-dialog,#f0f0f0);--pt-border:var(--k-border,#d9d9d9);
  --pt-outer:var(--k-outer,#adadad);--pt-text:var(--k-text,#000000);--pt-dim:var(--k-dim,#5a5a5a);
  --pt-sel:var(--k-sel,#cce8ff);--pt-sel-border:var(--k-sel-border,#99d1ff);--pt-primary:var(--k-primary,#0078d7);
  --pt-button:var(--k-btn,#e1e1e1);--pt-hover:var(--k-hover,#e5f3ff);
  display:flex;flex-direction:column;height:100%;min-height:0;min-width:0;box-sizing:border-box;padding:6px;
  font-size:12px;line-height:16px;color:var(--pt-text)}
.pt *{box-sizing:border-box}
.pt button,.pt select,.pt input{font:inherit;font-size:12px}
.pt-bar{display:flex;align-items:flex-end;flex:none;min-height:24px;border-bottom:1px solid var(--pt-outer);padding:0 0 0 2px}
.pt-tab{height:22px;margin:0 -1px -1px 0;padding:0 10px;border:1px solid var(--pt-outer);border-radius:2px 2px 0 0;
  background:var(--pt-dialog);color:var(--pt-text);cursor:pointer;position:relative}
.pt-tab:hover{background:var(--pt-hover)}
.pt-tab[aria-selected="true"]{background:var(--pt-pane);border-bottom-color:var(--pt-pane);height:24px;z-index:1}
.pt-tab:focus-visible{outline:1px dotted var(--pt-text);outline-offset:-4px}
.pt-gap{flex:1}
.pt-field{display:inline-flex;align-items:center;gap:5px;margin:0 0 2px 10px;white-space:nowrap}
.pt-field[hidden]{display:none}
.pt-field select{height:21px;max-width:300px;min-width:60px;padding:0 2px;border:1px solid var(--pt-outer);border-radius:0;
  background:var(--pt-pane);color:var(--pt-text)}
.pt-body{flex:1;display:flex;min-height:0;min-width:0;border:1px solid var(--pt-outer);border-top:0;background:var(--pt-pane);
  padding:5px;gap:5px}
.pt-view{flex:1;min-width:0;min-height:0;position:relative;border:1px solid var(--pt-border)}
.pt-empty{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;
  padding:16px;text-align:center;color:var(--pt-dim);background:var(--pt-dialog)}
.pt-empty[hidden]{display:none}
.pt-button{height:23px;padding:0 10px;border:1px solid var(--pt-outer);border-radius:2px;background:var(--pt-button);
  color:var(--pt-text);cursor:pointer}
.pt-button:hover{background:var(--pt-hover);border-color:var(--pt-primary)}
.pt-side{width:212px;flex:none;display:flex;flex-direction:column;min-height:0;border:1px solid var(--pt-border);
  background:var(--pt-pane)}
.pt-side-head{flex:none;padding:3px 6px;font-weight:600;border-bottom:1px solid var(--pt-border);background:var(--pt-dialog)}
.pt-side-tabs{flex:none;display:flex;border-bottom:1px solid var(--pt-border);background:var(--pt-dialog)}
.pt-side-tab{flex:1;height:22px;padding:0 4px;border:0;border-right:1px solid var(--pt-border);background:transparent;
  color:var(--pt-text);cursor:pointer}
.pt-side-tab:last-child{border-right:0}
.pt-side-tab:hover{background:var(--pt-hover)}
.pt-side-tab[aria-selected="true"]{background:var(--pt-pane);box-shadow:inset 0 -2px 0 var(--pt-primary)}
.pt-side-tab[hidden]{display:none}
.pt-list{flex:1;min-height:0;overflow:auto;padding:2px 0}
.pt-row{display:flex;align-items:center;gap:6px;height:22px;padding:0 6px;white-space:nowrap;cursor:default}
.pt-row:hover{background:var(--pt-hover)}
.pt-row.pt-on{background:var(--pt-sel);box-shadow:inset 0 0 0 1px var(--pt-sel-border)}
.pt-row input{margin:0;width:13px;height:13px;flex:none}
.pt-sw{width:14px;height:12px;flex:none;border:1px solid rgba(0,0,0,.45);border-radius:1px}
.pt-name{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis}
.pt-name.pt-link{cursor:pointer}
.pt-name.pt-link:hover{text-decoration:underline}
.pt-count{color:var(--pt-dim)}
.pt-say{padding:6px;color:var(--pt-dim);white-space:normal}
.pt-picked{flex:none;border-top:1px solid var(--pt-border);padding:5px 6px;min-height:40px;max-height:72px;overflow:auto;
  color:var(--pt-dim);white-space:normal}
.pt-picked b{color:var(--pt-text);font-weight:600}`;

  /* ------------------------------------------------------------------ the tab's state */
  const S = {
    ctx: null,
    root: null,
    view: null,
    runs: [],
    run: "",             // the run whose pictures are shown ("" = no run: the board as saved)
    chosen: false,       // the user picked the run (else the newest is followed)
    which: "after",      // before | after | schematic
    page: 0,
    pages: null,         // /api/schematic/pages
    side: "objects",     // layers | objects | groups
    hidden: new Set(["obj:legend", "obj:sheet-legend"]),
    group: "",           // the group whose parts are lit
    picked: null,        // {ref, title} of the part clicked
    timer: 0,
    loadedUrl: "",
  };

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[character]));
  }

  function installStyle() {
    if (document.getElementById("pcbx-pictures-css")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "pcbx-pictures-css";
    style.textContent = STYLE;
    document.head.appendChild(style);
  }

  function pictureMaker() {
    const ui = (window.pcbx && window.pcbx.ui) || {};
    return ui.picture || (window.pcbxViewer && window.pcbxViewer.picture) || null;
  }

  /* viewer.js, when the page has not loaded it (yet) */
  function needViewer() {
    if (pictureMaker()) {
      return Promise.resolve(pictureMaker());
    }
    return new Promise(resolve => {
      let script = document.querySelector('script[data-pcbx="viewer"]');
      if (!script) {
        script = document.createElement("script");
        const token = new URLSearchParams(location.search).get("t");
        script.src = "/static/viewer.js" + (token ? `?t=${encodeURIComponent(token)}` : "");
        script.dataset.pcbx = "viewer";
        document.head.appendChild(script);
      }
      script.addEventListener("load", () => resolve(pictureMaker()));
      script.addEventListener("error", () => resolve(null));
    });
  }

  function selectorOf(key) {
    const [kind, ...rest] = key.split(":");
    const name = rest.join(":");
    if (kind === "layer") {
      return `[data-layer="${CSS.escape(name)}"]`;
    }
    if (kind === "group") {
      return `[data-block="${CSS.escape(name)}"]:not([data-legend])`;
    }
    return OBJECTS[name] ? OBJECTS[name].selector : "";
  }

  /* ------------------------------------------------------------------ the runs */
  function runWords(run) {
    const started = Number(run.started) ? new Date(Number(run.started) * 1000) : null;
    const today = new Date();
    let when = run.started_at ? String(run.started_at).slice(0, 5) : "";
    if (started) {
      const clock = started.toTimeString().slice(0, 5);
      when = started.toDateString() === today.toDateString() ? clock
        : `${started.getDate()} ${started.toLocaleString("en-GB", {month: "short"})} ${clock}`;
    }
    const verdict = run.judged && run.judged.title ? String(run.judged.title).split(":")[0].replace(/\.$/, "") : "";
    const state = run.state === "running" ? "Running" : verdict || (run.state === "stopped" ? "Stopped" : "");
    return [COMMAND_WORDS[run.command] || run.command, when, state].filter(Boolean).join(" · ");
  }

  async function readRuns() {
    const answer = await S.ctx.api("/api/runs");
    S.runs = Array.isArray(answer) ? answer.filter(run => PICTURE_COMMANDS.has(run.command)) : [];
    const known = S.runs.some(run => run.name === S.run);
    if (!S.chosen || !known) {                    // follow the run the Result tab shows, else the newest finished
      const shown = S.ctx && typeof S.ctx.shown === "string" ? S.ctx.shown : "";
      const followed = S.runs.find(run => run.name === shown);
      const finished = S.runs.find(run => run.state !== "running" && (run.has || {})["run.json"]);
      S.run = (followed || finished || S.runs[0] || {}).name || "";
      S.chosen = S.chosen && known;
    }
  }

  async function readPages() {
    if (S.pages) {
      return;
    }
    const answer = await S.ctx.api("/api/schematic/pages");
    S.pages = Array.isArray(answer) ? answer : [];
    if (!S.pages.some(page => Number(page.index) === S.page)) {
      S.page = 0;
    }
  }

  function currentRun() {
    return S.runs.find(run => run.name === S.run) || null;
  }

  function urlOf(which) {
    const run = currentRun();
    const name = run ? encodeURIComponent(run.name) : "";
    if (which === "schematic") {
      return `/api/schematic.svg?page=${S.page}${name ? `&run=${name}` : ""}`;
    }
    if (!run) {
      return which === "before" ? "/api/board.svg" : "";
    }
    if (which === "before") {
      return `/api/board.svg?run=${name}&which=before`;
    }
    return `/api/board.svg?run=${name}&which=${run.state === "running" ? "live" : "after"}`;
  }

  /* ------------------------------------------------------------------ drawing the tab */
  function render(container, ctx) {
    installStyle();
    S.ctx = ctx;
    container.innerHTML = `
      <div class="pt" data-pictures>
        <div class="pt-bar" role="tablist" aria-label="Pictures">
          <button type="button" class="pt-tab" role="tab" data-which="before">Before</button>
          <button type="button" class="pt-tab" role="tab" data-which="after">After</button>
          <button type="button" class="pt-tab" role="tab" data-which="schematic">Schematic</button>
          <span class="pt-gap"></span>
          <label class="pt-field" data-field="page" hidden>Page <select data-pick="page"></select></label>
          <label class="pt-field" data-field="run">Run <select data-pick="run"></select></label>
        </div>
        <div class="pt-body">
          <div class="pt-view"><div class="pt-holder" style="position:absolute;inset:0"></div>
            <div class="pt-empty" hidden></div></div>
          <aside class="pt-side" aria-label="Appearance">
            <div class="pt-side-head">Appearance</div>
            <div class="pt-side-tabs" role="tablist" aria-label="Appearance">
              <button type="button" class="pt-side-tab" role="tab" data-side="layers">Layers</button>
              <button type="button" class="pt-side-tab" role="tab" data-side="objects">Objects</button>
              <button type="button" class="pt-side-tab" role="tab" data-side="groups">Groups</button>
            </div>
            <div class="pt-list"></div>
            <div class="pt-picked"></div>
          </aside>
        </div>
      </div>`;
    S.root = container.querySelector("[data-pictures]");
    S.root.addEventListener("click", onClick);
    S.root.addEventListener("change", onChange);
    S.root.addEventListener("keydown", onKey);
    sayPicked();
    return refresh();
  }

  function shown(container, ctx) {
    S.ctx = ctx || S.ctx;
    if (!S.root) {
      return render(container, ctx);
    }
    return refresh();
  }

  /* one refresh at a time: render and shown come together, a second ask runs once more after the first */
  let refreshing = null;
  let refreshAgain = false;

  function refresh() {
    if (refreshing) {
      refreshAgain = true;
      return refreshing;
    }
    refreshing = (async () => {
      do {
        refreshAgain = false;
        try {
          await Promise.all([readRuns(), readPages()]);
        } catch (problem) {
          console.error("pcbx pictures:", problem);
        }
        drawBar();
        await showPicture();
        keepLive();
      } while (refreshAgain);
    })().finally(() => {
      refreshing = null;
    });
    return refreshing;
  }

  function drawBar() {
    const run = currentRun();
    for (const tab of S.root.querySelectorAll(".pt-tab")) {
      const which = tab.dataset.which;
      tab.setAttribute("aria-selected", String(which === S.which));
      tab.tabIndex = which === S.which ? 0 : -1;
      if (which === "before") {
        tab.textContent = run ? "Before" : "Board";
        tab.title = run ? "The board the run started from" : "The board as saved";
      } else if (which === "after") {
        tab.textContent = run && run.state === "running" ? "Now" : "After";
        tab.title = run && run.state === "running" ? "The board as the run has it now" : "The board the run made, its new copper lit";
      } else {
        tab.title = "The schematic, the parts in their groups' colours";
      }
    }
    const runPick = S.root.querySelector('[data-pick="run"]');
    runPick.innerHTML = S.runs.length
      ? S.runs.map(entry => `<option value="${esc(entry.name)}"${entry.name === S.run ? " selected" : ""}>${esc(runWords(entry))}</option>`).join("")
      : '<option value="">No run yet</option>';
    runPick.disabled = !S.runs.length;
    const pages = Array.isArray(S.pages) ? S.pages : [];
    const pageField = S.root.querySelector('[data-field="page"]');
    pageField.hidden = S.which !== "schematic" || pages.length < 2;
    S.root.querySelector('[data-pick="page"]').innerHTML = pages.map(page => {
      const name = String(page.name || "").replace(/^\/|\/$/g, "");
      return `<option value="${esc(page.index)}"${Number(page.index) === S.page ? " selected" : ""}>`
        + `${esc(name ? `${page.page} ${name}` : `Page ${page.page}`)}</option>`;
    }).join("");
  }

  function empty(words, button) {
    const box = S.root.querySelector(".pt-empty");
    box.hidden = !words;
    box.innerHTML = words ? `<div>${esc(words)}</div>${button ? `<button type="button" class="pt-button" data-act="${esc(button.act)}">${esc(button.label)}</button>` : ""}` : "";
  }

  async function showPicture() {
    const url = urlOf(S.which);
    const holder = S.root.querySelector(".pt-holder");
    if (!url) {
      empty("No result yet: press Start (Place + route) and the board it makes is drawn here.",
        S.ctx && typeof S.ctx.select === "function" ? {act: "go-run", label: "Go to Run"} : null);
      holder.hidden = true;
      drawSide();
      return;
    }
    empty("");
    holder.hidden = false;
    if (!S.view || !holder.contains(S.view.element)) {
      const picture = await needViewer();
      if (!picture) {
        empty("The picture viewer did not load. Press F5 to load the page again.");
        return;
      }
    }
    if (!S.view || !holder.contains(S.view.element)) {
      S.view = pictureMaker()(holder, "", {
        legend: true,
        kind: S.which === "schematic" ? "sheet" : "board",
        onPick: picked,
        onLoad: () => {
          drawSide();
          relight();
        },
        onError: () => drawSide(),
        missing: problem => (S.which === "schematic"
          ? `The schematic could not be drawn: ${problem}. Keep the .kicad_sch beside the board, save it and press Refresh.`
          : `The board could not be drawn: ${problem}. Save the board in KiCad and press Refresh.`),
      });
      for (const key of S.hidden) {
        const selector = selectorOf(key);
        if (selector) {
          S.view.hide(selector, true);
        }
      }
    }
    if (url !== S.loadedUrl) {
      S.loadedUrl = url;
      S.group = "";
      S.picked = null;
      sayPicked();
      S.view.highlight([]);
      await S.view.load(url);
    } else if (!S.view.svg) {
      await S.view.reload();
    }
  }

  function relight() {
    if (!S.view) {
      return;
    }
    if (S.group) {
      S.view.highlight(S.view.parts(S.group), {centre: false});
    } else if (S.picked && S.picked.ref) {
      S.view.highlight([S.picked.ref], {centre: false});
    }
  }

  /* ------------------------------------------------------------------ the Appearance panel */
  function row(key, colour, label, title, extra) {
    const on = !S.hidden.has(key);
    return `<div class="pt-row${extra && extra.lit ? " pt-on" : ""}" title="${esc(title || label)}">`
      + `<input type="checkbox" data-key="${esc(key)}" aria-label="Show ${esc(label)}"${on ? " checked" : ""}>`
      + `<span class="pt-sw" style="background:${esc(colour || "transparent")}"></span>`
      + `<span class="pt-name${extra && extra.group ? " pt-link" : ""}"${extra && extra.group ? ` data-group="${esc(extra.group)}"` : ""}>`
      + `${esc(label)}</span>${extra && extra.count ? `<span class="pt-count">${esc(extra.count)}</span>` : ""}</div>`;
  }

  function layerColour(svg, layer) {
    const node = svg.querySelector(`g[data-layer="${CSS.escape(layer)}"][stroke], [data-layer="${CSS.escape(layer)}"][fill]`);
    const colour = node ? node.getAttribute("stroke") || node.getAttribute("fill") : "";
    return /^#[0-9a-fA-F]{3,8}$/.test(colour || "") ? colour : LAYER_COLOURS[layer] || "#888888";
  }

  function layerTitle(layer) {
    if (layer === "F.Cu") {
      return "Front copper";
    }
    if (layer === "B.Cu") {
      return "Back copper";
    }
    const inner = /^In(\d+)\.Cu$/.exec(layer);
    return inner ? `Inner copper ${inner[1]}` : layer;
  }

  function groupsOf(svg) {
    const out = [];
    const seen = new Set();
    for (const node of svg.querySelectorAll("[data-legend][data-block]")) {
      const id = node.getAttribute("data-block");
      if (seen.has(id)) {
        continue;
      }
      seen.add(id);
      const swatch = node.querySelector("rect");
      const text = node.querySelector("text");
      const words = text ? text.textContent.trim() : id;
      const counted = /^(.*?):\s*(\d+)\s+parts?$/.exec(words);
      out.push({
        id,
        colour: swatch ? swatch.getAttribute("fill") : "",
        name: counted ? counted[1] : words,
        count: counted ? counted[2] : "",
        title: (node.querySelector("title") || {}).textContent || words,
      });
    }
    return out;
  }

  function drawSide() {
    if (!S.root) {
      return;
    }
    const svg = S.view && S.view.svg && !S.root.querySelector(".pt-holder").hidden ? S.view.svg : null;
    const board = Boolean(svg && svg.hasAttribute("data-board"));
    const layersTab = S.root.querySelector('[data-side="layers"]');
    layersTab.hidden = Boolean(svg) && !board;
    if (layersTab.hidden && S.side === "layers") {
      S.side = "objects";
    }
    for (const tab of S.root.querySelectorAll(".pt-side-tab")) {
      tab.setAttribute("aria-selected", String(tab.dataset.side === S.side));
    }
    const list = S.root.querySelector(".pt-list");
    if (!svg) {
      list.innerHTML = '<div class="pt-say">Nothing to show until a picture is drawn.</div>';
      return;
    }
    let rows = "";
    if (S.side === "layers") {
      const layers = (svg.getAttribute("data-layers") || "").split(",").filter(Boolean).reverse();
      rows = layers.map(layer => row(`layer:${layer}`, layerColour(svg, layer), layer, layerTitle(layer))).join("")
        || '<div class="pt-say">This picture has no copper layers.</div>';
    } else if (S.side === "objects") {
      const drawn = item => [...svg.querySelectorAll(item.found || item.selector)]
        .some(node => node.nodeName.toLowerCase() !== "g" || node.childElementCount > 0);
      rows = (board ? BOARD_OBJECTS : SHEET_OBJECTS)
        .filter(drawn)
        .map(item => row(`obj:${item.key}`, item.colour, item.label)).join("")
        || '<div class="pt-say">Nothing here to show or hide.</div>';
    } else {
      const groups = groupsOf(svg);
      rows = groups.map(group => row(`group:${group.id}`, group.colour, group.name, group.title,
        {group: group.id, count: group.count, lit: group.id === S.group})).join("")
        || `<div class="pt-say">No groups on this picture: ${S.run ? "this run made none." : "a Place run sorts the parts into groups."}</div>`;
      if (groups.length) {
        rows = '<div class="pt-say">Click a name to light its parts.</div>' + rows;
      }
    }
    list.innerHTML = rows;
  }

  function sayPicked() {
    const box = S.root && S.root.querySelector(".pt-picked");
    if (!box) {
      return;
    }
    if (S.picked && S.picked.ref) {
      const [head, ...rest] = String(S.picked.title || S.picked.ref).split(" - ");
      box.innerHTML = `<b>${esc(head)}</b>${rest.length ? `<br>${esc(rest.join(" · "))}` : ""}`;
    } else if (S.group) {
      const names = S.view ? S.view.parts(S.group) : [];
      box.innerHTML = `<b>${esc(names.length)} part${names.length === 1 ? "" : "s"} lit</b><br>${esc(names.slice(0, 12).join(", "))}`
        + `${names.length > 12 ? " ..." : ""}`;
    } else {
      box.textContent = "Click a part to see what it is.";
    }
  }

  function picked(hit) {
    S.group = "";
    S.picked = hit && hit.ref ? hit : null;
    if (S.view) {
      S.view.highlight(S.picked ? [S.picked.ref] : [], {centre: false});
    }
    sayPicked();
    if (S.side === "groups") {
      drawSide();
    }
  }

  /* ------------------------------------------------------------------ what a click does */
  function choose(which) {
    if (!["before", "after", "schematic"].includes(which) || which === S.which) {
      return;
    }
    S.which = which;
    drawBar();
    if (S.view && S.view.element) {
      S.view.element.dataset.kind = which === "schematic" ? "sheet" : "board";
    }
    showPicture();
  }

  function onClick(event) {
    const tab = event.target.closest(".pt-tab");
    if (tab) {
      choose(tab.dataset.which);
      return;
    }
    const side = event.target.closest(".pt-side-tab");
    if (side) {
      S.side = side.dataset.side;
      drawSide();
      return;
    }
    const group = event.target.closest(".pt-name[data-group]");
    if (group && S.view) {
      const id = group.dataset.group;
      S.picked = null;
      S.group = S.group === id ? "" : id;
      S.view.highlight(S.group ? S.view.parts(S.group) : [], {centre: Boolean(S.group)});
      sayPicked();
      drawSide();
      return;
    }
    const act = event.target.closest("[data-act]");
    if (act && act.dataset.act === "go-run" && S.ctx && typeof S.ctx.select === "function") {
      S.ctx.select("run");
    }
  }

  function onChange(event) {
    const target = event.target;
    if (target.matches('input[type="checkbox"][data-key]')) {
      const key = target.dataset.key;
      if (target.checked) {
        S.hidden.delete(key);
      } else {
        S.hidden.add(key);
      }
      const selector = selectorOf(key);
      if (selector && S.view) {
        S.view.hide(selector, !target.checked);
      }
      return;
    }
    if (target.matches('[data-pick="run"]')) {
      S.run = target.value;
      S.chosen = true;
      drawBar();
      showPicture();
      keepLive();
      return;
    }
    if (target.matches('[data-pick="page"]')) {
      S.page = Number(target.value) || 0;
      showPicture();
    }
  }

  /* the sub-tabs as a tab list: arrows move between them */
  function onKey(event) {
    const tab = event.target.closest(".pt-tab");
    if (!tab || !["ArrowLeft", "ArrowRight"].includes(event.key)) {
      return;
    }
    const order = ["before", "after", "schematic"];
    const at = order.indexOf(S.which) + (event.key === "ArrowRight" ? 1 : -1);
    choose(order[(at + order.length) % order.length]);
    const next = S.root.querySelector(`.pt-tab[data-which="${S.which}"]`);
    if (next) {
      next.focus();
    }
    event.preventDefault();
  }

  /* a running run's board is drawn again every few seconds while the tab is seen */
  function keepLive() {
    clearInterval(S.timer);
    S.timer = 0;
    const run = currentRun();
    if (!run || run.state !== "running") {
      return;
    }
    S.timer = setInterval(async () => {
      if (!S.root || !S.root.isConnected || !S.root.offsetParent) {
        clearInterval(S.timer);
        S.timer = 0;
        return;
      }
      await readRuns();
      const still = currentRun();
      drawBar();
      if (!still || still.state !== "running") {
        clearInterval(S.timer);
        S.timer = 0;
        S.loadedUrl = "";
        await showPicture();
        return;
      }
      if (S.which === "after" && S.view) {
        await S.view.reload();
      }
    }, LIVE_EVERY_MS);
  }

  /* other tabs: show these parts here */
  async function show(what) {
    const wanted = what || {};
    if (wanted.run) {
      S.run = String(wanted.run);
      S.chosen = true;
    }
    if (wanted.which) {
      S.which = wanted.which;
    }
    if (S.ctx && typeof S.ctx.select === "function") {
      S.ctx.select("pictures");
    }
    if (!S.root) {
      return;
    }
    await refresh();
    const refs = Array.isArray(wanted.refs) ? wanted.refs.map(String) : [];
    if (S.view && refs.length) {
      S.group = "";
      S.picked = refs.length === 1 ? {ref: refs[0], title: refs[0]} : null;
      S.view.highlight(refs, {centre: true});
      sayPicked();
    }
  }

  /* ------------------------------------------------------------------ the tab */
  const TAB = {
    id: "pictures",
    title: "Pictures",
    order: 40,
    badge: () => null,
    render,
    shown,
  };
  window.pcbx = window.pcbx || {};
  window.pcbx.pictures = {show};
  if (typeof window.pcbx.tab === "function") {
    window.pcbx.tab(TAB);
  } else {
    window.pcbxTabs = (window.pcbxTabs || []).concat([TAB]);
  }
})();
