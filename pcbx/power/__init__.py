"""
pcbx.power - the power region manager of pcbx v2 (F2; knowledge/research/power_regions.md, swarm/DECISIONS.md D-017).

    plan = pcbx.power.layers(project, classes, currents)       F2-1: which inner layers are ground planes, which carry
                                                               power regions, which rail on which layer - each with its
                                                               reason; the designer's own choice beside it (layer_choice.py)
    result = pcbx.power.build(board, plan, rules, design, ...)  F2-2: the regions shaped from the terminals of the rails
    result = pcbx.power.follow(board, plan, rules, design, ...) ... and re-shaped after vias moved, came or went
    reach = pcbx.power.Reach(board, plan, rules, design)        where a via of a rail can still be joined to its region
    pcbx.power.terminals(board, net, layer, rules)              the vias and through-hole pads a region has to reach
    pcbx.power.left_to_the_board(board, rails)                  the rails the board carries itself: a zone pcbx did not
                                                               draw is never given up (one rule for all of the above)
                                                               (regions.py, behind the switch V2-POWER-REGIONS)

The method of F2 is "skeleton first, width first, KiCad fills": per rail a tree over the vias that need it, each
branch passable only where the IPC-2152 width of ITS current fits (planner.py, on the room of room.py); one KiCad
zone per rail and layer; KiCad's fill, KiCad's DRC and the judge's neck measure decide.

Every number this package uses is declared in `pcbx.power.values` through the parameter registry (pcbx.params) and
carries its unit, origin and reason.
"""
from .layer_choice import layers, rail_facts  # noqa: F401

_REGIONS = ("build", "follow", "Reach", "terminals", "judge", "rails_of", "left_to_the_board", "of_copper", "NOT_OF_COPPER")


def __getattr__(name: str):
    """The regions are loaded when they are asked for: they bring v1's router fields with them (numba), which the
    choice of the layers does not need."""
    if name in _REGIONS:
        from . import regions
        return getattr(regions, name)
    raise AttributeError(f"module 'pcbx.power' has no attribute {name!r}")
