"""
pcbx.place.thermal - the spokes of thermal reliefs: does a place starve a pad of its pour?

    thermal = model.thermal                 None where nothing is judged (see `Thermal.of`)
    thermal.survey()                        every pad a pour joins by a thermal relief, as the model has the board now:
                                            [{"pad", "layer", "net", "sure", "unsure", "spokes", "joined", "tied",
                                              "may_starve"}]
    thermal.survey(alone=True)              ... THE PLACEMENT ALONE: without the tracks and vias laid since the model was
                                            made (what a run says of its placement: pcbx.place.run, `thermal_reliefs`)
    thermal.tie(pads)                       pads that are joined by a track of their own and not judged (see there)
    thermal.pieces("C5.2")                  THE EXACT COUNT of a pad where it stands (B-500R): the pour round that one
                                            pad cut as KiCad cuts it - what KiCad's DRC counts as its spokes
    thermal.PIECES                          the switch of B-506R (pcbx.improve, "L-738", off by default): the pieces of
                                            fill are counted, not the spokes - BEHIND THE SWITCH below
    pcbx.place.legal asks `refused(...)` for the places of a part (kind "thermal", KiCad's `starved_thermal`)

WHY. Where a zone joins a pad by a thermal relief, KiCad's fill lays four spokes and KiCad's DRC counts the ones
that came out: fewer than the project's `min_resolved_spokes` (2 unless the project says otherwise) - and at least
one - is the error `starved_thermal` ("Thermal relief connection to zone incomplete"). A placement makes such
findings by itself: esc_rev1.place, every part placed and NO copper laid, came out with seven where the input has
one - capacitors whose neighbours stand inside thermal gap + zone clearance (0.5 + 0.5 mm) of the ground pad. The
gate (HR-OUT-03: no type with more errors than the input) refuses the board for it, and a track laid as a second
spoke is refused by HR-PWR-01 (too thin for the current of a supply net).

WHAT KICAD DOES (zone_filler.cpp and drc_test_provider_zone_connections.cpp of KiCad 9, read and then measured):
  * a spoke is as wide as the zone's thermal spoke width, at most the pad's smaller side; none is laid when that is
    below the zone's minimum width. It runs from the pad's centre along the pad's own axes - at 45 degrees only for a
    pad of the shape CIRCLE; an oval pad with two equal sizes keeps its axes (B-506R: complex_hierarchy R205.2) - to
    an END POINT 0.001 mm beyond the thermal gap; where it is laid, its copper reaches HALF THE ZONE'S MINIMUM WIDTH
    beyond that point (the fill is built shrunk by that much and grown again: 0.129 mm measured for 0.25 mm);
  * the spoke is laid when its end point lies in the pour's body - the zone's area less the gaps round the pads it
    joins by thermal reliefs, less the clearance holes round everything of other nets, pruned to the minimum width -
    or when it and a spoke of another pad hold each other's end point (two pads of one net that face each other);
  * the clearance holes are then cut out of the laid spokes, and what is narrower than the minimum width goes;
  * the DRC grows the pad's outline by half the gap and counts the PIECES of fill that cross it - pieces, not
    spokes: two spokes of a pad that copper of the pour joins on that outline are one (B-506R: on K-501's
    public_devobordo.place the spoke of C12.2, 0.38 mm away, fills the corner between two spokes of C4.2 - 'zone min
    spoke count 2; actual 1');
  * the zone's area is its FIRST ring without the others (cut-outs); a zone of another net with a higher priority -
    or the same priority and the greater id - takes its fill and its clearance out of it, a zone of the same net
    with a higher priority its outline.

WHAT IS DONE HERE - distances only, no polygon is cut, so that thousands of places cost a few vectorised queries.
Each of the four spokes of a pad is
    CLEAR     nothing of another net comes within its clearance (+ TOL) of the spoke's corridor - from the pad's edge
              to one minimum width beyond the end point, as wide as the spoke -, no thermal gap of another pad of the
              net reaches the place where the pour must stand, and the corridor lies in the zone
    BLOCKED   the end point lies in a clearance hole or in another pad's gap by more than TOL (and the two spokes do
              not hold each other), or one clearance hole covers the whole width of the spoke half-way through the
              gap, or the end point is outside the zone, or no pour stands across the spoke half-way through the
              gap that KiCad could keep (B-339: `middle_stands`)
    UNSURE    everything else: a hole takes a part of the spoke, two holes meet in it, two areas without a pour take
              its flanks and leave its middle (B-339)
BEHIND THE SWITCH `PIECES` (B-506R; pcbx.improve "L-738", off by default - both rules change which places are refused,
so a run with it places parts otherwise, and the improvement loop judges it; WITHOUT it every pad is counted as before
B-506R, number for number; it is asked only where it can change a number - `pieces_on`):
  * JOINED: two CLEAR spokes of a pad that stand at a right angle are ONE PIECE when the spokes of another pad of the
    pour - as KiCad's fill has them where they are laid: from the pad's centre to half the minimum width beyond the end
    point (`Frames.body`) - cover the whole stretch of the pad's grown outline between the two (`Frames.corner`,
    `joined_by`), within TOL: one of them stays CLEAR, the other becomes UNSURE (`join`). Whether the neighbour's spoke
    is laid is not asked - a border case is unsure. What the model is sure of is the FEWEST PIECES there can be (an
    UNSURE spoke between two CLEAR ones may be the bridge that makes them one);
  * the spokes of an OVAL pad with two equal sizes run along its axes (without the switch: at 45 degrees, as for a
    pad of the shape circle).
A pad MAY STARVE when some number between its CLEAR spokes and CLEAR + UNSURE is at least 1 and below the minimum.
A place is refused when it makes things WORSE for a pad - one of the part, or one of a neighbour: a pad that
could not starve becomes one that may, or one that may becomes one that starves for certain (one spoke clear, none
unsure). The part's own pads are compared with the part ALONE (a fine-pitch pin between its neighbours has one way
out wherever the IC stands), a neighbour's pads with the board without the part.
NOT JUDGED are the pads a rule distance of the placement ties to a pad of their own net (`tie`; the plan of a placement
names them, pcbx.place.candidates.Plan.tied_pads): the supply pad of a decoupling capacitor and the pin it stands at
are joined by a track of their own, and the rule decides the place.

MEASURED against KiCad 9.0.6's fill, TOL 0.03 mm (pcbx/tests/test_place_thermal.py; probes in the report of B-506;
every fill made under the project's own rules, from a file loaded afresh - pcbx.place.placer.filled_copy):
  * (B-506, 2026-12-02) 19 filled boards the gate kept (482 pads with a thermal relief; inputs and results of six
    tier 1 place rows, esc_rev1, pw_foc_drive, pic_programmer): every one of the 26 pads KiCad's fill starves may
    starve here; of the 456 pads KiCad is content with, 43 may starve here (the price of cutting no polygon: a spoke
    that a hole only narrows is UNSURE); KiCad never counts fewer spokes than the CLEAR ones. NO LIST OF THOSE 19
    BOARDS WAS KEPT AND NINE ARE GONE - that count cannot be made again; B-500R's count of 2026-12-04 below (K-501's
    15 place rows as published and as the placement alone, the designers' two routed boards) stands in its place;
  * the 18 human layouts without their tracks, every zone of the designer kept (619 pads): 33 of 33 starved pads
    may starve here, 43 false alarms, never fewer than CLEAR. Of 821 positions of movable parts 65 are refused, 42
    of them for a pad KiCad's DRC names (23 false alarms, 2.8 % of the positions); where the finding is CLAIMED
    (no spoke unsure: 27) KiCad names the pad;
  * esc_rev1.place, block loop without the router, then KiCad's fill: 7 starved pads without this module, 1 with
    it - the input's own; 100 of 100 parts placed either way, the loop 184 s and 263 s, decoupling capacitors
    within their 1.0 mm 23 and 22 of 24.
KiCad counts MORE spokes than CLEAR + UNSURE in a few cases: the spoke of a neighbouring pad crosses the pad's ring.
B-506R (2026-12-03, the same instrument, one board a job; the jobs are named in the task's note):
  * 'never fewer than the CLEAR ones' did NOT hold on two shapes the boards above do not have: public_devobordo C4.2
    as K-501 placed it (2 CLEAR, 1 piece on the fill, named by KiCad and not seen here) - the rule JOINED above - and
    complex_hierarchy R205.2 / R305.2 (4 CLEAR, 3 spokes laid) - the axes of an oval pad above;
  * WITH THE SWITCH the 18 human layouts without their tracks count as before (619 pads, 33 of 33 seen, 43 false
    alarms, 65 of 821 positions refused, 42 of them for a pad KiCad names, claimed 27) - none of their pads has
    joined spokes;
  * WITH THE SWITCH the 15 place rows of K-501 this module judges, THE PLACEMENT ALONE (the published board without
    the tracks and vias of the run, filled by KiCad): 608 pads, KiCad's DRC names 16, 15 starved on the fill and
    every one may starve here, 50 false alarms, NO pad with fewer pieces on the fill than CLEAR; 11 of 821 positions
    refused, 8 of them for a pad KiCad names; two pads with joined spokes, both on public_devobordo (C4.2, C12.2);
  * WITHOUT THE SWITCH those 30 boards count pad by pad as with the file before B-506R: on the 15 placements 14 of
    the 15 starved pads are seen (not C4.2), three pads have fewer pieces on the fill than CLEAR (C4.2, R205.2,
    R305.2), 8 positions are refused, 5 of them for a pad KiCad names.
WHAT A RUN SAYS OF ITS PLACEMENT (pcbx.place.run `thermal_reliefs`; not behind the switch - it moves no part) is
`survey(alone=True)`: the board without the copper laid since the model was made. With the tracks of the blocks in
the survey a pad whose LAST spoke a track crosses has no spoke at all - no finding - although KiCad starves it on the
placement: public_rp2040_minimal U1.2 in K-501, tied to its capacitor by the plan, was not among the 14 tied pads the
run listed; the placement alone lists 15, and all 10 pads KiCad names there are among them (B-506R (3)).

Only asked where the project counts `starved_thermal` as an error and asks for 2 spokes or more, and a zone joins
pads by thermal reliefs (of the 18 benchmark boards not h743_fc - solid pours -, royalblue54l_feather - one spoke
asked -, video_4layer - a warning). NOT modelled BY THE COUNT OF DISTANCES: custom pads, rule areas a movable part
carries, islands the fill removes (KiCad then counts 0 spokes - no finding), ISLANDS THE FILL KEEPS (KiCad's DRC
leaves out a spoke into a piece of fill that joins ONE item of the net where the pad has another spoke that counts:
a pad with two CLEAR spokes of which one leads into such a piece is named by KiCad and not seen here - automation
U7.5 as K-501 published it, the island closed by the run's own tracks; CHECKER-V2, B-506R: automation U11.2, U30.2
and U26.2 have four pieces of which KiCad leaves one out), tracks (a track from the pad counts as a spoke for KiCad:
a manual spoke, pcbx.place.mend; on a ROUTED board the kind therefore refuses more than KiCad names - B-500R below
lifts that for the question without room), a corner between two spokes that the spokes of TWO neighbours cover only
together (JOINED asks each neighbouring pad alone; on the boards measured no pad has fewer pieces on the fill than
CLEAR).

B-500R (2026-12-04): THE EXACT COUNT, FOR THE QUESTION WITHOUT ROOM. The count above answers 'unsure' in a band of
0.03 mm round every clearance AND wherever a hole only narrows a spoke - and it has the spoke's end point at the edge
of the gap, where KiCad 9 tests a spoke at its FAR END: gap + 0.005 mm (the board's maximum error of an arc) + HALF
THE ZONE'S MINIMUM WIDTH beyond the pad's box (the 0.129 mm measured above for 0.25 mm are that far end, not copper
grown back). On the designers' ROUTED boards that band refused nine positions KiCad's own fill does not starve
(CHECKER-V, results/verify/B-500.md): a track or pad of another net takes 0.02 - 0.04 mm off ONE side of a spoke KiCad
lays and keeps (esc_rev1 C16.2, C26.2, C36.2, C37.2, and C2.2 - refused for C2 and for D17); a GND zone of a higher
priority with a SOLID connection covers a part of the pad (C33.2: three slivers of spokes left, C5.2: none - KiCad
takes that zone's outline out of the relief zone's FINISHED fill); a track's clearance touches the far corner of two
spokes of a round pad (multichannel_mixer C2.2 - a through-hole pad: on the front both its spokes lead into pour that
joins nothing else, and KiCad counts the two).
`exact_count` (at the end of this file; the comment there says step by step what KiCad does) cuts the pour round ONE
pad as KiCad cuts it and counts as KiCad's DRC counts: the pieces of fill on the pad's grown outline - less those in
a piece that joins one item of the net and nothing else, where the pad has another -, and the tracks from the pad
into the fill where the pieces are too few (KiCad's 'manual spokes'). `pieces(name)` gives it for a pad where it
stands. It is asked ONLY by the question without room (pcbx.place.legal with `margin` 0: a placement as it stands -
`refused(..., exact=True)`) and ONLY where a place would be refused: for a spoke that is UNSURE, or for a pad that
copper of its own net touches (a track from the pad is a spoke for KiCad; the count of distances does not know it).
The place is then refused only if the exact count starves the pad - as it is, OR with every hole and gap 0.01 mm
larger, OR 0.01 mm smaller (`BAND_MM`: KiCad draws arcs as segments and prunes with squared corners; where its verdict
hangs on a hair the refusal stays). It can turn a refusal into a legal place and nothing else: no place is refused
that was legal, no finding is claimed that was not, and A CALLER THAT WANTS ROOM - the placer's search asks with
`margin` 0.05 - GETS EVERY ANSWER AS BEFORE (the band of 'unsure' is the room of this kind; the exact count with room
is a question for the improvement loop). A place pcbx CHOOSES does not hang on 0.01 mm; a place a designer chose is
judged as KiCad judges it.
MEASURED 2026-12-04 FOR B-500R, ON ITS BYTES (what B-336 below changes in these numbers stands in B-336's note) against
KiCad 9.0.6's own fill and DRC (pcbx/tests/test_place_thermal.py; the jobs are named in
the task's note; KiCad's DRC is the judge, pad by pad and layer by layer): the designers' two routed boards and the
same without tracks, the 18 human layouts without tracks (15 judged), K-501's 15 place rows as published and their
placement alone - 49 filled boards, 2095 pads counted:
  * NO pad KiCad names is let pass by the exact count, and no refusal is lifted for one. Its number of pieces is
    KiCad's on 2071 of them; it starves 6 pads that KiCad does not name - there the refusal stays
    (automation R4.2, esc_rev1 U8.8, foc_g431 C37.1, foc_g431 U6.2, foc_g431 U8.8, public_rp2040_minimal U3.42);
  * esc_rev1 as the designer routed it: 24 positions refused by the distances, 1 without room - U3 (U3.4,
    KiCad's own finding). The nine are legal, and so are the positions whose pad has ONE piece of fill and the
    designer's track from the pad into the pour - KiCad names none of them. Without its tracks 25 -> 20, 20 of
    them for a pad KiCad names; multichannel_mixer routed 1 -> 0;
  * the 18 human layouts without their tracks (KiCad names 32 pads): 65 of 821 positions refused by the
    distances, 46 without room, 42 of them for a pad KiCad names as before (false alarms 23 -> 4); claimed 27,
    as before;
  * K-501's 15 place rows as published (618 pads, KiCad names 2): 29 -> 0; their placement alone (618 pads,
    KiCad names 16): 8 -> 5, 5 of them for a pad KiCad names as before.
WHAT THE EXACT COUNT DOES NOT HAVE: custom pads (no exact count where one of the pour stands in the window the count
needs - the refusal stays as the distances gave it), a zone drawn as several outlines, a TEXT on a copper layer
(B-336: the model has the box that holds it for certain, KiCad cuts round the letters - no exact count beside it;
complex_hierarchy P302.2 was counted 0 under such a box where KiCad's fill has four spokes), a zone KiCad fills with
a HATCH (B-336: every pour is cut here as a solid one - no exact count for such a zone and no claim; `_hatched` reads
the mode from the zone's own record, no board of the open set has one), and the
CUTS of KiCad's stored fill: its DRC counts every crossing of a cut that joins a hole to the outline, so its number is
above the copper on some pads and it names fewer (CHECKER-V2, B-506R: 126 of 1083 pads; automation R4.2 and foc_g431
C37.1 on the designers' placements, one piece of fill each, are not named) - there this count is the cautious side.

B-336 (2026-12-04): WHAT KICAD DOES THAT THE EXACT COUNT OF B-500R DID NOT HAVE. Found by asking KiCad for its PRINTED
count on all 49 boards (each filled board asked again with `min_resolved_spokes` 9, so that it prints a line for
every pad: 2272 pad entries - its line was the count's own on 2016, differed by the cuts of its stored outline alone
on 177, was the line of the count 0.01 mm larger or smaller on 69, and none of these on 10; no pad was lost by any of
them), and by scenes of three witnesses (the test file's, BUILDER-A's, CHECKER-V2's):
  * THE ISLANDS BESIDE A TRACK. KiCad adds a pad's manual spokes - its tracks into the fill - to the counted spokes
    FIRST and turns to the spokes into islands only when that sum is nothing. B-500R counted the island spokes
    wherever no spoke was counted and added the tracks to them: a pad whose every spoke of the fill leads into a
    piece that joins nothing else, with ONE track into the fill, has one spoke for KiCad and is named where the
    project asks for two - and was let pass (public_devobordo J3.13, multichannel_mixer J5.2 as K-501 published
    them: two tracks each, so neither was lost). `starved` and `_spokes` say it now, and the manual spokes are
    looked for wherever the counted ones are too few.
  * THE PRUNE DELETES WHAT IS TOO SMALL. After deflating the fill by half the minimum width KiCad deletes every
    piece of what is left that is smaller than the zone's minimum width in both directions, and inflates the rest:
    a pocket of pour that the prune's circle only just fits into leaves no copper at all (pw_foc_drive C2.2 as
    published: the count had a blob there and a track ending on it as a manual spoke - 2 + 2 against KiCad's
    'actual 3'). `_pruned` does it now.
  * A MANUAL SPOKE ENDS ON KICAD'S FINISHED FILL: on no pocket the prune deletes, and on no piece KiCad's filler
    takes out. The filler keeps a piece of fill only where its copper leads to a PAD of the net: a piece that joins
    nothing goes, and so does one that only a track without a pad joins (CHECKER-V2's scene; no board of the 49). A
    track of the pad's own layer joins the piece it ends on to the pad. For a track of ANOTHER layer (on the back,
    from a drilled pad) the count must SEE a pad of the net on the piece under its far end - in the window round
    that end, or in one four times as wide - or a via at the end. With ONE spoke of the fill and such a track over
    a piece that joins nothing B-500R had two spokes where KiCad has 'actual 1': a refusal lifted for a pad KiCad
    names.
  * WHERE THE PRUNE HANGS ON A HAIR. A spoke exactly as wide as the zone's minimum width (KiCad makes a spoke no
    wider than its pad: public_rp2040_minimal U3) is a sliver of 0.002 mm after deflating; KiCad keeps it where it
    stays joined to the rest and deletes it where it comes off as a piece of its own - of U3.42's two mirrored stubs
    it keeps one (3 by the count, 'actual 2' by KiCad). That cannot be told, so the count as it is is made once more
    with the prune `HAIR_MM` wider; KiCad's fill may have any count between the two, and where KiCad would name the
    pad for one of them and not for another its verdict HANGS ON A HAIR: `pieces` says "sure": False and no refusal
    is lifted on it.
  * THE COUNT DOES NOT GUESS WHAT THE FILLER KEEPS (the coordinator's rule of 2026-12-04 04:56). Where a manual
    spoke's far end lies on a piece that only tracks, vias or another zone's fill join, or that goes on beyond the
    wider window with no pad seen on it, or where the pour round that end cannot be cut, the track may be a spoke
    or not; and so may a stub of pour that crosses the pad's grown outline without touching the pad and that no pad
    is seen on. Where KiCad's verdict differs between the two, the count returned is the one KiCad would name the pad
    for and `pieces` says "sure": False.
  AND: a border case - within the band, on the prune's hair, or on copper the count cannot see that KiCad keeps - is
  refused WITHOUT a claim (until then a refusal the distances were sure of kept its claim of KiCad's finding); where
  the tracks on a pad cannot be read no exact count is made (with the island rule 'no manual spoke' is not the
  cautious side any more).
  STILL NOT IN IT: the cuts of KiCad's stored outline, as before.

B-339 (2026-12-04): TWO AREAS THAT TAKE THE FLANKS OF A SPOKE. The count of distances called a spoke BLOCKED when its
end point lay in the zone and both ends of its cross-section half-way through the gap lay outside it - without a look
at the middle. Where ONE area lies across the spoke that is right; where two rule areas without a pour (or the zone's
own edges) take the two flanks and leave pour between them, KiCad cuts the flanks off and lays the middle when it
is as wide as the zone's minimum width (CHECKER-V2's scene at B-336's stamp: a spoke of 0.4 mm cut to 0.25 mm in a
zone of 0.25 mm - the pad's only spoke, KiCad's finding 'actual 1'; and with one track under a project minimum of
three, 'actual 2'). The pad then had no spoke at all for this module, was not judged, and the kind accepted a place
KiCad names - the exact count, which says what KiCad says there, was never asked. NOW (`middle_stands`, asked in
`Thermal._area` and nowhere else): such a spoke is UNSURE where the strip of pour between the flanks is wider than
the minimum width less the band - refused with room like every unsure spoke, and counted exactly where a part
stands (a spoke cut to 0.24 mm, which KiCad does not lay, is unsure too and the exact count lets its place pass);
a narrower strip is blocked as before.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from shapely.geometry import Point, Polygon
from shapely.ops import linemerge
from shapely.strtree import STRtree

from .. import geom

TYPE = "starved_thermal"
TOL_MM = 0.03                 # the band of "unsure" on both sides of a clearance (measured: see the module text)
END_MM = 0.001                # KiCad: the end point of a spoke lies this far beyond the thermal gap
CLEAR, UNSURE, BLOCKED = 2, 1, 0
STATE_NAME = {CLEAR: "clear", UNSURE: "unsure", BLOCKED: "blocked"}
PAIRS = ((0, 2), (0, 3), (1, 2), (1, 3))        # the spokes of a pad that stand at a right angle to each other (B-506R)
ALONE = -2                                      # `Thermal._state_of`: the key of the states of the placement alone
# The switch of task B-506R (pcbx.improve; off by default): THE PIECES OF FILL, NOT THE SPOKES - the rule JOINED and the
# axes of an oval pad with two equal sizes (module text). Both change which places are refused, so a run with it places
# parts otherwise (K-501's public_devobordo.place: C4, C11 and C12 stand where C4.2 keeps one piece). Without it every
# pad is counted as before, number for number. NOT behind it: `survey(alone=True)` - what a run SAYS moves no part.
PIECES = "L-738"


def pieces_on() -> bool:
    """Is the switch PIECES on? ASKED ONLY WHERE IT CAN CHANGE A NUMBER - a neighbour's spoke covers the corner between
    two spokes of a pad, or a pad is oval with two equal sizes: a run it cannot touch does not name it (pcbx.improve
    `used`, run.json `improvements`)."""
    from .. import improve
    return improve.on(PIECES)


# ============================================================================================= what the file says
def _setting(node, name: str) -> Optional[float]:
    if node is None:
        return None
    try:
        value = node.value(name)
        return None if value is None else float(value)
    except (AttributeError, TypeError, ValueError):
        return None


def connection_of(pad, zone) -> str:
    """'thermal' | 'solid' | 'none' - how the zone joins a pad of its net: the pad's own `zone_connect`, else its
    footprint's, else the zone's `connect_pads` (KiCad: 0 none, 1 thermal relief, 2 solid, 3 thermal relief for
    through-hole pads only)."""
    for node in (getattr(pad, "node", None), getattr(pad.fp, "node", None)):
        value = _setting(node, "zone_connect")
        if value is not None:
            return {0: "none", 1: "thermal", 2: "solid"}.get(int(value), "thermal" if pad.kind == "thru_hole" else "solid")
    mode = zone.connect_pads
    if mode in ("", "thermal", None):
        return "thermal"
    if mode == "yes":
        return "solid"
    if mode == "thru_hole_only":
        return "thermal" if pad.kind == "thru_hole" else "solid"
    return "none"


def zone_area(zone):
    """The area a zone is drawn over: its first ring without the others (KiCad's ZONE::AddPolygon: the first polygon is
    the outline, every further one a cut-out). pcbx.board's `Zone.outline` is the UNION of the rings - right for
    all zones of the benchmark but one (public_rp2040_minimal: +3V3 on F.Cu, 2550 mm2 drawn, 1564 mm2 without its
    two cut-outs)."""
    rings = [ring for ring in zone.outline_pts if len(ring) >= 3]
    if len(rings) < 2 or getattr(zone, "_fp", None) is not None:
        return zone.outline
    area = Polygon(rings[0]).buffer(0)
    for ring in rings[1:]:
        area = area.difference(Polygon(ring).buffer(0))
    return area


def _kicad_inside(points: Sequence[Tuple[int, int]], x: int, y: int) -> bool:
    """KiCad's SHAPE_LINE_CHAIN::PointInside (accuracy <= 1) on integer nanometres: a ray in +x; an edge counts when
    exactly one of its ends has y >= the point's y and the point lies left of it. A point ON an edge is in or out by
    this rule alone - two pads at one place hold each other's end point for the spokes that point to -x and +y only
    (measured: public_devobordo J1.A12 / J1.B1 keep two spokes, J1.A1 / J1.B12 one)."""
    inside = False
    count = len(points)
    for index in range(count):
        x1, y1 = points[index]
        x2, y2 = points[(index + 1) % count]
        if y1 == y2 or (y1 >= y) == (y2 >= y):
            continue
        across = (x2 - x1) * (y - y1)                 # KiCad: rescale(diff.x, pt.y - p1.y, diff.y), rounded
        height = y2 - y1
        if height < 0:
            across, height = -across, -height
        reached = (2 * across + height) // (2 * height) if across >= 0 else -((-2 * across + height) // (2 * height))
        if x - x1 < reached:
            inside = not inside
    return inside


def _nm(point) -> Tuple[int, int]:
    return int(round(point[0] * 1e6)), int(round(point[1] * 1e6))


class Frames:
    """The four spokes of one pad on one layer as plain geometry, in the coordinates the pad was in when they were
    built (a Shape: the part at (0, 0); the scene: the board)."""
    __slots__ = ("corridor", "end_area", "end", "across", "strip", "gap", "width", "hull", "body", "corner", "ring", "_cover",
                 "kicad")

    def moved(self, dx: float, dy: float, spokes_only: bool = False) -> "Frames":
        """The frames at another place. `spokes_only`: without the copper of the laid spokes and the corners between
        them (`body`, `corner`, `ring` - B-506R; they are None then): for `_mutual` alone, which reads `end` and
        `strip` - asked once per place and pad in `_neighbours_refuse`, where moving them cost a tenth of the
        placer's search and changed nothing."""
        from shapely import affinity
        out = Frames()
        out.corridor = np.array([affinity.translate(shape, dx, dy) for shape in self.corridor], dtype=object)
        out.end_area = np.array([affinity.translate(shape, dx, dy) for shape in self.end_area], dtype=object)
        out.end = self.end + np.array([dx, dy])
        out.across = self.across + np.array([dx, dy])
        out.strip = [[(x + dx, y + dy) for x, y in ring] for ring in self.strip]
        out.gap, out.width = self.gap, self.width
        out.kicad = self.kicad
        x0, y0, x1, y1 = self.hull
        out.hull = (x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        if spokes_only:
            out.body, out.corner, out.ring, out._cover = None, None, None, None
            return out
        out.body = np.array([affinity.translate(shape, dx, dy) for shape in self.body], dtype=object)
        out.corner = [None if shape is None else affinity.translate(shape, dx, dy) for shape in self.corner]
        x0, y0, x1, y1 = self.ring
        out.ring = (x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        out._cover = None
        return out

    def cover(self, tol: float):
        """The copper of the four spokes as KiCad's fill has them where they are laid (`body`), grown by `tol`, as ONE
        shape: what this pad's spokes may cover of a NEIGHBOUR's grown outline (`joined_by`)."""
        if self._cover is None or self._cover[0] != tol:
            self._cover = (tol, shapely.union_all(shapely.buffer(self.body, tol, quad_segs=4)))
        return self._cover[1]


def frames_of(pad, gap: float, width: float, reach: float, angle: Optional[float] = None) -> Frames:
    """The spokes KiCad builds for `pad` where the board model has it now. `reach`: how far beyond the end point the
    pour must stand (the zone's minimum width). `angle`: the pad's own spoke angle, when its file has one."""
    x0, y0, x1, y1 = pad.local_shape().bounds
    half_x, half_y = (x1 - x0) / 2.0, (y1 - y0) / 2.0
    middle = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
    # KiCad's default angle is 45 degrees for a pad of the shape CIRCLE and 90 for every other - an OVAL pad with two
    # equal sizes has its spokes along its axes (B-506R, measured on complex_hierarchy: R205.2 and R305.2, oval
    # 1.4 x 1.4 mm - the fill has the three spokes to the west, north and south; this module had them at 45 degrees
    # and was 'sure' of four)
    round_pad = pad.shape == "circle" or (pad.shape == "oval" and abs(pad.w - pad.h) < 1e-9)
    along = round_pad and pad.shape != "circle" and angle is None and pieces_on()      # behind the switch: the oval's own axes
    turn = (45.0 if round_pad and not along else 90.0) if angle is None else angle
    turn %= 90.0
    if pad.fp.mirror:
        middle = (middle[0], -middle[1])
    mx, my = geom.rot(middle[0], middle[1], pad.angle)
    cx, cy = pad.pos[0] + mx, pad.pos[1] + my
    frames = Frames()
    corridors, ends, points, across, strips, bodies = [], [], [], [], [], []
    for dx, dy, half in ((1, 0, half_x), (-1, 0, half_x), (0, 1, half_y), (0, -1, half_y)):
        if turn:
            half = half_x if round_pad else min(half_x, half_y)
        ux, uy = geom.rot(dx, dy, pad.angle + turn)
        vx, vy = -uy, ux

        def at(along: float, side: float = 0.0) -> Tuple[float, float]:
            return cx + ux * along + vx * side, cy + uy * along + vy * side

        far = half + gap + END_MM
        corridors.append(Polygon([at(half, width / 2.0), at(half, -width / 2.0), at(far + reach, -width / 2.0),
                                  at(far + reach, width / 2.0)]))
        ends.append(Polygon([at(far, reach / 2.0), at(far, -reach / 2.0), at(far + reach, -reach / 2.0),
                             at(far + reach, reach / 2.0)]))
        points.append(at(far))
        across.append([at(half + gap / 2.0, width / 2.0), at(half + gap / 2.0, -width / 2.0)])
        strips.append([at(0.0, width / 2.0), at(0.0, -width / 2.0), at(far, -width / 2.0), at(far, 0.0), at(far, width / 2.0)])
        bodies.append(Polygon([at(0.0, width / 2.0), at(0.0, -width / 2.0), at(far + reach / 2.0, -width / 2.0),
                               at(far + reach / 2.0, width / 2.0)]))
    frames.corridor = np.array(corridors, dtype=object)
    frames.end_area = np.array(ends, dtype=object)
    frames.end = np.array(points, dtype=float)
    frames.across = np.array(across, dtype=float)
    frames.strip = strips
    frames.gap, frames.width = gap, width
    bounds = shapely.bounds(frames.corridor)
    frames.hull = (float(bounds[:, 0].min()), float(bounds[:, 1].min()), float(bounds[:, 2].max()), float(bounds[:, 3].max()))
    # B-506R: KiCad's DRC grows the pad's outline by half the gap and counts the PIECES of fill that cross it. The
    # stretch of that outline between two spokes at a right angle (PAIRS) is `corner`: copper of the same net that
    # covers it - the spoke of a neighbouring pad - makes the two spokes one piece. `body`: the copper of a laid
    # spoke in KiCad's fill - as wide as the spoke, from the pad's centre to HALF THE MINIMUM WIDTH beyond its end
    # point (the fill is built shrunk by that much and grown again: measured on public_devobordo, KiCad 9.0.6 - the
    # free end of a spoke of 0.5 mm stands 0.129 mm beyond its end point, its corners rounded)
    frames.body = np.array(bodies, dtype=object)
    frames.corner = [None, None, None, None]
    frames.ring = frames.hull
    frames._cover = None
    # B-500R: are these the spokes KiCad builds (`spokes_as_laid`)? 0.0: yes. 45.0: KiCad's stand a further 45 degrees
    # round the centre - an oval pad with two equal sizes, counted here at 45 degrees as before B-506R (the switch above
    # is off). None: not known - a spoke angle of its own on a pad that is not round (KiCad ends such a spoke where it
    # leaves the pad's box)
    frames.kicad = 45.0 if (round_pad and pad.shape != "circle" and angle is None and not along) \
        else (None if (turn and not round_pad) else 0.0)
    try:
        outline = pad.polygon()
        if outline is not None and not outline.is_empty:
            grown = outline.buffer(gap / 2.0, 16).exterior
            frames.ring = tuple(float(value) for value in grown.bounds)
            rest = grown.difference(shapely.union_all(frames.body))
            lines = [part for part in getattr(rest, "geoms", [rest])
                     if part.geom_type in ("LineString", "LinearRing") and part.length > 1e-6]
            merged = linemerge(lines) if len(lines) > 1 else (lines[0] if lines else None)
            for part in (getattr(merged, "geoms", [merged]) if merged is not None else []):
                touched = tuple(index for index in range(4) if part.distance(frames.body[index]) < 1e-6)
                if touched in PAIRS:
                    where = PAIRS.index(touched)
                    frames.corner[where] = part if frames.corner[where] is None else frames.corner[where].union(part)
    except Exception:                                       # a pad whose outline cannot be grown: no corner is judged
        frames.corner = [None, None, None, None]
    return frames


def joined_by(mine: Frames, theirs: Frames, tol: float, dxs=None, dys=None, their_dxs=None, their_dys=None) -> np.ndarray:
    """B-506R: bool (places, 4) - for each of PAIRS, do the spokes of the pad `theirs` (another pad of the same pour, as
    KiCad's fill has them where they are laid: `Frames.body`) cover the WHOLE stretch of `mine`'s grown outline between
    the two spokes, within `tol`? Then KiCad's fill has ONE piece of copper on that outline where the two spokes cross it,
    and its DRC counts one spoke, not two (measured: K-501's public_devobordo.place, C4.2 with C12.2 0.38 mm away -
    'zone min spoke count 2; actual 1'). Whether that spoke of the neighbour is laid is not asked: a pad that MAY lose
    a piece this way is a border case.
    `dxs`, `dys`: where `mine` stands at each place (its frames are translated by them; `theirs` stands still) - or
    `their_dxs`, `their_dys`: where `theirs` stands at each place (`mine` stands still). Neither: one place."""
    if dxs is not None:
        shifts = (-np.asarray(dxs, dtype=float), -np.asarray(dys, dtype=float))       # the neighbour is moved the other way
    elif their_dxs is not None:
        shifts = (np.asarray(their_dxs, dtype=float), np.asarray(their_dys, dtype=float))
    else:
        shifts = (np.zeros(1), np.zeros(1))
    count = len(shifts[0])
    out = np.zeros((count, 4), dtype=bool)
    if not count or all(corner is None for corner in mine.corner):
        return out
    mx0, my0, mx1, my1 = mine.ring
    tx0, ty0, tx1, ty1 = theirs.hull
    near = ((tx0 + shifts[0] <= mx1 + tol) & (tx1 + shifts[0] >= mx0 - tol) &
            (ty0 + shifts[1] <= my1 + tol) & (ty1 + shifts[1] >= my0 - tol))
    rows = np.nonzero(near)[0]
    if not rows.size:
        return out
    moved = _moved(theirs.cover(tol), shifts[0][rows], shifts[1][rows])
    for where, corner in enumerate(mine.corner):
        if corner is not None:
            out[rows, where] = shapely.covers(moved, corner)
    return out


def join(state: np.ndarray, joined: np.ndarray) -> None:
    """B-506R: `state` (places, 4 codes), `joined` (places, 4 bools for PAIRS). Two spokes at a right angle whose corner
    a neighbour's spoke may cover are ONE piece of fill on the pad's grown outline when both are laid. What the model
    is SURE of is the FEWEST pieces there can be: every CLEAR spoke is laid, an UNSURE one may be - and may be the
    bridge between two CLEAR ones (three spokes in a row, the middle one narrowed by a hole: one piece if it is laid,
    two if it is not). As many of the CLEAR spokes stay CLEAR as there are pieces at least, the others become UNSURE;
    what the model holds possible stays the number of spokes."""
    for row in np.nonzero(joined.any(axis=1))[0]:
        sure = [index for index in range(4) if state[row, index] == CLEAR]
        if len(sure) < 2:
            continue
        maybe = [index for index in range(4) if state[row, index] == UNSURE]
        pairs = [PAIRS[where] for where in range(4) if joined[row, where]]
        fewest = None
        for chosen in range(1 << len(maybe)):                 # which of the unsure spokes are laid
            laid = set(sure) | {maybe[bit] for bit in range(len(maybe)) if chosen >> bit & 1}
            lead = {index: index for index in laid}
            for first, second in pairs:
                if first in laid and second in laid and lead[first] != lead[second]:
                    low, high = sorted((lead[first], lead[second]))
                    lead = {index: (low if value == high else value) for index, value in lead.items()}
            pieces = len(set(lead.values()))
            if fewest is None or pieces < fewest[0]:
                fewest = (pieces, lead)
        kept = set()                                          # one CLEAR spoke stays CLEAR for each piece
        for index in sure:
            if fewest[1][index] in kept:
                state[row, index] = UNSURE
            else:
                kept.add(fewest[1][index])


def _mutual(mine: Frames, index: int, theirs: Frames, shift: Tuple[float, float] = (0.0, 0.0)) -> bool:
    """KiCad lays two spokes that hold each other's end point, whatever the pour's body says (two pads of one net
    that face each other: the pins of an IC, two capacitors end to end). `shift`: where `mine` stands, when its
    frames were built with the part at (0, 0)."""
    dx, dy = shift
    end = _nm((mine.end[index][0] + dx, mine.end[index][1] + dy))
    own_ring = [_nm((x + dx, y + dy)) for x, y in mine.strip[index]]
    for other in range(4):
        ring = [_nm(point) for point in theirs.strip[other]]
        if _kicad_inside(ring, *end) and _kicad_inside(own_ring, *_nm(theirs.end[other])):
            return True
    return False


# ============================================================================================= one zone on one layer
class ZoneLayer:
    __slots__ = ("index", "zone", "layer", "bit", "net", "base", "width_min", "gap", "bridge", "sure", "most", "box",
                 "_limits", "_roles")

    def __init__(self, index: int, zone, layer: str, bit: int, area, tol: float):
        self.index, self.zone, self.layer, self.bit = index, zone, layer, bit
        self.net = zone.net
        self.base = float(zone.clearance or 0.0)
        self.width_min = float(zone.min_thickness or 0.0)
        self.gap = float(zone.thermal_gap or 0.0) or 0.5
        self.bridge = float(zone.thermal_bridge or 0.0) or 0.5
        self.sure = area.buffer(-tol)                 # where the pour stands for certain
        self.most = area.buffer(tol)                  # outside this it does not
        shapely.prepare(self.sure)
        shapely.prepare(self.most)
        self.box = area.bounds
        self._limits: Dict[tuple, float] = {}
        self._roles: Dict[int, tuple] = {}             # id of a board pad -> what its file says (`said`)

    @property
    def reach(self) -> float:
        return max(self.width_min, 2.0 * END_MM)

    def limit(self, model, net: str, kind: str = "Pad", override: float = 0.0) -> float:
        """The clearance the pour keeps to copper of another net: the zone's own, or the rules' when that is more."""
        key = (net, kind, round(float(override or 0.0), 4))
        value = self._limits.get(key)
        if value is None:
            rules = model.rules
            asked = rules.clearance(self.net, net, self.layer, type_a="Zone", type_b=kind,
                                    override_b=float(override) if override else None) if rules is not None else 0.0
            value = max(self.base, float(asked))
            self._limits[key] = value
        return value

    def said(self, pad) -> Tuple[str, float, float, Optional[float]]:
        """(how the zone joins the pad, thermal gap, spoke width, spoke angle or None) as the file says - read once
        per pad (the pad's own settings, else the zone's)."""
        kept = self._roles.get(id(pad))
        if kept is None:
            node = getattr(pad, "node", None)
            kept = (connection_of(pad, self.zone),
                    _setting(node, "thermal_gap") or self.gap,
                    _setting(node, "thermal_bridge_width") or self.bridge,
                    _setting(node, "thermal_bridge_angle"))
            self._roles[id(pad)] = kept
        return kept

    def frames_for(self, pad) -> Optional[Frames]:
        """The spokes of a pad of this zone's net on this layer, or None: another net, no copper on the layer, not a
        thermal relief, a custom pad, or a spoke narrower than the zone's minimum width (KiCad lays none)."""
        if not self.net or pad.net != self.net or self.layer not in pad.copper_layers or pad.shape == "custom":
            return None
        how, gap, bridge, angle = self.said(pad)
        if how != "thermal":
            return None
        width = min(bridge, min(float(pad.w), float(pad.h)))
        if width < self.width_min - 1e-9:
            return None
        return frames_of(pad, gap, width, self.reach, angle)

    def role(self, model, pad, override: float = 0.0) -> Tuple[str, float]:
        """What a pad with copper on this layer is to the pour: ('clear', distance) - the pour keeps that distance;
        ('gap', distance) - a pad the pour joins by a thermal relief: its gap; ('', 0) - joined solid."""
        if not self.net or pad.net != self.net:
            return "clear", self.limit(model, pad.net or "", "Pad", override)
        how, gap, _bridge, _angle = self.said(pad)
        if how == "thermal":
            return "gap", gap
        if how == "none":
            return "clear", self.base
        return "", 0.0


# ============================================================================================= the judgement of spokes
def _effects(state: np.ndarray, rows: np.ndarray, frames: Frames, shapes: np.ndarray, kinds: np.ndarray,
             limits: np.ndarray, tol: float, held=None) -> None:
    """Lower `state[rows, 0..3]` by what the obstacles do to the four spokes. `shapes[i]` is an obstacle in the
    coordinates of `frames`, `kinds[i]` True for copper the pour keeps `limits[i]` away from, False for the gap of
    another thermal pad of the net (`limits[i]`: that gap). `held(spoke, positions)` -> bool array: the gaps that do
    NOT stop that spoke, because it and a spoke of that pad hold each other's end point."""
    if not len(rows):
        return
    for index in range(4):
        end = Point(frames.end[index])
        # ---- clearance holes: the whole corridor counts
        chosen = np.nonzero(kinds)[0]
        if chosen.size:
            near = shapely.distance(shapes[chosen], frames.corridor[index]) < limits[chosen] + tol
            chosen = chosen[near]
        if chosen.size:
            hole = limits[chosen] - tol
            blocked = shapely.distance(shapes[chosen], end) <= hole
            first = shapely.distance(shapes[chosen], Point(frames.across[index][0])) <= hole
            second = shapely.distance(shapes[chosen], Point(frames.across[index][1])) <= hole
            code = np.where(blocked | (first & second), BLOCKED, UNSURE)
            np.minimum.at(state[:, index], rows[chosen], code)
        # ---- the gaps of other thermal pads: only where the pour must stand
        chosen = np.nonzero(~kinds)[0]
        if chosen.size:
            near = shapely.distance(shapes[chosen], frames.end_area[index]) < limits[chosen] + tol
            chosen = chosen[near]
        if chosen.size and held is not None:
            chosen = chosen[~held(index, chosen)]
        if chosen.size:
            code = np.where(shapely.distance(shapes[chosen], end) <= limits[chosen] - tol, BLOCKED, UNSURE)
            np.minimum.at(state[:, index], rows[chosen], code)


def middle_on() -> bool:
    """B-339: is the judgement of `middle_stands` in force? YES - it is plain code. THIS IS THE ONE PLACE A SWITCH
    WOULD TAKE (the coordinator's ruling of 2026-12-04 09:29: in force if the probe table on the 15 place rows shows
    no part whose answers differ and the six tier 1 place rows are the tree's byte for byte; if one row's answers
    differ it goes behind a switch of pcbx.improve, off by default - asked here, and nothing else of the repair
    changes: with False every spoke is judged as before B-339, number for number).
    ASKED ONLY WHERE IT CHANGES AN ANSWER (`Thermal._area`: a strip stands between two flanks) - a scene without
    such a spoke never asks it, so a switch here would not be named by a run it cannot touch."""
    return True


def middle_stands(layer: ZoneLayer, frames: Frames, index: int, xs: np.ndarray, ys: np.ndarray, tol: float) -> np.ndarray:
    """B-339 (2026-12-04; CHECKER-V2's cells s3_hair_m0 and s2_hair_m1 at B-336's stamp): bool per place - the spoke
    `index` of `frames`, moved to (xs, ys), has its end point in the zone and BOTH flanks of its cross-section
    half-way through the gap outside it: does pour stand BETWEEN the flanks that KiCad's fill may keep?
    KiCad cuts what lies outside the zone off the spoke and prunes the rest to the zone's minimum width (it deflates
    by half that width less 0.001 mm): a middle strip at least 0.002 mm narrower than the minimum width goes, a
    wider one stays - a spoke cut to 0.25 mm in a zone of 0.25 mm is laid ('actual 1' where it is the pad's only
    one: a starved relief), one cut to 0.24 mm is not. The count of distances had both for 'blocked': the pad had no
    spoke at all, was not judged, and a pad KiCad names passed - the exact count was never asked.
    HERE: the cross-section is cut with the zone's area grown by the band (`layer.most`); its longest piece is the
    strip of pour between the flanks, grown by `tol` at either end. True where that strip is wider than the zone's
    minimum width less the band (the piece longer than minimum width + tol): the spoke is UNSURE - a place with room
    is refused as for every unsure spoke, and where a part stands the exact count is asked (`refused(..., exact=True)`
    asks it for an unsure spoke: it lays the strip of 0.25 mm and not the one of 0.24). False: no strip KiCad could
    keep - blocked, as before (one area across the whole spoke; two that leave less than the band)."""
    (ax, ay), (bx, by) = frames.across[index]
    longest = np.zeros(len(xs))
    if not len(xs):
        return longest > 0.0
    starts = np.column_stack([np.asarray(xs, dtype=float) + ax, np.asarray(ys, dtype=float) + ay])
    ends = np.column_stack([np.asarray(xs, dtype=float) + bx, np.asarray(ys, dtype=float) + by])
    pieces = shapely.intersection(shapely.linestrings(np.stack([starts, ends], axis=1)), layer.most)
    parts, place = shapely.get_parts(pieces, return_index=True)        # a cross-section may meet the zone in pieces
    if len(parts):
        np.maximum.at(longest, place, shapely.length(parts))
    return longest > layer.width_min + tol


def may_starve(sure, unsure, minimum: int):
    """Some count between `sure` and `sure + unsure` is at least 1 and below the minimum."""
    return (sure < minimum) & (sure + unsure >= 1)


def risk(sure, unsure, minimum: int):
    """0: the pad cannot starve; 1: it may; 2: it starves as far as distances can tell - at least one spoke for
    certain and, with every unsure one, still fewer than the minimum. (Numbers or arrays.)"""
    may = (sure < minimum) & (sure + unsure >= 1)
    certain = (sure >= 1) & (sure + unsure < minimum)
    return may * 1 + certain * 1


class Thermal:
    """The thermal reliefs of one placement model."""

    def __init__(self, model, layers: List[ZoneLayer], minimum: int, tol: float = TOL_MM):
        self.model, self.layers, self.minimum, self.tol = model, layers, int(minimum), float(tol)
        self.nets = {layer.net for layer in layers}
        self.reach = max(layer.gap + layer.reach + layer.bridge for layer in layers) + 1.0
        self.tied: set = set()                         # (ref, pad number): pads joined by a track of their own (`tie`)
        # the tracks and vias the board came with (their ids): what `survey(alone=True)` keeps as obstacles (B-506R)
        self.input_copper: set = {str(item.uuid) for item in list(model.board.tracks) + list(model.board.vias)}
        self._part_frames: Dict[str, tuple] = {}       # ref -> (pose, [(pad index, zone layer, Frames)])
        self._pad_frames: Dict[tuple, tuple] = {}      # (id of a board pad, zone layer) -> (where it stands, Frames)
        self._scene_key = None
        self._neighbours = None
        self._rounds: Dict[int, dict] = {}             # zone layer -> what the exact count needs of it (`_round`, B-500R)
        self._zone_layers: Optional[dict] = None       # (id of a zone, layer name) -> its ZoneLayer (`_layer_of`)
        # KiCad's greatest error of an arc drawn as segments (board setup): a spoke ends that much + half the zone's
        # minimum width beyond the thermal gap (`exact_count`)
        self.max_error = MAX_ERROR_MM
        if model.rules is not None:
            self.max_error = float(model.rules.minima.get("max_error", MAX_ERROR_MM) or MAX_ERROR_MM)
        self.exact_asked = 0                           # B-500R: how often a refusal was counted exactly (`_starves`) ...
        self.exact_cleared = 0                         # ... how often the pad was not starved - the refusal lifted ...
        self.exact_close = 0                           # ... and how often only the band kept it (a border case)

    # ------------------------------------------------------------------ construction
    @classmethod
    def of(cls, model, tol: float = TOL_MM) -> Optional["Thermal"]:
        """None unless the project counts `starved_thermal` as an error (KiCad's default), asks for two spokes or
        more, and the board has a zone that joins pads by thermal reliefs."""
        if str(model.severities.get(TYPE, "error")).lower() != "error":
            return None
        minimum = 2
        if model.rules is not None:
            minimum = int(model.rules.minima.get("min_resolved_spokes", 2) or 0)
        if minimum < 2 or model.outline is None:
            return None
        inside = model.outline.buffer(-model.edge_clearance) if model.edge_clearance > 0 else model.outline
        zones = [zone for zone in model.board.copper_zones if getattr(zone, "_fp", None) is None]
        layers: List[ZoneLayer] = []
        for zone in zones:
            if not zone.net:
                continue
            for layer in zone.layers:
                bit = model.layer_bit.get(layer)
                if not bit:
                    continue
                area = zone_area(zone).intersection(inside)
                for keepout in model.board.keepouts:
                    owner = keepout.footprint or ""
                    if owner and owner in model.parts and not model.parts[owner].fixed:
                        continue
                    if layer in keepout.active_layers and (keepout.keepout or {}).get("copperpour") == "not_allowed":
                        area = area.difference(keepout.outline)
                # the zones that take copper from this one (KiCad's zone filler): a zone of ANOTHER net with a higher
                # priority - or the same priority and the greater id - keeps its clearance round its copper (its drawn
                # area stands in for its fill here); a zone of the SAME net with a higher priority owns its outline
                for other in zones:
                    if other is zone or layer not in other.layers:
                        continue
                    mine, theirs = int(zone.priority or 0), int(other.priority or 0)
                    if other.net == zone.net:
                        if theirs > mine:
                            area = area.difference(zone_area(other))
                    elif theirs > mine or (theirs == mine and str(other.uuid) > str(zone.uuid)):
                        distance = max(float(zone.clearance or 0.0), float(other.clearance or 0.0))
                        if model.rules is not None:
                            distance = max(distance, float(model.rules.clearance(zone.net, other.net or "", layer,
                                                                                  type_a="Zone", type_b="Zone")))
                        area = area.difference(zone_area(other).buffer(distance))
                if not area.is_empty:
                    layers.append(ZoneLayer(len(layers), zone, layer, bit, area, tol))
        if not layers:
            return None
        # a zone that joins nothing by a thermal relief needs no question
        joined = any(layer.layer in pad.copper_layers and connection_of(pad, layer.zone) == "thermal"
                     for layer in layers for pad in model.board.pads(layer.net))
        return cls(model, layers, minimum, tol) if joined else None

    def tie(self, pads) -> None:
        """`pads`: {(ref, pad number)} - pads that a rule distance of the placement ties to a pad of their own net on
        another part, BOTH ends: the supply pad of a decoupling capacitor and the supply pins it may stand at (1.0 mm),
        a crystal's leg and its pin, a snubber and its FET ... Such a pad is joined to its partner by a short track of
        its own - the connection the rule is about, which KiCad counts as a spoke - and where it stands is decided by
        that rule: it is not judged, neither for the places of its own part nor as a neighbour of another. (The plan
        of a placement says which, pcbx.place.candidates.Plan.tied_pads; without a plan every pad is judged.) Measured on
        public_rp2040_minimal, whose +3V3 pour lies on the component side: with these pads judged one supply pin of
        twelve found no capacitor within 1.0 mm, and the controller itself stood 'illegally' between its own
        capacitors (CASE-054)."""
        self.tied = {(str(ref), str(number)) for ref, number in pads}

    # ------------------------------------------------------------------ the spokes of a part where it stands
    def _frames_of_part(self, part) -> List[tuple]:
        """[(pad index, zone layer, Frames in board coordinates, what the part alone does to the four spokes, which
        pairs of spokes another pad of the part joins - `joined_by`)] of a part where the model has it now - from the
        templates of its Shape, moved to its place; kept until it moves."""
        kept = self._part_frames.get(part.ref)
        pose = part.pose
        if kept is None or kept[0] != pose:
            shape = self.model.shape(part.ref)         # the part at (0, 0), as it is turned now
            x, y = float(part.fp.x), float(part.fp.y)
            found = [(entry["index"], entry["layer"], entry["frames"].moved(x, y) if x or y else entry["frames"], entry["alone"],
                      entry.get("joined", _NO_JOIN))
                     for entry in shape.thermal]
            kept = (pose, found)
            self._part_frames[part.ref] = kept
        return kept[1]

    def templates(self, part, fp, dx: float = 0.0, dy: float = 0.0) -> List[dict]:
        """For a Shape (the footprint `fp` as the board model has it now, shifted by (dx, dy) so that the part is at
        (0, 0)): its pads with a thermal relief, each with its spokes and what the part ALONE does to them:
        [{"pad": label, "index", "layer": ZoneLayer, "frames", "alone": codes x 4, "joined": bools for PAIRS - the
        pairs of its spokes that a spoke of another pad of the part joins (`joined_by`; not yet taken off `alone`)}]."""
        out = []
        for pad_index, pad in enumerate(fp.pads):
            if not pad.net or pad.net not in self.nets:
                continue
            for layer in self.layers:
                frames = layer.frames_for(pad)
                if frames is None:
                    continue
                state = np.full((1, 4), CLEAR, dtype=np.int8)
                joined = np.zeros((1, 4), dtype=bool)
                self._own(state, layer, frames, fp, pad_index, joined)
                out.append({"pad": f"{part.ref}.{pad.number}", "number": str(pad.number), "index": pad_index, "layer": layer,
                            "frames": frames.moved(dx, dy) if dx or dy else frames, "alone": state[0].copy(),
                            "joined": joined[0].copy()})
        return out

    def _own(self, state: np.ndarray, layer: ZoneLayer, frames: Frames, fp, pad_index: int,
             joined: Optional[np.ndarray] = None) -> None:
        """What the other pads of the same footprint do to the spokes of one of its pads (every row of `state`).
        `joined` (1, 4 bools for PAIRS): set where a spoke of another pad of the footprint joins two of them."""
        model = self.model
        reach = max(model.clearance_max, model.hole_clearance, frames.gap, layer.gap) + self.tol
        x0, y0, x1, y1 = frames.hull
        x0, y0, x1, y1 = x0 - reach, y0 - reach, x1 + reach, y1 + reach
        shapes, kinds, limits, theirs = [], [], [], []
        for other_index, other in enumerate(fp.pads):
            if other_index == pad_index:
                continue
            hole = other.hole()
            if hole is not None and (other.net != layer.net or other.kind == "np_thru_hole"):
                bx0, by0, bx1, by1 = hole.bounds
                if bx0 <= x1 and bx1 >= x0 and by0 <= y1 and by1 >= y0:
                    shapes.append(hole)
                    kinds.append(True)
                    limits.append(model.hole_clearance)
                    theirs.append(None)
            if layer.layer not in other.copper_layers:
                continue
            poly = other.polygon()
            if poly is None or poly.is_empty:
                continue
            bx0, by0, bx1, by1 = poly.bounds
            if bx0 > x1 or bx1 < x0 or by0 > y1 or by1 < y0:
                continue
            role, distance = layer.role(model, other, float(other.clearance_override or 0.0))
            if not role:
                continue
            shapes.append(poly)
            kinds.append(role == "clear")
            limits.append(distance)
            theirs.append(layer.frames_for(other) if role == "gap" else None)
        if not shapes:
            return

        def held(spoke: int, positions: np.ndarray) -> np.ndarray:
            # two spokes that hold each other's end point are both laid (the pins of one net side by side)
            return np.array([theirs[position] is not None and _mutual(frames, spoke, theirs[position])
                             for position in positions], dtype=bool)

        one = np.full((1, 4), CLEAR, dtype=np.int8)
        _effects(one, np.zeros(len(shapes), dtype=np.int64), frames, np.array(shapes, dtype=object),
                 np.array(kinds, dtype=bool), np.array(limits, dtype=float), self.tol, held)
        np.minimum(state, one, out=state)
        if joined is not None:
            for other in theirs:
                if other is not None:
                    found = joined_by(frames, other, self.tol)
                    if found.any() and pieces_on():           # behind the switch, asked only where a spoke does join
                        joined |= found

    # ------------------------------------------------------------------ the board round a set of spokes
    def _area(self, state: np.ndarray, layer: ZoneLayer, frames: Frames, xs: np.ndarray, ys: np.ndarray) -> None:
        """The zone itself (its drawn area less the board edge, the rule areas that forbid a pour and the zones that
        take copper from it): a spoke whose end point is outside it - or whose whole cross-section half-way through
        the gap is - is not laid; one whose corridor is not wholly inside is unsure. `state`: (places, 4); the
        frames are translated by (xs, ys).
        B-339: where the end point is inside and BOTH ends of the cross-section are outside, the spoke was called
        not laid without a look at its middle - right where ONE area lies across the whole spoke, wrong where TWO
        take its flanks and pour stands between them (`middle_stands`): such a spoke is UNSURE now."""
        for index in range(4):
            ex, ey = frames.end[index]
            (ax, ay), (bx, by) = frames.across[index]
            reached = shapely.contains_xy(layer.most, xs + ex, ys + ey)
            flank = shapely.contains_xy(layer.most, xs + ax, ys + ay) | shapely.contains_xy(layer.most, xs + bx, ys + by)
            inside = reached & flank
            middle = np.zeros(len(inside), dtype=bool)
            cut = np.nonzero(reached & ~flank)[0]             # the end point in the zone, both flanks out of it
            if cut.size:
                stands = middle_stands(layer, frames, index, xs[cut], ys[cut], self.tol)
                if stands.any() and middle_on():              # (B-339) THE ONE PLACE of this judgement - asked only
                    middle[cut] = stands                      # where a strip stands: where it changes an answer
            state[~inside & ~middle, index] = BLOCKED
            if middle.any():
                state[middle, index] = np.minimum(state[middle, index], UNSURE)
            todo = np.nonzero(inside & (state[:, index] == CLEAR))[0]
            if not todo.size:
                continue
            sure = shapely.contains(layer.sure, _moved(frames.corridor[index], xs[todo], ys[todo]))
            state[todo[~sure], index] = UNSURE

    def _scene(self, state: np.ndarray, layer: ZoneLayer, frames: Frames, xs: np.ndarray, ys: np.ndarray, scene,
               skip_owner: int, joined: Optional[np.ndarray] = None) -> None:
        """What everything on the board does to the spokes of one pad at many places. `state`: (places, 4); the pad's
        frames are translated by (xs[i], ys[i]). The obstacles of the owner `skip_owner` are left out (the part the
        pad belongs to: `_own` has judged them). `joined` (places, 4 bools for PAIRS): set where a spoke of another
        pad of the pour joins two of the pad's spokes (`joined_by`)."""
        model, tol = self.model, self.tol
        x0, y0, x1, y1 = frames.hull
        hulls = shapely.box(xs + x0, ys + y0, xs + x1, ys + y1)
        reach = model.clearance_max + tol
        # ---- pads
        group = scene.pads
        if group is not None and len(group):
            cand, obstacle = group.near(hulls, max(reach, layer.gap + tol))
            keep = ((group.mask[obstacle] & layer.bit) != 0) & (group.owner_id[obstacle] != skip_owner)
            cand, obstacle = cand[keep], obstacle[keep]
            if cand.size:
                unique, inverse = np.unique(obstacle, return_inverse=True)
                kinds = np.zeros(unique.size, dtype=bool)
                limits = np.zeros(unique.size, dtype=float)
                used = np.ones(unique.size, dtype=bool)
                for position, index in enumerate(unique):
                    pad = group.tag[index]
                    if pad is None:                    # an entry without its pad: judged by its net alone
                        if group.net[index] == layer.net:
                            used[position] = False
                        else:
                            kinds[position] = True
                            limits[position] = layer.limit(model, group.net[index], "Pad", float(group.override[index]))
                        continue
                    role, distance = layer.role(model, pad, float(group.override[index]))
                    if not role:
                        used[position] = False
                        continue
                    kinds[position], limits[position] = role == "clear", distance
                keep = used[inverse]
                rows, chosen = cand[keep], obstacle[keep]

                def held(spoke: int, positions: np.ndarray) -> np.ndarray:
                    out = np.zeros(len(positions), dtype=bool)
                    for place, position in enumerate(positions):
                        theirs = self._frames_of_pad(layer, group.tag[chosen[position]])
                        if theirs is not None:
                            row = rows[position]
                            out[place] = _mutual(frames, spoke, theirs, (float(xs[row]), float(ys[row])))
                    return out

                self._apply(state, frames, xs, ys, rows, group.geoms[chosen], kinds[inverse[keep]], limits[inverse[keep]],
                            held)
                if joined is not None:                 # B-506R: the spokes of the pour's other pads on the pad's grown outline
                    gaps = ~kinds[inverse[keep]]
                    for index in np.unique(chosen[gaps]):
                        theirs = self._frames_of_pad(layer, group.tag[index])
                        if theirs is None:
                            continue
                        places = rows[gaps & (chosen == index)]
                        found = joined_by(frames, theirs, tol, xs[places], ys[places])
                        if found.any() and pieces_on():       # behind the switch, asked only where a spoke does join
                            joined[places] |= found
        # ---- tracks, vias, copper drawings
        group = scene.copper
        if group is not None and len(group):
            cand, obstacle = group.near(hulls, reach)
            net = scene.nets.get(layer.net, -1)
            keep = ((group.mask[obstacle] & layer.bit) != 0) & (group.net_id[obstacle] != net)
            cand, obstacle = cand[keep], obstacle[keep]
            if cand.size:
                unique, inverse = np.unique(obstacle, return_inverse=True)
                limits = np.array([layer.limit(model, group.net[index], group.kind[index] or "Track")
                                   for index in unique], dtype=float)
                self._apply(state, frames, xs, ys, cand, group.geoms[obstacle], np.ones(cand.size, dtype=bool),
                            limits[inverse])
        # ---- drilled holes of pads of other nets (the pour keeps the hole clearance on every layer)
        group = scene.pad_holes
        if group is not None and len(group):
            cand, obstacle = group.near(hulls, model.hole_clearance + tol)
            net = scene.nets.get(layer.net, -1)
            keep = (group.owner_id[obstacle] != skip_owner) & ((group.net_id[obstacle] != net) | (group.kind_id[obstacle] == _npth()))
            cand, obstacle = cand[keep], obstacle[keep]
            if cand.size:
                self._apply(state, frames, xs, ys, cand, group.geoms[obstacle], np.ones(cand.size, dtype=bool),
                            np.full(cand.size, model.hole_clearance, dtype=float))

    def _apply(self, state, frames, xs, ys, cand, shapes, kinds, limits, held=None) -> None:
        """Obstacles (board coordinates) against the frames translated to the places `cand`: each obstacle is moved
        the other way instead, so that the frames stay where they are."""
        if not len(cand):
            return
        moved = _shifted(shapes, -xs[cand], -ys[cand])
        _effects(state, np.asarray(cand, dtype=np.int64), frames, moved, np.asarray(kinds, dtype=bool),
                 np.asarray(limits, dtype=float), self.tol, held)

    def _frames_of_pad(self, layer: ZoneLayer, pad) -> Optional[Frames]:
        """The spokes of a board pad where it stands now (kept until it moves)."""
        if pad is None:
            return None
        key = (id(pad), layer.index)
        where = (pad.pos, pad.angle, tuple(pad.copper_layers))
        kept = self._pad_frames.get(key)
        if kept is None or kept[0] != where:
            kept = (where, layer.frames_for(pad))
            self._pad_frames[key] = kept
        return kept[1]

    # ------------------------------------------------------------------ the questions
    def _standing(self, scene) -> dict:
        """Every pad with a thermal relief where its part stands: {"entries": [...], "tree": their hulls,
        "states": {(entry, owner left out): codes x 4}} - kept until a part moves or copper changes."""
        model = self.model
        key = (model._scene_parts_key, model._scene_copper_key)
        if self._scene_key == key and self._neighbours is not None:
            return self._neighbours
        entries = []
        for part in model.parts.values():
            owner = scene.owners.get(part.ref, -1)
            for pad_index, layer, frames, alone, joined in self._frames_of_part(part):
                number = str(part.fp.pads[pad_index].number)
                entries.append({"pad": f"{part.ref}.{number}", "ref": part.ref, "number": number, "owner": owner,
                                "layer": layer, "frames": frames, "alone": alone, "joined": joined, "index": pad_index})
        tree = None
        if entries:
            hulls = np.array([entry["frames"].hull for entry in entries], dtype=float)
            tree = STRtree(shapely.box(hulls[:, 0], hulls[:, 1], hulls[:, 2], hulls[:, 3]))
        self._scene_key, self._neighbours = key, {"entries": entries, "tree": tree, "states": {}, "joined": {}, "raw": {}}
        return self._neighbours

    def _state_of(self, standing: dict, index: int, scene, without: int = -1) -> np.ndarray:
        """The four spokes of a standing pad as the board has it now, the part `without` (an owner id) left out."""
        kept = standing["states"].get((index, without))
        if kept is None:
            entry = standing["entries"][index]
            state = entry["alone"][None, :].copy()
            joined = entry["joined"][None, :].copy()
            zero = np.zeros(1)
            self._area(state, entry["layer"], entry["frames"], zero, zero)
            self._scene(state, entry["layer"], entry["frames"], zero, zero,
                        _Without(scene, without) if without >= 0 else scene, entry["owner"], joined)
            standing["raw"][(index, without)] = state[0].copy()      # before any join: what `_neighbours_refuse` starts from
            join(state, joined)                           # spokes a neighbour's spoke joins are one piece (B-506R)
            kept = state[0]
            standing["states"][(index, without)] = kept
            standing["joined"][(index, without)] = joined[0]
        return kept

    def survey(self, alone: bool = False) -> List[dict]:
        """Every pad with a thermal relief where the model has the parts now.
        `alone`: THE PLACEMENT ALONE - the tracks and vias laid since the model was made (the copper of the blocks)
        are left out; the copper the board came with stays. A track of another net through the end of a pad's LAST
        spoke leaves the pad no spoke at all - 'not connected', no finding, for KiCad as for this model - while the
        placement alone, as KiCad fills it, has the pad starved (B-506R (3): public_rp2040_minimal U1.2, the
        regulator's output pin between its two neighbours: one spoke towards the body on the placement, and a signal
        track of its block across that one)."""
        scene = self.model.scene()
        standing = self._standing(scene)
        seen, key = scene, -1
        if alone:
            kept = self._kept_copper(scene)
            if kept is not None and not kept.all():
                seen, key = _Alone(scene, kept), ALONE
        out = []
        for index, entry in enumerate(standing["entries"]):
            state = self._state_of(standing, index, seen, key)
            sure, unsure = int((state == CLEAR).sum()), int((state == UNSURE).sum())
            layer = entry["layer"]
            joined = standing["joined"].get((index, key))
            out.append({"pad": entry["pad"], "ref": entry["ref"], "layer": layer.layer, "net": layer.net,
                        "zone": str(layer.zone.uuid), "sure": sure, "unsure": unsure,
                        "spokes": [STATE_NAME[int(code)] for code in state],
                        # the pairs of its spokes that a spoke of another pad of the pour joins into one piece (B-506R)
                        "joined": [list(PAIRS[where]) for where in range(4) if joined is not None and joined[where]],
                        "tied": (entry["ref"], entry["number"]) in self.tied,
                        "may_starve": bool(may_starve(sure, unsure, self.minimum))})
        return out

    def _kept_copper(self, scene) -> Optional[np.ndarray]:
        """Per obstacle of the scene's copper: True for what the board came with (and for every drawing), False for a
        track or via laid since the model was made. None when there is no copper - or when the scene's copper is not
        the board's tracks, then its vias, then the drawings (pcbx.place.model `_build_copper_groups`): nothing is
        left out on a guess."""
        group = scene.copper
        if group is None or not len(group):
            return None
        items = list(self.model.board.tracks) + list(self.model.board.vias)
        tracks = len(self.model.board.tracks)
        kinds = group.kind
        if len(group) < len(items) or any(kind != "Track" for kind in kinds[:tracks]) \
                or any(kind != "Via" for kind in kinds[tracks:len(items)]):
            return None
        kept = np.ones(len(group), dtype=bool)
        for index, item in enumerate(items):
            if str(item.uuid) not in self.input_copper:
                kept[index] = False
        return kept

    # ------------------------------------------------------------------ the exact count (B-500R)
    def _round(self, layer: ZoneLayer) -> dict:
        """What `exact_count` needs of a zone on a layer, made once: its own outline; its outline with the APRON (KiCad
        fills a zone together with the same-net zones that touch it, one minimum width beyond its own outline, and cuts
        the result back to the outline at the end); the board inside its edge clearance; what takes copper from it
        (rule areas without a pour; zones of another net of a higher priority, grown by the clearance - their drawn area
        stands in for their fill, as in `of`); the outlines of the same-net zones of a higher priority, which KiCad
        takes out of the finished fill; and KIN - where the fill of another zone of the net meets this zone's, so that
        a piece of fill that reaches it joins that zone's copper: the area of a zone of the same or a higher priority,
        and of one of a lower priority what lies outside this zone's own outline."""
        kept = self._rounds.get(layer.index)
        if kept is None:
            model, zone = self.model, layer.zone
            own = zone_area(zone)
            mine = int(zone.priority or 0)
            apron, cut, taken, kin = [], [], [], []
            for other in model.board.copper_zones:
                if other is zone or getattr(other, "_fp", None) is not None or layer.layer not in other.layers:
                    continue
                theirs = int(other.priority or 0)
                area = zone_area(other)
                if other.net == zone.net:
                    if area.intersects(own):
                        apron.append(area)
                        kin.append(area if theirs >= mine else area.difference(own))
                    if theirs > mine:
                        cut.append(area)
                elif theirs > mine or (theirs == mine and str(other.uuid) > str(zone.uuid)):
                    distance = max(float(zone.clearance or 0.0), float(other.clearance or 0.0))
                    if model.rules is not None:
                        distance = max(distance, float(model.rules.clearance(zone.net, other.net or "", layer.layer,
                                                                              type_a="Zone", type_b="Zone")))
                    taken.append((area, distance + EXTRA_MM, other))
            for keepout in model.board.keepouts:
                owner = keepout.footprint or ""
                if owner and owner in model.parts and not model.parts[owner].fixed:
                    continue
                if layer.layer in keepout.active_layers and (keepout.keepout or {}).get("copperpour") == "not_allowed":
                    taken.append((keepout.outline, 0.0, None))
            inside = model.outline.buffer(-model.edge_clearance) if model.edge_clearance > 0 else model.outline
            with_apron = shapely.union_all([own] + apron).intersection(own.buffer(layer.width_min)) if apron else own
            # the zone's area is KNOWN where its file has one outline and cut-outs inside it; a zone drawn as several
            # outlines (boards of old KiCad versions: complex_hierarchy) is filled by KiCad over all of them - no exact
            # count there
            rings = [Polygon(ring).buffer(0) for ring in zone.outline_pts if len(ring) >= 3]
            known = len(rings) < 2 or all(rings[0].buffer(1e-6).covers(ring) for ring in rings[1:])
            known = known and not _hatched(zone)          # (B-336) ... nor for a zone KiCad fills with a hatch
            met = shapely.union_all(kin) if kin else None
            kept = {"own": own, "apron": with_apron, "inside": inside, "taken": taken, "known": known,
                    "cut": shapely.union_all(cut) if cut else None, "kin": None if met is None or met.is_empty else met}
            for name in ("own", "apron", "inside"):
                shapely.prepare(kept[name])
            self._rounds[layer.index] = kept
        return kept

    def _layer_of(self, zone, layer_name: str) -> Optional[ZoneLayer]:
        """The ZoneLayer of a zone on a layer (None: a zone without a net, or without an area there)."""
        if self._zone_layers is None:
            self._zone_layers = {(id(layer.zone), layer.layer): layer for layer in self.layers}
        return self._zone_layers.get((id(zone), layer_name))

    def _touched(self, layer: ZoneLayer, poly, mask: int, scene, at=None) -> bool:
        """Does copper of the pour's net - a track, a via - touch the pad on one of its layers? Such a pad may have
        KiCad's 'manual spokes': the exact count is asked for it although no spoke of the pour is unsure."""
        group = scene.copper
        if group is None or not len(group):
            return False
        if at is not None:
            poly = _at(poly, float(at[0]), float(at[1]))
        net = scene.nets.get(layer.net, -1)
        return any(group.net_id[index] == net and (group.mask[index] & mask)
                   for index in group.near(np.array([poly], dtype=object), 0.0)[1])

    def _starves(self, layer: ZoneLayer, frames: Frames, poly, scene, me: int, shape, at, own=None, pad=None,
                 claim: bool = False) -> int:
        """B-500R: does KiCad's fill, cut exactly round this one pad with the part at `at`, starve it (`starved`)? Asked
        three times - the count as it is; with every hole and gap BAND_MM larger and every spoke that much shorter;
        and the other way round - and, of the count as it is, whether it hangs on KiCad's prune (B-336:
        `exact_count`'s `hair`).
        0: starved by NONE of the three, and the count does not hang on the prune - the refusal is lifted.
        1: starved by the count as it is (with `claim`: by all three, and not hanging on the prune), or the exact count
           cannot be made - the refusal stands as the count of distances gave it.
        2: A BORDER CASE - the three do not agree, or the count hangs on the prune or on copper it cannot see that
           KiCad keeps, or the count as it is does not starve the pad and no count can be made within the band, or
           the pour is one KiCad fills with a hatch (`_hatched`): the refusal stands, and NO finding of KiCad is
           claimed for it (B-336: until then a refusal the distances were sure of kept its claim).
        `claim`: the distances are sure of the finding - whether KiCad's fill is sure of it too is then asked of all
        three; without it the first count that starves the pad is enough."""
        self.exact_asked += 1
        if _hatched(layer.zone):                          # (B-336) a pour KiCad fills with a hatch: no exact count, no claim
            self.exact_close += 1
            return 2
        hair: List[str] = []
        verdicts: List[bool] = []
        for number, grow in enumerate((0.0, BAND_MM, -BAND_MM)):
            try:
                found = exact_count(self, layer, frames, poly, scene, me, shape, at, own=own, pad=pad, grow=grow,
                                    hair=None if number else hair)
            except shapely.errors.GEOSException:            # a shape GEOS cannot cut: no exact count
                found = None
            if found is None:
                if verdicts and not verdicts[0]:
                    break                                 # not starved as it is, and no count within the band
                return 1
            verdicts.append(starved(found, self.minimum))
            if verdicts[0] and not claim:
                return 1                                  # starved by the count as it is, and nothing hangs on the others
            if verdicts[-1] != verdicts[0]:
                break                                     # a border case: the three do not agree
        whole = len(verdicts) == 3
        if whole and not any(verdicts) and not hair:
            self.exact_cleared += 1
            return 0
        if whole and all(verdicts) and not hair:
            return 1
        self.exact_close += 1                             # a border case: within the band, or on the prune's hair
        return 2

    def pieces(self, name: str, grow: float = 0.0) -> List[dict]:
        """THE EXACT COUNT of a pad where it stands (`exact_count`; the board as the model has it now), for every zone
        that joins it by a thermal relief: [{"pad", "layer", "zone", "pieces": what KiCad's DRC counts as its spokes on
        the fill - None where the count cannot be made exactly -, "island": the stretches in a piece of fill that joins
        ONE item of the net and nothing else (KiCad leaves those out where the pad has a spoke that counts or a manual
        one, and counts them where it has none of both), "manual": the tracks and vias from the pad into the fill -
        looked for wherever the counted spokes are fewer than the project asks for -, "starved": KiCad's verdict,
        "sure": False where KiCad's verdict on that count hangs on its prune (a spoke exactly as wide as the zone's
        minimum width, a pocket the prune's circle only just fits) or on copper the count cannot see that KiCad's
        filler keeps (`exact_count`'s `hair`) - no refusal is lifted on such a count and nothing is claimed}].
        `grow` (mm): with every hole and every gap that much larger (smaller when negative)."""
        scene = self.model.scene()
        out = []
        for entry in self._standing(scene)["entries"]:
            if entry["pad"] != name:
                continue
            layer = entry["layer"]
            pad = self.model.parts[entry["ref"]].fp.pads[entry["index"]]
            hair: List[str] = []
            found = exact_count(self, layer, entry["frames"], pad.polygon(), scene, pad=pad, grow=grow, resolve=True,
                                hair=hair)
            counted, island, manual = found if found is not None else (None, None, None)
            out.append({"pad": name, "layer": layer.layer, "zone": str(layer.zone.uuid), "pieces": counted, "island": island,
                        "manual": manual, "starved": None if found is None else starved(found, self.minimum),
                        "sure": None if found is None else not hair})
        return out
    def refused(self, shape, xs: np.ndarray, ys: np.ndarray, scene, me: int, exact: bool = False) -> List[tuple]:
        """The places (indexes into xs / ys) at which the part `shape` would make a pad that may starve and could
        not without it: [(indexes, pad, what, sure spokes there, no spoke unsure there)].
        `exact` (B-500R; pcbx.place.legal asks so for the question without room, `margin` 0): a place that would be
        refused for a spoke that is UNSURE - or for a pad that copper of its own net touches: a track from the pad is a
        spoke for KiCad - is counted exactly first (`exact_count`: the pour round that pad cut as KiCad cuts it, KiCad's
        manual spokes with it) and is refused only if that count starves the pad, as it is or within its band
        (`_starves`). Nothing else changes: a place the count of distances accepts is accepted, and without `exact`
        every answer is as before."""
        found = []
        minimum = self.minimum
        count = len(xs)
        # ---- the part's own pads: against the part alone
        for entry in getattr(shape, "thermal", None) or ():
            if (shape.ref, entry["number"]) in self.tied:
                continue                              # joined by a track of its own (`tie`)
            alone = entry["alone"]
            own_joins = entry.get("joined", _NO_JOIN)
            if own_joins.any():                           # two of its spokes that a pad of the part itself joins (B-506R)
                alone = alone[None, :].copy()
                join(alone, own_joins[None, :])
                alone = alone[0]
            # what the part alone does to the pad is no fault of a place: a place is refused when it makes things WORSE
            # (a pad that may starve with its part alone - a pin between its neighbours - may not be made one that
            # starves for certain)
            least = int(risk(int((alone == CLEAR).sum()), int((alone == UNSURE).sum()), minimum))
            if least >= 2:
                continue                              # it starves wherever the part stands
            layer, frames = entry["layer"], entry["frames"]
            state = np.repeat(entry["alone"][None, :], count, axis=0)
            joined = np.repeat(own_joins[None, :], count, axis=0)
            self._area(state, layer, frames, xs, ys)
            self._scene(state, layer, frames, xs, ys, scene, me, joined)
            join(state, joined)
            sure = (state == CLEAR).sum(axis=1)
            unsure = (state == UNSURE).sum(axis=1)
            bad = np.nonzero(risk(sure, unsure, minimum) > least)[0]
            border: List[int] = []                        # (B-336) places refused as border cases: nothing is claimed there
            if bad.size and exact:                        # B-500R: KiCad's fill is asked where it can decide otherwise
                own = shape.pads[entry["index"]]
                hatched = _hatched(layer.zone)            # (B-336) a hatched pour: asked, and answered 'a border case'
                stay = []
                for place in bad:
                    at = (float(xs[place]), float(ys[place]))
                    if unsure[place] or hatched or self._touched(layer, own.poly, own.mask, scene, at):
                        verdict = self._starves(layer, frames, own.poly, scene, me, shape, at, own=own,
                                                claim=not unsure[place])
                        if not verdict:
                            continue
                        if verdict == 2:
                            border.append(int(place))
                    stay.append(place)
                bad = np.array(stay, dtype=bad.dtype)
            if bad.size:
                certain = unsure[bad] == 0
                if border:
                    certain = certain & ~np.isin(bad, border)
                found.append((bad, entry["pad"], f"the pour of {layer.net} on {layer.layer}", sure[bad], certain))
        # ---- the pads of the other parts: against the board without the part
        found.extend(self._neighbours_refuse(shape, xs, ys, scene, me, exact))
        return found

    def _neighbours_refuse(self, shape, xs, ys, scene, me: int, exact: bool = False) -> List[tuple]:
        standing = self._standing(scene)
        entries, tree = standing["entries"], standing["tree"]
        if tree is None or not len(xs):
            return []
        model, tol, minimum = self.model, self.tol, self.minimum
        reach = max(model.clearance_max, model.hole_clearance, max(layer.gap for layer in self.layers)) + tol
        # ---- coarse: the places at which the part's box comes within reach of a standing pad's spokes at all
        pieces = []                                   # (geometry, bounds, pad of the shape, is a hole)
        for pad in shape.pads:
            if pad.poly is not None:
                pieces.append((pad.poly, pad.poly.bounds, pad, False))
            if pad.hole is not None:
                pieces.append((pad.hole, pad.hole.bounds, pad, True))
        if not pieces:
            return []
        box = np.array([bounds for _geometry, bounds, _pad, _hole in pieces], dtype=float)
        x0, y0, x1, y1 = box[:, 0].min(), box[:, 1].min(), box[:, 2].max(), box[:, 3].max()
        rows, entry_index = tree.query(shapely.box(xs + x0, ys + y0, xs + x1, ys + y1), predicate="dwithin", distance=reach)
        if not rows.size:
            return []
        own_frames = {(id(shape.pads[entry["index"]]), entry["layer"].index): entry["frames"]
                      for entry in getattr(shape, "thermal", None) or ()}
        found = []
        order = np.argsort(entry_index, kind="stable")
        rows, entry_index = rows[order], entry_index[order]
        starts = np.nonzero(np.diff(entry_index, prepend=-1))[0]
        for begin, stop in zip(starts, list(starts[1:]) + [len(rows)]):
            index = int(entry_index[begin])
            entry = entries[index]
            if entry["owner"] == me or (entry["ref"], entry["number"]) in self.tied:
                continue                              # the part itself; a pad joined by a track of its own (`tie`)
            layer, frames = entry["layer"], entry["frames"]
            before = self._state_of(standing, index, scene, me)
            sure_before, unsure_before = int((before == CLEAR).sum()), int((before == UNSURE).sum())
            least = int(risk(sure_before, unsure_before, minimum))
            if least >= 2 or sure_before + unsure_before == 0:
                continue                              # it starves already, or the pour does not reach it at all
            places = np.sort(rows[begin:stop])
            # B-506R: from the pad's spokes BEFORE any join and what the board without the part joins of them; the
            # part's own spokes add their joins, and the pieces are counted once at the end (a spoke of the part may
            # be the second link of a chain)
            state = np.repeat(standing["raw"][(index, me)][None, :], places.size, axis=0)
            joined = np.repeat(standing["joined"][(index, me)][None, :], places.size, axis=0)
            hx0, hy0, hx1, hy1 = frames.hull
            px, py = xs[places], ys[places]
            for geometry, (bx0, by0, bx1, by1), source, is_hole in pieces:
                held = None
                if is_hole:
                    if source.net == layer.net and source.kind != "np_thru_hole":
                        continue
                    kinds, limit = True, model.hole_clearance
                else:
                    if not (source.mask & layer.bit):
                        continue
                    role, limit = _shape_role(model, layer, source)
                    if not role:
                        continue
                    kinds = role == "clear"
                near = ((px + bx0 <= hx1 + limit + tol) & (px + bx1 >= hx0 - limit - tol) &
                        (py + by0 <= hy1 + limit + tol) & (py + by1 >= hy0 - limit - tol))
                local = np.nonzero(near)[0]
                if not local.size:
                    continue
                mine = own_frames.get((id(source), layer.index)) if not is_hole and not kinds else None
                if mine is not None:
                    def held(spoke: int, positions: np.ndarray, local=local, mine=mine) -> np.ndarray:
                        out = np.zeros(len(positions), dtype=bool)
                        for place, where in enumerate(positions):
                            row = local[where]
                            # the standing pad's spoke and one of the part's pad at this place
                            out[place] = _mutual(frames, spoke, mine.moved(float(px[row]), float(py[row]), True))
                        return out
                _effects(state, local, frames, _moved(geometry, px[local], py[local]), np.full(local.size, kinds, dtype=bool),
                         np.full(local.size, limit, dtype=float), tol, held)
                if mine is not None:
                    found_here = joined_by(frames, mine, tol, their_dxs=px[local], their_dys=py[local])
                    if found_here.any() and pieces_on():      # behind the switch, asked only where a spoke does join
                        joined[local] |= found_here
            join(state, joined)
            sure = (state == CLEAR).sum(axis=1)
            unsure = (state == UNSURE).sum(axis=1)
            bad = risk(sure, unsure, minimum) > least         # the part makes it worse than the board without it
            certain = unsure == 0
            if exact and bad.any():                           # B-500R: KiCad's fill is asked where it can decide otherwise
                standing_pad = model.parts[entry["ref"]].fp.pads[entry["index"]]
                copper = self._touched(layer, standing_pad.polygon(), model.mask_of(standing_pad.copper_layers), scene)
                copper = copper or _hatched(layer.zone)       # (B-336) a hatched pour: asked, and answered 'a border case'
                for position in np.nonzero(bad & ((unsure > 0) | copper))[0]:
                    place = places[position]
                    verdict = self._starves(layer, frames, standing_pad.polygon(), scene, me, shape,
                                            (float(xs[place]), float(ys[place])), pad=standing_pad,
                                            claim=bool(certain[position]))
                    if not verdict:
                        bad[position] = False
                    elif verdict == 2:
                        certain[position] = False             # (B-336) a border case: refused, and nothing claimed
            if bad.any():
                found.append((places[bad], entry["pad"], f"the pour of {layer.net} on {layer.layer}", sure[bad],
                              certain[bad]))
        return found


class _Without:
    """A scene as `Thermal._scene` reads it, without the pads and holes of one owner."""

    def __init__(self, scene, owner: int):
        self._scene, self._owner = scene, owner
        self.nets, self.owners, self.copper = scene.nets, scene.owners, scene.copper
        self.pads = _GroupWithout(scene.pads, owner) if scene.pads is not None else None
        self.pad_holes = _GroupWithout(scene.pad_holes, owner) if scene.pad_holes is not None else None


class _GroupWithout:
    def __init__(self, group, owner: int):
        self._group, self._owner = group, owner

    def __len__(self) -> int:
        return len(self._group)

    def __getattr__(self, name):
        return getattr(self._group, name)

    def near(self, shapes, distance: float = 0.0):
        cand, obstacle = self._group.near(shapes, distance)
        keep = self._group.owner_id[obstacle] != self._owner
        return cand[keep], obstacle[keep]


class _Alone:
    """A scene as `Thermal._scene` reads it, without the copper laid since the model was made (`kept`: per obstacle
    of the copper, True for what stays - `Thermal._kept_copper`)."""

    def __init__(self, scene, kept: np.ndarray):
        self.nets, self.owners, self.pads, self.pad_holes = scene.nets, scene.owners, scene.pads, scene.pad_holes
        self.copper = _GroupKeeping(scene.copper, kept)


class _GroupKeeping:
    def __init__(self, group, kept: np.ndarray):
        self._group, self._kept = group, kept

    def __len__(self) -> int:
        return len(self._group)

    def __getattr__(self, name):
        return getattr(self._group, name)

    def near(self, shapes, distance: float = 0.0):
        cand, obstacle = self._group.near(shapes, distance)
        keep = self._kept[obstacle]
        return cand[keep], obstacle[keep]


def _shape_role(model, layer: ZoneLayer, pad_shape) -> Tuple[str, float]:
    """What a pad of a Shape is to a pour (see ZoneLayer.role): the Shape keeps the board pad as `source`."""
    source = getattr(pad_shape, "source", None)
    if source is not None:
        return layer.role(model, source, float(pad_shape.override or 0.0))
    if not layer.net or pad_shape.net != layer.net:
        return "clear", layer.limit(model, pad_shape.net or "", "Pad", float(pad_shape.override or 0.0))
    return "gap", layer.gap


_NPTH_ID: List[int] = []
_NO_JOIN = np.zeros(4, dtype=bool)


def _npth() -> int:
    from .model import KIND_IDS
    if not _NPTH_ID:
        _NPTH_ID.append(KIND_IDS.setdefault("npth", len(KIND_IDS)))
    return _NPTH_ID[0]


def _moved(shape, xs, ys) -> np.ndarray:
    """`shape` translated to every (x, y)."""
    count = len(xs)
    out = np.empty(count, dtype=object)
    out[:] = shape
    if count == 0:
        return out
    points = shapely.get_num_coordinates(shape)
    offsets = np.repeat(np.column_stack([xs, ys]), points, axis=0)
    return shapely.transform(out, lambda coords: coords + offsets)


def _shifted(shapes: np.ndarray, dxs, dys) -> np.ndarray:
    """Each of `shapes` translated by its own (dx, dy)."""
    shapes = np.asarray(shapes, dtype=object)
    if not len(shapes):
        return shapes
    points = shapely.get_num_coordinates(shapes)
    offsets = np.repeat(np.column_stack([np.asarray(dxs, dtype=float), np.asarray(dys, dtype=float)]), points, axis=0)
    return shapely.transform(shapes, lambda coords: coords + offsets)


# ============================================================================================= the exact count (B-500R)
# What the count above is UNSURE of, KiCad's fill decides by cutting polygons. Where a place would be refused for an
# unsure spoke, or for a pad that copper of its own net touches (a track from the pad is a spoke for KiCad) - AND ONLY
# THERE, AND ONLY FOR THE QUESTION WITHOUT ROOM (pcbx.place.legal: `margin` 0; the search of the placer asks with room
# and keeps every answer it had) - the pour round that ONE pad is cut here as KiCad 9.0.6 cuts it (zone_filler.cpp
# `fillCopperZone`, `buildThermalSpokes`; drc_test_provider_zone_connections.cpp; measured against KiCad's own fill,
# see the module text):
#   1. the body: the zone's area - with the apron of the same-net zones that touch it, one minimum width wide - less
#      the gaps round the pads the zone joins by thermal reliefs;
#   2. the holes: everything of another net grown by the clearance the pour keeps and KiCad's extra 0.0005 mm, the
#      board's edge, the rule areas without a pour, and the FILL of every zone that takes copper, grown by the clearance
#      and KiCad's maximum error - that zone's fill is cut here in the same way first (KiCad fills the zones in the
#      order of their priority); only where that cannot be done its drawn area stands in, as above;
#   3. a spoke is a rectangle from the pad's centre to its FAR END - gap + KiCad's maximum error of an arc (0.005 mm) +
#      HALF THE ZONE'S MINIMUM WIDTH beyond the pad's box - and the middle of that far end is the point KiCad tests:
#      the spoke is laid when the point lies in the body less the holes, pruned to the minimum width (deflated and
#      inflated by half the width less 0.001 mm), or when it and another spoke hold each other's test point;
#   4. the fill: the body and the laid spokes, less the holes, pruned again - AND HERE KICAD DELETES EVERY PIECE OF THE
#      DEFLATED FILL THAT IS SMALLER THAN THE ZONE'S MINIMUM WIDTH IN BOTH DIRECTIONS before it inflates the rest
#      (B-336; `fillCopperZone`: 'islandExtents.GetSizeMax() < aZone->GetMinThickness()'): a pocket of pour that a
#      circle of the prune's radius only just fits into leaves NO copper (pw_foc_drive C2.2 as K-501 published it: a
#      pocket between the pad's gap and two clearances, 0.149 mm to the prune's 0.124 - what is left of it after
#      deflating is 0.18 x 0.11 mm in a zone of 0.25: KiCad's fill is empty there, and the track that ends in it is
#      no manual spoke) -, cut to the zone's own outline, less the
#      holes once more - and less the DRILLED HOLES of the pads the zone joins by thermal reliefs, as they are (KiCad's
#      fill ends at the hole's wall: measured on automation J11.1, U7.5 and multichannel_mixer C2.2): the spokes of a
#      surface pad are one piece of copper under the pad, those of a through-hole pad are parted at its hole and can
#      lie in different outlines -, less the outlines of the same-net zones of a higher priority (no pruning after
#      that: a sliver of a spoke that such a zone leaves is copper);
#   5. KiCad's DRC counts, outline by outline of that fill, the stretches of the pad's outline grown by half the gap
#      that lie in it. A stretch in an outline that joins ONE item of the net and nothing else is LEFT OUT ('N spokes
#      connected to isolated island') - but only where the pad has another spoke that counts, of the fill or a manual
#      one (6): a pad whose every spoke leads into such outlines, and that no track joins to the fill, has them all
#      counted (that is left to KiCad's connectivity test). The one item need
#      not be the pad: where a neighbour's clearance cuts a spoke off its pad, the stub still crosses the grown outline
#      (public_rp2040_minimal as K-501 placed it: the pour inside the ring of pins joins U3.43 alone - U3.1, with a
#      spoke into the open pour beside its stub into that ring, is named 'connected to isolated island'; U3.10, with
#      such a stub alone, 'actual 1'; U3.43, both spokes into it, 'actual 2'). An outline that joins NOTHING is taken
#      out by KiCad's filler where the zone removes islands (always, or below its area) and counted where the zone
#      keeps them. What a piece joins is looked for as far as it must be - in the window round the pad, in one four
#      times as wide, in the whole zone (`WINDOWS`): a piece that leaves the window with fewer than two items seen is
#      looked at again only where the verdict hangs on it;
#   6. a pad with no spoke of the fill at all is not named; one whose counted spokes are fewer than the project asks
#      for is - unless tracks make up for it: every track and via joined to the pad with one end inside that grown
#      outline and the OTHER end in the zone's fill counts as a spoke more (KiCad's 'manual spokes'). KICAD ADDS THEM
#      TO THE COUNTED SPOKES FIRST AND TURNS TO THE SPOKES INTO ISLANDS ONLY WHEN THAT SUM IS 0 (B-336; its
#      drc_test_provider_zone_connections.cpp: `if( spokes == 0 ) { spokes += ignoredSpokes; ... }` AFTER the tracks):
#      a pad whose every spoke of the fill leads into an island has, with ONE track into the fill, one spoke for
#      KiCad - and is named where the project asks for two; with no such track its island spokes count. Read from
#      KiCad's printed count: public_devobordo J3.13 and multichannel_mixer J5.2 as K-501 published them
#      ('4 / 3 spokes connected to isolated island' beside two tracks into the fill), and the scenes of the test file.
#   7. (B-336) BEFORE its DRC counts, KiCad's FILLER takes out every piece of fill whose copper leads to NO PAD of the
#      net (its 'cluster' has no pad: a piece that joins nothing, and one that only a track without a pad joins -
#      CHECKER-V2's scene, 2026-12-04), where the zone removes its islands. A piece that touches the judged pad is
#      kept; so is the piece a track of the pad's OWN layer ends on (the track joins it to the pad), and one with a
#      via at the track's end. For the far end of a track of ANOTHER layer the count must SEE a pad of the net on the
#      piece (`_seen_kept`: in the window, round the far end, four times as wide). A piece that only tracks, vias or
#      another zone's fill join may lead to a pad or not, and THE COUNT DOES NOT GUESS: such a track is counted and
#      left out, and where KiCad's verdict differs between the two nothing is lifted and nothing is claimed
#      (`exact_count`, `Thermal._starves`). The same holds for a stub of pour that crosses the grown outline without
#      touching the pad and that no pad is seen on (`_stretches`).
# READ FROM KICAD'S OWN PRINTED COUNT (CHECKER-V2's way: the filled board asked again with `min_resolved_spokes` 9, so
# that KiCad 9.0.6 prints a number for every pad): automation as K-501 published it - U7.5 on B.Cu '1 spokes connected
# to isolated island' (one spoke into the open pour, one into pour that joins nothing else), on F.Cu 'actual 2' (two
# such pieces and nothing else), J11.1 on B.Cu and C16.2 'actual 2'; multichannel_mixer C2.2 on F.Cu 'actual 2'; the
# scenes of the test file.
# WHERE KICAD COUNTS MORE THAN THE COPPER: its DRC intersects the fill as it is STORED - holes joined to the outline by
# cuts of no width - and every crossing of such a cut counts as a crossing (CHECKER-V2, B-506R: a count made that way
# is KiCad's printed number on 1083 of 1083 pads, and above the pieces of fill on 126 of them; automation R4.2 and
# foc_g431 C37.1 on the designers' placements have ONE piece of fill and are not named for it). Where the cuts run is
# a matter of the whole fill; the exact count counts copper and is the cautious side there - a refusal stays that
# KiCad would not make.
# HOW SURE IT IS: KiCad draws the arc of a clearance hole as segments up to its maximum error (0.005 mm) OUTSIDE the
# arc and prunes with squared corners, this count with round ones - the two differ by up to about 0.01 mm where a spoke's
# test point or a pocket of the pour hangs on a hair. A refusal is therefore lifted only when the pad is not starved by
# the count as it is AND with every hole and gap BAND_MM larger and every spoke that much shorter AND the other way
# round (`Thermal._starves`): a border case stays 'unsure' and refused, as B-506 asks.
# WHERE KICAD'S PRUNE HANGS ON A HAIR (B-336): a spoke exactly as wide as the zone's minimum width (KiCad makes a spoke
# no wider than its pad: public_rp2040_minimal U3, pads and minimum width 0.2 mm) is, after deflating by half that
# width less 0.001 mm, a sliver 0.002 mm wide. Where the sliver stays joined to what is left of the pour, KiCad keeps
# the spoke; where it comes off - at a root between two thermal gaps - it is a piece of its own, and one shorter than
# the minimum width is deleted (rule 4): of U3.42's two stubs, mirror images in this count, KiCad's fill keeps the
# outer one (it ends 0.045 mm before the pad and still crosses the grown outline: counted) and drops the inner one.
# Whether 0.002 mm hold is below KiCad's own error of an arc; the holes' band of 0.01 mm does not reach it (the
# flanks of a spoke are no hole's). So the count as it is is made ONCE MORE WITH THE PRUNE HAIR_MM WIDER (`hair`): what
# lives on such a sliver, or in a pocket the prune's circle only just fits, is gone then. KiCad's own fill may have any
# count between the two - and where KiCad would name the pad for one of them and not for another, its verdict 'hangs on
# a hair' (`_hangs`): no refusal is lifted on it (`Thermal._starves`), and `pieces` says "sure": False.
MAX_ERROR_MM = 0.005          # KiCad: the greatest error of an arc drawn as segments (board setup `max_error`; its default)
EXTRA_MM = 0.0005             # KiCad's zone filler keeps this much more than every clearance
PRUNE_MM = 0.001              # ... and prunes with half the minimum width LESS this
BAND_MM = 0.01                # the exact count is KiCad's own to about this much (see above)
HAIR_MM = 0.005               # ... and its prune to about this much of radius: what a prune this much wider takes is not sure


def _pruned(shape, radius: float, least: float = 0.0, border=None):
    """A shape pruned to the minimum width as KiCad prunes a fill: deflated and inflated by `radius`. With `least`
    (the zone's minimum width; B-336) as KiCad's filler prunes the FINISHED fill: every piece of what is left after
    deflating that is smaller than `least` in both directions is taken out before the rest is inflated again
    (zone_filler.cpp `fillCopperZone`: 'islandExtents.GetSizeMax() < aZone->GetMinThickness()'). `border`: the edge
    of the window the shape was cut to - a piece that reaches it is not whole, and stays."""
    if radius <= PRUNE_MM or shape.is_empty:
        return shape
    core = shape.buffer(-radius, quad_segs=8)
    if least > 0.0 and not core.is_empty:
        whole = _polygons(core)
        kept = [part for part in whole
                if max(part.bounds[2] - part.bounds[0], part.bounds[3] - part.bounds[1]) >= least
                or (border is not None and part.distance(border) <= radius + 1e-6)]
        if len(kept) != len(whole):
            core = shapely.union_all(kept) if kept else Polygon()
    return core.buffer(radius, quad_segs=8)


def _polygons(shape) -> list:
    if shape is None or shape.is_empty:
        return []
    if shape.geom_type == "Polygon":
        return [shape]
    return [part for part in getattr(shape, "geoms", ()) if part.geom_type == "Polygon" and not part.is_empty]


def _at(shape, dx: float, dy: float):
    return _moved(shape, np.array([dx]), np.array([dy]))[0]


def _spokes(counted: int, island: int, manual: int = 0) -> int:
    """The spokes KiCad's DRC counts (B-336): those in pieces of fill that join something else AND the manual ones
    (tracks from the pad into the fill) - or, where the pad has none of both, the ones into islands. A pad joined to
    islands alone has them all counted; beside a manual spoke they stay left out (KiCad adds the tracks before it
    turns to the islands)."""
    return (counted + manual) or island


def starved(found: Tuple[int, int, int], minimum: int) -> bool:
    """KiCad's verdict on an exact count (spokes counted, spokes into an island, manual spokes): the fill has a spoke
    for the pad at all - counted or into an island -, and the spokes KiCad counts (`_spokes`) are fewer than the
    project asks for."""
    counted, island, manual = found
    return counted + island >= 1 and _spokes(counted, island, manual) < minimum


def spokes_as_laid(frames: Frames, longer: float, dx: float = 0.0, dy: float = 0.0) -> Optional[List[tuple]]:
    """The four spokes of a pad as KiCad BUILDS them, the frames shifted by (dx, dy): [(the spoke's rectangle, its
    test point, its five corners in nanometres - KiCad's own order, for `_kicad_inside`)], or None where the frames
    are not KiCad's (`Frames.kicad`). `longer`: how far beyond the end point this module counts with the spoke really
    ends - KiCad's maximum error of an arc + half the zone's minimum width, less END_MM."""
    if frames.kicad is None:
        return None
    turn = np.radians(frames.kicad)
    cos, sin = float(np.cos(turn)), float(np.sin(turn))
    shift = np.array([dx, dy], dtype=float)
    out = []
    for index in range(4):
        first, second, third, end, fourth = (np.array(point, dtype=float) for point in frames.strip[index])
        centre = (first + second) / 2.0
        along = end - centre
        along = along / float(np.hypot(along[0], along[1]))
        points = [first, second, third + along * longer, end + along * longer, fourth + along * longer]
        if frames.kicad:                                  # KiCad's spokes stand a further `kicad` degrees round the centre
            points = [centre + np.array([(point - centre)[0] * cos - (point - centre)[1] * sin,
                                         (point - centre)[0] * sin + (point - centre)[1] * cos]) for point in points]
        points = [point + shift for point in points]
        out.append((Polygon([points[0], points[1], points[2], points[4]]), (float(points[3][0]), float(points[3][1])),
                    [_nm(point) for point in points]))
    return out


def _gathered(thermal: "Thermal", layer: ZoneLayer, window, scene, me: int, shape, at: Tuple[float, float], grow: float,
              longer: float, pad=None, own=None, depth: int = 0, pads: Optional[list] = None) -> Optional[tuple]:
    """What stands in `window` for the exact count: (gaps - the pads the zone joins by thermal reliefs, grown by their
    gap; holes - what the pour keeps clear of; the spokes of those pads as KiCad builds them; joins - copper of the
    pour's net that is not the pour: pads, tracks, vias; drills - the drilled holes of the pads the zone joins by
    thermal reliefs). The owner `me` is left out and the part `shape` stands at
    `at` instead; the judged pad itself (`pad`, a board pad - or `own`, a pad of `shape`) is not among them. None where
    the count cannot be exact: a custom pad of the pour (KiCad lays its spokes its own way), spokes that are not
    KiCad's, a zone drawn as several outlines. `pads` (B-336): a list that gets the PADS among the joins - the copper
    KiCad's filler keeps a piece of fill for."""
    model, static = thermal.model, thermal._round(layer)
    if not static["known"]:
        return None                                       # a zone whose drawn area this module does not know exactly
    asked = np.array([window], dtype=object)
    # what stands just outside the window still reaches into it with its clearance hole, its gap or the end of a spoke
    beyond = max(model.clearance_max, model.hole_clearance, max(each.gap for each in thermal.layers)) \
        + thermal.max_error + EXTRA_MM + abs(grow)
    net = scene.nets.get(layer.net, -1)
    gaps, holes, spokes, joins, drills = [], [], [], [], []
    known = [True]

    def a_pad(geometry, role: str, distance: float, theirs, custom: bool, dx: float = 0.0, dy: float = 0.0,
              drilled=None) -> None:
        if role == "clear":
            holes.append(geometry.buffer(distance + EXTRA_MM + grow))
            return
        joins.append(geometry)
        if pads is not None:
            pads.append(geometry)
        if role != "gap" or not static["apron"].intersects(geometry):
            return                                        # joined solid; or the zone's outline does not touch it: no relief
        gaps.append(geometry.buffer(distance + grow))
        if drilled is not None:
            drills.append(drilled)
        if theirs is None:
            if custom:
                known[0] = False
            return
        laid = spokes_as_laid(theirs, longer, dx, dy)
        if laid is None:
            known[0] = False
        else:
            spokes.extend(laid)

    # ---- the pads that stand
    group = scene.pads
    if group is not None and len(group):
        for index in group.near(asked, beyond)[1]:
            if not (group.mask[index] & layer.bit) or group.owner_id[index] == me:
                continue
            tag = group.tag[index]
            if tag is None:                               # an entry without its pad: judged by its net alone
                if group.net[index] != layer.net:
                    holes.append(group.geoms[index].buffer(
                        layer.limit(model, group.net[index], "Pad", float(group.override[index])) + EXTRA_MM + grow))
                continue
            if tag is pad:
                continue
            role, distance = layer.role(model, tag, float(group.override[index]))
            a_pad(group.geoms[index], role, distance, thermal._frames_of_pad(layer, tag) if role == "gap" else None,
                  tag.shape == "custom", drilled=tag.hole() if role == "gap" and tag.drill else None)
    # ---- the part that is asked about, at its place
    if shape is not None:
        px, py = float(at[0]), float(at[1])
        theirs = {(id(shape.pads[entry["index"]]), entry["layer"].index): entry["frames"]
                  for entry in getattr(shape, "thermal", None) or ()}
        for source in shape.pads:
            if source.hole is not None and (source.net != layer.net or source.kind == "np_thru_hole"):
                holes.append(_at(source.hole, px, py).buffer(model.hole_clearance + EXTRA_MM + grow))
            if source is own or source.poly is None or not (source.mask & layer.bit):
                continue
            role, distance = _shape_role(model, layer, source)
            a_pad(_at(source.poly, px, py), role, distance, theirs.get((id(source), layer.index)) if role == "gap" else None,
                  getattr(getattr(source, "source", None), "shape", "") == "custom", px, py,
                  _at(source.hole, px, py) if role == "gap" and source.hole is not None else None)
    # ---- drilled holes of pads of other nets, and unplated ones
    group = scene.pad_holes
    if group is not None and len(group):
        for index in group.near(asked, beyond)[1]:
            if group.owner_id[index] != me and (group.net_id[index] != net or group.kind_id[index] == _npth()):
                holes.append(group.geoms[index].buffer(model.hole_clearance + EXTRA_MM + grow))
    # ---- tracks, vias, copper drawings: of another net a hole, of the pour's net copper that joins
    group = scene.copper
    if group is not None and len(group):
        for index in group.near(asked, beyond)[1]:
            if not (group.mask[index] & layer.bit):
                continue
            if group.flag[index]:                         # (B-336) not copper as it is drawn:
                if str(group.label[index]).startswith("solder-mask opening"):
                    continue                              # ... an opening of the mask - no copper at all, KiCad's fill passes
                known[0] = False                          # ... the BOX that holds a text for certain - KiCad cuts round the
                continue                                  #     letters themselves: no exact count beside a text on copper
            if group.net_id[index] == net:
                joins.append(group.geoms[index])
            else:
                holes.append(group.geoms[index].buffer(
                    layer.limit(model, group.net[index], group.kind[index] or "Track") + EXTRA_MM + grow))
    group = getattr(scene, "via_holes", None)
    if group is not None and len(group):
        for index in group.near(asked, beyond)[1]:
            if group.net_id[index] != net:
                holes.append(group.geoms[index].buffer(model.hole_clearance + EXTRA_MM + grow))
    if not known[0]:
        return None
    # ---- the board's edge, the rule areas without a pour, the zones that take copper
    if not static["inside"].contains(window):
        outside = window.difference(static["inside"])
        if not outside.is_empty:
            holes.append(outside.buffer(grow) if grow > 0 else outside)
    for taken, distance, zone in static["taken"]:
        if not taken.intersects(window):
            continue
        other = thermal._layer_of(zone, layer.layer) if zone is not None and depth < 2 else None
        theirs = None
        if other is not None:                             # a zone that takes copper: its own fill, cut as KiCad cuts it
            theirs = _gathered(thermal, other, window, scene, me, shape, at, grow,
                               thermal.max_error - END_MM + other.width_min / 2.0 - grow, depth=depth + 1)
        if theirs is None:                                # ... or its drawn area, where that cannot be done
            holes.append(taken.buffer(distance + grow) if distance + grow > 0 else taken)
            continue
        copper, _laid = _filled(thermal, other, window, theirs[0], theirs[1], theirs[2], theirs[4])
        if not copper.is_empty:
            holes.append(copper.buffer(distance + thermal.max_error + grow))
    return gaps, holes, spokes, joins, drills


def _filled(thermal: "Thermal", layer: ZoneLayer, window, gaps: list, holes: list, spokes: list, drills=(),
            lean: float = 0.0) -> tuple:
    """Steps 1 - 4 in `window`: (the fill, which of `spokes` are laid). `drills`: the drilled holes of the pads the
    zone joins by thermal reliefs - cut out of the finished fill as they are. `lean` (mm): the finished fill pruned
    with a radius that much larger - what KiCad's prune keeps by less than that is not in it (`HAIR_MM`)."""
    static = thermal._round(layer)
    cut_out = shapely.union_all(holes) if holes else None
    body = window if static["apron"].contains(window) else static["apron"].intersection(window)
    if gaps:
        body = body.difference(shapely.union_all(gaps))
    radius = layer.width_min / 2.0 - PRUNE_MM
    laid = np.zeros(len(spokes), dtype=bool)
    if spokes:
        tested = _pruned(body.difference(cut_out) if cut_out is not None else body, radius)
        if not tested.is_empty:
            points = np.array([spoke[1] for spoke in spokes], dtype=float)
            laid = np.asarray(shapely.contains_xy(tested, points[:, 0], points[:, 1]), dtype=bool)
        for number in np.nonzero(~laid)[0]:
            _rectangle, point, corners = spokes[number]
            end = _nm(point)
            for other, (_other_rectangle, other_point, other_corners) in enumerate(spokes):
                if other != number and _kicad_inside(other_corners, *end) and _kicad_inside(corners, *_nm(other_point)):
                    laid[number] = True                   # two spokes that hold each other's test point are both laid
                    break
    fill = shapely.union_all([body] + [spokes[number][0] for number in np.nonzero(laid)[0]])
    if cut_out is not None:
        fill = fill.difference(cut_out)
    fill = _pruned(fill, radius + lean, layer.width_min, window.exterior)
    if not static["own"].contains(window):
        fill = fill.intersection(static["own"])
    if cut_out is not None:
        fill = fill.difference(cut_out)
    if len(drills):
        fill = fill.difference(shapely.union_all(list(drills)))
    if static["cut"] is not None and static["cut"].intersects(window):
        fill = fill.difference(static["cut"])
    return fill, laid


# How far the exact count looks for what a piece of fill joins: its own reach round the pad (`_reach`), four times that,
# the whole zone (None)
WINDOWS = (1.0, 4.0, None)


def _hatched(zone) -> bool:
    """(B-336) Does KiCad fill this zone with a HATCH ('(fill ... (mode hatch) ...)' in its record)? This module cuts
    every pour as a solid one: no exact count for such a zone, and nothing is claimed for it. Read from the zone's own
    record (pcbx.board keeps no word for the mode); a zone whose record cannot be read is taken for hatched."""
    try:
        fill = zone.node.child("fill")
        return fill is not None and str(fill.value("mode", "") or "").strip().lower() == "hatch"
    except AttributeError:
        return True


def _kept_whatever(piece, zone) -> bool:
    """KiCad's filler keeps this piece of fill whatever it joins: the zone never takes its islands out, or only those
    below an area this piece has (`island_mode`: 0 always, 1 never, 2 below `island_area_min`)."""
    mode = int(getattr(zone, "island_mode", 0) or 0)
    return mode == 1 or (mode == 2 and piece.area >= float(getattr(zone, "island_area_min", 0.0) or 0.0))


def _stretches(fill, ring, poly, joins, border, kin, zone, pads=None, guessed: Optional[list] = None) -> tuple:
    """Step 5 in one window: (the stretches of the pad's grown outline `ring` in pieces of `fill` that join TWO items
    of the net or more - the pad itself `poly`, another pad, a track, a via (`joins`), the fill of another zone of the
    net (`kin`) -, and those in pieces that join nothing where `zone` keeps such islands; the stretches in pieces that
    join ONE item and end inside the window: islands; per piece that joins one item or none as far as the window
    shows and LEAVES the window (`border`): its stretches - open; the lengths of the stretches).
    `guessed` (B-336): a list that gets a word for every piece counted here that does NOT touch the pad itself and on
    which no pad of the net (`pads`) is seen - a stub cut off from its pad that only tracks, vias or another zone's
    fill join, or that goes on beyond the window: KiCad's filler keeps such a piece only where its copper leads to a
    pad, and that cannot be seen here (the comment above, 7)."""
    counted = island = 0
    left_open, lengths = [], []
    others = np.array(joins, dtype=object) if joins else None
    mode = int(getattr(zone, "island_mode", 0) or 0)      # KiCad's island removal: 0 always, 1 never, 2 below an area
    for part in _polygons(fill):
        if not part.intersects(ring):
            continue
        inside = ring.intersection(part)
        lines = [piece for piece in getattr(inside, "geoms", [inside])
                 if piece.geom_type in ("LineString", "LinearRing") and piece.length > 1e-4]
        if not lines:
            continue
        merged = linemerge(lines) if len(lines) > 1 else lines[0]
        found = list(getattr(merged, "geoms", [merged]))
        if len(found) == 1 and abs(found[0].length - ring.length) < 1e-6:
            continue                                      # the whole outline in copper: nothing crosses it
        touches = part.intersects(poly)
        items = 1 if touches else 0
        if kin is not None and part.distance(kin) <= 1e-6:
            items += 1
        if items < 2 and others is not None:
            shapely.prepare(part)
            items += int(np.count_nonzero(shapely.intersects(part, others)))
        if guessed is not None and not touches and (items or part.distance(border) <= 1e-6) \
                and not _kept_whatever(part, zone) \
                and not (pads and bool(np.any(shapely.intersects(part, np.array(pads, dtype=object))))):
            guessed.append("a piece of pour that no pad is seen on")   # (B-336) KiCad's filler may take it out
        if items >= 2:
            counted += len(found)
        elif part.distance(border) <= 1e-6:
            left_open.append(len(found))
        elif items == 1:
            island += len(found)                          # KiCad: an outline with a single connection
        elif mode == 0 or (mode == 2 and part.area < float(getattr(zone, "island_area_min", 0.0) or 0.0)):
            continue                                      # joins nothing: KiCad's filler takes that island out
        else:
            counted += len(found)                         # ... or keeps it, and its DRC counts the spokes into it
        lengths += [round(piece.length, 3) for piece in found]
    return counted, island, left_open, lengths


def _hangs(thermal: "Thermal", layer: ZoneLayer, window, gaps: list, holes: list, spokes: list, drills, ring, poly, joins,
           pads, kin, found: tuple, fill, grown, mask: int, reach: float, scene, me: int, shape, at, grow: float,
           longer: float) -> str:
    """(B-336) Does KiCad's VERDICT on a count hang on its prune? The fill of the last window once more, pruned
    `HAIR_MM` wider: a spoke exactly as wide as the zone's minimum width and a pocket the prune's circle only just fits
    are gone then, and so is a manual spoke that ends on such copper. KiCad's own fill may have any count between the
    two (it keeps one of two mirrored stubs of public_rp2040_minimal U3.42): '' where KiCad's verdict is the same for
    every one of them - else what it hangs on. `found`: the count as it is (its manual spokes None where they were
    not asked). The manual spokes are looked for on both fills, and the tracks whose far end KiCad's filler may take
    out (`_manual_spokes`) are counted and left out: KiCad's fill may have any of those counts too."""
    counted, island, manual = found
    minimum = thermal.minimum
    lean_fill, _laid = _filled(thermal, layer, window, gaps, holes, spokes, drills, HAIR_MM)
    lean_counted, lean_island, lean_open, _lengths = _stretches(lean_fill, ring, poly, joins, window.exterior, kin, layer.zone)
    lean_counted += sum(lean_open)
    low = (min(counted, lean_counted), min(island, lean_island))
    high = (max(counted, lean_counted), max(island, lean_island))
    likely = tracks = (manual or 0, manual or 0)
    if low[0] < minimum and high[0] + high[1] >= 1:       # the manual spokes decide for one of them: on both fills
        spans = []                                        # per fill: (the tracks that are spokes for certain, with the guessed)
        for copper, lean in ((fill, 0.0), (lean_fill, HAIR_MM)):
            guessed: List[str] = []
            certain = _manual_spokes(thermal, layer, poly, grown, mask, copper, window, reach, scene, me, shape, at, grow,
                                     longer, lean, joins, pads, guessed)
            if certain < 0:
                return "tracks that cannot be read"
            spans.append((certain, certain + len(guessed)))
        likely = (min(most for _fewest, most in spans), max(most for _fewest, most in spans))
        tracks = (min(fewest for fewest, _most in spans), likely[1])

    def verdicts(span: tuple) -> set:
        return {starved((first, second, third), minimum) for first in range(low[0], high[0] + 1)
                for second in range(low[1], high[1] + 1) for third in range(span[0], span[1] + 1)}

    if len(verdicts(likely)) > 1:
        return "KiCad's prune"
    return "a track whose far end KiCad's filler may take out" if len(verdicts(tracks)) > 1 else ""


def exact_count(thermal: "Thermal", layer: ZoneLayer, frames: Frames, poly, scene, me: int = -1, shape=None,
                at: Tuple[float, float] = (0.0, 0.0), own=None, pad=None, grow: float = 0.0,
                detail: Optional[dict] = None, resolve: bool = False,
                hair: Optional[list] = None) -> Optional[Tuple[int, int, int]]:
    """THE EXACT COUNT of one pad (the comment above says how): (the stretches of its grown outline in pieces of
    fill that join two items of the net or more; the stretches in pieces that join ONE item and nothing else - KiCad
    names those 'connected to an isolated island' and leaves them out where the pad has a spoke of the first kind or
    a manual one; the manual spokes - tracks and vias from the pad into the fill, looked for wherever the fill has a
    spoke for the pad and the counted ones are below the project's minimum), or None where the
    count cannot be made exactly (a custom pad of the pour within the window, spokes that are not KiCad's own, a zone
    drawn as several outlines). `starved(found, minimum)` is KiCad's verdict.
    The judged pad is either `pad`, a board pad where it stands (`frames` and `poly` in board coordinates), or `own`,
    a pad of `shape` (`frames` and `poly` with the part at (0, 0)). `scene`, `me`: the board without the owner `me`;
    `shape`, `at`: the part that is asked about, at its place. `grow` (mm): every hole and every gap that much larger
    (smaller when negative) and every spoke that much shorter (longer) - how sure the count is.
    A piece of fill that LEAVES the window with nothing seen that it joins beside one item is looked at in a wider
    window (`WINDOWS`) where KiCad's verdict hangs on it - with `resolve` in every case; left open, its stretches are
    among the counted ones (the first number). `detail`: a dict that is filled with what was found. `hair` (B-336): a
    list that gets a word where KiCad's VERDICT on the count HANGS ON ITS PRUNE - where the same count with the prune
    `HAIR_MM` wider is another one (a spoke exactly as wide as the zone's minimum width, a pocket the prune's circle
    only just fits) and KiCad would name the pad for one count between the two and not for another (`_hangs`): no
    refusal is lifted on such a count - and where it hangs on COPPER THE COUNT CANNOT SEE THAT KICAD'S FILLER KEEPS: a
    track whose far end lies on a piece of pour no pad of the net is seen on (`_manual_spokes`; the count returned is
    then the one KiCad would name the pad for), a stub of pour that does not touch the pad and that no pad is seen on
    (`_stretches`). None where the count cannot be made exactly - now also beside a TEXT on a
    copper layer (the model has the box that holds it for certain, KiCad cuts round the letters)."""
    model = thermal.model
    longer = thermal.max_error - END_MM + layer.width_min / 2.0 - grow
    px, py = float(at[0]), float(at[1])
    mine = spokes_as_laid(frames, longer, px, py) if own is not None else spokes_as_laid(frames, longer)
    if mine is None:
        return None
    if own is not None:
        poly = _at(poly, px, py)
    static = thermal._round(layer)
    minimum = thermal.minimum
    reach = _reach(thermal, layer, frames.gap, frames.width, grow)
    grown = poly.buffer(frames.gap / 2.0, 32)
    ring = grown.exterior
    if own is not None:                                   # the judged pad's own drilled hole
        drilled = None if own.hole is None else _at(own.hole, px, py)
    else:
        drilled = pad.hole() if pad.drill else None
    x0, y0, x1, y1 = poly.bounds
    counted = island = windows = 0
    manual = None
    certain = maybe = 0                                   # (B-336) the manual spokes that are certain, and those guessed
    stubs: List[str] = []                                 # ... and the pieces counted that no pad is seen on
    left_open, lengths, laid = [], [], []
    for wider in WINDOWS:
        if wider is None:                                 # the whole zone: every piece of its fill ends in it
            zx0, zy0, zx1, zy1 = static["own"].bounds
            window = shapely.box(min(zx0, x0) - 1.0, min(zy0, y0) - 1.0, max(zx1, x1) + 1.0, max(zy1, y1) + 1.0)
        else:
            window = shapely.box(x0 - wider * reach, y0 - wider * reach, x1 + wider * reach, y1 + wider * reach)
        near: list = []                                   # (B-336) the pads of the net that stand in the window
        gathered = _gathered(thermal, layer, window, scene, me, shape, at, grow, longer, pad, own, pads=near)
        if gathered is None:
            return None
        gaps, holes, others, joins, drills = gathered
        gaps.append(poly.buffer(frames.gap + grow))
        if drilled is not None:
            drills.append(drilled)
        fill, laid = _filled(thermal, layer, window, gaps, holes, list(mine) + others, drills)
        windows += 1
        stubs = []
        counted, island, left_open, lengths = _stretches(fill, ring, poly, joins, window.exterior, static["kin"],
                                                         layer.zone, near, stubs)
        # what the fill gives, for every way the open pieces may turn out (`more` of their stretches join something else)
        may_be = [(counted + more, island + sum(left_open) - more) for more in _sums(left_open)]
        # ---- 6: the manual spokes, wherever the COUNTED spokes may be too few (asked once: the tracks do not change) -
        #         KiCad adds them to the counted ones before it turns to the islands (B-336)
        if manual is None and any(first < minimum and first + second >= 1 for first, second in may_be):
            mask = own.mask if own is not None else model.mask_of(pad.copper_layers)
            guessed: List[str] = []
            certain = _manual_spokes(thermal, layer, poly, grown, mask, fill, window, reach, scene, me, shape, at, grow, longer,
                                     joins=joins, pads=near, guessed=guessed)
            if certain < 0:
                return None                               # (B-336) tracks on the pad that cannot be read: no exact count
            maybe = len(guessed)
            manual = certain + maybe                      # as far as can be seen (a verdict that hangs on a guess: below)
        if not left_open:
            break
        verdicts = {starved((first, second, manual or 0), minimum) for first, second in may_be}
        if len(verdicts) == 1 and not resolve:
            break                                         # whatever those pieces join, KiCad's verdict is the same
    else:
        if left_open:
            return None                                   # (the whole zone has no piece that leaves it)
    counted += sum(left_open)
    unseen = "a piece of pour that no pad is seen on" if stubs else ""
    if maybe:                                             # (B-336) tracks whose far end KiCad's filler may take out:
        verdicts = [starved((counted, island, number), minimum) for number in range(certain, certain + maybe + 1)]
        if len(set(verdicts)) > 1:                        # KiCad's verdict hangs on them - the count it names the pad for
            manual = certain + verdicts.index(True)
            unseen = "a track whose far end KiCad's filler may take out"
    if hair is not None:                                  # (B-336) does KiCad's verdict on this count hang on its prune,
        why = _hangs(thermal, layer, window, gaps, holes, list(mine) + others, drills, ring, poly, joins, near,
                     static["kin"], (counted, island, manual), fill, grown,
                     own.mask if own is not None else model.mask_of(pad.copper_layers),
                     reach, scene, me, shape, at, grow, longer) or unseen
        if why:                                           # or on copper it cannot see that KiCad keeps?
            hair.append(why)
    if detail is not None:
        detail.update(laid=[bool(value) for value in laid[:4]], points=[spoke[1] for spoke in mine], lengths=sorted(lengths),
                      counted=counted, island=island, manual=manual or 0, windows=windows, left_open=sum(left_open))
    return counted, island, manual or 0


def _sums(numbers: list) -> set:
    """Every sum of some of `numbers` (none of them: 0)."""
    sums = {0}
    for number in numbers:
        sums |= {total + number for total in sums}
    return sums


def _reach(thermal: "Thermal", layer: ZoneLayer, gap: float, width: float, grow: float) -> float:
    """How far round a pad the exact count looks: two spokes end to end, the pour's pruning, the largest clearance."""
    model = thermal.model
    return 2.0 * (max(gap, layer.gap) + thermal.max_error + layer.width_min / 2.0 + abs(grow)) + width + 2.0 * layer.width_min \
        + max(model.clearance_max, model.hole_clearance) + abs(grow) + 0.3


def _seen_kept(thermal: "Thermal", layer: ZoneLayer, poly, spot, joined: bool, pour, others, pads, border) -> Optional[int]:
    """(B-336) THE FAR END OF A MANUAL SPOKE, `spot`: does it lie on copper KiCad's FINISHED fill has, as far as the fill
    `pour` of one window (its edge `border`) shows? KiCad's filler keeps a piece of fill only where its copper leads to
    a pad of the net - a piece that joins nothing is taken out, and so is one that only a track without a pad joins
    (CHECKER-V2's scene) -, or where the zone keeps its islands.
       1  yes, and that is SEEN: there is copper, and the track itself joins it to the judged pad (`joined`: it runs on
          this layer, or a via stands at its end), or a pad of the net stands on the piece (the judged pad `poly`, one
          of `pads`), or the zone keeps the piece whatever it joins;
       0  no, and that is seen: no copper there, or a piece that ends inside the window with nothing of the net on it;
      -1  IT CANNOT BE SEEN: only tracks, vias or the fill of another zone join the piece (`others`) - they may lead
          to a pad or not;
     None  the piece goes on beyond the window with no pad seen on it: a wider window may show one."""
    piece = next((part for part in _polygons(pour) if part.covers(spot)), None)
    if piece is None:
        return 0
    if joined or piece.intersects(poly) or _kept_whatever(piece, layer.zone):
        return 1
    if pads and bool(np.any(shapely.intersects(piece, np.array(pads, dtype=object)))):
        return 1
    if piece.distance(border) <= 1e-6:
        return None
    kin = thermal._round(layer)["kin"]
    if (kin is not None and piece.distance(kin) <= 1e-6) \
            or (others and bool(np.any(shapely.intersects(piece, np.array(others, dtype=object))))):
        return -1
    return 0


def _manual_spokes(thermal: "Thermal", layer: ZoneLayer, poly, grown, mask: int, fill, window, reach: float, scene, me: int,
                   shape, at: Tuple[float, float], grow: float, longer: float, lean: float = 0.0, joins=None, pads=None,
                   guessed: Optional[list] = None) -> int:
    """KiCad's DRC where the fill gives a pad too few spokes: every track and via joined to the pad (copper of its net
    on a layer of the pad that touches it) with one end inside the pad's outline grown by half the gap (`grown`) and
    the OTHER end in the zone's fill on this layer counts as a spoke more - whatever layer the track runs on. Read from
    the board's own tracks and vias (the scene's copper is the board's tracks, then its vias, then the drawings - where
    that is not so they cannot be counted: -1, and no exact count is made. B-336: with KiCad's island rule 'no manual
    spoke' is not the cautious side any more - a pad in an island with ONE track is named, with none it is not).
    THE FILL AT THE FAR END IS KICAD'S FINISHED FILL (B-336): pruned as `_pruned` does it - a pocket the prune deletes
    holds no end of a spoke -, and without the pieces KiCad's filler takes out (`_seen_kept`). It is looked at in the
    window of the count where the end lies in it, else in a window round the end - and in one four times as wide where
    the piece goes on with no pad seen on it.
    -> the tracks that are spokes FOR CERTAIN. `guessed`: a list that gets a word for every track that MAY be one - its
    far end lies on copper, but the count cannot see that KiCad keeps that copper (only tracks, vias or another zone's
    fill join the piece; no pad is seen on it within the wider window; the pour there cannot be cut): KiCad's verdict
    must not hang on such a track (`exact_count`). `lean`: the fill pruned that much wider (`HAIR_MM`); `joins`, `pads`:
    the other copper of the net in `window`, and the pads among it."""
    board, group = thermal.model.board, scene.copper
    tracks, vias = board.tracks, board.vias
    if group is None or len(group) < len(tracks) + len(vias):
        return -1 if (len(tracks) or len(vias)) else 0    # tracks the scene does not show: not counted, and not 'none'
    net = scene.nets.get(layer.net, -1)
    count = 0
    for index in group.near(np.array([poly], dtype=object), 0.0)[1]:
        if group.net_id[index] != net or not (group.mask[index] & mask):
            continue
        if index < len(tracks):
            if group.kind[index] != "Track":
                return -1
            ends = (tracks[index].start, tracks[index].end)
        elif index < len(tracks) + len(vias):
            if group.kind[index] != "Via":
                return -1
            via = vias[index - len(tracks)]
            ends = ((via.x, via.y), (via.x, via.y))
        else:
            continue
        if grown.covers(Point(ends[0])):
            far = ends[1]
        elif grown.covers(Point(ends[1])):
            far = ends[0]
        else:
            continue
        spot = Point(far)
        # the track's own copper joins the piece it ends on to the pad where it runs on this layer - and so does a via
        # of the net that stands at the end of a track of another layer
        joined = bool(group.mask[index] & layer.bit) or any(
            group.kind[other] == "Via" and group.net_id[other] == net and (group.mask[other] & layer.bit)
            and (group.mask[other] & group.mask[index]) for other in group.near(np.array([spot], dtype=object), 0.0)[1])
        seen = None
        if window.covers(spot):
            seen = _seen_kept(thermal, layer, poly, spot, joined, fill, joins, pads, window.exterior)
        for wider in WINDOWS[:2]:                         # the pour round the far end, cut the same way; four times as wide
            if seen is not None:
                break
            there = shapely.box(far[0] - wider * reach, far[1] - wider * reach, far[0] + wider * reach, far[1] + wider * reach)
            near: list = []
            gathered = _gathered(thermal, layer, there, scene, me, shape, at, grow, longer, pads=near)
            if gathered is None:
                seen = -1                                 # (a custom pad of the pour, a text: the fill cannot be cut there)
                break
            # (with the spokes of the pads that stand there: a track often ends on one)
            pour, _laid = _filled(thermal, layer, there, gathered[0], gathered[1], gathered[2], gathered[4], lean)
            seen = _seen_kept(thermal, layer, poly, spot, joined, pour, gathered[3], near, there.exterior)
        if seen is None or seen < 0:
            if guessed is not None:
                guessed.append(f"the track that ends at ({far[0]:.3f}, {far[1]:.3f})")
        elif seen:
            count += 1
    return count
