/*
 * pcbx - the Board tab (pcbx/ui/static/tabs/board.js; ROUND UI-3, card A-831, BUILDER-A).
 *
 * The health check of the saved board as KiCad's Design Rules Checker lists its violations: one line per item with a
 * severity icon (error / warning / note / ok), the filter boxes with their counts, the selected item's "What to do" and
 * its button in the pane under the list. On the right the board as saved; the selected item's parts are lit and centred
 * on it, as the DRC dialog centres the board on a marker, and a click on a part selects its line.
 *
 * Data: ctx.facts (the shell's /api/facts reading) or GET /api/facts; the window event "pcbx:facts" after a Refresh.
 * Built on the shell's kit (static/kit.js: pcbx.ui.split, pcbx.ui.list) and the viewer (static/viewer.js:
 * pcbx.ui.picture); a plain inline picture stands in while the viewer is missing.
 */
(function () {
  "use strict";

  const LEVEL = {stop: "error", warn: "warning", info: "note", ok: "ok"};
  const ORDER = ["error", "warning", "note", "ok"];
  const SMALL_WORDS = new Set(["a", "an", "the", "and", "or", "nor", "but", "to", "of", "in", "on", "at", "by", "for", "with",
    "as", "from", "into", "per", "via", "than"]);
  const MEND = /^(To mend your own board|To bring the schematic in step)/i;

  const tab = {
    ctx: null,
    facts: null,          // the reading shown
    error: "",            // why the last reading failed ("" = fine)
    loading: false,
    stamp: 0,             // when the reading shown was taken (the picture's cache key)
    pictureStamp: -1,
    picture: null,        // what pcbx.ui.picture returned (or the stand-in)
    lit: [],              // the parts lit on the picture
    list: null,
    listKey: "",
    panes: null,
    said: "",             // the outcome of the last button, one line above the list
    saidLevel: "note",
  };

  /* ------------------------------------------------------------------------------------------ small helpers */
  function ui() {
    return (window.pcbx && window.pcbx.ui) || {};
  }

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[character]));
  }

  /* the facts' own marks (`code`, **bold**) are not shown as marks in a list line */
  function plain(value) {
    return String(value ?? "").replace(/`([^`]+)`/g, "$1").replace(/\*\*([^*]+)\*\*/g, "$1").trim();
  }

  /* KiCad's header capitalization for buttons ("Add U1 (Valve:Valve_ECC-83-2) to the Copy"), no trailing period */
  function titleCase(label) {
    const pieces = plain(label).replace(/[.\s]+$/, "").split(/(\s+)/);
    const count = pieces.filter(piece => piece.trim()).length;
    let index = -1;
    return pieces.map(piece => {
      if (!piece.trim()) {
        return piece;
      }
      index += 1;
      if (/^[^a-z]/.test(piece) || /[A-Z0-9_:/\\]/.test(piece.slice(1)) || /^pcbx/.test(piece)) {
        return piece;              // U1, (Valve:...), KiCad, F.Cu, pcbx: as written
      }
      if (index > 0 && index < count - 1 && SMALL_WORDS.has(piece.toLowerCase())) {
        return piece.toLowerCase();
      }
      return piece[0].toUpperCase() + piece.slice(1);
    }).join("");
  }

  function plural(count, one, many) {
    return `${count} ${count === 1 ? one : (many || one + "s")}`;
  }

  function round(value) {
    const number = Number(value);
    return Number.isFinite(number) ? String(Math.round(number * 10) / 10) : String(value ?? "");
  }

  function address(path) {
    const ctx = tab.ctx || {};
    if (typeof ctx.address === "function") {
      return ctx.address(path);
    }
    const token = new URLSearchParams(location.search).get("t") || "";
    return token ? path + (path.includes("?") ? "&" : "?") + "t=" + encodeURIComponent(token) : path;
  }

  function status(text) {
    const ctx = tab.ctx || {};
    if (typeof ctx.status === "function") {
      try {
        ctx.status(text);
      } catch (error) {
        /* the status bar is the shell's: a failure there does not stop the tab */
      }
    }
  }

  function words(entry) {
    if (typeof entry === "string") {
      return plain(entry);
    }
    return entry ? plain(entry.text || entry.title || entry.what || "") : "";
  }

  function badges() {
    if (window.pcbx && typeof window.pcbx.badges === "function") {
      window.pcbx.badges();
    }
  }

  /* ------------------------------------------------------------------------------------------ the reading */
  function sharedFacts() {
    const facts = tab.ctx ? tab.ctx.facts : null;
    return facts && Array.isArray(facts.items) ? facts : null;
  }

  async function read(refresh) {
    const shared = refresh ? null : sharedFacts();
    if (shared) {
      adopt(shared, "");
      return;
    }
    if (tab.loading) {
      return;
    }
    tab.loading = true;
    draw();
    let answer;
    try {
      answer = await tab.ctx.api(refresh ? "/api/facts?refresh=1" : "/api/facts");
    } catch (error) {
      answer = {error: "no answer from the server"};
    }
    tab.loading = false;
    if (answer && !answer.error && Array.isArray(answer.items)) {
      adopt(answer, "");
    } else {
      adopt(tab.facts, (answer && answer.error) || "the answer holds no facts");
    }
  }

  function adopt(facts, error) {
    if (facts !== tab.facts) {
      tab.facts = facts;
      tab.stamp = Date.now();
    }
    tab.error = error;
    draw();
    badges();
  }

  /* ------------------------------------------------------------------------------------------ what a line's button does */
  /* the Run tab's options (the shell's ctx.set, when it has one) - else the person is told where to tick */
  function setRun(options, done) {
    const ctx = tab.ctx || {};
    if (typeof ctx.set !== "function") {
      return false;
    }
    ctx.set(options);
    status(done);
    return true;
  }

  async function prepare(node, args) {
    if (node) {
      node.disabled = true;
    }
    say("Making pcbx's copy of the board ...", "note");
    const body = {refs: args.refs || []};
    if (args.lib_ids) {
      body.lib_ids = args.lib_ids;
    }
    const input = ((tab.ctx && tab.ctx.options) || {}).input;       // a copy made before: the new part joins it
    if (typeof input === "string" && input) {
      body.base = input;
    }
    const answer = await tab.ctx.api("/api/ext/prepare", body);
    if (node) {
      node.disabled = false;
    }
    if (!answer || !answer.input) {
      say(`The copy could not be made: ${(answer && (answer.message || answer.error)) || "no answer"}`, "error");
      return;
    }
    const added = (answer.added || []).map(entry => entry.ref || entry);
    const note = answer.message || `pcbx's copy with ${(args.refs || []).join(", ")} added`;
    const told = setRun({input: answer.input, inputNote: note, inputRefs: [...new Set([...added, ...(args.refs || [])])]},
      `${note} - the next Start runs on that copy`);
    say(`${note}${/not touched/i.test(note) ? "" : " Your board is not touched."} `
      + (told ? "The next Start runs on that copy." : "This page cannot hand the copy to Start yet."), told ? "ok" : "warning");
  }

  function tick(option, words) {
    if (setRun({[option]: true, command: "all"}, `${words}: ticked on the Run tab`)) {
      say(`${words}: ticked on the Run tab. Press Start when ready.`, "ok");
    } else {
      say(`Tick '${words}' on the Run tab, then press Start.`, "note");
    }
    const ctx = tab.ctx || {};
    if (typeof ctx.select === "function") {
      ctx.select("run");
    }
  }

  async function copy(text) {
    const ctx = tab.ctx || {};
    let copied = false;
    if (typeof ctx.copy === "function") {
      copied = await ctx.copy(text);
    } else {
      try {
        await navigator.clipboard.writeText(text);
        copied = true;
      } catch (error) {
        copied = false;
      }
    }
    say(copied ? `Copied ${text}: paste it as the footprint in the schematic` : "The clipboard refused", copied ? "ok" : "warning");
  }

  function refresh() {
    const button = document.getElementById("refresh");         // the toolbar's Refresh reads the board for every tab
    if (button && !button.disabled) {
      button.click();
      return;
    }
    read(true);
  }

  function actionOf(item, facts) {
    const button = item.button_all && item.button_all.label ? item.button_all : item.button;
    if (button && button.label && button.kind === "prepare") {
      return {label: titleCase(button.label), primary: true, run: (line, node) => prepare(node, button.args || {})};
    }
    const offer = (((facts.suggest || {}).place_again) || {}).offer;
    if (item.action === "place_again" && offer !== false) {
      return {label: "Place All Parts Again", run: () => tick("again", "Place all parts again")};
    }
    if (item.action === "outline") {
      return {label: "Draw an Outline", run: () => tick("outline", "Draw an outline")};
    }
    if (String(item.id || "").startsWith("missing:")) {
      const entry = (facts.missing || []).find(missing => missing.ref === item.ref) || {};
      const library = (entry.found_in || [])[0];
      const footprint = String(entry.footprint || "").split(":").pop();
      if (library && footprint) {
        const full = `${library}:${footprint}`;
        return {label: `Copy ${full}`, run: () => copy(full)};
      }
    }
    if (/\bRefresh\b/.test(item.fix || "")) {
      return {label: "Refresh", run: () => refresh()};
    }
    return null;
  }

  /* ------------------------------------------------------------------------------------------ the list */
  /* the detail pane: the item's words, its own lines (the 13 pads that differ, ...) as a short list, the way to mend
     the user's own board */
  function detailOf(item) {
    const lines = (Array.isArray(item.items) ? item.items : []).map(words).filter(Boolean);
    const mend = (Array.isArray(item.details) ? item.details : []).map(String).filter(line => MEND.test(line)).map(plain);
    const text = plain(item.text);
    if (!lines.length && !mend.length) {
      return text;
    }
    const box = document.createElement("div");
    box.className = "bx-detail";
    if (text) {
      const said = document.createElement("div");
      said.textContent = text;
      box.appendChild(said);
    }
    if (lines.length) {
      const list = document.createElement("ul");
      list.className = "bx-lines";
      for (const line of lines) {
        const entry = document.createElement("li");
        entry.textContent = line;
        list.appendChild(entry);
      }
      box.appendChild(list);
    }
    for (const line of mend) {
      const said = document.createElement("div");
      said.textContent = line;
      box.appendChild(said);
    }
    return box;
  }

  function itemOf(item, facts) {
    return {
      key: String(item.id || item.title || ""),
      level: LEVEL[item.level] || "note",
      text: plain(item.title),
      detail: detailOf(item),
      fix: plain(item.fix),
      action: actionOf(item, facts),
      refs: (Array.isArray(item.refs) ? item.refs : (item.ref ? [item.ref] : [])).map(String),
    };
  }

  function items() {
    const facts = tab.facts;
    const found = [];
    if (!facts) {
      if (tab.error && !tab.loading) {
        found.push({key: "unread", level: "error", text: "pcbx could not read the board", detail: tab.error,
          fix: "Save the board in KiCad (Ctrl+S), then press Refresh", action: {label: "Refresh", run: () => refresh()}, refs: []});
      }
      return found;
    }
    if (tab.error) {
      found.push({key: "stale", level: "warning", text: "The board could not be read again", detail: tab.error,
        fix: "The list shows the last reading. Save the board in KiCad, then press Refresh",
        action: {label: "Refresh", run: () => refresh()}, refs: []});
    }
    for (const item of facts.items || []) {
      found.push(itemOf(item, facts));
    }
    found.sort((a, b) => ORDER.indexOf(a.level) - ORDER.indexOf(b.level));
    return found;
  }

  /* one compact row of numbers above the list */
  function summary(facts) {
    if (!facts) {
      return tab.loading || !tab.error ? "Reading the board ..." : "";
    }
    const board = facts.board || {};
    const parts = facts.parts || {};
    const bits = [];
    if (parts.total !== undefined) {
      bits.push(plural(Number(parts.total) || 0, "part"));
    }
    if (Array.isArray(parts.to_place) && parts.to_place.length) {
      bits[bits.length - 1] += ` (${parts.to_place.length} to place)`;
    }
    if (board.connections !== undefined) {
      bits.push(plural(Number(board.connections) || 0, "connection"));
    }
    if (Array.isArray(board.size_mm) && board.size_mm.length === 2) {
      bits.push(`${round(board.size_mm[0])} × ${round(board.size_mm[1])} mm`);
    }
    if (Array.isArray(board.copper_layers)) {
      bits.push(plural(board.copper_layers.length, "layer"));
    }
    const copper = [];
    if (board.tracks) {
      copper.push(plural(Number(board.tracks), "track"));
    }
    if (board.vias) {
      copper.push(plural(Number(board.vias), "via"));
    }
    bits.push(copper.length ? copper.join(", ") : "no tracks");
    return bits.join(" · ");
  }

  function say(text, level) {
    tab.said = text || "";
    tab.saidLevel = level || "note";
    const box = tab.panes && tab.panes.said;
    if (box) {
      box.hidden = !tab.said;
      box.className = `bx-said bx-${tab.saidLevel}`;
      box.innerHTML = tab.said ? `${typeof ui().icon === "function" ? ui().icon(tab.saidLevel) : ""}<span>${esc(tab.said)}</span>` : "";
    }
    if (text) {
      status(text);
    }
  }

  /* ------------------------------------------------------------------------------------------ drawing */
  function build(container) {
    container.classList.add("bx-tab");
    container.innerHTML = "";
    const panes = ui().split(container, {ratio: 0.46, key: "board"});
    const left = panes.left;
    const right = panes.right;
    left.classList.add("bx-left");
    right.classList.add("bx-right");
    left.innerHTML = '<div class="bx-summary" data-role="summary"></div><div class="bx-said" data-role="said" hidden></div>'
      + '<div class="bx-list" data-role="list"></div>';
    right.innerHTML = '<div class="bx-caption"><b>Board as Saved</b><span data-role="outline"></span></div>'
      + '<div class="bx-picture" data-role="picture"></div>';
    tab.panes = {
      left,
      right,
      summary: left.querySelector('[data-role="summary"]'),
      said: left.querySelector('[data-role="said"]'),
      list: left.querySelector('[data-role="list"]'),
      outline: right.querySelector('[data-role="outline"]'),
      picture: right.querySelector('[data-role="picture"]'),
    };
    say(tab.said, tab.saidLevel);
  }

  function draw() {
    if (!tab.panes) {
      return;
    }
    const panes = tab.panes;
    panes.summary.textContent = summary(tab.facts);
    panes.summary.title = panes.summary.textContent;
    const found = items();
    const key = JSON.stringify([tab.stamp, tab.error, found.map(item => [item.key, item.level, item.text])]);
    if (key !== tab.listKey) {
      tab.listKey = key;
      const before = tab.list && tab.list.selected ? tab.list.selected.key : "";
      if (tab.list) {
        tab.list.set(found);
      } else {
        panes.list.innerHTML = "";
        tab.list = ui().list(panes.list, found, {filters: true, onSelect: selectItem,
          empty: tab.loading || (!tab.facts && !tab.error) ? "Reading the board ..." : "Nothing to show"});
      }
      const again = found.findIndex(item => item.key === before);
      const first = found.findIndex(item => item.level === "error" || item.level === "warning");
      const chosen = again >= 0 ? again : first;
      if (chosen >= 0) {
        tab.list.select(chosen);
      }
    }
    const outline = (((tab.facts || {}).board || {}).outline || {}).detail || "";
    panes.outline.textContent = outline ? ` ${outline}` : "";
    if (tab.facts && tab.pictureStamp !== tab.stamp) {
      tab.pictureStamp = tab.stamp;
      showPicture();
    }
  }

  function showPicture() {
    const holder = tab.panes.picture;
    const url = `/api/board.svg?v=${tab.stamp}`;
    if (tab.picture && typeof tab.picture.load === "function" && tab.picture.real) {
      tab.picture.load(url);
      return;
    }
    if (tab.picture && typeof tab.picture.destroy === "function") {
      tab.picture.destroy();
    }
    holder.innerHTML = "";
    tab.picture = null;
    if (typeof ui().picture === "function") {
      try {
        tab.picture = ui().picture(holder, url, {highlight: tab.lit, onPick: pick}) || null;
        if (tab.picture) {
          tab.picture.real = true;
          return;
        }
      } catch (error) {
        console.error(error);
        holder.innerHTML = "";
      }
    }
    tab.picture = standInPicture(holder, url);
  }

  function selectItem(item) {
    light(item && Array.isArray(item.refs) ? item.refs : []);
  }

  function light(refs) {
    tab.lit = refs.slice();
    const picture = tab.picture;
    if (picture && typeof picture.highlight === "function") {
      picture.highlight(tab.lit, {centre: tab.lit.length > 0});
    }
  }

  /* a click on a part of the picture selects the first line about it */
  function pick(hit) {
    const ref = typeof hit === "string" ? hit : (hit && (hit.ref || hit.id)) || "";
    if (!ref || !tab.list) {
      return;
    }
    const index = tab.list.items.findIndex(item => (item.refs || []).includes(ref));
    if (index >= 0) {
      tab.list.select(index);
    } else {
      light([ref]);
      status(`${ref}: nothing in the list is about this part`);
    }
  }

  /* ------------------------------------------------------------------------------------------ the tab */
  function countOf(list) {
    const errors = list.filter(item => item.level === "stop").length;
    const warnings = list.filter(item => item.level === "warn").length;
    if (errors) {
      return {count: errors + warnings, level: "error"};
    }
    return warnings ? {count: warnings, level: "warning"} : {count: 0, level: "ok"};
  }

  function badge(ctx) {
    const facts = tab.facts || (ctx && ctx.facts && Array.isArray(ctx.facts.items) ? ctx.facts : null);
    if (!facts) {
      return tab.error ? {count: 1, level: "error"} : null;
    }
    return countOf(facts.items || []);
  }

  function render(container, ctx) {
    tab.ctx = ctx;
    installStyle();
    build(container);
    read(false);
  }

  function shown(container, ctx) {
    tab.ctx = ctx || tab.ctx;
    const shared = sharedFacts();
    if (shared && shared !== tab.facts) {
      adopt(shared, "");
    }
    if (tab.picture && !tab.picture.real && typeof ui().picture === "function" && tab.facts) {
      tab.pictureStamp = -1;                         // the viewer came after the first drawing: use it now
      draw();
    } else if (tab.picture && typeof tab.picture.fit === "function") {
      requestAnimationFrame(() => tab.picture && tab.picture.fit());
    }
  }

  /* a Refresh from the toolbar while this tab is in view: the shell's new reading, looked for every 2 s */
  setInterval(() => {
    const panes = tab.panes;
    if (!panes || !panes.left.offsetParent || document.hidden) {
      return;
    }
    const shared = sharedFacts();
    if (shared && shared !== tab.facts) {
      adopt(shared, "");
    }
  }, 2000);

  function heard(event) {
    if (!tab.ctx) {
      return;
    }
    const detail = event && event.detail;
    const facts = detail && Array.isArray(detail.items) ? detail : sharedFacts();
    if (facts) {
      adopt(facts, "");
    } else if (detail && detail.error) {
      adopt(tab.facts, String(detail.error));
    }
  }

  window.addEventListener("pcbx:facts", heard);
  document.addEventListener("pcbx:facts", heard);

  const spec = {id: "board", title: "Board", order: 10, badge, render, shown};
  if (window.pcbx && typeof window.pcbx.tab === "function") {
    window.pcbx.tab(spec);
  } else {
    (window.pcbxTabs = window.pcbxTabs || []).push(spec);
  }

  /* ------------------------------------------------------------------------------------------ the stand-in picture */
  /* Only while static/viewer.js is missing: the SVG inline, fitted to the pane, the lit parts boxed. */
  function standInPicture(holder, url) {
    const picture = {
      svg: null,
      highlight(refs) {
        const svg = picture.svg;
        if (!svg) {
          return;
        }
        const old = svg.querySelector("g.bx-lit");
        if (old) {
          old.remove();
        }
        const wanted = new Set(refs || []);
        const root = wanted.size ? svg.getScreenCTM() : null;
        if (!root) {
          return;
        }
        const back = root.inverse();
        const overlay = document.createElementNS("http://www.w3.org/2000/svg", "g");
        overlay.setAttribute("class", "bx-lit");
        overlay.setAttribute("pointer-events", "none");
        for (const node of svg.querySelectorAll("g[data-ref]")) {
          if (!wanted.has(node.getAttribute("data-ref")) || node.closest("[data-legend]")) {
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
          const toRoot = back.multiply(matrix);
          const corners = [[box.x, box.y], [box.x + box.width, box.y + box.height]]
            .map(([x, y]) => new DOMPoint(x, y).matrixTransform(toRoot));
          const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
          rect.setAttribute("x", Math.min(corners[0].x, corners[1].x));
          rect.setAttribute("y", Math.min(corners[0].y, corners[1].y));
          rect.setAttribute("width", Math.abs(corners[1].x - corners[0].x));
          rect.setAttribute("height", Math.abs(corners[1].y - corners[0].y));
          rect.setAttribute("fill", "#ffe14d");
          rect.setAttribute("fill-opacity", "0.18");
          rect.setAttribute("stroke", "#ffe14d");
          rect.setAttribute("stroke-width", "2.5");
          rect.setAttribute("vector-effect", "non-scaling-stroke");
          overlay.appendChild(rect);
        }
        svg.appendChild(overlay);
      },
      fit() {},
      destroy() {
        holder.innerHTML = "";
      },
    };
    holder.innerHTML = '<div class="bx-empty">Drawing the board ...</div>';
    fetch(address(url), {cache: "no-store"}).then(response => (response.ok ? response.text()
      : Promise.reject(new Error(`${response.status}`)))).then(svgText => {
      if (tab.picture !== picture) {
        return;
      }
      holder.innerHTML = String(svgText).replace(/<\?xml[^>]*\?>/, "").replace(/\sid="/g, ' data-id="');
      picture.svg = holder.querySelector("svg");
      if (picture.svg) {
        picture.svg.classList.add("pic");
        picture.svg.setAttribute("data-kind", "board");
        picture.svg.addEventListener("click", event => {
          const part = event.target.closest("[data-ref]");
          if (part && !part.closest("[data-legend]")) {
            pick(part.getAttribute("data-ref"));
          }
        });
        picture.highlight(tab.lit);
      }
    }).catch(error => {
      holder.innerHTML = `<div class="bx-empty">The board could not be drawn (${esc(error.message)}). Save the board in KiCad `
        + "and press Refresh; the list does not need the picture.</div>";
    });
    return picture;
  }

  /* The tab's own layout; colours, fonts and the list's look are the shell's (kit.css) */
  function installStyle() {
    if (document.getElementById("bx-tab-style")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "bx-tab-style";
    style.textContent = `
.bx-tab { height: 100%; min-height: 0; display: flex; flex-direction: column; }
.bx-tab > * { flex: 1 1 auto; min-height: 0; }
.bx-left, .bx-right { display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; }
.bx-summary, .bx-caption { flex: none; padding: 0 2px 5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.bx-summary, .bx-caption span { color: var(--k-dim, #5A5A5A); }
.bx-said { flex: none; display: flex; align-items: center; gap: 6px; padding: 3px 6px; margin: 0 0 5px;
  border: 1px solid var(--k-border, #D9D9D9); border-radius: 2px; background: var(--k-pane, #FFFFFF); }
.bx-said[hidden] { display: none; }
.bx-list { flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column; }
.bx-list > * { flex: 1 1 auto; min-height: 0; }
.bx-picture { flex: 1 1 auto; min-height: 0; position: relative; overflow: hidden; }
.bx-picture > svg { width: 100%; height: 100%; display: block; }
.bx-empty { padding: 8px; color: var(--k-dim, #5A5A5A); }
.bx-detail { display: flex; flex-direction: column; gap: 4px; }
.bx-lines { margin: 0; padding: 2px 0 2px 18px; max-height: 92px; overflow: auto; color: var(--k-dim, #5A5A5A); }
.bx-lines li { line-height: 18px; }
`;
    document.head.appendChild(style);
  }
})();
