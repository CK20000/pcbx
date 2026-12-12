"""The page's flow end to end through its server (the owner's order no. 49, task A-808): the owner's board as it came
(every part inside the outline - 'nothing to place'), the health check that says so and offers 'Place all parts
again', POST /api/start `place` with it, the run followed through /api/runs to its end, its result as the page reads
it - every part placed, no connection open, no DRC error - and the run as one text for an AI chat (/api/ai)."""
import http.cookiejar
import json
import shutil
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

from pcbx.ui import runs, server
from pcbx.tests.test_ui_facts import FIXTURES, KICAD

RUN_LIMIT_S = 300          # what the page sends as the run's time limit (its shortest choice)
WAIT_S = 420               # the test gives the run this long before it fails (it takes about 20 s on the owner's board)


@unittest.skipUnless(KICAD, "a run of pcbx needs KiCad")
class PageFlow(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_flow_"))
        shutil.copytree(FIXTURES / "src", self.folder / "src")
        self.board = self.folder / "src" / "test1.kicad_pcb"
        self.name = ""
        ready = threading.Event()
        found = {}

        def on_ready(url, state):
            found["url"] = url
            ready.set()

        threading.Thread(target=server.serve, args=(self.board,), kwargs={"ready": on_ready}, daemon=True).start()
        self.assertTrue(ready.wait(20), "the page's server did not start")
        self.url = found["url"]
        self.base = self.url.split("/?")[0]
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.opener.open(self.url, timeout=20).read()                    # the page: it sets the token's cookie

    def tearDown(self):
        if self.name:
            try:
                runs.stop(self.board, self.name)                          # never leave a run behind
            except Exception:
                pass
        shutil.rmtree(self.folder, ignore_errors=True)

    def get(self, path, timeout=60):
        return self.opener.open(self.base + path, timeout=timeout).read()

    def post(self, path, body):
        request = urllib.request.Request(self.base + path, data=json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json"}, method="POST")
        return json.loads(self.opener.open(request, timeout=120).read())

    def test_nothing_to_place_place_all_parts_again_and_the_result(self):
        facts = json.loads(self.get("/api/facts"))
        place = next(item for item in facts["items"] if item["id"] == "place")
        self.assertEqual((place["level"], place["action"]), ("warn", "place_again"))
        offer = facts["suggest"]["place_again"]
        self.assertEqual((offer["offer"], offer["default"]), (True, "all"))

        started = json.loads(self.get("/api/estimate?command=place"))
        # round UI-2 (A-822): the estimate preselects the limit real runs of this size finished in (20 minutes for the
        # tube preamp: 5 minutes cut 6 of 12 review runs); the run here stays at 300 s to keep the test quick
        self.assertIn(started["time_limit_s"], [entry["seconds"] for entry in started["limits"]])
        self.assertGreaterEqual(started["time_limit_s"] or 0, RUN_LIMIT_S)
        self.assertIn("the run ends as soon as it is done", started["why"])

        self.name = self.post("/api/start", {"command": "place", "time_limit": RUN_LIMIT_S, "place_again": "all"})["name"]
        ends = time.time() + WAIT_S
        entry = {}
        while time.time() < ends:
            listed = json.loads(self.get("/api/runs"))
            entry = next((one for one in listed if one["name"] == self.name), {})
            if entry.get("state") in ("done", "failed", "stopped"):
                break
            time.sleep(2)
        self.assertEqual(entry.get("state"), "done", entry)
        self.assertEqual(entry["progress"]["percent"], 100.0)

        detail = json.loads(self.get(f"/api/run?name={self.name}"))
        result = detail["result"]
        self.assertEqual(result["exit_code"], 0, detail.get("log", [])[-10:])
        self.assertEqual(result["to_place"], 10)                          # U1 is not on the board: its footprint is missing
        self.assertEqual(result["placed"], result["to_place"])
        self.assertEqual(result["connections_open"], 0)
        self.assertEqual(result["drc_errors"], 0)
        self.assertTrue(result["board"])

        text = self.get(f"/api/ai?name={self.name}").decode("utf-8")
        self.assertGreater(len(text), 200)
        self.assertIn(self.name, text)


if __name__ == "__main__":
    unittest.main()
