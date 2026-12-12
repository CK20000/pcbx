"""
B-325 (switch L-733, on top of L-722) - what a run publishes when it falls back to its checkpoint carries the manual
spokes of that board: pcbx.route.run._spokes_for_the_checkpoint.

`_spoke_the_rest` (B-321) works on the board of the LAST judgement, so a run that returned its checkpoint published a
board that never saw the step (K-501: foc_g431.route 11 -> 11, esc_rev1.route 12 -> 12 starved thermals). The step for
the checkpoint works on a COPY of the accepted board - the run's own board and router are not touched, so a run that
does not fall back is what it was. Tested here is the decision, with stand-ins for KiCad's report, for
pcbx.place.mend, for KiCad's fill and for the judge:
  * nothing is asked where the accepted board has no starved thermal; L-733 is asked first, L-722 only then;
  * the copy gets the track of every starved pad, is filled and judged ONCE, with the checkpoint's items and the
    spokes declared; the router is asked for nothing but its rules;
  * the copy is kept only if the gate accepts it, KiCad counts fewer starved thermals, no error type more and not one
    connection more open - else the checkpoint is what it was, and run.json says why (`spokes_of_the_checkpoint`);
  * a pad that gets no track is named with its reason, and without any spoke no judgement is asked;
  * a step that fails costs nothing but its seconds;
  * THE TIME IS NEVER TAKEN FROM THE SEARCH: the copy is made only where the room it is given holds one fill and one
    judgement - where it does not, nothing is made, nothing is asked of KiCad or the judge, and the log and run.json
    say the seconds that were missing; a second moment (the fall-back) may make it, and a copy that was judged once
    is not judged again.

THE FILES A VERDICT NAMES (the repair of 2026-12-03, the last two classes): a verdict names KiCad's report and fill of
its board by path, in the judge's scratch folder, and the next judgement in that folder writes its own over them. The
probe on public_rp2040_minimal (three nets, no time limit) made the copy for real - 6 pads, 6 -> 0 starved, accepted -
and the run, which did NOT fall back, then published 6 starved thermals where L-722 alone leaves none: the copy had
been judged in the run's one folder, the checkpoint's own verdict named the copy's report afterwards, and
`_spoke_the_rest` found no pad in it. Tested with a REAL pcbx.run.Run and a stand-in for pcbx.gate.judge that writes
what the real judge writes (the report and the fill of the board it is given, into the folder it is given):
  * a run that does not fall back publishes the starved count L-722 alone gives, with the copy made and kept;
  * the copy is judged in a folder of its own, and the files of the run's verdict are what they were;
  * at the fall-back the CHECKPOINT's report is read (kept beside it when it was made), not the last board's;
  * the end reads no other board's report: where another board was judged after the accepted one, no pad is looked
    for and run.json says why;
  * Run.judge: without `work` the folder every judgement was always written into, `work` keyword only, the folder
    no part of what a verdict is kept under; Run.holds_the_files_of by the sha256 of the judged bytes.

No KiCad is needed.
"""
import json
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx.route import run as route_run
from pcbx.run import Run, sha256_of

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_checkpoint_spokes_{uuid.uuid4().hex[:8]}"


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)
    (TMP / "report.json").write_text(json.dumps({"violations": [
        {"type": "starved_thermal", "severity": "error", "description": "Thermal relief connection to zone incomplete (layer F.Cu)",
         "items": [{"description": "Zone [GND] on F.Cu", "uuid": "z"}, {"description": "Pad 2 [GND] of C6 on F.Cu", "uuid": "p"}]},
        {"type": "silk_over_copper", "severity": "error", "description": "silk", "items": []}]}), encoding="utf-8")
    (TMP / "judged_fill.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")       # the judge's fill: kept beside the checkpoint


def scratch(name: str) -> Path:
    """As pcbx.run.Run.scratch: the folder is there when it is named."""
    folder = TMP / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def verdict(ok: bool, starved: int, unconnected=18, **more) -> dict:
    by_type = {"silk_over_copper": 1, **more}
    if starved:
        by_type["starved_thermal"] = starved
    return {"ok": ok, "breaks": [], "drc": {"after": {"errors": sum(by_type.values()), "errors_by_type": by_type, "unconnected": unconnected}},
            "after_report": str(TMP / "report.json"), "after_filled_board": str(TMP / "judged_fill.kicad_pcb")}


