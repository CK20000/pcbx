"""
THE ONE COUNT IS THE AREA'S OPEN NEEDS (D-087, 2026-12-08; pcbx.area.tries, pcbx.area.prove): the failing rows AND
the pads that wait for their via, on both sides of every try alike. A wait is no success - a try that only turns a
failing row into a waiting pad gains nothing - and a try that answers waits is counted for what it does. Without
KiCad and without a router:

  * `tries.stands(..., waiting=(without, with))`: rows and waiting pads together decide; the record keeps the ROWS
    under `failing` and names the pads under `waiting` - only where a pad waits on one of the two boards; where none
    waits the record and its sentence are what they were (D-077);
  * `tries.round_with(..., waiting=<board -> pads>)`: the driver of a round's tries reads both boards of every try;
    without it the rows alone are the count, as before;
  * BUILDER-B's probe of esc_gate_driver in these numbers (the fan-out first, A-107's try): 13 rows + 3 pads waiting
    against 19 rows + 0 - the plain round stands; nothing open and three pads waiting against nothing at all - the
    try stands, where rows alone would tie;
  * the proof hands the driver its own reading of a round's board (`_waiting_pads`: the pads `_waits_for_a_via`
    names, one by one), and only where a try is on.
"""
import contextlib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx.area import Area, tries
from pcbx.area import prove as prove_module


def row(net, *ends, said="no path"):
    return {"net": net, "ends": list(ends), "said": said, "reason": "ends_free_no_path"}


def rows(count, said="no path"):
    return [row(f"/S{number}", f"U1.{number}", f"R{number}.1", said=said) for number in range(1, count + 1)]


def asked(added=None, errors=(10, 10)):
    return {"asked": True, "ok": not added, "added": dict(added or {}), "removed": {}, "errors": list(errors)}


class TestTheOneComparisonWithThePadsThatWait(unittest.TestCase):
    def test_rows_and_waiting_pads_together_decide(self):
        told = tries.stands("x", 13, 19, None, waiting=(3, 0))                       # esc_gate_driver, the fan-out first
        self.assertEqual((told["stood"], told["failing"], told["waiting"]), ("plain", [13, 19], [3, 0]))
        self.assertEqual(told["why"], "with it 19 open needs (19 failing, 0 waiting for their via), without it 16 open "
                                      "needs (13 failing, 3 waiting for their via): not fewer")
        told = tries.stands("x", 0, 0, None, waiting=(3, 0))                         # by rows alone: a tie
        self.assertEqual((told["stood"], told["failing"], told["waiting"]), ("x", [0, 0], [3, 0]))
        self.assertEqual(told["why"], "0 open needs (0 failing, 0 waiting for their via) where 3 open needs (0 failing, "
                                      "3 waiting for their via) stand without it; KiCad's DRC is not asked here: the rows "
                                      "alone decide")

    def test_a_failing_row_turned_into_a_waiting_pad_gains_nothing(self):
        told = tries.stands("x", 5, 4, None, waiting=(0, 1))
        self.assertEqual((told["stood"], told["failing"], told["waiting"]), ("plain", [5, 4], [0, 1]))
        self.assertIn("with it 5 open needs (4 failing, 1 waiting for its via), without it 5 open needs", told["why"])
        self.assertEqual(tries.stands("x", 5, 4, None, waiting=(0, 2))["stood"], "plain")     # ... and two lose
        self.assertEqual(tries.stands("x", 5, 3, None, waiting=(0, 1))["stood"], "x")         # one row really closed

    def test_kicad_is_asked_only_where_the_whole_count_is_lower(self):
        def never():
            self.fail("KiCad is asked only where the count is lower")

        self.assertEqual(tries.stands("x", 5, 4, (never, never), waiting=(0, 1))["stood"], "plain")
        calls = []
        errors = (lambda: calls.append("plain") or asked(), lambda: calls.append("tried") or asked(added={"clearance": [0, 2]}))
        told = tries.stands("x", 2, 2, errors, waiting=(4, 1))
        self.assertEqual(calls, ["plain", "tried"])
        self.assertEqual((told["stood"], told["more"], told["waiting"]), ("plain", {"clearance": [0, 2]}, [4, 1]))
        self.assertTrue(told["why"].startswith("3 open needs (2 failing, 1 waiting for its via) where 6 open needs "
                                               "(2 failing, 4 waiting for their via) stand without it, but KiCad's DRC counts more"))

    def test_where_no_pad_waits_the_record_and_its_sentence_are_what_they_were(self):
        for given in ({}, {"waiting": (0, 0)}):
            told = tries.stands("x", 2, 1, None, **given)
            self.assertEqual(told, {"stood": "x", "failing": [2, 1], "errors": [None, None], "more": {},
                                    "why": "1 connection fails where 2 fail without it; KiCad's DRC is not asked here: the "
                                           "rows alone decide"})
            told = tries.stands("x", 2, 2, None, **given)
            self.assertEqual((told["stood"], told["why"], "waiting" in told),
                             ("plain", "with it 2 connections fail, without it 2: not fewer", False))


