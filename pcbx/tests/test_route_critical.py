"""
B-303 - the critical nets: laid first, sized for their current, locked.

  * CASE-006: the order of a fan-out at its two ends - reversed order gives the crossing pairs, equal order none;
  * CASE-005: a pad that hangs on a pour is not cut off by a route round it - the route goes another way or the pad
    gets its own connection first; KiCad's fill is the judge (and without the guard the same route does cut it);
  * CASE-036: a supply net above 1 A on a board with a power layer is copper of that layer - its pads get vias into
    the region, there is no trunk through the signal layers;
  * public_devobordo and esc_rev1: the critical nets are laid in their order (crystals, pairs, fast nets, nets with
    a current, gate drives) and locked; fast nets only on layers with a reference (HR-SI-01); no track of a net with
    a current narrower than rules.json allows (HR-PWR-01, N-011); KiCad finds no new DRC error - where its fill makes
    one that the stage cannot see beforehand (a pad that a cut pour reaches with one thermal spoke), the one piece of
    copper nearest to it goes, as in the stage, and then there is none.

Needs KiCad. PCBX_QUICK=1 leaves out the H743 and the ESC.
"""
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

import numpy as np
import shapely

from pcbx import classify, gate, kicad, layerplan, rules as rules_module
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.project import Project
from pcbx.route import topology
from pcbx.route.core import Router
from pcbx.route.critical import route_critical
from pcbx.route.power import Pours, ensure_region, join_to_plane, release, route_power_net
from pcbx.rules import currents

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_critical_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
STAGE = {"crystal": 0, "pair": 1, "fast": 2, "power": 3, "gate": 4}       # fast nets before the supplies: their reference stays whole (HR-SI-02)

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
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "N1")
	(net 2 "WALL")
	(net 3 "GND")
