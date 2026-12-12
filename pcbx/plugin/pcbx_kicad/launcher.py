"""
pcbx_kicad.launcher - starts the pcbx engine of the ES folder as a separate process and collects what it wrote.

Standard library only (no wx, no pcbnew): it runs in KiCad's Python (3.11) and in any other Python, which is how
it is tested. Nothing here opens, changes or saves a board: the engine gets the PATH of the saved board file and
writes its results into a run folder (pcbx works on a COPY, hard rule HR-OUT-01).

    home = find_home()                         # the ES folder
    job = start("check", r"C:\\...\\board.kicad_pcb")       # -> Job; returns at once
    job = start("route", board, time_limit=1200)             # check | rules | route | place | all
    job.wait()                                 # or poll job.done() from a timer
    job.exit_code, job.out, job.text()         # exit code, run folder, what to show
    job.cancel()                               # the Stop button: ends the engine and NOTES it - meaning() then says
                                               # 'stopped by you after N s - NO result: ...', text() lists what
                                               # the run folder holds (B-603)
    job.result_board()                         # the board a route / place / all run published (a COPY), or None
    job.can_push(); push = job.push()          # after `route`: the new tracks and vias into the board open in KiCad,
                                               # by a process of the ES Python (pcbx.plugin.push) - never from here
    job.wants_outline()                        # `place` / `all` stopped for a board without any outline (pcbx's exit
                                               # code 5, 'no_item'): outline_ask(board) says the least size,
                                               # outline_draw(board, width, height) has pcbx.plugin.outline draw it
                                               # into a COPY of the project - never from here -, and
                                               # start(action, answer["board"], drawn=answer) runs again on that copy

Where the ES folder is found, in this order:
    1. the environment variable PCBX_HOME
    2. the file pcbx_home.txt beside this package (written by the install command when the plugin was COPIED)
    3. the real location of this file, when the plugin folder is a link into ES\\pcbx\\plugin
"""
import datetime
import os
import subprocess
import sys

ACTIONS = {
    "check": "Check: KiCad DRC, schematic parity and the engineering checks on the saved board",
    "rules": "Rules: classify the nets, estimate currents, derive net classes and rules (written on a COPY)",
    "route": "Route: route the board on the placement it has (the result is a COPY in the run folder)",
    "place": "Place: place the parts block by block - place, route, lock (the result is a COPY)",
    "all": "All: rules, placement and routing in one run (the result is a COPY)",
}
ORDER = ("check", "rules", "route", "place", "all")          # as the button offers them
TIMED = ("route", "place", "all")                            # the commands that take --time-limit
TIME_LIMITS = ((300, "5 minutes"), (1200, "20 minutes"), (3600, "1 hour"), (None, "no limit"))
# the meaning of pcbx's exit codes (swarm/INTERFACES.md section 3)
EXIT_MEANING = {
    0: "done",
    1: "done - with open connections or failed checks (a result, not a crash): see the report",
    2: "the input cannot be used",
    3: "refused by the hard-rule gate: no result board was written (see REFUSED.md in the run folder)",
    4: "internal error of pcbx (a bug): see the log",
}
# ... but `pcbx check` writes no report: it prints its counts - they stand in the window - and writes check.json
CHECK_FAILED = ("done - with open connections or failed checks (a result, not a crash): the counts are in this window, "
                "every item in check.json in the run folder")
# ... and a 1 is pcbx's verdict only with the file pcbx writes before it ends so - check.json after a check; run.json,
# the last file a run writes (report.md just before it), after every other command. A 1 without that file is not
# pcbx's: Python's own when the engine did not start (a module missing, a broken install), or a process that was
# ended from outside. {0}: the file, {1}: 'check' or 'run' (B-604)
NO_VERDICT = ("ended with exit code 1 and left no {0}: that is no verdict of the {1} - the engine ended before it had "
              "finished; what it printed, if anything, is in this window")
