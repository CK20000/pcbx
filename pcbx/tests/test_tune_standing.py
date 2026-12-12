"""
Where the nets of the length groups stand on a board AS IT IS (pcbx/tune/standing.py, task C-742): the account that
`pcbx tune groups` adds to its document, and the one arithmetic the step of `pcbx route` reads its published board by.

* BY LENGTHS ALONE (class TheRows; no board): a pair and a group without a base against their LONGEST net; a clocked
  bus against its BASE either way (B-414) - and the lanes of one port against the longest all the same; a window; a
  net that is not routed through (its group is neither inside nor outside); a leg of a lane by THE SUM OVER ITS LANE
  (B-418): above its share and in order, or lacking what brings the lane inside; a group that is held to nothing has
  no row;
* A BOARD (class TheBoard; boards of the tuning's own tests): every net's length is the figure `pcbx tune length`
  gives, not rounded; the target, each member's state and by how many mm; a net without a track is `open` and its
  group unmeasured; a group without a rule is named `not_held` and counted nowhere; THE BOARD IS NOT CHANGED;
  the account is the tuning's own word BEFORE any bending - a board the tuning leaves alone reads the same net by
  net (length, skew, state), and a net the tuning lengthens is the one the account calls `short`;
* THE ROUTE AND THE COMMAND READ A BOARD BY ONE ARITHMETIC (class OneArithmetic): what pcbx.tune.stage `account` says
  of a published board - its rows without the two keys that are the step's own - IS what pcbx.tune.standing says of
  the same board, for every kind of group above;
* THE COMMAND (class TheCommand): `pcbx tune groups` has `account` beside everything it had - no key that stood is
  renamed or gone;
* THE BOARDS OF F4's SCENES (class TheScenesBoards; needs KiCad for `tune run`; left out under PCBX_QUICK=1): on the
  designer's routed StickHub and system76_launch every net of the account has the length `pcbx tune run` calls
  `before_mm`, TO THE DIGIT; the groups the account calls outside are exactly the groups the run then bends or names
  as not brought inside; every net of a group the run leaves alone reads the same in both (skew, state).
"""
import contextlib
import io
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx import kicad
from pcbx import tune as tune_package
from pcbx.designrules import Rules
from pcbx.tests import test_tune_meander as boards
from pcbx.tests.test_tune_meander import board_of, group, lanes, leg, three_lines, two_lines, window
from pcbx.tune import cli, stage, standing
from pcbx.tune.groups import lane_state

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_standing_{uuid.uuid4().hex[:8]}"
SCENES = ROOT / "bench" / "features" / "scenes" / "F4"
QUICK = os.environ.get("PCBX_QUICK") == "1"
BOTH = "V2-LENGTH-TUNE,V2-MEANDERS"
ITS_OWN = ("changed_after_tuning", "rule_as_warning")      # what the step of the route adds to a row: not the account's
STATE_OF = {"target": "target", "within": "inside"}        # a net the tuning leaves alone, in the account's words

_env_before = None


def setUpModule():
    global _env_before
    _env_before = os.environ.get("PCBX_TRY")
    os.environ["PCBX_TRY"] = BOTH                          # the tuning itself stands behind its switch; the account asks none


def tearDownModule():
    if _env_before is None:
        os.environ.pop("PCBX_TRY", None)
    else:
        os.environ["PCBX_TRY"] = _env_before
    shutil.rmtree(TMP, ignore_errors=True)
    shutil.rmtree(boards.TMP, ignore_errors=True)          # the boards of the helpers lie in the other module's scratch


def two_legs(share=0.3, whole=0.6):
    """A lane of two legs in a row, P / N and Q / R (as the tuning's own tests make it)."""
    return [leg(["P", "N"], share, whole, [["Q", "R"]]), leg(["Q", "R"], share, whole, [["P", "N"]])]


def lengths_of(board, nets):
    return {net: float(row["total_mm"]) for net, row in tune_package.lengths(board, nets).items()}


