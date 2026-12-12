"""
A thermal relief that a PLACED area starves is mended with copper, and KiCad decides (pcbx.area.reliefs, a step of
`pcbx area place`) - task A-113, the CHECKER's finding of 2026-12-07 19:38.

WITHOUT KiCad:
  * what is read from KiCad's reports: the pad, its net and its layer from KiCad's own words; the starved reliefs
    the input does not have, in pcbx's own order; why a mended board does not stand; what a refusal says;
  * `settle` with stand-ins for KiCad's comparison and for the search (the pieces are laid by the real `lay` on the
    block loop's fixture board): the mended board stands where KiCad names fewer starved reliefs, no type of error
    more and no connection more open - and is taken back, board and report byte for byte, where it does not, where
    KiCad cannot be asked and where the pieces cannot be laid; KiCad is not asked a second time where no copper was
    found; a search that raises costs the run nothing; of two pads one is mended: the board stands and the other
    is named with its reason;
  * `find` on a two-layer board WRITTEN WITH ITS FILLS - the real router of the last stage, pcbx.place.mend and
    pcbx.route.islands: a pad with one spoke gets a track that ends on its pour; a pad whose spokes end on a piece
    of pour that hangs on it alone gets ONE via, and none with V2-ISLAND-VIA off (the reason says so); a finding
    that names no pad of the board is left with its reason; the board that was read is not written;
  * `drc_compare(again=)`: the input is asked ONCE for two comparisons, and the board KiCad filled is kept;
  * `lay`: the same board and pieces give the same bytes, and nothing else of the file changes.
WITH KiCad (not PCBX_QUICK): the CHECKER's case - public_rp2040_minimal with its regulator and its memory where his
run placed them: KiCad names U2.8 of +3V3 starved, the step mends it, KiCad names it no more and nothing new; and
the command on that area ends placed.
"""
import hashlib
import json
import os
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import shapely

from pcbx import improve, kicad
from pcbx.area import place as place_module
from pcbx.area import reliefs, runfolder
from pcbx.board import Board
from pcbx.project import Project
from pcbx.tests.test_area_place import FIXTURE, RP2040_PLACE, area_file, run_area

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
QUICK = os.environ.get("PCBX_QUICK") == "1"
TYPE = reliefs.TYPE
ZONE = "00000000-0000-4000-8000-00000000a113"
PIECE = (20.5, 19.0, 24.0, 21.0)                  # the piece of G's pour on B.Cu that J1.1 alone holds
# the area of the CHECKER's case (C-603's measure, scene rp2040_two) and where his run placed its seven parts
PENTAGON = [(87.5, 79.5), (109.5, 79.5), (114.5, 84.5), (114.5, 99.5), (87.5, 99.5)]
POSES = {"C1": (92.0, 81.5, 0.0, "B"), "C2": (97.0, 80.75, 0.0, "B"), "C3": (89.25, 82.0, 0.0, "B"),
         "C4": (99.0, 83.5, 0.0, "B"), "R1": (99.0, 91.0, -90.0, "B"), "U1": (93.0, 84.0, 180.0, "F"),
         "U2": (101.0, 88.0, 90.0, "F")}


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def starved(ref: str, number: str, net: str, layer: str = "F.Cu", zone: str = "zone-1", pad_uuid: str = "",
            island: bool = False, at=(1.0, 2.0)) -> dict:
    """One `starved_thermal` error as KiCad's DRC report words it."""
    words = (f"Thermal relief connection to zone incomplete (layer {layer}; 4 spokes connected to isolated island)" if island
             else f"Thermal relief connection to zone incomplete (layer {layer}; zone min spoke count 2; actual 1)")
    return {"type": TYPE, "severity": "error", "description": words,
            "items": [{"description": f"Zone [{net}] on {layer}, priority 0", "uuid": zone, "pos": {"x": 0.5, "y": 0.5}},
                      {"description": f"Pad {number} [{net}] of {ref} on {layer}", "uuid": pad_uuid or f"pad-{ref}-{number}",
                       "pos": {"x": at[0], "y": at[1]}}]}


def other(kind: str, name: str = "a") -> dict:
    return {"type": kind, "severity": "error", "description": kind, "items": [{"description": "Track", "uuid": f"{kind}-{name}"}]}


