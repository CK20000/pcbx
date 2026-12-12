"""
B-105 - the rules engine end to end: layer plan, rules.json, the net classes and custom rules written to a COPY,
rules_report.md and `python -m pcbx rules` (swarm/INTERFACES.md 3, 5.3, 5.4; ACCEPTANCE.md section 8 'Rules').

  * every width of a net with a current recomputes with the frozen hand calculation (bench/reference_calc.py)
    from the inputs rules.json holds, within 5 %; via counts exactly;
  * nothing pcbx writes is looser than the project: least width, preferred width and clearance of every net are
    read back from the copy and compared with the input (pcbx.rules.in_force);
  * a rule of pcbx stands after the project's rules, but before one that asks for more - that one keeps its
    precedence; writing twice gives the same files; only a copy is ever written;
  * net classes are copies of the project's `Default`, after the project's own classes;
  * the layer plan of the H743 is the owner's, In4.Cu is closed for fast nets;
  * a layer counts as a plane beside a conductor only when KiCad fills it (esc_rev1: none, MotorMonster: In2);
  * the command writes the files of INTERFACES 5.3, KiCad's DRC runs on the copy, every additional violation of
    the human board is a row with net, place, measured value and rule; the input is byte-identical afterwards.

Needs KiCad (pcbx.kicad.find). The tests marked slow run the command on every registry board.
"""
import hashlib
import importlib.util
import io
import json
import os
import shutil
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import yaml

from pcbx import classify, cli, layerplan, rules as rules_module
from pcbx.designrules import Rules
from pcbx.kfile import DruFile, ProjectFile
from pcbx.project import Project
from pcbx.rules import currents as currents_module, emit as emit_module, planes, spacing

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_rules_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
REGISTRY = {entry["name"]: entry for entry in json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))}
FILES = ("netlist.json", "classes.json", "classify_report.md", "currents.yaml", "rules.json", "rules_report.md",
         "layer_plan.json", "run.json", "report.md")

_spec = importlib.util.spec_from_file_location("reference_calc", ROOT / "bench" / "reference_calc.py")
reference = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reference)

_derived = {}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def sha_of_folder(folder: Path) -> dict:
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def derived(name: str, bench_input: bool = False) -> dict:
    """Classes, currents, plan and rules of a registry board, derived once on a copy and written into that copy."""
    key = (name, bench_input)
    if key not in _derived:
        source = ROOT / REGISTRY[name]["pcb"]
        if bench_input:
            source = sorted((ROOT / "bench" / "boards" / name / "route").glob("*.kicad_pcb"))[0]
        project = Project.open(source).copy_to(TMP / f"{name}{'_input' if bench_input else ''}" / "work")
        classes = classify.classify_nets(project)
        currents = currents_module.estimate(project, classes)
        plan = layerplan.plan(project, classes)
        rules = rules_module.derive(project, classes, currents, plan=plan)
        written = rules_module.emit(project, rules)
        _derived[key] = {"project": project, "classes": classes, "currents": currents, "plan": plan, "rules": rules,
                         "written": written, "source": source}
    return _derived[key]


