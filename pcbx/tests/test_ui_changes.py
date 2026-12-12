"""A-824 (round UI-2): /api/ext/changes "What changed" - parts moved, tracks and vias added and removed (per net), zones
filled again, rules changed, KiCad's errors new or already there - against the user's board, in one plain sentence."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from pcbx.board import Board
from pcbx.ui import api_changes
from pcbx.tests.test_ui_facts import FIXTURES, KICAD

RUN = "route_20991231_235959"


class Changes(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_changes_"))
        shutil.copytree(FIXTURES / "src", self.folder / "src")
        self.board = self.folder / "src" / "test1.kicad_pcb"

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def with_copper(self, path: Path) -> Path:
        board = Board.load(self.board)
        nets = board.fp("R1").nets()
        start = board.pads(nets[0])[0].pos
        board.add_track(nets[0], "F.Cu", start, (start[0] + 2.0, start[1]), 0.25)
        board.add_track(nets[0], "F.Cu", (start[0] + 2.0, start[1]), (start[0] + 2.0, start[1] + 2.0), 0.25)
        board.add_via(nets[0], (start[0] + 2.0, start[1] + 2.0), 0.6, 0.3)
        return board.save(path)

    def make_run(self, result: Path, drc=None, project: dict = None) -> Path:
        out = self.folder / "src" / "pcbx_out" / RUN
        out.mkdir(parents=True)
        shutil.copyfile(result, out / "test1.kicad_pcb")
        record = {"command": "route", "input": str(self.board), "gate_detail": {"drc": drc or {}}}
        (out / "run.json").write_text(json.dumps(record), encoding="utf-8")
        (out / ".pcbx_run").write_text("a run folder of pcbx", encoding="utf-8")
        if project is not None:
            (out / "test1.kicad_pro").write_text(json.dumps(project), encoding="utf-8")
        return out

    def test_new_copper_is_counted_per_net_in_one_sentence(self):
        after = self.with_copper(self.folder / "after" / "test1.kicad_pcb")
        found = api_changes.changes(self.board, after)
        json.dumps(found)
        self.assertEqual((found["tracks"]["added"], found["tracks"]["removed"]), (2, 0))
        self.assertEqual((found["vias"]["added"], found["vias"]["removed"]), (1, 0))
        net = Board.load(self.board).fp("R1").nets()[0]
        self.assertEqual(found["tracks"]["by_net"], {net: {"added": 2, "removed": 0}})
        self.assertEqual(found["parts"], [])
        self.assertEqual(found["summary"], "2 tracks and 1 via added, nothing removed")
        back = api_changes.changes(after, self.board)                     # the other way round: removed
        self.assertEqual(back["summary"], "2 tracks and 1 via removed")
        same = api_changes.changes(self.board, self.board)
        self.assertEqual(same["summary"], "Nothing changed: the result is your board as it was.")

    @unittest.skipUnless(KICAD, "KiCad applies the moves of a board")
    def test_a_moved_and_turned_part(self):
        board = Board.load(self.board)
        fp = board.fp("R1")
        board.move_footprint("R1", x=fp.x + 3.0, y=fp.y + 4.0, rot=fp.rot + 90.0)
        after = board.save(self.folder / "moved" / "test1.kicad_pcb")
        found = api_changes.changes(self.board, after)
        self.assertEqual([row["ref"] for row in found["parts"]], ["R1"])
        row = found["parts"][0]
        self.assertAlmostEqual(row["moved_mm"], 5.0, places=2)
        self.assertTrue(row["rotated"])
        self.assertEqual(abs(row["turned_deg"]), 90.0)
        self.assertTrue(found["summary"].startswith("1 part moved"))

    def test_the_endpoint_says_new_errors_apart_from_those_already_there_and_changed_rules(self):
        after = self.with_copper(self.folder / "after" / "test1.kicad_pcb")
        project = json.loads(self.board.with_suffix(".kicad_pro").read_text(encoding="utf-8"))
        project.setdefault("net_settings", {}).setdefault("classes", []).append({"name": "HV", "clearance": 1.5})
        self.make_run(after, drc={"before": {"errors": 4, "errors_by_type": {"courtyards_overlap": 4}},
                                  "after": {"errors": 5, "errors_by_type": {"courtyards_overlap": 4, "clearance": 1}}},
                      project=project)
        found = api_changes.get(self.board, {"run": [RUN]})
        self.assertEqual(found["drc"], {"new": 1, "already_there": 4, "before": 4, "after": 5})
        self.assertEqual(found["drc_text"], "KiCad's design check: 1 new error; 4 were already on your board before the run.")
        self.assertTrue(found["rules_changed"])
        self.assertEqual(found["rules"], ["net classes"])
        self.assertEqual(found["summary"], "2 tracks and 1 via added, nothing removed, net classes changed")
        with self.assertRaises(ValueError):
            api_changes.get(self.board, {"run": ["route_19000101_000000"]})


if __name__ == "__main__":
    unittest.main()
