"""
B-201 (F2-1) - the plane and power-region layers of a multilayer board, chosen from its supply nets, each choice
with its reason; the designer's own choice beside it (pcbx.power.layers; knowledge/research/power_regions.md).

  * a rail is a region when many parts hang on it or when its track would be several routing channels wide; every
    other rail is a track; a board with fewer than four copper layers has no region;
  * the ground planes lie next to the outer layers, the regions share the inner layer in the middle of the stack;
    where no rail needs a region that layer is a second ground plane (four layers) or a signal layer;
  * on the owner's H743 the choice is the owner's own plan on all six inner layers, and his six region rails are
    regions; on video_4layer the one rail with 70 parts takes the layer as a plane;
  * every multilayer board of boards/registry.json gets a plan in which every layer and every rail has a reason,
    the same twice, and JSON; the agreement with the designer is reported, not asked for;
  * every number has a unit, an origin and a reason (pcbx.power.values); `pcbx power layers` prints one document.

Needs KiCad (netlist export of the classification). PCBX_QUICK=1 checks three boards instead of all.
"""
import argparse
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from pcbx import classify, power
from pcbx.power import cli, layer_choice as layers_module, values
from pcbx.project import Project
from pcbx.rules import currents

ROOT = Path(__file__).resolve().parents[2]
QUICK = os.environ.get("PCBX_QUICK") == "1"
QUICK_BOARDS = ("h743_fc", "video_4layer", "public_devobordo")
ROLES = ("gnd_plane", "power_regions", "signal")
_cache = {}


def registry():
    return json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))


def plan_of(name: str) -> dict:
    """pcbx.power.layers of a registry board (the designer's own board), once."""
    if name not in _cache:
        entry = next(e for e in registry() if e["name"] == name)
        project = Project.open(ROOT / entry["pcb"])
        classes = classify.classify_nets(project)
        amps = currents.estimate(project, classes)
        _cache[name] = (power.layers(project, classes, amps), power.layers(project, classes, amps))
    return _cache[name][0]


def fact(parts=3, amps=0.5, width=0.2, channels=1):
    return {"net": "/RAIL", "amps": amps, "basis": "user", "parts": parts, "pads": parts, "width_mm": width,
            "channels": channels, "wider_than_the_board": False,
            "width_inputs": {"dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "layer": "F.Cu", "plane": None,
                             "extrapolated": False, "track_mm": 0.15, "clearance_mm": 0.1, "board_narrow_side_mm": 36.0}}


class Rails(unittest.TestCase):
    """Region or track, from the facts of one rail (no board needed)."""

    def decide(self, **what):
        return layers_module._decide_rail(fact(**what), True, 12, 3)

    def test_many_parts_make_a_region(self):
        decided = self.decide(parts=12)
        self.assertEqual(decided["as"], "region")
        self.assertIn("12 parts", decided["reason"])
        self.assertEqual(self.decide(parts=11)["as"], "track")

    def test_a_track_of_several_channels_makes_a_region(self):
        decided = self.decide(parts=5, amps=1.2, width=0.9, channels=4)
        self.assertEqual(decided["as"], "region")
        for word in ("1.2 A", "0.9 mm", "IPC-2152", "4 routing channels"):
            self.assertIn(word, decided["reason"])
        self.assertEqual(self.decide(parts=3, amps=0.8, width=0.4, channels=2)["as"], "track")

    def test_two_parts_are_a_connection_not_a_rail(self):
        decided = self.decide(parts=2, amps=2.0, width=0.97, channels=3)          # a regulator and its capacitor
        self.assertEqual(decided["as"], "track")
        self.assertIn("only 2 parts", decided["reason"])
        self.assertEqual(self.decide(parts=3, amps=2.0, width=0.97, channels=3)["as"], "region")

    def test_a_rail_without_a_known_current_is_judged_by_its_parts_alone(self):
        self.assertEqual(self.decide(parts=3, amps=None, width=None, channels=1)["as"], "track")
        self.assertIn("no current known", self.decide(parts=3, amps=None, width=None, channels=1)["reason"])
        self.assertEqual(self.decide(parts=20, amps=None, width=None, channels=1)["as"], "region")

    def test_fewer_than_four_layers_have_no_region(self):
        decided = layers_module._decide_rail(fact(parts=40, amps=5.0, width=4.0, channels=17), False, 12, 3)
        self.assertEqual(decided["as"], "track")
        self.assertIn("fewer than four copper layers", decided["reason"])