class TheRows(unittest.TestCase):
    def test_a_pair_and_a_group_without_a_base_are_held_against_their_longest_net(self):
        told, lanes_now = standing.rows([group(["A", "B"])], {"A": 12.0, "B": 8.0})
        self.assertEqual(told, [{"id": "group A B", "kind": "group_skew", "lengths_mm": {"A": 12.0, "B": 8.0}, "open": [], "ok": False,
                                 "missing": [{"net": "B", "missing_mm": 3.8}], "tolerance_mm": 0.2, "spread_mm": 4.0}])
        self.assertEqual(lanes_now, {})
        told, _ = standing.rows([group(["A", "B"], kind="pair_skew")], {"A": 12.0, "B": 11.85})
        self.assertEqual((told[0]["ok"], told[0]["missing"], told[0]["spread_mm"]), (True, [], 0.15))
        told, _ = standing.rows([group(["A", "B"], tolerance=0.15, kind="pair_skew")], {"A": 12.0, "B": 11.85})
        self.assertEqual((told[0]["ok"], told[0]["missing"]), (True, []), "at its tolerance to the digit a pair stands inside")

    def test_a_clocked_bus_is_held_against_its_base_either_way_and_the_lanes_of_a_port_against_the_longest(self):
        bus = group(["B", "C", "D"], 2.5, base="B")
        told, _ = standing.rows([bus], {"B": 10.0, "C": 14.0, "D": 7.0})
        self.assertEqual(told, [{"id": "group B C D", "kind": "group_skew", "lengths_mm": {"B": 10.0, "C": 14.0, "D": 7.0}, "open": [],
                                 "ok": False, "missing": [{"net": "D", "missing_mm": 0.5}], "tolerance_mm": 2.5, "spread_mm": 7.0,
                                 "compared": "base", "base": "B", "over": [{"net": "C", "over_mm": 1.5}]}])
        told, _ = standing.rows([bus], {"B": 10.0, "C": 12.5, "D": 7.5})
        self.assertEqual((told[0]["ok"], told[0]["missing"], told[0]["over"]), (True, [], []))
        port = lanes(["B", "C", "D"], 2.5, base="B")                    # any two lanes: KiCad's skew, every net against the longest
        told, _ = standing.rows([port], {"B": 10.0, "C": 14.0, "D": 7.0})
        self.assertNotIn("compared", told[0])
        self.assertEqual(told[0]["missing"], [{"net": "B", "missing_mm": 1.5}, {"net": "D", "missing_mm": 4.5}])

    def test_a_window(self):
        told, _ = standing.rows([window(["A", "B"], 10.0, 11.0)], {"A": 12.0, "B": 8.0})
        self.assertEqual(told, [{"id": "length A B", "kind": "length", "lengths_mm": {"A": 12.0, "B": 8.0}, "open": [], "ok": False,
                                 "missing": [{"net": "B", "missing_mm": 2.0}], "window_mm": {"min": 10.0, "max": 11.0},
                                 "over": [{"net": "A", "over_mm": 1.0}]}])
        told, _ = standing.rows([window(["A", "B"], 8.0, None)], {"A": 12.0, "B": 8.0})
        self.assertEqual((told[0]["ok"], told[0]["missing"], told[0]["over"]), (True, [], []))

    def test_a_net_that_is_not_routed_through_leaves_its_group_neither_inside_nor_outside(self):
        told, _ = standing.rows([group(["A", "B"])], {"A": 12.0, "B": 8.0}, {"B": 1})
        self.assertEqual((told[0]["open"], told[0]["ok"]), (["B"], None))
        self.assertEqual(told[0]["missing"], [{"net": "B", "missing_mm": 3.8}], "what the lengths say stands beside it")

    def test_a_leg_of_a_lane_is_in_order_by_the_sum_over_its_lane(self):
        legs = two_legs()
        # P / N 0.5 mm apart where their share is 0.3 mm - and the lane's two legs take 0.5 of 0.6 mm: in order
        lengths = {"P": 20.5, "N": 20.0, "Q": 20.0, "R": 20.0}
        told, lanes_now = standing.rows(legs, lengths)
        first, second = told
        self.assertEqual((first["missing"], first["ok"], first["spread_mm"], first["tolerance_mm"]), ([], True, 0.5, 0.3))
        self.assertEqual((first["lane_sum"]["in_order"], first["lane_sum"]["whole_mm"]), (True, 0.6))
        self.assertEqual(first["lane_sum"]["rows"], [{"legs": ["group P N", "group Q R"], "taken": round(0.5 / 0.6, 6), "inside": True}])
        self.assertEqual(lanes_now, lane_state(legs, lengths), "the lanes' state is pcbx.tune.groups' own")
        # 0.7 of 0.6 mm: N lacks what brings the LANE inside (0.1), not what brings it to its share (0.4)
        lengths = dict(lengths, P=20.7)
        told, lanes_now = standing.rows(legs, lengths)
        first, second = told
        state = lanes_now["group P N"]
        self.assertEqual(first["missing"], [{"net": "N", "missing_mm": round(state["skew_mm"] - state["leftover_mm"], 4)}])
        self.assertEqual((first["missing"][0]["missing_mm"], first["ok"], first["lane_sum"]["in_order"]), (0.1, False, False))
        self.assertEqual((second["missing"], second["ok"], second["lane_sum"]["in_order"]), ([], True, True))
        self.assertEqual([row["inside"] for row in second["lane_sum"]["rows"]], [False], "its lane is outside; the leg itself is in order")
        # a leg whose neighbour is not routed through is held to its share, as it was
        told, _ = standing.rows(legs, dict(lengths, P=20.5), {"Q": 1})
        self.assertEqual((told[0]["missing"], told[0]["ok"], "lane_sum" in told[0]), ([{"net": "N", "missing_mm": 0.2}], False, False))

    def test_a_group_that_is_held_to_nothing_has_no_row(self):
        without = group(["A", "B"], rule=False, not_measurable="die_length -1518.485687 mm on U1.6")
        told, _ = standing.rows([without, group(["C", "D"])], {"A": 1.0, "B": 9.0, "C": 5.0, "D": 5.0})
        self.assertEqual([row["id"] for row in told], ["group C D"])


