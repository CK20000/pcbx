"""
B-367 (switch L-763) - behind a routing backend the retry list asks every net the backend left open ONCE, plainly, before
it takes anything up.

Why (BUILDER-B's row of video_4layer.route with fastroute, 2026-12-06, read by CHECKER-V): the backend came back with
162 nets open; the stage then calls pcbx.route.recovery.recover and nothing else, and `recover` does for each open net AT
ONCE again -> a neck -> a rip-up. A first ask takes 2.6 s in the mean, a rip-up with its putting back about 27 s: in
874 s the list reached 55 of its 164 nets, took 25 of 26 rip-ups back and never asked 109 nets at all. With the own
backend this does not arise - Router.route_all has asked every net once, short ones first, before the list starts.

  * every net that has only the backend's sentence is asked before the first rip-up is tried - short nets first, as
    Router.route_all asks them; on the files before the change the first net's rip-up stands before the second net's ask;
  * a net asked that way is not asked 'again' in the passes (the board has only gained copper: the same question) -
    unless a rip-up was kept since;
  * the clock ends the asking as it ends the list;
  * a net with this router's own sentence is as before - the same calls in the same order - and there the switch is not
    asked; with the switch off the list is what it was;
  * on a board: a net that cannot be laid stands first in the list, two that can behind it, and the clock is over when
    the first rip-up has been tried - the two are on the board with the switch, and were never asked without it;
  * in the stage (`pcbx route --backend ...` itself, with a stand-in for the backend that lays every second net with
    the own router and leaves the others): the nets it left are asked first, each once, and the log says so; without
    the switch the run is what it was; the judge takes both boards. This one needs KiCad and a board of the bench
    (synth_unknown_parts.route) and is left out with PCBX_QUICK=1.
"""
import io
import json
import os
import re
import shutil
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from pcbx import cli, improve
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import recovery, ripup
from pcbx.route import run as run_module
from pcbx.route.core import Router

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "pcbx" / "_runs" / "c" / f"ask_first_test_{uuid.uuid4().hex[:8]}"
NOTHING_KEPT = OUT / "nothing_kept.yaml"
SWITCH = "L-763"
ON = {"PCBX_TRY": SWITCH, "PCBX_IMPROVEMENTS_FILE": str(NOTHING_KEPT)}
OFF = {"PCBX_TRY": "", "PCBX_IMPROVEMENTS_FILE": str(NOTHING_KEPT)}
LEFT = "no path: left open by the backend fastroute"       # what pcbx.route.run._through_backend writes for such a net
OWN = "exact check: clearance against pad U3.3 (0.17 mm, needs 0.2 mm) at (12.0, 15.0)"      # a sentence of the router itself
QUICK = os.environ.get("PCBX_QUICK") == "1"
STAGE_BOARD = "synth_unknown_parts"                         # five nets, none of them critical: N1 ... N5


def setUpModule():
    OUT.mkdir(parents=True, exist_ok=True)
    NOTHING_KEPT.write_text("kept: []\n", encoding="utf-8")


def tearDownModule():
    shutil.rmtree(OUT, ignore_errors=True)


# ------------------------------------------------------------------------------------------------ a router that only answers
class _Pad:
    def __init__(self, x: float, y: float):
        self.pos = (x, y)


class _Board:
    copper_zones = ()

    def __init__(self, pads: dict):
        self._pads = pads

    def net_pads(self) -> dict:
        return self._pads


class Answers:
    """Stands in for the Router where only the ORDER of the list is looked at: `nets` - {name: (pads, connections open,
    sentence, [connections open after each ask ...])}; an ask without an answer left leaves the net as it is. `calls`
    holds ("ask", net) for every route_net and ("rip", net) for every rip-up the list tries (see `the_list`)."""

    def __init__(self, nets: dict):
        self.board = _Board({name: [_Pad(*place) for place in spec[0]] for name, spec in nets.items()})
        self.results = {name: {"net": name, "connections": spec[1], "routed": 0, "open": spec[1], "tries": 1, "items": [],
                               "reasons": [spec[2]] if spec[1] else []} for name, spec in nets.items()}
        self.answers = {name: list(spec[3]) for name, spec in nets.items()}
        self.calls = []

    def route_net(self, net: str) -> dict:
        self.calls.append(("ask", net))
        before = self.results[net]
        still = self.answers[net].pop(0) if self.answers[net] else before["open"]
        self.results[net] = {"net": net, "connections": before["connections"], "routed": before["connections"] - still, "open": still,
                             "tries": 1, "items": [], "reasons": [OWN] if still else []}
        return self.results[net]


