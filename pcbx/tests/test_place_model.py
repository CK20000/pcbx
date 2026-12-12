"""
The placement model and the legality of a place (pcbx.place.model, .legal, .metrics) - task B-500.

  * fixed and movable parts: locked + connectors + holes + edge parts; a part off the board is "unplaced";
  * courtyards per side, KiCad's own overlap threshold (0.010 mm, measured here again), assumed courtyards,
    parts without a body (net ties);
  * a place is free only when both pads are clear of foreign copper (CASE-022); holes, rule areas, board edge;
    local clearances of pads and footprints; net-tie copper;
  * the model against KiCad: every human position of the benchmark's place rows is legal - or KiCad's own DRC
    reports the very same parts (0 false alarms, 0 misses); ten moves saved through KiCad have exactly the asked
    poses and no courtyard finding; an overlapping place is refused by the model and reported by KiCad;
  * 10 000 candidate places in seconds (CASE-014); wire length and density; the input is never written.

Needs KiCad (pcbx.kicad.find) for the tests of class WithKiCad. PCBX_QUICK=1 (run_tests.py --quick) keeps the
three place rows of the acceptance and leaves out the survey of all rows and the threshold measurement.
"""
import json
import os
import re
import shutil
import time
import unittest
import uuid
from pathlib import Path

import numpy as np
import shapely

from pcbx import kfile, kicad, sexpr
from pcbx.board import Board, BoardError
from pcbx.place import Model, PlaceError, legal, metrics
from pcbx.place.model import COURTYARD_SHRINK_MM, copper_texts, courtyards_of
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_small.kicad_pcb"
ACCEPTANCE_ROWS = ("public_devobordo.place", "complex_hierarchy.place", "h743_fc.place")
# KiCad DRC findings a placement can cause (ACCEPTANCE.md section 4, scored types that involve a part)
PLACEMENT_FINDINGS = {"clearance", "shorting_items", "hole_clearance", "courtyards_overlap", "copper_edge_clearance",
                      "hole_to_hole", "items_not_allowed", "pth_inside_courtyard", "npth_inside_courtyard"}
# Human positions the model refuses although KiCad's DRC is silent, per board: {kind: parts}. Each is explained:
#   video_4layer  L6 (a coil, footprint LRTDK) draws no courtyard; C60, L1 and L3 sit inside the box pcbx assumes
#                 from its silkscreen outline (12.7 x 31 mm) - the four parts collide in the model, KiCad cannot see it;
#   stickhub      the project sets courtyards_overlap to "ignore": 21 human parts overlap a drawn courtyard, 4 more
#                 an assumed one. The model refuses overlapping parts whatever the project tells KiCad to report.
#   pic_programmer  D8, D9, D12 and R21 stand in (D9, D12) or within the clearance of (D8, R21) the BOX that holds a
#                 text on F.Cu for certain (pcbx.board since D-141: 1.5 font widths per character, pcbx reads no
#                 font). The letters themselves are clear of the pads: KiCad has no finding, the model refuses the
#                 place and claims none.
SILENT_ALARMS = {"video_4layer": {"body": 4}, "stickhub": {"courtyard": 21, "body": 4}, "pic_programmer": {"copper": 4}}


def manifest_rows(stage="place"):
    rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
    return [row for row in rows if row["stage"] == stage]


class Work:
    """A scratch folder in ES/tmp that is removed afterwards."""

    def __enter__(self):
        self.path = ROOT / "tmp" / f"test_c_{uuid.uuid4().hex[:8]}"
        self.path.mkdir(parents=True)
        return self.path

    def __exit__(self, *_exc):
        shutil.rmtree(self.path, ignore_errors=True)


def parts_of(violation):
    """References of the parts a KiCad DRC violation names through a pad or a footprint."""
    found = set()
    for item in violation.get("items", []):
        text = item.get("description", "")
        match = re.match(r"Footprint (\S+)", text)
        if match:
            found.add(match.group(1))
        elif re.search(r"[Pp]ad", text):
            match = re.search(r"\bof (\S+?)(?: on |,|$)", text)
            if match:
                found.add(match.group(1))
    return found


def kicad_placement_errors(board_path):
    """{reference: {finding types}} of KiCad's DRC errors that involve a part (no parity, the board as saved)."""
    report = kicad.drc(Path(board_path), parity=False)
    by_part = {}
    for violation in report["violations"]:
        if violation.get("excluded") or violation.get("severity") != "error":
            continue
        if violation["type"] not in PLACEMENT_FINDINGS:
            continue
        for ref in parts_of(violation):
            by_part.setdefault(ref, set()).add(violation["type"])
    return by_part


class FixtureCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture_hashes = {path: kfile.sha256_of(path) for path in (FIXTURE, FIXTURE.with_suffix(".kicad_pro"))}

    @classmethod
    def tearDownClass(cls):
        for path, digest in cls.fixture_hashes.items():
            assert kfile.sha256_of(path) == digest, f"a test wrote the fixture {path.name}"

    def setUp(self):
        self.project = Project.open(FIXTURE)
        self.board = Board.load(FIXTURE)                # a fresh board per test: moves never leak
        self.project._board = self.board
        self.model = Model.open(self.project)

    def check(self, *args, **kwargs):
        return legal.check(self.model, *args, **kwargs)