class Stack(unittest.TestCase):
    """The roles of the layers, from the layer count and whether any rail needs a region."""

    @staticmethod
    def stack(count):
        return ["F.Cu"] + [f"In{index}.Cu" for index in range(1, count - 1)] + ["B.Cu"]

    def roles(self, count, any_region=True):
        chosen = layers_module._choose_layers(self.stack(count), any_region)
        for entry in chosen.values():
            self.assertIn(entry["role"], ROLES)
            self.assertTrue(entry["reason"])
        return {layer: entry["role"] for layer, entry in chosen.items()}, chosen

    def test_four_layers(self):
        roles, chosen = self.roles(4)
        self.assertEqual(roles, {"F.Cu": "signal", "In1.Cu": "gnd_plane", "In2.Cu": "power_regions", "B.Cu": "signal"})
        self.assertIn("In1.Cu as their return path", chosen["F.Cu"]["reason"])
        self.assertIn("closed for fast nets", chosen["B.Cu"]["reason"])           # its only neighbour is the power layer

    def test_four_layers_without_a_region_get_a_second_ground_plane(self):
        roles, chosen = self.roles(4, any_region=False)
        self.assertEqual(roles, {"F.Cu": "signal", "In1.Cu": "gnd_plane", "In2.Cu": "gnd_plane", "B.Cu": "signal"})
        self.assertIn("no rail needs a region", chosen["In2.Cu"]["reason"])
        self.assertIn("In2.Cu as their return path", chosen["B.Cu"]["reason"])

    def test_six_layers(self):
        roles, chosen = self.roles(6)
        self.assertEqual(roles, {"F.Cu": "signal", "In1.Cu": "gnd_plane", "In2.Cu": "power_regions", "In3.Cu": "signal",
                                 "In4.Cu": "gnd_plane", "B.Cu": "signal"})
        self.assertIn("In4.Cu as their return path", chosen["In3.Cu"]["reason"])
        roles, chosen = self.roles(6, any_region=False)
        self.assertEqual(roles["In2.Cu"], "signal")                               # more than four layers: a signal layer
        self.assertIn("no rail needs a region", chosen["In2.Cu"]["reason"])

    def test_eight_layers_are_the_owners_stack(self):
        roles, chosen = self.roles(8)                                             # knowledge/boards/H743_FC.yaml
        self.assertEqual([roles[layer] for layer in self.stack(8)],
                         ["signal", "gnd_plane", "signal", "power_regions", "signal", "signal", "gnd_plane", "signal"])
        self.assertIn("closed for fast nets", chosen["In4.Cu"]["reason"])         # LAYOUT_NOTES.md:359

    def test_two_and_three_layers_have_no_power_layer(self):
        roles, _chosen = self.roles(2)
        self.assertEqual(set(roles.values()), {"signal"})
        roles, _chosen = self.roles(3)
        self.assertEqual(roles, {"F.Cu": "signal", "In1.Cu": "gnd_plane", "B.Cu": "signal"})


