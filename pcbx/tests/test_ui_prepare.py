"""pcbx.ui.prepare: 'Place all parts again' lifts the parts off the board in a COPY - in rows beside the outline, the
copper of their nets taken off, never a locked part - and an outline is drawn into a copy (order no. 49)."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from pcbx import kfile, kicad
from pcbx.board import Board
from pcbx.place.model import Model
from pcbx.project import Project
from pcbx.ui import prepare
from pcbx.tests.test_ui_facts import FIXTURES, KICAD, without_outline


def model_of(board: Path) -> Model:
    return Model.open(Project.open(board))


@unittest.skipUnless(KICAD, "KiCad applies the moves of a board")
class PlaceAgain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_prepare_"))
        for name in ("src", "full"):
            shutil.copytree(FIXTURES / name, cls.folder / name)
        cls.src = cls.folder / "src" / "test1.kicad_pcb"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_all_parts_lie_beside_the_outline_and_the_source_is_not_written(self):
        before = kfile.sha256_of(self.src)
        out = prepare.place_again(self.src, self.folder / "all", mode="all")
        self.assertEqual(kfile.sha256_of(self.src), before)
        self.assertEqual(out, self.folder / "all" / "test1.kicad_pcb")
        model = model_of(out)
        self.assertEqual(sorted(model.unplaced), sorted(model.parts))      # every part is to be placed
        right = model.outline.bounds[2]
        for part in model.parts.values():
            self.assertGreater(part.fp.courtyard().bounds[0], right + prepare.PILE_OFFSET_MM - 0.01)
            self.assertEqual(part.fp.rot, 0.0)
        said = json.loads((out.parent / prepare.REPORT_NAME).read_text(encoding="utf-8"))
        self.assertEqual(len(said["lifted"]), 10)
        self.assertEqual(said["kept"], {})
        self.assertTrue((out.parent / "test1.kicad_sch").is_file())         # the project travels with the board

    def test_movable_parts_only_leave_the_connectors_where_they_are(self):
        source = {ref: part.fp.pose for ref, part in model_of(self.src).parts.items()}
        out = prepare.place_again(self.src, self.folder / "parts", mode="parts")
        model = model_of(out)
        self.assertEqual(sorted(model.unplaced), ["C1", "C2", "R1", "R2", "R3", "R4"])
        for ref in ("P1", "P2", "P3", "P4"):
            self.assertEqual(model.parts[ref].fp.pose[:2], source[ref][:2])
            self.assertTrue(model.parts[ref].fixed)

    def test_a_locked_part_stays_and_locked_copper_too(self):
        board = Board.load(self.src)
        nets = board.fp("R1").nets()
        self.assertGreaterEqual(len(nets), 2)
        start = board.pads(nets[0])[0].pos
        board.add_track(nets[0], "F.Cu", start, (start[0] + 2.0, start[1]), 0.25)
        start = board.pads(nets[1])[0].pos
        board.add_track(nets[1], "B.Cu", start, (start[0], start[1] + 2.0), 0.25, locked=True)
        stage = board.save(self.folder / "stage" / "test1.kicad_pcb")
        locked_dir = self.folder / "locked"
        kicad.copy_project_context(self.src.parent, locked_dir, "test1")
        locked = locked_dir / "test1.kicad_pcb"
        kicad.apply_placement(stage, locked, [{"ref": "R2", "locked": True}])
        r2 = model_of(locked).parts["R2"].fp.pose
        out = prepare.place_again(locked, self.folder / "locked_all", mode="all")
        said = json.loads((out.parent / prepare.REPORT_NAME).read_text(encoding="utf-8"))
        self.assertNotIn("R2", said["lifted"])
        self.assertIn("locked", said["kept"]["R2"])
        self.assertEqual(said["copper_removed"]["tracks"], 1)
        self.assertEqual(said["copper_removed"]["locked_kept"], 1)
        again = Board.load(out)
        self.assertEqual([track.net for track in again.tracks], [nets[1]])
        self.assertEqual(model_of(out).parts["R2"].fp.pose, r2)

    def test_what_cannot_be_prepared_is_refused_with_its_reason(self):
        with self.assertRaises(prepare.PrepareError):
            prepare.place_again(self.src, self.folder / "bad_mode", mode="everything")
        busy = self.folder / "busy"
        busy.mkdir()
        (busy / "something.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(prepare.PrepareError):
            prepare.place_again(self.src, busy, mode="all")
        bare = without_outline(self.folder / "full" / "test1.kicad_pcb", self.folder / "bare" / "test1.kicad_pcb")
        with self.assertRaises(prepare.PrepareError) as caught:
            prepare.place_again(bare, self.folder / "bare_again", mode="all")
        self.assertIn("no outline", str(caught.exception))

    def test_an_outline_and_then_all_parts_again_as_the_page_asks_it(self):
        bare = without_outline(self.folder / "full" / "test1.kicad_pcb", self.folder / "page" / "test1.kicad_pcb")
        drawn = prepare.outline(bare, self.folder / "page_out" / "outline", 60, 45)
        found = Board.load(drawn).outline_found()
        self.assertEqual(found["found"], "one")
        self.assertIn("60.000 x 45.000 mm", found["detail"])
        self.assertTrue((drawn.parent / prepare.OUTLINE_REPORT_NAME).is_file())
        with self.assertRaises(prepare.PrepareError):                       # it has an outline now
            prepare.outline(drawn, self.folder / "page_out" / "again", 60, 45)
        placed_again = prepare.place_again(drawn, self.folder / "page_out" / "placed_again", mode="all")
        model = model_of(placed_again)
        self.assertEqual(len(model.unplaced), 11)


if __name__ == "__main__":
    unittest.main()
