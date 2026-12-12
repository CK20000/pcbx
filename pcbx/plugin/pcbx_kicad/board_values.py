"""
pcbx_kicad.board_values - the values of a board as the plugin's dialog shows them (task C-602, F6-2).

The dialog fills nothing in by itself. It asks the engine - `python -m pcbx params <the saved board> --short --krt`,
a process of the ES Python like every run of the plugin - and shows what its ONE document says: every value pcbx
calculated for this board with its reason, pcbx's own numbers, and what stands in pcbx for each option of
KiCadRoutingTools' dialog. An edit is `--set KEY VALUE` and "Reset to calculated" is `--reset KEY`: the engine takes
the value (it is then one line of <stem>.pcbx.yaml beside the project, and every run honours it) or says why not.

    answer = board_values.read(board_path)               an Answer; nothing is written
    answer.ok, answer.said                               False and the sentence where pcbx could not answer
    answer.rows(BOARD | OWN | KRT, text="", only_owner=False)       the rows of a page, as the list shows them
    answer.detail(row)                                   the lines under the list: the reason and how it came about
    board_values.change(board_path, row, "0.8") -> Answer      the list as it is now - or ok False and why not
    board_values.reset(board_path, row) -> Answer

On a large board pcbx works for a while before it can answer (it classifies the nets and derives the rules, as a run
does). The dialog therefore does not wait inside KiCad: `asking = board_values.start_read(board_path)` (and
`start_change`, `start_reset`) give an Asking - the process - at once; `asking.done()` says whether it has ended,
`asking.answer()` is its Answer (asked before the end it waits). The three calls above are these, waited for.

A ROW of the page BOARD is one value of the board: {"group", "what", "scope", "value", "unit", "origin", "reason",
"editable", "key", "owner", "calculated", "records"}. `key` is the entry the owner's file gets (`route.track_width@net=+5V`).
A net whose track width is the same on every layer is ONE row (the edit then holds for the net on every layer, as
pcbx.params reads such an entry); where the layers differ there is a row for each. `editable`: the registry takes an
owner's value for it under `parameters:` - or the value is a net's current or a manufacturing minimum, whose line the
engine writes into v1's own section (`currents:`, `manufacturing:`; task C-605: `in_a_section_of_v1`). The others
say where their value comes from (`owner_in`): they follow other values and are not set.

No wx and no pcbnew here: this module is tested without KiCad.
"""
import os
import subprocess
import tempfile
import time

from . import launcher

BOARD, OWN, KRT = "board", "own", "krt"
OWN_PREFIXES = ("pref.", "recovery.", "hard.", "code.")          # what holds for every board (pcbx.params.known, .constants)
PER_LAYER = ("route.track_width", "route.stub_width")            # one row per net where every layer has the same value
TIMEOUT = 300                                                    # seconds the dialog waits for `pcbx params`
FOLLOWERS = (" - the net's width, its via count, its stubs and necks follow the current and say whose it is")
ORIGIN_SAID = {"calculated": "calculated", "standard": "a standard / the notes", "fab": "the manufacturer's minimum",
               "stackup": "the board's stack-up", "project": "the project's own rules", "owner": "YOURS",
               "assumed": "assumed by pcbx"}
EVERY_LAYER = "every layer"
# the order of the page BOARD: what every router's dialog asks first, then what follows from it, then the minima; a key
# that is not named here (the values of pcbx v2's own packages) comes behind them, by its name
FIRST = ("route.track_width", "route.clearance", "route.via_diameter", "route.via_drill", "route.via_count", "route.via",
         "rules.current", "rules.temperature_rise", "route.stub_width", "route.neck_width", "route.neck_length",
         "route.layers", "route.via_budget", "route.pair_width", "route.pair_gap", "route.pair_impedance")


