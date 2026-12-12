"""
What `pcbx area place` and `pcbx area prove` read exactly (task A-108; decisions D-039 and D-040).

  * D-039 (1) - AN EXIT IS AN OPEN TRACK END until the board-level job joins it. Where a project counts KiCad's
    `track_dangling` as an error, the dangling ends that stand on an exit of THIS area the router reached are named
    (`drc.exits_dangling`) and are no error the proof added; every other dangling end counts
    (pcbx.area.runfolder.exits_dangling, drc_compare(..., exits=)).
  * D-039 (2) - AN OPEN CONNECTION OF A NET THAT LIVES ON A PLANE OR A REGION is no failing row of the proof: it
    stands under that net's `waits` entry (`open`) and the state is `waits_for_vias` (pcbx.area.prove.Proof).
  * D-040 (1) - A RULE AREA DRAWN WITH KiCad's DEFAULTS IS A VALID AREA: KiCad's new rule area forbids tracks, vias
    and pads. The rule area that IS the area is no keep-out for its own run: the working copy's board gets the three
    words `allowed` before anything reads it, the board that is written carries them, the result says so
    (pcbx.area.model.allow_in_own_rule_area, own_rule_area; `result.rule_area` of `pcbx area place`).
  * D-040 (2) - AN AREA IN WHICH NO PART CAN STAND SAYS SO AT ONCE: a part for which no place can be legal - the
    whole room lies in a rule area that keeps it out, or the part is larger than the room - is refused before the
    placer looks at a place (pcbx.area.place.cannot_stand); where every part is refused the placer is not started.
  * A-102's ways out are kept for an anchor that keeps its place too.
"""
import hashlib
import json
import os
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from shapely.geometry import box

from pcbx import improve, sexpr
from pcbx.area import SWITCH, Area, AreaSet, Index, rule_area_expr
from pcbx.area import model as area_model
from pcbx.area import place as place_module
from pcbx.area import prove as prove_module
from pcbx.area import runfolder
from pcbx.area.place import SWITCH as PLACE_SWITCH
from pcbx.board import Board
from pcbx.place.loop import Options
from pcbx.project import Project
from pcbx.tests.test_area_place import BUCK_BOX, FIXTURE, MCU_BOX, fixture_classes, placed_scene, run_area, scene

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
RULE_AREAS = ROOT / "pcbx" / "tests" / "fixtures" / "a" / "rule_areas.kicad_pcb"     # saved by KiCad 9.0.6: three rule areas
KICADS_OWN = "(tracks not_allowed)", "(vias not_allowed)", "(pads not_allowed)"     # what a NEW rule area of KiCad 9 says

_ENV_BEFORE = {}


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [SWITCH, PLACE_SWITCH, prove_module.SWITCH]))


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ============================================================================================= D-039 (1): the exits
def track(uuid, net, layer, start, end):
    return types.SimpleNamespace(uuid=uuid, net=net, layer=layer, start=start, end=end)


class _Pad:
    def __init__(self, net, at, layers=("F.Cu",)):
        self.net, self.at, self.copper_layers = net, at, layers

    def polygon(self, _layer=None):
        return box(self.at[0] - 0.5, self.at[1] - 0.5, self.at[0] + 0.5, self.at[1] + 0.5)


class _Board:
    """As much of pcbx.board.Board as the reading of a dangling end asks for."""

    def __init__(self, tracks, vias=(), pads=()):
        self.tracks, self.vias, self.pads = list(tracks), list(vias), list(pads)

    def net_pads(self):
        found = {}
        for pad in self.pads:
            found.setdefault(pad.net, []).append(pad)
        return found


def dangling(uuid, severity="error", **more):
    return dict({"type": "track_dangling", "severity": severity, "description": "Track has unconnected end",
                 "items": [{"uuid": uuid, "description": "Track", "pos": {"x": 0, "y": 0}}]}, **more)


def an_area_with_one_exit():
    """A pad of SIG at (2, 5), its track to the area's edge at x = 10: the exit. -> (board, the proof's pins)"""
    board = _Board([track("t1", "SIG", "F.Cu", (2.0, 5.0), (6.0, 5.0)), track("t2", "SIG", "F.Cu", (6.0, 5.0), (10.0, 5.0))],
                   pads=[_Pad("SIG", (2.0, 5.0))])
    pins = [{"net": "SIG", "layer": "F.Cu", "at": [10.0, 5.0], "ok": True}]
    return board, pins


