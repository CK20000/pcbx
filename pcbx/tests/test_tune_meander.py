"""
B-402 (F4-2) - the wiring of the length tuning: which nets get how much, on which stretches, in which room, and the
laying (pcbx.tune.meander, pcbx.tune.room, pcbx.tune.stage; the meander's geometry is pcbx.tune.shape's, task C-610,
with its own tests; knowledge/research/length_tuning.md section 3 (5) to (7); switch V2-LENGTH-TUNE - and
V2-MEANDERS, the own switch of the step in `pcbx route`).

  * one bump: it adds 2 a - (8 - 4 sqrt 2) m to its run, has no legs up to two corner cuts, `amplitude_for` is the
    inverse, every corner turns by 45 degrees (the names pcbx.tune.meander always had; the functions are the shape's);
  * THE PLAN, in numbers alone: a net out of tolerance shall stand in the middle of the window below the longest; a
    net of two groups gets the larger need and what one group lengthens the other sees; a net that is stuck is
    planned round; a window: its middle, and never above its `max`;
  * a net that is shorter than the longest of its group by more than the tolerance gets its meander and stands in the
    MIDDLE of the window; the measure is pcbx.tune.length - the judge's;
  * THE ROOM comes from the exact index: where foreign copper stands on one side the bump goes to the other - also
    where it stands at EXACTLY its distance; where the room is low more bumps are laid and the room is used; a branch
    of the net is not bumped over; a run at 45 degrees is bumped square to it;
  * no room is SAID: the net is `missing` with the millimetres it lacks and the room it asks for, and it is put back
    as it was (kept with `keep_partial`); a net without a track and a locked track are said;
  * `may_bend`: exactly the named tracks, locked or not - the pieces of a locked track are locked again;
  * SEVERAL GROUPS: a net is lengthened towards a length that already stands - what follows a net follows what it
    became, and nothing follows a net that did not get there; a window with a `min` is filled, a net above a `max` is
    said `over`; `time_left` and `skip` are said, never hidden; `changes` names what was replaced;
  * A GROUP WITH A BASE (a bus and its clock; CHECKER-2's finding of 2026-12-08): no net of it ends farther from its
    base than it was unless it then stands within the tolerance of it. The base is planned first and alone; a base
    without room leaves its group as it was - the data line with all the room there is stays untouched; where the
    base gets there the others follow it; no net is planned above its base + the tolerance, whatever asks it; a base
    that would have to rise above a net far below it takes its group as ONE transaction, and a net that cannot follow
    takes back everything the group got - the index of the exact check too;
  * A BUS HELD AGAINST ITS BASE (B-414; class AgainstTheBase): the budget of a clocked bus is between each signal and
    its clock, either way. Nothing is aimed at the bus's longest net; the base is lengthened only where a net stands
    more than the tolerance ABOVE it, by just what brings that net inside; a net more than the tolerance BELOW the
    base is brought to the middle under it; a base without room leaves the net above it `over`, said in both rows;
    the account, the judge and the published rules hold the bus against its base. (The cases of the item above are
    the groups that keep KiCad's comparison and have a base: the lanes of one port - `lanes`.)
  * THE COMMAND: `pcbx tune run` seeds the ids of the new pieces - the same project twice gives the same board;
  * one line of a pair gets low bumps without legs: every straight piece three track widths long, the gap of the
    pair at a bump under two of its gaps, always away from the other line;
  * `apply=False` leaves the board as it was and returns the same result; the same input gives the same copper; with
    the switch off the call refuses; a group without a tolerance or a rule is passed;
  * THE STEP OF THE ROUTE (pcbx.tune.stage) with stand-ins for the run and the router: only the router's own copper
    is bent, its books follow (laid, capacity, results, the reference guard, one rebuild of the indexes), the final
    account is read from the board, a fault of the step leaves the board as the router laid it, and with the switch
    off nothing is asked.

No KiCad is needed: a two-layer board of 20 x 20 mm with KiCad's default rules (track 0.2 mm, clearance 0.2 mm, edge
clearance 0.5 mm). Without a plane the leg gap is three track widths (0.6 mm) and a bump takes 1.0 mm of its run.
"""
import contextlib
import json
import math
import os
import shutil
import types
import unittest
import uuid
from pathlib import Path
from unittest import mock

import numpy as np
from shapely.geometry import Point

from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route.exact import Exact
from pcbx.route.grid import Grid
from pcbx.tune import room, stage
from pcbx.tune import meander as meander_module
from pcbx.tune.groups import SwitchOff, clocks_of, rules_text
from pcbx.tune.length import lengths
from pcbx.tune.meander import added, amplitude_for, bump, plan, tune

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_meander_{uuid.uuid4().hex[:8]}"
SWITCH = "V2-LENGTH-TUNE"                 # the groups, their rules, `tune` and `pcbx tune run`
STEP_SWITCH = "V2-MEANDERS"              # the step of `pcbx route` (pcbx.tune.stage) - a switch of its own
BOTH = SWITCH + "," + STEP_SWITCH
CORNERS = 8.0 - 4.0 * math.sqrt(2.0)
A_LINE = [(12.0, 14.0, 24.0, 14.0)]                      # 12 mm: the longest net of the group
B_LINE = [(12.0, 18.0, 20.0, 18.0)]                      # 8 mm
C_LINE = [(12.0, 23.0, 20.0, 23.0)]                      # 8 mm, 5 mm above B
ABOVE = (13.0, 18.5, 19.0, 18.5)                         # a wall 0.5 mm beside B (centre lines) on the side of rising y
BELOW = (13.0, 17.5, 19.0, 17.5)
LOW = (13.0, 16.9, 19.0, 16.9)                           # a wall that leaves a bump an amplitude of 0.7 mm
TOUCHING = (11.0, 18.4, 21.0, 18.4)                      # a wall at EXACTLY its distance from B: 0.2 mm copper to copper
# a bus with its clock (the cases of a group with a base) - CHECKER-2's system76_launch `group qspi U24` in small: the
# chip select is the longest net, the clock B (8 mm) the base, a data line stands between them
SELECT = [(11.0, 14.0, 25.0, 14.0)]                      # 14 mm: the longest net of the bus
DATA = [(12.0, 23.0, 22.6, 23.0)]                        # 10.6 mm: 3.4 mm below the select, 2.6 mm above the clock
SHORT = [(12.0, 23.0, 15.0, 23.0)]                       # 3 mm: a data line far below its clock ...
SHUT_IN = [(13.0, 23.5, 14.0, 23.5), (13.0, 22.5, 14.0, 22.5)]     # ... with a wall on both sides: no bump stands on it
BUS_MM = 2.5                                             # the tolerance of that bus: every net 11.5 mm or longer
_env_before = None

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
"""


def setUpModule():
    global _env_before
    _env_before = os.environ.get("PCBX_TRY")
    os.environ["PCBX_TRY"] = BOTH


def tearDownModule():
    if _env_before is None:
        os.environ.pop("PCBX_TRY", None)
    else:
        os.environ["PCBX_TRY"] = _env_before
    shutil.rmtree(TMP, ignore_errors=True)


def board_of(lines, walls=(), pads=None, pad: float = 0.6, name: str = "lines") -> Board:
    """A board of 20 x 20 mm (10 .. 30). `lines`: {net: [(x0, y0, x1, y1), ...]} - the net's tracks on F.Cu, 0.2 mm
    wide; a net has a pad of `pad` x `pad` mm at the start of its first track and at the end of its last (`pads`:
    {net: [(x, y), ...]} names them for a net without a track). `walls`: tracks of the net WALL."""
    code = {net: number + 1 for number, net in enumerate(list(lines) + ["WALL"])}
    text = HEAD + "".join(f'\t(net {number} "{net}")\n' for net, number in code.items())
    count = 0
    for net, tracks in lines.items():
        places = (pads or {}).get(net) or [tracks[0][:2], tracks[-1][2:]]
        for x, y in places:
            count += 1
            text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000001{count:05d}") (at {x:g} {y:g})
		(property "Reference" "P{count}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000002{count:05d}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000003{count:05d}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size {pad:g} {pad:g}) (layers "F.Cu") (net {code[net]} "{net}") (uuid "00000000-0000-4000-8000-0000004{count:05d}"))
	)
"""
    for net, tracks in list(lines.items()) + [("WALL", list(walls))]:
        for x0, y0, x1, y1 in tracks:
            count += 1
            text += (f'\t(segment (start {x0:g} {y0:g}) (end {x1:g} {y1:g}) (width 0.2) (layer "F.Cu") (net {code[net]}) '
                     f'(uuid "00000000-0000-4000-8000-0000005{count:05d}"))\n')
    text += """	(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "lines.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def two_lines(walls=(), a_line=None, b_line=None, **what) -> Board:
    return board_of({"A": a_line or A_LINE, "B": b_line or B_LINE}, walls=walls, **what)


def three_lines(walls=()) -> Board:
    return board_of({"A": A_LINE, "B": B_LINE, "C": C_LINE}, walls=walls)


def group(nets, tolerance=0.2, kind="group_skew", **more) -> dict:
    """A group as pcbx.tune.groups gives it (the keys the tuning reads). It has NO base - a pair, a bus without a
    clock - unless the case names one (`base=`: the cases of a group with a base)."""
    row = {"id": "group " + " ".join(nets), "kind": kind, "interface": "test", "nets": list(nets), "base": None,
           "tolerance_mm": tolerance, "rule": True, "rule_name": "pcbx test"}
    row.update(more)
    return row


def lanes(nets, tolerance=0.2, **more) -> dict:
    """The lanes of one port as pcbx.tune.groups gives them (B-414): a group WITH a base whose budget holds between ANY
    two of its nets - it keeps KiCad's comparison, every net against the longest, and its base is the net that is
    lengthened first. (A clocked bus is held against its base itself: `group(..., base=)`, class AgainstTheBase.)"""
    return group(nets, tolerance, interface="mipi_dphy_lanes", **more)


def window(nets, least=None, most=None) -> dict:
    """A window as pcbx.tune.groups gives it: every net between `least` and `most` mm."""
    return {"id": "length " + " ".join(nets), "kind": "length", "interface": "test", "nets": list(nets), "base": None,
            "tolerance_mm": None, "window_mm": {"min": least, "max": most}, "rule": True, "rule_name": "pcbx test window"}


def leg(nets, share, whole, others, ends=True, legs=2, **more) -> dict:
    """A leg of a lane as pcbx.tune.groups gives it (B-418): a pair whose tolerance is its SHARE of the lane's budget.
    `lane.other_legs` names its neighbours; its reason says how many legs stand in a row, what the leg may differ by
    where the other legs take nothing (`lane_tolerance_mm`: `whole`) and whether it ends its lane."""
    return group(nets, share, kind="pair_skew", lane={"cut_by": ["C1", "C2"], "other_legs": [list(other) for other in others]},
                 reason={"legs": legs, "lane_tolerance_mm": whole, "lane_ends": ends}, **more)


def tuned(board, found=None, rules=None, **what) -> dict:
    return tune(board, [group(["A", "B"])] if found is None else found, rules or {"nets": {}}, Rules(board, None, None), **what)


def row_of(result: dict, net: str, of: int = 0) -> dict:
    """The row of a net in the group number `of` of a result."""
    return next(row for row in result["groups"][of]["nets"] if row["net"] == net)


def tracks_of(board, net: str) -> list:
    return [track for track in board.tracks if track.net == net]


def corners_of(board, net: str) -> list:
    """Every end point of the net's tracks."""
    return [point for track in tracks_of(board, net) for point in (track.start, track.end)]


def turn(first, second, third) -> float:
    """By how many degrees a path turns at `second`."""
    before = math.atan2(second[1] - first[1], second[0] - first[0])
    after = math.atan2(third[1] - second[1], third[0] - second[0])
    return abs((math.degrees(after - before) + 180.0) % 360.0 - 180.0)


class Shape(unittest.TestCase):
    def test_a_bump_adds_twice_its_amplitude_less_what_its_four_corners_cut(self):
        self.assertAlmostEqual(added(2.0, 0.2), 4.0 - CORNERS * 0.2, places=9)
        self.assertAlmostEqual(added(2.0, 0.2), 3.531371, places=6)
        points = bump(1.0, 2.0, 0.2)
        expected = [(0.0, 0.0), (0.2, 0.2), (0.2, 1.8), (0.4, 2.0), (0.6, 2.0), (0.8, 1.8), (0.8, 0.2), (1.0, 0.0)]
        self.assertEqual(len(points), len(expected))
        for point, wanted in zip(points, expected):
            self.assertAlmostEqual(point[0], wanted[0], places=9)
            self.assertAlmostEqual(point[1], wanted[1], places=9)
        drawn = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))
        self.assertAlmostEqual(drawn - 1.0, added(2.0, 0.2), places=9)

    def test_a_bump_no_higher_than_two_corner_cuts_has_no_legs(self):
        points = bump(1.0, 0.3, 0.2)
        expected = [(0.0, 0.0), (0.3, 0.3), (0.7, 0.3), (1.0, 0.0)]
        self.assertEqual(len(points), len(expected))
        for point, wanted in zip(points, expected):
            self.assertAlmostEqual(point[0], wanted[0], places=9)
            self.assertAlmostEqual(point[1], wanted[1], places=9)
        drawn = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))
        self.assertAlmostEqual(drawn - 1.0, added(0.3, 0.2), places=9)
        self.assertAlmostEqual(added(0.3, 0.2), 0.3 * (2.0 * math.sqrt(2.0) - 2.0), places=9)

    def test_the_amplitude_for_a_length_is_the_inverse_of_what_a_bump_adds(self):
        for extra in (0.05, 0.2, 0.331371, 1.0, 3.9):
            self.assertAlmostEqual(added(amplitude_for(extra, 0.2), 0.2), extra, places=9)
        self.assertAlmostEqual(amplitude_for(3.9, 0.2), 2.184315, places=6)

    def test_every_corner_of_a_bump_turns_by_45_degrees(self):
        for amplitude in (0.1, 0.3, 0.4, 0.5, 2.0):
            points = bump(1.0, amplitude, 0.2)
            for first, second, third in zip(points, points[1:], points[2:]):
                self.assertAlmostEqual(turn(first, second, third), 45.0, places=6, msg=f"amplitude {amplitude}")


