"""
A-011 (v2; v1's B-345, prepared there by its BUILDER-C and never judged) - THE PLACEMENT WALKS KiCad's FINDINGS IN AN
ORDER OF pcbx's OWN: pcbx.place.run._in_fixed_order behind the switch V2-PLACE-FIXED-ORDER (the sister of B-342,
pcbx.route.run).

KiCad lists the violations of one board in an order that is its own from run to run. `_prejudge` - the judge asked about
the placed board before the last stage routes on it - walked that list as it came, and there the order decides more
than the order of the items in the file:
  * the manual spokes for starved thermal reliefs: of two pads that can serve each other the first one listed got the
    track (`served`); pads that each get a spoke of their own got them - and their ids - in the order of the list;
  * the parts a finding sends back to their place in the input: at most a bound of them goes back, so WHICH parts go
    hung on the list;
  * `_starved_names` (L-735): where two findings name one pad on one layer - two pours of its net - the last one listed
    stood for the pad.
So a place row that lays two or more spokes in the placement could publish the same copper under other ids, or OTHER
copper, from run to run of one state. v2 asks the same output of the same input of every row.

What is tested (KiCad moves five parts of the fixture place_loop once; the judge follows a script, pcbx.place.mend's
spokes are stand-ins):
  * `_in_fixed_order`: the same findings in ANY order come out in ONE order - by the pad a finding names, then by that
    pad's place, then by the finding's kind, its own place and its words; nothing is dropped, nothing is added; a finding
    that names no pad comes behind those that do; a place that cannot be read does not stop it;
  * `_prejudge` with the switch: two reports with the same findings in two orders give THE SAME BOARD, byte for byte -
    the same tracks, the same served pads, the same order and ids of the items, the same parts taken back - and say the
    same in the notes;
  * `_starved_names` with the switch: the same finding stands for a pad whatever order the report has;
  * WITHOUT the switch the findings are walked as the report lists them (v1.0.0): of two pads that can serve each
    other the one KiCad lists first gets the track.
"""
import itertools
import json
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from pcbx import improve, kicad
from pcbx.board import Board
from pcbx.place import run as run_module
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
OUT = ROOT / "pcbx" / "_runs" / "a" / "spokes_order_test"
SWITCH = run_module.FIXED_ORDER
_ENV_BEFORE = {}
# five parts of the fixture on the board (as pcbx.tests.test_place_prejudge has them): the controller U1 and the
# regulator U2 - anchors, kept -, two capacitors of U1 and a resistor
PLACES = {"U1": (130.0, 120.0), "C2": (124.0, 118.0), "C3": (124.0, 122.0), "U2": (145.0, 112.0), "R1": (112.0, 130.0)}
REFUSED_FOR_ITS_FINDINGS = [{"rule": "HR-OUT-03", "detail": "KiCad's DRC has more errors than on the input"}]
ACCEPTED = {"ok": True, "breaks": []}


def finding(pad, kind: str = "starved_thermal", said: str = "", zone: str = "zone-1", place=True) -> dict:
    """One violation as KiCad's report holds it, naming `pad` (a pcbx pad of the placed board): for a starved thermal
    relief the zone first, then the pad with its place."""
    layer = pad.copper_layers[0]
    uuid = pad.node.value("uuid", "") or pad.node.value("tstamp", "")
    words = f"Pad {pad.number} [{pad.net}] of {pad.fp.ref} on {layer}"
    where = {"pos": {"x": round(float(pad.pos[0]), 4), "y": round(float(pad.pos[1]), 4)}} if place else {}
    if kind == "starved_thermal":
        text = said or f"Thermal relief connection to zone incomplete (layer {layer}; zone min spoke count 2; actual 1)"
        return dict({"type": kind, "severity": "error", "description": text,
                     "items": [{"description": f"Zone [{pad.net}] on {layer}", "uuid": zone, "pos": {"x": 100.0, "y": 100.0}},
                               dict({"description": words, "uuid": uuid}, **where)]}, **where)
    text = said or "Clearance violation (netclass 'Default' clearance 0.2 mm; actual 0.1 mm)"
    return dict({"type": kind, "severity": "error", "description": text,
                 "items": [dict({"description": words, "uuid": uuid}, **where)]}, **where)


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


INPUT = PLACED = None                           # the input project and the placed board (`setUpModule`)
PADS: dict = {}                                 # pad name -> the pad of the placed board


