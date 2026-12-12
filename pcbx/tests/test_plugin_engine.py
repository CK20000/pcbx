"""
The plugin with the engine (pcbx/plugin) - task B-601: the button runs route / place / all like check / rules, and
after a route run the new tracks and vias can be put into the board open in KiCad through KiCad's API.

  * the command of every action is the command line of pcbx, with --time-limit where the command takes one;
  * THE PLUGIN RESULT IS THE CLI RESULT: `route` started by the plugin's launcher from KiCad's own Python and
    `python -m pcbx route` from a terminal give the same result board, byte for byte (same SHA-256);
  * pcbx.plugin.push: what would be pushed is exactly the copper the result has and the input has not (= new_items
    of run.json); with a stand-in for KiCad the push creates those tracks and vias with KiCad's own item types, in
    nanometres, in ONE commit - and touches nothing else of the board API (the stand-in fails on any other call);
  * the push is refused - with the reason, exit code 2 - when the run moved parts, when the board file was saved
    again since the run, when another board is open, when the open board holds other copper than the saved file,
    when a net is missing; a dry run asks no KiCad;
  * HR-TOOL-03 / CASE-021, read from the sources: nothing under pcbx/plugin updates an item in place, touches a
    footprint, a pad or a zone, saves or reverts a board; the board API it calls is a fixed list of ten names.

  * B-602 - A KiCad THAT ANSWERS AND REFUSES: a stand-in that raises the client library's own ApiError ('busy') at ONE
    call after the connect - the project, the name, the tracks, the vias, the nets, begin_commit, create_items,
    push_commit, one test each, through `main()` as the button runs it: exit code 5, ONE sentence that says what to do
    with KiCad's own words in brackets, no traceback, nothing left in the board (no item, or the commit dropped and
    never pushed); a refused drop is said; a connection that is lost after the connect is exit 3 with its own
    sentence; anything else stays exit 4 with the commit dropped; the calls of a push that succeeds and their order
    are what they were. THE FIRST REQUEST (get_board - the client library dials inside it) answered 'busy' or 'not
    ready' is exit code 5 as well; no answer there, or an answer that is no 'busy' (no board open), stays exit 3.
  * B-602 (8), found by CHECKER-B's measurement: millimetres become KiCad's nanometres ROUNDED, not cut - EVERY created
    track and via is compared with the result board's own text (exact decimal arithmetic) on two route runs, and a plan
    of values the client library's from_mm() cuts (133.45 mm -> 133449999 nm) is pushed.

NOT TESTED HERE, and said so in pcbx/plugin/README.md: the push against a running KiCad. This file tests the push
on a stand-in for KiCad's board API; a test never connects to a KiCad that is running - it may be the user's own
session with his own board (every test here hands `push` a stand-in, or runs it with --dry-run, which asks no
KiCad; the tests that go through `main()` replace kipy.KiCad by the stand-in and point KICAD_API_SOCKET at a pipe
that does not exist). What was done against a real KiCad stands in results/verify/phase6_verification.md.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx import kicad
from pcbx.board import Board
from pcbx.plugin import push as push_module

ROOT = Path(__file__).resolve().parent.parent.parent
PLUGIN = Path(push_module.__file__).resolve().parent            # the plugin under test (the engine this test came with)
PACKAGE = PLUGIN / "pcbx_kicad"
BOARD = ROOT / "bench" / "boards" / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb"
BOARD6 = ROOT / "bench" / "boards" / "synth_led_6layer" / "route" / "synth_led_6layer.kicad_pcb"     # for the nanometres (B-602)
OUT = ROOT / "pcbx" / "_runs" / "c" / "plugin_engine_test"
ENGINE_ROOT = PLUGIN.parent.parent                              # what a process needs on its path to find this engine
ALLOWED_BOARD_CALLS = {"name", "get_project", "get_nets", "get_tracks", "get_vias", "begin_commit", "create_items",
                       "push_commit", "drop_commit"}


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_launcher():
    spec = importlib.util.spec_from_file_location(f"pcbx_launcher_{uuid.uuid4().hex[:6]}", PACKAGE / "launcher.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fresh(name: str) -> Path:
    folder = OUT / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def project_copy(folder: Path) -> Path:
    """A copy of the benchmark project (board, project file, schematic ...) in `folder` -> its board."""
    folder.mkdir(parents=True, exist_ok=True)
    for path in BOARD.parent.iterdir():
        if path.is_file():
            shutil.copyfile(path, folder / path.name)
    return folder / BOARD.name


class _Project:
    def __init__(self, path):
        self.path = str(path)


class StandIn:
    """What `push` gets instead of a kipy.KiCad: a board that records the commit and FAILS on every call that is not
    on the list (so a push that reached for footprints, zones or save would fail this test)."""

    def __init__(self, board_path: Path, copper: int, nets, name=None, folder=None):
        self._name = name or board_path.name
        self._folder = folder if folder is not None else board_path.parent
        self._copper, self._nets = copper, nets
        self.calls, self.created, self.commits, self.dropped = [], [], [], 0

    def get_board(self):
        return self

    @property
    def name(self):
        self.calls.append("name")
        return self._name

    def get_project(self):
        self.calls.append("get_project")
        return _Project(self._folder)

    def get_nets(self):
        from kipy.board_types import Net
        self.calls.append("get_nets")
        out = []
        for net_name in self._nets:
            net = Net()
            net.name = net_name
            out.append(net)
        return out

    def get_tracks(self):
        self.calls.append("get_tracks")
        return [object()] * self._copper

    def get_vias(self):
        self.calls.append("get_vias")
        return []

    def begin_commit(self):
        self.calls.append("begin_commit")
        return "commit-1"

    def create_items(self, items):
        self.calls.append("create_items")
        self.created = list(items)
        return list(items)

    def push_commit(self, commit, message=""):
        self.calls.append("push_commit")
        self.commits.append((commit, message))

    def drop_commit(self, commit):
        self.calls.append("drop_commit")
        self.dropped += 1

    def __getattr__(self, name):
        raise AssertionError(f"the push called {name} of KiCad's board API: not on the list (HR-TOOL-03)")


BUSY_WORDS = "KiCad is busy and cannot respond to API requests right now"
CALLS_AFTER_THE_CONNECT = ("get_project", "name", "get_tracks", "get_vias", "get_nets", "begin_commit", "create_items",
                           "push_commit")


def busy(words: str = BUSY_WORDS):
    """What the client library raises when KiCad answers 'busy': its own ApiError with KiCad's words and status."""
    from kipy.errors import ApiError
    from kipy.proto.common import ApiStatusCode
    return ApiError(f"KiCad returned error: {words}", raw_message=words, code=ApiStatusCode.AS_BUSY)


