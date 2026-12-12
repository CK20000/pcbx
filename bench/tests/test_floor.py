"""
Tests of bench/floor.py (pcbx v2, tasks K-002 / K-003, K-023): the floor of v1.0.0 and the comparison of a run with it.

Everything lies in a scratch folder under work/CHECKER/bench/tests; results/ is never touched: the module's paths are
redirected, the run folders are written by the tests (run.json, row.json, score.json as the runner writes them).
No KiCad, no engine.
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bench import floor                                           # noqa: E402

NAMES = ("RESULTS", "RUNS", "FLOOR", "HISTORY", "SETS", "MANIFESTS")
ROWS = ["a.route", "a.place", "b.route", "b.place", "c.route"]


def quiet(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        result = function(*args, **kwargs)
    return result, out.getvalue()


class Box:
    """A scratch benchmark: five rows in two manifests, a QUICK set of two, and runs written by hand."""

    def __enter__(self) -> "Box":
        self.path = ROOT / "work" / "CHECKER" / "bench" / "tests" / f"floor_{uuid.uuid4().hex[:8]}"
        self.saved = {name: getattr(floor, name) for name in NAMES}
        results = self.path / "results"
        floor.RESULTS, floor.RUNS = results, results / "runs"
        floor.FLOOR, floor.HISTORY = results / "floor.json", results / "history.jsonl"
        floor.SETS = self.path / "bench" / "sets.json"
        floor.MANIFESTS = (self.path / "bench" / "manifest.json", self.path / "bench" / "manifest_v2.json")
        floor.write_json(floor.MANIFESTS[0], {"rows": [{"id": row_id} for row_id in ROWS[:3]]})
        floor.write_json(floor.MANIFESTS[1], {"rows": [{"id": row_id} for row_id in ROWS[3:]]})
        floor.write_json(floor.SETS, {"QUICK": ["a.route", "b.route"]})
        return self

    def __exit__(self, *_exc):
        for name, value in self.saved.items():
            setattr(floor, name, value)
        shutil.rmtree(self.path, ignore_errors=True)

    def run(self, run_id, rows, jobs=4, engine="e1", judge="j1", changed=(), try_id=None, scorer="s1", knowledge="k1",
            rejudged_from=None):
        """rows: {row id: None (no board) | dict of score.json numbers}. `scorer`: what run.json says of bench/score.py
        ("" = a run made before the runner said it). `rejudged_from`: the folder is a run judged again - its run.json
        carries the FIRST run's state and names the scorer of the second judging itself, as the runner writes it."""
        run_dir = floor.RUNS / run_id
        prints = {"engine": {"sha256": engine + "x" * 20}, "judge": {"sha256": judge + "x" * 20},
                  "knowledge": {"sha256": knowledge + "x" * 20}}
        state = {"engine_source": "work/CHECKER/v1.0.0"}
        document = {"run_id": run_id, "label": f"run {run_id}", "jobs": jobs, "try": try_id, "rows": list(rows),
                    "fingerprint_end": prints, "parts_changed": list(changed), "state": state, "seconds": 100.0}
        if rejudged_from:
            first = floor.read_json(floor.RUNS / rejudged_from / "run.json")
            document.update(rejudged_from=rejudged_from, state=first["state"])
            document["try"] = first.get("try")
            if scorer:
                document["scorer"] = scorer
        elif scorer:
            state["scorer"] = scorer
        floor.write_json(run_dir / "run.json", document)
        for row_id, numbers in rows.items():
            if numbers is None:
                floor.write_json(run_dir / row_id / "row.json", {"row": row_id, "exit_code": 5, "seconds": 7.5, "board": False,
                                                                 "scored": False})
                continue
            score = {"row": row_id, "score": 80.0, "routed_pct": 90.0, "placed_pct": 100.0, "unconnected": 10, "drc_errors": 0,
                     "hard_rule_breaks": 0, "time_s": 120.0, "invalid": [], "check_present": True, "connections_total": 100}
            score.update(numbers)
            floor.write_json(run_dir / row_id / "row.json", {"row": row_id, "exit_code": 0, "seconds": score["time_s"],
                                                             "board": True, "scored": True, "peak_memory_mb": 512.0})
            floor.write_json(run_dir / row_id / "score.json", score)


