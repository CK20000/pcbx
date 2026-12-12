"""Tests of pcbx.route.tabs and of what reads it (BUILDER-B, task B-358; the owner's `via_in_pad: tabs`, ACCEPTANCE_NOTES
N-029, behind the switch L-756): the word, the tabs of a board, the exact check, the zones' ties, and the readers of
the route stage and of the placement stage.

    python -m unittest pcbx.tests.test_route_tabs            (PCBX_QUICK=1 leaves out the runs with KiCad)

The board is the one of pcbx.tests.test_route_islands with two pads more: a SMALL pad of the pour's net inside the
pour (C1.1, 1.0 x 1.0 mm) and a LARGE pad of that net outside it (Q2.1, 4 x 4 mm). Only the tab Q1.1 (6 x 5 mm, wholly
in the fill of its own net) is a tab.
"""
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

import shapely

from pcbx import improve
from pcbx.board import Board
from pcbx.checker import checks_misc
from pcbx.project import Project
from pcbx.route import islands
from pcbx.route import tabs
from pcbx.run import InputError
from pcbx.tests import test_route_islands as isles

QUICK = os.environ.get("PCBX_QUICK") == "1"
TMP = isles.TMP
ZONE_SMALL = "00000000-0000-4000-8000-00000000b001"        # net P on In1.Cu + In2.Cu, wholly under the small pad C1.1
BOXES = {isles.ZONE_UNDER: (17.4, 19.4, 22.6, 20.6), ZONE_SMALL: (15.6, 23.6, 16.4, 24.4)}
TABS_FILE = "manufacturing:\n  via_in_pad: tabs\n"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def board_with(zones, filled: bool = True, name: str = "tabs", owner: str = "") -> Path:
    """The board of the islands' tests with C1 and Q2, the zones asked for, and - `owner` - a <stem>.pcbx.yaml beside it."""
    text = isles.HEAD + isles.pad("Q1", 20, 20, 6, 5, "P", 1) + isles.pad("R1", 12, 28, 0.6, 0.6, "S", 2)
    text += isles.pad("C1", 16, 24, 1.0, 1.0, "P", 3) + isles.pad("Q2", 27.5, 27.5, 4, 4, "P", 4)
    text += isles.zone(isles.ZONE_POUR, ["F.Cu"], (14, 14, 26, 26), filled)
    for number, uuid_text in enumerate(zones):
        text += isles.zone(uuid_text, ["In1.Cu", "In2.Cu"], BOXES[uuid_text], filled, priority=number + 1)
    text += """	(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "isles.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    if owner:
        (folder / "isles.pcbx.yaml").write_text(owner, encoding="utf-8")
    return path


def via(net: str, x: float, y: float) -> dict:
    return {"kind": "via", "net": net, "at": (x, y), "size": 0.6, "drill": 0.3}


class switched:
    """L-756 exactly as `value` names it for a piece of a test, and all as it was afterwards: PCBX_TRY is `value`, and
    pcbx.improve reads a scratch copy of the improvements file in force that does not keep L-756 (B-378: taking an
    id out of PCBX_TRY alone leaves a KEPT id on - the day L-756 is kept, `switched("")` would not be 'off' any
    more. PCBX_IMPROVEMENTS_FILE, as pcbx/tests/test_route_exact_mask.py does it for L-726)."""

    def __init__(self, value: str = ""):
        self.value = value

    def __enter__(self):
        import yaml
        self.had, self.had_file = os.environ.get(improve.ENV_TRY), os.environ.get(improve.ENV_FILE)
        source = Path(self.had_file) if self.had_file else improve.FILE
        raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
        held = ("L-756",)
        raw["kept"] = [name for name in raw.get("kept") or [] if str(name) not in held]
        self.scratch = TMP / f"improvements_without_L756_{uuid.uuid4().hex[:8]}.yaml"
        self.scratch.parent.mkdir(parents=True, exist_ok=True)
        self.scratch.write_text(yaml.safe_dump(raw), encoding="utf-8")
        os.environ[improve.ENV_FILE] = str(self.scratch)
        if self.value:
            os.environ[improve.ENV_TRY] = self.value
        else:
            os.environ.pop(improve.ENV_TRY, None)

    def __exit__(self, *_):
        for name, value in ((improve.ENV_TRY, self.had), (improve.ENV_FILE, self.had_file)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        try:
            self.scratch.unlink()
        except OSError:
            pass


class TheWord(unittest.TestCase):
    """`manufacturing: via_in_pad` as the engine's readers take it."""

    def asked(self, owner, reader):
        seen = []
        real = improve.on

        def recording(change_id):
            seen.append(change_id)
            return real(change_id)

        with mock.patch.object(improve, "on", recording):
            return reader(owner), seen

    def test_nothing_false_and_true_read_as_they_did_and_ask_no_switch(self):
        for owner, wanted in ((None, (False, False)), ({}, (False, False)), ({"via_in_pad": False}, (False, False)),
                              ({"profile": "jlcpcb"}, (False, False)), ({"via_in_pad": True}, (True, False))):
            with switched("L-756"):
                self.assertEqual(self.asked(owner, tabs.read), (wanted, []), owner)
                self.assertEqual(self.asked(owner, tabs.plain), (wanted[0], []), owner)

    def test_tabs_with_the_switch_off_is_no_via_in_a_pad(self):
        with switched(""):
            answer, seen = self.asked({"via_in_pad": "tabs"}, tabs.read)
        self.assertEqual(answer, (False, False))
        self.assertEqual(seen, ["L-756"])                               # asked, because the file says `tabs`

    def test_tabs_with_the_switch_on_is_a_via_in_a_tab_and_in_no_other_pad(self):
        with switched("L-756"):
            self.assertEqual(tabs.read({"via_in_pad": "tabs", "profile": "jlcpcb"}), (False, True))

    def test_the_placers_reader_takes_tabs_for_false_and_asks_no_switch(self):
        with switched("L-756"):
            self.assertEqual(self.asked({"via_in_pad": "tabs"}, tabs.plain), (False, []))

    def test_a_word_nobody_knows_is_an_error_of_the_input_not_true(self):
        for reader in (tabs.read, tabs.plain):
            for value in ("yes please", "Tabs", "true", 1):          # the word is true, false or `tabs` - nothing else
                with self.assertRaises(InputError, msg=repr(value)) as caught:
                    reader({"via_in_pad": value})
                self.assertIn("via_in_pad", str(caught.exception))


