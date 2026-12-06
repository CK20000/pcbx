"""
B-302 - the adoption gate for external routers and the flow round a Specctra router
(pcbx/route/backends/_adopt.py, _common.py, _dsnflow.py). CASE-011 and CASE-035 are here.

  CASE-011  "An autorouter ripped protected nets": every locked item (uuid, geometry) is identical in the result,
            or the result is rejected (HR-METHOD-08).
  CASE-035  "An autorouter result is adopted only after the checks on the copy": a result that closes nets but
            opens one supply connection is rejected and the board before the run is kept (HR-OUT-02).
  and       a result with a new KiCad DRC error loses exactly the copper that caused it, not more (HR-OUT-03);
            the input file is never written (HR-OUT-01); the external program runs with its temp and profile
            folders inside ES and is ended at its hard limit.

The board is boards/ecc83_tube_amp (human-routed, KiCad DRC 0 errors, GND pour on B.Cu). The "router" is the
stand-in pcbx/tests/fixtures/b/fake_dsn_router.py, which hands back a session the test prepared - so the flow,
KiCad's DSN export, pcbx's session import and the gate are real, and no external router is needed.
The classes Gate and Flow call KiCad (DSN export, zone fill, DRC); PCBX_QUICK=1 keeps one of each.
"""
import contextlib
import hashlib
import json
import math
import os
import shutil
import sys
import time
import unittest
import uuid
from pathlib import Path

from types import SimpleNamespace

from shapely.geometry import LineString, MultiPolygon, Point, box

from pcbx import classify, kicad, layerplan
from pcbx.board import Board
from pcbx.project import Project
from pcbx.route.backends import _adopt, _common, _dsnflow
from pcbx.tests.test_backend_specctra import session_text

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "boards" / "ecc83_tube_amp"
STEM = "ecc83-pp"
FAKE = Path(__file__).resolve().parent / "fixtures" / "b" / "fake_dsn_router.py"
TMP = ROOT / "tmp" / "builder-b" / "tests"
QUICK = os.environ.get("PCBX_QUICK") == "1"

SYNTH = ROOT / "bench" / "boards" / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb"
SYNTH6_ROW = ROOT / "bench" / "boards" / "synth_led_6layer" / "route"

PROTECTED = ["Net-(P4-PM)", "Net-(P1-PM)"]           # stand in for the supply and the critical nets
GENERAL = ["Net-(U1A-K)", "Net-(U1B-K)"]             # what the "router" is asked to route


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


def make_input(folder: Path, lock_protected: bool = True) -> Path:
    """The human board without the copper of the GENERAL nets, the PROTECTED nets locked; project files beside it."""
    board = Board.load(SOURCE / f"{STEM}.kicad_pcb")
    for item in [i for i in list(board.tracks) + list(board.vias) if i.net in GENERAL]:
        board.remove(item)
    if lock_protected:
        for item in [i for i in list(board.tracks) + list(board.vias) if i.net in PROTECTED]:
            board.set_locked(item, True)
    folder.mkdir(parents=True, exist_ok=True)
    kicad.copy_project_context(SOURCE, folder, STEM, with_schematic=False)
    return board.save(folder / f"{STEM}.kicad_pcb")


def human_wires(nets, skip=None):
    """The human routing of `nets` as session wires (one per track); `skip(track)` leaves tracks out."""
    board = Board.load(SOURCE / f"{STEM}.kicad_pcb")
    return [(t.net, t.layer, t.width, [t.start, t.end]) for t in board.tracks
            if t.net in nets and t.length > 1e-4 and not (skip and skip(t))]