class TestModel(FixtureCase):
    def test_fixed_is_locked_connectors_holes_edge(self):
        model = self.model
        self.assertEqual({ref: model.parts[ref].reasons for ref in model.fixed},
                         {"C3": ["locked"], "J1": ["connector"], "H1": ["hole"], "E1": ["edge"]})
        self.assertEqual(model.movable, ["U1", "C1", "C2", "R1", "NT1", "JP1", "X1"])
        self.assertEqual(model.unplaced, ["C2"])                       # the only part off the board
        self.assertFalse(model.parts["C2"].on_board)
        self.assertEqual(model.parts["J1"].kind, "connector")
        self.assertEqual(model.parts["H1"].kind, "hole")
        summary = model.summary()
        self.assertEqual((summary["parts"], summary["fixed"], summary["movable"], summary["unplaced"]), (11, 4, 7, 1))
        self.assertEqual(summary["fixed_by"], {"connector": 1, "edge": 1, "hole": 1, "locked": 1})

    def test_a_fixed_part_is_not_moved(self):
        with self.assertRaises(PlaceError) as caught:
            self.model.move("J1", 110, 110)
        self.assertIn("fixed (connector)", str(caught.exception))
        self.assertEqual(self.board.fp("J1").pose, (104.0, 110.0, 0.0, "F"))
        self.model.move("J1", 104, 114, force=True)                   # the caller may say otherwise
        self.assertEqual(self.board.fp("J1").pose, (104.0, 114.0, 0.0, "F"))

    def test_a_connector_off_the_board_has_to_be_placed(self):
        self.board.move_footprint("J1", x=150.0, y=120.0)
        model = Model.open(self.project)
        self.assertFalse(model.parts["J1"].fixed)                      # not locked, no place yet: somebody places it
        self.assertEqual(model.parts["J1"].kind, "connector")
        self.assertIn("J1", model.unplaced)

    def test_profile_and_argument_fix_parts(self):
        model = Model(self.board, rules=self.project.rules(), fixed=["U1"])
        self.assertEqual(model.parts["U1"].reasons, ["profile"])
        self.assertNotIn("U1", model.movable)

    def test_courtyards_per_side(self):
        model = self.model
        self.assertEqual(sorted(model.courts_now(model.parts["U1"])), ["F"])
        self.assertEqual(sorted(model.courts_now(model.parts["R1"])), ["B"])          # R1 is on the back
        flipped = model.shape("R1", side="F")
        self.assertEqual(sorted(flipped.courts), ["F"])
        self.assertEqual(model.board.fp("R1").side, "B")                              # the question moved nothing
        for ref, part in model.parts.items():                                          # the same outline as pcbx.board
            if part.court_drawn:
                mine = list(model.courts_now(part).values())[0]
                self.assertAlmostEqual(mine.symmetric_difference(part.fp.courtyard()).area, 0.0, places=9, msg=ref)
        # KiCad tests courtyards shrunk by 0.005 mm: 1.82 x 0.92 becomes 1.81 x 0.91
        shrunk = model.courts_now(model.parts["C1"], for_drc=True)["F"]
        self.assertAlmostEqual(shrunk.area, (1.82 - 2 * COURTYARD_SHRINK_MM) * (0.92 - 2 * COURTYARD_SHRINK_MM), places=9)

    def test_no_courtyard_assumed_or_no_body(self):
        model = self.model
        self.assertFalse(model.parts["X1"].court_drawn)
        self.assertTrue(model.parts["X1"].has_body)                    # pcbx assumes a courtyard from the drawings
        self.assertEqual([round(v, 2) for v in model.courts_now(model.parts["X1"])["F"].bounds],
                         [128.25, 106.75, 131.75, 109.25])              # the Fab box 3 x 2 mm grown by 0.25 mm
        self.assertFalse(model.parts["NT1"].has_body)                  # net tie: allow_missing_courtyard
        self.assertEqual(model.courts_now(model.parts["NT1"]), {})
        self.assertEqual(model.shape("NT1").courts, {})

    def test_local_clearances_are_read(self):
        self.assertEqual(self.model.parts["JP1"].overrides, [0.2, 0.2])           # (clearance 0.2) of the footprint
        self.assertEqual(self.model.parts["U1"].overrides, [0.0] * 8)
        self.assertEqual(self.model.override_max, 0.2)
        self.assertEqual(self.model.clearance("/A", "/C", "F.Cu", "Track"), 0.4)  # /A is in class Wide

    def test_courtyard_reader_handles_rect_circle_poly_and_open_outlines(self):
        text = '''(footprint "x" (layer "F.Cu")
            (fp_rect (start -1 -1) (end 1 1) (layer "F.CrtYd"))
            (fp_circle (center 0 0) (end 2 0) (layer "B.CrtYd"))
            (fp_line (start 5 5) (end 6 5) (layer "F.CrtYd")))'''
        courts = courtyards_of(sexpr.loads(text).root)
        self.assertAlmostEqual(courts["F"].area, 4.0, places=9)                    # the open line makes no courtyard
        self.assertAlmostEqual(courts["B"].area, np.pi * 4.0, delta=0.01)
        text = '''(footprint "x" (layer "F.Cu")
            (fp_poly (pts (xy 0 0) (xy 2 0) (xy 2 1) (xy 0 1)) (layer "F.CrtYd"))
            (fp_line (start 5 5) (end 6 5) (layer "B.CrtYd")))'''
        courts = courtyards_of(sexpr.loads(text).root)
        self.assertEqual(sorted(courts), ["F"])                                    # an open outline: no courtyard
        self.assertAlmostEqual(courts["F"].area, 2.0, places=9)


class TestMarginGraphics(unittest.TestCase):
    """KiCad's copper_edge_clearance also counts the graphics on the Margin layer, measured to their DRAWN line: the
    centre line widened by half the stroke (CASE-047: on pw_test1, a rectangle on Margin with a 0.15 mm stroke and an
    edge clearance of 0, copper 0.074 mm from the centre line is an error, 0.076 mm is clean)."""

    def test_copper_keeps_off_the_drawn_margin_line(self):
        row = next(row for row in manifest_rows("route") if row["board"] == "pw_test1")
        project = Project.open(ROOT / row["input"])
        model = Model.open(project)
        self.assertEqual([(len(points), stroke, filled) for points, stroke, filled in model.board.margin_strokes],
                         [(5, 0.15, False)])
        self.assertEqual(model.edge_clearance, 0.0)
        self.assertAlmostEqual(model.outline.area - model.allowed.area, model.margin_area.area, places=6)
        # J2 (a 2 x 22 pin header): its leftmost pad copper ends 0.85 mm left of its position; the left side of the
        # Margin rectangle is the line x = 100
        fp = model.board.fp("J2")
        steps = {0.000: False, 0.040: False, 0.074: False, 0.076: True, 0.200: True}
        for gap, clean in steps.items():
            verdict = legal.check(model, "J2", 100.0 + gap + 0.85, fp.y)
            self.assertEqual("outside" not in verdict.kinds(), clean, f"{gap} mm from the centre line: {verdict.text()[:120]}")
        # beyond the line the board goes on (the outline is larger): only the drawn line itself is closed
        far = legal.check(model, "J2", 92.0, fp.y)
        self.assertNotIn("outside", far.kinds())
        many = legal.check_many(model, "J2", [100.0 + gap + 0.85 for gap in steps], [fp.y] * len(steps))
        self.assertEqual([code == legal.KIND_CODE["outside"] for code in many.why.tolist()],
                         [not clean for clean in steps.values()])


