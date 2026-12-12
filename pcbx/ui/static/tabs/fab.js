/*
 * pcbx - the Fab tab (pcbx/ui/static/tabs/fab.js; ROUND UI-3, card A-832, BUILDER-A).
 *
 * Ready for the fab? for a finished run, as KiCad's Design Rules Checker lists its violations: the verdict pill and its
 * sentence on top; on the left one line per problem, per thing pcbx did not check and per thing it proved, with the
 * selected line's What to do and its button; on the right the order files (Gerbers, drill, positions, parts list in one
 * zip) and what the run changed on the board.
 *
 * Data: ctx.runs (the shell's /api/runs), GET /api/ext/fab, /api/ext/changes, /api/ext/order (+ POST to start and stop
 * the order files), POST /api/open, /api/ext/prepare. Built on the shell's kit (static/kit.js).
 */
(function () {
  "use strict";

  const LEVEL = {stop: "error", warn: "warning", info: "note", ok: "ok"};
  const ORDER = ["error", "warning", "note", "ok"];
  const COMMANDS = {check: "Check", rules: "Rules", route: "Route", place: "Place", all: "Place + route"};
  const SMALL_WORDS = new Set(["a", "an", "the", "and", "or", "nor", "but", "to", "of", "in", "on", "at", "by", "for", "with",
    "as", "from", "into", "per", "via", "than"]);

  const tab = {
    ctx: null,
    panes: null,
    list: null,
    listKey: "",
    run: "",              // the run shown
    picked: "",           // the run picked in this tab's drop-down ("" = follow the shell)
    shellRun: "",         // the run the shell showed when last looked at
    fab: {},              // run name -> /api/ext/fab answer, {loading} or {error, at}
    changes: {},          // run name -> /api/ext/changes answer, {loading} or {error, at}
    order: {},            // run name -> /api/ext/order answer
    orderTimer: 0,
    said: "",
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

  function plain(value) {
    return String(value ?? "").replace(/`([^`]+)`/g, "$1").replace(/\*\*([^*]+)\*\*/g, "$1").trim();
  }

  function words(entry) {
    if (typeof entry === "string") {
      return plain(entry);
    }
    return entry ? plain(entry.text || entry.title || entry.what || "") : "";
  }

  /* KiCad's header capitalization for buttons, no trailing period */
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
        return piece;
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

  function runLabel(run) {
    return `${COMMANDS[run.command] || run.command || "Run"} · ${when(run.started) || run.name}`;
  }

  function status(text) {
    const ctx = tab.ctx || {};
    if (typeof ctx.status === "function" && text) {
      try {
        ctx.status(text);
      } catch (error) {
        /* the shell's status bar */
      }
    }
  }

  function badges() {
    if (window.pcbx && typeof window.pcbx.badges === "function") {
      window.pcbx.badges();
    }
  }

  function icon(level) {
    return typeof ui().icon === "function" ? ui().icon(level) : "";
  }

  function say(text, level) {
    tab.said = text || "";
    tab.saidLevel = level || "note";
    const box = tab.panes && tab.panes.said;
    if (box) {
      box.hidden = !tab.said;
      box.innerHTML = tab.said ? `${icon(tab.saidLevel)}<span>${esc(tab.said)}</span>` : "";
    }
    status(text);
  }

  async function api(path, body) {
    const ctx = tab.ctx || {};
    try {
      return await ctx.api(path, body);
    } catch (error) {
      return {error: "no answer from the server"};
    }
  }

  /* ------------------------------------------------------------------------------------------ the run shown */
  function finished(ctx) {
    const runs = ctx && Array.isArray(ctx.runs) ? ctx.runs : [];
    return runs.filter(run => run && run.name && run.state !== "running");
  }

  function shellRun(ctx) {
    const shown = ctx ? ctx.shown : "";
    return typeof shown === "string" ? shown : (shown && shown.name) || "";
  }

  function currentRun(ctx) {
    const runs = finished(ctx);
    const shell = shellRun(ctx);
    if (shell !== tab.shellRun) {
      tab.shellRun = shell;                    // the shell moved to another run (History, a new result): follow it
      tab.picked = "";
    }
    const wanted = tab.picked || shell;
    return runs.find(run => run.name === wanted) || runs[0] || null;
  }

  /* ------------------------------------------------------------------------------------------ loading */
  function load(run, onlyFab) {
    if (!run) {
      return;
    }
    const name = run.name;
    const stale = known => !known || (known.error && !known.loading && Date.now() - (known.at || 0) > 30000);
    if (stale(tab.fab[name])) {
      tab.fab[name] = {loading: true};
      api(`/api/ext/fab?run=${encodeURIComponent(name)}`).then(answer => {
        tab.fab[name] = answer && !answer.error && typeof answer === "object" ? answer
          : {error: (answer && answer.error) || "no answer", at: Date.now()};
        draw();
        badges();
      });
    }
    if (onlyFab) {
      return;                                       // the tab's count needs the fab answer only
    }
    if (stale(tab.changes[name])) {
      tab.changes[name] = {loading: true};
      api(`/api/ext/changes?run=${encodeURIComponent(name)}`).then(answer => {
        tab.changes[name] = answer && !answer.error && typeof answer === "object" ? answer
          : {error: (answer && answer.error) || "no answer", at: Date.now()};
        draw();
      });
    }
    if (!tab.order[name]) {
      loadOrder(name);
    }
  }

  async function loadOrder(name) {
    const answer = await api(`/api/ext/order?run=${encodeURIComponent(name)}`);
    if (answer && !answer.error) {
      tab.order[name] = answer;
    } else if (!tab.order[name]) {
      tab.order[name] = {state: "none", error: (answer && answer.error) || ""};
    }
    draw();
    clearTimeout(tab.orderTimer);
    if ((tab.order[name] || {}).state === "working") {
      tab.orderTimer = setTimeout(() => loadOrder(name), 1500);
    }
  }

  /* ------------------------------------------------------------------------------------------ the buttons */
  async function makeOrder(name) {
    tab.order[name] = {...(tab.order[name] || {}), state: "working", step: "starting ..."};
    draw();
    const answer = await api("/api/ext/order", {run: name});
    if (answer && answer.error) {
      tab.order[name] = {state: "failed", title: `The order files could not be started: ${answer.error}`, details: answer.details || []};
      draw();
      return;
    }
    tab.order[name] = {...(answer || {}), state: (answer && answer.state) || "working"};
    draw();
    clearTimeout(tab.orderTimer);
    tab.orderTimer = setTimeout(() => loadOrder(name), 1200);
  }

  async function stopOrder(name) {
    await api("/api/ext/order", {run: name, do: "stop"});
    loadOrder(name);
  }

  async function openResult(name, node) {
    if (node) {
      node.disabled = true;
    }
    const answer = await api("/api/open", {name, what: "board"});
    if (node) {
      node.disabled = false;
    }
    if (answer.error || answer.ok === false) {
      say(`Could not open it: ${answer.error || "the server said no"}${answer.message ? ` ${answer.message}` : ""}`, "error");
      return;
    }
    say(answer.message || "The result opens in KiCad - a copy; your board is not touched.", "ok");
  }

  function show(refs) {
    const ctx = tab.ctx || {};
    if (typeof ctx.show === "function") {
      ctx.show(refs);
      return;
    }
    if (typeof ctx.select === "function") {
      ctx.select("result");
    }
    status(`${refs.join(", ")}: see the After picture of the Result tab`);
  }

  /* "Add U1 and run again": pcbx's copy with the part, then the same run on it */
  async function prepareAndRun(run, action, node) {
    const args = action.args || {};
    if (node) {
      node.disabled = true;
    }
    say(`Adding ${(args.refs || []).join(", ")} to pcbx's copy of the board ...`, "note");
    const body = {refs: args.refs || []};
    if (args.lib_ids) {
      body.lib_ids = args.lib_ids;
    }
    const answer = await api("/api/ext/prepare", body);
    if (node) {
      node.disabled = false;
    }
    if (!answer || !answer.input) {
      say(`The copy could not be made: ${(answer && (answer.message || answer.error)) || "no answer"}`, "error");
      return;
    }
    const ctx = tab.ctx || {};
    const note = answer.message || `pcbx's copy with ${(args.refs || []).join(", ")} added`;
    if (typeof ctx.set !== "function") {
      say(`${note}. This page cannot hand the copy to Start yet.`, "warning");
      return;
    }
    ctx.set({input: answer.input, inputNote: note, inputRefs: (answer.added || []).map(entry => entry.ref || entry).concat(args.refs || []),
      command: action.command || run.command, ...(run.time_limit !== undefined ? {limit: Number(run.time_limit) || 0} : {})});
    if (typeof ctx.start === "function") {
      ctx.start();
      say(`${note}: the run starts on that copy. Your board is not touched.`, "ok");
      return;
    }
    const start = document.getElementById("tb-start");
    if (start && !start.disabled) {
      start.click();
      say(`${note}: the run starts on that copy. Your board is not touched.`, "ok");
    } else {
      say(`${note}: press Start - it runs on that copy. Your board is not touched.`, "ok");
    }
  }

  function actionOf(run, problem) {
    const action = problem.action && problem.action.label ? problem.action : null;
    const refs = (Array.isArray(problem.refs) ? problem.refs : []).map(String);
    if (!action) {
      return refs.length ? {label: "Show on Board", run: () => show(refs)} : null;
    }
    const label = titleCase(action.label);
    if (action.kind === "show") {
      const wanted = ((action.args || {}).refs || refs).map(String);
      return wanted.length ? {label, run: () => show(wanted)} : null;
    }
    if (action.kind === "prepare") {
      return {label, primary: true, run: (line, node) => prepareAndRun(run, action, node)};
    }
    if (action.kind === "open") {
      return {label, run: (line, node) => openResult(run.name, node)};
    }
    return null;
  }

  /* ------------------------------------------------------------------------------------------ the verdict and its lines */
  function verdict(fab) {
    const problems = (fab.problems || []).filter(problem => problem && words(problem));
    const stops = problems.some(problem => !problem.level || problem.level === "stop");
    const ready = (Boolean(fab.ready) || fab.level === "ready" || fab.level === "check") && !stops;
    const careful = ready && (fab.level === "check" || problems.some(problem => problem.level === "warn"));
    const level = ready ? (careful ? "warning" : "ok") : "error";
    const word = ready ? (careful ? "Check First" : "Yes") : "Not Yet";
    let title = plain(fab.title);
    if (!title) {
      title = ready ? "Ready to order." : "Not ready to order: the problems below must change first.";
    }
    return {level, word, title, ready};
  }

  function items(run, fab) {
    const found = [];
    for (const problem of fab.problems || []) {
      const text = words(problem);
      if (!text) {
        continue;
      }
      const refs = (Array.isArray(problem.refs) ? problem.refs : []).map(String);
      found.push({
        key: `p:${text}`,
        level: LEVEL[problem.level] || "error",
        text,
        detail: refs.length ? `Parts: ${refs.join(", ")}` : "",
        fix: plain(problem.fix),
        action: actionOf(run, problem),
        refs,
      });
    }
    for (const entry of fab.not_checked || []) {
      const text = words(entry);
      if (text) {
        found.push({key: `n:${text}`, level: "note", text, detail: "Not checked by pcbx: check it yourself before you order",
          fix: "", action: null, refs: []});
      }
    }
    for (const entry of fab.proven || []) {
      const text = words(entry);
      if (text) {
        found.push({key: `o:${text}`, level: "ok", text, detail: "Proven by pcbx on the result board", fix: "", action: null, refs: []});
      }
    }
    found.sort((a, b) => ORDER.indexOf(a.level) - ORDER.indexOf(b.level));
    return found;
  }

  /* ------------------------------------------------------------------------------------------ the order files and the changes */
  function orderHtml(name, ready) {
    const order = tab.order[name] || {};
    const state = order.state || "none";
    if (state === "working") {
      return `<div class="fx-line"><span class="k-spin" aria-hidden="true"></span><span>Making the order files: `
        + `${esc(order.step || "starting ...")}</span></div><div class="fx-acts"><button type="button" class="k-btn" `
        + `data-fx="order-stop">Stop</button></div>`;
    }
    if (state === "done" || state === "failed" || state === "stopped") {
      const level = state === "done" ? (order.level === "ready" ? "ok" : (order.level === "not_ready" ? "error" : "warning")) : "error";
      const word = state === "done" ? (level === "ok" ? "Made" : (level === "warning" ? "Made - Check" : "Made - Not Ready"))
        : (state === "stopped" ? "Stopped" : "Failed");
      const files = (order.files || []).map(file => String(file.name || file));
      const zip = files.find(file => /\.zip$/i.test(file));
      const warnings = (order.warnings || []).map(words).filter(Boolean);
      return `<div class="fx-line"><span class="k-pill k-${level}">${icon(level)}<b>${esc(word)}</b></span>`
        + `<span>${esc(plain(order.title))}</span></div>`
        + (zip ? `<div class="fx-line">${icon("ok")}<span>The zip for your fab: <b>${esc(zip.split("/").pop())}</b> - in the order `
          + "folder inside the run's folder</span></div>" : "")
        + (warnings.length ? `<ul class="fx-warn">${warnings.map(text => `<li>${icon("warning")}<span>${esc(text)}</span></li>`).join("")}</ul>` : "")
        + (files.length ? `<div class="fx-files" title="${esc(files.join("\n"))}">${plural(files.length, "file")}: `
          + `${esc(files.map(file => file.split("/").pop()).join(", "))}</div>` : "")
        + `<div class="fx-acts"><button type="button" class="k-btn" data-fx="order">Make Them Again</button></div>`;
    }
    return `<div class="fx-line"><span>${esc(plain(order.title) || "Gerbers, drill, positions and the parts list, in one zip for your fab.")}</span></div>`
      + `<div class="fx-acts"><button type="button" class="k-btn${ready ? " primary" : ""}" data-fx="order">`
      + `${ready ? "Make Order Files" : "Make Order Files Anyway"}</button></div>`;
  }

  function partChange(part) {
    const said = [];
    if (part.added) {
      said.push("added");
    } else if (part.removed) {
      said.push("removed");
    } else {
      if (Number(part.moved_mm)) {
        said.push(`moved ${round(part.moved_mm)} mm`);
      }
      if (part.rotated && Number(part.turned_deg)) {
        said.push(`turned ${Math.abs(Math.round(Number(part.turned_deg)))}°`);
      }
      if (part.flipped) {
        said.push("to the other side");
      }
    }
    return `${part.ref} ${said.join(", ") || "unchanged"}`;
  }

  function changesHtml(name) {
    const changes = tab.changes[name];
    if (!changes || changes.loading) {
      return '<div class="fx-hint">Reading what changed ...</div>';
    }
    if (changes.error) {
      return `<div class="fx-hint">What changed could not be read: ${esc(changes.error)}</div>`;
    }
    const rows = [];
    const parts = (Array.isArray(changes.parts) ? changes.parts : []).filter(part => part && part.ref);
    rows.push(["Parts", parts.length ? `${plural(parts.length, "part")}: ${parts.map(partChange).join(" · ")}` : "No part moved"]);
    const tracks = changes.tracks || {};
    const vias = changes.vias || {};
    const nets = tracks.by_net && typeof tracks.by_net === "object" ? Object.entries(tracks.by_net) : [];
    const counted = (trackCount, viaCount, word) => {
      const bits = [];
      if (Number(trackCount)) {
        bits.push(plural(Number(trackCount), "track"));
      }
      if (Number(viaCount)) {
        bits.push(plural(Number(viaCount), "via"));
      }
      return bits.length ? `${bits.join(" and ")} ${word}` : "";
    };
    let copper = [counted(tracks.added, vias.added, "added"), counted(tracks.removed, vias.removed, "removed")]
      .filter(Boolean).join(", ") || "No track or via added or removed";
    if (copper && !Number(tracks.removed) && !Number(vias.removed) && (Number(tracks.added) || Number(vias.added))) {
      copper += ", nothing removed";
    }
    if (nets.length) {
      copper += ` (${nets.map(([net, count]) => {
        const added = Number((count || {}).added) || 0;
        const removed = Number((count || {}).removed) || 0;
        return `${net} ${added ? `+${added}` : ""}${added && removed ? " " : ""}${removed ? `-${removed}` : ""}`;
      }).join(", ")})`;
    }
    rows.push(["Copper", copper]);
    const zones = changes.zones || {};
    const zoneWords = [["refilled", "filled again"], ["added", "added"], ["removed", "removed"]]
      .filter(([key]) => (zones[key] || []).length).map(([key, word]) => `${word}: ${(zones[key] || []).map(words).join(", ")}`);
    rows.push(["Copper zones", zoneWords.length ? zoneWords.join(" · ") : "Not changed"]);
    const rules = (Array.isArray(changes.rules) ? changes.rules : []).map(words).filter(Boolean);
    rows.push(["Design rules", rules.length ? rules.join(" · ") : (changes.rules_changed ? "Changed" : "Not changed")]);
    const drc = changes.drc || {};
    if (changes.drc_text || drc.new !== undefined) {
      rows.push(["KiCad's check", plain(changes.drc_text) || `${drc.new} new, ${drc.already_there} already there`]);
    }
    return `<div class="fx-sum">${esc(plain(changes.summary) || "See the rows below")}</div><div class="fx-grid">`
      + rows.map(([label, value]) => `<div class="fx-lab">${esc(label)}</div><div class="fx-val">${esc(value)}</div>`).join("")
      + "</div>";
  }

  /* ------------------------------------------------------------------------------------------ drawing */
  function build(container) {
    container.classList.add("fx-tab");
    container.innerHTML = `<div class="fx-head"><span class="fx-pill" data-role="pill"></span><span class="fx-title" data-role="title"></span>`
      + '<span class="fx-space"></span><label class="fx-run">Run <select data-role="runs" aria-label="Run"></select></label></div>'
      + '<div class="fx-said" data-role="said" hidden></div><div class="fx-body" data-role="body"></div>';
    const body = container.querySelector('[data-role="body"]');
    const panes = ui().split(body, {ratio: 0.5, key: "fab"});
    panes.left.classList.add("fx-left");
    panes.right.classList.add("fx-right");
    panes.right.innerHTML = '<fieldset class="fx-group fx-order"><legend>Order Files</legend><div data-role="order"></div></fieldset>'
      + '<fieldset class="fx-group fx-changes"><legend>What Changed</legend><div class="fx-scroll" data-role="changes"></div></fieldset>';
    tab.panes = {
      container,
      pill: container.querySelector('[data-role="pill"]'),
      title: container.querySelector('[data-role="title"]'),
      runs: container.querySelector('[data-role="runs"]'),
      said: container.querySelector('[data-role="said"]'),
      left: panes.left,
      right: panes.right,
      order: panes.right.querySelector('[data-role="order"]'),
      changes: panes.right.querySelector('[data-role="changes"]'),
    };
    tab.panes.runs.addEventListener("change", event => {
      tab.picked = event.target.value;
      tab.listKey = "";
      draw();
    });
    panes.right.addEventListener("click", event => {
      const button = event.target.closest("button[data-fx]");
      if (!button || button.disabled || !tab.run) {
        return;
      }
      if (button.dataset.fx === "order") {
        makeOrder(tab.run);
      } else if (button.dataset.fx === "order-stop") {
        stopOrder(tab.run);
      }
    });
    say(tab.said, tab.saidLevel);
  }

  function drawRuns(runs, run) {
    const select = tab.panes.runs;
    const html = runs.map(entry => `<option value="${esc(entry.name)}"${run && entry.name === run.name ? " selected" : ""}>`
      + `${esc(runLabel(entry))}</option>`).join("");
    if (select.dataset.html !== html) {
      select.dataset.html = html;
      select.innerHTML = html;
    }
    select.disabled = runs.length < 2;
    select.closest("label").hidden = !runs.length;
  }

  function drawList(found, empty) {
    const key = JSON.stringify([tab.run, empty, found.map(item => [item.key, item.level, item.action ? item.action.label : ""])]);
    if (key === tab.listKey) {
      return;
    }
    tab.listKey = key;
    const before = tab.list && tab.list.selected ? tab.list.selected.key : "";
    if (!tab.list) {
      tab.panes.left.innerHTML = "";
      tab.list = ui().list(tab.panes.left, found, {filters: true, empty,
        footer: ui().button("Open in KiCad", (event, node) => tab.run && openResult(tab.run, node),
          {title: "The result board opens in KiCad - a copy; your board is not touched"})});
    } else {
      tab.list.set(found);
    }
    const footer = tab.panes.left.querySelector(".k-footer");
    if (footer) {
      footer.hidden = !tab.run;
    }
    const again = found.findIndex(item => item.key === before);
    const first = found.findIndex(item => item.level === "error" || item.level === "warning");
    const chosen = again >= 0 ? again : first;
    if (chosen >= 0) {
      tab.list.select(chosen);
    }
  }

  function draw() {
    if (!tab.panes) {
      return;
    }
    const ctx = tab.ctx || {};
    const runs = finished(ctx);
    const run = currentRun(ctx);
    const panes = tab.panes;
    drawRuns(runs, run);
    if (!run) {
      tab.run = "";
      panes.pill.innerHTML = "";
      panes.title.textContent = "No finished run yet. Choose what to run in the toolbar and press Start";
      drawList([], "Ready for the fab? is answered for a finished run");
      panes.order.innerHTML = '<div class="fx-hint">The order files are made from a finished run</div>';
      panes.changes.innerHTML = '<div class="fx-hint">What a run changed shows here</div>';
      return;
    }
    if (tab.run !== run.name) {
      tab.run = run.name;
      clearTimeout(tab.orderTimer);
    }
    load(run);
    const fab = tab.fab[run.name] || {loading: true};
    if (fab.loading) {
      panes.pill.innerHTML = "";
      panes.title.textContent = "Checking the result for the fab ...";
      drawList([], "Checking ...");
    } else if (fab.error) {
      panes.pill.innerHTML = `<span class="k-pill k-error">${icon("error")}<b>Not Known</b></span>`;
      panes.title.textContent = `Ready for the fab? could not be answered: ${fab.error}`;
      drawList([], "No answer for this run");
    } else {
      const said = verdict(fab);
      panes.pill.innerHTML = `<span class="k-pill k-${said.level}">${icon(said.level)}<b>${esc(said.word)}</b></span>`;
      panes.title.textContent = said.title;
      panes.title.title = said.title;
      drawList(items(run, fab), "Nothing to show");
    }
    const ready = !fab.loading && !fab.error && verdict(fab).ready;
    const orderHtmlNow = orderHtml(run.name, ready);
    if (panes.order.dataset.html !== orderHtmlNow) {
      panes.order.dataset.html = orderHtmlNow;
      panes.order.innerHTML = orderHtmlNow;
    }
    const changesNow = changesHtml(run.name);
    if (panes.changes.dataset.html !== changesNow) {
      panes.changes.dataset.html = changesNow;
      panes.changes.innerHTML = changesNow;
    }
  }

  /* ------------------------------------------------------------------------------------------ the tab */
  function badge(ctx) {
    const run = currentRun(ctx);
    if (!run) {
      return null;
    }
    const fab = tab.fab[run.name];
    if (!fab) {
      if (!tab.ctx && ctx) {
        tab.ctx = ctx;
      }
      load(run, true);                             // the count is known before the tab is first opened
      return null;
    }
    if (fab.loading || fab.error) {
      return null;
    }
    const problems = (fab.problems || []).filter(problem => problem && words(problem));
    const stops = problems.filter(problem => !problem.level || problem.level === "stop").length;
    const warns = problems.filter(problem => problem.level === "warn").length;
    return {count: stops + warns, level: stops ? "error" : (warns ? "warning" : "ok")};      // notes are not counted
  }

  function render(container, ctx) {
    tab.ctx = ctx;
    installStyle();
    build(container);
    draw();
  }

  function shown(container, ctx) {
    tab.ctx = ctx || tab.ctx;
    draw();
  }

  /* the runs change under the tab (a run ends, History picks another): looked at every 2 s while the tab is in view */
  setInterval(() => {
    const panes = tab.panes;
    if (panes && panes.container.offsetParent && !document.hidden) {
      draw();
    }
  }, 2000);

  const spec = {id: "fab", title: "Fab", order: 50, badge, render, shown};
  if (window.pcbx && typeof window.pcbx.tab === "function") {
    window.pcbx.tab(spec);
  } else {
    (window.pcbxTabs = window.pcbxTabs || []).push(spec);
  }

  /* The tab's own layout; colours, fonts, the list and the pills are the shell's (kit.css) */
  function installStyle() {
    if (document.getElementById("fx-tab-style")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "fx-tab-style";
    style.textContent = `
.fx-tab { height: 100%; min-height: 0; display: flex; flex-direction: column; gap: 5px; }
.fx-head { flex: none; display: flex; align-items: center; gap: 8px; min-height: 24px; }
.fx-title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fx-space { flex: 1 1 auto; }
.fx-run { flex: none; display: flex; align-items: center; gap: 5px; }
.fx-run[hidden] { display: none; }
.fx-said { flex: none; display: flex; align-items: center; gap: 6px; padding: 3px 6px; border: 1px solid var(--k-border, #D9D9D9);
  border-radius: 2px; background: var(--k-pane, #FFFFFF); }
.fx-said[hidden] { display: none; }
.fx-body { flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column; }
.fx-body > * { flex: 1 1 auto; min-height: 0; }
.fx-left, .fx-right { display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; }
.fx-left > * { flex: 1 1 auto; min-height: 0; }
.fx-right { gap: 6px; }
.fx-group { margin: 0; padding: 4px 8px 6px; border: 1px solid var(--k-border, #D9D9D9); border-radius: 2px; min-width: 0; }
.fx-group legend { padding: 0 3px; }
.fx-order { flex: none; max-height: 45%; overflow: auto; }
.fx-changes { flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column; }
.fx-scroll { flex: 1 1 auto; min-height: 0; overflow: auto; }
.fx-line { display: flex; align-items: center; gap: 6px; min-height: 22px; }
.fx-acts { display: flex; gap: 6px; padding-top: 4px; }
.fx-warn { margin: 2px 0; padding: 0; list-style: none; }
.fx-warn li { display: flex; align-items: flex-start; gap: 6px; min-height: 20px; }
.fx-files { color: var(--k-dim, #5A5A5A); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.fx-hint { color: var(--k-dim, #5A5A5A); padding: 2px 0; }
.fx-sum { padding: 2px 0 5px; }
.fx-grid { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 3px 10px; }
.fx-lab { color: var(--k-dim, #5A5A5A); white-space: nowrap; }
.fx-val { min-width: 0; overflow-wrap: anywhere; }
`;
    document.head.appendChild(style);
  }
})();
