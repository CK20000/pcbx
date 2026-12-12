"""pcbx - offline expert-system placer + router for KiCad.

Foundation modules (written by the coordinator before the workers started; interfaces in swarm/INTERFACES.md):
    pcbx.sexpr        lossless S-expression tree
    pcbx.kfile        .kicad_pro / .kicad_dru / S-expression files, byte-identical round trip
    pcbx.geom         geometry helpers (KiCad coordinates, pad outlines, arcs)
    pcbx.board        Board model: the data format between all modules; copper edits with undo
    pcbx.designrules  the rules KiCad's DRC enforces (board setup, net classes, .kicad_dru)
    pcbx.project      one project: board, schematic, project file, rules file; working copies
    pcbx.kicad        every call into KiCad (kicad-cli, KiCad's Python)
    pcbx.knowledge    knowledge/*.yaml
    pcbx.holdout      guard round the holdout boards
    pcbx.twin         part classification vendored from kicad_plugin/twinlib
"""
from pathlib import Path

__version__ = "2.0.0"


def _find_root() -> Path:
    """The ES folder: the first parent that holds both knowledge/ and boards/."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "knowledge").is_dir() and (parent / "boards").is_dir():
            return parent
    return here.parent.parent


ROOT = _find_root()