class Helpers(unittest.TestCase):
    """No KiCad needed."""

    def setUp(self):
        self.work = TMP / f"helpers_{uuid.uuid4().hex[:8]}"
        self.work.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_a_raw_board_comes_with_the_rules_of_the_call_that_made_it(self):
        """CHECKER-B's regate of K-300 (2026-12-01): adopt_raw(name=<backend>, rules=<the rules of the v2 call>)
        raised 'unknown option(s) threads' - the backend_options of a real call carry the options of its router.
        They mean nothing to the gate and are left out; the gate's own options are read as before."""
        board = make_input(self.work / "in")
        raw = self.work / "raw" / board.name
        raw.parent.mkdir()
        shutil.copyfile(board, raw)                              # a router that laid nothing
        out = self.work / "out" / board.name
        out.parent.mkdir()
        rules = {"backend_options": {"fastroute": {"threads": 3, "keep_work": True},
                                     "freerouting": {"max_threads": 3}}}
        result = _adopt.adopt_raw(board, raw, out, rules=rules, name="fastroute", log_path=self.work / "log.txt")
        self.assertTrue(result["ok"], result["notes"])
        self.assertEqual(result["backend"], "fastroute")
        self.assertEqual(sha(out), sha(board), "nothing new on the raw board: the adopted board is the input")
        self.assertIn("left out: threads", (self.work / "log.txt").read_text(encoding="utf-8"))
        self.assertTrue(Path(result["work_dir"]).is_dir(), "keep_work of the earlier call is still read")

    def test_a_starved_pad_that_nothing_at_it_explains_names_the_nearest_new_copper_of_one_net(self):
        """B-314. KiCad's count of the spokes also changes with copper that is not at the pad (public_devobordo
        J5.13: the fill within 2 mm of the pad the same before and after, one new track 2.65 mm away does it)."""
        pad = box(0, 0, 1, 1)

        def copper(uuid, net, shape):
            return SimpleNamespace(uuid=uuid, net=net, shape=shape, layers=["B.Cu"])

        near = copper("a1", "A", LineString([(3.5, -5), (3.5, 5)]).buffer(0.1))      # 2.4 mm from the pad
        also = copper("a2", "A", Point(4.0, 0.5).buffer(0.3))                        # the same net, 2.7 mm
        other = copper("b1", "B", Point(-3.2, 0.5).buffer(0.3))                      # another net, 2.9 mm
        far = copper("c1", "C", Point(9.0, 0.5).buffer(0.3))                         # 7.7 mm: out of reach
        self.assertEqual(_adopt._nearest_net(pad, [far, other, also, near]), {"a1", "a2"}, "one net a round")
        self.assertEqual(_adopt._nearest_net(pad, [far]), set(), "nothing within reach: the finding stays unexplained")
        self.assertEqual(_adopt._nearest_net(pad, [far], reach=10.0), {"c1"})
        self.assertEqual(_adopt.STARVED_REACH_MM, 3.0)

    def test_the_starved_pads_of_a_report_are_told_by_name_layer_and_place(self):
        """A pad the report of the INPUT calls starved already is the input's own: the gate leaves it alone."""
        text = "Thermal relief connection to zone incomplete (layer bottom_layer; 4 spokes connected to isolated island)"
        pad = {"description": "PTH pad 13 [GND] of J5", "pos": {"x": 56.59, "y": 78.951}}
        report = {"violations": [
            {"type": "starved_thermal", "description": text, "items": [{"description": "Zone [GND] on bottom_layer"}, pad]},
            {"type": "starved_thermal", "excluded": True, "description": text.replace("bottom_layer", "F.Cu"),
             "items": [{"description": "Pad 2 [GND] of R4 on F.Cu", "pos": {"x": 1.0, "y": 2.0}}]},
            {"type": "clearance", "description": "Clearance violation", "items": [pad]}]}
        names = {"F.Cu": "F.Cu", "B.Cu": "B.Cu", "bottom_layer": "B.Cu"}
        self.assertEqual(_adopt._starved_pads(report, names), {("J5.13", "B.Cu", 56.59, 78.95)})
        self.assertEqual(_adopt._starved_pads(None, names), set())

    def test_a_seam_of_the_saved_fill_through_a_pads_ring_and_the_new_copper_that_cuts_it(self):
        """B-314. KiCad saves a piece of fill as ONE closed point list; a hole hangs on it by a slit of no width, drawn
        from the hole's leftmost corner to the next edge on its left. KiCad's test of the thermal spokes counts such
        a seam with the spokes where it runs through the ring round a pad (automation R4.2, 2026-12-01). New copper
        that crosses the seam's line between the pad and the hole ends the seam there: one 'spoke' less."""
        def zone(*rings):
            return SimpleNamespace(fill_rings=lambda layer: list(rings), uuid="z", net="GND", layers=["F.Cu"])

        def copper(uuid, shape):
            return SimpleNamespace(uuid=uuid, net="SIG", shape=shape, layers=["F.Cu"])

        frame = [(0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (0.0, 20.0)]
        hole = [(30.0, 10.0), (30.0, 11.0), (31.0, 11.0), (31.0, 9.0), (30.0, 9.0), (30.0, 10.0)]
        # the input: the hole at x = 30 hangs on the left edge by a seam along y = 10, through the pad's ring
        before = zone(frame + [(0.0, 10.0)] + hole + [(0.0, 10.0)])
        pad = box(9.0, 9.5, 11.0, 10.5)
        outline = pad.buffer(0.25).exterior
        seams = _adopt._seams_at(before, "F.Cu", outline)
        self.assertEqual([list(seam.coords) for seam in seams], [[(0.0, 10.0), (30.0, 10.0)]])
        self.assertEqual(_adopt._seams_at(before, "F.Cu", box(9.0, 14.0, 11.0, 15.0).exterior), [], "no seam there")
        # the result: a new track at x = 20 took a slot out of the pour; the hole's seam ends at the slot now
        slot = [(19.5, 4.5), (19.5, 15.5), (20.5, 15.5), (20.5, 10.0)]
        after = zone(frame + [(0.0, 4.5)] + slot + hole + [(20.5, 10.0), (20.5, 4.5), (19.5, 4.5), (0.0, 4.5)])
        self.assertEqual(_adopt._seams_at(after, "F.Cu", outline), [])
        cut = copper("cut", LineString([(20.0, 5.0), (20.0, 15.0)]).buffer(0.1))          # between the pad and the hole
        left = copper("left", LineString([(3.0, 5.0), (3.0, 15.0)]).buffer(0.1))          # on the line, beyond the pad
        away = copper("away", LineString([(25.0, 17.0), (35.0, 17.0)]).buffer(0.1))       # not on the seam's line
        found = _adopt._seam_cutters(before, after, "F.Cu", pad, 0.5, [cut, left, away], 0.3)
        self.assertEqual(found, {"cut"}, "only what lies between the pad and the hole the seam comes from")
        self.assertEqual(_adopt._seam_cutters(before, before, "F.Cu", pad, 0.5, [cut, left, away], 0.3), set(),
                         "the seam still runs through the ring: nothing is named")
        self.assertEqual(_adopt._seam_cutters(after, after, "F.Cu", pad, 0.5, [cut], 0.3), set(), "no seam on the input")

    def test_automation_r4_2_the_seam_kicad_counted_as_a_spoke(self):
        """The measured case, from KiCad's own saved fills (fixtures/b/automation_r4_2.json.gz: the piece of the GND
        pour on F.Cu at pad R4.2 as the filled input holds it and as the filled candidate of the gate's fourth round
        holds it, and the new copper of that candidate on F.Cu). The copper within 3 mm of the pad is the same on
        both; the input has a seam of 23.6 mm from a hole at x = 138.92 through the pad's one spoke, the candidate
        has not; KiCad reports 'zone min spoke count 2; actual 1' on the candidate only. Asked net by net (21 checks),
        KiCad feeds the pad again without /f4/A_IN/A_IN7 alone - the net the seam names."""
        import gzip
        from shapely import wkt
        path = Path(__file__).resolve().parent / "fixtures" / "b" / "automation_r4_2.json.gz"
        data = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))

        def zone(ring):
            return SimpleNamespace(fill_rings=lambda layer: [ring], uuid=data["zone"], net="GND", layers=["F.Cu"])

        pad = wkt.loads(data["pad"])
        outline = pad.buffer(data["gap"] / 2.0).exterior
        seams = _adopt._seams_at(zone(data["before"]), "F.Cu", outline)
        self.assertEqual(len(seams), 1)
        (x0, y0), (x1, y1) = seams[0].coords
        self.assertEqual((round(x0, 3), round(x1, 3), round(y0, 6), round(y1, 6)), (115.324, 138.922, 76.071996, 76.071996))
        self.assertEqual(_adopt._seams_at(zone(data["after"]), "F.Cu", outline), [])
        new = [SimpleNamespace(uuid=item["uuid"], net=item["net"], shape=wkt.loads(item["wkt"]), layers=["F.Cu"])
               for item in data["new"]]
        self.assertGreater(len({item.net for item in new}), 50, "the candidate still holds copper of many nets")
        found = _adopt._seam_cutters(zone(data["before"]), zone(data["after"]), "F.Cu", pad, data["gap"], new, data["moat"])
        self.assertEqual({item.net for item in new if item.uuid in found}, {"/f4/A_IN/A_IN7"})
        self.assertEqual(len(found), 5)

    def test_lock_list_notices_a_missing_and_a_changed_item(self):
        board = Board.load(SOURCE / f"{STEM}.kicad_pcb")
        before = _common.snapshot(board, protected=PROTECTED)
        self.assertEqual(len(before), sum(1 for t in board.tracks if t.net in PROTECTED))
        self.assertTrue(_common.compare(before, board)["ok"])
        victim = next(t for t in board.tracks if t.net == PROTECTED[0])
        board.remove(victim)
        result = _common.compare(before, board)
        self.assertEqual((result["ok"], result["missing"], result["changed"]), (False, 1, 0))
        other = Board.load(SOURCE / f"{STEM}.kicad_pcb")
        other.set_locked(next(t for t in other.tracks if t.net == PROTECTED[1]), True)
        result = _common.compare(before, other)                 # the lock flag is part of the item
        self.assertEqual((result["ok"], result["missing"], result["changed"]), (False, 0, 1))

    def test_only_unprotected_nets_with_two_pads_are_wanted(self):
        board = Board.load(SOURCE / f"{STEM}.kicad_pcb")
        every = _common.wanted_nets(board, None, PROTECTED)
        self.assertNotIn(PROTECTED[0], every)
        self.assertIn(GENERAL[0], every)
        self.assertTrue(all(len(board.pads(net)) >= 2 for net in every))
        self.assertEqual(_common.wanted_nets(board, GENERAL + PROTECTED + ["no such net"], PROTECTED), sorted(GENERAL))

    def test_an_unknown_option_is_refused(self):
        defaults = {"seed": 0, "keep_work": False}
        self.assertEqual(_common.options("x", defaults, None), defaults)
        self.assertEqual(_common.options("x", defaults, {"backend_options": {"x": {"seed": 3}}})["seed"], 3)
        with self.assertRaises(_common.BackendError):
            _common.options("x", defaults, {"backend_options": {"x": {"sead": 3}}})

    def test_the_program_gets_folders_inside_the_scratch_and_no_proxy(self):
        os.environ["HTTPS_PROXY"] = "http://proxy.invalid:3128"
        try:
            env = _common.sandbox_env(self.work / "sandbox")
        finally:
            del os.environ["HTTPS_PROXY"]
        for name in ("TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME"):
            self.assertTrue(Path(env[name]).is_dir())
            self.assertIn(self.work.resolve(), Path(env[name]).resolve().parents)
        self.assertNotIn("HTTPS_PROXY", env)
        marker = self.work / "marker.json"
        outcome = _common.run_program([sys.executable, str(FAKE), "-", str(self.work / "none.ses"), "0", "0", str(marker)],
                                      self.work, env, self.work / "out.txt", 30)
        self.assertEqual((outcome["exit_code"], outcome["timed_out"]), (0, False))
        seen = json.loads(marker.read_text(encoding="utf-8"))
        self.assertEqual(Path(seen["env"]["TEMP"]).resolve(), (self.work / "sandbox" / "temp").resolve())
        self.assertEqual(seen["env"]["HTTPS_PROXY"], "")
        self.assertIn("fake router: started", (self.work / "out.txt").read_text(encoding="utf-8"))

    def test_a_program_that_overruns_is_ended(self):
        started = time.time()
        outcome = _common.run_program([sys.executable, str(FAKE), "-", str(self.work / "none.ses"), "0", "60"],
                                      self.work, _common.sandbox_env(self.work / "sandbox"), self.work / "out.txt", 2.0)
        self.assertTrue(outcome["timed_out"])
        self.assertLess(time.time() - started, 30.0)
        missing = _common.run_program([str(self.work / "no_such_program.exe")], self.work,
                                      _common.sandbox_env(self.work / "sandbox"), self.work / "out2.txt", 5.0)
        self.assertFalse(missing["started"])

    @unittest.skipUnless(os.name == "nt", "the owner's PC is Windows: jobs and the error mode are its own")
    def test_what_a_program_started_and_left_behind_ends_with_it(self):
        """K-301, 2026-12-02 04:13 (stickhub.route, --backend best): trouting ended while one of its pool workers was
        starting; the worker stayed behind, with 'python.exe - Application Error' on the owner's desktop. A program
        that ends by itself takes what it started with it (before, only the time limit ended a program's children).
        Shown without looking up a process (the owner's rule of 2026-12-02): the child writes a beat into a file,
        and the beat stops when the program has ended; a child that were left would stop by itself after 30 s."""
        script, beating, beat = self.work / "leaves_a_child.py", self.work / "beats.py", self.work / "beat.txt"
        beating.write_text("import sys, time\n"
                           "end = time.time() + 30.0\n"
                           "while time.time() < end:\n"
                           "    with open(sys.argv[1], 'a') as handle:\n"
                           "        handle.write('.')\n"
                           "    time.sleep(0.1)\n", encoding="utf-8")
        script.write_text("import subprocess, sys, time\n"
                          "subprocess.Popen([sys.executable, sys.argv[1], sys.argv[2]])\n"
                          "time.sleep(1.5)\n", encoding="utf-8")
        outcome = _common.run_program([sys.executable, str(script), str(beating), str(beat)], self.work,
                                      _common.sandbox_env(self.work / "sandbox"), self.work / "out.txt", 30)
        self.assertEqual((outcome["exit_code"], outcome["timed_out"]), (0, False))
        self.assertTrue(beat.is_file() and beat.stat().st_size > 0, "the child beat while the program ran")
        time.sleep(0.5)
        size = beat.stat().st_size
        time.sleep(1.5)
        self.assertEqual(beat.stat().st_size, size, "the child the program left behind is still beating")

    @unittest.skipUnless(os.name == "nt", "the owner's PC is Windows: jobs and the error mode are its own")
    def test_a_program_of_a_backend_and_its_children_open_no_fault_window(self):
        """Windows shows no window for a fault of a process whose error mode says so, and a process hands its error
        mode on to its children: the program is started with it, the engine's own mode is as it was afterwards."""
        import ctypes
        script = self.work / "error_mode.py"
        script.write_text("import ctypes, subprocess, sys\n"
                          "mode = ctypes.windll.kernel32.GetErrorMode()\n"
                          "if len(sys.argv) > 1:\n"
                          "    print('child', mode)\n"
                          "else:\n"
                          "    print('program', mode)\n"
                          "    sys.stdout.flush()\n"
                          "    subprocess.run([sys.executable, __file__, 'child'])\n", encoding="utf-8")
        before = ctypes.windll.kernel32.GetErrorMode()
        outcome = _common.run_program([sys.executable, str(script)], self.work,
                                      _common.sandbox_env(self.work / "sandbox"), self.work / "out.txt", 30)
        self.assertEqual(outcome["exit_code"], 0)
        modes = {line.split()[0]: int(line.split()[1])
                 for line in (self.work / "out.txt").read_text(encoding="utf-8").splitlines()
                 if line.split() and line.split()[0] in ("program", "child")}
        self.assertEqual(sorted(modes), ["child", "program"])
        for name, mode in modes.items():
            self.assertEqual(mode & _common.SEM_QUIET, _common.SEM_QUIET, f"the {name} would open a fault window")
        self.assertEqual(ctypes.windll.kernel32.GetErrorMode(), before, "the engine's own error mode is as it was")

    def test_the_time_kept_for_the_gate_follows_the_time_one_check_takes(self):
        reserve = _common.gate_reserve
        self.assertEqual(reserve({"reserve_s": 77}, 600, 50), 77.0)      # a value of the caller wins
        self.assertEqual(reserve({}, 100, 0), 30.0)                      # 20 % of the limit, at least 30 s
        self.assertEqual(reserve({}, 600, 5), 120.0)
        self.assertEqual(reserve({}, 3000, 5), 240.0)                    # at most 240 s ...
        self.assertEqual(reserve({}, 600, 20), 170.0)                    # ... unless eight checks of the input take longer
        self.assertEqual(reserve({}, 600, 60), 300.0)                    # never more than half the limit
        self.assertEqual(reserve({}, 600, 200), 300.0)                   # never more than half the limit
        # public_rp2040_minimal inside a 300 s run of the engine (2026-12-01): limit 108 s, the input checked in 6 s -
        # 33 s were kept (four checks), the gate's first round ended with 13 s left where one more check needed 17 s
        self.assertEqual(reserve({}, 108, 6), 54.0)

    def test_a_program_is_ended_in_time_for_one_check_of_its_result_inside_the_limit(self):
        # 150 s limit, 9 s gone, one check of the input took 7 s: one check of the result is given 15.5 s
        self.assertAlmostEqual(_common.hard_stop(150, time.time() - 9.0, 7.0), 150 - 9 - 15.5, delta=0.5)
        self.assertAlmostEqual(_common.hard_stop(600, time.time(), 40.0), 600 - 65.0, delta=0.5)
        self.assertAlmostEqual(_common.hard_stop(100, time.time(), 0.0), 85.0, delta=0.5)

    def gate_with_a_clock(self, deadline, rounds=20, known=(), seconds=(10.0,), passes=None, new=2, stay=(1, 1),
                          before_s=10.0, moat=()):
        """`salvage` with stand-ins on a clock of the test. A check by "KiCad" takes `seconds[n]` (the last value for
        every later check) and never passes - unless it is check number `passes`. The candidate has `new` new items;
        taking the culprits' pieces off leaves `stay[0]` of them, taking their whole nets off leaves `stay[1]`. The
        check of the input took `before_s`. `known`: uuids the check without KiCad finds (precheck). `moat`: uuids
        the judge keeps apart as standing in the moats of cut pours beyond their fences ("moat_items")."""
        clock = {"now": 0.0}
        calls = {"checks": 0, "whole_nets": [], "stripped": []}

        def judge(before_path, current, protected, items, layer_plan, work=None, before=None,
                  check_manufacturing=True, rules=None):
            calls["checks"] += 1
            clock["now"] += seconds[min(calls["checks"], len(seconds)) - 1]
            if calls["checks"] == passes:
                return {"ok": True, "salvageable": True, "culprits": [], "culprit_items": [], "breaks": [],
                        "after": {"unconnected": 0, "errors_by_type": {}}}
            return {"ok": False, "salvageable": True, "culprits": ["N1"], "culprit_items": ["t1"],
                    "moat_items": list(moat),
                    "breaks": [{"rule": "HR-OUT-03", "check": "drc", "detail": "a new error"}],
                    "after": {"unconnected": 0, "errors_by_type": {"clearance": 1}}}

        def strip(current, out_path, items, culprit_items, whole_nets=False):
            calls["whole_nets"].append(whole_nets)
            calls["stripped"].append((calls["checks"], list(culprit_items)))
            had = len(items["tracks"]) + len(items["vias"])
            left = min(had, stay[1] if whole_nets else stay[0])
            return {"nets": ["N1"], "removed": had - left, "tracks": [f"k{index}" for index in range(left)], "vias": []}

        def precheck(before_path, current, items, layer_plan, before, check_manufacturing=True, rules=None):
            return {"breaks": ["HR-MFG-03 manufacturing: a via in a pad"] if known else [],
                    "culprit_items": list(known), "culprits": ["N1"] if known else []}

        originals = (_adopt.judge, _adopt.strip, _adopt._now, _adopt.precheck)
        _adopt.judge, _adopt.strip, _adopt._now, _adopt.precheck = judge, strip, lambda: clock["now"], precheck
        try:
            folder = TMP / f"clock_{uuid.uuid4().hex[:8]}"
            (folder / "in").mkdir(parents=True)
            (folder / "in" / "b.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
            saved = _adopt.salvage(folder / "in" / "b.kicad_pcb", folder / "in" / "b.kicad_pcb",
                                   {"tracks": [f"t{index + 1}" for index in range(new)], "vias": []},
                                   work=folder / "work", rounds=rounds, before={"seconds": before_s}, deadline=deadline)
        finally:
            _adopt.judge, _adopt.strip, _adopt._now, _adopt.precheck = originals
            shutil.rmtree(folder, ignore_errors=True)
        return saved, calls

    def test_the_gate_stops_when_the_time_left_does_not_cover_one_more_check(self):
        # one check takes 10 s, so a round needs 1.15 * 10 + 2 = 13.5 s; after the first check 2 s are left
        saved, calls = self.gate_with_a_clock(deadline=12.0)
        self.assertEqual((calls["checks"], calls["whole_nets"]), (1, []))
        self.assertTrue(saved["out_of_time"])
        self.assertFalse(saved["ok"], "a candidate that was not checked again is never adopted")
        self.assertIn("no time left", saved["history"][-1]["breaks"][0])
        self.assertEqual(saved["stripped_items"], 0, "what was not checked again is not counted as taken off")

    def test_in_the_last_round_that_fits_the_culprits_lose_all_their_new_copper(self):
        # time left after the checks: 35, 25, 15, 5 s -> piece, whole net, whole net, stop
        saved, calls = self.gate_with_a_clock(deadline=45.0)
        self.assertEqual((calls["checks"], calls["whole_nets"]), (4, [False, True, True]))
        self.assertTrue(saved["out_of_time"])
        self.assertFalse(saved["ok"])

    def test_the_time_for_one_more_check_is_that_of_the_last_check_not_of_the_longest(self):
        """B-314 (b). The first check is the long one - it also pays for what is worked out once for the input - and
        the candidate only gets smaller. Measured 2026-12-01 on h743_fc / freerouting: checks of 56 s, 28 s, 26 s;
        on the twelve raw boards of K-300 the check after the first took 42 to 89 % of the first. With the LONGEST
        check as the measure (as it was) the gate stopped where the last one says that one more fits."""
        case = dict(seconds=(56.0, 28.0, 26.0), passes=3, before_s=18.0)
        # after the second check 40 s are left: one more needs 1.15 * 28 + 2 = 34.2 s (by the longest: 66.4 s)
        saved, calls = self.gate_with_a_clock(deadline=56.0 + 28.0 + 40.0, **case)
        self.assertEqual((calls["checks"], saved["ok"], saved["out_of_time"]), (3, True, False))
        # a second check of 50 s and 20 s left after it: one more does not fit - nothing is adopted, and the reason
        # names the last check
        saved, calls = self.gate_with_a_clock(deadline=56.0 + 50.0 + 20.0, seconds=(56.0, 50.0, 26.0), passes=3,
                                              before_s=18.0)
        self.assertEqual((calls["checks"], saved["ok"], saved["out_of_time"]), (2, False, True))
        self.assertIn("the last check of this board took 50 s", saved["history"][-1]["breaks"][0])
        # after the FIRST check the last one is the longest one: 66.4 s are needed, 60 s do not do
        saved, calls = self.gate_with_a_clock(deadline=56.0 + 60.0, **case)
        self.assertEqual((calls["checks"], saved["out_of_time"]), (1, True))

    def test_without_a_deadline_the_gate_uses_all_its_rounds(self):
        saved, calls = self.gate_with_a_clock(deadline=None, rounds=3)
        self.assertEqual(calls["checks"], 4)
        self.assertFalse(saved["out_of_time"])

    def test_what_needs_no_kicad_is_taken_off_before_the_first_check(self):
        saved, calls = self.gate_with_a_clock(deadline=None, rounds=1, known=("t1",))
        self.assertEqual(calls["stripped"][0], (0, ["t1"]), "taken off before KiCad was asked once")
        self.assertEqual(calls["whole_nets"][0], False, "the piece, not the net")
        self.assertEqual(saved["history"][0]["round"], "before the first check")
        self.assertIn("HR-MFG-03", saved["history"][0]["breaks"][0])
        self.assertEqual(saved["stripped_nets"], ["N1"])

    def test_new_copper_falls_into_pieces_between_pads(self):
        board = Board.load(SOURCE / f"{STEM}.kicad_pcb")
        net = "Net-(P1-PM)"                                        # three pads
        first, second, third = sorted(board.pads(net), key=lambda pad: pad.name)[:3]
        layer = next(l for l in first.copper_layers if l in second.copper_layers and l in third.copper_layers)
        bend = (first.pos[0], second.pos[1] + 0.37)
        a = board.add_track(net, layer, first.pos, bend, 0.8)       # pad 1 - bend - pad 2: one stretch
        b = board.add_track(net, layer, bend, second.pos, 0.8)
        c = board.add_track(net, layer, second.pos, third.pos, 0.8)  # pad 2 - pad 3: another, joined only at the pad
        tee = board.add_track(net, layer, bend, (bend[0] + 1.0, bend[1] + 1.0), 0.8)   # a branch off the bend
        pieces = _adopt.pieces_of(board, [a, b, c, tee])
        self.assertEqual(pieces[a.uuid], {a.uuid, b.uuid, tee.uuid})
        self.assertEqual(pieces[c.uuid], {c.uuid})
        # a via joins the layers it spans
        other = next(l for l in board.copper_layers if l != layer)
        via = board.add_via(net, (bend[0] + 1.0, bend[1] + 1.0), 0.8, 0.4)
        far = board.add_track(net, other, (bend[0] + 1.0, bend[1] + 1.0), (bend[0] + 3.0, bend[1] + 1.0), 0.8)
        pieces = _adopt.pieces_of(board, [a, b, c, tee, via, far])
        self.assertEqual(pieces[far.uuid], {a.uuid, b.uuid, tee.uuid, via.uuid, far.uuid})
        self.assertEqual(pieces[c.uuid], {c.uuid})

    def test_strip_takes_the_piece_of_the_culprit_and_nothing_older(self):
        board = Board.load(SOURCE / f"{STEM}.kicad_pcb")
        net = "Net-(P1-PM)"
        new = [t for t in board.tracks if t.net == net]
        pieces = _adopt.pieces_of(board, new)
        self.assertEqual(set(pieces), {t.uuid for t in new})
        seed = new[0].uuid
        out = self.work / "stripped.kicad_pcb"
        left = _adopt.strip(SOURCE / f"{STEM}.kicad_pcb", out, {"tracks": [t.uuid for t in new], "vias": []}, [seed])
        after = Board.load(out)
        gone = {t.uuid for t in board.tracks} - {t.uuid for t in after.tracks}
        self.assertEqual(gone, pieces[seed])
        self.assertEqual(left["removed"], len(pieces[seed]))
        self.assertEqual(left["nets"], [net])
        self.assertEqual(set(left["tracks"]), {t.uuid for t in new} - pieces[seed])
        # a uuid that is not NEW copper is never removed, whatever is asked
        old = next(t for t in board.tracks if t.net != net)
        _adopt.strip(SOURCE / f"{STEM}.kicad_pcb", out, {"tracks": [t.uuid for t in new], "vias": []}, [old.uuid])
        self.assertEqual(len(Board.load(out).tracks), len(board.tracks))
        whole = _adopt.strip(SOURCE / f"{STEM}.kicad_pcb", out, {"tracks": [t.uuid for t in new], "vias": []}, [seed],
                             whole_nets=True)
        self.assertEqual(whole["tracks"], [])

    def test_a_hole_that_only_touches_a_pad_is_not_in_it_for_the_gate_as_for_the_exact_check(self):
        """CHECKER-B's finding: with the hole's edge exactly on the pad's edge the gate said 'hole in an SMD pad'
        and pcbx.route.exact said clear - a router that trusts Exact had its via taken off by the gate. One
        measure now: the hole's centre to the pad's copper, less the hole's radius, 1e-6 mm."""
        from pcbx.project import Project
        from pcbx.route.exact import Exact
        project = Project.open(SYNTH)
        pad = project.board().pad("C1.1")
        edge = pad.polygon("F.Cu").bounds[2]                           # the pad's right edge, on the axis through its centre
        answers = {}
        for gap in (-0.001, 0.0, 0.001):
            board = Board.load(SYNTH)
            via = board.add_via(pad.net, (edge + 0.15 + gap, pad.pos[1]), 0.6, 0.3)
            gate = any(finding["rule"] == "HR-MFG-03" for finding in _adopt._manufacturing(board, [via], SYNTH)["findings"])
            exact = any(problem["type"] == "via_in_pad" for problem in Exact(Board.load(SYNTH), project.rules()).check(
                [{"kind": "via", "net": pad.net, "at": (edge + 0.15 + gap, pad.pos[1]), "size": 0.6, "drill": 0.3,
                  "layers": ("F.Cu", "B.Cu")}]))
            answers[gap] = (gate, exact)
        self.assertEqual(answers, {-0.001: (True, True), 0.0: (False, False), 0.001: (False, False)})

    def test_runs_narrower_than_the_class_width_are_measured(self):
        board = Board.load(SOURCE / f"{STEM}.kicad_pcb")
        tracks = [t for t in board.tracks if t.net == "Net-(U1A-G)"]
        width = tracks[0].width
        self.assertEqual(_adopt._narrow_runs(tracks, {"Net-(U1A-G)": width}), [])
        runs = _adopt._narrow_runs(tracks, {"Net-(U1A-G)": width + 0.2})
        self.assertAlmostEqual(sum(run["length"] for run in runs), sum(t.length for t in tracks), places=6)
        self.assertEqual(sorted(u for run in runs for u in run["uuids"]), sorted(t.uuid for t in tracks))

    def test_of_two_parts_of_a_pour_with_equal_pads_the_one_with_less_copper_was_cut_off(self):
        """foc_g431 with Freerouting, 2026-12-01: a pour of /inverter/V fell into two parts with the same number of
        pads. The gate kept the part that came first, pcbx.route.connectivity gave the parts in the order of the
        memory addresses, and the same candidate - byte for byte, with the same fill - lost 2 culprits of 1 net on
        one way into the gate and 3 of 2 nets on another: 160 -> 73 open against 160 -> 75. The rest of a net is
        its heaviest part (pads, then copper) whatever order the parts come in."""
        pad_a = SimpleNamespace(number="1", name="C1.1", pos=(5.0, 5.0))
        pad_b = SimpleNamespace(number="1", name="C2.1", pos=(25.0, 5.0))
        large, small = ("zone", "z", "B.Cu", 0), ("zone", "z", "B.Cu", 1)
        shapes = {large: box(0, 0, 20, 10), small: box(20.6, 0, 30, 10)}
        cutter = SimpleNamespace(uuid="cutter", net="OTHER", layers=["B.Cu"],
                                 shape=LineString([(20.3, -1), (20.3, 11)]).buffer(0.1))
        bystander = SimpleNamespace(uuid="bystander", net="THIRD", layers=["B.Cu"],
                                    shape=LineString([(-0.3, 2), (-0.3, 8)]).buffer(0.1))
        before = SimpleNamespace(components=lambda _net: [[pad_a, pad_b, large]])
        for parts in ([[pad_a, large], [pad_b, small]], [[pad_b, small], [pad_a, large]]):
            after = SimpleNamespace(components=lambda _net, parts=parts: parts, shape=lambda item: shapes[item])
            found = _adopt._split_culprits("NET", before, after, [cutter, bystander], {"z": 0.2})
            self.assertEqual(found, {"cutter"}, "the moat of the smaller part; the copper beside the larger one stays")
            self.assertEqual(_adopt._weight(parts[0], after), (1, round(shapes[parts[0][1]].area, 3), 2))

    def test_the_fence_is_one_shortest_chain_of_new_copper_between_the_part_and_the_rest(self):
        """B-314. A pour 40 x 20 mm parted at x = 20 by a bundle of three tracks 0.2 mm wide, 1 mm apart (clearance
        0.3 mm, minimum thickness 0.25 mm: no fill fits between them). The right part is the piece cut off."""
        left, right = box(0, 0, 18.6, 20), box(21.4, 0, 40, 20)
        bundle = [wall("t1", "A", [(19.0, -1), (19.0, 21)]), wall("t2", "B", [(20.0, -1), (20.0, 21)]),
                  wall("t3", "C", [(21.0, -1), (21.0, 21)])]
        beyond = wall("t4", "D", [(40.5, -1), (40.5, 21)])        # borders the piece, nothing of the pour beyond it
        stub = wall("t5", "E", [(30.0, 19.0), (30.0, 25.0)])      # ends in a notch of the piece
        fence = _adopt._fence
        self.assertEqual(fence([right], [left], "F.Cu", bundle + [beyond, stub], 0.3, 0.25), {"t1", "t2", "t3"},
                         "what stands between the two parts, not what else borders the piece")
        # one track alone between two parts
        near_left, near_right = box(0, 0, 19.6, 20), box(20.4, 0, 40, 20)
        self.assertEqual(fence([near_right], [near_left], "F.Cu", [bundle[1], beyond, stub], 0.3, 0.25), {"t2"})
        # a second, longer way round the bundle (t6 - t7 - t8 - t9): the shortest chain is named, not both
        far = [wall("t6", "F", [(25.0, 10.0), (25.0, 30.0)]), wall("t7", "G", [(25.0, 30.9), (15.0, 30.9)]),
               wall("t8", "H", [(14.1, 30.9), (10.0, 30.9)]), wall("t9", "I", [(10.0, 30.0), (10.0, 19.0)])]
        self.assertEqual(fence([right], [left], "F.Cu", bundle + far, 0.3, 0.25), {"t1", "t2", "t3"})
        self.assertEqual(fence([right], [left], "F.Cu", far, 0.3, 0.25), {"t6", "t7", "t8", "t9"},
                         "the long way is a fence when it is the only one")
        # the middle of the bundle is old copper (not in the list): no chain of new copper alone
        self.assertEqual(fence([right], [left], "F.Cu", [bundle[0], bundle[2]], 0.3, 0.25), set())
        self.assertEqual(fence([right], [left], "B.Cu", bundle, 0.3, 0.25), set(), "nothing on that layer")
        # two tracks end to end, each alone between the parts: one of them lets the pour close again
        halves = [wall("h1", "J", [(20.0, -1), (20.0, 9.9)]), wall("h2", "K", [(20.0, 10.1), (20.0, 21)])]
        self.assertEqual(fence([near_right], [near_left], "F.Cu", halves, 0.3, 0.25), {"h1"})

    def test_a_part_that_was_cut_off_names_its_fence_to_the_rest_first_and_the_moat_keeps_what_else_is_there(self):
        """B-314. A | p | B | q | the rest of the pour: B's fence is q (towards the rest), not p (towards A, which
        was cut off too and names p itself); what else stands in B's moat is kept apart for the gate."""
        a, b, main = ("zone", "z", "F.Cu", 0), ("zone", "z", "F.Cu", 1), ("zone", "z", "F.Cu", 2)
        shapes = {a: box(0, 0, 9.6, 10), b: box(10.4, 0, 19.6, 10), main: box(20.4, 0, 60, 10)}
        joined = SimpleNamespace(shape=lambda item: shapes[item])
        copper = [wall("p", "P", [(10.0, -1), (10.0, 11)]), wall("q", "Q", [(20.0, -1), (20.0, 11)]),
                  wall("inside", "R", [(15.0, 4.0), (15.0, 6.0)])]
        sizes = ({"z": 0.3}, {"z": 0.25})
        spare = set()
        self.assertEqual(_adopt._cutters(joined, [b], [main], [a], copper, *sizes, True, {}, spare), {"q"})
        self.assertEqual(spare, {"p", "inside"})
        spare = set()
        self.assertEqual(_adopt._cutters(joined, [a], [main], [b], copper, *sizes, True, {}, spare), {"p"},
                         "no chain from A to the rest: the one to the part beside it")
        self.assertEqual(spare, set())
        self.assertEqual(_adopt._cutters(joined, [b], [main], [a], copper, *sizes, False), {"p", "q", "inside"},
                         "with the fence off, everything in the moat - as it was before B-314")
        spare = set()
        self.assertEqual(_adopt._cutters(joined, [b], [main], [a], copper[2:], *sizes, True, {}, spare), {"inside"},
                         "no chain of new copper alone (old copper closes the gap): the moat")
        self.assertEqual(spare, set())
        # and through _split_culprits, with the pads that tell which part is the rest
        pads = [SimpleNamespace(number="1", name=f"C{index}.1", pos=(x, 5.0)) for index, x in enumerate((5.0, 15.0, 30.0, 50.0))]
        before = SimpleNamespace(components=lambda _net: [pads + [main]])
        after = SimpleNamespace(components=lambda _net: [[pads[0], a], [pads[1], b], [pads[2], pads[3], main]],
                                shape=lambda item: shapes[item])
        spare = set()
        found = _adopt._split_culprits("NET", before, after, copper, {"z": 0.3}, {"z": 0.25}, True, spare)
        self.assertEqual(found, {"p", "q"})
        self.assertEqual(spare - found, {"inside"}, "judge() takes the culprits out of what it keeps apart")
        self.assertEqual(_adopt._split_culprits("NET", before, after, copper, {"z": 0.3}, {"z": 0.25}, False),
                         {"p", "q", "inside"})

    def test_a_cut_pour_loses_its_fence_first_and_what_else_is_in_its_moat_only_later(self):
        """B-314. The judge names the fence of a part of a pour that was cut off and keeps what else stands in its
        moat apart ("moat_items"). The gate takes only the fences off in its first FENCE_ROUNDS rounds; from then
        on - and in the last round that fits the time, where nothing can be tried any more - the moats go too."""
        self.assertEqual(_adopt.FENCE_ROUNDS, 2)
        saved, calls = self.gate_with_a_clock(deadline=None, rounds=3, moat=("m1", "m2"), new=6, stay=(5, 5))
        self.assertEqual([items for _check, items in calls["stripped"]], [["t1"], ["t1"], ["t1", "m1", "m2"]])
        # a check takes 10 s, one more needs 13.5 s: after the first check 25 s are left - one more fits, no second
        # one after it (27 s) - so the moats go at once, with all the new copper of their nets
        saved, calls = self.gate_with_a_clock(deadline=35.0, moat=("m1", "m2"), new=6, stay=(5, 5))
        self.assertEqual(calls["stripped"][0], (1, ["t1", "m1", "m2"]))
        self.assertEqual(calls["whole_nets"][0], True)
        # a judge that keeps nothing apart: as before
        saved, calls = self.gate_with_a_clock(deadline=None, rounds=3, new=6, stay=(5, 5))
        self.assertEqual([items for _check, items in calls["stripped"]], [["t1"], ["t1"], ["t1"]])

    def test_copper_of_another_net_under_a_crystal_is_measured_as_the_judge_measures_it(self):
        """B-314 (3), HR-SI-06. The area is the courtyard grown by 0.2 mm; a track counts by its centre line, a via
        by its land; the crystal's own nets, ground and copper without a net may be there; every layer counts."""
        area = box(10.0, 10.0, 14.0, 13.0)
        crystals = [("Y1", area, {"XI", "XO", "GND", ""})]

        def via(uuid, net, x, y):
            return SimpleNamespace(uuid=uuid, net=net, layers=["F.Cu", "B.Cu"], shape=Point(x, y).buffer(0.3))

        own = wall("own", "XI", [(8.0, 11.0), (12.0, 11.0)])
        ground = wall("ground", "GND", [(8.0, 12.0), (16.0, 12.0)])
        across = wall("across", "SIG", [(8.0, 11.5), (16.0, 11.5)])
        below = wall("below", "SIG", [(12.0, 8.0), (12.0, 15.0)], layer="B.Cu")
        beside = wall("beside", "SIG", [(8.0, 9.95), (16.0, 9.95)])    # its copper reaches in, its centre line does not
        tip = wall("tip", "CLK", [(15.0, 11.0), (13.9, 11.0)])         # 0.1 mm of its centre line inside
        copper = [own, ground, across, below, beside, tip, via("v_in", "SIG", 14.2, 12.0), via("v_out", "SIG", 14.4, 12.0),
                  via("v_own", "XO", 12.0, 12.0), via("v_gnd", "GND", 11.0, 12.5)]
        texts, found = _adopt._under_crystals(copper, crystals)
        self.assertEqual(found, {"across", "below", "tip", "v_in"})
        self.assertEqual(texts, ["3 new track(s) and 1 new via(s) of 2 other net(s) under Y1: CLK, SIG"])
        self.assertEqual(_adopt._under_crystals(copper, []), ([], set()))
        self.assertEqual(_adopt._under_crystals([own, ground, beside], crystals), ([], set()))

    def test_the_crystals_are_those_of_the_callers_rules_or_those_pcbx_classify_finds_on_the_input(self):
        """B-314 (3). A backend inside `pcbx route` is not handed classes.json; the gate asks pcbx.classify for the
        input's project itself (once per input), or takes "crystals" and "ground_nets" from the rules of the call."""
        row = ROOT / "bench" / "boards" / "foc_g431" / "route" / "foc_g431.kicad_pcb"
        board = Board.load(row)
        found, source = _adopt._crystals(row, board, None)
        self.assertEqual(source, "pcbx.classify of the input's project")
        self.assertEqual([ref for ref, _area, _allowed in found], ["Y1"])
        ref, area, allowed = found[0]
        self.assertEqual(allowed, {"Net-(U2-PF0)", "Net-(U2-PF1)", "GND", ""})
        courtyard = board.fp("Y1").courtyard()
        self.assertAlmostEqual(area.area, courtyard.buffer(0.2).area, places=6)
        self.assertTrue(area.contains(courtyard))
        # the caller's own list wins; a part the board does not hold is skipped
        rules = {"crystals": [{"ref": "C1", "nets": ["A"]}, {"ref": "NOT_THERE", "nets": ["B"]}], "ground_nets": ["0V"]}
        found, source = _adopt._crystals(row, board, rules)
        self.assertEqual(source, "the rules of the call")
        self.assertEqual([(ref, allowed) for ref, _area, allowed in found], [("C1", {"A", "0V", ""})])
        # rules without both keys (the rules.json of today): pcbx.classify again
        self.assertEqual(_adopt._crystals(row, board, {"nets": {}, "crystals": []})[1],
                         "pcbx.classify of the input's project")


def wall(uuid, net, points, layer="F.Cu"):
    """A track 0.2 mm wide, as the gate sees new copper: uuid, net, layers, shape, and its centre line."""
    return SimpleNamespace(uuid=uuid, net=net, layers=[layer], layer=layer, shape=LineString(points).buffer(0.1),
                           start=points[0], end=points[-1], points=list(points))


def fake_zone(net, layer, pieces, area, fill, clearance=0.3, uuid="zone-1"):
    return SimpleNamespace(net=net, teardrop=False, uuid=uuid, layers=[layer], clearance=clearance, min_thickness=0.25,
                           pieces=lambda _layer: pieces, filled_area=lambda _layer: area, fill=lambda _layer: fill)


def fake_board(zones, pads=()):
    return SimpleNamespace(copper_zones=list(zones), vias=[],
                           pads=lambda net=None: [pad for pad in pads if net is None or pad.net == net],
                           pad=lambda name: next(pad for pad in pads if pad.name == name))


def fake_pad(name, net, x, y, layer):
    return SimpleNamespace(name=name, net=net, copper_layers=[layer], polygon=lambda _layer=None: box(x - 0.5, y - 0.5, x + 0.5, y + 0.5))


def fake_copper(uuid, net, layer, shape, track=False):
    item = SimpleNamespace(uuid=uuid, net=net, layers=[layer], shape=shape)
    if track:
        item.start = None
    else:
        item.x, item.y, item.size = shape.centroid.x, shape.centroid.y, shape.bounds[2] - shape.bounds[0]
    return item


class PlanesAndRegions(unittest.TestCase):
    """HR-SI-08 after ACCEPTANCE_NOTES N-021 (task B-308) and the owner's decision N-023 (task B-312): a supply zone
    whose outline covers 80 % of the board is a PLANE, every other supply zone of an inner layer a REGION. A via of
    another net may pass through both and takes its antipad out of the fill - the lost area is reported; a track of
    another net may lie in neither; neither may fall into more pieces, let go of a pad or be cut. What the rule
    as it was written before would have refused at a region is counted for the notes. (The necks of the regions
    and the fences: pcbx/tests/test_backend_necks.py.)"""

    LAYER = "In2.Cu"

    def rails(self, kind, after_fill, pieces_after=1, routed=(), pads_after=None, new=()):
        before_fill = box(0, 0, 40, 30)
        pad = fake_pad("U1.1", "+5V", 10.0, 10.0, self.LAYER)
        before = fake_board([fake_zone("+5V", self.LAYER, 1, before_fill.area, before_fill)], [pad])
        after = fake_board([fake_zone("+5V", self.LAYER, pieces_after, after_fill.area, after_fill)],
                           [pad] if pads_after is None else pads_after)
        return _adopt._rails(before, after, {("+5V", self.LAYER): kind}, list(new), set(routed))

    def test_the_foundations_measure_decides_plane_or_region(self):
        board = Board.load(ROOT / "boards" / "synth_led_6layer" / "synth_led_6layer.kicad_pcb")
        layers = {"In1.Cu": "gnd_plane", "In2.Cu": "power_regions"}
        ground = {("GND", "In1.Cu"): "ground"}                 # a zone of a plane layer that is no supply: not cut
        self.assertEqual(_adopt.zone_kinds(board, layers), {**ground, ("+9V", "In2.Cu"): "plane"})        # 88.7 %
        self.assertEqual(_adopt.zone_kinds(board, {"In1.Cu": "gnd_plane"}), ground)
        # the layer plan names the supply nets: a zone of another net on a power layer is neither plane nor region
        self.assertEqual(_adopt.zone_kinds(board, layers, ["+9V", "+5V"]), {**ground, ("+9V", "In2.Cu"): "plane"})
        self.assertEqual(_adopt.zone_kinds(board, layers, ["+5V"]), {**ground, ("+9V", "In2.Cu"): "ground"})
        # ... and then the supply zones of EVERY inner layer are judged, whatever the plan calls the layer
        self.assertEqual(_adopt.zone_kinds(board, {}, ["+9V"]), {("+9V", "In2.Cu"): "plane"})
        self.assertEqual(_adopt.zone_kinds(board, {}), {})
        self.assertEqual(_adopt._supply_nets({"supply_nets": ["+9V"]}), ["+9V"])
        self.assertIsNone(_adopt._supply_nets({"layers": []}))
        self.assertIsNone(_adopt._supply_nets(None))

    def test_a_via_of_another_net_passes_a_plane_and_a_track_does_not(self):
        """The routed six-layer synthetic board: +9V on In2.Cu is a plane (clearance 0.3 mm, fill up to y = 109)."""
        board = Board.load(ROOT / "boards" / "synth_led_6layer" / "synth_led_6layer.kicad_pcb")
        self.assertTrue(next(z for z in board.copper_zones if z.net == "+9V").fill("In2.Cu").contains(Point(112.0, 108.0)))
        inside = board.add_via("MID", (112.0, 108.0), 0.6, 0.3)
        own = board.add_via("+9V", (124.0, 108.0), 0.6, 0.3)
        track = board.add_track("MID", "In2.Cu", (130.0, 107.0), (132.0, 107.0), 0.2)
        front = board.add_track("MID", "F.Cu", (130.0, 105.0), (132.0, 105.0), 0.2)
        kinds = _adopt.zone_kinds(board, {"In1.Cu": "gnd_plane", "In2.Cu": "power_regions"})
        found = _adopt._region_touches(board, kinds, [inside, own, track, front])
        self.assertEqual(found, {"region": {}, "plane": {"+9V": {track.uuid}}, "vias": {}})

    def test_the_rule_as_it_was_written_before_counts_the_vias_on_or_beside_a_region(self):
        """A real region: /3V3_MCU on In3.Cu of the routed H743 (3.5 % of the board, zone clearance 0.15 mm). A via
        land of 0.4 mm half a clearance beside the fill is counted, one half a millimetre further is not. Since the
        owner's decision N-023 the count is for the notes (N-023e) - a break only where no currents are to be had
        for the necks; a TRACK of another net at the region stays a break."""
        board = Board.load(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")
        layers = {"In1.Cu": "gnd_plane", "In3.Cu": "power_regions", "In6.Cu": "gnd_plane"}
        kinds = _adopt.zone_kinds(board, layers)
        self.assertEqual(sorted(kinds.values()).count("region"), 6)
        self.assertEqual({kind for (_net, layer), kind in kinds.items() if layer == "In3.Cu"}, {"region"})
        zone = next(z for z in board.copper_zones if z.net == "/3V3_MCU" and "In3.Cu" in z.layers)
        fill, clearance = zone.fill("In3.Cu"), float(zone.clearance)
        centre = fill.representative_point()
        right = max(fill.exterior.coords, key=lambda point: point[0])          # the fill's rightmost corner
        inside = board.add_via("/USB_C/CC1", (centre.x, centre.y), 0.4, 0.2)
        beside = board.add_via("/USB_C/CC1", (right[0] + 0.2 + clearance / 2.0, right[1]), 0.4, 0.2)
        clear = board.add_via("/USB_C/CC1", (right[0] + 0.2 + clearance + 0.5, right[1]), 0.4, 0.2)
        own = board.add_via("/3V3_MCU", (centre.x, centre.y), 0.4, 0.2)
        laid = board.add_track("/USB_C/CC1", "In3.Cu", (centre.x, centre.y), (centre.x + 0.5, centre.y), 0.15)
        found = _adopt._region_touches(board, kinds, [inside, beside, clear, own, laid])
        self.assertEqual((found["plane"], found["region"]), ({}, {"/3V3_MCU": {laid.uuid}}))
        # (the regions of In3 lie side by side: the via that is clear of this one may stand beside the next)
        self.assertEqual(found["vias"].get("/3V3_MCU"), {inside.uuid, beside.uuid})
        self.assertNotIn(own.uuid, set().union(*found["vias"].values()), "a via of the region's own net belongs there")
        self.assertEqual([check for check, _detail, _uuids in _adopt._touch_breaks(found)], ["supply regions"])
        checks = _adopt._touch_breaks(found, literal=True)
        self.assertEqual(len(checks), 2)
        self.assertIn("new via(s) of other nets on or beside the region(s) of", checks[1][1])
        self.assertTrue({inside.uuid, beside.uuid} <= checks[1][2])

    def test_a_plane_may_lose_area_to_antipads_and_says_how_much(self):
        after = box(0, 0, 40, 30).difference(Point(20, 15).buffer(0.6))
        via = fake_copper("v1", "MID", self.LAYER, Point(20, 15).buffer(0.3))
        result = self.rails("plane", after, new=[via])
        self.assertTrue(result["ok"], result["changed"])
        self.assertEqual(result["culprits"], set())
        self.assertEqual(result["planes"], [{"net": "+5V", "layer": self.LAYER, "pieces": [1, 1],
                                             "area_mm2": [1200.0, round(after.area, 3)]}])

    def test_a_region_may_lose_the_antipad_of_a_via_and_the_rule_as_it_was_before_is_only_counted(self):
        """N-023b / N-023e: 'the area clause (equal to 0.01 mm2) and the no-touch clause of the earlier rule no longer
        refuse a result' - the lost area is reported, and the region is named for the comparison with the old rule
        unless its own net was routed."""
        after = box(0, 0, 40, 30).difference(Point(20, 15).buffer(0.6))
        via = fake_copper("v1", "MID", self.LAYER, Point(20, 15).buffer(0.3))
        far = fake_copper("v2", "MID", self.LAYER, Point(60, 15).buffer(0.3))
        result = self.rails("region", after, new=[via, far])
        self.assertTrue(result["ok"], result["changed"])
        self.assertEqual(result["culprits"], set())
        self.assertEqual(result["regions"], [{"net": "+5V", "layer": self.LAYER, "pieces": [1, 1],
                                              "area_mm2": [1200.0, round(after.area, 3)]}])
        self.assertEqual(result["literal_areas"], ["+5V on In2.Cu"])
        self.assertEqual(self.rails("region", after, routed=["+5V"], new=[via])["literal_areas"], [],
                         "its own net was routed: the old rule allowed the area to change")
        # ... but more than the antipad gone (N-023f: 0.1 mm2) is a cut, for a region as for a plane
        cut = box(0, 0, 40, 30).difference(Point(20, 15).buffer(1.2))
        for kind in ("region", "plane", "ground"):
            result = self.rails(kind, cut, new=[via, far])
            self.assertFalse(result["ok"], kind)
            self.assertEqual(result["changed"][0]["checks"], ["no cut"])
            self.assertIn("mm2 of the fill gone outside the antipads of the new vias", result["changed"][0]["what"])
            self.assertEqual(result["culprits"], {"v1"}, "the via far away did nothing")
        # a ground plane may lose what a ground pour may lose as an island (HR-SI-04: 1.0 mm2) - a thermal spoke of
        # 0.2 mm2 is no fence (video_4layer with fastroute: two nets taken off for 0.20 mm2 of 23 458)
        spoke = box(0, 0, 40, 30).difference(Point(20, 15).buffer(1.0))          # 0.87 mm2 outside the antipad
        self.assertTrue(self.rails("ground", spoke, new=[via, far])["ok"])
        self.assertFalse(self.rails("plane", spoke, new=[via, far])["ok"])

    def test_a_plane_in_two_pieces_is_a_break_and_names_what_cut_it(self):
        after = MultiPolygon([box(0, 0, 19.6, 30), box(20.4, 0, 40, 30)])
        cut = fake_copper("t1", "MID", self.LAYER, LineString([(20, -1), (20, 31)]).buffer(0.1), track=True)
        via = fake_copper("v1", "MID", self.LAYER, Point(5, 5).buffer(0.3))
        result = self.rails("plane", after, pieces_after=2, new=[cut, via])
        self.assertFalse(result["ok"])
        self.assertTrue(result["changed"][0]["what"].startswith("pieces 1 -> 2; "), result["changed"][0]["what"])
        self.assertEqual(result["changed"][0]["checks"], ["no cut", "rails one piece"])
        self.assertEqual(result["culprits"], {"t1"}, "the via that stands in the plane did no harm")

    def test_a_plane_that_lets_go_of_a_pad_is_a_break(self):
        after = box(0, 0, 40, 30).difference(box(9, 9, 11, 11).buffer(0.5))       # the pad at (10, 10) stands free
        near = fake_copper("t1", "MID", self.LAYER, LineString([(10.9, 8), (10.9, 12)]).buffer(0.1), track=True)
        far = fake_copper("v1", "MID", self.LAYER, Point(30, 20).buffer(0.3))
        result = self.rails("plane", after, new=[near, far])
        self.assertFalse(result["ok"])
        self.assertIn("U1.1", result["changed"][0]["what"])
        self.assertEqual(result["culprits"], {"t1"})

    def test_case_048_open_connections_are_counted_from_the_copper_when_the_report_is_at_its_cap(self):
        below = {"unconnected": 12, "unconnected_by_net": {"MID": 12}, "filled_board": str(SYNTH)}
        self.assertIs(_adopt._uncapped(below), below)
        capped = {"unconnected": 499, "unconnected_by_net": {"+9V": 1}, "filled_board": str(SYNTH)}
        whole = _adopt._uncapped(capped)
        self.assertEqual(whole["unconnected_by_net"], {"+9V": 3, "GND": 3, "MID": 2, "Net-(D1-A)": 1})
        self.assertEqual(whole["unconnected"], 9)
        self.assertEqual(capped, {"unconnected": 499, "unconnected_by_net": {"+9V": 1}, "filled_board": str(SYNTH)},
                         "the caller's dict is not touched: no number changed, nothing put into it")
        self.assertEqual(_adopt._uncapped(capped), whole)
        self.assertEqual(json.loads(json.dumps(whole))["unconnected"], 9, "and what comes back is plain data")
        self.assertIs(_adopt._filled_model(capped), _adopt._filled_model(dict(capped)), "the file is read once")


class WhatK300Showed(unittest.TestCase):
    """The defects CHECKER-B's run of the four backends on 21 rows showed (external_k300_v2, 2026-12-01): 8 of 84
    calls threw a WHOLE result away for one finding the gate could blame on no copper, 2 never ran. Each repair
    with the board that showed it."""

    def test_kicads_report_names_a_layer_as_the_board_names_it(self):
        """pic_programmer / freerouting: 86 -> 8 open, rejected for one starved thermal on `bottom_layer`."""
        board = Board.load(ROOT / "boards" / "pic_programmer" / "pic_programmer.kicad_pcb")
        names = _adopt._layer_names(board)
        self.assertEqual((names["bottom_layer"], names["top_layer"], names["B.Cu"], names["F.Cu"]),
                         ("B.Cu", "F.Cu", "B.Cu", "F.Cu"))
        text = "Thermal relief connection to zone incomplete (layer bottom_layer; 3 spokes connected to isolated island)"
        self.assertEqual(names[_adopt._LAYER_IN_TEXT.search(text).group(1).strip()], "B.Cu")
        text = "Thermal relief connection to zone incomplete (layer F.Cu; zone min spoke count 2; actual 1)"
        self.assertEqual(_adopt._LAYER_IN_TEXT.search(text).group(1), "F.Cu")
        self.assertEqual(_adopt._layer_in("Zone [GND] on bottom_layer, priority 0", names), "B.Cu")
        self.assertEqual(_adopt._layer_in("Track [N1] on F.Cu, length 1.0 mm", names), "F.Cu")
        self.assertIsNone(_adopt._layer_in("PTH pad 8 [GND] of U6", names))
        inner = ["F.Cu", "In1.Cu", "In10.Cu", "B.Cu"]         # a plain list of canonical names still works
        self.assertEqual(_adopt._layer_in("Via [N1] on In10.Cu", inner), "In10.Cu")
        self.assertEqual(_adopt._layer_in("Track [N1] on In1.Cu, length 2 mm", inner), "In1.Cu")

    def test_a_pad_is_found_by_its_name_and_the_place_the_report_gives(self):
        """public_motormonster / freerouting: 129 -> 20 open, rejected: U3 has ten pads numbered 57 (nine of them
        plated holes) and the gate looked at the first of them, not at the one KiCad's report meant."""
        board = Board.load(ROOT / "boards" / "public_motormonster" / "MotorMonster.kicad_pcb")
        same = [pad for pad in board.fp("U3").pads if str(pad.number) == "57"]
        self.assertEqual((len(same), sum(1 for pad in same if pad.kind == "thru_hole")), (10, 9))
        self.assertGreaterEqual(len({(round(pad.pos[0], 3), round(pad.pos[1], 3)) for pad in same}), 4)
        for pad in same:
            found = _adopt._pad_at(board, "U3.57", {"x": pad.pos[0] + 0.0004, "y": pad.pos[1]})
            self.assertEqual((found.name, round(found.pos[0], 3), round(found.pos[1], 3)),
                             ("U3.57", round(pad.pos[0], 3), round(pad.pos[1], 3)))
        self.assertIs(_adopt._pad_at(board, "U3.57"), same[0], "without a place: the first, as before")
        self.assertEqual(_adopt._pad_at(board, "U3.1", {"x": 0.0, "y": 0.0}).name, "U3.1")

    def test_copper_that_parts_the_pour_away_from_the_pad_is_what_starves_it(self):
        """automation R4.2 (a spoke ends on an island cut off further out than the pad's ring), multichannel_mixer
        C2.1 (all spokes on an island; the zone's clearance is 0), foc_g431 C37.1 (the piece the pad hangs on lost
        a part 8 mm away): the copper between the piece at the pad and what it was one piece with before."""
        layer = "F.Cu"
        pad, pour = box(-0.5, -0.5, 0.5, 0.5), box(-10, -10, 30, 10)
        cut = fake_copper("cut", "SIG", layer, LineString([(4, -11), (4, 11)]).buffer(0.1), track=True)
        other = fake_copper("other", "SIG2", layer, LineString([(30.3, -11), (30.3, 11)]).buffer(0.1), track=True)
        island, main = box(-10, -10, 3.6, 10), box(4.4, -10, 30, 10)
        found = _adopt._pour_cutters(pad, MultiPolygon([island, main]), pour, layer, [cut, other], 0.3, 0.5)
        self.assertEqual(found, {"cut"}, "the track between the island at the pad and the rest of the pour")
        # the part beyond the cut holds no pad: KiCad deleted it - the pad's piece lost copper it had
        left = fake_copper("left", "SIG2", layer, LineString([(-10.4, -11), (-10.4, 11)]).buffer(0.1), track=True)
        found = _adopt._pour_cutters(pad, island, pour, layer, [cut, left], 0.3, 0.5)
        self.assertEqual(found, {"cut"}, "the track along the far edge of the piece parted nothing")
        self.assertEqual(_adopt._pour_cutters(pad, pour, pour, layer, [cut, left], 0.3, 0.5), set(), "nothing parted")
        self.assertEqual(_adopt._pour_cutters(pad, box(5, 5, 6, 6), pour, layer, [cut], 0.3, 0.5), set(), "no fill at the pad")

    def test_two_parts_of_one_name_get_names_of_their_own_in_the_routing_copy(self):
        """pw_foc_drive: four mounting holes called REF** - KiCad's Specctra export returns False and says nothing;
        Freerouting and fastroute never ran on the row."""
        folder = TMP / f"refs_{uuid.uuid4().hex[:8]}"
        folder.mkdir(parents=True)
        try:
            copy = Path(shutil.copyfile(ROOT / "boards" / "pw_foc_drive" / "FOC drive v2.1.kicad_pcb", folder / "copy.kicad_pcb"))
            before = Board.load(copy)
            self.assertEqual(sum(1 for fp in before.footprints if fp.ref == "REF**"), 4)
            self.assertEqual(_common.own_references(copy), 3)
            after = Board.load(copy)
            refs = [fp.ref for fp in after.footprints]
            self.assertEqual(len(refs), len(set(refs)), "every reference once")
            self.assertEqual(sorted(ref for ref in refs if ref.startswith("REF**")), ["REF**", "REF**_2", "REF**_3", "REF**_4"])
            self.assertEqual((len(after.footprints), len(after.pads()), len(after.tracks)),
                             (len(before.footprints), len(before.pads()), len(before.tracks)), "nothing else changed")
            self.assertEqual(_common.own_references(copy), 0, "nothing left to do")
            if not QUICK:
                self.assertTrue(kicad.export_dsn(copy, folder / "copy.dsn"), "KiCad writes the DSN now")
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class Gate(unittest.TestCase):
    """The gate asked directly (KiCad fills and checks both boards)."""

    @classmethod
    def setUpClass(cls):
        cls.work = TMP / f"gate_{uuid.uuid4().hex[:8]}"
        cls.before = make_input(cls.work / "before")
        board = Board.load(cls.before)
        board.seed_uuids(1)
        cls.new_items = {"tracks": [], "vias": []}
        for net, layer, width, points in human_wires(GENERAL):
            cls.new_items["tracks"].append(board.add_track(net, layer, points[0], points[1], width).uuid)
        kicad.copy_project_context(SOURCE, cls.work / "good", STEM, with_schematic=False)
        cls.good = board.save(cls.work / "good" / f"{STEM}.kicad_pcb")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_a_clean_result_passes(self):
        verdict = _adopt.judge(self.before, self.good, PROTECTED, self.new_items, work=self.work / "judge_good")
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(verdict["breaks"], [])
        self.assertGreater(verdict["locked"]["checked"], 0)
        self.assertEqual(verdict["after"]["unconnected"], 0)
        self.assertEqual(sorted(verdict["opens"]["fully_closed_nets"]), sorted(GENERAL))
        routed, failed = _adopt.net_results(GENERAL, verdict, GENERAL)
        self.assertEqual((routed, failed), (sorted(GENERAL), []))

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_case_011_changed_locked_copper_rejects_the_result(self):
        board = Board.load(self.good)
        victim = next(t for t in board.tracks if t.net == PROTECTED[0] and t.locked)
        board.remove(victim)
        kicad.copy_project_context(SOURCE, self.work / "ripped", STEM, with_schematic=False)
        ripped = board.save(self.work / "ripped" / f"{STEM}.kicad_pcb")
        verdict = _adopt.judge(self.before, ripped, PROTECTED, self.new_items, work=self.work / "judge_ripped")
        self.assertFalse(verdict["ok"])
        self.assertIn("HR-METHOD-08", [b["rule"] for b in verdict["breaks"]])
        self.assertFalse(verdict["salvageable"])                 # no new copper explains it: nothing to strip
        saved = _adopt.salvage(self.before, ripped, self.new_items, PROTECTED, work=self.work / "salvage_ripped")
        self.assertFalse(saved["ok"])
        self.assertEqual(saved["rounds"], 0)

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_new_copper_on_a_protected_net_is_a_break(self):
        board = Board.load(self.good)
        pad = board.pads(PROTECTED[0])[0]
        extra = board.add_track(PROTECTED[0], pad.copper_layers[0], pad.pos, (pad.pos[0] + 0.4, pad.pos[1]), 0.8)
        kicad.copy_project_context(SOURCE, self.work / "extra", STEM, with_schematic=False)
        candidate = board.save(self.work / "extra" / f"{STEM}.kicad_pcb")
        items = {"tracks": self.new_items["tracks"] + [extra.uuid], "vias": []}
        verdict = _adopt.judge(self.before, candidate, PROTECTED, items, work=self.work / "judge_extra")
        self.assertIn("protected nets", [b["check"] for b in verdict["breaks"]])
        self.assertIn(extra.uuid, verdict["culprit_items"])


class Flow(unittest.TestCase):
    """One backend call from the board copy to the adopted result, with the stand-in router."""

    def setUp(self):
        self.work = TMP / f"flow_{uuid.uuid4().hex[:8]}"
        self.work.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def call(self, wires, vias=(), protected=PROTECTED, nets=GENERAL, lock_protected=True, **settings):
        board = make_input(self.work / "in", lock_protected=lock_protected)
        prepared = self.work / "prepared.ses"
        prepared.write_text(session_text(STEM, wires, list(vias)), encoding="utf-8")
        out = self.work / "out" / f"{STEM}.kicad_pcb"
        chosen = dict(_dsnflow.DEFAULTS, guard_spokes=0, **settings)
        before_hash = sha(board)
        result = _dsnflow.route("standin", chosen,
                                lambda context: [sys.executable, str(FAKE), str(prepared), str(context["ses"])],
                                board, out, nets, protected, None, None, 300, self.work / "backend.log")
        self.assertEqual(sha(board), before_hash, "the input board was written (HR-OUT-01)")
        return board, out, result

    def test_a_good_session_is_adopted_and_locked_copper_comes_back_identical(self):
        board, out, result = self.call(human_wires(GENERAL))
        self.assertTrue(result["ok"], result["notes"])
        self.assertEqual((result["routed_nets"], result["failed_nets"]), (sorted(GENERAL), []))
        self.assertEqual(result["stripped_nets"], [])
        self.assertTrue(out.is_file())
        before, after = Board.load(board), Board.load(out)
        # CASE-011: every locked item (uuid, geometry) identical - and everything else that was there, too
        locked = _common.compare(_common.snapshot(before, PROTECTED), after)
        self.assertTrue(locked["ok"])
        self.assertGreater(locked["checked"], 0)
        self.assertTrue(_common.compare(_common.snapshot(before, everything=True), after)["ok"])
        new = set(result["new_items"]["tracks"])
        self.assertEqual(len(new), len(human_wires(GENERAL)))
        self.assertEqual({t.uuid for t in after.tracks} - {t.uuid for t in before.tracks}, new)
        self.assertEqual(result["adoption"]["opens"][1], 0)
        self.assertTrue((self.work / "backend.log").is_file())
        self.assertFalse((self.work / "out" / f"{STEM}.standin_work").exists(), "the scratch folder is removed")
        self.assertIsNone(result["raw"], "no path to a file that is gone")
        self.assertNotIn("work_dir", result)

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_case_035_a_result_that_opens_a_supply_connection_is_rejected(self):
        """The router was free to rip (nothing locked), closed the two general nets, and left one stretch of a
        supply net out of what it wrote: the net has an open connection that it did not have before."""
        supply = PROTECTED[0]
        human = Board.load(SOURCE / f"{STEM}.kicad_pcb")
        victim = max((t for t in human.tracks if t.net == supply), key=lambda t: t.length)
        every = set(human.nets())
        wires = human_wires(every, skip=lambda t: t.uuid == victim.uuid)
        board, out, result = self.call(wires, protected=[], nets=None, lock_protected=False, lock_existing=False)
        self.assertFalse(result["ok"])
        self.assertFalse(out.exists(), "a rejected result must not be published")
        self.assertTrue(any("REJECTED" in note and "HR-OUT-02" in note for note in result["notes"]), result["notes"])
        self.assertTrue(any(supply in line for line in result["adoption"]["history"][0]["breaks"]))
        self.assertTrue(Path(result["candidate"]).is_file(), "the rejected board is kept for inspection")
        self.assertTrue(Path(result["raw"]).is_file(), "and so is the board as the router returned it")
        self.assertEqual(result["routed_nets"], [])

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_a_new_drc_error_costs_only_the_copper_that_caused_it(self):
        """One general net is routed as the human did; the other gets a track that runs into a protected track."""
        human = Board.load(SOURCE / f"{STEM}.kicad_pcb")
        good_net, bad_net = GENERAL[0], GENERAL[1]
        target = max((t for t in human.tracks if t.net in PROTECTED), key=lambda t: t.length)
        middle = ((target.start[0] + target.end[0]) / 2, (target.start[1] + target.end[1]) / 2)
        pad = min((p for p in human.pads(bad_net) if target.layer in p.copper_layers),
                  key=lambda p: (p.pos[0] - middle[0]) ** 2 + (p.pos[1] - middle[1]) ** 2)
        wires = human_wires([good_net]) + [(bad_net, target.layer, 0.8, [pad.pos, middle])]
        board, out, result = self.call(wires, keep_work=True)
        self.assertTrue(result["ok"], result["notes"])
        self.assertEqual(result["stripped_nets"], [bad_net])
        # the raw board (kept with the work folder) still has what the gate took off; the adopted board has not
        raw = Board.load(result["raw"])
        self.assertTrue(Path(result["work_dir"]).is_dir())
        self.assertEqual({t.net for t in raw.tracks} - {t.net for t in Board.load(board).tracks}, {good_net, bad_net})
        self.assertFalse(result["adoption"]["out_of_time"])
        self.assertEqual((result["routed_nets"], result["failed_nets"]), ([good_net], [bad_net]))
        self.assertTrue(any("HR-OUT-03" in line for line in result["breaks"]), result["breaks"])
        after = Board.load(out)
        self.assertEqual({t.net for t in after.tracks if t.uuid in set(result["new_items"]["tracks"])}, {good_net})
        self.assertEqual(result["adoption"]["errors_after"], result["adoption"]["errors_before"])

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_a_router_that_writes_nothing_gives_no_result(self):
        board = make_input(self.work / "in")
        out = self.work / "out" / f"{STEM}.kicad_pcb"
        result = _dsnflow.route("standin", dict(_dsnflow.DEFAULTS, guard_spokes=0),
                                lambda context: [sys.executable, str(FAKE), "-", str(context["ses"]), "3"],
                                board, out, GENERAL, PROTECTED, None, None, 300, None)
        self.assertFalse(result["ok"])
        self.assertFalse(out.exists())
        self.assertEqual(result["failed_nets"], sorted(GENERAL))
        self.assertTrue(any("no session file" in note for note in result["notes"]))
        with self.assertRaises(_common.BackendError):
            _dsnflow.route("standin", dict(_dsnflow.DEFAULTS), lambda context: [], board, board, GENERAL, PROTECTED,
                           None, None, 300, None)


@unittest.skipIf(QUICK, "calls KiCad")
class ThroughAPlane(unittest.TestCase):
    """N-021 from the session to the adopted board, on the unrouted six-layer synthetic board with the engine's own
    layer plan: In1.Cu is the ground plane, In2.Cu holds +9V over 88.7 % of the board - a plane, not a region.
    MID goes from R2.2 (119, 96) down through both planes, along another layer and up again to R3.1 (127, 96)."""

    def setUp(self):
        self.work = TMP / f"plane_{uuid.uuid4().hex[:8]}"
        shutil.copytree(SYNTH6_ROW, self.work / "in")
        self.board = self.work / "in" / "synth_led_6layer.kicad_pcb"
        project = Project.open(self.board)
        self.plan = layerplan.plan(project, classify.classify_nets(project))

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def call(self, middle_layer):
        wires = [("MID", "F.Cu", 0.2, [(119.0, 96.0), (121.0, 98.0)]),
                 ("MID", middle_layer, 0.2, [(121.0, 98.0), (125.0, 98.0)]),
                 ("MID", "F.Cu", 0.2, [(125.0, 98.0), (127.0, 96.0)])]
        prepared = self.work / "prepared.ses"
        prepared.write_text(session_text("synth_led_6layer", wires, [("MID", 121.0, 98.0), ("MID", 125.0, 98.0)],
                                         padstack="Via[0-5]_600:300_um"), encoding="utf-8")
        out = self.work / "out" / self.board.name
        before_hash = sha(self.board)
        result = _dsnflow.route("standin", dict(_dsnflow.DEFAULTS, guard_spokes=0),
                                lambda context: [sys.executable, str(FAKE), str(prepared), str(context["ses"])],
                                self.board, out, ["MID"], [], None, self.plan, 300, self.work / "backend.log")
        self.assertEqual(sha(self.board), before_hash)
        return out, result

    def candidate(self, middle_layer, name):
        """The same connection laid on the board model and saved beside its project files: for judge() alone."""
        board = Board.load(self.board)
        items = [board.add_track("MID", "F.Cu", (119.0, 96.0), (121.0, 98.0), 0.2),
                 board.add_via("MID", (121.0, 98.0), 0.6, 0.3),
                 board.add_track("MID", middle_layer, (121.0, 98.0), (125.0, 98.0), 0.2),
                 board.add_via("MID", (125.0, 98.0), 0.6, 0.3),
                 board.add_track("MID", "F.Cu", (125.0, 98.0), (127.0, 96.0), 0.2)]
        folder = self.work / name
        folder.mkdir()
        kicad.copy_project_context(self.board.parent, folder, self.board.stem, with_schematic=False)
        return board.save(folder / self.board.name), items

    def test_judge_alone_refuses_a_track_of_another_net_in_a_plane_and_lets_vias_pass(self):
        """The rule must hold on every way into the gate, not only where salvage() runs its fast check first
        (CHECKER-B's verification of B-308): judge() called directly, without `before`, without precheck."""
        path, items = self.candidate("In2.Cu", "in_the_plane")
        verdict = _adopt.judge(self.board, path, [], None, self.plan, work=self.work / "judge_1")
        self.assertFalse(verdict["ok"])
        planes = [b for b in verdict["breaks"] if b["rule"] == "HR-SI-08" and b["check"] == "supply planes"]
        self.assertEqual(len(planes), 1, verdict["breaks"])
        self.assertIn("1 new track(s) of other nets in the plane(s) of +9V", planes[0]["detail"])
        self.assertIn(items[2].uuid, verdict["culprit_items"])
        self.assertTrue(verdict["salvageable"])
        path, items = self.candidate("B.Cu", "through_the_plane")
        verdict = _adopt.judge(self.board, path, [], None, self.plan, work=self.work / "judge_2")
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual([(plane["net"], plane["layer"]) for plane in verdict["rails"]["planes"]], [("+9V", "In2.Cu")])

    def test_the_plan_calls_the_layer_a_power_layer_and_the_board_calls_its_zone_a_plane(self):
        roles = {entry["name"]: entry["role"] for entry in self.plan["layers"]}
        self.assertEqual((roles["In1.Cu"], roles["In2.Cu"]), ("gnd_plane", "power_regions"))
        self.assertEqual(Board.load(self.board).supply_planes("In2.Cu", ["+9V"]), ["+9V"])

    def test_vias_of_another_net_through_a_supply_plane_are_adopted_and_its_lost_area_is_reported(self):
        out, result = self.call("B.Cu")
        self.assertTrue(result["ok"], result["notes"])
        self.assertEqual(result["stripped_nets"], [], result["breaks"])
        self.assertEqual(len(result["new_items"]["vias"]), 2)
        self.assertEqual({tuple(via.layers)[0] for via in Board.load(out).vias}, {"F.Cu"})
        self.assertEqual(result["adoption"]["opens"], [9, 8], "R2.2 and R3.1 are joined")
        plane_notes = [note for note in result["notes"] if note.startswith("supply plane +9V on In2.Cu")]
        self.assertEqual(len(plane_notes), 1, result["notes"])
        self.assertIn("(-", plane_notes[0])

    def test_a_track_of_another_net_laid_in_the_plane_is_taken_off_before_kicad_is_asked(self):
        out, result = self.call("In2.Cu")
        self.assertTrue(result["ok"], result["notes"])
        self.assertEqual(result["stripped_nets"], ["MID"])
        self.assertEqual(result["new_items"], {"tracks": [], "vias": []})
        self.assertTrue(any("HR-SI-08 supply planes: 1 new track(s)" in line for line in result["breaks"]), result["breaks"])
        self.assertEqual(result["adoption"]["history"][0]["round"], "before the first check")
        self.assertEqual(result["adoption"]["opens"], [9, 9])


@unittest.skipIf(QUICK, "calls KiCad")
class ARegionAtTheJudge(unittest.TestCase):
    """judge() alone on a board with real regions: the unrouted H743 with the owner's layer plan (In3.Cu holds six
    supply regions). One via of another net in a region. In the widest part of /VBAT_PAD (a disc of 2.8 mm radius
    fits there): refused by the rule as it was written (B-308), let through since the owner's decision of
    2026-12-01 (N-023b; task B-312) - the region stays one piece, nothing but the antipad is gone - and counted for
    the comparison with the old rule (N-023e). In the region of /3V3_MCU, which is nowhere wider than 0.9 mm: the
    via parts it in two, as in the owner's own failure (sources/FC/H743_FC/FAILURE_LOG.md:113, 'SPI3_SCK via split
    the In3 region L4_3V3_MCU') - refused then and now."""

    def setUp(self):
        self.work = TMP / f"region_{uuid.uuid4().hex[:8]}"
        shutil.copytree(ROOT / "bench" / "boards" / "h743_fc" / "route", self.work / "in")
        self.board = self.work / "in" / "H743_FC.kicad_pcb"
        project = Project.open(self.board)
        self.plan = layerplan.plan(project, classify.classify_nets(project))

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def judge_a_via_at(self, spot, name, before):
        board = Board.load(self.board)
        via = board.add_via("/USB_C/CC1", (round(spot.x, 3), round(spot.y, 3)), 0.4, 0.2)
        folder = self.work / name
        folder.mkdir()
        kicad.copy_project_context(self.board.parent, folder, self.board.stem, with_schematic=False)
        verdict = _adopt.judge(self.board, board.save(folder / self.board.name), [], None, self.plan,
                               work=self.work / f"{name}_judge", before=before)
        return verdict, via

    def test_judge_alone_lets_a_via_of_another_net_pass_through_a_region_where_it_parts_nothing(self):
        before = _adopt.before_state(self.board, self.work / "before")
        filled = Board.load(before["filled_board"])
        fills = {zone.net: zone.fill("In3.Cu") for zone in filled.copper_zones if "In3.Cu" in zone.layers}
        wide = next(part for part in (fills["/VBAT_PAD"].buffer(-depth) for depth in (2.5, 2.0, 1.5, 1.0))
                    if not part.is_empty)
        verdict, via = self.judge_a_via_at(wide.representative_point(), "wide", before)
        self.assertEqual([b for b in verdict["breaks"] if b["rule"] == "HR-SI-08"], [], "the region rule is kept")
        self.assertEqual(verdict["rails"]["changed"], [])
        region = [note for note in verdict["notes"] if note.startswith("supply region /VBAT_PAD on In3.Cu: filled area")]
        self.assertEqual(len(region), 1, verdict["notes"])
        literal = [note for note in verdict["notes"] if note.startswith("for comparison only (N-023e)")]
        self.assertEqual(len(literal), 1, verdict["notes"])
        self.assertIn("1 via(s) of other nets on or beside the supply region(s) of /VBAT_PAD", literal[0])
        # no rules.json was handed over: the widths for the necks come from the input's own project
        self.assertTrue(any(note.startswith("the caller gave no rules.json") for note in verdict["notes"]), verdict["notes"])
        self.assertEqual(verdict["rails"]["necks"]["no_current"], [], "every region of the H743 has a current")
        self.assertNotIn("_filled_model", before, "the caller's check result is left as it was")
        # the same via in a region that is narrower than the via's antipad and two webs of the zone's minimum width
        verdict, via = self.judge_a_via_at(fills["/3V3_MCU"].representative_point(), "narrow", before)
        found = [b["detail"] for b in verdict["breaks"] if b["rule"] == "HR-SI-08" and b["check"] == "rails one piece"]
        self.assertEqual(len(found), 1, verdict["breaks"])
        self.assertIn("the region of /3V3_MCU on In3.Cu: pieces 1 -> 2", found[0])
        self.assertIn(via.uuid, verdict["culprit_items"])


@unittest.skipIf(QUICK, "calls KiCad")
class AStarvedPadThatNothingAtItExplains(unittest.TestCase):
    """B-314, with KiCad's own fill and check. The case as it was measured on 2026-12-01: public_devobordo inside
    `pcbx route --backend freerouting` - fixtures/b/devobordo_starved/before is the board the engine handed to the
    backend, candidate/ what the gate had left of Freerouting's result after its first round (113 new items on 15
    nets). KiCad calls pad J5.13 starved on B.Cu ('4 spokes connected to isolated island') where the input has ONE
    such finding, at another pad; the fill of GND within 2 mm of J5.13 is the same on both boards. Asked item by
    item, KiCad feeds the pad again without one new track of GPIO27/ADC1 2.65 mm away. The gate named nothing and
    threw the whole result away; now the nearest new copper of another net goes and the rest is adopted."""

    FIXTURE = Path(__file__).resolve().parent / "fixtures" / "b" / "devobordo_starved"
    NAME = "devboard.kicad_pcb"
    NET = "GPIO27{slash}ADC1"

    def setUp(self):
        self.work = TMP / f"starved_{uuid.uuid4().hex[:8]}"
        shutil.copytree(self.FIXTURE / "before", self.work / "in")
        self.before = self.work / "in" / self.NAME
        kicad.copy_project_context(self.work / "in", self.work / "candidate", self.before.stem, with_schematic=False)
        self.candidate = self.work / "candidate" / self.NAME
        shutil.copyfile(self.FIXTURE / "candidate" / self.NAME, self.candidate)
        had = {item.uuid for item in list(Board.load(self.before).tracks) + list(Board.load(self.before).vias)}
        board = Board.load(self.candidate)
        self.new_items = {"tracks": [track.uuid for track in board.tracks if track.uuid not in had],
                          "vias": [via.uuid for via in board.vias if via.uuid not in had]}
        # the track KiCad pointed at when it was asked item by item: 16.8 mm on B.Cu, 2.65 mm from the pad
        self.the_track = next(track.uuid for track in board.tracks if track.uuid not in had and track.net == self.NET
                              and track.layer == "B.Cu" and track.length > 15.0)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_the_nearest_new_copper_goes_and_the_rest_of_the_result_is_adopted(self):
        self.assertEqual(len(self.new_items["tracks"]) + len(self.new_items["vias"]), 113)
        before = _adopt.before_state(self.before, self.work)
        self.assertEqual(before["errors_by_type"].get("starved_thermal"), 1, "the input's own, at another pad")
        # the board has a crystal, and the candidate has copper of two other nets under it (the test below); the
        # rules of this call name no crystal, so that the starved pad is seen alone - as it was measured
        saved = _adopt.salvage(self.before, self.candidate, self.new_items, [], None, work=self.work / "adopt",
                               rounds=3, before=before, rules={"crystals": [], "ground_nets": []})
        first = saved["history"][0]
        self.assertEqual(first["breaks"], ["HR-OUT-03 no new DRC error: starved_thermal 1 -> 2"])
        self.assertEqual(first["culprits"], [self.NET], "the pad that was starved on the input names nothing")
        self.assertTrue(saved["ok"], saved["history"])
        # one connection of one net goes - the piece from pad to pad that the named copper belongs to
        self.assertEqual((saved["rounds"], saved["stripped_nets"], saved["stripped_items"]), (1, [self.NET], 10))
        self.assertEqual(saved["verdict"]["after"]["errors_by_type"].get("starved_thermal"), 1)
        kept = set(saved["new_items"]["tracks"]) | set(saved["new_items"]["vias"])
        self.assertEqual(len(kept), 103)
        self.assertNotIn(self.the_track, kept)

    def test_with_the_crystal_of_the_board_the_copper_under_it_goes_before_kicad_is_asked(self):
        """B-314 (3), HR-SI-06 on a real board. The input came from the engine without its schematic; pcbx.classify
        finds the crystal Y1 (XIN, Net-(R5-Pad1)) from the board alone. Freerouting laid GPIO13 and GPIO14 under it:
        their two connections go before the first check, then the starved pad is cured as above (measured
        2026-12-02: 17 + 10 items of 3 nets off, 86 kept, 58 -> 47 open)."""
        found, source = _adopt._crystals(self.before, Board.load(self.candidate), None)
        self.assertEqual(([ref for ref, _area, _allowed in found], source),
                         (["Y1"], "pcbx.classify of the input's project"))
        self.assertEqual(found[0][2], {"XIN", "Net-(R5-Pad1)", "GND", ""})
        before = _adopt.before_state(self.before, self.work)
        saved = _adopt.salvage(self.before, self.candidate, self.new_items, [], None, work=self.work / "adopt",
                               rounds=3, before=before)
        self.assertEqual([entry["round"] for entry in saved["history"]], ["before the first check", 0, 1])
        self.assertEqual(saved["history"][0]["breaks"],
                         ["HR-SI-06 crystals: 3 new track(s) and 0 new via(s) of 2 other net(s) under Y1: GPIO13, GPIO14"])
        self.assertEqual(saved["history"][1]["culprits"], [self.NET])
        self.assertTrue(saved["ok"], saved["history"])
        self.assertEqual((saved["stripped_nets"], saved["stripped_items"]), (["GPIO13", "GPIO14", self.NET], 27))
        self.assertEqual(len(saved["new_items"]["tracks"]) + len(saved["new_items"]["vias"]), 86)
        self.assertEqual((before["unconnected"], saved["verdict"]["after"]["unconnected"]), (58, 47))
        self.assertEqual(saved["verdict"]["crystals"], {"checked": ["Y1"], "from": "pcbx.classify of the input's project",
                                                        "items_under": 0})


@unittest.skipIf(QUICK, "calls KiCad")
class APourCutInTwo(unittest.TestCase):
    """B-314, with KiCad's own fill and check, on the two-layer synthetic row. The input - the row plus a GND via
    beside R3.2 - has its GND pads J1.2 and R3.2 joined by the pour on B.Cu. The "router" lays MID from R2.2 to
    TP1.1 with a stretch on B.Cu across the whole pour at x = 123: the pour falls in two. It also lays Net-(D1-A)
    from R1.2 to D1.2 with a stretch on B.Cu inside the part that was cut off - a bystander: in that part's moat,
    not between the two parts.

    Measured 2026-12-02 (tmp/builder-b/exp_fence_synth.py): the gate before B-314 named the six items on B.Cu in
    the moat (2 nets), took both connections off and had nothing left - the whole result was thrown away. With
    the fence only the track across the pour is named: MID's connection goes, KiCad's next fill joins the pour
    again, and Net-(D1-A) is adopted (8 -> 7 open)."""

    NAME = "synth_led_2layer.kicad_pcb"

    def setUp(self):
        self.work = TMP / f"fence_{uuid.uuid4().hex[:8]}"
        (self.work / "before").mkdir(parents=True)
        kicad.copy_project_context(SYNTH.parent, self.work / "before", SYNTH.stem, with_schematic=False)
        board = Board.load(SYNTH)
        board.seed_uuids(1)
        board.add_track("GND", "F.Cu", (129.0, 96.0), (131.0, 96.0), 0.2)
        board.add_via("GND", (131.0, 96.0), 0.6, 0.3)
        self.before = board.save(self.work / "before" / self.NAME)
        self.across = board.add_track("MID", "B.Cu", (123.0, 108.5), (123.0, 81.5), 0.2)
        self.mid = [board.add_track("MID", "F.Cu", (119.0, 96.0), (121.0, 98.0), 0.2),
                    board.add_track("MID", "F.Cu", (121.0, 98.0), (121.0, 108.5), 0.2),
                    board.add_track("MID", "F.Cu", (121.0, 108.5), (123.0, 108.5), 0.2),
                    board.add_via("MID", (123.0, 108.5), 0.6, 0.3),
                    self.across,
                    board.add_via("MID", (123.0, 81.5), 0.6, 0.3),
                    board.add_track("MID", "F.Cu", (123.0, 81.5), (135.0, 81.5), 0.2),
                    board.add_track("MID", "F.Cu", (135.0, 81.5), (136.0, 82.5), 0.2),
                    board.add_track("MID", "F.Cu", (136.0, 82.5), (136.0, 102.0), 0.2),
                    board.add_track("MID", "F.Cu", (136.0, 102.0), (134.0, 104.0), 0.2)]
        self.bystander = [board.add_track("Net-(D1-A)", "F.Cu", (119.0, 88.0), (119.0, 86.0), 0.2),
                          board.add_track("Net-(D1-A)", "F.Cu", (119.0, 86.0), (125.0, 86.0), 0.2),
                          board.add_via("Net-(D1-A)", (125.0, 86.0), 0.6, 0.3),
                          board.add_track("Net-(D1-A)", "B.Cu", (125.0, 86.0), (131.0, 86.0), 0.2),
                          board.add_via("Net-(D1-A)", (131.0, 86.0), 0.6, 0.3),
                          board.add_track("Net-(D1-A)", "F.Cu", (131.0, 86.0), (131.0, 88.0), 0.2),
                          board.add_track("Net-(D1-A)", "F.Cu", (131.0, 88.0), (129.0, 88.0), 0.2)]
        (self.work / "candidate").mkdir()
        kicad.copy_project_context(SYNTH.parent, self.work / "candidate", SYNTH.stem, with_schematic=False)
        self.candidate = board.save(self.work / "candidate" / self.NAME)
        laid = self.mid + self.bystander
        self.new_items = {"tracks": [item.uuid for item in laid if hasattr(item, "start")],
                          "vias": [item.uuid for item in laid if not hasattr(item, "start")]}
        # what stands in the moat of the part that was cut off: everything of the two connections that is on B.Cu
        self.in_the_moat = {item.uuid for item in laid if "B.Cu" in item.layers}

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_the_judge_names_the_track_across_the_pour_and_keeps_the_rest_of_the_moat_apart(self):
        before = _adopt.before_state(self.before, self.work)
        self.assertEqual((before["unconnected"], before["unconnected_by_net"]["GND"]), (8, 2))
        verdict = _adopt.judge(self.before, self.candidate, [], self.new_items, None, work=self.work / "judge",
                               before=before)
        self.assertEqual([(entry["rule"], entry["detail"]) for entry in verdict["breaks"]],
                         [("HR-OUT-02", "1 net(s) with more open connections: GND 2 -> 3")])
        self.assertEqual(verdict["culprit_items"], [self.across.uuid])
        self.assertEqual(verdict["culprits"], ["MID"])
        self.assertEqual(set(verdict["moat_items"]), self.in_the_moat - {self.across.uuid})
        self.assertEqual(len(verdict["moat_items"]), 5)
        # the blame as it was before B-314: all six, of both nets
        wide = _adopt.judge(self.before, self.candidate, [], self.new_items, None, work=self.work / "judge_wide",
                            before=before, fence=False)
        self.assertEqual(set(wide["culprit_items"]), self.in_the_moat)
        self.assertEqual((wide["culprits"], wide["moat_items"]), (["MID", "Net-(D1-A)"], []))

    def test_only_the_connection_across_the_pour_goes_and_the_pour_closes_again(self):
        before = _adopt.before_state(self.before, self.work)
        lines = []
        saved = _adopt.salvage(self.before, self.candidate, self.new_items, [], None, work=self.work / "adopt",
                               rounds=4, before=before, log=lines.append)
        self.assertTrue(saved["ok"], saved["history"])
        self.assertEqual((saved["rounds"], saved["stripped_nets"], saved["stripped_items"]), (1, ["MID"], 10))
        self.assertEqual(set(saved["new_items"]["tracks"]) | set(saved["new_items"]["vias"]),
                         {item.uuid for item in self.bystander})
        after = saved["verdict"]
        self.assertEqual((after["after"]["unconnected"], after["nets_open_after"].get("GND")), (7, 2))
        self.assertNotIn("Net-(D1-A)", after["nets_open_after"])
        self.assertTrue(any("5 more new item(s) in their moats stay for now" in line for line in lines), lines)


@unittest.skipIf(QUICK, "calls KiCad")
class UnderACrystal(unittest.TestCase):
    """B-314 (3), HR-SI-06, through the gate with KiCad. The two-layer synthetic row has no crystal; the rules of
    the call name D1 as one (its nets: Net-(D1-A); ground: GND) - the gate takes the crystals from the caller's
    rules when they are there. The "router" lays MID from R2.2 to R3.1 with a stretch on B.Cu that runs under D1,
    and Net-(D1-A) from R1.2 to D1.2 - the part's own net, which may be there.
    Before B-314 the gate adopted both and the judge refused the board for HR-SI-06 (measured on the twelve raw
    boards of external_k300_v2: 95 findings on 7 of the 12 adopted boards)."""

    NAME = "synth_led_2layer.kicad_pcb"
    RULES = {"crystals": [{"ref": "D1", "nets": ["Net-(D1-A)"]}], "ground_nets": ["GND"]}

    def setUp(self):
        self.work = TMP / f"crystal_{uuid.uuid4().hex[:8]}"
        shutil.copytree(SYNTH.parent, self.work / "in")
        self.before = self.work / "in" / self.NAME
        board = Board.load(self.before)
        board.seed_uuids(1)
        self.under = board.add_track("MID", "B.Cu", (123.0, 88.0), (133.0, 88.0), 0.2)
        self.mid = [board.add_track("MID", "F.Cu", (119.0, 96.0), (121.0, 94.0), 0.2),
                    board.add_via("MID", (121.0, 94.0), 0.6, 0.3),
                    board.add_track("MID", "B.Cu", (121.0, 94.0), (123.0, 88.0), 0.2),
                    self.under,
                    board.add_via("MID", (133.0, 88.0), 0.6, 0.3),
                    board.add_track("MID", "F.Cu", (133.0, 88.0), (133.0, 99.0), 0.2),
                    board.add_track("MID", "F.Cu", (133.0, 99.0), (127.0, 99.0), 0.2),
                    board.add_track("MID", "F.Cu", (127.0, 99.0), (127.0, 96.0), 0.2)]
        self.own = [board.add_track("Net-(D1-A)", "F.Cu", (119.0, 88.0), (119.0, 86.0), 0.2),
                    board.add_track("Net-(D1-A)", "F.Cu", (119.0, 86.0), (129.0, 86.0), 0.2),
                    board.add_track("Net-(D1-A)", "F.Cu", (129.0, 86.0), (129.0, 88.0), 0.2)]
        (self.work / "candidate").mkdir()
        kicad.copy_project_context(self.work / "in", self.work / "candidate", self.before.stem, with_schematic=False)
        self.candidate = board.save(self.work / "candidate" / self.NAME)
        laid = self.mid + self.own
        self.new_items = {"tracks": [item.uuid for item in laid if hasattr(item, "start")],
                          "vias": [item.uuid for item in laid if not hasattr(item, "start")]}
        area = board.fp("D1").courtyard().buffer(0.2)
        self.assertGreater(LineString([self.under.start, self.under.end]).intersection(area).length, 1.0)
        self.assertGreater(LineString([self.own[2].start, self.own[2].end]).intersection(area).length, 0.1,
                           "the part's own net does run inside the area")

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_the_connection_under_the_crystal_goes_before_kicad_is_asked_and_the_rest_is_adopted(self):
        before = _adopt.before_state(self.before, self.work)
        saved = _adopt.salvage(self.before, self.candidate, self.new_items, [], None, work=self.work / "adopt",
                               rounds=3, before=before, rules=self.RULES)
        first = saved["history"][0]
        self.assertEqual(first["round"], "before the first check")
        self.assertEqual(first["breaks"],
                         ["HR-SI-06 crystals: 1 new track(s) and 0 new via(s) of 1 other net(s) under D1: MID"])
        self.assertTrue(saved["ok"], saved["history"])
        self.assertEqual((saved["rounds"], saved["stripped_nets"], saved["stripped_items"]), (1, ["MID"], 8))
        self.assertEqual(set(saved["new_items"]["tracks"]), {item.uuid for item in self.own})
        self.assertEqual(saved["verdict"]["crystals"], {"checked": ["D1"], "from": "the rules of the call",
                                                        "items_under": 0})
        self.assertEqual((before["unconnected"], saved["verdict"]["after"]["unconnected"]), (9, 8))

    def test_judge_alone_refuses_it_and_names_the_track(self):
        """The rule holds on every way into the gate, not only where salvage() runs its fast check first."""
        verdict = _adopt.judge(self.before, self.candidate, [], self.new_items, None, work=self.work / "judge",
                               rules=self.RULES)
        self.assertEqual([(entry["rule"], entry["check"]) for entry in verdict["breaks"]], [("HR-SI-06", "crystals")])
        self.assertEqual(verdict["culprit_items"], [self.under.uuid])
        self.assertTrue(verdict["salvageable"])
        # without a crystal in the rules and none found by pcbx.classify, the same board passes
        free = _adopt.judge(self.before, self.candidate, [], self.new_items, None, work=self.work / "judge_free")
        self.assertTrue(free["ok"], free["breaks"])
        self.assertEqual(free["crystals"]["checked"], [])


class TheEnginesOwnQuestion(unittest.TestCase):
    """B-318 (1), behind the switch L-702 (pcbx.improve): a board that passes the adoption gate is put to the
    judgement the engine makes at the end, and what that names of the ROUTER'S copper goes at adoption, piece by
    piece - not after the own router has laid more on top (K-301: royalblue54l_feather 49 -> 108 open connections
    in one take-off of 427 items). The gate's own check, the strip and the clock are stand-ins here; KiCad is not
    needed."""

    def gate(self, answers, deadline=None, rounds=6, check_s=10.0, ask_s=30.0, new=6, switch=True, fails=0,
             known_s=0.0):
        """salvage() with a clock. Every check of the gate takes `check_s`; the first `fails` of them name t1, the
        others pass. The engine's judge takes `ask_s` (a list: one value per ask) and gives `answers` one after the
        other, the last one again and again: a list of breaks, or an exception to raise. `known_s`: what the
        callable says one judgement took so far (`ask.seconds`). The candidate has the new tracks t1 ... t<new>."""
        clock = {"now": 0.0}
        calls = {"checks": 0, "asks": [], "stripped": [], "whole_nets": []}
        times = list(ask_s) if isinstance(ask_s, (list, tuple)) else [ask_s]

        def judge(before_path, current, protected, items, layer_plan, work=None, before=None,
                  check_manufacturing=True, rules=None):
            calls["checks"] += 1
            clock["now"] += check_s
            if calls["checks"] <= fails:
                return {"ok": False, "salvageable": True, "culprits": ["N1"], "culprit_items": ["t1"], "moat_items": [],
                        "breaks": [{"rule": "HR-OUT-03", "check": "drc", "detail": "a new error"}],
                        "after": {"unconnected": 3, "errors_by_type": {"clearance": 1}}}
            return {"ok": True, "salvageable": True, "culprits": [], "culprit_items": [], "breaks": [],
                    "after": {"unconnected": 3, "errors_by_type": {}}}

        def strip(current, out_path, items, culprit_items, whole_nets=False):
            calls["stripped"].append(sorted(culprit_items))
            calls["whole_nets"].append(whole_nets)
            gone = set(culprit_items)
            return {"nets": sorted({"N" + uuid[1:] for uuid in gone}), "removed": len(gone & set(items["tracks"])),
                    "tracks": [uuid for uuid in items["tracks"] if uuid not in gone], "vias": []}

        def ask(candidate, items):
            index = min(len(calls["asks"]), len(answers) - 1)
            calls["asks"].append((Path(candidate).parent.name, sorted(items["tracks"])))
            clock["now"] += times[min(len(calls["asks"]), len(times)) - 1]
            answer = answers[index]
            if isinstance(answer, Exception):
                raise answer
            return {"ok": not answer, "breaks": answer}

        ask.seconds = known_s
        originals = (_adopt.judge, _adopt.strip, _adopt._now, _adopt.precheck)
        _adopt.judge, _adopt.strip, _adopt._now = judge, strip, lambda: clock["now"]
        _adopt.precheck = lambda *arguments, **more: {"breaks": [], "culprit_items": [], "culprits": []}
        had = os.environ.get("PCBX_TRY")
        off = contextlib.ExitStack()
        if switch:
            os.environ["PCBX_TRY"] = _adopt.SWITCH
        else:
            off.enter_context(the_switch_off())               # B-378: off also where the tree keeps the switch
        folder = TMP / f"ask_{uuid.uuid4().hex[:8]}"
        try:
            (folder / "in").mkdir(parents=True)
            (folder / "in" / "b.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
            saved = _adopt.salvage(folder / "in" / "b.kicad_pcb", folder / "in" / "b.kicad_pcb",
                                   {"tracks": [f"t{index + 1}" for index in range(new)], "vias": []},
                                   work=folder / "work", rounds=rounds, before={"seconds": 4.0}, deadline=deadline,
                                   ask=ask)
        finally:
            _adopt.judge, _adopt.strip, _adopt._now, _adopt.precheck = originals
            off.close()
            if had is None:
                os.environ.pop("PCBX_TRY", None)
            else:
                os.environ["PCBX_TRY"] = had
            shutil.rmtree(folder, ignore_errors=True)
        return saved, calls

    NECK = {"rule": "HR-PWR-01", "findings": 2, "detail": "GND fill at pad U2.2 on F.Cu: 0.561 mm for 3.54 A",
            "uuids": ["t2", "t5", "engine-1"]}                # two items of the router and one of the engine's own
    FLAGS = {"rule": "HR-MFG-04", "findings": 6, "detail": "6 pad(s) without their teardrop flag", "uuids": ["t3", "t4"]}
    WIDTH = {"rule": "HR-PWR-01", "findings": 1, "detail": "+5V on F.Cu: 0.2 mm for 2 A", "uuids": ["engine-7"]}

    def test_with_the_switch_off_the_engines_judge_is_never_asked(self):
        saved, calls = self.gate([[self.NECK]], switch=False)
        self.assertEqual((calls["checks"], calls["asks"], calls["stripped"]), (1, [], []))
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["asked"], [])
        self.assertEqual(len(saved["new_items"]["tracks"]), 6)

    def test_what_it_names_of_the_routers_copper_goes_piece_by_piece_and_the_gate_checks_again(self):
        saved, calls = self.gate([[self.NECK, self.FLAGS, self.WIDTH], []])
        # check, ask (names t2 and t5), strip, check, ask (accepts): adopted without those two pieces
        self.assertEqual(calls["checks"], 2)
        self.assertEqual(calls["stripped"], [["t2", "t5"]], "only what the judge names of the router's copper: not "
                         "the engine's own item, and nothing for the teardrop flags the engine sets itself")
        self.assertEqual(calls["whole_nets"], [False], "the piece, never the whole net")
        self.assertEqual([entry[1] for entry in calls["asks"]],
                         [["t1", "t2", "t3", "t4", "t5", "t6"], ["t1", "t3", "t4", "t6"]],
                         "the second ask is about the board without the pieces")
        self.assertEqual(calls["asks"][1][0], "stripped_1", "... the board the gate wrote after the strip")
        self.assertTrue(saved["ok"])
        self.assertEqual((saved["new_items"]["tracks"], saved["stripped_items"], saved["stripped_nets"]),
                         (["t1", "t3", "t4", "t6"], 2, ["N2", "N5"]))
        first, second = saved["asked"]
        self.assertEqual((first["asked"], first["ok"], first["named_items"], first["taken_off"], first["removed"]),
                         (True, False, 2, True, 2))
        self.assertIn("HR-PWR-01 (2)", first["breaks"][0])
        self.assertIn("names 2 item(s) of the router's copper", first["breaks"][0])
        self.assertEqual(len(first["left"]), 1, "the break that names only copper of the engine is left to the engine")
        self.assertIn("+5V on F.Cu", first["left"][0])
        self.assertEqual((second["ok"], second["named_items"], second["taken_off"]), (True, 0, False))
        self.assertEqual(saved["rounds"], 1, "one more round of the gate, as for a break of its own")
        note = _adopt.asked_note(saved["asked"])
        self.assertIn("asked 2 time(s)", note)
        self.assertIn("2 new item(s) went for what it named", note)
        self.assertIn("in the end it accepts the board", note)

    def test_it_is_asked_only_about_a_board_that_passes_the_gate(self):
        saved, calls = self.gate([[]], fails=2)
        self.assertEqual(calls["checks"], 3)
        self.assertEqual(len(calls["asks"]), 1, "two failing rounds are the gate's own affair")
        self.assertEqual(calls["asks"][0][0], "stripped_2")
        self.assertEqual([entry["round"] for entry in saved["asked"]], [2])
        self.assertTrue(saved["ok"])

    def test_it_is_asked_at_most_ASKS_times_and_the_board_is_adopted_as_the_gate_passed_it(self):
        again = [[dict(self.NECK, uuids=[f"t{number}"])] for number in range(1, 7)]
        saved, calls = self.gate(again)
        self.assertEqual(len(calls["asks"]), _adopt.ASKS)
        self.assertEqual(calls["stripped"], [["t1"], ["t2"], ["t3"]])
        self.assertEqual(calls["checks"], _adopt.ASKS + 1, "what is left after the last strip is checked by the gate")
        self.assertTrue(saved["ok"], "the gate's own verdict decides; the engine's last judgement is still to come")
        self.assertEqual(saved["new_items"]["tracks"], ["t4", "t5", "t6"])
        self.assertIn("was not put to it again", _adopt.asked_note(saved["asked"]))

    def test_no_ask_without_the_time_for_the_answer_and_one_more_check(self):
        # a check takes 10 s; before the first answer a judgement is taken to last ASK_FIRST * 10 = 30 s:
        # 1.15 * (30 + 10) + 4 = 50 s must be left after the first check
        saved, calls = self.gate([[self.NECK]], deadline=10.0 + 49.0)
        self.assertEqual((calls["checks"], calls["asks"], calls["stripped"]), (1, [], []))
        self.assertTrue(saved["ok"])
        self.assertFalse(saved["out_of_time"], "the gate's own check was made in time")
        self.assertEqual([(entry["asked"], entry["round"]) for entry in saved["asked"]], [(False, 0)])
        self.assertIn("no time", saved["asked"][0]["why"])
        self.assertIn("not asked in round 0", _adopt.asked_note(saved["asked"]))
        saved, calls = self.gate([[self.NECK], []], deadline=10.0 + 51.0)
        self.assertEqual(len(calls["asks"]), 1, "with 51 s left it is asked; the second ask does not fit any more")
        self.assertEqual(calls["stripped"], [["t2", "t5"]])
        self.assertTrue(saved["ok"])

    def test_the_engines_own_word_for_its_judgement_counts_before_the_first_answer(self):
        # the engine says its longest judgement of this board took 98 s - with the router's copper on it one is taken
        # to last ASK_GROWTH times that: 1.15 * (1.3 * 98 + 10) + 4 = 162.0 s must be left (by the gate's own guess,
        # ASK_FIRST * 10 s, 50 s would do)
        saved, calls = self.gate([[self.NECK]], deadline=10.0 + 161.0, known_s=98.0)
        self.assertEqual(calls["asks"], [])
        self.assertIn("is taken to last 127 s", saved["asked"][0]["why"])
        saved, calls = self.gate([[]], deadline=10.0 + 163.0, known_s=98.0, ask_s=98.0)
        self.assertEqual(len(calls["asks"]), 1)

    def test_copper_named_too_late_stays_and_the_board_is_adopted_as_it_passed(self):
        # the answer takes 100 s where 30 s were expected: 13.5 s for one more check are not left after it
        saved, calls = self.gate([[self.NECK]], deadline=10.0 + 105.0, ask_s=100.0)
        self.assertEqual((calls["checks"], len(calls["asks"]), calls["stripped"]), (1, 1, []))
        self.assertTrue(saved["ok"])
        self.assertEqual(len(saved["new_items"]["tracks"]), 6, "nothing is taken off that cannot be checked again")
        entry = saved["asked"][0]
        self.assertEqual((entry["named_items"], entry["taken_off"]), (2, False))
        self.assertIn("no time left to check the board without it", entry["why"])
        self.assertIn("2 item(s) it names stay", _adopt.asked_note(saved["asked"]))

    def test_a_judge_that_raises_changes_nothing_and_is_not_asked_again(self):
        saved, calls = self.gate([RuntimeError("KiCad could not fill the board")])
        self.assertEqual((calls["checks"], len(calls["asks"]), calls["stripped"]), (1, 1, []))
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["asked"][0]["ok"], None)
        self.assertIn("RuntimeError: KiCad could not fill the board", saved["asked"][0]["why"])
        self.assertIn("it could not answer", _adopt.asked_note(saved["asked"]))

    def test_breaks_that_name_none_of_the_routers_copper_are_left_to_the_engine(self):
        saved, calls = self.gate([[self.WIDTH, self.FLAGS, {"rule": "HR-OUT-02", "detail": "GND 0 -> 4"}]])
        self.assertEqual((calls["checks"], len(calls["asks"]), calls["stripped"]), (1, 1, []))
        self.assertTrue(saved["ok"])
        entry = saved["asked"][0]
        self.assertEqual((entry["ok"], entry["named_items"], len(entry["left"])), (False, 0, 2))
        self.assertIn("names nothing of the router's copper - 2 break(s) are the engine's own",
                      _adopt.asked_note(saved["asked"]))

    def test_when_the_judge_names_all_that_is_left_nothing_is_adopted(self):
        saved, calls = self.gate([[dict(self.NECK, uuids=["t1", "t2"])]], new=2)
        self.assertFalse(saved["ok"])
        self.assertEqual(saved["history"][-1]["breaks"], ["nothing of the result is left"])

    def test_the_reading_of_the_verdict(self):
        items = {"tracks": ["t1", "t2"], "vias": ["v1"]}
        verdict = {"ok": False, "breaks": [dict(self.NECK, uuids=["t2", "v1", "x"]), self.FLAGS,
                                           {"rule": "HR-SI-02", "findings": 1, "detail": "CLK: 3.8 mm without reference"}]}
        answer = _adopt.engine_names(lambda candidate, new: verdict, "b.kicad_pcb", items)
        self.assertEqual((answer["ok"], answer["items"], answer["error"]), (False, ["t2", "v1"], None))
        self.assertEqual(len(answer["breaks"]), 1)
        self.assertEqual(answer["apart"], ["HR-MFG-04 (6)"], "what is not acted on is still told")
        self.assertEqual(answer["left"], ["HR-SI-02 (1): CLK: 3.8 mm without reference"])
        seen = {}

        def ask(candidate, new):
            seen.update(candidate=candidate, new=new)
            return {"ok": True, "breaks": []}

        answer = _adopt.engine_names(ask, "folder/b.kicad_pcb", items)
        self.assertEqual((answer["ok"], answer["items"], answer["breaks"], answer["left"]), (True, [], [], []))
        self.assertEqual(seen["candidate"], Path("folder/b.kicad_pcb"))
        self.assertEqual(seen["new"], {"tracks": ["t1", "t2"], "vias": ["v1"]})
        self.assertIsNot(seen["new"]["tracks"], items["tracks"], "the judge gets lists of its own")

    def test_the_engines_own_choice_is_taken_when_the_verdict_carries_it(self):
        """BUILDER-A's side of the interface: `take_off` - among the uuids asked about, what the engine's own take-off
        would take for this refusal (of the 99 takers of a lost plane only the largest, until the area is back)."""
        items = {"tracks": ["t1", "t2", "t3", "t4"], "vias": ["v1"]}
        takers = {"rule": "HR-SI-01", "findings": 4, "detail": "/XIN 3.2 mm on F.Cu (the plane beside it is no ground plane)",
                  "uuids": ["t1", "t2", "t3", "t4", "v1"]}
        verdict = {"ok": False, "breaks": [takers, self.WIDTH, self.FLAGS], "take_off": ["t4", "v1", "engine-1", "zz"]}
        answer = _adopt.engine_names(lambda candidate, new: verdict, "b.kicad_pcb", items)
        self.assertEqual(answer["items"], ["t4", "v1"], "the engine's choice, and of it only the router's copper")
        self.assertEqual(answer["by"], "the engine's take-off")
        self.assertEqual(len(answer["breaks"]), 1)
        self.assertIn("HR-SI-01 (4)", answer["breaks"][0])
        self.assertEqual(len(answer["left"]), 1, "the width of the engine's own track")
        # an empty choice: the engine would take nothing of what it was asked about
        answer = _adopt.engine_names(lambda candidate, new: dict(verdict, take_off=[]), "b.kicad_pcb", items)
        self.assertEqual((answer["items"], answer["breaks"], len(answer["left"])), ([], [], 2))
        # without the key: every item the breaks name, the flags apart
        plain = {"ok": False, "breaks": [takers, self.FLAGS]}
        answer = _adopt.engine_names(lambda candidate, new: plain, "b.kicad_pcb", items)
        self.assertEqual((answer["items"], answer["by"]), (["t1", "t2", "t3", "t4", "v1"], "the copper the breaks name"))
        saved, calls = self.gate([[dict(takers, uuids=["t1", "t2", "t3"])], []])
        self.assertEqual(calls["stripped"], [["t1", "t2", "t3"]])
        self.assertEqual(saved["asked"][0]["by"], "the copper the breaks name")

    def test_a_board_refused_for_the_teardrop_flags_alone_is_adopted_and_the_note_says_so(self):
        saved, calls = self.gate([[self.FLAGS]])
        self.assertEqual((calls["checks"], len(calls["asks"]), calls["stripped"]), (1, 1, []))
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["asked"][0]["apart"], ["HR-MFG-04 (6)"])
        note = _adopt.asked_note(saved["asked"])
        self.assertIn("names nothing but HR-MFG-04 (6)", note)
        self.assertNotIn("accepts the board", note)

    def test_the_time_kept_back_for_the_asks(self):
        ask = lambda candidate, new: {}                       # noqa: E731
        had = os.environ.get("PCBX_TRY")
        try:
            with the_switch_off():                            # B-378: off also where the tree keeps the switch
                self.assertEqual(_adopt.reserve_with_asks(ask, 120.0, 10.0, 1800.0), 120.0, "switch off: as before")
            os.environ["PCBX_TRY"] = _adopt.SWITCH
            self.assertEqual(_adopt.reserve_with_asks(None, 120.0, 10.0, 1800.0), 120.0, "no question: as before")
            # one answer of 9 checks of the input and the round after it (3 checks): + 120 s
            self.assertAlmostEqual(_adopt.reserve_with_asks(ask, 120.0, 10.0, 1800.0), 240.0)
            ask.seconds = 100.0                               # the engine's own word: + 1.3 * 100 + 30 s
            self.assertAlmostEqual(_adopt.reserve_with_asks(ask, 120.0, 10.0, 1800.0), 280.0)
            self.assertAlmostEqual(_adopt.reserve_with_asks(ask, 120.0, 10.0, 600.0), 180.0,
                                   msg="never more than a tenth of the limit on top")
        finally:
            if had is None:
                os.environ.pop("PCBX_TRY", None)
            else:
                os.environ["PCBX_TRY"] = had