class TestCopperText(unittest.TestCase):
    """Text on a copper layer is copper: KiCad's DRC asks the clearance of a pad to it (found by the block loop on
    complex_hierarchy: parts placed on the board's name gave nine `clearance` errors and eight solder-mask
    bridges). Since the foundation patch D-141 (CASE-061) pcbx.board lists such text under `copper_graphics`
    (kind 'text', net '': a box that holds the text for certain, its bounds measured with KiCad's own outline) and
    the model takes it from there like every copper drawing. `pcbx.place.model.copper_texts()` stays as the
    fallback for a board model that lists no text: with the board as it is it adds nothing, so no text counts
    twice. The box only BOUNDS the letters: a part is kept out of it, and no finding of KiCad is claimed for it
    (`Reason.drc` ''), because KiCad measures the letters themselves."""

    def setUp(self):
        row = next(row for row in manifest_rows("place") if row["board"] == "complex_hierarchy")
        self.model = Model.open(Project.open(ROOT / row["input"]))
        self.texts = [drawing for drawing in self.model.board.copper_graphics if drawing.get("kind") == "text"]

    def test_the_text_is_an_obstacle(self):
        model = self.model
        self.assertEqual([(entry["layer"], entry["text"], entry["net"], entry["owner"]) for entry in self.texts],
                         [("F.Cu", "Complex hierarchy Demo", "", None), ("B.Cu", "Complex hierarchy Demo", "", None)])
        self.assertEqual(model.copper_texts, [])               # the fallback adds nothing to what the board lists
        front = self.texts[0]["shape"]
        self.assertTrue(front.contains(shapely.Point(177.4, 69.0)))             # the anchor of the text
        # R305 (through-hole, pads on both sides) where the first run of the loop put it: on the letters
        verdict = legal.check(model, "R305", 176.16, 67.35, rot=0.0)
        self.assertEqual(verdict.kinds(), ["copper"])
        self.assertEqual(verdict.drc, [])                      # refused, and no finding claimed: the box is a bound
        on_the_text = [reason for reason in verdict.blocking
                       if reason.other == "the box of the text 'Complex hierarchy Demo' on F.Cu"]
        self.assertEqual(sorted(reason.item for reason in on_the_text), ["pad R305.1", "pad R305.2"])
        self.assertTrue(all(reason.net == "" and reason.value <= 1e-9 for reason in on_the_text))
        many = legal.check_many(model, "R305", [176.16, 130.0], [67.35, 100.0], rot=0.0)
        self.assertEqual(many.ok.tolist(), [False, True])
        self.assertEqual(many.why.tolist()[0], legal.KIND_CODE["copper"])

    def test_the_fallback_reads_the_text_itself(self):
        """copper_texts() on a board model that lists no text (the foundation before D-141): both texts are found,
        and each box lies inside the box pcbx.board gives - the foundation's bounds are the wider, measured ones
        (1.5 font widths per character, 1.0 font height above and below a line; here 1.25 and 0.81, ASSUMED), so
        the boxes in use are the safe ones."""
        board = self.model.board

        class WithoutText:
            root = board.root
            copper_graphics = [drawing for drawing in board.copper_graphics if drawing.get("kind") != "text"]

        found = copper_texts(WithoutText)
        self.assertEqual([(entry["layer"], entry["text"]) for entry in found],
                         [("F.Cu", "Complex hierarchy Demo"), ("B.Cu", "Complex hierarchy Demo")])
        for mine, listed in zip(found, self.texts):
            self.assertTrue(listed["shape"].buffer(1e-6).contains(mine["shape"]), mine["layer"])
            self.assertGreater(listed["shape"].area, mine["shape"].area)
        self.assertEqual(copper_texts(board), [])               # every text node is known to the board

    def test_kicad_reports_a_part_on_the_text_and_none_beside_the_box(self):
        model = self.model
        box_of_text = self.texts[0]["shape"].bounds
        on_the_letters = legal.check(model, "R305", 176.16, 67.35, rot=0.0)
        # R304 just below the box (the first legal place along its lower edge), R305 on the letters
        xs = np.arange(box_of_text[0] + 2.0, box_of_text[2] - 2.0, 0.5)
        beside = None
        for y in np.arange(box_of_text[3] + 0.5, box_of_text[3] + 3.0, 0.1):
            ok = legal.check_many(model, "R304", xs, np.full(xs.size, y), rot=0.0).ok
            if ok.any():
                beside = (float(xs[int(np.argmax(ok))]), float(y))
                break
        self.assertIsNotNone(beside)
        self.assertLess(beside[1] - box_of_text[3], 1.6)                         # right beside the box, not far off
        model.move("R304", beside[0], beside[1], rot=0.0)
        model.move("R305", 176.16, 67.35, rot=0.0, check=False)
        with Work() as work:
            path = model.save(work / "complex_hierarchy.kicad_pcb")
            kicad.copy_project_context(model.board.path.parent, work, "complex_hierarchy")
            errors = kicad_placement_errors(path)
        # on the letters KiCad reports a clearance of 0.0000 mm - no short: the text has no net; the model
        # refuses the place because of the box and claims no finding of its own (it does not know the letters)
        self.assertEqual(errors.get("R305"), {"clearance"})
        self.assertEqual((on_the_letters.ok, on_the_letters.kinds(), on_the_letters.drc), (False, ["copper"], []))
        self.assertNotIn("R304", errors)


class TestCopperWithoutANet(unittest.TestCase):
    """A short is a finding between two NETS. A pad that lies on copper without a net is `clearance` with 0.0 mm
    for KiCad 9.0.6: measured on the text above and here on the pad of an unconnected pin - public_devobordo
    U3.9 (the human placement, its tracks stripped), with the capacitor C1 put on it. The model refuses both
    places like any pad on foreign copper; `Reason.drc` names what KiCad reports."""

    def setUp(self):
        row = next(row for row in manifest_rows("route") if row["board"] == "public_devobordo")
        self.model = Model.open(Project.open(ROOT / row["input"]))
        pin = self.model.board.pad("U3.9")
        self.assertEqual(pin.net, "")
        capacitor = self.model.parts["C1"].fp
        first = capacitor.pads[0]
        self.assertTrue(first.net and capacitor.pads[1].net)                     # both pads of C1 carry a net
        # C1 with its first pad on the centre of U3.9
        self.place = (pin.pos[0] - (first.pos[0] - capacitor.x), pin.pos[1] - (first.pos[1] - capacitor.y))

    def test_a_pad_on_a_pad_without_a_net_is_a_clearance_finding(self):
        verdict = legal.check(self.model, "C1", *self.place)
        on_the_pin = [reason for reason in verdict.blocking if reason.other == "pad U3.9"]
        self.assertTrue(on_the_pin)
        self.assertTrue(all(reason.kind == "copper" and reason.drc == "clearance" and reason.value <= 1e-9
                            for reason in on_the_pin))
        self.assertNotIn("shorting_items", verdict.drc)
        # the same capacitor on a pad that HAS a net of another kind is a short, as before
        other = next(pad for pad in self.model.board.fp("U3").pads
                     if pad.net and pad.net not in {own.net for own in self.model.parts["C1"].fp.pads} and pad.smd)
        capacitor = self.model.parts["C1"].fp
        first = capacitor.pads[0]
        there = (other.pos[0] - (first.pos[0] - capacitor.x), other.pos[1] - (first.pos[1] - capacitor.y))
        short = [reason for reason in legal.check(self.model, "C1", *there).blocking
                 if reason.other == f"pad {other.name}" and reason.item == f"pad {first.name}"]
        self.assertEqual([reason.drc for reason in short], ["shorting_items"])

    def test_kicad_reports_the_same(self):
        model = self.model
        verdict = legal.check(model, "C1", *self.place)
        model.move("C1", *self.place, check=False)
        with Work() as work:
            path = model.save(work / model.board.path.name)
            kicad.copy_project_context(model.board.path.parent, work, model.board.path.stem)
            report = kicad.drc(path, parity=False)
        found = {}                                       # finding type -> how often, for C1 against the pad U3.9
        for violation in report["violations"]:
            texts = [item.get("description", "") for item in violation.get("items", [])]
            if violation.get("severity") == "error" and any(re.search(r"\bof C1\b", text) for text in texts) \
                    and any(text.startswith("Pad 9 [<no net>] of U3") for text in texts):
                found[violation["type"]] = found.get(violation["type"], 0) + 1
        self.assertEqual(found, {"clearance": 2})                                # both pads of C1; no shorting_items
        self.assertEqual({reason.drc for reason in verdict.blocking if reason.other == "pad U3.9"}, {"clearance"})


