"""
ONE MORE TRY OF A ROUND (task A-116, the hook B-313's via groups are written to; pcbx.nudge.path.route_rounds
`round_try`, pcbx.area.prove `_round_try`). Without KiCad and without a router:

  * without a hook a round is ONE route of the round's filled board - the model's board is filled once, read once;
  * the fill of a round gets ITS OWN IDS once, before it is read (task A-120: `own_ids` - what KiCad added to the file
    it wrote; the round's record says `added_by_kicad` only where KiCad added something);
  * with a hook the round is the hook's: it is called once, with keywords - `route`, `fresh`, `left`, `say`, `name`,
    `project`, `folder` -, `fresh()` reads the SAME filled file again and seeds it with the same seed, and the result,
    the board and what was tried are what the round keeps (`tries` only where something was tried);
  * the proof hands the rounds the ONE driver of every try (D-077: pcbx.area.tries.round_with) only where a try is
    on - the via groups where V2-VIA-GROUPS is on and pcbx.route.power has `asks_for_groups` and `trying`, the pair
    in legs where V2-ROUTE-PAIR-LEGS is on and pcbx.route.pairs has `asks` and `routing`, the rip-up inside an area
    where V2-AREA-RIPUP is on and pcbx.route.confined has `asks_for_ripup` and `ripping` (task A-122: B-318's try),
    in that order; its JSON shows `rounds[].tries` only in a round where a try was made.
"""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import Polygon

from pcbx import improve
from pcbx.area import Area
from pcbx.area import prove as prove_module
from pcbx.nudge import path

SQUARE = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])


class Stage:
    """`route_rounds` with stand-ins: a filler that counts its calls, boards that remember their seed, a router that
    returns what the test says."""

    def __init__(self, open_rows=()):
        self.filled = []
        self.owned = []                 # every `own_ids`: (the fill, the model's board, how many boards were read by then)
        self.added = {"derived": 0, "left": 0}      # what KiCad added to the fill (pcbx.ids.own's answer)
        self.loaded = []
        self.routed = []
        self.said = []
        self.open_rows = list(open_rows)

    def fill(self, board, project, folder):
        self.filled.append(Path(folder))
        return Path(folder) / "filled.kicad_pcb"

    def own(self, filled, board, say, name):
        self.owned.append((Path(filled), board, len(self.loaded)))
        if self.added["derived"] or self.added["left"]:
            say(f"{name}: KiCad added something")
        return dict(self.added)

    def load(self, file):
        board = SimpleNamespace(file=Path(file), seed=None)
        board.seed_uuids = lambda seed, board=board: setattr(board, "seed", seed)
        self.loaded.append(board)
        return board

    def confined(self, board, *args, **kwargs):
        self.routed.append((board, kwargs.get("time_limit_s")))
        return {"open": list(self.open_rows), "exits": [], "totals": {}, "board": len(self.routed)}

    def rounds(self, round_try=None, time_limit_s=None):
        model = SimpleNamespace(board="the model's board", mark=lambda: 0, take_back=lambda mark: 0)
        self.project = SimpleNamespace(pro=None, dru=None)
        with mock.patch.object(path, "filled_copy", side_effect=self.fill), \
                mock.patch.object(path, "own_ids", side_effect=self.own), \
                mock.patch.object(path.Board, "load", side_effect=self.load), \
                mock.patch.object(path, "Rules", return_value=None):
            return path.route_rounds(self.project, model, None, {}, {}, {}, keep_in=SQUARE, layers=["F.Cu"], nets=None,
                                     exits=[], closed=[], work_dir=Path("work"), time_limit_s=time_limit_s, began=0.0,
                                     say=self.said.append, name="area x",
                                     confined_module=SimpleNamespace(confined=self.confined), round_try=round_try)