# ... and a 5 is pcbx's "the board has no ONE closed outline on Edge.Cuts" (pcbx.run.EXIT_NO_OUTLINE, task B-372):
# `place` and `all` stop before they place a part and write run.json with the key `no_outline`. {0}: the engine's own
# sentence, {1}: what it found on Edge.Cuts. Said only over a run folder whose run.json holds that key (B-373)
EXIT_NO_OUTLINE = 5
NO_OUTLINE = "nothing was placed - {0}: {1}"
NO_OUTLINE_SENTENCE = "draw a closed board outline on Edge.Cuts first"      # pcbx.run.NO_OUTLINE_SENTENCE
# where the board ITSELF has no item on Edge.Cuts - pcbx's 'no_item'; a slot a part draws there is no outline -
# the window offers to draw the outline from a size (B-373)
OUTLINE_OFFER = ("This board has no outline at all. pcbx can draw one for you - a rectangle of a size you enter - into "
                 "a COPY of the project and run the same command again on that copy. Your board file is not written.")
OUTLINE_BUTTON = "Draw the outline from a size ..."
OUTLINE_INTRO = ("pcbx draws ONE rectangle on Edge.Cuts, as wide and as high as you say, into a COPY of the project and "
                 "runs the same command again on that copy. Your board file is not written.")
OUTLINE_TIMEOUT = 120                    # seconds the box waits for pcbx.plugin.outline (it reads the board once)
DONE = {"check": "done: every check passed",
        "rules": "done: classes, currents and rules are in the run folder, written on a COPY of the project",
        "route": "done: every connection is made; the routed board is a COPY in the run folder",
        "place": "done: the placed board is a COPY in the run folder",
        "all": "done: every connection is made; the placed and routed board is a COPY in the run folder"}
PUSH_MEANING = {0: "the new tracks and vias are in the open board (one Undo takes them back; press B to refill the zones)",
                2: "not pushed", 3: "KiCad's API was not reached, or KiCad stopped answering during the push",
                4: "not pushed: internal error of pcbx",
                5: "not pushed: KiCad is busy - end the tool or close the box, then press the button again"}
HOME_FILE = "pcbx_home.txt"
OUT_FOLDER_NAME = "pcbx_out"             # the same default as the command line: <project folder>/pcbx_out/<command>_<time>/
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class LauncherError(Exception):
    """pcbx cannot be started; the text says what to do."""


def is_home(folder):
    """True for a folder that holds the pcbx package and its Python environment."""
    return os.path.isfile(os.path.join(folder, "pcbx", "__main__.py")) and os.path.isfile(engine_python(folder))


def engine_python(home):
    """The Python of the ES environment: ES\\.venv\\Scripts\\python.exe (bin/python elsewhere)."""
    if os.name == "nt":
        return os.path.join(home, ".venv", "Scripts", "python.exe")
    return os.path.join(home, ".venv", "bin", "python")


def find_home(package_dir=None):
    """The ES folder. Raises LauncherError with the places that were tried."""
    package_dir = package_dir or os.path.dirname(os.path.abspath(__file__))
    tried = []
    env = os.environ.get("PCBX_HOME")
    if env:
        tried.append("PCBX_HOME=" + env)
        if is_home(env):
            return os.path.abspath(env)
    note = os.path.join(package_dir, HOME_FILE)
    if os.path.isfile(note):
        with open(note, "r", encoding="utf-8") as handle:
            written = handle.read().strip().strip('"')
        tried.append(HOME_FILE + " -> " + written)
        if written and is_home(written):
            return os.path.abspath(written)
    # a linked plugin: this file really lies in ES/pcbx/plugin/pcbx_kicad, three folders below ES
    real = os.path.dirname(os.path.realpath(os.path.join(package_dir, "launcher.py")))
    linked = os.path.dirname(os.path.dirname(os.path.dirname(real)))
    tried.append(linked)
    if is_home(linked):
        return linked
    raise LauncherError("the pcbx folder (ES) was not found. Set the environment variable PCBX_HOME to it, or write "
                        "its path into " + note + ". Tried: " + "; ".join(tried))


