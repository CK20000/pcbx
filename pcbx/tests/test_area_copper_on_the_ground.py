"""
What lies on an area's ground when the board CAME (pcbx.area.model.copper_on_the_ground; task A-135 - the first finding of
the owner's first hour, rehearsed on his own boards as they stand: placed AND routed).

`area place` moves no copper with a part and `area prove` reads only the copper it lays itself. On a board that is routed
where the area lies, the one found no place for a block in the box round its own parts and said `grow the area`; the other
said `2 connections ... are open` while KiCad counted none. Both now say what lay there:

  * THE COUNT, no KiCad: the tracks that run over the polygon on one of the area's layers and the vias on it - not what
    lies beside it, in a hole of it, or on a layer the area does not name; nothing there is None;
  * THE TWO SENTENCES: nothing is said without copper; one track and one via are said in the singular; KiCad's two
    counts stand in the proof's sentence where KiCad was asked, and only there;
  * `area place` on the fixture with a track on the box: the verdict of today, then the NOTE, and the key in the document;
    on the fixture as it is: no key and no NOTE - the bytes of today;
  * `area prove` on the neck scene with a track on its ground: the key, and the NOTE at the end of NOT PROVEN.
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from pcbx import improve
from pcbx.area import SWITCH, Area, AreaSet
from pcbx.area import cli as cli_module
from pcbx.area import prove as prove_module
from pcbx.area.model import copper_on_the_ground, natural_key
from pcbx.area.place import SWITCH as PLACE_SWITCH
from pcbx.board import Board
from pcbx.tests import test_area_place as place_scenes
from pcbx.tests import test_area_prove as prove_scenes

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
FIXTURE = place_scenes.FIXTURE                       # parts off the board, no copper: (100, 100) - (160, 140)
BOX = [(140, 110), (145, 110), (145, 114), (140, 114)]

_ENV_BEFORE = {}


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [SWITCH, PLACE_SWITCH, prove_module.SWITCH,
                                                                  prove_scenes.ROUTER_SWITCH]))
    improve.reload()


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]
    improve.reload()


def with_copper(source: Path, folder: Path, tracks=(), vias=()) -> Path:
    """A copy of a fixture's project in `folder` whose board carries copper laid with the board model. -> the project file"""
    folder.mkdir(parents=True, exist_ok=True)
    board = Board.load(source)
    for net, layer, start, end in tracks:
        board.add_track(net, layer, start, end, 0.2)
    for net, at in vias:
        board.add_via(net, at, 0.6, 0.3)
    board.save(folder / source.name)
    shutil.copy(source.with_suffix(".kicad_pro"), folder / source.with_suffix(".kicad_pro").name)
    return folder / source.with_suffix(".kicad_pro").name