class TheTabsOfABoard(unittest.TestCase):
    def test_only_the_large_pad_in_the_fill_of_its_own_net_is_a_tab(self):
        board = Board.load(board_with([]))
        self.assertEqual(tabs.pads(board), {"Q1.1": "P"})

    def test_no_number_of_the_owners_file_goes_over_the_measures(self):
        """The owner's file names the word alone (the coordinator's ruling of 2026-12-06 04:20): the reader takes the
        board and nothing else, so a `tab_min_side_mm` beside the word cannot reach the measure."""
        board = Board.load(board_with([]))
        with self.assertRaises(TypeError):
            tabs.pads(board, {"via_in_pad": "tabs", "tab_min_side_mm": 1.0})
        with switched("L-756"):                                # the word beside it is read as before
            self.assertEqual(tabs.read({"via_in_pad": "tabs", "tab_min_side_mm": 1.0}), (False, True))

    def test_without_a_fill_there_is_no_tab(self):
        self.assertEqual(tabs.pads(Board.load(board_with([], filled=False))), {})

    def test_a_name_that_a_small_pad_carries_too_is_no_tabs_name(self):
        """Two pads of one footprint with one number: the exact check knows a pad by its name, so neither is given."""
        path = board_with([])
        text = path.read_text(encoding="utf-8")
        twin = ('(pad "1" smd rect (at 0 0) (size 6 5) (layers "F.Cu") (net 1 "P") (uuid "00000000-0000-4000-8000-000000000301"))\n'
                '\t\t(pad "1" smd rect (at 4 0) (size 1 1) (layers "F.Cu") (net 1 "P") (uuid "00000000-0000-4000-8000-000000000399"))')
        one = '(pad "1" smd rect (at 0 0) (size 6 5) (layers "F.Cu") (net 1 "P") (uuid "00000000-0000-4000-8000-000000000301"))'
        self.assertEqual(text.count(one), 1)
        path.write_text(text.replace(one, twin), encoding="utf-8")
        board = Board.load(path)
        self.assertEqual([pad.name for pad in checks_misc.tab_pads(board)], ["Q1.1"])     # the checker names the large one
        self.assertEqual(tabs.pads(board), {})                                             # ... its name is no tab's here

    def test_it_is_the_checkers_measure(self):
        board = Board.load(board_with([]))
        seen = []
        real = checks_misc.tab_pads

        def recording(*arguments, **more):
            seen.append((arguments, more))
            return real(*arguments, **more)

        with mock.patch.object(checks_misc, "tab_pads", recording):
            tabs.pads(board)
        self.assertEqual(len(seen), 1)
        self.assertIs(seen[0][0][0], board)
        self.assertEqual((len(seen[0][0]), seen[0][1]), (1, {}))      # the board alone: the 3.0 mm and the 0.9 are its own


