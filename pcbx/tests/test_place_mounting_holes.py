"""
Mounting holes first (pcbx.place.holes; the call in pcbx.place.loop) - task B-374, the owner's order of 2026-12-06 11:16:
'Mounting holes: mounting-hole parts that come from the schematic are placed first, at the corners or edges of the outline,
with their keep-outs; pcbx adds none of its own.'

  * WHICH PART IS ONE: by the footprint's own words (its name behind the library nickname, its tags, its description, the
    description of its symbol) and only where a symbol stands behind it - read here on the benchmark's own inputs: the
    eighteen it has to catch, and the parts it must not catch (a board-only hole, a REF**, a strap hole, two D-subs named
    '..._MountingHolesOffset...', a connector '...MountingPin');
  * four holes on a rectangle go to its four corners; two go to opposite corners; six go to the corners and to the middle
    of the two longer edges; each stands with its whole courtyard on the board, on a place the model calls legal;
  * a hole with a pad on a net keeps the net; an outline with a cut-out; an outline too small for the courtyard: the
    hole is not placed here and is named;
  * the loop places them BEFORE its first block and no block moves them; the count of footprints is the same before and
    after, and KiCad's own code writes the moves into a copy;
  * a board without such a part: nothing is said, nothing is moved, no key is written (this one holds on the tree's files
    too - it is the sentence 'nothing changes').

Scenes: the fixture of the block loop (pcbx/tests/fixtures/c/place_loop: a board of 60 x 40 mm, every movable part off
it) with mounting-hole footprints written in KiCad's own text beside its parts, in pcbx/_runs/c/holes_test/.
"""
import importlib
import json
import re
import shutil
import unittest
import uuid
from pathlib import Path

from pcbx.board import Board
from pcbx.place.loop import Loop, Options
from pcbx.place.model import Model
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
BOARDS = ROOT / "bench" / "boards"
OUT = ROOT / "pcbx" / "_runs" / "c" / "holes_test"
X0, Y0, X1, Y1 = 100.0, 100.0, 160.0, 140.0                 # the fixture's outline
COURT = 3.45                                                # KiCad's MountingHole_3.2mm_M3: the radius of its courtyard
GAP = 0.05
INSET = 3.5                                                 # COURT + GAP: how far a hole stands from both sides of its corner
RECT = '\t(gr_rect\n\t\t(start 100 100)\n\t\t(end 160 140)\n'


def holes_module():
    """pcbx.place.holes - asked for by every test that needs it, so that each fails by itself on files without it."""
    return importlib.import_module("pcbx.place.holes")


def _uuid(*words) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "pcbx-b374/" + "/".join(str(word) for word in words)))


def _prop(ref: str, name: str, value: str, hide: bool = False) -> str:
    return (f'\t\t(property "{name}" "{value}"\n\t\t\t(at 0 0 0)\n\t\t\t(layer "F.Fab")\n'
            + ("\t\t\t(hide yes)\n" if hide else "")
            + f'\t\t\t(uuid "{_uuid(ref, name)}")\n\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1 1)\n\t\t\t\t\t(thickness 0.15)\n'
              f'\t\t\t\t)\n\t\t\t)\n\t\t)\n')


