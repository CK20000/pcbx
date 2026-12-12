"""
The bundle escape (pcbx.bundle, pcbx.place.bundled) - task A-110, F1-6; decisions D-041, D-043.

  * THE FAN AS GEOMETRY (no board): a row of pads at 0.4 mm with a 0.2 mm track and clearance leaves as a bundle - the
    tips stand a via and a clearance apart, the pins keep their order, and the stagger d = sqrt(2) A - p per
    neighbour pair is what keeps two tracks that turn the same way apart: measured here on the drawn centre lines
    (track to track, track to every other pad, tip to tip), not read back from the formula; a wide pin among narrow
    ones has its own d; a row at 0.65 mm has room for a turn and is no bundle (`_stagger`);
  * ON A BOARD (the benchmark's place input public_devobordo: an RP2040 in QFN-56 at 0.4 mm that keeps its place):
    every pin that leaves is served, in order, with a via at its tip; two pads of one net on one place are ONE way
    out; a pin that has copper is left alone; `apply=False` leaves the board as it was; behind its switch;
  * IN THE PLACER'S HANDS: a part takes the bundle only where its own measure says it gains (pcbx.place.bundled, 5.) -
    a bundle is whole or none, it is ONE MORE try of its block and never instead of v1's, and the loop's own key
    decides which try stands (the placer's decisions, asked with stand-ins for the loop's tries);
  * without PCBX_QUICK: KiCad's DRC names no error on the board with the bundle that the input does not have.
"""
import math
import os
import tempfile
import types
import unittest
from pathlib import Path

from shapely.geometry import LineString, Point, box

from pcbx import bundle, improve
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
QUICK = os.environ.get("PCBX_QUICK") == "1"
DEVOBORDO = ROOT / "bench" / "boards" / "public_devobordo" / "place" / "devboard.kicad_pro"
TOL = 1e-6

_ENV_BEFORE = {}


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [bundle.SWITCH]))


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]


# ============================================================================================= the fan as geometry
def a_row(count, pitch, pad=(0.2, 0.875), width=0.2, clearance=0.2, via=(0.6, 0.3), wide_at=None):
    """`count` pads side by side along x, leaving towards +y (`bottom`): each `pad` = (across, along the way out).
    -> (members, row, direction)"""
    members = []
    for number in range(count):
        entry = {"pad": types.SimpleNamespace(name=f"U1.{number + 1}", net=f"N{number + 1}"), "lateral": number * pitch,
                 "out": 10.0, "end": pad[1] / 2.0, "wide": pad[0], "layer": "F.Cu", "net": f"N{number + 1}",
                 "width": width, "clearance": clearance, "via": via}
        if wide_at is not None and number == wide_at[0]:
            entry["width"] = wide_at[1]
        members.append(entry)
    return members, [dict(entry) for entry in members], bundle.TOWARDS["bottom"]


def line_of(entry, direction):
    """The centre line of one pin's track as `plan` draws it: pad, turn, diagonal, tip."""
    points = [bundle._point(entry, direction, entry["out"], entry["lateral"])]
    if entry["bend"] is not None:
        points.append(bundle._point(entry, direction, entry["bend"], entry["lateral"]))
        points.append(bundle._point(entry, direction, entry["bend"] + entry["shift"], entry["target"]))
    points.append(bundle._point(entry, direction, entry["tip_out"], entry["target"]))
    return LineString(points)


def pad_of(entry):
    return box(entry["lateral"] - entry["wide"] / 2.0, entry["out"] - entry["end"], entry["lateral"] + entry["wide"] / 2.0,
               entry["out"] + entry["end"])


