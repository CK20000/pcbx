"""
The board model (pcbx.board) against KiCad's own numbers, and its editing.

  * pad positions, nets, layers and copper outlines of every board equal what pcbnew computes (CASE-018);
  * in-memory footprint moves (shift, rotate, flip) equal what KiCad does with the same moves;
  * copper edits are written in KiCad's format, undo gives the file back byte for byte (CASE-016);
  * numbers of the owner's notes are reproduced: pad gaps of the H743 (CASE-012), NPTH pegs (CASE-009),
    grommet rule areas (CASE-019), 61 / 326 open connections of the checkpoints (CASE-025);
  * the board a file was loaded from is never written (HR-OUT-01); holdout boards are refused.

Needs KiCad (found by pcbx.kicad.find). PCBX_QUICK=1 (run_tests.py --quick) checks four boards instead of all.
"""
import json
import math
import os
import shutil
import unittest
import uuid
from pathlib import Path

from pcbx import holdout, kicad
from pcbx.board import Board, BoardError

ROOT = Path(__file__).resolve().parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
CHECKPOINTS = ROOT / "boards" / "h743_fc_checkpoints"


def registry():
    return json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))


class Work:
    """A scratch folder in ES/tmp that is removed afterwards."""

    def __enter__(self):
        self.path = ROOT / "tmp" / f"test_{uuid.uuid4().hex[:8]}"
        self.path.mkdir(parents=True)
        return self.path

    def __exit__(self, *_exc):
        shutil.rmtree(self.path, ignore_errors=True)


def match_pads(model_pads, kicad_pads):
    """Pairs (model pad, KiCad pad dict): same number, nearest position (KiCad sorts pads when it saves)."""
    remaining = list(kicad_pads)
    pairs = []
    for pad in model_pads:
        same = [k for k in remaining if k["number"] == pad.number]
        if not same:
            pairs.append((pad, None))
            continue
        x, y = pad.pos
        best = min(same, key=lambda k: math.hypot(k["x"] - x, k["y"] - y))
        remaining.remove(best)
        pairs.append((pad, best))
    return pairs


def compare_with_kicad(board: Board, dump: dict, refs=None):
    """Worst deviations between the model and KiCad's pad dump."""
    worst = {"position": 0.0, "bbox": 0.0, "area": 0.0}
    problems = []
    seen = {}
    count = 0
    for fp in board.footprints:
        if refs is not None and fp.ref not in refs:
            continue
        index = seen.get(fp.ref, 0)
        seen[fp.ref] = index + 1
        entries = dump["footprints"].get(fp.ref, [])
        if index >= len(entries):
            problems.append(f"{fp.ref}: not in KiCad's dump")
            continue
        for pad, kpad in match_pads(fp.pads, entries[index]["pads"]):
            count += 1
            if kpad is None:
                problems.append(f"{pad.name}: no pad with this number in KiCad's dump")
                continue
            x, y = pad.pos
            worst["position"] = max(worst["position"], math.hypot(x - kpad["x"], y - kpad["y"]))
            if (pad.net or "") != (kpad["net"] or ""):
                problems.append(f"{pad.name}: net {pad.net!r} != {kpad['net']!r}")
            if sorted(pad.copper_layers) != sorted(kpad["polys"]):
                problems.append(f"{pad.name}: layers {sorted(pad.copper_layers)} != {sorted(kpad['polys'])}")
            elif kpad["polys"]:
                reference = next(iter(kpad["polys"].values()))
                polygon = pad.polygon()
                bounds = polygon.bounds
                worst["bbox"] = max(worst["bbox"], max(abs(bounds[i] - reference["bbox"][i]) for i in range(4)))
                if reference["area"] > 0:
                    # both outlines are polygons inscribed in the true shape with at most 0.002 mm of sagitta:
                    # a band of that width along the outline is not a difference of the model
                    excess = abs(polygon.area - reference["area"]) - 0.0025 * polygon.length
                    worst["area"] = max(worst["area"], max(0.0, excess) / reference["area"])
    return worst, problems, count


