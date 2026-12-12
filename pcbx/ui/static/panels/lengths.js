/*
 * pcbx - the Lengths panel (pcbx/ui/static/panels/lengths.js; BUILDER-B, task B-805 of the owner's order no. 49; B-823 of round UI-2: what a job achieved, not only that it ended;
 * B-832 of round UI-3: a Board Setup page in KiCad's density).
 *
 * Length matching (`pcbx tune`): the high-speed groups with their tolerances by calculation, how
 * the routed nets stand against them, and the jobs that write the rules, tune by meanders, or ask KiCad.
 * Every word and number shown is the engine's own (`pcbx tune ...`), through pcbx/ui/api_lengths.py:
 *   GET  /api/ext/lengths?what=plan | job&name=N | picture[&name=N]
 *   POST /api/ext/lengths {do: <action> | stop | open, ...}
 * A job runs hidden on a COPY (<project>/pcbx_out/tools/tune/...); its result board is drawn with what it added
 * lit. The page fills the Tools tab's page and never makes it scroll: a head line, the numbers in one row, three
 * small tabs - Plan, Jobs (n), Picture - over a pane that scrolls by itself, and the tool's buttons at the bottom as
 * in a KiCad dialog. Colours are the kit's (kit.css); the picture is static/viewer.js (wheel zoom, drag, Zoom to
 * Fit). It registers itself with pcbx.panel(...) (BUILDER-C's hook).
 */