class ThePlan(unittest.TestCase):
    """`plan`: the length every net shall have - numbers alone, no board."""

    def planned(self, lengths, found, expected, **more):
        want = plan(lengths, found, **more)
        self.assertEqual(sorted(want), sorted(expected))
        for net, value in expected.items():
            self.assertAlmostEqual(want[net], value, places=9, msg=net)
        return want

    def test_a_net_out_of_tolerance_shall_stand_in_the_middle_of_the_window_and_one_inside_stays(self):
        self.planned({"A": 12.0, "B": 8.0}, [group(["A", "B"])], {"A": 12.0, "B": 11.9})
        self.planned({"A": 12.0, "B": 11.85}, [group(["A", "B"])], {"A": 12.0, "B": 11.85})
        self.planned({"A": 12.0, "B": 8.0}, [], {"A": 12.0, "B": 8.0})

    def test_what_one_group_lengthens_the_other_sees(self):
        chain = [group(["A", "B"]), group(["B", "C"])]
        self.planned({"A": 12.0, "B": 8.0, "C": 8.0}, chain, {"A": 12.0, "B": 11.9, "C": 11.8})   # C follows what B will be
        # a net of two groups gets the LARGER need - and the group it then leads follows it: A was the longest of its
        # group until B grew past it
        two = [group(["A", "B"]), group(["B", "D"], tolerance=1.0)]
        want = self.planned({"A": 12.0, "B": 8.0, "D": 20.0}, two, {"A": 19.4, "B": 19.5, "D": 20.0})
        self.assertEqual(plan(want, two), want, "a plan that is met moves nothing")

    def test_a_net_that_is_stuck_is_planned_round(self):
        chain = [group(["A", "B"]), group(["B", "C"])]
        # nothing is lengthened towards a length B will not reach
        self.planned({"A": 12.0, "B": 8.0, "C": 8.0}, chain, {"A": 12.0, "B": 8.0, "C": 8.0}, stuck=["B"])
        self.planned({"A": 12.0, "B": 10.0, "C": 8.0}, chain, {"A": 12.0, "B": 10.0, "C": 9.9}, stuck=["B"])   # what B has, C follows

    def test_a_window_is_filled_to_its_middle_and_never_passed(self):
        self.planned({"X": 5.0}, [window(["X"], 10.0, 11.0)], {"X": 10.5})
        self.planned({"X": 10.2}, [window(["X"], 10.0, 11.0)], {"X": 10.2})
        self.planned({"X": 5.0}, [window(["X"], 10.0, None)], {"X": 10.01})         # just inside a window without an upper end
        self.planned({"X": 5.0}, [window(["X"], None, 4.0)], {"X": 5.0})            # a meander only adds length
        # a net that a skew group wants longer than its own window allows is planned to the window's end, no further
        self.planned({"A": 12.0, "B": 8.0}, [group(["A", "B"]), window(["B"], None, 10.0)], {"A": 12.0, "B": 9.99})

    def test_a_group_with_a_base_plans_its_base_first_and_alone(self):
        """CHECKER-2's numbers (system76_launch, `group qspi U24`, 2026-12-08): the select is the longest net, the clock
        the base, /QD2 between them and outside the tolerance of both. (Since B-414 this is the plan of a group that
        keeps KiCad's comparison and has a base - the lanes of one port; the same bus held against its base, its select
        left out: the next case.)"""
        bus = [lanes(["CK", "CS", "D2"], tolerance=8.94, base="CK")]
        as_it_is = {"CK": 4.0983, "CS": 23.4078, "D2": 13.2906}
        # the clock alone, to the middle of the window below the select; /QD2 is NOT planned towards the select
        self.planned(as_it_is, bus, {"CK": 18.9378, "CS": 23.4078, "D2": 13.2906})
        # the clock does not get there: the group keeps what it had
        self.planned(as_it_is, bus, as_it_is, stuck=["CK"])
        # the clock stands inside: now the data line follows
        self.planned(dict(as_it_is, CK=18.9378), bus, {"CK": 18.9378, "CS": 23.4078, "D2": 18.9378})
        # the same nets without a base are the old plan: every net towards the longest
        self.planned(as_it_is, [group(["CK", "CS", "D2"], tolerance=8.94)], {"CK": 18.9378, "CS": 23.4078, "D2": 18.9378})
        # and the rule in his own numbers: 9.1923 mm from its clock before, 14.8395 mm after - farther, and outside
        broken = meander_module._left(bus[0], as_it_is, dict(as_it_is, D2=18.9378))
        self.assertEqual(broken, [{"net": "D2", "base": "CK", "before_mm": 9.1923, "after_mm": 14.8395, "tolerance_mm": 8.94}])
        self.assertEqual(meander_module._left(bus[0], as_it_is, {"CK": 18.9378, "CS": 23.4078, "D2": 18.9378}), [])
        self.assertEqual(meander_module._left(bus[0], as_it_is, as_it_is), [])

    def test_a_bus_is_held_against_its_base_and_nothing_is_aimed_at_its_longest_net(self):
        """B-414 - CHECKER-2's numbers again, the select left out of the match as pcbx.tune.groups leaves it: /QD2 stands
        9.1923 mm above its clock, 8.94 mm are allowed. The clock was planned to 18.9378 mm - towards the select."""
        bus = [group(["CK", "D2"], tolerance=8.94, base="CK")]
        as_it_is = {"CK": 4.0983, "D2": 13.2906}
        # the clock alone, by JUST what brings /QD2 inside: 13.2906 - 8.94, and 0.01 mm (twice what a meander's length is exact to)
        self.planned(as_it_is, bus, {"CK": 4.3606, "D2": 13.2906})
        # ... and inside by the least length a meander adds, where the caller knows it (a bump without legs: 0.1657 mm)
        self.planned(as_it_is, bus, {"CK": 4.5263, "D2": 13.2906}, smallest=0.1657)
        # the clock does not get there: the group keeps what it had
        self.planned(as_it_is, bus, as_it_is, stuck=["CK"])
        # never past the middle of the window: half the tolerance where that is less than the least bump
        self.planned({"CK": 10.0, "D": 10.5}, [group(["CK", "D"], tolerance=0.2, base="CK")], {"CK": 10.4, "D": 10.5}, smallest=0.1657)
        # (the same two nets held against the longest, as the lanes of a port are: the clock to the middle of the window)
        self.planned(as_it_is, [lanes(["CK", "D2"], tolerance=8.94, base="CK")], {"CK": 8.8206, "D2": 13.2906})

    def test_a_net_below_its_base_follows_the_base_as_it_stands(self):
        bus = [group(["CK", "LO", "OK"], tolerance=2.0, base="CK")]
        # 3 mm under its clock where 2 are allowed: to the middle under the clock; the net above it, within the tolerance, stays
        self.planned({"CK": 10.0, "LO": 7.0, "OK": 11.5}, bus, {"CK": 10.0, "LO": 9.0, "OK": 11.5})
        self.planned({"CK": 10.0, "LO": 8.0, "OK": 11.5}, bus, {"CK": 10.0, "LO": 8.0, "OK": 11.5})       # on the edge: inside
        self.planned({"CK": 10.0, "LO": 7.0, "OK": 11.5}, bus, {"CK": 10.0, "LO": 7.0, "OK": 11.5}, stuck=["LO"])
        # a net above AND a net that the risen base would leave behind: the base may not rise above its bound -
        both = {"CK": 10.0, "LO": 8.5, "HI": 12.5}
        wide = [group(["CK", "LO", "HI"], tolerance=2.0, base="CK")]
        self.planned(both, wide, both)
        # - but as ONE transaction (`free`): the base first and alone, by just what brings HI inside ...
        self.planned(both, wide, {"CK": 10.51, "LO": 8.5, "HI": 12.5}, free=[wide[0]["id"]])
        # ... and when it STANDS there, LO follows to the middle under it
        self.planned(dict(both, CK=10.51), wide, {"CK": 10.51, "LO": 9.51, "HI": 12.5}, free=[wide[0]["id"]])
        self.assertEqual(meander_module._left(wide[0], both, dict(both, CK=10.51)),
                         [{"net": "LO", "base": "CK", "before_mm": 1.5, "after_mm": 2.01, "tolerance_mm": 2.0}])     # left behind: the rule
        self.assertEqual(meander_module._left(wide[0], both, {"CK": 10.51, "LO": 9.51, "HI": 12.5}), [])

    def test_buspirate5s_bus_is_left_as_its_designer_laid_it(self):
        """CHECKER-2's count of the designer's board (2026-12-08): the clock 6.11 mm, SD0 4.20, SD1 11.53, SD2 11.47 and
        SD3 7.46 mm, the tolerance 7.06 mm - every line within it of the clock. The select (16.29 mm) is no member."""
        as_laid = {"SCLK": 6.11, "SD0": 4.20, "SD1": 11.53, "SD2": 11.47, "SD3": 7.46}
        bus = [group(list(as_laid), tolerance=7.06, base="SCLK")]
        self.planned(as_laid, bus, as_laid)                                  # nothing to lengthen: no net missing, none over
        for net, length in as_laid.items():
            self.assertEqual(meander_module._outside(net, length, as_laid, bus, as_laid), [], net)
        # as it was read before B-414 - the select a member, every net against the longest: the clock to 12.76 mm (as one
        # transaction: SD0 stood more than the tolerance under that), then SD0 and SD3 after it - towards the select
        before = dict(as_laid, SS=16.29)
        old = [lanes(list(before), tolerance=7.06, base="SCLK")]
        self.planned(before, old, before)
        self.planned(before, old, dict(before, SCLK=12.76), free=[old[0]["id"]])
        self.planned(dict(before, SCLK=12.76), old, dict(before, SCLK=12.76, SD0=12.76, SD3=12.76))

    def test_what_a_net_still_lacks_is_said_against_its_base(self):
        bus = [group(["CK", "HI", "LO"], tolerance=2.0, base="CK")]
        stands = {"CK": 10.0, "HI": 12.5, "LO": 9.0}
        want = dict(stands, CK=10.51)
        # the base lacks what brings its longest net inside ...
        self.assertEqual(meander_module._outside("CK", 10.3, want, bus, stands),
                         ["0.2000 mm still missing to bring HI within 2 mm of it, the base of group CK HI LO"])
        self.assertEqual(meander_module._outside("CK", 10.5, want, bus, stands), [])
        # ... a net of the bus what brings it within the tolerance of the base AS IT STANDS ...
        risen = dict(stands, CK=12.0)
        self.assertEqual(meander_module._outside("LO", 9.0, risen, bus, risen),
                         ["1.0000 mm still missing to come within 2 mm of CK, the base of group CK HI LO"])
        self.assertEqual(meander_module._outside("LO", 10.0, risen, bus, risen), [])
        # ... and while the base does not stand inside yet, the bus asks nothing of its other nets (the base first)
        self.assertEqual(meander_module._outside("LO", 5.0, want, bus, stands), [])
        # the base of such a bus is aimed JUST inside: its lengthening may leave no more than the least bump
        self.assertAlmostEqual(meander_module._slack("CK", bus, 0.1657), 0.1657, places=9)
        self.assertAlmostEqual(meander_module._slack("LO", bus, 0.1657), 0.5, places=9)       # a quarter of the tolerance, as ever
        self.assertAlmostEqual(meander_module._slack("CK", bus), 0.5, places=9)
        self.assertAlmostEqual(meander_module._slack("CK", [lanes(["CK", "HI"], tolerance=2.0, base="CK")], 0.1657), 0.5, places=9)

    def test_no_net_is_planned_above_what_its_base_allows(self):
        bus = lanes(["CK", "D"], tolerance=1.0, base="CK")
        other = group(["D", "E"], tolerance=0.2)                             # another group wants D at 13.9 mm
        as_it_is = {"CK": 10.0, "D": 10.5, "E": 14.0}
        # 13.9 mm is more than 1 mm above its clock: D is not planned at all - not to its bound either
        self.planned(as_it_is, [bus, other], as_it_is)
        self.planned({"CK": 10.0, "D": 10.5, "E": 11.5}, [bus, other], {"CK": 10.0, "D": 10.5, "E": 11.5})   # 11.4 > 10.99 mm
        self.planned({"CK": 10.0, "D": 10.5, "E": 11.0}, [bus, other], {"CK": 10.0, "D": 10.9, "E": 11.0})   # inside the bound
        # the bus as ONE transaction (`free`): its own bound is lifted - D rises, and the clock is planned after it
        self.planned(as_it_is, [bus, other], {"CK": 13.4, "D": 13.9, "E": 14.0}, free=[bus["id"]])
        # a bus that plans nothing (`held`) still bounds its nets ...
        self.planned(as_it_is, [bus, other], as_it_is, held=[bus["id"]])
        # ... unless its clock is no measure (`loose`: not routed through)
        self.planned(as_it_is, [bus, other], {"CK": 10.0, "D": 13.9, "E": 14.0}, held=[bus["id"]], loose=["CK"])
        # the base itself: never above the shortest other net of its group + the tolerance
        wide = lanes(["CK", "D", "S"], tolerance=1.0, base="CK")
        pair = group(["CK", "CKN"], tolerance=0.2, kind="pair_skew")
        left_behind = {"CK": 10.0, "D": 10.2, "S": 9.5, "CKN": 10.6}         # the pair wants CK at 10.5 mm: 1 mm above S
        self.planned(left_behind, [wide, pair], left_behind)
        self.planned({"CK": 10.0, "D": 10.2, "S": 9.8, "CKN": 10.6}, [wide, pair], {"CK": 10.5, "D": 10.2, "S": 9.8, "CKN": 10.6})


class TheRoom(unittest.TestCase):
    """pcbx.tune.room: where the centre line of a meander may lie, read from the exact index."""

    def room_of(self, board, net="B", reach=5.0, leg_gap=0.6):
        exact = Exact(board, Rules(board, None, None))
        track = tracks_of(board, net)[0]
        return room.beside(exact, board, track, reach, leg_gap), exact, track

    def test_the_room_ends_where_the_exact_check_would_refuse_a_track(self):
        board = two_lines(walls=[ABOVE])
        free, exact, track = self.room_of(board)
        # 0.41 mm from the wall's centre line a track of 0.2 mm keeps 0.21 mm of copper: clean, and in the room; 0.39 mm
        # from it only 0.19 mm: refused, and outside. The same at the net A, 4 mm below the line
        for at, inside in (((16.0, 18.0), True), ((16.0, 18.09), True), ((16.0, 18.11), False), ((16.0, 18.5), False),
                           ((16.0, 15.2), True), ((16.0, 14.41), True), ((16.0, 14.39), False), ((16.0, 14.0), False)):
            piece = [{"kind": "track", "net": "B", "layer": "F.Cu", "start": (at[0] - 0.05, at[1]), "end": (at[0] + 0.05, at[1]),
                      "width": 0.2}]
            with self.subTest(at=at):
                self.assertEqual(bool(free.buffer(1e-6).covers(Point(at))), inside)
                if abs(at[1] - 18.0) > 1e-9:              # (the line itself is the old track: it lies where it lies)
                    self.assertEqual(exact.clean(piece, ignore=[track.uuid]), inside, "room and judge say the same")

    def test_the_edge_the_nets_own_pads_and_the_ends_of_the_stretch_bound_it(self):
        board = two_lines()
        free, _exact, _track = self.room_of(board, reach=15.0)
        covers = lambda at: bool(free.buffer(1e-6).covers(Point(at)))             # noqa: E731
        self.assertTrue(covers((16.0, 29.39)), "0.61 mm from the edge: 0.5 mm of clearance and half the width")
        self.assertFalse(covers((16.0, 29.41)))
        self.assertFalse(covers((12.5, 18.3)), "beside the pad the stretch starts on: half a leg gap and half a width off it")
        self.assertTrue(covers((12.75, 18.3)))
        self.assertTrue(covers((12.0, 18.0)) and covers((20.0, 18.0)), "the stretch's own line, to both its ends")
        self.assertFalse(covers((11.9, 19.0)) or covers((20.1, 19.0)), "a meander never passes the ends of its stretch")

    def test_the_nets_own_other_tracks_keep_the_leg_gap(self):
        board = board_of({"A": A_LINE, "B": B_LINE + [(13.15, 18.0, 13.15, 21.0)]},
                         pads={"B": [(12.0, 18.0), (20.0, 18.0), (13.15, 21.0)]})
        free, _exact, _track = self.room_of(board)
        covers = lambda at: bool(free.buffer(1e-6).covers(Point(at)))             # noqa: E731
        self.assertFalse(covers((13.7, 19.0)), "0.55 mm from the branch: nearer than a leg gap")
        self.assertTrue(covers((13.8, 19.0)), "0.65 mm from it")
        self.assertFalse(covers((12.6, 19.0)), "... and on its other side")
        self.assertTrue(covers((13.15, 18.0)), "the stretch's own line passes under the branch")

    def test_a_disc_goes_off_the_room(self):
        board = two_lines()
        free, _exact, _track = self.room_of(board)
        self.assertTrue(free.covers(Point(16.0, 19.0)))
        smaller = room.less(free, (16.0, 19.0), 0.5)
        self.assertFalse(smaller.covers(Point(16.0, 19.0)) or smaller.covers(Point(16.3, 19.3)))
        self.assertTrue(smaller.covers(Point(16.0, 19.6)) and smaller.covers(Point(15.0, 19.0)))