class Round:
    """The keywords route_rounds hands to its hook, with stand-ins: a board is numbered as `fresh()` gives it; the
    route of a board returns the result planned for the tries that are on, and sets how many pads wait on it."""

    def __init__(self, plans, seconds=10.0):
        self.plans = plans                # {frozenset of the tries on: (the result of a route, pads waiting on its board)}
        self.on = []
        self.boards = []
        self.routed = []
        self.said = []
        self.now = [0.0]
        self.seconds = seconds
        self.read = []                    # the boards whose waiting pads were asked for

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
        board = SimpleNamespace(number=len(self.boards) + 1, pads=None)
        self.boards.append(board)
        return board

    def route(self, board, left=None):
        self.routed.append((board.number, tuple(self.on)))
        self.now[0] += self.seconds
        result, board.pads = self.plans[frozenset(self.on)]
        return result

    def waiting(self, board):
        self.read.append(board.number)
        return board.pads

    def run(self, the_tries, errors_of=None, left=None, waits=(), count_pads=True):
        more = {"waiting": self.waiting} if count_pads else {}
        hook = tries.round_with(the_tries, errors_of=errors_of, waits=waits, clock=lambda: self.now[0], **more)
        return hook(route=self.route, fresh=self.fresh, left=left, say=self.said.append, name="area x, round 1",
                    project=None, folder=Path("work") / "round_1")


def needs(word):
    return lambda result: [entry["net"] for entry in result.get("open") or [] if word in entry["said"]]


