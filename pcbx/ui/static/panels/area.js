/*
 * pcbx - the Areas panel (pcbx/ui/static/panels/area.js; BUILDER-A, task A-806 of the owner's order no. 49).
 *
 * The plugin's area dialog (F1) in the page: an AREA is a part of the board with the parts that shall stand in it -
 * a box typed in mm or a rule area named pcbx:<id> drawn in KiCad, its parts the blocks and sheets ticked here (or
 * named by reference). pcbx places exactly these parts inside it and PROVES that they can be routed there: every net
 * of the area laid inside it, every net that leaves it on an exit on its edge. Every word and number shown is the
 * engine's (`pcbx area ...`), through pcbx/ui/api_area.py:
 *   GET  /api/ext/area?what=lists | runs | run&name=N[&report=1]
 *   POST /api/ext/area {do: define | start | again | stop, ...}          POST /api/open {name, what: "board"}
 * The panel uses the page's own classes only; it registers itself with pcbx.panel(...) (BUILDER-C's hook).
 * Round UI-2 (B-825, P18): the box is DRAGGED on the board picture (GET /api/ext/area?what=picture: the board as
 * saved in mm, its areas drawn) - the corners fill in and can still be typed; after Place and prove the run's
 * picture (?what=picture&name=N) shows the area and where its parts went.
 */
