"""
B-303 (F3-3) - the inward fan-out BEFORE the router of the route stage (pcbx.fanout.first; switch V2-FANOUT-FIRST,
which presupposes V2-FANOUT-INWARD), and the regions of F2 shaped from its vias.

  * THE HOOK (pcbx.fanout.first.before_the_router), called as pcbx.route.run.lay calls it:
      - with a switch off it does nothing: None, no file, no fact in run.json;
      - with both on, the supply and ground pins of the IC have their stub and via under the body on a board of
        its own under the run's scratch folder; the working copy and the board as it came are not written; the
        result is in <out>/fanout.json and in run.json (`fanout_first`);
      - its copper is named by uuid, and `with_its_copper` adds it to what the stage brings along - each item once;
      - chosen nets, a run whose time leaves no room, a part without room, a fan-out that raises: nothing is done,
        the stage goes on as it was, and run.json says why;
      - a part that is not begun before the deadline is `late` (pcbx.fanout.fan_out_board);
      - `as_it_came` gives the fill of the board WITHOUT the fan-out for a run that publishes no board of its own;
  * KICAD DECIDES (`on_the_fill`): a served pin that pcbx.fanout.inward.reaches finds on a cut-off island of the
    stage's own fill loses its via and stub before the router is built; run.json and fanout.json name it;
  * THE PROOF CALLS IT FIRST (`for_the_proof`, A-107): the ICs among the parts of an area get their fan-out on the
    proof's board - no via outside the area's polygon, what is reserved inside stays free, the same board gives the
    same copper and the same count of work; None without the switch or without an IC;
  * THE PADS OF THE PLANES (step 2 of `for_the_proof`): the pads of a capacitor of the area - no IC of the table - get
    v1's own stub and via to their planes, beside the pad, inside the area and off what is reserved; an area without
    an IC is served too; a pad outside the area gets none and is named; a pad that has its via gets no second; with
    `plane_pads=False` the call is what it was; on KiCad's fill a pad that HANGS ON A POUR gets its via in that pour,
    near enough for its stub to be a manual spoke (N-011c); pcbx.route.confined reads a pad with its own via as v1's `released`
    behind V2-FANOUT-FIRST (the key `released` of its result is there only with the switch);
  * THE REGIONS (V2-POWER-REGIONS is kept): where the plan carries two rails as regions, each rail gets ONE zone
    `pcbx region <net>` on the plan's layer and every via the fan-out set for it stands in KiCad's fill of it;
    regions with which KiCad finds errors the board did not have are taken back and the fan-out stays; no time for
    KiCad's check of them: no region is drawn;
  * A REGION KEEPS ITS VIAS (CHECKER-2's second finding, 2026-12-08, in small): beside a larger pour of its net that
    nothing joins to it, a region is still the plane of the vias it was shaped from - on KiCad's own fill no pin is cut
    off (read as the net's largest pour, both are); a region that joins fewer than two vias on the stage's fill goes
    off the board and run.json names it; every IC late is said as late, not as 'the board has no IC';
  * THE BOARD'S OWN ZONES STAND (CHECKER-2's finding on royalblue54l_feather.route, 2026-12-08, in small): the plan
    is made as for a board without zones. A rail that has a zone of its own on an inner layer, and a plane planned
    on a layer that carries another net's zone, are left to the board (`_left_to_the_board`; a region beside another
    net's zone, a pour on an outer layer and pcbx's own regions are not); the plan for the stage loses what pcbx.power
    would draw all the same; the reach of a rail the board carries is the copper of its own zones. On the scene with
    the designer's supply plane on In2.Cu and a plan that wants the supply as a plane on the GROUND's layer: no zone
    is drawn, the board's zones are what they were, and the supply pins have their vias in the designer's plane; a
    rail without a zone gets no plane there either, and its pins are fanned out as without F2;
  * THE STAGE (`pcbx route` end to end, judged by KiCad and pcbx's judge): with the switches the published board
    carries the fan-out as copper of the run, the judge accepts it and nothing is open; the regions are declared
    regions of the result; the input is never written; without the switches the run does not know the hook; a run
    whose time ends before a board passed the judge publishes the input byte for byte - without the fan-out.

The scenes: U1 (an SOIC-8) in the middle of a four-layer board of 20 x 20 mm with a ground plane on In1.Cu (the
board of pcbx.tests.test_fanout_inward). KiCad is needed by `TheRegions` and `TheStage`; PCBX_QUICK=1 leaves the
stage out (about two minutes).
"""
import hashlib
import io
import json
import os
import re
import shutil
import time
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from shapely.geometry import Point
from shapely.ops import unary_union

from pcbx import classify, cli, gate, kicad, layerplan
from pcbx import rules as rules_module
from pcbx.board import Board
from pcbx.fanout import first, inward
from pcbx.rules import currents as currents_module
from pcbx.run import Run
from pcbx.tests import test_fanout_inward as scenes

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_fanout_first_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
BOTH = "V2-FANOUT-INWARD,V2-FANOUT-FIRST"
RING = [(10.6, 10.6), (29.4, 10.6), (29.4, 29.4), (10.6, 29.4)]
WITH_A_PLANE = {1: "GND", 4: "GND", 5: "+3V3", 8: "+3V3"}             # the supply has its plane on In2.Cu
TWO_RAILS = {1: "GND", 4: "GND", 5: "+3V3", 6: "+3V3", 7: "+5V", 8: "+5V"}      # the supplies have none: F2's regions
PLAN = {"power_layers": ["In2.Cu"], "region_order": ["+3V3", "+5V"],
        "rails": [{"net": "+3V3", "as": "region", "layer": "In2.Cu"}, {"net": "+5V", "as": "region", "layer": "In2.Cu"}]}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)
    shutil.rmtree(scenes.TMP, ignore_errors=True)


def tried(switches: str):
    return mock.patch.dict(os.environ, {"PCBX_TRY": switches})


def scene(nets: dict, name: str, supply_plane: bool = True, pads=scenes.SOIC_8) -> Path:
    """The scene as a project of its own -> the path of its board. The switch of the fan-out is not needed to draw it."""
    drawn = scenes.part_board(pads, nets=nets, name=name, head=scenes.HEAD_4,
                              no_pad=tuple(sorted({net for net in nets.values() if net == "GND" or net.startswith("+")})))
    drawn.add_zone("GND", ["In1.Cu"], RING, name="ground plane", connect_pads="yes")
    if supply_plane:
        drawn.add_zone("+3V3", ["In2.Cu"], RING, name="supply plane", connect_pads="yes")
    path = drawn.save(TMP / f"{name}_{uuid.uuid4().hex[:6]}" / "project" / "scene.kicad_pcb")
    # the owner's word for his board: a net that hangs on two pins of one part is a rail only because he says so
    rails = sorted({net for net in nets.values() if net.startswith("+")})
    (path.parent / "scene.pcbx.yaml").write_text("classes:\n" + "".join(f"  '{net}': power_rail\n" for net in rails), encoding="utf-8")
    return path


