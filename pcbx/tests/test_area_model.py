"""
The area model (pcbx.area.model) - task A-101, F1-1.

  * an area (polygon, layers, parts) round-trips through JSON: dict, text and file, to the byte;
  * what an area takes in is put in order once: the closing corner dropped, KiCad's resolution, parts in natural order;
  * an area that cannot be used says why - one sentence per fault; an area file finds an id used twice, a part in
    two areas, two areas that overlap on a layer they share;
  * KiCad's own form: the rule areas of a board that KiCad 9.0.6 itself wrote (fixtures/a/rule_areas.kicad_pcb,
    made through pcbnew's ZONE.SetRuleAreaPlacement...) are read as areas, and an area written as a rule area
    is read back as the same area.
"""
import json
import tempfile
import unittest
from pathlib import Path

from pcbx import sexpr
from pcbx.area import Area, AreaError, AreaSet, dumps, from_rule_areas, natural_key, rule_area_expr
from pcbx.area.model import RULE_AREA_PREFIX, SCHEMA, SELECTION_KEYS
from pcbx.board import Board

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
RULE_AREAS = ROOT / "pcbx" / "tests" / "fixtures" / "a" / "rule_areas.kicad_pcb"
SQUARE = [(10, 10), (40, 10), (40, 30), (10, 30)]


def power_area(**changes):
    values = dict(id="power", polygon=SQUARE, layers=["F.Cu", "In1.Cu", "B.Cu"], parts=["U301", "C10", "C2", "R1#2"],
                  name="Power corner", selection={"blocks": ["U301_buck"], "refs": ["R1#2"]})
    values.update(changes)
    area_id = values.pop("id")
    polygon = values.pop("polygon")
    layers = values.pop("layers")
    parts = values.pop("parts")
    return Area(area_id, polygon, layers, parts, **values)


class TestRoundTrip(unittest.TestCase):
    def test_an_area_round_trips_through_json(self):
        one = power_area(holes=[[(20, 15), (25, 15), (25, 20), (20, 20)]],
                         reservations={"channels": [{"layer": "In1.Cu", "from": [10, 20], "to": [40, 20], "width_mm": 1.0}],
                                       "via_sites": [{"at": [15, 15], "net": None}]},
                         pins=[{"net": "/SPI1_SCK", "layer": "F.Cu", "at": [40, 12.5], "width_mm": 0.15, "current_a": 0.02}],
                         proof={"state": "proven", "connections": 12, "routed": 12}, locked=True)
        data = one.to_dict()
        self.assertEqual(Area.from_dict(data), one)
        text = dumps(data)
        self.assertEqual(Area.from_dict(json.loads(text)), one)
        self.assertEqual(dumps(Area.from_dict(json.loads(text)).to_dict()), text)      # the same bytes again
        self.assertEqual(data["schema"], SCHEMA)
        self.assertEqual(list(data), ["schema", "id", "name", "polygon", "holes", "layers", "sides", "parts",
                                      "selection", "source", "reservations", "pins", "proof", "locked"])
        self.assertEqual(sorted(data["selection"]), sorted(SELECTION_KEYS))

    def test_what_comes_in_is_put_in_order_once(self):
        one = Area("a1", [(10, 10), (40, 10), (40, 30.00000049), (10, 30), (10, 10)], ["F.Cu", "B.Cu", "F.Cu"],
                   ["C10", "C2", "U1", "C2", "R1#2", "R1"])
        self.assertEqual(one.polygon, [(10.0, 10.0), (40.0, 10.0), (40.0, 30.0), (10.0, 30.0)])      # closed ring opened, 1 nm
        self.assertEqual(one.layers, ["F.Cu", "B.Cu"])
        self.assertEqual(one.sides, ["F", "B"])                       # the outer layers among its layers
        self.assertEqual(one.parts, ["C2", "C10", "R1", "R1#2", "U1"])
        self.assertEqual(one.source, {"kind": "json"})
        self.assertEqual(Area("a2", SQUARE, ["In1.Cu"]).sides, [])    # an inner layer carries no parts
        self.assertEqual(sorted(["C10", "C2", "R1#2", "R1", "U1"], key=natural_key), ["C2", "C10", "R1", "R1#2", "U1"])
        self.assertNotIn("-0.0", dumps(Area("a3", [(-0.0, 0), (5, 0), (5, 5)], ["F.Cu"]).to_dict()))

    def test_an_area_file_round_trips(self):
        areas = AreaSet("H743_FC", [power_area(), power_area(id="sensors", polygon=[(50, 10), (80, 10), (80, 30)],
                                                             parts=["U204"], selection={"sheets": ["/Sensors/"]})])
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            path = areas.save(Path(folder) / "x.pcbx_areas.json")
            first = path.read_bytes()
            loaded = AreaSet.load(path)
            self.assertEqual(loaded, areas)
            self.assertEqual(loaded.ids(), ["power", "sensors"])
            self.assertEqual(loaded.area("sensors").selection["sheets"], ["/Sensors/"])
            loaded.save(path)
            self.assertEqual(path.read_bytes(), first)                # the same bytes: nothing in it depends on the run
            self.assertNotIn(b"\r", first)
            with self.assertRaises(AreaError):
                loaded.area("nowhere")
            (Path(folder) / "broken.json").write_text("{", encoding="utf-8")
            with self.assertRaises(AreaError):
                AreaSet.load(Path(folder) / "broken.json")
            with self.assertRaises(AreaError):
                AreaSet.load(Path(folder) / "missing.json")

    def test_what_is_not_an_area_is_refused(self):
        good = power_area().to_dict()
        for key in ("id", "polygon", "layers"):
            with self.assertRaises(AreaError):
                Area.from_dict({name: value for name, value in good.items() if name != key})
        with self.assertRaises(AreaError):
            Area.from_dict(dict(good, schema=99))
        with self.assertRaises(AreaError):
            Area.from_dict(dict(good, selection={"nets": ["GND"]}))          # no such source
        with self.assertRaises(AreaError):
            Area.from_dict(dict(good, polygon=[[1, 2], ["x", 3], [4, 5]]))
        with self.assertRaises(AreaError):
            Area.from_dict(dict(good, layers="F.Cu"))                        # a text where a list is asked
        with self.assertRaises(AreaError):
            Area.from_dict([good])
        with self.assertRaises(AreaError):
            AreaSet.from_dict({"areas": "none"})