class OneLine(unittest.TestCase):
    def test_the_shorter_net_gets_one_bump_that_brings_it_to_the_middle_of_the_window(self):
        board = two_lines()
        result = tuned(board)
        found = result["groups"][0]
        self.assertEqual((found["target_net"], found["target_mm"], found["tolerance_mm"]), ("A", 12.0, 0.2))
        self.assertEqual(row_of(result, "A")["state"], "target")
        row = row_of(result, "B")
        self.assertEqual((row["state"], row["bumps"], row["before_mm"], row["missing_mm"], row["room_request"]),
                         ("matched", 1, 8.0, 0.0, None))
        self.assertAlmostEqual(row["after_mm"], 11.9, places=4)             # target - tolerance / 2
        self.assertAlmostEqual(row["added_mm"], 3.9, places=4)
        self.assertAlmostEqual(row["skew_mm"], -0.1, places=4)
        self.assertAlmostEqual(found["spread_mm"], 0.1, places=4)
        self.assertAlmostEqual(lengths(board, ["B"])["B"]["total_mm"], row["after_mm"], places=6)
        self.assertEqual((result["tracks_before"], result["tracks_after"]), (2, 10))
        self.assertEqual((result["nets_lengthened"], result["nets_missing"], result["refused"], result["out_of_time"]),
                         (1, 0, 0, False))
        # the copper: the first place where the rise of a bump keeps half a leg gap and half a width from the pad the
        # run starts on (0.8 mm from its centre), the bump of amplitude (3.9 + 2.343 x 0.2) / 2 = 2.1843 mm on 1.0 mm
        # of the run, the rest
        laid = tracks_of(board, "B")
        path = [laid[0].start] + [track.end for track in laid]
        for before, after in zip(laid, laid[1:]):
            self.assertEqual(before.end, after.start)
        expected = [(12.0, 18.0), (12.8, 18.0), (13.0, 18.2), (13.0, 19.984315), (13.2, 20.184315), (13.4, 20.184315),
                    (13.6, 19.984315), (13.6, 18.2), (13.8, 18.0), (20.0, 18.0)]
        self.assertEqual(len(path), len(expected))
        for point, wanted in zip(path, expected):
            self.assertAlmostEqual(point[0], wanted[0], places=5)
            self.assertAlmostEqual(point[1], wanted[1], places=5)
        self.assertTrue(all(abs(track.width - 0.2) < 1e-9 and track.layer == "F.Cu" and not track.locked for track in laid))
        self.assertEqual([(track.start, track.end) for track in tracks_of(board, "A")], [((12.0, 14.0), (24.0, 14.0))])

    def test_a_net_inside_the_tolerance_is_left_alone(self):
        board = two_lines(b_line=[(12.0, 18.0, 23.9, 18.0)])
        before = board.dumps()
        result = tuned(board)
        row = row_of(result, "B")
        self.assertEqual((row["state"], row["bumps"], row["added_mm"]), ("within", 0, 0.0))
        self.assertIn("inside the tolerance", row["reason"])
        self.assertEqual(board.dumps(), before)

    def test_where_copper_stands_on_one_side_the_bump_goes_to_the_other(self):
        board = two_lines(walls=[ABOVE])
        row = row_of(tuned(board), "B")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 1))
        heights = [point[1] for point in corners_of(board, "B")]
        self.assertAlmostEqual(max(heights), 18.0, places=6)                # nothing on the wall's side
        self.assertAlmostEqual(min(heights), 18.0 - 2.184315, places=5)

    def test_copper_at_exactly_its_distance_on_one_side_leaves_the_other_side_free(self):
        """What a router leaves: a neighbour 0.2 mm of copper from the track. Its grown shape reaches the track's own
        line - and must not close the line off from the room on the OTHER side."""
        board = two_lines(walls=[TOUCHING], pad=0.2)                        # (pads of 0.2 mm: they keep 0.2 mm from the wall too)
        row = row_of(tuned(board), "B")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 1), row["reason"])
        heights = [point[1] for point in corners_of(board, "B")]
        self.assertAlmostEqual(max(heights), 18.0, places=6)
        self.assertAlmostEqual(min(heights), 18.0 - 2.184315, places=5)

    def test_where_the_room_is_low_more_bumps_are_laid_and_the_room_is_used(self):
        board = two_lines(walls=[ABOVE, LOW])                               # 0.7 mm of amplitude on one side, none on the other
        row = row_of(tuned(board), "B")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 5))
        self.assertAlmostEqual(row["after_mm"], 11.9, places=4)
        heights = [point[1] for point in corners_of(board, "B")]
        self.assertAlmostEqual(max(heights), 18.0, places=6)
        self.assertGreaterEqual(min(heights), 18.0 - 0.7 - 1e-6)            # 0.2 mm stay clear of the wall
        self.assertLessEqual(min(heights), 18.0 - 0.6)                      # and the room is used: legs, not five low bumps

    def test_what_one_stretch_cannot_take_goes_to_the_next(self):
        """B is an L of 4 + 4 mm. Walls 0.9 mm above and below its first stretch leave bumps WITHOUT legs only (0.4 mm
        high, 0.3314 mm each), and the stretch holds two; what is left of the 3.9 mm is ONE bump on the second stretch."""
        walls = [(12.6, 18.9, 15.4, 18.9), (12.6, 17.1, 15.4, 17.1)]
        board = two_lines(walls=walls, b_line=[(12.0, 18.0, 16.0, 18.0), (16.0, 18.0, 16.0, 22.0)])
        row = row_of(tuned(board), "B")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 3), row["reason"])
        self.assertAlmostEqual(row["after_mm"], 11.9, places=4)
        self.assertAlmostEqual(lengths(board, ["B"])["B"]["total_mm"], row["after_mm"], places=6)
        corners = corners_of(board, "B")
        beside_the_first = [point for point in corners if 1e-6 < abs(point[1] - 18.0) < 0.6 and point[0] < 15.9]
        self.assertTrue(beside_the_first)
        self.assertAlmostEqual(max(abs(point[1] - 18.0) for point in beside_the_first), 0.4, places=5)
        beside_the_second = [point for point in corners if point[1] > 18.7 and abs(point[0] - 16.0) > 1e-6]
        self.assertTrue(beside_the_second)
        left = 3.9 - 2 * added(0.4, 0.2)                                    # 3.2373 mm: one bump with legs, solved
        self.assertAlmostEqual(max(abs(point[0] - 16.0) for point in beside_the_second), amplitude_for(left, 0.2), places=4)
        for point in beside_the_second:                                     # a leg gap from the stretch it follows
            self.assertGreaterEqual(point[1], 18.0 + 0.6 - 1e-6)

    def test_a_branch_of_the_net_is_not_bumped_over(self):
        board = board_of({"A": A_LINE, "B": B_LINE + [(13.15, 18.0, 13.15, 21.0)]},
                         pads={"B": [(12.0, 18.0), (20.0, 18.0), (13.15, 21.0)]})
        row = row_of(tuned(board), "B")                                     # 8 + 3 = 11 mm: 1 mm short of A
        self.assertEqual((row["state"], row["bumps"], row["before_mm"]), ("matched", 1, 11.0))
        self.assertAlmostEqual(row["after_mm"], 11.9, places=4)
        off_the_run = [point for point in corners_of(board, "B") if abs(point[1] - 18.0) > 1e-6 and abs(point[0] - 13.15) > 1e-6]
        self.assertTrue(off_the_run)
        self.assertGreaterEqual(min(point[0] for point in off_the_run), 13.15 + 0.6 - 1e-6)   # a leg gap from the branch
        self.assertTrue(any(track.start[1] == 18.0 and track.end[1] == 18.0 and
                            min(track.start[0], track.end[0]) <= 13.15 <= max(track.start[0], track.end[0])
                            for track in tracks_of(board, "B")))            # the branch still ends on the run

    def test_a_run_at_45_degrees_is_bumped_square_to_it(self):
        board = two_lines(b_line=[(12.0, 17.0, 18.0, 23.0)], pad=0.4)       # 8.4853 mm
        row = row_of(tuned(board), "B")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 1))
        self.assertAlmostEqual(row["after_mm"], 11.9, places=4)
        for track in tracks_of(board, "B"):
            angle = math.degrees(math.atan2(track.end[1] - track.start[1], track.end[0] - track.start[0]))
            self.assertAlmostEqual((angle + 0.005) % 45.0, 0.005, delta=0.004, msg=str(track))


class NoRoom(unittest.TestCase):
    def test_no_room_is_said_with_what_is_missing_and_the_board_is_as_it_was(self):
        board = two_lines(walls=[ABOVE, BELOW])
        before = board.dumps()
        result = tuned(board)
        row = row_of(result, "B")
        self.assertEqual((row["state"], row["bumps"], row["after_mm"], row["added_mm"]), ("missing", 0, 8.0, 0.0))
        self.assertAlmostEqual(row["missing_mm"], 3.8, places=4)            # 4 mm short, 0.2 mm allowed
        self.assertIn("no room", row["reason"])
        self.assertIn("3.8000 mm still missing to come within 0.2 mm of A", row["reason"])
        # what F4 asks of the nudge: the rectangle beside the stretch that the meander for all it was asked for (3.9 mm:
        # to the middle of the window) takes in free room, from where its first bump stands - one bump of 2.1843 mm
        request = row["room_request"]
        self.assertEqual((request["layer"], request["needed_mm"]), ("F.Cu", 3.9))
        self.assertEqual(request["rect"], [12.2, 18.0, 13.2, 20.184])
        self.assertEqual(board.dumps(), before)
        self.assertEqual(result["tracks_after"], result["tracks_before"])
        self.assertEqual((result["nets_lengthened"], result["nets_missing"]), (0, 1))

    def test_what_does_not_get_there_is_put_back_unless_it_is_asked_to_stay(self):
        far = [(11.0, 14.0, 29.0, 14.0)]                                    # 18 mm: B lacks 10
        board = two_lines(walls=[ABOVE, LOW], a_line=far)
        before = board.dumps()
        row = row_of(tuned(board), "B")
        self.assertEqual((row["state"], row["bumps"], row["after_mm"]), ("missing", 0, 8.0))
        self.assertAlmostEqual(row["missing_mm"], 9.8, places=4)
        self.assertEqual(board.dumps(), before)
        kept = two_lines(walls=[ABOVE, LOW], a_line=far)
        row = row_of(tuned(kept, keep_partial=True), "B")
        self.assertEqual((row["state"], row["bumps"]), ("missing", 5))      # five bumps of at most 0.7 mm fit on 8 mm
        self.assertGreater(row["after_mm"], 12.0)
        self.assertLess(row["after_mm"], 8.0 + 5 * added(0.7, 0.2) + 1e-6)
        self.assertAlmostEqual(lengths(kept, ["B"])["B"]["total_mm"], row["after_mm"], places=6)
        self.assertAlmostEqual(row["missing_mm"], 18.0 - row["after_mm"] - 0.2, places=3)
        self.assertEqual(row["room_request"]["layer"], "F.Cu")

    def test_a_net_without_a_track_is_said_and_a_locked_track_is_not_touched(self):
        bare = board_of({"A": A_LINE, "B": []}, pads={"B": [(12.0, 18.0), (20.0, 18.0)]})
        row = row_of(tuned(bare), "B")
        self.assertEqual((row["state"], row["bumps"], row["before_mm"]), ("missing", 0, 0.0))
        self.assertAlmostEqual(row["missing_mm"], 11.8, places=4)
        self.assertIn("no track", row["reason"])
        board = two_lines()
        board.set_locked(tracks_of(board, "B")[0], True)
        before = board.dumps()
        row = row_of(tuned(board), "B")
        self.assertEqual((row["state"], row["bumps"], row["room_request"]), ("missing", 0, None))
        self.assertAlmostEqual(row["missing_mm"], 3.8, places=4)
        self.assertIn("no straight track that may be bent", row["reason"])
        self.assertEqual(board.dumps(), before)


class MayBend(unittest.TestCase):
    """`may_bend`: exactly the named tracks, locked or not (the route's own copper: it locks its critical nets)."""

    def test_a_locked_track_that_is_named_is_bent_and_its_pieces_are_locked_again(self):
        board = two_lines()
        track = tracks_of(board, "B")[0]
        board.set_locked(track, True)
        changes = []
        row = row_of(tuned(board, may_bend={track.uuid}, changes=changes), "B")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 1))
        laid = tracks_of(board, "B")
        self.assertEqual(len(laid), 9)
        self.assertTrue(all(piece.locked for piece in laid), "the pieces of a locked track are locked again")
        self.assertEqual(board.dumps().count("(locked yes)"), 9, "in the file too: the old track is gone, each piece is locked")
        # `changes`: what was replaced by what - the caller's own books follow by it
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0][0].uuid, track.uuid)
        self.assertEqual([piece.uuid for piece in changes[0][1]], [piece.uuid for piece in laid])

    def test_a_track_that_is_not_named_is_not_bent(self):
        board = two_lines()
        before = board.dumps()
        other = tracks_of(board, "A")[0]
        row = row_of(tuned(board, may_bend={other.uuid}), "B")
        self.assertEqual((row["state"], row["bumps"]), ("missing", 0))
        self.assertIn("no straight track that may be bent", row["reason"])
        self.assertEqual(board.dumps(), before)


class SeveralGroups(unittest.TestCase):
    CHAIN = [group(["A", "B"]), group(["B", "C"])]

    def test_what_follows_a_net_follows_what_it_became(self):
        board = three_lines()
        result = tuned(board, found=self.CHAIN)
        first, second = result["groups"]
        self.assertEqual((first["target_net"], second["target_net"]), ("A", "B"))
        b_row, c_row = row_of(result, "B", 0), row_of(result, "C", 1)
        self.assertEqual((b_row["state"], c_row["state"]), ("matched", "matched"))
        self.assertAlmostEqual(b_row["after_mm"], 11.9, places=4)
        self.assertAlmostEqual(c_row["after_mm"], 11.8, places=4, msg="the middle of the window below B as it stands now")
        self.assertEqual(row_of(result, "B", 1)["state"], "target", "B, lengthened for its first group, leads its second")
        self.assertEqual((row_of(result, "B", 1)["bumps"], row_of(result, "B", 1)["after_mm"]), (b_row["bumps"], b_row["after_mm"]))
        self.assertAlmostEqual(lengths(board, ["C"])["C"]["total_mm"], c_row["after_mm"], places=6)
        self.assertEqual(result["nets_lengthened"], 2)

    def test_nothing_follows_a_net_that_did_not_get_there(self):
        board = three_lines(walls=[ABOVE, BELOW])                           # B has no room; C has all the room there is
        before = board.dumps()
        result = tuned(board, found=self.CHAIN)
        self.assertEqual(row_of(result, "B", 0)["state"], "missing")
        self.assertAlmostEqual(row_of(result, "B", 0)["missing_mm"], 3.8, places=4)
        c_row = row_of(result, "C", 1)
        self.assertEqual((c_row["bumps"], c_row["added_mm"], c_row["after_mm"]), (0, 0.0, 8.0),
                         "C was planned to follow B's 11.9 mm - B stays at 8, so C stays as it is")
        self.assertEqual((result["groups"][1]["spread_mm"], row_of(result, "B", 1)["state"]), (0.0, "within"))
        self.assertEqual(result["nets_lengthened"], 0)
        self.assertEqual(board.dumps(), before)

    def test_a_window_is_filled_and_a_net_above_it_is_said(self):
        board = two_lines()
        result = tuned(board, found=[window(["B"], 10.0, 11.0)])
        row = row_of(result, "B")
        self.assertEqual((row["state"], row["bumps"], row["skew_mm"]), ("matched", 1, None))
        self.assertAlmostEqual(row["after_mm"], 10.5, places=4)             # the middle of the window
        self.assertEqual(result["groups"][0]["window_mm"], {"min": 10.0, "max": 11.0})
        board = two_lines()
        before = board.dumps()
        result = tuned(board, found=[window(["A", "B"], None, 10.0)])
        self.assertEqual([(row["net"], row["state"], row["over_mm"]) for row in result["groups"][0]["nets"]],
                         [("A", "over", 2.0), ("B", "within", 0.0)])
        self.assertIn("a meander only adds length", row_of(result, "A")["reason"])
        self.assertEqual(board.dumps(), before)

    def test_a_net_that_its_own_window_stops_is_said_and_put_back(self):
        board = two_lines()
        before = board.dumps()
        result = tuned(board, found=[group(["A", "B"]), window(["B"], None, 10.0)])
        row = row_of(result, "B", 0)
        self.assertEqual((row["state"], row["bumps"], row["after_mm"]), ("missing", 0, 8.0))
        self.assertIn("a window of its own allows no more", row["reason"])
        self.assertEqual(row_of(result, "B", 1)["state"], "within")
        self.assertEqual(board.dumps(), before)

    def test_a_board_whose_project_has_length_rules_of_its_own_is_not_tuned(self):
        """KiCad's DRC judges a result under the rules of the run's input. pcbx does not read the designer's own length
        and skew rules as groups yet - a net it lengthens could pass one of them - so nothing is tuned on such a board,
        and every group says so. This package's own block of an earlier run (rule names 'pcbx ...') is no such rule."""
        board = two_lines()
        before = board.dumps()
        for constraint in ({"type": "length", "max": 50.0}, {"type": "skew", "max": 1.0}):
            design = _Design(Rules(board, None, None), name="the designer's", **constraint)
            result = tune(board, [group(["A", "B"])], {"nets": {}}, design)
            self.assertIn("the project has length rules of its own (\"the designer's\")", result["groups"][0]["not_tuned"])
            row = row_of(result, "B")
            self.assertEqual((row["state"], row["bumps"]), ("missing", 0))
            self.assertIn("the group is not tuned", row["reason"])
            self.assertEqual(board.dumps(), before)
        for name, constraint in (("pcbx skew A B", {"type": "skew", "max": 0.2}),          # this package's own, of an earlier run
                                 ("the designer's", {"type": "length", "min": 5.0}),       # no `max`: a meander only adds length
                                 ("the designer's", {"type": "clearance", "min": 0.2})):
            fresh = two_lines()
            design = _Design(Rules(fresh, None, None), name=name, **constraint)
            self.assertEqual(row_of(tune(fresh, [group(["A", "B"])], {"nets": {}}, design), "B")["state"], "matched", name)

    def test_the_time_that_ended_and_a_group_that_is_not_tuned_are_said(self):
        board = two_lines()
        before = board.dumps()
        result = tuned(board, time_left=lambda: 0.0)
        row = row_of(result, "B")
        self.assertTrue(result["out_of_time"])
        self.assertEqual((row["state"], row["bumps"]), ("missing", 0))
        self.assertIn("not tried: the time for copper ended before its turn", row["reason"])
        self.assertAlmostEqual(row["missing_mm"], 3.8, places=4)
        self.assertEqual(board.dumps(), before)
        result = tuned(board, skip={"B": "1 of its connections are open"})
        self.assertEqual(result["groups"][0]["not_tuned"], "B: 1 of its connections are open")
        row = row_of(result, "B")
        self.assertEqual((row["state"], row["bumps"]), ("missing", 0))
        self.assertIn("the group is not tuned", row["reason"])
        self.assertEqual(board.dumps(), before)


