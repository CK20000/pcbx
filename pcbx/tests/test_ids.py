"""
A-120 - THE IDS OF A BOARD FILE (pcbx.ids; rule 2.7: the same input, the same output).

KiCad 9 gives a footprint the properties it lacks - a board of KiCad 7 has no "Datasheet" and no "Description" - each
under a RANDOM uuid, whenever it writes the board: after a fill, after its own moves. A flow that loads such a file
inherits them, and the uuids of its own copper hang on the sha256 of the file it loads (Board.seed_uuids): the same
input ended with other bytes. v1's route stage has its mend since B-333; the area flow had none (CHECKER-2,
2026-12-08: rp2040_memory and tight_rp2040_mcu, twice each - 68 lines of 34 footprints and every segment and via a
round laid).

  * `pcbx.ids.own`: a footprint property whose id the board KiCad was given does not hold gets the id
    sha256("pcbx property:<the footprint's own id>:<the property's name>") - two files KiCad wrote from one board are
    the same bytes afterwards; an id of KiCad's own that is no footprint property is counted, said and left; where
    KiCad added nothing the file is not written; what KiCad was given is named by the FILE it loaded or by the IDS of
    the board it was handed; copper a flow laid before is no addition of KiCad. THE SAME IDS AS v1's ROUTE STAGE GIVES
    (pcbx.route.run._own_identities): one board, one id for a property, whichever stage meets it first.
  * `pcbx.ids.apart`: the canonical reading of a board with its ids apart - what the ids ARE does not show, everything
    else does; `same`, `sha256_apart`, `compare` and the command `python -m pcbx.ids <a> <b>` (ONE JSON document).
  * A ROUND OF THE AREA FLOW (pcbx.nudge.path.route_rounds): the fill gets its own ids before it is read - two
    rounds of one old-format board lay copper with the same uuids and end with the same bytes; without the mend they
    differ, in ids only.
  * A PLACEMENT OF AN AREA (pcbx.area.place.Placement.save): what KiCad adds when it writes the placed board gets
    its own ids - the same placement is the same bytes.
With KiCad (not in the quick suites): the input of public_rp2040_minimal.route (KiCad 7; 34 footprints) filled twice
by pcbx.place.placer.filled_copy, as a round fills it - other bytes; with their own ids - the same bytes, 68 derived,
none left; copper laid on both gets the same uuids.

No KiCad is needed for the first four classes.
"""
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from shapely.geometry import Polygon

from pcbx import ids, kicad
from pcbx.area import place as area_place
from pcbx.board import Board
from pcbx.nudge import path
from pcbx.place.placer import filled_copy
from pcbx.project import Project
from pcbx.route import run as route_run
from pcbx.tests.test_route_core import tiny_board

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_ids_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
ADDED = ("Datasheet", "Description")
ITEM_IDS = re.compile(r'\(uuid\s+"([0-9a-f-]{36})"\)')
SQUARE = Polygon([(10, 10), (20, 10), (20, 20), (10, 20)])


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def expected(footprint_id: str, name: str) -> str:
    """The id a property KiCad added gets - written out here once more: the bytes of every result of an old-format
    board hang on these words (they are B-333's)."""
    return str(uuid.UUID(bytes=hashlib.sha256(f"pcbx property:{footprint_id}:{name}".encode("utf-8")).digest()[:16], version=4))


def as_kicad_wrote_it(text: str, more: str = "") -> str:
    """A board as KiCad 9 saves it after a load: every footprint has got the two properties it lacked, each under a
    random uuid. `more`: one more top-level item of KiCad's own."""
    out = []
    for line in text.splitlines(keepends=True):
        out.append(line)
        if line.lstrip().startswith('(property "Value"'):
            lead = line[:len(line) - len(line.lstrip())]
            ending = "\r\n" if line.endswith("\r\n") else "\n"
            for name in ADDED:
                out.append(f'{lead}(property "{name}" "" (at 0 0 0) (layer "F.Fab") (hide yes) (uuid "{uuid.uuid4()}") '
                           f'(effects (font (size 1 1) (thickness 0.15)))){ending}')
    written = "".join(out)
    if more:
        cut = written.rstrip().rfind(")")
        written = written[:cut] + more + written[cut:]
    return written


