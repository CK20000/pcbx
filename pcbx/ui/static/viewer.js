/*
 * pcbx/ui/static/viewer.js - a picture of the board or the schematic in a pane (ROUND UI-3, BUILDER-B, B-831).
 *
 *     const view = pcbx.ui.picture(container, "/api/board.svg?run=<name>&which=after", {highlight: ["U1"]});
 *
 * The SVG fills its pane and keeps its own colours (KiCad's PCB colours, the sheet's paper). As in KiCad: the wheel
 * zooms at the pointer (Shift + wheel pans sideways), a drag with any button pans, Home or the Zoom to Fit button
 * shows the whole drawing, + and - zoom; a double-click fits too. A click on a part calls onPick.
 * Options:
 *     highlight   [refs]          boxes round these parts (data-ref) and the view moved to them, as KiCad's DRC
 *                                 dialog moves the board to a marker
 *     legend      false           the legend and the layer key drawn inside the picture are hidden (an Appearance
 *                                 panel shows them); true keeps them
 *     kind        "board"|"sheet" the pane's colour while the first picture is drawn (found from the SVG after)
 *     wait        "Drawing the board ..."   the words while the first picture is drawn
 *     missing(error) -> words     what the pane says when the picture cannot be drawn (with its next step)
 *     text        12              the most pixels a word of the picture is drawn at, at any zoom (KiCad's 9 pt):
 *                                 references, group names and marks shrink with the board, never grow past it;
 *                                 0 draws them as the picture has them
 *     onPick(hit, event)          hit = {ref, block, title} of what was clicked (all "" on an empty spot)
 *     onLoad(view), onError(message, view)
 * The answer, `view`:
 *     view.load(url) / view.reload(url)   another picture (no url: the same one again); the same drawing keeps its
 *                                         zoom, another one is fitted -> Promise
 *     view.show(svgText)                  a picture given as SVG text (a tool's answer); "" empties the pane
 *     view.say(words)                     words over the pane (why there is no picture); "" takes them away
 *     view.fit()  view.zoom(factor)  view.highlight(refs, {centre: true})  ([] clears; never fetches again)
 *     view.hide(selector, hidden)         hides what matches in the picture (kept across reloads)
 *     view.svg  view.kind ("board" | "sheet" | "")  view.url  view.error  view.parts(block)  view.destroy()
 * The picture is put in as SVG (not <img>) so its parts can be lit; its ids are made unique per pane (the original
 * id stays as data-id, and the sheet's own style rules are turned to data-id), so several pictures share a page.
 */
