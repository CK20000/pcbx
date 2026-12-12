"""
Tests of the plugin's values model (pcbx/plugin/pcbx_kicad/board_values.py, task C-602) - without KiCad and without wx.

* a document of `pcbx params` becomes the rows the dialog shows: a net whose width is the same on every layer is ONE
  row (its entry holds for the net on every layer), layers that differ are a row each; what holds for every board
  (pref. recovery. hard. code.) stands on its own page; a value the owner set is marked and shows what pcbx had
  calculated; a value whose word stands elsewhere says where and is not edited here;
* the filter and "only my values";
* the engine is a process: its ONE document is read whatever else it prints; no document, a crash, a timeout and a
  board without a file are sentences, never exceptions;
* an edit is `--set KEY VALUE`, "Reset to calculated" is `--reset KEY` - with the entry the registry reads;
* THE DIALOG (pcbx_kicad/values_window.py), built in KiCad's own Python with wx and never shown, its engine a
  stand-in of this test: it is there before pcbx has answered and says so; then every row of its three pages is
  filled in - value, unit, where it comes from, why; a row shows its reason in full; a value that is refused leaves
  the list as it was and says why; a value that is taken is YOURS (bold, counted in the line above the list) and
  "Reset to calculated" takes it out again; what is not edited here says where its word stands; where pcbx could not
  list the values the dialog says so and a run can still be started;
* THE ACCEPTANCE OF F6-2 (class TheDialogWithTheEngine): the same dialog in KiCad's Python, asking the ENGINE of this
  tree on a copy of the small board - every field is pre-filled with its calculated value and its reason; a run with
  no edit completes; one edited value is honoured by the run (rules.json: the net's clearance, its `owner` mark,
  `owner_values`); a value below its floor is refused and the user file stays; "Reset to calculated" takes the line
  out and the next run has pcbx's own value again; the table shows for EACH option of KiCadRoutingTools' dialog its
  counterpart in pcbx or the reason there is none. The board file is never written;
* THE BUTTON (class TheButton): its Run, with stand-ins for every window, shows the values before rules, route,
  place and all - after the question for the time - and not before a check; 'Close' starts nothing.
"""
import copy
import importlib
import json
import shutil
import sys
import types
import unittest
import uuid
from pathlib import Path

from pcbx import kicad

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "pcbx" / "plugin"
PACKAGE = PLUGIN / "pcbx_kicad"
TMP = ROOT / "tmp" / "builder"
SMALL = ROOT / "bench" / "boards" / "synth_led_2layer" / "route"      # the small board of the benchmark, placed
STEM = "synth_led_2layer"
SWITCH = "V2-PARAMS"                                               # the run honours `parameters:` behind it (C-601)


def load_plugin(*names):
    """Modules of the plugin package by their files, under a package of the test's own (the real package registers
    its action when it is imported and needs KiCad's pcbnew and wx)."""
    package_name = f"pcbx_kicad_under_test_{uuid.uuid4().hex[:6]}"
    package = types.ModuleType(package_name)
    package.__path__ = [str(PACKAGE)]
    sys.modules[package_name] = package
    return [importlib.import_module(f"{package_name}.{name}") for name in names]


def record(key, value, scope=None, origin="calculated", unit="mm", reason="because", group="Tracks and vias", what=None,
           calculated=None, owner=None):
    return {"key": key, "scope": scope or {}, "value": value, "unit": unit, "origin": origin, "reason": reason, "trail": [],
            "rule": "", "floor": None, "calculated": calculated, "owner": owner, "stepped": None, "group": group,
            "what": what or key}


def document(records, declared=None, krt=None, changed=None, errors=(), warnings=()):
    declared = declared if declared is not None else sorted({entry["key"] for entry in records})
    return {"ok": not errors, "command": "params", "version": "0.1.0", "exit_code": 0 if not errors else 2,
            "result": {"board": "demo", "declared": [entry if isinstance(entry, dict) else {"key": entry, "owner_in": None}
                                                     for entry in declared],
                       "parameters": records, "krt": krt or [], "changed": changed or []},
            "warnings": list(warnings), "errors": list(errors)}


DEMO = [
    record("route.track_width", 0.2, {"net": "SIG", "layer": "F.Cu"}, origin="project", reason="the project prefers 0.2 mm"),
    record("route.track_width", 0.2, {"net": "SIG", "layer": "B.Cu"}, origin="project", reason="the project prefers 0.2 mm"),
    record("route.track_width", 0.5, {"net": "+5V", "layer": "F.Cu"}, reason="IPC-2152 for 2 A"),
    record("route.track_width", 0.8, {"net": "+5V", "layer": "B.Cu"}, origin="owner", reason="the owner's value", calculated=0.5, owner=0.8),
    record("route.clearance", 0.2, {"net": "SIG"}, reason="the manufacturing minimum"),
    record("rules.current", 2.0, {"net": "+5V"}, origin="owner", unit="A", reason="the owner's `currents:`", group="Currents"),
    record("fab.track", 0.1, origin="fab", reason="the profile jlcpcb", group="Manufacturing"),
    record("pref.routing.cost_per_net.via", 5.0, origin="standard", unit="", reason="the owner's notes", group="Preferences"),
    record("code.route.grid.grid_step_mm", 0.05, origin="assumed", reason="pcbx's code", group="Code: route.grid"),
]
DECLARED = [
    {"key": "route.track_width", "owner_in": None}, {"key": "route.clearance", "owner_in": None},
    {"key": "rules.current", "owner_in": "`currents:` of the user file (net: amps)"},
    {"key": "fab.track", "owner_in": "`manufacturing:` of the user file (<stem>.pcbx.yaml)"},
    {"key": "pref.routing.cost_per_net.via", "owner_in": "a line of pcbx's knowledge base"},
    {"key": "code.route.grid.grid_step_mm", "owner_in": "a constant of pcbx's code"},
]
KRT = [
    {"tab": "Route", "option": "Track width", "flag": "--track-width", "default": {"name": "TRACK_WIDTH", "value": 0.3},
     "kind": "value", "counterpart": [{"key": "route.track_width", "declared": True, "scope": ["net", "layer"],
                                       "note": "one value per net (and layer)"}],
     "says": "pcbx calculates the width of every net on every layer."},
    {"tab": "Route", "option": "Via cost", "flag": "--via-cost", "default": {"name": "VIA_COST", "value": 50},
     "kind": "value", "counterpart": [{"key": "pref.routing.cost_per_net.via", "declared": True, "scope": [], "value": 5.0,
                                       "unit": "", "origin": "standard", "reason": "the owner's notes"}],
     "says": "pcbx prices a via in the owner's route cost."},
    {"tab": "Advanced", "option": "Heuristic weight", "flag": "--heuristic-weight", "default": {"value": "1.9"},
     "kind": "none", "counterpart": [], "says": "pcbx's router has no weight that trades a worse path for speed."},
    {"tab": "Differential", "option": "Meander amplitude", "flag": "--meander-amplitude", "default": {"value": 1.0},
     "kind": "later", "counterpart": [{"key": "tune.amplitude_max", "declared": False, "scope": []}],
     "says": "A value of pcbx's length tuning (F4)."},
]


class TheRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher, cls.values = load_plugin("launcher", "board_values")
        cls.answer = cls.values.Answer(document(DEMO, DECLARED, KRT))

    def test_what_is_shown_as_a_value(self):
        shown = self.values.shown
        self.assertEqual([shown(0.2), shown(0.25), shown(2.0), shown(35), shown(True), shown(None), shown(["F.Cu", "B.Cu"])],
                         ["0.2", "0.25", "2", "35", "yes", "", "F.Cu, B.Cu"])
        self.assertEqual(shown({"diameter": 0.6, "drill": 0.3}), "diameter 0.6, drill 0.3")
        self.assertEqual([self.values.typed(" 0,8 "), self.values.typed("0.8"), self.values.typed("F.Cu, B.Cu")],
                         ["0.8", "0.8", "F.Cu, B.Cu"])

    def test_the_entry_of_a_row_is_the_registrys(self):
        from pcbx import params
        for key, scope in (("route.track_width", {"net": "+5V", "layer": "B.Cu"}), ("route.clearance", {"net": "SIG"}),
                           ("rules.temperature_rise", {}), ("route.track_width", {"net": "A B", "layer": None})):
            with self.subTest(key=key, scope=scope):
                entry = self.values.owner_key(key, scope)
                self.assertEqual(params.owner_key(entry), entry, "the form pcbx.params reads an entry in")
        self.assertEqual(self.values.owner_key("route.track_width", {"net": "+5V", "layer": None}), "route.track_width@net=+5V")

    def test_a_width_that_is_the_same_on_every_layer_is_one_row(self):
        rows = self.answer.rows(self.values.BOARD)
        widths = [row for row in rows if row["records"][0]["key"] == "route.track_width"]
        said = [(row["scope"], row["value"], row["key"]) for row in widths]
        self.assertIn(("net SIG, every layer", "0.2", "route.track_width@net=SIG"), said)
        self.assertIn(("layer F.Cu, net +5V", "0.5", "route.track_width@layer=F.Cu,net=+5V"), said)
        self.assertIn(("layer B.Cu, net +5V", "0.8", "route.track_width@layer=B.Cu,net=+5V"), said)
        self.assertEqual(len(widths), 3)

    def test_the_owners_value_is_marked_and_says_what_was_calculated(self):
        rows = self.answer.rows(self.values.BOARD)
        mine = [row for row in rows if row["owner"]]
        self.assertEqual([row["key"] for row in mine], ["route.track_width@layer=B.Cu,net=+5V", "rules.current@net=+5V"])
        row = mine[0]
        self.assertEqual((row["value"], row["calculated"], row["editable"]), ("0.8", "0.5", True))
        lines = self.answer.detail(row)
        self.assertIn("YOURS", lines[1])
        self.assertTrue(any("pcbx had calculated 0.5 mm" in line and "Reset to calculated" in line for line in lines), lines)
        self.assertEqual(self.answer.rows(self.values.BOARD, only_owner=True), mine)
        self.assertEqual(self.answer.counts(), (len(rows), 2))

    def test_reset_takes_out_the_line_that_gave_the_value(self):
        """An owner's line without a net holds for every net: the row of one net says so, and its reset names that line."""
        records = [record("route.clearance", 0.3, {"net": name}, origin="owner", reason="the owner's value", calculated=0.2, owner=0.3)
                   for name in ("A", "B")]
        records.append(record("route.clearance", 0.4, {"net": "C"}, origin="owner", reason="the owner's value", calculated=0.2, owner=0.4))
        wide = document(records, DECLARED)
        wide["result"]["owner"] = {"file": "demo.pcbx.yaml", "parameters": 2, "entries": {
            "route.clearance": ["route.clearance(net=A)", "route.clearance(net=B)"], "route.clearance@net=C": ["route.clearance(net=C)"]}}
        answer = self.values.Answer(wide)
        rows = {row["key"]: row for row in answer.rows(self.values.BOARD)}
        self.assertEqual([(rows[key]["entry"], rows[key]["wider"]) for key in sorted(rows)],
                         [("route.clearance", True), ("route.clearance", True), ("route.clearance@net=C", False)])
        lines = answer.detail(rows["route.clearance@net=A"])
        self.assertTrue(any("`route.clearance`" in line and "for all of them" in line for line in lines), lines)
        self.assertFalse(any("for all of them" in line for line in answer.detail(rows["route.clearance@net=C"])))
        home = str(ROOT)
        asked = self.values.start_reset("demo.kicad_pcb", rows["route.clearance@net=A"], home=home)
        self.assertEqual(asked.argv[-2:], ["--reset", "route.clearance"])
        asked.cancel()
        asked = self.values.start_reset("demo.kicad_pcb", rows["route.clearance@net=C"], home=home)
        self.assertEqual(asked.argv[-2:], ["--reset", "route.clearance@net=C"])
        asked.cancel()
        # a document of a build that does not say which line gave a value: the row's own entry is asked
        plain = self.values.Answer(document(records, DECLARED))
        self.assertEqual({row["entry"] for row in plain.rows(self.values.BOARD)},
                         {"route.clearance@net=A", "route.clearance@net=B", "route.clearance@net=C"})

    def test_a_value_whose_word_stands_elsewhere_says_where(self):
        """C-605: a net's current and a manufacturing minimum stand in v1's own sections and are edited all the same
        (the engine writes that line); a value that FOLLOWS others is not."""
        follower = record("route.stub_width", 0.15, {"net": "+5V", "layer": "F.Cu"}, reason="as wide as the trunk's least width")
        declared = DECLARED + [{"key": "route.stub_width", "owner_in": "the currents of the net's pads: it follows them"}]
        answer = self.values.Answer(document(DEMO + [follower], declared, KRT))
        rows = {row["records"][0]["key"]: row for row in answer.rows(self.values.BOARD)}
        self.assertTrue(rows["rules.current"]["editable"])
        self.assertTrue(rows["fab.track"]["editable"])
        self.assertTrue(rows["route.clearance"]["editable"])
        self.assertFalse(rows["route.stub_width"]["editable"])
        self.assertEqual((rows["rules.current"]["key"], rows["rules.current"]["entry"], rows["fab.track"]["key"]),
                         ("rules.current@net=+5V", "rules.current@net=+5V", "fab.track"))
        lines = answer.detail(rows["rules.current"])
        self.assertEqual(lines[-1], "your value for it stands in `currents:` of the user file (net: amps): 'Set my value' writes "
                                    "that line, 'Reset to calculated' takes it out again - the net's width, its via count, its "
                                    "stubs and necks follow the current and say whose it is")
        self.assertTrue(answer.detail(rows["fab.track"])[-1].startswith("your value for it stands in `manufacturing:` of the user file"))
        self.assertNotIn("follow the current", answer.detail(rows["fab.track"])[-1])
        self.assertEqual(answer.detail(rows["route.stub_width"])[-1],
                         "not edited here: its value is the currents of the net's pads: it follows them")
        self.assertFalse(any(line.startswith("your value for it stands in") for line in answer.detail(rows["route.clearance"])))
        for key, taken in (("rules.current", True), ("fab.track", True), ("fab.via_in_pad", True), ("rules.temperature_rise", False),
                           ("route.track_width", False), ("route.stub_width", False), ("fabric.x", False)):
            self.assertEqual(self.values.in_a_section_of_v1(key), taken, key)

    def test_what_the_dialog_says_after_a_reset(self):
        plain = self.values.Answer(document(DEMO, DECLARED, KRT))
        self.assertEqual(self.values.after_reset(plain), "your value is taken out: pcbx's own value stands again")
        noted = self.values.Answer(document(DEMO, DECLARED, KRT, warnings=[
            "1 nets have no current, so no width from IPC-2152",
            "--reset rules.current@net=/5V_SYS: knowledge/boards/H743_FC.yaml still says 0.8 A for it - that word stands (pcbx "
            "writes <stem>.pcbx.yaml beside the project and no other file)"]))
        self.assertEqual(self.values.after_reset(noted), "knowledge/boards/H743_FC.yaml still says 0.8 A for it - that word stands "
                                                         "(pcbx writes <stem>.pcbx.yaml beside the project and no other file)")
        nothing = self.values.Answer(document(DEMO, DECLARED, KRT, warnings=["--reset fab.track: the file had no such entry"]))
        self.assertEqual(self.values.after_reset(nothing), "the file had no such entry")

    def test_what_holds_for_every_board_has_its_own_page(self):
        board = {row["records"][0]["key"] for row in self.answer.rows(self.values.BOARD)}
        own = {row["records"][0]["key"] for row in self.answer.rows(self.values.OWN)}
        self.assertEqual(own, {"pref.routing.cost_per_net.via", "code.route.grid.grid_step_mm"})
        self.assertFalse(board & own)
        self.assertFalse([row for row in self.answer.rows(self.values.OWN) if row["editable"]])

    def test_the_filter(self):
        rows = self.answer.rows(self.values.BOARD, text="+5v")
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(self.answer.rows(self.values.BOARD, text="IPC-2152")), 1)
        self.assertEqual(self.answer.rows(self.values.BOARD, text="nothing holds this"), [])

    def test_the_table_of_the_other_tools_options(self):
        rows = self.answer.rows(self.values.KRT)
        self.assertEqual(len(rows), 4)
        by_option = {row["option"]: row for row in rows}
        self.assertEqual(by_option["Track width"]["pcbx"], "route.track_width")
        self.assertEqual(by_option["Track width"]["default_said"], "0.3")
        self.assertEqual(by_option["Heuristic weight"]["pcbx"], "-")
        self.assertEqual(by_option["Meander amplitude"]["pcbx"], "tune.amplitude_max (not in this build)")
        lines = self.answer.detail(by_option["Via cost"])
        self.assertEqual(lines[0], "Route: Via cost   (--via-cost)")
        self.assertTrue(any(line.startswith("pref.routing.cost_per_net.via = 5") and "the owner's notes" in line for line in lines), lines)
        self.assertEqual([row["option"] for row in self.answer.rows(self.values.KRT, text="weight")], ["Heuristic weight"])


