"""
The judge's word on the placed board BEFORE the last stage (pcbx.place.run._prejudge) and what `pcbx all` ends with -
task B-510, IN FORCE WITHOUT A SWITCH (the owner's order of 2026-12-03 19:46, D-310; until then behind a switch of the
improvement loop whose id is gone from pcbx/): THE LAST STAGE ALWAYS STARTS FROM AN ACCEPTED BOARD, AND A RUN THAT HAS
HAD AN ACCEPTED PLACED BOARD NEVER ENDS WITHOUT A BOARD.

  * `_named_fills`: the supply planes and regions a refusal by HR-SI-08 names in its text;
  * `_fill_suspects`: the placed parts whose PLACE may break such a fill - a pour keep-out of the part on it, drilled
    pads between two pieces of it (narrow); any other part with a pad or keep-out on it (wide). Geometry only;
  * `_prejudge` with a judge that follows a script (the placer's bookkeeping is what is tested, not the judge; KiCad
    only moves the parts): where a refusal that only the place of a part can answer is left, parts are taken back to
    where the input has them - first the ones the finding points at, in the end all - until the judge accepts, each
    step judged, at most LAST_RESORT_ANSWERS steps; the parts are named in the notes that go into run.json and count
    as not placed; an anchor and a part with many pads are taken back only there. A board the judge accepts, or
    refuses for what copper answers, is judged as often as before and no part leaves it (accept (5)). A run whose
    parts the last resort took back does not end with exit 0, whatever the last stage closes (accept (3), D-204);
  * `_the_accepted_board_instead` and `_stage` with a real pcbx.run.Run, a judge that follows a script and a last
    stage that stands in (clause (2) by its letter, D-300): the placed board was ACCEPTED with a manual spoke, the last
    stage takes that spoke off with everything else and ends on a board the judge refuses - the run publishes the
    placed board as it was accepted, with its spoke, exit 1, through `Run.finish()` and without a second judgement;
    the open rows are those of that board; a candidate the judge accepts is left alone, byte for byte; a candidate no
    verdict is kept for is judged once, as finish() would; an error leaves the run as the last stage left it.

Task B-511, behind pcbx.improve.on("L-735"), off by default: A PAD THE COPPER OF THE BLOCKS STARVES NEWLY - told by its
NAME against the input, never by how many there are - is answered on the accepted placed board.

  * `_starved_names`: (pad name, layer) of every starved thermal relief a DRC report names;
  * `_island`, `_stitch_place`, `_island_closers`: the piece of the pour a pad's spokes end on, where a stitching via of
    the pad's net joins it to the net's fill on another layer, and the copper of the blocks that closes it. Geometry;
  * `_prejudge` with a scripted judge: a stitching via (of the size rules.json gives, else the net's smallest), else the
    copper of the blocks along the island taken off, a manual spoke for a pad without an island; judged once more, kept
    only if FEWER pads are newly starved and the judge still accepts - else the board as it was accepted, and no row of
    deviations.csv; a second answer for a pad is another kind; no answer where no judgement is left for it; an error
    in reading the pads never costs the board; without the switch, or without a new pad, nothing moves.
"""
import json
import os
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import Point, box

from pcbx import improve, kicad
from pcbx.board import Board
from pcbx.place import run as run_module
from pcbx.project import Project
from pcbx.run import Run, sha256_of

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
OUT = ROOT / "pcbx" / "_runs" / "c" / "prejudge_test"
REFUSED = {"ok": False, "breaks": [{"rule": "HR-SI-08", "detail": "1 finding(s) on the supply regions and planes of the inner "
                                                                   "layers: plane +5V @ In2.Cu: pieces 1 -> 3"}]}
ACCEPTED = {"ok": True, "breaks": []}


class TestNamedFills(unittest.TestCase):
    def test_the_fills_a_refusal_names(self):
        breaks = [
            {"rule": "HR-SI-08", "detail": "4 finding(s) on the supply regions and planes of the inner layers: plane VDD @ In2.Cu: "
                                           "pieces 1 -> 2; plane VDD @ In4.Cu: pieces 1 -> 2; plane VDD @ In2.Cu: cut - 12.32 mm2 "
                                           "of its fill is gone outside the antipads of the run's vias of other nets"},
            {"rule": "HR-SI-05", "detail": "1 sensitive part(s) placed nearer than 3 mm to switching copper: plane X @ In9.Cu"},
            {"rule": "HR-SI-08", "detail": "1 finding(s): region /current sensing/U @ In1.Cu: gone"},
        ]
        self.assertEqual(run_module._named_fills(breaks),
                         [("VDD", "In2.Cu"), ("VDD", "In4.Cu"), ("/current sensing/U", "In1.Cu")])
        self.assertEqual(run_module._named_fills([{"rule": "HR-OUT-03", "detail": "starved_thermal 0 -> 1"}]), [])
        self.assertEqual(run_module._named_fills([]), [])


def pad(net: str, shape, layers=("F.Cu", "In2.Cu", "B.Cu")):
    return SimpleNamespace(net=net, copper_layers=list(layers), polygon=lambda layer, shape=shape: shape)


def part(ref: str, *pads):
    return SimpleNamespace(ref=ref, pads=list(pads))


def zone(net: str, outline, pieces, layers=("In2.Cu",)):
    from shapely.ops import unary_union
    return SimpleNamespace(net=net, layers=list(layers), outline=outline, clearance=0.2, min_thickness=0.25,
                           fill=lambda layer, pieces=pieces: unary_union(pieces))


def keepout(ref: str, outline, pour: bool = True, layers=("F.Cu", "In2.Cu", "B.Cu")):
    return SimpleNamespace(footprint=ref, keepout={"copperpour": "not_allowed" if pour else "allowed", "tracks": "not_allowed"},
                           active_layers=list(layers), outline=outline)


class TestFillSuspects(unittest.TestCase):
    """A plane of +5V on In2.Cu, 40 x 20 mm, that KiCad filled in two pieces: a gap of 1.2 mm at x = 20."""

    def board(self, footprints, keepouts=()):
        plane = zone("+5V", box(0, 0, 40, 20), [box(0, 0, 19.4, 20), box(20.6, 0, 40, 20)])
        other = zone("GND", box(0, 0, 40, 20), [box(0, 0, 40, 20)], layers=("In1.Cu",))
        return SimpleNamespace(copper_zones=[plane, other], keepouts=list(keepouts), footprints=list(footprints))

    def test_the_parts_between_two_pieces_and_the_parts_on_the_fill(self):
        wall = part("J1", *[pad("/D%d" % number, box(19.6, y, 20.4, y + 0.8)) for number, y in enumerate((2.0, 4.5, 7.0))])
        on_it = part("J2", pad("/A", box(5.0, 5.0, 6.0, 6.0)), pad("/B", box(5.0, 8.0, 6.0, 9.0)))
        its_own = part("C1", pad("+5V", box(30.0, 5.0, 31.0, 6.0)))            # a pad of the plane's own net takes nothing
        beside = part("R1", pad("/A", box(50.0, 5.0, 51.0, 6.0)))              # outside the outline
        surface = part("R2", pad("/A", box(10.0, 10.0, 11.0, 11.0), layers=("F.Cu",)))      # no copper on that layer
        not_moved = part("J9", pad("/E", box(19.6, 12.0, 20.4, 12.8)))
        board = self.board([wall, on_it, its_own, beside, surface, not_moved])
        narrow, wide = run_module._fill_suspects(board, ["J1", "J2", "C1", "R1", "R2"], [("+5V", "In2.Cu")])
        self.assertEqual((narrow, wide), (["J1"], ["J2"]))
        # a fill the board has no zone for, and no fill named: nobody
        self.assertEqual(run_module._fill_suspects(board, ["J1", "J2"], [("+3V3", "In2.Cu")]), ([], []))
        self.assertEqual(run_module._fill_suspects(board, ["J1", "J2"], []), ([], []))

    def test_a_pour_keepout_of_a_part_on_the_fill(self):
        module = part("U1", pad("/ANT", box(30.0, 2.0, 30.5, 2.5), layers=("F.Cu",)))
        clear = part("U2", pad("/X", box(60.0, 2.0, 60.5, 2.5), layers=("F.Cu",)))
        tracks_only = part("U3", pad("/Y", box(8.0, 2.0, 8.5, 2.5), layers=("F.Cu",)))
        board = self.board([module, clear, tracks_only],
                           keepouts=[keepout("U1", box(28.0, 0.0, 36.0, 6.0)),            # 48 mm2 of the plane under it
                                     keepout("U2", box(58.0, 0.0, 66.0, 6.0)),            # beside the plane
                                     keepout("U3", box(6.0, 0.0, 12.0, 6.0), pour=False)])   # allows the pour
        narrow, wide = run_module._fill_suspects(board, ["U1", "U2", "U3"], [("+5V", "In2.Cu")])
        self.assertEqual((narrow, wide), (["U1"], []))
        # a keep-out that does not hold that layer takes nothing of its fill
        board = self.board([module], keepouts=[keepout("U1", box(28.0, 0.0, 36.0, 6.0), layers=("F.Cu",))])
        self.assertEqual(run_module._fill_suspects(board, ["U1"], [("+5V", "In2.Cu")]), ([], []))


class Scripted:
    """What `_prejudge` asks of a run, with a judge that follows a script: the verdicts in their order, then accepted."""

    def __init__(self, project: Project, folder: Path, verdicts):
        self.project, self.folder = project, folder
        self.verdicts = list(verdicts)
        self.lines, self.deviations, self.asked = [], [], []

    def scratch(self, name: str) -> Path:
        path = self.folder / "scratch" / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def time_left(self):
        return None

    def log(self, text: str) -> None:
        self.lines.append(text)

    def deviation(self, *arguments, **named) -> None:
        self.deviations.append((arguments, named))

    def judge(self, board_path, new_items=None, moved_parts=(), classes=None, currents=None, profile=None):
        self.asked.append({"board": Path(board_path), "moved": list(moved_parts)})
        return dict(self.verdicts.pop(0)) if self.verdicts else dict(ACCEPTED)

class Timed(Scripted):
    """... and with a time limit: what is left of it, call by call (then plenty)."""

    def __init__(self, project: Project, folder: Path, verdicts, left):
        super().__init__(project, folder, verdicts)
        self.left = list(left)

    def time_left(self):
        return self.left.pop(0) if self.left else 1000.0