def hole(ref: str, x: float, y: float, name: str = "MountingHole:MountingHole_3.2mm_M3", path: bool = True,
         attr: str = "exclude_from_pos_files exclude_from_bom", words: bool = True, described: bool = True,
         net: str = "", court: float = COURT, drill: float = 3.2, pad: float = 6.4, locked: bool = False) -> str:
    """One mounting-hole footprint as KiCad 9 writes it (the text of public_rp2040_minimal's H2, its numbers changed)."""
    text = f'\t(footprint "{name}"\n'
    if locked:
        text += "\t\t(locked yes)\n"
    text += f'\t\t(layer "F.Cu")\n\t\t(uuid "{_uuid(ref)}")\n\t\t(at {x:g} {y:g})\n'
    if words:
        text += '\t\t(descr "Mounting Hole 3.2mm, M3")\n\t\t(tags "mounting hole 3.2mm m3")\n'
    text += _prop(ref, "Reference", ref) + _prop(ref, "Value", "MountingHole")
    if described:
        text += _prop(ref, "Description", "Mounting Hole with connection" if net else "Mounting Hole without connection", hide=True)
    if path:
        text += f'\t\t(path "/{_uuid(ref, "symbol")}")\n\t\t(sheetname "/")\n\t\t(sheetfile "place_loop.kicad_sch")\n'
    text += f"\t\t(attr {attr})\n"
    text += (f'\t\t(fp_circle\n\t\t\t(center 0 0)\n\t\t\t(end {court:g} 0)\n\t\t\t(stroke\n\t\t\t\t(width 0.05)\n\t\t\t\t(type solid)\n'
             f'\t\t\t)\n\t\t\t(fill no)\n\t\t\t(layer "F.CrtYd")\n\t\t\t(uuid "{_uuid(ref, "court")}")\n\t\t)\n')
    if net:
        number = {"GND": 1, "+3V3": 2}[net]
        text += (f'\t\t(pad "1" thru_hole circle\n\t\t\t(at 0 0)\n\t\t\t(size {pad:g} {pad:g})\n\t\t\t(drill {drill:g})\n'
                 f'\t\t\t(layers "*.Cu" "*.Mask")\n\t\t\t(remove_unused_layers no)\n\t\t\t(net {number} "{net}")\n'
                 f'\t\t\t(uuid "{_uuid(ref, "pad")}")\n\t\t)\n')
    else:
        text += (f'\t\t(pad "" np_thru_hole circle\n\t\t\t(at 0 0)\n\t\t\t(size {drill:g} {drill:g})\n\t\t\t(drill {drill:g})\n'
                 f'\t\t\t(layers "*.Cu" "*.Mask")\n\t\t\t(uuid "{_uuid(ref, "pad")}")\n\t\t)\n')
    return text + "\t\t(embedded_fonts no)\n\t)\n"


def lines_on_the_edge(points) -> str:
    """A closed outline of straight lines through `points`, as KiCad writes it on Edge.Cuts."""
    text = ""
    for number, (start, end) in enumerate(zip(points, list(points[1:]) + [points[0]])):
        text += (f'\t(gr_line\n\t\t(start {start[0]:g} {start[1]:g})\n\t\t(end {end[0]:g} {end[1]:g})\n\t\t(stroke\n\t\t\t(width 0.1)\n'
                 f'\t\t\t(type solid)\n\t\t)\n\t\t(layer "Edge.Cuts")\n\t\t(uuid "{_uuid("edge", number, start, end)}")\n\t)\n')
    return text


def scene(name: str, footprints: str = "", outline: str = "") -> Path:
    """The fixture's project in a folder of its own, with `footprints` beside its parts and, where given, another
    outline in place of its rectangle. -> the board."""
    folder = OUT / name
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    for suffix in (".kicad_pro", ".classes.json"):
        shutil.copyfile(FIXTURE.with_suffix(suffix), folder / ("place_loop" + suffix))
    text = FIXTURE.read_text(encoding="utf-8")
    if outline:
        start = text.index("\t(gr_rect\n")
        end = text.index("\n\t)\n", start) + len("\n\t)\n")
        if RECT not in text[start:end]:
            raise AssertionError("the fixture's outline is not the rectangle this test knows")
        text = text[:start] + outline + text[end:]
    last = text.rindex("\t(embedded_fonts no)\n)")
    text = text[:last] + footprints + text[last:]
    board = folder / "place_loop.kicad_pcb"
    board.write_text(text, encoding="utf-8", newline="\n")
    return board


def four(dx: float = 0.0) -> str:
    return "".join(hole(f"H{number}", 200 + dx, 100 + 10 * number) for number in (1, 2, 3, 4))


def model_of(board: Path) -> Model:
    return Model.open(Project.open(board))


def classes() -> dict:
    return json.loads(FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))


def place_of(model: Model, ref: str):
    fp = model.parts[ref].fp
    return round(fp.x, 3), round(fp.y, 3)


def courtyard_on_the_board(model: Model, ref: str) -> bool:
    part = model.parts[ref]
    courts = list(model.courts_now(part).values())
    return bool(courts) and all(model.outline.covers(court) for court in courts)


def footprints_in(path: Path) -> int:
    return len(re.findall(r'^\t\(footprint "', path.read_text(encoding="utf-8"), flags=re.MULTILINE))