class GuardsInTheRoutersCopy(unittest.TestCase):
    """B-318 (3), behind the switch L-702, with KiCad's fill of the input. What a router is to keep clear of is put
    into ITS COPY as locked guard tracks of a ground net (a keep-out of the DSN is not kept by Freerouting or
    fastroute, ROUTER_SURVEY finding 4): under the fast tracks that are on the board already - on their reference
    layer, where the fill has ground under them - and round a crystal on every layer. The two-layer synthetic row:
    the "engine" has laid MID from R2.2 to R3.1 on F.Cu (the rules call it high_speed; B.Cu, the ground pour, is
    F.Cu's reference in the layer plan), and the rules of the call name D1 as a crystal."""

    NAME = "synth_led_2layer.kicad_pcb"
    RULES = {"crystals": [{"ref": "D1", "nets": ["Net-(D1-A)"]}], "ground_nets": ["GND"],
             "nets": {"MID": {"class": "high_speed", "clearance_mm": 0.2}, "GND": {"class": "gnd", "clearance_mm": 0.2},
                      "+9V": {"class": "power_rail"}, "Net-(D1-A)": {"class": "slow_digital"}}}
    PLAN = {"layers": [{"name": "F.Cu", "role": "signal", "reference": "B.Cu"}, {"name": "B.Cu", "role": "mixed"}]}

    @classmethod
    def setUpClass(cls):
        cls.work = TMP / f"guards_{uuid.uuid4().hex[:8]}"
        shutil.copytree(SYNTH.parent, cls.work / "in")
        source = cls.work / "in" / cls.NAME
        board = Board.load(source)
        board.seed_uuids(1)
        cls.fast = board.add_track("MID", "F.Cu", (119.0, 96.0), (127.0, 96.0), 0.25)
        (cls.work / "given").mkdir()
        kicad.copy_project_context(cls.work / "in", cls.work / "given", source.stem, with_schematic=False)
        cls.given = board.save(cls.work / "given" / cls.NAME)
        cls.before = _adopt.before_state(cls.given, cls.work / "before")
        cls.filled = Board.load(cls.before["filled_board"])
        cls.had = os.environ.get("PCBX_TRY")
        os.environ["PCBX_TRY"] = _adopt.SWITCH
        cls.board = Board.load(cls.given)
        cls.guards = _adopt.keep_guards(cls.given, cls.board, cls.before["filled_board"], ["+9V"], cls.RULES, cls.PLAN)

    @classmethod
    def tearDownClass(cls):
        if cls.had is None:
            os.environ.pop("PCBX_TRY", None)
        else:
            os.environ["PCBX_TRY"] = cls.had
        shutil.rmtree(cls.work, ignore_errors=True)

    @staticmethod
    def body(guard):
        return LineString([guard["start"], guard["end"]]).buffer(guard["width"] / 2.0)

    def foreign(self, layer):
        """The copper of the nets that are not ground on a layer of the filled input."""
        shapes = [pad.polygon(layer) for pad in self.filled.pads() if pad.net != "GND" and pad.on_layer(layer)]
        shapes += [item.shape for item in list(self.filled.tracks) + list(self.filled.vias)
                   if item.net != "GND" and layer in item.layers]
        return [shape for shape in shapes if shape is not None and not shape.is_empty]

    def test_with_the_switch_off_there_is_no_guard(self):
        with the_switch_off():                                # B-378: off also where the tree keeps the switch;
            self.assertEqual(_adopt.keep_guards(self.given, self.board, self.before["filled_board"], ["+9V"],
                                                self.RULES, self.PLAN), [])        # (on again behind it, as the class set it)

    def test_the_ground_under_a_fast_track_is_held_by_a_guard_on_its_reference_layer(self):
        under = [guard for guard in self.guards if guard["pad"] == "the reference under MID"]
        self.assertTrue(under)
        self.assertEqual({(guard["net"], guard["layer"], guard["width"]) for guard in under}, {("GND", "B.Cu", 0.25)})
        fill = self.filled.copper_zones[0].fill("B.Cu")
        track = LineString([self.fast.start, self.fast.end])
        covered = sum(LineString([guard["start"], guard["end"]]).length for guard in under)
        self.assertGreater(covered, 0.9 * track.length, "the pour runs under the whole track on this board")
        for guard in under:
            self.assertTrue(fill.contains(self.body(guard)), "a guard lies in the ground copper of the input's fill")
            for end in (guard["start"], guard["end"]):
                self.assertLess(track.distance(Point(end)), 1e-3, "... and exactly under the fast track")

    def test_a_crystal_is_fenced_and_hatched_on_every_layer_clear_of_the_copper_of_other_nets(self):
        fence = [guard for guard in self.guards if guard["pad"] == "the crystal D1"]
        self.assertEqual({guard["layer"] for guard in fence}, {"F.Cu", "B.Cu"})
        self.assertEqual({guard["net"] for guard in fence}, {"GND"})
        area = self.board.fp("D1").courtyard().buffer(0.2)
        for guard in fence:
            self.assertTrue(area.buffer(1e-6).contains(self.body(guard)), "inside the area HR-SI-06 keeps free")
            for shape in self.foreign(guard["layer"]):
                self.assertGreaterEqual(self.body(guard).distance(shape), 0.2,
                                        "a guard keeps the clearance to the copper of other nets")
        # no track of another net can cross the area any more: every way through it meets a guard within less
        # than a track and its two clearances (the profiles' narrowest: 0.1 + 2 x 0.1 mm)
        from shapely.ops import unary_union
        blocked = unary_union([self.body(guard) for guard in fence if guard["layer"] == "B.Cu"])
        x0, y0, x1, y1 = area.bounds
        for step in range(1, 20):
            x = x0 + (x1 - x0) * step / 20.0
            crossing = LineString([(x, y0 - 1.0), (x, y1 + 1.0)])
            self.assertTrue(crossing.intersects(blocked), f"a vertical way through the area at x = {x:.2f} is open on B.Cu")

    def test_a_crystal_with_a_pad_the_router_has_to_reach_gets_no_fence(self):
        guards = _adopt.keep_guards(self.given, self.board, self.before["filled_board"], ["Net-(D1-A)"], self.RULES,
                                    self.PLAN)
        self.assertFalse([guard for guard in guards if guard["pad"].startswith("the crystal")])
        self.assertTrue([guard for guard in guards if guard["pad"] == "the reference under MID"])

    def test_no_guard_is_of_a_net_the_router_is_asked_for(self):
        """A router that is asked for GND lays GND copper itself: a GND guard could not be told from it."""
        self.assertEqual(_adopt.keep_guards(self.given, self.board, self.before["filled_board"], ["GND", "+9V"],
                                            self.RULES, self.PLAN), [])

    def test_a_guard_that_a_router_hands_back_is_not_laid(self):
        """The coordinator's accept point: not one guard is on the adopted board. A DSN router may write the fixed
        wires of the board into its session; what lies on a guard - its net, its layer, within its line - goes."""
        model = Board.load(self.given)
        model.seed_uuids(7)
        guard = next(guard for guard in self.guards if guard["pad"] == "the reference under MID")
        (x0, y0), (x1, y1) = guard["start"], guard["end"]
        middle = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
        back = [model.add_track("GND", "B.Cu", guard["start"], middle, guard["width"]),       # the guard, in two pieces
                model.add_track("GND", "B.Cu", middle, guard["end"], guard["width"])]
        real = [model.add_track("+9V", "F.Cu", (117.0, 88.0), (117.0, 96.0), 0.3),              # what the router laid
                model.add_track("GND", "B.Cu", (106.0, 99.0), (110.0, 99.0), 0.3),              # ground, but on no guard
                model.add_track("GND", "F.Cu", guard["start"], guard["end"], guard["width"])]   # the line, another layer
        items = {"tracks": [track.uuid for track in back + real], "vias": []}
        self.assertEqual(_common.without_guards(model, items, self.guards), 2)
        self.assertEqual(items["tracks"], [track.uuid for track in real])
        left = {track.uuid for track in model.tracks}
        self.assertFalse(left & {track.uuid for track in back})
        self.assertTrue({track.uuid for track in real} <= left)
        self.assertEqual(_common.without_guards(model, items, []), 0)

    def test_the_guards_exist_only_in_the_copy_the_router_gets(self):
        before = sha(self.given)
        copy, stats = _common.routing_copy(self.given, self.work / "copy", [], True, guards=self.guards)
        self.assertEqual(stats["guards"], len(self.guards))
        self.assertEqual(sha(self.given), before, "the board the backend was given is only read")
        copied = Board.load(copy)
        self.assertEqual(len(copied.tracks), len(self.board.tracks) + len(self.guards))
        new = [track for track in copied.tracks if track.net == "GND"]
        self.assertEqual(len(new), len(self.guards))
        self.assertTrue(all(track.locked for track in new), "locked: KiCad writes them into the DSN as fixed wires")


