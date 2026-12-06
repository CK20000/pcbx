"""
bench/verify/b600_plugin.py - CHECKER-B's own measurement for the verification of task B-600 (the plugin shell,
pcbx/plugin/; swarm/INTERFACES.md section 8).

    python bench/verify/b600_plugin.py measure      everything below -> results/verify_data/B-600/data.json
    python bench/verify/b600_plugin.py report --verdict pass|fail --summary "..."      -> results/verify/B-600.md

The accept text of B-600: "INTERFACES 8; the plugin module loads in KiCad 9's Python without error
(`pcbx.kicad.run_python`); it starts the engine of ES/.venv as a separate process on the saved file, never edits the
open board; the install script only prints; what could not be tested without the KiCad window is stated".

What is measured here, none of it with the BUILDER's tests:

  1  load       in KiCad's own Python: `import pcbx_kicad` from ES/pcbx/plugin; what was registered with KiCad
                (pcbnew's registry of action plugins is watched), the button's name, toolbar flag and icon
  2  process    in KiCad's Python the button's own code path - PcbxAction().Run() with the two windows replaced by
                stand-ins, GetBoard() answered by a board KiCad loaded - starts the engine: every process the
                plugin starts is recorded (subprocess.Popen is watched): program, arguments, folder, pid; the run
                folder the engine wrote; whether the package `pcbx` was imported into KiCad's Python (it must not)
  3  the board  every call the plugin makes on the board object is recorded (a recording stand-in round the real
                board); the board is saved by KiCad before and after Run() and the two files compared; the files
                of the project folder are hashed before and after (only pcbx_out/ may be new); the sources of the
                plugin are read with `ast`: which names of `pcbnew` they touch
  4  install    `python -m pcbx.plugin.install` under an audit hook (PEP 578): every file opened for writing, every
                folder made, every link, copy, removal and every program started is recorded; its output
  5  README     the section that says what was not tested

Scratch: tmp/checker-b/verify_b600/ (a copy of a small project; the engine's run folders land beside it).
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pcbx import kicad                                            # noqa: E402

DATA = ROOT / "results" / "verify_data" / "B-600"
SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b600"
EVIDENCE = ROOT / "results" / "verify" / "B-600.md"
PLUGIN = ROOT / "pcbx" / "plugin"
PROJECT = ROOT / "boards" / "public_devobordo"                     # a small real project (2 layers, 40 parts)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ------------------------------------------------------------------------------------------------- in KiCad's Python
_LOAD = r'''
import json, os, sys
plugin_dir = sys.argv[1]
sys.path.insert(0, plugin_dir)
import pcbnew
seen = []
registry = getattr(pcbnew, "PYTHON_ACTION_PLUGINS", None)
if registry is not None and hasattr(registry, "register_action"):
    real = registry.register_action
    def watch(plugin, *more):
        seen.append(type(plugin).__name__)
        return real(plugin, *more)
    try:
        registry.register_action = watch
    except Exception as error:
        seen.append("the registry cannot be watched: " + str(error))
out = {"python": sys.version.split()[0], "kicad": pcbnew.GetBuildVersion(), "error": None}
try:
    import pcbx_kicad
    from pcbx_kicad import action, launcher
    plugin = action.PcbxAction()
    out.update({"registered_with_kicad": seen, "is_action_plugin": isinstance(plugin, pcbnew.ActionPlugin),
                "name": plugin.name, "category": plugin.category, "description": plugin.description,
                "toolbar_button": bool(plugin.show_toolbar_button), "icon": plugin.icon_file_name,
                "icon_exists": os.path.isfile(plugin.icon_file_name),
                "module_file": os.path.abspath(pcbx_kicad.__file__),
                "launcher_imports": sorted(name for name in ("wx", "pcbnew") if name in vars(launcher)),
                "pcbx_package_in_this_python": sorted(name for name in sys.modules if name == "pcbx" or name.startswith("pcbx."))})
except Exception as error:
    import traceback
    out["error"] = traceback.format_exc()[-1500:]
print("RESULT " + json.dumps(out))
'''

_RUN = r'''
import hashlib, json, os, subprocess, sys, time
plugin_dir, board_path, command, scratch = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
sys.path.insert(0, plugin_dir)
import pcbnew
import wx
import pcbx_kicad
from pcbx_kicad import action, launcher

def sha(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()

# every process the plugin starts
started = []
RealPopen = subprocess.Popen
class Watch(RealPopen):
    def __init__(self, args, *more, **named):
        started.append({"args": [str(part) for part in (args if isinstance(args, (list, tuple)) else [args])],
                        "cwd": named.get("cwd"), "stdin": str(named.get("stdin")),
                        "env_without_kicads_python": all(name not in (named.get("env") or os.environ)
                                                         for name in ("PYTHONHOME", "PYTHONPATH"))})
        RealPopen.__init__(self, args, *more, **named)
        started[-1]["pid"] = self.pid
subprocess.Popen = Watch

# the board KiCad has "open": a real board object, every use of it by the plugin recorded
real_board = pcbnew.LoadBoard(board_path)
calls = []
class Recorder(object):
    def __getattr__(self, name):
        calls.append(name)
        return getattr(real_board, name)
pcbnew.GetBoard = lambda: Recorder()

before_file = os.path.join(scratch, "open_board_before.kicad_pcb")
after_file = os.path.join(scratch, "open_board_after.kicad_pcb")
pcbnew.SaveBoard(before_file, real_board, True)
counts_before = [len(real_board.GetTracks()), len(real_board.GetFootprints()), real_board.GetNetCount(), len(real_board.Zones())]

# the two windows of the button, replaced: the choice answers `command`, the result window keeps its job
asked, windows, messages = [], [], []
def choose(parent, path):
    asked.append(path)
    return command
class Window(object):
    def __init__(self, parent, job):
        windows.append(job)
    def Show(self):
        pass
action._ask_action = choose
action.RunWindow = Window
action._editor_window = lambda: None
wx.MessageBox = lambda *args, **named: messages.append(str(args[0]) if args else "")

error = None
try:
    action.PcbxAction().Run()
except Exception:
    import traceback
    error = traceback.format_exc()[-1500:]

out = {"error": error, "asked_for": asked, "messages": messages, "own_pid": os.getpid(), "started": started,
       "board_calls": calls, "job": None}
if windows:
    job = windows[0]
    job.wait(900)
    report = job.report_path()
    run_json = None
    try:
        with open(os.path.join(job.out, "run.json"), "r", encoding="utf-8") as handle:
            run_json = json.load(handle)
    except Exception:
        pass
    text = job.text()
    out["job"] = {"argv": job.argv, "exit_code": job.exit_code, "meaning": job.meaning(), "out": job.out,
                  "home": job.home, "log": job.log_path, "report": report,
                  "out_files": sorted(os.listdir(job.out)) if os.path.isdir(job.out) else None,
                  "text_first_line": text.splitlines()[0] if text else "", "text_names_the_report":
                  bool(report) and ("--- " + os.path.basename(report) + " ---") in text, "text_length": len(text),
                  "run_json": {key: run_json.get(key) for key in ("command", "input", "input_sha256", "exit_code",
                                                                  "input_unchanged", "result")} if run_json else None,
                  "seconds": round(job.seconds, 1)}
    # the result window itself, built with wx in this Python but never shown
    try:
        app = wx.App(False)
        from pcbx_kicad import action as fresh
        import importlib
        real_window = importlib.reload(fresh).RunWindow(None, job)
        real_window.on_timer(None)
        out["window"] = {"status": real_window.status.GetLabel(), "text_length": len(real_window.text.GetValue()),
                         "stop_enabled": real_window.stop_button.IsEnabled(),
                         "folder_enabled": real_window.folder_button.IsEnabled(),
                         "report_enabled": real_window.report_button.IsEnabled(), "shown": real_window.IsShown()}
        real_window.timer.Stop()
        real_window.Destroy()
    except Exception as window_error:
        out["window"] = {"error": str(window_error)[:300]}
pcbnew.SaveBoard(after_file, real_board, True)
counts_after = [len(real_board.GetTracks()), len(real_board.GetFootprints()), real_board.GetNetCount(), len(real_board.Zones())]
out["open_board"] = {"saved_before_sha256": sha(before_file), "saved_after_sha256": sha(after_file),
                     "counts_before": counts_before, "counts_after": counts_after,
                     "file_name_of_the_board": real_board.GetFileName()}
out["pcbx_package_in_this_python"] = sorted(name for name in sys.modules if name == "pcbx" or name.startswith("pcbx."))
print("RESULT " + json.dumps(out))
'''

# the button on a board that has no file yet, and on one whose file is gone: a message, no process
_NOFILE = r'''
import json, os, subprocess, sys
plugin_dir = sys.argv[1]
sys.path.insert(0, plugin_dir)
import pcbnew
import wx
import pcbx_kicad
from pcbx_kicad import action
started, messages, asked = [], [], []
RealPopen = subprocess.Popen
class Watch(RealPopen):
    def __init__(self, args, *more, **named):
        started.append([str(part) for part in args])
        RealPopen.__init__(self, args, *more, **named)
subprocess.Popen = Watch
wx.MessageBox = lambda *args, **named: messages.append(str(args[0]) if args else "")
action._editor_window = lambda: None
action._ask_action = lambda parent, path: asked.append(path) or "check"
out = {}
for label, name in (("no file yet", ""), ("file is gone", os.path.join(sys.argv[2], "not_there.kicad_pcb"))):
    class Board(object):
        def GetFileName(self, value=name):
            return value
    pcbnew.GetBoard = lambda: Board()
    del messages[:]
    error = None
    try:
        action.PcbxAction().Run()
    except Exception as problem:
        error = repr(problem)
    out[label] = {"error": error, "messages": list(messages), "asked": len(asked), "processes_started": len(started)}
print("RESULT " + json.dumps(out))
'''

# `python -m pcbx.plugin.install` under an audit hook: what it opens for writing, makes, removes, links, starts
_AUDIT = r'''
import json, runpy, sys
events = []
WATCHED = ("os.mkdir", "os.rename", "os.remove", "os.rmdir", "os.symlink", "os.link", "os.truncate", "os.chmod",
           "os.utime", "shutil.copyfile", "shutil.copytree", "shutil.move", "shutil.rmtree", "shutil.copymode",
           "shutil.copystat", "subprocess.Popen", "os.system", "os.startfile", "os.exec", "os.spawn",
           "winreg.CreateKey", "winreg.SetValue", "socket.connect")
def hook(event, args):
    if event == "open":
        path, mode, flags = (list(args) + [None, None, None])[:3]
        writes = (isinstance(mode, str) and any(letter in mode for letter in "wax+")) or \
                 (isinstance(flags, int) and flags & 3 != 0 and mode is None)
        if writes:
            events.append(["open for writing", str(path), str(mode)])
    elif event == "subprocess.Popen":
        command = args[1] if len(args) > 1 else args[0]
        events.append([event, " ".join(str(part) for part in command) if isinstance(command, (list, tuple))
                       else str(command)])
    elif event in WATCHED:
        events.append([event, str(args[0])[:300] if args else ""])
sys.addaudithook(hook)
code = 0
try:
    sys.argv = ["pcbx.plugin.install"] + sys.argv[1:]
    runpy.run_module("pcbx.plugin.install", run_name="__main__")
except SystemExit as stop:
    code = stop.code or 0
sys.stderr.write("AUDIT " + json.dumps({"exit_code": code, "events": events}) + "\n")
'''


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(folder: Path, skip: str = "") -> Dict[str, str]:
    found = {}
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder).as_posix()
        if path.is_file() and "__pycache__" not in relative and not (skip and relative.startswith(skip)):
            found[relative] = sha256_of(path)
    return found


def in_kicad(script: str, arguments: List[str], timeout: float = 1200.0) -> dict:
    output = kicad.run_python(script, arguments, timeout=timeout)
    line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
    if line is None:
        return {"error": "no result line: " + output[-600:]}
    return json.loads(line[7:])


def png_size(path: Path):
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return list(struct.unpack(">II", data[16:24]))


# ------------------------------------------------------------------------------------------------- the sources
def source_facts() -> dict:
    """What the sources of the plugin touch of KiCad's API: every attribute of the module `pcbnew`, every method
    called on the result of pcbnew.GetBoard(), whether that result is kept in a name, and the imports."""
    facts = {"files": {}, "pcbnew_names": [], "on_the_board": [], "board_kept_in_a_name": [], "imports": {},
             "other_api_modules": []}
    for path in sorted((PLUGIN / "pcbx_kicad").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        parsed = ast.parse(text)
        names, on_board, kept, imports = set(), set(), [], set()
        for node in ast.walk(parsed):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.add(("." * node.level) + (node.module or ""))
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "pcbnew":
                names.add(node.attr)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Call):
                inner = node.value.func
                if isinstance(inner, ast.Attribute) and isinstance(inner.value, ast.Name) and inner.value.id == "pcbnew" \
                        and inner.attr == "GetBoard":
                    on_board.add(node.attr)
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
                value = node.value
                if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) \
                        and isinstance(value.func.value, ast.Name) and value.func.value.id == "pcbnew" \
                        and value.func.attr == "GetBoard":
                    kept.append(f"{path.name}:{node.lineno}")
        facts["files"][path.name] = {"lines": len(text.splitlines()), "sha256": sha256_of(path)}
        facts["imports"][path.name] = sorted(imports)
        facts["pcbnew_names"] = sorted(set(facts["pcbnew_names"]) | names)
        facts["on_the_board"] = sorted(set(facts["on_the_board"]) | on_board)
        facts["board_kept_in_a_name"] += kept
        facts["other_api_modules"] = sorted(set(facts["other_api_modules"]) | {name for name in imports
                                                                             if name.split(".")[0] in ("kipy", "kicad", "pcbx")})
    return facts


# ------------------------------------------------------------------------------------------------- the measurement
def measure() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    project = SCRATCH / "project"
    shutil.copytree(PROJECT, project)
    board = next(project.glob("*.kicad_pcb"))
    data = {"made": now(), "plugin_files": tree(PLUGIN), "board": board.name,
            "project_copied_from": PROJECT.relative_to(ROOT).as_posix()}

    print("1 load in KiCad's Python", flush=True)
    data["load"] = in_kicad(_LOAD, [str(PLUGIN)])
    icon = PLUGIN / "pcbx_kicad" / "icon.png"
    data["icon_png_size"] = png_size(icon) if icon.is_file() else None

    data["runs"] = {}
    for command in ("rules", "check"):
        print(f"2 the button's code path: {command}", flush=True)
        before = tree(project, skip="pcbx_out/")
        answer = in_kicad(_RUN, [str(PLUGIN), str(board), command, str(SCRATCH)])
        after = tree(project, skip="pcbx_out/")
        answer["project_files"] = len(before)
        answer["project_changes"] = sorted([f"changed: {name}" for name in before if name in after and after[name] != before[name]]
                                           + [f"removed: {name}" for name in before if name not in after]
                                           + [f"new: {name}" for name in after if name not in before])
        answer["board_sha256_before"] = before.get(board.name)
        answer["board_sha256_after"] = after.get(board.name)
        answer["new_beside_the_board"] = sorted(path.name for path in project.iterdir()
                                                if path.name not in {name.split("/")[0] for name in before})
        data["runs"][command] = answer

    data["no_file"] = in_kicad(_NOFILE, [str(PLUGIN), str(SCRATCH)])

    print("3 the sources", flush=True)
    data["sources"] = source_facts()

    print("4 the install script under an audit hook", flush=True)
    profile = SCRATCH / "profile"                         # an empty stand-in for the user's folder
    profile.mkdir()
    environment = dict(os.environ, USERPROFILE=str(profile), HOME=str(profile), PYTHONIOENCODING="utf-8")
    plugin_before = tree(PLUGIN)
    done = subprocess.run([sys.executable, "-c", _AUDIT], cwd=str(ROOT), env=environment, capture_output=True, text=True,
                          creationflags=NO_WINDOW, timeout=300, encoding="utf-8", errors="replace")
    audit_line = next((line for line in (done.stderr or "").splitlines() if line.startswith("AUDIT ")), None)
    audit = json.loads(audit_line[6:]) if audit_line else {"exit_code": done.returncode, "events": None}
    printed = (done.stdout or "").splitlines()
    given = subprocess.run([sys.executable, "-c", _AUDIT, "--kicad", "9.0"], cwd=str(ROOT), env=environment,
                           capture_output=True, text=True, creationflags=NO_WINDOW, timeout=300, encoding="utf-8",
                           errors="replace")
    given_line = next((line for line in (given.stderr or "").splitlines() if line.startswith("AUDIT ")), None)
    given_audit = json.loads(given_line[6:]) if given_line else {"exit_code": given.returncode, "events": None}
    data["install_with_series_given"] = {"exit_code": given_audit["exit_code"], "audit_events": given_audit["events"],
                                         "same_text": (given.stdout or "").splitlines() == printed}
    data["install"] = {"exit_code": audit["exit_code"], "audit_events": audit["events"], "printed_lines": len(printed),
                       "printed": printed, "stderr_other": [line for line in (done.stderr or "").splitlines()
                                                            if not line.startswith("AUDIT ")][-5:],
                       "stand_in_profile_entries_after": sorted(path.name for path in profile.rglob("*")),
                       "plugin_folder_changed": tree(PLUGIN) != plugin_before,
                       "names_mklink": any("mklink /J" in line for line in printed),
                       "names_copy": any("xcopy" in line for line in printed),
                       "says_nothing_was_run": any("NOTHING HAS BEEN" in line and "WRITTEN" in line for line in printed)}

    print("5 the README", flush=True)
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8").splitlines()
    start = next((index for index, line in enumerate(readme) if line.startswith("**Not tested")), None)
    items: List[str] = []
    for line in (readme[start + 1:] if start is not None else []):
        if line.startswith("- "):
            items.append(line[2:].strip())
        elif line.startswith("  ") and items:
            items[-1] += " " + line.strip()               # a bullet that goes on in the next line
    data["readme"] = {"lines": len(readme), "not_tested_heading": readme[start] if start is not None else None,
                      "not_tested_items": items}
    (DATA / "data.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("written: results/verify_data/B-600/data.json")
    return 0


# ------------------------------------------------------------------------------------------------- the evidence file
def table(header: List[str], rows: List[List[object]]) -> List[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    return lines + ["| " + " | ".join(str(cell).replace("|", "\\|").replace("\n", " ") for cell in row) + " |" for row in rows]


def report(verdict: str, summary: str) -> int:
    data = json.loads((DATA / "data.json").read_text(encoding="utf-8"))
    load, sources, install, readme = data["load"], data["sources"], data["install"], data["readme"]
    lines = ["# B-600 - the plugin shell (pcbx/plugin/): verification by CHECKER-B (own measurement)", "",
             f"Measured {data['made']} by `python bench/verify/b600_plugin.py measure`, written {now()}. Task B-600 "
             "(BUILDER-C); verified by CHECKER-B on the coordinator's decision D-117. Accept text: \"INTERFACES 8; the "
             "plugin module loads in KiCad 9's Python without error (`pcbx.kicad.run_python`); it starts the engine of "
             "ES/.venv as a separate process on the saved file, never edits the open board; the install script only "
             "prints; what could not be tested without the KiCad window is stated\".", "",
             "**How it was measured.** Nothing of the BUILDER's tests was used. In KiCad's own Python (started through "
             "`pcbx.kicad.run_python`, no window) the button's own code path `PcbxAction().Run()` was executed on a "
             f"copy of `{data['project_copied_from']}` in scratch: `pcbnew.GetBoard()` answered by a board KiCad itself "
             "loaded, wrapped so that every use of it is recorded; the two windows replaced by stand-ins (the choice "
             "answers the command, the result window keeps its job); `subprocess.Popen` watched, so that every "
             "process the plugin starts is recorded. The install script was run under a Python audit hook (PEP 578) "
             "with an empty stand-in for the user's folder.", "",
             f"**Verdict: {verdict.upper()}** - {summary}", ""]
    lines += ["## 1. The plugin loads in KiCad 9's Python", ""]
    lines += table(["What", "Measured"], [
        ["KiCad / its Python", f"{load.get('kicad')} / Python {load.get('python')}"],
        ["`import pcbx_kicad` from `ES/pcbx/plugin`", "no error" if not load.get("error") else "ERROR: " + str(load["error"])[-300:]],
        ["Registered with KiCad (`pcbnew.PYTHON_ACTION_PLUGINS.register_action` watched)", ", ".join(load.get("registered_with_kicad") or []) or "nothing seen"],
        ["The action is a `pcbnew.ActionPlugin`", load.get("is_action_plugin")],
        ["Name / category", f"{load.get('name')} / {load.get('category')}"],
        ["Toolbar button asked for", load.get("toolbar_button")],
        ["Icon", f"{load.get('icon')} - exists: {load.get('icon_exists')}, PNG {data.get('icon_png_size')}"],
        ["`launcher.py` uses wx or pcbnew", ", ".join(load.get("launcher_imports") or []) or "neither"],
        ["Package `pcbx` imported into KiCad's Python by the plugin", ", ".join(load.get("pcbx_package_in_this_python") or []) or "no"]]) + [""]
    lines += ["## 2. It starts the engine of ES/.venv as a separate process on the saved file", ""]
    rows = []
    for command, run in data["runs"].items():
        job = run.get("job") or {}
        started = run.get("started") or []
        first = started[0] if started else {}
        rows.append([command, "no error" if not run.get("error") else "ERROR " + str(run["error"])[-200:],
                     len(started), " ".join(first.get("args", [])[:4]) + " ...", first.get("cwd"),
                     f"{first.get('pid')} (KiCad's Python: {run.get('own_pid')})", job.get("exit_code"), job.get("meaning"),
                     job.get("seconds"), (job.get("run_json") or {}).get("command"),
                     ", ".join(run.get("pcbx_package_in_this_python") or []) or "no"])
    lines += table(["Command chosen", "`Run()`", "Processes started", "Program and first arguments", "Started in", "Its pid",
                    "Exit code", "Meaning shown", "Seconds", "`command` in the engine's run.json",
                    "`pcbx` imported into KiCad's Python"], rows) + [""]
    for command, run in data["runs"].items():
        job = run.get("job") or {}
        started = run.get("started") or []
        lines += [f"`{command}`: the file the first window names: `{(run.get('asked_for') or ['-'])[0]}`; full command: `"
                  + " ".join((started[0] if started else {}).get("args", [])) + "`; stdin "
                  + str((started[0] if started else {}).get("stdin")) + "; KiCad's PYTHONHOME / PYTHONPATH kept out of "
                  f"the engine's environment: {(started[0] if started else {}).get('env_without_kicads_python')}; run "
                  f"folder `{job.get('out')}` with {len(job.get('out_files') or [])} entries; report `{job.get('report')}`; "
                  f"the text for the result window has {job.get('text_length')} characters, begins \"{job.get('text_first_line')}\" "
                  f"and carries the report: {job.get('text_names_the_report')}. Result window built with wx (not shown): "
                  f"{json.dumps(run.get('window'))}.", ""]
    no_file = data.get("no_file") or {}
    if no_file and not no_file.get("error"):
        lines += ["A board without a usable file: " + "; ".join(
            f"{label}: {entry['processes_started']} processes started, message \"{(entry['messages'] or ['-'])[0]}\""
            + (f", error {entry['error']}" if entry.get("error") else "") for label, entry in no_file.items()) + ".", ""]
    lines += ["## 3. It never edits the open board", ""]
    rows = []
    for command, run in data["runs"].items():
        opened = run.get("open_board") or {}
        rows.append([command, ", ".join(run.get("board_calls") or []) or "none",
                     opened.get("saved_before_sha256", "")[:16] + " / " + opened.get("saved_after_sha256", "")[:16],
                     opened.get("saved_before_sha256") == opened.get("saved_after_sha256"),
                     f"{opened.get('counts_before')} / {opened.get('counts_after')}",
                     run.get("board_sha256_before") == run.get("board_sha256_after"),
                     f"{run.get('project_files')} files: " + (", ".join(run.get("project_changes") or []) or "none changed"),
                     ", ".join(run.get("new_beside_the_board") or []) or "nothing"])
    lines += table(["Command", "Calls on the board object during `Run()`", "The open board saved by KiCad before / after (sha256)",
                    "Identical", "Tracks, footprints, nets, zones before / after", "Board file on disk identical",
                    "Files of the project folder", "New beside the board"], rows) + [""]
    lines += ["The sources, read with `ast` (" + ", ".join(f"`{name}` {info['lines']} lines" for name, info in sources["files"].items())
              + "): names of `pcbnew` they touch: " + (", ".join(f"`{name}`" for name in sources["pcbnew_names"]) or "none")
              + "; called on the result of `pcbnew.GetBoard()`: " + (", ".join(f"`{name}`" for name in sources["on_the_board"]) or "nothing")
              + "; the board kept in a name: " + (", ".join(sources["board_kept_in_a_name"]) or "never")
              + "; imports of kipy / pcbx: " + (", ".join(sources["other_api_modules"]) or "none") + ". Imports per file: "
              + "; ".join(f"`{name}`: {', '.join(found)}" for name, found in sources["imports"].items()) + ".", ""]
    lines += ["## 4. The install script only prints", ""]
    lines += table(["What", "Measured"], [
        ["`python -m pcbx.plugin.install`", f"exit code {install['exit_code']}, {install['printed_lines']} lines printed"],
        ["Audit events: files opened for writing, folders made, links, copies, removals, programs started",
         "none" if install["audit_events"] == [] else "; ".join(f"{name}: `{what}`" for name, what in install["audit_events"])[:700]],
        ["The same with `--kicad 9.0` given (the series need not be asked of KiCad)",
         ("no event at all" if data.get("install_with_series_given", {}).get("audit_events") == [] else
          json.dumps(data.get("install_with_series_given", {}).get("audit_events"))[:300])
         + f"; the same text printed: {data.get('install_with_series_given', {}).get('same_text')}"],
        ["Entries in the empty stand-in for the user's folder afterwards", ", ".join(install["stand_in_profile_entries_after"]) or "none"],
        ["`pcbx/plugin/` changed by it", install["plugin_folder_changed"]],
        ["Prints the link command (`mklink /J`) / the copy command (`xcopy`)", f"{install['names_mklink']} / {install['names_copy']}"],
        ["Says in capitals that nothing was installed or written", install["says_nothing_was_run"]]]) + [""]
    lines += ["What it printed:", "", "```"] + install["printed"] + ["```", ""]
    lines += ["## 5. What could not be tested without the KiCad window is stated", "",
              f"`pcbx/plugin/README.md` ({readme['lines']} lines) has the heading \"{readme['not_tested_heading']}\" with "
              f"{len(readme['not_tested_items'])} items:", ""]
    lines += [f"- {item}" for item in readme["not_tested_items"]] + [""]
    lines += ["Not measured here either, for the same reason: the button in KiCad's toolbar, the windows as a person "
              "sees them, a board with unsaved changes. The plugin was not installed into KiCad's folder (that is the "
              "owner's step).", "",
              "## 6. Files", "", "- the measurement: `bench/verify/b600_plugin.py`",
              "- its data: `results/verify_data/B-600/data.json`", ""]
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"written: {EVIDENCE.relative_to(ROOT).as_posix()} ({len(lines)} lines)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("measure")
    p = sub.add_parser("report")
    p.add_argument("--verdict", default="not decided")
    p.add_argument("--summary", default="")
    args = parser.parse_args(argv)
    return measure() if args.command == "measure" else report(args.verdict, args.summary)


if __name__ == "__main__":
    sys.exit(main())
