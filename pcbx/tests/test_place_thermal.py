"""
The spokes of thermal reliefs in the placement model (pcbx/place/thermal.py, legal kind "thermal") - task B-506;
B-506R (the pieces of fill, behind a switch); B-500R (the exact count for the question without room).

  * a pad that a pour joins by a thermal relief has four spokes; the model says of each whether it is CLEAR, BLOCKED
    or UNSURE, from distances alone (no fill): the part's own neighbour pad blocks one, a pad of another net that
    stands inside the pour's clearance of a spoke's end point blocks it, one that only reaches into the spoke's
    corridor makes it unsure;
  * a place is refused (kind "thermal") when it makes a pad MAY STARVE - fewer sure spokes than the project asks
    for, and at least one that may be there - that could not without it: a pad of the part itself (against the
    part alone), or a pad of a neighbour (against the board without the part). KiCad's `starved_thermal` is claimed
    where no spoke of the pad is unsure;
  * a pad that a rule distance of the placement ties to a pad of its own net (a capacitor's supply pad at its pin)
    is joined by a track of its own: it is not judged (the block loop says which pads; CASE-054 needs it);
  * nothing is asked where the project does not count the finding as an error, asks for one spoke only, or has no
    zone that joins pads by thermal reliefs;
  * the zone's area: its first ring WITHOUT the others (cut-outs), less the zones that take copper from it;
  * KiCad's own rule for two spokes that hold each other's end point, to the nanometre (two pads at one place);
  * B-500R, THE EXACT COUNT for the place where a part STANDS, asked without room (`margin` 0): where the distances
    would refuse it for an UNSURE spoke - or for a pad that copper of its own net touches - it is counted as KiCad's
    fill cuts the pour round
    that pad (the spoke tested at its FAR END) and is refused only if that count starves the pad, as it is or within
    0.01 mm: a spoke a track narrows on one side is a spoke, a spoke whose test point a clearance covers is none, a
    zone of a higher priority that joins the pad solid leaves the slivers KiCad counts, a track from the pad into the
    pour is a spoke more, a spoke into pour that joins nothing but one item is left out where the pad has another
    (and counted where it has none), the spokes of a through-hole pad are parted at its drilled hole; a border case
    stays refused; a caller that wants room is answered as before, and so is every place where the part does not
    stand, alone or in a field; a refusal for certain is asked only where copper of the net touches the pad, a tied
    pad never;
  * B-500R, each of the nine positions of the designers' ROUTED boards that the distances refused and KiCad's fill
    does not starve (esc_rev1 C16, C2, D17, C26, C33, C36, C37, C5; multichannel_mixer C2) is legal - of the 24
    positions the distances refuse on esc_rev1's routed board ONE stays: U3, KiCad's own finding;
  * B-336, KICAD'S ORDER FOR A PAD IN AN ISLAND: the tracks from the pad into the fill (its manual spokes) are added to
    the counted spokes FIRST, and the spokes into a piece of fill that joins nothing but the pad count only when that
    sum is nothing - a pad whose every spoke leads into such a piece is content without a track (KiCad counts the
    island spokes), NAMED with one track into the fill (ONE spoke for KiCad) and content with two; a track that ends
    on the middle of a SURFACE pad touches the piece under the pad, which then joins two items and is no island;
  * B-336, KICAD'S PRUNE: every piece of the deflated fill that is smaller than the zone's minimum width in both
    directions is deleted - a pocket of pour 0.4 mm square has no copper (a track that ends in it is no spoke), one of
    0.6 mm has; and where the prune hangs on a hair - a spoke exactly as wide as the zone's minimum width - the count
    says so ("sure": False) and no refusal is lifted on it; a border case is refused without a claim; beside a text on
    a copper layer no exact count is made;
  * B-336, THE COUNT DOES NOT GUESS WHAT KICAD'S FILLER KEEPS: a track on the back from a drilled pad whose far end
    lies over a piece of the front's pour that joins nothing is no spoke (KiCad's filler takes that piece out); over a
    piece that only a track without a pad joins it may be one or not - the count is then the one KiCad would name the
    pad for, it says "sure": False, and the place stays refused without a claim;
  * B-336, a zone KiCad fills with a HATCH has no exact count (every pour is cut here as a solid one): the refusal of
    the distances stays, and where the place of a part is asked exactly nothing is claimed;
  * B-338 (D-355), A PAD THE FILL GIVES NO SPOKE IS NOT NAMED, WHATEVER ITS TRACKS: KiCad passes such a pad over before
    it looks at the tracks ('not connected at all'). So a pad with ONE spoke exactly as wide as the zone's minimum
    width - a stub KiCad's prune keeps or drops - and one track into the fill is content either way (two spokes, or
    none of the fill): the count is sure of that verdict and the refusal is lifted; without the track the stub alone is
    one spoke; and where the project asks for THREE the two branches give two verdicts - not sure, refused, nothing
    claimed.

With KiCad (not in quick mode; every fill by pcbx.place.placer.filled_copy - a file with the project's name, loaded
afresh, so that KiCad fills under the PROJECT's rules and sees the pads where they stand):
  * the same board, filled: KiCad's fill has exactly the spokes the model is sure of, and KiCad's DRC names the pad
    the model refuses the place for - and names none 1 mm further;
  * THE 18 HUMAN LAYOUTS WITHOUT THEIR TRACKS (the inputs of the route rows, every zone of the designer kept), filled
    by KiCad: every pad KiCad's DRC names (32 of 32) and every pad KiCad's fill starves (33 of 33, counted on the
    fill) may starve by the model, KiCad never counts fewer spokes than
    the sure ones, 43 of the 586 pads KiCad is content with may starve by the model (the price of cutting no
    polygon); of 821 positions of movable parts the kind refuses 65, 42 of them for a pad KiCad's DRC names; where
    the model claims the finding (27) KiCad names the pad every time;
  * a placement of esc_rev1.place by the block loop (no router) starves no pad that the input does not starve
    (KiCad's fill of the placed board: TP13.1 alone; without this kind: 7 pads);
  * B-339: two rule areas without a pour - or two cut-outs of the pour itself - that take the FLANKS of a pad's only
    spoke and leave its middle - cut to the zone's minimum width KiCad lays the middle (one spoke: a starved relief),
    cut 0.01 mm narrower it lays nothing; the count of distances no longer calls such a spoke blocked without a look at
    its middle (TestBetweenTwoRuleAreas; the scenes as KiCad fills them: TestAgainstKiCadsFill);
  * B-500R: the scenes of the exact count and the designers' two routed boards as KiCad fills them - the exact count
    is KiCad's own number of pieces on every pad (72 + 42), and KiCad's DRC names a pad where that count starves it
    (`starved_pads` reads KiCad's through-hole pads too: 'PTH pad 1 [GND] of J1' beside 'Pad 2 [GND] of C16 on F.Cu').
"""
import json
import os
import shutil
import types
import unittest
import uuid
from unittest import mock
from collections import Counter
from pathlib import Path
from typing import Optional

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.ops import linemerge

from pcbx import geom, improve, kicad
from pcbx.board import Board
from pcbx.place import legal, thermal
from pcbx.place.model import Model
from pcbx.place.placer import filled_copy
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_small.kicad_pcb"
OUT = ROOT / "pcbx" / "_runs" / "c" / "thermal_test"
QUICK = os.environ.get("PCBX_QUICK") == "1"
POUR = [(100.6, 100.6), (139.4, 100.6), (139.4, 129.4), (100.6, 129.4)]
C1_AT = (120.0, 106.5)                      # an empty stretch of the fixture: C1's GND pad is its pad 2, to the right
# the switch of B-506R (`thermal.PIECES`, pcbx.improve): on for a test - and off whatever knowledge/improvements.yaml keeps
NOTHING_KEPT = OUT / "nothing_kept.yaml"
ON = {"PCBX_TRY": getattr(thermal, "PIECES", "L-738")}       # (a thermal.py from before B-506R has no switch: the tests fail there)
OFF = {"PCBX_TRY": "", "PCBX_IMPROVEMENTS_FILE": str(NOTHING_KEPT)}


def fresh(name: str) -> Path:
    folder = OUT / f"{name}_{uuid.uuid4().hex[:6]}"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    if not NOTHING_KEPT.is_file():
        NOTHING_KEPT.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
    return folder


def with_pour(folder: Path, connect: str = "", clearance: float = 0.3, edit=None, net: str = "GND", gap: float = 0.5,
              spoke: float = 0.5) -> Project:
    """A copy of the fixture project with a pour of `net` over the whole front (thermal reliefs: gap 0.5 mm - or `gap` -,
    spokes 0.5 mm - or `spoke` -, minimum width 0.25 mm). `edit(board)`: more changes before the copy is saved."""
    source = Project.open(FIXTURE)
    board = Board.load(FIXTURE)
    board.add_zone(net, ["F.Cu"], POUR, clearance=clearance, min_thickness=0.25, connect_pads=connect,
                   thermal_gap=gap, thermal_bridge_width=spoke)
    if edit is not None:
        edit(board)
    kicad.copy_project_context(source.dir, folder, source.name)      # the project files beside the new board
    return Project.open(board.save(Path(folder) / FIXTURE.name))


def model_of(project: Project, **changes) -> Model:
    severities = dict(project.pro.severities if project.pro is not None else {})
    severities.update(changes.pop("severities", {}))
    # a board of its own for every model: Project.board() keeps one, and a test moves parts in it
    return Model(project.board(reload=True), rules=project.rules(), severities=severities, **changes)


def pad_of(model: Model, ref: str, number: str, rot: float = 0.0, side: str = "F"):
    return next(pad for pad in model.shape(ref, rot, side).pads if pad.number == number)


def beside(model: Model, ref: str, number: str, edge: str, at: float, across: float, rot: float = 0.0):
    """The place of `ref` at which its pad `number` has its `edge` ('left' | 'top') at `at` and its centre at
    `across` on the other axis."""
    pad = pad_of(model, ref, number, rot)
    x0, y0, x1, y1 = pad.bounds
    if edge == "left":
        return at - x0, across - (y0 + y1) / 2.0
    return across - (x0 + x1) / 2.0, at - y0


def spokes(model: Model, name: str) -> dict:
    return next(entry for entry in model.thermal.survey() if entry["pad"] == name)


def left_pad(model: Model, ref: str) -> str:
    """The number of the pad of `ref` that is the left one with the part on the front, not turned."""
    return min(model.shape(ref, 0.0, "F").pads, key=lambda pad: pad.pos[0]).number


def starving_scene(model: Model):
    """C1 in the empty stretch; the resistor R1 (brought to the front; neither of its nets is GND) stands with its
    left pad in the end point of the spoke that leaves C1.2 to the right.
    -> (the right edge of C1.2, its lower edge, its centre)"""
    model.move("C1", *C1_AT, 0.0, "F", check=False)
    pad = pad_of(model, "C1", "2")
    right = C1_AT[0] + pad.bounds[2]
    below = C1_AT[1] + pad.bounds[3]
    centre = (C1_AT[0] + pad.pos[0], C1_AT[1] + pad.pos[1])
    x, y = beside(model, "R1", left_pad(model, "R1"), "left", right + 0.5, centre[1])
    model.move("R1", x, y, 0.0, "F", check=False)
    return right, below, centre


def joined_scene(model: Model, to_the_right: bool = True):
    """B-506R, the pads of public_devobordo's C4.2 and C12.2 as K-501 placed them (a pour with a gap of 0.3 mm): C1
    stands upright in the empty stretch with its GND pad (2) at C1_AT and its other pad below it; the GND pad of C2
    stands 0.22 mm to the left of it and 0.97 mm above (0.38 mm between the two pads) - the spoke that leaves it
    downwards fills the corner between C1.2's spokes to the top and to the left. `to_the_right`: a pad of another net stands
    in the end of C1.2's spoke to the right (devobordo: C11.1), so that the top and the left one are all it has - here
    the left pad of the resistor R1, brought to the front (neither of its nets is GND)."""
    upright = next(angle for angle in (90.0, 270.0)
                   if pad_of(model, "C1", "1", angle).pos[1] > pad_of(model, "C1", "2", angle).pos[1])
    own = pad_of(model, "C1", "2", upright)
    model.move("C1", C1_AT[0] - own.pos[0], C1_AT[1] - own.pos[1], upright, "F", check=False)
    other = pad_of(model, "C2", "2")
    model.move("C2", C1_AT[0] - 0.22 - other.pos[0], C1_AT[1] - 0.97 - other.pos[1], 0.0, "F", check=False)
    if to_the_right:
        x, y = beside(model, "R1", left_pad(model, "R1"), "left", C1_AT[0] + 0.31 + 0.3 + 0.08, C1_AT[1] + 0.33)
        model.move("R1", x, y, 0.0, "F", check=False)


def narrowed_scene(model: Model):
    """B-500R, the shape of esc_rev1's C16.2, C26.2, C36.2 and C37.2 on the designer's routed board: `starving_scene`
    (R1's left pad in the end of the spoke that leaves C1.2 to the right) and a track of another net that runs upwards
    beside the spoke to the top - its clearance takes 0.04 mm off ONE side of that spoke, beyond the pad's grown
    outline. The count of distances: one spoke sure (down), one unsure (up). KiCad's fill has both.  -> the track"""
    _right, _below, centre = starving_scene(model)
    top = C1_AT[1] + pad_of(model, "C1", "2").bounds[1]
    limit = model.thermal.layers[0].limit(model, "+3V3", "Track")
    x = centre[0] - 0.25 + 0.04 - limit - 0.1                 # the spoke is 0.5 mm wide, the track 0.2
    return model.board.add_track("+3V3", "F.Cu", (x, top - 0.59), (x, top - 3.0), 0.2)


def covered_scene(model: Model):
    """B-500R, the shape of esc_rev1's C5.2 towards Q3.1: C1 in the empty stretch; R1's left pad in front of the spoke
    that leaves C1.2 to the right, 0.02 mm nearer than gap + clearance - the end point this module counts with lies
    0.02 mm inside the pad's clearance (unsure: within the band), the point KiCad tests 0.15 mm (no spoke); and a
    track through the end of the spoke downwards. One spoke is sure (up), one unsure: KiCad's fill has ONE."""
    model.move("C1", *C1_AT, 0.0, "F", check=False)
    pad = pad_of(model, "C1", "2")
    right, below = C1_AT[0] + pad.bounds[2], C1_AT[1] + pad.bounds[3]
    centre = (C1_AT[0] + pad.pos[0], C1_AT[1] + pad.pos[1])
    number = left_pad(model, "R1")
    limit = model.thermal.layers[0].limit(model, pad_of(model, "R1", number).net)
    x, y = beside(model, "R1", number, "left", right + 0.5 + limit - 0.02, centre[1])
    model.move("R1", x, y, 0.0, "F", check=False)
    model.board.add_track("+3V3", "F.Cu", (centre[0] - 2.0, below + 0.5), (centre[0] + 2.0, below + 0.5), 0.2)


def island_scene(model: Model, kind: str, manual: int = 0, blocked: bool = False) -> str:
    """B-500R, a piece of pour that joins nothing but one pad (public_rp2040_minimal U3.1, U3.10 and U3.43 as K-501
    placed them; automation J11.1, C16.2 and U7.5 as it routed them; multichannel_mixer C2.2 on the designer's board).
    'all':  C1 in the empty stretch and a closed ring of track of another net, 5 mm square, round its GND pad - the
            pour inside it joins nothing but C1.2, and all three spokes (up, down, right) lead into it: KiCad counts
            the three ('actual 3') and names no pad.
    'last': the same, and inside the ring a track through the end of the spoke upwards and one through the end of the
            spoke downwards: ONE spoke is left, into pour that joins nothing else - KiCad counts it and names the pad
            ('actual 1'; public_rp2040_minimal C5.1 and U3.10).
    'one':  the through-hole pad J1.1 where the fixture has it (the spokes of a SURFACE pad are one piece of copper
            under the pad; those of a through-hole pad are parted at its drilled hole). A track through the end of its
            spoke upwards, on to the right, down, and back BELOW the spoke to the right: that spoke leads into a pocket
            of pour 3.7 mm long that joins nothing but the pad (it ends beyond the first window of the exact count),
            the spoke to the left into the open pour: KiCad counts ONE and leaves one out ('1 spokes connected to
            isolated island') - it names the pad.
    'ring' (B-336): the through-hole pad J1.1 where the fixture has it, and a closed ring of +3V3 track round J1 on
            the front - the pour inside joins nothing but J1.1, and its three spokes (up, left, right) lead into it.
            `manual` GND tracks run on the BACK from the pad's middle to places that lie, seen from above, in the open
            pour of the front: KiCad's manual spokes (one end in the pad's grown outline, the other in the zone's fill,
            on whatever layer the track is; the fill ends at the pad's drilled hole, so no track touches the island).
            KiCad adds them to the counted spokes BEFORE it turns to the islands: no track - the three island spokes
            count ('actual 3'); ONE - one spoke, the pad is NAMED ('3 spokes connected to isolated island'); two - two
            spokes, no finding. `blocked`: a +3V3 track through the end of the spoke upwards and of the one to the
            left - ONE spoke of the fill is left, and the count of distances refuses J1 for the unsure one downwards
            (towards J1.2), so the exact count is asked.
    `manual` with 'all': a GND track on the front from the MIDDLE of C1.2 to a place inside the ring - it ends on the
            piece of pour under the pad (KiCad draws the spokes as a cross from the pad's centre): the piece joins
            two items and is no island, its three spokes count (BUILDER-A's second scene, 2026-12-04).
    -> the pad's name"""
    grounds = []
    if kind in ("all", "last"):
        model.move("C1", *C1_AT, 0.0, "F", check=False)
        pad = pad_of(model, "C1", "2")
        centre = (C1_AT[0] + pad.pos[0], C1_AT[1] + pad.pos[1])
        ring = [(centre[0] - 2.5, centre[1] - 2.5), (centre[0] + 2.5, centre[1] - 2.5),
                (centre[0] + 2.5, centre[1] + 2.5), (centre[0] - 2.5, centre[1] + 2.5), (centre[0] - 2.5, centre[1] - 2.5)]
        tracks = list(zip(ring, ring[1:]))
        if kind == "last":
            reach = 0.5 + thermal.MAX_ERROR_MM + 0.125                             # where KiCad tests a spoke
            for y in (C1_AT[1] + pad.bounds[1] - reach, C1_AT[1] + pad.bounds[3] + reach):
                tracks.append(((centre[0] - 0.6, y), (centre[0] + 0.6, y)))
        if manual:
            grounds.append(("F.Cu", centre, (centre[0] + 1.5, centre[1] - 1.5)))
        name = "C1.2"
    elif kind == "ring":
        fp = model.part("J1").fp
        pad = pad_of(model, "J1", "1", float(fp.rot))
        centre = (float(fp.x) + pad.pos[0], float(fp.y) + pad.pos[1])
        ring = [(centre[0] - 2.4, centre[1] - 2.4), (centre[0] + 2.4, centre[1] - 2.4),
                (centre[0] + 2.4, centre[1] + 2.54 + 2.4), (centre[0] - 2.4, centre[1] + 2.54 + 2.4),
                (centre[0] - 2.4, centre[1] - 2.4)]                                # round both pins: J1.2 stands 2.54 mm below
        tracks = list(zip(ring, ring[1:]))
        if blocked:
            reach = 0.5 + thermal.MAX_ERROR_MM + 0.125                             # where KiCad tests a spoke
            up, left = float(fp.y) + pad.bounds[1] - reach, float(fp.x) + pad.bounds[0] - reach
            tracks += [((centre[0] - 0.6, up), (centre[0] + 0.6, up)), ((left, centre[1] - 0.6), (left, centre[1] + 0.6))]
        grounds = [("B.Cu", centre, (centre[0] + 5.0, centre[1] + 1.5 * number)) for number in range(manual)]
        name = "J1.1"
    else:
        fp = model.part("J1").fp
        pad = pad_of(model, "J1", "1", float(fp.rot))
        centre = (float(fp.x) + pad.pos[0], float(fp.y) + pad.pos[1])
        limit = model.thermal.layers[0].limit(model, "+3V3", "Track")
        up = float(fp.y) + pad.bounds[1] - 0.5 - thermal.MAX_ERROR_MM - 0.125      # the point KiCad tests upwards
        below = centre[1] + 0.25 + limit + 0.1 + 0.05                              # 0.05 mm clear of the spoke to the right
        right = float(fp.x) + pad.bounds[2]
        corners = [(centre[0] - 0.5, up), (centre[0] + 5.5, up), (centre[0] + 5.5, below), (right + 0.5 + 0.3, below)]
        tracks = list(zip(corners, corners[1:]))
        name = "J1.1"
    for start, end in tracks:
        model.board.add_track("+3V3", "F.Cu", start, end, 0.2)
    for layer, start, end in grounds:
        model.board.add_track("GND", layer, start, end, 0.2)
    return name


