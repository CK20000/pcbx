"""
pcbx.fanout.values - the numbers of the inward fan-out, declared in the parameter registry (pcbx.params, F6-1;
swarm/INTERFACES.md C.3 and B.5).

    params.resolve("fanout.pad_web", context).value

The via, the clearance and the stub width a footprint's decision is calculated with are read from rules.json - what
most of the part's own nets have (pcbx.fanout.decide.inputs_for); the four `fanout.via_*`, `fanout.clearance` and
`fanout.stub_width` here are only the answer for a part none of whose nets the rules know.
"""
from __future__ import annotations

from .. import params

GROUP = "Fan-out"
TABLE = "knowledge/research/fanout.md section 3"


def _constant(key: str, unit: str, value, what: str, reason: str, source: str) -> None:
    params.declare(key, unit=unit, group=GROUP, what=what, value=value, origin="assumed", reason=reason, source=source)


_constant("fanout.min_pads", "count", 6, "surface pads from which a footprint is an IC whose fan-out is decided",
          "used only where no classification says which parts are ICs: a passive, a diode or a transistor has two to "
          "five pads and nothing under its body; every package with a pad ring on the boards of the benchmark has six or "
          "more (B-301's survey of 22 boards)", "work/BUILDER-B/scratch/b301_footprints.json")
_constant("fanout.exposed_factor", "ratio", 4.0, "how many times the usual pad's area a pad inside the ring has to have to be an exposed pad",
          "the thermal pad of a QFN, SON or HTSSOP is tens of times a lead's land; a corner land or a wider supply land is "
          "at most twice. Where ONE pad alone lies inside the ring, half this factor is enough: the thermal pad of a "
          "1 x 1 mm UDFN-4 is 0.48 x 0.48 mm against lands of 0.40 x 0.25 mm, 2.3 times (the owner's H743: U201)", TABLE)
_constant("fanout.pad_web", "mm", 0.1, "least distance between a pad and a via that does not stand in it",
          "the solder mask has to hold between the pad's opening and the via: a web of 0.1 mm is the smallest the fabs of "
          "the profiles print (ASSUMED until the manufacturing profile carries the figure itself)",
          "knowledge/preferences.yaml manufacturing.profiles (design_min); " + TABLE)
_constant("fanout.via_diameter", "mm", 0.45, "via diameter of the fan-out where rules.json knows none of the part's nets",
          "the via of the worked example and of the owner's own board (0.45 / 0.2 mm, 125 of them under one LQFP-100)", TABLE)
_constant("fanout.via_drill", "mm", 0.2, "via drill of the fan-out where rules.json knows none of the part's nets",
          "the via of the worked example and of the owner's own board (0.45 / 0.2 mm)", TABLE)
_constant("fanout.clearance", "mm", 0.1, "copper clearance of the fan-out where rules.json knows none of the part's nets",
          "the clearance of the worked example (the profiles' least clearance is at or below it)", TABLE)
_constant("fanout.stub_width", "mm", 0.15, "width of a pin's stub where rules.json knows none of the part's nets",
          "the signal track of the worked example: 0.15 mm, the nominal track of the manufacturing profile",
          "knowledge/preferences.yaml manufacturing.profiles (design_min.track_nominal_mm); " + TABLE)

_constant("fanout.rungs", "count", 3, "via sites a pin is offered on its own inward axis (the first row and the rows behind it)",
          "the staggered pattern needs two rows at 0.4 to 0.5 mm pitch with the usual via; one row more gives the choice "
          "room where foreign copper under the body takes a site (the owner's board: 23 of 45 supply vias under the "
          "LQFP-100 stand 0.3 to 1.5 mm behind the inner pad ends)", TABLE + "; section 2 row 10")

_constant("fanout.reach_mm", "mm", 2.0, "how far behind the first row a pin's via may stand, where its nearer sites are taken",
          "a part on the other side of the board takes the sites straight under the pad row (a decoupling capacitor, a "
          "test point, a connector's pad): the owner's board has supply vias up to 1.5 mm behind the inner pad ends of "
          "its LQFP-100 - a third more than that is offered", TABLE + "; section 2 row 10")
_constant("fanout.sidesteps", "count", 2, "half pitches a via site may lie to either side of the pin's own axis, where its "
          "nearer sites are taken",
          "a pad of a part on the other side is 0.5 to 1 mm wide and takes the sites of two or three neighbouring pins "
          "at once: one pitch aside is the next free column. The stub then has two pieces - straight inward, then at 45 "
          "degrees - and its bend lies behind the ends of the pads", TABLE)
_constant("fanout.ep_pitch_mm", "mm", 1.0, "pitch of the vias pcbx lays in an exposed pad",
          "the vendors' land patterns: thermal vias on a pitch of about 1.0 mm with a drill of 0.3 mm (0.33 mm or "
          "smaller: less solder is lost into the hole); never nearer than the net's own via and the hole-to-hole "
          "distance of the board allow",
          "Texas Instruments SLUA271 (QFN and SON PCB Attachment); Texas Instruments SLMA002 (PowerPAD Thermally Enhanced Package)")
_constant("fanout.ep_vias_max", "count", 9, "how many vias pcbx lays in one exposed pad at most",
          "three by three at the vendors' pitch covers the pad of a 5 x 5 mm QFN; a larger pad is a power tab and its "
          "copper is F2's (a region, not a via array). Never fewer than the pad's current needs", TABLE)

# B-303 (F3-3): the fan-out before the router of the route stage (pcbx.fanout.first)
_constant("fanout.first_share", "ratio", 0.1, "the share of the time a run has left that the fan-out before the router may take "
          "(F2's regions and KiCad's check of them included)",
          "measured 2026-12-07 on the benchmark's route rows: the fan-out of every IC with KiCad's check of the regions took "
          "12 s of synth_g4_6layer's 600 s, 62 s of esc_rev1's 1800 s and about 150 s of h743_fc's 3600 s - 2 to 4 % of "
          "the limit; a tenth leaves it room on a larger board and takes little from the router. A part that is not "
          "begun inside this time leaves outward (v1's escape); regions that would not be checked inside it are not drawn",
          "work/BUILDER-B/scratch/b303 (the rows' log.txt)")
_constant("fanout.first_least_s", "s", 30.0, "the least time the fan-out before the router needs to be begun at all",
          "loading the board and building the router's fields for the exact check takes 5 to 40 s on the boards of the "
          "benchmark before the first pin is looked at: a run whose share is smaller (a limit under 300 s) goes to the "
          "router at once, as it did",
          "work/BUILDER-B/scratch/b303 (the rows' log.txt)")

DECLARED = ("fanout.min_pads", "fanout.exposed_factor", "fanout.pad_web", "fanout.via_diameter", "fanout.via_drill",
            "fanout.clearance", "fanout.stub_width", "fanout.rungs", "fanout.reach_mm", "fanout.sidesteps", "fanout.ep_pitch_mm",
            "fanout.ep_vias_max", "fanout.first_share", "fanout.first_least_s")