class TestTheDriverCountsThePadsThatWaitOnBothBoards(unittest.TestCase):
    def test_a_try_that_only_turns_a_row_into_a_wait_does_not_stand(self):
        plain = {"open": rows(2, said="vias at one"), "exits": []}
        with_it = {"open": rows(1, said="vias at one"), "exits": []}
        stage = Round({frozenset(): (plain, 0), frozenset(["groups"]): (with_it, 1)})
        result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))],
                                         errors_of=lambda *given: self.fail("KiCad is asked only where the count is lower"))
        self.assertIs(result, plain)
        self.assertEqual((board.number, tried[0]["stood"], tried[0]["failing"], tried[0]["waiting"]), (1, "plain", [2, 1], [0, 1]))
        self.assertEqual(stage.read, [1, 2])                                         # each board read once, the plain one first

    def test_the_same_try_stands_by_rows_alone_where_no_pads_are_counted(self):
        plain = {"open": rows(2, said="vias at one"), "exits": []}
        with_it = {"open": rows(1, said="vias at one"), "exits": []}
        stage = Round({frozenset(): (plain, 0), frozenset(["groups"]): (with_it, 1)})
        result, _board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))], count_pads=False)
        self.assertIs(result, with_it)                                               # D-077 before D-087: as it was
        self.assertEqual((tried[0]["stood"], tried[0]["failing"], "waiting" in tried[0], stage.read), ("groups", [2, 1], False, []))

    def test_fewer_waiting_pads_count_for_the_try(self):
        plain = {"open": rows(1, said="vias at one"), "exits": []}
        with_it = {"open": rows(1, said="vias at one"), "exits": []}
        stage = Round({frozenset(): (plain, 3), frozenset(["groups"]): (with_it, 0)})
        result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))])
        self.assertIs(result, with_it)                                               # 1 + 0 against 1 + 3: by rows alone a tie
        self.assertEqual((board.number, tried[0]["stood"], tried[0]["failing"], tried[0]["waiting"]), (2, "groups", [1, 1], [3, 0]))

    def test_a_try_that_is_not_begun_names_the_pads_that_wait_without_it(self):
        plain = {"open": rows(1, said="vias at one"), "exits": []}
        stage = Round({frozenset(): (plain, 2)}, seconds=40.0)
        _result, _board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups"))], left=70.0)
        self.assertEqual((tried[0]["stood"], tried[0]["failing"], tried[0]["waiting"]), ("plain", [1, None], [2, None]))

    def test_the_board_that_stands_is_the_plain_side_of_the_next_try(self):
        plain = {"open": [row("+5V", "U1.1", "C1.1", said="vias at one"), row("/P", "U2.1", "J1.1", said="a leg of the pair")], "exits": []}
        with_groups = {"open": [row("/P", "U2.1", "J1.1", said="a leg of the pair")], "exits": []}
        with_both = {"open": [], "exits": []}
        stage = Round({frozenset(): (plain, 2), frozenset(["groups"]): (with_groups, 2), frozenset(["groups", "legs"]): (with_both, 3)})
        result, board, tried = stage.run([tries.Try("groups", needs("vias at one"), stage.routing("groups")),
                                          tries.Try("legs", needs("leg of the pair"), stage.routing("legs"))])
        self.assertEqual([(entry["name"], entry["stood"], entry["failing"], entry["waiting"]) for entry in tried],
                         [("groups", "groups", [2, 1], [2, 2]),            # 1 + 2 against 2 + 2
                          ("legs", "plain", [1, 0], [2, 3])])              # 0 + 3 against 1 + 2: a tie - the legs do not stand
        self.assertIs(result, with_groups)
        self.assertEqual((board.number, stage.read), (2, [1, 2, 2, 3]))


class TestTheProofHandsItsReadingOfARoundsBoard(unittest.TestCase):
    def test_the_pads_that_wait_are_counted_one_by_one(self):
        area = Area("x", [(0, 0), (10, 0), (10, 10), (0, 10)], ["F.Cu", "B.Cu"], [])
        waits = [{"net": "GND", "pads": ["C4.2", "U8.8"], "of": 5, "why": "..."}, {"net": "+3V3", "pads": ["C13.1"], "of": 2, "why": "..."}]
        board = object()
        with mock.patch.object(prove_module, "_waits_for_a_via", return_value=waits) as read:
            self.assertEqual(prove_module._waiting_pads(board, area, ["GND", "+3V3"], {"+3V3": "no region yet"}, {"GND": {"In1.Cu"}}), 3)
        self.assertEqual(read.call_args[0], (board, area, ["GND", "+3V3"], {"+3V3": "no region yet"}, {"GND": {"In1.Cu"}}))
        with mock.patch.object(prove_module, "_waits_for_a_via", return_value=[]):
            self.assertEqual(prove_module._waiting_pads(board, area, [], {}, None), 0)

    def test_the_driver_gets_it_only_where_a_try_is_on(self):
        seen = {}

        def round_with(found, errors_of=None, waits=(), **more):
            seen.update(tries=list(found), errors_of=errors_of, waits=list(waits), more=more)
            return "the driver"

        one = tries.Try("x", lambda result: [])
        reading = object()
        with mock.patch.object(prove_module, "_tries", return_value=[one]), \
                mock.patch.object(prove_module.tries_module, "round_with", side_effect=round_with):
            self.assertEqual(prove_module._round_try(None, ["GND"], waiting=reading), "the driver")
            self.assertEqual((seen["tries"], seen["waits"], seen["more"]), ([one], ["GND"], {"waiting": reading}))
            self.assertEqual(prove_module._round_try(None, ["GND"]), "the driver")   # none handed in: the call it was
            self.assertEqual(seen["more"], {})
        with mock.patch.object(prove_module, "_tries", return_value=[]):
            self.assertIsNone(prove_module._round_try(None, ["GND"], waiting=reading))


if __name__ == "__main__":
    unittest.main()