class AGroupWithABase(unittest.TestCase):
    """CHECKER-2's finding of 2026-12-08 (system76_launch, `group qspi U24`): the clock found no room, and /QD2 was
    lengthened towards the chip select all the same - from 9.19 to 14.84 mm from its clock. THE RULE: no net of a group
    with a base ends farther from that base than it was unless it then stands within the tolerance of it.
    SINCE B-414 a clocked bus is held against its base itself and its select is no member (class AgainstTheBase); the
    rule, the bounds and the transaction of THIS class stand for the groups that keep KiCad's comparison - every net
    against the longest - and have a base: the lanes of one port (`lanes`). Every number here is what it was."""

    BUS = lanes(["B", "A", "C"], tolerance=BUS_MM, base="B")                 # B: the base; A: the longest net; C: a third

    def bus_board(self, walls=(), data=None) -> Board:
        return board_of({"A": SELECT, "B": B_LINE, "C": data or DATA}, walls=walls)

    def from_the_base(self, result, net: str) -> float:
        return abs(row_of(result, net)["after_mm"] - row_of(result, "B")["after_mm"])

    def test_a_base_without_room_leaves_its_group_as_it_was(self):
        board = self.bus_board(walls=[ABOVE, BELOW])                         # the clock has no room; the data line has
        before = board.dumps()
        result = tuned(board, found=[self.BUS])
        found = result["groups"][0]
        self.assertEqual((found["target_net"], found["target_mm"]), ("A", 14.0))
        clock, data = row_of(result, "B"), row_of(result, "C")
        self.assertEqual((clock["state"], clock["bumps"], clock["after_mm"]), ("missing", 0, 8.0))
        self.assertAlmostEqual(clock["missing_mm"], 3.5, places=4)           # 14 - 8 - 2.5
        self.assertIn("no room", clock["reason"])
        self.assertEqual(clock["room_request"]["layer"], "F.Cu", "the clock asks for its room: the nudge can give it")
        # THE DATA LINE STAYS: 2.6 mm from its clock before and after - not 4.75 mm, in the middle of the select's window
        self.assertEqual((data["state"], data["bumps"], data["added_mm"]), ("missing", 0, 0.0))
        self.assertAlmostEqual(data["after_mm"], 10.6, places=6)
        self.assertAlmostEqual(data["missing_mm"], 0.9, places=4)            # 14 - 10.6 - 2.5: KiCad's finding stays, and is said
        self.assertIn("the group keeps what it had - its base B does not stand within 2.5 mm of A", data["reason"])
        self.assertIn("no room", data["reason"])
        self.assertIsNone(data["room_request"], "the room that is missing is the clock's, and the clock's row asks for it")
        self.assertIn("its base B does not stand within 2.5 mm of A", found["kept"])
        self.assertAlmostEqual(self.from_the_base(result, "C"), 2.6, places=6)
        self.assertEqual((result["nets_lengthened"], result["nets_missing"]), (0, 2))
        self.assertEqual(board.dumps(), before)
        # the same bus WITHOUT a base is what the record of 07:51 did: the data line goes towards the select, 4.75 mm
        # from the clock that stays where it is
        loose = self.bus_board(walls=[ABOVE, BELOW])
        old = tuned(loose, found=[group(["B", "A", "C"], tolerance=BUS_MM)])
        self.assertAlmostEqual(row_of(old, "C")["after_mm"], 12.75, places=4)
        self.assertAlmostEqual(self.from_the_base(old, "C"), 4.75, places=4)

    def test_where_the_base_gets_there_the_others_follow_it(self):
        board = self.bus_board()
        result = tuned(board, found=[self.BUS])
        found = result["groups"][0]
        self.assertIsNone(found["kept"])
        self.assertEqual([(row["net"], row["state"]) for row in found["nets"]],
                         [("B", "matched"), ("A", "target"), ("C", "matched")])
        for net in ("B", "C"):
            self.assertAlmostEqual(row_of(result, net)["after_mm"], 12.75, places=4, msg=net)   # 14 - 2.5 / 2
            self.assertAlmostEqual(lengths(board, [net])[net]["total_mm"], row_of(result, net)["after_mm"], places=6)
        self.assertLess(self.from_the_base(result, "C"), 0.01)
        self.assertEqual((result["nets_lengthened"], result["nets_missing"]), (2, 0))

    def test_a_data_line_without_room_stays_within_the_tolerance_of_the_base_that_got_there(self):
        """The clock gets there, the data line does not: it stands 2.15 mm from its clock then - it was 2.6 mm from
        it, and 2.5 mm are allowed. Nothing is taken back; the data line is said."""
        shut = [(13.0, 23.5, 21.6, 23.5), (13.0, 22.5, 21.6, 22.5)]         # walls on both sides of the data line
        board = self.bus_board(walls=shut)
        result = tuned(board, found=[self.BUS])
        self.assertIsNone(result["groups"][0]["kept"])
        clock, data = row_of(result, "B"), row_of(result, "C")
        self.assertEqual((clock["state"], data["state"], data["bumps"]), ("matched", "missing", 0))
        self.assertAlmostEqual(data["after_mm"], 10.6, places=6)
        self.assertAlmostEqual(clock["after_mm"], 12.75, places=4)
        self.assertIn("no room", data["reason"])
        self.assertAlmostEqual(self.from_the_base(result, "C"), 2.15, places=4)

    def test_a_net_that_cannot_follow_its_base_takes_back_all_the_group_got(self):
        """A data line 5 mm BELOW its clock, shut in: where the clock rises to the select's window (it has the room),
        that line would stand 9.75 mm below it. The clock may not rise above that line by more than the tolerance -
        so the bus is ONE transaction: the clock is laid, the line cannot follow, and the clock is taken back."""
        board = self.bus_board(walls=SHUT_IN, data=SHORT)
        before = board.dumps()
        design = Rules(board, None, None)
        exact = Exact(board, design)
        result = tune(board, [self.BUS], {"nets": {}}, design, exact=exact)
        found = result["groups"][0]
        clock, line = row_of(result, "B"), row_of(result, "C")
        self.assertEqual((clock["state"], clock["bumps"], clock["added_mm"], clock["after_mm"]), ("missing", 0, 0.0, 8.0))
        self.assertEqual((line["state"], line["bumps"], line["after_mm"]), ("missing", 0, 3.0))
        self.assertIn("C did not get there", found["kept"])
        self.assertIn("no room", line["reason"])
        self.assertIn("the group keeps what it had - C did not get there", clock["reason"])
        self.assertIsNone(clock["room_request"])
        self.assertEqual((result["nets_lengthened"], result["tracks_after"]), (0, result["tracks_before"]))
        self.assertEqual(board.dumps(), before)
        # the index of the exact check went back with the board: the clock's old track stands in it again and none of
        # its pieces - the same index judges the clock's meander anew, for a group that lets it rise
        again = tune(board, [group(["A", "B"], tolerance=BUS_MM)], {"nets": {}}, design, exact=exact)
        fresh = self.bus_board(walls=SHUT_IN, data=SHORT)
        alone = tuned(fresh, found=[group(["A", "B"], tolerance=BUS_MM)])
        self.assertEqual(row_of(again, "B")["state"], "matched")
        self.assertEqual((row_of(again, "B")["bumps"], row_of(again, "B")["after_mm"]),
                         (row_of(alone, "B")["bumps"], row_of(alone, "B")["after_mm"]))
        self.assertEqual([(track.start, track.end) for track in tracks_of(board, "B")],
                         [(track.start, track.end) for track in tracks_of(fresh, "B")])

    def test_a_net_of_a_group_that_keeps_what_it_had_is_lengthened_for_another_group_as_far_as_its_base_allows(self):
        tight = lanes(["B", "A", "C"], tolerance=1.0, base="B")              # the clock B has no room: the bus keeps what it had
        lines = {"A": A_LINE, "B": B_LINE, "C": C_LINE, "D": [(12.0, 27.0, 21.0, 27.0)]}      # D: 9 mm
        board = board_of(lines, walls=[ABOVE, BELOW])
        result = tuned(board, found=[tight, group(["C", "D"], tolerance=0.4)])
        bus, other = result["groups"]
        self.assertIn("its base B does not stand within 1 mm of A", bus["kept"])
        self.assertIsNone(other["kept"])
        self.assertEqual(row_of(result, "C", 1)["state"], "matched")         # 8.8 mm: the middle of the window below D ...
        self.assertAlmostEqual(row_of(result, "C", 1)["after_mm"], 8.8, places=4)
        self.assertEqual(row_of(result, "B", 0)["after_mm"], 8.0)            # ... 0.8 mm from its clock: within the bus's 1 mm
        self.assertEqual(row_of(result, "C", 0)["state"], "missing")
        self.assertIn("the group keeps what it had", row_of(result, "C", 0)["reason"])
        # where the other group asks for more than the clock allows (D of 9.8 mm: C at 9.6 mm, 1.6 mm above its
        # clock), the net is not lengthened at all - and says whose bound it is
        lines["D"] = [(12.0, 27.0, 21.8, 27.0)]
        board = board_of(lines, walls=[ABOVE, BELOW])
        before = board.dumps()
        result = tuned(board, found=[tight, group(["C", "D"], tolerance=0.4)])
        row = row_of(result, "C", 1)
        self.assertEqual((row["state"], row["bumps"], row["after_mm"]), ("missing", 0, 8.0))
        self.assertIn("it is not lengthened that far: it would stand more than 1 mm above B (8.0000 mm), the base of "
                      "group B A C", row["reason"])
        self.assertEqual(board.dumps(), before)

    def test_the_base_of_a_group_that_another_group_lengthens_takes_its_group_along(self):
        """B is the longer line's partner in one group and the BASE of another, whose net C stands beside it: B may
        not rise above C by more than the tolerance - both rise, in one transaction, or neither."""
        chain = [group(["A", "B"]), lanes(["B", "C"], base="B")]
        board = three_lines()
        result = tuned(board, found=chain)
        self.assertEqual((row_of(result, "B", 0)["state"], row_of(result, "C", 1)["state"]), ("matched", "matched"))
        self.assertAlmostEqual(row_of(result, "B", 0)["after_mm"], 11.9, places=4)
        self.assertAlmostEqual(row_of(result, "C", 1)["after_mm"], 11.8, places=4)
        self.assertIsNone(result["groups"][1]["kept"])
        # C shut in: it cannot follow - B goes back, and its first group says why B did not get there
        shut = [(13.0, 23.5, 19.0, 23.5), (13.0, 22.5, 19.0, 22.5)]
        board = three_lines(walls=shut)
        before = board.dumps()
        result = tuned(board, found=chain)
        self.assertEqual(board.dumps(), before)
        self.assertIn("C did not get there", result["groups"][1]["kept"])
        row = row_of(result, "B", 0)
        self.assertEqual((row["state"], row["bumps"], row["after_mm"]), ("missing", 0, 8.0))
        self.assertIn("it is not lengthened that far: it would stand more than 0.2 mm above C (8.0000 mm), a net of "
                      "group B C whose base it is", row["reason"])
        self.assertEqual(result["groups"][1]["spread_mm"], 0.0)


class AgainstTheBase(unittest.TestCase):
    """B-414 - CHECKER-2's finding of 2026-12-08 beside B-404's PASS: the budget of a clocked bus is between each signal
    and its CLOCK, either way; KiCad's skew - and with it the tuning - held every net against the LONGEST net of the
    group. buspirate5's Quad-SPI bus stood inside its budget and was 'outside'; system76_launch's clock was lengthened
    towards its chip select. Such a bus (pcbx.tune.groups `compared_to_base`; its select is no member any more) is held
    against its base: the clock B (8 mm) and its lines, 2.5 mm either way."""

    BUS = group(["B", "C"], tolerance=BUS_MM, base="B")                      # B: the clock; C: a data line
    LEAST = 0.2 * (2.0 * math.sqrt(2.0) - 2.0)                               # the least bump: `tune.amplitude_min`, no legs - 0.1657 mm
    JUST = 10.6 - BUS_MM + LEAST + 0.01                                      # where the clock is aimed for a line of 10.6 mm: 8.2757 mm

    def bus_board(self, walls=(), data=None, more=None) -> Board:
        return board_of({"B": B_LINE, "C": data or DATA, **(more or {})}, walls=walls)

    def test_the_base_is_lengthened_by_just_what_brings_the_net_above_it_inside(self):
        """The data line stands 2.6 mm above its clock, 2.5 mm are allowed: the clock gets the 0.1 mm and what no bump
        could add afterwards (the least bump and 0.01 mm) - 0.2757 mm, one low bump. Held against the LONGEST net, as
        before B-414, the clock went to the middle of the window under the line: 1.35 mm."""
        board = self.bus_board()
        result = tuned(board, found=[self.BUS])
        found = result["groups"][0]
        self.assertEqual((found["compared"], found["target_net"], found["kept"]), ("base", "B", None))
        clock, data = row_of(result, "B"), row_of(result, "C")
        self.assertEqual((clock["state"], data["state"], data["bumps"], data["added_mm"]), ("target", "within", 0, 0.0))
        self.assertGreaterEqual(clock["bumps"], 1)
        self.assertAlmostEqual(clock["after_mm"], self.JUST, delta=0.006)    # (a meander meets a length within 0.005 mm)
        self.assertAlmostEqual(found["target_mm"], clock["after_mm"], places=6)
        self.assertAlmostEqual(found["base_added_mm"], clock["added_mm"], places=6)      # what was laid on the clock: said
        self.assertAlmostEqual(found["base_added_mm"], self.JUST - 8.0, delta=0.006)
        self.assertLessEqual(data["after_mm"] - clock["after_mm"], BUS_MM)   # the line stands within the tolerance of its clock
        self.assertAlmostEqual(data["skew_mm"], data["after_mm"] - clock["after_mm"], places=4)
        self.assertIn("the base of the group: the others are measured against it; ", clock["reason"])
        self.assertIn("so that C stands within 2.5 mm of it", clock["reason"])
        self.assertIn("longer than B, its base: inside the tolerance of 2.5 mm", data["reason"])
        self.assertAlmostEqual(lengths(board, ["B"])["B"]["total_mm"], clock["after_mm"], places=6)
        self.assertEqual((result["nets_lengthened"], result["nets_missing"]), (1, 0))
        # the same two nets held against the longest (the lanes of a port): the clock to 10.6 - 2.5 / 2
        old = tuned(self.bus_board(), found=[lanes(["B", "C"], tolerance=BUS_MM, base="B")])
        self.assertAlmostEqual(row_of(old, "B")["after_mm"], 9.35, places=4)
        self.assertEqual((old["groups"][0]["target_net"], "compared" in old["groups"][0]), ("C", False))

    def test_a_net_below_its_base_is_brought_to_the_middle_under_it(self):
        board = self.bus_board(data=[(12.0, 23.0, 16.0, 23.0)])              # 4 mm: 4 mm under its clock
        result = tuned(board, found=[self.BUS])
        found = result["groups"][0]
        clock, data = row_of(result, "B"), row_of(result, "C")
        self.assertEqual((clock["state"], clock["bumps"], clock["added_mm"], clock["after_mm"], found["base_added_mm"]),
                         ("target", 0, 0.0, 8.0, 0.0))                       # nothing is laid on a clock no net stands above
        self.assertEqual(clock["reason"], "the base of the group: the others are measured against it")
        self.assertEqual((data["state"], found["kept"]), ("matched", None))
        self.assertAlmostEqual(data["after_mm"], 6.75, places=4)             # the clock as it stands - 2.5 / 2
        self.assertAlmostEqual(data["skew_mm"], -1.25, places=4)
        self.assertIn("1.2500 mm below B, its base", data["reason"])
        self.assertEqual((result["nets_lengthened"], result["nets_missing"]), (1, 0))

    def test_a_base_without_room_leaves_the_net_above_it_over_and_says_so(self):
        """Never a silent pass: the line stays 0.1 mm more than the tolerance above its clock - a meander only adds
        length -, the clock's row says what it lacks and both rows say whose room is missing."""
        board = self.bus_board(walls=[ABOVE, BELOW])                         # the clock has no room at all
        before = board.dumps()
        result = tuned(board, found=[self.BUS])
        found = result["groups"][0]
        clock, data = row_of(result, "B"), row_of(result, "C")
        self.assertEqual((clock["state"], clock["bumps"], clock["after_mm"]), ("missing", 0, 8.0))
        self.assertAlmostEqual(clock["missing_mm"], 0.1, places=4)           # 10.6 - 2.5 - 8
        for words in ("no room", "0.1000 mm still missing to bring C within 2.5 mm of it"):
            self.assertIn(words, clock["reason"])
        self.assertEqual((data["state"], data["bumps"], data["added_mm"]), ("over", 0, 0.0))
        self.assertAlmostEqual(data["over_mm"], 0.1, places=4)
        for words in ("0.1000 mm more than the 2.5 mm it may be longer than its base B",
                      "a meander only adds length, so B would have to be 0.1000 mm longer",
                      "the group keeps what it had - its base B does not stand within 2.5 mm of C", "no room"):
            self.assertIn(words, data["reason"])
        self.assertIn("its base B does not stand within 2.5 mm of C", found["kept"])
        self.assertEqual((found["base_added_mm"], result["nets_lengthened"], result["nets_missing"]), (0.0, 0, 1))
        self.assertEqual(board.dumps(), before)

    def test_a_base_takes_a_net_under_it_along_or_the_group_keeps_what_it_had(self):
        """A third line 2.4 mm under the clock: where the clock rises by 0.2757 mm for the line above it, that one would
        stand 2.6757 mm under it. So the bus is ONE transaction: the clock is laid and the line follows to the middle
        under it - or, shut in, cannot, and the clock is taken back: the line above stays `over`, and says why."""
        low = {"D": [(12.0, 27.0, 17.6, 27.0)]}                              # 5.6 mm
        bus = group(["B", "C", "D"], tolerance=BUS_MM, base="B")
        board = self.bus_board(more=low)
        result = tuned(board, found=[bus])
        found = result["groups"][0]
        self.assertIsNone(found["kept"])
        clock, line = row_of(result, "B"), row_of(result, "D")
        self.assertEqual((clock["state"], row_of(result, "C")["state"], line["state"]), ("target", "within", "matched"))
        self.assertAlmostEqual(clock["after_mm"], self.JUST, delta=0.006)
        self.assertAlmostEqual(line["after_mm"], clock["after_mm"] - BUS_MM / 2.0, places=4)      # the middle under the clock AS IT STANDS
        self.assertEqual((result["nets_lengthened"], result["nets_missing"]), (2, 0))
        shut = [(13.0, 27.5, 16.6, 27.5), (13.0, 26.5, 16.6, 26.5)]          # walls on both sides of the low line
        board = self.bus_board(walls=shut, more=low)
        before = board.dumps()
        result = tuned(board, found=[bus])
        found = result["groups"][0]
        clock, above, line = row_of(result, "B"), row_of(result, "C"), row_of(result, "D")
        self.assertIn("D did not get there", found["kept"])
        self.assertEqual((clock["state"], clock["bumps"], clock["after_mm"], found["base_added_mm"]), ("missing", 0, 8.0, 0.0))
        self.assertIn("the group keeps what it had - D did not get there", clock["reason"])
        self.assertIsNone(clock["room_request"])                             # the room that is missing is D's
        self.assertEqual((above["state"], line["state"], line["bumps"]), ("over", "within", 0))
        self.assertAlmostEqual(line["after_mm"], 5.6, places=6)
        self.assertIn("the group keeps what it had - D did not get there", above["reason"])
        self.assertEqual((result["nets_lengthened"], result["tracks_after"]), (0, result["tracks_before"]))
        self.assertEqual(board.dumps(), before)

    def test_the_command_ends_open_where_a_net_stays_above_its_base_and_says_what_was_laid_on_a_base(self):
        from pcbx import params
        from pcbx.tune import cli

        def told(board) -> tuple:
            rules = {"nets": {}}
            setup = {"board": board, "rules": rules, "found": [self.BUS], "unnamed": [], "context": params.Context(board=board, rules=rules)}
            project = types.SimpleNamespace(dir=Path(board.path).parent, name=Path(board.path).stem, rules=lambda: Rules(board, None, None))
            arguments = types.SimpleNamespace(out=str(TMP / f"command_bus_{uuid.uuid4().hex[:6]}"), keep_partial=False, locked=False)
            judged = {"board": "", "length_violations": 0, "skew_violations": 0, "said": [], "errors_new": {}, "unconnected": 0,
                      "unconnected_before": 0}
            with mock.patch.object(cli, "_setup", return_value=setup), mock.patch("pcbx.tune.judge.judge", return_value=judged), \
                    mock.patch("pcbx.tune.length.height_counts", return_value=True):
                return cli._tune(project, arguments)

        result, warnings, errors = told(self.bus_board())
        self.assertEqual((errors, len(warnings)), ([], 1))                   # every net inside; what the clock got is said
        self.assertIn("group B C: ", warnings[0])
        self.assertIn("mm were laid on its base B - a net of the group stood more than the tolerance above it", warnings[0])
        result, warnings, errors = told(self.bus_board(walls=[ABOVE, BELOW]))        # the clock has no room: exit 1, twice said
        self.assertEqual([entry["code"] for entry in errors], ["open", "open"])
        self.assertIn("1 net(s) still miss length, the first: B of group B C lacks 0.1 mm", errors[0]["message"])
        self.assertIn("1 net(s) stand more than the tolerance above the base of their group, the first: C of group B C by 0.1 mm",
                      errors[1]["message"])
        self.assertTrue(any("group B C: keeps what it had - its base B does not stand within 2.5 mm of C" in line for line in warnings), warnings)
        self.assertFalse(any("longer than their window allows" in line for line in warnings), warnings)      # (that sentence is a window's)

    def test_the_judge_holds_each_board_under_the_rules_of_its_own_base(self):
        """pcbx.tune.judge.judge: the tuning lengthened the clock - the window of the tuned board stands round the clock
        as it is NOW, the window of the board before round the clock as it WAS (KiCad itself is not asked here)."""
        from pcbx.tune import judge
        board, earlier = self.bus_board(), self.bus_board()
        tuned(board, found=[self.BUS])
        seen = []

        def judged(project, source, folder, block, names):
            seen.append((Path(folder).name, list(names), block))
            return {"board": str(source), "errors": 0, "errors_by_type": {}, "unconnected": 0, "said": [], "severities_changed": {},
                    "length_violations": 0, "skew_violations": 0}

        project = types.SimpleNamespace(dir=Path(earlier.path).parent, name="lines", pcb_path=Path(earlier.path))
        with mock.patch.object(judge, "_judged", side_effect=judged):
            told = judge.judge(project, board, TMP / f"judge_{uuid.uuid4().hex[:6]}", [self.BUS], untuned=earlier)
        self.assertEqual([name for name, _names, _block in seen], ["judge", "before"])
        self.assertEqual((told["rules"], told["rules_before"]), (seen[0][1], seen[1][1]))
        self.assertEqual(told["clocks_before"], {"B": 8.0})
        self.assertAlmostEqual(told["clocks"]["B"], self.JUST, delta=0.006)
        self.assertEqual(told["rules_before"], ["pcbx test: each net within 2.5 mm of B (8 mm when these rules were written)",
                                                "pcbx base B C: B was 8 mm when these rules were written - write them again"])
        self.assertIn("\t(constraint length (min 5.5mm) (max 10.5mm)))", seen[1][2])        # C, 10.6 mm, breaks it: 0.1 mm over
        self.assertNotEqual(seen[0][2], seen[1][2])
        self.assertTrue(told["rules"][0].startswith("pcbx test: each net within 2.5 mm of B (8.2"), told["rules"])
        # a pair has no base: one block for both boards, as it always was - and no board is loaded for it
        seen.clear()
        with mock.patch.object(judge, "_judged", side_effect=judged):
            told = judge.judge(project, board, TMP / f"judge_{uuid.uuid4().hex[:6]}", [group(["B", "C"], tolerance=BUS_MM)], untuned=earlier)
        self.assertEqual((seen[0][1], seen[1][1], seen[0][2] == seen[1][2]), (["pcbx test"], ["pcbx test"], True))
        self.assertEqual(("clocks" in told, "rules_before" in told), (False, False))