class TheFloor(unittest.TestCase):
    def test_the_floor_holds_what_v1_did_on_every_row_of_a_run_in_the_form_the_swarm_reads(self):
        with Box() as box:
            box.run("floor_a", {"a.route": {}, "a.place": {"score": 70.5, "routed_pct": 81.25, "drc_errors": 2, "hard_rule_breaks": 1},
                                "b.route": None})
            code, text = quiet(floor.make, ["floor_a"], [], "v1.0.0", "the first night")
            self.assertEqual(code, 0, text)
            data = floor.read_json(floor.FLOOR)
            self.assertEqual((data["engine"], data["run"], data["jobs"]), ("v1.0.0", "floor_a", 4))
            self.assertEqual(list(data["rows"]), ["a.route", "a.place", "b.route"])                # the manifests' order
            row = data["rows"]["a.place"]
            self.assertEqual({key: row[key] for key in floor.NUMBERS},
                             {"routed_pct": 81.25, "placed_pct": 100.0, "unconnected": 10, "drc_errors": 2, "hard_breaks": 1,
                              "score": 70.5, "time_s": 120.0})                                      # swarm/FILES.md
            self.assertTrue(row["result"])
            none = data["rows"]["b.route"]                           # a refusal is a number too: v1.0.0 gave no board
            self.assertEqual((none["result"], none["score"], none["routed_pct"], none["exit_code"]), (False, None, None, 5))
            self.assertIn("no board (exit code 5)", none["why"])
            self.assertEqual(data["rows_missing"], ["b.place", "c.route"])                         # no floor yet: RUN B
            self.assertEqual((row["band"]["measured"], row["band"]["routed_pct"], row["band"]["score"]), (False, 0.0, 0.0))
            self.assertEqual((data["engine_fingerprint"], data["judge_fingerprint"]), ("e1xxxxxxxxxx", "j1xxxxxxxxxx"))
            self.assertEqual((data["scorer_of"], data["runs"][0]["scorer"]), ({"floor_a": "s1"}, "s1"))

    def test_a_later_run_of_the_same_engine_adds_its_rows_and_never_replaces_a_floor(self):
        with Box() as box:
            box.run("floor_a", {"a.route": {}, "a.place": {}})
            box.run("floor_b", {"b.place": {"score": 55.0}, "c.route": None, "a.route": {"score": 1.0}})
            self.assertEqual(quiet(floor.make, ["floor_a"], [], "v1.0.0", "")[0], 0)
            code, text = quiet(floor.make, ["floor_b"], [], "v1.0.0", "")
            self.assertEqual(code, 0, text)
            data = floor.read_json(floor.FLOOR)
            self.assertEqual(list(data["rows"]), ["a.route", "a.place", "b.place", "c.route"])
            self.assertEqual((data["rows"]["a.route"]["score"], data["rows"]["a.route"]["from_run"]), (80.0, "floor_a"))
            self.assertIn("a.route: its floor is from run floor_a - kept", text)
            self.assertEqual([entry["run"] for entry in data["runs"]], ["floor_a", "floor_b"])
            self.assertEqual(data["rows_missing"], ["b.route"])
            # another --jobs, another engine or another judge is another floor: refused, nothing written
            for name, change in (("floor_c", {"jobs": 3}), ("floor_d", {"engine": "e2"}), ("floor_e", {"judge": "j2"})):
                box.run(name, {"b.route": {}}, **change)
                code, text = quiet(floor.make, [name], [], "v1.0.0", "")
                self.assertEqual(code, 2, name)
                self.assertIn("Nothing written", text)
            self.assertEqual(floor.read_json(floor.FLOOR)["rows_missing"], ["b.route"])
            self.assertEqual(quiet(floor.make, ["floor_a"], [], "v2.0.0", "")[0], 2)               # the floor is v1.0.0's

    def test_the_band_of_a_row_is_the_spread_of_v1s_own_runs_of_it(self):
        with Box() as box:
            box.run("floor_a", {"a.route": {"routed_pct": 90.0, "score": 80.0}, "a.place": {}, "b.route": {"routed_pct": 70.0, "score": 60.0}})
            box.run("again_1", {"a.route": {"routed_pct": 88.5, "score": 79.1}, "b.route": {"routed_pct": 70.0, "score": 60.0}})
            box.run("again_2", {"a.route": {"routed_pct": 91.0, "score": 80.4}, "b.route": None})
            code, text = quiet(floor.make, ["floor_a"], ["again_1", "again_2"], "v1.0.0", "")
            self.assertEqual(code, 0, text)
            rows = floor.read_json(floor.FLOOR)["rows"]
            band = rows["a.route"]["band"]
            self.assertEqual((band["measured"], band["routed_pct"], band["score"]), (True, 2.5, 1.3))      # 91.0 - 88.5, 80.4 - 79.1
            self.assertEqual(band["runs"], ["floor_a", "again_1", "again_2"])
            self.assertEqual((rows["a.route"]["routed_pct"], rows["a.route"]["score"]), (90.0, 80.0))      # the floor stays the floor run's
            self.assertEqual((rows["a.place"]["band"]["measured"], rows["a.place"]["band"]["score"]), (False, 0.0))
            steady = rows["b.route"]["band"]                         # the same twice, once no board at all: said
            self.assertEqual((steady["measured"], steady["routed_pct"], steady["result_every_time"]), (True, 0.0, False))
            box.run("other", {"a.route": {}}, engine="e9")           # a repeat by another engine gives no band
            self.assertEqual(quiet(floor.make, [], ["other"], "v1.0.0", "")[0], 2)


