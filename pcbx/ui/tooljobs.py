"""
pcbx.ui.tooljobs - the engine's tools beside the main run (pcbx power | fanout | tune) for the page's Tools panels:
Power, Fan-out, Lengths (task B-805 of the owner's order no. 49). The endpoints pcbx/ui/api_power.py,
api_fanout.py and api_lengths.py are thin: every number and sentence is the engine's own JSON.

    state = ask(board, "power", ["layers"])        # a read-only command: {"state": "working"} at once while it runs
                                                   # (hidden, in the background), then {"state": "done", "result": ...}
                                                   # or {"state": "failed", "error": ...}; kept per saved board version
    name  = start(board, "power", "build", words)  # a JOB: python -m pcbx power build <board> --out <job>/out <words>
    rows  = jobs(board, "power")                   # this tool's jobs, newest first
    row   = detail(board, "power", name)           # state, seconds, the engine's answer, the log's end, the result board
    svg   = picture(board, "power", name)          # the result board, what the job added lit (pcbx.ui.draw)
    stop(board, "power", name)

A job's folder: <project>/pcbx_out/tools/<tool>/<command>_<yyyymmdd_hhmmss>/ - job.json (the state the page reads),
answer.json (the engine's JSON document), log.txt (its stderr), out/ (the engine's run folder). The folder lies under
pcbx_out/tools/, so the page's run history (pcbx.ui.runs) does not take it for a run. The job runs in a hidden
process of its own (python -m pcbx.ui.tooljobs <folder>), so it outlives the page; a runner that is gone without a
word is "lost". A refusal is raised as a plain sentence (ToolError).
"""
from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence

ROOT = Path(__file__).resolve().parents[2]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ASK_TIMEOUT_S = 900
LOG_LINES = 60
TOOLS = ("power", "fanout", "tune")


class ToolError(RuntimeError):
    """A refusal, said as a plain sentence for the page."""


def engine_python() -> str:
    candidate = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(candidate) if candidate.is_file() else sys.executable


def board_of(board_path) -> Path:
    board = Path(board_path).resolve()
    if not board.is_file():
        raise ToolError(f"the board {board.name} is not there")
    return board


def tools_root(board_path) -> Path:
    return Path(board_path).resolve().parent / "pcbx_out" / "tools"


def _stamp(board: Path) -> str:
    parts = []
    for path in (board, board.with_suffix(".kicad_pro"), board.with_suffix(".kicad_dru")):
        if path.is_file():
            stat = path.stat()
            parts.append(f"{path.name}:{stat.st_mtime_ns}:{stat.st_size}")
    return "|".join(parts)


def envelope(stdout: str, exit_code: int, said: str = "") -> dict:
    """The engine's JSON document from its output: {"ok", "result", "errors", ...}; a plain one when it wrote none."""
    text = (stdout or "").strip()
    start = text.find("{")
    if start >= 0:
        try:
            return json.loads(text[start:])
        except ValueError:
            pass
    return {"ok": False, "exit_code": exit_code, "result": None,
            "errors": [{"code": "no_answer", "message": said or f"the engine wrote no answer (exit {exit_code})"}]}


def error_text(document: dict) -> str:
    errors = document.get("errors") or []
    words = "; ".join(str(e.get("message") or e) for e in errors if e) if isinstance(errors, list) else str(errors)
    return words or f"the engine stopped (exit {document.get('exit_code')})"


# ---------------------------------------------------------------------------------------------- read-only asks
_ASKED: Dict[str, dict] = {}
_ASK_LOCK = threading.Lock()


def _run_ask(key: str, argv: List[str]) -> None:
    try:
        done = subprocess.run(argv, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=ASK_TIMEOUT_S, creationflags=NO_WINDOW,
                              stdin=subprocess.DEVNULL)
        document = envelope(done.stdout, done.returncode, (done.stderr or "").strip()[-300:])
        if document.get("ok") and document.get("result") is not None:
            state = {"state": "done", "result": document["result"], "warnings": document.get("warnings") or []}
        else:
            state = {"state": "failed", "error": error_text(document)}
    except subprocess.TimeoutExpired:
        state = {"state": "failed", "error": f"the engine took longer than {ASK_TIMEOUT_S // 60} minutes"}
    except Exception as error:                     # the page says it; the server stays up
        state = {"state": "failed", "error": f"{type(error).__name__}: {error}"}
    with _ASK_LOCK:
        state["key"] = key
        state["finished"] = time.time()
        _ASKED[key] = state