"""
NETS = {"N1": 1, "WALL": 2, "GND": 3}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def pour_fixture() -> Path:
    """CASE-005 as a board: pads A (N1), B (GND), C (N1) in a row 1 mm apart, a wall of another net 0.4 mm above the
    row, a ground pour on the same layer and a second ground pad D far away. B is joined to D by the pour alone, and
    the pour reaches B only from below. -> the board file as KiCad filled it."""
    text = HEAD
    for number, (ref, x, y, net) in enumerate([("A", 14, 15, "N1"), ("B", 15, 15, "GND"), ("C", 16, 15, "N1"), ("D", 12, 18, "GND")]):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {NETS[net]} "{net}") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"pour_{uuid.uuid4().hex[:6]}"
    (folder / "draw").mkdir(parents=True)
    (folder / "filled").mkdir()
    drawn = folder / "draw" / "pour.kicad_pcb"
    drawn.write_text(text, encoding="utf-8")
    board = Board.load(drawn)
    board.seed_uuids(0)
    board.add_track("WALL", "F.Cu", (13, 14.2), (17, 14.2), 0.2)
    board.add_zone("GND", ["F.Cu"], [(10.7, 10.7), (19.3, 10.7), (19.3, 19.3), (10.7, 19.3)], name="ground pour", clearance=0.2,
                   min_thickness=0.25, connect_pads="yes")
    with_zone = board.save(folder / "draw" / "zone.kicad_pcb")
    filled = folder / "filled" / "pour.kicad_pcb"
    kicad.refill_zones(with_zone, filled)
    return filled


def verdict(board: Board, folder: Path) -> dict:
    return gate.drc_filled(board.save(folder / "pour.kicad_pcb"), folder / "drc")


class FanOutOrder(unittest.TestCase):
    def test_case_006_reversed_order_gives_the_crossing_pairs(self):
        nets = ["SCK", "MISO", "MOSI", "CS"]
        reversed_pairs = topology.order_conflicts(nets, nets[::-1])
        self.assertEqual(len(reversed_pairs), 6)
        self.assertEqual({frozenset(pair) for pair in reversed_pairs}, {frozenset((a, b)) for i, a in enumerate(nets) for b in nets[i + 1:]})
        self.assertEqual(topology.order_conflicts(nets, list(nets)), [])
        self.assertEqual(topology.order_conflicts({"a": 0.0, "b": 1.0, "c": 2.0}, {"a": 5.0, "c": 6.0, "b": 7.0}), [("b", "c")])
        self.assertEqual(topology.order_conflicts(["a", "b", "x"], ["b", "a", "y"]), [("a", "b")])       # nets at one end only are ignored
        self.assertEqual(len(topology.layer_changes(reversed_pairs)), 3)                 # three of four change layer
        self.assertEqual(topology.layer_changes([("b", "c")]), ["b"])
        self.assertEqual(topology.row_order({"p3": (3.0, 1.0), "p1": (1.0, 1.02), "p2": (2.0, 0.99)}), ["p1", "p2", "p3"])
        self.assertEqual(topology.row_order({"top": (5.0, 1.0), "low": (5.0, 3.0)}), ["top", "low"])


class PadsOnPours(unittest.TestCase):
    def route_n1(self, guarded: bool):
        board = Board.load(pour_fixture())
        board.seed_uuids(0)
        folder = Path(board.path).parent
        before = gate.drc_filled(board.path, folder / "before")
        self.assertEqual((before["unconnected"], sorted(before["unconnected_by_net"])), (1, ["N1"]))     # the pour joins B and D
        router = Router(board, Rules(board, None, None))
        self.assertIsNotNone(router.connectivity)
        self.assertEqual(len(router.groups("GND")), 1)                                   # KiCad's fill is read: one group
        pours = Pours(router)
        self.assertEqual(pours.partition("GND"), {"B.1": 0, "D.1": 0})
        if guarded:
            router.guards = [pours]
            router.release = lambda net, pad: release(router, pours, net, pad)
        result = router.route_net("N1")
        self.assertEqual((result["routed"], result["open"]), (1, 0), result["reasons"])
        return board, router, verdict(board, folder / "after")

    def test_case_005_a_route_does_not_cut_a_pad_off_its_pour(self):
        board, router, after = self.route_n1(guarded=True)
        self.assertEqual(after["unconnected"], 0, after["unconnected_by_net"])           # N1 is joined and GND still is
        self.assertEqual(after["errors"], 0, after["errors_by_type"])
        below = [track for track in board.tracks if track.net == "N1" and track.layer == "F.Cu"
                 and min(track.start[0], track.end[0]) < 15.0 < max(track.start[0], track.end[0])
                 and 15.3 < max(track.start[1], track.end[1]) < 17.0]
        ground = [item for item in router.laid if item.net == "GND"]
        self.assertTrue(not below or ground)             # N1 went another way, or B got its own ground first

    def test_without_the_guard_the_same_route_cuts_the_pad_off(self):
        _board, _router, after = self.route_n1(guarded=False)
        self.assertEqual(sorted(after["unconnected_by_net"]), ["GND"])                   # the failure of CASE-005, on this fixture


class CopperWithoutAPad(unittest.TestCase):
    def test_copper_of_a_supply_net_that_joins_no_pad_does_not_stop_the_net(self):
        """BUILDER-C, 2026-12-01 (`pcbx all` on public_rp2040_minimal ended with exit code 4): on a board that came
        filled, Router.groups lists copper of a net that joins no pad - a track left dangling - as a group of its
        own, and route_power_net asked that group for the name of its first pad. Now it is one more piece to join,
        and a reason that needs a name calls it by its place."""
        from pcbx.route.power import _named
        board = Board.load(pour_fixture())
        board.seed_uuids(0)
        dangling = board.add_track("N1", "B.Cu", (12.0, 12.0), (13.5, 12.0), 0.2)
        router = Router(board, Rules(board, None, None))
        self.assertIsNotNone(router.connectivity)
        self.assertEqual(sorted(len(group["pads"]) for group in router.groups("N1")), [0, 1, 1])
        pours = Pours(router)
        router.guards = [pours]
        router.release = lambda net, pad: release(router, pours, net, pad)
        result = route_power_net(router, pours, "N1")
        self.assertEqual(result["connections"], 2)
        self.assertEqual(result["routed"] + result["open"], 2, result)
        together = [sorted(pad.name for pad in group["pads"]) for group in router.groups("N1")]
        self.assertIn(["A.1", "C.1"], together)                                          # the pads are joined whatever becomes of the piece
        self.assertEqual(_named({"pads": [], "items": [dangling]}), "copper without a pad at (12.00, 12.00)")
        self.assertEqual(_named({"pads": [], "cells": {(0, 1, 2): (15.0, 16.5)}}), "copper without a pad at (15.00, 16.50)")
        self.assertEqual(_named({"pads": [], "cells": {}}), "copper without a pad")
        self.assertEqual(_named({"pads": board.net_pads()["N1"][:1]}), "A.1")


class WholeStage(unittest.TestCase):
    def prepare(self, name: str):
        source = sorted((ROOT / "bench" / "boards" / name / "route").glob("*.kicad_pcb"))[0]
        folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
        project = Project.open(source).copy_to(folder / "work")
        classes = classify.classify_nets(project)
        plan = layerplan.plan(project, classes)
        rules_json = rules_module.derive(project, classes, currents.estimate(project, classes), plan=plan)
        rules_module.emit(project, rules_json)
        filled = project.copy_to(folder / "filled")
        kicad.refill_zones(project.pcb_path, filled.pcb_path)
        project = Project.open(filled.pcb_path)
        board = project.board()
        board.seed_uuids(0)
        return source, folder, project, board, classes, plan, rules_json

    def judge(self, source, folder, project, board, again: str = ""):
        target = board.save(folder / f"routed{again}" / source.name)
        for extra in project.dir.glob(f"{source.stem}.kicad_*"):
            if extra.suffix != ".kicad_pcb":
                shutil.copyfile(extra, target.parent / extra.name)
        return gate.drc_filled(source, folder / f"drc_before{again}"), gate.drc_filled(target, folder / f"drc_after{again}"), target

    def check_stage(self, name: str, kinds: set, seconds: float = None):
        source, folder, project, board, classes, plan, rules_json = self.prepare(name)
        router = Router(board, project.rules(), rules_json, plan)
        already = len(board.tracks) + len(board.vias)
        result = route_critical(router, classes)
        # laid first, in the order of the stages, and locked
        stages = [STAGE[kind] for kind, _net in result["order"]]
        self.assertEqual(stages, sorted(stages), name)
        self.assertTrue(kinds <= {kind for kind, _net in result["order"]}, result["order"])
        self.assertEqual(result["locked"], len(result["items"]), name)
        self.assertEqual(len(board.tracks) + len(board.vias) - already, len(result["items"]), name)
        self.assertGreater(result["routed"], 0.5 * result["connections"], name)
        before, after, target = self.judge(source, folder, project, board)
        taken: set = set()
        if any(count > before["errors_by_type"].get(kind, 0) for kind, count in after["errors_by_type"].items()):
            # What the critical stage cannot see before KiCad fills: a pour that new copper cut can reach a pad with one
            # thermal spoke where it had none (esc_rev1, 2026-12-01: pad Q10.3 of GND, a gate track 1.5 mm away - no
            # spoke was lost, so nobody could name the track). The stage's own remedy for a finding of KiCad that nobody
            # explains is the piece of copper nearest to the place KiCad names (pcbx.route.run._beside_kicads_findings):
            # applied ONCE here - one connection, not a clean-up - and KiCad is asked again.
            from pcbx.route import ripup
            from pcbx.route.run import _beside_kicads_findings, _pieces_of
            taken = _pieces_of(router, board, _beside_kicads_findings(router, before, {"after_report": after["report"]}))
            gone = [item for item in router.laid if item.uuid in taken]
            self.assertTrue(gone, f"{name}: new errors {after['errors_by_type']} and no copper of the stage beside them")
            self.assertEqual(len({item.net for item in gone}), 1, f"{name}: {sorted({item.net for item in gone})}")
            for item in gone:
                board.remove(item)
            ripup.refresh(router)
            before, after, target = self.judge(source, folder, project, board, again="_2")
        written = Board.load(target)
        mine = {item.uuid for item in result["items"]} - taken
        locked = [item for item in list(written.tracks) + list(written.vias) if item.uuid in mine]
        self.assertEqual(len(locked), len(mine), name)
        self.assertTrue(all(item.locked for item in locked), name)
        # a piece is laid once (CHECKER-V, 2026-12-02: 4 of 241 new tracks of this stage lay on another one on
        # public_devobordo, 108 of 560 on esc_rev1): no two tracks of the stage share net, layer, both ends and width
        seen: dict = {}
        for track in written.tracks:
            if track.uuid in mine:
                key = (track.net, track.layer, tuple(sorted((tuple(round(v, 4) for v in track.start), tuple(round(v, 4) for v in track.end)))),
                       round(track.width, 4))
                seen[key] = seen.get(key, 0) + 1
        self.assertEqual({key: count for key, count in seen.items() if count > 1}, {}, name)
        # HR-SI-01: fast nets only on the layers rules.json allows them; HR-PWR-01 / N-011: no track below the stub width
        for track in written.tracks:
            if track.uuid not in mine:
                continue
            entry = rules_json["nets"].get(track.net)
            if not entry:
                continue
            if entry["class"] in ("clock_crystal", "high_speed", "diff_pair"):
                self.assertIn(track.layer, entry["layers_allowed"], f"{name} {track.net}")
            if entry["amps"]:
                least = entry["stub_width_mm"][track.layer]
                necks = [item["width_mm"] for item in entry["neck"].values()]
                self.assertGreaterEqual(track.width, min([least] + necks) - 1e-6, f"{name} {track.net} on {track.layer}")
        # every open connection of a critical net has its reason; KiCad finds no new error of any kind (after the one
        # remedy above, where it was needed)
        for net, entry in result["nets"].items():
            if entry["open"]:
                self.assertTrue(entry["reasons"], f"{name} {net}")
        for kind, count in after["errors_by_type"].items():
            self.assertLessEqual(count, before["errors_by_type"].get(kind, 0), f"{name}: new {kind}")
        self.assertLess(after["unconnected"], before["unconnected"], name)
        return result, rules_json, written, after

    def test_public_devobordo_critical_nets_first_and_locked(self):
        result, rules_json, written, after = self.check_stage("public_devobordo", {"crystal", "pair", "power", "fast"})
        self.assertNotIn("GND", after["unconnected_by_net"])                             # ground is whole after the stage
        ground = result["nets"]["GND"]
        self.assertGreater(ground["plane_pads"] + ground["routed"], 0)
        usb = [net for kind, net in result["order"] if kind == "pair"]
        self.assertEqual(len(usb), 4)

    @unittest.skipIf(QUICK, "slow: the ESC with its inherited power zones")
    def test_esc_rev1_critical_nets_first_and_locked(self):
        result, rules_json, written, _after = self.check_stage("esc_rev1", {"power", "gate"})
        heavy = [net for net, entry in rules_json["nets"].items() if entry["amps"] and entry["amps"] > 20]
        self.assertGreaterEqual(len(heavy), 6)
        for net in heavy:                                # 24.7 A cannot be a track: nothing narrower was laid instead
            trunk = max(rules_json["nets"][net]["width_min_mm"].values())
            self.assertGreater(trunk, 20.0)
            for reason in result["nets"][net]["reasons"]:
                # (B-364: a group of vias that is too small for the current the judge reads there is taken back by
                # pcbx.route.power.fit_to_the_judge with its own sentence - "taken back at (115.50, 50.45): 2 via(s) where
                # the judge reads 24.7 A (...) - 16 are needed (E11)" - the honest reason of such a net)
                self.assertTrue("wider than a track can be" in reason or "exact check" in reason or "no " in reason
                                or "are needed (E11)" in reason, reason)

    @unittest.skipIf(QUICK, "slow: the H743 (classification, KiCad's fill, 8 layers)")
    def test_case_036_a_supply_above_1_a_is_copper_of_the_power_layer(self):
        source, folder, project, board, classes, plan, rules_json = self.prepare("h743_fc")
        self.assertEqual(plan["power_layer"], "In3.Cu")
        router = Router(board, project.rules(), rules_json, plan)
        pours = Pours(router)
        router.guards = [pours]
        net = "/5V_BEC"
        self.assertEqual(rules_json["nets"][net]["amps"], 3.0)
        zone = ensure_region(router, pours, net)
        self.assertIsNotNone(zone)
        self.assertIn("In3.Cu", zone.layers)
        self.assertIn((net, router.fields.layer_index["In3.Cu"]), pours.zones)
        result = route_power_net(router, pours, net)
        self.assertGreater(result["plane_pads"], 2, result["reasons"])
        mine = [item for item in router.laid if item.net == net]
        tracks = [item for item in mine if type(item).__name__ == "Track"]
        vias = [item for item in mine if type(item).__name__ == "Via"]
        self.assertGreaterEqual(len(vias), result["plane_pads"])
        self.assertEqual({track.layer for track in tracks} - {"F.Cu", "B.Cu", "In3.Cu"}, set())      # no trunk through the signal layers inside
        stubs = sorted(track.length for track in tracks)
        self.assertLess(stubs[len(stubs) // 2], 3.0)                                     # the usual piece is a stub from a pad to its via
        entry = rules_json["nets"][net]
        for track in tracks:
            self.assertGreaterEqual(track.width, min([entry["stub_width_mm"][track.layer]] + [n["width_mm"] for n in entry["neck"].values()]) - 1e-6)


class NewRegions(unittest.TestCase):
    """D-127: a supply region pcbx draws itself is a trunk as wide as its current asks - not the hull of the pads -
    and hard copper for every other net from the moment it is drawn."""

    @unittest.skipIf(QUICK, "slow: the H743 without its designer's supply regions, filled by KiCad twice")
    def test_d127_a_region_pcbx_draws_is_a_trunk_and_no_via_of_another_net_cuts_into_it(self):
        from pcbx.route.grid import rasterise
        from pcbx.route.power import plan_region
        source = ROOT / "bench" / "boards" / "h743_fc" / "route" / "H743_FC.kicad_pcb"
        folder = TMP / f"regions_{uuid.uuid4().hex[:6]}"
        original = Project.open(source)
        classes = classify.classify_nets(original)
        plan = layerplan.plan(original, classes)
        rules_json = rules_module.derive(original, classes, currents.estimate(original, classes), plan=plan)
        bare = Board.load(source)
        for zone in [zone for zone in bare.copper_zones if zone.net in plan["supply_nets"] and "In3.Cu" in zone.layers]:
            bare.remove(zone)                                 # the power layer as a place row has it: without the designer's regions
        stripped = bare.save(folder / "stripped" / source.name)
        kicad.copy_project_context(source.parent, stripped.parent, source.stem, source.stem, with_schematic=False)
        kicad.copy_project_context(source.parent, folder / "filled", source.stem, source.stem, with_schematic=False)
        kicad.refill_zones(stripped, folder / "filled" / source.name)
        project = Project.open(folder / "filled" / source.name)
        board = project.board()
        board.seed_uuids(0)
        router = Router(board, project.rules(), rules_json, plan)
        pours = Pours(router)
        signal = "/BUZZER"
        parameters = router.parameters(signal)
        sites_before = int(router.fields.via_ok(signal, parameters["via"][0], parameters["via"][1], parameters["clearance"]).sum())
        net = "/5V_BEC"
        zone = plan_region(router, pours, net)
        self.assertIsNotNone(zone)
        self.assertEqual((zone.layers, zone.name), (["In3.Cu"], f"pcbx region {net}"))
        outline = board.outline.area
        hull = shapely.MultiPoint([tuple(pad.pos) for pad in board.net_pads()[net]]).convex_hull.area
        self.assertGreater(hull, 0.5 * outline)                # the hull of its 24 pads covers most of the board ...
        self.assertLess(zone.outline.area, 0.15 * outline)     # ... the trunk a tenth of it (measured: 125.6 mm2 of 1288)
        self.assertEqual(zone.outline.geom_type, "Polygon")
        # hard copper for other nets at once: no via site of a signal net on or beside it, in the fields of the router
        inside = rasterise(zone.outline, router.grid)
        sites = router.fields.via_ok(signal, parameters["via"][0], parameters["via"][1], parameters["clearance"]).astype(bool)
        self.assertEqual(int((sites & inside).sum()), 0)
        self.assertLess(sites_before - int(sites.sum()), 0.25 * sites_before)      # and it closes a share of the via sites, not the board
        served = [pad.name for pad in board.net_pads()[net] if pours.targets(net, pad)]     # pads that find it for their via
        self.assertGreaterEqual(len(served), 10, served)                               # measured: 14 of the 24 pads within 4 mm
        self.assertTrue({"L301.2", "C305.1", "C307.1"} <= set(served), served)         # the converter's output is on it
        # KiCad fills it in one piece, as large as it was drawn (it was laid clear of every other net's copper)
        saved = board.save(folder / "region" / source.name)
        kicad.copy_project_context(source.parent, saved.parent, source.stem, source.stem, with_schematic=False)
        kicad.refill_zones(saved, folder / "region_filled" / source.name)
        filled = next(item for item in Board.load(folder / "region_filled" / source.name).copper_zones if item.name == zone.name)
        fill = filled.fill("In3.Cu")
        self.assertEqual(len(getattr(fill, "geoms", [fill])), 1)
        self.assertGreater(fill.area, 0.9 * zone.outline.area)


# ----------------------------------------------------------------------------------------------- B-313
FOUR = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
HEAD_FOUR = HEAD.replace('\t\t(2 "B.Cu" signal)\n', '\t\t(4 "In1.Cu" signal)\n\t\t(6 "In2.Cu" signal)\n\t\t(2 "B.Cu" signal)\n')


def current_rules(net: str, amps: float, wide: float, pad_amps=None, layers=("F.Cu", "B.Cu"), via=(0.6, 0.3), per_via: float = 10.0) -> dict:
    """rules.json as far as the router reads it for one net with a current: `wide` mm for the whole current on every
    layer, 0.2 mm (the project's own minimum) for a conductor that carries nothing."""
    inputs = {"project_min_mm": 0.2, "project_width_mm": 0.2, "dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "plane_area_in2": None,
              "plane_dist_mm": None, "mode": "revised"}
    return {"nets": {net: {"class": "power_rail", "amps": amps, "pad_amps": dict(pad_amps or {}), "clearance_mm": 0.2,
                           "width_mm": {name: wide for name in layers}, "width_min_mm": {name: wide for name in layers},
                           "stub_width_mm": {name: 0.2 for name in layers}, "width_inputs": {name: dict(inputs) for name in layers},
                           "neck": {}, "via": {"diameter": via[0], "drill": via[1], "count": 1, "amps_per_via": per_via},
                           "layers_allowed": list(layers)}}}


def pads_board(pads, layers=("F.Cu", "B.Cu"), name: str = "b313") -> Board:
    """A 10 x 10 mm board (corner 10, 10) with one 0.6 mm SMD pad per entry (ref, x, y, net) on F.Cu."""
    text = HEAD_FOUR if len(layers) == 4 else HEAD
    for number, (ref, x, y, net) in enumerate(pads):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {NETS[net]} "{net}") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "board.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def filled_zone(board: Board, net: str, layer: str, box) -> object:
    """A zone whose fill is its rectangle, written as KiCad would save it (the router reads a fill without KiCad)."""
    from pcbx import sexpr
    x0, y0, x1, y1 = box
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    zone = board.add_zone(net, [layer], ring, clearance=0.2, min_thickness=0.25, connect_pads="yes")
    zone.node.append(sexpr.build(["filled_polygon", ["layer", sexpr.Q(layer)], ["pts"] + [["xy", x, y] for x, y in ring]], indent=2))
    return zone