class TheCheckpointThatIsPublishedCarriesItsSpokes(unittest.TestCase):
    def setUp(self):
        self.run = mock.Mock()
        self.run.options = {"seed": 0}
        self.run.scratch.side_effect = scratch
        self.run.holds_the_files_of.return_value = True                    # the checkpoint's judgement is the run's latest
        self.run.judge.return_value = verdict(True, 1)
        self.router = mock.Mock()
        self.router.rules_json = {"nets": {}}
        self.router.closure = None                                          # as pcbx.route.core.Router has it where no area is closed (B-307: `_of_the_closure` asks it)
        self.state = {"asked": 3, "planes": {"plane_layers": ["In1.Cu"]}}
        self.early = {"verdict": verdict(True, 2), "target": str(TMP / "result_2" / "b.kicad_pcb"), "declared": ["GND @ In2.Cu"],
                      "new_items": {"tracks": ["t1", "t2"], "vias": ["v1"], "zones": []}, "judgement": 3, "items": 3}   # the checkpoint
        pad = self.pad = mock.Mock()
        pad.name, pad.net = "C6.2", "GND"
        self.found = {"how": "along the pour's spoke", "to": "",
                      "pieces": [{"kind": "track", "net": "GND", "layer": "F.Cu", "start": (1.0, 1.0), "end": (2.0, 1.0), "width": 0.3}]}
        spokes = mock.Mock()
        spokes.mend.side_effect = lambda *_arguments, **_named: self.found
        spokes.exact.check.return_value = []
        self.filled, self.side = mock.Mock(name="the judge's fill"), mock.Mock(name="the copy")
        self.side.add_track.side_effect = lambda *arguments: mock.Mock(uuid=f"spoke-{self.side.add_track.call_count}")
        self.side.save.side_effect = lambda path: Path(path)
        self.patches = [mock.patch("pcbx.place.mend.Spokes", return_value=spokes),
                        mock.patch("pcbx.place.mend.starved_pad", return_value=(pad, "F.Cu", "z")),
                        mock.patch.object(route_run.Board, "load", side_effect=lambda path: self.filled if "judged_fill" in str(path) else self.side),
                        mock.patch.object(route_run.kicad, "copy_project_context"),
                        mock.patch.object(route_run.kicad, "refill_zones"),
                        mock.patch.object(route_run.teardrops_module, "flag", return_value={"items": []})]
        self.spokes, self.starved_pad, self.load, self.context, self.refill, self.flag = [patch.start() for patch in self.patches]
        self.addCleanup(lambda: [patch.stop() for patch in self.patches])

    def ask(self, on=("L-722", "L-733"), need=12.0, room=None, moment="when the checkpoint was made"):
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change in on) as asked:
            result = route_run._spokes_for_the_checkpoint(self.run, self.router, mock.Mock(), {"c": 1}, {"a": 2}, "jlcpcb", ("U1",),
                                                          self.state, self.early, need=need, room=room, moment=moment)
        self.asked = [call.args[0] for call in asked.call_args_list]
        return result

    def test_nothing_is_asked_where_the_accepted_board_has_no_starved_thermal(self):
        self.early["verdict"] = verdict(True, 0)
        self.assertIsNone(self.ask())
        self.assertEqual(self.asked, [])
        self.load.assert_not_called()
        self.assertNotIn("spokes_at_checkpoint", self.state)

    def test_l_733_is_asked_first_and_l_722_only_then(self):
        self.assertIsNone(self.ask(on=("L-722",)))
        self.assertEqual(self.asked, ["L-733"])                            # a run with L-733 off asks L-722 where it always did
        self.assertIsNone(self.ask(on=("L-733",)))                         # it presupposes L-722
        self.assertEqual(self.asked, ["L-733", "L-722"])
        self.load.assert_not_called()
        self.run.judge.assert_not_called()
        self.assertNotIn("spokes_at_checkpoint", self.state)

    def test_a_copy_of_the_accepted_board_gets_the_spokes_and_is_judged_once(self):
        result = self.ask()
        self.assertEqual(self.asked, ["L-733", "L-722", "L-734"])
        self.assertEqual([str(call.args[0]) for call in self.load.call_args_list],                # the judge's fill - the copy that was
                         [str(TMP / "checkpoint_judged" / "judged_fill.kicad_pcb"), self.early["target"]])   # kept - and the board to lay them on
        self.run.holds_the_files_of.assert_called_once_with(self.early["target"], self.early["verdict"])  # asked before they were kept
        self.assertEqual(self.early["judged_files"], {"after_report": str(TMP / "checkpoint_judged" / "report.json"),
                                                      "after_filled_board": str(TMP / "checkpoint_judged" / "judged_fill.kicad_pcb")})
        self.side.seed_uuids.assert_called_once_with("0:checkpoint spokes")
        self.side.add_track.assert_called_once_with("GND", "F.Cu", (1.0, 1.0), (2.0, 1.0), 0.3)
        self.refill.assert_called_once_with(TMP / "checkpoint_spokes_laid" / "b.kicad_pcb", TMP / "checkpoint_spokes" / "b.kicad_pcb")
        self.run.judge.assert_called_once()
        judged, named = self.run.judge.call_args
        self.assertEqual(judged[0], TMP / "checkpoint_spokes" / "b.kicad_pcb")
        self.assertEqual(named["new_items"], {"tracks": ["t1", "t2", "spoke-1"], "vias": ["v1"], "zones": []})   # declared with the rest
        self.assertEqual((named["declared_regions"], named["planes"], named["moved_parts"]),
                         (["GND @ In2.Cu"], {"plane_layers": ["In1.Cu"]}, ("U1",)))
        self.assertEqual(named["work"], "gate_checkpoint_spokes")           # a folder of its own: the run's verdicts keep their files
        self.assertTrue(result["kept"])
        kept = self.early["with_spokes"]                                   # what a fall-back publishes
        self.assertEqual((kept["target"], kept["pads"], kept["judgement"], kept["new_items"]["tracks"][-1], kept["verdict"]),
                         (TMP / "checkpoint_spokes" / "b.kicad_pcb", ["C6.2"], 4, "spoke-1", self.run.judge.return_value))
        self.assertEqual(self.state["asked"], 4)                           # a judgement of the run
        record = self.state["spokes_at_checkpoint"]
        self.assertEqual((record["kept"], record["errors_before"].get("starved_thermal"), record["errors_after"].get("starved_thermal"),
                          record["spokes"][0]["pad"], record["spokes"][0]["asked_for"], record["when"]),
                         (True, 2, 1, "C6.2", "the net's least width", "when the checkpoint was made"))
        self.assertIn("a fall-back publishes that board", self.run.log.call_args.args[0])
        # THE RUN'S OWN ROUTER IS NOT TOUCHED: nothing was called on it (its rules are read), and nothing was written into the early result
        self.assertEqual(self.router.mock_calls, [])
        self.assertEqual(self.early["new_items"], {"tracks": ["t1", "t2"], "vias": ["v1"], "zones": []})
        self.assertNotIn("spokes_left", self.state)
        self.assertNotIn("spoked", self.state)

    def test_the_copy_is_kept_only_if_the_judge_accepts_it_with_fewer_starved_and_nothing_else_more(self):
        for again, said in ((verdict(False, 1), "the judge refuses the board with them"),
                            (verdict(True, 2), "KiCad counts 2 starved thermal relief(s) as before"),
                            (verdict(True, 1, clearance=1), "more errors of clearance"),
                            (verdict(True, 1, unconnected=19), "19 connections are open instead of 18"),
                            (verdict(True, 1, unconnected=None), "KiCad's count of the open connections is missing")):
            self.state = {"asked": 3}
            self.early.pop("spokes_judged", None)
            self.run.judge.return_value = again
            result = self.ask()
            self.assertEqual((result["kept"], self.early.get("with_spokes"), self.early.get("spokes_judged")), (False, None, True), said)
            record = self.state["spokes_at_checkpoint"]
            self.assertEqual((record["kept"], record["why"]), (False, said))
            self.assertEqual(record["without"], [f"C6.2: its spoke was not kept ({said})"])
            self.assertEqual(self.state["asked"], 4, said)                 # the judgement was asked: it is counted

    def test_the_copy_is_made_only_where_the_room_holds_one_fill_and_one_judgement(self):
        """The coordinator's letter of B-325's accept point 1 (2026-12-02): the seconds never come out of the search."""
        result = self.ask(need=197.0, room=108.5)                          # 3 judgements + 30 s held back, 2.5 + 20 s are the floor
        self.assertEqual((result["kept"], result["seconds"]), (False, 0.0))                 # nothing was spent
        self.load.assert_not_called()
        self.refill.assert_not_called()
        self.run.judge.assert_not_called()
        self.assertEqual((self.state["asked"], self.early.get("with_spokes"), self.early.get("spokes_judged")), (3, None, None))
        record = self.state["spokes_at_checkpoint"]
        self.assertEqual((record["kept"], record["missing_s"], record["when"]), (False, 88.5, "when the checkpoint was made"))
        said = self.run.log.call_args.args[0]
        self.assertIn("the copy with their spokes is not made when the checkpoint was made", said)
        self.assertIn("(88 s are missing): the checkpoint keeps its starved pads", said)
        # the second moment: the run fell back and the end did not use what the clock held back
        result = self.ask(need=246.0, room=260.0, moment="when the run fell back")
        self.assertTrue(result["kept"])
        self.assertEqual(self.state["spokes_at_checkpoint"]["when"], "when the run fell back")
        self.run.judge.assert_called_once()
        self.assertEqual(self.early["with_spokes"]["pads"], ["C6.2"])

    def test_a_room_that_is_just_enough_is_enough_and_no_limit_is_room_enough(self):
        self.assertTrue(self.ask(need=12.0, room=12.0)["kept"])
        self.early.pop("with_spokes")
        self.assertTrue(self.ask(need=12.0, room=None)["kept"])            # a run without a time limit
        self.assertEqual(self.ask(need=12.0, room=-40.0)["kept"], False)   # the time limit is over: 12 s are missing, not 52
        self.assertEqual(self.state["spokes_at_checkpoint"]["missing_s"], 12.0)

    def test_a_pad_without_a_track_is_named_with_its_reason_and_no_judgement_is_asked(self):
        self.spokes.return_value.exact.check.return_value = [{"type": "clearance"}]
        result = self.ask()
        self.assertEqual((result["kept"], self.state["asked"]), (False, 3))
        self.run.judge.assert_not_called()
        self.refill.assert_not_called()
        self.side.add_track.assert_not_called()
        reason = "along the pour's spoke: a track of 0.3 mm (the net's least width) does not pass the exact check (clearance)"
        self.assertEqual(self.state["spokes_at_checkpoint"]["without"], [f"C6.2: {reason}"])
        self.assertIn("no pad got a spoke", self.state["spokes_at_checkpoint"]["why"])

    def test_a_step_that_fails_leaves_the_checkpoint_as_it_was(self):
        self.refill.side_effect = RuntimeError("kicad-cli ended with code 3")
        result = self.ask()
        self.assertEqual(result["kept"], False)
        self.run.judge.assert_not_called()
        self.assertIn("could not be made or judged (RuntimeError: kicad-cli ended with code 3)", self.state["spokes_at_checkpoint"]["why"])
        self.assertIn("it stands as it is", self.run.log.call_args.args[0])
        self.assertEqual(self.router.mock_calls, [])