def setUpModule():
    """The switch is tried for the whole module; the fixture with five of its parts on the board - KiCad moves them,
    once for the whole module."""
    global INPUT, PLACED, PADS
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [SWITCH]))
    shutil.rmtree(OUT, ignore_errors=True)
    INPUT = Project.open(FIXTURE).copy_to(OUT / "input")
    board = Board.load(INPUT.pcb_path)
    for ref, (x, y) in PLACES.items():
        board.move_footprint(ref, x, y)
    kicad.copy_project_context(INPUT.dir, OUT / "placed", INPUT.name)
    PLACED = board.save(OUT / "placed" / INPUT.pcb_path.name, apply_moves=True)
    PADS = {pad.name: pad for fp in Board.load(PLACED).footprints for pad in fp.pads}


def tearDownModule():
    shutil.rmtree(OUT, ignore_errors=True)
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]
    improve.reload()


def switched_off() -> dict:
    """The environment of a test that needs v1.0.0's order: the switch not tried, and a scratch improvements file
    with nothing kept (so that the test stays true after the switch is kept in the tree)."""
    nothing = OUT / "improvements_nothing_kept.yaml"
    nothing.parent.mkdir(parents=True, exist_ok=True)
    nothing.write_text("kept: []\n", encoding="utf-8")
    tried = [name.strip() for name in os.environ.get(improve.ENV_TRY, "").split(",") if name.strip() and name.strip() != SWITCH]
    return {improve.ENV_TRY: ",".join(tried), improve.ENV_FILE: str(nothing)}


def asked(name: str, listed, mend=None) -> dict:
    """`_prejudge` on the placed board with a judge that refuses it once, KiCad's report of that judgement holding
    `listed` in this order, and accepts what comes next -> what there is to compare of the outcome."""
    folder = OUT / name
    reports = folder / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "input.json").write_text(json.dumps({"violations": []}), encoding="utf-8")
    (reports / "placed.json").write_text(json.dumps({"violations": list(listed)}), encoding="utf-8")
    refused = {"ok": False, "breaks": list(REFUSED_FOR_ITS_FINDINGS), "after_report": str(reports / "placed.json"),
               "after_filled_board": str(PLACED)}
    run = Scripted(INPUT, folder, [refused])
    spokes = mock.patch("pcbx.place.mend.Spokes.mend", autospec=True, side_effect=mend or own_spoke)
    with mock.patch("pcbx.gate.before_state", return_value={"report": str(reports / "input.json")}), spokes:
        path, laid, moved, notes = run_module._prejudge(run, INPUT, PLACED, {"tracks": [], "vias": []}, sorted(PLACES),
                                                        {"nets": {}}, {}, "jlcpcb", keep=("U1", "U2"))
    board = Board.load(path)
    return {"bytes": Path(path).read_bytes(), "judgements": len(run.asked),
            "tracks": [(track.net, track.layer, at(track.start), at(track.end), str(track.uuid)) for track in board.tracks],
            "laid": [str(uuid) for uuid in laid["tracks"]], "moved": list(moved),
            "spokes": [(entry["pad"], entry["to"]) for entry in notes["manual_spokes"]],
            "back": [entry["ref"] for entry in notes["parts_taken_back"]],
            "not_back": [entry["ref"] for entry in notes["anchors_not_taken_back"]],
            "poses": {fp.ref: fp.pose for fp in board.footprints if fp.ref in PLACES}, "notes": json.dumps(notes, sort_keys=True)}


def at(point) -> tuple:
    """A place to a tenth of a micrometre (a board file holds it as text)."""
    return (round(float(point[0]), 4), round(float(point[1]), 4))


def own_spoke(_spokes, pad, layer, zone=None, allow_along=True, skip=()) -> dict:
    """The stand-in for pcbx.place.mend.Spokes.mend: a spoke of the pad's own, 1.5 mm out of it - the pad can be read
    from where the track starts."""
    x, y = float(pad.pos[0]), float(pad.pos[1])
    return {"how": "a spoke of its own", "to": None,
            "pieces": [{"net": pad.net, "layer": layer, "start": (x, y), "end": (x, round(y - 1.5, 4)), "width": 0.2}]}