def filled_shape(board: Board, net: str, layer: str, ring) -> object:
    """A zone whose fill is the polygon `ring`, written as KiCad would save it."""
    from pcbx import sexpr
    zone = board.add_zone(net, [layer], list(ring), clearance=0.2, min_thickness=0.25, connect_pads="yes")
    zone.node.append(sexpr.build(["filled_polygon", ["layer", sexpr.Q(layer)], ["pts"] + [["xy", x, y] for x, y in ring]], indent=2))
    return zone


class TheJudgesReading(unittest.TestCase):
    """B-313: the router reads the copper of a net with a current as the judge does - with the judge's own graph
    (pcbx.checker.checks_current.CopperGraph, N-011) - before the judge is asked. Measured on the refused H743 board of
    2026-12-01 (judgement 5 of tmp/builder/route_runs/h743_fc_after): the 6 track pieces and 4 via groups the gate named
    for /5V_BEC and /GND are the 10 this reading named, none more. Of the 6 pieces, 5 were stubs in series shorter
    than the tracks are wide - since K-219 (N-011b: a joint is counted once) the judge reads those as bridges, and so
    does the router, because it is the judge's graph; 1 was doubled by fill of the net's own zone: a real second way,
    read at the net's whole current then and now."""

    def laid(self, router, pieces, width: float = 0.2):
        from pcbx.route.core import Transaction
        transaction = Transaction(router)
        transaction.lay([{"kind": "track", "net": "N1", "layer": "F.Cu", "start": start, "end": end, "width": width}
                         for start, end in zip(pieces, pieces[1:])])
        return transaction.commit()

    def router_with_a_doubled_stub(self, wall: bool = False):
        """N1 with 2 A: pad A carries nothing (0 A), pad C the net's current; the whole current needs 0.5 mm. A fill
        of the net's own zone joins the two pads round the bottom (a U of 0.5 - 0.6 mm), and a stub of 0.2 mm joins
        them straight: two ways from A to C."""
        board = pads_board([("A", 12, 15, "N1"), ("C", 18, 15, "N1")])
        filled_shape(board, "N1", "F.Cu", [(11.7, 14.7), (12.3, 14.7), (12.3, 16.5), (17.7, 16.5), (17.7, 14.7), (18.3, 14.7),
                                          (18.3, 17.0), (11.7, 17.0)])
        if wall:
            board.add_track("WALL", "F.Cu", (14.0, 15.5), (16.0, 15.5), 0.2)       # 0.5 mm has no room beside it, 0.2 mm has
        router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5, {"A.1": 0.0}))
        items = self.laid(router, [(12.0, 15.0), (18.0, 15.0)])
        return board, router, items

    def test_n011b_a_short_piece_in_series_is_a_bridge_for_the_router_as_it_is_for_the_judge(self):
        """A stub of 0.2 mm from a 0 A pad in three pieces - 3 mm, a jog of 0.14 mm, 2.9 mm. Before K-219 the judge read
        the jog at the net's whole current (the round end of its neighbour reaches past it: 'mesh'); a joint is
        counted once now (N-011b), the jog is a bridge with the bridge's current, and the router - reading the same
        graph - leaves the stub as it is."""
        from pcbx.route.power import fit_to_the_judge, small_for_the_judge
        board = pads_board([("A", 12, 15, "N1"), ("C", 18, 15.1, "N1")])
        router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5, {"A.1": 0.0}))
        self.laid(router, [(12.0, 15.0), (15.0, 15.0), (15.1, 15.1), (18.0, 15.1)])
        self.assertEqual(small_for_the_judge(router, "N1"), [])
        fitted = fit_to_the_judge(router, None, "N1")
        self.assertEqual((fitted["widened"], fitted["taken_back"]), (0, 0))
        self.assertEqual(sorted(round(track.width, 3) for track in board.tracks if track.net == "N1"), [0.2, 0.2, 0.2])

    def test_a_stub_that_the_fill_of_its_own_net_doubles_is_read_at_the_whole_current_and_laid_again_wider(self):
        from pcbx.route.power import fit_to_the_judge, small_for_the_judge
        board, router, items = self.router_with_a_doubled_stub()
        found = small_for_the_judge(router, "N1")
        self.assertEqual([(entry["kind"], entry["item"].uuid, entry["why"], entry["needs"]) for entry in found],
                         [("track", items[0].uuid, "mesh", 0.5)])                  # no bridge: the fill joins the same two pads
        self.assertEqual(found[0]["amps"], 2.0)
        fitted = fit_to_the_judge(router, None, "N1")
        self.assertEqual((fitted["widened"], fitted["taken_back"]), (1, 0))
        self.assertEqual(small_for_the_judge(router, "N1"), [])
        self.assertEqual([round(track.width, 3) for track in board.tracks if track.net == "N1"], [0.5])
        self.assertEqual(len(router.laid), 1)
        self.assertEqual(small_for_the_judge(router, "WALL"), [])                      # a net without a current: nothing to read

    def test_a_piece_is_laid_once(self):
        """CHECKER-V's finding 5 of the B-303 verification: the same track piece - net, layer, both ends, width - stood
        on the board several times as separate objects (a stub that ran to the trunk along an earlier stub)."""
        from pcbx.route.core import Transaction
        board = pads_board([("A", 12, 15, "N1"), ("C", 18, 15, "N1")])
        router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5))
        self.assertEqual(len(self.laid(router, [(12.0, 15.0), (15.0, 15.0), (18.0, 15.0)])), 2)
        again = self.laid(router, [(18.0, 15.0), (15.0, 15.0), (15.0, 16.0)])          # one piece of it again (the other way round) and a new one
        self.assertEqual([(item.start, item.end) for item in again], [((15.0, 15.0), (15.0, 16.0))])
        self.assertEqual(len(board.tracks), 3)
        self.assertEqual(self.laid(router, [(12.0, 15.0), (15.0, 15.0)], width=0.15), [])     # a narrower one on top: the track is there
        wider = self.laid(router, [(12.0, 15.0), (15.0, 15.0)], width=0.4)             # a wider one is new copper
        self.assertEqual([item.width for item in wider], [0.4])
        transaction = Transaction(router)
        transaction.lay([{"kind": "track", "net": "WALL", "layer": "F.Cu", "start": (12.0, 15.0), "end": (15.0, 15.0), "width": 0.2}])
        self.assertEqual(len(transaction.items), 1)                                    # another net's track is no twin
        transaction.rollback()

    def test_what_cannot_be_made_wide_enough_goes_with_its_piece_from_pad_to_pad(self):
        from pcbx.route.power import fit_to_the_judge, small_for_the_judge
        board, router, _items = self.router_with_a_doubled_stub(wall=True)
        self.assertEqual(len(small_for_the_judge(router, "N1")), 1)
        fitted = fit_to_the_judge(router, None, "N1")
        self.assertEqual(fitted["widened"], 0)
        self.assertEqual(fitted["taken_back"], 1)                                      # the stub from pad to pad, nothing left dangling
        self.assertIn("0.5 mm have no room", fitted["reasons"][0])
        self.assertEqual([track for track in board.tracks if track.net == "N1"], [])
        self.assertEqual(router.laid, [])
        self.assertEqual(len(board.tracks), 1)                                         # the wall stays

    def test_a_layer_change_with_fewer_vias_than_the_judge_reads_current_for_is_taken_back(self):
        """E11 on the judge's graph: the single via between two pads that both carry the net's 2 A, where one via
        takes 1 A (rules.json): 2 are needed. The copper goes; with a via that carries enough nothing is named."""
        from pcbx.route.core import Transaction
        from pcbx.route.power import fit_to_the_judge, small_for_the_judge
        for per_via, expected in ((1.0, 1), (10.0, 0)):
            board = pads_board([("A", 12, 15, "N1"), ("C", 18, 15, "N1")])
            board.add_track("WALL", "F.Cu", (15.0, 10.7), (15.0, 19.3), 0.2)
            router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5, per_via=per_via))
            transaction = Transaction(router)
            transaction.lay([{"kind": "track", "net": "N1", "layer": "F.Cu", "start": (12.0, 15.0), "end": (13.5, 15.0), "width": 0.5},
                             {"kind": "via", "net": "N1", "at": (13.5, 15.0), "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")},
                             {"kind": "track", "net": "N1", "layer": "B.Cu", "start": (13.5, 15.0), "end": (16.5, 15.0), "width": 0.5},
                             {"kind": "via", "net": "N1", "at": (16.5, 15.0), "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")},
                             {"kind": "track", "net": "N1", "layer": "F.Cu", "start": (16.5, 15.0), "end": (18.0, 15.0), "width": 0.5}])
            transaction.commit()
            found = small_for_the_judge(router, "N1")
            self.assertEqual(len(found), 2 * expected, found)                          # each of the two layer changes
            if expected:
                self.assertEqual({(entry["kind"], entry["needs"], entry["why"]) for entry in found}, {("vias", 2, "the only way")})
                fitted = fit_to_the_judge(router, None, "N1")
                self.assertEqual(fitted["taken_back"], 5)
                self.assertEqual(router.laid, [])

    def test_a_pour_that_later_copper_parted_is_read_in_its_pieces(self):
        """B-303, 2026-12-02 (esc_rev1: "5 via(s) ... (all vias between one piece of copper and the rest), 16 needed" on five
        pieces of a pour the fit had read as one): the fill KiCad saved knows nothing of the copper laid after it. B (2 A)
        and D (0 A) sit in one pour and have one via each into the plane - two vias share the 2 A that go to X (1 A a
        via). A track of another net then parts the pour between them: B's piece has ONE via for its 2 A."""
        from pcbx.route.core import Transaction
        from pcbx.route.power import fills_of_today, fit_again, small_for_the_judge
        board = pads_board([("B", 13, 15, "GND"), ("D", 17, 15, "GND"), ("X", 15, 18.3, "GND")], FOUR)
        filled_zone(board, "GND", "F.Cu", (11.5, 13.5, 18.5, 16.5))
        filled_zone(board, "GND", "In1.Cu", (10.7, 10.7, 19.3, 19.3))
        plan = {"layers": [{"name": name, "role": "gnd_plane" if name == "In1.Cu" else "signal", "supply_planes": []} for name in FOUR],
                "supply_nets": [], "reference_layers": ["In1.Cu"]}
        router = Router(board, Rules(board, None, None), current_rules("GND", 2.0, 0.5, {"D.1": 0.0}, FOUR, per_via=1.0), plan)
        pours = Pours(router)
        transaction = Transaction(router)
        transaction.lay([{"kind": "via", "net": "GND", "at": at, "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")}
                         for at in ((13.0, 15.0), (17.0, 15.0), (14.8, 18.3), (15.2, 18.3))])
        vias = transaction.commit()
        self.assertEqual(fills_of_today(router, "GND"), {})                            # no copper of another net yet
        self.assertEqual(small_for_the_judge(router, "GND"), [])                       # two vias share the 2 A of the pour
        transaction = Transaction(router)
        transaction.lay([{"kind": "track", "net": "WALL", "layer": "F.Cu", "start": (15.0, 12.5), "end": (15.0, 17.5), "width": 0.2}])
        transaction.commit()
        today = fills_of_today(router, "GND")
        self.assertEqual([layer for _uuid, layer in today], ["F.Cu"])                  # the plane is not touched by a track on F.Cu
        pieces = [part for fill in today.values() for part in getattr(fill, "geoms", [fill])]
        self.assertEqual(len(pieces), 2)                                               # parted: 0.2 mm of track and 0.2 mm on either side
        self.assertAlmostEqual(sum(piece.area for piece in pieces), (7.0 - 0.6) * 3.0, delta=0.02)     # (four corners rounded)
        found = small_for_the_judge(router, "GND")
        self.assertEqual([(entry["kind"], entry["amps"], entry["needs"], entry["all"]) for entry in found], [("vias", 2.0, 2, 1)])
        self.assertIs(found[0]["items"][0], vias[0])                                   # the via of B: one for 2 A
        fitted = fit_again(router, pours, ["GND", "WALL"])
        self.assertEqual({net: entry["taken_back"] for net, entry in fitted.items()}, {"GND": 1})
        self.assertNotIn(vias[0], router.laid)
        self.assertEqual(small_for_the_judge(router, "GND"), [])