class TestADanglingEndThatIsAnExit(unittest.TestCase):
    def test_the_end_on_a_reached_exit_is_named(self):
        board, pins = an_area_with_one_exit()
        found = runfolder.exits_dangling({"violations": [dangling("t2")]}, board, pins)
        self.assertEqual(found, [{"net": "SIG", "at": [10.0, 5.0], "layer": "F.Cu", "track": "t2"}])

    def test_only_an_error_that_is_not_excluded(self):
        board, pins = an_area_with_one_exit()
        self.assertEqual(runfolder.exits_dangling({"violations": [dangling("t2", severity="warning")]}, board, pins), [])
        self.assertEqual(runfolder.exits_dangling({"violations": [dangling("t2", excluded=True)]}, board, pins), [])
        other = dict(dangling("t2"), type="via_dangling")
        self.assertEqual(runfolder.exits_dangling({"violations": [other]}, board, pins), [])

    def test_an_exit_the_router_did_not_reach_sets_nothing_apart(self):
        board, pins = an_area_with_one_exit()
        pins[0]["ok"] = False
        self.assertEqual(runfolder.exits_dangling({"violations": [dangling("t2")]}, board, pins), [])
        self.assertEqual(runfolder.exits_dangling({"violations": [dangling("t2")]}, board, []), [])

    def test_every_other_dangling_end_counts(self):
        board, pins = an_area_with_one_exit()
        board.tracks.append(track("t3", "SIG", "F.Cu", (6.0, 5.0), (7.0, 8.0)))          # a stub that ends nowhere
        board.tracks.append(track("t4", "SIG", "B.Cu", (9.0, 5.0), (10.0, 5.0)))         # at the exit's place, another layer
        board.tracks.append(track("t5", "OTHER", "F.Cu", (9.0, 5.0), (10.0, 5.0)))       # ... and another net
        report = {"violations": [dangling("t2"), dangling("t3"), dangling("t4"), dangling("t5"), dangling("no such track")]}
        self.assertEqual([entry["track"] for entry in runfolder.exits_dangling(report, board, pins)], ["t2"])

    def test_an_end_that_is_not_free_is_no_exit_left_open(self):
        board, pins = an_area_with_one_exit()
        board.vias.append(types.SimpleNamespace(net="SIG", x=10.0, y=5.0, size=0.6))      # a via stands on the exit
        self.assertEqual(runfolder.exits_dangling({"violations": [dangling("t2")]}, board, pins), [])
        board, pins = an_area_with_one_exit()
        board.tracks.append(track("t6", "SIG", "F.Cu", (10.0, 5.0), (10.0, 7.0)))         # another track of the net ends there
        self.assertEqual(runfolder.exits_dangling({"violations": [dangling("t2")]}, board, pins), [])
        board, pins = an_area_with_one_exit()
        board.pads.append(_Pad("SIG", (10.2, 5.0)))                                        # a pad of the net covers the end
        self.assertEqual(runfolder.exits_dangling({"violations": [dangling("t2")]}, board, pins), [])

    def test_the_place_is_the_exits_own_to_the_digit_it_is_written_with(self):
        board, pins = an_area_with_one_exit()
        board.tracks[1].end = (10.00004, 5.0)                                              # the same place, KiCad's rounding
        self.assertEqual(len(runfolder.exits_dangling({"violations": [dangling("t2")]}, board, pins)), 1)
        board.tracks[1].end = (9.98, 5.0)                                                  # 20 um short of the edge: no exit
        self.assertEqual(runfolder.exits_dangling({"violations": [dangling("t2")]}, board, pins), [])