class TheLegsOfALane(unittest.TestCase):
    """B-418 - THE LANE'S SUM: the legs of a lane are held to the sum over their row, not each to its share (module text
    of pcbx.tune.meander; the arithmetic is pcbx.tune.groups.lane_state's). Measured on system76_launch with `pcbx tune
    run` (2026-12-09): held to their shares, a SuperSpeed leg 0.0811 mm apart (share 0.07) was `open` and two USB 2.0 legs
    of 1.51 and 1.53 mm (share 1.5) got two bumps each, a third of 1.86 mm was `open` - every one in a lane that was
    inside its budget (0.0811 of 0.15 mm; 1.98, 1.96 and 1.87 of 3 mm)."""

    RULES = {"nets": {}, "pairs": [{"p": "P", "n": "N", "gap_mm": 0.2}, {"p": "Q", "n": "R", "gap_mm": 0.2}]}

    def planned(self, lengths, found, expected, **more):
        want = plan(lengths, found, **more)
        self.assertEqual(sorted(want), sorted(expected))
        for net, value in expected.items():
            self.assertAlmostEqual(want[net], value, places=6, msg=net)
        return want

    def lane_board(self, q_end: float) -> Board:
        """Two pairs, tracks 0.2 mm wide and 0.2 mm apart: P (8.5 mm) / N (8 mm) at y = 18 / 18.4 - 0.5 mm apart - and
        Q (from 12 to `q_end`) / R (8 mm) at y = 24 / 24.4."""
        return board_of({"P": [(12.0, 18.0, 20.5, 18.0)], "N": [(12.0, 18.4, 20.0, 18.4)],
                         "Q": [(12.0, 24.0, q_end, 24.0)], "R": [(12.0, 24.4, 20.0, 24.4)]}, pad=0.2)

    def legs(self, share=0.3, whole=0.6) -> list:
        """The two pairs as the legs of ONE lane: a share of 0.3 mm each, 0.6 mm for the lane."""
        return [leg(["P", "N"], share, whole, [["Q", "R"]]), leg(["Q", "R"], share, whole, [["P", "N"]])]

    def test_a_leg_above_its_share_is_planned_nothing_where_its_lanes_sum_is_inside(self):
        # the four legs of system76_launch in numbers (the first leg above its share, the second as its other leg stood)
        for lengths, share, whole in (({"A+": 122.9535, "A-": 122.8724, "B+": 2.267708, "B-": 2.267708}, 0.07, 0.15),
                                      ({"A+": 13.7322, "A-": 15.5929, "B+": 10.0, "B-": 10.008}, 1.5, 3.0),
                                      ({"A+": 10.0, "A-": 11.5123, "B+": 20.4689, "B-": 20.0}, 1.5, 3.0),
                                      ({"A+": 10.0, "A-": 11.5324, "B+": 20.428, "B-": 20.0}, 1.5, 3.0)):
            lane = [leg(["A+", "A-"], share, whole, [["B+", "B-"]]), leg(["B+", "B-"], share, whole, [["A+", "A-"]])]
            self.planned(lengths, lane, lengths)
            # ... where the same pair, held to its share alone as it was until B-418, is planned to the middle under it
            short, long = sorted(("A+", "A-"), key=lambda net: lengths[net])
            alone = plan(lengths, [group(["A+", "A-"], share, kind="pair_skew")])
            self.assertAlmostEqual(alone[short], lengths[long] - share / 2.0, places=9)
            # a leg whose row is not whole - its other leg is no group here - is held to its share as well
            self.assertAlmostEqual(plan(lengths, lane[:1])[short], lengths[long] - share / 2.0, places=9)

    def test_of_a_row_that_is_outside_one_leg_is_planned_by_just_what_brings_it_inside(self):
        lane = [leg(["A+", "A-"], 0.07, 0.15, [["B+", "B-"]]), leg(["B+", "B-"], 0.07, 0.15, [["A+", "A-"]])]
        lengths = {"A+": 10.0, "A-": 9.88, "B+": 5.0, "B-": 4.94}                  # 0.12 + 0.06 of 0.15 mm: outside
        # ONE leg, the one that takes most of the lane: the other leaves it 0.09 mm - it shall stand 0.08 mm apart (two
        # shape.EQUAL_MM inside, where no least length of a meander is named); the other leg is not touched
        self.planned(lengths, lane, dict(lengths, **{"A-": 9.92}))
        # with the least length a meander adds (0.1657 mm) half of what is left to the leg is less: 0.045 mm apart
        self.planned(lengths, lane, dict(lengths, **{"A-": 9.955}), smallest=0.1657)
        # held to its share the first leg was planned to the middle under 0.07 mm: 0.085 mm on it, where 0.04 mm bring the
        # lane inside (the second is within its share either way)
        shares = plan(lengths, [group(["A+", "A-"], 0.07, kind="pair_skew"), group(["B+", "B-"], 0.07, kind="pair_skew")])
        self.assertAlmostEqual(shares["A-"], 9.965, places=9)
        # the leg that takes most does not get there: the other one gives - it is left 0.03 mm and shall stand 0.02 apart
        self.planned(lengths, lane, dict(lengths, **{"B-": 4.98}), stuck=["A-"])
        self.planned(lengths, lane, lengths, stuck=["A-", "B-"])
        want = plan(lengths, lane)
        self.assertEqual(plan(want, lane), want, "a plan that is met moves nothing")

    def test_three_legs_in_a_row_a_fork_and_a_row_the_other_legs_fill_alone(self):
        first, middle, last = ["F+", "F-"], ["M+", "M-"], ["L+", "L-"]
        row = [leg(first, 1.0, 3.0, [middle], legs=3), leg(middle, 1.0, 3.0, [first, last], ends=False, legs=3),
               leg(last, 1.0, 3.0, [middle], legs=3)]
        # public_motormonster's lane (socket - array - resistors - controller), 1.4 + 1.2 + 0.9 = 3.5 of 3 mm: the leg that
        # takes most is left 0.9 mm by the other two and shall stand 0.89 mm apart
        lengths = {"F+": 11.4, "F-": 10.0, "M+": 21.2, "M-": 20.0, "L+": 30.9, "L-": 30.0}
        self.planned(lengths, row, dict(lengths, **{"F-": 10.51}))
        # the other legs alone fill the row (0.14 + 0.14 + 0.02 of 0.15 mm): the first leg goes to the middle under its
        # share (0.025 mm apart), then the next is left 0.105 mm and shall stand 0.095 mm apart - one after the other
        tight = [leg(first, 0.05, 0.15, [middle], legs=3), leg(middle, 0.05, 0.15, [first, last], ends=False, legs=3),
                 leg(last, 0.05, 0.15, [middle], legs=3)]
        lengths = {"F+": 10.14, "F-": 10.0, "M+": 20.14, "M-": 20.0, "L+": 30.02, "L-": 30.0}
        self.planned(lengths, tight, dict(lengths, **{"F-": 10.115, "M-": 20.045}))
        # a fork (cynthion's TARGET port): two rows through the trunk. The row trunk - A (1.6 + 1.7 of 3 mm) is outside, the
        # row trunk - C (1.6 + 0.2) is not: the leg that takes most of the row that is outside is planned, C is left alone
        trunk, a, c = ["T+", "T-"], ["A+", "A-"], ["C+", "C-"]
        fork = [leg(trunk, 1.5, 3.0, [a, c]), leg(a, 1.5, 3.0, [trunk]), leg(c, 1.5, 3.0, [trunk])]
        lengths = {"T+": 11.6, "T-": 10.0, "A+": 21.7, "A-": 20.0, "C+": 30.2, "C-": 30.0}
        self.planned(lengths, fork, dict(lengths, **{"A-": 20.31}))

    def test_on_the_board_a_leg_above_its_share_is_left_as_it_is_where_its_lane_is_inside(self):
        board = self.lane_board(20.0)                                       # 0.5 + 0 of 0.6 mm; the share is 0.3 mm
        before = [(track.net, track.start, track.end) for track in board.tracks]
        result = tune(board, self.legs(), self.RULES, Rules(board, None, None))
        self.assertEqual([(track.net, track.start, track.end) for track in board.tracks], before)      # nothing is bent
        self.assertEqual((result["nets_lengthened"], result["nets_missing"]), (0, 0))
        row = row_of(result, "N")
        self.assertEqual((row["state"], row["bumps"], row["missing_mm"]), ("within", 0, 0.0))
        self.assertEqual(row["reason"], "0.5000 mm shorter than P: above its share of 0.3 mm, and in order - the sum over its "
                                        "lane's 2 legs is 0.5000 of 0.6 mm (this leg 0.5000 mm, group Q R 0.0000 mm)")
        self.assertEqual(result["groups"][0]["lane_sum"],
                         {"in_order": True, "cap_mm": 0.55, "whole_mm": 0.6,
                          "rows": [{"legs": ["group P N", "group Q R"], "taken": 0.833333, "inside": True}]})
        self.assertEqual(result["groups"][0]["tolerance_mm"], 0.3)          # (its share is what the group still says)
        # the rule each leg is written as, round the lane as routed: its lengths are asked with the bases'
        measured = clocks_of(board, self.legs(), True, {})
        self.assertEqual({net: round(length, 4) for net, length in measured.items()}, {"N": 8.0, "P": 8.5, "Q": 8.0, "R": 8.0})
        _text, names, _skipped = rules_text(self.legs(), clocks=measured)
        self.assertTrue(names[0].startswith("pcbx test: within 0.55 mm - the leg as routed (0.5 mm)"), names)
        self.assertTrue(names[1].startswith("pcbx test: within 0.05 mm - the leg as routed (0 mm)"), names)
        # held to its share alone, as until B-418, the same pair is bent: 0.35 mm on N
        board = self.lane_board(20.0)
        alone = tune(board, [group(["P", "N"], 0.3, kind="pair_skew")], self.RULES, Rules(board, None, None))
        row = row_of(alone, "N")
        self.assertEqual(row["state"], "matched", row["reason"])
        self.assertGreater(row["added_mm"], 0.2)                            # 0.5 mm apart, 0.3 allowed: 0.2 mm and more

    def test_on_the_board_a_lane_that_is_outside_gets_one_leg_bent_by_the_least_length(self):
        board = self.lane_board(20.2)                                       # 0.5 + 0.2 of 0.6 mm: outside
        others = [(track.net, track.start, track.end) for track in board.tracks if track.net in ("P", "Q", "R")]
        result = tune(board, self.legs(), self.RULES, Rules(board, None, None))
        n, r = row_of(result, "N"), row_of(result, "R", of=1)
        # N alone is lengthened - the leg that takes most of the lane; the other leg leaves it 0.4 mm, and it comes just
        # inside: by the least length a meander adds (0.1657 mm) and two shape.EQUAL_MM - 0.2243 mm apart, 0.2757 mm added
        self.assertEqual((n["state"], r["state"], r["bumps"], r["added_mm"]), ("matched", "within", 0, 0.0), n["reason"])
        self.assertAlmostEqual(n["added_mm"], 0.5 - (0.4 - (0.2 * (2.0 * math.sqrt(2.0) - 2.0) + 0.01)), delta=0.006)
        self.assertEqual([(track.net, track.start, track.end) for track in board.tracks if track.net in ("P", "Q", "R")], others)
        for entry in result["groups"]:
            self.assertTrue(entry["lane_sum"]["in_order"] and entry["lane_sum"]["rows"][0]["inside"], entry["lane_sum"])
        self.assertEqual((result["nets_lengthened"], result["nets_missing"]), (1, 0))
        # held to their shares (until B-418) N was bent further - towards the middle under its 0.3 mm
        board = self.lane_board(20.2)
        shares = tune(board, [group(["P", "N"], 0.3, kind="pair_skew"), group(["Q", "R"], 0.3, kind="pair_skew")], self.RULES,
                      Rules(board, None, None))
        self.assertLess(n["added_mm"], row_of(shares, "N")["added_mm"] - 0.02)

    def shut_in_board(self, p_end: float, q_end: float) -> Board:
        """P (from 12 to `p_end`) at y = 18; N (8 mm) at y = 23 between two walls 0.5 mm beside it - no bump stands on it;
        Q (from 12 to `q_end`) / R (8 mm) at y = 26 / 26.4 with room."""
        return board_of({"P": [(12.0, 18.0, p_end, 18.0)], "N": [(12.0, 23.0, 20.0, 23.0)],
                         "Q": [(12.0, 26.0, q_end, 26.0)], "R": [(12.0, 26.4, 20.0, 26.4)]},
                        walls=[(11.5, 23.5, 20.5, 23.5), (11.5, 22.5, 20.5, 22.5)], pad=0.2)

    def test_where_the_leg_that_takes_most_has_no_room_the_other_leg_of_the_row_gives(self):
        # 0.5 + 0.2 of 0.6 mm: outside. N - the leg that takes most - is shut in; the other leg is within its share and
        # GIVES: N's 0.5 mm leave it 0.1 mm, it comes 0.05 mm apart (half of what is left: less than the least bump)
        board = self.shut_in_board(20.5, 20.2)
        result = tune(board, self.legs(), {"nets": {}, "pairs": [{"p": "Q", "n": "R", "gap_mm": 0.2}]}, Rules(board, None, None))
        n, r = row_of(result, "N"), row_of(result, "R", of=1)
        self.assertEqual((n["state"], n["bumps"], r["state"]), ("within", 0, "matched"), (n["reason"], r["reason"]))
        self.assertAlmostEqual(r["added_mm"], 0.15, delta=0.006)
        self.assertIn("0.5000 mm shorter than P: above its share of 0.3 mm, and in order - the sum over its lane's 2 legs is", n["reason"])
        self.assertEqual((result["nets_missing"], [entry["lane_sum"]["in_order"] for entry in result["groups"]]), (0, [True, True]))

    def test_a_lane_no_leg_can_bring_inside_says_what_the_leg_lacks_by_its_lane(self):
        # 0.7 + 0 of 0.6 mm: N is shut in, and the other leg has nothing to give. N lacks what brings the LANE inside
        # (0.7 - 0.6), not what brings it to its share (0.7 - 0.3) - and its row says the lane
        board = self.shut_in_board(20.7, 20.0)
        result = tune(board, self.legs(), {"nets": {}, "pairs": [{"p": "Q", "n": "R", "gap_mm": 0.2}]}, Rules(board, None, None))
        row = row_of(result, "N")
        self.assertEqual((row["state"], row["missing_mm"]), ("missing", 0.1), row["reason"])
        self.assertIn("0.1000 mm still missing to bring its lane inside - the sum over its lane's 2 legs is 0.7000 of 0.6 mm "
                      "(this leg 0.7000 mm, group Q R 0.0000 mm)", row["reason"])
        self.assertEqual([entry["lane_sum"]["in_order"] for entry in result["groups"]], [False, True])
        self.assertEqual([entry["lane_sum"]["rows"][0]["inside"] for entry in result["groups"]], [False, False])
        self.assertEqual(result["nets_missing"], 1)
        self.assertEqual(sorted(row["state"] for row in result["groups"][1]["nets"]), ["target", "within"])     # Q and R: equal

    def test_the_account_of_the_published_board_holds_a_leg_by_its_lane(self):
        for q_end, inside, outside, missing in ((20.0, 2, 0, []), (20.2, 1, 1, [{"net": "N", "missing_mm": 0.1}])):
            board = self.lane_board(q_end)
            run = _Run(TMP / f"run_{uuid.uuid4().hex[:6]}")
            record = {"found": self.legs(), "summary": {}, "tuning": None, "use_height": True, "unnamed": [], "parameters": [],
                      "error": None}
            final = stage.account(run, record, board, {})["final"]
            self.assertEqual((final["groups_inside"], final["groups_outside"]), (inside, outside))
            first, second = final["rows"]
            self.assertEqual((first["missing"], first["ok"], first["lane_sum"]["in_order"]), (missing, not missing, not missing))
            self.assertEqual((second["missing"], second["ok"], second["lane_sum"]["in_order"]), ([], True, True))
            self.assertEqual(first["tolerance_mm"], 0.3)