class SupplyNetsOnABoardWithTheirOwnZones(unittest.TestCase):
    """B-313 (a), (c) and the pads that hang on a pour, on a four-layer fixture: net GND (2 A, one via carries it) has
    a plane on In1 and a pour on F.Cu, both written into the file as KiCad would save their fills."""

    def fixture(self, pads, pad_amps, pour=(10.7, 10.7, 19.3, 19.3), plane=(10.7, 10.7, 19.3, 19.3), amps: float = 2.0, per_via: float = 10.0):
        board = pads_board(pads, FOUR)
        if pour:
            filled_zone(board, "GND", "F.Cu", pour)
        if plane:
            filled_zone(board, "GND", "In1.Cu", plane)
        plan = {"layers": [{"name": name, "role": "gnd_plane" if name == "In1.Cu" else "signal", "supply_planes": []} for name in FOUR],
                "supply_nets": [], "reference_layers": ["In1.Cu"]}
        router = Router(board, Rules(board, None, None), current_rules("GND", amps, 0.5, pad_amps, FOUR, per_via=per_via), plan)
        pours = Pours(router)
        router.guards = [pours]
        router.release = lambda net, pad: release(router, pours, net, pad)
        return board, router, pours

    def test_a_pad_that_only_a_pour_holds_gets_its_own_via_to_the_plane(self):
        """h743_fc, 2026-12-01: the F.Cu pour of /GND - tied to nothing on the stripped input - was cut into four pieces
        by the critical nets, '/GND 1 -> 6' (HR-OUT-02), and 290 items of 30 nets went for it. A pad with a via of its
        own stays joined whatever happens to its pour, and its pour is no longer the only way to it."""
        from pcbx.route.power import small_for_the_judge
        board, router, pours = self.fixture([("B", 13, 15, "GND"), ("D", 17, 15, "GND")], {"B.1": 0.0, "D.1": 0.0})
        self.assertEqual(len(router.groups("GND")), 1)                                 # the pour joins them
        result = route_power_net(router, pours, "GND")
        vias = [item for item in router.laid if type(item).__name__ == "Via"]
        self.assertEqual((result.get("stitched"), len(vias)), (2, 2))
        self.assertEqual(result["open"], 0)
        for pad, via in zip(sorted(board.net_pads()["GND"], key=lambda item: item.name), sorted(vias, key=lambda item: item.x)):
            self.assertLess(((pad.pos[0] - via.x) ** 2 + (pad.pos[1] - via.y) ** 2) ** 0.5, 1.5, (pad.name, via.x, via.y))
        self.assertEqual(pours.released, {"B.1", "D.1"})                               # their pour may be cut now
        self.assertEqual(small_for_the_judge(router, "GND"), [])                       # and the judge's reading has nothing to name
        again = route_power_net(router, pours, "GND")                                  # a second call (the mend) adds nothing
        self.assertEqual((again.get("stitched", 0), len(router.laid)), (0, len(result["items"])))

    def test_a_pad_on_a_piece_that_nothing_ties_to_the_plane_gets_the_vias_its_own_current_needs(self):
        """h743_fc, 2026-12-02: three pads of /5V_BEC and /VBAT_PAD that carry their net's 3 A sat in small zones of
        their net that no via tied to the plane; each got ONE via ("the pour shares the current among the vias of its
        pads"), the judge's graph read it with 3 A - "1 via(s) ... (the only way) - 3 are needed (E11)" - and it was
        taken back. Here: two small zones of GND on F.Cu, one round each pad; 2 A, 1 A a via."""
        from pcbx.route.power import small_for_the_judge
        board = pads_board([("B", 13, 13, "GND"), ("D", 17, 17, "GND")], FOUR)
        filled_zone(board, "GND", "F.Cu", (11.5, 11.5, 14.5, 14.5))
        filled_zone(board, "GND", "F.Cu", (15.5, 15.5, 18.5, 18.5))
        filled_zone(board, "GND", "In1.Cu", (10.7, 10.7, 19.3, 19.3))
        plan = {"layers": [{"name": name, "role": "gnd_plane" if name == "In1.Cu" else "signal", "supply_planes": []} for name in FOUR],
                "supply_nets": [], "reference_layers": ["In1.Cu"]}
        router = Router(board, Rules(board, None, None), current_rules("GND", 2.0, 0.5, {}, FOUR, per_via=1.0), plan)
        pours = Pours(router)
        router.guards = [pours]
        router.release = lambda net, pad: release(router, pours, net, pad)
        self.assertEqual(len(router.groups("GND")), 2)                                 # two pieces: nothing joins the zones
        result = route_power_net(router, pours, "GND")
        vias = [item for item in router.laid if type(item).__name__ == "Via"]
        self.assertEqual((result.get("stitched"), len(vias), result["open"]), (2, 4, 0))   # two vias for each pad's 2 A
        self.assertEqual(small_for_the_judge(router, "GND"), [])
        self.assertEqual(len(router.groups("GND")), 1)

    def test_a_pad_whose_own_via_was_taken_back_is_protected_by_its_pour_again(self):
        """esc_rev1, 2026-12-02: 65 pads of GND got a via of their own and were 'released' (their pour may be cut); the
        judge's reading took 113 items back; the pads stayed released, the gate tracks laid afterwards parted their
        pour, and GND had 20 open connections where the input had 11."""
        from pcbx.route.power import take_back
        board, router, pours = self.fixture([("B", 13, 15, "GND"), ("D", 17, 15, "GND")], {"B.1": 0.0, "D.1": 0.0})
        result = route_power_net(router, pours, "GND")
        self.assertEqual(pours.released, {"B.1", "D.1"})
        near_b = [item for item in result["items"] if abs((item.x if type(item).__name__ == "Via" else item.start[0]) - 13.0) < 1.5]
        take_back(router, pours, near_b)                                              # B's via (and its stub) go
        self.assertEqual(pours.released, {"D.1"})

    def test_a_the_via_of_a_pad_stands_in_the_small_fill_that_holds_it_and_no_track_doubles_that_fill(self):
        """(a) A pad in a small zone of its own net (the H743 keeps the designer's local zones): the fill is copper of
        the pad's piece - the via to the plane may stand anywhere in it, and no stub is laid from the pad to a via
        that the fill reaches anyway (such a stub is a second way: read at the net's whole current)."""
        board, router, pours = self.fixture([("B", 13, 15, "GND"), ("D", 17, 18.5, "GND")], {}, pour=(12.5, 14.5, 15.0, 15.5))
        pad = next(item for item in board.net_pads()["GND"] if item.name == "B.1")
        self.assertEqual(len(router.own_fills("GND", pad)), 1)
        done = join_to_plane(router, pours, "GND", pad)
        self.assertTrue(done["ok"], done["reason"])
        kinds = [type(item).__name__ for item in done["items"]]
        self.assertEqual(kinds, ["Via"])                                               # no track at all
        via = done["items"][0]
        self.assertTrue(12.5 <= via.x <= 15.0 and 14.5 <= via.y <= 15.5, (via.x, via.y))
        self.assertGreater(abs(via.x - 13.0), 0.3)                                     # not in the pad (no via in a pad here)

    def test_c_a_trunk_does_not_end_on_the_single_via_of_a_pad_that_needs_less(self):
        """(c) T carries nothing and gets one via into the plane; A and C carry the net's 2 A, and one via takes 1 A
        here - two are needed for them. Their copper may not end on T's single via: before, the trunk took the nearest
        copper of the net ('1 via(s) for 3 A (the only way), 3 needed' on the H743)."""
        from pcbx.route.power import small_for_the_judge
        board, router, pours = self.fixture([("T", 15, 12, "GND"), ("A", 14.0, 12.9, "GND"), ("C", 16.0, 12.9, "GND")], {"T.1": 0.0},
                                            pour=None, plane=(13.5, 10.7, 16.5, 12.5), per_via=1.0)
        route_power_net(router, pours, "GND")
        self.assertEqual(small_for_the_judge(router, "GND"), [])                       # nothing the judge would refuse is left
        lone = [item for item in router.laid if type(item).__name__ == "Via" and router.capacity.get(item.uuid) == 0.0]
        for via in lone:                                                               # no trunk copper ends on a via laid for 0 A
            for track in (item for item in router.laid if type(item).__name__ == "Track" and router.capacity.get(item.uuid, 0.0) > 0.0):
                for end in (track.start, track.end):
                    self.assertGreater(((end[0] - via.x) ** 2 + (end[1] - via.y) ** 2) ** 0.5, 0.05, (track.start, track.end))


