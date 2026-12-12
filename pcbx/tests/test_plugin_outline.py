"""
The board outline from a size (pcbx/plugin/outline.py and the plugin's box for it in pcbx/plugin/pcbx_kicad) - task
B-373; the owner's order of 2026-12-06 11:16: where `pcbx place` / `pcbx all` stopped for a missing outline (task
B-372: exit code 5, run.json `no_outline`) "the plugin then offers a dialog to draw the outline from a size the owner
enters (width x height) ... and runs again on it".

  (1) THE DRAWING IS A FUNCTION OF ITS OWN THAT NEEDS NO WINDOW (TestTheFunction): (board file, width, height) -> a
      COPY of the project whose board has ONE closed outline on Edge.Cuts - closed by pcbx's own reading, the one
      B-372's stop asks (Board.outline_found, pcbx.run.need_outline) -, of the entered size to 0.001 mm; the copy's
      board is the given file byte for byte plus ONE new item; the given file and its folder are as they were.
  (2) A size that is no positive number and a size smaller than the parts can stand on are refused with the reason;
      the bound is computed here a second time, from the board model alone. Cancel leaves the board as it was
      (TestInKiCad: the box's own handler).
  (3) The run that follows is the same call as the button's and cannot stop a second time for the outline: the
      stop's own function passes on the copy (TestTheFunction), and a real `pcbx place`, started by the window's own
      handler on the copy, does not end with exit code 5 (TestInKiCad; not with PCBX_QUICK=1).
  (4) NO KiCad WINDOW IS OPENED: the box and the window are built in KiCad's own Python (pcbx.kicad.run_python, the
      seam of the plugin's tests since B-600) and NEVER SHOWN - their handlers are called.

Not tested here: the box in a real KiCad window (pcbx/plugin/README.md, 'Tested, and not tested').
"""
import difflib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

from shapely.geometry import box

from pcbx import geom, kfile, kicad, sexpr
from pcbx.board import Board
from pcbx.place import candidates
from pcbx.plugin import outline
from pcbx.run import EXIT_NO_OUTLINE, NO_OUTLINE_SENTENCE, NoOutline, need_outline

ROOT = Path(__file__).resolve().parent.parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
PLUGIN = ROOT / "pcbx" / "plugin"
PACKAGE = PLUGIN / "pcbx_kicad"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_small.kicad_pcb"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
EDGE = 8                                    # px: the border the plugin's windows keep (pcbx_kicad.action.EDGE)