@unittest.skipIf(QUICK, "calls KiCad")
class TheAdoptedBoardHoldsNoGuard(unittest.TestCase):
    """B-318 (3), the coordinator's accept point of 2026-12-02 07:25: THE GUARDS EXIST ONLY IN THE COPY THE ROUTER
    GETS - not one of them is on the adopted board, and they change no net. One whole call of the DSN flow with the
    stand-in router on the board of GuardsInTheRoutersCopy: the "router" lays +9V from R1.1 to R2.1 and writes
    every guard it was shown into its session as well, the way a router lists the fixed wires of a board."""

    def test_one_call_with_the_stand_in_router(self):
        case = GuardsInTheRoutersCopy
        work = TMP / f"noguard_{uuid.uuid4().hex[:8]}"
        had = os.environ.get("PCBX_TRY")
        os.environ["PCBX_TRY"] = _adopt.SWITCH
        try:
            shutil.copytree(SYNTH.parent, work / "source")
            board = Board.load(work / "source" / case.NAME)
            board.seed_uuids(1)
            fast = board.add_track("MID", "F.Cu", (119.0, 96.0), (127.0, 96.0), 0.25)
            board.set_locked(fast, True)
            (work / "in").mkdir()
            kicad.copy_project_context(work / "source", work / "in", Path(case.NAME).stem, with_schematic=False)
            given = board.save(work / "in" / case.NAME)
            before = _adopt.before_state(given, work / "before")
            guards = _adopt.keep_guards(given, Board.load(given), before["filled_board"], ["+9V"], case.RULES, case.PLAN)
            self.assertGreater(len(guards), 10)
            wires = [("+9V", "F.Cu", 0.3, [(117.0, 88.0), (117.0, 96.0)])]
            wires += [(guard["net"], guard["layer"], guard["width"], [guard["start"], guard["end"]]) for guard in guards]
            prepared = work / "prepared.ses"
            prepared.write_text(session_text(Path(case.NAME).stem, wires, []), encoding="utf-8")
            out = work / "out" / case.NAME
            settings = dict(_dsnflow.DEFAULTS, guard_spokes=0, keep_work=True)
            given_hash = sha(given)
            result = _dsnflow.route("standin", settings,
                                    lambda context: [sys.executable, str(FAKE), str(prepared), str(context["ses"])],
                                    given, out, ["+9V"], ["MID", "GND", "Net-(D1-A)"], case.RULES, case.PLAN, 300,
                                    work / "backend.log")
            self.assertEqual(sha(given), given_hash, "the board the backend was given is only read")
            self.assertTrue(result["ok"], result["notes"])
            self.assertEqual(result["guards"], {"laid": len(guards), "came_back": 0})
            self.assertTrue(any(f"{len(guards)} guard track(s) in the router's copy only" in note
                                for note in result["notes"]), result["notes"])
            # the router's copy holds them, locked, and KiCad wrote them into the DSN as fixed wires
            copy = Board.load(Path(result["work_dir"]) / case.NAME)
            before_board = Board.load(given)
            known = {track.uuid for track in before_board.tracks}
            in_copy = [track for track in copy.tracks if track.uuid not in known]
            self.assertEqual(len(in_copy), len(guards))
            self.assertTrue(all(track.locked and track.net == "GND" for track in in_copy))
            dsn = (Path(result["work_dir"]) / f"{Path(case.NAME).stem}.dsn").read_text(encoding="utf-8", errors="replace")
            self.assertGreaterEqual(dsn.count("(type fix)"), 1)
            self.assertIn("(net GND)", dsn.replace('"', ""))
            # the adopted board: the one track the router laid, and nothing of the guards
            adopted = Board.load(out)
            new = [track for track in adopted.tracks if track.uuid not in known]
            self.assertEqual([(track.net, track.layer) for track in new], [("+9V", "F.Cu")])
            self.assertEqual(result["new_items"]["tracks"], [new[0].uuid])
            self.assertFalse({track.uuid for track in adopted.tracks} & {track.uuid for track in in_copy},
                             "no uuid of a guard is on the adopted board")
            self.assertEqual(sum(1 for track in adopted.tracks if track.net == "GND"),
                             sum(1 for track in before_board.tracks if track.net == "GND"), "no ground track was added")
            self.assertEqual(sorted(adopted.nets()), sorted(before_board.nets()), "the guards change no net")
            self.assertEqual(len(adopted.zones), len(before_board.zones))
        finally:
            if had is None:
                os.environ.pop("PCBX_TRY", None)
            else:
                os.environ["PCBX_TRY"] = had
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