class PadGeometry(unittest.TestCase):
    def test_pads_equal_kicads_own_geometry(self):
        entries = registry()
        if QUICK:
            entries = [e for e in entries if e["name"] in ("h743_fc", "esc_rev1", "pic_programmer", "public_rp2040_minimal")]
        total = 0
        with Work() as work:
            for entry in entries:
                board = Board.load(ROOT / entry["pcb"])
                dump = kicad.pad_dump(ROOT / entry["pcb"], work / "pads.json")
                worst, problems, count = compare_with_kicad(board, dump)
                total += count
                with self.subTest(board=entry["name"]):
                    self.assertEqual(problems[:5], [])
                    self.assertLess(worst["position"], 0.001, "pad position, mm")
                    self.assertLess(worst["bbox"], 0.005, "pad outline bounding box, mm")
                    self.assertLess(worst["area"], 0.005, "pad copper area, relative")
        self.assertGreater(total, 1000 if QUICK else 6000)

    def test_moves_equal_kicads(self):
        cases = [("public_devobordo", 14), ("esc_rev1", 30), ("stickhub", 24)]
        if QUICK:
            cases = cases[:1]
        for name, how_many in cases:
            entry = next(e for e in registry() if e["name"] == name)
            board = Board.load(ROOT / entry["pcb"])
            parts = [fp for fp in board.footprints if fp.pads][::max(1, len(board.footprints) // how_many)][:how_many]
            for i, fp in enumerate(parts):
                if i % 3 == 0:
                    board.move_footprint(fp.ref, fp.x + 1.25, fp.y - 0.75)
                elif i % 3 == 1:
                    board.move_footprint(fp.ref, fp.x + 0.5, fp.y + 0.5, rot=fp.rot + 90 + (15 if i % 2 else 0))
                else:
                    board.move_footprint(fp.ref, fp.x - 2.0, fp.y + 1.0, rot=(37.0 if i % 2 else None),
                                         side="B" if fp.side == "F" else "F")
            with Work() as work:
                out = board.save(work / "moved.kicad_pcb")          # KiCad applies the moves; save() checks positions
                dump = kicad.pad_dump(out, work / "pads.json")
                worst, problems, count = compare_with_kicad(board, dump, refs={fp.ref for fp in parts})
            with self.subTest(board=name):
                self.assertEqual(problems[:5], [])
                self.assertGreater(count, how_many)
                self.assertLess(worst["position"], 0.001)
                self.assertLess(worst["bbox"], 0.005)
                self.assertLess(worst["area"], 0.005)


class FootprintZones(unittest.TestCase):
    def test_a_footprints_rule_area_moves_with_it(self):
        # the antenna keep-out of the module on the RoyalBlue board is drawn inside the footprint
        source = ROOT / "boards" / "royalblue54l_feather" / "RoyalBlue54L-Feather.kicad_pcb"
        board = Board.load(source)
        zone = next(z for z in board.zones if z.footprint)
        part = board.fp(zone.footprint)
        before = zone.outline.centroid
        offset = (before.x - part.x, before.y - part.y)
        board.move_footprint(part.ref, part.x + 3.0, part.y - 2.0)
        after = zone.outline.centroid
        self.assertAlmostEqual(after.x - before.x, 3.0, places=4)
        self.assertAlmostEqual(after.y - before.y, -2.0, places=4)
        board.move_footprint(part.ref, rot=part.rot + 90.0)
        turned = zone.outline.centroid
        # KiCad's angle convention: (x, y) -> (y, -x) for +90 degrees
        self.assertAlmostEqual(turned.x - part.x, offset[1], places=3)
        self.assertAlmostEqual(turned.y - part.y, -offset[0], places=3)
        self.assertAlmostEqual(zone.outline.area, Board.load(source).zones[board.zones.index(zone)].outline.area, places=3)
        with Work() as work:
            out = board.save(work / "moved.kicad_pcb")                       # KiCad moves the zone with the part
            again = Board.load(out)
            saved = next(z for z in again.zones if z.footprint == part.ref and z.name == zone.name)
            self.assertAlmostEqual(saved.outline.centroid.x, turned.x, places=3)
            self.assertAlmostEqual(saved.outline.centroid.y, turned.y, places=3)


class Editing(unittest.TestCase):
    SOURCE = ROOT / "boards" / "public_devobordo" / "devboard.kicad_pcb"

    def test_undo_gives_the_file_back_byte_for_byte(self):
        board = Board.load(self.SOURCE)
        original = self.SOURCE.read_bytes()
        self.assertEqual(board.dumps().encode("utf-8"), original)
        mark = board.mark()
        net = board.tracks[0].net
        board.add_track(net, "F.Cu", (100.0, 100.0), (101.0, 100.0), 0.2)
        board.add_via(net, (101.0, 100.0), 0.6, 0.3)
        board.add_zone(net, ["B.Cu"], [(90, 90), (95, 90), (95, 95), (90, 95)], name="pcbx_test", priority=3,
                       island_area_min=1.0)
        board.remove(board.tracks[0])
        board.remove(board.vias[0])
        board.set_locked(board.tracks[5], True)
        board.move_footprint(board.footprints[0].ref, 1.0, 2.0, rot=45.0)
        counts = (len(board.tracks), len(board.vias), len(board.zones))
        self.assertNotEqual(board.dumps().encode("utf-8"), original)
        self.assertEqual(board.undo(mark), 7)
        self.assertEqual(board.dumps().encode("utf-8"), original)
        self.assertNotEqual((len(board.tracks), len(board.vias), len(board.zones)), counts)
        self.assertEqual(board.pending_moves(), [])

    def test_seeded_uuids_make_a_run_repeatable(self):
        texts = []
        for _ in range(2):
            board = Board.load(self.SOURCE)
            board.seed_uuids(7)
            net = board.tracks[0].net
            board.add_track(net, "F.Cu", (100.0, 100.0), (101.0, 100.0), 0.2)
            board.add_via(net, (101.0, 100.0), 0.6, 0.3)
            board.add_zone(net, ["B.Cu"], [(90, 90), (95, 90), (95, 95), (90, 95)])
            texts.append(board.dumps())
        self.assertEqual(texts[0], texts[1])
        other = Board.load(self.SOURCE)
        other.seed_uuids(8)
        other.add_track(other.tracks[0].net, "F.Cu", (100.0, 100.0), (101.0, 100.0), 0.2)
        self.assertNotEqual(other.tracks[-1].uuid, Board.load(self.SOURCE).tracks[-1].uuid)
        unseeded = [Board.load(self.SOURCE) for _ in range(2)]
        ids = [b.add_via(b.tracks[0].net, (1.0, 1.0), 0.6, 0.3).uuid for b in unseeded]
        self.assertNotEqual(ids[0], ids[1])

    def test_new_copper_is_read_by_kicad(self):
        board = Board.load(self.SOURCE)
        tracks, vias = len(board.tracks), len(board.vias)
        gnd = "GND" if "GND" in board.net_ids else board.nets()[0]
        other = next(n for n in board.nets() if n != gnd)
        pad = board.pads(other)[0]
        x, y = pad.pos
        with Work() as work:
            kicad.copy_project_context(self.SOURCE.parent, work, self.SOURCE.stem)
            clean = kicad.drc_summary(kicad.drc(self.SOURCE, parity=False))
            # a GND via dropped on a pad of another net: KiCad must see a short
            board.add_via(gnd, (x, y), 0.6, 0.3)
            board.add_track(gnd, pad.copper_layers[0], (x, y), (x + 0.3, y), 0.2)
            out = board.save(work / self.SOURCE.name)
            again = Board.load(out)
            self.assertEqual((len(again.tracks), len(again.vias)), (tracks + 1, vias + 1))
            shorted = kicad.drc_summary(kicad.drc(out, parity=False))
        self.assertEqual(clean["errors"], 0)
        self.assertGreater(shorted["errors"], 0)
        self.assertTrue({"shorting_items", "clearance", "hole_clearance"} & set(shorted["errors_by_type"]),
                        shorted["errors_by_type"])

    def test_the_loaded_file_is_never_written(self):
        board = Board.load(self.SOURCE)
        with self.assertRaises(BoardError):
            board.save(self.SOURCE)
        with Work() as work:
            with self.assertRaises(kicad.KiCadError):
                kicad.refill_zones(self.SOURCE, self.SOURCE)
            copy = work / "copy.kicad_pcb"
            board.save(copy)
            self.assertEqual(copy.read_bytes(), self.SOURCE.read_bytes())

    def test_strip_and_refill(self):
        source = ROOT / "boards" / "esc_rev1" / "foc_g431_rev1.kicad_pcb"
        board = Board.load(source)
        zones = len(board.copper_zones)
        counts = board.strip_routing()
        self.assertEqual((len(board.tracks), len(board.vias)), (0, 0))
        self.assertGreater(counts["tracks"], 1000)
        self.assertEqual(len(board.copper_zones), zones)
        self.assertFalse(any(zone.is_filled for zone in board.zones))
        with Work() as work:
            kicad.copy_project_context(source.parent, work, source.stem)
            bare = board.save(work / source.name)
            unfilled = kicad.drc_summary(kicad.drc(bare, parity=False))["unconnected"]
            self.assertLessEqual(abs(unfilled - board.connections_total()), 2)      # the model's count is KiCad's within 2
            filled_dir = work / "filled"
            kicad.copy_project_context(source.parent, filled_dir, source.stem)
            info = kicad.refill_zones(bare, filled_dir / source.name)               # CASE-002: KiCad's Python in its own process
            self.assertGreater(info["filled"], 50)
            filled = Board.load(filled_dir / source.name)
            self.assertTrue(any(zone.is_filled for zone in filled.zones))
            self.assertLess(kicad.drc_summary(kicad.drc(filled_dir / source.name, parity=False))["unconnected"], unfilled)


class NumbersOfTheNotes(unittest.TestCase):
    def test_case_012_lower_bounds_between_pads(self):
        board = Board.load(CHECKPOINTS / "pre_routing" / "H743_FC.kicad_pcb")
        for pad_a, pad_b, noted in (("U101.12", "Y101.1", 0.764), ("U101.13", "Y101.3", 3.266),
                                    ("U502.5", "Y501.1", 7.407), ("U502.6", "Y501.3", 9.141)):
            self.assertAlmostEqual(board.pad_gap(pad_a, pad_b), noted, delta=0.005, msg=f"{pad_a} - {pad_b}")

    def test_case_009_npth_holes_are_in_the_model(self):
        board = Board.load(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")
        holes = board.holes()
        pegs = [h for h in holes if h.kind == "npth" and h.owner.startswith("J401")]
        self.assertEqual(len(pegs), 2, "the two alignment pegs of the USB connector")
        self.assertEqual(sum(1 for h in holes if h.kind == "via"), len(board.vias))
        self.assertEqual(sum(1 for h in holes if h.kind == "npth"), 6)

    def test_case_019_rule_areas_are_in_the_model(self):
        board = Board.load(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")
        names = sorted(zone.name for zone in board.keepouts)
        self.assertEqual(names, ["GROMMET_1", "GROMMET_2", "GROMMET_3", "GROMMET_4"])
        for zone in board.keepouts:
            self.assertEqual(zone.keepout["tracks"], "not_allowed")
            self.assertEqual(zone.keepout["vias"], "not_allowed")
            self.assertIn("F.Cu", zone.layers)
            self.assertGreater(zone.outline.area, 20.0)                      # a 6.5 mm circle is 33 mm2

    def test_case_025_open_connections_of_the_checkpoints(self):
        with Work() as work:
            routed = CHECKPOINTS / "routed_61_open" / "H743_FC.kicad_pcb"
            summary = kicad.drc_summary(kicad.drc(routed, parity=False))
            self.assertEqual((summary["unconnected"], summary["errors"]), (61, 0))
            shutil.copyfile(CHECKPOINTS / "pre_routing" / "H743_FC.kicad_pcb", work / "H743_FC.kicad_pcb")
            for suffix in (".kicad_pro", ".kicad_dru"):
                shutil.copyfile(routed.with_suffix(suffix), work / f"H743_FC{suffix}")
            summary = kicad.drc_summary(kicad.drc(work / "H743_FC.kicad_pcb", parity=False))
            self.assertEqual((summary["unconnected"], summary["errors"]), (326, 0))

    def test_h743_master_is_clean_only_with_its_rules_file(self):
        master = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"
        summary = kicad.drc_summary(kicad.drc(master))
        self.assertEqual((summary["errors"], summary["unconnected"], summary["parity"]), (0, 0, 0))
        with Work() as work:                                                 # CASE-031: without the .kicad_dru
            shutil.copyfile(master, work / master.name)
            shutil.copyfile(master.with_suffix(".kicad_pro"), work / "H743_FC.kicad_pro")
            without = kicad.drc_summary(kicad.drc(work / master.name, parity=False))
        self.assertGreater(without["errors"], 500)

    def test_stackup_and_layers(self):
        board = Board.load(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")
        self.assertEqual(board.copper_layers, ["F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "In5.Cu", "In6.Cu", "B.Cu"])
        self.assertAlmostEqual(board.stackup.copper_thickness("F.Cu"), 0.035)
        self.assertAlmostEqual(board.stackup.copper_thickness("In3.Cu"), 0.0152)
        self.assertAlmostEqual(board.stackup.distance("F.Cu", "In1.Cu"), 0.1164, places=4)
        self.assertAlmostEqual(board.stackup.epsilon_r("F.Cu", "In1.Cu"), 4.16, places=2)
        self.assertEqual(board.flip_layer("In2.Cu"), "In5.Cu")
        bounds = board.bounds()
        self.assertAlmostEqual(bounds[2] - bounds[0], 36.0, places=2)        # 36 x 36 mm (LAYOUT_NOTES.md:9)
        self.assertAlmostEqual(bounds[3] - bounds[1], 36.0, places=2)

    def test_power_regions_of_the_master_are_one_piece_each(self):
        # CASE-023 in its simplest form: KiCad's saved fill has one piece per supply region on In3
        board = Board.load(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")
        regions = [z for z in board.copper_zones if z.layers == ["In3.Cu"] and z.net and "GND" not in z.net]
        self.assertGreaterEqual(len(regions), 6)
        by_net = {}
        for zone in regions:
            by_net[zone.net] = by_net.get(zone.net, 0) + zone.pieces("In3.Cu")
        self.assertTrue(all(pieces >= 1 for pieces in by_net.values()), by_net)


class LocalClearance(unittest.TestCase):
    """A pad's or footprint's own `(clearance x)` replaces the net class and the custom rules in KiCad's DRC
    (found by BUILDER-C with KiCad 9.0.6: boards/pic_programmer JP1, 0.2 mm where the class POWER says 0.28)."""

    @classmethod
    def setUpClass(cls):
        from pcbx.project import Project
        cls.rules = Project.open(ROOT / "boards" / "pic_programmer" / "pic_programmer.kicad_pro").rules()
        cls.board = Board.load(ROOT / "boards" / "pic_programmer" / "pic_programmer.kicad_pcb")

    def test_the_footprints_value_reaches_its_pads(self):
        pad = self.board.pad("JP1.1")
        self.assertEqual((pad.clearance, pad.fp.clearance, pad.clearance_override), (None, 0.2, 0.2))
        plain = next(p for p in self.board.pads() if p.fp.ref != "JP1")
        self.assertIsNone(plain.clearance_override)
        pad.clearance = 0.35                                    # a pad's own value wins over its footprint's
        try:
            self.assertEqual(pad.clearance_override, 0.35)
        finally:
            pad.clearance = None

    def test_a_local_clearance_replaces_class_and_custom_rules(self):
        pad = self.board.pad("JP1.1")
        other = "/pic_sockets/VCC_PIC"
        self.assertEqual(self.rules.clearance(pad.net, other, "B.Cu", type_a="Pad"), 0.28)        # the class alone
        self.assertEqual(self.rules.clearance(pad.net, other, "B.Cu", type_a="Pad",
                                              override_a=pad.clearance_override), 0.2)
        self.assertEqual(self.rules.clearance(pad.net, other, "B.Cu", override_a=0.2, override_b=0.5), 0.5)   # the larger
        self.assertEqual(self.rules.clearance(pad.net, other, "B.Cu", override_a=None, override_b=None), 0.28)
        saved = self.rules.minima["min_clearance"]
        self.rules.minima["min_clearance"] = 0.25               # never below the board minimum
        try:
            self.assertEqual(self.rules.clearance(pad.net, other, "B.Cu", override_a=0.2), 0.25)
        finally:
            self.rules.minima["min_clearance"] = saved
        base = self.rules.hole_clearance()
        self.assertEqual(self.rules.hole_clearance(override_a=base + 0.3), base + 0.3)
        self.assertEqual(self.rules.hole_clearance(override_a=0.0, override_b=None), base)

    def test_graphics_on_the_margin_layer_are_read(self):
        """KiCad's copper_edge_clearance counts Margin graphics like the board edge (BUILDER-B, B-306: 18 of 200
        candidates on pw_test1 were edge errors far inside the outline)."""
        entry = next(e for e in registry() if e["name"] == "pw_test1")
        board = Board.load(ROOT / entry["pcb"])
        self.assertEqual(len(board.margin_lines), 1)
        ring = board.margin_lines[0]
        self.assertEqual(len(ring), 5)                              # a rectangle, closed
        self.assertEqual(ring[0], ring[-1])
        x0, y0, x1, y1 = board.bounds()
        self.assertTrue(all(x0 - 0.01 <= x <= x1 + 0.01 and y0 - 0.01 <= y <= y1 + 0.01 for x, y in ring))
        # the same graphic with its stroke: KiCad measures to the DRAWN line of a Margin graphic, the centre line
        # widened by half the stroke (CHECKER-B's verification of B-306: 20 of 20 steps inside 0.075 mm are errors)
        self.assertEqual(len(board.margin_strokes), 1)
        points, stroke, filled = board.margin_strokes[0]
        self.assertIs(points, ring)
        self.assertEqual((stroke, filled), (0.15, False))
        empty = Board.load(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")
        self.assertEqual((empty.margin_lines, empty.margin_strokes), ([], []))

    def test_a_reference_that_occurs_twice(self):
        board = Board.load(ROOT / "boards" / "pw_foc_drive" / next(
            p.name for p in (ROOT / "boards" / "pw_foc_drive").glob("*.kicad_pcb")))
        holes = board.fps("REF**")
        self.assertEqual(len(holes), 4)
        self.assertIs(board.fp("REF**"), holes[0])
        self.assertEqual(len({fp.uuid for fp in holes}), 4)


class Planes(unittest.TestCase):
    """A supply zone whose outline covers at least 80 % of the board outline is a plane; every other supply zone on
    an inner layer is a region (ACCEPTANCE_NOTES.md N-021, HR-SI-08). Numbers measured on the human originals."""

    CASES = (
        # board file, layer, supply nets on that layer with the share of the outline they cover, the planes
        ("h743_fc/H743_FC.kicad_pcb", "In3.Cu",
         {"/10V_VTX": 0.041, "/3V3_MCU": 0.035, "/5V_BEC": 0.232, "/5V_SYS": 0.037, "/Power/10V_RAW": 0.053,
          "/VBAT_PAD": 0.074}, []),                                  # the owner's six regions
        ("public_motormonster/MotorMonster.kicad_pcb", "In1.Cu", {"+12V": 0.353, "Vdrive": 0.399, "+3V3": 0.066}, []),
        ("royalblue54l_feather/RoyalBlue54L-Feather.kicad_pcb", "In2.Cu", {"VDD": 0.897, "+BATT": 0.080}, ["VDD"]),
        ("video_4layer/video.kicad_pcb", "In2.Cu", {"+5V": 0.939}, ["+5V"]),
        ("synth_led_6layer/synth_led_6layer.kicad_pcb", "In2.Cu", {"+9V": 0.887}, ["+9V"]),
    )

    def test_planes_and_regions_of_the_benchmark_boards(self):
        from pcbx.board import BOARD_WIDE
        self.assertEqual(BOARD_WIDE, 0.80)
        for name, layer, cover, planes in self.CASES:
            board = Board.load(ROOT / "boards" / name)
            for net, share in cover.items():
                zones = [zone for zone in board.copper_zones if zone.net == net and layer in zone.layers]
                self.assertTrue(zones, (name, net))
                self.assertAlmostEqual(board.outline_cover(zones), share, delta=0.0006, msg=f"{name} {net}")
            self.assertEqual(board.supply_planes(layer, cover), planes, name)
            self.assertEqual(board.supply_planes("F.Cu", cover), [], name)        # no such zone on the top side
            self.assertEqual(board.supply_planes(layer, []), [], name)

    def test_cover_counts_overlapping_outlines_once_and_needs_an_outline(self):
        board = Board.load(ROOT / "boards" / "video_4layer" / "video.kicad_pcb")
        plane = next(zone for zone in board.copper_zones if zone.net == "+5V" and "In2.Cu" in zone.layers)
        self.assertAlmostEqual(board.outline_cover([plane, plane]), board.outline_cover(plane), places=9)
        self.assertEqual(board.outline_cover([]), 0.0)
        self.assertLessEqual(board.outline_cover(board.copper_zones), 1.0)


class CopperText(unittest.TestCase):
    """Text on a copper layer is copper for KiCad's DRC (a part or a track over the board's name is a `clearance`
    error: found by BUILDER-C on complex_hierarchy and pic_programmer). The board model lists it under
    copper_graphics as a box that holds the text for certain; the boxes are compared with KiCad's own outline."""

    # board, layer, text, KiCad 9.0.6's bounding box of the drawn text (TransformTextToPolySet), measured 2026-12-01
    MEASURED = (
        ("complex_hierarchy", "F.Cu", "Complex hierarchy Demo", (166.87, 66.104, 188.002, 71.712)),
        ("complex_hierarchy", "B.Cu", "Complex hierarchy Demo", (179.104, 52.47, 184.712, 73.602)),       # turned 90
        ("pic_programmer", "F.Cu", "+8/12V", (77.141, 54.144, 86.079, 57.059)),
        ("pic_programmer", "B.Cu", "PIC PROGRAMMER V03", (111.753, 133.36, 137.095, 135.697)),          # mirrored
        ("pic_programmer", "F.Cu", "1=>>", (164.222, 47.636, 170.984, 49.972)),
        ("video_4layer", "B.Cu", "TEXTE", (56.463, 150.046, 62.758, 151.774)),
    )
    COUNTS = {"complex_hierarchy": 2, "pic_programmer": 19, "video_4layer": 1, "h743_fc": 0, "synth_led_2layer": 0}

    @staticmethod
    def texts(board):
        return [drawing for drawing in board.copper_graphics if drawing.get("kind") == "text"]

    @staticmethod
    def board_of(name):
        entry = next(e for e in registry() if e["name"] == name)
        return Board.load(ROOT / entry["pcb"])

    def test_the_copper_texts_of_the_benchmark_boards_are_obstacles(self):
        from shapely.geometry import box
        boards = {}
        for name, count in self.COUNTS.items():
            boards[name] = self.board_of(name)
            found = self.texts(boards[name])
            self.assertEqual(len(found), count, name)
            for drawing in found:
                self.assertEqual((drawing["net"], drawing["owner"]), ("", None))        # no net: clearance to every net
                self.assertTrue(drawing["layer"].endswith(".Cu"))
        for name, layer, words, measured in self.MEASURED:
            holders = [d for d in self.texts(boards[name]) if d["layer"] == layer and d["text"] == words
                       and d["shape"].contains(box(*measured))]
            self.assertTrue(holders, f"{name} {layer} {words!r}: no box holds KiCad's outline {measured}")
            minx, miny, maxx, maxy = holders[0]["shape"].bounds
            # ... and it is a box round the text, not half the board
            self.assertLess((maxx - minx) * (maxy - miny), 4.0 * (measured[2] - measured[0]) * (measured[3] - measured[1]))

    def test_hidden_text_and_text_off_the_copper_are_no_obstacle(self):
        with Work() as work:
            source = ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb"
            text = source.read_text(encoding="utf-8")
            closing = text.rstrip().rfind(")")
            font = "(effects (font (size 1.5 1.5) (thickness 0.2)))"
            added = (f'  (gr_text "ON COPPER" (at 120 100 0) (layer "F.Cu") {font})\n'
                     f'  (gr_text "ON SILK" (at 120 110 0) (layer "F.SilkS") {font})\n'
                     f'  (gr_text "HIDDEN" (at 120 120 0) (layer "B.Cu") (effects (font (size 1.5 1.5) (thickness 0.2)) (hide yes)))\n')
            path = work / "text.kicad_pcb"
            path.write_text(text[:closing] + added + ")\n", encoding="utf-8")
            found = self.texts(Board.load(path))
            self.assertEqual([(d["layer"], d["text"]) for d in found], [("F.Cu", "ON COPPER")])
            minx, miny, maxx, maxy = found[0]["shape"].bounds
            self.assertTrue(minx < 120 < maxx and miny < 100 < maxy)
            self.assertLess(maxx - minx, 9 * 1.5 * 1.5 + 0.2 + 1e-6)            # 9 characters of at most 1.5 font widths
            self.assertGreater(maxx - minx, 9 * 1.5 * 0.8)

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_every_way_kicad_draws_a_text_stays_inside_the_box(self):
        """Constructed with and measured by KiCad: justified to every side, turned, mirrored, several lines, the
        widest glyphs of the stroke font (m, Greek, Cyrillic, CJK), accents and descenders, and a footprint's own
        text on copper with the footprint turned and flipped."""
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        font = "(size 2 1.5) (thickness 0.3)"
        cases = [('LEFT just', 120, 100, 0, "F.Cu", font, "(justify left)"),
                 ('RIGHT 90', 130, 110, 90, "F.Cu", font, "(justify right)"),
                 ('TOPLEFT 45', 140, 120, 45, "F.Cu", "(size 1.5 1.5) (thickness 0.2)", "(justify left top)"),
                 ('BOTRIGHT mir', 150, 100, 270, "B.Cu", "(size 1.5 1.2) (thickness 0.2)", "(justify right bottom mirror)"),
                 ('three\\nlines of\\ntext', 160, 120, 30, "F.Cu", "(size 1 1) (thickness 0.15)", ""),
                 ('italic bold', 145, 135, 0, "F.Cu", "(size 1.5 1.5) (thickness 0.3) (bold yes) (italic yes)", ""),
                 ('mirror centre 135', 110, 125, 135, "B.Cu", "(size 1.2 1) (thickness 0.18)", "(justify mirror)")]
        for index, words in enumerate(("@@@@@@@@", "mmmmmmmm", "WWWWWWWW", "\u00c4\u00d6\u00dc\u00c9\u00c8\u00ca\u00d1\u00c7", "gjpqy_gj",
                                       "||||[]{}", "\u03a9\u03a9\u03a9\u03a9\u0416\u0416\u0416\u0416", "\u6f22\u5b57\u6f22\u5b57")):
            cases.append((words, 130, 30 + 6 * index, 0, "F.Cu", "(size 2 2) (thickness 0.3)", ""))
        blocks = "".join(f'  (gr_text "{words}" (at {x} {y} {angle}) (layer "{layer}") (effects (font {size}) {justify}))\n'
                         for words, x, y, angle, layer, size, justify in cases)
        script = """
            import sys, json
            import pcbnew
            board = pcbnew.LoadBoard(sys.argv[1])
            plans = [(0.0, False, 0.0), (90.0, False, 45.0), (30.0, True, 0.0), (270.0, True, 90.0), (135.0, False, 20.0)]
            for fp, (turn, flip, text_angle) in zip(sorted(board.GetFootprints(), key=lambda f: f.GetReference()), plans):
                text = pcbnew.PCB_TEXT(fp)
                text.SetText("FP " + fp.GetReference() + " txt")
                text.SetLayer(pcbnew.F_Cu)
                text.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(1.0), pcbnew.FromMM(1.0)))
                text.SetTextThickness(pcbnew.FromMM(0.15))
                pos = fp.GetPosition()
                text.SetPosition(pcbnew.VECTOR2I(pos.x + pcbnew.FromMM(2.0), pos.y + pcbnew.FromMM(1.5)))
                text.SetTextAngleDegrees(text_angle)
                fp.Add(text)
                fp.SetOrientationDegrees(turn)
                if flip:
                    fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT if hasattr(pcbnew, "FLIP_DIRECTION_LEFT_RIGHT") else False)
            pcbnew.SaveBoard(sys.argv[2], board)
            board = pcbnew.LoadBoard(sys.argv[2])
            rows = []
            def take(item, owner):
                if not pcbnew.IsCopperLayer(item.GetLayer()) or not item.IsVisible():
                    return
                poly = pcbnew.SHAPE_POLY_SET()
                item.TransformTextToPolySet(poly, 0, 5000, pcbnew.ERROR_INSIDE)
                rings = []
                for index in range(poly.OutlineCount()):
                    line = poly.Outline(index)
                    rings.append([[line.CPoint(i).x / 1e6, line.CPoint(i).y / 1e6] for i in range(line.PointCount())])
                rows.append({"owner": owner, "layer": pcbnew.BOARD.GetStandardLayerName(item.GetLayer()), "rings": rings})
            for drawing in board.GetDrawings():
                if drawing.GetClass() == "PCB_TEXT":
                    take(drawing, None)
            for fp in board.GetFootprints():
                for item in list(fp.GraphicalItems()) + list(fp.GetFields()):
                    if item.GetClass() in ("PCB_TEXT", "PCB_FIELD"):
                        take(item, fp.GetReference())
            print("ROWS" + json.dumps(rows))
        """
        with Work() as work:
            source = ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb"
            text = source.read_text(encoding="utf-8")
            first = work / "cases.kicad_pcb"
            first.write_text(text[:text.rstrip().rfind(")")] + blocks + ")\n", encoding="utf-8")
            saved = work / "cases_saved.kicad_pcb"
            out = kicad.run_python(script, args=[first, saved], timeout=300)
            rows = json.loads(out[out.index("ROWS") + 4:])
            mine = self.texts(Board.load(saved))
        self.assertEqual(len(rows), len(cases) + 5)
        self.assertEqual(len(mine), len(rows))
        smallest = 9e9
        for row in rows:
            drawn = unary_union([Polygon(ring).buffer(0) for ring in row["rings"] if len(ring) >= 3])
            holders = [d for d in mine if d["layer"] == row["layer"] and d["owner"] == row["owner"]
                       and drawn.difference(d["shape"].buffer(1e-6)).area < 1e-9]
            self.assertTrue(holders, f"KiCad draws outside every box: owner {row['owner']} on {row['layer']}, bounds {drawn.bounds}")
            smallest = min(smallest, min(d["shape"].exterior.distance(drawn) for d in holders))
        self.assertGreater(smallest, 0.05)                                   # measured: 0.148 mm (accented capitals, 2 mm font)

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_the_letters_from_kicad_replace_the_box_of_a_board_text(self):
        """C-702, Board.use_text_outlines(): the box holds a text for certain, the letters are what KiCad measures.
        Measured by BUILDER-A on pic_programmer.route (2026-12-01): the box of '1=>>' kept 4 connections open - a
        track at (170.05, 52.1) was refused 0.22 mm from the box and is 2.3 mm from the letters."""
        from shapely.geometry import Point
        plain = self.board_of("pic_programmer")
        self.assertFalse(any(drawing.get("exact") for drawing in self.texts(plain)))      # no call: nothing changes
        board = self.board_of("pic_programmer")
        of_board = [drawing for drawing in self.texts(board) if drawing["owner"] is None]
        boxes = sum(drawing["shape"].area for drawing in of_board)
        self.assertEqual(len(of_board), 19)
        self.assertEqual(board.use_text_outlines(), 19)
        for drawing in of_board:
            self.assertTrue(drawing["exact"])
            self.assertLess(drawing["shape"].difference(drawing["box"].buffer(0.011)).area, 1e-9)
        self.assertLess(sum(drawing["shape"].area for drawing in of_board), 0.25 * boxes)   # measured 219.9 of 1643.2 mm2
        spot = Point(170.05, 52.1)
        arrow = min(of_board, key=lambda drawing: drawing["box"].distance(spot))
        self.assertEqual(arrow["text"], "1=>>")
        self.assertAlmostEqual(arrow["box"].distance(spot), 1.02, delta=0.02)
        self.assertGreater(arrow["shape"].distance(spot), 2.0)                              # measured 2.34 mm
        self.assertEqual(board.use_text_outlines(), 0)                                      # nothing left to do
        self.assertEqual(board.warnings, plain.warnings)

        def no_kicad(*_args, **_kwargs):
            raise AssertionError("KiCad was asked a second time for the same board file")
        original = kicad.run_python
        kicad.run_python = no_kicad                      # the answer is kept by the hash of the file
        try:
            self.assertEqual(self.board_of("pic_programmer").use_text_outlines(), 19)
        finally:
            kicad.run_python = original

    def test_an_outline_that_leaves_its_box_is_not_trusted(self):
        """The bound is never given up for nothing: an outline outside the box, or one for another layer, leaves the
        box where it is - and says so."""
        board = self.board_of("complex_hierarchy")
        of_board = [drawing for drawing in self.texts(board) if drawing["owner"] is None]
        self.assertGreaterEqual(len(of_board), 2)
        first, second = of_board[0], of_board[1]

        def key(drawing):
            return drawing["node"].value("uuid") or drawing["node"].value("tstamp")
        _minx, _miny, maxx, maxy = first["shape"].bounds
        outside = [[maxx + 1, maxy + 1], [maxx + 2, maxy + 1], [maxx + 2, maxy + 2]]
        centre = second["shape"].centroid
        inside = [[centre.x - 0.2, centre.y - 0.2], [centre.x + 0.2, centre.y - 0.2],
                  [centre.x + 0.2, centre.y + 0.2], [centre.x - 0.2, centre.y + 0.2]]
        done = board.use_text_outlines({key(first): {"layer": first["layer"], "rings": [outside]},
                                        key(second): {"layer": "In9.Cu", "rings": [inside]}})
        self.assertEqual(done, 0)
        self.assertFalse(first.get("exact"))
        self.assertFalse(second.get("exact"))
        self.assertTrue(any("leaves the box" in warning for warning in board.warnings))
        self.assertEqual(board.use_text_outlines({key(second): {"layer": second["layer"], "rings": [inside]}}), 1)
        self.assertTrue(second["exact"])
        self.assertIn("box", second)
        self.assertAlmostEqual(second["shape"].area, 0.16, delta=0.03)
        self.assertFalse(first.get("exact"))

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_kicad_agrees_with_the_letters_not_with_the_box(self):
        """A track INSIDE the box of a text but clear of its letters has no finding of KiCad's DRC against the text; a
        track across the letters has one. The outline is what the judge measures, the box only a bound."""
        from shapely.geometry import LineString
        board = self.board_of("complex_hierarchy")
        self.assertGreaterEqual(board.use_text_outlines(), 1)
        text = max((drawing for drawing in self.texts(board)
                    if drawing["owner"] is None and drawing["layer"] == "F.Cu" and drawing.get("exact")),
                   key=lambda drawing: drawing["box"].area)
        text_uuid = text["node"].value("uuid") or text["node"].value("tstamp")
        minx, miny, maxx, maxy = text["box"].bounds
        middle = text["shape"].centroid
        half = min(3.0, (maxx - minx) / 2.0 - 0.5)
        inner = text["box"].buffer(-0.2)
        clear_y = None
        steps = int((maxy - miny) / 0.1)
        for step in range(3, steps - 2):
            y = miny + 0.1 * step
            line = LineString([(middle.x - half, y), (middle.x + half, y)])
            if inner.contains(line) and text["shape"].distance(line) >= 0.6:
                clear_y = y
                break
        self.assertIsNotNone(clear_y, "no line inside the box that is 0.6 mm clear of the letters")
        across_line = LineString([(middle.x - half, middle.y), (middle.x + half, middle.y)])
        self.assertTrue(text["shape"].intersects(across_line))
        net = next(track.net for track in board.tracks if track.net)
        clear = board.add_track(net, "F.Cu", (middle.x - half, clear_y), (middle.x + half, clear_y), 0.2)
        across = board.add_track(net, "F.Cu", (middle.x - half, middle.y), (middle.x + half, middle.y), 0.2)
        with Work() as work:
            saved = board.save(work / "letters.kicad_pcb")
            report = kicad.drc(saved, parity=False)
        against_text = {clear.uuid: 0, across.uuid: 0}
        for violation in report.get("violations", []):
            uuids = {item.get("uuid") for item in violation.get("items", [])}
            for track_uuid in against_text:
                if track_uuid in uuids and text_uuid in uuids:
                    against_text[track_uuid] += 1
        self.assertEqual(against_text[clear.uuid], 0, "KiCad has a finding where the track is clear of the letters")
        self.assertGreaterEqual(against_text[across.uuid], 1, "KiCad has no finding for a track across the letters")


class ZoneCutOuts(unittest.TestCase):
    """The first `polygon` of a zone is its outline, every further one a cut-out (KiCad: ZONE::AddPolygon). Found by
    BUILDER-C on 2026-12-02: the model united the rings, so the +3V3 zone of public_rp2040_minimal on F.Cu had
    2550.0 mm2 with its two cut-outs counted as pour, where KiCad's own outline has 1564.3 mm2 and its fill lays no
    copper in either (CASE-079). It is the only zone with cut-outs on the 61 boards of the registry and the benchmark."""

    BOARD = ROOT / "boards" / "public_rp2040_minimal" / "RP2040_minimal.kicad_pcb"

    def test_further_rings_are_cut_outs(self):
        from shapely.geometry import Polygon
        board = Board.load(self.BOARD)
        zone = next(zone for zone in board.copper_zones if len(zone.outline_pts) > 1)
        self.assertEqual((zone.net, zone.layers, [len(ring) for ring in zone.outline_pts]), ("+3V3", ["F.Cu"], [4, 22, 14]))
        rings = [Polygon(ring) for ring in zone.outline_pts]
        self.assertAlmostEqual(rings[0].area, 2550.0, places=3)
        self.assertAlmostEqual(zone.outline.area, rings[0].area - rings[1].area - rings[2].area, places=6)
        self.assertAlmostEqual(zone.outline.area, 1564.307, places=2)          # pcbnew: 1564.307125 mm2, one outline, two holes
        self.assertEqual(len(zone.outline.interiors), 2)
        fill = zone.fill("F.Cu")
        self.assertGreater(fill.area, 900.0)
        for ring in rings[1:]:
            self.assertFalse(zone.outline.contains(ring.representative_point()))    # a pad there is not on this pour
            self.assertAlmostEqual(fill.intersection(ring).area, 0.0, places=4)     # and KiCad lays no copper there
        self.assertAlmostEqual(fill.difference(zone.outline.buffer(0.001)).area, 0.0, places=3)
        for other in board.copper_zones:                                            # a zone of one ring is that ring
            if len(other.outline_pts) == 1:
                self.assertAlmostEqual(other.outline.area, Polygon(other.outline_pts[0]).area, places=6)

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_the_outline_of_every_zone_has_kicads_area(self):
        """pcbnew's own outline (ZONE::Outline, holes subtracted) of every zone and rule area of the registry's boards,
        the zones of footprints included."""
        script = """
            import sys, json
            import pcbnew
            board = pcbnew.LoadBoard(sys.argv[1])
            rows = {}
            def take(zone):
                outline = zone.Outline()
                rows[zone.m_Uuid.AsString()] = [outline.Area() / 1e12, outline.OutlineCount(),
                                                sum(outline.HoleCount(i) for i in range(outline.OutlineCount())),
                                                outline.ArcCount()]
            for zone in board.Zones():
                take(zone)
            for fp in board.GetFootprints():
                for zone in fp.Zones():
                    take(zone)
            print("ROWS" + json.dumps(rows))
        """
        import textwrap
        compared = with_holes = 0
        for entry in registry():
            path = ROOT / entry["pcb"]
            try:
                holdout.guard(path)
            except PermissionError:
                continue
            said = kicad.run_python(textwrap.dedent(script), [str(path)], timeout=300)
            rows = json.loads(said[said.rindex("ROWS") + 4:].strip().splitlines()[0])
            board = Board.load(path)
            zones = {zone.uuid: zone for zone in board.zones}                    # teardrops and mask openings too
            zones.update({zone.uuid: zone for fp in board.footprints for zone in fp.zones})
            for uuid_text, (area, outlines, holes, arcs) in rows.items():
                zone = zones.get(uuid_text)
                if zone is None:
                    continue
                self.assertEqual(outlines, 1, f"{entry['name']} {uuid_text}")
                # exact where the outline has straight sides; an arc is drawn by KiCad and by the model with their own chords
                # (royalblue54l_feather +BATT, 7 arcs: 0.003 of 105.8 mm2) - a cut-out counted as pour is hundreds of mm2
                delta = 1e-4 if not arcs else 1e-3 + 1e-4 * area
                self.assertAlmostEqual(zone.outline.area, area, delta=delta, msg=f"{entry['name']} {zone.net} {uuid_text}")
                compared += 1
                with_holes += 1 if holes else 0
        self.assertGreater(compared, 300)
        self.assertGreaterEqual(with_holes, 1)


class FillThroughSave(unittest.TestCase):
    """`Board.save(fill=True)` fills as KiCad fills the project's own board. Two defects found by BUILDER-C on
    2026-12-02 (CASE-081): the stage file had another name than the board, so KiCad found no project beside it and
    filled under its DEFAULT rules; and a fill in the job that had just moved footprints dropped, as islands, the
    pours that only pads of MOVED parts join. Measured on the place input of esc_rev1."""

    SOURCE = ROOT / "bench" / "boards" / "esc_rev1" / "place" / "foc_g431_rev1.kicad_pcb"

    @staticmethod
    def areas(path):
        out = {}
        for zone in Board.load(path).copper_zones:
            for layer in zone.layers:
                out[layer] = round(out.get(layer, 0.0) + zone.filled_area(layer), 2)
        return out

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_the_fill_is_made_under_the_rules_of_the_project(self):
        source = self.SOURCE
        with Work() as work:
            kicad.copy_project_context(source.parent, work / "in", source.stem, with_schematic=False)
            shutil.copyfile(source, work / "in" / source.name)
            kicad.refill_zones(work / "in" / source.name, work / "project" / source.name)       # the project beside it
            shutil.copyfile(source, work / "bare.kicad_pcb")
            kicad.refill_zones(work / "bare.kicad_pcb", work / "default" / "bare.kicad_pcb")    # no project: default rules
            by_project, by_default = self.areas(work / "project" / source.name), self.areas(work / "default" / "bare.kicad_pcb")
            self.assertGreater(by_project["F.Cu"] - by_default["F.Cu"], 10.0)                    # the fixture bites: 2077.62 / 2018.67
            saved = Board.load(source).save(work / "saved" / source.name, apply_moves=False, fill=True)
            self.assertEqual(self.areas(saved), by_project)
            self.assertEqual(sorted(path.name for path in (work / "saved").iterdir()), [source.name])   # no stage left behind
            self.assertEqual(Board.load(source).dumps().encode("utf-8"), source.read_bytes())             # HR-OUT-01

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_a_fill_after_moves_keeps_the_pour_that_only_a_moved_part_joins(self):
        source = self.SOURCE
        board = Board.load(source)
        centre = board.outline.centroid
        part = next(fp for fp in board.footprints if len(fp.pads) == 2 and any(pad.net == "GND" for pad in fp.pads))
        self.assertEqual(self.areas(source).get("B.Cu", 0.0), 0.0)             # nothing joins the back pour on the input
        with Work() as work:
            board.move_footprint(part.ref, round(centre.x, 2), round(centre.y, 2), side="B")
            in_one_job = board.save(work / "one" / source.name, fill=True)       # moved and filled in the same KiCad job
            again = Board.load(source)
            again.move_footprint(part.ref, round(centre.x, 2), round(centre.y, 2), side="B")
            kicad.copy_project_context(source.parent, work / "two", source.stem, with_schematic=False)
            moved = again.save(work / "two" / source.name)
            kicad.refill_zones(moved, work / "fresh" / source.name)              # a fresh load of the moved board
            fresh = self.areas(work / "fresh" / source.name)
            self.assertGreater(fresh["B.Cu"], 1000.0)                            # the moved pad joins the back pour: 2122.49 mm2
            self.assertEqual(self.areas(in_one_job), fresh)


class Guard(unittest.TestCase):
    def test_holdout_boards_are_refused(self):
        """v2: the two holdout boards are NOT in the tree (HOLDOUT.md); the guard refuses a file whose SHA-256 is in
        the list, and any file under a folder named _holdout or holdout. A file with a listed hash cannot be made, so
        a stand-in list in a scratch folder names a copy of a free board."""
        import hashlib
        import json
        import shutil
        import tempfile
        self.assertEqual(sorted((ROOT / "boards" / "_holdout").rglob("*.kicad_pcb")), [])
        listed = json.loads((ROOT / "boards" / "holdout_hashes.json").read_text(encoding="utf-8"))["sha256"]
        self.assertTrue(listed)
        self.assertTrue(all(len(digest) == 64 and set(digest) <= set("0123456789abcdef") for digest in listed))
        free = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"
        self.assertFalse(holdout.is_holdout(free))
        saved = (holdout.HASH_FILE, holdout._hashes)
        with tempfile.TemporaryDirectory(prefix="guard_") as scratch:
            copy = Path(scratch) / "stand_in.kicad_pcb"
            shutil.copyfile(ROOT / "bench" / "boards" / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb", copy)
            stand_in = Path(scratch) / "holdout_hashes.json"
            stand_in.write_text(json.dumps({"sha256": [hashlib.sha256(copy.read_bytes()).hexdigest()]}), encoding="utf-8")
            try:
                holdout.HASH_FILE, holdout._hashes = stand_in, None
                self.assertTrue(holdout.is_holdout(copy))
                with self.assertRaises(holdout.HoldoutError):
                    Board.load(copy)
                self.assertFalse(holdout.is_holdout(free))
            finally:
                holdout.HASH_FILE, holdout._hashes = saved
            named = Path(scratch) / "_holdout" / "x.kicad_pcb"
            named.parent.mkdir()
            shutil.copyfile(copy, named)
            with self.assertRaises(holdout.HoldoutError):
                Board.load(named)

    def test_without_the_list_of_hashes_nothing_is_opened(self):
        """Where boards/ exists (the ES tree, a benchmark snapshot) a missing list must not open the guard."""
        saved = (holdout.HASH_FILE, holdout._hashes)
        try:
            holdout.HASH_FILE = ROOT / "boards" / "no_such_list.json"
            holdout._hashes = None
            with self.assertRaises(holdout.HoldoutError):
                Board.load(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")
            holdout.HASH_FILE = ROOT / "tmp" / "no_such_folder" / "holdout_hashes.json"     # a plain installation
            holdout._hashes = None
            self.assertFalse(holdout.is_holdout(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb"))
        finally:
            holdout.HASH_FILE, holdout._hashes = saved


if __name__ == "__main__":
    unittest.main()
