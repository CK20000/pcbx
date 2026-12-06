"""
Tests of pcbx.checker.batch.opens (CHECKER-B; CASE-048, ACCEPTANCE_NOTES N-018): KiCad's DRC lists are cut off at
499 unconnected items / 499 clearance violations / 199 violations of any other type, and the tables say so.

One test starts KiCad (skipped with PCBX_QUICK=1): on a benchmark input far below the cap, KiCad's connectivity
counts exactly what the frozen manifest has from the DRC list. Scratch in ES/tmp/checker-b/batch_*.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pcbx.checker.batch import opens, report                      # noqa: E402

QUICK = os.environ.get("PCBX_QUICK") == "1"


class Scratch(unittest.TestCase):
    def setUp(self):
        self.home = ROOT / "tmp" / "checker-b" / f"batch_{uuid.uuid4().hex[:8]}"
        self.home.mkdir(parents=True)
        self.real_count = opens.kicad_open_count
        self.calls = []

        def counted(board, fill=True, timeout=900.0):
            self.calls.append(Path(board).name)
            return {"open": 1345, "zones": 2, "filled": 2, "seconds": 0.1}

        opens.kicad_open_count = counted

    def tearDown(self):
        opens.kicad_open_count = self.real_count
        shutil.rmtree(self.home, ignore_errors=True)

    def score(self, name: str, unconnected, sha="aa", board=True, **more) -> Path:
        folder = self.home / name
        folder.mkdir(parents=True, exist_ok=True)
        board_path = folder / "out.kicad_pcb"
        if board:
            board_path.write_text("(kicad_pcb)", encoding="utf-8")
        data = {"row": name, "unconnected": unconnected, "board_sha256": sha, "board_file": str(board_path),
                "drc_errors": 0, "drc_errors_by_type": {}, "drc_errors_not_scored": {}}
        data.update(more)
        (folder / "score.json").write_text(json.dumps(data), encoding="utf-8")
        return folder / "score.json"


class Caps(Scratch):
    def test_which_counts_are_at_a_cap(self):
        self.assertTrue(opens.is_capped({"unconnected": 499}))
        self.assertFalse(opens.is_capped({"unconnected": 498}))
        self.assertFalse(opens.is_capped({"unconnected": None}))
        self.assertFalse(opens.is_capped(None))
        self.assertEqual(opens.capped_error_types({"clearance": 499, "track_width": 199, "via_dangling": 198,
                                                   "shorting_items": 200}),
                         ["clearance", "shorting_items", "track_width"])
        self.assertEqual(opens.capped_error_types({"clearance": 199}), [])           # clearance has the larger list
        self.assertEqual(opens.errors_capped({"drc_errors_by_type": {"track_width": 199},
                                              "drc_errors_not_scored": {"lib_footprint_mismatch": 199, "text_height": 3}}),
                         ["lib_footprint_mismatch", "track_width"])
        self.assertEqual(opens.capped_error_types(None), [])

    def test_words_for_a_table(self):
        self.assertEqual(opens.shown({"unconnected": 12}), "12")
        self.assertEqual(opens.shown({"unconnected": 499}), "at least 499 (the list is full)")
        self.assertEqual(opens.shown({"unconnected": 499}, {"open": 1345}),
                         "at least 499 (KiCad's connectivity: 1345, not scored)")
        self.assertEqual(opens.shown({}), "-")
        self.assertEqual(opens.shown_errors(199, ["track_width"]), "at least 199")
        self.assertEqual(opens.shown_errors(7, []), "7")
        self.assertEqual(opens.shown_errors(None, []), "-")

    def test_a_list_that_is_not_full_is_left_alone(self):
        path = self.score("small", 120)
        self.assertIsNone(opens.true_opens(path))
        self.assertEqual(self.calls, [])
        self.assertFalse(path.with_name(opens.FILE_NAME).exists())
        self.assertIsNone(report.cap_info(path))

    def test_a_full_list_is_counted_once_and_kept(self):
        path = self.score("video", 499)
        data = opens.true_opens(path)
        self.assertEqual((data["open"], data["listed"], data["board_sha256"]), (1345, 499, "aa"))
        self.assertIn("not scored", data["note"])
        self.assertEqual(opens.true_opens(path)["open"], 1345)
        self.assertEqual(self.calls, ["out.kicad_pcb"])                 # the second call read the kept file
        self.assertEqual(opens.read_true_opens(path)["open"], 1345)
        self.assertEqual(report.cap_info(path), {"unconnected_full": True, "open_true": 1345, "errors_at_cap": []})

    def test_a_kept_count_of_another_board_is_not_used(self):
        path = self.score("video", 499)
        opens.true_opens(path)
        path = self.score("video", 499, sha="bb")                       # the row was run again: another board
        self.assertIsNone(opens.read_true_opens(path))
        self.assertEqual(report.cap_info(path), {"unconnected_full": True, "open_true": None, "errors_at_cap": []})
        self.assertEqual(opens.true_opens(path)["board_sha256"], "bb")
        self.assertEqual(len(self.calls), 2)

    def test_a_board_that_is_gone_or_kicad_that_fails_gives_a_reason_not_a_number(self):
        path = self.score("gone", 499, board=False)
        data = opens.true_opens(path)
        self.assertNotIn("open", data)
        self.assertIn("not there any more", data["missing"])

        def broken(board, fill=True, timeout=900.0):
            raise ValueError("KiCad gave no count")

        opens.kicad_open_count = broken
        data = opens.true_opens(self.score("broken", 499))
        self.assertNotIn("open", data)
        self.assertIn("ValueError: KiCad gave no count", data["missing"])
        self.assertFalse((self.home / "broken" / opens.FILE_NAME).exists())

    def test_the_judges_check_json_is_read_where_the_board_was_checked(self):
        # check.json of `pcbx check` (K-209): kicad.capped and kicad.unconnected_counted, the count from the copper
        path = self.score("checked", 499)
        check = {"kicad": {"unconnected": 499, "capped": {"unconnected": True, "types": ["track_width"]},
                           "unconnected_counted": 1210}}
        (path.parent / "out").mkdir()
        (path.parent / "out" / "check.json").write_text(json.dumps(check), encoding="utf-8")
        info = report.cap_info(path)
        self.assertEqual(info, {"unconnected_full": True, "open_true": 1210, "errors_at_cap": ["track_width"],
                                "open_true_from": "the judge's count from the copper"})
        self.assertEqual(report.open_cell(499, info),
                         "at least 499 (the judge's count from the copper: 1210, not scored)")
        self.assertIn("`r`: the list of unconnected items is full; the judge's count from the copper counts 1210; error "
                      "types at their cap: track_width", report.cap_lines({"r": info})[0])
        self.assertEqual(self.calls, [])                                # no KiCad job for a table
        # KiCad's own connectivity, once counted, is the number that is shown
        opens.true_opens(path)
        self.assertEqual(report.cap_info(path), {"unconnected_full": True, "open_true": 1345,
                                                 "errors_at_cap": ["track_width"]})
        # a checked board below every cap: nothing to say
        small = self.score("fine", 12)
        (small.parent / "check.json").write_text(json.dumps({"kicad": {"capped": {"unconnected": False, "types": []},
                                                                       "unconnected_counted": 12}}), encoding="utf-8")
        self.assertIsNone(report.cap_info(small))

    def test_error_types_at_their_cap_without_a_full_list_of_opens(self):
        path = self.score("errors", 3, drc_errors=204, drc_errors_by_type={"track_width": 199, "clearance": 5})
        self.assertEqual(report.cap_info(path), {"unconnected_full": False, "open_true": None,
                                                 "errors_at_cap": ["track_width"]})
        self.assertEqual(report.error_cell(204, report.cap_info(path)), "at least 204")
        self.assertEqual(report.open_cell(3, report.cap_info(path)), "3")
        self.assertEqual(self.calls, [])


class Denominator(Scratch):
    """`connections_total` of a manifest row is the list of unconnected items of the unrouted input - the number the
    frozen score divides by. At the cap the input has more connections than the list shows."""

    def row(self, row_id, total, text="(kicad_pcb)", write=True, sha=None) -> dict:
        board = self.home / "inputs" / f"{row_id}.kicad_pcb"
        board.parent.mkdir(parents=True, exist_ok=True)
        if write:
            board.write_bytes(text.encode("utf-8"))
        return {"id": row_id, "stage": "route", "connections_total": total, "input": f"inputs/{row_id}.kicad_pcb",
                "input_sha256": sha or hashlib.sha256(text.encode("utf-8")).hexdigest()}

    def test_which_rows_divide_by_a_list_that_is_cut_off(self):
        self.assertTrue(opens.total_capped({"connections_total": 499}))
        self.assertFalse(opens.total_capped({"connections_total": 496}))
        self.assertFalse(opens.total_capped({"connections_total": None}))
        self.assertFalse(opens.total_capped({}))
        self.assertFalse(opens.total_capped(None))

    def test_the_input_of_such_a_row_is_counted_once_and_kept(self):
        rows = [self.row("video.route", 499), self.row("h743.route", 496)]
        kept = self.home / "kept" / opens.INPUT_FILE
        found = opens.input_opens(rows, self.home, kept)
        self.assertEqual(list(found), ["video.route"])                  # 496 is a whole list
        self.assertEqual((found["video.route"]["open"], found["video.route"]["listed"]), (1345, 499))
        self.assertEqual(found["video.route"]["input"], "inputs/video.route.kicad_pcb")
        self.assertIn("not scored", found["video.route"]["note"])
        self.assertEqual(self.calls, ["video.route.kicad_pcb"])
        self.assertEqual(opens.input_opens(rows, self.home, kept)["video.route"]["open"], 1345)
        self.assertEqual(len(self.calls), 1)                            # the second call read the kept file
        self.assertEqual(opens.read_input_opens(kept, rows)["video.route"]["open"], 1345)
        self.assertEqual(list(opens.read_input_opens(kept)), ["video.route"])
        self.assertEqual(len(opens.input_opens(rows, self.home, kept, force=True)), 1)
        self.assertEqual(len(self.calls), 2)

    def test_a_kept_count_of_another_input_is_not_used(self):
        kept = self.home / opens.INPUT_FILE
        opens.input_opens([self.row("video.route", 499)], self.home, kept)
        changed = [self.row("video.route", 499, text="(kicad_pcb (version 2))")]     # the manifest was built again
        self.assertEqual(opens.read_input_opens(kept, changed), {})
        found = opens.input_opens(changed, self.home, kept)
        self.assertEqual(found["video.route"]["input_sha256"], changed[0]["input_sha256"])
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(opens.read_input_opens(kept, changed)["video.route"]["open"], 1345)

    def test_an_input_that_is_gone_or_is_another_file_gives_a_reason_not_a_number(self):
        kept = self.home / opens.INPUT_FILE
        gone = opens.input_opens([self.row("gone.route", 499, write=False)], self.home, kept)
        self.assertNotIn("open", gone["gone.route"])
        self.assertIn("is not there", gone["gone.route"]["missing"])
        other = opens.input_opens([self.row("other.route", 499, sha="00" * 32)], self.home, kept)
        self.assertNotIn("open", other["other.route"])
        self.assertIn("sha256 differs", other["other.route"]["missing"])
        self.assertEqual(self.calls, [])                                # KiCad was not asked for either
        self.assertEqual(opens.read_input_opens(kept, [self.row("gone.route", 499, write=False)]), {})
        self.assertEqual(opens.read_input_opens(self.home / "nothing.json"), {})

        def broken(board, fill=True, timeout=900.0):
            raise ValueError("KiCad gave no count")

        opens.kicad_open_count = broken
        failed = opens.input_opens([self.row("broken.route", 499)], self.home, kept)
        self.assertIn("ValueError: KiCad gave no count", failed["broken.route"]["missing"])


class Cells(unittest.TestCase):
    def test_cells(self):
        cap = {"unconnected_full": True, "open_true": 1345, "errors_at_cap": []}
        self.assertEqual(report.open_cell(499, cap), "at least 499 (KiCad's connectivity: 1345, not scored)")
        self.assertEqual(report.open_cell(499, dict(cap, open_true=None)), "at least 499 (the list is full)")
        self.assertEqual(report.open_cell(499, None), "at least 499 (the list is full)")     # the count itself tells
        self.assertEqual(report.open_cell(12, None), "12")
        self.assertEqual(report.open_cell(None, cap), "-")
        self.assertEqual(report.error_cell(0, cap), "0")
        self.assertEqual(report.error_cell(None, None), "-")

    def test_note_under_a_table(self):
        self.assertEqual(report.cap_lines({}), [])
        lines = report.cap_lines({"video_4layer.route": {"unconnected_full": True, "open_true": 1345, "errors_at_cap": []},
                                  "h743_fc.route": {"unconnected_full": False, "open_true": None,
                                                    "errors_at_cap": ["track_width"]},
                                  "x.route": {"unconnected_full": True, "open_true": None, "errors_at_cap": ["clearance"]}})
        text = lines[0]
        self.assertIn("ACCEPTANCE_NOTES N-018", text)
        self.assertIn("NOT scored", text)
        self.assertIn("`video_4layer.route`: the list of unconnected items is full; KiCad's connectivity counts 1345", text)
        self.assertIn("`h743_fc.route`: error types at their cap: track_width", text)
        self.assertIn("`x.route`: the list of unconnected items is full; KiCad's connectivity was not asked; error types "
                      "at their cap: clearance", text)


@unittest.skipIf(QUICK, "starts KiCad")
class KiCadCounts(unittest.TestCase):
    def test_below_the_cap_the_connectivity_counts_what_the_drc_lists(self):
        manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
        row = next(row for row in manifest["rows"] if row["id"] == "synth_g4_6layer.route")
        data = opens.kicad_open_count(ROOT / row["input"])
        self.assertEqual(data["open"], row["unconnected_filled"])
        self.assertGreaterEqual(data["zones"], 1)
        unfilled = opens.kicad_open_count(ROOT / row["input"], fill=False)
        self.assertGreaterEqual(unfilled["open"], data["open"])


if __name__ == "__main__":
    unittest.main()
