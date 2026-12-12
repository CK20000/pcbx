"""
pcbx.twin - part classification vendored from the owner's KiCad digital twin (kicad_plugin/twinlib).

    from pcbx.twin import load_components
    comps, result = load_components("x.kicad_pcb")
    result["components"]["U301"]["class"]                  # 'buck', 'mcu', 'capacitor', 'mosfet', 'gate_driver', ...
    result["class_summary"]                                # {'capacitor': 76, 'resistor': 43, ...}

The modules here are unchanged copies (a header names the origin). `models/parts.yaml` is the part library of
the twin: 40 part classes with their evidence rules; add or correct a part there (see the comments in the file
and README.md "adding part knowledge").
"""
from __future__ import annotations

from pathlib import Path

PARTS_YAML = Path(__file__).resolve().parent / "models" / "parts.yaml"


def load_components(pcb_path, schematic: bool = True):
    """Read a board (and its schematic when it lies beside it) with the twin's readers and classify every part.
    Returns (components, classification): the component views keyed by reference, and the twin's result
    {"component_count", "class_summary", "components": {ref: record with "class", "evidence", pin roles ...}}."""
    from . import classify, kicad_pcb, kicad_sch, partlib
    board = kicad_pcb.load_board(pcb_path)
    sch = None
    if schematic:
        root = kicad_sch.find_root_schematic(pcb_path)
        if root is not None:
            sch = kicad_sch.load_schematic(root)
    comps = classify.build_components(board, sch)
    library = partlib.PartLibrary(PARTS_YAML)
    return comps, classify.classify_board(comps, library)
