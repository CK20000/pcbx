"""
pcbx.place - the placer (BUILDER-C).

    pcbx.place.model      Model: movable and fixed parts, courtyards per side, outline, rule areas, obstacles
    pcbx.place.legal      check / check_many: is this a place a part may take? (Verdict with every reason)
    pcbx.place.metrics    wire length and density of a placement
    pcbx.place.blocks     blocks(project, classes) -> blocks.json: what is placed, routed and locked together
    pcbx.place.score      the tiers of a place: hard rules, rule distances, wire length, room (the owner's limits)
    pcbx.place.candidates Plan, around, anchor_places, survey: legal places of a part of a block, best first

    from pcbx.place import Model
    model = Model.open(project)                       # pcbx.project.Project
    model.legal("C12", 101.5, 80.25, rot=90)          # -> Verdict; bool(verdict) is True for a legal place
    model.move("C12", 101.5, 80.25, rot=90)           # in the model; an illegal place or a fixed part is refused
    model.save(run_folder / "board.kicad_pcb")        # KiCad applies the moves; the input is never written

    import pcbx.place
    data = pcbx.place.blocks(project, classes)        # swarm/INTERFACES.md 3 and 5.5

    from pcbx.place import candidates
    plan = candidates.Plan(project, classes)          # model + blocks + limits; nothing is moved
    found = candidates.around(plan, "C12")            # legal places round the pin it belongs to, scored
    found.best(5)                                     # [(x, y, rot, side), ...] five different places, best first

`pcbx.place.blocks` is the FUNCTION (INTERFACES 3 fixes that name); its module is pcbx/place/blocks.py - import
other names from it with `from pcbx.place.blocks import block_of, schematic_places, report`.

The placer itself (B-502):

    pcbx.place.loop       the block loop: floor plan, anchors, sets, places taken back; route_block / before_block hooks
    pcbx.place.placer     Placer: place a block, route it, look at its escapes, lock it - the owner's method
    pcbx.place.run        command_place / command_all: the stages behind `python -m pcbx place | all`

    result = pcbx.place.place(project_copy, classes=None, rules=None, options={"out": folder, "time_limit": 600})
    result.exit_code, result.out, result.run          # a pcbx.run.RunResult (INTERFACES 3 and 5.6)
"""
from . import candidates, legal, metrics, score
from . import blocks as _blocks_module
from .legal import Reason, Verdict, Verdicts
from .model import Model, Part, PlaceError, Shape

blocks = _blocks_module.blocks          # the name of INTERFACES 3 (it takes the place of the submodule attribute)


def place(project_copy, classes=None, rules=None, options=None):
    """pcbx.place.place(project_copy, classes, rules, options) -> RunResult (INTERFACES 3): see pcbx.place.run.place.
    (Imported when it is called: `import pcbx.place` loads neither the router nor the run frame.)"""
    from .run import place as run_place
    return run_place(project_copy, classes, rules, options)


__all__ = ["Model", "Part", "PlaceError", "Shape", "Reason", "Verdict", "Verdicts", "legal", "metrics", "blocks",
           "candidates", "score", "place"]