class Boards(unittest.TestCase):
    """The designers' boards of boards/registry.json."""

    def test_the_owners_h743(self):
        plan = plan_of("h743_fc")
        roles = {entry["name"]: entry["role"] for entry in plan["layers"]}
        self.assertEqual([roles[layer] for layer in plan["copper_layers"]],
                         ["signal", "gnd_plane", "signal", "power_regions", "signal", "signal", "gnd_plane", "signal"])
        self.assertEqual(plan["agreement"]["layers"], {"same": 6, "of": 6, "differences": []})     # the owner's own plan
        self.assertEqual(plan["power_layers"], ["In3.Cu"])
        rails = {rail["net"]: rail for rail in plan["rails"]}
        for net in ("/10V_VTX", "/3V3_MCU", "/5V_BEC", "/5V_SYS", "/Power/10V_RAW", "/VBAT_PAD"):   # his six regions
            self.assertEqual((rails[net]["as"], rails[net]["layer"], plan["designer"]["rails"][net]),
                             ("region", "In3.Cu", "region"), net)
        for net in ("/MCU/VCAP1", "/MCU/VCAP2", "/VBUS", "/Sensors/3V3_BARO", "/USB_C/VBUS_RAW"):
            self.assertEqual((rails[net]["as"], rails[net]["layer"]), ("track", None), net)
        # the choice differs on two rails of 0.8 A (three channels wide on the 15 um inner copper): /EXT_5V, which the
        # owner tried to give a region and found no room for (sources/FC/H743_FC/LAYOUT_NOTES.md: "3V3_A and EXT_5V stay
        # as tracks ... only one via of each can be reached"), and /Power/5V_AUX between the two power muxes
        self.assertEqual(sorted(item["net"] for item in plan["agreement"]["rails"]["differences"]),
                         ["/EXT_5V", "/Power/5V_AUX"])
        self.assertEqual(plan["agreement"]["rails"]["of"], len(plan["rails"]))
        self.assertEqual(plan["region_order"][0], "/5V_BEC")                      # 3 A on 24 parts: the hardest first
        self.assertEqual(sorted(plan["region_order"]), sorted(rail["net"] for rail in plan["rails"] if rail["layer"]))
        self.assertEqual(rails["/5V_BEC"]["basis"], "user")                       # the owner's own current
        self.assertGreater(rails["/5V_BEC"]["width_mm"], rails["/5V_SYS"]["width_mm"])
        self.assertEqual(plan["layers"][3]["rails"], plan["region_order"])        # In3.Cu carries them, in that order

    def test_one_rail_alone_takes_its_layer_as_a_plane(self):
        plan = plan_of("video_4layer")
        rails = {rail["net"]: rail for rail in plan["rails"]}
        self.assertEqual((rails["+5V"]["as"], rails["+5V"]["layer"]), ("plane", "In2.Cu"))
        self.assertIn("supply plane", rails["+5V"]["reason"])
        self.assertEqual(plan["designer"]["rails"]["+5V"], "plane")
        self.assertEqual(plan["agreement"]["layers"]["differences"], [])
        self.assertEqual(plan["agreement"]["rails"]["differences"], [])
        self.assertEqual({entry["name"]: entry["role"] for entry in plan["layers"]},
                         {"F.Cu": "signal", "In1.Cu": "gnd_plane", "In2.Cu": "power_regions", "B.Cu": "signal"})

    def test_two_layers_keep_every_rail_a_track(self):
        plan = plan_of("public_devobordo")
        self.assertEqual(plan["power_layers"], [])
        self.assertEqual(plan["region_order"], [])
        self.assertTrue(plan["rails"])
        for rail in plan["rails"]:
            self.assertEqual((rail["as"], rail["layer"]), ("track", None))
            self.assertIn("fewer than four copper layers", rail["reason"])

    @unittest.skipIf(QUICK, "PCBX_QUICK=1")
    def test_a_rail_wider_than_the_board_says_so(self):
        plan = plan_of("esc_rev1")                                # the owner's ESC: 24.7 A on the battery rail
        battery = next(rail for rail in plan["rails"] if rail["net"] == "+BATT")
        self.assertTrue(battery["wider_than_the_board"])
        self.assertEqual(battery["as"], "region")
        self.assertIn("several layers", battery["reason"])
        self.assertEqual(plan["designer"]["rails"]["+BATT"], "region")            # he has it on every layer

    @unittest.skipIf(QUICK, "PCBX_QUICK=1")
    def test_the_designers_supply_layers_are_read_from_the_copper_itself(self):
        """The CHECKER's finding at B-201's stamp: v1's layer plan calls an inner layer `signal` that a supply rail
        fills (KiCad's fill: royalblue54l_feather In4.Cu VDD 61 % of the board, public_motormonster In1.Cu Vdrive
        38 % + +12V 23 % against 21 % ground). The designer's side is read from the copper per net: where supply
        nets fill more of an inner layer than ground does, and a fifth of the board, it is his power layer."""
        designer = plan_of("royalblue54l_feather")["designer"]
        self.assertIn(designer["measured"], ("fill", "outline"))
        self.assertEqual((designer["layers"]["In2.Cu"], designer["layers"]["In4.Cu"]), ("power_regions", "power_regions"))
        self.assertGreater(designer["copper"]["In4.Cu"]["rails"]["VDD"], 0.5)
        self.assertGreater(designer["copper"]["In4.Cu"]["supply"], designer["copper"]["In4.Cu"]["ground"])
        self.assertEqual(designer["layers"]["In1.Cu"], "gnd_plane")               # a ground plane stays one
        self.assertGreater(designer["copper"]["In1.Cu"]["ground"], designer["copper"]["In1.Cu"]["supply"])
        designer = plan_of("public_motormonster")["designer"]
        self.assertEqual(designer["layers"]["In1.Cu"], "power_regions")
        self.assertGreater(designer["copper"]["In1.Cu"]["supply"], max(0.2, designer["copper"]["In1.Cu"]["ground"]))
        self.assertEqual(designer["layers"]["In2.Cu"], "gnd_plane")
        signal = plan_of("h743_fc")["designer"]                                   # a signal layer with a ground pour stays v1's reading
        self.assertEqual(signal["layers"]["In3.Cu"], "power_regions")
        self.assertLess(signal["copper"]["In2.Cu"]["supply"], 0.2)
        self.assertNotEqual(signal["layers"]["In2.Cu"], "power_regions")

    def test_every_multilayer_board_has_a_plan_with_reasons(self):
        seen = 0
        for entry in registry():
            if QUICK and entry["name"] not in QUICK_BOARDS:
                continue
            if len(Project.open(ROOT / entry["pcb"]).board().copper_layers) < 4:
                continue
            seen += 1
            with self.subTest(board=entry["name"]):
                plan = plan_of(entry["name"])
                self.assertEqual(json.dumps(plan, sort_keys=True), json.dumps(_cache[entry["name"]][1], sort_keys=True))
                self.assertEqual([item["name"] for item in plan["layers"]], plan["copper_layers"])
                roles = {item["name"]: item["role"] for item in plan["layers"]}
                for item in plan["layers"]:
                    self.assertIn(item["role"], ROLES)
                    self.assertTrue(item["reason"], item["name"])
                self.assertEqual(roles[plan["copper_layers"][0]], "signal")
                self.assertEqual(roles[plan["copper_layers"][1]], "gnd_plane")    # the return path of the top layer
                self.assertEqual(roles[plan["copper_layers"][-1]], "signal")
                self.assertTrue(plan["rails"])
                for rail in plan["rails"]:
                    self.assertIn(rail["as"], ("plane", "region", "track"))
                    self.assertTrue(rail["reason"], rail["net"])
                    self.assertEqual(rail["layer"] is not None, rail["as"] != "track", rail["net"])
                    if rail["layer"] is not None:
                        self.assertEqual(roles[rail["layer"]], "power_regions")
                    if rail["amps"] is not None:
                        self.assertIn(rail["basis"], currents.BASES)
                        self.assertGreaterEqual(rail["channels"], 1)
                planes = [rail for rail in plan["rails"] if rail["as"] == "plane"]
                regions = [rail for rail in plan["rails"] if rail["as"] == "region"]
                self.assertFalse(planes and regions)                      # a plane is the ONLY rail of its layer
                self.assertLessEqual(len(planes), 1)
                agreement = plan["agreement"]
                self.assertEqual(agreement["layers"]["of"], len(plan["copper_layers"]) - 2)
                self.assertEqual(agreement["layers"]["same"] + len(agreement["layers"]["differences"]), agreement["layers"]["of"])
                self.assertEqual(agreement["rails"]["same"] + len(agreement["rails"]["differences"]), len(plan["rails"]))
                self.assertEqual(sorted(plan["designer"]["rails"]), sorted(rail["net"] for rail in plan["rails"]))
        self.assertGreaterEqual(seen, 2)