class TestTheLastResort(unittest.TestCase):
    """The fixture place_loop with five of its parts on the board (KiCad moves them): the controller U1 - the anchor
    of its block, 8 pads -, two of its capacitors, the regulator U2 and a resistor. No copper of the blocks."""

    PLACES = {"U1": (130.0, 120.0), "C2": (124.0, 118.0), "C3": (124.0, 122.0), "U2": (145.0, 112.0), "R1": (112.0, 130.0)}

    @classmethod
    def setUpClass(cls):
        shutil.rmtree(OUT, ignore_errors=True)
        cls.input = Project.open(FIXTURE).copy_to(OUT / "input")
        cls.origin = {fp.ref: fp.pose for fp in cls.input.board().footprints}
        board = Board.load(cls.input.pcb_path)
        for ref, (x, y) in cls.PLACES.items():
            board.move_footprint(ref, x, y)
        kicad.copy_project_context(cls.input.dir, OUT / "placed", cls.input.name)
        cls.placed = board.save(OUT / "placed" / cls.input.pcb_path.name, apply_moves=True)

    def ask(self, name: str, verdicts, keep=("U1", "U2")):
        run = Scripted(self.input, OUT / name, verdicts)
        with mock.patch("pcbx.gate.before_state", side_effect=OSError("no judge in this test")):
            board, laid, moved, notes = run_module._prejudge(run, self.input, self.placed, {"tracks": [], "vias": []},
                                                             sorted(self.PLACES), {"nets": {}}, {}, "jlcpcb", keep=keep)
        return run, Path(board), laid, moved, notes

    def poses(self, path: Path) -> dict:
        return {fp.ref: fp.pose for fp in Board.load(path).footprints}

    def test_parts_are_taken_back_until_the_judge_accepts(self):
        # no part is named, no fill of the judged board is at hand: the first two steps find nobody, the third takes all
        run, board, _laid, moved, notes = self.ask("all", [REFUSED])
        self.assertEqual(len(run.asked), 2)
        self.assertEqual(run.asked[1]["moved"], [])                          # the judge is told that nothing stands moved
        self.assertIs(notes["accepted"], True)
        self.assertEqual(moved, [])
        self.assertEqual([(entry["step"], sorted(entry["parts"])) for entry in notes["last_resort"]], [(3, sorted(self.PLACES))])
        self.assertEqual(sorted(entry["ref"] for entry in notes["parts_taken_back"]), sorted(self.PLACES))
        self.assertTrue(all(entry.get("last_resort") for entry in notes["parts_taken_back"]))
        said = [line for line in run.lines if "THE LAST RESORT, step 3 of 3" in line]
        self.assertEqual(len(said), 1, run.lines)
        self.assertIn("5 part(s) - ALL that still stood - taken back to their place in the input", said[0])
        self.assertTrue(any(line.startswith("the judge accepts the placed board") for line in run.lines), run.lines)
        self.assertEqual(len(run.deviations), 5)                             # one row of deviations.csv per part
        back = self.poses(board)                                             # the board the last stage starts from
        for ref in self.PLACES:
            for have, want in zip(back[ref][:3], self.origin[ref][:3]):
                self.assertAlmostEqual(have, want, places=3, msg=ref)
        json.dumps(notes)                                                    # the notes go into run.json as they are

    def test_the_part_the_judge_blames_goes_first_whatever_its_size(self):
        blamed = {"ok": False, "breaks": [{"rule": "HR-SI-05", "detail": "1 sensitive part(s) placed nearer than 3 mm to switching "
                                                                          "copper: U1 - USB copper: 2.07 mm", "parts": ["U1"]}]}
        # the answer before it (step 4, with its bounds) never takes the anchor of a block back - the last resort does
        run, board, _laid, moved, notes = self.ask("blamed", [blamed])
        self.assertEqual([entry["ref"] for entry in notes["anchors_not_taken_back"]], ["U1"])
        self.assertEqual(len(run.asked), 2)
        self.assertIs(notes["accepted"], True)
        self.assertEqual(moved, sorted(set(self.PLACES) - {"U1"}))          # the other four stand
        self.assertEqual([(entry["step"], entry["parts"]) for entry in notes["last_resort"]], [(1, ["U1"])])
        self.assertTrue(any("THE LAST RESORT, step 1 of 3: 1 part(s) whose place the finding points at" in line
                            for line in run.lines), run.lines)
        back = self.poses(board)
        self.assertAlmostEqual(back["U1"][0], self.origin["U1"][0], places=3)
        self.assertEqual(back["C2"][:2], self.PLACES["C2"])

    def test_the_steps_are_bounded_and_every_one_is_judged(self):
        # the judge refuses whatever is done: one step can act here (all parts) - after it nothing is left to take back
        run, _board, _laid, moved, notes = self.ask("never", [REFUSED] * 20)
        self.assertEqual(moved, [])
        self.assertIs(notes["accepted"], False)
        self.assertEqual(len(notes["last_resort"]), 1)
        self.assertEqual(len(run.asked), 2)                                  # the board as it stood, and with all parts back
        self.assertLessEqual(len(run.asked), run_module.PREJUDGE_ROUNDS + run_module.LAST_RESORT_ANSWERS + 1)
        self.assertTrue(any("nothing here can answer it" in line for line in run.lines), run.lines)

    def test_the_parts_at_the_named_fill_go_before_all_the_others(self):
        # the judged board as KiCad filled it is at hand (here: any board file) and the geometry names C2 for the fill
        refused = dict(REFUSED, after_filled_board=str(self.placed))
        with mock.patch.object(run_module, "_fill_suspects", return_value=(["C2"], ["C3", "R1"])) as suspects:
            run, _board, _laid, moved, notes = self.ask("fill", [refused, refused])
        self.assertEqual(suspects.call_args_list[0].args[2], [("+5V", "In2.Cu")])
        self.assertEqual([(entry["step"], entry["parts"]) for entry in notes["last_resort"]], [(1, ["C2"]), (2, ["C3", "R1"])])
        self.assertEqual((moved, notes["accepted"], len(run.asked)), (["U1", "U2"], True, 3))

    def test_a_refusal_copper_can_answer_is_left_to_the_last_stage(self):
        # more findings of KiCad's or more open connections than the input has - and nothing else: the last stage lays
        # the copper that answers them (a spoke, a route). No part leaves the board for it
        for name, verdict in (("drc", {"ok": False, "breaks": [{"rule": "HR-OUT-03", "detail": "1 violation type(s) with more DRC "
                                                                                             "errors than in the input: starved_thermal 0 -> 1"}]}),
                              ("opens", {"ok": False, "breaks": [{"rule": "HR-OUT-02", "detail": "1 net(s) with more open connections "
                                                                                               "than in the input: GND 7 -> 10",
                                                                  "parts": ["U1"]}]})):
            run, _board, _laid, moved, notes = self.ask(f"copper_{name}", [verdict, verdict])
            self.assertEqual((len(run.asked), moved, notes["last_resort"], notes["accepted"]),
                             (1, sorted(self.PLACES), [], False), name)
            self.assertTrue(any("nothing here can answer it: the board goes on as it is" in line for line in run.lines), run.lines)
        self.assertTrue(run_module._placement_alone(REFUSED["breaks"]))
        self.assertTrue(run_module._placement_alone([{"rule": "HR-SI-05", "detail": "...", "parts": ["Y2"]}]))
        self.assertFalse(run_module._placement_alone([{"rule": "HR-SI-05", "detail": "no part is named"}]))
        self.assertFalse(run_module._placement_alone([]))

    def test_it_acts_only_where_the_board_would_go_on_refused_for_its_placement_and_no_switch_is_asked(self):
        """Accept (5): it cannot move a row that publishes a board today. A placed board the judge accepts is judged
        once and stands as it is; a refusal that copper can answer goes on as before, refused, after one judgement;
        only a refusal that the place of a part alone can answer takes parts back. And B-510 is in force WITHOUT a
        switch (D-310): with nothing kept and nothing tried no switch of the improvement loop is asked on the way,
        and the id it had is gone from the module."""
        from pcbx import improve
        copper = {"ok": False, "breaks": [{"rule": "HR-OUT-03", "detail": "1 violation type(s) with more DRC errors than "
                                                                          "in the input: starved_thermal 0 -> 1"}]}
        nothing = OUT / "nothing_kept.yaml"
        nothing.parent.mkdir(parents=True, exist_ok=True)
        nothing.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"PCBX_TRY": "", "PCBX_IMPROVEMENTS_FILE": str(nothing)}), mock.patch.object(improve, "_used", []):
            run, board, _laid, moved, notes = self.ask("asked_accepted", [])
            self.assertEqual((len(run.asked), notes["accepted"], moved), (1, True, sorted(self.PLACES)))
            self.assertEqual((notes["parts_taken_back"], notes["last_resort"]), ([], []))
            self.assertEqual(board, run.asked[0]["board"])                      # the file the judge was asked about
            run, _board, _laid, moved, notes = self.ask("asked_copper", [copper, copper])
            self.assertEqual((len(run.asked), notes["accepted"], moved), (1, False, sorted(self.PLACES)))
            self.assertEqual((notes["parts_taken_back"], notes["last_resort"]), ([], []))
            self.assertEqual(improve.used(), [])
            run, _board, _laid, moved, notes = self.ask("asked_place", [REFUSED])
            self.assertEqual((notes["accepted"], moved), (True, []))
            self.assertEqual(improve.used(), [])                                # the last resort asked no switch
        gone = "L-" + "729"
        self.assertNotIn(gone, Path(run_module.__file__).read_text(encoding="utf-8"))
        self.assertFalse(hasattr(run_module, "ACCEPTED_FIRST"))


def starved_finding(pad_uuid: str, ref: str, number: str, net: str, island: bool = True, layer: str = "F.Cu") -> dict:
    """One `starved_thermal` error as KiCad's DRC report words it."""
    return {"type": "starved_thermal", "severity": "error",
            "description": f"Thermal relief connection to zone incomplete (layer {layer}"
                           + ("; 3 spokes connected to isolated island)" if island else "; 1 spoke)"),
            "items": [{"description": f"Zone [{net}] on {layer}", "uuid": "00000000-0000-0000-0000-00000000f111"},
                      {"description": f"PTH pad {number} [{net}] of {ref}", "uuid": pad_uuid}]}


class TestStarvedByName(unittest.TestCase):
    """L-735 (task B-511): which pad is starved NEWLY is told by the pad's name - the gate counts per type."""

    def test_the_pads_a_report_names(self):
        board = Board.load(FIXTURE)
        pads = {pad.name: (pad.node.value("uuid", "") or pad.node.value("tstamp", "")) for fp in board.footprints for pad in fp.pads}
        first, second = "C2.1", "R1.1"
        report = {"violations": [starved_finding(pads[first], "C2", "1", "+3V3"),
                                 starved_finding(pads[second], "R1", "1", "/A", island=False),
                                 {"type": "clearance", "severity": "error", "description": "x", "items": []},
                                 dict(starved_finding(pads[first], "C2", "1", "+3V3"), severity="warning"),
                                 dict(starved_finding(pads[second], "R1", "1", "/A"), excluded=True)]}
        found = run_module._starved_names(report, board)
        self.assertEqual(sorted(found), [(first, "F.Cu"), (second, "F.Cu")])
        self.assertIn("isolated island", found[(first, "F.Cu")]["description"])
        self.assertEqual(run_module._starved_names({"violations": []}, board), {})
        self.assertEqual(run_module._starved_names({}, board), {})
        # a report without one asks nothing of the board (this is read on every accepted board, the switch on or off)
        self.assertEqual(run_module._starved_names({"violations": [{"type": "clearance", "severity": "error", "items": []}]}, None), {})


def island_board(mate_on_the_back: bool = True, back_fill=None):
    """A ground pad at (10, 10) on F.Cu whose spokes end on a piece of the pour 6 x 4 mm; the rest of the F.Cu pour lies
    2 mm to the right; the B.Cu pour covers everything and holds another ground pad (so it is joined to the net)."""
    the_pad = pad("GND", box(9.5, 9.5, 10.5, 10.5), layers=("F.Cu", "B.Cu"))
    the_pad.name = "J1.2"
    mate = pad("GND", box(30.0, 9.5, 31.0, 10.5), layers=("B.Cu",) if mate_on_the_back else ("In9.Cu",))
    mate.name = "C9.2"
    front = zone("GND", box(0, 0, 40, 20), [box(8.0, 8.0, 14.0, 12.0), box(16.0, 0.0, 40.0, 20.0)], layers=("F.Cu",))
    back = zone("GND", box(0, 0, 40, 20), [back_fill if back_fill is not None else box(0.0, 0.0, 40.0, 20.0)], layers=("B.Cu",))
    for entry in (front, back):
        entry.uuid = "zone-" + entry.layers[0]
    board = SimpleNamespace(copper_zones=[front, back], tracks=[], vias=[], footprints=[part("J1", the_pad), part("C9", mate)],
                            net_pads=lambda: {"GND": [the_pad, mate]})
    return board, the_pad