def the_list(router: Answers, environment: dict, kept=(), time_left=None, nets=None):
    """recover() on `router` with the neck and the rip-up answered here: no pad leaves by a neck; a rip-up for a net in
    `kept` is kept and closes the net, every other one is taken back. -> (summary, the switches asked)"""
    def rip(router_, net, base, depth=6, route=None):
        router_.calls.append(("rip", net))
        if net in kept:
            router_.results[net] = dict(router_.results[net], open=0, reasons=[])
            return {"ok": True, "ripped": ["OTHER"], "kept": True, "open_before": 1, "open_after": 0, "reason": ""}
        return {"ok": False, "ripped": ["OTHER"], "kept": False, "open_before": 1, "open_after": 1, "reason": "taking up OTHER: undone"}

    no_neck = {"ok": False, "necks": [], "items": [], "reason": "no pad of the net can leave by a neck"}
    with mock.patch.dict(os.environ, environment), mock.patch.object(improve, "_used", []), \
            mock.patch.object(recovery, "_boxed_in", return_value=False), \
            mock.patch.object(recovery, "neck_down", return_value=no_neck), \
            mock.patch.object(recovery.ripup_module, "rip_and_reroute", side_effect=rip):
        summary = recovery.recover(router, None, nets=nets, time_left=time_left)
        # (B-329's switch is asked wherever a pass leaves a net open - pcbx/tests/test_route_recovery.py says when; what
        #  is compared here is every OTHER switch the list asked)
        return summary, [name for name in improve.used() if name != recovery.GROUP_RIPUP]


def left_by_the_backend():
    """Four nets as a backend leaves them, in the order the stage wrote them down: DEAR stays open whatever is asked,
    LONG and SHORT close at their first ask, MID stays open. Their spans: SHORT 2, MID 4, DEAR 6, LONG 9."""
    return Answers({"DEAR": ([(10, 10), (16, 10)], 1, LEFT, []),
                    "LONG": ([(10, 12), (19, 12)], 2, LEFT, [0]),
                    "SHORT": ([(10, 14), (12, 14)], 1, LEFT, [0]),
                    "MID": ([(10, 16), (13, 17)], 1, LEFT, [])})


class TestTheOrderOfTheList(unittest.TestCase):
    def test_every_net_the_backend_left_open_is_asked_before_the_first_rip_up(self):
        router = left_by_the_backend()
        summary, asked = the_list(router, ON)
        first_rip = next(number for number, call in enumerate(router.calls) if call[0] == "rip")
        self.assertEqual({net for kind, net in router.calls[:first_rip] if kind == "ask"}, {"DEAR", "LONG", "SHORT", "MID"},
                         f"a rip-up was tried before every net had been asked once: {router.calls}")
        self.assertEqual(asked, [SWITCH])
        self.assertEqual(sorted(summary["closed"]), ["LONG", "SHORT"])
        self.assertEqual(summary["tried"], ["SHORT", "MID", "DEAR", "LONG"])
        self.assertEqual((router.results["LONG"]["open"], router.results["SHORT"]["open"]), (0, 0))

    def test_short_nets_first_as_route_all_asks_them(self):
        router = left_by_the_backend()
        the_list(router, ON)
        self.assertEqual(router.calls[:4], [("ask", "SHORT"), ("ask", "MID"), ("ask", "DEAR"), ("ask", "LONG")])
        # two nets of one span: by their names, as Router.route_all sorts (span, name)
        router = Answers({"B": ([(10, 10), (14, 10)], 1, LEFT, []), "A": ([(10, 12), (14, 12)], 1, LEFT, [])})
        the_list(router, ON)
        self.assertEqual(router.calls[:2], [("ask", "A"), ("ask", "B")])

    def test_a_net_asked_that_way_is_not_asked_again_in_the_passes(self):
        router = left_by_the_backend()
        summary, _asked = the_list(router, ON)
        for net in ("DEAR", "LONG", "SHORT", "MID"):
            self.assertEqual(router.calls.count(("ask", net)), 1, f"{net}: {router.calls}")
        # what is still open goes on to its rip-up as before - in the order of the list, once a pass while nothing is gained
        self.assertEqual(router.calls[4:], [("rip", "DEAR"), ("rip", "MID")])
        self.assertEqual(summary["tries"], {"SHORT": 1, "MID": 2, "DEAR": 2, "LONG": 1})

    def test_after_a_kept_rip_up_the_nets_are_asked_again(self):
        router = left_by_the_backend()
        the_list(router, ON, kept=("DEAR",))
        # DEAR's rip-up is kept: copper has left its place - MID, behind it in the list, is asked again before its own rip-up
        self.assertEqual(router.calls[4:7], [("rip", "DEAR"), ("ask", "MID"), ("rip", "MID")])
        # the second pass (the first gained something): nothing was kept since MID's last ask - no third ask
        self.assertEqual(router.calls[7:], [("rip", "MID")])

    def test_the_clock_ends_the_asking(self):
        router = left_by_the_backend()
        looks = []

        def time_left():
            looks.append(1)
            return 1.0 if len(looks) <= 2 else 0.0

        summary, _asked = the_list(router, ON, time_left=time_left)
        self.assertEqual(router.calls, [("ask", "SHORT"), ("ask", "MID")])
        self.assertEqual((summary["tried"], summary["closed"], summary["ripped"]), (["SHORT", "MID"], ["SHORT"], []))
        self.assertTrue(router.results["LONG"]["reasons"][0].startswith("no path: left open by the backend"))

    def test_only_the_nets_the_list_was_given(self):
        router = left_by_the_backend()
        the_list(router, ON, nets=["SHORT", "DEAR"])
        self.assertEqual([net for kind, net in router.calls if kind == "ask"], ["SHORT", "DEAR"])


