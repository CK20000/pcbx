"""
ONE MORE TRY OF AN AREA'S ROUND, AND THE ONE RULE BY WHICH IT STANDS (D-077; pcbx.area.tries - the driver that
pcbx.area.prove hands to pcbx.nudge.path.route_rounds as its `round_try`, and the comparison the bundle fan's choice
between two attempts uses too). Without KiCad and without a router:

  * THE ONE COUNT: open connections and the exits not reached, as the proof makes its failing rows - an exit's own
    open connection counts once, a connection of a net that lives on a plane is no failing row;
  * KiCad's errors are compared PER TYPE, from what each board adds to AND takes off the input's;
  * THE ONE COMPARISON: fewer failing AND no type of error more - else the plain round, also on a tie and where KiCad
    gives no count; KiCad is asked only where the rows are fewer, the plain board first;
  * THE DRIVER: the plain round first; a try no row asks for is not made; no try where the time is short; the round
    once more on a fresh board INSIDE the try's `routing()`; the record of each try, without a clock; a try that
    stood is on in every later route of the round, and its board is asked about only once; WHAT THE TRY DID (task
    A-125): the entry of its route's result under the try's own name stands in the record as `did`, whichever of the
    two stands - and with every try off a round is the document it was;
  * KICAD'S WORD ON A ROUND'S BOARD (pcbx.area.prove `_kicads_word_of_a_round`): the board saved below the folder it
    is given, the ONE question of `area place` and `area prove` asked there (pcbx.area.reliefs.kicads_word: the mend
    on that copy), the exits with what THIS round reached; None, and a line said, where KiCad cannot be asked.
"""
import contextlib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import Polygon

from pcbx.area import Area, tries
from pcbx.area import prove as prove_module
from pcbx.nudge import path

SQUARE = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])


def row(net, *ends, said="no path"):
    return {"net": net, "ends": list(ends), "said": said, "reason": "ends_free_no_path"}


def exit_of(net, ok, at=(0.0, 5.0)):
    return {"net": net, "layer": "F.Cu", "at": list(at), "ok": ok}


def asked(added=None, removed=None, errors=(10, 10), apart=0):
    told = {"asked": True, "ok": not added, "added": dict(added or {}), "removed": dict(removed or {}),
            "errors": list(errors)}
    if apart:
        told["exits_dangling"] = [{"net": "/X"}] * apart
    return told


class TestTheOneCount(unittest.TestCase):
    def test_open_connections_and_the_exits_not_reached(self):
        result = {"open": [row("/A", "U1.1", "R1.1"), row("/B", "U1.2", "R2.1")],
                  "exits": [exit_of("/C", False), exit_of("/D", True)]}
        self.assertEqual(tries.failing(result), 3)

    def test_an_exit_whose_connection_is_open_counts_once(self):
        result = {"open": [row("/A", "U1.1", "exit:F.Cu@0,5")], "exits": [exit_of("/A", False)]}
        self.assertEqual(tries.failing(result), 1)

    def test_a_net_on_a_plane_waits_for_its_via_and_is_no_failing_row(self):
        result = {"open": [row("GND", "U1.3", "C1.2"), row("/A", "U1.1", "R1.1")], "exits": []}
        self.assertEqual(tries.failing(result, waits=["GND"]), 1)
        self.assertEqual(tries.failing(result), 2)

    def test_nothing_open_nothing_fails(self):
        self.assertEqual(tries.failing({"open": [], "exits": [exit_of("/A", True)]}), 0)
        self.assertEqual(tries.failing({}), 0)

    def test_it_is_the_number_of_rows_the_proof_makes(self):
        # the proof's own failing rows of a round's result (pcbx.area.prove.Proof) - the same number, row for row
        result = {"open": [row("/A", "U1.1", "exit:F.Cu@0,5"), row("/B", "U1.2", "R2.1"), row("GND", "U1.3", "C1.2")],
                  "exits": [exit_of("/A", False), exit_of("/C", False, at=(0.0, 7.0)), exit_of("/D", True, at=(0.0, 9.0))],
                  "totals": {}}
        pins = [{"net": net, "layer": "F.Cu", "at": list(at), "from": "U1.9", "need_mm": 0.4}
                for net, at in (("/A", (0.0, 5.0)), ("/C", (0.0, 7.0)), ("/D", (0.0, 9.0)))]
        found = {"pins": pins, "unserved": [], "budget": {}, "edge_mm": 40.0,
                 "nets": {"/A": {"kind": "outgoing"}, "/B": {"kind": "internal"}, "/C": {"kind": "outgoing"},
                          "/D": {"kind": "outgoing"}, "GND": {"kind": "plane", "inside": ["U1.3", "C1.2"]}}}
        rounds = [{"number": 1, "seconds": 0.0, "nudges": [], "open": 3, "exits_missed": 2, "result": result}]
        area = Area("x", [(0, 0), (10, 0), (10, 10), (0, 10)], ["F.Cu", "B.Cu"], [])
        proof = prove_module.Proof(area, None, None, found, rounds, 1, 0.0, [], [])
        self.assertEqual(sorted(entry["net"] for entry in proof.failing), ["/A", "/B", "/C"])
        self.assertEqual(tries.failing(result, waits=["GND"]), len(proof.failing))


