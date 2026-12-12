"""
pcbx.ui.runs - the runs of one board for the page: started as hidden processes, watched through the log they write,
stopped on request. Standard library only.

    runs.start(board, "place", time_limit=300)  -> the run's name (its folder under <project>/pcbx_out/)
    runs.listing(board)                          -> [summary of every run folder, newest first]
    runs.detail(board, name)                     -> the summary + the log's last lines + run.json + report.md
    runs.stop(board, name)                       -> True when the process of that run was ended

Progress is read from <run>/log.txt (pcbx.run.Run.log writes one line per step): the blocks of `place` / `all`
("N blocks in this order", "<block>: LOCKED"), the routing ("route: ..."), the judge ("gate asked") and the end
("exit code N"). Where a command says less, the time against its limit carries the bar.
"""
from __future__ import annotations

import datetime
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
OUT_FOLDER = "pcbx_out"
COMMANDS = ("check", "rules", "route", "place", "all")
TIMED = ("route", "place", "all")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STOPPED_FILE = "STOPPED_BY_YOU.txt"
LOG_LINE = re.compile(r"^\d\d:\d\d:\d\d\s+([\d.]+)s\s+(.*)$")
_processes: Dict[str, subprocess.Popen] = {}       # run folder -> the process this server started
_lock = threading.Lock()


def out_root(board_path) -> Path:
    return Path(board_path).resolve().parent / OUT_FOLDER


def engine_python() -> str:
    candidate = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(candidate) if candidate.is_file() else sys.executable


def start(board_path, command: str, time_limit: Optional[float] = None, board_override=None, label: str = "") -> str:
    """Start `pcbx <command>` on the board (or on a prepared copy: board_override) hidden; returns the run's name."""
    if command not in COMMANDS:
        raise ValueError(f"unknown command {command!r}")
    root = out_root(board_path)
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"{command}_{stamp}"
    counter = 2
    while (root / name).exists() or (root / f"{name}.log").exists():
        name = f"{command}_{stamp}_{counter}"
        counter += 1
    out = root / name
    target = Path(board_override or board_path)
    argv = [engine_python(), "-m", "pcbx", command, str(target), "--out", str(out), "-v"]
    if command in TIMED and time_limit:
        argv += ["--time-limit", str(int(time_limit))]
    log = open(root / f"{name}.log", "w", encoding="utf-8")
    log.write(json.dumps({"argv": argv, "started": time.time(), "time_limit": time_limit, "label": label}) + "\n")
    log.flush()
    process = subprocess.Popen(argv, cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               creationflags=NO_WINDOW)
    with _lock:
        _processes[str(out)] = process
        _limits[str(out)] = (time.time(), float(time_limit) if (command in TIMED and time_limit) else None)
    _ensure_watchdog()
    return name


GRACE_MIN_S = 30.0
_limits: Dict[str, tuple] = {}                    # run folder -> (started, time limit or None)
_watchdog_thread: Optional[threading.Thread] = None


def grace_s(time_limit) -> float:
    """How long past its limit a run may take to write its result before the server ends it."""
    return max(GRACE_MIN_S, 0.1 * float(time_limit or 0))


def _end_tree(pid: int, out: Path, note: str) -> None:
    """Write why the run ended, then end the engine and everything it started (kicad-cli, routers)."""
    try:
        out.mkdir(parents=True, exist_ok=True)
        (out / STOPPED_FILE).write_text(note + "\n", encoding="utf-8")
    except OSError:
        pass
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, stdin=subprocess.DEVNULL,
                       creationflags=NO_WINDOW)
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass


def _watch() -> None:
    while True:
        time.sleep(2.0)
        with _lock:
            watched = [(out, _processes.get(out), _limits.get(out)) for out in list(_limits)]
        for out, process, limits in watched:
            if process is None or process.poll() is not None or not limits or not limits[1]:
                continue
            started, limit = limits
            if time.time() - started > limit + grace_s(limit):
                _end_tree(process.pid, Path(out), f"stopped at the time limit ({int(limit)} s) at "
                                                  f"{datetime.datetime.now():%H:%M:%S}")


def _ensure_watchdog() -> None:
    global _watchdog_thread
    with _lock:
        if _watchdog_thread is None or not _watchdog_thread.is_alive():
            _watchdog_thread = threading.Thread(target=_watch, name="pcbx-ui-time-limit", daemon=True)
            _watchdog_thread.start()