class APoursWayToAPad(unittest.TestCase):
    """B-313 (e): new copper of another net does not squeeze a pour's way to a pad below the width the pad's current
    needs (the gate's "fill at pad ... / neck in the fill towards pad ...: narrower now; squeezed by ..."). The fixture:
    N1 with 2 A (0.5 mm for the whole current); pad A (x 11.7 to 12.3) lies in a pour of N1 that reaches its body
    at x 14 through a neck of 0.6 mm (y 14.7 to 15.3); pad C, 0 A, sits in the body. The zone keeps 0.2 mm from other
    nets and fills nothing thinner than 0.25 mm; a track of WALL is 0.2 mm wide."""

    NECK = [(11.7, 14.7), (14.0, 14.7), (14.0, 11.0), (19.3, 11.0), (19.3, 19.0), (14.0, 19.0), (14.0, 15.3), (11.7, 15.3)]

    def fixture(self, pad_amps, ring=None):
        board = pads_board([("A", 12, 15, "N1"), ("C", 17, 15, "N1")])
        filled_shape(board, "N1", "F.Cu", ring or self.NECK)
        router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5, pad_amps))
        pours = Pours(router)
        router.guards = [pours]
        return board, router, pours

    @staticmethod
    def beside(y: float, x0: float = 12.5, x1: float = 13.7):
        return [{"kind": "track", "net": "WALL", "layer": "F.Cu", "start": (x0, y), "end": (x1, y), "width": 0.2}]

    def test_e_the_two_measures_are_the_judges(self):
        from pcbx.checker import checks_current
        board, router, pours = self.fixture({"C.1": 0.0})
        spots = pours.squeeze.watched("N1")
        self.assertEqual([(spot["pad"].name, spot["amps"], spot["needs"]) for spot in spots], [("A.1", 2.0, 0.5)])   # C carries nothing
        today = pours.squeeze._today("N1", spots[0])
        piece = router.connectivity.shape(spots[0]["piece"])
        other = next(pad for pad in board.net_pads()["N1"] if pad.name == "C.1").polygon("F.Cu")
        self.assertAlmostEqual(today["ring_saved"], checks_current.ring_neck(spots[0]["shape"], piece, other), places=6)
        self.assertAlmostEqual(today["ring_saved"], 0.6, places=3)                     # the neck is all that reaches the pad
        self.assertAlmostEqual(today["way_saved"], 0.5, places=6)                      # wide enough: searched up to the need only
        self.assertEqual((today["ring"], today["way"]), (today["ring_saved"], today["way_saved"]))     # no copper laid yet

    def test_e_copper_beside_the_neck_is_refused_when_it_leaves_the_pad_less_than_its_current_needs(self):
        _board, router, pours = self.fixture({"C.1": 0.0})
        self.assertEqual(pours.problems("WALL", self.beside(14.3)), [])                # its clearance ends at 14.6: nothing taken
        self.assertEqual(pours.problems("WALL", self.beside(14.45)), [])               # 0.55 mm stay: enough for 2 A
        found = pours.problems("WALL", self.beside(14.55))                             # 0.45 mm would stay
        self.assertEqual([(problem["type"], problem["index"], problem["other_net"]) for problem in found], [("pour_squeezed", 0, "N1")])
        self.assertIn("the fill that reaches pad A.1", found[0]["other"])
        self.assertAlmostEqual(found[0]["value"], 0.45, delta=0.01)
        self.assertEqual(found[0]["limit"], 0.5)
        self.assertEqual(found[0]["pad"], "A.1")                                       # as for a pad that would be cut off (CASE-005):
        asked = []                                                                     # it may get a way of its own first
        router.release = lambda net, pad: asked.append((net, pad)) and False
        layer, grid = router.fields.layer_index["F.Cu"], router.grid
        ends = [(layer,) + tuple(reversed(grid.cell(x, 14.55))) for x in (12.6, 13.6)]
        closed = np.ones(router.fields.d1.shape, dtype=bool)
        closed[layer, ends[0][1], ends[0][2]:ends[1][2] + 1] = False                   # one lane, right under the neck
        done = router.connect("WALL", {ends[0]: None}, {ends[1]: None}, router.parameters("WALL"), closed=closed)
        self.assertEqual((done["ok"], asked), (False, [("N1", "A.1")]))
        self.assertIn("pour_squeezed", done["reason"])
        # further from the pad than the judge's rings reach (0.6 mm): the way through the fill is what gets narrower
        found = pours.problems("WALL", self.beside(14.55, 13.35, 13.7))
        self.assertEqual([problem["type"] for problem in found], ["pour_squeezed"])
        self.assertIn("the way through the fill to pad A.1", found[0]["other"])
        self.assertLess(found[0]["value"], 0.5)
        # a via is copper on every layer
        via = [{"kind": "via", "net": "WALL", "at": (13.0, 14.4), "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")}]
        self.assertEqual([problem["type"] for problem in pours.problems("WALL", via)], ["pour_squeezed"])
        # the reason of a connection that found no other way is one of the class 'cuts a pour' (recovery.yaml)
        from pcbx.route import recovery
        said = f"exact check: {found[0]['type']} against {found[0]['other']}"
        self.assertEqual(recovery.blocker_class(router, "WALL", said), "cuts_ground_pour")

    def test_e_a_pad_that_needs_less_and_a_pad_with_a_way_of_its_own_are_not_in_the_way(self):
        _board, router, pours = self.fixture({"A.1": 0.1, "C.1": 0.0})                 # 0.1 A: the project's 0.2 mm are enough
        self.assertEqual(pours.squeeze.watched("N1")[0]["needs"], 0.2)
        self.assertEqual(pours.problems("WALL", self.beside(14.55)), [])               # 0.45 mm stay
        self.assertEqual([problem["type"] for problem in pours.problems("WALL", self.beside(14.95))], ["pour_cut"])   # ... but not cut off
        _board, router, pours = self.fixture({"C.1": 0.0})
        self.assertEqual(len(pours.problems("WALL", self.beside(14.55))), 1)
        from pcbx.route.core import Transaction
        transaction = Transaction(router)
        transaction.lay([{"kind": "via", "net": "N1", "at": (12.0, 15.0), "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")}])
        transaction.commit()                                                           # the pad has a via of its own now
        self.assertEqual(pours.squeeze.watched("N1"), [])                              # (read again on the next question)
        self.assertEqual(pours.problems("WALL", self.beside(14.55)), [])
        self.assertEqual(pours.squeeze.watched("N1"), [])

    def test_e_a_side_of_several_terminals_with_no_more_fill_than_it_needs_is_guarded_as_a_pad_is(self):
        """esc_rev1, 2026-12-02: "GND fill at another zone on F.Cu: 6.834 mm for 24.7 A, needs 83.725 mm (6.929 mm on the
        input: narrower now; squeezed by via of ...)" - the judge measures a side of several pads, vias, track ends
        like a pad: the fill crossing rings round all of them together. A (2 A) and B, joined by a track, hang on the
        pour through a neck of 0.4 mm where their 2 A need 0.5 mm: the designer's neck, which may stay but not shrink."""
        ring = [(11.7, 14.7), (12.3, 14.7), (12.3, 15.4), (14.0, 15.4), (14.0, 11.0), (19.3, 11.0), (19.3, 19.0), (14.0, 19.0),
                (14.0, 15.8), (12.3, 15.8), (12.3, 16.5), (11.7, 16.5)]
        board = pads_board([("A", 12, 15, "N1"), ("B", 12, 16.2, "N1"), ("C", 17, 15, "N1")])
        board.add_track("N1", "F.Cu", (12.0, 15.0), (12.0, 16.2), 0.2)
        filled_shape(board, "N1", "F.Cu", ring)
        router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5, {"B.1": 0.0}))
        pours = Pours(router)
        self.assertEqual([spot["pad"].name for spot in pours.squeeze.watched("N1")], ["C.1"])       # A and B are no pads alone
        sides = pours.squeeze.sides("N1")
        self.assertEqual([(side["name"], side["amps"], side["needs"]) for side in sides], [("pad A.1 and 2 more", 2.0, 0.5)])
        reaches = min(sides[0]["saved"].values())
        self.assertTrue(0.4 - 1e-6 <= reaches < 0.45, reaches)                       # the neck is all that reaches the two pads (the
        #                                                                              rings round two pads cross it a little askew)
        self.assertEqual(pours.problems("WALL", self.beside(15.05, 12.9, 13.7)), [])   # its clearance ends at 15.35: nothing taken
        found = pours.problems("WALL", self.beside(15.15, 12.9, 13.7))                 # ... at 15.45: 0.35 mm would stay
        self.assertEqual([(problem["type"], problem["other_net"]) for problem in found], [("pour_squeezed", "N1")])
        self.assertIn("the fill that reaches pad A.1 and 2 more", found[0]["other"])
        self.assertTrue(0.3 < found[0]["value"] < reaches - 0.03, found[0]["value"])
        self.assertEqual(found[0]["limit"], 0.5)
        # a side with more fill than its current needs (and to spare) is not guarded: the same pads in a solid pour
        board = pads_board([("A", 12, 15, "N1"), ("B", 12, 16.2, "N1"), ("C", 17, 15, "N1")])
        board.add_track("N1", "F.Cu", (12.0, 15.0), (12.0, 16.2), 0.2)
        filled_zone(board, "N1", "F.Cu", (10.7, 10.7, 19.3, 19.3))
        router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5, {"B.1": 0.0}))
        self.assertEqual(Pours(router).squeeze.sides("N1"), [])

    def test_e_a_neck_that_is_too_narrow_on_the_input_may_stay_as_it_is_but_not_get_narrower(self):
        """The judge names a neck below its width only when the run made it narrower (N-025): the designer's own neck
        of 0.4 mm for 2 A stays - copper that takes nothing of it passes, copper that takes some of it does not."""
        ring = [(11.7, 14.8), (14.0, 14.8), (14.0, 11.0), (19.3, 11.0), (19.3, 19.0), (14.0, 19.0), (14.0, 15.2), (11.7, 15.2)]
        _board, router, pours = self.fixture({"C.1": 0.0}, ring)
        today = pours.squeeze._today("N1", pours.squeeze.watched("N1")[0])
        self.assertAlmostEqual(today["ring_saved"], 0.4, places=3)
        self.assertAlmostEqual(today["way_saved"], 0.4, delta=0.01)
        self.assertEqual(pours.problems("WALL", self.beside(14.45)), [])               # its clearance ends at 14.75
        found = pours.problems("WALL", self.beside(14.6))                              # ... at 14.9: 0.3 mm would stay
        self.assertEqual([problem["type"] for problem in found], ["pour_squeezed"])
        self.assertAlmostEqual(found[0]["value"], 0.3, delta=0.01)
        # copper that lies there already (laid after the fill was saved) is not blamed on the next candidate
        from pcbx.route.core import Transaction
        transaction = Transaction(router)
        transaction.lay(self.beside(14.6))
        transaction.commit()
        today = pours.squeeze._today("N1", pours.squeeze.watched("N1")[0])
        self.assertAlmostEqual(today["ring"], 0.3, delta=0.01)
        self.assertEqual(pours.problems("WALL", self.beside(14.6, 12.6, 13.6)), [])    # the same place again: nothing more is taken
        self.assertEqual(len(pours.problems("WALL", self.beside(14.7))), 1)            # more is


