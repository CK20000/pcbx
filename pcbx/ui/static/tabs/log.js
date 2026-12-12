/*
 * pcbx - the Log tab (pcbx/ui/static/tabs/log.js; ROUND UI-3, card A-834, BUILDER-A).
 *
 * A run's log as KiCad shows a report: one monospace pane that scrolls inside itself, the time of each line dimmed, a
 * problem in red, a locked block in green. Above it the run (the one running, else the one the Result tab shows, or
 * any other), a filter box and "Only problems"; "Follow the end" keeps the newest line in view while a run writes.
 *
 * Data: ctx.runs, ctx.shown; GET /api/run?name= (its log, else its output). Built on the shell's look (kit.css).
 */
(function () {
  "use strict";

  const COMMANDS = {check: "Check", rules: "Rules", route: "Route", place: "Place", all: "Place + route"};
  const LOG_LINE = /^(\d\d:\d\d:\d\d)\s+([\d.]+)s\s+(.*)$/;
  const BAD = /\b(NOT LOCKED|not locked|failed|fails|error|errors|Traceback|Exception|could not|cannot|not placed|not routed|unrouted|missing|stopped|timed out|time limit|over a limit|in a hurry|gave up)\b/i;
  /* "0 not locked", "no errors", "0 placed in a hurry": a count of nothing is not a problem */
  const ZERO = /\b(?:0|no)\s+(?:NOT LOCKED|not locked|failed|fails|errors?|warnings?|problems?|not placed|not routed|unrouted|missing|placed in a hurry|in a hurry|over a limit)\b/gi;
  const GOOD = /\bLOCKED\b|exit code 0\b|gate passed|: ok, 0 breaks|no errors/;

  const tab = {
    ctx: null,
    parts: null,
    picked: "",            // a run picked in the drop-down ("" = follow: the running run, else the one Result shows)
    details: {},           // run name -> {lines, at, state}
    loading: "",
    filter: "",
    only: false,
    follow: true,
    key: "",
    timer: 0,
  };

  /* ------------------------------------------------------------------------------------------ small helpers */
  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[character]));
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

  function plural(count, one, many) {
    return `${count} ${count === 1 ? one : (many || one + "s")}`;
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

  /* the shell's list is empty: it may not have been read yet - "No run yet" only once the server said so */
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

  /* the run whose log is shown: the one picked, else the one running, else the one the Result tab shows */
  function currentRun() {
    const listed = runs();
    const picked = listed.find(run => run.name === tab.picked);
    if (picked) {
      return picked;
    }
    return listed.find(run => run.state === "running") || listed.find(run => run.name === shownName()) || listed[0] || null;
  }

  function problem(text) {
    return BAD.test(String(text).replace(ZERO, ""));
  }

  /* ------------------------------------------------------------------------------------------ loading */
  async function load(run) {
    const name = run.name;
    const known = tab.details[name];
    const fresh = known && (run.state !== "running" ? known.state === run.state : Date.now() - known.at < 1800);
    if (fresh || tab.loading === name) {
      return;
    }
    tab.loading = name;
    let answer;
    try {
      answer = await tab.ctx.api(`/api/run?name=${encodeURIComponent(name)}`);
    } catch (error) {
      answer = {error: "no answer from the server"};
    }
    tab.loading = "";
    if (answer && !answer.error) {
      const log = Array.isArray(answer.log) && answer.log.length ? answer.log
        : (Array.isArray(answer.output) ? answer.output.filter(line => !String(line).startsWith("{")) : []);
      tab.details[name] = {lines: log.map(String), at: Date.now(), state: run.state};
    } else if (!known) {
      tab.details[name] = {lines: [], error: (answer && answer.error) || "no answer", at: Date.now(), state: run.state};
    }
    draw();
  }

  /* ------------------------------------------------------------------------------------------ drawing */
  function build(container) {
    container.classList.add("lx-tab");
    container.innerHTML = '<div class="lx-bar">'
      + '<label class="lx-field">Run <select data-role="runs" aria-label="Run"></select></label>'
      + '<input type="search" class="lx-filter" data-role="filter" placeholder="Filter the lines" aria-label="Filter the lines">'
      + '<label class="lx-tick"><input type="checkbox" data-role="only"> Only problems</label>'
      + '<label class="lx-tick"><input type="checkbox" data-role="follow" checked> Follow the end</label>'
      + '<span class="lx-space"></span><span class="lx-meta" data-role="meta"></span></div>'
      + '<pre class="lx-pane" data-role="pane" tabindex="0" aria-label="Log"></pre>';
    const parts = {};
    for (const node of container.querySelectorAll("[data-role]")) {
      parts[node.dataset.role] = node;
    }
    parts.runs.addEventListener("change", event => {
      tab.picked = event.target.value;
      tab.key = "";
      draw();
    });
    parts.filter.addEventListener("input", event => {
      tab.filter = event.target.value;
      clearTimeout(tab.timer);
      tab.timer = setTimeout(() => {
        tab.key = "";
        draw();
      }, 150);
    });
    parts.only.addEventListener("change", event => {
      tab.only = event.target.checked;
      tab.key = "";
      draw();
    });
    parts.follow.addEventListener("change", event => {
      tab.follow = event.target.checked;
      if (tab.follow) {
        parts.pane.scrollTop = parts.pane.scrollHeight;
      }
    });
    tab.parts = parts;
  }

  function lineHtml(line) {
    const found = String(line).match(LOG_LINE);
    const text = found ? found[3] : String(line);
    const tone = problem(text) ? "lx-bad" : (GOOD.test(text) ? "lx-good" : "");
    const body = tone ? `<span class="${tone}">${esc(text)}</span>` : esc(text);
    return found ? `<span class="lx-t">${found[1]} ${found[2].padStart(7)}s</span>  ${body}` : body;
  }

  function draw() {
    if (!tab.parts) {
      return;
    }
    const parts = tab.parts;
    const listed = runs();
    const run = currentRun();
    const options = listed.map(entry => `<option value="${esc(entry.name)}"${run && entry.name === run.name ? " selected" : ""}>`
      + `${esc(COMMANDS[entry.command] || entry.command || "Run")} · ${esc(when(entry.started) || entry.name)}`
      + `${entry.state === "running" ? " (running)" : ""}</option>`).join("");
    if (parts.runs.dataset.html !== options) {
      parts.runs.dataset.html = options;
      parts.runs.innerHTML = options;
    }
    parts.runs.disabled = listed.length < 2;
    if (!run) {
      parts.meta.textContent = "";
      parts.pane.innerHTML = tab.known ? '<span class="lx-t">No run yet: the log of a run shows here</span>'
        : '<span class="lx-t">Reading the runs ...</span>';
      tab.key = "";
      return;
    }
    load(run);
    const known = tab.details[run.name];
    const lines = known ? known.lines : [];
    const words = tab.filter.trim().toLowerCase();
    const problems = lines.filter(line => problem((String(line).match(LOG_LINE) || [])[3] || String(line))).length;
    const shown = lines.filter(line => {
      const text = (String(line).match(LOG_LINE) || [])[3] || String(line);
      return (!tab.only || problem(text)) && (!words || String(line).toLowerCase().includes(words));
    });
    const key = JSON.stringify([run.name, lines.length, known && known.error, tab.only, words]);
    parts.meta.textContent = known
      ? `${run.state === "running" ? "running · " : ""}${plural(lines.length, "line")} · ${plural(problems, "problem")}`
        + `${shown.length !== lines.length ? ` · ${shown.length} shown` : ""}`
      : "reading ...";
    if (key === tab.key) {
      return;
    }
    tab.key = key;
    const atEnd = parts.pane.scrollHeight - parts.pane.scrollTop - parts.pane.clientHeight < 24;
    if (!known) {
      parts.pane.innerHTML = '<span class="lx-t">Reading the log ...</span>';
    } else if (known.error && !lines.length) {
      parts.pane.innerHTML = `<span class="lx-bad">The log could not be read: ${esc(known.error)}</span>`;
    } else if (!lines.length) {
      parts.pane.innerHTML = '<span class="lx-t">No line yet</span>';
    } else if (!shown.length) {
      parts.pane.innerHTML = `<span class="lx-t">No line fits${tab.only ? " - no problem in this log" : " the filter"}</span>`;
    } else {
      parts.pane.innerHTML = shown.map(lineHtml).join("\n");
    }
    if (tab.follow && (atEnd || run.state === "running" || !parts.pane.dataset.run || parts.pane.dataset.run !== run.name)) {
      parts.pane.scrollTop = parts.pane.scrollHeight;
    }
    parts.pane.dataset.run = run.name;
  }

  /* ------------------------------------------------------------------------------------------ the tab */
  function render(container, ctx) {
    tab.ctx = ctx;
    installStyle();
    build(container);
    draw();
  }

  function shown(container, ctx) {
    tab.ctx = ctx || tab.ctx;
    tab.key = "";
    draw();
  }

  /* a running run writes on: its log is asked again every 2 s while the tab is in view */
  setInterval(() => {
    const parts = tab.parts;
    if (parts && parts.pane.offsetParent && !document.hidden) {
      draw();
    }
  }, 2000);

  const spec = {id: "log", title: "Log", order: 90, render, shown};
  if (window.pcbx && typeof window.pcbx.tab === "function") {
    window.pcbx.tab(spec);
  } else {
    (window.pcbxTabs = window.pcbxTabs || []).push(spec);
  }

  /* The tab's own layout; colours and fonts are the shell's (kit.css) */
  function installStyle() {
    if (document.getElementById("lx-tab-style")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "lx-tab-style";
    style.textContent = `
.lx-tab { height: 100%; min-height: 0; display: flex; flex-direction: column; gap: 5px; }
.lx-bar { flex: none; display: flex; align-items: center; gap: 10px; min-height: 24px; white-space: nowrap; }
.lx-field, .lx-tick { display: flex; align-items: center; gap: 5px; }
.lx-filter { width: 220px; min-width: 100px; }
.lx-space { flex: 1 1 auto; }
.lx-meta { color: var(--k-dim, #5A5A5A); overflow: hidden; text-overflow: ellipsis; }
.lx-pane { flex: 1 1 auto; min-height: 0; margin: 0; padding: 4px 6px; overflow: auto; white-space: pre; outline: none;
  font: 12px/1.45 "Cascadia Mono", Consolas, "Courier New", monospace; color: var(--k-text, #000000);
  background: var(--k-pane, #FFFFFF); border: 1px solid var(--k-border, #D9D9D9); }
.lx-t { color: var(--k-dim, #5A5A5A); }
.lx-bad { color: #D13438; }
.lx-good { color: #107C10; }
[data-theme="dark"] .lx-bad { color: #F1707B; }
[data-theme="dark"] .lx-good { color: #6CCB5F; }
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) .lx-bad { color: #F1707B; }
  :root:not([data-theme="light"]) .lx-good { color: #6CCB5F; }
}
`;
    document.head.appendChild(style);
  }
})();
