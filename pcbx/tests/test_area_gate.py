"""
THE PROOF ASKS THE GATE (task A-116; decisions D-063, D-064): `pcbx area prove` asks pcbx.gate.judge ONCE, about the
board that passed the route and KiCad's DRC - the input against that board, the copper the proof laid as the run's
new items. What the verdict means for the proof is pcbx.area.judged's (test_area_judged, without KiCad); here the
command and the real judge:

  * THE COMMAND on the fixture area_neck (the small area grows and is proven): the gate is asked, by the CHECKER's
    judge, about the proof's own tracks; it names no break - the proof has set the teardrop flags of the pads its
    signal track ends on (HR-MFG-04: the first thing the gate named on this area); `result.gate` says what was asked
    and what was promised, carries no clock, and the log has the judgement's line; the area is locked as before;
  * WHAT THE GATE REFUSES IS NOT PROVEN (the judge's answer made up, everything else real): a break on the proof's
    copper -> the command ends 3 `refused` and names the rule and the net; the proof's state is `not_proven`, its
    failing row has the reason `refused_by_the_gate` and the judge's sentence, and the area's file says the same and
    is NOT locked; a via count alone is put off - the area stays proven, a warning names what the board still owes;
    a judge that fails is said (`bug`) and never read as a pass;
  * without KiCad's word (`--no-drc`) the gate is not asked, and says why;
  * A REAL REFUSAL of the real judge (no router): a track of a foreign net laid under a placed crystal is HR-SI-06
    by pcbx.gate.judge, and pcbx.area.judged makes the failing row that names the rule and the net.
"""
import argparse
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pcbx import gate as gate_module
from pcbx import improve, kicad
from pcbx import nudge as nudge_module
from pcbx.area import SWITCH, AreaSet, judged
from pcbx.area import cli as area_cli
from pcbx.area import prove as prove_module
from pcbx.area.place import SWITCH as PLACE_SWITCH
from pcbx.board import Board
from pcbx.place.model import Model
from pcbx.project import Project
from pcbx.rules import currents as currents_module
from pcbx.tests.test_area_pins import FIXTURE as BLOCKS, fixture_classes
from pcbx.tests.test_area_prove import AREA_NECK, QUICK, ROUTER_SWITCH, TMP, _confined, neck_area

_ENV_BEFORE = {}
SLOW = "PCBX_QUICK: KiCad fills and checks the boards for the proof's comparison and for the gate"


def setUpModule():
    _ENV_BEFORE["try"] = os.environ.get(improve.ENV_TRY)
    tried = [name.strip() for name in (_ENV_BEFORE["try"] or "").split(",") if name.strip()]
    os.environ[improve.ENV_TRY] = ",".join(dict.fromkeys(tried + [SWITCH, PLACE_SWITCH, prove_module.SWITCH, ROUTER_SWITCH,
                                                                  nudge_module.SWITCH]))
    improve.reload()


def tearDownModule():
    if _ENV_BEFORE.get("try") is None:
        os.environ.pop(improve.ENV_TRY, None)
    else:
        os.environ[improve.ENV_TRY] = _ENV_BEFORE["try"]
    improve.reload()


def arguments(areas: Path, out: Path, **more) -> argparse.Namespace:
    """What `pcbx area prove --id neck --areas ... --out ...` parses to."""
    given = {"area_command": "prove", "project": str(AREA_NECK.with_suffix(".kicad_pro")), "id": "neck", "areas": str(areas),
             "out": str(out), "time_limit": None, "no_nudge": False, "no_grow": False, "no_drc": False}
    given.update(more)
    return argparse.Namespace(**given)


class _WithTheSmallArea(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=TMP)
        cls.home = Path(cls.folder.name)
        cls.areas = cls.home / "area_neck_small.pcbx_areas.json"
        AreaSet("area_neck", [neck_area()]).save(cls.areas)
        cls.before = hashlib.sha256(AREA_NECK.read_bytes()).hexdigest()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