class AReleasedPadAndTheJudge(unittest.TestCase):
    """B-303, 2026-12-02: the connection a pad gets when a route would cut it off its pour (CASE-005, `release`) is read
    as the judge will read it before it stays. esc_rev1: 71 pieces of 1.2 mm of /current sensing/U - tracks from pads to
    other copper of the net, laid by `release` after the net's own turn - stood where the judge reads the net's 24.7 A.
    N1 here: 2 A, 0.5 mm for all of it, 0.2 mm for a pad that carries nothing."""

    LEG = [(11.7, 14.7), (12.3, 14.7), (12.3, 17.0), (11.7, 17.0)]                         # a pour below pad A
    ROUND = [(11.7, 14.7), (12.3, 14.7), (12.3, 16.5), (17.7, 16.5), (17.7, 14.7), (18.3, 14.7), (18.3, 17.0), (11.7, 17.0)]   # ... on to pad C

    def fixture(self, pads, pour, fragile: bool):
        board = pads_board(pads)
        filled_shape(board, "N1", "F.Cu", pour)
        plan = None
        if fragile:                                         # two layers, no plane: a pour joins nothing for the router
            plan = {"layers": [{"name": name, "role": "signal", "supply_planes": []} for name in ("F.Cu", "B.Cu")],
                    "supply_nets": [], "reference_layers": []}
        said = []
        router = Router(board, Rules(board, None, None), current_rules("N1", 2.0, 0.5, {"A.1": 0.0}), plan, log=said.append)
        pours = Pours(router)
        router.guards = [pours]
        return board, router, pours, said

    def test_a_track_beside_the_pour_that_holds_the_pad_is_laid_for_the_nets_whole_current_or_not_at_all(self):
        """A pour that counts for nothing with the router (two layers, no plane) joins A and C all the same: a track from
        A to C is a second way beside it - 2 A for the judge, whatever pad A carries. It is laid 0.5 mm wide, not the
        0.2 mm of a pad of 0 A; and where the net's whole current is no track (esc_rev1: 24.7 A, 83.7 mm), not at all."""
        from pcbx.route.power import small_for_the_judge
        board, router, pours, said = self.fixture([("A", 12, 15, "N1"), ("C", 18, 15, "N1")], self.ROUND, fragile=True)
        self.assertEqual(router.fragile, {"F.Cu", "B.Cu"})
        self.assertEqual(len(router.groups("N1")), 2)                                  # for the router the pour joins nothing
        self.assertTrue(release(router, pours, "N1", "A.1"))
        self.assertTrue(router.laid and all(item.width == 0.5 for item in router.laid if type(item).__name__ == "Track"))
        self.assertEqual(small_for_the_judge(router, "N1"), [])
        board, router, pours, said = self.fixture([("A", 12, 15, "N1"), ("C", 18, 15, "N1")], self.ROUND, fragile=True)
        for name in router.layers:                                                     # no track is that wide
            router.rules_json["nets"]["N1"]["width_mm"][name] = router.rules_json["nets"]["N1"]["width_min_mm"][name] = 83.7
        self.assertFalse(release(router, pours, "N1", "A.1"))
        self.assertEqual((router.laid, list(board.tracks)), ([], []))
        self.assertNotIn("A.1", pours.released)

    def test_a_connection_is_sized_for_what_flows_between_the_two_pieces_of_copper_it_joins(self):
        """A (0 A) and E (2 A) sit in one pour; C (2 A) is apart. A's own connection is the only way between E and C:
        2 A for the judge (a bridge carries the smaller sum of its two sides) - laid at the 0.5 mm of 2 A, not at the
        0.2 mm of pad A."""
        from pcbx.route.power import small_for_the_judge
        board, router, pours, said = self.fixture([("A", 12, 15, "N1"), ("E", 12, 16.6, "N1"), ("C", 18, 15, "N1")], self.LEG, fragile=False)
        self.assertEqual(len(router.groups("N1")), 2)                                  # A and E by the pour; C
        self.assertTrue(release(router, pours, "N1", "A.1"))
        self.assertTrue(router.laid and all(item.width == 0.5 for item in router.laid if type(item).__name__ == "Track"))
        self.assertEqual(small_for_the_judge(router, "N1"), [])
        self.assertEqual((pours.refused, len(router.groups("N1"))), (set(), 1))

    def test_a_connection_the_judge_would_refuse_is_taken_back_and_not_tried_again(self):
        from pcbx.route import power as power_module
        board, router, pours, said = self.fixture([("A", 12, 15, "N1"), ("C", 18, 15, "N1")], self.LEG, fragile=False)
        refusal = [{"kind": "track", "amps": 2.0, "why": "mesh", "needs": 0.5}]
        with mock.patch.object(power_module, "small_for_the_judge", return_value=refusal) as reading:
            self.assertFalse(release(router, pours, "N1", "A.1"))
            self.assertEqual(reading.call_count, 1)
            self.assertEqual((router.laid, list(board.tracks), list(board.vias)), ([], [], []))    # laid, read, taken back
            self.assertNotIn("A.1", pours.released)
            self.assertTrue(any("release of A.1" in line and "2 A" in line and "mesh" in line for line in said), said)
            self.assertEqual(pours.refused, {("N1", "A.1")})
            self.assertFalse(release(router, pours, "N1", "A.1"))                      # asked again: no second search
            self.assertEqual(reading.call_count, 1)

    def test_the_first_via_of_a_pour_is_not_counted_before_the_net_had_its_turn(self):
        """h743_fc, 2026-12-02: the outer pour of /GND is tied to nothing on the input; the via a capacitor's pad got
        when a route would have cut it off was 'the only way' for all pads of that pour - '1 via for 3 A, 3 needed' -
        and twelve routes of the nets laid before /GND were refused for it. The other pads get their vias when the net
        has its turn; the count is read then, and at the end of the stage."""
        from pcbx.route import power as power_module
        board, router, pours, said = self.fixture([("A", 12, 15, "N1"), ("C", 18, 15, "N1")], self.LEG, fragile=False)
        short = [{"kind": "vias", "amps": 2.0, "why": "the only way", "needs": 2, "all": 1}]
        with mock.patch.object(power_module, "small_for_the_judge", return_value=short):
            self.assertTrue(release(router, pours, "N1", "A.1"))                       # before the net's own turn: it stays
            self.assertTrue(router.laid)
        board, router, pours, said = self.fixture([("A", 12, 15, "N1"), ("C", 18, 15, "N1")], self.LEG, fragile=False)
        router.results["N1"] = {"open": 1}                                             # the net was laid: what is short now stays short
        with mock.patch.object(power_module, "small_for_the_judge", return_value=short):
            self.assertFalse(release(router, pours, "N1", "A.1"))
            self.assertEqual(router.laid, [])

    def test_a_connection_that_carries_what_it_was_sized_for_is_laid_as_before(self):
        board, router, pours, _said = self.fixture([("A", 12, 15, "N1"), ("C", 18, 15, "N1")], self.LEG, fragile=False)
        self.assertTrue(release(router, pours, "N1", "A.1"))                           # the only way to a pad of 0 A
        self.assertTrue(router.laid and all(type(item).__name__ == "Track" and item.width == 0.2 for item in router.laid))
        self.assertIn("A.1", pours.released)
        self.assertEqual(len(router.groups("N1")), 1)


