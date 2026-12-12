"""pcbx.ui.api_area: the areas of F1 in the page - the tick lists, an area from a typed box, place + prove as a run
the page follows, its verdict with the failing nets, Stop; and what is refused, in plain words (order no. 49, A-805)."""
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from pcbx.ui import api_area
from pcbx.tests.test_ui_facts import FIXTURES, KICAD


class Refusals(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_area_"))
        self.board = self.folder / "b.kicad_pcb"
        self.board.write_text("(kicad_pcb)", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_what_is_refused_before_the_engine_is_asked(self):
        for body in ({"do": "define", "id": "bad id", "box": [0, 0, 1, 1], "blocks": ["x"]},
                     {"do": "define", "id": "a", "blocks": ["x"]},
                     {"do": "define", "id": "a", "box": [0, 0, 0, 5], "blocks": ["x"]},
                     {"do": "define", "id": "a", "box_text": "1 2 3", "blocks": ["x"]},
                     {"do": "define", "id": "a", "box": [0, 0, 5, 5]},
                     {"do": "what"}, {"do": "stop", "name": "..\\x"}, {"do": "again", "name": "nothing"}):
            with self.assertRaises(api_area.AreaError, msg=json.dumps(body)):
                api_area.post(self.board, body)
        with self.assertRaises(api_area.AreaError):
            api_area.get(self.board, {"what": ["everything"]})

    def test_a_run_whose_process_is_gone_is_said_lost_and_the_newest_comes_first(self):
        root = api_area.areas_root(self.board)
        for name, state, started in (("a_1", "running", time.time() - 100), ("b_2", "done", time.time() - 50)):
            (root / name).mkdir(parents=True)
            (root / name / api_area.STATE).write_text(json.dumps({
                "name": name, "area": name[0], "state": state, "stage": "placing" if state == "running" else "finished",
                "started": started, "ended": None if state == "running" else started + 20, "pid": None,
                "plan": {"place": True}, "verdict": "area b: PROVEN" if state == "done" else "", "result": ""}),
                encoding="utf-8")
        listed = api_area.get(self.board, {"what": ["runs"]})
        self.assertEqual([entry["name"] for entry in listed], ["b_2", "a_1"])
        self.assertEqual((listed[0]["state"], listed[0]["percent"], listed[0]["seconds"]), ("done", 100.0, 20.0))
        self.assertEqual((listed[1]["state"], listed[1]["result"]), ("failed", "lost"))

    def test_the_plugins_helpers_load_without_kicad(self):
        corners, why = api_area.plugin().areas.typed_box("112 47 150 88")
        self.assertEqual((corners[0], corners[2], why), ([112.0, 47.0], [150.0, 88.0], ""))


@unittest.skipUnless(KICAD, "`pcbx area` reads the project through KiCad")
class Flow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_area_flow_"))
        shutil.copytree(FIXTURES / "full", cls.folder / "full")
        cls.board = cls.folder / "full" / "test1.kicad_pcb"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def wait(self, name, seconds=300):
        ends = time.time() + seconds
        while time.time() < ends:
            run = api_area.get(self.board, {"what": ["run"], "name": [name]})
            if run["state"] in ("done", "failed", "stopped"):
                return run
            time.sleep(2)
        self.fail(f"the run {name} did not end within {seconds} s")

    def test_tick_a_block_type_a_box_place_and_prove(self):
        found = api_area.get(self.board, {"what": ["lists"]})
        json.dumps(found)
        self.assertIn("U1_unknown", [row["id"] for row in found["blocks"]])
        self.assertEqual(found["sheets"][0]["name"], "/")
        self.assertEqual(found["areas"], [])
        made = api_area.post(self.board, {"do": "define", "id": "amp", "box_text": "112 47 150 88",
                                          "blocks": ["U1_unknown"]})
        self.assertEqual(sorted(made["area"]["parts"]), ["C1", "C2", "R1", "R2", "R4", "U1"])
        self.assertTrue(made["lines"][0].startswith("area amp: 6 parts"))
        name = api_area.post(self.board, {"do": "start", "id": "amp", "time_limit": 300})["name"]
        run = self.wait(name)
        self.assertEqual((run["state"], run["result"], run["proven"]), ("done", "proven", True), run["lines"])
        self.assertTrue(run["verdict"].startswith("area amp: PROVEN"))
        self.assertEqual(run["failing"], [])
        self.assertEqual(len(run["pins"]), 6)
        self.assertTrue(Path(run["board"]).is_file())
        self.assertEqual(run["open_name"], f"areas/{name}/prove")
        self.assertFalse(any(way["live"] for way in run["ways"] if way["way"] != "report"))
        listed = api_area.get(self.board, {"what": ["lists"]})
        self.assertEqual(listed["areas"][0]["last_verdict"]["result"], "proven")
        from pcbx.ui import runs
        self.assertEqual(runs.listing(self.board), [])                   # an area run is not one of the page's runs

        stopped = api_area.post(self.board, {"do": "again", "name": name, "way": "nudge"})["name"]
        time.sleep(3)
        self.assertTrue(api_area.post(self.board, {"do": "stop", "name": stopped})["stopped"])
        run = api_area.get(self.board, {"what": ["run"], "name": [stopped]})
        self.assertEqual((run["state"], run["from_run"], run["taken"]), ("stopped", name, ["nudge"]))
        state = json.loads((api_area.areas_root(self.board) / stopped / api_area.STATE).read_text(encoding="utf-8"))
        self.assertFalse(api_area._alive(state.get("pid")))


if __name__ == "__main__":
    unittest.main()