class OneRow(unittest.TestCase):
    """Valid first, then the three - hard-rule breaks, DRC errors, routed % - each for itself (D-033): any of them worse
    is below, a gain on one never buys back a loss on another; the score is named, never a verdict; a band only for
    routed % and score."""

    def row(self, **numbers):
        entry = {"routed_pct": 90.0, "placed_pct": 100.0, "unconnected": 10, "drc_errors": 1, "hard_breaks": 1, "score": 80.0,
                 "time_s": 100.0, "result": True, "why": None, "band": {"routed_pct": 2.0, "score": 1.0, "measured": True}}
        entry.update(numbers)
        return entry

    def state(self, floor_row, run_row):
        verdict = floor.compare_row("x.route", floor_row, run_row)
        return verdict["state"], verdict["by"]

    def test_any_of_the_three_worse_is_below_whatever_else_got_better(self):
        base = self.row()
        self.assertEqual(self.state(base, self.row(hard_breaks=2, drc_errors=0, routed_pct=100.0, score=99.0)), ("below", "hard_breaks"))
        self.assertEqual(self.state(base, self.row(drc_errors=2, routed_pct=100.0, score=99.0)), ("below", "drc_errors"))
        # NOT lexical (D-033): fewer hard-rule breaks do not buy back more DRC errors or a lower routed %
        verdict = floor.compare_row("x.route", base, self.row(hard_breaks=0, drc_errors=9, routed_pct=10.0, score=5.0))
        self.assertEqual((verdict["state"], verdict["by"], verdict["worse"], verdict["better"]),
                         ("below", "drc_errors", ["drc_errors", "routed_pct"], ["hard_breaks"]))
        self.assertIn("not bought back by hard_breaks 1 -> 0", verdict["why"])
        self.assertEqual(self.state(base, self.row(drc_errors=0, routed_pct=10.0, score=5.0)), ("below", "routed_pct"))

    def test_the_coordinators_plant_a_drc_error_fewer_and_routed_far_lower_reads_below(self):
        was = self.row(drc_errors=1, routed_pct=77.78, hard_breaks=0, band={"routed_pct": 0.0, "score": 0.0, "measured": False})
        now = self.row(drc_errors=0, routed_pct=50.0, hard_breaks=0)
        verdict = floor.compare_row("aioc.place", was, now)
        self.assertEqual((verdict["state"], verdict["by"], verdict["worse"], verdict["better"]), ("below", "routed_pct", ["routed_pct"], ["drc_errors"]))

    def test_above_only_when_none_is_worse_and_one_is_better(self):
        base = self.row()
        self.assertEqual(self.state(base, self.row(hard_breaks=0)), ("above", "hard_breaks"))
        self.assertEqual(self.state(base, self.row(drc_errors=0, routed_pct=92.1)), ("above", "drc_errors"))
        verdict = floor.compare_row("x.route", base, self.row(routed_pct=92.1, score=10.0))       # the score fell: named, no verdict
        self.assertEqual((verdict["state"], verdict["by"], verdict["score"]), ("above", "routed_pct", "fell"))
        self.assertIn("NAMED, no verdict: the score fell", verdict["why"])

    def test_routed_moves_inside_the_rows_band_without_a_verdict_and_the_score_is_never_one(self):
        base = self.row()
        self.assertEqual(self.state(base, self.row(routed_pct=88.0, score=79.0)), ("same", None))          # at the band's edge
        self.assertEqual(self.state(base, self.row(routed_pct=92.0, score=81.0)), ("same", None))
        self.assertEqual(self.state(base, self.row(routed_pct=87.9)), ("below", "routed_pct"))
        fell = floor.compare_row("x.route", base, self.row(routed_pct=89.0, score=78.9))                    # the three hold, the score fell
        self.assertEqual((fell["state"], fell["by"], fell["score"], fell["worse"], fell["better"]), ("same", None, "fell", [], []))
        self.assertIn("NAMED, no verdict: the score fell (score 80.0 -> 78.9 (band 1.0))", fell["why"])
        rose = floor.compare_row("x.route", base, self.row(score=81.1))
        self.assertEqual((rose["state"], rose["score"]), ("same", "rose"))
        self.assertEqual(floor.compare_row("x.route", base, self.row())["score"], None)
        unmeasured = self.row(band={"routed_pct": 0.0, "score": 0.0, "measured": False})                    # no repeat: no band
        verdict = floor.compare_row("x.route", unmeasured, self.row(routed_pct=89.99))
        self.assertEqual((verdict["state"], verdict["by"], verdict["band"]["measured"]), ("below", "routed_pct", False))

    def test_a_result_at_all_comes_first(self):
        base, none = self.row(), self.row(result=False, why="no board (exit code 5)", score=None, routed_pct=None, drc_errors=None,
                                           hard_breaks=None)
        invalid = self.row(result=False, why="invalid: a fixed part moved", score=0.0)
        self.assertEqual(self.state(base, none), ("below", "result"))
        self.assertEqual(self.state(base, invalid), ("below", "result"))                      # an invalid board is no result
        self.assertEqual(self.state(none, base), ("above", "result"))                         # v1.0.0 refused, v2 gives a board
        self.assertEqual(self.state(none, none), ("same", "result"))
        self.assertEqual(self.state(none, invalid), ("same", "result"))

    def test_what_cannot_be_compared_is_its_own_state_never_a_pass(self):
        base = self.row()
        self.assertEqual(self.state(None, base), ("not_compared", None))                      # no floor for the row yet
        self.assertEqual(self.state(base, None), ("not_compared", None))                      # the run did not run it
        self.assertEqual(self.state(base, self.row(hard_breaks=None)), ("not_compared", "hard_breaks"))   # no check.json now
        unchecked = self.row(hard_breaks=None)                                                # no check.json on either side:
        self.assertEqual(self.state(unchecked, self.row(hard_breaks=None, routed_pct=95.0)), ("above", "routed_pct"))