class Checked:
    """The router's exact check, standing in: it refuses a via whose centre lies in `closed`."""

    def __init__(self, closed=None):
        self.closed, self.asked = closed, []

    def clean(self, candidates):
        self.asked += [candidate["at"] for candidate in candidates]
        return all(candidate["kind"] == "via" and (self.closed is None or not self.closed.contains(Point(candidate["at"])))
                   for candidate in candidates)


class TestStitchingVia(unittest.TestCase):
    """L-735: where a via of the pad's net joins the island its spokes end on to the net - geometry and the exact check."""

    def test_the_via_lies_on_the_island_and_on_the_fill_of_another_layer(self):
        board, the_pad = island_board()
        zones, island, rest = run_module._island(board, the_pad, "F.Cu")
        self.assertEqual((len(zones), island.bounds, rest.bounds), (1, (8.0, 8.0, 14.0, 12.0), (16.0, 0.0, 40.0, 20.0)))
        place = run_module._stitch_place(board, Checked(), the_pad, "F.Cu", None, 0.6, 0.3)
        self.assertIsNotNone(place)
        self.assertTrue(island.buffer(-0.3 + 1e-6).contains(Point(place)), place)       # the whole via on the island's copper
        self.assertGreaterEqual(Point(place).distance(the_pad.polygon("F.Cu")), 0.3 - 1e-6)           # the via does not touch the pad
        self.assertEqual(place, run_module._stitch_place(board, Checked(), the_pad, "F.Cu", None, 0.6, 0.3))      # the same place every time
        self.assertEqual(place[1], 10.0)                                               # the middle of the room first
        # the exact check has the last word: a place it refuses is passed over
        checked = Checked(closed=box(8.0, 8.0, 13.0, 12.0))
        place = run_module._stitch_place(board, checked, the_pad, "F.Cu", None, 0.6, 0.3)
        self.assertGreaterEqual(place[0], 13.0)                                        # outside what the check closes
        self.assertGreater(len(checked.asked), 1)
        self.assertIsNone(run_module._stitch_place(board, Checked(closed=box(0, 0, 40, 20)), the_pad, "F.Cu", None, 0.6, 0.3))

    def test_the_layers_a_via_joins(self):
        board, the_pad = island_board()
        board.copper_layers = ["F.Cu", "In1.Cu", "B.Cu"]
        self.assertEqual(run_module._fill_layers_at(board, "GND", (11.0, 10.0)), ["F.Cu", "B.Cu"])      # the island and the back
        self.assertEqual(run_module._fill_layers_at(board, "GND", (15.0, 10.0)), ["B.Cu"])              # between the two pieces
        self.assertEqual(run_module._fill_layers_at(board, "+3V3", (11.0, 10.0)), [])

    def test_no_via_where_it_would_join_nothing(self):
        # the pour of the other layer holds no other pad and no via of the net: two islands joined are still an island
        board, the_pad = island_board(mate_on_the_back=False)
        self.assertIsNone(run_module._stitch_place(board, Checked(), the_pad, "F.Cu", None, 0.6, 0.3))
        # the other layer's pour does not reach under the island
        board, the_pad = island_board(back_fill=box(20.0, 0.0, 40.0, 20.0))
        self.assertIsNone(run_module._stitch_place(board, Checked(), the_pad, "F.Cu", None, 0.6, 0.3))
        # a via larger than the island is wide
        board, the_pad = island_board()
        self.assertIsNone(run_module._stitch_place(board, Checked(), the_pad, "F.Cu", None, 4.2, 2.0))
        # a pad that no piece of the pour touches has no island
        board, the_pad = island_board()
        far = pad("GND", box(1.0, 1.0, 2.0, 2.0), layers=("F.Cu",))
        far.name = "J1.9"
        self.assertEqual(run_module._island(board, far, "F.Cu")[1], None)
        self.assertIsNone(run_module._stitch_place(board, Checked(), far, "F.Cu", None, 0.6, 0.3))

    def test_the_copper_of_the_blocks_along_the_island(self):
        board, the_pad = island_board()

        def copper(uuid, net, shape, length, layers=("F.Cu",)):
            return SimpleNamespace(uuid=uuid, net=net, shape=shape, length=length, layers=list(layers))

        board.tracks = [copper("t1", "/A", box(14.2, 6.0, 14.4, 14.0), 8.0),          # along the right border, laid by the blocks
                        copper("t2", "/A", box(14.2, 14.0, 14.4, 18.0), 4.0),          # the same net, further on: not at the island
                        copper("t3", "/B", box(8.0, 12.2, 14.0, 12.4), 6.0),           # along the top border, of the INPUT
                        copper("t4", "+3V3", box(7.6, 8.0, 7.8, 12.0), 4.0),           # along the left border: a supply net
                        copper("t5", "/C", box(8.0, 7.6, 14.0, 7.8), 6.0, layers=("B.Cu",)),    # another layer
                        copper("t6", "GND", box(9.0, 12.0, 9.2, 13.0), 1.0)]           # the pad's own net
        board.vias = [copper("v1", "/D", box(14.3, 11.0, 14.9, 11.6), 0.0, layers=("F.Cu", "B.Cu"))]
        own = {"t1", "t2", "t4", "t5", "t6", "v1"}
        found = run_module._island_closers(board, the_pad, "F.Cu", None, own, supply=["+3V3", "GND"])
        self.assertEqual(found["island_mm2"], 24.0)
        self.assertEqual({net: (entry["items"], entry["mm"]) for net, entry in found["nets"].items()},
                         {"/A": (1, 8.0), "+3V3": (1, 4.0), "/D": (1, 0.0)})
        self.assertEqual(found["take"], ["/D", "/A"])                                  # the signal nets; the supply net stays
        only_supply = run_module._island_closers(board, the_pad, "F.Cu", None, {"t4"}, supply=["+3V3"])
        self.assertEqual(only_supply["take"], ["+3V3"])                                # ... unless nothing else lies there
        self.assertEqual(run_module._island_closers(board, the_pad, "F.Cu", None, set())["take"], [])


