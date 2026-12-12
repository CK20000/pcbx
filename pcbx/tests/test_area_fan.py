"""
THE FAN FIRST - the bundle escape for an AREA's exits (task A-112; pcbx.area.prove behind V2-BUNDLE-ESCAPE).

  * `_fan_first` ON A BOARD (the benchmark's place input public_devobordo: an RP2040 in QFN-56 at 0.4 mm, alone in a
    drawn area): every tip of the fan IS its net's exit - on the area's edge, `by: "bundle"`, in the pins' order, its
    copper ended ON the exit's point (pcbx.route.confined finds such an exit reached without a search); every other
    net that leaves has an exit `by: "router"` beside them, and a net the fan could not serve carries the fan's
    reason; one exit a net; the pins hold their gaps; a way out that is reserved falls to the router with the reason;
    `_fans_off` takes exactly the fan's copper and the board's undo brings it back; the same input, the same copper;
  * ONE MORE ATTEMPT, NEVER INSTEAD (`_the_fan_once_more`, asked with stand-ins for the proofs): THE ONE RULE OF
    EVERY TRY decides (D-077, pcbx.area.tries.stands) - the attempt with FEWER failing rows stands, and only where
    KiCad's DRC counts no type of error more on its board than on the board without the fan, both asked after their
    own mends; a tie stands without the fan and the model is taken back; no pin for the fan - nothing is tried; too
    little time - said, not tried; the switch off - the proof is what it was;
  * WHAT THE PROOF SAYS (`Proof.as_dict`): `fan` - null without one -, the rounds of an attempt with the fan marked.
"""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import LineString, Point, box

from pcbx import bundle, improve
from pcbx.area import Area
from pcbx.area import pins as pins_module
from pcbx.area import prove as prove_module
from pcbx.place.model import Model
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
DEVOBORDO = ROOT / "bench" / "boards" / "public_devobordo" / "place" / "devboard.kicad_pro"
BOX = [(41.2, 70.1), (54.2, 70.1), (54.2, 83.1), (41.2, 83.1)]     # 3 mm round the pads of U1 (44.26 .. 51.14, 73.16 .. 80.04)
_ENV_BEFORE = {}


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [bundle.SWITCH]))


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]


class TestTheFanFirstOnABoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pcbx.area import place as place_module
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.ready = place_module.prepare(Project.open(DEVOBORDO).copy_to(Path(cls.folder.name) / "work"))
        cls.model = Model.open(cls.ready.project, classes=cls.ready.classes)
        cls.area = Area("mcu", BOX, ["F.Cu", "B.Cu"], ["U1"])
        cls.ring = LineString(list(cls.area.shape().exterior.coords))
        cls.base = cls.model.mark()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        self.model.take_back(self.base)                                   # every test: the board as it was read
        self.model.touch()
        self.lines = []

    def exits(self, only=None, fixed=None):
        return pins_module.exits_of(self.model.board, self.area, self.ready.rules, self.ready.classes, self.ready.layer_plan,
                                    edge_clearance_mm=self.model.edge_clearance, only=only, fixed=fixed)

    def fan(self, closed=None, earlier=(), seed="the test"):
        self.model.board.seed_uuids(seed)
        return prove_module._fan_first(self.ready.project, self.model, self.area, {"U1"}, self.exits(), earlier,
                                       self.ready.rules, self.ready.classes, self.ready.layer_plan, closed, self.exits,
                                       self.lines.append, "area mcu")

    def test_every_tip_is_its_nets_exit_on_the_edge_in_the_pins_order(self):
        usual = self.exits()
        tracks_before = len(self.model.board.tracks)
        found, fan = self.fan()
        by_fan = [pin for pin in found["pins"] if pin.get("by") == "bundle"]
        self.assertEqual(fan["pins"], len(by_fan))
        self.assertGreaterEqual(len(by_fan), 30)                           # the RP2040's signal pins (43 leave the part)
        self.assertEqual(len(fan["parts"]), 1)
        result = fan["parts"][0]
        self.assertEqual((result["ref"], result["mode"], result["order_kept"]), ("U1", "bundle", True))
        self.assertEqual({tip["ends"] for tip in result["tips"]}, {"edge"})
        self.assertEqual(result["vias"], [])                              # a tip ends ON the edge, never on a via here
        tips = {tip["net"]: tip for tip in result["tips"]}
        stubs = {stub["net"]: stub for stub in result["stubs"]}
        self.assertEqual(sorted(pin["net"] for pin in by_fan), sorted(tips))
        for pin in by_fan:
            at = Point(pin["at"])
            self.assertLessEqual(self.ring.distance(at), 1e-4, pin)       # ON the edge
            self.assertAlmostEqual(pin["slot"], self.ring.project(Point(tips[pin["net"]]["at"])), places=9)
            self.assertEqual((pin["kind"], pin["from"], pin["layer"]), ("track", tips[pin["net"]]["pad"], tips[pin["net"]]["layer"]))
            # its copper ends ON the exit's point: what pcbx.route.confined calls reached without a search
            end = stubs[pin["net"]]["points"][-1]
            self.assertLessEqual(at.distance(Point(end)), 1e-4, pin)
            self.assertEqual(pin["width_mm"], stubs[pin["net"]]["width_mm"])
            self.assertAlmostEqual(pin["need_mm"], pin["width_mm"] + pin["clearance_mm"], places=4)
        # the copper is on the model's board, and nothing else was added
        self.assertEqual(len(self.model.board.tracks) - tracks_before, sum(len(stub["uuids"]) for stub in result["stubs"]))
        self.assertEqual(len(self.model.board.vias), 0)
        # ONE exit a net, and every net the usual reading gave an exit still has one or says why not
        nets = [pin["net"] for pin in found["pins"]]
        self.assertEqual(len(nets), len(set(nets)))
        told = set(nets) | {entry["net"] for entry in found["unserved"]} | {entry["net"] for entry in found.get("by_region") or []}
        self.assertEqual({pin["net"] for pin in usual["pins"]} - told, set())
        self.assertEqual({pin.get("by") for pin in found["pins"]} - {"bundle", "router"}, set())
        # the pins hold their gaps (a tip lies where its copper ends: the last digit of a place is the slack)
        self.assertEqual(pins_module.gaps_hold(found["pins"], found["edge_mm"], pins_module.PLACE_MM), [])
        # along every side the exits stand in the order of their pads
        for side in ("left", "right", "top", "bottom"):
            row = [stub for stub in result["stubs"] if stub["points"] and self._side(stub) == side]
            along = 1 if side in ("left", "right") else 0
            starts = [stub["points"][0][along] for stub in row]
            ends = [stub["points"][-1][along] for stub in row]
            self.assertEqual([index for index, _value in sorted(enumerate(starts), key=lambda item: item[1])],
                             [index for index, _value in sorted(enumerate(ends), key=lambda item: item[1])], side)
        self.assertTrue(any("bundle escape of U1" in line for line in self.lines))

    @staticmethod
    def _side(stub):
        (x0, y0), (x1, y1) = stub["points"][0], stub["points"][-1]
        if abs(x1 - x0) >= abs(y1 - y0):
            return "right" if x1 > x0 else "left"
        return "bottom" if y1 > y0 else "top"

    def test_a_net_the_fan_cannot_serve_falls_to_the_router_with_the_reason(self):
        _found, free = self.fan()
        first = free["parts"][0]["tips"][0]                                # a pin the fan gives where nothing is reserved
        self.model.take_back(self.base)
        self.model.touch()
        pad_at = next(stub["points"][0] for stub in free["parts"][0]["stubs"] if stub["net"] == first["net"])
        middle = ((pad_at[0] + first["at"][0]) / 2.0, (pad_at[1] + first["at"][1]) / 2.0)
        closed = [{"layer": None, "polygon": box(middle[0] - 0.05, middle[1] - 0.05, middle[0] + 0.05, middle[1] + 0.05)}]
        found, fan = self.fan(closed=closed)
        left = {row["net"]: row["reason"] for row in fan["left"]}
        self.assertIn(first["net"], left)
        self.assertIn("reserved", left[first["net"]])
        self.assertNotIn(first["net"], {tip["net"] for tip in fan["parts"][0]["tips"]})
        pin = next((entry for entry in found["pins"] if entry["net"] == first["net"]), None)
        if pin is not None:                                                # the edge has room beside the fan: the router's
            self.assertEqual((pin["by"], pin["fan"]), ("router", left[first["net"]]))
        else:                                                              # ... or it says that it has none
            self.assertIn(first["net"], {entry["net"] for entry in found["unserved"]})
        self.assertEqual(fan["pins"], free["pins"] - 1)
        self.assertEqual(pins_module.gaps_hold(found["pins"], found["edge_mm"], pins_module.PLACE_MM), [])

    def test_fans_off_takes_exactly_the_fan_and_the_undo_brings_it_back(self):
        before = len(self.model.board.tracks)
        mark = self.model.mark()
        _found, fan = self.fan()
        laid = len(self.model.board.tracks) - before
        self.assertGreater(laid, 0)
        stood = SimpleNamespace(with_fan=True, fan=fan)
        without = SimpleNamespace(with_fan=False, fan=dict(fan, stands=False))      # a fan that was tried and taken back
        again = self.model.mark()
        self.assertEqual(prove_module._fans_off(self.model, [without]), 0)          # ... has no copper to take
        self.assertEqual(prove_module._fans_off(self.model, [without, stood]), laid)
        self.assertEqual(len(self.model.board.tracks), before)
        self.assertEqual(prove_module._fans_off(self.model, [stood]), 0)            # gone is gone
        self.model.take_back(again)                                                 # the step is taken back: the fan stands
        self.assertEqual(len(self.model.board.tracks), before + laid)
        self.model.take_back(mark)
        self.assertEqual(len(self.model.board.tracks), before)

    def test_a_second_fan_takes_the_first_one_off(self):
        """A grown attempt: the fan of the attempt it stands on goes, and the new one is laid from nothing."""
        before = len(self.model.board.tracks)
        _found, first = self.fan()
        laid = len(self.model.board.tracks) - before
        found, second = self.fan(earlier=[SimpleNamespace(with_fan=True, fan=first)], seed="the test, again")
        self.assertEqual(len(self.model.board.tracks) - before, laid)               # not twice
        self.assertEqual(second["pins"], first["pins"])
        self.assertEqual([tip["at"] for tip in second["parts"][0]["tips"]], [tip["at"] for tip in first["parts"][0]["tips"]])

    def test_the_same_input_gives_the_same_copper(self):
        _found, first = self.fan()
        uuids = [uuid for stub in first["parts"][0]["stubs"] for uuid in stub["uuids"]]
        self.model.take_back(self.base)
        self.model.touch()
        found, second = self.fan()
        self.assertEqual([uuid for stub in second["parts"][0]["stubs"] for uuid in stub["uuids"]], uuids)
        self.assertEqual([stub["points"] for stub in second["parts"][0]["stubs"]],
                         [stub["points"] for stub in first["parts"][0]["stubs"]])
        self.assertEqual(len(uuids), len(set(uuids)))

    def test_an_area_whose_parts_have_no_tight_side_gets_no_fan(self):
        area = Area("plug", [(38.2, 48.1), (57.2, 48.1), (57.2, 60.1), (38.2, 60.1)], ["F.Cu", "B.Cu"], [])
        usual = pins_module.exits_of(self.model.board, area, self.ready.rules, self.ready.classes, self.ready.layer_plan,
                                     edge_clearance_mm=self.model.edge_clearance)
        before = len(self.model.board.tracks)
        found, fan = prove_module._fan_first(self.ready.project, self.model, area, set(), usual, (), self.ready.rules,
                                             self.ready.classes, self.ready.layer_plan, None, None, self.lines.append, "area plug")
        self.assertIs(found, usual)
        self.assertIsNone(fan)
        self.assertEqual(len(self.model.board.tracks), before)

    def test_what_the_proof_tells_of_it(self):
        _found, fan = self.fan()
        told = prove_module._fan_told(dict(fan, tried=True, name="fan", stood="fan", failing=[17, 3], errors=[15, 14],
                                           more={}, why="fewer, and no error more", said="it stands"))
        self.assertEqual((told["switch"], told["exits"], told["tried"], told["stood"]), (bundle.SWITCH, fan["pins"], True, "fan"))
        self.assertEqual((told["name"], told["failing"], told["errors"], told["more"], told["why"], told["said"]),
                         ("fan", [17, 3], [15, 14], {}, "fewer, and no error more", "it stands"))
        self.assertNotIn("stands", told)                                    # the record of a try, as every try's
        self.assertEqual([part["ref"] for part in told["parts"]], ["U1"])
        self.assertEqual(told["parts"][0]["tips"], {"via": 0, "edge": fan["pins"]})
        self.assertEqual(told["left"], fan["left"])
        import json
        json.dumps(told)                                                   # JSON-ready: no pad object, no shape
        self.assertNotIn("waiting", told)                                  # ... and no pad waits in either attempt
        with_waits = prove_module._fan_told(dict(fan, tried=True, name="fan", stood="plain", failing=[17, 16],
                                                 waiting=[0, 3], errors=[None, None], more={}, why="not fewer",
                                                 said="taken back"))
        self.assertEqual((with_waits["failing"], with_waits["waiting"]), ([17, 16], [0, 3]))     # D-087: the JSON has both
        json.dumps(with_waits)
        self.assertIsNone(prove_module._fan_told(None))