class WhichPartIsOne(unittest.TestCase):
    """By the schematic's and the footprint's own words."""

    @classmethod
    def setUpClass(cls):
        cls.holes = holes_module()
        cls.boards = {}
        for name in ("ecc83_tube_amp", "pic_programmer", "public_rp2040_minimal", "stickhub", "royalblue54l_feather",
                     "pw_foc_drive"):
            found = sorted((BOARDS / name / "place").glob("*.kicad_pcb"))
            if not found:
                raise AssertionError(f"the place input of {name} is not under {BOARDS}")
            cls.boards[name] = Board.load(found[0])

    def caught(self, name: str):
        return sorted(fp.ref for fp in self.boards[name].footprints if self.holes.why(fp))

    def test_the_eighteen_of_the_benchmark_that_come_from_the_schematic(self):
        self.assertEqual(self.caught("ecc83_tube_amp"), ["P5", "P6", "P7", "P8"])
        self.assertEqual(self.caught("pic_programmer"), ["P101", "P102", "P103", "P104", "P105", "P106"])
        self.assertEqual(self.caught("public_rp2040_minimal"), ["H1", "H2", "H3", "H4"])
        self.assertEqual(self.caught("royalblue54l_feather"), ["H1", "H2", "H3", "H4"])

    def test_a_strap_hole_a_ref_star_star_and_a_connector_named_for_its_holes_are_none(self):
        self.assertEqual(self.caught("stickhub"), [])                    # H1 'Plain_Hole_3mm', value 'Strap': a hole, no mounting hole
        self.assertEqual(self.caught("pw_foc_drive"), [])                # four MountingHole_3.2mm_M3 with the reference REF**: no symbol
        named = [fp.ref for fp in self.boards["pic_programmer"].footprints if "MountingHolesOffset" in (fp.lib_id or "")]
        self.assertEqual(named, ["J1"])                                  # the D-sub is on the board ... and is not caught (above)
        pins = [fp.ref for fp in self.boards["royalblue54l_feather"].footprints if "MountingPin" in (fp.value or "")]
        self.assertEqual(len(pins), 3)

    def test_what_says_so_and_what_does_not(self):
        board = Board.load(scene("which", "".join((
            hole("H1", 200, 100),                                                        # the name
            hole("H2", 200, 110, name="my_lib:MountingHole_3.2mm_M3_Pad", net="GND"),    # ... under another nickname, with a pad
            hole("X3", 200, 120, name="my_lib:Hole_M3", described=False),                # the tags and the description alone
            hole("X4", 200, 130, name="my_lib:Hole_M3", words=False),                    # the symbol's description alone
            hole("X5", 200, 140, name="my_lib:Hole_M3", words=False, described=False),   # nothing says it: a hole, no more
            hole("H6", 200, 150, path=False),                                            # no symbol behind it
            hole("H7", 200, 160, attr="board_only exclude_from_pos_files exclude_from_bom")))))
        said = {fp.ref: self.holes.why(fp) for fp in board.footprints}
        self.assertIn("MountingHole_3.2mm_M3", said["H1"])
        self.assertIn("MountingHole_3.2mm_M3_Pad", said["H2"])
        self.assertIn("tags", said["X3"])
        self.assertIn("symbol", said["X4"])
        self.assertEqual((said["X5"], said["H6"], said["H7"]), ("", "", ""))
        self.assertEqual(sorted(ref for ref, text in said.items() if text), ["H1", "H2", "X3", "X4"])