def a_board(path: Path, starved: str = "") -> Path:
    """A stand-in board file. Its bytes name the pads KiCad would call starved on it ("C6.2,U3.1"; none: "")."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"(kicad_pcb (starved {starved}))", encoding="utf-8")
    return path


def judge_as_the_real_one(calls: list):
    """pcbx.gate.judge's stand-in. What matters here it does as the real judge: KiCad's fill of the board it is given
    and KiCad's report of it are written INTO THE FOLDER IT IS GIVEN (work_dir/after/...), and the verdict names both
    by path. One starved thermal for every pad the board's bytes name. `calls`: what it was asked, in order."""
    def judge(before_board, after_board, classes=None, currents=None, new_items=None, moved_parts=(), profile=None,
              declared_regions=(), work_dir=None, planes=None):
        text = Path(after_board).read_text(encoding="utf-8")
        pads = [name for name in text.split("(starved ")[1].split(")")[0].split(",") if name.strip()]
        after = Path(work_dir) / "after"
        (after / "filled").mkdir(parents=True, exist_ok=True)
        fill = after / "filled" / Path(before_board).name
        fill.write_text(text, encoding="utf-8")
        violations = [{"type": "starved_thermal", "severity": "error",
                       "description": "Thermal relief connection to zone incomplete (layer F.Cu)",
                       "items": [{"description": "Zone [GND] on F.Cu", "uuid": "z"},
                                 {"description": f"Pad {name.split('.')[1]} [GND] of {name.split('.')[0]} on F.Cu", "uuid": name}]}
                      for name in pads]
        violations.append({"type": "silk_over_copper", "severity": "error", "description": "silk", "items": []})
        (after / "drc.json").write_text(json.dumps({"violations": violations}), encoding="utf-8")
        by_type = {"silk_over_copper": 1, **({"starved_thermal": len(pads)} if pads else {})}
        calls.append({"board": Path(after_board), "work_dir": Path(work_dir), "pads": pads})
        return {"ok": True, "breaks": [], "kind": "gate", "by": "the stand-in",
                "drc": {"after": {"errors": sum(by_type.values()), "errors_by_type": by_type, "unconnected": 18}},
                "after_report": str(after / "drc.json"), "after_filled_board": str(fill)}
    return judge