def _engine_side_takes_the_check() -> bool:
    """Is the engine's side of B-318R in this tree (pcbx.gate.judge takes `after_checked`)? BUILDER-A's files."""
    try:
        import inspect
        from pcbx import gate as engine_gate
        return "after_checked" in inspect.signature(engine_gate.judge).parameters
    except Exception:
        return False


ENGINE_SIDE = _engine_side_takes_the_check()


class _TwoRuleSets(unittest.TestCase):
    """The input of a run and the engine's working copy of it, with what pcbx.rules.emit would add to the copy."""

    NET = GENERAL[0]

    def setUp(self):
        self.work = TMP / f"b318r_{uuid.uuid4().hex[:8]}"
        self.input = make_input(self.work / "input")
        self.had = os.environ.get("PCBX_TRY")
        os.environ["PCBX_TRY"] = _adopt.SWITCH
        self.kept_before = dict(_adopt._before_cache)

    def tearDown(self):
        if self.had is None:
            os.environ.pop("PCBX_TRY", None)
        else:
            os.environ["PCBX_TRY"] = self.had
        _adopt._before_cache.clear()
        _adopt._before_cache.update(self.kept_before)
        shutil.rmtree(self.work, ignore_errors=True)

    @staticmethod
    def a_class(name: str, clearance: float = 0.4, track_width: float = 1.0, **more) -> dict:
        entry = {"bus_width": 12, "clearance": clearance, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
                 "diff_pair_width": 0.2, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
                 "name": name, "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
                 "track_width": track_width, "via_diameter": 0.8, "via_drill": 0.4, "wire_width": 6}
        entry.update(more)
        return entry

    @staticmethod
    def width_rule(net: str, least: float = 1.0, laid: float = None) -> str:
        """`pcbx width <net>` as pcbx.rules writes it: the least width any conductor of the net may have, and the
        width pcbx lays (the trunk)."""
        return (f'(rule "pcbx width {net}"\n  (condition "A.NetName == \'{net}\'")\n'
                f'  (constraint track_width (min {least}mm) (opt {laid if laid is not None else least + 0.2}mm)))\n')

    @staticmethod
    def clearance_rule(net: str, least: float) -> str:
        return (f'(rule "pcbx clearance {net}"\n  (condition "A.NetName == \'{net}\'")\n'
                f'  (constraint clearance (min {least}mm)))\n')

    def copy(self, name: str = "copy", classes=(), patterns=(), rules: str = "", set_up=None, source=None) -> Path:
        """-> the board of a working copy: the bytes of the input's board, the input's project with `classes`,
        `patterns` (net class patterns) and `set_up` (board minima) added, and a rules file holding `rules`."""
        source = Path(source or self.input)
        folder = self.work / name
        folder.mkdir(parents=True)
        board = folder / source.name
        shutil.copyfile(source, board)
        project = json.loads(source.with_suffix(".kicad_pro").read_text(encoding="utf-8"))
        settings = project.setdefault("net_settings", {})
        settings["classes"] = list(settings.get("classes") or []) + list(classes)
        settings["netclass_patterns"] = list(settings.get("netclass_patterns") or []) + list(patterns)
        if set_up:
            project["board"]["design_settings"]["rules"].update(set_up)
        board.with_suffix(".kicad_pro").write_text(json.dumps(project, indent=2), encoding="utf-8")
        text = source.with_suffix(".kicad_dru").read_text(encoding="utf-8") if source.with_suffix(".kicad_dru").is_file() else "(version 1)\n"
        if rules or source.with_suffix(".kicad_dru").is_file():
            board.with_suffix(".kicad_dru").write_text(text + rules, encoding="utf-8")
        return board

    def widths_only_copy(self, name: str = "copy", least: float = 1.0, laid: float = None) -> Path:
        """What emit writes for a net with a current: a class with the clearance the net had, and a width rule."""
        return self.copy(name, classes=[self.a_class("pcbx_power_1A0", track_width=laid if laid is not None else 1.0)],
                         patterns=[{"netclass": "pcbx_power_1A0", "pattern": self.NET}],
                         rules=self.width_rule(self.NET, least, laid))

    def question(self, answer=None, takes_the_check: bool = True):
        """A stand-in for the engine's own question; question.calls holds what each ask was handed."""
        calls = []
        answer = answer or {"ok": True, "breaks": [], "after_checked": {"used": True, "why": "the same bytes"}}

        def with_check(candidate, items, checked=None):
            files = {}                                    # the two files of the round as they are AT THIS ASK
            for name in ("filled_board", "report"):
                made = checked.get(name) if isinstance(checked, dict) else None
                if made and Path(made).is_file():
                    files[name] = sha(made)
            calls.append({"candidate": Path(candidate), "checked": checked, "files": files})
            return dict(answer)

        def without(candidate, items):
            calls.append({"candidate": Path(candidate), "checked": "not offered"})
            return {key: value for key, value in answer.items() if key != "after_checked"}

        ask = with_check if takes_the_check else without
        ask.calls = calls
        ask.context_of = self.input
        ask.seconds = 1.0
        return ask