class TestWhatIsAsBefore(unittest.TestCase):
    # the first pass in the order the nets were written down - each net's rip-up at once; the second pass because the first
    # closed something
    AS_IT_WAS = [("ask", "DEAR"), ("rip", "DEAR"), ("ask", "LONG"), ("ask", "SHORT"), ("ask", "MID"), ("rip", "MID"),
                 ("ask", "DEAR"), ("rip", "DEAR"), ("ask", "MID"), ("rip", "MID")]

    def test_with_the_switch_off_the_list_is_what_it_was(self):
        router = left_by_the_backend()
        summary, asked = the_list(router, OFF)
        self.assertEqual(router.calls, self.AS_IT_WAS)
        self.assertEqual(asked, [SWITCH], "asked where a net with the backend's sentence waits, and only there")
        self.assertEqual(summary["tried"], ["DEAR", "LONG", "SHORT", "MID"])
        self.assertEqual(summary["tries"], {"DEAR": 2, "LONG": 1, "SHORT": 1, "MID": 2})

    def test_a_net_with_the_routers_own_sentence_is_as_before_and_the_switch_is_not_asked(self):
        def own():
            return Answers({"DEAR": ([(10, 10), (16, 10)], 1, OWN, []),
                            "LONG": ([(10, 12), (19, 12)], 2, OWN, [0]),
                            "SHORT": ([(10, 14), (12, 14)], 1, OWN, [0]),
                            "MID": ([(10, 16), (13, 17)], 1, OWN, [])})

        seen = {}
        for name, environment in (("on", ON), ("off", OFF)):
            router = own()
            summary, asked = the_list(router, environment)
            self.assertEqual(asked, [], f"{name}: the own first pass asked every net - nothing for the switch to move")
            seen[name] = (router.calls, summary)
        self.assertEqual(seen["on"], seen["off"])
        self.assertEqual(seen["on"][0], self.AS_IT_WAS)

    def test_a_list_of_both_kinds_asks_first_only_what_the_backend_left(self):
        """A supply net of the critical stage that is still open stands on the list too (`retry_also`): it has this
        router's sentence and is asked in the passes as ever."""
        router = Answers({"+5V": ([(10, 10), (11, 10)], 1, OWN, []),
                          "SHORT": ([(10, 14), (12, 14)], 1, LEFT, [0]),
                          "MID": ([(10, 16), (13, 17)], 1, LEFT, [])})
        the_list(router, ON)
        self.assertEqual(router.calls, [("ask", "SHORT"), ("ask", "MID"), ("ask", "+5V"), ("rip", "+5V"), ("rip", "MID")])


# ------------------------------------------------------------------------------------------------ on a board
HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "A")
	(net 2 "D")
	(net 3 "X")
	(net 4 "WALL")