def the_pad_kicad_names(entry, _pads, _filled):
    """pcbx.place.mend.starved_pad's stand-in: the pad the finding names - so a test sees WHICH report was read."""
    pad = mock.Mock()
    pad.name, pad.net = entry["items"][1]["uuid"], "GND"
    return pad, "F.Cu", "z"


class WithARealRunAndAJudgeThatWritesItsFiles(unittest.TestCase):
    """A real pcbx.run.Run (its judge(), its scratch folders, its record of what was judged where) on stand-in boards."""

    def setUp(self):
        self.calls: list = []
        self.out = TMP / f"run_{uuid.uuid4().hex[:8]}"
        self.out.mkdir(parents=True)
        project = SimpleNamespace(name="b", pcb_path=a_board(self.out / "in" / "b.kicad_pcb", "C6.2"))
        self.run = Run("route", project, self.out, {"seed": 0})
        self.router = mock.Mock()
        self.router.rules_json = {"nets": {}}
        self.router.closure = None                                          # as pcbx.route.core.Router has it where no area is closed (B-307: `_of_the_closure` asks it)
        self.router._problems.return_value = []
        self.board = mock.Mock(name="the run's own board")
        found = {"how": "to a pad", "to": "C14.2",
                 "pieces": [{"kind": "track", "net": "GND", "layer": "F.Cu", "start": (1.0, 1.0), "end": (2.0, 1.0), "width": 0.3}]}
        spokes = mock.Mock()
        spokes.mend.side_effect = lambda *_arguments, **_named: found
        spokes.exact.check.return_value = []
        self.transaction = mock.Mock()
        self.transaction.commit.return_value = [object()]
        self.side = mock.Mock(name="the copy of the checkpoint")
        self.side.add_track.side_effect = lambda *arguments: mock.Mock(uuid=f"spoke-{self.side.add_track.call_count}")
        self.side.save.side_effect = lambda path: Path(path)
        patches = [mock.patch("pcbx.gate.judge", side_effect=judge_as_the_real_one(self.calls)),
                   mock.patch("pcbx.place.mend.Spokes", return_value=spokes),
                   mock.patch("pcbx.place.mend.starved_pad", side_effect=the_pad_kicad_names),
                   mock.patch("pcbx.route.core.Transaction", return_value=self.transaction),
                   mock.patch.object(route_run.Board, "load", side_effect=lambda path: self.side),
                   mock.patch.object(route_run.ripup_module, "refresh"),
                   mock.patch.object(route_run.kicad, "copy_project_context"),
                   # KiCad fills the copy: with their spokes its pads are starved no more
                   mock.patch.object(route_run.kicad, "refill_zones", side_effect=lambda _laid, target: a_board(Path(target), "")),
                   mock.patch.object(route_run.teardrops_module, "flag", return_value={"items": []})]
        started = [patch.start() for patch in patches]
        self.load = started[4]
        self.addCleanup(lambda: [patch.stop() for patch in patches])
        self.state = {"asked": 0, "planes": None}
        self.items = {"tracks": ["t1", "t2"], "vias": [], "zones": []}

    def the_checkpoint(self) -> dict:
        """route(): the judge accepts the board with the critical nets - C6.2 is starved on it - and it is the checkpoint."""
        target = a_board(self.run.scratch("result_0") / "b.kicad_pcb", "C6.2")
        self.early = {"verdict": self.run.judge(target, new_items=self.items), "target": target, "new_items": self.items,
                      "declared": [], "longest": 12.0}
        self.state["asked"] += 1
        return {"target": target, "new_items": self.items, "declared": [], "results": {}, "judgement": 1, "items": 2,
                "verdict": self.early["verdict"]}

    def for_the_checkpoint(self, checkpoint: dict, on, **named):
        named = {"need": 12.0, "room": None, "moment": "when the checkpoint was made", **named}
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change in on):
            return route_run._spokes_for_the_checkpoint(self.run, self.router, mock.Mock(), {}, {}, "jlcpcb", (), self.state,
                                                        checkpoint, **named)

    def the_end(self, on):
        """route(): nothing was laid since the judge accepted the board - it stands - and the starved pads that are left
        on it get their spokes (B-321); the board with them is judged once, as every board of the run."""
        def judged(*_arguments):
            self.assertTrue(self.state.get("ask_once"))
            target = a_board(self.run.scratch("result_1") / "b.kicad_pcb", "")
            self.state["asked"] += 1
            return {"verdict": self.run.judge(target, new_items=self.items), "target": target, "router": self.router,
                    "board": self.board, "longest": 12.0, "rounds": self.state["asked"]}
        settled = dict(self.early, out_of_time=False)
        with mock.patch("pcbx.improve.on", side_effect=lambda change: change in on), \
                mock.patch.object(route_run, "_settle", side_effect=judged):
            return route_run._spoke_the_rest(self.run, self.router, self.board, mock.Mock(), None, {}, {}, {}, "jlcpcb", (),
                                             self.state, settled)

    def log(self) -> str:
        return (self.out / "log.txt").read_text(encoding="utf-8")