class TestProblems(unittest.TestCase):
    def test_a_good_area_has_none(self):
        self.assertEqual(power_area().problems(), [])
        self.assertIs(power_area().check().__class__, Area)

    def test_each_fault_is_said(self):
        cases = [
            (power_area(id="no blanks"), "an id is"),
            (power_area(polygon=[(0, 0), (1, 1)]), "three corners"),
            (power_area(polygon=[(0, 0), (10, 10), (10, 0), (0, 10)]), "crosses itself"),
            (power_area(layers=[]), "no layer is named"),
            (power_area(layers=["F.Cu", "F.SilkS"]), "F.SilkS is no copper layer"),
            (power_area(layers=["In1.Cu"]), "no side for them"),
            (power_area(layers=["F.Cu"], sides=["B"]), "B.Cu is not among its layers"),
            (power_area(sides=["X"]), "neither F nor B"),
        ]
        for area, words in cases:
            found = area.problems()
            self.assertTrue(any(words in fault for fault in found), (words, found))
            with self.assertRaises(AreaError):
                area.check()

    def test_with_the_board_and_its_parts(self):
        board = Board.load(RULE_AREAS)                                 # two copper layers, no outline, no parts
        found = power_area().problems(board=board, known=["U301", "C2"])
        self.assertTrue(any("the board has no layer In1.Cu" in fault for fault in found), found)
        self.assertTrue(any("the board has no part C10, R1#2" in fault for fault in found), found)
        self.assertEqual(power_area(layers=["F.Cu", "B.Cu"]).problems(board=board, known=["U301", "C2", "C10", "R1#2"]), [])

    def test_between_the_areas_of_a_file(self):
        first = power_area()
        twin = power_area()
        beside = power_area(id="beside", polygon=[(40, 10), (60, 10), (60, 30), (40, 30)], parts=["U9"])
        over = power_area(id="over", polygon=[(30, 20), (50, 20), (50, 40), (30, 40)], parts=["U8"])
        inner = power_area(id="inner", polygon=[(30, 20), (50, 20), (50, 40), (30, 40)], layers=["In2.Cu"], parts=[])
        shares = power_area(id="shares", polygon=[(100, 100), (110, 100), (110, 110)], parts=["C2"])
        self.assertEqual(AreaSet("b", [first, beside, inner]).problems(), [])      # touching, and another layer: fine
        found = AreaSet("b", [first, twin, over, shares]).problems()
        self.assertTrue(any("the id power is used by 2 areas" in fault for fault in found), found)
        self.assertTrue(any("areas power and over overlap on F.Cu, In1.Cu, B.Cu" in fault for fault in found), found)
        self.assertTrue(any("part C2 is in area power and in area shares" in fault for fault in found), found)
        with self.assertRaises(AreaError):
            AreaSet("b", [first, over]).check()