class TheLowestBump(unittest.TestCase):
    """B-418 (4) - where less is asked of a stretch than its lowest bump adds, and the net with that bump still stands
    inside its groups, exactly that bump is laid. Until then such a net was `missing` and nothing was laid:
    system76_launch's /USB/AR_TX-, 0.0811 mm from its other line where 0.07 mm were allowed, was aimed at the middle
    (0.046 mm to add), and the lowest bump adds 0.080 mm - it would have ended 0.0009 mm from the other line."""

    RULES = {"nets": {}, "pairs": [{"p": "P", "n": "N", "gap_mm": 0.2}]}
    PAIR_LOW = (4.0 - 2.0 * math.sqrt(2.0)) / 10.0             # 0.1172 mm: the lowest bump of a line beside its partner here
    LINE_LOW = 0.2 * (2.0 * math.sqrt(2.0) - 2.0)              # 0.1657 mm: the lowest bump of a single line

    def tuned_pair(self, apart: float, tolerance: float, n_y: float = 18.4):
        """P is `apart` mm longer than N (8 mm); N beside P (y = 18.4) or alone (y = 23). -> (the row of N, of P)"""
        board = board_of({"P": [(12.0, 18.0, 20.0 + apart, 18.0)], "N": [(12.0, n_y, 20.0, n_y)]}, pad=0.2)
        result = tune(board, [group(["P", "N"], tolerance=tolerance, kind="pair_skew")], self.RULES, Rules(board, None, None))
        return row_of(result, "N"), row_of(result, "P")

    def test_the_lowest_bump_is_laid_where_less_is_asked_and_the_pair_then_stands_inside(self):
        # 0.12 mm apart, 0.07 allowed: the middle asks 0.085 mm, the lowest bump adds 0.1172 - N ends 0.003 mm under P
        n, p = self.tuned_pair(0.12, 0.07)
        self.assertEqual((n["state"], n["bumps"], p["state"]), ("matched", 1, "target"), n["reason"])
        self.assertAlmostEqual(n["added_mm"], self.PAIR_LOW, delta=0.006)
        # a single line the same: 0.25 mm apart, 0.2 allowed - 0.15 mm asked, its lowest bump adds 0.1657
        n, p = self.tuned_pair(0.25, 0.2, n_y=23.0)
        self.assertEqual((n["state"], n["bumps"], p["state"]), ("matched", 1, "target"), n["reason"])
        self.assertAlmostEqual(n["added_mm"], self.LINE_LOW, delta=0.006)

    def test_a_net_that_stands_inside_gets_no_bump_for_the_middle_of_its_window_alone(self):
        # the lowest bump is for a net that still LACKS length (`must`): one that stands inside after an earlier stretch
        # is left there - system76_launch's /USB/CL_RX1 stands 0.119 mm apart of 0.15 after one bump, as it always did;
        # a second bump for the middle of the window would be copper nobody needs
        for must, bumps in ((0.0, 0), (0.01, 1)):
            board = board_of({"P": [(12.0, 18.0, 20.21, 18.0)], "N": [(12.0, 23.0, 20.0, 23.0)]}, pad=0.2)
            design = Rules(board, None, None)
            context = meander_module.params.Context(board=board, rules={"nets": {}})
            done = meander_module._lengthen(board, Exact(board, design), "N", 0.11, context, slack=0.001, over=0.09, must=must)
            self.assertEqual((done["bumps"], round(done["added"], 2)), (bumps, round(bumps * self.LINE_LOW, 2)), done["said"])

    def test_one_line_of_a_pair_may_pass_the_other_inside_the_tolerance(self):
        # 0.10 and 0.08 mm apart, 0.07 allowed: with its lowest bump N is the longer line by 0.017 and 0.037 mm - the pair
        # stands inside the other way round, and P is measured against N
        for apart in (0.10, 0.08):
            n, p = self.tuned_pair(apart, 0.07)
            self.assertEqual((n["state"], n["bumps"], p["state"], p["bumps"]), ("target", 1, "within", 0), (n["reason"], p["reason"]))
            self.assertAlmostEqual(n["after_mm"] - p["after_mm"], self.PAIR_LOW - apart, delta=0.006)
            self.assertLess(abs(n["after_mm"] - p["after_mm"]), 0.07)

    def test_where_the_lowest_bump_would_leave_the_net_outside_nothing_is_laid(self):
        # 0.04 mm apart, 0.03 allowed: the lowest bump would put N 0.077 mm above P - nothing is laid, N says what it misses
        n, p = self.tuned_pair(0.04, 0.03)
        self.assertEqual((n["state"], n["bumps"], n["added_mm"], n["missing_mm"]), ("missing", 0, 0.0, 0.01), n["reason"])
        self.assertIn("is less than the lowest bump adds", n["reason"])
        # a net of a LARGER group never passes its longest net (it would become the measure of all the others): B is
        # 0.12 mm under A, 0.1 allowed - the lowest bump would put it 0.046 mm above A
        board = board_of({"A": [(12.0, 14.0, 24.0, 14.0)], "B": [(12.0, 18.0, 23.88, 18.0)], "C": [(12.0, 23.0, 23.95, 23.0)]})
        result = tune(board, [group(["A", "B", "C"], tolerance=0.1)], {"nets": {}}, Rules(board, None, None))
        self.assertEqual([(row["net"], row["state"], row["bumps"]) for row in result["groups"][0]["nets"]],
                         [("A", "target", 0), ("B", "missing", 0), ("C", "within", 0)])
        # ... and gets it where it then stands under the longest: 0.21 mm under A, 0.2 allowed - 0.11 asked, 0.1657 laid
        board = board_of({"A": [(12.0, 14.0, 24.0, 14.0)], "B": [(12.0, 18.0, 23.79, 18.0)], "C": [(12.0, 23.0, 23.95, 23.0)]})
        result = tune(board, [group(["A", "B", "C"], tolerance=0.2)], {"nets": {}}, Rules(board, None, None))
        row = row_of(result, "B")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 1), row["reason"])
        self.assertAlmostEqual(row["added_mm"], self.LINE_LOW, delta=0.006)


class _Design:
    """The board's rules with one custom rule more in their list - what `tune` reads of a project's own pair rules
    (pcbx.designrules.Rules.custom: rules with a name and their constraints)."""

    def __init__(self, design, name="dp of the project", **constraint):
        self._design = design
        self.custom = list(design.custom) + [types.SimpleNamespace(name=name, layer=None, constraints=[constraint])]

    def __getattr__(self, name):
        return getattr(self._design, name)


class Pair(unittest.TestCase):
    RULES = {"nets": {}, "pairs": [{"p": "P", "n": "N", "gap_mm": 0.2}]}
    # 0.5 mm short, to the middle of the window: 0.45 mm on three bumps without legs, 0.15 mm each - a bump of the
    # amplitude a adds a (2 sqrt 2 - 2)
    HIGH = 0.15 / (2.0 * math.sqrt(2.0) - 2.0)                              # 0.181066 mm

    def pair_board(self, n_at: float) -> Board:
        """P at y = 18 (8.5 mm), N beside it at y = `n_at` (8 mm): tracks 0.2 mm wide, 0.2 mm apart."""
        return board_of({"P": [(12.0, 18.0, 20.5, 18.0)], "N": [(12.0, n_at, 20.0, n_at)]}, pad=0.2)

    def test_the_shorter_line_gets_low_bumps_without_legs_away_from_the_other_line(self):
        board = self.pair_board(18.4)
        result = tune(board, [group(["P", "N"], tolerance=0.1, kind="pair_skew")], self.RULES, Rules(board, None, None))
        self.assertEqual(row_of(result, "P")["state"], "target")
        row = row_of(result, "N")
        self.assertEqual((row["state"], row["bumps"], row["before_mm"]), ("matched", 3, 8.0), row["reason"])
        self.assertAlmostEqual(row["after_mm"], 8.45, places=4)
        laid = tracks_of(board, "N")
        heights = [point[1] for point in corners_of(board, "N")]
        self.assertAlmostEqual(min(heights), 18.4, places=6)                # nothing toward P
        self.assertAlmostEqual(max(heights), 18.4 + self.HIGH, places=5)    # the pair's gap at a bump: 0.381 mm, under two gaps
        self.assertLess(max(heights) - 18.0 - 0.2, 2 * 0.2)
        level = [track for track in laid if abs(track.start[1] - track.end[1]) < 1e-9]
        self.assertTrue(all(track.length >= 0.6 - 1e-6 for track in level)) # every straight piece three widths long
        slanted = [track for track in laid if track not in level]
        self.assertEqual(len(slanted), 6)                                   # up and down, no legs
        for track in slanted:
            self.assertAlmostEqual(abs(track.end[0] - track.start[0]), abs(track.end[1] - track.start[1]), places=5)

    def test_on_the_other_side_of_its_partner_the_bumps_point_the_other_way(self):
        board = self.pair_board(17.6)
        result = tune(board, [group(["P", "N"], tolerance=0.1, kind="pair_skew")], self.RULES, Rules(board, None, None))
        row = row_of(result, "N")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 3), row["reason"])
        heights = [point[1] for point in corners_of(board, "N")]
        self.assertAlmostEqual(max(heights), 17.6, places=6)
        self.assertAlmostEqual(min(heights), 17.6 - self.HIGH, places=5)


    def test_a_stretch_the_other_line_does_not_run_beside_is_bent_as_a_single_line(self):
        """N parts from P after 1.5 mm - too short for a low bump - and runs 6.6 mm away from it: there it is a single
        line. It lacks 0.4 mm; 0.35 mm (to the middle of the window) are two bumps without legs of 0.175 mm each."""
        board = board_of({"P": [(12.0, 18.0, 20.5, 18.0)], "N": [(12.0, 18.4, 13.5, 18.4), (13.5, 18.4, 13.5, 25.0)]}, pad=0.2)
        result = tune(board, [group(["P", "N"], tolerance=0.1, kind="pair_skew")], self.RULES, Rules(board, None, None))
        row = row_of(result, "N")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 2), row["reason"])
        self.assertAlmostEqual(row["before_mm"], 8.1, places=6)
        self.assertAlmostEqual(row["after_mm"], 8.45, places=4)
        self.assertIn(((12.0, 18.4), (13.5, 18.4)), [(track.start, track.end) for track in tracks_of(board, "N")],
                      "the piece beside P is as it was")
        off_the_leg = [point for point in corners_of(board, "N") if abs(point[0] - 13.5) > 1e-6 and point[1] > 18.4 + 1e-6]
        self.assertEqual(len({point for point in off_the_leg}), 4, "two bumps without legs: two top corners each")
        high = 0.175 / (2.0 * math.sqrt(2.0) - 2.0)
        for point in off_the_leg:
            self.assertAlmostEqual(abs(point[0] - 13.5), high, places=5)
            self.assertGreater(point[1], 18.4 + 0.6, "a leg gap from the piece of its own net it parts from")

    def test_a_line_that_is_not_coupled_still_bends_away_from_its_partner(self):
        """N runs 1.0 mm beside P (0.8 mm of copper: more than two gaps, so it is bent as a single line) - on the side of
        P that a single line's bumps would take first. They stand on the other side: 0.45 mm on two bumps without legs."""
        board = self.pair_board(17.0)
        result = tune(board, [group(["P", "N"], tolerance=0.1, kind="pair_skew")], self.RULES, Rules(board, None, None))
        row = row_of(result, "N")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 2), row["reason"])
        self.assertAlmostEqual(row["after_mm"], 8.45, places=4)
        heights = [point[1] for point in corners_of(board, "N")]
        self.assertAlmostEqual(max(heights), 17.0, places=6)                # nothing towards P
        self.assertAlmostEqual(min(heights), 17.0 - 0.225 / (2.0 * math.sqrt(2.0) - 2.0), places=5)

    def test_the_projects_own_pair_rules_are_kept(self):
        """A custom rule of the project that bounds a pair's gap (`diff_pair_gap` with a max) or its uncoupled length
        (`diff_pair_uncoupled`): KiCad's DRC of the result counts what passes them - and a bump on one line widens the
        gap there and is uncoupled length. With the first no bump is laid beside the other line; with the second no
        line of a pair is lengthened at all; a rule that bounds neither is nothing to the tuning."""
        found = [group(["P", "N"], tolerance=0.1, kind="pair_skew")]
        board = self.pair_board(18.4)
        before = board.dumps()
        design = _Design(Rules(board, None, None), type="diff_pair_gap", min=0.15, max=0.25)
        row = row_of(tune(board, found, self.RULES, design), "N")
        self.assertEqual((row["state"], row["bumps"]), ("missing", 0))
        self.assertIn("'dp of the project' bounds the pair's gap at 0.25 mm - no bump is laid there", row["reason"])
        self.assertEqual(board.dumps(), before)
        design = _Design(Rules(board, None, None), type="diff_pair_uncoupled", max=5.0)
        result = tune(board, found, self.RULES, design)
        self.assertIn("'dp of the project' bounds the uncoupled length of a differential pair at 5 mm",
                      result["groups"][0]["not_tuned"])
        row = row_of(result, "N")
        self.assertEqual((row["state"], row["bumps"]), ("missing", 0))
        self.assertIn("the group is not tuned", row["reason"])
        self.assertEqual(board.dumps(), before)
        design = _Design(Rules(board, None, None), type="diff_pair_gap", min=0.15)      # no `max`: nothing is bounded
        row = row_of(tune(board, found, self.RULES, design), "N")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 3), row["reason"])

    def test_a_pair_whose_gap_is_too_small_for_a_low_bump_says_so(self):
        board = self.pair_board(18.3)                                       # 0.1 mm apart: a bump under one gap is under 0.1 mm high
        before = board.dumps()
        rules = {"nets": {}, "pairs": [{"p": "P", "n": "N", "gap_mm": 0.1}]}
        result = tune(board, [group(["P", "N"], tolerance=0.1, kind="pair_skew")], rules, Rules(board, None, None))
        row = row_of(result, "N")
        self.assertEqual((row["state"], row["bumps"]), ("missing", 0))
        self.assertAlmostEqual(row["missing_mm"], 0.4, places=4)
        self.assertIn("no amplitude is laid with these values", row["reason"])
        self.assertEqual(board.dumps(), before)