class TestKicadsErrorsPerType(unittest.TestCase):
    def test_a_type_the_try_adds_and_the_plain_round_does_not(self):
        self.assertEqual(tries.more_errors(asked(), asked(added={"clearance": [0, 1]})), {"clearance": [0, 1]})

    def test_a_type_both_add_counts_by_its_number(self):
        plain = asked(added={"isolated_copper": [60, 61]})
        self.assertEqual(tries.more_errors(plain, asked(added={"isolated_copper": [60, 66]})), {"isolated_copper": [61, 66]})
        self.assertEqual(tries.more_errors(plain, asked(added={"isolated_copper": [60, 61]})), {})
        self.assertEqual(tries.more_errors(asked(added={"isolated_copper": [60, 66]}), plain), {})

    def test_a_relief_the_plain_round_cures_and_the_try_does_not(self):
        # neither board ADDS to the input - yet the try's has one starved relief more than the plain round's
        plain = asked(removed={"starved_thermal": [6, 2]})
        tried = asked(removed={"starved_thermal": [6, 3]})
        self.assertEqual(tries.more_errors(plain, tried), {"starved_thermal": [2, 3]})
        self.assertEqual(tries.more_errors(tried, plain), {})
        # ... and where the try takes none off at all, it has the input's count
        self.assertEqual(tries.more_errors(plain, asked()), {"starved_thermal": [2, 6]})

    def test_a_cured_error_does_not_pay_for_a_new_one(self):
        plain = asked(errors=(10, 10))
        tried = asked(added={"clearance": [0, 1]}, removed={"starved_thermal": [6, 4]}, errors=(10, 9))
        self.assertEqual(tries.more_errors(plain, tried), {"clearance": [0, 1]})     # the total is one LESS

    def test_the_total_of_the_record_sets_the_reached_exits_apart(self):
        self.assertEqual(tries.total(asked(errors=(19, 52), apart=38)), 14)
        self.assertEqual(tries.total(asked(errors=(19, 19))), 19)
        self.assertIsNone(tries.total({"asked": True}))