def load_launcher(path=PACKAGE / "launcher.py"):
    """The launcher module by its file (the package itself needs KiCad's pcbnew and wx)."""
    spec = importlib.util.spec_from_file_location(f"pcbx_launcher_{uuid.uuid4().hex[:6]}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def without_outline(source: Path, target: Path) -> None:
    """A copy of a board file without its drawings on Edge.Cuts: the board as 'Update PCB from Schematic' leaves
    it - parts and nets (here also the fixture's tracks and zones) and no outline."""
    doc = sexpr.load(source)
    root = doc.root
    for node in list(root.children()):
        if node.head.startswith("gr_") and node.value("layer") == "Edge.Cuts":
            root.remove(node)
    sexpr.dump(doc, target)


def with_open_outline(source: Path, target: Path) -> None:
    """The board without an outline plus three lines on Edge.Cuts that do not close (a U, open at the top)."""
    text = source.read_bytes().decode("utf-8")
    drawn = "".join(
        f'\t(gr_line\n\t\t(start {x1} {y1})\n\t\t(end {x2} {y2})\n\t\t(stroke\n\t\t\t(width 0.1)\n\t\t\t(type default)\n'
        f'\t\t)\n\t\t(layer "Edge.Cuts")\n\t\t(uuid "{uuid.uuid4()}")\n\t)\n'
        for x1, y1, x2, y2 in ((100, 100, 100, 130), (100, 130, 140, 130), (140, 130, 140, 100)))
    at = text.index("\t(segment")
    target.write_bytes((text[:at] + drawn + text[at:]).encode("utf-8"))


def listing(folder: Path) -> dict:
    """Every file below `folder` with its SHA-256."""
    return {path.relative_to(folder).as_posix(): kfile.sha256_of(path) for path in sorted(folder.rglob("*"))
            if path.is_file()}


def stop_record(found="no_item", detail="there is no item on Edge.Cuts", **more) -> dict:
    """run.json as `pcbx place` / `pcbx all` leave it when they stop for the outline (B-372)."""
    said = dict({"message": NO_OUTLINE_SENTENCE, "found": found, "detail": detail, "items": 0, "loops": 0}, **more)
    return {"exit_code": EXIT_NO_OUTLINE, "result": None, "moved_parts": [], "no_outline": said}


class Ended:
    """A process that has ended with this exit code."""
    pid = 0

    def __init__(self, code):
        self.code = code

    def poll(self):
        return self.code


class Work:
    """A scratch folder in ES/tmp: <path>/in holds the fixture project WITHOUT its outline (`board`), <path>/with
    holds it as it is (`outlined`), <path>/open holds it with an outline that does not close (`open`). Removed
    afterwards."""

    def __enter__(self):
        self.path = ROOT / "tmp" / f"test_b373_{uuid.uuid4().hex[:8]}"
        for name in ("in", "with", "open"):
            (self.path / name).mkdir(parents=True)
        self.board = self.path / "in" / FIXTURE.name
        self.outlined = self.path / "with" / FIXTURE.name
        self.open = self.path / "open" / FIXTURE.name
        without_outline(FIXTURE, self.board)
        shutil.copyfile(FIXTURE, self.outlined)
        with_open_outline(self.board, self.open)
        for board in (self.board, self.outlined, self.open):
            shutil.copyfile(FIXTURE.with_suffix(".kicad_pro"), board.with_suffix(".kicad_pro"))
        return self

    def __exit__(self, *_exc):
        shutil.rmtree(self.path, ignore_errors=True)


class Part:
    """A part as pcbx.plugin.outline.parts_of reads one: a courtyard that lies somewhere, turned by `rot`."""

    def __init__(self, ref, width, height, rot=0.0, side="F", through_hole=False, x=50.0, y=40.0):
        self.ref, self.rot, self.side, self.through_hole, self.x, self.y = ref, rot, side, through_hole, x, y
        self.shape = geom.place(box(-width / 2.0, -height / 2.0, width / 2.0, height / 2.0), x, y, rot)

    def courtyard(self):
        return self.shape


class Parts:
    def __init__(self, *footprints):
        self.footprints = list(footprints)


class TestTheFunction(unittest.TestCase):
    """(board file, width, height) -> a COPY whose board has ONE closed outline. No window, no KiCad."""

    def test_the_drawn_board_has_one_closed_outline_by_pcbxs_own_reading(self):
        with Work() as work:
            bare = Board.load(work.board)
            self.assertEqual(bare.outline_found()["found"], "no_item")      # the board B-372 stops for ...
            with self.assertRaises(NoOutline):
                need_outline(bare)
            drawn = outline.draw(work.board, 40, 30)
            self.assertTrue(drawn["drawn"])
            copy = Path(drawn["board"])
            self.assertTrue(copy.is_file())
            self.assertNotEqual(copy.resolve(), work.board.resolve())
            after = Board.load(copy)
            found = after.outline_found()
            self.assertEqual((found["found"], found["loops"], found["items"]), ("one", 1, 1), found)
            # ... and the stop's own function passes on the copy: the run that follows cannot stop for the outline
            self.assertIsNone(need_outline(after))
            self.assertIsNotNone(after.outline)
            self.assertEqual(drawn["outline"], found["detail"])
            self.assertEqual(found["detail"], "one closed outline of 40.000 x 30.000 mm")

    def test_the_size_is_the_entered_one_to_a_micrometre(self):
        with Work() as work:
            bare = Board.load(work.board)
            boxes = [fp.courtyard().bounds for fp in bare.footprints]
            centre = ((min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2.0,
                      (min(b[1] for b in boxes) + max(b[3] for b in boxes)) / 2.0)
            for number, (width, height, wanted) in enumerate((
                    (40, 30, (40.0, 30.0)), (123.456, 78.9, (123.456, 78.9)), ("62,5", " 40 mm ", (62.5, 40.0)),
                    ("7.4", "8.651", (7.4, 8.651)), (0.007 * 1000, 10.001, (7.0, 10.001)))):
                drawn = outline.draw(work.board, width, height, out=work.path / f"size_{number}")
                self.assertEqual((drawn["width_mm"], drawn["height_mm"]), wanted)
                x1, y1, x2, y2 = Board.load(drawn["board"]).outline.bounds
                self.assertAlmostEqual(x2 - x1, wanted[0], delta=0.0005, msg=str(wanted))
                self.assertAlmostEqual(y2 - y1, wanted[1], delta=0.0005, msg=str(wanted))
                self.assertEqual(drawn["rectangle_mm"], [round(x1, 6), round(y1, 6), round(x2, 6), round(y2, 6)])
                # centred on the parts as they lie, one corner on the 0.01 mm lattice
                self.assertEqual(drawn["centred_on"], "the parts as they lie")
                self.assertAlmostEqual((x1 + x2) / 2.0, centre[0], delta=0.0051)
                self.assertAlmostEqual((y1 + y2) / 2.0, centre[1], delta=0.0051)
                for pair in ((x1, x2), (y1, y2)):
                    self.assertLess(min(abs(value * 100.0 - round(value * 100.0)) for value in pair), 1e-6, pair)
                # ... and the file's own numbers are the entered size too: the item as pcbx read it from the file
                (ring,) = Board.load(drawn["board"]).edge_lines
                self.assertAlmostEqual(max(x for x, _y in ring) - min(x for x, _y in ring), wanted[0], delta=1e-9)
                self.assertAlmostEqual(max(y for _x, y in ring) - min(y for _x, y in ring), wanted[1], delta=1e-9)

    def test_the_copy_is_the_given_file_plus_one_item_and_the_given_file_is_not_written(self):
        with Work() as work:
            before = listing(work.path / "in")
            given = work.board.read_bytes()
            drawn = outline.draw(work.board, 40, 30)
            copy = Path(drawn["board"])
            # the given file and its folder: the same files with the same bytes, plus the folder of the copy
            self.assertEqual(work.board.read_bytes(), given)
            self.assertEqual(drawn["source_sha256"], kfile.sha256_of(work.board))
            after = listing(work.path / "in")
            self.assertEqual({name: digest for name, digest in after.items() if not name.startswith("pcbx_out/")}, before)
            self.assertEqual(copy.parent.parent, work.path / "in" / "pcbx_out")       # where the runs of pcbx lie
            self.assertRegex(copy.parent.name, r"^outline_\d{8}_\d{6}$")
            self.assertEqual(copy.name, work.board.name)                               # KiCad pairs board and project by name
            self.assertEqual(kfile.sha256_of(copy.with_suffix(".kicad_pro")), before[work.board.with_suffix(".kicad_pro").name])
            # a diff names nothing but the new item: no line is taken out, the added lines are ONE gr_rect on Edge.Cuts
            old, new = given.decode("utf-8"), copy.read_bytes().decode("utf-8")
            diff = [line for line in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
                    if not line.startswith(("---", "+++", "@@"))]
            self.assertTrue(all(line.startswith("+") for line in diff), diff)
            added = [line[1:] for line in diff]
            x1, y1, x2, y2 = drawn["rectangle_mm"]
            self.assertEqual(added, ["\t(gr_rect", f"\t\t(start {x1:g} {y1:g})", f"\t\t(end {x2:g} {y2:g})", "\t\t(stroke",
                                     "\t\t\t(width 0.05)", "\t\t\t(type default)", "\t\t)", "\t\t(fill no)",
                                     '\t\t(layer "Edge.Cuts")', f'\t\t(uuid "{drawn["id"]}")', "\t)"])
            piece = "\n" + "\n".join(added)
            self.assertEqual(new.count(piece), 1)
            self.assertEqual(new.replace(piece, "", 1).encode("utf-8"), given)         # byte for byte the given file
            # ... and by the model: the same parts where they were, the same copper
            first, second = Board.load(work.board), Board.load(copy)
            self.assertEqual([(fp.ref, fp.pose) for fp in second.footprints], [(fp.ref, fp.pose) for fp in first.footprints])
            for kind in ("tracks", "vias", "zones"):
                self.assertEqual(len(getattr(second, kind)), len(getattr(first, kind)), kind)
            self.assertEqual((len(first.edge_lines), len(second.edge_lines)), (0, 1))

    def test_the_same_board_and_size_give_the_same_bytes(self):
        with Work() as work:
            one = outline.draw(work.board, 40, 30, out=work.path / "one")
            two = outline.draw(work.board, "40", "30,0", out=work.path / "two")
            self.assertEqual(Path(one["board"]).read_bytes(), Path(two["board"]).read_bytes())
            other = outline.draw(work.board, 41, 30, out=work.path / "other")
            self.assertNotEqual(other["id"], one["id"])
            # a folder that holds something is not written into
            with self.assertRaises(outline.OutlineRefused) as caught:
                outline.draw(work.board, 40, 30, out=work.path / "one")
            self.assertIn("is not empty", str(caught.exception))

    def test_a_size_that_is_no_positive_number_is_refused_and_nothing_is_written(self):
        with Work() as work:
            before = listing(work.path)
            for bad in ("abc", "", "   ", "0", "0.0", "-5", "1e3", "nan", "inf", "0x10", "40;30", "12.34567", 0, -1.5,
                        float("nan"), float("inf"), True, None):
                for width, height in ((bad, 30), (40, bad)):
                    with self.assertRaises(outline.OutlineRefused, msg=repr(bad)) as caught:
                        outline.draw(work.board, width, height)
                    self.assertIn("width" if width is bad else "height", str(caught.exception), repr(bad))
            self.assertEqual(listing(work.path), before)                  # no copy, no folder, the board as it was
            self.assertFalse((work.path / "in" / "pcbx_out").exists())
            self.assertIn("is no positive number of millimetres", str(self.refusal(work, "abc", 30)))
            self.assertIn("must be more than 0 mm", str(self.refusal(work, "0", 30)))
            self.assertIn("is missing", str(self.refusal(work, "", 30)))
            self.assertIn("more than three decimals", str(self.refusal(work, "12.34567", 30)))

    def refusal(self, work, width, height):
        with self.assertRaises(outline.OutlineRefused) as caught:
            outline.draw(work.board, width, height)
        return caught.exception

    def test_the_bound_is_computed_a_second_time_from_the_board_alone(self):
        """The least size: an area of max(through-hole courtyards on the front, on the back, half of all courtyards),
        the shorter side the largest of the parts' shorter sides, the longer side the largest of their longer sides -
        here from pcbx.board alone (every part of the fixture lies at a quarter turn)."""
        with Work() as work:
            board = Board.load(work.board)
            self.assertTrue(all(abs(fp.rot / 90.0 - round(fp.rot / 90.0)) < 1e-9 for fp in board.footprints))
            yards = [(fp, fp.courtyard()) for fp in board.footprints]
            total = sum(yard.area for _fp, yard in yards)
            front = sum(yard.area for fp, yard in yards if fp.through_hole and fp.side == "F")
            back = sum(yard.area for fp, yard in yards if fp.through_hole and fp.side == "B")
            sides = [sorted((yard.bounds[2] - yard.bounds[0], yard.bounds[3] - yard.bounds[1])) for _fp, yard in yards]
            least = outline.least_of(outline.parts_of(board))
            self.assertEqual(least["parts"], len(board.footprints))
            self.assertAlmostEqual(least["area_mm2"], max(front, back, total / 2.0), places=9)
            self.assertAlmostEqual(least["narrow_mm"], max(low for low, _high in sides), places=9)
            self.assertAlmostEqual(least["long_mm"], max(high for _low, high in sides), places=9)
            self.assertGreater(front, 0.0)                                 # the fixture has a through-hole part (J1)
            self.assertGreater(total / 2.0, front)                         # ... and half of all courtyards is more
            # what is said is never less than what is held, and at most a step more
            for held, said, step in ((least["area_mm2"], least["area_said"], 0.01),
                                     (least["narrow_mm"], least["narrow_said"], 0.001),
                                     (least["long_mm"], least["long_said"], 0.001)):
                self.assertGreaterEqual(said, held - 1e-9)
                self.assertLess(said - held, step)
        # the bound stands on what the placer does: quarter turns, and a through-hole part keeps its side
        self.assertEqual(tuple(candidates.ROTATIONS), (0.0, 90.0, 180.0, -90.0))

    def test_the_bound_by_cases(self):
        # through-hole parts keep their side: the front's alone decide when they are more than half of everything
        rows = outline.parts_of(Parts(Part("J1", 20, 10, through_hole=True), Part("J2", 10, 5, through_hole=True),
                                      Part("C1", 2, 1), Part("R1", 2, 1, side="B")))
        least = outline.least_of(rows)
        self.assertAlmostEqual(least["area_mm2"], 250.0)
        self.assertIn("through-hole parts on the front", least["area_from"])
        self.assertEqual((least["narrow_part"]["ref"], least["long_part"]["ref"]), ("J1", "J1"))
        back = outline.least_of(outline.parts_of(Parts(Part("J1", 20, 10, side="B", through_hole=True), Part("C1", 2, 1))))
        self.assertAlmostEqual(back["area_mm2"], 200.0)
        self.assertIn("through-hole parts on the back", back["area_from"])
        # parts that may change sides: half of all courtyards
        half = outline.least_of(outline.parts_of(Parts(Part("U1", 10, 10), Part("U2", 6, 5, rot=90.0), Part("U3", 4, 5))))
        self.assertAlmostEqual(half["area_mm2"], 75.0)
        self.assertIn("half of the 3 courtyards' 150.00 mm2", half["area_from"])
        self.assertAlmostEqual(half["narrow_mm"], 10.0)
        self.assertAlmostEqual(half["long_mm"], 10.0)
        # the shorter and the longer side can come from two parts; a quarter turn swaps a part's sides, no more
        two = outline.least_of(outline.parts_of(Parts(Part("H1", 7, 7), Part("J9", 3, 30, rot=90.0))))
        self.assertAlmostEqual(two["narrow_mm"], 7.0)
        self.assertAlmostEqual(two["long_mm"], 30.0)
        self.assertEqual((two["narrow_part"]["ref"], two["long_part"]["ref"]), ("H1", "J9"))
        # a part that lies at no quarter turn may keep its angle: 30 x 2 mm at 45 degrees lies in a box of 22.63 mm
        odd = outline.least_of(outline.parts_of(Parts(Part("J5", 30, 2, rot=45.0))))
        self.assertAlmostEqual(odd["narrow_mm"], 2.0, places=6)
        self.assertAlmostEqual(odd["long_mm"], 32.0 / 2 ** 0.5, places=6)
        # no part: no bound
        none = outline.least_of([])
        self.assertEqual((none["parts"], none["area_mm2"], none["narrow_mm"], none["long_mm"]), (0, 0.0, 0.0, 0.0))
        self.assertIsNone(outline.check_size(none, 0.001, 0.001))
        # ... but a rectangle pcbx reads no outline in is refused all the same (not drawn and then found wrong)
        with self.assertRaises(outline.OutlineRefused) as caught:
            outline.rectangle_for(None, outline.parts_of(Parts(Part("TP1", 0.0005, 0.0005))), 0.001, 0.001)
        self.assertIn("is too small to be read as an outline", str(caught.exception))

    def test_a_size_smaller_than_the_parts_can_stand_on_is_refused_with_the_bound(self):
        with Work() as work:
            before = listing(work.path)
            least = outline.least_of(outline.parts_of(Board.load(work.board)))
            narrow, long, area = least["narrow_said"], least["long_said"], least["area_said"]
            self.assertEqual((narrow, long, area), (6.9, 7.4, 64.01))           # the fixture: H1, U1, half of 128.02 mm2
            cases = (
                ((5, 40), f"its shorter side is 5 mm, and H1's courtyard needs 6.9 x 6.9 mm - no side of the board can "
                          f"be shorter than {narrow:g} mm"),
                ((40, 5), "its shorter side is 5 mm"),
                ((6.9, 7), f"its longer side is 7 mm, and U1's courtyard needs 7.4 x 5.5 mm - the longer side must be "
                           f"at least {long:g} mm"),
                ((6.9, 7.4), f"it has 51.06 mm2, and the 11 parts need at least {area:.2f} mm2 (half of the 11 "
                             f"courtyards' 128.02 mm2 - both sides full)"),
                ((9.2, 6.9), "it has 63.48 mm2"),
            )
            for (width, height), wanted in cases:
                error = str(self.refusal(work, width, height))
                self.assertTrue(error.startswith(f"{width:g} x {height:g} mm is smaller than the parts can stand on: "), error)
                self.assertIn(wanted, error)
            self.assertEqual(listing(work.path), before)                  # nothing was written
            # at the bound as it is said, the size is taken
            for number, (width, height) in enumerate(((narrow, 9.277), (9.277, narrow), (long, 8.651), (8.001, 8.001))):
                self.assertGreaterEqual(width * height, area)
                drawn = outline.draw(work.board, width, height, out=work.path / f"at_{number}")
                self.assertTrue(drawn["drawn"], (width, height))

    def test_a_board_that_has_something_on_edge_cuts_is_refused(self):
        with Work() as work:
            before = listing(work.path)
            with self.assertRaises(outline.OutlineRefused) as caught:
                outline.draw(work.outlined, 40, 30)
            self.assertEqual(str(caught.exception), "the board has a closed outline on Edge.Cuts already: nothing is drawn")
            self.assertEqual(Board.load(work.open).outline_found()["found"], "not_closed")
            with self.assertRaises(outline.OutlineRefused) as caught:
                outline.draw(work.open, 40, 30)
            error = str(caught.exception)
            self.assertIn("the board has 3 item(s) on Edge.Cuts that are not one closed outline (the outline on "
                          "Edge.Cuts does not close: it is open between", error)
            self.assertIn("mend them in KiCad - an outline is drawn here only where the board has none at all", error)
            self.assertEqual(listing(work.path), before)

    def test_a_part_that_draws_on_edge_cuts_is_no_outline_and_does_not_stop_the_run_a_second_time(self):
        """A footprint with a loose line on Edge.Cuts (a slot, a cut-out's edge): the board itself has no outline -
        B-372 says "no_item" and the outline is drawn; afterwards the board's own drawing is the ONE outline, whatever
        the part carries, and the stop's own function passes."""
        with Work() as work:
            doc = sexpr.load(work.board)
            part = next(doc.root.children("footprint"))
            part.append(sexpr.build(["fp_line", ["start", -3, 0], ["end", 3, 0], ["stroke", ["width", 0.1], ["type", "default"]],
                                     ["layer", sexpr.Q("Edge.Cuts")], ["uuid", sexpr.Q(str(uuid.uuid4()))]],
                                    indent=2, style="\t", newline="\n"), "\n\t\t")
            slotted = work.path / "slot" / work.board.name
            slotted.parent.mkdir()
            sexpr.dump(doc, slotted)
            before = Board.load(slotted)
            self.assertEqual((len(before.edge_lines), len(before.part_edge_lines)), (1, 1))
            found = before.outline_found()
            self.assertEqual(found["found"], "no_item", found)
            self.assertIn("1 drawing of footprints on Edge.Cuts closes no loop", found["detail"])
            with self.assertRaises(NoOutline):
                need_outline(before)
            self.assertTrue(outline.ask(slotted)["can_draw"])
            drawn = outline.draw(slotted, 40, 30)
            after = Board.load(drawn["board"])
            self.assertEqual((len(after.edge_lines), len(after.part_edge_lines)), (2, 1))
            self.assertEqual(after.outline_found()["found"], "one", after.outline_found())
            self.assertIsNone(need_outline(after))
            self.assertTrue(drawn["outline"].startswith("one closed outline of 40.000 x 30.000 mm"), drawn["outline"])

    def test_ask_says_the_bound_and_where_the_rectangle_will_lie(self):
        with Work() as work:
            before = listing(work.path)
            asked = outline.ask(work.board)
            self.assertEqual((asked["can_draw"], asked["found"], asked["why_not"], asked["parts"]), (True, "no_item", None, 11))
            self.assertEqual(asked["bound"], "The 11 parts cannot stand on a board smaller than this: an area of 64.01 mm2 "
                             "(half of the 11 courtyards' 128.02 mm2 - both sides full), the shorter side 6.9 mm (H1's "
                             "courtyard needs 6.9 x 6.9 mm), the longer side 7.4 mm (U1's courtyard needs 7.4 x 5.5 mm). At "
                             "that size the courtyards touch and no track has room: a board to route needs more.")
            self.assertEqual(asked["where"], "The rectangle is centred on the parts as they lie: round (126.555, 111.775) mm.")
            there = outline.ask(work.outlined)
            self.assertEqual((there["can_draw"], there["found"]), (False, "one"))
            self.assertIn("already", there["why_not"])
            self.assertNotIn("where", there)
            self.assertFalse(outline.ask(work.open)["can_draw"])
            self.assertEqual(listing(work.path), before)                  # asking writes nothing

    def test_a_board_without_a_part_gets_its_rectangle_in_the_middle_of_the_sheet(self):
        with Work() as work:
            doc = sexpr.load(work.board)
            for node in list(doc.root.children()):
                if node.head in ("footprint", "segment", "via", "zone"):
                    doc.root.remove(node)
            empty = work.path / "empty" / "empty.kicad_pcb"
            empty.parent.mkdir()
            sexpr.dump(doc, empty)
            drawn = outline.draw(empty, 50, 20)
            self.assertEqual((drawn["parts"], drawn["centred_on"]), (0, "the middle of the sheet (A4)"))
            self.assertEqual(drawn["rectangle_mm"], [123.5, 95.0, 173.5, 115.0])          # A4 landscape: 297 x 210 mm
            self.assertEqual(Board.load(drawn["board"]).outline_found()["found"], "one")

    def test_the_command_line(self):
        with Work() as work:
            def run(*words):
                done = subprocess.run([sys.executable, "-m", "pcbx.plugin.outline", *map(str, words)], cwd=str(ROOT),
                                      capture_output=True, text=True, timeout=300,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                lines = [line for line in done.stdout.splitlines() if line.strip()]
                return done.returncode, lines, json.loads(lines[-1])

            code, lines, answer = run(work.board, "--ask")
            self.assertEqual((code, answer["can_draw"], answer["parts"]), (0, True, 11))
            self.assertEqual(lines[0], answer["bound"])
            code, lines, answer = run(work.board, "--width=40", "--height=30", f"--out={work.path / 'cli'}")
            self.assertEqual((code, answer["drawn"]), (0, True))
            self.assertEqual(Path(answer["board"]), work.path / "cli" / work.board.name)
            self.assertEqual(lines[0], answer["message"])
            self.assertIn("is drawn into a COPY of the project", answer["message"])
            self.assertTrue(answer["message"].endswith(f"your board file {work.board} is not written"))
            self.assertEqual(Board.load(answer["board"]).outline_found()["found"], "one")
            code, lines, answer = run(work.board, "--width=abc", "--height=30")
            self.assertEqual((code, answer["drawn"]), (2, False))
            self.assertEqual(lines[0], "not drawn: " + answer["refused"])
            self.assertIn("is no positive number of millimetres", answer["refused"])
            code, _lines, answer = run(work.board, "--width=-5", "--height=30")        # a value that begins with '-'
            self.assertEqual((code, answer["drawn"]), (2, False))
            self.assertIn("the width '-5'", answer["refused"])
            code, _lines, answer = run(work.board, "--width=5", "--height=5")
            self.assertEqual(code, 2)
            self.assertIn("is smaller than the parts can stand on", answer["refused"])
            code, _lines, answer = run(work.outlined, "--width=40", "--height=30")
            self.assertEqual(code, 2)
            self.assertIn("already", answer["refused"])
            for words in ((work.board,), (work.board, "--width=40"), (work.board, "--ask", "--width=40"), ("--ask",),
                          (work.board, "--height=30", "--width=40", "--depth=2")):
                code, lines, answer = run(*words)
                self.assertEqual((code, answer["drawn"]), (2, False), words)
                self.assertTrue(lines[0].startswith("usage: python -m pcbx.plugin.outline"), words)
            self.assertFalse((work.path / "in" / "pcbx_out").exists())    # the one copy went where --out said


class TestTheLauncher(unittest.TestCase):
    """pcbx_kicad.launcher (standard library only): the stop's sentence, the offer, the commands."""

    def setUp(self):
        self.launcher = load_launcher()

    def job(self, work, action="place", code=EXIT_NO_OUTLINE, record=None, **more):
        out = work.path / f"run_{uuid.uuid4().hex[:6]}"
        out.mkdir()
        if record is not None:
            (out / "run.json").write_text(json.dumps(record), encoding="utf-8")
        return self.launcher.Job(action, str(work.board), str(ROOT), str(out), Ended(code), str(out) + ".log",
                                 ["pcbx", action], **more)

    def test_the_stop_has_its_sentence_only_over_a_run_folder_that_says_so(self):
        launcher = self.launcher
        self.assertEqual(launcher.EXIT_NO_OUTLINE, EXIT_NO_OUTLINE)          # pcbx's own code and sentence
        self.assertEqual(launcher.NO_OUTLINE_SENTENCE, NO_OUTLINE_SENTENCE)
        with Work() as work:
            for action in ("place", "all"):
                job = self.job(work, action, record=stop_record())
                self.assertEqual(job.meaning(), "nothing was placed - draw a closed board outline on Edge.Cuts first: "
                                 "there is no item on Edge.Cuts")
                self.assertEqual(job.text().splitlines()[0], f"pcbx {action}: " + job.meaning() + "  (exit code 5, 0 s)")
                self.assertEqual(job.no_outline()["found"], "no_item")
                self.assertTrue(job.wants_outline())
                self.assertFalse(job.can_push())
            # a 5 over a run folder without run.json, or with one that has no `no_outline`, is not called so
            for record in (None, {"exit_code": 5, "result": None}, {"exit_code": 5, "no_outline": "yes"}):
                job = self.job(work, record=record)
                self.assertEqual(job.meaning(), "ended with exit code 5", record)
                self.assertIsNone(job.no_outline())
                self.assertFalse(job.wants_outline())
            # the other things pcbx can find on Edge.Cuts: the sentence with what was found, and NO offer
            gap = "the outline on Edge.Cuts does not close: it is open between (100.0000, 100.0000) and (140.0000, " \
                  "100.0000) mm, a gap of 40.0000 mm"
            for found, detail in (("not_closed", gap), ("several_loops", "2 closed loops on Edge.Cuts lie beside each "
                                                        "other, none inside another"), ("no_area", "what is drawn on "
                                                        "Edge.Cuts (1 item) closes and holds no area")):
                job = self.job(work, record=stop_record(found, detail, items=3))
                self.assertEqual(job.meaning(), "nothing was placed - draw a closed board outline on Edge.Cuts first: " + detail)
                self.assertFalse(job.wants_outline(), found)
            # no offer while the run goes on, after another exit code, or for a run that was started on a drawn outline
            self.assertFalse(self.job(work, code=None, record=stop_record()).wants_outline())
            for code in (0, 1, 2, 3, 4):
                self.assertFalse(self.job(work, code=code, record=dict(stop_record(), exit_code=code)).wants_outline(), code)
                self.assertIsNone(self.job(work, code=code, record=stop_record()).no_outline(), code)
            again = self.job(work, record=stop_record(), drawn={"board": "x", "source": "y", "width_mm": 40.0, "height_mm": 30.0})
            self.assertFalse(again.wants_outline(), "a run on a drawn outline is offered the outline a second time")
            # a run the user stopped after it had ended so: the run's own exit code, from run.json, counts (B-603)
            stopped = self.job(work, code=1, record=stop_record())
            stopped.stopped_after = 2.0
            self.assertTrue(stopped.meaning().startswith("stopped by you after 2 s - but the run had already finished, its "
                                                         "result is whole: nothing was placed - draw a closed board outline"))
            self.assertTrue(stopped.wants_outline())

    def test_the_other_exit_codes_read_as_before(self):
        launcher = self.launcher
        self.assertEqual(sorted(launcher.EXIT_MEANING), [0, 1, 2, 3, 4])
        with Work() as work:
            for code in (2, 3, 4, 7):
                job = self.job(work, "place", code=code, record={"exit_code": code, "result": None})
                self.assertEqual(job.meaning(), launcher.EXIT_MEANING.get(code, "ended with exit code " + str(code)))
            plain = self.job(work, "route", code=0, record={"exit_code": 0, "result": None})
            self.assertEqual((plain.time_limit, plain.drawn), (None, None))
            self.assertEqual(plain.text().splitlines()[1:4], ["board (saved file): " + str(work.board),
                                                              "run folder: " + plain.out, "command: pcbx route"])

    def test_the_commands_are_command_lines_of_the_es_python(self):
        launcher = self.launcher
        python = str(ROOT / ".venv" / "Scripts" / "python.exe")
        board = str(FIXTURE)
        self.assertEqual(launcher.outline_command(str(ROOT), board), [python, "-m", "pcbx.plugin.outline", board, "--ask"])
        self.assertEqual(launcher.outline_command(str(ROOT), board, "62,5", " 40 mm"),
                         [python, "-m", "pcbx.plugin.outline", board, "--width=62,5", "--height= 40 mm"])      # as typed
        self.assertEqual(launcher.outline_command(str(ROOT), board, "-5", 30, out=str(ROOT / "tmp" / "x")),
                         [python, "-m", "pcbx.plugin.outline", board, "--width=-5", "--height=30",
                          "--out=" + str(ROOT / "tmp" / "x")])
        self.assertEqual(sorted(launcher.ACTIONS), ["all", "check", "place", "route", "rules"])      # no new command

    def test_a_run_on_a_drawn_outline_keeps_its_time_limit_and_says_which_board_it_was_made_on(self):
        with Work() as work:
            drawn = {"drawn": True, "board": str(work.path / "copy" / "b.kicad_pcb"), "source": str(work.board),
                     "width_mm": 62.5, "height_mm": 40.0}
            job = self.job(work, "place", code=0, record={"exit_code": 0, "result": None}, time_limit=1200, drawn=drawn)
            self.assertEqual((job.time_limit, job.drawn), (1200, drawn))
            lines = job.text().splitlines()
            self.assertEqual(lines[1], "board (a COPY of your project with the outline 62.5 x 40 mm drawn by pcbx): "
                             + str(work.board))
            self.assertEqual(lines[2], "your own board file (not written - it has no outline still): " + str(work.board))
            self.assertEqual(lines[3], "run folder: " + job.out)
            # start() hands both to the Job: read from its source, no engine is started here
            source = (PACKAGE / "launcher.py").read_text(encoding="utf-8")
            self.assertIn("def start(action, board_path, home=None, out=None, time_limit=None, drawn=None):", source)
            self.assertIn("time_limit=time_limit, drawn=drawn)", source)

    def test_the_question_and_the_drawing_through_the_launcher(self):
        launcher = self.launcher
        with Work() as work:
            before = listing(work.path)
            asked = launcher.outline_ask(str(work.board), home=str(ROOT))
            self.assertEqual((asked["exit_code"], asked["can_draw"], asked["parts"]), (0, True, 11))
            self.assertIn("cannot stand on a board smaller than this", asked["bound"])
            self.assertIn("The rectangle is centred on the parts as they lie", asked["where"])
            # nothing typed: no process is started for it
            for width, height in (("", "30"), ("40", "  "), ("", "")):
                answer = launcher.outline_draw(str(work.board), width, height, home=str(ROOT))
                self.assertEqual((answer["drawn"], answer["exit_code"], answer["refused"]),
                                 (False, None, "enter a width and a height in mm, e.g. 80 and 50"))
            refused = launcher.outline_draw(str(work.board), "abc", "30", home=str(ROOT))
            self.assertEqual((refused["drawn"], refused["exit_code"]), (False, 2))
            self.assertIn("the width 'abc' is no positive number of millimetres", refused["refused"])
            small = launcher.outline_draw(str(work.board), "5", "5", home=str(ROOT))
            self.assertEqual((small["drawn"], small["exit_code"]), (False, 2))
            self.assertIn("5 x 5 mm is smaller than the parts can stand on", small["refused"])
            self.assertEqual(listing(work.path), before)                  # so far nothing was written
            drawn = launcher.outline_draw(str(work.board), "62,5", "40 mm", home=str(ROOT))
            self.assertEqual((drawn["drawn"], drawn["exit_code"], drawn["width_mm"], drawn["height_mm"]), (True, 0, 62.5, 40.0))
            copy = Path(drawn["board"])
            self.assertEqual(copy.parent.parent, work.path / "in" / "pcbx_out")
            self.assertEqual(Board.load(copy).outline_found()["found"], "one")
            self.assertEqual(Path(drawn["source"]), work.board)
            self.assertEqual(kfile.sha256_of(work.board), before["in/" + work.board.name])
            # an engine that gives no answer is an answer that says so, not an error
            silent = launcher.outline_answer([sys.executable, "-c", "print('no answer here')"], str(ROOT))
            self.assertEqual((silent["drawn"], silent["can_draw"], silent["exit_code"]), (False, False, 0))
            self.assertEqual(silent["refused"], "pcbx gave no answer (exit code 0): no answer here")
            missing = launcher.outline_answer([str(work.path / "no_python.exe"), "-m", "x"], str(ROOT))
            self.assertEqual(missing["drawn"], False)
            self.assertTrue(missing["refused"].startswith("pcbx could not be started: "), missing["refused"])


class TestInKiCad(unittest.TestCase):
    """The window and the box in KiCad's own Python (the Python beside kicad-cli, with pcbnew and wx) - built, never
    shown; what a press does is asked of their own handlers."""

    HEAD = ["import sys, json, os",
            "sys.path.insert(0, sys.argv[1])",
            "import wx",
            "app = wx.App(False)",
            "from pcbx_kicad import action, launcher",
            "class Ended:                                       # a process that has ended with this exit code",
            "    pid = 0",
            "    def __init__(self, code): self.code = code",
            "    def poll(self): return self.code"]

    def run_in_kicad(self, lines, args):
        out = kicad.run_python("\n".join(self.HEAD + lines), [str(PLUGIN)] + [str(arg) for arg in args], timeout=900)
        return json.loads(out.strip().splitlines()[-1])

    def test_the_window_offers_the_outline_only_where_the_board_has_none(self):
        with Work() as work:
            def case(name, action, code, record, scale=1.0):
                out = work.path / "runs" / name.replace(" ", "_")
                out.mkdir(parents=True)
                (out / "run.json").write_text(json.dumps(record), encoding="utf-8")
                return {"name": name, "action": action, "code": code, "out": str(out), "board": str(work.board), "scale": scale}

            gap = "the outline on Edge.Cuts does not close: it is open between (100.0000, 100.0000) and (140.0000, " \
                  "100.0000) mm, a gap of 40.0000 mm"
            cases = [case("place no item", "place", 5, stop_record()),
                     case("all no item", "all", 5, stop_record()),
                     case("place no item large text", "place", 5, stop_record(), scale=1.5),
                     case("place not closed", "place", 5, stop_record("not_closed", gap, items=3)),
                     case("place done", "place", 0, {"exit_code": 0, "result": None, "moved_parts": []}),
                     case("route open", "route", 1, {"exit_code": 1, "result": None, "moved_parts": []}),
                     case("place refused", "place", 3, {"exit_code": 3, "result": None, "moved_parts": []})]
            plan = work.path / "plan.json"
            plan.write_text(json.dumps(cases), encoding="utf-8")
            seen = self.run_in_kicad([
                "with open(sys.argv[2], 'r', encoding='utf-8') as handle:",
                "    cases = json.load(handle)",
                "seen = []",
                "for case in cases:",
                "    job = launcher.Job(case['action'], case['board'], sys.argv[3], case['out'], Ended(case['code']),",
                "                       case['out'] + '.log', ['pcbx', case['action']])",
                "    window = action.RunWindow(None, job)           # built, never shown",
                "    for control in (window.status, window.outline_text, window.outline_button):",
                "        control.SetFont(control.GetFont().Scaled(case['scale']))",
                "    before = [window.outline_text.IsShown(), window.outline_button.IsShown()]",
                "    window.on_timer(None)                          # the run has ended: the window shows the verdict",
                "    window.SendSizeEvent()                         # ... and lays itself out, as when it is shown",
                "    lines = window.outline_text.GetLabel().splitlines()",
                "    button = window.outline_button",
                "    seen.append({'name': case['name'], 'before': before, 'shown': window.IsShown(),",
                "                 'offer': [window.outline_text.IsShown(), button.IsShown()], 'live': button.IsEnabled(),",
                "                 'label': button.GetLabel(), 'sentence': ' '.join(lines),",
                "                 'widths': [window.outline_text.GetTextExtent(line).GetWidth() for line in lines],",
                "                 'line_height': window.outline_text.GetTextExtent('Xg').GetHeight(),",
                "                 'given': [window.outline_text.GetSize().GetWidth(), window.outline_text.GetSize().GetHeight()],",
                "                 'left': window.outline_text.GetPosition().x,",
                "                 'button': [button.GetPosition().x, button.GetPosition().y, button.GetSize().GetWidth(),",
                "                            button.GetSize().GetHeight(), button.GetBestSize().GetWidth()],",
                "                 'inside': window.status.GetParent().GetClientSize().GetWidth(),",
                "                 'status': ' '.join(window.status.GetLabel().splitlines()),",
                "                 'status_bottom': window.status.GetPosition().y + window.status.GetSize().GetHeight(),",
                "                 'text_top': window.text.GetPosition().y,",
                "                 'row': [each.GetLabel() for each in (window.folder_button, window.report_button,",
                "                         window.push_button, window.stop_button, window.close_button)],",
                "                 'push': window.push_button.IsEnabled(), 'stop': window.stop_button.IsEnabled()})",
                "    window.Destroy()",
                "print(json.dumps({'seen': seen, 'offer': launcher.OUTLINE_OFFER, 'button': launcher.OUTLINE_BUTTON}))",
            ], [plan, ROOT])
        rows = {row["name"]: row for row in seen["seen"]}
        self.assertEqual(len(rows), 7)
        self.assertEqual(seen["button"], "Draw the outline from a size ...")
        for name, row in rows.items():
            self.assertFalse(row["shown"], "a window was shown")
            self.assertEqual(row["before"], [False, False], name)         # nothing is offered while the run goes on
            self.assertEqual(row["row"][0], "Open the run folder", name)  # the row of five buttons is as it was
            self.assertEqual(row["row"][2:], ["Put the new tracks and vias into the open board", "Stop", "Close"], name)
            self.assertFalse(row["push"], name)
            offered = name in ("place no item", "all no item", "place no item large text")
            self.assertEqual(row["offer"], [offered, offered], name)
            if not offered:                                               # the hidden line takes no room: the text box
                self.assertEqual(row["text_top"], row["status_bottom"] + EDGE, name)        # follows the verdict
                continue
            self.assertTrue(row["live"], name)
            self.assertEqual(row["label"], seen["button"])
            self.assertEqual(row["sentence"], seen["offer"], name)        # the launcher's sentence, word for word
            width, height = row["given"]
            self.assertLessEqual(max(row["widths"]), width, f"{name}: a line of the offer is cut")
            self.assertLessEqual(len(row["widths"]) * row["line_height"], height, name)
            left, top, wide, high, best = row["button"]
            self.assertGreaterEqual(wide, best, name)                     # the button is not squeezed ...
            self.assertLessEqual(left + wide, row["inside"] - EDGE, name)        # ... and lies inside the window
            self.assertGreaterEqual(left, row["left"] + width, name)      # behind its sentence, not over it
            self.assertGreaterEqual(top, row["status_bottom"], name)      # under the verdict
            self.assertGreaterEqual(row["text_top"], top + high, name)    # above the text box
        self.assertEqual(rows["place no item"]["status"], "pcbx place: nothing was placed - draw a closed board outline on "
                         "Edge.Cuts first: there is no item on Edge.Cuts")
        self.assertTrue(rows["place not closed"]["status"].endswith("a gap of 40.0000 mm"))
        self.assertGreater(len(rows["place no item large text"]["widths"]), 1, "the offer needs two lines at 1.5")

    def test_the_box_says_the_bound_refuses_and_cancel_leaves_everything_as_it_was(self):
        refused = [["abc", "30"], ["40", ""], ["5", "40"], ["0", "30"], ["9.2", "6.9"]]
        with Work() as work:
            before = listing(work.path / "in")
            (work.path / "run5").mkdir()
            (work.path / "run5" / "run.json").write_text(json.dumps(stop_record()), encoding="utf-8")
            seen = self.run_in_kicad([
                "job = launcher.Job('place', sys.argv[2], sys.argv[3], sys.argv[4], Ended(5), sys.argv[4] + '.log',",
                "                   ['pcbx', 'place'], time_limit=60)",
                "def texts(dialog):",
                "    out = {'inside': dialog.GetClientSize().GetWidth(), 'room': dialog.text_room()}",
                "    for name in ('intro', 'bound', 'message'):",
                "        control = getattr(dialog, name)",
                "        lines = control.GetLabel().splitlines()",
                "        out[name] = {'text': ' '.join(lines), 'left': control.GetPosition().x,",
                "                     'widths': [control.GetTextExtent(line).GetWidth() for line in lines],",
                "                     'line_height': control.GetTextExtent('Xg').GetHeight(),",
                "                     'given': [control.GetSize().GetWidth(), control.GetSize().GetHeight()]}",
                "    out['buttons'] = [[each.GetLabel(), each.IsEnabled(), each.GetPosition().x + each.GetSize().GetWidth(),",
                "                       each.GetPosition().y + each.GetSize().GetHeight()]",
                "                      for each in (dialog.draw_button, dialog.cancel_button)]",
                "    out['height'] = dialog.GetClientSize().GetHeight()",
                "    return out",
                "def left(dialog):",
                "    return dialog.GetReturnCode() in (wx.ID_OK, wx.ID_CANCEL)",
                "seen = {'scales': {}, 'tries': []}",
                "for scale in (1.0, 1.5):",
                "    dialog = action.OutlineDialog(None, job)       # built, never shown: it asks pcbx for the least size",
                "    for control in (dialog.intro, dialog.bound, dialog.message, dialog.width_label, dialog.height_label,",
                "                    dialog.draw_button, dialog.cancel_button):",
                "        control.SetFont(control.GetFont().Scaled(scale))",
                "    dialog.say('Not drawn: ' + sys.argv[6])        # a long sentence: it is wrapped as the others are",
                "    seen['scales'][str(scale)] = texts(dialog)",
                "    dialog.Destroy()",
                "dialog = action.OutlineDialog(None, job)",
                "seen['first'] = texts(dialog)",
                "seen['fields'] = [dialog.width_field.GetValue(), dialog.height_field.GetValue(), dialog.width_field.IsEnabled()]",
                "seen['asked'] = {key: dialog.asked.get(key) for key in ('can_draw', 'parts', 'bound', 'where', 'exit_code')}",
                "for width, height in json.loads(sys.argv[5]):",
                "    dialog.width_field.SetValue(width)",
                "    dialog.height_field.SetValue(height)",
                "    dialog.on_draw(None)                           # the press on 'Draw it ...'",
                "    seen['tries'].append({'typed': [width, height], 'message': ' '.join(dialog.message.GetLabel().splitlines()),",
                "                          'drawn': dialog.drawn, 'left': left(dialog), 'shown': dialog.IsShown(),",
                "                          'files': sorted(os.listdir(os.path.dirname(sys.argv[2])))})",
                "dialog.on_cancel(None)                             # the press on Cancel",
                "seen['cancel'] = {'drawn': dialog.drawn, 'code': dialog.GetReturnCode() == wx.ID_CANCEL,",
                "                  'shown': dialog.IsShown(), 'files': sorted(os.listdir(os.path.dirname(sys.argv[2])))}",
                "dialog.Destroy()",
                "print(json.dumps(seen))",
            ], [work.board, ROOT, work.path / "run5", json.dumps(refused),
                "40 x 5 mm is smaller than the parts can stand on: its shorter side is 5 mm, and H1's courtyard needs "
                "6.9 x 6.9 mm - no side of the board can be shorter than 6.9 mm"])
            after = listing(work.path / "in")
        self.assertEqual(after, before, "the project folder is not as it was after refusals and Cancel")
        self.assertEqual(seen["asked"]["can_draw"], True)
        self.assertEqual((seen["asked"]["parts"], seen["asked"]["exit_code"]), (11, 0))
        first = seen["first"]
        self.assertEqual(first["intro"]["text"], "pcbx draws ONE rectangle on Edge.Cuts, as wide and as high as you say, "
                         "into a COPY of the project and runs the same command again on that copy. Your board file is not "
                         "written. The rectangle is centred on the parts as they lie: round (126.555, 111.775) mm.")
        self.assertEqual(first["bound"]["text"], seen["asked"]["bound"])            # pcbx's sentence, word for word
        self.assertIn("an area of 64.01 mm2", first["bound"]["text"])
        self.assertEqual(first["message"]["text"], "")
        self.assertEqual(seen["fields"], ["", "", True])                  # it asks for the two numbers and proposes none
        self.assertEqual([button[:2] for button in first["buttons"]], [["Draw it and run place again", True], ["Cancel", True]])
        wanted = ("the width 'abc' is no positive number of millimetres", "enter a width and a height in mm",
                  "5 x 40 mm is smaller than the parts can stand on: its shorter side is 5 mm",
                  "the width must be more than 0 mm", "9.2 x 6.9 mm is smaller than the parts can stand on: it has 63.48 mm2")
        self.assertEqual([entry["typed"] for entry in seen["tries"]], refused)
        for entry, sentence in zip(seen["tries"], wanted):
            self.assertTrue(entry["message"].startswith("Not drawn: " + sentence), entry)
            self.assertIsNone(entry["drawn"], entry["typed"])
            self.assertFalse(entry["left"], f"the box ended on the refused size {entry['typed']}")
            self.assertFalse(entry["shown"], "a window was shown")
            self.assertEqual(entry["files"], sorted(before), entry["typed"])        # no copy, no pcbx_out
        self.assertIn("no side of the board can be shorter than 6.9 mm", seen["tries"][2]["message"])       # the bound ...
        self.assertIn("H1's courtyard needs 6.9 x 6.9 mm", seen["tries"][2]["message"])                    # ... and its source
        self.assertEqual(seen["cancel"], {"drawn": None, "code": True, "shown": False, "files": sorted(before)})
        # no text of the box is cut, at the text scale 1.0 and 1.5: every line lies inside its control, every control
        # and both buttons inside the box
        for scale, measured in list(seen["scales"].items()) + [("first", first)]:
            for name in ("intro", "bound", "message"):
                text = measured[name]
                width, height = text["given"]
                self.assertLessEqual(max(text["widths"] or [0]), width, f"{name} at {scale}: a line is cut")
                self.assertLessEqual(len(text["widths"]) * text["line_height"], height, f"{name} at {scale}")
                self.assertLessEqual(max(text["widths"] or [0]), measured["room"], f"{name} at {scale}")
                self.assertLessEqual(text["left"] + width, measured["inside"] - EDGE, f"{name} at {scale}")
            for label, _live, right, bottom in measured["buttons"]:
                self.assertLessEqual(right, measured["inside"] - EDGE, f"{label} at {scale}")
                self.assertLessEqual(bottom, measured["height"] - EDGE, f"{label} at {scale}")
        self.assertGreater(len(seen["scales"]["1.5"]["message"]["widths"]), 1)       # the measurement is a live one

    def test_the_box_draws_and_the_window_starts_the_buttons_command_on_the_copy(self):
        """The box's own handler draws (a real pcbx.plugin.outline); the window's step behind the box starts the run
        that follows - seen here by its command line, with an 'engine' that is the launcher's own start() on the copy.
        The run itself is `rules` on purpose: quick, and started the same way; the real `place` is the next test."""
        with Work() as work:
            before = listing(work.path / "in")
            (work.path / "run5").mkdir()
            (work.path / "run5" / "run.json").write_text(json.dumps(stop_record()), encoding="utf-8")
            seen = self.run_in_kicad([
                "job = launcher.Job('rules', sys.argv[2], sys.argv[3], sys.argv[4], Ended(5), sys.argv[4] + '.log',",
                "                   ['pcbx', 'rules'], time_limit=300)",
                "window = action.RunWindow(None, job)               # built, never shown",
                "window.on_timer(None)",
                "dialog = action.OutlineDialog(window, job)         # built, never shown",
                "dialog.width_field.SetValue('62,5')",
                "dialog.height_field.SetValue('40 mm')",
                "dialog.on_draw(None)                               # the press on 'Draw it ...'",
                "drawn = dialog.drawn",
                "seen = {'offered': window.outline_button.IsShown(), 'code': dialog.GetReturnCode() == wx.ID_OK,",
                "        'message': dialog.message.GetLabel(), 'shown': [window.IsShown(), dialog.IsShown()],",
                "        'drawn': {key: drawn.get(key) for key in ('drawn', 'board', 'source', 'width_mm', 'height_mm')}}",
                "dialog.Destroy()",
                "second = window.run_again(drawn)                   # what on_outline does behind the box; not shown",
                "again = second.job",
                "seen.update({'argv': again.argv, 'out': again.out, 'time_limit': again.time_limit, 'home': again.home,",
                "             'command': launcher.command(again.home, 'rules', drawn['board'], again.out, 300),",
                "             'beside': os.path.dirname(launcher.default_out(job.board_path, 'rules')),",
                "             'offer_after': window.outline_button.IsShown(), 'kept': again.drawn == drawn,",
                "             'title': second.GetTitle()})",
                "again.wait(300)",
                "second.on_timer(None)",
                "seen.update({'exit': again.exit_code, 'wants': again.wants_outline(), 'lines': again.text().splitlines()[:4],",
                "             'offered_again': second.outline_button.IsShown(), 'shown_after': [window.IsShown(), second.IsShown()],",
                "             'files': sorted(os.listdir(again.out)) if os.path.isdir(again.out) else []})",
                "window.Destroy()",
                "second.Destroy()",
                "print(json.dumps(seen))",
            ], [work.board, ROOT, work.path / "run5"])
            after = listing(work.path / "in")
            copy = Path(seen["drawn"]["board"])
            self.assertEqual(Board.load(copy).outline_found()["found"], "one")
            self.assertEqual({name: digest for name, digest in after.items() if not name.startswith("pcbx_out/")}, before)
        self.assertTrue(seen["offered"])
        self.assertTrue(seen["code"], "the box did not end with OK after the outline was drawn")
        self.assertEqual(seen["shown"] + seen["shown_after"], [False] * 4, "a window was shown")
        self.assertEqual((seen["drawn"]["drawn"], seen["drawn"]["width_mm"], seen["drawn"]["height_mm"]), (True, 62.5, 40.0))
        self.assertEqual(Path(seen["drawn"]["source"]), work.board)
        self.assertEqual(copy.parent.parent, work.path / "in" / "pcbx_out")
        # the same call as the button's: the command line of pcbx, on the copy, with the first run's time limit ...
        self.assertEqual(seen["argv"], seen["command"])
        self.assertEqual(seen["argv"][:5], [str(PYTHON), "-m", "pcbx", "rules", str(copy)])
        self.assertEqual((seen["time_limit"], Path(seen["home"])), (300, ROOT))
        # ... its run folder beside the USER's project, where every run of the button lies - not beside the copy
        self.assertEqual(Path(seen["out"]).parent, Path(seen["beside"]))
        self.assertEqual(Path(seen["beside"]), work.path / "in" / "pcbx_out")
        self.assertTrue(seen["kept"])
        self.assertFalse(seen["offer_after"], "the first window still offers the outline after the run was started")
        self.assertEqual(seen["exit"], 0, seen["lines"])
        self.assertFalse(seen["wants"])
        self.assertFalse(seen["offered_again"])
        self.assertEqual(seen["lines"][1], "board (a COPY of your project with the outline 62.5 x 40 mm drawn by pcbx): "
                         + str(copy))
        self.assertEqual(seen["lines"][2], "your own board file (not written - it has no outline still): " + str(work.board))
        self.assertIn("run.json", seen["files"])

    @unittest.skipIf(QUICK, "two real runs of `pcbx place` through the window's own handlers")
    def test_the_run_that_follows_does_not_stop_for_the_outline_a_second_time(self):
        """A REAL `pcbx place`, started as the button starts it, on the board without an outline: it stops before any
        work (exit code 5, the owner's sentence first, run.json `no_outline`) and the window offers the outline. With
        the outline drawn the window starts the same command on the copy - and that run does not end with exit code 5
        and leaves no `no_outline`: it cannot stop for the outline a second time."""
        with Work() as work:
            given = kfile.sha256_of(work.board)
            seen = self.run_in_kicad([
                "job = launcher.run('place', sys.argv[2], timeout=300, time_limit=60)       # the button's call",
                "window = action.RunWindow(None, job)               # built, never shown",
                "window.on_timer(None)",
                "first = {'exit': job.exit_code, 'argv': job.argv, 'wants': job.wants_outline(), 'out': job.out,",
                "         'no_outline': job.record().get('no_outline'), 'time_limit': job.time_limit,",
                "         'printed': [line for line in job.log(0).splitlines() if line.strip()][:2],",
                "         'status': ' '.join(window.status.GetLabel().splitlines()),",
                "         'offered': window.outline_button.IsShown(), 'files': sorted(os.listdir(job.out))}",
                "drawn = launcher.outline_draw(job.board_path, '40', '30', home=job.home)       # what the box hands on",
                "second = window.run_again(drawn)                   # the window's step behind the box; not shown",
                "again = second.job",
                "seen = {'first': first, 'board': drawn.get('board'), 'argv': again.argv, 'time_limit': again.time_limit,",
                "        'command': launcher.command(again.home, 'place', drawn['board'], again.out, 60)}",
                "again.wait(780)",
                "second.on_timer(None)",
                "seen.update({'exit': again.exit_code, 'record_exit': again.record().get('exit_code'),",
                "             'no_outline': again.record().get('no_outline'), 'wants': again.wants_outline(),",
                "             'offered': second.outline_button.IsShown(), 'seconds': again.seconds,",
                "             'status': ' '.join(second.status.GetLabel().splitlines()), 'log': again.log(4000),",
                "             'result': again.result_board(), 'shown': [window.IsShown(), second.IsShown()]})",
                "window.Destroy()",
                "second.Destroy()",
                "print(json.dumps(seen))",
            ], [work.board, ROOT])
            self.assertEqual(kfile.sha256_of(work.board), given)          # the user's board is as it was
            copy = Path(seen["board"])
            self.assertEqual(Board.load(copy).outline_found()["found"], "one")
        first = seen["first"]
        self.assertEqual(first["exit"], EXIT_NO_OUTLINE, first)
        self.assertEqual(first["argv"][1:4] + first["argv"][-2:], ["-m", "pcbx", "place", "--time-limit", "60"])
        self.assertEqual(first["printed"][0], NO_OUTLINE_SENTENCE)        # the owner's sentence is the first line
        self.assertEqual((first["no_outline"]["found"], first["no_outline"]["message"]), ("no_item", NO_OUTLINE_SENTENCE))
        self.assertEqual(first["status"], "pcbx place: nothing was placed - draw a closed board outline on Edge.Cuts first: "
                         "there is no item on Edge.Cuts")
        self.assertTrue(first["wants"] and first["offered"])
        self.assertEqual(seen["shown"], [False, False], "a window was shown")
        self.assertEqual(seen["argv"], seen["command"])                   # the same call as the button's, on the copy
        self.assertEqual(seen["argv"][3:5] + seen["argv"][-2:], ["place", str(copy), "--time-limit", "60"])
        self.assertEqual(seen["time_limit"], first["time_limit"])
        said = f"the second run ended with exit code {seen['exit']} after {seen['seconds']:.0f} s: {seen['status']}"
        self.assertNotEqual(seen["exit"], EXIT_NO_OUTLINE, said + "\n" + seen["log"])
        self.assertEqual(seen["exit"], seen["record_exit"], said)         # it ended by itself, with its own verdict
        self.assertIn(seen["exit"], (0, 1, 3), said + "\n" + seen["log"])
        self.assertIsNone(seen["no_outline"], said)
        self.assertNotIn(NO_OUTLINE_SENTENCE, seen["log"])
        self.assertFalse(seen["wants"] or seen["offered"], said)


if __name__ == "__main__":
    unittest.main()