def shown(value):
    """A value as the list shows it: a number without trailing zeros, yes / no, a list with commas."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return ("%.4f" % value).rstrip("0").rstrip(".") if abs(value) >= 1e-4 or value == 0 else ("%.3g" % value)
    if isinstance(value, (list, tuple)):
        return ", ".join(shown(entry) for entry in value)
    if isinstance(value, dict):
        return ", ".join(str(name) + " " + shown(entry) for name, entry in value.items())
    return "" if value is None else str(value)


def in_a_section_of_v1(key):
    """Is `key` a value whose owner's word stands in one of v1's own sections of the user file and is SET THROUGH THE
    ENGINE all the same (task C-605): the current of a net (`currents:`), a manufacturing minimum (`manufacturing:`)?
    `pcbx params --set rules.current@net=+5V 2.5` / `--set fab.track 0.15` write that one line."""
    return key == "rules.current" or key.startswith("fab.")


def typed(text):
    """What the user typed as the engine gets it: the text, trimmed, with a decimal comma read as a point."""
    text = str(text).strip()
    if text.count(",") == 1 and text.replace(",", "").replace("-", "").replace(".", "").isdigit() and "." not in text:
        text = text.replace(",", ".")
    return text


def scope_said(scope, without=()):
    """A scope as the list shows it: 'net +5V, layer F.Cu'."""
    return ", ".join(str(word) + " " + str(scope[word]) for word in sorted(scope) if scope[word] is not None and word not in without)


def scope_text(scope):
    """A scope as pcbx.params names it: 'layer=F.Cu,net=+5V' (the words sorted, those without a value left out)."""
    return ",".join(str(word) + "=" + str(scope[word]) for word in sorted(scope or {}) if scope[word] is not None)


def owner_key(key, scope):
    """The entry of `parameters:` for a value: key@word=value,word=value (the words sorted) - pcbx.params.owner_key."""
    words = [word for word in sorted(scope) if scope[word] is not None]
    return key if not words else key + "@" + ",".join(str(word) + "=" + str(scope[word]) for word in words)


class Answer(object):
    """What `pcbx params` said for a board (see the module text)."""

    def __init__(self, document=None, said="", exit_code=None, printed=""):
        self.document = document if isinstance(document, dict) else None
        self.exit_code, self.printed = exit_code, printed
        result = self.document.get("result") if self.document else None
        self.result = result if isinstance(result, dict) else {}
        errors = (self.document or {}).get("errors") or []
        self.ok = bool(self.document) and bool(self.result) and not [e for e in errors if e.get("code") in ("input", "usage", "bug")]
        self.said = said or ("; ".join(str(e.get("message")) for e in errors) if errors else "")
        self.warnings = list((self.document or {}).get("warnings") or [])
        self.declared = dict((entry["key"], entry) for entry in self.result.get("declared") or [])
        self.records = list(self.result.get("parameters") or [])
        self.changed = list(self.result.get("changed") or [])
        self.entry_of = {}                                  # "key(scope)" -> the line of `parameters:` that gave the value
        for entry, gave in ((self.result.get("owner") or {}).get("entries") or {}).items():
            for name in gave:
                self.entry_of[name] = entry

    # ------------------------------------------------------------------------------------------- the rows
    def _row(self, records, scope, key):
        first = records[0]
        declaration = self.declared.get(first["key"], {})
        place = declaration.get("owner_in") or "parameters:"
        # the line of the owner's file behind an owner's value: it may hold for more than this row (`route.clearance`
        # without a net is every net's) - "Reset to calculated" takes THAT line out
        entry = self.entry_of.get(first["key"] + "(" + scope_text(first.get("scope")) + ")") or key
        return {"entry": entry, "wider": entry != key,
                "group": first.get("group") or "", "what": first.get("what") or first["key"], "scope": scope_said(scope),
                "value": shown(first.get("value")), "unit": first.get("unit") or "", "origin": first.get("origin") or "",
                "reason": first.get("reason") or "", "editable": place == "parameters:" or in_a_section_of_v1(first["key"]),
                "place": place, "key": key,
                "owner": first.get("origin") == "owner",          # also a word that stands in `currents:` / `manufacturing:`
                "calculated": shown(first.get("calculated")) if first.get("calculated") is not None else "",
                "raw": first.get("value"), "records": records}

    def rows(self, view=BOARD, text="", only_owner=False):
        """The rows of a page (see the module text), in the order of the document; `text` narrows them to the rows that
        hold it in their name, scope, value or reason; `only_owner`: the values the owner has set."""
        if view == KRT:
            found = [dict(row, pcbx=", ".join(entry["key"] + ("" if entry.get("declared") else " (not in this build)")
                                              for entry in row.get("counterpart") or []) or "-",
                          default_said=shown((row.get("default") or {}).get("value")) or "-")
                     for row in self.result.get("krt") or []]
            return [row for row in found if _holds(row, text, ("tab", "option", "flag", "pcbx", "says"))]
        own = view == OWN
        rows, merged = [], {}
        rank = dict((key, index) for index, key in enumerate(FIRST))
        records = self.records if own else sorted(self.records, key=lambda record: rank.get(record["key"], len(FIRST)))
        for record in records:                                        # (the sort is stable: the document's order within a key)
            if record["key"].startswith(OWN_PREFIXES) != own:
                continue
            scope = record.get("scope") or {}
            if record["key"] in PER_LAYER and scope.get("layer") is not None:
                name = (record["key"], scope.get("net"))
                if name not in merged:
                    merged[name] = len(rows)
                    rows.append([record])
                else:
                    rows[merged[name]].append(record)
                continue
            rows.append([record])
        found = []
        for records in rows:
            first = records[0]
            scope = dict(first.get("scope") or {})
            same = len(records) > 1 and all((one.get("value"), one.get("origin")) == (first.get("value"), first.get("origin")) for one in records)
            if len(records) > 1 and not same:                         # the layers differ: a row for each
                for record in records:
                    found.append(self._row([record], record["scope"], owner_key(record["key"], record["scope"])))
                continue
            if len(records) > 1:
                scope["layer"] = None
                row = self._row(records, scope, owner_key(first["key"], scope))
                row["scope"] = (row["scope"] + ", " if row["scope"] else "") + EVERY_LAYER
                found.append(row)
            else:
                found.append(self._row(records, scope, owner_key(first["key"], scope)))
        return [row for row in found if (row["owner"] or not only_owner) and _holds(row, text, ("what", "scope", "value", "reason", "key", "group"))]

    def detail(self, row):
        """The lines under the list for one row: what it is, the value with its origin, the reason, and - for an owner's
        value - what pcbx had calculated; where the value cannot be edited here, where its word stands."""
        if "option" in row:                                           # a row of the table of KiCadRoutingTools' options
            lines = [row["tab"] + ": " + row["option"] + ("   (" + row["flag"] + ")" if row.get("flag") else ""),
                     "its default there: " + (row.get("default_said") or "-"), "in pcbx: " + row["pcbx"], row.get("says") or ""]
            for entry in row.get("counterpart") or []:
                if "value" in entry:
                    lines.append(entry["key"] + " = " + shown(entry["value"]) + (" " + entry["unit"] if entry.get("unit") else "")
                                 + "   - " + str(entry.get("reason") or ""))
                elif entry.get("note"):
                    lines.append(entry["key"] + ": " + entry["note"])
            return lines
        lines = [row["what"] + (" - " + row["scope"] if row["scope"] else ""),
                 row["value"] + (" " + row["unit"] if row["unit"] else "") + "   (" + ORIGIN_SAID.get(row["origin"], row["origin"]) + ")",
                 row["reason"]]
        if row["owner"] and row["calculated"]:
            lines.append("pcbx had calculated " + row["calculated"] + (" " + row["unit"] if row["unit"] else "")
                         + " - 'Reset to calculated' takes your value out again")
        if row["owner"] and row.get("wider"):
            lines.append("your value stands in the line `" + row["entry"] + "` of the user file, which holds for more than this "
                         "row: 'Reset to calculated' takes it out for all of them; 'Set my value' gives this row a line of its own")
        if not row["editable"]:
            lines.append("not edited here: its value is " + row["place"])
        elif row["place"] != "parameters:":
            lines.append("your value for it stands in " + row["place"] + ": 'Set my value' writes that line, 'Reset to "
                         "calculated' takes it out again" + (FOLLOWERS if row["key"].startswith("rules.current") else ""))
        return lines

    def counts(self):
        """(values of the board, of them the owner's) - for the line above the list."""
        board = [row for row in self.rows(BOARD)]
        return len(board), len([row for row in board if row["owner"]])


def _holds(row, text, names):
    text = str(text or "").strip().lower()
    return not text or any(text in str(row.get(name) or "").lower() for name in names)


# --------------------------------------------------------------------------------------------- asking the engine
def command(home, board_path, set_values=(), reset_keys=()):
    """The command line of `pcbx params` for the dialog."""
    argv = [launcher.engine_python(home), "-m", "pcbx", "params", board_path, "--short", "--krt"]
    for key, value in set_values:
        argv += ["--set", key, value]
    for key in reset_keys:
        argv += ["--reset", key]
    return argv


class Asking(object):
    """`pcbx params ...` as a process that is running or has ended. Nothing is raised: an engine that cannot be started,
    gives no document or takes too long is an Answer with ok False and the sentence in `said`. No window; KiCad's own
    Python is kept out of the engine's environment, as in launcher.start(). What the engine prints goes to two files
    of the system's temporary folder (a list of two thousand values does not fit a pipe that nobody reads) and they
    are removed when the answer is read."""

    def __init__(self, argv=None, home=None, timeout=TIMEOUT, said=""):
        self.argv, self.home, self.timeout = list(argv or []), home, timeout
        self.started = time.time()
        self.process, self.files, self._answer = None, [], Answer(said=said) if said else None
        if self._answer is not None:
            return
        environment = dict(os.environ)
        for name in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP"):
            environment.pop(name, None)
        environment["PYTHONIOENCODING"] = "utf-8"
        try:
            for suffix in (".out.txt", ".err.txt"):
                handle, path = tempfile.mkstemp(prefix="pcbx_params_", suffix=suffix)
                self.files.append((os.fdopen(handle, "wb"), path))
            self.process = subprocess.Popen(self.argv, cwd=home, stdin=subprocess.DEVNULL, stdout=self.files[0][0],
                                            stderr=self.files[1][0], env=environment, creationflags=launcher.NO_WINDOW)
        except OSError as error:
            self._answer = Answer(said="pcbx could not be started: " + str(error))
            self._tidy()

    def seconds(self):
        return time.time() - self.started

    def done(self):
        """Has it ended (or will it never: not started, over its time)?"""
        if self._answer is not None or self.process is None:
            return True
        if self.process.poll() is not None:
            return True
        if self.seconds() > self.timeout:
            self._stop("pcbx did not answer within " + str(self.timeout) + " s")
            return True
        return False

    def answer(self):
        """The Answer; waits for the end where the process still runs (at most its time)."""
        if self._answer is not None:
            return self._answer
        try:
            self.process.wait(max(0.0, self.timeout - self.seconds()))
        except subprocess.TimeoutExpired:
            self._stop("pcbx did not answer within " + str(self.timeout) + " s")
            return self._answer
        printed, errors = self._tidy()
        _text, document = launcher.without_document(printed)
        if document is None:
            tail = [line for line in errors.splitlines() if line.strip()][-1:]
            self._answer = Answer(said="pcbx gave no answer (exit code " + str(self.process.returncode) + ")"
                                  + (": " + tail[0] if tail else ""), exit_code=self.process.returncode, printed=printed)
        else:
            self._answer = Answer(document, exit_code=self.process.returncode, printed=printed)
        return self._answer

    def cancel(self):
        """End a question nobody waits for any more (the dialog was closed)."""
        if self._answer is None and self.process is not None:
            self._stop("the question was given up")

    def _stop(self, said):
        try:
            self.process.kill()
            self.process.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            pass
        self._tidy()
        self._answer = Answer(said=said)

    def _tidy(self):
        """Close and remove the two files -> (what stood on stdout, on stderr)."""
        texts = []
        for handle, path in self.files:
            try:
                handle.close()
                with open(path, "rb") as written:
                    texts.append(written.read().decode("utf-8", errors="replace"))
            except OSError:
                texts.append("")
            try:
                os.remove(path)
            except OSError:
                pass
        self.files = []
        return (texts + ["", ""])[:2]


def ask(argv, home, timeout=TIMEOUT):
    """Run `pcbx params ...` to its end -> an Answer (see Asking)."""
    return Asking(argv, home, timeout).answer()


def start_read(board_path, home=None, timeout=TIMEOUT):
    """Ask for every value of the saved board -> an Asking. Nothing is written."""
    if not board_path or not os.path.isfile(board_path):
        return Asking(said="the board has no file yet: save it first (pcbx works on the saved file)")
    try:
        home = home or launcher.find_home()
    except launcher.LauncherError as error:
        return Asking(said=str(error))
    return Asking(command(home, board_path), home, timeout)


def after_reset(answer):
    """What the dialog says after 'Reset to calculated' was taken by the engine: the engine's own sentence where it
    has one (the file had no such line; knowledge/boards/<stem>.yaml still says a current - that word stands), else
    that pcbx's own value stands again."""
    notes = [str(text).split(": ", 1)[-1] for text in answer.warnings if str(text).startswith("--reset ")]
    return "; ".join(notes) if notes else "your value is taken out: pcbx's own value stands again"


def start_change(board_path, row, text, home=None, timeout=TIMEOUT):
    """Ask the engine to take the owner's value `text` for a row -> an Asking. Its Answer is the list as it is then
    (the value is one line of <stem>.pcbx.yaml) - or ok False with the reason (below the floor, no number ...) and
    the file untouched."""
    value = typed(text)
    if not value:
        return Asking(said="enter a value - or use 'Reset to calculated' to take yours out")
    if not row.get("editable"):
        return Asking(said="this value is not edited here: it is " + str(row.get("place")))
    try:
        home = home or launcher.find_home()
    except launcher.LauncherError as error:
        return Asking(said=str(error))
    return Asking(command(home, board_path, set_values=[(row["key"], value)]), home, timeout)


def start_reset(board_path, row, home=None, timeout=TIMEOUT):
    """Ask the engine to take the owner's value of a row out again (pcbx's own value stands) -> an Asking."""
    try:
        home = home or launcher.find_home()
    except launcher.LauncherError as error:
        return Asking(said=str(error))
    return Asking(command(home, board_path, reset_keys=[row.get("entry") or row["key"]]), home, timeout)


def read(board_path, home=None, timeout=TIMEOUT):
    """Every value of the saved board, as an Answer. Nothing is written."""
    return start_read(board_path, home, timeout).answer()


def change(board_path, row, text, home=None, timeout=TIMEOUT):
    """The owner's value `text` for a row, waited for: see start_change."""
    return start_change(board_path, row, text, home, timeout).answer()


def reset(board_path, row, home=None, timeout=TIMEOUT):
    """Take the owner's value of a row out again, waited for: see start_reset."""
    return start_reset(board_path, row, home, timeout).answer()