class Fixture(unittest.TestCase):
    PADS = [("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P3", 14, 17, "A")]

    def setUp(self):
        board = tiny_board(self.PADS, "ids")
        self.folder = Path(board.path).parent
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.user = Path(board.path)                                       # the file the user gave: three footprints
        self.user_bytes = self.user.read_bytes()

    def written(self, name: str, more: str = "", of=None) -> Path:
        """A file KiCad wrote from the user's board (or from `of`) into a folder of its own."""
        folder = self.folder / name
        folder.mkdir()
        target = folder / "tiny.kicad_pcb"
        source = self.user if of is None else Path(of)
        target.write_bytes(as_kicad_wrote_it(source.read_bytes().decode("utf-8"), more).encode("utf-8"))
        return target


class WhatKiCadAddedGetsAnIdOfItsOwn(Fixture):
    def test_two_files_kicad_wrote_from_one_board_are_the_same_bytes_afterwards(self):
        first, second = self.written("a"), self.written("b")
        self.assertNotEqual(first.read_bytes(), second.read_bytes())       # KiCad's random ids: six lines each
        counts = [ids.own(target, loaded=self.user) for target in (first, second)]
        self.assertEqual(counts, [{"derived": 6, "left": 0}] * 2)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(self.user.read_bytes(), self.user_bytes)          # the user's file is read, never written

    def test_what_kicad_was_given_is_named_by_its_file_or_by_its_ids(self):
        by_file, by_ids = self.written("a"), self.written("b")
        ids.own(by_file, loaded=self.user)
        handed = Board.load(self.user).dumps()                             # the board as pcbx hands it to KiCad
        self.assertEqual(ids.own(by_ids, known=ids.of_items(handed)), {"derived": 6, "left": 0})
        self.assertEqual(by_file.read_bytes(), by_ids.read_bytes())
        with self.assertRaises(ValueError):
            ids.own(by_file)                                               # neither: nothing is guessed

    def test_the_id_is_derived_from_the_footprint_and_the_name_and_nothing_else_is_touched(self):
        target = self.written("a")
        before = target.read_bytes().decode("utf-8")
        ids.own(target, loaded=self.user)
        after = target.read_bytes().decode("utf-8")
        board = Board.load(target)
        self.assertEqual(len(board.footprints), 3)
        wanted = {expected(footprint.uuid, name) for footprint in board.footprints for name in ADDED}
        self.assertEqual(len(wanted), 6)
        self.assertEqual(wanted, {ids.derived(footprint.uuid, name) for footprint in board.footprints for name in ADDED})
        self.assertEqual(set(ITEM_IDS.findall(after)) - set(ITEM_IDS.findall(self.user_bytes.decode("utf-8"))), wanted)
        changed = [(old, new) for old, new in zip(before.splitlines(), after.splitlines()) if old != new]
        self.assertEqual(len(changed), 6)                                  # the six lines of the added properties
        for old, new in changed:
            self.assertEqual(ITEM_IDS.sub("(uuid)", old), ITEM_IDS.sub("(uuid)", new))      # ... and in them the id alone
            self.assertTrue(new.lstrip().startswith(('(property "Datasheet"', '(property "Description"')), new)

    def test_once_more_changes_nothing(self):
        target = self.written("a")
        ids.own(target, loaded=self.user)
        once = target.read_bytes()
        self.assertEqual(ids.own(target, loaded=self.user), {"derived": 6, "left": 0})
        self.assertEqual(target.read_bytes(), once)

    def test_where_kicad_added_nothing_the_file_is_not_written_and_nothing_is_said(self):
        folder = self.folder / "same"
        folder.mkdir()
        target = folder / "tiny.kicad_pcb"
        shutil.copyfile(self.user, target)
        say = mock.Mock()
        with mock.patch.object(ids.sexpr, "dump") as dump, mock.patch.object(ids.sexpr, "load") as load:
            self.assertEqual(ids.own(target, loaded=self.user, say=say), {"derived": 0, "left": 0})
        dump.assert_not_called()
        load.assert_not_called()                                           # two readings of text: no tree is built
        say.assert_not_called()
        self.assertEqual(target.read_bytes(), self.user_bytes)

    def test_an_id_of_kicads_own_that_is_no_property_is_counted_said_and_left(self):
        stray = str(uuid.uuid4())
        target = self.written("a", more=f'\t(gr_line (start 11 11) (end 12 11) (stroke (width 0.1) (type solid)) (layer "F.SilkS") (uuid "{stray}"))\n')
        said = []
        self.assertEqual(ids.own(target, loaded=self.user, say=said.append), {"derived": 6, "left": 1})
        self.assertIn(stray, target.read_text(encoding="utf-8"))           # left as KiCad wrote it
        self.assertEqual(len(said), 1)                                     # ONE line
        self.assertIn("6 footprint properties", said[0])
        self.assertIn("derived from its footprint and its name", said[0])
        self.assertIn("1 more id(s)", said[0])
        self.assertIn("do not repeat", said[0])

    def test_copper_a_flow_laid_before_is_no_addition_of_kicad(self):
        # the board KiCad was given already holds a track of the flow's own (a placement laid it): held against THAT
        # file nothing but the properties is KiCad's; held against the user's file the track would be counted
        board = Board.load(self.user)
        board.seed_uuids("a flow")
        board.add_track("A", "F.Cu", (12.0, 12.0), (16.0, 12.0), 0.2)
        given = board.save(self.folder / "given" / "tiny.kicad_pcb", apply_moves=False)
        first, second = self.written("a", of=given), self.written("b", of=given)
        self.assertEqual(ids.own(first, loaded=given), {"derived": 6, "left": 0})
        self.assertEqual(ids.own(second, loaded=self.user), {"derived": 6, "left": 1})
        self.assertEqual(first.read_bytes(), second.read_bytes())          # (the track's id is the flow's: the same in both)

    def test_the_same_ids_as_v1s_route_stage_gives(self):
        # ONE board, ONE id for a property - whichever stage meets it first (B-333's words, kept to the letter)
        by_route, by_ids = self.written("a"), self.written("b")
        frame = SimpleNamespace(project=SimpleNamespace(pcb_path=self.user), log=mock.Mock(), fact=mock.Mock())
        self.assertEqual(route_run._own_identities(frame, by_route), {"derived": 6, "left": 0})
        self.assertEqual(ids.own(by_ids, loaded=self.user), {"derived": 6, "left": 0})
        self.assertEqual(by_route.read_bytes(), by_ids.read_bytes())