class TheRulesOfTheCopyAndOfTheInput(_TwoRuleSets):
    """B-318R: the gate may ask KiCad the judge's way - under the INPUT's project - only where the rules of the
    engine's copy ask nothing more of KiCad's fill and KiCad's check than larger least track widths; those it
    holds itself. No KiCad needed."""

    def test_a_class_with_the_clearance_the_net_had_and_a_width_rule_are_least_widths_alone(self):
        apart = _adopt.rules_apart(self.widths_only_copy(), self.input)
        self.assertTrue(apart["widths_only"], apart["why"])
        self.assertEqual((apart["classes_added"], apart["rules_added"], apart["least_widths"]),
                         (["pcbx_power_1A0"], [f"pcbx width {self.NET}"], 1))
        same = _adopt.rules_apart(self.copy("same"), self.input)       # the project written again, nothing added
        self.assertTrue(same["widths_only"], same["why"])
        self.assertEqual((same["classes_added"], same["rules_added"], same["least_widths"]), ([], [], 0))

    def test_an_emitted_clearance_is_more_than_a_width(self):
        by_rule = _adopt.rules_apart(self.copy("rule", rules=self.clearance_rule(self.NET, 0.6)), self.input)
        self.assertFalse(by_rule["widths_only"])
        self.assertIn(f"pcbx clearance {self.NET}", by_rule["why"])
        self.assertIn("clearance", by_rule["why"])
        by_class = _adopt.rules_apart(self.copy("class", classes=[self.a_class("pcbx_power_1A0_c0mm60", clearance=0.6)],
                                                patterns=[{"netclass": "pcbx_power_1A0_c0mm60", "pattern": self.NET}]),
                                      self.input)
        self.assertFalse(by_class["widths_only"])
        self.assertIn(f"the clearance of {self.NET}", by_class["why"])
        self.assertIn("0.6 mm in the copy and 0.4 mm in the input", by_class["why"])

    def test_whatever_else_the_fill_or_the_check_reads_keeps_the_copys_rules(self):
        cases = {
            "set_up": dict(set_up={"min_clearance": 0.25}),
            "pair_gap": dict(classes=[self.a_class("pcbx_pair_usb_f", diff_pair_gap=0.2)],
                             patterns=[{"netclass": "pcbx_pair_usb_f", "pattern": self.NET}]),
            "via_rule": dict(rules='(rule "pcbx via"\n  (condition "A.NetName == \'' + self.NET + '\'")\n'
                                   '  (constraint via_diameter (min 1.2mm)))\n'),
            "severity": dict(rules='(rule "pcbx width x"\n  (severity warning)\n  (condition "A.NetName == \'x\'")\n'
                                   '  (constraint track_width (min 1mm)))\n'),
        }
        expected = {"set_up": "board set-up", "pair_gap": "is below its clearance and is not the input's (0.2 mm",
                    "via_rule": "asks for more than a track width", "severity": "asks for more than a track width"}
        for name, more in cases.items():
            apart = _adopt.rules_apart(self.copy(name, **more), self.input)
            self.assertFalse(apart["widths_only"], name)
            self.assertIn(expected[name], apart["why"], name)

    def test_a_rule_of_the_input_must_stand_as_it_was_and_must_not_select_by_a_class_that_changed(self):
        # an input that has rules of its own: one selects by the net class 'Default'
        own = self.copy("input_with_rules", rules='(rule "own gap"\n  (condition "A.NetClass == \'Default\'")\n'
                                                  '  (constraint clearance (min 0.4mm)))\n')
        kept = self.copy("kept", source=own, rules=self.width_rule(self.NET))
        self.assertTrue(_adopt.rules_apart(kept, own)["widths_only"], "a width rule more, no net changed its class")
        moved = self.copy("moved", source=own, classes=[self.a_class("pcbx_power_1A0")],
                          patterns=[{"netclass": "pcbx_power_1A0", "pattern": self.NET}])
        apart = _adopt.rules_apart(moved, own)
        self.assertFalse(apart["widths_only"])
        self.assertIn("selects by a net class of a net whose classes the copy changed", apart["why"])
        # the input's rule is gone, or stands with another number
        project = json.loads(own.with_suffix(".kicad_pro").read_text(encoding="utf-8"))
        for name, text in (("gone", "(version 1)\n"),
                           ("other", '(version 1)\n(rule "own gap"\n  (condition "A.NetClass == \'Default\'")\n'
                                     '  (constraint clearance (min 0.3mm)))\n')):
            folder = self.work / name
            folder.mkdir()
            shutil.copyfile(own, folder / own.name)
            (folder / own.name).with_suffix(".kicad_pro").write_text(json.dumps(project), encoding="utf-8")
            (folder / own.name).with_suffix(".kicad_dru").write_text(text, encoding="utf-8")
            apart = _adopt.rules_apart(folder / own.name, own)
            self.assertFalse(apart["widths_only"], name)
        # two net classes compared with each other: nothing a quoted name could decide
        both = self.copy("input_compares", rules='(rule "same class"\n  (condition "A.NetClass == B.NetClass")\n'
                                                 '  (constraint clearance (min 0.4mm)))\n')
        moved = self.copy("moved_2", source=both, classes=[self.a_class("pcbx_power_1A0")],
                          patterns=[{"netclass": "pcbx_power_1A0", "pattern": self.NET}])
        apart = _adopt.rules_apart(moved, both)
        self.assertFalse(apart["widths_only"])
        self.assertIn("compares a net class with more than a quoted name", apart["why"])

    def test_the_judges_way_needs_the_switch_the_question_its_project_and_rules_that_differ_in_widths_alone(self):
        copy = self.widths_only_copy()
        ask = self.question()
        way, why = _adopt.the_judges_way(ask, copy)
        self.assertEqual(way, {"context_of": self.input, "parity": True})
        self.assertIn("the judge's way", why)
        self.assertIn("least track widths alone", why)
        ask.parity = False
        self.assertEqual(_adopt.the_judges_way(ask, copy)[0], {"context_of": self.input, "parity": False})
        self.assertEqual(_adopt.the_judges_way(None, copy), (None, ""), "no question: the gate of B-314")
        with the_switch_off():                                # B-378: off also where the tree keeps the switch
            self.assertEqual(_adopt.the_judges_way(ask, copy), (None, ""), "the switch is off")
        os.environ["PCBX_TRY"] = _adopt.SWITCH
        del ask.context_of
        way, why = _adopt.the_judges_way(ask, copy)
        self.assertIsNone(way)
        self.assertIn("names no project", why)
        ask.context_of = self.work / "nowhere" / self.input.name
        way, why = _adopt.the_judges_way(ask, copy)
        self.assertIsNone(way)
        self.assertIn("is not there", why)
        ask.context_of = self.input
        way, why = _adopt.the_judges_way(ask, self.copy("gap", rules=self.clearance_rule(self.NET, 0.6)))
        self.assertIsNone(way, "an emitted clearance: KiCad is asked under the copy's rules, as before")
        self.assertIn("under the copy's rules", why)
        self.assertIn(f"pcbx clearance {self.NET}", why)

    def test_a_track_below_the_least_width_in_force_is_named_by_the_gate_itself(self):
        copy = self.widths_only_copy(least=1.0)

        def track(name: str, width: float, net: str = None, layer: str = "B.Cu"):
            return SimpleNamespace(uuid=name, net=net or self.NET, layer=layer, width=width, start=(0.0, 0.0),
                                   end=(1.0, 0.0), length=1.0)

        via = SimpleNamespace(uuid="v1", net=self.NET, size=0.8, drill=0.4, x=0.0, y=0.0, layers=("F.Cu", "B.Cu"))
        new = [track("narrow", 0.8), track("narrow_too", 0.5), track("a_nanometre_below", 0.999999),
               track("at_the_width", 1.0), track("wider", 1.2), track("other_net", 0.8, net=GENERAL[1]),
               track("front", 0.8, layer="F.Cu"), via]
        said, items = _adopt._least_widths(copy, new)
        self.assertEqual(items, {"narrow", "narrow_too", "a_nanometre_below", "front"})
        self.assertEqual(len(said), 2, "one line per net and layer")
        self.assertIn(f"3 of {self.NET} on B.Cu, 0.500 mm to 1.000 mm", said[0])
        self.assertIn(f"custom rule pcbx width {self.NET} asks for at least 1 mm", said[0])
        # under the input's own rules the same tracks are wide enough: nothing is named there
        self.assertEqual(_adopt._least_widths(self.input, new), ([], set()))

    def test_the_check_goes_to_a_question_that_takes_it_and_only_to_such_a_one(self):
        items = {"tracks": ["t1"], "vias": []}
        result = {"filled_board": "x", "checked": {"sha256": "abc"}}
        ask = self.question()
        answer = _adopt.engine_names(ask, "b.kicad_pcb", items, checked=result)
        self.assertIs(ask.calls[0]["checked"], result)
        self.assertEqual(answer["kicad"], {"used": True, "why": "the same bytes"})
        self.assertTrue(answer["ok"])
        plain = self.question(takes_the_check=False)
        answer = _adopt.engine_names(plain, "b.kicad_pcb", items, checked=result)
        self.assertEqual(plain.calls[0]["checked"], "not offered", "the question of INTERFACES 7 as it was agreed for B-318")
        self.assertIsNone(answer["kicad"])
        answer = _adopt.engine_names(ask, "b.kicad_pcb", items)
        self.assertIsNone(ask.calls[1]["checked"])
        self.assertIsNone(answer["kicad"], "nothing was handed over: what the judge says about it is not read")

    def gate(self, before, ask, fails: int = 1):
        """salvage() with the gate's own check and the strip as stand-ins: the first `fails` rounds name t1."""
        seen = {"ways": [], "kept": []}

        def judge(before_path, current, protected, items, layer_plan, work=None, before=None,
                  check_manufacturing=True, rules=None, way="not given", kept=None):
            seen["ways"].append(way)
            number = len(seen["ways"])
            if kept is not None:
                kept["after"] = {"round": number, "checked": {"sha256": f"sha of round {number}"}}
                seen["kept"].append(kept["after"])
            if number <= fails:
                return {"ok": False, "salvageable": True, "culprits": ["N1"], "culprit_items": ["t1"], "moat_items": [],
                        "breaks": [{"rule": "HR-OUT-03", "check": "drc", "detail": "a new error"}],
                        "after": {"unconnected": 3, "errors_by_type": {"clearance": 1}}}
            return {"ok": True, "salvageable": True, "culprits": [], "culprit_items": [], "breaks": [],
                    "after": {"unconnected": 3, "errors_by_type": {}}}

        def strip(current, out_path, items, culprit_items, whole_nets=False):
            gone = set(culprit_items)
            return {"nets": ["N1"], "removed": len(gone & set(items["tracks"])),
                    "tracks": [name for name in items["tracks"] if name not in gone], "vias": []}

        originals = (_adopt.judge, _adopt.strip, _adopt.precheck)
        _adopt.judge, _adopt.strip = judge, strip
        _adopt.precheck = lambda *arguments, **more: {"breaks": ["HR-MFG-01 manufacturing: a small via"],
                                                      "culprit_items": ["v9"], "culprits": ["N9"]}
        try:
            copy = self.widths_only_copy(f"copy_{uuid.uuid4().hex[:6]}")
            saved = _adopt.salvage(copy, copy, {"tracks": ["t1", "t2"], "vias": ["v9"]}, work=self.work / "adopt",
                                   before=before, ask=ask)
        finally:
            _adopt.judge, _adopt.strip, _adopt.precheck = originals
        return saved, seen

    def test_each_rounds_fill_and_check_go_to_the_judge_with_the_ask(self):
        ask = self.question()
        made = {"seconds": 2.0, "checked": {"sha256": "b", "context_of": str(self.input), "parity": True}}
        saved, seen = self.gate(made, ask)
        self.assertEqual(seen["ways"], [{"context_of": self.input, "parity": True}] * 2, "both rounds the judge's way")
        self.assertEqual(len(ask.calls), 1)
        self.assertIs(ask.calls[0]["checked"], seen["kept"][1], "the check of the round that passed, of that candidate")
        self.assertEqual(ask.calls[0]["candidate"].parent.name, "stripped_1")
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["hand_over"]["judges_way"], True)
        self.assertEqual(saved["asked"][0]["kicad"], {"used": True, "why": "the same bytes"})
        note = _adopt.asked_note(saved["asked"])
        self.assertIn("1 of 1 answer(s) read the gate's own fill and check", note)
        # BUILDER-A's two lines (2026-12-02 15:57): the uuids each round named, for a take-off by branch
        self.assertEqual([entry["round"] for entry in saved["history"]], ["before the first check", 0, 1])
        self.assertEqual([entry["culprit_items"] for entry in saved["history"]], [["v9"], ["t1"], []])

    def test_a_check_of_the_input_made_under_the_copys_rules_keeps_the_rounds_under_them(self):
        ask = self.question()
        saved, seen = self.gate({"seconds": 2.0}, ask)
        self.assertEqual(seen["ways"], ["not given"] * 2, "the gate's check is called as it was before B-318R")
        self.assertIsNone(ask.calls[0]["checked"])
        self.assertEqual(saved["hand_over"]["judges_way"], False)
        self.assertIn("was made under the copy's rules", saved["hand_over"]["why"])
        self.assertNotIn("answer(s) read the gate's own", _adopt.asked_note(saved["asked"]))
        # ... and so does a judge that says no to the check it was handed: the note says why
        refusing = self.question({"ok": True, "breaks": [], "after_checked": {"used": False, "why": "other bytes"}})
        made = {"seconds": 2.0, "checked": {"sha256": "b", "context_of": str(self.input), "parity": True}}
        saved, seen = self.gate(made, refusing, fails=0)
        self.assertIn("0 of 1 answer(s) read the gate's own fill and check", _adopt.asked_note(saved["asked"]))
        self.assertIn("(not read: other bytes)", _adopt.asked_note(saved["asked"]))

    def test_the_two_ways_of_asking_kicad_about_the_input_are_kept_apart(self):
        copy = self.widths_only_copy()
        calls = []

        def run(board_path, parity=True, refill=True, work_dir=None, timeout=900.0, context_of=None):
            calls.append({"parity": parity, "context_of": context_of, "folder": Path(work_dir).name})
            folder = Path(work_dir)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "filled.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
            (folder / "drc.json").write_text("{}", encoding="utf-8")
            return {"filled_board": folder / "filled.kicad_pcb", "report": folder / "drc.json", "seconds": 1.0,
                    "refilled": True, "parity": 0 if parity else None}

        original = _adopt.checker_drc.run
        _adopt.checker_drc.run = run
        try:
            way = {"context_of": self.input, "parity": True}
            old = _adopt.before_state(copy, self.work / "w")
            _adopt.before_state(copy, self.work / "w")
            new = _adopt.before_state(copy, self.work / "w", way)
            _adopt.before_state(copy, self.work / "w", way)
        finally:
            _adopt.checker_drc.run = original
        self.assertEqual(calls, [{"parity": False, "context_of": None, "folder": "judge_before"},
                                 {"parity": True, "context_of": self.input, "folder": "judge_before_as_the_judge"}],
                         "one fill and check each way, and each kept")
        self.assertNotIn("checked", old)
        self.assertEqual(new["checked"], {"sha256": sha(copy), "context_of": str(self.input), "parity": True,
                                          "filled_sha256": sha(new["filled_board"]), "report_sha256": sha(new["report"])},
                         "the judge's way: the round says which bytes its filled board and its report had")
        self.assertTrue(_adopt.made_the_judges_way(new, way))
        self.assertFalse(_adopt.made_the_judges_way(old, way))
        self.assertTrue(_adopt.made_the_judges_way(old, None))
        self.assertFalse(_adopt.made_the_judges_way(new, dict(way, parity=False)))


