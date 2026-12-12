"""HOW THE FIXTURE area_row WAS MADE (task A-105; kept for the record, no test runs it).

THREE BLOCKS FOR THREE AREAS IN A ROW, made from the fixture c/place_loop without KiCad (a change of the file's text
alone - the parts stand off the board as they do there; `pcbx area place` sets them into their areas):

    the parts that stay     R1 (for the area on the left), Q2 and R3 (the area in the middle), U1 (the area on the right)
    the nets that stay      /LINK   R1.1 - U1.7      from the first area to the third: it has to cross the middle one
                            /CTRL   Q2.1 - R3.1      inside the middle area
    every other pad of the four parts carries no net; the connector, the converter, the crystal and the rest are gone.
    /LINK and /CTRL are the fixture's /SENSE and /GL under plain names: nothing in a name asks for a class of its own.

The scene (pcbx/tests/test_area_reserve.py): the middle area reaches from the upper to the lower edge of the board and
is closed on both layers - /LINK can pass it only through the CHANNEL it keeps free.

    python pcbx/tests/fixtures/a/make_row_scene.py <out folder>      (cwd: the tree)
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from pcbx import sexpr

KEEP = {"R1": ("1",), "U1": ("7",), "Q2": ("1",), "R3": ("1",)}       # part -> the pads that keep their net
NAMES = {'"/SENSE"': '"/LINK"', '"/GL"': '"/CTRL"'}

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
fixture = Path("pcbx/tests/fixtures/c/place_loop.kicad_pcb")
made = out / "area_row.kicad_pcb"
shutil.copyfile(fixture, made)
document = sexpr.load(made)
kept = []
for node in list(document.root.children("footprint")):
    reference = next((child.values()[1] for child in node.children("property") if child.values()[:1] == ["Reference"]), "")
    if reference not in KEEP:
        document.root.remove(node)
        continue
    kept.append(reference)
    for pad in node.children("pad"):
        if pad.values()[0] not in KEEP[reference]:
            pad.remove_children("net")
text = document.dumps()
for old, new in NAMES.items():
    assert text.count(old) == 3, (old, text.count(old))              # the net's own line and its two pads
    text = text.replace(old, new)
made.write_text(text, encoding="utf-8", newline="")
shutil.copyfile(fixture.with_suffix(".kicad_pro"), out / "area_row.kicad_pro")
print("parts", sorted(kept), "bytes", len(text))
