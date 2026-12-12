"""
B-102 - the net classifier and the circuit structures (swarm/INTERFACES.md 5.1, ACCEPTANCE 8 "Rules" 1).

  * every net of every board of boards/registry.json has exactly one of the eleven classes and a reason that
    names evidence; a net with one pad is never a supply (CASE-034 on boards/video_4layer);
  * h743_fc: the 23 nets of the owner's Rev B fast-net table are fast classes, both converters with their
    inductors and capacitors, both crystals, and the 68 capacitor - pin pairs of fc_check.py CAPS (at least 60
    must be found; measured 2026-12-01: 67 with IC and pin, 68 with the IC);
  * esc_rev1: six half bridges of 12 FETs, two shunts with their amplifiers, the gate driver, pull-downs that
    return to the phase node; a copy whose high-side pull-down is rewired to ground gives the HR-PWR-03 finding;
  * the classes do not depend on where the parts lie: the unplaced `place` input gives the same class per net;
  * overrides of the owner win; classes.json and classify_report.md have the documented form.

Needs KiCad (netlist export). PCBX_QUICK=1 checks seven boards instead of all.
"""
import json
import os
import re
import shutil
import time
import unittest
import uuid
from pathlib import Path

from pcbx import classify, knowledge, sexpr
from pcbx.project import Project

ROOT = Path(__file__).resolve().parents[2]
QUICK = os.environ.get("PCBX_QUICK") == "1"
TMP = ROOT / "tmp" / "builder"
QUICK_BOARDS = ("h743_fc", "esc_rev1", "video_4layer", "public_devobordo", "synth_unknown_parts", "ecc83_tube_amp",
                "public_motormonster")
FAST_NETS_H743 = """/Memory_OSD/OSD_MISO_5V /SPI1_MISO /SPI1_MOSI /SPI1_SCK /SPI2_MISO /SPI2_MOSI /SPI2_SCK /SPI3_MISO
/SPI3_MOSI /SPI3_SCK /SPI4_MISO /SPI4_MOSI /SPI4_SCK /USB_DM /USB_DP /Memory_OSD/OSD_VIN /Memory_OSD/VIDEO_AC /VIDEO_IN
/VIDEO_OUT /MCU/HSE_IN /MCU/HSE_OUT /Memory_OSD/OSD_XFB /Memory_OSD/OSD_XIN""".split()      # REV_B_LOG.md:180
_cache = {}


def registry():
    return json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))


def classes_of(name: str) -> dict:
    if name not in _cache:
        entry = next(e for e in registry() if e["name"] == name)
        _cache[name] = classify.classify_nets(Project.open(ROOT / entry["pcb"]))
    return _cache[name]


def caps_table() -> dict:
    """The CAPS table of the owner's fc_check.py: capacitor -> (IC, pin)."""
    source = (ROOT / "sources" / "FC" / "H743_FC" / "fc_check.py").read_text(encoding="utf-8")
    block = source[source.index("CAPS = {"):source.index("NET_TARGETS")]
    pattern = r"'(C\d+)':\('(\w+)','(\w+)',(\d+),'(\w+)'\)"
    return {m.group(1): (m.group(2), m.group(3)) for m in re.finditer(pattern, block)}


class Names(unittest.TestCase):
    def test_leaf_tokens_and_markup(self):
        self.assertEqual(classify.leaf_name("/Memory_OSD/OSD_MISO_5V"), "OSD_MISO_5V")
        self.assertEqual(classify.leaf_name("/SCL{slash}21"), "SCL/21")
        self.assertEqual(classify.leaf_name("/Debugger/SWD_TRG.~{RESET}"), "SWD_TRG.RESET")
        self.assertEqual(classify.pin_label("~{EN}"), "EN")
        self.assertEqual(classify.pin_label("V_{IN}"), "VIN")
        self.assertEqual(classify.tokens_of("SPI1_SCK"), ["SPI1", "SCK"])
        self.assertEqual(classify.tokens_of("GPIO26/ADC0"), ["GPIO26", "ADC0"])
        self.assertEqual(classify.stems_of(["SPI1", "SCK"]), {"SPI1", "SPI", "SCK"})

    def test_voltage_written_in_a_name(self):
        for name, volts in (("+3V3", 3.3), ("3V3", 3.3), ("5V", 5.0), ("+12V", 12.0), ("+1V1", 1.1), ("+3.3V", 3.3),
                            ("/10V_VTX", 10.0), ("/Power/5V_AUX", 5.0), ("3v3-LDO1", 3.3), ("-12V", -12.0),
                            ("/Sensors/3V3_IMU1", 3.3), ("1.65v", 1.65)):
            self.assertEqual(classify.voltage_of_name(name), volts, name)
        for name in ("VBUS", "GND", "/M1", "GPIO5", "/UART5_TX", "V5", "/SPI3_SCK", "Net-(U1-PA5)", "/IO/RX3_PAD"):
            self.assertIsNone(classify.voltage_of_name(name), name)