def lost():
    """What the client library raises when no answer comes: its own ConnectionError."""
    from kipy.errors import ConnectionError as NoAnswer
    return NoAnswer("Error receiving reply from KiCad: Timed out")


class Refusing(StandIn):
    """B-602: a KiCad that is reached and fails ONE call (`at`) with `error` (default: the client library's ApiError
    'busy') - `get_board` itself, the first request, or one of the calls after it. Like KiCad it forgets what an open
    commit created when the commit is dropped; `drop_refused` makes it refuse the drop as well. `open` counts the
    commits that are neither pushed nor dropped."""

    def __init__(self, *args, at: str, error=None, drop_refused: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self._at, self._error, self._drop_refused = at, error, drop_refused
        self.open = 0

    def _refuse(self, call: str) -> None:
        if call == self._at:
            self.calls.append(call + " REFUSED")
            raise self._error if self._error is not None else busy()

    def get_board(self):
        self._refuse("get_board")
        return self

    @property
    def name(self):
        self._refuse("name")
        self.calls.append("name")
        return self._name

    def get_project(self):
        self._refuse("get_project")
        return super().get_project()

    def get_nets(self):
        self._refuse("get_nets")
        return super().get_nets()

    def get_tracks(self):
        self._refuse("get_tracks")
        return super().get_tracks()

    def get_vias(self):
        self._refuse("get_vias")
        return super().get_vias()

    def begin_commit(self):
        self._refuse("begin_commit")
        self.open += 1
        return super().begin_commit()

    def create_items(self, items):
        self._refuse("create_items")
        return super().create_items(items)

    def push_commit(self, commit, message=""):
        self._refuse("push_commit")
        self.open -= 1
        return super().push_commit(commit, message)

    def drop_commit(self, commit):
        if self._drop_refused:
            self.calls.append("drop_commit REFUSED")
            raise busy()
        self.open -= 1
        self.created = []                                       # what an open commit created is gone with it
        return super().drop_commit(commit)


def file_nanometres(board_file: Path):
    """What a board file's own TEXT says of its tracks and vias, in NANOMETRES, with exact decimal arithmetic (no float):
    -> ({uuid: (start x, start y, end x, end y, width) of a track | (x, y, size, drill) of a via},
        {uuid: how many of those values the client library's from_mm() - int(float(mm) * 1e6) - would cut})."""
    from decimal import Decimal
    number = r"(-?\d+(?:\.\d+)?)"
    rest = r"(?:\s+\((?!uuid)[^()]*\))*\s+\(uuid \"([^\"]+)\"\)"
    kinds = (rf"\(segment\s+\(start {number} {number}\)\s+\(end {number} {number}\)\s+\(width {number}\)" + rest,
             rf"\(via\s+(?:\(type \w+\)\s+)?\(at {number} {number}\)\s+\(size {number}\)\s+\(drill {number}\)" + rest)
    text = Path(board_file).read_text(encoding="utf-8")
    exact, cut = {}, {}
    for pattern in kinds:
        for match in re.finditer(pattern, text):
            words, uuid_ = match.groups()[:-1], match.groups()[-1]
            values = [Decimal(word) * 1_000_000 for word in words]
            if any(value != value.to_integral_value() for value in values):
                raise AssertionError(f"{board_file}: an item with a value that is no whole number of nanometres: {words}")
            exact[uuid_] = tuple(int(value) for value in values)
            cut[uuid_] = sum(1 for word, value in zip(words, values) if int(float(word) * 1_000_000) != int(value))
    return exact, cut


class TestCommands(unittest.TestCase):
    def setUp(self):
        self.launcher = load_launcher()

    def test_every_action_is_a_command_line_of_pcbx(self):
        launcher = self.launcher
        self.assertEqual(sorted(launcher.ACTIONS), ["all", "check", "place", "route", "rules"])
        self.assertEqual(tuple(launcher.ORDER), ("check", "rules", "route", "place", "all"))
        python = str(ROOT / ".venv" / "Scripts" / "python.exe")
        for action in ("route", "place", "all"):
            self.assertEqual(launcher.command(str(ROOT), action, str(BOARD), str(ROOT / "tmp" / "x"), time_limit=1200),
                             [python, "-m", "pcbx", action, str(BOARD), "--out", str(ROOT / "tmp" / "x"), "--time-limit", "1200"])
            self.assertEqual(launcher.command(str(ROOT), action, str(BOARD), str(ROOT / "tmp" / "x")),
                             [python, "-m", "pcbx", action, str(BOARD), "--out", str(ROOT / "tmp" / "x")])
        # a command without a time limit of its own is not given one
        self.assertNotIn("--time-limit", launcher.command(str(ROOT), "check", str(BOARD), "x", time_limit=60))
        self.assertEqual(launcher.push_command(str(ROOT), str(ROOT / "tmp" / "x")),
                         [python, "-m", "pcbx.plugin.push", str(ROOT / "tmp" / "x")])
        self.assertEqual(launcher.push_command(str(ROOT), "x", dry_run=True)[-1], "--dry-run")
        self.assertEqual([seconds for seconds, _label in launcher.TIME_LIMITS], [300, 1200, 3600, None])

    def test_the_push_is_offered_only_after_a_route_run_that_moved_nothing(self):
        launcher = self.launcher
        folder = fresh("can_push")

        class Ended:
            pid = 0

            def __init__(self, code):
                self.code = code

            def poll(self):
                return self.code

        def job(action, code, record, with_result=True):
            out = folder / f"{action}_{uuid.uuid4().hex[:4]}"
            out.mkdir()
            (out / "run.json").write_text(json.dumps(record), encoding="utf-8")
            if with_result and record.get("result"):
                (out / record["result"]).write_text("(kicad_pcb)", encoding="utf-8")
            return launcher.Job(action, str(BOARD), str(ROOT), str(out), Ended(code), str(out) + ".log", [])

        good = {"result": "b.kicad_pcb", "moved_parts": []}
        self.assertTrue(job("route", 0, good).can_push())
        self.assertTrue(job("route", 1, good).can_push(), "a result with open connections is a result")
        self.assertFalse(job("route", 3, {"result": None, "moved_parts": []}).can_push(), "refused: no result")
        self.assertFalse(job("route", None, good).can_push(), "still running")
        self.assertFalse(job("all", 0, {"result": "b.kicad_pcb", "moved_parts": ["C1"]}).can_push())
        self.assertFalse(job("place", 0, {"result": "b.kicad_pcb", "moved_parts": []}).can_push(), "only `route`")
        self.assertFalse(job("route", 0, {"result": "b.kicad_pcb", "moved_parts": ["R1"]}).can_push())
        self.assertFalse(job("route", 0, good, with_result=False).can_push(), "the result board is gone")
        done = job("route", 0, good)
        self.assertEqual(Path(done.result_board()).name, "b.kicad_pcb")
        self.assertIn("result board (a COPY - your board file is unchanged)", done.text())


class TestSources(unittest.TestCase):
    """HR-TOOL-03 / CASE-021, static: read from the sources of pcbx/plugin."""

    def test_nothing_of_the_plugin_updates_or_touches_a_footprint(self):
        forbidden = ("update_items", "remove_items", "FootprintInstance", "get_footprints", "get_pads", "get_zones",
                     "refill_zones", "save_as", ".save(", "revert", "flip_items", "interactive_move", "set_origin",
                     "set_enabled_layers", "set_title_block_info", "add_to_selection", "SetPosition", "SetOrientation",
                     "Flip(", "SaveBoard", "SetLocked", "BOARD_COMMIT")
        sources = sorted(path for path in PLUGIN.rglob("*.py") if "__pycache__" not in path.parts)
        self.assertIn(PLUGIN / "push.py", sources)
        for path in sources:
            code = re.sub(r'""".*?"""', "", path.read_text(encoding="utf-8"), flags=re.S)       # the texts name what is NOT done
            code = "\n".join(line.split("#", 1)[0] for line in code.splitlines())
            if path.name == "make_icon.py":                 # draws icon.png with PIL (its .save is an image's); no KiCad in it
                self.assertNotIn("kipy", code)
                self.assertNotIn("pcbnew", code)
                continue
            for word in forbidden:
                self.assertNotIn(word, code, f"{path.name}: {word}")
        push_code = re.sub(r'""".*?"""', "", (PLUGIN / "push.py").read_text(encoding="utf-8"), flags=re.S)
        called = set(re.findall(r"\bboard\.(\w+)", push_code))
        self.assertEqual(called - ALLOWED_BOARD_CALLS, set(), "pcbx.plugin.push calls more of KiCad's board API")
        self.assertEqual(set(re.findall(r"\bkicad\.(\w+)", push_code)), {"get_board"})
        # only tracks and through vias are built
        self.assertEqual(set(re.findall(r"from kipy\.board_types import ([\w, ]+)", push_code)), {"BoardLayer, Net, Track, Via, ViaType"})
        # the package KiCad loads talks to no board at all beyond its file name (the test of B-600 holds for the new code)
        for path in sorted(PACKAGE.glob("*.py")):
            code = re.sub(r'""".*?"""', "", path.read_text(encoding="utf-8"), flags=re.S)
            self.assertNotIn("kipy", code, path.name)
            self.assertNotIn("create_items", code, path.name)


@unittest.skipUnless(BOARD.is_file(), "the benchmark boards are not there")
class TestRouteThroughThePlugin(unittest.TestCase):
    """One route run through the plugin's launcher, one through the command line; then the push of the first."""

    @classmethod
    def setUpClass(cls):
        cls.launcher = load_launcher()
        cls.folder = fresh("route")
        cls.board = project_copy(cls.folder / "plugin" / "in")
        cls.before = sha(cls.board)
        # the plugin's way: its launcher, in KiCad's own Python (as the button runs it), the engine as a process of its own
        script = f"""
            import json, sys
            sys.path.insert(0, {str(PLUGIN)!r})
            import wx
            app = wx.App(False)                  # KiCad's Python aborts on a second register() without an application
            from pcbx_kicad import launcher
            job = launcher.run("route", {str(cls.board)!r}, home={str(ROOT)!r}, out={str(cls.folder / "plugin" / "out")!r}, timeout=900)
            print("JOB" + json.dumps({{"exit": job.exit_code, "argv": job.argv, "can_push": job.can_push(),
                                      "result": job.result_board(), "python": sys.version}}))
        """
        printed = kicad.run_python(script, timeout=1000)
        cls.job = json.loads(printed[printed.index("JOB") + 3:])
        cls.run_folder = cls.folder / "plugin" / "out"
        # the command line's way, on a second copy of the same project
        cls.cli_board = project_copy(cls.folder / "cli" / "in")
        cls.cli = subprocess.run([str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "pcbx", "route", str(cls.cli_board),
                                  "--out", str(cls.folder / "cli" / "out")], cwd=str(ROOT), capture_output=True, text=True,
                                 timeout=900)

    def test_the_plugin_result_is_the_cli_result(self):
        self.assertEqual((self.job["exit"], self.cli.returncode), (0, 0), self.cli.stdout[-800:])
        self.assertTrue(self.job["python"].startswith("3.11"), "the launcher did not run in KiCad's Python")
        self.assertEqual(self.job["argv"][:4], [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "pcbx", "route"])
        plugin_result, cli_result = Path(self.job["result"]), self.folder / "cli" / "out" / BOARD.name
        self.assertTrue(plugin_result.is_file() and cli_result.is_file())
        self.assertEqual(sha(plugin_result), sha(cli_result))
        self.assertNotEqual(sha(plugin_result), self.before, "the result is the input: nothing was routed")
        self.assertEqual(sha(self.board), self.before, "the plugin's run wrote the saved board")
        self.assertTrue(self.job["can_push"])

    def test_what_would_be_pushed_is_the_new_copper_of_the_run(self):
        wanted = push_module.plan(self.run_folder)
        record = json.loads((self.run_folder / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(item["uuid"] for item in wanted["tracks"]), sorted(record["new_items"]["tracks"]))
        self.assertEqual(sorted(item["uuid"] for item in wanted["vias"]), sorted(record["new_items"]["vias"]))
        self.assertGreater(len(wanted["tracks"]), 5)
        result = Board.load(wanted["result"])
        self.assertEqual(len(result.tracks) - len(Board.load(self.board).tracks), len(wanted["tracks"]))

    def stand_in(self, **changes):
        source = Board.load(self.board)
        settings = {"board_path": self.board, "copper": len(source.tracks) + len(source.vias), "nets": source.nets()}
        settings.update(changes)
        return StandIn(**settings)

    def test_the_push_creates_tracks_and_vias_in_one_commit_and_nothing_else(self):
        from kipy.board_types import Track, Via
        fake = self.stand_in()
        done = push_module.push(self.run_folder, kicad=fake)
        wanted = push_module.plan(self.run_folder)
        self.assertEqual((done["tracks"], done["vias"]), (len(wanted["tracks"]), len(wanted["vias"])))
        self.assertEqual(len(fake.created), len(wanted["tracks"]) + len(wanted["vias"]))
        self.assertEqual(fake.calls.count("begin_commit"), 1)
        self.assertEqual(fake.calls.count("create_items"), 1)
        self.assertEqual(len(fake.commits), 1)
        self.assertEqual(fake.dropped, 0)
        self.assertIn(f"{len(wanted['tracks'])} tracks", fake.commits[0][1])
        self.assertEqual(set(fake.calls) - ALLOWED_BOARD_CALLS, set())
        tracks = [item for item in fake.created if isinstance(item, Track)]
        vias = [item for item in fake.created if isinstance(item, Via)]
        self.assertEqual((len(tracks), len(vias)), (len(wanted["tracks"]), len(wanted["vias"])))
        first, made = wanted["tracks"][0], tracks[0]
        self.assertEqual((made.start.x, made.start.y), (round(first["start"][0] * 1e6), round(first["start"][1] * 1e6)))
        self.assertEqual((made.end.x, made.end.y), (round(first["end"][0] * 1e6), round(first["end"][1] * 1e6)))
        self.assertEqual(made.width, round(first["width"] * 1e6))
        self.assertEqual(made.net.name, first["net"])
        from kipy.board_types import BoardLayer
        self.assertEqual(made.layer, BoardLayer.Value("BL_" + first["layer"].replace(".", "_")))
        if vias:
            via, wanted_via = vias[0], wanted["vias"][0]
            self.assertEqual((via.position.x, via.diameter, via.drill_diameter),
                             (round(wanted_via["at"][0] * 1e6), round(wanted_via["size"] * 1e6), round(wanted_via["drill"] * 1e6)))

    def test_the_push_is_refused_when_the_board_is_not_the_one_the_run_was_made_from(self):
        refused = push_module.PushRefused
        with self.assertRaises(refused) as caught:
            push_module.push(self.run_folder, kicad=self.stand_in(name="another_board.kicad_pcb"))
        self.assertIn("the board open in KiCad is another_board.kicad_pcb", str(caught.exception))
        with self.assertRaises(refused):
            push_module.push(self.run_folder, kicad=self.stand_in(folder=self.folder / "elsewhere"))
        with self.assertRaises(refused) as caught:
            push_module.push(self.run_folder, kicad=self.stand_in(copper=3))
        self.assertIn("changes that are not in the file", str(caught.exception))
        with self.assertRaises(refused) as caught:
            push_module.push(self.run_folder, kicad=self.stand_in(nets=["GND"]))
        self.assertIn("has no net", str(caught.exception))
        for fake in (self.stand_in(name="x.kicad_pcb"), self.stand_in(copper=3), self.stand_in(nets=["GND"])):
            try:
                push_module.push(self.run_folder, kicad=fake)
            except refused:
                pass
            self.assertEqual((fake.created, fake.commits), ([], []), "a refused push created something")

    def test_the_push_is_refused_for_a_run_that_moved_parts_or_a_board_saved_again(self):
        refused = push_module.PushRefused
        moved = self.folder / "moved"
        shutil.copytree(self.run_folder, moved)
        record = json.loads((moved / "run.json").read_text(encoding="utf-8"))
        record["moved_parts"] = ["R1", "D1"]
        (moved / "run.json").write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaises(refused) as caught:
            push_module.plan(moved)
        self.assertIn("HR-TOOL-03", str(caught.exception))
        # the board file saved again since the run: another SHA-256 than the run's input
        saved_again = self.folder / "saved_again"
        board = project_copy(saved_again / "in")
        shutil.copytree(self.run_folder, saved_again / "out")
        record = json.loads((saved_again / "out" / "run.json").read_text(encoding="utf-8"))
        record["input"] = str(board)
        (saved_again / "out" / "run.json").write_text(json.dumps(record), encoding="utf-8")
        board.write_bytes(board.read_bytes() + b"\n")
        with self.assertRaises(refused) as caught:
            push_module.push(saved_again / "out", kicad=StandIn(board, 0, []))
        self.assertIn("was saved again since the run", str(caught.exception))
        with self.assertRaises(refused):
            push_module.plan(self.folder / "no_such_run")

    # ---------------------------------------------------------------- B-602: a KiCad that answers and refuses
    def through_main(self, fake):
        """`python -m pcbx.plugin.push <run folder>` as the button runs it, with `fake` in the place of the KiCad the push
        connects to -> (exit code, what it printed, what went to stderr). NO KiCad is asked: kipy.KiCad is replaced, and
        the socket the client library would dial is a pipe that does not exist."""
        nowhere = "ipc://" + str(self.folder / "no_kicad_here.sock")
        printed, errors = io.StringIO(), io.StringIO()
        with mock.patch("kipy.KiCad", lambda *args, **kwargs: fake), \
                mock.patch.dict(os.environ, {"KICAD_API_SOCKET": nowhere, "KICAD_API_TOKEN": ""}), \
                contextlib.redirect_stdout(printed), contextlib.redirect_stderr(errors):
            code = push_module.main([str(self.run_folder)])
        return code, printed.getvalue(), errors.getvalue()

    def refusing(self, at, **changes):
        source = Board.load(self.board)
        return Refusing(self.board, len(source.tracks) + len(source.vias), source.nets(), at=at, **changes)

    def busy_at(self, at: str, what: str, commit_open: bool):
        """KiCad answers 'busy' at the call `at`: exit code 5, ONE sentence, no traceback, nothing left in the board."""
        fake = self.refusing(at)
        code, printed, errors = self.through_main(fake)
        self.assertEqual(code, 5, printed + errors)
        self.assertEqual(code, push_module.BUSY_EXIT)
        lines = printed.strip().splitlines()
        self.assertEqual(len(lines), 1, printed)                                    # ONE sentence
        self.assertTrue(lines[0].startswith("not pushed: KiCad is busy - end the tool or close the box, then press the "
                                            "button again"), lines[0])
        self.assertIn(f"(KiCad said at {what}: '{BUSY_WORDS}'", lines[0])          # where, and KiCad's own words
        self.assertEqual(errors, "", "a traceback")
        self.assertNotIn("Traceback", printed)
        self.assertNotIn("not pushed whole", printed)
        # nothing of the run is left in the board: no item, no commit taken, no commit open
        self.assertEqual((fake.created, fake.commits, fake.open), ([], [], 0))
        self.assertNotIn("push_commit", fake.calls)
        if commit_open:
            self.assertEqual(fake.dropped, 1)
            self.assertIn("the open commit was dropped, nothing was created in the board", lines[0])
        else:
            self.assertEqual(fake.dropped, 0)
            self.assertNotIn("begin_commit", fake.calls)
            self.assertIn("nothing was created in the board", lines[0])
        # up to the refused call the push made the calls of a push that goes through, in their order - and none after it
        made = [call for call in fake.calls if call != "drop_commit"]
        self.assertEqual(made, list(CALLS_AFTER_THE_CONNECT[:CALLS_AFTER_THE_CONNECT.index(at)]) + [at + " REFUSED"])

    def test_a_busy_kicad_at_the_first_request_ends_with_one_sentence_and_exit_5(self):
        """The client library dials inside get_board: a KiCad that answers THAT request 'busy' - or 'not ready', while
        it starts - was reached. Exit code 5 and the busy sentence, not exit code 3 'cannot be reached'."""
        from kipy.errors import ApiError
        from kipy.proto.common import ApiStatusCode
        words = "KiCad is not ready to reply"
        not_ready = ApiError(f"KiCad returned error: {words}", raw_message=words, code=ApiStatusCode.AS_NOT_READY)
        for error, said in ((None, BUSY_WORDS), (not_ready, words)):
            fake = self.refusing("get_board", error=error)
            code, printed, errors = self.through_main(fake)
            self.assertEqual((code, errors), (5, ""), printed)
            lines = printed.strip().splitlines()
            self.assertEqual(len(lines), 1, printed)                                # ONE sentence
            self.assertTrue(lines[0].startswith("not pushed: KiCad is busy - end the tool or close the box, then press "
                                                "the button again"), lines[0])
            self.assertIn(f"(KiCad said at the open board: '{said}'; nothing was created in the board)", lines[0])
            self.assertNotIn("cannot be reached", printed)
            self.assertEqual(fake.calls, ["get_board REFUSED"])                     # no call after it
            self.assertEqual((fake.created, fake.commits, fake.dropped, fake.open), ([], [], 0, 0))

    def test_no_answer_and_no_board_at_the_first_request_stay_exit_3(self):
        """Exit code 3 as before B-602: no answer to the first request (KiCad is not running, or its API is off), and an
        answer that is no 'busy' (no board is open: the client library's own ApiError)."""
        from kipy.errors import ApiError
        from kipy.errors import ConnectionError as NoAnswer
        for error, said in ((NoAnswer("Failed to connect to KiCad: Connection refused"), "Failed to connect to KiCad"),
                            (ApiError("Expected to be able to retrieve at least one board"), "at least one board")):
            fake = self.refusing("get_board", error=error)
            code, printed, errors = self.through_main(fake)
            self.assertEqual((code, errors), (3, ""), printed)
            self.assertEqual(len(printed.strip().splitlines()), 1, printed)
            self.assertTrue(printed.startswith("not pushed: KiCad's API cannot be reached ("), printed)
            self.assertIn(said, printed)
            self.assertIn("'Enable KiCad API' on?", printed)
            self.assertEqual(fake.calls, ["get_board REFUSED"])
            self.assertEqual((fake.created, fake.commits, fake.dropped, fake.open), ([], [], 0, 0))

    def test_a_busy_kicad_at_the_project_ends_with_one_sentence_and_exit_5(self):
        self.busy_at("get_project", "the project of the open board", commit_open=False)

    def test_a_busy_kicad_at_the_name_ends_with_one_sentence_and_exit_5(self):
        self.busy_at("name", "the name of the open board", commit_open=False)

    def test_a_busy_kicad_at_the_tracks_ends_with_one_sentence_and_exit_5(self):
        self.busy_at("get_tracks", "the tracks of the open board", commit_open=False)

    def test_a_busy_kicad_at_the_vias_ends_with_one_sentence_and_exit_5(self):
        self.busy_at("get_vias", "the vias of the open board", commit_open=False)

    def test_a_busy_kicad_at_the_nets_ends_with_one_sentence_and_exit_5(self):
        self.busy_at("get_nets", "the nets of the open board", commit_open=False)

    def test_a_busy_kicad_at_the_start_of_the_commit_ends_with_one_sentence_and_exit_5(self):
        self.busy_at("begin_commit", "the start of the commit", commit_open=False)

    def test_a_busy_kicad_at_the_creation_drops_the_commit_and_ends_with_one_sentence_and_exit_5(self):
        self.busy_at("create_items", "the creation of the tracks and vias", commit_open=True)

    def test_a_busy_kicad_at_the_commit_drops_it_and_ends_with_one_sentence_and_exit_5(self):
        self.busy_at("push_commit", "the commit", commit_open=True)

    def test_a_refused_drop_of_the_open_commit_is_said(self):
        fake = self.refusing("create_items", drop_refused=True)
        code, printed, errors = self.through_main(fake)
        self.assertEqual((code, errors), (5, ""), printed)
        self.assertEqual(len(printed.strip().splitlines()), 1, printed)
        self.assertIn("KiCad did not take the drop of the open commit either", printed)
        self.assertIn("one Undo in KiCad takes back what a push created", printed)
        self.assertEqual((fake.created, fake.commits), ([], []))
        self.assertIn("drop_commit REFUSED", fake.calls)

    def test_a_connection_lost_after_the_connect_is_exit_3_with_its_own_sentence(self):
        fake = self.refusing("get_tracks", error=lost())
        code, printed, errors = self.through_main(fake)
        self.assertEqual((code, errors), (3, ""), printed)
        self.assertEqual(len(printed.strip().splitlines()), 1, printed)
        self.assertTrue(printed.startswith("not pushed: KiCad stopped answering at the tracks of the open board"), printed)
        self.assertIn("nothing was created in the board", printed)
        self.assertEqual((fake.created, fake.commits, fake.dropped), ([], [], 0))
        # between the start of the commit and its end: the commit is dropped
        fake = self.refusing("create_items", error=lost())
        code, printed, errors = self.through_main(fake)
        self.assertEqual((code, errors), (3, ""), printed)
        self.assertIn("KiCad stopped answering at the creation of the tracks and vias", printed)
        self.assertIn("the open commit was dropped", printed)
        self.assertEqual((fake.created, fake.commits, fake.dropped, fake.open), ([], [], 1, 0))
        # no answer to the commit itself: nobody can know whether KiCad took it - the sentence says to look, no drop follows
        fake = self.refusing("push_commit", error=lost())
        code, printed, errors = self.through_main(fake)
        self.assertEqual((code, errors), (3, ""), printed)
        self.assertEqual(len(printed.strip().splitlines()), 1, printed)
        self.assertTrue(printed.startswith("KiCad stopped answering while it took the commit"), printed)
        self.assertIn("LOOK AT THE BOARD", printed)
        self.assertEqual((fake.commits, fake.dropped), ([], 0))

    def test_anything_else_stays_exit_4_and_the_open_commit_is_dropped(self):
        for at in ("create_items", "push_commit"):
            fake = self.refusing(at, error=RuntimeError("an answer this code does not know"))
            code, printed, errors = self.through_main(fake)
            self.assertEqual(code, 4, printed)
            self.assertIn("not pushed (or not pushed whole): RuntimeError", printed)
            self.assertIn("Traceback", errors)                     # a bug stays visible
            self.assertEqual((fake.created, fake.commits, fake.dropped, fake.open), ([], [], 1, 0), at)

    def test_a_push_that_goes_through_makes_the_calls_it_made_before_in_their_order(self):
        fake = self.refusing("no call at all")
        code, printed, errors = self.through_main(fake)
        self.assertEqual((code, errors), (0, ""), printed)
        self.assertEqual(fake.calls, list(CALLS_AFTER_THE_CONNECT))
        self.assertEqual((len(fake.commits), fake.dropped, fake.open), (1, 0, 0))
        wanted = push_module.plan(self.run_folder)
        self.assertEqual(len(fake.created), len(wanted["tracks"]) + len(wanted["vias"]))
        self.assertEqual(len(printed.strip().splitlines()), 1, printed)
        self.assertIn("one Undo in KiCad takes them back; press B to refill the zones", printed)

    def every_item_is_the_files(self, run_folder, board):
        """Push `run_folder` onto a stand-in for `board` and compare EVERY created track and via with the result board's own
        text, in nanometres -> how many of those values the client library's from_mm() would cut."""
        source = Board.load(board)
        fake = StandIn(board, len(source.tracks) + len(source.vias), source.nets())
        push_module.push(run_folder, kicad=fake)
        wanted = push_module.plan(run_folder)
        in_the_file, cut = file_nanometres(wanted["result"])
        tracks, vias = fake.created[:len(wanted["tracks"])], fake.created[len(wanted["tracks"]):]
        self.assertEqual((len(tracks), len(vias), len(fake.commits)), (len(wanted["tracks"]), len(wanted["vias"]), 1))
        self.assertGreater(len(tracks), 5)
        self.assertEqual([(made.start.x, made.start.y, made.end.x, made.end.y, made.width) for made in tracks],
                         [in_the_file[item["uuid"]] for item in wanted["tracks"]])
        self.assertEqual([(made.position.x, made.position.y, made.diameter, made.drill_diameter) for made in vias],
                         [in_the_file[item["uuid"]] for item in wanted["vias"]])
        self.assertEqual([made.net.name for made in fake.created], [item["net"] for item in wanted["tracks"] + wanted["vias"]])
        return sum(cut[item["uuid"]] for item in wanted["tracks"] + wanted["vias"])

    def test_every_created_item_has_the_nanometres_of_the_result_board(self):
        """B-602 (8), found by CHECKER-B's measurement: the client library's from_mm() CUTS - 133.45 mm became 133449999 nm.
        EVERY created track and via has the result board's own values, read from its text with exact decimal arithmetic:
        on the class's run, on a run of synth_led_6layer (it held two tracks at x = 133.45 when this was written) and on
        a plan of values that the cut is known to lose a nanometre on."""
        with self.subTest("the run of synth_led_2layer"):
            self.every_item_is_the_files(self.run_folder, self.board)
        with self.subTest("a run of synth_led_6layer"):
            if not BOARD6.is_file():
                self.skipTest("the benchmark board synth_led_6layer is not there")
            folder = self.folder / "six"
            (folder / "in").mkdir(parents=True, exist_ok=True)
            for path in BOARD6.parent.iterdir():
                if path.is_file():
                    shutil.copyfile(path, folder / "in" / path.name)
            routed = subprocess.run([str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "pcbx", "route", str(folder / "in" / BOARD6.name),
                                     "--out", str(folder / "out")], cwd=str(ROOT), capture_output=True, text=True, timeout=900)
            self.assertIn(routed.returncode, (0, 1), routed.stdout[-800:])
            would_be_cut = self.every_item_is_the_files(folder / "out", folder / "in" / BOARD6.name)
            print(f"synth_led_6layer: {would_be_cut} of this run's values would lose a nanometre by a cut", file=sys.stderr)
        with self.subTest("a plan of values the cut loses a nanometre on"):
            lost = (133.45, 64.1, 64.35, 64.6, 2.01, 2.03, 2.05)             # 133.45 * 1e6 is 133449999.99999999 as a float
            self.assertTrue(all(int(value * 1_000_000) == round(value * 1_000_000) - 1 for value in lost))
            wanted = push_module.plan(self.run_folder)
            first = wanted["tracks"][0]
            made_up = dict(wanted, input_sha256="",
                           tracks=[{"net": first["net"], "layer": first["layer"], "start": [133.45, 64.1], "end": [64.35, 64.6],
                                    "width": 2.01, "locked": False, "uuid": "a made-up track"}],
                           vias=[{"net": first["net"], "at": [133.45, 64.1], "size": 2.03, "drill": 2.05, "locked": False,
                                  "uuid": "a made-up via"}])
            fake = self.stand_in()
            with mock.patch.object(push_module, "plan", lambda run_folder: made_up):
                done = push_module.push(self.run_folder, kicad=fake)
            self.assertEqual((done["tracks"], done["vias"], len(fake.commits)), (1, 1, 1))
            track, via = fake.created
            self.assertEqual((track.start.x, track.start.y, track.end.x, track.end.y, track.width),
                             (133450000, 64100000, 64350000, 64600000, 2010000))
            self.assertEqual((via.position.x, via.position.y, via.diameter, via.drill_diameter),
                             (133450000, 64100000, 2030000, 2050000))

    def test_a_dry_run_from_the_command_line_asks_no_kicad(self):
        environment = {**os.environ, "PYTHONPATH": str(ENGINE_ROOT)}
        python = str(ROOT / ".venv" / "Scripts" / "python.exe")
        done = subprocess.run([python, "-m", "pcbx.plugin.push", str(self.run_folder), "--dry-run"], cwd=str(ENGINE_ROOT), env=environment,
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("would be created (dry run: KiCad was not asked", done.stdout)
        moved = self.folder / "moved_cli"
        shutil.copytree(self.run_folder, moved)
        record = json.loads((moved / "run.json").read_text(encoding="utf-8"))
        record["moved_parts"] = ["R1"]
        (moved / "run.json").write_text(json.dumps(record), encoding="utf-8")
        refused = subprocess.run([python, "-m", "pcbx.plugin.push", str(moved), "--dry-run"], cwd=str(ENGINE_ROOT), env=environment,
                                 capture_output=True, text=True, timeout=120)
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("not pushed: the run moved 1 parts", refused.stdout)
        usage = subprocess.run([python, "-m", "pcbx.plugin.push"], cwd=str(ENGINE_ROOT), env=environment, capture_output=True, text=True,
                               timeout=120)
        self.assertEqual(usage.returncode, 2)


if __name__ == "__main__":
    unittest.main()
