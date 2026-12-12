"""
pcbx.ui.api_area - AREAS IN THE PAGE (the owner's order no. 49, task A-805): the flow of the plugin's area dialog
(F1: pcbx/plugin/pcbx_kicad/areas.py) as the page's endpoint /api/ext/area - pcbx.ui.server hands the query of a GET
and the body of a POST here. Every number and sentence is the engine's (`pcbx area ...`, one JSON document each);
the plugin's own helpers turn them into the lines the dialog shows, so the page says what the dialog says.

GET  ?what=lists                 the tick lists: {"blocks": [{id, kind, sheet, parts, movable, fixed, said}],
                                 "sheets": [{name, parts, blocks, said}], "areas": [{id, name, where, drawn, extent,
                                 layers, sides, parts, polygon, selection, said, guests, last_run}], "parts": [{ref,
                                 block, sheet, fixed, class, on_board, why}], "layers", "notes", "said"}
GET  ?what=select&blocks=a,b&sheets=/x/&refs=R1      the parts a selection names (`pcbx area select`)
GET  ?what=runs                  the area runs of the board, newest first (summaries, as in ?what=run)
GET  ?what=run&name=N[&report=1] one run: {name, area, state, stage, percent, seconds, verdict, result, proven,
                                 lines (the verdict first), failing [{net, ends, said, where, line}], waits, pins,
                                 regions, ways [{way, label, said, live}], board, open_name, log; report: every line}
POST {"do": "define", "id", "name", "box": [x1, y1, x2, y2] | "box_text": "x1 y1 x2 y2" | "polygon": [[x, y], ...] |
      "drawn": true, "layers": ["F.Cu", "B.Cu"], "blocks": [...], "sheets": [...], "refs": [...], "symbols": [...]}
                                 -> {"area": its row, "guests", "lines", "file"}: `pcbx area define` writes the area
                                 into <stem>.pcbx_areas.json beside the project, as the dialog does. "drawn": the rule
                                 area pcbx:<id> drawn in KiCad gives the polygon.
POST {"do": "start", "id", "time_limit", "nudge", "grow"}     place + prove the area as a run of its own -> {"name"}
POST {"do": "again", "name", "way": "nudge" | "grow"}         prove what run <name> placed once more, with a way on
POST {"do": "stop", "name"}

A RUN is a hidden process of its own (`python -m pcbx.ui.api_area run <folder>`): it places the area (`pcbx area
place`), and where the placement stands it proves it (`pcbx area prove`, as drawn and placed unless a way on is
given). Its folder: <project>/pcbx_out/areas/<id>_<yyyymmdd_hhmmss>/ with area_run.json (the state the page reads),
area_log.txt, place.json / prove.json (the engine's documents) and the engine's run folders place/ and prove/. The
folder lies under pcbx_out/areas/, so the page's run history (pcbx.ui.runs) does not take it for a run of its own.
A refusal is raised as a plain sentence (AreaError).
"""
from __future__ import annotations

import datetime
import importlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "pcbx" / "plugin" / "pcbx_kicad"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ASK_TIMEOUT_S = 600            # `area blocks`, `list`, `select`, `define` read the project (the plugin's areas.TIMEOUT)
BEAT_S = 5.0                   # the runner says it is alive this often
LOST_S = 60.0                  # a run whose runner said nothing for this long is lost (killed with its server, the PC slept)
LOG_LINES = 120                # lines of a run's log the page gets
STATE = "area_run.json"
LOG = "area_log.txt"
BEAT = "area_beat.txt"
AREA_ID = re.compile(r"^[A-Za-z0-9_.-]+$")
_plugin = None
_lock = threading.Lock()
_cache: Dict[str, tuple] = {}


class AreaError(ValueError):
    """What was asked cannot be done; the message says why (the server answers it to the page)."""


