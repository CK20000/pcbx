"""
B-322 / B-322R / B-330 (switch L-726): the exact check and the openings of the solder mask, compared with KiCad's
own DRC.

KiCad names a `solder_mask_bridge` ("... solder mask aperture bridges items with different nets") in two cases:
copper of two nets under ONE opening that is drawn on F.Mask / B.Mask, and copper of another net inside a pad's own
mask opening. pcbx.route.exact names the same when the switch L-726 is on (pcbx.improve; off: nothing changes).

The boards are small: bench/boards/synth_led_2layer/route (stripped, a GND pour on B.Cu, nothing but pads on F.Cu)
with mask openings written into the file. Every CASE is one opening (or pad), the copper that lies under it before
the candidate comes ("fixed"), and one candidate. KiCad judges a copy of the board with all candidates laid (its
zones filled again); the exact check judges each candidate against the board without them. A finding of KiCad
belongs to a case by the uuid of the case's opening (KiCad lists the opening and the FIRST copper it found under
it, not the second) or, for a pad's opening, by the uuid of the candidate. Every case carries KiCad 9.0.6's word AS
MEASURED (`kicad`; class AgreementWithKiCad measures it again) and the check's word where that differs (`exact`).

WHERE THE CASES COME FROM. `main_cases` and the ladders are B-322's own. `curve_cases`, `curve_cases_2` and
`arc_clearance_cases` are B-322R's measurement of the curved edges (2026-12-02). `checker_shapes`, `checker_pads`,
`checker_clearance` and `checker_touch` are the 73 cases of CHECKER-V2's verification of B-322
(results/verify/B-322.md, results/verify/scripts/v2_b322_light.py), taken over point for point; its 140 cases on the
row board stickhub - five places at each of the 28 drawings, ONE candidate on the board in a run of KiCad - are
class Stickhub, with KiCad's words kept in STICKHUB_KICAD. `checker_hairlines` are the 103 cases of CHECKER-V2's
verification of B-322R round drawings WITHOUT A STROKE (results/verify/B-322R.md,
results/verify/scripts/v2_b322r_cases.py), taken over point for point with KiCad's words as it measured them
(V2_HAIR_WORDS); `no_word_cases` are B-330's own eight for a drawing without a word on its fill, `thin_stroke_cases`
its three for a stroke KiCad holds as none (under half a nanometre, below zero).

A DRAWING WITHOUT A STROKE THAT IS NOT FILLED (B-330). KiCad gives it a stroke of 0.1 mm when it reads the file - a
line, an arc, a curve always; a rectangle, a circle, a polygon when they are not filled - whatever the project's own
line widths say; a FILLED drawing without a stroke stays as it is. Measured by CHECKER-V2 with KiCad 9.0.6 to the
last digit: a track 0.049995 mm beside such a line is named and one 0.05 mm beside it is not; at such an arc 0.05 mm
is named (a touch of a track counts at an arc) and 0.050005 mm is not. B-322R took such a drawing for its bare line
(an assumption its test held and nobody had measured) and missed 46 of these cases; the check gives it the 0.1 mm now.

THE TOLERANCE, and where it comes from. KiCad computes in whole nanometres and exactly at straight edges: it names
0.29 nm of overlap at a slanted edge, and no touch (measured). The check measures a drawn opening as the module
measures copper - a centre geometry with a radius; a circle and an arc by centre and radius, no polygon for a
curve - on the same whole-nanometre points, and holds the limit to 1e-9 mm: at a straight edge, a round end, a
round corner and a circle, copper is under an opening from an overlap of 1e-9 mm on, and a touch is not.
AT AN ARC KiCad counts the TOUCH OF A TRACK (its side or its round end; at the arc's outer edge, its inner edge and
its round end; also at exactly the project's clearance) and not the touch of a via's land. KiCad rounds that
distance to whole nanometres: 0.18 nm inside is named, 0.82 nm outside is not (measured). The check names a track
at an arc up to its EPS of 1e-6 mm beyond the touch - within ONE NANOMETRE beyond a touch of an arc it may name
what KiCad does not (case `tangent track +0.82 nm`); it misses nothing KiCad names.
(B-322 held a curve as a polygon whose chords lie up to 0.001 mm inside it, and counted no touch: CHECKER-V2's
findings 1 and 2. A step of 1 nm at a straight edge is tested now: `slanted edge`.)

NAMED OTHERWISE in one place: copper inside a pad's opening that is also nearer than the clearance of the two nets
gets `clearance` alone (KiCad: clearance and solder_mask_bridge) - refused either way; a second finding that is no
distance would keep the search from making up a small miss by a push (cases `pad margin 0.1 inside the clearance`
and CHECKER-V2's `R1.1 left 0.150`).

ONE-SIDED, on purpose (the check refuses what KiCad 9.0.6 would take, never the other way) - THE KINDS:
  * TEXT_BOX: a text on a mask layer is the box that holds it for certain (pcbx reads no font): copper inside the
    box and beside the letters is refused;
  * BEYOND_SEARCH: the project's clearance always counts for a drawn opening. KiCad 9.0.6 applies it only where its
    own search finds the pair - the copper's box within twice the largest pad margin of the board plus the minimum
    web of the opening's box: on a board without pad margins, copper 0.040 mm beside an opening is not named at a
    clearance of 0.05 mm; on the same board with one pad margin it is. The check is stricter by at most that
    clearance (0 to 0.005 mm on the boards of the benchmark);
  * CIRCLE_STROKE: the stroke of a circle - open or filled - is open mask and counts. KiCad counts it for a via's
    land; for a TRACK it counts the drawn circle alone: a track in the outer or the inner half of the stroke that
    does not reach the drawn circle is not named (from the inside, a track that only touches the drawn circle is);
  * ARC_NM: a track within one nanometre beyond a touch of an arc (above);
  * POUR: a pour counts as copper under an opening while the check's estimate leaves any of it there beside the
    new track (the pour less the track grown by its clearance to the zone; the outline of the zone while the board
    is not filled). KiCad's fill also drops what is thinner than the zone's minimum width;
  * ARC_ALMOST_CLOSED: the stroke of an arc counts, also of an arc that is almost a circle. KiCad 9.0.6 takes an arc
    of more than half a circle whose ends are nearer to each other than half the track's width for a FULL CIRCLE
    against that track - and then counts the drawn curve alone, as at a circle: a track in its stroke that does not
    reach the drawn curve is not named (CHECKER-V2's measurement; against a narrower track the same arc is an arc).

Run (needs KiCad for AgreementWithKiCad): python -m unittest pcbx.tests.test_route_exact_mask
Class Stickhub asks KiCad about its 140 cases - 101 runs of KiCad - only with PCBX_MASK_STICKHUB=1; without it the
check's word for every case is held against KiCad's words as they were measured.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import random
import shutil
import unittest
import uuid
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional

from shapely.geometry import LineString, Point, box

from pcbx import geom, kicad
from pcbx.board import Board
from pcbx.project import Project
from pcbx.route import exact as exact_module
from pcbx.route.exact import Exact

ROOT = Path(__file__).resolve().parents[2]
SYNTH = ROOT / "bench" / "boards" / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb"
STICKHUB = ROOT / "bench" / "boards" / "stickhub" / "route"          # the row with drawn openings: 9 squares on F.Mask,
#                                                                       the marks LOGO1 .. LOGO4 on B.Mask
TMP = ROOT / "tmp" / "builder-b" / "tests"
SWITCH = "L-726"
BRIDGE = "solder_mask_bridge"
END_OF_BOARD = "\n\t(embedded_fonts no)\n)"                 # the last lines of the board file
TP1_PAD = '(uuid "381e15a3-0d07-5a2d-a9eb-8e5dfdd89cd7")'              # the pad of TP1 (MID), 1.5 x 1.5 at (134, 104)
C1_ATTR = '(tags "capacitor")'
D1_ATTR = '(tags "LED")'


def ident(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"pcbx/b322/{name}"))


def stroke(width: float) -> str:
    return f"(stroke (width {width}) (type solid))"


def rect(name, x1, y1, x2, y2, layer="F.Mask", width=0.0, fill="yes", head="gr") -> str:
    return (f'\t({head}_rect (start {x1} {y1}) (end {x2} {y2}) {stroke(width)} (fill {fill}) (layer "{layer}") '
            f'(uuid "{ident(name)}"))\n')


def poly(name, points, layer="F.Mask", width=0.0) -> str:
    pts = " ".join(f"(xy {x} {y})" for x, y in points)
    return f'\t(gr_poly (pts {pts}) {stroke(width)} (fill yes) (layer "{layer}") (uuid "{ident(name)}"))\n'


def circle(name, cx, cy, radius, layer="F.Mask", width=0.15) -> str:
    return (f'\t(gr_circle (center {cx} {cy}) (end {cx + radius} {cy}) {stroke(width)} (fill no) (layer "{layer}") '
            f'(uuid "{ident(name)}"))\n')


def line(name, x1, y1, x2, y2, layer="F.Mask", width=0.3) -> str:
    return f'\t(gr_line (start {x1} {y1}) (end {x2} {y2}) {stroke(width)} (layer "{layer}") (uuid "{ident(name)}"))\n'


def arc(name, start, mid, end, layer="F.Mask", width=0.2) -> str:
    return (f'\t(gr_arc (start {start[0]} {start[1]}) (mid {mid[0]} {mid[1]}) (end {end[0]} {end[1]}) {stroke(width)} '
            f'(layer "{layer}") (uuid "{ident(name)}"))\n')


def text(name, words, x, y, layer="F.Mask", size=1.5, thickness=0.2) -> str:
    return (f'\t(gr_text "{words}" (at {x} {y} 0) (layer "{layer}") (uuid "{ident(name)}") '
            f"(effects (font (size {size} {size}) (thickness {thickness}))))\n")


def mask_zone(name, points, layer="F.Mask") -> str:
    pts = " ".join(f"(xy {x} {y})" for x, y in points)
    return (f'\t(zone (net 0) (net_name "") (layer "{layer}") (uuid "{ident(name)}") (hatch edge 0.5) '
            f"(connect_pads (clearance 0)) (min_thickness 0.25) (filled_areas_thickness no) "
            f"(fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts {pts})))\n")


def footprint(name, ref, x, y, rot, drawing: str, allow: bool = False) -> str:
    words = "board_only exclude_from_pos_files exclude_from_bom" + (" allow_soldermask_bridges" if allow else "")
    font = "(effects (font (size 1 1) (thickness 0.15)))"
    return (f'\t(footprint "b322:{ref}" (layer "F.Cu") (uuid "{ident(name + "/fp")}") (at {x} {y} {rot})\n'
            f'\t\t(property "Reference" "{ref}" (at 0 -3 0) (layer "F.Fab") (hide yes) (uuid "{ident(name + "/ref")}") {font})\n'
            f'\t\t(property "Value" "{ref}" (at 0 3 0) (layer "F.Fab") (hide yes) (uuid "{ident(name + "/value")}") {font})\n'
            f"\t\t(attr {words})\n\t{drawing}\t)\n")


def track(net, layer, start, end, width=0.2) -> dict:
    return {"kind": "track", "net": net, "layer": layer, "start": start, "end": end, "width": width}


def via(net, at, size=0.6, drill=0.3) -> dict:
    return {"kind": "via", "net": net, "at": at, "size": size, "drill": drill, "layers": ("F.Cu", "B.Cu")}


# ---------------------------------------------------------------- B-322R: numbers as KiCad stores them - whole nanometres
TEXT_BOX, BEYOND_SEARCH, CIRCLE_STROKE, ARC_NM, POUR, PAD_IN_CLEARANCE = (
    "text box", "clearance beyond KiCad's search", "circle stroke", "arc, within a nanometre", "pour",
    "pad opening inside the clearance")
ARC_ALMOST_CLOSED = "almost closed arc stroke"                         # B-330


def num(value: float) -> str:
    words = f"{round(float(value), 6):.6f}".rstrip("0").rstrip(".")
    return "0" if words in ("-0", "") else words


def pt(x: float, y: float) -> tuple:
    return (round(float(x), 6), round(float(y), 6))


def n_stroke(width: float) -> str:
    return f"(stroke (width {num(width)}) (type solid))"


def n_rect(name, x1, y1, x2, y2, layer="F.Mask", width=0.0, fill="yes", head="gr") -> str:
    return (f'\t({head}_rect (start {num(x1)} {num(y1)}) (end {num(x2)} {num(y2)}) {n_stroke(width)} (fill {fill}) '
            f'(layer "{layer}") (uuid "{ident(name)}"))\n')


def n_poly(name, points, layer="F.Mask", width=0.0) -> str:
    pts = " ".join(f"(xy {num(x)} {num(y)})" for x, y in points)
    return f'\t(gr_poly (pts {pts}) {n_stroke(width)} (fill yes) (layer "{layer}") (uuid "{ident(name)}"))\n'


def n_circle(name, cx, cy, radius, layer="F.Mask", width=0.0, fill="yes") -> str:
    return (f'\t(gr_circle (center {num(cx)} {num(cy)}) (end {num(cx + radius)} {num(cy)}) {n_stroke(width)} (fill {fill}) '
            f'(layer "{layer}") (uuid "{ident(name)}"))\n')


def n_line(name, x1, y1, x2, y2, layer="F.Mask", width=0.3) -> str:
    return (f'\t(gr_line (start {num(x1)} {num(y1)}) (end {num(x2)} {num(y2)}) {n_stroke(width)} (layer "{layer}") '
            f'(uuid "{ident(name)}"))\n')


def n_arc(name, start, mid, end, layer="F.Mask", width=0.2) -> str:
    return (f'\t(gr_arc (start {num(start[0])} {num(start[1])}) (mid {num(mid[0])} {num(mid[1])}) '
            f'(end {num(end[0])} {num(end[1])}) {n_stroke(width)} (layer "{layer}") (uuid "{ident(name)}"))\n')


def n_text(name, words, x, y, layer="F.Mask", size=1.2, thickness=0.15) -> str:
    return (f'\t(gr_text "{words}" (at {num(x)} {num(y)} 0) (layer "{layer}") (uuid "{ident(name)}") '
            f"(effects (font (size {num(size)} {num(size)}) (thickness {num(thickness)}))))\n")


def n_footprint(name, ref, x, y, rot, drawing: str, allow: bool = False) -> str:
    words = "board_only exclude_from_pos_files exclude_from_bom" + (" allow_soldermask_bridges" if allow else "")
    font = "(effects (font (size 1 1) (thickness 0.15)))"
    return (f'\t(footprint "b322r:{ref}" (layer "F.Cu") (uuid "{ident(name + "/fp")}") (at {num(x)} {num(y)} {num(rot)})\n'
            f'\t\t(property "Reference" "{ref}" (at 0 -3 0) (layer "F.Fab") (hide yes) (uuid "{ident(name + "/ref")}") {font})\n'
            f'\t\t(property "Value" "{ref}" (at 0 3 0) (layer "F.Fab") (hide yes) (uuid "{ident(name + "/value")}") {font})\n'
            f"\t\t(attr {words})\n\t{drawing}\t)\n")


def placed(x, y, fx, fy, rot) -> tuple:
    """A point of a footprint in board coordinates (KiCad's angle: counter-clockwise on the screen, y down)."""
    a = math.radians(rot)
    return pt(fx + x * math.cos(a) + y * math.sin(a), fy - x * math.sin(a) + y * math.cos(a))


def n_track(net, layer, start, end, width=0.2) -> dict:
    return {"kind": "track", "net": net, "layer": layer, "start": pt(*start), "end": pt(*end), "width": width}


def n_via(net, at, size=0.6, drill=0.3) -> dict:
    return {"kind": "via", "net": net, "at": pt(*at), "size": size, "drill": drill, "layers": ("F.Cu", "B.Cu")}


def to_segment(point, a, b) -> float:
    """The distance of a point to the segment a - b."""
    (px, py), (ax, ay), (bx, by) = point, a, b
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    if length <= 0.0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


class Case:
    """One opening, what lies under it, one candidate. `kicad`: what KiCad 9.0.6 says (measured; the test asserts
    it, so a KiCad that judges otherwise is seen); `exact`: what the check says where that differs on purpose, and
    `why`: the KIND of that difference (the module text)."""

    def __init__(self, name: str, drawn: str, openings: List[str], fixed: List[dict], candidate: dict,
                 kicad: bool, exact: Optional[bool] = None, by: str = "opening", why: str = ""):
        self.name, self.drawn, self.openings, self.fixed, self.candidate = name, drawn, openings, fixed, candidate
        self.kicad, self.exact, self.by, self.why = kicad, (kicad if exact is None else exact), by, why


def ladder(gaps, kicad: List[bool]) -> List[Case]:
    """Square openings of 2 mm in a row (y 82.5 .. 84.5), +9V inside each, and a track of MID whose copper ends
    `gap` mm right of the opening's edge."""
    cases = []
    for number, (gap, named) in enumerate(zip(gaps, kicad)):
        x0 = 102.0 + 4.0 * number
        name = f"edge {gap:+.3f}"
        cases.append(Case(name, rect(name, x0, 82.5, x0 + 2.0, 84.5), [name],
                          [track("+9V", "F.Cu", (x0 + 0.5, 83.5), (x0 + 1.5, 83.5))],
                          track("MID", "F.Cu", (round(x0 + 2.0 + gap + 0.1, 6), 82.0), (round(x0 + 2.0 + gap + 0.1, 6), 85.0)),
                          named))
    return cases


def main_cases() -> List[Case]:
    """The board with the project's clearance 0: every kind of opening the check reads."""
    cases = ladder([-0.010, -0.001, 0.0, 0.001, 0.010], [True, True, False, False, False])
    # a filled polygon with a stroke of 0.2 mm opens 0.1 mm more on every side (the nine squares of stickhub)
    square = [(123.0, 83.5), (123.0, 82.5), (124.0, 82.5), (124.0, 83.5)]
    cases.append(Case("stroke of a polygon, in it", poly("stroke in", square, width=0.2), ["stroke in"],
                      [track("+9V", "F.Cu", (123.2, 83.0), (123.8, 83.0))],
                      track("MID", "F.Cu", (124.15, 82.0), (124.15, 84.0)), True))
    square = [(128.0, 83.5), (128.0, 82.5), (129.0, 82.5), (129.0, 83.5)]
    cases.append(Case("stroke of a polygon, beside it", poly("stroke out", square, width=0.2), ["stroke out"],
                      [track("+9V", "F.Cu", (128.2, 83.0), (128.8, 83.0))],
                      track("MID", "F.Cu", (129.22, 82.0), (129.22, 84.0)), False))
    cases.append(Case("one net only", rect("one net", 133.0, 82.5, 135.0, 84.5), ["one net"], [],
                      track("MID", "F.Cu", (134.0, 82.0), (134.0, 85.0)), False))
    # an open circle is its drawn line (LOGO1 .. LOGO4 of stickhub): the ring, not the disc
    cases.append(Case("ring, across it", circle("ring across", 111.0, 92.0, 0.75), ["ring across"],
                      [track("+9V", "F.Cu", (110.0, 92.0), (110.5, 92.0))],
                      track("MID", "F.Cu", (111.75, 91.5), (111.75, 92.5)), True))
    cases.append(Case("ring, inside it", circle("ring inside", 115.0, 92.0, 0.75), ["ring inside"],
                      [track("+9V", "F.Cu", (114.0, 92.0), (114.5, 92.0))],
                      track("MID", "F.Cu", (114.95, 92.0), (115.05, 92.0)), False))
    cases.append(Case("line, across it", line("line across", 118.0, 91.0, 121.0, 91.0), ["line across"],
                      [track("+9V", "F.Cu", (118.5, 90.5), (118.5, 91.5))],
                      track("MID", "F.Cu", (120.5, 90.5), (120.5, 91.5)), True))
    cases.append(Case("line, 0.02 mm beside it", line("line beside", 118.0, 93.0, 121.0, 93.0), ["line beside"],
                      [track("+9V", "F.Cu", (118.5, 92.5), (118.5, 93.5))],
                      track("MID", "F.Cu", (119.5, 93.27), (120.5, 93.27)), False))
    cases.append(Case("arc, across it", arc("arc across", (124.0, 93.0), (125.0, 92.0), (126.0, 93.0)), ["arc across"],
                      [track("+9V", "F.Cu", (124.0, 92.6), (124.0, 93.4))],
                      track("MID", "F.Cu", (125.0, 91.5), (125.0, 92.5)), True))
    cases.append(Case("text, across the letters", text("text across", "MASK", 132.0, 92.0), ["text across"],
                      [track("+9V", "F.Cu", (129.5, 92.3), (134.5, 92.3))],
                      track("MID", "F.Cu", (129.5, 91.7), (134.5, 91.7)), True))
    cases.append(Case("text beside the letters", text("text beside", "MASK", 132.0, 100.0), ["text beside"],
                      [track("+9V", "F.Cu", (129.5, 100.3), (134.5, 100.3))],
                      track("MID", "F.Cu", (129.5, 98.7), (134.5, 98.7)), False, exact=True))
    # a zone on a mask layer is no opening for this check of KiCad 9.0.6: two nets under it, nothing named
    cases.append(Case("zone on the mask layer", mask_zone("zone", [(103.0, 98.5), (105.0, 98.5), (105.0, 100.5), (103.0, 100.5)]),
                      ["zone"], [track("+9V", "F.Cu", (103.4, 99.5), (104.4, 99.5))],
                      track("MID", "F.Cu", (104.9, 98.0), (104.9, 101.0)), False))
    inner = rect("fp/rect", -1.0, -1.0, 1.0, 1.0, head="fp")
    cases.append(Case("graphic of a footprint", footprint("fp", "LG1", 109.0, 100.0, 0, inner), ["fp/rect"],
                      [track("+9V", "F.Cu", (108.5, 100.0), (109.5, 100.0))],
                      track("MID", "F.Cu", (109.9, 99.0), (109.9, 101.0)), True))
    inner = rect("allowed/rect", -1.0, -1.0, 1.0, 1.0, head="fp")
    cases.append(Case("footprint that allows bridges", footprint("allowed", "LG2", 113.0, 100.0, 0, inner, allow=True),
                      ["allowed/rect"], [track("+9V", "F.Cu", (112.5, 100.0), (113.5, 100.0))],
                      track("MID", "F.Cu", (113.9, 99.0), (113.9, 101.0)), False))
    inner = rect("turned/rect", -0.5, -1.5, 0.5, 1.5, head="fp")
    cases.append(Case("footprint turned 90, in the turned shape", footprint("turned", "LG3", 118.0, 100.0, 90, inner),
                      ["turned/rect"], [track("+9V", "F.Cu", (117.0, 100.0), (118.0, 100.0))],
                      track("MID", "F.Cu", (119.2, 99.0), (119.2, 101.0)), True))
    inner = rect("turned2/rect", -0.5, -1.5, 0.5, 1.5, head="fp")
    cases.append(Case("footprint turned 90, where it was before the turn", footprint("turned2", "LG4", 123.0, 100.0, 90, inner),
                      ["turned2/rect"], [track("+9V", "F.Cu", (122.0, 100.0), (123.0, 100.0))],
                      track("MID", "F.Cu", (122.8, 98.9), (123.2, 98.9)), False))
    # the back: the GND pour of B.Cu lies under every opening there
    cases.append(Case("pour and a track of another net", rect("pour other", 103.0, 105.8, 105.0, 107.8, layer="B.Mask"),
                      ["pour other"], [], track("MID", "B.Cu", (104.0, 105.3), (104.0, 108.3)), True))
    cases.append(Case("pour and a track of its own net", rect("pour own", 108.0, 105.8, 110.0, 107.8, layer="B.Mask"),
                      ["pour own"], [], track("GND", "B.Cu", (109.0, 105.3), (109.0, 108.3)), False))
    cases.append(Case("a track that leaves no pour under the opening", rect("pour gone", 113.0, 106.6, 113.4, 107.0, layer="B.Mask"),
                      ["pour gone"], [], track("MID", "B.Cu", (113.2, 105.6), (113.2, 108.0), width=1.2), False))
    cases.append(Case("the land of a via", rect("via", 122.0, 105.8, 124.0, 107.8), ["via"],
                      [track("+9V", "F.Cu", (122.5, 106.8), (123.5, 106.8))], via("MID", (124.1, 106.8)), True))
    # a pad's own opening: TP1 (MID) gets a solder mask margin of 0.4 mm, the footprint C1 one of 0.35 mm
    for name, candidate, named in (
            ("pad margin 0.4, 0.390 beside", track("+9V", "F.Cu", (132.76, 103.7), (132.76, 104.3)), True),
            ("pad margin 0.4, 0.410 beside", track("+9V", "F.Cu", (135.26, 103.7), (135.26, 104.3)), False),
            ("pad margin 0.4, 0.399 beside", track("+9V", "F.Cu", (133.7, 102.751), (134.3, 102.751)), True),
            ("pad margin 0.4, 0.401 beside", track("+9V", "F.Cu", (133.7, 105.251), (134.3, 105.251)), False),
            ("footprint margin 0.35, 0.340 beside", track("MID", "F.Cu", (116.06, 103.7), (116.06, 104.3)), True),
            ("footprint margin 0.35, 0.360 beside", track("MID", "F.Cu", (119.96, 103.7), (119.96, 104.3)), False)):
        cases.append(Case(name, "", [], [], candidate, named, by="candidate"))
    # D1 gets a margin of 0.1 mm, less than the clearance of 0.2 mm: copper 0.05 mm beside its pad 1 (GND) is in the
    # opening AND inside the clearance - KiCad names both, the exact check `clearance` alone
    cases.append(Case("pad margin 0.1 inside the clearance", "", [], [],
                      track("MID", "F.Cu", (126.35, 87.7), (126.35, 88.3)), True, exact=False, by="candidate"))
    return cases


# ============================================================================ B-322R: the curved edges, measured
def arc_case(name, cx, cy, candidate, kicad, exact=None, why="") -> Case:
    """A half circle of r 1.0 and stroke 0.2 over (cx, cy) - from (cx - 1, cy) over the top (cx, cy - 1) to
    (cx + 1, cy) - with a short track of +9V in its left round end."""
    return Case(name, n_arc(name, (cx - 1.0, cy), (cx, cy - 1.0), (cx + 1.0, cy)), [name],
                [n_track("+9V", "F.Cu", (cx - 1.0, cy - 0.3), (cx - 1.0, cy - 0.1), 0.15)], candidate, kicad, exact, why=why)


def ring_case(name, cx, cy, candidate, kicad, exact=None, why="") -> Case:
    """An open circle of r 0.9 and stroke 0.15 round (cx, cy); a track of +9V crosses its drawn line on the left."""
    return Case(name, n_circle(name, cx, cy, 0.9, width=0.15, fill="no"), [name],
                [n_track("+9V", "F.Cu", (cx - 1.2, cy), (cx - 0.6, cy), 0.15)], candidate, kicad, exact, why=why)


def disc_case(name, cx, cy, candidate, kicad, exact=None, why="") -> Case:
    """A filled circle of r 0.8 with a stroke of 0.2 round (cx, cy) - open mask to r 0.9 - with +9V inside it."""
    return Case(name, n_circle(name, cx, cy, 0.8, width=0.2, fill="yes"), [name],
                [n_track("+9V", "F.Cu", (cx - 0.45, cy), (cx - 0.15, cy))], candidate, kicad, exact, why=why)


# Candidates that are not parallel to an axis are written here AS THE FILE HOLDS THEM (whole nanometres); how each was
# made stands beside it, and Geometry.test_the_slanted_candidates_stand_where_their_names_say measures them again.
SLANT_IN = ((126.73263, 101.253636), (125.453906, 99.463422))        # parallel to the edge of the triangle at x0 125
SLANT_OUT = ((132.232631, 101.253636), (130.953907, 99.463422))      # ... at x0 130.5
LINE_END_IN = ((118.31511, 106.631708), (118.180753, 107.824162))    # tangent to the round end at (118, 107.2), 6.43 deg
LINE_END_OUT = ((122.816104, 106.63182), (122.681746, 107.824274))   # ... at (122.5, 107.2)
CORNER_IN = ((127.078842, 107.44521), (126.189701, 108.251081))      # tangent to the round corner at (126.5, 107.7), 47.8125 deg
CORNER_OUT = ((132.078923, 107.445299), (131.189781, 108.25117))     # ... at (131.5, 107.7)
TANGENT = [((102.620028, 99.556772), (103.615213, 99.654789)), ((107.120028, 99.556771), (108.115213, 99.654788)),
           ((111.620028, 99.55677), (112.615213, 99.654787)), ((116.120028, 99.556769), (117.115213, 99.654786)),
           ((120.620028, 99.556768), (121.615213, 99.654785)), ((125.120028, 99.556767), (126.115213, 99.654784))]
TANGENT_NM = [-2.17, -1.17, -0.18, 0.82, 1.81, 2.81]                 # their gap to the arc (r 1.0, stroke 0.2) at 84.375 deg
VIAS_84 = [(103.136832, 83.110722), (107.637028, 83.108732), (112.137175, 83.107239), (116.637273, 83.106244),
           (121.13742, 83.104751)]                                   # a land of 0.6 at the arc's outer edge at 84.375 deg
VIAS_84_GAP = [-0.004, -0.002, -0.0005, 0.0005, 0.002]
VIA_87 = (125.561045, 83.101832)                                     # the same at 87.5 deg, 0.0005 in


def curve_cases() -> List[Case]:
    """KiCad 9.0.6 at the curved edges of a drawn opening, measured 2026-12-02 (jobs B-322R_probe1_20261202-210826 and
    B-322R_probe3_20261202-212411); no project file, so the clearance of mask to copper is 0. A gap is the distance
    of the candidate's copper to the opening as it is drawn, with its stroke."""
    mid = "MID"
    cases = []
    cy, xs = 84.5, [103.0, 107.5, 112.0, 116.5, 121.0, 125.5, 130.0, 134.5]
    # an arc: a touch of a track counts - at its outer edge, at its inner edge, at its round end
    cases.append(arc_case("arc outer edge, track, touch", xs[0], cy,
                          n_track(mid, "F.Cu", (xs[0] - 0.5, cy - 1.2), (xs[0] + 0.5, cy - 1.2)), True))
    cases.append(arc_case("arc outer edge, track, +0.0005", xs[1], cy,
                          n_track(mid, "F.Cu", (xs[1] - 0.5, cy - 1.2005), (xs[1] + 0.5, cy - 1.2005)), False))
    cases.append(arc_case("arc inner edge, a track's round end, touch", xs[2], cy,
                          n_track(mid, "F.Cu", (xs[2], cy - 0.3), (xs[2], cy - 0.8)), True))
    cases.append(arc_case("arc inner edge, a track's round end, +0.0005", xs[3], cy,
                          n_track(mid, "F.Cu", (xs[3], cy - 0.3), (xs[3], cy - 0.7995)), False))
    cases.append(arc_case("arc outer edge, a track's round end, touch", xs[4], cy,
                          n_track(mid, "F.Cu", (xs[4], cy - 2.0), (xs[4], cy - 1.2)), True))
    cases.append(arc_case("arc outer edge, a track's round end, +0.0005", xs[5], cy,
                          n_track(mid, "F.Cu", (xs[5], cy - 2.0), (xs[5], cy - 1.2005)), False))
    cases.append(arc_case("arc round end, track, +0.0005", xs[6], cy,
                          n_track(mid, "F.Cu", (xs[6] + 0.7, cy + 0.2005), (xs[6] + 1.3, cy + 0.2005)), False))
    cases.append(arc_case("arc round end, track, -0.0005", xs[7], cy,
                          n_track(mid, "F.Cu", (xs[7] + 0.7, cy + 0.1995), (xs[7] + 1.3, cy + 0.1995)), True))
    # a via's land at the top of an arc: an overlap counts, a touch does not
    cy = 100.8
    for cx, gap, named in zip([103.0, 107.5, 112.0, 116.5, 121.0], [-0.001, -0.0005, 0.0, 0.0005, 0.001],
                              [True, True, False, False, False]):
        cases.append(arc_case(f"arc outer edge, via land, {gap:+.4f}", cx, cy, n_via(mid, (cx, cy - 1.1 - 0.3 - gap)), named))
    # a straight slanted edge: what is left of a touch once the track's ends are whole nanometres
    for name, x0, candidate, named in (("slanted edge, 0.29 nm in", 125.0, SLANT_IN, True),
                                       ("slanted edge, 0.52 nm out", 130.5, SLANT_OUT, False)):
        cases.append(Case(name, n_poly(name, [(x0, 101.8), (x0 + 2.0, 101.8), (x0, 99.0)]), [name],
                          [n_track("+9V", "F.Cu", (x0 + 0.3, 101.4), (x0 + 0.7, 101.4))],
                          n_track(mid, "F.Cu", candidate[0], candidate[1]), named))
    # an open circle (its drawn line at r 0.9, its stroke from 0.825 to 0.975): for a TRACK KiCad counts the drawn line alone
    cy = 92.0
    for cx, name, x_off, named, own in (
            (110.5, "open circle, a track 0.030 in the outer half of the stroke", 1.045, False, True),
            (115.0, "open circle, a track 0.001 over the drawn circle from outside", 0.999, True, True),
            (119.5, "open circle, a track touching the drawn circle from outside", 1.0, False, True)):
        cases.append(ring_case(name, cx, cy, n_track(mid, "F.Cu", (cx + x_off, cy - 0.6), (cx + x_off, cy + 0.6)), named, own,
                               why="" if named == own else CIRCLE_STROKE))
    for cx, name, reach, named, own in (
            (124.0, "open circle, from inside, a track's round end touching the drawn circle", 0.8, True, True),
            (128.5, "open circle, from inside, a track's round end 0.001 short of the drawn circle", 0.799, False, True)):
        cases.append(ring_case(name, cx, cy, n_track(mid, "F.Cu", (cx + 0.2, cy), (cx + reach, cy)), named, own,
                               why="" if named == own else CIRCLE_STROKE))
    # a filled circle with a stroke: for a track KiCad counts the circle alone
    cy = 107.2
    for cx, name, x_off, named, own in (
            (103.5, "filled circle with a stroke, a track 0.050 in the stroke", 0.95, False, True),
            (108.0, "filled circle with a stroke, a track 0.001 over the circle itself", 0.899, True, True),
            (112.5, "filled circle with a stroke, a track touching the circle itself", 0.9, False, True)):
        cases.append(disc_case(name, cx, cy, n_track(mid, "F.Cu", (cx + x_off, cy - 0.6), (cx + x_off, cy + 0.6)), named, own,
                               why="" if named == own else CIRCLE_STROKE))
    # the round end of a line (stroke 0.3) and the round corner of a filled polygon with a stroke of 0.2 (stickhub's
    # nine squares), each BETWEEN two corners of the polygon pcbx.board makes of it
    for name, x0, candidate, named in (("round end of a line, 0.0005 in", 116.0, LINE_END_IN, True),
                                       ("round end of a line, 0.0005 out", 120.5, LINE_END_OUT, False)):
        cases.append(Case(name, n_line(name, x0, cy, x0 + 2.0, cy, width=0.3), [name],
                          [n_track("+9V", "F.Cu", (x0 + 0.4, cy - 0.5), (x0 + 0.4, cy + 0.5))],
                          n_track(mid, "F.Cu", candidate[0], candidate[1]), named))
    for name, x0, candidate, named in (("round corner of a stroked polygon, 0.00006 in", 125.5, CORNER_IN, True),
                                       ("round corner of a stroked polygon, 0.00006 out", 130.5, CORNER_OUT, False)):
        y0 = cy - 0.5
        square = [(x0, y0 + 1.0), (x0, y0), (x0 + 1.0, y0), (x0 + 1.0, y0 + 1.0)]
        cases.append(Case(name, n_poly(name, square, width=0.2), [name],
                          [n_track("+9V", "F.Cu", (x0 + 0.2, y0 + 0.5), (x0 + 0.8, y0 + 0.5))],
                          n_track(mid, "F.Cu", candidate[0], candidate[1]), named))
    return cases


def curve_cases_2() -> List[Case]:
    """The second board of that measurement (job B-322R_probe2_20261202-211345, again in ..probe3..): a via's land at
    an arc AWAY from its top and at its round end, a track that is tangent to the arc a few nanometres in and out,
    and a via's land at circles - there KiCad counts the stroke."""
    mid = "MID"
    cases = []
    cy = 84.5
    for cx, at, gap in zip([103.0, 107.5, 112.0, 116.5, 121.0], VIAS_84, VIAS_84_GAP):
        cases.append(arc_case(f"arc outer edge at 84.375 deg, via land, {gap:+.4f}", cx, cy, n_via(mid, at), gap < 0))
    cases.append(arc_case("arc outer edge at 87.5 deg, via land, -0.0005", 125.5, cy, n_via(mid, VIA_87), True))
    cases.append(arc_case("arc round end, via land, touch", 130.0, cy, n_via(mid, (131.0, cy + 0.4)), False))
    cases.append(arc_case("arc round end, via land, -0.0005", 134.5, cy, n_via(mid, (135.5, cy + 0.3995)), True))
    cy = 100.8
    for cx, candidate, nm in zip([103.0, 107.5, 112.0, 116.5, 121.0, 125.5], TANGENT, TANGENT_NM):
        own = nm <= 1.0                                   # the check's EPS at an arc is 1 nm; KiCad rounds to whole nanometres
        cases.append(arc_case(f"arc outer edge at 84.375 deg, tangent track {nm:+.2f} nm", cx, cy,
                              n_track(mid, "F.Cu", candidate[0], candidate[1]), nm < 0, own, why="" if own == (nm < 0) else ARC_NM))
    cy = 92.0
    cases.append(ring_case("open circle, a via's land 0.030 in the outer half of the stroke", 110.5, cy,
                           n_via(mid, (110.5 + 1.245, cy)), True))
    cases.append(ring_case("open circle, a via's land 0.001 over the drawn circle", 115.0, cy, n_via(mid, (115.0 + 1.199, cy)), True))
    cases.append(disc_case("filled circle with a stroke, a via's land 0.050 in the stroke", 119.5, cy,
                           n_via(mid, (119.5 + 1.15, cy)), True))
    return cases


def arc_clearance_cases() -> List[Case]:
    """With the project's clearance of mask to copper of 0.05 mm (measured on board Q of the same jobs, 3.7 mm higher
    on the board): at an arc a track at EXACTLY the clearance is under the opening - at a straight edge it is not."""
    cy = 100.8
    cases = []
    for cx, beside, named in zip([103.0, 107.5, 112.0], [0.0495, 0.05, 0.0505], [True, True, False]):
        cases.append(arc_case(f"arc, a track {beside:.4f} beside it at a clearance of 0.05", cx, cy,
                              n_track("MID", "F.Cu", (cx - 0.5, cy - 1.2 - beside), (cx + 0.5, cy - 1.2 - beside)), named))
    return cases


# ============================================================================ CHECKER-V2's cases (B-322's verification)
def checker_shapes() -> List[Case]:
    """Its board A, 43 cases: no project file (the clearance of mask to copper is 0), no pad opens beyond its copper.
    KiCad's word is the plain geometry in every case - copper of a second net under the opening - with the track of
    `v2 slant +0.000` 0.29 nm inside the edge once its ends are whole nanometres."""
    cases: List[Case] = []
    for number, gap in enumerate([-0.02, -0.002, -0.001, 0.0, 0.001, 0.002, 0.02]):
        x0 = 110.0 + 4.0 * number
        name = f"v2 edge {gap:+.3f}"
        xc = x0 + 1.6 + gap + 0.1
        cases.append(Case(name, n_rect(name, x0, 91.6, x0 + 1.6, 92.8), [name],
                          [n_track("+9V", "F.Cu", (x0 + 0.4, 92.2), (x0 + 1.0, 92.2))],
                          n_track("MID", "F.Cu", (xc, 91.0), (xc, 93.4)), gap < 0))
    length = math.hypot(2.0, 2.8)
    along, normal = (-2.0 / length, -2.8 / length), (2.8 / length, -2.0 / length)
    for number, gap in enumerate([-0.002, -0.001, 0.0, 0.001, 0.002]):
        x0 = 110.0 + 5.0 * number
        name = f"v2 slant {gap:+.3f}"
        corner = (x0 + 2.0, 101.8)
        off = gap + 0.1
        first = (corner[0] + along[0] * 0.6 + normal[0] * off, corner[1] + along[1] * 0.6 + normal[1] * off)
        second = (corner[0] + along[0] * 2.8 + normal[0] * off, corner[1] + along[1] * 2.8 + normal[1] * off)
        cases.append(Case(name, n_poly(name, [(x0, 101.8), (x0 + 2.0, 101.8), (x0, 99.0)]), [name],
                          [n_track("+9V", "F.Cu", (x0 + 0.3, 101.4), (x0 + 0.7, 101.4))],
                          n_track("MID", "F.Cu", first, second), gap <= 0))
    spots = [(0.0, -0.002), (0.0, -0.0005), (0.0, 0.0005), (0.0, 0.002),
             (2.8125, -0.002), (2.8125, -0.001), (2.8125, -0.0005), (2.8125, 0.0005)]
    for number, (angle, gap) in enumerate(spots):
        cx, cy, radius = 104.0 + 4.2 * number, 84.0, 0.8
        name = f"v2 circle at {angle:g} deg {gap:+.4f}"
        a = math.radians(angle)
        out, side = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
        reach = radius + gap + 0.1
        first = (cx + out[0] * reach - side[0] * 0.6, cy + out[1] * reach - side[1] * 0.6)
        second = (cx + out[0] * reach + side[0] * 0.6, cy + out[1] * reach + side[1] * 0.6)
        cases.append(Case(name, n_circle(name, cx, cy, radius), [name], [n_track("+9V", "F.Cu", (cx - 0.45, cy), (cx - 0.15, cy))],
                          n_track("MID", "F.Cu", first, second), gap < 0))
    for number, inside in enumerate([True, False]):
        cx, cy = 104.0 + 4.0 * number, 107.2
        name = "v2 ring, the track in its hole" if inside else "v2 ring, the track across its stroke"
        candidate = n_track("MID", "F.Cu", (cx + 0.3, 107.0), (cx + 0.3, 107.4)) if inside else \
            n_track("MID", "F.Cu", (cx + 0.5, 107.2), (cx + 1.3, 107.2))
        cases.append(Case(name, n_circle(name, cx, cy, 0.9, width=0.15, fill="no"), [name],
                          [n_track("+9V", "F.Cu", (cx - 1.2, 107.2), (cx - 0.6, 107.2))], candidate, not inside))
    for number, gap in enumerate([-0.001, 0.001]):
        x0 = 112.0 + 5.0 * number
        name = f"v2 line end {gap:+.3f}"
        xc = x0 + 2.0 + 0.15 + gap + 0.1
        cases.append(Case(name, n_line(name, x0, 107.2, x0 + 2.0, 107.2), [name],
                          [n_track("+9V", "F.Cu", (x0 + 0.4, 106.7), (x0 + 0.4, 107.7))],
                          n_track("MID", "F.Cu", (xc, 106.6), (xc, 107.8)), gap < 0))
    arcs = [(90.0, -0.0005), (90.0, 0.0005), (87.5, -0.002), (87.5, -0.001), (87.5, -0.0005), (87.5, 0.0005)]
    for number, (angle, gap) in enumerate(arcs):
        cx, cy = 122.0 + 3.0 * number, 107.6
        name = f"v2 arc at {angle:g} deg {gap:+.4f}"
        a = math.radians(angle)
        out, side = (math.cos(a), -math.sin(a)), (math.sin(a), math.cos(a))
        reach = 1.0 + 0.1 + gap + 0.1
        first = (cx + out[0] * reach - side[0] * 0.5, cy + out[1] * reach - side[1] * 0.5)
        second = (cx + out[0] * reach + side[0] * 0.5, cy + out[1] * reach + side[1] * 0.5)
        cases.append(Case(name, n_arc(name, (cx - 1.0, cy), (cx, cy - 1.0), (cx + 1.0, cy)), [name],
                          [n_track("+9V", "F.Cu", (cx - 1.0, 107.3), (cx - 1.0, 107.5), 0.15)],
                          n_track("MID", "F.Cu", first, second), gap < 0))
    for number, (where, named, own) in enumerate([("across the letter", True, True), ("beside the letter", False, True),
                                                  ("beside its box", False, False)]):
        x, y = 102.5 + 2.5 * number, 100.3
        name = f"v2 text, {where}"
        candidate = {"across the letter": n_track("MID", "F.Cu", (x - 0.25, 100.6), (x + 0.25, 100.6), 0.15),
                     "beside the letter": n_track("MID", "F.Cu", (x + 0.7, 100.1), (x + 0.7, 100.5), 0.15),
                     "beside its box": n_track("MID", "F.Cu", (x + 1.3, 100.1), (x + 1.3, 100.5), 0.15)}[where]
        cases.append(Case(name, n_text(name, "I", x, y), [name], [n_track("+9V", "F.Cu", (x - 0.25, 100.0), (x + 0.25, 100.0), 0.15)],
                          candidate, named, own, why="" if named == own else TEXT_BOX))
    for ref, (fx, fy), rot, gap, allow in (("LG1", (137.0, 84.0), 30.0, -0.001, False), ("LG2", (137.6, 92.2), 30.0, 0.001, False),
                                          ("LG3", (137.0, 100.3), 0.0, None, True)):
        name = f"v2 footprint {ref}" + ("" if gap is None else f" {gap:+.3f}")
        drawing = n_rect(name, -0.8, -0.5, 0.8, 0.5, head="fp")
        if gap is None:
            candidate = n_track("MID", "F.Cu", placed(-0.3, -0.2, fx, fy, rot), placed(0.3, -0.2, fx, fy, rot), 0.15)
        else:
            candidate = n_track("MID", "F.Cu", placed(-0.5, -0.5 - gap - 0.1, fx, fy, rot), placed(0.5, -0.5 - gap - 0.1, fx, fy, rot))
        cases.append(Case(name, n_footprint(name, ref, fx, fy, rot, drawing, allow), [name],
                          [n_track("+9V", "F.Cu", placed(-0.3, 0.2, fx, fy, rot), placed(0.3, 0.2, fx, fy, rot), 0.15)],
                          candidate, bool(gap is not None and gap < 0)))
    cases.append(Case("v2 one net only", n_rect("v2 one net only", 101.6, 91.4, 103.2, 92.6), ["v2 one net only"], [],
                      n_track("MID", "F.Cu", (102.4, 91.0), (102.4, 93.0)), False))
    for name, box, candidate, named in (
            ("v2 pour and a track of another net", (110.0, 84.0, 111.5, 85.0), n_track("MID", "B.Cu", (109.5, 84.5), (112.0, 84.5)), True),
            ("v2 the track leaves no pour under it", (115.0, 84.3, 115.4, 84.7), n_track("MID", "B.Cu", (114.2, 84.5), (116.2, 84.5)), False),
            ("v2 a track of the pour's own net", (120.0, 84.0, 121.5, 85.0), n_track("GND", "B.Cu", (119.5, 84.5), (122.0, 84.5)), False),
            ("v2 0.02 mm of the pour stay under it", (125.0, 84.08, 126.5, 84.92), n_track("MID", "B.Cu", (124.5, 84.5), (127.0, 84.5)), True)):
        cases.append(Case(name, n_rect(name, *box, layer="B.Mask"), [name], [], candidate, named))
    for number, gap in enumerate([-0.001, 0.001]):
        y0 = 87.0 + 1.6 * number
        name = f"v2 via land {gap:+.3f}"
        cases.append(Case(name, n_rect(name, 101.6, y0, 102.6, y0 + 1.0), [name],
                          [n_track("+9V", "F.Cu", (101.8, y0 + 0.5), (102.1, y0 + 0.5), 0.15)],
                          n_via("MID", (102.6 + 0.3 + gap, y0 + 0.5)), gap < 0))
    return cases


PAD_MARGIN_026 = (("(pad_to_mask_clearance 0)", "(pad_to_mask_clearance 0.26)"),)     # every pad opens 0.26 mm beyond its copper


def checker_pads() -> List[Case]:
    """Its board B, 8 cases: the BOARD's pad_to_mask_clearance is 0.26 mm (PAD_MARGIN_026), no project file. The number
    in a name is the distance of the candidate's copper to the pad's copper; the clearance of the nets is 0.2 mm."""
    rows = [
        ("v2 TP1 left 0.240", n_track("+9V", "F.Cu", (133.25 - 0.24 - 0.1, 103.7), (133.25 - 0.24 - 0.1, 104.3)), True, True),
        ("v2 TP1 right 0.259", n_track("+9V", "F.Cu", (134.75 + 0.259 + 0.1, 103.7), (134.75 + 0.259 + 0.1, 104.3)), True, True),
        ("v2 TP1 above 0.261", n_track("+9V", "F.Cu", (133.7, 103.25 - 0.261 - 0.1), (134.3, 103.25 - 0.261 - 0.1)), False, False),
        ("v2 TP1 below 0.280", n_track("+9V", "F.Cu", (133.7, 104.75 + 0.28 + 0.1), (134.3, 104.75 + 0.28 + 0.1)), False, False),
        ("v2 D1.2 right 0.210", n_track("MID", "F.Cu", (129.5 + 0.21 + 0.1, 87.7), (129.5 + 0.21 + 0.1, 88.3)), True, True),
        # nearer than the clearance of the nets: KiCad names clearance AND the bridge, the check `clearance` alone
        ("v2 R1.1 left 0.150", n_track("MID", "F.Cu", (116.5 - 0.15 - 0.1, 87.7), (116.5 - 0.15 - 0.1, 88.3)), True, False),
        ("v2 J1.1 (round) right 0.259", n_track("MID", "F.Cu", (106.0 + 1.2 + 0.259 + 0.1, 89.4), (106.0 + 1.2 + 0.259 + 0.1, 90.6)), True, True),
        ("v2 J1.1 (round) left 0.261", n_track("MID", "F.Cu", (106.0 - 1.2 - 0.261 - 0.1, 89.4), (106.0 - 1.2 - 0.261 - 0.1, 90.6)), False, False)]
    return [Case(name, "", [], [], candidate, named, own, by="candidate", why="" if named == own else PAD_IN_CLEARANCE)
            for name, candidate, named, own in rows]


def checker_clearance(searched: bool) -> List[Case]:
    """Its boards C1 and C2, 6 cases each: the project's solder_mask_to_copper_clearance is 0.06 mm; the number in a
    name is the distance of the candidate's copper to the edge of the opening. `searched`: the board has a pad
    margin (C2: PAD_MARGIN_026), so KiCad's search reaches the pair; without one (C1) KiCad names none of them."""
    cases = []
    for number, gap in enumerate([0.04, 0.058, 0.059, 0.06, 0.061, 0.08]):
        x0 = 110.0 + 4.0 * number
        name = f"v2 clearance 0.06, gap {gap:.3f}"
        xc = x0 + 1.6 + gap + 0.1
        own = gap < 0.06
        cases.append(Case(name, n_rect(name, x0, 91.6, x0 + 1.6, 92.8), [name],
                          [n_track("+9V", "F.Cu", (x0 + 0.4, 92.2), (x0 + 1.0, 92.2))],
                          n_track("MID", "F.Cu", (xc, 91.0), (xc, 93.4)), own if searched else False, own,
                          why="" if searched or not own else BEYOND_SEARCH))
    return cases


def checker_touch() -> List[Case]:
    """Its board D, 10 cases: copper that only TOUCHES an opening (0 nm between them) on every kind of edge - KiCad
    names it at an arc alone -, a track that ends in the stroke of an open circle from the inside (as its tracks at
    stickhub's LOGO2 do), and a zone on a mask layer. No project file."""
    cases = []
    x0 = 110.0
    cases.append(Case("v2 touch: the straight edge of a rectangle", n_rect("v2 touch rect", x0, 91.6, x0 + 1.6, 92.8), ["v2 touch rect"],
                      [n_track("+9V", "F.Cu", (x0 + 0.4, 92.2), (x0 + 1.0, 92.2))],
                      n_track("MID", "F.Cu", (x0 + 1.7, 91.0), (x0 + 1.7, 93.4)), False))
    x0 = 114.0
    cases.append(Case("v2 touch: the straight side of a line (stroke 0.3)", n_line("v2 touch side", x0, 92.2, x0 + 1.6, 92.2),
                      ["v2 touch side"], [n_track("+9V", "F.Cu", (x0 + 0.1, 91.7), (x0 + 0.1, 92.2))],
                      n_track("MID", "F.Cu", (x0 + 0.6, 92.45), (x0 + 1.5, 92.45)), False))
    x0 = 118.0
    cases.append(Case("v2 touch: the round end of a line (stroke 0.3)", n_line("v2 touch cap", x0, 92.2, x0 + 1.2, 92.2),
                      ["v2 touch cap"], [n_track("+9V", "F.Cu", (x0 + 0.3, 91.8), (x0 + 0.3, 92.6))],
                      n_track("MID", "F.Cu", (x0 + 1.45, 91.6), (x0 + 1.45, 92.8)), False))
    cx, cy = 124.0, 92.2
    cases.append(Case("v2 touch: a filled circle (r 0.8) at 0 degrees", n_circle("v2 touch disc", cx, cy, 0.8), ["v2 touch disc"],
                      [n_track("+9V", "F.Cu", (cx - 0.45, cy), (cx - 0.15, cy))],
                      n_track("MID", "F.Cu", (cx + 0.9, 91.6), (cx + 0.9, 92.8)), False))
    cx = 128.5
    cases.append(Case("v2 touch: an open circle (r 0.9, stroke 0.15) from outside at 0 degrees",
                      n_circle("v2 touch ring", cx, cy, 0.9, width=0.15, fill="no"), ["v2 touch ring"],
                      [n_track("+9V", "F.Cu", (cx - 1.2, cy), (cx - 0.6, cy))],
                      n_track("MID", "F.Cu", (cx + 0.9 + 0.075 + 0.1, 91.6), (cx + 0.9 + 0.075 + 0.1, 92.8)), False))
    cx, cy = 104.0, 107.6
    cases.append(Case("v2 touch: the outer edge of an arc (r 1.0, stroke 0.2) at its top",
                      n_arc("v2 touch arc", (cx - 1.0, cy), (cx, cy - 1.0), (cx + 1.0, cy)), ["v2 touch arc"],
                      [n_track("+9V", "F.Cu", (cx - 1.0, 107.3), (cx - 1.0, 107.5), 0.15)],
                      n_track("MID", "F.Cu", (cx - 0.5, cy - 1.2), (cx + 0.5, cy - 1.2)), True))
    cx = 109.0
    cases.append(Case("v2 touch: the round end of an arc (as its track at stickhub's LOGO4)",
                      n_arc("v2 touch arc end", (cx - 1.0, cy), (cx, cy - 1.0), (cx + 1.0, cy)), ["v2 touch arc end"],
                      [n_track("+9V", "F.Cu", (cx - 1.0, 107.3), (cx - 1.0, 107.5), 0.15)],
                      n_track("MID", "F.Cu", (cx + 0.7, cy + 0.2), (cx + 1.3, cy + 0.2)), True))
    cx, cy = 133.0, 92.2
    cases.append(Case("v2 ring: the track ends 0.045 mm inside the stroke, coming from the middle",
                      n_circle("v2 ring from inside", cx, cy, 0.75, width=0.15, fill="no"), ["v2 ring from inside"],
                      [n_track("+9V", "F.Cu", (cx + 0.5, cy), (cx + 1.1, cy))],
                      n_track("MID", "F.Cu", (cx - 0.525, cy - 0.375), (cx - 0.225, cy - 0.375), 0.15), False, True, why=CIRCLE_STROKE))
    cx = 136.5
    cases.append(Case("v2 ring: the track crosses the stroke", n_circle("v2 ring crossed", cx, cy, 0.75, width=0.15, fill="no"),
                      ["v2 ring crossed"], [n_track("+9V", "F.Cu", (cx + 0.5, cy), (cx + 1.1, cy))],
                      n_track("MID", "F.Cu", (cx - 0.9, cy), (cx - 0.5, cy), 0.15), True))
    cases.append(Case("v2 a zone on F.Mask with two nets under it",
                      mask_zone("v2 mask zone", [(110.0, 83.0), (112.0, 83.0), (112.0, 85.0), (110.0, 85.0)]), ["v2 mask zone"],
                      [n_track("+9V", "F.Cu", (110.4, 84.0), (111.0, 84.0))],
                      n_track("MID", "F.Cu", (111.6, 82.6), (111.6, 85.4)), False))
    return cases


# ---------------------------------------------------------------- B-330: drawings without a stroke that are not filled
# CHECKER-V2's 103 cases round such drawings (results/verify/B-322R.md; results/verify/scripts/v2_b322r_cases.py: its
# boards I2_hairlines, J2_scan, K2_reach, L2_width, M2_edge and the six such cases of F2_curves), taken over point
# for point - the same places on the board, the same names. KiCad 9.0.6's word for each is CHECKER-V2's measurement
# (its jobs B-322R_b322r_ladder2_20261203-062841, ..._ladder2_hairlines_20261203-063341,
# ..._ladder2_scan_20261203-063731, ..._ladder2_reach_20261203-063859, ..._ladder2_width_20261203-064449 and
# ..._ladder2_edge_20261203-064639); class AgreementWithKiCad measures it again. The letters:
#   B  KiCad names it and the check of B-322R did not - the 46 cases of B-322R's stamp;
#   b  KiCad names it, and the check did before as well;      n  neither names it;
#   s  the check alone: copper in the stroke of a circle that does not reach the drawn circle (CIRCLE_STROKE);
#   a  the check alone: copper in the stroke of an almost closed arc (ARC_ALMOST_CLOSED).
V2_HAIR_WORDS = {
    "I2": {
        "n2 hairline circle, from inside straight on, a touch (0 nm)": "B",
        "n2 hairline circle, from inside straight on, +1 nm": "s",
        "n2 hairline circle, from inside straight on, -1 nm": "b",
        "n2 hairline circle, via land from inside, a touch (0 nm)": "B",
        "n2 hairline circle, via land from outside, a touch (0 nm)": "B",
        "n2 hairline circle, via land across it": "b",
        "n2 hairline arc, a track's side at 36.87 degrees, a touch (0 nm)": "b",
        "n2 hairline arc, a track's side at 36.87 degrees, +5 nm": "B",
        "n2 hairline arc, a track's side at 36.87 degrees, -5 nm": "b",
        "n2 hairline arc, its end, a track's side straight on, a touch (0 nm)": "b",
        "n2 hairline arc, a track's round end from the inside, a touch (0 nm)": "b",
        "n2 almost closed arc, a track's round end from the inside 0.03 mm into the stroke, 0.045 mm short of the drawn curve": "a",
        "n2 almost closed arc, a track's round end from the inside touches the drawn curve (0 nm)": "b",
        "n2 almost closed arc, a track's side (0.2 wide) from outside 0.045 mm into the stroke, 0.03 mm short of the drawn curve": "a",
        "n2 almost closed arc, a track's side (0.15 wide - its half is less than the ends' distance) at the same place": "b",
        "n2 almost closed hairline arc, a track's side between its ends, 0.0005 mm over the circle the arc lies on": "B",
        "n2 almost closed hairline arc, a track's side between its ends, 5 nm over the circle the arc lies on": "B",
        "n2 almost closed hairline arc, a track's side between its ends, a touch of the circle the arc lies on (0 nm)": "a",
    },
    "J2": {
        "n2 stroked arc, 20 nm off at 5 degrees": "n",
        "n2 stroked arc, 20 nm off at 10 degrees": "n",
        "n2 stroked arc, 20 nm off at 15 degrees": "n",
        "n2 stroked arc, 20 nm off at 20 degrees": "n",
        "n2 stroked arc, 20 nm off at 25 degrees": "n",
        "n2 stroked arc, 20 nm off at 30 degrees": "n",
        "n2 stroked arc, 20 nm off at 35 degrees": "n",
        "n2 stroked arc, 20 nm off at 40 degrees": "n",
        "n2 stroked arc, 20 nm off at 45 degrees": "n",
        "n2 stroked arc, 20 nm off at 50 degrees": "n",
        "n2 stroked arc, 20 nm off at 55 degrees": "n",
        "n2 stroked arc, 20 nm off at 60 degrees": "n",
        "n2 stroked arc, 20 nm off at 65 degrees": "n",
        "n2 stroked arc, 20 nm off at 70 degrees": "n",
        "n2 stroked arc, 20 nm off at 75 degrees": "n",
        "n2 stroked arc, 20 nm off at 80 degrees": "n",
        "n2 stroked arc, 20 nm off at 85 degrees": "n",
        "n2 hairline arc, 20 nm off at 5 degrees": "B",
        "n2 hairline arc, 20 nm off at 10 degrees": "B",
        "n2 hairline arc, 20 nm off at 15 degrees": "B",
        "n2 hairline arc, 20 nm off at 20 degrees": "B",
        "n2 hairline arc, 20 nm off at 25 degrees": "B",
        "n2 hairline arc, 20 nm off at 30 degrees": "B",
        "n2 hairline arc, 20 nm off at 35 degrees": "B",
        "n2 hairline arc, 20 nm off at 40 degrees": "B",
        "n2 hairline arc, 20 nm off at 45 degrees": "B",
        "n2 hairline arc, 20 nm off at 50 degrees": "B",
        "n2 hairline arc, 20 nm off at 55 degrees": "B",
        "n2 hairline arc, 20 nm off at 60 degrees": "B",
        "n2 hairline arc, 20 nm off at 65 degrees": "B",
        "n2 hairline arc, 20 nm off at 70 degrees": "B",
        "n2 hairline arc, 20 nm off at 75 degrees": "B",
        "n2 hairline arc, 20 nm off at 80 degrees": "B",
        "n2 hairline arc, 20 nm off at 85 degrees": "B",
        "n2 hairline arc, a track's side at 36.87 degrees, +1 nm off": "B",
        "n2 hairline arc, a track's side at 36.87 degrees, +2 nm off": "B",
        "n2 hairline arc, a track's side at 36.87 degrees, +100 nm off": "B",
        "n2 hairline arc, a track's side at 36.87 degrees, +1000 nm off": "B",
        "n2 hairline arc, a track's side at 36.87 degrees, +5000 nm off": "B",
        "n2 hairline arc, a track's side at 53.13 degrees, +5 nm off": "B",
        "n2 hairline circle, from outside, a track's side 5 nm over it": "b",
    },
    "K2": {
        "n2 hairline arc, a track's side 0.01 mm off": "B",
        "n2 hairline arc, a track's side 0.02 mm off": "B",
        "n2 hairline arc, a track's side 0.05 mm off": "B",
        "n2 hairline arc, a track's side 0.1 mm off": "n",
        "n2 hairline arc, a track's side 0.2 mm off": "n",
        "n2 hairline arc, a track's side 0.5 mm off": "n",
        "n2 hairline arc, a track's round end from the inside 0.005 mm short of it": "B",
        "n2 hairline arc, its end, a track's side straight on 0.005 mm off": "B",
        "n2 hairline line, a track's side 5e-06 mm off": "B",
        "n2 hairline line, a track's side 0.005 mm off": "B",
        "n2 hairline line, a track's side 0.05 mm off": "n",
        "n2 hairline line, a track's side 0.2 mm off": "n",
        "n2 hairline rectangle, a track's side outside, 5 nm off": "B",
        "n2 hairline rectangle, a track's side outside, 0.005 mm off": "B",
        "n2 hairline rectangle, a track's side inside, 5 nm off": "B",
        "n2 hairline triangle, a track's side 5e-06 mm off": "B",
        "n2 hairline triangle, a track's side 0.005 mm off": "B",
        "n2 hairline circle, from outside, a track's side 5 nm off": "s",
        "n2 hairline circle, from outside, a track's side 0.005 mm off": "s",
        "n2 hairline circle, from inside, a track's round end 5 nm short": "s",
        "n2 hairline circle, from inside, a track's round end 0.005 mm short": "s",
    },
    "L2": {
        "n2 other_line_width 0.3, hairline line, a track's side 0.06 mm off": "n",
        "n2 other_line_width 0.3, hairline line, a track's side 0.14 mm off": "n",
        "n2 other_line_width 0.3, hairline line, a track's side 0.16 mm off": "n",
        "n2 other_line_width 0.3, hairline arc, a track's side 0.14 mm off": "n",
        "n2 other_line_width 0.3, hairline arc, a track's side 0.15 mm off": "n",
        "n2 other_line_width 0.3, hairline arc, a track's side 0.16 mm off": "n",
        "n2 other_line_width 0.3, a line with a stroke 0.3, a track's side 5 nm off": "n",
        "n2 other_line_width 0.3, a hairline circle, a track's side from outside 0.01 mm off": "s",
    },
    "M2": {
        "n2 hairline line, a track's side 0.049995 mm off": "B",
        "n2 hairline line, a track's side 0.05 mm off": "n",
        "n2 hairline line, a track's side 0.050005 mm off": "n",
        "n2 hairline arc, a track's side 0.049995 mm off (round 0.05)": "B",
        "n2 hairline arc, a track's side 0.05 mm off (round 0.05)": "B",
        "n2 hairline arc, a track's side 0.050005 mm off (round 0.05)": "n",
        "n2 hairline circle, via land from outside 0.045 mm off": "B",
        "n2 hairline circle, via land from outside 0.056 mm off": "n",
        "n2 filled rectangle without a stroke, a track's side 5 nm off": "n",
    },
    "F2": {
        "n2 hairline circle, a track crosses it": "b",
        "n2 hairline circle, a track inside it, 0.34 mm from it": "n",
        "n2 hairline circle, from outside, a track's side touches it (0 nm)": "s",
        "n2 hairline circle, from inside, a track's round end touches it (0 nm)": "B",
        "n2 hairline rectangle, a track crosses its side": "b",
        "n2 hairline rectangle, a track inside it, 0.4 mm from it": "n",
    },
}
V2_SLOT_ROWS = ((84.0, [103.5 + 3.4 * k for k in range(10)]), (88.0, [110.3, 113.7, 123.0, 132.5, 135.9]),
                (92.0, [110.3 + 3.4 * k for k in range(8)]), (96.0, [110.3, 113.7, 123.0, 132.5, 135.9]),
                (100.0, [103.5 + 3.4 * k for k in range(10)]), (107.0, [103.5 + 3.4 * k for k in range(10)]))
N34, N43 = (0.6, 0.8), (0.8, 0.6)                    # unit vectors of the triangle 3-4-5: a place along them is whole nanometres
V2_F2_SLOTS = (17, 18, 19, 20, 31, 32)               # the places of the six cases on its board F2_curves


def h_slots() -> List[tuple]:
    """CHECKER-V2's 48 places for a case on the synthetic board, in its order."""
    return [(round(x, 6), y) for y, xs in V2_SLOT_ROWS for x in xs]


def h_at(c, dx, dy) -> tuple:
    return (round(c[0] + dx, 6), round(c[1] + dy, 6))


def h_along(c, d, n) -> tuple:
    return h_at(c, round(d * n[0], 6), round(d * n[1], 6))


def h_nm(value: int) -> float:
    return value * 1e-6


def h_signed(value: int) -> str:
    return "a touch (0 nm)" if value == 0 else f"{value:+d} nm"


def h_track(net, start, end, width=0.2) -> dict:
    return n_track(net, "F.Cu", start, end, width)


def h_side(foot, direction, reach=0.3) -> dict:
    """A track of MID through `foot` along `direction`, `reach` to each side of it."""
    dx, dy = round(direction[0] * reach, 6), round(direction[1] * reach, 6)
    return h_track("MID", h_at(foot, -dx, -dy), h_at(foot, dx, dy))


def h_quarter(name, c, width):
    """The arc of r 1.0 from centre + (1, 0) through centre + (0.6, 0.8) to centre + (0, 1) -> (drawing, start, end)."""
    s, m, e = h_at(c, 1.0, 0.0), h_at(c, 0.6, 0.8), h_at(c, 0.0, 1.0)
    return n_arc(name, s, m, e, width=width), s, e


def h_case(words: dict, name: str, drawn: str, fixed: List[dict], candidate: dict) -> Case:
    code = words[name]
    why = {"s": CIRCLE_STROKE, "a": ARC_ALMOST_CLOSED}.get(code, "")
    return Case(name, drawn, [name], fixed, candidate, code in ("B", "b"), code != "n", why=why)


def checker_hairlines() -> List[tuple]:
    """(name, cases, the project's clearance of mask to copper - None: no project file -, edits of the board file, the
    project's defaults or None): CHECKER-V2's boards round drawings without a stroke, a board each."""
    boards = []

    def hair_ring(name, c):
        return n_circle(name, c[0], c[1], 0.9, width=0.0, fill="no"), [h_track("+9V", h_at(c, -1.2, 0.0), h_at(c, -0.6, 0.0))]

    # ---- I2: a circle, an arc, an almost closed arc
    words, free, cases = V2_HAIR_WORDS["I2"], iter(h_slots()), []
    for gap in (0, 1, -1):
        name, slot = f"n2 hairline circle, from inside straight on, {h_signed(gap)}", next(free)
        c = h_at(slot, -0.2, -0.2)
        drawn, fixed = hair_ring(name, c)
        cases.append(h_case(words, name, drawn, fixed, h_track("MID", h_at(c, 0.3, 0.0), h_at(c, 0.8 - h_nm(gap), 0.0))))
    for label, x in (("from inside, a touch (0 nm)", 0.6), ("from outside, a touch (0 nm)", 1.2), ("across it", 0.9)):
        name, slot = f"n2 hairline circle, via land {label}", next(free)
        c = h_at(slot, -0.2, -0.2)
        drawn, fixed = hair_ring(name, c)
        cases.append(h_case(words, name, drawn, fixed, n_via("MID", h_at(c, x, 0.0))))

    def hair_arc(name, slot):
        c = h_at(slot, -0.5, -0.5)
        drawn, s, e = h_quarter(name, c, 0.0)
        return (c, drawn, e, [h_track("+9V", h_at(c, 0.9, 0.2), h_at(c, 1.1, 0.2))],
                [h_track("+9V", h_at(c, 0.2, 0.9), h_at(c, 0.2, 1.1))])

    for gap in (0, 5, -5):
        name, slot = f"n2 hairline arc, a track's side at 36.87 degrees, {h_signed(gap)}", next(free)
        c, drawn, e, near_start, near_end = hair_arc(name, slot)
        cases.append(h_case(words, name, drawn, near_end, h_side(h_along(c, 1.1 + h_nm(gap), N43), (-0.6, 0.8))))
    name, slot = "n2 hairline arc, its end, a track's side straight on, a touch (0 nm)", next(free)
    c, drawn, e, near_start, near_end = hair_arc(name, slot)
    cases.append(h_case(words, name, drawn, near_start, h_track("MID", h_at(e, -0.1, -0.3), h_at(e, -0.1, 0.3))))
    name, slot = "n2 hairline arc, a track's round end from the inside, a touch (0 nm)", next(free)
    c, drawn, e, near_start, near_end = hair_arc(name, slot)
    cases.append(h_case(words, name, drawn, near_end, h_track("MID", h_along(c, 0.5, N43), h_along(c, 0.9, N43))))

    def closed(name, slot, width):
        """An arc of r 0.401 whose ends stand 0.08 mm apart at its right (348.5 degrees)."""
        return n_arc(name, h_at(slot, 0.399, -0.04), h_at(slot, -0.401, 0.0), h_at(slot, 0.399, 0.04), width=width)

    def above(slot, far):
        return [h_track("+9V", h_at(slot, 0.0, -0.6), h_at(slot, 0.0, far), 0.15)]

    for name, start, end, width in (
            ("n2 almost closed arc, a track's round end from the inside 0.03 mm into the stroke, 0.045 mm short of the drawn curve",
             (0.0, 0.0), (-0.256, 0.0), 0.2),
            ("n2 almost closed arc, a track's round end from the inside touches the drawn curve (0 nm)", (0.0, 0.0), (-0.301, 0.0), 0.2),
            ("n2 almost closed arc, a track's side (0.2 wide) from outside 0.045 mm into the stroke, 0.03 mm short of the drawn curve",
             (-0.531, -0.3), (-0.531, 0.3), 0.2),
            ("n2 almost closed arc, a track's side (0.15 wide - its half is less than the ends' distance) at the same place",
             (-0.506, -0.3), (-0.506, 0.3), 0.15)):
        slot = next(free)
        cases.append(h_case(words, name, closed(name, slot, 0.15), above(slot, -0.42),
                            h_track("MID", h_at(slot, *start), h_at(slot, *end), width)))
    for label, x in (("0.0005 mm over the circle the arc lies on", 0.5005), ("5 nm over the circle the arc lies on", 0.500995),
                     ("a touch of the circle the arc lies on (0 nm)", 0.501)):
        name, slot = f"n2 almost closed hairline arc, a track's side between its ends, {label}", next(free)
        cases.append(h_case(words, name, closed(name, slot, 0.0), above(slot, -0.3),
                            h_track("MID", h_at(slot, x, -0.3), h_at(slot, x, 0.3))))
    boards.append(("v2 hairlines I2", cases, None, (), None))

    # ---- J2: round an arc, 20 nm off its outer edge - with a stroke of 0.3 and without a stroke
    words, free, cases = V2_HAIR_WORDS["J2"], iter(h_slots()), []

    def tangent_at(c, degrees, d):
        a = math.radians(degrees)
        foot = (c[0] + d * math.cos(a), c[1] + d * math.sin(a))
        return h_track("MID", h_at(foot, 0.2 * math.sin(a), -0.2 * math.cos(a)), h_at(foot, -0.2 * math.sin(a), 0.2 * math.cos(a)))

    for width in (0.3, 0.0):
        for degrees in range(5, 90, 5):
            name, slot = f"n2 {'hairline arc' if width == 0 else 'stroked arc'}, 20 nm off at {degrees} degrees", next(free)
            c = h_at(slot, -0.5, -0.5)
            drawn, s, e = h_quarter(name, c, width)
            if width:
                fixed = [h_track("+9V", h_at(c, 0.02, 0.95), h_at(c, 0.02, 1.05), 0.15) if degrees <= 45 else
                         h_track("+9V", h_at(c, 0.95, 0.02), h_at(c, 1.05, 0.02), 0.15)]
            else:
                fixed = [h_track("+9V", h_at(c, 0.2, 0.9), h_at(c, 0.2, 1.1)) if degrees <= 45 else
                         h_track("+9V", h_at(c, 0.9, 0.2), h_at(c, 1.1, 0.2))]
            cases.append(h_case(words, name, drawn, fixed, tangent_at(c, degrees, 1.0 + width / 2.0 + 0.1 + h_nm(20))))
    for gap in (1, 2, 100, 1000, 5000):
        name, slot = f"n2 hairline arc, a track's side at 36.87 degrees, {h_signed(gap)} off", next(free)
        c = h_at(slot, -0.5, -0.5)
        drawn, s, e = h_quarter(name, c, 0.0)
        d = 1.1 + h_nm(gap)
        candidate = (h_side(h_along(c, d, N43), (-0.6, 0.8)) if gap % 5 == 0 else
                     h_track("MID", h_at(c, d * 0.8 + 0.18, d * 0.6 - 0.24), h_at(c, d * 0.8 - 0.18, d * 0.6 + 0.24)))
        cases.append(h_case(words, name, drawn, [h_track("+9V", h_at(c, 0.2, 0.9), h_at(c, 0.2, 1.1))], candidate))
    name, slot = "n2 hairline arc, a track's side at 53.13 degrees, +5 nm off", next(free)
    c = h_at(slot, -0.5, -0.5)
    drawn, s, e = h_quarter(name, c, 0.0)
    cases.append(h_case(words, name, drawn, [h_track("+9V", h_at(c, 0.9, 0.2), h_at(c, 1.1, 0.2))],
                        h_side(h_along(c, 1.100005, N34), (-0.8, 0.6))))
    name, slot = "n2 hairline circle, from outside, a track's side 5 nm over it", next(free)
    c = h_at(slot, -0.2, -0.2)
    drawn, fixed = hair_ring(name, c)
    cases.append(h_case(words, name, drawn, fixed, h_side(h_along(c, 0.999995, N34), (-0.8, 0.6))))
    boards.append(("v2 hairlines J2", cases, None, (), None))

    # ---- K2: how far a drawing without a stroke reaches - an arc, a line, a rectangle, a triangle, a circle
    words, free, cases = V2_HAIR_WORDS["K2"], iter(h_slots()), []

    def hair_line(name, slot, y):
        a, b = h_at(slot, -0.8, 0.0), h_at(slot, 0.8, 0.0)
        return (n_line(name, a[0], a[1], b[0], b[1], width=0.0), [h_track("+9V", h_at(slot, -0.6, -0.4), h_at(slot, -0.6, 0.4))],
                h_track("MID", h_at(slot, 0.1, y), h_at(slot, 0.7, y)))

    def frame(name, slot, width=0.0, fill="no"):
        return n_rect(name, *h_at(slot, -0.8, -0.6), *h_at(slot, 0.8, 0.6), width=width, fill=fill)

    for gap in (10000, 20000, 50000, 100000, 200000, 500000):
        name, slot = f"n2 hairline arc, a track's side {gap / 1e6:g} mm off", next(free)
        c = h_at(slot, -0.5, -0.5)
        drawn, s, e = h_quarter(name, c, 0.0)
        cases.append(h_case(words, name, drawn, [h_track("+9V", h_at(c, 0.2, 0.9), h_at(c, 0.2, 1.1))],
                            h_side(h_along(c, 1.1 + h_nm(gap), N43), (-0.6, 0.8))))
    name, slot = "n2 hairline arc, a track's round end from the inside 0.005 mm short of it", next(free)
    c = h_at(slot, -0.5, -0.5)
    drawn, s, e = h_quarter(name, c, 0.0)
    cases.append(h_case(words, name, drawn, [h_track("+9V", h_at(c, 0.2, 0.9), h_at(c, 0.2, 1.1))],
                        h_track("MID", h_along(c, 0.5, N43), h_along(c, 0.895, N43))))
    name, slot = "n2 hairline arc, its end, a track's side straight on 0.005 mm off", next(free)
    c = h_at(slot, -0.5, -0.5)
    drawn, s, e = h_quarter(name, c, 0.0)
    cases.append(h_case(words, name, drawn, [h_track("+9V", h_at(c, 0.9, 0.2), h_at(c, 1.1, 0.2))],
                        h_track("MID", h_at(e, -0.105, -0.3), h_at(e, -0.105, 0.3))))
    for gap in (5, 5000, 50000, 200000):
        name, slot = f"n2 hairline line, a track's side {gap / 1e6:g} mm off", next(free)
        drawn, fixed, candidate = hair_line(name, slot, 0.1 + h_nm(gap))
        cases.append(h_case(words, name, drawn, fixed, candidate))
    for label, x in (("outside, 5 nm off", 0.900005), ("outside, 0.005 mm off", 0.905), ("inside, 5 nm off", 0.699995)):
        name, slot = f"n2 hairline rectangle, a track's side {label}", next(free)
        cases.append(h_case(words, name, frame(name, slot), [h_track("+9V", h_at(slot, -1.2, 0.0), h_at(slot, -0.4, 0.0))],
                            h_track("MID", h_at(slot, x, -0.3), h_at(slot, x, 0.3))))
    for gap in (5, 5000):
        name, slot = f"n2 hairline triangle, a track's side {gap / 1e6:g} mm off", next(free)
        corners = [h_at(slot, -0.8, -0.6), h_at(slot, 0.8, 0.6), h_at(slot, -0.8, 0.6)]
        cases.append(h_case(words, name, n_poly(name, corners, width=0.0).replace("(fill yes)", "(fill no)"),
                            [h_track("+9V", h_at(slot, -1.2, 0.3), h_at(slot, -0.4, 0.3))],
                            h_side(h_along(slot, 0.1 + h_nm(gap), (0.6, -0.8)), N43, reach=0.4)))
    for label, how, d in (("from outside, a track's side 5 nm off", "side", 1.000005),
                          ("from outside, a track's side 0.005 mm off", "side", 1.005),
                          ("from inside, a track's round end 5 nm short", "end", 0.799995),
                          ("from inside, a track's round end 0.005 mm short", "end", 0.795)):
        name, slot = f"n2 hairline circle, {label}", next(free)
        c = h_at(slot, -0.2, -0.2)
        drawn, fixed = hair_ring(name, c)
        candidate = h_side(h_along(c, d, N34), (-0.8, 0.6)) if how == "side" else h_track("MID", h_along(c, 0.3, N34), h_along(c, d, N34))
        cases.append(h_case(words, name, drawn, fixed, candidate))
    boards.append(("v2 hairlines K2", cases, None, (), None))

    # ---- L2: the project's own width for lines of such a layer is 0.3 mm - KiCad's 0.1 mm stays
    words, free, cases = V2_HAIR_WORDS["L2"], iter(h_slots()), []
    for gap in (60000, 140000, 160000):
        name, slot = f"n2 other_line_width 0.3, hairline line, a track's side {gap / 1e6:g} mm off", next(free)
        drawn, fixed, candidate = hair_line(name, slot, 0.1 + h_nm(gap))
        cases.append(h_case(words, name, drawn, fixed, candidate))
    for gap in (140000, 150000, 160000):
        name, slot = f"n2 other_line_width 0.3, hairline arc, a track's side {gap / 1e6:g} mm off", next(free)
        c = h_at(slot, -0.5, -0.5)
        drawn, s, e = h_quarter(name, c, 0.0)
        cases.append(h_case(words, name, drawn, [h_track("+9V", h_at(c, 0.2, 0.9), h_at(c, 0.2, 1.1))],
                            h_side(h_along(c, 1.1 + h_nm(gap), N43), (-0.6, 0.8))))
    name, slot = "n2 other_line_width 0.3, a line with a stroke 0.3, a track's side 5 nm off", next(free)
    a, b = h_at(slot, -0.8, 0.0), h_at(slot, 0.8, 0.0)
    cases.append(h_case(words, name, n_line(name, a[0], a[1], b[0], b[1], width=0.3),
                        [h_track("+9V", h_at(slot, -0.6, -0.4), h_at(slot, -0.6, 0.4))],
                        h_track("MID", h_at(slot, 0.1, 0.250005), h_at(slot, 0.7, 0.250005))))
    name, slot = "n2 other_line_width 0.3, a hairline circle, a track's side from outside 0.01 mm off", next(free)
    c = h_at(slot, -0.2, -0.2)
    drawn, fixed = hair_ring(name, c)
    cases.append(h_case(words, name, drawn, fixed, h_side(h_along(c, 1.01, N34), (-0.8, 0.6))))
    boards.append(("v2 hairlines L2", cases, 0.0, (), {"other_line_width": 0.3}))

    # ---- M2: the reach to the last digit; a FILLED drawing without a stroke keeps its edge
    words, free, cases = V2_HAIR_WORDS["M2"], iter(h_slots()), []
    for gap in (49995, 50000, 50005):
        name, slot = f"n2 hairline line, a track's side {gap / 1e6:g} mm off", next(free)
        drawn, fixed, candidate = hair_line(name, slot, 0.1 + h_nm(gap))
        cases.append(h_case(words, name, drawn, fixed, candidate))
    for gap in (49995, 50000, 50005):
        name, slot = f"n2 hairline arc, a track's side {gap / 1e6:g} mm off (round 0.05)", next(free)
        c = h_at(slot, -0.5, -0.5)
        drawn, s, e = h_quarter(name, c, 0.0)
        cases.append(h_case(words, name, drawn, [h_track("+9V", h_at(c, 0.2, 0.9), h_at(c, 0.2, 1.1))],
                            h_side(h_along(c, 1.1 + h_nm(gap), N43), (-0.6, 0.8))))
    for gap in (45000, 56000):
        name, slot = f"n2 hairline circle, via land from outside {gap / 1e6:g} mm off", next(free)
        c = h_at(slot, -0.2, -0.2)
        drawn, fixed = hair_ring(name, c)
        cases.append(h_case(words, name, drawn, fixed, n_via("MID", h_at(c, 1.2 + h_nm(gap), 0.0))))
    name, slot = "n2 filled rectangle without a stroke, a track's side 5 nm off", next(free)
    cases.append(h_case(words, name, frame(name, slot, fill="yes"), [h_track("+9V", h_at(slot, -0.5, 0.0), h_at(slot, -0.2, 0.0))],
                        h_track("MID", h_at(slot, 0.900005, -0.3), h_at(slot, 0.900005, 0.3))))
    boards.append(("v2 hairlines M2", cases, None, (), None))

    # ---- the six such cases of its board F2_curves, at their places there
    words, places, cases = V2_HAIR_WORDS["F2"], h_slots(), []
    free = iter(places[number] for number in V2_F2_SLOTS)
    for label in ("a track crosses it", "a track inside it, 0.34 mm from it", "from outside, a track's side touches it (0 nm)",
                  "from inside, a track's round end touches it (0 nm)"):
        name, slot = f"n2 hairline circle, {label}", next(free)
        c = h_at(slot, -0.2, -0.2)
        drawn, fixed = hair_ring(name, c)
        candidate = {"a track crosses it": h_track("MID", h_at(c, 0.5, 0.0), h_at(c, 1.3, 0.0)),
                     "a track inside it, 0.34 mm from it": h_track("MID", h_at(c, 0.3, -0.2), h_at(c, 0.3, 0.2)),
                     "from outside, a track's side touches it (0 nm)": h_side(h_along(c, 1.0, N34), (-0.8, 0.6)),
                     "from inside, a track's round end touches it (0 nm)": h_track("MID", h_along(c, 0.3, N34), h_along(c, 0.8, N34))}[label]
        cases.append(h_case(words, name, drawn, fixed, candidate))
    for label, start, end in (("a track crosses its side", (0.4, 0.0), (1.2, 0.0)), ("a track inside it, 0.4 mm from it", (0.3, -0.1), (0.3, 0.1))):
        name, slot = f"n2 hairline rectangle, {label}", next(free)
        cases.append(h_case(words, name, frame(name, slot), [h_track("+9V", h_at(slot, -1.2, 0.0), h_at(slot, -0.4, 0.0))],
                            h_track("MID", h_at(slot, *start), h_at(slot, *end))))
    boards.append(("v2 hairlines F2", cases, None, (), None))
    return boards


def no_word_cases() -> List[Case]:
    """B-330's own, for the one place of KiCad's reading that CHECKER-V2's cases do not have: a drawing WITHOUT A WORD
    ON ITS FILL (a file of before 2020-10, or one written by another tool). KiCad's parser fills a rectangle and a
    circle that have no stroke then, and every polygon - so the middle of such a drawing is open mask and 0.03 mm
    beside its edge is not; with a stroke and without the word a rectangle is its outline. Eight cases at
    CHECKER-V2's first eight places."""
    cases, free = [], iter(h_slots())

    def strip(drawn: str) -> str:
        for word in (" (fill yes)", " (fill no)"):
            drawn = drawn.replace(word, "")
        return drawn

    for label in ("rectangle", "circle", "polygon"):
        for where, inside in (("in its middle", True), ("0.03 mm beside its edge", False)):
            name, slot = f"no word on the fill, no stroke: a {label}, a track {where}", next(free)
            if label == "rectangle":
                drawn = n_rect(name, *h_at(slot, -0.8, -0.6), *h_at(slot, 0.8, 0.6), fill="no")
            elif label == "circle":
                drawn = n_circle(name, slot[0], slot[1], 0.8, fill="no")
            else:
                drawn = n_poly(name, [h_at(slot, -0.8, -0.6), h_at(slot, 0.8, -0.6), h_at(slot, 0.8, 0.6), h_at(slot, -0.8, 0.6)])
            x = 0.2 if inside else 0.8 + 0.03 + 0.1
            cases.append(Case(name, strip(drawn), [name], [h_track("+9V", h_at(slot, -0.6, 0.0), h_at(slot, -0.3, 0.0))],
                              h_track("MID", h_at(slot, x, -0.3), h_at(slot, x, 0.3)), inside))
    for where, x, named in (("in its middle", 0.2, False), ("in its stroke", 0.8 + 0.05 + 0.1, True)):
        name, slot = f"no word on the fill, a stroke of 0.2: a rectangle, a track {where}", next(free)
        cases.append(Case(name, strip(n_rect(name, *h_at(slot, -0.8, -0.6), *h_at(slot, 0.8, 0.6), width=0.2, fill="no")), [name],
                          [h_track("+9V", h_at(slot, -0.9, -0.3), h_at(slot, -0.9, 0.3), 0.15)],
                          h_track("MID", h_at(slot, x, -0.3), h_at(slot, x, 0.3)), named))
    return cases


def thin_stroke_cases() -> List[Case]:
    """B-330's own, from KiCad's source (pcb_io_kicad_sexpr_parser.cpp) and held against KiCad by AgreementWithKiCad:
    KiCad holds a stroke in WHOLE NANOMETRES, so a stroke under half a nanometre is none and the drawing gets the
    0.1 mm; one of 0.6 nm is a stroke of 1 nm and it does not; a stroke below zero is none too. A line 1.6 mm long,
    +9V on it, and a track of MID beside it whose side is 0.04 mm off the line: under a stroke of 0.1 mm, not under a
    line of a nanometre. Three cases at CHECKER-V2's first three places."""
    cases, free = [], iter(h_slots())
    for words, written, named in (("a stroke of 0.0000004 mm (under half a nanometre)", "0.0000004", True),
                                  ("a stroke of 0.0000006 mm (a nanometre for KiCad)", "0.0000006", False),
                                  ("a stroke of -0.1 mm", "-0.1", True)):
        name, slot = f"{words}: a line, a track's side 0.04 mm off", next(free)
        drawn = n_line(name, *h_at(slot, -0.8, 0.0), *h_at(slot, 0.8, 0.0), width=0.0)
        if drawn.count("(width 0)") != 1:
            raise AssertionError("the line's stroke is not written as (width 0)")
        cases.append(Case(name, drawn.replace("(width 0)", f"(width {written})"), [name],
                          [h_track("+9V", h_at(slot, -0.6, 0.0), h_at(slot, -0.3, 0.0))],
                          h_track("MID", h_at(slot, 0.2, 0.14), h_at(slot, 0.7, 0.14)), named))
    return cases


def measured_boards() -> List[tuple]:
    """(name, cases, the project's clearance of mask to copper - None: no project file -, edits of the board file):
    B-322R's and CHECKER-V2's cases, a board each."""
    return [("curves", curve_cases(), None, ()), ("curves 2", curve_cases_2(), None, ()),
            ("v2 shapes", checker_shapes(), None, ()), ("v2 touch", checker_touch(), None, ()),
            ("v2 pads", checker_pads(), None, PAD_MARGIN_026), ("v2 clearance", checker_clearance(False), 0.06, ()),
            ("v2 clearance with a pad margin", checker_clearance(True), 0.06, PAD_MARGIN_026)]


MAIN_EDITS = ((TP1_PAD, "(solder_mask_margin 0.4) " + TP1_PAD), (C1_ATTR, C1_ATTR + " (solder_mask_margin 0.35)"),
              (D1_ATTR, D1_ATTR + " (solder_mask_margin 0.1)"))


def project_file(clearance: float, defaults: Optional[dict] = None) -> str:
    default = {"name": "Default", "clearance": 0.2, "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3,
               "diff_pair_width": 0.2, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25, "microvia_diameter": 0.3,
               "microvia_drill": 0.1, "bus_width": 12, "wire_width": 6, "line_style": 0,
               "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 2147483647}
    settings = {"rules": {"solder_mask_to_copper_clearance": clearance}}
    if defaults:
        settings["defaults"] = dict(defaults)                         # the project's own line widths (B-330)
    return json.dumps({"board": {"design_settings": settings},
                       "meta": {"filename": "mask.kicad_pro", "version": 3},
                       "net_settings": {"classes": [default], "meta": {"version": 4}, "net_colors": None,
                                        "netclass_assignments": None, "netclass_patterns": []}}, indent=2)


def write_board(folder: Path, cases: List[Case], clearance: Optional[float], edits=(),
                defaults: Optional[dict] = None) -> Path:
    """The synthetic board with the cases' openings (and their fixed copper) in `folder`; a project file beside it
    when `clearance` (solder_mask_to_copper_clearance) is given - with the project's `defaults` when those are too."""
    folder.mkdir(parents=True, exist_ok=True)
    words = SYNTH.read_text(encoding="utf-8")
    drawings = "".join(case.drawn for case in cases)
    for old, new in tuple(edits) + ((END_OF_BOARD, "\n" + drawings + END_OF_BOARD[1:]),):
        if words.count(old) != 1:
            raise AssertionError(f"{old!r} is in the synthetic board {words.count(old)} times, not once")
        words = words.replace(old, new)
    drawn = folder / "drawn.kicad_pcb"
    drawn.write_text(words, encoding="utf-8", newline="\n")
    board = Board.load(drawn)
    for case in cases:
        for item in case.fixed:
            board.add_track(item["net"], item["layer"], item["start"], item["end"], item["width"])
    path = board.save(folder / "mask.kicad_pcb")
    drawn.unlink()
    if clearance is not None:
        (folder / "mask.kicad_pro").write_text(project_file(clearance, defaults), encoding="utf-8")
    return Path(path)


def mine(exact: Exact, case: Case) -> bool:
    return any(problem["type"] == BRIDGE for problem in exact.check([case.candidate]))


def slug(name: str) -> str:
    return name.replace(" ", "_").replace(",", "")


@contextlib.contextmanager
def the_switch_off():
    """L-726 OFF for a piece of a test, whatever the tree has kept (B-360: since 2026-12-06 the switch stands in `kept`
    of knowledge/improvements.yaml, and taking it out of PCBX_TRY alone leaves it on): PCBX_TRY without it, and
    pcbx.improve reads a scratch copy of the improvements file whose `kept` does not name it (PCBX_IMPROVEMENTS_FILE,
    the module's own door for tests). Both are as they were afterwards."""
    import yaml
    from pcbx import improve
    had_try, had_file = os.environ.get(improve.ENV_TRY), os.environ.get(improve.ENV_FILE)
    source = Path(had_file) if had_file else improve.FILE
    raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
    raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != SWITCH]
    scratch = TMP / f"improvements_without_the_switch_{uuid.uuid4().hex[:8]}.yaml"
    scratch.parent.mkdir(parents=True, exist_ok=True)
    scratch.write_text(yaml.safe_dump(raw), encoding="utf-8")
    still = [name.strip() for name in (had_try or "").split(",") if name.strip() and name.strip() != SWITCH]
    os.environ[improve.ENV_FILE] = str(scratch)
    if still:
        os.environ[improve.ENV_TRY] = ",".join(still)
    else:
        os.environ.pop(improve.ENV_TRY, None)
    try:
        yield
    finally:
        for name, value in ((improve.ENV_TRY, had_try), (improve.ENV_FILE, had_file)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        try:
            scratch.unlink()
        except OSError:
            pass


class SwitchOn(unittest.TestCase):
    """Base: the switch L-726 is on for the tests of a class, and as it was afterwards."""

    @classmethod
    def setUpClass(cls):
        cls.before = os.environ.get("PCBX_TRY")
        os.environ["PCBX_TRY"] = SWITCH
        cls.work = TMP / f"mask_{uuid.uuid4().hex[:8]}"
        cls.work.mkdir(parents=True)

    @classmethod
    def tearDownClass(cls):
        if cls.before is None:
            os.environ.pop("PCBX_TRY", None)
        else:
            os.environ["PCBX_TRY"] = cls.before
        shutil.rmtree(cls.work, ignore_errors=True)


class Geometry(unittest.TestCase):
    """Without a board: the exact distance to an open circle and to an arc, and where the slanted candidates stand."""

    @staticmethod
    def fine(kind: str, shape, error: float = 1e-8) -> LineString:
        """Chords of the curve that lie within `error` of it - made here, not by the module."""
        if kind == "ring":
            cx, cy, radius = shape
            a0, sweep = 0.0, 2.0 * math.pi
        else:
            cx, cy, radius, a0, sweep = shape[:5]
        count = int(math.ceil(abs(sweep) / (2.0 * math.acos(1.0 - error / radius)))) + 1
        return LineString([(cx + radius * math.cos(a0 + sweep * step / count), cy + radius * math.sin(a0 + sweep * step / count))
                           for step in range(count + 1)])

    def test_the_distance_to_an_arc_and_to_a_circle_is_the_distance_to_fine_chords(self):
        """300 points and 300 segments round each curve: the exact distance of pcbx.route.exact against shapely's
        distance to chords within 1e-8 mm - a circle, a half circle drawn both ways, a small half circle as stickhub's
        LOGO4 has two, and three quarters of a turn. (Arcs whose centre is a whole number of nanometres: the circle
        the chords are made of is then the one the module holds.)"""
        shapes = [("ring", (10.0, 20.0, 0.9)),
                  ("arc", exact_module._arc_shape((9.0, 20.0), (10.0, 19.0), (11.0, 20.0))),
                  ("arc", exact_module._arc_shape((11.0, 20.0), (10.0, 19.0), (9.0, 20.0))),
                  ("arc", exact_module._arc_shape((9.65, 19.85), (10.0, 19.5), (10.35, 19.85))),
                  ("arc", exact_module._arc_shape((10.3, 20.0), (9.7, 20.0), (10.0, 20.3)))]
        rng = random.Random(322)
        worst = 0.0
        for kind, shape in shapes:
            self.assertIsNotNone(shape)
            chords = self.fine(kind, shape)
            for _ in range(300):
                a = (rng.uniform(8.5, 11.5), rng.uniform(18.5, 21.5))
                b = (a[0] + rng.uniform(-1.5, 1.5), a[1] + rng.uniform(-1.5, 1.5))
                for plain, geometry in (((a[0], a[1]), Point(a)), ((a[0], a[1], b[0], b[1]), LineString([a, b]))):
                    own = exact_module._curve_distance(plain, kind, shape)
                    worst = max(worst, abs(own - chords.distance(geometry)))
        self.assertLess(worst, 1.5e-8)

    def test_an_arc_is_held_by_centre_radius_and_its_two_ends(self):
        cx, cy, radius, a0, sweep, start, end = exact_module._arc_shape((9.0, 20.0), (10.0, 19.0), (11.0, 20.0))
        self.assertEqual((cx, cy, radius, start, end), (10.0, 20.0, 1.0, (9.0, 20.0), (11.0, 20.0)))
        self.assertAlmostEqual(abs(sweep), math.pi, places=12)
        back = exact_module._arc_shape((11.0, 20.0), (10.0, 19.0), (9.0, 20.0))
        self.assertAlmostEqual(back[4], -sweep, places=12, msg="drawn the other way, the same arc")
        self.assertIsNone(exact_module._arc_shape((0.0, 0.0), (1.0, 0.0), (2.0, 0.0)), "three points on a line are no arc")
        # with its footprint turned by 90 degrees (KiCad's angle) and laid at (100, 50): centre and ends whole nanometres
        turned = exact_module._arc_shape((-1.0, 0.0), (0.0, -1.0), (1.0, 0.0), (100.0, 50.0, 90.0))
        self.assertEqual((turned[0], turned[1], turned[2]), (100.0, 50.0, 1.0))
        self.assertEqual(sorted((turned[5], turned[6])), [(100.0, 49.0), (100.0, 51.0)])
        self.assertEqual(exact_module._curve_distance((98.5, 50.0), "arc", turned), 0.5, "its top points to -x now")

    @staticmethod
    def parts(words: str, kind: str, area=None, moved=None) -> list:
        from pcbx import sexpr
        return exact_module._mask_parts(sexpr.loads(words).root, kind, area, moved)

    def test_what_each_kind_of_drawing_becomes(self):
        """The exact shape of a drawing (`_mask_parts`), for the kinds the small boards and stickhub do not have."""
        stroke = "(stroke (width 0.2) (type solid))"
        (kind, shape, radius, _chords), = self.parts(f'(gr_rect (start 1 2) (end 3 5) {stroke} (fill no) (layer "F.Mask"))', "rect")
        self.assertEqual((kind, shape.geom_type, round(shape.length, 9), radius), ("flat", "LinearRing", 10.0, 0.1),
                         "a rectangle that is not filled is its outline with half the stroke")
        (kind, shape, radius, _chords), = self.parts(f'(gr_rect (start 1 2) (end 3 5) {stroke} (fill yes) (layer "F.Mask"))', "rect")
        self.assertEqual((kind, shape.geom_type, shape.area, radius), ("flat", "Polygon", 6.0, 0.1))
        (kind, shape, radius, _chords), = self.parts(f'(gr_rect (start 1 2) (end 3 5) (stroke (width 0) (type solid)) (fill no) '
                                                     f'(layer "F.Mask"))', "rect")
        self.assertEqual((kind, shape.geom_type, radius), ("flat", "LinearRing", 0.05),
                         "an outline without a stroke has KiCad's 0.1 mm (B-330). B-322R held it for the line itself - "
                         "an assumption nobody had measured: KiCad 9.0.6 names copper 0.049995 mm beside it")
        (kind, shape, radius, _chords), = self.parts(f'(gr_circle (center 5 5) (end 5.8 5) {stroke} (fill yes) (layer "F.Mask"))', "circle")
        self.assertEqual((kind, shape.geom_type, (shape.x, shape.y), round(radius, 12)), ("flat", "Point", (5.0, 5.0), 0.9),
                         "a filled circle with a stroke: a point with r + half the stroke")
        (kind, shape, radius, chords), = self.parts(f'(gr_circle (center 5 5) (end 5.8 5) {stroke} (fill no) (layer "F.Mask"))', "circle")
        self.assertEqual((kind, shape, radius, chords.is_closed), ("ring", (5.0, 5.0, 0.8), 0.1, True))
        # KiCad 5 / 6 wrote an arc as its centre, the point it starts at and its angle
        (kind, shape, radius, _chords), = self.parts('(gr_arc (start 10 20) (end 11 20) (angle 90) (width 0.2) (layer "F.Mask"))', "arc")
        self.assertEqual((kind, shape[:3], radius, shape[5], shape[6]), ("arc", (10.0, 20.0, 1.0), 0.1, (11.0, 20.0), (10.0, 21.0)))
        self.assertAlmostEqual(abs(shape[4]), math.pi / 2.0, places=9)
        (kind, shape, radius, _chords), = self.parts(f'(gr_arc (start 9 20) (mid 11 20) (end 9 20) {stroke} (layer "F.Mask"))', "arc")
        self.assertEqual((kind, shape, radius), ("ring", (10.0, 20.0, 1.0), 0.1), "an arc whose ends meet is a full circle")
        (kind, shape, radius, _chords), = self.parts(f'(gr_arc (start 9 20) (mid 10 20) (end 11 20) {stroke} (layer "F.Mask"))', "arc")
        self.assertEqual((kind, list(shape.coords), radius), ("flat", [(9.0, 20.0), (11.0, 20.0)], 0.1), "three points on a line")
        # a footprint's line, the footprint at (100, 50) and turned by 30 degrees: the points are whole nanometres
        (kind, shape, radius, _chords), = self.parts(f'(fp_line (start 1 0) (end 2 0) {stroke} (layer "F.Mask"))', "line", None, (100.0, 50.0, 30.0))
        self.assertEqual((kind, list(shape.coords), radius), ("flat", [(100.866025, 49.5), (101.732051, 49.0)], 0.1))
        # a Bezier curve is chords, grown by what they can be off; a polygon with an arc in its outline keeps the
        # polygon of pcbx.board, grown by the error of its chords
        (kind, shape, radius, _chords), = self.parts(f'(gr_curve (pts (xy 0 0) (xy 1 2) (xy 3 2) (xy 4 0)) {stroke} (layer "F.Mask"))', "curve")
        self.assertEqual((kind, shape.geom_type, len(shape.coords)), ("flat", "LineString", 25))
        self.assertAlmostEqual(radius, 0.1 + 6.0 * math.hypot(1.0, 2.0) / (8.0 * 24 * 24), places=12)
        area = box(0.0, 0.0, 2.5, 1.0)
        (kind, shape, radius, _chords), = self.parts('(gr_poly (pts (xy 0 0) (xy 2 0) (arc (start 2 0) (mid 2.5 0.5) (end 2 1)) (xy 0 1)) '
                                                     f'{stroke} (fill yes) (layer "F.Mask"))', "poly", area)
        self.assertEqual((kind, shape is area, radius), ("flat", True, geom.ARC_ERROR_MM))

    def test_the_stroke_and_the_fill_as_kicad_reads_them(self):
        """`_mask_stroke` (B-330): a drawing without a stroke that is not filled gets 0.1 mm; a filled one keeps 0;
        without a word on the fill KiCad fills a rectangle and a circle that have no stroke, and every polygon."""
        from pcbx import sexpr
        none, thin = "(stroke (width 0) (type solid))", "(stroke (width 0.2) (type solid))"
        rows = [("line", f"(gr_line (start 1 2) (end 3 2) {none})", (0.1, False)),
                ("line", f"(gr_line (start 1 2) (end 3 2) {thin})", (0.2, False)),
                ("arc", f"(gr_arc (start 1 2) (mid 2 1) (end 3 2) {none})", (0.1, False)),
                ("curve", f"(gr_curve (pts (xy 1 2) (xy 2 1) (xy 3 1) (xy 4 2)) {none})", (0.1, False)),
                ("rect", f"(gr_rect (start 1 2) (end 3 5) {none} (fill no))", (0.1, False)),
                ("rect", f"(gr_rect (start 1 2) (end 3 5) {none} (fill yes))", (0.0, True)),
                ("rect", f"(gr_rect (start 1 2) (end 3 5) {thin} (fill no))", (0.2, False)),
                ("rect", f"(gr_rect (start 1 2) (end 3 5) {thin} (fill yes))", (0.2, True)),
                ("circle", f"(gr_circle (center 5 5) (end 5.8 5) {none} (fill no))", (0.1, False)),
                ("circle", f"(gr_circle (center 5 5) (end 5.8 5) {none} (fill yes))", (0.0, True)),
                ("poly", f"(gr_poly (pts (xy 1 1) (xy 3 1) (xy 3 2)) {none} (fill no))", (0.1, False)),
                ("poly", f"(gr_poly (pts (xy 1 1) (xy 3 1) (xy 3 2)) {none} (fill yes))", (0.0, True)),
                # no word on the fill
                ("rect", f"(gr_rect (start 1 2) (end 3 5) {none})", (0.0, True)),
                ("rect", f"(gr_rect (start 1 2) (end 3 5) {thin})", (0.2, False)),
                ("circle", f"(gr_circle (center 5 5) (end 5.8 5) {none})", (0.0, True)),
                ("circle", f"(gr_circle (center 5 5) (end 5.8 5) {thin})", (0.2, False)),
                ("poly", f"(gr_poly (pts (xy 1 1) (xy 3 1) (xy 3 2)) {none})", (0.0, True)),
                ("poly", f"(gr_poly (pts (xy 1 1) (xy 3 1) (xy 3 2)) {thin})", (0.2, True)),
                # KiCad holds a stroke in whole nanometres: under half of one it is none; below zero it is none,
                # and without a word on the fill such a rectangle is NOT filled (its stroke is not 0)
                ("line", "(gr_line (start 1 2) (end 3 2) (stroke (width 0.0000004) (type solid)))", (0.1, False)),
                ("line", "(gr_line (start 1 2) (end 3 2) (stroke (width 0.0000006) (type solid)))", (6e-07, False)),
                ("line", "(gr_line (start 1 2) (end 3 2) (stroke (width -0.1) (type solid)))", (0.1, False)),
                ("rect", "(gr_rect (start 1 2) (end 3 5) (stroke (width 0.0000004) (type solid)) (fill no))", (0.1, False)),
                ("rect", "(gr_rect (start 1 2) (end 3 5) (stroke (width 0.0000004) (type solid)))", (0.0, True)),
                ("rect", "(gr_rect (start 1 2) (end 3 5) (stroke (width -0.1) (type solid)))", (0.1, False)),
                ("rect", "(gr_rect (start 1 2) (end 3 5) (stroke (width -0.1) (type solid)) (fill yes))", (0.0, True))]
        found = [(kind, words, exact_module._mask_stroke(sexpr.loads(words).root, kind)) for kind, words, _expected in rows]
        self.assertEqual(found, [(kind, words, expected) for kind, words, expected in rows])
        (kind, shape, radius, _chords), = self.parts(f'(gr_line (start 1 2) (end 3 2) {none} (layer "F.Mask"))', "line")
        self.assertEqual((kind, list(shape.coords), radius), ("flat", [(1.0, 2.0), (3.0, 2.0)], 0.05))
        (kind, shape, radius, _chords), = self.parts(f'(gr_circle (center 5 5) (end 5.8 5) {none} (fill no) (layer "F.Mask"))', "circle")
        self.assertEqual((kind, shape, radius), ("ring", (5.0, 5.0, 0.8), 0.05))
        (kind, shape, radius, _chords), = self.parts(f'(gr_arc (start 1 2) (mid 2 1) (end 3 2) {none} (layer "F.Mask"))', "arc")
        self.assertEqual((kind, shape[:3], radius), ("arc", (2.0, 2.0, 1.0), 0.05))
        (kind, shape, radius, _chords), = self.parts(f'(gr_circle (center 5 5) (end 5.8 5) {none} (layer "F.Mask"))', "circle")
        self.assertEqual((kind, shape.geom_type, round(radius, 12)), ("flat", "Point", 0.8), "no word on the fill, no stroke: filled")
        (kind, shape, radius, _chords), = self.parts(f'(gr_rect (start 1 2) (end 3 5) {none} (layer "F.Mask"))', "rect")
        self.assertEqual((kind, shape.geom_type, radius), ("flat", "Polygon", 0.0))

    def test_the_slanted_candidates_stand_where_their_names_say(self):
        """The candidates that are written as numbers (whole nanometres): their gap, measured here again."""
        length = math.hypot(2.0, 2.8)
        normal = (2.8 / length, -2.0 / length)
        for candidate, x0, nm in ((SLANT_IN, 125.0, -0.29), (SLANT_OUT, 130.5, 0.52)):
            corner = (x0 + 2.0, 101.8)
            stands = min(normal[0] * (p[0] - corner[0]) + normal[1] * (p[1] - corner[1]) - 0.1 for p in candidate)
            self.assertAlmostEqual(stands * 1e6, nm, delta=0.01)
        for candidate, centre, reach, nm in ((LINE_END_IN, (118.0, 107.2), 0.25, -499.71), (LINE_END_OUT, (122.5, 107.2), 0.25, 500.08),
                                             (CORNER_IN, (126.5, 107.7), 0.2, -60.20), (CORNER_OUT, (131.5, 107.7), 0.2, 59.81)):
            self.assertAlmostEqual((to_segment(centre, candidate[0], candidate[1]) - reach) * 1e6, nm, delta=0.01)
        for cx, candidate, nm in zip([103.0, 107.5, 112.0, 116.5, 121.0, 125.5], TANGENT, TANGENT_NM):
            self.assertAlmostEqual((to_segment((cx, 100.8), candidate[0], candidate[1]) - 1.2) * 1e6, nm, delta=0.01)
        for cx, at, gap in zip([103.0, 107.5, 112.0, 116.5, 121.0], VIAS_84, VIAS_84_GAP):
            self.assertAlmostEqual(math.hypot(at[0] - cx, at[1] - 84.5) - 1.4, gap, delta=1e-6)
        self.assertAlmostEqual(math.hypot(VIA_87[0] - 125.5, VIA_87[1] - 84.5) - 1.4, -0.0005, delta=1e-6)


class Openings(SwitchOn):
    """Without KiCad: what the check reads from the file and what it says of every case of the main board."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cases = main_cases()
        cls.path = write_board(cls.work / "main", cls.cases, 0.0, MAIN_EDITS)
        cls.project = Project.open(cls.path)
        cls.exact = Exact(cls.project.board(), cls.project.rules())

    def test_every_case_as_measured_with_kicad(self):
        wrong = [(case.name, mine(self.exact, case)) for case in self.cases if mine(self.exact, case) != case.exact]
        self.assertEqual(wrong, [])

    def test_what_is_read_from_the_board_and_the_project(self):
        masks = self.exact._masks
        self.assertEqual(masks.s2c, 0.0)
        self.assertEqual(sorted(masks.sides), [0, 1])
        front = [label for _area, label, _uuid in masks.openings[0]]
        self.assertIn("rect of LG1 on F.Mask", front)
        self.assertNotIn("rect of LG2 on F.Mask", front, "a footprint with allow_soldermask_bridges is left out")
        self.assertEqual(sum(1 for label in front if label.startswith("text")), 2)
        self.assertEqual(sum(1 for label in front if label.startswith("zone")), 0, "a zone on a mask layer is no opening")
        self.assertEqual({key: round(value, 6) for key, value in masks.pad_reach.items()},
                         {("pad TP1.1", 0): 0.4, ("pad C1.1", 0): 0.35, ("pad C1.2", 0): 0.35, ("pad D1.1", 0): 0.1,
                          ("pad D1.2", 0): 0.1})
        self.assertEqual([net for net, _copper, _clearance in masks.pours[1]], ["GND"])

    def test_a_drawing_is_held_as_a_centre_geometry_with_a_radius(self):
        """B-322R: beside its polygon every opening keeps its exact shape - `parts` (kind, shape, radius, chords)."""
        masks = self.exact._masks
        by_uuid = {drawn: masks.parts[0][position] for position, (_area, _label, drawn) in enumerate(masks.openings[0])}
        (kind, shape, radius, chords), = by_uuid[ident("ring across")]            # an open circle, r 0.75, stroke 0.15
        self.assertEqual((kind, shape, radius), ("ring", (111.0, 92.0, 0.75), 0.075))
        self.assertLess(abs(chords.length - 2.0 * math.pi * 0.75), 1e-4)
        (kind, shape, radius, _chords), = by_uuid[ident("arc across")]            # (124, 93) over (125, 92) to (126, 93)
        self.assertEqual((kind, shape[:3], radius, shape[5], shape[6]), ("arc", (125.0, 93.0, 1.0), 0.1, (124.0, 93.0), (126.0, 93.0)))
        self.assertAlmostEqual(abs(shape[4]), math.pi, places=12)
        (kind, shape, radius, _chords), = by_uuid[ident("line across")]           # a line with a stroke of 0.3
        self.assertEqual((kind, list(shape.coords), radius), ("flat", [(118.0, 91.0), (121.0, 91.0)], 0.15))
        (kind, shape, radius, _chords), = by_uuid[ident("stroke in")]             # a filled polygon with a stroke of 0.2
        self.assertEqual((kind, shape.geom_type, round(shape.area, 9), radius), ("flat", "Polygon", 1.0, 0.1))
        (kind, shape, radius, _chords), = by_uuid[ident("edge -0.010")]           # a filled rectangle without a stroke
        self.assertEqual((kind, shape.bounds, radius), ("flat", (102.0, 82.5, 104.0, 84.5), 0.0))
        (kind, shape, radius, _chords), = by_uuid[ident("turned/rect")]           # in a footprint turned by 90 degrees
        self.assertEqual((kind, shape.bounds, radius), ("flat", (116.5, 99.5, 119.5, 100.5), 0.0))
        (kind, shape, radius, _chords), = by_uuid[ident("text across")]           # a text: the box, as its polygon
        self.assertEqual((kind, radius), ("flat", 0.0))
        self.assertEqual(len(masks.boxes[0]), len(masks.openings[0]))

    def test_a_problem_says_where_and_how_much_to_leave(self):
        case = next(case for case in self.cases if case.name == "edge -0.010")
        problems = [problem for problem in self.exact.check([case.candidate]) if problem["type"] == BRIDGE]
        self.assertEqual(len(problems), 1)
        problem = problems[0]
        self.assertEqual((problem["layer"], problem["other_net"], problem["limit"]), ("F.Cu", "+9V", 0.0))
        self.assertAlmostEqual(problem["value"], -0.01, places=6)
        self.assertIn("rect of the board on F.Mask", problem["other"])
        self.assertEqual(problem["other_uuid"], ident("edge -0.010"), "the drawing on the mask layer")
        self.assertTrue(102.0 <= problem["at"][0] <= 104.2 and 82.5 <= problem["at"][1] <= 84.5)
        # the search closes the cells within "close" of "at": the whole 2 mm square lies inside that
        self.assertTrue(2.0 < problem["close"] <= 3.2)
        self.assertFalse(self.exact.clean([case.candidate]))

    def test_inside_the_clearance_a_pads_opening_is_named_as_clearance_alone(self):
        """D1's pads have a mask margin of 0.1 mm, the clearance is 0.2 mm: a track of MID 0.05 mm beside D1.1 (GND)
        is refused for `clearance` and gets no second finding (the search can push a small miss of a distance; a
        finding that is no distance would forbid that) - and a track 0.15 mm beside it, outside the opening, is
        named `clearance` as before."""
        near = track("MID", "F.Cu", (126.35, 87.7), (126.35, 88.3))
        self.assertEqual([problem["type"] for problem in self.exact.check([near])], ["clearance"])
        farther = track("MID", "F.Cu", (126.25, 87.7), (126.25, 88.3))
        self.assertEqual([problem["type"] for problem in self.exact.check([farther])], ["clearance"])

    def test_added_and_removed_copper_counts_under_an_opening(self):
        """`one net only`: nothing under the opening - a track of MID is clean; after a track of +9V is laid there
        it is a bridge; after that track is taken off again it is clean."""
        case = next(case for case in self.cases if case.name == "one net only")
        board = Board.load(self.path)
        exact = Exact(board, self.project.rules())
        self.assertFalse(mine(exact, case))
        laid = board.add_track("+9V", "F.Cu", (133.2, 84.0), (133.6, 84.0), 0.2)
        exact.add(laid)
        self.assertTrue(mine(exact, case))
        self.assertFalse(any(p["type"] == BRIDGE for p in exact.check([case.candidate], ignore=[laid.uuid])))
        board.remove(laid)
        exact.remove(laid)
        self.assertFalse(mine(exact, case))

    def test_the_pour_counts_by_its_outline_while_the_board_is_not_filled(self):
        """The benchmark's inputs come with their zones emptied: the GND zone of B.Cu has no fill in this file, and
        a track of MID under an opening of the back is a bridge all the same (KiCad fills before it judges)."""
        board = self.project.board()
        self.assertEqual([zone.is_filled for zone in board.zones if zone.layers], [False])
        case = next(case for case in self.cases if case.name == "pour and a track of another net")
        self.assertTrue(mine(self.exact, case))

    def test_with_the_switch_off_nothing_is_read_and_nothing_named(self):
        with the_switch_off():
            exact = Exact(Board.load(self.path), self.project.rules())
            self.assertIsNone(exact._masks)
            named = [case.name for case in self.cases if mine(exact, case)]
            self.assertEqual(named, [])


class Measured(SwitchOn):
    """Without KiCad: the check's word for every case of B-322R's measurement and of CHECKER-V2's verification, as
    `exact` has it. KiCad's word for each of them is measured again by AgreementWithKiCad."""

    def boards(self) -> List[tuple]:
        return measured_boards() + [("clearance arcs", arc_clearance_cases(), 0.05, MAIN_EDITS[:1])]

    def test_every_case_as_measured_with_kicad(self):
        wrong, count = [], 0
        for name, cases, clearance, edits in self.boards():
            path = write_board(self.work / slug(name), cases, clearance, edits)
            project = Project.open(path)
            exact = Exact(project.board(), project.rules())
            for case in cases:
                count += 1
                if mine(exact, case) != case.exact:
                    wrong.append((name, case.name, mine(exact, case)))
        self.assertEqual(wrong, [])
        self.assertEqual(count, 27 + 17 + 43 + 10 + 8 + 6 + 6 + 3)

    def test_nothing_kicad_names_is_missed_and_what_is_named_beyond_it_has_a_kind(self):
        """Of the 120 cases: the ONE the check does not call a bridge although KiCad does is copper inside a pad's
        opening that is also inside the clearance (named `clearance`); the cases it names beyond KiCad, by kind."""
        cases = [case for _name, cases, _clearance, _edits in self.boards() for case in cases]
        self.assertEqual([case.name for case in cases if case.kicad and not case.exact], ["v2 R1.1 left 0.150"])
        self.assertEqual([case.why for case in cases if case.kicad and not case.exact], [PAD_IN_CLEARANCE])
        beyond = Counter(case.why for case in cases if case.exact and not case.kicad)
        self.assertEqual(dict(beyond), {CIRCLE_STROKE: 6, ARC_NM: 1, TEXT_BOX: 1, BEYOND_SEARCH: 3})
        self.assertEqual([case.name for case in cases if case.why and case.exact == case.kicad], [])


class Hairlines(SwitchOn):
    """B-330, without KiCad: the check's word for CHECKER-V2's 103 cases round drawings without a stroke, for the
    eight cases of a drawing without a word on its fill and for the three of a stroke KiCad holds as none, as `exact`
    has it. KiCad's word for each of them is measured again by AgreementWithKiCad."""

    def boards(self) -> List[tuple]:
        return checker_hairlines() + [("no word on the fill", no_word_cases(), None, (), None),
                                      ("a stroke KiCad holds as none", thin_stroke_cases(), None, (), None)]

    def test_every_case_as_measured_with_kicad(self):
        wrong, count = [], 0
        for name, cases, clearance, edits, defaults in self.boards():
            path = write_board(self.work / slug(name), cases, clearance, edits, defaults)
            project = Project.open(path)
            exact = Exact(project.board(), project.rules())
            for case in cases:
                count += 1
                if mine(exact, case) != case.exact:
                    wrong.append((name, case.name, mine(exact, case)))
        self.assertEqual(wrong, [])
        self.assertEqual(count, 18 + 41 + 21 + 8 + 9 + 6 + 8 + 3)

    def test_the_46_cases_kicad_names_and_the_check_of_b322r_did_not(self):
        """The letters of V2_HAIR_WORDS: 46 cases B - and of the 103 nothing KiCad names is missed now; what the check
        names beyond KiCad is the stroke of a circle (7) and the stroke of an almost closed arc (3)."""
        letters = Counter(letter for words in V2_HAIR_WORDS.values() for letter in words.values())
        self.assertEqual(dict(letters), {"B": 46, "b": 11, "n": 36, "s": 7, "a": 3})
        cases = [case for _name, cases, _clearance, _edits, _defaults in checker_hairlines() for case in cases]
        self.assertEqual(len(cases), 103)
        self.assertEqual([case.name for case in cases if case.kicad and not case.exact], [])
        beyond = Counter(case.why for case in cases if case.exact and not case.kicad)
        self.assertEqual(dict(beyond), {CIRCLE_STROKE: 7, ARC_ALMOST_CLOSED: 3})
        self.assertEqual([case.name for case in cases if case.why and case.exact == case.kicad], [])

    def test_the_polygon_kept_for_the_pours_has_the_stroke_too(self):
        """`_drawn_on_mask`: the polygon of a line without a stroke is 0.1 mm wide (B-322R kept 0.001 mm), that of a
        FILLED rectangle without a stroke is the rectangle itself."""
        _name, cases, clearance, edits, defaults = checker_hairlines()[4]          # M2: lines, arcs, circles, a filled rectangle
        path = write_board(self.work / "polygon", cases, clearance, edits, defaults)
        project = Project.open(path)
        masks = Exact(project.board(), project.rules())._masks
        by_uuid = {drawn: area for area, _label, drawn in masks.openings[0]}
        line_area = by_uuid[ident("n2 hairline line, a track's side 0.049995 mm off")]
        self.assertAlmostEqual(line_area.bounds[2] - line_area.bounds[0], 1.6 + 0.1, places=6)
        self.assertAlmostEqual(line_area.bounds[3] - line_area.bounds[1], 0.1, places=6)
        filled = by_uuid[ident("n2 filled rectangle without a stroke, a track's side 5 nm off")]
        self.assertAlmostEqual(filled.area, 1.6 * 1.2, places=9)
        self.assertEqual(masks.pad_reach, {})


def held(masks) -> Optional[tuple]:
    """What a mask part of the check holds, in a form two of them can be compared by."""
    if masks is None:
        return None
    openings = {number: [(label, drawn, area.wkt) for area, label, drawn in rows] for number, rows in masks.openings.items()}
    parts = {number: [[(kind, shape.wkt if kind == "flat" else shape, grow) for kind, shape, grow, _chords in entry]
                      for entry in rows] for number, rows in masks.parts.items()}
    pours = {number: [(net, copper.wkt, clearance) for net, copper, clearance in rows] for number, rows in masks.pours.items()}
    return masks.s2c, list(masks.sides), openings, parts, dict(masks.pad_reach), masks.pad_reach_max, pours


class ReadOnce(SwitchOn):
    """B-330: what a board FILE holds for the mask rule - the drawings on its mask layers, its pads' own openings - is
    read ONCE for a board and not again when the index is built anew (every rip-up builds it anew; on 29 of the
    benchmark's 39 inputs that reading was all the switch did). It is read again when a part has been moved or the
    project's clearance is another; the pours under an opening are read at every rebuild. What the check holds is
    always what a new reading of the board gives."""

    def counted(self, path: Path, steps=()) -> tuple:
        """One check is built on the board; then, for every step, `step(check)` is done and the index is built anew.
        -> (how often the board file was read for the mask rule, the check, its mask part after every build)"""
        read, real = [], exact_module._drawn_on_mask

        def drawn(board):
            read.append(1)
            return real(board)

        exact_module._drawn_on_mask = drawn
        try:
            project = Project.open(path)
            exact = Exact(project.board(), project.rules())
            seen = [exact._masks]
            for step in steps:
                step(exact)
                exact.rebuild()
                seen.append(exact._masks)
        finally:
            exact_module._drawn_on_mask = real
        return len(read), exact, seen

    @staticmethod
    def nothing(exact) -> None:
        """A step that changes nothing: the index is only built anew."""

    @staticmethod
    def anew(exact):
        """The mask part as a NEW reading of the board gives it now."""
        return exact_module._Masks(exact.board, exact.rules, exact._index)

    def test_a_board_without_mask_data_is_read_once(self):
        count, exact, seen = self.counted(SYNTH, [self.nothing] * 3)
        self.assertEqual(seen, [None] * 4)
        self.assertEqual(count, 1)
        self.assertFalse(self.anew(exact))
        self.assertIsNone(exact._mask_kept[3])

    def test_a_board_with_openings_is_read_once_and_holds_what_a_new_reading_gives(self):
        path = write_board(self.work / "main", main_cases(), 0.0, MAIN_EDITS)
        count, exact, seen = self.counted(path, [self.nothing] * 3)
        self.assertEqual(count, 1)
        self.assertEqual(len({id(masks) for masks in seen}), 4, "the mask part itself is built at every rebuild")
        new = held(self.anew(exact))
        self.assertTrue(new[2][0] and new[2][1] and new[4] and new[6][1], "openings on both sides, pads that reach, a pour")
        for masks in seen:
            self.assertEqual(held(masks), new)

    def test_the_check_answers_the_same_after_the_index_is_built_anew(self):
        cases = main_cases()
        path = write_board(self.work / "answers", cases, 0.0, MAIN_EDITS)
        project = Project.open(path)
        exact = Exact(project.board(), project.rules())
        first = [exact.check([case.candidate]) for case in cases]
        exact.rebuild()
        exact.rebuild()
        self.assertEqual([exact.check([case.candidate]) for case in cases], first)
        self.assertEqual([any(problem["type"] == BRIDGE for problem in problems) for problems in first],
                         [case.exact for case in cases])

    def test_a_moved_part_is_read_again(self):
        path = write_board(self.work / "moved", main_cases(), 0.0, MAIN_EDITS)

        def move(exact) -> None:
            exact.board.move_footprint("LG1", x=109.7, y=99.7)                    # it stood at (109, 100)

        count, exact, seen = self.counted(path, [self.nothing, move, self.nothing])
        self.assertEqual(count, 2)
        self.assertEqual(held(seen[1]), held(seen[0]))
        self.assertEqual(held(seen[3]), held(seen[2]))
        self.assertEqual(held(seen[3]), held(self.anew(exact)))
        before = {drawn: area.bounds for area, _label, drawn in seen[0].openings[0]}
        after = {drawn: area.bounds for area, _label, drawn in seen[3].openings[0]}
        moved = [drawn for drawn in before if before[drawn] != after[drawn]]
        self.assertEqual(moved, [ident("fp/rect")])
        self.assertAlmostEqual(after[moved[0]][0] - before[moved[0]][0], 0.7, places=9)
        self.assertAlmostEqual(after[moved[0]][1] - before[moved[0]][1], -0.3, places=9)

    def test_the_pours_are_read_at_every_rebuild(self):
        path = write_board(self.work / "pours", main_cases(), 0.0, MAIN_EDITS)

        def no_zones(exact) -> None:
            del exact.board.zones[:]

        count, exact, seen = self.counted(path, [no_zones])
        self.assertEqual(count, 1)
        self.assertEqual([net for net, _copper, _clearance in seen[0].pours[1]], ["GND"])
        self.assertEqual(seen[1].pours[1], [])
        self.assertEqual(held(seen[1]), held(self.anew(exact)))

    def test_another_clearance_of_the_project_is_read_again(self):
        path = write_board(self.work / "clearance", main_cases(), 0.0, MAIN_EDITS)

        def wider(exact) -> None:
            exact.rules.minima["solder_mask_to_copper_clearance"] = 0.05

        count, exact, seen = self.counted(path, [wider, self.nothing])
        self.assertEqual(count, 2)
        self.assertEqual((seen[0].s2c, seen[1].s2c, seen[2].s2c), (0.0, 0.05, 0.05))
        self.assertAlmostEqual(seen[2].pad_reach[("pad TP1.1", 0)], 0.4 + 0.05, places=9)
        self.assertEqual(held(seen[2]), held(self.anew(exact)))

    def test_with_the_switch_off_nothing_is_read(self):
        with the_switch_off():
            count, exact, seen = self.counted(SYNTH, [self.nothing] * 3)
        self.assertEqual((count, seen, exact._mask_kept), (0, [None] * 4, None))


class SearchGoesRound(SwitchOn):
    """The search of pcbx.route.core and an opening across its way. MID joins R2.2 (119, 96) and R3.1 (127, 96): the
    straight track along y = 96 crosses an opening of F.Mask (122.5 .. 123.5, 95.4 .. 98.0) that shows a short track
    of +9V at its lower end, 1.2 mm from that line - nothing but the mask speaks against the straight track."""

    AREA = box(122.5, 95.4, 123.5, 98.0)

    def route(self, name: str, on: bool):
        from pcbx.route.core import Router
        case = Case("across the way", rect("across the way", 122.5, 95.4, 123.5, 98.0), ["across the way"],
                    [track("+9V", "F.Cu", (123.0, 97.4), (123.0, 97.8))], track("MID", "F.Cu", (119.0, 96.0), (127.0, 96.0)), True)
        path = write_board(self.work / name, [case], None)
        with (contextlib.nullcontext() if on else the_switch_off()):
            project = Project.open(path)
            board = project.board()
            board.seed_uuids(0)
            router = Router(board, project.rules())
            result = router.route_net("MID")
        under = [item for item in board.tracks
                 if item.net == "MID" and item.layer == "F.Cu"
                 and LineString([item.start, item.end]).buffer(item.width / 2.0).intersection(self.AREA).area > 1e-9]
        under += [item for item in board.vias
                  if item.net == "MID" and Point(item.x, item.y).buffer(item.size / 2.0).intersection(self.AREA).area > 1e-9]
        return result, under, router

    def test_without_the_switch_the_straight_track_is_laid_through_the_opening(self):
        result, under, router = self.route("off", on=False)
        self.assertEqual((result["connections"], result["open"]), (2, 0), result["reasons"])
        self.assertIsNone(router.exact._masks)
        self.assertGreater(len(under), 0, "the straight way crosses the opening: KiCad would name a bridge")

    def test_with_the_switch_the_search_goes_round_and_still_joins_the_net(self):
        result, under, router = self.route("on", on=True)
        self.assertEqual((result["connections"], result["open"]), (2, 0), result["reasons"])
        self.assertEqual(under, [], "no copper of MID under the opening")
        self.assertGreater(result["tries"], 2, "the first way was refused by the exact check, the search asked again")


class AgreementWithKiCad(SwitchOn):
    """KiCad 9's DRC on the boards with every candidate laid, against the exact check's word for each candidate."""

    def judge(self, name: str, cases: List[Case], clearance: Optional[float], edits=(),
              defaults: Optional[dict] = None) -> List[tuple]:
        """-> [(case name, KiCad names a bridge, the exact check names one)]"""
        from pcbx.checker import drc
        folder = self.work / name
        path = write_board(folder / "board", cases, clearance, edits, defaults)
        project = Project.open(path)
        exact = Exact(project.board(), project.rules())
        copy = Board.load(path)
        uuids = {}
        for case in cases:
            c = case.candidate
            item = copy.add_track(c["net"], c["layer"], c["start"], c["end"], c["width"]) if c["kind"] == "track" \
                else copy.add_via(c["net"], c["at"], c["size"], c["drill"], layers=c["layers"])
            uuids[case.name] = item.uuid
        stage = folder / "stage"
        stage.mkdir()
        kicad.copy_project_context(path.parent, stage, path.stem, with_schematic=False)
        result = drc.run(copy.save(stage / path.name), parity=False, refill=True, work_dir=stage / "judge")
        named = set()
        for violation in drc.load_report(result).get("violations", []):
            if violation.get("type") == BRIDGE and not violation.get("excluded"):
                named |= {item.get("uuid") for item in violation.get("items", [])}
        rows = []
        for case in cases:
            theirs = (uuids[case.name] in named) if case.by == "candidate" else any(ident(key) in named for key in case.openings)
            rows.append((case.name, theirs, mine(exact, case)))
        return rows

    def compare(self, rows: List[tuple], cases: List[Case]) -> None:
        table = "\n".join(f"    {name:55} KiCad {theirs!s:5} exact {own!s:5}" for name, theirs, own in rows)
        expected = [(case.name, case.kicad, case.exact) for case in cases]
        self.assertEqual(rows, expected, "KiCad's DRC and the exact check, case by case:\n" + table)

    def measured(self, name: str) -> None:
        """One board of `measured_boards`: KiCad's word and the check's word for each of its cases."""
        cases, clearance, edits = next((cases, clearance, edits) for board, cases, clearance, edits in measured_boards()
                                       if board == name)
        self.compare(self.judge(slug(name), cases, clearance, edits), cases)

    def test_b322r_the_curved_edges(self):
        """27 cases, the clearance 0. AT AN ARC a touch of a track counts (its side, its round end; the arc's outer
        edge, inner edge, round end) and half a micrometre beside it does not; a via's land must overlap. A straight
        slanted edge to less than a nanometre. A TRACK in the stroke of a circle - open or filled - that does not
        reach the drawn circle is not named by KiCad and is named by the check (CIRCLE_STROKE). The round end of a
        line and the round corner of a stroked polygon between two corners of pcbx.board's polygon: exact."""
        self.measured("curves")

    def test_b322r_a_vias_land_and_the_last_nanometres_at_an_arc(self):
        """17 cases: a via's land at an arc away from its top (84.375 and 87.5 degrees) and at its round end - every
        overlap from 0.0005 mm is named, a touch is not; a track tangent to the arc from 2.17 nm inside to 2.81 nm
        outside - KiCad names it to -0.18 nm and not from +0.82 nm, the check also at +0.82 nm (ARC_NM); a via's land
        in the stroke of a circle - KiCad names it, as the check does."""
        self.measured("curves 2")

    def test_checker_v2_shapes(self):
        """CHECKER-V2's board A: 43 cases at 0.001 mm and less from the limit, every kind of drawing."""
        self.measured("v2 shapes")

    def test_checker_v2_touch(self):
        """CHECKER-V2's board D: a touch at every kind of edge - named at an arc alone."""
        self.measured("v2 touch")

    def test_checker_v2_pads(self):
        """CHECKER-V2's board B: the board's pad_to_mask_clearance of 0.26 mm is every pad's opening."""
        self.measured("v2 pads")

    def test_checker_v2_clearance_where_kicads_search_does_not_reach(self):
        """CHECKER-V2's board C1: 0.06 mm of clearance and no pad margin - KiCad names none, the check three."""
        self.measured("v2 clearance")

    def test_checker_v2_clearance_where_kicads_search_reaches(self):
        """CHECKER-V2's board C2: the same with a pad margin on the board - the same word in all six."""
        self.measured("v2 clearance with a pad margin")

    def hairlines(self, name: str) -> None:
        """One board of `checker_hairlines`: KiCad's word and the check's word for each of its cases."""
        cases, clearance, edits, defaults = next(row[1:] for row in checker_hairlines() if row[0] == name)
        self.compare(self.judge(slug(name), cases, clearance, edits, defaults), cases)

    def test_checker_v2_hairlines_a_circle_an_arc_an_almost_closed_arc(self):
        """CHECKER-V2's board I2, 18 cases: a circle and an arc WITHOUT A STROKE that are not filled have KiCad's
        0.1 mm; an almost closed arc is a full circle for KiCad against a track wider than twice its gap - there
        the check names the stroke and KiCad the drawn curve alone (ARC_ALMOST_CLOSED)."""
        self.hairlines("v2 hairlines I2")

    def test_checker_v2_hairlines_round_an_arc(self):
        """Its board J2, 41 cases: 20 nm off the outer edge of an arc every five degrees - with a stroke of 0.3 mm
        nothing is named, without a stroke everything is; and from 1 nm to 0.005 mm off."""
        self.hairlines("v2 hairlines J2")

    def test_checker_v2_hairlines_how_far_they_reach(self):
        """Its board K2, 21 cases: an arc, a line, a rectangle, a triangle and a circle without a stroke - named up
        to 0.05 mm off, not at 0.1 mm; at a circle KiCad counts the drawn circle alone for a track (CIRCLE_STROKE)."""
        self.hairlines("v2 hairlines K2")

    def test_checker_v2_hairlines_the_projects_line_width_changes_nothing(self):
        """Its board L2, 8 cases: the project's other_line_width is 0.3 mm - the reach stays 0.05 mm."""
        self.hairlines("v2 hairlines L2")

    def test_checker_v2_hairlines_to_the_last_digit(self):
        """Its board M2, 9 cases: 0.049995 mm beside a line named, 0.05 mm not; at an arc 0.05 mm named (a touch),
        0.050005 mm not; a via's land; a FILLED rectangle without a stroke keeps its edge."""
        self.hairlines("v2 hairlines M2")

    def test_checker_v2_hairlines_of_its_board_of_curves(self):
        """The six such cases of its board F2: a circle and a rectangle without a stroke, crossed, touched, missed."""
        self.hairlines("v2 hairlines F2")

    def test_b330_a_drawing_without_a_word_on_its_fill(self):
        """B-330's own eight cases: without a word on the fill KiCad fills a rectangle and a circle that have no
        stroke, and every polygon; with a stroke a rectangle is its outline."""
        cases = no_word_cases()
        self.compare(self.judge("no_word", cases, None), cases)

    def test_b330_a_stroke_kicad_holds_as_none(self):
        """B-330's own three cases: a stroke under half a nanometre and a stroke below zero are no stroke for KiCad
        (the line gets 0.1 mm), a stroke of 0.6 nm is one of a nanometre."""
        cases = thin_stroke_cases()
        self.compare(self.judge("thin_stroke", cases, None), cases)

    def test_every_kind_of_opening(self):
        """The project's clearance is 0: the edge of an opening to 0.001 mm (a track that only touches it is not
        under it); a stroke counts; an open circle is a ring; a line, an arc, a text, a footprint's graphic (turned
        with the footprint; left out where the footprint allows bridges); a zone on a mask layer is no opening;
        one net under an opening is no bridge; the pour counts unless the track leaves none of it there; a via's
        land; a pad's own opening by the pad's and by the footprint's solder mask margin."""
        cases = main_cases()
        self.compare(self.judge("main", cases, 0.0, MAIN_EDITS), cases)

    def test_every_opening_of_the_row_stickhub(self):
        """The real board of the benchmark that has drawn openings: stickhub's row input (zones empty, as every row
        brings them). One short track across every opening the check reads (28: nine squares on F.Mask, the lines,
        arcs, circles, polygons and the text of LOGO1 .. LOGO4 on B.Mask; JP1 allows bridges and is left out) - once
        all of +5V, once all of GND, the net of the pours. KiCad fills and judges each board once - WITH ALL 28
        TRACKS ON IT, so the tracks take the pour away from under one another (CHECKER-V2's finding on B-322): this
        test holds two boards against KiCad, it is no measure of the check case by case. That is class Stickhub.
        +5V: KiCad names 19 openings (under the other nine the track is the only copper); the check names those 19
        and three more - short strokes of LOGO3 that lie wholly in the gap KiCad's fill leaves round the track, where
        the check's estimate of the pour keeps a sliver (the safe side). GND: nothing, for both."""
        from pcbx.checker import drc
        folder = self.work / "stickhub"
        shutil.copytree(STICKHUB, folder / "row")
        board_path = sorted((folder / "row").glob("*.kicad_pcb"))[0]
        project = Project.open(board_path)
        exact = Exact(project.board(), project.rules())
        masks = exact._masks
        openings = [(exact.copper_layers[number], area, label, drawn)
                    for number in masks.sides for area, label, drawn in masks.openings[number]]
        self.assertEqual(len(openings), 28)
        self.assertFalse(any("JP1" in label for _layer, _area, label, _drawn in openings))
        labels = {drawn: label for _layer, _area, label, drawn in openings}
        self.assertEqual(len(labels), 28, "every drawing has a uuid of its own")
        told = {}
        for net in ("+5V", "GND"):
            candidates = []
            for layer, area, _label, _drawn in openings:
                point = area.representative_point()
                candidates.append(track(net, layer, (round(point.x - 0.2, 4), round(point.y, 4)),
                                        (round(point.x + 0.2, 4), round(point.y, 4)), width=0.15))
            copy = Board.load(board_path)
            for c in candidates:
                copy.add_track(c["net"], c["layer"], c["start"], c["end"], c["width"])
            stage = folder / f"stage_{net.strip('+')}"
            stage.mkdir()
            kicad.copy_project_context(board_path.parent, stage, board_path.stem, with_schematic=False)
            result = drc.run(copy.save(stage / board_path.name), parity=False, refill=True, work_dir=stage / "judge")
            theirs = set()
            for violation in drc.load_report(result).get("violations", []):
                if violation.get("type") == BRIDGE and not violation.get("excluded"):
                    theirs |= {item.get("uuid") for item in violation.get("items", [])} & set(labels)
            own = {problem["other_uuid"] for c in candidates for problem in exact.check([c]) if problem["type"] == BRIDGE}
            told[net] = (len(theirs), sorted(labels[key] for key in theirs - own), sorted(labels[key] for key in own - theirs))
        self.assertEqual(told["GND"], (0, [], []), "the pour's own net under its openings is no bridge")
        named, missed, more = told["+5V"]
        self.assertEqual((named, missed), (19, []), "every opening KiCad names is named")
        self.assertEqual(more, ["arc of LOGO3 on B.Mask", "arc of LOGO3 on B.Mask", "line of LOGO3 on B.Mask"])

    def test_the_projects_clearance_moves_the_edge(self):
        """solder_mask_to_copper_clearance 0.05 mm on the board whose pad TP1 has a mask margin of 0.4 mm (so that
        KiCad's search reaches 0.8 mm): copper nearer than 0.05 mm to a drawn opening is under it, copper at exactly
        0.05 mm is not; and a pad's own opening reaches margin + clearance = 0.45 mm."""
        cases = ladder([0.040, 0.049, 0.050, 0.051, 0.060], [True, True, False, False, False])
        for name, candidate, named in (
                ("pad margin 0.4 + 0.05, 0.449 beside", track("+9V", "F.Cu", (132.701, 103.7), (132.701, 104.3)), True),
                ("pad margin 0.4 + 0.05, 0.451 beside", track("+9V", "F.Cu", (135.301, 103.7), (135.301, 104.3)), False)):
            cases.append(Case(name, "", [], [], candidate, named, by="candidate"))
        cases += arc_clearance_cases()                    # at an arc a track at exactly 0.05 mm IS under the opening
        self.compare(self.judge("clearance", cases, 0.05, MAIN_EDITS[:1]), cases)

    def test_kicad_applies_the_clearance_only_where_its_search_reaches(self):
        """The same ladder and the same clearance of 0.05 mm on the board WITHOUT a pad margin: KiCad 9.0.6 names
        nothing (its search for copper beside an opening reaches twice the largest pad margin plus the minimum
        web - nothing here), the exact check names the two tracks nearer than 0.05 mm: the safe side, by at most
        the clearance."""
        cases = ladder([0.040, 0.049, 0.050, 0.051, 0.060], [False, False, False, False, False])
        for case, own in zip(cases, [True, True, False, False, False]):
            case.exact = own
        self.compare(self.judge("reach", cases, 0.05), cases)

    def test_without_a_project_file_the_clearance_is_zero(self):
        """The synthetic rows of the benchmark have no .kicad_pro: KiCad then judges with a clearance of 0."""
        cases = ladder([0.001, 0.004, 0.006, 0.010], [False, False, False, False])
        self.compare(self.judge("default", cases, None), cases)


# ============================================================================ CHECKER-V2's 140 cases on the row board
STICKHUB_NET = "+5V"
STICKHUB_SPOTS = ((0.0, 0.0), (-0.25, -0.25), (0.25, -0.25), (-0.25, 0.25), (0.25, 0.25))
MASK_DRAWINGS = ("line", "rect", "circle", "arc", "poly", "curve", "bezier", "text", "text_box")
# KiCad 9.0.6's word for each of the 28 drawings at the five places ("T": a solder_mask_bridge) AS CHECKER-V2
# MEASURED THEM (its job B-322_b322_stick1_20261202-195511, results/verify/B-322.md: 100 runs of KiCad, ONE
# candidate on the board for each drawing of B.Mask); test_kicads_words_measured_again measures them again
STICKHUB_KICAD: Dict[str, str] = {
    "a13e6031-17a5-4097-a29c-84868a3d7d2a": "TFFFF",     # circle of LOGO2 on B.Mask
    "0df6cec7-7682-4c7d-8408-b5ac96268aba": "FFFFF",     # circle of LOGO2 on B.Mask
    "aae2d7e9-ea6c-4ad9-8938-18c4ca0d4462": "TTTTT",     # poly of LOGO2 on B.Mask
    "609482d6-ba40-4fa0-bc05-6490912c57ef": "TTFTF",     # circle of LOGO1 on B.Mask
    "d15139aa-de6b-4b31-bebd-5d252bfa950b": "TTTTT",     # text of LOGO1 on B.Mask
    "faf21526-4646-47ab-bf91-69d4c2de4955": "TTTTT",     # line of LOGO3 on B.Mask
    "77309f48-286b-4fc5-b854-c4f1f158acfb": "TTTTT",     # line of LOGO3 on B.Mask
    "3c18bcd8-324f-4269-a44c-f6a133c257fa": "TTTTT",     # line of LOGO3 on B.Mask
    "b50c8723-774e-4793-b8d8-954689182d08": "TTTTT",     # line of LOGO3 on B.Mask
    "d487f9d9-8103-4566-896b-55b051dd89ae": "TTTTT",     # line of LOGO3 on B.Mask
    "e221e277-5e78-4b8a-9020-477525996f7c": "TTTTT",     # arc of LOGO3 on B.Mask
    "38da273b-5094-4ae6-9229-fa20f9620727": "TTTTT",     # arc of LOGO3 on B.Mask
    "99e5b23e-7e6d-4047-a4b4-0d5f58475813": "TTTTT",     # circle of LOGO3 on B.Mask
    "d0167403-ef1d-40f3-92e2-0a24de7eeb28": "TTTTT",     # line of LOGO4 on B.Mask
    "fed62fcb-2ca0-49ce-8ef6-4e226b9c1295": "TTTTT",     # arc of LOGO4 on B.Mask
    "8dc11238-9309-415f-a397-b2b727241923": "TTTTT",     # arc of LOGO4 on B.Mask
    "1c8bdf54-30fb-4f6e-b3c8-106647d05dcf": "FTTTT",     # circle of LOGO4 on B.Mask
    "66d4e416-1b3a-47ed-b0b4-837121bfb733": "TTTTT",     # poly of LOGO4 on B.Mask
    "a621ea5f-423e-4420-9cb1-c101b601e5a6": "TTTTT",     # poly of LOGO4 on B.Mask
    "0a96d217-13e3-4a93-a260-3a3422679755": "TTTTT",     # poly of board on F.Mask
    "0bca41c8-eaa4-471e-9526-3d688cfba5d7": "TTTTT",     # poly of board on F.Mask
    "41448434-8dbb-4c61-bc4a-400ea7760727": "TTTTT",     # poly of board on F.Mask
    "45fd6ace-8f85-4bd3-9aa3-34f80a3dd336": "TTTTT",     # poly of board on F.Mask
    "b7429e6b-b0de-4e3a-a654-cbc18fd32ef2": "TTTTT",     # poly of board on F.Mask
    "dcceb8bc-23c6-4d1e-906a-08ab3dec3ded": "TTTTT",     # poly of board on F.Mask
    "eeacb45b-1bb4-4e8e-99a7-0409fa4747f2": "TTTTT",     # poly of board on F.Mask
    "fb1ad2c9-803e-4059-8005-8747a982c64a": "TTTTT",     # poly of board on F.Mask
    "febd166f-f7a6-4888-9b94-0834c2867ba0": "TTTTT",     # poly of board on F.Mask
}
# the places where the check names a bridge and KiCad does not: "uuid of the drawing/place" -> the kind
STICKHUB_BEYOND: Dict[str, str] = {
    "a13e6031-17a5-4097-a29c-84868a3d7d2a/1": CIRCLE_STROKE,     # circle of LOGO2 on B.Mask
    "a13e6031-17a5-4097-a29c-84868a3d7d2a/2": CIRCLE_STROKE,     # circle of LOGO2 on B.Mask
    "a13e6031-17a5-4097-a29c-84868a3d7d2a/3": CIRCLE_STROKE,     # circle of LOGO2 on B.Mask
    "a13e6031-17a5-4097-a29c-84868a3d7d2a/4": CIRCLE_STROKE,     # circle of LOGO2 on B.Mask
    "609482d6-ba40-4fa0-bc05-6490912c57ef/2": CIRCLE_STROKE,     # circle of LOGO1 on B.Mask
    "609482d6-ba40-4fa0-bc05-6490912c57ef/4": CIRCLE_STROKE,     # circle of LOGO1 on B.Mask
}


def stickhub_drawings(board) -> List[dict]:
    """The drawings on F.Mask / B.Mask of a board as CHECKER-V2 read them (results/verify/scripts/v2_b322_light.py,
    `mask_drawings`): [{"uuid", "kind", "layer", "owner", "points"}] - `points` are the points a drawing is made
    from, in board coordinates (a circle: the two corners of the box of its drawn line; a text: its anchor; a
    footprint's drawing: turned and shifted with the footprint, whole nanometres). A footprint that allows bridges
    is left out, and so is a drawing without a point."""
    found: List[dict] = []

    def layers(node) -> List[str]:
        names: List[str] = []
        for key in ("layer", "layers"):
            child = node.child(key)
            if child is not None:
                names.extend(str(value) for value in child.values())
        spelt = []
        for name in names:
            if name.startswith("*."):
                spelt.extend((f"F.{name[2:]}", f"B.{name[2:]}"))
            elif name.startswith("F&B."):
                spelt.extend((f"F.{name[4:]}", f"B.{name[4:]}"))
            else:
                spelt.append(name)
        return spelt

    def points(node, kind: str, where) -> List[tuple]:
        raw = []
        for key in ("start", "end", "mid", "center", "at"):
            values = node.floats(key)
            if len(values) >= 2:
                raw.append((values[0], values[1]))
        pts = node.child("pts")
        if pts is not None:
            raw.extend((xy.floats()[0], xy.floats()[1]) for xy in pts.children("xy") if len(xy.floats()) >= 2)
        if kind == "circle":
            centre, edge = node.floats("center"), node.floats("end")
            if len(centre) >= 2 and len(edge) >= 2:
                radius = math.hypot(edge[0] - centre[0], edge[1] - centre[1])
                raw = [(centre[0] - radius, centre[1] - radius), (centre[0] + radius, centre[1] + radius)]
        if where is None:
            return raw
        return [placed(x, y, where[0], where[1], where[2]) for x, y in raw]

    def take(node, kind: str, owner: str, where) -> None:
        name = node.value("uuid") or node.value("tstamp")
        for layer in layers(node):
            if layer in ("F.Mask", "B.Mask"):
                found.append({"kind": kind, "layer": layer, "owner": owner, "uuid": str(name) if name else None,
                              "points": points(node, kind, where)})

    for node in board.root.children():
        head = node.head
        if head.startswith("gr_") and head[3:] in MASK_DRAWINGS:
            take(node, head[3:], "board", None)
        elif head == "footprint":
            attr = node.child("attr")
            if attr is not None and "allow_soldermask_bridges" in attr.values():
                continue
            at = node.floats("at")
            where = (at[0], at[1], at[2] if len(at) > 2 else 0.0) if len(at) >= 2 else (0.0, 0.0, 0.0)
            ref = next((entry.values()[1] for entry in node.children("property")
                        if len(entry.values()) > 1 and entry.values()[0] == "Reference"), "?")
            for entry in node.children():
                kind = entry.head
                if kind.startswith("fp_") and kind[3:] in MASK_DRAWINGS:
                    take(entry, kind[3:], ref, where)
                elif kind == "property":
                    hide = entry.child("hide")
                    if hide is None or (hide.values()[0] if hide.values() else "yes") != "yes":
                        take(entry, "text", ref, where)
    return [line for line in found if line["points"]]


def stickhub_candidate(drawing: dict, spot: tuple) -> dict:
    """The track of +5V, 0.3 x 0.15 mm, at one place of a drawing: the middle of the box of its points, moved by
    `spot` times the size of that box."""
    xs, ys = [p[0] for p in drawing["points"]], [p[1] for p in drawing["points"]]
    cx = (max(xs) + min(xs)) / 2.0 + spot[0] * (max(xs) - min(xs))
    cy = (max(ys) + min(ys)) / 2.0 + spot[1] * (max(ys) - min(ys))
    return n_track(STICKHUB_NET, "F.Cu" if drawing["layer"] == "F.Mask" else "B.Cu", (cx - 0.15, cy), (cx + 0.15, cy), 0.15)


class Stickhub(SwitchOn):
    """CHECKER-V2's measure of the check on the row board (its job B-322_b322_stick1 of 2026-12-02): stickhub's row
    input, and at each of the 28 drawings on its mask layers five places - the middle of the box of its points and
    the four quarter points - with a track of +5V, 0.3 x 0.15 mm, on the copper layer of that side: 140 cases. The
    nine squares of F.Mask stand far apart and are asked together (a finding belongs to a square by its uuid); the
    19 drawings of B.Mask lie within 3 mm of each other, so each of their 95 cases is a board of its own with that
    ONE track on it (a finding: any solder_mask_bridge on that board)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        shutil.copytree(STICKHUB, cls.work / "row")
        cls.board_path = sorted((cls.work / "row").glob("*.kicad_pcb"))[0]
        cls.project = Project.open(cls.board_path)
        board = cls.project.board()
        cls.exact = Exact(board, cls.project.rules())
        cls.drawings = stickhub_drawings(board)

    def own(self, drawing: dict, candidate: dict) -> bool:
        problems = [problem for problem in self.exact.check([candidate]) if problem["type"] == BRIDGE]
        if drawing["layer"] == "B.Mask":
            return bool(problems)
        return any(str(problem["other_uuid"]) == drawing["uuid"] for problem in problems)

    def own_words(self) -> Dict[str, str]:
        return {line["uuid"]: "".join("T" if self.own(line, stickhub_candidate(line, spot)) else "F" for spot in STICKHUB_SPOTS)
                for line in self.drawings}

    def test_the_drawings_are_the_28_the_check_reads(self):
        kinds = Counter(f"{line['layer']} {line['kind']}" for line in self.drawings)
        self.assertEqual(dict(kinds), {"F.Mask poly": 9, "B.Mask circle": 5, "B.Mask line": 6, "B.Mask arc": 4,
                                       "B.Mask poly": 3, "B.Mask text": 1})
        masks = self.exact._masks
        read = {drawn for number in masks.sides for _area, _label, drawn in masks.openings[number]}
        self.assertEqual(read, {line["uuid"] for line in self.drawings})

    def test_the_check_against_kicads_words_as_they_were_measured(self):
        """No KiCad here: the check's word for each of the 140 cases against KiCad's word as it was measured -
        nothing KiCad names is missed, and what the check names beyond KiCad is STICKHUB_BEYOND, each with its kind."""
        self.assertEqual(sorted(STICKHUB_KICAD), sorted(line["uuid"] for line in self.drawings), "KiCad's words: 28 drawings")
        missed, beyond = [], []
        for uuid_, words in self.own_words().items():
            for place, word in enumerate(words):
                theirs = STICKHUB_KICAD[uuid_][place]
                if word != theirs:
                    (missed if theirs == "T" else beyond).append(f"{uuid_}/{place}")
        self.assertEqual(missed, [], "KiCad names it, the check does not")
        self.assertEqual(sorted(beyond), sorted(STICKHUB_BEYOND), "the check names it, KiCad does not")

    @unittest.skipUnless(os.environ.get("PCBX_MASK_STICKHUB") == "1", "101 runs of KiCad: set PCBX_MASK_STICKHUB=1")
    def test_kicads_words_measured_again(self):
        """KiCad fills and judges the row's input with nothing added (no bridge), five boards with the nine tracks of
        the front, and 95 boards with one track of the back each. With PCBX_MASK_RECORD=<file> what was measured is
        written there (KiCad's words, the check's words) before it is compared."""
        from pcbx.checker import drc

        def bridges(label: str, candidates: List[dict]) -> List[set]:
            copy = Board.load(self.board_path)
            for c in candidates:
                copy.add_track(c["net"], c["layer"], c["start"], c["end"], c["width"])
            stage = self.work / "runs" / label
            stage.mkdir(parents=True)
            kicad.copy_project_context(self.board_path.parent, stage, self.board_path.stem, with_schematic=False)
            result = drc.run(copy.save(stage / self.board_path.name), parity=False, refill=True, work_dir=stage / "judge")
            found = [{item.get("uuid") for item in violation.get("items", [])}
                     for violation in drc.load_report(result).get("violations", [])
                     if violation.get("type") == BRIDGE and not violation.get("excluded")]
            shutil.rmtree(stage, ignore_errors=True)
            return found

        self.assertEqual(bridges("plain", []), [], "the row's input has no bridge of its own")
        words = {line["uuid"]: ["?"] * len(STICKHUB_SPOTS) for line in self.drawings}
        front = [line for line in self.drawings if line["layer"] == "F.Mask"]
        for place, spot in enumerate(STICKHUB_SPOTS):
            named = bridges(f"front_{place}", [stickhub_candidate(line, spot) for line in front])
            for line in front:
                words[line["uuid"]][place] = "T" if any(line["uuid"] in uuids for uuids in named) else "F"
        for line in self.drawings:
            if line["layer"] == "B.Mask":
                for place, spot in enumerate(STICKHUB_SPOTS):
                    named = bridges(f"back_{line['uuid'][:8]}_{place}", [stickhub_candidate(line, spot)])
                    words[line["uuid"]][place] = "T" if named else "F"
        measured = {key: "".join(value) for key, value in words.items()}
        record = os.environ.get("PCBX_MASK_RECORD")
        if record:
            Path(record).write_text(json.dumps(
                {"kicad": measured, "check": self.own_words(),
                 "drawings": [{key: line[key] for key in ("uuid", "kind", "layer", "owner")} for line in self.drawings]},
                indent=1), encoding="utf-8")
        self.assertEqual(measured, STICKHUB_KICAD)


if __name__ == "__main__":
    unittest.main()