def pocket_scene(model: Model, side: float) -> None:
    """B-336, KiCad's prune (pw_foc_drive C2.2 as K-501 published it): `starving_scene` with C2 below - ONE spoke of
    C1.2 is left (up) -, and a GND track from the pad's middle to a place 2 mm to the right and 2 mm above it, where a
    square of +3V3 track leaves a POCKET of pour `side` mm square round the track's end (the pour keeps 0.3 mm from a
    track of 0.2 mm). The square is OPEN at the corner the GND track comes in by - 0.6 mm of either side are left out
    there: the GND track touches no copper of another net (tracks that touch are given ONE net when KiCad's Python
    loads a board: a closed square that the track crossed came back as GND, with a +3V3 pad tied to it too), and
    between the clearances of the two ends 0.05 mm are left, which no pour passes. The
    pocket joins the track and nothing else. What is left of it after deflating by half the minimum width less
    0.001 mm is `side` - 0.248 mm square, and a little more towards the open corner: with 0.4 that is below the
    zone's 0.25 mm and KiCad DELETES it - the track ends on no fill and is no manual spoke: one spoke, KiCad names the
    pad; with 0.6 the pocket stays, the track is a spoke: two, no finding."""
    _right, below, centre = starving_scene(model)
    x, y = beside(model, "C2", "1", "top", below + 0.68, centre[0])
    model.move("C2", x, y, 0.0, "F", check=False)
    end = (centre[0] + 2.0, centre[1] - 2.0)
    half = side / 2.0 + model.thermal.layers[0].limit(model, "+3V3", "Track") + 0.1
    left, right, top, bottom = end[0] - half, end[0] + half, end[1] - half, end[1] + half
    wall = [(left, bottom - 0.6), (left, top), (right, top), (right, bottom), (left + 0.6, bottom)]
    for start, stop in zip(wall, wall[1:]):
        model.board.add_track("+3V3", "F.Cu", start, stop, 0.2)
    model.board.add_track("GND", "F.Cu", centre, end, 0.2)


def orphan_scene(model: Model, kind: str) -> str:
    """B-336, what KiCad's FILLER keeps (CHECKER-V2's cells c1h_b_orph, c1h_b_bigorph and c1h_b_trkorph): the
    through-hole pad J1.1 where the fixture has it, a +3V3 track through the end of its spoke upwards and of the one to
    the left - ONE spoke of the fill is left, into the open pour, and the count of distances refuses J1 for the unsure
    one downwards -, and a GND track on the BACK from the pad's middle to a place 5 mm to the right. On the front that
    place lies
      'open':   in the open pour - a manual spoke: two spokes, no finding (the count sees a pad of the net on that
                pour, in the wider window round the track's end);
      'small':  in a pocket of pour 1 mm square inside a closed square of +3V3 track - the pocket joins nothing and
                KiCad's filler takes it out: ONE spoke, KiCad names the pad;
      'long':   in such a pocket 1 mm wide and 8 mm long - it goes on beyond the window round the track's end and is
                seen whole in the wider one: the same;
      'track':  in the pocket of 'small' with a short GND track in it that touches no pad - KiCad's filler takes the
                piece out all the same (its copper leads to no pad), but the count cannot SEE where a track leads: it
                names the pad as KiCad does and says that it is not sure.
    -> the pad's name"""
    fp = model.part("J1").fp
    pad = pad_of(model, "J1", "1", float(fp.rot))
    centre = (float(fp.x) + pad.pos[0], float(fp.y) + pad.pos[1])
    reach = 0.5 + thermal.MAX_ERROR_MM + 0.125                                 # where KiCad tests a spoke
    up, left = float(fp.y) + pad.bounds[1] - reach, float(fp.x) + pad.bounds[0] - reach
    tracks = [((centre[0] - 0.6, up), (centre[0] + 0.6, up)), ((left, centre[1] - 0.6), (left, centre[1] + 0.6))]
    end = (centre[0] + 5.0, centre[1])
    if kind != "open":
        half = 0.5 + model.thermal.layers[0].limit(model, "+3V3", "Track") + 0.1   # a pocket 1 mm wide
        tall = half + (3.5 if kind == "long" else 0.0)
        wall = [(end[0] - half, end[1] - tall), (end[0] + half, end[1] - tall), (end[0] + half, end[1] + tall),
                (end[0] - half, end[1] + tall), (end[0] - half, end[1] - tall)]
        tracks += list(zip(wall, wall[1:]))
    for start, stop in tracks:
        model.board.add_track("+3V3", "F.Cu", start, stop, 0.2)
    if kind == "track":
        model.board.add_track("GND", "F.Cu", (end[0] - 0.2, end[1] + 0.25), (end[0] + 0.2, end[1] + 0.25), 0.2)
    model.board.add_track("GND", "B.Cu", centre, end, 0.2)
    return "J1.1"


def spokeless_scene(model: Model) -> str:
    """B-338 (D-355, the first of its three scenes): a thermal pad that the fill reaches with NO spoke, and one track
    from it into the fill - the through-hole pad J1.1 where the fixture has it, a +3V3 track through the end of its
    spoke upwards, of the one to the left and of the one to the right (the fourth, towards J1.2, is not laid; the
    distances are unsure of it), and a GND track on the BACK from the pad's middle to a place 5 mm to the right, under
    the open pour of the front. For KiCad such a pad is 'not connected at all': it is passed over BEFORE its tracks
    are looked at - named at no minimum, and no line of its count when it is asked for 9 (public_rp2040_minimal U3.42
    as K-501 published it, where KiCad's fill drops the pad's one stub).
    -> the pad's name"""
    fp = model.part("J1").fp
    pad = pad_of(model, "J1", "1", float(fp.rot))
    centre = (float(fp.x) + pad.pos[0], float(fp.y) + pad.pos[1])
    reach = 0.5 + thermal.MAX_ERROR_MM + 0.125                                 # where KiCad tests a spoke
    up, left = float(fp.y) + pad.bounds[1] - reach, float(fp.x) + pad.bounds[0] - reach
    right = float(fp.x) + pad.bounds[2] + reach
    for start, stop in (((centre[0] - 0.6, up), (centre[0] + 0.6, up)), ((left, centre[1] - 0.6), (left, centre[1] + 0.6)),
                        ((right, centre[1] - 0.6), (right, centre[1] + 0.6))):
        model.board.add_track("+3V3", "F.Cu", start, stop, 0.2)
    model.board.add_track("GND", "B.Cu", centre, (centre[0] + 5.0, centre[1]), 0.2)
    return "J1.1"


def stub_scene(model: Model, track: bool = True) -> str:
    """B-338 (D-355, its second and third scene), on a pour whose spokes are exactly as wide as the zone's minimum
    width (`with_pour(..., spoke=0.25)`): `starving_scene` with C2 below - ONE spoke of C1.2 is left (up), a sliver
    0.002 mm wide after KiCad's prune, which KiCad KEEPS here (it stays joined to the pour) -, and with `track` a GND
    track from the pad's middle into the open pour above C1.1. With the track KiCad counts two ('actual 2' asked with
    9; no finding at 2); without it one - its finding at 2, 'actual 1'. Where the project asks for THREE the pad with
    the track is named with the stub kept ('actual 2') and would not be with the stub dropped (no spoke of the fill:
    not connected at all) - the count cannot tell which, and says that it is not sure.
    -> the pad's name"""
    _right, below, centre = starving_scene(model)
    x, y = beside(model, "C2", "1", "top", below + 0.68, centre[0])
    model.move("C2", x, y, 0.0, "F", check=False)
    if track:
        top = C1_AT[1] + pad_of(model, "C1", "2").bounds[1]
        model.board.add_track("GND", "F.Cu", centre, (centre[0] - 0.96, top - 1.5), 0.2)
    return "C1.2"


def no_pour(project: Project, boxes) -> Project:
    """B-339: rule areas WITHOUT A POUR on F.Cu - tracks, vias, pads and footprints allowed -, written into the project's
    saved board as KiCad 9 writes them: the model reads them (`Board.keepouts`: the zone's area is less by them) and
    KiCad's fill keeps out of them. `boxes`: (x0, y0, x1, y1) each.  -> the project, opened again"""
    path = Path(project.pcb_path)
    text = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    records = []
    for x0, y0, x1, y1 in boxes:
        records.append(newline.join([
            "\t(zone", "\t\t(net 0)", '\t\t(net_name "")', '\t\t(layer "F.Cu")', f'\t\t(uuid "{uuid.uuid4()}")',
            '\t\t(name "no pour")', "\t\t(hatch edge 0.5)", "\t\t(connect_pads", "\t\t\t(clearance 0)", "\t\t)",
            "\t\t(min_thickness 0.25)", "\t\t(filled_areas_thickness no)", "\t\t(keepout", "\t\t\t(tracks allowed)",
            "\t\t\t(vias allowed)", "\t\t\t(pads allowed)", "\t\t\t(copperpour not_allowed)", "\t\t\t(footprints allowed)",
            "\t\t)", "\t\t(placement", "\t\t\t(enabled no)", '\t\t\t(sheetname "")', "\t\t)", "\t\t(fill",
            "\t\t\t(thermal_gap 0.5)", "\t\t\t(thermal_bridge_width 0.5)", "\t\t)", "\t\t(polygon", "\t\t\t(pts",
            f"\t\t\t\t(xy {x0:.4f} {y0:.4f}) (xy {x1:.4f} {y0:.4f}) (xy {x1:.4f} {y1:.4f}) (xy {x0:.4f} {y1:.4f})",
            "\t\t\t)", "\t\t)", "\t)"]) + newline)
    where = text.rfind("\t(embedded_fonts")
    if where < 0:
        where = text.rstrip().rfind(")")
    path.write_bytes((text[:where] + "".join(records) + text[where:]).encode("utf-8"))
    return Project.open(path)


def cut_outs(project: Project, boxes) -> Project:
    """B-339: the boxes as CUT-OUTS OF THE POUR ITSELF - further polygons in the record of the GND zone of the project's
    saved board, as KiCad stores a zone's cut-outs (the first polygon is the outline: `thermal.zone_area`). Boxes that
    touch are ONE cut-out. `boxes`: (x0, y0, x1, y1) each.  -> the project, opened again"""
    joined = shapely.union_all([shapely.box(*box) for box in boxes])
    path = Path(project.pcb_path)
    text = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    end = text.index(newline + "\t)" + newline, text.index('(net_name "GND")'))       # the end of the pour's record
    added = ""
    for piece in getattr(joined, "geoms", [joined]):
        points = " ".join(f"(xy {x:.4f} {y:.4f})" for x, y in list(piece.exterior.coords)[:-1])
        added += newline.join(["", "\t\t(polygon", "\t\t\t(pts", f"\t\t\t\t{points}", "\t\t\t)", "\t\t)"])
    path.write_bytes((text[:end] + added + text[end:]).encode("utf-8"))
    return Project.open(path)


def between_project(folder: Path, width: Optional[float], minimum: int = 2, cut_out: bool = False) -> Project:
    """B-339 (CHECKER-V2's cells s3_hair_m0, s2_hair_m1 and s1_cut_m1 of its scene at B-336's stamp, drawn here on the
    fixture): a pour with a gap of 0.3 mm, spokes 0.4 mm wide and a minimum width of 0.25 mm, and rule areas WITHOUT A
    POUR round the place C1 has in `between_scene` (C1_AT; its GND pad 0.56 x 0.62 mm): one to the RIGHT of the pad and
    one BELOW it, 0.05 mm from its edges - no spoke that way; to the left stands C1's own other pad -, and above it
    two that leave the spoke UPWARDS a corridor `width` mm wide, from the pad's edge to 0.6 mm beyond it (KiCad's spoke
    ends, and is tested, 0.43 mm beyond the edge): they take the two FLANKS of that spoke and leave its middle.
    0.25: the zone's minimum width - KiCad lays the middle (a sliver 0.002 mm wide is left after its prune) and the pad
    has ONE spoke; 0.24: below the prune - no spoke at all. `width` None: ONE area across the whole spoke instead of
    the two. `minimum`: what the project asks for (`min_resolved_spokes`). `cut_out`: the same boxes as CUT-OUTS OF THE
    POUR ITSELF (`cut_outs`) instead of rule areas - the zone's own edges take the flanks."""
    project = with_pour(folder, gap=0.3, spoke=0.4)
    pad = pad_of(model_of(project), "C1", "2")
    left, top = C1_AT[0] + pad.bounds[0], C1_AT[1] + pad.bounds[1]
    right, below = C1_AT[0] + pad.bounds[2], C1_AT[1] + pad.bounds[3]
    middle = C1_AT[0] + pad.pos[0]
    boxes = [(right + 0.05, top - 2.5, right + 2.5, below + 2.5), (left - 1.5, below + 0.05, right + 2.5, below + 2.5)]
    if width is None:
        boxes.append((left - 0.05, top - 0.6, right + 0.05, top - 0.1))
    else:
        boxes += [(left - 0.05, top - 0.6, middle - width / 2.0, top), (middle + width / 2.0, top - 0.6, right + 0.05, top)]
    project = cut_outs(project, boxes) if cut_out else no_pour(project, boxes)
    return asking_for(project, minimum) if minimum != 2 else project


def between_scene(model: Model, track: bool = False) -> str:
    """B-339, on a board of `between_project`: C1 at C1_AT; with `track` a GND track from the middle of its GND pad into
    the open pour above C1.1 (KiCad's manual spoke: one end in the pad's grown outline, the other in the fill).
    -> the pad's name"""
    model.move("C1", *C1_AT, 0.0, "F", check=False)
    pad = pad_of(model, "C1", "2")
    centre = (C1_AT[0] + pad.pos[0], C1_AT[1] + pad.pos[1])
    if track:
        model.board.add_track("GND", "F.Cu", centre, (centre[0] - 0.96, C1_AT[1] + pad.bounds[1] - 1.5), 0.2)
    return "C1.2"


# B-500R, the shape of esc_rev1's C33.2 and C5.2: a GND zone of a higher priority that joins its pads SOLID and covers
# C1.2 (at C1_AT: its middle 0.48 mm right of the part's) from 0.05 mm right of the pad's middle
SOLID = [(C1_AT[0] + 0.48 + 0.05, C1_AT[1] - 2.0), (C1_AT[0] + 3.5, C1_AT[1] - 2.0),
         (C1_AT[0] + 3.5, C1_AT[1] + 2.0), (C1_AT[0] + 0.48 + 0.05, C1_AT[1] + 2.0)]


def with_a_solid_zone(folder: Path) -> Project:
    return with_pour(folder, edit=lambda board: board.add_zone("GND", ["F.Cu"], SOLID, priority=1, clearance=0.3,
                                                               min_thickness=0.25, connect_pads="yes"))


def solid_scene(model: Model, tracks: int = 0) -> None:
    """C1 at C1_AT on a board of `with_a_solid_zone`; `tracks`: 1 - a track of another net 0.02 mm nearer than gap +
    clearance in front of the spoke upwards (unsure by the distances, no spoke for KiCad); 2 - the same downwards too."""
    model.move("C1", *C1_AT, 0.0, "F", check=False)
    pad = pad_of(model, "C1", "2")
    centre, top, below = C1_AT[0] + pad.pos[0], C1_AT[1] + pad.bounds[1], C1_AT[1] + pad.bounds[3]
    reach = 0.5 + model.thermal.layers[0].limit(model, "+3V3", "Track") - 0.02 + 0.1
    if tracks >= 1:
        model.board.add_track("+3V3", "F.Cu", (centre - 1.0, top - reach), (centre + 1.0, top - reach), 0.2)
    if tracks >= 2:
        model.board.add_track("+3V3", "F.Cu", (centre - 1.0, below + reach), (centre + 1.0, below + reach), 0.2)
def a_pad(shape: str, at, width: float, height: float, angle: float = 0.0):
    """What `thermal.frames_of` asks of a pad: where it stands, its size, its outline."""
    from shapely import affinity
    from shapely.geometry import Point, box
    if shape in ("circle", "oval") and abs(width - height) < 1e-9:
        local = Point(0.0, 0.0).buffer(width / 2.0, 32)
    else:
        radius = 0.25 * min(width, height)                    # a rounded rectangle as the capacitors of the benchmark have it
        local = box(-width / 2.0 + radius, -height / 2.0 + radius, width / 2.0 - radius, height / 2.0 - radius).buffer(radius, 16)
    outline = affinity.translate(affinity.rotate(local, -angle, origin=(0, 0)), at[0], at[1])
    return types.SimpleNamespace(shape=shape, w=width, h=height, angle=angle, pos=tuple(at), fp=types.SimpleNamespace(mirror=False),
                                 local_shape=lambda: local, polygon=lambda layer=None: outline)


def fill_spokes(board: Board, name: str, layer: str = "F.Cu") -> int:
    """The spokes KiCad's fill gave a pad, counted as KiCad's DRC counts them: the pieces of the pad's outline, grown
    by half the thermal gap, that lie in the fill."""
    pad = board.pad(name)
    zone = next(zone for zone in board.copper_zones if zone.net == pad.net and layer in zone.layers)
    ring = pad.polygon(layer).buffer(float(zone.thermal_gap) / 2.0, 16).exterior
    inside = ring.intersection(zone.fill(layer))
    lines = [part for part in getattr(inside, "geoms", [inside])
             if part.geom_type in ("LineString", "LinearRing") and part.length > 1e-4]
    if not lines:
        return 0
    merged = linemerge(lines) if len(lines) > 1 else lines[0]
    return len(list(getattr(merged, "geoms", [merged])))


def pieces_on_the_fill(zone, pad, layer: str, gap: float) -> int:
    """What KiCad's DRC counts for one zone (B-500R): outline by outline of its fill, the stretches of the pad's
    outline grown by half the gap that lie in it."""
    poly = pad.polygon(layer)
    ring = poly.buffer(gap / 2.0, 32).exterior
    pieces = 0
    for points in zone.fill_rings(layer):
        outline = geom.polygon_from_ring(points)
        if outline.is_empty or outline.distance(poly) > gap:
            continue
        inside = ring.intersection(outline)
        lines = [part for part in getattr(inside, "geoms", [inside])
                 if part.geom_type in ("LineString", "LinearRing") and part.length > 1e-4]
        if not lines:
            continue
        merged = linemerge(lines) if len(lines) > 1 else lines[0]
        found = list(getattr(merged, "geoms", [merged]))
        if len(found) == 1 and abs(found[0].length - ring.length) < 1e-6:
            continue                                  # the whole outline in copper: nothing crosses it
        pieces += len(found)
    return pieces


