"""A-823 (round UI-2): /api/ext/fab "Ready for the fab?" - proven only what is true, what pcbx did not know, and the
problems with their fix: the valve missing is NOT ready (P01, P04), DRC errors and open connections are problems
(P03, P07), a part over the board edge is seen although KiCad's check does not see it (P01's C1), nets that look
like high voltage are named (P13: B+ at 0.2 mm)."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from pcbx.board import Board
from pcbx.ui import api_fab
from pcbx.tests.test_ui_facts import FIXTURES, KICAD

RUN = "all_20991231_235959"


def run_json(**more) -> dict:
    record = {"command": "all", "seconds": 120.0, "options": {"time_limit": 1200.0}, "connections_total": 11,
              "connections_open": 0, "exit_code": 0, "placement": {"placed": 10, "to_place": 10, "unplaced": []},
              "gate_detail": {"drc": {"before": {"errors": 0}, "after": {"errors": 0, "errors_by_type": {}, "unconnected": 0}}},
              "new_items": {"tracks": [], "vias": [], "zones": []}}
    record.update(more)
    return record


class Fab(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_fab_"))
        shutil.copytree(FIXTURES / "src", self.folder / "src")
        self.board = self.folder / "src" / "test1.kicad_pcb"

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def make_run(self, name: str = RUN, rules: dict = None, classes: dict = None, **more) -> Path:
        out = self.folder / "src" / "pcbx_out" / name
        out.mkdir(parents=True)
        (out / ".pcbx_run").write_text("a run folder of pcbx", encoding="utf-8")
        (out / "run.json").write_text(json.dumps(run_json(**more)), encoding="utf-8")
        (out / "log.txt").write_text("", encoding="utf-8")
        shutil.copyfile(self.board, out / "test1.kicad_pcb")
        if rules is not None:
            (out / "rules.json").write_text(json.dumps(rules), encoding="utf-8")
        if classes is not None:
            (out / "classes.json").write_text(json.dumps(classes), encoding="utf-8")
        return out

    @unittest.skipUnless(KICAD, "the schematic is read through KiCad")
    def test_the_valve_missing_is_not_ready_and_says_what_to_do(self):
        self.make_run(rules={"profile": "jlcpcb", "nets": {"GND": {"clearance_mm": 0.2}}},
                      classes={"nets": {"GND": {"voltage_v": 0.0}, "Net-(P1-PM)": {"voltage_v": None}}})
        answer = api_fab.get(self.board, {"run": [RUN]})
        json.dumps(answer)
        self.assertFalse(answer["ready"])
        self.assertEqual(answer["level"], "not_ready")
        self.assertTrue(answer["title"].startswith("Not ready to order"))
        first = answer["problems"][0]
        self.assertEqual(first["level"], "stop")
        self.assertIn("U1", first["text"])
        self.assertEqual(first["action"]["kind"], "prepare")
        self.assertEqual(first["action"]["args"], {"refs": ["U1"]})
        self.assertIn("Every connection is routed (11 of 11).", answer["proven"])
        self.assertIn("KiCad's design check: no errors.", answer["proven"])
        self.assertFalse(any(line.startswith("Every part is placed") for line in answer["proven"]))
        self.assertTrue(any("no known voltage" in line and "0.2 mm" in line for line in answer["not_checked"]))
        self.assertTrue(any("JLCPCB" in line for line in answer["not_checked"]))
        connectors = [item for item in answer["problems"] if item["level"] == "info"]
        self.assertEqual(len(connectors), 1)                        # three connectors: ONE line (rule 3)
        self.assertEqual(connectors[0]["refs"], ["P2", "P3", "P4"])

    def test_open_connections_and_kicads_errors_are_problems_in_plain_words(self):
        self.make_run(connections_open=5, connections_total=11,
                      gate_detail={"drc": {"after": {"errors": 4, "errors_by_type": {"courtyards_overlap": 4}}}})
        answer = api_fab.get(self.board, {"run": [RUN]})
        texts = [item["text"] for item in answer["problems"]]
        self.assertIn("5 of 11 connections are not routed.", texts)
        self.assertTrue(any("part outlines (courtyards) overlap x4" in text for text in texts))
        self.assertNotIn("courtyards_overlap", json.dumps(answer["problems"]))
        self.assertEqual(answer["level"], "not_ready")

    def test_a_check_makes_no_board_and_a_running_run_waits(self):
        self.make_run(name="check_20991231_235959", command="check")
        answer = api_fab.get(self.board, {"run": ["check_20991231_235959"]})
        self.assertEqual(answer["level"], "none")
        self.assertFalse(answer["ready"])
        with self.assertRaises(ValueError):
            api_fab.get(self.board, {"run": ["all_19000101_000000"]})

    def test_a_part_over_the_edge_is_seen_although_kicads_check_does_not(self):
        board = Board.load(self.board)
        board.move_footprint("R1", x=board.outline.bounds[2] - 1.0)     # its right half beside the board
        found = api_fab._edge_problems(board, [])
        self.assertEqual([(item["level"], item["refs"]) for item in found], [("stop", ["R1"])])
        self.assertIn("pads outside the board edge", found[0]["text"])
        self.assertEqual(found[0]["action"]["kind"], "show")
        self.assertEqual(api_fab._edge_problems(Board.load(self.board), []), [])

    def test_nets_that_look_like_high_voltage(self):
        out = self.make_run(rules={"nets": {"/B+": {"clearance_mm": 0.2}, "+300V": {"clearance_mm": 0.2},
                                            "+12V": {"clearance_mm": 0.2}, "LINE_OUT": {"clearance_mm": 0.2},
                                            "VBUS": {"clearance_mm": 0.2}}},
                            classes={"nets": {"/B+": {"voltage_v": None}, "+300V": {"voltage_v": None},
                                              "+12V": {"voltage_v": 12.0}, "LINE_OUT": {"voltage_v": None},
                                              "VBUS": {"voltage_v": 325.0}}})
        found = {entry["net"]: entry["by"] for entry in api_fab.high_voltage_nets(out)}
        self.assertEqual(found, {"/B+": "name", "+300V": "name", "VBUS": "voltage"})
        problems = api_fab.problems(self.board, out)
        voltage = [item for item in problems if item.get("nets")]
        self.assertEqual(len(voltage), 1)
        self.assertEqual(voltage[0]["level"], "warn")
        self.assertIn("0.2 mm", voltage[0]["text"])
        self.assertIn("enough only for low voltages", voltage[0]["text"])

    def test_the_verdict_gets_only_what_kicad_and_the_counters_do_not_say(self):
        out = self.make_run(connections_open=5)
        self.assertEqual(api_fab.problems(self.board, out), [])      # open connections: the verdict says them itself
        self.assertEqual(api_fab.problems(self.board, self.folder / "nothing"), [])


if __name__ == "__main__":
    unittest.main()