class TheExactCheck(unittest.TestCase):
    """`Exact.tabs`: the hole of a via of the tab's own net over that tab is no problem; every other via in a pad is."""

    def setUp(self):
        self.router = isles.router_on(board_with([]), set())

    def kinds(self, candidate):
        return sorted({problem["type"] for problem in self.router.exact.check([candidate])})

    def test_without_tabs_every_via_in_a_pad_is_named(self):
        self.assertEqual(self.router.exact.tabs, {})
        self.assertEqual(self.kinds(via("P", 20.0, 20.0)), ["via_in_pad"])
        self.assertEqual(self.kinds(via("P", 16.0, 24.0)), ["via_in_pad"])

    def test_a_via_of_the_tabs_net_stands_in_the_tab(self):
        self.router.exact.tabs = {"Q1.1": "P"}
        self.assertEqual(self.kinds(via("P", 20.0, 20.0)), [])
        self.assertEqual(self.router._problems([via("P", 20.0, 20.0)]), [])          # ... and the router lays it
        self.assertEqual(self.kinds(via("P", 22.9, 22.4)), [])                         # its hole half over the tab's edge

    def test_a_via_of_another_net_does_not(self):
        self.router.exact.tabs = {"Q1.1": "P"}
        self.assertIn("via_in_pad", self.kinds(via("S", 20.0, 20.0)))

    def test_a_via_of_the_net_in_a_pad_that_is_no_tab_does_not(self):
        self.router.exact.tabs = {"Q1.1": "P"}
        self.assertEqual(self.kinds(via("P", 16.0, 24.0)), ["via_in_pad"])             # C1.1: a small pad of the net
        self.assertEqual(self.kinds(via("P", 27.5, 27.5)), ["via_in_pad"])             # Q2.1: large, outside its fill

    def test_a_name_with_another_net_lets_nothing_in(self):
        self.router.exact.tabs = {"Q1.1": "S"}                                         # (a caller's mistake stays harmless)
        self.assertEqual(self.kinds(via("P", 20.0, 20.0)), ["via_in_pad"])


class TheZonesTies(unittest.TestCase):
    """pcbx.route.islands with the tabs of the board: the zone under the tab is tied in it, the one under a small pad
    of the net stays."""

    def test_the_zone_under_the_tab_is_tied_in_the_tab(self):
        router = isles.router_on(board_with([isles.ZONE_UNDER]), {isles.ZONE_UNDER})
        router.exact.tabs = tabs.pads(router.board)
        told = islands.tie(router)
        self.assertEqual((told["vias"], told["left"]), (1, []))
        self.assertEqual(told["tied"][0]["in_pads"], ["Q1.1"])
        placed = router.board.vias[0]
        self.assertTrue(shapely.box(*BOXES[isles.ZONE_UNDER]).contains(shapely.Point(placed.x, placed.y).buffer(placed.size / 2.0)))

    def test_the_zone_under_a_small_pad_of_the_net_stays(self):
        router = isles.router_on(board_with([ZONE_SMALL]), {ZONE_SMALL})
        router.exact.tabs = tabs.pads(router.board)
        told = islands.tie(router)
        self.assertEqual((told["vias"], told["tied"]), (0, []))
        self.assertEqual(len(told["left"]), 1)
        self.assertIn("no tab of the net", told["left"][0]["why"])
        self.assertEqual(len(router.board.vias), 0)

    def test_without_the_tabs_the_zone_under_the_tab_stays(self):
        router = isles.router_on(board_with([isles.ZONE_UNDER]), {isles.ZONE_UNDER})
        told = islands.tie(router)
        self.assertEqual((told["vias"], len(told["left"])), (0, 1))
        self.assertNotIn("no tab", told["left"][0]["why"])