class TestTheOneComparison(unittest.TestCase):
    def never(self):
        raise AssertionError("KiCad is asked only where the rows are fewer")

    def test_not_fewer_and_the_plain_round_stands_unasked(self):
        for tried in (3, 4):                                                         # a tie stands plain as well
            told = tries.stands("fan", 3, tried, (self.never, self.never))
            self.assertEqual((told["stood"], told["failing"], told["errors"], told["more"]), ("plain", [3, tried], [None, None], {}))
            self.assertIn("not fewer", told["why"])

    def test_fewer_and_no_type_more_the_try_stands(self):
        order = []

        def plain():
            order.append("plain")
            return asked(removed={"starved_thermal": [6, 2]}, errors=(19, 15))

        def tried():
            order.append("try")
            return asked(removed={"starved_thermal": [6, 2], "isolated_copper": [1, 0]}, errors=(19, 52), apart=38)

        told = tries.stands("fan", 17, 9, (plain, tried))
        self.assertEqual(order, ["plain", "try"])                                    # the plain board first
        self.assertEqual((told["stood"], told["failing"], told["errors"], told["more"]), ("fan", [17, 9], [15, 14], {}))
        self.assertIn("9 connections fail where 17 fail without it", told["why"])

    def test_fewer_but_one_type_more_the_plain_round_stands(self):
        told = tries.stands("via_groups", 40, 27, (lambda: asked(added={"isolated_copper": [60, 61]}, errors=(102, 103)),
                                                   lambda: asked(added={"isolated_copper": [60, 66], "copper_sliver": [1, 2]},
                                                                 errors=(102, 109))))
        self.assertEqual(told["stood"], "plain")
        self.assertEqual(told["more"], {"copper_sliver": [1, 2], "isolated_copper": [61, 66]})
        self.assertEqual(told["errors"], [103, 109])
        self.assertIn("isolated_copper 66 where the plain one has 61", told["why"])

    def test_no_count_from_kicad_and_the_plain_round_stands(self):
        told = tries.stands("fan", 5, 1, (lambda: asked(), lambda: None))
        self.assertEqual((told["stood"], told["errors"]), ("plain", [None, None]))
        self.assertIn("no count", told["why"])
        told = tries.stands("fan", 5, 1, (lambda: None, self.never))                # ... the try's board is not asked then
        self.assertEqual(told["stood"], "plain")

    def test_where_kicad_is_not_asked_at_all_the_rows_alone_decide(self):
        told = tries.stands("fan", 5, 1, None)
        self.assertEqual((told["stood"], told["errors"], told["more"]), ("fan", [None, None], {}))
        self.assertIn("the rows alone decide", told["why"])
        self.assertEqual(tries.stands("fan", 5, 5, None)["stood"], "plain")

    def test_one_connection_reads_as_one(self):
        self.assertIn("1 connection fails where 2 fail without it", tries.stands("fan", 2, 1, None)["why"])
        self.assertIn("0 connections fail where 1 fails without it", tries.stands("fan", 1, 0, None)["why"])


class Round:
    """The keywords route_rounds hands to its hook, with stand-ins: boards are numbered as `fresh()` gives them, the
    route of a board returns what the test planned for the tries that are ON while it is routed."""

    def __init__(self, plans, seconds=10.0):
        self.plans = plans                # {frozenset of the tries that are on: the result of a route}
        self.on = []
        self.boards = []
        self.routed = []                  # (board, the tries on)
        self.said = []
        self.now = [0.0]
        self.seconds = seconds

    def routing(self, name):
        @contextlib.contextmanager
        def inside():
            self.on.append(name)
            try:
                yield
            finally:
                self.on.remove(name)
        return inside

    def fresh(self):
        board = SimpleNamespace(number=len(self.boards) + 1)
        self.boards.append(board)
        return board

    def route(self, board, left=None):
        self.routed.append((board.number, tuple(self.on)))
        self.now[0] += self.seconds
        return self.plans[frozenset(self.on)]

    def run(self, the_tries, errors_of=None, left=None, waits=()):
        hook = tries.round_with(the_tries, errors_of=errors_of, waits=waits, clock=lambda: self.now[0])
        return hook(route=self.route, fresh=self.fresh, left=left, say=self.said.append, name="area x, round 1",
                    project=None, folder=Path("work") / "round_1")


def needs(word):
    """asks(result): the open rows whose `said` holds `word`."""
    return lambda result: [f"{entry['net']} | {' - '.join(entry['ends'])}" for entry in result.get("open") or []
                           if word in entry["said"]]