def starved_pads(report: dict) -> set:
    found = set()
    for entry in report.get("violations", []):
        if entry.get("type") != "starved_thermal" or entry.get("severity") != "error":
            continue
        for item in entry.get("items", []):
            text = item.get("description", "")
            # KiCad 9 describes a surface pad as 'Pad 2 [GND] of C16 on F.Cu' and a through-hole pad as
            # 'PTH pad 1 [GND] of J1' (B-500R: until 2026-12-04 only the first form was read here - no through-hole
            # pad KiCad names was seen; on the boards measured that was one pad, automation U7.5 as K-501 published it)
            if text.startswith("PTH pad "):
                found.add(f"{text.split(' of ')[1].split(' on ')[0]}.{text.split()[2]}")
            elif text.startswith("Pad "):
                found.add(f"{text.split(' of ')[1].split(' on ')[0]}.{text.split()[1]}")
    return found


def starved_lines(report: dict) -> dict:
    """{pad: [what KiCad's DRC prints of it]} for its starved thermals (B-336: '(layer F.Cu; zone min spoke count 2;
    actual 1)' or '(layer F.Cu; 3 spokes connected to isolated island)')."""
    found = {}
    for entry in report.get("violations", []):
        if entry.get("type") != "starved_thermal":
            continue
        text = str(entry.get("description", ""))
        for name in starved_pads({"violations": [dict(entry, severity="error")]}):
            found.setdefault(name, []).append(text[text.find("(layer"):])
    return found


def _asks(pro: Path, minimum: int) -> None:
    """A project file that asks for `minimum` spokes (`min_resolved_spokes`) and counts a starved thermal as an error."""
    settings = json.loads(pro.read_text(encoding="utf-8")) if pro.is_file() else {}
    design = settings.setdefault("board", {}).setdefault("design_settings", {})
    design.setdefault("rules", {})["min_resolved_spokes"] = minimum
    design.setdefault("rule_severities", {})["starved_thermal"] = "error"
    pro.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def asking_for(project: Project, minimum: int) -> Project:
    """(B-338) The project again, its file asking for `minimum` spokes: the model and KiCad both read it there."""
    _asks(Path(project.dir) / f"{project.name}.kicad_pro", minimum)
    return Project.open(project.pcb_path)


def asked_with(placed, minimum: int) -> Path:
    """(B-338) A filled board once more, in a copy of its folder whose project asks for `minimum` spokes: asked for 9,
    KiCad's DRC prints its own count of every pad that its fill gives a spoke at all (CHECKER-V2's way)."""
    placed = Path(placed)
    target = placed.parent.with_name(f"{placed.parent.name}_asked_{minimum}")
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(placed.parent, target)
    _asks(target / f"{placed.stem}.kicad_pro", minimum)
    return target / placed.name


class TestSpokes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = fresh("spokes")
        cls.project = with_pour(cls.folder / "pour")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def setUp(self):
        self.model = model_of(self.project)

    def test_the_pour_and_its_pads(self):
        model = self.model
        self.assertIsNotNone(model.thermal)
        self.assertEqual(model.thermal.minimum, 2)
        self.assertEqual([(layer.net, layer.layer, layer.gap, layer.bridge, layer.width_min) for layer in model.thermal.layers],
                         [("GND", "F.Cu", 0.5, 0.5, 0.25)])
        model.move("C1", *C1_AT, 0.0, "F", check=False)
        self.assertTrue(legal.check(model, "C1").ok, legal.check(model, "C1").text())
        found = spokes(model, "C1.2")
        # to the right, down and up the pour is free; to the left stands the capacitor's own other pad
        self.assertEqual((found["spokes"], found["sure"], found["unsure"], found["may_starve"]),
                         (["clear", "blocked", "clear", "clear"], 3, 0, False))
        # the pad of the other net of the same part is no pad of the pour
        self.assertEqual([entry["pad"] for entry in model.thermal.survey() if entry["ref"] == "C1"], ["C1.2"])
        # C2 waits beside the board: the pour does not reach it
        self.assertEqual(spokes(model, "C2.2")["spokes"], ["blocked"] * 4)
        self.assertFalse(spokes(model, "C2.2")["may_starve"], "no spoke at all is no starved relief")

    def test_a_pad_of_another_net_in_the_end_of_a_spoke_blocks_it(self):
        model = self.model
        right, _below, centre = starving_scene(model)
        self.assertEqual(spokes(model, "C1.2")["spokes"], ["blocked", "blocked", "clear", "clear"])
        self.assertFalse(spokes(model, "C1.2")["may_starve"], "two spokes are what the project asks for")
        # the pour keeps its own 0.3 mm, or the clearance of the other net's class when that is more (here 0.4 mm)
        number = left_pad(model, "R1")
        limit = model.thermal.layers[0].limit(model, pad_of(model, "R1", number).net)
        self.assertEqual(limit, 0.4)
        # just beyond that clearance from the end point the pad still reaches into the corridor of the spoke: unsure
        x, y = beside(model, "R1", number, "left", right + 0.5 + limit + 0.05, centre[1])
        model.move("R1", x, y, 0.0, "F", check=False)
        self.assertEqual(spokes(model, "C1.2")["spokes"][0], "unsure")
        # beyond gap + minimum width + clearance + the band the spoke is clear again
        x, y = beside(model, "R1", number, "left", right + 0.5 + 0.25 + limit + 0.05, centre[1])
        model.move("R1", x, y, 0.0, "F", check=False)
        self.assertEqual(spokes(model, "C1.2")["spokes"][0], "clear")

    def test_a_place_that_starves_a_neighbour_is_refused(self):
        model = self.model
        _right, below, centre = starving_scene(model)
        # C2's pad 1 (+3V3) under C1.2: its upper edge 0.68 mm from the pad - legal copper, but in the end of the spoke
        x, y = beside(model, "C2", "1", "top", below + 0.68, centre[0])
        verdict = legal.check(model, "C2", x, y, 0.0, "F")
        self.assertEqual(verdict.kinds(), ["thermal"], verdict.text())
        self.assertEqual(verdict.drc, ["starved_thermal"])
        reason = verdict.blocking[0]
        self.assertEqual((reason.item, reason.other, reason.value, reason.limit), ("pad C1.2", "the pour of GND on F.Cu", 1.0, 2.0))
        self.assertIn("pad C1.2 would keep 1 spoke(s) of its thermal relief", verdict.text())
        # 1 mm further down nothing of C2 reaches the spoke
        self.assertTrue(legal.check(model, "C2", x, y + 1.0, 0.0, "F").ok)
        # many places give the same answers as one
        ys = np.array([y, y + 0.3, y + 0.6, y + 1.0])
        many = legal.check_many(model, "C2", np.full(4, x), ys, 0.0, "F")
        one = [legal.check(model, "C2", x, float(value), 0.0, "F").ok for value in ys]
        self.assertEqual(list(many.ok), one)
        self.assertEqual(many.counts().get("thermal"), one.count(False))
        self.assertFalse(one[0])
        self.assertTrue(one[-1])

    def test_a_place_that_starves_a_pad_of_the_part_itself_is_refused(self):
        model = self.model
        _right, below, centre = starving_scene(model)
        x, y = beside(model, "C2", "1", "top", below + 0.68, centre[0])
        model.move("C2", x, y, 0.0, "F", check=False)
        # C1 is taken off and asked for the place between the two
        model.move("C1", 150.0, 110.0, 0.0, "F", check=False)
        verdict = legal.check(model, "C1", *C1_AT, 0.0, "F")
        self.assertEqual(verdict.kinds(), ["thermal"], verdict.text())
        self.assertEqual((verdict.blocking[0].item, verdict.blocking[0].value), ("pad C1.2", 1.0))
        self.assertEqual(verdict.drc, ["starved_thermal"])
        # turned by 180 degrees its GND pad is on the other side, away from both
        self.assertTrue(legal.check(model, "C1", C1_AT[0] - 1.2, C1_AT[1], 180.0, "F").ok)

    def test_a_spoke_that_is_unsure_claims_no_finding(self):
        model = self.model
        right, below, centre = starving_scene(model)
        x, y = beside(model, "C2", "1", "top", below + 0.68, centre[0])
        model.move("C2", x, y, 0.0, "F", check=False)
        self.assertTrue(spokes(model, "C1.2")["may_starve"])
        # R1 is asked for the place 0.45 mm further from the pad (its net keeps 0.4 mm): it only reaches into the
        # corridor of the spoke
        model.move("R1", 150.0, 115.0, 0.0, "F", check=False)
        x, y = beside(model, "R1", left_pad(model, "R1"), "left", right + 0.5 + 0.45, centre[1])
        verdict = legal.check(model, "R1", x, y, 0.0, "F")
        self.assertEqual(verdict.kinds(), ["thermal"], verdict.text())
        self.assertEqual(verdict.drc, [], "KiCad may be content: nothing is claimed")
        self.assertIn("KiCad may count more: a spoke is unsure", verdict.text())

    def test_a_pad_that_a_rule_distance_ties_to_its_partner_is_not_judged(self):
        # the block loop names the pads a rule distance ties to a pad of their own net (a capacitor's supply pad and
        # the pin it stands at): joined by a track of their own, they are judged neither for the places of their own
        # part nor as a neighbour of another
        model = self.model
        _right, below, centre = starving_scene(model)
        x, y = beside(model, "C2", "1", "top", below + 0.68, centre[0])
        self.assertEqual(legal.check(model, "C2", x, y, 0.0, "F").kinds(), ["thermal"])
        model.thermal.tie({("C1", "2")})
        self.assertTrue(legal.check(model, "C2", x, y, 0.0, "F").ok, "C1.2 is tied: no neighbour is refused for it")
        model.move("C2", x, y, 0.0, "F", check=False)
        found = spokes(model, "C1.2")
        self.assertEqual((found["tied"], found["may_starve"], found["sure"]), (True, True, 1), "the survey still says what it sees")
        model.move("C1", 150.0, 110.0, 0.0, "F", check=False)
        self.assertTrue(legal.check(model, "C1", *C1_AT, 0.0, "F").ok, "nor is its own part refused the place")
        model.thermal.tie(())
        self.assertEqual(legal.check(model, "C1", *C1_AT, 0.0, "F").kinds(), ["thermal"])

    def test_a_pad_that_may_starve_wherever_its_part_stands_closes_no_place(self):
        # a pour of +3V3 that keeps 0.75 mm: the corner pin U1.8 has ONE spoke for certain whatever stands round the IC
        # (away from its neighbour pin; the neighbour's clearance reaches into the two along the pad). The kind does
        # not close every place of the IC for it - no placement decides it.
        folder = fresh("alone")
        try:
            model = model_of(with_pour(folder / "pour", clearance=0.75, net="+3V3"))
            alone = [entry for entry in model.shape("U1").thermal if entry["pad"] == "U1.8"][0]["alone"]
            sure, unsure = int((alone == thermal.CLEAR).sum()), int((alone == thermal.UNSURE).sum())
            self.assertEqual((sure, unsure), (1, 2))
            self.assertTrue(thermal.may_starve(sure, unsure, 2))
            self.assertTrue(spokes(model, "U1.8")["may_starve"])
            self.assertEqual([reason for reason in legal.check(model, "U1").reasons if reason.kind == "thermal"], [])
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_a_pad_that_may_starve_is_not_made_one_that_starves_for_certain(self):
        # the same pour: U1.8 alone has one spoke for certain and two that are unsure - it MAY starve. A place that
        # takes the last unsure spoke away makes it a pad that starves as far as distances can tell: refused, and
        # KiCad's finding is claimed.
        folder = fresh("certain")
        try:
            model = model_of(with_pour(folder / "pour", clearance=0.75, net="+3V3"))
            entry = [entry for entry in model.shape("U1").thermal if entry["pad"] == "U1.8"][0]
            unsure = [index for index in range(4) if entry["alone"][index] == thermal.UNSURE]
            self.assertEqual(len(unsure), 2)
            fp = model.parts["U1"].fp
            centre = pad_of(model, "U1", "8").pos
            ends = []
            for index in unsure:                           # 0.2 mm beyond each end point: clear of the spoke that is sure
                ex, ey = entry["frames"].end[index]
                length = ((ex - centre[0]) ** 2 + (ey - centre[1]) ** 2) ** 0.5
                ends.append((fp.x + ex + 0.2 * (ex - centre[0]) / length, fp.y + ey + 0.2 * (ey - centre[1]) / length))

            def with_pad_on(ref: str, number: str, point):
                pad = pad_of(model, ref, number)
                return point[0] - pad.pos[0], point[1] - pad.pos[1]

            # C2's GND pad in the end point of one unsure spoke (wherever that is: the scene is not asked to be legal)
            model.move("C2", *with_pad_on("C2", "2", ends[1]), 0.0, "F", check=False)
            found = spokes(model, "U1.8")
            self.assertEqual((found["sure"], found["unsure"], found["may_starve"]), (1, 1, True))
            # R1 asked for the place that takes the other one
            number = left_pad(model, "R1")
            verdict = legal.check(model, "R1", *with_pad_on("R1", number, ends[0]), 0.0, "F")
            reasons = [reason for reason in verdict.reasons if reason.kind == "thermal"]
            self.assertEqual([(reason.item, reason.value, reason.drc) for reason in reasons], [("pad U1.8", 1.0, "starved_thermal")])
            # 3 mm away it takes nothing
            x, y = with_pad_on("R1", number, ends[0])
            self.assertEqual([reason for reason in legal.check(model, "R1", x + 3.0 * (1 if ends[0][0] > fp.x else -1), y, 0.0, "F").reasons
                              if reason.kind == "thermal"], [])
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class TestOnePiece(unittest.TestCase):
    """B-506R: KiCad's DRC counts the PIECES of fill on the pad's outline grown by half the gap, not the spokes - and
    the default angle of the spokes is 45 degrees for a pad of the shape circle alone."""

    def test_c4_and_c12_of_public_devobordo(self):
        # K-501's placement of public_devobordo: C4.2 (upright) and C12.2, 0.38 mm apart; the pour's gap 0.3 mm, its
        # spokes 0.5 mm, its minimum width 0.25 mm. KiCad: 'zone min spoke count 2; actual 1' for C4.2
        c4 = thermal.frames_of(a_pad("roundrect", (50.80, 71.02), 0.56, 0.62, 90.0), 0.3, 0.5, 0.25)
        c12 = thermal.frames_of(a_pad("roundrect", (50.58, 70.05), 0.56, 0.62, 0.0), 0.3, 0.5, 0.25)
        up = int(np.argmin(c4.end[:, 1]))                      # the spoke of C4.2 that leaves it to the top, and the one
        left = int(np.argmin(c4.end[:, 0]))                    # to the left
        self.assertEqual([round(float(value), 3) for value in c4.end[up]] + [round(float(value), 3) for value in c4.end[left]],
                         [50.8, 70.439, 50.189, 71.02])
        pair = thermal.PAIRS.index(tuple(sorted((up, left))))
        self.assertAlmostEqual(c4.corner[pair].length, 0.261, places=2)         # the stretch of the grown outline between them
        joined = thermal.joined_by(c4, c12, thermal.TOL_MM)
        self.assertEqual(joined.tolist(), [[where == pair for where in range(4)]])     # C12.2's spoke covers the whole of it
        # the other way round: C4.2's spoke to the top covers the corner between C12.2's spokes downwards and to the right
        # but for 0.014 mm - less than the tolerance, so those two are 'unsure' of being two (KiCad's fill has a slit of
        # 0.01 mm there and counts three spokes for C12.2: the model is sure of two and holds three possible)
        down, right = int(np.argmax(c12.end[:, 1])), int(np.argmax(c12.end[:, 0]))
        back = thermal.joined_by(c12, c4, thermal.TOL_MM)
        self.assertEqual(back.tolist(), [[where == thermal.PAIRS.index(tuple(sorted((down, right)))) for where in range(4)]])
        self.assertFalse(thermal.joined_by(c12, c4, 0.01).any())
        state = np.full((1, 4), thermal.BLOCKED, dtype=np.int8)
        state[0, [up, left]] = thermal.CLEAR                   # as the model has C4.2 on that board: two spokes, both sure
        thermal.join(state, joined)
        sure, unsure = int((state == thermal.CLEAR).sum()), int((state == thermal.UNSURE).sum())
        self.assertEqual((sure, unsure), (1, 1))               # ONE piece for certain - what KiCad's fill has
        self.assertTrue(bool(thermal.may_starve(sure, unsure, 2)))
        # moved 0.5 mm further up the neighbour's spoke no longer reaches the corner; a quarter turn of C12 away neither
        away = thermal.frames_of(a_pad("roundrect", (50.58, 69.55), 0.56, 0.62, 0.0), 0.3, 0.5, 0.25)
        self.assertFalse(thermal.joined_by(c4, away, thermal.TOL_MM).any())
        # many places at once: where C4 stands (the neighbour stands still), and where the neighbour stands
        here = thermal.joined_by(c4, c12, thermal.TOL_MM, np.array([0.0, 0.0, 3.0]), np.array([0.0, 0.5, 0.0]))
        self.assertEqual(here[:, pair].tolist(), [True, False, False])
        there = thermal.joined_by(c4, c12, thermal.TOL_MM, their_dxs=np.array([0.0, 0.0]), their_dys=np.array([0.0, -0.5]))
        self.assertEqual(there[:, pair].tolist(), [True, False])

    def test_spokes_joined_in_a_row_are_one_piece(self):
        clear, unsure, blocked = thermal.CLEAR, thermal.UNSURE, thermal.BLOCKED
        pairs = thermal.PAIRS
        self.assertEqual(pairs, ((0, 2), (0, 3), (1, 2), (1, 3)))
        for codes, joined, wanted in (
                ([clear] * 4, [], [clear] * 4),                                                   # nothing joins: four pieces
                ([clear] * 4, [(0, 2)], [clear, clear, unsure, clear]),                           # two joined: three pieces
                ([clear] * 4, [(0, 2), (0, 3)], [clear, clear, unsure, unsure]),                  # three in a row: two
                ([clear] * 4, [(0, 2), (1, 2)], [clear, unsure, unsure, clear]),                  # ... the other three
                ([clear] * 4, list(pairs), [clear, unsure, unsure, unsure]),                      # all round: one piece
                ([clear, clear, blocked, clear], [(0, 2)], [clear, clear, blocked, clear]),       # a spoke that is not laid joins nothing
                ([clear, clear, unsure, clear], [(0, 2)], [clear, clear, unsure, clear]),         # an unsure one counts as before
                # an UNSURE spoke between two CLEAR ones may be the bridge that makes them one piece: one for certain
                ([clear, clear, unsure, blocked], [(0, 2), (1, 2)], [clear, unsure, unsure, blocked]),
                ([clear, unsure, clear, clear], list(pairs), [clear, unsure, unsure, unsure]),
                ([clear, unsure, unsure, clear], [(0, 2), (1, 2), (1, 3)], [clear, unsure, unsure, unsure]),     # two bridges in a row
                # ... a spoke that is not laid is no bridge, and one link alone leaves the far spoke a piece of its own
                ([clear, clear, blocked, blocked], [(0, 2), (1, 2)], [clear, clear, blocked, blocked]),
                ([clear, clear, unsure, blocked], [(0, 2)], [clear, clear, unsure, blocked])):
            state = np.array([codes, codes], dtype=np.int8)
            flags = np.array([[pair in joined for pair in pairs], [False] * 4], dtype=bool)
            thermal.join(state, flags)
            self.assertEqual(state[0].tolist(), wanted, (codes, joined))
            self.assertEqual(state[1].tolist(), codes, (codes, joined))                 # a place where nothing joins is left alone
            self.assertEqual(int((state[0] != blocked).sum()), int((np.array(codes) != blocked).sum()))     # what is possible stays

    def test_r205_of_complex_hierarchy(self):
        # an OVAL pad with two equal sizes (1.4 x 1.4 mm, turned 270 degrees; gap 0.762, spokes 0.508, minimum width
        # 0.254 mm): KiCad lays its spokes along the axes - the fill of K-501's placement has them to the west, north
        # and south, the one to the east ends at another net's clearance. A pad of the shape circle has them at 45
        with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
            oval = thermal.frames_of(a_pad("oval", (170.0, 107.62), 1.4, 1.4, 270.0), 0.762, 0.508, 0.254)
            asked = improve.used()
        ends = sorted((round(float(x), 3), round(float(y), 3)) for x, y in oval.end)
        self.assertEqual(ends, [(168.537, 107.62), (170.0, 106.157), (170.0, 109.083), (171.463, 107.62)])
        self.assertEqual(asked, [ON["PCBX_TRY"]], "an oval pad with two equal sizes asks the switch")
        with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
            circle = thermal.frames_of(a_pad("circle", (170.0, 107.62), 1.4, 1.4, 270.0), 0.762, 0.508, 0.254)
            self.assertEqual(improve.used(), [], "a pad of the shape circle does not ask the switch")
        for x, y in circle.end:
            self.assertAlmostEqual(abs(float(x) - 170.0), abs(float(y) - 107.62), places=6)
            self.assertAlmostEqual(float(np.hypot(x - 170.0, y - 107.62)), 0.7 + 0.762 + thermal.END_MM, places=6)
        # without the switch the oval pad is counted as before: at 45 degrees, like the circle
        with mock.patch.dict(os.environ, OFF), mock.patch.object(improve, "_used", []):
            before = thermal.frames_of(a_pad("oval", (170.0, 107.62), 1.4, 1.4, 270.0), 0.762, 0.508, 0.254)
            self.assertEqual(improve.used(), [thermal.PIECES], "asked - an oval pad with two equal sizes - and off")
        self.assertEqual(before.end.round(6).tolist(), circle.end.round(6).tolist())
        # an oval pad that is longer than wide has its spokes along its axes either way and asks nothing
        with mock.patch.dict(os.environ, OFF), mock.patch.object(improve, "_used", []):
            long_pad = thermal.frames_of(a_pad("oval", (170.0, 107.62), 1.4, 2.0, 0.0), 0.762, 0.508, 0.254)
            self.assertEqual(improve.used(), [])
        self.assertEqual(sorted(round(float(x), 3) for x, _y in long_pad.end), [168.537, 170.0, 170.0, 171.463])

    def test_the_survey_and_the_places_of_a_neighbour(self):
        folder = fresh("one_piece")
        try:
            project = with_pour(folder / "pour", gap=0.3)
            with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
                model = model_of(project)
                joined_scene(model)
                found = spokes(model, "C1.2")
                self.assertEqual((found["sure"], found["unsure"], found["may_starve"]), (1, 1, True), found)
                self.assertEqual(len(found["joined"]), 1, found)
                self.assertEqual(sorted(found["spokes"]), ["blocked", "blocked", "clear", "unsure"], found)
                # C2 is the part that does it: its place is refused for C1.2 - and not claimed as KiCad's finding (a border case)
                reasons = [reason for reason in legal.check(model, "C2").reasons if reason.kind == "thermal"]
                self.assertEqual([(reason.item, bool(reason.drc)) for reason in reasons], [("pad C1.2", False)], reasons)
                # a millimetre and a half further up the neighbour's spoke does not reach the corner: two pieces, nothing refused
                model.move("C2", model.parts["C2"].fp.x, model.parts["C2"].fp.y - 1.5, 0.0, "F", check=False)
                found = spokes(model, "C1.2")
                self.assertEqual((found["sure"], found["unsure"], found["may_starve"], found["joined"]), (2, 0, False, []), found)
                self.assertEqual([reason for reason in legal.check(model, "C2").reasons if reason.kind == "thermal"], [])
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_without_the_switch_every_pad_is_counted_as_before(self):
        """The switch `thermal.PIECES` (pcbx.improve, off by default): the same scene without it - two spokes that are
        sure, no place refused, as the file before B-506R had it - and the switch is ASKED only where it can change a
        number: a run whose pads no neighbour's spoke joins does not name it (run.json `improvements`)."""
        folder = fresh("as_before")
        try:
            project = with_pour(folder / "pour", gap=0.3)
            with mock.patch.dict(os.environ, OFF), mock.patch.object(improve, "_used", []):
                model = model_of(project)
                joined_scene(model, to_the_right=False)
                model.move("C2", model.parts["C2"].fp.x, model.parts["C2"].fp.y - 1.5, 0.0, "F", check=False)
                found = spokes(model, "C1.2")                      # the neighbour's spoke does not reach the corner here
                self.assertEqual((found["sure"], found["unsure"], found["joined"]), (3, 0, []), found)
                self.assertTrue(legal.check(model, "C2").ok)
                self.assertNotIn(thermal.PIECES, improve.used(), "nothing joins: the switch is not asked")
                model = model_of(project)
                joined_scene(model)
                found = spokes(model, "C1.2")
                self.assertEqual((found["sure"], found["unsure"], found["may_starve"], found["joined"]), (2, 0, False, []), found)
                self.assertEqual([reason for reason in legal.check(model, "C2").reasons if reason.kind == "thermal"], [])
                self.assertIn(thermal.PIECES, improve.used(), "a spoke joins two: asked - and off")
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class TestThePlacementAlone(unittest.TestCase):
    """B-506R (3): what a run says of its placement (run.json `placement.thermal_reliefs`) is said of the placement ALONE -
    the survey without the tracks and vias laid since the model was made. public_rp2040_minimal U1.2 in K-501: the
    regulator's output pin, tied to its capacitor by the plan, has ONE spoke on the placement (KiCad names it there) and
    a signal track of its block across that one - with the copper in the survey the pad had no spoke at all, which is
    no starved relief, and the list of the tied pads that may starve did not name it."""

    @classmethod
    def setUpClass(cls):
        cls.folder = fresh("alone")
        cls.project = with_pour(cls.folder / "pour")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    @staticmethod
    def one_spoke(model: Model):
        """C1.2 with ONE spoke left: R1's pad stands in the end of the one to the right, C2's pad 1 (+3V3) in the end of
        the one downwards, the capacitor's own other pad to the left. -> the end point of the spoke that is left
        (upwards: 0.5 mm above the pad's upper edge)."""
        _right, below, centre = starving_scene(model)
        x, y = beside(model, "C2", "1", "top", below + 0.68, centre[0])
        model.move("C2", x, y, 0.0, "F", check=False)
        pad = pad_of(model, "C1", "2")
        return centre[0], C1_AT[1] + pad.bounds[1] - 0.5

    @staticmethod
    def alone(model: Model, name: str = "C1.2") -> dict:
        return next(entry for entry in model.thermal.survey(alone=True) if entry["pad"] == name)

    def test_a_track_laid_since_the_model_was_made_is_left_out(self):
        model = model_of(self.project)
        x, y = self.one_spoke(model)
        found = spokes(model, "C1.2")
        self.assertEqual((found["sure"], found["unsure"], found["may_starve"]), (1, 0, True), found["spokes"])
        self.assertEqual(self.alone(model)["spokes"], found["spokes"], "no copper was laid yet: the two surveys are one")
        # the block's router lays a signal track of another net across the end of that last spoke
        model.board.add_track("+3V3", "F.Cu", (x - 2.0, y), (x + 2.0, y), 0.2)
        with_copper = spokes(model, "C1.2")
        self.assertEqual((with_copper["spokes"], with_copper["may_starve"]), (["blocked"] * 4, False),
                         "no spoke at all is no starved relief - for KiCad as for the model")
        placement = self.alone(model)
        self.assertEqual((placement["spokes"], placement["sure"], placement["may_starve"]), (found["spokes"], 1, True),
                         "the placement alone has the pad starved, whatever the block laid afterwards")
        # a via laid since counts the same way
        other = model_of(self.project)
        self.one_spoke(other)
        other.board.add_via("+3V3", (x, y), 0.6, 0.3)
        self.assertEqual(spokes(other, "C1.2")["spokes"], ["blocked"] * 4)
        self.assertTrue(self.alone(other)["may_starve"])

    def test_copper_the_board_came_with_stays(self):
        first = model_of(self.project)
        x, y = self.one_spoke(first)
        project = with_pour(self.folder / "came_with", edit=lambda board: board.add_track("+3V3", "F.Cu", (x - 2.0, y), (x + 2.0, y), 0.2))
        model = model_of(project)
        self.one_spoke(model)
        self.assertEqual(len(model.thermal.input_copper), len(first.thermal.input_copper) + 1)
        self.assertEqual(self.alone(model)["spokes"], ["blocked"] * 4, "the designer's own track is no copper of a block")
        self.assertEqual(self.alone(model), spokes(model, "C1.2"))

    def test_what_a_run_says_of_its_placement(self):
        from pcbx.place import run as run_module
        self.assertIsNone(run_module.thermal_reliefs(None))
        model = model_of(self.project)
        x, y = self.one_spoke(model)
        model.board.add_track("+3V3", "F.Cu", (x - 2.0, y), (x + 2.0, y), 0.2)
        said = run_module.thermal_reliefs(model.thermal)
        # the other pads of the fixture that may starve as it stands (its net tie NT1.2) are the same in both views
        others = [name for name in said["may_starve_after_the_placement"] if name != "C1.2 on F.Cu"]
        self.assertEqual(said["may_starve_after_the_placement"], sorted(["C1.2 on F.Cu"] + others))
        self.assertEqual(said["tied_pads_that_may_starve"], [])
        self.assertEqual(said["with_the_copper_of_the_blocks"], {"may_starve": len(others), "tied_pads_that_may_starve": 0},
                         "with the track in the survey C1.2 has no spoke at all and is not named")
        self.assertEqual((said["minimum_spokes"], said["zone_layers"]), (2, 1))
        self.assertIn("without the tracks and vias of the blocks", said["judged_as"])
        # tied by a rule distance of the plan: not judged by the placer - and named among the tied pads that may starve
        model.thermal.tie({("C1", "2")})
        said = run_module.thermal_reliefs(model.thermal)
        self.assertEqual((said["may_starve_after_the_placement"], said["tied_pads_that_may_starve"]), (others, ["C1.2 on F.Cu"]))
        self.assertEqual(said["pads_tied_by_a_rule_distance"], 1)
        self.assertEqual(said["with_the_copper_of_the_blocks"], {"may_starve": len(others), "tied_pads_that_may_starve": 0})