# ------------------------------------------------------------------------------------------- the plugin's helpers
def plugin():
    """The plugin's areas.py and board_values.py, loaded without the package pcbx_kicad itself (it imports wx and
    pcbnew to register KiCad's button; these two modules import neither)."""
    global _plugin
    with _lock:
        if _plugin is None:
            name = "pcbx_ui_plugin_parts"
            package = sys.modules.get(name)
            if package is None:
                package = types.ModuleType(name)
                package.__path__ = [str(PLUGIN)]
                sys.modules[name] = package
            _plugin = types.SimpleNamespace(areas=importlib.import_module(name + ".areas"),
                                            values=importlib.import_module(name + ".board_values"))
    return _plugin


def answer_of(document: Optional[dict], said: str = "", exit_code: Optional[int] = None):
    """An engine document as the plugin's Answer (.ok, .said, .result, .warnings, .exit_code, .document)."""
    return plugin().values.Answer(document, said=said, exit_code=exit_code)


# ------------------------------------------------------------------------------------------- asking the engine
def _engine(kind: str, board, *words, timeout: float = ASK_TIMEOUT_S):
    """`pcbx area <kind> <board> ...` -> its Answer; a command that prints no document is an Answer that says why."""
    argv = [sys.executable, "-m", "pcbx", "area", kind, str(board)] + [str(word) for word in words]
    try:
        done = subprocess.run(argv, cwd=str(ROOT), capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout,
                              creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return answer_of(None, said=f"`pcbx area {kind}` did not answer within {timeout:.0f} s")
    return _answer_from(done.stdout, done.stderr, done.returncode, kind)


def _answer_from(stdout: bytes, stderr: bytes, exit_code: int, kind: str):
    text = (stdout or b"").decode("utf-8", "replace").strip()
    try:
        document = json.loads(text) if text else None
    except ValueError:
        document = None
    if document is None:
        tail = (stderr or b"").decode("utf-8", "replace").strip().splitlines()
        return answer_of(None, said=f"`pcbx area {kind}` gave no answer (exit code {exit_code})"
                                    + (": " + tail[-1] if tail else ""), exit_code=exit_code)
    return answer_of(document, exit_code=exit_code)


def _stamp(board: Path) -> tuple:
    stamps = []
    for path in [board, board.with_name(board.stem + ".pcbx_areas.json"), board.with_suffix(".kicad_sch"),
                 board.with_suffix(".kicad_pro")]:
        try:
            stat = path.stat()
            stamps.append((path.name, stat.st_mtime_ns, stat.st_size))
        except OSError:
            stamps.append((path.name, None, None))
    return tuple(stamps)


def _words(query: dict, name: str) -> List[str]:
    """A list of the query (?blocks=a,b&blocks=c) or of a body ("blocks": ["a", "b"] or "a,b")."""
    value = query.get(name) or []
    if isinstance(value, str):
        value = [value]
    found: List[str] = []
    for entry in value:
        found += [word.strip() for word in str(entry).split(",") if word.strip()]
    return found


def lists(board_path) -> dict:
    """The tick lists of the board (see the module text): `area blocks` and `area list`, side by side."""
    board = Path(board_path)
    stamp = _stamp(board)
    with _lock:
        cached = _cache.get(str(board.resolve()))
    if cached is not None and cached[0] == stamp:
        found = dict(cached[1])
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            blocks_job = pool.submit(_engine, "blocks", board)
            list_job = pool.submit(_engine, "list", board)
            blocks, listed = blocks_job.result(), list_job.result()
        helpers = plugin().areas
        table = helpers.Lists(blocks, listed)
        areas = table.area_rows()
        for row in areas:
            row["guests"] = table.guests(row["id"])
        found = {"blocks": table.block_rows(), "sheets": table.sheet_rows(), "areas": areas,
                 "parts": [{name: part.get(name) for name in ("ref", "key", "block", "sheet", "fixed", "reasons",
                                                              "class", "on_board", "why")}
                           for part in (blocks.result.get("parts") or [] if blocks.ok else [])],
                 "schematic": bool(blocks.result.get("schematic")) if blocks.ok else False,
                 "layers": _copper_layers(board), "notes": table.notes, "said": table.said,
                 "picked_how": helpers.PICKED_HOW, "default_layers": list(helpers.LAYERS)}
        if blocks.ok and listed.ok:
            with _lock:
                _cache[str(board.resolve())] = (stamp, dict(found))
    latest, judged = {}, {}
    for run in runs(board):
        latest.setdefault(run["area"], run)
        if run["state"] == "done":
            judged.setdefault(run["area"], run)
    for row in found["areas"]:
        for field, chosen in (("last_run", latest.get(row["id"])), ("last_verdict", judged.get(row["id"]))):
            row[field] = {key: chosen[key] for key in ("name", "state", "result", "verdict", "proven")} if chosen else None
    return found


def _copper_layers(board: Path) -> List[str]:
    try:
        from ..board import Board
        return list(Board.load(board).copper_layers)
    except Exception:
        return ["F.Cu", "B.Cu"]


def select(board_path, query: dict) -> dict:
    """The parts a selection names: `pcbx area select` -> its result."""
    words = plugin().areas.selection(blocks=_words(query, "blocks"), sheets=_words(query, "sheets"),
                                     symbols=_words(query, "symbols"), refs=_words(query, "refs"))
    if not words:
        return {"parts": [], "said": "nothing is ticked"}
    answer = _engine("select", board_path, *words)
    if not answer.ok:
        raise AreaError(answer.said or "pcbx could not read the selection")
    return dict(answer.result, warnings=answer.warnings)


def define(board_path, body: dict) -> dict:
    """`pcbx area define` from the page's fields (see the module text) -> {"area", "guests", "lines", "file"}."""
    helpers = plugin().areas
    area_id = str(body.get("id") or "").strip()
    if not AREA_ID.match(area_id):
        raise AreaError("an area's id is letters, digits, '_', '.' or '-' (for a rule area drawn in KiCad: the "
                        "<id> of its name pcbx:<id>)")
    corners = None
    if body.get("polygon"):
        corners = [[float(x), float(y)] for x, y in body["polygon"]]
    elif body.get("box"):
        x1, y1, x2, y2 = [float(value) for value in body["box"]]
        if x1 == x2 or y1 == y2:
            raise AreaError("the box has no width or no height")
        corners = helpers.box(x1, y1, x2, y2)
    elif body.get("box_text"):
        corners, why = helpers.typed_box(body["box_text"])
        if corners is None:
            raise AreaError(why)
    elif body.get("drawn"):
        drawn = next((row for row in lists(board_path)["areas"] if row["id"] == area_id and row["drawn"]), None)
        if drawn is None or not drawn.get("polygon"):
            raise AreaError(f"the board has no rule area named pcbx:{area_id}: draw it in KiCad (Place > Rule Area, "
                            f"name pcbx:{area_id}), save the board and press Refresh")
        corners = drawn["polygon"]
    if not corners or len(corners) < 3:
        raise AreaError("where is the area? Type a box (x1 y1 x2 y2 in mm) or draw a rule area pcbx:<id> in KiCad")
    words = plugin().areas.selection(blocks=_words(body, "blocks"), sheets=_words(body, "sheets"),
                                     symbols=_words(body, "symbols"), refs=_words(body, "refs"))
    if not words:
        raise AreaError("which parts stand in the area? Tick blocks or sheets, or name parts")
    layers = _words(body, "layers") or list(helpers.LAYERS)
    extra = ["--name", str(body["name"])] if body.get("name") else []
    answer = _engine("define", board_path, "--id", area_id, "--polygon", helpers.polygon_text(corners),
                     "--layers", ",".join(layers), *extra, *words)
    if not answer.ok:
        raise AreaError(answer.said or "pcbx did not take the area")
    guests = helpers.defined_guests(answer)
    area = answer.result.get("area") or {}
    parts = list(area.get("parts") or [])
    lines = [f"area {area_id}: {len(parts)} {'part' if len(parts) == 1 else 'parts'} ({', '.join(parts[:12])}"
             f"{' ...' if len(parts) > 12 else ''}) - {helpers.extent(area.get('polygon') or corners)}, "
             f"{', '.join(area.get('layers') or layers)}"]
    lines += helpers.guests_lines(area_id, guests)
    lines += ["Note: " + str(text) for text in answer.warnings[:5]]
    with _lock:
        _cache.pop(str(Path(board_path).resolve()), None)
    return {"area": area, "guests": guests, "lines": lines, "file": answer.result.get("file")}


# ------------------------------------------------------------------------------------------- runs
def areas_root(board_path) -> Path:
    return Path(board_path).resolve().parent / "pcbx_out" / "areas"


def _write_json(path: Path, data: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    os.replace(temporary, path)


def _read_json(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _alive(pid) -> bool:
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == 259                                     # STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    return True


def _folder_of(board_path, name: str) -> Path:
    if not name or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise AreaError(f"no area run {name!r}")
    folder = areas_root(board_path) / name
    if not (folder / STATE).is_file():
        raise AreaError(f"no area run {name!r}")
    return folder


def _new_run(board_path, area_id: str, plan: dict) -> str:
    root = areas_root(board_path)
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    name, count = f"{area_id}_{stamp}", 2
    while (root / name).exists():
        name, count = f"{area_id}_{stamp}_{count}", count + 1
    folder = root / name
    folder.mkdir()
    _write_json(folder / STATE, {"schema": 1, "name": name, "area": area_id, "board": str(Path(board_path).resolve()),
                                 "plan": plan, "state": "starting", "stage": "starting", "started": time.time(),
                                 "stage_started": time.time(), "ended": None, "pid": None, "steps": [],
                                 "verdict": "", "result": "", "proven": False})
    # the runner writes its own pid at once; one that never starts is found lost (summary) - never waited for here
    subprocess.Popen([sys.executable, "-m", "pcbx.ui.api_area", "run", str(folder)], cwd=str(ROOT),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=NO_WINDOW)
    return name


def start(board_path, body: dict) -> dict:
    """Place + prove an area as a run of its own -> {"name"}."""
    area_id = str(body.get("id") or "").strip()
    if not AREA_ID.match(area_id):
        raise AreaError("name the area to place: its id")
    known = {row["id"] for row in lists(board_path)["areas"]}
    if area_id not in known:
        raise AreaError(f"the board has no area {area_id!r}: define it first (its box or its rule area, and its parts)")
    limit = body.get("time_limit")
    plan = {"place": True, "placed_board": None, "nudge": bool(body.get("nudge")), "grow": bool(body.get("grow")),
            "time_limit": int(limit) if limit else None, "from_run": None,
            "taken": [way for way in ("nudge", "grow") if body.get(way)]}
    return {"name": _new_run(board_path, area_id, plan)}


def again(board_path, body: dict) -> dict:
    """Prove what an earlier run placed once more, with a way on (nudge | grow) -> {"name"}."""
    folder = _folder_of(board_path, str(body.get("name") or ""))
    state = _read_json(folder / STATE) or {}
    way = str(body.get("way") or "")
    if way not in ("nudge", "grow"):
        raise AreaError("a way on is 'nudge' or 'grow' (the report is the run's own: ?what=run&report=1)")
    placed = state.get("placed_board")
    if not placed or not Path(placed).is_file():
        raise AreaError(f"run {folder.name} has no placed board to prove again")
    taken = sorted(set((state.get("plan") or {}).get("taken") or []) | {way} | ({"nudge"} if way == "grow" else set()))
    plan = {"place": False, "placed_board": placed, "nudge": True, "grow": way == "grow",
            "time_limit": (state.get("plan") or {}).get("time_limit"), "from_run": folder.name, "taken": taken}
    return {"name": _new_run(board_path, state.get("area") or "", plan)}


def stop(board_path, body: dict) -> dict:
    folder = _folder_of(board_path, str(body.get("name") or ""))
    state = _read_json(folder / STATE) or {}
    pid = state.get("pid")
    if state.get("state") in ("done", "failed", "stopped"):
        return {"stopped": False, "state": state.get("state")}
    if pid and _alive(pid):
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        else:
            os.kill(int(pid), 9)
    state.update({"state": "stopped", "stage": "finished", "ended": time.time(), "result": "stopped",
                  "verdict": "stopped by you"})
    _write_json(folder / STATE, state)
    return {"stopped": True, "state": "stopped"}


def _log_lines(folder: Path, count: int = LOG_LINES) -> List[str]:
    try:
        return (folder / LOG).read_text(encoding="utf-8", errors="replace").splitlines()[-count:]
    except OSError:
        return []


def summary(folder: Path) -> dict:
    """The state of a run as the page reads it - with the runner's death noticed (state lost)."""
    state = _read_json(folder / STATE) or {}
    now = time.time()
    if state.get("state") in ("starting", "running"):
        try:
            beat = float((folder / BEAT).read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            beat = float(state.get("started") or now)
        if not _alive(state.get("pid")) or now - beat > LOST_S:
            if now - float(state.get("started") or now) > 15.0:
                state.update({"state": "failed", "stage": "finished", "result": "lost",
                              "verdict": "the run ended without a word (its process is gone)"})
    started = float(state.get("started") or now)
    ended = state.get("ended")
    seconds = (float(ended) if ended else now) - started
    plan = state.get("plan") or {}
    limit = plan.get("time_limit")
    stage = state.get("stage") or ""
    base = {"placing": 0.0, "proving": 50.0 if plan.get("place", True) else 0.0}.get(stage)
    if state.get("state") in ("done", "failed", "stopped"):
        percent = 100.0
    elif base is None:
        percent = 0.0
    else:
        share = 100.0 - base if stage == "proving" else (50.0 if plan.get("place", True) else 100.0)
        in_stage = now - float(state.get("stage_started") or started)
        percent = base + share * (min(0.95, in_stage / float(limit)) if limit else 0.5)
    return {"name": state.get("name") or folder.name, "area": state.get("area") or "", "state": state.get("state") or "",
            "stage": stage, "percent": round(percent, 1), "seconds": round(seconds, 1), "time_limit": limit,
            "started_at": datetime.datetime.fromtimestamp(started).strftime("%H:%M:%S"), "started": started,
            "verdict": state.get("verdict") or "", "result": state.get("result") or "",
            "proven": bool(state.get("proven")), "from_run": plan.get("from_run"), "taken": plan.get("taken") or [],
            "nudge": bool(plan.get("nudge")), "grow": bool(plan.get("grow"))}


def runs(board_path) -> List[dict]:
    root = areas_root(board_path)
    if not root.is_dir():
        return []
    found = [summary(folder) for folder in root.iterdir() if (folder / STATE).is_file()]
    found.sort(key=lambda entry: entry["started"], reverse=True)
    return found


def detail(board_path, name: str, report: bool = False) -> dict:
    """One run with everything the page shows of it (see the module text)."""
    helpers = plugin().areas
    folder = _folder_of(board_path, name)
    entry = summary(folder)
    state = _read_json(folder / STATE) or {}
    placed = proved = None
    lines: List[str] = []
    if (folder / "place.json").is_file():
        step = next((one for one in state.get("steps") or [] if one.get("kind") == "place"), {})
        placed = answer_of(_read_json(folder / "place.json"), said=step.get("said") or "", exit_code=step.get("exit_code"))
        lines += helpers.placed_lines(placed)
    if (folder / "prove.json").is_file():
        step = next((one for one in state.get("steps") or [] if one.get("kind") == "prove"), {})
        proved = answer_of(_read_json(folder / "prove.json"), said=step.get("said") or "", exit_code=step.get("exit_code"))
        lines = helpers.proved_lines(proved) + ([""] + lines if lines else [])
    entry.update({
        "lines": lines,
        "failing": [{key: row[key] for key in ("net", "ends", "said", "where", "reason", "line")}
                    for row in helpers.failing_rows(proved)] if proved else [],
        "waits": helpers.waits_rows(proved) if proved else [],
        "pins": helpers.pin_rows(proved) if proved else [],
        "regions": helpers.region_rows(proved) if proved else [],
        "ways": helpers.ways_on(proved, taken=entry["taken"]) if proved else [],
        "board": state.get("result_board") or state.get("placed_board") or "",
        "open_name": state.get("open_name") or "",
        "log": _log_lines(folder),
    })
    if report and proved is not None:
        entry["report"] = helpers.report_lines(proved)
    return entry


# ------------------------------------------------------------------------------------------- the runner
def _say(folder: Path, text: str) -> None:
    stamp = datetime.datetime.now().strftime("%H:%M:%S")
    with open(folder / LOG, "a", encoding="utf-8") as handle:
        handle.write(f"{stamp}  {text}\n")


def _beat(folder: Path, done: threading.Event) -> None:
    while not done.is_set():
        try:
            (folder / BEAT).write_text(str(time.time()), encoding="utf-8")
        except OSError:
            pass
        done.wait(BEAT_S)


def _step(folder: Path, state: dict, kind: str, board: str, words: List[str]):
    """One command of `pcbx area` for the run: its document into <kind>.json, its other output into the log."""
    state.update({"stage": "placing" if kind == "place" else "proving", "stage_started": time.time()})
    _write_json(folder / STATE, state)
    argv = [sys.executable, "-m", "pcbx", "area", kind, board] + [str(word) for word in words]
    _say(folder, f"pcbx area {kind} {Path(board).name} " + " ".join(str(word) for word in words))
    started = time.time()
    process = subprocess.Popen(argv, cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    stdout, stderr = process.communicate()
    for line in (stderr or b"").decode("utf-8", "replace").splitlines()[-40:]:
        if line.strip():
            _say(folder, "  " + line.rstrip())
    answer = _answer_from(stdout, stderr, process.returncode, kind)
    if answer.document is not None:
        _write_json(folder / f"{kind}.json", answer.document)
    seconds = round(time.time() - started, 1)
    state["steps"].append({"kind": kind, "exit_code": process.returncode, "seconds": seconds, "ok": answer.ok,
                           "said": answer.said})
    _say(folder, f"pcbx area {kind}: exit code {process.returncode} after {seconds} s")
    return answer


def run_job(folder) -> int:
    """The run of one area (see the module text): place, then prove where the placement stands."""
    folder = Path(folder)
    helpers = plugin().areas
    state = _read_json(folder / STATE) or {}
    plan = state.get("plan") or {}
    state.update({"state": "running", "pid": os.getpid(), "steps": []})
    _write_json(folder / STATE, state)
    done = threading.Event()
    threading.Thread(target=_beat, args=(folder, done), daemon=True).start()
    area_id, limit = state.get("area") or "", plan.get("time_limit")
    timed = ["--time-limit", str(int(limit))] if limit else []
    try:
        placed_board = plan.get("placed_board")
        if plan.get("place", True):
            placed = _step(folder, state, "place", state["board"], ["--id", area_id, "--out", str(folder / "place")] + timed)
            lines = helpers.placed_lines(placed)
            for line in lines:
                _say(folder, line)
            placed_board = helpers.result_board(placed)
            if not helpers.stands(placed):
                state.update({"state": "done", "result": "not_placed", "verdict": lines[0] if lines else "not placed",
                              "placed_board": placed_board or None, "open_name": f"areas/{folder.name}/place"})
                _say(folder, helpers.NO_PROOF_FOLLOWS)
                return 1
            state.update({"placed_board": placed_board, "open_name": f"areas/{folder.name}/place"})
        proved = _step(folder, state, "prove", placed_board,
                       helpers.prove_words(area_id, folder / "prove", nudge=plan.get("nudge"), grow=plan.get("grow")) + timed)
        lines = helpers.proved_lines(proved)
        for line in lines:
            _say(folder, line)
        result = ("proven" if helpers.proven(proved) else "waits_for_vias" if helpers.waits_for_vias(proved)
                  else "not_proven" if proved.ok else "failed")
        state.update({"state": "done" if proved.ok else "failed", "result": result, "proven": result == "proven",
                      "verdict": lines[0] if lines else "", "placed_board": placed_board,
                      "result_board": helpers.result_board(proved) or None,
                      "open_name": f"areas/{folder.name}/prove" if helpers.result_board(proved) else state.get("open_name")})
        return 0 if result == "proven" else 1
    except Exception as error:                                       # the run says why it ended, never silently
        state.update({"state": "failed", "result": "failed", "verdict": f"{type(error).__name__}: {error}"})
        _say(folder, f"FAILED: {type(error).__name__}: {error}")
        return 4
    finally:
        done.set()
        state.update({"stage": "finished", "ended": time.time()})
        current = _read_json(folder / STATE) or {}
        if current.get("state") != "stopped":                         # a Stop of the page stands
            _write_json(folder / STATE, state)


# ------------------------------------------------------------------------------------------- the pictures
def picture(board_path, name: str = "") -> dict:
    """{"svg", "area", "parts"}: without a run, the board as saved with every area drawn on it (the page drags a
    new box on the same mm coordinates); with a run, the board it placed (proved) with ITS area drawn and the
    area's parts lit - where the parts went (P18)."""
    from . import draw
    known = {}
    try:
        known = {str(area.get("id")): area for area in lists(board_path).get("areas") or []}
    except Exception:
        known = {}
    if not name:
        svg = draw.board_svg(board_path, legend=False)
        return {"svg": draw.area_overlay(svg, [{"id": key, "polygon": area.get("polygon")}
                                               for key, area in known.items()]), "area": "", "parts": []}
    folder = _folder_of(board_path, name)
    state = _read_json(folder / STATE) or {}
    area_id = str(state.get("area") or "")
    board = state.get("result_board") or state.get("placed_board")
    area = known.get(area_id) or {}
    parts = [str(ref) for ref in area.get("parts") or []]
    if not board or not Path(board).is_file():
        return {"svg": draw.message_svg("this run has placed nothing yet"), "area": area_id, "parts": parts}
    svg = draw.board_svg(board, highlight=parts or None, legend=False, edge="over")   # others: not its business
    return {"svg": draw.area_overlay(svg, [{"id": area_id, "polygon": area.get("polygon"), "lit": True}]),
            "area": area_id, "parts": parts}


# ------------------------------------------------------------------------------------------- the endpoint
def get(board_path, query: dict):
    what = (query.get("what") or ["lists"])[0]
    if what == "picture":
        return picture(board_path, (query.get("name") or [""])[0])
    if what == "lists":
        return lists(board_path)
    if what == "select":
        return select(board_path, query)
    if what == "runs":
        return runs(board_path)
    if what == "run":
        return detail(board_path, (query.get("name") or [""])[0], report=(query.get("report") or ["0"])[0] == "1")
    raise AreaError(f"?what= is lists, select, runs, run or picture - not {what!r}")


def post(board_path, body: dict):
    do = str(body.get("do") or "")
    if do == "define":
        return define(board_path, body)
    if do == "start":
        return start(board_path, body)
    if do == "again":
        return again(board_path, body)
    if do == "stop":
        return stop(board_path, body)
    raise AreaError(f"\"do\" is define, start, again or stop - not {do!r}")


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 2 and argv[0] == "run":
        return run_job(argv[1])
    print("usage: python -m pcbx.ui.api_area run <run folder>   (started by the page's server)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