def ask(board_path, tool: str, words: Sequence[str], fresh: bool = False) -> dict:
    """A read-only engine command on the saved board, answered at once: {"state": "working"} while it runs (the page
    asks again), then {"state": "done", "result"} or {"state": "failed", "error"}. Kept until the board, its project
    or its rules are saved again."""
    if tool not in TOOLS:
        raise ToolError(f"no tool {tool}")
    board = board_of(board_path)
    words = [str(w) for w in words]
    key = json.dumps([tool, words, str(board), _stamp(board)])
    with _ASK_LOCK:
        known = _ASKED.get(key)
        if known is not None and not (fresh and known["state"] != "working"):
            return known
        _ASKED[key] = {"state": "working", "key": key, "started": time.time()}
    argv = [engine_python(), "-m", "pcbx", tool, *words[:1], str(board), *words[1:]]
    threading.Thread(target=_run_ask, args=(key, argv), daemon=True).start()
    return _ASKED[key]


# ---------------------------------------------------------------------------------------------- processes
def alive(pid) -> bool:
    if not pid:
        return False
    if os.name != "nt":
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False
    import ctypes
    kernel = ctypes.windll.kernel32
    handle = kernel.OpenProcess(0x1000, False, int(pid))        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259                                # STILL_ACTIVE
    finally:
        kernel.CloseHandle(handle)


def _kill_tree(pid) -> None:
    if not pid:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
    else:
        try:
            os.kill(int(pid), 9)
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------- jobs
def _read(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path: Path, data: dict) -> None:
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    os.replace(part, path)


def _folder(board_path, tool: str, name: str) -> Path:
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ToolError(f"no job named {name!r}")
    folder = tools_root(board_path) / tool / name
    if not (folder / "job.json").is_file():
        raise ToolError(f"there is no {tool} job {name}")
    return folder


def start(board_path, tool: str, command: str, words: Sequence[str] = (), label: str = "") -> str:
    """Start `python -m pcbx <tool> <command> <board> --out <job>/out <words>` as a hidden job; its name."""
    if tool not in TOOLS:
        raise ToolError(f"no tool {tool}")
    board = board_of(board_path)
    for row in jobs(board, tool):
        if row["state"] in ("starting", "running"):
            raise ToolError(f"a {tool} job is running already ({row['name']}): wait for it or stop it")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"{command}_{stamp}"
    folder = tools_root(board) / tool / name
    folder.mkdir(parents=True, exist_ok=False)
    argv = [engine_python(), "-m", "pcbx", tool, command, str(board), "--out", str(folder / "out"),
            *[str(w) for w in words]]
    _write(folder / "job.json", {"name": name, "tool": tool, "command": command, "label": label or command,
                                 "board": str(board), "argv": argv, "state": "starting", "started": time.time()})
    runner = subprocess.Popen([engine_python(), "-m", "pcbx.ui.tooljobs", str(folder)], cwd=str(ROOT),
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=NO_WINDOW)
    state = _read(folder / "job.json") or {}
    state["runner_pid"] = runner.pid
    if state.get("state") == "starting":
        _write(folder / "job.json", state)
    return name


def _state_of(folder: Path) -> dict:
    state = _read(folder / "job.json") or {"name": folder.name, "state": "lost"}
    if state.get("state") in ("starting", "running"):
        runner = state.get("runner_pid")
        if runner and not alive(runner) and time.time() - float(state.get("started") or 0) > 10:
            state["state"] = "lost"
    end = state.get("finished") or time.time()
    state["seconds"] = round(end - float(state.get("started") or end), 1)
    return state


def result_board(folder: Path) -> Optional[Path]:
    """The board the job wrote (the newest .kicad_pcb in its out folder)."""
    out = folder / "out"
    if not out.is_dir():
        return None
    boards = [p for p in out.rglob("*.kicad_pcb") if "pcbx_out" not in p.relative_to(out).parts[:-1]]
    boards = boards or list(out.rglob("*.kicad_pcb"))
    return max(boards, key=lambda p: p.stat().st_mtime_ns) if boards else None


