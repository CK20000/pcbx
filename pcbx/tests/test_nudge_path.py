"""
The path of a net is opened by the smallest move of a part (pcbx.nudge.path, `pcbx nudge open`) - task A-501, F5-1.

THE SCENE (fixtures a/nudge_blocked, a/nudge_narrow; how they were made: fixtures/a/make_nudge_scene.py): a board of
two halves joined by a neck. U1 stands on the left half, R1 on the right one; the one connection of the net /SENSE
(U1.7 - R1.1) has to pass the neck, and in the neck stands a two-pad part on each side of the board - C7 on the
front, C6 on the back. The board edge keeps copper 0.5 mm away.

  * nudge_blocked: beside C7 less is free than the track with its clearances needs - the router leaves the connection
    open and names the cut; the nudge moves C7 by what is missing, rounded up to the placer's grid, and no farther;
    the connection is routed; nothing else has moved; KiCad counts one connection more and names no new error; the
    same call gives the same move and the same copper;
  * the same board with C7 0.05 and 0.04 mm lower (the CHECKER's scenes): the router names the edge alone, at the
    neck's corner - the part is found all the same (pcbx.nudge.narrow_places) and moved by 0.05 and by 0.10 mm, what
    the copper lacks rounded up to the grid;
  * nudge_narrow: the neck is too narrow for any move - exit 1, nothing moved, the cut is named;
  * behind its switch; an unknown net is an input error; nothing is written into the project.

The router is BUILDER-B's pcbx.route.confined (task B-304, switch V2-ROUTE-CONFINED): without it in the tree the
scenes are skipped - the nudge's own arithmetic is tested in test_nudge.py.
"""
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pcbx import improve, params
from pcbx.board import Board
from pcbx.nudge import SWITCH, NudgeError
from pcbx.nudge import values as _values  # noqa: F401  (the declarations of the nudge's values)
from pcbx.project import Project

try:
    from pcbx.route import confined as _confined
    ROUTER_SWITCH = _confined.SWITCH
