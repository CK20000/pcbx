"""
C-604 (F6-4) - ONE JSON document on stdout for EVERY command of pcbx, on failure too.

  * every command of v1 - rules, route, place, all, check - runs as a process of its own on a small board (the
    synthetic LED board of the benchmark, two layers) with the switch V2-JSON-STDOUT on: what the process leaves on
    its stdout is exactly one line, one JSON document with the keys of pcbx.envelope; its `exit_code` is the
    process's; its `result` names the run folder and carries the run's record as run.json holds it (the uuid lists
    of the new items as counts); v1's own lines stand on stderr; the run folder is the one v1 writes;
  * on failure too: a file that is not there (every command, as a process), a command line that cannot be read, a
    board without an outline (`place`, `all`: the owner's sentence is the error's message and still the first line
    on stderr), a result with open connections, a result the gate refuses, a stage that cannot use the input and a
    bug in a stage (the stand-in stages of pcbx/tests/test_cli.py), a checker that cannot run or breaks;
  * every command of v2's groups that is in this build (cli.GROUPS: area, power, ...) leaves one document as well -
    on the small board and on a file that is not there; a group that is not in this build is a usage error, in a
    document;
  * with the switch off the five commands print what v1.0.0 printed;
  * the exit codes are documented where a caller looks: the module texts of pcbx.cli and pcbx.envelope;
  * the plugin's window shows what pcbx printed for a reader, not the document.

Needs KiCad (every run's start asks for it; `check` runs its DRC). The classes CheckDocument, CommandLines and
PluginWindow need none and start nothing.
"""
import argparse
import concurrent.futures
import importlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from pcbx import cli, envelope, kicad, run as run_module
from pcbx.run import InputError
from pcbx.tests import test_cli as v1_cli, test_no_outline as v1_outline

ROOT = Path(__file__).resolve().parents[2]
SMALL = ROOT / "bench" / "boards" / "synth_led_2layer"      # a stage folder each: route/ (placed), place/ (not placed)
STEM = "synth_led_2layer"
TMP = ROOT / "tmp" / "builder"
LIMIT_S = 120                                               # --time-limit of route, place and all on the small board
SENTENCE = "draw a closed board outline on Edge.Cuts first"         # the owner's, word for word
ERROR_OF = {1: "open", 2: "input", 3: "refused", 4: "bug", 5: "no_outline"}


def tried(switch: bool = True) -> str:
    """PCBX_TRY for a test: what this process tries already, with V2-JSON-STDOUT (or without it)."""
    names = [name.strip() for name in os.environ.get("PCBX_TRY", "").split(",") if name.strip() and name.strip() != cli.JSON_SWITCH]
    return ",".join(names + ([cli.JSON_SWITCH] if switch else []))


def pcbx_process(argv, timeout: float = 900):
    """`python -m pcbx ...` as a process of its own, the switch on -> (exit code, stdout as bytes, stderr as text)."""
    done = subprocess.run([sys.executable, "-m", "pcbx", *[str(a) for a in argv]], cwd=str(ROOT),
                          env=dict(os.environ, PCBX_TRY=tried()), stdin=subprocess.DEVNULL, capture_output=True,
                          timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return done.returncode, done.stdout, done.stderr.decode("utf-8", errors="replace")


def in_process(argv, switch: bool = True):
    """cli.main(argv) in this process -> (exit code, stdout, stderr); ("left", code) where it left by itself."""
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, {"PCBX_TRY": tried(switch)}), redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main([str(a) for a in argv])
        except SystemExit as leave:
            code = ("left", leave.code)
    return code, out.getvalue(), err.getvalue()


def one_document(case: unittest.TestCase, stdout, code=None) -> dict:
    """THE document: stdout must be exactly one line of JSON with the keys of the contract, and nothing else."""
    text = stdout.decode("utf-8") if isinstance(stdout, bytes) else stdout
    case.assertTrue(text.endswith("\n"), f"stdout does not end with a line end: {text[-300:]!r}")
    lines = text.splitlines()
    case.assertEqual(len(lines), 1, f"stdout holds {len(lines)} lines, not ONE document: {text[:600]!r}")
    document = json.loads(lines[0])
    case.assertEqual(tuple(document), envelope.KEYS)
    case.assertIs(document["ok"], document["exit_code"] == 0)
    if code is not None:
        case.assertEqual(document["exit_code"], code, "the document's exit code is not the command's")
    return document


def counted(record: dict) -> dict:
    """run.json's record as the document carries it: the uuid lists of the new items as counts."""
    return dict(record, new_items={kind: len(uuids) for kind, uuids in record["new_items"].items()})