@unittest.skipUnless(ENGINE_SIDE, "the engine's side of B-318R (pcbx.gate.judge(..., after_checked=)) is not in this tree")
class WhatTheJudgeTakesFromTheGate(unittest.TestCase):
    """B-318R, the engine's side (BUILDER-A's pcbx/gate.py; a stand-in of BUILDER-B in its copy until BUILDER-A has
    taken it): a fill and a check that are handed in stand for the judge's own only where their inputs are the
    board's as it stands - the sha256 of the board, the sha256 of every project file - and, as CHECKER-V asked
    (2026-12-04 19:32), where the filled board and the report are still THE FILES THE ROUND MADE (the checker's
    gate reads both again) and both checks name the same KiCad. No KiCad needed."""

    def setUp(self):
        from pcbx import gate as engine_gate
        self.gate = engine_gate
        self.work = TMP / f"b318r_judge_{uuid.uuid4().hex[:8]}"
        self.given = self.work / "given" / "b.kicad_pcb"
        self.staged = self.work / "staged" / "b.kicad_pcb"
        self.filled = self.work / "round" / "filled" / "b.kicad_pcb"
        for folder in (self.given.parent, self.staged.parent, self.filled.parent):
            (folder / "lib.pretty").mkdir(parents=True)
        self.given.write_text("(kicad_pcb as the router left it)", encoding="utf-8")
        shutil.copyfile(self.given, self.staged)
        self.filled.write_text("(kicad_pcb as KiCad filled it)", encoding="utf-8")
        for folder in (self.staged.parent, self.filled.parent):
            (folder / "b.kicad_pro").write_text('{"board": {}}', encoding="utf-8")
            (folder / "b.kicad_dru").write_text("(version 1)\n", encoding="utf-8")
            (folder / "b.kicad_sch").write_text("(kicad_sch)", encoding="utf-8")
            (folder / "fp-lib-table").write_text("(fp_lib_table)", encoding="utf-8")
            (folder / "lib.pretty" / "part.kicad_mod").write_text("(footprint)", encoding="utf-8")
        (self.staged.parent / "b.pcbx.yaml").write_text("currents: {}\n", encoding="utf-8")     # pcbx's, not KiCad's
        self.report = self.work / "round" / "drc.json"
        self.report.write_text("{}", encoding="utf-8")
        self.checked = {"filled_board": self.filled, "report": self.report, "refilled": True, "parity": 0,
                        "kicad_version": "9.0.6",
                        "checked": {"sha256": sha(self.given), "context_of": "the input", "parity": True,
                                    "filled_sha256": sha(self.filled), "report_sha256": sha(self.report)}}
        self.before = {"kicad_version": "9.0.6"}

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def told(self, **changed) -> dict:
        return self.gate.checked_already(dict(self.checked, **changed), self.given, self.staged, self.before)

    def test_the_same_board_under_the_same_project_files_is_taken(self):
        told = self.told()
        self.assertTrue(told["used"], told["why"])
        self.assertIn(sha(self.given)[:12], told["why"])
        self.assertIn("5 project file(s)", told["why"])

    def test_other_bytes_are_not(self):
        self.given.write_text("(kicad_pcb with one track less)", encoding="utf-8")
        told = self.told()
        self.assertFalse(told["used"])
        self.assertIn("other bytes were filled", told["why"])
        self.assertFalse(self.told(checked={})["used"], "a result that does not say which bytes were filled")

    def test_another_rule_file_one_more_or_one_less_is_not(self):
        (self.filled.parent / "b.kicad_dru").write_text('(version 1)\n(rule "pcbx width x")\n', encoding="utf-8")
        told = self.told()
        self.assertFalse(told["used"])
        self.assertIn("1 project file(s) beside the filled copy are not the input's: b.kicad_dru", told["why"])
        (self.filled.parent / "b.kicad_dru").unlink()
        self.assertFalse(self.told()["used"], "the judge's staging has a rules file, the filled copy has none")
        shutil.copyfile(self.staged.parent / "b.kicad_dru", self.filled.parent / "b.kicad_dru")
        self.assertTrue(self.told()["used"])
        (self.filled.parent / "lib.pretty" / "more.kicad_mod").write_text("(footprint)", encoding="utf-8")
        self.assertFalse(self.told()["used"], "a library file the judge's staging does not have")

    def test_a_check_without_fill_or_without_parity_or_of_another_kicad_is_not(self):
        self.assertIn("not filled", self.told(refilled=False)["why"])
        self.assertIn("without the schematic parity", self.told(parity=None)["why"])
        self.assertIn("KiCad 9.0.5 made it", self.told(kicad_version="9.0.5")["why"])
        (self.staged.parent / "b.kicad_sch").unlink()
        (self.filled.parent / "b.kicad_sch").unlink()
        self.assertTrue(self.told(parity=None)["used"], "no schematic beside the input: no parity to ask for")

    def without(self, key: str) -> dict:
        """What the round says it checked, without one of its entries."""
        return {name: value for name, value in self.checked["checked"].items() if name != key}

    def test_a_filled_board_with_other_bytes_under_the_same_name_is_not(self):
        """CHECKER-V's addition 1: the checker's gate builds its Context from the filled board and refills from it.
        A round's folder that was written again under the same names holds ANOTHER candidate's copper."""
        told = self.told(checked=self.without("filled_sha256"))
        self.assertFalse(told["used"], "a result that does not say which bytes its filled board had")
        self.assertIn("the filled board is not the file that was checked", told["why"])
        self.assertTrue(self.told()["used"])
        self.filled.write_text("(kicad_pcb as KiCad filled the NEXT candidate)", encoding="utf-8")
        told = self.told()
        self.assertFalse(told["used"])
        self.assertIn("the filled board is not the file that was checked: it has other bytes now", told["why"])

    def test_a_report_with_other_bytes_is_not(self):
        """CHECKER-V's addition 1: the checker's gate loads the report from its file."""
        told = self.told(checked=self.without("report_sha256"))
        self.assertFalse(told["used"], "a result that does not say which bytes its report had")
        self.assertIn("the report is not the file that was checked", told["why"])
        self.assertTrue(self.told()["used"])
        self.report.write_text('{"violations": [{"type": "clearance"}]}', encoding="utf-8")
        told = self.told()
        self.assertFalse(told["used"])
        self.assertIn("the report is not the file that was checked: it has other bytes now", told["why"])

    def test_a_result_without_its_kicad_version_is_not(self):
        """CHECKER-V's addition 2: not used unless BOTH the handed-in result and the input's check name their KiCad
        and the two are equal."""
        for missing in (None, ""):
            told = self.told(kicad_version=missing)
            self.assertFalse(told["used"], repr(missing))
            self.assertIn("does not name the KiCad that made it", told["why"])
        self.assertFalse(self.told(**{"kicad_version": "9.0.5"})["used"])
        self.assertTrue(self.told()["used"])
        self.before = {"errors_by_type": {}}                              # the input's check names no version
        told = self.told()
        self.assertFalse(told["used"])
        self.assertIn("the check of the input does not name its KiCad", told["why"])
        told = self.gate.checked_already(dict(self.checked), self.given, self.staged)
        self.assertFalse(told["used"], "no check of the input was handed to the question at all")

    def test_files_that_are_gone_or_another_name_are_not(self):
        other = self.filled.with_name("c.kicad_pcb")
        shutil.copyfile(self.filled, other)
        self.assertIn("KiCad saw the board as c.kicad_pcb", self.told(filled_board=other)["why"])
        self.report.unlink()
        self.assertIn("not there any more", self.told()["why"])
        self.assertFalse(self.gate.checked_already(None, self.given, self.staged)["used"])


