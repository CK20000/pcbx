"""
C-007 (F6-4, first part) - the ONE JSON document of a command, and the command groups of v2.

  * pcbx.envelope.emit prints exactly one line of JSON with the keys of swarm/INTERFACES.md (0 and C) and returns the
    exit code: 0 with no error, else the first error's (open 1, input / usage 2, refused 3, bug 4, no_outline 5);
    what json cannot write (a path, a set) is made plain; the same result gives the same bytes;
  * pcbx.envelope.one_document: whatever the command does - a stray print, no document, two documents, an exception,
    an input error, a `sys.exit` - exactly one document stands on stdout, and stdout is the caller's again afterwards;
  * pcbx.cli: a command group is a module with `add_parser(commands)` and `run(args) -> int`, named in cli.GROUPS; its
    commands run inside `one_document`; a usage error is a document too; a group whose module is not in this build is
    no command at all - v1's parser answers as v1.0.0 did; v1's five commands never ask for a group.

No KiCad is needed and nothing is started.
"""
import contextlib
import io
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import pcbx
from pcbx import cli, envelope
from pcbx.run import InputError

KEYS = ["ok", "command", "version", "exit_code", "result", "warnings", "errors"]


@contextlib.contextmanager
def captured():
    """stdout and stderr of a piece of a test -> (out, err) as two StringIO."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        yield out, err


def documents(out: io.StringIO) -> list:
    """The documents on stdout: every line must be one."""
    return [json.loads(line) for line in out.getvalue().splitlines()]


# =================================================================================== emit
class OneDocument(unittest.TestCase):
    def test_a_result_is_one_line_with_the_keys_of_the_contract(self):
        with captured() as (out, err):
            code = envelope.emit("area blocks", result={"blocks": [{"id": "U1_mcu", "parts": 17}]}, warnings=["a sheet has no part"])
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue(), "")
        text = out.getvalue()
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(text.count("\n"), 1)                                        # one line, one document
        document = json.loads(text)
        self.assertEqual(list(document), KEYS)                                       # ... in this order
        self.assertEqual(document, {"ok": True, "command": "area blocks", "version": pcbx.__version__, "exit_code": 0,
                                    "result": {"blocks": [{"id": "U1_mcu", "parts": 17}]},
                                    "warnings": ["a sheet has no part"], "errors": []})

    def test_the_exit_code_is_the_first_error_s_and_ok_is_true_only_for_zero(self):
        cases = {"open": 1, "input": 2, "usage": 2, "refused": 3, "bug": 4, "no_outline": 5, "a code nobody knows": 4}
        for code_word, expected in cases.items():
            with self.subTest(code_word), captured() as (out, _err):
                code = envelope.emit("tune run", result={"groups": []}, errors=[envelope.error(code_word, "what happened", net="/USB_D+"),
                                                                                 envelope.error("bug", "a second one")])
                (document,) = documents(out)
                self.assertEqual((code, document["exit_code"], document["ok"]), (expected, expected, False))
                self.assertEqual(document["errors"][0], {"code": code_word, "message": "what happened", "net": "/USB_D+"})
                self.assertEqual(document["result"], {"groups": []})                 # a result may stand beside an error
        self.assertEqual(envelope.EXIT_OF, {"open": 1, "input": 2, "usage": 2, "refused": 3, "bug": 4, "no_outline": 5})

    def test_a_command_may_name_its_exit_code_itself(self):
        with captured() as (out, _err):
            code = envelope.emit("power build", result={"uncovered": 2}, exit_code=1)
        (document,) = documents(out)
        self.assertEqual((code, document["ok"], document["exit_code"], document["errors"]), (1, False, 1, []))
        for wrong in (6, -1, 2.5, "0"):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                envelope.build("power build", exit_code=wrong)

    def test_what_json_cannot_write_is_made_plain_and_a_net_name_keeps_its_letters(self):
        result = {"board": Path("boards") / "x.kicad_pcb", "layers": {"F.Cu", "B.Cu"}, "at": (1.5, 2.25), "net": "/Vµ{slash}Ω", "none": None}
        with captured() as (out, _err):
            envelope.emit("params", result=result)
        self.assertIn("/Vµ{slash}Ω", out.getvalue())                                 # not escaped away
        (document,) = documents(out)
        self.assertEqual(document["result"], {"board": str(Path("boards") / "x.kicad_pcb"), "layers": ["B.Cu", "F.Cu"],
                                              "at": [1.5, 2.25], "net": "/Vµ{slash}Ω", "none": None})

    def test_an_error_that_is_no_entry_becomes_a_bug_with_its_text(self):
        document = envelope.build("fanout run", errors=["the pad is gone", {"code": "input"}, ValueError("x")])
        self.assertEqual([entry["code"] for entry in document["errors"]], ["bug", "bug", "bug"])
        self.assertEqual(document["errors"][0]["message"], "the pad is gone")
        self.assertEqual(document["exit_code"], 4)

    def test_the_same_result_gives_the_same_bytes_and_holds_no_clock(self):
        first = envelope.dumps(envelope.build("area list", result={"areas": [{"id": "a1"}, {"id": "a2"}]}))
        second = envelope.dumps(envelope.build("area list", result={"areas": [{"id": "a1"}, {"id": "a2"}]}))
        self.assertEqual(first, second)
        self.assertEqual(sorted(json.loads(first)), sorted(KEYS))                    # no time, no host, no path of the machine
        self.assertNotIn("\n", first)

    def test_bytes_go_to_a_stream_that_has_a_buffer(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")           # a console that cannot say Ω
        with contextlib.redirect_stdout(stream):
            envelope.emit("params", result={"unit": "Ω"})
        stream.flush()
        self.assertEqual(json.loads(raw.getvalue().decode("utf-8"))["result"], {"unit": "Ω"})        # UTF-8, whatever the console is


# =================================================================================== exactly one, whatever happens
class WhateverTheCommandDoes(unittest.TestCase):
    def run_in_block(self, body, **options):
        with captured() as (out, err):
            before = sys.stdout
            with envelope.one_document("area blocks", **options) as slot:
                body()
            self.assertIs(sys.stdout, before)                                        # stdout is the caller's again
            self.assertIsNone(envelope._slot)
        return slot, documents(out), err.getvalue()

    def test_a_stray_print_goes_to_stderr_and_the_document_stands_alone(self):
        def body():
            print("reading the board ...")
            envelope.emit("area blocks", result={"blocks": 3})
            print("done")
        slot, printed, err = self.run_in_block(body)
        self.assertEqual(len(printed), 1)
        self.assertEqual((printed[0]["result"], printed[0]["ok"], slot.exit_code), ({"blocks": 3}, True, 0))
        self.assertEqual(err, "reading the board ...\ndone\n")

    def test_no_document_is_a_bug_with_a_document(self):
        slot, printed, _err = self.run_in_block(lambda: None)
        self.assertEqual(len(printed), 1)
        self.assertEqual(printed[0]["errors"], [{"code": "bug", "message": "`area blocks` printed no result document"}])
        self.assertEqual((printed[0]["ok"], slot.exit_code), (False, 4))

    def test_a_second_document_is_a_bug_and_still_only_one_is_printed(self):
        def body():
            envelope.emit("area blocks", result=1)
            envelope.emit("area select", result=2)
        slot, printed, err = self.run_in_block(body)
        self.assertEqual(len(printed), 1)
        self.assertEqual(printed[0]["errors"][0]["code"], "bug")
        self.assertIn("`area select` emitted a second document (the first was of `area blocks`)", printed[0]["errors"][0]["message"])
        self.assertIn("EnvelopeError", err)                                          # the traceback, on stderr
        self.assertEqual(slot.exit_code, 4)

    def test_an_exception_is_a_bug_with_its_traceback_on_stderr(self):
        def body():
            envelope.emit("area blocks", result={"half": "done"})
            raise KeyError("U99")
        slot, printed, err = self.run_in_block(body)
        self.assertEqual(printed, [envelope.build("area blocks", errors=[envelope.error("bug", "KeyError: 'U99'")])])
        self.assertIn("Traceback (most recent call last)", err)
        self.assertEqual(slot.exit_code, 4)

    def test_an_input_error_is_exit_code_two_without_a_traceback(self):
        def body():
            raise InputError("there is no board file x.kicad_pcb")
        slot, printed, err = self.run_in_block(body, input_errors=(InputError,))
        self.assertEqual(printed[0]["errors"], [{"code": "input", "message": "there is no board file x.kicad_pcb"}])
        self.assertEqual((slot.exit_code, err), (2, ""))

    def test_a_command_that_leaves_by_itself_keeps_its_document_or_gets_one(self):
        def with_one():
            envelope.emit("area blocks", result=7, exit_code=1)
            sys.exit(3)
        slot, printed, _err = self.run_in_block(with_one)
        self.assertEqual((len(printed), printed[0]["result"], slot.exit_code), (1, 7, 1))        # the document's own code
        for left_with, code_word, exit_code in ((2, "usage", 2), (1, "bug", 4), (0, "bug", 4)):
            with self.subTest(left_with=left_with):
                slot, printed, _err = self.run_in_block(lambda: sys.exit(left_with))
                self.assertEqual((len(printed), printed[0]["errors"][0]["code"], slot.exit_code), (1, code_word, exit_code))

    def test_a_break_by_the_user_goes_on_and_prints_nothing(self):
        def body():
            raise KeyboardInterrupt()
        with captured() as (out, _err):
            before = sys.stdout
            with self.assertRaises(KeyboardInterrupt):
                with envelope.one_document("area blocks"):
                    body()
            self.assertIs(sys.stdout, before)
        self.assertEqual(out.getvalue(), "")
        self.assertIsNone(envelope._slot)

    def test_outside_a_block_emit_prints_at_once(self):
        with captured() as (out, _err):
            envelope.emit("area list", result=[])
            envelope.emit("area list", result=[])                                    # two calls, two documents: no block holds them
        self.assertEqual(len(documents(out)), 2)


# =================================================================================== the command groups of pcbx.cli
def demo_group() -> types.ModuleType:
    """A command group as a builder writes one: `add_parser(commands)` and `run(args) -> int`."""
    module = types.ModuleType("pcbx_demo_group_cli")

    def add_parser(commands):
        group = commands.add_parser("demo", help="a group for the tests")
        actions = group.add_subparsers(dest="action", required=True, metavar="blocks|say|fail|refuse|silent")
        blocks = actions.add_parser("blocks")
        blocks.add_argument("project")
        blocks.add_argument("--deep", action="store_true")
        for name in ("say", "fail", "refuse", "silent"):
            actions.add_parser(name)

    def run(args) -> int:
        if args.action == "blocks":
            print("a line a library printed")
            return envelope.emit("demo blocks", result={"project": args.project, "deep": args.deep})
        if args.action == "say":
            return envelope.emit("demo say", result=None, errors=[envelope.error("open", "2 of 9 connections are open")])
        if args.action == "fail":
            raise RuntimeError("the grid is empty")
        if args.action == "refuse":
            raise InputError("the project has no board")
        return 0                                                                     # silent: it forgets its document

    module.add_parser, module.run = add_parser, run
    return module


class TheCommandGroups(unittest.TestCase):
    def setUp(self):
        module = demo_group()
        # The groups ask no switch. The three tests of v1's path below are v1.0.0's: with V2-JSON-STDOUT OFF (task C-604;
        # with it on these cases are documents too - pcbx/tests/test_cli_json.py), whatever this tree has kept.
        for patcher in (mock.patch.dict(sys.modules, {"pcbx_demo_group_cli": module}),
                        mock.patch.dict(cli.GROUPS, {"demo": "pcbx_demo_group_cli", "nogroup": "pcbx.nogroup.cli"}),
                        mock.patch.object(cli, "json_on", return_value=False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def call(self, *argv):
        with captured() as (out, err):
            try:
                code = cli.main(list(argv))
            except SystemExit as leave:
                code = ("left", leave.code)
        return code, out.getvalue(), err.getvalue()

    def test_the_table_names_the_groups_of_v2(self):
        named = {name: target for name, target in cli.GROUPS.items() if name not in ("demo", "nogroup")}
        self.assertEqual(named, {"area": "pcbx.area.cli", "power": "pcbx.power.cli", "fanout": "pcbx.fanout.cli",
                                 "tune": "pcbx.tune.cli", "nudge": "pcbx.nudge.cli", "params": "pcbx.params.cli"})
        self.assertEqual(set(cli.GROUPS) & set(cli.STAGES) | set(cli.GROUPS) & {"check"}, set())      # no name of v1 is taken

    def test_a_command_of_a_group_prints_its_one_document(self):
        code, out, err = self.call("demo", "blocks", "x.kicad_pro", "--deep")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"ok": True, "command": "demo blocks", "version": pcbx.__version__, "exit_code": 0,
                                           "result": {"project": "x.kicad_pro", "deep": True}, "warnings": [], "errors": []})
        self.assertEqual(out.count("\n"), 1)
        self.assertEqual(err, "a line a library printed\n")                          # ... and never on stdout

    def test_the_exit_code_of_the_command_is_its_document_s(self):
        code, out, _err = self.call("demo", "say")
        self.assertEqual((code, json.loads(out)["exit_code"], json.loads(out)["ok"]), (1, 1, False))

    def test_a_usage_error_is_a_document_too(self):
        for argv, said in ((("demo", "blocks"), "the following arguments are required: project"),
                           (("demo", "nothing"), "invalid choice: 'nothing'"),
                           (("demo",), "the following arguments are required: blocks|say|fail|refuse|silent"),
                           (("demo", "blocks", "x", "--no-such-flag"), "unrecognized arguments: --no-such-flag")):
            with self.subTest(argv=argv):
                code, out, err = self.call(*argv)
                self.assertEqual(code, 2)
                (document,) = [json.loads(line) for line in out.splitlines()]
                self.assertEqual((document["ok"], document["exit_code"], document["errors"][0]["code"]), (False, 2, "usage"))
                self.assertIn(said, document["errors"][0]["message"])
                self.assertIn("usage: pcbx", err)                                    # the usage text, on stderr

    def test_what_fails_inside_a_command_is_one_document_and_its_code(self):
        code, out, err = self.call("demo", "fail")
        self.assertEqual((code, json.loads(out)["errors"]), (4, [{"code": "bug", "message": "RuntimeError: the grid is empty"}]))
        self.assertIn("Traceback (most recent call last)", err)
        code, out, err = self.call("demo", "refuse")
        self.assertEqual((code, json.loads(out)["errors"], err), (2, [{"code": "input", "message": "the project has no board"}], ""))
        code, out, _err = self.call("demo", "silent")
        self.assertEqual((code, json.loads(out)["errors"][0]["message"]), (4, "`demo silent` printed no result document"))

    def test_help_prints_its_text_as_ever(self):
        code, out, _err = self.call("demo", "blocks", "--help")
        self.assertEqual(code, ("left", 0))
        self.assertIn("usage: pcbx demo blocks", out)
        self.assertIn("--deep", out)

    def test_a_group_that_is_not_in_this_build_is_no_command_as_in_v1(self):
        code, out, err = self.call("nogroup", "blocks", "x.kicad_pro")
        self.assertEqual(code, ("left", 2))                                          # v1's parser, v1's exit
        self.assertEqual(out, "")
        self.assertIn("invalid choice: 'nogroup'", err)
        self.assertIn("usage: pcbx", err)

    def test_a_group_whose_module_breaks_while_it_is_loaded_says_so_in_a_document(self):
        import importlib

        def broken(name):
            if name == "pcbx_demo_group_cli":
                raise ModuleNotFoundError("No module named 'shapely_of_tomorrow'", name="shapely_of_tomorrow")
            return real_import(name)
        real_import = importlib.import_module
        with mock.patch.object(cli.importlib, "import_module", side_effect=broken):
            code, out, err = self.call("demo", "blocks", "x")
        self.assertEqual(code, 4)
        self.assertEqual(json.loads(out)["errors"][0]["code"], "bug")
        self.assertIn("the commands of 'demo' cannot be loaded", json.loads(out)["errors"][0]["message"])
        self.assertIn("shapely_of_tomorrow", err)

    def test_v1_s_commands_never_ask_for_a_group(self):
        with mock.patch.object(cli, "_group", side_effect=AssertionError("a group was asked")) as asked, \
                mock.patch.object(cli, "run_command", side_effect=InputError("no such project")) as ran:
            for command in ("rules", "route", "place", "all"):
                code, out, err = self.call(command, "nowhere.kicad_pro")
                self.assertEqual((code, out), (2, ""))
                self.assertEqual(err, f"pcbx {command}: no such project\n")          # v1's line, v1's exit code
        asked.assert_not_called()
        self.assertEqual(ran.call_count, 4)

    def test_no_arguments_at_all_is_v1_s_usage_error(self):
        code, out, err = self.call()
        self.assertEqual((code, out), (("left", 2), ""))
        self.assertIn("usage: pcbx", err)


if __name__ == "__main__":
    unittest.main()