except ImportError:                                   # a tree without B-304
    _confined, ROUTER_SWITCH = None, "V2-ROUTE-CONFINED"

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
FIXTURES = ROOT / "pcbx" / "tests" / "fixtures" / "a"
BLOCKED = FIXTURES / "nudge_blocked.kicad_pro"
NARROW = FIXTURES / "nudge_narrow.kicad_pro"
NET = "/SENSE"
TOL = 1e-6


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_nudge(*arguments, switches=(SWITCH, ROUTER_SWITCH), timeout=1800):
    """`python -m pcbx.nudge ...` as a process of its own, hidden, stdin closed -> (exit code, the ONE document).
    AssertionError where stdout is not the one document of the envelope."""
    environment = dict(os.environ)
    environment[improve.ENV_TRY] = ",".join(switches)
    done = subprocess.run([sys.executable, "-m", "pcbx.nudge", *map(str, arguments)], cwd=str(ROOT), env=environment,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        document = json.loads(done.stdout)                 # ONE JSON document, and nothing else, on stdout
    except ValueError:
        raise AssertionError(f"stdout is no JSON document (exit {done.returncode}): {done.stdout[-400:]!r} | "
                             f"{done.stderr[-1500:]}") from None
    if list(document) != ["ok", "command", "version", "exit_code", "result", "warnings", "errors"]:
        raise AssertionError(f"not the keys of the envelope: {list(document)}")
    if (document["exit_code"], document["ok"]) != (done.returncode, done.returncode == 0):
        raise AssertionError(f"exit code {done.returncode}, the document says {document['exit_code']} / ok {document['ok']}")
    if document["command"] != "nudge " + str(arguments[0]):
        raise AssertionError(f"command {document['command']!r}")
    return done.returncode, document


def poses(board) -> dict:
    return {fp.ref: (round(fp.x, 4), round(fp.y, 4), round(fp.rot % 360.0, 4), fp.side) for fp in board.footprints}


def copper(board) -> list:
    """The tracks and vias of a board as facts (no uuid): what two runs must have in common."""
    tracks = sorted((track.net, track.layer, tuple(sorted([tuple(round(v, 4) for v in track.start), tuple(round(v, 4) for v in track.end)])),
                     round(track.width, 4)) for track in board.tracks)
    vias = sorted((via.net, round(via.x, 4), round(via.y, 4), round(via.size, 4), round(via.drill, 4)) for via in board.vias)
    return [tracks, vias]


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the scenes need the router")
class TestBlockedByOnePart(unittest.TestCase):
    """nudge_blocked: one part stands in the way, and a move of it opens the path."""

    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.files = sorted(path.name for path in FIXTURES.iterdir())
        cls.hash = sha(BLOCKED.with_suffix(".kicad_pcb"))
        cls.out = cls.home / "out"
        cls.code, cls.document = run_nudge("open", BLOCKED, "--net", NET, "--out", cls.out)
        cls.result = cls.document["result"]

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_the_connection_is_routed_after_one_move(self):
        result = self.result
        self.assertIsNotNone(result, self.document["errors"])
        self.assertEqual((self.code, self.document["errors"]), (0, []))
        self.assertEqual((result["state"], result["open_before"], result["open_after"], result["gained"]),
                                      ("routed", 1, 0, 1))
        self.assertEqual(result["open"], [])
        self.assertEqual(len(result["moves"]), 1)
        move = result["moves"][0]
        self.assertEqual((move["what"], move["id"], move["how"]), ("part", "C7", "moved"))
        self.assertEqual(move["from"], [125.0, 120.0, 0.0, "F"])
        # the cut as the router named it, and the move: what was missing, rounded up to the grid, and no farther
        nudge = result["nudges"][0]
        self.assertEqual((nudge["net"], nudge["between"][0], nudge["layer"]), (NET, "part:C7", "F.Cu"))
        missing = nudge["needed_mm"] - nudge["room_before_mm"]
        self.assertGreater(missing, 0.0)
        step = float(params.resolve("nudge.step", params.Context()).value)
        # MEASURED ON THE COPPER, not on the router's raster (it reads 0.48 mm of room where 0.50 are free): the pads
        # stand 0.80 mm from the edge, a track of the net needs 0.90 mm there - 0.10 mm are missing, and the move is
        # the smallest whole number of grid steps that gives them
        self.assertEqual(nudge["gap_mm"], {"have": 0.8, "needed": 0.9})
        self.assertAlmostEqual(missing, nudge["gap_mm"]["needed"] - nudge["gap_mm"]["have"], places=4)
        self.assertEqual(move["mm"], round(math.ceil((missing - TOL) / step) * step, 4))
        self.assertEqual(move["mm"], 0.1)
        self.assertGreaterEqual(nudge["gained_mm"], missing - TOL)
        self.assertAlmostEqual(math.hypot(move["to"][0] - move["from"][0], move["to"][1] - move["from"][1]), move["mm"], places=4)
        self.assertEqual((move["to"][2], move["to"][3]), (0.0, "F"))      # moved, not turned, not flipped
        self.assertIn("C7", move["why"])
        self.assertTrue(any("moved to open a path" in text for text in self.document["warnings"]), self.document["warnings"])

    def test_the_move_is_within_the_limit_and_nothing_else_moved(self):
        limit = float(params.resolve("nudge.passive_max", params.Context()).value)
        move = self.result["moves"][0]
        self.assertLessEqual(move["mm"], limit + TOL)
        before = poses(Board.load(BLOCKED.with_suffix(".kicad_pcb")))
        after = poses(Board.load(self.out / "nudge_blocked.kicad_pcb"))
        self.assertEqual(sorted(before), sorted(after))
        moved = sorted(ref for ref in before if before[ref] != after[ref])
        self.assertEqual(moved, ["C7"])
        self.assertEqual(list(after["C7"][:2]), [round(value, 4) for value in move["to"][:2]])

    def test_kicad_counts_the_connection_and_names_no_new_error(self):
        drc = self.result["drc"]
        self.assertTrue(drc["asked"])
        self.assertEqual((drc["ok"], drc["added"]), (True, {}))
        self.assertEqual(drc["unconnected"][1], drc["unconnected"][0] - 1)      # KiCad's own count
        board = Board.load(self.out / "nudge_blocked.kicad_pcb")
        self.assertTrue([track for track in board.tracks if track.net == NET])
        self.assertEqual(sorted({track.net for track in board.tracks} | {via.net for via in board.vias}), [NET])

    def test_the_run_folder_and_the_untouched_project(self):
        result = self.result
        for name in ("nudge_blocked.kicad_pcb", "nudge_blocked.kicad_pro", "nudge_open.json", "nudge_open.drc_before.json",
                     "nudge_open.drc_after.json", "rules.json"):
            self.assertTrue((self.out / name).is_file(), name)
            self.assertIn(name, result["files"])
        self.assertEqual(result["input_sha256"], self.hash)
        self.assertEqual(sha(BLOCKED.with_suffix(".kicad_pcb")), self.hash)
        self.assertEqual(sorted(path.name for path in FIXTURES.iterdir()), self.files)
        record = json.loads((self.out / "nudge_open.json").read_text(encoding="utf-8"))
        self.assertEqual({key: record[key] for key in result}, result)
        self.assertTrue(record["log"])

    def test_the_same_call_gives_the_same_move_and_the_same_copper(self):
        again_out = self.home / "out_again"
        code, again = run_nudge("open", BLOCKED.with_suffix(".kicad_pcb"), "--net", NET, "--out", again_out, "--no-drc")
        self.assertEqual(code, 0)
        self.assertEqual(again["result"]["moves"], self.result["moves"])
        self.assertEqual(again["result"]["drc"], {"asked": False, "why": "--no-drc"})
        self.assertEqual(copper(Board.load(again_out / "nudge_blocked.kicad_pcb")),
                                      copper(Board.load(self.out / "nudge_blocked.kicad_pcb")))


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the scenes need the router")
class TestAPartOffTheRoutersRaster(unittest.TestCase):
    """The CHECKER's scenes of 2026-12-07 (work/CHECKER/verify/a501_measure.json): nudge_blocked with C7 a few
    hundredths of a millimetre lower. On its raster of 0.05 mm the router then names the board's edge alone, at the
    neck's corner. The nudge finds the part that stands too near to the edge on the connection's way, measures on the
    copper what is missing above it, and moves it by the smallest grid step that gives it."""

    @staticmethod
    def lower(home: Path, dy: float) -> Path:
        """The fixture with C7 `dy` mm lower, as a project of its own under `home` -> its .kicad_pro."""
        folder = home / f"down_{round(dy * 1000):03d}"
        folder.mkdir(parents=True)
        shutil.copyfile(BLOCKED, folder / BLOCKED.name)
        board = Board.load(BLOCKED.with_suffix(".kicad_pcb"))
        board.move_footprint("C7", y=round(120.0 + dy, 4))
        board.save(folder / BLOCKED.with_suffix(".kicad_pcb").name)
        return folder / BLOCKED.name

    def test_the_part_is_found_and_moved_by_what_the_copper_lacks(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            home = Path(folder)
            # (how far C7 stands below its place, the gap above it, the smallest grid move that opens it)
            for dy, have, moved in ((0.05, 0.85, 0.05), (0.04, 0.84, 0.1)):
                project = self.lower(home, dy)
                self.assertEqual(poses(Board.load(project.with_suffix(".kicad_pcb")))["C7"][:2], (125.0, round(120.0 + dy, 4)))
                code, document = run_nudge("open", project, "--net", NET, "--out", home / f"out_{round(dy * 1000):03d}")
                result = document["result"]
                self.assertEqual((code, document["errors"]), (0, []), (dy, document["errors"]))
                self.assertEqual((result["state"], result["open_before"], result["open_after"]), ("routed", 1, 0), dy)
                self.assertEqual(len(result["nudges"]), 1, dy)
                nudge = result["nudges"][0]
                self.assertEqual((nudge["between"], nudge["gap_mm"]), (["part:C7", "edge"], {"have": have, "needed": 0.9}), dy)
                self.assertEqual(len(result["moves"]), 1, dy)
                move = result["moves"][0]
                self.assertEqual((move["id"], move["how"], move["mm"]), ("C7", "moved", moved), dy)
                self.assertEqual(move["from"][:2], [125.0, round(120.0 + dy, 4)], dy)
                self.assertEqual(move["to"][:2], [125.0, round(120.0 + dy + moved, 4)], dy)      # straight away from the edge above
                self.assertEqual((result["drc"]["ok"], result["drc"]["added"]), (True, {}), dy)  # KiCad names no new error
                self.assertEqual(result["drc"]["unconnected"][1], result["drc"]["unconnected"][0] - 1, dy)


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the scenes need the router")
class TestNoPartCanGiveWay(unittest.TestCase):
    """nudge_narrow: the neck itself is too narrow - nothing is moved, and the result says so."""

    def test_the_connection_stays_open_and_nothing_moved(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            out = Path(folder) / "out"
            before_hash = sha(NARROW.with_suffix(".kicad_pcb"))
            code, document = run_nudge("open", NARROW, "--net", NET, "--out", out)
            self.assertEqual(code, 1, document)
            self.assertEqual([(error["code"], error["nets"]) for error in document["errors"]], [("open", [NET])])
            result = document["result"]
            self.assertEqual((result["state"], result["open_before"], result["open_after"], result["gained"], result["moves"]),
                             ("open", 1, 1, 0, []))
            row = result["open"][0]
            self.assertEqual((row["net"], sorted(row["ends"])), (NET, ["R1.1", "U1.7"]))
            self.assertTrue(row["said"])
            # the board that was written: every part where the input has it, and no copper of a path that is not there
            self.assertEqual(poses(Board.load(out / "nudge_narrow.kicad_pcb")), poses(Board.load(NARROW.with_suffix(".kicad_pcb"))))
            self.assertEqual(result["drc"]["added"], {})
            self.assertEqual(result["drc"]["unconnected"][0], result["drc"]["unconnected"][1])
            self.assertEqual(sha(NARROW.with_suffix(".kicad_pcb")), before_hash)


class TestWhatCannotBeUsed(unittest.TestCase):
    def test_without_the_switch_the_command_refuses(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            out = Path(folder) / "out"
            tried = [name for name in (os.environ.get(improve.ENV_TRY) or "").split(",") if name.strip() and name.strip() != SWITCH]
            if improve.on(SWITCH) and SWITCH not in (os.environ.get(improve.ENV_TRY) or ""):
                self.skipTest(f"{SWITCH} is kept in this tree: it cannot be switched off by the environment alone")
            code, document = run_nudge("open", BLOCKED, "--net", NET, "--out", out, switches=tuple(tried) + (ROUTER_SWITCH,))
            self.assertEqual((code, document["result"]), (2, None))
            self.assertEqual((document["errors"][0]["code"], document["errors"][0]["switch"]), ("input", SWITCH))
            self.assertFalse(out.exists())

    def test_an_unknown_net_is_an_input_error_and_writes_nothing(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            out = Path(folder) / "out"
            code, document = run_nudge("open", BLOCKED, "--net", "/NO_SUCH_NET", "--out", out)
            self.assertEqual((code, document["result"], document["errors"][0]["code"]), (2, None, "input"))
            self.assertIn("/NO_SUCH_NET", document["errors"][0]["message"])
            self.assertFalse(out.exists())

    def test_open_path_names_what_it_cannot_use(self):
        from pcbx.nudge import path as path_module
        before = os.environ.get(improve.ENV_TRY)
        os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys([name for name in (before or "").split(",") if name.strip()] + [SWITCH]))
        try:
            improve.reload()
            project = Project.open(BLOCKED.with_suffix(".kicad_pcb"))
            with self.assertRaises(NudgeError) as caught:
                path_module.open_path(project, ["/NO_SUCH_NET"], work_dir=TMP / "never_made")
            if _confined is not None:
                self.assertIn("/NO_SUCH_NET", str(caught.exception))
            self.assertFalse((TMP / "never_made").exists())
        finally:
            if before is None:
                os.environ.pop(improve.ENV_TRY, None)
            else:
                os.environ[improve.ENV_TRY] = before
            improve.reload()


if __name__ == "__main__":
    unittest.main()