# ============================================================================================= what is read
class TestWhatIsRead(unittest.TestCase):
    def test_the_pad_is_read_from_kicads_own_words(self):
        self.assertEqual(reliefs.named(starved("U2", "8", "+3V3")), {"pad": "U2.8", "net": "+3V3", "layer": "F.Cu"})
        through = {"type": TYPE, "description": "Thermal relief connection to zone incomplete (layer B.Cu; 4 spokes "
                                                "connected to isolated island)",
                   "items": [{"description": "Zone [GND] on B.Cu"}, {"description": "PTH pad 8 [GND] of J5"}]}
        self.assertEqual(reliefs.named(through), {"pad": "J5.8", "net": "GND", "layer": "B.Cu"})
        bare = {"type": TYPE, "description": "Thermal relief connection to zone incomplete",
                "items": [{"description": "Pad 2 [GND] of C6 on F.Cu"}]}
        self.assertEqual(reliefs.named(bare), {"pad": "C6.2", "net": "GND", "layer": "F.Cu"})
        self.assertEqual(reliefs.named({"type": TYPE, "items": []}), {"pad": "", "net": None, "layer": None})

    def test_newly_starved_are_those_the_input_does_not_have_in_pcbxs_own_order(self):
        before = {"violations": [starved("C1", "2", "GND")]}
        after = {"violations": [starved("U9", "1", "GND"), starved("C1", "2", "GND"), starved("U2", "8", "+3V3"),
                                other("clearance")]}
        self.assertEqual([reliefs.named(entry)["pad"] for entry in reliefs.newly(before, after)], ["U2.8", "U9.1"])
        turned = {"violations": list(reversed(after["violations"]))}                 # as KiCad may list them another time
        self.assertEqual([reliefs.named(entry)["pad"] for entry in reliefs.newly(before, turned)], ["U2.8", "U9.1"])
        # not more of them than the input has: none is new, whichever pads they are
        self.assertEqual(reliefs.newly(after, {"violations": [starved("R1", "1", "GND")]}), [])
        # a warning and an excluded finding are no errors
        quiet = dict(starved("U3", "1", "GND"), severity="warning")
        excluded = dict(starved("U4", "1", "GND"), excluded=True)
        self.assertEqual(reliefs.newly({"violations": []}, {"violations": [quiet, excluded]}), [])

    def test_the_errors_of_a_report_are_counted_by_type(self):
        report = {"violations": [starved("U2", "8", "+3V3"), other("clearance"), other("clearance", "b"),
                                 dict(other("silk_overlap"), severity="warning")]}
        self.assertEqual(dict(reliefs.counts(report)), {TYPE: 1, "clearance": 2})

    def test_why_a_mended_board_does_not_stand(self):
        first = {"unconnected": [9, 7]}
        had = {"violations": [starved("U2", "8", "+3V3"), starved("U3", "1", "+3V3"), other("clearance")]}
        better = {"violations": [starved("U3", "1", "+3V3"), other("clearance")]}
        self.assertEqual(reliefs.worse(first, {"unconnected": [9, 7]}, had, better), "")
        self.assertEqual(reliefs.worse(first, {"unconnected": [9, 6]}, had, {"violations": []}), "")
        none_less = reliefs.worse(first, {"unconnected": [9, 7]}, had, had)
        self.assertIn("2 starved thermal relief(s) on the mended board, 2 on the board as it was written", none_less)
        a_type_more = {"violations": [other("clearance"), other("clearance", "b"), other("track_dangling")]}
        said = reliefs.worse(first, {"unconnected": [9, 7]}, had, a_type_more)
        self.assertIn("clearance 1 -> 2", said)
        self.assertIn("track_dangling 0 -> 1", said)
        more_open = reliefs.worse(first, {"unconnected": [9, 8]}, had, better)
        self.assertEqual(more_open, "8 connections are open on the mended board, 7 on the board as it was written")

    def test_the_pads_that_are_left_are_named_with_the_reason_that_is_true_of_each(self):
        before = {"violations": []}
        after = {"violations": [starved("U3", "1", "+3V3"), starved("U2", "8", "+3V3"), starved("U2", "8", "+3V3", zone="zone-2")]}
        left = [{"pad": "U2.8", "net": "+3V3", "layer": "F.Cu", "why": "own spoke: no track is that wide"}]
        still = reliefs.still_starved(before, after, left, "no answer was found for it")
        self.assertEqual(still, [{"pad": "U2.8", "net": "+3V3", "layer": "F.Cu", "why": "own spoke: no track is that wide"},
                                 {"pad": "U3.1", "net": "+3V3", "layer": "F.Cu", "why": "no answer was found for it"}])
        self.assertEqual(reliefs.refusal([]), "")
        self.assertEqual(reliefs.refusal(still),
                         "starved thermal reliefs that are not mended: U2.8 (+3V3, F.Cu): own spoke: no track is that wide; "
                         "U3.1 (+3V3, F.Cu): no answer was found for it")


# ============================================================================================= settle, with stand-ins
TRACK = {"kind": "track", "net": "+3V3", "layer": "F.Cu", "start": [120.0, 110.0], "end": [121.5, 110.0], "width": 0.25}
VIA = {"kind": "via", "net": "GND", "at": [125.0, 112.0], "size": 0.6, "drill": 0.3, "layers": ["F.Cu", "B.Cu"]}
ROW = {"pad": "U1.8", "net": "+3V3", "layer": "F.Cu", "how": "own spoke", "to": "", "tracks": 1, "vias": 0, "width_mm": 0.25,
       "rules_mm": 0.15, "asked_for": "the pad's own current", "amps": 0.03, "read_as": "the pad's connection"}