class TestCustomRuleAreas(unittest.TestCase):
    """A custom rule of the project can close a named rule area to footprints: the H743's
    (rule "Grommet occupancy" (condition "A.intersectsArea('GROMMET_*') && A.Reference != 'H1' ...")
    (constraint disallow pad footprint)). The four areas forbid nothing by themselves; KiCad reports a part there as
    `items_not_allowed` (the first run of the block loop placed twelve parts round the mounting holes)."""

    def setUp(self):
        row = next(row for row in manifest_rows("place") if row["board"] == "h743_fc")
        self.model = Model.open(Project.open(ROOT / row["input"]))

    def test_the_areas_of_the_rule_are_closed(self):
        model = self.model
        self.assertEqual(sorted(area["zone"].name for area in model.custom_keepouts),
                         ["GROMMET_1", "GROMMET_2", "GROMMET_3", "GROMMET_4"])
        self.assertTrue(all(area["flags"] == {"footprint", "pad"} and area["rule"] == "Grommet occupancy"
                            for area in model.custom_keepouts))
        self.assertEqual(model.custom_exempt, {})                 # the rule leaves out H1 ... H4 only: fixed parts
        inside = legal.check(model, "C212", 164.75, 117.5, rot=0.0)
        self.assertIn("keepout", inside.kinds())
        self.assertIn("items_not_allowed", inside.drc)
        self.assertIn("rule area 'GROMMET_3' (custom rule 'Grommet occupancy')", inside.text(limit=6))
        self.assertTrue(legal.check(model, "C212", 150.0, 105.0, rot=0.0).ok)
        many = legal.check_many(model, "C212", [164.75, 150.0], [117.5, 105.0], rot=0.0)
        self.assertEqual(many.ok.tolist(), [False, True])
        self.assertEqual(many.why.tolist()[0], legal.KIND_CODE["keepout"])

    @unittest.skipIf(QUICK, "PCBX_QUICK=1: KiCad's DRC on the 8-layer board")
    def test_kicad_reports_the_part_in_the_area(self):
        model = self.model
        model.move("C212", 164.75, 117.5, rot=0.0, check=False)      # in GROMMET_3
        model.move("C213", 150.0, 105.0, rot=0.0)                    # on the free board
        with Work() as work:
            path = model.save(work / "H743_FC.kicad_pcb")
            kicad.copy_project_context(model.board.path.parent, work, "H743_FC")
            report = kicad.drc(path, parity=False)
        named = [violation for violation in report["violations"] if violation["type"] == "items_not_allowed"]
        self.assertEqual(sorted({ref for violation in named for ref in parts_of(violation)}), ["C212"])
        self.assertTrue(all("Grommet occupancy" in violation["description"] for violation in named))


