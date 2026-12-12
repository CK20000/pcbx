"""
B-103 - the current of every supply net with the basis of each value (swarm/INTERFACES.md 5.2).

  * h743_fc and esc_rev1 take the owner's values of knowledge/boards/*.yaml with basis `user`;
  * on every board of boards/registry.json every power_rail / high_current net has a current or is listed in
    `not_estimated` with a reason; no value without a basis and a source; an assumed value says ASSUMED;
  * the rules: regulator rating, fuse, FET and shunt of a half bridge, sum of loads, connector, default; an
    output is limited by its input; a high-current net is never given the 0.5 A default;
  * the owner's file beside the project and the `overrides` argument win.

Needs KiCad (netlist export). PCBX_QUICK=1 checks seven boards instead of all.
"""
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path

import yaml

from pcbx import classify
from pcbx.project import Project
from pcbx.rules import currents

ROOT = Path(__file__).resolve().parents[2]
QUICK = os.environ.get("PCBX_QUICK") == "1"
TMP = ROOT / "tmp" / "builder"
QUICK_BOARDS = ("h743_fc", "esc_rev1", "public_motormonster", "pw_foc_drive", "synth_g4_6layer", "ecc83_tube_amp",
                "public_devobordo")
_cache = {}


def registry():
    return json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))


def both(name: str, overrides=None):
    """(project, classes, currents) of a registry board."""
    key = (name, json.dumps(overrides, sort_keys=True))
    if key not in _cache:
        entry = next(e for e in registry() if e["name"] == name)
        project = Project.open(ROOT / entry["pcb"])
        classes = _cache.get(("classes", name)) or classify.classify_nets(project)
        _cache[("classes", name)] = classes
        _cache[key] = (project, classes, currents.estimate(project, classes, overrides))
    return _cache[key]


def _nets(name: str) -> dict:
    """{net: [(ref, pad number)]} of a registry board, from its netlist."""
    key = ("nets", name)
    if key not in _cache:
        from pcbx import netlist
        _cache[key] = netlist.load(both(name)[0]).board_nets
    return _cache[key]


class Units(unittest.TestCase):
    def test_currents_written_in_a_text(self):
        self.assertEqual(currents.amps_in("500mA PTC"), [0.5])
        self.assertEqual(currents.amps_in("Buck DC/DC Converter, 2A, 5V Output Voltage, 7-40V Input Voltage"), [2.0])
        self.assertEqual(currents.amps_in("1A Low IQ Small Size Low Dropout Voltage Regulator, Fixed Output 3.3V"), [1.0])
        self.assertEqual(currents.amps_in("35A Id, 60V Vds, N-Channel Power MOSFET"), [35.0])
        self.assertEqual(currents.amps_in("2.5 A, 150 mA quiescent"), [2.5, 0.15])
        self.assertEqual(currents.amps_in("SS54A Schottky, AMS1117-3.3, 100nF"), [])
        self.assertEqual(currents.signal_current_a(), 0.02)
        self.assertEqual(currents.default_dt_k(), 10.0)