class TestTheCompareSetsTheExitsApart(unittest.TestCase):
    """drc_compare with the proof's pins: KiCad's totals stay KiCad's, the exits are no added error."""

    def compare(self, after_violations, pins, before_errors=None, board=None):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            out = Path(folder)
            reports = {}
            for when, violations in (("before", []), ("after", after_violations)):
                reports[when] = out / f"kicad_{when}.json"
                reports[when].write_text(json.dumps({"violations": violations}), encoding="utf-8")
            counted = {}
            for entry in after_violations:
                if entry["severity"] == "error":
                    counted[entry["type"]] = counted.get(entry["type"], 0) + 1
            answers = {"in.kicad_pcb": {"report": reports["before"], "errors_by_type": dict(before_errors or {}), "unconnected": 4,
                                        "kicad_version": "9.0.6"},
                       "out.kicad_pcb": {"report": reports["after"], "errors_by_type": counted, "unconnected": 1,
                                         "kicad_version": "9.0.6"}}

            def judge(path, **_options):
                return answers[Path(path).name]

            with mock.patch("pcbx.checker.drc.run", side_effect=judge), \
                    mock.patch("pcbx.board.Board.load", return_value=board if board is not None else an_area_with_one_exit()[0]):
                return runfolder.drc_compare(out, "area_t.prove", out / "in.kicad_pcb", out / "out.kicad_pcb", exits=pins)

    def test_the_exits_are_no_added_error(self):
        _board, pins = an_area_with_one_exit()
        asked = self.compare([dangling("t2")], pins)
        self.assertEqual((asked["ok"], asked["added"], asked["errors"]), (True, {}, [0, 1]))      # KiCad's own total stays
        self.assertEqual(asked["exits_dangling"], [{"net": "SIG", "at": [10.0, 5.0], "layer": "F.Cu", "track": "t2"}])
        self.assertEqual(asked["unconnected"], [4, 1])

    def test_another_dangling_end_is_still_an_added_error(self):
        board, pins = an_area_with_one_exit()
        board.tracks.append(track("t3", "SIG", "F.Cu", (6.0, 5.0), (7.0, 8.0)))
        asked = self.compare([dangling("t2"), dangling("t3")], pins, board=board)
        self.assertEqual((asked["ok"], asked["added"]), (False, {"track_dangling": [0, 1]}))
        self.assertEqual([entry["track"] for entry in asked["exits_dangling"]], ["t2"])
        # ... and so is every other type, whatever the exits are
        short = {"type": "shorting_items", "severity": "error", "items": []}
        asked = self.compare([dangling("t2"), short], pins)
        self.assertEqual((asked["ok"], asked["added"]), (False, {"shorting_items": [0, 1]}))

    def test_without_pins_every_dangling_end_counts(self):
        """`pcbx area place`, and the board-level job when it has ended: no exemption."""
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            out = Path(folder)
            report = out / "kicad.json"
            report.write_text(json.dumps({"violations": [dangling("t2")]}), encoding="utf-8")
            answers = iter([{"report": report, "errors_by_type": {}, "unconnected": 0, "kicad_version": "9.0.6"},
                            {"report": report, "errors_by_type": {"track_dangling": 1}, "unconnected": 0, "kicad_version": "9.0.6"}])
            with mock.patch("pcbx.checker.drc.run", side_effect=lambda *_a, **_k: next(answers)):
                asked = runfolder.drc_compare(out, "area_t", out / "in.kicad_pcb", out / "out.kicad_pcb")
        self.assertEqual((asked["ok"], asked["added"]), (False, {"track_dangling": [0, 1]}))
        self.assertNotIn("exits_dangling", asked)

    def test_an_empty_list_of_pins_is_a_proof_without_exits(self):
        asked = self.compare([dangling("t2")], [])
        self.assertEqual((asked["ok"], asked["added"], asked["exits_dangling"]), (False, {"track_dangling": [0, 1]}, []))


# ============================================================================================= D-039 (2): plane nets
def a_proof(open_rows, waits=()):
    """A Proof made of what the router and the pins said - no board, no router."""
    area = Area("t", [(0, 0), (10, 0), (10, 10), (0, 10)], ["F.Cu", "B.Cu"])
    found = {"pins": [], "unserved": [], "budget": {}, "edge_mm": 40.0,
             "nets": {"GND": {"kind": "plane", "inside": ["C1.2", "U1.3", "U1.9"], "outside": ["J1.1"]},
                      "+3V3": {"kind": "plane", "inside": ["C1.1", "U1.4"], "outside": []},
                      "SIG": {"kind": "internal", "inside": ["U1.1", "R1.1"], "outside": []}}}
    rounds = [{"number": 1, "seconds": 0.0, "nudges": [], "open": len(open_rows), "exits_missed": 0,
               "result": {"open": list(open_rows), "exits": [], "totals": {}}}]
    return prove_module.Proof(area, None, None, found, rounds, 1, 0.0, [], [], waits=waits)


