/*
 * pcbx - the shell's kit (pcbx/ui/static/kit.js), ROUND UI-3 (C-931): the notebook of tabs with counts, the status
 * bar's note, and the pieces every tab is built from, in KiCad's own look (kit.css). Loaded before app.js.
 *
 *   pcbx.tab({id, title, order, badge(ctx) -> {count, level} | null, render(container, ctx), shown(container, ctx)})
 *        a tab of the notebook; render runs once, when the tab is first shown; shown every time it is shown.
 *        A tab file with the id of a built-in tab (board, run, result, pictures, fab, tools, values, history, log)
 *        takes that tab over: the built-in content stays in the page, hidden.
 *   pcbx.select(id)     show a tab          pcbx.badges()   draw the counts again (app.js does it after each poll)
 *   pcbx.ui.split(container, {left, right, ratio, key}) -> {left, right}     a split pane, its bar dragged to resize
 *   pcbx.ui.list(container, items, {filters, rowIconsOnly, onSelect, footer, empty}) -> list
 *        item = {level: error|warning|note|ok, text, detail, fix, action: {label, run()} | null, refs: [..]}
 *        list.set(items), list.select(index), list.selected (the item), list.counts(), list.element
 *   pcbx.ui.form(container, rows)     row = {label, control (a node or HTML), hint}
 *   pcbx.ui.pill(level, word, withIcon=true)  pcbx.ui.button(label, onClick, {primary, title, disabled})  pcbx.ui.scroll(container)
 *   pcbx.ui.icon(level) -> SVG text     pcbx.ui.level(word) -> error|warning|note|ok
 *   ctx = {api(path, body), board, theme, run(name), select(tab), status(text), facts, toast(text), copy(text),
 *          esc(text), address(path)}
 */
"use strict";