class TestTheCount(unittest.TestCase):
    """No KiCad: the board model and an area."""

    def area(self, layers=("F.Cu", "B.Cu"), holes=()):
        return Area("box", BOX, list(layers), ["U2"], holes=holes)

    def laid(self, tracks=(), vias=()):
        board = Board.load(FIXTURE)
        for net, layer, start, end in tracks:
            board.add_track(net, layer, start, end, 0.2)
        for net, at in vias:
            board.add_via(net, at, 0.6, 0.3)
        return board

    def test_a_board_without_copper_there_has_nothing_to_say(self):
        self.assertIsNone(copper_on_the_ground(Board.load(FIXTURE), self.area()))
        beside = self.laid(tracks=[("GND", "F.Cu", (120.0, 105.0), (139.5, 105.0)), ("VIN", "B.Cu", (146.0, 110.0), (146.0, 114.0))],
                           vias=[("GND", (139.0, 112.0))])
        self.assertIsNone(copper_on_the_ground(beside, self.area()))                  # what lies beside the area is not on it

    def test_tracks_that_run_over_it_and_vias_on_it_are_counted_with_their_nets(self):
        board = self.laid(
            tracks=[("/SW", "F.Cu", (141.0, 111.0), (144.0, 111.0)),                  # both ends on the ground
                    ("VIN", "F.Cu", (143.0, 113.0), (150.0, 113.0)),                  # one end on it: it leaves over the edge
                    ("GND", "B.Cu", (138.0, 112.0), (147.0, 112.0)),                  # no end on it: it runs across
                    ("/5V", "F.Cu", (120.0, 105.0), (139.5, 105.0))],                 # beside it
            vias=[("GND", (142.0, 112.5)), ("/EN", (150.0, 120.0))])
        told = copper_on_the_ground(board, self.area())
        self.assertEqual(told, {"tracks": 3, "vias": 1, "nets": sorted(["/SW", "VIN", "GND"], key=natural_key)})
        self.assertEqual(list(told), ["tracks", "vias", "nets"])
        front = copper_on_the_ground(board, self.area(layers=["F.Cu"]))               # a layer the area does not name
        self.assertEqual((front["tracks"], front["vias"]), (2, 1))                    # ... but a via spans the front too
        self.assertNotIn("/5V", told["nets"])

    def test_a_hole_of_the_polygon_is_not_its_ground(self):
        hole = [(141.5, 111.5), (143.5, 111.5), (143.5, 113.5), (141.5, 113.5)]
        board = self.laid(tracks=[("GND", "F.Cu", (142.0, 112.0), (143.0, 113.0))], vias=[("GND", (142.5, 112.5))])
        self.assertEqual(copper_on_the_ground(board, self.area())["tracks"], 1)
        self.assertIsNone(copper_on_the_ground(board, self.area(holes=[hole])))


class TestTheSentences(unittest.TestCase):
    def test_nothing_is_said_where_nothing_lay_there(self):
        self.assertEqual(cli_module._ground_said_place(None), "")
        self.assertEqual(cli_module._ground_said_prove(None, {"asked": True, "unconnected": [0, 0]}), "")

    def test_place_says_what_lies_there_and_what_to_do(self):
        said = cli_module._ground_said_place({"tracks": 119, "vias": 8, "nets": ["3V3", "5V"]})
        self.assertTrue(said.startswith("; NOTE: 119 tracks and 8 vias lie on the area's ground as the board came"), said)
        for words in ("`copper_on_the_ground`", "a pad may not stand on the copper of another net", "moves no copper with a part",
                      "growing the area does not help", "take the area's copper off the board first",
                      "or place on the board before it is routed"):
            self.assertIn(words, said)
        self.assertIn("1 track and 1 via lie", cli_module._ground_said_place({"tracks": 1, "vias": 1, "nets": ["GND"]}))

    def test_prove_says_that_open_means_not_reached_by_this_proof_with_kicads_counts(self):
        came = {"tracks": 107, "vias": 20, "nets": ["/SPI2_MISO"]}
        said = cli_module._ground_said_prove(came, {"asked": True, "ok": True, "unconnected": [0, 0]})
        self.assertTrue(said.startswith("; NOTE: 107 tracks and 20 vias lay on the area's ground when the board came"), said)
        for words in ("reads only the copper it lays itself", "`open` means NOT REACHED BY THIS PROOF",
                      "KiCad counts 0 unconnected items on the board as it came and 0 on the board that was written",
                      "take the area's copper off first or prove on the board before it is routed"):
            self.assertIn(words, said)
        for not_asked in ({"asked": False, "why": "--no-drc"}, {"asked": True, "ok": None, "error": "x"}):
            quiet = cli_module._ground_said_prove(came, not_asked)
            self.assertIn("NOT REACHED BY THIS PROOF. Where the board is routed there", quiet)
            self.assertNotIn("KiCad counts", quiet)