class WhereTheyGo(unittest.TestCase):
    """pcbx.place.holes.first on the model alone: corners first, then edges."""

    def setUp(self):
        self.holes = holes_module()

    def assert_stands(self, model: Model, ref: str):
        self.assertTrue(model.is_placed(ref), ref)
        self.assertTrue(model.legal(ref).ok, f"{ref}: {model.legal(ref).text()}")
        self.assertTrue(courtyard_on_the_board(model, ref), f"the courtyard of {ref} leaves the board")

    def test_four_holes_go_to_the_four_corners(self):
        model = model_of(scene("four", four()))
        said = []
        entries = self.holes.first(model, say=said.append)
        self.assertEqual([entry["ref"] for entry in entries], ["H1", "H2", "H3", "H4"])
        self.assertEqual([entry["name"] for entry in entries], ["the upper left corner", "the upper right corner",
                                                                 "the lower right corner", "the lower left corner"])
        self.assertEqual([entry["where"] for entry in entries], ["corner"] * 4)
        self.assertEqual(place_of(model, "H1"), (X0 + INSET, Y0 + INSET))
        self.assertEqual(place_of(model, "H2"), (X1 - INSET, Y0 + INSET))
        self.assertEqual(place_of(model, "H3"), (X1 - INSET, Y1 - INSET))
        self.assertEqual(place_of(model, "H4"), (X0 + INSET, Y1 - INSET))
        for entry in entries:
            self.assert_stands(model, entry["ref"])
            self.assertEqual(entry["from_the_box_mm"], [INSET, INSET])
            self.assertIn("its courtyard of 3.45 mm is on the board", entry["said"])
        self.assertEqual(len(said), 1)
        self.assertIn("mounting holes of the schematic, placed before the first block: 4 of 4", said[0])
        self.assertEqual(sorted(model.unplaced), sorted(ref for ref in model.unplaced if not ref.startswith("H")))

    def test_two_go_to_opposite_corners(self):
        model = model_of(scene("two", hole("H1", 200, 100) + hole("H2", 200, 110)))
        entries = self.holes.first(model)
        self.assertEqual([entry["name"] for entry in entries], ["the upper left corner", "the lower right corner"])
        self.assertEqual(place_of(model, "H1"), (X0 + INSET, Y0 + INSET))
        self.assertEqual(place_of(model, "H2"), (X1 - INSET, Y1 - INSET))

    def test_one_and_three(self):
        model = model_of(scene("one", hole("H1", 200, 100)))
        self.assertEqual([entry["name"] for entry in self.holes.first(model)], ["the upper left corner"])
        model = model_of(scene("three", "".join(hole(f"H{number}", 200, 100 + 10 * number) for number in (1, 2, 3))))
        self.assertEqual([entry["name"] for entry in self.holes.first(model)],
                         ["the upper left corner", "the upper right corner", "the lower right corner"])

    def test_six_go_to_the_corners_and_to_the_middle_of_the_longer_edges(self):
        model = model_of(scene("six", "".join(hole(f"H{number}", 200, 100 + 10 * number) for number in range(1, 7))))
        entries = self.holes.first(model)
        self.assertEqual([entry["where"] for entry in entries], ["corner"] * 4 + ["edge"] * 2)
        self.assertEqual([entry["name"] for entry in entries[4:]], ["the upper edge", "the lower edge"])
        self.assertEqual(place_of(model, "H5"), ((X0 + X1) / 2, Y0 + INSET))
        self.assertEqual(place_of(model, "H6"), ((X0 + X1) / 2, Y1 - INSET))
        for entry in entries:
            self.assert_stands(model, entry["ref"])

    def test_they_are_taken_in_the_order_of_their_numbers(self):
        model = model_of(scene("order", "".join(hole(ref, 200, 100 + 10 * number)
                                                 for number, ref in enumerate(("H10", "H2", "H1", "H9")))))
        self.assertEqual([entry["ref"] for entry in self.holes.first(model)], ["H1", "H2", "H9", "H10"])

    def test_a_hole_with_a_pad_on_a_net_keeps_its_net(self):
        board = scene("net", hole("H1", 200, 100, name="MountingHole:MountingHole_3.2mm_M3_Pad", net="GND") + hole("H2", 200, 110))
        model = model_of(board)
        entries = self.holes.first(model)
        self.assertEqual([entry["name"] for entry in entries], ["the upper left corner", "the lower right corner"])
        self.assertEqual([pad.net for pad in model.parts["H1"].fp.pads], ["GND"])
        self.assert_stands(model, "H1")
        saved = model.save(board.with_name("placed.kicad_pcb"))             # KiCad's own code moves the footprints
        again = Board.load(saved)
        hole_one = next(fp for fp in again.footprints if fp.ref == "H1")
        self.assertEqual([pad.net for pad in hole_one.pads], ["GND"])
        self.assertEqual((round(hole_one.x, 3), round(hole_one.y, 3)), place_of(model, "H1"))
        self.assertEqual(footprints_in(saved), footprints_in(board))

    def test_an_outline_with_a_cut_out(self):
        # the upper right corner of the board is cut away: a notch of 12 x 10 mm
        notch = lines_on_the_edge([(100, 100), (148, 100), (148, 110), (160, 110), (160, 140), (100, 140)])
        model = model_of(scene("cut_out", four(), outline=notch))
        entries = self.holes.first(model)
        self.assertEqual([entry["where"] for entry in entries], ["corner"] * 4)
        for entry in entries:
            self.assert_stands(model, entry["ref"])
        # H2 has the upper right corner: the place nearest to the corner of the outline's BOX where its courtyard is on
        # the board - below the notch (13.9 mm from the box's corner; left of the notch it would be 15.9 mm)
        self.assertEqual(place_of(model, "H2"), (X1 - INSET, 110 + INSET))
        self.assertEqual(entries[1]["from_the_box_mm"], [INSET, 10 + INSET])
        self.assertEqual(place_of(model, "H1"), (X0 + INSET, Y0 + INSET))
        self.assertEqual(place_of(model, "H3"), (X1 - INSET, Y1 - INSET))
        self.assertEqual(place_of(model, "H4"), (X0 + INSET, Y1 - INSET))

    def test_a_corner_that_is_taken_gives_the_nearest_legal_place(self):
        # a locked hole of the designer stands at the upper left corner already (no symbol behind it: his)
        model = model_of(scene("taken", hole("H1", 200, 100) + hole("MH9", X0 + INSET, Y0 + INSET, path=False, locked=True)))
        entries = self.holes.first(model)
        self.assertEqual(entries[0]["name"], "the upper left corner")
        self.assert_stands(model, "H1")
        self.assertNotEqual(place_of(model, "H1"), (X0 + INSET, Y0 + INSET))
        self.assertEqual(place_of(model, "MH9"), (X0 + INSET, Y0 + INSET))

    def test_an_outline_too_small_for_the_courtyard(self):
        tiny = lines_on_the_edge([(100, 100), (106, 100), (106, 106), (100, 106)])
        model = model_of(scene("tiny", hole("H1", 200, 100), outline=tiny))
        said = []
        entries = self.holes.first(model, say=said.append)
        self.assertEqual(len(entries), 1)
        self.assertIsNone(entries[0]["place"])
        self.assertIsNone(entries[0]["where"])
        self.assertIn("placed like any other part", entries[0]["said"])
        self.assertIn("H1", model.unplaced)
        self.assertIn("no corner or edge place for H1", said[0])

    def test_a_hole_that_stands_on_the_board_is_not_moved(self):
        model = model_of(scene("stands", hole("H1", 130, 120) + hole("H2", 200, 110)))
        entries = self.holes.first(model)
        self.assertEqual([entry["ref"] for entry in entries], ["H2"])
        self.assertEqual(place_of(model, "H1"), (130.0, 120.0))

    def test_a_board_without_such_a_part(self):
        model = model_of(scene("none"))
        said = []
        self.assertEqual(self.holes.first(model, say=said.append), [])
        self.assertEqual((said, model.moves()), ([], []))