def sha_of(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stage(source: Path, **options):
    """A run of the route stage up to the place where `lay` calls the hook: (run, what it hands to the hook)."""
    run = Run.start("route", source, out=source.parent.parent / f"out_{uuid.uuid4().hex[:6]}", options=options or None, images=False)
    project = run.work
    pristine = project.copy_to(run.scratch("input"))
    classes = classify.classify_nets(project)
    amps = currents_module.estimate(project, classes)
    plan = layerplan.plan(project, classes)
    rules = rules_module.derive(project, classes, amps, "jlcpcb", plan=plan)
    rules_module.emit(project, rules)
    return run, (project, pristine, classes, amps, plan, rules, 0, False)


def under_the_body(board, at) -> bool:
    hull = unary_union([pad.polygon() for pad in board.fp("U1").pads]).convex_hull.buffer(0.01)
    return hull.contains(Point(at))


def new_copper(board_path: Path, source: Path) -> set:
    """The uuids of the tracks and vias a board has and the scene has not."""
    was = Board.load(source)
    known = {item.uuid for item in list(was.tracks) + list(was.vias)}
    now = Board.load(board_path)
    return {item.uuid for item in list(now.tracks) + list(now.vias) if item.uuid not in known}


class TheHook(unittest.TestCase):
    def test_with_a_switch_off_nothing_is_done(self):
        source = scene(WITH_A_PLANE, "off")
        # (V2-FANOUT-INWARD is kept since B-302: the fan-out's own switch is on in every run; were it taken back,
        # this one would do nothing either)
        with tried("V2-FANOUT-FIRST"), mock.patch("pcbx.improve.on", side_effect=lambda change: change == "V2-FANOUT-FIRST"):
            self.assertEqual(first.on(), False)
        for switches in ("", "V2-FANOUT-INWARD"):
            with tried(switches):
                self.assertEqual(first.on(), False, switches)
                run, handed = stage(source)
                self.assertIsNone(first.before_the_router(run, *handed), switches)
                self.assertNotIn("fanout_first", run.facts, switches)
                self.assertFalse((run.out / "fanout.json").exists(), switches)
                self.assertFalse((run.out / "work" / "pcbx_out" / first.FOLDER).exists(), switches)

    def test_the_supply_and_ground_pins_get_their_stub_and_via_on_a_board_of_its_own(self):
        source = scene(WITH_A_PLANE, "own")
        with tried(BOTH):
            self.assertTrue(first.on())
            run, handed = stage(source)
            project, pristine = handed[0], handed[1]
            before = (sha_of(project.pcb_path), sha_of(pristine.pcb_path), sha_of(source))
            fanned = first.before_the_router(run, *handed)
        self.assertIsNotNone(fanned)
        self.assertEqual((sha_of(project.pcb_path), sha_of(pristine.pcb_path), sha_of(source)), before)       # none of them is written
        self.assertEqual(fanned["board"], run.out / "work" / "pcbx_out" / first.FOLDER / "scene.kicad_pcb")
        self.assertEqual(fanned["came"], project.pcb_path)
        board = Board.load(fanned["board"])
        self.assertEqual(sorted((via.net, under_the_body(board, (via.x, via.y))) for via in board.vias),
                         [("+3V3", True), ("+3V3", True), ("GND", True), ("GND", True)])
        self.assertEqual(len(board.tracks), 4)                                         # a stub each
        self.assertEqual(fanned["uuids"], new_copper(fanned["board"], source))         # ... named by uuid, all of them
        self.assertEqual(fanned["zones"], [])
        summary = run.facts["fanout_first"]
        self.assertIs(summary, fanned["summary"])
        self.assertEqual((summary["acted"], summary["published"], summary["why"], summary["scope"], summary["in_pad"]),
                         (True, True, "", "supply", False))
        self.assertEqual((summary["parts"], summary["pins"], summary["served"], summary["vias"], summary["stubs"],
                          summary["unserved"], summary["late"]), (1, 4, 4, 4, 4, 0, []))
        self.assertEqual(summary["by_part"], {"U1": {"verdict": "inward", "pins": 4, "served": 4, "vias": 4, "unserved": 0}})
        self.assertIsNone(summary["budget_s"])                                         # the run has no time limit
        written = json.loads((run.out / "fanout.json").read_text(encoding="utf-8"))
        self.assertIn("fanout.json", run.files)
        self.assertEqual((written["scope"], written["totals"]["served"], [part["ref"] for part in written["parts"]]),
                         ("supply", 4, ["U1"]))
        self.assertIn("fan-out first", run.times)

    def test_its_copper_is_brought_along_each_item_once(self):
        source = scene(WITH_A_PLANE, "brought")
        with tried(BOTH):
            run, handed = stage(source)
            fanned = first.before_the_router(run, *handed)
        board = Board.load(fanned["board"])
        every = first.with_its_copper([], board, fanned)
        self.assertEqual([item.uuid for item in every],
                         [item.uuid for item in list(board.tracks) + list(board.vias)])       # in the order of the board
        self.assertEqual(len(every), 8)
        some = every[2:5]
        again = first.with_its_copper(some, board, fanned)
        self.assertEqual(len(again), 8)
        self.assertEqual(again[:3], some)                                               # what was brought stays first
        self.assertEqual(len({item.uuid for item in again}), 8)                         # ... and nothing is there twice
        self.assertEqual(first.with_its_copper(some, board, None), some)

    def test_where_it_does_nothing_the_stage_is_told_why(self):
        source = scene(WITH_A_PLANE, "why")
        with tried(BOTH):
            run, handed = stage(source, nets=["GND"])
            self.assertIsNone(first.before_the_router(run, *handed))
            self.assertEqual(run.facts["fanout_first"]["acted"], False)
            self.assertIn("chosen nets", run.facts["fanout_first"]["why"])

            run, handed = stage(source, time_limit=120.0)                               # a tenth of it is under the least
            self.assertIsNone(first.before_the_router(run, *handed))
            self.assertIn("share of the time", run.facts["fanout_first"]["why"])
            self.assertLess(run.facts["fanout_first"]["budget_s"], 30.0)

            run, handed = stage(source)
            with mock.patch.object(inward, "fan_out_board", side_effect=RuntimeError("no router today")):
                self.assertIsNone(first.before_the_router(run, *handed))
            self.assertIn("RuntimeError: no router today", run.facts["fanout_first"]["why"])
            self.assertFalse((run.out / "work" / "pcbx_out" / first.FOLDER).exists())

            small = scene({2: "GND", 5: "+3V3"}, "small", pads=scenes.SOT_6)            # no via fits under a SOT-23-6
            run, handed = stage(small)
            self.assertIsNone(first.before_the_router(run, *handed))
            self.assertEqual((run.facts["fanout_first"]["acted"], run.facts["fanout_first"]["served"]), (False, 0))
            self.assertIn("has a way under its body", run.facts["fanout_first"]["why"])
            self.assertFalse((run.out / "fanout.json").exists())
            for line in (run.out / "log.txt").read_text(encoding="utf-8").splitlines():
                if "fan-out first" in line:
                    self.assertIn("nothing was laid before the router", line)

            # every IC late is not 'the board has no IC' (CHECKER-2, 2026-12-08: thunderscope 49 ICs, system76 34, lumenpnp 13)
            run, handed = stage(source, time_limit=3000.0)
            none_begun = {"parts": [], "late": ["U1"], "seconds": 0.0,
                          "totals": {"parts": 0, "pins": 0, "served": 0, "vias": 0, "unserved": 0, "short": 0}}
            with mock.patch.object(inward, "fan_out_board", return_value=none_begun):
                self.assertIsNone(first.before_the_router(run, *handed))
            why = run.facts["fanout_first"]["why"]
            self.assertRegex(why, r"^none of the 1 IC\(s\) of the board was begun inside the fan-out's share of the run's time "
                                  r"\(\d+(\.\d)? s\): they leave outward as before$")
            self.assertEqual(run.facts["fanout_first"]["late"], ["U1"])

    def test_a_part_that_is_not_begun_before_the_deadline_is_late(self):
        with tried(BOTH):
            board = Board.load(scene(WITH_A_PLANE, "late"))
            board.seed_uuids(0)
            from pcbx.designrules import Rules
            classes = {"supply_nets": ["+3V3"], "ground_nets": ["GND"]}
            result = inward.fan_out_board(board, {"nets": {}}, Rules(board, None, None), classes=classes,
                                          deadline=time.perf_counter() - 1.0)
            self.assertEqual((result["parts"], result["late"], result["totals"]["vias"]), ([], ["U1"], 0))
            self.assertEqual((len(board.vias), len(board.tracks)), (0, 0))
            result = inward.fan_out_board(board, {"nets": {}}, Rules(board, None, None), classes=classes,
                                          deadline=time.perf_counter() + 600.0)
            self.assertEqual((result["late"], result["totals"]["vias"]), ([], 4))

    def test_a_run_without_a_board_of_its_own_gets_the_fill_of_the_board_as_it_came(self):
        source = scene(WITH_A_PLANE, "came")
        with tried(BOTH):
            run, handed = stage(source)
            pristine = handed[1]
            fanned = first.before_the_router(run, *handed)
        judged = TMP / "judged" / "scene.kicad_pcb"
        judged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, judged)
        with mock.patch.object(kicad, "refill_zones") as refill:
            self.assertEqual(first.as_it_came(run, fanned, pristine, {"filled_board": str(judged)}, True), judged)
            refill.assert_not_called()                                                  # the input: the judge's own fill of it
            target = first.as_it_came(run, fanned, pristine, None, False)               # parts were placed first: KiCad fills that board
            refill.assert_called_once_with(pristine.pcb_path, target)
        self.assertEqual(target, run.out / "work" / "pcbx_out" / "filled_as_it_came" / "scene.kicad_pcb")
        self.assertEqual(run.facts["fanout_first"]["published"], False)


