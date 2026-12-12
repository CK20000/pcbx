"""
Tests of bench/area_row.py (task A-126): a row of the benchmark through the areas and the board-level job, as a tool of
the tree. Without KiCad and without a router - the commands of the engine and the bench's judgement stand in:

  * THE COMMAND LINE: the options as the rows of A-104 and A-106 were run with them; what cannot be read is said;
  * THE BOXES GROW (`grown`, --room) into the free ground only: never nearer than half a millimetre to another box,
    never over a pad of a part that is not the box's own (a guest the box held as it was drawn is no wall), never
    beyond the outline, at most what was asked a side;
  * THE FLOW on a small board (the fixture place_loop as the row's stage folder, two boxes): a row whose one area is
    proven ends with a giant IC, the board-level job and a score; a row where none is proven says so and is v1's own
    row; fewer areas than asked for is no case of the flow; a place row runs v1's place stage first, with a third of
    the row's time; NOTHING IS WRITTEN OUTSIDE THE OUT FOLDER;
  * THE TOOL prints ONE JSON document on stdout and tells the rest on stderr; a holdout board is opened by nobody.
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bench import area_row                                        # noqa: E402
from pcbx.area import AreaSet                                     # noqa: E402

FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
BOARD = box(0.0, 0.0, 40.0, 30.0)
SCORE = {"row": "small.route", "score": 90.0, "routed_pct": 91.67, "unconnected": 1, "drc_errors": 0, "hard_rule_breaks": 0,
         "invalid": [], "time_s": 12.0}


class TestTheCommandLine(unittest.TestCase):
    def test_the_options_as_the_rows_were_run(self):
        row, out, options = area_row.options_of(["pw_foc_drive.route", "out", "--order", "small", "--strangers-ok"])
        self.assertEqual((row, out, options["--order"], options["--strangers-ok"]), ("pw_foc_drive.route", Path("out").resolve(), "small", True))
        self.assertEqual((options["--min-areas"], options["--most"], options["--margin"], options["--room"]), (3, 12, 1.0, 0.0))
        self.assertEqual((options["--strip"], options["--replace"], options["--no-before"], options["--list"]), (False, False, False, False))
        self.assertEqual((options["--engine"], options["--results"], options["--prove-limit"], options["--place-limit"]),
                         (None, None, None, None))
        _row, _out, options = area_row.options_of(["a.place", "o", "--min-areas", "1", "--strip", "--replace", "--room", "4",
                                                   "--margin", "0.5", "--place-limit", "1200", "--engine", "tree", "--results", "r"])
        self.assertEqual((options["--min-areas"], options["--room"], options["--margin"], options["--place-limit"]), (1, 4.0, 0.5, "1200"))
        self.assertEqual((options["--strip"], options["--replace"], options["--engine"], options["--results"]), (True, True, "tree", "r"))

    def test_what_cannot_be_read_is_said(self):
        for words, said in ((["a.route"], "a row id and an out folder"), (["a.route", "out", "more"], "a row id and an out folder"),
                            (["a.route", "out", "--fast"], "unknown option --fast"), (["a.route", "out", "--room"], "--room needs a value"),
                            (["a.route", "out", "--order", "middle"], "--order is large or small"),
                            (["a.route", "out", "--most", "many"], "a number is needed")):
            with self.assertRaises(area_row.Usage) as caught:
                area_row.options_of(words)
            self.assertIn(said, str(caught.exception), words)

    def test_a_count_is_a_number_or_the_length_of_a_list(self):
        self.assertEqual([area_row.how_many(value) for value in (18, [1, 2], None, "3", "many", {"a": 1}, ())], [18, 2, 0, 3, 0, 1, 0])


class TestTheBoxesGrow(unittest.TestCase):
    def test_into_the_free_ground_and_never_nearer_than_half_a_millimetre_to_another_box(self):
        taken = [("left", ["U1"], (5.0, 10.0, 10.0, 15.0)), ("right", ["U2"], (12.0, 10.0, 17.0, 15.0))]
        wider = area_row.grown(taken, [], BOARD, 4.0)
        (_a, _keys, left), (_b, _more, right) = wider
        self.assertEqual((left[0], left[1], left[3]), (1.0, 6.0, 19.0))               # four millimetres a side where the ground is free
        self.assertEqual((right[2], right[1], right[3]), (21.0, 6.0, 19.0))
        self.assertGreaterEqual(right[0] - left[2], 0.5)                             # ... and between the two the gap is kept
        self.assertLess(right[0] - left[2], 0.5 + 2 * 0.25)
        self.assertEqual([(name, keys) for name, keys, _span in wider], [("left", ["U1"]), ("right", ["U2"])])

    def test_a_pad_of_another_part_is_a_wall_and_a_guest_the_box_held_is_none(self):
        taken = [("mcu", ["U1"], (10.0, 10.0, 20.0, 20.0))]
        pads = [(22.0, 12.0, 23.0, 13.0, "C9"),          # a stranger to the right: the box stops 0.2 mm before it
                (12.0, 12.0, 13.0, 13.0, "U1"),          # its own pad
                (19.5, 15.0, 20.5, 16.0, "R7")]          # a guest: it stood in the box as it was drawn - no wall
        (_name, _keys, span), = area_row.grown(taken, pads, BOARD, 4.0)
        self.assertEqual((span[0], span[1], span[3]), (6.0, 6.0, 24.0))
        self.assertLessEqual(span[2], 22.0 - 0.2)
        self.assertGreater(span[2], 22.0 - 0.2 - 0.25)

    def test_never_beyond_the_outline_and_at_most_what_was_asked(self):
        taken = [("edge", ["J1"], (1.0, 1.0, 6.0, 6.0))]
        (_name, _keys, span), = area_row.grown(taken, [], BOARD, 4.0)
        self.assertEqual((span[0], span[1]), (0.5, 0.5))                             # 0.3 mm inside the board's box, in quarter steps
        self.assertEqual((span[2], span[3]), (10.0, 10.0))
        self.assertEqual(area_row.grown(taken, [], BOARD, 0.0), taken)               # nothing asked: as drawn
        (_name, _keys, small), = area_row.grown(taken, [], BOARD, 0.5)
        self.assertEqual(small, (0.5, 0.5, 6.5, 6.5))


class Commands:
    """The engine's commands, standing in: `pcbx place` writes a board, `pcbx area prove` writes the board on and the
    area file with the proof of its area (proven where the test says so), `pcbx area join` writes the board it
    'published' and answers as the command does."""

    def __init__(self, proven=(), place_writes=True):
        self.proven, self.place_writes, self.calls = set(proven), place_writes, []

    def __call__(self, *words, keep=None):
        words = [str(word) for word in words]
        self.calls.append(words)
        if words[:2] == ["pcbx", "place"]:
            project, placed = Path(words[2]), Path(words[words.index("--out") + 1])
            if self.place_writes:
                placed.mkdir(parents=True)
                shutil.copyfile(project.with_suffix(".kicad_pcb"), placed / project.with_suffix(".kicad_pcb").name)
            return (1 if self.place_writes else 3), {"result": {}}, ""
        if words[:2] == ["pcbx.area", "prove"]:
            project, area_id, folder = Path(words[2]), words[words.index("--id") + 1], Path(words[words.index("--out") + 1])
            stem, ok = project.stem, area_id in self.proven
            folder.mkdir(parents=True)
            shutil.copyfile(project.with_suffix(".kicad_pcb"), folder / f"{stem}.kicad_pcb")
            kept = AreaSet.load(project.parent / f"{stem}.pcbx_areas.json")
            failing = [] if ok else [{"net": "/A", "reason": "end_boxed_in"}, {"net": "/B", "reason": "short_of_room"}]
            for area in kept.areas:
                if area.id == area_id:
                    area.locked = ok
                    area.proof = {"state": "proven" if ok else "not_proven", "sound": True, "waits": [], "failing": failing}
            kept.save(folder / f"{stem}.pcbx_areas.json")
            result = {"state": "proven" if ok else "not_proven", "sound": True, "failing": failing, "waits": [],
                      "pins": [{"net": "/A", "ok": True}, {"net": "/B", "ok": ok}], "growth": {"stands": False}, "moved_parts": []}
            return (0 if ok else 1), {"result": result, "errors": []}, ""
        if words[:2] == ["pcbx.area", "join"]:
            project, job = Path(words[2]), Path(words[words.index("--out") + 1])
            job.mkdir(parents=True)
            shutil.copyfile(project.with_suffix(".kicad_pcb"), job / f"{project.stem}.kicad_pcb")
            document = {"result": {"state": "open", "connections": {"total": 12, "open": 1}, "between_areas": [],
                                   "exits": [{"area": "U2_ldo", "net": "/A", "ok": True}, {"area": "U2_ldo", "net": "/B", "ok": False}],
                                   "copper": {"locked": 7, "ways_out": 3, "taken_off": 1, "of_the_input": {}, "gone": [], "changed": []},
                                   "areas": [{"id": "U2_ldo", "giant": True, "why_not": None, "unchanged": True, "pins": 2, "pins_reached": 1}],
                                   "closure": {"inside": [], "through": [], "unserved": [], "blamed": [], "locked": 7, "open": []},
                                   "stage": {"command": "route", "exit_code": 1, "gate": {"ok": True, "breaks": []}, "given_up": None}},
                        "errors": [{"code": "open", "nets": ["/B"]}], "warnings": []}
            if keep is not None:
                Path(keep).write_text(json.dumps(document), encoding="utf-8")
            return 1, document, ""
        raise AssertionError(f"no such command is planned here: {words}")


class TestTheFlow(unittest.TestCase):
    """A small board as the row's stage folder; two boxes round two of its blocks (the boxes themselves stand in: the
    fixture's parts are not placed)."""

    BOXES = [("U2_ldo", ["U2", "C4"], (5.0, 5.0, 12.0, 11.0)), ("Q1/bridge", ["Q1", "R3"], (20.0, 5.0, 30.0, 14.0))]

    def setUp(self):
        self.home = ROOT / "tmp" / f"area_row_{uuid.uuid4().hex[:8]}"
        self.addCleanup(shutil.rmtree, self.home, True)
        stage = self.home / "stage"
        stage.mkdir(parents=True)
        for suffix in (".kicad_pcb", ".kicad_pro"):
            if FIXTURE.with_suffix(suffix).is_file():
                shutil.copyfile(FIXTURE.with_suffix(suffix), stage / f"small{suffix}")
        self.stage, self.out = stage, self.home / "out"
        self.before = sorted(path.name for path in stage.iterdir())
        self.judged = []

    def judge(self, engine, results, command, row_id, board, came, out, seconds):
        self.judged.append((row_id, Path(board), Path(came), Path(out)))
        return dict(SCORE)

    def flow(self, commands, stage="route", limit=60, **options):
        row = {"id": f"small.{stage}", "input": str(self.stage / "small.kicad_pcb"), "stage": stage, "time_limit_s": limit}
        words = ["small." + stage, str(self.out)]
        for name, value in options.items():
            words += [name] if value is True else [name, str(value)]
        _row, out, read = area_row.options_of(words)
        index = SimpleNamespace(blocks={"U2_ldo": {}, "Q1/bridge": {}, "U1_unknown": {}, "J1_conn": {}})
        with mock.patch.object(area_row, "boxes_of_blocks", return_value=(index, list(self.BOXES))) as boxes, \
                contextlib.redirect_stderr(io.StringIO()) as told:
            code, summary = area_row.through_the_areas(row, out, read, ROOT, self.home / "results", command=commands, judged=self.judge)
        self.told, self.boxes = told.getvalue(), boxes
        return code, summary

    def test_a_row_whose_one_area_is_proven_ends_with_a_giant_ic_and_a_score(self):
        commands = Commands(proven=["U2_ldo"])
        code, summary = self.flow(commands, **{"--min-areas": 2, "--order": "small", "--strangers-ok": True})
        self.assertEqual(code, 0)
        self.assertEqual((summary["row"], summary["areas"], summary["giants"]), ("small.route", 2, ["U2_ldo"]))
        self.assertEqual(summary["no_giants"], {"Q1_bridge": "it is not proven: 2 failing rows"})
        self.assertEqual({name: (row["state"], row["failing"], row["pins"]) for name, row in summary["proofs"].items()},
                         {"U2_ldo": ("proven", 0, 2), "Q1_bridge": ("not_proven", 2, 2)})
        self.assertEqual((summary["join"]["state"], summary["join"]["connections"], summary["join"]["pins"]),
                         ("open", {"total": 12, "open": 1}, [2, 1]))
        self.assertEqual((summary["join"]["copper"]["locked"], summary["join"]["closure"]["locked"], summary["join"]["closure"]["inside"]), (7, 7, 0))
        self.assertEqual(summary["score"], SCORE)
        self.assertEqual(summary["floor"], {key: None for key in ("routed_pct", "unconnected", "drc_errors", "hard_breaks", "score", "time_s")})
        # the commands, in their order: each proof reads the project the proof before it wrote; the job gets the board as
        # it came and the row's own limit
        self.assertEqual([call[:2] for call in commands.calls], [["pcbx.area", "prove"], ["pcbx.area", "prove"], ["pcbx.area", "join"]])
        first, second, job = commands.calls
        self.assertEqual((Path(first[2]), first[first.index("--id") + 1]), (self.out / "in" / "small.kicad_pro", "U2_ldo"))
        self.assertEqual((Path(second[2]), second[second.index("--id") + 1]), (self.out / "prove_01_U2_ldo" / "small.kicad_pro", "Q1_bridge"))
        self.assertEqual((Path(job[2]), job[job.index("--time-limit") + 1], Path(job[job.index("--before") + 1])),
                         (self.out / "prove_02_Q1_bridge" / "small.kicad_pro", "60", self.out / "in" / "small.kicad_pcb"))
        self.assertEqual(self.judged, [("small.route", self.out / "join" / "small.kicad_pcb", self.out / "in" / "small.kicad_pcb", self.out)])
        self.assertEqual(self.boxes.call_args[0][1:], (1.0, 12, "small", True, 0.0))
        # what it wrote: the summary as it returned it, the job's own document - and nothing outside the out folder
        self.assertEqual(json.loads((self.out / "summary.json").read_text(encoding="utf-8")), json.loads(json.dumps(summary, default=str)))
        self.assertEqual(json.loads((self.out / "join_stdout.json").read_text(encoding="utf-8"))["result"]["state"], "open")
        self.assertEqual(sorted(path.name for path in self.home.iterdir()), ["out", "stage"])
        self.assertEqual(sorted(path.name for path in self.stage.iterdir()), self.before)
        self.assertIn("GIANT ICs 1 of 2: ['U2_ldo']", self.told)

    def test_a_row_where_no_area_is_proven_says_so_and_is_v1s_own_row(self):
        commands = Commands(proven=[])
        code, summary = self.flow(commands, **{"--min-areas": 1})
        self.assertEqual((code, summary["giants"]), (3, []))
        self.assertEqual(summary["said"], "no area is a giant IC: the job has nothing to close - this row is v1's own")
        self.assertEqual(sorted(summary["no_giants"]), ["Q1_bridge", "U2_ldo"])
        self.assertEqual([call[:2] for call in commands.calls], [["pcbx.area", "prove"], ["pcbx.area", "prove"]])     # no job
        self.assertNotIn("join", summary)
        self.assertNotIn("score", summary)
        self.assertEqual(self.judged, [])
        self.assertEqual(json.loads((self.out / "summary.json").read_text(encoding="utf-8"))["said"], summary["said"])

    def test_fewer_areas_than_asked_for_is_no_case_of_the_flow(self):
        commands = Commands(proven=["U2_ldo"])
        code, summary = self.flow(commands)                                          # the default: three areas or more
        self.assertEqual((code, summary["areas"], commands.calls), (3, 2, []))
        self.assertEqual(summary["said"], "fewer than 3 areas can be drawn: this board is no case of the flow (three areas or more)")

    def test_the_boxes_alone(self):
        commands = Commands()
        code, summary = self.flow(commands, **{"--list": True})
        self.assertEqual((code, commands.calls, [entry["id"] for entry in summary["boxes"]]), (0, [], ["U2_ldo", "Q1_bridge"]))
        self.assertEqual(summary["boxes"][0]["polygon"], [[5.0, 5.0], [12.0, 5.0], [12.0, 11.0], [5.0, 11.0]])

    def test_a_place_row_runs_v1s_place_stage_first_with_a_third_of_the_rows_time(self):
        commands = Commands(proven=["U2_ldo"])
        code, summary = self.flow(commands, stage="place", limit=1200, **{"--min-areas": 2})
        self.assertEqual(code, 0)
        place = commands.calls[0]
        self.assertEqual((place[:2], Path(place[2]), Path(place[place.index("--out") + 1]), place[place.index("--time-limit") + 1]),
                         (["pcbx", "place"], self.out / "in" / "small.kicad_pro", self.out / "placed", "400"))
        self.assertEqual(self.boxes.call_args[0][0].pcb_path, self.out / "placed" / "small.kicad_pcb")   # the areas are drawn on the placed board
        self.assertEqual(Path(commands.calls[1][2]).parent, self.out / "placed")
        self.assertTrue((self.out / "placed" / "small.pcbx_areas.json").is_file())
        # its own limit where one is given - and a place stage that writes no board ends the row there
        shutil.rmtree(self.out)
        commands = Commands(place_writes=False)
        code, summary = self.flow(commands, stage="place", limit=1200, **{"--place-limit": 900})
        self.assertEqual((code, summary["said"], len(commands.calls)), (3, "v1's place stage wrote no board", 1))
        self.assertEqual(commands.calls[0][commands.calls[0].index("--time-limit") + 1], "900")


