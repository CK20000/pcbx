"""
B-310 - pcbx.route.backends._best.best(): the external backends tried one after the other inside ONE time limit,
the adopted board with the fewest open connections handed back.

  * the fewest open connections win; ties: fewer items taken off at the gate, then fewer vias, then the earlier
    backend; a result that leaves no net open ends the search;
  * a board that no backend improves comes back byte for byte;
  * the time is shared out as the order file says, a backend whose least time is not left is not started, one
    that is made for fewer copper layers neither;
  * CASE-046: each backend runs in a process of its own; one that hangs is ended when its share is over, the
    others still get their turn, and the whole call keeps its limit;
  * a backend that raises or is not installed costs nothing but its line in `tried`;
  * the order of the backends is data (`_order.json`), every name in it is a backend that exists.

The backends of these tests are stand-ins (pcbx/tests/fixtures/b/fake_backend.py: no router, no KiCad) on the
synthetic two-layer board with its 9 open connections. The class RealRouters runs the real ones on
public_devobordo.route and synth_g4_6layer.route (numbers in the test's text); PCBX_QUICK=1 skips it and the tests
that start processes.
"""
import contextlib
import hashlib
import json
import os
import shutil
import time
import unittest
import uuid
from pathlib import Path

from pcbx import kicad
from pcbx.board import Board
from pcbx.route import backends
from pcbx.route.backends import _best, _common
from pcbx.tests.fixtures.b import fake_backend

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "bench" / "boards"
SYNTH = BENCH / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb"       # 9 open connections, 4 nets
TMP = ROOT / "tmp" / "builder-b" / "tests"
QUICK = os.environ.get("PCBX_QUICK") == "1"
FAKE = "pcbx.tests.fixtures.b.fake_backend"


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@contextlib.contextmanager
def the_switch_off():
    """L-702 (`_adopt.SWITCH`) OFF for a piece of a test, WHATEVER THE TREE HAS KEPT (B-378).
    Taking an id out of PCBX_TRY alone leaves a KEPT id on, and L-702 stands in `kept` of knowledge/improvements.yaml
    since 2026-12-06 14:43: the tests that said 'off' that way saw the switch on.
    So: PCBX_TRY without it, AND pcbx.improve reads a scratch copy of the improvements file in force whose `kept`
    does not name it (PCBX_IMPROVEMENTS_FILE, the module's own door for tests; a child process inherits it). Both
    are as they were afterwards. As pcbx/tests/test_route_exact_mask.py does it for L-726 (B-360)."""
    import yaml
    from pcbx import improve
    from pcbx.route.backends import _adopt
    switch = _adopt.SWITCH
    had_try, had_file = os.environ.get(improve.ENV_TRY), os.environ.get(improve.ENV_FILE)
    source = Path(had_file) if had_file else improve.FILE
    raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
    raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != switch]
    scratch = TMP / f"improvements_without_the_switch_{uuid.uuid4().hex[:8]}.yaml"
    scratch.parent.mkdir(parents=True, exist_ok=True)
    scratch.write_text(yaml.safe_dump(raw), encoding="utf-8")
    still = [name.strip() for name in (had_try or "").split(",") if name.strip() and name.strip() != switch]
    os.environ[improve.ENV_FILE] = str(scratch)
    if still:
        os.environ[improve.ENV_TRY] = ",".join(still)
    else:
        os.environ.pop(improve.ENV_TRY, None)
    try:
        yield
    finally:
        for name, value in ((improve.ENV_TRY, had_try), (improve.ENV_FILE, had_file)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        try:
            scratch.unlink()
        except OSError:
            pass


def direct(job, limit_s, work):
    """The stand-in backend called in this process (what `_in_process` does through a process of its own)."""
    os.environ["PCBX_BACKEND_NAME"] = job["name"]
    try:
        return fake_backend.run(job["board_path"], job["out_path"], job["nets"], job["protected"], job["rules"],
                                job["layer_plan"], job["time_limit_s"], job["log_path"])
    finally:
        os.environ.pop("PCBX_BACKEND_NAME", None)


def entry(name, **more):
    return dict({"name": name, "module": FAKE, "min_time_s": 1}, **more)


class Case(unittest.TestCase):
    def setUp(self):
        self.work = TMP / f"best_{uuid.uuid4().hex[:8]}"
        (self.work / "in").mkdir(parents=True)
        self.board = self.work / "in" / SYNTH.name
        shutil.copyfile(SYNTH, self.board)
        self.out = self.work / "out" / SYNTH.name
        self.log = self.work / "best.log"

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def call(self, parts, names=None, limit=300, runner=direct, **more):
        rules = {"backend_options": {"fake": parts}}
        names = [entry(name) for name in parts] if names is None else names
        before = sha(self.board)
        result = _best.best(self.board, self.out, None, [], rules, None, limit, self.log, names=names, runner=runner,
                            **more)
        self.assertEqual(sha(self.board), before, "the input board was written (HR-OUT-01)")
        return result

    def whys(self, result):
        return {row["backend"]: row["why"] for row in result["tried"]}


class Choice(Case):
    def test_the_fewest_open_connections_win(self):
        result = self.call({"a": {"close": 1}, "b": {"close": 3}, "c": {"close": 2}})
        self.assertTrue(result["ok"])
        self.assertEqual(result["backend"], "b")
        self.assertEqual(result["adoption"]["opens"], [9, 6])
        self.assertEqual(len(Board.load(self.out).tracks), 3, "out_path holds the winner's board")
        self.assertEqual(len(result["new_items"]["tracks"]), 3)
        self.assertEqual([(row["backend"], row["open_before"], row["open_after"]) for row in result["tried"]],
                         [("a", 9, 8), ("b", 9, 6), ("c", 9, 7)])
        self.assertEqual(self.whys(result), {"a": "lost to b: 8 open against 6", "b": "the winner",
                                             "c": "lost to b: 7 open against 6"})
        self.assertTrue(any("b was the best of 3 backend(s) tried: open 9 -> 6" in note for note in result["notes"]))
        lines = self.log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(sum(1 for line in lines if "open 9 -> " in line), 4, "one line per backend and the winner's")
        self.assertFalse((self.work / "out" / f"{SYNTH.stem}.best_work").exists(), "the scratch folder is removed")
        for name in "abc":                                   # each backend's own log beside the caller's
            self.assertTrue((self.work / f"best.{name}.log").is_file())

    def test_ties_go_to_fewer_items_taken_off_then_fewer_vias_then_the_earlier_backend(self):
        result = self.call({"a": {"close": 2, "stripped": 5}, "b": {"close": 2, "stripped": 1, "vias": 2},
                            "c": {"close": 2, "stripped": 1, "vias": 0}, "d": {"close": 2, "stripped": 1, "vias": 0}})
        self.assertEqual(result["backend"], "c")
        self.assertEqual(self.whys(result), {
            "a": "lost to b: as many open, 5 item(s) taken off at the gate against 1",
            "b": "lost to c: as many open and taken off, 2 via(s) against 0",
            "c": "the winner",
            "d": "lost to c: the same result, and c comes first in the order"})

    def test_the_last_line_of_every_backend_in_the_log_says_how_it_ended(self):
        """CHECKER-B's verification of B-310 (2026-12-01): a backend that led and was then beaten by a LATER one kept
        'best so far' as its last word in the log - why it lost stood only in tried[].why. Here `a` leads and is
        overtaken by `b`, `b` loses a tie of 7 open against 7 to `c` on the items taken off at the gate, `d` loses
        on its own line."""
        result = self.call({"a": {"close": 1}, "b": {"close": 2, "stripped": 5}, "c": {"close": 2, "stripped": 1},
                            "d": {"close": 1}})
        self.assertEqual(result["backend"], "c")
        last = {}
        for line in self.log.read_text(encoding="utf-8").splitlines():
            text = line.split("+", 1)[1].split("s  ", 1)[1]
            last[text.split(":", 1)[0]] = text
        whys = self.whys(result)
        self.assertEqual((whys["a"], whys["b"], whys["d"]),
                         ("lost to b: 8 open against 7",
                          "lost to c: as many open, 5 item(s) taken off at the gate against 1",
                          "lost to c: 8 open against 7"))
        for name in "abd":
            self.assertTrue(last[name].startswith(f"{name}: ") and last[name].endswith(whys[name]), last[name])
            self.assertNotIn("best so far", last[name])
        self.assertTrue(last["winner"].startswith("winner: c, open 9 -> 7"), last["winner"])

    def test_a_result_without_an_open_net_ends_the_search(self):
        result = self.call({"a": {"close": 2}, "b": {"close": 9}, "c": {"close": 9}})
        self.assertEqual((result["backend"], result["failed_nets"]), ("b", []))
        self.assertEqual(self.whys(result)["c"], "not started: b left no net open")
        self.assertEqual(result["tried"][2]["time_limit_s"], 0.0)

    def test_a_board_that_nobody_improves_comes_back_byte_for_byte(self):
        result = self.call({"a": {"close": 0}, "b": {"fail": "the router wrote no session file"}})
        self.assertTrue(result["ok"])
        self.assertIsNone(result["backend"])
        self.assertEqual(sha(self.out), sha(self.board))
        self.assertEqual(result["new_items"], {"tracks": [], "vias": []})
        self.assertEqual(result["failed_nets"], ["+9V", "GND", "MID", "Net-(D1-A)"])
        self.assertEqual(self.whys(result), {"a": "it closed no connection",
                                             "b": "no adopted board: the router wrote no session file"})
        self.assertTrue(any("returned as it was" in note for note in result["notes"]))

    def test_the_input_is_never_the_output(self):
        with self.assertRaises(_common.BackendError):
            _best.best(self.board, self.board, None, [], None, None, 60, None, names=[entry("a")], runner=direct)


class Time(Case):
    def test_the_time_is_shared_out_as_the_order_says(self):
        names = [entry("a", share=0.5), entry("b", share=0.5), entry("c")]
        result = self.call({"a": {"close": 1}, "b": {"close": 1}, "c": {"close": 1}}, names=names, limit=100)
        given = [row["time_limit_s"] for row in result["tried"]]
        # 97 s to share (3 s kept back): half of it, half of the rest that is still nearly all, then everything;
        # run() gets its share less 8 s for the start of its process
        self.assertAlmostEqual(given[0], 0.5 * 97 - 8, delta=1.0)
        self.assertAlmostEqual(given[1], 0.5 * 97 - 8, delta=1.5)
        self.assertAlmostEqual(given[2], 97 - 8, delta=2.0)

    def test_a_backend_whose_least_time_is_not_left_is_not_started(self):
        names = [entry("slow", min_time_s=500), entry("b")]
        result = self.call({"slow": {"close": 5}, "b": {"close": 1}}, names=names, limit=100)
        self.assertEqual(result["backend"], "b")
        self.assertIn("not started: 97 s of the limit left, it needs at least 500 s", self.whys(result)["slow"])

    def test_a_backend_for_fewer_layers_and_one_that_does_not_exist_are_not_started(self):
        names = [entry("planar", max_copper_layers=1), "no_such_router", entry("b")]
        result = self.call({"planar": {"close": 5}, "b": {"close": 1}}, names=names)
        self.assertEqual(result["backend"], "b")
        whys = self.whys(result)
        self.assertEqual(whys["planar"], "not started: made for boards of up to 1 copper layers, this one has 2")
        self.assertIn("not started:", whys["no_such_router"])
        self.assertIn("no_such_router", whys["no_such_router"])

    def test_a_backend_that_raises_costs_only_its_line(self):
        result = self.call({"a": {"raise": "boom"}, "b": {"close": 2}})
        self.assertEqual(result["backend"], "b")
        self.assertEqual(self.whys(result)["a"], "no adopted board: RuntimeError: boom")


class Order(unittest.TestCase):
    def test_the_package_hands_the_call_on(self):
        self.assertTrue(callable(backends.best))
        self.assertNotIn("best", backends.names(), "best is a call, not a backend")
        self.assertNotIn("_best", backends.names())

    def test_the_order_is_data_and_names_backends_that_exist(self):
        data = json.loads(_best.ORDER_FILE.read_text(encoding="utf-8"))
        self.assertTrue(data["source"], "the file says which measurement its order comes from")
        found = _best.order()
        self.assertGreaterEqual(len(found), 2)
        for item in found:
            self.assertIn(item["name"], backends.names())
            self.assertNotEqual(item["name"], "own", "pcbx's own router is not one of the external ones")
            self.assertGreater(item["min_time_s"], 0)
        self.assertEqual([item["name"] for item in _best.order(["fastroute", "freerouting"])], ["fastroute", "freerouting"])
        self.assertEqual(_best.order(["fastroute"])[0], next(item for item in found if item["name"] == "fastroute"))
        self.assertEqual(_best.order([{"name": "x", "module": "m"}, "unknown"]),
                         [{"name": "x", "module": "m"}, {"name": "unknown"}])


class OrderFromARun(unittest.TestCase):
    """The order file is made from the judge's scores of a benchmark run of the backends."""

    def setUp(self):
        self.run_dir = TMP / f"best_run_{uuid.uuid4().hex[:8]}"
        scores = {"slowbutgood": {"a.route": (90.0, 0, 40), "b.route": (70.0, 0, 30), "c.route": (10.0, 0, 5)},
                  "fast": {"a.route": (60.0, 0, 10), "b.route": (50.0, 2, 10)},
                  "equal": {"a.route": (90.0, 1, 40), "b.route": (70.0, 0, 30)}}
        for backend, rows in scores.items():
            for row, (routed, errors, vias) in rows.items():
                folder = self.run_dir / backend / row
                folder.mkdir(parents=True)
                (folder / "score.json").write_text(json.dumps({"routed_pct": routed, "drc_errors": errors, "vias": vias}),
                                                   encoding="utf-8")
        (self.run_dir / "_plans").mkdir()                                  # not a backend: its name starts with "_"

    def tearDown(self):
        shutil.rmtree(self.run_dir, ignore_errors=True)

    def test_backends_are_sorted_by_their_mean_routed_share_over_the_rows_they_all_have(self):
        current = {"what": "w", "fields": {}, "order": [{"name": "fast", "min_time_s": 45, "share": 0.3},
                                                         {"name": "slowbutgood", "min_time_s": 120, "max_copper_layers": 2}]}
        made = _best.order_from_run(self.run_dir, current)
        self.assertEqual(made["rows"], ["a.route", "b.route"], "c.route is not counted: only one backend has it")
        self.assertEqual([entry["name"] for entry in made["order"]], ["slowbutgood", "equal", "fast"])
        self.assertEqual(made["measured"][0], {"name": "slowbutgood", "mean_routed_pct": 80.0, "drc_errors": 0, "vias": 70})
        self.assertEqual(made["measured"][1]["drc_errors"], 1, "the same routed share: fewer DRC errors come first")
        by_name = {entry["name"]: entry for entry in made["order"]}
        self.assertEqual(by_name["slowbutgood"], {"name": "slowbutgood", "min_time_s": 120, "max_copper_layers": 2, "share": 0.5})
        self.assertEqual(by_name["equal"], {"name": "equal", "min_time_s": 60, "share": 0.5})
        self.assertEqual(by_name["fast"], {"name": "fast", "min_time_s": 45, "share": 1.0}, "the last one gets what is left")
        self.assertIn("slowbutgood 80.0 %", made["source"])
        self.assertIn(self.run_dir.as_posix(), made["source"])

    def test_a_folder_without_scores_is_refused(self):
        with self.assertRaises(ValueError):
            _best.order_from_run(self.run_dir / "_plans", {"order": []})

    def test_a_backend_that_moves_up_from_the_last_place_does_not_keep_all_the_time(self):
        """The second K-300 set (2026-12-01): fastroute went from fourth to third and kept the share 1.0 it had as
        the last one - the whole rest of the time, where a backend still follows it. 1.0 is the last PLACE."""
        current = {"what": "w", "fields": {}, "order": [{"name": "fast", "min_time_s": 45, "share": 0.3},
                                                         {"name": "equal", "min_time_s": 60, "share": 0.5},
                                                         {"name": "slowbutgood", "min_time_s": 120, "share": 1.0}]}
        made = _best.order_from_run(self.run_dir, current)
        self.assertEqual([(entry["name"], entry["share"]) for entry in made["order"]],
                         [("slowbutgood", 0.5), ("equal", 0.5), ("fast", 1.0)])
        # a share of its own stays while the backend is not the last one
        swapped = {"what": "w", "fields": {}, "order": [{"name": "equal", "share": 0.3}, {"name": "fast", "share": 1.0}]}
        self.assertEqual({entry["name"]: entry["share"] for entry in _best.order_from_run(self.run_dir, swapped)["order"]},
                         {"slowbutgood": 0.5, "equal": 0.3, "fast": 1.0})


@unittest.skipIf(QUICK, "starts processes")
class Processes(Case):
    """The real way: `_in_process` starts pcbx.route.backends._worker for every backend."""

    def test_each_backend_runs_in_a_process_of_its_own(self):
        result = self.call({"a": {"close": 1}, "b": {"close": 2}}, runner=None)
        self.assertEqual((result["backend"], result["adoption"]["opens"]), ("b", [9, 7]))
        self.assertEqual(len(Board.load(self.out).tracks), 2)
        self.assertEqual(self.whys(result), {"a": "lost to b: 8 open against 7", "b": "the winner"})

    def test_case_012_a_backend_that_hangs_is_ended_and_the_others_still_get_their_turn(self):
        names = [entry("hangs", share=0.4, min_time_s=20), entry("b")]
        started = time.time()
        result = self.call({"hangs": {"sleep": 600, "close": 9}, "b": {"close": 2}}, names=names, limit=70, runner=None)
        seconds = time.time() - started
        self.assertLess(seconds, 70.0, "the whole call keeps its limit")
        self.assertEqual(result["backend"], "b")
        row = result["tried"][0]
        self.assertFalse(row["ok"])
        self.assertIn("ended after", row["why"])
        self.assertIn("CASE-046", row["why"])
        self.assertAlmostEqual(row["seconds"], 0.4 * 67, delta=4.0)
        self.assertLess(result["seconds"], 70.0)

    def test_a_backend_that_raises_in_its_process_costs_only_its_line(self):
        result = self.call({"a": {"raise": "boom"}, "b": {"close": 2}}, runner=None)
        self.assertEqual(result["backend"], "b")
        self.assertIn("a raised RuntimeError: boom", self.whys(result)["a"])


@unittest.skipIf(QUICK, "runs the external routers")
@unittest.skipUnless(os.environ.get("PCBX_BEST_REAL") == "1", "set PCBX_BEST_REAL=1: runs every external router twice")
class RealRouters(unittest.TestCase):
    """The real backends through best() on two benchmark rows, with the engine's layer plan. BUILDER numbers,
    written into the test when it was run (see the method texts)."""

    def run_row(self, name: str, file_name: str, limit: float):
        from pcbx import classify, layerplan
        from pcbx.project import Project
        work = TMP / f"best_real_{uuid.uuid4().hex[:8]}"
        try:
            shutil.copytree(BENCH / name / "route", work / "in")
            board = work / "in" / file_name
            project = Project.open(board)
            plan = layerplan.plan(project, classify.classify_nets(project))
            out = work / "out" / file_name
            before = sha(board)
            started = time.time()
            result = _best.best(board, out, None, [], None, plan, limit, work / "best.log")
            seconds = time.time() - started
            self.assertEqual(sha(board), before)
            self.assertTrue(result["ok"], result["notes"])
            self.assertLess(seconds, limit + 5.0, "the whole call keeps its limit")
            self.assertTrue(out.is_file())
            print(f"\n{name}: winner {result['backend']}, {seconds:.0f} s of {limit:.0f} s")
            for row in result["tried"]:
                print(f"    {row['backend']:<18} open {row['open_before']} -> {row['open_after']}, {row['vias']} vias, "
                      f"{row['stripped_items']} taken off, {row['seconds']:.0f} s of {row['time_limit_s']:.0f} s - {row['why'][:120]}")
            return result
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_public_devobordo(self):
        """Measured 2026-12-01 11:02 to 11:11 (one PC, CHECKER-B's human baseline beside it), order of _order.json
        as written from results/runs/external_k300_v2, limit 600 s, the whole call 576 s, 95 open in the input:
            kicadroutingtools   95 -> 80 open,  3 vias,   3 items taken off at the gate, 261 s of its 290 s
            freerouting         95 -> 60 open, 30 vias, 133 items taken off,             145 s of its 160 s - the winner
            trouting            no board: still in its first set-up when its 112 s were over, ended (CASE-046)
            fastroute           95 -> 66 open, 20 vias, 226 items taken off,              71 s of its  84 s"""
        result = self.run_row("public_devobordo", "devboard.kicad_pcb", 600)
        self.assertIsNotNone(result["backend"])
        self.assertLess(result["adoption"]["opens"][1], result["adoption"]["opens"][0])

    def test_synth_g4_6layer(self):
        """Measured 2026-12-01 11:11 to 11:12, limit 300 s, the whole call 42 s, 32 open in the input:
            kicadroutingtools   32 -> 0 open, 20 vias, nothing taken off, 42 s of its 140 s - the winner
            freerouting, fastroute   not started: kicadroutingtools left no net open
            trouting            not started: made for boards of up to 2 copper layers, this one has 6"""
        result = self.run_row("synth_g4_6layer", "synth_g4_6layer.kicad_pcb", 300)
        self.assertIsNotNone(result["backend"])
        self.assertLess(result["adoption"]["opens"][1], result["adoption"]["opens"][0])


class TheWinnerBeforeTheEnginesJudge(Case):
    """B-318 (1) in best(), behind the switch L-702: the backends run in processes of their own and cannot be handed
    the engine's question, so the WINNER is put to it in the parent - `_adopt.salvage(..., ask=judge)` - before its
    board is handed back. The gate is a stand-in here (no KiCad): it "takes off" the last new track for what the
    judge named, or passes the board as it is."""

    def setUp(self):
        super().setUp()
        from pcbx.route.backends import _adopt
        self._adopt = _adopt
        self.had = os.environ.get("PCBX_TRY")
        os.environ["PCBX_TRY"] = _adopt.SWITCH
        self.original = _adopt.salvage
        self.calls = []

    def tearDown(self):
        self._adopt.salvage = self.original
        if self.had is None:
            os.environ.pop("PCBX_TRY", None)
        else:
            os.environ["PCBX_TRY"] = self.had
        super().tearDown()

    def gate(self, takes_off=1, ok=True, fails=None):
        """A stand-in for _adopt.salvage: the judge names `takes_off` of the winner's new tracks."""
        def salvage(before_path, candidate_path, new_items, protected=None, layer_plan=None, work=None, rounds=6,
                    before=None, log=None, check_manufacturing=True, deadline=None, rules=None, ask=None):
            self.calls.append({"before": Path(before_path), "candidate": Path(candidate_path), "items": new_items,
                               "ask": ask, "deadline": deadline, "rounds": rounds, "before_state": before})
            if fails:
                raise RuntimeError(fails)
            board = Board.load(candidate_path)
            gone = list(new_items["tracks"])[len(new_items["tracks"]) - takes_off:] if takes_off else []
            for item in [track for track in board.tracks if track.uuid in gone]:
                board.remove(item)
            Path(work).mkdir(parents=True, exist_ok=True)
            held = board.save(Path(work) / Path(candidate_path).name)
            asked = [{"round": 0, "asked": True, "ok": not takes_off, "seconds": 3.0, "named_items": takes_off,
                      "taken_off": bool(takes_off), "removed": takes_off, "nets": ["N"], "left": [],
                      "breaks": ["HR-PWR-01 (1): a neck - names 1 item(s) of the router's copper"] if takes_off else []}]
            if takes_off:
                asked.append({"round": 1, "asked": True, "ok": True, "seconds": 2.0, "named_items": 0,
                              "taken_off": False, "left": [], "breaks": []})
            return {"ok": ok, "board": held, "verdict": {"after": {"unconnected": 9 - len(new_items["tracks"]) + takes_off,
                                                                    "errors_by_type": {}},
                                                         "nets_open_before": {}, "nets_open_after": {}},
                    "new_items": {"tracks": [uuid for uuid in new_items["tracks"] if uuid not in gone], "vias": []},
                    "stripped_nets": ["N"] if takes_off else [], "stripped_items": takes_off, "rounds": len(asked) - 1,
                    "out_of_time": False, "history": [], "asked": asked}
        self._adopt.salvage = salvage

    @staticmethod
    def judge(candidate, items):
        return {"ok": True, "breaks": []}

    def test_with_the_switch_off_the_winner_is_handed_back_as_before(self):
        self.gate()
        with the_switch_off():                                # B-378: off also where the tree keeps the switch
            result = self.call({"a": {"close": 1}, "b": {"close": 3}}, judge=self.judge)
        self.assertEqual(self.calls, [], "no hold without the switch")
        self.assertEqual((result["backend"], result["adoption"]["opens"]), ("b", [9, 6]))
        self.assertEqual(len(Board.load(self.out).tracks), 3)
        self.assertNotIn("asked", result)

    def test_without_the_question_there_is_no_hold_either(self):
        self.gate()
        result = self.call({"a": {"close": 1}, "b": {"close": 3}})
        self.assertEqual(self.calls, [])
        self.assertEqual(result["adoption"]["opens"], [9, 6])

    def test_the_winner_comes_back_without_what_the_engines_judge_named(self):
        self.gate(takes_off=1)
        result = self.call({"a": {"close": 1}, "b": {"close": 3}}, judge=self.judge)
        self.assertEqual(len(self.calls), 1, "the winner only, once")
        call = self.calls[0]
        self.assertEqual(call["before"], self.board)
        self.assertEqual(call["candidate"].parent.parent.name, "b", "the winner's board in its stage folder")
        self.assertIs(call["ask"], self.judge)
        self.assertIsNone(call["before_state"], "the gate fills the input itself, once (it is a new process)")
        self.assertEqual(len(call["items"]["tracks"]), 3)
        self.assertEqual(result["backend"], "b")
        self.assertEqual(result["adoption"]["opens"], [9, 7], "one connection went for what the judge named")
        self.assertEqual(result["adoption"]["stripped_items"], 1)
        self.assertEqual(len(result["new_items"]["tracks"]), 2)
        self.assertEqual(len(Board.load(self.out).tracks), 2, "out_path holds the held board")
        self.assertEqual(len(result["asked"]), 2)
        self.assertTrue(any("the engine's judge was asked 2 time(s)" in note for note in result["notes"]))
        row = next(row for row in result["tried"] if row["backend"] == "b")
        self.assertEqual((row["open_after"], row["stripped_items"], row["why"]), (7, 1, "the winner"))
        self.assertIn("the engine's judge at the winner", self.log.read_text(encoding="utf-8"))

    def test_a_winner_the_judge_accepts_keeps_its_board_and_says_so(self):
        self.gate(takes_off=0)
        result = self.call({"a": {"close": 2}}, judge=self.judge)
        self.assertEqual(result["adoption"]["opens"], [9, 7])
        self.assertEqual(len(Board.load(self.out).tracks), 2)
        self.assertEqual([entry["ok"] for entry in result["asked"]], [True])

    def test_a_hold_that_fails_costs_nothing(self):
        self.gate(fails="KiCad could not fill the board")
        result = self.call({"a": {"close": 2}}, judge=self.judge)
        self.assertTrue(result["ok"])
        self.assertEqual(result["adoption"]["opens"], [9, 7])
        self.assertEqual(len(Board.load(self.out).tracks), 2, "the winner as the gate adopted it")
        self.assertIn("could not be put to the engine's judge", self.log.read_text(encoding="utf-8"))

    def test_time_for_the_hold_is_kept_back_from_the_backends(self):
        self.gate(takes_off=0)
        plain = self.call({"a": {"close": 1}}, limit=300)
        os.environ["PCBX_TRY"] = self._adopt.SWITCH
        held = self.call({"a": {"close": 1}}, limit=300, judge=self.judge)
        # the engine has not said how long it judges: 15 % of the limit are kept back
        self.assertAlmostEqual(plain["tried"][0]["time_limit_s"] - held["tried"][0]["time_limit_s"], 45.0, delta=1.5)

        def knows(candidate, items):
            return {"ok": True, "breaks": []}
        knows.seconds = 20.0                                  # ... it has: three judgements' time
        timed = self.call({"a": {"close": 1}}, limit=300, judge=knows)
        self.assertAlmostEqual(plain["tried"][0]["time_limit_s"] - timed["tried"][0]["time_limit_s"], 60.0, delta=1.5)
        self.assertLessEqual(_best._hold_reserve(knows, 100.0), 30.0 + 1e-9, "never more than 30 % of the limit")


if __name__ == "__main__":
    unittest.main()
