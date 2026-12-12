"""
THE TIME LIMIT IS CHOSEN BY CALCULATION (task C-757): pcbx/plugin/pcbx_kicad/time_limit.py, its rows, and the box.

* THE ROWS (TheRows): time_limit_rows.json is what its sources give - results/floor.json, the two manifests, the input
  boards (tools/time_limit_rows.py makes it; a board that is not here keeps the connections the file has). A work copy
  holds no results/: there the two cases that read the floor are skipped, said, and the third holds every row against
  the manifests and counts its connections again in its input board;
* THE FLOOR (TheFloor): for every floor row that ended with a board the preselected limit is NOT BELOW the row's own
  time - with the row in the table and with the row taken out of it (the card asks 80 %: it is every row); the owner's
  three boards get one hour to route - under which v1.0.0's floor row ended with a board - and no limit for `all`; the
  small boards get five minutes, not more;
* THE ESTIMATE (TheEstimate): hand-made tables - a row without a board pushes the choice above its limit, a row that
  stopped for another reason says nothing, a board larger than every row gets no limit and says so, `place` says that
  place alone was not measured, no size and a command without a limit give None; the sentence, word for word; what is
  read of a board object;
* THE BOX (TheBox; needs KiCad): `action._ask_time` in KiCad's own Python, the choice box BUILT AND NEVER SHOWN - on the
  benchmark's smallest board `5 minutes` is preselected and the sentence stands in the box, its four choices stay; on a
  board that answers nothing the box is as it always was (20 minutes, no sentence); what pcbnew counts on two real
  boards is what the rows hold for them.

NOT TESTED, and said: the box on a person's screen; a run of the engine under the preselected limit (the rows are
v1.0.0's floor, measured once on one PC).
"""
import importlib.util
import json
import unittest
from pathlib import Path

from pcbx import kicad

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "pcbx" / "plugin"
PACKAGE = PLUGIN / "pcbx_kicad"