(function () {
  "use strict";

  const ICON_PATHS = {
    stop: '<path d="M5.2 5.2l5.6 5.6M10.8 5.2l-5.6 5.6"/>',
    warn: '<path d="M8 3.9v5.2"/><circle cx="8" cy="12" r=".5"/>',
    info: '<circle cx="8" cy="4.3" r=".5"/><path d="M8 7.2v5"/>',
    ok: '<path d="M4.3 8.4l2.5 2.5 4.9-5.1"/>',
  };
  const LIMITS = [[300, "5 minutes"], [1200, "20 minutes"], [3600, "1 hour"], [0, "No limit"]];
  const SMALL_WORDS = new Set(["a", "an", "the", "and", "or", "nor", "but", "to", "of", "in", "on", "at", "by", "for", "with",
    "as", "from", "into", "per", "via", "than"]);
  const RESULT_WORDS = {
    proven: "proven", not_proven: "not proven", waits_for_vias: "waits for vias", not_placed: "not placed",
    stopped: "stopped", lost: "lost", failed: "failed",
  };
  const POLL_MS = 2000;
  /* what the person does after a refusal of each button (the red line itself is pcbx's own sentence) */
  const TO_DO = {
    lists: "What to do: save the board in KiCad and press Refresh - pcbx reads the saved file.",
    define: "What to do: change what the line above names - the box (x1 y1 x2 y2 in mm), the ticks or the id - and "
      + "press Define the area again. A rule area drawn in KiCad counts once the board is saved and Refresh is pressed.",
    start: "What to do: define the area first (its box or rule area and its parts), or wait until its running "
      + "placement ends.",
    again: "What to do: place and prove the area once more - a way on needs the placed board of a finished run.",
    stop: "What to do: press Refresh - a run that has ended needs no stop.",
    open: "What to do: look at the run's log below - a run that placed nothing left no board to open.",
    run: "What to do: press Refresh; if it stays, place and prove the area again.",
  };

  const A = {
    ctx: null,
    container: null,
    lists: null,
    listsError: "",
    loading: false,
    runs: [],
    runName: "",
    run: null,
    report: null,
    timer: 0,
    selection: {refs: [], paths: [], time: null},
    selectionTimer: 0,
    busy: "",
    said: [],
    saidLevel: "info",
    form: {id: "", where: "box", box: ["", "", "", ""], drawnId: "", layers: null, blocks: new Set(),
           sheets: new Set(), refs: "", limit: 1200},
    pic: "",                    // the board as saved with its areas (mm viewBox): the new box is dragged on it
    runPic: {name: "", svg: ""},
    drag: null,                 // {svg, x0, y0, rect} while the box is dragged
    left: null,                 // ROUND UI-3 (A-833): the list and the form on the left, the picture on the right
    right: null,
    view: "pick",               // what the right pane shows: "pick" (the board as saved, a box dragged on it) | "run"
    rightKey: "",
  };

  /* ------------------------------------------------------------------------------------------ small helpers */
  /* KiCad's header capitalization for buttons ("Place and Prove Again"), no trailing period */
  function titleCase(label) {
    const pieces = String(label || "").trim().replace(/[.\s]+$/, "").split(/(\s+)/);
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

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[character]));
  }

  function icon(level) {
    return `<span class="icon"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.9" `
      + `stroke-linecap="round" stroke-linejoin="round">${ICON_PATHS[level] || ICON_PATHS.info}</svg></span>`;
  }

  /* a long list of references, short: "U101, C101, ... and 98 more" (the whole list in the tooltip) */
  function shortList(items, most) {
    const list = (items || []).map(String);
    return list.length > most ? `${list.slice(0, most).join(", ")} and ${list.length - most} more` : list.join(", ");
  }

  function plural(count, one, many) {
    return `${count} ${count === 1 ? one : (many || one + "s")}`;
  }

  function levelOf(result, state) {
    if (state === "running" || state === "starting") {
      return "run";
    }
    return {proven: "ok", waits_for_vias: "warn", not_proven: "warn", stopped: "info"}[result] || "stop";
  }

  function seconds(value) {
    const total = Math.round(Number(value) || 0);
    return total < 90 ? `${total} s` : `${Math.floor(total / 60)} min ${total % 60} s`;
  }

  async function ask(path, body) {
    try {
      const answer = await A.ctx.api(path, body);
      return answer || {};
    } catch (error) {
      return {error: String(error && error.message || error)};
    }
  }

  function live() {
    return A.container && A.container.isConnected;
  }

  /* ------------------------------------------------------------------------------------------ the engine */
  async function loadLists() {
    A.loading = true;
    A.listsError = "";
    draw();
    const [lists, runs] = await Promise.all([ask("/api/ext/area?what=lists"), ask("/api/ext/area?what=runs")]);
    A.loading = false;
    if (lists.error) {
      A.listsError = lists.error;
    } else {
      A.lists = lists;
      if (A.form.layers === null) {
        A.form.layers = new Set(lists.default_layers || ["F.Cu", "B.Cu"]);
      }
      if (!A.form.id) {
        A.form.id = nextId(lists.areas || []);
      }
    }
    A.runs = Array.isArray(runs) ? runs : [];
    if (!A.runName && A.runs.length) {
      A.runName = A.runs[0].name;
    }
    draw();
    loadPicture();
    if (A.runName) {
      loadRun();
    }
  }

  async function loadPicture() {
    const answer = await ask("/api/ext/area?what=picture");
    A.pic = answer.svg || "";
    if (live() && !A.drag) {
      draw();
    }
  }

  async function loadRunPicture(name) {
    A.runPic = {name, svg: ""};
    const answer = await ask(`/api/ext/area?what=picture&name=${encodeURIComponent(name)}`);
    if (A.runPic.name === name) {
      A.runPic = {name, svg: answer.svg || "", parts: answer.parts || []};
      if (live() && !A.drag) {
        draw();
      }
    }
  }

  /* ------------------------------------------------------------------------------------------ the box on the board */
  function boxNumbers() {
    const box = A.form.box.map(Number);
    return A.form.box.some(value => value === "" || !isFinite(Number(value))) ? null : box;
  }

  function pickedSvg() {
    /* the board picture with the box being chosen drawn on it (mm: the picture's own coordinates) */
    const size = A.right ? "width:100%;height:100%" : "width:100%;height:auto";
    const pointer = A.form.where === "box" ? "cursor:crosshair;touch-action:none" : "";
    let svg = A.pic.replace("<svg ", `<svg style="display:block;${size};${pointer}" `);
    const box = boxNumbers();
    if (box) {
      const [x1, y1, x2, y2] = box;
      const rect = `<rect id="pcbx-pick" x="${Math.min(x1, x2)}" y="${Math.min(y1, y2)}" width="${Math.abs(x2 - x1)}" `
        + `height="${Math.abs(y2 - y1)}" fill="#56b4e9" fill-opacity="0.15" stroke="#56b4e9" stroke-width="2" `
        + `vector-effect="non-scaling-stroke"/>`;
      const end = svg.lastIndexOf("</svg>");
      svg = svg.slice(0, end) + rect + svg.slice(end);
    }
    return svg;
  }

  function mmAt(svg, event) {
    const point = svg.createSVGPoint();
    point.x = event.clientX;
    point.y = event.clientY;
    const matrix = svg.getScreenCTM();
    return matrix ? point.matrixTransform(matrix.inverse()) : null;
  }

  function onPointerDown(event) {
    const svg = event.target.closest && event.target.closest(".area-pick svg");
    if (!svg || event.button !== 0) {
      return;
    }
    const at = mmAt(svg, event);
    if (!at) {
      return;
    }
    event.preventDefault();
    let rect = svg.querySelector("#pcbx-pick");
    if (!rect) {
      rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      rect.setAttribute("id", "pcbx-pick");
      rect.setAttribute("fill", "#56b4e9");
      rect.setAttribute("fill-opacity", "0.15");
      rect.setAttribute("stroke", "#56b4e9");
      rect.setAttribute("stroke-width", "2");
      rect.setAttribute("vector-effect", "non-scaling-stroke");
      svg.appendChild(rect);
    }
    A.drag = {svg, x0: at.x, y0: at.y, rect, pointer: event.pointerId};
    try {
      svg.setPointerCapture(event.pointerId);
    } catch (error) {
      /* an old browser: the box still follows while the pointer stays on the picture */
    }
    onPointerMove(event);
  }

  function onPointerMove(event) {
    if (!A.drag) {
      return;
    }
    const at = mmAt(A.drag.svg, event);
    if (!at) {
      return;
    }
    const {x0, y0, rect} = A.drag;
    rect.setAttribute("x", Math.min(x0, at.x));
    rect.setAttribute("y", Math.min(y0, at.y));
    rect.setAttribute("width", Math.abs(at.x - x0));
    rect.setAttribute("height", Math.abs(at.y - y0));
    A.drag.x1 = at.x;
    A.drag.y1 = at.y;
  }

  function onPointerUp() {
    if (!A.drag) {
      return;
    }
    const {x0, y0, x1, y1} = A.drag;
    A.drag = null;
    if (x1 === undefined || Math.abs(x1 - x0) < 0.5 || Math.abs(y1 - y0) < 0.5) {
      draw();                                    /* a click, not a box: nothing changes */
      return;
    }
    const round = value => String(Math.round(value * 10) / 10);
    A.form.box = [round(Math.min(x0, x1)), round(Math.min(y0, y1)), round(Math.max(x0, x1)), round(Math.max(y0, y1))];
    A.view = "pick";
    draw();
  }

  function nextId(areas) {
    const taken = new Set(areas.map(area => area.id));
    let number = 1;
    while (taken.has(`area${number}`)) {
      number += 1;
    }
    return `area${number}`;
  }

  async function loadRun() {
    clearTimeout(A.timer);
    if (!A.runName || !live()) {
      return;
    }
    const run = await ask(`/api/ext/area?what=run&name=${encodeURIComponent(A.runName)}`);
    if (!live()) {
      return;
    }
    A.run = run.error ? {error: run.error, name: A.runName} : run;
    draw();
    if (!run.error && (run.state === "running" || run.state === "starting")) {
      A.timer = setTimeout(loadRun, POLL_MS);
    } else if (!run.error) {
      const runs = await ask("/api/ext/area?what=runs");
      A.runs = Array.isArray(runs) ? runs : A.runs;
      if (live()) {
        draw();
      }
    }
  }

  /* the parts selected in KiCad right now (on the board, or on the schematic by cross-probing): the plugin's window
     sends them to the server every second - GET /api/selection {refs, paths, time} */
  async function pollSelection() {
    clearTimeout(A.selectionTimer);
    if (!live()) {
      return;
    }
    const answer = await ask("/api/selection");
    if (answer.error) {
      return;                                     /* a server without it: the button stays off */
    }
    const before = (A.selection.refs || []).join(",");
    A.selection = {refs: answer.refs || [], paths: answer.paths || [], time: answer.time || null};
    if ((A.selection.refs || []).join(",") !== before && live()) {
      const slot = A.container.querySelector('[data-slot="selection"]');
      const button = A.container.querySelector('[data-act="take"]');
      if (slot) {
        slot.innerHTML = selectionText();
      }
      if (button) {
        button.disabled = !A.selection.refs.length;
      }
    }
    A.selectionTimer = setTimeout(pollSelection, POLL_MS);
  }

  function selectionText() {
    const refs = A.selection.refs || [];
    if (!A.selection.time) {
      return "KiCad sends what is selected while this page is open inside KiCad";
    }
    if (!refs.length) {
      return "nothing is selected in KiCad: select parts on the board - or on the schematic, KiCad selects their footprints";
    }
    return `${plural(refs.length, "part")} selected in KiCad: ${esc(refs.slice(0, 12).join(", "))}${refs.length > 12 ? " ..." : ""}`;
  }

  function take() {
    const refs = new Set(A.form.refs.split(/[\s,;]+/).filter(Boolean));
    (A.selection.refs || []).forEach(ref => refs.add(ref));
    A.form.refs = [...refs].join(", ");
    draw();
  }

  function picked() {
    const lists = A.lists || {};
    const parts = new Set();
    for (const block of lists.blocks || []) {
      if (A.form.blocks.has(block.id)) {
        block.parts.forEach(part => parts.add(part));
      }
    }
    for (const sheet of lists.sheets || []) {
      if (A.form.sheets.has(sheet.name)) {
        sheet.parts.forEach(part => parts.add(part));
      }
    }
    A.form.refs.split(/[\s,;]+/).filter(Boolean).forEach(part => parts.add(part));
    return [...parts];
  }

  async function define() {
    const form = A.form;
    const body = {do: "define", id: form.id.trim(), layers: [...(form.layers || [])], blocks: [...form.blocks],
                  sheets: [...form.sheets], refs: form.refs.split(/[\s,;]+/).filter(Boolean)};
    if (form.where === "drawn") {
      body.drawn = true;
      body.id = form.drawnId || body.id;
    } else {
      body.box = form.box.map(Number);
      if (form.box.some(value => value === "" || !isFinite(Number(value)))) {
        say(["The box is not typed whole.", "What to do: type x1 y1 x2 y2 in mm - two opposite corners, in the board's "
        + "coordinates as KiCad shows them at the bottom of its window."], "stop");
        return;
      }
    }
    A.busy = "define";
    draw();
    const answer = await ask("/api/ext/area", body);
    A.busy = "";
    if (answer.error) {
      say([answer.error, TO_DO.define], "stop");
      return;
    }
    say(answer.lines || [], (answer.guests || []).length ? "warn" : "ok");
    A.form.id = "";
    A.form.blocks = new Set();
    A.form.sheets = new Set();
    A.form.refs = "";
    await loadLists();
  }

  async function start(areaId) {
    A.busy = "start:" + areaId;
    draw();
    const answer = await ask("/api/ext/area", {do: "start", id: areaId, time_limit: A.form.limit || null});
    A.busy = "";
    if (answer.error) {
      say([answer.error, TO_DO.start], "stop");
      return;
    }
    A.said = [];
    A.runName = answer.name;
    A.report = null;
    A.run = null;
    draw();
    loadRun();
  }

  async function again(way) {
    const answer = await ask("/api/ext/area", {do: "again", name: A.runName, way});
    if (answer.error) {
      say([answer.error, TO_DO.again], "stop");
      return;
    }
    A.runName = answer.name;
    A.report = null;
    A.run = null;
    draw();
    loadRun();
  }

  async function stop() {
    const answer = await ask("/api/ext/area", {do: "stop", name: A.runName});
    if (answer.error) {
      say([answer.error, TO_DO.stop], "stop");
    }
    loadRun();
  }

  async function report() {
    const answer = await ask(`/api/ext/area?what=run&name=${encodeURIComponent(A.runName)}&report=1`);
    A.report = answer.error ? [answer.error] : (answer.report || []);
    draw();
  }

  async function openBoard(name) {
    const answer = await ask("/api/open", {name, what: "board"});
    if (answer.error) {
      say([answer.error, TO_DO.open], "stop");
    }
  }

  function say(lines, level) {
    A.said = lines;
    A.saidLevel = level;
    draw();
  }

  /* ------------------------------------------------------------------------------------------ drawing */
  function draw() {
    if (!live() || A.drag) {
      return;                                    /* never while a box is dragged: the pointer would lose it */
    }
    const focus = document.activeElement && A.container.contains(document.activeElement)
      ? document.activeElement.dataset.key : "";
    const scrolled = A.left ? A.left.scrollTop : 0;
    (A.left || A.container).innerHTML = [areasPart(), formPart(), runPart()].join("");
    if (A.left) {
      A.left.scrollTop = scrolled;
      drawRight();
    }
    if (focus) {
      const again = A.container.querySelector(`[data-key="${focus}"]`);
      if (again) {
        again.focus();
        if (again.setSelectionRange && again.type === "text") {
          again.setSelectionRange(again.value.length, again.value.length);
        }
      }
    }
  }

  /* ROUND UI-3 (A-833): the picture fills the right pane - the board as saved (a box is dragged on it) or, after Place
     and prove, where the area's parts went */
  function drawRight() {
    const run = A.run && !A.run.error && A.run.state !== "running" && A.run.state !== "starting" ? A.run : null;
    const runReady = Boolean(run && A.runPic.name === run.name && A.runPic.svg);
    const showRun = A.view === "run" && runReady;
    const picking = !showRun && A.form.where === "box";
    const key = JSON.stringify([showRun, runReady, picking, A.form.box, A.pic.length, A.runPic.name, (A.runPic.svg || "").length]);
    if (key === A.rightKey && A.right.firstChild) {
      return;
    }
    A.rightKey = key;
    const views = runReady ? '<span class="ax-views seg small" role="group">'
      + `<button data-act="view" data-value="pick" aria-pressed="${!showRun}">Board as Saved</button>`
      + `<button data-act="view" data-value="run" aria-pressed="${showRun}">Where Its Parts Went</button></span>` : "";
    let caption = "";
    let picture = '<div class="loading">Drawing the board ...</div>';
    if (showRun) {
      const parts = (A.runPic.parts || []).join(", ");
      caption = `the area dashed, its parts lit${parts ? `: ${parts}` : ""}`;
      picture = `<div class="ax-pic">${A.runPic.svg.replace("<svg ", '<svg style="display:block;width:100%;height:100%" ')}</div>`;
    } else if (A.pic) {
      caption = picking ? "drag a box on the board: the area is where you let go" : "the board as saved with its areas";
      picture = `<div class="ax-pic${picking ? " area-pick" : ""}">${pickedSvg()}</div>`;
    }
    A.right.innerHTML = `<div class="ax-cap"><b>${showRun ? "Where Its Parts Went" : "Board as Saved"}</b>`
      + `<span class="hint" title="${esc(caption)}">${esc(caption)}</span>${views}</div>${picture}`;
  }

  function saidPart() {
    if (!A.said.length) {
      return "";
    }
    const [first, ...rest] = A.said;
    const todo = rest.filter(line => line.startsWith("What to do:"));
    const other = rest.filter(line => !line.startsWith("What to do:"));
    return `<div class="card t-${A.saidLevel}">${icon(A.saidLevel)}<div><div class="title">${esc(first)}</div>`
      + (other.length ? `<div class="text">${other.map(esc).join("<br>")}</div>` : "")
      + (todo.length ? `<div class="fix">${todo.map(esc).join("<br>")}</div>` : "") + "</div></div>";
  }

  function areasPart() {
    const lists = A.lists;
    const head = `<h3>Areas <span class="hint">a part of the board with its own parts: pcbx places them `
      + `inside it and proves they can be routed there</span></h3>`;
    if (A.listsError) {
      return head + `<div class="card t-stop">${icon("stop")}<div><div class="title">pcbx could not read the areas</div>`
        + `<div class="text">${esc(A.listsError)}</div><div class="fix">${esc(TO_DO.lists)}</div></div></div>`
        + `<div class="buttons-row"><button data-act="refresh">Refresh</button></div>`;
    }
    if (!lists) {
      return head + '<div class="loading">Reading the blocks, the sheets and the areas of the board ...</div>';
    }
    const notes = (lists.notes || []).concat(lists.said || []);
    const rows = (lists.areas || []).map(area => {
      const verdict = area.last_verdict;
      const last = area.last_run;
      const level = verdict ? levelOf(verdict.result, verdict.state) : "";
      const badge = verdict ? `<span class="badge t-${level}" title="${esc(verdict.verdict)}">${esc(RESULT_WORDS[verdict.result] || verdict.result)}</span>`
        : '<span class="hint">not placed yet</span>';
      const running = last && (last.state === "running" || last.state === "starting");
      const why = running ? "this area is placed and proven now: its run shows below"
        : A.busy ? "pcbx answers the last button first"
        : !(area.parts || []).length ? "the area has no parts yet: define it again below with its parts" : "";
      const guests = (area.guests || []).length ? `<div class="hint">${plural(area.guests.length, "other part")} on its ground: `
        + `${esc(area.guests.map(guest => guest.ref).join(", "))}</div>` : "";
      return `<tr><td><b>${esc(area.id)}</b>${area.name ? ` <span class="hint">${esc(area.name)}</span>` : ""}</td>`
        + `<td>${esc(area.extent)}<div class="hint">${esc((area.layers || []).join(", "))} - ${area.drawn ? "drawn in KiCad" : "typed box"}</div></td>`
        + `<td class="parts">${(area.parts || []).length ? esc(area.parts.join(", ")) : '<span class="hint">no parts yet</span>'}${guests}</td>`
        + `<td>${badge}</td>`
        + `<td><div class="buttons-row">`
        + `<button class="${verdict ? "" : "primary"}" data-act="start" data-id="${esc(area.id)}" ${why ? "disabled" : ""} `
        + `title="${esc(why || "places its parts inside it, then proves its nets can be routed there")}">`
        + `${running ? "Running ..." : verdict ? "Place and Prove Again" : "Place and Prove"}</button>`
        + (why && !running ? `<span class="hint">${esc(why)}</span>` : "")
        + (verdict ? `<button data-act="show" data-name="${esc(verdict.name)}">Show</button>` : "")
        + `</div></td></tr>`;
    }).join("");
    const table = rows
      ? `<div class="table-wrap"><table class="data"><thead><tr><th>Area</th><th>Where</th><th>Its parts</th>`
        + `<th>Last proof</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
      : '<div class="empty">No area yet: tick its parts below and type its box - or draw a rule area named '
        + '<code>pcbx:&lt;id&gt;</code> in KiCad, save the board and press Refresh.</div>';
    const limit = `<div class="field"><span class="label">Time limit</span><div><select data-act="limit" data-key="limit" `
      + `aria-label="Time limit">${LIMITS.map(([value, word]) => `<option value="${value}"${A.form.limit === value ? " selected" : ""}>`
        + `${esc(word)}</option>`).join("")}</select>`
      + ` <span class="hint">for each of the two steps: placing the area, proving it</span></div></div>`;
    return head + saidPart()
      + (notes.length ? `<div class="hint">${notes.map(esc).join("<br>")}</div>` : "")
      + table + (rows ? limit : "")
      + `<div class="buttons-row"><button data-act="refresh" ${A.loading ? "disabled" : ""}>`
      + `${A.loading ? "Reading ..." : "Refresh"}</button></div>`;
  }

  function formPart() {
    const lists = A.lists;
    if (!lists) {
      return "";
    }
    const form = A.form;
    const drawn = (lists.areas || []).filter(area => area.drawn);
    const blocks = (lists.blocks || []).map(block => `<label class="tick"><input type="checkbox" data-act="block" `
      + `data-id="${esc(block.id)}" ${form.blocks.has(block.id) ? "checked" : ""}><span><b>${esc(block.id)}</b> `
      + `<span class="hint" title="${esc(block.parts.join(", "))}">${esc(shortList(block.parts, 12))}`
      + `${block.fixed.length ? ` - fixed: ${esc(shortList(block.fixed, 6))}` : ""}</span></span></label>`).join("");
    const sheets = (lists.sheets || []).map(sheet => `<label class="tick"><input type="checkbox" data-act="sheet" `
      + `data-id="${esc(sheet.name)}" ${form.sheets.has(sheet.name) ? "checked" : ""}><span><b>${esc(sheet.name)}</b> `
      + `<span class="hint">${plural(sheet.parts.length, "part")}</span></span></label>`).join("");
    const layers = (lists.layers || []).map(layer => `<label class="tick"><input type="checkbox" data-act="layer" `
      + `data-id="${esc(layer)}" ${form.layers && form.layers.has(layer) ? "checked" : ""}><span>${esc(layer)}</span></label>`)
      .join("");
    const where = form.where === "drawn"
      ? (drawn.length
        ? `<div class="seg small" role="group">${drawn.map(area => `<button data-act="drawn" data-id="${esc(area.id)}" `
          + `aria-pressed="${form.drawnId === area.id}">pcbx:${esc(area.id)}</button>`).join("")}</div>`
          + `<div class="hint">the parts you tick below become this rule area's parts.</div>`
        : '<div class="hint">The board has no rule area named <code>pcbx:&lt;id&gt;</code>: draw one in KiCad (Place > Rule '
          + 'Area, name pcbx:&lt;id&gt;), save the board and press Refresh.</div>')
      : (A.right ? '<div class="hint">Drag a box on the board on the right, or type its corners (mm, as KiCad shows them)</div>'
        : A.pic ? `<div class="hint">Drag a box on the board: the area is where you let go. The corners fill in `
          + `below (mm, as KiCad shows them) and can still be typed.</div>`
          + `<div class="area-pick" style="max-width:620px">${pickedSvg()}</div>`
        : '<div class="loading">drawing the board ...</div>')
        + `<div class="dims">${["x1", "y1", "x2", "y2"].map((name, index) => `<input type="number" step="0.1" `
        + `data-act="box" data-index="${index}" data-key="box${index}" placeholder="${name}" value="${esc(form.box[index])}">`).join("")}`
        + `<span class="hint">mm, two opposite corners (left, top, right, bottom)</span></div>`;
    const parts = picked();
    const named = form.where === "drawn" ? form.drawnId : form.id.trim();
    const ready = parts.length && named;
    const waiting = A.busy === "define" ? "pcbx writes the area ..."
      : !parts.length ? "tick blocks or sheets, or name parts"
      : !named ? (form.where === "drawn" ? "choose the rule area drawn in KiCad" : "give the area its id")
      : "";
    return `<h3>New Area <span class="hint">its parts, its place, its layers</span></h3>`
      + (form.where === "box" ? `<div class="field"><span class="label">Its name (id)</span><div>`
        + `<input type="text" data-act="id" data-key="id" value="${esc(form.id)}" placeholder="area1">`
        + `<div class="hint">letters, digits, _ . - (the id of its rule area pcbx:&lt;id&gt; when it is drawn in KiCad)</div></div></div>` : "")
      + `<div class="field"><span class="label">Where</span><div><div class="seg small" role="group">`
      + `<button data-act="where" data-value="box" aria-pressed="${form.where === "box"}">Type a Box</button>`
      + `<button data-act="where" data-value="drawn" aria-pressed="${form.where === "drawn"}">A Rule Area Drawn in KiCad`
      + `${drawn.length ? ` (${drawn.length})` : ""}</button></div>${where}</div></div>`
      + `<div class="field"><span class="label">Layers</span><div class="buttons-row">${layers}</div></div>`
      + `<div class="field"><span class="label">Its parts</span><div>`
      + (blocks ? `<div class="hint">Blocks (pcbx's groups of the schematic)</div>${blocks}` : "")
      + (sheets ? `<div class="hint">Sheets of the schematic</div>${sheets}` : "")
      + `<div class="hint">Parts by reference</div><input type="text" data-act="refs" data-key="refs" value="${esc(form.refs)}" `
      + `placeholder="U3, C12, R7">`
      + `<div class="buttons-row"><button data-act="take" ${(A.selection.refs || []).length ? "" : "disabled"} `
      + `title="the parts selected in KiCad's board or schematic join the parts by reference">`
      + `Take the Parts Selected in KiCad</button><span class="hint" data-slot="selection">${selectionText()}</span></div>`
      + `<details><summary>Pick them on the schematic instead</summary><pre class="log">${esc(lists.picked_how || "")}</pre></details>`
      + `</div></div>`
      + `<div class="start-row"><button class="primary" data-act="define" ${ready && !A.busy ? "" : "disabled"}>`
      + `${A.busy === "define" ? "Defining ..." : "Define the Area"}</button><span class="hint">${parts.length
        ? `${plural(parts.length, "part")}: ${esc(parts.slice(0, 16).join(", "))}${parts.length > 16 ? " ..." : ""}`
        : ""}${waiting && parts.length ? " - " : ""}${esc(waiting)}</span></div>`;
  }

  function runPart() {
    const run = A.run;
    const history = runsTable();
    if (!run) {
      return history ? `<h3>Runs of the areas</h3>${history}` : "";
    }
    if (run.error) {
      return `<h3>Run ${esc(run.name)}</h3><div class="card t-stop">${icon("stop")}<div><div class="title">`
        + `${esc(run.error)}</div><div class="fix">${esc(TO_DO.run)}</div></div></div>${history}`;
    }
    const running = run.state === "running" || run.state === "starting";
    const head = `<h3>Area ${esc(run.area)} <span class="h-meta">${esc(run.name)}</span></h3>`;
    if (running) {
      const step = run.stage === "proving" ? "proving that its nets can be routed inside it" : "placing its parts inside it";
      return head + `<div class="prog-line"><div class="bar live"><i style="width:${Number(run.percent) || 2}%"></i></div>`
        + `<span class="pct">${Math.round(Number(run.percent) || 0)} %</span></div>`
        + `<div class="hint">${esc(step)} - ${seconds(run.seconds)}${run.time_limit ? ` of at most ${seconds(run.time_limit)} a step` : ""}</div>`
        + `<div class="buttons-row"><button class="danger" data-act="stop">Stop</button></div>`
        + logPart(run, true) + history;
    }
    const level = levelOf(run.result, run.state);
    const failing = (run.failing || []).length
      ? `<div class="table-wrap"><table class="data"><thead><tr><th>Net</th><th>Between</th><th>Why it is open</th>`
        + `<th>Where room is missing</th></tr></thead><tbody>${run.failing.map(row => `<tr><td><b>${esc(row.net)}</b></td>`
          + `<td>${esc((row.ends || []).join(" - "))}</td><td>${esc(row.said)}</td><td>${esc(row.where || "")}</td></tr>`).join("")}`
        + `</tbody></table></div>` : "";
    const waits = (run.waits || []).length
      ? `<div class="hint">${run.waits.map(row => esc(row.line)).join("<br>")}</div>` : "";
    const pins = (run.pins || []).length
      ? `<details><summary>${plural(run.pins.length, "pin")} on its edge - the area as a giant IC</summary>`
        + `<pre class="log">${run.pins.map(row => esc(row.line)).join("\n")}</pre></details>` : "";
    const ways = (run.ways || []).filter(way => way.live).map(way => `<button data-act="way" data-way="${esc(way.way)}" `
      + `title="${esc(way.said)}">${esc(titleCase(way.label))}</button>`).join("");
    const open = run.open_name ? `<button data-act="open" data-name="${esc(run.open_name)}">Open the Result Board in KiCad</button>` : "";
    if (A.runPic.name !== run.name) {
      loadRunPicture(run.name);
    }
    const where = A.right ? "" : A.runPic.name === run.name && A.runPic.svg
      ? `<figure class="area-result" style="max-width:620px;margin:8px 0"><figcaption><b>Where its parts went</b> <span class="hint">the area dashed, `
        + `its parts lit${(A.runPic.parts || []).length ? `: ${esc(A.runPic.parts.join(", "))}` : ""}</span></figcaption>`
        + A.runPic.svg.replace("<svg ", '<svg style="display:block;width:100%;height:auto" ') + `</figure>`
      : '<div class="loading">drawing where its parts went ...</div>';
    const lines = (run.lines || []).slice(1);
    return head + `<div class="verdict t-${level}">${icon(level)}<div><div class="big">${esc(run.verdict || run.state)}</div>`
      + `<div class="hint">${esc(RESULT_WORDS[run.result] || run.result)} - ${seconds(run.seconds)}`
      + `${run.from_run ? ` - proven again from ${esc(run.from_run)} (${esc((run.taken || []).join(", "))})` : ""}</div></div></div>`
      + where + failing + waits + pins
      + (lines.length ? `<details><summary>What pcbx said</summary><pre class="log">${lines.map(esc).join("\n")}</pre></details>` : "")
      + (A.report ? `<details open><summary>The whole report</summary><pre class="log">${A.report.map(esc).join("\n")}</pre></details>` : "")
      + `<div class="buttons-row">${ways}${open}</div>`
      + logPart(run, false) + history;
  }

  function logPart(run, open) {
    const lines = run.log || [];
    return lines.length ? `<details ${open ? "open" : ""}><summary>The log</summary><pre class="log">`
      + `${lines.slice(-40).map(esc).join("\n")}</pre></details>` : "";
  }

  function runsTable() {
    if (A.runs.length < 2 && !(A.runs.length === 1 && (!A.run || A.run.name !== A.runs[0].name))) {
      return "";
    }
    return `<details><summary>${plural(A.runs.length, "run")} of the areas</summary><div class="table-wrap">`
      + `<table class="data hist"><thead><tr><th>Started</th><th>Area</th><th>Result</th><th class="n">Time</th></tr></thead><tbody>`
      + A.runs.slice(0, 30).map(run => `<tr data-act="show" data-name="${esc(run.name)}" class="${run.name === A.runName ? "sel" : ""}">`
        + `<td>${esc(run.started_at)}</td><td>${esc(run.area)}</td><td><span class="badge t-${levelOf(run.result, run.state)}">`
        + `${esc(run.state === "running" ? run.stage : (RESULT_WORDS[run.result] || run.result || run.state))}</span></td>`
        + `<td class="n">${seconds(run.seconds)}</td></tr>`).join("")
      + "</tbody></table></div></details>";
  }

  /* ------------------------------------------------------------------------------------------ the person */
  function onClick(event) {
    const target = event.target.closest("[data-act]");
    if (!target || !A.container.contains(target)) {
      return;
    }
    const act = target.dataset.act;
    if (target.tagName === "INPUT" || target.tagName === "SELECT") {
      return;                                     /* ticks, fields and drop-downs answer on change / input */
    }
    if (act === "refresh") {
      loadLists();
    } else if (act === "start") {
      A.view = "run";
      start(target.dataset.id);
    } else if (act === "show") {
      A.runName = target.dataset.name;
      A.report = null;
      A.view = "run";
      loadRun();
    } else if (act === "view") {
      A.view = target.dataset.value === "run" ? "run" : "pick";
      A.rightKey = "";
      draw();
    } else if (act === "where") {
      A.form.where = target.dataset.value;
      A.view = "pick";
      draw();
    } else if (act === "drawn") {
      A.form.drawnId = target.dataset.id;
      draw();
    } else if (act === "define") {
      define();
    } else if (act === "take") {
      take();
    } else if (act === "stop") {
      stop();
    } else if (act === "way") {
      if (target.dataset.way === "report") {
        report();
      } else {
        again(target.dataset.way);
      }
    } else if (act === "open") {
      openBoard(target.dataset.name);
    }
  }

  function onChange(event) {
    const target = event.target;
    const act = target.dataset && target.dataset.act;
    if (act === "limit") {
      A.form.limit = Number(target.value) || 0;
      draw();
      return;
    }
    const sets = {block: A.form.blocks, sheet: A.form.sheets, layer: A.form.layers};
    if (sets[act]) {
      if (target.checked) {
        sets[act].add(target.dataset.id);
      } else {
        sets[act].delete(target.dataset.id);
      }
      draw();
    }
  }

  function onInput(event) {
    const target = event.target;
    const act = target.dataset && target.dataset.act;
    if (act === "id") {
      A.form.id = target.value;
    } else if (act === "refs") {
      A.form.refs = target.value;
    } else if (act === "box") {
      A.form.box[Number(target.dataset.index)] = target.value;
      return;                                     /* no redraw while typing a number */
    } else {
      return;
    }
    draw();
  }

  /* ROUND UI-3 (A-833): the panel fits its pane - the areas, the form and the run on the left (they scroll there), the
     picture on the right filling its height (KiCad's Board Setup page beside the board) */
  function layout(container) {
    const kit = window.pcbx && window.pcbx.ui;
    if (!kit || typeof kit.split !== "function") {
      A.left = null;
      A.right = null;
      return;
    }
    installStyle();
    container.classList.add("ax-panel");
    container.innerHTML = "";
    const panes = kit.split(container, {ratio: 0.52, key: "areas"});
    A.left = panes.left;
    A.right = panes.right;
    A.left.classList.add("ax-left");
    A.right.classList.add("ax-right");
    A.rightKey = "";
    fitHeight();
    if (!A.fitting && typeof ResizeObserver === "function") {
      A.fitting = new ResizeObserver(() => fitHeight());
      A.fitting.observe(document.body);
      const page = container.closest(".setup-page");
      if (page) {
        A.fitting.observe(page);
      }
    }
  }

  /* the panel is exactly as high as the page it sits in: its two panes scroll inside, the page itself does not */
  function fitHeight() {
    const container = A.container;
    if (!container || !container.isConnected || !A.left) {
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

  function installStyle() {
    if (document.getElementById("ax-panel-style")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "ax-panel-style";
    style.textContent = `
.ax-panel { height: 100%; min-height: 0; display: flex; flex-direction: column; }
.ax-panel > .k-split { flex: 1 1 auto; min-height: 0; }
.ax-left { overflow: auto; padding-right: 4px; }
.ax-left h3 { font-size: 12px; font-weight: 600; margin: 10px 0 5px; }
.ax-left h3:first-child { margin-top: 0; }
.ax-left .hint { font-size: 12px; }
.ax-left .field { margin: 4px 0; }
.ax-left .card { margin: 4px 0; }
.ax-left .buttons-row, .ax-left .start-row { margin: 5px 0; }
.ax-left table.data td, .ax-left table.data th { padding: 3px 6px; }
.ax-right { display: flex; flex-direction: column; min-height: 0; overflow: hidden; }
.ax-cap { flex: none; display: flex; align-items: center; gap: 8px; min-height: 24px; padding-bottom: 4px; white-space: nowrap; }
.ax-cap .hint { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.ax-views { margin-left: auto; flex: none; }
.ax-pic { flex: 1 1 auto; min-height: 0; overflow: hidden; border: 1px solid var(--k-border, #D9D9D9); background: var(--canvas, #001023); }
.ax-pic > svg { display: block; width: 100%; height: 100%; }
.ax-right > .loading { padding: 6px 2px; }
`;
    document.head.appendChild(style);
  }

  const PANEL = {
    id: "area",
    title: "Areas",
    order: 10,
    render(container, ctx) {
      A.ctx = ctx;
      A.container = container;
      layout(container);
      container.onclick = onClick;
      container.onpointerdown = onPointerDown;
      container.onpointermove = onPointerMove;
      container.onpointerup = onPointerUp;
      container.onpointercancel = onPointerUp;
      container.onchange = onChange;
      container.oninput = onInput;
      draw();
      pollSelection();
      if (!A.lists && !A.loading) {
        loadLists();
      } else if (A.runName) {
        loadRun();
      }
    },
  };

  if (window.pcbx && typeof window.pcbx.panel === "function") {
    window.pcbx.panel(PANEL);
  } else {
    (window.pcbxPanels = window.pcbxPanels || []).push(PANEL);
  }
})();
