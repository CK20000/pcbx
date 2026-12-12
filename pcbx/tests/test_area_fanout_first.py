"""
THE FAN-OUT FIRST AS ONE MORE TRY OF A ROUND (task A-107; D-077, D-087 and the ruling of 2026-12-08 06:42;
BUILDER-B's pcbx.fanout.first.for_the_proof, B-303). Without KiCad, without a router and without the fan-out's own
code:

  * pcbx.area.tries.Try has two names more, for a try that is not only a switch of the router: `before(board)` -
    what it LAYS FIRST, on the round's fresh board, inside its `routing()`, right before that board is routed; where
    the try stood it is laid again on the fresh board of every later try; `of_the_board` - `asks(result, board)` for
    a try that reads the board to know whether it is asked for. The record of such a try says what it laid
    (`before`) and holds no clock;
  * it stands by THE ONE COUNT OF EVERY TRY (D-087: the area's open needs - failing rows AND the pads that wait for
    their via, on both boards): nothing open and three pads waiting against nothing at all is no tie; BUILDER-B's
    probe of esc_gate_driver - 13 rows + 3 pads waiting against 19 rows + 0 - leaves the plain round;
  * THE PROOF'S TRY (pcbx.area.prove._fanout_first): none while V2-FANOUT-FIRST is off or where pcbx.fanout.first has
    no `for_the_proof`; it is asked for by the pads that WAIT FOR A VIA on the round's board; it lays
    `for_the_proof` with the area's parts, its polygon and what is closed to it, and LOCKS what was laid; the proof
    makes it before the owners' tries.
"""
import contextlib
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import Polygon

from pcbx import improve
from pcbx.area import Area, tries
from pcbx.area import prove as prove_module
from pcbx.fanout import first as first_module


def row(net, *ends, said="no path"):
    return {"net": net, "ends": list(ends), "said": said, "reason": "ends_free_no_path"}


def rows(count, net="/S"):
    return [row(f"{net}{number}", f"U1.{number}", f"R{number}.1") for number in range(1, count + 1)]


def asked(added=None, errors=(10, 10)):
    return {"asked": True, "ok": not added, "added": dict(added or {}), "removed": {}, "errors": list(errors)}


class Round:
    """The keywords route_rounds hands to its hook, with stand-ins. A board is numbered as `fresh()` gives it and has
    the pads that WAIT on it (`waiting`); what a try lays first takes them away (`laid` on the board names it); the
    route of a board returns what the test planned for (the tries that are on, whether the fan-out was laid)."""

    def __init__(self, plans, waiting=("C4.2", "C13.1", "U8.8"), seconds=10.0):
        self.plans = plans                # {(frozenset of the tries on, was the fan-out laid): the result of a route}
        self.waiting = list(waiting)
        self.on = []
        self.boards = []
        self.events = []
        self.said = []
        self.now = [0.0]
        self.seconds = seconds

    def routing(self, name):
        @contextlib.contextmanager
        def inside():
            self.on.append(name)
            self.events.append(f"{name} on")
            try:
                yield
            finally:
                self.on.remove(name)
                self.events.append(f"{name} off")
        return inside

    def fresh(self):
        board = SimpleNamespace(number=len(self.boards) + 1, waiting=list(self.waiting), laid=[])
        self.boards.append(board)
        return board

    def route(self, board, left=None):
        self.events.append(f"route {board.number}")
        self.now[0] += self.seconds
        return self.plans[(frozenset(self.on), bool(board.laid))]

    def fan_out(self, name="fanout_first"):
        """A try as the proof builds the fan-out first: asked for by the pads that wait on the board, laying their
        vias first."""
        def before(board):
            self.events.append(f"before {board.number}")
            board.laid.append(name)
            vias, board.waiting = len(board.waiting), []
            return {"laid": vias}

        return tries.Try(name, lambda result, board: [f"GND: {pad} waits for its via" for pad in board.waiting],
                         self.routing(name), before=before, of_the_board=True)

    def run(self, the_tries, errors_of=None, left=None, waits=()):
        hook = tries.round_with(the_tries, errors_of=errors_of, waits=waits, clock=lambda: self.now[0],
                                waiting=lambda board: len(board.waiting))       # D-087: the proof's reading of a board
        return hook(route=self.route, fresh=self.fresh, left=left, say=self.said.append, name="area x, round 1",
                    project=None, folder=Path("work") / "round_1")


