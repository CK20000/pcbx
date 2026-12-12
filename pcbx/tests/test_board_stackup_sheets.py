"""
C-613 - a dielectric of several SHEETS is read with every one of them (switch V2-STACKUP-SHEETS).

What was found (B-403's repair, 2026-12-07): KiCad 9 writes a dielectric that is laid up of several sheets as ONE
`(layer "dielectric 1" ...)` node - the first sheet's (thickness ...) (material ...) (epsilon_r ...) (loss_tangent ...),
then for each further sheet the bare word `addsublayer` and that sheet's own figures as further children of the same
node. pcbx/board.py looked for an `(addsublayer ...)` list, found none and read the first sheet alone:
tinytapeout_rp2040 - the only one of the 40 boards of the two manifests that has such layers - stood with 0.06813 mm
between F.Cu and In1.Cu where KiCad counts 0.13626 mm.

What holds with the switch on:
  * `stackup_sheets`: every sheet of a layer, from KiCad's own text;
  * the layer's thickness is the sum of its sheets, its permittivity their mean weighted by thickness (a sheet that
    names none is left out of the mean);
  * the stack-up then adds up to the board's own thickness as KiCad wrote it into the file (1.56252 mm) - KiCad's
    figure, read from the same file;
  * a board without such a layer is read exactly as before and never asks the switch; with the switch off every
    board is read as before.
No KiCad is needed.
"""
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx import improve, sexpr
from pcbx.board import SHEETS_SWITCH, Board, stackup_sheets

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_stackup_sheets_{uuid.uuid4().hex[:8]}"
TINY = ROOT / "boards" / "tinytapeout_rp2040" / "tinytapeout-demo.kicad_pcb"

# KiCad 9.0.6's own text: the stack-up of boards/tinytapeout_rp2040/tinytapeout-demo.kicad_pcb, as it stands there
KICADS_OWN = """		(stackup
			(layer "F.SilkS"
				(type "Top Silk Screen")
				(color "White")
			)
			(layer "F.Paste"
				(type "Top Solder Paste")
			)
			(layer "F.Mask"
				(type "Top Solder Mask")
				(color "Blue")
				(thickness 0.01)
			)
			(layer "F.Cu"
				(type "copper")
				(thickness 0.035)
			)
			(layer "dielectric 1"
				(type "prepreg")
				(color "FR4 natural")
				(thickness 0.06813)
				(material "R-1551(W)")
				(epsilon_r 4.3)
				(loss_tangent 0.02) addsublayer
				(color "FR4 natural")
				(thickness 0.06813)
				(material "R-1551(W)")
				(epsilon_r 4.3)
				(loss_tangent 0.02)
			)
			(layer "In1.Cu"
				(type "copper")
				(thickness 0.035)
			)
			(layer "dielectric 2"
				(type "core")
				(color "FR4 natural")
				(thickness 1.13)
				(material "R-1566(W)")
				(epsilon_r 4.6)
				(loss_tangent 0.02)
			)
			(layer "In2.Cu"
				(type "copper")
				(thickness 0.035)
			)
			(layer "dielectric 3"
				(type "prepreg")
				(color "FR4 natural")
				(thickness 0.06813)
				(material "R-1551(W)")
				(epsilon_r 4.3)
				(loss_tangent 0.02) addsublayer
				(color "FR4 natural")
				(thickness 0.06813)
				(material "R-1551(W)")
				(epsilon_r 4.3)
				(loss_tangent 0.02)
			)
			(layer "B.Cu"
				(type "copper")
				(thickness 0.035)
			)
			(layer "B.Mask"
				(type "Bottom Solder Mask")
				(color "Blue")
				(thickness 0.01)
			)
			(layer "B.Paste"
				(type "Bottom Solder Paste")
			)
			(layer "B.SilkS"
				(type "Bottom Silk Screen")
				(color "White")
			)
			(copper_finish "None")
			(dielectric_constraints yes)
		)"""