def _pids_of(out: Path) -> List[int]:
    """Processes whose command line names this run's folder (a run this server did not start, or a lost handle)."""
    if os.name != "nt":
        return []
    folder = str(out).replace("'", "''")
    script = (f"Get-CimInstance Win32_Process | Where-Object {{ $_.CommandLine -and $_.CommandLine.Contains('{folder}') }}"
              " | ForEach-Object { $_.ProcessId }")
    try:
        found = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                               text=True, timeout=20, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(token) for token in found.stdout.split() if token.isdigit() and int(token) != os.getpid()]


def stop(board_path, name: str) -> bool:
    """End the run now: its process tree (taskkill /T), found by its handle or by its folder on the command line."""
    out = out_root(board_path) / name
    note = f"stopped by you at {datetime.datetime.now():%H:%M:%S}"
    with _lock:
        process = _processes.get(str(out))
    if process is not None and process.poll() is None:
        _end_tree(process.pid, out, note)
        return True
    pids = _pids_of(out)
    for pid in pids:
        _end_tree(pid, out, note)
    return bool(pids)


def _head(log_path: Path) -> dict:
    try:
        with open(log_path, encoding="utf-8", errors="replace") as handle:
            first = handle.readline()
        return json.loads(first) if first.startswith("{") else {}
    except (OSError, ValueError):
        return {}