class ABoardWithItsIdsApart(Fixture):
    A, B = "0f0e0d0c-0b0a-4908-8706-050403020100", "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"

    def test_what_the_ids_are_does_not_show_and_everything_else_does(self):
        first, second = self.written("a"), self.written("b")
        texts = [target.read_bytes().decode("utf-8") for target in (first, second)]
        self.assertNotEqual(texts[0], texts[1])
        self.assertEqual(ids.apart(texts[0]), ids.apart(texts[1]))
        self.assertIsNone(ids.ID.search(ids.apart(texts[0])))               # no id is left in the reading
        self.assertEqual(ids.apart(texts[0]).count("id:"), len(ids.ID.findall(texts[0])))
        self.assertTrue(ids.same(first, second))
        self.assertEqual(ids.sha256_apart(first), ids.sha256_apart(second))
        self.assertTrue(ids.same(first, first))                             # the same bytes are the same
        # anything else shows: one coordinate
        moved = self.folder / "moved.kicad_pcb"
        moved.write_bytes(texts[1].replace("(at 16 12)", "(at 16.5 12)", 1).encode("utf-8"))
        self.assertNotEqual(moved.read_bytes(), second.read_bytes())
        self.assertFalse(ids.same(first, moved))
        self.assertNotEqual(ids.sha256_apart(first), ids.sha256_apart(moved))

    def test_an_id_is_the_number_of_its_first_appearance_wherever_it_stands(self):
        text = f'(uuid "{self.A}") (members "{self.A}" "{self.B}") (path "/{self.B}/{self.A}") (uuid "{self.B.upper()}")'
        self.assertEqual(ids.apart(text), '(uuid "id:1") (members "id:1" "id:2") (path "/id:2/id:1") (uuid "id:2")')

    def test_which_places_share_an_id_shows(self):
        shared = f'(uuid "{self.A}") (uuid "{self.A}")'
        apart = f'(uuid "{self.A}") (uuid "{self.B}")'
        self.assertNotEqual(ids.apart(shared), ids.apart(apart))
        self.assertEqual(ids.apart(apart), ids.apart(f'(uuid "{self.B}") (uuid "{self.A}")'))   # which is which: not shown

    def test_compare_says_how_two_files_stand_to_each_other(self):
        first, second = self.written("a"), self.written("b")
        told = ids.compare(first, second)
        self.assertEqual((told["same_bytes"], told["same_ids_apart"], told["lines_that_differ"], told["first_difference"]),
                         (False, True, 6, None))
        self.assertNotEqual(told["sha256"][0], told["sha256"][1])
        self.assertEqual(told["sha256_apart"][0], told["sha256_apart"][1])
        self.assertEqual(told["sha256_apart"][0], ids.sha256_apart(first))
        self.assertEqual(told["ids"][0], told["ids"][1])
        itself = ids.compare(first, first)
        self.assertEqual((itself["same_bytes"], itself["same_ids_apart"], itself["lines_that_differ"]), (True, True, 0))
        # another board: the first line of the canonical readings that differs is named
        text = second.read_bytes().decode("utf-8")
        moved = self.folder / "moved.kicad_pcb"
        moved.write_bytes(text.replace("(at 16 12)", "(at 16.5 12)", 1).encode("utf-8"))
        other = ids.compare(first, moved)
        self.assertEqual((other["same_bytes"], other["same_ids_apart"]), (False, False))
        line = next(number for number, row in enumerate(text.splitlines(), start=1) if "(at 16 12)" in row)
        self.assertEqual(other["first_difference"]["line"], line)
        self.assertIn("(at 16 12)", other["first_difference"]["first"])
        self.assertIn("(at 16.5 12)", other["first_difference"]["second"])
        self.assertEqual(json.loads(json.dumps(other)), other)              # plain JSON, no clock, no path

    def test_the_command_prints_one_json_document(self):
        first, second = self.written("a"), self.written("b")
        heard = io.StringIO()
        with contextlib.redirect_stdout(heard):
            code = ids.main([str(first), str(second)])
        told = json.loads(heard.getvalue())                                 # ONE document
        self.assertEqual((code, told["same_bytes"], told["same_ids_apart"]), (0, False, True))
        moved = self.folder / "moved.kicad_pcb"
        moved.write_bytes(second.read_bytes().decode("utf-8").replace("(at 16 12)", "(at 16.5 12)", 1).encode("utf-8"))
        heard = io.StringIO()
        with contextlib.redirect_stdout(heard):
            code = ids.main([str(first), str(moved)])
        self.assertEqual((code, json.loads(heard.getvalue())["same_ids_apart"]), (1, False))
        heard = io.StringIO()
        with contextlib.redirect_stdout(heard):
            code = ids.main([str(first)])
        self.assertEqual((code, json.loads(heard.getvalue())["errors"][0]["code"]), (2, "usage"))