class TestTheDriver(unittest.TestCase):
    def test_no_row_asks_and_the_round_is_one_route(self):
        stage = Round({frozenset(): {"open": [row("/A", "U1.1", "R1.1")], "exits": []}})
        result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))])
        self.assertEqual((stage.routed, board.number, tried), ([(1, ())], 1, None))
        self.assertEqual(len(result["open"]), 1)

    def test_without_a_try_the_round_is_the_plain_one(self):
        stage = Round({frozenset(): {"open": [], "exits": []}})
        result, board, tried = stage.run([])
        self.assertEqual((stage.routed, board.number, tried), ([(1, ())], 1, None))

    def test_a_row_asks_the_round_is_routed_once_more_inside_the_try_and_fewer_stands(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="its current needs 3 vias at one"), row("/A", "U1.2", "R1.1")], "exits": []}
        better = {"open": [row("/A", "U1.2", "R1.1")], "exits": []}
        stage = Round({frozenset(): plain, frozenset(["groups"]): better})
        result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))])
        self.assertEqual(stage.routed, [(1, ()), (2, ("groups",))])                  # the plain round FIRST, a fresh board after
        self.assertEqual(stage.on, [])                                               # the try is off again
        self.assertIs(result, better)
        self.assertEqual(board.number, 2)
        self.assertEqual(tried, [{"name": "groups", "stood": "groups", "asked_by": ["+5V | U1.1 - C1.1"], "failing": [2, 1],
                                  "errors": [None, None], "more": {},
                                  "why": "1 connection fails where 2 fail without it; KiCad's DRC is not asked here: the rows "
                                         "alone decide"}])

    def test_not_fewer_and_the_plain_round_and_its_board_stand(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one")], "exits": []}
        other = {"open": [row("/B", "U1.4", "R4.1")], "exits": []}
        stage = Round({frozenset(): plain, frozenset(["groups"]): other})
        result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))],
                                         errors_of=lambda *given: self.fail("KiCad is asked only where the rows are fewer"))
        self.assertIs(result, plain)
        self.assertEqual((board.number, tried[0]["stood"], tried[0]["failing"]), (1, "plain", [1, 1]))

    def test_kicad_is_asked_about_both_boards_below_the_rounds_folder(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one"), row("/A", "U1.2", "R1.1")], "exits": []}
        better = {"open": [], "exits": []}
        stage = Round({frozenset(): plain, frozenset(["groups"]): better})
        calls = []

        def errors_of(board, result, folder):
            calls.append((board.number, result is better, folder))
            return asked(added={"isolated_copper": [60, 66]}) if result is better else asked(added={"isolated_copper": [60, 61]})

        result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))], errors_of=errors_of)
        self.assertEqual(calls, [(1, False, Path("work") / "round_1" / "tries" / "plain"),
                                 (2, True, Path("work") / "round_1" / "tries" / "groups")])
        self.assertIs(result, plain)                                                 # five islands more: the plain round
        self.assertEqual((board.number, tried[0]["stood"], tried[0]["more"]), (1, "plain", {"isolated_copper": [61, 66]}))

    def test_the_waiting_nets_are_no_failing_rows_of_either_side(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one"), row("GND", "U1.3", "C1.2")], "exits": []}
        other = {"open": [row("GND", "U1.3", "C1.2"), row("GND", "U1.5", "C2.2")], "exits": []}
        stage = Round({frozenset(): plain, frozenset(["groups"]): other})
        _result, _board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))], waits=["GND"])
        self.assertEqual((tried[0]["failing"], tried[0]["stood"]), ([1, 0], "groups"))

    def test_no_try_where_the_time_is_short_and_no_clock_in_the_record(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one")], "exits": []}
        stage = Round({frozenset(): plain}, seconds=40.0)
        result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))], left=70.0)
        self.assertEqual((stage.routed, board.number), ([(1, ())], 1))               # 30 s are left, the route took 40
        self.assertEqual(tried, [{"name": "groups", "stood": "plain", "asked_by": ["+5V | U1.1 - C1.1"], "failing": [1, None],
                                  "errors": [None, None], "more": {},
                                  "why": "the round was not routed once more: the time limit leaves less than one route of "
                                         "the round took"}])
        self.assertTrue(any("30 s are left, the route took 40 s" in line for line in stage.said))   # the seconds: said only
        stage = Round({frozenset(): plain, frozenset(["groups"]): {"open": [], "exits": []}}, seconds=40.0)
        _result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))], left=80.0)
        self.assertEqual((board.number, tried[0]["stood"]), (2, "groups"))           # 40 s are left: it is begun

    def test_the_record_holds_no_number_that_a_clock_gave(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one"), row("/A", "U1.2", "R1.1")], "exits": []}
        better = {"open": [], "exits": []}
        records = []
        for seconds in (3.0, 77.0):
            stage = Round({frozenset(): plain, frozenset(["groups"]): better}, seconds=seconds)
            records.append(stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))],
                                     errors_of=lambda *given: asked(), left=1000.0)[2])
        self.assertEqual(records[0], records[1])

    def test_the_record_says_what_the_try_did_whichever_of_the_two_stands(self):
        # A-125 (B-318's measure, stickhub_hub: the rip-up asked by 7 rows, 28 failing with it and without - and nobody
        # could read why): the route WITH the try says under the try's own name what it did; the record keeps it
        ripped = [{"for": "/A | U1.2 - R1.1", "took_up": ["GND"], "kept": [], "open_before": 2, "open_after": 2}]
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="hemmed by GND"), row("/A", "U1.2", "R1.1")], "exits": []}
        no_better = {"open": [row("+5V", "U1.1", "C1.1", said="hemmed by GND"), row("/B", "U1.4", "R4.1")], "exits": [],
                     "ripup": ripped}
        stage = Round({frozenset(): plain, frozenset(["ripup"]): no_better})
        result, _board, tried = stage.run([tries.Try("ripup", needs("hemmed by"), stage.routing("ripup"))])
        self.assertIs(result, plain)                                                 # the try stood down ...
        self.assertEqual(tried, [{"name": "ripup", "stood": "plain", "asked_by": ["+5V | U1.1 - C1.1"], "failing": [2, 2],
                                  "errors": [None, None], "more": {},
                                  "why": "with it 2 connections fail, without it 2: not fewer", "did": ripped}])
        self.assertEqual(list(tried[0])[-1], "did")                                  # an ADDED key, after the ones that stood
        ripped[0]["took_up"].append("+3V3")                                          # ... and its account is the record's own
        self.assertEqual(tried[0]["did"][0]["took_up"], ["GND"])
        # a try that stands says it too
        better = {"open": [row("/A", "U1.2", "R1.1")], "exits": [], "ripup": [{"for": "+5V | U1.1 - C1.1", "took_up": ["GND"]}]}
        stage = Round({frozenset(): plain, frozenset(["ripup"]): better})
        result, _board, tried = stage.run([tries.Try("ripup", needs("hemmed by"), stage.routing("ripup"))])
        self.assertIs(result, better)
        self.assertEqual((tried[0]["stood"], tried[0]["did"]), ("ripup", [{"for": "+5V | U1.1 - C1.1", "took_up": ["GND"]}]))

    def test_a_route_that_says_nothing_under_the_trys_name_leaves_the_record_as_it_was(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one"), row("/A", "U1.2", "R1.1")], "exits": []}
        expected = {"name": "groups", "stood": "groups", "asked_by": ["+5V | U1.1 - C1.1"], "failing": [2, 1],
                    "errors": [None, None], "more": {},
                    "why": "1 connection fails where 2 fail without it; KiCad's DRC is not asked here: the rows alone decide"}
        # no entry; an entry that is None; one of ANOTHER try; data that is no JSON (a record is part of ONE JSON document)
        for said in ({}, {"groups": None}, {"ripup": [1]}, {"groups": {"board": object()}}, {"groups": float("nan")}):
            other = dict({"open": [row("/A", "U1.2", "R1.1")], "exits": []}, **said)
            stage = Round({frozenset(): plain, frozenset(["groups"]): other})
            _result, _board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))])
            self.assertEqual(tried, [expected], said)
        self.assertEqual((tries.did({"groups": [1, {"laid": (2, 3)}]}, "groups"), tries.did(None, "groups"), tries.did({}, "groups")),
                         ([1, {"laid": [2, 3]}], None, None))
        # a try that is not begun (no time) has routed nothing: nothing to say
        stage = Round({frozenset(): plain}, seconds=40.0)
        _result, _board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))], left=70.0)
        self.assertNotIn("did", tried[0])

    def test_a_try_that_stood_is_on_in_every_later_route_and_its_board_is_asked_about_once(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one"), row("/P", "U2.1", "J1.1", said="a leg of the pair"),
                          row("/A", "U1.2", "R1.1")], "exits": []}
        with_groups = {"open": [row("/P", "U2.1", "J1.1", said="a leg of the pair"), row("/A", "U1.2", "R1.1")], "exits": []}
        with_both = {"open": [row("/A", "U1.2", "R1.1")], "exits": []}
        stage = Round({frozenset(): plain, frozenset(["groups"]): with_groups, frozenset(["groups", "legs"]): with_both})
        calls = []

        def errors_of(board, result, folder):
            calls.append((board.number, folder.name))
            return asked()

        result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups")),
                                          tries.Try("legs", needs("leg of the pair"), stage.routing("legs"))], errors_of=errors_of)
        self.assertEqual(stage.routed, [(1, ()), (2, ("groups",)), (3, ("groups", "legs"))])
        self.assertIs(result, with_both)
        self.assertEqual(board.number, 3)
        self.assertEqual([(entry["name"], entry["stood"], entry["failing"]) for entry in tried],
                         [("groups", "groups", [3, 2]), ("legs", "legs", [2, 1])])
        # board 2 stood with the groups: it is the plain side of the second try and is not asked about again
        self.assertEqual(calls, [(1, "plain"), (2, "groups"), (3, "legs")])

    def test_a_try_that_did_not_stand_is_off_in_the_next(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one"), row("/P", "U2.1", "J1.1", said="a leg of the pair")],
                 "exits": []}
        worse = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one"), row("/P", "U2.1", "J1.1", said="a leg of the pair"),
                          row("/A", "U1.2", "R1.1")], "exits": []}
        with_legs = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one")], "exits": []}
        stage = Round({frozenset(): plain, frozenset(["groups"]): worse, frozenset(["legs"]): with_legs})
        result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups")),
                                          tries.Try("legs", needs("leg of the pair"), stage.routing("legs"))])
        self.assertEqual(stage.routed, [(1, ()), (2, ("groups",)), (3, ("legs",))])
        self.assertIs(result, with_legs)
        self.assertEqual([(entry["name"], entry["stood"]) for entry in tried], [("groups", "plain"), ("legs", "legs")])

    def test_a_round_that_breaks_inside_a_try_leaves_the_try_off(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one")], "exits": []}
        stage = Round({frozenset(): plain})                                          # no plan for the try: its route raises
        with self.assertRaises(KeyError):
            stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))])
        self.assertEqual(stage.on, [])

    def test_a_try_without_a_switch_of_its_own_routes_as_it_is(self):
        one = tries.Try("again", lambda result: ["a row"])
        with one.routing():
            pass
        self.assertEqual(repr(one), "Try('again')")