class TestWhereNothingIsAsked(unittest.TestCase):
    def test_severity_minimum_and_solid_pours(self):
        folder = fresh("asked")
        try:
            project = with_pour(folder / "thermal")
            self.assertIsNotNone(model_of(project).thermal)
            for severity in ("warning", "ignore"):
                self.assertIsNone(model_of(project, severities={"starved_thermal": severity}).thermal, severity)
            # the project asks for one spoke: a relief with one spoke is no finding
            pro = json.loads(project.pro_path.read_text(encoding="utf-8"))
            pro["board"]["design_settings"]["rules"]["min_resolved_spokes"] = 1
            project.pro_path.write_text(json.dumps(pro, indent=2), encoding="utf-8")
            self.assertIsNone(model_of(Project.open(project.pcb_path)).thermal)
            # a pour that joins its pads solid has no spokes
            self.assertIsNone(model_of(with_pour(folder / "solid", connect="yes")).thermal)
            # no pour at all
            self.assertIsNone(model_of(Project.open(FIXTURE)).thermal)
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class TestTheZone(unittest.TestCase):
    def test_the_first_ring_is_the_outline_the_others_are_cut_outs(self):
        outer = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        hole = [(2.0, 2.0), (4.0, 2.0), (4.0, 4.0), (2.0, 4.0)]
        zone = types.SimpleNamespace(outline_pts=[outer, hole], outline=Polygon(outer), _fp=None)
        area = thermal.zone_area(zone)
        self.assertAlmostEqual(area.area, 96.0)
        self.assertFalse(area.contains(shapely.Point(3.0, 3.0)))
        self.assertTrue(area.contains(shapely.Point(5.0, 5.0)))
        plain = types.SimpleNamespace(outline_pts=[outer], outline=Polygon(outer), _fp=None)
        self.assertAlmostEqual(thermal.zone_area(plain).area, 100.0)

    def test_a_zone_of_another_net_with_a_higher_priority_takes_the_copper(self):
        folder = fresh("zones")
        try:
            def more(board):
                # a solid +3V3 pour of priority 1 to the right of where C1.2 will stand; it keeps 0.3 mm
                board.add_zone("+3V3", ["F.Cu"], [(121.4, 104.5), (125.0, 104.5), (125.0, 108.5), (121.4, 108.5)],
                               priority=1, clearance=0.3, connect_pads="yes")
            model = model_of(with_pour(folder / "two", edit=more))
            ground = next(layer for layer in model.thermal.layers if layer.net == "GND")
            self.assertFalse(ground.most.contains(shapely.Point(122.0, 106.5)), "the GND pour does not stand in the +3V3 pour")
            self.assertFalse(ground.most.contains(shapely.Point(121.2, 106.5)), "nor within its clearance")
            self.assertTrue(ground.sure.contains(shapely.Point(120.0, 106.5)))
            model.move("C1", *C1_AT, 0.0, "F", check=False)
            # the end point of the spoke to the right (x = 121.26) lies in the clearance of the other pour
            self.assertEqual(spokes(model, "C1.2")["spokes"], ["blocked", "blocked", "clear", "clear"])
            # the other way round nothing is taken: a GND zone of priority 0 takes no copper from the +3V3 pour
            supply = next(layer for layer in model.thermal.layers if layer.net == "+3V3")
            self.assertTrue(supply.sure.contains(shapely.Point(123.0, 106.5)))
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class TestKiCadsRule(unittest.TestCase):
    def test_a_point_on_an_edge(self):
        square = [(0, 0), (1000, 0), (1000, 1000), (0, 1000)]
        inside = thermal._kicad_inside
        self.assertTrue(inside(square, 500, 500))
        self.assertFalse(inside(square, 1500, 500))
        # ON an edge: in for the left edge and for the edge of larger y, out for the right edge and the edge of smaller y
        self.assertTrue(inside(square, 0, 500))
        self.assertFalse(inside(square, 1000, 500))
        self.assertTrue(inside(square, 500, 1000))
        self.assertFalse(inside(square, 500, 0))

    def test_two_pads_at_one_place_hold_the_spokes_to_minus_x_and_plus_y(self):
        pad = types.SimpleNamespace(shape="rect", w=0.6, h=1.45, pos=(50.0, 50.0), angle=0.0, node=None,
                                    fp=types.SimpleNamespace(mirror=False),
                                    local_shape=lambda: shapely.box(-0.3, -0.725, 0.3, 0.725))
        frames = thermal.frames_of(pad, 0.3, 0.5, 0.25)
        held = [thermal._mutual(frames, index, frames) for index in range(4)]
        # the spokes are built to +x, -x, +y, -y
        self.assertEqual(held, [False, True, True, False])
        # a pad 1.27 mm above (a neighbouring pin of the same net): the two spokes that face each other hold each other
        other = types.SimpleNamespace(shape="rect", w=1.95, h=0.6, pos=(50.0, 51.27), angle=0.0, node=None,
                                      fp=types.SimpleNamespace(mirror=False),
                                      local_shape=lambda: shapely.box(-0.975, -0.3, 0.975, 0.3))
        first = thermal.frames_of(types.SimpleNamespace(**{**other.__dict__, "pos": (50.0, 50.0)}), 0.5, 0.5, 0.25)
        second = thermal.frames_of(other, 0.5, 0.5, 0.25)
        self.assertEqual([thermal._mutual(first, index, second) for index in range(4)], [False, False, True, False])
        self.assertEqual([thermal._mutual(second, index, first) for index in range(4)], [False, False, False, True])

    def test_frames_moved_for_the_spokes_alone_hold_end_points_as_the_whole_ones(self):
        # B-506R: `Frames.moved(dx, dy, spokes_only=True)` is what `_neighbours_refuse` moves once per place and pad for
        # `_mutual` - it leaves the copper of the laid spokes and the corners behind (they cost a tenth of the placer's
        # search there) and must answer `_mutual` as the whole frames do
        standing = thermal.frames_of(a_pad("rect", (50.0, 50.0), 1.95, 0.6), 0.5, 0.5, 0.25)
        template = thermal.frames_of(a_pad("rect", (0.0, 0.0), 1.95, 0.6), 0.5, 0.5, 0.25)      # the part at (0, 0)
        self.assertTrue(any(corner is not None for corner in template.corner))
        answers = set()
        for dx, dy in ((50.0, 51.27), (50.0, 48.73), (52.9, 50.0), (47.1, 50.0), (50.0, 55.0), (51.0, 51.0), (50.0, 50.0)):
            whole, light = template.moved(dx, dy), template.moved(dx, dy, True)
            self.assertEqual((light.body, light.corner, light.ring), (None, None, None))
            self.assertEqual(len(whole.body), 4)
            self.assertEqual((light.hull, light.gap, light.width, light.strip), (whole.hull, whole.gap, whole.width, whole.strip))
            self.assertTrue(np.array_equal(light.end, whole.end) and np.array_equal(light.across, whole.across))
            for index in range(4):
                held = thermal._mutual(standing, index, whole)
                self.assertEqual(thermal._mutual(standing, index, light), held)
                self.assertEqual(thermal._mutual(light, index, standing), thermal._mutual(whole, index, standing))
                answers.add(held)
        self.assertEqual(answers, {True, False})                 # both answers were asked for


