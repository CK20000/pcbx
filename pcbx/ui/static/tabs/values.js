/*
 * pcbx - the Values tab (pcbx/ui/static/tabs/values.js; ROUND UI-3, card A-832, BUILDER-A).
 *
 * Every value pcbx calculates for this board, as KiCad's Board Setup shows its pages: the groups on the left (with
 * their counts), the values of the chosen group in a grid on the right (Name, Value, From), the search and "Only this
 * board's own" above it, and the selected row's Why in the pane under the grid.
 *
 * Data: GET /api/values?command=<the toolbar's What to run> (ctx.options.command). Built on the shell's kit.
 */
(function () {
  "use strict";

  const COMMANDS = {check: "Check", rules: "Rules", route: "Route", place: "Place", all: "Place + route"};

  const tab = {
    ctx: null,
    panes: null,
    command: "",
    values: {},           // command -> the answer (an array), {loading} or {error}
    search: "",
    own: true,
    group: "",            // "" = every group
    selected: "",         // the key of the selected row
    rows: [],             // the rows shown, in their order
    timer: 0,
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

  function icon(level) {
    return typeof ui().icon === "function" ? ui().icon(level) : "";
  }

  function capital(text) {
    const value = String(text || "");
    return value ? value[0].toUpperCase() + value.slice(1) : "";
  }

  function valueText(entry) {
    if (entry.shown) {
      return String(entry.shown);
    }
    if (entry.value === null || entry.value === undefined) {
      return "";
    }
    const value = Array.isArray(entry.value) ? entry.value.join(", ")
      : (typeof entry.value === "object" ? JSON.stringify(entry.value) : String(entry.value));
    return `${value}${entry.unit ? ` ${entry.unit}` : ""}`;
  }

  function isNote(entry) {
    return entry.group === "Notes";
  }

  function nameOf(entry) {
    return isNote(entry) ? plain(entry.why || entry.name) : plain(entry.name);
  }

  function keyOf(entry, index) {
    return `${entry.group || ""}|${entry.key || ""}|${entry.scope || ""}|${entry.name || ""}|${index}`;
  }

  function command() {
    const options = (tab.ctx && tab.ctx.options) || {};
    return COMMANDS[options.command] ? options.command : "all";
  }

  /* ------------------------------------------------------------------------------------------ loading */
  async function load(wanted) {
    const known = tab.values[wanted];
    if (known && (known.loading || !known.error)) {
      return;
    }
    tab.values[wanted] = {loading: true};
    draw();
    let answer;
    try {
      answer = await tab.ctx.api(`/api/values?command=${encodeURIComponent(wanted)}`);
    } catch (error) {
      answer = {error: "no answer from the server"};
    }
    tab.values[wanted] = Array.isArray(answer) ? answer.map((entry, index) => ({...entry, _key: keyOf(entry, index)}))
      : {error: (answer && answer.error) || "the answer holds no values"};
    draw();
  }

  /* ------------------------------------------------------------------------------------------ filtering */
  function fits(entry, words) {
    if (!words.length) {
      return true;
    }
    const items = Array.isArray(entry.items) ? entry.items.join(" ") : "";
    const text = `${nameOf(entry)} ${valueText(entry)} ${entry.why || ""} ${entry.group || ""} ${entry.what || ""} `
      + `${entry.origin || ""} ${items}`;
    const lower = text.toLowerCase();
    return words.every(word => lower.includes(word));
  }

  function filtered(all) {
    const words = tab.search.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const rows = all.filter(entry => (!tab.own || entry.board || isNote(entry)) && fits(entry, words));
    rows.sort((a, b) => Number(isNote(b)) - Number(isNote(a)) || Number(Boolean(b.board)) - Number(Boolean(a.board)));
    return rows;
  }

  function groupsOf(rows) {
    const groups = new Map();
    for (const entry of rows) {
      const group = entry.group || "Other";
      groups.set(group, (groups.get(group) || 0) + 1);
    }
    return groups;
  }

  /* ------------------------------------------------------------------------------------------ drawing */
  function build(container) {
    container.classList.add("vx-tab");
    container.innerHTML = '<div class="vx-bar">'
      + '<input type="search" class="vx-search" data-role="search" placeholder="Search a value, a net, a reason" aria-label="Search the values">'
      + '<label class="vx-tick"><input type="checkbox" data-role="own" checked> Only this board\'s own</label>'
      + '<span class="vx-count" data-role="count"></span><span class="vx-space"></span><span class="vx-for" data-role="for"></span></div>'
      + '<div class="vx-body" data-role="body"></div>';
    const panes = ui().split(container.querySelector('[data-role="body"]'), {ratio: 0.24, key: "values"});
    panes.left.classList.add("vx-left");
    panes.right.classList.add("vx-right");
    panes.left.innerHTML = '<div class="vx-groups" role="listbox" aria-label="Groups" tabindex="0" data-role="groups"></div>';
    panes.right.innerHTML = '<div class="vx-grid" data-role="grid" tabindex="0"></div><div class="vx-why" data-role="why"></div>';
    tab.panes = {
      container,
      search: container.querySelector('[data-role="search"]'),
      own: container.querySelector('[data-role="own"]'),
      count: container.querySelector('[data-role="count"]'),
      for: container.querySelector('[data-role="for"]'),
      groups: panes.left.querySelector('[data-role="groups"]'),
      grid: panes.right.querySelector('[data-role="grid"]'),
      why: panes.right.querySelector('[data-role="why"]'),
    };
    tab.panes.search.addEventListener("input", event => {
      tab.search = event.target.value;
      clearTimeout(tab.timer);
      tab.timer = setTimeout(draw, 150);
    });
    tab.panes.own.addEventListener("change", event => {
      tab.own = event.target.checked;
      draw();
    });
    tab.panes.groups.addEventListener("click", event => {
      const row = event.target.closest("[data-group]");
      if (row) {
        tab.group = row.dataset.group;
        draw();
      }
    });
    tab.panes.grid.addEventListener("click", event => {
      const row = event.target.closest("tr[data-key]");
      if (row) {
        choose(row.dataset.key);
      }
    });
    tab.panes.grid.addEventListener("keydown", event => {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") {
        return;
      }
      event.preventDefault();
      const at = tab.rows.findIndex(entry => entry._key === tab.selected);
      const next = Math.min(tab.rows.length - 1, Math.max(0, at + (event.key === "ArrowDown" ? 1 : -1)));
      if (tab.rows[next]) {
        choose(tab.rows[next]._key);
      }
    });
  }

  function choose(key) {
    tab.selected = key;
    for (const row of tab.panes.grid.querySelectorAll("tr[data-key]")) {
      const mine = row.dataset.key === key;
      row.setAttribute("aria-selected", String(mine));
      if (mine) {
        row.scrollIntoView({block: "nearest"});
      }
    }
    drawWhy();
  }

  function drawWhy() {
    const box = tab.panes.why;
    const entry = tab.rows.find(row => row._key === tab.selected);
    if (!entry) {
      box.innerHTML = `<div class="vx-hint">${tab.rows.length ? "Select a row to see why pcbx chose its value" : ""}</div>`;
      return;
    }
    const items = (Array.isArray(entry.items) ? entry.items : []).map(item => plain(typeof item === "string" ? item : (item.text || item.name || "")))
      .filter(Boolean);
    const lines = [];
    if (isNote(entry)) {
      lines.push(`<div class="vx-why-head">${icon("warning")}<b>Note</b></div><div>${esc(plain(entry.why))}</div>`);
    } else {
      lines.push(`<div class="vx-why-head"><b>${esc(nameOf(entry))}</b><span>${esc(valueText(entry))}</span></div>`);
      if (entry.why) {
        lines.push(`<div><span class="vx-lab">Why:</span> ${esc(capital(plain(entry.why)))}</div>`);
      }
      if (entry.what) {
        lines.push(`<div><span class="vx-lab">What it is:</span> ${esc(capital(plain(entry.what)))}</div>`);
      }
      if (entry.origin) {
        lines.push(`<div><span class="vx-lab">From:</span> ${esc(capital(plain(entry.origin)))}</div>`);
      }
    }
    if (items.length > 1) {
      lines.push(`<div><span class="vx-lab">${items.length} of them:</span> ${esc(items.join(", "))}</div>`);
    }
    const details = (Array.isArray(entry.details) ? entry.details : []).map(plain).filter(Boolean);
    if (details.length) {
      lines.push(`<div class="vx-details">${details.map(line => `<div>${esc(line)}</div>`).join("")}</div>`);
    }
    box.innerHTML = lines.join("");
  }

  function draw() {
    if (!tab.panes) {
      return;
    }
    const panes = tab.panes;
    const wanted = command();
    if (wanted !== tab.command) {
      tab.command = wanted;
      tab.selected = "";
    }
    panes.for.textContent = `For ${COMMANDS[wanted]}`;
    panes.for.title = "The toolbar's What to run decides the values";
    const found = tab.values[wanted];
    if (!found) {
      load(wanted);
      return;
    }
    if (found.loading || found.error) {
      panes.count.textContent = "";
      panes.groups.innerHTML = "";
      panes.grid.innerHTML = `<div class="vx-hint">${found.loading ? "pcbx works the values out (a few seconds) ..."
        : `The values could not be worked out: ${esc(found.error)}. Save the board in KiCad and press Refresh`}</div>`;
      panes.why.innerHTML = "";
      tab.rows = [];
      return;
    }
    const shown = filtered(found);
    const groups = groupsOf(shown);
    if (tab.group && !groups.has(tab.group)) {
      tab.group = "";
    }
    const own = found.filter(entry => entry.board && !isNote(entry)).length;
    tab.rows = shown.filter(entry => !tab.group || (entry.group || "Other") === tab.group);
    panes.count.textContent = `${tab.rows.length} shown · ${own} of this board · ${found.length} in all`;
    panes.groups.innerHTML = [["", "All", shown.length], ...[...groups].map(([group, count]) => [group, group, count])]
      .map(([group, label, count]) => `<div class="vx-group" role="option" data-group="${esc(group)}" `
        + `aria-selected="${group === tab.group}" title="${esc(label)}">${group === "Notes" ? icon("warning") : ""}`
        + `<span class="vx-g-name">${esc(label)}</span><span class="vx-g-count">${count}</span></div>`).join("");
    if (!tab.rows.length) {
      panes.grid.innerHTML = '<div class="vx-hint">No value fits the search</div>';
      panes.why.innerHTML = "";
      return;
    }
    if (!tab.rows.some(entry => entry._key === tab.selected)) {
      tab.selected = tab.rows[0]._key;
    }
    let lastGroup = null;
    const body = tab.rows.map(entry => {
      const group = entry.group || "Other";
      let head = "";
      if (!tab.group && group !== lastGroup) {
        lastGroup = group;
        head = `<tr class="vx-head-row"><td colspan="3">${esc(group)}</td></tr>`;
      }
      const note = isNote(entry);
      return `${head}<tr data-key="${esc(entry._key)}" aria-selected="${entry._key === tab.selected}"${note ? ' class="vx-note"' : ""}>`
        + `<td class="vx-name" title="${esc(nameOf(entry))}">${note ? icon("warning") : ""}${esc(nameOf(entry))}</td>`
        + `<td class="vx-val" title="${esc(valueText(entry))}">${esc(valueText(entry))}</td>`
        + `<td class="vx-from" title="${esc(entry.origin || "")}">${esc(capital(plain(entry.origin || "")))}</td></tr>`;
    }).join("");
    panes.grid.innerHTML = '<table class="vx-table"><colgroup><col class="vx-c-name"><col class="vx-c-val"><col class="vx-c-from"></colgroup>'
      + `<thead><tr><th>Name</th><th>Value</th><th>From</th></tr></thead><tbody>${body}</tbody></table>`;
    drawWhy();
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
    draw();
  }

  /* the toolbar's What to run changes the values: looked at every 2 s while the tab is in view */
  setInterval(() => {
    const panes = tab.panes;
    if (panes && panes.container.offsetParent && !document.hidden && command() !== tab.command) {
      draw();
    }
  }, 2000);

  /* a Refresh reads the board again: the values are worked out again when next shown */
  function heard() {
    tab.values = {};
    const panes = tab.panes;
    if (panes && panes.container.offsetParent) {
      draw();
    }
  }

  document.addEventListener("pcbx:facts", heard);

  const spec = {id: "values", title: "Values", order: 70, render, shown};
  if (window.pcbx && typeof window.pcbx.tab === "function") {
    window.pcbx.tab(spec);
  } else {
    (window.pcbxTabs = window.pcbxTabs || []).push(spec);
  }

  /* The tab's own layout; colours and fonts are the shell's (kit.css) */
  function installStyle() {
    if (document.getElementById("vx-tab-style")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "vx-tab-style";
    style.textContent = `
.vx-tab { height: 100%; min-height: 0; display: flex; flex-direction: column; gap: 5px; }
.vx-bar { flex: none; display: flex; align-items: center; gap: 10px; min-height: 24px; white-space: nowrap; }
.vx-search { width: 240px; min-width: 120px; }
.vx-tick { display: flex; align-items: center; gap: 4px; }
.vx-count, .vx-for, .vx-hint, .vx-g-count, .vx-from, .vx-lab, .vx-details { color: var(--k-dim, #5A5A5A); }
.vx-count, .vx-for { overflow: hidden; text-overflow: ellipsis; }
.vx-space { flex: 1 1 auto; }
.vx-body { flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column; }
.vx-body > * { flex: 1 1 auto; min-height: 0; }
.vx-left, .vx-right { display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; }
.vx-groups { flex: 1 1 auto; min-height: 0; overflow: auto; border: 1px solid var(--k-border, #D9D9D9);
  background: var(--k-pane, #FFFFFF); outline: none; }
.vx-group { display: flex; align-items: center; gap: 6px; min-height: 22px; padding: 0 6px; cursor: default; }
.vx-g-name { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.vx-group[aria-selected="true"], .vx-table tr[aria-selected="true"] td { background: var(--k-sel, #CCE8FF); }
.vx-grid { flex: 1 1 auto; min-height: 60px; overflow: auto; border: 1px solid var(--k-border, #D9D9D9);
  background: var(--k-pane, #FFFFFF); outline: none; }
.vx-grid > .vx-hint { padding: 6px; }
.vx-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
.vx-c-name { width: 46%; } .vx-c-val { width: 26%; } .vx-c-from { width: 28%; }
.vx-table th { position: sticky; top: 0; z-index: 1; text-align: left; font-weight: normal; height: 22px; padding: 0 6px;
  background: var(--k-dialog, #F0F0F0); border-bottom: 1px solid var(--k-border, #D9D9D9); border-right: 1px solid var(--k-border, #D9D9D9); }
.vx-table td { height: 22px; padding: 0 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: default; }
.vx-table td .k-icon { vertical-align: -3px; margin-right: 5px; }
.vx-head-row td { font-weight: 600; background: var(--k-dialog, #F0F0F0); }
.vx-why { flex: none; height: 118px; overflow: auto; margin-top: 5px; padding: 5px 6px; border: 1px solid var(--k-border, #D9D9D9);
  background: var(--k-dialog, #F0F0F0); display: flex; flex-direction: column; gap: 3px; }
.vx-why-head { display: flex; align-items: center; gap: 8px; }
.vx-details { padding-top: 2px; }
`;
    document.head.appendChild(style);
  }
})();