class TestLegal(FixtureCase):
    def test_a_free_place_is_legal(self):
        verdict = self.check("C2", 133, 115)
        self.assertTrue(verdict.ok)
        self.assertTrue(verdict)
        self.assertEqual(verdict.reasons, [])
        self.assertEqual(verdict.pose, (133.0, 115.0, 0.0, "F"))
        self.assertEqual(self.board.fp("C2").pose, (150.0, 105.0, 0.0, "F"))        # a question changes nothing

    def test_where_the_parts_are(self):
        verdicts = legal.check_all(self.model)
        self.assertEqual(sorted(ref for ref, verdict in verdicts.items() if not verdict.ok), ["C2", "E1"])
        self.assertEqual(verdicts["C2"].kinds(), ["outside"])                       # off the board
        self.assertEqual(verdicts["C2"].drc, [])                                    # ... which KiCad does not report
        self.assertEqual(verdicts["E1"].drc, ["copper_edge_clearance"])             # its pad ends on the outline

    def test_an_overlapping_place_is_refused(self):
        verdict = self.check("C2", 126.5, 115)
        self.assertFalse(verdict.ok)
        self.assertIn("courtyard", verdict.kinds())
        self.assertIn("courtyards_overlap", verdict.drc)
        overlap = next(reason for reason in verdict.reasons if reason.kind == "courtyard")
        self.assertEqual(overlap.other, "C1")
        self.assertAlmostEqual(overlap.value, 1.32 * 0.92, places=6)                # 1.214 mm2 of courtyard shared
        with self.assertRaises(PlaceError) as caught:
            self.model.move("C2", 126.5, 115)
        self.assertIn("courtyard of C1", str(caught.exception))
        self.assertEqual(self.board.fp("C2").pose, (150.0, 105.0, 0.0, "F"))        # nothing moved

    def test_courtyards_may_touch_kicad_reports_from_10_um(self):
        self.assertTrue(self.check("C2", 127.82, 115).ok)                           # edge to edge
        self.assertTrue(self.check("C2", 127.811, 115).ok)                          # 0.009 mm overlap: KiCad silent
        verdict = self.check("C2", 127.81, 115)                                     # 0.010 mm: courtyards_overlap
        self.assertEqual((verdict.ok, verdict.drc), (False, ["courtyards_overlap"]))
        self.assertFalse(self.check("C2", 127.82, 115, margin=0.05).ok)             # a caller that wants room

    def test_the_other_side_is_another_courtyard_world(self):
        self.assertTrue(self.check("R1").ok)                                        # on the back under U1
        self.assertTrue(self.check("C2", 120, 117, side="B").ok)
        verdict = self.check("C2", 120, 117)
        self.assertEqual(verdict.kinds(), ["courtyard"])
        self.assertEqual(verdict.blocking[0].other, "U1")

    def test_case_022_a_free_courtyard_is_not_a_free_place(self):
        # CASE-022: the courtyard is free, both pads lie on a track of another net
        verdict = self.check("C2", 115, 126)
        self.assertFalse(verdict.ok)
        self.assertEqual(verdict.kinds(), ["copper"])
        self.assertEqual({reason.item for reason in verdict.reasons}, {"pad C2.1", "pad C2.2"})
        for reason in verdict.reasons:
            self.assertEqual(reason.net, "/SIG")
            self.assertIn("/SIG", reason.text)                                      # the reason names the track's net
        self.assertEqual(verdict.drc, ["shorting_items"])
        # 0.115 mm from the track: a clearance finding with the measured gap and the limit of the rules
        verdict = self.check("C2", 115, 125.45)
        self.assertEqual((verdict.ok, verdict.drc), (False, ["clearance"]))
        self.assertAlmostEqual(verdict.reasons[0].value, 0.115, places=6)
        self.assertAlmostEqual(verdict.reasons[0].limit, 0.2, places=9)
        self.assertTrue(self.check("C2", 115, 125.3).ok)                            # 0.265 mm: enough
        self.assertFalse(self.check("C2", 115, 125.3, margin=0.1).ok)

    def test_copper_of_the_same_net_is_no_obstacle(self):
        # R1 on the front, turned so that its /SIG pad lies on the /SIG track: one net, nothing to keep clear
        shape = self.model.shape("R1", rot=90, side="F")
        self.assertEqual({pad.net: round(pad.bounds[1], 2) for pad in shape.pads}, {"/A": 0.2, "/SIG": -0.76})
        self.assertTrue(self.check("R1", 115, 126.48, rot=90, side="F").ok)
        verdict = self.check("R1", 115, 126.48, rot=270, side="F")                  # now the /A pad is on it
        self.assertEqual((verdict.ok, verdict.reasons[0].item, verdict.reasons[0].net), (False, "pad R1.1", "/SIG"))

    def test_net_class_clearance_and_local_clearance(self):
        # 0.375 mm from pad U1.1 of /A (class Wide: 0.4 mm) is too near, from U1.2 of /B (0.2 mm) it is fine
        verdict = self.check("C2", 115.39, 113.095)
        self.assertEqual((verdict.ok, verdict.drc), (False, ["clearance"]))
        self.assertAlmostEqual(verdict.reasons[0].value, 0.375, places=6)
        self.assertAlmostEqual(verdict.reasons[0].limit, 0.4, places=9)
        self.assertTrue(self.check("C2", 115.39, 114.365).ok)
        # JP1.1 is of /A too, 0.3 mm from the /C track: legal only because JP1 carries a local clearance of 0.2
        self.assertTrue(self.check("JP1").ok)
        self.model.parts["JP1"].overrides = [0.0, 0.0]
        self.model._shapes.clear()
        verdict = self.check("JP1")
        self.assertFalse(verdict.ok)
        self.assertIn("0.300 mm from track of /C on F.Cu (needs 0.400 mm)", verdict.text())

    def test_net_tie_has_no_body_and_its_copper_joins_two_nets(self):
        self.assertTrue(self.check("C2", 130, 122.8).ok)                            # over the box an assumed courtyard would be
        self.assertTrue(self.check("C2", 130.3, 123.11, rot=90).ok)                 # its GND pad 0.1 mm from the tie's copper
        verdict = self.check("C2", 130.3, 123.11, rot=270)                          # its +3V3 pad there
        self.assertFalse(verdict.ok)
        self.assertTrue(any("copper drawing of NT1 (/C + GND)" in reason.text for reason in verdict.reasons))

    def test_assumed_courtyard_blocks_without_a_drc_finding(self):
        verdict = self.check("C2", 131.5, 109.3)
        self.assertEqual((verdict.ok, verdict.kinds(), verdict.drc), (False, ["body"], []))
        self.assertIn("assumed by pcbx", verdict.text())

    def test_holes(self):
        # under the connector's pin on the other side: copper on copper, hole clearance, hole in the courtyard
        verdict = self.check("C2", 104, 112.54, side="B")
        self.assertEqual(verdict.kinds(), ["copper", "hole_copper", "hole_courtyard"])
        self.assertEqual(verdict.drc, ["hole_clearance", "pth_inside_courtyard", "shorting_items"])
        # the mounting hole has no copper: on the back only its drill counts, on the front its courtyard too
        self.assertEqual(self.check("C2", 136, 104, side="B").kinds(), ["hole_copper", "hole_courtyard"])
        self.assertEqual(self.check("C2", 136, 104).kinds(), ["courtyard", "hole_copper", "hole_courtyard"])
        self.assertTrue(self.check("C2", 136, 106.2, side="B").ok)                  # 0.29 mm from the drill: legal
        verdict = self.check("C2", 136, 106.1, side="B")                            # 0.19 mm: hole clearance 0.25
        self.assertEqual((verdict.ok, verdict.drc), (False, ["hole_clearance"]))
        self.assertIn("hole H1 (hole clearance 0.250 mm)", verdict.text())
        self.assertTrue(self.check("C2", 136, 108.5).ok)
        # drill to drill: the connector's 1.0 mm hole 0.1 mm from the 0.3 mm hole of the via at (118, 122)
        verdict = self.check("J1", 118.75, 122)
        self.assertIn("hole_hole", verdict.kinds())
        drilled = next(reason for reason in verdict.reasons if reason.kind == "hole_hole")
        self.assertEqual((drilled.item, drilled.drc), ("hole J1.1", "hole_to_hole"))
        self.assertAlmostEqual(drilled.value, 0.1, places=3)
        self.assertAlmostEqual(drilled.limit, 0.25, places=9)

    def test_rule_areas(self):
        verdict = self.check("C2", 135, 126)
        self.assertEqual((verdict.kinds(), verdict.drc), (["keepout"], ["items_not_allowed"]))
        self.assertIn("rule area 'no parts', which allows no footprints", verdict.text())
        self.assertTrue(self.check("C2", 135, 126, side="B").ok)                    # the area is on F.Cu only
        for side in ("F", "B"):                                                     # 'no pads' is on both layers
            verdict = self.check("C2", 104, 126, side=side)
            self.assertEqual(verdict.kinds(), ["keepout"])
            self.assertIn("allows no pads", verdict.text())

    def test_board_edge(self):
        verdict = self.check("C2", 138.9, 110)                                      # pad 0.34 mm from the edge
        self.assertEqual((verdict.kinds(), verdict.drc), (["outside"], ["copper_edge_clearance"]))
        self.assertIn("0.340 mm from the board edge (needs 0.500 mm)", verdict.text())
        self.assertTrue(self.check("C2", 138.7, 110).ok)                            # 0.54 mm
        verdict = self.check("C2", 145, 110)                                        # off the board altogether
        self.assertEqual((verdict.kinds(), verdict.drc), (["outside"], []))

    def test_many_places_give_the_same_answers_as_one(self):
        xs, ys = np.meshgrid(np.arange(101.0, 140.0, 0.9), np.arange(101.0, 130.0, 0.7))
        xs, ys = xs.ravel(), ys.ravel()
        seen = {}
        for ref, rot, side in (("C2", None, None), ("C2", 90, "B"), ("JP1", 0, "F"), ("J1", 90, "F"), ("U1", 180, "B")):
            many = legal.check_many(self.model, ref, xs, ys, rot=rot, side=side)
            self.assertEqual(len(many), xs.size)
            for index in range(xs.size):
                single = legal.check(self.model, ref, xs[index], ys[index], rot=rot, side=side)
                self.assertEqual(bool(many.ok[index]), single.ok, f"{ref} at ({xs[index]}, {ys[index]}) {rot} {side}")
                if not single.ok:
                    self.assertIn(legal.KINDS[many.why[index]], single.kinds())
            counts = many.counts()
            self.assertEqual(sum(counts.values()), xs.size)
            self.assertEqual(len(many.places()), counts["legal"])
            seen[(ref, rot, side)] = counts
        self.assertGreater(seen[("C2", None, None)]["legal"], 500)
        for kind in ("outside", "courtyard", "body", "copper", "keepout"):
            self.assertIn(kind, seen[("C2", None, None)])
        self.assertIn("hole_copper", seen[("C2", 90, "B")])

    def test_moves_are_seen_at_once_and_undone_exactly(self):
        model, board = self.model, self.board
        mark = board.mark()
        verdict = model.move("C2", 133, 115, rot=90)
        self.assertTrue(verdict.ok)
        self.assertEqual(board.fp("C2").pose, (133.0, 115.0, 90.0, "F"))
        self.assertEqual(model.unplaced, [])
        self.assertEqual(model.moves(), [{"ref": "C2", "x": 133.0, "y": 115.0, "rot": 90.0, "side": "F"}])
        self.assertFalse(self.check("C1", 133, 115).ok)                  # C2 is an obstacle where it is now
        self.assertTrue(self.check("C1", 150, 105).kinds() == ["outside"])
        board.undo(mark)
        self.assertEqual(board.fp("C2").pose, (150.0, 105.0, 0.0, "F"))
        self.assertEqual(model.unplaced, ["C2"])
        self.assertTrue(self.check("C1", 133, 115).ok)

    def test_new_copper_is_seen_at_once(self):
        self.assertTrue(self.check("C2", 133, 118).ok)
        track = self.board.add_track("/SIG", "F.Cu", (131.0, 118.0), (135.0, 118.0), 0.25)
        verdict = self.check("C2", 133, 118)
        self.assertEqual((verdict.ok, verdict.reasons[0].net), (False, "/SIG"))
        self.board.remove(track)
        self.assertTrue(self.check("C2", 133, 118).ok)

    def test_second_footprint_with_a_reference_is_a_fixed_obstacle(self):
        doc = sexpr.loads(FIXTURE.read_text(encoding="utf-8"))
        for node in doc.root.children("footprint"):
            for prop in node.children("property"):
                if prop.values()[:2] == ["Reference", "C3"]:
                    prop.set_atoms(sexpr.Q("Reference"), sexpr.Q("C1"))
        board = Board.from_document(doc)
        model = Model(board, rules=self.project.rules())
        self.assertEqual(model.duplicates, ["C1#2"])
        self.assertEqual(model.parts["C1#2"].reasons, ["locked", "duplicate reference"])
        self.assertEqual(model.parts["C1#2"].fp.pose, (112.0, 108.0, 0.0, "F"))
        self.assertTrue(legal.check(model, "C1#2").ok)                   # judged where it is
        self.assertEqual(legal.check(model, "C2", 112.5, 108).blocking[0].other, "C1#2")
        with self.assertRaises(PlaceError):
            model.move("C1#2", 130, 115, force=True)                     # KiCad finds only the first by its reference

    def test_the_input_is_never_written(self):
        self.model.move("C2", 133, 115)
        with self.assertRaises(BoardError):
            self.model.save(FIXTURE)                                     # HR-OUT-01: never the file that was loaded


