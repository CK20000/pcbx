"""HOW THE FIXTURES nudge_blocked AND nudge_narrow WERE MADE (task A-501; kept for the record, no test runs it).

A board of two halves joined by a NECK, made from the fixture c/place_loop: U1 stands on the left half, R1 on the
right one, and the one connection of the net /SENSE (U1.7 - R1.1) has to pass the neck. In the neck stands a two-pad
part on each side of the board (C7 on the front, C6 on the back - the capacitors of a converter that has no place:
no rule distance holds them). The board edge keeps copper 0.5 mm away:

    nudge_blocked   neck 2.22 mm: beside the capacitor 0.48 mm are free where the track with its clearances needs
                    0.60 - the path is BLOCKED BY ONE PART, and 0.15 mm of that part open it
    nudge_narrow    neck 1.90 mm: no move of a part opens a path

    nudge_proof     neck 2.22 mm, `--alone`: only U1, R1, C7 and the connector J1 are on the board and only /SENSE
                    (U1.7 - R1.1) and +3V3 (U1.1 - U1.8) are left to join; the other pads of the four parts carry no
                    net. The scene of the PROOF (task A-103 / A-502): an area on F.Cu alone round U1, R1 and C7 is
                    proven after ONE nudge of C7

    area_neck       `--alone --plain`: the same four parts on the same places, the board with its PLAIN outline
                    (100..160 x 100..140). The neck is then the shape of an AREA drawn on the board, not of the
                    board itself: the scene of the GROWTH (task A-103, pcbx/tests/test_area_prove.py) - an area
                    whose neck is too narrow by a track grows there, over free ground, and is proven

    python pcbx/tests/fixtures/a/make_nudge_scene.py <out folder> [neck height mm] [--alone] [--plain]   (cwd: the tree)

KiCad's own code moved the parts and wrote the two boards (2026-12-07, KiCad 9.0.6); the files were copied as they
came, named nudge_blocked / nudge_narrow.
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from pcbx.project import Project

out = Path(sys.argv[1])
neck = float(sys.argv[2]) if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else 2.22
ALONE = "--alone" in sys.argv      # the scene of the PROOF (nudge_proof): only U1, R1, C7 and J1 are left on the board,
#                                    and only two nets are left to join - /SENSE through the neck and +3V3 at U1
PLAIN = "--plain" in sys.argv      # the scene of the GROWTH (area_neck): the board keeps its plain outline
if out.exists():
    shutil.rmtree(out)
(out / "made").mkdir(parents=True)
fixture = Path("pcbx/tests/fixtures/c/place_loop.kicad_pcb")
text = fixture.read_text(encoding="utf-8")
old = """	(gr_rect
		(start 100 100)
		(end 160 140)
		(stroke
			(width 0.1)
			(type solid)
		)
		(fill no)
		(layer "Edge.Cuts")
		(uuid "a208200a-678f-549f-8c33-74ce227e3fbf")
	)
"""
assert text.count(old) == 1
y0, y1 = round(120.0 - neck / 2.0, 4), round(120.0 + neck / 2.0, 4)
corners = [(100, 100), (120, 100), (120, y0), (130, y0), (130, 100), (160, 100), (160, 140), (130, 140), (130, y1), (120, y1), (120, 140), (100, 140)]
new = "\t(gr_poly\n\t\t(pts " + " ".join(f"(xy {x:g} {y:g})" for x, y in corners) + ")\n\t\t(stroke\n\t\t\t(width 0.1)\n\t\t\t(type solid)\n\t\t)\n\t\t(fill no)\n\t\t(layer \"Edge.Cuts\")\n\t\t(uuid \"a208200a-678f-549f-8c33-74ce227e3fbf\")\n\t)\n"
made = out / "made" / "nudge_blocked.kicad_pcb"
made.write_text(text if PLAIN else text.replace(old, new), encoding="utf-8", newline="")
shutil.copyfile(fixture.with_suffix(".kicad_pro"), out / "made" / "nudge_blocked.kicad_pro")
if ALONE:
    # the parts that stay, and the pads that keep their net: everything else of the fixture would ask the proof for
    # exits and for connections of its own through the neck (measured on the scene with every part: the copper of
    # VIN and GND took the neck before /SENSE came)
    from pcbx import sexpr
    keep_nets = {"U1": ("1", "7", "8"), "R1": ("1",), "C7": ("1",), "J1": ("1", "2", "3", "4")}
    document = sexpr.load(made)
    for node in list(document.root.children("footprint")):
        reference = next((child.values()[1] for child in node.children("property") if child.values()[:1] == ["Reference"]), "")
        if reference not in keep_nets:
            document.root.remove(node)
            continue
        for pad in node.children("pad"):
            if pad.values()[0] not in keep_nets[reference]:
                pad.remove_children("net")
    made.write_text(document.dumps(), encoding="utf-8", newline="")
project = Project.open(made)
board = project.board()
print("outline", [round(value, 3) for value in board.outline.bounds], "area", round(board.outline.area, 2),
      "footprints", sorted(fp.ref for fp in board.footprints)[:20])
board.move_footprint("U1", x=111.0, y=108.0)
board.move_footprint("R1", x=140.0, y=120.0)
board.move_footprint("C7", x=125.0, y=120.0)          # the converter's capacitors: U2 has no place, no rule
if not ALONE:
    board.move_footprint("C6", x=125.0, y=120.0, side="B")  # distance holds them where they stand
shutil.copyfile(fixture.with_suffix(".kicad_pro"), out / "nudge_blocked.kicad_pro")
shutil.copyfile(fixture.with_suffix(".classes.json"), out / "nudge_blocked.classes.json")
written = board.save(out / "nudge_blocked.kicad_pcb", apply_moves=True)
print("SCENE", written)
