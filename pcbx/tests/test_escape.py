"""
The escape checker (pcbx.escape) - tasks B-401 and B-403.

  * the format of escape.json (swarm/INTERFACES.md 5.7) and which pads are looked at: the ends of the connections
    that are still missing - on a board without tracks every pad of every net with two or more pads;
  * one pad boxed in by copper of another net, on the fixture place_blocks: no via site, no lane, the nets that close
    it in are named; with the box opened it gets away along its layer; with room in the box it has a via site;
  * the numbers are the net's own: the project's rules, or rules.json when the engine derived it;
  * CASE-012: the least copper a crystal leg needs against its limit, before any routing;
  * the rule for supply zones (`supply_regions=`, B-403): the names of the settings; on a board without zones all
    three give the same result; on the placed H743 (`pre_routing`, fills saved) the owner's refined rule N-023 lets
    56 more end pads away than the rule before it (21 / 77 of 450 without; physics alone 5), every pad that is ok
    under the literal rule is ok under the refined one, and every via site the refined rule gives inside a region
    has the ring of copper round it that the rule asks for (measured on the saved fill with shapely);
  * CASE-026, on the stuck H743 (boards/h743_fc_checkpoints/routed_61_open, the 6-layer board). WHICH SETTING: the
    default of pcbx.escape - the router's fields under the owner's refined rule for supply regions (N-023), with the
    rules.json the engine derived and the ground planes of the layer plan (no cut, N-023f). Of the 31 ends the
    owner's ROUTING_BLOCKERS.csv calls "boxed in, no via site" (24) or "no via site reachable" (7), the checker
    reports 26 as without a via site within 1.6 mm and without a lane, each at the listed position (the case asks
    for 25). The five it does not report: four are no pads (ends of pour pieces of /5V_BEC and /VBAT_PAD), one pad
    (C508.1, /VIDEO_IN) has a legal via site 0.4 mm away by the exact fields.
    What the same run says about the other pads, measured: 111 end pads on the stuck board, 73 without (72 before
    the ground planes were in the fields: the one site of Q601.3 within 1.6 mm would join two gaps of the ground
    plane on In1.Cu); of the 48 pad ends of the 30 connections the owner calls "ends free, no common path" it
    reports 30 - the owner's list counts a via site anywhere in the pad's free copper, the checker asks for one
    within 1.6 mm (ACCEPTANCE E21).
    The other settings on this board, measured 2026-12-01 (compared by the test when it is not run in quick mode):
    `supply_regions='literal'` (the rule before N-023) names the very same 73 pads - on the routed board no region
    has room for a ring of copper left; `supply_regions=False` (physics alone) 58 without, 25 of the 31. Not in the
    test: `fills="copper"` (every saved fill is hard copper: pours hem a pad in, as in the owner's list) 27 of the
    31 and 103 of the 111 without (97 when B-401 was measured; 103 with and without the ground planes);
    `track="least"` (the narrowest legal track) 22 of the 31 and 63 without (18 of the 31 when B-401 was measured).
  * h743_fc (8 layers, benchmark input, 628 end pads) in under 120 s: measured 36 s; twice the same result. Its fills
    are stripped, so no supply zone is in its fields and the three settings cannot differ there.

PCBX_QUICK=1 (run_tests.py --quick) leaves out the 8-layer board, the other settings on the stuck board and the
comparison of the settings on `pre_routing`.
"""
import csv
import json
import math
import os
import re
import shutil
import time
import unittest
import uuid
from pathlib import Path

import shapely
from shapely.geometry import Point

import pcbx.escape
from pcbx.board import Board
from pcbx.escape import Escape, EscapeError
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_blocks.kicad_pcb"
CHECKPOINTS = ROOT / "boards" / "h743_fc_checkpoints"
BLOCKERS = ROOT / "sources" / "FC" / "H743_FC" / "validation" / "ROUTING_BLOCKERS.csv"
KEYS = ["at", "escape_lane", "free_copper_mm2", "hemmed_by", "layer", "needs_via", "net", "ok", "pad", "via_site",
        "via_site_distance_mm"]