class TestATryThatLaysSomethingFirst(unittest.TestCase):
    def test_no_pad_waits_and_the_try_is_not_made(self):
        stage = Round({(frozenset(), False): {"open": rows(2), "exits": []}}, waiting=())
        result, board, tried = stage.run([stage.fan_out()])
        self.assertEqual((stage.events, board.number, tried), (["route 1"], 1, None))    # asked WITH THE BOARD: nothing waits
        self.assertEqual(len(result["open"]), 2)

    def test_what_it_lays_is_laid_on_the_fresh_board_inside_its_routing_right_before_the_route(self):
        plain, with_it = {"open": [], "exits": []}, {"open": [], "exits": []}
        stage = Round({(frozenset(), False): plain, (frozenset(["fanout_first"]), True): with_it})
        result, board, _tried = stage.run([stage.fan_out()])
        self.assertEqual(stage.events, ["route 1", "fanout_first on", "before 2", "route 2", "fanout_first off"])
        self.assertIs(result, with_it)
        self.assertEqual((board.number, board.laid, stage.boards[0].laid), (2, ["fanout_first"], []))   # never on the plain board

    def test_nothing_open_and_three_pads_waiting_is_no_tie_the_try_stands(self):
        # THE CASE THE TRY IS FOR: by failing rows alone 0 = 0 and the plain round would stand - waiting for ever
        plain, with_it = {"open": [], "exits": []}, {"open": [], "exits": []}
        stage = Round({(frozenset(), False): plain, (frozenset(["fanout_first"]), True): with_it})
        _result, board, tried = stage.run([stage.fan_out()])
        self.assertEqual(board.number, 2)
        self.assertEqual(tried, [{"name": "fanout_first", "stood": "fanout_first",
                                  "asked_by": ["GND: C4.2 waits for its via", "GND: C13.1 waits for its via",
                                               "GND: U8.8 waits for its via"],
                                  "failing": [0, 0], "waiting": [3, 0], "before": {"laid": 3},
                                  "errors": [None, None], "more": {},
                                  "why": "0 open needs (0 failing, 0 waiting for their via) where 3 open needs (0 failing, "
                                         "3 waiting for their via) stand without it; KiCad's DRC is not asked here: the "
                                         "rows alone decide"}])

    def test_esc_gate_drivers_numbers_leave_the_plain_round(self):
        # BUILDER-B's probe, 2026-12-08: 13 open and three pads waiting without it; 19 open, none waiting with it
        plain, with_it = {"open": rows(13), "exits": []}, {"open": rows(19), "exits": []}
        stage = Round({(frozenset(), False): plain, (frozenset(["fanout_first"]), True): with_it})
        result, board, tried = stage.run([stage.fan_out()],
                                         errors_of=lambda *given: self.fail("KiCad is asked only where the count is lower"))
        self.assertIs(result, plain)
        self.assertEqual((board.number, tried[0]["stood"], tried[0]["failing"], tried[0]["waiting"]), (1, "plain", [13, 19], [3, 0]))
        self.assertEqual(tried[0]["before"], {"laid": 3})                            # what it laid is told all the same

    def test_a_tie_of_the_open_needs_stands_plain(self):
        plain, with_it = {"open": rows(2), "exits": []}, {"open": rows(5), "exits": []}
        stage = Round({(frozenset(), False): plain, (frozenset(["fanout_first"]), True): with_it})
        result, _board, tried = stage.run([stage.fan_out()])
        self.assertIs(result, plain)                                                 # 2 + 3 against 5 + 0
        self.assertEqual((tried[0]["stood"], tried[0]["failing"], tried[0]["waiting"]), ("plain", [2, 5], [3, 0]))

    def test_kicads_word_decides_as_for_every_try(self):
        plain, with_it = {"open": rows(1), "exits": []}, {"open": rows(1), "exits": []}
        stage = Round({(frozenset(), False): plain, (frozenset(["fanout_first"]), True): with_it})
        asked_about = []

        def errors_of(board, result, folder):
            asked_about.append((board.number, folder.name))
            return asked(added={"starved_thermal": [2, 4]}) if board.laid else asked()

        result, board, tried = stage.run([stage.fan_out()], errors_of=errors_of)
        self.assertEqual(asked_about, [(1, "plain"), (2, "fanout_first")])
        self.assertIs(result, plain)                                                 # 1 + 0 < 1 + 3, but two reliefs more
        self.assertEqual((board.number, tried[0]["stood"], tried[0]["failing"], tried[0]["waiting"], tried[0]["more"]),
                         (1, "plain", [1, 1], [3, 0], {"starved_thermal": [2, 4]}))

    def test_a_try_that_stood_lays_first_again_on_the_board_of_a_later_try(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="its current needs 3 vias at one")], "exits": []}
        with_fan_out = {"open": [row("+5V", "U1.1", "C1.1", said="its current needs 3 vias at one")], "exits": []}
        with_both = {"open": [], "exits": []}
        stage = Round({(frozenset(), False): plain, (frozenset(["fanout_first"]), True): with_fan_out,
                       (frozenset(["fanout_first", "groups"]), True): with_both})
        groups = tries.Try("groups", lambda result: [entry["net"] for entry in result["open"] if "vias at one" in entry["said"]],
                           stage.routing("groups"))
        result, board, tried = stage.run([stage.fan_out(), groups])
        self.assertEqual(stage.events, ["route 1",
                                        "fanout_first on", "before 2", "route 2", "fanout_first off",
                                        "fanout_first on", "groups on", "before 3", "route 3", "groups off", "fanout_first off"])
        self.assertIs(result, with_both)
        self.assertEqual((board.number, board.laid), (3, ["fanout_first"]))
        self.assertEqual([(entry["name"], entry["stood"], entry["failing"], entry.get("waiting")) for entry in tried],
                         [("fanout_first", "fanout_first", [1, 1], [3, 0]), ("groups", "groups", [1, 0], None)])
        self.assertNotIn("before", tried[1])                                         # a try that lays nothing first says nothing

    def test_a_try_of_the_router_alone_is_what_it_was(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one"), row("/A", "U1.2", "R1.1")], "exits": []}
        better = {"open": [row("/A", "U1.2", "R1.1")], "exits": []}
        stage = Round({(frozenset(), False): plain, (frozenset(["groups"]), False): better}, waiting=())
        groups = tries.Try("groups", lambda result: [entry["net"] for entry in result["open"] if "vias at one" in entry["said"]],
                           stage.routing("groups"))
        self.assertEqual((groups.before, groups.of_the_board), (None, False))
        result, _board, tried = stage.run([groups])
        self.assertIs(result, better)
        self.assertEqual(sorted(tried[0]), ["asked_by", "errors", "failing", "more", "name", "stood", "why"])

    def test_the_record_holds_no_clock(self):
        records = []
        for seconds in (3.0, 77.0):
            plain, with_it = {"open": [], "exits": []}, {"open": [], "exits": []}
            stage = Round({(frozenset(), False): plain, (frozenset(["fanout_first"]), True): with_it}, seconds=seconds)
            records.append(stage.run([stage.fan_out()], errors_of=lambda *given: asked(), left=1000.0)[2])
        self.assertEqual(records[0], records[1])
        self.assertEqual(json.loads(json.dumps(records[0])), records[0])


class TestTheProofsTry(unittest.TestCase):
    AREA = Area("x", [(0, 0), (10, 0), (10, 10), (0, 10)], ["F.Cu", "B.Cu"], [])
    CLOSED = [{"layer": None, "polygon": [(2, 2), (3, 2), (3, 3), (2, 3)]}]

    def switched(self, state):
        real = improve.on

        def on(change):
            return state if change == prove_module.FANOUT_FIRST_SWITCH else real(change)

        return mock.patch.object(improve, "on", side_effect=on)

    def the_try(self, lay=None):
        project = SimpleNamespace(pro="the project file", dru="its rules file")
        with self.switched(True), mock.patch.object(first_module, "for_the_proof", lay if lay is not None else mock.Mock()):
            return prove_module._fanout_first(project, self.AREA, ["C4", "U8"], {"nets": {}}, {"nets": {}}, {"layers": []},
                                              self.CLOSED, ["GND", "+3V3"], {"+3V3": "its region is not on the board yet"},
                                              {"GND": {"In1.Cu"}})

    def test_no_try_while_the_switch_is_off_or_the_tree_has_no_for_the_proof(self):
        project = SimpleNamespace(pro=None, dru=None)
        given = (project, self.AREA, ["U8"], {}, {}, {}, [], ["GND"], {}, {})
        with self.switched(False):
            self.assertIsNone(prove_module._fanout_first(*given))
        with self.switched(True), mock.patch.object(first_module, "for_the_proof", None):
            self.assertIsNone(prove_module._fanout_first(*given))
        self.assertEqual((prove_module.FANOUT_FIRST_SWITCH, first_module.SWITCH), ("V2-FANOUT-FIRST", "V2-FANOUT-FIRST"))

    def test_it_is_asked_for_by_the_pads_that_wait_on_the_board_it_is_given(self):
        one = self.the_try()
        self.assertIsInstance(one, tries.Try)
        self.assertEqual((one.name, one.of_the_board), ("fanout_first", True))
        board = object()
        waits = [{"net": "GND", "pads": ["C4.2", "U8.8"], "of": 5, "why": "..."}, {"net": "+3V3", "pads": ["C13.1"], "of": 2, "why": "..."}]
        with mock.patch.object(prove_module, "_waits_for_a_via", return_value=waits) as read:
            self.assertEqual(one.asks({"open": []}, board),
                             ["GND: C4.2 waits for its via", "GND: U8.8 waits for its via", "+3V3: C13.1 waits for its via"])
        # read on THAT board, for the area as it is, the nets on a plane, the router's reasons and the plan's layers
        self.assertEqual(read.call_args_list[0][0],
                         (board, self.AREA, ["GND", "+3V3"], {"+3V3": "its region is not on the board yet"}, {"GND": {"In1.Cu"}}))
        with mock.patch.object(prove_module, "_waits_for_a_via", return_value=[]):
            self.assertEqual(one.asks({}, board), [])

    def test_it_lays_the_fan_out_for_the_areas_parts_in_its_polygon_and_locks_what_was_laid(self):
        calls = []

        def lay(board, refs, rules, design, **given):
            calls.append((board, refs, rules, design, given))
            return {"uuids": {"t1", "v1"}, "served": {"U8": ["U8.8"]}, "unserved": {"U8": [{"pad": "U8.3", "net": "GND", "reason": "no site"}]},
                    "vias": 1, "stubs": 1, "sites_judged": 12, "left_the_area": [], "late": [],
                    "plane_vias": [{"pad": "C13.1", "net": "GND", "ok": True, "vias": 1, "at": [1.0, 2.0], "stub_mm": 0.25, "hung": True, "reason": None},
                                   {"pad": "C4.2", "net": "GND", "ok": False, "vias": 0, "at": None, "stub_mm": None, "hung": False, "reason": "no path"}],
                    "no_plane": [], "released": ["C13.1", "U8.8"], "waiting": ["C4.2"],
                    "counts_put_off": [{"rule": "HR-PWR-01", "what": "via_count", "net": "GND", "vias": 2, "amps": 24.7, "needs": 16, "owes": 14}],
                    "seconds": 37.2, "result": {"parts": ["the whole result of the fan-out"]}}

        one = self.the_try(lay)
        locked = []
        board = SimpleNamespace(tracks=[SimpleNamespace(uuid="t1"), SimpleNamespace(uuid="t0")],
                                vias=[SimpleNamespace(uuid="v1"), SimpleNamespace(uuid="v0")],
                                set_locked=lambda item, state: locked.append((item.uuid, state)))
        with mock.patch("pcbx.designrules.Rules", side_effect=lambda *given: ("the rules of", *given)):
            told = one.before(board)
        self.assertEqual(len(calls), 1)
        called_board, refs, rules, design, given = calls[0]
        self.assertIs(called_board, board)
        self.assertEqual((refs, rules), (["C4", "U8"], {"nets": {}}))
        self.assertEqual(design, ("the rules of", board, "the project file", "its rules file"))
        self.assertEqual(sorted(given), ["classes", "inside", "layer_plan", "plane_pads", "reserved"])
        self.assertTrue(given["inside"].equals(Polygon(self.AREA.polygon)))           # the area's polygon as it is now
        self.assertEqual((given["reserved"], given["plane_pads"], given["classes"], given["layer_plan"]),
                         ([self.CLOSED[0]["polygon"]], True, {"nets": {}}, {"layers": []}))
        self.assertEqual(sorted(locked), [("t1", True), ("v1", True)])               # what it laid, and nothing else
        self.assertEqual(told, {"laid": 2, "served": {"U8": ["U8.8"]}, "unserved": {"U8": ["U8.3"]},
                                "plane_vias": [{"pad": "C13.1", "net": "GND", "ok": True, "vias": 1, "reason": None},
                                               {"pad": "C4.2", "net": "GND", "ok": False, "vias": 0, "reason": "no path"}],
                                "released": ["C13.1", "U8.8"], "waiting": ["C4.2"], "no_plane": [], "left_the_area": [], "late": [],
                                "counts_put_off": [{"rule": "HR-PWR-01", "what": "via_count", "net": "GND", "vias": 2,
                                                    "amps": 24.7, "needs": 16, "owes": 14}]})
        self.assertEqual(json.loads(json.dumps(told)), told)                         # JSON-ready: no clock, not the whole result

    def test_where_the_fan_out_has_nothing_to_lay_nothing_is_locked(self):
        one = self.the_try(lambda *given, **more: None)
        board = SimpleNamespace(tracks=[SimpleNamespace(uuid="t0")], vias=[],
                                set_locked=lambda item, state: self.fail("nothing was laid"))
        with mock.patch("pcbx.designrules.Rules", return_value=None):
            self.assertEqual(one.before(board), {"laid": 0})

    def test_the_proof_makes_its_own_try_before_the_owners(self):
        seen = {}

        def round_with(found, errors_of=None, waits=(), **more):
            seen.update(tries=list(found), errors_of=errors_of, waits=list(waits), more=more)
            return "the driver"

        mine = self.the_try()
        owners = tries.Try("via_groups", lambda result: [])
        word, reading = object(), object()
        with mock.patch.object(prove_module, "_tries", return_value=[owners]), \
                mock.patch.object(prove_module.tries_module, "round_with", side_effect=round_with):
            self.assertEqual(prove_module._round_try(word, ["GND"], waiting=reading, first=mine), "the driver")
            self.assertEqual((seen["tries"], seen["errors_of"], seen["waits"], seen["more"]),
                             ([mine, owners], word, ["GND"], {"waiting": reading}))
            self.assertEqual(prove_module._round_try(word, ["GND"]), "the driver")   # without it: the owners' alone, as it was
            self.assertEqual((seen["tries"], seen["more"]), ([owners], {}))
        with mock.patch.object(prove_module, "_tries", return_value=[]):
            self.assertIsNone(prove_module._round_try())                             # no try at all: a round is one route
            self.assertTrue(callable(prove_module._round_try(first=mine)))


if __name__ == "__main__":
    unittest.main()