(function () {
  const pcbx = window.pcbx = window.pcbx || {};
  const TABS = [];
  const STORE = "pcbx.tab";
  let selected = "";
  let started = false;
  let given = {};
  let noteTimer = 0;

  /* ------------------------------------------------------------------------------------------ levels and icons */
  const LEVELS = {error: "error", stop: "error", failed: "error", not_ready: "error", warning: "warning", warn: "warning",
    check: "warning", note: "note", info: "note", ok: "ok", ready: "ok", running: "running"};
  const WORDS = {error: "Error", warning: "Warning", note: "Note", ok: "OK", running: "Running"};
  const PLURALS = {error: "Errors", warning: "Warnings", note: "Notes", ok: "Fine"};
  const ICONS = {
    error: '<circle cx="8" cy="8" r="7" fill="#D13438"/><path d="M5.6 5.6l4.8 4.8M10.4 5.6l-4.8 4.8" stroke="#fff" '
      + 'stroke-width="1.6" stroke-linecap="round"/>',
    warning: '<path d="M8 1.3l7.2 12.9H.8z" fill="#F0A30A" stroke="#F0A30A" stroke-width="1" stroke-linejoin="round"/>'
      + '<path d="M8 5.8v4.1" stroke="#000" stroke-width="1.6" stroke-linecap="round"/><circle cx="8" cy="12.1" r=".95" fill="#000"/>',
    note: '<circle cx="8" cy="8" r="7" fill="#0078D7"/><circle cx="8" cy="4.8" r="1" fill="#fff"/>'
      + '<path d="M8 7.2v4.5" stroke="#fff" stroke-width="1.6" stroke-linecap="round"/>',
    ok: '<circle cx="8" cy="8" r="7" fill="#107C10"/><path d="M4.7 8.2l2.3 2.3 4.3-4.5" stroke="#fff" stroke-width="1.6" '
      + 'fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
  };

  function level(word) {
    return LEVELS[String(word || "").toLowerCase()] || "note";
  }

  function icon(word) {
    const name = level(word);
    if (name === "running") {
      return '<span class="k-spin" aria-hidden="true"></span>';
    }
    return `<svg class="k-icon k-${name}" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">${ICONS[name]}</svg>`;
  }

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[character]));
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined && text !== null) {
      node.textContent = String(text);
    }
    return node;
  }

  /* a node, or HTML text, or nothing - into a box */
  function place(box, content) {
    if (content === undefined || content === null || content === "") {
      return;
    }
    if (content instanceof Node) {
      box.appendChild(content);
    } else {
      box.insertAdjacentHTML("beforeend", String(content));
    }
  }

  /* ------------------------------------------------------------------------------------------ the context */
  const own = {
    select: id => select(id),
    status: text => status(text),
    esc,
  };
  const ctx = new Proxy({}, {
    get(target, name) {
      if (name in own) {
        return own[name];
      }
      if (name === "api" && typeof given.api !== "function") {
        return () => Promise.resolve({error: "the page is not ready yet"});
      }
      return given[name];
    },
    has(target, name) {
      return name in own || name in given;
    },
  });

  function context(value) {
    given = value || {};
    return ctx;
  }

  /* ------------------------------------------------------------------------------------------ the notebook */
  function strip() {
    return document.getElementById("nb-tabs");
  }

  function pages() {
    return document.getElementById("nb-pages");
  }

  function pageOf(id) {
    let page = document.getElementById(`tab-${id}`);
    if (!page && pages()) {
      page = element("section", "nb-page");
      page.id = `tab-${id}`;
      page.dataset.tab = id;
      page.hidden = true;
      pages().appendChild(page);
    }
    if (page) {
      page.setAttribute("role", "tabpanel");
      page.setAttribute("aria-labelledby", `nb-tab-${id}`);
    }
    return page;
  }

  function failed(tab, error) {
    console.error(error);
    const box = tab.container || tab.page;
    if (!box) {
      return;
    }
    const line = element("div", "k-failed");
    line.innerHTML = `${icon("error")}<span>The ${esc(tab.title)} tab failed: ${esc((error && error.message) || error)}. `
      + "Press F5 to load the page again; the other tabs work without it.</span>";
    box.prepend(line);
  }

  function call(tab, name) {
    const hook = tab[name];
    if (typeof hook !== "function") {
      return;
    }
    try {
      const answer = hook(tab.container || tab.page, ctx);
      if (answer && typeof answer.catch === "function") {
        answer.catch(error => failed(tab, error));
      }
    } catch (error) {
      failed(tab, error);
    }
  }

  function tab(spec) {
    if (!spec || !spec.id) {
      console.error("pcbx.tab: a tab needs an id", spec);
      return null;
    }
    const id = String(spec.id).replace(/[^\w-]/g, "");
    const known = TABS.find(entry => entry.id === id);
    const builtin = Boolean(spec.builtin);
    if (known && !builtin && known.builtin && !known.taken) {
      /* a tab file takes a built-in tab over: the built-in content stays (app.js still draws it), hidden */
      for (const child of [...known.page.children]) {
        child.dataset.legacy = "";
        child.hidden = true;
      }
      known.taken = true;
    }
    if (known && builtin && known.taken) {
      return known;                                   // the tab file came first: it keeps the tab
    }
    const entry = known || {id, page: pageOf(id), container: null, rendered: false};
    entry.title = String(spec.title || (known && known.title) || id);
    entry.order = Number(spec.order ?? (known ? known.order : 100)) || 0;
    entry.badge = typeof spec.badge === "function" ? spec.badge : (known && !spec.replaceBadge ? known.badge : null);
    entry.render = typeof spec.render === "function" ? spec.render : null;
    entry.shown = typeof spec.shown === "function" ? spec.shown : null;
    entry.builtin = builtin || Boolean(known && known.builtin);
    if (!builtin) {
      if (entry.container) {
        entry.container.remove();
      }
      entry.container = element("div", "nb-own");
      entry.container.dataset.tab = id;
      entry.page.appendChild(entry.container);
      entry.rendered = false;
      entry.file = true;
    }
    if (!known) {
      TABS.push(entry);
    }
    TABS.sort((a, b) => a.order - b.order || a.title.localeCompare(b.title));
    drawStrip();
    if (selected === id) {
      show(entry);
    } else if (!selected && started) {
      start();
    }
    return entry;
  }

  /* the first tab shown: ?tab=<id>, else the one shown before F5, else app.js's pick (Run while a run runs), else Board */
  function start() {
    started = true;
    const wanted = firstTab();
    if (wanted) {
      select(wanted);
    }
  }

  function firstTab() {
    const asked = new URLSearchParams(location.search).get("tab") || "";
    let stored = "";
    try {
      stored = sessionStorage.getItem(STORE) || "";
    } catch (error) {
      stored = "";
    }
    for (const id of [asked, stored, pcbx.startTab || "", "board"]) {
      if (id && TABS.some(entry => entry.id === id)) {
        return id;
      }
    }
    return TABS.length ? TABS[0].id : "";
  }

  function badgeOf(entry) {
    if (typeof entry.badge !== "function") {
      return null;
    }
    try {
      const answer = entry.badge(ctx);
      if (!answer || (answer.count === undefined && !answer.level)) {
        return null;
      }
      return {count: answer.count, level: answer.level ? level(answer.level) : ""};
    } catch (error) {
      console.error(error);
      return null;
    }
  }

  function tabHtml(entry) {
    const badge = badgeOf(entry);
    let mark = "";
    let count = "";
    if (badge) {
      if (badge.level === "running" || ((badge.level === "error" || badge.level === "warning") && Number(badge.count))) {
        mark = icon(badge.level);
      }
      if (badge.count !== undefined && badge.count !== null && badge.count !== "") {
        count = ` <span class="nb-count">(${esc(badge.count)})</span>`;
      }
    }
    return `${mark}<span class="nb-title">${esc(entry.title)}</span>${count}`;
  }

  function drawStrip() {
    const box = strip();
    if (!box) {
      return;
    }
    const ids = TABS.map(entry => entry.id).join("|");
    if (box.dataset.ids !== ids) {
      box.dataset.ids = ids;
      box.innerHTML = TABS.map(entry => `<button type="button" class="nb-tab" role="tab" id="nb-tab-${esc(entry.id)}" `
        + `data-tab="${esc(entry.id)}" aria-controls="tab-${esc(entry.id)}" aria-selected="${entry.id === selected}" `
        + `tabindex="${entry.id === selected ? 0 : -1}"></button>`).join("");
    }
    badges();
  }

  function badges() {
    const box = strip();
    if (!box) {
      return;
    }
    for (const entry of TABS) {
      const button = box.querySelector(`[data-tab="${entry.id}"]`);
      if (!button) {
        continue;
      }
      const html = tabHtml(entry);
      if (button.dataset.html !== html) {
        button.dataset.html = html;
        button.innerHTML = html;
        button.title = button.textContent.trim();
      }
    }
  }

  function show(entry) {
    if (entry.render && !entry.rendered) {
      entry.rendered = true;
      call(entry, "render");
    }
    call(entry, "shown");
  }

  function select(id) {
    const entry = TABS.find(item => item.id === id);
    if (!entry) {
      return false;
    }
    const before = selected;
    selected = id;
    try {
      sessionStorage.setItem(STORE, id);
    } catch (error) {
      /* no storage: the page opens on Board */
    }
    for (const item of TABS) {
      if (item.page) {
        item.page.hidden = item.id !== id;
      }
    }
    const box = strip();
    if (box) {
      for (const button of box.querySelectorAll(".nb-tab")) {
        const mine = button.dataset.tab === id;
        button.setAttribute("aria-selected", String(mine));
        button.tabIndex = mine ? 0 : -1;
      }
    }
    show(entry);
    if (before !== id) {
      document.dispatchEvent(new CustomEvent("pcbx:tab", {detail: {id, before}}));
    }
    return true;
  }

  function current() {
    return selected;
  }

  /* the tab a node of the page is in */
  function tabOf(node) {
    const page = node && node.closest ? node.closest(".nb-page") : null;
    return page ? page.dataset.tab || page.id.replace(/^tab-/, "") : "";
  }

  function step(offset) {
    if (!TABS.length) {
      return;
    }
    const index = Math.max(0, TABS.findIndex(entry => entry.id === selected));
    const next = TABS[(index + offset + TABS.length) % TABS.length];
    select(next.id);
    const button = strip() && strip().querySelector(`[data-tab="${next.id}"]`);
    if (button) {
      button.focus();
    }
  }

  document.addEventListener("click", event => {
    const button = event.target.closest ? event.target.closest(".nb-tab") : null;
    if (button) {
      select(button.dataset.tab);
    }
  });

  document.addEventListener("keydown", event => {
    if (event.ctrlKey && event.key === "Tab") {             // wx notebooks: Ctrl+Tab, Ctrl+Shift+Tab
      event.preventDefault();
      step(event.shiftKey ? -1 : 1);
      return;
    }
    if (event.target.classList && event.target.classList.contains("nb-tab")
      && (event.key === "ArrowRight" || event.key === "ArrowLeft")) {
      event.preventDefault();
      step(event.key === "ArrowRight" ? 1 : -1);
    }
  });

  /* tab files: GET /api/tabs lists static/tabs/<id>.js; each calls pcbx.tab(...) */
  async function loadTabs() {
    for (const queued of window.pcbxTabs || []) {
      tab(queued);
    }
    window.pcbxTabs = [];
    let list = [];
    try {
      const answer = await ctx.api("/api/tabs");
      list = Array.isArray(answer) ? answer : [];
    } catch (error) {
      list = [];
    }
    for (const path of list) {
      if (!/^\/static\/tabs\/[\w.-]+\.js$/.test(String(path))) {
        continue;
      }
      const script = document.createElement("script");
      script.src = typeof given.address === "function" ? given.address(path) : path;
      script.async = false;
      script.onerror = () => console.error(`pcbx: the tab ${path} did not load`);
      document.head.appendChild(script);
    }
  }

  /* ------------------------------------------------------------------------------------------ the status bar's note */
  function status(text) {
    const note = document.getElementById("sb-note");
    if (!note) {
      return;
    }
    clearTimeout(noteTimer);
    note.textContent = String(text || "");
    note.hidden = !text;
    if (text) {
      noteTimer = setTimeout(() => {
        note.hidden = true;
        note.textContent = "";
      }, 10000);
    }
  }

  /* the status bar's own line: app.js says the run's state or the last verdict */
  function statusLine(html) {
    const main = document.getElementById("sb-main");
    if (main && main.dataset.html !== html) {
      main.dataset.html = html;
      main.innerHTML = html;
    }
  }

  /* ------------------------------------------------------------------------------------------ the pieces */
  function split(container, options) {
    const settings = options || {};
    const key = settings.key ? `pcbx.split.${settings.key}` : "";
    let ratio = Number(settings.ratio) || 0.5;
    if (key) {
      try {
        ratio = Number(localStorage.getItem(key)) || ratio;
      } catch (error) {
        /* no storage */
      }
    }
    const box = element("div", "k-split");
    const left = element("div", "k-pane k-left");
    const bar = element("div", "k-splitter");
    const right = element("div", "k-pane k-right");
    bar.setAttribute("role", "separator");
    bar.setAttribute("aria-orientation", "vertical");
    bar.title = "Drag to resize";
    const apply = value => {
      ratio = Math.min(0.85, Math.max(0.15, value));
      box.style.gridTemplateColumns = `minmax(0, ${ratio}fr) 5px minmax(0, ${1 - ratio}fr)`;
    };
    apply(ratio);
    bar.addEventListener("pointerdown", event => {
      event.preventDefault();
      bar.setPointerCapture(event.pointerId);
      box.classList.add("k-dragging");
      const move = moved => {
        const frame = box.getBoundingClientRect();
        if (frame.width > 0) {
          apply((moved.clientX - frame.left) / frame.width);
        }
      };
      const done = () => {
        bar.removeEventListener("pointermove", move);
        bar.removeEventListener("pointerup", done);
        bar.removeEventListener("pointercancel", done);
        box.classList.remove("k-dragging");
        if (key) {
          try {
            localStorage.setItem(key, String(ratio));
          } catch (error) {
            /* no storage */
          }
        }
        window.dispatchEvent(new Event("resize"));
      };
      bar.addEventListener("pointermove", move);
      bar.addEventListener("pointerup", done);
      bar.addEventListener("pointercancel", done);
    });
    bar.addEventListener("dblclick", () => apply(Number(settings.ratio) || 0.5));
    place(left, settings.left);
    place(right, settings.right);
    box.append(left, bar, right);
    container.appendChild(box);
    return {left, right, element: box, ratio: () => ratio};
  }

  function pill(word, text, withIcon = true) {
    const name = level(word);
    const node = element("span", `k-pill k-${name}`);
    node.innerHTML = `${withIcon ? icon(name) : ""}<b>${esc(text || WORDS[name] || word)}</b>`;
    return node;
  }

  function button(label, onClick, options) {
    const settings = options || {};
    const node = element("button", `k-btn${settings.primary ? " primary" : ""}`, label);
    node.type = "button";
    if (settings.title) {
      node.title = settings.title;
    }
    if (settings.disabled) {
      node.disabled = true;
    }
    if (typeof onClick === "function") {
      node.addEventListener("click", event => {
        event.stopPropagation();
        onClick(event, node);
      });
    }
    return node;
  }

  function scroll(container) {
    const node = element("div", "k-scroll");
    container.appendChild(node);
    return node;
  }

  function form(container, rows) {
    const grid = element("div", "k-form");
    for (const row of rows || []) {
      if (!row) {
        continue;
      }
      const label = element("div", "k-label", row.label || "");
      const cell = element("div", "k-control");
      place(cell, row.control);
      if (row.hint) {
        cell.appendChild(element("div", "k-hint", row.hint));
      }
      grid.append(label, cell);
    }
    container.appendChild(grid);
    return grid;
  }

  /* the DRC-like list: one line per item with its icon, the selected item's What to do under it, the filters with
     their counts at the bottom (KiCad's Design Rules Checker) */
  function list(container, items, options) {
    const settings = options || {};
    const root = element("div", "k-list");
    const rows = element("div", "k-rows");
    rows.tabIndex = 0;
    rows.setAttribute("role", "listbox");
    const detail = element("div", "k-detail");
    const bar = element("div", "k-filters");
    root.append(rows, detail);
    if (settings.filters !== false) {
      root.appendChild(bar);
    }
    if (settings.footer) {
      const footer = element("div", "k-footer");
      place(footer, settings.footer);
      root.appendChild(footer);
    }
    container.appendChild(root);
    const state = {items: [], hide: new Set(), index: -1};

    function counts() {
      const found = {error: 0, warning: 0, note: 0, ok: 0};
      for (const item of state.items) {
        found[item.level] = (found[item.level] || 0) + 1;
      }
      return found;
    }

    function drawFilters() {
      const found = counts();
      const levels = ["error", "warning", "note"].concat(found.ok ? ["ok"] : []);
      bar.innerHTML = `<span class="k-show">Show:</span>${levels.map(name => `<label class="k-check">`
        + `<input type="checkbox" data-level="${name}" ${state.hide.has(name) ? "" : "checked"}>`
        + `${settings.rowIconsOnly ? "" : icon(name)}<span>${PLURALS[name]} <span class="k-num">${found[name] || 0}</span></span></label>`).join("")}`;
    }

    function drawDetail() {
      const item = state.items[state.index];
      detail.innerHTML = "";
      if (!item) {
        detail.appendChild(element("div", "k-hint", state.items.length ? "Select a line to see what to do" : ""));
        detail.hidden = !state.items.length;
        return;
      }
      detail.hidden = false;
      const head = element("div", "k-d-head");
      head.innerHTML = `${settings.rowIconsOnly ? "" : icon(item.level)}<span>${esc(item.text)}</span>`;
      detail.appendChild(head);
      if (item.detail) {
        place(detail, item.detail instanceof Node ? item.detail : element("div", "k-d-text", item.detail));
      }
      if (item.fix) {
        const fix = element("div", "k-d-fix");
        fix.innerHTML = `<b>What to do:</b> ${esc(item.fix)}`;
        detail.appendChild(fix);
      }
      if (item.action && item.action.label) {
        const row = element("div", "k-d-acts");
        row.appendChild(button(item.action.label, (event, node) => {
          if (typeof item.action.run === "function") {
            item.action.run(item, node);
          }
        }, {primary: Boolean(item.action.primary)}));
        detail.appendChild(row);
      }
    }

    function drawRows() {
      rows.innerHTML = "";
      let shown = 0;
      state.items.forEach((item, index) => {
        if (state.hide.has(item.level)) {
          return;
        }
        shown += 1;
        const row = element("div", "k-row");
        row.setAttribute("role", "option");
        row.dataset.index = String(index);
        row.dataset.level = item.level;
        if (item.refs && item.refs.length) {
          row.dataset.refs = item.refs.join(" ");
        }
        row.setAttribute("aria-selected", String(index === state.index));
        row.innerHTML = `${icon(item.level)}<span class="k-text">${esc(item.text)}</span>`;
        rows.appendChild(row);
      });
      if (!shown) {
        rows.appendChild(element("div", "k-empty", state.items.length ? "Every line is filtered out: tick a box below"
          : (settings.empty || "Nothing to show")));
      }
    }

    function select(index, quiet) {
      state.index = index >= 0 && index < state.items.length ? index : -1;
      for (const row of rows.querySelectorAll(".k-row")) {
        row.setAttribute("aria-selected", String(Number(row.dataset.index) === state.index));
      }
      drawDetail();
      const row = rows.querySelector(`.k-row[data-index="${state.index}"]`);
      if (row) {
        row.scrollIntoView({block: "nearest"});
      }
      if (!quiet && typeof settings.onSelect === "function") {
        settings.onSelect(state.items[state.index] || null, state.index);
      }
    }

    function set(next) {
      const before = state.items[state.index];
      state.items = (next || []).filter(Boolean).map(item => ({...item, level: level(item.level), text: String(item.text || "")}));
      const kept = before ? state.items.findIndex(item => item.text === before.text && item.level === before.level) : -1;
      state.index = kept;
      drawRows();
      drawFilters();
      drawDetail();
    }

    rows.addEventListener("click", event => {
      const row = event.target.closest(".k-row");
      if (row) {
        select(Number(row.dataset.index));
      }
    });
    rows.addEventListener("keydown", event => {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") {
        return;
      }
      event.preventDefault();
      const visible = [...rows.querySelectorAll(".k-row")].map(row => Number(row.dataset.index));
      if (!visible.length) {
        return;
      }
      const at = visible.indexOf(state.index);
      const next = at < 0 ? 0 : Math.min(visible.length - 1, Math.max(0, at + (event.key === "ArrowDown" ? 1 : -1)));
      select(visible[next]);
    });
    bar.addEventListener("change", event => {
      const box = event.target.closest("input[data-level]");
      if (!box) {
        return;
      }
      if (box.checked) {
        state.hide.delete(box.dataset.level);
      } else {
        state.hide.add(box.dataset.level);
      }
      drawRows();
      select(state.items[state.index] && !state.hide.has(state.items[state.index].level) ? state.index : -1, true);
    });

    set(items);
    return {
      element: root,
      set,
      select: index => select(index),
      counts,
      get items() {
        return state.items;
      },
      get selected() {
        return state.items[state.index] || null;
      },
    };
  }

  Object.assign(pcbx, {
    tab,
    start,
    select,
    badges,
    current,
    tabOf,
    context,
    loadTabs,
    status,
    statusLine,
    tabs: () => TABS.map(entry => ({id: entry.id, title: entry.title, order: entry.order, file: Boolean(entry.file)})),
    ui: Object.assign(pcbx.ui || {}, {split, list, form, pill, button, scroll, icon, level, esc}),
  });
})();
