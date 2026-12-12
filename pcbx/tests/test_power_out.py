"""
Where the commands of the power region manager may write (pcbx/power/cli.py `_out`, task B-332 - as C-740 does for
`pcbx tune`).

`pcbx power build | follow` write a RUN FOLDER, never the project. Until B-332 every folder inside the project's
own folder was refused - also <project folder>/pcbx_out/<command>_<time>, where v1's five commands, `area` and `nudge`
put a run by default and where the plugin puts every run (pcbx.kicad.RUN_FOLDER_NAME: a folder of that name is never
the context of the project it lies in).

* THE FOLDER ALONE (class TheRunFolder; no board, no KiCad): a folder under <project folder>/pcbx_out/ is taken - and
  not made by the check: the command makes it, before it plans; the project's folder itself, a folder beside
  the board, the folder pcbx_out itself, a pcbx_out deeper in the project and a folder whose name only BEGINS so are
  refused with the sentence of HR-OUT-01 and are not made; a folder outside the project is taken as before; an empty
  --out is told what a run folder is;
* THE COMMAND REFUSED (class TheCommandRefused; a copy of the benchmark's public_rp2040_minimal, no KiCad): `pcbx
  power build | follow` with --out beside the board - exit 2 with the sentence in ONE document, nothing made, every
  file of the project what it was;
* THE COMMAND (class TheCommand; KiCad fills and judges - left out under PCBX_QUICK=1): `pcbx power build` with --out
  under the project's OWN pcbx_out - ONE document, exit 0 or 1 (`open` is the board's matter, not the folder's), the
  candidate and KiCad's fills stand under that folder; every file the project had is what it was, byte for byte, and
  nothing new stands in the project's folder but pcbx_out; `pcbx power layers` asked again AFTERWARDS says what it said
  before (the run folder is no context of the project).

What the commands SAY beside their document (pcbx/power/cli.py `said_of`, task B-507; class ARailWithoutAVia): a rail
of the plan that has no via or through-hole pad on its layer yet gets no region - a warning in its own words, nothing
held against the command (before: `KiCad's fill is not one piece`, exit 1, of rails without any fill); a rail that
HAS a fill in pieces, and a plane, are said as before; a board whose rails all stand on vias is said word for word as
the command said it before (the lines of that day are the test's own measure, `_said_before`); and with KiCad the
command itself on the benchmark's esc_rev1 as the router gets it - exit 0, three rails named.
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import types
import unittest
import uuid
from pathlib import Path

from pcbx import kicad
from pcbx.power import cli
from pcbx.power.regions import RegionError

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_power_out_{uuid.uuid4().hex[:8]}"
REAL = ROOT / "bench" / "boards" / "public_rp2040_minimal" / "route"
REAL_STEM = "RP2040_minimal"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "V2-POWER-REGIONS"
REFUSED = "lies in the project's own folder: pcbx never writes into a project (HR-OUT-01)"

_env_before = None


def setUpModule():
    global _env_before
    _env_before = os.environ.get("PCBX_TRY")
    os.environ["PCBX_TRY"] = SWITCH                       # (the switch is kept; a tree that tries it alone runs the same)


def tearDownModule():
    if _env_before is None:
        os.environ.pop("PCBX_TRY", None)
    else:
        os.environ["PCBX_TRY"] = _env_before
    shutil.rmtree(TMP, ignore_errors=True)


def a_project(name: str) -> types.SimpleNamespace:
    """What `_out` reads of a project: its folder (made, empty)."""
    folder = TMP / name / "project"
    folder.mkdir(parents=True)
    return types.SimpleNamespace(dir=folder)


def said_by(*words) -> tuple:
    """`pcbx power <words>` in this process -> (exit code, its ONE document)."""
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = cli.main([str(word) for word in words])
    return code, json.loads(out.getvalue())


def files_of(folder: Path) -> dict:
    """{path below `folder`: sha256} of every file that is not in a run folder of pcbx."""
    found = {}
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if path.is_file() and relative.parts[0] != kicad.RUN_FOLDER_NAME:
            found[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


class TheRunFolder(unittest.TestCase):
    def test_a_folder_under_the_projects_pcbx_out_is_taken_and_the_check_makes_nothing(self):
        project = a_project("taken")
        for words in (("power_build_20261210_020000",), ("power_build_x", "deeper")):
            asked = project.dir / kicad.RUN_FOLDER_NAME
            for word in words:
                asked = asked / word
            self.assertEqual(cli._out(project, str(asked)), asked.resolve())
            self.assertFalse(asked.exists())                              # the command makes it, not the check
        self.assertEqual(sorted(path.name for path in project.dir.iterdir()), [])
        self.assertEqual(kicad.RUN_FOLDER_NAME, "pcbx_out")           # the name the command line and the plugin use

    def test_anything_else_inside_the_project_is_refused_as_before_and_not_made(self):
        project = a_project("refused")
        (project.dir / "sheets").mkdir()
        asked = {
            "the project's own folder": project.dir,
            "a folder beside the board": project.dir / "power_build",
            "the folder pcbx_out itself": project.dir / kicad.RUN_FOLDER_NAME,
            "a pcbx_out deeper in the project": project.dir / "sheets" / kicad.RUN_FOLDER_NAME / "run",
            "a name that only begins so": project.dir / (kicad.RUN_FOLDER_NAME + "_2") / "run",
        }
        before = sorted(path.name for path in project.dir.iterdir())
        for what, folder in asked.items():
            with self.subTest(what=what):
                with self.assertRaises(RegionError) as refused:
                    cli._out(project, str(folder))
                self.assertIn("--out " + str(folder.resolve()) + " " + REFUSED, str(refused.exception))
                self.assertIn("give a run folder under " + str((project.dir / kicad.RUN_FOLDER_NAME).resolve())
                              + " or a folder outside the project", str(refused.exception))
        self.assertEqual(sorted(path.name for path in project.dir.iterdir()), before)      # nothing was made

    def test_a_folder_outside_the_project_is_taken_as_before(self):
        project = a_project("outside")
        beside = project.dir.parent / "runs" / "one"
        self.assertEqual(cli._out(project, str(beside)), beside.resolve())
        above = project.dir.parent                                      # the folder the project stands in is not the project
        self.assertEqual(cli._out(project, str(above)), above.resolve())

    def test_an_empty_out_is_told_what_a_run_folder_is(self):
        with self.assertRaises(RegionError) as missing:
            cli._out(a_project("missing"), "")
        self.assertEqual(str(missing.exception),
                         "--out is missing: a run folder under <project folder>/pcbx_out/ or a folder outside the project")


class TheCommandRefused(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = TMP / "command_refused" / "project"
        shutil.copytree(REAL, cls.home)
        cls.project = cls.home / (REAL_STEM + ".kicad_pro")
        cls.before = files_of(cls.home)

    def test_beside_the_board_the_command_is_refused_in_one_document_and_nothing_is_made(self):
        for action in ('build', 'follow'):
            with self.subTest(action=action):
                beside = self.home / f"power_{action}_here"
                code, document = said_by(action, self.project, "--out", beside)
                self.assertEqual((code, document["ok"], document["exit_code"], document["command"]),
                                 (2, False, 2, f"power {action}"))
                self.assertEqual([error["code"] for error in document["errors"]], ["input"])
                self.assertIn("--out " + str(beside.resolve()) + " " + REFUSED, document["errors"][0]["message"])
                self.assertFalse(beside.exists())
        self.assertEqual(files_of(self.home), self.before)
        self.assertEqual(sorted(path.name for path in self.home.iterdir()),
                         sorted({Path(name).parts[0] for name in self.before}))


@unittest.skipIf(QUICK, "PCBX_QUICK=1: KiCad fills and judges the board (about a minute)")
class TheCommand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = TMP / "command" / "project"
        shutil.copytree(REAL, cls.home)
        cls.project = cls.home / (REAL_STEM + ".kicad_pro")
        cls.before = files_of(cls.home)
        code, document = said_by("layers", cls.project)
        cls.read_before = (code, document["result"])

    def test_under_the_projects_own_pcbx_out_the_run_is_made_and_the_project_is_as_it_was(self):
        self.assertEqual(self.read_before[0], 0)
        out = self.home / kicad.RUN_FOLDER_NAME / "power_build_test"
        code, document = said_by("build", self.project, "--out", out)
        self.assertEqual(document["command"], "power build")
        self.assertIn(code, (0, 1), document["errors"])                   # `open` is the board's matter, not the folder's
        self.assertNotIn("input", [error["code"] for error in document["errors"]])
        judged = document["result"]["judge"]
        self.assertEqual(judged["filled_by"], "kicad")
        self.assertEqual(Path(judged["board"]), (out / "judge" / (REAL_STEM + ".kicad_pcb")).resolve())      # under the run folder
        for folder in ("before", "candidate", "judge"):
            self.assertTrue((out / folder / (REAL_STEM + ".kicad_pcb")).is_file(), folder)
        # the project itself: every file it had is what it was, and nothing new stands in it but pcbx_out
        self.assertEqual(files_of(self.home), self.before)
        self.assertEqual(sorted(path.name for path in self.home.iterdir() if path.name not in
                                {Path(name).parts[0] for name in self.before}), [kicad.RUN_FOLDER_NAME])
        # ... and the run folder is no context of the project: asked again, the command that only reads says the same
        code, document = said_by("layers", self.project)
        self.assertEqual((code, document["result"]), self.read_before)


def _said_before(result: dict) -> tuple:
    """(warnings, [(code, message)]) as `pcbx power build | follow` said them BEFORE B-507 - the command's own lines of
    that day, kept here as the measure: a board whose rails all stand on vias is said word for word as it was."""
    warnings = [f"{entry['net']} on {entry['layer']}: {entry['why']}" for entry in result.get("kept") or []]
    warnings += [f"{entry['net']} on {entry['layer']}: {entry['why']}" for entry in result.get("stood") or []]
    for rail in result.get("rails") or []:
        if rail.get("amps") is None and rail.get("terminals"):
            warnings.append(f"{rail['net']} on {rail['layer']}: no current is known for this rail - its copper is laid at the least "
                            f"width of its class and no neck is judged; give its current in the board's <stem>.pcbx.yaml")
    if (result.get("margins") or {}).get("said"):
        warnings.append(result["margins"]["said"])
    judged = result.get("judge") or {}
    still_open = {net: count for net, count in (judged.get("unconnected_on_rails") or {}).items() if count}
    measured = judged.get("necks") or {}
    new = judged.get("errors_new") or {}
    necked = [f"{entry['net']} {entry['name']} ({entry['width_mm']:g} of {entry['needed_mm']:g} mm)"
              for entry in result.get("extended") or [] if entry.get("necked")]
    said = []
    if result.get("uncovered"):
        said.append(f"{len(result['uncovered'])} terminal(s) are not covered by their region")
    if still_open:
        said.append("KiCad counts open connections on " + ", ".join(f"{net} ({count})" for net, count in sorted(still_open.items())))
    if measured.get("not_one_piece"):
        said.append("KiCad's fill is not one piece: " + ", ".join(measured["not_one_piece"]))
    if measured.get("below"):
        said.append("a neck is narrower than the current through it needs: " + ", ".join(measured["below"]))
    if necked:
        said.append("a corridor that joins a via to its region is narrower than its current asks: " + ", ".join(necked))
    if new:
        said.append("KiCad's DRC finds errors the project's own board does not have: "
                    + ", ".join(f"{name} ({count})" for name, count in sorted(new.items())))
    return warnings, ([("open", "; ".join(said))] if said else [])


class ARailWithoutAVia(unittest.TestCase):
    """B-507 (the owner's first hour, B-506): on his esc_rev1 and h743_fc as UNROUTED boards `pcbx power build` drew no
    region for the rails that have no via on their layer yet - and said `KiCad's fill is not one piece: 12V@In2.Cu,
    3V3@In2.Cu, 5V@In2.Cu`, exit 1, of rails that had no fill at all. What is said now is what is so."""

    def result(self) -> dict:
        return {"zones": [], "uncovered": [],
                "kept": [{"net": "+BATT", "layer": "In2.Cu", "why": "the board has a zone of this rail on the layer"}],
                "rails": [{"net": "12V", "layer": "In2.Cu", "as": "region", "amps": 2.0, "terminals": 0, "covered": 0},
                          {"net": "3V3", "layer": "In2.Cu", "as": "region", "amps": 0.5, "terminals": 0, "covered": 0}],
                "judge": {"errors_new": {}, "unconnected_on_rails": {"12V": 8, "3V3": 18},
                          "necks": {"ok": False, "not_one_piece": ["12V@In2.Cu", "3V3@In2.Cu"], "below": []}}}

    def test_no_region_is_drawn_and_that_is_what_is_said(self):
        warnings, errors = cli.said_of(self.result())
        self.assertEqual(errors, [])                                             # nothing is held against the command
        self.assertEqual(warnings, ["+BATT on In2.Cu: the board has a zone of this rail on the layer",
                                    "12V on In2.Cu: " + cli.NO_VIA_YET, "3V3 on In2.Cu: " + cli.NO_VIA_YET])
        self.assertEqual(cli.NO_VIA_YET, "no via or through-hole pad of this rail stands on the layer yet: no region is drawn "
                                         "(fan out or route first)")

    def test_a_rail_that_has_vias_is_held_to_its_fill_as_before(self):
        result = self.result()
        result["rails"].append({"net": "5V", "layer": "In2.Cu", "as": "region", "amps": 2.0, "terminals": 6, "covered": 4})
        result["zones"].append({"net": "5V", "layer": "In2.Cu"})
        result["judge"]["unconnected_on_rails"]["5V"] = 2
        result["judge"]["necks"]["not_one_piece"].append("5V@In2.Cu")
        warnings, errors = cli.said_of(result)
        self.assertEqual(len(warnings), 3)
        self.assertEqual([(error["code"], error["message"]) for error in errors],
                         [("open", "KiCad counts open connections on 5V (2); KiCad's fill is not one piece: 5V@In2.Cu")])
        # a net with a region on ANOTHER layer is held to its open connections, though one of its rails has no via yet
        two = {"zones": [{"net": "5V", "layer": "In1.Cu"}],
               "rails": [{"net": "5V", "layer": "In1.Cu", "as": "region", "amps": 2.0, "terminals": 4, "covered": 4},
                         {"net": "5V", "layer": "In2.Cu", "as": "region", "amps": 2.0, "terminals": 0, "covered": 0}],
               "judge": {"necks": {"not_one_piece": ["5V@In2.Cu"]}, "unconnected_on_rails": {"5V": 2}}}
        warnings, errors = cli.said_of(two)
        self.assertEqual(warnings, ["5V on In2.Cu: " + cli.NO_VIA_YET])
        self.assertEqual([error["message"] for error in errors], ["KiCad counts open connections on 5V (2)"])
        kept = {"zones": [], "kept": [{"net": "5V", "layer": "In1.Cu", "why": "the board has a zone of this rail on the layer"}],
                "rails": [{"net": "5V", "layer": "In2.Cu", "as": "region", "amps": 2.0, "terminals": 0, "covered": 0}],
                "judge": {"necks": {"not_one_piece": ["5V@In2.Cu"]}, "unconnected_on_rails": {"5V": 1}}}
        self.assertEqual([error["message"] for error in cli.said_of(kept)[1]], ["KiCad counts open connections on 5V (1)"])
        # a PLANE without a terminal has its zone - the board's outline: it is no rail without a region
        plane = {"zones": [{"net": "VDD", "layer": "In3.Cu"}],
                 "rails": [{"net": "VDD", "layer": "In3.Cu", "as": "plane", "amps": 1.0, "terminals": 0}],
                 "judge": {"necks": {"not_one_piece": ["VDD@In3.Cu"]}, "unconnected_on_rails": {"VDD": 3}}}
        warnings, errors = cli.said_of(plane)
        self.assertEqual(warnings, [])
        self.assertEqual(errors[0]["message"], "KiCad counts open connections on VDD (3); KiCad's fill is not one piece: VDD@In3.Cu")

    def test_a_board_whose_rails_all_stand_on_vias_is_said_word_for_word_as_before(self):
        routed = [
            {"zones": [{"net": "5V", "layer": "In2.Cu"}], "uncovered": [{"net": "5V", "at": [1.0, 2.0]}],
             "kept": [{"net": "+BATT", "layer": "In2.Cu", "why": "the board has a zone of this rail on the layer"}],
             "stood": [{"net": "3V3", "layer": "In1.Cu", "why": "the region stands as it was"}],
             "rails": [{"net": "5V", "layer": "In2.Cu", "as": "region", "amps": None, "terminals": 6, "covered": 5},
                       {"net": "3V3", "layer": "In1.Cu", "as": "region", "amps": 0.5, "terminals": 9, "covered": 9}],
             "margins": {"said": "KiCad refused the margin of 5V on In2.Cu: clearance"},
             "extended": [{"net": "5V", "name": "corridor 1", "necked": True, "width_mm": 0.3, "needed_mm": 0.8}],
             "judge": {"errors_new": {"clearance": 2}, "unconnected_on_rails": {"5V": 1, "3V3": 0},
                       "necks": {"ok": False, "not_one_piece": ["5V@In2.Cu"], "below": ["5V@In2.Cu 0.3 of 0.8 mm"]}}},
            {"zones": [{"net": "3V3", "layer": "In1.Cu"}], "uncovered": [],
             "rails": [{"net": "3V3", "layer": "In1.Cu", "as": "region", "amps": 0.5, "terminals": 9, "covered": 9}],
             "judge": {"errors_new": {}, "unconnected_on_rails": {"3V3": 0}, "necks": {"ok": True, "not_one_piece": [], "below": []}}},
            {"zones": [], "rails": [], "judge": {}},
        ]
        for result in routed:
            warnings, errors = cli.said_of(result)
            self.assertEqual((warnings, [(error["code"], error["message"]) for error in errors]), _said_before(result))
        self.assertEqual(cli.said_of(routed[1]), ([], []))
        self.assertEqual(len(_said_before(routed[0])[0]), 4)                      # (the reference says something to compare)
        self.assertIn("KiCad's fill is not one piece: 5V@In2.Cu", _said_before(routed[0])[1][0][1])

    @unittest.skipIf(QUICK, "calls KiCad")
    def test_the_command_on_the_owners_unrouted_board(self):
        home = TMP / "unrouted" / "project"
        shutil.copytree(ROOT / "bench" / "boards" / "esc_rev1" / "route", home)
        code, document = said_by("build", home / "foc_g431_rev1.kicad_pro", "--out", home / kicad.RUN_FOLDER_NAME / "power_build")
        self.assertEqual((code, document["ok"], document["errors"]), (0, True, []))
        self.assertEqual(document["result"]["zones"], [])                         # no rail of it has a via on its layer yet
        said = [warning for warning in document["warnings"] if warning.endswith(cli.NO_VIA_YET)]
        self.assertEqual(sorted(warning.split(" on ")[0] for warning in said), ["12V", "3V3", "5V"])


if __name__ == "__main__":
    unittest.main()