class ARowAtKiCadsCutOffList(unittest.TestCase):
    """Task K-036 (night 3, 2026-12-10): KiCad's report lists at most 499 open connections and the frozen score counts
    routed % against that list - video_4layer.place read 0.0 on both sides with 1011 open connections on one board
    and 661 on the other. Where the list is full on either side, count 3 is made on KiCad's own count of the open
    connections of the two boards (`cap.open_true`): fewer = better, more = worse."""

    def row(self, open_true=None, full=True, **numbers):
        entry = {"routed_pct": 0.0, "placed_pct": 100.0, "unconnected": 499, "drc_errors": 0, "hard_breaks": 0, "score": 25.9,
                 "time_s": 7100.0, "result": True, "why": None, "connections_total": 499,
                 "band": {"routed_pct": 0.0, "score": 0.0, "measured": True}}
        if full:
            entry["cap"] = {"unconnected_full": True, "open_true": open_true, "errors_at_cap": []}
        entry.update(numbers)
        return entry

    def test_the_night_s_row_350_connections_gained_read_above_and_350_lost_read_below(self):
        off, on = self.row(1011), self.row(661, score=26.8)
        verdict = floor.compare_row("video_4layer.place", off, on)
        self.assertEqual((verdict["state"], verdict["by"], verdict["worse"], verdict["better"]), ("above", "routed_pct", [], ["routed_pct"]))
        self.assertIn("open connections 1011 -> 661 (KiCad's own count; its list is full at 499 on the floor and the run", verdict["why"])
        self.assertEqual(verdict["open_connections"], {"floor": 1011, "run": 661, "list_full_on": ["floor", "run"], "band": 0.0})
        self.assertEqual((verdict["floor"]["open_true"], verdict["run"]["open_true"], verdict["run"]["routed_pct"]), (1011, 661, 0.0))
        lost = floor.compare_row("video_4layer.place", on, off)
        self.assertEqual((lost["state"], lost["by"], lost["worse"]), ("below", "routed_pct", ["routed_pct"]))
        same = floor.compare_row("video_4layer.place", off, self.row(1011))
        self.assertEqual((same["state"], same["by"]), ("same", None))
        self.assertIn("open connections 1011 -> 1011 inside the row's band (KiCad's own count", same["why"])

    def test_one_side_below_the_cap_is_counted_by_its_list_and_the_two_are_compared(self):
        # the run brings the board below 499: its list is whole and IS the count; the floor's is KiCad's own count
        run = self.row(full=False, unconnected=300, routed_pct=39.88, score=40.0)
        verdict = floor.compare_row("video_4layer.route", self.row(1019), run)
        self.assertEqual((verdict["state"], verdict["better"]), ("above", ["routed_pct"]))
        self.assertIn("open connections 1019 -> 300 (KiCad's own count; its list is full at 499 on the floor,", verdict["why"])
        self.assertEqual(verdict["open_connections"]["list_full_on"], ["floor"])
        self.assertNotIn("open_true", verdict["run"])
        fell = floor.compare_row("video_4layer.route", run, self.row(1019))        # the other way round: below
        self.assertEqual((fell["state"], fell["worse"]), ("below", ["routed_pct"]))

    def test_it_is_one_of_the_three_a_gain_there_buys_back_no_loss_and_a_loss_is_bought_back_by_none(self):
        base = self.row(1011)
        worse = floor.compare_row("x.route", base, self.row(661, drc_errors=2))
        self.assertEqual((worse["state"], worse["by"], worse["worse"], worse["better"]), ("below", "drc_errors", ["drc_errors"], ["routed_pct"]))
        self.assertIn("not bought back by open connections 1011 -> 661", worse["why"])
        both = floor.compare_row("x.route", self.row(1011, hard_breaks=1), self.row(1300, hard_breaks=0))
        self.assertEqual((both["state"], both["worse"], both["better"]), ("below", ["routed_pct"], ["hard_breaks"]))

    def test_the_band_of_the_count_is_the_rows_own_and_a_missing_count_is_never_a_pass(self):
        banded = self.row(1011, band={"routed_pct": 0.0, "score": 0.0, "measured": True, "open_connections": 12.0})
        self.assertEqual(floor.compare_row("x.route", banded, self.row(1023))["state"], "same")
        self.assertEqual(floor.compare_row("x.route", banded, self.row(999))["state"], "same")
        self.assertEqual(floor.compare_row("x.route", banded, self.row(1024))["state"], "below")
        self.assertIn("band 12", floor.compare_row("x.route", banded, self.row(998))["why"])
        # the list is full and KiCad's own count was not made (an old run, a cut one): not compared - never `same`
        missing = floor.compare_row("x.route", self.row(1011), self.row(None))
        self.assertEqual((missing["state"], missing["by"]), ("not_compared", "routed_pct"))
        self.assertIn("its own count of them is missing", missing["why"])
        # a row.json without cap facts (a run made before the runner wrote them) is read as its list says
        self.assertEqual(floor.open_connections(self.row(full=False)), {"open": 499, "full": False})
        bare = floor.compare_row("x.route", self.row(full=False), self.row(full=False, score=26.0))
        self.assertEqual((bare["state"], "open_connections" in bare), ("same", False))

    def test_a_row_below_the_cap_is_compared_as_ever(self):
        was = {"routed_pct": 90.0, "placed_pct": 100.0, "unconnected": 10, "drc_errors": 0, "hard_breaks": 0, "score": 80.0,
               "time_s": 100.0, "result": True, "why": None, "band": {"routed_pct": 2.0, "score": 1.0, "measured": True}}
        verdict = floor.compare_row("x.route", was, dict(was, routed_pct=87.9, unconnected=12))
        self.assertEqual((verdict["state"], verdict["by"]), ("below", "routed_pct"))
        self.assertIn("routed_pct 90.0 -> 87.9 (band 2.0)", verdict["why"])
        self.assertNotIn("open_connections", verdict)
        self.assertNotIn("open_true", verdict["floor"])
        self.assertEqual(floor.open_connections(was), {"open": 10, "full": False})

    def test_the_floor_measures_the_band_of_the_count_on_a_row_at_the_cap(self):
        with Box() as box:
            capped = {"routed_pct": 0.0, "unconnected": 499, "connections_total": 499, "score": 25.9}
            box.run("floor_a", {"a.route": dict(capped), "b.route": {}})
            box.run("again", {"a.route": dict(capped), "b.route": {}})
            for run_id, counted in (("floor_a", 1011), ("again", 1019)):
                path = floor.RUNS / run_id / "a.route" / "row.json"
                record = floor.read_json(path)
                record["cap"] = {"unconnected_full": True, "open_true": counted, "errors_at_cap": []}
                floor.write_json(path, record)
            code, said = quiet(floor.make, ["floor_a"], ["again"], "v1.0.0", "")
            self.assertEqual(code, 0, said)
            rows = floor.read_json(floor.FLOOR)["rows"]
            self.assertEqual((rows["a.route"]["band"]["open_connections"], rows["a.route"]["band"]["open_connections_seen"]),
                             (8.0, [1011, 1019]))
            self.assertEqual(rows["a.route"]["cap"]["open_true"], 1011)
            self.assertNotIn("open_connections", rows["b.route"]["band"])              # a row below the cap: as it was