class TestTheExactCount(unittest.TestCase):
    """B-500R: THE EXACT COUNT for the question without room. Where a place would be refused for a spoke the count of
    distances is UNSURE of - or for a pad a track of its own net ends on -, the pour round that one pad is cut as KiCad
    cuts it (`thermal.exact_count`) and the place is refused only if that count starves the pad, as it is or within its
    band of 0.01 mm. A caller that wants room (the placer's search) keeps every answer."""

    @classmethod
    def setUpClass(cls):
        cls.folder = fresh("exact")
        cls.project = with_pour(cls.folder / "pour")
        cls.solid = with_a_solid_zone(cls.folder / "solid")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def thermal_reasons(self, model: Model, ref: str, margin: float = 0.0) -> list:
        return [(reason.item, reason.drc) for reason in legal.check(model, ref, margin=margin).reasons if reason.kind == "thermal"]

    def test_the_spokes_as_kicad_builds_them(self):
        # a capacitor's pad of the benchmark (0.56 x 0.62 mm), gap 0.5, spokes 0.5, minimum width 0.25 mm: this module
        # counts with an end point 0.001 mm beyond the gap; KiCad's spoke ends - and is TESTED - 0.005 mm (its maximum
        # error of an arc) + half the minimum width beyond the gap
        longer = thermal.MAX_ERROR_MM - thermal.END_MM + 0.25 / 2.0
        frames = thermal.frames_of(a_pad("roundrect", (50.0, 70.0), 0.56, 0.62, 0.0), 0.5, 0.5, 0.25)
        self.assertEqual(frames.kicad, 0.0)
        laid = thermal.spokes_as_laid(frames, longer)
        points = sorted((round(x, 4), round(y, 4)) for _rectangle, (x, y), _corners in laid)
        self.assertEqual(points, [(49.09, 70.0), (50.0, 69.06), (50.0, 70.94), (50.91, 70.0)])
        for rectangle, point, corners in laid:
            self.assertAlmostEqual(rectangle.area, 0.5 * float(np.hypot(point[0] - 50.0, point[1] - 70.0)), places=6)
            self.assertEqual(corners[3], thermal._nm(point), "the test point is the fourth corner, as KiCad has it")
            self.assertEqual(len(corners), 5)
        shifted = thermal.spokes_as_laid(frames, longer, 3.0, -1.0)
        self.assertEqual(sorted((round(x - 3.0, 4), round(y + 1.0, 4)) for _rectangle, (x, y), _corners in shifted), points)
        self.assertEqual(frames.moved(1.0, 2.0).kicad, 0.0)
        self.assertEqual(frames.moved(1.0, 2.0, True).kicad, 0.0)
        # a pad of the shape circle: at 45 degrees, from its centre
        circle = thermal.frames_of(a_pad("circle", (50.0, 70.0), 1.5, 1.5, 180.0), 0.5, 0.5, 0.25)
        self.assertEqual(circle.kicad, 0.0)
        for _rectangle, (x, y), _corners in thermal.spokes_as_laid(circle, longer):
            self.assertAlmostEqual(abs(x - 50.0), abs(y - 70.0), places=6)
            self.assertAlmostEqual(float(np.hypot(x - 50.0, y - 70.0)), 0.75 + 0.5 + 0.005 + 0.125, places=6)
        # an oval pad with two equal sizes: counted at 45 degrees without the switch of B-506R - KiCad's spokes stand
        # along its axes, a further 45 degrees round the centre; with the switch the frames are KiCad's own
        with mock.patch.dict(os.environ, OFF), mock.patch.object(improve, "_used", []):
            oval = thermal.frames_of(a_pad("oval", (50.0, 70.0), 1.4, 1.4, 0.0), 0.5, 0.5, 0.25)
        self.assertEqual(oval.kicad, 45.0)
        ends = sorted((round(x, 4), round(y, 4)) for _rectangle, (x, y), _corners in thermal.spokes_as_laid(oval, longer))
        self.assertEqual(ends, [(48.67, 70.0), (50.0, 68.67), (50.0, 71.33), (51.33, 70.0)])
        with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
            along = thermal.frames_of(a_pad("oval", (50.0, 70.0), 1.4, 1.4, 0.0), 0.5, 0.5, 0.25)
        self.assertEqual(along.kicad, 0.0)
        self.assertEqual(sorted((round(x, 4), round(y, 4)) for _rectangle, (x, y), _corners in thermal.spokes_as_laid(along, longer)), ends)
        # a spoke angle of its own on a pad that is not round: KiCad ends the spoke where it leaves the pad's box -
        # these frames are not KiCad's, and no exact count is made from them
        turned = thermal.frames_of(a_pad("roundrect", (50.0, 70.0), 0.56, 0.62, 0.0), 0.5, 0.5, 0.25, 45.0)
        self.assertIsNone(turned.kicad)
        self.assertIsNone(thermal.spokes_as_laid(turned, longer))

    def test_a_spoke_that_a_track_narrows_is_a_spoke(self):
        # esc_rev1 C16.2, C26.2, C36.2, C37.2 on the designer's routed board: a track of another net takes 0.04 mm off
        # ONE side of a spoke - 'unsure' by the distances, laid and kept by KiCad (its piece on the pad's grown outline
        # is as wide as the spoke: the track narrows it further out)
        model = model_of(self.project)
        narrowed_scene(model)
        found = spokes(model, "C1.2")
        self.assertEqual((found["spokes"], found["may_starve"]), (["blocked", "blocked", "clear", "unsure"], True), found)
        self.assertEqual([(entry["pieces"], entry["island"]) for entry in model.thermal.pieces("C1.2")], [(2, 0)])
        # ... and with every hole 0.05 mm larger or smaller: the count does not hang on a hair
        for grow in (0.05, -0.05):
            self.assertEqual([entry["pieces"] for entry in model.thermal.pieces("C1.2", grow)], [2], grow)
        asked = model.thermal.exact_asked
        # the part itself and the neighbour that took the spoke to the right are both legal where they stand ...
        self.assertEqual(self.thermal_reasons(model, "C1"), [])
        self.assertEqual(self.thermal_reasons(model, "R1"), [])
        self.assertEqual((model.thermal.exact_asked - asked, model.thermal.exact_cleared), (2, 2))
        # ... as the count of distances alone would not have them (what `refused` answers without `exact`)
        scene = model.scene()
        for ref in ("C1", "R1"):
            shape, fp = model.shape(ref), model.part(ref).fp
            xs, ys, me = np.array([float(fp.x)]), np.array([float(fp.y)]), legal._owner_id(scene, ref)
            before = model.thermal.refused(shape, xs, ys, scene, me)
            self.assertEqual([(pad, bool(certain[0])) for _places, pad, _pour, _sure, certain in before], [("C1.2", False)], ref)
            self.assertEqual(model.thermal.refused(shape, xs, ys, scene, me, exact=True), [], ref)

    def test_with_room_every_answer_is_as_before(self):
        # the placer's search asks with room (pcbx.place.candidates.MARGIN_MM): the band of 'unsure' is the room of this
        # kind - the exact count is not asked, the place is refused as before, many places answer as one
        model = model_of(self.project)
        narrowed_scene(model)
        asked = model.thermal.exact_asked
        for margin in (0.05, 0.2):
            for ref in ("C1", "R1"):
                self.assertEqual(self.thermal_reasons(model, ref, margin), [("pad C1.2", "")], (ref, margin))
        fp = model.part("R1").fp
        xs, ys = np.array([fp.x, fp.x, fp.x + 3.0]), np.array([fp.y, fp.y + 1.5, fp.y])
        with_room = legal.check_many(model, "R1", xs, ys, 0.0, "F", margin=0.05)
        one = [legal.check(model, "R1", float(x), float(y), 0.0, "F", margin=0.05) for x, y in zip(xs, ys)]
        self.assertEqual(list(with_room.ok), [verdict.ok for verdict in one])
        self.assertFalse(bool(with_room.ok[0]))
        self.assertEqual(model.thermal.exact_asked, asked, "the exact count is not made for a caller that wants room")
        # without room: many places answer as one, and the first place - where R1 stands - is legal
        exact = legal.check_many(model, "R1", xs, ys, 0.0, "F")
        single = [legal.check(model, "R1", float(x), float(y), 0.0, "F") for x, y in zip(xs, ys)]
        self.assertEqual(list(exact.ok), [verdict.ok for verdict in single])
        self.assertTrue(bool(exact.ok[0]), single[0].text())
        self.assertGreater(model.thermal.exact_asked, asked)
        # THE EXACT COUNT IS FOR THE PLACE WHERE THE PART STANDS (D-345): a place where it does not stand - be it
        # 0.001 mm beside its own, or its own place in another rotation - is judged by the distances, alone and in a
        # field, and no polygon is cut for it: the same place gets the same answer alone and among many
        asked = model.thermal.exact_asked
        beside = legal.check(model, "R1", fp.x, fp.y + 0.001, 0.0, "F")
        self.assertEqual([(reason.item, reason.drc) for reason in beside.reasons if reason.kind == "thermal"], [("pad C1.2", "")])
        others = legal.check_many(model, "R1", np.array([fp.x, fp.x + 3.0]), np.array([fp.y + 0.001, fp.y]), 0.0, "F")
        self.assertEqual(list(others.ok)[0], beside.ok)
        self.assertFalse(bool(others.ok[0]))
        legal.check(model, "R1", fp.x, fp.y, 180.0, "F")
        legal.check_many(model, "R1", xs, ys, 180.0, "F")
        self.assertEqual(model.thermal.exact_asked, asked, "an exact count for a place where the part does not stand")

    def test_a_spoke_whose_test_point_a_clearance_covers_is_none(self):
        # esc_rev1 C5.2's spoke towards Q3.1: the end point this module counts with lies 0.02 mm inside the clearance of
        # a pad of another net ('unsure': within the band), the point KiCad tests - 0.129 mm further out - 0.15 mm:
        # KiCad lays no spoke. One spoke is left: the exact count CONFIRMS the refusal, and it stays as it was -
        # not claimed as KiCad's finding
        model = model_of(self.project)
        covered_scene(model)
        found = spokes(model, "C1.2")
        self.assertEqual((found["spokes"], found["may_starve"]), (["unsure", "blocked", "blocked", "clear"], True), found)
        self.assertEqual([(entry["pieces"], entry["island"]) for entry in model.thermal.pieces("C1.2")], [(1, 0)])
        asked = model.thermal.exact_asked
        self.assertEqual(self.thermal_reasons(model, "C1"), [("pad C1.2", "")])
        self.assertEqual(self.thermal_reasons(model, "R1"), [("pad C1.2", "")])
        self.assertEqual((model.thermal.exact_asked - asked, model.thermal.exact_cleared), (2, 0))
        # 0.3 mm further away the clearance does not reach the point KiCad tests: two spokes, both parts legal
        fp = model.part("R1").fp
        model.move("R1", fp.x + 0.3, fp.y, 0.0, "F", check=False)
        self.assertEqual([entry["pieces"] for entry in model.thermal.pieces("C1.2")], [2])
        self.assertEqual(self.thermal_reasons(model, "C1") + self.thermal_reasons(model, "R1"), [])

    def test_a_zone_of_a_higher_priority_that_joins_the_pad_solid(self):
        # esc_rev1 C33.2 and C5.2: a GND zone of a higher priority with a SOLID connection covers a part of the pad.
        # KiCad lays the relief zone's spokes as if that zone were not there and takes its OUTLINE out of the finished
        # fill: what is left of a spoke outside that outline - a sliver of any width - is a piece KiCad's DRC counts.
        model = model_of(self.solid)
        pad = pad_of(model, "C1", "2")
        self.assertEqual((round(pad.pos[0], 3), round(pad.pos[1], 3)), (0.48, 0.0), "SOLID is drawn for this pad")
        relief = model.thermal.layers[0]
        self.assertEqual((relief.zone.connect_pads or "thermal", int(relief.zone.priority or 0)), ("thermal", 0))
        # tracks 0 - C33.2: the solid zone covers the pad from 0.05 mm right of its middle; the spoke to the right is
        #   gone, of the two along the edge of that zone 0.30 mm are left each: TWO pieces, the place is legal;
        # tracks 1 - ONE piece left (a track of another net in front of the upper spoke: unsure by the distances, no
        #   spoke for KiCad): the solid zone does not excuse the pad - the refusal stays as it was;
        # tracks 2 - C5.2: NO piece left: KiCad has no finding for a pad without any spoke of the relief zone ('not
        #   connected at all'; the solid zone joins it) - the place is legal
        for tracks, pieces, reasons in ((0, 2, []), (1, 1, [("pad C1.2", "")]), (2, 0, [])):
            model = model_of(self.solid)
            solid_scene(model, tracks)
            found = spokes(model, "C1.2")
            self.assertEqual((found["spokes"], found["may_starve"]), (["blocked", "blocked", "unsure", "unsure"], True), (tracks, found))
            self.assertEqual([(entry["pieces"], entry["island"]) for entry in model.thermal.pieces("C1.2")], [(pieces, 0)], tracks)
            self.assertEqual(self.thermal_reasons(model, "C1"), reasons, tracks)
            self.assertEqual(self.thermal_reasons(model, "C1", 0.05), [("pad C1.2", "")], f"{tracks}: with room, as before")

    def test_a_track_from_the_pad_into_the_pour_is_a_spoke_for_kicad(self):
        # KiCad's DRC, where the fill gives a pad too few spokes: a track joined to the pad with one end inside the pad's
        # outline grown by half the gap and the OTHER end in the fill counts as a spoke more (the designers' boards:
        # esc_rev1 C18.2, C21.1 ... - thirteen pads with ONE spoke of the fill and one to five such tracks; KiCad's DRC
        # names none of them). A refusal for certain is asked again where copper of the pad's net touches the pad.
        model = model_of(self.project)
        _right, below, centre = starving_scene(model)
        x, y = beside(model, "C2", "1", "top", below + 0.68, centre[0])
        model.move("C2", x, y, 0.0, "F", check=False)       # one spoke left (up): refused for certain, the finding claimed
        self.assertEqual(self.thermal_reasons(model, "C2"), [("pad C1.2", "starved_thermal")])
        self.assertEqual(self.thermal_reasons(model, "C1"), [("pad C1.2", "starved_thermal")])
        self.assertEqual(model.thermal.exact_asked, 0, "no copper of the net on the pad, no spoke unsure: not asked")
        top = C1_AT[1] + pad_of(model, "C1", "2").bounds[1]
        # a GND track from the pad's middle to a place 1.5 mm above the part's other pad, in the open pour
        track = model.board.add_track("GND", "F.Cu", centre, (centre[0] - 0.96, top - 1.5), 0.2)
        found = model.thermal.pieces("C1.2")
        self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"]) for entry in found], [(1, 0, 1, False)])
        self.assertEqual(self.thermal_reasons(model, "C2") + self.thermal_reasons(model, "C1"), [])
        self.assertEqual((model.thermal.exact_asked, model.thermal.exact_cleared), (2, 2))
        self.assertEqual(self.thermal_reasons(model, "C2", 0.05), [("pad C1.2", "starved_thermal")], "with room: as before")
        # the same track ending INSIDE the clearance of the other pad of the part (no pour there) is no spoke
        model.board.remove(track)
        model.board.add_track("GND", "F.Cu", centre, (centre[0] - 0.96, top - 0.2), 0.2)
        found = model.thermal.pieces("C1.2")
        self.assertEqual([(entry["pieces"], entry["manual"], entry["starved"]) for entry in found], [(1, 0, True)])
        self.assertEqual(self.thermal_reasons(model, "C2"), [("pad C1.2", "starved_thermal")], "asked, and the refusal stays as it was")

    def test_a_spoke_into_pour_that_joins_nothing_else(self):
        # KiCad's DRC leaves out a spoke into an outline of the fill that joins ONE item of the net ('N spokes
        # connected to isolated island') - but only where the pad has another spoke that counts; a pad whose every
        # spoke leads into such pour has them all counted (KiCad 9.0.6, its own printed count: automation U7.5 as
        # K-501 published it - on B.Cu one spoke into the open pour and one into an island: named; on F.Cu two into
        # islands: 'actual 2' -, public_rp2040_minimal U3.1, U3.10, U3.43, multichannel_mixer C2.2)
        model = model_of(self.project)
        self.assertEqual(island_scene(model, "all"), "C1.2")
        self.assertEqual(spokes(model, "C1.2")["spokes"], ["clear", "blocked", "clear", "clear"])
        self.assertEqual([(entry["pieces"], entry["island"], entry["starved"]) for entry in model.thermal.pieces("C1.2")],
                         [(0, 3, False)])
        # ONE spoke left, into pour that joins nothing else: it counts, and the pad is starved (the distances say so
        # too: one spoke clear, none unsure - the finding is claimed)
        model = model_of(self.project)
        island_scene(model, "last")
        self.assertEqual(spokes(model, "C1.2")["spokes"], ["clear", "blocked", "blocked", "blocked"])
        self.assertEqual([(entry["pieces"], entry["island"], entry["starved"]) for entry in model.thermal.pieces("C1.2")],
                         [(0, 1, True)])
        self.assertEqual(self.thermal_reasons(model, "C1"), [("pad C1.2", "starved_thermal")])
        # a through-hole pad: one spoke into the open pour, one into a pocket that joins nothing but the pad - KiCad
        # leaves that one out and names the pad. The fill ends at the wall of the pad's drilled hole, so the two
        # spokes are two pieces. The pocket ends beyond the first window of the count: what it joins is looked for in
        # a wider one, because the verdict hangs on it
        model = model_of(self.project)
        self.assertEqual(island_scene(model, "one"), "J1.1")
        self.assertEqual(spokes(model, "J1.1")["spokes"], ["clear", "clear", "unsure", "blocked"])    # (down: towards J1.2)
        self.assertEqual([(entry["pieces"], entry["island"], entry["starved"]) for entry in model.thermal.pieces("J1.1")],
                         [(1, 1, True)])
        entry = next(entry for entry in model.thermal._standing(model.scene())["entries"] if entry["pad"] == "J1.1")
        pad = model.parts["J1"].fp.pads[entry["index"]]
        detail = {}
        found = thermal.exact_count(model.thermal, entry["layer"], entry["frames"], pad.polygon(), model.scene(), pad=pad,
                                    detail=detail)
        self.assertEqual((found, detail["windows"], detail["left_open"]), ((1, 1, 0), 2, 0))
        # ... and where nothing hangs on it, the first window is all that is cut: C1 alone in the empty stretch has
        # three spokes into the open pour, which joins nothing else within 2.9 mm - whatever that pour joins, KiCad
        # counts three; `pieces` looks further and says what it joins
        model = model_of(self.project)
        model.move("C1", *C1_AT, 0.0, "F", check=False)
        entry = next(entry for entry in model.thermal._standing(model.scene())["entries"] if entry["pad"] == "C1.2")
        pad = model.parts["C1"].fp.pads[entry["index"]]
        detail = {}
        found = thermal.exact_count(model.thermal, entry["layer"], entry["frames"], pad.polygon(), model.scene(), pad=pad,
                                    detail=detail)
        self.assertEqual((found, detail["windows"], detail["left_open"]), ((3, 0, 0), 1, 3))
        self.assertEqual([(entry["pieces"], entry["island"]) for entry in model.thermal.pieces("C1.2")], [(3, 0)])
        # KiCad's verdict from the three numbers (counted, into islands, manual): the manual spokes are added to the
        # counted ones FIRST, and the islands count only where that sum is nothing (B-336: until then (0, 1, 1) was
        # taken for two spokes - KiCad has ONE there, the track, and names the pad)
        for found, verdict in (((0, 0, 0), False), ((1, 0, 0), True), ((2, 0, 0), False), ((0, 1, 0), True), ((0, 2, 0), False),
                               ((1, 1, 0), True), ((1, 3, 0), True), ((2, 1, 0), False), ((1, 0, 1), False), ((0, 1, 1), True),
                               ((0, 3, 1), True), ((0, 3, 2), False), ((0, 0, 1), False), ((0, 0, 2), False),
                               ((1, 3, 1), False), ((0, 4, 0), False)):
            self.assertEqual(thermal.starved(found, 2), verdict, found)
        for found, minimum, verdict in (((0, 4, 2), 3, True), ((0, 4, 2), 2, False), ((0, 4, 0), 4, False), ((0, 4, 0), 5, True),
                                        ((3, 1, 0), 4, True), ((3, 1, 1), 4, False), ((0, 1, 2), 3, True)):
            self.assertEqual(thermal.starved(found, minimum), verdict, (found, minimum))

    def test_a_pad_in_an_island_with_a_track_into_the_fill(self):
        # B-336, KiCad's order (drc_test_provider_zone_connections.cpp: the tracks are counted, THEN
        # 'if( spokes == 0 ) spokes += ignoredSpokes'; read from its printed lines on public_devobordo J3.13 and
        # multichannel_mixer J5.2 as K-501 published them and on these scenes): a pad whose every spoke of the fill
        # leads into a piece that joins nothing else - no track: the island spokes count; ONE track into the fill: one
        # spoke, starved; two: content
        for manual, verdict in ((0, False), (1, True), (2, False)):
            model = model_of(self.project)
            self.assertEqual(island_scene(model, "ring", manual), "J1.1")
            self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"], entry["sure"])
                              for entry in model.thermal.pieces("J1.1")], [(0, 3, manual, verdict, True)], manual)
        # ... and where the count of distances refuses the place - ONE spoke of the fill left, the one downwards unsure -
        # the exact count is asked and the refusal is lifted only with two tracks (until B-336 it was lifted with one:
        # the island spoke and the track were taken for two)
        for manual, reasons in ((0, [("pad J1.1", "")]), (1, [("pad J1.1", "")]), (2, [])):
            model = model_of(self.project)
            island_scene(model, "ring", manual, blocked=True)
            self.assertEqual([(entry["pieces"], entry["island"], entry["manual"]) for entry in model.thermal.pieces("J1.1")],
                             [(0, 1, manual)], manual)
            self.assertEqual(self.thermal_reasons(model, "J1"), reasons, manual)
            self.assertEqual(model.thermal.exact_asked, 1, manual)
        # a track that ends on the MIDDLE of a surface pad lies on the piece of pour under the pad (the cross of the
        # spokes): the piece joins the pad AND the track - no island, its three spokes count
        model = model_of(self.project)
        island_scene(model, "all", 1)
        self.assertEqual([(entry["pieces"], entry["island"], entry["starved"]) for entry in model.thermal.pieces("C1.2")],
                         [(3, 0, False)])

    def test_kicads_prune_deletes_a_pocket_and_hangs_on_a_hair(self):
        # B-336, pw_foc_drive C2.2 as K-501 published it: a track from the pad ends in a pocket of pour that the prune's
        # circle fits into - but what is left of the pocket after deflating is smaller than the zone's minimum width,
        # and KiCad deletes it: no copper, no manual spoke. One spoke of the fill is left: the refusal the distances
        # are sure of stays, and KiCad's finding is claimed. With a larger pocket the track is a spoke: legal.
        for side, manual, reasons in ((0.4, 0, [("pad C1.2", "starved_thermal")]), (0.6, 1, [])):
            model = model_of(self.project)
            pocket_scene(model, side)
            self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"], entry["sure"])
                              for entry in model.thermal.pieces("C1.2")], [(1, 0, manual, not manual, True)], side)
            self.assertEqual(self.thermal_reasons(model, "C1"), reasons, side)
        # ... and a pocket at the very size (what is left is a little over 0.252 mm, the zone's width 0.25; KiCad
        # 9.0.6 keeps this one): the count as it is has the spoke, the count with the prune 0.005 mm wider has not - it
        # HANGS ON A HAIR: "sure" False, the refusal stays, and nothing is claimed
        model = model_of(self.project)
        pocket_scene(model, 0.5)
        self.assertEqual([(entry["pieces"], entry["manual"], entry["starved"], entry["sure"]) for entry in model.thermal.pieces("C1.2")],
                         [(1, 1, False, False)])
        self.assertEqual(self.thermal_reasons(model, "C1"), [("pad C1.2", "")])
        self.assertEqual((model.thermal.exact_cleared, model.thermal.exact_close), (0, 1))
        # A SPOKE EXACTLY AS WIDE AS THE ZONE'S MINIMUM WIDTH (public_rp2040_minimal U3: KiCad makes a spoke no wider
        # than its pad) is a sliver of 0.002 mm after deflating - KiCad keeps it or not by less than its own error of an
        # arc. The count has the three spokes of C1.2 and says that it is not sure of them
        narrow = with_pour(self.folder / "narrow", spoke=0.25)
        model = model_of(narrow)
        model.move("C1", *C1_AT, 0.0, "F", check=False)
        self.assertEqual([(entry["pieces"], entry["island"], entry["sure"]) for entry in model.thermal.pieces("C1.2")], [(3, 0, False)])
        wide = model_of(self.project)
        wide.move("C1", *C1_AT, 0.0, "F", check=False)
        self.assertEqual([(entry["pieces"], entry["island"], entry["sure"]) for entry in wide.thermal.pieces("C1.2")], [(3, 0, True)])

    def test_what_the_three_counts_say_together(self):
        # `Thermal._starves` (B-336): 0 - the refusal is lifted; 1 - it stands as the distances have it; 2 - A BORDER
        # CASE: it stands and nothing is claimed. `claim`: the distances are sure of KiCad's finding
        model = model_of(self.project)

        def answers(counts, hangs):
            left = list(counts)

            def count(*_args, hair=None, **_more):
                if hair is not None and hangs:
                    hair.append("KiCad's prune")
                return left.pop(0)
            return count

        enough, few = (2, 0, 0), (1, 0, 0)
        for counts, claim, hangs, verdict in (
                ((enough, enough, enough), True, False, 0),      # starved by none of the three: lifted
                ((enough, enough, enough), True, True, 2),       # ... but the count hangs on the prune
                ((few,), False, False, 1),                       # starved as it is (the distances were not sure anyway)
                ((few, few, few), True, False, 1),               # starved by all three: the claim stays
                ((few, few, few), True, True, 2),                # ... but on a hair: nothing is claimed
                ((few, enough), True, False, 2),                 # starved as it is, not within the band: nothing claimed
                ((enough, few), True, False, 2),                 # within the band alone: refused, nothing claimed
                ((enough, enough, few), False, False, 2),
                ((None,), True, False, 1),                       # no exact count: as the distances have it
                ((few, None), True, False, 1),
                ((enough, None), True, False, 2)):               # not starved as it is, and no count within the band
            with mock.patch.object(thermal, "exact_count", side_effect=answers(counts, hangs)):
                self.assertEqual(model.thermal._starves(model.thermal.layers[0], None, None, None, -1, None, (0.0, 0.0),
                                                        claim=claim), verdict, (counts, claim, hangs))

    def test_a_manual_spoke_ends_on_copper_kicads_filler_keeps(self):
        # B-336, the coordinator's rule of 2026-12-04 04:56 (CHECKER-V2's cells c1h_b_orph, c1h_b_bigorph, c1h_b_trkorph):
        # KiCad's filler keeps a piece of fill only where its copper leads to a pad of the net. A track on the BACK from
        # a drilled pad is a spoke where the count SEES that of the piece under its far end: over the open pour (a pad
        # of the net stands on it) - two spokes, legal; over a pocket that joins nothing, small or longer than the
        # window round the end - no spoke, the refusal stays
        for kind, manual, starved, reasons in (("open", 1, False, []), ("small", 0, True, [("pad J1.1", "")]),
                                               ("long", 0, True, [("pad J1.1", "")])):
            model = model_of(self.project)
            self.assertEqual(orphan_scene(model, kind), "J1.1")
            self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"], entry["sure"])
                              for entry in model.thermal.pieces("J1.1")], [(1, 0, manual, starved, True)], kind)
            self.assertEqual(self.thermal_reasons(model, "J1"), reasons, kind)
            self.assertEqual(model.thermal.exact_asked, 1, kind)
        # ... and over a pocket that only a track without a pad joins, the count does NOT GUESS where that track leads
        # (KiCad takes the pocket out: its copper leads to no pad): the count is the one KiCad names the pad for, it
        # says that it is not sure - refused, and nothing is claimed
        model = model_of(self.project)
        orphan_scene(model, "track")
        self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"], entry["sure"])
                          for entry in model.thermal.pieces("J1.1")], [(1, 0, 0, True, False)])
        self.assertEqual(self.thermal_reasons(model, "J1"), [("pad J1.1", "")])
        self.assertEqual(model.thermal.exact_cleared, 0)

    def test_copper_no_pad_is_seen_on(self):
        # `_seen_kept` and `_stretches` (B-336): KiCad's filler keeps a piece of fill only where its copper leads to a
        # pad of the net - what the count sees of that in one window
        from shapely.geometry import Point, box
        zone = types.SimpleNamespace(island_mode=0, island_area_min=0.0)
        layer = types.SimpleNamespace(zone=zone)
        fake = types.SimpleNamespace(_round=lambda _layer: {"kin": None})
        pad = box(-0.5, -0.5, 0.5, 0.5)                                # the judged pad
        border = box(-6.0, -6.0, 6.0, 6.0).exterior                    # the edge of the window
        pocket, spot = box(2.0, -0.5, 3.0, 0.5), Point(2.5, 0.0)       # a piece of pour and the far end of a track on it
        track, other = box(2.2, -0.1, 2.8, 0.4), box(2.6, -0.4, 3.4, 0.0)      # a track in the pocket; a pad of the net
        for joined, pour, others, pads, seen in (
                (False, pocket, [], [], 0),                            # joins nothing: taken out
                (False, pocket, [track], [], -1),                      # a track alone: where it leads cannot be seen
                (False, pocket, [track, other], [other], 1),           # a pad of the net on it: kept
                (True, pocket, [], [], 1),                             # the track of the spoke itself joins it to the pad
                (False, box(2.0, -0.5, 6.0, 0.5), [], [], None),       # goes on beyond the window, no pad seen: look wider
                (False, box(4.0, 4.0, 5.0, 5.0), [], [], 0),           # no copper under the end
                (False, box(0.0, -0.5, 3.0, 0.5), [], [], 1)):         # the piece touches the judged pad
            self.assertEqual(thermal._seen_kept(fake, layer, pad, spot, joined, pour, others, pads, border), seen,
                             (joined, pour.bounds, len(others), len(pads)))
        keeps = types.SimpleNamespace(zone=types.SimpleNamespace(island_mode=1, island_area_min=0.0))
        self.assertEqual(thermal._seen_kept(fake, keeps, pad, spot, False, pocket, [], [], border), 1)
        # a stub of pour that crosses the pad's grown outline without touching the pad: with a track alone on it KiCad
        # may take it out; with a pad of the net on it, or with nothing (taken out for certain), there is no guess
        ring = pad.buffer(0.25).exterior
        stub = box(0.6, -0.2, 3.0, 0.2)
        for joins, pads, words in (([track], [], 1), ([track, other], [other], 0), ([], [], 0)):
            guessed = []
            thermal._stretches(stub, ring, pad, joins, border, None, zone, pads, guessed)
            self.assertEqual(len(guessed), words, (len(joins), len(pads)))

    def test_a_zone_kicad_fills_with_a_hatch_has_no_exact_count(self):
        # B-336 (the coordinator's ruling of 2026-12-04 05:02): this module cuts every pour as a solid one. For a zone
        # KiCad fills with a HATCH there is no exact count, and where the place of a part is asked exactly nothing is
        # lifted and nothing is claimed - shown on `narrowed_scene`, which is legal on the solid pour
        solid = model_of(self.project)
        narrowed_scene(solid)
        self.assertEqual(self.thermal_reasons(solid, "C1"), [])
        self.assertFalse(thermal._hatched(solid.thermal.layers[0].zone))
        hatched = model_of(with_pour(self.folder / "hatched",
                                     edit=lambda board: board.zones[-1].node.child("fill").set("mode", "hatch")))
        narrowed_scene(hatched)
        self.assertTrue(thermal._hatched(hatched.thermal.layers[0].zone))
        self.assertEqual([(entry["pieces"], entry["starved"], entry["sure"]) for entry in hatched.thermal.pieces("C1.2")],
                         [(None, None, None)])
        self.assertEqual(self.thermal_reasons(hatched, "C1"), [("pad C1.2", "")])
        self.assertEqual((hatched.thermal.exact_cleared, hatched.thermal.exact_close), (0, 1))

    def test_a_pad_the_fill_gives_no_spoke_is_not_named_whatever_its_tracks(self):
        # B-338, the coordinator's D-355 (read on public_rp2040_minimal U3.42 as K-501 published it: KiCad's fill drops
        # the pad's one stub, and KiCad prints no line for the pad at any minimum): a pad the fill gives NO spoke is
        # 'not connected at all' for KiCad - passed over before its tracks are looked at. With one track into the fill
        # the count is 0/0/0, not starved and sure: the refusal the distances made for an unsure spoke is lifted
        model = model_of(self.project)
        self.assertEqual(spokeless_scene(model), "J1.1")
        self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"], entry["sure"])
                          for entry in model.thermal.pieces("J1.1")], [(0, 0, 0, False, True)])
        self.assertEqual(self.thermal_reasons(model, "J1"), [])
        self.assertEqual((model.thermal.exact_asked, model.thermal.exact_cleared), (1, 1))
        # ONE SPOKE EXACTLY AS WIDE AS THE ZONE'S MINIMUM WIDTH - a stub KiCad's prune keeps or drops - and one track into
        # the fill: two spokes with the stub, no spoke of the fill without it. KiCad names the pad in neither case, so
        # the count is sure of the VERDICT and the refusal is lifted
        narrow = with_pour(self.folder / "stub", spoke=0.25)
        model = model_of(narrow)
        self.assertEqual(stub_scene(model), "C1.2")
        self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"], entry["sure"])
                          for entry in model.thermal.pieces("C1.2")], [(1, 0, 1, False, True)])
        self.assertEqual(self.thermal_reasons(model, "C1"), [])
        self.assertEqual((model.thermal.exact_asked, model.thermal.exact_cleared), (1, 1))
        # ... the stub alone: one spoke - starved with it, not named without it (two verdicts: `pieces` says that it is
        # not sure). The distances are sure of the finding and no copper touches the pad, so the exact count is not
        # asked: the place is refused as before, with the claim
        model = model_of(narrow)
        stub_scene(model, track=False)
        self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"], entry["sure"])
                          for entry in model.thermal.pieces("C1.2")], [(1, 0, 0, True, False)])
        self.assertEqual(self.thermal_reasons(model, "C1"), [("pad C1.2", "starved_thermal")])
        self.assertEqual(model.thermal.exact_asked, 0)
        # ... and the stub with its track where the project asks for THREE: 1 + 1 = 2 with the stub - KiCad names the
        # pad -, no spoke of the fill without it - it does not. Two verdicts: not sure, refused, NOTHING CLAIMED
        model = model_of(asking_for(with_pour(self.folder / "stub_three", spoke=0.25), 3))
        self.assertEqual(model.thermal.minimum, 3)
        stub_scene(model)
        self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"], entry["sure"])
                          for entry in model.thermal.pieces("C1.2")], [(1, 0, 1, True, False)])
        self.assertEqual([reason for reason in self.thermal_reasons(model, "C1") if reason[0] == "pad C1.2"], [("pad C1.2", "")])
        self.assertEqual(model.thermal.exact_cleared, 0)

    def test_a_border_case_stays_refused(self):
        # KiCad draws the arc of a clearance hole as segments up to 0.005 mm outside the arc and prunes with squared
        # corners: where the count hangs on less than 0.01 mm the refusal is NOT lifted (B-506: a border case is
        # 'unsure' and refused). Here: the pocket of pour between C1.2's gap and the clearance of R1's pad, in front of
        # the spoke to the right, is 0.004 mm wider than the pour's minimum width - the spoke is laid by the count as it
        # is, and is not with every hole 0.01 mm larger.
        model = model_of(self.project)
        model.move("C1", *C1_AT, 0.0, "F", check=False)
        pad = pad_of(model, "C1", "2")
        right, below = C1_AT[0] + pad.bounds[2], C1_AT[1] + pad.bounds[3]
        centre = (C1_AT[0] + pad.pos[0], C1_AT[1] + pad.pos[1])
        number = left_pad(model, "R1")
        limit = model.thermal.layers[0].limit(model, pad_of(model, "R1", number).net)
        pocket = 0.25 - 2 * thermal.PRUNE_MM                     # what KiCad's pruning lets pass
        x, y = beside(model, "R1", number, "left", right + 0.5 + pocket + limit + thermal.EXTRA_MM + 0.004, centre[1])
        model.move("R1", x, y, 0.0, "F", check=False)
        model.board.add_track("+3V3", "F.Cu", (centre[0] - 2.0, below + 0.5), (centre[0] + 2.0, below + 0.5), 0.2)
        self.assertEqual(spokes(model, "C1.2")["spokes"], ["unsure", "blocked", "blocked", "clear"])
        self.assertEqual([entry["pieces"] for entry in model.thermal.pieces("C1.2")], [2], "the count as it is: two")
        self.assertEqual([entry["pieces"] for entry in model.thermal.pieces("C1.2", thermal.BAND_MM)], [1], "within the band: one")
        self.assertEqual(self.thermal_reasons(model, "C1"), [("pad C1.2", "")])
        self.assertEqual(self.thermal_reasons(model, "R1"), [("pad C1.2", "")])
        self.assertEqual((model.thermal.exact_asked, model.thermal.exact_cleared, model.thermal.exact_close), (2, 0, 2))
        # 0.05 mm further away the pocket is wide enough either way
        model.move("R1", x + 0.05, y, 0.0, "F", check=False)
        for grow in (0.0, thermal.BAND_MM, -thermal.BAND_MM):
            self.assertEqual([entry["pieces"] for entry in model.thermal.pieces("C1.2", grow)], [2], grow)
        self.assertEqual(self.thermal_reasons(model, "C1") + self.thermal_reasons(model, "R1"), [])

    def test_a_refusal_for_certain_and_a_tied_pad_are_not_asked(self):
        # the exact count is asked for an UNSURE spoke, or where copper of the pad's net touches the pad: a place refused
        # for certain without such copper (KiCad's finding claimed) is refused as before, a pad tied by a rule distance
        # of the plan is not judged at all
        model = model_of(self.project)
        _right, below, centre = starving_scene(model)
        x, y = beside(model, "C2", "1", "top", below + 0.68, centre[0])
        asked = model.thermal.exact_asked
        certain = [(reason.item, reason.drc) for reason in legal.check(model, "C2", x, y, 0.0, "F").reasons if reason.kind == "thermal"]
        self.assertEqual(certain, [("pad C1.2", "starved_thermal")])
        self.assertEqual(model.thermal.exact_asked, asked)
        narrowed = model_of(self.project)
        narrowed_scene(narrowed)
        narrowed.thermal.tie({("C1", "2")})
        self.assertEqual(self.thermal_reasons(narrowed, "C1") + self.thermal_reasons(narrowed, "R1"), [])
        self.assertEqual(narrowed.thermal.exact_asked, 0)