class TestNewlyStarvedPads(unittest.TestCase):
    """`_prejudge` with L-735 and a judge that follows a script: the input brings ONE starved pad (R1.1) and the placed
    board ONE other (C2.1, its spokes on an island) - the same count, which the gate lets pass. The geometry of the
    island is not what is tested here (`_stitch_place` is told where the via goes): the bookkeeping is."""

    PLACES = TestTheLastResort.PLACES
    SWITCH = {"PCBX_TRY": "L-735"}
    AT = (124.0, 116.0)

    @classmethod
    def setUpClass(cls):
        folder = OUT / "starved"
        shutil.rmtree(folder, ignore_errors=True)
        cls.input = Project.open(FIXTURE).copy_to(folder / "input")
        board = Board.load(cls.input.pcb_path)
        cls.uuid = {pad.name: (pad.node.value("uuid", "") or pad.node.value("tstamp", "")) for fp in board.footprints for pad in fp.pads}
        cls.net = {pad.name: pad.net for fp in board.footprints for pad in fp.pads}
        for ref, (x, y) in cls.PLACES.items():
            board.move_footprint(ref, x, y)
        kicad.copy_project_context(cls.input.dir, folder / "placed", cls.input.name)
        cls.placed = board.save(folder / "placed" / cls.input.pcb_path.name, apply_moves=True)
        cls.folder = folder

    def report(self, name: str, *pads, island: bool = True) -> str:
        path = self.folder / "reports" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        ref_of = {pad: pad.split(".") for pad in pads}
        path.write_text(json.dumps({"violations": [starved_finding(self.uuid[pad], ref_of[pad][0], ref_of[pad][1], self.net[pad], island)
                                                   for pad in pads]}), encoding="utf-8")
        return str(path)

    def verdict(self, name: str, *pads, ok: bool = True, island: bool = True) -> dict:
        return {"ok": ok, "breaks": [] if ok else list(REFUSED["breaks"]), "after_report": self.report(name, *pads, island=island),
                "after_filled_board": str(self.placed)}

    def ask(self, name: str, verdicts, input_pads=("R1.1",), place=AT, rules=None, run=None, places=None):
        run = run or Scripted(self.input, OUT / "starved" / name, verdicts)
        before = {"report": self.report(f"{name}_input", *input_pads)}
        stitch = {"return_value": place} if places is None else {"side_effect": list(places)}
        with mock.patch("pcbx.gate.before_state", return_value=before), \
                mock.patch.object(run_module, "_stitch_place", **stitch) as stitched:
            board, laid, moved, notes = run_module._prejudge(run, self.input, self.placed, {"tracks": [], "vias": []},
                                                             sorted(self.PLACES), {"nets": {}}, {}, "jlcpcb", keep=("U1", "U2"),
                                                             rules=rules)
        return run, Path(board), laid, moved, notes, stitched

    def test_a_pad_starved_newly_by_its_name_gets_a_stitching_via_and_the_board_is_judged_again(self):
        with mock.patch.dict(os.environ, self.SWITCH):
            run, board, laid, moved, notes, stitched = self.ask("via", [self.verdict("via_1", "C2.1"), self.verdict("via_2")])
        self.assertEqual(len(run.asked), 2)                                   # the placed board, and the board with the via
        self.assertEqual(stitched.call_count, 1)
        self.assertEqual((len(laid["vias"]), laid["tracks"], moved), (1, [], sorted(self.PLACES)))      # no part moves
        vias = Board.load(board).vias                                         # the board the last stage starts from
        self.assertEqual([(via.net, via.pos) for via in vias], [(self.net["C2.1"], self.AT)])
        self.assertEqual(str(vias[0].uuid), str(laid["vias"][0]))
        said = notes["starved_newly"]
        self.assertEqual((said["switch"], said["kept"], said["starved_on_the_input"], said["newly_starved_before"],
                          said["newly_starved_after"]), ("L-735", True, ["R1.1 on F.Cu"], ["C2.1 on F.Cu"], []))
        self.assertEqual([(row["pad"], row["answer"], row["kept"], row["island"], row["via"]["at"]) for row in said["pads"]],
                         [("C2.1", "a stitching via", True, True, list(self.AT))])
        copper = Board.load(board).copper_layers                                # run.json names the layers the via spans
        self.assertEqual(said["pads"][0]["via"]["layers"], list(copper))
        self.assertEqual(said["pads"][0]["via"]["on_the_fill_of"], [])           # (this fixture has no pour)
        self.assertIs(notes["accepted"], True)
        self.assertTrue(any("a stitching via of" in line and "the judge is asked once more" in line for line in run.lines), run.lines)
        self.assertTrue(any("answer 1 is kept - 1 pads were newly starved, 0 are now" in line for line in run.lines), run.lines)
        json.dumps(notes)                                                     # the notes go into run.json as they are
        text = run_module._starved_said(said)
        self.assertIn("C2.1 (", text)
        self.assertIn("a stitching via of", text)
        self.assertIn(f"mm, {copper[0]} - {copper[-1]}, into the island its spokes end on", text)
        self.assertIn("the answer is kept, 0 pad(s) are newly starved now", text)
        named = dict(said, pads=[dict(said["pads"][0], via=dict(said["pads"][0]["via"], on_the_fill_of=["F.Cu", "B.Cu"]))])
        self.assertIn("into the island its spokes end on, onto the net's fill on B.Cu", run_module._starved_said(named))

    def test_the_answer_is_kept_only_if_fewer_pads_are_newly_starved_and_the_judge_still_accepts(self):
        for name, second, why in (("same", self.verdict("same_2", "C2.1"), "1 pads are newly starved after it, 1 before"),
                                  ("refused", self.verdict("refused_2", ok=False), "the judge refuses the board after it")):
            with mock.patch.dict(os.environ, self.SWITCH):
                run, board, laid, moved, notes, _stitched = self.ask(name, [self.verdict(f"{name}_1", "C2.1"), second])
            self.assertEqual(len(run.asked), 2, name)
            self.assertEqual((laid, moved), ({"tracks": [], "vias": []}, sorted(self.PLACES)), name)
            self.assertEqual(board, run.asked[0]["board"], name)             # the board as the judge accepted it before
            self.assertEqual(Board.load(board).vias, [], name)
            said = notes["starved_newly"]
            self.assertIs(said["kept"], False, name)
            self.assertIn(why, said["why"], name)
            self.assertEqual([row["kept"] for row in said["pads"]], [False], name)
            self.assertIs(notes["accepted"], True, name)
            self.assertIn("the board stands as it was accepted before", run_module._starved_said(said))

    def test_without_the_switch_and_without_a_new_pad_nothing_moves_and_the_switch_is_not_asked(self):
        from pcbx import improve
        # without the switch: the accepted board goes on as it is - asked once, no note, no via
        run, board, laid, _moved, notes, stitched = self.ask("off", [self.verdict("off_1", "C2.1"), self.verdict("off_2")])
        self.assertEqual((len(run.asked), laid["vias"], stitched.call_count), (1, [], 0))
        self.assertNotIn("starved_newly", notes)
        self.assertEqual(board, run.asked[0]["board"])
        with mock.patch.dict(os.environ, self.SWITCH), mock.patch.object(improve, "_used", []):
            # the pad the input brings starved is not NEW, however it is counted: nothing is done and the switch is not asked
            run, _board, laid, _moved, notes, stitched = self.ask("old", [self.verdict("old_1", "R1.1")])
            self.assertEqual((len(run.asked), laid["vias"], stitched.call_count), (1, [], 0))
            self.assertNotIn("starved_newly", notes)
            self.assertNotIn("L-735", improve.used())
            # no starved pad at all: the same
            run, _board, _laid, _moved, notes, _stitched = self.ask("none", [self.verdict("none_1")])
            self.assertNotIn("starved_newly", notes)
            self.assertNotIn("L-735", improve.used())
            # a new one: now it is asked
            self.ask("new", [self.verdict("new_1", "C2.1"), self.verdict("new_2")])
            self.assertIn("L-735", improve.used())

    def test_where_no_via_fits_the_copper_of_the_blocks_that_closes_the_island_comes_off(self):
        # the placed board with two tracks the blocks laid: one closes the island (so says `_island_closers`), one does not
        board = Board.load(self.placed)
        net_a, net_b = [net for net in sorted(set(self.net.values())) if net and net != self.net["C2.1"]][:2]
        closing = board.add_track(net_a, "F.Cu", (120.0, 110.0), (128.0, 110.0), 0.2)
        other = board.add_track(net_b, "F.Cu", (120.0, 126.0), (128.0, 126.0), 0.2)
        kicad.copy_project_context(self.input.dir, self.folder / "with_copper", self.input.name)
        placed = board.save(self.folder / "with_copper" / self.input.pcb_path.name)
        run = Scripted(self.input, OUT / "starved" / "take_off", [dict(self.verdict("take_1", "C2.1"), after_filled_board=str(placed)),
                                                                  self.verdict("take_2")])
        closers = {"island_mm2": 5.0, "nets": {net_a: {"items": 1, "mm": 8.0, "uuids": [str(closing.uuid)]}}, "take": [net_a]}
        with mock.patch.dict(os.environ, self.SWITCH), \
                mock.patch("pcbx.gate.before_state", return_value={"report": self.report("take_input", "R1.1")}), \
                mock.patch.object(run_module, "_stitch_place", return_value=None), \
                mock.patch.object(run_module, "_island_closers", return_value=closers) as asked:
            result, laid, moved, notes = run_module._prejudge(run, self.input, placed, {"tracks": [closing.uuid, other.uuid], "vias": []},
                                                              sorted(self.PLACES), {"nets": {}}, {}, "jlcpcb", keep=("U1", "U2"))
        self.assertEqual(asked.call_count, 1)
        self.assertEqual((laid["tracks"], laid["vias"], moved), ([other.uuid], [], sorted(self.PLACES)))
        self.assertEqual([track.net for track in Board.load(result).tracks], [net_b])
        row = notes["starved_newly"]["pads"][0]
        self.assertEqual((row["answer"], row["kept"]), ("the copper of the blocks that closes its island taken off", True))
        self.assertEqual(row["taken_off"], {net_a: {"items": 1, "mm": 8.0, "closed_again_by_the_last_stage": None}})
        self.assertEqual(len(run.deviations), 1)                              # one row of deviations.csv per net taken off
        # after the last stage: whether it closed the connection again - /A is not among the open nets of the run
        texts = []
        after = SimpleNamespace(_connections={"nets_open": [net_b, "another net"]}, report=SimpleNamespace(text=texts.append))
        run_module._starved_after_the_last_stage(after, notes)
        self.assertIs(row["taken_off"][net_a]["closed_again_by_the_last_stage"], True)
        self.assertIn(f"{net_a} (C2.1): closed again", texts[0])
        self.assertIn("closed again by the last stage", run_module._starved_said(notes["starved_newly"]))

    def test_a_newly_starved_pad_without_an_island_gets_a_manual_spoke(self):
        spoke = {"how": "a spoke of its own", "to": None,
                 "pieces": [{"net": self.net["C2.1"], "layer": "F.Cu", "start": (124.0, 118.0), "end": (124.0, 116.5), "width": 0.2}]}
        with mock.patch.dict(os.environ, self.SWITCH), mock.patch("pcbx.place.mend.Spokes.mend", return_value=spoke):
            run, board, laid, _moved, notes, stitched = self.ask("spoke", [self.verdict("spoke_1", "C2.1", island=False),
                                                                           self.verdict("spoke_2")])
        self.assertEqual((stitched.call_count, len(laid["tracks"]), laid["vias"]), (0, 1, []))
        self.assertEqual([(entry["pad"], entry["how"]) for entry in notes["manual_spokes"]], [("C2.1", "a spoke of its own")])
        row = notes["starved_newly"]["pads"][0]
        self.assertEqual((row["island"], row["answer"], row["kept"]), (False, "a manual spoke (a spoke of its own)", True))
        self.assertEqual(len(Board.load(board).tracks), 1)

    def test_the_last_resort_and_the_newly_starved_pads_together(self):
        # the last resort takes the parts back until the judge accepts; on that accepted board L-735 answers the newly
        # starved pad
        with mock.patch.dict(os.environ, self.SWITCH):
            run, board, laid, moved, notes, stitched = self.ask("both", [REFUSED, self.verdict("both_2", "R1.2"), self.verdict("both_3")],
                                                                input_pads=("C3.1",))
        self.assertEqual(len(run.asked), 3)
        self.assertEqual((moved, [entry["step"] for entry in notes["last_resort"]]), ([], [3]))
        self.assertEqual((stitched.call_count, len(laid["vias"]), notes["starved_newly"]["kept"]), (1, 1, True))
        self.assertIs(notes["accepted"], True)
        self.assertEqual(len(Board.load(board).vias), 1)

    def with_copper(self, name: str):
        """The placed board with two tracks the blocks laid, as a file of its own -> (path, the two tracks, their nets)."""
        board = Board.load(self.placed)
        net_a, net_b = [net for net in sorted(set(self.net.values())) if net and net not in (self.net["C2.1"], self.net["R1.2"])][:2]
        closing = board.add_track(net_a, "F.Cu", (120.0, 110.0), (128.0, 110.0), 0.2)
        other = board.add_track(net_b, "F.Cu", (120.0, 126.0), (128.0, 126.0), 0.2)
        kicad.copy_project_context(self.input.dir, self.folder / name, self.input.name)
        return board.save(self.folder / name / self.input.pcb_path.name), closing, other, net_a, net_b

    def test_no_row_of_deviations_for_an_answer_that_is_not_kept(self):
        # the copper comes off, the pad is starved all the same: the board stands as it was accepted - with that copper -
        # and deviations.csv does not say it was taken off
        placed, closing, other, net_a, _net_b = self.with_copper("not_kept")
        run = Scripted(self.input, OUT / "starved" / "not_kept", [dict(self.verdict("not_kept_1", "C2.1"), after_filled_board=str(placed)),
                                                                   self.verdict("not_kept_2", "C2.1")])
        closers = {"island_mm2": 5.0, "nets": {net_a: {"items": 1, "mm": 8.0, "uuids": [str(closing.uuid)]}}, "take": [net_a]}
        with mock.patch.dict(os.environ, self.SWITCH), \
                mock.patch("pcbx.gate.before_state", return_value={"report": self.report("not_kept_input", "R1.1")}), \
                mock.patch.object(run_module, "_stitch_place", return_value=None), \
                mock.patch.object(run_module, "_island_closers", return_value=closers):
            result, laid, _moved, notes = run_module._prejudge(run, self.input, placed, {"tracks": [closing.uuid, other.uuid], "vias": []},
                                                               sorted(self.PLACES), {"nets": {}}, {}, "jlcpcb", keep=("U1", "U2"))
        self.assertEqual(len(run.asked), 2)
        self.assertEqual(run.deviations, [])
        self.assertEqual(laid, {"tracks": [closing.uuid, other.uuid], "vias": []})
        self.assertEqual(Path(result), run.asked[0]["board"])
        self.assertEqual(len(Board.load(result).tracks), 2)
        said = notes["starved_newly"]
        self.assertEqual((said["kept"], said["answers_judged"], [row["kept"] for row in said["pads"]]), (False, 1, [False]))

    def test_where_the_via_of_the_net_finds_no_room_its_smallest_is_tried(self):
        rules = {"nets": {self.net["C2.1"]: {"via": {"diameter": 0.8, "drill": 0.4, "count": 1,
                                                       "smallest": {"diameter": 0.5, "drill": 0.3}}}}}
        with mock.patch.dict(os.environ, self.SWITCH):
            _run, board, laid, _moved, notes, stitched = self.ask("smallest", [self.verdict("smallest_1", "C2.1"), self.verdict("smallest_2")],
                                                                  rules=rules, places=[None, self.AT])
        self.assertEqual([tuple(call.args[-2:]) for call in stitched.call_args_list], [(0.8, 0.4), (0.5, 0.3)])
        row = notes["starved_newly"]["pads"][0]
        self.assertEqual((row["answer"], row["via"]["size_mm"], row["via"]["drill_mm"], row["kept"]), ("a stitching via", 0.5, 0.3, True))
        self.assertEqual([(via.size, via.drill) for via in Board.load(board).vias], [(0.5, 0.3)])
        self.assertEqual(len(laid["vias"]), 1)
        # the size of rules.json where it fits - and the same size twice is asked once
        same = {"nets": {self.net["C2.1"]: {"via": {"diameter": 0.6, "drill": 0.3, "smallest": {"diameter": 0.6, "drill": 0.3}}}}}
        with mock.patch.dict(os.environ, self.SWITCH), mock.patch.object(run_module, "_island_closers",
                                                                         return_value={"island_mm2": 1.0, "nets": {}, "take": []}):
            _run, _board, laid, _moved, notes, stitched = self.ask("same_size", [self.verdict("same_size_1", "C2.1")], rules=same, places=[None])
        self.assertEqual((stitched.call_count, laid["vias"]), (1, []))
        self.assertIn("none: no room for a stitching via", notes["starved_newly"]["pads"][0]["answer"])
        self.assertIn("No answer was judged - nothing was found to do for them", run_module._starved_said(notes["starved_newly"]))

    def test_a_pad_that_is_starved_still_with_its_via_gets_another_kind_of_answer(self):
        # two pads are newly starved and both get a via; one of them is starved still - fewer than before, so the answer is
        # kept - and its SECOND answer is not a second via: the copper of the blocks along its island comes off, and
        # the via that did not help goes with it
        placed, closing, other, net_a, _net_b = self.with_copper("second")
        run = Scripted(self.input, OUT / "starved" / "second", [dict(self.verdict("second_1", "C2.1", "R1.2"), after_filled_board=str(placed)),
                                                                 dict(self.verdict("second_2", "C2.1"), after_filled_board=str(placed)),
                                                                 self.verdict("second_3")])
        closers = {"island_mm2": 5.0, "nets": {net_a: {"items": 1, "mm": 8.0, "uuids": [str(closing.uuid)]}}, "take": [net_a]}
        with mock.patch.dict(os.environ, self.SWITCH), \
                mock.patch("pcbx.gate.before_state", return_value={"report": self.report("second_input", "R1.1")}), \
                mock.patch.object(run_module, "_stitch_place", side_effect=[(124.0, 116.0), (112.0, 128.0)]) as stitched, \
                mock.patch.object(run_module, "_island_closers", return_value=closers) as asked:
            result, laid, _moved, notes = run_module._prejudge(run, self.input, placed, {"tracks": [closing.uuid, other.uuid], "vias": []},
                                                               sorted(self.PLACES), {"nets": {}}, {}, "jlcpcb", keep=("U1", "U2"))
        self.assertEqual((len(run.asked), stitched.call_count, asked.call_count), (3, 2, 1))        # no second via is looked for
        self.assertEqual((laid["tracks"], len(laid["vias"])), ([other.uuid], 1))
        stands = Board.load(result)
        self.assertEqual([(via.net, via.pos) for via in stands.vias], [(self.net["R1.2"], (112.0, 128.0))])     # C2.1's went again
        self.assertEqual([track.net for track in stands.tracks], [other.net])
        said = notes["starved_newly"]
        self.assertEqual((said["kept"], said["answers_judged"], said["newly_starved_after"], said["why"]), (True, 2, [], ""))
        self.assertEqual([(row["pad"], row["round"], row["answer"], row["kept"]) for row in said["pads"]],
                         [("C2.1", 1, "a stitching via", True), ("R1.2", 1, "a stitching via", True),
                          ("C2.1", 2, "the copper of the blocks that closes its island taken off", True)])
        self.assertIn("taken off again", said["pads"][2]["the_via_of_the_answer_before"])
        self.assertEqual(list(said["pads"][2]["taken_off"]), [net_a])              # the pad's own via is not copper that closed it
        self.assertEqual(len(run.deviations), 1)
        self.assertIn("the via of the answer before taken off again", run_module._starved_said(said))

    def test_an_error_in_reading_the_pads_never_costs_the_board(self):
        # which pads are newly starved is read on every accepted board, the switch on or off
        for name, switch in (("error_off", {}), ("error_on", self.SWITCH)):
            with mock.patch.dict(os.environ, switch), \
                    mock.patch.object(run_module, "_starved_names", side_effect=RuntimeError("a report of another kind")):
                run, board, laid, moved, notes, stitched = self.ask(name, [self.verdict(f"{name}_1", "C2.1")])
            self.assertEqual((len(run.asked), laid, stitched.call_count), (1, {"tracks": [], "vias": []}, 0), name)
            self.assertEqual((board, moved), (run.asked[0]["board"], sorted(self.PLACES)), name)
            self.assertNotIn("starved_newly", notes, name)
            self.assertIs(notes["accepted"], True, name)
            self.assertEqual(sum("could not be told apart by their pads" in line for line in run.lines), 1, name)

    def test_an_error_in_the_switch_is_not_the_end_of_the_run(self):
        # before anything is laid: the accepted board goes on, as without the switch
        with mock.patch.dict(os.environ, self.SWITCH), \
                mock.patch.object(run_module.improve, "on", side_effect=RuntimeError("the switch itself")):
            run, board, laid, _moved, notes, stitched = self.ask("broke_before", [self.verdict("broke_before_1", "C2.1")])
        self.assertEqual((len(run.asked), laid, stitched.call_count), (1, {"tracks": [], "vias": []}, 0))
        self.assertEqual((board, notes["accepted"]), (run.asked[0]["board"], True))
        self.assertNotIn("starved_newly", notes)
        self.assertTrue(any("NOT ANSWERED - an error in the switch's own code (RuntimeError" in line for line in run.lines), run.lines)
        # while its answer is judged (a verdict of a form it has not met): the board as the judge accepted it BEFORE the answer
        with mock.patch.dict(os.environ, self.SWITCH):
            run, board, laid, _moved, notes, stitched = self.ask("broke_after", [self.verdict("broke_after_1", "C2.1"),
                                                                                 {"ok": False, "breaks": 5}])
        self.assertEqual((len(run.asked), laid, stitched.call_count), (2, {"tracks": [], "vias": []}, 1))
        self.assertEqual((board, Board.load(board).vias, notes["accepted"]), (run.asked[0]["board"], [], True))
        said = notes["starved_newly"]
        self.assertEqual((said["kept"], [row["kept"] for row in said["pads"]]), (False, [False]))
        self.assertIn("an error in the switch's own code (TypeError", said["why"])
        json.dumps(notes)

    def test_the_report_says_how_often_the_judge_was_asked(self):
        """CHECKER-V2's stamp of B-511: report.md said 'The judge was asked once more' also when two answers were judged."""
        said = {"switch": "L-735", "pads": [], "kept": True, "why": "", "answers_judged": 2, "newly_starved_after": [],
                "newly_starved_before": ["J3.8 on F.Cu"], "starved_on_the_input": []}
        self.assertIn("The judge was asked 2 times more: the answer is kept", run_module._starved_said(said))
        said["answers_judged"] = 1
        self.assertIn("The judge was asked once more: the answer is kept", run_module._starved_said(said))
        said.update(kept=False, why="the answer was not kept", answers_judged=2)
        self.assertIn("The judge was asked 2 times more: the board stands as it was accepted before", run_module._starved_said(said))

    def test_no_answer_is_laid_that_the_time_limit_leaves_no_judgement_for(self):
        # 1000 s are left when the judge is asked, 30 s when the answer would be laid: none is laid
        run = Timed(self.input, OUT / "starved" / "late", [self.verdict("late_1", "C2.1")], left=[1000.0, 30.0])
        with mock.patch.dict(os.environ, self.SWITCH):
            run, board, laid, _moved, notes, stitched = self.ask("late", None, run=run)
        self.assertEqual((len(run.asked), laid["vias"], stitched.call_count), (1, [], 0))
        said = notes["starved_newly"]
        self.assertEqual((said["kept"], said["pads"], said["answers_judged"]), (False, [], 0))
        self.assertIn("the time limit was too near for the judgement an answer needs", said["why"])
        text = run_module._starved_said(said)
        self.assertIn("No answer was judged", text)
        self.assertNotIn("The judge was asked once more", text)
        self.assertEqual((board, notes["accepted"]), (run.asked[0]["board"], True))
        # ... and one that was laid and cannot be judged any more is not kept: the board as it was accepted
        run = Timed(self.input, OUT / "starved" / "later", [self.verdict("later_1", "C2.1")], left=[1000.0, 1000.0, 30.0])
        with mock.patch.dict(os.environ, self.SWITCH):
            run, board, laid, _moved, notes, stitched = self.ask("later", None, run=run)
        self.assertEqual((len(run.asked), laid["vias"], stitched.call_count), (1, [], 1))
        said = notes["starved_newly"]
        self.assertEqual((said["kept"], said["answers_judged"], [row["kept"] for row in said["pads"]]), (False, 0, [False]))
        self.assertIn("the time limit was too near to judge the board after it", said["why"])
        self.assertEqual((board, Board.load(board).vias), (run.asked[0]["board"], []))
        self.assertIn("No answer was judged", run_module._starved_said(said))


