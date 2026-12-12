"""
pcbx.area.values - the values the area features need, each DECLARED with its reason and read through the registry
(pcbx.params, swarm/INTERFACES.md C.3 and A.7; the owner's F6: no value has to be edited, every value shows why).

    from pcbx import params
    from pcbx.area import values                      # the declarations happen at import
    context = params.Context(project=project, board=board, rules=rules)
    margin = params.resolve("area.margin", context)   # .value (mm), .origin, .reason, .trail

    key              unit   what
    area.margin      mm     the room an area keeps between its edge and its parts
    area.grow.steps  count  how often an area that is not proven is grown before it is refused

No number of this module is tuned to a board: each is calculated from the rules in force, or is a constant with the
place it comes from.
"""
from __future__ import annotations

from .. import params
from ..designrules import KICAD_DEFAULT_CLASS

GROUP = "Areas"


def _clearances(context) -> list:
    """[(what, mm)] - every copper clearance the rules in force ask for: the board's minimum and each net class."""
    default = float(KICAD_DEFAULT_CLASS["clearance"])          # KiCad's own default net class
    project = getattr(context, "project", None)
    if project is None:
        return [("KiCad's default net class (no project is given)", default)]
    design = project.rules()
    found = []
    minimum = design.minima.get("min_clearance")
    if isinstance(minimum, (int, float)) and minimum > 0:
        found.append(("the board's minimum clearance", float(minimum)))
    for name in sorted(design.classes):
        clearance = design.classes[name].get("clearance")
        if isinstance(clearance, (int, float)) and clearance > 0:
            found.append((f"net class {name}", float(clearance)))
    return found or [("KiCad's default net class (the project names no clearance)", default)]


def _area_margin(context) -> params.Value:
    """Half the largest copper clearance of the rules in force. Two neighbouring areas each keep it, so whatever
    their parts draw as a courtyard, copper of the one is a full clearance from copper of the other - and the edge
    between them stays free for the exits that cross it. Clearances INSIDE an area and to everything that stands
    are kept by the placement model as on any board: this margin adds nothing to them."""
    found = _clearances(context)
    what, largest = max(found, key=lambda entry: (entry[1], entry[0]))
    margin = round(largest / 2.0, 4)
    trail = [{"what": name, "value": value, "unit": "mm", "source": "the project's design rules"} for name, value in found]
    return params.Value(margin, "calculated",
                        f"half of the largest copper clearance in force ({largest:g} mm, {what}): two areas that both "
                        f"keep it leave a full clearance between their parts",
                        trail=trail, rule="the largest clearance, halved",
                        floor={"value": 0.0, "what": "an area's edge itself: a part may touch it, never cross it"})


params.declare("area.margin", unit="mm", group=GROUP,
               what="room an area keeps between its edge and its parts", calc=_area_margin)

params.declare("area.grow.steps", unit="count", group=GROUP,
               what="how often an area that is not proven is grown before it is refused",
               value=3, origin="assumed",
               reason="a cut lacks part of one track and its clearances: one growth by that lack opens it, a second "
                      "and a third follow where the grown area shows its next narrowest place. An area that needs "
                      "more is too small for its parts: its placement has to change, not its edge. ASSUMED - the "
                      "same number as the rounds of the nudge (pcbx.nudge.path.ROUNDS); to be measured on the "
                      "areas of the benchmark boards",
               source="pcbx/area/values.py (task A-103)")
