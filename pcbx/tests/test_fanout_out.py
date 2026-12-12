"""
Where the commands of the inward fan-out may write (pcbx/fanout/cli.py `_out`, task B-332 - as C-740 does for
`pcbx tune`).

`pcbx fanout run` writes a RUN FOLDER, never the project. Until B-332 every folder inside the project's
own folder was refused - also <project folder>/pcbx_out/<command>_<time>, where v1's five commands, `area` and `nudge`
put a run by default and where the plugin puts every run (pcbx.kicad.RUN_FOLDER_NAME: a folder of that name is never
the context of the project it lies in).

* THE FOLDER ALONE (class TheRunFolder; no board, no KiCad): a folder under <project folder>/pcbx_out/ is taken - and
  not made by the check: the command makes it, after the switch was asked; the project's folder itself, a folder beside
  the board, the folder pcbx_out itself, a pcbx_out deeper in the project and a folder whose name only BEGINS so are
  refused with the sentence of HR-OUT-01 and are not made; a folder outside the project is taken as before; an empty
  --out is told what a run folder is;
* THE COMMAND REFUSED (class TheCommandRefused; a copy of the benchmark's public_rp2040_minimal, no KiCad): `pcbx
  fanout run` with --out beside the board - exit 2 with the sentence in ONE document, nothing made, every
  file of the project what it was;
* THE COMMAND (class TheCommand; KiCad fills and judges - left out under PCBX_QUICK=1): `pcbx fanout run` with --out
  under the project's OWN pcbx_out - ONE document, exit 0 or 1 (`open` is the board's matter, not the folder's), the
  candidate and KiCad's fills stand under that folder; every file the project had is what it was, byte for byte, and
  nothing new stands in the project's folder but pcbx_out; `pcbx fanout table` asked again AFTERWARDS says what it said
  before (the run folder is no context of the project).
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
from pcbx.fanout import cli
from pcbx.fanout.inward import FanoutError

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_fanout_out_{uuid.uuid4().hex[:8]}"
REAL = ROOT / "bench" / "boards" / "public_rp2040_minimal" / "route"
REAL_STEM = "RP2040_minimal"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "V2-FANOUT-INWARD"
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
    """`pcbx fanout <words>` in this process -> (exit code, its ONE document)."""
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
        for words in (("fanout_run_20261210_020000",), ("fanout_run_x", "deeper")):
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
            "a folder beside the board": project.dir / "fanout_run",
            "the folder pcbx_out itself": project.dir / kicad.RUN_FOLDER_NAME,
            "a pcbx_out deeper in the project": project.dir / "sheets" / kicad.RUN_FOLDER_NAME / "run",
            "a name that only begins so": project.dir / (kicad.RUN_FOLDER_NAME + "_2") / "run",
        }
        before = sorted(path.name for path in project.dir.iterdir())
        for what, folder in asked.items():
            with self.subTest(what=what):
                with self.assertRaises(FanoutError) as refused:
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
        with self.assertRaises(FanoutError) as missing:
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
        for action in ('run',):
            with self.subTest(action=action):
                beside = self.home / f"fanout_{action}_here"
                code, document = said_by(action, self.project, "--out", beside)
                self.assertEqual((code, document["ok"], document["exit_code"], document["command"]),
                                 (2, False, 2, f"fanout {action}"))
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
        code, document = said_by("table", cls.project)
        cls.read_before = (code, document["result"])

    def test_under_the_projects_own_pcbx_out_the_run_is_made_and_the_project_is_as_it_was(self):
        self.assertEqual(self.read_before[0], 0)
        out = self.home / kicad.RUN_FOLDER_NAME / "fanout_run_test"
        code, document = said_by("run", self.project, "--out", out)
        self.assertEqual(document["command"], "fanout run")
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
        code, document = said_by("table", self.project)
        self.assertEqual((code, document["result"]), self.read_before)


if __name__ == "__main__":
    unittest.main()