def _read_lines(path: Path) -> List[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


STAGES = {
    "place": ("Reading the board", "Placing parts", "Routing", "Checking with KiCad", "Writing the result"),
    "all": ("Reading the board", "Placing parts", "Routing", "Checking with KiCad", "Writing the result"),
    "route": ("Reading the board", "Routing", "Checking with KiCad", "Writing the result"),
    "check": ("Reading the board", "Checking"),
    "rules": ("Reading the board", "Working out the rules"),
}
STAGE_WEIGHT = {"Reading the board": 5, "Placing parts": 55, "Routing": 30, "Checking with KiCad": 7,
                "Writing the result": 3, "Checking": 95, "Working out the rules": 95}
_GROUP = re.compile(r"^([A-Z]+\d+)_([A-Za-z0-9]+)$")


def group_name(raw: str) -> str:
    """The group's name as the pictures and the legend say it (pcbx.ui.draw.block_title): one group, one name."""
    try:
        from .draw import block_title
        return block_title(raw)
    except Exception:
        found = _GROUP.match(raw or "")
        return f"Group around {found.group(1)}" if found else f"Group {raw}"


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def notices_of(lines: List[str], limit: int = 6) -> List[dict]:
    """What a person should know while the run goes on - in plain words, newest first."""
    found: List[dict] = []
    seen = set()
    for raw in lines:
        match = LOG_LINE.match(raw)
        text = match.group(2) if match else raw
        notice = None
        hurry = re.match(r"([^\s:]+): PLACED IN A HURRY", text)
        refused = re.match(r"([^\s:]+): (NOT LOCKED|not locked)", text)
        if hurry:
            notice = ("warn", f"{_cap(group_name(hurry.group(1)))} was placed quickly because time was short; "
                              f"its routing is not proven.")
        elif refused:
            notice = ("warn", f"{_cap(group_name(refused.group(1)))} could not be proven routable - pcbx goes on "
                              f"with the next group.")
        elif _LAST_STAGE.search(text):
            notice = ("warn", plain(text) + ".")
        elif "time limit is too near" in text:
            notice = ("warn", "The time limit is used up - pcbx is finishing what it can.")
        elif text.startswith("Traceback") or re.match(r"(error|ERROR)\b", text):
            notice = ("stop", "pcbx hit an error - open the log for the details.")
        if notice and notice[1] not in seen:
            seen.add(notice[1])
            found.append({"level": notice[0], "text": notice[1]})
    return list(reversed(found))[:limit]


def progress(command: str, lines: List[str], seconds: float, time_limit: Optional[float], finished: bool) -> dict:
    """The bar follows the STAGES of the run (reading, placing the groups, routing the nets, KiCad's check, writing),
    not the clock; the ETA comes from the work done so far and is capped by the time limit; notices are plain lines."""
    names = STAGES.get(command, STAGES["check"])
    index, total, done, last = 0, 0, set(), ""
    nets_total, nets = 0, {}

    def reach(stage: str) -> int:
        return max(index, names.index(stage)) if stage in names else index

    for raw in lines:
        found = LOG_LINE.match(raw)
        text = found.group(2) if found else raw
        last = text or last
        blocks = re.match(r"place: (\d+) blocks in this order", text)
        if blocks:
            total = int(blocks.group(1))
            index = reach("Placing parts")
        locked = re.match(r"([^\s:]+): (LOCKED|NOT LOCKED|not locked|taken back for good|PLACED IN A HURRY)", text)
        if locked:
            done.add(locked.group(1))
        plan = re.match(r"route: (\d+) connections, (\d+) nets", text)
        if plan:
            nets_total = int(plan.group(2))
            index = reach("Routing")
        one = re.match(r"route (\S+): (\d+) of (\d+) connections", text)
        if one:
            nets[one.group(1)] = int(one.group(2))
            index = reach("Routing")
        elif text.startswith("route:"):
            index = reach("Routing")
        if text.startswith("gate asked") or text.startswith("the judge") or text.startswith("gate ("):
            index = reach("Checking with KiCad") if "Checking with KiCad" in names else reach("Checking")
        if text.startswith("exit code"):
            index = len(names) - 1
    stage = names[index]
    if stage == "Placing parts" and total:
        within = min(1.0, len(done) / total)
    elif stage == "Routing" and nets_total:
        within = min(1.0, len(nets) / nets_total)
    else:
        within = 0.4
    weights = [STAGE_WEIGHT.get(name, 10) for name in names]
    percent = 100.0 * (sum(weights[:index]) + weights[index] * within) / sum(weights)
    percent = min(percent, 99.0)
    eta = None
    if not finished and seconds > 10 and percent >= 3.0:
        eta = seconds * (100.0 - percent) / percent
        if time_limit:
            eta = min(eta, max(0.0, float(time_limit) + grace_s(time_limit) - seconds))
        eta = 5 * round(eta / 5)
    stages = [{"name": name, "state": "done" if i < index else ("now" if i == index else "todo")}
              for i, name in enumerate(names)]
    if finished:
        percent, stage = 100.0, "Finished"
        stages = [{"name": name, "state": "done"} for name in names]
    return {"percent": round(percent, 1), "stage": stage, "stage_index": index, "stages": stages,
            "blocks_done": len(done), "blocks_total": total, "nets_done": len(nets), "nets_total": nets_total,
            "connections_done": sum(nets.values()), "elapsed_s": round(seconds, 1), "eta_s": eta,
            "time_limit_s": time_limit, "notices": notices_of(lines), "last": plain(last)[-240:], "stopping": False}


def summary(board_path, name: str) -> dict:
    root = out_root(board_path)
    out = root / name
    log_path = root / f"{name}.log"
    head = _head(log_path)
    command = name.split("_")[0]
    run_json = out / "run.json"
    check_json = out / "check.json"
    with _lock:
        process = _processes.get(str(out))
    alive = process is not None and process.poll() is None
    started = head.get("started") or (log_path.stat().st_mtime if log_path.exists() else (out.stat().st_ctime if out.exists() else time.time()))
    record: dict = {}
    exit_code = None
    if run_json.is_file():
        try:
            record = json.loads(run_json.read_text(encoding="utf-8"))
            exit_code = record.get("exit_code")
        except ValueError:
            record = {}
    elif check_json.is_file() and not alive:
        exit_code = 0
    if process is not None and process.poll() is not None and exit_code is None:
        exit_code = process.returncode
    if alive:
        state = "running"
    elif (out / STOPPED_FILE).is_file():
        state = "stopped"
    elif exit_code in (0, 1):
        state = "done"
    elif exit_code is None and log_path.exists() and time.time() - log_path.stat().st_mtime < 20:
        state = "running"
    else:
        state = "failed" if exit_code not in (None,) else "unknown"
    if state == "running":
        seconds = time.time() - started
    else:
        seconds = float(record.get("seconds") or 0.0) or max(0.0, (out / "log.txt").stat().st_mtime - started if (out / "log.txt").exists() else 0.0)
    time_limit = head.get("time_limit") or (record.get("options") or {}).get("time_limit")
    lines = _read_lines(out / "log.txt")
    verdict = ""
    for line in reversed(lines):
        if "exit code" in line:
            verdict = LOG_LINE.match(line).group(2) if LOG_LINE.match(line) else line
            break
    return {"name": name, "command": command, "state": state, "exit_code": exit_code, "started": started,
            "started_at": datetime.datetime.fromtimestamp(started).strftime("%H:%M:%S"), "seconds": round(seconds, 1),
            "time_limit": time_limit, "label": head.get("label") or "", "verdict": verdict,
            "progress": dict(progress(command, lines, seconds, time_limit, state in ("done", "failed", "stopped")),
                             stopping=alive and (out / STOPPED_FILE).is_file()),
            "stopped_by": (("time limit" if "time limit" in (out / STOPPED_FILE).read_text(encoding="utf-8", errors="replace")
                            else "user") if (out / STOPPED_FILE).is_file() else None),
            "has": {name: (out / name).is_file() for name in ("before.png", "after.png", "report.md", "run.json",
                                                              "blocks.json", "check.json")}}


def _csv_rows(path: Path, limit: int = 200) -> List[dict]:
    import csv
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))[:limit]
    except OSError:
        return []


