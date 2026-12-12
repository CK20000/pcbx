"""
The PROOF of an area (pcbx.area.prove) - task A-103, F1-3: its connections routed inside its polygon, every net that
leaves it ended on an exit on its edge - by BUILDER-B's router (pcbx.route.confined, task B-304) and counted by
KiCad.

  * place_loop, the converter's block placed in its box (pcbx.area.place) and proven: the two nets inside are routed,
    the two that leave end ON their pins on the edge, no copper of the proof lies outside the polygon, no part of
    the board has moved; the proof is JSON without a clock; the same call gives the same copper;
  * KiCad's own word on the board that was written: no error the placed board does not have, and as many
    connections closed as the area has inside;
  * NOT ALL ROUTED - PATH FIRST, SPACE SECOND, THE AREA'S GROUND LAST:
      - nudge_proof (a board with a neck, one capacitor in the way): ONE nudge of that part decides the proof;
      - area_neck (the same parts on a plain board, the neck is the AREA's shape and too narrow by a track): no
        part can give way, the area GROWS at the side of the cut - over free ground - and is proven there; the
        proof names the given polygon and the grown one, no part has moved, KiCad names no new error;
      - the same area with growing switched off, and with other areas along the neck: NOT proven, the failing
        connection named with its reason, its cut and what was tried;
      - nudge_narrow (the BOARD's neck too narrow: neither a nudge nor growing opens it): an area made too small
        on purpose is not accepted - every failing net is named, nothing has moved, the polygon is as given;
  * THE COMMAND `pcbx area prove` (a process of its own): ONE JSON document; the small area grows and is proven -
    exit 0, a warning says so, the run folder holds the board with the copper, the area file with the GROWN polygon,
    the pins, the proof and `locked`, KiCad's two reports and the record; with --no-grow exit 1, error `open` with
    the net, the area as it was drawn and not locked; the input is never written; without the switch exit 2;
  * WAITS FOR VIAS (D-035): a pad of a net that lives on a plane or a supply region has its way there by a via on
    its copper, a plated through-hole pad or a fill of its net - while one has none the area does not say `proven`:
    state `waits_for_vias`, `waits` names the nets and the pads, the command ends 1 with the error `open` (the scene
    stands with THE FAN-OUT FIRST PINNED OFF, whatever the tree keeps and the caller tries); ITS TWIN with
    V2-FANOUT-FIRST on (A-107): the try gives each of those pads its via inside the area, it stands by the one count
    of every try, and the area is PROVEN - which says that every pad of the rail has its via in the area and that the
    via crosses the layer the plan gives the rail, not that the plane is on the board (shaping it is F2's);
  * WHAT STANDS AT THE EDGE is handed to the pins as it stands - the pads and holes of the other parts, rule areas
    without tracks: how far an exit keeps off is the exits' own width, and a net that lives on a plane and is as wide
    as a region in rules.json (esc_rev1: its ground, 83.73 mm) takes no exit from the others;
  * an area that is not placed is refused; behind its switch.

Without pcbx.route.confined in the tree the module is skipped. The module tries the nudge's switch too: what the
proof does is then the same whatever the caller tries.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from shapely.geometry import LineString, Point, Polygon, box

from pcbx import improve, kicad
from pcbx import nudge as nudge_module
from pcbx.area import SWITCH, Area, AreaError, AreaSet, Index
from pcbx.area import pins as pins_module
from pcbx.area import place as place_module
from pcbx.area import prove as prove_module
from pcbx.area.place import SWITCH as PLACE_SWITCH
from pcbx.area.runfolder import drc_compare
from pcbx.board import Board
from pcbx.project import Project

try:
    from pcbx.route import confined as _confined
    ROUTER_SWITCH = _confined.SWITCH
except ImportError:                                   # a tree without B-304
    _confined, ROUTER_SWITCH = None, "V2-ROUTE-CONFINED"
try:
    from pcbx.fanout import first as _fanout_first
    if not hasattr(_fanout_first, "for_the_proof"):
        _fanout_first = None
except ImportError:                                   # a tree without B-303: the twin of the waiting area is skipped
    _fanout_first = None

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
BUCK_BOX = [(132, 104), (156, 104), (156, 126), (132, 126)]
BUCK_PARTS = ["C6", "C7", "L1", "U2"]              # the converter, its inductor, its input and its output capacitor
TOL = 1e-6
QUICK = os.environ.get("PCBX_QUICK") == "1"
H743_PLACE = ROOT / "bench" / "boards" / "h743_fc" / "place" / "H743_FC.kicad_pro"
SCENES = ROOT / "pcbx" / "tests" / "fixtures" / "a"
NUDGE_PROOF = SCENES / "nudge_proof.kicad_pcb"       # the board has a neck 2.22 mm high, C7 stands in it
AREA_NECK = SCENES / "area_neck.kicad_pcb"           # the same parts on a plain board: the neck is the area's own shape
NARROW = SCENES / "nudge_narrow.kicad_pcb"           # the board's neck is 1.9 mm high: nothing can give way
NECK_PARTS = ["C7", "R1", "U1"]
NECK_MM = 1.1                                        # an area's neck this high is too narrow by a track beside C7
HALVES = [(106.5, 100.5), (159.5, 100.5), (159.5, 139.5), (106.5, 139.5)]      # the box round the two halves
BLOCKS = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_blocks.kicad_pcb"  # U1 stands at (125, 118), C1 beside it

_ENV_BEFORE = {}


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [SWITCH, PLACE_SWITCH, prove_module.SWITCH, ROUTER_SWITCH,
                                                                  nudge_module.SWITCH]))
    improve.reload()


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]
    improve.reload()


def switches_with(name: str, on: bool, folder: Path):
    """THE PROCESS'S SWITCHES WITH `name` ON OR OFF, whatever the tree keeps and whatever the caller tries - for a scene
    that is about one switch and has to say on which side of it it stands. The improvements file is read as it is
    and written into `folder` without `name` among its `kept`; PCBX_TRY names the switch, or does not.
    -> a function that puts everything back."""
    import yaml

    before = {key: os.environ.get(key) for key in (improve.ENV_TRY, improve.ENV_FILE)}
    source = Path(before[improve.ENV_FILE]) if before[improve.ENV_FILE] else improve.FILE
    raw = (yaml.safe_load(source.read_text(encoding="utf-8")) if source.is_file() else None) or {}
    raw["kept"] = [entry for entry in raw.get("kept") or [] if str(entry) != name]
    scratch = Path(folder) / f"improvements_{'with' if on else 'without'}_{name}.yaml"
    scratch.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    tried = [entry for entry in improve.trying() if entry != name] + ([name] if on else [])
    os.environ[improve.ENV_FILE] = str(scratch)
    os.environ[improve.ENV_TRY] = ",".join(tried)
    improve.reload()

    def back() -> None:
        for key, value in before.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        improve.reload()

    return back


def placed_and_proven(folder: Path, **options):
    """The converter's block of the fixture, placed in its box and proven, in a working copy under `folder`.
    -> (project, area, the Placement, the Proof, the poses of every part after the placement)"""
    project = Project.open(FIXTURE).copy_to(folder / "work")
    (folder / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
    ready = place_module.prepare(project)
    index = Index(ready.project, classes=ready.classes)
    one = Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], BUCK_PARTS, selection={"refs": BUCK_PARTS})
    placed = place_module.place(ready.project, one, index=index, classes=ready.classes, rules=ready.rules, layer_plan=ready.layer_plan)
    poses = {key: part.pose for key, part in placed.model.parts.items()}
    proof = prove_module.prove(ready.project, one, work_dir=folder / "work" / kicad.RUN_FOLDER_NAME / "prove", index=index,
                               classes=ready.classes, rules=ready.rules, layer_plan=ready.layer_plan, **options)
    return ready.project, one, placed, proof, poses


def neck_area(height: float = NECK_MM) -> Area:
    """Two halves joined by a neck `height` mm high round the capacitor C7 (it stands at 125, 120), on the front."""
    upper, lower = round(120.0 - height / 2.0, 4), round(120.0 + height / 2.0, 4)
    ring = [(106.5, 100.5), (120.0, 100.5), (120.0, upper), (130.0, upper), (130.0, 100.5), (159.5, 100.5),
            (159.5, 139.5), (130.0, 139.5), (130.0, lower), (120.0, lower), (120.0, 139.5), (106.5, 139.5)]
    return Area("neck", ring, ["F.Cu"], NECK_PARTS, selection={"refs": NECK_PARTS})


def proven_where_it_stands(fixture: Path, folder: Path, one: Area, **options):
    """An area of a fixture whose parts stand where the fixture has them, proven in a working copy under `folder`.
    -> (project, the Proof, where every part of the board stood before)"""
    project = Project.open(fixture).copy_to(folder / "work")
    (folder / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
    ready = place_module.prepare(project)
    index = Index(ready.project, classes=ready.classes)
    poses = {fp.ref: (round(fp.x, 4), round(fp.y, 4), fp.side) for fp in ready.project.board().footprints}
    proof = prove_module.prove(ready.project, one, work_dir=folder / "work" / kicad.RUN_FOLDER_NAME / "prove", index=index,
                               classes=ready.classes, rules=ready.rules, layer_plan=ready.layer_plan, **options)
    return ready.project, proof, poses


def stands_as_before(test, board, poses, moved=()):
    """Every part of the board but `moved` stands where it stood."""
    after = {fp.ref: (round(fp.x, 4), round(fp.y, 4), fp.side) for fp in board.footprints}
    for key, pose in poses.items():
        if key not in moved:
            test.assertEqual(after[key], pose, key)


def corners(ring):
    return [[float(x), float(y)] for x, y in ring]


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
class TestAPlacedBlockIsProven(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.project, cls.area, cls.placed, cls.proof, cls.poses = placed_and_proven(cls.home / "one")
        cls.data = cls.proof.as_dict()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_the_area_is_proven(self):
        proof, data = self.proof, self.data
        self.assertEqual(self.placed.state, "placed")
        self.assertEqual((proof.state, data["state"], data["failing"]), ("proven", "proven", []))
        self.assertEqual(data["open"], 0)
        self.assertEqual(data["nets"]["internal"], ["/5V", "/SW"])
        self.assertEqual(data["nets"]["outgoing"], ["GND", "VIN"])
        self.assertEqual(data["nets"]["on_a_plane"], [])
        self.assertEqual([entry["round"] for entry in data["rounds"] if entry["stands"]], [1])
        self.assertEqual((data["nudges"], data["moved_parts"]), ([], []))

    def test_every_net_that_leaves_ends_on_its_pin_on_the_edge(self):
        ring = LineString(list(self.area.shape().exterior.coords))
        pins = self.data["pins"]
        self.assertEqual(sorted(pin["net"] for pin in pins), ["GND", "VIN"])
        board = self.proof.board
        for pin in pins:
            self.assertTrue(pin["ok"], pin)
            self.assertLessEqual(ring.distance(Point(pin["at"])), 1e-4, pin["net"])               # ON the edge
            ends = [point for track in board.tracks if track.net == pin["net"] and track.layer == pin["layer"]
                    for point in (track.start, track.end)]
            nearest = min(Point(point).distance(Point(pin["at"])) for point in ends)
            self.assertLessEqual(nearest, 1e-3, pin["net"])                                       # a track of the net ends there
        self.assertEqual(self.data["exits"], [{"net": pin["net"], "pin": pin["at"], "layer": pin["layer"], "ok": True} for pin in pins])

    def test_no_copper_of_the_proof_lies_outside_the_area_and_no_part_moved(self):
        shape = self.area.shape()
        board = self.proof.board
        self.assertTrue(board.tracks)
        for track in board.tracks:
            line = LineString([track.start, track.end])
            self.assertTrue(shape.buffer(TOL).covers(line), (track.net, track.start, track.end))  # the centre line, to the edge
        for via in board.vias:
            self.assertTrue(shape.covers(Point(via.x, via.y).buffer(via.size / 2.0)), (via.net, via.x, via.y))
        after = {fp.ref: (round(fp.x, 4), round(fp.y, 4), fp.side) for fp in board.footprints}
        for key, pose in self.poses.items():
            self.assertEqual(after[key], (round(pose[0], 4), round(pose[1], 4), pose[3]), key)

    def test_the_proof_is_json_without_a_clock_and_the_same_again(self):
        text = json.dumps(self.data)
        self.assertNotIn("seconds", text)
        self.assertEqual(sorted(self.proof.timing()), ["rounds", "seconds"])
        _project, _area, _placed, again, _poses = placed_and_proven(self.home / "again")
        self.assertEqual(json.dumps(again.as_dict()), text)

    def test_kicad_names_no_new_error_and_counts_the_connections(self):
        out = self.home / "judged"
        out.mkdir()
        (out / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
        kicad.copy_project_context(self.project.dir, out, self.project.name)
        before = self.placed.save(out / "placed" / f"{self.project.name}.kicad_pcb")
        kicad.copy_project_context(self.project.dir, out / "placed", self.project.name)
        after = self.proof.save(out / f"{self.project.name}.kicad_pcb")
        asked = drc_compare(out, "proof", before, after)
        self.assertEqual((asked["ok"], asked["added"]), (True, {}))
        self.assertEqual(asked["errors"][1], 0)
        # inside the area: /5V joins three pads, /SW two, GND three, VIN two - six connections KiCad counted open
        self.assertEqual(asked["unconnected"][0] - asked["unconnected"][1], 6)
        self.assertTrue(Board.load(after).tracks)


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
@unittest.skipIf(QUICK, "PCBX_QUICK: the flight controller's power corner takes minutes")
class TestTheFlightControllersPowerCorner(unittest.TestCase):
    """H743, the unplaced benchmark input: the 43 movable parts of the six blocks of its power corner, placed in the box
    the designer placed them in and proven - eight layers, a ground plane, rails that get their region later, two
    connectors, a test point and a keep-out standing at the box's edge."""

    BLOCKS = ["U302_buck", "U301_buck", "Q302_switch", "U305_ldo", "U303_driver", "U304_driver"]
    BOX = [(132.304, 92.1375), (161.515, 92.1375), (161.515, 121.5), (132.304, 121.5)]

    def test_the_corner_is_placed_and_proven_and_kicad_agrees(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            home = Path(folder)
            (home / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
            ready = place_module.prepare(Project.open(H743_PLACE).copy_to(home / "work"))
            index = Index(ready.project, classes=ready.classes)
            picked = index.resolve(blocks=self.BLOCKS)
            movable = [key for key in picked.parts if key not in picked.fixed]     # the blocks' test points keep their place
            self.assertEqual(len(movable), 43)
            one = Area("power", self.BOX, ["F.Cu", "B.Cu"], movable, selection={"refs": movable})
            placed = place_module.place(ready.project, one, index=index, classes=ready.classes, rules=ready.rules,
                                        layer_plan=ready.layer_plan)
            self.assertEqual((placed.state, len(placed.placed)), ("placed", 43), placed.as_dict()["unplaced"])
            proof = prove_module.prove(ready.project, one, work_dir=home / "work" / kicad.RUN_FOLDER_NAME / "prove", index=index,
                                       classes=ready.classes, rules=ready.rules, layer_plan=ready.layer_plan)
            data = proof.as_dict()
            # everything the proof LAYS is routed; the area is not `proven`: pads of its plane and region nets have no
            # via yet (D-035 - the placed board has no fan-out), and `waits` names them
            self.assertEqual((data["open"], data["failing"]), (0, []), data["failing"])
            self.assertTrue(data["pins"])
            self.assertTrue(all(pin["ok"] for pin in data["pins"]), data["pins"])
            self.assertIn("/GND", data["nets"]["on_a_plane"])
            # a rail that gets its region later has no pin: the router lays no track for it (its pads leave by a via)
            waiting = {entry["net"] for entry in data["skipped"]}
            self.assertTrue(waiting)
            self.assertFalse(waiting & {pin["net"] for pin in data["pins"]})
            self.assertTrue(waiting <= set(data["nets"]["on_a_plane"]))
            self.assertEqual(data["state"], "waits_for_vias")
            without_a_via = {entry["net"]: entry for entry in data["waits"]}
            self.assertTrue(set(without_a_via) <= set(data["nets"]["on_a_plane"]))
            self.assertTrue(waiting & set(without_a_via))           # a region that is not there holds no pad
            board, own = proof.board, set(movable)
            smd = {pad.name for fp in board.footprints if fp.ref in own for pad in fp.pads if not pad.plated}
            for net, entry in without_a_via.items():
                self.assertTrue(entry["pads"] and entry["why"], net)
                self.assertLessEqual(len(entry["pads"]), entry["of"], net)
                self.assertTrue(set(entry["pads"]) <= smd, net)     # a plated through-hole pad never waits
            # KiCad's own word: no error the placed board does not have, and connections closed
            out = home / "judged"
            out.mkdir()
            (out / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
            kicad.copy_project_context(ready.project.dir, out, ready.project.name)
            kicad.copy_project_context(ready.project.dir, out / "placed", ready.project.name)
            before = placed.save(out / "placed" / f"{ready.project.name}.kicad_pcb")
            after = proof.save(out / f"{ready.project.name}.kicad_pcb")
            asked = drc_compare(out, "proof", before, after)
            self.assertEqual((asked["ok"], asked["added"]), (True, {}))
            self.assertLess(asked["unconnected"][1], asked["unconnected"][0])


class TestWhatStandsAtTheEdge(unittest.TestCase):
    """place_blocks: the controller U1 is the area's one part; its capacitor C1 stands 0.24 mm beyond the area's right
    edge, the converter U2 and the connector J1 farther off. No router is asked: the edge alone."""

    BOX = [(118, 110), (128.7, 110), (128.7, 126), (118, 126)]

    @classmethod
    def setUpClass(cls):
        cls.board = Project.open(BLOCKS).board()
        cls.area = Area("u1", cls.BOX, ["F.Cu", "B.Cu"], ["U1"])
        cls.classes = json.loads(BLOCKS.with_suffix(".classes.json").read_text(encoding="utf-8"))
        cls.plan = {"layers": [{"name": "F.Cu", "role": "signal"}, {"name": "B.Cu", "role": "gnd_plane"}]}

    def rules(self, wide=()):
        wide = dict(wide)
        return {"nets": {net: {"width_mm": {layer: wide.get(net, 0.2) for layer in self.board.copper_layers},
                               "clearance_mm": 0.2, "layers_allowed": list(self.board.copper_layers)}
                         for net in self.board.net_pads() if net}}

    def test_the_pads_of_the_other_parts_are_handed_over_as_they_stand(self):
        standing = prove_module._standing_at_the_edge(self.board, self.area)
        self.assertEqual(sorted(standing), ["F.Cu"])                    # the fixture has nothing on the back
        others = [pad for fp in self.board.footprints if fp.ref != "U1" for pad in fp.pads]
        self.assertEqual(len(standing["F.Cu"]), len(others))            # every pad of every other part, none of U1's
        self.assertAlmostEqual(sum(shape.area for shape in standing["F.Cu"]), sum(pad.polygon().area for pad in others), places=6)
        capacitor = next(pad for pad in self.board.fp("C1").pads if pad.name == "C1.1")
        self.assertTrue(any(shape.equals(capacitor.polygon()) for shape in standing["F.Cu"]))      # as it stands: not grown

    def test_the_exits_keep_their_own_width_off_it_whatever_a_plane_net_is_wide(self):
        standing = prove_module._standing_at_the_edge(self.board, self.area)
        found = pins_module.exits_of(self.board, self.area, self.rules(), self.classes, self.plan, standing=standing)
        self.assertEqual(found["nets"]["GND"]["kind"], "plane")
        self.assertTrue(found["pins"])
        self.assertEqual(found["unserved"], [])
        capacitor = next(pad for pad in self.board.fp("C1").pads if pad.name == "C1.1").polygon()
        for pin in found["pins"]:                                       # half a track of 0.2 mm and its clearance of 0.2 mm
            self.assertGreaterEqual(Point(pin["at"]).distance(capacitor), 0.3 - 1e-4, pin["net"])
        free = pins_module.exits_of(self.board, self.area, self.rules(), self.classes, self.plan)
        self.assertLess(found["budget"]["F.Cu"]["usable_mm"], free["budget"]["F.Cu"]["usable_mm"])     # the pad closed a stretch
        # esc_rev1, 2026-12-07: the ground is 83.73 mm wide in rules.json and lives on a plane - it has no exit, and
        # it says nothing about how far the others' exits keep off a pad (every stretch of the edge was shut by it)
        wide = pins_module.exits_of(self.board, self.area, self.rules({"GND": 83.73}), self.classes, self.plan, standing=standing)
        self.assertEqual(json.dumps(wide["pins"]), json.dumps(found["pins"]))
        self.assertEqual((wide["unserved"], wide["budget"]), ([], found["budget"]))


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
class TestANudgeDecidesTheProof(unittest.TestCase):
    """nudge_proof: the one connection of /SENSE has to pass the board's neck beside the capacitor C7 - 0.48 mm are
    free where its track and clearances need 0.60. The proof moves C7 by what is missing and routes again."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.given = Area("neck", HALVES, ["F.Cu"], NECK_PARTS, selection={"refs": NECK_PARTS})
        cls.project, cls.proof, cls.poses = proven_where_it_stands(NUDGE_PROOF, cls.home / "one", cls.given)
        cls.data = cls.proof.as_dict()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_one_nudge_and_the_area_is_proven(self):
        data = self.data
        self.assertEqual((data["state"], data["open"], data["failing"]), ("proven", 0, []))
        self.assertEqual([(entry["grow"], entry["round"], entry["stands"], entry["open"]) for entry in data["rounds"]],
                         [(0, 1, False, 1), (0, 2, True, 0)])
        self.assertEqual(len(data["nudges"]), 1)
        nudge = data["nudges"][0]
        self.assertEqual((nudge["net"], nudge["round"], nudge["layer"]), ("/SENSE", 1, "F.Cu"))
        self.assertIn("part:C7", nudge["between"])
        self.assertGreaterEqual(nudge["gained_mm"], round(nudge["needed_mm"] - nudge["room_before_mm"], 4))
        self.assertEqual(data["moved_parts"], ["C7"])
        self.assertEqual([(move["what"], move["id"], move["how"]) for move in nudge["moves"]], [("part", "C7", "moved")])
        # the area did not grow: its ground is the given one, and the result says so in the same words as ever
        self.assertEqual((data["growth"]["stands"], data["growth"]["steps"]), (False, []))
        self.assertEqual(data["polygon"], corners(self.given.polygon))

    def test_the_part_stands_where_the_nudge_put_it_and_nothing_else_moved(self):
        move = self.data["nudges"][0]["moves"][0]
        board = self.proof.board
        placed = next(fp for fp in board.footprints if fp.ref == "C7")
        self.assertEqual((round(placed.x, 4), round(placed.y, 4)), (move["to"][0], move["to"][1]))
        self.assertNotEqual((move["from"][0], move["from"][1]), (move["to"][0], move["to"][1]))
        self.assertTrue(self.given.shape().covers(Point(placed.x, placed.y)))
        stands_as_before(self, board, self.poses, moved=("C7",))

    def test_kicad_names_no_new_error_and_counts_the_connections(self):
        out = self.home / "judged"
        out.mkdir()
        (out / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
        kicad.copy_project_context(self.project.dir, out, self.project.name)
        after = self.proof.save(out / f"{self.project.name}.kicad_pcb")
        asked = drc_compare(out, "proof", self.project.pcb_path, after)
        self.assertEqual((asked["ok"], asked["added"]), (True, {}))
        self.assertEqual(asked["unconnected"][0] - asked["unconnected"][1], 2)       # /SENSE and +3V3


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
class TestAnAreaTooSmallByATrackGrows(unittest.TestCase):
    """area_neck: the neck is the AREA's own shape, 1.1 mm high round C7 - the track of /SENSE does not pass between
    the capacitor and the area's edge, and the capacitor cannot give way without leaving its area. The area grows
    at that side by what the cut lacks."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.given = neck_area()
        cls.project, cls.proof, cls.poses = proven_where_it_stands(AREA_NECK, cls.home / "one", cls.given)
        cls.data = cls.proof.as_dict()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_it_is_proven_on_grown_ground_and_says_which_side_moved(self):
        data, growth = self.data, self.data["growth"]
        self.assertEqual((data["state"], data["open"], data["failing"]), ("proven", 0, []))
        self.assertTrue(growth["stands"])
        self.assertEqual(len(growth["steps"]), 1)
        step = growth["steps"][0]
        self.assertEqual((step["step"], step["kept"], step["failing_before"], step["failing_after"], step["around_mm"]),
                         (1, True, 1, 0, 0.0))
        self.assertEqual(len(step["sides"]), 1)
        side = step["sides"][0]
        self.assertEqual((side["side"], side["for"]), ([[120.0, 119.45], [130.0, 119.45]], ["/SENSE"]))   # the neck's upper side
        by = side["by_mm"]
        self.assertGreater(by, 0.0)
        self.assertLessEqual(by, 0.6 + 0.05)                 # never more than the connection needs, and one cell
        self.assertIn(f"out by {by:g} mm", step["said"])
        self.assertIn(f"out by {by:g} mm", growth["said"])
        # the given polygon to the digit, and the grown one: the same ring with that side moved out
        self.assertEqual(growth["given"], corners(self.given.polygon))
        moved = [[x, round(y - by, 6)] if [x, y] in ([120.0, 119.45], [130.0, 119.45]) else [x, y] for x, y in growth["given"]]
        self.assertEqual(growth["polygon"], moved)
        self.assertEqual(data["polygon"], growth["polygon"])
        self.assertEqual(growth["added_mm2"], round(10.0 * by, 3))
        self.assertAlmostEqual(step["area_mm2"][1] - step["area_mm2"][0], growth["added_mm2"], places=3)
        # the proof holds for the grown area; the area that was handed in is as it was
        self.assertEqual(corners(self.proof.area.polygon), growth["polygon"])
        self.assertIs(self.proof.given, self.given)
        self.assertEqual(corners(self.given.polygon), growth["given"])
        self.assertTrue(any("grown ground" in note for note in data["notes"]), data["notes"])
        self.assertEqual([(entry["grow"], entry["round"], entry["stands"], entry["open"]) for entry in data["rounds"]],
                         [(0, 1, False, 1), (1, 1, True, 0)])

    def test_it_grew_over_free_ground_only(self):
        grown, given = Polygon(self.data["polygon"]), self.given.shape()
        self.assertTrue(grown.covers(given))                                         # the given polygon whole
        added = grown.difference(given)
        board = self.project.board()
        self.assertTrue(board.outline.covers(added))                                 # on the board
        for fp in board.footprints:                                                  # no part stands on it
            for pad in fp.pads:
                self.assertFalse(pad.polygon().intersects(added), (fp.ref, pad.number))
            self.assertFalse(added.buffer(TOL).covers(Point(fp.x, fp.y)), fp.ref)

    def test_the_copper_lies_in_the_grown_area_and_no_part_moved(self):
        grown, given = Polygon(self.data["polygon"]), self.given.shape()
        board = self.proof.board
        tracks = [track for track in board.tracks if track.net == "/SENSE"]
        self.assertTrue(tracks)
        for track in board.tracks:
            copper = LineString([track.start, track.end]).buffer(track.width / 2.0)
            self.assertTrue(grown.buffer(TOL).covers(copper), (track.net, track.start, track.end))
        # ... and it needed the new ground: copper of /SENSE lies where the given polygon was not
        self.assertTrue(any(not given.buffer(TOL).covers(LineString([track.start, track.end]).buffer(track.width / 2.0))
                            for track in tracks))
        self.assertEqual((self.data["nudges"], self.data["moved_parts"]), ([], []))
        stands_as_before(self, board, self.poses)

    def test_kicad_names_no_new_error_and_counts_the_connections(self):
        out = self.home / "judged"
        out.mkdir()
        (out / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
        kicad.copy_project_context(self.project.dir, out, self.project.name)
        after = self.proof.save(out / f"{self.project.name}.kicad_pcb")
        asked = drc_compare(out, "proof", self.project.pcb_path, after)
        self.assertEqual((asked["ok"], asked["added"]), (True, {}))
        self.assertEqual(asked["unconnected"][0] - asked["unconnected"][1], 2)       # /SENSE and +3V3

    @unittest.skipIf(QUICK, "PCBX_QUICK: the same proof a second time")
    def test_the_same_call_gives_the_same_growth(self):
        _project, again, _poses = proven_where_it_stands(AREA_NECK, self.home / "again", neck_area())
        self.assertEqual(json.dumps(again.as_dict()), json.dumps(self.data))


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
class TestWhereAnAreaIsNotAccepted(unittest.TestCase):
    """Not proven means: the state says so, every failing connection is named with its reason, its cut and what was
    tried for it, the polygon is the given one and no part has moved."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def named(self, data, given, nets):
        """What every not-proven result holds."""
        self.assertEqual(data["state"], "not_proven")
        self.assertGreater(data["open"], 0)
        self.assertEqual(sorted({entry["net"] for entry in data["failing"]} & set(nets)), sorted(nets))
        for entry in data["failing"]:
            self.assertTrue(entry["reason"], entry)
            self.assertTrue(entry["said"], entry)
            self.assertEqual(sorted(entry["cut"]), ["at", "between", "layer", "needed_mm", "room_mm"])
            self.assertTrue(entry["tried"], entry)                                   # what was tried for it, in words
        growth = data["growth"]
        self.assertFalse(growth["stands"])
        self.assertFalse(any(step["kept"] for step in growth["steps"]))
        self.assertEqual((growth["given"], growth["polygon"], growth["added_mm2"]), (corners(given.polygon), corners(given.polygon), 0.0))
        self.assertEqual(data["polygon"], corners(given.polygon))

    def test_with_growing_switched_off_the_small_area_is_not_proven(self):
        given = neck_area()
        _project, proof, poses = proven_where_it_stands(AREA_NECK, self.home / "off", given, grow=False)
        data = proof.as_dict()
        self.named(data, given, ["/SENSE"])
        self.assertEqual(len(data["failing"]), 1)
        entry = data["failing"][0]
        self.assertEqual(entry["ends"], ["R1.1", "U1.7"])
        self.assertLess(entry["cut"]["room_mm"], entry["cut"]["needed_mm"])
        self.assertEqual(entry["cut"]["layer"], "F.Cu")
        self.assertLess(Point(entry["cut"]["at"]).distance(Point(125.0, 119.45)), 1.5)   # beside C7, at the neck's edge
        self.assertEqual(data["growth"]["steps"], [])
        self.assertIn("switched off", data["growth"]["said"])
        self.assertEqual(entry["tried"][-1], data["growth"]["said"])
        self.assertEqual(data["moved_parts"], [])
        stands_as_before(self, proof.board, poses)

    def test_a_grown_ground_that_is_no_polygon_of_an_area_does_not_end_the_proof(self):
        # the CHECKER's measure on the H743's memory block (2026-12-07): the proof ended as an INPUT error on a polygon
        # of its own making ('the polygon crosses itself or a hole leaves it'). Here every grown polygon is refused
        # as that one was: the area stays on the ground it was given, the proof ends NOT PROVEN with everything open
        # named, and says why it did not grow
        from unittest import mock

        from pcbx.area import grow as grow_module
        given = neck_area()
        refused = AreaError("area neck: the polygon crosses itself or a hole leaves it")
        with mock.patch.object(grow_module, "area_on", side_effect=refused):
            _project, proof, poses = proven_where_it_stands(AREA_NECK, self.home / "no_polygon", given)
        data = proof.as_dict()
        self.named(data, given, ["/SENSE"])
        self.assertTrue(data["growth"]["steps"])
        for step in data["growth"]["steps"]:
            self.assertEqual((step["kept"], step["area_mm2"], step["added_mm2"], step["failing_after"]), (False, None, 0.0, None))
            self.assertIn("no polygon an area can have", step["said"])
            self.assertIn("crosses itself", step["said"])
        self.assertIn("no polygon an area can have", data["growth"]["said"])
        self.assertEqual(data["moved_parts"], [])
        stands_as_before(self, proof.board, poses)

    def test_with_other_areas_along_the_neck_there_is_no_ground_to_grow_on(self):
        given = neck_area()
        upper, lower = 120.0 - NECK_MM / 2.0, 120.0 + NECK_MM / 2.0
        neighbours = [box(120.0, upper - 5.0, 130.0, upper), [(120.0, lower), (130.0, lower), (130.0, lower + 5.0), (120.0, lower + 5.0)]]
        _project, proof, poses = proven_where_it_stands(AREA_NECK, self.home / "fenced", given, keep_off=neighbours)
        data = proof.as_dict()
        self.named(data, given, ["/SENSE"])
        steps = data["growth"]["steps"]
        self.assertEqual(len(steps), 2)
        # the side of the cut: asked for, and no ground there
        self.assertEqual(([side["side"] for side in steps[0]["sides"]], steps[0]["area_mm2"], steps[0]["failing_after"]),
                         ([[[120.0, 119.45], [130.0, 119.45]]], None, None))
        self.assertTrue(steps[0]["said"].startswith("not grown"), steps[0]["said"])
        # then every side, once: ground is gained elsewhere, the neck stays as narrow - taken back
        self.assertEqual((steps[1]["sides"], steps[1]["failing_before"], steps[1]["failing_after"]), ([], 1, 1))
        self.assertGreater(steps[1]["around_mm"], 0.0)
        self.assertGreater(steps[1]["added_mm2"], 0.0)
        self.assertIn("taken back", steps[1]["said"])
        self.assertEqual(data["failing"][0]["tried"][-2:], [steps[0]["said"], steps[1]["said"]])
        self.assertEqual(data["moved_parts"], [])
        stands_as_before(self, proof.board, poses)

    @unittest.skipIf(QUICK, "PCBX_QUICK: the narrow board is routed three times")
    def test_an_area_made_too_small_on_purpose_is_not_accepted(self):
        # the BOARD's neck is 1.9 mm high: beside the capacitors of the neck no track passes, no part can give way
        # (the board edge), and no ground is gained by growing (the board ends there)
        parts = ["C6", "C7", "R1", "U1"]
        given = Area("neck", HALVES, ["F.Cu", "B.Cu"], parts, selection={"refs": parts})
        _project, proof, poses = proven_where_it_stands(NARROW, self.home / "narrow", given)
        data = proof.as_dict()
        self.named(data, given, ["/SENSE"])
        self.assertTrue(data["growth"]["steps"])                                     # growing WAS tried
        for entry in data["failing"]:
            self.assertTrue(any("grown" in said for said in entry["tried"]), entry["tried"])
        self.assertEqual((data["nudges"], data["moved_parts"]), ([], []))
        stands_as_before(self, proof.board, poses)


class _SaysWhatHangsOnAPad:
    """A board that says itself what hangs on a pad: the pads and nets of a real board, `joined` per pad name."""

    def __init__(self, board, joined):
        self.footprints, self._board, self._joined = board.footprints, board, joined

    def net_pads(self):
        return self._board.net_pads()

    def connected_items(self, pad):
        return [pad] + list(self._joined.get(pad.name, []))


class _Zone:
    """A zone that says its filled pieces: {layer: [ring, ...]}."""

    def __init__(self, fills):
        self._fills = fills

    def fill_rings(self, layer):
        return self._fills.get(layer, [])


BEYOND = [(100.0, 100.0), (170.0, 100.0), (170.0, 150.0), (100.0, 150.0)]      # a pour that runs on beyond the area
INSIDE = [(108.0, 104.0), (116.0, 104.0), (116.0, 112.0), (108.0, 112.0)]      # an island of it, wholly in the area


class TestWhatWaitsForAVia(unittest.TestCase):
    """D-035, the reading itself (pcbx.area.prove._waits_for_a_via) on the board of nudge_proof: the two pads of U1 on
    +3V3, taken as a net that lives on a plane."""

    def setUp(self):
        self.board = Board.load(NUDGE_PROOF)
        self.area = Area("neck", HALVES, ["F.Cu"], NECK_PARTS, selection={"refs": NECK_PARTS})
        self.pads = {pad.name: pad for fp in self.board.footprints for pad in fp.pads}

    def waits(self, board=None, nets=("+3V3",), why=None, home=None):
        return prove_module._waits_for_a_via(board or self.board, self.area, list(nets), why or {}, home)

    def test_a_pad_without_a_via_waits_and_is_named(self):
        self.assertEqual(self.waits(), [{"net": "+3V3", "pads": ["U1.1", "U1.8"], "of": 2, "why": prove_module.ON_A_PLANE}])
        said = "it lives on a plane of B.Cu, which is not on the board yet: its pads leave by a via"
        self.assertEqual(self.waits(why={"+3V3": said})[0]["why"], said)
        self.assertEqual(self.waits(nets=()), [])
        # a pad of a part that is not the area's is not the area's to wait for
        self.assertEqual(prove_module._waits_for_a_via(self.board, Area("r", HALVES, ["F.Cu"], ["R1"]), ["+3V3"], {}), [])

    def test_a_via_in_the_pad_or_at_the_end_of_its_track_is_its_way(self):
        first, second = self.pads["U1.1"], self.pads["U1.8"]
        self.board.add_via("+3V3", first.pos, 0.6, 0.3)
        self.assertEqual([(entry["pads"], entry["of"]) for entry in self.waits()], [(["U1.8"], 2)])
        x, y = second.pos
        self.board.add_track("+3V3", "F.Cu", (x, y), (x - 2.0, y), 0.25)       # a stub alone is no way
        self.assertEqual([entry["pads"] for entry in self.waits()], [["U1.8"]])
        self.board.add_via("+3V3", (x - 2.0, y), 0.6, 0.3)                      # its via stands at the stub's end
        self.assertEqual(self.waits(), [])
        # a via of ANOTHER net in the pad is no way
        other = Board.load(NUDGE_PROOF)
        pad = next(pad for fp in other.footprints for pad in fp.pads if pad.name == "U1.1")
        other.add_via("/SENSE", pad.pos, 0.6, 0.3)
        self.assertEqual([entry["pads"] for entry in self.waits(other)], [["U1.1", "U1.8"]])

    def test_the_fill_of_its_plane_or_a_plated_pad_on_its_copper_is_its_way(self):
        fill = (_Zone({"F.Cu": [BEYOND]}), "F.Cu", 0)                           # a filled piece of a zone, as the board names it
        front = {"+3V3": {"F.Cu"}}                                              # the plan: the rail's region lies on the front
        touched = _SaysWhatHangsOnAPad(self.board, {"U1.1": [fill]})
        self.assertEqual([entry["pads"] for entry in self.waits(touched, home=front)], [["U1.8"]])
        # A-107 (the CHECKER's ruling of 2026-12-09): the reading is taken INSIDE THE AREA - a plated pad is a pad's way
        # where it stands on that pad's copper in the area (pcbx/tests/test_area_waits_inside.py has the boards); one
        # that the board names from elsewhere - here a pad of another board, far from the area - is none
        plated = next((pad for fp in Board.load(FIXTURE).footprints for pad in fp.pads if pad.plated), None)
        if plated is not None:
            joined = _SaysWhatHangsOnAPad(self.board, {"U1.1": [plated], "U1.8": [fill]})
            self.assertEqual([entry["pads"] for entry in self.waits(joined, home=front)], [["U1.1"]])
        # one piece of copper: one answer for all its pads
        both = _SaysWhatHangsOnAPad(self.board, {"U1.1": [self.pads["U1.8"], fill]})
        self.assertEqual(self.waits(both, home=front), [])

    def test_a_pour_island_on_another_layer_is_no_way_unless_it_holds_a_via(self):
        # the CHECKER's measure on esc_rev1 (2026-12-07): ground pads of an area on outer pour islands with no via and
        # no plated pad, the ground planes two layers below - they wait
        island = (_Zone({"F.Cu": [BEYOND]}), "F.Cu", 0)
        below = {"+3V3": {"In2.Cu"}}                                            # the rail's region lies on an inner layer
        on_an_island = _SaysWhatHangsOnAPad(self.board, {"U1.1": [island, self.pads["U1.8"]]})
        self.assertEqual([(entry["pads"], entry["of"]) for entry in self.waits(on_an_island, home=below)], [(["U1.1", "U1.8"], 2)])
        self.assertEqual([entry["pads"] for entry in self.waits(on_an_island)], [["U1.1", "U1.8"]])       # no plan: no fill counts
        via = self.board.add_via("+3V3", (112.0, 112.0), 0.6, 0.3)             # ... until the island holds a via
        with_a_via = _SaysWhatHangsOnAPad(self.board, {"U1.1": [island, self.pads["U1.8"], via]})
        self.assertEqual(self.waits(with_a_via, home=below), [])

    def test_an_island_of_the_nets_own_pour_inside_the_area_is_no_way_either(self):
        # measured on pw_foc_drive (two layers, its pours are the rails' regions): pads of +BATT of an area on islands
        # of that pour - joined to each other and to nothing else; the board-level job found no way to them
        front = {"+3V3": {"F.Cu"}}
        inside = (_Zone({"F.Cu": [INSIDE, BEYOND]}), "F.Cu", 0)
        on_an_island = _SaysWhatHangsOnAPad(self.board, {"U1.1": [inside, self.pads["U1.8"]]})
        self.assertEqual([entry["pads"] for entry in self.waits(on_an_island, home=front)], [["U1.1", "U1.8"]])
        beyond = (inside[0], "F.Cu", 1)                                         # the piece of the same pour that leaves the area
        on_the_pour = _SaysWhatHangsOnAPad(self.board, {"U1.1": [beyond, self.pads["U1.8"]]})
        self.assertEqual(self.waits(on_the_pour, home=front), [])
        gone = (inside[0], "F.Cu", 7)                                           # a piece the zone does not have: no way
        self.assertEqual([entry["pads"] for entry in self.waits(_SaysWhatHangsOnAPad(self.board, {"U1.1": [gone]}), home=front)],
                         [["U1.1", "U1.8"]])

    def test_the_layers_the_plan_gives_a_net(self):
        plan = {"reference_layers": ["In1.Cu"], "power_layer": "In2.Cu",
                "layers": [{"name": "F.Cu", "role": "signal"}, {"name": "In1.Cu", "role": "gnd_plane"},
                           {"name": "In2.Cu", "role": "power_regions", "supply_zones": ["+5V"]},
                           {"name": "B.Cu", "role": "mixed", "supply_zones": ["+3V3"], "supply_planes": ["VBUS"]}]}
        classes = {"ground_nets": ["GND"], "supply_nets": ["+5V", "+3V3", "+12V"],
                   "nets": {"AGND": {"class": "gnd"}, "+12V": {"class": "power_rail"}, "/SIG": {"class": "slow_digital"}}}
        home = prove_module._home_layers(plan, classes)
        self.assertEqual(home["GND"], {"In1.Cu"})
        self.assertEqual(home["AGND"], {"In1.Cu"})
        self.assertEqual(home["+5V"], {"In2.Cu"})
        self.assertEqual(home["+3V3"], {"B.Cu", "In2.Cu"})                      # named on the back, and a rail of the power layer
        self.assertEqual(home["VBUS"], {"B.Cu"})
        self.assertEqual(home["+12V"], {"In2.Cu"})                              # a rail whose region is still to come
        self.assertNotIn("/SIG", home)
        self.assertEqual(prove_module._home_layers(None, None), {})


class _ARailOnAPlaneTheBoardDoesNotHave:
    """THE SCENE of D-035: nudge_proof, its rail +3V3 planned on a plane of B.Cu that the board does not have yet - the
    router lays no track for it, the two pads of U1 leave by a via. `FAN_OUT_FIRST` says on which side of
    V2-FANOUT-FIRST a class stands: the switch is pinned for the class, whatever the tree keeps and the caller tries."""

    FAN_OUT_FIRST = False

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.given = Area("neck", HALVES, ["F.Cu"], NECK_PARTS, selection={"refs": NECK_PARTS})
        cls.real_prepare = staticmethod(place_module.prepare)
        cls.switches_back = staticmethod(switches_with(prove_module.FANOUT_FIRST_SWITCH, cls.FAN_OUT_FIRST, cls.home))

    @classmethod
    def tearDownClass(cls):
        cls.switches_back()
        cls.folder.cleanup()

    @classmethod
    def planned(cls, project):
        """place.prepare, and the plan of the board with +3V3 on a plane of B.Cu."""
        ready = cls.real_prepare(project)
        for layer in ready.layer_plan["layers"]:
            if layer["name"] == "B.Cu":
                layer["supply_planes"] = ["+3V3"]
        return ready

    def proof_in(self, folder: Path, **options):
        """The area proven by the module's own call, in a working copy under `folder` -> the Proof."""
        project = Project.open(NUDGE_PROOF).copy_to(folder / "work")
        (folder / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
        ready = self.planned(project)
        index = Index(ready.project, classes=ready.classes)
        return prove_module.prove(ready.project, self.given, work_dir=folder / "work" / kicad.RUN_FOLDER_NAME / "prove",
                                  index=index, classes=ready.classes, rules=ready.rules, layer_plan=ready.layer_plan,
                                  **options)

    def command(self, out: Path):
        """`pcbx area prove --no-drc` on the scene, in this process -> (exit code, the ONE document, the area as the
        run folder's area file has it)."""
        import contextlib
        import io
        from unittest import mock

        from pcbx.area import cli as area_cli

        areas = self.home / "nudge_proof.pcbx_areas.json"
        AreaSet("nudge_proof", [self.given]).save(areas)
        printed = io.StringIO()
        with mock.patch.object(place_module, "prepare", self.planned), contextlib.redirect_stdout(printed):
            code = area_cli.main(["prove", str(NUDGE_PROOF.with_suffix(".kicad_pro")), "--id", "neck", "--areas", str(areas),
                                  "--out", str(out), "--no-drc"])
        document = json.loads(printed.getvalue())                                   # ONE document, and nothing else
        return code, document, AreaSet.load(out / "nudge_proof.pcbx_areas.json").area("neck")


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
class TestAnAreaThatWaitsForItsViasIsNotProven(_ARailOnAPlaneTheBoardDoesNotHave, unittest.TestCase):
    """D-035, THE FAN-OUT FIRST OFF: the two pads of U1 leave by a via - and have none. Everything the proof lays is
    routed; the area says WAITS FOR VIAS, never `proven`. (With V2-FANOUT-FIRST the same pads get their vias: the twin
    below.)"""

    FAN_OUT_FIRST = False

    def test_the_proof_names_the_pads_and_does_not_say_proven(self):
        proof = self.proof_in(self.home / "api")
        data = proof.as_dict()
        self.assertEqual((data["open"], data["failing"]), (0, []))                  # what it lays is routed ...
        self.assertEqual(data["nets"]["on_a_plane"], ["+3V3"])
        self.assertEqual([entry["net"] for entry in data["skipped"]], ["+3V3"])
        self.assertEqual(data["state"], "waits_for_vias")                           # ... and the area is not proven
        self.assertEqual([(entry["net"], entry["pads"], entry["of"]) for entry in data["waits"]], [("+3V3", ["U1.1", "U1.8"], 2)])
        self.assertIn("B.Cu", data["waits"][0]["why"])
        self.assertEqual(proof.state, "waits_for_vias")
        self.assertFalse(any(entry.get("tries") for entry in data["rounds"]))       # no try was made: the switch is off
        json.dumps(data)

    def test_the_command_ends_1_open_and_the_area_file_says_what_waits(self):
        code, document, kept = self.command(self.home / "command")
        result = document["result"]
        self.assertEqual((code, document["exit_code"], document["ok"]), (1, 1, False))
        self.assertEqual([(entry["code"], entry["nets"]) for entry in document["errors"]], [("open", ["+3V3"])])
        self.assertIn("WAITS FOR VIAS", document["errors"][0]["message"])
        self.assertEqual((result["state"], result["open"], result["failing"]), ("waits_for_vias", 0, []))
        self.assertEqual([(entry["net"], entry["pads"]) for entry in result["waits"]], [("+3V3", ["U1.1", "U1.8"])])
        self.assertEqual((kept.proof["state"], kept.proof["waits"]), ("waits_for_vias", result["waits"]))
        self.assertTrue(kept.locked)                    # what the proof laid stands: closed to the board-level job


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
@unittest.skipIf(_fanout_first is None, "pcbx.fanout.first.for_the_proof (task B-303) is not in this tree")
class TestTheFanOutFirstGivesThosePadsTheirVias(_ARailOnAPlaneTheBoardDoesNotHave, unittest.TestCase):
    """THE TWIN (task A-107), THE FAN-OUT FIRST ON: the same scene - and the fan-out first, made as one more try of a
    round that ends with waits, sets a via at each of the two pads INSIDE THE AREA. The try stands by the one count of
    every try (two pads waiting against none), and the area is PROVEN.
    WHAT `proven` SAYS HERE: every pad of the rail has its via in the area, and the via crosses the layer the plan
    gives the rail (B.Cu). It does not say that the plane is on the board - it is not: shaping it is F2's."""

    FAN_OUT_FIRST = True

    def stood(self, data: dict) -> list:
        """The record of the fan-out first in the round that stands."""
        standing = [entry for entry in data["rounds"] if entry["stands"]]
        self.assertEqual(len(standing), 1, data["rounds"])
        return [entry for entry in standing[0].get("tries") or [] if entry["name"] == prove_module.FANOUT_FIRST]

    def test_the_try_stands_and_the_area_is_proven(self):
        proof = self.proof_in(self.home / "api", ask_kicad=False)                  # (the rows alone decide: no KiCad here)
        data = proof.as_dict()
        self.assertEqual((data["state"], data["open"], data["failing"], data["waits"]), ("proven", 0, [], []))
        self.assertEqual(proof.state, "proven")
        self.assertEqual(data["nets"]["on_a_plane"], ["+3V3"])                      # the rail lives on its plane as before
        tried = self.stood(data)
        self.assertEqual([(entry["stood"], entry["waiting"]) for entry in tried], [(prove_module.FANOUT_FIRST, [2, 0])])
        self.assertEqual(tried[0]["failing"][1], 0)
        vias = [via for via in proof.board.vias if via.net == "+3V3"]
        self.assertEqual(len(vias), 2)                                              # one a pad
        ground = self.given.shape()
        for via in vias:
            self.assertEqual(set(via.layer_pair), {"F.Cu", "B.Cu"})                 # it crosses the planned layer ...
            self.assertTrue(ground.covers(Point(via.x, via.y)), (via.x, via.y))    # ... and stands in the area
        self.assertEqual([zone.name for zone in proof.board.zones if zone.net == "+3V3"], [])    # no plane on the board: F2's
        json.dumps(data)

    @unittest.skipIf(QUICK, "KiCad's DRC is asked about the try's board")
    def test_it_stands_by_kicads_word_too(self):
        proof = self.proof_in(self.home / "judged")                                 # D-077: no type of error more
        data = proof.as_dict()
        self.assertEqual((data["state"], data["waits"]), ("proven", []))
        tried = self.stood(data)
        self.assertEqual([(entry["stood"], entry["waiting"]) for entry in tried], [(prove_module.FANOUT_FIRST, [2, 0])])
        self.assertEqual(tried[0]["more"], {})                                      # KiCad names no type of error more

    def test_the_command_ends_0_and_the_area_file_says_proven(self):
        code, document, kept = self.command(self.home / "command")
        result = document["result"]
        self.assertEqual((code, document["exit_code"], document["ok"], document["errors"]), (0, 0, True, []))
        self.assertEqual((result["state"], result["open"], result["failing"], result["waits"]), ("proven", 0, [], []))
        self.assertEqual((kept.proof["state"], kept.proof["waits"]), ("proven", []))
        self.assertTrue(kept.locked)


def run_prove(case, *arguments, switches=None, timeout=1800):
    """`python -m pcbx.area prove ...` as a process of its own, hidden, stdin closed -> (exit code, the ONE document)."""
    environment = dict(os.environ)
    if switches is not None:
        environment[improve.ENV_TRY] = ",".join(switches)
    done = subprocess.run([sys.executable, "-m", "pcbx.area", "prove", *map(str, arguments)], cwd=str(ROOT), env=environment,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        document = json.loads(done.stdout)                 # ONE JSON document, and nothing else, on stdout
    except ValueError:
        case.fail(f"stdout is no JSON document (exit {done.returncode}): {done.stdout[-400:]!r} | {done.stderr[-1500:]}")
    case.assertEqual(list(document), ["ok", "command", "version", "exit_code", "result", "warnings", "errors"])
    case.assertEqual((document["exit_code"], document["ok"]), (done.returncode, done.returncode == 0))
    case.assertEqual(document["command"], "area prove")
    return done.returncode, document


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
class TestTheCommand(unittest.TestCase):
    """`pcbx area prove` on the fixture area_neck with the small area in an area file of its own."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.before = hashlib.sha256(AREA_NECK.read_bytes()).hexdigest()
        cls.files = sorted(path.name for path in SCENES.iterdir())
        cls.areas = cls.home / "area_neck_small.pcbx_areas.json"
        AreaSet("area_neck", [neck_area()]).save(cls.areas)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_the_small_area_grows_and_is_proven_and_the_run_folder_holds_it(self):
        out = self.home / "grown"
        code, document = run_prove(self, AREA_NECK.with_suffix(".kicad_pro"), "--id", "neck", "--areas", self.areas, "--out", out)
        result = document["result"]
        self.assertEqual((code, document["errors"]), (0, []), document["errors"])
        self.assertEqual((result["state"], result["open"], result["failing"]), ("proven", 0, []))
        self.assertTrue(result["growth"]["stands"])
        self.assertTrue(any("grown ground" in said for said in document["warnings"]), document["warnings"])
        self.assertEqual((result["drc"]["asked"], result["drc"]["ok"], result["drc"]["added"]), (True, True, {}))
        self.assertEqual(result["drc"]["unconnected"][0] - result["drc"]["unconnected"][1], 2)
        # the run folder: the board with the copper, the area file with the proof, the record - and nothing in the input
        for name in result["files"]:
            self.assertTrue((out / name).is_file(), name)
        self.assertIn("area_neck.kicad_pcb", result["files"])
        self.assertIn("area_neck.prove.json", result["files"])
        board = Board.load(out / "area_neck.kicad_pcb")
        self.assertTrue([track for track in board.tracks if track.net == "/SENSE"])
        self.assertEqual(result["board_sha256"], hashlib.sha256((out / "area_neck.kicad_pcb").read_bytes()).hexdigest())
        kept = AreaSet.load(out / "area_neck.pcbx_areas.json").area("neck")
        self.assertEqual(corners(kept.polygon), result["polygon"])                   # the GROWN polygon is the area from here on
        self.assertNotEqual(corners(kept.polygon), corners(neck_area().polygon))
        self.assertTrue(kept.locked)
        self.assertEqual((kept.proof["state"], kept.proof["open"], kept.proof["growth"]["given"]),
                         ("proven", 0, corners(neck_area().polygon)))
        self.assertEqual(kept.proof["board_sha256"], result["board_sha256"])
        self.assertTrue(kept.proof["fingerprint"])
        self.assertEqual(hashlib.sha256(AREA_NECK.read_bytes()).hexdigest(), self.before)        # HR-OUT-01
        self.assertEqual(sorted(path.name for path in SCENES.iterdir()), self.files)
        self.assertEqual(AreaSet.load(self.areas).area("neck").polygon, neck_area().polygon)     # the area file that was given

    def test_without_growing_it_ends_1_and_names_the_net(self):
        out = self.home / "as_drawn"
        code, document = run_prove(self, AREA_NECK.with_suffix(".kicad_pro"), "--id", "neck", "--areas", self.areas, "--out", out,
                                   "--no-grow", "--no-drc")
        result = document["result"]
        self.assertEqual(code, 1)
        self.assertEqual([(entry["code"], entry["nets"]) for entry in document["errors"]], [("open", ["/SENSE"])])
        self.assertEqual((result["state"], result["growth"]["stands"], result["polygon"]),
                         ("not_proven", False, corners(neck_area().polygon)))
        self.assertEqual(result["drc"], {"asked": False, "why": "--no-drc"})
        kept = AreaSet.load(out / "area_neck.pcbx_areas.json").area("neck")
        self.assertFalse(kept.locked)
        self.assertEqual((kept.proof["state"], corners(kept.polygon)), ("not_proven", corners(neck_area().polygon)))
        self.assertEqual([entry["net"] for entry in kept.proof["failing"]], ["/SENSE"])

    def test_behind_its_switch_and_never_into_the_project_folder(self):
        code, document = run_prove(self, AREA_NECK.with_suffix(".kicad_pro"), "--id", "neck", "--areas", self.areas,
                                   "--out", AREA_NECK.parent)
        self.assertEqual((code, [entry["code"] for entry in document["errors"]]), (2, ["input"]))
        self.assertEqual(sorted(path.name for path in SCENES.iterdir()), self.files)
        if prove_module.SWITCH not in improve.active()["kept"]:      # once it is kept there is no 'off' to ask for
            code, document = run_prove(self, AREA_NECK.with_suffix(".kicad_pro"), "--id", "neck", "--areas", self.areas,
                                       "--out", self.home / "never", switches=(SWITCH, PLACE_SWITCH))
            self.assertEqual((code, [entry["code"] for entry in document["errors"]]), (2, ["input"]))
            self.assertIn(prove_module.SWITCH, document["errors"][0]["message"])
            self.assertFalse((self.home / "never").exists())


class TestWhatCannotBeProven(unittest.TestCase):
    def test_an_area_that_is_not_placed_is_refused(self):
        project = Project.open(FIXTURE)
        index = Index(project)
        one = Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], BUCK_PARTS, selection={"refs": BUCK_PARTS})
        if _confined is None:
            with self.assertRaises(AreaError) as caught:
                prove_module.prove(project, one, work_dir=TMP / "never_made", index=index)
            self.assertIn("B-304", str(caught.exception))
            return
        with self.assertRaises(AreaError) as caught:
            prove_module.prove(project, one, work_dir=TMP / "never_made", index=index)
        self.assertIn("is not placed", str(caught.exception))
        self.assertIn("pcbx area place", str(caught.exception))
        self.assertFalse((TMP / "never_made").exists())

    def test_without_its_switch_nothing_is_proven(self):
        """Neither kept nor tried: the proof refuses and names its switch. The switch is KEPT since A-103 moved
        (2026-12-07) - so it is taken out of a copy of the improvements file for the time of this test, as
        test_area_place does for its own (the first form of this test only left it out of PCBX_TRY, and failed in
        every run that tried a switch the tree already keeps)."""
        import yaml
        project = Project.open(FIXTURE)
        one = Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], ["U2"])
        tried, file_before = os.environ.get(improve.ENV_TRY), os.environ.get(improve.ENV_FILE)
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            source = Path(file_before) if file_before else improve.FILE
            raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
            raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != prove_module.SWITCH]
            off_file = Path(folder) / "improvements_without_the_switch.yaml"
            off_file.write_text(yaml.safe_dump(raw), encoding="utf-8")
            try:
                os.environ[improve.ENV_FILE] = str(off_file)
                os.environ[improve.ENV_TRY] = ",".join(name for name in (tried or "").split(",")
                                                       if name.strip() and name.strip() != prove_module.SWITCH)
                improve.reload()
                self.assertFalse(improve.on(prove_module.SWITCH))
                with self.assertRaises(AreaError) as caught:
                    prove_module.prove(project, one, work_dir=TMP / "never_made")
                self.assertIn(prove_module.SWITCH, str(caught.exception))
            finally:
                if file_before is None:
                    os.environ.pop(improve.ENV_FILE, None)
                else:
                    os.environ[improve.ENV_FILE] = file_before
                os.environ[improve.ENV_TRY] = tried or ""
                improve.reload()
        self.assertFalse((TMP / "never_made").exists())


if __name__ == "__main__":
    unittest.main()