def to_each_other(_spokes, pad, layer, zone=None, allow_along=True, skip=()) -> dict:
    """... and one for two pads of a net that can serve each other (the capacitors C2 and C3 at the controller): the
    track runs from the pad that is asked to the other one, which is served by it."""
    other = PADS["C3.1" if pad.name == "C2.1" else "C2.1"]
    return {"how": "to a pad", "to": other.name,
            "pieces": [{"net": pad.net, "layer": layer, "start": (float(pad.pos[0]), float(pad.pos[1])),
                        "end": (float(other.pos[0]), float(other.pos[1])), "width": 0.2}]}


class TheOrderIsPcbxsOwn(unittest.TestCase):
    """`_in_fixed_order`: one order for the same findings, whatever order KiCad's report lists them in."""

    def listed(self) -> list:
        track = {"type": "clearance", "severity": "error", "description": "between two tracks",
                 "items": [{"description": "Track [/A] on F.Cu", "uuid": "t-1"}]}
        return [finding(PADS["R1.1"]), finding(PADS["C3.1"]), finding(PADS["C2.1"], kind="clearance"), finding(PADS["C2.1"]),
                {"type": "silk_over_copper", "severity": "error", "description": "silk", "pos": {"x": 1.0, "y": 2.0}, "items": []}, track]

    @staticmethod
    def said(entries) -> list:
        return [(entry["type"], entry["items"][-1]["description"] if entry["items"] else "") for entry in entries]

    def test_the_same_findings_in_any_order_come_out_in_one_order(self):
        listed = self.listed()
        first = run_module._in_fixed_order(listed)
        for permutation in itertools.permutations(listed):
            self.assertEqual(run_module._in_fixed_order(list(permutation)), first)
        # by the pad a finding names (C2.1, C2.1, C3.1, R1.1), then by its kind; the findings that name no pad behind them
        self.assertEqual([entry["type"] for entry in first],
                         ["clearance", "starved_thermal", "starved_thermal", "starved_thermal", "clearance", "silk_over_copper"])
        self.assertEqual([said.split(" of ")[1].split(" on ")[0] for _kind, said in self.said(first)[:4]], ["C2", "C2", "C3", "R1"])

    def test_nothing_is_dropped_and_nothing_is_added(self):
        listed = self.listed() + [finding(PADS["C2.1"])]                 # the same finding twice: both stay
        ordered = run_module._in_fixed_order(listed)
        self.assertEqual(len(ordered), len(listed))
        self.assertEqual(sorted(map(id, ordered)), sorted(map(id, listed)))
        self.assertEqual(run_module._in_fixed_order([]), [])

    def test_a_place_that_cannot_be_read_does_not_stop_it(self):
        strange = [finding(PADS["R1.1"], place=False), dict(finding(PADS["C3.1"]), pos={"x": "nowhere"}),
                   dict(finding(PADS["C2.1"]), pos={"x": float("nan"), "y": 1.0}),
                   {"type": "x", "severity": "error", "items": None}, {"type": "y", "severity": "error", "items": ["not an item"]}]
        first = run_module._in_fixed_order(strange)
        for permutation in itertools.permutations(strange):
            self.assertEqual(run_module._in_fixed_order(list(permutation)), first)
        self.assertEqual([entry["type"] for entry in first], ["starved_thermal"] * 3 + ["x", "y"])


class TheManualSpokesOfThePlacement(unittest.TestCase):
    """`_prejudge`, step 2: the starved thermal reliefs the placed board has newly get their manual spokes in pcbx's own
    order - two reports with the same findings in two orders give the same board, byte for byte."""

    def test_spokes_of_their_own_are_laid_in_one_order_with_the_same_ids(self):
        one = [finding(PADS[name]) for name in ("R1.1", "C3.1", "C2.1")]
        other = [one[2], one[0], one[1]]
        first, second = asked("own_1", one), asked("own_2", other)
        self.assertEqual((first["judgements"], len(first["tracks"])), (2, 3))
        self.assertEqual(first["spokes"], [("C2.1", None), ("C3.1", None), ("R1.1", None)])        # by the pad's name
        self.assertEqual([track[2] for track in first["tracks"]], [at(PADS[name].pos) for name in ("C2.1", "C3.1", "R1.1")])
        for key in ("spokes", "tracks", "laid", "notes"):
            self.assertEqual(first[key], second[key], key)
        self.assertEqual(first["bytes"], second["bytes"], "the same findings in another order: the same board, byte for byte")

    def test_of_two_pads_that_can_serve_each_other_the_same_one_gets_the_track(self):
        one = [finding(PADS["C3.1"]), finding(PADS["C2.1"])]
        first, second = asked("pair_1", one, to_each_other), asked("pair_2", one[::-1], to_each_other)
        self.assertEqual(first["spokes"], [("C2.1", "C3.1")], "C2.1 comes first in pcbx's order: its track serves C3.1")
        self.assertEqual(len(first["tracks"]), 1)
        self.assertEqual(first["tracks"][0][2:4], (at(PADS["C2.1"].pos), at(PADS["C3.1"].pos)))
        for key in ("spokes", "tracks", "laid", "notes"):
            self.assertEqual(first[key], second[key], key)
        self.assertEqual(first["bytes"], second["bytes"])