def stand_in(failing: int, **more):
    """A proof as `_the_fan_once_more` reads one."""
    values = {"given": SimpleNamespace(id="x"), "area": "the area", "grow": 0, "earlier": [], "fan": None,
              "with_fan": False, "rounds": [{"seconds": 10.0}], "waits": [],
              "failing": [{"net": f"N{number}", "tried": ["a nudge"]} for number in range(failing)]}
    values.update(more)
    return SimpleNamespace(**values)


def waiting(*pads_of_a_net):
    """The `waits` of a proof: one net a number, that many pads of it waiting for their via."""
    return [{"net": f"P{number}", "pads": [f"C{number}.{pad}" for pad in range(count)], "of": count, "why": "..."}
            for number, count in enumerate(pads_of_a_net)]


class OneMoreAttempt(unittest.TestCase):
    """`_the_fan_once_more` with stand-ins for the proofs, the model and the attempt (no test of its own)."""

    def setUp(self):
        self.taken_back = []
        self.seeds = []
        self.model = SimpleNamespace(mark=lambda: 7, take_back=self.taken_back.append, touch=lambda: None,
                                     board=SimpleNamespace(seed_uuids=self.seeds.append))
        self.said = []
        self.fan = {"parts": [{"ref": "U1"}], "pins": 30, "left": []}

    def once_more(self, first, after, time_limit_s=None, began=0.0, kicad_says=None):
        self.calls = []

        def attempt(now, step, earlier, with_fan=False):
            self.calls.append((now, step, list(earlier), with_fan))
            return after

        return prove_module._the_fan_once_more(first, attempt, self.model, time_limit_s, began, self.said.append,
                                               kicad_says)