def by_file(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


time_limit = by_file("pcbx_kicad_time_limit_under_test", PACKAGE / "time_limit.py")
rows_tool = by_file("time_limit_rows_under_test", ROOT / "tools" / "time_limit_rows.py")
STORED = json.loads((PACKAGE / "time_limit_rows.json").read_text(encoding="utf-8"))
ROWS = STORED["rows"]
OWNERS = ("h743_fc", "esc_rev1", "foc_g431")


def row_of(name):
    return next(row for row in ROWS if row["row"] == name)


NO_FLOOR_HERE = ("results/floor.json is not in this folder (a work copy holds no results/): there the rows are held against it by "
                 "`python tools/time_limit_rows.py --check --root <the tree>`")


class TheRows(unittest.TestCase):
    def test_the_file_is_what_its_sources_give(self):
        if not (ROOT / "results" / "floor.json").is_file():
            self.skipTest(NO_FLOOR_HERE)
        document, not_here = rows_tool.make(ROOT, STORED)
        self.assertEqual(document["rows"], ROWS, "run `python tools/time_limit_rows.py` - and read the estimate's numbers again")
        self.assertLessEqual(set(not_here), {"sensor_board.place", "sensor_board.route", "tinytapeout_rp2040.place", "tinytapeout_rp2040.route"},
                             "only the two boards git does not hold may be missing here")

    def test_every_row_of_the_floor_is_there_with_its_seconds_and_its_board(self):
        if not (ROOT / "results" / "floor.json").is_file():
            self.skipTest(NO_FLOOR_HERE)
        floor = json.loads((ROOT / "results" / "floor.json").read_text(encoding="utf-8"))["rows"]
        self.assertEqual(sorted(row["row"] for row in ROWS), sorted(name for name, row in floor.items() if row.get("time_s") is not None))
        for row in ROWS:
            with self.subTest(row=row["row"]):
                self.assertEqual((row["seconds"], row["board"]), (floor[row["row"]]["time_s"], bool(floor[row["row"]]["result"])))

    def test_a_row_has_its_manifests_numbers_and_the_connections_counted_in_its_input_board(self):
        manifest = rows_tool.manifest_rows(ROOT)
        self.assertEqual((len(ROWS), len({row["row"] for row in ROWS})), (51, 51))
        counted = 0
        for row in ROWS:
            with self.subTest(row=row["row"]):
                listed = manifest[row["row"]]
                self.assertEqual(row["command"], "route" if listed["stage"] == "route" else "all", "a place row of the benchmark runs `pcbx all`")
                self.assertEqual((row["parts"], row["layers"], row["limit_s"]), (listed["footprints"], listed["copper_layers"], listed["time_limit_s"]))
                self.assertTrue(row["connections"] >= 1 and row["seconds"] > 0 and isinstance(row["board"], bool), row)
                board = ROOT / listed["input"]
                if board.is_file():
                    counted += 1
                    self.assertEqual(row["connections"], rows_tool.connections_of(board.read_text(encoding="utf-8", errors="replace")))
        self.assertGreaterEqual(counted, 47, "every input board that is in git is counted again here")

    def test_the_connections_are_counted_per_net_its_pads_less_one(self):
        board = "\n".join(['(net 0 "")', '(net 1 "GND")', '(net 2 "A")', '(net 3 "ALONE")',
                           '(pad "1" smd (net 1 "GND"))', '(pad "2" smd (net 1 "GND"))', '(pad "3" smd (net 1 "GND"))',
                           '(pad "1" smd (net 2 "A"))', '(pad "2" smd (net 2 "A"))', '(pad "1" smd (net 3 "ALONE"))',
                           '(pad "4" smd (net 0 ""))', '(pad "5" smd (net 0 ""))', '(segment (net 1))', '(zone (net 1) (net_name "GND"))'])
        self.assertEqual(rows_tool.connections_of(board), 3, "GND: three pads, two connections; A: one; a net of one pad, no net, a track: none")
        self.assertEqual(rows_tool.connections_of(""), 0)


class TheFloor(unittest.TestCase):
    def measured(self, leave_out):
        below, with_a_board = [], [row for row in ROWS if row["board"]]
        for row in with_a_board:
            found = time_limit.estimate(row["command"], row, table=ROWS, leave=row["row"] if leave_out else None)
            if found["seconds"] is not None and found["seconds"] < row["seconds"]:
                below.append((row["row"], row["seconds"], found["label"]))
        return below, len(with_a_board)

    def test_the_preselected_limit_is_not_below_the_rows_own_time(self):
        below, count = self.measured(leave_out=False)
        self.assertEqual(count, 46)
        self.assertEqual(below, [], "the card asks 80 % of the rows: here it is every row")

    def test_nor_where_the_row_itself_is_taken_out_of_the_table(self):
        below, count = self.measured(leave_out=True)
        self.assertLessEqual(len(below), count // 5, "the card's floor: at least 80 %")
        self.assertEqual(below, [], "measured 2026-12-10: 46 of 46 - the module text of time_limit.py says so")

    def test_the_owners_three_boards_get_a_limit_under_which_the_floor_row_ended_with_a_board(self):
        for board in OWNERS:
            route, both = row_of(board + ".route"), row_of(board + ".place")
            with self.subTest(board=board):
                self.assertTrue(route["board"] and both["board"])
                found = time_limit.estimate("route", route, table=ROWS)
                self.assertEqual((found["seconds"], found["label"]), (3600, "1 hour"), found["sentence"])
                self.assertGreaterEqual(found["seconds"], route["seconds"], "v1.0.0's floor row ended with a board in this time")
                self.assertGreater(route["seconds"], 1200, "20 minutes - the box's old choice - was below it")
                for command in ("all", "place"):
                    found = time_limit.estimate(command, both, table=ROWS)
                    self.assertTrue(found["seconds"] is None or found["seconds"] >= both["seconds"], found["sentence"])

    def test_the_small_boards_get_five_minutes_and_the_four_choices_are_all_in_use(self):
        chosen = {}
        for row in ROWS:
            if row["board"]:
                found = time_limit.estimate(row["command"], row, table=ROWS)
                chosen.setdefault(found["label"], []).append(row)
        self.assertEqual(sorted(chosen), sorted(label for _seconds, label in time_limit.LIMITS), "an estimate that always says the same is none")
        for row in ROWS:
            if row["board"] and row["connections"] <= 33:
                with self.subTest(row=row["row"]):
                    self.assertEqual(time_limit.estimate(row["command"], row, table=ROWS)["seconds"], 300)


TABLE = [
    {"row": "a.route", "command": "route", "connections": 100, "parts": 40, "layers": 2, "seconds": 200.0, "limit_s": 1800, "board": True},
    {"row": "b.route", "command": "route", "connections": 120, "parts": 50, "layers": 4, "seconds": 900.0, "limit_s": 1800, "board": True},
    {"row": "c.route", "command": "route", "connections": 130, "parts": 60, "layers": 2, "seconds": 1100.0, "limit_s": 1800, "board": True},
    {"row": "d.route", "command": "route", "connections": 900, "parts": 300, "layers": 4, "seconds": 1860.0, "limit_s": 1800, "board": False},
    {"row": "e.route", "command": "route", "connections": 1000, "parts": 310, "layers": 4, "seconds": 3000.0, "limit_s": 3600, "board": True},
    {"row": "f.route", "command": "route", "connections": 950, "parts": 305, "layers": 4, "seconds": 9.0, "limit_s": 3600, "board": False},
    {"row": "a.place", "command": "all", "connections": 100, "parts": 40, "layers": 2, "seconds": 250.0, "limit_s": 3600, "board": True},
    {"row": "b.place", "command": "all", "connections": 120, "parts": 50, "layers": 4, "seconds": 3900.0, "limit_s": 7200, "board": True},
    {"row": "c.place", "command": "all", "connections": 130, "parts": 60, "layers": 2, "seconds": 20.0, "limit_s": 3600, "board": True},
]


class Pad:
    def __init__(self, code):
        self.code = code

    def GetNetCode(self):
        return self.code


class Board:
    def __init__(self, codes, parts=3, layers=4):
        self.codes, self.parts, self.layers = codes, parts, layers

    def GetPads(self):
        return [Pad(code) for code in self.codes]

    def GetFootprints(self):
        return [object()] * self.parts

    def GetCopperLayerCount(self):
        return self.layers


class TheEstimate(unittest.TestCase):
    def test_the_longest_time_of_the_rows_of_this_size_decides_and_the_sentence_says_it(self):
        found = time_limit.estimate("route", {"connections": 110, "parts": 45, "layers": 2}, table=TABLE)
        self.assertEqual((found["seconds"], found["index"], found["label"]), (1200, 1, "20 minutes"))
        self.assertEqual(found["rows"], ["a.route", "b.route", "c.route"])
        self.assertEqual((found["need_s"], found["low_s"], found["high_s"], found["without_a_board"]), (1100.0, 200.0, 1100.0, 0))
        self.assertEqual(found["sentence"], "This board: 110 connections, 45 parts, 2 copper layers - the 3 benchmark boards of this size took "
                                            "3 to 18 minutes to route: 20 minutes is preselected.")

    def test_a_row_without_a_board_pushes_the_choice_above_its_limit_and_one_that_stopped_for_another_reason_says_nothing(self):
        found = time_limit.estimate("route", {"connections": 950, "parts": 300, "layers": 4}, table=TABLE)
        self.assertEqual(found["rows"], ["d.route", "e.route"], "f.route ended after 9 s of 3600 without a board: no word about time")
        self.assertEqual((found["seconds"], found["without_a_board"]), (3600, 1))
        self.assertIn("the 1 benchmark board of this size took 50 minutes to route, and 1 more had no board after 30 minutes: 1 hour is preselected.",
                      found["sentence"])
        alone = time_limit.estimate("route", {"connections": 900, "parts": 300, "layers": 4}, table=[TABLE[3]])
        self.assertEqual(alone["seconds"], 3600, "more than its 1800 s: the next choice")
        self.assertIn("the 1 benchmark board of this size had no board after 30 minutes: 1 hour is preselected.", alone["sentence"])

    def test_where_an_hour_is_not_enough_it_is_no_limit(self):
        found = time_limit.estimate("all", {"connections": 110, "parts": 45, "layers": 2}, table=TABLE)
        self.assertEqual((found["seconds"], found["index"], found["label"]), (None, 3, "no limit"))
        self.assertIn("took under a minute to 65 minutes to place and route: no limit is preselected.", found["sentence"])

    def test_place_alone_is_read_from_the_rows_of_all_and_says_so(self):
        found = time_limit.estimate("place", {"connections": 110, "parts": 45, "layers": 2}, table=TABLE)
        self.assertEqual(found["rows"], ["a.place", "b.place", "c.place"])
        self.assertIn("to place AND route (place alone was not measured): no limit is preselected.", found["sentence"])

    def test_the_rows_of_this_size_are_those_near_by_connections_or_by_parts_and_at_least_three(self):
        by_parts, within = time_limit.of_this_size("route", {"connections": 400, "parts": 55, "layers": 2}, table=TABLE)
        self.assertEqual(([row["row"] for row in by_parts], within), (["a.route", "b.route", "c.route"], True),
                         "400 connections are near none, 55 parts near three")
        far, within = time_limit.of_this_size("route", {"connections": 300, "parts": 120, "layers": 2}, table=TABLE)
        self.assertEqual(([row["row"] for row in far], within), (["b.route", "c.route", "d.route"], False),
                         "near none by either: the three nearest by connections - of two as near (100 and 900: a factor 3 each) the larger")
        found = time_limit.estimate("route", {"connections": 300, "parts": 120, "layers": 2}, table=TABLE)
        self.assertIn("the 2 benchmark boards nearest in size took 15 to 18 minutes to route, and 1 more had no board after 30 minutes: "
                      "1 hour is preselected.", found["sentence"])
        left, _within = time_limit.of_this_size("route", {"connections": 110, "parts": 45}, table=TABLE, leave="b.route")
        self.assertEqual([row["row"] for row in left], ["a.route", "c.route"], "the row that is left out is not read")

    def test_a_board_larger_than_every_row_gets_no_limit_and_says_so(self):
        found = time_limit.estimate("route", {"connections": 1501, "parts": 2000, "layers": 10}, table=TABLE)
        self.assertEqual((found["seconds"], found["label"], found["rows"]), (None, "no limit", []))
        self.assertEqual(found["sentence"], "This board: 1501 connections, 2000 parts, 10 copper layers - larger than every benchmark board "
                                            "(the largest has 1000 connections): no limit is preselected.")
        self.assertEqual(time_limit.estimate("route", {"connections": 1500, "parts": 2000, "layers": 10}, table=TABLE)["seconds"], 3600)

    def test_nothing_is_said_without_a_size_for_a_command_without_a_limit_or_without_rows(self):
        self.assertIsNone(time_limit.estimate("route", None, table=TABLE))
        self.assertIsNone(time_limit.estimate("check", {"connections": 10, "parts": 5, "layers": 2}, table=TABLE))
        self.assertIsNone(time_limit.estimate("route", {"connections": 10, "parts": 5, "layers": 2}, table=[]))
        empty = time_limit.estimate("route", {"connections": 0, "parts": 0, "layers": 2}, table=TABLE)
        self.assertEqual((empty["seconds"], empty["rows"]), (1200, ["a.route", "b.route", "c.route"]), "a board without a connection: the three smallest rows")
        self.assertIn("nearest in size", empty["sentence"])

    def test_minutes_and_spans_as_the_sentence_says_them(self):
        self.assertEqual([time_limit.minutes(seconds) for seconds in (3, 44, 45, 89, 91, 2593.2)],
                         ["under a minute", "under a minute", "1 minute", "1 minute", "2 minutes", "43 minutes"])
        self.assertEqual(time_limit.span(500, 2593), "8 to 43 minutes")
        self.assertEqual(time_limit.span(20, 50), "up to a minute")
        self.assertEqual(time_limit.span(20, 600), "under a minute to 10 minutes")
        self.assertEqual(time_limit.span(60, 600), "1 to 10 minutes")
        self.assertEqual(time_limit.span(600, 610), "10 minutes")

    def test_what_is_read_of_a_board(self):
        self.assertEqual(time_limit.size_of(Board([1, 1, 1, 2, 2, 3, 0, 0, 0], parts=5, layers=6)),
                         {"connections": 3, "parts": 5, "layers": 6}, "per net its pads less one; a pad without a net and a net of one pad: none")
        self.assertEqual(time_limit.size_of(Board([])), {"connections": 0, "parts": 3, "layers": 4})
        self.assertIsNone(time_limit.size_of(object()), "a board that does not answer: nothing is estimated")
        self.assertIsNone(time_limit.size_of(None))

    def test_the_choices_are_the_boxes_own(self):
        launcher = by_file("pcbx_kicad_launcher_under_test", PACKAGE / "launcher.py")
        self.assertEqual(tuple(time_limit.LIMITS), tuple(launcher.TIME_LIMITS))
        self.assertEqual(sorted(time_limit.MEASURED_AS), sorted(launcher.TIMED), "every command that takes a time limit has rows to be read from")


IN_KICAD = [
    "import sys, json, os",
    "sys.path.insert(0, sys.argv[1])",
    "import wx",
    "app = wx.App(False)",
    "import pcbnew",
    "from pcbx_kicad import action, launcher, time_limit",
    "seen = {'boxes': [], 'a_box': []}",
    "action.wx.MessageBox = lambda *a, **k: seen['a_box'].append(str(a[0]))        # no path here opens a real box",
    "Real = wx.SingleChoiceDialog",
    "class NotShown(Real):                                   # the REAL choice box, built as the button builds it - its modal loop left out",
    "    def __init__(self, parent, message, title, choices):",
    "        Real.__init__(self, parent, message, title, choices)",
    "        self.box = {'message': message, 'title': title, 'choices': list(choices)}",
    "        seen['boxes'].append(self.box)",
    "    def ShowModal(self):",
    "        self.box['selected'] = self.GetSelection()",
    "        self.box['selected_label'] = self.box['choices'][self.GetSelection()]",
    "        return wx.ID_OK",
    "action.wx.SingleChoiceDialog = NotShown",
    "small, other = pcbnew.LoadBoard(sys.argv[2]), pcbnew.LoadBoard(sys.argv[3])",
    "class Bare(object):                                     # a board that answers nothing but its file name",
    "    def GetFileName(self):",
    "        return sys.argv[2]",
    "told = {'sizes': [time_limit.size_of(small), time_limit.size_of(other)], 'answers': []}",
    "for board, command in ((small, 'route'), (small, 'all'), (other, 'route'), (other, 'place'), (Bare(), 'route')):",
    "    told['answers'].append([command, action._ask_time(None, command, time_limit.size_of(board))])",
    "told['answers'].append(['route, no size', action._ask_time(None, 'route')])",
    "handed = []                                              # THE BUTTON hands the open board's size to the box",
    "action._ask_action = lambda parent, board_path: 'route'",
    "action._ask_time = lambda parent, chosen, size=None: handed.append([chosen, size])        # (answers None: Run ends there)",
    "action._start = lambda *a, **k: handed.append(['A RUN WAS STARTED'])",
    "pcbnew.GetBoard = lambda: small",
    "action.PcbxClassicAction().Run()",
    "told['handed'] = handed",
    "told['boxes'], told['a_box'], told['limits'] = seen['boxes'], seen['a_box'], [list(pair) for pair in launcher.TIME_LIMITS]",
    "print(json.dumps(told))",
]
SMALL = ("synth_led_2layer.route", ROOT / "bench" / "boards" / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb")
OTHER = ("public_rp2040_minimal.place", ROOT / "bench" / "boards" / "public_rp2040_minimal" / "place" / "RP2040_minimal.kicad_pcb")


class TheBox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        out = kicad.run_python("\n".join(IN_KICAD), [str(PLUGIN), str(SMALL[1]), str(OTHER[1])], timeout=600)
        cls.told = json.loads(out.strip().splitlines()[-1])

    def test_what_pcbnew_counts_on_a_real_board_is_what_the_rows_hold(self):
        for (name, _path), size in zip((SMALL, OTHER), self.told["sizes"]):
            row = row_of(name)
            with self.subTest(board=name):
                self.assertEqual(size, {"connections": row["connections"], "parts": row["parts"], "layers": row["layers"]})
        self.assertEqual(self.told["sizes"][0], {"connections": 9, "parts": 7, "layers": 2})

    def test_the_box_preselects_the_limit_the_board_needs_and_says_why(self):
        boxes, answers = self.told["boxes"], self.told["answers"]
        self.assertEqual(len(boxes), 6)
        labels = [label for _seconds, label in self.told["limits"]]
        for box in boxes:
            self.assertEqual((box["title"], box["choices"]), ("pcbx", labels), "the four choices stay, in their order")
        small = time_limit.estimate("route", row_of(SMALL[0]), table=ROWS)
        self.assertEqual((boxes[0]["selected"], boxes[0]["selected_label"]), (0, "5 minutes"))
        self.assertEqual(answers[0], ["route", [300]], "OK on the box as it opens gives the preselected limit")
        said = " ".join(boxes[0]["message"].split())
        self.assertIn(small["sentence"], said, "the sentence stands in the box (wrapped)")
        self.assertTrue(said.startswith("pcbx route stops cleanly at the time limit and writes the best state it reached. This board: 9 connections, "
                                        "7 parts, 2 copper layers - the "), said)
        self.assertTrue(said.endswith(": 5 minutes is preselected. How long may it work?"), said)
        self.assertLessEqual(max(len(line) for line in boxes[0]["message"].splitlines()), 100, "no line of the box is wider than the wrap")
        for number, (name, command) in ((1, (SMALL[0], "all")), (2, (OTHER[0], "route")), (3, (OTHER[0], "place"))):
            found = time_limit.estimate(command, row_of(name), table=ROWS)
            with self.subTest(box=number):
                self.assertEqual((boxes[number]["selected"], boxes[number]["selected_label"]), (found["index"], found["label"]))
                self.assertEqual(answers[number], [command, [found["seconds"]]])
                self.assertIn(found["sentence"], " ".join(boxes[number]["message"].split()))
        self.assertIn("place alone was not measured", boxes[3]["message"])

    def test_on_a_board_that_answers_nothing_and_without_a_size_the_box_is_as_it_always_was(self):
        for number, name in ((4, "route"), (5, "route, no size")):
            box, answer = self.told["boxes"][number], self.told["answers"][number]
            with self.subTest(box=name):
                self.assertEqual(box["message"], "pcbx route stops cleanly at the time limit and writes the best state it reached.\n\n"
                                                 "How long may it work?")
                self.assertEqual((box["selected"], box["selected_label"], answer), (1, "20 minutes", [name, [1200]]))
        self.assertEqual(self.told["a_box"], [], "no message box was asked for")

    def test_the_button_hands_the_open_boards_size_to_the_box(self):
        self.assertEqual(self.told["handed"], [["route", {"connections": 9, "parts": 7, "layers": 2}]],
                         "Run() reads the size of the board it holds - once - and the box that was closed starts no run")


if __name__ == "__main__":
    unittest.main()