def default_out(board_path, action, now=None):
    """<project folder>/pcbx_out/<action>_<yyyymmdd_hhmmss>/ - where the command line puts a run by default."""
    now = now or datetime.datetime.now()
    base = os.path.join(os.path.dirname(os.path.abspath(board_path)), OUT_FOLDER_NAME,
                        action + "_" + now.strftime("%Y%m%d_%H%M%S"))
    path, count = base, 1
    while os.path.exists(path) or os.path.exists(path + ".log"):
        count += 1
        path = base + "_" + str(count)
    return path


def command(home, action, board_path, out, time_limit=None):
    """The command line of one run - exactly what a user would type in a terminal in the ES folder.
    `time_limit` (seconds) is passed as --time-limit to the commands that take it (route, place, all)."""
    if action not in ACTIONS:
        raise LauncherError("unknown action " + repr(action) + "; known: " + ", ".join(sorted(ACTIONS)))
    argv = [engine_python(home), "-m", "pcbx", action, os.path.abspath(board_path), "--out", os.path.abspath(out)]
    if time_limit and action in TIMED:
        argv += ["--time-limit", str(int(time_limit))]
    return argv


def push_command(home, out, dry_run=False):
    """The command that puts the new tracks and vias of a finished route run into the board open in KiCad - a
    process of the ES Python again (the module pcbx.plugin.push talks to KiCad; this package never does)."""
    argv = [engine_python(home), "-m", "pcbx.plugin.push", os.path.abspath(out)]
    return argv + ["--dry-run"] if dry_run else argv


def outline_command(home, board_path, width=None, height=None, out=None):
    """The command that draws the board outline from a size into a COPY of the project - a process of the ES Python
    again (pcbx.plugin.outline; this package never writes a board). Without a size: the question the box asks first
    (--ask). The size goes as the user typed it: pcbx.plugin.outline reads it and says what is wrong with it."""
    argv = [engine_python(home), "-m", "pcbx.plugin.outline", os.path.abspath(board_path)]
    if width is None and height is None:
        return argv + ["--ask"]
    argv += ["--width=" + str(width), "--height=" + str(height)]
    return argv + ["--out=" + os.path.abspath(out)] if out else argv


def report_label(path):
    """What the button says that opens the file Job.report_path() names: 'Open check.json' when that is the file -
    `pcbx check` writes no report - and 'Open the report' for a report (report.md, rules_report.md, REFUSED.md) and
    while there is no file."""
    if path and os.path.basename(path).lower() == "check.json":
        return "Open check.json"
    return "Open the report"


def file_stamp(path):
    """(the time of the last write in ns, the size) of a file, None when it is not there - by it a file is known to be
    still the one that lay there before."""
    try:
        status = os.stat(path)
    except OSError:
        return None
    return (status.st_mtime_ns, status.st_size)


def without_document(text):
    """(what pcbx printed for a reader, its document or None). pcbx v2 ends what it prints on stdout with ONE line of
    JSON - `{"ok": ..., "command": ...}`, the result for a program (pcbx.envelope, task C-604) - and the log of a run
    holds stdout and stderr together: that line is taken out of what a window shows."""
    import json
    lines = text.splitlines(True)
    for index in range(len(lines) - 1, -1, -1):
        line = lines[index].strip()
        if not (line.startswith('{"ok": ') and line.endswith("}")):
            continue
        try:
            document = json.loads(line)
        except ValueError:
            continue
        if isinstance(document, dict) and "command" in document and "exit_code" in document:
            return "".join(lines[:index] + lines[index + 1:]), document
    return text, None