class TheBoard(unittest.TestCase):
    def test_every_net_has_its_own_length_its_state_and_by_how_many_mm(self):
        board = two_lines()                                             # A 12 mm, B 8 mm
        before = board.dumps()
        found = [group(["A", "B"])]
        account = standing.of_board(board, found)
        lengths = lengths_of(board, ["A", "B"])
        self.assertEqual({key: account[key] for key in ("use_height", "groups_inside", "groups_outside", "groups_with_an_open_net",
                                                         "not_held")}, {"use_height": True, "groups_inside": 0, "groups_outside": 1,
                                                                        "groups_with_an_open_net": 0, "not_held": []})
        row = account["rows"][0]
        self.assertEqual((row["target_net"], row["target_mm"]), ("A", lengths["A"]))
        short = round(lengths["A"] - lengths["B"] - 0.2, 4)
        self.assertEqual(row["nets"], [
            {"net": "A", "length_mm": lengths["A"], "skew_mm": 0.0, "state": "target", "by_mm": 0.0},
            {"net": "B", "length_mm": lengths["B"], "skew_mm": round(lengths["B"] - lengths["A"], 4), "state": "short", "by_mm": short}])
        self.assertEqual(row["missing"], [{"net": "B", "missing_mm": short}])
        self.assertEqual(board.dumps(), before, "the board is read, not changed")
        # ... and by its base, its window: each state a figure of the row
        board = three_lines()                                           # A 12, B 8, C 8 mm
        base = standing.of_board(board, [group(["A", "B", "C"], 2.5, base="B")])["rows"][0]
        self.assertEqual((base["target_net"], [(net["net"], net["state"]) for net in base["nets"]]),
                         ("B", [("A", "long"), ("B", "target"), ("C", "inside")]))
        self.assertEqual(base["nets"][0]["by_mm"], base["over"][0]["over_mm"])
        held = standing.of_board(board, [window(["A", "B"], 10.0, 11.0)])["rows"][0]
        self.assertEqual((held["target_net"], held["target_mm"], [(net["state"], net["skew_mm"]) for net in held["nets"]]),
                         (None, None, [("long", None), ("short", None)]))

    def test_a_net_without_a_track_is_open_and_a_group_without_a_rule_is_named_and_not_counted(self):
        board = board_of({"A": boards.A_LINE, "B": boards.B_LINE, "C": []}, pads={"C": [(12.0, 26.0), (20.0, 26.0)]})
        without = group(["A", "B"], rule=False, not_measurable="die_length -1518.485687 mm on U1.6")
        account = standing.of_board(board, [group(["A", "C"]), without])
        self.assertEqual((account["groups_inside"], account["groups_outside"], account["groups_with_an_open_net"]), (0, 0, 1))
        row = account["rows"][0]
        self.assertEqual((row["open"], row["ok"], row["target_net"]), (["C"], None, None))
        self.assertEqual([(net["net"], net["state"], net["by_mm"], net["skew_mm"]) for net in row["nets"]],
                         [("A", "unmeasured", None, None), ("C", "open", None, None)])
        self.assertEqual(account["not_held"], [{"id": "group A B", "why": "die_length -1518.485687 mm on U1.6"}])
        self.assertEqual(standing.of_board(board, []), {"use_height": True, "groups_inside": 0, "groups_outside": 0,
                                                        "groups_with_an_open_net": 0, "rows": [], "not_held": []})

    def test_the_account_is_the_tunings_own_word_before_any_bending(self):
        # a board the tuning leaves alone: net by net the same - the length, the skew, the state
        board = two_lines(b_line=[(12.0, 18.0, 23.9, 18.0)])            # B 11.9 mm: 0.1 mm below A, inside 0.2 mm
        found = [group(["A", "B"])]
        account = standing.of_board(board, found)
        result = tune_package.tune(board, found, {"nets": {}}, Rules(board, None, None))
        self.assertEqual((result["nets_lengthened"], account["groups_inside"]), (0, 1))
        for told, ran in zip(account["rows"][0]["nets"], result["groups"][0]["nets"]):
            self.assertEqual((told["net"], told["length_mm"], told["skew_mm"], told["state"]),
                             (ran["net"], ran["before_mm"], ran["skew_mm"], STATE_OF[ran["state"]]))
        self.assertEqual((account["rows"][0]["target_net"], account["rows"][0]["target_mm"]),
                         (result["groups"][0]["target_net"], result["groups"][0]["target_mm"]))
        # a board the tuning bends: the net it lengthens is the net the account calls short, by what it then adds or more
        board = two_lines()
        account = standing.of_board(board, found)
        short = [net for net in account["rows"][0]["nets"] if net["state"] == "short"]
        result = tune_package.tune(board, found, {"nets": {}}, Rules(board, None, None))
        bent = [row for row in result["groups"][0]["nets"] if row["bumps"]]
        self.assertEqual([net["net"] for net in short], [row["net"] for row in bent], "B, and no other net")
        self.assertEqual(short[0]["length_mm"], bent[0]["before_mm"])
        self.assertGreaterEqual(bent[0]["added_mm"] + 1e-9, short[0]["by_mm"], "what the run adds brings it inside")


