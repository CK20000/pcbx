"""
B-417 - `pcbx tune run` does not hold against the tuned board a DRC type whose COUNT KiCad does not repeat on one
saved file (the engine's twin of K-027: pcbx.tune.judge `errors_added` and `judge`, pcbx.tune.cli `_tune`).

THE FINDING (BUILDER-C, 2026-12-09 16:20): `pcbx tune run` on buspirate5 bent not one track (2417 tracks before and
after) and ended `open` with "KiCad's DRC finds errors on the tuned board that the untuned board does not have:
invalid_outline (2)" - KiCad counted 8 `invalid_outline` on the board before and 10 on the tuned one; a second run
of the same command counted 9 and 9. The outline of that board is not closed, and KiCad's count of what is wrong
with it changes from check to check (six checks of ONE saved file: 8, 8, 9, 8, 8, 9 - BUILDER-B's probe of 12-08).

  * THE COUNTS, no board: the two documents of that day as cases - 8 / 10 is no new error and is SAID
    (`errors_not_theirs`), 9 / 9 says nothing; a clearance error the board before did not have IS one, also beside a
    count that wandered; a count that fell is nothing; FROM NONE TO SOME the type is an error like every other (the
    judge's reading, K-027: a sound outline counts 0 on every check); the types are the engine's ONE list
    (pcbx.power.regions.NOT_OF_COPPER): a type named there is left out here too - there is no second list;
  * THE JUDGE with a stand-in for KiCad's part: `judge` gives `errors_new` and `errors_not_theirs` beside each other;
    `before=False` judges the tuned board alone - both are None;
  * THE COMMAND with a stand-in for the judge: more `invalid_outline` alone is a warning and no error; a new
    clearance error is `open` and named by its type, the count that wandered beside it stays a warning; a judge's
    document without the new key (written before B-417) is read as it always was.

No KiCad is needed: a two-layer board of 20 x 20 mm with two nets of 8 mm each (nothing to lengthen - as on
buspirate5, where not one track was bent).
"""
import os
import shutil
import types
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.tune import judge

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_tune_judge_counts_{uuid.uuid4().hex[:8]}"
SWITCH = "V2-LENGTH-TUNE"
# the `judge` of two documents of `pcbx tune run` on buspirate5, 2026-12-09, to the letter: (`errors_by_type` of the
# tuned board, `errors_before`). The first ended `open` over the outline alone, the second - the same command - not
WANDERED = ({"invalid_outline": 10, "skew_out_of_range": 3}, {"invalid_outline": 8, "skew_out_of_range": 3})
REPEATED = ({"invalid_outline": 9}, {"invalid_outline": 9})
PAIR = {"id": "group A B", "kind": "group_skew", "interface": "test", "nets": ["A", "B"], "base": None,
        "tolerance_mm": 0.2, "rule": True, "rule_name": "pcbx test"}
_env_before = None

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "A")
	(net 2 "B")