class TheGuardGoesOn(unittest.TestCase):
    def test_the_guard_of_the_pours_goes_on_with_the_router_that_follows_a_judgement(self):
        """Since the judge is asked after the critical nets (B-311) the nets after it are laid by a router built on the
        board KiCad filled (pcbx.route.run._router_on) - and the guard of the pours had stayed behind with the first
        one: h743_fc, '/GND 1 -> 7' at the last judgement, 254 items of 23 nets taken off for pours the general nets
        had cut. The new router gets a guard of its own, with the pads that have a connection of their own."""
        from types import SimpleNamespace
        from pcbx.route import run as route_run
        board = pads_board([("B", 13, 15, "GND"), ("D", 17, 15, "GND")], FOUR)
        filled_zone(board, "GND", "F.Cu", (10.7, 10.7, 19.3, 19.3))
        filled_zone(board, "GND", "In1.Cu", (10.7, 10.7, 19.3, 19.3))
        plan = {"layers": [{"name": name, "role": "gnd_plane" if name == "In1.Cu" else "signal", "supply_planes": []} for name in FOUR],
                "supply_nets": [], "reference_layers": ["In1.Cu"]}
        router = Router(board, Rules(board, None, None), current_rules("GND", 2.0, 0.5, {"B.1": 0.0, "D.1": 0.0}, FOUR), plan)
        pours = Pours(router)
        router.guards = [pours]
        router.release = lambda net, pad: release(router, pours, net, pad)
        route_power_net(router, pours, "GND")
        self.assertEqual(pours.released, {"B.1", "D.1"})
        folder = TMP / f"goes_on_{uuid.uuid4().hex[:6]}"
        again = Board.load(board.save(folder / "again.kicad_pcb"))                     # written and read again, as after a fill
        in_force, classes = SimpleNamespace(pro=None, dru=None), {"nets": {}, "crystals": []}
        follower = route_run._router_on(SimpleNamespace(log=lambda text: None), again, router, in_force, classes, False)
        guards = [guard for guard in follower.guards if isinstance(guard, Pours)]
        self.assertEqual(len(guards), 1)
        self.assertIsNot(guards[0], pours)
        self.assertIs(guards[0].router, follower)
        self.assertEqual(guards[0].released, {"B.1", "D.1"})
        self.assertIsNotNone(follower.release)
        self.assertEqual(len(follower.laid), len(router.laid))
        # a board on which B's own copper is gone (the judge had it taken off): B hangs on its pour again
        for item in [item for item in list(again.vias) + list(again.tracks) if abs((item.x if type(item).__name__ == "Via" else item.start[0]) - 13.0) < 1.5]:
            again.remove(item)
        without = Board.load(again.save(folder / "without.kicad_pcb"))
        follower = route_run._router_on(SimpleNamespace(log=lambda text: None), without, router, in_force, classes, False)
        self.assertEqual(next(guard for guard in follower.guards if isinstance(guard, Pours)).released, {"D.1"})
        # a router that had no guard (no critical stage) gets none
        bare = Router(board, Rules(board, None, None), current_rules("GND", 2.0, 0.5, {}, FOUR), plan)
        self.assertEqual(route_run._router_on(SimpleNamespace(log=lambda text: None), without, bare, in_force, classes, False).guards, [])