class EveryBoard(unittest.TestCase):
    def test_every_net_has_one_of_the_eleven_classes_and_a_reason(self):
        eleven = set(knowledge.NET_CLASSES)
        self.assertEqual(len(eleven), 11)
        checked = 0
        for entry in registry():
            if QUICK and entry["name"] not in QUICK_BOARDS:
                continue
            with self.subTest(board=entry["name"]):
                project = Project.open(ROOT / entry["pcb"])
                result = classes_of(entry["name"])
                board = project.board()
                self.assertEqual(set(result["nets"]), set(board.nets()) - {""})         # every net of the board
                for net, record in result["nets"].items():
                    self.assertIn(record["class"], eleven, net)
                    self.assertGreater(len(record["reason"]), 10, net)
                    self.assertTrue(record["evidence"], net)
                    self.assertIn(record["confidence"], ("high", "medium", "low"), net)
                    self.assertEqual(set(record), {"class", "reason", "evidence", "confidence", "bus", "pair", "voltage_v", "pads"})
                    if record["pads"] <= 1 or net.startswith("unconnected-("):                # CASE-034
                        self.assertEqual(record["class"], "slow_digital", net)
                        self.assertIn("single pad", record["reason"])
                for key in ("pairs", "buses", "parts", "main_controller", "converters", "half_bridges", "shunts",
                            "crystals", "decoupling", "ground_nets", "supply_nets", "findings"):
                    self.assertIn(key, result)
                self.assertEqual(result["schema"], 1)
                for net in result["ground_nets"]:
                    self.assertEqual(result["nets"][net]["class"], "gnd")
                for net in result["supply_nets"]:
                    self.assertIn(result["nets"][net]["class"], ("power_rail", "high_current"), net)
                for ref, part in result["parts"].items():
                    self.assertEqual(set(part), {"class", "role", "sensitive", "noisy"})
                for pair in result["pairs"]:
                    self.assertEqual(result["nets"][pair["p"]]["pair"], pair["n"])
                    self.assertEqual(result["nets"][pair["n"]]["class"], "diff_pair")
                for name, members in result["buses"].items():
                    for net in members:
                        self.assertEqual(result["nets"][net]["bus"], name)
                checked += 1
        self.assertEqual(checked, len(QUICK_BOARDS) if QUICK else len(registry()))

    def test_case_034_video_board(self):
        result = classes_of("video_4layer")
        self.assertEqual(len(result["nets"]), 588)
        for net, record in result["nets"].items():
            if net.startswith("unconnected-("):
                self.assertNotEqual(record["class"], "power_rail", net)
            if record["pads"] <= 1:
                self.assertNotIn(record["class"], ("power_rail", "high_current"), net)
            self.assertTrue(record["class"] and record["reason"], net)
        self.assertIn("unconnected-(BUS1-+12V-PadA2)", result["nets"])                # a "12 V supply" with one pad
        self.assertEqual(result["nets"]["unconnected-(BUS1-+12V-PadA2)"]["class"], "slow_digital")
        self.assertEqual(result["nets"]["GND"]["class"], "gnd")
        self.assertEqual(len(result["crystals"]), 3)

    def test_boards_without_digital_parts_and_without_any_knowledge(self):
        tube = classes_of("ecc83_tube_amp")
        self.assertEqual(tube["main_controller"], None)
        signal = [r for r in tube["nets"].values() if r["pads"] > 1 and r["class"] != "gnd"]
        self.assertTrue(signal and all(r["class"] == "analog" for r in signal))
        self.assertTrue(all(r["confidence"] == "low" for r in signal))                    # said honestly
        bare = classes_of("synth_unknown_parts")
        self.assertEqual(len(bare["nets"]), 5)
        self.assertEqual(bare["netlist_source"], "board")
        self.assertTrue(all(r["confidence"] == "low" for r in bare["nets"].values()))