def _outcome(folder: Path, state: dict, outcome) -> Optional[dict]:
    """What a finished job achieved, in words and a level (ok | warn | stop) - "done" says only that the process
    ended: a fan-out that served 0 of 6 pins is not done (round UI-2, rule 1)."""
    if state.get("state") != "done" or outcome is None:
        return None
    document = _read(folder / "answer.json") or {}
    try:
        return outcome(document.get("result"))
    except Exception:
        return None


def jobs(board_path, tool: str, outcome=None) -> List[dict]:
    root = tools_root(board_path) / tool
    if not root.is_dir():
        return []
    rows = []
    for folder in root.iterdir():
        if folder.is_dir() and (folder / "job.json").is_file():
            state = _state_of(folder)
            row = {key: state.get(key) for key in ("name", "command", "label", "state", "exit_code", "started",
                                                    "seconds", "verdict")}
            row["outcome"] = _outcome(folder, state, outcome)
            rows.append(row)
    rows.sort(key=lambda r: r.get("started") or 0, reverse=True)
    return rows


def detail(board_path, tool: str, name: str, outcome=None) -> dict:
    folder = _folder(board_path, tool, name)
    state = _state_of(folder)
    state["outcome"] = _outcome(folder, state, outcome)
    document = _read(folder / "answer.json") if (folder / "answer.json").is_file() else None
    lines = []
    if (folder / "log.txt").is_file():
        lines = (folder / "log.txt").read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_LINES:]
    board = result_board(folder)
    state.update({"answer": (document or {}).get("result"), "ok": (document or {}).get("ok"),
                  "error": error_text(document) if document and not document.get("ok") else "",
                  "warnings": (document or {}).get("warnings") or [], "log": lines,
                  "result_board": str(board) if board else "", "folder": str(folder)})
    state.pop("argv", None)
    return state


def stop(board_path, tool: str, name: str) -> dict:
    folder = _folder(board_path, tool, name)
    state = _state_of(folder)
    if state.get("state") not in ("starting", "running"):
        return {"stopped": False, "state": state.get("state")}
    _kill_tree(state.get("runner_pid"))
    _kill_tree(state.get("pid"))
    state = _read(folder / "job.json") or state
    state.update({"state": "stopped", "finished": time.time()})
    _write(folder / "job.json", state)
    return {"stopped": True, "state": "stopped"}


def open_result(board_path, tool: str, name: str, what: str = "board") -> dict:
    folder = _folder(board_path, tool, name)
    target = folder if what == "folder" else result_board(folder)
    if target is None:
        raise ToolError("this job left no board")
    os.startfile(str(target))                                   # KiCad opens a board, Explorer a folder
    return {"opened": str(target)}


def picture(board_path, tool: str, name: Optional[str] = None, highlight=None, layers=None) -> str:
    """The job's result board with what it added lit (copper and zones its input did not have); without a job,
    the saved board itself (`highlight`: references to stand out)."""
    from . import draw
    board = board_of(board_path)
    if not name:
        return draw.board_svg(board, highlight=highlight or None, legend=False, layers=layers or None)
    folder = _folder(board, tool, name)
    result = result_board(folder)
    if result is None:
        return draw.message_svg("this job has written no board yet")
    return draw.board_svg(result, highlight=highlight or None, new_items={"not_in": str(board)}, legend=False,
                          layers=layers or None)


# ---------------------------------------------------------------------------------------------- the page's view
# A view is what a panel shows, the same for every tool: {"lines": [{"level", "text"}], "tiles": [{"label",
# "value", "sub", "tone"}], "tables": [{"title", "head", "rows", "numeric"}]}. The api_<tool> modules build it from
# the engine's JSON; a result whose shape a module does not know is shown by `generic_view`.
def line(level: str, text: str) -> dict:
    return {"level": level, "text": str(text)}


def tile(label: str, value, sub: str = "", tone: str = "") -> dict:
    return {"label": label, "value": "" if value is None else str(value), "sub": sub, "tone": tone}