@unittest.skipIf(QUICK, "calls KiCad")
class AnEmittedRuleIsHeldAtTheGate(_TwoRuleSets):
    """B-318R with KiCad (the coordinator's condition of 2026-12-03 20:25): a candidate that breaks a rule pcbx
    itself wrote into the copy is refused with the switch on, by a named check - a track below its `pcbx width`
    by the gate's own width check while KiCad is asked the judge's way; a clearance below a `pcbx clearance` by
    KiCad under the copy's rules, because then the gate does not leave them."""

    def candidate(self, copy: Path, name: str = "candidate", thin=None):
        """The copy's board with the human routing of the GENERAL nets as the router's copper. `thin` = (net, mm,
        width): the tracks of that net shorter than so many mm are laid with that width instead of the human's."""
        board = Board.load(copy)
        board.seed_uuids(1)
        items = {"tracks": [], "vias": []}
        for net, layer, width, points in human_wires(GENERAL):
            if thin and net == thin[0] and math.dist(points[0], points[1]) < thin[1]:
                width = thin[2]
            items["tracks"].append(board.add_track(net, layer, points[0], points[1], width).uuid)
        kicad.copy_project_context(copy.parent, self.work / name, copy.stem, with_schematic=False)
        return board.save(self.work / name / copy.name), items

    def nets_of(self, board_path, uuids) -> list:
        wanted = set(uuids)
        return sorted({track.net for track in Board.load(board_path).tracks if track.uuid in wanted})

    def test_a_track_below_its_pcbx_width_goes_while_kicad_is_asked_under_the_inputs_rules(self):
        # the copy asks for 0.8 mm on NET, the width the human laid; the router's answer has ONE piece of 0.5 mm in
        # it, 0.889 mm long - too short for the gate's rule about runs below the class width (HR-MFG-02: 2 mm)
        copy = self.widths_only_copy(least=0.8, laid=0.8)
        candidate, items = self.candidate(copy, thin=(self.NET, 0.5, 0.5))
        thin_too = self.candidate(copy, "long_and_thin", thin=(self.NET, 5.0, 0.5))
        narrow = [track.uuid for track in Board.load(candidate).tracks
                  if track.uuid in set(items["tracks"]) and track.net == self.NET and track.width < 0.8]
        self.assertEqual(len(narrow), 1)
        known = _adopt.precheck(copy, candidate, items, None, _adopt.before_state(copy, self.work / "copys_before"))
        self.assertEqual(known["culprit_items"], [], "nothing the gate names without KiCad: the piece is short")
        known = _adopt.precheck(copy, thin_too[0], thin_too[1], None, _adopt.before_state(copy, self.work / "copys_before"))
        self.assertTrue(any("HR-MFG-02" in text and "narrower than the class width" in text for text in known["breaks"]),
                        "a run of 2 mm or more below the width in force never reaches KiCad: " + str(known["breaks"]))
        # KiCad's own word, under each of the two rule sets
        under_copy = _adopt.checked_by_kicad(candidate, self.work / "under_copy")
        under_input = _adopt.checked_by_kicad(candidate, self.work / "under_input", {"context_of": self.input, "parity": True})
        self.assertEqual(under_copy["errors_by_type"].get("track_width"), 1, "KiCad names it under the copy's rules")
        self.assertEqual(under_input["errors_by_type"].get("track_width", 0), 0, "... and not under the input's")
        self.assertEqual({kind: count for kind, count in under_copy["errors_by_type"].items() if kind != "track_width"},
                         under_input["errors_by_type"], "nothing else differs between the two")
        self.assertEqual(under_copy["unconnected_by_net"], under_input["unconnected_by_net"])
        # the gate, switch on, the engine's question handed in
        ask = self.question()
        way, why = _adopt.the_judges_way(ask, copy)
        self.assertIsNotNone(way, why)
        before = _adopt.before_state(copy, self.work / "before", way)
        saved = _adopt.salvage(copy, candidate, items, PROTECTED, work=self.work / "adopt", before=before, ask=ask)
        first = saved["history"][0]
        self.assertTrue(any("HR-OUT-03 the least width in force" in text for text in first["breaks"]), first["breaks"])
        self.assertEqual(first["round"], 0)
        self.assertEqual(first["culprit_items"], narrow, "exactly the one narrow track")
        self.assertTrue(saved["ok"], saved["history"])
        kept_tracks = {track.uuid: track for track in Board.load(saved["board"]).tracks
                       if track.uuid in set(saved["new_items"]["tracks"])}
        self.assertNotIn(narrow[0], kept_tracks, "the board is adopted without the piece below the least width in force")
        self.assertEqual(saved["stripped_items"], 1, "the piece, from the pad to where the net branches - not the net")
        self.assertTrue(all(track.width >= 0.8 - 1e-9 for track in kept_tracks.values() if track.net == self.NET))
        self.assertEqual(self.nets_of(saved["board"], saved["new_items"]["tracks"]), sorted(GENERAL))
        self.assertEqual(saved["hand_over"]["judges_way"], True)
        # what the judge was handed: the fill and check of exactly the candidate it was asked about
        self.assertEqual(len(ask.calls), 1)
        handed = ask.calls[0]["checked"]
        self.assertEqual(handed["checked"], {"sha256": sha(ask.calls[0]["candidate"]), "context_of": str(self.input),
                                             "parity": True, "filled_sha256": ask.calls[0]["files"]["filled_board"],
                                             "report_sha256": ask.calls[0]["files"]["report"]},
                         "the round says which bytes its filled board and its report had - those they had at the ask")
        self.assertTrue(Path(handed["filled_board"]).is_file() and Path(handed["report"]).is_file())
        self.assertEqual(saved["asked"][0]["kicad"], {"used": True, "why": "the same bytes"})

    def test_a_clearance_below_a_pcbx_clearance_keeps_kicad_under_the_copys_rules_and_goes_by_its_word(self):
        copy = self.copy(rules=self.clearance_rule(self.NET, 3.0))
        candidate, items = self.candidate(copy)
        ask = self.question()
        way, why = _adopt.the_judges_way(ask, copy)
        self.assertIsNone(way, "an emitted clearance: the gate stays with the copy's rules")
        before = _adopt.before_state(copy, self.work / "before", way)
        under_copy = _adopt.checked_by_kicad(candidate, self.work / "under_copy")
        self.assertGreater(under_copy["errors_by_type"].get("clearance", 0), before["errors_by_type"].get("clearance", 0),
                           "the test's own premise: the new tracks of NET are nearer than 3 mm to copper of other nets")
        saved = _adopt.salvage(copy, candidate, items, PROTECTED, work=self.work / "adopt", before=before, ask=ask)
        first = saved["history"][0]
        self.assertTrue(any("HR-OUT-03 no new DRC error" in text and "clearance" in text for text in first["breaks"]),
                        first["breaks"])
        self.assertTrue(set(first["culprit_items"]) <= set(items["tracks"]) and first["culprit_items"])
        self.assertIn(self.NET, self.nets_of(candidate, first["culprit_items"]))
        self.assertEqual(saved["hand_over"]["judges_way"], False)
        self.assertIn(f"pcbx clearance {self.NET}", saved["hand_over"]["why"])
        for call in ask.calls:
            self.assertIsNone(call["checked"], "nothing is handed to the judge: it fills and checks itself")
        if saved["ok"]:
            self.assertNotIn(self.NET, self.nets_of(saved["board"], saved["new_items"]["tracks"]))

    @unittest.skipUnless(ENGINE_SIDE, "the engine's side of B-318R is not in this tree")
    def test_the_engines_judge_reads_the_rounds_check_and_starts_no_kicad_job(self):
        from pcbx import gate as engine_gate
        copy = self.widths_only_copy(least=0.5)                  # the router's 0.8 mm tracks are wide enough
        candidate, items = self.candidate(copy)
        jobs = []
        originals = (kicad.run_cli, kicad.run_python)

        def run_cli(*arguments, **more):
            jobs.append("kicad-cli")
            return originals[0](*arguments, **more)

        def run_python(*arguments, **more):
            jobs.append("KiCad's Python")
            return originals[1](*arguments, **more)

        inside = []

        def ask(candidate_path, new, checked=None):
            started = len(jobs)
            verdict = engine_gate.judge(self.input, candidate_path, new_items=dict(new, zones=[]),
                                        work_dir=self.work / "engine_gate", after_checked=checked)
            inside.append((jobs[started:], verdict.get("after_checked")))
            return verdict

        ask.context_of = self.input
        ask.seconds = 2.0
        kicad.run_cli, kicad.run_python = run_cli, run_python
        try:
            engine_gate.before_state(self.input, self.work / "engine_gate")   # an engine has judged its input before
            way, why = _adopt.the_judges_way(ask, copy)
            self.assertIsNotNone(way, why)
            before = _adopt.before_state(copy, self.work / "before", way)
            rounds_before = len(jobs)
            saved = _adopt.salvage(copy, candidate, items, PROTECTED, work=self.work / "adopt", before=before, ask=ask)
            in_the_gate = len(jobs) - rounds_before
            self.assertTrue(inside, "the judge was asked")
            for started_inside, told in inside:
                self.assertEqual(started_inside, [], "an ask starts no KiCad job")
                self.assertTrue(told and told["used"], told)
            self.assertEqual(in_the_gate, 2 * (saved["rounds"] + 1), "one fill and one check a round, and nothing else")
            # the same judgement without the hand-over: one fill and one check more, and the same verdict
            asked_about = inside[-1]
            started = len(jobs)
            new = dict(saved["new_items"], zones=[])
            own = engine_gate.judge(self.input, saved["board"], new_items=new, work_dir=self.work / "engine_gate_own")
            self.assertEqual(jobs[started:], ["KiCad's Python", "kicad-cli"], "the judge's own fill and check")
            self.assertIsNone(own.get("after_checked"))
            if not any(entry.get("taken_off") for entry in saved["asked"][-1:]):
                handed = engine_gate.judge(self.input, saved["board"], new_items=new, work_dir=self.work / "engine_gate_2",
                                           after_checked=_adopt.checked_by_kicad(saved["board"], self.work / "again", way))
                self.assertTrue(handed["after_checked"]["used"], handed["after_checked"])
                for key in ("ok", "breaks", "drc", "new_open_nets", "hard_rules"):
                    self.assertEqual(handed.get(key), own.get(key), key)
            self.assertIsNotNone(asked_about)
        finally:
            kicad.run_cli, kicad.run_python = originals


def _the_frame_takes_the_check() -> bool:
    """Is the frame's side of B-318R in this tree (pcbx.run.Run.judge takes `checked`)? BUILDER-A's file."""
    try:
        import inspect
        from pcbx.run import Run
        return "checked" in inspect.signature(Run.judge).parameters
    except Exception:
        return False


@unittest.skipUnless(_the_frame_takes_the_check(), "the frame's side of B-318R (pcbx.run.Run.judge(..., checked=)) is not in this tree")
class TheFrameClaimsTheFolderOfAHandedInCheck(unittest.TestCase):
    """B-318R, the frame (BUILDER-A's pcbx/run.py; a stand-in of BUILDER-B in its copy, with BUILDER-A's statement of
    2026-12-04 10:23): a judgement that READ a check it was handed wrote nothing into its own folder - the files its
    verdict names lie in the folder of the handed-in report. The frame claims THAT folder for the board, so that the
    gate's next round, which writes over those files, moves the claim and the older verdict's files are known to be
    gone (`Run.holds_the_files_of`); the judge's own folder keeps the claim it had. And a check that is handed in and
    NOT used moves the claim of the gate's folder all the same: it holds what the gate checked last. A real Run, a
    judge that answers as pcbx.gate.judge does; no KiCad."""

    def setUp(self):
        from unittest import mock
        from pcbx.run import Run
        self.out = TMP / f"b318r_frame_{uuid.uuid4().hex[:8]}"
        (self.out / "in").mkdir(parents=True)
        (self.out / "stage").mkdir()
        self.round = self.out / "adopt" / "round"                # the adoption gate's folder: every round writes here
        self.round.mkdir(parents=True)
        self.report = self.round / "drc.json"
        self.report.write_text("{}", encoding="utf-8")
        given = self.out / "in" / "b.kicad_pcb"
        given.write_text("(kicad_pcb the input)", encoding="utf-8")
        self.run = Run("route", SimpleNamespace(name="b", pcb_path=given), self.out, {"seed": 0})
        self.calls: list = []

        def judge(before_board, after_board, **named):
            """As pcbx.gate.judge answers: with a check handed in and usable, the verdict names the HANDED-IN files;
            else the judge fills and checks in its own folder and names those."""
            self.calls.append(named)
            handed = named.get("after_checked")
            used = isinstance(handed, dict) and handed.get("usable", False)
            if used:
                report = Path(handed["report"])
            else:
                report = Path(named["work_dir"]) / "after" / "drc.json"
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text("{}", encoding="utf-8")
            return {"ok": True, "breaks": [], "by": "a judge for the test", "after_report": str(report),
                    "after_filled_board": str(report.with_name("b.kicad_pcb")),
                    "after_checked": ({"used": used, "why": "for the test"} if "after_checked" in named else None)}

        patch = mock.patch("pcbx.gate.judge", side_effect=judge)
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        shutil.rmtree(self.out, ignore_errors=True)

    def board(self, name: str, text: str) -> Path:
        path = self.out / "stage" / name
        path.write_text(f"(kicad_pcb {text})", encoding="utf-8")
        return path

    def handed(self, usable: bool = True) -> dict:
        return {"report": str(self.report), "filled_board": str(self.round / "b.kicad_pcb"), "usable": usable}

    def test_nothing_handed_in_nothing_passed_on(self):
        self.run.judge(self.board("one.kicad_pcb", "one"))
        self.run.judge(self.board("two.kicad_pcb", "two"), checked=None)
        self.assertEqual(["after_checked" in named for named in self.calls], [False, False])
        self.run.judge(self.board("three.kicad_pcb", "three"), checked=self.handed())
        self.assertEqual(self.calls[-1]["after_checked"], self.handed())
        with self.assertRaises(TypeError):
            self.run.judge(self.board("four.kicad_pcb", "four"), None, (), None, None, (), None, None, None, self.handed())

    def test_the_folder_of_the_handed_in_report_is_claimed_and_the_judges_own_keeps_its_claim(self):
        own_board = self.board("own.kicad_pcb", "judged by the judge's own fill and check")
        own = self.run.judge(own_board)
        self.assertTrue(self.run.holds_the_files_of(own_board, own))
        one = self.board("one.kicad_pcb", "the gate's first candidate")
        first = self.run.judge(one, checked=self.handed())
        self.assertEqual(first["after_report"], str(self.report))
        self.assertTrue(self.run.holds_the_files_of(one, first), "the handed-in files are this board's")
        self.assertTrue(self.run.holds_the_files_of(own_board, own), "nothing was written into the judge's own folder")
        two = self.board("two.kicad_pcb", "the gate's next candidate")       # the gate's next round writes over them
        second = self.run.judge(two, checked=self.handed())
        self.assertFalse(self.run.holds_the_files_of(one, first), "the older verdict's files are known to be gone")
        self.assertTrue(self.run.holds_the_files_of(two, second))
        self.assertTrue(self.run.holds_the_files_of(own_board, own))

    def test_a_check_that_was_handed_in_and_not_used_is_a_judgement_in_the_judges_own_folder(self):
        one = self.board("one.kicad_pcb", "a candidate")
        self.run.judge(one, checked=self.handed())
        two = self.board("two.kicad_pcb", "another, whose check the judge could not use")
        second = self.run.judge(two, checked=self.handed(usable=False))
        self.assertEqual(second["after_checked"]["used"], False)
        self.assertNotEqual(second["after_report"], str(self.report))
        self.assertTrue(self.run.holds_the_files_of(two, second), "its files lie in the judge's own folder")
        three = self.board("three.kicad_pcb", "judged in the same folder afterwards")
        self.run.judge(three)
        self.assertFalse(self.run.holds_the_files_of(two, second), "the judge's own folder holds the next board's now")

    def test_a_check_that_was_handed_in_and_not_used_still_tells_that_the_gates_folder_holds_other_files_now(self):
        one = self.board("one.kicad_pcb", "a candidate")
        first = self.run.judge(one, checked=self.handed())
        self.assertTrue(self.run.holds_the_files_of(one, first))
        two = self.board("two.kicad_pcb", "another, whose check the judge could not use")
        second = self.run.judge(two, checked=self.handed(usable=False))      # the gate's round wrote over its folder
        self.assertEqual(second["after_checked"]["used"], False)
        self.assertNotEqual(second["after_report"], str(self.report))
        self.assertTrue(self.run.holds_the_files_of(two, second), "the new verdict's files are the judge's own")
        self.assertFalse(self.run.holds_the_files_of(one, first), "the older verdict's files are known to be gone")
        without = dict(self.handed(usable=False), report="")                  # a check that names no report: no claim
        third = self.run.judge(self.board("three.kicad_pcb", "a third"), checked=without)
        self.assertEqual(third["after_checked"]["used"], False)
        self.assertFalse(self.run.holds_the_files_of(two, second), "the judge's own folder holds the third's now")


def _the_stage_says_how_it_judges() -> bool:
    """Is the stage's side of B-318R in this tree (the question of pcbx.route.run._engine_question says under which
    project its judge asks KiCad)? BUILDER-A's file."""
    try:
        import inspect
        from pcbx.route import run as route_run
        return "context_of" in inspect.getsource(route_run._engine_question)
    except Exception:
        return False


@unittest.skipUnless(_the_stage_says_how_it_judges(), "the stage's side of B-318R (pcbx.route.run._engine_question: ask.context_of) is not in this tree")
class TheStagesQuestionSaysHowItsJudgeAsksKiCad(unittest.TestCase):
    """B-318R, the stage (BUILDER-A's pcbx/route/run.py; a stand-in of BUILDER-B in its copy): the question
    `_engine_question` gives the gate of a backend says how its judgement asks KiCad - `ask.context_of`, the board of
    the run's INPUT, and `ask.parity` - and takes the gate's own check on to Run.judge. A run that names no project
    gives a question that names none, and the gate then asks KiCad beside the copy's project as it always did
    (BUILDER-A's own test of the question, test_route_run, builds such a run; the first stand-in read
    `run.project.pcb_path` and fell over it, 2026-12-04 13:54). Stand-ins for the run, its router and its board;
    the gate's side is the real `engine_names` and `the_judges_way`. No KiCad."""

    def question(self, **of_the_run):
        """-> the stage's question for a run with these attributes; self.put: what its judge was handed, call by
        call; self.logged: the run's log; self.answer: what the judge answers next."""
        from unittest import mock
        from pcbx.route.run import _engine_question
        self.put, self.logged = [], []
        self.answer = {"ok": True, "breaks": []}

        def judge(path, **named):
            self.put.append((Path(path), named))
            return dict(self.answer)

        run = SimpleNamespace(judge=judge, log=self.logged.append, **of_the_run)
        board = SimpleNamespace(tracks=[], vias=[], copper_zones=[])
        router = SimpleNamespace(laid=[], rules_json={"nets": {}}, parameters=lambda net: {"clearance": 0.2})
        with mock.patch("pcbx.improve.on", return_value=False):
            self.assertIsNone(_engine_question(run, router, board, None, {"nets": {}}, {"nets": {}}, "jlcpcb", (), None, 2.0))
        with mock.patch("pcbx.improve.on", return_value=True):
            return _engine_question(run, router, board, None, {"nets": {}}, {"nets": {}}, "jlcpcb", (), None, 2.0)

    def test_the_question_names_the_board_of_the_runs_input_and_the_parity_check(self):
        given = TMP / "b318r_stage" / "in" / "b.kicad_pcb"               # a name only: nothing is read or written
        ask = self.question(project=SimpleNamespace(name="b", pcb_path=given))
        self.assertEqual(ask.context_of, given)
        self.assertIs(ask.parity, True)
        self.assertEqual((ask.seconds, ask.asked), (2.0, 0))
        self.assertTrue(_adopt._takes(ask, "checked"), "the gate hands its check to a question that takes the keyword")

    def test_a_run_that_names_no_project_gives_a_question_that_names_none(self):
        from unittest import mock
        for of_the_run in ({}, {"project": None}, {"project": SimpleNamespace(name="b")}):
            ask = self.question(**of_the_run)
            self.assertIsNone(ask.context_of, of_the_run)
            self.assertIs(ask.parity, True)
            with mock.patch("pcbx.improve.on", return_value=True):
                way, why = _adopt.the_judges_way(ask, TMP / "b318r_stage" / "copy" / "b.kicad_pcb")
            self.assertIsNone(way, "the gate asks KiCad beside the copy's project, as it always did")
            self.assertIn("names no project", why)

    def test_the_gates_check_goes_through_the_question_to_the_judge_and_the_log_says_when_it_was_read(self):
        ask = self.question()
        items = {"tracks": ["r1"], "vias": ["r2"]}
        told = _adopt.engine_names(ask, "candidate.kicad_pcb", items)
        self.assertEqual((told["ok"], told["error"], told["kicad"]), (True, None, None))
        path, named = self.put[-1]
        self.assertEqual(path, Path("candidate.kicad_pcb"))
        self.assertIsNone(named["checked"], "nothing was handed in: the judge fills and checks itself")
        self.assertNotIn("KiCad was not asked again", self.logged[-1])
        handed = {"report": "round/drc.json", "checked": {"sha256": "b", "context_of": "the input", "parity": True}}
        self.answer = {"ok": True, "breaks": [], "after_checked": {"used": True, "why": "the same bytes"}}
        told = _adopt.engine_names(ask, "candidate.kicad_pcb", items, handed)
        self.assertIs(self.put[-1][1]["checked"], handed, "the gate's own check, as it was handed in")
        self.assertEqual(told["kicad"], {"used": True, "why": "the same bytes"})
        self.assertIn("KiCad was not asked again", self.logged[-1])
        self.answer = {"ok": True, "breaks": [], "after_checked": {"used": False, "why": "other bytes"}}
        told = _adopt.engine_names(ask, "candidate.kicad_pcb", items, handed)
        self.assertEqual(told["kicad"], {"used": False, "why": "other bytes"})
        self.assertNotIn("KiCad was not asked again", self.logged[-1], "the judge paid its own fill and check")
        self.assertEqual(ask.asked, 3)