def fixture():
    project = Project.open(FIXTURE)
    classes = json.loads(FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))
    return project.board(), classes, project.rules()


def box(board, x0: float, y0: float, x1: float, y1: float, net: str = "/EN", open_side: str = "") -> None:
    """Tracks of another net round a rectangle on the front (in memory); `open_side` leaves one side out."""
    sides = {"top": ((x0, y0), (x1, y0)), "right": ((x1, y0), (x1, y1)), "bottom": ((x1, y1), (x0, y1)),
             "left": ((x0, y1), (x0, y0))}
    for name, (start, end) in sides.items():
        if name != open_side:
            board.add_track(net, "F.Cu", start, end, 0.2)


def entry_of(result: dict, pad: str) -> dict:
    return next(entry for entry in result["pads"] if entry["pad"] == pad)


class TestFixture(unittest.TestCase):
    def test_format_and_which_pads(self):
        board, classes, rules = fixture()
        result = pcbx.escape.check(board, classes)
        self.assertEqual(sorted(result), ["board", "bounds", "pads", "schema", "summary"])
        self.assertEqual((result["schema"], result["board"]), (1, "place_blocks"))
        # every pad ON the board of a net with two or more pads there (parts at x >= 170 have no place yet)
        self.assertEqual([entry["pad"] for entry in result["pads"]],
                         ["C1.1", "C1.2", "J1.1", "J1.2", "J1.3", "J1.4", "Q1.2", "Q1.3", "Q2.2", "Q2.3", "U1.1", "U1.4",
                          "U1.5", "U1.6", "U1.8", "U2.1", "U2.2"])
        self.assertEqual(result["summary"], {"pads": 47, "need_escape": 17, "without": 0, "bounds": 0, "bounds_over": 0})
        for entry in result["pads"]:
            self.assertEqual(sorted(entry), KEYS)
            # an empty board: every pad reaches the other pads of its net on its own layer
            self.assertEqual((entry["ok"], entry["escape_lane"], entry["needs_via"], entry["layer"]), (True, True, False, "F.Cu"))
            self.assertGreater(entry["free_copper_mm2"], 1000.0)
        first = entry_of(result, "C1.1")
        self.assertEqual((first["net"], first["at"]), ("+3V3", [129.22, 116.095]))
        self.assertLessEqual(first["via_site_distance_mm"], 1.6)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(pcbx.escape.check(Board.load(FIXTURE), classes, project_rules=rules), result)       # twice the same
        only = pcbx.escape.check(board, classes, nets=["/DP"])
        self.assertEqual([entry["pad"] for entry in only["pads"]], ["J1.3", "U1.5"])

    def test_a_pad_that_is_boxed_in(self):
        board, classes, rules = fixture()
        # C1 (0402 at 129.7 / 116.095, +3V3 and GND) inside a ring of /EN copper a quarter of a millimetre from its
        # pads: no room for a via (0.25 mm land + 0.2 mm clearance from the ring and from the other pad, and not in
        # a pad), no way to U1.8 or to any other GND pad
        box(board, 128.7, 115.35, 130.7, 116.85)
        result = pcbx.escape.check(board, classes, project_rules=rules)
        for name, net in (("C1.1", "+3V3"), ("C1.2", "GND")):
            entry = entry_of(result, name)
            self.assertEqual((entry["ok"], entry["escape_lane"], entry["needs_via"], entry["via_site"]), (False, False, True, None),
                             entry)
            self.assertIsNone(entry["via_site_distance_mm"])
            self.assertLess(entry["free_copper_mm2"], 2.0)
            self.assertIn("/EN", entry["hemmed_by"])                      # what closes it in: the ring
            self.assertTrue(set(entry["hemmed_by"]) <= {"/EN", "GND", "+3V3"}, entry["hemmed_by"])
            self.assertEqual(entry["net"], net)
        self.assertEqual(result["summary"]["without"], 2)
        self.assertTrue(entry_of(result, "U1.8")["ok"])                   # the pin outside the ring is not held
        # the same as items of check E21 (ACCEPTANCE.md section 6)
        items = pcbx.escape.e21_items(result)
        self.assertEqual(len(items), 17)
        self.assertEqual(sorted(item["item"] for item in items if not item["pass"]), ["C1.1", "C1.2"])
        boxed = next(item for item in items if item["item"] == "C1.1")
        self.assertEqual((boxed["value"], boxed["limit"], boxed["pass"]), ("no", "yes", False))
        self.assertIn("hemmed by", boxed["note"])
        self.assertIn("/EN", boxed["note"])
        # the ring opened towards U1: the +3V3 pad reaches pin 8 on its layer - a lane, no via needed
        board, classes, rules = fixture()
        box(board, 128.7, 115.35, 130.7, 116.85, open_side="left")
        entry = entry_of(pcbx.escape.check(board, classes, project_rules=rules), "C1.1")
        self.assertEqual((entry["ok"], entry["escape_lane"], entry["needs_via"]), (True, True, False))
        # a ring with room in it (2.5 mm to the right of the part): closed still, but a via fits inside it
        board, classes, rules = fixture()
        box(board, 128.25, 114.3, 133.6, 117.9)
        result = pcbx.escape.check(board, classes, project_rules=rules)
        entry = entry_of(result, "C1.2")
        self.assertEqual((entry["ok"], entry["escape_lane"], entry["needs_via"]), (True, False, True))
        self.assertLessEqual(entry["via_site_distance_mm"], 1.6)
        x, y = entry["via_site"]
        self.assertTrue(128.25 < x < 133.6 and 114.3 < y < 117.9)             # inside the ring
        # the site is a legal one: 0.25 + 0.2 mm from the ring and from the pads of the other net
        self.assertGreaterEqual(min(abs(x - 128.25), abs(x - 133.6), abs(y - 114.3), abs(y - 117.9)), 0.1 + 0.25 + 0.2 - 1e-6)
        self.assertEqual(Board.load(FIXTURE).tracks, [])                  # nothing of this reached the file

    def test_the_numbers_of_a_net(self):
        board, classes, rules = fixture()
        escape = Escape(board, classes, project_rules=rules, nets=["/DP"])
        # the project of the fixture: Default class 0.2 mm track, 0.2 mm clearance; smallest via 0.5 / 0.3
        self.assertEqual(escape.numbers("/DP", "F.Cu"), (0.1, 0.2, 0.5, 0.3))
        derived = {"nets": {"/DP": {"width_mm": {"F.Cu": 0.3}, "stub_width_mm": {"F.Cu": 0.15}, "clearance_mm": 0.25,
                                    "via": {"diameter": 0.8, "drill": 0.4, "smallest": {"diameter": 0.6, "drill": 0.3}}}}}
        self.assertEqual(Escape(board, classes, derived, project_rules=rules, nets=["/DP"]).numbers("/DP", "F.Cu"),
                         (0.15, 0.25, 0.6, 0.3))                          # rules.json: the width the net is laid with
        self.assertEqual(Escape(board, classes, derived, project_rules=rules, nets=["/DP"], track="least").numbers("/DP", "F.Cu"),
                         (0.075, 0.25, 0.6, 0.3))                         # ... or the narrowest it may have
        with self.assertRaises(EscapeError):
            Escape(board, classes, project_rules=rules, track="thin")
        with self.assertRaises(EscapeError):
            Escape(board, classes, project_rules=rules, fills="all")

    def test_the_settings_for_supply_zones(self):
        """B-403: `supply_regions` names the rule for the supply zones of other nets - True / 'refined' (the owner's
        rule N-023, the default), 'literal' (the rule before it), False (no zone is in the way). The fixture has two
        layers and no zone, so here the three must agree; what they do to a board with regions: the H743 below."""
        board, classes, rules = fixture()
        results = {}
        for setting, rule in ((True, "refined"), ("refined", "refined"), ("literal", "literal"), (False, "none"), (None, "none")):
            escape = Escape(board, classes, project_rules=rules, supply_regions=setting)
            self.assertEqual(escape.region_rule, rule)
            self.assertEqual(escape.fields.areas, [])                         # no supply zone, no ground plane
            self.assertEqual(escape.grid.step, 0.05)                          # step=None: the cell of pcbx.route.grid.grid_step
            results[setting] = escape.to_dict()
        self.assertEqual(Escape(board, classes, project_rules=rules).region_rule, "refined")      # the default
        for setting in ("refined", "literal", False, None):
            self.assertEqual(results[setting], results[True])
        self.assertEqual(pcbx.escape.check(board, classes, project_rules=rules, supply_regions="literal"), results[True])
        self.assertEqual(sorted(results[True]), ["board", "bounds", "pads", "schema", "summary"])      # INTERFACES 5.7 as it was
        for wrong in ("strict", "none", 2):
            with self.assertRaises(EscapeError):
                Escape(board, classes, project_rules=rules, supply_regions=wrong)
        # a coarser cell when it is asked for
        self.assertEqual(Escape(board, classes, project_rules=rules, step=0.1, nets=["/DP"]).grid.step, 0.1)

    def test_copper_that_joins_pads_already(self):
        board, classes, rules = fixture()
        board.add_track("/DP", "F.Cu", (104.0, 120.5), (127.7, 119.905), 0.2)       # J1.3 - U1.5 joined
        result = pcbx.escape.check(board, classes, project_rules=rules)
        self.assertNotIn("/DP", {entry["net"] for entry in result["pads"]})       # nothing left to join on that net
        self.assertEqual(result["summary"]["need_escape"], 15)

    def test_case_012_a_bound_no_route_can_meet(self):
        board, classes, rules = fixture()
        self.assertEqual(pcbx.escape.lower_bounds(board, classes), [])            # the crystal has no place yet
        board.move_footprint("Y1", x=110.0, y=118.0, rot=0.0)                     # 9 mm to the left of U1
        bounds = pcbx.escape.lower_bounds(board, classes)
        self.assertEqual([(entry["net"], entry["from"], entry["to"]) for entry in bounds],
                         [("/XI", "U1.2", "Y1.1"), ("/XO", "U1.3", "Y1.2")])
        pads = {pad.name: pad for fp in board.footprints for pad in fp.pads}
        for entry in bounds:
            measured = pads[entry["from"]].polygon().distance(pads[entry["to"]].polygon())
            self.assertAlmostEqual(entry["bound_mm"], measured, places=3)
            self.assertEqual((entry["limit_mm"], entry["ok"]), (5.0, measured <= 5.0))
        self.assertEqual([entry["ok"] for entry in bounds], [False, False])       # 12.2 and 9.7 mm of copper at least
        board.move_footprint("Y1", x=117.5, y=118.0, rot=0.0)                     # beside the pins
        self.assertEqual([entry["ok"] for entry in pcbx.escape.lower_bounds(board, classes)], [True, True])


