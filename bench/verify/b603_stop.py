"""
bench/verify/b603_stop.py - CHECKER-B's own measurement for the verification of task B-603 (the plugin's result window:
a run the user stopped is called 'stopped', not 'done').

    python bench/verify/b603_stop.py --candidate tmp/builder-c/<copy> measure     -> results/verify_data/B-603/<copy>/stop.json
    python bench/verify/b603_stop.py --candidate tmp/builder-c/<copy> readme      the README's sentences on Stop and its section
                                                                                   'Tested, and not tested', for reading

B-603's accept: (1) a stopped run is called STOPPED - `cancel()` notes it, the verdict line says 'stopped by you after N s'
and says truly what lies in the run folder; the push button stays grey after a stopped run unless a whole result with its
files is there, and the sentence says so. (2) a run that ends by itself with exit 0, 1 or another code reads as today.
(3) tests, red on the tree's two files. (4) the README's sentence on Stop is true to it. (5) the README's section 'Tested,
and not tested' from CHECKER-V's table of K-601.

What is measured here, on BOTH sides - the tree's launcher.py / action.py as they stand today, and the candidate's:
  * `launcher.Job` over a REAL process that this instrument starts itself (a Python that sleeps, or one that ends by itself
    with a code) and a prepared run folder: nothing in it; a whole result (a copy of a finished route run); a result board
    without run.json; run.json without its result board. Stop = `Job.cancel()` as the window's Stop button calls it.
  * a REAL engine: `launcher.start("route", ...)` on a copy of a benchmark route input, stopped after a few seconds - what
    the stopped engine leaves in its run folder, and what the plugin then says of it.
  * the result window in KiCad's own Python (pcbx.kicad.run_python; built, NEVER shown): `on_stop`, the timer's tick, the
    status line, the push button.
NOTHING HERE SHOWS A WINDOW OR TALKS TO A RUNNING KICAD; the only processes ended are this instrument's own children,
through the plugin's own `Job.cancel()`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import b602_push as m                                            # noqa: E402  (its helpers, its fixtures, its launcher loader)

DATA_BASE = m.ROOT / "results" / "verify_data" / "B-603"
FIXTURE = "synth_led_6layer"                                     # a finished route run of b602_push.py: the 'whole result'
ENGINE_BOARD = "synth_g4_6layer"                                 # a route run long enough to be stopped (about 30 s)
SLEEPER = "import time; time.sleep(600)"
ENDER = "import sys; sys.exit(int(sys.argv[1]))"
CODES = (0, 1, 2, 3, 4, 7)


def digits_out(text: str) -> str:
    """A sentence without its numbers (seconds differ from run to run)."""
    return re.sub(r"\d+(?:\.\d+)?", "N", str(text))


def prepare_folders(scratch: Path) -> dict:
    """The run folders a stopped job is held against: nothing; a whole result; a board without run.json; run.json alone."""
    whole_source = m.WORK / FIXTURE / "out"
    record = m.read(whole_source / "run.json")
    result_name = str(record["result"])
    folders = {}
    for name in ("nothing", "whole", "board_only", "record_only"):
        folder = scratch / name
        if folder.exists():
            shutil.rmtree(folder)
        if name == "nothing":
            folders[name] = folder                               # it does not exist: the engine had made nothing yet
            continue
        if name == "whole":
            shutil.copytree(whole_source, folder)
        else:
            folder.mkdir(parents=True)
            if name == "board_only":
                shutil.copyfile(whole_source / result_name, folder / result_name)
            else:
                shutil.copyfile(whole_source / "run.json", folder / "run.json")
        folders[name] = folder
    return {"folders": folders, "result_name": result_name, "run_exit_code": record.get("exit_code")}


def fill(source: Path, target: Path) -> None:
    """What lies in `source` is written into `target` with the clock of NOW (as an engine that writes its files during the
    run would); a source that does not exist leaves the target unmade."""
    if not Path(source).is_dir():
        return
    shutil.copytree(source, target, copy_function=shutil.copyfile, dirs_exist_ok=True)
    for path in Path(target).rglob("*"):
        if path.is_file():
            os.utime(path, None)


def folder_reading(out, started=None) -> dict:
    """MY OWN reading of a run folder (not the plugin's): the names at its top (a folder with '/', the marker .pcbx_run left
    out), the board files there, run.json, and the state these make:
      'former' run.json was written BEFORE the job was started (`started`, the job's own clock): a former run's files;
      'whole'  run.json is there and readable, and the result board it names (when it names one) lies beside it;
      'lost'   run.json names a result board that does not lie there;
      'cut'    no run.json, but a board file at the top of the folder;
      'none'   neither (also: the folder does not exist, or run.json is there and cannot be read)."""
    out = str(out)
    if not os.path.isdir(out):
        return {"exists": False, "names": [], "boards": [], "run_json": False, "result_named": None, "state": "none",
                "run_exit_code": None, "moved_parts": None, "run_json_mtime": None, "run_json_older_than_the_job": False}
    names = sorted(name + ("/" if os.path.isdir(os.path.join(out, name)) else "") for name in os.listdir(out) if name != ".pcbx_run")
    boards = [name for name in names if name.endswith(".kicad_pcb")]
    record_path = os.path.join(out, "run.json")
    record, run_json = None, os.path.isfile(record_path)
    if run_json:
        try:
            with open(record_path, "r", encoding="utf-8") as handle:
                record = json.load(handle)
        except (OSError, ValueError):
            run_json = "unreadable"
    result_named = (record or {}).get("result")
    mtime = os.path.getmtime(record_path) if os.path.isfile(record_path) else None
    older = bool(mtime is not None and started is not None and mtime < started)
    if older:
        state = "former"
    elif isinstance(record, dict):
        state = "whole" if not result_named or os.path.isfile(os.path.join(out, str(result_named))) else "lost"
    else:
        state = "cut" if boards else "none"
    return {"exists": True, "names": names, "boards": boards, "run_json": run_json, "result_named": result_named, "state": state,
            "run_exit_code": (record or {}).get("exit_code"), "moved_parts": bool((record or {}).get("moved_parts")),
            "run_json_mtime": mtime, "run_json_older_than_the_job": older,
            "run_json_written_s_after_the_start": round(mtime - started, 2) if mtime is not None and started is not None else None}


def head_of(text: str) -> List[str]:
    """The lines of Job.text() above the line 'board (saved file): ...': the verdict and what is said under it."""
    lines = str(text).splitlines()
    for index, line in enumerate(lines):
        if line.startswith("board (saved file):"):
            return lines[:index]
    return lines[:8]


def describe(job, launcher) -> dict:
    text = job.text()
    known = {"action", "board_path", "home", "out", "process", "log_path", "argv", "started"}
    return {"exit_code": job.exit_code, "done": job.done(), "meaning": job.meaning(), "first_line": text.splitlines()[0] if text else "",
            "head_lines": head_of(text), "text_head": text[:2500], "can_push": bool(job.can_push()),
            "result_board": os.path.basename(job.result_board()) if job.result_board() else None,
            "noted_on_the_job": {key: str(value)[:80] for key, value in vars(job).items() if key not in known},
            "folder_read": folder_reading(job.out, job.started.timestamp()),
            "started": job.started.timestamp(), "held_before": getattr(job, "held_before", "no such name"),
            "files_in_the_run_folder": sorted(os.listdir(job.out))[:40] if os.path.isdir(job.out) else None}


def jobs_part(label: str, root: Path, scratch: Path) -> dict:
    """`launcher.Job` of one side over real processes of this instrument's own and prepared run folders."""
    launcher = m.load_launcher(root)
    prepared = prepare_folders(scratch / label)
    board = str(next((m.WORK / FIXTURE / "in").glob("*.kicad_pcb")))
    out = {"launcher": m.sha(root / "pcbx/plugin/pcbx_kicad/launcher.py")[:12], "cases": {}}

    def job_over(folder: Path, program: str, *arguments) -> object:
        process = subprocess.Popen([sys.executable, "-c", program, *arguments], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, creationflags=m.NO_WINDOW)
        return launcher.Job("route", board, str(m.ROOT), str(folder), process, str(folder) + ".log", ["pcbx", "route", board])

    def stopped_case(name: str, job) -> dict:
        before = {"done": job.done(), "meaning": job.meaning()}
        job.cancel()
        try:
            job.wait(30)
        except subprocess.TimeoutExpired:
            job.process.kill()                                   # my own child, through its own handle
        entry = describe(job, launcher)
        entry["before_the_stop"] = before
        job.cancel()                                             # a second press changes nothing
        entry["after_a_second_stop"] = {"meaning": job.meaning(), "exit_code": job.exit_code}
        out["cases"][f"stopped | {name}"] = entry
        return entry

    runs = scratch / label / "runs"
    if runs.exists():
        shutil.rmtree(runs)
    for name, source in prepared["folders"].items():             # the user presses Stop while the process runs:
        job = job_over(runs / name, SLEEPER)                     # the job is made over a folder that is not there yet,
        time.sleep(0.3)
        fill(source, runs / name)                                # THEN the 'engine' writes its files (new clocks), then Stop
        time.sleep(0.7)
        stopped_case(name, job)
    # a folder that held a FINISHED former run before the job was made, the job made as start() makes it (it notes the
    # stamp of the run.json that lies there) - a launcher that knows no such thing gets the plain Job
    fill(prepared["folders"]["whole"], runs / "former")
    time.sleep(0.3)
    former_process = subprocess.Popen([sys.executable, "-c", SLEEPER], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, creationflags=m.NO_WINDOW)
    arguments = ["route", board, str(m.ROOT), str(runs / "former"), former_process, str(runs / "former") + ".log", ["pcbx", "route", board]]
    if hasattr(launcher, "file_stamp"):
        former_job = launcher.Job(*arguments, launcher.file_stamp(str(runs / "former" / "run.json")))
    else:
        former_job = launcher.Job(*arguments)
    time.sleep(1.0)
    stopped_case("former", former_job)
    for code in CODES:                                           # the run ends by itself
        folder = prepared["folders"]["whole" if code in (0, 1) else "nothing"]
        job = job_over(folder, ENDER, str(code))
        job.wait(30)
        entry = describe(job, launcher)
        if code == 0:
            job.cancel()                                         # Stop after the run has ended: nothing to stop
            entry["after_a_stop_that_came_too_late"] = {"meaning": job.meaning(), "can_push": bool(job.can_push())}
        out["cases"][f"ended by itself with {code}"] = entry
    return out


def engine_part(label: str, root: Path, scratch: Path, seconds: float) -> dict:
    """A REAL engine run started by this side's launcher and stopped after `seconds` - what lies in the run folder then."""
    launcher = m.load_launcher(root)
    work = scratch / (f"engine_{label}_{int(seconds)}" if seconds > 0 else f"engine_{label}_at_the_result")
    if work.exists():
        shutil.rmtree(work)
    source = m.ROOT / m.manifest_row(ENGINE_BOARD)["input"]
    (work / "in").mkdir(parents=True)
    for path in source.parent.iterdir():
        if path.is_file():
            shutil.copyfile(path, work / "in" / path.name)
    board = work / "in" / source.name
    before = m.sha(board)
    os.environ.pop("PCBX_HOME", None)
    job = launcher.start("route", str(board), home=str(m.ROOT), out=str(work / "out"))
    waited = time.time()
    if seconds <= 0:                                             # Stop at the moment the result board appears in the run folder
        result = work / "out" / board.name
        while not result.is_file() and not job.done() and time.time() - waited < 240:
            time.sleep(0.05)
    else:
        time.sleep(seconds)
    seconds = round(time.time() - waited, 1)
    running = not job.done()
    job.cancel()
    try:
        job.wait(60)
    except subprocess.TimeoutExpired:
        pass
    entry = describe(job, launcher)
    entry.update({"stopped_after_s": seconds, "was_running_at_the_stop": running, "board_unchanged": m.sha(board) == before,
                  "log_tail": job.log(600)[-600:], "run_json_is_there": os.path.isfile(os.path.join(job.out, "run.json"))})
    return entry


def engine_twice_part(label: str, root: Path, scratch: Path) -> dict:
    """A REAL engine run started by this side's launcher that ENDS BY ITSELF (accept (2) on a real run: the verdict, the push
    button), and then a SECOND run started into the SAME run folder (`launcher.start(..., out=<that folder>)` - the way of
    tests and scripts; the button always takes a new folder, `launcher.default_out`) and stopped AT ONCE: the engine's
    process is ended before it has cleared the first run's files (pcbx.run.Run._prepare_folder), so the folder still
    holds the FIRST run's whole result - and what the plugin then says of the stopped run."""
    launcher = m.load_launcher(root)
    work = scratch / f"engine_{label}_twice"
    if work.exists():
        shutil.rmtree(work)
    source = m.ROOT / m.manifest_row(ENGINE_BOARD)["input"]
    (work / "in").mkdir(parents=True)
    for path in source.parent.iterdir():
        if path.is_file():
            shutil.copyfile(path, work / "in" / path.name)
    board = work / "in" / source.name
    before = m.sha(board)
    os.environ.pop("PCBX_HOME", None)
    first = launcher.start("route", str(board), home=str(m.ROOT), out=str(work / "out"))
    try:
        first.wait(300)
    except subprocess.TimeoutExpired:
        first.cancel()
    ended = describe(first, launcher)
    ended.update({"seconds": round(first.seconds, 1), "board_unchanged": m.sha(board) == before,
                  "run_json_is_there": os.path.isfile(os.path.join(first.out, "run.json"))})
    result_sha = m.sha(Path(first.out) / board.name) if (Path(first.out) / board.name).is_file() else None
    second = launcher.start("route", str(board), home=str(m.ROOT), out=str(work / "out"))
    started = time.time()
    running = not second.done()
    second.cancel()                                              # at once
    try:
        second.wait(60)
    except subprocess.TimeoutExpired:
        pass
    again = describe(second, launcher)
    reading = again["folder_read"]
    again.update({"stopped_after_s": round(time.time() - started, 2), "was_running_at_the_stop": running,
                  "board_unchanged": m.sha(board) == before,
                  "run_json_is_there": os.path.isfile(os.path.join(second.out, "run.json")),
                  "run_json_is_older_than_this_run": bool(reading.get("run_json_mtime") and reading["run_json_mtime"] < second.started.timestamp()),
                  "run_json_written_s_before_this_run_started": round(second.started.timestamp() - reading["run_json_mtime"], 2)
                  if reading.get("run_json_mtime") else None,
                  "the_board_there_is_the_first_runs": bool(result_sha) and (Path(second.out) / board.name).is_file()
                  and m.sha(Path(second.out) / board.name) == result_sha})
    out = {"ended_by_itself": ended, "second_run_into_the_same_folder_stopped_at_once": again}
    if label != "candidate":
        return out
    third = launcher.start("route", str(board), home=str(m.ROOT), out=str(work / "out"))     # it ends by itself
    try:
        third.wait(300)
    except subprocess.TimeoutExpired:
        third.cancel()
    entry = describe(third, launcher)
    entry.update({"seconds": round(third.seconds, 1), "board_unchanged": m.sha(board) == before,
                  "run_json_is_there": os.path.isfile(os.path.join(third.out, "run.json"))})
    out["third_run_into_the_same_folder_ends_by_itself"] = entry
    fourth = launcher.start("route", str(board), home=str(m.ROOT), out=str(work / "out"))    # stopped after the engine cleared the folder
    waited = time.time()
    time.sleep(6.0)
    running = not fourth.done()
    stopped_after = round(time.time() - waited, 1)
    fourth.cancel()
    try:
        fourth.wait(60)
    except subprocess.TimeoutExpired:
        pass
    entry = describe(fourth, launcher)
    entry.update({"stopped_after_s": stopped_after, "was_running_at_the_stop": running, "board_unchanged": m.sha(board) == before,
                  "run_json_is_there": os.path.isfile(os.path.join(fourth.out, "run.json"))})
    out["fourth_run_into_the_same_folder_stopped_after_6_s"] = entry
    return out


_STOP_WINDOW = r'''
import json, os, shutil, subprocess, sys, time
plugin_dir, home, board_path, folders_file = sys.argv[1:5]
sys.path.insert(0, plugin_dir)
import wx
app = wx.App(False)
import pcbx_kicad
from pcbx_kicad import action, launcher
with open(folders_file, "r", encoding="utf-8") as handle:
    FOLDERS = json.load(handle)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
questions = []
def box(*args, **named):                       # no box is ever shown: every question is answered YES here
    questions.append(str(args[0])[:120] if args else "")
    return wx.YES
wx.MessageBox = box

def job_over(folder, program, *arguments):
    process = subprocess.Popen([sys.executable, "-c", program] + list(arguments), stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return launcher.Job("route", board_path, home, folder, process, folder + ".log", ["pcbx", "route", board_path])

RUNS = os.path.join(os.path.dirname(folders_file), os.path.basename(folders_file).replace("_folders.json", "_runs"))
if os.path.isdir(RUNS):
    shutil.rmtree(RUNS)

def fill(source, target):                       # what lies in `source`, written into `target` with the clock of now
    if not os.path.isdir(source):
        return
    shutil.copytree(source, target, copy_function=shutil.copyfile, dirs_exist_ok=True)
    for folder, _folders, names in os.walk(target):
        for name in names:
            os.utime(os.path.join(folder, name), None)

def said(window):                               # the status line as ONE sentence: where the window wraps it (B-604), a line
    return " ".join(window.status.GetLabel().split("\n"))      # break stands for a blank

def look(window, job):
    return {"status": said(window), "status_lines": window.status.GetLabel().count("\n") + 1,
            "push": bool(window.push_button.IsEnabled()),
            "stop": bool(window.stop_button.IsEnabled()), "folder": bool(window.folder_button.IsEnabled()),
            "report": bool(window.report_button.IsEnabled()), "timer": bool(window.timer.IsRunning()),
            "text_head": window.text.GetValue()[:2500], "shown": bool(window.IsShown()),
            "windows_shown": [str(w.GetTitle()) for w in wx.GetTopLevelWindows() if w.IsShown()],
            "exit_code": job.exit_code, "meaning": job.meaning(), "can_push": bool(job.can_push())}

out = {"action_file": os.path.abspath(action.__file__), "python": sys.version.split()[0], "cases": {}, "error": None}
try:
    for name in ("nothing", "whole", "board_only", "record_only", "former"):
        run_folder = os.path.join(RUNS, name)
        if name == "former":                            # a FINISHED former run lies there before the job is made; the job is
            fill(FOLDERS["whole"], run_folder)          # made as start() makes it (it notes the stamp of that run.json)
            time.sleep(0.3)
            process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            arguments = ["route", board_path, home, run_folder, process, run_folder + ".log", ["pcbx", "route", board_path]]
            if hasattr(launcher, "file_stamp"):
                arguments.append(launcher.file_stamp(os.path.join(run_folder, "run.json")))
            job = launcher.Job(*arguments)
        else:
            job = job_over(run_folder, "import time; time.sleep(600)")
            time.sleep(0.3)
            fill(FOLDERS[name], run_folder)             # the 'engine' writes its files AFTER the job was made
        window = action.RunWindow(None, job)            # built, never shown
        window.on_timer(None)                           # a tick while it runs
        running = look(window, job)
        window.on_stop(None)                            # the Stop button
        pressed = {"status": said(window), "stop": bool(window.stop_button.IsEnabled()),
                   "push": bool(window.push_button.IsEnabled())}
        job.wait(30)
        window.on_timer(None)                           # the tick after the process has ended
        entry = look(window, job)
        entry["while_it_ran"] = {"status": running["status"], "stop": running["stop"], "push": running["push"]}
        entry["right_after_the_press"] = pressed
        entry["run_folder"] = run_folder
        entry["started"] = job.started.timestamp()
        window.timer.Stop()
        window.Destroy()
        out["cases"]["stopped | " + name] = entry
    job = job_over(FOLDERS["nothing"], "import time; time.sleep(600)")      # the window is CLOSED while the run goes on:
    window = action.RunWindow(None, job)                                    # its question is answered YES (the box above)
    asked_before = len(questions)
    window.on_close(wx.CloseEvent())
    job.wait(30)
    out["closed_while_it_ran"] = {"questions": questions[asked_before:], "exit_code": job.exit_code, "meaning": job.meaning(),
                                  "can_push": bool(job.can_push()), "first_line": (job.text().splitlines() or [""])[0],
                                  "windows_shown": [str(w.GetTitle()) for w in wx.GetTopLevelWindows() if w.IsShown()]}
    for code in (0, 1, 2):
        job = job_over(FOLDERS["whole" if code in (0, 1) else "nothing"], "import sys; sys.exit(int(sys.argv[1]))", str(code))
        job.wait(30)
        window = action.RunWindow(None, job)
        window.on_timer(None)
        entry = look(window, job)
        if code == 0:
            window.on_stop(None)                        # Stop after the run has ended
            window.on_timer(None)
            entry["after_a_stop_that_came_too_late"] = {"status": said(window), "push": bool(window.push_button.IsEnabled())}
        window.timer.Stop()
        window.Destroy()
        out["cases"]["ended by itself with %d" % code] = entry
except Exception:
    import traceback
    out["error"] = traceback.format_exc()[-1500:]
out["questions_asked"] = len(questions)
print("RESULT " + json.dumps(out))
'''


def window_part(label: str, root: Path, scratch: Path) -> dict:
    if str(m.ROOT) not in sys.path:
        sys.path.insert(0, str(m.ROOT))
    from pcbx import kicad
    prepared = prepare_folders(scratch / f"window_{label}")
    board = str(next((m.WORK / FIXTURE / "in").glob("*.kicad_pcb")))
    folders_file = scratch / f"window_{label}_folders.json"
    m.write(folders_file, {name: str(folder) for name, folder in prepared["folders"].items()})
    try:
        output = kicad.run_python(_STOP_WINDOW, [str(root / "pcbx" / "plugin"), str(m.ROOT), board, str(folders_file)], timeout=600)
        line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
        answer = json.loads(line[7:]) if line else {"error": "no result line: " + output[-600:]}
    except Exception as error:                                   # noqa: BLE001
        answer = {"error": f"{type(error).__name__}: {str(error)[-900:]}"}
    answer["files"] = {name: m.sha(root / name)[:12] for name in m.WINDOW_FILES}
    for name, case in (answer.get("cases") or {}).items():       # my own reading of the folder each case stood on
        if name.startswith("stopped | ") and case.get("run_folder"):
            case["folder_read"] = folder_reading(case["run_folder"], case.get("started"))
    return answer


# The candidate's words for each state of a stopped run's folder, as I READ them in its launcher.py (Job.stopped_meaning).
# A check asks whether the sentence of a case is the one of the state that MY OWN reading of the folder gives
# (folder_reading) - the plugin's own classification (Job.stopped_with) is not asked.
WORDS = {
    "whole": ("the run had already finished", "its result is whole"),
    "lost": ("NO result", "names a result board that is not in the run folder", "nothing can be put into the open board"),
    "cut": ("NO result", "has no run.json", "do not use it", "nothing can be put into the open board"),
    "none": ("NO result", "only what the run wrote until then", "nothing can be put into the open board"),
    # since the copy engine_b603b (my remark of 22:26): a run.json that lay in the folder BEFORE the run was started
    "former": ("NO result", "the run folder still holds a former run's files", "nothing can be put into the open board"),
}
ONLY_OF = {"whole": "its result is whole", "lost": "names a result board that is not in the run folder", "cut": "has no run.json",
           "none": "only what the run wrote until then", "former": "a former run's files"}


def stopped_seconds(sentence: str):
    found = re.search(r"stopped by you after (\d+(?:\.\d+)?) s", str(sentence))
    return float(found.group(1)) if found else None


def knows_former_here(record: dict) -> bool:
    return bool(record.get("the_candidates_launcher_knows_a_former_run"))


def judge(record: dict) -> List[dict]:
    checks: List[dict] = []

    def check(point: str, what: str, ok, detail: str = "", counts: bool = True) -> None:
        checks.append({"point": point, "what": what, "ok": bool(ok), "detail": str(detail)[:700], "counts": counts})

    def stopped_checks(where: str, name: str, new: dict, sentence: str, below: str, push, seconds_meant, old_sentence) -> None:
        """One stopped case of the candidate: called stopped; the sentence is the one of what lies in the folder (my own
        reading); what is said below it names what lies there; the push button."""
        reading = new.get("folder_read") or {}
        state = reading.get("state", "none")
        said = stopped_seconds(sentence)
        bare = re.sub(r"^pcbx \w+: ", "", sentence.strip())
        check("(1)", f"{where}: {name} - called STOPPED: 'stopped by you after N s' with the seconds of the press, and the "
                     f"sentence does not begin with 'done'",
              said is not None and not bare.lower().startswith("done") and (seconds_meant is None or abs(said - seconds_meant) <= 2.0)
              and (state == "whole" or "done" not in bare.lower()),
              f"{sentence[:260]} (the press came after {seconds_meant} s by my clock)")
        others = [phrase for other, phrase in ONLY_OF.items() if other != state and phrase in sentence]
        check("(1)", f"{where}: {name} - the sentence says truly what lies in the run folder: by my own reading the folder is "
                     f"'{state}' (names {reading.get('names')}; run.json {reading.get('run_json')}; it names "
                     f"{reading.get('result_named')})",
              all(phrase in sentence for phrase in WORDS[state]) and not others,
              f"{sentence[:300]}" + (f" | words of another state: {others}" if others else ""))
        if below is not None:
            if state == "whole":
                named = "run.json" in below
                missing = [] if named else ["run.json"]
            else:
                expected = list(reading.get("names") or [])[:12]
                missing = [item for item in expected if item not in below]
                if not reading.get("exists") or not expected:
                    under = "\n".join(below.splitlines()[1:])               # the lines under the verdict, not the verdict itself
                    missing = [] if re.search(r"run folder (holds|has|contains)[^\n]*\bnothing\b", under) else \
                        ["a line that says the run folder holds nothing (the folder is empty or was never made)"]
                if state == "lost" and str(reading.get("result_named")) not in below:
                    missing.append(f"the board run.json names ({reading.get('result_named')})")
                if state == "former":
                    if "a former run's files, none of them this run's" not in below:
                        missing.append("the words that the files are a former run's, none of them this run's")
                    if "result board (a COPY" in str(new.get("text_head", "")) or "--- report.md ---" in str(new.get("text_head", "")):
                        missing.append("(shown though it must not be: the former run's result board line or its report)")
                if state == "cut" and not all(board in below for board in reading.get("boards") or []):
                    missing.append("the board file that lies there")
            check("(1)", f"{where}: {name} - the lines under the verdict name what lies in the run folder ('{state}')",
                  not missing, f"missing: {missing} | said: {below[:420]}")
        if state == "whole":
            may = reading.get("run_exit_code") in (0, 1) and not reading.get("moved_parts") and bool(reading.get("result_named"))
            check("(1)", f"{where}: {name} - the push button is live ONLY because a whole result with its files is there (run.json, "
                         f"exit code {reading.get('run_exit_code')}, and the board it names), and the sentence says the result is whole",
                  bool(push) == bool(may) and "its result is whole" in sentence, f"push: {push}; a route result that may be pushed: {may}")
        else:
            check("(1)", f"{where}: {name} - the push button stays grey, and the sentence says so", push is False
                  and "nothing can be put into the open board" in sentence, f"push: {push}; {sentence[-90:]}")
        if old_sentence is not None:
            check("the tree", f"{where}: {name} - the tree's two files call it 'done' (my own red side)",
                  "stopped" not in str(old_sentence).lower() and "done" in str(old_sentence).lower(), str(old_sentence)[:200])

    tree, cand = record["sides"]["tree"], record["sides"]["candidate"]
    for part in ("jobs", "window"):
        old_cases, new_cases = tree[part].get("cases") or {}, cand[part].get("cases") or {}
        said = "meaning" if part == "jobs" else "status"
        for name, new in new_cases.items():
            old = old_cases.get(name) or {}
            push = new.get("can_push") if part == "jobs" else new.get("push")
            if name.startswith("stopped"):
                below = "\n".join(new.get("head_lines") or []) if part == "jobs" else str(new.get("text_head", ""))
                stopped_checks(part, name, new, str(new.get(said, "")), below, push, 1.0, old.get(said))
                if part == "jobs":
                    check("(1)", f"jobs: {name} - the first line of Job.text() is that verdict, and a second press of Stop changes nothing",
                          str(new.get("meaning")) in str(new.get("first_line")) and
                          digits_out((new.get("after_a_second_stop") or {}).get("meaning")) == digits_out(new.get("meaning"))
                          and (new.get("after_a_second_stop") or {}).get("exit_code") == new.get("exit_code"),
                          f"{str(new.get('first_line'))[:200]} | after a second press: {new.get('after_a_second_stop')}")
                    check("(2)", f"jobs: {name} - before the press the job reads as today ('running')",
                          (new.get("before_the_stop") or {}) == (old.get("before_the_stop") or {}), str(new.get("before_the_stop")))
                else:
                    pressed = new.get("right_after_the_press") or {}
                    check("(1)", f"window: {name} - right after the press the window does not call the run done, and after the "
                                 f"end the Stop button is grey and the timer stands",
                          "done" not in str(pressed.get("status", "")).lower() and new.get("stop") is False and new.get("timer") is False,
                          f"right after the press: {pressed}; after the end: stop {new.get('stop')}, timer {new.get('timer')}")
                    check("(2)", f"window: {name} - while it ran the window read as today, and 'Open the run folder' / 'Open the "
                                 f"report' are live as today",
                          digits_out((new.get("while_it_ran") or {}).get("status")) == digits_out((old.get("while_it_ran") or {}).get("status"))
                          and new.get("folder") == old.get("folder") and new.get("report") == old.get("report"),
                          f"{new.get('while_it_ran')}; folder {new.get('folder')}/{old.get('folder')}, report {new.get('report')}/{old.get('report')}")
            else:
                same = digits_out(new.get(said)) == digits_out(old.get(said)) and \
                    (new.get("can_push") if part == "jobs" else new.get("push")) == (old.get("can_push") if part == "jobs" else old.get("push"))
                if part == "jobs":
                    same = same and digits_out(new.get("first_line")) == digits_out(old.get("first_line")) and \
                        [digits_out(line) for line in new.get("head_lines") or []] == [digits_out(line) for line in old.get("head_lines") or []]
                else:
                    same = same and digits_out((str(new.get("text_head")).splitlines() or [""])[0]) == \
                        digits_out((str(old.get("text_head")).splitlines() or [""])[0])
                check("(2)", f"{part}: {name} - reads as today (the tree's words, the same push button)", same,
                      f"{str(new.get(said))[:150]} | the tree: {str(old.get(said))[:150]}")
                late = new.get("after_a_stop_that_came_too_late")
                if late:
                    check("(2)", f"{part}: {name}, and a Stop that came after the end - still not called stopped",
                          "stopped" not in str(late.get(said, "")).lower(), str(late)[:200])
    sentences = {name: str(case.get("meaning")) + " || " + " | ".join(case.get("head_lines") or [])
                 for name, case in (cand["jobs"].get("cases") or {}).items() if name.startswith("stopped")}
    wanted_verdicts = len(sentences) if knows_former_here(record) else len(sentences) - 1
    check("(1)", "the run folders (nothing, a whole result, a board without run.json, run.json without its board, a former run's "
                 "files) get different verdicts: the sentence speaks of what lies there",
          len({digits_out(text.split(" || ")[0]) for text in sentences.values()}) >= wanted_verdicts >= 4,
          json.dumps({name: text.split(" || ")[0][:150] for name, text in sentences.items()})[:700])
    closed_new, closed_old = cand["window"].get("closed_while_it_ran") or {}, tree["window"].get("closed_while_it_ran") or {}
    check("(1)", "window: closed while the run goes on (its question answered yes) - the job is stopped and called so; no window stays",
          "stopped by you after" in str(closed_new.get("meaning")) and len(closed_new.get("questions") or []) == 1
          and not closed_new.get("windows_shown") and closed_new.get("can_push") is False,
          f"{closed_new}"[:400])
    check("the tree", "window: closed while the run goes on - the tree's two files call it 'done' (my own red side)",
          "stopped" not in str(closed_old.get("meaning")).lower() and "done" in str(closed_old.get("meaning")).lower(),
          str(closed_old.get("meaning"))[:200])
    for label, entry in (cand.get("engine") or {}).items():
        sentence = str(entry.get("meaning"))
        if not entry.get("was_running_at_the_stop"):            # the run ended before the Stop came: nothing was stopped
            check("(2)", f"a REAL engine, {label}: it had ended by itself before the Stop - not called stopped",
                  "stopped" not in sentence.lower() and entry.get("board_unchanged"), sentence[:240])
            continue
        stopped_checks("a REAL engine", f"stopped {label}", entry, sentence, "\n".join(entry.get("head_lines") or []),
                       entry.get("can_push"), entry.get("stopped_after_s"), None)
        check("(1)", f"a REAL engine stopped {label}: the saved board is untouched and the first line of Job.text() is the verdict",
              entry.get("board_unchanged") and sentence in str(entry.get("first_line")), str(entry.get("first_line"))[:200])
    twice_new, twice_old = cand.get("engine_twice") or {}, tree.get("engine_twice") or {}
    ended_new, ended_old = twice_new.get("ended_by_itself") or {}, twice_old.get("ended_by_itself") or {}
    check("(2)", "a REAL engine that ENDS BY ITSELF: the candidate's launcher reads as the tree's (the verdict, the lines under it, "
                 "the push button), and neither calls it stopped",
          bool(ended_new) and digits_out(ended_new.get("meaning")) == digits_out(ended_old.get("meaning"))
          and [digits_out(line) for line in ended_new.get("head_lines") or []] == [digits_out(line) for line in ended_old.get("head_lines") or []]
          and ended_new.get("can_push") == ended_old.get("can_push") and ended_new.get("exit_code") == ended_old.get("exit_code")
          and "stopped" not in str(ended_new.get("meaning")).lower() and ended_new.get("run_json_is_there"),
          f"{ended_new.get('first_line')} (push {ended_new.get('can_push')}) | the tree: {ended_old.get('first_line')} (push {ended_old.get('can_push')})")
    again = twice_new.get("second_run_into_the_same_folder_stopped_at_once") or {}
    knows_former = bool(record.get("the_candidates_launcher_knows_a_former_run"))
    if again:
        stale = again.get("was_running_at_the_stop") and again.get("run_json_is_there") and again.get("run_json_is_older_than_this_run")
        check("(1)" if knows_former else "a remark",
              "NOT the button's way (it takes a new folder for every run): a second run started into the folder of a finished "
              "run with launcher.start(out=...) and stopped at once - the FIRST run's result still lies there; the sentence "
              "does not say of the stopped run that IT had finished, and the push is not offered for it",
              not stale or ("the run had already finished" not in str(again.get("meaning")) and not again.get("can_push")),
              f"stopped after {again.get('stopped_after_s')} s; run.json there: {again.get('run_json_is_there')}, older than this run: "
              f"{again.get('run_json_is_older_than_this_run')}, the board there is the first run's: {again.get('the_board_there_is_the_first_runs')}; "
              f"said: {str(again.get('meaning'))[:200]}; push {again.get('can_push')}", counts=knows_former)
        if knows_former and stale:
            stopped_checks("a REAL engine", "a second run into a finished run's folder, stopped at once", again, str(again.get("meaning")),
                           "\n".join(again.get("head_lines") or []), again.get("can_push"), again.get("stopped_after_s"), None)
            check("(1)", "a REAL engine, that second run: start() itself noted the stamp of the run.json that lay there, and the "
                         "saved board is untouched",
                  again.get("held_before") not in (None, "no such name", "None") and again.get("board_unchanged"),
                  f"held_before: {again.get('held_before')}")
    third = twice_new.get("third_run_into_the_same_folder_ends_by_itself") or {}
    if third:
        check("(2)", "a REAL engine, a THIRD run into that folder (it still holds the first run's files) that ENDS BY ITSELF: it reads "
                     "as the first run did - its own verdict, its own run.json (written after its start), the push as after any run; "
                     "not called stopped",
              digits_out(third.get("meaning")) == digits_out(ended_new.get("meaning")) and third.get("can_push") == ended_new.get("can_push")
              and third.get("exit_code") == ended_new.get("exit_code") and "stopped" not in str(third.get("meaning")).lower()
              and (third.get("folder_read") or {}).get("state") == "whole",
              f"{third.get('first_line')} (push {third.get('can_push')}); my reading of the folder: {(third.get('folder_read') or {}).get('state')}, "
              f"run.json written {(third.get('folder_read') or {}).get('run_json_written_s_after_the_start')} s after its start")
    fourth = twice_new.get("fourth_run_into_the_same_folder_stopped_after_6_s") or {}
    if fourth and fourth.get("was_running_at_the_stop"):
        stopped_checks("a REAL engine", "a fourth run into that folder, stopped after the engine has cleared it", fourth,
                       str(fourth.get("meaning")), "\n".join(fourth.get("head_lines") or []), fourth.get("can_push"),
                       fourth.get("stopped_after_s"), None)
    for part in ("window",):
        for side_name, side in (("candidate", cand), ("tree", tree)):
            cases = side[part].get("cases") or {}
            check("(3)", f"the {side_name}'s window was built in KiCad's Python without an error and nothing was shown",
                  not side[part].get("error") and bool(cases) and not any(case.get("shown") or case.get("windows_shown") for case in cases.values()),
                  str(side[part].get("error") or "")[:300])
    return checks


def measure() -> int:
    data = DATA_BASE / m.CANDIDATE.name
    scratch = m.WORK / m.CANDIDATE.name / "b603"
    data.mkdir(parents=True, exist_ok=True)
    scratch.mkdir(parents=True, exist_ok=True)
    os.environ["KICAD_API_SOCKET"] = m.NOWHERE
    files = ("pcbx/plugin/pcbx_kicad/launcher.py", "pcbx/plugin/pcbx_kicad/action.py", "pcbx/tests/test_plugin_shell.py",
             "pcbx/plugin/README.md")
    before = {side: {name: m.sha(root / name)[:12] for name in files} for side, root in (("tree", m.ROOT), ("candidate", m.CANDIDATE))}
    record = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": m.rel(m.CANDIDATE), "files": before, "sides": {},
              "the_candidates_launcher_knows_a_former_run": "former run" in (m.CANDIDATE / files[0]).read_text(encoding="utf-8")}
    print(f"{m.stamp()} the files: {before}; the candidate's launcher knows a former run: "
          f"{record['the_candidates_launcher_knows_a_former_run']}", flush=True)
    for label, root in (("tree", m.ROOT), ("candidate", m.CANDIDATE)):
        side = {"jobs": jobs_part(label, root, scratch)}
        print(f"{m.stamp()} {label}, Job over my own processes: " + "; ".join(
            f"{name}: {case['meaning'][:70]} (push {case['can_push']})" for name, case in side["jobs"]["cases"].items()), flush=True)
        side["window"] = window_part(label, root, scratch)
        print(f"{m.stamp()} {label}, the window: error {side['window'].get('error')}; " + "; ".join(
            f"{name}: {case['status'][:70]} (push {case['push']})" for name, case in (side["window"].get("cases") or {}).items()), flush=True)
        side["engine"] = {}
        for seconds in ((4.0, 14.0, 0.0) if label == "candidate" else (4.0,)):
            entry = engine_part(label, root, scratch, seconds)
            name = f"{seconds:.0f} s" if seconds > 0 else "when the result board appeared"
            side["engine"][name] = entry
            print(f"{m.stamp()} {label}, a real engine stopped {name} ({entry['stopped_after_s']} s; it was running: "
                  f"{entry['was_running_at_the_stop']}): exit {entry['exit_code']}, {entry['meaning'][:110]}; run.json there: "
                  f"{entry['run_json_is_there']}; result board: {entry['result_board']}; in the run folder: "
                  f"{entry['files_in_the_run_folder']}; push {entry['can_push']}", flush=True)
        side["engine_twice"] = engine_twice_part(label, root, scratch)
        ended, again = side["engine_twice"]["ended_by_itself"], side["engine_twice"]["second_run_into_the_same_folder_stopped_at_once"]
        print(f"{m.stamp()} {label}, a real engine that ended by itself ({ended['seconds']} s): exit {ended['exit_code']}, "
              f"{ended['meaning'][:90]}; push {ended['can_push']}. A second run into the same folder, stopped at once "
              f"({again['stopped_after_s']} s; it was running: {again['was_running_at_the_stop']}): {again['meaning'][:120]}; "
              f"run.json there: {again['run_json_is_there']} (older than this run: {again['run_json_is_older_than_this_run']}); "
              f"push {again['can_push']}", flush=True)
        for name in ("third_run_into_the_same_folder_ends_by_itself", "fourth_run_into_the_same_folder_stopped_after_6_s"):
            more = side["engine_twice"].get(name)
            if more:
                print(f"{m.stamp()} {label}, {name.replace('_', ' ')}: exit {more['exit_code']}, {more['meaning'][:120]}; my reading of "
                      f"the folder: {more['folder_read']['state']}; push {more['can_push']}", flush=True)
        record["sides"][label] = side
        m.write(data / "stop.json", record)
    record["checks"] = judge(record)
    record["files_after"] = {side: {name: m.sha(root / name)[:12] for name in files} for side, root in (("tree", m.ROOT), ("candidate", m.CANDIDATE))}
    record["stood_still"] = record["files_after"] == before
    record["ok"] = all(entry["ok"] for entry in record["checks"] if entry["counts"]) and record["stood_still"]
    record["not_ok"] = [entry for entry in record["checks"] if not entry["ok"] and entry["counts"]]
    record["remarks"] = [entry for entry in record["checks"] if not entry["counts"]]
    m.write(data / "stop.json", record)
    counted = [entry for entry in record["checks"] if entry["counts"]]
    print(f"{m.stamp()} B-603, the stop: {len(counted)} checks that count, {len(record['not_ok'])} NOT as asked; "
          f"{len(record['remarks'])} remarks that do not count; the files stood still: {record['stood_still']}", flush=True)
    for entry in record["not_ok"]:
        print(f"   NOT OK {entry['point']} {entry['what']}: {entry['detail'][:400]}", flush=True)
    for entry in record["remarks"]:
        print(f"   REMARK ({'as it should be' if entry['ok'] else 'TO BE SAID'}) {entry['what']}: {entry['detail'][:400]}", flush=True)
    print(f"{m.stamp()} END OF THE STOP MEASUREMENT: {'everything as asked' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


_WIDTH_WINDOW = r"""
import ctypes, json, os, subprocess, sys, time
plugin_dir, home, board_path, folders_file = sys.argv[1:5]
sys.path.insert(0, plugin_dir)
import wx
app = wx.App(False)
import pcbx_kicad
from pcbx_kicad import action, launcher
with open(folders_file, "r", encoding="utf-8") as handle:
    FOLDERS = json.load(handle)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
wx.MessageBox = lambda *args, **named: wx.YES            # no box is ever shown

def job_over(folder, program, *arguments):
    process = subprocess.Popen([sys.executable, "-c", program] + list(arguments), stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return launcher.Job("route", board_path, home, folder, process, folder + ".log", ["pcbx", "route", board_path])

def fits(control, text, width):
    # the longest beginning of `text` whose drawn width is at most `width` pixels in the control's font
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if control.GetTextExtent(text[:middle]).GetWidth() <= width:
            low = middle
        else:
            high = middle - 1
    return low

def measure(window):
    window.SendSizeEvent()                        # laid out as a shown window would be - it is NOT shown
    window.Layout()
    panel = window.status.GetParent()
    panel.Layout()
    status, text = window.status, window.text
    label = status.GetLabel()
    position, size = status.GetPosition(), status.GetSize()
    room = panel.GetClientSize().GetWidth() - position.x - 8          # up to the right border of 8 the sizer gives
    seen = min(size.GetWidth(), panel.GetClientSize().GetWidth() - position.x)
    first = (text.GetValue().splitlines() or [""])[0]
    font = status.GetFont()
    flags = status.GetWindowStyleFlag()
    shown_chars = fits(status, label, seen)
    return {"label": label, "label_chars": len(label), "label_px": status.GetTextExtent(label).GetWidth(),
            "status_size": [size.GetWidth(), size.GetHeight()], "status_at": [position.x, position.y],
            "panel_client": list(panel.GetClientSize()), "frame_client": list(window.GetClientSize()), "frame_size": list(window.GetSize()),
            "room_px": room, "px_of_the_label_inside_the_window": seen, "chars_inside_the_window": shown_chars,
            "the_label_ends_inside_the_window_with": label[max(0, shown_chars - 40):shown_chars],
            "cut_off": label[shown_chars:], "fits": shown_chars >= len(label),
            "ellipsis_style": bool(flags & (wx.ST_ELLIPSIZE_START | wx.ST_ELLIPSIZE_MIDDLE | wx.ST_ELLIPSIZE_END)),
            "no_autoresize_style": bool(flags & wx.ST_NO_AUTORESIZE), "lines_in_the_label": label.count("\n") + 1,
            "frame_can_be_resized": bool(window.GetWindowStyleFlag() & wx.RESIZE_BORDER),
            "frame_can_be_maximized": bool(window.GetWindowStyleFlag() & wx.MAXIMIZE_BOX),
            "font": [font.GetPointSize(), font.GetFaceName()],
            "text_box_first_line_is_the_label": first == label, "text_box_does_not_wrap": bool(text.GetWindowStyleFlag() & wx.TE_DONTWRAP),
            "text_box_size": list(text.GetSize()), "first_line_px_in_the_text_box": text.GetTextExtent(first).GetWidth(),
            "chars_of_the_first_line_inside_the_text_box": fits(text, first, text.GetClientSize().GetWidth() - 8),
            "shown": bool(window.IsShown()),
            "windows_shown": [str(w.GetTitle()) for w in wx.GetTopLevelWindows() if w.IsShown()]}

out = {"python": sys.version.split()[0], "wx": wx.version(), "cases": {}, "error": None}
try:
    try:
        out["system_dpi"] = ctypes.windll.user32.GetDpiForSystem()
        out["this_process_is_dpi_aware"] = bool(ctypes.windll.user32.IsProcessDPIAware())
    except Exception as error:
        out["system_dpi"] = "not read: " + str(error)
    out["display_ppi"] = list(wx.GetDisplayPPI())
    out["screen_px"] = list(wx.GetDisplaySize())
    for name in ("nothing", "whole", "board_only", "record_only"):
        job = job_over(FOLDERS[name], "import time; time.sleep(600)")
        window = action.RunWindow(None, job)            # built, never shown
        window.on_timer(None)
        entry = {"while_it_runs": measure(window)}
        try:
            entry["scale"] = float(window.GetDPIScaleFactor())
        except Exception:
            entry["scale"] = None
        if name == "nothing":
            time.sleep(11.0)                            # so that the sentence has two digits of seconds, as a real stop has
        window.on_stop(None)
        job.wait(30)
        window.on_timer(None)
        entry["after_the_stop"] = measure(window)
        window.SetSize((1477, 640))                     # as wide as the owner's KiCad window stands on his screen today
        entry["after_the_stop_in_a_window_1477_wide"] = measure(window)
        window.timer.Stop()
        window.Destroy()
        out["cases"]["stopped | " + name] = entry
    for code in (0, 1, 2):
        job = job_over(FOLDERS["whole" if code in (0, 1) else "nothing"], "import sys; sys.exit(int(sys.argv[1]))", str(code))
        job.wait(30)
        window = action.RunWindow(None, job)
        window.on_timer(None)
        out["cases"]["ended by itself with %d" % code] = {"after_the_end": measure(window)}
        window.timer.Stop()
        window.Destroy()
except Exception:
    import traceback
    out["error"] = traceback.format_exc()[-1500:]
print("RESULT " + json.dumps(out))
"""


def width() -> int:
    """What the result window does with the long verdict line of a stopped run (the coordinator's question of 22:28): the
    window is built in KiCad's own Python and NEVER SHOWN; the label's drawn width is held against the room the window
    gives it - for the candidate's window and, beside it, the tree's (its longest lines of today)."""
    if str(m.ROOT) not in sys.path:
        sys.path.insert(0, str(m.ROOT))
    from pcbx import kicad
    data = DATA_BASE / m.CANDIDATE.name
    scratch = m.WORK / m.CANDIDATE.name / "b603"
    data.mkdir(parents=True, exist_ok=True)
    scratch.mkdir(parents=True, exist_ok=True)
    os.environ["KICAD_API_SOCKET"] = m.NOWHERE
    board = str(next((m.WORK / FIXTURE / "in").glob("*.kicad_pcb")))
    record = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": m.rel(m.CANDIDATE), "sides": {}}
    for label, root in (("tree", m.ROOT), ("candidate", m.CANDIDATE)):
        prepared = prepare_folders(scratch / f"width_{label}")
        folders_file = scratch / f"width_{label}_folders.json"
        m.write(folders_file, {name: str(folder) for name, folder in prepared["folders"].items()})
        try:
            output = kicad.run_python(_WIDTH_WINDOW, [str(root / "pcbx" / "plugin"), str(m.ROOT), board, str(folders_file)], timeout=600)
            line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
            answer = json.loads(line[7:]) if line else {"error": "no result line: " + output[-600:]}
        except Exception as error:                               # noqa: BLE001
            answer = {"error": f"{type(error).__name__}: {str(error)[-900:]}"}
        answer["files"] = {name: m.sha(root / name)[:12] for name in m.WINDOW_FILES}
        record["sides"][label] = answer
        print(f"{m.stamp()} {label} ({answer['files']}): error {answer.get('error')}; system dpi {answer.get('system_dpi')}, "
              f"display ppi {answer.get('display_ppi')}, screen {answer.get('screen_px')}", flush=True)
        for name, case in (answer.get("cases") or {}).items():
            for moment, seen in case.items():
                if not isinstance(seen, dict):
                    continue
                print(f"   {name} | {moment}: {seen['label_chars']} characters, {seen['label_px']} px drawn; the window gives "
                      f"{seen['room_px']} px (frame {seen['frame_size']}, font {seen['font']}); fits: {seen['fits']}; "
                      f"{seen['chars_inside_the_window']} characters inside the window, ending '...{seen['the_label_ends_inside_the_window_with'][-28:]}'"
                      + (f"; CUT OFF: '{seen['cut_off'][:70]}'" if seen["cut_off"] else "")
                      + f"; shown: {seen['shown']}", flush=True)
    anything_shown = any(seen.get("shown") or seen.get("windows_shown") for side in record["sides"].values()
                         for case in (side.get("cases") or {}).values() for seen in case.values() if isinstance(seen, dict))
    record["nothing_was_shown"] = not anything_shown
    record["ok"] = not any(side.get("error") for side in record["sides"].values()) and not anything_shown
    m.write(data / "width.json", record)
    print(f"{m.stamp()} written: {m.rel(data / 'width.json')}; no error and nothing shown: {record['ok']}", flush=True)
    print(f"{m.stamp()} END OF THE WIDTH PROBE: {'measured' if record['ok'] else 'NOT measured as meant'}", flush=True)
    return 0 if record["ok"] else 1


def readme() -> int:
    """For reading: what the candidate's README says of Stop, and its section 'Tested, and not tested' against the tree's."""
    import difflib
    new = (m.CANDIDATE / "pcbx/plugin/README.md").read_text(encoding="utf-8").splitlines()
    old = (m.ROOT / "pcbx/plugin/README.md").read_text(encoding="utf-8").splitlines()
    print("--- lines of the candidate's README that name Stop or 'stopped':")
    for number, line in enumerate(new, start=1):
        if "Stop" in line or "stopped" in line:
            print(f"{number}: {line}")
    print("--- the README against the tree's:")
    for line in difflib.unified_diff(old, new, "the tree", "the candidate", lineterm="", n=0):
        print(line)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("command", choices=("measure", "readme", "width"))
    args = parser.parse_args(argv)
    m.set_candidate((m.ROOT / args.candidate) if not Path(args.candidate).is_absolute() else Path(args.candidate))
    return {"measure": measure, "readme": readme, "width": width}[args.command]()


if __name__ == "__main__":
    sys.exit(main())