class TestOneMoreAttemptNeverInstead(OneMoreAttempt):
    def test_fewer_failing_rows_with_the_fan_and_it_stands(self):
        first = stand_in(17)
        after = stand_in(3, fan=dict(self.fan), with_fan=True, earlier=[first])
        stands = self.once_more(first, after)
        self.assertIs(stands, after)
        self.assertEqual(self.calls, [("the area", 0, [first], True)])     # on the same ground, on what `first` left
        self.assertEqual(self.taken_back, [])                              # its copper and its nudges stand
        self.assertEqual(self.seeds, ["area x: the fan first"])            # the same input, the same uuids
        fan = stands.fan
        self.assertEqual((fan["tried"], fan["name"], fan["stood"], fan["failing"], fan["pins"]), (True, "fan", "fan", [17, 3], 30))
        self.assertEqual((fan["errors"], fan["more"]), ([None, None], {}))  # no KiCad here: the rows alone decide
        self.assertIn("the bundle escape stands - 30 exits by the fan of U1: 3 connections fail where 17 fail without it",
                      fan["said"])
        self.assertTrue(all(entry["tried"] == ["a nudge", fan["said"]] for entry in stands.failing))
        self.assertIsNone(first.fan)

    def test_nothing_open_with_the_fan(self):
        first = stand_in(4)
        stands = self.once_more(first, stand_in(0, fan=dict(self.fan), with_fan=True))
        self.assertEqual((stands.fan["stood"], stands.fan["failing"]), ("fan", [4, 0]))
        self.assertIn("0 connections fail where 4 fail without it", stands.fan["said"])

    def test_a_tie_stands_without_the_fan_and_the_model_is_taken_back(self):
        for with_the_fan in (17, 20):
            self.taken_back.clear()
            first = stand_in(17)
            after = stand_in(with_the_fan, fan=dict(self.fan), with_fan=True)
            stands = self.once_more(first, after)
            self.assertIs(stands, first)
            self.assertEqual(self.taken_back, [7])                         # to the mark before the fan
            fan = first.fan
            self.assertEqual((fan["tried"], fan["stood"], fan["failing"]), (True, "plain", [17, with_the_fan]))
            self.assertIn(f"with it {with_the_fan} connections fail, without it 17: not fewer - taken back", fan["said"])
            self.assertTrue(all(entry["tried"] == ["a nudge", fan["said"]] for entry in first.failing))
            self.assertFalse(first.with_fan)                               # a grown attempt goes on without a fan

    def test_the_pads_that_wait_for_a_via_count_with_the_failing_rows(self):
        # D-087: the one count is the area's OPEN NEEDS. A fan that only turns failing rows into waiting pads gains
        # nothing ...
        first = stand_in(5)
        after = stand_in(3, fan=dict(self.fan), with_fan=True, waits=waiting(1, 1))
        stands = self.once_more(first, after)
        self.assertIs(stands, first)
        self.assertEqual(self.taken_back, [7])
        self.assertEqual((first.fan["stood"], first.fan["failing"], first.fan["waiting"]), ("plain", [5, 3], [0, 2]))
        self.assertIn("with it 5 open needs (3 failing, 2 waiting for their via), without it 5 open needs (5 failing, "
                      "0 waiting for their via): not fewer - taken back", first.fan["said"])
        # ... and one that leaves fewer rows AND fewer waiting pads is counted for all of it
        self.taken_back.clear()
        first = stand_in(4, waits=waiting(3))
        after = stand_in(4, fan=dict(self.fan), with_fan=True, waits=waiting(1))
        stands = self.once_more(first, after)
        self.assertIs(stands, after)                                       # 4 + 1 against 4 + 3: by rows alone a tie
        self.assertEqual((after.fan["stood"], after.fan["failing"], after.fan["waiting"]), ("fan", [4, 4], [3, 1]))
        self.assertIn("5 open needs (4 failing, 1 waiting for its via) where 7 open needs (4 failing, 3 waiting for "
                      "their via) stand without it", after.fan["said"])
        # where no pad waits in either attempt the record and its sentence are what they were
        first = stand_in(17)
        stands = self.once_more(first, stand_in(3, fan=dict(self.fan), with_fan=True))
        self.assertNotIn("waiting", stands.fan)

    def test_no_pin_for_the_fan_and_nothing_is_tried(self):
        first = stand_in(5)
        stands = self.once_more(first, None)                               # `attempt` gives None: the fan has no pin
        self.assertIs(stands, first)
        self.assertEqual((first.fan, self.taken_back), (None, [7]))
        self.assertEqual([entry["tried"] for entry in first.failing], [["a nudge"]] * 5)

    def test_too_little_time_is_said_and_not_tried(self):
        first = stand_in(5)
        with mock.patch.object(prove_module.time, "perf_counter", return_value=95.0):
            stands = self.once_more(first, stand_in(0, fan=dict(self.fan), with_fan=True), time_limit_s=100.0, began=0.0)
        self.assertIs(stands, first)
        self.assertEqual((self.calls, self.taken_back), ([], []))          # 5 s are left, a route took 10
        self.assertEqual((first.fan["tried"], first.fan["stood"], first.fan["failing"]), (False, "plain", [5, None]))
        self.assertIn("was not tried", first.fan["said"])
        self.assertFalse(any(character.isdigit() for character in first.fan["said"]))    # no clock in a result
        self.assertTrue(any("5 s are left" in line for line in self.said))                # ... the log has the seconds
        self.assertNotIn("waiting", first.fan)
        first = stand_in(5, waits=waiting(2, 1))                           # D-087: the pads that wait without it are named
        with mock.patch.object(prove_module.time, "perf_counter", return_value=95.0):
            self.once_more(first, stand_in(0, fan=dict(self.fan), with_fan=True), time_limit_s=100.0, began=0.0)
        self.assertEqual((first.fan["failing"], first.fan["waiting"]), ([5, None], [3, None]))

    def test_with_the_switch_off_the_proof_is_what_it_was(self):
        first = stand_in(5)
        real = improve.on
        with mock.patch.object(improve, "on", side_effect=lambda change: False if change == bundle.SWITCH else real(change)):
            stands = self.once_more(first, stand_in(0, fan=dict(self.fan), with_fan=True))
        self.assertIs(stands, first)
        self.assertEqual((self.calls, first.fan, self.taken_back, self.seeds), ([], None, [], []))


