"""
bench/verify/b604_wrap.py - CHECKER-B's own probe for the verification of task B-604 (the plugin's result window: no form
of the verdict line may be cut at the window's own width, also at a larger text scale).

    python bench/verify/b604_wrap.py --candidate tmp/builder-c/<copy> wrap     -> results/verify_data/B-604/<copy>/wrap.json
    python bench/verify/b604_wrap.py --candidate tmp/builder-c/<copy> judge    the kept data judged again (no window is built)
    python bench/verify/b604_wrap.py --candidate tmp/builder-c/<copy> checks   -> .../checks.json: accept (5) - after REAL
                                                                               `pcbx check` and `pcbx rules` runs the status
                                                                               line and the report button against what lies
                                                                               in the run folder
    python bench/verify/b604_wrap.py --candidate tmp/builder-c/<copy> tests    -> .../tests.json: accept (3), (5), (7) - the
                                                                               builder's tests green on the copy and RED on
                                                                               the tree's action.py and launcher.py
    python bench/verify/b604_wrap.py --candidate tmp/builder-c/<copy> seconds  -> .../seconds.json: accept (9) - the seconds
                                                                               of the summary's first line, asked at the end
                                                                               of a run and LATER (Job.text() again, the
                                                                               window after its push button)
    python bench/verify/b604_wrap.py --candidate tmp/builder-c/<copy> closing  -> .../closing.json: NO accept point - a
                                                                               finding asked by the coordinator 01:21 on
                                                                               2026-12-05: what is left alive of the plugin
                                                                               after its run window was closed (a parent
                                                                               frame of this probe; Close and X)
    python bench/verify/b604_wrap.py --candidate . wrap                        the tree alone (a rehearsal: its lines ARE cut)

WHAT IS MEASURED, on both sides - the tree's action.py / launcher.py as they stand, and the candidate's: the result window
is built in KiCad's own Python (pcbx.kicad.run_python) and NEVER SHOWN; a `launcher.Job` over a real process of this
instrument (a Python that sleeps and is stopped through the window's own on_stop, or one that ends by itself with a code)
and a prepared run folder brings it to each form of the verdict line:
  stopped        none | lost | cut | whole (the fixture's own verdict) | whole of a refused run (the longest sentence there
                 is) | old - each with the seconds as they come and with the seconds set to 3600 by hand (the longest
                 number a time limit of the button gives)
  ended by itself  every command (check, rules, route, place, all) with the exit codes 0, 1, 2, 3, 4 and 7
and, beside them, the line while the run goes and while it is being stopped.
ACCEPT (8), ADDED 2026-12-05 00:32 - A 1 IS CALLED A VERDICT ONLY WHERE THAT IS TRUE: beside the forms above, `check`
with 1 over a run folder that holds a real check.json and nothing else (made by ONE real `pcbx check` of the tree's
engine on a copy of the fixture's unrouted board), and every command with 1 over no run folder at all. Read on each
side by itself: a `check` with 1 and check.json keeps 'with open connections or failed checks (a result, not a crash)'
and sends to check.json; a `check` with 1 and NO check.json says none of that (nor 'the counts are in this window',
nor 'see the report'), says that there is no verdict and points to what was printed. For the other four commands
after a 1 that left nothing the accept leaves two ways - the same rule, or the tree's sentence as a known limit
(B-605, said in the README): which one a side took is read and said.
EACH FORM AT THREE TEXT SCALES, 1.0 / 1.25 / 1.5: the scale is SIMULATED - the font of every control of the window is
scaled right after the window is built, before any verdict is set, and the window is laid out again; the frame keeps
the size the plugin gives it (as under Windows' text scaling, and as in a DPI-aware process, where the plugin's pixel
size is not scaled). It is not a Windows session at that scale.
EACH OF THEM AS IT STANDS the moment the line was set (the window at its own width of 900, no size event after the
line was set, only what a handler had put off for the event loop and the idle work - as a user sees a verdict appear)
AND AFTER A RESIZE to three widths: its own (900), narrower (640) and wider (1477, the owner's KiCad window).
For each: the label's lines and their drawn widths against the room the window gives the status control; the control's
own rectangle against the panel and against the text box below it (a wrapped line needs height); the buttons' row; the
lines joined against `window.sentence` (when the window keeps one), against the first line of the text box, and - side
against side - against the tree's sentence, word for word (numbers aside).
NOTHING HERE SHOWS A WINDOW OR TALKS TO A RUNNING KICAD (KICAD_API_SOCKET names a pipe that does not exist); the only
processes ended are this instrument's own children, through the plugin's own `Job.cancel()`.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import b602_push as m                                            # noqa: E402  (its helpers and its fixtures)
import b603_stop as stop                                         # noqa: E402  (prepare_folders, digits_out, the fixture's name)

DATA_BASE = m.ROOT / "results" / "verify_data" / "B-604"
SCALES = (1.0, 1.25, 1.5)
WIDTHS = (900, 640, 1477)
BORDER = 8                                                       # the border the window's sizer gives the status line
REPORT_FILES = ("report.md", "rules_report.md", "REFUSED.md")   # what the plugin calls a report

_WRAP_WINDOW = r"""
import ctypes, json, os, subprocess, sys, time
plugin_dir, home, board_path, folders_file = sys.argv[1:5]
SCALES = [float(word) for word in sys.argv[5].split(",")]
WIDTHS = [int(word) for word in sys.argv[6].split(",")]
sys.path.insert(0, plugin_dir)
import wx
app = wx.App(False)
import pcbx_kicad
from pcbx_kicad import action, launcher
with open(folders_file, "r", encoding="utf-8") as handle:
    FOLDERS = json.load(handle)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
wx.MessageBox = lambda *args, **named: wx.YES            # no box is ever shown
SLEEPER = "import time; time.sleep(600)"
ENDER = "import sys; sys.exit(int(sys.argv[1]))"
BUTTONS = ("folder_button", "report_button", "push_button", "stop_button", "close_button")

def job_over(command, folder, program, *arguments, **named):
    process = subprocess.Popen([sys.executable, "-c", program] + list(arguments), stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return launcher.Job(command, board_path, home, folder, process, folder + ".log", ["pcbx", command, board_path], **named)

def descendants(window):
    found = []
    for child in window.GetChildren():
        found.append(child)
        found.extend(descendants(child))
    return found

def scale_fonts(window, factor):
    # the text scale, simulated: every control's font scaled before any verdict is set, then laid out again
    if factor == 1.0:
        return
    for control in descendants(window):
        control.SetFont(control.GetFont().Scaled(factor))
    window.Layout()
    window.status.GetParent().Layout()

def names_in(folder):
    try:
        return sorted(name + ("/" if os.path.isdir(os.path.join(folder, name)) else "") for name in os.listdir(folder))
    except OSError:
        return None

def rect_of(control):
    position, size = control.GetPosition(), control.GetSize()
    return [position.x, position.y, size.GetWidth(), size.GetHeight()]

BREATH = {"way": None, "times": 0}

def breathe():
    # what a running event loop does before a user sees the window: the calls a handler has put off (wx.CallAfter) and
    # the idle work. No main loop runs here: an event loop of this probe's own takes what is pending, as wxPython's own
    # tests do; the window's timer is stopped (built()), so no tick comes by itself
    BREATH["times"] += 1
    try:
        loop = app.GetTraits().CreateEventLoop()
        activator = wx.EventLoopActivator(loop)
        loop.YieldFor(wx.EVT_CATEGORY_ALL)
        loop.ProcessIdle()
        del activator
        BREATH["way"] = BREATH["way"] or "an event loop of the probe's own: YieldFor(all), ProcessIdle"
    except Exception as error:
        app.ProcessPendingEvents()
        BREATH["way"] = "ProcessPendingEvents alone (%s: %s)" % (type(error).__name__, error)

def settle(window, width):
    # the window at this width, laid out as a shown window would be after a resize - it is NOT shown
    window.SetSize((width, 640))
    window.SendSizeEvent()
    window.Layout()
    window.status.GetParent().Layout()
    breathe()

def read(window):
    # what stands in the window this moment: nothing is sent to it, nothing is laid out again
    panel = window.status.GetParent()
    status, text = window.status, window.text
    label = status.GetLabel()
    lines = label.split("\n")
    client = panel.GetClientSize()
    dc = wx.ClientDC(status)
    dc.SetFont(status.GetFont())
    extent = dc.GetMultiLineTextExtent(label)
    font = status.GetFont()
    return {"label": label, "lines": len(lines), "line_px": [status.GetTextExtent(line).GetWidth() for line in lines],
            "line_height_px": status.GetTextExtent("Ag").GetHeight(), "extent_px": [int(extent[0]), int(extent[1])],
            "status": rect_of(status), "panel_client": [client.GetWidth(), client.GetHeight()], "frame": list(window.GetSize()),
            "text_box": rect_of(text), "buttons": dict((name, rect_of(getattr(window, name))) for name in BUTTONS if hasattr(window, name)),
            "font": [font.GetPointSize(), font.GetFaceName()], "sentence": getattr(window, "sentence", None),
            "text_box_first_line": (text.GetValue().splitlines() or [""])[0],
            "shown": bool(window.IsShown()), "windows_shown": [str(w.GetTitle()) for w in wx.GetTopLevelWindows() if w.IsShown()]}

def at_every_width(window):
    # first AS IT STANDS - right after the label was set, no size event in between, as a user sees a verdict appear -
    # then after a resize to each width; at the end the window is back at its own width for the next label
    breathe()
    found = {"as it stands": read(window)}
    for width in WIDTHS:
        settle(window, width)
        found[str(width)] = read(window)
    settle(window, WIDTHS[0])
    return found

LIVE = []

def built(job, factor):
    LIVE.append(job)
    window = action.RunWindow(None, job)            # built, never shown
    window.timer.Stop()                             # every tick is this probe's own call of on_timer
    scale_fonts(window, factor)
    settle(window, WIDTHS[0])                       # the first layout a shown window gets
    return window

STOPPED = (("none", "nothing", {}), ("lost", "record_only", {}), ("cut", "board_only", {}), ("whole", "whole", {}),
           ("whole of a refused run", "whole_refused", {}), ("old", "former", {"held_before": True}))
out = {"python": sys.version.split()[0], "wx": wx.version(), "scales": SCALES, "widths": WIDTHS, "cases": {}, "error": None}
try:
    try:
        out["system_dpi"] = ctypes.windll.user32.GetDpiForSystem()
        out["this_process_is_dpi_aware"] = bool(ctypes.windll.user32.IsProcessDPIAware())
    except Exception as error:
        out["system_dpi"] = "not read: " + str(error)
    out["display_ppi"] = list(wx.GetDisplayPPI())
    out["screen_px"] = list(wx.GetDisplaySize())
    for factor in SCALES:
        for name, folder_name, named in STOPPED:
            folder = FOLDERS[folder_name]
            more = {}
            if named.get("held_before"):
                more["held_before"] = launcher.file_stamp(os.path.join(folder, "run.json"))
            job = job_over("route", folder, SLEEPER, **more)
            window = built(job, factor)
            window.on_timer(None)
            entry = {"while it runs": at_every_width(window)}
            window.on_stop(None)
            entry["while it is being stopped"] = at_every_width(window)
            job.wait(30)
            window.on_timer(None)
            entry["stopped, the seconds as they come"] = at_every_width(window)
            entry["state"] = job.stopped_with() if hasattr(job, "stopped_with") else None
            job.stopped_after = 3600.0                      # by hand: the longest number a time limit of the button gives
            window.on_timer(None)
            entry["stopped, the seconds set to 3600"] = at_every_width(window)
            window.timer.Stop()
            window.Destroy()
            out["cases"]["%.2f | stopped | %s" % (factor, name)] = entry
        ended = [("%s with %d" % (command, code), command, code, "whole" if code in (0, 1) else "nothing")
                 for command in launcher.ORDER for code in (0, 1, 2, 3, 4, 7)]
        # accept (8), added 2026-12-05 00:32: after a 1 the sentence depends on what lies in the run folder
        ended.append(("check with 1, check.json in the run folder", "check", 1, "check_done"))
        ended.extend(("%s with 1, nothing in the run folder" % command, command, 1, "nothing") for command in launcher.ORDER)
        for name, command, code, folder_name in ended:
            job = job_over(command, FOLDERS[folder_name], ENDER, str(code))
            job.wait(30)
            window = built(job, factor)
            window.on_timer(None)
            entry = {"after the end": at_every_width(window)}
            entry["run_folder_holds"] = names_in(FOLDERS[folder_name])
            entry["the_button_opens"] = os.path.basename(job.report_path() or "") or None
            out["cases"]["%.2f | ended by itself | %s" % (factor, name)] = entry
            window.timer.Stop()
            window.Destroy()
except Exception:
    import traceback
    out["error"] = traceback.format_exc()[-2500:]
for job in LIVE:                                    # nothing of this probe stays behind, whatever happened
    try:
        if not job.done():
            job.cancel()
            job.wait(30)
    except Exception:
        pass
out["breathe"] = BREATH
print("RESULT " + json.dumps(out))
"""


def real_check(scratch: Path) -> dict:
    """ONE real `pcbx check` of the tree's engine (no file of the engine is B-604's) on a copy of the fixture's unrouted
    board: a run folder as a check leaves it - check.json and no report - for the form 'check with 1, check.json in
    the run folder' (accept (5) and (8))."""
    project, out, log = scratch / "check_real_in", scratch / "check_real", scratch / "check_real.log"
    for folder in (project, out):
        if folder.exists():
            shutil.rmtree(folder)
    shutil.copytree(m.WORK / stop.FIXTURE / "in", project)
    board = next(project.glob("*.kicad_pcb"))
    started = time.time()
    with open(log, "w", encoding="utf-8") as handle:
        code = subprocess.run([str(m.VENV_PYTHON), "-m", "pcbx", "check", str(board), "--out", str(out)], cwd=str(m.ROOT),
                              env=m.clean_env(), stdout=handle, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              creationflags=m.NO_WINDOW, timeout=900).returncode
    holds = sorted(path.name + ("/" if path.is_dir() else "") for path in out.iterdir()) if out.is_dir() else None
    return {"folder": out, "board": m.rel(board), "exit_code": code, "holds": holds, "seconds": round(time.time() - started, 1),
            "log": m.rel(log),
            "as_meant": code == 1 and bool(holds) and "check.json" in holds and not any(name in holds for name in REPORT_FILES)}