class TheEngineIsAProcess(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher, cls.values = load_plugin("launcher", "board_values")

    def engine(self, code):
        """A stand-in engine: this Python with a line of its own."""
        return [sys.executable, "-c", code]

    def test_the_one_document_is_read(self):
        printed = json.dumps(document(DEMO, DECLARED, KRT))
        answer = self.values.ask(self.engine(f"import sys; sys.stderr.write('a log line\\n'); print({printed!r})"), str(ROOT))
        self.assertTrue(answer.ok, answer.said)
        self.assertEqual(len(answer.rows(self.values.BOARD)), 6)
        self.assertEqual(answer.exit_code, 0)

    def test_an_engine_that_says_no_is_a_sentence(self):
        refused = document([], errors=[{"code": "input", "message": "route.clearance@net=SIG: 0.05 mm is below the floor 0.1 mm"}])
        refused["result"] = None
        answer = self.values.ask(self.engine(f"import sys; print({json.dumps(refused)!r}); sys.exit(2)"), str(ROOT))
        self.assertFalse(answer.ok)
        self.assertIn("below the floor", answer.said)
        self.assertEqual(answer.exit_code, 2)

    def test_no_document_a_crash_and_a_timeout_are_sentences(self):
        answer = self.values.ask(self.engine("import sys; sys.stderr.write('Traceback ...\\nValueError: boom\\n'); sys.exit(4)"), str(ROOT))
        self.assertFalse(answer.ok)
        self.assertIn("gave no answer (exit code 4)", answer.said)
        self.assertIn("ValueError: boom", answer.said)
        answer = self.values.ask(self.engine("import time; time.sleep(30)"), str(ROOT), timeout=1)
        self.assertFalse(answer.ok)
        self.assertIn("did not answer within 1 s", answer.said)
        answer = self.values.ask([str(ROOT / "no_such_python.exe"), "-c", "pass"], str(ROOT))
        self.assertFalse(answer.ok)
        self.assertIn("could not be started", answer.said)

    def test_a_question_is_looked_at_without_waiting_and_can_be_given_up(self):
        """What the dialog's timer does: done() says whether pcbx has ended and never waits; cancel() ends a question
        nobody waits for; the two files of the question are taken away either way."""
        import os
        import time
        printed = json.dumps(document(DEMO, DECLARED, KRT))
        asking = self.values.Asking(self.engine(f"import time; time.sleep(1.5); print({printed!r})"), str(ROOT))
        files = [path for _handle, path in asking.files]
        self.assertEqual(len(files), 2)
        self.assertTrue(all(os.path.isfile(path) for path in files))
        self.assertFalse(asking.done(), "asked at once: pcbx still works, and the look did not wait")
        ends = time.time() + 30
        while not asking.done() and time.time() < ends:
            time.sleep(0.1)
        self.assertTrue(asking.done())
        answer = asking.answer()
        self.assertTrue(answer.ok, answer.said)
        self.assertIs(asking.answer(), answer, "the answer is read once")
        self.assertFalse([path for path in files if os.path.exists(path)])
        slow = self.values.Asking(self.engine("import time; time.sleep(60)"), str(ROOT))
        files = [path for _handle, path in slow.files]
        self.assertFalse(slow.done())
        started = time.time()
        slow.cancel()
        self.assertLess(time.time() - started, 15)
        self.assertTrue(slow.done())
        self.assertFalse(slow.answer().ok)
        self.assertEqual(slow.answer().said, "the question was given up")
        self.assertFalse([path for path in files if os.path.exists(path)])
        late = self.values.Asking(self.engine("import time; time.sleep(60)"), str(ROOT), timeout=1)
        time.sleep(1.3)
        self.assertTrue(late.done(), "over its time: the look ends it")
        self.assertIn("did not answer within 1 s", late.answer().said)

    def test_a_board_without_a_file_is_told_to_be_saved(self):
        answer = self.values.read(str(ROOT / "tmp" / "no_such_board.kicad_pcb"), home=str(ROOT))
        self.assertFalse(answer.ok)
        self.assertIn("save it first", answer.said)

    def test_the_command_lines(self):
        home, board = str(ROOT), "C:\\boards\\demo.kicad_pcb"
        python = self.launcher.engine_python(home)
        self.assertEqual(self.values.command(home, board), [python, "-m", "pcbx", "params", board, "--short", "--krt"])
        self.assertEqual(self.values.command(home, board, set_values=[("route.clearance@net=SIG", "0.25")])[-3:],
                         ["--set", "route.clearance@net=SIG", "0.25"])
        self.assertEqual(self.values.command(home, board, reset_keys=["route.clearance@net=SIG"])[-2:],
                         ["--reset", "route.clearance@net=SIG"])

    def test_an_edit_that_cannot_be_asked_is_said_without_a_process(self):
        answer = self.values.Answer(document(DEMO, DECLARED, KRT))
        rows = {row["records"][0]["key"]: row for row in answer.rows(self.values.BOARD)}
        nothing = self.values.change("demo.kicad_pcb", rows["route.clearance"], "   ", home=str(ROOT))
        self.assertFalse(nothing.ok)
        self.assertIn("enter a value", nothing.said)
        follower = dict(rows["route.clearance"], editable=False, place="the currents of the net's pads: it follows them")
        elsewhere = self.values.change("demo.kicad_pcb", follower, "3", home=str(ROOT))          # a value that follows others
        self.assertFalse(elsewhere.ok)
        self.assertEqual(elsewhere.said, "this value is not edited here: it is the currents of the net's pads: it follows them")


# =================================================================================== the dialog, in KiCad's Python
STAND_IN = [
    "import sys, json, os",
    "sys.path.insert(0, sys.argv[1])",
    "import wx",
    "app = wx.App(False)",
    "from pcbx_kicad import board_values, values_window",
    "with open(sys.argv[2], encoding='utf-8') as handle:",
    "    documents = json.load(handle)",
    "class Asked(object):                                   # a question to pcbx that ends after `polls` looks",
    "    def __init__(self, name, polls=0):",
    "        self.name, self.polls, self.cancelled = name, polls, False",
    "    def done(self):",
    "        self.polls -= 1",
    "        return self.polls < 0",
    "    def answer(self):",
    "        return board_values.Answer(documents[self.name]) if isinstance(documents[self.name], dict) else board_values.Answer(said=documents[self.name])",
    "    def cancel(self):",
    "        self.cancelled = True",
    "class Engine(object):",
    "    def __init__(self, first='first', polls=0):",
    "        self.calls, self.first, self.polls, self.asked = [], first, polls, []",
    "    def _ask(self, name, polls=0):",
    "        self.asked.append(Asked(name, polls))",
    "        return self.asked[-1]",
    "    def start_read(self, board):",
    "        self.calls.append(['read', board])",
    "        return self._ask(self.first, self.polls)",
    "    def start_change(self, board, row, text):",
    "        self.calls.append(['set', row['key'], text])",
    "        return self._ask('refused' if text == '0.01' else 'after_set')",
    "    def start_reset(self, board, row):",
    "        self.calls.append(['reset', row['key']])",
    "        return self._ask('after_reset')",
    "BOARD, OWN, KRT = board_values.BOARD, board_values.OWN, board_values.KRT",
    "def texts(dialog, view):",
    "    control = dialog.lists[view]",
    "    return [[control.OnGetItemText(item, column) for column in range(control.GetColumnCount())]",
    "            for item in range(control.GetItemCount())]",
    "def state(dialog):",
    "    row = dialog.chosen()",
    "    return {'head': dialog.head.GetLabel(), 'said': dialog.said.GetLabel(), 'detail': dialog.detail.GetValue(),",
    "            'field': dialog.field.GetValue(), 'field_on': dialog.field.IsEnabled(), 'set': dialog.set_button.IsEnabled(),",
    "            'reset': dialog.reset_button.IsEnabled(), 'run': dialog.run_button.IsEnabled(),",
    "            'timer': dialog.timer.IsRunning(), 'shown': dialog.IsShown(), 'asking': dialog.asking is not None,",
    "            'chosen': None if row is None else {name: row.get(name) for name in ('key', 'value', 'owner', 'editable', 'option')},",
    "            'rows': {view: dialog.lists[view].GetItemCount() for view, _title in values_window.PAGES}}",
    "def find(dialog, key):",
    "    return [index for index, row in enumerate(dialog.rows_shown(BOARD)) if row['key'] == key][0]",
]


class TheDialogInKiCad(unittest.TestCase):
    """values_window.ValuesDialog in KiCad's own Python (the Python beside kicad-cli, with wx), never shown."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        cls.tmp = TMP / f"test_plugin_values_{uuid.uuid4().hex[:8]}"
        cls.tmp.mkdir(parents=True)
        first = document(DEMO, DECLARED, KRT, warnings=["1 nets have no current, so no width from IPC-2152: MID"])
        taken = copy.deepcopy(first)
        for entry in taken["result"]["parameters"]:
            if entry["key"] == "route.clearance":
                entry.update({"value": 0.3, "origin": "owner", "owner": 0.3, "calculated": 0.2, "reason": "the owner's value"})
        taken["result"]["changed"] = [{"key": "route.clearance@net=SIG", "value": "0.3", "was": None, "file": "C:\\boards\\demo.pcbx.yaml"}]
        back = copy.deepcopy(first)
        back["result"]["changed"] = [{"key": "route.clearance@net=SIG", "value": None, "was": "0.3", "file": "C:\\boards\\demo.pcbx.yaml"}]
        refused = {"ok": False, "command": "params", "version": "0.1.0", "exit_code": 2, "result": None, "warnings": [],
                   "errors": [{"code": "input", "message": "the owner's value is not taken, and the file is left as it is: "
                                                           "route.clearance(net=SIG): 0.01 mm is below the floor 0.1 mm"}]}
        cls.documents = cls.tmp / "documents.json"
        cls.documents.write_text(json.dumps({"first": first, "after_set": taken, "after_reset": back, "refused": refused,
                                             "nothing": "pcbx gave no answer (exit code 4): ValueError: boom"}), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_in_kicad(self, lines):
        out = kicad.run_python("\n".join(STAND_IN + lines), [str(PLUGIN), str(self.documents)], timeout=300)
        return json.loads(out.strip().splitlines()[-1])

    def test_it_is_there_at_once_and_fills_when_pcbx_has_answered(self):
        seen = self.run_in_kicad([
            "engine = Engine(polls=2)",
            "dialog = values_window.ValuesDialog(None, 'demo.kicad_pcb', 'route', engine=engine)      # built, never shown",
            "before = state(dialog)",
            "dialog.on_timer(None)                                 # pcbx has not answered yet",
            "still = state(dialog)",
            "settled = dialog.settle(20)",
            "after = state(dialog)",
            "seen = {'before': before, 'still': still, 'settled': settled, 'after': after, 'calls': engine.calls,",
            "        'title': dialog.GetTitle(), 'run_label': dialog.run_button.GetLabel(),",
            "        'pages': [dialog.book.GetPageText(index) for index in range(dialog.book.GetPageCount())],",
            "        'board': texts(dialog, BOARD), 'own': texts(dialog, OWN), 'krt': texts(dialog, KRT),",
            "        'columns': {view: [dialog.lists[view].GetColumn(index).GetText() for index in range(dialog.lists[view].GetColumnCount())]",
            "                    for view, _title in values_window.PAGES}}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        self.assertEqual(seen["calls"], [["read", "demo.kicad_pcb"]])
        self.assertEqual((seen["title"], seen["run_label"]), ("pcbx route - the values of this board", "Run route"))
        self.assertEqual(seen["pages"], ["This board", "pcbx's own numbers", "KiCadRoutingTools' options"])
        before, still, after = seen["before"], seen["still"], seen["after"]
        self.assertEqual(before["head"], "pcbx is reading the saved board ...")
        self.assertEqual((before["asking"], before["timer"], before["set"], before["field_on"], before["shown"]),
                         (True, True, False, False, False))
        self.assertTrue(before["run"], "a run does not need the list: it can be started while pcbx still reads")
        self.assertEqual(before["rows"], {"board": 0, "own": 0, "krt": 0})
        self.assertEqual((still["asking"], still["rows"]["board"]), (True, 0))
        self.assertTrue(seen["settled"])
        self.assertEqual((after["asking"], after["timer"]), (False, False))
        self.assertEqual(after["rows"], {"board": 6, "own": 2, "krt": 4})
        self.assertTrue(after["head"].startswith("6 values pcbx calculated for the saved board, 2 of them yours - nothing has to be typed."),
                        after["head"])
        self.assertIn("Note: 1 nets have no current", after["head"])
        self.assertEqual(seen["columns"]["board"], ["What", "For", "Value", "Unit", "From", "Why"])
        self.assertEqual([row[0] for row in seen["board"]], ["route.track_width"] * 3 + ["route.clearance", "rules.current", "fab.track"],
                         "what every router's dialog asks first stands first")
        # EVERY row is filled in: what it is, its value, where it comes from and why (the scope and the unit may be none)
        for row in seen["board"] + seen["own"]:
            with self.subTest(row=row[:3]):
                self.assertTrue(all(row[index].strip() for index in (0, 2, 4, 5)), row)
        self.assertIn(["route.track_width", "net SIG, every layer", "0.2", "mm", "the project's own rules", "the project prefers 0.2 mm"],
                      seen["board"])
        self.assertIn(["rules.current", "net +5V", "2", "A", "YOURS", "the owner's `currents:`"], seen["board"])
        for row in seen["krt"]:
            with self.subTest(option=row[1]):
                self.assertTrue(all(cell.strip() for cell in row), row)
        self.assertIn(["Advanced", "Heuristic weight", "1.9", "-", "pcbx's router has no weight that trades a worse path for speed."],
                      seen["krt"])

    def test_every_control_has_a_stable_wx_name(self):
        """D-047: who drives the dialog from outside (the CHECKER's GUI pass in an open KiCad) finds every control with
        wx.FindWindowByName(name, dialog) - `pcbx.values.<attribute>`, the controls a page has of its own under
        `pcbx.values.filters.<view>` / `pcbx.values.lists.<view>`. No control that takes input is without a name."""
        seen = self.run_in_kicad([
            "dialog = values_window.ValuesDialog(None, 'demo.kicad_pcb', 'route', engine=Engine())",
            "dialog.settle(20)",
            "named = dialog.named()",
            "def walk(window):",
            "    for child in window.GetChildren():",
            "        yield child",
            "        for below in walk(child):",
            "            yield below",
            "def attribute(name):                              # 'pcbx.values.filters.board' -> dialog.filters['board']",
            "    words = name[len(values_window.NAME) + 1:].split('.')",
            "    control = getattr(dialog, words[0])",
            "    return control[words[1]] if len(words) > 1 else control",
            "taking = (wx.TextCtrl, wx.Button, wx.CheckBox, wx.ListCtrl, wx.Notebook)",
            "seen = {'dialog': dialog.GetName(), 'constant': values_window.NAME, 'names': sorted(named),",
            "        'found': sorted(name for name, control in named.items() if wx.FindWindowByName(name, dialog) is control),",
            "        'own': sorted(name for name, control in named.items() if control.GetName() == name),",
            "        'attributes': sorted(name for name, control in named.items() if attribute(name) is control),",
            "        'unnamed': [type(child).__name__ + ' ' + child.GetName() for child in walk(dialog)",
            "                    if isinstance(child, taking) and child.GetName() not in named]}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        names = sorted(["pcbx.values." + name for name in (
            "head", "book", "only_mine", "detail", "field", "set_button", "reset_button", "said", "run_button", "close_button",
            "filters.board", "filters.own", "filters.krt", "lists.board", "lists.own", "lists.krt")])
        self.assertEqual((seen["dialog"], seen["constant"]), ("pcbx.values", "pcbx.values"))
        self.assertEqual(seen["names"], names, "the names a driver may rely on (INTERFACES C.4)")
        self.assertEqual(seen["own"], names, "every control carries its name")
        self.assertEqual(seen["found"], names, "wx finds each control by its name, and no other one: the names are unique")
        self.assertEqual(seen["attributes"], names, "a name says which attribute of the dialog the control is")
        self.assertEqual(seen["unnamed"], [], "a control that takes input and has no name of the dialog's")

    def test_a_value_is_refused_taken_and_reset(self):
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = values_window.ValuesDialog(None, 'demo.kicad_pcb', 'rules', engine=engine)",
            "dialog.settle(20)",
            "nothing_chosen = state(dialog)",
            "dialog.select(find(dialog, 'route.clearance@net=SIG'), BOARD)",
            "selected = state(dialog)",
            "asked = dialog.set_value('0.01')                       # below the floor: pcbx says no",
            "in_flight = state(dialog)",
            "dialog.settle(20)",
            "refused = state(dialog)",
            "refused_colour = list(dialog.said.GetForegroundColour().Get()[:3])",
            "dialog.set_value('0,3')",
            "dialog.settle(20)",
            "taken = state(dialog)",
            "bold = dialog.lists[BOARD].OnGetItemAttr(find(dialog, 'route.clearance@net=SIG')) is not None",
            "plain = dialog.lists[BOARD].OnGetItemAttr(find(dialog, 'route.track_width@net=SIG')) is None",
            "dialog.only_mine.SetValue(True)",
            "dialog.fill(BOARD)",
            "mine = [row['key'] for row in dialog.rows_shown(BOARD)]",
            "dialog.only_mine.SetValue(False)",
            "dialog.fill(BOARD)",
            "dialog.select(0, OWN)",
            "field_elsewhere = dialog.field.GetValue()",
            "dialog.select(find(dialog, 'route.clearance@net=SIG'), BOARD)",
            "dialog.reset()",
            "dialog.settle(20)",
            "back = state(dialog)",
            "seen = {'nothing_chosen': nothing_chosen, 'selected': selected, 'asked': asked, 'in_flight': in_flight,",
            "        'refused': refused, 'refused_colour': refused_colour, 'taken': taken, 'bold': bold, 'plain': plain,",
            "        'mine': mine, 'back': back, 'calls': engine.calls, 'field_elsewhere': field_elsewhere}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        nothing, selected = seen["nothing_chosen"], seen["selected"]
        self.assertEqual((nothing["chosen"], nothing["set"], nothing["reset"], nothing["field_on"]), (None, False, False, False))
        self.assertEqual(nothing["detail"], "Select a row: its reason is shown here in full.")
        self.assertEqual(selected["chosen"], {"key": "route.clearance@net=SIG", "value": "0.2", "owner": False, "editable": True, "option": None})
        self.assertEqual((selected["field"], selected["field_on"], selected["set"], selected["reset"]), ("0.2", True, True, False))
        self.assertEqual(selected["detail"].splitlines()[:3],
                         ["route.clearance - net SIG", "0.2 mm   (calculated)", "the manufacturing minimum"])
        self.assertTrue(seen["asked"])
        in_flight = seen["in_flight"]
        self.assertEqual((in_flight["asking"], in_flight["set"], in_flight["run"], in_flight["said"]),
                         (True, False, False, "pcbx is taking your value ..."))
        refused = seen["refused"]
        self.assertTrue(refused["said"].startswith("not taken: the owner's value is not taken, and the file is left as it is"), refused["said"])
        self.assertIn("below the floor 0.1 mm", " ".join(refused["said"].split()))
        self.assertEqual(seen["refused_colour"], [170, 30, 30])
        self.assertEqual((refused["chosen"]["value"], refused["chosen"]["owner"], refused["rows"]["board"], refused["run"]),
                         ("0.2", False, 6, True))                                      # the list stays as it was
        taken = seen["taken"]
        self.assertEqual(taken["chosen"], {"key": "route.clearance@net=SIG", "value": "0.3", "owner": True, "editable": True, "option": None})
        self.assertEqual((taken["field"], taken["reset"], taken["said"]), ("0.3", True, "taken - written to C:\\boards\\demo.pcbx.yaml"))
        self.assertIn("3 of them yours", taken["head"])
        self.assertIn("pcbx had calculated 0.2 mm", taken["detail"])
        self.assertTrue(seen["bold"] and seen["plain"], "a value of the owner's is shown in bold, the others are not")
        self.assertEqual(seen["mine"], ["route.track_width@layer=B.Cu,net=+5V", "route.clearance@net=SIG", "rules.current@net=+5V"])
        self.assertEqual(seen["field_elsewhere"], "", "the field holds a value of the board's page only")
        back = seen["back"]
        self.assertEqual((back["chosen"]["value"], back["chosen"]["owner"], back["reset"]), ("0.2", False, False))
        self.assertEqual(back["said"], "your value is taken out: pcbx's own value stands again")
        self.assertIn("2 of them yours", back["head"])
        self.assertEqual(seen["calls"], [["read", "demo.kicad_pcb"], ["set", "route.clearance@net=SIG", "0.01"],
                                         ["set", "route.clearance@net=SIG", "0,3"], ["reset", "route.clearance@net=SIG"]])

    def test_what_is_not_edited_here_and_the_other_pages(self):
        seen = self.run_in_kicad([
            "engine = Engine()",
            "dialog = values_window.ValuesDialog(None, 'demo.kicad_pcb', 'all', engine=engine)",
            "dialog.settle(20)",
            "dialog.select(find(dialog, 'rules.current@net=+5V'), BOARD)",
            "current = state(dialog)",
            "tried = dialog.set_value('3')",
            "after_try = state(dialog)",
            "dialog.select(0, OWN)",
            "own = state(dialog)",
            "tried_own = dialog.set_value('7')",
            "dialog.select(2, KRT)",
            "krt = state(dialog)",
            "dialog.book.SetSelection(0)",
            "dialog.filters[BOARD].SetValue('ipc-2152')",
            "dialog.fill(BOARD)",
            "filtered = [row['key'] for row in dialog.rows_shown(BOARD)]",
            "seen = {'current': current, 'tried': tried, 'after_try': after_try, 'own': own, 'tried_own': tried_own, 'krt': krt,",
            "        'filtered': filtered, 'calls': engine.calls}",
            "dialog.give_up()",
            "dialog.Destroy()",
            "print(json.dumps(seen))",
        ])
        current = seen["current"]                         # C-605: a net's current is edited here, its line stands in `currents:`
        self.assertEqual((current["field_on"], current["set"], current["reset"]), (True, True, True))
        self.assertIn("your value for it stands in `currents:` of the user file (net: amps): 'Set my value' writes that line",
                      current["detail"])
        self.assertNotIn("not edited here", current["detail"])
        self.assertTrue(seen["tried"])
        self.assertIn(["set", "rules.current@net=+5V", "3"], seen["calls"])
        self.assertEqual((seen["own"]["field_on"], seen["own"]["set"]), (False, False))
        self.assertTrue(seen["own"]["detail"].strip())
        self.assertFalse(seen["tried_own"])
        self.assertEqual(seen["krt"]["chosen"]["option"], "Heuristic weight")
        self.assertIn("pcbx's router has no weight", seen["krt"]["detail"])
        self.assertEqual(seen["filtered"], ["route.track_width@layer=F.Cu,net=+5V"])
        self.assertEqual(seen["calls"][0], ["read", "demo.kicad_pcb"])
        self.assertFalse([call for call in seen["calls"] if call[0] == "set" and call[1].startswith(("pref.", "code."))])

    def test_where_pcbx_cannot_list_the_values_a_run_can_still_be_started(self):
        seen = self.run_in_kicad([
            "engine = Engine(first='nothing')",
            "dialog = values_window.ValuesDialog(None, 'demo.kicad_pcb', 'place', engine=engine)",
            "dialog.settle(20)",
            "failed = state(dialog)",
            "engine_slow = Engine(polls=10 ** 6)",
            "leaving = values_window.ValuesDialog(None, 'demo.kicad_pcb', 'place', engine=engine_slow)",
            "leaving.give_up()                                      # the dialog is closed while pcbx still reads",
            "seen = {'failed': failed, 'cancelled': engine_slow.asked[0].cancelled, 'left': state(leaving)}",
            "dialog.Destroy()",
            "leaving.Destroy()",
            "print(json.dumps(seen))",
        ])
        failed = seen["failed"]
        self.assertTrue(failed["head"].startswith("pcbx could not list the values of this board: pcbx gave no answer (exit code 4)"),
                        failed["head"])
        self.assertIn("'Run place' starts it with what pcbx calculates", " ".join(failed["head"].split()))
        self.assertEqual((failed["run"], failed["set"], failed["rows"]["board"]), (True, False, 0))
        self.assertTrue(seen["cancelled"])
        self.assertEqual((seen["left"]["asking"], seen["left"]["timer"]), (False, False))


# =================================================================================== the dialog and the engine
WITH_THE_ENGINE = [
    "import sys, json, os",
    "sys.path.insert(0, sys.argv[1])",
    "os.environ['PCBX_TRY'] = sys.argv[4]                    # the engine's processes inherit it: the run honours `parameters:`",
    "import wx",
    "app = wx.App(False)",
    "from pcbx_kicad import board_values, values_window, launcher",
    "BOARD, OWN, KRT = board_values.BOARD, board_values.OWN, board_values.KRT",
    "board, out = sys.argv[2], sys.argv[3]",
    "user_file = os.path.splitext(board)[0] + '.pcbx.yaml'",
    "def texts(dialog, view):",
    "    control = dialog.lists[view]",
    "    return [[control.OnGetItemText(item, column) for column in range(control.GetColumnCount())]",
    "            for item in range(control.GetItemCount())]",
    "def state(dialog):",
    "    row = dialog.chosen()",
    "    return {'head': dialog.head.GetLabel(), 'said': dialog.said.GetLabel(), 'detail': dialog.detail.GetValue(),",
    "            'field': dialog.field.GetValue(), 'set': dialog.set_button.IsEnabled(), 'reset': dialog.reset_button.IsEnabled(),",
    "            'run': dialog.run_button.IsEnabled(), 'asking': dialog.asking is not None, 'shown': dialog.IsShown(),",
    "            'chosen': None if row is None else {name: row.get(name) for name in ('key', 'value', 'owner', 'editable', 'entry')},",
    "            'rows': {view: dialog.lists[view].GetItemCount() for view, _title in values_window.PAGES}}",
    "def written():",
    "    if not os.path.isfile(user_file):",
    "        return None",
    "    with open(user_file, encoding='utf-8') as handle:",
    "        return handle.read()",
    "def run_rules(folder):                                  # what the button does after 'Run rules': launcher.start, waited for",
    "    job = launcher.run('rules', board, out=out + '_' + folder, timeout=900)",
    "    rules = None",
    "    if os.path.isfile(os.path.join(job.out, 'rules.json')):",
    "        with open(os.path.join(job.out, 'rules.json'), encoding='utf-8') as handle:",
    "            rules = json.load(handle)",
    "    return job, rules",
    "dialog = values_window.ValuesDialog(None, board, 'rules')          # built, never shown; it asks the engine itself",
    "first = state(dialog)",
    "settled = dialog.settle(900)",
    "seen = {'first': first, 'settled': settled, 'filled': state(dialog), 'board': texts(dialog, BOARD), 'own': texts(dialog, OWN),",
    "        'krt': texts(dialog, KRT), 'warnings': dialog.answer.warnings,",
    "        'krt_rows': [{name: row.get(name) for name in ('tab', 'option', 'kind', 'pcbx', 'says')} for row in dialog.rows_shown(KRT)]}",
    "job, plain = run_rules('plain')                         # 1. a run with no edit",
    "seen['plain'] = {'exit': job.exit_code, 'owner_values': (plain or {}).get('owner_values'), 'files': sorted(os.listdir(job.out)),",
    "                 'user_file': written()}",
    "rows = dialog.rows_shown(BOARD)                         # 2. one edited value",
    "index = [number for number, row in enumerate(rows) if row['records'][0]['key'] == 'route.clearance'][0]",
    "row = dialog.select(index, BOARD)",
    "net, calculated = row['records'][0]['scope']['net'], row['raw']",
    "wanted = round(calculated + 0.1, 2)",
    "selected = state(dialog)",
    "dialog.set_value(str(wanted).replace('.', ','))         # typed with a decimal comma",
    "dialog.settle(900)",
    "taken = state(dialog)",
    "job, owned = run_rules('owner')",
    "seen['owner'] = {'net': net, 'calculated': calculated, 'wanted': wanted, 'selected': selected, 'taken': taken, 'written': written(),",
    "                 'exit': job.exit_code, 'clearance': owned['nets'][net]['clearance_mm'], 'mark': owned['nets'][net].get('owner'),",
    "                 'owner_values': owned.get('owner_values'), 'plain_clearance': plain['nets'][net]['clearance_mm'],",
    "                 'others': sorted(name for name, entry in owned['nets'].items() if entry.get('owner') and name != net)}",
    "dialog.set_value('0.001')                               # 3. a value below its floor",
    "dialog.settle(900)",
    "seen['refused'] = dict(state(dialog), written=written())",
    "seen['words'] = []                                      # 3b. a word, and a number with its unit: no value of a length",
    "for word in ('wide', '0.3mm'):",
    "    dialog.set_value(word)",
    "    dialog.settle(900)",
    "    seen['words'].append(dict(state(dialog), typed=word, written=written()))",
    "dialog.reset()                                          # 4. reset to calculated",
    "dialog.settle(900)",
    "back = state(dialog)",
    "job, again = run_rules('reset')",
    "seen['reset'] = {'state': back, 'written': written(), 'exit': job.exit_code, 'clearance': again['nets'][net]['clearance_mm'],",
    "                 'mark': again['nets'][net].get('owner'), 'owner_values': again.get('owner_values')}",
    "rows = dialog.rows_shown(BOARD)                         # 5. C-605: the current of a net is the owner's to say",
    "index = [number for number, row in enumerate(rows) if row['records'][0]['key'] == 'rules.current'][0]",
    "row = dialog.select(index, BOARD)",
    "rail, estimate = row['records'][0]['scope']['net'], row['raw']",
    "def width_row():",
    "    return [one for one in dialog.rows_shown(BOARD) if one['records'][0]['key'] == 'route.track_width'",
    "            and one['records'][0]['scope']['net'] == rail][0]",
    "width_before = width_row()['raw']",
    "chosen_current = state(dialog)",
    "dialog.set_value('6')",
    "dialog.settle(900)",
    "taken_current = state(dialog)",
    "follows = width_row()",
    "job, with_current = run_rules('current')",
    "written_current = written()",
    "dialog.reset()",
    "dialog.settle(900)",
    "seen['current'] = {'net': rail, 'estimate': estimate, 'chosen': chosen_current, 'taken': taken_current, 'width_before': width_before,",
    "                   'width': {name: follows.get(name) for name in ('raw', 'reason', 'origin')}, 'written': written_current,",
    "                   'exit': job.exit_code, 'amps': with_current['nets'][rail]['amps'],",
    "                   'rule_widths': sorted(set(with_current['nets'][rail]['width_mm'].values())),",
    "                   'back': state(dialog), 'written_after': written()}",
    "dialog.give_up()",
    "dialog.Destroy()",
    "print(json.dumps(seen))",
]


class TheDialogWithTheEngine(unittest.TestCase):
    """The acceptance of F6-2: the dialog in KiCad's own Python (never shown), asking the engine of this tree."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        cls.tmp = TMP / f"test_plugin_values_engine_{uuid.uuid4().hex[:8]}"
        shutil.copytree(SMALL, cls.tmp / "in")
        cls.board = cls.tmp / "in" / f"{STEM}.kicad_pcb"
        cls.input = {path.name: path.read_bytes() for path in sorted((cls.tmp / "in").iterdir()) if path.is_file()}
        out = kicad.run_python("\n".join(WITH_THE_ENGINE), [str(PLUGIN), str(cls.board), str(cls.tmp / "out"), SWITCH], timeout=3000)
        cls.seen = json.loads(out.strip().splitlines()[-1])
        from pcbx.params import krt
        cls.options = len(krt.OPTIONS)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_every_field_is_filled_in_with_its_value_and_its_reason(self):
        seen = self.seen
        self.assertEqual((seen["first"]["head"], seen["first"]["asking"], seen["first"]["shown"]),
                         ("pcbx is reading the saved board ...", True, False))
        self.assertTrue(seen["settled"])
        filled = seen["filled"]
        self.assertFalse(filled["asking"])
        self.assertRegex(filled["head"], r"^\d+ values pcbx calculated for the saved board - nothing has to be typed\.")
        self.assertGreater(filled["rows"]["board"], 30)
        self.assertGreater(filled["rows"]["own"], 500)
        for page in ("board", "own"):
            for row in seen[page]:
                with self.subTest(page=page, what=row[0], scope=row[1]):
                    self.assertTrue(row[0].strip() and row[2].strip(), "what the value is, and the value")
                    self.assertTrue(row[4].strip(), "where it comes from")
                    self.assertGreater(len(row[5].split()), 2, "why: a reason in words")
        keys = {row[0] for row in seen["board"]}
        self.assertGreaterEqual(len(keys), 10, "widths, clearances, vias, currents, the manufacturing minima ...")
        self.assertEqual(seen["board"][0][0], "width pcbx lays the net's trunk with on the layer")       # the known values first
        self.assertTrue(any(row[4] == "the manufacturer's minimum" for row in seen["board"]))

    def test_the_table_has_every_option_with_its_counterpart_or_the_reason_there_is_none(self):
        rows = self.seen["krt_rows"]
        self.assertEqual(len(rows), self.options)
        self.assertGreaterEqual(len(rows), 90)
        with_counterpart = 0
        for row in rows:
            with self.subTest(option=f"{row['tab']}: {row['option']}"):
                self.assertGreater(len(row["says"].split()), 5, "what pcbx does, or why it has nothing: a sentence")
                if row["pcbx"] == "-":
                    self.assertIn(row["kind"], ("none", "command"))
                else:
                    with_counterpart += 1
                    self.assertRegex(row["pcbx"], r"^[a-z][a-z0-9_.]+")
        self.assertGreater(with_counterpart, 40)
        self.assertEqual({row["tab"] for row in rows}, {"Route", "Advanced", "Differential", "Fanout", "Planes", "Auto", "About"})
        for cells in self.seen["krt"]:
            self.assertTrue(all(cell.strip() for cell in cells), cells)

    def test_a_run_with_no_edit_completes(self):
        plain = self.seen["plain"]
        self.assertEqual(plain["exit"], 0)
        self.assertIn("rules.json", plain["files"])
        self.assertFalse(plain["owner_values"])
        self.assertIsNone(plain["user_file"], "nothing was typed: no user file was made")

    def test_one_edited_value_is_honoured_by_the_run(self):
        owner = self.seen["owner"]
        net, wanted, calculated = owner["net"], owner["wanted"], owner["calculated"]
        entry = f"route.clearance@net={net}"
        self.assertEqual((owner["selected"]["chosen"]["key"], owner["selected"]["chosen"]["owner"], owner["selected"]["set"],
                          owner["selected"]["reset"]), (entry, False, True, False))
        taken = owner["taken"]
        self.assertEqual((taken["chosen"]["key"], taken["chosen"]["owner"], taken["chosen"]["entry"], taken["reset"]), (entry, True, entry, True))
        self.assertEqual(float(taken["chosen"]["value"]), wanted)
        self.assertTrue(taken["said"].startswith("taken - written to "), taken["said"])
        self.assertIn(f"{STEM}.pcbx.yaml", taken["said"].replace("\n", ""))
        self.assertIn("1 of them yours", taken["head"])
        self.assertIn(f"pcbx had calculated {calculated:g} mm", taken["detail"])
        self.assertIn("parameters:", owner["written"])
        self.assertIn(entry, owner["written"])
        self.assertIn(f"{wanted:g}", owner["written"])
        self.assertEqual(owner["exit"], 0)
        self.assertEqual((owner["plain_clearance"], owner["clearance"]), (calculated, wanted))            # the run took the owner's value
        self.assertEqual(owner["mark"], {entry: {"value": wanted, "calculated": calculated}})             # ... and marks it
        self.assertTrue(any(entry in text and "the owner's" in text for text in owner["owner_values"]), owner["owner_values"])
        self.assertEqual(owner["others"], [], "no other net got a value of the owner's")

    def test_a_value_below_its_floor_is_refused_and_the_file_stays(self):
        refused, owner = self.seen["refused"], self.seen["owner"]
        self.assertTrue(refused["said"].startswith("not taken: "), refused["said"])
        self.assertEqual(float(refused["chosen"]["value"]), owner["wanted"])                             # the list stays as it was
        self.assertEqual(refused["written"], owner["written"])

    def test_a_word_is_no_value_of_a_length(self):
        """The repair of C-602 (the CHECKER's finding of 10:40): `wide` and `0.3mm` were taken, written into the
        owner's file and ended the next run as a bug. Now the ENGINE says what is asked for and the file stays."""
        owner = self.seen["owner"]
        self.assertEqual([entry["typed"] for entry in self.seen["words"]], ["wide", "0.3mm"])
        for entry in self.seen["words"]:
            with self.subTest(typed=entry["typed"]):
                self.assertTrue(entry["said"].startswith("not taken: "), entry["said"])
                self.assertIn(f"'{entry['typed']}' is no number - the value is a number in mm, written without its unit", entry["said"])
                self.assertEqual(float(entry["chosen"]["value"]), owner["wanted"])                       # the list stays as it was
                self.assertEqual(entry["written"], owner["written"])                                     # and so does the file
        self.assertEqual(self.seen["reset"]["exit"], 0, "the run after it is a run, not a bug")

    def test_reset_to_calculated(self):
        reset, owner = self.seen["reset"], self.seen["owner"]
        self.assertEqual(reset["state"]["said"], "your value is taken out: pcbx's own value stands again")
        self.assertEqual((float(reset["state"]["chosen"]["value"]), reset["state"]["chosen"]["owner"], reset["state"]["reset"]),
                         (owner["calculated"], False, False))
        self.assertNotIn("of them yours", reset["state"]["head"])
        self.assertNotIn(f"route.clearance@net={owner['net']}", reset["written"] or "")
        self.assertEqual(reset["exit"], 0)
        self.assertEqual((reset["clearance"], reset["mark"]), (owner["calculated"], None))
        self.assertFalse(reset["owner_values"])

    def test_a_net_s_current_is_set_through_the_dialog_and_its_width_follows(self):
        """C-605: the row 'the current the net carries' is edited like every other one - the engine writes the net's line
        into `currents:` of the user file - and the width of the net is calculated for the owner's current and says so."""
        current = self.seen["current"]
        chosen, taken = current["chosen"], current["taken"]
        self.assertEqual((chosen["chosen"]["editable"], chosen["set"], chosen["chosen"]["key"]),
                         (True, True, f"rules.current@net={current['net']}"))
        self.assertIn("your value for it stands in `currents:` of the user file", chosen["detail"])
        self.assertTrue(taken["said"].startswith("taken - written to "), taken["said"])
        self.assertEqual((float(taken["chosen"]["value"]), taken["chosen"]["owner"], taken["reset"]), (6.0, True, True))
        self.assertIn(f'currents:', current["written"])
        self.assertIn(f'  {json.dumps(current["net"])}: 6\n', current["written"])
        self.assertGreater(current["width"]["raw"], current["width_before"])                          # the width FOLLOWS
        self.assertTrue(current["width"]["reason"].startswith("IPC-2152: the owner's 6 A at "), current["width"]["reason"])
        self.assertEqual((current["exit"], current["amps"]), (0, 6.0))                                # and the run takes both
        self.assertEqual(current["rule_widths"], [current["width"]["raw"]])
        back = current["back"]
        self.assertEqual(back["said"], "your value is taken out: pcbx's own value stands again")
        self.assertEqual((float(back["chosen"]["value"]), back["chosen"]["owner"]), (float(current["estimate"]), False))
        self.assertIn("currents: {}", current["written_after"], "an empty block of v1's is never left behind")

    def test_the_board_file_is_never_written(self):
        now = {path.name: path.read_bytes() for path in sorted((self.tmp / "in").iterdir()) if path.is_file()}
        changed = sorted(name for name in set(now) | set(self.input) if now.get(name) != self.input.get(name))
        self.assertEqual([name for name in changed if name != f"{STEM}.pcbx.yaml"], [])                  # the owner's file alone


# =================================================================================== the button asks the dialog first
class TheButton(unittest.TestCase):
    """action.PcbxAction.Run in KiCad's own Python with every window replaced by a stand-in: the values of the board
    come before rules / route / place / all and not before a check; 'Close' starts nothing."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")

    def test_the_values_come_before_a_run_and_close_starts_nothing(self):
        out = kicad.run_python("\n".join([
            "import sys, json, os",
            "sys.path.insert(0, sys.argv[1])",
            "import wx",
            "app = wx.App(False)",
            "import pcbnew",
            "from pcbx_kicad import action, launcher, values_window",
            "seen = []",
            "class Board(object):",
            "    def GetFileName(self):",
            "        return sys.argv[2]",
            "class Dialog(object):                                  # stands in for values_window.ValuesDialog",
            "    answer = wx.ID_OK",
            "    def __init__(self, parent, board_path, chosen):",
            "        seen.append(['values', os.path.basename(board_path), chosen])",
            "    def ShowModal(self):",
            "        return Dialog.answer",
            "    def give_up(self):",
            "        seen.append(['given up'])",
            "    def Destroy(self):",
            "        seen.append(['destroyed'])",
            "class Window(object):                                  # stands in for the result window",
            "    def __init__(self, parent, job):",
            "        seen.append(['window', job])",
            "    def Show(self):",
            "        seen.append(['shown'])",
            "pcbnew.GetBoard = lambda: Board()",
            "values_window.ValuesDialog = Dialog",
            "action.RunWindow = Window",
            "action._ask_time = lambda parent, chosen, size=None: (seen.append(['time', chosen]), (1200,))[1]",
            "action._start = lambda parent, chosen, board_path, time_limit, **more: (seen.append(['start', chosen, time_limit]), 'job of ' + chosen)[1]",
            "action.wx.MessageBox = lambda *a, **k: seen.append(['A BOX', str(a[0])])   # C-753: no path of the button opens a real box in a test",
            "runs = {}",
            "for chosen, answer in (('check', wx.ID_OK), ('rules', wx.ID_OK), ('route', wx.ID_OK), ('place', wx.ID_CANCEL), ('all', wx.ID_OK)):",
            "    del seen[:]",
            "    Dialog.answer = answer",
            "    action._ask_action = lambda parent, board_path, chosen=chosen: chosen",
            "    action.PcbxClassicAction().Run()",
            "    runs[chosen] = [entry[0] if entry[0] in ('given up', 'destroyed', 'shown') else entry for entry in seen]",
            "print(json.dumps({'runs': runs, 'first': list(action.VALUES_FIRST)}))",
        ]), [str(PLUGIN), str(SMALL / f"{STEM}.kicad_pcb")], timeout=300)
        seen = json.loads(out.strip().splitlines()[-1])
        board = f"{STEM}.kicad_pcb"
        self.assertEqual(seen["first"], ["rules", "route", "place", "all"])
        runs = seen["runs"]
        self.assertEqual(runs["check"], [["start", "check", None], ["window", "job of check"], "shown"])     # a check has no values to show
        self.assertEqual(runs["rules"], [["values", board, "rules"], "given up", "destroyed", ["start", "rules", None],
                                         ["window", "job of rules"], "shown"])
        self.assertEqual(runs["route"], [["time", "route"], ["values", board, "route"], "given up", "destroyed",
                                         ["start", "route", 1200], ["window", "job of route"], "shown"])
        self.assertEqual(runs["place"], [["time", "place"], ["values", board, "place"], "given up", "destroyed"])   # Close: nothing starts
        self.assertEqual(runs["all"][-3:], [["start", "all", 1200], ["window", "job of all"], "shown"])


if __name__ == "__main__":
    unittest.main()