# ============================================================================================= the H743 checkpoints
class Work:
    """A scratch folder in ES/tmp that is removed afterwards."""

    def __enter__(self):
        self.path = ROOT / "tmp" / f"test_c_{uuid.uuid4().hex[:8]}"
        self.path.mkdir(parents=True)
        return self.path

    def __exit__(self, *_exc):
        shutil.rmtree(self.path, ignore_errors=True)


def checkpoint(folder: Path, label: str):
    """(project, classes, rules.json, layer plan) of a checkpoint of the 6-layer H743: a working copy under another
    name (the owner's board file knowledge/boards/H743_FC.yaml describes the 8-layer board)."""
    import pcbx.layerplan
    import pcbx.rules
    from pcbx import classify
    from pcbx.rules import currents
    work = folder / label
    work.mkdir(parents=True)
    shutil.copyfile(CHECKPOINTS / label / "H743_FC.kicad_pcb", work / "H743_6L.kicad_pcb")
    for suffix in (".kicad_pro", ".kicad_dru"):
        shutil.copyfile(CHECKPOINTS / "routed_61_open" / f"H743_FC{suffix}", work / f"H743_6L{suffix}")
    project = Project.open(work / "H743_6L.kicad_pro")
    classes = classify.classify_nets(project)
    plan = pcbx.layerplan.plan(project, classes)
    rules = pcbx.rules.derive(project, classes, currents.estimate(project, classes), plan=plan)
    return project, classes, rules, plan