class InTheLoop(unittest.TestCase):
    """The call in pcbx.place.loop: before the first block; no block moves them; nothing is added."""

    def run_loop(self, board: Path):
        loop = Loop(Project.open(board), classes(), None, None, None, options=Options())
        return loop, loop.run()

    def test_before_the_first_block_and_nothing_moves_them(self):
        board = scene("loop", four())
        loop, outcome = self.run_loop(board)
        entries = loop.mounting_holes
        self.assertEqual([entry["name"] for entry in entries], ["the upper left corner", "the upper right corner",
                                                                 "the lower right corner", "the lower left corner"])
        said = next(number for number, line in enumerate(loop.lines) if line.startswith("mounting holes of the schematic"))
        first_block = next(number for number, line in enumerate(loop.lines)
                           if re.match(r"^\S+: (\d+ of \d+ parts placed|nothing to place)", line))
        measured = next(number for number, line in enumerate(loop.lines) if line.startswith("before the first block"))
        self.assertLess(said, measured)
        self.assertLess(measured, first_block)
        model = outcome.model
        for entry in entries:                               # where they were put is where they stand at the end
            self.assertEqual(list(model.parts[entry["ref"]].pose), entry["place"])
            self.assertTrue(model.legal(entry["ref"]).ok)
            self.assertTrue(courtyard_on_the_board(model, entry["ref"]))
        self.assertEqual(outcome.unplaced, [])
        parts = {part.ref: part for part in outcome.parts()}
        self.assertEqual(parts["H1"].how, "mounting hole: the upper left corner")
        self.assertTrue(all(parts[ref].placed for ref in ("H1", "H2", "H3", "H4")))
        self.assertEqual(len(parts), len(outcome.parts()), "a part stands twice among the parts that were to be placed")
        data = outcome.as_dict()
        self.assertEqual([entry["ref"] for entry in data["mounting_holes"]], ["H1", "H2", "H3", "H4"])
        self.assertEqual(data["to_place"], data["placed"])
        self.assertEqual(outcome.report().count("Mounting hole, placed before the first block: H"), 4)
        court = model.courts_now(model.parts["H1"])
        others = [model.courts_now(part) for ref, part in model.parts.items() if not ref.startswith("H")]
        for other in others:                                # nothing was placed inside a hole's courtyard
            for side, shape in other.items():
                if side in court:
                    self.assertLess(court[side].intersection(shape).area, 1e-6)

    def test_the_count_of_footprints_is_the_same_and_only_positions_change(self):
        board = scene("count", four())
        before = board.read_bytes()
        loop, outcome = self.run_loop(board)
        saved = outcome.save(board.with_name("placed.kicad_pcb"), report=False)
        self.assertEqual(board.read_bytes(), before, "the input was written")
        self.assertEqual(footprints_in(saved), footprints_in(board))
        again = {fp.ref: fp for fp in Board.load(saved).footprints}
        first = {fp.ref: fp for fp in Board.load(board).footprints}
        self.assertEqual(sorted(again), sorted(first))
        for ref in ("H1", "H2", "H3", "H4"):
            self.assertEqual(again[ref].lib_id, first[ref].lib_id)
            self.assertEqual([(pad.number, pad.kind, pad.net) for pad in again[ref].pads],
                             [(pad.number, pad.kind, pad.net) for pad in first[ref].pads])
            self.assertEqual([round(again[ref].x, 3), round(again[ref].y, 3)],
                             [round(value, 3) for value in loop.model.parts[ref].pose[:2]])

    def test_a_board_without_such_a_part_changes_nothing(self):
        # (holds on the tree's files as well: the sentence is 'nothing changes')
        loop, outcome = self.run_loop(scene("loop_none"))
        self.assertEqual(list(getattr(loop, "mounting_holes", [])), [])
        self.assertFalse([line for line in loop.lines if "mounting hole" in line.lower()])
        self.assertNotIn("mounting_holes", outcome.as_dict())
        self.assertNotIn("Mounting hole", outcome.report())
        self.assertEqual(outcome.unplaced, [])


