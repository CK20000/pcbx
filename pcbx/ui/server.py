"""
pcbx.ui.server - the page's server: 127.0.0.1 only, one board, standard library only.

    url = serve(board_path, port=0)       # blocks; prints nothing itself (pcbx.ui.__main__ prints the address)

The page is pcbx/ui/static/index.html when it is there, else a small built-in page (live progress of the runs).
A token guards every request: the page is opened as /?t=<token>, which sets a SameSite cookie for what follows.
The server ends by itself after IDLE_S seconds without a request while no run of it is running.
"""
from __future__ import annotations

import json
import mimetypes
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import runs

STATIC = Path(__file__).resolve().parent / "static"
IDLE_S = 1800
FACTS_CACHE_S = 15.0


class State:
    def __init__(self, board_path, theme: str = ""):
        self.board = Path(board_path).resolve()
        self.token = secrets.token_urlsafe(16)
        self.theme = theme
        self.last_request = time.time()
        self.facts = None
        self.facts_at = 0.0
        self.lock = threading.Lock()
        self.selection = {"refs": [], "paths": [], "time": None}   # what KiCad has selected (sent by the plugin's window)


def _facts(state: State, refresh: bool) -> dict:
    with state.lock:
        if state.facts is not None and not refresh and time.time() - state.facts_at < FACTS_CACHE_S:
            return state.facts
    from . import facts
    found = facts.gather(state.board)
    with state.lock:
        state.facts, state.facts_at = found, time.time()
    return found


def _missing_refs(state: State) -> list:
    """The parts of the schematic that are not on the board (the health check's list), for the run's verdict."""
    try:
        found = _facts(state, refresh=False)
    except Exception:
        return []
    refs = []
    for item in found.get("missing") or []:
        ref = item.get("ref") if isinstance(item, dict) else str(item)
        if ref and ref not in refs:
            refs.append(ref)
    return refs


def _connections_needed(state: State):
    """The board's connections counted KiCad's way by the health check - the result's total says the same number."""
    try:
        value = (_facts(state, refresh=False).get("board") or {}).get("connections")
        return int(value) if value else None
    except Exception:
        return None


def _fab_problems(state: State, name: str) -> list:
    """BUILDER-A's api_fab.problems(board, run_dir) when it is there: problems KiCad's check does not see (part outlines
    over the board edge, parts off the board) - they join the run's one verdict."""
    try:
        from . import api_fab
        found = api_fab.problems(state.board, runs.out_root(state.board) / name)
        return list(found or [])
    except Exception:
        return []


def _open_message(path: Path, what: str) -> str:
    if what == "folder":
        return f"Opening the folder {path} in Explorer."
    return f"Opening {path.name} in KiCad - the pcbx copy in {path.parent}; your own board is not touched."


def _plain(error: BaseException) -> bool:
    """A refusal of a pcbx.ui module (PrepareError, AreaError, ValuesError ...: a ValueError raised there) is said as its
    sentence alone, with 400; everything else is a fault and keeps its name, with 500."""
    return isinstance(error, ValueError) and type(error).__module__.startswith("pcbx.ui")


def _ext(path: str):
    """pcbx.ui.api_<name> for /api/ext/<name>[/...]: a module with get(board, query) and / or post(board, body)."""
    import importlib
    import re as _re
    name = path.split("/")[3] if len(path.split("/")) > 3 else ""
    if not _re.fullmatch(r"[a-z_]+", name):
        raise ValueError(f"no such endpoint {path}")
    return importlib.import_module(f"pcbx.ui.api_{name}")


