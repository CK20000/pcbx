"""
B-333 - what KiCad ADDS when it loads the user's board gets an identity of its own (pcbx.route.run._own_identities).

KiCad 9 gives a footprint the properties it lacks - a board of KiCad 7 has no "Datasheet" and no "Description" - and
each of them a RANDOM uuid. Every later file of a run inherits them, and the uuids of new copper hang on the sha256
of the file the stage loads (Board.seed_uuids): the same input and the same edits ended with other bytes
(public_rp2040_minimal.route: 68 lines of the filled copy, every track and via of the result). On the route stage's
OWN copy of the filled board:
  * a footprint property whose uuid the user's file does not hold gets the uuid sha256("pcbx property:<the
    footprint's own id>:<the property's name>"), shaped as a uuid - two copies KiCad wrote from one input are the
    same bytes afterwards, and new copper gets the same uuids on both;
  * a uuid the user's file does not hold and that is no footprint property is counted, said and left;
  * where KiCad added nothing the file is not written (its bytes, and every uuid that hangs on them, are what they
    were), and the user's file is never written;
  * the copy is held against THE FILE KiCad LOADED (`loaded`): the user's file where the board is the input, the
    PLACED board where parts were placed first (`pcbx all`) - the copper a placement laid is in that file and is no
    addition of KiCad: nothing is written, said or counted for it (the first build held every fill against the
    user's file and counted the blocks' copper on every place row; found 2026-12-04, after its `done`).
With KiCad (not in the quick suites): the input of public_rp2040_minimal.route filled twice - other bytes; with their
identities - the same bytes; KiCad loads that file again and keeps the uuids; its DRC counts what it counted before.

No KiCad is needed for the first four classes.
"""
import hashlib
import os
import re
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pcbx import kicad
from pcbx.board import Board
from pcbx.route import run as route_run
from pcbx.tests.test_route_core import tiny_board

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_route_identities_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
ADDED = ("Datasheet", "Description")
IDS = re.compile(r'\(uuid\s+"([0-9a-f-]{36})"\)')


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def expected(footprint_id: str, name: str) -> str:
    """The uuid a property KiCad added gets - written out here once more: the bytes of every result of an old-format
    board hang on these words."""
    return str(uuid.UUID(bytes=hashlib.sha256(f"pcbx property:{footprint_id}:{name}".encode("utf-8")).digest()[:16], version=4))


def as_kicad_wrote_it(text: str, more: str = "") -> str:
    """The user's board as KiCad 9 saves it after a load: every footprint has got the two properties it lacked, each
    with a random uuid. `more`: one more top-level item of KiCad's own."""
    out = []
    for line in text.splitlines(keepends=True):
        out.append(line)
        if line.lstrip().startswith('(property "Value"'):
            lead = line[:len(line) - len(line.lstrip())]
            for name in ADDED:
                out.append(f'{lead}(property "{name}" "" (at 0 0 0) (layer "F.Fab") (hide yes) (uuid "{uuid.uuid4()}") '
                           f'(effects (font (size 1 1) (thickness 0.15))))\n')
    written = "".join(out)
    if more:
        cut = written.rstrip().rfind(")")
        written = written[:cut] + more + written[cut:]
    return written


class Fixture(unittest.TestCase):
    PADS = [("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P3", 14, 17, "A")]

    def setUp(self):
        board = tiny_board(self.PADS, "identities")
        self.addCleanup(shutil.rmtree, Path(board.path).parent, True)
        self.folder = Path(board.path).parent
        self.user = Path(board.path)                                       # the file the user gave: three footprints
        self.user_bytes = self.user.read_bytes()
        self.frame = SimpleNamespace(project=SimpleNamespace(pcb_path=self.user), log=mock.Mock(), fact=mock.Mock())   # (not `run`: that is TestCase's own method)

    def written(self, name: str, more: str = "") -> Path:
        folder = self.folder / name
        folder.mkdir()
        path = folder / "tiny.kicad_pcb"
        path.write_text(as_kicad_wrote_it(self.user.read_text(encoding="utf-8"), more), encoding="utf-8", newline="")
        return path