class OwnersBoards(unittest.TestCase):
    def test_h743_takes_the_owners_values(self):
        _project, _classes, result = both("h743_fc")
        self.assertEqual((result["schema"], result["board"], result["default_dt_k"]), (1, "H743_FC", 10.0))
        self.assertEqual(result["user_file"], "knowledge/boards/H743_FC.yaml")
        owner = {"/VBAT_PAD": 3.0, "/5V_BEC": 3.0, "/Power/10V_RAW": 1.2, "/10V_VTX": 1.2, "/5V_SYS": 0.8, "/3V3_MCU": 0.5}
        for net, amps in owner.items():
            entry = result["nets"][net]
            self.assertEqual((entry["amps"], entry["basis"]), (amps, "user"), net)
            self.assertIn("knowledge/boards/H743_FC.yaml", entry["source"])
            self.assertIn("LAYOUT_NOTES.md:156", entry["source"])
        self.assertEqual(result["nets"]["/VBAT_PAD"]["voltage_v"], 25.2)
        self.assertEqual(result["nets"]["/3V3_MCU"]["voltage_v"], 3.3)
        ground = result["nets"]["/GND"]
        self.assertEqual((ground["amps"], ground["basis"]), (3.0, "sum of loads"))
        self.assertIn("largest supply current returns here", ground["source"])
        self.assertEqual(result["nets"]["/Power/BUCK1_SW"]["amps"], 3.0)             # the inductor current
        self.assertIn("U301", result["nets"]["/Power/BUCK1_SW"]["source"])
        fused = result["nets"]["/VBUS"]
        self.assertEqual((fused["amps"], fused["basis"], fused["voltage_v"]), (0.5, "part", 5.0))
        self.assertIn("F401", fused["source"])
        ldo = result["nets"]["/Sensors/3V3_IMU1"]
        self.assertEqual((ldo["amps"], ldo["basis"]), (0.5, "part"))
        self.assertIn("parts.yaml", ldo["source"])
        self.assertEqual(result["not_estimated"], [])
        self.assertNotIn("/SPI1_SCK", result["nets"])                                # signals are not listed
        self.assertNotIn("/MCU/3V3_A", result["nets"])

    def test_esc_takes_the_owners_values(self):
        _project, _classes, result = both("esc_rev1")
        for net in ("+BATT", "/current sensing/Tu", "/current sensing/Tv", "/current sensing/Tw",
                    "/current sensing/U", "/current sensing/W"):
            entry = result["nets"][net]
            self.assertEqual((entry["amps"], entry["basis"]), (24.7, "user"), net)
            self.assertIn("knowledge/boards/foc_g431_rev1.yaml", entry["source"])
        self.assertEqual(result["nets"]["+BATT"]["voltage_v"], 25.2)
        self.assertEqual((result["nets"]["GND"]["amps"], result["nets"]["GND"]["basis"]), (24.7, "sum of loads"))
        self.assertEqual((result["nets"]["5V"]["amps"], result["nets"]["5V"]["basis"]), (2.0, "part"))     # XL1509: 2 A
        self.assertEqual(result["nets"]["12V"]["voltage_v"], 12.0)
        self.assertEqual(result["nets"]["3V3"]["amps"], 0.5)
        self.assertEqual(result["nets"]["Net-(D17-K)"]["amps"], 2.0)
        self.assertEqual(result["not_estimated"], [])


class EveryBoard(unittest.TestCase):
    def test_every_supply_has_a_current_or_a_reason(self):
        checked = 0
        for entry in registry():
            if QUICK and entry["name"] not in QUICK_BOARDS:
                continue
            with self.subTest(board=entry["name"]):
                _project, classes, result = both(entry["name"])
                skipped = {e["net"]: e for e in result["not_estimated"]}
                for net, record in classes["nets"].items():
                    if record["class"] in ("power_rail", "high_current") and record["pads"] > 1:
                        self.assertTrue(net in result["nets"] or net in skipped, net)
                for net, e in result["nets"].items():
                    self.assertEqual(set(e) - {"pads"}, {"amps", "basis", "source", "voltage_v"}, net)
                    pads_of_net = {f"{ref}.{number}" for ref, number in _nets(entry["name"])[net]}
                    for pad, amps in e.get("pads", {}).items():      # N-011: only pads of the net, only below its current
                        self.assertIn(pad, pads_of_net, net)
                        self.assertGreaterEqual(amps, 0.0, f"{net} {pad}")
                        self.assertLess(amps, e["amps"], f"{net} {pad}")
                    self.assertGreater(e["amps"], 0.0, net)
                    self.assertIn(e["basis"], currents.BASES, net)
                    self.assertGreater(len(e["source"]), 8, net)
                    if e["basis"] == "ASSUMED":
                        self.assertIn("ASSUMED", e["source"])
                        self.assertEqual(e["amps"], 0.5)
                        self.assertEqual(classes["nets"][net]["class"], "power_rail")     # never a high-current net
                    self.assertIn(classes["nets"][net]["class"], ("power_rail", "high_current", "switch_node", "gnd"), net)
                for e in result["not_estimated"]:
                    self.assertEqual(set(e), {"net", "class", "reason"})
                    self.assertGreater(len(e["reason"]), 10)
                    self.assertNotIn(e["net"], result["nets"])
                checked += 1
        self.assertEqual(checked, len(QUICK_BOARDS) if QUICK else len(registry()))

    def test_bridge_nets_by_fet_and_shunt(self):
        _project, classes, result = both("public_motormonster")
        for net in ("1A+", "1A-", "1B+", "1B-", "S1A_Ret", "S1B_Ret", "Vdrive"):
            entry = result["nets"][net]
            self.assertAlmostEqual(entry["amps"], 3.54, places=2, msg=net)      # sqrt(1 W / 0.08 ohm)
            self.assertEqual(entry["basis"], "part")
            self.assertIn("sqrt(P / R)", entry["source"])
        self.assertEqual((result["nets"]["+5V"]["amps"], result["nets"]["+5V"]["basis"]), (0.5, "part"))     # the fuse
        self.assertEqual(result["nets"]["+12V"]["amps"], 1.0)                   # LM5164: "1A synchronous buck"
        self.assertEqual(result["nets"]["+1V1"]["basis"], "sum of loads")

    def test_a_high_current_net_is_not_guessed(self):
        _project, classes, result = both("pw_foc_drive")
        skipped = {e["net"]: e for e in result["not_estimated"]}
        self.assertEqual(classes["nets"]["+BATT"]["class"], "high_current")
        for net in ("+BATT", "Motor out", "/p+"):
            self.assertIn(net, skipped)
            self.assertIn("pcbx.yaml", skipped[net]["reason"])
            self.assertNotIn(net, result["nets"])
        self.assertEqual(result["nets"]["3V3"]["amps"], 1.0)                    # AMS1117
        tube = both("ecc83_tube_amp")[2]
        self.assertEqual(tube["nets"], {})
        self.assertEqual([e["net"] for e in tube["not_estimated"]], ["GND"])