class TestARoundAsItWas(unittest.TestCase):
    def test_without_a_hook_a_round_is_one_route_of_one_board(self):
        stage = Stage()
        rounds, stands, kept = stage.rounds()
        self.assertEqual((len(rounds), stands), (1, 1))
        self.assertEqual(stage.filled, [Path("work") / "round_1"])                  # filled once
        self.assertEqual([(board.file, board.seed) for board in stage.loaded],
                         [(Path("work") / "round_1" / "filled.kicad_pcb", "area x/1")])
        self.assertEqual([board for board, _left in stage.routed], [kept])          # ... read once, routed once
        self.assertNotIn("tries", rounds[0])
        self.assertIsNone(stage.routed[0][1])                                        # no limit: none is handed on

    def test_the_fill_of_a_round_gets_its_own_ids_once_before_it_is_read(self):
        # A-120: what KiCad added when it wrote the fill has an id of its own BEFORE the round reads that file -
        # the uuids of the round's copper hang on the file's sha256 (pcbx.nudge.path.own_ids, pcbx.ids.own)
        stage = Stage()
        rounds, _stands, _kept = stage.rounds()
        self.assertEqual(stage.owned, [(Path("work") / "round_1" / "filled.kicad_pcb", "the model's board", 0)])
        self.assertNotIn("added_by_kicad", rounds[0])                                # KiCad added nothing: no word of it
        self.assertEqual(stage.said, [line for line in stage.said if "KiCad added" not in line])

    def test_a_round_says_what_kicad_added_to_its_fill(self):
        stage = Stage()
        stage.added = {"derived": 68, "left": 0}
        rounds, _stands, _kept = stage.rounds()
        self.assertEqual(rounds[0]["added_by_kicad"], {"derived": 68, "left": 0})
        self.assertEqual([line for line in stage.said if "KiCad added" in line], ["area x: KiCad added something"])

    def test_without_a_hook_the_route_gets_what_was_left_when_the_round_began(self):
        stage = Stage()
        clock = iter([10.0, 40.0, 41.0, 42.0, 43.0, 44.0, 45.0, 46.0])               # the fill takes its seconds

        with mock.patch.object(path.time, "perf_counter", side_effect=lambda: next(clock)):
            stage.rounds(time_limit_s=100.0)
        self.assertEqual(stage.routed[0][1], 90.0)                                   # 100 - 10: read BEFORE the fill, as it was