def run_command(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main([str(a) for a in argv])
        except SystemExit as leave:
            code = leave.code
    return code, out.getvalue(), err.getvalue()


# ------------------------------------------------------------------------------------------- writing into a copy
PROJECT_RULES = """(version 1)
# the designer's own rules
(rule "signals" (constraint track_width (min 0.1mm) (opt 0.15mm)))
(rule "power" (condition "A.NetName == '/VIN' || A.NetName == '/5V'") (constraint track_width (min 0.8mm) (opt 0.8mm)))
(rule "copper" (constraint clearance (min 0.2mm)))
# 3 mm between mains and ground
(rule "mains to ground" (condition "A.NetName == '/MAINS' && B.NetName == 'GND'") (constraint clearance (min 3mm)))
"""
WANTED_RULES = [
    {"name": "pcbx width /VIN", "condition": "A.NetName == '/VIN'", "constraints": [["track_width", {"min": "1.2mm", "opt": "1.2mm"}]]},
    {"name": "pcbx width /3V3", "condition": "A.NetName == '/3V3'", "constraints": [["track_width", {"min": "0.3mm", "opt": "0.3mm"}]]},
    {"name": "pcbx clearance /MAINS", "condition": "A.NetName == '/MAINS'", "constraints": [["clearance", {"min": "0.6mm"}]]},
]


class WritingIntoACopy(unittest.TestCase):
    def setUp(self):
        self.folder = TMP / f"emit_{uuid.uuid4().hex[:8]}"
        self.folder.mkdir(parents=True)
        (self.folder / "x.kicad_pcb").write_text('(kicad_pcb (version 20241229) (generator "test"))\n', encoding="utf-8")

    def project(self, with_rules: bool = True, project_file: Path = None) -> Project:
        if with_rules:                     # text mode: CR LF on Windows, as KiCad writes there
            (self.folder / "x.kicad_dru").write_text(PROJECT_RULES, encoding="utf-8")
        if project_file is not None:
            shutil.copyfile(project_file, self.folder / "x.kicad_pro")
        return Project.open(self.folder / "x.kicad_pcb")

    def test_a_project_rule_that_asks_for_more_keeps_its_precedence(self):
        project = self.project()
        before = Rules(None, project.pro, project.dru)
        written = emit_module.emit(project, {"netclasses": [], "custom_rules": WANTED_RULES})
        self.assertEqual(written["inserted"], {"pcbx width /3V3": "power", "pcbx clearance /MAINS": "mains to ground"})
        text = written["dru"].read_text(encoding="utf-8")
        names = [rule.name for rule in DruFile.load(written["dru"]).rules]
        self.assertEqual(names, ["signals", "pcbx width /3V3", "power", "copper", "pcbx clearance /MAINS", "mains to ground",
                                 "pcbx width /VIN"])
        for line in PROJECT_RULES.splitlines():                      # every line of the project is still there, untouched
            self.assertIn(line, text)
        after = Rules(None, None, DruFile.load(written["dru"]))
        self.assertAlmostEqual(after.for_net("/VIN").track_width_min, 1.2)
        self.assertAlmostEqual(after.for_net("/VIN").track_width, 1.2)
        self.assertAlmostEqual(after.for_net("/3V3").track_width_min, 0.3)
        self.assertAlmostEqual(after.for_net("/5V").track_width_min, 0.8)                 # the project's own, unchanged
        self.assertAlmostEqual(after.for_net("/other").track_width_min, 0.1)
        self.assertAlmostEqual(after.for_net("/MAINS").clearance, 0.6)
        self.assertAlmostEqual(after.clearance("/MAINS", "/3V3"), 0.6)
        self.assertAlmostEqual(after.clearance("/MAINS", "GND"), 3.0)                     # not loosened to 0.6
        self.assertAlmostEqual(after.clearance("/3V3", "GND"), 0.2)
        for net in ("/VIN", "/5V", "/3V3", "/MAINS", "GND", "/other"):
            self.assertGreaterEqual(after.for_net(net).track_width_min, before.for_net(net).track_width_min - 1e-9, net)
            self.assertGreaterEqual(after.for_net(net).clearance, before.for_net(net).clearance - 1e-9, net)

    def test_writing_twice_gives_the_same_file_and_a_new_value_replaces_the_old_rule(self):
        project = self.project()
        first = emit_module.emit(project, {"netclasses": [], "custom_rules": WANTED_RULES})["dru"].read_bytes()
        second = emit_module.emit(Project.open(project.pcb_path), {"netclasses": [], "custom_rules": WANTED_RULES})["dru"].read_bytes()
        self.assertEqual(first, second)
        changed = [dict(WANTED_RULES[0], constraints=[["track_width", {"min": "1.5mm", "opt": "1.5mm"}]])] + WANTED_RULES[1:]
        path = emit_module.emit(Project.open(project.pcb_path), {"netclasses": [], "custom_rules": changed})["dru"]
        names = [rule.name for rule in DruFile.load(path).rules]
        self.assertEqual(names.count("pcbx width /VIN"), 1)
        self.assertAlmostEqual(Rules(None, None, DruFile.load(path)).for_net("/VIN").track_width_min, 1.5)

    def test_only_a_copy_is_written(self):
        source = Project.open(ROOT / REGISTRY["pw_test1"]["pcb"])
        before = sha_of_folder(source.dir)
        with self.assertRaises(emit_module.EmitError):
            emit_module.emit(source, {"netclasses": [], "custom_rules": WANTED_RULES})
        with self.assertRaises(emit_module.EmitError):
            rules_module.emit(source, {"netclasses": [], "custom_rules": WANTED_RULES})       # the call of INTERFACES 3
        self.assertEqual(sha_of_folder(source.dir), before)
        self.assertTrue(emit_module._is_copy(self.folder))
        self.assertFalse(emit_module._is_copy(ROOT / "bench" / "boards" / "pw_test1" / "route"))

    def test_net_classes_are_copies_of_default_after_the_projects_classes(self):
        project = self.project(with_rules=False, project_file=ROOT / "boards" / "video_4layer" / "video.kicad_pro")
        original = json.loads((self.folder / "x.kicad_pro").read_text(encoding="utf-8"))
        wanted = [{"name": "pcbx_power_3A0", "track_width": 0.95, "clearance": 0.25, "via_diameter": 0.889, "via_drill": 0.4,
                   "nets": ["/VIN", "/VOUT"]},
                  {"name": "pcbx_pair_usb_f", "track_width": 0.2, "clearance": 0.2, "via_diameter": 0.889, "via_drill": 0.4,
                   "diff_pair_width": 0.14, "diff_pair_gap": 0.1, "nets": ["/DP", "/DM"]}]
        written = emit_module.emit(project, {"netclasses": wanted, "custom_rules": []})
        self.assertIsNone(written["dru"])                                          # no rule, no rules file
        data = json.loads(written["pro"].read_text(encoding="utf-8"))
        classes = data["net_settings"]["classes"]
        self.assertEqual([entry["name"] for entry in classes], ["Default", "pwr", "pcbx_power_3A0", "pcbx_pair_usb_f"])
        default = classes[0]
        self.assertEqual(classes[:2], original["net_settings"]["classes"])         # the project's classes are untouched
        for entry in classes[2:]:
            self.assertEqual(list(entry), list(default))                           # same keys, same order
            self.assertEqual(entry["pcb_color"], default["pcb_color"])
        self.assertEqual([entry["priority"] for entry in classes], [2147483647, 0, 1, 2])
        self.assertEqual((classes[2]["track_width"], classes[2]["clearance"]), (0.95, 0.25))
        self.assertEqual((classes[3]["diff_pair_width"], classes[3]["diff_pair_gap"]), (0.14, 0.1))
        patterns = data["net_settings"]["netclass_patterns"]
        self.assertEqual(patterns[:3], original["net_settings"]["netclass_patterns"])
        self.assertEqual(patterns[3:], [{"netclass": "pcbx_power_3A0", "pattern": "/VIN"}, {"netclass": "pcbx_power_3A0", "pattern": "/VOUT"},
                                        {"netclass": "pcbx_pair_usb_f", "pattern": "/DP"}, {"netclass": "pcbx_pair_usb_f", "pattern": "/DM"}])
        data.pop("net_settings")
        original.pop("net_settings")
        self.assertEqual(data, original)                                           # nothing else of the project file changed
        after = Rules(None, ProjectFile.load(written["pro"]), None)
        self.assertEqual(after.net_class("/VIN"), "pcbx_power_3A0")
        self.assertEqual(after.net_class("+12V"), "pwr")
        self.assertAlmostEqual(after.for_net("/DP").diff_pair_gap, 0.1)
        again = emit_module.emit(Project.open(project.pcb_path), {"netclasses": wanted, "custom_rules": []})
        self.assertEqual(json.loads(again["pro"].read_text(encoding="utf-8"))["net_settings"]["classes"], classes)

    def test_a_board_without_a_project_file_gets_one_only_when_a_class_needs_it(self):
        project = self.project(with_rules=False)
        written = emit_module.emit(project, {"netclasses": [], "custom_rules": []})
        self.assertEqual((written["pro"], written["dru"]), (None, None))
        self.assertEqual(sorted(path.name for path in self.folder.iterdir()), ["x.kicad_pcb"])
        wanted = [{"name": "pcbx_power_1A0", "track_width": 0.3, "clearance": 0.2, "via_diameter": 0.6, "via_drill": 0.3, "nets": ["VCC"]}]
        written = emit_module.emit(project, {"netclasses": wanted, "custom_rules": WANTED_RULES[:1]})
        loaded = ProjectFile.load(written["pro"])
        self.assertEqual([entry["name"] for entry in loaded.net_classes], ["Default", "pcbx_power_1A0"])
        self.assertEqual(loaded.net_classes[0]["clearance"], 0.2)                  # KiCad's own default class
        self.assertEqual([rule.name for rule in DruFile.load(written["dru"]).rules], ["pcbx width /VIN"])
        self.assertTrue(written["dru"].read_text(encoding="utf-8").startswith("(version 1)"))


# ------------------------------------------------------------------------------------------- derived values
class DerivedValues(unittest.TestCase):
    BOARDS = ("h743_fc", "public_motormonster", "pw_test1")

    def test_widths_and_via_counts_recompute_with_the_frozen_hand_calculation(self):
        checked = 0
        for name in self.BOARDS:
            rules = derived(name)["rules"]
            for net, entry in rules["nets"].items():
                if not entry["amps"]:
                    self.assertEqual(entry["width_inputs"], {}, net)
                    continue
                for layer, item in entry["width_inputs"].items():
                    hand = reference.ipc2152_width_mm(item["current_a"], item["dt_k"], item["t_cu_um"], item["board_mm"],
                                                      item["plane_area_in2"], item["plane_dist_mm"], item["mode"])
                    self.assertLessEqual(abs(item["ipc_width_mm"] - hand["width_mm"]), 0.05 * hand["width_mm"] + 1e-4, f"{name} {net} {layer}")
                    self.assertGreaterEqual(entry["width_min_mm"][layer], hand["width_mm"] - 1e-9, f"{name} {net} {layer}")
                    self.assertLess(entry["width_min_mm"][layer], max(hand["width_mm"], item["project_min_mm"]) + 0.01 + 1e-9, f"{name} {net} {layer}")
                    self.assertGreaterEqual(entry["width_mm"][layer], entry["width_min_mm"][layer], f"{name} {net} {layer}")
                    # the stub: the width for the smallest pad current of the net, never below the project's minimum (N-011)
                    least_pad = min(entry["pad_amps"].values(), default=entry["amps"])
                    self.assertLessEqual(entry["stub_width_mm"][layer], entry["width_min_mm"][layer], f"{name} {net} {layer}")
                    self.assertGreaterEqual(entry["stub_width_mm"][layer], item["project_min_mm"], f"{name} {net} {layer}")
                    if least_pad == 0:
                        self.assertEqual(entry["stub_width_mm"][layer], item["project_min_mm"], f"{name} {net} {layer}")
                    else:
                        small = reference.ipc2152_width_mm(least_pad, item["dt_k"], item["t_cu_um"], item["board_mm"],
                                                           item["plane_area_in2"], item["plane_dist_mm"], item["mode"])["width_mm"]
                        self.assertGreaterEqual(entry["stub_width_mm"][layer], min(small, entry["width_min_mm"][layer]) - 1e-9, f"{name} {net} {layer}")
                        self.assertAlmostEqual(rules_module.width_for(rules, net, layer, least_pad), entry["stub_width_mm"][layer], places=6)
                    self.assertEqual(rules_module.width_for(rules, net, layer), entry["width_min_mm"][layer])
                    self.assertEqual(rules_module.width_for(rules, net, layer, 0.0), item["project_min_mm"])
                    checked += 1
                via = entry["via"]
                self.assertEqual(via["count"], reference.via_count(entry["amps"], via["drill"], 18.0, rules["dt_k"]), f"{name} {net}")
                self.assertAlmostEqual(via["amps_per_via"], reference.via_current_a(via["drill"], 18.0, rules["dt_k"]), places=3)
        self.assertGreater(checked, 150)

    def test_k101_a_width_below_a_micrometre_is_printed_with_four_significant_digits(self):
        """K-101 (CHECKER-V, 2026-12-02): for a current of 25 mA and less IPC-2152 gives a width below 0.001 mm;
        printed with four decimals (0.00038 mm as 0.0004 mm) it was 5.7 to 27.2 % off the hand calculation, and
        ACCEPTANCE 8 'Rules' 2 allows 5 %. Below 0.001 mm the width is printed with four significant digits; every
        width of 0.001 mm or more keeps the four decimals it had (the same bytes in rules.json)."""
        printed = rules_module._printed
        self.assertEqual(printed(0.00038123), 0.0003812)
        self.assertEqual(printed(0.0009996), 0.0009996)
        self.assertEqual(printed(0.000012345678), 0.00001235)
        for width in (0.001, 0.00104, 0.0149, 0.93041, 2.3456789, 12.0):       # as before: round(width, 4)
            self.assertEqual(printed(width), round(width, 4), width)
        self.assertEqual(json.dumps(printed(0.93041)), "0.9304")
        self.assertEqual(printed(0.0), 0.0)
        # a board with such currents: every printed width within 5 % of the hand calculation - no absolute allowance
        rules = derived("public_motormonster")["rules"]
        small = 0
        for net, entry in rules["nets"].items():
            for layer, item in entry["width_inputs"].items():
                hand = reference.ipc2152_width_mm(item["current_a"], item["dt_k"], item["t_cu_um"], item["board_mm"],
                                                  item["plane_area_in2"], item["plane_dist_mm"], item["mode"])["width_mm"]
                self.assertLessEqual(abs(item["ipc_width_mm"] - hand), 0.05 * hand + 1e-12, f"{net} {layer}")
                small += hand < 0.001
        self.assertGreaterEqual(small, 4)                                         # K-101 counted four on this board

    def test_h743_numbers(self):
        rules = derived("h743_fc")["rules"]
        self.assertEqual(rules["planes"], ["In1.Cu", "In6.Cu"])
        vbat = rules["nets"]["/VBAT_PAD"]
        self.assertEqual((vbat["class"], vbat["amps"]), ("power_rail", 3.0))
        front = vbat["width_inputs"]["F.Cu"]
        self.assertEqual((front["t_cu_um"], front["plane_layer"], front["plane_dist_mm"], front["mode"], front["dt_k"]),
                         (35.0, "In1.Cu", 0.1164, "revised", 10.0))                 # N-010: the nearest ground plane of the stack
        self.assertEqual(front["plane_area_in2"], rules["plane_area_in2"]["In1.Cu"])
        self.assertLess(front["plane_area_in2"], 0.8 * rules["board_area_in2"] + 1e-9)    # 80 % of the fillable area: grommets excluded
        self.assertEqual(vbat["width_inputs"]["In1.Cu"]["plane_layer"], "In6.Cu")   # a segment ON a plane takes the other plane
        self.assertEqual(vbat["width_inputs"]["In4.Cu"]["plane_layer"], "In6.Cu")
        self.assertAlmostEqual(front["ipc_width_mm"], 0.9301, places=3)           # ACCEPTANCE W5 has 0.9492 at 0.2 mm to the plane
        self.assertEqual(vbat["width_min_mm"]["F.Cu"], 0.94)
        self.assertEqual(vbat["stub_width_mm"]["F.Cu"], 0.8)                      # test points and pull resistors: the project's 0.8 mm
        ground = rules["nets"]["/GND"]
        self.assertEqual((ground["width_min_mm"]["F.Cu"], ground["stub_width_mm"]["F.Cu"]), (0.94, 0.1))
        self.assertEqual((ground["pad_amps"]["C101.2"], ground["pad_amps"]["U101.10"]), (0.0, 0.15))
        self.assertEqual(rules_module.pad_amps(rules, "/GND", "C101.2"), 0.0)
        self.assertEqual(rules_module.pad_amps(rules, "/GND", "J401.A1"), 3.0)    # not listed: the net's current
        self.assertIsNone(rules_module.pad_amps(rules, "/USB_DP", "J401.A6"))
        self.assertEqual(rules_module.width_for(rules, "/GND", "F.Cu", 0.15), 0.1)   # the MCU's branch: 0.15 A needs less than 0.1 mm
        self.assertEqual(rules_module.width_for(rules, "/GND", "F.Cu", 3.0), 0.94)
        self.assertEqual(rules_module.width_for(rules, "/GND", "F.Cu", 9.0), 0.94)   # never more than the net's current
        names = [rule["name"] for rule in rules["custom_rules"]]
        self.assertFalse([name for name in names if name.startswith("pcbx width /GND") or name.startswith("pcbx width /VBAT_PAD")])
        self.assertTrue(any(name.startswith("pcbx width /USB_C/VBUS_RAW") for name in names))   # every pad carries its 0.5 A
        trunk = {group["name"]: group for group in rules["netclasses"]}
        self.assertEqual((trunk["pcbx_gnd_3A0"]["track_width"], trunk["pcbx_gnd_3A0"]["nets"]), (0.94, ["/GND"]))
        self.assertEqual(trunk["pcbx_power_3A0"]["nets"], ["/5V_BEC", "/VBAT_PAD"])
        listed = [text for text in rules["findings"] if text.startswith("board as designed: track of /5V_BEC 0.8 mm < 0.94 mm")]
        self.assertEqual(len(listed), 2)                                          # F.Cu and B.Cu: the owner's 0.8 mm stays a finding
        self.assertTrue(any(text.startswith("board as designed: track of /VBAT_PAD 0.8 mm < 0.94 mm") for text in rules["findings"]))
        self.assertGreater(vbat["width_min_mm"]["In3.Cu"], 2.0)                   # 15.2 um copper inside
        self.assertEqual((vbat["via"]["count"], vbat["via"]["diameter"], vbat["via"]["drill"]), (3, 0.4, 0.2))   # ACCEPTANCE V1; HR-MFG-01
        self.assertEqual(rules["nets"]["/5V_SYS"]["width_min_mm"]["F.Cu"], 0.4)   # 0.8 A needs 0.1 mm; the project's rule asks 0.4
        usb = next(pair for pair in rules["pairs"] if pair["p"] == "/USB_DP")
        self.assertEqual((usb["width_mm"], usb["gap_mm"], usb["solved"]), (0.3, 0.18, False))     # the project's geometry is kept
        self.assertAlmostEqual(usb["z_diff_ohm"], reference.microstrip_zdiff(0.3, 0.18, usb["h_mm"], usb["t_mm"], usb["er"]), delta=0.02 * 61)
        can = next(pair for pair in rules["pairs"] if pair["p"] == "/IO/CANH")
        self.assertTrue(can["solved"])
        self.assertAlmostEqual(reference.microstrip_zdiff(can["width_mm"], can["gap_mm"], can["h_mm"], can["t_mm"], can["er"]), 120.0, delta=2.4)

    def test_h743_layer_plan_is_the_owners_and_in4_is_closed_for_fast_nets(self):
        found = derived("h743_fc")
        owner = yaml.safe_load((ROOT / "knowledge" / "boards" / "H743_FC.yaml").read_text(encoding="utf-8"))["layer_plan"]
        self.assertEqual({entry["name"]: entry["role"] for entry in found["plan"]["layers"]}, owner)
        self.assertEqual(found["plan"]["source"], "knowledge/boards/H743_FC.yaml")
        self.assertEqual(found["plan"]["reference_layers"], ["In1.Cu", "In6.Cu"])
        self.assertEqual(found["plan"]["power_layer"], "In3.Cu")
        in4 = next(entry for entry in found["plan"]["layers"] if entry["name"] == "In4.Cu")
        self.assertFalse(in4["fast_ok"])
        self.assertTrue(any("In4.Cu" in note and "HR-SI-01" in note for note in found["plan"]["notes"]))
        fast, slow = 0, 0
        for net, entry in found["rules"]["nets"].items():
            if entry["class"] in ("clock_crystal", "high_speed", "diff_pair"):
                self.assertNotIn("In4.Cu", entry["layers_allowed"], net)
                fast += 1
            elif entry["class"] == "slow_digital":
                self.assertIn("In4.Cu", entry["layers_allowed"], net)
                slow += 1
            self.assertNotIn("In1.Cu", entry["layers_allowed"] if entry["class"] != "gnd" else [], net)
        self.assertGreater(fast, 20)
        self.assertGreater(slow, 50)

    def test_the_zones_of_the_stripped_h743_alone_give_the_owners_plan(self):
        """A board the owner wrote no file for: the plan comes from its zones (a holdout board is such a board)."""
        source = ROOT / "bench" / "boards" / "h743_fc" / "route" / "H743_FC.kicad_pcb"
        project = Project.open(source).copy_to(TMP / f"zones_{uuid.uuid4().hex[:8]}" / "work", stem="H743_without_notes")
        self.assertEqual(classify.user_file(project), ({}, ""))
        classes = classify.classify_nets(project)
        plan = layerplan.plan(project, classes)
        self.assertTrue(plan["source"].startswith("derived: zones of the input"), plan["source"])
        owner = yaml.safe_load((ROOT / "knowledge" / "boards" / "H743_FC.yaml").read_text(encoding="utf-8"))["layer_plan"]
        self.assertEqual({entry["name"]: entry["role"] for entry in plan["layers"]}, owner)
        self.assertEqual((plan["reference_layers"], plan["power_layer"]), (["In1.Cu", "In6.Cu"], "In3.Cu"))
        self.assertFalse(next(entry for entry in plan["layers"] if entry["name"] == "In4.Cu")["fast_ok"])
        # the planes for the IPC-2152 factor are then measured: KiCad fills In1 and In6 over more than 86 % of the board
        thermal = planes.thermal(project, classes, plan)
        self.assertEqual(thermal["layers"], ["In1.Cu", "In6.Cu"])
        for layer in thermal["layers"]:
            self.assertGreaterEqual(thermal["evidence"][layer]["ground_fill"], planes.THERMAL_PLANE_FILL)

    def test_n021_every_layer_names_its_supply_planes_and_the_other_supply_zones_are_regions(self):
        """ACCEPTANCE_NOTES N-021b, INTERFACES 5.4: `supply_planes` of a layer entry = Board.supply_planes(layer, supply
        nets) - a zone is a plane for the plan, the router, the adoption gate and the judge, or for none of them."""
        expected = {"h743_fc": {}, "video_4layer": {"In2.Cu": ["+5V"]}, "public_motormonster": {},
                    "synth_g4_6layer": {"In2.Cu": ["+3V3"]}, "royalblue54l_feather": {"In2.Cu": ["VDD"], "In4.Cu": ["VDD"]}}
        regions = {"h743_fc": ("In3.Cu", ["/10V_VTX", "/3V3_MCU", "/5V_BEC", "/5V_SYS", "/Power/10V_RAW", "/VBAT_PAD"]),
                   "public_motormonster": ("In1.Cu", ["+12V", "+3V3", "Vdrive"]), "royalblue54l_feather": ("In2.Cu", ["+BATT"])}
        for name, planes_of in expected.items():
            source = sorted((ROOT / "bench" / "boards" / name / "route").glob("*.kicad_pcb"))[0]
            project = Project.open(source)
            classes = classify.classify_nets(project)
            plan = layerplan.plan(project, classes)
            board = project.board()
            self.assertEqual(plan["supply_nets"], sorted(classes["supply_nets"]), name)
            for entry in plan["layers"]:
                self.assertEqual(entry["supply_planes"], board.supply_planes(entry["name"], plan["supply_nets"]), (name, entry["name"]))
                self.assertEqual(entry["supply_planes"], planes_of.get(entry["name"], []), (name, entry["name"]))
                if entry["supply_planes"]:
                    self.assertEqual(entry["role"], "power_regions", (name, entry["name"]))      # the role name stays
            if name in regions:
                layer, nets = regions[name]
                zones = sorted({zone.net for zone in board.copper_zones if layer in zone.layers and zone.net in plan["supply_nets"]})
                entry = next(entry for entry in plan["layers"] if entry["name"] == layer)
                self.assertEqual([net for net in zones if net not in entry["supply_planes"]], nets, name)
        # a plan made before N-021 (no classes key `supply_nets`): the nets of the two supply classes are asked about
        self.assertEqual(layerplan.supply_nets({"nets": {"A": {"class": "power_rail"}, "B": {"class": "slow_digital"},
                                                         "C": {"class": "high_current"}}}), ["A", "C"])

    def test_a_knowledge_plan_written_for_another_revision_is_not_used_and_the_owners_own_file_must_fit(self):
        """knowledge/boards/H743_FC.yaml describes the 8-layer Rev B; the checkpoints of the same name are the 6-layer
        Rev A (boards/h743_fc_checkpoints, K-401 runs the engine on them as they are). The plan is then derived from
        the board and a note says why; the other keys of the file keep applying by net name."""
        source = ROOT / "boards" / "h743_fc_checkpoints" / "pre_routing" / "H743_FC.kicad_pcb"
        project = Project.open(source)
        board = project.board()
        self.assertEqual(len(board.copper_layers), 6)
        classes = classify.classify_nets(project)
        plan = layerplan.plan(project, classes)
        self.assertTrue(plan["source"].startswith("derived:"), plan["source"])
        self.assertEqual([entry["name"] for entry in plan["layers"]], list(board.copper_layers))
        note = next(note for note in plan["notes"] if "knowledge/boards/H743_FC.yaml" in note)
        self.assertIn("In5.Cu, In6.Cu", note)
        self.assertIn("derived from the board", note)
        self.assertEqual(layerplan.owner_plan(project, list(board.copper_layers))[0], {})
        self.assertIn("knowledge/boards/H743_FC.yaml", classes["user_file"] or "")       # currents and voltages still come from it
        # the 8-layer board keeps the owner's plan
        eight = Project.open(ROOT / "bench" / "boards" / "h743_fc" / "route" / "H743_FC.kicad_pcb")
        given, where, notes = layerplan.owner_plan(eight, list(eight.board().copper_layers))
        self.assertEqual((len(given), where, notes), (8, "knowledge/boards/H743_FC.yaml", []))
        # <stem>.pcbx.yaml beside the project is the owner's file for THIS board: a layer it does not have is an error
        folder = TMP / f"owner_plan_{uuid.uuid4().hex[:6]}"
        shutil.copytree(ROOT / "bench" / "boards" / "synth_led_2layer" / "route", folder)
        copy = Project.open(folder / "synth_led_2layer.kicad_pcb")
        (folder / "synth_led_2layer.pcbx.yaml").write_text("layer_plan:\n  In9.Cu: signal\n", encoding="utf-8")
        with self.assertRaises(layerplan.LayerPlanError) as raised:
            layerplan.plan(copy, classify.classify_nets(copy))
        self.assertIn("In9.Cu", str(raised.exception))
        (folder / "synth_led_2layer.pcbx.yaml").write_text("layer_plan:\n  B.Cu: mixed\n", encoding="utf-8")
        own = layerplan.plan(copy, classify.classify_nets(copy))
        self.assertTrue(own["source"].endswith("synth_led_2layer.pcbx.yaml"), own["source"])
        self.assertEqual({entry["name"]: entry["role"] for entry in own["layers"]}, {"F.Cu": "signal", "B.Cu": "mixed"})

    def test_nothing_is_looser_than_the_project_and_the_copy_enforces_what_was_derived(self):
        for name in self.BOARDS:
            found = derived(name)
            rules, project = found["rules"], found["project"]
            self.assertEqual(rules_module.in_force(project, rules), [], name)
            before = Project.open(found["source"]).rules()
            after = Project.open(project.pcb_path).rules()
            ruled = {rule["condition"].split("'")[1] for rule in rules["custom_rules"] if rule["name"].startswith("pcbx width ")}
            raised = {net: [layer for layer in entry["width_mm"]                   # where the current asks for more than
                            if entry["stub_width_mm"][layer] > entry["width_inputs"][layer]["project_min_mm"] + 1e-9]   # project and profile
                      for net, entry in rules["nets"].items() if entry["amps"]}
            self.assertEqual(ruled, {net for net, layers in raised.items() if layers}, name)
            for net, entry in rules["nets"].items():
                self.assertGreaterEqual(entry["clearance_mm"], before.for_net(net).clearance - 1e-9, f"{name} {net}")
                for layer in entry["width_mm"]:
                    old, new = before.for_net(net, layer), after.for_net(net, layer)
                    self.assertGreaterEqual(entry["stub_width_mm"][layer], old.track_width_min - 1e-9, f"{name} {net} {layer}")
                    self.assertGreaterEqual(new.track_width_min, old.track_width_min - 1e-9, f"{name} {net} {layer}")
                    self.assertGreaterEqual(new.track_width, old.track_width - 1e-9, f"{name} {net} {layer}")
                    if layer in raised.get(net, []):  # KiCad's DRC on the copy enforces the stub width; the trunk is what KiCad lays
                        self.assertAlmostEqual(new.track_width_min, entry["stub_width_mm"][layer], places=6, msg=f"{name} {net} {layer}")
                        self.assertAlmostEqual(new.track_width, entry["width_mm"][layer], places=6, msg=f"{name} {net} {layer}")
                    elif net not in {member for group in rules["netclasses"] for member in group["nets"]}:
                        self.assertEqual((new.track_width_min, new.track_width), (old.track_width_min, old.track_width), f"{name} {net} {layer}")
                    else:                            # a class of pcbx: the least width is the project's, the laid width the trunk's
                        self.assertEqual(new.track_width_min, old.track_width_min, f"{name} {net} {layer}")
            for group in rules["netclasses"]:
                for net in group["nets"]:
                    self.assertEqual(before.net_classes(net), ["Default"], f"{name} {net}")      # no second class on a net
                    self.assertEqual(after.net_class(net), group["name"], f"{name} {net}")
        h743 = derived("h743_fc")
        self.assertEqual(h743["written"]["dru"].name, "H743_FC.kicad_dru")
        text = h743["written"]["dru"].read_text(encoding="utf-8")
        original = (ROOT / "boards" / "h743_fc" / "H743_FC.kicad_dru").read_text(encoding="utf-8")
        for line in original.splitlines():
            self.assertIn(line, text)

    def test_a_layer_is_a_plane_beside_a_conductor_only_when_kicad_fills_it(self):
        monster = derived("public_motormonster")["rules"]
        self.assertEqual(monster["planes"], ["In2.Cu"])
        self.assertGreaterEqual(monster["plane_evidence"]["In2.Cu"]["ground_fill"], planes.THERMAL_PLANE_FILL)
        drive = monster["nets"]["Vdrive"]["width_inputs"]
        self.assertEqual(drive["B.Cu"]["plane_dist_mm"], round(derived("public_motormonster")["project"].board().stackup.distance("B.Cu", "In2.Cu"), 4))
        self.assertGreater(drive["F.Cu"]["plane_dist_mm"], drive["B.Cu"]["plane_dist_mm"])
        self.assertEqual(derived("pw_test1")["rules"]["planes"], [])                 # two layers, no plane: no factor
        for item in derived("pw_test1")["rules"]["nets"].values():
            for inputs in item["width_inputs"].values():
                self.assertIsNone(inputs["plane_dist_mm"])
                self.assertIsNone(inputs["plane_area_in2"])

    @unittest.skipIf(QUICK, "slow: KiCad fills the ESC twice")
    def test_a_ground_pour_cut_up_by_supply_regions_is_no_plane(self):
        found = derived("esc_rev1", bench_input=True)
        roles = {entry["name"]: entry["role"] for entry in found["plan"]["layers"]}
        self.assertEqual((roles["In1.Cu"], roles["In4.Cu"]), ("gnd_plane", "gnd_plane"))     # the designer's intent
        self.assertEqual(found["rules"]["planes"], [])                                       # 83 % before routing: no factor
        for layer in ("In1.Cu", "In4.Cu"):
            evidence = found["rules"]["plane_evidence"][layer]
            self.assertFalse(evidence["accepted"])
            self.assertGreater(evidence["ground_fill"], 0.5)                                 # islands kept: not 0 on a board without vias
            self.assertLess(evidence["ground_fill"], planes.THERMAL_PLANE_FILL)

    def test_a_known_voltage_raises_the_clearance_of_its_net_only(self):
        found = derived("pw_test1")
        project = Project.open(found["source"]).copy_to(TMP / f"volts_{uuid.uuid4().hex[:8]}" / "work")
        classes = json.loads(json.dumps(found["classes"]))
        net = next(name for name, record in classes["nets"].items() if record["pads"] >= 2 and record["class"] != "gnd")
        other = next(name for name, record in classes["nets"].items() if record["pads"] >= 2 and name != net)
        classes["nets"][net]["voltage_v"] = 230.0
        rules = rules_module.derive(project, classes, found["currents"])
        need = max(spacing.spacing_mm(230.0, "outer_masked"), spacing.spacing_mm(230.0, "inner"))
        self.assertEqual(need, max(reference.spacing_mm(230.0, "outer_masked"), reference.spacing_mm(230.0, "inner")))
        self.assertEqual(rules["nets"][net]["clearance_mm"], need)
        self.assertIn("230 V", rules["nets"][net]["clearance_reason"])
        self.assertLess(rules["nets"][other]["clearance_mm"], need)
        self.assertIn(f"pcbx clearance {net}", [rule["name"] for rule in rules["custom_rules"]])
        rules_module.emit(project, rules)
        self.assertEqual(rules_module.in_force(project, rules), [])
        after = Project.open(project.pcb_path).rules()
        self.assertAlmostEqual(after.clearance(net, other), need)
        self.assertAlmostEqual(after.for_net(other).clearance, rules["nets"][other]["clearance_mm"])


# ------------------------------------------------------------------------------- what the engine promises its judge
def plan_of(*layers, source: str = "derived: zones of the input") -> dict:
    return {"layers": [{"name": name, "role": role, "reference": reference} for name, role, reference in layers],
            "source": source}


EIGHT_LAYERS = (("F.Cu", "signal", "In1.Cu"), ("In1.Cu", "gnd_plane", None), ("In2.Cu", "power_regions", None),
                ("In3.Cu", "signal_no_fast", None), ("In4.Cu", "power_regions", None), ("In5.Cu", "signal", "In6.Cu"),
                ("In6.Cu", "gnd_plane", None), ("B.Cu", "signal", "In6.Cu"))            # royalblue54l_feather, h743_fc
SIGNAL_OVER_POUR = (("F.Cu", "signal", "B.Cu"), ("B.Cu", "mixed", "F.Cu"))              # public_rp2040_minimal
TWO_POURS = (("F.Cu", "mixed", "B.Cu"), ("B.Cu", "mixed", "F.Cu"))                      # automation, public_devobordo


class WhatTheEnginePromisesItsJudge(unittest.TestCase):
    """Owner's ruling D-194, task B-317: the engine's own gate call holds the result to the ground planes its layer
    plan relies on - `gnd_plane` layers and the reference of every pure `signal` layer -, as far as the engine can
    promise them: a layer that is a plane on KiCad's fill of the input, and an inner plane of a derived plan only
    with the margin the vias of a routed board cost."""

    def test_the_plan_relies_on_its_planes_and_on_the_reference_of_a_pure_signal_layer(self):
        self.assertEqual(layerplan.carrying(plan_of(*EIGHT_LAYERS)), ["In1.Cu", "In6.Cu"])
        self.assertEqual(layerplan.carrying(plan_of(*SIGNAL_OVER_POUR)), ["B.Cu"])
        self.assertEqual(layerplan.carrying(plan_of(*TWO_POURS)), [])            # two pours that name each other: no promise
        six = plan_of(("F.Cu", "signal", "In1.Cu"), ("In1.Cu", "gnd_plane", None), ("In2.Cu", "power_regions", None),
                      ("In3.Cu", "signal_no_fast", None), ("In4.Cu", "signal", "B.Cu"), ("B.Cu", "signal_no_fast", None))
        self.assertEqual(layerplan.carrying(six), ["In1.Cu", "B.Cu"])            # synth_g4_6layer: an outer pour under In4.Cu
        closed = plan_of(("F.Cu", "signal_no_fast", "B.Cu"), ("B.Cu", "mixed", "F.Cu"))
        self.assertEqual(layerplan.carrying(closed), [])                         # closed for fast nets: nothing relies on it
        self.assertEqual(layerplan.carrying({}), [])
        self.assertEqual(layerplan.carrying(plan_of(("F.Cu", "signal", None), ("B.Cu", "signal", None))), [])

    def test_the_plans_of_the_benchmark_boards(self):
        """The plans as `pcbx route` derives them from a benchmark input - what CHECKER-V's variant 'signal' handed in
        on K-301 (K-221, part d) - and two boards as their designers routed them."""
        for name, bench_input, relied in (("public_rp2040_minimal", True, ["B.Cu"]), ("synth_led_2layer", True, ["B.Cu"]),
                                          ("pw_test1", False, []), ("public_motormonster", False, ["In2.Cu"])):
            with self.subTest(board=name):
                self.assertEqual(layerplan.carrying(derived(name, bench_input=bench_input)["plan"]), relied)

    def test_an_inner_plane_is_promised_only_with_the_margin_the_vias_of_a_routed_board_cost(self):
        plan = plan_of(*EIGHT_LAYERS)
        low = planes.commitment(plan, {"In1.Cu": 0.818, "In6.Cu": 0.818})            # royalblue54l_feather: 78.1 % as designed
        self.assertEqual((low["relied"], low["layers"]), (["In1.Cu", "In6.Cu"], []))
        self.assertEqual((low["minimum"], low["margin"]), (0.80, planes.THERMAL_PLANE_FILL))
        for layer in ("In1.Cu", "In6.Cu"):
            self.assertFalse(low["evidence"][layer]["promised"])
            self.assertEqual(low["evidence"][layer]["ground_fill"], 0.818)
            self.assertIn("81.8 %", low["evidence"][layer]["basis"])
            self.assertIn("not promised", low["evidence"][layer]["basis"])
        self.assertEqual(len(low["notes"]), 2)
        self.assertIn("keeps its role", low["notes"][0])
        high = planes.commitment(plan, {"In1.Cu": 0.953, "In6.Cu": 0.898})          # h743_fc: 87.2 / 82.4 % as designed
        self.assertEqual(high["layers"], ["In1.Cu", "In6.Cu"])
        self.assertEqual(high["notes"], [])
        mixed = planes.commitment(plan, {"In1.Cu": 0.86, "In6.Cu": 0.8599})
        self.assertEqual(mixed["layers"], ["In1.Cu"])                                # the margin itself is enough

    def test_the_owners_own_plane_is_promised_as_named_once_it_is_one(self):
        owner = plan_of(*EIGHT_LAYERS, source="knowledge/boards/h743_fc.yaml")
        held = planes.commitment(owner, {"In1.Cu": 0.818, "In6.Cu": 0.799})
        self.assertEqual(held["layers"], ["In1.Cu"])
        self.assertIn("owner's layer plan", held["evidence"]["In1.Cu"]["basis"])
        self.assertIn("never a plane", held["evidence"]["In6.Cu"]["basis"])

    def test_what_is_no_plane_on_the_input_was_never_one(self):
        plan = plan_of(*EIGHT_LAYERS)
        held = planes.commitment(plan, {"In1.Cu": 0.0, "In6.Cu": 0.799})            # esc_rev1 In1.Cu, foc_g431 In1.Cu
        self.assertEqual(held["layers"], [])
        self.assertIn("never a plane", held["evidence"]["In1.Cu"]["basis"])
        self.assertIn("island", held["evidence"]["In1.Cu"]["basis"])                 # no fill at all: nothing reaches the zone
        self.assertNotIn("island", held["evidence"]["In6.Cu"]["basis"])
        self.assertIn("79.9 %", held["evidence"]["In6.Cu"]["basis"])
        self.assertEqual(planes.commitment(plan, {})["layers"], [])                  # a layer nobody measured has no ground

    def test_the_pour_side_under_a_signal_layer_is_promised_as_it_is(self):
        plan = plan_of(*SIGNAL_OVER_POUR)
        held = planes.commitment(plan, {"F.Cu": 0.31, "B.Cu": 0.848})                # public_rp2040_minimal
        self.assertEqual(held["layers"], ["B.Cu"])
        self.assertEqual(held["evidence"]["B.Cu"]["role"], "mixed")
        self.assertEqual(planes.commitment(plan, {"F.Cu": 0.31, "B.Cu": 0.754})["layers"], [])      # ecc83_tube_amp
        self.assertEqual(planes.commitment(plan_of(*TWO_POURS), {"F.Cu": 0.9, "B.Cu": 0.9}),
                         {"layers": [], "relied": [], "minimum": 0.80, "margin": planes.THERMAL_PLANE_FILL,
                          "evidence": {}, "notes": []})

    def test_the_measure_is_the_judges(self):
        """`ground_shares` on a board KiCad filled gives the judge's own numbers (pcbx.checker.context.Context.coverage,
        `ground_share_of_allowed`) - the promise is measured with the ruler the result is judged with."""
        try:
            from pcbx.checker.context import Context
        except ImportError:
            self.skipTest("this build has no pcbx.checker")
        from pcbx import kicad
        from pcbx.board import Board
        for name in ("public_rp2040_minimal", "synth_led_2layer"):
            with self.subTest(board=name):
                found = derived(name, bench_input=True)
                folder = TMP / f"judges_measure_{name}"
                kicad.copy_project_context(found["source"].parent, folder, found["source"].stem, found["source"].stem, with_schematic=False)
                filled = folder / found["source"].name
                kicad.refill_zones(found["source"], filled)
                mine = planes.ground_shares(Board.load(filled), planes.ground_nets_of(found["classes"]))
                judge = Context(board_path=found["source"], filled_board=filled, classes=found["classes"]).coverage()
                self.assertEqual(sorted(mine), sorted(judge))
                for layer, entry in judge.items():
                    self.assertAlmostEqual(mine[layer], entry["ground_share_of_allowed"], places=9, msg=f"{name} {layer}")
                held = planes.commitment(found["plan"], mine)
                self.assertEqual(held["layers"], ["B.Cu"], name)                     # the judge's plane set of both boards
                self.assertGreaterEqual(mine["B.Cu"], 0.80)


# ------------------------------------------------------------------------------------------- the command
class Command(unittest.TestCase):
    def check_run(self, name: str, source: Path, out: Path) -> dict:
        before = sha_of_folder(source.parent)
        code, _stdout, stderr = run_command(["rules", source.with_suffix(".kicad_pro"), "--out", out])
        self.assertEqual(code, 0, f"{name}: {stderr[-600:]}")
        self.assertEqual(sha_of_folder(source.parent), before, f"{name}: the input changed (HR-OUT-01)")
        for file_name in FILES + (source.name,):
            self.assertTrue((out / file_name).is_file(), f"{name}: {file_name}")
        self.assertEqual((out / source.name).read_bytes(), source.read_bytes(), f"{name}: the board of the copy is the input")
        rules = json.loads((out / "rules.json").read_text(encoding="utf-8"))
        run = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual((run["command"], run["exit_code"], run["result"]), ("rules", 0, source.name), name)
        for key in ("schema", "board", "profile", "dt_k", "nets", "pairs", "netclasses", "custom_rules", "findings"):
            self.assertIn(key, rules, name)
        # KiCad loaded the copy with the classes and rules of pcbx and its DRC ran
        self.assertIsInstance(rules["drc"]["after"]["errors"], int, name)
        if rules["netclasses"]:
            classes = json.loads((out / source.with_suffix(".kicad_pro").name).read_text(encoding="utf-8"))["net_settings"]["classes"]
            self.assertTrue({group["name"] for group in rules["netclasses"]} <= {entry["name"] for entry in classes}, name)
        if rules["custom_rules"]:
            written = [rule.name for rule in DruFile.load(out / source.with_suffix(".kicad_dru").name).rules]
            self.assertTrue({rule["name"] for rule in rules["custom_rules"]} <= set(written), name)
        self.assertFalse([text for text in rules["findings"] if "LOOSENED" in text or "not in force" in text], name)
        # ACCEPTANCE 'Rules' 4: no more errors than under its own rules, or every additional one is a row of the report
        report = (out / "rules_report.md").read_text(encoding="utf-8")
        rows = [line for line in report.splitlines() if line.startswith("| track_width |") or line.startswith("| clearance |")]
        extra = rules["drc"]["after"]["errors"] - rules["drc"]["before"]["errors"]
        self.assertGreaterEqual(rules["drc"]["new"], extra, name)
        self.assertEqual(len(rows), rules["drc"]["new"], name)
        for row in rows:
            cells = [cell.strip() for cell in row.strip("|").split("|")]
            self.assertEqual(len(cells), 7, row)
            self.assertTrue(cells[1].strip("`") and cells[3].startswith("(") and "actual" in cells[4] and cells[6].startswith("`pcbx "), row)
        return rules

    def test_a_board_without_a_project_file(self):
        source = ROOT / "bench" / "boards" / "synth_g4_6layer" / "route" / "synth_g4_6layer.kicad_pcb"
        self.assertFalse(source.with_suffix(".kicad_pro").exists())
        rules = self.check_run("synth_g4_6layer", source, TMP / "cli_synth")
        self.assertTrue(rules["netclasses"])
        self.assertEqual(rules["emitted"]["pro"], "synth_g4_6layer.kicad_pro")       # written because a net class needs it
        self.assertTrue((TMP / "cli_synth" / "synth_g4_6layer.kicad_pro").is_file())
        self.assertEqual(rules["drc"]["before"], rules["drc"]["after"])              # the new project file changes nothing KiCad checks
        # a board that needs neither a class nor a rule gets neither file
        source = ROOT / "bench" / "boards" / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb"
        rules = self.check_run("synth_led_2layer", source, TMP / "cli_synth_led")
        self.assertEqual((rules["netclasses"], rules["custom_rules"]), ([], []))
        self.assertEqual((rules["emitted"]["pro"], rules["emitted"]["dru"]), (None, None))
        self.assertFalse((TMP / "cli_synth_led" / "synth_led_2layer.kicad_pro").exists())

    def test_the_human_motor_board_and_its_findings(self):
        rules = self.check_run("public_motormonster", ROOT / REGISTRY["public_motormonster"]["pcb"], TMP / "cli_monster")
        self.assertEqual(rules["planes"], ["In2.Cu"])
        report = (TMP / "cli_monster" / "rules_report.md").read_text(encoding="utf-8")
        for heading in ("## Widths and vias", "## Clearances", "## Differential pairs", "## Layer plan", "## Written for KiCad",
                        "## Findings", "## The board as it is, under these rules"):
            self.assertIn(heading, report)
        self.assertIn("A [mil2] = (117.555 dT^-0.913 + 1.15)", report)

    @unittest.skipIf(QUICK, "slow: the command on every registry board (about 8 minutes)")
    def test_every_benchmark_board(self):
        for name, entry in REGISTRY.items():
            with self.subTest(board=name):
                rules = self.check_run(name, ROOT / entry["pcb"], TMP / f"cli_all_{name}")
                if name == "h743_fc":
                    self.assertEqual(rules["drc"]["before"]["errors"], 0)
                    self.assertEqual(rules["drc"]["after"]["errors"], rules["drc"]["new"])
                    self.assertLess(rules["drc"]["new"], 30)          # stubs are legitimate: KiCad's DRC does not fail them (N-011)
                    plan = json.loads((TMP / f"cli_all_{name}" / "layer_plan.json").read_text(encoding="utf-8"))
                    self.assertEqual(plan["source"], "knowledge/boards/H743_FC.yaml")


if __name__ == "__main__":
    unittest.main()