class PadCurrents(unittest.TestCase):
    """ACCEPTANCE_NOTES N-011: the current a pad can source or sink, where that is less than its net's current."""

    def test_h743_capacitors_test_points_resistors_and_the_mcu(self):
        _project, classes, result = both("h743_fc")
        ground = result["nets"]["/GND"]["pads"]
        rail = result["nets"]["/3V3_MCU"]["pads"]
        first = classes["decoupling"][0]                                          # C101, 100 nF at U101 pin 11
        self.assertEqual((first["cap"], first["net"], first["gnd_net"]), ("C101", "/3V3_MCU", "/GND"))
        self.assertEqual((rail["C101.1"], ground["C101.2"]), (0.0, 0.0))          # both ends of a decoupling capacitor
        self.assertEqual(ground["C113.2"], 0.0)                                   # a load capacitor of the crystal
        self.assertEqual(ground["TP1.1"], 0.0)                                    # a test point
        self.assertTrue(0.0 < ground["R101.2"] < 0.01)                            # a pull-down: V / R (N-016)
        self.assertEqual((ground["U101.10"], rail["U101.6"]), (0.15, 0.15))       # the STM32H743: its own supply current
        self.assertEqual((ground["U503.3"], ground["U501.4"], ground["Y101.2"]), (0.05, 0.03, 0.0))    # class values: logic, memory, crystal
        for pad in ("C106.2", "C302.2", "C305.2", "U301.2", "J401.A1", "U201.2"):  # bulk, converter in / out, buck, connector, LDO
            self.assertNotIn(pad, ground, pad)
        bec = result["nets"]["/5V_BEC"]["pads"]
        self.assertEqual((bec["C320.1"], bec["TP7.1"]), (0.0, 0.0))               # small capacitor, test point
        self.assertEqual(bec["U602.5"], 0.05)                                     # logic: the ASSUMED class value
        for pad in ("R207.1", "U601.3"):                                          # parts that are not fitted (DNP): no entry, as in the
            self.assertNotIn(pad, bec, pad)                                       # judge inputs - a pad without one counts with the net's current
        for pad in ("C305.1", "L301.2", "J602.1", "D602.1"):
            self.assertNotIn(pad, bec, pad)
        # N-019e: a signal pin on a rail (KiCad pin type input: feedback, enable, strap) carries no load current ...
        self.assertEqual(bec["U301.6"], 0.0)                                      # FB of the buck on its own 3 A output
        self.assertEqual(result["nets"]["/5V_SYS"]["pads"]["U201.3"], 0.0)        # EN of the LDO
        self.assertEqual(result["nets"]["/VBAT_PAD"]["pads"]["U301.9"], 0.0)      # EN of the buck on the battery rail
        self.assertEqual(ground["U303.4"], 0.0)                                   # a strap pin of the driver on ground
        # ... the switch pin of the converter is typed output and is a load pin by the part knowledge: the net's current
        self.assertNotIn("U301.3", result["nets"]["/Power/BUCK1_SW"]["pads"])
        self.assertEqual(result["nets"]["/Power/BUCK1_SW"]["pads"], {"C304.2": 0.0})   # the bootstrap capacitor
        self.assertNotIn("pads", result["nets"]["/USB_C/VBUS_RAW"])               # connector, fuse, protection: the net's current

    def test_a_resistor_into_a_signal_net_and_the_gate_driver_on_a_phase(self):
        _project, classes, result = both("esc_rev1")
        phase = result["nets"]["/current sensing/U"]
        self.assertEqual(phase["amps"], 24.7)
        self.assertEqual(phase["pads"]["C6.2"], 0.0)                              # bootstrap capacitor
        self.assertTrue(0.0 < phase["pads"]["R26.2"] < 0.01)                      # gate pull-down: 25.2 V / R
        self.assertEqual(phase["pads"]["U8.18"], 0.0001)                          # the driver's own supply current
        self.assertTrue(0.0 < phase["pads"]["R14.1"] < 24.7)                      # sense resistor into the amplifier: V / R, not the phase current
        for pad in ("Q1.3", "Q2.2", "R22.1"):                                     # FETs and the shunt carry the phase current
            self.assertNotIn(pad, phase["pads"], pad)
        shunt = classes["shunts"][0]
        self.assertIn("R22", [entry["ref"] for entry in classes["shunts"]], shunt)

    def test_n022_the_pad_currents_are_those_of_the_judge_inputs(self):
        """The judge inputs (results/judge/<board>/currents.json, approved, D-140) are the reference for the current a
        pad can source or sink (ACCEPTANCE_NOTES N-022): the engine derives its own with the same rules and the two
        agree pad by pad - a signal pin of type input 0 A, a supply or load pin its current whatever its symbol types
        it, the part's own value only for a part the part knowledge has, no entry for a part that is not fitted."""
        boards = QUICK_BOARDS if QUICK else tuple(entry["name"] for entry in registry())
        compared = 0
        for name in boards:
            reference = ROOT / "results" / "judge" / name / "currents.json"
            if not reference.is_file():
                continue
            judge = json.loads(reference.read_text(encoding="utf-8"))["nets"]
            mine = both(name)[2]["nets"]
            for net in sorted(set(mine) & set(judge)):
                if abs(float(mine[net]["amps"]) - float(judge[net]["amps"])) > 1e-9:
                    continue                                  # a net current the owner changed after the estimate: not the pad rule
                own, theirs = mine[net].get("pads") or {}, judge[net].get("pads") or {}
                self.assertEqual(sorted(own), sorted(theirs), f"{name} {net}")
                for pad, value in own.items():
                    self.assertAlmostEqual(float(value), float(theirs[pad]), delta=0.01 * max(float(value), 1e-9), msg=f"{name} {net} {pad}")
                    compared += 1
        self.assertGreater(compared, 300)

    def test_n016b_an_led_carries_what_it_draws_not_the_current_of_its_net(self):
        """N-016b (B-316 with C-703, 2026-12-02): an LED passes its own forward current - the class value of the part
        knowledge (ASSUMED 0.06 A) - as the judge inputs read it; it is not among the parts that pass their net's
        current. With `led` in that list h743_fc D103.1 counted with the 3 A of /GND, the judge said 0.06 A, and the
        comparison pad by pad named every LED."""
        self.assertNotIn("led", currents.PAD_PASSES_NET_CURRENT)
        self.assertIn("diode", currents.PAD_PASSES_NET_CURRENT)                   # a rectifier or a protection diode does pass it
        leds = {"h743_fc": [("/GND", "D103.1")], "public_devobordo": [("GND", "D3.1"), ("GND", "D4.1")],
                "synth_g4_6layer": [("GND", "D1.1"), ("GND", "D2.1")]}
        for name, pads in leds.items():
            nets = both(name)[2]["nets"]
            for net, pad in pads:
                self.assertEqual((nets[net].get("pads") or {}).get(pad), 0.06, f"{name} {net} {pad}")
                self.assertGreater(nets[net]["amps"], 0.06, f"{name} {net}")          # the net's own current is not the LED's
        bec = both("h743_fc")[2]["nets"]["/5V_BEC"]["pads"]
        self.assertNotIn("D602.1", bec)                                           # the diode beside it: still the net's current

    def test_a_sum_of_loads_with_unknown_terms_is_not_below_the_default(self):
        _project, _classes, result = both("royalblue54l_feather")
        entry = result["nets"]["VDD"]
        self.assertEqual((entry["amps"], entry["basis"]), (0.5, "sum of loads"))
        self.assertIn("3 more parts without a known current", entry["source"])
        self.assertIn("0.02 A is below the 0.5 A", entry["source"])