class TestTheHook(unittest.TestCase):
    def test_the_round_is_what_the_hook_returns(self):
        stage = Stage()
        seen = {}

        def round_try(**given):
            seen.update(given)
            plain = given["fresh"]()
            first = given["route"](plain)
            again = given["fresh"]()
            second = given["route"](again, left=7.0)
            return second, again, [{"name": "groups", "stood": "groups", "failing": [len(first["open"]), len(second["open"])],
                                    "errors": [0, 0], "why": "fewer"}]

        rounds, stands, kept = stage.rounds(round_try=round_try, time_limit_s=100.0)
        self.assertEqual(sorted(seen), ["folder", "fresh", "left", "name", "project", "route", "say"])
        self.assertEqual((seen["name"], seen["folder"], seen["project"]), ("area x, round 1", Path("work") / "round_1", stage.project))
        self.assertLessEqual(seen["left"], 100.0)
        seen["say"]("a word of the hook")
        self.assertIn("a word of the hook", stage.said)
        # the model's board was filled ONCE - and that fill got its own ids once, before either board was read
        # (A-120); both boards are that file read again, with one seed
        self.assertEqual(stage.filled, [Path("work") / "round_1"])
        self.assertEqual([(file, read) for file, _board, read in stage.owned], [(Path("work") / "round_1" / "filled.kicad_pcb", 0)])
        self.assertEqual(len(stage.loaded), 2)
        self.assertEqual({(board.file, board.seed) for board in stage.loaded},
                         {(Path("work") / "round_1" / "filled.kicad_pcb", "area x/1")})
        self.assertIsNot(stage.loaded[0], stage.loaded[1])
        # `route(board)` routes that board with the time that is left WHEN IT IS CALLED; `route(board, left=)` with the
        # hook's own seconds
        self.assertEqual([board for board, _left in stage.routed], stage.loaded)
        self.assertEqual(stage.routed[1][1], 7.0)
        self.assertLessEqual(stage.routed[0][1], seen["left"])
        self.assertGreater(stage.routed[0][1], seen["left"] - 5.0)
        # what stands is the hook's: its result, its board, what it tried
        self.assertIs(kept, stage.loaded[1])
        self.assertEqual(rounds[0]["result"]["board"], 2)
        self.assertEqual(rounds[0]["tries"], [{"name": "groups", "stood": "groups", "failing": [0, 0], "errors": [0, 0],
                                            "why": "fewer"}])

    def test_a_hook_that_tried_nothing_leaves_no_key(self):
        stage = Stage()

        def round_try(**given):
            board = given["fresh"]()
            return given["route"](board), board, None

        rounds, _stands, kept = stage.rounds(round_try=round_try)
        self.assertNotIn("tries", rounds[0])
        self.assertIs(kept, stage.loaded[0])
        self.assertEqual(len(stage.routed), 1)

    def test_the_hook_is_called_once_a_round(self):
        calls = []

        def round_try(**given):
            calls.append(given["name"])
            board = given["fresh"]()
            return given["route"](board), board, None

        stage = Stage(open_rows=[{"net": "/A", "ends": ["U1.1", "R1.1"]}])
        with mock.patch.object(path, "_nudges", return_value=[]):
            # a plan, so that the rounds go on to the nudge - which moves nothing here: one round
            model = SimpleNamespace(board=None, mark=lambda: 0, take_back=lambda mark: 0)
            with mock.patch.object(path, "filled_copy", side_effect=stage.fill), \
                    mock.patch.object(path, "own_ids", side_effect=stage.own), \
                    mock.patch.object(path.Board, "load", side_effect=stage.load), \
                    mock.patch.object(path, "Rules", return_value=None):
                rounds, _stands, _kept = path.route_rounds(
                    SimpleNamespace(pro=None, dru=None), model, object(), {}, {}, {}, keep_in=SQUARE, layers=["F.Cu"],
                    nets=None, exits=[], closed=[], work_dir=Path("work"), time_limit_s=None, began=0.0,
                    say=stage.said.append, name="area x", confined_module=SimpleNamespace(confined=stage.confined),
                    round_try=round_try)
        self.assertEqual((len(rounds), calls), (1, ["area x, round 1"]))