def table(title: str, head: Sequence[str], rows: Sequence[Sequence], numeric: Sequence[int] = (), note: str = "") -> dict:
    return {"title": title, "head": list(head), "rows": [["" if c is None else c for c in r] for r in rows],
            "numeric": list(numeric), "note": note}


def net_name(name) -> str:
    """A net's name as KiCad shows it ({slash} in the file is /)."""
    return str(name or "").replace("{slash}", "/").replace("{backslash}", "\\")


def mm(value, digits: int = 2) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "" if value is None else str(value)


def generic_view(result) -> dict:
    """A view of any engine result: its numbers and short words as tiles, its sentences as lines, its lists of
    records as tables (the first columns)."""
    view = {"lines": [], "tiles": [], "tables": []}
    if not isinstance(result, dict):
        if result is not None:
            view["lines"].append(line("info", result))
        return view
    for key, value in result.items():
        label = key.replace("_", " ")
        if isinstance(value, bool) or isinstance(value, (int, float)):
            view["tiles"].append(tile(label, value if not isinstance(value, bool) else ("yes" if value else "no")))
        elif isinstance(value, str):
            if len(value) <= 32 and key not in ("reason", "said", "note", "detail"):
                view["tiles"].append(tile(label, value))
            else:
                view["lines"].append(line("info", f"{label}: {value}"))
        elif isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
            keys = [k for k in value[0] if not isinstance(value[0][k], (dict, list))][:7]
            view["tables"].append(table(label, [k.replace("_", " ") for k in keys],
                                        [[v.get(k) for k in keys] for v in value[:200]]))
        elif isinstance(value, list) and value and all(not isinstance(v, (dict, list)) for v in value):
            view["lines"].append(line("info", f"{label}: {', '.join(map(str, value[:40]))}"))
        elif key == "judge" and isinstance(value, dict):
            view["lines"].insert(0, judge_line(value))
        elif isinstance(value, dict) and value:
            scalars = [(k, v) for k, v in value.items() if not isinstance(v, (dict, list))]
            view["tiles"].extend(tile(f"{label}: {k.replace('_', ' ')}", v) for k, v in scalars[:8])
    view["tiles"] = view["tiles"][:14]
    return view


def _count(value) -> int:
    if isinstance(value, dict):
        return sum(int(v) for v in value.values() if isinstance(v, (int, float)))
    if isinstance(value, list):
        return len(value)
    return int(value or 0)


def judge_line(judge: dict) -> dict:
    """KiCad's design check of a job's result (the engine's "judge"), as one plain line. Connections that were
    open before the job and still are do not make it red: only what the job made worse."""
    errors = _count(judge.get("errors"))
    new = _count(judge.get("errors_new"))
    unconnected = _count(judge.get("unconnected"))
    before = judge.get("unconnected_before")
    words = [f"KiCad's design check of the result: {errors} error{'s' if errors != 1 else ''}"
             + (f" ({new} new)" if new else "")]
    if unconnected:
        words.append(f"{unconnected} connection{'s' if unconnected != 1 else ''} not made yet"
                     + (" (as before)" if before is not None and _count(before) == unconnected else ""))
    names = {"length_violations": "nets outside their length", "skew_violations": "pairs outside their skew"}
    for key, said in names.items():
        if key in judge:
            was = judge.get(f"{key}_before")
            words.append(f"{said}: {was} before, {judge.get(key)} now" if was is not None
                         else f"{said}: {judge.get(key)}")
    worse = before is not None and unconnected > _count(before)
    outside = any(_count(judge.get(key)) for key in names if key in judge)
    level = "stop" if new or worse else ("warn" if errors or unconnected or outside else "ok")
    return line(level, "; ".join(words))


def judge_outcome(answer) -> Optional[dict]:
    """What a job achieved by KiCad's design check of its result (a job without a check: None)."""
    if isinstance(answer, dict) and isinstance(answer.get("judge"), dict):
        said = judge_line(answer["judge"])
        return {"level": said["level"] if said["level"] in ("ok", "warn", "stop") else "warn", "text": said["text"]}
    return None