class TestPlaceSaysIt(unittest.TestCase):
    """`pcbx area place` (KiCad moves the parts): the fixture as it is, and with one track on the box's back."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.areas = place_scenes.area_file(cls.home, FIXTURE, place_scenes.fixture_classes(), "small", BOX, blocks=["U2_buck"])

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_with_copper_on_the_ground_the_verdict_names_it_and_the_document_has_the_key(self):
        # on the back: no pad of these parts stands there, the placement is the one of the fixture as it is
        project = with_copper(FIXTURE, self.home / "routed", tracks=[("GND", "B.Cu", (141.0, 113.0), (144.0, 113.0))])
        code, document = place_scenes.run_area(self, "place", project, "--id", "small", "--areas", self.areas,
                                               "--out", self.home / "out_routed", "--no-drc")
        self.assertEqual(code, 1, document)
        result, error = document["result"], document["errors"][0]
        left = [entry["part"] for entry in result["unplaced"]]
        self.assertEqual(result["state"], "not_all_placed")
        self.assertTrue(left)
        self.assertEqual(result["copper_on_the_ground"], {"tracks": 1, "vias": 0, "nets": ["GND"]})
        self.assertTrue(error["message"].startswith(
            f"area small: {len(left)} of 4 parts found no place inside it ({', '.join(left)}) - grow the area or take parts out "
            f"of it; the board that was written is to look at, it is no result; NOTE: 1 track and 0 vias lie on the area's "
            f"ground as the board came"), error["message"])
        self.assertIn("take the area's copper off the board first", error["message"])

    def test_without_copper_there_the_document_is_what_it_was(self):
        code, document = place_scenes.run_area(self, "place", FIXTURE, "--id", "small", "--areas", self.areas,
                                               "--out", self.home / "out_plain", "--no-drc")
        self.assertEqual(code, 1, document)
        self.assertNotIn("copper_on_the_ground", document["result"])
        left = [entry["part"] for entry in document["result"]["unplaced"]]
        self.assertTrue(left)
        self.assertEqual(document["errors"][0]["message"],
                         f"area small: {len(left)} of 4 parts found no place inside it ({', '.join(left)}) - grow the area or "
                         f"take parts out of it; the board that was written is to look at, it is no result")


@unittest.skipIf(prove_scenes._confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
class TestProveSaysIt(unittest.TestCase):
    """`pcbx area prove` on the neck scene (an area too narrow by a track, not grown): one track lies on its ground."""

    def test_not_proven_ends_with_the_note_and_the_document_has_the_key(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            home = Path(folder)
            areas = home / "area_neck_small.pcbx_areas.json"
            AreaSet("area_neck", [prove_scenes.neck_area()]).save(areas)
            # in the right half, far from the neck and from every pad: it hems nothing
            project = with_copper(prove_scenes.AREA_NECK, home / "routed", tracks=[("GND", "F.Cu", (150.0, 104.0), (156.0, 104.0))])
            code, document = prove_scenes.run_prove(self, project, "--id", "neck", "--areas", areas, "--out", home / "out",
                                                    "--no-grow", "--no-drc")
            result = document["result"]
            self.assertEqual((code, result["state"]), (1, "not_proven"))
            self.assertEqual(result["copper_on_the_ground"], {"tracks": 1, "vias": 0, "nets": ["GND"]})
            self.assertEqual([(entry["code"], entry["nets"]) for entry in document["errors"]], [("open", ["/SENSE"])])
            message = document["errors"][0]["message"]
            self.assertTrue(message.startswith("area neck is NOT PROVEN: 1 connections or exits of 1 nets are open (/SENSE) - "
                                               "`failing` names each with its reason and its cut; NOTE: 1 track and 0 vias lay on "
                                               "the area's ground when the board came"), message)
            self.assertIn("`open` means NOT REACHED BY THIS PROOF. Where the board is routed there", message)
            self.assertNotIn("KiCad counts", message)                                  # --no-drc: KiCad was not asked


if __name__ == "__main__":
    unittest.main()