class TestKiCadDecidesToo(OneMoreAttempt):
    """Fewer failing rows AND no type of error more by KiCad's DRC than the board without the fan, BOTH boards asked
    after their own mends - else the fan is taken back (D-077: the one rule of every try, pcbx.area.tries.stands)."""

    def judge(self, with_fan, without):
        self.asked = []

        def kicad_says(proof, tag):
            self.asked.append((proof, tag))
            return with_fan if tag == "with_the_fan" else without

        return kicad_says

    def pair(self):
        first = stand_in(17)
        return first, stand_in(3, fan=dict(self.fan), with_fan=True, earlier=[first])

    def test_no_type_more_and_the_fan_stands_both_boards_asked(self):
        first, after = self.pair()
        stands = self.once_more(first, after, kicad_says=self.judge({"added": {}, "errors": [19, 52], "exits_dangling": [1] * 38},
                                                                    {"added": {}, "errors": [19, 15]}))
        self.assertIs(stands, after)
        self.assertEqual(self.asked, [(first, "without_the_fan"), (after, "with_the_fan")])   # the plain board first
        self.assertEqual(self.taken_back, [])
        self.assertEqual((after.fan["stood"], after.fan["failing"], after.fan["errors"], after.fan["more"]),
                         ("fan", [17, 3], [15, 14], {}))
        self.assertIn("3 connections fail where 17 fail without it, and KiCad's DRC counts no error more on its board",
                      after.fan["said"])

    def test_an_error_more_than_without_the_fan_and_it_is_taken_back(self):
        first, after = self.pair()
        stands = self.once_more(first, after, kicad_says=self.judge({"added": {"starved_thermal": [2, 3]}}, {"added": {}}))
        self.assertIs(stands, first)
        self.assertEqual(self.taken_back, [7])
        fan = first.fan
        self.assertEqual((fan["tried"], fan["stood"], fan["failing"], fan["more"]),
                         (True, "plain", [17, 3], {"starved_thermal": [2, 3]}))
        self.assertIn("3 connections fail where 17 fail without it, but KiCad's DRC counts more errors on its board: "
                      "starved_thermal 3 where the plain one has 2 - taken back", fan["said"])
        self.assertTrue(all(entry["tried"][-1] == fan["said"] for entry in first.failing))

    def test_a_relief_the_board_without_the_fan_cures_and_the_fans_does_not(self):
        # neither board adds to the input - the fan's has one starved relief more than the other AFTER ITS MEND: it falls
        first, after = self.pair()
        stands = self.once_more(first, after, kicad_says=self.judge({"added": {}, "removed": {"starved_thermal": [6, 3]}},
                                                                    {"added": {}, "removed": {"starved_thermal": [6, 2]}}))
        self.assertIs(stands, first)
        self.assertEqual(first.fan["more"], {"starved_thermal": [2, 3]})

    def test_as_many_as_without_the_fan_is_no_error_more(self):
        first, after = self.pair()
        both = {"added": {"clearance": [0, 2]}}
        stands = self.once_more(first, after, kicad_says=self.judge(both, {"added": {"clearance": [0, 2], "shorting_items": [0, 1]}}))
        self.assertIs(stands, after)
        self.assertEqual(len(self.asked), 2)

    def test_more_of_a_type_both_boards_added(self):
        first, after = self.pair()
        stands = self.once_more(first, after, kicad_says=self.judge({"added": {"clearance": [0, 4]}}, {"added": {"clearance": [0, 3]}}))
        self.assertIs(stands, first)
        self.assertIn("clearance 4 where the plain one has 3", first.fan["said"])

    def test_kicad_cannot_be_asked_and_the_fan_does_not_stand(self):
        first, after = self.pair()
        self.assertIs(self.once_more(first, after, kicad_says=self.judge(None, {"added": {}})), first)
        self.assertIn("KiCad's DRC gave no count for one of the two boards", first.fan["said"])
        self.assertEqual(self.taken_back, [7])
        first, after = self.pair()
        self.taken_back.clear()
        self.assertIs(self.once_more(first, after, kicad_says=self.judge({"added": {}}, None)), first)
        self.assertEqual(self.asked, [(first, "without_the_fan")])         # no count for the plain board: the other is not asked
        self.assertEqual(self.taken_back, [7])

    def test_kicad_is_not_asked_where_the_rows_are_no_fewer(self):
        first = stand_in(17)
        after = stand_in(17, fan=dict(self.fan), with_fan=True)
        self.assertIs(self.once_more(first, after, kicad_says=self.judge({"added": {}}, None)), first)
        self.assertEqual(self.asked, [])

    def test_the_choice_is_the_one_comparison_of_every_try(self):
        first, after = self.pair()
        seen = {}

        def stands(name, plain_failing, tried_failing, errors=None, waiting=(0, 0)):
            seen.update(name=name, counts=(plain_failing, tried_failing), errors=errors, waiting=tuple(waiting))
            return {"stood": "plain", "failing": [plain_failing, tried_failing], "errors": [None, None], "more": {},
                    "why": "the one rule said so"}

        with mock.patch.object(prove_module.tries_module, "stands", side_effect=stands):
            self.assertIs(self.once_more(first, after, kicad_says=self.judge({"added": {}}, {"added": {}})), first)
        self.assertEqual((seen["name"], seen["counts"], seen["waiting"]), ("fan", (17, 3), (0, 0)))    # D-087: rows and pads
        self.assertEqual((seen["errors"][0](), seen["errors"][1]()), ({"added": {}}, {"added": {}}))
        self.assertEqual(self.asked, [(first, "without_the_fan"), (after, "with_the_fan")])
        self.assertIn("the one rule said so - taken back", first.fan["said"])
        with mock.patch.object(prove_module.tries_module, "stands", side_effect=stands):
            self.once_more(*self.pair())                                    # without KiCad: no errors are handed on
        self.assertIsNone(seen["errors"])
        first = stand_in(5, waits=waiting(2))                              # D-087: the pads that wait in each attempt go with them
        with mock.patch.object(prove_module.tries_module, "stands", side_effect=stands):
            self.once_more(first, stand_in(5, fan=dict(self.fan), with_fan=True, waits=waiting(1, 3)))
        self.assertEqual((seen["counts"], seen["waiting"]), ((5, 5), (2, 4)))