class Overrides(unittest.TestCase):
    def setUp(self):
        self.tmp = TMP / f"test_currents_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_argument_wins_and_an_output_is_limited_by_its_input(self):
        _project, _classes, result = both("h743_fc", {"currents": {"/5V_SYS": 0.3, "/Power/5V_AUX": {"amps": 1.5, "source": "bench supply"}}})
        entry = result["nets"]["/5V_SYS"]
        self.assertEqual((entry["amps"], entry["basis"], entry["source"]), (0.3, "user", "overrides argument"))
        self.assertEqual(result["nets"]["/Power/5V_AUX"]["amps"], 1.5)
        self.assertIn("bench supply", result["nets"]["/Power/5V_AUX"]["source"])
        limited = result["nets"]["/Sensors/3V3_IMU1"]                           # LDO U201: 0.5 A part, 0.3 A in
        self.assertEqual((limited["amps"], limited["basis"]), (0.3, "part"))
        self.assertIn("limited by its input /5V_SYS 0.3 A", limited["source"])
        self.assertEqual(result["nets"]["/3V3_MCU"]["amps"], 0.5)               # the owner's own value is not touched
        with self.assertRaises(ValueError):
            currents.estimate(*both("h743_fc")[:2], overrides={"/5V_SYS": 0})

    def test_file_beside_the_project_wins_and_yaml_form(self):
        folder = self.tmp / "proj"
        shutil.copytree(ROOT / "boards" / "public_devobordo", folder)
        (folder / "devboard.pcbx.yaml").write_text(
            "currents:\n  +3V3: {amps: 0.2, basis: user, source: measured on the bench}\n  VBUS: 0.9\n", encoding="utf-8")
        project = Project.open(folder / "devboard.kicad_pcb")
        classes = classify.classify_nets(project)
        result = currents.estimate(project, classes)
        self.assertEqual((result["nets"]["+3V3"]["amps"], result["nets"]["+3V3"]["basis"]), (0.2, "user"))
        self.assertIn("measured on the bench", result["nets"]["+3V3"]["source"])
        self.assertIn("devboard.pcbx.yaml", result["nets"]["+3V3"]["source"])
        self.assertEqual(result["nets"]["VBUS"]["amps"], 0.9)
        self.assertEqual(result["nets"]["GND"]["amps"], 0.9)
        path = currents.write(result, self.tmp / "out" / "currents.yaml")
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# currents.yaml"))
        loaded = yaml.safe_load(text)
        self.assertEqual(loaded["nets"], result["nets"])
        self.assertEqual(list(loaded)[:3], ["schema", "board", "default_dt_k"])
        self.assertEqual(loaded["not_estimated"], result["not_estimated"])

    def test_a_file_beside_the_project_is_laid_over_the_knowledge_file_net_by_net(self):
        folder = self.tmp / "h743"
        shutil.copytree(ROOT / "boards" / "h743_fc", folder)
        (folder / "H743_FC.pcbx.yaml").write_text("currents:\n  /5V_SYS: 0.6\n", encoding="utf-8")
        project = Project.open(folder / "H743_FC.kicad_pcb")
        data, shown = classify.user_file(project)
        self.assertTrue(shown.endswith("H743_FC.pcbx.yaml + knowledge/boards/H743_FC.yaml"), shown)
        self.assertEqual(data["currents"]["/5V_SYS"], 0.6)
        self.assertEqual(data["currents"]["/VBAT_PAD"]["amps"], 3.0)             # the owner's other nets are still there
        self.assertEqual(data["layer_plan"]["In1.Cu"], "gnd_plane")
        result = currents.estimate(project, both("h743_fc")[1])
        self.assertEqual((result["nets"]["/5V_SYS"]["amps"], result["nets"]["/5V_SYS"]["basis"]), (0.6, "user"))
        self.assertEqual((result["nets"]["/VBAT_PAD"]["amps"], result["nets"]["/VBAT_PAD"]["basis"]), (3.0, "user"))


if __name__ == "__main__":
    unittest.main()