class ReadAsTheJudgeWillRead(unittest.TestCase):
    """`_as_the_judge_reads` on a router of its own: what the judge would refuse goes before the stage begins."""

    def test_a_stub_narrower_than_its_net_and_longer_than_a_neck_may_be_goes_with_its_via(self):
        from types import SimpleNamespace
        from pcbx.designrules import Rules
        from pcbx.route.core import Router, Transaction
        board = scenes.part_board(scenes.SOIC_8, nets=WITH_A_PLANE, name="narrow", head=scenes.HEAD_4, no_pad=("+3V3", "GND"))
        router = Router(board, Rules(board, None, None), {"nets": {}}, None)
        part = board.fp("U1")
        middle = sum(pad.pos[0] for pad in part.pads) / len(part.pads)
        rows = {"vias": [], "stubs": []}
        for name, length in (("U1.1", 2.2), ("U1.4", 1.0)):    # HR-MFG-02: one narrow run stays below 2.0 mm
            pad = next(pad for pad in part.pads if pad.name == name)
            end = (round(pad.pos[0] + (length if pad.pos[0] < middle else -length), 4), round(pad.pos[1], 4))
            transaction = Transaction(router)
            items = transaction.lay([{"kind": "track", "net": "GND", "layer": "F.Cu", "start": tuple(pad.pos), "end": end, "width": 0.1},
                                     {"kind": "via", "net": "GND", "at": end, "size": 0.6, "drill": 0.3}])
            transaction.commit()
            rows["stubs"].append({"pad": name, "net": "GND", "uuid": items[0].uuid})
            rows["vias"].append({"pad": name, "net": "GND", "uuid": items[1].uuid})
        result = {"parts": [{"ref": "U1", "served": ["U1.1", "U1.4"], "unserved": [], "shared": [], "exposed": [], **rows}],
                  "totals": {"served": 2, "vias": 2, "unserved": 0}}
        logged = []
        lost = first._as_the_judge_reads(router, result, SimpleNamespace(log=logged.append))
        self.assertEqual([(entry["pad"], entry["net"], entry["rule"]) for entry in lost], [("U1.1", "GND", "HR-MFG-02")])
        self.assertIn("2.20 mm of track narrower than the width of its net", lost[0]["why"])
        only = result["parts"][0]
        self.assertEqual((only["served"], [row["pad"] for row in only["stubs"]], [row["pad"] for row in only["vias"]]),
                         (["U1.4"], ["U1.4"], ["U1.4"]))
        self.assertEqual([entry["pad"] for entry in only["unserved"]], ["U1.1"])
        self.assertIn("(HR-MFG-02)", only["unserved"][0]["reason"])
        self.assertEqual(result["totals"], {"served": 1, "vias": 1, "unserved": 1})
        self.assertEqual((len(board.tracks), len(board.vias)), (1, 1))        # the long stub went with its via, the short one stands
        self.assertTrue(any("(HR-MFG-02)" in line and "U1.1" in line for line in logged), logged)


class KiCadDecides(unittest.TestCase):
    """`on_the_fill`: the stage has had KiCad fill the board with the fan-out; what `inward.reaches` finds on a cut-off
    island of that fill loses its copper before the router is built."""

    def fanned(self, name: str):
        source = scene(WITH_A_PLANE, name)
        with tried(BOTH):
            run, handed = stage(source)
            fanned = first.before_the_router(run, *handed)
        return run, fanned

    def test_a_pin_whose_via_stands_on_a_cut_off_island_loses_its_copper_and_the_run_says_so(self):
        run, fanned = self.fanned("island")
        board = Board.load(fanned["board"])                                             # (stands for the stage's fill of it)
        was = set(fanned["uuids"])
        with tried(BOTH), mock.patch.object(inward, "reaches", return_value={"cut_off": ["U1.5"]}) as asked:
            self.assertEqual(first.on_the_fill(run, board, fanned), ["U1.5"])
        asked.assert_called_once()
        self.assertIs(asked.call_args.args[0], board)
        gone = was - fanned["uuids"]
        self.assertEqual(len(gone), 2)                                                  # its via and its stub
        left = {item.uuid for item in list(board.tracks) + list(board.vias)}
        self.assertEqual(left, fanned["uuids"])                                         # ... are off the board, the rest stands
        self.assertEqual(sorted(via.net for via in board.vias), ["+3V3", "GND", "GND"])
        summary = run.facts["fanout_first"]
        self.assertEqual((summary["served"], summary["vias"], summary["stubs"], summary["unserved"], summary["cut_off"]),
                         (3, 3, 3, 1, ["U1.5"]))
        self.assertEqual(summary["by_part"]["U1"], {"verdict": "inward", "pins": 4, "served": 3, "vias": 3, "unserved": 1})
        written = json.loads((run.out / "fanout.json").read_text(encoding="utf-8"))
        self.assertEqual((written["cut_off"], written["totals"]["served"]), (["U1.5"], 3))
        entry = next(entry for entry in written["parts"][0]["unserved"] if entry["pad"] == "U1.5")
        self.assertIn("cut-off island", entry["reason"])
        self.assertEqual(len(first.with_its_copper([], board, fanned)), 6)             # what the stage brings along now

    def test_where_every_via_stands_on_its_plane_nothing_changes_and_a_reading_that_raises_costs_nothing(self):
        run, fanned = self.fanned("whole")
        board = Board.load(fanned["board"])
        was = set(fanned["uuids"])
        with tried(BOTH), mock.patch.object(inward, "reaches", return_value={"cut_off": []}):
            self.assertEqual(first.on_the_fill(run, board, fanned), [])
        with tried(BOTH), mock.patch.object(inward, "reaches", side_effect=RuntimeError("no reading today")):
            self.assertEqual(first.on_the_fill(run, board, fanned), [])
        self.assertEqual(fanned["uuids"], was)
        self.assertEqual(len(board.vias), 4)
        self.assertEqual(run.facts["fanout_first"]["cut_off"], [])
        self.assertTrue(any("no reading today" in line for line in (run.out / "log.txt").read_text(encoding="utf-8").splitlines()))
        self.assertEqual(first.on_the_fill(run, board, None), [])                       # the hook did not act: nothing to read