class ThePlacersReaders(unittest.TestCase):
    """The placement stage reads `tabs` as no via in a pad, with the switch on or off."""

    def test_the_model_reads_tabs_as_false_and_true_as_true(self):
        from pcbx.place import model
        with switched("L-756"):
            self.assertIs(model.profile_via_in_pad(Project.open(board_with([], owner=TABS_FILE))), False)
            self.assertIs(model.profile_via_in_pad(Project.open(board_with([], owner="manufacturing:\n  via_in_pad: true\n"))), True)
            self.assertIs(model.profile_via_in_pad(Project.open(board_with([]))), False)

    def test_the_stage_asks_the_reader_that_knows_no_tabs(self):
        seen = []

        class Seen(Exception):
            pass

        def recording(owner):
            seen.append(owner)
            raise Seen("the reader was asked")

        path = board_with([], filled=False, owner=TABS_FILE)
        folder = TMP / f"place_{uuid.uuid4().hex[:6]}"
        with switched("L-756"), mock.patch.object(tabs, "plain", recording):
            isles.run_command(["place", path, "--out", folder, "--no-images", "--time-limit", "120"])
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].get("via_in_pad"), "tabs")


@unittest.skipIf(QUICK, "slow: runs through the stage with KiCad")
class TheStageReadsTheOwnersWord(unittest.TestCase):
    """`pcbx route` on the board whose one loose zone lies wholly under the tab, the owner's file beside it."""

    def route(self, path: Path, switch: str):
        folder = TMP / f"run_{uuid.uuid4().hex[:6]}"
        with switched(switch):
            code, out, err = isles.run_command(["route", path, "--out", folder, "--no-images", "--time-limit", "300"])
        record = json.loads((folder / "run.json").read_text(encoding="utf-8")) if (folder / "run.json").is_file() else {}
        return code, folder, record, (out + err)[-600:]

    def test_tabs_with_the_switch_off_lays_no_via_in_a_pad(self):
        path = board_with([isles.ZONE_UNDER], filled=False, name="off", owner=TABS_FILE)
        code, folder, record, said = self.route(path, "")
        self.assertIn(code, (0, 1), said)
        self.assertNotIn("islands_tied", record)
        self.assertEqual(len(Board.load(folder / path.name).vias), 0)
        self.assertNotIn("via_in_pad: tabs", (folder / "log.txt").read_text(encoding="utf-8"))

    def test_tabs_with_the_switch_on_ties_the_zone_in_the_tab(self):
        path = board_with([isles.ZONE_UNDER], filled=False, name="on", owner=TABS_FILE)
        code, folder, record, said = self.route(path, "L-756")
        self.assertIn(code, (0, 1), said)
        fact = record["islands_tied"]
        self.assertEqual((fact["zones"], fact["vias"], fact["left"]), (1, 1, []), said)
        self.assertEqual(fact["tied"][0]["in_pads"], ["Q1.1"])
        self.assertEqual(record["gate"], {"ok": True, "breaks": []})
        self.assertIn("`via_in_pad: tabs` - a via of the run may stand in 1 pad(s)", (folder / "log.txt").read_text(encoding="utf-8"))
        from pcbx.checker import drc as checker_drc
        after = checker_drc.run(folder / path.name, parity=False, refill=True, work_dir=TMP / f"judged_{uuid.uuid4().hex[:6]}")
        self.assertEqual((after.get("errors_by_type") or {}).get("isolated_copper", 0), 0)

    def test_the_switch_on_without_the_owners_word_keeps_every_via_off_the_pads(self):
        path = board_with([isles.ZONE_UNDER], filled=False, name="plain")
        code, folder, record, said = self.route(path, "L-756")
        self.assertIn(code, (0, 1), said)
        fact = record["islands_tied"]
        self.assertEqual((fact["vias"], len(fact["left"])), (0, 1), said)
        self.assertEqual(len(Board.load(folder / path.name).vias), 0)


if __name__ == "__main__":
    unittest.main()