class OneArithmetic(unittest.TestCase):
    """What the step of the route says of the board it publishes and what the account says of that board are one."""

    def stage_rows(self, board, found, opens):
        run = boards._Run(TMP / f"run_{uuid.uuid4().hex[:6]}")
        record = {"found": found, "summary": {}, "tuning": None, "use_height": True, "unnamed": [], "parameters": [], "error": None}
        final = stage.account(run, record, board, opens)["final"]
        return final, [{key: value for key, value in row.items() if key not in ITS_OWN} for row in final["rows"]]

    def test_the_rows_of_the_published_board_are_the_accounts_rows(self):
        lane_board = board_of({"P": [(12.0, 14.0, 20.7, 14.0)], "N": [(12.0, 18.0, 20.0, 18.0)],
                               "Q": [(12.0, 22.0, 20.0, 22.0)], "R": [(12.0, 26.0, 20.0, 26.0)]})
        cases = (
            ("a group outside", two_lines(), [group(["A", "B"])], {}),
            ("a pair inside", two_lines(b_line=[(12.0, 18.0, 23.9, 18.0)]), [group(["A", "B"], kind="pair_skew")], {}),
            ("a bus against its base", three_lines(), [group(["A", "B", "C"], 2.5, base="B")], {}),
            ("the lanes of a port", three_lines(), [lanes(["A", "B", "C"], 2.5, base="B")], {}),
            ("a window", two_lines(), [window(["A", "B"], 10.0, 11.0)], {}),
            ("a net that is not routed through", two_lines(), [group(["A", "B"])], {"B": 1}),
            ("two groups, one without a rule", three_lines(), [group(["A", "B"]), group(["B", "C"], rule=False)], {}),
            ("a lane that is outside", lane_board, two_legs(), {}),
        )
        for name, board, found, opens in cases:
            with self.subTest(case=name):
                final, rows = self.stage_rows(board, found, opens)
                nets = sorted({net for one in found for net in one["nets"]})
                told, _ = standing.rows(found, lengths_of(board, nets), opens)
                self.assertEqual(rows, told)
                self.assertEqual([list(row) for row in rows], [list(row) for row in told], "key for key, in the same order")
                for row in final["rows"]:                               # the step's own two keys stand where they stood
                    self.assertEqual(list(row)[:4] + [list(row)[-1]], ["id", "kind", "lengths_mm", "changed_after_tuning", "rule_as_warning"])
                account = standing.of_board(board, found, True, opens)
                self.assertEqual((account["groups_inside"], account["groups_outside"], account["groups_with_an_open_net"]),
                                 (final["groups_inside"], final["groups_outside"], final["groups_with_an_open_net"]))