class ARegionKeepsItsVias(unittest.TestCase):
    """CHECKER-2's second finding (2026-12-08, buspirate5 with In2.Cu free): `pcbx region +VUSB` stood beside a larger
    pour of +VUSB that nothing joined to it, its five vias were read as standing on a cut-off island and taken back,
    and the region stood without a via. Here: the scene of TheRegions with a pour of +3V3 on F.Cu round a capacitor's
    pad - larger than the region of +3V3 and joined to nothing of U1 (KiCad is needed)."""

    POUR = [(11.0, 24.6), (19.9, 24.6), (19.9, 29.0), (11.0, 29.0)]

    def fanned(self, name: str, pour: bool):
        source = scene(TWO_RAILS, name, supply_plane=False)
        if pour:
            with_a_capacitor(source)
            board = Board.load(source)
            board.add_zone("+3V3", ["F.Cu"], self.POUR, name="a pour", connect_pads="yes")
            drawn = board.save(source.with_name("with_a_pour.kicad_pcb"))               # (pcbx never writes over the board it loaded)
            shutil.move(str(drawn), str(source))
        with tried(BOTH), mock.patch("pcbx.power.layers", return_value=json.loads(json.dumps(PLAN))):
            run, handed = stage(source)
            return source, run, first.before_the_router(run, *handed)

    def test_a_region_is_the_plane_of_its_vias_whatever_other_pour_its_net_has(self):
        source, run, fanned = self.fanned("pour", True)
        self.assertIsNotNone(fanned)
        self.assertEqual(len(fanned["zones"]), 2)                                       # +3V3 and +5V, shaped from the vias
        filled = Path(fanned["board"]).parent.parent / "stage_fill" / "scene.kicad_pcb"  # the stage's own next step: KiCad's fill
        kicad.copy_project_context(Path(fanned["board"]).parent, filled.parent, "scene", "scene", with_schematic=False)
        kicad.refill_zones(Path(fanned["board"]), filled)
        board = Board.load(filled)
        zones = {zone.name: zone for zone in board.copper_zones if zone.net == "+3V3"}
        self.assertEqual(sorted(zones), ["a pour", "pcbx region +3V3"])
        self.assertGreater(zones["a pour"].filled_area("F.Cu"), 4.0 * zones["pcbx region +3V3"].filled_area("In2.Cu"))
        # read as the net's largest pour (the reading without `regions`), both pins of +3V3 stand on a cut-off island ...
        self.assertEqual(sorted(inward.reaches(board, fanned["result"])["cut_off"]), ["U1.5", "U1.6"])
        # ... read with the region as the plane of the vias it was shaped from, none does - and the hook reads it so
        self.assertEqual(inward.reaches(board, fanned["result"], regions=first._regions_by_net(board))["cut_off"], [])
        with tried(BOTH):
            self.assertEqual(first.on_the_fill(run, board, fanned), [])
        summary = run.facts["fanout_first"]
        self.assertEqual((summary["served"], summary["vias"], summary["cut_off"]), (6, 6, []))
        self.assertNotIn("taken_back", summary["regions"])
        for net in ("+3V3", "+5V"):
            zone = next(zone for zone in board.copper_zones if zone.name == f"pcbx region {net}")
            self.assertEqual(first._joined_by(board, zone), 2, net)                      # each region with its two vias, on KiCad's fill

    def test_a_region_that_joins_nothing_on_the_fill_goes_off_the_board_and_the_run_says_so(self):
        source, run, fanned = self.fanned("orphan", False)
        board = Board.load(fanned["board"])                                             # (stands for the stage's fill of it)
        was = list(fanned["zones"])
        with tried(BOTH), mock.patch.object(inward, "reaches", return_value={"cut_off": ["U1.7", "U1.8"]}) as asked:
            self.assertEqual(first.on_the_fill(run, board, fanned), ["U1.7", "U1.8"])   # both pins of +5V lose their vias ...
        self.assertEqual({net: len(uuids) for net, uuids in asked.call_args.kwargs["regions"].items()}, {"+3V3": 1, "+5V": 1})
        self.assertEqual(sorted(uuid for uuids in asked.call_args.kwargs["regions"].values() for uuid in uuids), sorted(was))
        left = [zone for zone in board.copper_zones if (zone.name or "").startswith("pcbx region")]
        self.assertEqual([zone.name for zone in left], ["pcbx region +3V3"])            # ... and the region of +5V goes with them
        self.assertEqual(fanned["zones"], [str(left[0].uuid)])
        regions = run.facts["fanout_first"]["regions"]
        self.assertEqual(regions["zones"], fanned["zones"])
        self.assertEqual([(row["net"], row["layer"], row["joins"]) for row in regions["taken_back"]], [("+5V", "In2.Cu", 0)])
        self.assertIn("a region joins two or more", regions["taken_back"][0]["why"])
        logged = (run.out / "log.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len([line for line in logged if "1 region(s) taken off the board again - +5V on In2.Cu" in line]), 1)
        self.assertEqual(sorted(via.net for via in board.vias), ["+3V3", "+3V3", "GND", "GND"])

    def test_a_region_with_its_vias_stays_where_nothing_is_cut_off(self):
        source, run, fanned = self.fanned("stays", False)
        board = Board.load(fanned["board"])
        with tried(BOTH), mock.patch.object(inward, "reaches", return_value={"cut_off": []}):
            self.assertEqual(first.on_the_fill(run, board, fanned), [])
        self.assertEqual(len(fanned["zones"]), 2)
        self.assertNotIn("taken_back", run.facts["fanout_first"]["regions"])
        self.assertEqual(len([zone for zone in board.copper_zones if (zone.name or "").startswith("pcbx region")]), 2)


class TheProofCallsItFirst(unittest.TestCase):
    """`for_the_proof`: what pcbx.area.prove calls for the parts of an area before its first route round (A-107)."""

    def setUp(self):
        self.source = scene(WITH_A_PLANE, "proof")
        with tried(BOTH):
            _run, handed = stage(self.source)
        self.project, _pristine, self.classes, _amps, self.plan, self.rules = handed[:6]

    def call(self, **named):
        from pcbx.designrules import Rules
        from pcbx.project import Project
        board = Board.load(self.project.pcb_path)
        board.seed_uuids("the proof")
        in_force = Project.open(self.project.pcb_path)
        answer = first.for_the_proof(board, named.pop("refs", ["U1", "C7", "no such part"]), self.rules,
                                     Rules(board, in_force.pro, in_force.dru), classes=self.classes, layer_plan=self.plan, **named)
        return board, answer

    def test_without_the_switch_or_without_an_ic_among_the_parts_the_proof_is_what_it_is(self):
        with mock.patch("pcbx.improve.on", return_value=False):                        # (were the fan-out's switch taken back)
            board, answer = self.call()
        self.assertIsNone(answer)
        self.assertEqual((len(board.vias), len(board.tracks)), (0, 0))
        with tried("V2-FANOUT-INWARD"):
            board, answer = self.call(refs=["C7", "no such part"])
        self.assertIsNone(answer)
        self.assertEqual((len(board.vias), len(board.tracks)), (0, 0))

    def test_the_ics_of_the_area_get_their_fan_out_on_the_proofs_board_and_the_same_board_gives_the_same_copper(self):
        with tried("V2-FANOUT-INWARD"):                                                 # (the fan-out's own switch is enough)
            board, answer = self.call()
            again_board, again = self.call()
        self.assertEqual(answer["served"], {"U1": ["U1.1", "U1.4", "U1.5", "U1.8"]})
        self.assertEqual((answer["unserved"], answer["vias"], answer["stubs"], answer["left_the_area"]), ({}, 4, 4, []))
        self.assertEqual(answer["uuids"], {item.uuid for item in list(board.tracks) + list(board.vias)})
        self.assertTrue(all(under_the_body(board, (via.x, via.y)) for via in board.vias))
        self.assertGreaterEqual(answer["sites_judged"], 4)
        self.assertEqual(answer["result"]["totals"]["served"], 4)
        # deterministic: the same board, the same seed - the same items under the same uuids, the same count of work
        self.assertEqual(again["uuids"], answer["uuids"])
        self.assertEqual(sorted((via.net, round(via.x, 4), round(via.y, 4)) for via in again_board.vias),
                         sorted((via.net, round(via.x, 4), round(via.y, 4)) for via in board.vias))
        self.assertEqual(again["sites_judged"], answer["sites_judged"])

    def test_no_via_stands_outside_the_area_and_what_must_stay_free_inside_stays_free(self):
        left_half = [(10.0, 10.0), (20.0, 10.0), (20.0, 30.0), (10.0, 30.0)]            # the area ends on the part's middle line
        with tried("V2-FANOUT-INWARD"):
            board, answer = self.call(inside=left_half)
            whole_board, whole = self.call()
        from shapely.geometry import Polygon
        area = Polygon(left_half)
        self.assertTrue(board.vias)
        for via in board.vias:
            self.assertTrue(area.contains(Point(via.x, via.y).buffer(via.size / 2.0 - 1e-6)), (via.net, via.x, via.y))
        for track in board.tracks:
            self.assertTrue(area.buffer(1e-6).covers(Point(track.start)) and area.buffer(1e-6).covers(Point(track.end)))
        served = set(answer["served"].get("U1", []))
        named = served | {entry["pad"] for entry in answer["unserved"].get("U1", [])}
        self.assertEqual(named, {"U1.1", "U1.4", "U1.5", "U1.8"})                       # every pin in scope is named, served or not
        self.assertLess(len(served), 4)                                                 # the pins of the other side have no way in it
        for entry in answer["unserved"]["U1"]:
            self.assertIn(entry["first_failed"]["test"], ("reserved", "region_reach"), entry)
        # ... and a polygon that has to stay free inside: the place of a via of the whole fan-out is shut
        taken = whole_board.vias[0]
        shut = Point(taken.x, taken.y).buffer(0.3)
        with tried("V2-FANOUT-INWARD"):
            kept_free, _answer = self.call(reserved=[shut])
        self.assertTrue(all(shut.distance(Point(via.x, via.y)) >= via.size / 2.0 - 1e-6 for via in kept_free.vias))
        self.assertEqual(len(whole["uuids"]), 8)


def with_a_capacitor(path: Path, ref: str = "C1", at=(20.0, 26.0)) -> Path:
    """The scene with a two-pad part on F.Cu below U1 - pad 1 on +3V3, pad 2 on GND: no IC of the table. The footprint
    is written into the saved board file (its nets are declared there already)."""
    body = path.read_text(encoding="utf-8")
    code = {net: re.search(r'\(net\s+(\d+)\s+"' + re.escape(net) + r'"\)', body).group(1) for net in ("+3V3", "GND")}
    part = (f'\t(footprint "T:C" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000009a0") (at {at[0]:g} {at[1]:g})\n'
            f'\t\t(property "Reference" "{ref}" (at 0 -1.5 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000009a1") '
            f'(effects (font (size 1 1) (thickness 0.15))))\n'
            f'\t\t(property "Value" "C" (at 0 1.5 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000009a2") '
            f'(effects (font (size 1 1) (thickness 0.15))))\n'
            f'\t\t(attr smd)\n'
            f'\t\t(pad "1" smd rect (at -0.8 0) (size 0.9 0.95) (layers "F.Cu") (net {code["+3V3"]} "+3V3") '
            f'(uuid "00000000-0000-4000-8000-0000000009a3"))\n'
            f'\t\t(pad "2" smd rect (at 0.8 0) (size 0.9 0.95) (layers "F.Cu") (net {code["GND"]} "GND") '
            f'(uuid "00000000-0000-4000-8000-0000000009a4"))\n'
            f'\t)\n')
    last = body.rstrip().rfind(")")                                                     # the bracket that closes the board
    path.write_text(body[:last] + part + ")\n", encoding="utf-8")
    return path


class ThePadsOfThePlanes(unittest.TestCase):
    """STEP 2 OF `for_the_proof`: the pads of an area's parts that live on a plane and are no pins with a way under a
    body get v1's own stub and via to their plane before the proof's round - and pcbx.route.confined reads a pad that
    has its own via as v1 reads a released pad (behind V2-FANOUT-FIRST)."""

    def setUp(self):
        self.source = with_a_capacitor(scene(WITH_A_PLANE, "planes"))
        with tried(BOTH):
            _run, handed = stage(self.source)
        self.project, _pristine, self.classes, _amps, self.plan, self.rules = handed[:6]

    def design_of(self, board):
        from pcbx.designrules import Rules
        from pcbx.project import Project
        in_force = Project.open(self.project.pcb_path)
        return Rules(board, in_force.pro, in_force.dru)

    def call(self, board=None, **named):
        if board is None:
            board = Board.load(self.project.pcb_path)
            board.seed_uuids("the proof")
        answer = first.for_the_proof(board, named.pop("refs", ["U1", "C1"]), self.rules, self.design_of(board),
                                     classes=self.classes, layer_plan=self.plan, **named)
        return board, answer

    def test_the_pads_of_a_capacitor_get_their_own_via_to_their_planes(self):
        with tried("V2-FANOUT-INWARD"):                                                 # (the fan-out's own switch is enough)
            board, answer = self.call()
            again_board, again = self.call()
        rows = {row["pad"]: row for row in answer["plane_vias"]}
        self.assertEqual(set(rows), {"C1.1", "C1.2"}, answer["plane_vias"])             # U1's pins have their way under the body
        self.assertEqual(answer["no_plane"], [])
        self.assertEqual(answer["waiting"], [])
        for name, net in (("C1.1", "+3V3"), ("C1.2", "GND")):
            row = rows[name]
            self.assertTrue(row["ok"], row)
            self.assertEqual((row["net"], row["hung"], row["reason"]), (net, False, ""))        # (no pour on its layer: it hung on nothing)
            self.assertGreaterEqual(row["vias"], 1)
            for at in row["at"]:
                via = next(via for via in board.vias if (round(via.x, 4), round(via.y, 4)) == tuple(at))
                self.assertEqual(via.net, net)
                pad = next(pad for pad in board.fp("C1").pads if pad.name == name)
                self.assertLessEqual(Point(pad.pos).distance(Point(via.x, via.y)), 4.0)   # beside its pad, not somewhere
        # step 1 is what it was, and every item of both steps is named
        self.assertEqual(answer["served"], {"U1": ["U1.1", "U1.4", "U1.5", "U1.8"]})
        self.assertEqual((answer["vias"], answer["stubs"]), (4, 4))
        self.assertEqual(answer["uuids"], {item.uuid for item in list(board.tracks) + list(board.vias)})
        self.assertEqual(len(board.vias), 4 + sum(row["vias"] for row in rows.values()))
        self.assertEqual(answer["released"], ["C1.1", "C1.2", "U1.1", "U1.4", "U1.5", "U1.8"])
        self.assertEqual(answer["counts_put_off"], [])                                  # (nothing here carries a current that asks for more)
        # deterministic: the same board, the same seed - the same items under the same uuids
        self.assertEqual(again["uuids"], answer["uuids"])
        self.assertEqual(again["plane_vias"], answer["plane_vias"])
        self.assertEqual(sorted((via.net, round(via.x, 4), round(via.y, 4)) for via in again_board.vias),
                         sorted((via.net, round(via.x, 4), round(via.y, 4)) for via in board.vias))

    def test_an_area_without_an_ic_is_served_too_and_no_via_stands_outside_it(self):
        from shapely.geometry import Polygon
        box = [(17.0, 24.0), (23.0, 24.0), (23.0, 28.0), (17.0, 28.0)]                  # C1 and room round it; U1 is not in it
        with tried("V2-FANOUT-INWARD"):
            board, answer = self.call(refs=["C1"], inside=box)
        self.assertIsNotNone(answer)
        self.assertEqual((answer["served"], answer["unserved"], answer["vias"], answer["stubs"]), ({}, {}, 0, 0))
        self.assertEqual([row["pad"] for row in answer["plane_vias"]], ["C1.1", "C1.2"])
        self.assertTrue(all(row["ok"] for row in answer["plane_vias"]), answer["plane_vias"])
        area = Polygon(box)
        self.assertTrue(board.vias)
        for via in board.vias:
            self.assertTrue(area.contains(Point(via.x, via.y).buffer(via.size / 2.0 - 1e-6)), (via.net, via.x, via.y))
        for track in board.tracks:
            self.assertTrue(area.buffer(1e-6).covers(Point(track.start)) and area.buffer(1e-6).covers(Point(track.end)))
        # ... and what must stay free inside stays free: the place of one of these vias is shut
        taken = board.vias[0]
        shut = Point(taken.x, taken.y).buffer(0.3)
        with tried("V2-FANOUT-INWARD"):
            kept_free, other = self.call(refs=["C1"], inside=box, reserved=[shut])
        self.assertTrue(all(shut.distance(Point(via.x, via.y)) >= via.size / 2.0 - 1e-6 for via in kept_free.vias))
        self.assertTrue(all(row["ok"] for row in other["plane_vias"]), other["plane_vias"])

    def test_a_pad_outside_the_area_gets_none_and_a_pad_that_has_its_via_gets_no_second(self):
        far = [(11.0, 14.0), (15.0, 14.0), (15.0, 18.0), (11.0, 18.0)]                  # C1 does not stand in it
        with tried("V2-FANOUT-INWARD"):
            board, answer = self.call(refs=["C1"], inside=far)
        self.assertEqual((len(board.vias), len(board.tracks)), (0, 0))
        self.assertEqual(answer["waiting"], ["C1.1", "C1.2"])
        for row in answer["plane_vias"]:
            self.assertFalse(row["ok"])
            self.assertIn("outside the area", row["reason"])
        with tried("V2-FANOUT-INWARD"):
            board, answer = self.call(refs=["C1"])
            laid = (len(board.vias), len(board.tracks))
            _board, again = self.call(board=board, refs=["C1"])
        self.assertEqual((len(board.vias), len(board.tracks)), laid)
        self.assertEqual((again["plane_vias"], again["uuids"], again["waiting"]), ([], set(), []))
        self.assertEqual(again["released"], ["C1.1", "C1.2"])

    def test_a_pad_that_hangs_on_a_pour_gets_its_via_in_that_pour(self):
        """(KiCad's fill is needed: only on it is a pad known to hang on a pour.)"""
        from shapely.geometry import Polygon
        pour = [(17.6, 24.4), (22.4, 24.4), (22.4, 27.6), (17.6, 27.6)]                 # round C1, on its own layer
        drawn = Board.load(self.project.pcb_path)
        drawn.add_zone("GND", ["F.Cu"], pour, name="a pour round the capacitor")        # thermal reliefs, a gap of 0.5 mm
        # (a board is never written over the file it was loaded from: KiCad fills it into a file of its own, under the
        #  rules of the project it came from)
        filled = drawn.save(self.project.pcb_path.parent / "filled" / self.project.pcb_path.name, fill=True)
        board = Board.load(filled)
        board.seed_uuids("the proof")
        with tried("V2-FANOUT-INWARD"):
            _board, answer = self.call(board=board, refs=["C1"])
        row = next(row for row in answer["plane_vias"] if row["pad"] == "C1.2")
        self.assertTrue(row["hung"], row)                                               # KiCad's fill joins it, nothing else did
        self.assertTrue(row["ok"], row)
        self.assertEqual(row["vias"], 1)
        via = next(via for via in board.vias if via.net == "GND")
        self.assertTrue(Polygon(pour).contains(Point(via.x, via.y)), (via.x, via.y))    # IN the pour its pad hangs on
        pad = next(pad for pad in board.fp("C1").pads if pad.name == "C1.2")
        self.assertLessEqual(pad.polygon().distance(Point(via.x, via.y)), 0.5 + 2.0)    # near enough: its stub is a manual spoke (N-011c)
        self.assertIn("C1.2", answer["released"])

    def test_without_its_second_step_the_call_is_what_it_was(self):
        with tried("V2-FANOUT-INWARD"):
            board, answer = self.call(plane_pads=False)
            _other, nothing = self.call(refs=["C1"], plane_pads=False)
        self.assertEqual((answer["plane_vias"], answer["released"], answer["waiting"]), ([], [], []))
        self.assertEqual((len(board.vias), len(board.tracks)), (4, 4))                  # U1's fan-out alone
        self.assertIsNone(nothing)

    def test_the_router_of_an_area_reads_a_pad_with_its_own_via_as_released(self):
        from pcbx.route import confined
        from pcbx.route import power as power_module
        with tried("V2-FANOUT-INWARD"):
            board, answer = self.call()
        router = confined._Router(board, self.design_of(board), self.rules, self.plan)
        names = confined._with_a_via_of_their_own(router, power_module.Pours(router))
        self.assertEqual(names, sorted(answer["released"]))
        whole = [(10.5, 10.5), (29.5, 10.5), (29.5, 29.5), (10.5, 29.5)]
        with tried("V2-ROUTE-CONFINED,V2-FANOUT-INWARD,V2-FANOUT-FIRST"):
            with_it = confined.confined(board, self.design_of(board), self.rules, self.classes, self.plan, keep_in=whole, apply=False)
        with tried("V2-ROUTE-CONFINED,V2-FANOUT-INWARD"):
            without = confined.confined(board, self.design_of(board), self.rules, self.classes, self.plan, keep_in=whole, apply=False)
        self.assertEqual(with_it["released"], names)
        self.assertNotIn("released", without)                                           # without the switch the call is what it was


class TheRegions(unittest.TestCase):
    """V2-POWER-REGIONS is kept: with a plan that carries the two supplies as regions on In2.Cu (pcbx.power.layers is
    given that plan here - the scene is too small for its own count of parts and channels to ask for regions)."""

    def fanned(self, name: str, **patched):
        source = scene(TWO_RAILS, name, supply_plane=False)
        with tried(BOTH), mock.patch("pcbx.power.layers", return_value=json.loads(json.dumps(PLAN))):
            run, handed = stage(source, **patched)
            return source, run, first.before_the_router(run, *handed)

    def test_each_rail_gets_one_region_and_every_via_of_the_fan_out_stands_in_kicads_fill_of_it(self):
        source, run, fanned = self.fanned("regions")
        self.assertIsNotNone(fanned)
        summary = run.facts["fanout_first"]
        self.assertEqual((summary["served"], summary["vias"]), (6, 6))
        regions = summary["regions"]
        self.assertEqual((regions["how"], regions["kept"], regions["rails"], regions["uncovered"], regions["errors_new"]),
                         ("build", True, 2, 0, {}), regions)
        self.assertEqual(len(regions["zones"]), 2)
        self.assertEqual(sorted(fanned["zones"]), sorted(regions["zones"]))
        board = Board.load(fanned["board"])
        zones = {zone.net: zone for zone in board.copper_zones if (zone.name or "").startswith("pcbx region")}
        self.assertEqual(sorted(zones), ["+3V3", "+5V"])
        self.assertEqual(sorted(zone.uuid for zone in zones.values()), sorted(regions["zones"]))
        for net, zone in zones.items():
            self.assertEqual((zone.name, list(zone.layers)), (f"pcbx region {net}", ["In2.Cu"]))
            vias = [via for via in board.vias if via.net == net]
            self.assertEqual(len(vias), 2, net)                                         # the two pins' vias of the fan-out
            for via in vias:
                self.assertTrue(zone.outline.contains(Point(via.x, via.y)), (net, via.x, via.y))
        written = json.loads((run.out / "fanout.json").read_text(encoding="utf-8"))
        judged = written["regions"]["judge"]
        self.assertEqual(judged["filled_by"], "kicad")
        for net in ("+3V3", "+5V"):                                                     # on KiCad's fill: one piece, both vias in it
            self.assertEqual((judged["rails"][net]["pieces"], judged["rails"][net]["in_fill"], judged["rails"][net]["outside"]),
                             (1, 2, []), judged["rails"][net])
        self.assertEqual(judged["unconnected_on_rails"], {"+3V3": 0, "+5V": 0})
        self.assertEqual(written["reach"], "pcbx.power.Reach")

    def test_regions_with_which_kicad_finds_new_errors_are_taken_back_and_the_fan_out_stays(self):
        refused = {"filled_by": "kicad", "board": "", "errors": 3, "errors_by_type": {"clearance": 3}, "warnings_by_type": {},
                   "unconnected": 0, "unconnected_on_rails": {}, "rails": {}, "necks": {}}
        with mock.patch("pcbx.power.regions.judge", return_value=refused):
            source, run, fanned = self.fanned("refused")
        regions = run.facts["fanout_first"]["regions"]
        self.assertEqual((regions["how"], regions["kept"], regions["zones"], regions["errors_new"]), ("build", False, [], {"clearance": 3}))
        self.assertIn("taken back", regions["said"])
        self.assertEqual(fanned["zones"], [])
        board = Board.load(fanned["board"])
        self.assertEqual([zone.name for zone in board.copper_zones if (zone.name or "").startswith("pcbx region")], [])
        self.assertEqual(len(board.vias), 6)                                            # the fan-out stays

    def test_a_count_of_the_boards_outline_that_rises_by_itself_is_not_held_against_the_regions(self):
        """KiCad counts what is wrong with a board's outline differently from check to check (CHECKER-2's scene of
        buspirate5, 2026-12-08: six checks of ONE saved board count 8, 8, 9, 8, 8, 9 `invalid_outline`), and no region
        touches Edge.Cuts: such a rise alone keeps the regions and is said; beside an error of copper it changes nothing."""
        one_more = {"filled_by": "kicad", "board": "", "errors": 1, "errors_by_type": {"invalid_outline": 1}, "warnings_by_type": {},
                    "unconnected": 0, "unconnected_on_rails": {}, "rails": {}, "necks": {}}
        with mock.patch("pcbx.power.regions.judge", return_value=one_more):
            source, run, fanned = self.fanned("outline")
        regions = run.facts["fanout_first"]["regions"]
        self.assertEqual((regions["how"], regions["kept"], regions["errors_new"], regions["errors_not_theirs"]),
                         ("build", True, {}, {"invalid_outline": 1}), regions)
        self.assertEqual(len(regions["zones"]), 2)
        self.assertEqual(sorted(fanned["zones"]), sorted(regions["zones"]))
        self.assertIn("KiCad counts invalid_outline (1) more than on the board as it came", regions["said"])
        self.assertIn("not held against the regions", regions["said"])
        board = Board.load(fanned["board"])
        self.assertEqual(len([zone for zone in board.copper_zones if (zone.name or "").startswith("pcbx region")]), 2)
        with_copper = {**one_more, "errors": 3, "errors_by_type": {"clearance": 2, "invalid_outline": 1}}
        with mock.patch("pcbx.power.regions.judge", return_value=with_copper):
            source, run, fanned = self.fanned("outline_and_copper")
        regions = run.facts["fanout_first"]["regions"]
        self.assertEqual((regions["kept"], regions["zones"], regions["errors_new"], regions["errors_not_theirs"]),
                         (False, [], {"clearance": 2}, {"invalid_outline": 1}), regions)
        self.assertIn("taken back", regions["said"])
        self.assertIn("clearance (2)", regions["said"])
        self.assertNotIn("invalid_outline", regions["said"])

    def test_without_time_for_kicads_check_no_region_is_drawn(self):
        judged = gate.before_state                                                      # KiCad's own check and fill of the input ...

        def slow(*asked, **named):                                                      # ... said to have taken 5000 s
            return {**judged(*asked, **named), "seconds": 5000.0}

        with mock.patch.object(gate, "before_state", side_effect=slow):
            source, run, fanned = self.fanned("slow", time_limit=3000.0)
        summary = run.facts["fanout_first"]
        self.assertEqual((summary["acted"], summary["vias"]), (True, 6))
        self.assertEqual((summary["regions"]["kept"], summary["regions"]["zones"]), (False, []))
        self.assertIn("no region was drawn: KiCad's check of them takes about 7500 s", summary["regions"]["said"])
        self.assertEqual([zone.name for zone in Board.load(fanned["board"]).copper_zones if (zone.name or "").startswith("pcbx region")], [])


PLANE_OVER_GROUND = {"power_layers": ["In1.Cu"], "region_order": ["+3V3"],
                     "rails": [{"net": "+3V3", "as": "plane", "layer": "In1.Cu"}]}        # In1.Cu is the ground's on the scene


def zones_of(board) -> list:
    return sorted((zone.net, tuple(zone.layers), zone.name or "", int(zone.priority or 0)) for zone in board.copper_zones)


class TheBoardsOwnZonesStand(unittest.TestCase):
    """The plan of F2 against a board that brings zones (royalblue54l_feather.route in small: the scene's ground plane
    lies on In1.Cu, its supply plane - where it has one - on In2.Cu)."""

    def test_what_the_board_carries_itself_is_left_to_it(self):
        def left(board, how: str, layer: str) -> list:
            return first._left_to_the_board(board, [{"net": "+3V3", "as": how, "layer": layer}])

        board = Board.load(scene(WITH_A_PLANE, "left"))                                 # the supply has the designer's plane on In2.Cu
        rows = left(board, "plane", "In1.Cu")                                           # ... and the plan wants it on the ground's layer
        self.assertEqual([(row["net"], row["layer"], row["as"], row["carried"], row["on_its_layer"]) for row in rows],
                         [("+3V3", "In1.Cu", "plane", ["In2.Cu"], False)])
        self.assertIn("the board brings a zone of +3V3 that pcbx did not draw (on In2.Cu)", rows[0]["why"])
        rows = left(board, "region", "In2.Cu")                                          # on the plan's own layer: left as well
        self.assertEqual([(row["carried"], row["on_its_layer"]) for row in rows], [(["In2.Cu"], True)])
        self.assertEqual(left(board, "plane", "In9.Cu"), [])                            # (no such layer: pcbx.power.build says so)

        bare = Board.load(scene(WITH_A_PLANE, "bare", supply_plane=False))              # the supply has no zone at all
        rows = left(bare, "plane", "In1.Cu")                                            # a plane over the ground's zone
        self.assertEqual([(row["carried"], row["on_its_layer"]) for row in rows], [([], False)])
        self.assertIn("In1.Cu carries the board's own zone of GND: a plane of +3V3 would take its copper there", rows[0]["why"])
        self.assertEqual(left(bare, "region", "In1.Cu"), [])                            # a region is shaped in the room the zone leaves
        self.assertEqual(left(bare, "plane", "In2.Cu"), [])                             # a free layer
        bare.add_zone("+3V3", ["F.Cu"], [(11.0, 11.0), (14.0, 11.0), (14.0, 14.0), (11.0, 14.0)], name="a pour", connect_pads="yes")
        self.assertEqual(left(bare, "plane", "In2.Cu"), [])                             # a pour on an outer layer is no copper area of the rail
        bare.add_zone("+3V3", ["In2.Cu"], RING, name="pcbx region +3V3", connect_pads="yes")
        self.assertEqual(left(bare, "region", "In2.Cu"), [])                            # pcbx's own region is not the board's
        self.assertEqual([row["carried"] for row in left(bare, "plane", "In1.Cu")], [[]])

    def test_the_plan_for_the_stage_loses_only_what_pcbx_power_would_draw_all_the_same(self):
        plan = {"power_layers": ["In2.Cu"], "region_order": ["+3V3", "+5V", "+1V8"], "designer": {"kept": "as it is"},
                "rails": [{"net": "+3V3", "as": "region", "layer": "In2.Cu"}, {"net": "+5V", "as": "region", "layer": "In2.Cu"},
                          {"net": "+1V8", "as": "region", "layer": "In2.Cu"}, {"net": "+12V", "as": "track", "layer": None}]}
        left = [{"net": "+3V3", "layer": "In2.Cu", "as": "region", "why": "", "carried": ["In2.Cu"], "on_its_layer": True},
                {"net": "+5V", "layer": "In2.Cu", "as": "region", "why": "", "carried": ["In1.Cu"], "on_its_layer": False}]
        staged = first._for_the_stage(plan, left)
        self.assertEqual([rail["net"] for rail in staged["rails"]], ["+3V3", "+1V8", "+12V"])
        self.assertEqual(staged["region_order"], ["+3V3", "+1V8"])
        self.assertEqual((staged["power_layers"], staged["designer"]), (plan["power_layers"], plan["designer"]))
        self.assertEqual(len(plan["rails"]), 4)                                         # the plan itself is not changed
        self.assertIs(first._for_the_stage(plan, left[:1]), plan)                       # nothing to lose: the plan as it is
        self.assertIs(first._for_the_stage(plan, []), plan)

    def test_the_reach_of_a_rail_the_board_carries_is_the_copper_of_its_own_zones(self):
        """pcbx.power.Reach reads the one rule itself (B-316): the stage hands it the plan as F2 made it."""
        from pcbx import power
        from pcbx.designrules import Rules
        board = Board.load(scene(WITH_A_PLANE, "reach"))
        plan = {"power_layers": ["In1.Cu"], "region_order": ["+3V3", "+5V"],
                "rails": [{"net": "+3V3", "as": "plane", "layer": "In1.Cu"}, {"net": "+5V", "as": "plane", "layer": "In1.Cu"}]}
        left = first._left_to_the_board(board, power.rails_of(plan))
        self.assertEqual([(row["net"], row["carried"]) for row in left], [("+3V3", ["In2.Cu"]), ("+5V", [])])
        with tried(BOTH):
            reach = power.Reach(board, plan, {"nets": {}}, Rules(board, None, None))
        self.assertEqual(sorted(reach.rails), ["+3V3"])                                 # +5V has no copper area here: it is not asked
        self.assertEqual(reach.rails["+3V3"]["carried"], ["In2.Cu"])
        self.assertTrue(reach.ok("+3V3", 20.0, 20.0))                                   # inside the designer's plane (10.6 .. 29.4)
        self.assertFalse(reach.ok("+3V3", 5.0, 20.0))                                   # ... and beside it
        self.assertEqual([round(value, 6) for value in reach.nearest("+3V3", 5.0, 20.0)], [10.6, 20.0])
        self.assertFalse(reach.ok("+5V", 20.0, 20.0))
        self.assertIsNone(reach.nearest("+5V", 20.0, 20.0))

    def hook(self, name: str, supply_plane: bool):
        source = scene(WITH_A_PLANE, name, supply_plane=supply_plane)
        with tried(BOTH), mock.patch("pcbx.power.layers", return_value=json.loads(json.dumps(PLANE_OVER_GROUND))):
            run, handed = stage(source)
            return source, run, first.before_the_router(run, *handed)

    def as_it_came(self, source, run, fanned, why: str):
        """No zone was drawn, the board's zones are what they were, and all four pins have their via."""
        self.assertIsNotNone(fanned)
        summary = run.facts["fanout_first"]
        self.assertEqual((summary["pins"], summary["served"], summary["vias"], summary["unserved"]), (4, 4, 4, 0), summary)
        regions = summary["regions"]
        self.assertEqual((regions["how"], regions["kept"], regions["zones"], regions["rails"], regions["errors_new"]),
                         (None, True, [], 0, {}), regions)
        self.assertEqual([(row["net"], row["layer"]) for row in regions["left_to_the_board"]], [("+3V3", "In1.Cu")])
        self.assertIn(why, regions["left_to_the_board"][0]["why"])
        self.assertIn("no region was drawn - left to the board as it came: +3V3 on In1.Cu: ", regions["said"])
        self.assertEqual(fanned["zones"], [])
        board, was = Board.load(fanned["board"]), Board.load(source)
        self.assertEqual(zones_of(board), zones_of(was))                                # none more, none changed
        self.assertEqual([zone.name for zone in board.copper_zones if (zone.name or "").startswith("pcbx region")], [])
        self.assertEqual(sorted((via.net, under_the_body(board, (via.x, via.y))) for via in board.vias),
                         [("+3V3", True), ("+3V3", True), ("GND", True), ("GND", True)])
        written = json.loads((run.out / "fanout.json").read_text(encoding="utf-8"))
        self.assertIsNone(written["regions"])
        logged = (run.out / "log.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len([line for line in logged if "fan-out first, F2: 1 rail(s) of the plan are left to the board" in line]), 1)
        self.assertEqual(len([line for line in logged if "the regions of F2 (none drawn): no region was drawn" in line]), 1)
        return board

    def test_no_plane_is_drawn_over_the_ground_of_a_board_whose_rail_has_its_own_plane(self):
        source, run, fanned = self.hook("own_plane", True)
        board = self.as_it_came(source, run, fanned, "the board brings a zone of +3V3 that pcbx did not draw (on In2.Cu)")
        plane = next(zone for zone in board.copper_zones if zone.net == "+3V3")
        for via in board.vias:
            if via.net == "+3V3":                                                       # the pins' vias stand in the designer's plane
                self.assertTrue(plane.outline.contains(Point(via.x, via.y)), (via.x, via.y))

    def test_a_rail_without_a_zone_gets_no_plane_on_another_nets_layer_and_its_pins_are_fanned_out_as_without_f2(self):
        source, run, fanned = self.hook("no_zone", False)
        board = self.as_it_came(source, run, fanned, "In1.Cu carries the board's own zone of GND")
        self.assertEqual(sorted({zone.net for zone in board.copper_zones}), ["GND"])


@unittest.skipIf(QUICK, "slow: `pcbx route` end to end on the scenes, with KiCad's judge (about two minutes)")
class TheStage(unittest.TestCase):
    def route(self, source: Path, switches: str, *extra):
        out = source.parent.parent / f"route_{uuid.uuid4().hex[:6]}"
        before = {path.name: sha_of(path) for path in sorted(source.parent.iterdir()) if path.is_file()}
        said, errors = io.StringIO(), io.StringIO()
        with tried(switches), redirect_stdout(said), redirect_stderr(errors):
            try:
                code = cli.main(["route", str(source), "--out", str(out), *[str(value) for value in extra]])
            except SystemExit as leave:
                code = leave.code
        self.assertEqual({path.name: sha_of(path) for path in sorted(source.parent.iterdir()) if path.is_file()}, before)     # HR-OUT-01
        run = json.loads((out / "run.json").read_text(encoding="utf-8")) if (out / "run.json").is_file() else {}
        return code, out, run, errors.getvalue()[-1500:]

    def test_the_published_board_carries_the_fan_out_and_the_judge_accepts_it(self):
        source = scene(WITH_A_PLANE, "stage")
        code, out, run, said = self.route(source, BOTH)
        self.assertEqual(code, 0, said)
        self.assertEqual((run["connections_open"], run["gate"]), (0, {"ok": True, "breaks": []}))
        summary = run["fanout_first"]
        self.assertEqual((summary["acted"], summary["published"], summary["served"], summary["vias"]), (True, True, 4, 4))
        laid = json.loads((out / "fanout.json").read_text(encoding="utf-8"))
        result = Board.load(out / "scene.kicad_pcb")
        there = {via.uuid: via for via in result.vias}
        for row in laid["parts"][0]["vias"]:                                            # every via of the fan-out is on the result
            self.assertIn(row["uuid"], there, row)
            self.assertTrue(under_the_body(result, row["at"]), row)
        tracks = {track.uuid for track in result.tracks}
        for row in laid["parts"][0]["stubs"]:
            self.assertIn(row["uuid"], tracks, row)
        self.assertEqual(run["gate_detail"]["drc"]["after"]["unconnected"], 0)
        self.assertEqual(run["gate_detail"]["drc"]["after"]["errors"], run["gate_detail"]["drc"]["before"]["errors"])
        log = (out / "log.txt").read_text(encoding="utf-8")
        self.assertIn("8 tracks and vias of 2 nets were laid before this stage (the fan-out before the router)", log)

    def test_without_the_switches_the_run_does_not_know_the_hook(self):
        source = scene(WITH_A_PLANE, "plain")
        code, out, run, said = self.route(source, "")
        self.assertEqual(code, 0, said)
        self.assertNotIn("fanout_first", run)
        self.assertFalse((out / "fanout.json").exists())
        self.assertNotIn("fan-out", (out / "log.txt").read_text(encoding="utf-8"))

    def test_the_regions_are_declared_regions_of_the_result(self):
        source = scene(TWO_RAILS, "declared", supply_plane=False)
        with mock.patch("pcbx.power.layers", return_value=json.loads(json.dumps(PLAN))):
            code, out, run, said = self.route(source, BOTH)
        self.assertIn(code, (0, 1), said)
        self.assertEqual(run["gate"], {"ok": True, "breaks": []})
        self.assertEqual(run["fanout_first"]["regions"]["kept"], True)
        self.assertEqual(run["declared_regions"], ["+3V3 @ In2.Cu", "+5V @ In2.Cu"])
        result = Board.load(out / "scene.kicad_pcb")
        zones = {zone.net: zone for zone in result.copper_zones if (zone.name or "").startswith("pcbx region")}
        self.assertEqual(sorted(zones), ["+3V3", "+5V"])
        self.assertEqual(sorted(run["new_items"]["zones"]), sorted(zone.uuid for zone in zones.values()))     # declared by uuid too
        for net, zone in zones.items():                                                 # ... and each still holds its two vias of the fan-out
            inside = [via for via in result.vias if via.net == net and zone.outline.contains(Point(via.x, via.y))]
            self.assertGreaterEqual(len(inside), 2, net)
        self.assertEqual(run["connections_open"], 0, run["nets_open"])

    def test_a_run_whose_time_ends_before_a_board_passed_the_judge_publishes_the_input_without_the_fan_out(self):
        source = scene(WITH_A_PLANE, "unchanged")
        real = first.before_the_router

        def then_the_time_is_over(run, *handed):
            fanned = real(run, *handed)
            run.options["time_limit"] = run.seconds() + 0.5                             # nothing more fits into what is left
            return fanned
        judge = Run.judge

        def refuses(self, *asked, **named):                                             # ... and the judge refuses what it is shown
            verdict = dict(judge(self, *asked, **named))
            verdict.update(ok=False, breaks=[{"rule": "HR-TEST", "detail": "refused by the test"}])
            return verdict
        with mock.patch.object(first, "before_the_router", then_the_time_is_over), mock.patch.object(Run, "judge", refuses):
            code, out, run, said = self.route(source, BOTH, "--time-limit", "600")
        self.assertEqual(code, 1, said)
        self.assertEqual((run["returned_unchanged"], run["returned_checkpoint"]), (True, False))
        self.assertEqual(sha_of(out / "scene.kicad_pcb"), sha_of(source))               # byte for byte the input
        self.assertEqual(run["new_items"], {"tracks": [], "vias": [], "zones": []})
        self.assertEqual((run["fanout_first"]["acted"], run["fanout_first"]["published"]), (True, False))
        self.assertEqual(run["connections_open"], run["connections_total"])             # counted on the board that is published


if __name__ == "__main__":
    unittest.main()