def result_of(record: Optional[dict], out: Path) -> Optional[dict]:
    """The numbers a person reads first, from run.json: placed, routed, KiCad's DRC, copper, time."""
    if not isinstance(record, dict) or not record:
        return None

    def as_dict(value) -> dict:                       # a field of run.json may be a sentence where nothing was judged
        return value if isinstance(value, dict) else {}

    placement = as_dict(record.get("placement"))
    drc = as_dict(as_dict(as_dict(record.get("gate_detail")).get("drc")).get("after"))
    total = record.get("connections_total")
    open_count = record.get("connections_open")
    routed = None
    if isinstance(total, int) and total > 0 and isinstance(open_count, int):
        routed = round(100.0 * (total - open_count) / total, 1)
    items = as_dict(record.get("new_items"))
    boards = sorted(path.name for path in out.glob("*.kicad_pcb"))
    return {
        "exit_code": record.get("exit_code"), "seconds": record.get("seconds"),
        "placed": placement.get("placed"), "to_place": placement.get("to_place"),
        "over_a_limit": placement.get("over_a_limit") or [], "blocks": placement.get("blocks"),
        "connections_total": total, "connections_open": open_count, "routed_percent": routed,
        "nets_open": record.get("nets_open") or [],
        "drc_errors": drc.get("errors"), "drc_errors_by_type": drc.get("errors_by_type") or {},
        "drc_unconnected": drc.get("unconnected"),
        "tracks": len(items.get("tracks") or []) if isinstance(items.get("tracks"), list) else items.get("tracks"),
        "vias": len(items.get("vias") or []) if isinstance(items.get("vias"), list) else items.get("vias"),
        "moved_parts": record.get("moved_parts") or [], "gate_ok": as_dict(record.get("gate")).get("ok"),
        "gate": record.get("gate") if isinstance(record.get("gate"), str) else None, "command": record.get("command"),
        "deviations": _csv_rows(out / "deviations.csv"), "open_nets": _csv_rows(out / "open_nets.csv"),
        "board": boards[0] if boards else None,
        "time_limit": (as_dict(record.get("options")).get("time_limit")),
        "drc_errors_before": as_dict(as_dict(as_dict(record.get("gate_detail")).get("drc")).get("before")).get("errors"),
    }


_judged_cache: Dict[str, tuple] = {}             # run folder -> (run.json mtime, stop-note mtime, missing, judged)


def judged(board_path, entry: dict, missing: Optional[List[str]] = None, extra_for=None,
           needed: Optional[int] = None) -> Optional[dict]:
    """{level, title} of a finished run - the same words as its Result's verdict (ROUND UI-2: the Earlier runs list
    never says 'Done' for a run the Result calls Not ready). Cached per run.json."""
    if entry.get("state") == "running" or entry.get("command") not in TIMED:
        return None
    out = out_root(board_path) / entry["name"]
    run_json, note = out / "run.json", out / STOPPED_FILE
    key = (run_json.stat().st_mtime if run_json.is_file() else 0.0, note.stat().st_mtime if note.is_file() else 0.0,
           tuple(missing or ()), needed)
    cached = _judged_cache.get(str(out))
    if cached and cached[0] == key:
        return cached[1]
    try:
        record = json.loads(run_json.read_text(encoding="utf-8")) if run_json.is_file() else None
    except ValueError:
        record = None
    lite = {"name": entry["name"], "state": entry.get("state"), "command": entry.get("command"),
            "exit_code": entry.get("exit_code"), "time_limit": entry.get("time_limit"), "log": [],
            "result": result_of(record, out)}
    extra = None
    if extra_for is not None:
        try:
            extra = extra_for(entry["name"])
        except Exception:
            extra = None
    honest(lite, out, missing=missing, extra=extra, needed=needed)
    found = ((lite.get("result") or {}).get("verdict")) or None
    value = {"level": found["level"], "title": found["title"]} if found else None
    _judged_cache[str(out)] = (key, value)
    return value