class H743(unittest.TestCase):
    def test_fast_nets_of_the_owners_table(self):
        result = classes_of("h743_fc")
        self.assertEqual(len(FAST_NETS_H743), 23)
        for net in FAST_NETS_H743:
            self.assertIn(result["nets"][net]["class"], classify.FAST, net)
        self.assertEqual(result["nets"]["/SPI1_SCK"]["class"], "high_speed")
        self.assertEqual(result["nets"]["/SPI1_SCK"]["bus"], "SPI1")
        self.assertEqual(result["nets"]["/MCU/HSE_IN"]["class"], "clock_crystal")
        self.assertEqual(result["nets"]["/USB_DP"]["class"], "diff_pair")
        self.assertEqual(result["nets"]["/USB_DP"]["pair"], "/USB_DM")
        self.assertIn({"p": "/USB_DP", "n": "/USB_DM", "kind": "usb", "z_diff_ohm": 90.0}, result["pairs"])
        self.assertIn({"p": "/IO/CANH", "n": "/IO/CANL", "kind": "can", "z_diff_ohm": 120.0}, result["pairs"])
        # the chip selects, UARTs, I2C and the motor outputs are not fast
        for net in ("/OSD_CS", "/FLASH_CS", "/UART1_TX", "/I2C1_SCL", "/M1", "/MCU/SWCLK", "/MCU/NRST"):
            self.assertEqual(result["nets"][net]["class"], "slow_digital", net)

    def test_supplies_ground_and_analog(self):
        result = classes_of("h743_fc")
        self.assertEqual(result["ground_nets"], ["/GND"])
        for net in ("/VBAT_PAD", "/5V_BEC", "/Power/10V_RAW", "/10V_VTX", "/5V_SYS", "/3V3_MCU"):    # the owner's rails
            self.assertEqual(result["nets"][net]["class"], "power_rail", net)
            self.assertIn(net, result["supply_nets"])
        self.assertEqual(result["nets"]["/3V3_MCU"]["voltage_v"], 3.3)
        self.assertEqual(result["nets"]["/VBAT_PAD"]["voltage_v"], 25.2)                            # knowledge/boards/H743_FC.yaml
        self.assertEqual(result["user_file"], "knowledge/boards/H743_FC.yaml")
        self.assertEqual(result["nets"]["/VBAT_ADC"]["class"], "analog")                            # a measured voltage, not a rail
        self.assertEqual(result["nets"]["/MCU/3V3_A"]["class"], "analog")                           # VDDA behind the ferrite bead
        self.assertIn("filtered analog supply", result["nets"]["/MCU/3V3_A"]["reason"])
        self.assertEqual(result["nets"]["/Power/BUCK1_SW"]["class"], "switch_node")
        self.assertEqual(result["nets"]["/Power/BUCK1_BOOT"]["class"], "gate_drive")
        self.assertEqual(result["nets"]["/Power/BUCK2_FB"]["class"], "analog")
        self.assertEqual(result["nets"]["/Memory_OSD/OSD_MISO_5V"]["class"], "high_speed")          # not a 5 V rail

    def test_converters_crystals_controller_parts(self):
        result = classes_of("h743_fc")
        converters = {c["ic"]: c for c in result["converters"]}
        self.assertEqual(sorted(converters), ["U301", "U302"])
        first = converters["U301"]
        self.assertEqual((first["inductor"], first["switch_net"], first["vin_net"], first["vout_net"], first["gnd_net"]),
                         ("L301", "/Power/BUCK1_SW", "/VBAT_PAD", "/5V_BEC", "/GND"))
        self.assertEqual((first["vin_pin"], first["gnd_pin"], first["sw_pin"]), ("1", "2", "3"))
        self.assertEqual(first["input_caps"], ["C302", "C303"])
        self.assertEqual(first["output_caps"], ["C305", "C306", "C307"])
        self.assertEqual(converters["U302"]["output_caps"], ["C313", "C314", "C315", "C316", "C330", "C331"])
        self.assertEqual(converters["U302"]["feedback_net"], "/Power/BUCK2_FB")
        crystals = {c["ref"]: c for c in result["crystals"]}
        self.assertEqual(sorted(crystals), ["Y101", "Y501"])
        self.assertEqual(crystals["Y101"], {"ref": "Y101", "nets": ["/MCU/HSE_IN", "/MCU/HSE_OUT"],
                                            "load_caps": ["C113", "C114"], "ic": "U101"})
        self.assertEqual(crystals["Y501"]["ic"], "U502")
        self.assertEqual(result["main_controller"], "U101")
        parts = result["parts"]
        self.assertEqual(parts["U101"], {"class": "mcu", "role": "main_controller", "sensitive": False, "noisy": False})
        for ref in ("U204", "U205", "U206", "U207", "Y101", "Y501"):                       # IMUs, barometers, crystals
            self.assertTrue(parts[ref]["sensitive"], ref)
        for ref in ("U301", "U302", "L301", "L302"):
            self.assertTrue(parts[ref]["noisy"], ref)
        self.assertEqual(result["half_bridges"], [])
        self.assertEqual(sorted(result["buses"]["MOTOR"]), [f"/M{i}" for i in range(1, 9)])

    def test_capacitor_pairs_of_fc_check(self):
        result = classes_of("h743_fc")
        table = caps_table()
        self.assertEqual(len(table), 68)
        tied = {entry["part"]: (entry["ic"], entry["pin"]) for entry in result["support"]}
        exact = [cap for cap, pair in table.items() if tied.get(cap) == pair]
        same_ic = [cap for cap, pair in table.items() if tied.get(cap, ("",))[0] == pair[0]]
        self.assertGreaterEqual(len(exact), 60)             # the task: at least 60 of 68
        self.assertGreaterEqual(len(exact), 67)             # measured
        self.assertEqual(len(same_ic), 68)
        entry = next(e for e in result["decoupling"] if e["cap"] == "C101")
        self.assertEqual(entry, {"cap": "C101", "ic": "U101", "pin": "11", "net": "/3V3_MCU", "gnd_net": "/GND",
                                 "kind": "small", "value_f": entry["value_f"]})
        self.assertAlmostEqual(entry["value_f"], 1e-7)
        kinds = {e["cap"]: e["kind"] for e in result["decoupling"]}
        self.assertEqual((kinds["C305"], kinds["C327"], kinds["C203"]), ("bulk", "bulk", "small"))    # 22 uF, 4.7 uF, 1 uF
        roles = {e["part"]: e["role"] for e in result["support"]}
        self.assertEqual((roles["C304"], roles["C113"], roles["C305"]), ("bootstrap_cap", "load_cap", "output_cap"))

    def test_classes_do_not_depend_on_the_placement(self):
        placed = classes_of("h743_fc")
        started = time.time()
        loose = classify.classify_nets(Project.open(ROOT / "bench" / "boards" / "h743_fc" / "place" / "H743_FC.kicad_pro"))
        self.assertLess(time.time() - started, 30.0)
        self.assertEqual({net: r["class"] for net, r in loose["nets"].items()},
                         {net: r["class"] for net, r in placed["nets"].items()})
        self.assertEqual(len(loose["support"]), len(placed["support"]))                  # every capacitor is dealt out
        self.assertTrue(all(entry["distance_mm"] is None for entry in loose["support"]))
        table = caps_table()
        tied = {entry["part"]: entry["ic"] for entry in loose["support"]}
        self.assertGreaterEqual(sum(1 for cap, pair in table.items() if tied.get(cap) == pair[0]), 55)   # measured 60
        self.assertEqual([c["output_caps"] for c in loose["converters"]], [c["output_caps"] for c in placed["converters"]])