class TestTheFanAsGeometry(unittest.TestCase):
    def assert_kept_apart(self, members, direction):
        """No two tracks nearer than their widths and clearance ask, no track nearer to another pin's pad, no two
        tips nearer than their vias ask - on the lines as drawn."""
        lines = [line_of(entry, direction) for entry in members]
        for i, first in enumerate(members):
            for j, second in enumerate(members):
                if j <= i:
                    continue
                need = first["width"] / 2.0 + second["width"] / 2.0 + max(first["clearance"], second["clearance"])
                self.assertGreaterEqual(lines[i].distance(lines[j]) + TOL, need, (first["pad"].name, second["pad"].name))
                tips = math.hypot(first["target"] - second["target"], 0.0)
                lands = first["via"][0] / 2.0 + second["via"][0] / 2.0 + max(first["clearance"], second["clearance"])
                self.assertGreaterEqual(tips + TOL, lands, (first["pad"].name, second["pad"].name))
            for j, other in enumerate(members):
                if j != i:
                    room = first["width"] / 2.0 + max(first["clearance"], other["clearance"])
                    self.assertGreaterEqual(lines[i].distance(pad_of(other)) + TOL, room, (first["pad"].name, other["pad"].name))

    def test_a_row_at_0_4_mm_leaves_as_a_bundle(self):
        members, row, direction = a_row(14, 0.4)
        said = bundle._fan(members, row, direction, True, 0.25)
        self.assertEqual(said["pitch_mm"], [0.4, 0.8])                 # a via of 0.6 and a clearance of 0.2
        targets = [entry["target"] for entry in members]
        self.assertEqual(targets, sorted(targets))                     # the pins' own order
        self.assert_kept_apart(members, direction)
        # the two halves turn away from the middle; the outer track of each turns first
        middle = (row[0]["lateral"] + row[-1]["lateral"]) / 2.0
        for entry in members:
            self.assertTrue(entry["target"] <= entry["lateral"] + TOL if entry["lateral"] < middle else entry["target"] >= entry["lateral"] - TOL)
        upper = [entry for entry in members if entry["lateral"] >= middle and entry["bend"] is not None]
        bends = [entry["bend"] for entry in upper]
        self.assertEqual(bends, sorted(bends, reverse=True))           # from the middle outwards: later and later ... reversed
        step = math.sqrt(2.0) * 0.4 - 0.4                             # d = sqrt(2) A - p
        for inner, outer in zip(upper, upper[1:]):
            self.assertAlmostEqual(inner["bend"] - outer["bend"], step, places=9)

    def test_the_stagger_is_what_keeps_them_apart(self):
        """Take the stagger away - every track turns at the launch - and neighbours come nearer than they may."""
        members, row, direction = a_row(14, 0.4)
        bundle._fan(members, row, direction, True, 0.25)
        launch = min(entry["bend"] for entry in members if entry["bend"] is not None)
        for entry in members:
            if entry["bend"] is not None:
                entry["bend"] = launch
        lines = [line_of(entry, direction) for entry in members]
        nearest = min(lines[i].distance(lines[i + 1]) for i in range(len(lines) - 1))
        self.assertLess(nearest, 0.4 - 1e-3)

    def test_a_wide_pin_among_narrow_ones_has_its_own_stagger(self):
        members, row, direction = a_row(10, 0.5, pad=(0.3, 0.9), wide_at=(7, 0.3))
        bundle._fan(members, row, direction, True, 0.25)
        self.assert_kept_apart(members, direction)

    def test_the_fan_parts_where_pins_stay(self):
        """A crystal's two pins in the row: the fan parts THERE, both halves turn away from them, and nothing of the
        bundle comes nearer to a track in their lanes than a tip may."""
        members, row, direction = a_row(14, 0.4)
        staying = [members[6], members[7]]                              # the two pins that stay (their part is at them)
        fanned = [entry for entry in members if entry not in staying]
        band = (staying[0]["lateral"], staying[1]["lateral"])
        said = bundle._fan(fanned, row, direction, True, 0.25, band=band)
        self.assertEqual(said["pitch_mm"][1], 0.8)
        for entry in fanned:                                            # away from the band, never across it
            if entry["lateral"] < band[0]:
                self.assertLessEqual(entry["target"], entry["lateral"] + TOL)
            else:
                self.assertGreaterEqual(entry["target"], entry["lateral"] - TOL)
        self.assert_kept_apart(fanned, direction)
        depth = max(entry["tip_out"] for entry in fanned)
        for stays in staying:                                           # its straight lane, as far out as the tips stand
            lane = LineString([(stays["lateral"], stays["out"]), (stays["lateral"], depth)])
            for entry in fanned:
                self.assertGreaterEqual(line_of(entry, direction).distance(lane) + TOL, 0.4, (entry["pad"].name, stays["pad"].name))
                tip = Point(entry["target"], entry["tip_out"])
                self.assertGreaterEqual(tip.distance(lane) + TOL, 0.1 + 0.2 + 0.3, entry["pad"].name)     # track, clearance, via

    def test_where_the_fan_parts(self):
        def pad(number, net):
            return {"pad": types.SimpleNamespace(name=f"U1.{number}", net=net), "lateral": number * 0.4}
        def band(row, staying, supply):
            found = bundle._band(row, staying, supply)
            return None if found is None else (round(found[0], 6), round(found[1], 6))

        row = [pad(1, "A"), pad(2, "B"), pad(3, "XIN"), pad(4, "XOUT"), pad(5, "+3V3"), pad(6, "C"), pad(7, "LED"), pad(8, "D")]
        staying, supply = {"XIN", "XOUT", "LED"}, {"+3V3"}
        self.assertEqual(band(row, staying, supply), (1.2, 1.6))                      # the run of two, not the single one
        self.assertIsNone(band(row, set(), supply))
        row = [pad(1, "S1"), pad(2, "A"), pad(3, "B"), pad(4, "C"), pad(5, "S2"), pad(6, "D")]
        self.assertEqual(band(row, {"S1", "S2"}, set()), (2.0, 2.0))                  # as many: the one nearest the middle
        row = [pad(1, "XIN"), pad(2, "+3V3"), pad(3, ""), pad(4, "XOUT"), pad(5, "A")]
        self.assertEqual(band(row, {"XIN", "XOUT"}, {"+3V3"}), (0.4, 1.6))            # a supply pin and a free pin between

    def test_tracks_to_an_edge_keep_their_own_pitch(self):
        members, row, direction = a_row(12, 0.4, via=None)
        said = bundle._fan(members, row, direction, False, 0.0)
        self.assertEqual(said["pitch_mm"], [0.4, 0.4])                 # a track and a clearance: the pads' own pitch does
        self.assertTrue(all(entry["bend"] is None for entry in members))

    def test_a_row_with_room_for_a_turn_is_no_bundle(self):
        context = None
        for pitch, tight in ((0.4, True), (0.5, True), (0.65, False), (1.27, False)):
            members, row, _direction = a_row(8, pitch)
            lack = bundle._stagger(members, row, context, None)
            self.assertAlmostEqual(lack, math.sqrt(2.0) * 0.4 - pitch, places=9)
            self.assertEqual(lack > bundle.TOUCH, tight, pitch)
        members, row, _direction = a_row(1, 0.4)
        self.assertIsNone(bundle._stagger(members, row, context, None))    # a pin without a neighbour


# ============================================================================================= on a board
def devobordo(folder):
    """The place input of public_devobordo as a working copy with the rules of pcbx: -> (board, rules, design, classes,
    layer plan)."""
    from pcbx.area import place as place_module
    ready = place_module.prepare(Project.open(DEVOBORDO).copy_to(Path(folder) / "work"))
    return ready.project.board(), ready.rules, ready.project.rules(), ready.classes, ready.layer_plan


class TestOnABoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.board, cls.rules, cls.design, cls.classes, cls.layer_plan = devobordo(cls.folder.name)
        cls.before = (len(cls.board.tracks), len(cls.board.vias))
        cls.result = bundle.escape(cls.board, "U1", cls.rules, cls.design, classes=cls.classes, layer_plan=cls.layer_plan)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_every_pin_that_leaves_is_served_in_order(self):
        result = self.result
        self.assertEqual((result["verdict"], result["mode"], result["scope"]), ("outward", "bundle", "leaving"))
        self.assertEqual((result["pins"], len(result["served"]), result["unserved"]), (43, 43, []))
        self.assertTrue(result["order_kept"])
        self.assertEqual({side: entry["pitch_mm"] for side, entry in result["sides"].items()},
                         {side: [0.4, 0.8] for side in ("left", "bottom", "right", "top")})
        self.assertTrue(all(entry["stagger_mm"] > 0 for entry in result["sides"].values()))

    def test_no_supply_and_no_ground_pin_is_touched(self):
        supply = set(self.classes.get("supply_nets") or []) | set(self.classes.get("ground_nets") or [])
        self.assertFalse(supply & {stub["net"] for stub in self.result["stubs"]})

    def test_every_tip_ends_on_its_via_and_the_vias_say_outward(self):
        result = self.result
        self.assertEqual({tip["ends"] for tip in result["tips"]}, {"via"})
        self.assertEqual(len(result["vias"]), 43)
        self.assertTrue(all(via["outward"] is True and via["uuid"] for via in result["vias"]))
        on_board = {via.uuid: via for via in self.board.vias}
        for via, tip in zip(result["vias"], result["tips"]):
            self.assertEqual(via["at"], tip["at"])
            self.assertAlmostEqual(on_board[via["uuid"]].x, via["at"][0], places=6)
            self.assertAlmostEqual(on_board[via["uuid"]].y, via["at"][1], places=6)

    def test_the_copper_is_on_the_board_and_keeps_its_distances(self):
        result = self.result
        self.assertEqual(len(self.board.vias) - self.before[1], 43)
        self.assertEqual(len(self.board.tracks) - self.before[0], sum(len(stub["uuids"]) for stub in result["stubs"]))
        # centre line to centre line: a track and a clearance (0.2 + 0.2) between any two of different nets
        lines = [(stub["net"], LineString(stub["points"])) for stub in result["stubs"]]
        for i, (net_a, first) in enumerate(lines):
            for net_b, second in lines[i + 1:]:
                if net_a != net_b:
                    self.assertGreaterEqual(first.distance(second) + TOL, 0.4, (net_a, net_b))
        for i, first in enumerate(result["vias"]):
            for second in result["vias"][i + 1:]:
                if first["net"] != second["net"]:
                    self.assertGreaterEqual(Point(first["at"]).distance(Point(second["at"])) + TOL, 0.8)

    def test_a_pin_that_has_copper_is_left_alone(self):
        again = bundle.escape(self.board, "U1", self.rules, self.design, classes=self.classes, layer_plan=self.layer_plan)
        self.assertEqual((again["served"], len(again["kept"]), again["unserved"]), ([], 43, []))
        self.assertEqual(len(self.board.vias) - self.before[1], 43)                       # nothing was added

    def test_only_the_nets_that_are_named(self):
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            board, rules, design, classes, layer_plan = devobordo(folder)
            mark = (len(board.tracks), len(board.vias))
            result = bundle.escape(board, "U1", rules, design, classes=classes, layer_plan=layer_plan, nets=["GPIO0", "GPIO1"],
                                   apply=False)
            self.assertEqual((result["scope"], sorted(stub["net"] for stub in result["stubs"])), ("nets", ["GPIO0", "GPIO1"]))
            self.assertEqual((len(board.tracks), len(board.vias)), mark)                  # apply=False: the board as it was

    def test_two_pads_of_one_net_on_one_place_are_one_way_out(self):
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            board, rules, design, classes, layer_plan = devobordo(folder)
            # the USB-C receptacle J1: its supply contacts are doubled - A4 and B9 stand on one place, A9 and B4 too:
            # four pads, two places, two ways out
            drawn = bundle.plan(board, "J1", rules, design, classes=classes, layer_plan=layer_plan, nets=["Net-(D1-A)"])
            places = [(round(pin["pad"].pos[0], 4), round(pin["pad"].pos[1], 4)) for pin in drawn["pins"]]
            self.assertEqual((len(places), len(set(places))), (2, 2))
            self.assertEqual(sorted(len(pin["also"]) for pin in drawn["pins"]), [1, 1])
            self.assertEqual(sorted(name for pin in drawn["pins"] for name in [pin["pad"].name] + pin["also"]),
                             ["J1.A4", "J1.A9", "J1.B4", "J1.B9"])
            self.assertGreater(min(entry["pitch_mm"][0] for entry in drawn["sides"].values()), 0.0)
            # ... and no ground pin is asked for without its name
            leaving = bundle.plan(board, "J1", rules, design, classes=classes, layer_plan=layer_plan)
            self.assertNotIn("GND", {pin["net"] for pin in leaving["pins"]})

    def test_behind_its_switch(self):
        # V2-BUNDLE-ESCAPE is KEPT since 2026-12-11, and an empty PCBX_TRY no longer switches it off: the OFF side reads a
        # scratch improvements file - the one in force LESS the switch (PCBX_IMPROVEMENTS_FILE; task A-139)
        import yaml
        before, file_before = os.environ.get(improve.ENV_TRY), os.environ.get(improve.ENV_FILE)
        source = Path(file_before) if file_before else improve.FILE
        raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
        raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != bundle.SWITCH]
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            off_file = Path(folder) / "improvements_without_the_bundle.yaml"
            off_file.write_text(yaml.safe_dump(raw), encoding="utf-8")
            os.environ[improve.ENV_TRY] = ""
            os.environ[improve.ENV_FILE] = str(off_file)
            try:
                with self.assertRaises(bundle.SwitchOff):
                    bundle.escape(self.board, "U1", self.rules, self.design, classes=self.classes, layer_plan=self.layer_plan)
                self.assertIsNone(bundle.standing(None, {}, {}, {}, {}, work_dir=None))
            finally:
                os.environ[improve.ENV_TRY] = before
                if file_before is None:
                    os.environ.pop(improve.ENV_FILE, None)
                else:
                    os.environ[improve.ENV_FILE] = file_before
                improve.reload()