class PlacedIsTheFourthCountOfAPlaceRow(unittest.TestCase):
    """D-067 (2026-12-08): on a PLACE row a part left unplaced where the floor's board has it placed is below the floor -
    placed % is counted for itself like the three, without a band; a route row is not touched by it. The plant is
    the night's own: video_4layer.place with 167 of 177 parts placed (94.35 %) where v1.0.0 places all, the three equal."""

    def row(self, **numbers):
        entry = {"routed_pct": 0.0, "placed_pct": 100.0, "unconnected": 499, "drc_errors": 0, "hard_breaks": 0, "score": 25.926,
                 "time_s": 7135.7, "result": True, "why": None, "band": {"routed_pct": 0.0, "score": 0.0, "measured": False}}
        entry.update(numbers)
        return entry

    def test_a_part_left_unplaced_where_the_floor_has_it_placed_is_below(self):
        verdict = floor.compare_row("video_4layer.place", self.row(), self.row(placed_pct=94.35, score=22.44))
        self.assertEqual((verdict["state"], verdict["by"], verdict["worse"], verdict["better"], verdict["score"]),
                         ("below", "placed_pct", ["placed_pct"], [], "fell"))
        self.assertIn("placed_pct 100.0 -> 94.35", verdict["why"])
        self.assertNotIn("band", verdict["why"].split("NAMED")[0])                              # a count without a band
        # ONE part of 177 is enough, and a measured band of the row's routed % and score gives it no room
        banded = self.row(band={"routed_pct": 5.0, "score": 9.0, "measured": True})
        self.assertEqual(floor.compare_row("x.place", banded, self.row(placed_pct=99.44))["worse"], ["placed_pct"])
        # a floor that itself leaves parts unplaced (h743_fc.place: 96.13 %) is the measure, not 100 %
        partly = self.row(placed_pct=96.13)
        self.assertEqual(floor.compare_row("x.place", partly, self.row(placed_pct=96.13))["state"], "same")
        self.assertEqual(floor.compare_row("x.place", partly, self.row(placed_pct=96.12))["state"], "below")

    def test_it_is_counted_for_itself_no_gain_buys_it_back_and_more_parts_placed_is_a_gain(self):
        base = self.row(drc_errors=3, hard_breaks=1, routed_pct=40.0)
        bought = floor.compare_row("x.place", base, self.row(drc_errors=0, hard_breaks=0, routed_pct=90.0, placed_pct=99.0, score=80.0))
        self.assertEqual((bought["state"], bought["by"], bought["worse"], bought["better"]),
                         ("below", "placed_pct", ["placed_pct"], ["hard_breaks", "drc_errors", "routed_pct"]))
        self.assertIn("not bought back by hard_breaks 1 -> 0", bought["why"])
        none = self.row(placed_pct=0.0)                                                          # corne_cherry.place on the floor
        more = floor.compare_row("x.place", none, self.row(placed_pct=62.5))
        self.assertEqual((more["state"], more["by"], more["better"]), ("above", "placed_pct", ["placed_pct"]))
        costly = floor.compare_row("x.place", none, self.row(placed_pct=100.0, drc_errors=2))     # ... and buys nothing back itself
        self.assertEqual((costly["state"], costly["by"], costly["worse"], costly["better"]), ("below", "drc_errors", ["drc_errors"], ["placed_pct"]))
        self.assertEqual(floor.compare_row("x.place", self.row(), self.row())["why"],
                         "hard rules and DRC errors the same, routed % inside the row's band, placed % the same")
        # the order of `worse` is the order of the counts: hard rules, DRC errors, routed %, placed %
        every = floor.compare_row("x.place", base, self.row(drc_errors=4, hard_breaks=2, routed_pct=10.0, placed_pct=50.0))
        self.assertEqual((every["by"], every["worse"]), ("hard_breaks", ["hard_breaks", "drc_errors", "routed_pct", "placed_pct"]))

    def test_a_route_row_is_not_touched(self):
        for placed in (94.35, 0.0, None):
            verdict = floor.compare_row("video_4layer.route", self.row(), self.row(placed_pct=placed))
            self.assertEqual((verdict["state"], verdict["by"], verdict["worse"], verdict["better"]), ("same", None, [], []), placed)
            self.assertEqual(verdict["why"], "hard rules and DRC errors the same, routed % inside the row's band")
        self.assertEqual(floor.compare_row("x.route", self.row(placed_pct=50.0), self.row())["state"], "same")

    def test_the_manifests_stage_decides_and_the_rows_id_only_where_they_say_nothing(self):
        fell = self.row(placed_pct=94.35)
        self.assertEqual(floor.compare_row("odd_row", self.row(), fell, stage="place")["state"], "below")
        self.assertEqual(floor.compare_row("odd.place", self.row(), fell, stage="route")["state"], "same")
        self.assertEqual(floor.compare_row("odd_row", self.row(), fell)["state"], "same")       # no stage, no `.place`: not counted
        self.assertEqual((floor.stage_of("a.place"), floor.stage_of("a.route"), floor.stage_of("a.b.place")), ("place", "route", "place"))
        self.assertEqual(floor.stage_of("odd_row", {"odd_row": "place"}), "place")
        with Box():
            floor.write_json(floor.MANIFESTS[1], {"rows": [{"id": "b.place"}, {"id": "odd_row", "stage": "place"}, {"id": "c.route", "stage": "route"}]})
            self.assertEqual(floor.stages(), {"odd_row": "place", "c.route": "route"})

    def test_a_placed_figure_missing_on_one_side_of_a_place_row_is_not_compared_never_a_pass(self):
        self.assertEqual(floor.compare_row("x.place", self.row(), self.row(placed_pct=None))["state"], "not_compared")
        missing = floor.compare_row("x.place", self.row(placed_pct=None), self.row())
        self.assertEqual((missing["state"], missing["by"]), ("not_compared", "placed_pct"))
        self.assertIn("placed_pct is None on the floor and 100.0 in the run", missing["why"])
        both = floor.compare_row("x.place", self.row(placed_pct=None), self.row(placed_pct=None, routed_pct=5.0))
        self.assertEqual((both["state"], both["by"]), ("above", "routed_pct"))                   # neither side has it: the three decide

    def test_a_run_with_such_a_row_is_below_the_floor_and_its_line_in_the_history_says_so(self):
        with Box() as box:
            floor.write_json(floor.MANIFESTS[0], {"rows": [{"id": row_id, "stage": row_id.rsplit(".", 1)[-1]} for row_id in ROWS[:3]]})
            floor.write_json(floor.MANIFESTS[1], {"rows": [{"id": row_id, "stage": row_id.rsplit(".", 1)[-1]} for row_id in ROWS[3:]]})
            box.run("floor_a", {row_id: {} for row_id in ROWS})
            quiet(floor.make, ["floor_a"], [], "v1.0.0", "")
            numbers = {row_id: {} for row_id in ROWS}
            numbers["a.place"] = {"placed_pct": 94.35, "score": 70.0}                            # ten parts of 177 without a place
            numbers["a.route"] = {"placed_pct": 94.35}                                           # a route row: not counted
            numbers["b.place"] = {"placed_pct": 100.0}
            box.run("n1", numbers)
            code, text = quiet(floor.compare, "n1")
            document = json.loads(text)
            self.assertEqual((code, document["verdict"], document["below_floor"], document["above"], document["same"]),
                             (1, "BELOW THE FLOOR", ["a.place"], [], 4))
            entry = next(entry for entry in document["rows"] if entry["row"] == "a.place")
            self.assertEqual((entry["state"], entry["by"], entry["worse"], entry["floor"]["placed_pct"], entry["run"]["placed_pct"]),
                             ("below", "placed_pct", ["placed_pct"], 100.0, 94.35))
            line = json.loads(floor.HISTORY.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual((line["below_floor"], line["rows"]["a.place"]["placed_pct"], line["verdict"]), (["a.place"], 94.35, "BELOW THE FLOOR"))


class ARun(unittest.TestCase):
    def test_a_run_is_compared_row_by_row_and_one_line_goes_to_the_history(self):
        with Box() as box:
            box.run("floor_a", {"a.route": {}, "a.place": {}, "b.route": None})
            quiet(floor.make, ["floor_a"], [], "v1.0.0", "")
            box.run("q1", {"a.route": {"routed_pct": 95.0, "score": 84.0}, "b.route": {"score": 40.0, "routed_pct": 50.0}}, try_id="V2-AREA")
            code, text = quiet(floor.compare, "q1", "the quick set with V2-AREA")
            self.assertEqual(code, 0, text)
            document = json.loads(text)                                                        # ONE JSON document
            self.assertEqual((document["verdict"], document["set"], document["try"]), ("AT OR ABOVE THE FLOOR", "quick", "V2-AREA"))
            self.assertEqual((document["above"], document["below_floor"], document["not_compared"]), (["a.route", "b.route"], [], []))
            self.assertEqual(document["score_fell"], [])
            self.assertEqual(floor.read_json(floor.RUNS / "q1" / "floor_compare.json"), document)
            line = json.loads(floor.HISTORY.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual((line["label"], line["set"], line["engine"], line["below_floor"]),
                             ("the quick set with V2-AREA", "quick", "e1xxxxxxxxxx", []))
            self.assertEqual(set(line["rows"]["a.route"]) - {"result"}, set(floor.NUMBERS))    # swarm/FILES.md's form
            self.assertEqual(line["rows"]["a.route"]["routed_pct"], 95.0)

    def test_a_row_below_its_floor_is_named_and_the_exit_code_says_so(self):
        with Box() as box:
            box.run("floor_a", {row_id: {} for row_id in ROWS})
            quiet(floor.make, ["floor_a"], [], "v1.0.0", "")
            numbers = {row_id: {} for row_id in ROWS}
            numbers["b.place"] = {"drc_errors": 1, "routed_pct": 100.0}
            numbers["c.route"] = None
            box.run("m1", numbers)
            code, text = quiet(floor.compare, "m1")
            document = json.loads(text)
            self.assertEqual(code, 1)
            self.assertEqual((document["verdict"], document["set"], document["below_floor"]), ("BELOW THE FLOOR", "full", ["b.place", "c.route"]))
            reasons = {entry["row"]: entry["why"] for entry in document["rows"]}
            self.assertIn("drc_errors 0 -> 1", reasons["b.place"])
            self.assertIn("no valid result where v1.0.0 has one", reasons["c.route"])
            self.assertEqual(json.loads(floor.HISTORY.read_text(encoding="utf-8").splitlines()[-1])["below_floor"], ["b.place", "c.route"])

    def test_a_score_that_falls_while_the_three_hold_is_named_and_is_no_verdict(self):
        with Box() as box:
            box.run("floor_a", {"a.route": {}, "a.place": {}})
            quiet(floor.make, ["floor_a"], [], "v1.0.0", "")
            numbers = floor.read_json(floor.FLOOR)["rows"]["a.route"]
            box.run("s1", {"a.route": {"score": numbers["score"] - 3.0}, "a.place": {}})
            code, text = quiet(floor.compare, "s1")
            document = json.loads(text)
            self.assertEqual((code, document["verdict"], document["below_floor"], document["score_fell"]), (0, "AT OR ABOVE THE FLOOR", [], ["a.route"]))
            entry = next(entry for entry in document["rows"] if entry["row"] == "a.route")
            self.assertEqual((entry["state"], entry["score"]), ("same", "fell"))
            self.assertEqual(json.loads(floor.HISTORY.read_text(encoding="utf-8").splitlines()[-1])["score_fell"], ["a.route"])
            box.run("s2", {"a.route": {"drc_errors": numbers["drc_errors"] + 1, "routed_pct": 100.0, "score": 99.0}, "a.place": {}})
            code, text = quiet(floor.compare, "s2")                                              # one of the three worse: below,
            self.assertEqual((code, json.loads(text)["below_floor"]), (1, ["a.route"]))          # whatever the others gained

    def test_what_makes_a_comparison_unfair_is_said_and_no_pass_is_given(self):
        with Box() as box:
            box.run("floor_a", {"a.route": {}, "a.place": {}})
            quiet(floor.make, ["floor_a"], [], "v1.0.0", "")
            box.run("p1", {"a.route": {}, "b.place": {}}, jobs=3)                              # another --jobs, a row without a floor
            code, text = quiet(floor.compare, "p1", "", False)
            document = json.loads(text)
            self.assertEqual((code, document["verdict"], document["set"]), (2, "NOT SAID", "part"))
            self.assertEqual(document["not_compared"], ["b.place"])
            self.assertTrue(any("--jobs 3 is not the floor's 4" in text for text in document["cautions"]))
            self.assertFalse(floor.HISTORY.exists())                                           # --no-history
            box.run("p2", {"a.route": {}}, judge="j7")
            code, text = quiet(floor.compare, "p2", "", False)
            self.assertEqual(code, 2)
            self.assertIn("one judge for both sides", text)
            self.assertIn("rejudge p2 --engine", json.loads(text)["cautions"][0])
            box.run("p3", {"a.route": {}}, knowledge="k9")                                      # the judge reads the knowledge base
            self.assertEqual(quiet(floor.compare, "p3", "", False)[0], 2)
            self.assertEqual(quiet(floor.compare, "no_such_run", "", False)[0], 2)


class OneJudgeForBothSides(unittest.TestCase):
    """A run is judged by the checker of the engine it executes and scored by the tree's bench/score.py. The floor
    was judged by v1.0.0's checker and by the score.py of its night. A verdict needs the same on both sides."""

    def test_a_run_judged_by_its_own_checker_is_compared_after_it_was_judged_again_by_the_floors(self):
        with Box() as box:
            box.run("floor_a", {"a.route": {}, "a.place": {}})
            quiet(floor.make, ["floor_a"], [], "v1.0.0", "")
            box.run("c1", {"a.route": {"drc_errors": 0}, "a.place": {}}, engine="e5", judge="j5", try_id="V2-OUTLINE-FP")
            code, text = quiet(floor.compare, "c1", "", False)
            self.assertEqual((code, json.loads(text)["verdict"]), (2, "NOT SAID"))              # its own judge: no verdict
            # the same boards judged again by v1.0.0's judge: one more DRC error than the candidate's judge saw
            box.run("c1.rejudged", {"a.route": {"drc_errors": 1}, "a.place": {}}, engine="e1", judge="j1", rejudged_from="c1")
            code, text = quiet(floor.compare, "c1.rejudged", "", False)
            document = json.loads(text)
            self.assertEqual((code, document["verdict"], document["below_floor"]), (1, "BELOW THE FLOOR", ["a.route"]))
            self.assertEqual(document["cautions"], [])
            self.assertEqual((document["engine"], document["judge"], document["rejudged_from"], document["try"]),
                             ("e5xxxxxxxxxx", "j1xxxxxxxxxx", "c1", "V2-OUTLINE-FP"))            # the engine that made the boards
            self.assertEqual(quiet(floor.make, ["c1.rejudged"], [], "v1.0.0", "")[0], 2)         # never a floor itself

    def test_a_run_names_its_scorer_or_the_command_does_for_the_runs_of_the_first_night(self):
        with Box() as box:
            box.run("floor_a", {"a.route": {}}, scorer="")                                      # made before K-007
            code, text = quiet(floor.make, ["floor_a"], [], "v1.0.0", "")
            self.assertEqual(code, 2)
            self.assertIn("--scorer", text)
            self.assertFalse(floor.FLOOR.exists())
            self.assertEqual(quiet(floor.make, ["floor_a"], [], "v1.0.0", "", "s0")[0], 0)
            self.assertEqual(floor.read_json(floor.FLOOR)["scorer_of"], {"floor_a": "s0"})
            box.run("floor_b", {"a.place": {}}, scorer="s1")                                    # a run that names its own
            self.assertEqual(quiet(floor.make, ["floor_b"], [], "v1.0.0", "", "s0")[0], 0)      # is never overruled
            self.assertEqual(floor.read_json(floor.FLOOR)["scorer_of"], {"floor_a": "s0", "floor_b": "s1"})
            box.run("old", {"a.route": {}}, scorer="")
            self.assertEqual(json.loads(quiet(floor.compare, "old", "", False)[1])["not_compared"], ["a.route"])
            self.assertEqual(quiet(floor.compare, "old", "", False, "s0")[0], 0)

    def test_another_scorer_is_compared_only_after_the_proof_that_it_gives_the_floors_rows_the_same_numbers(self):
        with Box() as box:
            box.run("floor_a", {"a.route": {}, "a.place": {"score": 70.0}}, scorer="s0")
            box.run("floor_b", {"b.route": {}}, scorer="s1")                                    # the second night: the new scorer
            quiet(floor.make, ["floor_a", "floor_b"], [], "v1.0.0", "")
            box.run("q1", {"a.route": {}, "b.route": {}}, scorer="s1")
            code, text = quiet(floor.compare, "q1", "", False)
            document = json.loads(text)
            self.assertEqual((code, document["verdict"], document["not_compared"]), (2, "NOT SAID", ["a.route"]))
            self.assertEqual([entry["by"] for entry in document["rows"]], ["scorer", None])     # b.route: one scorer on both sides
            # a proof by another judge, or with one number moved, is no proof
            box.run("floor_a.rejudged", {"a.route": {}, "a.place": {"score": 70.0}}, scorer="s1", judge="j9", rejudged_from="floor_a")
            self.assertEqual(quiet(floor.same_scorer, "floor_a.rejudged")[0], 2)
            box.run("floor_a.rejudged", {"a.route": {}, "a.place": {"score": 70.001}}, scorer="s1", rejudged_from="floor_a")
            code, text = quiet(floor.same_scorer, "floor_a.rejudged")
            self.assertEqual(code, 1)
            self.assertIn("a.place: score 70.0 -> 70.001", text)
            self.assertEqual(floor.read_json(floor.FLOOR)["scorers_equal"], [])
            self.assertEqual(quiet(floor.same_scorer, "q1")[0], 2)                              # not a run judged again
            # every number the same: the two are written down as equal, and the run is compared
            box.run("floor_a.rejudged", {"a.route": {}, "a.place": {"score": 70.0}}, scorer="s1", rejudged_from="floor_a")
            code, text = quiet(floor.same_scorer, "floor_a.rejudged")
            self.assertEqual(code, 0, text)
            equal = floor.read_json(floor.FLOOR)["scorers_equal"]
            self.assertEqual([(entry["scorers"], entry["proved_by"], entry["rows"]) for entry in equal],
                             [(["s0", "s1"], "floor_a.rejudged", 2)])
            self.assertEqual(quiet(floor.same_scorer, "floor_a.rejudged")[0], 0)                # said twice, written once
            self.assertEqual(len(floor.read_json(floor.FLOOR)["scorers_equal"]), 1)
            code, text = quiet(floor.compare, "q1", "", False)
            self.assertEqual((code, json.loads(text)["verdict"]), (0, "AT OR ABOVE THE FLOOR"))
            box.run("q2", {"a.route": {}}, scorer="s2")                                         # a third scorer: not proven
            self.assertEqual(quiet(floor.compare, "q2", "", False)[0], 2)
            self.assertTrue(floor.scorers_equal({"scorers_equal": [{"scorers": ["a", "b"]}, {"scorers": ["c", "b"]}]}, "a", "c"))
            self.assertFalse(floor.scorers_equal({"scorers_equal": [{"scorers": ["a", "b"]}]}, "a", "c"))

    def test_a_repeat_judged_by_another_scorer_gives_no_band(self):
        with Box() as box:
            box.run("floor_a", {"a.route": {}}, scorer="s0")
            box.run("again", {"a.route": {"score": 79.0}}, scorer="s1")
            code, text = quiet(floor.make, ["floor_a"], ["again"], "v1.0.0", "")
            self.assertEqual(code, 2)
            self.assertIn("scorer", text)

    def test_without_a_floor_nothing_is_compared(self):
        with Box() as box:
            box.run("q1", {"a.route": {}})
            code, text = quiet(floor.compare, "q1")
            self.assertEqual(code, 2)
            self.assertFalse(json.loads(text)["ok"])


if __name__ == "__main__":
    unittest.main()