class TestKiCadsOwnForm(unittest.TestCase):
    """fixtures/a/rule_areas.kicad_pcb was SAVED BY KiCad 9.0.6: three rule areas made through pcbnew - one with
    the placement source 'sheet name', one with 'component class', one with the source switched off."""

    def test_the_rule_areas_kicad_wrote_are_read_as_areas(self):
        board = Board.load(RULE_AREAS)
        found = {area.id: area for area in from_rule_areas(board)}
        self.assertEqual(sorted(found), ["area_class", "area_plain", "area_sheet"])
        sheet = found["area_sheet"]
        self.assertEqual(sheet.polygon, [(10.0, 10.0), (40.0, 10.0), (40.0, 30.0), (10.0, 30.0)])
        self.assertEqual((sheet.layers, sheet.sides), (["F.Cu", "B.Cu"], ["F", "B"]))
        self.assertEqual(sheet.selection["sheets"], ["/Power/"])
        self.assertEqual(sheet.source["kind"], "kicad_rule_area")
        self.assertEqual(sheet.source["name"], "pcbx:area_sheet")
        self.assertEqual(len(sheet.source["uuid"]), 36)
        self.assertEqual(found["area_class"].selection["component_classes"], ["pcbx_area_1"])
        self.assertEqual(found["area_class"].selection["sheets"], [])
        plain = found["area_plain"]                                    # the source switched off: no selection
        self.assertEqual([plain.selection[key] for key in SELECTION_KEYS], [[], [], [], [], []])
        for area in found.values():
            self.assertEqual(area.problems(board=board), [])
        self.assertEqual(from_rule_areas(board, prefix="other:"), [])

    def test_an_area_written_as_a_rule_area_is_read_back_the_same(self):
        document = sexpr.load(RULE_AREAS)
        board = Board.from_document(document)
        own = {zone.name: zone for zone in board.zones}
        for area in from_rule_areas(board):
            # token for token what KiCad wrote for the same area (white space aside)
            built = sexpr.build(rule_area_expr(area), indent=1, style=document.style)
            mine = " ".join(built.dumps().split())
            kicads = " ".join(own[RULE_AREA_PREFIX + area.id].node.dumps().split())
            self.assertEqual(mine, kicads, area.id)
        # an area of the JSON kind: its rule area carries the one sheet it names, and reading gives the area back
        fresh = Area("power", SQUARE, ["F.Cu", "B.Cu"], selection={"sheets": ["/Power/"]})
        node = sexpr.build(rule_area_expr(fresh, board_name="H743_FC"), indent=1, style=document.style)
        text = document.dumps()
        cut = text.rindex(")")
        again = Board.from_document(sexpr.loads(text[:cut] + node.dumps() + "\n" + text[cut:]))
        back = {area.id: area for area in from_rule_areas(again)}["power"]
        self.assertEqual((back.polygon, back.layers, back.selection), (fresh.polygon, fresh.layers, fresh.selection))
        self.assertEqual(rule_area_expr(fresh, board_name="H743_FC"), rule_area_expr(fresh, board_name="H743_FC"))
        uuid_of = dict((item[0], item[1:]) for item in rule_area_expr(fresh, board_name="H743_FC")[1:] if isinstance(item, list))
        other = dict((item[0], item[1:]) for item in rule_area_expr(fresh, board_name="ESC")[1:] if isinstance(item, list))
        self.assertNotEqual(uuid_of["uuid"], other["uuid"])            # the same id on another board: another uuid
        # several sources, or picked parts: more than a rule area can say - its source stays switched off
        mixed = Area("mixed", SQUARE, ["F.Cu"], selection={"sheets": ["/Power/"], "blocks": ["U1_mcu"]})
        placement = [item for item in rule_area_expr(mixed) if isinstance(item, list) and item[0] == "placement"][0]
        self.assertEqual(placement[1], ["enabled", "no"])


if __name__ == "__main__":
    unittest.main()