class WhatKiCadAddedGetsAUuidOfItsOwn(Fixture):
    def test_two_copies_kicad_wrote_from_one_input_are_the_same_bytes_afterwards(self):
        first, second = self.written("a"), self.written("b")
        self.assertNotEqual(first.read_bytes(), second.read_bytes())       # KiCad's random uuids: six lines each
        counts = [route_run._own_identities(self.frame, path) for path in (first, second)]
        self.assertEqual(counts, [{"derived": 6, "left": 0}] * 2)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(self.user.read_bytes(), self.user_bytes)          # the user's file is read, never written

    def test_the_uuid_is_derived_from_the_footprint_and_the_name_and_nothing_else_is_touched(self):
        path = self.written("a")
        before = path.read_text(encoding="utf-8")
        route_run._own_identities(self.frame, path)
        after = path.read_text(encoding="utf-8")
        board = Board.load(path)
        self.assertEqual(len(board.footprints), 3)
        wanted = {expected(footprint.uuid, name) for footprint in board.footprints for name in ADDED}
        self.assertEqual(len(wanted), 6)
        self.assertEqual(set(IDS.findall(after)) - set(IDS.findall(self.user.read_text(encoding="utf-8"))), wanted)
        changed = [(old, new) for old, new in zip(before.splitlines(), after.splitlines()) if old != new]
        self.assertEqual(len(changed), 6)                                  # the six lines of the added properties
        for old, new in changed:
            self.assertEqual(IDS.sub("(uuid)", old), IDS.sub("(uuid)", new))      # ... and in them the uuid alone
            self.assertTrue(new.lstrip().startswith(('(property "Datasheet"', '(property "Description"')), new)

    def test_once_more_changes_nothing(self):
        path = self.written("a")
        route_run._own_identities(self.frame, path)
        once = path.read_bytes()
        self.assertEqual(route_run._own_identities(self.frame, path), {"derived": 6, "left": 0})
        self.assertEqual(path.read_bytes(), once)

    def test_the_run_says_what_it_found(self):
        route_run._own_identities(self.frame, self.written("a"))
        self.frame.fact.assert_called_once_with(added_on_load={"derived": 6, "left": 0})
        self.assertIn("6 footprint properties", self.frame.log.call_args[0][0])
        self.assertIn("derived from its footprint and its name", self.frame.log.call_args[0][0])


class WhereKiCadAddedNothingTheFileIsNotWritten(Fixture):
    def test_a_copy_with_the_users_uuids_alone_stays_byte_for_byte(self):
        copy = self.folder / "same" / "tiny.kicad_pcb"
        copy.parent.mkdir()
        shutil.copyfile(self.user, copy)
        with mock.patch("pcbx.sexpr.dump") as dumped, mock.patch("pcbx.sexpr.load") as loaded:
            self.assertEqual(route_run._own_identities(self.frame, copy), {"derived": 0, "left": 0})
        dumped.assert_not_called()
        loaded.assert_not_called()                                         # two readings of text, no tree is built
        self.assertEqual(copy.read_bytes(), self.user_bytes)
        self.frame.log.assert_not_called()
        self.frame.fact.assert_not_called()                                  # run.json is what it was

    def test_a_uuid_that_is_no_footprint_property_is_counted_said_and_left(self):
        stray = str(uuid.uuid4())
        line = (f'\t(gr_line (start 11 11) (end 12 11) (stroke (width 0.1) (type solid)) (layer "Dwgs.User") (uuid "{stray}"))\n')
        path = self.written("a", more=line)
        self.assertEqual(route_run._own_identities(self.frame, path), {"derived": 6, "left": 1})
        self.assertIn(stray, path.read_text(encoding="utf-8"))            # left as KiCad wrote it
        said = self.frame.log.call_args[0][0]
        self.assertIn("1 more uuid", said)
        self.assertIn("left as", said)
        only = self.folder / "only" / "tiny.kicad_pcb"                     # ... also where it is the only thing KiCad added
        only.parent.mkdir()
        text = self.user.read_text(encoding="utf-8")
        cut = text.rstrip().rfind(")")
        only.write_text(text[:cut] + line + text[cut:], encoding="utf-8", newline="")
        kept = only.read_bytes()
        self.assertEqual(route_run._own_identities(self.frame, only), {"derived": 0, "left": 1})
        self.assertEqual(only.read_bytes(), kept)                          # nothing derived: not written


