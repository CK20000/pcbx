/*
 * pcbx - the Checks panel (pcbx/ui/static/panels/check.js; BUILDER-A, task A-810 of the owner's order no. 49).
 *
 * The newest `pcbx check` of the board: KiCad's own check (errors by type, unconnected items by net, the parity with
 * the schematic), pcbx's engineering checks E1-E21 - passed, failed or not applicable, each failing item in words -
 * and the hard rules. "Start a check" starts one with the page's POST /api/start {command: "check"} and follows it.
 * Data: GET /api/ext/check[?name=] (pcbx/ui/api_check.py). The page's own classes only.
 *
 * ROUND UI-2 (A-825): plain words - ONE verdict line on top (icon AND word), tiles that say what they count, the list
 * behind "differences from the schematic", the checks that do not apply folded into one line with each one's reason;
 * check ids, rule ids and run names only in a tooltip or a closed Details.
 *
 * ROUND UI-3 (A-833): KiCad's Design Rules Checker - one line per finding with its icon (KiCad's errors by type, the
 * connections not made, the differences from the schematic, each of pcbx's checks, the hard rules), the selected line's
 * own items and What to do in the pane under the list, the filters with their counts; the button, the verdict and one
 * row of numbers above it. The panel is as high as its page: the list scrolls inside.
 */