ACCEPTED_BY_THE_GATE = {"ok": True, "breaks": [], "by": "a judge that follows a script", "kind": "gate"}
REFUSED_AT_THE_END = {"ok": False, "by": "a judge that follows a script", "kind": "gate",
                      "breaks": [{"rule": "HR-OUT-03", "findings": 1, "detail": "1 violation type(s) with more DRC errors than "
                                                                                "in the input: starved_thermal 1 -> 2"}]}
PROMISED = {"plane_layers": [], "frees": False, "width_planes": []}
CLASSES = {"nets": {"+3V3": {"class": "power"}}}
THE_RESULT_IS = "THE RESULT IS THE PLACED BOARD AS THE JUDGE ACCEPTED IT"
NOTHING = "NOTHING OF THIS RUN IS IN THE RESULT"              # task B-512: the board as it came


class Gate:
    """pcbx.gate.judge, standing in: the verdicts in their order - and an error when it is asked once more, so that a
    judgement nobody planned for shows."""

    def __init__(self, *verdicts):
        self.verdicts, self.asked = list(verdicts), []

    def __call__(self, before, after, **named):
        self.asked.append({"board": Path(after), "planes": named.get("planes"), "new_items": named.get("new_items")})
        if not self.verdicts:
            raise AssertionError(f"the judge is asked about {Path(after).parent.name}/{Path(after).name}: no judgement was planned here")
        return dict(self.verdicts.pop(0))


def b510s_own_end():
    """B-510's end of a run AS IT STANDS WITHOUT TASK A-121 (switch V2-PLACE-NEVER-NO-BOARD), whatever the tree keeps and
    the caller tries: with that switch a board the last stage gives back - byte for byte the accepted placed board,
    judged by nobody - is named the result AT ONCE and the judge is not asked a second time about the same bytes; that
    end has its own cases in pcbx/tests/test_place_never_no_board.py (its first one is this very scene)."""
    real, switch = improve.on, getattr(run_module, "NEVER_NO_BOARD", None)
    return mock.patch.object(improve, "on", side_effect=lambda name: False if name == switch else real(name))