class APlacedBoardIsHeldAgainstTheFileKiCadLoaded(Fixture):
    """`pcbx all`: the route stage fills the PLACED board. The copper its blocks laid stands in the file KiCad loaded
    and not in the file the user gave."""

    COPPER = '\t(segment (start 12 12) (end 16 12) (width 0.2) (layer "F.Cu") (net 1) (uuid "{}"))\n'

    def placed(self) -> tuple:
        """-> (the placed board: the user's file and one track the placement laid, that track's uuid)"""
        laid = str(uuid.uuid4())
        text = self.user.read_text(encoding="utf-8")
        cut = text.rstrip().rfind(")")
        folder = self.folder / "placed"
        folder.mkdir()
        path = folder / "tiny.kicad_pcb"
        path.write_text(text[:cut] + self.COPPER.format(laid) + text[cut:], encoding="utf-8", newline="")
        return path, laid

    def test_the_copper_of_the_placement_is_no_addition_of_kicad(self):
        placed, laid = self.placed()
        filled = self.folder / "filled" / "tiny.kicad_pcb"                 # KiCad's fill of a board of today: its ids are the file's
        filled.parent.mkdir()
        shutil.copyfile(placed, filled)
        kept = filled.read_bytes()
        with mock.patch("pcbx.sexpr.dump") as dumped, mock.patch("pcbx.sexpr.load") as loaded:
            self.assertEqual(route_run._own_identities(self.frame, filled, placed), {"derived": 0, "left": 0})
        dumped.assert_not_called()
        loaded.assert_not_called()                                         # two readings of text, no tree is built
        self.assertEqual(filled.read_bytes(), kept)
        self.frame.log.assert_not_called()                                 # no line in the log ...
        self.frame.fact.assert_not_called()                                # ... and run.json is what it was
        self.assertIn(laid, filled.read_text(encoding="utf-8"))

    def test_held_against_the_users_file_the_same_copper_would_be_counted(self):
        """What `loaded` is for: without it the base is the run's input, and the track of the placement is a uuid that
        file does not hold - the line and the fact every place row got from the first build."""
        placed, laid = self.placed()
        filled = self.folder / "filled" / "tiny.kicad_pcb"
        filled.parent.mkdir()
        shutil.copyfile(placed, filled)
        kept = filled.read_bytes()
        self.assertEqual(route_run._own_identities(self.frame, filled), {"derived": 0, "left": 1})
        self.assertEqual(filled.read_bytes(), kept)                        # (nothing derived: not written, then as now)
        self.frame.fact.assert_called_once_with(added_on_load={"derived": 0, "left": 1})

    def test_an_old_format_board_placed_first_still_gets_its_identities(self):
        placed, laid = self.placed()
        fills = []
        for name in ("a", "b"):                                            # two fills of the placed board by KiCad 9
            path = self.folder / name / "tiny.kicad_pcb"
            path.parent.mkdir()
            path.write_text(as_kicad_wrote_it(placed.read_text(encoding="utf-8")), encoding="utf-8", newline="")
            fills.append(path)
        self.assertNotEqual(fills[0].read_bytes(), fills[1].read_bytes())
        counts = [route_run._own_identities(self.frame, path, placed) for path in fills]
        self.assertEqual(counts, [{"derived": 6, "left": 0}] * 2)          # the six properties; the track is not counted
        self.assertEqual(fills[0].read_bytes(), fills[1].read_bytes())
        text = fills[0].read_text(encoding="utf-8")
        self.assertIn(laid, text)                                          # the placement's track keeps its uuid
        board = Board.load(fills[0])
        wanted = {expected(footprint.uuid, name) for footprint in board.footprints for name in ADDED}
        self.assertEqual(set(IDS.findall(text)) - set(IDS.findall(placed.read_text(encoding="utf-8"))), wanted)
        self.assertIn("the file it loaded", self.frame.log.call_args[0][0])
        self.assertEqual(self.user.read_bytes(), self.user_bytes)          # the user's file is read by nobody here, never written