class AnIsolatedFillStaysWhole(unittest.TestCase):
    """HR-OUT-03 and KiCad's `isolated_copper` (public_rp2040_minimal, 2026-12-02: the pour of +1V1 under U3 hangs on
    nothing on the unrouted board; +3V3 tracks through it made four pieces of one, the count of the error rose, and the
    gate took everything the critical nets had laid): Router.keep_islands makes the pieces of the zones KiCad's check
    of the input names copper of their net in the fields - other nets go round. Fills written as KiCad saves them."""

    def lay(self, ground_pad_at, zone_box=(14.0, 12.0, 16.0, 18.0), named=True):
        board = pads_board([("A", 11.0, 15.0, "N1"), ("B", 19.0, 15.0, "N1"), ("G", ground_pad_at[0], ground_pad_at[1], "GND")],
                           name="island")
        zone = filled_zone(board, "GND", "F.Cu", zone_box)                # a pour across the straight way from A to B
        router = Router(board, Rules(board, None, None))
        kept = router.keep_islands({zone.uuid} if named else {"another zone"})
        result = router.route_net("N1")
        self.assertEqual((result["routed"], result["open"]), (1, 0), result["reasons"])
        fill = zone.fill("F.Cu")
        across = [track for track in board.tracks if track.net == "N1" and track.layer == "F.Cu" and track.shape.distance(fill) < 0.2 - 1e-6]
        return kept, across, router, board

    def test_copper_of_another_net_goes_round_a_fill_that_hangs_on_nothing(self):
        kept, across, router, board = self.lay(ground_pad_at=(15.0, 10.6))          # the ground pad is outside its pour
        self.assertEqual((kept, router.islands, router.island_zones), (1, 1, {board.copper_zones[0].uuid}))
        self.assertEqual(across, [])                                                # no track of N1 in or beside the fill
        self.assertTrue([item for item in board.tracks + board.vias if item.net == "N1"])

    def test_a_fill_its_own_net_holds_is_no_island_and_one_nobody_named_is_not_kept(self):
        kept, across, _router, _board = self.lay(ground_pad_at=(15.0, 15.0))        # the pad sits in the pour: it holds it
        self.assertEqual(kept, 0)
        self.assertTrue(across)                                                     # the straight way through the pour, as before
        kept, across, _router, _board = self.lay(ground_pad_at=(15.0, 10.6), named=False)
        self.assertEqual(kept, 0)
        self.assertTrue(across)

    def test_a_large_piece_is_left_to_the_judge(self):
        """The inner pours of esc_rev1 are isolated 60 times on the input and stay 60: vias pass them without parting
        one. Only a piece up to pcbx.route.core.FILL_AS_COPPER_MM2 (30 mm2) is kept as copper."""
        from pcbx.route import core
        kept, _across, _router, _board = self.lay(ground_pad_at=(15.0, 10.4), zone_box=(12.0, 11.0, 18.0, 19.0))     # 48 mm2
        self.assertGreater(48.0, core.FILL_AS_COPPER_MM2)
        self.assertEqual(kept, 0)

    def test_the_zones_are_those_kicads_check_of_the_input_names(self):
        from pcbx.route.run import _isolated_zones
        folder = TMP / f"isolated_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        report = folder / "drc.json"
        report.write_text(json.dumps({"violations": [
            {"type": "isolated_copper", "description": "Isolated copper fill", "severity": "error",
             "items": [{"description": "Zone [+1V1] on F.Cu, priority 1", "pos": {"x": 102.0, "y": 98.2}, "uuid": "zone-a"}]},
            {"type": "isolated_copper", "description": "Isolated copper fill", "severity": "error", "excluded": True,
             "items": [{"description": "Zone [X] on F.Cu", "pos": {"x": 1.0, "y": 1.0}, "uuid": "zone-excluded"}]},
            {"type": "clearance", "description": "Clearance violation", "severity": "error",
             "items": [{"description": "Track [A] on F.Cu", "pos": {"x": 2.0, "y": 2.0}, "uuid": "track-1"}]}]}), encoding="utf-8")
        self.assertEqual(_isolated_zones({"report": str(report)}), {"zone-a"})
        self.assertEqual(_isolated_zones({"report": str(folder / "none.json")}), set())
        self.assertEqual(_isolated_zones(None), set())
        report.write_text("not json", encoding="utf-8")
        self.assertEqual(_isolated_zones({"report": report}), set())


class PairsAndTheClassWidth(unittest.TestCase):
    def test_a_pair_is_not_laid_narrower_than_the_width_of_its_net_class(self):
        """HR-MFG-02: a run of 2 mm or more below the class width is not laid. h743_fc, 2026-12-01: the CAN pair was
        solved to 0.10 mm for 120 ohm where its class lays 0.15 mm, 10.38 mm of it were laid and refused."""
        from pcbx.route.critical import route_pair
        board = pads_board([("A1", 12, 14, "N1"), ("A2", 18, 14, "N1"), ("B1", 12, 16, "WALL"), ("B2", 18, 16, "WALL")])
        said = []
        router = Router(board, Rules(board, None, None), log=said.append)
        self.assertEqual(router.parameters("N1")["widths"][0], 0.2)                    # KiCad's default class
        results = route_pair(router, {"p": "N1", "n": "WALL", "width_mm": 0.1, "gap_mm": 0.2, "layer": "F.Cu", "target_ohm": 120.0})
        self.assertEqual([result["open"] for result in results], [0, 0])
        self.assertEqual({round(track.width, 3) for track in board.tracks}, {0.2})
        self.assertTrue(any("HR-MFG-02" in line and "0.1 mm" in line for line in said), said)
        board = pads_board([("A1", 12, 14, "N1"), ("A2", 18, 14, "N1"), ("B1", 12, 16, "WALL"), ("B2", 18, 16, "WALL")])
        router = Router(board, Rules(board, None, None))
        route_pair(router, {"p": "N1", "n": "WALL", "width_mm": 0.3, "gap_mm": 0.2, "layer": "F.Cu"})     # wider than the class: as solved
        self.assertEqual({round(track.width, 3) for track in board.tracks}, {0.3})


if __name__ == "__main__":
    unittest.main()