class TestBetweenTwoRuleAreas(unittest.TestCase):
    """B-339 (CHECKER-V2's cells s3_hair_m0 and s2_hair_m1 at B-336's stamp): TWO rule areas without a pour take the
    flanks of a pad's only spoke and leave its middle. KiCad cuts the flanks off and lays the middle where it is as wide
    as the zone's minimum width: ONE spoke, a starved relief ('actual 1'). The count of distances called such a spoke
    BLOCKED - both ends of its cross-section lie outside the zone -, the pad had no spoke at all, was not judged, and
    the kind accepted the place; the exact count, which says what KiCad says, was never asked. NOW the spoke is UNSURE
    where pour wider than the minimum width less the band stands between the flanks (`thermal.middle_stands`): a place
    with room is refused, and where the part stands the exact count is asked and decides."""

    @classmethod
    def setUpClass(cls):
        cls.folder = fresh("between")
        cls.hair = between_project(cls.folder / "hair", 0.25)                  # KiCad lays the middle - by a hair
        cls.hair_three = between_project(cls.folder / "hair_three", 0.25, 3)   # ... in a project that asks for three
        cls.cut = between_project(cls.folder / "cut", 0.24)                    # below KiCad's prune: no spoke
        cls.thin = between_project(cls.folder / "thin", 0.15)                  # a strip no band can save
        cls.across = between_project(cls.folder / "across", None)              # ONE area across the whole spoke

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def thermal_reasons(self, model: Model, ref: str, margin: float = 0.0) -> list:
        return [(reason.item, reason.drc) for reason in legal.check(model, ref, margin=margin).reasons if reason.kind == "thermal"]

    def test_the_middle_between_two_areas_is_unsure_and_the_exact_count_is_asked(self):
        # CHECKER-V2's s3_hair_m0: the pad's one spoke cut to the zone's minimum width, no track
        model = model_of(self.hair)
        self.assertEqual(between_scene(model), "C1.2")
        self.assertEqual([(layer.gap, layer.bridge, layer.width_min) for layer in model.thermal.layers], [(0.3, 0.4, 0.25)])
        found = spokes(model, "C1.2")
        # to the right and below no pour, to the left the capacitor's own other pad; upwards the middle of the spoke
        self.assertEqual((found["spokes"], found["sure"], found["unsure"], found["may_starve"]),
                         (["blocked", "blocked", "blocked", "unsure"], 0, 1, True))
        # with room the place is refused as for every unsure spoke - and nothing of KiCad's is claimed
        self.assertEqual(self.thermal_reasons(model, "C1", margin=0.05), [("pad C1.2", "")])
        self.assertEqual(model.thermal.exact_asked, 0)
        # where the part stands the exact count is asked: ONE spoke where the project asks for two - refused
        self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"])
                          for entry in model.thermal.pieces("C1.2")], [(1, 0, 0, True)])
        asked = model.thermal.exact_asked
        self.assertEqual(self.thermal_reasons(model, "C1"), [("pad C1.2", "")])
        self.assertEqual(model.thermal.exact_asked, asked + 1)

    def test_without_the_judgement_the_spoke_is_blocked_as_it_was(self):
        # the ONE place of the judgement (`thermal.middle_on`): without it the scene is answered as before B-339 - the
        # spoke blocked, the pad not judged, the place accepted, the exact count not asked
        with mock.patch.object(thermal, "middle_on", return_value=False):
            model = model_of(self.hair)
            between_scene(model)
            found = spokes(model, "C1.2")
            self.assertEqual((found["spokes"], found["sure"], found["unsure"], found["may_starve"]),
                             (["blocked"] * 4, 0, 0, False))
            self.assertEqual(self.thermal_reasons(model, "C1"), [])
            self.assertEqual(self.thermal_reasons(model, "C1", margin=0.05), [])
            self.assertEqual(model.thermal.exact_asked, 0)

    def test_the_judgement_is_asked_only_where_it_changes_an_answer(self):
        # `thermal.middle_on` is asked where a strip stands between two flanks and nowhere else: the scenes without such
        # a spoke (a strip no band can save, one area across) never ask it - were it a switch, a run it cannot touch
        # would not name it
        for name, project, asked in (("hair", self.hair, True), ("cut", self.cut, True), ("thin", self.thin, False),
                                     ("across", self.across, False)):
            with mock.patch.object(thermal, "middle_on", return_value=True) as question:
                model = model_of(project)
                between_scene(model)
                spokes(model, "C1.2")
                self.thermal_reasons(model, "C1")
                self.thermal_reasons(model, "C1", margin=0.05)
                model.thermal.survey()
            self.assertEqual(question.called, asked, name)

    def test_with_one_track_the_projects_minimum_decides(self):
        # CHECKER-V2's s2_hair_m1: the same spoke and ONE track from the pad into the open pour - two spokes for KiCad
        # ('actual 2'): no finding where the project asks for two, its finding where it asks for three
        for project, minimum, reasons in ((self.hair, 2, []), (self.hair_three, 3, [("pad C1.2", "")])):
            model = model_of(project)
            between_scene(model, track=True)
            self.assertEqual(model.thermal.minimum, minimum)
            self.assertEqual(spokes(model, "C1.2")["spokes"], ["blocked", "blocked", "blocked", "unsure"], minimum)
            self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"])
                              for entry in model.thermal.pieces("C1.2")], [(1, 0, 1, minimum == 3)], minimum)
            self.assertEqual(self.thermal_reasons(model, "C1"), reasons, minimum)
            self.assertEqual(model.thermal.exact_asked, 1, minimum)
            # with room the count of distances answers alone: unsure, refused
            self.assertEqual(self.thermal_reasons(model, "C1", margin=0.05), [("pad C1.2", "")], minimum)

    def test_a_spoke_cut_below_the_prune_stays_accepted(self):
        # CHECKER-V2's s1_cut_m1: the corridor 0.24 mm wide - KiCad's prune takes the strip, the pad has NO spoke of the
        # fill and is passed over whatever its tracks. The band of the distances cannot tell 0.24 from 0.25 (unsure, and
        # with room refused); where the part stands the exact count is asked, finds no spoke, and the place passes
        for track in (True, False):
            model = model_of(self.cut)
            between_scene(model, track=track)
            self.assertEqual(spokes(model, "C1.2")["spokes"], ["blocked", "blocked", "blocked", "unsure"], track)
            self.assertEqual([(entry["pieces"], entry["island"], entry["starved"]) for entry in model.thermal.pieces("C1.2")],
                             [(0, 0, False)], track)
            self.assertEqual(self.thermal_reasons(model, "C1"), [], track)
            self.assertEqual(model.thermal.exact_asked, 1, track)
            self.assertEqual(model.thermal.exact_cleared, 1, track)
            self.assertEqual(self.thermal_reasons(model, "C1", margin=0.05), [("pad C1.2", "")], track)

    def test_no_strip_or_one_area_across_the_spoke_is_blocked_as_before(self):
        # a strip of 0.15 mm (narrower than the minimum width by more than the band), and ONE area across the whole
        # spoke: no spoke for KiCad, none here - blocked, the pad not judged, nothing asked, with room and without
        for name, project in (("thin", self.thin), ("across", self.across)):
            model = model_of(project)
            between_scene(model)
            found = spokes(model, "C1.2")
            self.assertEqual((found["spokes"], found["may_starve"]), (["blocked"] * 4, False), name)
            self.assertEqual(self.thermal_reasons(model, "C1") + self.thermal_reasons(model, "C1", margin=0.05), [], name)
            self.assertEqual(model.thermal.exact_asked, 0, name)

    def test_the_strip_is_measured_on_the_cross_section(self):
        # `middle_stands` by itself, on the frames of the pad where it stands: the strip of pour between the flanks is
        # wider than the minimum width less the band (0.25 - 0.03) or it is not; and many places give what one gives
        for project, wanted in ((self.hair, True), (self.cut, True), (self.thin, False), (self.across, False)):
            model = model_of(project)
            between_scene(model)
            layer = model.thermal.layers[0]
            entry = next(entry for entry in model.thermal._standing(model.scene())["entries"] if entry["pad"] == "C1.2")
            zero = np.zeros(1)
            self.assertEqual(list(thermal.middle_stands(layer, entry["frames"], 3, zero, zero, model.thermal.tol)), [wanted])
            # many places answer as one: the pad 0.01 mm to either side has the same strip between its flanks
            xs = np.array([0.0, 0.01, -0.01])
            self.assertEqual(list(thermal.middle_stands(layer, entry["frames"], 3, xs, np.zeros(3), model.thermal.tol)),
                             [wanted] * 3)

    def test_cut_outs_of_the_pour_itself_take_the_flanks_alike(self):
        # the same boxes as CUT-OUTS of the pour - the zone's own edges - instead of rule areas: a corridor of 0.25 mm,
        # and one of 0.30 mm (narrower than the spoke, wider than the minimum width: KiCad lays it and no hair decides),
        # leave the pad ONE spoke - refused where the part stands, the exact count asked; 0.24 mm leaves none, and the
        # place passes
        for width, counted, reasons in ((0.25, (1, 0, 0, True), ["pad C1.2"]), (0.30, (1, 0, 0, True), ["pad C1.2"]),
                                        (0.24, (0, 0, 0, False), [])):
            model = model_of(between_project(self.folder / f"edge_{int(round(width * 100))}", width, cut_out=True))
            between_scene(model)
            self.assertEqual(len(model.thermal.layers[0].zone.outline_pts), 3, width)       # the outline and two cut-outs
            self.assertEqual(spokes(model, "C1.2")["spokes"], ["blocked", "blocked", "blocked", "unsure"], width)
            self.assertEqual([(entry["pieces"], entry["island"], entry["manual"], entry["starved"])
                              for entry in model.thermal.pieces("C1.2")], [counted], width)
            self.assertEqual([item for item, _claim in self.thermal_reasons(model, "C1")], reasons, width)
            self.assertEqual(model.thermal.exact_asked, 1, width)
            self.assertEqual([item for item, _claim in self.thermal_reasons(model, "C1", margin=0.05)], ["pad C1.2"], width)