class ARoundOfTheAreaFlowReadsAFillWithItsOwnIds(Fixture):
    """pcbx.nudge.path.route_rounds with a real board and stand-ins for KiCad and the router: the fill is the model's
    board as KiCad 9 would write it (the two properties, random ids), the router lays one track and one via."""

    def round_of(self, name: str, mend: bool = True):
        board = Board.load(self.user)
        model = SimpleNamespace(board=board, mark=lambda: 0, take_back=lambda mark: 0)
        said = []

        def fill(board, project, folder):
            folder = Path(folder)
            folder.mkdir(parents=True)
            target = folder / "tiny.kicad_pcb"
            target.write_bytes(as_kicad_wrote_it(board.dumps()).encode("utf-8"))
            return target

        def confined(board, *args, **kwargs):
            board.add_track("A", "F.Cu", (12.0, 12.0), (16.0, 12.0), 0.2)
            board.add_via("A", (14.0, 12.0), 0.6, 0.3)
            return {"open": [], "exits": [], "totals": {"joined": 1, "connections": 1}}

        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(path, "filled_copy", side_effect=fill))
            stack.enter_context(mock.patch.object(path, "Rules", return_value=None))
            if not mend:
                stack.enter_context(mock.patch.object(path, "own_ids", return_value={"derived": 0, "left": 0}))
            rounds, stands, kept = path.route_rounds(
                SimpleNamespace(pro=None, dru=None), model, None, {}, {}, {}, keep_in=SQUARE, layers=["F.Cu"],
                nets=None, exits=[], closed=[], work_dir=self.folder / name, time_limit_s=None, began=0.0,
                say=said.append, name="area x", confined_module=SimpleNamespace(confined=confined))
        self.assertEqual((len(rounds), stands), (1, 1))
        return rounds[0], kept.dumps(), said

    def test_two_rounds_of_one_board_end_with_the_same_bytes(self):
        (first, first_text, first_said), (second, second_text, _said) = self.round_of("a"), self.round_of("b")
        self.assertEqual(first_text, second_text)                           # the properties AND the round's copper
        self.assertEqual(first["added_by_kicad"], {"derived": 6, "left": 0})
        self.assertEqual(second["added_by_kicad"], {"derived": 6, "left": 0})
        heard = [line for line in first_said if "KiCad added" in line]
        self.assertEqual(len(heard), 1)                                     # said once, headed by the round's name
        self.assertTrue(heard[0].startswith("area x: KiCad added 6 footprint properties"), heard[0])
        board = Board.load(self.user)
        for footprint in board.footprints:
            for name in ADDED:
                self.assertIn(expected(footprint.uuid, name), first_text)
        self.assertEqual(self.user.read_bytes(), self.user_bytes)          # the user's file is read, never written

    def test_without_the_mend_they_differ_in_ids_only(self):
        (first, first_text, first_said), (_second, second_text, _said) = self.round_of("a", mend=False), self.round_of("b", mend=False)
        self.assertNotEqual(first_text, second_text)                        # as the tree stood: other bytes each time
        self.assertEqual(ids.apart(first_text), ids.apart(second_text))     # ... the same board with its ids apart
        differ = [(old, new) for old, new in zip(first_text.splitlines(), second_text.splitlines()) if old != new]
        self.assertEqual(len(differ), 8)                                    # six properties, the track and the via
        self.assertNotIn("added_by_kicad", first)
        self.assertEqual([line for line in first_said if "KiCad added" in line], [])


