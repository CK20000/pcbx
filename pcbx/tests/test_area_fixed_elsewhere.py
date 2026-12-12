"""
A TICKED BLOCK IS NO WALL (task A-138; the third finding of the owner's first hour, rehearsed on his h743_fc from the heap).

A block, a sheet or a component class that is ticked brings its FIXED parts with it - test points, connectors, what is
locked - and they stand where they stand: elsewhere on the board. `area place` ended exit 1 on them (`22 selected parts
keep their place and do not stand inside it`), `area prove` refused the area, and the way on was every other part typed
as --refs. Such a part is not the area's part now:

  * THE RULE (pcbx.area.cli._fixed_elsewhere, no KiCad): a part a tick brought that keeps its place and does not stand
    inside the polygon is named; one that stands inside is the area's fixed part as before; one that was PICKED
    (--refs) stays the area's wherever it stands; an area without a tick, or with a tick the board does not know, is
    taken as it is written;
  * `area define`: the area is written without such a part, `fixed_elsewhere` names it, one sentence says what that
    means; a block without one, and a part picked by hand, give the document of before - no key, no sentence;
  * `area place` and `area prove` (KiCad): the area of a ticked block with its connector elsewhere is placed and proven
    on its own merits, both documents name the part - also for an area file written before this, which still lists it.
"""
import os
import tempfile
import unittest
from pathlib import Path

from pcbx import improve
from pcbx.area import SWITCH, Area, AreaSet, Index
from pcbx.area import cli as cli_module
from pcbx.area import prove as prove_module
from pcbx.area.place import SWITCH as PLACE_SWITCH
from pcbx.project import Project
from pcbx.tests import test_area_place as place_scenes
from pcbx.tests import test_area_prove as prove_scenes

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
FIXTURE = place_scenes.FIXTURE                       # the connector J1 stands at (104, 120), a block of its own: J1_conn
BUCK_BOX = place_scenes.BUCK_BOX                     # (132, 104) - (156, 126): J1 stands outside it
WITH_J1 = [(101.5, 104), (156, 104), (156, 126), (101.5, 126)]      # ... and inside this one
BUCK = ["C6", "C7", "L1", "U2"]                      # the block U2_buck as the fixture's own classes name it (the rule's cases)
LDO = ["C7", "L1", "U2"]                             # ... and as a COMMAND names it, which classifies the board itself: U2_ldo
CORNERS = "132,104 156,104 156,126 132,126"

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


class TestTheRule(unittest.TestCase):
    """No KiCad: the fixture's index and an area."""

    @classmethod
    def setUpClass(cls):
        cls.index = Index(Project.open(FIXTURE), classes=place_scenes.fixture_classes())

    def area(self, polygon=BUCK_BOX, **selection) -> Area:
        picked = self.index.resolve(**selection)
        return Area("buck", polygon, ["F.Cu", "B.Cu"], picked.parts, selection=picked.asked)

    def test_a_fixed_part_a_tick_brought_that_stands_elsewhere_is_named(self):
        one = self.area(blocks=["U2_buck", "J1_conn"])
        self.assertEqual(one.parts, ["C6", "C7", "J1", "L1", "U2"])                  # the selection brings the connector
        self.assertTrue(self.index.parts["J1"]["fixed"])
        self.assertEqual(cli_module._fixed_elsewhere(self.index, one), ["J1"])
        self.assertEqual(cli_module._fixed_elsewhere(self.index, self.area(blocks=["U2_buck"])), [])

    def test_one_that_stands_inside_is_the_areas_fixed_part_as_before(self):
        self.assertEqual(cli_module._fixed_elsewhere(self.index, self.area(WITH_J1, blocks=["U2_buck", "J1_conn"])), [])

    def test_a_part_that_was_picked_stays_the_areas_wherever_it_stands(self):
        self.assertEqual(cli_module._fixed_elsewhere(self.index, self.area(blocks=["U2_buck"], refs=["J1"])), [])
        self.assertEqual(cli_module._fixed_elsewhere(self.index, self.area(blocks=["U2_buck", "J1_conn"], refs=["J1"])), [])
        self.assertEqual(cli_module._fixed_elsewhere(self.index, self.area(refs=["J1", "U2"])), [])

    def test_a_tick_the_board_does_not_know_leaves_the_area_as_it_is_written(self):
        one = Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], BUCK + ["J1"], selection={"blocks": ["nowhere"]})
        self.assertEqual(cli_module._fixed_elsewhere(self.index, one), [])

    def test_a_command_takes_the_area_without_it_and_keeps_its_name(self):
        written_before = Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], BUCK + ["J1"], selection={"blocks": ["U2_buck", "J1_conn"]})
        kept = AreaSet("place_loop", [written_before])
        one = cli_module._area_named("buck", kept, {}, self.index, "the area file")
        self.assertEqual((one.parts, one.fixed_elsewhere), (BUCK, ["J1"]))
        self.assertNotIn("fixed_elsewhere", one.to_dict())                           # said by the command, never written
        plain = AreaSet("place_loop", [Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], BUCK, selection={"blocks": ["U2_buck"]})])
        self.assertEqual(cli_module._area_named("buck", plain, {}, self.index, "the area file").fixed_elsewhere, [])
        looked_at = AreaSet("place_loop", [Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], BUCK + ["J1"],
                                                selection={"blocks": ["U2_buck", "J1_conn"]})])
        untouched = cli_module._area_named("buck", looked_at, {}, None, "the area file")      # no index: only looked up
        self.assertEqual(untouched.parts, ["C6", "C7", "J1", "L1", "U2"])
        self.assertFalse(hasattr(untouched, "fixed_elsewhere"))

    def test_the_sentence(self):
        one = cli_module._elsewhere_said("buck", ["J1"])
        self.assertEqual(one, "area buck: 1 fixed part of what was ticked stands elsewhere on the board and is not the area's "
                              "(J1): it keeps its place, and its nets leave the area by its exits like every net with a pad "
                              "outside (`fixed_elsewhere`; a part picked by --refs stays the area's)")
        many = cli_module._elsewhere_said("mcu", [f"TP{number}" for number in range(1, 23)])
        self.assertTrue(many.startswith("area mcu: 22 fixed parts of what was ticked stand elsewhere on the board and are not "
                                        "the area's (TP1, TP2, TP3, TP4, TP5, TP6, TP7, TP8 ...): they keep their place, and "
                                        "their nets leave"), many)