class TestTheNinePositions(unittest.TestCase):
    """B-500R, a test from each of the nine positions of CHECKER-V's table (results/verify/B-500.md, 'Read to its end'):
    the designers' own ROUTED boards as B-500's clause opens them (the reference of the place row, the manifest's fixed
    parts). The count of distances refuses each of the nine for an unsure spoke; KiCad's own fill of that board does not
    starve the pad. The last two numbers of each line, on the layer named: the spokes KiCad's DRC counts on its fill,
    and those it does not count because their piece of fill joins nothing but the pad - multichannel_mixer C2.2 is a
    through-hole pad whose two spokes on the front lead into two pieces of pour that join nothing else (its three on
    the back are what joins it); measured 2026-12-03, KiCad 9.0.6;
    `TestAgainstKiCadsFill.test_the_nine_positions_as_kicad_fills_them` makes that fill again."""
    NINE = (("esc_rev1.place", "C16", "C16.2", "F.Cu", 2, 0), ("esc_rev1.place", "C2", "C2.2", "F.Cu", 2, 0),
            ("esc_rev1.place", "D17", "C2.2", "F.Cu", 2, 0), ("esc_rev1.place", "C26", "C26.2", "F.Cu", 2, 0),
            ("esc_rev1.place", "C33", "C33.2", "F.Cu", 3, 0), ("esc_rev1.place", "C36", "C36.2", "B.Cu", 2, 0),
            ("esc_rev1.place", "C37", "C37.2", "B.Cu", 2, 0), ("esc_rev1.place", "C5", "C5.2", "F.Cu", 0, 0),
            ("multichannel_mixer.place", "C2", "C2.2", "F.Cu", 0, 2))
    # what stays refused on esc_rev1's routed board: U3 (U3.4 - KiCad's own finding, 'actual 1'). The fifteen other
    # positions the distances refuse there - thirteen pads that KiCad's fill gives ONE piece - are lifted too: the
    # designer's tracks from those pads into the pour are KiCad's manual spokes, and KiCad's DRC names none of them
    STAY = ["U3"]

    def test_each_of_the_nine_is_legal_where_the_designer_put_it(self):
        manifest = {row["id"]: row for row in json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]}
        for row_id in ("esc_rev1.place", "multichannel_mixer.place"):
            row = manifest[row_id]
            model = Model.open(Project.open(ROOT / row["reference"]), fixed=row["fixed"])
            scene = model.scene()
            for _row, ref, pad, layer, pieces, island in (entry for entry in self.NINE if entry[0] == row_id):
                with self.subTest(row=row_id, part=ref, pad=pad):
                    shape, fp = model.shape(ref), model.part(ref).fp
                    xs, ys, me = np.array([float(fp.x)]), np.array([float(fp.y)]), legal._owner_id(scene, shape.ref)
                    before = model.thermal.refused(shape, xs, ys, scene, me)
                    self.assertEqual([(name, bool(certain[0])) for _places, name, _pour, _sure, certain in before], [(pad, False)],
                                     "the count of distances: refused for an unsure spoke of this pad")
                    self.assertEqual([(entry["pieces"], entry["island"]) for entry in model.thermal.pieces(pad)
                                      if entry["layer"] == layer], [(pieces, island)], "the exact count")
                    self.assertEqual(model.thermal.refused(shape, xs, ys, scene, me, exact=True), [])
                    verdict = legal.check(model, ref)
                    self.assertTrue(verdict.ok, verdict.text())
                    with_room = [(reason.item, reason.drc) for reason in legal.check(model, ref, margin=0.05).reasons
                                 if reason.kind == "thermal"]
                    self.assertEqual(with_room, [(f"pad {pad}", "")], "a caller that wants room is answered as before")
            if row_id == "esc_rev1.place":
                refused = sorted(ref for ref in model.movable
                                 if any(reason.kind == "thermal" for reason in legal.check(model, ref).reasons))
                self.assertEqual(refused, sorted(self.STAY))
                self.assertEqual([(reason.item, reason.drc) for reason in legal.check(model, "U3").reasons],
                                 [("pad U3.4", "starved_thermal")], "KiCad's own finding, claimed")
class TestManualSpokeWidth(unittest.TestCase):
    def test_a_manual_spoke_is_tried_as_wide_as_the_pours_own_spokes_first(self):
        """Ruling N-011c (2026-12-02): judged with its pad, a manual spoke narrower than the spoke the pad lost leaves
        the pad less copper than it had - pcbx.place.mend tries the pour's own spoke width first, where the pad
        allows it, and the track width of the net only where that does not pass the exact check."""
        from pcbx.designrules import Rules
        from pcbx.place import mend
        folder = fresh("width")
        try:
            project = with_pour(folder / "pour")
            board = project.board(reload=True)
            found = mend.Spokes(board, Rules(board, project.pro, project.dru))
            pad = board.pad("C1.2")
            plain = found.width(pad, "F.Cu")
            self.assertLess(plain, 0.5)
            # the pour's spokes are 0.5 mm wide, the pad 0.56 x 0.62 mm
            self.assertEqual(found.widths(pad, "F.Cu"), [0.5, plain])
            # a net without a pour on the layer: the track width of the net alone
            other = board.pad("C1.1")
            self.assertEqual(found.widths(other, "F.Cu"), [found.width(other, "F.Cu")])
        finally:
            shutil.rmtree(folder, ignore_errors=True)