class TestKiCadIsAskedAboutAnAttemptsBoard(unittest.TestCase):
    """`_kicads_word_of_an_attempt`: the question of every try (pcbx.area.prove `_kicads_word_of_a_round`, tested in
    test_area_tries.py) with the attempt's own board, the result of its standing round and its pins."""

    def test_the_attempts_board_its_standing_result_and_its_pins(self):
        seen = {}

        def word_of_a_round(project, area, pins, classes, rules, layer_plan, say):
            seen.update(project=project, area=area, pins=pins, classes=classes, rules=rules, layer_plan=layer_plan, say=say)

            def errors_of(board, result, folder):
                seen.update(board=board, result=result, folder=folder)
                return {"added": {}, "removed": {"starved_thermal": [3, 2]}}

            return errors_of

        pins = [{"net": "A", "layer": "F.Cu", "at": [1.0, 2.0]}]
        one = SimpleNamespace(found={"pins": pins}, board="the attempt's board", result={"exits": [], "open": []})
        said = []
        with mock.patch.object(prove_module, "_kicads_word_of_a_round", side_effect=word_of_a_round):
            answer = prove_module._kicads_word_of_an_attempt("the project", "the area", one, Path("work") / "judged" / "with_the_fan",
                                                            {"classes": 1}, {"rules": 1}, {"plan": 1}, said.append)
        self.assertEqual(answer, {"added": {}, "removed": {"starved_thermal": [3, 2]}})
        self.assertEqual((seen["project"], seen["area"], seen["pins"]), ("the project", "the area", pins))
        self.assertEqual((seen["classes"], seen["rules"], seen["layer_plan"]), ({"classes": 1}, {"rules": 1}, {"plan": 1}))
        self.assertEqual((seen["board"], seen["result"], seen["folder"]),
                         ("the attempt's board", one.result, Path("work") / "judged" / "with_the_fan"))
        self.assertEqual(one.board, "the attempt's board")                 # the attempt's board is not changed by the question