"""
NETS = {"A": 1, "D": 2, "X": 3, "WALL": 4}


def one_sided_board() -> Board:
    """10 x 10 mm, the back all copper of WALL (no via anywhere): a wall across the board with one lane; A has a pad on
    either side of it, D two pads on one side, X a pad shut in a box of WALL without an opening and one outside."""
    pads = [("A1", 12, 15, "A"), ("A2", 18, 15, "A"), ("D1", 16.5, 18, "D"), ("D2", 19, 18, "D"), ("X1", 12.5, 12.2, "X"), ("X2", 18, 12.2, "X")]
    text = HEAD
    for number, (ref, x, y, net) in enumerate(pads):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {NETS[net]} "{net}") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = OUT / f"board_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "tiny.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    for start, end in (((15, 14.6), (15, 10.8)), ((15, 15.4), (15, 19.2)),                              # the wall and its lane
                       ((11.8, 11.5), (13.2, 11.5)), ((13.2, 11.5), (13.2, 12.9)), ((13.2, 12.9), (11.8, 12.9)), ((11.8, 12.9), (11.8, 11.5))):
        board.add_track("WALL", "F.Cu", start, end, 0.2)
    for y in (11.0, 12.5, 14.0, 15.5, 17.0, 18.5):                                                      # the back: copper everywhere
        board.add_track("WALL", "B.Cu", (10.9, y), (19.1, y), 1.6)
    board.add_track("WALL", "B.Cu", (10.9, 19.4), (19.1, 19.4), 1.0)
    return board


def as_a_backend_leaves_them(router: Router, nets) -> None:
    """The results pcbx.route.run._through_backend writes for the nets its backend left open, in that order."""
    for net in nets:
        open_now = max(0, len(router.groups(net)) - 1)
        router.results[net] = {"net": net, "connections": open_now, "routed": 0, "open": open_now, "tries": 1, "items": [],
                               "reasons": [LEFT] if open_now else []}


class TestOnABoard(unittest.TestCase):
    def the_list(self, environment: dict):
        board = one_sided_board()
        router = Router(board, Rules(board, None, None))
        as_a_backend_leaves_them(router, ["X", "A", "D"])               # the net that cannot be laid stands first
        base = ripup.Base(router)                                       # made behind the adoption, as the stage makes it
        calls = []
        ask, rip = router.route_net, ripup.rip_and_reroute

        def asked(net, *arguments, **named):
            calls.append(("ask", net))
            return ask(net, *arguments, **named)

        def ripped(router_, net, *arguments, **named):
            calls.append(("rip", net))
            return rip(router_, net, *arguments, **named)

        router.route_net = asked
        with mock.patch.dict(os.environ, environment), mock.patch.object(improve, "_used", []), \
                mock.patch.object(recovery.ripup_module, "rip_and_reroute", side_effect=ripped):
            # the clock of this scene: over as soon as the first rip-up has been tried
            summary = recovery.recover(router, base, nets=["X", "A", "D"], time_left=lambda: 0.0 if ("rip", "X") in calls else 1.0)
        return board, router, calls, summary

    def test_the_scene_is_what_it_says(self):
        board = one_sided_board()
        router = Router(board, Rules(board, None, None))
        self.assertEqual(router.route_net("X")["open"], 1)              # shut in its box
        self.assertEqual(router.route_net("A")["open"], 0)              # through the lane
        self.assertEqual(router.route_net("D")["open"], 0)
        self.assertEqual([via for via in board.vias], [])
        self.assertTrue(all(track.layer == "F.Cu" for track in board.tracks if track.net in ("A", "D", "X")))

    def test_without_the_switch_the_two_cheap_nets_are_never_asked(self):
        board, router, calls, summary = self.the_list(OFF)
        self.assertEqual(calls[0], ("ask", "X"))
        self.assertIn(("rip", "X"), calls)
        self.assertEqual([call for call in calls if call[1] in ("A", "D")], [])
        self.assertEqual([track for track in board.tracks if track.net in ("A", "D")], [])
        self.assertEqual(router.results["A"]["reasons"], [LEFT])
        self.assertEqual(summary["closed"], [])

    def test_with_the_switch_they_are_on_the_board_before_the_first_rip_up(self):
        board, router, calls, summary = self.the_list(ON)
        first_rip = calls.index(("rip", "X"))
        self.assertEqual([net for kind, net in calls[:first_rip] if kind == "ask"][:3], ["D", "X", "A"])       # spans 2.5, 5.5, 6
        self.assertEqual(sorted(summary["closed"]), ["A", "D"])
        self.assertEqual((router.results["A"]["open"], router.results["D"]["open"], router.results["X"]["open"]), (0, 0, 1))
        self.assertTrue([track for track in board.tracks if track.net == "A"])
        self.assertTrue([track for track in board.tracks if track.net == "D"])
        self.assertNotIn(LEFT, router.results["X"]["reasons"])           # X has the router's own sentence now


# ------------------------------------------------------------------------------------------------ in the stage
class HalfTheNets:
    """A routing backend for the test: the own router on the copy it is handed, for every second net of those it is
    given; the others it leaves as they are. What it brings back is taken over as any backend's board is."""
    NAME = "half"

    def __init__(self):
        self.left = []

    def available(self):
        return True, "a stand-in of the test"

    def run(self, board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, **_more) -> dict:
        from pcbx.route.backends import own
        mine = sorted(nets)[::2]
        self.left = sorted(set(nets) - set(mine))
        result = own.run(board_path, out_path, mine, sorted(set(protected) | set(self.left)), rules, layer_plan,
                         min(60.0, float(time_limit_s)), log_path)
        result["failed_nets"] = sorted(set(result.get("failed_nets") or []) | set(self.left))
        result["backend"] = self.NAME
        return result