class Calls(unittest.TestCase):
    def test_apply_false_reports_the_same_and_leaves_the_board(self):
        board = two_lines(walls=[ABOVE])
        before = board.dumps()
        tried = tuned(board, apply=False)
        self.assertEqual(board.dumps(), before)
        done = tuned(two_lines(walls=[ABOVE]))
        for result in (tried, done):
            result.pop("seconds")
        self.assertEqual(tried, done)
        self.assertEqual(row_of(tried, "B")["state"], "matched")

    def test_the_same_input_gives_the_same_copper(self):
        first, second = two_lines(walls=[ABOVE, LOW]), two_lines(walls=[ABOVE, LOW])
        tuned(first)
        tuned(second)
        self.assertEqual(first.dumps(), second.dumps())

    def test_a_group_without_a_tolerance_a_rule_or_with_a_window_is_passed(self):
        board = two_lines()
        before = board.dumps()
        found = [group(["A", "B"], tolerance=None), group(["A", "B"], rule=False), group(["B"], kind="length"),
                 dict(window(["B"], 10.0, 11.0), rule=False)]
        result = tuned(board, found=found)
        self.assertEqual(result["groups"], [])
        self.assertEqual(board.dumps(), before)

    def test_with_the_switch_off_nothing_is_laid(self):
        """Off = not named in PCBX_TRY and not kept in knowledge/improvements.yaml (after the move it IS kept there:
        the test brings its own file that keeps nothing)."""
        from pcbx import improve
        board = two_lines()
        before = board.dumps()
        nothing_kept = TMP / "improvements_nothing_kept.yaml"
        nothing_kept.parent.mkdir(parents=True, exist_ok=True)
        nothing_kept.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
        file_before = os.environ.get(improve.ENV_FILE)
        os.environ["PCBX_TRY"] = ""
        os.environ[improve.ENV_FILE] = str(nothing_kept)
        try:
            with self.assertRaises(SwitchOff):
                tuned(board)
            self.assertFalse(stage.is_on())
            self.assertIsNone(stage.after_the_nets(None, None, board, None, {}, {"nets": {}}, None),
                              "with the switch off the route's step asks nothing: no run, no router is touched")
        finally:
            os.environ["PCBX_TRY"] = BOTH
            if file_before is None:
                os.environ.pop(improve.ENV_FILE, None)
            else:
                os.environ[improve.ENV_FILE] = file_before
        self.assertEqual(board.dumps(), before)

    def test_the_step_of_the_route_has_a_switch_of_its_own(self):
        """V2-MEANDERS (the coordinator, 2026-12-08 07:34). With V2-LENGTH-TUNE alone - as the tree keeps it since
        B-401 - `tune` lays where it is called (`pcbx tune run`) and the step of `pcbx route` asks nothing; behind its
        own switch alone the step does not work either (what it calls is V2-LENGTH-TUNE's); with both it is on."""
        from pcbx import improve
        nothing_kept = TMP / "improvements_nothing_kept_step.yaml"
        nothing_kept.parent.mkdir(parents=True, exist_ok=True)
        nothing_kept.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
        file_before = os.environ.get(improve.ENV_FILE)
        os.environ[improve.ENV_FILE] = str(nothing_kept)
        try:
            self.assertEqual(stage.STEP_SWITCH, STEP_SWITCH)
            os.environ["PCBX_TRY"] = SWITCH
            board = two_lines()
            self.assertFalse(stage.is_on())
            self.assertIsNone(stage.after_the_nets(None, None, board, None, {}, {"nets": {}}, None),
                              "the step asks nothing: no run, no router is touched")
            self.assertEqual(row_of(tuned(board), "B")["state"], "matched")     # the call itself lays: it is not the step
            os.environ["PCBX_TRY"] = STEP_SWITCH
            self.assertFalse(stage.is_on())
            self.assertIsNone(stage.after_the_nets(None, None, two_lines(), None, {}, {"nets": {}}, None))
            os.environ["PCBX_TRY"] = BOTH
            self.assertTrue(stage.is_on())
        finally:
            os.environ["PCBX_TRY"] = BOTH
            if file_before is None:
                os.environ.pop(improve.ENV_FILE, None)
            else:
                os.environ[improve.ENV_FILE] = file_before


class TheCommand(unittest.TestCase):
    """`pcbx tune run` (pcbx.tune.cli._tune) with stand-ins for what needs a project and KiCad: the groups are given,
    the judge is not asked. CHECKER-2's finding of 2026-12-08: the command never seeded the board, every new piece got
    a random id - the same project gave another file every time (INTERFACES 0 'Deterministic', B.7 R4)."""

    def tuned_by_the_command(self, path: Path, number: int) -> tuple:
        from pcbx import params
        from pcbx.tune import cli
        board = Board.load(path)                             # as the command loads it: nobody has seeded it
        rules = {"nets": {}}
        setup = {"board": board, "rules": rules, "found": [group(["A", "B"])], "unnamed": [],
                 "context": params.Context(board=board, rules=rules)}
        project = types.SimpleNamespace(dir=path.parent, name=path.stem, rules=lambda: Rules(board, None, None))
        arguments = types.SimpleNamespace(out=str(TMP / f"command_out_{number}"), keep_partial=False, locked=False)

        def judged_by_nobody(project, board, work, found, **_more):
            """What pcbx.tune.judge.judge does before KiCad is asked: the tuned board is saved as the candidate."""
            candidate = Path(work) / "candidate" / f"{project.name}.kicad_pcb"
            candidate.parent.mkdir(parents=True, exist_ok=True)
            board.save(candidate)
            return {"board": str(Path(work) / "judge" / candidate.name), "length_violations": 0, "skew_violations": 0,
                    "said": [], "errors_new": {}, "unconnected": 0, "unconnected_before": 0}

        with mock.patch.object(cli, "_setup", return_value=setup), \
                mock.patch("pcbx.tune.judge.judge", side_effect=judged_by_nobody), \
                mock.patch("pcbx.tune.length.height_counts", return_value=True):
            result, warnings, errors = cli._tune(project, arguments)
        self.assertEqual((errors, warnings), ([], []))
        self.assertEqual(row_of(result, "B")["state"], "matched")
        return board, result

    def test_the_same_project_tuned_twice_gives_the_same_board(self):
        path = two_lines(walls=[ABOVE, LOW]).path            # five bumps on B: more than twenty new pieces, each with an id
        (first, told), (second, told_again) = self.tuned_by_the_command(path, 1), self.tuned_by_the_command(path, 2)
        self.assertGreater(len(tracks_of(first, "B")), 20)
        self.assertEqual([track.uuid for track in tracks_of(first, "B")], [track.uuid for track in tracks_of(second, "B")])
        self.assertEqual(len({track.uuid for track in first.tracks}), len(first.tracks), "and every id is its own")
        # THE FILE: `tuned` names the board that is published - pcbx's own bytes, not the copy KiCad fills for its DRC
        published, again = Path(told["tuned"]), Path(told_again["tuned"])
        self.assertEqual((published.parent.name, published.name), ("candidate", "lines.kicad_pcb"))
        self.assertNotEqual(published, again)
        self.assertEqual(published.read_bytes(), again.read_bytes())
        self.assertNotEqual(told["tuned"], told["judge"]["board"])
        # the measure can fail: the same call on a board that nobody seeds gives other ids
        loose, other = Board.load(path), Board.load(path)
        for board in (loose, other):
            tune(board, [group(["A", "B"])], {"nets": {}}, Rules(board, None, None))
        self.assertNotEqual(loose.dumps(), other.dumps())


# ================================================================================ the step of the route (pcbx.tune.stage)
class _Fields:
    def __init__(self, board):
        self.rebuilt = 0
        self.layer_index = {layer: number for number, layer in enumerate(board.copper_layers)}
        self.extras = []                                  # copper that is in the fields only: [geometry, radius, net, lo, hi, cache]

    def rebuild(self):
        self.rebuilt += 1


class _Router:
    """What pcbx.tune.stage and pcbx.route.ripup.refresh touch of a pcbx.route.core.Router."""

    def __init__(self, board, laid, closed=None):
        self.board, self.rules = board, Rules(board, None, None)
        self.exact = Exact(board, self.rules)
        self.fields, self.connectivity = _Fields(board), None
        self.layers, self.grid = list(board.copper_layers), Grid((10.0, 10.0, 30.0, 30.0), step=0.05)
        self.laid = list(laid)
        self.capacity, self.results = {}, {}
        self._groups, self.forced, self.guards = {}, set(), []
        self.guarded, self.judged, self.asked_cells = [], 0, []
        self.closed = closed                              # what `_unreferenced` answers: a call (net, halves) -> cells
        self.crystals = []                                # (the courtyard as the router has grown it, the nets allowed inside)

    def parameters(self, net):                            # what a net is routed with (here: KiCad's defaults)
        return {"clearance": 0.2, "via": (0.6, 0.3)}

    def _problems(self, candidates):                      # the router's judge of new copper (here: the exact check)
        self.judged += 1
        return self.exact.check(candidates)

    def _unreferenced(self, net, halves, ends):
        self.asked_cells.append((net, len(halves)))
        return None if self.closed is None else self.closed(self, net)

    def guard_reference(self, items):
        self.guarded.append([item.uuid for item in items])
        return len(items)


class _Run:
    """What the step touches of a pcbx.run.Run."""

    def __init__(self, out: Path):
        self.out, self.lines, self.times, self.files, self.facts = out, [], {}, [], {}
        out.mkdir(parents=True, exist_ok=True)

    def fact(self, **more):
        self.facts.update(more)

    @contextlib.contextmanager
    def stage(self, name):
        self.times[name] = self.times.get(name, 0) + 1
        yield

    def log(self, text):
        self.lines.append(text)

    def wrote(self, path):
        self.files.append(Path(path).name)
        return path