class NewCopperGetsTheSameUuidsOnBothCopies(Fixture):
    """Board.seed_uuids hangs the uuids of new items on the sha256 of the loaded file: with the random uuids in it
    every track of a run got another uuid; with identities of their own the two files are one, and so is the copper."""

    @staticmethod
    def laid(path: Path) -> list:
        board = Board.load(path)
        board.seed_uuids(0)
        return [board.add_track("A", "F.Cu", (12.0, 12.0), (16.0, 12.0), 0.2).uuid,
                board.add_via("A", (14.0, 12.0), 0.6, 0.3).uuid]

    def test_the_same_uuids_for_the_same_edits(self):
        first, second = self.written("a"), self.written("b")
        self.assertNotEqual(self.laid(first), self.laid(second))           # as the tree stands: nothing in common
        self.assertFalse(set(self.laid(first)) & set(self.laid(second)))
        for path in (first, second):
            route_run._own_identities(self.frame, path)
        self.assertEqual(self.laid(first), self.laid(second))


@unittest.skipIf(QUICK, "KiCad fills a board five times (about a minute): not in the quick suites")
class WithKiCadOnTheOldFormatInput(unittest.TestCase):
    """bench/boards/public_rp2040_minimal/route - a board of KiCad 7 (version 20221018): 34 footprints, none with a
    Datasheet or a Description."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad: {error}")
        cls.source = sorted((ROOT / "bench" / "boards" / "public_rp2040_minimal" / "route").glob("*.kicad_pcb"))[0]
        cls.frame = SimpleNamespace(project=SimpleNamespace(pcb_path=cls.source), log=mock.Mock(), fact=mock.Mock())

    def filled(self, name: str, of: Path) -> Path:
        folder = TMP / name
        folder.mkdir(parents=True)
        kicad.copy_project_context(self.source.parent, folder, self.source.stem, self.source.stem, with_schematic=False)
        out = folder / self.source.name
        kicad.refill_zones(of, out)
        return out

    def test_two_fills_of_one_input_are_the_same_bytes_and_kicad_takes_the_file_as_its_own(self):
        source_bytes = self.source.read_bytes()
        first, second = self.filled("fill_a", self.source), self.filled("fill_b", self.source)
        as_kicad_left_it = TMP / "fill_a_as_kicad_left_it" / self.source.name
        as_kicad_left_it.parent.mkdir(parents=True)
        kicad.copy_project_context(self.source.parent, as_kicad_left_it.parent, self.source.stem, self.source.stem, with_schematic=False)
        shutil.copyfile(first, as_kicad_left_it)
        counts = [route_run._own_identities(self.frame, path) for path in (first, second)]
        self.assertEqual(counts, [{"derived": 68, "left": 0}] * 2)         # Datasheet and Description of 34 footprints
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(self.source.read_bytes(), source_bytes)           # the input is never written
        derived = set(IDS.findall(first.read_text(encoding="utf-8"))) - set(IDS.findall(as_kicad_left_it.read_text(encoding="utf-8")))
        self.assertEqual(len(derived), 68)
        # KiCad loads the file with the derived uuids and writes them back as they are: nothing is made up again
        again = self.filled("fill_again", first)
        self.assertTrue(derived <= set(IDS.findall(again.read_text(encoding="utf-8"))))
        self.assertEqual(route_run._own_identities(self.frame, again)["left"], 0)
        # ... and its DRC counts on that file what it counted on the file as KiCad left it
        counted = [kicad.drc_summary(kicad.drc(path, parity=False)) for path in (as_kicad_left_it, first)]
        self.assertEqual(counted[0]["errors_by_type"], counted[1]["errors_by_type"])
        self.assertEqual(counted[0]["unconnected"], counted[1]["unconnected"])


if __name__ == "__main__":
    unittest.main()