def named_ends():
    """[(net, x, y, class)]: the end the owner's list names for each of its 31 rows of the two blocker classes."""
    point = re.compile(r"\S+\.Cu at \(([-0-9.]+), ([-0-9.]+)\)")
    out = []
    with BLOCKERS.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["Class"] in ("end boxed in, no via site", "no via site reachable"):
                x, y = map(float, point.search(row["Blocker"]).groups())
                out.append((row["Net"], x, y, row["Class"]))
    return out


class TestH743Checkpoints(unittest.TestCase):
    def test_case_026_the_boxed_in_ends_of_the_stuck_board(self):
        """CASE-026 on `routed_61_open`. WHICH SETTING: the default of pcbx.escape, `supply_regions=True` - the
        owner's refined rule for supply regions (N-023) on the router's fields, with the rules.json the engine derives
        for the checkpoint and the ground planes of its layer plan (no cut, N-023f). Not in quick mode the two other
        settings are compared with it: 'literal' (the rule before N-023) may not let more pads away, False (physics
        alone) not fewer; measured, the literal rule names the same 73 pads and physics alone 58."""
        ends = named_ends()
        self.assertEqual(len(ends), 31)
        others = {}
        with Work() as folder:
            project, classes, rules, plan = checkpoint(folder, "routed_61_open")
            board = project.board()
            started = time.perf_counter()
            escape = Escape(board, classes, rules, plan)
            result = escape.to_dict()
            spent = time.perf_counter() - started
            if not QUICK:
                for setting in ("literal", False):
                    others[setting] = pcbx.escape.check(board, classes, rules, plan, supply_regions=setting)
        self.assertLess(spent, 120.0)                                     # measured: 21 - 25 s (13 s before the ground planes)
        self.assertEqual(escape.region_rule, "refined")
        # the fields are the router's: the supply regions with the width their net needs, and the two ground planes
        self.assertEqual(sorted({area.kind for area in escape.fields.areas}), ["ground", "region"])
        self.assertTrue(all(area.width for area in escape.fields.areas
                            if area.kind == "region" and escape.fields.layers[area.number] not in ("F.Cu", "B.Cu")))
        without = [entry for entry in result["pads"] if not entry["ok"]]
        found, missed = 0, []
        for net, x, y, kind in ends:
            near = [entry for entry in without if entry["net"] == net and math.hypot(entry["at"][0] - x, entry["at"][1] - y) <= 0.3]
            found += bool(near)
            if not near:
                missed.append((net, x, y, kind))
        print(f"\nCASE-026, the default (refined rule N-023): {found} of {len(ends)} named ends reported ({spent:.1f} s); "
              f"{result['summary']}; missed: {missed}")
        self.assertGreaterEqual(found, 25)                                # measured: 26
        self.assertEqual(result["summary"]["need_escape"], len(result["pads"]))
        self.assertEqual(result["summary"]["without"], len(without))
        # measured: 111 end pads of the 61 open connections, 73 of them without
        self.assertTrue(90 <= result["summary"]["need_escape"] <= 122, result["summary"])
        if others:
            # entry by entry (a pad name can occur twice: the pads of one pin), in the same order under every setting
            for other in others.values():
                self.assertEqual([entry["pad"] for entry in other["pads"]], [entry["pad"] for entry in result["pads"]])
            ok = {setting: [entry["ok"] for entry in other["pads"]] for setting, other in others.items()}
            ok[True] = [entry["ok"] for entry in result["pads"]]
            opened = [entry["pad"] for entry, before in zip(result["pads"], ok["literal"]) if entry["ok"] and not before]
            print(f"          the other settings: without a way under the literal rule {ok['literal'].count(False)}, "
                  f"physics alone {ok[False].count(False)}; ok only under the refined rule {opened}")
            # each rule is at least as open as the one before it
            self.assertTrue(all(refined or not literal for refined, literal in zip(ok[True], ok["literal"])))
            self.assertTrue(all(bare or not refined for bare, refined in zip(ok[False], ok[True])))
            self.assertLess(ok[False].count(False), len(without))         # measured: 58 against 73
        for entry in without:
            self.assertTrue(entry["via_site_distance_mm"] is None or entry["via_site_distance_mm"] > 1.6, entry)
            self.assertFalse(entry["escape_lane"], entry)
        # the pad the owner's first row names: TP101.1 of /3V3_MCU on the back, hemmed by 3V3_A
        first = next(entry for entry in result["pads"] if entry["pad"] == "TP101.1")
        self.assertEqual((first["net"], first["layer"], first["ok"], first["needs_via"]), ("/3V3_MCU", "B.Cu", False, True))
        self.assertIn("/MCU/3V3_A", first["hemmed_by"])
        self.assertLess(first["free_copper_mm2"], 3.0)                    # the owner's list: 1.6 mm2

    @unittest.skipIf(QUICK, "PCBX_QUICK=1: three checks of the placed board take two minutes")
    def test_the_rule_for_supply_regions_on_the_placed_board(self):
        """B-403 on `pre_routing` (the placed 6-layer H743: no tracks, the supply regions of In3 filled over most of
        the board). The same board under the three settings: the owner's refined rule (N-023, the default) lets pads
        away that the rule before it boxed in, and every via site it gives inside the fill of a region of another
        net has the ring the rule asks for - copper of the region as wide as its net's current needs plus the zone's
        minimum thickness, all round the antipad - measured here on the fill KiCad saved, not on the fields."""
        with Work() as folder:
            project, classes, rules, plan = checkpoint(folder, "pre_routing")
            board = project.board()
            started = time.perf_counter()
            refined = Escape(board, classes, rules, plan)
            literal = Escape(board, classes, rules, plan, supply_regions="literal")
            bare = Escape(board, classes, rules, plan, supply_regions=False)
            spent = time.perf_counter() - started
        # entry by entry (a pad name can occur twice: the pads of one pin), in the same order under every setting
        pads = [entry["pad"] for entry in refined.entries]
        self.assertEqual([entry["pad"] for entry in literal.entries], pads)
        self.assertEqual([entry["pad"] for entry in bare.entries], pads)
        ok = {name: [entry["ok"] for entry in escape.entries]
              for name, escape in (("refined", refined), ("literal", literal), ("none", bare))}
        print(f"\npre_routing, {len(pads)} end pads, without a way: literal rule {ok['literal'].count(False)}, refined rule "
              f"(N-023) {ok['refined'].count(False)}, physics alone {ok['none'].count(False)} ({spent:.1f} s for the three)")
        # each rule is at least as open as the one before it
        self.assertTrue(all(new or not old for new, old in zip(ok["refined"], ok["literal"])))
        self.assertTrue(all(new or not old for new, old in zip(ok["none"], ok["refined"])))
        self.assertGreaterEqual(ok["literal"].count(False) - ok["refined"].count(False), 20)      # measured: 56 (77 -> 21 of 450)
        self.assertLess(ok["none"].count(False), 20)                              # measured: 5
        # the fields of the three: the same regions, their width known only under the refined rule; none at all
        regions = [area for area in refined.fields.areas if area.kind == "region"]
        self.assertTrue(regions and all(area.width for area in regions))
        self.assertEqual([area.net for area in literal.fields.areas], [area.net for area in refined.fields.areas])
        self.assertTrue(all(area.width is None for area in literal.fields.areas if area.kind == "region"))
        self.assertEqual(bare.fields.areas, [])
        # the ring, on the saved fill: slack two cells (the fields measure the depth one cell short)
        step = refined.grid.step
        fills = []
        for area in regions:
            fill = area.zone.fill(refined.layers[area.number])
            shapely.prepare(fill)
            fills.append((area, fill))
        inside = opened = 0
        for entry, before in zip(refined.entries, literal.entries):
            if entry["via_site"] is None:
                continue
            x, y = entry["via_site"]
            _half, clearance, diameter, _drill = refined.numbers(entry["net"], refined.layers[0])
            for area, fill in fills:
                if area.net == entry["net"] or not fill.covers(Point(x, y)):
                    continue
                inside += 1
                opened += entry["via_site"] != before["via_site"]
                need = diameter / 2.0 + max(clearance, area.clearance) + area.width + area.thickness
                self.assertTrue(fill.covers(Point(x, y).buffer(need - 2 * step, 32)),
                                (entry["pad"], entry["via_site"], area.net, round(need, 3)))
        print(f"          via sites of the refined rule inside the fill of a region of another net: {inside} "
              f"({opened} of them are not the literal rule's site), each with its ring of copper")
        self.assertGreaterEqual(inside, 20)
        # no site of the literal rule lies in a fill of another net at all
        for entry in literal.entries:
            if entry["via_site"] is not None:
                for area, fill in fills:
                    self.assertFalse(area.net != entry["net"] and fill.covers(Point(*entry["via_site"])), entry)

    def test_case_012_on_the_placed_board(self):
        with Work() as folder:
            project, classes, _rules, _plan = checkpoint(folder, "pre_routing")
            bounds = {(entry["from"], entry["to"]): entry for entry in pcbx.escape.lower_bounds(project.board(), classes)}
        # sources/FC/H743_FC/LAYOUT_NOTES.md:54: 0.764, 3.266, 7.407 and 9.141 mm of copper at the very least
        for pads, expected in ((("U101.12", "Y101.1"), 0.764), (("U101.13", "Y101.3"), 3.266),
                               (("U502.5", "Y501.1"), 7.407), (("U502.6", "Y501.3"), 9.141)):
            self.assertAlmostEqual(bounds[pads]["bound_mm"], expected, delta=0.005, msg=str(pads))
        self.assertEqual(sorted(pads for pads, entry in bounds.items() if not entry["ok"]),
                         [("U502.5", "Y501.1"), ("U502.6", "Y501.3")])       # the two legs of the OSD crystal: over 5.0 mm

    @unittest.skipIf(QUICK, "PCBX_QUICK=1: the 8-layer board takes most of a minute")
    def test_h743_fc_under_two_minutes(self):
        import pcbx.layerplan
        from pcbx import classify
        rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
        row = next(row for row in rows if row["board"] == "h743_fc" and row["stage"] == "route")
        with Work() as folder:
            project = Project.open(ROOT / row["input"]).copy_to(folder / "work")
            classes = classify.classify_nets(project)
            plan = pcbx.layerplan.plan(project, classes)
            started = time.perf_counter()
            result = pcbx.escape.check(project.board(), classes, None, plan)      # as the judge calls it: no rules.json
            spent = time.perf_counter() - started
            again = pcbx.escape.check(project.board(), classes, None, plan)
        print(f"\nh743_fc (8 layers, placed, no tracks): {spent:.1f} s; {result['summary']}")
        self.assertLess(spent, 120.0)                                     # measured: 36 s
        self.assertEqual(result, again)
        self.assertEqual(result["summary"]["pads"], 707)
        self.assertGreater(result["summary"]["need_escape"], 550)         # measured: 628 end pads, 4 without


if __name__ == "__main__":
    unittest.main()