(function () {
  "use strict";

  const ICON_PATHS = {
    stop: '<path d="M5.2 5.2l5.6 5.6M10.8 5.2l-5.6 5.6"/>',
    warn: '<path d="M8 3.9v5.2"/><circle cx="8" cy="12" r=".5"/>',
    info: '<circle cx="8" cy="4.3" r=".5"/><path d="M8 7.2v5"/>',
    ok: '<path d="M4.3 8.4l2.5 2.5 4.9-5.1"/>',
  };
  const STATE_WORDS = {passed: "passed", failed: "failed", not_applicable: "not applicable"};
  const VERDICT_WORDS = {ok: "✓ Clean", warn: "! Check", stop: "✕ Problems"};
  const POLL_MS = 2000;

  const C = {ctx: null, container: null, data: null, error: "", name: "", timer: 0, starting: false, said: "",
             following: "", quiet: 0, parts: null, list: null, listKey: "", fitting: null};
  const PILL = {ok: ["ok", "Clean"], warn: ["warning", "Check"], stop: ["error", "Problems"], info: ["note", "Checked"]};
  const FOLLOW_QUIET = 5;          /* polls after a followed check stopped running before the panel stops asking */

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[character]));
  }

  function icon(level) {
    return `<span class="icon"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.9" `
      + `stroke-linecap="round" stroke-linejoin="round">${ICON_PATHS[level] || ICON_PATHS.info}</svg></span>`;
  }

  function plural(count, one, many) {
    return `${count} ${count === 1 ? one : (many || one + "s")}`;
  }

  function live() {
    return C.container && C.container.isConnected;
  }

  async function ask(path, body) {
    try {
      return (await C.ctx.api(path, body)) || {};
    } catch (error) {
      return {error: String(error && error.message || error)};
    }
  }

  async function load() {
    clearTimeout(C.timer);
    if (!live()) {
      return;
    }
    const answer = await ask("/api/ext/check" + (C.name ? `?name=${encodeURIComponent(C.name)}` : ""));
    if (!live()) {
      return;
    }
    C.error = answer.error || "";
    if (!answer.error) {
      C.data = answer;
    }
    draw();
    if (answer.error) {
      return;
    }
    /* a check just started may not be listed as running at once, and one that failed leaves no check.json: the
       panel follows the started run until it shows, or a few polls after nothing runs any more */
    const shown = answer.run && answer.run.name === C.following;
    C.quiet = answer.running ? 0 : C.quiet + 1;
    if (shown || C.quiet > FOLLOW_QUIET) {
      C.following = "";
    }
    if (answer.running || C.following) {
      C.timer = setTimeout(load, POLL_MS);
    }
  }

  async function start() {
    C.starting = true;
    C.said = "";
    draw();
    const answer = await ask("/api/start", {command: "check"});
    C.starting = false;
    if (answer.error) {
      C.said = answer.error;
      draw();
      return;
    }
    C.name = "";
    C.following = answer.name || "";
    C.quiet = 0;
    load();
  }

  /* ------------------------------------------------------------------------------------------ drawing */
  function tile(label, value, tone, sub) {
    return `<div class="tile ${tone ? `t-${tone}` : ""}"><div class="lab">${esc(label)}</div><div class="num">${esc(value)}</div>`
      + (sub ? `<div class="sub">${esc(sub)}</div>` : "") + "</div>";
  }

  function table(head, rows) {
    return `<div class="table-wrap"><table class="data"><thead><tr>${head.map(cell => `<th>${esc(cell)}</th>`).join("")}`
      + `</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
  }

  function kit() {
    return (window.pcbx && window.pcbx.ui) || {};
  }

  function capital(text) {
    const value = String(text || "");
    return value ? value[0].toUpperCase() + value.slice(1) : "";
  }

  function draw() {
    if (!live()) {
      return;
    }
    if (typeof kit().list === "function" && typeof kit().icon === "function") {
      drawDrc();
      return;
    }
    drawPlain();
  }

  /* the layout of KiCad's DRC dialog: built once, then only its parts change */
  function build() {
    const container = C.container;
    container.classList.add("cx-panel");
    container.innerHTML = '<div class="cx-head"><button type="button" class="k-btn primary" data-act="start"></button>'
      + '<span class="cx-pill" data-role="pill"></span><span class="cx-title" data-role="title"></span><span class="cx-space"></span>'
      + '<span class="cx-when" data-role="when"></span><label class="cx-runs" data-role="runs-box" hidden>Check '
      + '<select data-role="runs" aria-label="Check"></select></label></div>'
      + '<div class="cx-said" data-role="said" hidden></div><div class="cx-sum" data-role="sum"></div>'
      + '<div class="cx-list" data-role="list"></div>';
    C.parts = {};
    for (const node of container.querySelectorAll("[data-role]")) {
      C.parts[node.dataset.role] = node;
    }
    C.parts.start = container.querySelector('[data-act="start"]');
    C.parts.runs.addEventListener("change", event => {
      C.name = event.target.value;
      load();
    });
    C.list = null;
    C.listKey = "";
    installStyle();
    fitHeight();
    if (!C.fitting && typeof ResizeObserver === "function") {
      C.fitting = new ResizeObserver(() => fitHeight());
      C.fitting.observe(document.body);
      const page = container.closest(".setup-page");
      if (page) {
        C.fitting.observe(page);
      }
    }
  }

  /* the panel is exactly as high as the page it sits in: the list scrolls inside, the page itself does not */
  function fitHeight() {
    const container = C.container;
    if (!container || !container.isConnected || !C.parts) {
      return;
    }
    const page = container.closest(".setup-page") || container.parentElement;
    if (!page || !page.clientHeight) {
      return;
    }
    const top = container.getBoundingClientRect().top - page.getBoundingClientRect().top + page.scrollTop;
    const height = Math.max(240, Math.floor(page.clientHeight - top - 1));
    if (container.style.height !== `${height}px`) {
      container.style.height = `${height}px`;
    }
  }

  function lines(texts, more) {
    const box = document.createElement("div");
    box.className = "cx-detail";
    const list = document.createElement("ul");
    list.className = "cx-lines";
    for (const line of texts) {
      const entry = document.createElement("li");
      entry.textContent = line;
      list.appendChild(entry);
    }
    if (more) {
      const entry = document.createElement("li");
      entry.textContent = more;
      list.appendChild(entry);
    }
    box.appendChild(list);
    return box;
  }

  function items(data) {
    const found = [];
    if (!data || !data.run) {
      return found;
    }
    if (data.stale) {
      found.push({level: "warning", text: data.stale, fix: "Start a check again: it reads the board as saved now"});
    }
    const kicad = data.kicad || {};
    for (const entry of kicad.errors_by_type || []) {
      found.push({level: "error", text: `${capital(entry.text || entry.type)} (${entry.count})`,
        detail: "Found by KiCad's design rules check",
        fix: "Open the board in KiCad: Inspect > Design Rules Checker shows where each one is"});
    }
    if (kicad.unconnected) {
      const nets = kicad.unconnected_by_net || [];
      const netCount = nets.length + (kicad.more_nets || 0);
      found.push({level: "warning", text: `${plural(Number(kicad.unconnected), "connection")} not made yet, in ${plural(netCount, "net")}`,
        detail: lines(nets.map(entry => `${entry.net}: ${entry.count}`), kicad.more_nets ? `and ${plural(kicad.more_nets, "net")} more` : ""),
        fix: "Route the board (Route or Place + route), or draw the tracks in KiCad"});
    }
    const parity = data.parity_items || null;
    if (kicad.parity) {
      const said = parity && (parity.items || []).length
        ? lines(parity.items.map(String), parity.more ? `... and ${parity.more} more` : "") : (parity && parity.note) || "";
      found.push({level: "warning", text: `${plural(Number(kicad.parity), "difference")} between the board and the schematic`,
        detail: said, fix: "In the PCB editor: Tools > Update PCB from Schematic (F8), save, then check again"});
    }
    const checks = data.checks || [];
    for (const entry of checks.filter(check => check.state === "failed")) {
      const failing = (entry.failing || []).map(item => item.text).filter(Boolean);
      found.push({level: entry.critical ? "error" : "warning",
        text: `${capital(entry.name)}: ${String(entry.found || "failed").replace(/\.$/, "")}`,
        detail: failing.length ? lines(failing, entry.more ? `... and ${entry.more} more` : "") : (entry.note || ""),
        fix: entry.critical ? "An important check: change the board before you order it" : ""});
    }
    for (const rule of (data.hard_rules || []).filter(entry => entry.status === "fail")) {
      found.push({level: "error", text: `Hard rule broken: ${rule.detail || rule.id}`, detail: "", fix: ""});
    }
    for (const entry of (data.gate && data.gate.breaks) || []) {
      found.push({level: "error", text: `Not accepted: ${entry.detail || entry.rule}${entry.findings ? ` (${entry.findings})` : ""}`});
    }
    for (const entry of checks.filter(check => check.state === "passed")) {
      found.push({level: "ok", text: `${capital(entry.name)}: passed`, detail: entry.found || ""});
    }
    for (const rule of (data.hard_rules || []).filter(entry => entry.status === "pass")) {
      found.push({level: "ok", text: `Hard rule kept: ${rule.detail || rule.id}`});
    }
    for (const entry of checks.filter(check => check.state === "not_applicable")) {
      found.push({level: "note", text: `${capital(entry.name)}: does not apply`,
        detail: String(entry.found || "").replace(/^Does not apply: /, "") || entry.note || ""});
    }
    for (const rule of (data.hard_rules || []).filter(entry => entry.status !== "pass" && entry.status !== "fail")) {
      found.push({level: "note", text: `Hard rule ${String(rule.status || "").replace("_", " ")}: ${rule.detail || rule.id}`});
    }
    return found;
  }

  function summary(data) {
    if (!data || !data.run) {
      return "";
    }
    const kicad = data.kicad || {};
    const checks = data.checks || [];
    const applicable = checks.filter(entry => entry.state !== "not_applicable");
    const failed = checks.filter(entry => entry.state === "failed");
    const broken = (data.hard_rules || []).filter(rule => rule.status === "fail");
    const bits = [`KiCad's errors ${kicad.errors ?? "-"}`, `Not connected ${kicad.unconnected ?? "-"}`,
      `Board vs schematic ${kicad.parity ?? "-"}`,
      `pcbx's checks ${applicable.length - failed.length} of ${applicable.length} passed`];
    if ((data.hard_rules || []).length) {
      bits.push(broken.length ? `Hard rules ${broken.length} broken` : "Hard rules kept");
    }
    return bits.join(" · ");
  }

  function drawDrc() {
    if (!C.parts || !C.container.contains(C.parts.list)) {
      build();
    }
    const parts = C.parts;
    const data = C.data;
    const running = data && data.running;
    const why = running ? "a check of this board runs now - it shows here when it ends" : C.starting ? "the check is being started" : "";
    parts.start.disabled = Boolean(why);
    parts.start.title = why || "KiCad's DRC, the parity with the schematic and pcbx's engineering checks - changes nothing";
    parts.start.textContent = running ? "Checking ..." : C.starting ? "Starting ..." : "Start a Check";
    const verdict = (data && data.run && data.verdict) || null;
    if (verdict && verdict.title) {
      const [level, word] = PILL[verdict.level] || PILL.info;
      parts.pill.innerHTML = `<span class="k-pill k-${level}">${kit().icon(level)}<b>${esc(word)}</b></span>`;
      parts.title.textContent = verdict.title;
      parts.title.title = verdict.title;
    } else {
      parts.pill.innerHTML = "";
      parts.title.textContent = !data ? "Reading the checks ..." : data.run ? ""
        : "No check of this board yet - a check changes nothing and takes seconds to a few minutes";
    }
    parts.when.textContent = data && data.run
      ? `Checked at ${data.run.started_at}${data.seconds ? `, ${Math.round(Number(data.seconds))} s` : ""}` : "";
    parts.when.title = data && data.run ? data.run.name : "";
    const listed = (data && data.runs) || [];
    parts["runs-box"].hidden = listed.length < 2;
    const options = listed.map(entry => `<option value="${esc(entry.name)}"${data.run && entry.name === data.run.name ? " selected" : ""}>`
      + `${esc(entry.started_at)}${entry.state && entry.state !== "done" ? ` (${esc(entry.state)})` : ""}</option>`).join("");
    if (parts.runs.dataset.html !== options) {
      parts.runs.dataset.html = options;
      parts.runs.innerHTML = options;
    }
    const said = C.said || C.error;
    if (said) {
      parts.said.hidden = false;
      parts.said.innerHTML = `${kit().icon("error")}<span>${esc(said)}. What to do: ${C.said
        ? "press Start a Check again; if it stays, Copy Report for AI and send that line with it"
        : "save the board in KiCad and open this page again; if it stays, press Start a Check"}</span>`;
    } else if (running) {
      parts.said.hidden = false;
      parts.said.innerHTML = `<span class="k-spin" aria-hidden="true"></span><span title="${esc(running.name)}">KiCad checks the board `
        + `and pcbx measures it - ${Math.round(Number(running.seconds) || 0)} s</span>`;
    } else {
      parts.said.hidden = true;
      parts.said.innerHTML = "";
    }
    parts.sum.textContent = summary(data);
    const found = items(data);
    const key = JSON.stringify([Boolean(data), data && data.run ? data.run.name : "", data ? data.stale : "",
      found.map(item => [item.level, item.text])]);
    if (key !== C.listKey) {
      C.listKey = key;
      const empty = !data ? "Reading the checks ..." : "No check of this board yet: press Start a Check";
      if (!C.list) {
        parts.list.innerHTML = "";
        C.listOptions = {filters: true, empty};
        C.list = kit().list(parts.list, found, C.listOptions);
      } else {
        C.listOptions.empty = empty;                 // the kit reads its options when it draws the rows
        C.list.set(found);
      }
      const first = found.findIndex(item => item.level === "error" || item.level === "warning");
      if (first >= 0) {
        C.list.select(first);
      }
    }
  }

  function installStyle() {
    if (document.getElementById("cx-panel-style")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "cx-panel-style";
    style.textContent = `
.cx-panel { height: 100%; min-height: 0; display: flex; flex-direction: column; gap: 5px; }
.cx-head { flex: none; display: flex; align-items: center; gap: 8px; min-height: 24px; white-space: nowrap; }
.cx-title { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.cx-space { flex: 1 1 auto; }
.cx-when { color: var(--k-dim, #5A5A5A); }
.cx-runs { display: flex; align-items: center; gap: 5px; }
.cx-runs[hidden], .cx-said[hidden] { display: none; }
.cx-said { flex: none; display: flex; align-items: center; gap: 6px; padding: 3px 6px; border: 1px solid var(--k-border, #D9D9D9);
  border-radius: 2px; }
.cx-sum { flex: none; color: var(--k-dim, #5A5A5A); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cx-sum:empty { display: none; }
.cx-list { flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column; }
.cx-list > * { flex: 1 1 auto; min-height: 0; }
.cx-lines { margin: 0; padding: 2px 0 2px 18px; max-height: 110px; overflow: auto; color: var(--k-dim, #5A5A5A); }
.cx-lines li { line-height: 18px; }
`;
    document.head.appendChild(style);
  }

  /* the page without the shell's kit: the layout of ROUND UI-2 */
  function drawPlain() {
    const data = C.data;
    const running = data && data.running;
    const parts = [`<h3>Checks of the board <span class="hint">KiCad's own check, the parity with the schematic and `
      + `pcbx's engineering checks - a check changes nothing</span></h3>`];
    const why = running ? "a check of this board runs now - it shows here when it ends"
      : C.starting ? "the check is being started" : "";
    parts.push(`<div class="buttons-row"><button class="primary" data-act="start" ${why ? "disabled" : ""} `
      + `title="${why || "KiCad's DRC, the parity with the schematic and pcbx's engineering checks - changes nothing"}">`
      + `${running ? "Checking ..." : C.starting ? "Starting ..." : "Start a check"}</button>`
      + (data && data.run ? `<span class="hint" title="${esc(data.run.name)}">Checked at ${esc(data.run.started_at)}`
        + `${data.seconds ? `, ${esc(Math.round(data.seconds))} s` : ""}</span>` : "") + "</div>");
    if (C.said || C.error) {
      parts.push(`<div class="card t-stop">${icon("stop")}<div><div class="title">${esc(C.said || C.error)}</div>`
        + `<div class="fix">What to do: ${C.said ? "press Start a check again; if it stays, Copy report for AI and send "
          + "that line with it" : "save the board in KiCad and open this tab again; if it stays, press Start a check"}.</div>`
        + "</div></div>");
    }
    if (running) {
      parts.push(`<div class="prog-line"><div class="bar live"><i style="width:${Number(running.percent) || 3}%"></i></div>`
        + `<span class="pct">${Math.round(Number(running.seconds) || 0)} s</span></div>`
        + `<div class="hint" title="${esc(running.name)}">KiCad checks the board and pcbx measures it</div>`);
    }
    if (!data) {
      parts.push('<div class="loading">Reading the checks ...</div>');
    } else if (!data.run) {
      if (!running) {
        parts.push('<div class="empty">No check of this board yet: press Start a check - it changes nothing and takes '
          + "seconds on a small board, a minute or two on a large one.</div>");
      }
    } else {
      parts.push(result(data));
    }
    parts.push(history(data));
    C.container.innerHTML = parts.join("");
  }

  function result(data) {
    const out = [];
    if (data.stale) {
      out.push(`<div class="card t-warn">${icon("warn")}<div><div class="title">${esc(data.stale)}</div></div></div>`);
    }
    const kicad = data.kicad || {};
    const checks = data.checks || [];
    const applicable = checks.filter(entry => entry.state !== "not_applicable");
    const notApplicable = checks.filter(entry => entry.state === "not_applicable");
    const failed = checks.filter(entry => entry.state === "failed");
    const critical = failed.filter(entry => entry.critical);
    const broken = (data.hard_rules || []).filter(rule => rule.status === "fail");
    const verdict = data.verdict || {level: "info", title: ""};
    if (verdict.title) {
      out.push(`<div class="card t-${esc(verdict.level)}">${icon(verdict.level)}<div><div class="title">`
        + `<b>${esc(VERDICT_WORDS[verdict.level] || verdict.word || "")}</b> ${esc(verdict.title)}</div></div></div>`);
    }
    out.push('<div class="tiles">'
      + tile(kicad.errors ? "✕ KiCad's errors" : "✓ KiCad's errors", kicad.errors ?? "-", kicad.errors ? "stop" : "ok",
        kicad.errors ? (kicad.errors_by_type || []).slice(0, 2).map(entry => `${entry.text || entry.type} x${entry.count}`).join(", ")
          : "none")
      + tile(kicad.unconnected ? "! Not connected yet" : "✓ Connections", kicad.unconnected ?? "-", kicad.unconnected ? "warn" : "ok",
        kicad.unconnected ? `in ${plural((kicad.unconnected_by_net || []).length + (kicad.more_nets || 0), "net")}` : "every connection is made")
      + tile(kicad.parity ? "! Board vs schematic" : "✓ Board vs schematic", kicad.parity ?? "-", kicad.parity ? "warn" : "ok",
        kicad.parity ? (kicad.parity === 1 ? "difference - listed below" : "differences - listed below") : "they agree")
      + tile(critical.length ? "✕ pcbx's checks" : failed.length ? "! pcbx's checks" : "✓ pcbx's checks",
        `${applicable.length - failed.length} of ${applicable.length}`,
        critical.length ? "stop" : failed.length ? "warn" : "ok",
        failed.length ? `${plural(failed.length, "check")} failed${critical.length ? `, ${critical.length} critical` : ""}`
          : `passed - ${notApplicable.length} do not apply here`)
      + (data.hard_rules && data.hard_rules.length
        ? tile(broken.length ? "✕ Hard rules" : "✓ Hard rules", broken.length ? `${broken.length} broken` : "kept",
          broken.length ? "stop" : "ok", "") : "")
      + "</div>");
    if ((kicad.errors_by_type || []).length) {
      out.push("<h3>KiCad's errors</h3>" + table(["What", "Count"], kicad.errors_by_type.map(entry =>
        `<tr><td title="${esc(entry.type)}">${esc(entry.text || entry.type)}</td><td class="n">${esc(entry.count)}</td></tr>`))
        + '<div class="hint">Open the result in KiCad: Inspect > Design Rules Checker shows where each one is.</div>');
    }
    const parity = data.parity_items || null;
    if (kicad.parity && parity && (parity.items || []).length) {
      out.push(`<details><summary>Show the ${esc(parity.count)} differences between board and schematic</summary>`
        + `<pre class="log">${parity.items.map(line => esc(line)).join("\n")}${parity.more ? `\n... and ${esc(parity.more)} more` : ""}</pre>`
        + (parity.note ? `<div class="hint">${esc(parity.note)}</div>` : "")
        + '<div class="hint">What to do: in the PCB editor, Tools > Update PCB from Schematic (F8), save, then check again.</div>'
        + "</details>");
    }
    if ((kicad.unconnected_by_net || []).length) {
      out.push(`<details><summary>Not connected yet, by net${kicad.capped ? " (KiCad lists at most 499)" : ""}</summary>`
        + table(["Net", "Items"], kicad.unconnected_by_net.map(entry =>
          `<tr><td>${esc(entry.net)}</td><td class="n">${esc(entry.count)}</td></tr>`))
        + (kicad.more_nets ? `<div class="hint">and ${plural(kicad.more_nets, "net")} more</div>` : "") + "</details>");
    }
    const rows = applicable.map(entry => {
      const badge = `<span class="badge t-${entry.level}">${esc(STATE_WORDS[entry.state] || entry.state)}</span>`;
      const items = entry.failing && entry.failing.length
        ? `<details><summary>the failing items</summary><pre class="log">${entry.failing.map(item => esc(item.text)).join("\n")}`
          + `${entry.more ? `\n... and ${entry.more} more` : ""}</pre></details>` : "";
      return `<tr><td title="${esc(entry.id)}">${esc(entry.name)}${entry.critical ? ' <span class="hint">(important)</span>' : ""}</td>`
        + `<td>${icon(entry.level)}${badge}</td><td class="parts">${esc(entry.found || entry.note || "")}${items}</td></tr>`;
    });
    out.push("<h3>pcbx's engineering checks</h3>" + (rows.length ? table(["Check", "Result", "What it found"], rows)
      : '<div class="empty">None of pcbx\'s checks applies to this board as it is.</div>'));
    if (notApplicable.length) {
      out.push(`<details><summary>${plural(notApplicable.length, "check")} ${notApplicable.length === 1 ? "does" : "do"} not apply `
        + `to this board - show why</summary>` + table(["Check", "Why not"], notApplicable.map(entry =>
          `<tr><td title="${esc(entry.id)}">${esc(entry.name)}</td><td class="parts">${esc(String(entry.found || "").replace(/^Does not apply: /, ""))}</td></tr>`))
        + "</details>");
    }
    if ((data.missing || []).length) {
      out.push(`<details><summary>Details</summary><div class="hint">Checks this checker does not run yet: `
        + `${esc(data.missing.join(", "))}</div></details>`);
    }
    if ((data.hard_rules || []).length) {
      out.push(`<details${broken.length ? " open" : ""}><summary>Hard rules: ${broken.length ? `${broken.length} broken` : "all kept"}</summary>`
        + table(["Result", "What"], data.hard_rules.map(rule => {
          const level = rule.status === "fail" ? "stop" : rule.status === "pass" ? "ok" : "info";
          return `<tr><td>${icon(level)}<span class="badge t-${level}">${esc(rule.status.replace("_", " "))}</span></td>`
            + `<td class="parts" title="${esc(rule.id)}">${esc(rule.detail || rule.id)}</td></tr>`;
        })) + "</details>");
    }
    if (data.gate && (data.gate.breaks || []).length) {
      out.push("<h3>What keeps the result from being accepted</h3>" + table(["What", "Found"], data.gate.breaks.map(entry =>
        `<tr><td class="parts" title="${esc(entry.rule)}">${esc(entry.detail || entry.rule)}</td><td class="n">${esc(entry.findings ?? "")}</td></tr>`)));
    }
    return out.join("");
  }

  function history(data) {
    const listed = (data && data.runs) || [];
    if (listed.length < 2) {
      return "";
    }
    return `<details><summary>${plural(listed.length, "check")} of this board</summary>`
      + table(["Started", "State"], listed.map(entry => `<tr data-act="show" data-name="${esc(entry.name)}" title="${esc(entry.name)}" `
        + `class="${data.run && entry.name === data.run.name ? "sel" : ""}"><td>${esc(entry.started_at)}</td>`
        + `<td>${esc(entry.state)}</td></tr>`)) + "</details>";
  }

  function onClick(event) {
    const target = event.target.closest("[data-act]");
    if (!target || !C.container.contains(target)) {
      return;
    }
    if (target.dataset.act === "start") {
      start();
    } else if (target.dataset.act === "show") {
      C.name = target.dataset.name;
      load();
    }
  }

  const PANEL = {
    id: "check",
    title: "Checks",
    order: 20,
    render(container, ctx) {
      C.ctx = ctx;
      C.container = container;
      container.onclick = onClick;
      draw();
      load();
    },
  };

  if (window.pcbx && typeof window.pcbx.panel === "function") {
    window.pcbx.panel(PANEL);
  } else {
    (window.pcbxPanels = window.pcbxPanels || []).push(PANEL);
  }
})();