class TheCommand(unittest.TestCase):
    def test_groups_says_the_account_beside_everything_it_said(self):
        board = two_lines()
        found = [group(["A", "B"])]
        with mock.patch("pcbx.project.Project.open", return_value=SimpleNamespace(name="lines", board=lambda: board)), \
                mock.patch.object(cli, "_groups", return_value=(found, [], [])), \
                mock.patch("pcbx.tune.length.height_counts", return_value=True):
            result, warnings, errors = cli._work("groups", SimpleNamespace(project="lines"))
        self.assertEqual(list(result), ["board", "groups", "with_rule", "unnamed", "parameters", "account"],
                         "every key that stood, in its place - and the account behind them")
        self.assertEqual((result["board"], result["groups"], result["with_rule"], result["unnamed"], result["parameters"], warnings, errors),
                         ("lines", found, 1, [], [], [], []))
        self.assertEqual(result["account"], standing.of_board(board, found, True))
        self.assertEqual(json.loads(json.dumps(result["account"])), result["account"], "plain JSON: numbers, texts, lists")


def said_by(*words) -> tuple:
    """`pcbx tune <words>` in this process -> (exit code, its ONE document)."""
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = cli.main([str(word) for word in words])
    return code, json.loads(out.getvalue())


@unittest.skipIf(QUICK, "PCBX_QUICK=1: the designers' boards are classified, tuned and judged by KiCad (minutes)")
class TheScenesBoards(unittest.TestCase):
    """F4's scenes' inputs: the account of `tune groups` held against `tune run` of the same board."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        cls.said = {}
        for name, scene, project in (("stickhub", "pairs_as_designed_stand_inside", "StickHub.kicad_pro"),
                                     ("launch", "superspeed_pairs_get_their_bumps", "launch.kicad_pro")):
            home = TMP / name / "project"
            shutil.copytree(SCENES / scene / "in", home)
            code, groups_document = said_by("groups", home / project)
            _code, run_document = said_by("run", home / project, "--out", TMP / name / "run")
            cls.said[name] = (code, groups_document["result"], run_document["result"])

    def test_every_net_has_the_length_the_run_calls_before_to_the_digit(self):
        for name, (code, found, ran) in self.said.items():
            with self.subTest(board=name):
                self.assertEqual(code, 0)
                rows = {row["id"]: row for row in found["account"]["rows"]}
                self.assertEqual(sorted(rows), sorted(group["id"] for group in ran["groups"]))
                for one in ran["groups"]:
                    self.assertEqual([(net["net"], net["length_mm"]) for net in rows[one["id"]]["nets"]],
                                     [(net["net"], net["before_mm"]) for net in one["nets"]], one["id"])

    def test_what_the_account_calls_outside_is_what_the_run_bends_or_names(self):
        for name, (_code, found, ran) in self.said.items():
            with self.subTest(board=name):
                account = found["account"]
                outside = sorted(row["id"] for row in account["rows"] if row["ok"] is False)
                touched = sorted(one["id"] for one in ran["groups"]
                                 if any(net["bumps"] or net["state"] in ("missing", "over") for net in one["nets"]))
                self.assertEqual(outside, touched)
                self.assertEqual((account["groups_outside"], account["groups_with_an_open_net"]), (len(outside), 0))
                self.assertEqual(account["groups_inside"], len(account["rows"]) - len(outside))
        self.assertEqual(self.said["stickhub"][1]["account"]["groups_outside"], 0, "the StickHub's eight pairs stand inside as designed")
        self.assertIn("group qspi U24", [row["id"] for row in self.said["launch"][1]["account"]["rows"] if row["ok"] is False],
                      "the Quad-SPI bus of system76_launch: two data lines stand too far above their clock")

    def test_a_group_the_run_leaves_alone_reads_the_same_net_by_net(self):
        for name, (_code, found, ran) in self.said.items():
            with self.subTest(board=name):
                rows = {row["id"]: row for row in found["account"]["rows"]}
                alone = [one for one in ran["groups"] if not any(net["bumps"] or net["state"] in ("missing", "over") for net in one["nets"])]
                self.assertTrue(alone)
                for one in alone:
                    for told, net in zip(rows[one["id"]]["nets"], one["nets"]):
                        self.assertEqual((told["net"], told["skew_mm"], told["state"]), (net["net"], net["skew_mm"], STATE_OF[net["state"]]),
                                         one["id"])


if __name__ == "__main__":
    unittest.main()