(function () {
  "use strict";

  const TOKEN = new URLSearchParams(location.search).get("t") || "";
  const ZOOM_STEP = 1.25;
  const MOST_IN = 64;           // times the fitted scale
  const MOST_OUT = 4;
  const DRAG_SLOP = 4;          // pixels a press moves before it is a pan
  const FIT_MARGIN = 1.04;
  const LEGENDS = '[data-id="legend"], [data-id="layer-key"], [data-id="pcbx-legend"]';
  const LABEL_GROUPS = '[data-label], [data-id="edge-marks"] > g, [data-id="legend"], [data-id="layer-key"], '
    + '[data-id="pcbx-legend"], [data-id="areas"] > g';         // a label with its box: scaled as one
  let panes = 0;

  const STYLE = `
.pv-stage{position:relative;width:100%;height:100%;min-width:0;min-height:0;overflow:hidden;outline:none;
  background:#001023;user-select:none;touch-action:none;font:inherit;font-size:12px}
.pv-stage[data-kind="sheet"]{background:#f5f4ef}
:root[data-theme="dark"] .pv-stage[data-kind="sheet"]{background:#202326}
.pv-stage.pv-dragging{cursor:grabbing}
.pv-stage:focus-visible{box-shadow:inset 0 0 0 1px #0078d7}
.pv-svg{position:absolute;inset:0}
.pv-svg>svg{display:block;width:100%;height:100%}
.pv-svg .pv-off{display:none}
.pv-svg [data-ref]{cursor:pointer}
.pv-note{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:16px 48px;
  text-align:center;color:#c8ccd0;pointer-events:none;line-height:1.5}
.pv-note[hidden]{display:none}
.pv-stage[data-kind="sheet"] .pv-note{color:#5a5a5a}
.pv-tools{position:absolute;top:6px;right:6px;display:flex;gap:2px;z-index:1}
.pv-tools[hidden]{display:none}
.pv-tools button{width:24px;height:22px;min-width:0;margin:0;padding:0;display:inline-flex;align-items:center;
  justify-content:center;border:1px solid var(--k-btn-border,#adadad);border-radius:2px;background:var(--k-btn,#e1e1e1);
  color:var(--k-text,#000000);cursor:default;box-shadow:none;outline:none}
.pv-tools button:hover{background:var(--k-btn-hover,#e5f1fb);border-color:var(--k-btn-hover-border,#0078d7)}
.pv-tools button:focus-visible{outline:1px dotted var(--k-text,#000000);outline-offset:-3px}
.pv-tools svg{width:14px;height:14px;display:block}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]) .pv-stage[data-kind="sheet"]{background:#202326}}`;

  const ICONS = {
    in: '<circle cx="6.5" cy="6.5" r="4.5"/><path d="M10 10l4 4M4.5 6.5h4M6.5 4.5v4"/>',
    out: '<circle cx="6.5" cy="6.5" r="4.5"/><path d="M10 10l4 4M4.5 6.5h4"/>',
    fit: '<path d="M1.5 5V1.5H5M11 1.5h3.5V5M14.5 11v3.5H11M5 14.5H1.5V11"/><rect x="4.5" y="4.5" width="7" height="7"/>',
  };

  function installStyle() {
    if (document.getElementById("pcbx-viewer-css")) {
      return;
    }
    const style = document.createElement("style");
    style.id = "pcbx-viewer-css";
    style.textContent = STYLE;
    document.head.appendChild(style);
  }

  function withToken(url) {
    if (!TOKEN || /[?&]t=/.test(url)) {
      return url;
    }
    return url + (url.includes("?") ? "&" : "?") + "t=" + encodeURIComponent(TOKEN);
  }

  function iconButton(name, label) {
    return `<button type="button" data-zoom="${name}" title="${label}" aria-label="${label}">`
      + `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" `
      + `aria-hidden="true">${ICONS[name]}</svg></button>`;
  }

  function clamp(value, low, high) {
    return Math.min(high, Math.max(low, value));
  }

  /* the drawing's own box from its viewBox (or width / height) */
  function ownBox(svg) {
    const numbers = (svg.getAttribute("viewBox") || "").trim().split(/[\s,]+/).map(Number);
    if (numbers.length === 4 && numbers.every(Number.isFinite) && numbers[2] > 0 && numbers[3] > 0) {
      return {x: numbers[0], y: numbers[1], w: numbers[2], h: numbers[3]};
    }
    const width = parseFloat(svg.getAttribute("width")) || 100;
    const height = parseFloat(svg.getAttribute("height")) || 100;
    return {x: 0, y: 0, w: width, h: height};
  }

  /* ids unique per pane: the original id stays as data-id; url(#id) and href="#id" follow; the sheet's own style
     rules name data-id instead of the id */
  function uniqueIds(svg, prefix) {
    const renamed = new Map();
    for (const node of svg.querySelectorAll("[id]")) {
      const id = node.getAttribute("id");
      renamed.set(id, prefix + id);
      node.setAttribute("data-id", id);
      node.setAttribute("id", prefix + id);
    }
    for (const style of svg.querySelectorAll("style")) {
      style.textContent = style.textContent.replace(/([^{}]+)\{/g, (whole, selector) =>
        selector.replace(/#([A-Za-z_][\w-]*)/g, (match, id) => `[data-id="${id}"]`) + "{");
    }
    if (!renamed.size) {
      return;
    }
    const swap = value => value.replace(/url\(\s*#([^)\s]+)\s*\)/g,
      (whole, id) => (renamed.has(id) ? `url(#${renamed.get(id)})` : whole));
    const painted = ["fill", "stroke", "clip-path", "mask", "filter", "marker-start", "marker-mid", "marker-end", "style"];
    for (const node of svg.querySelectorAll("[fill], [stroke], [clip-path], [mask], [filter], [style]")) {
      for (const name of painted) {
        const value = node.getAttribute(name);
        if (value && value.includes("url(")) {
          node.setAttribute(name, swap(value));
        }
      }
    }
    for (const node of svg.querySelectorAll("use, textPath, pattern, linearGradient, radialGradient, image")) {
      for (const name of ["href", "xlink:href"]) {
        const value = node.getAttribute(name);
        if (value && value.startsWith("#") && renamed.has(value.slice(1))) {
          node.setAttribute(name, "#" + renamed.get(value.slice(1)));
        }
      }
    }
  }

  function parse(text) {
    const clean = String(text || "").replace(/^\s*<\?xml[^>]*\?>/, "");
    let svg = null;
    try {
      const parsed = new DOMParser().parseFromString(clean, "image/svg+xml");
      if (!parsed.querySelector("parsererror") && parsed.documentElement.nodeName.toLowerCase() === "svg") {
        svg = document.adoptNode(parsed.documentElement);
      }
    } catch (error) {
      svg = null;
    }
    if (!svg) {                                   // not strict XML: the HTML reader is lenient
      const holder = document.createElement("div");
      holder.innerHTML = clean;
      svg = holder.querySelector("svg");
    }
    return svg;
  }

  function picture(container, url, options) {
    installStyle();
    const opts = Object.assign({highlight: null, legend: false, kind: "", wait: "", missing: null, onPick: null,
      onLoad: null, onError: null, tools: true, text: 12}, options || {});
    panes += 1;
    const prefix = `pv${panes}-`;
    container.textContent = "";
    const stage = document.createElement("div");
    stage.className = "pv-stage";
    stage.tabIndex = 0;
    stage.setAttribute("role", "group");
    stage.setAttribute("aria-label", "Picture: wheel zooms, drag pans, Home fits");
    stage.dataset.kind = opts.kind === "sheet" || opts.kind === "paper" ? "sheet" : "board";
    stage.innerHTML = `<div class="pv-svg"></div><div class="pv-note"></div>`
      + `<div class="pv-tools" hidden>${iconButton("in", "Zoom In")}${iconButton("out", "Zoom Out")}`
      + `${iconButton("fit", "Zoom to Fit")}</div>`;
    container.appendChild(stage);
    const holder = stage.querySelector(".pv-svg");
    const note = stage.querySelector(".pv-note");
    const tools = stage.querySelector(".pv-tools");

    const view = {cx: 0, cy: 0, upp: 1, fitUpp: 1, fitted: true, content: null, needsContent: false};
    const rules = new Map();
    let svg = null;
    let drawing = null;                           // the picture's own box (its viewBox as drawn), before any zoom
    let kind = "";
    let current = "";
    let lastText = "";
    let error = "";
    let loads = 0;
    let frame = 0;
    let destroyed = false;
    let lit = new Set((opts.highlight || []).map(String).filter(Boolean));
    let litCentre = lit.size > 0;
    let litPending = false;
    let press = null;
    let dragged = false;
    let labels = [];

    if (opts.legend === false) {
      rules.set(LEGENDS, true);
    }

    function size() {
      return {width: stage.clientWidth, height: stage.clientHeight};
    }

    function say(words) {
      note.textContent = words || "";
      note.hidden = !words;
    }

    function apply() {
      frame = 0;
      const {width, height} = size();
      if (!svg || !width || !height) {
        return;
      }
      const w = width * view.upp;
      const h = height * view.upp;
      svg.setAttribute("viewBox", `${view.cx - w / 2} ${view.cy - h / 2} ${w} ${h}`);
      sizeLabels();
    }

    /* the words of the picture: their own size, found once per picture */
    function ownFontSize(node) {
      for (let at = node; at && at.getAttribute; at = at.parentNode) {
        const number = parseFloat(at.getAttribute("font-size"));
        if (Number.isFinite(number) && number > 0) {
          return number;
        }
        if (at === svg) {
          break;
        }
      }
      return 16;
    }

    function collectLabels() {
      labels = [];
      if (!Number(opts.text) || !svg) {
        return;
      }
      for (const group of svg.querySelectorAll(LABEL_GROUPS)) {
        const outer = group.parentElement ? group.parentElement.closest(LABEL_GROUPS) : null;
        const words = group.querySelector("text");
        if (outer || !words || group.hasAttribute("transform")) {
          continue;
        }
        labels.push({group, size: ownFontSize(words), origin: null, scale: 1});
      }
      for (const words of svg.querySelectorAll("text")) {
        if (words.closest(LABEL_GROUPS) || words.closest(".pcbx-kicad")) {
          continue;                               // KiCad's own (invisible) words of the sheet stay as drawn
        }
        const stroke = parseFloat(words.getAttribute("stroke-width"));
        labels.push({words, size: ownFontSize(words), stroke: Number.isFinite(stroke) ? stroke : null, shown: 0});
      }
    }

    /* never larger on the screen than opts.text pixels: smaller words when zoomed out, as KiCad draws them */
    function sizeLabels() {
      const most = Number(opts.text);
      if (!most || !labels.length || !(view.upp > 0)) {
        return;
      }
      const unitsAtMost = most * view.upp;        // opts.text pixels in the drawing's units
      for (const label of labels) {
        if (label.words) {
          const size = Math.min(label.size, unitsAtMost);
          if (label.shown && Math.abs(size - label.shown) <= label.size * 0.004) {
            continue;
          }
          label.shown = size;
          label.words.setAttribute("font-size", String(+size.toFixed(5)));
          if (label.stroke !== null) {
            label.words.setAttribute("stroke-width", String(+(label.stroke * size / label.size).toFixed(5)));
          }
          continue;
        }
        const scale = Math.min(1, unitsAtMost / label.size);
        if (Math.abs(scale - label.scale) < 0.004) {
          continue;
        }
        if (!label.origin) {
          let box = null;
          try {
            box = label.group.getBBox();
          } catch (problem) {
            box = null;
          }
          if (!box || (!box.width && !box.height)) {
            continue;                             // not drawn yet (a hidden tab): the next zoom does it
          }
          label.origin = {x: box.x, y: box.y};
        }
        label.scale = scale;
        if (scale >= 0.999) {
          label.group.removeAttribute("transform");
        } else {
          const {x, y} = label.origin;
          label.group.setAttribute("transform", `translate(${x} ${y}) scale(${+scale.toFixed(5)}) translate(${-x} ${-y})`);
        }
      }
    }

    function schedule() {
      if (!frame) {
        frame = requestAnimationFrame(apply);
      }
    }

    function applyRules() {
      if (!svg) {
        return;
      }
      for (const node of svg.querySelectorAll(".pv-off")) {
        node.classList.remove("pv-off");
      }
      for (const [selector, hidden] of rules) {
        if (!hidden) {
          continue;
        }
        try {
          for (const node of svg.querySelectorAll(selector)) {
            node.classList.add("pv-off");
          }
        } catch (problem) {
          console.error("pcbx viewer: a bad selector", selector, problem);
        }
      }
    }

    /* what is drawn, without the legends that are hidden: a board is fitted to its parts, copper and outline */
    function measureContent() {
      const box = Object.assign({}, drawing);
      view.needsContent = false;
      if (svg.hasAttribute("data-sheet")) {
        const legend = svg.querySelector('[data-id="pcbx-legend"]');
        const paper = legend && legend.classList.contains("pv-off") ? legend.querySelector("rect") : null;
        const right = paper ? parseFloat(paper.getAttribute("x")) : NaN;
        if (Number.isFinite(right) && right > box.x && right < box.x + box.w) {
          box.w = right - box.x;
        }
        return box;
      }
      if (!svg.hasAttribute("data-board")) {
        return box;
      }
      let found = null;
      for (const node of svg.children) {
        const name = node.nodeName.toLowerCase();
        if (["title", "desc", "style", "defs", "metadata"].includes(name) || node.classList.contains("pv-off")
          || node.classList.contains("pv-lit") || typeof node.getBBox !== "function") {
          continue;
        }
        let part;
        try {
          part = node.getBBox();
        } catch (problem) {
          continue;
        }
        if (!part.width && !part.height) {
          continue;
        }
        const near = (a, b) => Math.abs(a - b) <= Math.max(box.w, box.h) * 1e-4;     // float32 boxes
        const whole = near(part.x, box.x) && near(part.y, box.y) && near(part.width, box.w) && near(part.height, box.h);
        if (whole && name === "rect") {
          continue;                               // the canvas behind everything
        }
        if (!found) {
          found = {x0: part.x, y0: part.y, x1: part.x + part.width, y1: part.y + part.height};
        } else {
          found.x0 = Math.min(found.x0, part.x);
          found.y0 = Math.min(found.y0, part.y);
          found.x1 = Math.max(found.x1, part.x + part.width);
          found.y1 = Math.max(found.y1, part.y + part.height);
        }
      }
      if (!found || found.x1 - found.x0 <= 0 || found.y1 - found.y0 <= 0) {
        return box;
      }
      return {x: found.x0, y: found.y0, w: found.x1 - found.x0, h: found.y1 - found.y0};
    }

    function ready() {
      const {width, height} = size();
      if (!svg || !width || !height) {
        return false;
      }
      if (!view.content || view.needsContent) {
        view.content = measureContent();
      }
      view.fitUpp = Math.max(view.content.w / width, view.content.h / height) * FIT_MARGIN || 1;
      return true;
    }

    function fit() {
      view.fitted = true;
      if (!ready()) {
        return;
      }
      view.upp = view.fitUpp;
      view.cx = view.content.x + view.content.w / 2;
      view.cy = view.content.y + view.content.h / 2;
      apply();
    }

    function zoomAt(x, y, factor) {
      if (!ready()) {
        return;
      }
      const {width, height} = size();
      const pointX = view.cx + (x - width / 2) * view.upp;
      const pointY = view.cy + (y - height / 2) * view.upp;
      const upp = clamp(view.upp / factor, view.fitUpp / MOST_IN, view.fitUpp * MOST_OUT);
      view.cx = pointX - (x - width / 2) * upp;
      view.cy = pointY - (y - height / 2) * upp;
      view.upp = upp;
      view.fitted = false;
      schedule();
    }

    function zoom(factor) {
      const {width, height} = size();
      zoomAt(width / 2, height / 2, Number(factor) || 1);
    }

    function pan(dx, dy) {
      view.cx += dx * view.upp;
      view.cy += dy * view.upp;
      view.fitted = false;
      schedule();
    }

    /* the boxes round the lit parts, in the drawing's own units */
    function litBoxes() {
      const rootMatrix = svg.getScreenCTM();
      if (!rootMatrix) {
        return null;
      }
      const toRoot = rootMatrix.inverse();
      const scale = view.content ? Math.max(view.content.w, view.content.h) : 100;
      const pad = scale * 0.006;
      const boxes = [];
      for (const node of svg.querySelectorAll("[data-ref]")) {
        const ref = node.getAttribute("data-ref");
        if (!lit.has(ref) || node.closest("[data-legend], .pv-lit, .pv-off")) {
          continue;
        }
        const outer = node.parentElement ? node.parentElement.closest("[data-ref]") : null;
        if (outer && outer.getAttribute("data-ref") === ref) {
          continue;
        }
        let box;
        try {
          box = node.getBBox();
        } catch (problem) {
          continue;
        }
        const matrix = node.getScreenCTM();
        if (!matrix || (!box.width && !box.height)) {
          continue;
        }
        const toDrawing = toRoot.multiply(matrix);
        const corners = [[box.x, box.y], [box.x + box.width, box.y], [box.x, box.y + box.height],
          [box.x + box.width, box.y + box.height]].map(([x, y]) => new DOMPoint(x, y).matrixTransform(toDrawing));
        const found = {
          ref,
          left: Math.min(...corners.map(point => point.x)) - pad,
          top: Math.min(...corners.map(point => point.y)) - pad,
          right: Math.max(...corners.map(point => point.x)) + pad,
          bottom: Math.max(...corners.map(point => point.y)) + pad,
        };
        const inside = (a, b) => a.left >= b.left - pad && a.top >= b.top - pad && a.right <= b.right + pad
          && a.bottom <= b.bottom + pad;
        const same = boxes.findIndex(other => other.ref === ref && (inside(found, other) || inside(other, found)));
        if (same < 0) {
          boxes.push(found);
        } else if (inside(boxes[same], found)) {
          boxes[same] = found;
        }
      }
      return {boxes, pad};
    }

    function centreOn(boxes) {
      const {width, height} = size();
      const left = Math.min(...boxes.map(box => box.left));
      const top = Math.min(...boxes.map(box => box.top));
      const right = Math.max(...boxes.map(box => box.right));
      const bottom = Math.max(...boxes.map(box => box.bottom));
      const wanted = Math.max((right - left) / (width * 0.45), (bottom - top) / (height * 0.45));
      view.upp = clamp(wanted, view.fitUpp / 16, view.fitUpp);
      view.cx = (left + right) / 2;
      view.cy = (top + bottom) / 2;
      view.fitted = false;
      apply();
    }

    function drawLit() {
      if (!svg) {
        return;
      }
      const old = svg.querySelector(":scope > g.pv-lit");
      if (old) {
        old.remove();
      }
      if (!lit.size) {
        litPending = false;
        return;
      }
      if (!ready()) {
        litPending = true;
        return;
      }
      const found = litBoxes();
      if (!found) {
        litPending = true;
        return;
      }
      litPending = false;
      const paper = kind === "sheet";
      const layer = document.createElementNS("http://www.w3.org/2000/svg", "g");
      layer.setAttribute("class", "pv-lit");
      layer.setAttribute("pointer-events", "none");
      for (const box of found.boxes) {
        const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
        rect.setAttribute("x", box.left);
        rect.setAttribute("y", box.top);
        rect.setAttribute("width", box.right - box.left);
        rect.setAttribute("height", box.bottom - box.top);
        rect.setAttribute("rx", found.pad);
        rect.setAttribute("fill", paper ? "#0067c0" : "#ffe14d");
        rect.setAttribute("fill-opacity", "0.16");
        rect.setAttribute("stroke", paper ? "#0067c0" : "#ffe14d");
        rect.setAttribute("stroke-width", "2.5");
        rect.setAttribute("vector-effect", "non-scaling-stroke");
        rect.setAttribute("data-lit", box.ref);
        layer.appendChild(rect);
      }
      svg.appendChild(layer);
      if (litCentre && found.boxes.length) {
        litCentre = false;
        centreOn(found.boxes);
      }
    }

    function highlight(refs, how) {
      lit = new Set((Array.isArray(refs) ? refs : refs ? [refs] : []).map(String).filter(Boolean));
      litCentre = lit.size > 0 && !(how && how.centre === false);
      drawLit();
      return [...lit];
    }

    function hide(selector, hidden) {
      if (hidden) {
        rules.set(String(selector), true);
      } else {
        rules.delete(String(selector));
      }
      applyRules();
      if (lit.size) {
        drawLit();
      }
    }

    function sameDrawing(next) {
      if (!svg || !drawing) {
        return false;
      }
      const a = drawing;
      const b = ownBox(next);
      const close = (p, q) => Math.abs(p - q) <= Math.max(Math.abs(p), Math.abs(q), 1) * 0.02;
      return svg.getAttribute("data-board") === next.getAttribute("data-board")
        && svg.hasAttribute("data-sheet") === next.hasAttribute("data-sheet")
        && close(a.x, b.x) && close(a.y, b.y) && close(a.w, b.w) && close(a.h, b.h);
    }

    function place(text) {
      const next = parse(text);
      if (!next) {
        return false;
      }
      const keep = sameDrawing(next) && !view.fitted;
      drawing = ownBox(next);
      for (const title of next.querySelectorAll(":scope > title")) {
        title.remove();                           // one tooltip for the whole picture says nothing
      }
      next.removeAttribute("width");
      next.removeAttribute("height");
      next.setAttribute("preserveAspectRatio", "xMidYMid meet");
      next.classList.add("pv-pic");
      uniqueIds(next, prefix);
      kind = next.hasAttribute("data-sheet") ? "sheet" : next.hasAttribute("data-board") ? "board" : "";
      next.setAttribute("data-kind", kind === "sheet" ? "paper" : "board");
      stage.dataset.kind = kind === "sheet" ? "sheet" : "board";
      holder.textContent = "";
      holder.appendChild(next);
      svg = next;
      applyRules();
      collectLabels();
      view.content = null;
      view.needsContent = true;
      if (keep && ready()) {
        apply();
      } else {
        fit();
      }
      drawLit();
      return true;
    }

    async function load(next) {
      if (destroyed) {
        return view;
      }
      if (typeof next === "string") {
        if (next !== current) {
          lastText = "";
        }
        current = next;
      }
      const ticket = ++loads;
      if (!current) {
        svg = null;
        holder.textContent = "";
        tools.hidden = true;
        say(opts.wait || "");
        return api;
      }
      if (!svg) {
        say(opts.wait || (stage.dataset.kind === "sheet" ? "Drawing the schematic ..." : "Drawing the board ..."));
      }
      let text = "";
      let problem = "";
      try {
        const response = await fetch(withToken(current), {cache: "no-cache"});
        if (response.ok) {
          text = await response.text();
        } else {
          problem = `${response.status} ${response.statusText}`.trim();
          try {
            problem = JSON.parse(await response.text()).error || problem;
          } catch (ignored) {
            /* not JSON */
          }
        }
      } catch (failure) {
        problem = "no answer from pcbx's server";
      }
      if (destroyed || ticket !== loads) {
        return api;
      }
      if (!problem && text === lastText && svg) {
        return api;                               // nothing changed: the view and the lit parts stay
      }
      if (!problem && !place(text)) {
        problem = "the picture is not an SVG drawing";
      }
      if (problem) {
        failed(problem);
      } else {
        placed(text);
      }
      return api;
    }

    function failed(problem) {
      error = problem;
      svg = null;
      holder.textContent = "";
      tools.hidden = true;
      lastText = "";
      const words = typeof opts.missing === "function" ? opts.missing(problem)
        : `The picture could not be drawn: ${problem}. Save the board in KiCad and press Refresh.`;
      say(words);
      if (typeof opts.onError === "function") {
        opts.onError(problem, api);
      }
    }

    function placed(text) {
      error = "";
      lastText = text;
      say("");
      tools.hidden = !opts.tools;
      if (typeof opts.onLoad === "function") {
        try {
          opts.onLoad(api);
        } catch (failure) {
          console.error(failure);
        }
      }
    }

    /* a picture given as SVG text (a tool's answer) instead of an address; "" empties the pane */
    function show(text) {
      if (destroyed) {
        return false;
      }
      loads += 1;                                 // an address still loading is forgotten
      current = "";
      if (!text) {
        svg = null;
        lastText = "";
        holder.textContent = "";
        tools.hidden = true;
        say(opts.wait || "");
        return false;
      }
      if (text === lastText && svg) {
        return true;
      }
      if (!place(text)) {
        failed("the picture is not an SVG drawing");
        return false;
      }
      placed(text);
      return true;
    }

    /* what a click points at */
    function hitOf(target) {
      const hit = {ref: "", block: "", title: ""};
      if (!svg || !target || !svg.contains(target)) {
        return hit;
      }
      const part = target.closest("[data-ref]");
      const group = target.closest("[data-block]");
      hit.ref = part ? part.getAttribute("data-ref") : "";
      hit.block = part && part.getAttribute("data-block") ? part.getAttribute("data-block")
        : group ? group.getAttribute("data-block") : "";
      let said = null;
      if (hit.ref) {
        said = part.querySelector(":scope > title");
        if (!said) {
          for (const other of svg.querySelectorAll(`[data-ref="${CSS.escape(hit.ref)}"]`)) {
            said = other.querySelector(":scope > title");
            if (said) {
              break;
            }
          }
        }
      } else if (group) {
        said = group.querySelector(":scope > title");
      }
      hit.title = said ? said.textContent.trim() : "";
      return hit;
    }

    /* ------------------------------------------------------------------ the hand and the keys */
    stage.addEventListener("wheel", event => {
      if (!svg) {
        return;
      }
      event.preventDefault();
      const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 400 : 1;
      if (event.shiftKey && !event.ctrlKey) {
        pan((event.deltaY || event.deltaX) * unit, 0);
        return;
      }
      const box = stage.getBoundingClientRect();
      zoomAt(event.clientX - box.left, event.clientY - box.top, Math.exp(-event.deltaY * unit * 0.0015));
    }, {passive: false});

    stage.addEventListener("pointerdown", event => {
      if (!svg || event.target.closest(".pv-tools")) {
        return;
      }
      press = {id: event.pointerId, x: event.clientX, y: event.clientY, cx: view.cx, cy: view.cy, moving: false};
      if (event.button === 1) {
        event.preventDefault();                   // no autoscroll on the middle button
      }
    });
    stage.addEventListener("pointermove", event => {
      if (!press || event.pointerId !== press.id) {
        return;
      }
      const dx = event.clientX - press.x;
      const dy = event.clientY - press.y;
      if (!press.moving) {
        if (Math.hypot(dx, dy) < DRAG_SLOP) {
          return;
        }
        press.moving = true;
        stage.classList.add("pv-dragging");
        try {
          stage.setPointerCapture(event.pointerId);
        } catch (ignored) {
          /* the pointer is gone */
        }
      }
      view.cx = press.cx - dx * view.upp;
      view.cy = press.cy - dy * view.upp;
      view.fitted = false;
      schedule();
    });
    const release = event => {
      if (!press || (event && event.pointerId !== press.id)) {
        return;
      }
      dragged = press.moving;
      press = null;
      stage.classList.remove("pv-dragging");
      if (dragged) {
        setTimeout(() => {
          dragged = false;
        }, 0);
      }
    };
    stage.addEventListener("pointerup", release);
    stage.addEventListener("pointercancel", release);
    stage.addEventListener("contextmenu", event => {
      if (dragged) {
        event.preventDefault();
      }
    });
    stage.addEventListener("click", event => {
      const button = event.target.closest(".pv-tools button");
      if (button) {
        const what = button.dataset.zoom;
        if (what === "fit") {
          fit();
        } else {
          zoom(what === "in" ? ZOOM_STEP : 1 / ZOOM_STEP);
        }
        return;
      }
      if (dragged || !svg || typeof opts.onPick !== "function") {
        return;
      }
      opts.onPick(hitOf(event.target), event);
    });
    stage.addEventListener("dblclick", event => {
      if (!event.target.closest(".pv-tools")) {
        fit();
      }
    });
    stage.addEventListener("keydown", event => {
      if (!svg || event.altKey || event.metaKey) {
        return;
      }
      const {width, height} = size();
      const moves = {ArrowLeft: [-width / 8, 0], ArrowRight: [width / 8, 0], ArrowUp: [0, -height / 8], ArrowDown: [0, height / 8]};
      if (event.key === "Home") {
        fit();
      } else if (event.key === "+" || event.key === "=") {
        zoom(ZOOM_STEP);
      } else if (event.key === "-" || event.key === "_") {
        zoom(1 / ZOOM_STEP);
      } else if (moves[event.key]) {
        pan(...moves[event.key]);
      } else {
        return;
      }
      event.preventDefault();
    });

    const watcher = typeof ResizeObserver === "function" ? new ResizeObserver(() => {
      if (!svg) {
        return;
      }
      const centreFirst = litCentre && lit.size;
      if (view.fitted) {
        fit();
      } else if (ready()) {
        apply();
      }
      if (litPending || centreFirst) {
        drawLit();
      }
    }) : null;
    if (watcher) {
      watcher.observe(stage);
    }

    function destroy() {
      destroyed = true;
      loads += 1;
      if (watcher) {
        watcher.disconnect();
      }
      if (frame) {
        cancelAnimationFrame(frame);
      }
      stage.remove();
      svg = null;
    }

    function parts(block) {
      if (!svg) {
        return [];
      }
      const selector = block ? `[data-ref][data-block="${CSS.escape(block)}"]` : "[data-ref]";
      return [...new Set([...svg.querySelectorAll(selector)].filter(node => !node.closest("[data-legend]"))
        .map(node => node.getAttribute("data-ref")))];
    }

    const api = {
      element: stage,
      load,
      reload: next => load(typeof next === "string" ? next : current),
      show,
      say,
      fit,
      zoom,
      highlight,
      hide,
      parts,
      destroy,
      get svg() {
        return svg;
      },
      get kind() {
        return kind;
      },
      get url() {
        return current;
      },
      get error() {
        return error;
      },
      get lit() {
        return [...lit];
      },
      get scale() {
        return view.fitUpp && view.upp ? view.fitUpp / view.upp : 1;
      },
    };
    load(url || "");
    return api;
  }

  window.pcbx = window.pcbx || {};
  window.pcbx.ui = Object.assign(window.pcbx.ui || {}, {picture});
  window.pcbxViewer = {picture};
})();