class ARunThatDoesNotFallBackPublishesWhatL722AloneGives(WithARealRunAndAJudgeThatWritesItsFiles):
    """The defect the probe of 2026-12-03 found, and the coordinator's condition (c) for its repair."""

    def a_run_to_its_end(self, on, before_the_end=None) -> SimpleNamespace:
        """What pcbx.route.run.route does from its checkpoint on when no copper is laid after it - in its order.
        `before_the_end(checkpoint)`: a look at the run between the step for the checkpoint and the end."""
        self.setUp()                                                       # a run of its own for every side
        checkpoint = self.the_checkpoint()
        report_before = Path(self.early["verdict"]["after_report"]).read_text(encoding="utf-8")
        side = self.for_the_checkpoint(checkpoint, on)
        report_after = Path(self.early["verdict"]["after_report"]).read_text(encoding="utf-8")
        seen = before_the_end(checkpoint) if before_the_end else None
        result = self.the_end(on)
        left = {key: value for key, value in (self.state.get("spokes_left") or {}).items() if key != "seconds"}
        return SimpleNamespace(run=self.run, side=side, checkpoint=checkpoint, result=result, left=left, calls=list(self.calls),
                               lay=self.transaction.lay.call_count, same_report=report_before == report_after, seen=seen,
                               state=self.state)

    def test_the_end_lays_the_spokes_l_722_alone_lays_with_the_copy_made_and_kept(self):
        alone = self.a_run_to_its_end(("L-722", "L-734"))
        both = self.a_run_to_its_end(("L-722", "L-734", "L-733"))
        self.assertIsNone(alone.side)                                      # L-733 off: nothing is made for the checkpoint
        self.assertEqual((both.side["kept"], both.checkpoint["with_spokes"]["pads"]), (True, ["C6.2"]))   # ... on: made and kept
        self.assertEqual(both.state["spokes_at_checkpoint"]["errors_after"].get("starved_thermal", 0), 0)
        # what the run publishes when it does NOT fall back: its own last board, with the spokes of the end
        for side in (alone, both):
            self.assertIsNotNone(side.result)
            self.assertEqual(side.lay, 1)                                  # C6.2's spoke, on the run's own board
            self.assertEqual((side.left["kept"], [line["pad"] for line in side.left["spokes"]], side.left["without"]),
                             (True, ["C6.2"], []))
            self.assertEqual((side.left["errors_before"].get("starved_thermal"), side.left["errors_after"].get("starved_thermal", 0)),
                             (1, 0))
            self.assertEqual(side.result["verdict"]["drc"]["after"]["errors_by_type"].get("starved_thermal", 0), 0)
        self.assertEqual(both.left, alone.left)                            # the starved count L-722 alone gives, word for word

    def test_the_copy_is_judged_in_a_folder_of_its_own_and_the_runs_verdict_keeps_its_files(self):
        both = self.a_run_to_its_end(("L-722", "L-734", "L-733"),
                                     before_the_end=lambda checkpoint: self.run.holds_the_files_of(checkpoint["target"],
                                                                                                   checkpoint["verdict"]))
        gate, beside = both.run.scratch("gate"), both.run.scratch("gate_checkpoint_spokes")
        self.assertEqual([call["work_dir"] for call in both.calls], [gate, beside, gate])   # the checkpoint, its copy, the end
        self.assertEqual([call["pads"] for call in both.calls], [["C6.2"], [], []])
        self.assertTrue(both.same_report)                                  # the checkpoint's verdict names what it named
        self.assertTrue(both.seen)                                         # ... and the run knows it: they are that board's
        copy = both.checkpoint["with_spokes"]
        self.assertEqual(Path(copy["verdict"]["after_report"]), beside / "after" / "drc.json")
        self.assertTrue(both.run.holds_the_files_of(copy["target"], copy["verdict"]))    # what a fall-back publishes keeps its own
        self.assertEqual(both.state["asked"], 3)                           # three judgements of the run: each is counted

    def test_at_the_fall_back_the_checkpoints_own_report_is_read_not_the_last_boards(self):
        on = ("L-722", "L-734", "L-733")
        checkpoint = self.the_checkpoint()
        first = self.for_the_checkpoint(checkpoint, on, need=197.0, room=108.5)        # no room when the checkpoint is made
        self.assertEqual((first["kept"], first["seconds"]), (False, 0.0))
        kept = self.run.scratch("checkpoint_judged")
        self.assertEqual(checkpoint["judged_files"], {"after_report": str(kept / "drc.json"),
                                                      "after_filled_board": str(kept / "b.kicad_pcb")})
        # the other nets are laid, the board with them is judged (U9.9 is starved on THAT board) and refused to the end
        self.run.judge(a_board(self.run.scratch("result_1") / "b.kicad_pcb", "U9.9"), new_items=self.items)
        self.state["asked"] += 1
        self.assertFalse(self.run.holds_the_files_of(checkpoint["target"], checkpoint["verdict"]))
        again = self.for_the_checkpoint(checkpoint, on, need=15.0, room=60.0, moment="when the run fell back")
        self.assertTrue(again["kept"])
        record = self.state["spokes_at_checkpoint"]
        self.assertEqual(([line["pad"] for line in record["spokes"]], record["when"]), (["C6.2"], "when the run fell back"))
        self.assertEqual(checkpoint["with_spokes"]["pads"], ["C6.2"])
        self.assertEqual(str(self.load.call_args_list[0].args[0]), str(kept / "b.kicad_pcb"))   # the fill the judge saw of the checkpoint
        self.assertNotIn("U9.9", self.log())

    def test_the_end_reads_no_other_boards_report(self):
        """The accepted verdict can be older than the judge's folder: nothing was laid since the checkpoint, and another
        board was judged in between (the backend's question about its candidate, pcbx.route.run._engine_question)."""
        self.the_checkpoint()
        self.run.judge(a_board(self.run.scratch("backend_x") / "b.kicad_pcb", "U9.9"), new_items=self.items)
        self.state["asked"] += 1
        result = self.the_end(("L-722", "L-734"))
        self.assertIsNone(result)                                          # the accepted board stands as it is
        self.transaction.lay.assert_not_called()                           # no spoke for a pad of another board
        left = self.state["spokes_left"]
        self.assertEqual((left["kept"], left["spokes"], left["errors_after"].get("starved_thermal")), (False, [], 1))
        self.assertIn("another board was judged there after it", left["why"])
        self.assertIn("no spokes are looked for in another board's report", self.log())
        self.assertNotIn("U9.9", self.log())