class TestTheTool(unittest.TestCase):
    def run_main(self, words):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as told:
            code = area_row.main(words)
        return code, out.getvalue(), told.getvalue()

    def test_one_json_document_on_stdout_and_the_rest_on_stderr(self):
        def flow(row, out, options, engine, results):
            area_row.say("PROGRESS small.route: the areas")
            return 0, {"row": row["id"], "areas": 2, "out": str(out), "engine": str(engine), "results": str(results)}

        with mock.patch.object(area_row, "through_the_areas", side_effect=flow):
            code, printed, told = self.run_main(["pw_foc_drive.route", "somewhere", "--results", "other_results"])
        document = json.loads(printed)                                               # ONE document, nothing else
        self.assertEqual((code, document["row"], document["engine"]), (0, "pw_foc_drive.route", str(ROOT)))
        self.assertEqual(document["results"], str(Path("other_results").resolve()))
        self.assertEqual(printed.count("\n"), 1)
        self.assertIn("PROGRESS small.route: the areas", told)

    def test_a_holdout_board_is_opened_by_nobody_and_what_is_no_row_is_said(self):
        with mock.patch.object(area_row, "through_the_areas", side_effect=AssertionError("nothing is run")):
            for words, said in ((["librevna.route", "out"], "a holdout board is opened by nobody"),
                                (["bitaxe_ultra.place", "out"], "a holdout board is opened by nobody"),
                                (["no_such_board.route", "out"], "no row of bench/manifest.json has this id"),
                                (["pw_foc_drive.route"], "a row id and an out folder are needed")):
                code, printed, _told = self.run_main(words)
                self.assertEqual((code, json.loads(printed)["error"]), (2, said), words)


if __name__ == "__main__":
    unittest.main()