def group_commands() -> dict:
    """{group: [its sub-commands]} for the groups of cli.GROUPS that are in this build."""
    found = {}
    for name, module_name in cli.GROUPS.items():
        try:
            module = importlib.import_module(module_name)
        except ModuleNotFoundError:
            continue
        commands = argparse.ArgumentParser(prog="pcbx").add_subparsers(dest="command")
        module.add_parser(commands)
        below = [action for action in commands.choices[name]._actions if isinstance(action, argparse._SubParsersAction)]
        found[name] = sorted(below[0].choices) if below else []
    return found


# =================================================================================== every command, as a process
class EveryCommandOnASmallBoard(unittest.TestCase):
    """The acceptance of C-604: each of v1's five commands as a process of its own, on a small board."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        cls.tmp = TMP / f"test_cli_json_{uuid.uuid4().hex[:8]}"
        cls.tmp.mkdir(parents=True)
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.boards = {}
        for command, stage in (("rules", "route"), ("route", "route"), ("place", "place"), ("all", "place")):
            shutil.copytree(SMALL / stage, cls.tmp / command / "in")
            cls.boards[command] = cls.tmp / command / "in" / f"{STEM}.kicad_pcb"
        cls.before = {command: v1_cli.sha(board) for command, board in cls.boards.items()}

        def one(command):
            argv = [command, cls.boards[command], "--out", cls.tmp / command / "out", "--no-images"]
            return command, pcbx_process(argv + ([] if command == "rules" else ["--time-limit", LIMIT_S]))

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:      # four runs side by side: four folders
            cls.ran = dict(pool.map(one, list(cls.boards)))
        # `check` judges the board `route` left (its input where it left none), in a folder of its own and WITHOUT --out
        routed = cls.tmp / "route" / "out" / f"{STEM}.kicad_pcb"
        source = routed.parent if routed.is_file() else cls.boards["route"].parent
        (cls.tmp / "check" / "in").mkdir(parents=True)
        for path in source.glob(f"{STEM}.kicad_*"):
            shutil.copyfile(path, cls.tmp / "check" / "in" / path.name)
        cls.boards["check"] = cls.tmp / "check" / "in" / f"{STEM}.kicad_pcb"
        cls.before["check"] = v1_cli.sha(cls.boards["check"])
        cls.ran["check"] = pcbx_process(["check", cls.boards["check"]])

    def a_run(self, command: str, codes) -> dict:
        """What every run command must leave: the one document, in step with the run folder v1 writes."""
        code, stdout, stderr = self.ran[command]
        document = one_document(self, stdout, code)
        self.assertIn(code, codes, stderr[-1500:])
        self.assertEqual(document["command"], command)
        self.assertEqual([entry["code"] for entry in document["errors"]], [ERROR_OF[code]] if code else [])
        out = (self.tmp / command / "out").resolve()
        result = document["result"]
        written = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual((Path(result["out"]), Path(result["run_json"])), (out, out / "run.json"))
        self.assertEqual(result["run"], counted(written))                       # the record, as run.json holds it
        self.assertEqual((written["command"], written["exit_code"]), (command, code))
        if written["result"]:
            self.assertEqual(Path(result["board"]), out / written["result"])
            self.assertTrue(Path(result["board"]).is_file())
        else:
            self.assertIsNone(result["board"])
        self.assertIn(f"pcbx {command}: ", stderr)                              # v1's own line: on stderr now
        self.assertEqual(v1_cli.sha(self.boards[command]), self.before[command])        # the input is never written
        for name in ("log.txt", "report.md", "deviations.csv", "open_nets.csv"):
            self.assertTrue((out / name).is_file(), name)                       # logs go to files
        return document

    def test_rules(self):
        document = self.a_run("rules", (0,))
        self.assertTrue(document["ok"])
        self.assertTrue(Path(document["result"]["board"]).is_file())
        self.assertEqual(document["result"]["run"]["new_items"], {"tracks": 0, "vias": 0, "zones": 0})     # rules lays no copper

    def test_route(self):
        document = self.a_run("route", (0, 1))
        run = document["result"]["run"]
        self.assertGreater(run["new_items"]["tracks"], 0)                       # a count, not a list of uuids
        self.assertIsInstance(run["connections_total"], int)
        if document["exit_code"] == 1:
            self.assertEqual(document["errors"][0]["connections_open"], run["connections_open"])

    def test_place(self):
        document = self.a_run("place", (0, 1, 3))
        self.assertEqual(document["result"]["run"]["command"], "place")

    def test_all(self):
        document = self.a_run("all", (0, 1, 3))
        self.assertEqual(document["result"]["run"]["command"], "all")

    def test_check(self):
        code, stdout, stderr = self.ran["check"]
        document = one_document(self, stdout, code)
        self.assertIn(code, (0, 1), stderr[-1500:])
        self.assertEqual(document["command"], "check")
        result = document["result"]
        out = Path(result["out"])
        self.assertEqual(out.parent, (self.tmp / "check" / "in" / "pcbx_out").resolve())    # the checker's own default folder
        self.assertRegex(out.name, r"^check_\d{8}_\d{6}$")
        self.assertEqual([path.name for path in out.parent.iterdir()], [out.name])           # ... and no second one
        written = json.loads(Path(result["check_json"]).read_text(encoding="utf-8"))
        self.assertEqual(Path(result["check_json"]), out / "check.json")
        self.assertEqual(result["totals"], written["totals"])
        self.assertEqual([(entry["id"], entry["items"], entry["passed"]) for entry in result["checks"]],
                         [(entry["id"], len(entry["items"]), sum(1 for item in entry["items"] if item.get("pass") is True))
                          for entry in written["checks"]])
        self.assertGreater(len(result["checks"]), 5)                            # the engineering checks, each with its counts
        self.assertEqual(result["kicad"]["errors"], written["kicad"]["errors"])
        self.assertEqual([entry["code"] for entry in document["errors"]], ["open"] if code else [])
        self.assertIn(f"TOTAL   {written['totals']['passed']}/{written['totals']['items']}", stderr)    # the checker's counts: stderr
        self.assertEqual(v1_cli.sha(self.boards["check"]), self.before["check"])

    def test_a_file_that_is_not_there_is_a_document_from_every_command(self):
        for command in cli.COMMANDS:
            with self.subTest(command=command):
                code, stdout, stderr = pcbx_process([command, self.tmp / "nothing_here.kicad_pro"])
                document = one_document(self, stdout, code)
                self.assertEqual((code, document["command"], document["result"]), (2, command, None), stderr)
                (error,) = document["errors"]
                self.assertEqual(error["code"], "input")
                self.assertIn("nothing_here", error["message"])
                self.assertNotIn("Traceback", stderr)
                self.assertEqual(stderr.strip().splitlines()[-1], f"pcbx {command}: {error['message']}")       # v1's one line
        self.assertFalse((self.tmp / "pcbx_out").exists())                      # no run folder was made


# =================================================================================== the stand-in stages of test_cli
class EveryExitCode(v1_cli.CliCase):
    """Each exit code a run can end with, by the stand-in stages of pcbx/tests/test_cli.py (the judge: KiCad's DRC)."""

    def call(self, stage, argv):
        with mock.patch.dict(os.environ, {"PCBX_TRY": tried()}):
            return super().call(stage, argv)

    def test_exit_0_the_record_with_the_new_items_counted_and_v1_s_line_on_stderr(self):
        pro = self.project(v1_cli.STRIPPED)
        out = self.tmp / "out0"
        code, stdout, stderr = self.call(v1_cli.stage_routes_everything, ["route", pro, "--out", out, "--seed", "7"])
        document = one_document(self, stdout, code)
        self.assertEqual((code, document["command"], document["warnings"], document["errors"]), (0, "route", [], []), stderr)
        self.assertIn("pcbx route: 20 connections, 0 open;", stderr)             # what v1 printed on stdout
        written = json.loads((out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(written["new_items"]["tracks"], ["11111111-2222-3333-4444-555555555555"])     # the file keeps the uuids
        result = document["result"]
        self.assertEqual(result["run"], dict(written, new_items={"tracks": 1, "vias": 0, "zones": 0}))
        self.assertEqual((Path(result["out"]), Path(result["run_json"]), Path(result["board"])),
                         (out.resolve(), out.resolve() / "run.json", out.resolve() / f"{v1_cli.STEM}.kicad_pcb"))
        self.assertEqual(v1_cli.sha(result["board"]), v1_cli.sha(v1_cli.ROUTED / f"{v1_cli.STEM}.kicad_pcb"))

    def test_exit_1_open_connections(self):
        pro = self.project(v1_cli.STRIPPED)
        code, stdout, stderr = self.call(v1_cli.stage_leaves_all_open, ["route", pro, "--out", self.tmp / "out1", "--no-images"])
        document = one_document(self, stdout, code)
        self.assertEqual(code, 1, stderr)
        (error,) = document["errors"]
        self.assertEqual((error["code"], error["connections_open"], error["nets"]), ("open", 14, 8))
        self.assertIn("14 of 20 connections are open, on 8 nets", error["message"])
        self.assertTrue(Path(document["result"]["board"]).is_file())            # a result: the best state reached
        self.assertEqual(len(document["result"]["run"]["nets_open"]), 8)

    def test_exit_2_a_stage_that_cannot_use_the_input_and_a_command_line_that_cannot_be_used(self):
        pro = self.project(v1_cli.STRIPPED)
        code, stdout, stderr = self.call(v1_cli.stage_rejects_the_input, ["route", pro, "--out", self.tmp / "out2"])
        document = one_document(self, stdout, code)
        self.assertEqual(code, 2)
        self.assertEqual(document["errors"], [{"code": "input", "message": "the board has no outline"}])
        self.assertEqual(stderr.strip().splitlines()[-1], "pcbx route: the board has no outline")       # v1's line
        self.assertNotIn("Traceback", stderr)
        self.assertEqual(document["result"]["run"]["exit_code"], 2)             # the run had started: its record is there
        self.assertIsNone(document["result"]["board"])
        for argv, said in ((["route", pro, "--time-limit", "0"], "--time-limit must be above 0 seconds"),
                           (["route", pro, "--out", pro.parent], "--out may not be the project folder")):
            code, stdout, stderr = self.call(v1_cli.stage_routes_everything, argv)
            document = one_document(self, stdout, code)
            self.assertEqual((code, document["result"], document["errors"][0]["code"]), (2, None, "input"), argv)
            self.assertIn(said, document["errors"][0]["message"])
            self.assertEqual(len(stderr.strip().splitlines()), 1, stderr)       # one line, no traceback: as in v1

    def test_exit_3_refused_by_the_gate(self):
        pro = self.project(v1_cli.ROUTED)
        out = self.tmp / "out3"
        code, stdout, stderr = self.call(v1_cli.stage_strips_the_board, ["route", pro, "--out", out])
        document = one_document(self, stdout, code)
        self.assertEqual(code, 3, stderr)
        (error,) = document["errors"]
        self.assertEqual((error["code"], error["rules"]), ("refused", ["HR-OUT-02"]))
        self.assertIn("refused by the hard-rule gate", error["message"])
        self.assertIsNone(document["result"]["board"])                          # no result board
        self.assertEqual(document["result"]["run"]["exit_code"], 3)
        self.assertTrue((out / "REFUSED.md").is_file())

    def test_exit_4_a_bug_in_a_stage(self):
        pro = self.project(v1_cli.STRIPPED)
        out = self.tmp / "out4"
        code, stdout, stderr = self.call(v1_cli.stage_crashes, ["route", pro, "--out", out, "--no-images"])
        document = one_document(self, stdout, code)
        self.assertEqual(code, 4)
        self.assertEqual(document["errors"], [{"code": "bug", "message": "ZeroDivisionError: stand-in stage"}])
        self.assertIn("Traceback", stderr)                                      # the traceback: stderr, and error.txt
        self.assertNotIn("Traceback", stdout)
        self.assertNotIn("traceback", document["result"]["run"])
        self.assertEqual((document["result"]["run"]["exit_code"], document["result"]["board"]), (4, None))
        self.assertIn("ZeroDivisionError", (out / "error.txt").read_text(encoding="utf-8"))

    def test_with_the_switch_off_the_command_prints_what_v1_printed(self):
        nothing_kept = self.tmp / "improvements.yaml"
        nothing_kept.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
        pro = self.project(v1_cli.STRIPPED)
        with mock.patch.dict(os.environ, {"PCBX_IMPROVEMENTS_FILE": str(nothing_kept), "PCBX_TRY": tried(False)}):
            self.assertFalse(cli.json_on())
            code, stdout, _stderr = v1_cli.CliCase.call(self, v1_cli.stage_routes_everything,
                                                        ["route", pro, "--out", self.tmp / "v1", "--no-images"])
        self.assertEqual(code, 0)
        self.assertRegex(stdout, r"\Apcbx route: 20 connections, 0 open; .*exit 0 -> .*\n\Z")       # v1.0.0's one line


class ABoardWithoutAnOutline(v1_outline.TmpCase):
    def test_place_and_all_stop_with_the_owner_s_sentence_in_the_document(self):
        for command in ("place", "all"):
            with self.subTest(command=command):
                board_file = v1_outline.fixture_with(self.tmp / command / "project", v1_outline.INPUTS["no_item"])
                with mock.patch.dict(os.environ, {"PCBX_TRY": tried()}):
                    code, stdout, stderr = self.call([command, board_file.with_suffix(".kicad_pro"),
                                                      "--out", self.tmp / command / "out", "--no-images"])
                document = one_document(self, stdout, code)
                self.assertEqual(code, 5, stderr)
                (error,) = document["errors"]
                self.assertEqual((error["code"], error["message"]), ("no_outline", SENTENCE))
                self.assertEqual(stderr.splitlines()[0], SENTENCE)              # still the FIRST line printed
                self.assertEqual(len(stderr.splitlines()), 2, stderr)
                found = document["result"]["run"]["no_outline"]
                self.assertEqual((found["found"], found["message"], error["detail"]), ("no_item", SENTENCE, found["detail"]))
                self.assertIsNone(document["result"]["board"])                  # nothing was placed


# =================================================================================== the command line itself (no KiCad)
class CommandLines(unittest.TestCase):
    def test_a_command_line_that_cannot_be_read_is_a_usage_error_in_a_document(self):
        for argv, command, said in ((["route"], "route", "the following arguments are required"),
                                    (["route", "x.kicad_pro", "--time-limit", "soon"], "route", "invalid float value: 'soon'"),
                                    (["check", "x.kicad_pcb", "--no-such-flag"], "check", "unrecognized arguments: --no-such-flag"),
                                    (["frobnicate", "x.kicad_pro"], "pcbx", "invalid choice: 'frobnicate'"),
                                    ([], "pcbx", "the following arguments are required: rules|route|place|all|check")):
            with self.subTest(argv=argv):
                code, stdout, stderr = in_process(argv)
                document = one_document(self, stdout, code)
                self.assertEqual((code, document["command"], document["result"]), (2, command, None))
                (error,) = document["errors"]
                self.assertEqual(error["code"], "usage")
                self.assertIn(said, error["message"])
                self.assertIn("usage: pcbx", stderr)                            # the usage text: stderr

    def test_help_and_the_version_print_their_text_as_ever(self):
        code, stdout, _stderr = in_process(["--help"])
        self.assertEqual(code, ("left", 0))
        self.assertIn("usage: pcbx", stdout)
        code, stdout, _stderr = in_process(["route", "--help"])
        self.assertEqual(code, ("left", 0))
        self.assertIn("--time-limit", stdout)
        code, stdout, _stderr = in_process(["--version"])
        self.assertEqual(code, ("left", 0))
        self.assertRegex(stdout.strip(), r"^pcbx \d+\.\d+")

    def test_the_top_help_names_the_six_groups_of_v2_and_every_group_answers_its_own_help(self):
        """C-752: `pcbx --help` lists v1's five commands AND every group of cli.GROUPS, a line each, and says how a
        group's own help is asked; `pcbx <group> --help` prints that group's text and leaves with 0. The usage line and
        the five commands read as ever."""
        self.assertEqual(sorted(cli.GROUP_SAID), sorted(cli.GROUPS), "a group without its line in the top help")
        for line in cli.groups_said().splitlines():
            self.assertLessEqual(len(line), 78, line)
        for switch in (True, False):                                            # with the one document for v1's five, and without
            with self.subTest(json_switch=switch):
                code, stdout, stderr = in_process(["--help"], switch=switch)
                self.assertEqual((code, stderr), (("left", 0), ""))
                lines = stdout.splitlines()
                self.assertEqual(lines[0], "usage: pcbx [-h] [--version] rules|route|place|all|check ...")
                for command in cli.COMMANDS:
                    self.assertRegex(stdout, rf"(?m)^    {command}\s+\S")           # v1's five, each with its line
                head = next(index for index, line in enumerate(lines) if line.startswith(cli.GROUPS_HEAD))
                self.assertGreater(head, max(index for index, line in enumerate(lines) if line.lstrip().startswith("--version")),
                                   "the groups stand under the commands and the options")
                self.assertEqual(lines[head:], cli.groups_said().splitlines(), "the paragraph of the groups, as it is written")
                self.assertIn("`pcbx <group> --help`", lines[head + 1])
                named = [line.split()[0] for line in lines[head:] if line.startswith("  ")]
                self.assertEqual(named, list(cli.GROUPS), "every group of GROUPS, in its order, a line each")
        with mock.patch.dict(cli.GROUPS, {"later": "pcbx.later.cli"}):          # a group added to GROUPS alone is named too
            self.assertIn("  later   a command group of pcbx v2", cli.groups_said().splitlines())
        for name in cli.GROUPS:
            with self.subTest(group=name):
                code, stdout, stderr = in_process([name, "--help"])
                self.assertEqual((code, stderr), (("left", 0), ""))
                self.assertTrue(stdout.startswith(f"usage: pcbx {name} "), stdout[:80])

    def test_the_run_commands_never_ask_for_a_group_and_an_input_error_is_one_line_and_one_document(self):
        with mock.patch.object(cli, "_group", side_effect=AssertionError("a group was asked")) as asked, \
                mock.patch.object(cli, "run_command", side_effect=InputError("no such project")) as ran:
            for command in ("rules", "route", "place", "all"):
                code, stdout, stderr = in_process([command, "nowhere.kicad_pro"])
                document = one_document(self, stdout, code)
                self.assertEqual((code, document["command"], document["errors"]),
                                 (2, command, [{"code": "input", "message": "no such project"}]))
                self.assertEqual(stderr, f"pcbx {command}: no such project\n")   # v1's line, v1's exit code
        asked.assert_not_called()
        self.assertEqual(ran.call_count, 4)

    def test_a_group_that_is_not_in_this_build_is_a_usage_error_in_a_document(self):
        with mock.patch.dict(cli.GROUPS, {"nogroup": "pcbx.nogroup.cli"}):
            code, stdout, stderr = in_process(["nogroup", "blocks", "x.kicad_pro"])
        document = one_document(self, stdout, code)
        self.assertEqual((code, document["command"], document["errors"][0]["code"]), (2, "pcbx", "usage"))
        self.assertIn("invalid choice: 'nogroup'", document["errors"][0]["message"])
        self.assertIn("usage: pcbx", stderr)

    def test_the_switch_is_read_and_never_counted_as_met_by_the_engine(self):
        from pcbx import improve
        nothing_kept = TMP / f"test_cli_json_{uuid.uuid4().hex[:8]}.yaml"
        nothing_kept.parent.mkdir(parents=True, exist_ok=True)
        nothing_kept.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
        self.addCleanup(nothing_kept.unlink)
        met = improve.used()
        with mock.patch.dict(os.environ, {"PCBX_IMPROVEMENTS_FILE": str(nothing_kept)}):
            with mock.patch.dict(os.environ, {"PCBX_TRY": tried(False)}):
                self.assertFalse(cli.json_on())                                 # not kept, not tried: v1's lines
            with mock.patch.dict(os.environ, {"PCBX_TRY": tried()}):
                self.assertTrue(cli.json_on())                                  # tried
            nothing_kept.write_text(f"kept: [{cli.JSON_SWITCH}]\nreverted: []\noverrides: {{}}\n", encoding="utf-8")
            improve.reload()
            with mock.patch.dict(os.environ, {"PCBX_TRY": tried(False)}):
                self.assertTrue(cli.json_on())                                  # kept
        self.assertEqual(improve.used(), met)                                   # `used` is the engine's: asking here adds nothing
        with mock.patch.object(cli.improve, "active", side_effect=ValueError("improvements.yaml is no YAML")):
            self.assertFalse(cli.json_on())                                     # a file that cannot be read turns nothing on

    def test_the_exit_codes_are_documented_where_a_caller_looks(self):
        self.assertEqual(envelope.EXIT_OF, {"open": 1, "input": 2, "usage": 2, "refused": 3, "bug": 4, "no_outline": 5})
        self.assertEqual((run_module.EXIT_OK, run_module.EXIT_OPEN, run_module.EXIT_INPUT, run_module.EXIT_REFUSED,
                          run_module.EXIT_BUG, run_module.EXIT_NO_OUTLINE), (0, 1, 2, 3, 4, 5))
        for text in (cli.__doc__, envelope.__doc__):
            for word in envelope.EXIT_OF:
                self.assertIn(f'"{word}"', text)
        self.assertIn("Exit codes: 0 done, nothing open, gate passed; 1 done with open connections or failed checks; 2 the input",
                      " ".join(cli.__doc__.split()))
        self.assertIn(cli.JSON_SWITCH, cli.__doc__)


class EveryGroupCommand(unittest.TestCase):
    """The commands of v2's groups that are in this build: one document each, whatever they are given."""

    def setUp(self):
        self.tmp = TMP / f"test_cli_json_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_on_the_small_board_and_on_a_file_that_is_not_there(self):
        groups = group_commands()
        shutil.copytree(SMALL / "place", self.tmp / "in")
        board = self.tmp / "in" / f"{STEM}.kicad_pcb"
        before = v1_cli.sha(board)
        ran = 0
        for target in (board, self.tmp / "nothing_here.kicad_pro"):
            for group, names in sorted(groups.items()):
                for name in names or [""]:
                    with self.subTest(command=f"{group} {name}".strip(), target=target.name):
                        code, stdout, _stderr = in_process([group] + ([name] if name else []) + [target])
                        document = one_document(self, stdout, code)
                        self.assertEqual(document["command"].split()[0], group)
                        if target != board:
                            self.assertFalse(document["ok"])                    # nothing can be done with no file
                        ran += 1
        self.assertEqual(v1_cli.sha(board), before)
        self.assertEqual(ran, 2 * sum(len(names) or 1 for names in groups.values()))
        for group in ("area", "power"):                                         # in the tree since day 1
            self.assertIn(group, groups)


# =================================================================================== `check` (a stand-in checker)
class CheckDocument(unittest.TestCase):
    """`pcbx check` with a checker that stands in: what the document says of its three ends, and where the folder is."""

    CHECK = {"board": "x.kicad_pcb", "kicad": {"version": "9.0.6", "errors": 2, "unconnected": 1, "parity": "ok", "capped": {}},
             "checks": [{"id": "E1", "name": "current capacity", "items": [{"pass": True}, {"pass": False}, {"pass": True}]},
                        {"id": "E7", "name": "decoupling", "items": []}],
             "hard_rules": [{"id": "HR-OUT-02", "status": "fail", "detail": "3 nets opened"},
                            {"id": "HR-EL-01", "status": "pass"}, {"id": "HR-EL-09", "status": "not_applicable"}],
             "planes": {"findings": ["B.Cu is no whole plane"]}, "totals": {"passed": 2, "items": 3}}

    def setUp(self):
        self.tmp = TMP / f"test_cli_json_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.seen = []

    def check(self, stand_in, argv):
        import pcbx.checker as checker
        with mock.patch.object(checker, "cli_check", stand_in):
            return in_process(["check"] + list(argv))

    def judged(self, code: int, write: bool = True):
        def stand_in(args):
            self.seen.append(args)
            if write:
                Path(args.out).mkdir(parents=True)
                (Path(args.out) / "check.json").write_text(json.dumps(self.CHECK), encoding="utf-8")
            print("TOTAL   2/3")                                               # the checker prints its counts on stdout
            return code
        return stand_in

    def test_failed_items_are_exit_code_1_with_the_counts(self):
        out = self.tmp / "out"
        code, stdout, stderr = self.check(self.judged(1), [self.tmp / "x.kicad_pcb", "--out", out, "--escape"])
        document = one_document(self, stdout, code)
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "TOTAL   2/3\n")                               # what the checker printed: stderr
        self.assertEqual(document["result"], {
            "out": str(out.resolve()), "check_json": str(out.resolve() / "check.json"), "board": "x.kicad_pcb",
            "kicad": {"version": "9.0.6", "errors": 2, "unconnected": 1, "parity": "ok"},
            "checks": [{"id": "E1", "name": "current capacity", "items": 3, "passed": 2},
                       {"id": "E7", "name": "decoupling", "items": 0, "passed": 0}],
            "hard_rules": {"judged": 2, "of": 3, "broken": [{"id": "HR-OUT-02", "detail": "3 nets opened"}]},
            "findings": ["B.Cu is no whole plane"], "totals": {"passed": 2, "items": 3}})
        (error,) = document["errors"]
        self.assertEqual((error["code"], error["hard_rules_broken"]), ("open", ["HR-OUT-02"]))
        self.assertIn("2 of 3 check items passed; hard rules broken: HR-OUT-02", error["message"])
        (args,) = self.seen                                                     # the checker got what v1 hands it
        self.assertEqual((args.board, args.project, args.out, args.escape), (str(self.tmp / "x.kicad_pcb"),) * 2 + (str(out), True))

    def test_a_board_that_passes_is_exit_code_0_and_the_default_folder_is_the_checker_s_own(self):
        project = self.tmp / "proj" / "x.kicad_pro"
        code, stdout, _stderr = self.check(self.judged(0), [project])
        document = one_document(self, stdout, code)
        self.assertEqual((code, document["errors"]), (0, []))
        out = Path(document["result"]["out"])
        self.assertEqual(out.parent, (self.tmp / "proj" / "pcbx_out").resolve())           # <the board's folder>/pcbx_out/check_<stamp>
        self.assertRegex(out.name, r"^check_\d{8}_\d{6}$")
        self.assertEqual(Path(self.seen[0].out).resolve(), out)                 # ... named before the checker ran, and handed to it
        folder = self.tmp / "folder"
        folder.mkdir()
        code, stdout, _stderr = self.check(self.judged(0), [folder])            # a project folder: the folder itself
        self.assertEqual(Path(one_document(self, stdout, code)["result"]["out"]).parent, (folder / "pcbx_out").resolve())

    def test_a_checker_that_cannot_run_says_why_in_the_document(self):
        def cannot(args):
            print("pcbx check: no board file nothing_here.kicad_pcb", file=sys.stderr)
            return 2
        code, stdout, stderr = self.check(cannot, [self.tmp / "nothing_here.kicad_pro"])
        document = one_document(self, stdout, code)
        self.assertEqual((code, document["result"]), (2, None))
        self.assertEqual(document["errors"], [{"code": "input", "message": "no board file nothing_here.kicad_pcb"}])
        self.assertEqual(stderr, "pcbx check: no board file nothing_here.kicad_pcb\n")      # v1's one line, once

        def refuses(args):
            raise InputError("the board is a holdout board")
        code, stdout, stderr = self.check(refuses, [self.tmp / "x.kicad_pcb"])
        self.assertEqual(one_document(self, stdout, code)["errors"], [{"code": "input", "message": "the board is a holdout board"}])
        self.assertEqual(stderr, "pcbx check: the board is a holdout board\n")

    def test_a_checker_that_breaks_or_leaves_no_file_is_a_bug_in_a_document(self):
        def breaks(args):
            raise RuntimeError("the report has no header")
        code, stdout, stderr = self.check(breaks, [self.tmp / "x.kicad_pcb"])
        document = one_document(self, stdout, code)
        self.assertEqual((code, document["errors"]), (4, [{"code": "bug", "message": "RuntimeError: the report has no header"}]))
        self.assertIn("Traceback (most recent call last)", stderr)
        code, stdout, _stderr = self.check(self.judged(0, write=False), [self.tmp / "x.kicad_pcb", "--out", self.tmp / "none"])
        document = one_document(self, stdout, code)
        self.assertEqual((code, document["errors"][0]["code"]), (4, "bug"))
        self.assertIn("left no check.json", document["errors"][0]["message"])
        code, stdout, _stderr = self.check(self.judged(7), [self.tmp / "x.kicad_pcb", "--out", self.tmp / "seven"])
        document = one_document(self, stdout, code)
        self.assertEqual((code, document["errors"][0]["message"]), (4, "the checker ended with exit code 7"))

    def test_a_build_without_a_checker_says_so(self):
        real_import = importlib.import_module

        def no_checker(name):
            if name == "pcbx.checker":
                raise ModuleNotFoundError("No module named 'pcbx.checker'", name="pcbx.checker")
            return real_import(name)
        with mock.patch.object(cli.importlib, "import_module", side_effect=no_checker):
            code, stdout, stderr = in_process(["check", self.tmp / "x.kicad_pcb"])
        document = one_document(self, stdout, code)
        self.assertEqual((code, document["errors"][0]["code"]), (2, "input"))
        self.assertEqual(stderr, "pcbx check: this build of pcbx has no checker yet (pcbx.checker is missing)\n")


# =================================================================================== the plugin's window
class PluginWindow(unittest.TestCase):
    """The log of a run the plugin started holds stdout and stderr together: the window shows a reader's lines."""

    @classmethod
    def setUpClass(cls):
        path = ROOT / "pcbx" / "plugin" / "pcbx_kicad" / "launcher.py"
        spec = importlib.util.spec_from_file_location(f"pcbx_launcher_{uuid.uuid4().hex[:6]}", path)
        cls.launcher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.launcher)

    def test_the_document_is_taken_out_of_what_the_window_shows(self):
        document = envelope.build("route", result={"out": "C:\\runs\\r1", "run": {"nets_open": ["Net-(R1-Pad2)", "+3V3"]}},
                                  errors=[envelope.error("open", "2 of 9 connections are open")])
        line = envelope.dumps(document)
        printed = "pcbx route: 9 connections, 2 open; gate ok; 12.0 s; exit 1 -> C:\\runs\\r1\n"
        for text in (printed + line + "\n", printed + line, line + "\n" + printed):
            shown, found = self.launcher.without_document(text)
            self.assertEqual((shown, found), (printed, document), text)
        for text in ("", printed, printed + '{"ok": true}\n', printed + '{"ok": true, "command": "route"\n',
                     printed + '{"nets": ["a"]}\n'):
            self.assertEqual(self.launcher.without_document(text), (text, None), text)         # no document: as it is

    def test_the_job_s_log_is_what_pcbx_printed_for_a_reader(self):
        folder = TMP / f"test_cli_json_{uuid.uuid4().hex[:8]}"
        folder.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, folder, True)
        log = folder / "pcbx_route.log"
        line = envelope.dumps(envelope.build("route", result={"run": {"new_items": {"tracks": 412}}}))
        printed = "first line\npcbx route: 9 connections, 0 open; gate ok; 3.1 s; exit 0 -> out\n"
        log.write_bytes((printed + line + "\n").encode("utf-8"))
        job = self.launcher.Job("route", str(folder / "b.kicad_pcb"), str(ROOT), str(folder / "out"), None, str(log), ["python"])
        self.assertEqual(job.log(0), printed)
        self.assertEqual(job.log(12), printed[-12:])                            # the tail is cut AFTER the document is taken out
        self.assertNotIn('"ok"', job.log())


if __name__ == "__main__":
    unittest.main()