class Esc(unittest.TestCase):
    def test_half_bridges_shunts_and_gate_driver(self):
        result = classes_of("esc_rev1")
        bridges = result["half_bridges"]
        self.assertEqual(len(bridges), 6)
        fets = {b["high"] for b in bridges} | {b["low"] for b in bridges}
        self.assertEqual(fets, {f"Q{i}" for i in range(1, 13)})
        self.assertEqual({b["switch_net"] for b in bridges},
                         {"/current sensing/U", "/current sensing/Tv", "/current sensing/W"})
        for bridge in bridges:
            self.assertEqual((bridge["supply_net"], bridge["return_net"], bridge["shunt"]), ("+BATT", "GND", None))
            self.assertEqual(len(bridge["gate_resistors"]), 2)
            self.assertEqual(len(bridge["pulldowns"]), 2)                    # one per gate, on the driver side
            self.assertGreaterEqual(len(bridge["caps"]), 4)
            self.assertEqual(result["nets"][bridge["gate_nets"]["high"]]["class"], "gate_drive")
            self.assertEqual(result["parts"][bridge["high"]]["role"], "high_side_fet")
            self.assertTrue(result["parts"][bridge["low"]]["noisy"])
        shunts = {s["ref"]: s for s in result["shunts"]}
        self.assertEqual(sorted(shunts), ["R22", "R23"])
        self.assertEqual((shunts["R22"]["amplifier"], shunts["R23"]["amplifier"]), ("U1", "U4"))
        self.assertEqual(shunts["R22"]["sense_nets"], ["Net-(U1-IN+)", "Net-(U1-IN-)"])
        self.assertEqual(shunts["R22"]["pads"], ["1", "2"])
        self.assertEqual(result["parts"]["U8"], {"class": "gate_driver", "role": "gate_driver", "sensitive": False, "noisy": False})
        self.assertEqual(result["parts"]["U1"]["role"], "sense_amplifier")
        self.assertEqual(result["main_controller"], "U2")
        self.assertFalse([text for text in result["findings"] if "HR-PWR-03" in text])     # the pull-downs are right

    def test_net_classes_of_the_power_stage(self):
        nets = classes_of("esc_rev1")["nets"]
        expected = {"+BATT": "high_current", "GND": "gnd", "/current sensing/U": "switch_node",
                    "/current sensing/Tu": "switch_node", "/current sensing/Tv": "switch_node",
                    "/current sensing/Tw": "switch_node", "HO1": "gate_drive", "LO3": "gate_drive",
                    "Net-(Q1-G)": "gate_drive", "Net-(D2-K)": "gate_drive", "Net-(U1-IN+)": "current_sense",
                    "Net-(U4-IN-)": "current_sense", "ADC1": "analog", "/current sensing/1.65V": "analog",
                    "Net-(U2-VDDA)": "analog", "12V": "power_rail", "5V": "power_rail", "3V3": "power_rail",
                    "Net-(D17-K)": "switch_node", "UH": "slow_digital", "DSHOT": "slow_digital", "SCL": "slow_digital"}
        for net, cls in expected.items():
            self.assertEqual(nets[net]["class"], cls, net)
        self.assertEqual(nets["+BATT"]["voltage_v"], 25.2)
        self.assertEqual(nets["12V"]["voltage_v"], 12.0)
        self.assertIn("R22", nets["/current sensing/Tu"]["reason"])

    def test_high_side_pull_down_to_ground_is_a_finding(self):
        """HR-PWR-03: the HO pull-down returns to the phase node. A copy of the board with R26 rewired to GND."""
        folder = TMP / f"test_classify_{uuid.uuid4().hex[:8]}"
        self.addCleanup(shutil.rmtree, folder, True)
        shutil.copytree(ROOT / "boards" / "esc_rev1", folder)
        path = folder / "foc_g431_rev1.kicad_pcb"
        doc = sexpr.load(path)
        ground = next(node for node in doc.root.children("net") if node.values()[1:] == ["GND"])
        changed = 0
        for footprint in doc.root.children("footprint"):
            reference = next((prop.values()[1] for prop in footprint.children("property") if prop.values()[0] == "Reference"), "")
            if reference != "R26":
                continue
            for pad in footprint.children("pad"):
                net = pad.child("net")
                if net is not None and net.values()[1] == "/current sensing/U":
                    net.set_atoms(int(ground.values()[0]), sexpr.Q("GND"))
                    changed += 1
        self.assertEqual(changed, 1)
        sexpr.dump(doc, path)
        result = classify.classify_nets(Project.open(path))
        found = [text for text in result["findings"] if "HR-PWR-03" in text]
        self.assertEqual(len(found), 1)
        self.assertIn("R26", found[0])
        self.assertIn("not to the phase node", found[0])
        self.assertTrue(any("board and schematic differ" in text for text in result["findings"]))   # pcbx changes no netlist