class TestInThePlacersHands(unittest.TestCase):
    """What pcbx.place.bundled asks of the bundle: the nets of an anchor parted by its block, and the sweep of what
    nobody took when a block's routing has ended."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)                 # (a fresh copy of the tree has no tmp folder yet)

    def test_the_nets_that_leave_the_block_and_those_that_stay(self):
        from pcbx.area import Index
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            from pcbx.area import place as place_module
            ready = place_module.prepare(Project.open(DEVOBORDO).copy_to(Path(folder) / "work"))
            board = ready.project.board()
            index = Index(ready.project, classes=ready.classes)
            block = next(entry for entry in index.v1["blocks"] if entry["anchor"] == "U1")
            leaving, staying = bundle.of_a_block(board, board.fp("U1"), block, ready.rules, ready.classes)
            self.assertIn("GPIO0", leaving)                              # to a pin header: another block
            self.assertFalse(set(leaving) & set(staying))
            supply = set(ready.classes.get("supply_nets") or []) | set(ready.classes.get("ground_nets") or [])
            self.assertFalse(supply & (set(leaving) | set(staying)))
            own = set(block["parts"])
            pads = board.net_pads()
            for net in staying:                                          # every other end of it stands in the block
                self.assertTrue(all(pad.fp.ref in own for pad in pads[net]), net)
            for net in leaving:
                self.assertTrue(any(pad.fp.ref not in own for pad in pads[net]), net)
            drawn = bundle.plan(board, "U1", ready.rules, ready.project.rules(), classes=ready.classes,
                                layer_plan=ready.layer_plan, nets=leaving, stay=staying, only_tight=True)
            self.assertEqual({pin["net"] for pin in drawn["pins"]}, set(leaving))
            for entry in drawn["sides"].values():                        # a side with pins that stay parts at them
                self.assertEqual(entry["parts_at"] is None, not entry["stays"])

    def test_what_nobody_took_goes_again_when_the_blocks_routing_has_ended(self):
        from pcbx.place import bundled
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            board, rules, design, classes, layer_plan = devobordo(folder)
            result = bundle.escape(board, "U1", rules, design, classes=classes, layer_plan=layer_plan)
            stubs = {stub["pad"]: stub for stub in result["stubs"]}
            tips = {via["pad"]: via for via in result["vias"]}
            mine = {uuid for stub in result["stubs"] for uuid in stub["uuids"]} | {via["uuid"] for via in result["vias"]}
            copper, uuids = [], []
            for item in list(board.tracks) + list(board.vias):           # the block's copper as the placer holds it
                if item.uuid not in mine:
                    continue
                uuids.append(item.uuid)
                if type(item).__name__ == "Track":
                    copper.append({"kind": "track", "net": item.net, "layer": item.layer, "start": tuple(item.start),
                                   "end": tuple(item.end), "width": item.width, "locked": False})
                else:
                    copper.append({"kind": "via", "net": item.net, "at": (item.x, item.y), "size": item.size, "drill": item.drill,
                                   "layers": None, "locked": False})
            done = types.SimpleNamespace(copper=copper, uuids=uuids, vias=len(tips), tracks=len(copper) - len(tips))
            taken, joined, onward = [stub["pad"] for stub in result["stubs"] if len(stub["points"]) == 4][:3]
            back = board.copper_layers[-1]

            def lay(net, layer, start, end):
                return bundled.Placer._lay(board, [{"kind": "track", "net": net, "layer": layer, "start": tuple(start),
                                                    "end": tuple(end), "width": 0.2, "locked": False}])[0]

            # the router took the first pin's via on the back; joined the second pin's track in the middle of its
            # first piece; went on from the third pin's tip on the front
            at = tips[taken]["at"]
            lay(stubs[taken]["net"], back, at, (at[0] + 0.01, at[1] + 0.01))
            first, second = stubs[joined]["points"][0], stubs[joined]["points"][1]
            middle = ((first[0] + second[0]) / 2.0, (first[1] + second[1]) / 2.0)
            lay(stubs[joined]["net"], stubs[joined]["layer"], (middle[0] + 0.003, middle[1] + 0.003), middle)
            at = tips[onward]["at"]
            lay(stubs[onward]["net"], stubs[onward]["layer"], at, (at[0] + 0.004, at[1] + 0.004))

            placer = bundled.Placer.__new__(bundled.Placer)
            placer.lines, placer._log = [], None
            model = types.SimpleNamespace(board=board, parts={"U1": types.SimpleNamespace(pose=(0.0, 0.0, 0.0, "F"))}, touch=lambda: None)
            block = {"id": "U1_mcu", "anchor": "U1"}
            placer.results, placer.waiting, placer.swept = {"U1_mcu": result}, {}, {}       # (kept by the block)
            placer._sweep(block, types.SimpleNamespace(model=model), done)

            on_board = {item.uuid: item for item in list(board.tracks) + list(board.vias)}
            fan_vias = [via for via in board.vias if (via.net, round(via.x, 4), round(via.y, 4)) in
                        {(tip["net"], round(tip["at"][0], 4), round(tip["at"][1], 4)) for tip in tips.values()}]
            self.assertEqual([via.net for via in fan_vias], [stubs[taken]["net"]])              # the one via a track leaves
            self.assertEqual(result["swept"]["vias"], len(tips) - 1)
            self.assertEqual(result["swept"]["shortened"], 1)
            self.assertEqual(set(result["swept"]["waiting"]), set(stubs) - {taken, joined, onward})
            self.assertEqual(placer.waiting["U1"], set(result["swept"]["waiting"]))
            pads = {pad.name: pad for pad in board.fp("U1").pads}
            for name in stubs:                                           # a pin that waits is bare again; the others have copper
                self.assertEqual(bundle.has_copper(board, pads[name]), name in (taken, joined, onward), name)
            for name in (taken, onward):                                 # their track stands whole
                self.assertTrue(all(uuid in on_board for uuid in stubs[name]["uuids"]), name)
            # the track that was joined in its middle ends there now
            ends = [track.end for track in board.tracks if track.net == stubs[joined]["net"] and track.layer == stubs[joined]["layer"]
                    and math.hypot(track.start[0] - first[0], track.start[1] - first[1]) < 1e-6]
            self.assertEqual(len(ends), 1)
            self.assertAlmostEqual(ends[0][0], middle[0], places=5)
            self.assertAlmostEqual(ends[0][1], middle[1], places=5)
            # the block's record is true to the board: every piece it names stands, nothing it does not name is the fan's
            self.assertEqual(len(done.copper), len(done.uuids))
            self.assertTrue(all(uuid in on_board for uuid in done.uuids))
            self.assertEqual((done.vias, done.tracks), (sum(1 for piece in done.copper if piece["kind"] == "via"),
                                                        sum(1 for piece in done.copper if piece["kind"] == "track")))
            self.assertEqual(done.vias, 1)


class TestTheBundleIsOneMoreTry(unittest.TestCase):
    """5. of pcbx.place.bundled: a part takes the bundle only where its own measure says it gains. Without a board and
    without a router - the placer's own decisions, asked with stand-ins for the loop's tries:
      * a new try keeps the bundle's ground only where the fan is WHOLE (`_whole`), and only once a block;
      * after the try with the bundle that is not routed: the SAME place again as v1 places it, then v1's own ways -
        where v1's own rule leaves the time for another try, read with the time of the whole try;
      * the bundle's try is none of the places v1 tries for the routing's sake, and v1's record of it is none of the
        record of v1's own try at the same placement (a block of one part has ONE placement);
      * the try the loop sets again is what it was by the loop's own key - with its bundle, or without;
      * A-123 (V2-BUNDLE-NEXT-PLACE), with the placer's OWN `_whole` and stand-ins for pcbx.bundle: a fan that is not
        whole where the anchor stands is asked again at the anchor's next place, and the block's one try with the
        bundle is made at the first place where it is whole - with the switch off the block is v1's at every place;
      * A-124 (V2-BUNDLE-PART): a fan of which at most a quarter is stopped is tried - one pin in eight: that pin
        falls to the router and no ground is kept for it; three in eight: none, as ever; the switch off: none."""

    BLOCK = {"id": "U1_mcu", "anchor": "U1", "parts": ["U1", "C1"]}

    def placer(self):
        from pcbx.place import bundled
        from pcbx.place import placer as placer_module
        placer = bundled.Placer.__new__(bundled.Placer)
        placer.lines, placer._log = [], None
        placer.grounds, placer.results, placer._with, placer._plain = {}, {}, {}, set()
        placer._new_try, placer._number, placer._best_with, placer._record, placer._uuids = {}, {}, {}, {}, {}
        placer.waiting, placer.swept, placer._routed, placer._fresh = {}, {}, set(), None
        placer.ways, placer._cache, placer._tries = {}, {}, {}
        placer._to_router = {}                                           # (A-124: the pads that fall to the router)
        placer.time_limit_s, placer.settings = None, placer_module.Settings()       # no time limit: time forbids nothing
        self.parts = {"U1": types.SimpleNamespace(pose=(10.0, 10.0, 0.0, "F")), "C1": types.SimpleNamespace(pose=(0.0, 0.0, 0.0, "F"))}
        self.board = types.SimpleNamespace(_uuid_seed="a seed", _uuid_count=7)      # (the board has given seven uuids)
        model = types.SimpleNamespace(parts=self.parts, custom_keepouts=[], custom_exempt={}, touch=lambda: None,
                                      board=self.board)
        placer.loop = types.SimpleNamespace(model=model, options=types.SimpleNamespace(margin_mm=0.05))
        self.asked = []
        placer._whole = lambda block, loop: self.asked.append("whole") or self.whole
        placer._keep_the_ground = lambda block, loop: self.asked.append("keep") or 3
        placer._fan_out_first = lambda block, loop: self.asked.append("lanes")
        self.whole = True
        return placer

    def try_of(self, number=1, faults=5, routed=False, retry=True, place=(10.0, 10.0, 0.0, "F"), crystal_first=False,
               seconds=10.0):
        """A try as the loop hands it on: its number, and the loop's own key (the faults its routing left)."""
        return types.SimpleNamespace(number=number, routed=routed, retry=retry, anchor_place=place, crystal_first=crystal_first,
                                     fine=routed, seconds=seconds, key=lambda: (0 if routed else 1, faults, number))

    V1 = types.SimpleNamespace(after=lambda attempts: "v1's own answer")

    def test_a_new_try_keeps_the_ground_only_where_the_fan_is_whole(self):
        placer = self.placer()
        placer._bundle_first(self.BLOCK, placer.loop)
        self.assertEqual((self.asked, placer._with), (["whole", "keep"], {"U1_mcu": True}))
        # a fan with a pin that cannot be laid: none of it - nothing is kept, held or waited for
        placer = self.placer()
        self.whole = False
        placer.grounds["U1"] = {"U1.1": ["a label"]}
        placer.loop.model.custom_keepouts.append({"label": "a label"})
        placer._routed.add("U1")
        placer.waiting["U1"] = {"U1.1"}
        placer._bundle_first(self.BLOCK, placer.loop)
        self.assertEqual((self.asked, placer._with), (["whole"], {"U1_mcu": False}))
        self.assertEqual((placer.grounds, placer.loop.model.custom_keepouts, placer._routed, placer.waiting), ({}, [], set(), {}))

    def test_after_the_bundles_try_the_same_place_as_v1_places_it_then_v1s_own_ways(self):
        from pcbx.place import loop as loop_module
        placer = self.placer()
        placer._bundle_first(self.BLOCK, placer.loop)                    # the try with the bundle ...
        first = self.try_of(1, crystal_first=True)                        # ... is not routed
        way = placer._next_way(self.BLOCK, [first], self.V1)
        self.assertIsInstance(way, loop_module.Way)
        self.assertEqual((way.anchor_place, way.margin, way.crystal_first), (first.anchor_place, 0.05, True))
        self.assertIn("without the bundle", way.text)
        self.assertEqual((placer._number, placer._plain, placer._new_try), ({"U1_mcu": 1}, {"U1_mcu"}, {"U1_mcu": True}))
        # the next try is v1's: no fan is asked for, no ground kept - and after it v1's own ways
        self.asked.clear()
        placer._bundle_first(self.BLOCK, placer.loop)
        self.assertEqual((self.asked, placer._with["U1_mcu"]), ([], False))
        self.assertEqual(placer._next_way(self.BLOCK, [first, self.try_of(2)], self.V1), "v1's own answer")

    def test_a_try_the_router_calls_not_worth_another_ends_the_tries(self):
        placer = self.placer()
        placer._bundle_first(self.BLOCK, placer.loop)
        ways = types.SimpleNamespace(after=lambda attempts: self.fail("v1's ways are not asked"))
        self.assertIsNone(placer._next_way(self.BLOCK, [self.try_of(1, retry=False)], ways))
        self.assertEqual((placer._new_try["U1_mcu"], placer._best_with["U1_mcu"]), (False, True))

    def test_v1s_own_rule_for_another_try_is_read_with_the_time_of_the_whole_try(self):
        import time
        ways = types.SimpleNamespace(after=lambda attempts: self.fail("v1's ways are not asked"))
        factor = self.placer().settings.retry_factor
        for seconds, another in ((100.0 / factor + 5.0, False), (100.0 / factor - 5.0, True)):
            placer = self.placer()
            placer.time_limit_s, placer.began = 100.0, time.perf_counter()       # 100 s of the blocks' time are left
            placer._bundle_first(self.BLOCK, placer.loop)
            way = placer._next_way(self.BLOCK, [self.try_of(1, seconds=seconds)], ways)
            self.assertEqual(way is not None, another, seconds)
            self.assertEqual(any("the try with the bundle stands" in line for line in placer.lines), not another)
            self.assertIn("U1_mcu", placer._plain)

    def test_a_routed_try_with_other_faults_and_a_try_without_the_bundle_are_v1s_to_answer(self):
        placer = self.placer()
        placer._bundle_first(self.BLOCK, placer.loop)
        self.assertEqual(placer._next_way(self.BLOCK, [self.try_of(1, routed=True)], self.V1), "v1's own answer")
        self.assertIn("U1_mcu", placer._plain)                           # one try with the bundle: it has had it
        placer = self.placer()
        self.whole = False
        placer._bundle_first(self.BLOCK, placer.loop)
        self.assertEqual(placer._next_way(self.BLOCK, [self.try_of(1)], self.V1), "v1's own answer")
        self.assertEqual((placer._number, placer._best_with), ({}, {"U1_mcu": False}))

    def own_whole(self, placer, blocked_at, pins: int = 4, stopped: int = 2):
        """The placer's OWN `_whole` (the stand-in of `placer()` is taken off) over stand-ins for pcbx.bundle: the fan
        has `pins` pins (four), and the first `stopped` of them (two) cannot be laid while the anchor stands at
        `blocked_at` -> the patches, and the list that gets the place of every dry check."""
        from unittest import mock

        from pcbx import bundle as bundle_module
        del placer._whole
        placer.rules, placer.classes, placer.plan = {"nets": {}}, {}, None
        placer._nets_of = lambda board, block: (placer.rules, ["/A", "/B", "/C", "/D"], [])
        placer._rules_of = lambda board: None
        self.parts["U1"].placed = True
        checked = []

        def escape(board, anchor, *arguments, **named):
            self.assertIs(named.get("apply"), False)                      # dry: nothing is laid
            checked.append(self.parts[anchor].pose[:2])
            in_the_way = self.parts[anchor].pose[:2] == tuple(blocked_at)
            return {"pins": pins, "unserved": [{"pad": f"U1.{number}", "net": "/A", "reason": "U1.1: foreign_copper by pad U5.4"}
                                               for number in range(1, stopped + 1)] if in_the_way else []}

        drawn = {"sides": {}, "pins": [{"pad": types.SimpleNamespace(name=f"U1.{number}"), "ends": "via", "net": "/A",
                                        "points": [(10.0 + number, 10.0), (10.0 + number, 12.0)], "tip": (10.0 + number, 12.0),
                                        "width": 0.2, "clearance": 0.2, "layer": "F.Cu", "via": (0.6, 0.3)}
                                       for number in range(1, pins + 1)]}
        patches = mock.patch.multiple(bundle_module, plan=lambda *arguments, **named: drawn, escape=escape,
                                      has_copper=lambda board, pad: False)
        return patches, checked

    @staticmethod
    def in_part(on: bool):
        from unittest import mock

        from pcbx import improve
        from pcbx.place import bundled
        real = improve.on
        return mock.patch.object(improve, "on", side_effect=lambda name: on if name == bundled.PART else real(name))

    def test_a_fan_with_one_pin_in_eight_stopped_is_tried_and_that_pin_falls_to_the_router(self):
        placer = self.placer()
        patches, checked = self.own_whole(placer, blocked_at=(10.0, 10.0), pins=8, stopped=1)
        with patches, self.in_part(True):
            placer._bundle_first(self.BLOCK, placer.loop)
        self.assertEqual((self.asked, placer._with, placer._plain), (["keep"], {"U1_mcu": True}, set()))
        self.assertEqual((placer._to_router, checked), ({"U1_mcu": {"U1.1"}}, [(10.0, 10.0)]))
        self.assertEqual(len(placer.lines), 1)
        self.assertIn("bundle in part for U1 - 1 of the 8 pins of its fan cannot be laid where it stands (U1.1: foreign_copper by "
                      "pad U5.4): at most a quarter - they fall to the router, the others keep their fan (A-124)", placer.lines[0])
        # two in eight is a quarter still; and it is the block's ONE try with the bundle like any other
        placer = self.placer()
        patches, _checked = self.own_whole(placer, blocked_at=(10.0, 10.0), pins=8, stopped=2)
        with patches, self.in_part(True):
            placer._bundle_first(self.BLOCK, placer.loop)
            way = placer._next_way(self.BLOCK, [self.try_of(1)], self.V1)
        self.assertEqual((placer._with["U1_mcu"], placer._to_router["U1_mcu"], placer._plain), (True, {"U1.1", "U1.2"}, {"U1_mcu"}))
        self.assertIn("without the bundle", way.text)

    def test_above_a_quarter_and_with_the_switch_off_a_fan_that_is_not_whole_is_none(self):
        for pins, stopped, on in ((8, 3, True), (8, 1, False), (4, 2, True)):
            placer = self.placer()
            patches, _checked = self.own_whole(placer, blocked_at=(10.0, 10.0), pins=pins, stopped=stopped)
            with patches, self.in_part(on), self.next_place(False):
                placer._bundle_first(self.BLOCK, placer.loop)
            self.assertEqual((self.asked, placer._with, placer._plain, placer._to_router), ([], {"U1_mcu": False}, {"U1_mcu"}, {}),
                             (pins, stopped, on))
            self.assertIn(f"no bundle for U1 - {stopped} of the {pins} pins of its fan cannot be laid where it stands",
                          placer.lines[0])

    def test_no_ground_is_kept_for_the_pins_that_fall_to_the_router(self):
        placer = self.placer()
        patches, _checked = self.own_whole(placer, blocked_at=(10.0, 10.0), pins=8, stopped=1)
        del placer._keep_the_ground                                      # the placer's own
        self.board.copper_layers = ["F.Cu", "B.Cu"]
        with patches, self.in_part(True):
            placer._bundle_first(self.BLOCK, placer.loop)
        self.assertEqual(sorted(placer.grounds["U1"]), [f"U1.{number}" for number in range(2, 9)])     # seven pins, not U1.1
        labels = [entry["label"] for entry in placer.loop.model.custom_keepouts]
        self.assertEqual(len(labels), 14)                                # each its track and its via site
        self.assertFalse(any("out of U1.1 " in label for label in labels))
        self.assertTrue(placer._with["U1_mcu"])
        # a whole fan keeps the ground of every pin, with the switch on as with it off
        placer = self.placer()
        patches, _checked = self.own_whole(placer, blocked_at=(99.0, 99.0), pins=8, stopped=1)
        del placer._keep_the_ground
        self.board.copper_layers = ["F.Cu", "B.Cu"]                      # (`placer()` made a board of its own)
        with patches, self.in_part(True):
            placer._bundle_first(self.BLOCK, placer.loop)
        self.assertEqual((len(placer.grounds["U1"]), placer._to_router), (8, {}))

    @staticmethod
    def next_place(on: bool):
        from unittest import mock

        from pcbx import improve
        from pcbx.place import bundled
        real = improve.on
        return mock.patch.object(improve, "on", side_effect=lambda name: on if name == bundled.NEXT_PLACE else real(name))

    def test_a_fan_that_is_not_whole_is_asked_again_at_the_anchors_next_place(self):
        placer = self.placer()
        patches, checked = self.own_whole(placer, blocked_at=(10.0, 10.0))
        with patches, self.next_place(True):
            placer._bundle_first(self.BLOCK, placer.loop)                # try 1: U5.4 stands in the fan
            self.assertEqual((self.asked, placer._with, placer._plain), ([], {"U1_mcu": False}, set()))
            self.assertEqual(self.board._uuid_count, 7)                  # the dry check left no trace in the board's count
            self.assertEqual(len(placer.lines), 1)
            self.assertIn("no bundle for U1 - 2 of the 4 pins of its fan cannot be laid where it stands (U1.1: foreign_copper "
                          "by pad U5.4; U1.2: foreign_copper by pad U5.4): a bundle is whole or none - at this place the block "
                          "is placed and routed as v1 does it; where v1 tries another place of its anchor the fan is asked "
                          "again there (A-123)", placer.lines[0])
            first = self.try_of(1)                                       # v1's own try there is not routed ...
            self.assertEqual(placer._next_way(self.BLOCK, [first], self.V1), "v1's own answer")
            self.assertEqual((placer._number, placer._new_try), ({}, {"U1_mcu": True}))
            self.parts["U1"].pose = (20.0, 10.0, 0.0, "F")               # ... v1 goes to the next place of the anchor
            placer._bundle_first(self.BLOCK, placer.loop)                # try 2: the fan is whole there
            self.assertEqual((self.asked, placer._with), (["keep"], {"U1_mcu": True}))
            self.assertEqual(checked, [(10.0, 10.0), (20.0, 10.0)])
            # from here on it is the block's ONE try with the bundle, as ever: the same place without it comes next
            second = self.try_of(2, place=(20.0, 10.0, 0.0, "F"))
            way = placer._next_way(self.BLOCK, [first, second], self.V1)
            self.assertEqual((way.anchor_place, placer._number, placer._plain), ((20.0, 10.0, 0.0, "F"), {"U1_mcu": 2}, {"U1_mcu"}))
            self.assertIn("without the bundle", way.text)
            self.asked.clear()
            placer._bundle_first(self.BLOCK, placer.loop)                # try 3 is v1's: no fan is asked for any more
            self.assertEqual((self.asked, placer._with["U1_mcu"], len(checked)), ([], False, 2))

    def test_with_the_switch_off_a_fan_that_is_not_whole_makes_the_block_v1s_at_every_place(self):
        placer = self.placer()
        patches, checked = self.own_whole(placer, blocked_at=(10.0, 10.0))
        with patches, self.next_place(False):
            placer._bundle_first(self.BLOCK, placer.loop)
            self.assertEqual((placer._with, placer._plain), ({"U1_mcu": False}, {"U1_mcu"}))
            self.assertTrue(placer.lines[0].endswith("a bundle is whole or none - the block is placed and routed as v1 does it"))
            self.assertEqual(placer._next_way(self.BLOCK, [self.try_of(1)], self.V1), "v1's own answer")
            self.parts["U1"].pose = (20.0, 10.0, 0.0, "F")
            placer._bundle_first(self.BLOCK, placer.loop)                # the next place: not asked
            self.assertEqual((self.asked, placer._with["U1_mcu"], checked), ([], False, [(10.0, 10.0)]))

    def test_a_fan_that_is_whole_at_no_place_leaves_the_block_to_v1(self):
        placer = self.placer()
        patches, checked = self.own_whole(placer, blocked_at=(10.0, 10.0))
        with patches, self.next_place(True):
            placer._bundle_first(self.BLOCK, placer.loop)
            attempts = [self.try_of(1)]
            self.assertEqual(placer._next_way(self.BLOCK, attempts, self.V1), "v1's own answer")
            placer._bundle_first(self.BLOCK, placer.loop)                # v1's second try, the anchor where it stood (a
            attempts.append(self.try_of(2))                              # stand-in: the same place) - asked, not whole
            self.assertEqual((checked, placer._with["U1_mcu"], self.asked), ([(10.0, 10.0), (10.0, 10.0)], False, []))
            last = types.SimpleNamespace(after=lambda tries: None)       # v1 has no further way: the tries end
            self.assertIsNone(placer._next_way(self.BLOCK, attempts, last))
            self.assertEqual((placer._number, placer._best_with, placer._new_try), ({}, {"U1_mcu": False}, {"U1_mcu": False}))

    def routed_by_v1(self):
        """A stand-in for v1's `_route_block`: its own count of a block's tries and its record of each placement - a
        placement it has a record of is laid again from it and is no try."""
        from unittest import mock

        from pcbx.place import placer as placer_module
        self.laid_again = []

        def route_block(self_, block, loop):
            key = self_._poses(block)
            if key in self_._cache:
                self.laid_again.append(self_._cache[key])
                self_._relay(types.SimpleNamespace(block=block["id"]))
                return {"ok": False}
            self_._tries[block["id"]] = self_._tries.get(block["id"], 0) + 1
            self_._cache[key] = f"v1's record of try {len(self_._cache) + len(self_._record) + 1}"
            return {"ok": False}

        return mock.patch.multiple(placer_module.Placer, _route_block=route_block, _relay=lambda self_, done: None)

    def test_the_bundles_try_is_none_of_v1s_places_and_the_try_that_is_set_again_is_what_it_was(self):
        for faults_with, faults_without, stands_with in ((3, 5, True), (5, 3, False)):
            placer = self.placer()
            placer.results["U1_mcu"] = {"ref": "U1", "served": ["U1.1"], "swept": {"waiting": ["U1.2"]}}
            with self.routed_by_v1():
                placer._new_try["U1_mcu"] = True                         # (`_before_block`: a new block, a new try)
                placer._bundle_first(self.BLOCK, placer.loop)            # 1. the try with the bundle ...
                self.parts["C1"].pose = (12.0, 10.0, 0.0, "F")           # ... its parts stand, it is routed
                placer._route_block(self.BLOCK, placer.loop)
                with_it = placer._poses(self.BLOCK)
                self.assertEqual((placer._tries["U1_mcu"], placer._record["U1_mcu"][0]), (0, with_it))
                first = self.try_of(1, faults=faults_with)
                self.assertIsNotNone(placer._next_way(self.BLOCK, [first], self.V1))
                self.board._uuid_count = 99                              # (its copper took uuids; it is taken back)
                self.parts["C1"].pose = (0.0, 0.0, 0.0, "F")
                placer._bundle_first(self.BLOCK, placer.loop)            # 2. the same place as v1 places it
                self.assertNotIn(with_it, placer._cache)                 # v1's record of the bundle's try is none of its
                self.assertEqual(self.board._uuid_count, 7)              # ... and the board counts as before that try:
                #                                                          v1's copper gets the uuids it gets without it
                self.parts["C1"].pose = (11.0, 10.0, 0.0, "F")
                placer._route_block(self.BLOCK, placer.loop)
                self.assertEqual(placer._tries["U1_mcu"], 1)
                second = self.try_of(2, faults=faults_without)
                last = types.SimpleNamespace(after=lambda attempts: None)        # v1 has no further way
                self.assertIsNone(placer._next_way(self.BLOCK, [first, second], last))
                self.assertEqual(placer._best_with["U1_mcu"], stands_with)
                if not stands_with:
                    continue                                             # the last try is the best: the loop sets nothing again
                # 3. the loop sets the try with the bundle again: its ground is kept, its copper laid from v1's record
                self.asked.clear()
                self.laid_again.clear()
                self.parts["C1"].pose = (12.0, 10.0, 0.0, "F")
                placer._bundle_first(self.BLOCK, placer.loop)
                self.assertEqual((self.asked, placer._with["U1_mcu"]), (["keep"], True))
                placer._route_block(self.BLOCK, placer.loop)
                self.assertEqual((self.laid_again, placer._tries["U1_mcu"]), ([placer._record["U1_mcu"][1]], 1))
                self.assertEqual((placer._routed, placer.waiting), ({"U1"}, {"U1": {"U1.2"}}))
                self.assertEqual(placer.bundles, {"U1": placer.results["U1_mcu"]})

    def test_a_block_of_one_part_has_one_placement_and_still_two_tries(self):
        block = {"id": "J1_conn", "anchor": "U1", "parts": ["U1"]}
        placer = self.placer()
        placer.results["J1_conn"] = {"ref": "U1", "served": ["U1.1"]}
        with self.routed_by_v1():
            placer._new_try["J1_conn"] = True
            placer._bundle_first(block, placer.loop)
            placer._route_block(block, placer.loop)                      # the try with the bundle
            record = placer._record["J1_conn"][1]
            first = self.try_of(1, faults=5)
            placer._next_way(block, [first], self.V1)
            placer._bundle_first(block, placer.loop)                     # v1's own try at the SAME placement ...
            self.assertEqual((self.asked, placer._with["J1_conn"]), (["whole", "keep"], False))
            placer._route_block(block, placer.loop)                      # ... is routed afresh: a try of v1's
            self.assertEqual((self.laid_again, placer._tries["J1_conn"]), ([], 1))
            self.assertNotEqual(placer._cache[placer._poses(block)], record)
            # the loop's key says v1's try is the better one: it stands, and the run names no bundle for this block
            placer._next_way(block, [first, self.try_of(2, faults=3)], types.SimpleNamespace(after=lambda attempts: None))
            self.assertEqual((placer._best_with["J1_conn"], placer.bundles), (False, {}))

    def test_the_bundles_of_a_run_are_those_of_the_tries_that_stand(self):
        placer = self.placer()
        placer.results = {"U1_mcu": {"ref": "U1", "served": ["U1.1"]}, "U3_memory": {"ref": "U3", "served": []}}
        placer._with = {"U1_mcu": True, "U3_memory": False}
        self.assertEqual(placer.bundles, {"U1": {"ref": "U1", "served": ["U1.1"]}})


@unittest.skipIf(QUICK, "PCBX_QUICK: KiCad's DRC of the board with the bundle")
class TestKiCadOnTheBoardWithTheBundle(unittest.TestCase):
    def test_kicads_drc_names_no_error_the_input_does_not_have(self):
        from pcbx import kicad
        from pcbx.area.runfolder import drc_compare
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            home = Path(folder)
            board, rules, design, classes, layer_plan = devobordo(home)
            result = bundle.escape(board, "U1", rules, design, classes=classes, layer_plan=layer_plan)
            self.assertEqual(len(result["served"]), 43)
            out = home / "out"
            out.mkdir()
            (out / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
            kicad.copy_project_context(home / "work", out, "devboard")
            written = board.save(out / "devboard.kicad_pcb")
            asked = drc_compare(out, "bundle", home / "work" / "devboard.kicad_pcb", written)
            self.assertEqual((asked["ok"], asked["added"]), (True, {}), asked)
            self.assertEqual(asked["unconnected"][0], asked["unconnected"][1])            # a bundle joins nothing by itself


if __name__ == "__main__":
    unittest.main()
