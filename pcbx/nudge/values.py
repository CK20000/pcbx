"""
pcbx.nudge.values - the values of the nudge (F5), each DECLARED with its reason and read through the registry
(pcbx.params, swarm/INTERFACES.md C.3 and A.7; the owner's F6: no value has to be edited, every value shows why).

    key                   unit   what
    nudge.passive_max     mm     farthest a two-pad part is moved to open a path
    nudge.via_max         mm     farthest a via is shifted to open a path                (for the callers that shift vias)
    nudge.track_max       mm     farthest a track is pushed sideways to open a path      (for the callers that push tracks)
    nudge.rotate_passive  -      may a two-pad part be turned by a half turn in place
    nudge.step            mm     the grid a nudged part lands on
    nudge.margin          mm     room a nudged part keeps beyond every clearance

The three limits and the half turn are the owner's standing approval for what recovery may move WITHOUT ASKING
(knowledge/preferences.yaml placement.nudges, from his layout notes): they are read from the knowledge base when
they are asked for - no number of them stands in the code - THROUGH THE REGISTRY'S OWN RECORD of that number
(`pref.placement.nudges.<name>`, pcbx.params.known, task C-601), so that the trail of a nudge's limit leads to the
line of the knowledge base it comes from. HOW FAR a part really moves is calculated per cut from what the path
needs (pcbx.nudge.widen); these values only bound it.
"""
from __future__ import annotations

from .. import knowledge, params
from ..place import candidates

GROUP = "Nudge"
WHERE = "knowledge/preferences.yaml placement.nudges"


def _of_the_knowledge_base(name: str, context):
    """(the value of placement.nudges.<name> as it is in force, where it was read): the registry's own record of that
    number of the knowledge base (`pref.placement.nudges.<name>`, pcbx.params.known) - or, where the registry cannot
    load the knowledge base's records, the knowledge base itself."""
    from ..params import values as registry
    key = f"pref.placement.nudges.{name}"
    if registry.knowledge_base() is not None and params.is_declared(key):
        return params.resolve(key, context).value, f"{key} ({WHERE}.{name})"
    return knowledge.load().pref["placement"]["nudges"][name], f"{WHERE}.{name}"


def _approved(name: str, what: str, note: str):
    """The calculation of one of the owner's limits: read from the knowledge base as it is in force."""
    def calc(context) -> params.Value:
        found, where = _of_the_knowledge_base(name, context)
        value = float(found)
        return params.Value(value, "assumed",
                            f"the owner's standing approval for recovery: {what} ({note})",
                            trail=[{"what": what, "value": value, "unit": "mm", "source": where}],
                            rule="the approved limit as it stands; the move itself is calculated from the cut",
                            floor={"value": 0.0, "what": "no move at all"})
    return calc


def _half_turn(context) -> params.Value:
    found, where = _of_the_knowledge_base("passive_rotate_180", context)
    allowed = bool(found)
    return params.Value(allowed, "assumed",
                        "the owner's standing approval: a two-pad part may be turned by a half turn in place "
                        "(his notes: C602 turned 180 degrees)",
                        trail=[{"what": "half turn of a two-pad part", "value": allowed, "unit": "", "source": where}])


params.declare("nudge.passive_max", unit="mm", group=GROUP, what="farthest a two-pad part is moved to open a path",
               calc=_approved("passive_move_max_mm", "a passive may be moved up to this far without asking",
                              "sources/FC/H743_FC/LAYOUT_NOTES.md:222"))
params.declare("nudge.via_max", unit="mm", group=GROUP, what="farthest a via is shifted to open a path",
               calc=_approved("via_shift_max_mm", "a via may be shifted up to this far",
                              "sources/FC/H743_FC/LAYOUT_NOTES.md:187"))
params.declare("nudge.track_max", unit="mm", group=GROUP, what="farthest a track is pushed sideways to open a path",
               calc=_approved("track_nudge_max_mm", "a neighbouring track may be nudged sideways up to this far",
                              "sources/FC/H743_FC/LAYOUT_NOTES.md:187"))
params.declare("nudge.rotate_passive", unit="", group=GROUP, what="may a two-pad part be turned by a half turn in place",
               calc=_half_turn)
params.declare("nudge.step", unit="mm", group=GROUP, what="grid a nudged part lands on",
               value=candidates.FINE_STEP_MM, origin="assumed",
               reason="the fine grid of the placer: a nudged part lands on the grid of every place pcbx chooses, so a "
                      "move is the need rounded up to it",
               source="pcbx/place/candidates.py FINE_STEP_MM")
params.declare("nudge.margin", unit="mm", group=GROUP, what="room a nudged part keeps beyond every clearance",
               value=candidates.MARGIN_MM, origin="assumed",
               reason="the room the placer adds to every clearance for a place it chooses: a nudged place is a place "
                      "pcbx chose",
               source="pcbx/place/candidates.py MARGIN_MM")