class Numbers(unittest.TestCase):
    def test_every_number_has_a_unit_an_origin_and_a_reason(self):
        from pcbx import params
        self.assertGreaterEqual(len(values.DECLARED), 4)
        for key in values.DECLARED:
            record = values.get(key)
            self.assertEqual(sorted(record), ["key", "origin", "reason", "unit", "value"])
            self.assertIn(record["origin"], params.ORIGINS)
            self.assertIn(record["unit"], params.UNITS)
            self.assertGreater(len(record["reason"]), 40, key)
            self.assertEqual(values.number(key), record["value"])
            self.assertTrue(params.is_declared(key))               # read through the registry, no other door (F6-1)
        self.assertEqual(params.problems([values.record(key) for key in values.DECLARED]), [])
        with self.assertRaises(values.UnknownValue):
            values.get("region.no_such_value")
        owner = params.Context(owner={"region.min_parts": 20})     # the owner's value lies a layer above the declared one
        self.assertEqual((values.number("region.min_parts", owner), values.get("region.min_parts", owner)["origin"]), (20, "owner"))
        self.assertEqual(values.number("region.min_parts"), 12)
        plan = plan_of("public_devobordo")
        self.assertEqual([record["key"] for record in plan["parameters"]],
                         ["region.min_parts", "region.min_channels", "region.min_parts_shared", "region.area_share_min",
                          "region.layer_share_min"])


class Command(unittest.TestCase):
    def test_the_command_prints_one_json_document(self):
        entry = next(e for e in registry() if e["name"] == "public_devobordo")
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["layers", str(ROOT / entry["pcb"])])
        document = json.loads(out.getvalue())                    # exactly one document, nothing beside it
        self.assertEqual(code, 0)
        self.assertEqual((document["ok"], document["command"], document["errors"]), (True, "power layers", []))
        self.assertEqual(document["result"]["copper_layers"], ["F.Cu", "B.Cu"])
        self.assertTrue(document["warnings"])                    # two layers: said, not hidden
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["layers", str(ROOT / "boards" / "no_such_board.kicad_pcb")])
        document = json.loads(out.getvalue())
        self.assertEqual((code, document["ok"], document["result"]), (2, False, None))    # the input cannot be used: exit 2
        self.assertEqual([error["code"] for error in document["errors"]], ["input"])
        self.assertEqual(document["exit_code"], 2)
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.run(argparse.Namespace(power_command=None))
        document = json.loads(out.getvalue())
        self.assertEqual((code, [error["code"] for error in document["errors"]]), (2, ["usage"]))


if __name__ == "__main__":
    unittest.main()