def prepare(scratch: Path, check_folder: Path = None) -> dict:
    """The run folders of B-603's probe and more: a former finished run (the form 'old'), the run.json of a refused run
    alone (exit code 3, no result board named: the longest sentence a stopped run can have) and, when one is given, a
    copy of the run folder a real check left ('check_done')."""
    prepared = stop.prepare_folders(scratch)
    folders = prepared["folders"]
    former = scratch / "former"
    if former.exists():
        shutil.rmtree(former)
    shutil.copytree(folders["whole"], former)
    refused = scratch / "whole_refused"
    if refused.exists():
        shutil.rmtree(refused)
    refused.mkdir(parents=True)
    record = m.read(folders["whole"] / "run.json")
    record.pop("result", None)
    record["exit_code"] = 3
    m.write(refused / "run.json", record)
    folders["former"], folders["whole_refused"] = former, refused
    if check_folder is not None:
        done = scratch / "check_done"
        if done.exists():
            shutil.rmtree(done)
        shutil.copytree(check_folder, done)
        folders["check_done"] = done
    return prepared


def checks_of(seen: dict) -> dict:
    """What one measurement says: every line inside the room, the control inside the panel and above the text box with
    all its lines, the window's rows in their order, nothing shown."""
    x, y, width, height = seen["status"]
    client_width, client_height = seen["panel_client"]
    room = client_width - x - BORDER
    text_x, text_y, text_width, text_height = seen["text_box"]
    buttons = seen.get("buttons") or {}
    joined = " ".join(seen["label"].split("\n"))
    found = {
        "room_px": room, "widest_line_px": max(seen["line_px"] or [0]),
        "no_line_is_cut": all(pixels <= room for pixels in seen["line_px"]),
        "the_control_ends_inside_the_panel": x + width <= client_width,
        "all_lines_inside_the_control": height >= seen["extent_px"][1],
        "the_control_ends_above_the_text_box": y + height <= text_y,
        "the_text_box_keeps_a_height": text_height >= 3 * seen["line_height_px"],
        "the_buttons_end_inside_the_panel": all(top + tall <= client_height for _, top, _, tall in buttons.values()),
        "the_text_box_ends_above_the_buttons": all(text_y + text_height <= top for _, top, _, _ in buttons.values()),
        "every_button_has_a_width": all(wide > 0 for _, _, wide, _ in buttons.values()),
        "the_buttons_row_ends_inside_the_panel": all(left + wide <= client_width for left, _, wide, _ in buttons.values()),
        "the_lines_joined_are_the_kept_sentence": None if seen.get("sentence") is None else joined == seen["sentence"],
        # (the first line of the text box is the sentence; after a run that ended by itself '  (exit code N, S s)' follows it)
        "the_text_box_begins_with_the_sentence": seen["text_box_first_line"].startswith(seen.get("sentence") or joined),
        "nothing_shown": not seen["shown"] and not seen["windows_shown"],
    }
    found["joined"] = joined
    return found


# accept (1) and (2): the line; accept (7), added 2026-12-04 23:50: the window is never narrower than its row of buttons needs
COUNTED = ("no_line_is_cut", "the_control_ends_inside_the_panel", "all_lines_inside_the_control",
           "the_control_ends_above_the_text_box", "the_text_box_ends_above_the_buttons", "the_buttons_end_inside_the_panel",
           "every_button_has_a_width", "the_buttons_row_ends_inside_the_panel", "nothing_shown")
VERDICTS = ("stopped, the seconds as they come", "stopped, the seconds set to 3600", "after the end")
REMARKS = ("the_text_box_keeps_a_height",)
# accept (5), added 23:49 / 23:50: ONE sentence may differ from the tree's - a `check` that ends with code 1 keeps these
# words and names check.json instead of a report
CHECK_KEEPS = "with open connections or failed checks (a result, not a crash)"
# accept (8), added 2026-12-05 00:32: a 1 is called a verdict only where that is true - the forms and what each may say
WITH_CHECK_JSON = "check with 1, check.json in the run folder"
NOTHING_THERE = " with 1, nothing in the run folder"
NOT_TRUE_WITH_NOTHING_THERE = (CHECK_KEEPS, "the counts are in this window", "see the report")
NO_VERDICT_SAYS = ("no verdict", "printed")        # the accept's own words: 'no verdict of the check', 'what was printed'


def sends_to_check_json(sentence: str) -> bool:
    """Does the sentence send its reader to check.json? ('left no check.json' names the file that is NOT there.)"""
    return "check.json" in str(sentence).replace("no check.json", "")


def no_verdict_said(sentence: str) -> List[str]:
    """Accept (8) for the sentence after a 1 that left no result file: what is NOT as asked (empty: as asked)."""
    sentence = str(sentence)
    wrong = [f"says '{words}'" for words in NOT_TRUE_WITH_NOTHING_THERE if words in sentence]
    if sends_to_check_json(sentence):
        wrong.append("sends to check.json")
    return wrong + [f"does not say '{words}'" for words in NO_VERDICT_SAYS if words not in sentence.lower()]


def after_a_one(said: dict) -> dict:
    """Accept (5) and (8) on ONE side's own sentences after an exit code 1 (each form as it stood, at every scale): a
    `check` with check.json in the run folder, a `check` without it, the other four commands over nothing."""
    with_it, without, others = {}, {}, {}
    for key, sentence in said.items():
        parts = key.split(" | ")
        if len(parts) < 3 or parts[1] != "ended by itself":
            continue
        case, sentence = parts[2], str(sentence)
        if case == WITH_CHECK_JSON:
            wrong = [what for what, ok in (("does not keep its words", CHECK_KEEPS in sentence),
                                           ("does not send to check.json", sends_to_check_json(sentence)),
                                           ("sends to a report", "see the report" not in sentence)) if not ok]
            with_it[key] = {"says": sentence, "not_as_asked": wrong}
        elif case in ("check with 1", "check" + NOTHING_THERE):          # (the fixture's route folder holds no check.json)
            without[key] = {"says": sentence, "not_as_asked": no_verdict_said(sentence)}
        elif case.endswith(NOTHING_THERE):
            wrong = no_verdict_said(sentence)
            others[key] = {"says": sentence, "says_no_verdict": not wrong, "not_the_rule_because": wrong,
                           "sends_to_a_report_that_is_not_there": "see the report" in sentence}
    failed = sorted(key for group in (with_it, without) for key, entry in group.items() if entry["not_as_asked"])
    if not others:
        way = "not measured"
    elif all(entry["says_no_verdict"] for entry in others.values()):
        way = "the same rule"
    elif all(entry["sends_to_a_report_that_is_not_there"] for entry in others.values()):
        way = "the tree's sentence: a report that is not there is named (the known limit, B-605)"
    else:
        way = "mixed"
    return {"check_with_check_json": with_it, "check_without_check_json": without, "the_other_four_with_nothing_there": others,
            "failed": failed, "the_other_four": way}


def judge(record: dict) -> dict:
    """Every measurement of every side judged; the candidate's sentences held against the tree's, word for word."""
    sides = record.get("sides") or {}
    summary = {}
    for label, side in sides.items():
        rows, failed, remarks, said = [], [], [], {}
        for case, moments in (side.get("cases") or {}).items():
            for moment, at_width in moments.items():
                if not isinstance(at_width, dict):
                    continue
                for width, seen in at_width.items():
                    found = checks_of(seen)
                    key = f"{case} | {moment} | {width}" + ("" if width == "as it stands" else " px")
                    row = {"key": key, "lines": seen["lines"], "widest_line_px": found["widest_line_px"], "room_px": found["room_px"],
                           "status": seen["status"], "text_box": seen["text_box"], "font": seen["font"],
                           "not_ok": [name for name in COUNTED if not found[name]],
                           "sentence_kept": found["the_lines_joined_are_the_kept_sentence"],
                           "text_box_begins_with_it": found["the_text_box_begins_with_the_sentence"],
                           "remarks": [name for name in REMARKS if not found[name]]}
                    if moment in VERDICTS and found["the_lines_joined_are_the_kept_sentence"] is False:
                        row["not_ok"].append("the_lines_joined_are_the_kept_sentence")
                    if moment in VERDICTS and not found["the_text_box_begins_with_the_sentence"]:
                        row["not_ok"].append("the_text_box_begins_with_the_sentence")
                    rows.append(row)
                    if row["not_ok"]:
                        failed.append(key)
                    if row["remarks"]:
                        remarks.append(key)
                    if width == "as it stands":
                        said[f"{case} | {moment}"] = found["joined"]
        summary[label] = {"measurements": len(rows), "failed": len(failed), "failed_which": failed, "with_a_remark": len(remarks),
                          "remark_which": remarks, "rows": rows, "said": said, "error": side.get("error"),
                          "files": side.get("files")}
    for entry in summary.values():
        entry["after_a_one"] = after_a_one(entry["said"])
    words = None
    if "tree" in summary and "candidate" in summary:
        ours, theirs = summary["candidate"]["said"], summary["tree"]["said"]
        other = {key: [theirs.get(key), ours.get(key)] for key in sorted(set(ours) | set(theirs))
                 if stop.digits_out(theirs.get(key)) != stop.digits_out(ours.get(key))}
        mine = summary["candidate"]["after_a_one"]
        # accept (5): a `check` that ended with 1 and left check.json - the candidate sends to check.json, not to a report
        as_accept_5_asks = {key: pair for key, pair in other.items()
                            if key in mine["check_with_check_json"] and not mine["check_with_check_json"][key]["not_as_asked"]
                            and CHECK_KEEPS in str(pair[0])}
        # accept (8): a `check` that ended with 1 and left NO check.json - the candidate says that there is no verdict
        as_accept_8_asks = {key: pair for key, pair in other.items()
                            if key in mine["check_without_check_json"] and not mine["check_without_check_json"][key]["not_as_asked"]}
        # accept (8), the other four commands after a 1 that left nothing: the same rule gives other words than the tree's
        the_same_rule = {key: pair for key, pair in other.items()
                         if key in mine["the_other_four_with_nothing_there"]
                         and mine["the_other_four_with_nothing_there"][key]["says_no_verdict"]}
        expected = set(as_accept_5_asks) | set(as_accept_8_asks) | set(the_same_rule)
        words = {"sentences_compared": len(set(ours) & set(theirs)), "other_words": len(other),
                 "other_words_as_accept_5_asks": as_accept_5_asks, "other_words_as_accept_8_asks": as_accept_8_asks,
                 "other_words_the_same_rule_for_the_other_four": the_same_rule,
                 "not_the_same_words": {key: pair for key, pair in other.items() if key not in expected}}
    record["judged"] = {"sides": {label: {key: value for key, value in entry.items() if key not in ("rows", "said")}
                                  for label, entry in summary.items()},
                        "words_against_the_tree": words}
    record["rows"] = {label: entry["rows"] for label, entry in summary.items()}
    record["said"] = {label: entry["said"] for label, entry in summary.items()}
    judged_side = summary.get("candidate") or summary.get("tree") or {}
    after = judged_side.get("after_a_one") or {}
    record["ok"] = bool(judged_side) and not judged_side.get("error") and judged_side.get("failed") == 0 \
        and not after.get("failed") and after.get("the_other_four") != "mixed" \
        and bool(after.get("check_with_check_json")) and bool(after.get("check_without_check_json")) \
        and (words is None or not words["not_the_same_words"])
    return record


def say(record: dict) -> None:
    for label, entry in (record.get("judged") or {}).get("sides", {}).items():
        print(f"{m.stamp()} {label} ({entry.get('files')}): error {entry.get('error')}; {entry['measurements']} measurements, "
              f"{entry['failed']} NOT as asked, {entry['with_a_remark']} with a remark", flush=True)
        for key in entry["failed_which"][:400]:
            row = next(found for found in record["rows"][label] if found["key"] == key)
            print(f"   NOT OK {key}: {row['lines']} line(s), the widest {row['widest_line_px']} px in a room of {row['room_px']} px; "
                  f"{row['not_ok']}", flush=True)
        by_scale = {}
        for row in record["rows"][label]:
            scale = row["key"].split(" | ")[0]
            entry_scale = by_scale.setdefault(scale, {"measurements": 0, "failed": 0, "remarks": 0, "most_lines": 0})
            entry_scale["measurements"] += 1
            entry_scale["failed"] += bool(row["not_ok"])
            entry_scale["remarks"] += bool(row["remarks"])
            entry_scale["most_lines"] = max(entry_scale["most_lines"], row["lines"])
        print(f"   by text scale: {by_scale}", flush=True)
        after = entry.get("after_a_one") or {}
        print(f"   after an exit code 1, this side's own sentences: a check with check.json in the run folder "
              f"{len(after.get('check_with_check_json') or {})} form(s), a check without it {len(after.get('check_without_check_json') or {})}; "
              f"NOT as accept (5) / (8) ask: {len(after.get('failed') or [])}; the other four commands over nothing: "
              f"{after.get('the_other_four')}", flush=True)
        told = set()
        for group in ("check_with_check_json", "check_without_check_json", "the_other_four_with_nothing_there"):
            for key, found in (after.get(group) or {}).items():
                form = key.split(" | ")[2]
                wrong = found.get("not_as_asked") or []
                if form not in told or wrong:
                    told.add(form)
                    print(f"   {'NOT AS ASKED' if wrong else 'said'} {key}: '{found['says']}'" + (f" - {wrong}" if wrong else ""),
                          flush=True)
        remark_kinds = {}
        for row in record["rows"][label]:
            for name in row["remarks"]:
                remark_kinds.setdefault(name, []).append(row["key"])
        for name, keys in remark_kinds.items():
            print(f"   REMARK {name}: {len(keys)} measurement(s), the first: {keys[0]}", flush=True)
    words = (record.get("judged") or {}).get("words_against_the_tree")
    if words is not None:
        groups = (("AS ACCEPT (5) ASKS (a check with 1 and check.json)", "other_words_as_accept_5_asks"),
                  ("AS ACCEPT (8) ASKS (a check with 1 and no check.json)", "other_words_as_accept_8_asks"),
                  ("THE SAME RULE FOR THE OTHER FOUR (a 1 that left nothing)", "other_words_the_same_rule_for_the_other_four"))
        print(f"{m.stamp()} the candidate's sentences against the tree's, numbers aside: {words['sentences_compared']} compared, "
              f"{words.get('other_words')} with other words - "
              + "; ".join(f"{len(words.get(name) or {})} {title.lower()}" for title, name in groups)
              + f"; NOT as asked: {len(words['not_the_same_words'])}", flush=True)
        for title, name in groups:
            shown = set()
            for key, pair in (words.get(name) or {}).items():
                form = key.split(" | ")[2]
                if form not in shown:                            # one line a form: the scales say the same words
                    shown.add(form)
                    print(f"   {title}, {key}: the tree '{pair[0]}' | the candidate '{pair[1]}'", flush=True)
        for key, pair in list(words["not_the_same_words"].items())[:20]:
            print(f"   OTHER WORDS {key}: the tree '{pair[0]}' | the candidate '{pair[1]}'", flush=True)