class TestAnOpenConnectionOfAPlanesNet(unittest.TestCase):
    def test_it_waits_for_its_vias_and_is_no_failing_row(self):
        proof = a_proof([{"net": "GND", "ends": ["U1.3", "C1.2"], "reason": "no_path", "said": "no way on the layers"}])
        self.assertEqual((proof.state, proof.failing), ("waits_for_vias", []))
        self.assertEqual(proof.waits, [{"net": "GND", "pads": [], "of": 3, "why": prove_module.ON_A_PLANE,
                                        "open": [["U1.3", "C1.2"]]}])
        data = proof.as_dict()
        self.assertEqual((data["state"], data["failing"], data["open"]), ("waits_for_vias", [], 1))
        self.assertEqual(data["waits"][0]["open"], [["U1.3", "C1.2"]])

    def test_it_joins_the_entry_of_the_pads_that_wait(self):
        waits = [{"net": "GND", "pads": ["U1.9"], "of": 3, "why": prove_module.ON_A_PLANE}]
        proof = a_proof([{"net": "GND", "ends": ["U1.3", "C1.2"], "reason": "no_path"},
                         {"net": "GND", "ends": ["U1.9", "C1.2"], "reason": "no_path"},
                         {"net": "+3V3", "ends": ["U1.4", "C1.1"], "reason": "no_path"}], waits=waits)
        self.assertEqual(proof.state, "waits_for_vias")
        self.assertEqual([entry["net"] for entry in proof.waits], ["+3V3", "GND"])                 # in natural order
        by_net = {entry["net"]: entry for entry in proof.waits}
        self.assertEqual((by_net["GND"]["pads"], by_net["GND"]["open"]), (["U1.9"], [["U1.3", "C1.2"], ["U1.9", "C1.2"]]))
        self.assertEqual((by_net["+3V3"]["pads"], by_net["+3V3"]["of"]), ([], 2))

    def test_an_open_signal_is_a_failing_row_as_ever(self):
        proof = a_proof([{"net": "SIG", "ends": ["U1.1", "R1.1"], "reason": "no_path"},
                         {"net": "GND", "ends": ["U1.3", "C1.2"], "reason": "no_path"}])
        self.assertEqual(proof.state, "not_proven")
        self.assertEqual([(entry["net"], entry["ends"]) for entry in proof.failing], [("SIG", ["U1.1", "R1.1"])])
        self.assertEqual([entry["net"] for entry in proof.waits], ["GND"])

    def test_nothing_open_and_nothing_waiting_is_proven(self):
        self.assertEqual(a_proof([]).state, "proven")


# ============================================================================================= D-040 (1): the area's own rule area
def as_kicad_draws_it(text: str) -> str:
    """Every rule area of a board text with the settings of a NEW rule area of KiCad 9: tracks, vias, pads kept out."""
    for word in ("tracks", "vias", "pads"):
        text = text.replace(f"({word} allowed)", f"({word} not_allowed)")
    return text