class TestMetrics(FixtureCase):
    def test_wire_length(self):
        result = metrics.hpwl(self.model)
        self.assertEqual(result["nets"], 6)
        # /SIG: U1.3 (117.3, 115.635), R1.2 (120.48, 115), J1.2 (104, 112.54) -> 16.48 + 3.095
        self.assertAlmostEqual(result["by_net"]["/SIG"], 19.575, places=6)
        self.assertAlmostEqual(result["total"], sum(result["by_net"].values()), places=3)
        weighted = metrics.hpwl(self.model, weights={"/SIG": 3.0, "GND": 0.0})
        self.assertAlmostEqual(weighted["weighted"], result["total"] + 2 * 19.575 - result["by_net"]["GND"], places=3)
        self.assertNotIn("C2", metrics.placed_refs(self.model))          # a part off the board is no end of a wire

    def test_wire_length_of_candidate_places(self):
        xs, ys = np.array([133.0, 110.0, 127.0]), np.array([115.0, 120.0, 113.0])
        lengths = metrics.hpwl_many(self.model, "C2", xs, ys)
        nets = self.model.parts["C2"].nets
        for index in range(3):
            mark = self.board.mark()
            self.board.move_footprint("C2", x=float(xs[index]), y=float(ys[index]))
            direct = metrics.hpwl(self.model)["by_net"]
            self.assertAlmostEqual(lengths[index], sum(direct[net] for net in nets), places=6)
            self.board.undo(mark)
        weighted = metrics.hpwl_many(self.model, "C2", xs, ys, weights={"GND": 0.0})
        self.assertTrue((weighted < lengths).all())

    def test_spanning_tree(self):
        self.assertEqual(metrics.mst_length([(0, 0), (3, 0), (3, 4)]), 7.0)
        self.assertEqual(metrics.mst_length([(0, 0), (3, 4)], rectilinear=False), 5.0)
        self.assertEqual(metrics.mst_length([(1, 1)]), 0.0)
        self.assertEqual(metrics.mst_length([(0, 0), (10, 0), (0, 1), (10, 1)]), 12.0)

    def test_density(self):
        model = self.model
        grid = metrics.density(model, cell_mm=2.0)
        self.assertEqual(grid["F"].shape, (15, 20))                      # 30 x 40 mm in 2 mm cells
        self.assertAlmostEqual(float(grid["board"].sum()) * 4.0, 1200.0, places=6)
        placed = metrics.placed_refs(model)
        front = sum(model.courts_now(model.parts[ref]).get("F").area for ref in placed
                    if "F" in model.courts_now(model.parts[ref]))
        # E1's courtyard leaves the board by 0.25 x 2.5 mm: that part lies in no cell
        self.assertAlmostEqual(float(grid["F"].sum()) * 4.0, front - 0.625, places=6)
        self.assertAlmostEqual(float(grid["B"].sum()) * 4.0, 1.82 * 0.92, places=6)      # R1 alone
        use = metrics.utilisation(model)
        self.assertAlmostEqual(use["F"], round((front - 0.625) / 1200.0, 4), places=4)
        pins = metrics.pin_density(model, cell_mm=2.0)
        self.assertEqual(float(pins["pads"].sum()), 23.0)                # 25 pads with a net, 2 of them on C2