class OnABoardOfTheBenchmark(unittest.TestCase):
    """public_rp2040_minimal as it would come from its schematic: its four mounting holes unlocked and off the board."""

    def test_its_four_holes_find_its_four_corners(self):
        holes = holes_module()
        source = BOARDS / "public_rp2040_minimal" / "place"
        folder = OUT / "rp2040"
        if folder.exists():
            shutil.rmtree(folder)
        shutil.copytree(source, folder)
        board = folder / "RP2040_minimal.kicad_pcb"
        text = board.read_text(encoding="utf-8")
        moved = 0
        for number in (1, 2, 3, 4):
            found = re.search(r'\t\(footprint "MountingHole:MountingHole_2\.7mm_M2\.5"\n\t\t\(locked yes\)\n\t\t\(layer "F\.Cu"\)\n'
                              r'\t\t\(uuid "[^"]+"\)\n\t\t\(at [-\d.]+ [-\d.]+\)\n', text)
            self.assertIsNotNone(found, "a locked mounting hole of the input was not found as the test knows it")
            block = found.group(0).replace("\t\t(locked yes)\n", "")
            block = re.sub(r"\(at [-\d.]+ [-\d.]+\)", f"(at 150 {60 + 10 * number})", block)
            text = text[:found.start()] + block + text[found.end():]
            moved += 1
        board.write_text(text, encoding="utf-8", newline="\n")
        model = model_of(board)
        self.assertEqual(holes.parts(model), ["H1", "H2", "H3", "H4"])
        entries = holes.first(model)
        self.assertEqual([entry["where"] for entry in entries], ["corner"] * 4)
        x0, y0, x1, y1 = model.outline.bounds
        for entry in entries:
            ref = entry["ref"]
            self.assertTrue(model.legal(ref).ok, model.legal(ref).text())
            self.assertTrue(courtyard_on_the_board(model, ref))
            self.assertLessEqual(max(entry["from_the_box_mm"]), 15.0)           # its corners are rounded and not empty: farther in
        self.assertEqual(len({entry["name"] for entry in entries}), 4)


if __name__ == "__main__":
    unittest.main()