class TestTheProofsSide(unittest.TestCase):
    def switched(self, state):
        # the groups' try ALONE: the other two tries are off here whatever the tree keeps (V2-AREA-RIPUP was kept on
        # 2026-12-11 - `real` would answer yes for it and `_tries()` would hold the rip-up too)
        real = improve.on
        others = (prove_module.PAIR_LEGS_SWITCH, prove_module.AREA_RIPUP_SWITCH)

        def on(change):
            return state if change == prove_module.VIA_GROUPS_SWITCH else False if change in others else real(change)

        return mock.patch.object(improve, "on", side_effect=on)

    def test_the_groups_are_a_try_only_with_their_switch_and_their_two_names(self):
        from pcbx.area import tries
        from pcbx.route import power

        def asks(result):
            return []

        def trying():
            return None

        with self.switched(False), mock.patch.object(power, "asks_for_groups", asks, create=True), \
                mock.patch.object(power, "trying", trying, create=True):
            self.assertEqual(prove_module._tries(), [])                              # the switch off: no try
            self.assertIsNone(prove_module._round_try())                             # ... and a round is one route
        with self.switched(True), mock.patch.object(power, "asks_for_groups", asks, create=True), \
                mock.patch.object(power, "trying", trying, create=True):
            found = prove_module._tries()
            self.assertEqual([(one.name, one.asks, one.routing) for one in found], [("via_groups", asks, trying)])
            self.assertIsInstance(found[0], tries.Try)
            self.assertTrue(callable(prove_module._round_try()))                     # the ONE driver, for that try
        if not (hasattr(power, "asks_for_groups") and hasattr(power, "trying")):     # a tree before B-313: no such try
            with self.switched(True):
                self.assertEqual(prove_module._tries(), [])
                self.assertIsNone(prove_module._round_try())
        with self.switched(True), mock.patch.object(power, "asks_for_groups", asks, create=True), \
                mock.patch.object(power, "round_with_groups", object(), create=True):
            if not hasattr(power, "trying"):                                         # one name alone is no try
                self.assertEqual(prove_module._tries(), [])
        self.assertEqual(prove_module.VIA_GROUPS_SWITCH, "V2-VIA-GROUPS")

    def test_the_pair_in_legs_is_the_second_try_by_its_own_two_names(self):
        import sys
        from types import ModuleType
        from pcbx.route import power
        real = improve.on
        both = (prove_module.VIA_GROUPS_SWITCH, prove_module.PAIR_LEGS_SWITCH)

        def names(**given):
            module = ModuleType("pcbx.route.pairs")
            for name, value in given.items():
                setattr(module, name, value)
            return mock.patch.dict(sys.modules, {"pcbx.route.pairs": module})

        def asks(result):
            return []

        def routing():
            return None

        rip_up = prove_module.AREA_RIPUP_SWITCH                                     # kept on 2026-12-11: off for this test of two
        with mock.patch.object(improve, "on", side_effect=lambda change: True if change in both else
                               False if change == rip_up else real(change)), \
                mock.patch.object(power, "asks_for_groups", asks, create=True), \
                mock.patch.object(power, "trying", routing, create=True):
            with names(asks=asks, routing=routing):
                self.assertEqual([one.name for one in prove_module._tries()], ["via_groups", "pair_legs"])   # in this order
            with names(asks=asks):                                                   # one name alone is no try
                self.assertEqual([one.name for one in prove_module._tries()], ["via_groups"])
        with mock.patch.object(improve, "on", side_effect=lambda change: change == prove_module.PAIR_LEGS_SWITCH or
                               (False if change in (prove_module.VIA_GROUPS_SWITCH, rip_up) else real(change))):
            with names(asks=asks, routing=routing):
                found = prove_module._tries()
                self.assertEqual([(one.name, one.asks, one.routing) for one in found], [("pair_legs", asks, routing)])
        self.assertEqual(prove_module.PAIR_LEGS_SWITCH, "V2-ROUTE-PAIR-LEGS")
        self.assertEqual([entry[:3] for entry in prove_module.TRIES],
                         [("via_groups", "V2-VIA-GROUPS", "pcbx.route.power"), ("pair_legs", "V2-ROUTE-PAIR-LEGS", "pcbx.route.pairs"),
                          ("ripup", "V2-AREA-RIPUP", "pcbx.route.confined")])

    def test_the_rip_up_inside_an_area_is_the_third_try_by_its_own_two_names(self):
        # B-318 (BUILDER-B): `asks_for_ripup(result)` and `ripping()` of pcbx.route.confined, behind V2-AREA-RIPUP. The
        # try is looked up BY NAME and only while its switch is tried: this record stands in a tree before B-318 and
        # in one after it (a stand-in module says which names the tree has)
        import sys
        from types import ModuleType
        real = improve.on
        others = (prove_module.VIA_GROUPS_SWITCH, prove_module.PAIR_LEGS_SWITCH)

        def names(**given):
            module = ModuleType("pcbx.route.confined")
            for name, value in given.items():
                setattr(module, name, value)
            return mock.patch.dict(sys.modules, {"pcbx.route.confined": module})

        def asks(result):
            return []

        def ripping():
            return None

        def only_the_rip_up(change):
            return True if change == prove_module.AREA_RIPUP_SWITCH else False if change in others else real(change)

        with mock.patch.object(improve, "on", side_effect=only_the_rip_up):
            with names(asks_for_ripup=asks, ripping=ripping):
                found = prove_module._tries()
                self.assertEqual([(one.name, one.asks, one.routing) for one in found], [("ripup", asks, ripping)])
            with names(asks_for_ripup=asks):                                         # one name alone is no try
                self.assertEqual(prove_module._tries(), [])
            with names():                                                            # a tree before B-318: the function is
                self.assertEqual(prove_module._tries(), [])                          # absent - no such try, and no error
                self.assertIsNone(prove_module._round_try())                         # ... a round is one route, as ever
        with mock.patch.object(improve, "on", side_effect=lambda change: False if change == prove_module.AREA_RIPUP_SWITCH
                               else real(change)):
            with names(asks_for_ripup=asks, ripping=ripping):                        # the switch off: the names are not asked
                self.assertNotIn("ripup", [one.name for one in prove_module._tries()])
        # all three on, each with its two names: in the order they are made
        from pcbx.route import power
        every = others + (prove_module.AREA_RIPUP_SWITCH,)
        pairs = ModuleType("pcbx.route.pairs")
        pairs.asks, pairs.routing = asks, ripping
        with mock.patch.object(improve, "on", side_effect=lambda change: True if change in every else real(change)),                 mock.patch.object(power, "asks_for_groups", asks, create=True),                 mock.patch.object(power, "trying", ripping, create=True),                 mock.patch.dict(sys.modules, {"pcbx.route.pairs": pairs}), names(asks_for_ripup=asks, ripping=ripping):
            self.assertEqual([one.name for one in prove_module._tries()], ["via_groups", "pair_legs", "ripup"])
        self.assertEqual(prove_module.AREA_RIPUP_SWITCH, "V2-AREA-RIPUP")

    def test_the_driver_gets_kicads_word_and_the_nets_that_wait(self):
        from pcbx.area import tries
        seen = {}

        def round_with(found, errors_of=None, waits=()):
            seen.update(tries=found, errors_of=errors_of, waits=list(waits))
            return "the driver"

        one = tries.Try("x", lambda result: [])
        word = object()
        with mock.patch.object(prove_module, "_tries", return_value=[one]), \
                mock.patch.object(prove_module.tries_module, "round_with", side_effect=round_with):
            self.assertEqual(prove_module._round_try(word, ["GND"]), "the driver")
        self.assertEqual((seen["tries"], seen["errors_of"], seen["waits"]), ([one], word, ["GND"]))

    def test_the_json_shows_the_tries_only_in_the_round_that_made_them(self):
        found = {"pins": [], "unserved": [], "budget": {}, "edge_mm": 48.0, "nets": {}}
        tried = [{"name": "via_groups", "stood": "plain", "asked_by": ["+5V | U1.1 - C1.1"], "failing": [2, 1], "errors": [0, 1],
                  "more": {"clearance": [0, 1]}, "why": "KiCad counts an error more"}]
        rounds = [{"number": 1, "seconds": 0.0, "nudges": [], "open": 0, "exits_missed": 0, "tries": tried,
                   "result": {"open": [], "exits": [], "totals": {}}},
                  {"number": 2, "seconds": 0.0, "nudges": [], "open": 0, "exits_missed": 0,
                   "result": {"open": [], "exits": [], "totals": {}}}]
        area = Area("x", [(0, 0), (10, 0), (10, 10), (0, 10)], ["F.Cu", "B.Cu"], [])
        told = prove_module.Proof(area, None, None, found, rounds, 2, 0.0, [], []).as_dict()["rounds"]
        self.assertEqual([entry.get("tries") for entry in told], [tried, None])
        self.assertNotIn("tries", told[1])
        self.assertNotIn("via_groups", told[0])
        self.assertEqual([entry["stands"] for entry in told], [False, True])


if __name__ == "__main__":
    unittest.main()
