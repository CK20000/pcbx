"""
Mounting holes first - ONE WHOLE RUN (task B-374; the rule and its other tests: pcbx/tests/test_place_mounting_holes.py,
whose scenes this module uses).

`pcbx place` end to end, as the command line runs it (pcbx.cli.run_command), on the fixture of the block loop with four
mounting-hole parts of the schematic laid off the board. What pcbx.place.run says of them - `mounting_holes` in run.json
and one paragraph of report.md - is reached only by a whole run on a board that has such parts off the board, and no row
of the benchmark is one (its eighteen are locked): this test is what runs those lines. It also holds the end of the
sentence on a real result: the board that is published has the four at its corners and not one footprint more.

Not with PCBX_QUICK=1: one whole run (the blocks, their routing, the judge with KiCad's DRC).
"""
import json
import os
import shutil
import unittest

from pcbx.board import Board
from pcbx.tests.test_place_mounting_holes import INSET, OUT, X0, X1, Y0, Y1, footprints_in, four, scene

QUICK = os.environ.get("PCBX_QUICK") == "1"
WHOLE_RUN_S = 300.0             # --time-limit: an upper bound for a busy PC (from 60 s left on the judge is not asked before the end)


class InAWholeRun(unittest.TestCase):
    @unittest.skipIf(QUICK, "PCBX_QUICK=1: one whole run of `pcbx place` (the judge asks KiCad)")
    def test_pcbx_place_says_them_and_its_board_has_them_at_the_corners(self):
        from pcbx import cli
        board = scene("whole", four())
        before = board.read_bytes()
        out = OUT / "whole_out"
        if out.exists():
            shutil.rmtree(out)
        result = cli.run_command("place", board, out=out, options={"images": False, "time_limit": WHOLE_RUN_S})
        log = (out / "log.txt").read_text(encoding="utf-8") if (out / "log.txt").is_file() else ""
        said = (f"`pcbx place` ended with exit code {result.exit_code} "
                f"({result.run.get('error') or result.run.get('message') or 'no error named'})\n" + log[-4000:])
        self.assertEqual(board.read_bytes(), before, "the input was written")
        self.assertIn(result.exit_code, (0, 1), said)           # 1: what the blocks leave open is `pcbx route`'s to finish
        record = json.loads((out / "run.json").read_text(encoding="utf-8"))
        entries = record.get("mounting_holes")
        self.assertIsNotNone(entries, "run.json has no `mounting_holes`\n" + said)
        self.assertEqual([entry["ref"] for entry in entries], ["H1", "H2", "H3", "H4"])
        self.assertEqual([entry["name"] for entry in entries], ["the upper left corner", "the upper right corner",
                                                                 "the lower right corner", "the lower left corner"])
        self.assertEqual([entry["place"][:2] for entry in entries],
                         [[X0 + INSET, Y0 + INSET], [X1 - INSET, Y0 + INSET], [X1 - INSET, Y1 - INSET], [X0 + INSET, Y1 - INSET]])
        for entry in entries:
            self.assertEqual(sorted(entry), ["from_the_box_mm", "name", "place", "ref", "where", "why"])
            self.assertEqual((entry["where"], entry["from_the_box_mm"]), ("corner", [INSET, INSET]))
            self.assertTrue(entry["why"])
        self.assertIn("mounting holes of the schematic, placed before the first block: 4 of 4", log)
        report = " ".join((out / "report.md").read_text(encoding="utf-8").split())
        self.assertEqual(report.count("Mounting holes of the schematic, placed before the first block"), 1)
        for entry in entries:
            self.assertIn(f"{entry['ref']} ({entry['why']}) stands at {entry['name']}, 3.5 mm and 3.5 mm from the sides of the "
                          f"outline", report)
        self.assertTrue(record.get("result"), "the run names no result board\n" + said)
        published = out / record["result"]
        self.assertEqual(footprints_in(published), footprints_in(board))        # pcbx adds no footprint of its own
        placed = {fp.ref: fp for fp in Board.load(published).footprints}
        given = {fp.ref: fp for fp in Board.load(board).footprints}
        self.assertEqual(sorted(placed), sorted(given))
        for entry in entries:                                   # where they were put first is where the result has them
            ref = entry["ref"]
            self.assertEqual([round(placed[ref].x, 3), round(placed[ref].y, 3)], entry["place"][:2], ref)
            self.assertEqual(placed[ref].lib_id, given[ref].lib_id)
            self.assertEqual([(pad.number, pad.kind, pad.net) for pad in placed[ref].pads],
                             [(pad.number, pad.kind, pad.net) for pad in given[ref].pads])


if __name__ == "__main__":
    unittest.main()
