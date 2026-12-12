"""pcbx.ui.server and pcbx.ui.runs: the page's server answers with its token only, lists the runs of a board, and reads
a run's progress from its log (order no. 49, the coordinator)."""
import http.cookiejar
import json
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from pcbx.ui import runs, server

LOG = """12:16:34      0.0s  pcbx 2.0.0 place: x.kicad_pcb -> out
12:16:35      1.7s  place: 4 blocks in this order: U1_unknown, P4_conn, P1_conn, P3_conn
12:16:51     16.9s  U1_unknown: LOCKED - 11 of 11 connections, 17 tracks, 0 vias
12:16:52     18.6s  P4_conn: LOCKED - 2 of 2 connections, 9 tracks, 2 vias
"""


class Progress(unittest.TestCase):
    def test_blocks_carry_the_bar_of_a_placement(self):
        found = runs.progress("place", LOG.splitlines(), 20.0, 300.0, finished=False)
        self.assertEqual((found["blocks_done"], found["blocks_total"]), (2, 4))
        self.assertEqual(found["stage"], "Placing parts")
        self.assertAlmostEqual(found["percent"], 32.5)            # reading 5 + half of placing's 55, of 100
        self.assertEqual([stage["state"] for stage in found["stages"]], ["done", "now", "todo", "todo", "todo"])

    def test_the_routing_and_the_end(self):
        lines = LOG.splitlines() + ["12:17:01     27.2s  route: 21 connections, 9 nets"]
        self.assertEqual(runs.progress("place", lines, 30.0, 300.0, finished=False)["stage"], "Routing")
        self.assertEqual(runs.progress("place", lines, 30.0, 300.0, finished=True)["percent"], 100.0)

    def test_the_clock_alone_does_not_move_the_bar(self):          # ROUND UI-2: the bar is the work, not the time
        found = runs.progress("route", [], 150.0, 300.0, finished=False)
        self.assertLess(found["percent"], 10.0)
        self.assertEqual(found["stage"], "Reading the board")

    def test_the_nets_carry_the_bar_of_a_routing(self):
        lines = ["12:27:07     25.9s  route: 496 connections, 4 nets, 9 supply regions",
                 "12:27:14     33.8s  route /A: 2 of 2 connections, 2 searches",
                 "12:37:21    640.0s  route /B: 0 of 4 connections, 2 searches; open: no path"]
        found = runs.progress("route", lines, 60.0, 3600.0, finished=False)
        self.assertEqual((found["nets_done"], found["nets_total"], found["connections_done"]), (2, 4, 2))
        self.assertAlmostEqual(found["percent"], 44.4)            # (5 + 30 x 0.5) of 45
        self.assertIsNotNone(found["eta_s"])

    def test_notices_are_plain_and_newest_first(self):
        lines = ["12:00:01  1.0s  P1_conn: PLACED IN A HURRY - 3 tries", "12:00:02  2.0s  U1_unknown: NOT LOCKED - no"]
        notices = runs.progress("place", lines, 5.0, 300.0, finished=False)["notices"]
        self.assertEqual(notices[0]["text"], "Group around U1 could not be proven routable - pcbx goes on with the next group.")
        self.assertIn("Group around P1 (connector) was placed quickly", notices[1]["text"])


class Verdict(unittest.TestCase):
    """ROUND UI-2 (X-821): never green next to a problem; every reason says what to do."""
    BASE = {"exit_code": 0, "placed": 10, "to_place": 10, "connections_total": 11, "connections_open": 0,
            "drc_errors": 0, "drc_errors_before": 0, "tracks": 19, "vias": 0, "time_limit": 300}

    def test_all_done_and_checked_is_ready(self):
        found = runs.verdict(dict(self.BASE), "done", "all")
        self.assertEqual(found["level"], "ready")
        self.assertIn("all 11 connections routed", found["title"])

    def test_a_part_missing_from_the_board_is_not_ready_with_its_fix(self):
        found = runs.verdict(dict(self.BASE), "done", "all", missing=["U1"])
        self.assertEqual(found["level"], "not_ready")
        self.assertTrue(found["title"].startswith("Not ready: U1 is in the schematic"))
        self.assertEqual(found["next"]["kind"], "prepare")

    def test_open_connections_after_the_time_ran_out_offer_more_time(self):
        record = dict(self.BASE, connections_total=21, connections_open=21, tracks=0,
                      routing_skipped="Routing was skipped: the time ran out (65 s were left, routing needs about 70 s)")
        found = runs.verdict(record, "done", "all")
        self.assertEqual(found["level"], "not_ready")
        self.assertEqual(found["next"], {"label": "Run again with 20 minutes", "kind": "rerun", "command": "all",
                                         "time_limit": 1200})

    def test_errors_already_on_the_board_are_amber_new_ones_red(self):
        old = runs.verdict(dict(self.BASE, drc_errors=4, drc_errors_before=4), "done", "route")
        new = runs.verdict(dict(self.BASE, drc_errors=4, drc_errors_before=0), "done", "route")
        self.assertEqual((old["level"], new["level"]), ("check", "not_ready"))

    def test_a_stopped_run_says_who_stopped_it(self):
        found = runs.verdict(dict(self.BASE, connections_open=5), "stopped", "all", stopped_by="time limit")
        self.assertEqual(found["level"], "stopped")
        self.assertIn("at the time limit", found["title"])

    def test_counters_agree_when_the_engine_counts_one_less(self):
        folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_"))
        entry = {"state": "done", "command": "all", "log": [],
                 "result": dict(self.BASE, connections_total=20, connections_open=21, deviations=[], open_nets=[], board=None)}
        runs.honest(entry, folder)
        result = entry["result"]
        self.assertEqual((result["connections_total"], result["connections_routed"], result["routed_percent"]), (21, 0, 0.0))
        shutil.rmtree(folder, ignore_errors=True)

    def test_engine_words_become_plain(self):
        row = {"net_or_part": "C1", "kind": "part_move", "item": "bulk", "value": "bulk:U1:0 5.23", "limit": "",
               "reason": "stands over a limit of the owner's placement rules (no place within it was found)"}
        self.assertEqual(runs.plain_deviation(row)["plain"],
                         "C1 sits 5.2 mm from U1, the main part of its group; no closer free place was found.")
        self.assertEqual(runs.next_time_limit(300), 1200)


    def test_a_rules_run_whose_gate_is_a_sentence(self):
        record = {"command": "rules", "exit_code": 0, "seconds": 3.1,
                  "gate": "not needed: the board is byte-identical to the input", "gate_detail": "not needed"}
        found = runs.result_of(record, Path(tempfile.gettempdir()))
        self.assertIsNone(found["gate_ok"])
        self.assertEqual(found["gate"], "not needed: the board is byte-identical to the input")
        self.assertEqual(found["command"], "rules")