@unittest.skipIf(QUICK, SLOW)
class TestTheCommandAsksTheGate(_WithTheSmallArea):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.out = cls.home / "proven"
        with mock.patch.object(gate_module, "judge", wraps=gate_module.judge) as asked:
            cls.result, cls.warnings, cls.errors = area_cli._prove(arguments(cls.areas, cls.out))
        cls.calls = asked.call_args_list
        cls.record = json.loads((cls.out / "area_neck.prove.json").read_text(encoding="utf-8"))

    def test_the_gate_is_asked_once_about_the_proofs_own_copper(self):
        self.assertEqual(len(self.calls), 1)
        positional, named = self.calls[0]
        self.assertEqual([Path(path).name for path in positional], ["area_neck.kicad_pcb", "area_neck.kicad_pcb"])
        self.assertEqual(Path(positional[0]), AREA_NECK)                              # the input ...
        self.assertEqual(Path(positional[1]), self.out / "area_neck.kicad_pcb")       # ... against the board the proof wrote
        written = Board.load(self.out / "area_neck.kicad_pcb")
        known = {str(item.uuid) for item in Board.load(AREA_NECK).tracks}
        laid = sorted(str(track.uuid) for track in written.tracks if str(track.uuid) not in known)
        self.assertTrue(laid)
        self.assertEqual(sorted(named["new_items"]["tracks"]), laid)
        self.assertEqual((named["new_items"]["zones"], list(named["moved_parts"])), ([], []))
        self.assertEqual((named["planes"]["frees"], sorted(named["planes"])), (False, ["frees", "plane_layers", "width_planes"]))
        self.assertTrue(named["classes"] and named["currents"] is not None)

    def test_it_names_no_break_and_the_area_is_proven_and_locked(self):
        gate = self.result["gate"]
        self.assertEqual(self.errors, [], self.errors)
        self.assertEqual((gate["asked"], gate["ok"], gate["breaks"], gate["put_off"]), (True, True, [], []), gate)
        self.assertEqual((gate["kind"], gate["by"]), ("gate", "pcbx.checker.gate"))
        self.assertEqual(gate["new_items"]["tracks"], len(self.calls[0][1]["new_items"]["tracks"]))
        self.assertEqual(self.result["state"], "proven")
        self.assertEqual((self.result["drc"]["asked"], self.result["drc"]["ok"]), (True, True))
        # HR-MFG-04 is the proof's own to keep: the pads its signal track ends on have their teardrop flag (without
        # it the gate names them - measured on this very area, 2026-12-08: `HR-MFG-04: pad R1.1 (/SENSE) (and 1 more)`)
        flags = self.result["teardrop_flags"]
        self.assertIn("R1.1", flags["pads"])
        self.assertEqual((len(flags["pads"]), flags["ends"]), (2, 2), flags)
        kept = AreaSet.load(self.out / "area_neck.pcbx_areas.json").area("neck")
        self.assertTrue(kept.locked)
        self.assertEqual((kept.proof["state"], kept.proof["failing"]), ("proven", []))
        self.assertEqual(hashlib.sha256(AREA_NECK.read_bytes()).hexdigest(), self.before)        # HR-OUT-01

    def test_the_result_carries_no_clock_and_the_log_has_the_judgements_line(self):
        self.assertNotIn("seconds", self.result["gate"])
        self.assertEqual(self.record["gate"], self.result["gate"])
        said = [line for line in self.record["log"] if "the gate (pcbx.checker.gate" in line]
        self.assertEqual(len(said), 1, self.record["log"][-6:])
        self.assertIn("names no break on the proof's copper", said[0])


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
@unittest.skipIf(QUICK, SLOW)
class TestWhatTheGateRefusesIsNotProven(_WithTheSmallArea):
    THIN = "/SENSE on F.Cu at (125.00, 119.20): 0.150 mm for 2 A (bridge), needs 0.800 mm"
    COUNT = "/SENSE at (125.00, 119.20): 1 via(s) of 0.3 mm drill for 2 A (the only way), 2 needed"

    def verdict(self, *items) -> dict:
        breaks = [{"rule": "HR-PWR-01", "detail": f"{len(items)} conductor(s) too small for their current", "findings": len(items),
                   "items": list(items), "items_capped": False, "nets": ["/SENSE"], "uuids": [], "parts": [], "squeezed": []}]
        return {"ok": not items, "breaks": breaks if items else [], "inherited": [], "new_open_nets": [], "kind": "gate",
                "by": "pcbx.checker.gate", "covers": None, "complete": None}

    def proven_with(self, name: str, answer):
        out = self.home / name
        with mock.patch.object(gate_module, "judge", side_effect=answer if isinstance(answer, Exception) else None,
                               return_value=None if isinstance(answer, Exception) else answer) as asked:
            result, warnings, errors = area_cli._prove(arguments(self.areas, out))
        self.assertEqual(len(asked.call_args_list), 1)
        return out, result, warnings, errors

    def test_a_break_on_the_proofs_copper_ends_3_and_the_area_is_not_locked(self):
        out, result, _warnings, errors = self.proven_with("refused", self.verdict(self.THIN))
        self.assertEqual([(entry["code"], entry.get("rules"), entry.get("nets")) for entry in errors],
                         [("refused", ["HR-PWR-01"], ["/SENSE"])])
        self.assertEqual(area_cli.EXIT_OF[errors[0]["code"]], 3)
        self.assertIn("the gate refuses copper the proof laid - HR-PWR-01: " + self.THIN, errors[0]["message"])
        self.assertEqual((result["state"], result["open"]), ("not_proven", 0))               # routed whole, and refused
        self.assertEqual([(row["net"], row["reason"], row["said"], row["cut"]["between"]) for row in result["failing"]],
                         [("/SENSE", judged.REASON, "HR-PWR-01: " + self.THIN, ["rule:HR-PWR-01"])])
        self.assertEqual((result["gate"]["ok"], [entry["rule"] for entry in result["gate"]["breaks"]]), (False, ["HR-PWR-01"]))
        kept = AreaSet.load(out / "area_neck.pcbx_areas.json").area("neck")
        self.assertFalse(kept.locked)
        self.assertEqual((kept.proof["state"], [row["reason"] for row in kept.proof["failing"]]), ("not_proven", [judged.REASON]))

    def test_a_via_count_alone_is_put_off_and_the_area_stays_proven(self):
        out, result, warnings, errors = self.proven_with("put_off", self.verdict(self.COUNT))
        self.assertEqual(errors, [])
        self.assertEqual((result["state"], result["gate"]["ok"], result["gate"]["breaks"]), ("proven", True, []))
        self.assertEqual([(row["net"], row["vias"], row["needs"], row["owes"]) for row in result["gate"]["put_off"]],
                         [("/SENSE", 1, 2, 1)])
        said = [text for text in warnings if "put off to the board-level job" in text]
        self.assertEqual(len(said), 1, warnings)
        self.assertIn("owes that piece of copper 1 more", said[0])
        self.assertTrue(AreaSet.load(out / "area_neck.pcbx_areas.json").area("neck").locked)

    def test_a_judge_that_fails_is_said_and_never_read_as_a_pass(self):
        _out, result, _warnings, errors = self.proven_with("failed", RuntimeError("the judge fell over"))
        self.assertEqual([entry["code"] for entry in errors], ["bug"])
        self.assertIn("the gate could not be asked about the routed board - RuntimeError: the judge fell over", errors[0]["message"])
        self.assertEqual(result["gate"], {"asked": True, "ok": None, "error": "RuntimeError: the judge fell over"})


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
class TestWithoutKiCadsWordTheGateIsNotAsked(_WithTheSmallArea):
    def test_no_drc_no_gate_and_it_says_why(self):
        with mock.patch.object(gate_module, "judge") as asked:
            result, _warnings, errors = area_cli._prove(arguments(self.areas, self.home / "no_drc", no_drc=True))
        self.assertEqual(asked.call_args_list, [])
        self.assertEqual(errors, [])
        self.assertEqual((result["state"], result["drc"]), ("proven", {"asked": False, "why": "--no-drc"}))
        self.assertEqual(result["gate"]["asked"], False)
        self.assertIn("--no-drc", result["gate"]["why"])


