"""
The cache key of KiCad's footprint poses (pcbx.place.poses `_digest`; task A-119): a run folder of pcbx is left out of
it by the path RELATIVE to the project.

  * a project that itself stands below a `pcbx_out` folder - the working copy of a proof's round - has its OWN
    footprint files in the key: another footprint, another key (the absolute path left every one of them out);
  * a `pcbx_out` folder INSIDE the project is no library: what lies there changes nothing;
  * the key names a footprint file by its path in the project: the same project in two places has the same key.
"""
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx.place import poses

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"


def project_in(folder: Path, footprint: str = "(footprint \"R\")") -> SimpleNamespace:
    """A project folder as `_digest` reads one: a board, a library table, one footprint in a library of its own."""
    (folder / "lib.pretty").mkdir(parents=True, exist_ok=True)
    (folder / "board.kicad_pcb").write_text("(kicad_pcb)", encoding="utf-8")
    (folder / "fp-lib-table").write_text("(fp_lib_table)", encoding="utf-8")
    (folder / "lib.pretty" / "R.kicad_mod").write_text(footprint, encoding="utf-8")
    return SimpleNamespace(pcb_path=folder / "board.kicad_pcb", dir=folder)


class TestTheKey(unittest.TestCase):
    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.folder = Path(tempfile.mkdtemp(dir=TMP))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        found = mock.patch.object(poses.kicad, "find", return_value=SimpleNamespace(version="9.0.6"))
        found.start()
        self.addCleanup(found.stop)

    def test_a_project_below_a_run_folder_has_its_own_footprints_in_the_key(self):
        home = self.folder / "pcbx_out" / "round_1" / "work"
        first = poses._digest(project_in(home))
        second = poses._digest(project_in(home, "(footprint \"R\" (pad 1))"))
        self.assertNotEqual(first, second)

    def test_a_run_folder_inside_the_project_is_no_library(self):
        project = project_in(self.folder / "project")
        first = poses._digest(project)
        inside = self.folder / "project" / "pcbx_out" / "earlier" / "lib.pretty"
        inside.mkdir(parents=True)
        (inside / "R.kicad_mod").write_text("(footprint \"another\")", encoding="utf-8")
        self.assertEqual(poses._digest(project), first)
        (self.folder / "project" / "more.pretty").mkdir()
        (self.folder / "project" / "more.pretty" / "C.kicad_mod").write_text("(footprint \"C\")", encoding="utf-8")
        self.assertNotEqual(poses._digest(project), first)                      # ... a library of the project is one

    def test_the_same_project_in_two_places_has_the_same_key(self):
        plain = poses._digest(project_in(self.folder / "a" / "project"))
        below = poses._digest(project_in(self.folder / "b" / "pcbx_out" / "work" / "project"))
        self.assertEqual(plain, below)

    def test_the_board_and_the_table_are_in_the_key(self):
        project = project_in(self.folder / "project")
        first = poses._digest(project)
        project.pcb_path.write_text("(kicad_pcb (other))", encoding="utf-8")
        second = poses._digest(project)
        (self.folder / "project" / "fp-lib-table").write_text("(fp_lib_table (lib))", encoding="utf-8")
        self.assertEqual(len({first, second, poses._digest(project)}), 3)


if __name__ == "__main__":
    unittest.main()