class Server(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_"))
        self.board = self.folder / "b.kicad_pcb"
        self.board.write_text("(kicad_pcb)", encoding="utf-8")
        run = self.folder / "pcbx_out" / "place_20261212_120000"
        run.mkdir(parents=True)
        (run / ".pcbx_run").write_text("", encoding="utf-8")
        (run / "log.txt").write_text(LOG + "12:17:03     29.6s  exit code 0: done\n", encoding="utf-8")
        (run / "run.json").write_text(json.dumps({"exit_code": 0, "seconds": 29.6}), encoding="utf-8")
        ready = threading.Event()
        self.url = None

        def on_ready(url, state):
            self.url = url
            ready.set()

        threading.Thread(target=server.serve, args=(self.board,), kwargs={"ready": on_ready}, daemon=True).start()
        self.assertTrue(ready.wait(20))
        self.base = self.url.split("/?")[0]

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_no_token_no_answer(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(self.base + "/api/runs", timeout=10)
        self.assertEqual(caught.exception.code, 403)

    def test_the_page_sets_the_cookie_and_the_runs_are_listed(self):
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.assertIn(b"pcbx", opener.open(self.url, timeout=10).read())
        listed = json.loads(opener.open(self.base + "/api/runs", timeout=10).read())
        self.assertEqual([entry["name"] for entry in listed], ["place_20261212_120000"])
        self.assertEqual(listed[0]["state"], "done")
        self.assertEqual(listed[0]["progress"]["percent"], 100.0)
        detail = json.loads(opener.open(self.base + "/api/run?name=place_20261212_120000", timeout=10).read())
        self.assertIn("exit code 0: done", detail["log"][-1])
        self.assertEqual(detail["run"]["exit_code"], 0)

    def test_open_says_what_it_opens_or_why_not(self):          # ROUND UI-2 (X-824)
        import os
        os.environ["PCBX_UI_REVIEW"] = "1"                        # nothing is started in a test
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        opener.open(self.url, timeout=10).read()

        def post(body):
            request = urllib.request.Request(self.base + "/api/open", data=json.dumps(body).encode("utf-8"),
                                             headers={"Content-Type": "application/json"})
            try:
                return json.loads(opener.open(request, timeout=10).read())
            except urllib.error.HTTPError as error:
                return json.loads(error.read())

        no_board = post({"name": "place_20261212_120000", "what": "board"})
        self.assertFalse(no_board["ok"])
        self.assertIn("left no board", no_board["error"])
        folder = post({"name": "place_20261212_120000", "what": "folder"})
        self.assertTrue(folder["ok"])
        self.assertIn("test mode", folder["message"])


    def test_a_file_outside_the_run_folders_is_refused(self):
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        opener.open(self.url, timeout=10).read()
        with self.assertRaises(urllib.error.HTTPError) as caught:
            opener.open(self.base + "/run/..%2F..%2Fb.kicad_pcb", timeout=10)
        self.assertIn(caught.exception.code, (403, 404))


class TimeLimit(unittest.TestCase):
    """ROUND UI-2 (X-823): a run that overruns its limit is ended by the server, with the reason written down."""
    def test_the_watchdog_ends_an_overrunning_run(self):
        import subprocess
        import sys
        folder = Path(tempfile.mkdtemp(prefix="pcbx_ui_"))
        out = folder / "pcbx_out" / "all_20261212_000000"
        out.mkdir(parents=True)
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        saved = runs.GRACE_MIN_S
        runs.GRACE_MIN_S = 0.5
        try:
            with runs._lock:
                runs._processes[str(out)] = sleeper
                runs._limits[str(out)] = (time.time() - 10.0, 1.0)
            runs._ensure_watchdog()
            sleeper.wait(timeout=15)
            note = (out / runs.STOPPED_FILE).read_text(encoding="utf-8")
            self.assertIn("time limit", note)
        finally:
            runs.GRACE_MIN_S = saved
            if sleeper.poll() is None:
                sleeper.kill()
            with runs._lock:
                runs._processes.pop(str(out), None)
                runs._limits.pop(str(out), None)
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