class Job:
    """One run of the engine in its own process."""

    def __init__(self, action, board_path, home, out, process, log_path, argv, held_before=None, time_limit=None,
                 drawn=None):
        self.action, self.board_path, self.home, self.out = action, board_path, home, out
        self.time_limit = time_limit         # the seconds the run was given (--time-limit; None: none): the run that
                                             # follows a drawn outline gets the same (B-373)
        self.drawn = drawn                   # the answer of outline_draw() when this run was started on the COPY that
                                             # got its outline drawn (B-373), else None
        self.process, self.log_path, self.argv = process, log_path, argv
        self.started = datetime.datetime.now()
        self.ended = None                    # the moment this Job first saw that the engine had ended: `seconds` stops
                                             # there - a run's time is its own, however long its window stays open (B-604)
        self.stopped_after = None            # seconds after which cancel() ended a run that had not ended (B-603)
        self.held_before = held_before       # file_stamp() of a run.json that lay in the run folder BEFORE this run was
                                             # started - a former run's (start() notes it; None: there was none)

    def done(self):
        return self.exit_code is not None

    def wait(self, timeout=None):
        self.process.wait(timeout)
        return self.exit_code

    def cancel(self):
        """End the engine and what it started (KiCad jobs of the engine are child processes) - and NOTE that the user
        ended it (B-603): the exit code of a process that is ended from outside is no verdict - on Windows it is 1,
        which reads 'done - with open connections or failed checks' for a run that ended by itself. A run that has
        ended already is left as it is."""
        if self.done():
            return
        if self.stopped_after is None:
            self.stopped_after = self.seconds
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"], capture_output=True,
                           creationflags=NO_WINDOW)
        else:
            self.process.kill()

    @property
    def exit_code(self):
        code = self.process.poll()
        if code is not None and self.ended is None:
            self.ended = datetime.datetime.now()             # the first look that finds the engine ended notes when
        return code

    @property
    def seconds(self):
        """From the start of the engine until now - and, once it has ended, until its end: the run's own time, the same
        however late and however often it is asked (B-604: the window builds its text again after a push, and the
        summary's first line then read 434 s for a run of 16 s)."""
        end = self.ended if self.exit_code is not None else datetime.datetime.now()
        return (end - self.started).total_seconds()

    def log(self, tail=4000):
        """What the engine printed for a reader (stdout and stderr), the last `tail` characters - without the ONE line
        of JSON pcbx v2 ends its stdout with (task C-604: `without_document`)."""
        try:
            with open(self.log_path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            return ""
        text = without_document(text)[0]
        return text[-tail:] if tail else text

    def meaning(self):
        code = self.exit_code
        if code is None:
            return "running"
        if self.stopped_after is not None:
            return self.stopped_meaning()
        return self._verdict(code)

    def _verdict(self, code):
        """What an exit code of pcbx means for this command. A 1 is called a verdict - 'done - with open connections
        or failed checks (a result, not a crash)' - only when the file pcbx writes before it ends with 1 is in the run
        folder (NO_VERDICT above says which file, and what a 1 without it is)."""
        if code == 0:
            return DONE.get(self.action, EXIT_MEANING[0])
        if code == 1:
            wrote = "check.json" if self.action == "check" else "run.json"
            if not os.path.isfile(os.path.join(self.out, wrote)):
                return NO_VERDICT.format(wrote, "check" if self.action == "check" else "run")
            if self.action == "check":
                return CHECK_FAILED
        if code == EXIT_NO_OUTLINE:                          # pcbx's own 5 comes with run.json's `no_outline` (B-373)
            found = self.record().get("no_outline")
            if isinstance(found, dict):
                return NO_OUTLINE.format(found.get("message") or NO_OUTLINE_SENTENCE,
                                         found.get("detail") or "see the report")
        return EXIT_MEANING.get(code, "ended with exit code " + str(code))

    def left(self, limit=12):
        """The names at the top of the run folder (a folder with '/'), without the marker file .pcbx_run."""
        try:
            names = sorted(name + ("/" if os.path.isdir(os.path.join(self.out, name)) else "")
                           for name in os.listdir(self.out) if name != ".pcbx_run")
        except OSError:
            return []
        return names[:limit] + (["..."] if len(names) > limit else [])

    def boards_left(self):
        """The board files at the top of the run folder. The engine writes one board there - its result, in the run's
        last seconds (pcbx.run.Run._publish); every other board of a run lies under work/."""
        try:
            return sorted(name for name in os.listdir(self.out)
                          if name.endswith(".kicad_pcb") and os.path.isfile(os.path.join(self.out, name)))
        except OSError:
            return []

    def stopped_with(self):
        """What a run the user stopped left behind, read from the run folder itself (B-603):
          'whole'  run.json is there, and the result board it names (when it names one). The engine writes run.json
                   as its LAST file (pcbx.run.Run.finish): the run had finished its work before the stop reached it.
          'lost'   run.json names a result board that is not in the run folder.
          'cut'    no run.json, but a board file at the top of the run folder: finish() copies the result board there
                   and only then draws after.png and writes the report and run.json - the stop fell into those last
                   seconds. Nothing says what the file is, and it may be cut off in the middle.
          'none'   no run.json and no board: what the stages had written and the engine's scratch under work/
                   (measured: `route` stopped after 3 s and after 8 s).
          'old'    run.json is the very file that lay in the run folder BEFORE this run was started (start() noted
                   its stamp): a former run's files - the stop came before the engine had cleared the folder. Only
                   start(out=...) can name a folder that holds a run; the button always takes a new one."""
        if self.held_before is not None and file_stamp(os.path.join(self.out, "run.json")) == self.held_before:
            return "old"
        record = self.record()
        if record:
            return "whole" if not record.get("result") or self.result_board() is not None else "lost"
        return "cut" if self.boards_left() else "none"

    def stopped_meaning(self):
        """The verdict of a run the user stopped, one line: stopped, a result or NONE, and whether anything can be
        put into the open board - can_push() reads the same run folder. What the folder holds: stopped_notes()."""
        lead = "stopped by you after " + ("%.0f" % self.stopped_after) + " s"
        state = self.stopped_with()
        if state == "whole":
            return (lead + " - but the run had already finished, its result is whole: "
                    + self._verdict(self.record().get("exit_code")))
        no_push = "nothing can be put into the open board"
        if state == "old":
            return lead + " - NO result: the run folder still holds a former run's files; " + no_push
        if state == "lost":
            return lead + " - NO result: run.json names a result board that is not in the run folder; " + no_push
        if state == "cut":
            return (lead + " - NO result: the board file in the run folder has no run.json and may be cut off - do not "
                    "use it; " + no_push)
        return lead + " - NO result: the run folder holds only what the run wrote until then; " + no_push

    def stopped_notes(self):
        """The lines under the verdict of a stopped run: what the run folder holds, said from the folder itself."""
        notes = ["the engine's process was ended: its exit code " + str(self.exit_code) + " is no verdict"]
        state = self.stopped_with()
        if state == "whole":
            return notes + ["run.json - the last file a run writes - is in the run folder: the run had finished its "
                            "work before the stop reached it; what it wrote is used as after any run"]
        names = self.left()
        if state == "old":
            return notes + ["run.json in the run folder lay there before this run was started: it and the files beside "
                            "it are a former run's - this run was ended before it had cleared the folder",
                            "the run folder holds: " + ", ".join(names) + " - a former run's files, none of them this "
                            "run's",
                            "nothing can be put into the open board (the button stays grey); for a result run "
                            "pcbx again"]
        if state == "lost":
            notes.append("run.json names " + str(self.record().get("result")) + " as the result board, and that file "
                         "is not in the run folder")
        else:
            notes.append("run.json - the last file a run writes - is missing: the run was ended before it finished, "
                         "and Stop does not write the best state the run had reached")
        notes.append("the run folder holds: " + (", ".join(names) + " - what the run wrote until then, none of it a "
                                                 "result" if names else "nothing"))
        if state == "cut":
            notes.append(", ".join(self.boards_left()) + ": a board file without the report and run.json that would "
                         "say what it is (a run copies its result board there in its last seconds) - it may be cut "
                         "off: do not use it")
        notes.append("nothing can be put into the open board (the button stays grey); for a result run pcbx again")
        return notes

    def record(self):
        """run.json of the run as a dict ({} while there is none)."""
        import json
        try:
            with open(os.path.join(self.out, "run.json"), "r", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return {}

    def result_board(self):
        """The board the run published (a COPY in the run folder), or None."""
        name = self.record().get("result")
        path = os.path.join(self.out, name) if name else None
        return path if path and os.path.isfile(path) else None

    def can_push(self):
        """May the button offer to put the new copper into the open board? Only after a route run that published a
        result and moved no part (footprints are never changed through KiCad's live API, HR-TOOL-03); the push
        itself checks the rest and says why when it refuses."""
        record = self.record()
        # after a stop the process's exit code is no verdict: the run's own, from run.json, counts - so the push is
        # offered after a stopped run only when its whole result with its files is there (B-603)
        if self.stopped_after is not None and self.stopped_with() != "whole":
            return False
        code = record.get("exit_code") if self.stopped_after is not None else self.exit_code
        return (self.done() and self.action == "route" and code in (0, 1) and self.result_board() is not None
                and not record.get("moved_parts"))

    def no_outline(self):
        """What a run that stopped for the board's outline found: run.json's `no_outline`, which pcbx writes with its
        exit code 5 (pcbx.run.EXIT_NO_OUTLINE, task B-372) - {'message', 'found', 'detail', ...}; None for every other
        run. The run's own exit code counts: after a stop by the user the one in run.json (B-603)."""
        record = self.record()
        code = record.get("exit_code") if self.stopped_after is not None else self.exit_code
        found = record.get("no_outline")
        return found if code == EXIT_NO_OUTLINE and isinstance(found, dict) else None

    def wants_outline(self):
        """May the window offer to draw the outline from a size (B-373)? Only where the run stopped because the board
        ITSELF has no item on Edge.Cuts (pcbx's 'no_item'; a slot a part draws there is no outline) - an outline that
        is open, several loops or a line without area are the user's drawing, to mend in KiCad - and never for a run
        that was itself started on a drawn outline: that one cannot stop for it a second time."""
        found = self.no_outline() if self.done() else None
        return bool(found) and found.get("found") == "no_item" and not self.drawn

    def push(self, dry_run=False):
        """Start the push as a process of its own -> PushJob (poll done(), then exit_code and text())."""
        argv = push_command(self.home, self.out, dry_run)
        log_path = self.out + ".push.log"
        environment = dict(os.environ)
        for name in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP"):
            environment.pop(name, None)
        environment["PYTHONIOENCODING"] = "utf-8"
        with open(log_path, "w", encoding="utf-8") as log:
            process = subprocess.Popen(argv, cwd=self.home, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                       env=environment, creationflags=NO_WINDOW)
        return PushJob(process, log_path, argv)

    def report_path(self):
        """The file a person should read first, or None."""
        names = {"rules": ("rules_report.md", "report.md"), "check": ("report.md", "check.json")}.get(
            self.action, ("report.md", "REFUSED.md"))
        for name in names:
            path = os.path.join(self.out, name)
            if os.path.isfile(path):
                return path
        return None

    def text(self, limit=20000):
        """The text for the result window: the verdict, where the files are, the engine's own summary and the
        beginning of the report."""
        if self.stopped_after is not None:               # a stopped run: the verdict, then what the run folder holds
            head = ["pcbx " + self.action + ": " + self.meaning()] + self.stopped_notes()
        else:
            head = ["pcbx " + self.action + ": " + self.meaning() + "  (exit code " + str(self.exit_code) + ", "
                    + ("%.0f" % self.seconds) + " s)"]
        boards = ["board (saved file): " + self.board_path]
        if self.drawn:                                   # the run was made on the COPY that got its outline (B-373)
            boards = outline_lines(self.drawn, self.board_path)
        lines = head + boards + ["run folder: " + self.out,
                                 "command: " + " ".join(self.argv), ""]
        # after a stop a result board and a report are shown only when they are this run's whole result
        whole = self.stopped_after is None or self.stopped_with() == "whole"
        result = self.result_board() if whole else None
        if result:
            lines.insert(len(head) + len(boards) + 1, "result board (a COPY - your board file is unchanged): " + result)
        printed = self.log(6000).strip()
        if printed:
            lines += ["--- what pcbx printed ---", printed, ""]
        report = self.report_path() if whole else None
        if report and not report.endswith(".json"):
            try:
                with open(report, "r", encoding="utf-8", errors="replace") as handle:
                    body = handle.read(limit)
                lines += ["--- " + os.path.basename(report) + " ---", body]
                if len(body) >= limit:
                    lines.append("... (the report goes on: " + report + ")")
            except OSError:
                pass
        return "\n".join(lines)


class PushJob:
    """The process that puts the new tracks and vias of a run into the open board (pcbx.plugin.push)."""

    def __init__(self, process, log_path, argv):
        self.process, self.log_path, self.argv = process, log_path, argv

    def done(self):
        return self.process.poll() is not None

    def wait(self, timeout=None):
        self.process.wait(timeout)
        return self.exit_code

    @property
    def exit_code(self):
        return self.process.poll()

    def text(self):
        """What the push said (its last line is the answer), with the meaning of its exit code."""
        try:
            with open(self.log_path, "r", encoding="utf-8", errors="replace") as handle:
                said = handle.read().strip()
        except OSError:
            said = ""
        code = self.exit_code
        meaning = PUSH_MEANING.get(code, "ended with exit code " + str(code))
        return (said + "\n" if said else "") + "(" + meaning + ")"


def _number(value):
    """A length as it is said: at most three decimals, no trailing zeros ('?' for what is no number)."""
    try:
        return ("%.3f" % float(value)).rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return "?"


def outline_lines(drawn, board_path):
    """The two lines that stand for 'board (saved file): ...' in the text of a run that was made on the COPY that got
    its outline drawn: which copy, which size - and that the user's own board file is not written."""
    size = _number(drawn.get("width_mm")) + " x " + _number(drawn.get("height_mm")) + " mm"
    return ["board (a COPY of your project with the outline " + size + " drawn by pcbx): " + board_path,
            "your own board file (not written - it has no outline still): " + str(drawn.get("source"))]


def outline_answer(argv, home, timeout=OUTLINE_TIMEOUT):
    """Run a command of pcbx.plugin.outline to its end -> its answer: the JSON object of the last line it printed,
    with 'exit_code' and 'printed' added. Whatever goes wrong comes back as an answer that says so - 'drawn' False,
    'can_draw' False, 'refused': the sentence - for the box to show; nothing is raised. No window; KiCad's own Python
    is kept out of the engine's environment, as in start()."""
    import json
    environment = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP"):
        environment.pop(name, None)
    environment["PYTHONIOENCODING"] = "utf-8"
    failed = {"drawn": False, "can_draw": False, "exit_code": None, "printed": ""}
    try:
        done = subprocess.run(argv, cwd=home, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, env=environment, creationflags=NO_WINDOW, timeout=timeout)
    except subprocess.TimeoutExpired:
        return dict(failed, refused="pcbx did not answer within " + str(timeout) + " s: nothing was drawn")
    except OSError as error:
        return dict(failed, refused="pcbx could not be started: " + str(error))
    printed = done.stdout.decode("utf-8", errors="replace")
    lines = [line for line in printed.splitlines() if line.strip()]
    answer = None
    if lines:
        try:
            answer = json.loads(lines[-1])
        except ValueError:
            answer = None
    if not isinstance(answer, dict):
        answer = dict(failed, refused="pcbx gave no answer (exit code " + str(done.returncode) + "): "
                      + (lines[-1] if lines else "it printed nothing"))
    answer["exit_code"], answer["printed"] = done.returncode, printed
    return answer


def outline_ask(board_path, home=None, timeout=OUTLINE_TIMEOUT):
    """What the box says before a size is entered -> {'can_draw', 'why_not', 'bound', 'where', 'parts', 'least', ...}:
    may an outline be drawn, the least size the parts can stand on and where it comes from, where the rectangle will
    lie (pcbx.plugin.outline --ask). Nothing is written."""
    home = home or find_home()
    return outline_answer(outline_command(home, board_path), home, timeout)


def outline_draw(board_path, width, height, home=None, out=None, timeout=OUTLINE_TIMEOUT):
    """Have pcbx.plugin.outline draw the outline `width` x `height` - in mm, as the user typed them - into a COPY of
    the project -> its answer: 'drawn' True with 'board' (the copy's board file), or 'drawn' False with 'refused'
    (the sentence: no positive number, smaller than the parts can stand on, ...). The board file itself is never
    written - not from here and not there."""
    if not str(width).strip() or not str(height).strip():
        return {"drawn": False, "exit_code": None, "printed": "",
                "refused": "enter a width and a height in mm, e.g. 80 and 50"}
    home = home or find_home()
    return outline_answer(outline_command(home, board_path, width, height, out), home, timeout)


def start(action, board_path, home=None, out=None, time_limit=None, drawn=None):
    """Start `python -m pcbx <action> <board> --out <out>` with the Python of the ES folder. Returns a Job at once.
    The board must be a saved .kicad_pcb file; nothing is done to it here. `drawn`: the answer of outline_draw() when
    `board_path` is the COPY that got its outline drawn - the Job keeps it and its text says so (B-373)."""
    if not board_path or not os.path.isfile(board_path):
        raise LauncherError("the board has no file yet: save it first (pcbx works on the saved file)")
    home = home or find_home()
    python = engine_python(home)
    if not os.path.isfile(python):
        raise LauncherError("the Python environment of pcbx is missing: " + python + " (run setup_env.bat in " + home + ")")
    out = out or default_out(board_path, action)
    argv = command(home, action, board_path, out, time_limit)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    log_path = os.path.abspath(out) + ".log"
    environment = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP"):      # KiCad's own Python must not leak into the engine
        environment.pop(name, None)
    environment["PYTHONIOENCODING"] = "utf-8"
    held_before = file_stamp(os.path.join(os.path.abspath(out), "run.json"))      # a former run's, if `out` held one
    with open(log_path, "w", encoding="utf-8") as log:
        process = subprocess.Popen(argv, cwd=home, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                   env=environment, creationflags=NO_WINDOW)
    return Job(action, os.path.abspath(board_path), home, os.path.abspath(out), process, log_path, argv, held_before,
               time_limit=time_limit, drawn=drawn)


def run(action, board_path, home=None, out=None, timeout=None, time_limit=None):
    """start() and wait: for tests and scripts. -> Job"""
    job = start(action, board_path, home=home, out=out, time_limit=time_limit)
    try:
        job.wait(timeout)
    except subprocess.TimeoutExpired:
        job.cancel()
        raise
    return job


if __name__ == "__main__":                    # python launcher.py check board.kicad_pcb [out]
    arguments = sys.argv[1:]
    finished = run(arguments[0], arguments[1], out=arguments[2] if len(arguments) > 2 else None)
    print(finished.text())
    sys.exit(finished.exit_code)