class TestInTheRounds(unittest.TestCase):
    def test_the_records_stand_in_the_round_as_its_tries(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one")], "exits": [], "totals": {}}
        better = {"open": [], "exits": [], "totals": {}}
        on = []
        routed = []

        @contextlib.contextmanager
        def trying():
            on.append(1)
            try:
                yield
            finally:
                on.pop()

        def confined(board, *args, **kwargs):
            routed.append(bool(on))
            return better if on else plain

        def load(file):
            board = SimpleNamespace(file=Path(file))
            board.seed_uuids = lambda seed: None
            return board

        model = SimpleNamespace(board="the model's board", mark=lambda: 0, take_back=lambda mark: 0)
        hook = tries.round_with([tries.Try("via_groups", needs("vias at one"), trying)])
        with mock.patch.object(path, "filled_copy", side_effect=lambda board, project, folder: Path(folder) / "filled.kicad_pcb"), \
                mock.patch.object(path, "own_ids", return_value={"derived": 0, "left": 0}), \
                mock.patch.object(path.Board, "load", side_effect=load), mock.patch.object(path, "Rules", return_value=None):
            rounds, stands, _kept = path.route_rounds(SimpleNamespace(pro=None, dru=None), model, None, {}, {}, {},
                                                      keep_in=SQUARE, layers=["F.Cu"], nets=None, exits=[], closed=[],
                                                      work_dir=Path("work"), time_limit_s=None, began=0.0,
                                                      say=lambda text: None, name="area x",
                                                      confined_module=SimpleNamespace(confined=confined), round_try=hook)
        self.assertEqual((len(rounds), stands, routed), (1, 1, [False, True]))
        self.assertIs(rounds[0]["result"], better)
        self.assertEqual((rounds[0]["open"], rounds[0]["tries"][0]["stood"], rounds[0]["tries"][0]["failing"]),
                         (0, "via_groups", [1, 0]))

    def rounds_of(self, hook, plain, with_the_try=None):
        """pcbx.nudge.path.route_rounds on stand-ins, ONE round: `plain` is what the route returns outside a try,
        `with_the_try` inside one -> (the rounds, how often the round was routed)."""
        on, routed = [], []

        @contextlib.contextmanager
        def trying():
            on.append(1)
            try:
                yield
            finally:
                on.pop()

        def confined(board, *args, **kwargs):
            routed.append(bool(on))
            return with_the_try if on else plain

        def load(file):
            board = SimpleNamespace(file=Path(file))
            board.seed_uuids = lambda seed: None
            return board

        model = SimpleNamespace(board="the model's board", mark=lambda: 0, take_back=lambda mark: 0)
        round_try = hook(trying) if hook is not None else None
        with mock.patch.object(path, "filled_copy", side_effect=lambda board, project, folder: Path(folder) / "filled.kicad_pcb"), \
                mock.patch.object(path, "own_ids", return_value={"derived": 0, "left": 0}), \
                mock.patch.object(path.Board, "load", side_effect=load), mock.patch.object(path, "Rules", return_value=None):
            rounds, _stands, _kept = path.route_rounds(SimpleNamespace(pro=None, dru=None), model, None, {}, {}, {},
                                                       keep_in=SQUARE, layers=["F.Cu"], nets=None, exits=[], closed=[],
                                                       work_dir=Path("work"), time_limit_s=None, began=0.0,
                                                       say=lambda text: None, name="area x",
                                                       confined_module=SimpleNamespace(confined=confined), round_try=round_try)
        return rounds, len(routed)

    def test_what_the_try_did_stands_in_the_round_beside_its_record(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="hemmed by GND")], "exits": [], "totals": {}}
        ripped = {"open": [row("+5V", "U1.1", "C1.1", said="hemmed by GND")], "exits": [], "totals": {},
                  "ripup": [{"for": "+5V | U1.1 - C1.1", "took_up": ["GND"], "kept": [], "open_before": 1, "open_after": 1}]}
        rounds, routed = self.rounds_of(lambda trying: tries.round_with([tries.Try("ripup", needs("hemmed by"), trying)]),
                                        plain, ripped)
        self.assertEqual(routed, 2)
        self.assertIs(rounds[0]["result"], plain)                                    # the try stood down: the round as it was
        self.assertEqual((rounds[0]["tries"][0]["stood"], rounds[0]["tries"][0]["did"]), ("plain", ripped["ripup"]))

    def test_with_every_try_off_the_round_is_the_document_it_was(self):
        # A-125 adds a key to a record that exists only where a try was MADE: no hook, a hook without a try, and a try
        # that no row asks for leave the round's entry the one it is without any of this - whatever the route's result
        # carries under a try's name
        plain = {"open": [row("/A", "U1.2", "R1.1")], "exits": [], "totals": {}, "ripup": [{"for": "nobody asked"}]}
        without, routed = self.rounds_of(None, plain)
        self.assertEqual((routed, "tries" in without[0]), (1, False))
        for hook in (lambda trying: tries.round_with([]),
                     lambda trying: tries.round_with([tries.Try("ripup", needs("hemmed by"), trying)])):
            rounds, routed = self.rounds_of(hook, plain)
            self.assertEqual(routed, 1)
            self.assertEqual({key: value for key, value in rounds[0].items() if key != "seconds"},
                             {key: value for key, value in without[0].items() if key != "seconds"})
            self.assertEqual(list(rounds[0]), list(without[0]))
            self.assertIs(rounds[0]["result"], plain)