class Tool:
    """One tool's endpoint: GET ?what=plan | jobs | job&name=N | picture[&name=N], POST {"do": ...}."""

    def __init__(self, tool: str, plan_words, plan_view, job_view=None, actions=None, highlight=None, layers=None,
                 outcome=None):
        self.tool = tool
        self.outcome = outcome                    # answer -> {"level", "text"}: what a finished job achieved
        self.plan_words = plan_words              # query -> the words of the read-only command
        self.plan_view = plan_view                # result -> view (+ "actions", "highlight")
        self.job_view = job_view or (lambda answer, row: generic_view(answer))
        self.actions = actions or {}              # do -> (command, body -> words, label)
        self.highlight = highlight                # result -> references to light on the plan picture
        self.layers = layers                      # result -> the copper layers the pictures show (None: all)

    @staticmethod
    def _one(query: dict, key: str, default: str = "") -> str:
        value = query.get(key, [default]) if isinstance(query, dict) else default
        return value[0] if isinstance(value, list) and value else (value or default)

    def get(self, board_path, query: dict):
        what = self._one(query, "what", "plan")
        if what == "plan":
            state = ask(board_path, self.tool, self.plan_words(query), fresh=self._one(query, "fresh") == "1")
            out = {"state": state["state"], "error": state.get("error", "")}
            if state["state"] == "done":
                out.update(self.plan_view(state["result"]))
                out["warnings"] = state.get("warnings") or []
            out["jobs"] = jobs(board_path, self.tool, self.outcome)
            return out
        if what == "jobs":
            return {"jobs": jobs(board_path, self.tool, self.outcome)}
        if what == "job":
            row = detail(board_path, self.tool, self._one(query, "name"), self.outcome)
            if row.get("answer") is not None:
                row["view"] = self.job_view(row["answer"], row)
            elif row.get("error"):
                row["view"] = {"lines": [line("stop", row["error"])], "tiles": [], "tables": []}
            row.pop("answer", None)
            return row
        if what == "picture":
            name = self._one(query, "name")
            refs, layers = [], []
            if self.highlight is not None or self.layers is not None:
                state = ask(board_path, self.tool, self.plan_words(query))
                if state["state"] == "done":
                    if self.highlight is not None and not name:
                        refs = self.highlight(state["result"]) or []
                    if self.layers is not None and self._one(query, "layers") != "all":
                        layers = self.layers(state["result"]) or []
            return {"svg": picture(board_path, self.tool, name or None, highlight=refs or None, layers=layers or None),
                    "layers": layers, "can_show_all": self.layers is not None}
        raise ToolError(f"no such question: what={what}")

    def post(self, board_path, body: dict):
        do = (body or {}).get("do", "")
        if do == "stop":
            return stop(board_path, self.tool, body.get("name", ""))
        if do == "open":
            return open_result(board_path, self.tool, body.get("name", ""), body.get("what", "board"))
        if do in self.actions:
            command, words_of, label = self.actions[do]
            return {"name": start(board_path, self.tool, command, words_of(body or {}), label)}
        raise ToolError(f"no such action: {do or '(none)'}")


# ---------------------------------------------------------------------------------------------- the runner
def run_job(folder) -> int:
    folder = Path(folder)
    state = _read(folder / "job.json") or {}
    argv = state.get("argv") or []
    with open(folder / "answer.json.part", "w", encoding="utf-8") as out, \
            open(folder / "log.txt", "w", encoding="utf-8") as log:
        child = subprocess.Popen(argv, cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=out, stderr=log,
                                 creationflags=NO_WINDOW)
        state.update({"state": "running", "pid": child.pid, "runner_pid": os.getpid()})
        _write(folder / "job.json", state)
        code = child.wait()
    text = (folder / "answer.json.part").read_text(encoding="utf-8", errors="replace")
    document = envelope(text, code)
    _write(folder / "answer.json", document)
    (folder / "answer.json.part").unlink(missing_ok=True)
    state = _read(folder / "job.json") or state
    if state.get("state") == "stopped":
        return code
    verdict = ""
    if not document.get("ok"):
        verdict = error_text(document)
    state.update({"state": "done" if document.get("ok") else "failed", "exit_code": code,
                  "finished": time.time(), "verdict": verdict})
    _write(folder / "job.json", state)
    return code


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: python -m pcbx.ui.tooljobs <job folder>", file=sys.stderr)
        return 2
    return run_job(args[0])


if __name__ == "__main__":
    sys.exit(main())