def listing(board_path, limit: int = 30, missing: Optional[List[str]] = None, extra_for=None,
            needed: Optional[int] = None) -> List[dict]:
    root = out_root(board_path)
    if not root.is_dir():
        return []
    names = set()
    for path in root.iterdir():
        if path.is_dir() and ((path / ".pcbx_run").exists() or (path / "log.txt").exists() or (root / f"{path.name}.log").exists()):
            names.add(path.name)
        elif path.suffix == ".log" and path.stem.split("_")[0] in COMMANDS:
            names.add(path.stem)
    found = [summary(board_path, name) for name in names]
    found.sort(key=lambda entry: entry["started"], reverse=True)
    found = found[:limit]
    for entry in found:
        try:
            entry["judged"] = judged(board_path, entry, missing=missing, extra_for=extra_for, needed=needed)
        except Exception:                                  # a broken old run folder must not break the list
            entry["judged"] = None
    return found


def detail(board_path, name: str, lines: int = 300, missing: Optional[List[str]] = None,
           extra: Optional[List[dict]] = None, needed: Optional[int] = None) -> dict:
    entry = summary(board_path, name)
    out = out_root(board_path) / name
    entry["log"] = _read_lines(out / "log.txt")[-lines:]
    entry["output"] = _read_lines(out_root(board_path) / f"{name}.log")[-60:]
    for key, file_name in (("run", "run.json"), ("check", "check.json")):
        try:
            entry[key] = json.loads((out / file_name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            entry[key] = None
    try:
        entry["report_md"] = (out / "report.md").read_text(encoding="utf-8")
    except OSError:
        entry["report_md"] = ""
    entry["files"] = sorted(path.name for path in out.iterdir() if path.is_file()) if out.is_dir() else []
    entry["result"] = result_of(entry.get("run"), out)
    honest(entry, out, missing=missing, extra=extra, needed=needed)
    return entry


def honest(entry: dict, out: Path, missing: Optional[List[str]] = None, extra: Optional[List[dict]] = None,
           needed: Optional[int] = None) -> dict:
    """ROUND UI-2: the counters made to agree, the open connections grouped, deviations in plain words, and ONE verdict."""
    result = entry.get("result")
    if result is not None:
        total, open_count = result.get("connections_total"), result.get("connections_open")
        if isinstance(total, int) and isinstance(open_count, int):
            # the engine's fallback may count one connection less than KiCad leaves open; the health check counts
            # KiCad's way (needed): the same total before and after the run
            total = max(total, open_count, needed or 0)
            result["connections_total"] = total
            result["connections_routed"] = total - open_count
            result["routed_percent"] = round(100.0 * (total - open_count) / total, 1) if total else None
        rows = result.get("deviations") or []
        result["deviations_plain"] = [plain_deviation(row) for row in rows]
        skipped = [item["plain"] for item in result["deviations_plain"] if not item["part"] and "time ran out" in item["plain"]]
        result["routing_skipped"] = skipped[0].rstrip(".") if skipped else None
        result["open_groups"] = group_open(result.get("open_nets") or [])
        board_file = out / result["board"] if result.get("board") else None
        absent = [ref for ref in (missing or []) if ref not in refs_on_board(board_file, list(missing or []))]
        result["missing_parts"] = absent
        if absent and isinstance(result.get("to_place"), int):
            result["to_place_with_missing"] = result["to_place"] + len(absent)
        stopped_by = None
        stop_note = out / STOPPED_FILE
        if stop_note.is_file():
            note = stop_note.read_text(encoding="utf-8", errors="replace")
            stopped_by = "time limit" if "time limit" in note else "user"
        result["stopped_by"] = stopped_by
        result["verdict"] = verdict(result, entry.get("state", ""), entry.get("command", ""), missing=absent,
                                    extra=extra, stopped_by=stopped_by, log_tail=entry.get("log", [])[-5:])
    elif entry.get("state") in ("failed", "unknown", "stopped") and entry.get("command") in TIMED:
        entry["result"] = {"verdict": verdict({"exit_code": entry.get("exit_code"), "time_limit": entry.get("time_limit")},
                                              "failed" if entry.get("state") != "stopped" else "stopped",
                                              entry.get("command", ""), log_tail=entry.get("log", [])[-5:],
                                              stopped_by="user" if entry.get("state") == "stopped" else None)}
    return entry


def ai_text(board_path, name: str, facts: Optional[dict] = None) -> str:
    """One Markdown text to paste into an AI chat: the board's health, the run's result, its deviations, its open nets,
    the end of its log and its report - what a person would otherwise collect from five files."""
    entry = detail(board_path, name, lines=60)
    result = entry.get("result") or {}
    out = [f"# pcbx {entry['command']} on {Path(board_path).name} ({entry['started_at']}, {entry['state']}, "
           f"exit {entry.get('exit_code')})", ""]
    if facts:
        out.append("## The board before the run (pcbx's health check)")
        for item in facts.get("items", []):
            out.append(f"- [{item['level']}] {item['title']}: {item['text']}" + (f" FIX: {item['fix']}" if item.get("fix") else ""))
        out.append("")
    if result:
        out.append("## Result")
        for key in ("placed", "to_place", "connections_total", "connections_open", "routed_percent", "drc_errors",
                    "drc_unconnected", "tracks", "vias", "seconds", "over_a_limit"):
            out.append(f"- {key}: {result.get(key)}")
        if result.get("drc_errors_by_type"):
            out.append(f"- drc_errors_by_type: {result['drc_errors_by_type']}")
        out.append("")
        if result.get("deviations"):
            out.append("## Deviations")
            for row in result["deviations"][:40]:
                out.append(f"- {row.get('stage')} {row.get('net_or_part')} {row.get('kind')}: {row.get('reason')} ({row.get('value')})")
            out.append("")
        if result.get("open_nets"):
            out.append("## Open nets")
            for row in result["open_nets"][:40]:
                out.append("- " + ", ".join(f"{key}={value}" for key, value in row.items() if value))
            out.append("")
    out.append("## The end of the log")
    out.extend("    " + line for line in entry.get("log", [])[-40:])
    if entry.get("report_md"):
        out += ["", "## report.md", "", entry["report_md"]]
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------------------------------
# ROUND UI-2 (X-821): one honest verdict, counters that agree, plain sentences instead of the engine's own words.
TIME_LIMIT_STEPS = (300, 1200, 3600)
_LAST_STAGE = re.compile(r"the last stage is not started: (\d+) s of the time limit are left and its own end needs (\d+) s")
_BULK = re.compile(r"bulk:([^:\s]+):\d+\s+([\d.]+)")
_CODES = re.compile(r"\s*\((?:[A-Z]{1,2}-\d{2,4}[\w-]*)(?:[,;][^)]*)?\)|\b(?:D|N|K|L|HR-[A-Z]+)-\d{2,4}\b")
_BLOCKERS = {
    "ends_free_no_path": "no free path was found between its ends",
    "blocked_by_part": "a part stands in the way",
    "blocked_by_track": "other copper stands in the way",
    "no_layer": "no layer was free for it",
}


def next_time_limit(current) -> int:
    """The next of the page's time limits above `current` (seconds); twice the current beyond the last one."""
    current = float(current or 0)
    for step in TIME_LIMIT_STEPS:
        if step > current * 1.2:
            return step
    return int(max(current * 2, TIME_LIMIT_STEPS[-1]))


def minutes_text(seconds) -> str:
    seconds = float(seconds or 0)
    if seconds < 90:
        return f"{int(round(seconds))} seconds"
    minutes = int(round(seconds / 60.0))
    return "1 minute" if minutes == 1 else f"{minutes} minutes"


def plain(text: str) -> str:
    """An engine sentence in a user's words; rule numbers and codes taken out."""
    text = str(text or "").strip()
    found = _LAST_STAGE.search(text)
    if found:
        return (f"Routing was skipped: the time ran out ({found.group(1)} s were left, routing needs about "
                f"{found.group(2)} s)")
    text = text.replace("stands over a limit of the owner's placement rules", "stands outside your placement rules")
    text = text.replace("owner's", "your").replace("the judge", "KiCad's design check").replace("gate passed",
                                                                                               "KiCad's design check: no errors")
    text = text.replace("not laid:", "not routed:")
    text = _CODES.sub("", text)
    text = re.sub(r"\bby\s*:", "by a rule:", text)
    text = re.sub(r"\(\s*[:;,]\s*", "(", text)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"\b([a-z]+(?:_[a-z]+)+)\b", lambda found: found.group(1).replace("_", " "), text)
    return re.sub(r"\s{2,}", " ", text).strip(" -;,")


def plain_deviation(row: dict) -> dict:
    """One row of deviations.csv as a sentence a person can act on (+ the raw row in `details`)."""
    part = (row.get("net_or_part") or "").strip()
    reason = row.get("reason") or ""
    value = row.get("value") or ""
    limit = (row.get("limit") or "").strip()
    sentence = ""
    bulk = _BULK.search(value)
    if row.get("kind") == "part_move" and bulk:
        anchor, distance = bulk.group(1), float(bulk.group(2))
        sentence = f"{part} sits {distance:.1f} mm from {anchor}, the main part of its group"
        sentence += f" (your rule: within {limit} mm)" if limit else ""
        sentence += "; no closer free place was found."
    elif _LAST_STAGE.search(reason):
        sentence = plain(reason) + "."
    else:
        sentence = (f"{part}: " if part and part != "*" else "") + plain(reason or row.get("item") or "") + "."
    details = [f"{key}={value}" for key, value in row.items() if value and key != "time"]
    return {"part": part if part != "*" else "", "plain": sentence, "details": details}


def group_open(rows: List[dict]) -> List[dict]:
    """open_nets.csv rows grouped by their reason: one line per reason with its count, not 19 copies of a sentence."""
    groups: Dict[str, dict] = {}
    for row in rows:
        reason = plain(row.get("blocker") or "") if row.get("blocker") else ""
        if not reason or len(reason) > 160:
            reason = _BLOCKERS.get(row.get("blocker_class") or "", reason or "not routed")
        group = groups.setdefault(reason, {"reason": reason[:1].upper() + reason[1:], "count": 0, "nets": [], "items": []})
        group["count"] += 1
        net = row.get("net") or "?"
        if net not in group["nets"]:
            group["nets"].append(net)
        if len(group["items"]) < 60:
            group["items"].append({"net": net, "from": row.get("end_a"), "to": row.get("end_b"),
                                   "gap_mm": row.get("gap_mm"), "layer": row.get("layer_a")})
    return sorted(groups.values(), key=lambda group: -group["count"])


def refs_on_board(board_file: Optional[Path], refs: List[str]) -> List[str]:
    """Which of `refs` the board file holds (a missing part of the input may have been added to a prepared copy)."""
    if not refs or not board_file or not board_file.is_file():
        return []
    try:
        body = board_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [ref for ref in refs if re.search(r'\(property\s+"Reference"\s+"' + re.escape(ref) + '"', body)]


def verdict(result: Optional[dict], state: str, command: str, missing: Optional[List[str]] = None,
            extra: Optional[List[dict]] = None, stopped_by: Optional[str] = None, log_tail: Optional[List[str]] = None) -> Optional[dict]:
    """ONE verdict for the result screen: ready (green) only when every part is placed, every connection routed and
    KiCad's design check has no errors; check (amber) when it is done with things to look at; not_ready (red);
    failed; stopped. Every reason says what to do; `next` is the one button that does it."""
    if state == "running" or command in ("check", "rules"):
        return None
    result = result or {}
    reasons: List[dict] = []
    details: List[str] = []
    next_step = None
    time_limit = result.get("time_limit")

    if state in ("failed", "unknown") and not result.get("connections_total") and result.get("placed") is None:
        last = next((line for line in reversed(log_tail or []) if line.strip()), "")
        return {"level": "failed", "title": "The run ended with an error before it had a result.",
                "reasons": [{"level": "stop", "text": "pcbx stopped with an error.", "fix": "Run again; if it happens "
                             "again, use Copy report for AI or send the log.", "action": None, "items": None, "count": 1}],
                "next": {"label": "Run again", "command": command, "time_limit": time_limit},
                "details": [f"exit code {result.get('exit_code')}", last[-300:]] if last else [f"exit code {result.get('exit_code')}"]}

    missing = list(missing or [])
    if missing:
        names = ", ".join(missing)
        reasons.append({"level": "stop", "text": f"{names} {'is' if len(missing) == 1 else 'are'} in the schematic but not on the board, so "
                        f"{'it was' if len(missing) == 1 else 'they were'} not placed.",
                        "fix": "Let pcbx add it to the copy (your board stays as it is), or update the board from the "
                               "schematic in KiCad.",
                        "action": {"label": f"Add {names} and run again", "kind": "prepare", "args": {"refs": missing}},
                        "items": missing, "count": len(missing)})
        next_step = {"label": f"Add {names} and run again", "kind": "prepare", "command": command,
                     "time_limit": time_limit, "args": {"refs": missing}}
    placed, to_place = result.get("placed"), result.get("to_place")
    if isinstance(placed, int) and isinstance(to_place, int) and placed < to_place:
        reasons.append({"level": "stop", "text": f"{to_place - placed} of {to_place} parts were not placed.",
                        "fix": "A larger outline or more time helps; the parts left are listed below.", "action": None,
                        "items": None, "count": to_place - placed})

    total, open_count = result.get("connections_total"), result.get("connections_open")
    skipped = result.get("routing_skipped")
    if isinstance(open_count, int) and open_count > 0:
        text = f"{open_count} of {total} connections are not routed."
        fix = "Run again with more time." if skipped else "Run again with more time, or route the rest in KiCad."
        short = f"{open_count} of {total} connections are not routed"
        if skipped:
            text = f"{open_count} of {total} connections are not routed: {skipped[0].lower() + skipped[1:]}."
            short += " - the time ran out before routing"
        reasons.append({"level": "stop", "text": text, "short": short + ".", "fix": fix, "action": None,
                        "items": [group["reason"] for group in result.get("open_groups") or []][:6], "count": open_count})
        if command in TIMED and next_step is None:
            longer = next_time_limit(time_limit or result.get("seconds"))
            next_step = {"label": f"Run again with {minutes_text(longer)}", "kind": "rerun", "command": command,
                         "time_limit": longer}

    errors, before = result.get("drc_errors"), result.get("drc_errors_before")
    if isinstance(errors, int) and errors > 0:
        kinds = ", ".join(f"{name.replace('_', ' ')} x{count}" for name, count in (result.get("drc_errors_by_type") or {}).items())
        if isinstance(before, int) and errors <= before:
            reasons.append({"level": "warn", "text": f"KiCad's design check finds {errors} error{'s' * (errors != 1)} - "
                            f"all of {'it' if errors == 1 else 'them'} were already on your board before this run"
                            + (f" ({kinds})." if kinds else "."),
                            "fix": "Open the result in KiCad and look at them; pcbx did not add any.",
                            "action": {"label": "Open in KiCad", "kind": "open", "args": {"what": "board"}},
                            "items": None, "count": errors})
        else:
            new = errors - before if isinstance(before, int) else errors
            reasons.append({"level": "stop", "text": f"KiCad's design check finds {new} new error{'s' * (new != 1)}"
                            + (f" ({kinds})." if kinds else "."),
                            "fix": "Open the result in KiCad (Inspect > Design Rules Checker) to see where.",
                            "action": {"label": "Open in KiCad", "kind": "open", "args": {"what": "board"}},
                            "items": None, "count": new})
            if next_step is None:
                next_step = {"label": "Open in KiCad to see the errors", "kind": "open", "command": None, "time_limit": None}

    for deviation in result.get("deviations_plain") or []:
        if deviation.get("part"):
            reasons.append({"level": "warn", "text": deviation["plain"], "fix": "Look at it on the board picture; move "
                            "it by hand if it matters.", "action": {"label": "Show on board", "kind": "show",
                                                                    "args": {"refs": [deviation["part"]]}},
                            "items": None, "count": 1})
    for problem in extra or []:
        reasons.append({"level": problem.get("level") or "warn", "text": problem.get("text", ""),
                        "fix": problem.get("fix", ""), "action": problem.get("action"), "items": problem.get("refs"),
                        "count": len(problem.get("refs") or []) or 1})
    if (result.get("tracks") in (0, None)) and isinstance(total, int) and isinstance(open_count, int) and total > open_count \
            and command != "place":
        reasons.append({"level": "info", "text": f"{total - open_count} connections are made by copper zones or by pads "
                        "that touch - no track was laid.", "fix": "", "action": None, "items": None, "count": total - open_count})

    if stopped_by or state == "stopped":
        who = "at the time limit" if stopped_by == "time limit" else "by you"
        level, title = "stopped", f"Stopped {who}. Below is what was done so far."
        if next_step is None and command in TIMED:
            longer = next_time_limit(time_limit or result.get("seconds"))
            next_step = {"label": f"Run again with {minutes_text(longer)}", "kind": "rerun", "command": command, "time_limit": longer}
    elif any(reason["level"] == "stop" for reason in reasons):
        level = "not_ready"
        first = next(reason for reason in reasons if reason["level"] == "stop")
        title = "Not ready: " + (first.get("short") or first["text"])
    elif any(reason["level"] == "warn" for reason in reasons):
        level = "check"
        count = sum(1 for reason in reasons if reason["level"] == "warn")
        title = f"Done - {count} thing{'s' * (count != 1)} to check before you order."
    else:
        level = "ready"
        if isinstance(total, int) and total:
            title = f"Ready: all {placed if isinstance(placed, int) else ''} parts placed, all {total} connections routed, KiCad's design check finds no errors."
            title = title.replace("all  parts placed, ", "")
        else:
            title = "Ready: done, and KiCad's design check finds no errors."
    details.append(f"exit code {result.get('exit_code')}")
    if result.get("gate") or result.get("gate_ok") is not None:
        details.append(f"gate ok={result.get('gate_ok')}")
    return {"level": level, "title": title, "reasons": reasons, "next": next_step, "details": details}