class TestKicadsWordOnARoundsBoard(unittest.TestCase):
    def setUp(self):
        self.project = SimpleNamespace(pcb_path=Path("input") / "board.kicad_pcb")
        self.area = Area("x", [(0, 0), (10, 0), (10, 10), (0, 10)], ["F.Cu", "B.Cu"], [])
        self.pins = [{"net": "/A", "layer": "F.Cu", "at": [0.0, 5.0], "width_mm": 0.2},
                     {"net": "/B", "layer": "F.Cu", "at": [0.0, 7.0], "width_mm": 0.2},
                     {"net": "/C", "layer": "B.Cu", "at": [10.0, 5.0], "width_mm": 0.2}]
        self.said = []
        self.saved = []
        self.board = SimpleNamespace(save=self.save)

    def save(self, path):
        self.saved.append(Path(path))
        return Path(path)

    def word(self):
        return prove_module._kicads_word_of_a_round(self.project, self.area, self.pins, {"classes": 1}, {"rules": 1},
                                                    {"plan": 1}, self.said.append)

    def test_the_one_question_is_asked_below_the_folder_with_this_rounds_exits(self):
        seen = {}

        def kicads_word(out, name, input_board, board_path, ready, log=None, exits=None):
            seen.update(out=out, name=name, input=input_board, board=board_path, ready=ready, log=log, exits=exits)
            return {"asked": True, "ok": True, "added": {}, "removed": {"starved_thermal": [3, 2]}}, {"kept": True}

        result = {"exits": [exit_of("/A", True, at=(0.0, 5.0)), exit_of("/B", False, at=(0.0, 7.0))]}
        import tempfile
        with tempfile.TemporaryDirectory() as scratch, \
                mock.patch("pcbx.area.reliefs.kicads_word", side_effect=kicads_word):
            folder = Path(scratch) / "round_1" / "tries" / "plain"
            asked_ = self.word()(self.board, result, folder)
            self.assertTrue(folder.is_dir())                                          # made for the board and the reports
        self.assertEqual(asked_["removed"], {"starved_thermal": [3, 2]})             # KiCad's word AFTER the mend
        self.assertEqual(self.saved, [folder / "board.kicad_pcb"])                    # the round's board, under the input's name
        self.assertEqual((seen["out"], seen["name"], seen["input"], seen["board"]),
                         (folder, "area_x", self.project.pcb_path, folder / "board.kicad_pcb"))
        self.assertEqual((seen["ready"].project, seen["ready"].classes, seen["ready"].rules, seen["ready"].layer_plan),
                         (self.project, {"classes": 1}, {"rules": 1}, {"plan": 1}))
        # the exits are the area's pins with what THIS round reached: /A yes, /B no, /C was no exit of the router's
        self.assertEqual([(pin["net"], pin["ok"]) for pin in seen["exits"]], [("/A", True), ("/B", False), ("/C", False)])
        self.assertNotIn("ok", self.pins[0])                                          # the proof's own pins are not written
        seen["log"]("a word of the mend")
        self.assertEqual(self.said, ["a word of the mend"])

    def test_where_kicad_cannot_be_asked_the_answer_is_none_and_it_is_said(self):
        import contextlib as _contextlib
        import io
        import tempfile
        with tempfile.TemporaryDirectory() as scratch, _contextlib.redirect_stderr(io.StringIO()), \
                mock.patch("pcbx.area.reliefs.kicads_word", side_effect=RuntimeError("no KiCad here")):
            self.assertIsNone(self.word()(self.board, {"exits": []}, Path(scratch) / "tries" / "plain"))
        self.assertEqual(len(self.said), 1)
        self.assertIn("KiCad's DRC could not be asked about a round's board (RuntimeError: no KiCad here)", self.said[0])

    def test_no_count_and_the_plain_round_stands(self):
        # ... which the ONE comparison reads as: the plain round stands
        told = tries.stands("via_groups", 3, 1, (lambda: None, lambda: self.fail("the try's board is not asked then")))
        self.assertEqual(told["stood"], "plain")


if __name__ == "__main__":
    unittest.main()