def make_handler(state: State):
    class Handler(BaseHTTPRequestHandler):
        server_version = "pcbx-ui"

        def log_message(self, *args):          # quiet: no console
            return

        # ------------------------------------------------------------------ helpers
        def _allowed(self, query) -> bool:
            if query.get("t", [""])[0] == state.token:
                return True
            cookie = self.headers.get("Cookie") or ""
            return f"pcbx={state.token}" in cookie

        def _send(self, code: int, body: bytes, kind: str, extra=None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache" if kind.startswith("image/svg") else "no-store")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data, code: int = 200) -> None:
            self._send(code, json.dumps(data, default=str).encode("utf-8"), "application/json; charset=utf-8")

        def _file(self, path: Path) -> None:
            if not path.is_file():
                self._json({"error": f"no file {path.name}"}, 404)
                return
            kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if path.suffix in (".md", ".txt", ".log", ".csv"):
                kind = "text/plain; charset=utf-8"
            self._send(200, path.read_bytes(), kind)

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            try:
                return json.loads(self.rfile.read(length).decode("utf-8"))
            except ValueError:
                return {}

        # ------------------------------------------------------------------ GET
        def do_GET(self):
            state.last_request = time.time()
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if not self._allowed(query):
                self._send(403, b"pcbx: open the page from KiCad's pcbx button (the address carries a token)", "text/plain")
                return
            path = url.path
            try:
                if path in ("/", "/index.html"):
                    page = STATIC / "index.html"
                    body = page.read_bytes() if page.is_file() else BUILT_IN.encode("utf-8")
                    cookie = f"pcbx={state.token}; Path=/; SameSite=Strict; HttpOnly"
                    self._send(200, body, "text/html; charset=utf-8", {"Set-Cookie": cookie})
                elif path.startswith("/static/"):
                    target = (STATIC / unquote(path[len("/static/"):])).resolve()
                    if STATIC.resolve() not in target.parents:
                        self._json({"error": "outside the static folder"}, 403)
                        return
                    self._file(target)
                elif path == "/api/panels":                          # the tool panels: static/panels/<name>.js, one per tool
                    folder = STATIC / "panels"
                    names = sorted(item.name for item in folder.glob("*.js")) if folder.is_dir() else []
                    self._json([f"/static/panels/{name}" for name in names])
                elif path == "/api/tabs":                            # ROUND UI-3: the notebook's tabs, static/tabs/<id>.js
                    folder = STATIC / "tabs"
                    names = sorted(item.name for item in folder.glob("*.js")) if folder.is_dir() else []
                    self._json([f"/static/tabs/{name}" for name in names])
                elif path == "/api/selection":                       # the parts selected in KiCad (window.py sends them)
                    self._json(state.selection)
                elif path == "/api/hello":
                    self._json({"board": str(state.board), "name": state.board.stem, "theme": state.theme,
                                "out": str(runs.out_root(state.board))})
                elif path == "/api/facts":
                    self._json(_facts(state, refresh=query.get("refresh", ["0"])[0] == "1"))
                elif path == "/api/runs":
                    self._json(runs.listing(state.board, missing=_missing_refs(state),
                                            extra_for=lambda name: _fab_problems(state, name),
                                            needed=_connections_needed(state)))
                elif path == "/api/run":
                    name = query.get("name", [""])[0]
                    self._json(runs.detail(state.board, name, missing=_missing_refs(state),
                                           extra=_fab_problems(state, name), needed=_connections_needed(state)))
                elif path == "/api/ai":                              # the run as one text for an AI chat (Copy for AI)
                    try:
                        found = _facts(state, refresh=False)
                    except Exception:
                        found = None
                    text = runs.ai_text(state.board, query.get("name", [""])[0], found)
                    self._send(200, text.encode("utf-8"), "text/markdown; charset=utf-8")
                elif path.startswith("/run/"):
                    pieces = unquote(path[len("/run/"):]).split("/", 1)
                    root = runs.out_root(state.board).resolve()
                    target = (root / pieces[0] / (pieces[1] if len(pieces) > 1 else "")).resolve()
                    if root not in target.parents:
                        self._json({"error": "outside the run folders"}, 403)
                        return
                    self._file(target)
                elif path.startswith("/api/ext/"):                   # a builder's own endpoints: pcbx/ui/api_<name>.py get(board, query)
                    self._json(_ext(path).get(state.board, query))
                elif path == "/api/schematic/pages":
                    try:
                        from . import schematic
                        self._json(schematic.page_list(state.board))
                    except ImportError:
                        self._json({"error": "the schematic picture is not built yet"}, 501)
                elif path in ("/api/estimate", "/api/values"):
                    command = query.get("command", ["place"])[0]
                    try:
                        if path == "/api/estimate":
                            from . import estimate
                            self._json(estimate.estimate(state.board, command))
                        else:
                            from . import values
                            self._json(values.values(state.board, command))
                    except ImportError:
                        self._json({"error": f"{path} is not built yet"}, 501)
                elif path in ("/api/board.svg", "/api/schematic.svg", "/api/blocks"):
                    self._pictures(path, query)
                else:
                    self._json({"error": f"no such address {path}"}, 404)
            except Exception as error:                     # the page says it; the server stays up
                if _plain(error):
                    self._json({"error": str(error)}, 400)
                    return
                self._json({"error": f"{type(error).__name__}: {error}"}, 500)

        def _pictures(self, path: str, query) -> None:
            name = query.get("run", [""])[0]
            folder = runs.out_root(state.board) / name if name else None
            try:
                from . import draw
            except ImportError:
                self._json({"error": "the pictures are not built yet (pcbx.ui.draw)"}, 501)
                return
            blocks = None
            if folder is not None and (folder / "blocks.json").is_file():
                blocks = json.loads((folder / "blocks.json").read_text(encoding="utf-8"))
            if path == "/api/blocks":
                self._json({"blocks": blocks, "colours": draw.block_colours(blocks) if blocks else {},
                            "legend": draw.legend(blocks) if blocks else []})
                return
            if path == "/api/board.svg":
                which = query.get("which", ["after"])[0]
                if folder is not None and folder.is_dir():          # BUILDER-B: before | after (new copper lit) | live
                    marker = draw.live_board(folder) if which == "live" else None
                    if marker is None:
                        marker = next((folder / name for name in ("run.json", "log.txt") if (folder / name).is_file()), None)
                    tag = f'"{which}-{query.get("layers", [""])[0]}-{draw.svg_version(marker)}"' if marker is not None else None
                    if tag and self.headers.get("If-None-Match") == tag:
                        self.send_response(304)
                        self.send_header("ETag", tag)
                        self.end_headers()
                        return
                    layers = [name for name in (query.get("layers", [""])[0] or "").split(",") if name] or None
                    svg = draw.run_svg(folder, which, blocks=blocks, layers=layers) if layers else draw.run_svg(folder, which, blocks=blocks)
                    self._send(200, svg.encode("utf-8"), "image/svg+xml", {"ETag": tag} if tag else None)
                    return
                self._send(200, draw.board_svg(state.board, blocks=blocks).encode("utf-8"), "image/svg+xml")
                return
            try:
                from . import schematic
            except ImportError:
                self._json({"error": "the schematic picture is not built yet (pcbx.ui.schematic)"}, 501)
                return
            page = int(query.get("page", ["0"])[0] or 0)
            try:                                                # BUILDER-B: one ETag per schematic version, page and run
                tag = f'"sch-{schematic._version_key(schematic.root_schematic(state.board))}-{page}-{name}"'
            except Exception:
                tag = None
            if tag and self.headers.get("If-None-Match") == tag:
                self.send_response(304)
                self.send_header("ETag", tag)
                self.end_headers()
                return
            svg = schematic.page_svg(state.board, page=page, blocks=blocks)
            self._send(200, svg.encode("utf-8"), "image/svg+xml", {"ETag": tag} if tag else None)

        # ------------------------------------------------------------------ POST
        def do_POST(self):
            state.last_request = time.time()
            url = urlparse(self.path)
            if not self._allowed(parse_qs(url.query)):
                self._json({"error": "no token"}, 403)
                return
            body = self._body()
            try:
                if url.path == "/api/start":
                    base = state.board
                    if body.get("input"):                           # a prepared copy (BUILDER-A's prepare) to run on
                        prepared = Path(body["input"]).resolve()
                        root = runs.out_root(state.board).resolve()
                        if root not in prepared.parents or prepared.suffix != ".kicad_pcb" or not prepared.is_file():
                            raise ValueError("the prepared copy must be a board inside this board's pcbx_out folder")
                        base = prepared
                    target = None if base == state.board else base
                    again = body.get("place_again") or "no"
                    outline = body.get("outline") or None
                    if again != "no" or outline:                    # on the prepared copy when there is one
                        from . import prepare
                        folder = runs.out_root(state.board) / f"prepared_{time.strftime('%Y%m%d_%H%M%S')}"
                        target = base
                        if outline:
                            target = prepare.outline(target, folder / "outline", float(outline["width"]), float(outline["height"]))
                        if again != "no":
                            target = prepare.place_again(target, folder / "placed_again", mode=again)
                    name = runs.start(state.board, body.get("command", "check"), body.get("time_limit"),
                                      board_override=target, label=body.get("label", ""))
                    self._json({"name": name})
                elif url.path == "/api/open":
                    folder = runs.out_root(state.board) / body.get("name", "")
                    what = "folder" if body.get("what") == "folder" else "board"
                    if not folder.is_dir():
                        self._json({"ok": False, "error": f"The run folder {folder} is not there any more.",
                                    "message": "Run again to make a new result."}, 404)
                        return
                    boards = sorted(folder.glob("*.kicad_pcb"))
                    if what == "board" and not boards:
                        self._json({"ok": False, "error": "This run left no board to open (it ended before writing one).",
                                    "message": f"Its files are in {folder}.", "path": str(folder)}, 404)
                        return
                    target = folder if what == "folder" else boards[0]
                    message = _open_message(target, what)
                    if os.environ.get("PCBX_UI_REVIEW"):     # tests and ux\kit.py: say it, start nothing
                        self._json({"ok": True, "opened": str(target), "path": str(target),
                                    "message": message + " (test mode: nothing was started)"})
                        return
                    try:
                        os.startfile(str(target))
                    except OSError as error:
                        self._json({"ok": False, "path": str(target), "error": f"Windows could not open it: {error}",
                                    "message": f"Open {target} from KiCad's File > Open."}, 500)
                        return
                    self._json({"ok": True, "opened": str(target), "path": str(target), "message": message})
                elif url.path.startswith("/api/ext/"):              # ... and post(board, body)
                    self._json(_ext(url.path).post(state.board, body))
                elif url.path == "/api/selection":
                    state.selection = {"refs": list(body.get("refs") or []), "paths": list(body.get("paths") or []),
                                       "time": time.time()}
                    self._json({"ok": True})
                elif url.path == "/api/stop":
                    self._json({"stopped": runs.stop(state.board, body.get("name", ""))})
                else:
                    self._json({"error": f"no such address {url.path}"}, 404)
            except Exception as error:
                if _plain(error):                                   # a plain reason for the person, not a trace
                    self._json({"error": str(error)}, 400)
                    return
                self._json({"error": f"{type(error).__name__}: {error}"}, 500)

    return Handler


def serve(board_path, port: int = 0, theme: str = "", ready=None) -> None:
    """Serve until idle. `ready(url, state)` is called once the socket listens."""
    state = State(board_path, theme)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    httpd.daemon_threads = True
    url = f"http://127.0.0.1:{httpd.server_address[1]}/?t={state.token}" + (f"&theme={theme}" if theme else "")
    if ready:
        ready(url, state)

    def idle_watch():
        while True:
            time.sleep(30)
            busy = any(entry["state"] == "running" for entry in runs.listing(state.board, limit=5))
            if not busy and time.time() - state.last_request > IDLE_S:
                httpd.shutdown()
                return

    threading.Thread(target=idle_watch, daemon=True).start()
    httpd.serve_forever()


# ---------------------------------------------------------------------------------------------- the built-in page
BUILT_IN = r"""<!doctype html><html><head><meta charset="utf-8"><title>pcbx</title>
<meta name="color-scheme" content="light dark">
<style>
:root{--bg:#f3f3f3;--panel:#fff;--text:#1e1e1e;--dim:#5f5f5f;--line:#d0d0d0;--accent:#0067c0;--good:#0f7b0f;--bad:#c42b1c;--warn:#9d5d00}
@media (prefers-color-scheme:dark){:root{--bg:#1e1e1e;--panel:#2b2b2b;--text:#e6e6e6;--dim:#a0a0a0;--line:#3c3c3c;--accent:#4cc2ff;--good:#6ccb5f;--bad:#ff99a4;--warn:#fce100}}
:root.light{--bg:#f3f3f3;--panel:#fff;--text:#1e1e1e;--dim:#5f5f5f;--line:#d0d0d0;--accent:#0067c0;--good:#0f7b0f;--bad:#c42b1c;--warn:#9d5d00}
:root.dark{--bg:#1e1e1e;--panel:#2b2b2b;--text:#e6e6e6;--dim:#a0a0a0;--line:#3c3c3c;--accent:#4cc2ff;--good:#6ccb5f;--bad:#ff99a4;--warn:#fce100}
body{margin:0;font:14px "Segoe UI",system-ui,sans-serif;background:var(--bg);color:var(--text)}
header{padding:12px 18px;background:var(--panel);border-bottom:1px solid var(--line);display:flex;gap:12px;align-items:center}
header b{font-size:16px} main{padding:14px 18px;display:grid;gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:12px 14px}
button{font:inherit;padding:6px 14px;border-radius:5px;border:1px solid var(--line);background:var(--panel);color:var(--text);cursor:pointer}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff} button:disabled{opacity:.5}
.bar{height:10px;background:var(--line);border-radius:5px;overflow:hidden} .bar i{display:block;height:100%;background:var(--accent);transition:width .6s}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap} .dim{color:var(--dim)} pre{white-space:pre-wrap;margin:6px 0 0;font:12px Consolas,monospace;color:var(--dim);max-height:180px;overflow:auto}
.state{font-weight:600} .done{color:var(--good)} .failed,.stopped{color:var(--bad)} .running{color:var(--accent)}
img{max-width:100%;border-radius:6px;border:1px solid var(--line)}
</style></head><body>
<header><b>pcbx</b><span id="board" class="dim"></span><span style="flex:1"></span>
<select id="limit"><option value="300">5 min</option><option value="1200" selected>20 min</option><option value="3600">1 hour</option></select>
<button onclick="go('check')">Check</button><button onclick="go('route')">Route</button>
<button onclick="go('place')">Place</button><button class="primary" onclick="go('all')">Place + route</button></header>
<main><div id="health" style="display:grid;gap:8px"><div class="card dim">Reading the board ...</div></div><div id="runs" style="display:grid;gap:12px"></div></main>
<script>
"use strict";
const theme=new URLSearchParams(location.search).get("theme"); if(theme) document.documentElement.classList.add(theme);
const esc=s=>String(s??"").replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
async function api(p,b){const r=await fetch(p,b?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)}:{});return r.json();}
async function go(c){await api("/api/start",{command:c,time_limit:+document.getElementById("limit").value});tick();}
async function stop(n){await api("/api/stop",{name:n});tick();}
function mmss(s){s=Math.round(s||0);return Math.floor(s/60)+":"+String(s%60).padStart(2,"0");}
async function tick(){
  const list=await api("/api/runs"); const box=document.getElementById("runs");
  box.innerHTML=list.length?"":'<div class="card dim">No run yet. Press a button above.</div>';
  for(const r of list.slice(0,8)){
    const p=r.progress||{}; let d=null; if(r.state==="running"||r===list[0]) d=await api("/api/run?name="+encodeURIComponent(r.name));
    box.insertAdjacentHTML("beforeend",`<div class="card"><div class="row"><b>${esc(r.command)}</b><span class="dim">${esc(r.started_at)}</span>
    <span class="state ${r.state}">${esc(r.state)}</span><span class="dim">${esc(p.stage)}${p.blocks_total?` - block ${p.blocks_done} of ${p.blocks_total}`:""}</span>
    <span style="flex:1"></span><span class="dim">${mmss(r.seconds)}${r.time_limit?" of "+mmss(r.time_limit):""}</span>
    ${r.state==="running"?`<button onclick="stop('${r.name}')">Stop</button>`:""}</div>
    <div class="bar" style="margin-top:8px"><i style="width:${p.percent||0}%"></i></div>
    <div class="dim" style="margin-top:6px">${esc(r.verdict||p.last)}</div>
    ${d&&d.log?`<pre>${esc(d.log.slice(-8).join("\n"))}</pre>`:""}
    ${r.has&&r.has["after.png"]?`<div class="row" style="margin-top:8px"><img src="/run/${r.name}/before.png" style="width:48%"><img src="/run/${r.name}/after.png" style="width:48%"></div>`:""}</div>`);
  }
}
api("/api/hello").then(h=>document.getElementById("board").textContent=h.name+".kicad_pcb");
async function health(){
  const f=await api("/api/facts"); const box=document.getElementById("health"); if(f.error){box.innerHTML=`<div class="card bad">${esc(f.error)}</div>`;return;}
  const colour={stop:"var(--bad)",warn:"var(--warn)",info:"var(--accent)",ok:"var(--good)"};
  box.innerHTML=f.items.map(i=>`<div class="card" style="border-left:4px solid ${colour[i.level]}"><b>${esc(i.title)}</b><div class="dim" style="margin-top:4px">${esc(i.text)}</div>${i.fix?`<div style="margin-top:6px">${esc(i.fix)}</div>`:""}</div>`).join("");
}
health();
tick(); setInterval(tick,1000);
</script></body></html>"""