class TestWhatTheProofSays(unittest.TestCase):
    def proof(self, fan=None, earlier=()):
        found = {"pins": [], "unserved": [], "budget": {}, "edge_mm": 48.0, "nets": {}}
        rounds = [{"number": 1, "seconds": 0.0, "nudges": [], "open": 0, "exits_missed": 0,
                   "result": {"open": [], "exits": [], "totals": {}}}]
        return prove_module.Proof(Area("x", BOX, ["F.Cu", "B.Cu"], []), None, None, found, rounds, 1, 0.0, [], [],
                                  fan=fan, earlier=earlier)

    def test_without_a_fan_the_key_is_null_and_no_round_is_marked(self):
        data = self.proof().as_dict()
        self.assertIsNone(data["fan"])
        self.assertEqual([sorted(entry) for entry in data["rounds"]],
                         [["exits_missed", "grow", "nudges_made", "nudges_tried", "open", "round", "stands"]])

    def test_the_rounds_of_the_attempt_with_the_fan_are_marked(self):
        first = self.proof()
        fan = {"parts": [], "pins": 4, "left": [{"net": "A", "pad": "U1.3", "reason": "its way out as a bundle is not free"}],
               "tried": True, "name": "fan", "stood": "fan", "failing": [6, 0], "errors": [None, None], "more": {},
               "why": "fewer", "said": "it stands"}
        data = self.proof(fan=fan, earlier=[first]).as_dict()
        self.assertEqual([entry.get("fan") for entry in data["rounds"]], [None, True])
        self.assertEqual([entry["stands"] for entry in data["rounds"]], [False, True])
        self.assertEqual((data["fan"]["exits"], data["fan"]["stood"], data["fan"]["failing"], data["fan"]["left"]),
                         (4, "fan", [6, 0], fan["left"]))
        self.assertNotIn("thermal_reliefs", data)                           # the COMMAND mends the board that stands (A-117)
        self.assertEqual(data["fan"]["switch"], bundle.SWITCH)


if __name__ == "__main__":
    unittest.main()