class TestKiCadDecides(unittest.TestCase):
    """`settle` with stand-ins for KiCad's comparison and for the search; the real `lay` on the fixture's board."""

    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=TMP)
        self.out = Path(self.folder.name)
        self.board = self.out / FIXTURE.name
        shutil.copyfile(FIXTURE, self.board)
        self.written = self.board.read_bytes()
        self.first_report = {"violations": [starved("U1", "8", "+3V3")]}
        (self.out / "area_t.drc_before.json").write_text(json.dumps({"violations": []}), encoding="utf-8")
        (self.out / "area_t.drc_after.json").write_text(json.dumps(self.first_report), encoding="utf-8")
        self.first = {"asked": True, "ok": False, "added": {TYPE: [0, 1]}, "unconnected": [9, 9],
                      "reports": ["area_t.drc_before.json", "area_t.drc_after.json"]}
        self.again = {"before": {"errors_by_type": {}}, "filled": reliefs.filled_copy(self.out, FIXTURE.name)}
        self.ready = SimpleNamespace(project=None, classes={}, rules={"nets": {}}, layer_plan=None)
        self.asked_again = []
        self.lines = []

    def tearDown(self):
        self.folder.cleanup()

    def finder(self, pieces=(TRACK,), mended=(ROW,), left=()):
        def find(filled, before_report, after_report, project, classes, rules, layer_plan, log=None):
            self.assertEqual(Path(filled), self.again["filled"])
            self.assertEqual((before_report, after_report), ({"violations": []}, self.first_report))
            return {"starved": len(after_report["violations"]), "mended": [dict(row) for row in mended],
                    "left": [dict(row) for row in left], "pieces": [dict(piece) for piece in pieces]}
        return find

    def compare(self, report: dict, **answer):
        """KiCad's second word: its report of the mended board, written where the comparison writes it."""
        said = {"asked": True, "ok": not answer.get("added"), "added": {}, "unconnected": [9, 9],
                "reports": list(self.first["reports"])}
        said.update(answer)

        def asked(out, name, input_board, board_path, again=None):
            self.asked_again.append({"name": name, "input": Path(input_board), "again": again,
                                     "board": Path(board_path).read_bytes()})
            (Path(out) / f"{name}.drc_after.json").write_text(json.dumps(report), encoding="utf-8")
            return said
        return asked, said

    def settle(self, compare, finder):
        return reliefs.settle(self.out, "area_t", FIXTURE, self.board, self.first, self.again, self.ready,
                              log=self.lines.append, compare=compare, finder=finder)

    def as_written(self) -> Path:
        return reliefs.scratch_of(self.out) / "as_written" / FIXTURE.name

    def stands_as_written(self):
        self.assertEqual(self.board.read_bytes(), self.written)
        self.assertEqual(json.loads((self.out / "area_t.drc_after.json").read_text(encoding="utf-8")), self.first_report)

    def test_the_mended_board_stands_where_kicad_names_the_pad_no_more_and_nothing_new(self):
        compare, second = self.compare({"violations": []})
        asked, told = self.settle(compare, self.finder())
        self.assertIs(asked, second)
        self.assertEqual((told["starved"], told["kept"], told["kicad_asked_again"], told["why"]), (1, True, True, ""))
        self.assertEqual((told["mended"], told["left"], told["still"]), ([ROW], [], []))
        # KiCad was asked ONCE more, about the mended board, with the same `again` (the input is not asked again)
        self.assertEqual(len(self.asked_again), 1)
        call = self.asked_again[0]
        self.assertEqual((call["name"], call["input"]), ("area_t", FIXTURE))
        self.assertIs(call["again"], self.again)
        self.assertEqual(call["board"], self.board.read_bytes())
        # the board: what was written and ONE track more, of +3V3 on F.Cu where the search put it
        self.assertNotEqual(self.board.read_bytes(), self.written)
        self.assertEqual(self.as_written().read_bytes(), self.written)
        board = Board.load(self.board)
        self.assertEqual((len(board.tracks), len(board.vias)), (1, 0))
        track = board.tracks[0]
        self.assertEqual((track.net, track.layer, tuple(track.start), tuple(track.end), track.width, track.locked),
                         ("+3V3", "F.Cu", (120.0, 110.0), (121.5, 110.0), 0.25, False))
        self.assertTrue(any("mended" in line for line in self.lines), self.lines)

    def test_a_type_of_error_more_takes_the_mend_back_board_and_report(self):
        compare, _second = self.compare({"violations": [other("clearance")]}, added={"clearance": [0, 1]})
        asked, told = self.settle(compare, self.finder())
        self.assertIs(asked, self.first)
        self.assertEqual((told["kept"], told["mended"], told["kicad_asked_again"]), (False, [], True))
        self.assertIn("clearance 0 -> 1", told["why"])
        self.stands_as_written()
        self.assertEqual([(row["pad"], row["net"], row["layer"]) for row in told["left"]], [("U1.8", "+3V3", "F.Cu")])
        self.assertIn("taken back", told["left"][0]["why"])
        self.assertEqual([row["pad"] for row in told["still"]], ["U1.8"])
        self.assertIn("clearance 0 -> 1", told["still"][0]["why"])

    def test_a_connection_more_open_takes_the_mend_back(self):
        compare, _second = self.compare({"violations": []}, unconnected=[9, 10])
        asked, told = self.settle(compare, self.finder())
        self.assertIs(asked, self.first)
        self.assertEqual(told["why"], "10 connections are open on the mended board, 9 on the board as it was written")
        self.stands_as_written()

    def test_a_mend_kicad_does_not_count_is_taken_back(self):
        compare, _second = self.compare(self.first_report, added={TYPE: [0, 1]})
        asked, told = self.settle(compare, self.finder())
        self.assertIs(asked, self.first)
        self.assertIn("the copper mended none", told["why"])
        self.stands_as_written()

    def test_kicad_is_not_asked_again_where_no_copper_was_found(self):
        left = [{"pad": "U1.8", "net": "+3V3", "layer": "F.Cu", "why": "own spoke: rules.json asks 9 mm - no track is that wide",
                 "said": "Thermal relief connection to zone incomplete"}]
        compare, _second = self.compare({"violations": []})
        asked, told = self.settle(compare, self.finder(pieces=(), mended=(), left=left))
        self.assertIs(asked, self.first)
        self.assertEqual(self.asked_again, [])
        self.assertEqual((told["kept"], told["kicad_asked_again"], told["mended"], told["left"]), (False, False, [], left))
        self.assertEqual(told["still"], [{"pad": "U1.8", "net": "+3V3", "layer": "F.Cu", "why": left[0]["why"]}])
        self.stands_as_written()
        self.assertFalse(self.as_written().exists())

    def test_a_search_that_raises_costs_the_run_nothing(self):
        def broken(*_arguments, **_options):
            raise RuntimeError("boom")

        compare, _second = self.compare({"violations": []})
        with mock.patch("traceback.print_exc"):
            asked, told = self.settle(compare, broken)
        self.assertIs(asked, self.first)
        self.assertEqual(self.asked_again, [])
        self.assertEqual((told["kept"], told["starved"]), (False, 1))
        self.assertIn("RuntimeError: boom", told["why"])
        self.assertEqual([(row["pad"], row["why"]) for row in told["still"]], [("U1.8", told["why"])])
        self.stands_as_written()

    def test_where_kicad_cannot_be_asked_about_the_mended_board_it_is_taken_back(self):
        def no_kicad(*_arguments, **_options):
            raise OSError("KiCad is not there")

        with mock.patch("traceback.print_exc"):
            asked, told = self.settle(no_kicad, self.finder())
        self.assertIs(asked, self.first)
        self.assertIn("could not be asked about the mended board (OSError: KiCad is not there)", told["why"])
        self.assertEqual((told["kept"], told["kicad_asked_again"]), (False, False))
        self.stands_as_written()

    def test_pieces_that_cannot_be_laid_leave_the_board_as_it_was_written(self):
        nowhere = dict(TRACK, layer="In7.Cu")                                       # the fixture has two copper layers
        compare, _second = self.compare({"violations": []})
        with mock.patch("traceback.print_exc"):
            asked, told = self.settle(compare, self.finder(pieces=(nowhere,)))
        self.assertIs(asked, self.first)
        self.assertEqual(self.asked_again, [])
        self.assertIn("the pieces could not be laid on the board", told["why"])
        self.stands_as_written()

    def test_of_two_pads_one_is_mended_and_the_other_is_named_with_its_reason(self):
        self.first_report = {"violations": [starved("U1", "8", "+3V3"), starved("U2", "8", "+3V3")]}
        (self.out / "area_t.drc_after.json").write_text(json.dumps(self.first_report), encoding="utf-8")
        self.first["added"] = {TYPE: [0, 2]}
        left = [{"pad": "U2.8", "net": "+3V3", "layer": "F.Cu", "why": "no track from the pad to its pour passes the exact check",
                 "said": ""}]
        compare, second = self.compare({"violations": [starved("U2", "8", "+3V3")]}, added={TYPE: [0, 1]})
        asked, told = self.settle(compare, self.finder(left=left))
        self.assertIs(asked, second)                                                # the board that stands is still refused ...
        self.assertFalse(asked["ok"])
        self.assertEqual((told["starved"], told["kept"], told["mended"], told["left"]), (2, True, [ROW], left))
        self.assertEqual(told["still"], [{"pad": "U2.8", "net": "+3V3", "layer": "F.Cu", "why": left[0]["why"]}])
        self.assertEqual(reliefs.refusal(told["still"]),                             # ... and the refusal names the pad that is left
                         "starved thermal reliefs that are not mended: U2.8 (+3V3, F.Cu): no track from the pad to its pour "
                         "passes the exact check")
        self.assertEqual(len(Board.load(self.board).tracks), 1)