class APlacementOfAnAreaIsWrittenWithItsOwnIds(Fixture):
    """pcbx.area.place.Placement.save with a stand-in for the model: its `save` is KiCad's own move of the parts -
    the file KiCad writes has the two properties under random ids."""

    def placement(self, kicad_adds: bool = True):
        board = Board.load(self.user)

        def write(target):
            target = Path(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            text = board.dumps()
            target.write_bytes((as_kicad_wrote_it(text) if kicad_adds else text).encode("utf-8"))
            return target

        return SimpleNamespace(state="placed", unplaced=[], kept_outside=[], area=SimpleNamespace(id="x"),
                               model=SimpleNamespace(save=write, board=board), added_by_kicad=None)

    def test_the_same_placement_is_the_same_bytes(self):
        one, other = self.placement(), self.placement()
        first = area_place.Placement.save(one, self.folder / "p1" / "tiny.kicad_pcb")
        second = area_place.Placement.save(other, self.folder / "p2" / "tiny.kicad_pcb")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual((one.added_by_kicad, other.added_by_kicad), ({"derived": 6, "left": 0},) * 2)
        text = first.read_bytes().decode("utf-8")
        for footprint in Board.load(self.user).footprints:
            for name in ADDED:
                self.assertIn(expected(footprint.uuid, name), text)
        self.assertEqual(self.user.read_bytes(), self.user_bytes)

    def test_where_kicad_adds_nothing_the_file_is_as_it_was_written(self):
        one = self.placement(kicad_adds=False)
        written = area_place.Placement.save(one, self.folder / "p" / "tiny.kicad_pcb")
        self.assertEqual(written.read_bytes(), Board.load(self.user).dumps().encode("utf-8"))
        self.assertEqual(one.added_by_kicad, {"derived": 0, "left": 0})


@unittest.skipIf(QUICK, "KiCad moves and fills a board twice (about a minute): not in the quick suites")
class WithKiCadOnTheOldFormatInput(unittest.TestCase):
    """bench/boards/public_rp2040_minimal/route - a board of KiCad 7 (version 20221018): 34 footprints, none with a
    Datasheet or a Description. Filled as a round of the area flow fills it: pcbx.place.placer.filled_copy."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad: {error}")
        source = sorted((ROOT / "bench" / "boards" / "public_rp2040_minimal" / "route").glob("*.kicad_pcb"))[0]
        cls.source_bytes = source.read_bytes()
        cls.source = source
        work = TMP / "old_format" / "work"
        work.mkdir(parents=True)
        kicad.copy_project_context(source.parent, work, source.stem, source.stem, with_schematic=False)
        cls.board_file = work / source.name
        shutil.copyfile(source, cls.board_file)
        cls.project = Project.open(cls.board_file)

    def test_two_fills_of_a_round_are_the_same_bytes_and_so_is_the_copper_laid_on_them(self):
        board = Board.load(self.board_file)
        first = filled_copy(board, self.project, TMP / "old_format" / "round_a")
        second = filled_copy(board, self.project, TMP / "old_format" / "round_b")
        self.assertNotEqual(first.read_bytes(), second.read_bytes())       # KiCad's random ids
        self.assertTrue(ids.same(first, second))                           # ... and nothing else: the same with ids apart
        said = []
        counts = [path.own_ids(target, board, said.append, "area x") for target in (first, second)]
        self.assertEqual(counts, [{"derived": 68, "left": 0}] * 2)         # Datasheet and Description of 34 footprints
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(len(said), 2)
        self.assertTrue(said[0].startswith("area x: KiCad added 68 footprint properties"), said[0])
        laid = []
        for target in (first, second):
            copy = Board.load(target)
            copy.seed_uuids("area x/1")
            pad = next(pad for footprint in copy.footprints for pad in footprint.pads if pad.net and "F.Cu" in pad.layers)
            x, y = pad.pos
            laid.append(copy.add_track(pad.net, "F.Cu", (x, y), (x + 0.2, y), 0.15).uuid)
        self.assertEqual(laid[0], laid[1])                                  # the same uuid for the same copper
        self.assertEqual(self.source.read_bytes(), self.source_bytes)      # the input is never written
        self.assertEqual(self.board_file.read_bytes(), self.source_bytes)  # ... and neither is the flow's working copy


if __name__ == "__main__":
    unittest.main()