class OtherBoards(unittest.TestCase):
    def test_stepper_bridges_with_unnamed_fet_pins(self):
        result = classes_of("public_motormonster")
        self.assertEqual(len(result["half_bridges"]), 4)                     # two H bridges of a stepper driver
        self.assertEqual({b["switch_net"] for b in result["half_bridges"]}, {"1A+", "1A-", "1B+", "1B-"})
        self.assertEqual({b["shunt"] for b in result["half_bridges"]}, {"R_S1A1", "R_S1B1"})
        self.assertEqual(result["nets"]["1A+"]["class"], "switch_node")      # a phase, not a differential pair
        self.assertEqual(result["nets"]["Vdrive"]["class"], "high_current")
        self.assertTrue(any("ASSUMED from its package" in text for text in result["findings"]))
        self.assertTrue(any("hangs on pin U5.7" in text for text in result["findings"]))     # BST and SW swapped
        self.assertEqual([p["kind"] for p in result["pairs"]], ["usb", "usb", "usb"])

    def test_usb_spi_crystal_on_a_small_controller_board(self):
        result = classes_of("public_devobordo")
        nets = result["nets"]
        self.assertEqual(nets["USB_D+"]["class"], "diff_pair")
        self.assertEqual(nets["Net-(U1-USB_DP)"]["pair"], "Net-(U1-USB_DM)")     # behind the series resistors
        self.assertEqual(nets["QSPI_SCLK"]["class"], "high_speed")
        self.assertEqual(nets["QSPI_SD2"]["class"], "high_speed")
        self.assertEqual(nets["QSPI_SS"]["class"], "slow_digital")
        self.assertEqual(nets["XIN"]["class"], "clock_crystal")
        self.assertEqual(nets["XOUT"]["class"], "clock_crystal")                 # behind the damping resistor
        self.assertEqual(nets["+3V3"]["class"], "power_rail")
        self.assertEqual(nets["+1V1"]["voltage_v"], 1.1)
        self.assertEqual(nets["SWCLK"]["class"], "slow_digital")
        self.assertEqual(result["main_controller"], "U1")


class OverridesAndFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = TMP / f"test_classify_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_overrides_win(self):
        entry = ROOT / "boards" / "public_devobordo" / "devboard.kicad_pcb"
        result = classify.classify_nets(Project.open(entry), overrides={"classes": {"SWCLK": "high_speed", "NOPE": "analog"}})
        self.assertEqual(result["nets"]["SWCLK"]["class"], "high_speed")
        self.assertIn("user override", result["nets"]["SWCLK"]["reason"])
        self.assertIn("slow_digital", result["nets"]["SWCLK"]["reason"])                # what pcbx itself had
        self.assertTrue(any("NOPE" in text for text in result["findings"]))
        with self.assertRaises(classify.ClassifyError):
            classify.classify_nets(Project.open(entry), overrides={"SWCLK": "very_fast"})
        folder = self.tmp / "proj"
        shutil.copytree(entry.parent, folder)
        (folder / "devboard.pcbx.yaml").write_text("classes:\n  GPIO5: analog\nvoltages:\n  VBUS: 5.0\n", encoding="utf-8")
        beside = classify.classify_nets(Project.open(folder / "devboard.kicad_pcb"))
        self.assertEqual(beside["nets"]["GPIO5"]["class"], "analog")
        self.assertTrue(beside["user_file"].endswith("devboard.pcbx.yaml"))
        self.assertEqual(beside["nets"]["VBUS"]["voltage_v"], 5.0)

    def test_files_for_the_judge_and_for_people(self):
        result = classes_of("esc_rev1")
        written = classify.write_outputs(result, self.tmp)
        text = written["json"].read_text(encoding="utf-8")
        self.assertTrue(text.startswith('{\n "schema": 1,'))
        self.assertEqual(json.loads(text)["nets"].keys(), result["nets"].keys())
        report = written["md"].read_text(encoding="utf-8")
        rows = [line for line in report.splitlines() if line.startswith("| `")]
        self.assertEqual(len(rows), len(result["nets"]))                     # one line per net
        for name in knowledge.NET_CLASSES:
            if any(r["class"] == name for r in result["nets"].values()):
                self.assertIn(f"(`{name}`) - ", report)
        self.assertIn("Half bridge Q1 / Q2", report)
        self.assertIn("Shunt R22: amplifier U1", report)


if __name__ == "__main__":
    unittest.main()