@unittest.skipIf(QUICK, SLOW)
class TestARealRefusal(unittest.TestCase):
    """The real judge, no router: a track of a foreign net under a placed crystal (the fixture place_blocks)."""
    AT = (150.0, 130.0)

    def test_a_foreign_track_under_a_crystal_is_a_break_the_proof_would_carry(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as folder:
            home = Path(folder)
            (home / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
            project = Project.open(BLOCKS).copy_to(home / "before")
            classes = fixture_classes()
            model = Model.open(project, classes=classes)
            model.move("Y1", *self.AT, check=False, force=True)            # the crystal placed: the INPUT of this judgement
            for name in ("placed", "after"):
                (home / name).mkdir()
            before = model.save(home / "placed" / project.pcb_path.name)
            kicad.copy_project_context(project.dir, before.parent, project.name)
            board = Board.load(before)
            track = board.add_track("/SENSE", "F.Cu", (self.AT[0] - 0.8, self.AT[1] + 0.9), (self.AT[0] + 0.8, self.AT[1] + 0.9), 0.2)
            after = board.save(home / "after" / before.name)
            verdict = gate_module.judge(before, after, classes=classes, currents=currents_module.estimate(project, classes),
                                        new_items={"tracks": [str(track.uuid)], "vias": [], "zones": []},
                                        work_dir=home / "gate")
        rules = [entry["rule"] for entry in verdict["breaks"]]
        self.assertIn("HR-SI-06", rules, verdict["breaks"])
        told = judged.read(verdict)
        self.assertFalse(told["ok"])
        mine = [entry for entry in told["breaks"] if entry["rule"] == "HR-SI-06"]
        self.assertEqual(len(mine), 1)
        self.assertIn("/SENSE", mine[0]["nets"])
        self.assertIn(str(track.uuid), mine[0]["uuids"])
        self.assertNotIn("HR-OUT-03", [entry["rule"] for entry in told["breaks"]])           # set apart, whatever KiCad counted
        rows = [row for row in judged.failing(told) if row["cut"]["between"] == ["rule:HR-SI-06"]]
        self.assertEqual([(row["net"], row["reason"]) for row in rows], [("/SENSE", judged.REASON)])
        self.assertTrue(rows[0]["said"].startswith("HR-SI-06: "))


if __name__ == "__main__":
    unittest.main()