"""
LINES = {"A": (1, (12.0, 14.0, 20.0, 14.0)), "B": (2, (12.0, 18.0, 20.0, 18.0))}       # 8 mm each, 4 mm apart


def setUpModule():
    global _env_before
    _env_before = os.environ.get("PCBX_TRY")
    os.environ["PCBX_TRY"] = SWITCH


def tearDownModule():
    if _env_before is None:
        os.environ.pop("PCBX_TRY", None)
    else:
        os.environ["PCBX_TRY"] = _env_before
    shutil.rmtree(TMP, ignore_errors=True)


def two_equal_lines() -> Board:
    """Two nets, each one track of 8 mm on F.Cu (0.2 mm wide) between two pads of 0.6 x 0.6 mm."""
    text = HEAD
    count = 0
    for net, (number, (x0, y0, x1, y1)) in LINES.items():
        for x, y in ((x0, y0), (x1, y1)):
            count += 1
            text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000001{count:05d}") (at {x:g} {y:g})
		(property "Reference" "P{count}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000002{count:05d}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000003{count:05d}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {number} "{net}") (uuid "00000000-0000-4000-8000-0000004{count:05d}"))
	)
"""
        count += 1
        text += (f'\t(segment (start {x0:g} {y0:g}) (end {x1:g} {y1:g}) (width 0.2) (layer "F.Cu") (net {number}) '
                 f'(uuid "00000000-0000-4000-8000-0000005{count:05d}"))\n')
    text += """	(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"lines_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "lines.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


class TheCounts(unittest.TestCase):
    """`errors_added`: the counts of the tuned board held against those of the board before - numbers alone."""

    def test_eight_then_ten_on_an_outline_nobody_touched_is_no_new_error_and_is_said(self):
        self.assertEqual(judge.errors_added(*WANDERED), ({}, {"invalid_outline": 2}))

    def test_nine_and_nine_says_nothing(self):
        self.assertEqual(judge.errors_added(*REPEATED), ({}, {}))

    def test_a_clearance_error_the_board_before_did_not_have_is_one(self):
        was = dict(WANDERED[1])
        self.assertEqual(judge.errors_added(dict(was, clearance=1), was), ({"clearance": 1}, {}))
        # ... also beside a count that wandered, and a type that grew counts by how much
        now = dict(WANDERED[0], clearance=4, shorting_items=1)
        self.assertEqual(judge.errors_added(now, dict(was, clearance=3)),
                         ({"clearance": 1, "shorting_items": 1}, {"invalid_outline": 2}))

    def test_a_count_that_fell_is_nothing(self):
        self.assertEqual(judge.errors_added({"invalid_outline": 8, "clearance": 1}, {"invalid_outline": 10, "clearance": 2}), ({}, {}))
        self.assertEqual(judge.errors_added({}, {"clearance": 2}), ({}, {}))

    def test_from_none_to_some_it_is_an_error_like_every_other(self):
        """The judge's reading (K-027): the count does not repeat on an outline that CAME malformed; a board that came
        with a sound outline counts 0 on every check - an `invalid_outline` on its tuned board is new."""
        self.assertEqual(judge.errors_added({"invalid_outline": 1}, {}), ({"invalid_outline": 1}, {}))
        self.assertEqual(judge.errors_added({"invalid_outline": 2, "clearance": 2}, {"clearance": 2, "invalid_outline": 0}),
                         ({"invalid_outline": 2}, {}))

    def test_the_types_are_the_engines_one_list(self):
        from pcbx.power import regions
        self.assertIn("invalid_outline", regions.NOT_OF_COPPER)
        counts = ({"silk_edge_clearance": 3, "clearance": 1}, {"silk_edge_clearance": 1})
        self.assertEqual(judge.errors_added(*counts), ({"clearance": 1, "silk_edge_clearance": 2}, {}))
        with mock.patch.object(regions, "NOT_OF_COPPER", ("invalid_outline", "silk_edge_clearance")):
            self.assertEqual(judge.errors_added(*counts), ({"clearance": 1}, {"silk_edge_clearance": 2}))


class TheJudge(unittest.TestCase):
    """`judge` with a stand-in for KiCad's part (`_judged`): what it says of the two counts."""

    def told(self, now: dict, was: dict, **more) -> tuple:
        board = two_equal_lines()
        seen = []

        def judged(project, source, folder, block, names):
            seen.append(Path(folder).name)
            counts = now if Path(folder).name == "judge" else was
            return {"board": str(source), "errors": sum(counts.values()), "errors_by_type": dict(counts), "unconnected": 0,
                    "said": [], "severities_changed": {}, "length_violations": 0, "skew_violations": 0}

        project = types.SimpleNamespace(dir=Path(board.path).parent, name="lines", pcb_path=Path(board.path))
        with mock.patch.object(judge, "_judged", side_effect=judged):
            return judge.judge(project, board, TMP / f"judge_{uuid.uuid4().hex[:6]}", [PAIR], **more), seen

    def test_the_count_that_wandered_stands_beside_what_is_new(self):
        told, seen = self.told(*WANDERED)
        self.assertEqual(seen, ["judge", "before"])
        self.assertEqual((told["errors_by_type"], told["errors_before"]), WANDERED)       # both counts stay as KiCad gave them
        self.assertEqual((told["errors_new"], told["errors_not_theirs"]), ({}, {"invalid_outline": 2}))

    def test_a_new_clearance_error_is_new_whatever_the_outline_counts(self):
        told, _seen = self.told(dict(WANDERED[0], clearance=1), WANDERED[1])
        self.assertEqual((told["errors_new"], told["errors_not_theirs"]), ({"clearance": 1}, {"invalid_outline": 2}))
        told, _seen = self.told(*REPEATED)
        self.assertEqual((told["errors_new"], told["errors_not_theirs"]), ({}, {}))

    def test_the_tuned_board_judged_alone_compares_nothing(self):
        told, seen = self.told(*WANDERED, before=False)
        self.assertEqual(seen, ["judge"])
        self.assertEqual((told["errors_new"], told["errors_not_theirs"], told["errors_before"]), (None, None, None))