class TheFolderOfAJudgement(WithARealRunAndAJudgeThatWritesItsFiles):
    """pcbx.run.Run.judge(work=...) and Run.holds_the_files_of - the coordinator's conditions (a) and (b)."""

    def test_without_a_folder_named_a_judgement_goes_where_it_always_went_and_work_is_keyword_only(self):
        board = a_board(self.out / "stage" / "b.kicad_pcb", "C6.2")
        self.run.judge(board, new_items=self.items)
        self.run.judge(board, new_items=self.items, work=None)
        self.run.judge(board, new_items=self.items, work="beside")
        scratch_of_the_run = self.out / "work" / "pcbx_out"
        self.assertEqual([call["work_dir"] for call in self.calls],
                         [scratch_of_the_run / "gate", scratch_of_the_run / "gate", scratch_of_the_run / "beside"])
        with self.assertRaises(TypeError):
            self.run.judge(board, self.items, (), None, None, (), None, None, "beside")     # never by position
        self.assertEqual(len(self.calls), 3)

    def test_the_folder_is_no_part_of_what_a_verdict_is_kept_under(self):
        board = a_board(self.out / "stage" / "b.kicad_pcb", "C6.2")
        first = self.run.judge(board, new_items=self.items, planes={"plane_layers": ["B.Cu"], "frees": False})
        key = (sha256_of(board), Run._judge_arguments(self.items, (), (), None, {"plane_layers": ["B.Cu"], "frees": False}))
        self.assertEqual(list(self.run._verdicts), [key])                  # the bytes and the arguments (with the promise)
        self.assertIs(self.run._verdicts[key], first)
        second = self.run.judge(board, new_items=self.items, planes={"plane_layers": ["B.Cu"], "frees": False}, work="beside")
        self.assertEqual(list(self.run._verdicts), [key])                  # the same key: the folder is not in it
        self.assertIs(self.run._verdicts[key], second)

    def test_the_files_of_a_verdict_are_its_boards_until_another_board_is_judged_in_their_folder(self):
        one = a_board(self.out / "stage" / "one.kicad_pcb", "C6.2")
        two = a_board(self.out / "stage" / "two.kicad_pcb", "U9.9")
        three = a_board(self.out / "stage" / "three.kicad_pcb", "")
        first = self.run.judge(one)
        self.assertTrue(self.run.holds_the_files_of(one, first))
        second = self.run.judge(two)
        self.assertFalse(self.run.holds_the_files_of(one, first))          # the folder holds the report of `two` now
        self.assertTrue(self.run.holds_the_files_of(two, second))
        third = self.run.judge(three, work="beside")                       # another folder: `two` keeps its files
        self.assertTrue(self.run.holds_the_files_of(two, second))
        self.assertTrue(self.run.holds_the_files_of(three, third))
        self.run.judge(a_board(self.out / "stage" / "two_again.kicad_pcb", "U9.9"))     # the same bytes: the same files
        self.assertTrue(self.run.holds_the_files_of(two, second))
        self.assertFalse(self.run.holds_the_files_of(self.out / "stage" / "none.kicad_pcb", second))   # a board that is not there
        elsewhere = {"after_report": str(TMP / "report.json")}             # files in no folder the run judged in:
        self.assertTrue(self.run.holds_the_files_of(one, elsewhere))       # nothing is known against them


if __name__ == "__main__":
    unittest.main()
