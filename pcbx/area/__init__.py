"""
pcbx.area - areas of a board: a polygon, a layer set and the parts selected for it (v2, feature F1).

    from pcbx import area

    index = area.Index(project)                       # every footprint in ONE functional block and ONE sheet
    index.as_dict()                                   # the JSON of `pcbx area blocks <project>`
    picked = index.resolve(blocks=["U301_buck"], sheets=["/Sensors/"], refs=["C12"])
    picked.parts                                      # the part keys, in natural order

    one = area.Area("power", polygon=[(10, 10), (40, 10), (40, 30), (10, 30)], layers=["F.Cu", "B.Cu"],
                    parts=picked.parts, selection=picked.asked)
    area.Area.from_dict(one.to_dict()) == one         # an area round-trips through JSON
    areas = area.AreaSet("H743_FC", [one]); areas.save(path); area.AreaSet.load(path)
    area.from_rule_areas(board)                       # the areas a board carries as KiCad rule areas `pcbx:<id>`

    from pcbx.area import place                       # task A-102, behind the switch V2-AREA-PLACE
    result = place.place(project_copy, one)           # the parts of the area placed INSIDE its polygon
    result.state, result.placed, result.unplaced      # "placed" | "not_all_placed", part keys
    result.save(new_board_path)                       # KiCad's own code moves the parts; never the input

The method is the one of knowledge/research/areas_and_routability.md (task A-001, decision D-015): an area is a
soft block that is hardened - reservations first, placement, boundary pins, the proof by routing and KiCad's DRC,
then lock and abstract. This package holds the model and the selection (task A-101) and the placement inside an
area (pcbx.area.place, task A-102; its values: pcbx.area.values); proof, pins and channels follow in their own
modules.

Everything here is behind the switch V2-AREA (pcbx.improve): the commands `pcbx area ...` answer only when it is
kept or tried; `area place` needs V2-AREA-PLACE as well. Nothing of v1 calls into this package. What v1's placer
got for it stays inert without it: pcbx.place.legal's kind `area` and pcbx.place.candidates.search_box read
`model.keep_in`, pcbx.place.loop reads `model.area_room` - attributes that pcbx.area.place sets and nobody else.
"""
from .model import SCHEMA, Area, AreaError, AreaSet, dumps, from_rule_areas, rule_area_expr
from .select import Index, Selection, natural_key

SWITCH = "V2-AREA"

__all__ = ["SCHEMA", "SWITCH", "Area", "AreaError", "AreaSet", "Index", "Selection", "dumps", "from_rule_areas",
           "natural_key", "rule_area_expr"]