class TestDefineSaysIt(unittest.TestCase):
    """`pcbx area define` (no KiCad): the area file is written into a folder of its own, never beside the fixture."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.files = sorted(path.name for path in FIXTURE.parent.iterdir())

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def define(self, name, *selection):
        areas = self.home / f"{name}.pcbx_areas.json"
        code, document = place_scenes.run_area(self, "define", FIXTURE, "--id", "buck", "--polygon", CORNERS, "--layers",
                                               "F.Cu,B.Cu", *selection, "--areas", areas)
        self.assertEqual((code, document["errors"]), (0, []), document)
        self.assertEqual(sorted(path.name for path in FIXTURE.parent.iterdir()), self.files)
        return document, AreaSet.load(areas).area("buck")

    def test_a_ticked_block_with_its_connector_elsewhere(self):
        document, written = self.define("ticked", "--blocks", "U2_ldo,J1_conn")
        result = document["result"]
        self.assertEqual((result["area"]["parts"], result["fixed"], result["fixed_elsewhere"]), (LDO, [], ["J1"]))
        self.assertEqual(result["area"]["selection"]["blocks"], ["U2_ldo", "J1_conn"])           # what was ticked stays said
        self.assertEqual(document["warnings"], [cli_module._elsewhere_said("buck", ["J1"])])
        self.assertEqual((written.parts, written.selection["blocks"]), (LDO, ["U2_ldo", "J1_conn"]))

    def test_a_block_without_one_and_a_part_picked_by_hand_are_what_they_were(self):
        document, written = self.define("plain", "--blocks", "U2_ldo")
        self.assertEqual((document["result"]["area"]["parts"], document["result"]["fixed"], document["warnings"]), (LDO, [], []))
        self.assertNotIn("fixed_elsewhere", document["result"])
        self.assertEqual(list(document["result"]), ["area", "file", "areas", "fixed", "guests"])
        document, written = self.define("picked", "--blocks", "U2_ldo", "--refs", "J1")
        self.assertEqual((document["result"]["area"]["parts"], document["result"]["fixed"], document["warnings"]),
                         (["C7", "J1", "L1", "U2"], ["J1"], []))
        self.assertNotIn("fixed_elsewhere", document["result"])
        self.assertEqual(written.parts, ["C7", "J1", "L1", "U2"])


@unittest.skipIf(prove_scenes._confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
class TestPlaceAndProveGoOn(unittest.TestCase):
    """`pcbx area place`, then `pcbx area prove` on what it wrote (KiCad moves the parts and is asked)."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def areas(self, name, parts, **selection) -> Path:
        path = self.home / f"{name}.pcbx_areas.json"
        AreaSet("place_loop", [Area("buck", BUCK_BOX, ["F.Cu", "B.Cu"], parts, selection=selection)]).save(path)
        return path

    def test_the_area_is_placed_and_proven_on_its_own_merits_and_names_the_part(self):
        said = cli_module._elsewhere_said("buck", ["J1"])
        # the file as `define` writes it now, and as it was written before this (the connector still listed)
        for name, parts in (("now", LDO), ("before", LDO + ["J1"])):
            areas = self.areas(name, parts, blocks=["U2_ldo", "J1_conn"])
            out = self.home / f"placed_{name}"
            code, document = place_scenes.run_area(self, "place", FIXTURE, "--id", "buck", "--areas", areas, "--out", out, "--no-drc")
            result = document["result"]
            self.assertEqual((code, document["errors"]), (0, []), document)
            self.assertEqual((result["state"], result["placed"], result["to_place"], result["kept_outside"]), ("placed", 3, 3, []))
            self.assertEqual(result["fixed_elsewhere"], ["J1"])
            self.assertIn(said, document["warnings"])
            self.assertEqual(AreaSet.load(out / "place_loop.pcbx_areas.json").area("buck").parts, LDO)
        code, document = prove_scenes.run_prove(self, out / "place_loop.kicad_pro", "--id", "buck", "--out", self.home / "proven",
                                                "--no-drc")
        result = document["result"]
        self.assertIn(code, (0, 1), document["errors"])                 # proven or not: never refused as `not placed`
        self.assertNotIn("input", [entry["code"] for entry in document["errors"]])
        self.assertIn(result["state"], ("proven", "not_proven", "waits_for_vias"))
        self.assertEqual(result["fixed_elsewhere"], ["J1"])
        self.assertIn(said, document["warnings"])

    def test_a_block_without_such_a_part_has_no_key(self):
        areas = self.areas("plain", LDO, blocks=["U2_ldo"])
        code, document = place_scenes.run_area(self, "place", FIXTURE, "--id", "buck", "--areas", areas,
                                               "--out", self.home / "placed_plain", "--no-drc")
        self.assertEqual((code, document["errors"], document["result"]["state"]), (0, [], "placed"), document)
        self.assertNotIn("fixed_elsewhere", document["result"])
        self.assertFalse([said for said in document["warnings"] if "elsewhere" in said])


if __name__ == "__main__":
    unittest.main()