class ThePartsAFindingSendsBack(unittest.TestCase):
    """`_prejudge`, step 3: a finding nothing else answers sends the part it names back to its place in the input - at
    most a bound of them (two here), so WHICH parts go hangs on the order the findings are walked in."""

    def test_the_same_parts_go_back_whatever_order_the_report_has(self):
        one = [finding(PADS[name], kind="clearance") for name in ("R1.1", "C3.1", "C2.1")]
        first, second = asked("back_1", one), asked("back_2", [one[1], one[2], one[0]])
        self.assertEqual((first["back"], first["not_back"]), (["C2", "C3"], ["R1"]), "two parts at most; by the pad's name")
        self.assertEqual(first["moved"], ["R1", "U1", "U2"])
        for key in ("back", "not_back", "moved", "poses", "notes"):
            self.assertEqual(first[key], second[key], key)


class TheStarvedPadsByName(unittest.TestCase):
    """`_starved_names` (L-735): a pad two pours of its net starve on one layer is named by two findings - the same one
    stands for it whatever order the report has."""

    def test_the_same_finding_stands_for_a_pad_in_any_order(self):
        board = Board.load(PLACED)
        words = "Thermal relief connection to zone incomplete (layer F.Cu; 3 spokes connected to isolated island)"
        listed = [finding(PADS["C2.1"]), finding(PADS["C2.1"], said=words, zone="zone-2"), finding(PADS["R1.1"])]
        found = [run_module._starved_names({"violations": list(permutation)}, board)
                 for permutation in itertools.permutations(listed)]
        self.assertTrue(all(sorted(entry) == [("C2.1", "F.Cu"), ("R1.1", "F.Cu")] for entry in found))
        # the last of the two in pcbx's order - by their words: '... zone min spoke count 2; actual 1' of the first pour
        self.assertEqual({entry[("C2.1", "F.Cu")]["items"][0]["uuid"] for entry in found}, {"zone-1"})


class WithoutTheSwitchTheReportsOrderStands(unittest.TestCase):
    """v1.0.0: the findings are walked as KiCad's report lists them."""

    def tearDown(self):
        improve.reload()

    def test_the_findings_come_as_they_are_listed(self):
        listed = [finding(PADS["R1.1"]), finding(PADS["C3.1"]), finding(PADS["C2.1"])]
        self.assertEqual([entry["items"][-1]["description"].split(" of ")[1].split(" on ")[0] for entry in run_module._ordered(listed)],
                         ["C2", "C3", "R1"])                                 # the switch of the module: pcbx's own order
        with mock.patch.dict(os.environ, switched_off()):
            self.assertFalse(improve.on(SWITCH))
            self.assertEqual(run_module._ordered(listed), listed)
            self.assertEqual(run_module._ordered(listed[::-1]), listed[::-1])

    def test_of_two_pads_that_can_serve_each_other_the_one_kicad_lists_first_gets_the_track(self):
        one = [finding(PADS["C3.1"]), finding(PADS["C2.1"])]
        with mock.patch.dict(os.environ, switched_off()):
            first, second = asked("v1_pair_1", one, to_each_other), asked("v1_pair_2", one[::-1], to_each_other)
        self.assertEqual((first["spokes"], second["spokes"]), ([("C3.1", "C2.1")], [("C2.1", "C3.1")]))
        self.assertNotEqual(first["bytes"], second["bytes"])                 # another order of the report: another board


if __name__ == "__main__":
    unittest.main()