class TheCommand(unittest.TestCase):
    """`pcbx tune run` (pcbx.tune.cli `_tune`) with a stand-in for the judge: what ends `open` and what is a warning."""

    def told(self, **said_by_the_judge) -> tuple:
        from pcbx import params
        from pcbx.tune import cli
        board = two_equal_lines()
        rules = {"nets": {}}
        setup = {"board": board, "rules": rules, "found": [PAIR], "unnamed": [], "context": params.Context(board=board, rules=rules)}
        project = types.SimpleNamespace(dir=Path(board.path).parent, name=Path(board.path).stem, rules=lambda: Rules(board, None, None))
        arguments = types.SimpleNamespace(out=str(TMP / f"command_{uuid.uuid4().hex[:6]}"), keep_partial=False, locked=False)
        judged = {"board": "", "length_violations": 0, "skew_violations": 0, "said": [], "unconnected": 0, "unconnected_before": 0,
                  **said_by_the_judge}
        with mock.patch.object(cli, "_setup", return_value=setup), mock.patch("pcbx.tune.judge.judge", return_value=judged), \
                mock.patch("pcbx.tune.length.height_counts", return_value=True):
            return cli._tune(project, arguments)

    def test_more_of_a_count_kicad_does_not_repeat_is_a_warning_and_no_error(self):
        result, warnings, errors = self.told(errors_new={}, errors_not_theirs={"invalid_outline": 2})
        self.assertEqual(errors, [])
        self.assertEqual((result["nets_lengthened"], result["tracks_after"]), (0, result["tracks_before"]))      # nothing was bent
        said = [line for line in warnings if "invalid_outline (2)" in line]
        self.assertEqual(len(said), 1, warnings)
        self.assertIn("not held against the tuning", said[0])
        self.assertIn("does not repeat on one saved file", said[0])

    def test_a_new_clearance_error_is_open_and_the_count_beside_it_stays_a_warning(self):
        _result, warnings, errors = self.told(errors_new={"clearance": 1}, errors_not_theirs={"invalid_outline": 2})
        self.assertEqual([entry["code"] for entry in errors], ["open"])
        self.assertIn("errors on the tuned board that the untuned board does not have: clearance (1)", errors[0]["message"])
        self.assertNotIn("invalid_outline", errors[0]["message"])
        self.assertEqual(len([line for line in warnings if "invalid_outline (2)" in line]), 1, warnings)

    def test_a_judges_document_without_the_key_is_read_as_it_always_was(self):
        _result, warnings, errors = self.told(errors_new={})
        self.assertEqual(errors, [])
        self.assertFalse(any("does not repeat" in line for line in warnings), warnings)
        _result, _warnings, errors = self.told(errors_new={"invalid_outline": 2})          # what the judge said before B-417
        self.assertEqual([entry["code"] for entry in errors], ["open"])


if __name__ == "__main__":
    unittest.main()