class TestTheAreasOwnRuleArea(unittest.TestCase):
    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=TMP)
        self.board = Path(self.folder.name) / "rule_areas.kicad_pcb"
        self.drawn = as_kicad_draws_it(RULE_AREAS.read_bytes().decode("utf-8"))
        self.board.write_bytes(self.drawn.encode("utf-8"))

    def tearDown(self):
        self.folder.cleanup()

    def flags(self, area_id, uuid=None):
        return (area_model.own_rule_area(Board.load(self.board), area_id, uuid) or {}).get("flags")

    def test_what_the_board_says_of_it(self):
        said = area_model.own_rule_area(Board.load(self.board), "area_sheet")
        self.assertEqual((said["name"], said["uuid"]), ("pcbx:area_sheet", "84056340-8a2d-412f-90e6-be8c747891a0"))
        self.assertEqual(said["flags"], {"tracks": "not_allowed", "vias": "not_allowed", "pads": "not_allowed",
                                         "copperpour": "allowed", "footprints": "allowed"})
        self.assertIsNone(area_model.own_rule_area(Board.load(self.board), "nowhere"))

    def test_its_three_words_are_allowed_and_nothing_else_changes(self):
        changed = area_model.allow_in_own_rule_area(self.board, "area_sheet")
        self.assertEqual(changed, ["tracks", "vias", "pads"])
        self.assertEqual(self.flags("area_sheet"), {"tracks": "allowed", "vias": "allowed", "pads": "allowed",
                                                    "copperpour": "allowed", "footprints": "allowed"})
        for other in ("area_class", "area_plain"):                         # the other rule areas are the owner's keep-outs
            self.assertEqual({self.flags(other)[word] for word in area_model.OWN_FLAGS}, {"not_allowed"}, other)
        # every other byte of the file stays: the text differs in these three words of this one rule area alone
        written = self.board.read_bytes().decode("utf-8")
        begin = self.drawn.index('(name "pcbx:area_sheet")')
        end = self.drawn.index("(placement", begin)
        expected = self.drawn[:begin] + self.drawn[begin:end].replace("not_allowed", "allowed") + self.drawn[end:]
        self.assertEqual(written, expected)
        self.assertEqual(area_model.allow_in_own_rule_area(self.board, "area_sheet"), [])          # a second time: nothing
        self.assertEqual(self.board.read_bytes().decode("utf-8"), expected)

    def test_a_rule_area_of_another_name_is_the_area_by_its_uuid(self):
        """An area that was made from a picked rule area names it in its `source`."""
        uuid = "e7ce5455-9c57-440b-b295-a0b4a56fb429"                      # pcbx:area_plain
        self.assertEqual(area_model.allow_in_own_rule_area(self.board, "picked", uuid=uuid), ["tracks", "vias", "pads"])
        self.assertEqual({self.flags("picked", uuid)[word] for word in area_model.OWN_FLAGS}, {"allowed"})
        self.assertEqual({self.flags("area_sheet")[word] for word in area_model.OWN_FLAGS}, {"not_allowed"})

    def test_a_board_without_it_is_not_written(self):
        before = self.board.read_bytes()
        self.assertEqual(area_model.allow_in_own_rule_area(self.board, "nowhere"), [])
        self.assertEqual(self.board.read_bytes(), before)

    def test_what_the_owner_forbids_besides_stays(self):
        text = self.drawn.replace("(copperpour allowed)", "(copperpour not_allowed)").replace("(footprints allowed)", "(footprints not_allowed)")
        self.board.write_bytes(text.encode("utf-8"))
        self.assertEqual(area_model.allow_in_own_rule_area(self.board, "area_sheet"), ["tracks", "vias", "pads"])
        self.assertEqual(self.flags("area_sheet"), {"tracks": "allowed", "vias": "allowed", "pads": "allowed",
                                                    "copperpour": "not_allowed", "footprints": "not_allowed"})


def fixture_with_a_rule_area(home: Path, name: str, polygon, own_words=KICADS_OWN) -> Path:
    """A copy of the fixture project whose board carries the rule area `name` over `polygon` with KiCad's settings
    for a new rule area (`own_words`). -> the project file of the copy."""
    copy = Project.open(FIXTURE).copy_to(home)
    document = sexpr.load(copy.pcb_path)
    drawn = Area("x", polygon, ["F.Cu", "B.Cu"])
    node = sexpr.build(rule_area_expr(drawn, board_name=copy.name), indent=1, style=document.style)
    zone = node.dumps().replace('(name "pcbx:x")', f'(name "{name}")')
    for word in own_words:
        zone = zone.replace(word.replace("not_allowed", "allowed"), word)
    text = document.dumps()
    cut = text.rindex(")")
    copy.pcb_path.write_text(text[:cut] + zone + "\n" + text[cut:], encoding="utf-8", newline="")
    shutil.copyfile(FIXTURE.with_suffix(".classes.json"), copy.pcb_path.with_suffix(".classes.json"))
    return copy.pro_path