@unittest.skipIf(QUICK, "PCBX_QUICK=1: the run through the stage is left out")
class TestInTheStage(unittest.TestCase):
    def route(self, switches: str):
        sources = sorted((ROOT / "bench" / "boards" / STAGE_BOARD / "route").glob("*.kicad_pcb"))
        if not sources:
            self.skipTest(f"bench/boards/{STAGE_BOARD}/route is not below {ROOT}")
        folder = OUT / f"stage_{uuid.uuid4().hex[:6]}"
        stand_in, real_backend, asked, real_on = HalfTheNets(), run_module._backend, [], improve.on

        def recording(change_id):                             # (run.json's `used` is the whole process's, not this run's)
            asked.append(change_id)
            return real_on(change_id)

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"PCBX_TRY": switches, "PCBX_IMPROVEMENTS_FILE": str(NOTHING_KEPT)}), \
                mock.patch.object(improve, "on", recording), \
                mock.patch.object(run_module, "_backend", lambda name: stand_in if name == stand_in.NAME else real_backend(name)), \
                redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main(["route", str(sources[0]), "--out", str(folder), "--backend", stand_in.NAME, "--no-images",
                                 "--time-limit", "300"])
            except SystemExit as leave:
                code = leave.code
        record = json.loads((folder / "run.json").read_text(encoding="utf-8")) if (folder / "run.json").is_file() else {}
        log = (folder / "log.txt").read_text(encoding="utf-8") if (folder / "log.txt").is_file() else ""
        return code, record, log, stand_in, asked, (out.getvalue() + err.getvalue())[-800:]

    def test_the_nets_a_backend_left_are_asked_first_and_the_log_says_so(self):
        seen = {}
        for name, switches in (("off", ""), ("on", SWITCH)):
            code, record, log, stand_in, asked, said = self.route(switches)
            self.assertIn(code, (0, 1), said)
            self.assertEqual((record["backend"], record["backend_result"]["ok"]), (HalfTheNets.NAME, True), said)
            self.assertEqual(stand_in.left, ["N2", "N4"])
            lines = log.splitlines()
            taken = next(number for number, line in enumerate(lines) if "backend half:" in line and "items taken over" in line)
            found = [re.search(r"  route (.+?): (\d+) of (\d+) connections", line) for line in lines[taken + 1:]]
            seen[name] = {"record": record, "log": lines, "asked": asked, "behind": [entry.group(1) for entry in found if entry]}
        off, on = seen["off"], seen["on"]
        # the switch is asked in both runs - nets with the backend's sentence wait in both
        self.assertIn(SWITCH, off["asked"])
        self.assertIn(SWITCH, on["asked"])
        self.assertEqual([line for line in off["log"] if "retry list:" in line], [])
        said = [line for line in on["log"] if "retry list:" in line]
        self.assertEqual(len(said), 1, said)
        self.assertIn(f"retry list: 2 of the 2 nets the backend left open were asked once, short ones first, before anything is "
                      f"taken up ({SWITCH}): 2 joined", said[0])
        # behind the adoption the two nets it left are laid, each asked once - with the switch and without it
        self.assertEqual(sorted(on["behind"]), ["N2", "N4"])
        self.assertEqual(sorted(off["behind"]), ["N2", "N4"])
        # nothing is open and the judge takes both boards
        for side in (off, on):
            self.assertEqual(side["record"]["connections_open"], 0)
            self.assertEqual(side["record"]["gate"], {"ok": True, "breaks": []})
            self.assertEqual(side["record"]["retried"], 2)


if __name__ == "__main__":
    unittest.main()