class TheStepOfTheRoute(unittest.TestCase):
    def step(self, board, laid_nets=("A", "B"), found=None, lock=(), closed=None, **more):
        for track in board.tracks:
            if track.net in lock:
                board.set_locked(track, True)
        router = _Router(board, [track for track in board.tracks if track.net in laid_nets], closed=closed)
        run = _Run(TMP / f"run_{uuid.uuid4().hex[:6]}")
        groups = [group(["A", "B"])] if found is None else found
        with mock.patch.object(stage, "find_groups", return_value=groups):
            record = stage.after_the_nets(run, router, board, None, {}, {"nets": {}}, None, **more)
        return record, router, run

    def test_the_routers_own_copper_is_bent_and_its_books_follow(self):
        board = two_lines()
        old = tracks_of(board, "B")[0]
        record, router, run = self.step(board, lock=("B",))
        self.assertIsNone(record["error"])
        self.assertEqual(run.times, {"length tuning": 1})
        row = row_of(record["tuning"], "B")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 1))
        pieces = tracks_of(board, "B")
        self.assertEqual(len(pieces), 9)
        self.assertTrue(all(piece.locked for piece in pieces), "the run locked its critical net: the pieces are locked again")
        laid = {item.uuid for item in router.laid}
        self.assertNotIn(old.uuid, laid)
        self.assertTrue({piece.uuid for piece in pieces} <= laid)
        self.assertEqual(len(router.laid), 1 + 9)
        self.assertEqual(router.fields.rebuilt, 1, "every index is built again once, not once a bump")
        self.assertEqual(router.guarded, [[piece.uuid for piece in pieces]])
        self.assertTrue(any("group A B" in line and "1 lengthened by 1 bump(s), every net inside" in line for line in run.lines),
                        run.lines)
        summary = record["summary"]
        self.assertEqual((summary["groups"], summary["tuned"], summary["nets_lengthened"], summary["nets_missing"]), (1, 1, 1, 0))
        self.assertEqual([(entry["net"], entry["state"]) for entry in summary["rows"][0]["nets"]], [("A", "target"), ("B", "matched")])
        # the exact index stands on the board as it is now: the old track's place is free of it, the pieces are in
        self.assertTrue(router.exact.clean([{"kind": "track", "net": "WALL", "layer": "F.Cu", "start": (15.0, 16.0),
                                             "end": (16.0, 16.0), "width": 0.2}]))
        self.assertFalse(router.exact.clean([{"kind": "track", "net": "WALL", "layer": "F.Cu", "start": (12.9, 19.0),
                                              "end": (13.1, 19.0), "width": 0.2}]), "a leg of the bump stands at x = 13.0")

    def test_a_meander_is_judged_by_the_router_and_a_fast_net_stays_over_its_reference(self):
        """HR-SI-02: the cells the router closes for a fast net - no reference copper under the full track width - go
        off the room. Here every cell from 0.1 mm above B's line on is closed for B: its bump goes to the other side."""
        def cells(router, net):
            closed = np.zeros((len(router.layers),) + router.grid.shape, dtype=bool)
            if net == "B":
                closed[0, router.grid.cell(0.0, 18.1)[1]:, :] = True
            return closed

        board = two_lines()
        record, router, _run = self.step(board, closed=cells)
        row = row_of(record["tuning"], "B")
        self.assertEqual((row["state"], row["bumps"]), ("matched", 1), row["reason"])
        heights = [point[1] for point in corners_of(board, "B")]
        self.assertAlmostEqual(max(heights), 18.0, places=6)                # nothing where the reference is missing
        self.assertAlmostEqual(min(heights), 18.0 - 2.184315, places=5)
        self.assertEqual(router.asked_cells, [("B", 2)], "the cells are asked once a net, with a half width a layer")
        self.assertGreaterEqual(router.judged, 1, "the router's own judge of new copper was asked")
        # without closed cells the same bump stands on the side of rising y (the plain case of this file)
        plain = two_lines()
        self.step(plain)
        self.assertAlmostEqual(max(point[1] for point in corners_of(plain, "B")), 18.0 + 2.184315, places=5)
        # the cells as a shape: each closed cell its own square (the row at 18.1 mm begins half a cell below it)
        track = tracks_of(two_lines(), "B")[0]
        shape_of = stage.reference_closed(_Router(two_lines(), [], closed=cells), {}, "B", track,
                                          room.window(track.start, track.end, 3.0))
        self.assertFalse(shape_of.covers(Point(16.0, 18.07)))
        self.assertTrue(shape_of.covers(Point(16.0, 18.08)) and shape_of.covers(Point(16.0, 20.9)))
        self.assertIsNone(stage.reference_closed(_Router(two_lines(), []), {}, "B", track,
                                                 room.window(track.start, track.end, 3.0)))

    def test_a_meander_keeps_off_what_only_the_routers_fields_hold_and_off_a_crystal(self):
        """Two thermal spokes of a pad in a pour, a kept island and the reference under another fast net are copper in
        the router's FIELDS only (CASE-041, HR-OUT-03, HR-SI-02), and a crystal's courtyard is closed for the nets that
        are foreign to it (HR-SI-06). The exact check knows none of them - the room does: here a guarded spoke of
        another net 0.5 mm above B's line, then a crystal's courtyard there - each time the bump goes to the other
        side, as it does beside real copper."""
        from shapely.geometry import LineString, box

        def bumped(prepare):
            board = two_lines()
            router = _Router(board, list(board.tracks))
            prepare(router)
            run = _Run(TMP / f"run_{uuid.uuid4().hex[:6]}")
            with mock.patch.object(stage, "find_groups", return_value=[group(["A", "B"])]):
                record = stage.after_the_nets(run, router, board, None, {}, {"nets": {}}, None)
            row = row_of(record["tuning"], "B")
            self.assertEqual((row["state"], row["bumps"]), ("matched", 1), row["reason"])
            heights = [point[1] for point in corners_of(board, "B")]
            return round(min(heights) - 18.0, 4), round(max(heights) - 18.0, 4)       # (a bump of 2.184315 mm)

        spoke = [LineString([(13.0, 18.5), (19.0, 18.5)]), 0.1, "GND", 0, 0, None]
        self.assertEqual(bumped(lambda router: router.fields.extras.append(list(spoke))), (-2.1843, 0.0))
        self.assertEqual(bumped(lambda router: router.fields.extras.append(list(spoke[:3]) + [1, 1, None])), (0.0, 2.1843),
                         "copper of the fields on ANOTHER layer is nothing to this track")
        courtyard = box(12.5, 18.2, 19.5, 21.0)
        self.assertEqual(bumped(lambda router: router.crystals.append((courtyard, {"X1", ""}))), (-2.1843, 0.0))
        self.assertEqual(bumped(lambda router: router.crystals.append((courtyard, {"B", ""}))), (0.0, 2.1843),
                         "the crystal's own net may lie under it")
        # the shapes themselves: the spoke keeps a track of 0.2 mm 0.1 + 0.2 + 0.1 mm off its line; its own net is free
        board = two_lines()
        router = _Router(board, [])
        router.fields.extras.append(list(spoke))
        track = tracks_of(board, "B")[0]
        zone = room.window(track.start, track.end, 3.0)
        off = stage.kept_free(router, "B", track, zone)
        self.assertTrue(off.covers(Point(16.0, 18.11)) and off.covers(Point(16.0, 18.89)))
        self.assertFalse(off.covers(Point(16.0, 18.09)) or off.covers(Point(16.0, 18.91)))
        self.assertIsNone(stage.kept_free(router, "GND", track, zone))
        self.assertIsNone(stage.kept_free(_Router(board, []), "B", track, zone))
        # ... and the stretch's own line is never closed off: a spoke the track lies half a cell too near to (the
        # slack of the router's search) leaves a spine of half a cell and a hair round the line in the room
        near = _Router(board, [])
        near.fields.extras.append([LineString([(13.0, 18.38), (19.0, 18.38)]), 0.1, "GND", 0, 0, None])
        self.assertTrue(stage.kept_free(near, "B", track, zone).covers(Point(16.0, 17.99)))
        off = stage.off_the_room(near, {}, "B", track, zone)
        self.assertFalse(off.covers(Point(16.0, 17.99)) or off.covers(Point(16.0, 18.03)))
        self.assertTrue(off.covers(Point(16.0, 18.04)))

    def test_capacity_and_results_are_handed_on(self):
        board = two_lines()
        old = tracks_of(board, "B")[0]
        router = _Router(board, list(board.tracks))
        router.capacity[old.uuid] = 1.5
        router.results["B"] = {"items": [old], "open": 0}
        run = _Run(TMP / f"run_{uuid.uuid4().hex[:6]}")
        with mock.patch.object(stage, "find_groups", return_value=[group(["A", "B"])]):
            stage.after_the_nets(run, router, board, None, {}, {"nets": {}}, None)
        pieces = tracks_of(board, "B")
        self.assertNotIn(old.uuid, router.capacity)
        self.assertEqual({router.capacity.get(piece.uuid) for piece in pieces}, {1.5})
        self.assertEqual([item.uuid for item in router.results["B"]["items"]], [piece.uuid for piece in pieces])

    def test_copper_the_input_brought_is_never_bent(self):
        board = two_lines()
        before = board.dumps()
        record, router, run = self.step(board, laid_nets=("A",))            # B's track is not the router's own
        row = row_of(record["tuning"], "B")
        self.assertEqual((row["state"], row["bumps"]), ("missing", 0))
        self.assertIn("no straight track that may be bent", row["reason"])
        self.assertEqual(board.dumps(), before)
        self.assertEqual((router.fields.rebuilt, router.guarded), (0, []), "nothing was replaced: no index is built again")
        self.assertTrue(any("1 MISSING: B lacks 3.8 mm" in line for line in run.lines), run.lines)

    def test_copper_another_stage_laid_before_the_route_is_not_bent(self):
        """The blocks of `pcbx place` / `pcbx all` are copper of the run that the route declares and never rips
        (`brought`): the tuning leaves them as they were laid, too."""
        board = two_lines()
        before = board.dumps()
        record, router, _run = self.step(board, brought=tracks_of(board, "B"))
        row = row_of(record["tuning"], "B")
        self.assertEqual((row["state"], row["bumps"]), ("missing", 0))
        self.assertIn("no straight track that may be bent", row["reason"])
        self.assertEqual(board.dumps(), before)
        self.assertEqual((router.fields.rebuilt, router.guarded), (0, []))

    def test_a_group_with_an_open_net_is_not_tuned(self):
        board = board_of({"A": A_LINE, "B": B_LINE}, pads={"B": [(12.0, 18.0), (20.0, 18.0), (25.0, 25.0)]})
        before = board.dumps()
        record, _router, run = self.step(board)
        found = record["tuning"]["groups"][0]
        self.assertIn("B: 1 of its connections are open", found["not_tuned"])
        self.assertEqual(board.dumps(), before)
        self.assertTrue(any("NOT TUNED" in line for line in run.lines), run.lines)

    def test_a_board_without_a_group_and_a_run_of_single_nets_ask_nothing(self):
        board = two_lines()
        before = board.dumps()
        record, router, run = self.step(board, found=[group(["A", "B"], rule=False)])
        self.assertIsNone(record)
        self.assertEqual((run.lines, run.times, router.fields.rebuilt), ([], {}, 0))
        record, router, run = self.step(board, wanted=["B"])
        self.assertIsNone(record)
        self.assertEqual(len(run.lines), 1)
        self.assertIn("--nets", run.lines[0])
        self.assertEqual(board.dumps(), before)

    def test_a_fault_of_the_step_leaves_the_board_as_the_router_laid_it(self):
        board = two_lines()
        before = board.dumps()
        laid_before = [track.uuid for track in board.tracks]

        def books_fail(items):
            raise RuntimeError("the books of this stand-in fail")

        router = _Router(board, list(board.tracks))
        router.guard_reference = books_fail                                 # after the tuning, while the books follow
        run = _Run(TMP / f"run_{uuid.uuid4().hex[:6]}")
        with mock.patch.object(stage, "find_groups", return_value=[group(["A", "B"])]):
            record = stage.after_the_nets(run, router, board, None, {}, {"nets": {}}, None)
        self.assertEqual(record["error"], "RuntimeError: the books of this stand-in fail")
        self.assertIsNone(record["tuning"])
        self.assertEqual(board.dumps(), before)
        self.assertEqual([item.uuid for item in router.laid], laid_before)
        self.assertEqual(router.fields.rebuilt, 2, "once for the pieces, once more for the board taken back")
        self.assertTrue(any("A FAULT OF THE STEP" in line for line in run.lines), run.lines)
        self.assertEqual(record["summary"]["error"], record["error"])
        self.assertTrue(router.exact.clean([{"kind": "track", "net": "WALL", "layer": "F.Cu", "start": (12.9, 19.0),
                                             "end": (13.1, 19.0), "width": 0.2}]), "the exact index stands on the board as it was")

    def test_groups_that_cannot_be_found_do_not_cost_the_route(self):
        board = two_lines()
        before = board.dumps()
        router = _Router(board, list(board.tracks))
        run = _Run(TMP / f"run_{uuid.uuid4().hex[:6]}")
        with mock.patch.object(stage, "find_groups", side_effect=KeyError("a net the classes do not know")):
            record = stage.after_the_nets(run, router, board, None, {}, {"nets": {}}, None)
        self.assertIn("KeyError", record["error"])
        self.assertEqual((record["found"], record["tuning"], record["summary"]["error"]), ([], None, record["error"]))
        self.assertTrue(any("A FAULT OF THE STEP" in line for line in run.lines), run.lines)
        self.assertEqual(board.dumps(), before)
        summary = stage.account(run, record, board, {})
        self.assertEqual((summary["final"]["rows"], summary["error"]), ([], record["error"]))

    def test_the_account_is_read_from_the_board_that_is_published(self):
        board = two_lines()
        record, _router, run = self.step(board)
        summary = stage.account(run, record, board, {})
        self.assertIs(summary, record["summary"])
        final = summary["final"]
        self.assertEqual((final["groups_inside"], final["groups_outside"], final["groups_with_an_open_net"]), (1, 0, 0))
        entry = final["rows"][0]
        self.assertEqual((entry["ok"], entry["missing"], entry["changed_after_tuning"]), (True, [], []))
        self.assertAlmostEqual(entry["spread_mm"], 0.1, places=4)
        self.assertEqual(run.files, ["length_tuning.json"])
        written = json.loads((run.out / "length_tuning.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(written), ["error", "final", "groups", "parameters", "rules", "tuning", "unnamed"])
        self.assertEqual(written["tuning"]["groups"][0]["nets"][1]["state"], "matched")
        self.assertTrue(any(entry["key"] == "tune.leg_gap" for entry in written["parameters"]), "each number with its record")
        # the judge took the tuned net's copper off afterwards (here: the board as it came): the account says so
        untuned = two_lines()
        summary = stage.account(run, record, untuned, {})
        entry = summary["final"]["rows"][0]
        self.assertEqual((summary["final"]["groups_inside"], summary["final"]["groups_outside"]), (0, 1))
        self.assertEqual((entry["ok"], entry["changed_after_tuning"]), (False, ["B"]))
        self.assertEqual(entry["missing"], [{"net": "B", "missing_mm": 3.8}])
        self.assertTrue(any("changed after the tuning: B" in line for line in run.lines), run.lines)
        # ... and a net that is no longer routed through has no length to match
        summary = stage.account(run, record, untuned, {"B": 1})
        self.assertEqual((summary["final"]["groups_with_an_open_net"], summary["final"]["rows"][0]["ok"]), (1, None))

    def test_a_board_that_becomes_the_result_later_gets_the_account_anew(self):
        """pcbx.route.run.command (L-702): a second router's board may be named the result when `lay` has ended - the
        account is made once more, on THAT board, and the run's summary follows it. A fault there is said, no more."""
        board = two_lines()
        record, _router, run = self.step(board)
        stage.account(run, record, board, {})
        self.assertEqual(record["summary"]["final"]["groups_inside"], 1)
        other = two_lines()                                                 # another board: B as it came, 4 mm short
        summary = stage.account_of(run, record, other.path)
        self.assertIs(summary, record["summary"])
        self.assertEqual((summary["final"]["groups_inside"], summary["final"]["groups_outside"]), (0, 1))
        self.assertEqual(summary["final"]["rows"][0]["changed_after_tuning"], ["B"])
        self.assertIs(run.facts["length_tuning"], summary)
        self.assertIsNone(stage.account_of(run, None, other.path))
        self.assertIsNone(stage.account_of(run, record, TMP / "no_such_board.kicad_pcb"))
        self.assertTrue(any("could not be made" in line for line in run.lines), run.lines)

    def test_the_rule_of_a_group_that_does_not_stand_inside_is_written_as_a_warning(self):
        """D-066: the published copy carries every group's rule - an error rule where the group stands well inside on
        the board that is published (by 0.002 mm and more: twice what pcbx's count of a length is from KiCad's, B-403),
        a rule with `(severity warning)` where it does not: the owner sees it in KiCad's own DRC, and it is no error
        the run has added for a group it could not help."""
        handed = []

        def written(project, groups, warn=None):
            handed.append(([entry["id"] for entry in groups], list(warn)))
            return {"file": "copy.kicad_dru", "rules": [entry["rule_name"] for entry in groups], "skipped": [],
                    "as_warnings": [entry["rule_name"] for entry in groups if entry["id"] in warn]}

        board = two_lines()
        record, _router, run = self.step(board)
        with mock.patch.object(stage, "write_rules", side_effect=written):
            summary = stage.account(run, record, board, {}, project=object())           # B stands 0.1 mm below A: inside 0.2 mm
            self.assertEqual((handed[-1], summary["rules"], summary["rules_as_warnings"]),
                             ((["group A B"], []), ["pcbx test"], []))
            self.assertIsNone(summary["final"]["rows"][0]["rule_as_warning"])
            self.assertFalse(any("as a warning" in line for line in run.lines), run.lines)
            untuned = two_lines()                                                       # the board as it came: B is 4 mm short
            summary = stage.account(run, record, untuned, {}, project=object())
            self.assertEqual((handed[-1], summary["rules"]), ((["group A B"], ["group A B"]), ["pcbx test"]))
            self.assertEqual([entry["id"] for entry in summary["rules_as_warnings"]], ["group A B"])
            self.assertIn("outside its tolerance", summary["rules_as_warnings"][0]["why"])
            self.assertEqual(summary["final"]["rows"][0]["rule_as_warning"], summary["rules_as_warnings"][0]["why"])
            self.assertTrue(any("1 of them as a warning (group A B)" in line for line in run.lines), run.lines)
            summary = stage.account(run, record, untuned, {"B": 1}, project=object())   # ... and with an open net
            self.assertEqual(handed[-1][1], ["group A B"])
            self.assertIn("not routed through", summary["rules_as_warnings"][0]["why"])
            # inside, but nearer to its limit than the count is sure of: A 12 mm, B 11.8005 mm, a tolerance of 0.2 mm
            near = two_lines(b_line=[(12.0, 18.0, 23.8005, 18.0)])
            summary = stage.account(run, record, near, {}, project=object())
            self.assertEqual((handed[-1][1], summary["final"]["rows"][0]["ok"]), (["group A B"], True))
            self.assertIn("inside by less than 0.002 mm", summary["rules_as_warnings"][0]["why"])
        written_file = json.loads((run.out / "length_tuning.json").read_text(encoding="utf-8"))
        self.assertEqual(written_file["rules"]["as_warnings"], ["pcbx test"])
        self.assertEqual([entry["id"] for entry in written_file["rules"]["why"]], ["group A B"])

    def test_a_rule_is_written_with_severity_warning_for_the_groups_that_are_named(self):
        """pcbx.tune.groups.rules_text(found, warn=[ids]): KiCad's own clause, right under the rule's name; without
        `warn` the text is what it always was."""
        from pcbx.tune.groups import rules_text
        found = [group(["A", "B"]), dict(group(["C", "D"], tolerance=1.5), rule_name="pcbx other"),
                 window(["E"], 10.0, 11.0)]
        text, names, skipped = rules_text(found, warn=["group C D"])
        self.assertEqual((names, skipped), (["pcbx test", "pcbx other", "pcbx test window"], []))
        self.assertIn('(rule "pcbx other"\n\t(severity warning)\n\t(condition "A.NetName == \'C\' || A.NetName == \'D\'")\n'
                      '\t(constraint skew (max 1.5mm)))\n', text)
        self.assertIn('(rule "pcbx test"\n\t(condition "A.NetName == \'A\' || A.NetName == \'B\'")\n'
                      '\t(constraint skew (max 0.2mm)))\n', text)
        self.assertIn('(rule "pcbx test window"\n\t(condition "A.NetName == \'E\'")\n'
                      '\t(constraint length (min 10mm) (max 11mm)))\n', text)
        self.assertEqual(text.count("(severity warning)"), 1)
        self.assertEqual(rules_text(found)[0], text.replace("\t(severity warning)\n", ""))

    def test_a_bus_is_accounted_against_its_base_and_its_rules_stand_round_the_base_as_published(self):
        """B-414: the step tunes a clocked bus against its base, the account holds it so on the board that is published
        - a net above its base by more than the tolerance is `over` -, and the published copy's rules stand round the
        base's length ON THAT BOARD (pcbx.tune.groups.clocks_of)."""
        bus = group(["B", "C"], tolerance=BUS_MM, base="B")
        board = board_of({"B": B_LINE, "C": DATA})
        record, _router, run = self.step(board, laid_nets=("B", "C"), found=[bus])
        tuning = record["tuning"]["groups"][0]
        self.assertEqual((tuning["compared"], row_of(record["tuning"], "B")["state"], row_of(record["tuning"], "C")["state"]),
                         ("base", "target", "within"))
        self.assertEqual((record["summary"]["rows"][0]["compared"], record["summary"]["rows"][0]["base_added_mm"]),
                         ("base", tuning["base_added_mm"]))
        self.assertTrue(any("either way of its base B" in line and "mm were laid on its base B" in line for line in run.lines), run.lines)
        handed = []

        def written(project, groups, warn=None, clocks=None):
            handed.append((list(warn), dict(clocks or {})))
            return {"file": "copy.kicad_dru", "rules": ["the window", "the base"], "skipped": [], "as_warnings": []}

        with mock.patch.object(stage, "write_rules", side_effect=written):
            summary = stage.account(run, record, board, {}, project=object())
            entry = summary["final"]["rows"][0]
            self.assertEqual((entry["compared"], entry["base"], entry["ok"], entry["missing"], entry["over"], entry["rule_as_warning"]),
                             ("base", "B", True, [], [], None))
            self.assertEqual((handed[-1][0], sorted(handed[-1][1])), ([], ["B"]))
            self.assertAlmostEqual(handed[-1][1]["B"], lengths(board, ["B"])["B"]["total_mm"], places=6)      # the base AS PUBLISHED
            untuned = board_of({"B": B_LINE, "C": DATA})                     # the board as it came: C 0.1 mm more than 2.5 mm above B
            summary = stage.account(run, record, untuned, {}, project=object())
            entry = summary["final"]["rows"][0]
            self.assertEqual((entry["ok"], entry["missing"], entry["over"]), (False, [], [{"net": "C", "over_mm": 0.1}]))
            self.assertEqual(handed[-1], (["group B C"], {"B": 8.0}))        # its rules: warnings, round the base as it stands THERE
            self.assertTrue(any("no net too short; more than the tolerance above the base: C" in line for line in run.lines), run.lines)
            low = board_of({"B": B_LINE, "C": [(12.0, 23.0, 16.0, 23.0)]})   # a line 4 mm under its base: it misses 1.5 mm
            entry = stage.account(run, record, low, {}, project=object())["final"]["rows"][0]
            self.assertEqual((entry["ok"], entry["missing"], entry["over"]), (False, [{"net": "C", "missing_mm": 1.5}], []))
            # the base not routed through: no length to stand round - the call a board without one always got
            stage.account(run, record, untuned, {"B": 1}, project=object())
            self.assertEqual(handed[-1], (["group B C"], {}))

    def test_the_projects_word_on_via_heights_reaches_every_count(self):
        """`use_height_for_length_calcs` of the project (pcbx.tune.length.height_counts): where it is off no via counts -
        in the tuning and in the account. The lengths are what KiCad's DRC of THAT project will count."""
        seen = []
        real = meander_module.lengths_of

        def counted(board, nets=None, use_height=True):
            seen.append(use_height)
            return real(board, nets, use_height)

        board = two_lines()
        with mock.patch.object(stage, "height_counts", return_value=False), \
                mock.patch.object(meander_module, "lengths_of", side_effect=counted), \
                mock.patch.object(stage, "lengths_of", side_effect=counted):
            record, _router, run = self.step(board)
            stage.account(run, record, board, {})
        self.assertIs(record["use_height"], False)
        self.assertGreaterEqual(len(seen), 3)                               # before the tuning, after the net, in the account
        self.assertEqual(set(seen), {False})
        seen.clear()
        with mock.patch.object(meander_module, "lengths_of", side_effect=counted):
            tuned(two_lines())                                              # the call's own default: KiCad's - they count
        self.assertEqual(set(seen), {True})


class TheHookInTheRoute(unittest.TestCase):
    """pcbx/route/run.py calls the step between its step 5 and the settle - read from the file's text (a run of the route
    itself needs KiCad and minutes: the feature's rows show it)."""

    def test_the_step_stands_between_the_other_nets_and_the_judge_and_loads_nothing_with_the_switch_off(self):
        source = (ROOT / "pcbx" / "route" / "run.py").read_text(encoding="utf-8")
        question = source.index('if ("V2-MEANDERS" in improve_module.active()["kept"] + improve_module.active()["trying"]')
        self.assertNotIn("V2-LENGTH-TUNE", source, "the step of the route stands behind its own switch alone")
        self.assertIn('and not state.get("not_judged")):', source[question:question + 300])     # INTERFACES B.7 R8
        loaded = source.index("from ..tune import stage as tune_stage", question)     # (the one of `lay`: `command` has its own)
        call = source.index("tune_stage.after_the_nets(run, router, board, project, classes, rules, plan, clock.left, wanted, brought)")
        self.assertLess(source.index("# 5. the other nets and the retry list"), question)
        self.assertLess(question, loaded, "with the switch off nothing of pcbx.tune is loaded: the import stands under the question")
        self.assertLess(loaded, call)
        self.assertLess(call, source.index("# 6. - 8. the judge, and what it refuses taken off again"))
        account = source.index("tune_stage.account(run, tuning, final, by_net, project)")
        self.assertLess(source.index("run.rows_for_open = lambda nets"), account)
        self.assertLess(account, source.index("losses = plane_losses(planes_before, final)"))
        self.assertIn('**({"length_tuning": tuning["summary"]} if tuning is not None else {})', source)
        # a second router's board that becomes the result (L-702) gets the account anew: the record stays on the run
        # (never in `ended`: that dict is handed to _second.opinion word by word)
        kept = source.index("run.length_tuning = tuning")
        self.assertLess(account, kept)
        self.assertNotIn('ended["length_tuning"]', source)
        again = source.index('tune_stage.account_of(run, run.length_tuning, second["board"])')
        self.assertLess(source.index('run.candidate(second["board"]'), again)
        self.assertLess(again, source.index("def lay(run: Run"))


if __name__ == "__main__":
    unittest.main()