class TestARuleAreaDrawnWithKiCadsDefaults(unittest.TestCase):
    """`pcbx area place` into an area whose own rule area forbids tracks, vias and pads - as KiCad draws one."""
    answer = None                                                   # (exit code, the document): the command runs once

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.project = fixture_with_a_rule_area(cls.home / "drawn", "pcbx:buck", BUCK_BOX)
        cls.input = cls.project.with_suffix(".kicad_pcb")
        cls.hash = sha(cls.input)
        opened = Project.open(cls.project)
        picked = Index(opened, classes=fixture_classes()).resolve(blocks=["U2_buck"])
        cls.areas = cls.home / "areas.json"
        AreaSet(opened.name, [Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], picked.parts, selection=picked.asked)]).save(cls.areas)
        cls.out = cls.home / "out"

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def placed(self):
        if type(self).answer is None:
            type(self).answer = run_area(self, "place", self.project, "--id", "buck", "--areas", self.areas, "--out", self.out)
        return type(self).answer

    def test_the_parts_are_placed_and_kicad_adds_no_error(self):
        code, document = self.placed()
        result = document["result"]
        self.assertEqual(code, 0, document["errors"])
        self.assertEqual((result["state"], result["placed"], result["unplaced"]), ("placed", 4, []))
        self.assertEqual((result["drc"]["asked"], result["drc"]["ok"], result["drc"]["added"]), (True, True, {}))

    def test_the_result_names_the_change(self):
        _code, document = self.placed()
        said = document["result"]["rule_area"]
        self.assertEqual(said["name"], "pcbx:buck")
        self.assertEqual(said["set_allowed"], ["tracks", "vias", "pads"])
        self.assertEqual({said["as_it_came"][word] for word in area_model.OWN_FLAGS}, {"not_allowed"})
        self.assertEqual({said["as_written"][word] for word in area_model.OWN_FLAGS}, {"allowed"})
        self.assertEqual(len([line for line in document["warnings"] if "pcbx:buck forbade tracks, vias, pads" in line]), 1)

    def test_the_board_that_is_written_carries_it_and_the_input_does_not_change(self):
        self.placed()
        written = area_model.own_rule_area(Board.load(self.out / "place_loop.kicad_pcb"), "buck")
        self.assertEqual({written["flags"][word] for word in area_model.OWN_FLAGS}, {"allowed"})
        self.assertEqual(sha(self.input), self.hash)
        came = area_model.own_rule_area(Board.load(self.input), "buck")
        self.assertEqual({came["flags"][word] for word in area_model.OWN_FLAGS}, {"not_allowed"})

    def test_area_list_says_what_each_rule_area_forbids(self):
        code, document = run_area(self, "list", self.project, "--areas", self.areas, switches=(SWITCH,))
        self.assertEqual(code, 0, document["errors"])
        rows = {row["id"]: row for row in document["result"]["rule_areas"]}
        self.assertEqual(rows["buck"]["keepout"], {"tracks": "not_allowed", "vias": "not_allowed", "pads": "not_allowed",
                                                   "copperpour": "allowed", "footprints": "allowed"})