(function () {
  "use strict";

  const CONF = {id: "lengths", title: "Lengths", order: 40, base: "/api/ext/lengths", heading: "Length matching"};
  const POLL_MS = 2000;
  const STATE_WORDS = {starting: "starting", running: "running", done: "done", failed: "failed", stopped: "stopped",
                       lost: "stopped without a word"};
  const OUTCOME_WORDS = {ok: "done", warn: "partly done", stop: "not done"};   // what a finished job achieved
  const KIT_LEVELS = {ok: "ok", info: "note", warn: "warning", stop: "error", run: "running"};
  const SMALL_WORDS = new Set(["a", "an", "the", "and", "or", "nor", "but", "of", "to", "in", "on", "for", "with", "by",
                               "at", "as", "from", "into", "per", "via"]);
  const ICON_PATHS = {
    stop: '<path d="M5.2 5.2l5.6 5.6M10.8 5.2l-5.6 5.6"/>',
    warn: '<path d="M8 3.9v5.2"/><circle cx="8" cy="12" r=".5"/>',
    info: '<circle cx="8" cy="4.3" r=".5"/><path d="M8 7.2v5"/>',
    ok: '<path d="M4.3 8.4l2.5 2.5 4.9-5.1"/>',
  };
  const STYLE = `
.bp{display:flex;flex-direction:column;gap:5px;min-height:0;min-width:0;max-width:100%;font-size:12px;line-height:16px}
.bp *{box-sizing:border-box}
.bp button,.bp input,.bp select{font:inherit;font-size:12px}
.bp-head{flex:none;display:flex;align-items:center;gap:8px;min-height:23px}
.bp-head b{font-weight:600;white-space:nowrap}
.bp-intro{flex:1;min-width:0;color:var(--k-dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bp-sum{flex:none;display:flex;flex-wrap:wrap;align-items:center;row-gap:2px;padding:3px 6px;
  border:1px solid var(--k-border);background:var(--k-pane)}
.bp-sum>span{white-space:nowrap;display:inline-flex;align-items:center;gap:4px}
.bp-sum>span+span::before{content:"\\00b7";padding:0 7px 0 3px;color:var(--k-dim)}
.bp-sum b{font-weight:600}
.bp-sum .bp-sub{color:var(--k-dim)}
.bp-tabs{flex:none;display:flex;align-items:flex-end;padding-left:2px;border-bottom:1px solid var(--k-outer);margin-bottom:-5px}
.bp-tab{height:22px;margin:0 -1px -1px 0;padding:0 10px;border:1px solid var(--k-outer);border-radius:0;
  background:var(--k-dialog);color:var(--k-text);outline:none;position:relative}
.bp-tab[aria-selected="true"]{height:24px;background:var(--k-pane);border-bottom-color:var(--k-pane);z-index:1}
.bp-tab:focus-visible{outline:1px dotted var(--k-text);outline-offset:-4px}
.bp-pane{flex:1;min-height:0;overflow:auto;padding:5px 6px;border:1px solid var(--k-outer);border-top:0;
  background:var(--k-pane)}
.bp-picture{flex:1;min-height:0;display:flex;flex-direction:column;gap:4px;padding:5px;border:1px solid var(--k-outer);
  border-top:0;background:var(--k-pane)}
.bp-pane[hidden],.bp-picture[hidden]{display:none}
.bp-cap{flex:none;display:flex;align-items:center;gap:8px;min-height:23px}
.bp-cap .bp-dim{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bp-view{flex:1;min-height:0;position:relative;border:1px solid var(--k-border)}
.bp-dim{color:var(--k-dim)}
.bp-msgs{list-style:none;margin:0 0 6px;padding:0}
.bp-msgs li{display:flex;align-items:flex-start;gap:6px;padding:2px 0}
.bp-msgs li>svg,.bp-msgs li>.icon,.bp-msgs li>.k-spin{flex:none;margin-top:0}
.bp-ico{width:16px;height:16px;flex:none}
.bp-title{font-weight:600;margin:8px 0 3px}
.bp-title:first-child{margin-top:0}
.bp-title .bp-dim{font-weight:400;margin-left:4px}
.bp-grid-wrap{overflow-x:auto;border:1px solid var(--k-border)}
table.bp-grid{border-collapse:collapse;width:100%}
table.bp-grid th,table.bp-grid td{height:22px;padding:0 6px;text-align:left;white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis;max-width:280px;border-right:1px solid var(--k-border);border-bottom:1px solid var(--k-border)}
table.bp-grid th:last-child,table.bp-grid td:last-child{border-right:0}
table.bp-grid tr:last-child td{border-bottom:0}
table.bp-grid th{position:sticky;top:0;z-index:1;font-weight:400;background:var(--k-dialog)}
table.bp-grid .n{text-align:right}
table.bp-grid tr[data-act]{cursor:default}
table.bp-grid tbody tr:hover{background:var(--k-hover)}
table.bp-grid tr[aria-selected="true"]{background:var(--k-sel)}
.bp-note{color:var(--k-dim);margin:3px 0 0}
.bp-state{display:inline-flex;align-items:center;gap:4px}
.bp-verdict{display:flex;align-items:flex-start;gap:6px;padding:4px 6px;margin-bottom:6px;border:1px solid var(--k-border);
  background:var(--k-dialog)}
.bp-verdict b{font-weight:600}
.bp-bar{height:4px;margin:0 0 6px;background:var(--k-border);overflow:hidden}
.bp-bar i{display:block;height:100%;width:30%;background:var(--k-primary);animation:bp-slide 1.4s linear infinite}
@keyframes bp-slide{from{transform:translateX(-100%)}to{transform:translateX(340%)}}
.bp-buttons{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 0}
.bp-actions{flex:none;display:flex;flex-direction:column;gap:4px}
.bp-act{display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px;min-width:0}
.bp-act .bp-hint{flex:1 1 160px;min-width:0;color:var(--k-dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bp-field{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}
.bp-field input[type="text"]{width:150px}
.bp-seg{display:inline-flex;border:1px solid var(--k-outer);border-radius:2px;overflow:hidden}
.bp-seg button{height:21px;border:0;border-right:1px solid var(--k-outer);border-radius:0;outline:none;padding:0 8px}
.bp-seg button:last-child{border-right:0}
.bp-seg button[aria-pressed="true"]{background:var(--k-sel);box-shadow:inset 0 0 0 1px var(--k-sel-border)}
.bp pre.log{max-height:220px;overflow:auto;margin:6px 0 0}
.bp details{margin-top:6px}
.bp details ul{margin:4px 0 0;padding-left:18px;color:var(--k-dim)}`;

  const S = {ctx: null, box: null, root: null, plan: null, jobs: [], jobName: "", job: null, svg: "", svgFor: null,
             values: {}, timer: 0, busy: "", said: "", saidLevel: "info", page: "plan", view: null, keys: {},
             allLayers: false, svgLayers: [], canAll: false, svgDone: false};

  /* ------------------------------------------------------------------------------------------ small helpers */
  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
                                                          "'": "&#39;"}[c]));
  }

  function installStyle() {
    if (document.getElementById("pcbx-tool-pages-css")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "pcbx-tool-pages-css";
    style.textContent = STYLE;
    document.head.appendChild(style);
  }

  /* the kit's severity icon (error / warning / note / ok), else a plain one in the text's colour */
  function icon(level) {
    const ui = (window.pcbx && window.pcbx.ui) || {};
    if (typeof ui.icon === "function") {
      return ui.icon(KIT_LEVELS[level] || "note");
    }
    return `<svg class="bp-ico" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.9" `
      + `stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON_PATHS[level] || ICON_PATHS.info}</svg>`;
  }

  /* KiCad's header capitalization for buttons: "Build the regions" -> "Build the Regions" */
  function titleCase(words) {
    return String(words || "").split(" ").map((word, index) => {
      if (!word || /[A-Z]/.test(word.slice(1)) || (index > 0 && SMALL_WORDS.has(word.toLowerCase()))) {
        return word;
      }
      return word[0].toUpperCase() + word.slice(1);
    }).join(" ");
  }

  function capital(words) {
    const text = String(words || "");
    if (!text || /^(pcbx|kicad-cli)\b/.test(text)) {
      return text;                                  // a name keeps its own case
    }
    return text[0].toUpperCase() + text.slice(1);
  }

  function seconds(value) {
    const total = Math.round(Number(value) || 0);
    return total < 90 ? `${total} s` : `${Math.floor(total / 60)} min ${total % 60} s`;
  }

  function when(stamp) {
    if (!stamp) {
      return "";
    }
    const date = new Date(Number(stamp) * 1000);
    return date.toLocaleString([], {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"});
  }

  function levelOf(state) {
    return {done: "ok", running: "run", starting: "run", failed: "stop", lost: "stop", stopped: "info"}[state]
      || "info";
  }

  function busyJob(job) {
    return Boolean(job) && ["starting", "running"].includes(job.state);
  }

  async function ask(path, body) {
    try {
      return (await S.ctx.api(path, body)) || {};
    } catch (error) {
      return {error: String(error && error.message || error)};
    }
  }

  function schedule() {
    clearTimeout(S.timer);
    S.timer = setTimeout(tick, POLL_MS);
  }

  /* ------------------------------------------------------------------------------------------ loading */
  async function loadPlan(fresh) {
    const answer = await ask(`${CONF.base}?what=plan${fresh ? "&fresh=1" : ""}`);
    S.plan = answer;
    if (answer.jobs) {
      S.jobs = answer.jobs;
    }
    draw();
  }

  function pictureWanted() {
    return S.jobName && S.job && S.job.result_board ? S.jobName : "";
  }

  async function loadPicture(name) {
    S.svgFor = name;
    S.svg = "";
    S.svgError = "";
    if (S.view) {
      S.view.show("");
    }
    drawPicture();
    const answer = await ask(`${CONF.base}?what=picture${name ? "&name=" + encodeURIComponent(name) : ""}`
      + `${S.allLayers ? "&layers=all" : ""}`);
    if (S.svgFor === name) {
      S.svg = answer.svg || "";
      S.svgError = answer.svg ? "" : (answer.error || "the server sent no picture");
      S.svgLayers = answer.layers || [];
      S.canAll = Boolean(answer.can_show_all);
      drawPicture();
    }
  }

  async function loadJobs() {
    const answer = await ask(`${CONF.base}?what=jobs`);
    if (answer.jobs) {
      S.jobs = answer.jobs;
    }
  }

  async function loadJob() {
    if (!S.jobName) {
      return;
    }
    const answer = await ask(`${CONF.base}?what=job&name=${encodeURIComponent(S.jobName)}`);
    if (answer.error && !answer.name) {
      S.said = answer.error;
      S.saidLevel = "stop";
      S.job = null;
    } else {
      S.job = answer;
      const finished = !busyJob(answer);
      if (answer.result_board && S.page === "picture" && (S.svgFor !== S.jobName || (finished && !S.svgDone))) {
        S.svgDone = finished;
        loadPicture(S.jobName);
      }
    }
    draw();
  }

  async function tick() {
    if (!S.box || !S.box.isConnected) {
      return;
    }
    if (S.plan && S.plan.state === "working") {
      await loadPlan(false);
    }
    if (S.jobName) {
      await loadJob();
      await loadJobs();                     // the Jobs table follows the job too (it said "starting" all along)
      draw();
    } else {
      await loadJobs();
      draw();
    }
    const busy = (S.plan && S.plan.state === "working") || busyJob(S.job) || S.jobs.some(busyJob);
    if (busy) {
      schedule();
    }
  }

  /* ------------------------------------------------------------------------------------------ drawing */
  function summaryHtml(tiles) {
    return (tiles || []).map(t => {
      const level = ["ok", "warn", "stop"].includes(t.tone) && t.tone !== "ok" ? t.tone : "";
      return `<span${t.sub ? ` title="${esc(t.sub)}"` : ""}>${level ? icon(level) : ""}${esc(capital(t.label))} `
        + `<b>${esc(t.value)}</b>${t.sub ? `<span class="bp-sub">(${esc(t.sub)})</span>` : ""}</span>`;
    }).join("");
  }

  function messagesHtml(lines) {
    const rows = (lines || []).filter(line => line && line.text);
    return rows.length ? `<ul class="bp-msgs">${rows.map(line => `<li>${icon(line.level || "info")}`
      + `<span>${esc(line.text)}</span></li>`).join("")}</ul>` : "";
  }

  function gridHtml(table) {
    const numeric = new Set(table.numeric || []);
    return `<div class="bp-title">${esc(table.title)}<span class="bp-dim">${table.rows.length}</span></div>`
      + `<div class="bp-grid-wrap"><table class="bp-grid"><thead><tr>`
      + table.head.map((h, i) => `<th class="${numeric.has(i) ? "n" : ""}" title="${esc(h)}">${esc(h)}</th>`).join("")
      + `</tr></thead><tbody>`
      + table.rows.map(r => `<tr>${r.map((c, i) => `<td class="${numeric.has(i) ? "n" : ""}" title="${esc(c)}">`
        + `${esc(c)}</td>`).join("")}</tr>`).join("")
      + `</tbody></table></div>${table.note ? `<div class="bp-note">${esc(table.note)}</div>` : ""}`;
  }

  /* a tool's answer: messages, its tables as KiCad grids, its codes folded in Details (round UI-2, rule 2) */
  function viewHtml(view, withSummary) {
    if (!view) {
      return "";
    }
    const out = [];
    if (withSummary && (view.tiles || []).length) {
      out.push(`<div class="bp-sum">${summaryHtml(view.tiles)}</div>`);
    }
    out.push(messagesHtml(view.lines));
    for (const table of view.tables || []) {
      if (table.rows && table.rows.length) {
        out.push(gridHtml(table));
      }
    }
    const details = view.details || [];
    if (details.length) {
      out.push(`<details class="details"><summary>Details</summary><ul>`
        + details.map(d => `<li>${esc(d)}</li>`).join("") + `</ul></details>`);
    }
    return out.join("");
  }

  function outcomeOf(job) {
    const outcome = job && job.state === "done" ? job.outcome : null;
    return outcome ? Object.assign({}, outcome, {level: ["ok", "warn", "stop"].includes(outcome.level) ? outcome.level : "warn"})
      : null;
  }

  function badgeHtml(job) {
    const outcome = outcomeOf(job);
    if (outcome) {
      return `<span class="bp-state" title="${esc(outcome.text)}">${icon(outcome.level)}`
        + `${esc(capital(OUTCOME_WORDS[outcome.level]))}</span>`;
    }
    return `<span class="bp-state">${icon(levelOf(job.state))}${esc(capital(STATE_WORDS[job.state] || job.state))}</span>`;
  }

  function fieldHtml(action, field) {
    const key = `${action.do}.${field.name}`;
    const value = key in S.values ? S.values[key] : field.value;
    if (field.kind === "tick") {
      return `<label class="bp-field"><input type="checkbox" data-act="field" data-key="${esc(key)}" ${value ? "checked" : ""}>`
        + `${esc(capital(field.label))}</label>`;
    }
    if (field.kind === "choice") {
      return `<span class="bp-field">${esc(capital(field.label))}<span class="bp-seg" role="group" aria-label="${esc(field.label)}">`
        + (field.choices || []).map(([v, words]) => `<button type="button" data-act="choice" data-key="${esc(key)}" `
          + `data-value="${esc(v)}" aria-pressed="${String(v) === String(value ?? "")}">${esc(capital(words))}</button>`).join("")
        + `</span></span>`;
    }
    return `<label class="bp-field">${esc(capital(field.label))}<input type="text" data-act="field" data-key="${esc(key)}" `
      + `value="${esc(value ?? "")}" placeholder="${esc(field.placeholder || "")}"></label>`;
  }

  function hintOf(action, running) {
    const words = action.disabled && action.why_not ? action.why_not
      : (running ? "a job of this tool is running: wait for it or stop it (Jobs)" : action.hint);
    return words ? capital(words) : "";
  }

  function actionsHtml(actions) {
    const running = S.jobs.some(busyJob);
    return (actions || []).map(action => {
      const hint = hintOf(action, running);
      return `<div class="bp-act">${(action.fields || []).map(field => fieldHtml(action, field)).join("")}`
        + `<button type="button" class="${action.primary ? "primary" : ""}" data-act="do" data-do="${esc(action.do)}" `
        + `title="${esc(hint)}" ${action.disabled || running || S.busy ? "disabled" : ""}>${esc(titleCase(action.label))}</button>`
        + `<span class="bp-hint" title="${esc(hint)}">${esc(hint)}</span></div>`;
    }).join("");
  }

  function jobsHtml() {
    if (!S.jobs.length) {
      return `<div class="bp-dim">No job yet: the buttons below start one on a copy of your board; your board `
        + `stays as it is.</div>`;
    }
    return `<div class="bp-grid-wrap"><table class="bp-grid">`
      + `<thead><tr><th>When</th><th>What</th><th>State</th><th class="n">Time</th></tr></thead><tbody>`
      + S.jobs.map(j => `<tr data-act="job" data-name="${esc(j.name)}" `
        + `${j.name === S.jobName ? 'aria-selected="true"' : ""}><td>${esc(when(j.started))}</td>`
        + `<td title="${esc(j.label || j.command)}">${esc(capital(j.label || j.command))}</td>`
        + `<td>${badgeHtml(j)}</td>`
        + `<td class="n">${esc(seconds(j.seconds))}</td></tr>`).join("")
      + `</tbody></table></div>`;
  }

  function jobHtml() {
    const job = S.job;
    if (!job) {
      return S.jobName ? '<div class="bp-dim">Reading the job ...</div>' : "";
    }
    const running = busyJob(job);
    const outcome = outcomeOf(job);
    const level = outcome ? outcome.level : levelOf(job.state);
    const name = capital(job.label || job.command);
    const words = running ? `${name}: ${STATE_WORDS[job.state]} for ${seconds(job.seconds)}`
      : outcome ? `${capital(OUTCOME_WORDS[outcome.level])}: ${outcome.text}`
        : `${name}: ${STATE_WORDS[job.state] || job.state} after ${seconds(job.seconds)}`;
    const said = outcome ? `${name}, ${seconds(job.seconds)}` : job.verdict;
    const out = [`<div class="bp-title">${esc(name)} <span class="bp-dim">${esc(when(job.started))}</span></div>`,
      `<div class="bp-verdict">${icon(level)}<div><b>${esc(words)}</b>${said ? `<div class="bp-dim">${esc(said)}</div>` : ""}`
      + `</div></div>`];
    if (running) {
      out.push('<div class="bp-bar"><i></i></div>');
    }
    out.push(viewHtml(job.view, true));
    out.push(`<div class="bp-buttons">`
      + (running ? `<button type="button" data-act="stop" data-name="${esc(job.name)}">Stop</button>` : "")
      + (job.result_board ? `<button type="button" class="primary" data-act="open" data-what="board" data-name="${esc(job.name)}">`
        + "Open in KiCad</button>" : "")
      + (job.result_board ? '<button type="button" data-act="page" data-page="picture">Show Picture</button>' : "")
      + `<button type="button" data-act="open" data-what="folder" data-name="${esc(job.name)}">Open Folder</button>`
      + `<button type="button" data-act="close-job">Close</button></div>`);
    if ((job.state === "failed" || job.state === "lost") && job.log && job.log.length) {
      out.push(`<pre class="log">${esc(job.log.slice(-25).join("\n"))}</pre>`);
    }
    return out.join("");
  }

  function planHtml() {
    const plan = S.plan;
    const out = [];
    if (S.said) {
      out.push(messagesHtml([{level: S.saidLevel, text: S.said}]));
    }
    if (!plan) {
      out.push('<div class="bp-dim loading">Asking pcbx ...</div>');
    } else if (plan.error && plan.state !== "working") {
      out.push(messagesHtml([{level: "stop", text: `pcbx could not answer: ${plan.error}. Save the board in KiCad and `
        + "press Refresh; if it stays, Copy Report for AI on the Result tab and send it"}]));
    } else if (plan.state === "working") {
      out.push('<div class="bp-dim loading">pcbx reads the board (a big board takes up to half a minute) ...</div>');
    } else if (plan.state === "done") {
      out.push(viewHtml(plan, false));
    }
    return out.join("");
  }

  function jobsPageHtml() {
    const out = [];
    if (S.said) {
      out.push(messagesHtml([{level: S.saidLevel, text: S.said}]));
    }
    out.push(jobsHtml());
    if (S.jobName) {
      out.push(`<div style="height:8px"></div>${jobHtml()}`);
    }
    return out.join("");
  }

  /* the page's skeleton, made once: the picture keeps its zoom while the rest is drawn again */
  function skeleton() {
    if (S.root && S.box.contains(S.root)) {
      return;
    }
    installStyle();
    S.box.innerHTML = `<div class="bp" data-tool="${esc(CONF.id)}">
        <div class="bp-head"></div>
        <div class="bp-sum" hidden></div>
        <div class="bp-tabs" role="tablist" aria-label="${esc(CONF.title)}"></div>
        <div class="bp-pane" role="tabpanel"></div>
        <div class="bp-picture" role="tabpanel" hidden><div class="bp-cap"></div><div class="bp-view"></div></div>
        <div class="bp-actions"></div>
      </div>`;
    S.root = S.box.querySelector(".bp");
    S.keys = {};
    S.view = null;
    fitSoon();
  }

  function put(selector, html) {
    const node = S.root.querySelector(selector);
    if (node && S.keys[selector] !== html) {
      S.keys[selector] = html;
      node.innerHTML = html;
    }
    return node;
  }

  function draw() {
    if (!S.box) {
      return;
    }
    skeleton();
    const plan = S.plan;
    const intro = plan && plan.intro ? plan.intro : "";
    put(".bp-head", `<b>${esc(CONF.heading)}</b><span class="bp-intro" title="${esc(intro)}">${esc(intro)}</span>`
      + '<button type="button" data-act="fresh" title="Read the saved board again">Refresh</button>');
    const tiles = plan && plan.state === "done" ? plan.tiles || [] : [];
    const sum = put(".bp-sum", summaryHtml(tiles));
    sum.hidden = !tiles.length;
    const pages = [["plan", "Plan"], ["jobs", S.jobs.length ? `Jobs (${S.jobs.length})` : "Jobs"], ["picture", "Picture"]];
    put(".bp-tabs", pages.map(([id, words]) => `<button type="button" class="bp-tab" role="tab" data-act="page" `
      + `data-page="${id}" aria-selected="${S.page === id}" tabindex="${S.page === id ? 0 : -1}">${esc(words)}</button>`).join(""));
    const pane = S.root.querySelector(".bp-pane");
    const picture = S.root.querySelector(".bp-picture");
    pane.hidden = S.page === "picture";
    picture.hidden = S.page !== "picture";
    if (S.page === "plan") {
      put(".bp-pane", planHtml());
    } else if (S.page === "jobs") {
      put(".bp-pane", jobsPageHtml());
    } else {
      drawPicture();
    }
    const running = S.jobs.some(busyJob);
    const actions = plan && plan.state === "done" ? plan.actions || [] : [];
    const actionsKey = JSON.stringify([actions, running, S.busy]);
    if (S.keys.actions !== actionsKey) {               // drawn again only when they change: typing is not lost
      S.keys.actions = actionsKey;
      S.root.querySelector(".bp-actions").innerHTML = actionsHtml(actions);
    }
    fitSoon();
  }

  function drawPicture() {
    if (!S.root || S.page !== "picture") {
      return;
    }
    const wanted = pictureWanted();
    if (S.svgFor !== wanted) {
      loadPicture(wanted);
      return;
    }
    const words = S.svgFor ? "The result" : "The board as saved";
    const detail = [S.svgFor ? "what the job added is lit" : "",
                    (S.svgLayers || []).length ? `${S.svgLayers.join(", ")} only` : ""].filter(Boolean).join(" · ");
    const toggle = S.canAll && ((S.svgLayers || []).length || S.allLayers)
      ? `<button type="button" data-act="layers">${S.allLayers ? "Region Layer Only" : "Every Layer"}</button>` : "";
    put(".bp-cap", `<b>${esc(words)}</b><span class="bp-dim" title="${esc(detail)}">${esc(detail)}</span>${toggle}`);
    const holder = S.root.querySelector(".bp-view");
    const ui = (window.pcbx && window.pcbx.ui) || {};
    if (typeof ui.picture !== "function") {
      holder.textContent = "The picture viewer did not load. Press F5 to load the page again.";
      return;
    }
    if (!S.view || !holder.contains(S.view.element)) {
      S.view = ui.picture(holder, "", {wait: "Drawing the board ...", legend: false,
        missing: problem => `The board could not be drawn: ${problem}. Save the board in KiCad and press Refresh.`});
    }
    if (S.svg) {
      S.view.show(S.svg);
    } else if (S.svgError) {
      S.view.show("");
      S.view.say(`The board could not be drawn: ${S.svgError}. Save the board in KiCad and press Refresh.`);
    }
  }

  /* the page fills what the Tools tab's page shows of it, so that page never scrolls */
  function fit() {
    if (!S.root || !S.root.isConnected || !S.box.offsetParent) {
      return;
    }
    const page = S.root.closest(".setup-page") || S.box.parentElement;
    if (!page || !page.clientHeight) {
      setTimeout(fit, 200);                         // not laid out yet: once more in a moment
      return;
    }
    const style = getComputedStyle(page);
    const top = S.root.getBoundingClientRect().top - page.getBoundingClientRect().top + page.scrollTop;
    const room = page.clientHeight - top - (parseFloat(style.paddingBottom) || 0) - 1;
    const height = `${Math.max(300, Math.floor(room))}px`;
    if (S.root.style.height !== height) {
      S.root.style.height = height;
    }
  }

  function fitSoon() {
    fit();
    requestAnimationFrame(fit);
    if (!S.watcher && typeof ResizeObserver === "function" && S.box) {
      const page = S.box.closest(".setup-page") || S.box.parentElement;
      if (page) {
        S.watcher = new ResizeObserver(() => fit());
        S.watcher.observe(page);
        S.watcher.observe(S.box);
      }
    }
  }

  /* ------------------------------------------------------------------------------------------ actions */
  async function start(doWhat) {
    const action = ((S.plan && S.plan.actions) || []).find(a => a.do === doWhat) || {};
    const body = {do: doWhat};
    for (const field of action.fields || []) {
      const key = `${doWhat}.${field.name}`;
      body[field.name] = key in S.values ? S.values[key] : field.value;
    }
    S.busy = doWhat;
    draw();
    const answer = await ask(CONF.base, body);
    S.busy = "";
    if (answer.error || !answer.name) {
      S.said = answer.error ? `The job did not start: ${answer.error}`
        : "The job did not start: the server gave it no name - press the button again; if it stays, close the pcbx "
          + "window and open it again from KiCad";
      S.saidLevel = "stop";
      draw();
      return;
    }
    S.said = "";
    S.jobName = answer.name;
    S.job = null;
    S.svg = "";
    S.svgFor = null;
    S.svgDone = false;
    S.page = "jobs";
    await loadJobs();
    await loadJob();
    schedule();
  }

  async function onClick(event) {
    const target = event.target.closest("[data-act]");
    if (!target) {
      return;
    }
    const act = target.dataset.act;
    if (act === "do") {
      start(target.dataset.do);
    } else if (act === "page") {
      S.page = target.dataset.page;
      draw();
    } else if (act === "choice") {
      S.values[target.dataset.key] = target.dataset.value;
      for (const button of target.parentElement.querySelectorAll("button")) {
        button.setAttribute("aria-pressed", String(button === target));
      }
    } else if (act === "job") {
      S.jobName = target.dataset.name;
      S.job = null;
      S.svgDone = false;
      draw();
      await loadJob();
      if (busyJob(S.job)) {
        schedule();
      }
    } else if (act === "close-job") {
      S.jobName = "";
      S.job = null;
      draw();
    } else if (act === "stop") {
      const answer = await ask(CONF.base, {do: "stop", name: target.dataset.name});
      if (answer.error) {
        S.said = answer.error;
        S.saidLevel = "stop";
      }
      await loadJobs();
      await loadJob();
    } else if (act === "open") {
      const answer = await ask(CONF.base, {do: "open", name: target.dataset.name, what: target.dataset.what});
      if (answer.error) {
        S.said = answer.error;
        S.saidLevel = "stop";
        draw();
      } else if (S.ctx.toast) {
        S.ctx.toast(target.dataset.what === "folder" ? "The folder is open" : "The result opens in KiCad");
      }
    } else if (act === "layers") {
      S.allLayers = !S.allLayers;
      loadPicture(pictureWanted());
    } else if (act === "fresh") {
      S.plan = null;
      S.svgFor = null;
      draw();
      await loadPlan(true);
      schedule();
    }
  }

  function onInput(event) {
    const target = event.target;
    if (!target.dataset || target.dataset.act !== "field") {
      return;
    }
    S.values[target.dataset.key] = target.type === "checkbox" ? target.checked : target.value;
  }

  /* the small tabs: arrows move between them, as in a wx notebook */
  function onKey(event) {
    const tab = event.target.closest ? event.target.closest(".bp-tab") : null;
    if (!tab || !["ArrowLeft", "ArrowRight"].includes(event.key)) {
      return;
    }
    const order = ["plan", "jobs", "picture"];
    const at = order.indexOf(S.page) + (event.key === "ArrowRight" ? 1 : -1);
    S.page = order[(at + order.length) % order.length];
    draw();
    const next = S.root.querySelector(`.bp-tab[data-page="${S.page}"]`);
    if (next) {
      next.focus();
    }
    event.preventDefault();
  }

  const PANEL = {
    id: CONF.id,
    title: CONF.title,
    order: CONF.order,
    render(container, ctx) {
      S.ctx = ctx;
      S.box = container;
      container.onclick = onClick;
      container.oninput = onInput;
      container.onchange = onInput;
      container.onkeydown = onKey;
      draw();
      loadPlan(false).then(schedule);
    },
  };

  if (window.pcbx && typeof window.pcbx.panel === "function") {
    window.pcbx.panel(PANEL);
  } else {
    (window.pcbxPanels = window.pcbxPanels || []).push(PANEL);
  }
})();