def wrap() -> int:
    """The probe on the tree and on the candidate (the tree alone when the candidate IS the tree)."""
    if str(m.ROOT) not in sys.path:
        sys.path.insert(0, str(m.ROOT))
    from pcbx import kicad
    alone = m.CANDIDATE.resolve() == m.ROOT.resolve()
    name = "tree" if alone else m.CANDIDATE.name
    data = DATA_BASE / name
    scratch = m.WORK / name / "b604"
    data.mkdir(parents=True, exist_ok=True)
    scratch.mkdir(parents=True, exist_ok=True)
    os.environ["KICAD_API_SOCKET"] = m.NOWHERE
    board = str(next((m.WORK / stop.FIXTURE / "in").glob("*.kicad_pcb")))
    record = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": m.rel(m.CANDIDATE), "scales": list(SCALES),
              "widths": list(WIDTHS), "sides": {}}
    made = real_check(scratch)
    record["the_real_check"] = dict(made, folder=m.rel(made["folder"]))
    print(f"{m.stamp()} one real `pcbx check` of the tree's engine on {made['board']} for the folder 'check_done': exit "
          f"{made['exit_code']}, its run folder holds {made['holds']}, {made['seconds']} s; as meant: {made['as_meant']}", flush=True)
    before = {label: {name_: m.sha(root / name_)[:12] for name_ in m.WINDOW_FILES}
              for label, root in ((("tree", m.ROOT),) if alone else (("tree", m.ROOT), ("candidate", m.CANDIDATE)))}
    for label, root in ((("tree", m.ROOT),) if alone else (("tree", m.ROOT), ("candidate", m.CANDIDATE))):
        prepared = prepare(scratch / f"wrap_{label}", made["folder"])
        folders_file = scratch / f"wrap_{label}_folders.json"
        m.write(folders_file, {key: str(folder) for key, folder in prepared["folders"].items()})
        started = time.time()
        try:
            output = kicad.run_python(_WRAP_WINDOW, [str(root / "pcbx" / "plugin"), str(m.ROOT), board, str(folders_file),
                                                    ",".join(str(scale) for scale in SCALES), ",".join(str(width) for width in WIDTHS)],
                                      timeout=1500)
            line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
            answer = json.loads(line[7:]) if line else {"error": "no result line: " + output[-900:]}
        except Exception as error:                               # noqa: BLE001
            answer = {"error": f"{type(error).__name__}: {str(error)[-1200:]}"}
        answer["files"] = before[label]
        answer["seconds"] = round(time.time() - started, 1)
        record["sides"][label] = answer
        print(f"{m.stamp()} {label} ({answer['files']}): error {answer.get('error')}; {len(answer.get('cases') or {})} cases in "
              f"{answer['seconds']} s; python {answer.get('python')}, wx {answer.get('wx')}, system dpi {answer.get('system_dpi')}, "
              f"dpi aware {answer.get('this_process_is_dpi_aware')}, display ppi {answer.get('display_ppi')}, screen {answer.get('screen_px')}; "
              f"before each reading: {answer.get('breathe')}", flush=True)
    after = {label: {name_: m.sha(root / name_)[:12] for name_ in m.WINDOW_FILES}
             for label, root in ((("tree", m.ROOT),) if alone else (("tree", m.ROOT), ("candidate", m.CANDIDATE)))}
    record["stood_still"] = after == before
    judge(record)
    record["ok"] = bool(record["ok"] and record["stood_still"] and made["as_meant"])
    m.write(data / "wrap.json", record)
    say(record)
    print(f"{m.stamp()} written: {m.rel(data / 'wrap.json')}; the files stood still: {record['stood_still']}", flush=True)
    print(f"{m.stamp()} END OF THE WRAP PROBE: {'everything as asked' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


def judge_again() -> int:
    alone = m.CANDIDATE.resolve() == m.ROOT.resolve()
    data = DATA_BASE / ("tree" if alone else m.CANDIDATE.name)
    record = m.read(data / "wrap.json")
    judge(record)
    record["ok"] = bool(record["ok"] and record.get("stood_still") and (record.get("the_real_check") or {}).get("as_meant"))
    m.write(data / "wrap.json", record)
    say(record)
    print(f"{m.stamp()} END OF THE JUDGEMENT: {'everything as asked' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


# ---------------------------------------------------------------------------------------------- accept (5): after a check
_CHECK_WINDOW = r"""
import json, os, subprocess, sys, time
plugin_dir, home, plan_file = sys.argv[1:4]
sys.path.insert(0, plugin_dir)
import wx
app = wx.App(False)
import pcbx_kicad
from pcbx_kicad import action, launcher
with open(plan_file, "r", encoding="utf-8") as handle:
    PLAN = json.load(handle)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
wx.MessageBox = lambda *args, **named: wx.YES            # no box is ever shown
ENDER = "import sys; sys.exit(int(sys.argv[1]))"
LIVE = []

def breathe():
    try:
        loop = app.GetTraits().CreateEventLoop()
        activator = wx.EventLoopActivator(loop)
        loop.YieldFor(wx.EVT_CATEGORY_ALL)
        loop.ProcessIdle()
        del activator
    except Exception:
        app.ProcessPendingEvents()

def names_in(folder):
    try:
        return sorted(name + ("/" if os.path.isdir(os.path.join(folder, name)) else "") for name in os.listdir(folder))
    except OSError:
        return None

def check_json_of(folder):
    try:
        with open(os.path.join(folder, "check.json"), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    kicad = data.get("kicad") or {}
    checks = data.get("checks") or []
    return {"totals": data.get("totals"), "kicad": [kicad.get("errors"), kicad.get("unconnected"), kicad.get("parity")],
            "checks": len(checks), "items": sum(len(check.get("items") or []) for check in checks)}

def window_over(job):
    LIVE.append(job)
    window = action.RunWindow(None, job)            # built, never shown
    window.timer.Stop()                             # every tick is this probe's own call of on_timer
    window.SendSizeEvent()
    window.Layout()
    breathe()
    return window

def look(window, job):
    breathe()
    label = window.status.GetLabel()
    path = job.report_path()
    return {"line": " ".join(label.split("\n")), "lines": label.count("\n") + 1, "sentence": getattr(window, "sentence", None),
            "exit_code": job.exit_code,
            "report_button": {"label": window.report_button.GetLabel(), "live": bool(window.report_button.IsEnabled())},
            "folder_button_live": bool(window.folder_button.IsEnabled()), "push_button_live": bool(window.push_button.IsEnabled()),
            "stop_button_live": bool(window.stop_button.IsEnabled()),
            "the_button_opens": os.path.basename(path) if path else None, "that_file_is_there": bool(path and os.path.isfile(path)),
            "run_folder": job.out, "run_folder_holds": names_in(job.out), "check_json": check_json_of(job.out),
            "text_box": window.text.GetValue()[:8000],
            "shown": bool(window.IsShown()), "windows_shown": [str(w.GetTitle()) for w in wx.GetTopLevelWindows() if w.IsShown()]}

out = {"python": sys.version.split()[0], "wx": wx.version(), "cases": {}, "error": None}
try:
    for case in PLAN:
        started = time.time()
        if case.get("stand_in_over"):                   # a process of this probe's own over a run folder that is there
            process = subprocess.Popen([sys.executable, "-c", ENDER, str(case["code"])], stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            job = launcher.Job(case["command"], case["board"], home, case["stand_in_over"], process, case["stand_in_over"] + ".log",
                               ["pcbx", case["command"], case["board"]])
            window = window_over(job)
            running = None
        else:                                           # started as the button starts it: the REAL engine - or, when the case
            #                                             names a home of its own, an install whose engine cannot start
            job = launcher.start(case["command"], case["board"], home=case.get("home") or home, out=case["out"])
            window = window_over(job)
            window.on_timer(None)
            running = {"line": " ".join(window.status.GetLabel().split("\n")),
                       "report_button": {"label": window.report_button.GetLabel(), "live": bool(window.report_button.IsEnabled())}}
            if case.get("end_from_outside_after_s"):    # NOT the Stop button: the plugin is not told (accept (8))
                time.sleep(float(case["end_from_outside_after_s"]))
                running["holds_at_the_end_from_outside"] = names_in(job.out)
                subprocess.run(["taskkill", "/PID", str(job.process.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        job.wait(case.get("limit_s", 300))
        ended = bool(job.done())
        if not ended:
            job.cancel()
            job.wait(30)
        window.on_timer(None)
        entry = look(window, job)
        entry.update({"command": case["command"], "real_engine": not case.get("stand_in_over") and not case.get("home"),
                      "broken_install": bool(case.get("home")), "ended_from_outside": bool(case.get("end_from_outside_after_s")),
                      "ended_by_itself": ended, "seconds": round(time.time() - started, 1), "while_it_ran": running,
                      "argv": list(getattr(job, "argv", [])), "printed": (job.log() or "")[-900:]})
        window.Destroy()
        out["cases"][case["name"]] = entry
except Exception:
    import traceback
    out["error"] = traceback.format_exc()[-2500:]
for job in LIVE:
    try:
        if not job.done():
            job.cancel()
            job.wait(30)
    except Exception:
        pass
print("RESULT " + json.dumps(out))
"""

def agreement(seen: dict) -> dict:
    """Accept (5): do the status line and the report button agree with what lies in the run folder?"""
    holds = seen.get("run_folder_holds") or []
    reports_there = [name for name in holds if name in REPORT_FILES]
    line, button, opens = seen["line"], seen["report_button"], seen.get("the_button_opens")
    kept = seen.get("check_json") or {}
    text_box = seen.get("text_box") or ""
    totals, numbers = kept.get("totals") or {}, kept.get("kicad") or [None, None, None]
    counts_shown = bool(kept) and any(text_line.startswith("TOTAL") and f"{totals.get('passed')}/{totals.get('items')}" in text_line
                                      for text_line in text_box.splitlines()) \
        and any(text_line.startswith("KiCad") and f"{numbers[0]} errors, {numbers[1]} unconnected, parity {numbers[2]}" in text_line
                for text_line in text_box.splitlines())
    names_a_report = "report" in button["label"].lower() and "check.json" not in button["label"]
    found = {
        "the_line_sends_to_a_report_only_when_one_is_there": not ("see the report" in line and not reports_there),
        "the_line_sends_to_check_json_only_when_it_is_there": not (sends_to_check_json(line) and "check.json" not in holds),
        "the_counts_are_in_the_window_when_the_line_says_so": ("the counts are in this window" not in line) or counts_shown,
        "the_button_is_live_exactly_when_there_is_a_file_to_open": button["live"] == bool(opens) == bool(seen.get("that_file_is_there")),
        "the_buttons_words_name_what_it_opens": (not button["live"]) or (
            (button["label"] == "Open check.json" and opens == "check.json") or (names_a_report and opens in REPORT_FILES)),
        "nothing_shown": not seen["shown"] and not seen["windows_shown"],
    }
    if seen.get("command") == "check" and seen.get("exit_code") == 1:      # accept (5) and (8) in detail
        if "check.json" in holds:
            found["a_check_with_code_1_keeps_its_words_and_names_check_json"] = (
                CHECK_KEEPS in line and sends_to_check_json(line) and "see the report" not in line)
        else:
            found["a_check_with_code_1_and_no_check_json_says_there_is_no_verdict"] = not no_verdict_said(line)
    if seen.get("command") != "check" and seen.get("exit_code") == 1 and "run.json" not in holds and not reports_there:
        # accept (8), the other four commands after a 1 that left nothing: the same rule, or the tree's sentence (B-605)
        found["after_a_1_that_left_nothing"] = "the same rule" if not no_verdict_said(line) else (
            "the tree's sentence (the known limit, B-605)" if "see the report" in line else "other words")
    found["reports_there"], found["counts_shown"] = reports_there, counts_shown
    return found


def broken_home(base: Path) -> Path:
    """An install whose engine cannot start (accept (8): 'a module missing, a broken install, the first run of a new
    user'): the launcher takes it for a home - pcbx/__main__.py and the environment's Python are there (a copy of ES's
    launcher and its pyvenv.cfg, so the Python is real and has none of ES's packages) - and the first line the engine
    runs imports a module that is not there: Python's own exit code 1, nothing written."""
    home = base / "broken_home"
    (home / "pcbx").mkdir(parents=True)
    (home / "pcbx" / "__init__.py").write_text("", encoding="utf-8")
    (home / "pcbx" / "__main__.py").write_text(
        "import a_module_this_install_does_not_have    # the engine fails before its main runs\n", encoding="utf-8")
    (home / ".venv" / "Scripts").mkdir(parents=True)
    shutil.copyfile(m.ROOT / ".venv" / "pyvenv.cfg", home / ".venv" / "pyvenv.cfg")
    shutil.copyfile(m.VENV_PYTHON, home / ".venv" / "Scripts" / "python.exe")
    return home


def judge_checks(record: dict) -> dict:
    judged = {}
    for label, side in (record.get("sides") or {}).items():
        rows, failed = [], []
        for name, seen in (side.get("cases") or {}).items():
            found = agreement(seen)
            not_ok = [key for key, value in found.items() if value is False and key != "counts_shown"]      # (that one is a reading)
            printed = [text_line for text_line in str(seen.get("printed") or "").splitlines() if text_line.strip()]
            rows.append({"case": name, "command": seen.get("command"), "real_engine": seen.get("real_engine"),
                         "broken_install": seen.get("broken_install"), "ended_from_outside": seen.get("ended_from_outside"),
                         "after_a_1_that_left_nothing": found.get("after_a_1_that_left_nothing"),
                         "printed_last_line": printed[-1][:200] if printed else None,
                         "exit_code": seen.get("exit_code"), "ended_by_itself": seen.get("ended_by_itself"), "seconds": seen.get("seconds"),
                         "line": seen["line"], "lines": seen["lines"], "button": seen["report_button"], "opens": seen.get("the_button_opens"),
                         "run_folder_holds": seen.get("run_folder_holds"), "reports_there": found["reports_there"],
                         "check_json": seen.get("check_json"), "counts_shown": found["counts_shown"], "not_ok": not_ok})
            if not_ok or (seen.get("real_engine") and not seen.get("ended_by_itself")):
                failed.append(name)
        judged[label] = {"cases": len(rows), "failed": len(failed), "failed_which": failed, "rows": rows, "error": side.get("error"),
                         "files": side.get("files")}
    record["judged"] = judged
    side = judged.get("candidate") or judged.get("tree") or {}
    record["ok"] = bool(side) and not side.get("error") and side.get("failed") == 0 and side.get("cases", 0) >= 5
    return record


def say_checks(record: dict) -> None:
    for label, entry in (record.get("judged") or {}).items():
        print(f"{m.stamp()} {label} ({entry.get('files')}): error {entry.get('error')}; {entry['cases']} cases, {entry['failed']} NOT as asked",
              flush=True)
        for row in entry["rows"]:
            kind = ("a broken install started by the launcher" if row.get("broken_install") else
                    "the real engine, ended from outside" if row.get("ended_from_outside") else
                    "the real engine" if row["real_engine"] else "a stand-in process")
            print(f"   {'NOT OK' if row['not_ok'] else 'ok    '} {row['case']} ({kind}, "
                  f"exit {row['exit_code']}, {row['seconds']} s): the line ({row['lines']}): '{row['line']}'; the button "
                  f"'{row['button']['label']}' live {row['button']['live']}, it opens {row['opens']}; the run folder holds "
                  f"{(row['run_folder_holds'] or [])[:8]}{' ...' if len(row['run_folder_holds'] or []) > 8 else ''}; check.json "
                  f"{row['check_json']}; the counts in the window: {row['counts_shown']}"
                  + (f"; after a 1 that left nothing: {row['after_a_1_that_left_nothing']}" if row.get("after_a_1_that_left_nothing") else "")
                  + (f"; the last line printed: '{row['printed_last_line']}'" if row.get("printed_last_line")
                     and (row.get("broken_install") or row.get("ended_from_outside")) else "")
                  + (f"; NOT AS ASKED: {row['not_ok']}" if row["not_ok"] else ""), flush=True)


def checks() -> int:
    """Accept (5): REAL `pcbx check` and `pcbx rules` runs, started by each side's launcher in KiCad's own Python as the
    button starts them, each with the window built over its job (never shown): what the status line says, what the
    report button says and whether it is live, the file it would open - against what lies in the run folder. Beside
    them the same check folder and the fixture's finished route run under a stand-in process (other exit codes).
    ACCEPT (8): a 1 that is no verdict - a `check` and a `route` started by the side's launcher over a BROKEN INSTALL
    (Python's own exit code 1 before pcbx's main runs), the real `pcbx check` ENDED FROM OUTSIDE after a second
    (taskkill on its process tree, not the Stop button: the plugin is not told), and stand-in processes that end with 1
    over an empty run folder and over none, for every command."""
    if str(m.ROOT) not in sys.path:
        sys.path.insert(0, str(m.ROOT))
    from pcbx import kicad
    alone = m.CANDIDATE.resolve() == m.ROOT.resolve()
    name = "tree" if alone else m.CANDIDATE.name
    data = DATA_BASE / name
    scratch = m.WORK / name / "b604"
    data.mkdir(parents=True, exist_ok=True)
    os.environ["KICAD_API_SOCKET"] = m.NOWHERE
    record = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": m.rel(m.CANDIDATE), "sides": {}}
    sides = (("tree", m.ROOT),) if alone else (("tree", m.ROOT), ("candidate", m.CANDIDATE))
    before = {label: {name_: m.sha(root / name_)[:12] for name_ in m.WINDOW_FILES} for label, root in sides}
    frozen = {"devobordo": m.ROOT / "boards" / "public_devobordo", "led2": m.ROOT / "bench" / "boards" / "synth_led_2layer" / "route"}
    frozen_before = {key: {path.relative_to(folder).as_posix(): m.sha(path) for path in sorted(folder.rglob("*")) if path.is_file()}
                     for key, folder in frozen.items()}
    route_board = str(next((m.WORK / stop.FIXTURE / "in").glob("*.kicad_pcb")))
    for label, root in sides:
        base = scratch / f"checks_{label}"
        if base.exists():
            shutil.rmtree(base)
        projects = {}
        for key, folder in frozen.items():                           # scratch copies: the frozen projects are never the run's input
            shutil.copytree(folder, base / key)
            projects[key] = str(next((base / key).glob("*.kicad_pcb")))
        shutil.copytree(m.WORK / stop.FIXTURE / "out", base / "route_run")
        broken, empty = broken_home(base), base / "empty_run"
        empty.mkdir()
        check_out = str(base / "devobordo" / "pcbx_out" / "check_1")
        plan = [
            {"name": "check | the human's board of public_devobordo", "command": "check", "board": projects["devobordo"], "out": check_out},
            {"name": "check | the unrouted board of synth_led_2layer.route", "command": "check", "board": projects["led2"],
             "out": str(base / "led2" / "pcbx_out" / "check_1")},
            {"name": "rules | public_devobordo", "command": "rules", "board": projects["devobordo"],
             "out": str(base / "devobordo" / "pcbx_out" / "rules_1")},
            {"name": "check | the first check's run folder under a process that ended with 0", "command": "check",
             "board": projects["devobordo"], "stand_in_over": check_out, "code": 0},
            {"name": "check | the first check's run folder under a process that ended with 1", "command": "check",
             "board": projects["devobordo"], "stand_in_over": check_out, "code": 1},
            {"name": "check | no run folder at all under a process that ended with 2", "command": "check",
             "board": projects["devobordo"], "stand_in_over": str(base / "nothing_here"), "code": 2},
            {"name": "route | the fixture's finished run folder under a process that ended with 1", "command": "route",
             "board": route_board, "stand_in_over": str(base / "route_run"), "code": 1},
            # accept (8), added 2026-12-05 00:32: a 1 that is no verdict - Python's own, an end from outside, nothing left
            {"name": "check | a broken install: the engine fails before pcbx's main runs (a module missing)", "command": "check",
             "board": projects["devobordo"], "out": str(base / "devobordo" / "pcbx_out" / "check_broken"), "home": str(broken)},
            {"name": "route | the same broken install", "command": "route", "board": projects["led2"],
             "out": str(base / "led2" / "pcbx_out" / "route_broken"), "home": str(broken)},
            {"name": "check | the real engine ended from OUTSIDE after 1 s (taskkill, not the Stop button)", "command": "check",
             "board": projects["led2"], "out": str(base / "led2" / "pcbx_out" / "check_ended"), "end_from_outside_after_s": 1.0},
            {"name": "check | an EMPTY run folder under a process that ended with 1", "command": "check",
             "board": projects["devobordo"], "stand_in_over": str(empty), "code": 1},
            {"name": "check | no run folder at all under a process that ended with 1", "command": "check",
             "board": projects["devobordo"], "stand_in_over": str(base / "nothing_here"), "code": 1},
        ] + [{"name": f"{command} | no run folder at all under a process that ended with 1", "command": command, "board": route_board,
              "stand_in_over": str(base / "nothing_here"), "code": 1} for command in ("rules", "route", "place", "all")]
        plan_file = base / "plan.json"
        m.write(plan_file, plan)
        started = time.time()
        try:
            output = kicad.run_python(_CHECK_WINDOW, [str(root / "pcbx" / "plugin"), str(m.ROOT), str(plan_file)], timeout=1200)
            line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
            answer = json.loads(line[7:]) if line else {"error": "no result line: " + output[-900:]}
        except Exception as error:                               # noqa: BLE001
            answer = {"error": f"{type(error).__name__}: {str(error)[-1200:]}"}
        answer["files"], answer["seconds"] = before[label], round(time.time() - started, 1)
        record["sides"][label] = answer
    after = {label: {name_: m.sha(root / name_)[:12] for name_ in m.WINDOW_FILES} for label, root in sides}
    frozen_after = {key: {path.relative_to(folder).as_posix(): m.sha(path) for path in sorted(folder.rglob("*")) if path.is_file()}
                    for key, folder in frozen.items()}
    record["stood_still"] = after == before
    record["the_frozen_projects_untouched"] = frozen_after == frozen_before
    judge_checks(record)
    record["ok"] = bool(record["ok"] and record["stood_still"] and record["the_frozen_projects_untouched"])
    m.write(data / "checks.json", record)
    say_checks(record)
    print(f"{m.stamp()} written: {m.rel(data / 'checks.json')}; the files stood still: {record['stood_still']}; the frozen projects "
          f"untouched: {record['the_frozen_projects_untouched']}", flush=True)
    print(f"{m.stamp()} END OF THE CHECK PROBE: {'everything as asked' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


def judge_checks_again() -> int:
    alone = m.CANDIDATE.resolve() == m.ROOT.resolve()
    data = DATA_BASE / ("tree" if alone else m.CANDIDATE.name)
    record = m.read(data / "checks.json")
    judge_checks(record)
    record["ok"] = bool(record["ok"] and record.get("stood_still") and record.get("the_frozen_projects_untouched"))
    m.write(data / "checks.json", record)
    say_checks(record)
    print(f"{m.stamp()} END OF THE JUDGEMENT OF THE CHECKS: {'everything as asked' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


# ------------------------------------------------------------------------- accept (9): the seconds of the summary's first line
_SECONDS_WINDOW = r"""
import json, os, re, subprocess, sys, time
plugin_dir, home, plan_file = sys.argv[1:4]
sys.path.insert(0, plugin_dir)
import wx
app = wx.App(False)
import pcbx_kicad
from pcbx_kicad import action, launcher
with open(plan_file, "r", encoding="utf-8") as handle:
    PLAN = json.load(handle)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
wx.MessageBox = lambda *args, **named: wx.YES            # the question of on_push is answered YES: no box is ever shown
RUNNER = "import sys, time; time.sleep(float(sys.argv[2])); sys.exit(int(sys.argv[1]))"
PUSHER = "import sys; sys.stdout.write('not pushed: a stand-in of pcbx.plugin.push that ends with 3\\n'); sys.exit(3)"
TICK = 0.25                                             # the real window's timer ticks by itself; here every tick is this probe's call
LIVE = []

def breathe():
    try:
        loop = app.GetTraits().CreateEventLoop()
        activator = wx.EventLoopActivator(loop)
        loop.YieldFor(wx.EVT_CATEGORY_ALL)
        loop.ProcessIdle()
        del activator
    except Exception:
        app.ProcessPendingEvents()

def seconds_of(line):
    found = re.search(r"\(exit code (-?\d+), (\d+) s\)", line or "")
    return int(found.group(2)) if found else None

def verdict_line(text):
    # the summary's first line, wherever the window has put it (after a push it stands under the push's own lines)
    for line in (text or "").splitlines():
        if line.startswith("pcbx ") and "(exit code " in line:
            return line
    return ""

def window_over(job):
    LIVE.append(job)
    window = action.RunWindow(None, job)                # built, never shown
    window.timer.Stop()
    window.SendSizeEvent()
    window.Layout()
    breathe()
    return window

def tick_until_done(window, job, limit):
    # the window's timer, by hand: a tick every TICK seconds until the tick that sees the end
    running, began = [], time.time()
    while time.time() - began < limit:
        window.on_timer(None)
        if job.done():
            break
        running.append(" ".join(window.status.GetLabel().split("\n")))
        time.sleep(TICK)
    seen = time.time()
    window.on_timer(None)                               # the tick that shows the verdict
    breathe()
    return running, seen

out = {"python": sys.version.split()[0], "wx": wx.version(), "tick_s": TICK, "cases": {}, "error": None}
try:
    for case in PLAN:
        entry = {"kind": case["kind"], "runs_s": case.get("runs_s"), "later_s": case["later_s"]}
        began = time.time()
        if case["kind"] == "real check":                # the REAL engine, started as the button starts it
            job = launcher.start("check", case["board"], home=home, out=case["out"])
        else:                                           # a process of this probe's own over a finished route run's folder
            process = subprocess.Popen([sys.executable, "-c", RUNNER, str(case["code"]), str(case["runs_s"])], stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            job = launcher.Job("route", case["board"], home, case["folder"], process, case["folder"] + ".log", ["pcbx", "route", case["board"]])
        window = window_over(job)
        if case["kind"] == "nobody looks":              # no tick while it runs: Job.wait(), a pause, then the first asking
            job.wait(120)
            seen = time.time()
            time.sleep(case["later_s"])
            entry["first_asked_s_after_the_end"] = round(time.time() - seen, 2)
            first = job.text().splitlines()[0]
            entry["while_it_ran"] = []
        else:
            entry["while_it_ran"], seen = tick_until_done(window, job, 180)
            first = verdict_line(window.text.GetValue())
            entry["first_asked_s_after_the_end"] = round(time.time() - seen, 2)
        entry["exit_code"] = job.exit_code
        entry["my_clock_s"] = round(seen - began, 2)   # from this probe's start of the process to the moment its end was seen
        entry["first"] = first
        asked = [["the first asking", seconds_of(first)]]
        time.sleep(case["later_s"])
        again = job.text().splitlines()[0]
        entry["again"] = again
        asked.append(["Job.text() asked again %.0f s later" % case["later_s"], seconds_of(again)])
        if case.get("push"):                            # the press of the push button, later: the path of CHECKER-V's F3
            def start_push(dry_run=False, folder=case["folder"]):
                log_path = folder + ".push.log"
                with open(log_path, "w", encoding="utf-8") as log:
                    process = subprocess.Popen([sys.executable, "-c", PUSHER], stdout=log, stderr=subprocess.STDOUT,
                                               stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
                return launcher.PushJob(process, log_path, ["the stand-in of pcbx.plugin.push"])
            entry["push_offered"] = bool(window.push_button.IsEnabled())
            job.push = start_push
            window.on_push(None)
            entry["a_push_ran"] = window.push_job is not None
            if window.push_job is not None:
                entry["push_exit_code"] = window.push_job.wait(60)
                window.on_timer(None)                   # the timer's tick after the push has ended: the text is written anew
                breathe()
            after_push = verdict_line(window.text.GetValue())
            entry["after_the_push"] = after_push
            entry["the_text_after_the_push_begins"] = window.text.GetValue()[:300]
            asked.append(["the window after the push button, %.0f s after the end" % (time.time() - seen), seconds_of(after_push)])
            time.sleep(1.0)
            last = job.text().splitlines()[0]
            asked.append(["Job.text() once more", seconds_of(last)])
        entry["asked"] = asked
        entry["status"] = " ".join(window.status.GetLabel().split("\n"))
        entry["shown"] = bool(window.IsShown())
        entry["windows_shown"] = [str(w.GetTitle()) for w in wx.GetTopLevelWindows() if w.IsShown()]
        window.timer.Stop()
        window.Destroy()
        out["cases"][case["name"]] = entry
except Exception:
    import traceback
    out["error"] = traceback.format_exc()[-2500:]
for job in LIVE:
    try:
        if not job.done():
            job.cancel()
            job.wait(30)
    except Exception:
        pass
print("RESULT " + json.dumps(out))
"""


def judge_seconds(record: dict) -> dict:
    """Accept (9): the seconds of the summary's first line are the run's own (from its start to its end) and stay so."""
    judged = {}
    for label, side in (record.get("sides") or {}).items():
        rows, failed = [], []
        for name, seen in (side.get("cases") or {}).items():
            numbers = [number for _what, number in seen.get("asked") or []]
            first, mine = (numbers[0] if numbers else None), seen.get("my_clock_s")
            looked = seen.get("kind") != "nobody looks"
            found = {
                "every_asking_names_seconds": bool(numbers) and all(number is not None for number in numbers),
                "the_seconds_stay": bool(numbers) and all(number == first for number in numbers),
                # the first asking with the window's timer ticking: the run's own seconds, to the second (my clock: the start
                # of the process to the tick that saw its end, at most one tick late)
                "the_first_are_the_runs_own": (first is not None and mine is not None and abs(first - mine) <= 1.0) if looked else None,
                "the_push_ran_where_it_was_planned": (seen.get("a_push_ran") is True) if "a_push_ran" in seen or seen.get("push_offered") is not None
                else None,
                "nothing_shown": not seen.get("shown") and not seen.get("windows_shown"),
            }
            not_ok = [key for key, value in found.items() if value is False]
            rows.append({"case": name, "kind": seen.get("kind"), "exit_code": seen.get("exit_code"), "my_clock_s": mine,
                         "asked": seen.get("asked"), "first": seen.get("first"), "after_the_push": seen.get("after_the_push"),
                         "while_it_ran": (seen.get("while_it_ran") or [])[:1] + (seen.get("while_it_ran") or [])[-1:],
                         "first_asked_s_after_the_end": seen.get("first_asked_s_after_the_end"),
                         # without a tick while the run ends the plugin has only Job.wait() to learn the end from: read, not counted
                         "a_reading_only": None if looked else {"the_first_against_my_clock": [first, mine]},
                         "not_ok": not_ok})
            if not_ok:
                failed.append(name)
        judged[label] = {"cases": len(rows), "failed": len(failed), "failed_which": failed, "rows": rows, "error": side.get("error"),
                         "files": side.get("files")}
    record["judged"] = judged
    side = judged.get("candidate") or judged.get("tree") or {}
    record["ok"] = bool(side) and not side.get("error") and side.get("failed") == 0 and side.get("cases", 0) >= 3
    return record


def say_seconds(record: dict) -> None:
    for label, entry in (record.get("judged") or {}).items():
        print(f"{m.stamp()} {label} ({entry.get('files')}): error {entry.get('error')}; {entry['cases']} cases, {entry['failed']} NOT as asked",
              flush=True)
        for row in entry["rows"]:
            print(f"   {'NOT OK' if row['not_ok'] else 'ok    '} {row['case']} (exit {row['exit_code']}; my clock from the start to the end seen: "
                  f"{row['my_clock_s']} s): " + "; ".join(f"{what}: {number} s" for what, number in row["asked"] or [])
                  + f"; the first line: '{row['first']}'"
                  + (f"; a reading only (no tick while it ended): {row['a_reading_only']}" if row["a_reading_only"] else "")
                  + (f"; NOT AS ASKED: {row['not_ok']}" if row["not_ok"] else ""), flush=True)


def seconds() -> int:
    """Accept (9), from CHECKER-V's pass through the real window (F3: '(exit code 0, 16 s)' at the end of a route run read
    '(exit code 0, 434 s)' after the push button seven minutes later): on each side the window is built over a run (never
    shown), its timer ticked by this probe every 0.25 s, and the summary's first line is asked at the end and LATER -
    through Job.text() again, and through the window's own push button (a stand-in push process that ends with 3: the
    window writes its text anew). Three runs: a stand-in route run of 2 s over the fixture's finished run folder with the
    push; the same with nobody looking while it ends (Job.wait() alone); a REAL `pcbx check` started as the button starts it."""
    if str(m.ROOT) not in sys.path:
        sys.path.insert(0, str(m.ROOT))
    from pcbx import kicad
    alone = m.CANDIDATE.resolve() == m.ROOT.resolve()
    name = "tree" if alone else m.CANDIDATE.name
    data = DATA_BASE / name
    scratch = m.WORK / name / "b604"
    data.mkdir(parents=True, exist_ok=True)
    os.environ["KICAD_API_SOCKET"] = m.NOWHERE
    record = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": m.rel(m.CANDIDATE), "sides": {}}
    sides = (("tree", m.ROOT),) if alone else (("tree", m.ROOT), ("candidate", m.CANDIDATE))
    before = {label: {name_: m.sha(root / name_)[:12] for name_ in m.WINDOW_FILES} for label, root in sides}
    route_board = str(next((m.WORK / stop.FIXTURE / "in").glob("*.kicad_pcb")))
    run_code = int((m.read(m.WORK / stop.FIXTURE / "out" / "run.json") or {}).get("exit_code") or 0)
    for label, root in sides:
        base = scratch / f"seconds_{label}"
        if base.exists():
            shutil.rmtree(base)
        shutil.copytree(m.ROOT / "bench" / "boards" / "synth_led_2layer" / "route", base / "led2")
        for folder in ("route_run", "route_run_2"):
            shutil.copytree(m.WORK / stop.FIXTURE / "out", base / folder)
        plan = [
            {"name": "a route run of 2 s over the fixture's finished run folder, the timer ticking; then the push button", "kind": "ticking",
             "board": route_board, "folder": str(base / "route_run"), "code": run_code, "runs_s": 2.0, "later_s": 4.0, "push": True},
            {"name": "the same run with nobody looking while it ends (Job.wait() alone), asked 3 s after its end and again", "kind": "nobody looks",
             "board": route_board, "folder": str(base / "route_run_2"), "code": run_code, "runs_s": 2.0, "later_s": 3.0},
            {"name": "the REAL `pcbx check` of the unrouted synth_led_2layer board, the timer ticking", "kind": "real check",
             "board": str(next((base / "led2").glob("*.kicad_pcb"))), "out": str(base / "led2" / "pcbx_out" / "check_1"), "later_s": 4.0},
        ]
        plan_file = base / "plan.json"
        m.write(plan_file, plan)
        started = time.time()
        try:
            output = kicad.run_python(_SECONDS_WINDOW, [str(root / "pcbx" / "plugin"), str(m.ROOT), str(plan_file)], timeout=900)
            line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
            answer = json.loads(line[7:]) if line else {"error": "no result line: " + output[-900:]}
        except Exception as error:                               # noqa: BLE001
            answer = {"error": f"{type(error).__name__}: {str(error)[-1200:]}"}
        answer["files"], answer["seconds"] = before[label], round(time.time() - started, 1)
        record["sides"][label] = answer
    after = {label: {name_: m.sha(root / name_)[:12] for name_ in m.WINDOW_FILES} for label, root in sides}
    record["stood_still"] = after == before
    judge_seconds(record)
    record["ok"] = bool(record["ok"] and record["stood_still"])
    m.write(data / "seconds.json", record)
    say_seconds(record)
    print(f"{m.stamp()} written: {m.rel(data / 'seconds.json')}; the files stood still: {record['stood_still']}", flush=True)
    print(f"{m.stamp()} END OF THE SECONDS PROBE: {'everything as asked' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


def judge_seconds_again() -> int:
    alone = m.CANDIDATE.resolve() == m.ROOT.resolve()
    data = DATA_BASE / ("tree" if alone else m.CANDIDATE.name)
    record = m.read(data / "seconds.json")
    judge_seconds(record)
    record["ok"] = bool(record["ok"] and record.get("stood_still"))
    m.write(data / "seconds.json", record)
    say_seconds(record)
    print(f"{m.stamp()} END OF THE JUDGEMENT OF THE SECONDS: {'everything as asked' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


# ------------------------------------------------------------------------------- accept (3), (5), (7): the builder's tests
SHELL_TESTS = "pcbx/tests/test_plugin_shell.py"
ENGINE_TESTS = "pcbx/tests/test_plugin_engine.py"
# accept (8): 'one assertion is new for the folder without it, red on the bytes of 00:25'; accept (9): 'a test that asks the
# line twice, the second time later, red on the bytes of 00:54' - the copy's four files as they stood before clause (8)
# was built (byte for byte the builder's tmp/builder-c/engine_b604_red25) and before clause (9) was built (launcher.py
# 35378f8d0da7 / action.py bc283299ff24), both kept by me
BYTES_0025 = m.ROOT / "tmp" / "checker-b" / "b604_bytes_0025"
BYTES_0054 = m.ROOT / "tmp" / "checker-b" / "b604_bytes_0054"
KEPT_BYTES = (("red25", "00:25", BYTES_0025, "(8)"), ("red54", "00:54", BYTES_0054, "(9)"))


def red_kept_copy(which: str, clock: str, kept: Path) -> dict:
    """MY red copy over kept bytes: the candidate's pcbx/ with action.py and launcher.py as they stood at `clock` on
    2026-12-05, before the clause that was added after it was built."""
    red = m.SCRATCH / f"{which}_copy"
    if red.exists():
        shutil.rmtree(red)
    shutil.copytree(m.CANDIDATE / "pcbx", red / "pcbx", ignore=shutil.ignore_patterns("__pycache__", "_runs"))
    for board_name in ("synth_led_2layer", "synth_led_6layer"):
        if (m.CANDIDATE / "bench" / "boards" / board_name).is_dir():
            shutil.copytree(m.CANDIDATE / "bench" / "boards" / board_name, red / "bench" / "boards" / board_name)
    for name in m.WINDOW_FILES:
        shutil.copyfile(kept / name, red / name)
    files = [path.relative_to(red).as_posix() for path in sorted((red / "pcbx").rglob("*")) if path.is_file()]
    unlike = sorted(name for name in files if m.sha(red / name) != m.sha(m.CANDIDATE / name))
    out = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "folder": m.rel(red), "files": len(files), "unlike_the_candidate": unlike,
           "the_kept_bytes": {name: m.sha(kept / name)[:12] for name in m.WINDOW_FILES + (SHELL_TESTS,)}, "kept_in": m.rel(kept),
           "as_meant": bool(unlike) and set(unlike) <= set(m.WINDOW_FILES)}
    m.write(DATA_BASE / m.CANDIDATE.name / f"{which}_copy.json", out)
    print(f"{m.stamp()} my red copy of {clock} {out['folder']}: {out['the_kept_bytes']}; unlike the candidate: {unlike}; as meant: "
          f"{out['as_meant']}", flush=True)
    return out


def red_kept_suite(which: str, clock: str, kept: Path) -> dict:
    """The copy's shell tests over my red copy of `clock`, in a process of its own - as b602_push.suites runs a module."""
    data = DATA_BASE / m.CANDIDATE.name
    made = red_kept_copy(which, clock, kept)
    out = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "which": which, "clock": clock, "copy": made["folder"],
           "as_meant": made["as_meant"], "suites": {}}
    if made["as_meant"]:
        label, module_name, root_mode, home_mode, patterns = m.PLANS["redtree"][0]
        started = time.time()
        done = subprocess.run([str(m.VENV_PYTHON), "-B", "-u", str(Path(m.__file__).resolve()), "--candidate", str(m.CANDIDATE),
                               "--base", str(m.BASE), "--data", m.DATA.name, "one_suite", str(m.SCRATCH / f"{which}_copy"), module_name,
                               root_mode, home_mode, f"{which}_{label}", *patterns], cwd=str(m.ROOT), env=m.clean_env(),
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1500,
                              creationflags=m.NO_WINDOW)
        printed = (done.stdout or "") + (done.stderr or "")
        (data / f"tests_{which}_{label}.txt").write_text(printed, encoding="utf-8", newline="\n")
        line = next((entry for entry in reversed(printed.splitlines()) if entry.startswith("SUITE ")), None)
        entry = json.loads(line[6:]) if line else {"problem": printed[-800:]}
        entry.update({"exit": done.returncode, "seconds": round(time.time() - started, 1), "module": module_name})
        out["suites"][label] = entry
        print(f"{m.stamp()} {which} {label}: exit {entry['exit']}, ran {entry.get('ran')}, failures "
              f"{sorted({found[0] for found in entry.get('failures', [])})}, errors "
              f"{sorted({found[0] for found in entry.get('errors', [])})}, {entry['seconds']} s", flush=True)
    m.write(data / f"suites_{which}.json", out)
    return out


def test_sources(path: Path) -> dict:
    """'Class.test_name' -> {the test's source, its first and last line, the first line of its docstring}."""
    import ast
    source = Path(path).read_text(encoding="utf-8")
    found = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name.startswith("test"):
                    found[f"{node.name}.{item.name}"] = {
                        "source": ast.get_source_segment(source, item), "lines": [item.lineno, item.end_lineno],
                        "says": (ast.get_docstring(item) or "").strip().splitlines()[0][:300] if ast.get_docstring(item) else ""}
    return found


def judge_tests() -> dict:
    """The copy's shell tests on the copy and over the TREE's action.py and launcher.py: every test that is new against
    the tree's test file is red there, every changed test is red at a line that is new, no other test is red."""
    data = DATA_BASE / m.CANDIDATE.name
    on_copy, on_red = m.read(data / "suites_candidate.json"), m.read(data / "suites_redtree.json")
    tree_tests, copy_tests = test_sources(m.ROOT / SHELL_TESTS), test_sources(m.CANDIDATE / SHELL_TESTS)
    new = sorted(set(copy_tests) - set(tree_tests))
    gone = sorted(set(tree_tests) - set(copy_tests))
    changed = sorted(name for name in copy_tests if name in tree_tests and copy_tests[name]["source"] != tree_tests[name]["source"])
    added = m.added_lines(m.ROOT / SHELL_TESTS, m.CANDIDATE / SHELL_TESTS)
    mode_tests = set(m.MODE_TESTS)

    def not_green(entry: dict) -> List[str]:
        return sorted({found[0] for found in (entry.get("failures") or []) + (entry.get("errors") or [])})

    shell, engine = (on_copy.get("suites") or {}).get("shell") or {}, (on_copy.get("suites") or {}).get("engine") or {}
    single = {label: (on_copy.get("suites") or {}).get(label) or {} for label in ("shell_copied_plugin", "shell_install_prints")}
    red = (on_red.get("suites") or {}).get("shell") or {}
    red_names = not_green(red)
    failed_at = m.failing_lines(data / "tests_redtree_shell.txt", "test_plugin_shell.py")
    checks = []

    def check(point: str, what: str, ok: bool, detail: str) -> None:
        checks.append({"point": point, "what": what, "ok": bool(ok), "detail": detail})

    check("(3)", "the engine module on the copy: every test green, none skipped",
          engine.get("ok") is True and engine.get("ran") == len(m.test_names(m.CANDIDATE / ENGINE_TESTS)) and not engine.get("skipped"),
          f"ran {engine.get('ran')} of {len(m.test_names(m.CANDIDATE / ENGINE_TESTS))}, not green {not_green(engine)}, skipped "
          f"{len(engine.get('skipped') or [])}; the file is the tree's: {m.sha(m.CANDIDATE / ENGINE_TESTS) == m.sha(m.ROOT / ENGINE_TESTS)}")
    check("(3)", "the shell module on the copy as ONE run (the module's ROOT and PCBX_HOME = ES): every test runs, and green but the two "
          "a plain copy cannot pass in that mode", shell.get("ran") == len(copy_tests) and set(not_green(shell)) <= mode_tests
          and not shell.get("skipped"),
          f"ran {shell.get('ran')} of {len(copy_tests)}, not green {not_green(shell)}, skipped {len(shell.get('skipped') or [])}")
    check("(3)", "each of those two green in a run of its own in the mode it needs",
          all(entry.get("ok") is True and entry.get("ran") == 1 for entry in single.values()),
          str({label: [entry.get("ran"), entry.get("ok")] for label, entry in single.items()}))
    check("(3)", "no test of the tree's file is gone", not gone, f"gone: {gone or 'none'}")
    check("(3) (5) (7)", "tests new against the tree's file: there are some", bool(new), f"{len(new)} new: {new}")
    check("(3) (5) (7)", "EVERY new test is RED on the tree's action.py and launcher.py", bool(new) and all(name in red_names for name in new),
          f"new and green there: {[name for name in new if name not in red_names] or 'none'}")
    changed_red = [name for name in changed if name in red_names]
    check("(5)", "a changed test that is red on the tree's two files is red at a line that is new in the test file",
          all(failed_at.get(name) in added for name in changed_red),
          str({name: [failed_at.get(name), failed_at.get(name) in added] for name in changed_red}) or "no changed test is red")
    unchanged_red = [name for name in red_names if name not in new and name not in changed and name not in mode_tests]
    check("(1) (4)", "no unchanged test is red on the tree's two files (but the two of the mode)", not unchanged_red,
          f"unchanged and red: {unchanged_red or 'none'}")
    check("(3)", "my red copy is the copy with the tree's action.py and launcher.py, and both sides stood still",
          (m.read(data / "red_tree_copy.json") or {}).get("as_meant") is True and on_copy.get("stood_still") is True
          and on_red.get("stood_still") is True,
          f"unlike the copy: {(m.read(data / 'red_tree_copy.json') or {}).get('unlike_the_candidate')}")
    # accept (8) and (9): the test file against the kept one of 00:25 / 00:54, and the copy's tests over the two files kept then
    since = {}
    for which, clock, kept, point in KEPT_BYTES:
        on_kept = m.read(data / f"suites_{which}.json") if (data / f"suites_{which}.json").is_file() else {}
        red_kept = (on_kept.get("suites") or {}).get("shell") or {}
        red_kept_names = [name for name in not_green(red_kept) if name not in mode_tests]
        failed_at_kept = m.failing_lines(data / f"tests_{which}_shell.txt", "test_plugin_shell.py")
        tests_kept = test_sources(kept / SHELL_TESTS) if (kept / SHELL_TESTS).is_file() else {}
        new_since = sorted(set(copy_tests) - set(tests_kept))
        changed_since = sorted(name for name in copy_tests if name in tests_kept and copy_tests[name]["source"] != tests_kept[name]["source"])
        added_since = m.added_lines(kept / SHELL_TESTS, m.CANDIDATE / SHELL_TESTS) if (kept / SHELL_TESTS).is_file() else set()
        made = m.read(data / f"{which}_copy.json") if (data / f"{which}_copy.json").is_file() else {}
        check(point, f"my red copy of {clock} is the copy with action.py and launcher.py as they stood before clause {point} was built, and "
              f"every test ran over it", on_kept.get("as_meant") is True and red_kept.get("ran") == len(copy_tests),
              f"as meant: {on_kept.get('as_meant')}; ran {red_kept.get('ran')} of {len(copy_tests)}; unlike the copy: "
              f"{made.get('unlike_the_candidate')}; the kept bytes: {made.get('the_kept_bytes')}")
        check(point, f"the test file has changed since {clock} and a test is RED on the bytes of {clock}", bool(added_since) and bool(red_kept_names),
              f"new since {clock}: {new_since or 'none'}; changed since: {changed_since or 'none'}; red there: {red_kept_names or 'none'}")
        check(point, f"every test that is red on the bytes of {clock} is new since then, or changed and red at a line that is new since then",
              all(name in new_since or (name in changed_since and failed_at_kept.get(name) in added_since) for name in red_kept_names),
              str({name: ["new" if name in new_since else "changed" if name in changed_since else "UNCHANGED", failed_at_kept.get(name),
                          failed_at_kept.get(name) in added_since] for name in red_kept_names}))
        since[clock] = {"point": point, "test_file_then": m.sha(kept / SHELL_TESTS)[:12] if (kept / SHELL_TESTS).is_file() else None,
                        "new": new_since, "changed": changed_since, "red_on_the_bytes_kept_then": red_kept_names,
                        "failed_at_line": failed_at_kept, "lines_new_since": len(added_since),
                        "what_they_say": {name: copy_tests[name]["says"] for name in red_kept_names if name in copy_tests}}
    record = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": m.rel(m.CANDIDATE), "since": since,
              "files": {name: [m.sha(m.ROOT / name)[:12], m.sha(m.CANDIDATE / name)[:12]] for name in (SHELL_TESTS, ENGINE_TESTS) + m.WINDOW_FILES},
              "tests_of_the_tree": len(tree_tests), "tests_of_the_copy": len(copy_tests), "new": new, "gone": gone, "changed": changed,
              "what_the_new_tests_say": {name: copy_tests[name]["says"] for name in new},
              "what_the_changed_tests_say": {name: copy_tests[name]["says"] for name in changed},
              "on_the_copy": {"engine": [engine.get("ran"), not_green(engine)], "shell": [shell.get("ran"), not_green(shell)],
                              **{label: [entry.get("ran"), not_green(entry)] for label, entry in single.items()}},
              "on_the_trees_two_files": {"ran": red.get("ran"), "red": red_names, "failed_at_line": failed_at,
                                         "changed_and_green": [name for name in changed if name not in red_names]},
              "checks": checks, "not_ok": [entry for entry in checks if not entry["ok"]]}
    record["ok"] = not record["not_ok"]
    m.write(data / "tests.json", record)
    print(f"{m.stamp()} the shell tests: the tree's file has {len(tree_tests)}, the copy's {len(copy_tests)}; new {len(new)}, changed "
          f"{len(changed)}, gone {len(gone)}", flush=True)
    for name in new:
        print(f"   NEW     {name} - {'RED' if name in red_names else 'GREEN'} on the tree's two files: {copy_tests[name]['says'][:160]}", flush=True)
    for name in changed:
        print(f"   CHANGED {name} - {'red at line ' + str(failed_at.get(name)) if name in red_names else 'green'} on the tree's two files", flush=True)
    for entry in checks:
        print(f"   {'ok    ' if entry['ok'] else 'NOT OK'} {entry['point']} {entry['what']}: {entry['detail'][:500]}", flush=True)
    print(f"{m.stamp()} written: {m.rel(data / 'tests.json')}; {len(checks)} checks, {len(record['not_ok'])} NOT as asked", flush=True)
    return record


def tests() -> int:
    """The builder's two test modules on the copy (three modes), its shell tests over the tree's action.py and
    launcher.py (my own red copy) and over the two files as they stood at 00:25, before clause (8) was built, and at
    00:54, before clause (9) was built (my red copies of 00:25 and of 00:54), then judge_tests()."""
    m.DATA = DATA_BASE / m.CANDIDATE.name                         # the suites' data lie with this task's
    m.DATA.mkdir(parents=True, exist_ok=True)
    for which in ("candidate", "redtree"):
        code = m.suites(which)
        if code:
            print(f"{m.stamp()} the suites '{which}' could not be run as meant (exit {code})", flush=True)
            return 2
    for which, clock, kept, _point in KEPT_BYTES:                 # accept (8), (9): over the bytes of 00:25 and of 00:54
        red_kept_suite(which, clock, kept)
    record = judge_tests()
    print(f"{m.stamp()} END OF THE TESTS: {'everything as asked' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


def judge_tests_again() -> int:
    record = judge_tests()
    print(f"{m.stamp()} END OF THE JUDGEMENT OF THE TESTS: {'everything as asked' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


# ---------------------------------------------------------------------------------------------------------------------
# THE CLOSING PROBE (asked by the coordinator 2026-12-05 01:21 after CHECKER-V's pass through the real window): what is
# left alive of the plugin after its run window has been closed
# ---------------------------------------------------------------------------------------------------------------------

_CLOSING_WINDOW = r"""
import ctypes, gc, json, os, subprocess, sys, time
plugin_dir, home, plan_file = sys.argv[1:4]
sys.path.insert(0, plugin_dir)
import wx
app = wx.App(False)
import pcbx_kicad
from pcbx_kicad import action, launcher
with open(plan_file, "r", encoding="utf-8") as handle:
    PLAN = json.load(handle)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
try:
    wx.Log.SetActiveTarget(wx.LogStderr())             # a message of wx goes to stderr: no log window can come up
except Exception:
    wx.Log.EnableLogging(False)
user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
HWND = ctypes.c_void_p
ENUM = ctypes.WINFUNCTYPE(ctypes.c_bool, HWND, ctypes.c_void_p)
user32.IsWindow.argtypes = [HWND]
user32.IsWindowEnabled.argtypes = [HWND]
user32.IsWindowVisible.argtypes = [HWND]
user32.SendMessageW.argtypes = [HWND, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.GetWindowTextW.argtypes = [HWND, ctypes.c_wchar_p, ctypes.c_int]
user32.GetClassNameW.argtypes = [HWND, ctypes.c_wchar_p, ctypes.c_int]
user32.EnumThreadWindows.argtypes = [ctypes.c_uint, ENUM, ctypes.c_void_p]
user32.GetCapture.restype = HWND
kernel32.GetCurrentProcess.restype = ctypes.c_void_p
user32.GetGuiResources.argtypes = [ctypes.c_void_p, ctypes.c_uint]
WM_CLOSE = 0x0010
SLEEPER = "import time; time.sleep(600)"
ENDER = "import sys, time; time.sleep(float(sys.argv[2])); sys.exit(int(sys.argv[1]))"
PUSHER = ("import sys, time; time.sleep(float(sys.argv[2])); "
          "sys.stdout.write('a stand-in of pcbx.plugin.push that ends with ' + sys.argv[1] + '\\n'); sys.exit(int(sys.argv[1]))")
ASKED = []                       # every question a window of the plugin asks through wx.MessageBox: answered here, none is shown
ANSWER = [wx.YES]
LIVE, PUSHES = [], []
LIMIT = 20                       # seconds the window's own timer gets to show a verdict before this probe ticks by hand

def answered(message, caption="", style=0, parent=None, *more, **named):
    ASKED.append(" ".join(str(message).split())[:140])
    return ANSWER[0]

wx.MessageBox = answered

class Unseen(wx.SingleChoiceDialog):
    # the plugin's two first questions are wx.SingleChoiceDialog.ShowModal(): the dialog is BUILT as the plugin builds it,
    # the modal loop is left out (a shown dialog is not allowed here) and the first answer is given
    made = []
    def __init__(self, *args, **named):
        super().__init__(*args, **named)
        Unseen.made.append(self)
    def ShowModal(self):
        return wx.ID_OK

wx.SingleChoiceDialog = Unseen

def breathe(times=2):
    # what the event loop of a shown window does between two events: the pending events (the timer's among them), the
    # idle work and the objects waiting to be deleted (a destroyed frame is deleted there)
    for _ in range(times):
        try:
            loop = app.GetTraits().CreateEventLoop()
            activator = wx.EventLoopActivator(loop)
            loop.YieldFor(wx.EVT_CATEGORY_ALL)
            loop.ProcessIdle()
            del activator
            del loop
        except Exception:
            app.ProcessPendingEvents()

def gone(thing):
    try:
        thing.GetId()
        return False
    except RuntimeError:                                  # 'wrapped C/C++ object of type ... has been deleted'
        return True

def describe(window):
    try:
        title = window.GetTitle() if hasattr(window, "GetTitle") else window.GetLabel()
    except Exception:
        title = "?"
    return type(window).__name__ + " '" + str(title)[:60] + "'"

def thread_windows():
    found = []
    def each(handle, _more):
        title, kind = ctypes.create_unicode_buffer(160), ctypes.create_unicode_buffer(160)
        user32.GetWindowTextW(handle, title, 160)
        user32.GetClassNameW(handle, kind, 160)
        found.append([kind.value, title.value[:60], bool(user32.IsWindowVisible(handle)), bool(user32.IsWindowEnabled(handle))])
        return True
    user32.EnumThreadWindows(kernel32.GetCurrentThreadId(), ENUM(each), None)
    return sorted(found)

def gui_objects():
    process = kernel32.GetCurrentProcess()
    return {"gdi": int(user32.GetGuiResources(process, 0)), "user": int(user32.GetGuiResources(process, 1))}

def press(button):
    # the button's own event, to the handler the plugin has bound (a hidden window takes no click of the mouse)
    event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
    event.SetEventObject(button)
    return bool(button.GetEventHandler().ProcessEvent(event))

def menu_command(parent, item_id, count):
    # a command of the parent's own menu, sent as wx sends it when the item is chosen: does it reach the handler?
    before = count[0]
    try:
        handled = bool(parent.ProcessCommand(item_id))
    except Exception:
        event = wx.CommandEvent(wx.EVT_MENU.typeId, item_id)
        event.SetEventObject(parent)
        handled = bool(parent.GetEventHandler().ProcessEvent(event))
    return bool(handled and count[0] == before + 1)

def general(parent):
    top = list(wx.GetTopLevelWindows())
    disablers, timers_running = 0, 0
    for thing in gc.get_objects():
        if isinstance(thing, wx.WindowDisabler):
            disablers += 1
        elif isinstance(thing, wx.Timer):
            try:
                timers_running += 1 if thing.IsRunning() else 0
            except RuntimeError:
                pass
    return {
        "top_level_windows": [describe(window) for window in top],
        "only_the_parent_is_left": len(top) == 1 and top[0].GetHandle() == parent.GetHandle(),
        "children_of_the_parent": [describe(window) for window in parent.GetChildren()],
        "parent_enabled_wx": bool(parent.IsEnabled()),
        "parent_enabled_win32": bool(user32.IsWindowEnabled(parent.GetHandle())),
        "timers_running": timers_running,
        "modal_dialogs": [describe(window) for window in top if isinstance(window, wx.Dialog) and window.IsModal()],
        "an_event_loop_is_active": wx.EventLoopBase.GetActive() is not None,
        "window_disablers": disablers,
        "busy_cursor": bool(wx.IsBusy()),
        "mouse_capture": wx.Window.GetCapture() is not None or bool(user32.GetCapture()),
        "shown": [describe(window) for window in top if window.IsShown()],
        "native_shown": [entry for entry in thread_windows() if entry[2]],
    }

def label_of(window):
    return " ".join(window.status.GetLabel().split())

def until(condition, limit, window=None, seen=None):
    began = time.time()
    while time.time() - began < limit:
        breathe(1)
        if window is not None and seen is not None and not gone(window):
            label = label_of(window)
            if not seen or seen[-1] != label:
                seen.append(label)
        if condition():
            return True
        time.sleep(0.05)
    return False

def close(window, way):
    if way == "Close":
        return press(window.close_button)                # the Close button: the plugin's handler calls self.Close()
    user32.SendMessageW(window.GetHandle(), WM_CLOSE, 0, 0)   # what the X of the title bar ends in
    return True

def first_dialogs(parent):
    found = {}
    asks = (("which command", lambda: action._ask_action(parent, PLAN["board"])),
            ("how long", lambda: action._ask_time(parent, "route")))
    for name, ask in asks:
        del Unseen.made[:]
        answer = ask()
        breathe(3)
        dialog = Unseen.made[0] if Unseen.made else None
        entry = general(parent)
        entry.update({"answer": repr(answer), "dialogs_built": len(Unseen.made),
                      "the_dialog_is_destroyed": dialog is not None and gone(dialog)})
        found[name] = entry
    return found

def a_case(parent, case, way, item_id, count):
    entry = {"case": case["name"], "kind": case["kind"], "closed_by": way}
    del ASKED[:]
    ANSWER[0] = wx.YES
    native_before, objects_before = thread_windows(), gui_objects()
    sleeps = case["process"] == "sleeps"
    arguments = [] if sleeps else [str(case["code"]), str(case["runs_s"])]
    process = subprocess.Popen([sys.executable, "-c", SLEEPER if sleeps else ENDER] + arguments, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    job = launcher.Job("route", PLAN["board"], home, case["folder"], process, case["folder"] + ".log", ["pcbx", "route", PLAN["board"]])
    LIVE.append(job)
    window = action.RunWindow(action._editor_window(), job)   # as PcbxAction.Run() builds it; Show() is never called
    timer, handle = window.timer, window.GetHandle()
    entry["the_parent_is_mine"] = window.GetParent() is not None and window.GetParent().GetHandle() == parent.GetHandle()
    entry["floats_on_the_parent"] = bool(window.GetWindowStyleFlag() & wx.FRAME_FLOAT_ON_PARENT)
    entry["its_timer_runs_from_the_start"] = bool(timer.IsRunning())
    seen, kind = [label_of(window)], case["kind"]
    verdict_shown = None
    if kind in ("ends by itself", "push ends", "closed while the push runs"):
        verdict_shown = until(lambda: not timer.IsRunning(), LIMIT, window, seen)
    elif kind in ("stopped", "stopped after a no"):
        until(lambda: False, 1.3, window, seen)             # the window's own timer ticks twice while the run goes on
        if kind == "stopped after a no":                    # first the window is closed while the run goes on - and the
            ANSWER[0] = wx.NO                               # question 'pcbx is still running. Stop it?' is answered NO
            close(window, way)
            breathe(3)
            entry["after_the_no"] = {"asked": list(ASKED), "the_window_is_destroyed": gone(window),
                                     "the_process_has_ended": process.poll() is not None,
                                     "its_timer_runs": bool(timer.IsRunning())}
            ANSWER[0] = wx.YES
            until(lambda: False, 0.6, window, seen)
        entry["stop_was_live"] = bool(window.stop_button.IsEnabled())
        press(window.stop_button)
        entry["right_after_stop"] = label_of(window)
        verdict_shown = until(lambda: not timer.IsRunning(), LIMIT, window, seen)
    elif kind == "stop after the end":
        until(lambda: False, 0.7, window, seen)             # one tick of the window's own timer: the run is going on
        process.wait(30)                                    # no tick now: the process ends and the window has not seen it
        entry["the_process_had_ended_before_stop"] = process.poll() is not None
        entry["stop_was_live"] = bool(window.stop_button.IsEnabled())
        press(window.stop_button)
        entry["right_after_stop"] = label_of(window)
        verdict_shown = until(lambda: not timer.IsRunning(), LIMIT, window, seen)
    elif kind == "closed while it runs":
        until(lambda: False, 1.3, window, seen)
    entry["the_verdict_came_by_the_windows_own_timer"] = verdict_shown
    if verdict_shown is False:                              # the timer did not bring it within LIMIT s: by hand, and said
        for _ in range(200):
            window.on_timer(None)
            if job.done() and not timer.IsRunning():
                break
            time.sleep(0.1)
        seen.append(label_of(window))
    if kind in ("push ends", "closed while the push runs"):
        def start_push(dry_run=False):
            log_path = case["folder"] + ".push.log"
            with open(log_path, "w", encoding="utf-8") as log:
                pushing = subprocess.Popen([sys.executable, "-c", PUSHER, str(case["push_code"]), str(case["push_s"])], stdout=log,
                                           stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            PUSHES.append(pushing)
            return launcher.PushJob(pushing, log_path, ["the stand-in of pcbx.plugin.push"])
        job.push = start_push
        entry["push_was_live"] = bool(window.push_button.IsEnabled())
        pushes_before = len(PUSHES)
        if entry["push_was_live"]:
            press(window.push_button)
        entry["a_push_ran"] = len(PUSHES) == pushes_before + 1
        entry["the_timer_runs_while_the_push_runs"] = bool(timer.IsRunning())
        if kind == "push ends":
            entry["the_push_was_seen_ended_by_the_windows_own_timer"] = until(
                lambda: window.push_job is None and not timer.IsRunning(), LIMIT, window, seen)
        else:
            until(lambda: False, 0.3, window, seen)
    entry["statuses"] = seen[:2] + (["..."] if len(seen) > 4 else []) + seen[2:][-2:]
    entry["status_at_the_close"] = label_of(window)
    entry["buttons_at_the_close"] = {name: bool(getattr(window, name).IsEnabled())
                                     for name in ("folder_button", "report_button", "push_button", "stop_button", "close_button")}
    entry["the_process_runs_at_the_close"] = process.poll() is None
    entry["the_timer_runs_at_the_close"] = bool(timer.IsRunning())
    close(window, way)
    if kind == "closed while the push runs" and PUSHES:
        entry["the_push_process_runs_right_after_the_close"] = PUSHES[-1].poll() is None
    breathe(3)
    try:
        process.wait(20)
    except Exception:
        pass
    breathe(1)
    after = general(parent)
    after.update({"the_window_is_destroyed": gone(window), "its_native_window_is_gone": not bool(user32.IsWindow(handle)),
                  "its_timer_runs": bool(timer.IsRunning()), "the_process_has_ended": process.poll() is not None,
                  "exit_code": process.poll()})
    entry["after"] = after
    entry["asked"] = list(ASKED)
    if kind == "closed while the push runs" and PUSHES:
        try:
            PUSHES[-1].wait(30)
        except Exception:
            pass
        entry["the_push_process_ended_by_itself_with"] = PUSHES[-1].poll()
    entry["menu_command_of_the_parent_arrives"] = menu_command(parent, item_id, count)
    native_after = thread_windows()
    entry["native_windows_as_before_the_case"] = native_after == native_before
    if native_after != native_before:
        entry["native_windows_new"] = [one for one in native_after if one not in native_before][:6]
        entry["native_windows_gone"] = [one for one in native_before if one not in native_after][:6]
    entry["gui_objects"] = {"before": objects_before, "after": gui_objects()}
    return entry

out = {"python": sys.version.split()[0], "wx": wx.version(), "cases": [], "error": None}
try:
    parent = wx.Frame(None, title="the parent frame of CHECKER-B's closing probe (never shown) - PCB Editor")
    bar, menu = wx.MenuBar(), wx.Menu()
    item = menu.Append(wx.ID_ANY, "An item of the parent's menu")
    bar.Append(menu, "A menu")
    parent.SetMenuBar(bar)
    COUNT = [0]
    def counted(_event):
        COUNT[0] += 1
    parent.Bind(wx.EVT_MENU, counted, item)
    breathe(2)
    found_parent = action._editor_window()
    out["the_plugin_finds_the_parent"] = found_parent is not None and found_parent.GetHandle() == parent.GetHandle()
    baseline = general(parent)
    baseline.update({"native": thread_windows(), "gui_objects": gui_objects(),
                     "menu_command_of_the_parent_arrives": menu_command(parent, item.GetId(), COUNT)})
    out["baseline"] = baseline
    out["first_dialogs"] = first_dialogs(parent)
    for case in PLAN["cases"]:
        for way in ("Close", "X"):
            out["cases"].append(a_case(parent, case, way, item.GetId(), COUNT))
    at_the_end = general(parent)
    at_the_end.update({"native": thread_windows(), "gui_objects": gui_objects(),
                       "menu_command_of_the_parent_arrives": menu_command(parent, item.GetId(), COUNT)})
    out["at_the_end"] = at_the_end
    out["menu_commands_counted"] = COUNT[0]
    parent.Destroy()
    breathe(3)
    out["after_the_parent_was_destroyed"] = {"top_level_windows": [describe(window) for window in wx.GetTopLevelWindows()],
                                             "native": thread_windows()}
except Exception:
    import traceback
    out["error"] = traceback.format_exc()[-2500:]
for job in LIVE:                                        # nothing of this probe stays behind, whatever happened
    try:
        if not job.done():
            job.cancel()
            job.wait(30)
    except Exception:
        pass
for pushing in PUSHES:
    try:
        if pushing.poll() is None:
            pushing.kill()
    except Exception:
        pass
print("RESULT " + json.dumps(out))
"""

CLOSING_CANNOT_SHOW = (
    "the window is never shown: it is never activated and never has the focus, so nothing here says what Windows does with the "
    "activation and the focus of the parent when a shown window of the plugin is closed (a frame that floats on its parent)",
    "the parent is a wx.Frame of this probe with a menu bar of its own - not KiCad's PCB editor: KiCad's own menus, its tool "
    "framework and what KiCad does around a plugin's Run() are not in this process",
    "a menu is never OPENED here (a pop-up needs the screen): what is read is that the parent is enabled (wx and Win32), that no "
    "window holds the mouse, and that a menu command sent to the parent reaches its handler",
    "the plugin's two first questions are modal dialogs (wx.SingleChoiceDialog.ShowModal()): the dialog is built and destroyed as "
    "the plugin does it, but the modal loop itself - which disables the parent while the dialog is shown and enables it again - is "
    "left out; the same holds for the plugin's wx.MessageBox questions, which are answered by this probe and never shown",
    "the buttons are pressed through their own wx event (the handler the plugin has bound), the X through WM_CLOSE to the "
    "window: no mouse and no keyboard",
    "the runs are processes of this probe (a Python that sleeps or ends with a code) over prepared run folders, and the push is "
    "a stand-in process: no engine, no KiCad, no API",
)

CLOSING_COUNTED = ("the_case_went_as_planned", "the_window_is_destroyed", "only_the_parent_is_left", "the_parent_is_enabled",
                   "no_timer_runs", "no_modal_dialog_and_no_event_loop", "no_window_disabler", "the_process_has_ended",
                   "no_mouse_capture_and_not_busy", "the_parents_menu_command_arrives", "nothing_was_shown")


def closing_plan(folders: dict, board: str, run_code: int) -> dict:
    """The cases of the closing probe; each is taken through twice - closed by the Close button and by the X."""
    whole, nothing = str(folders["whole"]), str(folders["nothing"])
    return {"board": board, "cases": [
        {"name": "(a) a run that ends by itself (2 s, the fixture's finished run folder)", "kind": "ends by itself",
         "process": "ends", "code": run_code, "runs_s": 2.0, "folder": whole},
        {"name": "(b) a run stopped mid-way (Stop after two ticks, nothing in the run folder)", "kind": "stopped",
         "process": "sleeps", "folder": nothing},
        {"name": "(c) Stop arrives as the run finishes: its files are whole, its process still alive", "kind": "stopped",
         "process": "sleeps", "folder": whole},
        {"name": "(c') Stop arrives after the process has ended, before a tick of the window has seen the end", "kind": "stop after the end",
         "process": "ends", "code": run_code, "runs_s": 1.5, "folder": whole},
        {"name": "(d) the window is closed while the run goes on (the question answered YES)", "kind": "closed while it runs",
         "process": "sleeps", "folder": nothing},
        {"name": "(e) closed while the run goes on, the question answered NO; then Stop, then closed", "kind": "stopped after a no",
         "process": "sleeps", "folder": nothing},
        {"name": "(f) after the run a push (a stand-in that ends with 0 after 1 s) is asked and seen ended; then closed", "kind": "push ends",
         "process": "ends", "code": run_code, "runs_s": 1.0, "folder": whole, "push_code": 0, "push_s": 1.0},
        {"name": "(g) the window is closed while the push (a stand-in of 3 s) still runs", "kind": "closed while the push runs",
         "process": "ends", "code": run_code, "runs_s": 1.0, "folder": whole, "push_code": 0, "push_s": 3.0},
    ]}


def closing_as_planned(entry: dict) -> List[str]:
    """What did NOT go as the case was planned (so that a case that never reached its close is not counted as fine)."""
    kind, wrong = entry.get("kind"), []
    status, asked = str(entry.get("status_at_the_close") or ""), entry.get("asked") or []
    if not entry.get("the_parent_is_mine"):
        wrong.append("the window's parent is not the probe's frame")
    if kind in ("ends by itself", "push ends", "closed while the push runs", "stop after the end"):
        if "stopped by you" in status or "is running" in status or "stopping" in status:
            wrong.append(f"the status at the close is no verdict of a run that ended by itself: {status[:90]}")
    if kind == "stopped":
        if "stopped by you after" not in status:
            wrong.append(f"the status at the close does not say 'stopped by you': {status[:90]}")
        if "whole" in str(entry.get("case")) and "result is whole" not in status:
            wrong.append(f"the stop over the whole folder is not called whole: {status[:90]}")
        if not entry.get("stop_was_live"):
            wrong.append("the Stop button was not live")
    if kind == "stop after the end" and not (entry.get("the_process_had_ended_before_stop") and entry.get("stop_was_live")):
        wrong.append("the process had not ended before Stop, or Stop was not live")
    if kind == "closed while it runs":
        if not (entry.get("the_process_runs_at_the_close") and entry.get("the_timer_runs_at_the_close")):
            wrong.append("the run or the timer was not going at the close")
        if not any("still running" in question for question in asked):
            wrong.append(f"the question 'pcbx is still running. Stop it?' was not asked: {asked}")
    if kind == "stopped after a no":
        middle = entry.get("after_the_no") or {}
        if middle.get("the_window_is_destroyed") or middle.get("the_process_has_ended") or not middle.get("its_timer_runs"):
            wrong.append(f"after the NO the window, the run and the timer do not all go on: {middle}")
        if not any("still running" in question for question in middle.get("asked") or []):
            wrong.append("the question was not asked before the NO")
        if "stopped by you after" not in status:
            wrong.append(f"the status at the close does not say 'stopped by you': {status[:90]}")
    if kind in ("push ends", "closed while the push runs"):
        if not (entry.get("push_was_live") and entry.get("a_push_ran")):
            wrong.append("the push was not live or did not run")
        if not any("pcbx will create the tracks and vias" in question for question in asked):
            wrong.append(f"the push's question was not asked: {asked}")
    if kind == "push ends" and not entry.get("the_push_was_seen_ended_by_the_windows_own_timer"):
        wrong.append("the window's timer did not see the push end")
    if kind == "closed while the push runs" and not entry.get("the_timer_runs_at_the_close"):
        wrong.append("the timer was not running at the close (the push had ended already)")
    return wrong


def judge_closing(record: dict) -> dict:
    """After each close of the run window: is anything of the plugin left alive? Counted, for every case and both ways of
    closing: the window is destroyed (the wx object and its native window), only the parent is left among the top-level
    windows and it has the children it had, the parent is enabled (wx and Win32), no timer runs, no modal dialog and no
    event loop is active, no wx.WindowDisabler lives, the run's process has ended, no window holds the mouse and no busy
    cursor is set, a menu command of the parent reaches its handler, nothing was shown. Read and said, not counted: the
    thread's native windows before and after, the GDI and USER objects, and a push process that outlives its window."""
    judged = {}
    for label, side in (record.get("sides") or {}).items():
        baseline = side.get("baseline") or {}
        rows, failed = [], []
        for entry in side.get("cases") or []:
            after = entry.get("after") or {}
            wrong = closing_as_planned(entry)
            found = {
                "the_case_went_as_planned": not wrong,
                "the_window_is_destroyed": bool(after.get("the_window_is_destroyed") and after.get("its_native_window_is_gone")),
                "only_the_parent_is_left": bool(after.get("only_the_parent_is_left")
                                                and after.get("children_of_the_parent") == baseline.get("children_of_the_parent")),
                "the_parent_is_enabled": bool(after.get("parent_enabled_wx") and after.get("parent_enabled_win32")),
                "no_timer_runs": after.get("its_timer_runs") is False and after.get("timers_running") == 0,
                "no_modal_dialog_and_no_event_loop": after.get("modal_dialogs") == []
                and after.get("an_event_loop_is_active") == baseline.get("an_event_loop_is_active"),
                "no_window_disabler": after.get("window_disablers") == 0,
                "the_process_has_ended": after.get("the_process_has_ended") is True,
                "no_mouse_capture_and_not_busy": after.get("mouse_capture") is False and after.get("busy_cursor") is False,
                "the_parents_menu_command_arrives": entry.get("menu_command_of_the_parent_arrives") is True,
                "nothing_was_shown": after.get("shown") == [] and after.get("native_shown") == [],
            }
            not_ok = [key for key in CLOSING_COUNTED if found.get(key) is not True]
            objects = entry.get("gui_objects") or {}
            rows.append({"case": entry.get("case"), "closed_by": entry.get("closed_by"), "status_at_the_close": entry.get("status_at_the_close"),
                         "buttons_at_the_close": entry.get("buttons_at_the_close"), "asked": entry.get("asked"),
                         "by_the_windows_own_timer": entry.get("the_verdict_came_by_the_windows_own_timer"),
                         "exit_code": after.get("exit_code"), "not_as_planned": wrong, "not_ok": not_ok,
                         "readings": {"native_windows_as_before_the_case": entry.get("native_windows_as_before_the_case"),
                                      "native_windows_new": entry.get("native_windows_new"),
                                      "native_windows_gone": entry.get("native_windows_gone"),
                                      "gui_objects": objects,
                                      "the_push_process_runs_right_after_the_close": entry.get("the_push_process_runs_right_after_the_close"),
                                      "the_push_process_ended_by_itself_with": entry.get("the_push_process_ended_by_itself_with"),
                                      "after_the_no": entry.get("after_the_no")}})
            if not_ok:
                failed.append(f"{entry.get('case')} | {entry.get('closed_by')}")
        dialogs, dialogs_not_ok = [], []
        for name, seen in (side.get("first_dialogs") or {}).items():
            fine = bool(seen.get("the_dialog_is_destroyed") and seen.get("dialogs_built") == 1 and seen.get("only_the_parent_is_left")
                        and seen.get("parent_enabled_wx") and seen.get("parent_enabled_win32") and seen.get("window_disablers") == 0
                        and seen.get("modal_dialogs") == [] and seen.get("shown") == [] and seen.get("native_shown") == [])
            dialogs.append({"question": name, "answer": seen.get("answer"), "the_dialog_is_destroyed": seen.get("the_dialog_is_destroyed"),
                            "top_level_windows": seen.get("top_level_windows"), "ok": fine})
            if not fine:
                dialogs_not_ok.append(name)
        end = side.get("at_the_end") or {}
        whole = {
            "the_plugin_finds_the_parent": side.get("the_plugin_finds_the_parent") is True,
            "at_the_end_only_the_parent_is_left": end.get("only_the_parent_is_left") is True,
            "at_the_end_the_parent_is_enabled": bool(end.get("parent_enabled_wx") and end.get("parent_enabled_win32")),
            "at_the_end_no_timer_runs": end.get("timers_running") == 0,
            "at_the_end_the_menu_command_arrives": end.get("menu_command_of_the_parent_arrives") is True,
            "after_the_parent_no_window_is_left": (side.get("after_the_parent_was_destroyed") or {}).get("top_level_windows") == [],
        }
        whole_not_ok = [key for key, value in whole.items() if value is not True]
        judged[label] = {"cases": len(rows), "failed": len(failed), "failed_which": failed, "rows": rows, "first_dialogs": dialogs,
                         "first_dialogs_not_ok": dialogs_not_ok, "whole": whole, "whole_not_ok": whole_not_ok,
                         "readings": {"native_windows_at_the_start": baseline.get("native"), "native_windows_at_the_end": end.get("native"),
                                      "gui_objects_at_the_start": baseline.get("gui_objects"), "gui_objects_at_the_end": end.get("gui_objects"),
                                      "native_windows_after_the_parent_was_destroyed":
                                          (side.get("after_the_parent_was_destroyed") or {}).get("native")},
                         "error": side.get("error"), "files": side.get("files"),
                         "ok": bool(rows) and not side.get("error") and not failed and not dialogs_not_ok and not whole_not_ok
                         and len(dialogs) == 2}
    record["judged"] = judged
    record["cannot_show"] = list(CLOSING_CANNOT_SHOW)
    planned = len((record.get("plan") or {}).get("cases") or []) * 2
    record["ok"] = bool(judged) and all(entry["ok"] and entry["cases"] == planned for entry in judged.values())
    return record


def say_closing(record: dict) -> None:
    for label, entry in (record.get("judged") or {}).items():
        print(f"{m.stamp()} {label} ({entry.get('files')}): error {entry.get('error')}; {entry['cases']} closings, {entry['failed']} with "
              f"something NOT as asked; the whole: {entry['whole_not_ok'] or 'as asked'}", flush=True)
        for seen in entry["first_dialogs"]:
            print(f"   {'ok    ' if seen['ok'] else 'NOT OK'} the first question '{seen['question']}' (built as the plugin builds it, its modal "
                  f"loop left out): answer {seen['answer']}; the dialog is destroyed: {seen['the_dialog_is_destroyed']}; top-level windows "
                  f"after it: {seen['top_level_windows']}", flush=True)
        for row in entry["rows"]:
            readings = row["readings"]
            objects = readings.get("gui_objects") or {}
            more = ""
            if readings.get("the_push_process_runs_right_after_the_close") is not None:
                more = (f"; A READING: the push process runs right after the close: {readings['the_push_process_runs_right_after_the_close']}, "
                        f"it ended by itself with {readings.get('the_push_process_ended_by_itself_with')}")
            if readings.get("native_windows_as_before_the_case") is False:
                more += (f"; A READING: native windows of the thread new {readings.get('native_windows_new')}, gone "
                         f"{readings.get('native_windows_gone')}")
            print(f"   {'NOT OK' if row['not_ok'] else 'ok    '} {row['case']} | closed by {row['closed_by']}: at the close "
                  f"'{str(row['status_at_the_close'])[:110]}', push {'LIVE' if (row['buttons_at_the_close'] or {}).get('push_button') else 'grey'}; "
                  f"asked {row['asked']}; the verdict by the window's own timer: {row['by_the_windows_own_timer']}; exit {row['exit_code']}; "
                  f"USER objects {(objects.get('before') or {}).get('user')} -> {(objects.get('after') or {}).get('user')}"
                  + more + (f"; NOT AS PLANNED: {row['not_as_planned']}" if row["not_as_planned"] else "")
                  + (f"; NOT AS ASKED: {row['not_ok']}" if row["not_ok"] else ""), flush=True)
        readings = entry["readings"]
        print(f"   a reading: USER/GDI objects at the start {readings.get('gui_objects_at_the_start')}, at the end "
              f"{readings.get('gui_objects_at_the_end')}; native windows of the thread at the start "
              f"{len(readings.get('native_windows_at_the_start') or [])}, at the end {len(readings.get('native_windows_at_the_end') or [])}, "
              f"after the parent was destroyed {len(readings.get('native_windows_after_the_parent_was_destroyed') or [])}", flush=True)
    for line in record.get("cannot_show") or []:
        print(f"   NOT SHOWN BY THIS PROBE: {line}", flush=True)


def closing() -> int:
    """Asked by the coordinator 2026-12-05 01:21 (CHECKER-V's pass through the real window: after a run whose Stop arrived
    as the run finished, and after that window was closed, no menu of KiCad opened by a press any more; whose it is is not
    known). On each side the run window is built with a PARENT FRAME of this probe (a wx.Frame with a menu bar, found by
    the plugin's own _editor_window(); neither is ever shown), its own timer ticks through the events this probe pumps,
    and it is taken through: a run that ends by itself, a run stopped mid-way, Stop arriving as the run finishes (the
    run's files whole and its process alive - and the process already ended), a close while the run goes on (the question
    answered YES, and NO), a push seen ended, a close while the push runs - each closed by the Close button and by the X
    (WM_CLOSE). After each close: see judge_closing()."""
    if str(m.ROOT) not in sys.path:
        sys.path.insert(0, str(m.ROOT))
    from pcbx import kicad
    alone = m.CANDIDATE.resolve() == m.ROOT.resolve()
    name = "tree" if alone else m.CANDIDATE.name
    data = DATA_BASE / name
    scratch = m.WORK / name / "b604"
    data.mkdir(parents=True, exist_ok=True)
    os.environ["KICAD_API_SOCKET"] = m.NOWHERE
    record = {"made": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": m.rel(m.CANDIDATE), "sides": {}}
    sides = (("tree", m.ROOT),) if alone else (("tree", m.ROOT), ("candidate", m.CANDIDATE))
    before = {label: {name_: m.sha(root / name_)[:12] for name_ in m.WINDOW_FILES} for label, root in sides}
    board = str(next((m.WORK / stop.FIXTURE / "in").glob("*.kicad_pcb")))
    for label, root in sides:
        base = scratch / f"closing_{label}"
        if base.exists():
            shutil.rmtree(base)
        base.mkdir(parents=True)
        prepared = stop.prepare_folders(base)
        plan = closing_plan(prepared["folders"], board, int(prepared.get("run_exit_code") or 0))
        record["plan"] = {"board": m.rel(Path(board)), "cases": [dict(case, folder=m.rel(Path(case["folder"]))) for case in plan["cases"]]}
        plan_file = base / "plan.json"
        m.write(plan_file, plan)
        started = time.time()
        try:
            output = kicad.run_python(_CLOSING_WINDOW, [str(root / "pcbx" / "plugin"), str(m.ROOT), str(plan_file)], timeout=900)
            line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
            answer = json.loads(line[7:]) if line else {"error": "no result line: " + output[-900:]}
        except Exception as error:                               # noqa: BLE001
            answer = {"error": f"{type(error).__name__}: {str(error)[-1200:]}"}
        answer["files"], answer["seconds"] = before[label], round(time.time() - started, 1)
        record["sides"][label] = answer
    after = {label: {name_: m.sha(root / name_)[:12] for name_ in m.WINDOW_FILES} for label, root in sides}
    record["stood_still"] = after == before
    judge_closing(record)
    record["ok"] = bool(record["ok"] and record["stood_still"])
    m.write(data / "closing.json", record)
    say_closing(record)
    print(f"{m.stamp()} written: {m.rel(data / 'closing.json')}; the files stood still: {record['stood_still']}", flush=True)
    print(f"{m.stamp()} END OF THE CLOSING PROBE: "
          f"{'after every close nothing of the plugin is left alive' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


def judge_closing_again() -> int:
    alone = m.CANDIDATE.resolve() == m.ROOT.resolve()
    data = DATA_BASE / ("tree" if alone else m.CANDIDATE.name)
    record = m.read(data / "closing.json")
    judge_closing(record)
    record["ok"] = bool(record["ok"] and record.get("stood_still"))
    m.write(data / "closing.json", record)
    say_closing(record)
    print(f"{m.stamp()} END OF THE JUDGEMENT OF THE CLOSING PROBE: "
          f"{'after every close nothing of the plugin is left alive' if record['ok'] else 'NOT everything as asked'}", flush=True)
    return 0 if record["ok"] else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("command", choices=("wrap", "judge", "checks", "judge_checks", "seconds", "judge_seconds", "tests",
                                            "judge_tests", "closing", "judge_closing"))
    args = parser.parse_args(argv)
    m.set_candidate((m.ROOT / args.candidate) if not Path(args.candidate).is_absolute() else Path(args.candidate))
    return {"wrap": wrap, "judge": judge_again, "checks": checks, "judge_checks": judge_checks_again, "seconds": seconds,
            "judge_seconds": judge_seconds_again, "tests": tests, "judge_tests": judge_tests_again, "closing": closing,
            "judge_closing": judge_closing_again}[args.command]()


if __name__ == "__main__":
    sys.exit(main())