class TestNeverWithoutABoard(unittest.TestCase):
    """Clause (2) of task B-510 by its letter (D-300; in force without a switch, D-310), on the case of 2026-12-03 -
    esc_rev1.place with L-703 + L-735: the placed board was ACCEPTED with the manual spoke of one pad; the last stage
    took that spoke off with everything the run had laid, could not lay it again and ended on the placement without
    it, refused: exit 3, no board. Here: the fixture place_loop with five parts placed (KiCad moves them), a track of
    +3V3 from C2.1 to C3.1 as the copper of a block and a short one at C2.1 as its manual spoke; a real pcbx.run.Run
    (the candidate, the verdicts it keeps, `finish`); pcbx.gate.judge and pcbx.route.run.lay stand in."""

    PLACES = TestTheLastResort.PLACES

    @classmethod
    def setUpClass(cls):
        folder = OUT / "ended"
        shutil.rmtree(folder, ignore_errors=True)
        cls.folder = folder
        cls.input = Project.open(FIXTURE).copy_to(folder / "input")
        board = Board.load(cls.input.pcb_path)
        for ref, (x, y) in cls.PLACES.items():
            board.move_footprint(ref, x, y)
        kicad.copy_project_context(cls.input.dir, folder / "placed", cls.input.name)
        cls.placed = board.save(folder / "placed" / cls.input.pcb_path.name, apply_moves=True)      # the placement alone
        board = Board.load(cls.placed)
        board.seed_uuids("the blocks and the judge")
        at = {pad.name: tuple(float(value) for value in pad.pos) for ref in ("C2", "C3") for pad in board.fp(ref).pads}
        net = next(pad.net for pad in board.fp("C2").pads if pad.name == "C2.1")
        joint = board.add_track(net, "F.Cu", at["C2.1"], at["C3.1"], 0.25)                           # the copper of a block
        spoke = board.add_track(net, "F.Cu", at["C2.1"], (at["C2.1"][0] - 1.5, at["C2.1"][1]), 0.25)     # the manual spoke
        kicad.copy_project_context(cls.input.dir, folder / "accepted", cls.input.name)
        cls.accepted = board.save(folder / "accepted" / cls.input.pcb_path.name)
        cls.spoke, cls.joint = str(spoke.uuid), str(joint.uuid)
        from pcbx.route.connectivity import Connectivity
        cls.open_placed = Connectivity(Board.load(cls.placed)).open_count()
        cls.open_accepted = Connectivity(Board.load(cls.accepted)).open_count()

    def a_run(self, name: str, report: bool = False) -> Run:
        """A real Run without `Run.start`: the run folder and the working copy; no picture, no clock."""
        out = self.folder / name
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        run = Run("all", self.input, out, {"images": False, "classes": CLASSES, "rules": {"nets": {}}})
        run.work = self.input.copy_to(out / "work")
        run.input_sha256 = sha256_of(self.input.pcb_path)
        if report:
            from pcbx import report as report_module
            run.report = report_module.Report()
        return run

    def accept(self, run: Run) -> dict:
        """What `_prejudge` leaves on an accepted board: the file in the run's scratch, the judge's verdict on it kept
        by the run, the working copy with its bytes -> what `_stage` keeps of it for the end."""
        target = run.scratch("placed") / "judged_2" / self.accepted.name
        target.parent.mkdir(parents=True, exist_ok=True)
        kicad.copy_project_context(self.accepted.parent, target.parent, self.accepted.stem)
        shutil.copyfile(self.accepted, target)
        items = {"tracks": [self.spoke, self.joint], "vias": [], "zones": []}
        with mock.patch("pcbx.gate.judge", Gate(ACCEPTED_BY_THE_GATE)):
            verdict = run.judge(target, new_items=items, moved_parts=sorted(self.PLACES), classes=CLASSES, currents={},
                                profile="jlcpcb")
        self.assertIs(verdict["ok"], True)
        shutil.copyfile(target, run.work.pcb_path)
        return {"board": target, "new_items": {key: list(values) for key, values in items.items()},
                "moved_parts": sorted(self.PLACES), "classes": CLASSES, "currents": {}, "profile": "jlcpcb",
                "manual_spokes": ["C2.1"]}

    def not_accepted(self, run: Run, on_the_placed: str) -> dict:
        """Task B-512 - what `_prejudge` leaves where the judge REFUSED the placed board to the end ("refused": more
        starved thermal reliefs than the input has - a finding of KiCad's alone, no part is taken back for it) or was
        not asked about it ("not asked": the time limit too near): the same file in the run's scratch, the working
        copy with its bytes - and no board the run could fall back to."""
        target = run.scratch("placed") / "judged_8" / self.accepted.name
        target.parent.mkdir(parents=True, exist_ok=True)
        kicad.copy_project_context(self.accepted.parent, target.parent, self.accepted.stem)
        shutil.copyfile(self.accepted, target)
        items = {"tracks": [self.spoke, self.joint], "vias": [], "zones": []}
        if on_the_placed == "refused":
            with mock.patch("pcbx.gate.judge", Gate(REFUSED_AT_THE_END)):
                verdict = run.judge(target, new_items=items, moved_parts=sorted(self.PLACES), classes=CLASSES, currents={},
                                    profile="jlcpcb")
            self.assertIs(verdict["ok"], False)
        shutil.copyfile(target, run.work.pcb_path)
        return {"board": target, "new_items": {key: list(values) for key, values in items.items()}}

    def the_last_stage(self, run: Run, verdict, nothing_open: bool = False) -> dict:
        """pcbx.route.run.lay, standing in for its END. It keeps KiCad's fill of the board it was given in the scratch
        `filled` and has taken everything the run laid off again - the manual spoke of the accepted board with it:
        what is left is the placement alone. `verdict`: the judge's word on that board, which is named the candidate
        with what the stage promised; None: the stage ran out of time and names the board it was given, not judged.
        Two rows of open_nets.csv as it logs them, one of a connection the accepted board has closed - or, with
        `nothing_open`, a stage that closed every connection: no row, 0 open."""
        name = run.work.pcb_path.name
        shutil.copyfile(run.work.pcb_path, run.scratch("filled") / name)
        moved = sorted(self.PLACES)
        for net, ends in (() if nothing_open else (("+3V3", ("C2.1", "C3.1")), ("/SENSE", ("U1.7", "R1.1")))):
            run.open_net(net, "", 3.0, ends[0], ends[1], "F.Cu", "F.Cu", "short_of_room", "taken off again: a row of the "
                         "board the judge refused", "fix a", 1.0, "fix b", 2.0, tries=1)
        if nothing_open:
            run.connections(self.open_placed, 0, [])
        else:
            run.connections(self.open_placed, self.open_placed, ["+3V3", "/SENSE"])
        run.rows_for_open = lambda nets: [run.open_net(net, "", 0.0, f"{net} ?", "?", "", "", "tool_fault", "only KiCad's "
                                                       "report lists it", "fix a", 1.0, "fix b", 2.0, tries=0) for net in nets]
        if verdict is None:
            target = run.scratch("input") / name
            shutil.copyfile(run.work.pcb_path, target)
            items = {"tracks": [self.spoke, self.joint], "vias": [], "zones": []}
        else:
            target = run.scratch("result_3") / name
            shutil.copyfile(self.placed, target)
            items = {"tracks": [], "vias": [], "zones": []}
            with mock.patch("pcbx.gate.judge", Gate(verdict)):
                run.judge(target, new_items=items, moved_parts=moved, classes=CLASSES, currents={}, declared_regions=[],
                          profile="jlcpcb", planes=PROMISED)
        run.candidate(target, new_items=items, moved_parts=moved, classes=CLASSES, currents={}, declared_regions=[],
                      profile="jlcpcb", planes=PROMISED)
        return {"settle_rounds": 5, "returned_unchanged": verdict is None, "returned_checkpoint": False}

    def kept_for_the_candidate(self, run: Run):
        """The verdict `Run.finish()` takes for the candidate without judging it again (None: it would judge)."""
        candidate = run._candidate
        arguments = Run._judge_arguments(candidate["new_items"], candidate["moved_parts"], candidate["declared_regions"],
                                         candidate["profile"], candidate.get("planes"))
        return run._verdicts.get((sha256_of(candidate["board"]), arguments))

    def stage(self, run: Run, verdict, back=(), nothing_open: bool = False, on_the_placed: str = "accepted", gate=None) -> dict:
        """`_stage` of `pcbx all` on the fixture with everything before the judge standing in (the rules, the blocks,
        the placer: the five parts where PLACES has them), `_prejudge` ending on the board the judge accepted with its
        manual spoke - `back`: after the last resort had taken these parts back -, and the last stage ending as
        `the_last_stage` says. No judgement but the ones those two ask.
        `on_the_placed` (task B-512): "refused" / "not asked" - `_prejudge` ends WITHOUT an accepted board
        (`not_accepted`); `gate`: the judge of the stage's own end, where a judgement is planned there."""
        result = SimpleNamespace(
            outcome=SimpleNamespace(model=SimpleNamespace(thermal=None), parts=lambda: [],
                                    as_dict=lambda: {"placed": 5, "to_place": 5, "unplaced": [], "over_a_limit": [],
                                                     "break_a_hard_rule": []}),
            as_dict=lambda: {}, laid={"tracks": [self.joint], "vias": []}, moved=sorted(self.PLACES), blocks=[], fan_out=[],
            corridors=[], seconds=1.0)
        test = self

        class Placed:
            def __init__(self, *arguments, **named):
                pass

            def run(self):
                return result

            def save(self, path):
                shutil.copyfile(test.accepted, path)
                return Path(path)

        def prejudged(run, project, placed, laid, moved, classes, currents, judged_as, seed=0, keep=(), rules=None):
            accepted = test.accept(run) if on_the_placed == "accepted" else test.not_accepted(run, on_the_placed)
            why = "the last resort (nothing else answered the judge) - HR-SI-08: plane +5V @ In2.Cu: pieces 1 -> 3"
            notes = {"judgements": 2, "accepted": True, "nets_taken_off": [],
                     "parts_taken_back": [{"ref": ref, "why": why, "copper_items_taken_off": 0, "last_resort": True} for ref in back],
                     "all_block_copper_taken_off": False, "anchors_not_taken_back": [],
                     "last_resort": [{"step": 1, "what": "whose place the finding points at", "parts": list(back)}] if back else [],
                     "manual_spokes": [{"pad": "C2.1", "net": "+3V3", "layer": "F.Cu", "how": "a spoke of its own", "to": None,
                                        "tracks": 1}]}
            if on_the_placed != "accepted":
                notes.update(judgements=8 if on_the_placed == "refused" else 0, accepted=False if on_the_placed == "refused" else None)
            stand = [ref for ref in moved if ref not in back]
            return accepted["board"], {"tracks": list(accepted["new_items"]["tracks"]), "vias": []}, stand, notes

        plan = {"layers": [{"name": "F.Cu", "role": "signal"}, {"name": "B.Cu", "role": "signal"}], "power_layer": None}
        with mock.patch.object(run_module.currents_module, "estimate", return_value={}), \
                mock.patch.object(run_module.currents_module, "write", side_effect=lambda currents, path: Path(path)), \
                mock.patch.object(run_module.layerplan_module, "plan", return_value=plan), \
                mock.patch.object(run_module.layerplan_module, "write", side_effect=lambda plan, path: Path(path)), \
                mock.patch.object(run_module.rules_module, "emit"), \
                mock.patch.object(run_module, "blocks_of", return_value={"order": [], "blocks": [], "corridors": [], "fixed": []}), \
                mock.patch.object(run_module.poses_module, "judged", return_value=False), \
                mock.patch.object(run_module.placer_module, "Placer", Placed), \
                mock.patch.object(run_module, "_silk", side_effect=lambda run, project, placed, moved: placed), \
                mock.patch.object(run_module, "_prejudge", side_effect=prejudged), \
                mock.patch("pcbx.route.run.lay",
                           side_effect=lambda run, moved_parts=(): test.the_last_stage(run, verdict, nothing_open)), \
                mock.patch("pcbx.gate.judge", gate or Gate()):
            return run_module._stage(run, finish=True)

    def test_the_accepted_placed_board_is_published_where_the_last_stage_ends_on_a_refused_board(self):
        run = self.a_run("stage_refused", report=True)
        self.stage(run, REFUSED_AT_THE_END)
        with mock.patch("pcbx.gate.judge", Gate()):                           # finish() pays for no judgement
            result = run.finish()
        self.assertEqual(result.exit_code, 1)                                 # a board, with open connections - never exit 3
        published = run.out / f"{run.stem}.kicad_pcb"
        self.assertTrue(published.is_file())
        self.assertFalse((run.out / "REFUSED.md").exists())
        self.assertEqual(sha256_of(published), sha256_of(self.accepted))      # the placed board AS THE JUDGE ACCEPTED IT
        self.assertEqual({str(track.uuid) for track in Board.load(published).tracks}, {self.spoke, self.joint})
        record = result.run
        self.assertEqual((record["result"], record["gate"]), (published.name, {"ok": True, "breaks": []}))
        self.assertEqual((record["new_items"]["tracks"], record["moved_parts"]),
                         (sorted([self.spoke, self.joint]), sorted(self.PLACES)))
        said = record["returned_accepted_placement"]
        self.assertEqual((said["manual_spokes"], said["tracks"], said["vias"], said["parts_placed"], said["judgements_of_the_last_stage"]),
                         (["C2.1"], 2, 0, 5, 5))
        self.assertIn("starved_thermal 1 -> 2", said["why"])
        self.assertEqual((record["connections_total"], record["connections_open"]), (self.open_placed, self.open_accepted))
        self.assertEqual(self.open_accepted, self.open_placed - 1)            # the block's track closes one connection
        log = (run.out / "log.txt").read_text(encoding="utf-8")
        self.assertEqual(log.count(THE_RESULT_IS), 1, log)
        self.assertIn(THE_RESULT_IS + " BEFORE THE LAST STAGE", (run.out / "report.md").read_text(encoding="utf-8"))
        rows = (run.out / "open_nets.csv").read_text(encoding="utf-8").splitlines()[1:]
        self.assertEqual(len(rows), self.open_accepted)
        self.assertFalse(any("C2.1" in row and "C3.1" in row for row in rows), rows)       # that connection is closed on it
        self.assertEqual(sum("the copper of the last stage" in line for line in (run.out / "deviations.csv").read_text(
            encoding="utf-8").splitlines()), 1)

    def test_a_last_stage_that_ends_on_an_accepted_board_is_left_as_it_ended(self):
        # accept (5): the candidate of the last stage is a board the judge accepts - nothing is read further, no
        # judgement is asked (the outer Gate of `stage` would say so), no byte of the run moves
        run = self.a_run("stage_accepted")
        self.stage(run, ACCEPTED_BY_THE_GATE)
        candidate = run._candidate
        self.assertEqual((candidate["board"].parent.name, candidate["planes"], candidate["new_items"]["tracks"]),
                         ("result_3", PROMISED, []))
        self.assertIs(self.kept_for_the_candidate(run)["ok"], True)
        self.assertNotIn("returned_accepted_placement", run.facts)
        self.assertEqual([(row["net"], row["end_a"], row["end_b"]) for row in run.open_nets],
                         [("+3V3", "C2.1", "C3.1"), ("/SENSE", "U1.7", "R1.1")])
        self.assertEqual(run._connections, {"total": self.open_placed, "open": self.open_placed, "nets_open": ["+3V3", "/SENSE"]})
        self.assertEqual(run.deviations, [])
        self.assertNotIn(THE_RESULT_IS, (run.out / "log.txt").read_text(encoding="utf-8"))

    def test_a_run_whose_parts_the_last_resort_took_back_does_not_end_with_exit_0(self):
        # accept (3), D-204: the parts the last resort took back are NOT PLACED - the run says so with its exit code even
        # where the last stage closes every connection (a part the input has on the board keeps its nets within reach)
        run = self.a_run("stage_back", report=True)
        self.stage(run, ACCEPTED_BY_THE_GATE, back=("U1",), nothing_open=True)
        with mock.patch("pcbx.gate.judge", Gate()):
            result = run.finish()
        self.assertEqual(result.exit_code, 1)
        placement = result.run["placement"]
        self.assertEqual((result.run["connections_open"], result.run["nets_open"]), (0, []))
        self.assertEqual((placement["placed"], placement["to_place"], placement["unplaced"]), (4, 5, ["U1"]))
        self.assertTrue((run.out / f"{run.stem}.kicad_pcb").is_file())          # a board, with what is not placed said
        log = (run.out / "log.txt").read_text(encoding="utf-8")
        self.assertEqual(log.count("the placement is not whole: 1 part(s) taken back in the last resort are not placed (U1)"), 1, log)
        self.assertIn("THE LAST RESORT", (run.out / "report.md").read_text(encoding="utf-8"))
        # a placement that is whole, with nothing open after the last stage, ends with exit 0 as it always did
        run = self.a_run("stage_whole", report=True)
        self.stage(run, ACCEPTED_BY_THE_GATE, nothing_open=True)
        with mock.patch("pcbx.gate.judge", Gate()):
            result = run.finish()
        self.assertEqual((result.exit_code, result.run["placement"]["unplaced"]), (0, []))
        self.assertNotIn("the placement is not whole", (run.out / "log.txt").read_text(encoding="utf-8"))

    def test_the_open_rows_and_the_count_are_those_of_the_accepted_board(self):
        from pcbx.route import recovery
        run = self.a_run("rows")
        accepted = self.accept(run)
        summary = self.the_last_stage(run, REFUSED_AT_THE_END)
        self.assertIs(self.kept_for_the_candidate(run)["ok"], False)          # as the files stood: exit 3 and no board
        with mock.patch("pcbx.gate.judge", Gate()):
            self.assertIs(run_module._the_accepted_board_instead(run, accepted, CLASSES, summary), True)
        candidate = run._candidate
        self.assertEqual((candidate["board"], candidate["new_items"], candidate["moved_parts"], candidate["planes"]),
                         (accepted["board"], {"tracks": sorted([self.spoke, self.joint]), "vias": [], "zones": []},
                          sorted(self.PLACES), None))
        self.assertIs(self.kept_for_the_candidate(run)["ok"], True)           # finish() takes it: no second judgement
        self.assertEqual(len(run.open_nets), self.open_accepted)
        self.assertEqual((run._connections["total"], run._connections["open"]), (self.open_placed, self.open_accepted))
        self.assertEqual(run._connections["nets_open"], sorted({row["net"] for row in run.open_nets}))
        for row in run.open_nets:                                             # HR-OUT-04: a blocker class and two fixes each
            self.assertTrue(row["blocker_class"] and row["fix_1"] and row["fix_2"], row)
            self.assertTrue(row["blocker"].startswith(recovery.TAKEN_OFF + ": after 5 judgements no board with the copper of "
                                                                               "the last stage passed the judge"), row)
            self.assertIn("the placed board as the judge accepted it before the last stage", row["blocker"])
        self.assertFalse(any({row["end_a"], row["end_b"]} == {"C2.1", "C3.1"} for row in run.open_nets))
        self.assertEqual(sum(row["net"] == "/SENSE" for row in run.open_nets), 1)
        self.assertEqual(next(row["class"] for row in run.open_nets if row["net"] == "+3V3"), "power")
        self.assertEqual(run.facts["returned_accepted_placement"]["open_rows"], "written again for this board")

    def test_a_candidate_no_verdict_is_kept_for_is_judged_once_as_finish_would(self):
        # the last stage ran out of time: it names the board it was given, with what it promised, and nobody has judged
        # that. The judge accepts it: nothing changes, and finish() finds the verdict - the same one judgement as before
        # (B-510's own end: with task A-121's switch tried this very scene ends at once, without that judgement)
        run = self.a_run("late_accepted")
        accepted = self.accept(run)
        summary = self.the_last_stage(run, None)
        self.assertIsNone(self.kept_for_the_candidate(run))
        gate = Gate(ACCEPTED_BY_THE_GATE)
        with b510s_own_end(), mock.patch("pcbx.gate.judge", gate):
            self.assertIs(run_module._the_accepted_board_instead(run, accepted, CLASSES, summary), False)
        self.assertEqual([(entry["board"].parent.name, entry["planes"]) for entry in gate.asked], [("input", PROMISED)])
        self.assertEqual((run._candidate["board"].parent.name, run._candidate["planes"]), ("input", PROMISED))
        self.assertIs(self.kept_for_the_candidate(run)["ok"], True)
        self.assertNotIn("returned_accepted_placement", run.facts)
        # the judge refuses it with what was promised: the board as it was ACCEPTED is the result, under the arguments
        # it was accepted with
        run = self.a_run("late_refused")
        accepted = self.accept(run)
        summary = self.the_last_stage(run, None)
        gate = Gate(REFUSED_AT_THE_END)
        with b510s_own_end(), mock.patch("pcbx.gate.judge", gate):
            self.assertIs(run_module._the_accepted_board_instead(run, accepted, CLASSES, summary), True)
        self.assertEqual(len(gate.asked), 1)
        self.assertEqual((run._candidate["board"], run._candidate["planes"]), (accepted["board"], None))
        self.assertIs(self.kept_for_the_candidate(run)["ok"], True)

    def test_without_an_accepted_placed_board_the_run_is_not_read_and_an_error_leaves_it_as_it_was(self):
        self.assertIs(run_module._the_accepted_board_instead(object(), None, CLASSES), False)      # nothing of the run is asked
        run = self.a_run("no_accepted")
        self.accept(run)
        self.the_last_stage(run, REFUSED_AT_THE_END)
        before = dict(run._candidate)
        with mock.patch("pcbx.gate.judge", Gate()):
            self.assertIs(run_module._the_accepted_board_instead(run, None, CLASSES, {"settle_rounds": 5}), False)
        self.assertEqual(run._candidate, before)
        # a run whose names are not what they were (pcbx.run is another builder's): logged, and the run ends as before
        run = self.a_run("other_names")
        accepted = self.accept(run)
        self.the_last_stage(run, REFUSED_AT_THE_END)
        before = dict(run._candidate)
        with mock.patch.object(run, "_verdicts", None), mock.patch("pcbx.gate.judge", Gate()):
            self.assertIs(run_module._the_accepted_board_instead(run, accepted, CLASSES, {"settle_rounds": 5}), False)
        self.assertEqual(run._candidate, before)
        log = (run.out / "log.txt").read_text(encoding="utf-8")
        self.assertEqual(log.count("could not be read"), 1, log)
        self.assertIn("the run ends as the last stage left it", log)

    def test_rows_that_cannot_be_written_again_do_not_cost_the_board(self):
        run = self.a_run("rows_gone")
        accepted = self.accept(run)
        summary = self.the_last_stage(run, REFUSED_AT_THE_END)
        with mock.patch.object(run_module, "_open_rows_of", side_effect=RuntimeError("another builder's module changed")), \
                mock.patch("pcbx.gate.judge", Gate()):
            self.assertIs(run_module._the_accepted_board_instead(run, accepted, CLASSES, summary), True)
        self.assertEqual(run._candidate["board"], accepted["board"])
        self.assertIs(self.kept_for_the_candidate(run)["ok"], True)
        self.assertEqual([(row["net"], row["end_a"]) for row in run.open_nets], [("+3V3", "C2.1"), ("/SENSE", "U1.7")])
        self.assertEqual(run.facts["returned_accepted_placement"]["open_rows"], "as the last stage left them")
        self.assertIn("the rows of open_nets.csv stay those of the last stage", (run.out / "log.txt").read_text(encoding="utf-8"))

    # ------------------------------------------------------------------------------------------------------------
    # task B-512 - the hole B-510 left: NO placed board of the run was ever accepted (the judge refused it to the end
    # for a finding of KiCad's alone, or was not asked) and the last stage ends on a board the judge refuses as well.
    # As the files stood: exit 3 and no board. Now: THE BOARD AS IT CAME, byte for byte, exit 1, and said plainly.
    def test_the_board_as_it_came_is_published_where_no_placed_board_was_accepted(self):
        run = self.a_run("came_refused", report=True)
        self.stage(run, REFUSED_AT_THE_END, on_the_placed="refused")
        with mock.patch("pcbx.gate.judge", Gate()):                           # finish() pays for no judgement
            result = run.finish()
        self.assertEqual(result.exit_code, 1)                                 # a board that says nothing was done - never exit 3
        published = run.out / f"{run.stem}.kicad_pcb"
        self.assertTrue(published.is_file())
        self.assertFalse((run.out / "REFUSED.md").exists())
        self.assertEqual(sha256_of(published), sha256_of(self.input.pcb_path))        # THE BOARD AS IT CAME, byte for byte
        self.assertEqual(sha256_of(published), run.input_sha256)
        record = result.run
        self.assertEqual((record["result"], record["gate"]),
                         (published.name, "not needed: the board is byte-identical to the input"))
        self.assertEqual((record["new_items"], record["moved_parts"]), ({"tracks": [], "vias": [], "zones": []}, []))
        self.assertIs(record["returned_unchanged"], True)
        self.assertNotIn("returned_accepted_placement", record)
        said = record["returned_as_it_came"]
        self.assertEqual((said["said"], said["the_judge_on_the_placed_board"], said["judgements_of_the_placed_board"],
                          said["parts_not_placed"], said["judgements_of_the_last_stage"], said["open_rows"]),
                         (NOTHING, "refused", 8, 5, 5, "written for the board as it came"))
        self.assertIn("starved_thermal 1 -> 2", said["why"])
        self.assertTrue((run.out / said["the_board_the_judge_refused"]).is_file())    # kept in the scratch, and named
        placement = record["placement"]                                       # EVERY part counts as NOT PLACED
        self.assertEqual((placement["placed"], placement["to_place"], placement["unplaced"]), (0, 5, sorted(self.PLACES)))
        self.assertEqual(placement["reached_before_the_end"], {"placed": 5, "unplaced": []})
        # the open connections are the input's own, counted on the judge's fill of it, each with its row (HR-OUT-04)
        from pcbx import gate as gate_module
        from pcbx.route import recovery
        from pcbx.route.connectivity import Connectivity
        filled = Path(gate_module.before_state(self.input.pcb_path, run.scratch("gate"))["filled_board"])
        opened = Connectivity(Board.load(filled)).open_count()
        self.assertGreater(opened, 0)
        self.assertEqual({str(fp.ref): fp.pose for fp in Board.load(filled).footprints},
                         {str(fp.ref): fp.pose for fp in Board.load(self.input.pcb_path).footprints})      # the input's parts
        self.assertEqual((record["connections_open"], said["connections_open"], len(run.open_nets)), (opened, opened, opened))
        self.assertEqual(record["nets_open"], sorted({row["net"] for row in run.open_nets}))
        for row in run.open_nets:
            self.assertTrue(row["blocker_class"] and row["fix_1"] and row["fix_2"], row)
            self.assertTrue(row["blocker"].startswith(recovery.TAKEN_OFF + ": after 5 judgements no board of this run passed "
                                                                           "the judge"), row)
            self.assertIn("the result is the board as it came, nothing of this run is in it", row["blocker"])
        self.assertEqual(len((run.out / "open_nets.csv").read_text(encoding="utf-8").splitlines()) - 1, opened)
        log = (run.out / "log.txt").read_text(encoding="utf-8")
        self.assertEqual(sum(NOTHING in line and "THE BOARD AS IT CAME" in line for line in log.splitlines()), 1, log)
        self.assertNotIn(THE_RESULT_IS, log)
        self.assertIn(NOTHING + ": THE RESULT IS THE BOARD AS IT CAME, byte for byte", (run.out / "report.md").read_text(encoding="utf-8"))
        self.assertEqual(sum(NOTHING in line for line in (run.out / "deviations.csv").read_text(encoding="utf-8").splitlines()), 1)

    def test_a_placed_board_nobody_judged_and_a_candidate_nobody_judged_end_on_the_board_as_it_came(self):
        # the time limit was too near for the judge before the routing, and the last stage ran out of time: it names the
        # board it was given, with what it promised - judged ONCE at the end of the stage (the judgement finish() would
        # pay for). Refused: the board as it came; finish() pays for none
        run = self.a_run("came_late", report=True)
        gate = Gate(REFUSED_AT_THE_END)
        self.stage(run, None, on_the_placed="not asked", gate=gate)
        self.assertEqual([(entry["board"].parent.name, entry["planes"]) for entry in gate.asked], [("input", PROMISED)])
        self.assertIs(run._candidate["unchanged"], True)
        with mock.patch("pcbx.gate.judge", Gate()):
            result = run.finish()
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(sha256_of(run.out / f"{run.stem}.kicad_pcb"), run.input_sha256)
        said = result.run["returned_as_it_came"]
        self.assertEqual((said["the_judge_on_the_placed_board"], said["judgements_of_the_placed_board"], said["parts_not_placed"]),
                         ("not asked", 0, 5))
        self.assertIn("was not asked about the placed board", (run.out / "report.md").read_text(encoding="utf-8"))

    def test_the_board_as_it_came_is_named_only_where_the_run_would_end_without_a_board(self):
        # accept (3): a placed board the judge refused and a last stage that ends on a board it ACCEPTS - the run ends as
        # it always did: nothing is read further, no judgement is asked (the Gate of `stage` would say so), nothing moves
        run = self.a_run("came_not_needed")
        self.stage(run, ACCEPTED_BY_THE_GATE, on_the_placed="refused")
        candidate = run._candidate
        self.assertEqual((candidate["board"].parent.name, candidate["unchanged"], candidate["planes"]), ("result_3", False, PROMISED))
        self.assertIs(self.kept_for_the_candidate(run)["ok"], True)
        self.assertNotIn("returned_as_it_came", run.facts)
        self.assertNotIn("returned_unchanged", run.facts)
        self.assertEqual((run._checks_failed, run.deviations), (0, []))
        self.assertEqual((run.facts["placement"]["placed"], run.facts["placement"]["unplaced"]), (5, []))
        self.assertNotIn("reached_before_the_end", run.facts["placement"])
        self.assertEqual([(row["net"], row["end_a"], row["end_b"]) for row in run.open_nets],
                         [("+3V3", "C2.1", "C3.1"), ("/SENSE", "U1.7", "R1.1")])
        self.assertNotIn(NOTHING, (run.out / "log.txt").read_text(encoding="utf-8"))
        self.assertFalse((run.out / "work" / "pcbx_out" / "as_it_came").exists())      # the input was not even copied
        # a candidate nobody judged (the last stage out of time) and no accepted placed board: judged ONCE at the end of
        # the stage - the judgement finish() would pay for, which it then takes over. Accepted: the run ends as it did
        run = self.a_run("came_late_accepted")
        gate = Gate(ACCEPTED_BY_THE_GATE)
        self.stage(run, None, on_the_placed="not asked", gate=gate)
        self.assertEqual([(entry["board"].parent.name, entry["planes"]) for entry in gate.asked], [("input", PROMISED)])
        self.assertEqual((run._candidate["board"].parent.name, run._candidate["unchanged"]), ("input", False))
        self.assertIs(self.kept_for_the_candidate(run)["ok"], True)
        self.assertNotIn("returned_as_it_came", run.facts)
        self.assertEqual(run._checks_failed, 0)
        # a run without a candidate, and one whose candidate is the input already: not read further
        run = self.a_run("came_no_candidate")
        with mock.patch("pcbx.gate.judge", Gate()):
            self.assertIs(run_module._the_board_as_it_came_instead(run, CLASSES, None, sorted(self.PLACES)), False)
            came = run.scratch("somewhere") / self.input.pcb_path.name
            shutil.copyfile(self.input.pcb_path, came)
            run.candidate(came, unchanged=True)
            self.assertIs(run_module._the_board_as_it_came_instead(run, CLASSES, None, sorted(self.PLACES)), False)
        self.assertEqual((run._candidate["board"], run._checks_failed), (came, 0))
        self.assertFalse((run.out / "log.txt").exists())

    def test_the_parts_the_last_resort_took_back_and_a_board_refused_all_the_same(self):
        # the last resort took a part back and the judge still refused the placed board; the last stage ends refused as
        # well: EVERY part is not placed (said once - not 'the placement is not whole' beside it), exit 1
        run = self.a_run("came_after_the_last_resort", report=True)
        self.stage(run, REFUSED_AT_THE_END, back=("U1",), on_the_placed="refused")
        self.assertEqual(run._checks_failed, 5)
        with mock.patch("pcbx.gate.judge", Gate()):
            result = run.finish()
        placement = result.run["placement"]
        self.assertEqual((result.exit_code, placement["placed"], placement["unplaced"]), (1, 0, sorted(self.PLACES)))
        self.assertEqual(placement["reached_before_the_end"], {"placed": 4, "unplaced": ["U1"]})
        log = (run.out / "log.txt").read_text(encoding="utf-8")
        self.assertNotIn("the placement is not whole", log)
        self.assertEqual(sum(NOTHING in line and "5 parts are not placed" in line for line in log.splitlines()), 1, log)

    def test_exit_1_also_where_the_board_as_it_came_lacks_no_connection(self):
        # by construction: every part counts as NOT PLACED (Run.checks_failed) - a board that says nothing was done never
        # ends with exit 0, whatever the input lacks
        run = self.a_run("came_whole")
        summary = self.the_last_stage(run, REFUSED_AT_THE_END)
        with mock.patch.object(run_module, "_open_rows_of", return_value=([], {}, self.open_placed)), \
                mock.patch("pcbx.gate.judge", Gate()):
            self.assertIs(run_module._the_board_as_it_came_instead(run, CLASSES, summary, sorted(self.PLACES),
                                                                   {"accepted": False, "judgements": 3}), True)
        self.assertEqual(run._connections, {"total": self.open_placed, "open": 0, "nets_open": []})
        self.assertEqual((run.open_nets, run._checks_failed), ([], 5))
        with mock.patch("pcbx.gate.judge", Gate()):
            result = run.finish()
        self.assertEqual((result.exit_code, result.run["connections_open"], result.run["nets_open"]), (1, 0, []))
        self.assertEqual(sha256_of(run.out / f"{run.stem}.kicad_pcb"), run.input_sha256)

    def test_an_error_leaves_the_run_as_it_was_and_rows_that_cannot_be_written_do_not_cost_the_board_as_it_came(self):
        # a run whose names are not what they were (pcbx.run is another builder's): logged, the run ends as before
        run = self.a_run("came_other_names")
        self.the_last_stage(run, REFUSED_AT_THE_END)
        before = dict(run._candidate)
        with mock.patch.object(run, "_verdicts", None), mock.patch("pcbx.gate.judge", Gate()):
            self.assertIs(run_module._the_board_as_it_came_instead(run, CLASSES, {"settle_rounds": 5}, sorted(self.PLACES)), False)
        self.assertEqual((run._candidate, run._checks_failed), (before, 0))
        self.assertNotIn("returned_as_it_came", run.facts)
        log = (run.out / "log.txt").read_text(encoding="utf-8")
        self.assertEqual(log.count("the run ends as the last stage left it (B-512)"), 1, log)
        # the rows of the input cannot be written: those of the last stage stay, the board as it came is published
        run = self.a_run("came_rows_gone")
        summary = self.the_last_stage(run, REFUSED_AT_THE_END)
        with mock.patch.object(run_module, "_open_rows_of", side_effect=RuntimeError("another builder's module changed")), \
                mock.patch("pcbx.gate.judge", Gate()):
            self.assertIs(run_module._the_board_as_it_came_instead(run, CLASSES, summary, sorted(self.PLACES),
                                                                   {"accepted": True, "judgements": 2}), True)
        self.assertIs(run._candidate["unchanged"], True)
        self.assertEqual([(row["net"], row["end_a"]) for row in run.open_nets], [("+3V3", "C2.1"), ("/SENSE", "U1.7")])
        said = run.facts["returned_as_it_came"]
        self.assertEqual((said["open_rows"], said["connections_open"]), ("as the last stage left them", None))
        self.assertEqual(said["the_judge_on_the_placed_board"], "accepted - but that board could not be named the result")
        self.assertIn("the rows of open_nets.csv stay those of the last stage", (run.out / "log.txt").read_text(encoding="utf-8"))
        with mock.patch("pcbx.gate.judge", Gate()):
            result = run.finish()
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(sha256_of(run.out / f"{run.stem}.kicad_pcb"), run.input_sha256)


if __name__ == "__main__":
    unittest.main()
