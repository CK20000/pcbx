"""
Where the commands of the length tuning may write (pcbx/tune/cli.py `_out`, task C-740).

`pcbx tune rules | run | length --kicad` write a RUN FOLDER, never the project. Until C-740 every folder inside the
project's own folder was refused - also <project folder>/pcbx_out/<command>_<time>, where v1's five commands, `area`
and `nudge` put a run by default and where the plugin puts every run (pcbx.kicad.RUN_FOLDER_NAME: a folder of that
name is never the context of the project it lies in).

* THE FOLDER ALONE (class TheRunFolder; no board, no KiCad): a folder under <project folder>/pcbx_out/ is taken and
  made; the project's folder itself, a folder beside the board, the folder pcbx_out itself, a pcbx_out deeper in the
  project and a folder whose name only BEGINS so are refused with the sentence of HR-OUT-01 - and are NOT made; a
  folder outside the project is taken as before; a command without --out is told what a run folder is;
* THE COMMAND (class TheCommand; the board is classified as in a run - left out under PCBX_QUICK=1; no KiCad): `pcbx
  tune rules` on a copy of the benchmark's public_rp2040_minimal with --out under ITS OWN pcbx_out - exit 0, ONE
  document, the rules stand in a COPY under that folder; every file the project had is what it was, byte for byte,
  and nothing new stands in the project's folder but pcbx_out; the groups asked again AFTERWARDS are the groups asked
  before (the run folder is no context of the project); the same command with --out beside the board: exit 2 with
  the sentence in ONE document, nothing made.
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
from pcbx.tune import cli
from pcbx.tune.groups import TuneError

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_tune_out_{uuid.uuid4().hex[:8]}"
REAL = ROOT / "bench" / "boards" / "public_rp2040_minimal" / "route"        # a board with a USB pair and a Quad-SPI bus
REAL_STEM = "RP2040_minimal"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "V2-LENGTH-TUNE"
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
    """`pcbx tune <words>` in this process -> (exit code, its ONE document)."""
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
    def test_a_folder_under_the_projects_pcbx_out_is_taken_and_made(self):
        project = a_project("taken")
        for words in (("tune_rules_20261210_020000",), ("tune_run_x", "deeper")):
            asked = project.dir / kicad.RUN_FOLDER_NAME
            for word in words:
                asked = asked / word
            self.assertFalse(asked.exists())
            out = cli._out(project, str(asked))
            self.assertEqual(out, asked.resolve())
            self.assertTrue(out.is_dir())
        self.assertEqual(kicad.RUN_FOLDER_NAME, "pcbx_out")           # the name the command line and the plugin use

    def test_anything_else_inside_the_project_is_refused_as_before_and_not_made(self):
        project = a_project("refused")
        (project.dir / "sheets").mkdir()
        asked = {
            "the project's own folder": project.dir,
            "a folder beside the board": project.dir / "tune_rules",
            "the folder pcbx_out itself": project.dir / kicad.RUN_FOLDER_NAME,
            "a pcbx_out deeper in the project": project.dir / "sheets" / kicad.RUN_FOLDER_NAME / "run",
            "a name that only begins so": project.dir / (kicad.RUN_FOLDER_NAME + "_2") / "run",
        }
        before = sorted(path.name for path in project.dir.iterdir())
        for what, folder in asked.items():
            with self.subTest(what=what):
                with self.assertRaises(TuneError) as refused:
                    cli._out(project, str(folder))
                self.assertIn("--out " + str(folder.resolve()) + " " + REFUSED, str(refused.exception))
                self.assertIn("give a run folder under " + str((project.dir / kicad.RUN_FOLDER_NAME).resolve())
                              + " or a folder outside the project", str(refused.exception))
        self.assertEqual(sorted(path.name for path in project.dir.iterdir()), before)      # nothing was made

    def test_a_folder_outside_the_project_is_taken_as_before(self):
        project = a_project("outside")
        beside = project.dir.parent / "runs" / "one"
        self.assertEqual(cli._out(project, str(beside)), beside.resolve())
        self.assertTrue(beside.is_dir())
        above = project.dir.parent                                      # the folder the project stands in is not the project
        self.assertEqual(cli._out(project, str(above)), above.resolve())

    def test_a_command_without_out_is_told_what_a_run_folder_is(self):
        with self.assertRaises(TuneError) as missing:
            cli._out(a_project("missing"), "")
        self.assertEqual(str(missing.exception),
                         "--out is missing: a run folder under <project folder>/pcbx_out/ or a folder outside the project")


@unittest.skipIf(QUICK, "PCBX_QUICK=1: the board is classified as in a run (half a minute)")
class TheCommand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = TMP / "command" / "project"
        shutil.copytree(REAL, cls.home)
        cls.project = cls.home / (REAL_STEM + ".kicad_pro")
        cls.before = files_of(cls.home)
        code, document = said_by("groups", cls.project)
        cls.groups_before = (code, [group["id"] for group in document["result"]["groups"]])

    def test_rules_under_the_projects_own_pcbx_out_and_the_project_as_it_was(self):
        self.assertEqual(self.groups_before[0], 0)
        self.assertTrue(self.groups_before[1], "the board of this test has length groups")
        out = self.home / kicad.RUN_FOLDER_NAME / "tune_rules_test"
        code, document = said_by("rules", self.project, "--out", out)
        self.assertEqual((code, document["ok"], document["command"], document["errors"]), (0, True, "tune rules", []))
        result = document["result"]
        written = Path(result["file"])
        self.assertEqual(written, (out / "work" / (REAL_STEM + ".kicad_dru")).resolve())      # the COPY, under the run folder
        self.assertTrue(written.is_file())
        self.assertTrue(result["rules"], "a board with a USB pair gets a rule")
        for name in result["rules"]:
            self.assertIn(name, written.read_text(encoding="utf-8"))
        self.assertEqual(Path(result["project"]), (out / "work").resolve())
        # the project itself: every file it had is what it was, and nothing new stands in it but pcbx_out
        self.assertEqual(files_of(self.home), self.before)
        self.assertEqual(sorted(path.name for path in self.home.iterdir() if path.name not in
                                {Path(name).parts[0] for name in self.before}), [kicad.RUN_FOLDER_NAME])
        # ... and the run folder is no context of the project: asked again, the board has the groups it had
        code, document = said_by("groups", self.project)
        self.assertEqual((code, [group["id"] for group in document["result"]["groups"]]), self.groups_before)

    def test_rules_beside_the_board_are_refused_in_one_document_and_nothing_is_made(self):
        beside = self.home / "tune_rules_here"
        code, document = said_by("rules", self.project, "--out", beside)
        self.assertEqual((code, document["ok"], document["command"]), (2, False, "tune rules"))
        self.assertEqual([error["code"] for error in document["errors"]], ["input"])
        self.assertIn("--out " + str(beside.resolve()) + " " + REFUSED, document["errors"][0]["message"])
        self.assertFalse(beside.exists())
        self.assertEqual({name: sha for name, sha in files_of(self.home).items()}, self.before)


if __name__ == "__main__":
    unittest.main()