@unittest.skipIf(QUICK, "KiCad fills boards")
class TestAgainstKiCadsFill(unittest.TestCase):
    def test_the_fixture_as_kicad_fills_it(self):
        folder = fresh("fill")
        try:
            project = with_pour(folder / "pour")
            model = model_of(project)
            _right, below, centre = starving_scene(model)
            x, y = beside(model, "C2", "1", "top", below + 0.68, centre[0])
            for name, shift, wanted in (("starved", 0.0, 1), ("content", 1.0, 2)):
                model.move("C2", x, y + shift, 0.0, "F", check=False)
                found = spokes(model, "C1.2")
                self.assertEqual((found["sure"], found["unsure"]), (wanted, 0), name)
                placed = filled_copy(model.board, project, folder / name)     # KiCad's moves, then KiCad's fill
                board = Board.load(placed)
                self.assertEqual(fill_spokes(board, "C1.2"), wanted, f"{name}: the spokes of KiCad's fill")
                named = starved_pads(kicad.drc(placed, parity=False))
                self.assertEqual("C1.2" in named, wanted < 2, f"{name}: KiCad names {sorted(named)}")
                # every pad of the pour: KiCad's fill never has fewer spokes than the model is sure of
                for entry in model.thermal.survey():
                    if entry["sure"] + entry["unsure"]:
                        self.assertGreaterEqual(fill_spokes(board, entry["pad"]), entry["sure"], (name, entry))
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_two_spokes_that_a_neighbours_spoke_joins_as_kicad_fills_them(self):
        """B-506R: the pads of public_devobordo's C4.2 and C12.2 (`joined_scene`), filled by KiCad - with a pad of
        another net in the end of the spoke to the right KiCad's fill has ONE piece on C1.2's grown outline and its DRC
        names the pad; without it two pieces (the top and the left spoke as one, and the right one)."""
        folder = fresh("one_piece_fill")
        try:
            project = with_pour(folder / "pour", gap=0.3)
            for name, to_the_right, pieces in (("starved", True, 1), ("content", False, 2)):
                with mock.patch.dict(os.environ, ON):               # the count behind the switch `thermal.PIECES`
                    model = model_of(project)
                    joined_scene(model, to_the_right)
                    found = spokes(model, "C1.2")
                    surveyed = model.thermal.survey()
                placed = filled_copy(model.board, project, folder / name)     # KiCad's moves, then KiCad's fill
                board = Board.load(placed)
                self.assertEqual(fill_spokes(board, "C1.2"), pieces, f"{name}: the pieces of KiCad's fill")
                named = starved_pads(kicad.drc(placed, parity=False))
                self.assertEqual("C1.2" in named, pieces < 2, f"{name}: KiCad names {sorted(named)}")
                # the failed point of B-506's stamp: KiCad's fill never has fewer pieces than the model is SURE of
                # (the file before B-506R was sure of two spokes of C1.2 where the fill has one piece)
                for entry in surveyed:
                    if entry["sure"] + entry["unsure"]:
                        self.assertGreaterEqual(fill_spokes(board, entry["pad"]), entry["sure"], (name, entry))
                self.assertEqual((found["sure"], found["unsure"], len(found.get("joined", []))), (pieces, 1, 1), (name, found))
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_the_scenes_of_the_exact_count_as_kicad_fills_them(self):
        """B-500R: the scenes of TestTheExactCount, filled by KiCad - its fill has on the pad's grown outline the pieces
        the exact count has, and its DRC names the pad where that count starves it, and only there: a spoke a track
        narrows (2), a spoke whose test point a clearance covers (1), a zone of a higher priority that joins the pad
        solid and leaves two slivers of spokes (2), one (1 - KiCad's finding although the pad is joined solid), none
        (0 - no finding); and the islands: three spokes into pour that joins nothing but the pad (KiCad counts the
        three - no finding), ONE spoke into such pour (KiCad's finding, 'actual 1'), a through-hole pad with one spoke
        into the open pour and one into such a pocket (KiCad leaves that one out - its finding, 'connected to isolated
        island').
        B-336: a pad whose every spoke leads into an island, with no track into the fill (no finding), with ONE (KiCad
        counts the track alone - its finding, '3 spokes connected to isolated island'), with two (no finding), and
        with one spoke of the fill and one track (its finding); a track that ends on the middle of a surface pad in an
        island (the island counts: no finding); a track that ends in a pocket of pour 0.4 mm square (KiCad's prune
        deletes the pocket: no manual spoke, its finding 'actual 1') and in one of 0.6 mm (a spoke: no finding); a
        track on the BACK from a drilled pad that ends over the open pour (a spoke: no finding), over a pocket of pour
        that joins nothing, 1 mm square and 8 mm long (KiCad's filler takes the pocket out: its finding 'actual 1'), and
        over a pocket with a track in it that touches no pad (taken out all the same: 'actual 1').
        B-338 (D-355, the rule read on public_rp2040_minimal U3.42 as K-501 published it): a pad the fill gives NO
        spoke, with one track into the fill - 'not connected at all' for KiCad: no finding, and no line of its count
        when it is asked for 9; on a pour whose spokes are exactly as wide as the zone's minimum width, ONE such spoke
        left, which KiCad keeps here - with one track into the fill ('actual 2' asked with 9, no finding), without a
        track (its finding, 'actual 1'), and with the track in a project that asks for THREE (its finding,
        'zone min spoke count 3; actual 2').
        `says`: what KiCad prints of the pad where it names it. A ninth entry of a row (B-338): what KiCad prints of
        the pad when the filled board is asked again with `min_resolved_spokes` 9 - '' where it prints no line."""
        folder = fresh("exact_fill")
        try:
            plain = with_pour(folder / "pour")
            solid = with_a_solid_zone(folder / "solid")
            narrow = with_pour(folder / "narrow_pour", spoke=0.25)        # (B-338) spokes as wide as the zone's minimum
            three = asking_for(with_pour(folder / "narrow_three", spoke=0.25), 3)     # ... in a project that asks for three
            for row in (
                    ("narrowed", plain, narrowed_scene, "C1.2", 2, 0, False, ""),
                    ("covered", plain, covered_scene, "C1.2", 1, 0, True, "actual 1)"),
                    ("solid_two", solid, lambda model: solid_scene(model, 0), "C1.2", 2, 0, False, ""),
                    ("solid_one", solid, lambda model: solid_scene(model, 1), "C1.2", 1, 0, True, "actual 1)"),
                    ("solid_none", solid, lambda model: solid_scene(model, 2), "C1.2", 0, 0, False, ""),
                    ("island_all", plain, lambda model: island_scene(model, "all"), "C1.2", 0, 3, False, ""),
                    ("island_last", plain, lambda model: island_scene(model, "last"), "C1.2", 0, 1, True, "actual 1)"),
                    ("island_one", plain, lambda model: island_scene(model, "one"), "J1.1", 1, 1, True,
                     "1 spokes connected to isolated island"),
                    ("ring_none", plain, lambda model: island_scene(model, "ring"), "J1.1", 0, 3, False, ""),
                    ("ring_one", plain, lambda model: island_scene(model, "ring", 1), "J1.1", 0, 3, True,
                     "3 spokes connected to isolated island"),
                    ("ring_two", plain, lambda model: island_scene(model, "ring", 2), "J1.1", 0, 3, False, ""),
                    ("ring_last_one", plain, lambda model: island_scene(model, "ring", 1, True), "J1.1", 0, 1, True,
                     "1 spokes connected to isolated island"),
                    ("track_on_the_pad", plain, lambda model: island_scene(model, "all", 1), "C1.2", 3, 0, False, ""),
                    ("pocket_small", plain, lambda model: pocket_scene(model, 0.4), "C1.2", 1, 0, True, "actual 1)"),
                    ("pocket_large", plain, lambda model: pocket_scene(model, 0.6), "C1.2", 1, 0, False, ""),
                    ("back_into_the_pour", plain, lambda model: orphan_scene(model, "open"), "J1.1", 1, 0, False, ""),
                    ("back_over_a_pocket", plain, lambda model: orphan_scene(model, "small"), "J1.1", 1, 0, True, "actual 1)"),
                    ("back_over_a_long_pocket", plain, lambda model: orphan_scene(model, "long"), "J1.1", 1, 0, True,
                     "actual 1)"),
                    ("back_over_a_pocket_with_a_track", plain, lambda model: orphan_scene(model, "track"), "J1.1", 1, 0, True,
                     "actual 1)"),
                    ("no_spoke_one_track", plain, spokeless_scene, "J1.1", 0, 0, False, "", ""),
                    ("stub_and_track", narrow, stub_scene, "C1.2", 1, 0, False, "", "actual 2)"),
                    ("stub_alone", narrow, lambda model: stub_scene(model, False), "C1.2", 1, 0, True, "actual 1)", "actual 1)"),
                    ("stub_and_track_asked_three", three, stub_scene, "C1.2", 1, 0, True, "zone min spoke count 3; actual 2)",
                     "actual 2)")):
                name, project, build, judged, pieces, island, starved, says = row[:8]
                nine = row[8] if len(row) > 8 else None     # (B-338) KiCad's line for the pad asked with 9; None: not asked
                model = model_of(project)
                build(model)
                self.assertEqual([(entry["pieces"], entry["island"], entry["starved"]) for entry in model.thermal.pieces(judged)],
                                 [(pieces, island, starved)], name)
                placed = filled_copy(model.board, project, folder / name)     # KiCad's moves, then KiCad's fill
                board = Board.load(placed)
                pad = board.pad(judged)
                real = sum(pieces_on_the_fill(zone, pad, "F.Cu", float(zone.thermal_gap)) for zone in board.copper_zones
                           if zone.net == pad.net and thermal.connection_of(pad, zone) == "thermal")
                self.assertEqual(real, pieces + island, f"{name}: the pieces of KiCad's fill")
                report = kicad.drc(placed, parity=False)
                named = starved_pads(report)
                self.assertEqual(judged in named, starved, f"{name}: KiCad names {sorted(named)}")
                if says:
                    lines = starved_lines(report).get(judged, [])
                    self.assertTrue(any(says in line for line in lines), f"{name}: KiCad prints {lines}, not {says!r}")
                if nine is not None:
                    lines = starved_lines(kicad.drc(asked_with(placed, 9), parity=False)).get(judged, [])
                    if nine:
                        self.assertTrue(any(nine in line for line in lines),
                                        f"{name}: asked with 9 KiCad prints {lines}, not {nine!r}")
                    else:
                        self.assertEqual(lines, [], f"{name}: asked with 9 KiCad prints a line for a pad without a spoke")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_a_spoke_between_two_rule_areas_as_kicad_fills_it(self):
        """B-339 (CHECKER-V2's cells s3_hair_m0, s2_hair_m1 and s1_cut_m1): the scenes of TestBetweenTwoRuleAreas, filled by
        KiCad. Two rule areas without a pour take the flanks of the pad's only spoke: cut to 0.25 mm, the zone's minimum
        width, KiCad LAYS the middle - its finding without a track ('actual 1'), no finding with one track where the
        project asks for two, its finding where it asks for three ('zone min spoke count 3; actual 2'); cut to 0.24 mm
        KiCad lays nothing - no finding, with a track and without. Every row is judged by itself, KiCad's own word first:
        THE KIND'S ANSWER where the part stands is KiCad's in every row - refused where KiCad names the pad, accepted
        where it does not. (Before B-339 the kind accepted in the rows hair_alone and hair_and_track_asked_three, where
        KiCad names the pad: those two rows fail on the file as it was, the other three pass on both.)
        `says`: what KiCad prints of the pad."""
        folder = fresh("between_fill")
        try:
            hair = between_project(folder / "hair", 0.25)
            three = between_project(folder / "hair_three", 0.25, 3)
            cut = between_project(folder / "cut", 0.24)
            for name, project, track, pieces, starved, says in (
                    ("hair_alone", hair, False, 1, True, "actual 1)"),
                    ("hair_and_track", hair, True, 1, False, ""),
                    ("hair_and_track_asked_three", three, True, 1, True, "zone min spoke count 3; actual 2)"),
                    ("cut_and_track", cut, True, 0, False, ""),
                    ("cut_alone", cut, False, 0, False, "")):
                with self.subTest(row=name):
                    self.kicad_and_the_kind(folder / name, project, track, pieces, starved, says)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def kicad_and_the_kind(self, folder: Path, project: Project, track: bool, pieces: int, starved: bool, says: str) -> None:
        """B-339, one row: a scene of `between_scene` as KiCad fills it - its fill's pieces on the pad's grown outline, its
        DRC's finding and printed line -, then the exact count (KiCad's pieces, KiCad's verdict), then THE KIND where the
        part stands: refused where KiCad names the pad, accepted where it does not."""
        model = model_of(project)
        judged = between_scene(model, track=track)
        placed = filled_copy(model.board, project, folder)            # KiCad's moves, then KiCad's fill
        board = Board.load(placed)
        pad = board.pad(judged)
        real = sum(pieces_on_the_fill(zone, pad, "F.Cu", float(zone.thermal_gap)) for zone in board.copper_zones
                   if zone.net == pad.net and thermal.connection_of(pad, zone) == "thermal")
        self.assertEqual(real, pieces, "the pieces of KiCad's fill")
        report = kicad.drc(placed, parity=False)
        named = starved_pads(report)
        self.assertEqual(judged in named, starved, f"KiCad names {sorted(named)}")
        if says:
            lines = starved_lines(report).get(judged, [])
            self.assertTrue(any(says in line for line in lines), f"KiCad prints {lines}, not {says!r}")
        # the exact count has the pieces of KiCad's fill, and its verdict is KiCad's
        self.assertEqual([(entry["pieces"], entry["island"], entry["starved"])
                          for entry in model.thermal.pieces(judged)], [(pieces, 0, starved)])
        # THE KIND where the part stands says what KiCad says
        refused = [reason.item for reason in legal.check(model, "C1").reasons if reason.kind == "thermal"]
        self.assertEqual(refused, ["pad C1.2"] if judged in named else [],
                         f"KiCad names {sorted(named)}; the kind where the part stands refuses {refused}")

    def test_a_spoke_between_two_cut_outs_of_the_pour_as_kicad_fills_it(self):
        """B-339, THE ZONE'S OWN EDGES: the boxes of `between_project` as cut-outs of the pour itself. KiCad treats them as
        it treats rule areas: a corridor of 0.25 mm (the zone's minimum width), and one of 0.30 mm, leave the pad ONE
        spoke and its DRC names the pad ('actual 1'); with one track beside it there is no finding; 0.24 mm leaves no
        spoke and no finding. THE KIND'S ANSWER where the part stands is KiCad's in every row. (Before B-339 the kind
        accepted in the rows hair_alone and wide_alone, where KiCad names the pad: those two fail on the file as it
        was.)"""
        folder = fresh("between_edges")
        try:
            hair = between_project(folder / "hair", 0.25, cut_out=True)
            wide = between_project(folder / "wide", 0.30, cut_out=True)
            cut = between_project(folder / "cut", 0.24, cut_out=True)
            for name, project, track, pieces, starved in (("hair_alone", hair, False, 1, True),
                                                           ("hair_and_track", hair, True, 1, False),
                                                           ("wide_alone", wide, False, 1, True),
                                                           ("cut_alone", cut, False, 0, False)):
                with self.subTest(row=name):
                    self.kicad_and_the_kind(folder / name, project, track, pieces, starved, "actual 1)" if starved else "")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_the_nine_positions_as_kicad_fills_them(self):
        """B-500R: the designers' two ROUTED boards of TestTheNinePositions, filled by KiCad again (from the file as it
        is, under the project's rules): on EVERY pad a zone joins by a thermal relief the exact count is KiCad's own
        number of pieces, no pad KiCad's fill starves is one the exact count lets pass, KiCad's DRC names none of the
        nine pads, and each of the nine positions is legal."""
        manifest = {row["id"]: row for row in json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]}
        folder = fresh("nine")
        try:
            for row_id, pads, names in (("esc_rev1.place", 72, {"U3.4"}), ("multichannel_mixer.place", 42, set())):
                row = manifest[row_id]
                source = ROOT / row["reference"]
                work = folder / row["board"]
                kicad.copy_project_context(source.parent, work, source.stem, with_schematic=False)
                kicad.refill_zones(source, work / source.name)        # KiCad's job ends before the model is made
                named = starved_pads(kicad.drc(work / source.name, parity=False))
                self.assertEqual(named, names, row_id)
                model = Model.open(Project.open(work / source.name), fixed=row["fixed"])
                scene = model.scene()
                seen = 0
                for entry in model.thermal._standing(scene)["entries"]:
                    pad = model.parts[entry["ref"]].fp.pads[entry["index"]]
                    layer = entry["layer"]
                    if not thermal.zone_area(layer.zone).intersects(pad.polygon()):
                        continue
                    seen += 1
                    real = pieces_on_the_fill(layer.zone, pad, layer.layer, entry["frames"].gap)
                    found = thermal.exact_count(model.thermal, layer, entry["frames"], pad.polygon(), scene, pad=pad)
                    with self.subTest(row=row_id, pad=entry["pad"], layer=layer.layer):
                        self.assertIsNotNone(found, "the exact count could not be made")
                        self.assertEqual(found[0] + found[1], real, "the exact count is not KiCad's number of pieces")
                        # KiCad's verdict - the fill's pieces and the manual spokes - is the exact count's, pad by pad
                        self.assertEqual(thermal.starved(found, model.thermal.minimum), entry["pad"] in named,
                                         "KiCad's DRC and the exact count do not say the same of this pad")
                self.assertEqual(seen, pads, row_id)
                for _row, ref, pad_name, on_layer, pieces, island in (entry for entry in TestTheNinePositions.NINE
                                                                      if entry[0] == row_id):
                    with self.subTest(row=row_id, part=ref, pad=pad_name):
                        self.assertNotIn(pad_name, named)
                        self.assertEqual([(entry["pieces"], entry["island"]) for entry in model.thermal.pieces(pad_name)
                                          if entry["layer"] == on_layer], [(pieces, island)])
                        verdict = legal.check(model, ref)
                        self.assertTrue(verdict.ok, verdict.text())
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    def test_the_human_layouts_without_their_tracks(self):
        """ACCEPTANCE of B-506 (2): the designers' own placements, every zone of theirs kept, tracks taken off (the
        inputs of the route rows), filled by KiCad."""
        manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
        place = {row["board"]: row for row in manifest["rows"] if row["stage"] == "place"}
        totals = Counter()
        not_judged = []
        folder = fresh("humans")
        try:
            for row in manifest["rows"]:
                if row["stage"] != "route" or row["board"] not in place:
                    continue
                source = ROOT / row["input"]
                work = folder / row["board"]
                filled = filled_copy(Board.load(source), Project.open(source), work)     # under the project's rules
                named = starved_pads(kicad.drc(filled, parity=False))
                project = Project.open(filled)
                fixed = place[row["board"]]["fixed"]
                severities = project.pro.severities if project.pro is not None else {}
                model = Model(project.board(), rules=project.rules(), severities=severities, fixed=fixed)
                if model.thermal is None:
                    not_judged.append(row["board"])
                    self.assertEqual(named, set(), row["board"])
                    continue
                # every pad KiCad's DRC names is one the model says may starve
                may = {entry["pad"] for entry in model.thermal.survey() if entry["may_starve"]}
                totals["named by KiCad's DRC"] += len(named)
                self.assertTrue(named <= may, f"{row['board']}: KiCad names {sorted(named - may)}, the model does not")
                board = model.board
                zones = {str(zone.uuid): zone for zone in board.copper_zones}
                pads = {}
                for fp in board.footprints:
                    for pad in fp.pads:
                        pads.setdefault(f"{fp.ref}.{pad.number}", []).append(pad)
                seen = Counter()
                for entry in model.thermal.survey():
                    zone = zones[entry["zone"]]
                    fill = zone.fill(entry["layer"])
                    key = (entry["pad"], entry["layer"], entry["zone"])
                    same = pads[entry["pad"]]
                    pad = same[seen[key] % len(same)]
                    seen[key] += 1
                    if fill is None or fill.is_empty or not thermal.zone_area(zone).intersects(pad.polygon(entry["layer"])):
                        continue
                    layer = next(layer for layer in model.thermal.layers
                                 if layer.zone is zone and layer.layer == entry["layer"])
                    gap = layer.said(pad)[1]
                    ring = pad.polygon(entry["layer"]).buffer(gap / 2.0, 16).exterior
                    inside = ring.intersection(fill)
                    lines = [part for part in getattr(inside, "geoms", [inside])
                             if part.geom_type in ("LineString", "LinearRing") and part.length > 1e-4]
                    merged = (linemerge(lines) if len(lines) > 1 else lines[0]) if lines else None
                    parts = list(getattr(merged, "geoms", [merged])) if merged is not None else []
                    if len(parts) == 1 and abs(parts[0].length - ring.length) < 1e-6:
                        continue                              # the whole ring in copper: joined solid by another zone
                    real = len(parts)
                    starved = 0 < real < model.thermal.minimum
                    totals["pads"] += 1
                    totals["starved"] += 1 if starved else 0
                    totals["caught"] += 1 if starved and entry["may_starve"] else 0
                    totals["false alarms"] += 1 if entry["may_starve"] and not starved else 0
                    with self.subTest(board=row["board"], pad=entry["pad"]):
                        self.assertGreaterEqual(real, entry["sure"], "KiCad's fill has fewer spokes than the model is sure of")
                        self.assertTrue(entry["may_starve"] or not starved, "a pad KiCad's fill starves is not seen")
                movable = [ref for ref in model.parts if ref.split("#")[0] not in set(fixed)]
                for ref in movable:
                    reasons = [reason for reason in legal.check(model, ref).reasons if reason.kind == "thermal"]
                    if not reasons:
                        continue
                    totals["refused"] += 1
                    totals["refused for a pad KiCad names"] += 1 if {reason.item[4:] for reason in reasons} & named else 0
                    claimed = {reason.item[4:] for reason in reasons if reason.drc}
                    totals["claimed"] += 1 if claimed else 0
                    with self.subTest(board=row["board"], part=ref):
                        self.assertTrue(claimed <= named, f"claimed {sorted(claimed)}, KiCad names {sorted(named)}")
                totals["movable"] += len(movable)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        self.assertEqual(sorted(not_judged), ["h743_fc", "royalblue54l_feather", "video_4layer"])
        # measured 2026-12-02 (KiCad 9.0.6); 'refused' 2026-12-04 with B-500R: legal.check asks without room, and of the
        # 65 positions the count of distances refuses the exact count lifts 19 - none of them for a pad KiCad names
        self.assertEqual(dict(totals), {"named by KiCad's DRC": 32, "pads": 619, "starved": 33, "caught": 33,
                                        "false alarms": 43, "movable": 821, "refused": 46,
                                        "refused for a pad KiCad names": 42, "claimed": 27})


@unittest.skipIf(QUICK, "the block loop on esc_rev1 (5 minutes) and KiCad's fill of its placement")
class TestAPlacement(unittest.TestCase):
    def test_a_placement_of_esc_rev1_starves_no_pad_the_input_does_not(self):
        """ACCEPTANCE of B-506 (3), the placement alone (no router, no copper): without this kind KiCad's fill of the
        placed board starves 7 pads where the input starves one (TP13.1, a test point that keeps its place)."""
        from pcbx import classify
        from pcbx.place.loop import Options, loop
        manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
        row = next(row for row in manifest["rows"] if row["id"] == "esc_rev1.place")
        self.assertEqual(row["errors_filled"]["starved_thermal"], 1)
        folder = fresh("placement")
        try:
            project = Project.open(ROOT / row["input"]).copy_to(folder / "copy")
            outcome = loop(project, classify.classify_nets(project), None, options=Options(measure=False))
            model = outcome.model
            self.assertIsNotNone(model.thermal)
            self.assertEqual(outcome.unplaced, [], "the kind left parts without a place")
            kicad.copy_project_context(project.dir, folder / "placed", project.name)
            placed = outcome.save(folder / "placed" / project.pcb_path.name, report=False)
            filled = filled_copy(Board.load(placed), project, folder / "filled")
            named = starved_pads(kicad.drc(filled, parity=False))
            self.assertEqual(named, {"TP13.1"}, "KiCad's fill starves a pad the input does not starve")
            # what KiCad names the model's own look at the placed board names too
            may = {entry["pad"] for entry in model.thermal.survey() if entry["may_starve"]}
            self.assertTrue(named <= may, (sorted(named), sorted(may)))
        finally:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