# ============================================================================================= lay
class TestThePiecesOnTheBoard(unittest.TestCase):
    def test_the_same_board_and_pieces_give_the_same_bytes_and_nothing_else_changes(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            home = Path(folder)
            one = reliefs.lay(FIXTURE, [TRACK, VIA], home / "one" / FIXTURE.name)
            two = reliefs.lay(FIXTURE, [TRACK, VIA], home / "two" / FIXTURE.name)
            self.assertEqual(one.read_bytes(), two.read_bytes())
            board = Board.load(one)
            self.assertEqual((len(board.tracks), len(board.vias)), (1, 1))
            via = board.vias[0]
            self.assertEqual((via.net, (via.x, via.y), via.size, via.drill, tuple(via.layer_pair), via.locked),
                             ("GND", (125.0, 112.0), 0.6, 0.3, ("F.Cu", "B.Cu"), False))
            # every line of the board as it was is still there, in its order: the pieces are the only difference
            lines = iter(one.read_text(encoding="utf-8").splitlines())
            self.assertTrue(all(line in lines for line in FIXTURE.read_text(encoding="utf-8").splitlines()))


# ============================================================================================= drc_compare(again=)
class TestTheInputIsAskedOnce(unittest.TestCase):
    def test_a_second_comparison_does_not_ask_kicad_about_the_input_and_the_fill_is_kept(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            out = Path(folder)
            asked_of = []
            errors = {"in.kicad_pcb": [{}], "out.kicad_pcb": [{TYPE: 1}, {}]}       # the result: starved, then mended

            def judge(path, parity=True, refill=True, work_dir=None, context_of=None, **_more):
                name = Path(path).name
                asked_of.append(name)
                work = Path(work_dir)
                work.mkdir(parents=True, exist_ok=True)
                counted = errors[name].pop(0)
                report = work / "drc.json"
                report.write_text(json.dumps({"violations": [starved("U1", "8", "+3V3")] if counted else []}), encoding="utf-8")
                filled = work / "filled.kicad_pcb"
                filled.write_text(f"filled {name} {len(asked_of)}", encoding="utf-8")
                return {"report": report, "filled_board": filled, "errors_by_type": dict(counted), "unconnected": 3,
                        "kicad_version": "9.0.6"}

            again = {"filled": out / "work" / "kept" / "filled.kicad_pcb"}
            with mock.patch("pcbx.checker.drc.run", side_effect=judge):
                first = runfolder.drc_compare(out, "area_t", out / "in.kicad_pcb", out / "out.kicad_pcb", again=again)
                self.assertEqual(asked_of, ["in.kicad_pcb", "out.kicad_pcb"])
                self.assertEqual((first["ok"], first["added"]), (False, {TYPE: [0, 1]}))
                self.assertEqual(again["before"]["errors_by_type"], {})
                self.assertEqual(again["filled"].read_text(encoding="utf-8"), "filled out.kicad_pcb 2")
                second = runfolder.drc_compare(out, "area_t", out / "in.kicad_pcb", out / "out.kicad_pcb", again=again)
            self.assertEqual(asked_of, ["in.kicad_pcb", "out.kicad_pcb", "out.kicad_pcb"])       # the input: once
            self.assertEqual((second["ok"], second["added"], second["reports"]), (True, {}, first["reports"]))
            self.assertEqual(again["filled"].read_text(encoding="utf-8"), "filled out.kicad_pcb 3")
            self.assertEqual(json.loads((out / "area_t.drc_after.json").read_text(encoding="utf-8")), {"violations": []})
            self.assertEqual(json.loads((out / "area_t.drc_before.json").read_text(encoding="utf-8")), {"violations": []})
            self.assertFalse((out / "drc").exists())                                 # the judge's scratch is gone


# ============================================================================================= find, on a board with its fills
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
	(net 1 "G")
	(net 2 "S")
"""
CODES = {"G": 1, "S": 2}


def footprint(ref: str, x: float, y: float, pad_text: str, number: int, layer: str = "F.Cu") -> str:
    tail = f"{number:02d}"
    return f"""	(footprint "T:P" (layer "{layer}") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -4 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 4 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		{pad_text.replace("UUID", pad_uuid(number))}
	)
"""


def pad_uuid(number: int) -> str:
    return f"00000000-0000-4000-8000-0000000003{number:02d}"


def through(ref: str, x: float, y: float, net: str, number: int) -> str:
    return footprint(ref, x, y, f'(attr through_hole)\n\t\t(pad "1" thru_hole circle (at 0 0) (size 1.7 1.7) (drill 1.0) '
                                f'(layers "*.Cu" "*.Mask") (net {CODES[net]} "{net}") (uuid "UUID"))', number)


def smd(ref: str, x: float, y: float, width: float, height: float, net: str, number: int) -> str:
    return footprint(ref, x, y, f'(attr smd)\n\t\t(pad "1" smd rect (at 0 0) (size {width} {height}) (layers "F.Cu") '
                                f'(net {CODES[net]} "{net}") (uuid "UUID"))', number)


def points(box) -> str:
    x0, y0, x1, y1 = box
    return f"(xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1})"


def written_board(folder: Path, parts: str, fills: dict, layers=("F.Cu", "B.Cu")) -> Path:
    """A 20 x 20 mm two-layer board (corner 10, 10) with `parts` and ONE zone of net G written WITH its fills
    (`fills`: layer -> boxes), thermal gap and spoke width 0.3 mm - as KiCad would have saved it filled."""
    text = HEAD + parts
    named = " ".join(f'"{layer}"' for layer in layers)
    text += f"""	(zone (net 1) (net_name "G") (layers {named}) (uuid "{ZONE}") (hatch edge 0.5)
		(connect_pads (clearance 0.2)) (min_thickness 0.2) (filled_areas_thickness no)
		(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3))
		(polygon (pts {points((11, 11, 29, 29))}))
"""
    for layer in layers:
        for box in fills.get(layer, ()):
            text += f'		(filled_polygon (layer "{layer}") (pts {points(box)}))\n'
    text += """	)
	(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "piece.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    return path


def island_board(folder: Path) -> Path:
    """The through-hole pad J1.1 of G at 20, 20: on B.Cu its spokes end on a piece of G's pour that only this pad
    touches (PIECE; a strip far from it is the rest of that fill); G's pour on F.Cu is whole and C1.1 holds it."""
    parts = through("J1", 20, 20, "G", 1) + smd("C1", 13, 13, 1.0, 1.0, "G", 2) + smd("R1", 27, 27, 0.6, 0.6, "S", 3)
    return written_board(folder, parts, {"F.Cu": [(11, 11, 29, 29)], "B.Cu": [PIECE, (11, 11, 29, 16)]})


def one_spoke_board(folder: Path) -> Path:
    """The pad U1.1 of G on F.Cu at 20, 20 (1 x 1 mm) in G's pour: the fill keeps 0.3 mm from it all round and
    reaches it with ONE spoke, to the right. C1.1 of G stands 9.9 mm away: no pad of the net is beside it."""
    parts = smd("U1", 20, 20, 1.0, 1.0, "G", 1) + smd("C1", 13, 13, 1.0, 1.0, "G", 2) + smd("R1", 27, 27, 0.6, 0.6, "S", 3)
    ring = [(11, 11, 19.2, 29), (20.8, 11, 29, 29), (19.2, 11, 20.8, 19.2), (19.2, 20.8, 20.8, 29)]
    spoke = (20.4, 19.85, 20.8, 20.15)
    return written_board(folder, parts, {"F.Cu": ring + [spoke]}, layers=("F.Cu",))


def in_force_of(path: Path):
    """A project that has no rules of its own beside the board (pcbx.designrules.Rules: KiCad's defaults)."""
    return SimpleNamespace(pro=None, dru=None, dir=path.parent, name=path.stem)


class TestTheAnswerIsFoundOnTheFill(unittest.TestCase):
    """`find` with the real router of the last stage, pcbx.place.mend and pcbx.route.islands - without KiCad."""

    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=TMP)
        self.home = Path(self.folder.name) / uuid.uuid4().hex[:6]
        self.lines = []

    def tearDown(self):
        self.folder.cleanup()

    def find(self, path: Path, after: dict):
        return reliefs.find(path, {"violations": []}, after, in_force_of(path), {}, {"nets": {}}, None, log=self.lines.append)

    def test_a_pad_with_one_spoke_gets_a_track_that_ends_on_its_pour(self):
        path = one_spoke_board(self.home)
        before = sha(path)
        told = self.find(path, {"violations": [starved("U1", "1", "G", zone=ZONE, pad_uuid=pad_uuid(1), at=(20.0, 20.0))]})
        self.assertEqual((told["starved"], told["left"]), (1, []), (told, self.lines))
        self.assertEqual(len(told["mended"]), 1)
        row = told["mended"][0]
        self.assertEqual((row["pad"], row["net"], row["layer"], row["vias"], row["to"]), ("U1.1", "G", "F.Cu", 0, ""))
        self.assertIn(row["how"], ("own spoke", reliefs.ALONG))
        self.assertEqual(row["tracks"], len(told["pieces"]))
        self.assertGreaterEqual(row["width_mm"], row["rules_mm"])
        fill = shapely.unary_union([shapely.box(*box) for box in
                                    [(11, 11, 19.2, 29), (20.8, 11, 29, 29), (19.2, 11, 20.8, 19.2), (19.2, 20.8, 20.8, 29)]])
        for piece in told["pieces"]:
            self.assertEqual((piece["kind"], piece["net"], piece["layer"]), ("track", "G", "F.Cu"))
        first, last = told["pieces"][0], told["pieces"][-1]
        self.assertEqual(tuple(first["start"]), (20.0, 20.0))                       # it leaves the pad at its centre ...
        self.assertTrue(fill.contains(shapely.Point(last["end"])), last["end"])     # ... and ends on the fill
        self.assertEqual(sha(path), before, "the board KiCad filled is only read")
        self.assertTrue(any("manual spoke" in line for line in self.lines), self.lines)

    def island(self, switch_on: bool):
        path = island_board(self.home)
        real = improve.on
        after = {"violations": [starved("J1", "1", "G", layer="B.Cu", zone=ZONE, pad_uuid=pad_uuid(1), island=True,
                                        at=(20.0, 20.0))]}
        with mock.patch("pcbx.improve.on", side_effect=lambda change: switch_on if change == reliefs.ISLAND_SWITCH else real(change)):
            return path, sha(path), self.find(path, after)

    def test_spokes_that_end_on_a_piece_of_pour_on_the_pad_alone_get_one_via(self):
        path, before, told = self.island(True)
        self.assertEqual((told["starved"], told["left"]), (1, []), (told, self.lines))
        row = told["mended"][0]
        self.assertEqual((row["pad"], row["net"], row["layer"], row["tracks"], row["vias"]), ("J1.1", "G", "B.Cu", 0, 1))
        self.assertIn("hangs on this pad alone", row["how"])
        self.assertEqual(len(told["pieces"]), 1)
        via = told["pieces"][0]
        self.assertEqual((via["kind"], via["net"], via["layers"]), ("via", "G", ["F.Cu", "B.Cu"]))
        self.assertEqual(row["at"], [[round(via["at"][0], 4), round(via["at"][1], 4)]])
        self.assertEqual((row["size_mm"], row["drill_mm"]), (via["size"], via["drill"]))
        land = shapely.Point(via["at"]).buffer(via["size"] / 2.0)
        self.assertTrue(shapely.box(*PIECE).buffer(1e-6).contains(land), via["at"])  # its whole land on the piece
        self.assertEqual(sha(path), before, "the board KiCad filled is only read")
        # ... and the piece is laid as it was found
        laid = reliefs.lay(path, told["pieces"], self.home / "laid" / path.name)
        self.assertEqual([(item.net, round(item.x, 4), round(item.y, 4)) for item in Board.load(laid).vias],
                         [("G", row["at"][0][0], row["at"][0][1])])

    def test_without_the_switch_of_the_island_via_the_pad_is_left_and_the_reason_says_so(self):
        _path, _before, told = self.island(False)
        self.assertEqual((told["mended"], told["pieces"]), ([], []))
        self.assertEqual([(row["pad"], row["net"], row["layer"]) for row in told["left"]], [("J1.1", "G", "B.Cu")])
        self.assertIn("a track onto that piece joins it to nothing more", told["left"][0]["why"])
        self.assertIn("behind the switch V2-ISLAND-VIA, which is off", told["left"][0]["why"])

    def test_a_finding_that_names_no_pad_of_the_board_is_left_with_its_reason(self):
        path = one_spoke_board(self.home)
        told = self.find(path, {"violations": [starved("U7", "3", "G", zone=ZONE, pad_uuid="no-such-pad")]})
        self.assertEqual((told["starved"], told["mended"], told["pieces"]), (1, [], []))
        self.assertEqual([(row["pad"], row["why"]) for row in told["left"]],
                         [("U7.3", "pcbx finds no pad of the board for KiCad's finding")])

    def test_nothing_is_built_where_kicad_names_no_new_starved_relief(self):
        with mock.patch("pcbx.route.core.Router", side_effect=AssertionError("no router is built")):
            told = reliefs.find(self.home / "no_such_board.kicad_pcb", {"violations": []}, {"violations": [other("clearance")]},
                                None, {}, {"nets": {}}, None)
        self.assertEqual(told, {"starved": 0, "mended": [], "left": [], "pieces": []})


# ============================================================================================= with KiCad
@unittest.skipIf(QUICK, "PCBX_QUICK: KiCad moves the parts, fills and checks the RP2040 board several times")
class TestTheCheckersCase(unittest.TestCase):
    """public_rp2040_minimal with its regulator and its memory in the pentagon of C-603's measure (2026-12-07 19:38):
    KiCad finds U2.8 of +3V3 on F.Cu with ONE spoke where the project asks for two - `area place` refused the board
    for it; the last stage of `pcbx all` would have mended it."""

    def test_the_starved_relief_is_mended_and_kicad_names_it_no_more(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            out = Path(folder) / "out"
            out.mkdir()
            project = Project.open(RP2040_PLACE)
            input_hash = sha(project.pcb_path)
            board = Board.load(project.pcb_path)
            for ref, (x, y, rot, side) in POSES.items():                          # where the CHECKER's run placed them
                board.move_footprint(ref, x, y, rot, side)
            kicad.copy_project_context(project.dir, out, project.name)
            placed = board.save(out / project.pcb_path.name)                      # KiCad's own code moves the parts
            again = {"filled": reliefs.filled_copy(out, placed.name)}
            first = runfolder.drc_compare(out, "area_two", project.pcb_path, placed, again=again)
            self.assertEqual(first["added"].get(TYPE), [0, 1], first["added"])
            ready = place_module.prepare(project.copy_to(out / "work"))
            written = placed.read_bytes()
            lines = []
            asked, told = reliefs.settle(out, "area_two", project.pcb_path, placed, first, again, ready, log=lines.append)
            self.assertTrue(told["kept"], (told, lines))
            self.assertEqual((told["starved"], [row["pad"] for row in told["mended"]], told["left"], told["still"]),
                             (1, ["U2.8"], [], []))
            row = told["mended"][0]
            self.assertEqual((row["net"], row["layer"], row["vias"]), ("+3V3", "F.Cu", 0))
            self.assertGreaterEqual(row["tracks"], 1)
            self.assertGreaterEqual(row["width_mm"], row["rules_mm"])
            # KiCad: the pad is named no more, no type of error is new, not one connection more is open
            self.assertNotIn(TYPE, asked["added"])
            self.assertEqual(set(asked["added"]) - set(first["added"]), set())
            self.assertLessEqual(asked["unconnected"][1], first["unconnected"][1])
            after_report = json.loads((out / "area_two.drc_after.json").read_text(encoding="utf-8"))
            self.assertEqual(reliefs.counts(after_report).get(TYPE, 0), 0)
            # the board: as it was written, and the track(s) of +3V3 on F.Cu that leave the pad
            kept = reliefs.scratch_of(out) / "as_written" / placed.name
            self.assertEqual(kept.read_bytes(), written)
            mended, before = Board.load(placed), Board.load(kept)
            known = {track.uuid for track in before.tracks}
            new = [track for track in mended.tracks if track.uuid not in known]
            self.assertEqual((len(new), len(mended.vias)), (row["tracks"], len(before.vias)))
            self.assertEqual({(track.net, track.layer) for track in new}, {("+3V3", "F.Cu")})
            pad = mended.pad("U2.8")
            self.assertTrue(any(abs(track.start[0] - pad.pos[0]) < 1e-6 and abs(track.start[1] - pad.pos[1]) < 1e-6
                                for track in new), [(track.start, track.end) for track in new])
            self.assertEqual(sha(project.pcb_path), input_hash)                   # the input is never written

    def test_the_command_places_the_area_and_is_not_refused(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            home = Path(folder)
            areas = area_file(home, RP2040_PLACE, None, "two", PENTAGON, blocks=["U1_ldo", "U2_memory"])
            out = home / "out_two"
            code, document = run_area(self, "place", RP2040_PLACE, "--id", "two", "--areas", areas, "--out", out)
            result = document["result"]
            self.assertIsNotNone(result, document["errors"])
            self.assertEqual((code, document["errors"]), (0, []), document["errors"])
            self.assertEqual((result["state"], result["placed"], result["outside"]), ("placed", 7, []))
            drc = result["drc"]
            self.assertEqual((drc["asked"], drc["ok"], drc["added"]), (True, True, {}))
            thermal = result["thermal_reliefs"]
            if thermal is not None:               # the placement of 2026-12-07 starves U2.8; another one may starve none
                self.assertEqual((thermal["kept"], thermal["still"], thermal["why"]), (True, [], ""))
                self.assertGreaterEqual(len(thermal["mended"]), 1)
                self.assertTrue(any("starved thermal reliefs" in text for text in document["warnings"]), document["warnings"])
            self.assertEqual(result["board_sha256"], sha(out / "RP2040_minimal.kicad_pcb"))
            self.assertEqual(json.loads((out / "area_two.place.json").read_text(encoding="utf-8"))["thermal_reliefs"], thermal)


if __name__ == "__main__":
    unittest.main()