# the same board with dielectrics of ONE sheet each (what a board without sub-layers looks like)
ONE_SHEET = KICADS_OWN.replace(""" addsublayer
				(color "FR4 natural")
				(thickness 0.06813)
				(material "R-1551(W)")
				(epsilon_r 4.3)
				(loss_tangent 0.02)""", "")


def board_file(stackup: str, thickness: float = 1.56252) -> Path:
    """A four-layer board file with this stack-up and nothing on it."""
    text = f"""(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness {thickness}) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(4 "In1.Cu" signal)
		(6 "In2.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
	)
	(setup
{stackup}
		(pad_to_mask_clearance 0)
	)
	(net 0 "")
	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"board_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "board.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    return path


def switched(on: bool):
    """The switch on or off for a block - whatever this process tries, and whatever the tree has kept by then."""
    TMP.mkdir(parents=True, exist_ok=True)
    nothing_kept = TMP / "improvements.yaml"
    nothing_kept.write_text("kept: []\n", encoding="utf-8")
    return mock.patch.dict(os.environ, {improve.ENV_TRY: SHEETS_SWITCH if on else "", improve.ENV_FILE: str(nothing_kept)})


def forget_the_switch() -> None:
    """`improve.used()` is what a run writes down as the switches it asked for: start a case without this one."""
    improve._used[:] = [name for name in improve._used if name != SHEETS_SWITCH]


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def one_layer(inner: str):
    """The node of `(layer "dielectric 1" <inner>)`."""
    return sexpr.loads(f'(layer "dielectric 1" {inner})').root


class TheSheetsOfALayer(unittest.TestCase):
    def test_kicads_own_text_gives_every_sheet(self):
        stackup = sexpr.loads(KICADS_OWN).root
        sheets = {layer.atoms()[0].value: stackup_sheets(layer) for layer in stackup.children("layer")}
        self.assertEqual(sheets["dielectric 1"], [(0.06813, 4.3), (0.06813, 4.3)])
        self.assertEqual(sheets["dielectric 2"], [(1.13, 4.6)])
        self.assertEqual(sheets["dielectric 3"], [(0.06813, 4.3), (0.06813, 4.3)])
        self.assertEqual(sheets["F.Cu"], [(0.035, 0.0)])                               # copper names no permittivity
        self.assertEqual(sheets["F.SilkS"], [(0.0, 0.0)])                              # ... and silk no thickness
        self.assertEqual([name for name, found in sheets.items() if len(found) > 1], ["dielectric 1", "dielectric 3"])
        # KiCad writes the board's thickness as the sum of its stack-up: every sheet of every layer is that sum
        self.assertAlmostEqual(sum(sheet[0] for found in sheets.values() for sheet in found), 1.56252, places=9)

    def test_three_sheets_a_locked_thickness_and_a_sheet_without_a_permittivity(self):
        layer = one_layer('(type "prepreg") (thickness 0.1 locked) (material "A") (epsilon_r 4) (loss_tangent 0.02) addsublayer '
                          '(thickness 0.3) (material "B") (epsilon_r 3) addsublayer (thickness 0.2) (material "C")')
        self.assertEqual(stackup_sheets(layer), [(0.1, 4.0), (0.3, 3.0), (0.2, 0.0)])
        self.assertEqual(stackup_sheets(one_layer('(type "core") (thickness 1.13) (epsilon_r 4.6)')), [(1.13, 4.6)])
        self.assertEqual(stackup_sheets(one_layer('(type "Top Solder Paste")')), [(0.0, 0.0)])


class TheBoardsStackUp(unittest.TestCase):
    def read(self, stackup: str, on: bool):
        with switched(on):
            return Board.load(board_file(stackup)).stackup

    def test_with_the_switch_every_sheet_counts_as_in_kicad(self):
        forget_the_switch()
        stackup = self.read(KICADS_OWN, True)
        self.assertIn(SHEETS_SWITCH, improve.used())
        self.assertAlmostEqual(stackup.distance("F.Cu", "In1.Cu"), 0.13626, places=9)  # two sheets of 0.06813 mm
        self.assertAlmostEqual(stackup.distance("In2.Cu", "B.Cu"), 0.13626, places=9)
        self.assertAlmostEqual(stackup.distance("In1.Cu", "In2.Cu"), 1.13, places=9)   # one sheet: as it was
        self.assertAlmostEqual(stackup.epsilon_r("F.Cu", "In1.Cu"), 4.3, places=9)
        self.assertAlmostEqual(stackup.distance("F.Cu", "B.Cu"), 0.13626 + 0.035 + 1.13 + 0.035 + 0.13626, places=9)
        self.assertAlmostEqual(sum(layer["thickness"] for layer in stackup.layers), 1.56252, places=9)     # the file's own

    def test_without_the_switch_the_first_sheet_alone_is_read_as_before(self):
        stackup = self.read(KICADS_OWN, False)
        self.assertAlmostEqual(stackup.distance("F.Cu", "In1.Cu"), 0.06813, places=9)  # what v1 read (the finding)
        self.assertAlmostEqual(sum(layer["thickness"] for layer in stackup.layers), 1.42626, places=9)

    def test_sheets_of_different_stuff_weigh_the_permittivity_by_their_thickness(self):
        mixed = KICADS_OWN.replace("""(loss_tangent 0.02) addsublayer
				(color "FR4 natural")
				(thickness 0.06813)
				(material "R-1551(W)")
				(epsilon_r 4.3)""", """(loss_tangent 0.02) addsublayer
				(color "FR4 natural")
				(thickness 0.20439)
				(material "other")
				(epsilon_r 3.5)""", 1)
        self.assertNotEqual(mixed, KICADS_OWN)
        stackup = self.read(mixed, True)
        self.assertAlmostEqual(stackup.distance("F.Cu", "In1.Cu"), 0.06813 + 0.20439, places=9)
        self.assertAlmostEqual(stackup.epsilon_r("F.Cu", "In1.Cu"), (0.06813 * 4.3 + 0.20439 * 3.5) / 0.27252, places=9)
        self.assertAlmostEqual(stackup.epsilon_r("In2.Cu", "B.Cu"), 4.3, places=9)     # the other dielectric: as it was
        first_alone = self.read(mixed, False)
        self.assertAlmostEqual(first_alone.epsilon_r("F.Cu", "In1.Cu"), 4.3, places=9)

    def test_a_board_without_such_a_layer_is_read_the_same_and_never_asks_the_switch(self):
        self.assertNotIn("addsublayer", ONE_SHEET)
        forget_the_switch()
        with_it, without_it = self.read(ONE_SHEET, True), self.read(ONE_SHEET, False)
        self.assertEqual(with_it.layers, without_it.layers)
        self.assertNotIn(SHEETS_SWITCH, improve.used())
        self.assertAlmostEqual(with_it.distance("F.Cu", "In1.Cu"), 0.06813, places=9)

    @unittest.skipUnless(TINY.is_file(), "boards/tinytapeout_rp2040 is not in this tree")
    def test_the_board_itself_adds_up_to_the_thickness_kicad_wrote_into_it(self):
        with switched(True):
            board = Board.load(TINY)
        self.assertAlmostEqual(board.thickness, 1.56252, places=9)                     # (general (thickness ...)): KiCad's sum
        self.assertAlmostEqual(sum(layer["thickness"] for layer in board.stackup.layers), board.thickness, places=9)
        self.assertAlmostEqual(board.stackup.distance("F.Cu", "In1.Cu"), 0.13626, places=9)
        with switched(False):
            before = Board.load(TINY)
        self.assertAlmostEqual(sum(layer["thickness"] for layer in before.stackup.layers), 1.42626, places=9)


if __name__ == "__main__":
    unittest.main()