class WithKiCad(unittest.TestCase):
    """The model against KiCad's own verdict."""

    def test_fixture_as_kicad_sees_it(self):
        with Work() as work:
            project = Project.open(FIXTURE).copy_to(work / "in")
            errors = kicad_placement_errors(project.pcb_path)
            self.assertEqual(errors, {"E1": {"copper_edge_clearance"}})           # the model's verdict, see TestLegal
            # the class Wide of /A is in force, and a local clearance replaces it: C2 0.375 mm from pad U1.1
            # (/A, needs 0.4) is an error for KiCad as for the model; JP1.1 (/A) 0.3 mm from a track is none
            model = Model.open(project)
            self.assertFalse(model.legal("C2", 115.39, 113.095).ok)
            model.move("C2", 115.39, 113.095, check=False)
            out = work / "out" / FIXTURE.name
            kicad.copy_project_context(project.dir, out.parent, project.name)
            model.save(out)
            errors = kicad_placement_errors(out)
            self.assertEqual(errors.get("C2"), {"clearance"})
            self.assertEqual(errors.get("U1"), {"clearance"})
            self.assertNotIn("JP1", errors)

    def test_ten_moves_through_kicad(self):
        row = next(row for row in manifest_rows() if row["id"] == "public_devobordo.place")
        source = ROOT / row["input"]
        before = {path: kfile.sha256_of(path) for path in sorted(source.parent.iterdir()) if path.is_file()}
        with Work() as work:
            project = Project.open(source).copy_to(work / "in")
            model = Model.open(project)
            board = model.board
            x0, y0, x1, y1 = model.outline.bounds
            xs, ys = np.meshgrid(np.arange(x0 + 1.0, x1 - 1.0, 0.5), np.arange(y0 + 1.0, y1 - 1.0, 0.5))
            xs, ys = xs.ravel(), ys.ravel()
            asked = {}
            for index, ref in enumerate(model.unplaced[:10]):
                rot = (0.0, 90.0, 180.0, -90.0)[index % 4]
                side = "B" if index % 5 == 4 else "F"
                many = model.legal_many(ref, xs, ys, rot=rot, side=side, margin=0.05)
                self.assertGreater(int(many.ok.sum()), 0, f"no legal place for {ref}")
                first = int(np.argmax(many.ok))
                verdict = model.move(ref, xs[first], ys[first], rot=rot, side=side, margin=0.05)
                self.assertTrue(verdict.ok)
                asked[ref] = (round(float(xs[first]), 4), round(float(ys[first]), 4), rot, side)
            self.assertEqual(len(asked), 10)
            self.assertEqual(len(model.moves()), 10)
            out = work / "out" / source.name
            kicad.copy_project_context(project.dir, out.parent, project.name)
            started = time.time()
            model.save(out)
            saved = Board.load(out)
            for ref, (x, y, rot, side) in asked.items():
                fp = saved.fp(ref)
                self.assertLess(abs(fp.x - x), 0.001, ref)                         # exactly the asked position
                self.assertLess(abs(fp.y - y), 0.001, ref)
                self.assertLess(abs(((fp.rot - rot + 180.0) % 360.0) - 180.0), 0.001, ref)
                self.assertEqual(fp.side, side, ref)
                for pad_model, pad_saved in zip(sorted(board.fp(ref).pads, key=lambda p: (p.number, p.pos)),
                                                sorted(fp.pads, key=lambda p: (p.number, p.pos))):
                    self.assertLess(abs(pad_model.pos[0] - pad_saved.pos[0]) + abs(pad_model.pos[1] - pad_saved.pos[1]),
                                    0.001, pad_model.name)
            errors = kicad_placement_errors(out)                                   # KiCad's verdict on the ten places
            self.assertEqual({ref: errors[ref] for ref in asked if ref in errors}, {})
            # the same again with an overlapping place: refused by the model, reported by KiCad when forced
            victim, target = model.unplaced[0], next(iter(asked))
            x, y, _rot, side = asked[target]
            verdict = model.legal(victim, x, y, side=side)
            self.assertFalse(verdict.ok)
            self.assertIn(target, {reason.other for reason in verdict.reasons if reason.kind == "courtyard"})
            with self.assertRaises(PlaceError):
                model.move(victim, x, y, side=side)
            model.move(victim, x, y, side=side, check=False)
            out_2 = work / "out2" / source.name
            kicad.copy_project_context(project.dir, out_2.parent, project.name)
            model.save(out_2)
            errors = kicad_placement_errors(out_2)
            self.assertIn("courtyards_overlap", errors.get(victim, set()))
            self.assertIn("courtyards_overlap", errors.get(target, set()))
            self.assertLess(time.time() - started, 120)
        after = {path: kfile.sha256_of(path) for path in sorted(source.parent.iterdir()) if path.is_file()}
        self.assertEqual(before, after)                                            # the input folder is untouched

    @unittest.skipIf(QUICK, "measures KiCad's courtyard threshold again (quick mode)")
    def test_kicad_courtyard_threshold_is_10_um(self):
        row = next(row for row in manifest_rows() if row["id"] == "public_devobordo.place")
        with Work() as work:
            project = Project.open(ROOT / row["input"]).copy_to(work / "in")
            model = Model.open(project)
            board = model.board
            pile = [ref for ref in model.unplaced
                    if model.parts[ref].court_drawn and abs(model.courts_now(model.parts[ref])["F"].area
                                                           - model.courts_now(model.parts[ref])["F"].envelope.area) < 1e-9]
            overlaps = (0.0, 0.009, 0.010, 0.020)
            base_x, cursor_y = board.bounds()[2] + 60.0, board.bounds()[1]
            pairs = []
            for index, overlap in enumerate(overlaps):
                first, second = pile[2 * index], pile[2 * index + 1]
                court = model.courts_now(model.parts[first])["F"]
                fp = board.fp(first)
                board.move_footprint(first, x=round(fp.x + base_x - court.bounds[0], 4),
                                     y=round(fp.y + cursor_y - court.bounds[1], 4))
                court = model.courts_now(model.parts[first])["F"]
                other = model.courts_now(model.parts[second])["F"]
                fp = board.fp(second)
                x = round(fp.x + court.bounds[2] - overlap - other.bounds[0], 4)
                y = round(fp.y + court.bounds[1] - other.bounds[1], 4)
                pairs.append((overlap, first, second, "courtyard" in model.legal(second, x, y).kinds()))
                board.move_footprint(second, x=x, y=y)
                cursor_y += 8.0
            out = work / "out" / (ROOT / row["input"]).name
            kicad.copy_project_context(project.dir, out.parent, project.name)
            board.save(out)
            errors = kicad_placement_errors(out)
            for overlap, first, second, model_says_overlap in pairs:
                reported = "courtyards_overlap" in errors.get(second, set())
                self.assertEqual(reported, overlap >= 0.010, f"KiCad at {overlap} mm: {errors.get(second)}")
                self.assertEqual(model_says_overlap, reported, f"model at {overlap} mm")

    def human_rows(self):
        rows = manifest_rows()
        return [row for row in rows if row["id"] in ACCEPTANCE_ROWS] if QUICK else rows

    def test_human_positions_are_legal_or_kicad_reports_the_same_parts(self):
        """ACCEPTANCE of B-500: on the place rows every human position is legal by the model. Where the model
        refuses one, either KiCad's DRC reports a placement error for the very same part (a true alarm), or the
        alarm is one of the explained ones of SILENT_ALARMS. 0 false alarms, 0 misses. Every board is looked at
        (a board that differs does not hide the ones after it)."""
        totals = {"movable": 0, "alarms": 0, "confirmed_by_kicad": 0, "silent": 0}
        for row in self.human_rows():
            board_name = row["board"]
            project = Project.open(ROOT / row["reference"])
            model = Model.open(project)
            movable = [ref for ref in model.parts if ref.split("#")[0] not in set(row["fixed"])]
            verdicts = {ref: legal.check(model, ref) for ref in movable}
            # The spokes of thermal reliefs (kind 'thermal', B-506) are left out HERE: these are the designers' ROUTED
            # boards, and KiCad counts a track that leaves a pad as a spoke of its thermal relief - the model, which
            # judges a placement before any track is laid, does not. On the same layouts WITHOUT their tracks the kind
            # is measured against KiCad's fill in test_place_thermal.py.
            reasons = {ref: [reason for reason in verdict.reasons if reason.blocking and reason.kind != "thermal"]
                       for ref, verdict in verdicts.items()}
            alarms = {ref: verdicts[ref] for ref, found in reasons.items() if found}
            with_finding = {ref for ref in alarms if any(reason.drc for reason in reasons[ref])}
            silent = {}
            for ref in alarms:
                if not any(reason.drc for reason in reasons[ref]):
                    for kind in sorted({reason.kind for reason in reasons[ref]}):
                        silent[kind] = silent.get(kind, 0) + 1
            with self.subTest(board=board_name):
                self.assertEqual(silent, SILENT_ALARMS.get(board_name, {}), f"{board_name}: unexplained alarms")
                if row["id"] in ACCEPTANCE_ROWS:
                    self.assertEqual(sorted(alarms), [], f"{board_name}: {[v.text() for v in alarms.values()][:3]}")
                if with_finding or not QUICK:
                    kicad_says = {ref for ref in kicad_placement_errors(ROOT / row["reference"]) if ref in movable}
                    self.assertEqual(with_finding, kicad_says, f"{board_name}: model {sorted(with_finding)} "
                                                                 f"KiCad {sorted(kicad_says)}")
            totals["movable"] += len(movable)
            totals["alarms"] += len(alarms)
            totals["confirmed_by_kicad"] += len(with_finding)
            totals["silent"] += len(alarms) - len(with_finding)
        if not QUICK:
            # measured 2026-12-01 on the 18 place rows of bench/manifest.json (15:50: 52 alarms since pcbx.board
            # lists text on copper as a box - the four of pic_programmer, see SILENT_ALARMS; before: 48 / 19 / 29)
            self.assertEqual(totals, {"movable": 1198, "alarms": 52, "confirmed_by_kicad": 19, "silent": 33})

    def test_fixed_parts_of_the_place_rows(self):
        """On a place row the benchmark locked what is fixed and piled up the rest to the right of the board."""
        for row in self.human_rows():
            model = Model.open(Project.open(ROOT / row["input"]))
            fixed = {ref.split("#")[0] for ref in model.fixed}
            self.assertEqual(fixed, set(row["fixed"]) | {ref.split("#")[0] for ref in model.duplicates}, row["id"])
            movable = [ref for ref in model.movable]
            self.assertEqual(len(movable), row["movable"], row["id"])
            self.assertEqual(model.unplaced, movable, row["id"])                 # every movable part is off the board
            # on the human board the same rule (no locks needed) fixes the benchmark's connectors, holes, switches
            human = Model.open(Project.open(ROOT / row["reference"]))
            by_rule = {ref for ref, part in human.parts.items()
                       if set(part.reasons) & {"connector", "switch", "hole", "test_point", "fiducial", "antenna",
                                               "mechanical", "locked"}}
            self.assertEqual({ref.split("#")[0] for ref in by_rule}, set(row["fixed"]), row["id"])

    def test_case_014_ten_thousand_places_in_seconds(self):
        """CASE-014: grid searches over placement candidates timed out at 120 s and 300 s. 10 000 candidate
        places of one 0402 on the H743 before routing: classified in under 15 s (measured: 0.5 s)."""
        project = Project.open(ROOT / "boards" / "h743_fc_checkpoints" / "pre_routing" / "H743_FC.kicad_pcb")
        model = Model.open(project)
        ref = next(ref for ref, part in model.parts.items() if "0402" in part.fp.lib_id and len(part.fp.pads) == 2)
        x0, y0, x1, y1 = model.outline.bounds
        rng = np.random.default_rng(0)
        xs, ys = rng.uniform(x0, x1, 10000), rng.uniform(y0, y1, 10000)
        started = time.time()
        many = legal.check_many(model, ref, xs, ys)
        seconds = time.time() - started
        self.assertLess(seconds, 15.0)
        counts = many.counts()
        self.assertEqual(sum(counts.values()), 10000)
        self.assertGreater(counts["legal"], 50)
        self.assertGreater(counts.get("courtyard", 0), 5000)             # a full board: most places are taken
        for index in rng.choice(10000, 40, replace=False):               # and the answers are the single ones
            self.assertEqual(bool(many.ok[index]), legal.check(model, ref, xs[index], ys[index]).ok)


if __name__ == "__main__":
    unittest.main()