# ============================================================================================= D-040 (2): no part can stand
class TestAnAreaInWhichNoPartCanStand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def closed_scene(self, name, polygon, words=("(pads not_allowed)",)):
        project_file = fixture_with_a_rule_area(self.home / name, "keep_all", polygon, own_words=words)
        project = Project.open(project_file)
        index = Index(project, classes=fixture_classes())
        picked = index.resolve(blocks=["U2_buck"])
        return project, index, Area("box", BUCK_BOX, ["F.Cu", "B.Cu"], picked.parts, selection=picked.asked)

    def test_a_foreign_rule_area_that_keeps_pads_out_over_all_of_it(self):
        project, index, one = self.closed_scene("pads", [(120, 100), (160, 100), (160, 130), (120, 130)])
        before = {key: part.pose for key, part in index.model.parts.items()}
        result = place_module.place(project, one, index=index, classes=index.classes)
        self.assertEqual((result.state, result.placed), ("not_all_placed", []))
        self.assertEqual(sorted(result.refused), ["C6", "C7", "L1", "U2"])
        for why in result.refused.values():
            self.assertIn("every place inside the area lies in the rule area 'keep_all'", why)
        data = result.as_dict()
        self.assertEqual((data["passes"], data["blocks"]), ([], []))                     # the placer was not started
        self.assertEqual([entry["why"] for entry in data["unplaced"]], [result.refused[key] for key in ["C6", "C7", "L1", "U2"]])
        self.assertTrue(any("NO PART CAN STAND IN IT" in line for line in result.lines), result.lines)
        for key, pose in before.items():                                                 # nothing moved
            self.assertEqual(result.model.parts[key].pose, pose, key)

    def test_ground_that_is_left_is_the_placers_to_judge(self):
        """A rule area over HALF the box, or one that keeps out tracks and vias alone: the parts are placed."""
        project, index, one = self.closed_scene("half", [(144, 100), (160, 100), (160, 130), (144, 130)])
        model = index.model
        for key in one.parts:
            self.assertIsNone(place_module.cannot_stand(model, key, one.shape(), one.sides), key)
        result = place_module.place(project, one, index=index, classes=index.classes)
        self.assertEqual((result.state, sorted(result.placed)), ("placed", ["C6", "C7", "L1", "U2"]), result.as_dict()["unplaced"])
        project, index, one = self.closed_scene("tracks", [(120, 100), (160, 100), (160, 130), (120, 130)],
                                                words=("(tracks not_allowed)", "(vias not_allowed)"))
        for key in one.parts:
            self.assertIsNone(place_module.cannot_stand(index.model, key, one.shape(), one.sides), key)

    def test_a_side_that_is_open_is_enough(self):
        """Footprints kept out on the front alone: a part that may go to the back can stand; one that may not, cannot."""
        project, index, one = self.closed_scene("front", [(120, 100), (160, 100), (160, 130), (120, 130)],
                                                words=("(footprints not_allowed)",))
        text = project.pcb_path.read_text(encoding="utf-8")
        begin = text.index('(name "keep_all")')
        layers = text.rindex("(layers", 0, begin)
        project.pcb_path.write_text(text[:layers] + '(layers "F.Cu")' + text[text.index(")", layers) + 1:], encoding="utf-8", newline="")
        project = Project.open(project.pro_path)
        index = Index(project, classes=fixture_classes())
        model = index.model
        self.assertIsNone(place_module.cannot_stand(model, "C6", one.shape(), ["F", "B"]))
        self.assertIn("the rule area 'keep_all'", place_module.cannot_stand(model, "C6", one.shape(), ["F"]))

    def test_a_part_larger_than_its_room(self):
        project, index, one = scene()
        tiny = box(140.0, 110.0, 140.8, 110.8)
        why = place_module.cannot_stand(index.model, "U2", tiny, one.sides)
        self.assertIn("larger than the room the area leaves it", why)
        self.assertIn("0.80 x 0.80 mm", why)
        self.assertIsNone(place_module.cannot_stand(index.model, "U2", one.shape(), one.sides))

    def test_the_command_says_so_at_once(self):
        project_file = fixture_with_a_rule_area(self.home / "command", "keep_all", [(120, 100), (160, 100), (160, 130), (120, 130)],
                                                own_words=("(pads not_allowed)",))
        index = Index(Project.open(project_file), classes=fixture_classes())
        picked = index.resolve(blocks=["U2_buck"])
        areas = self.home / "command_areas.json"
        AreaSet(Project.open(project_file).name, [Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], picked.parts, selection=picked.asked)]).save(areas)
        code, document = run_area(self, "place", project_file, "--id", "buck", "--areas", areas, "--out", self.home / "command_out",
                                  "--time-limit", "150", timeout=120)
        self.assertEqual(code, 1, document)
        self.assertEqual([error["code"] for error in document["errors"]], ["open"])
        self.assertIn("NO PART CAN STAND IN IT", document["errors"][0]["message"])
        self.assertIn("the rule area 'keep_all'", document["errors"][0]["message"])
        result = document["result"]
        self.assertEqual((result["state"], result["placed"], result["passes"]), ("not_all_placed", 0, []))
        self.assertIsNone(result["rule_area"])                                           # `keep_all` is not the area's own
        record = json.loads((self.home / "command_out" / "area_buck.place.json").read_text(encoding="utf-8"))
        self.assertLess(record["timing"]["seconds"], 30.0)                               # (before: 252 s under this limit)


# ============================================================================================= the ways of an anchor that keeps its place
class TestTheWaysOfAnAnchorThatKeepsItsPlace(unittest.TestCase):
    def test_they_are_kept_like_those_of_any_anchor_that_stands(self):
        _one, _before, result = placed_scene(blocks=("U1_mcu",), polygon=MCU_BOX)
        model = result.model
        self.assertTrue(model.parts["U1"].placed)
        block = next(entry for entry in Index(Project.open(FIXTURE), classes=fixture_classes()).v1["blocks"] if entry["anchor"] == "U1")
        loop = types.SimpleNamespace(model=model, rules=None, options=Options())
        said = []
        for fixed in (False, True):
            model.parts["U1"].fixed = fixed
            kept = {}
            place_module._keep_ways(loop, block, fixture_classes(), kept, said.append)
            self.assertGreaterEqual(len(kept.get("U1") or []), 1, f"fixed={fixed}: {said[-1:]}")
            place_module._drop_ways(model, "U1")


if __name__ == "__main__":
    unittest.main()
