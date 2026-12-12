/*
 * pcbx - the History tab (pcbx/ui/static/tabs/history.js; ROUND UI-3, card A-834, BUILDER-A).
 *
 * The board's runs as a KiCad list in report view: one row per run - its result (icon and word), what ran, when, how
 * long and what it says - the newest first; the run the Result tab shows is selected. A click loads that run in the
 * Result tab (ctx.run), the keys move the selection and Enter loads it. Under the list the filters with their counts
 * and the buttons for the selected run (Show in Result, Open in KiCad, Open the Folder).
 *
 * Data: ctx.runs (the shell's /api/runs), ctx.shown; POST /api/open {name, what}. Built on the shell's kit (kit.js).
 */
(function () {
  "use strict";

  const COMMANDS = {check: "Check", rules: "Rules", route: "Route", place: "Place", all: "Place + route"};
  /* a run's judged level -> the kit's level, its word, the filter it belongs to */
  const LOOK = {
    ready: {level: "ok", word: "Ready", filter: "ready"},
    check: {level: "warning", word: "Check", filter: "check"},
    not_ready: {level: "error", word: "Not ready", filter: "not_ready"},
    failed: {level: "error", word: "Failed", filter: "ended"},
    stopped: {level: "error", word: "Stopped", filter: "ended"},
    running: {level: "running", word: "Running", filter: "running"},
    finished: {level: "note", word: "Finished", filter: "ready"},
    checked: {level: "note", word: "Checked", filter: "ready"},
  };
  const FILTERS = [["running", "Running"], ["ready", "Ready"], ["check", "Check"], ["not_ready", "Not ready"],
    ["ended", "Stopped or failed"]];

  const tab = {
    ctx: null,
    parts: null,
    hide: new Set(),
    selected: "",          // the run selected in the list ("" = the one the Result tab shows)
    key: "",
    said: "",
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

  function icon(level) {
    return typeof ui().icon === "function" ? ui().icon(level) : "";
  }

  function two(number) {
    return String(number).padStart(2, "0");
  }

  function when(epoch) {
    const value = Number(epoch);
    if (!value) {
      return "";
    }
    const date = new Date(value * 1000);
    const time = `${two(date.getHours())}:${two(date.getMinutes())}`;
    if (date.toDateString() === new Date().toDateString()) {
      return time;
    }
    return `${date.toLocaleDateString([], {day: "numeric", month: "short"})} ${time}`;
  }

  function clock(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const rest = total % 60;
    return hours ? `${hours}:${two(minutes)}:${two(rest)}` : `${minutes}:${two(rest)}`;
  }

  function plural(count, one, many) {
    return `${count} ${count === 1 ? one : (many || one + "s")}`;
  }

  /* the engine's last line in plain words (as the Result tab says it) */
  function plainVerdict(text) {
    return String(text || "")
      .replace(/^exit code -?\d+:\s*/i, "")
      .replace(/\s*\(see [^)]*\)/gi, "")
      .replace(/gate passed/gi, "KiCad's design check: no errors")
      .replace(/gate failed/gi, "KiCad's design check found errors")
      .replace(/nothing open/gi, "every connection routed")
      .replace(/open connections or failed checks/gi, "connections not routed or checks that found something")
      .replace(/\b[\w-]+\.(csv|json|txt|log)\b/gi, "")
      .replace(/\s{2,}/g, " ")
      .trim()
      .replace(/^./, first => first.toUpperCase());
  }

  function lookOf(run) {
    if (run.state === "running") {
      return LOOK.running;
    }
    const judged = run.judged && LOOK[run.judged.level] ? run.judged : null;
    if (judged) {
      return LOOK[judged.level];
    }
    if (run.state === "stopped") {
      return LOOK.stopped;
    }
    if (run.state === "failed" || run.state === "unknown") {
      return LOOK.failed;
    }
    return run.command === "check" ? LOOK.checked : LOOK.finished;
  }

  function saysOf(run) {
    if (run.state === "running") {
      const progress = run.progress || {};
      return `${progress.stage || "Running"}${progress.percent !== undefined ? ` - ${Math.round(Number(progress.percent) || 0)} %` : ""}`;
    }
    return (run.judged && run.judged.title) || plainVerdict(run.verdict)
      || (run.command === "check" ? "KiCad's check and pcbx's checks of the board: Tools > Checks lists what they found" : "");
  }

  function runs() {
    const ctx = tab.ctx || {};
    const shared = Array.isArray(ctx.runs) ? ctx.runs.filter(run => run && run.name) : [];
    if (shared.length) {
      tab.known = true;
      return shared;
    }
    ask();
    return tab.own || [];
  }

  /* the shell's list is empty: it may not have been read yet - ask the server once in a while, so that "No run yet"
     is only said when it is true */
  async function ask() {
    const ctx = tab.ctx || {};
    if (tab.asking || Date.now() - (tab.askedAt || 0) < 5000 || typeof ctx.api !== "function") {
      return;
    }
    tab.asking = true;
    tab.askedAt = Date.now();
    let answer;
    try {
      answer = await ctx.api("/api/runs");
    } catch (error) {
      answer = null;
    }
    tab.asking = false;
    if (Array.isArray(answer)) {
      tab.own = answer.filter(run => run && run.name);
      tab.known = true;
      tab.key = "";
      draw();
    }
  }

  function shownName() {
    const ctx = tab.ctx || {};
    const shown = ctx.shown;
    return typeof shown === "string" ? shown : (shown && shown.name) || "";
  }

  /* ------------------------------------------------------------------------------------------ what a row does */
  function load(name) {
    const ctx = tab.ctx || {};
    if (!name || typeof ctx.run !== "function") {
      return;
    }
    tab.selected = name;
    ctx.run(name);
  }

  async function open(name, what, node) {
    const ctx = tab.ctx || {};
    if (!name) {
      return;
    }
    if (node) {
      node.disabled = true;
    }
    let answer;
    try {
      answer = await ctx.api("/api/open", {name, what});
    } catch (error) {
      answer = {error: "no answer from the server"};
    }
    if (node) {
      node.disabled = false;
    }
    const failed = !answer || answer.error || answer.ok === false;
    tab.said = failed ? `Could not open it: ${(answer && (answer.error || answer.message)) || "the server said no"}`
      : (answer.message || (what === "folder" ? "The run's folder opens in Explorer" : "The result opens in KiCad - a copy; your board is not touched"));
    if (typeof ctx.status === "function") {
      ctx.status(tab.said);
    }
    drawSaid(failed ? "error" : "ok");
  }

  /* ------------------------------------------------------------------------------------------ drawing */
  function build(container) {
    container.classList.add("hx-tab");
    container.innerHTML = '<div class="hx-head" data-role="head"></div>'
      + '<div class="hx-grid" data-role="grid" tabindex="0" role="grid" aria-label="Runs"></div>'
      + '<div class="hx-said" data-role="said" hidden></div>'
      + '<div class="hx-foot"><span class="hx-filters" data-role="filters"></span><span class="hx-space"></span>'
      + '<span class="hx-acts" data-role="acts"></span></div>';
    const parts = {};
    for (const node of container.querySelectorAll("[data-role]")) {
      parts[node.dataset.role] = node;
    }
    const button = (label, act, title) => {
      const node = typeof ui().button === "function" ? ui().button(label, null, {title}) : document.createElement("button");
      node.textContent = label;
      node.dataset.hx = act;
      return node;
    };
    parts.acts.append(button("Show in Result", "show", "The Result tab shows this run"),
      button("Open in KiCad", "open", "The run's result board opens in KiCad - a copy; your board is not touched"),
      button("Open the Folder", "folder", "The run's folder opens in Explorer"));
    parts.grid.addEventListener("click", event => {
      const row = event.target.closest("tr[data-name]");
      if (row) {
        load(row.dataset.name);
        draw();
      }
    });
    parts.grid.addEventListener("keydown", event => {
      const visible = [...parts.grid.querySelectorAll("tr[data-name]")].map(row => row.dataset.name);
      if (!visible.length) {
        return;
      }
      if (event.key === "Enter") {
        event.preventDefault();
        load(current() || visible[0]);
        return;
      }
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") {
        return;
      }
      event.preventDefault();
      const at = visible.indexOf(current());
      const next = Math.min(visible.length - 1, Math.max(0, at + (event.key === "ArrowDown" ? 1 : -1)));
      tab.selected = visible[next];
      draw();
      const row = parts.grid.querySelector(`tr[data-name="${CSS.escape(tab.selected)}"]`);
      if (row) {
        row.scrollIntoView({block: "nearest"});
      }
    });
    parts.filters.addEventListener("change", event => {
      const box = event.target.closest("input[data-filter]");
      if (!box) {
        return;
      }
      if (box.checked) {
        tab.hide.delete(box.dataset.filter);
      } else {
        tab.hide.add(box.dataset.filter);
      }
      tab.key = "";
      draw();
    });
    parts.acts.addEventListener("click", event => {
      const node = event.target.closest("button[data-hx]");
      const name = current();
      if (!node || node.disabled || !name) {
        return;
      }
      if (node.dataset.hx === "show") {
        load(name);
      } else {
        open(name, node.dataset.hx === "folder" ? "folder" : "board", node);
      }
    });
    tab.parts = parts;
  }

  function current() {
    const listed = runs();
    if (tab.selected && listed.some(run => run.name === tab.selected)) {
      return tab.selected;
    }
    return shownName() || (listed[0] ? listed[0].name : "");
  }

  function drawSaid(level) {
    const box = tab.parts && tab.parts.said;
    if (!box) {
      return;
    }
    box.hidden = !tab.said;
    box.innerHTML = tab.said ? `${icon(level || "note")}<span>${esc(tab.said)}</span>` : "";
  }

  function draw() {
    if (!tab.parts) {
      return;
    }
    const parts = tab.parts;
    const listed = runs();
    const selected = current();
    const shown = shownName();
    const counts = {};
    for (const run of listed) {
      const filter = lookOf(run).filter;
      counts[filter] = (counts[filter] || 0) + 1;
    }
    const rows = listed.filter(run => !tab.hide.has(lookOf(run).filter));
    const key = JSON.stringify([Boolean(tab.known), selected, shown, [...tab.hide], listed.map(run => [run.name, run.state, Math.round(Number(run.seconds) || 0),
      run.judged && run.judged.level, run.judged && run.judged.title, run.verdict, (run.progress || {}).stage])]);
    if (key === tab.key) {
      return;
    }
    tab.key = key;
    parts.head.textContent = listed.length
      ? `${plural(listed.length, "run")} of this board, the newest first - each one a copy in pcbx_out beside your board`
      : "";
    if (!listed.length) {
      parts.grid.innerHTML = tab.known ? '<div class="hx-empty">No run yet. Choose what to run in the toolbar and press Start</div>'
        : '<div class="hx-empty">Reading the runs ...</div>';
    } else if (!rows.length) {
      parts.grid.innerHTML = '<div class="hx-empty">Every run is filtered out: tick a box below</div>';
    } else {
      parts.grid.innerHTML = '<table class="hx-table"><colgroup><col class="hx-c-res"><col class="hx-c-what"><col class="hx-c-when">'
        + '<col class="hx-c-time"><col class="hx-c-says"></colgroup><thead><tr><th>Result</th><th>What</th><th>When</th>'
        + '<th class="hx-n">Time</th><th>What it says</th></tr></thead><tbody>'
        + rows.map(run => {
          const look = lookOf(run);
          const says = saysOf(run);
          const limit = Number(run.time_limit) ? ` of ${clock(run.time_limit)}` : "";
          const time = Number(run.seconds) || run.state === "running" ? `${clock(run.seconds)}${run.state === "running" ? limit : ""}` : "-";
          return `<tr data-name="${esc(run.name)}" aria-selected="${run.name === selected}"${run.name === shown ? ' class="hx-shown"' : ""} `
            + `title="${esc(run.name)}"><td class="hx-res">${icon(look.level)}<span>${esc(look.word)}</span></td>`
            + `<td>${esc(COMMANDS[run.command] || run.command || "")}</td><td>${esc(when(run.started))}</td>`
            + `<td class="hx-n">${esc(time)}</td><td class="hx-says" title="${esc(says)}">${esc(says)}</td></tr>`;
        }).join("") + "</tbody></table>";
    }
    parts.filters.innerHTML = listed.length ? '<span class="hx-show">Show:</span>' + FILTERS
      .filter(([filter]) => counts[filter] || filter !== "running")
      .map(([filter, word]) => `<label class="hx-check"><input type="checkbox" data-filter="${filter}" `
        + `${tab.hide.has(filter) ? "" : "checked"}><span>${esc(word)} <span class="hx-num">${counts[filter] || 0}</span></span></label>`)
      .join("") : "";
    const run = listed.find(entry => entry.name === selected);
    for (const node of parts.acts.querySelectorAll("button")) {
      node.disabled = !run || (node.dataset.hx === "open" && run.state === "running");
    }
  }

  /* ------------------------------------------------------------------------------------------ the tab */
  function badge(ctx) {
    const listed = ctx && Array.isArray(ctx.runs) ? ctx.runs : [];
    return listed.length ? {count: listed.length} : null;
  }

  function render(container, ctx) {
    tab.ctx = ctx;
    installStyle();
    build(container);
    draw();
  }

  function shown(container, ctx) {
    tab.ctx = ctx || tab.ctx;
    tab.selected = "";                              // the list opens on the run the Result tab shows
    tab.key = "";
    draw();
  }

  /* the runs change under the tab (a run starts, runs, ends): looked at every 2 s while the tab is in view */
  setInterval(() => {
    const parts = tab.parts;
    if (parts && parts.grid.offsetParent && !document.hidden) {
      draw();
    }
  }, 2000);

  const spec = {id: "history", title: "History", order: 80, badge, render, shown};
  if (window.pcbx && typeof window.pcbx.tab === "function") {
    window.pcbx.tab(spec);
  } else {
    (window.pcbxTabs = window.pcbxTabs || []).push(spec);
  }

  /* The tab's own layout; colours and fonts are the shell's (kit.css) */
  function installStyle() {
    if (document.getElementById("hx-tab-style")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "hx-tab-style";
    style.textContent = `
.hx-tab { height: 100%; min-height: 0; display: flex; flex-direction: column; gap: 5px; }
.hx-head { flex: none; color: var(--k-dim, #5A5A5A); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hx-head:empty { display: none; }
.hx-grid { flex: 1 1 auto; min-height: 60px; overflow: auto; border: 1px solid var(--k-border, #D9D9D9);
  background: var(--k-pane, #FFFFFF); outline: none; }
.hx-empty { padding: 6px; color: var(--k-dim, #5A5A5A); }
.hx-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
.hx-c-res { width: 118px; } .hx-c-what { width: 104px; } .hx-c-when { width: 104px; } .hx-c-time { width: 92px; }
.hx-table th { position: sticky; top: 0; z-index: 1; text-align: left; font-weight: normal; height: 22px; padding: 0 6px;
  background: var(--k-dialog, #F0F0F0); border-bottom: 1px solid var(--k-border, #D9D9D9); border-right: 1px solid var(--k-border, #D9D9D9); }
.hx-table td { height: 22px; padding: 0 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: default; }
.hx-table tr[aria-selected="true"] td { background: var(--k-sel, #CCE8FF); }
.hx-table tr.hx-shown td:first-child { box-shadow: inset 2px 0 0 var(--k-primary, #0078D7); }
.hx-res { display: flex; align-items: center; gap: 6px; }
.hx-res .k-icon, .hx-res .k-spin { flex: none; }
.hx-n { text-align: right; font-variant-numeric: tabular-nums; }
.hx-said { flex: none; display: flex; align-items: center; gap: 6px; padding: 3px 6px; border: 1px solid var(--k-border, #D9D9D9);
  border-radius: 2px; }
.hx-said[hidden] { display: none; }
.hx-foot { flex: none; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.hx-filters { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.hx-check { display: flex; align-items: center; gap: 4px; }
.hx-num { color: var(--k-dim, #5A5A5A); }
.hx-space { flex: 1 1 auto; }
.hx-acts { display: flex; gap: 6px; }
`;
    document.head.appendChild(style);
  }
})();
