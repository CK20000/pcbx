"""
B-403 (F4-3) - the length of a net as KiCad 9's DRC counts it (pcbx.tune.length; knowledge/research/length_tuning.md
section 2).

  * every segment and arc counts in full - nothing is cut off in a pad, segments on each other are not merged;
  * a through via counts the whole stack distance from F.Cu to B.Cu (middle of copper to middle of copper) when it
    is connected on BOTH outer layers - by a track, an arc, a via or a pad - and nothing when it changes between an
    outer and an inner layer or between two inner layers: what KiCad 9.0.6 does (measured), not what its help says;
  * the pad-to-die length of every pad of the net is added; with the project's via heights off no via counts;
  * a board WITHOUT a stack-up in its file gets KiCad's default one: the dielectrics share the board's thickness
    less 0.035 mm for every copper layer and 0.01 mm for every solder mask the board has (MEASURED 2026-12-07 on
    public_devobordo: 1.545 mm a via where pcbx had 1.565);
  * the pad-to-die lengths of a net are added in a 32-bit number of nanometres, as KiCad 9.0.6 does: the sum wraps
    at 2147.483647 mm (MEASURED on hackrf_one, whose file carries -1518.485687 mm on many pads);
  * `length_of_points`: the length of a run of straight pieces - what a meander's geometry and its bookkeeping
    both count (C-610, B-402);
  * AGAINST KICAD ITSELF (class `AgainstKicad`, needs KiCad; PCBX_QUICK=1 leaves it out): a rule no net can keep on a
    copy makes the DRC print its own length of every net - pcbx's figure equals it to 0.001 mm on the owner's H743
    (a stack-up in the file), on a two-layer board, on a board without a stack-up, and on small boards made here:
    through, blind, buried and micro vias with and without a stack-up, pad-to-die sums, a net whose name cannot be
    quoted, a project that switched its length check off.
"""
import contextlib
import io
import json
import math
import os
import shutil
import unittest
import uuid
from pathlib import Path

from pcbx import tune
from pcbx.board import Board
from pcbx.project import Project
from pcbx.tune import cli as tune_cli
from pcbx.tune import judge

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_length_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(4 "In1.Cu" signal)
		(6 "In2.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(35 "F.Fab" user)
	)
	(setup
		(stackup
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "prepreg") (thickness 0.2) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "In1.Cu" (type "copper") (thickness 0.0175))
			(layer "dielectric 2" (type "core") (thickness 1.065) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "In2.Cu" (type "copper") (thickness 0.0175))
			(layer "dielectric 3" (type "prepreg") (thickness 0.2) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "B.Cu" (type "copper") (thickness 0.035))
		)
		(pad_to_mask_clearance 0)
	)
	(net 0 "")
	(net 1 "A")
	(net 2 "B")
"""
F_TO_B = 0.2 + 0.0175 + 1.065 + 0.0175 + 0.2 + (0.035 + 0.035) / 2.0      # 1.535 mm: middle of F.Cu to middle of B.Cu
NETS = {"A": 1, "B": 2}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def board_of(pads=(), extra: str = "", name: str = "length") -> Board:
    """A four-layer board with a stack-up. `pads`: (ref, x, y, net, die_length) - one 0.6 mm SMD pad on F.Cu each;
    `extra`: more of the board file (an arc)."""
    text = HEAD
    for number, (ref, x, y, net, die) in enumerate(pads):
        tail = f"{number:02d}"
        die_text = f" (die_length {die})" if die else ""
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {NETS[net]} "{net}"){die_text} (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""
    text += extra
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "length.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


IDS = {"F.Cu": 0, "B.Cu": 2, "In1.Cu": 4, "In2.Cu": 6, "In3.Cu": 8, "In4.Cu": 10, "F.Mask": 1, "B.Mask": 3}
STACKUP = HEAD[HEAD.index("\t\t(stackup"):HEAD.index("\t\t(pad_to_mask_clearance")]
FOUR = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")
# HEAD's stack-up with each prepreg in TWO SHEETS, as KiCad 9 writes a dielectric with sub-layers: the word
# `addsublayer`, then the next sheet's own figures inside the same node - 0.07 + 0.13 mm where HEAD has 0.2 mm
SHEETS = STACKUP.replace(
    '(thickness 0.2) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))',
    '(thickness 0.07) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02) addsublayer\n'
    '\t\t\t\t(thickness 0.13) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))')
SIX = ("F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu")
# (net, the via's kind, the layer of its first track, the layer of its second): 3 mm of track, the via, 2 mm of track
VIAS = (("TFB", "through", "F.Cu", "B.Cu"), ("TF1", "through", "F.Cu", "In1.Cu"), ("T12", "through", "In1.Cu", "In2.Cu"),
        ("T2B", "through", "In2.Cu", "B.Cu"), ("BF1", "blind", "F.Cu", "In1.Cu"), ("BF2", "blind", "F.Cu", "In2.Cu"),
        ("B12", "blind", "In1.Cu", "In2.Cu"), ("B2B", "blind", "In2.Cu", "B.Cu"), ("B1B", "blind", "In1.Cu", "B.Cu"),
        ("MF1", "micro", "F.Cu", "In1.Cu"), ("M2B", "micro", "In2.Cu", "B.Cu"))


def bare_file(copper=("F.Cu", "B.Cu"), masks=("F.Mask", "B.Mask"), thickness=1.6, vias=(), pads=(), tracks=(), stackup=False,
              name="bare") -> Path:
    """A board file as KiCad 9 writes it, WITHOUT a stack-up of its own unless `stackup` (True: the four layers of
    HEAD; a text: that stack-up):
    `copper` and `masks` are its layers. `vias`: rows as VIAS - a net each. `pads`: (net, x, y, die_length) - one
    0.6 mm SMD pad on F.Cu each. `tracks`: (net, layer, x0, y0, x1, y1)."""
    nets = []
    for net in [row[0] for row in vias] + [row[0] for row in pads] + [row[0] for row in tracks]:
        if net not in nets:
            nets.append(net)
    lines = ["(kicad_pcb", "\t(version 20241229)", '\t(generator "pcbnew")', '\t(generator_version "9.0")',
             f"\t(general (thickness {thickness}) (legacy_teardrops no))", '\t(paper "A4")', "\t(layers"]
    lines += [f'\t\t({IDS[layer]} "{layer}" {"signal" if layer.endswith(".Cu") else "user"})' for layer in list(copper) + list(masks)]
    lines += ['\t\t(25 "Edge.Cuts" user)', '\t\t(35 "F.Fab" user)', "\t)", "\t(setup"]
    if stackup:
        lines.append((STACKUP if stackup is True else stackup).rstrip("\n"))
    lines += ["\t\t(pad_to_mask_clearance 0)", "\t)", '\t(net 0 "")']
    lines += [f'\t(net {number} "{net}")' for number, net in enumerate(nets, start=1)]
    count = 0

    def uuid_of(kind: int) -> str:
        return f"00000000-0000-4000-8000-0000{kind:02d}{count:06d}"
    for row, (net, kind, first, second) in enumerate(vias, start=1):
        count += 1
        y, number = 10.0 + 3.0 * row, nets.index(net) + 1
        span = ("F.Cu", "B.Cu") if kind == "through" else (first, second)
        word = "" if kind == "through" else kind + " "
        lines.append(f'\t(segment (start 12 {y}) (end 15 {y}) (width 0.2) (layer "{first}") (net {number}) (uuid "{uuid_of(1)}"))')
        lines.append(f'\t(via {word}(at 15 {y}) (size 0.6) (drill 0.3) (layers "{span[0]}" "{span[1]}") (net {number}) (uuid "{uuid_of(2)}"))')
        lines.append(f'\t(segment (start 15 {y}) (end 17 {y}) (width 0.2) (layer "{second}") (net {number}) (uuid "{uuid_of(3)}"))')
    for net, x, y, die in pads:
        count += 1
        die_text = f" (die_length {die})" if die else ""
        lines.append(f'\t(footprint "T:P" (layer "F.Cu") (uuid "{uuid_of(4)}") (at {x} {y})')
        lines.append(f'\t\t(property "Reference" "P{count}" (at 0 -1 0) (layer "F.Fab") (uuid "{uuid_of(5)}") '
                     "(effects (font (size 1 1) (thickness 0.15))))")
        lines.append(f'\t\t(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "{uuid_of(6)}") (effects (font (size 1 1) (thickness 0.15))))')
        lines.append("\t\t(attr smd)")
        lines.append(f'\t\t(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {nets.index(net) + 1} "{net}"){die_text} '
                     f'(uuid "{uuid_of(7)}"))')
        lines.append("\t)")
    for net, layer, x0, y0, x1, y1 in tracks:
        count += 1
        lines.append(f'\t(segment (start {x0} {y0}) (end {x1} {y1}) (width 0.2) (layer "{layer}") (net {nets.index(net) + 1}) '
                     f'(uuid "{uuid_of(8)}"))')
    lines.append('\t(gr_rect (start 5 5) (end 40 80) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") '
                 '(uuid "00000000-0000-4000-8000-000000000999"))')
    lines.append(")")
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "length.kicad_pcb"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# pad-to-die lengths as board files carry them (hackrf_one: -1518.485687 mm on many pads), a net each: two pads 5 mm
# apart, joined by one track -> (the die lengths in the file, the sum as KiCad 9.0.6 adds it)
DIES = {"D1": ((0.5, 0), 0.5), "D2": ((-3, 0), -3.0), "D3": ((-1518.485687, -1518.485687), 1257.995922),
        "D4": ((1200, 1200), -1894.967296), "D5": ((2000, 0), 2000.0), "D6": ((-2000, 0), -2000.0),
        "D7": ((1518.485687, 700), -2076.481609), "D9": ((-1518.485687, 1600), 81.514313), "DA": ((0.18034, 0.01524), 0.19558)}


def die_file(name="dies") -> Path:
    pads, tracks = [], []
    for row, (net, (dies, _sum)) in enumerate(DIES.items(), start=1):
        y = 10.0 + 3.0 * row
        pads += [(net, 12.0 + 5.0 * index, y, die) for index, die in enumerate(dies)]
        tracks.append((net, "F.Cu", 12.0, y, 17.0, y))
    return bare_file(pads=pads, tracks=tracks, name=name)


class Arithmetic(unittest.TestCase):
    def test_every_segment_counts_in_full(self):
        board = board_of([("P1", 12, 12, "A", 0), ("P2", 15, 16, "A", 0)])
        board.add_track("A", "F.Cu", (12.0, 12.0), (15.0, 12.0), 0.2)           # it starts in the middle of a pad: nothing is cut off
        board.add_track("A", "F.Cu", (15.0, 12.0), (15.0, 16.0), 0.2)
        found = tune.length(board, "A")
        self.assertEqual(found, {"total_mm": 7.0, "tracks_mm": 7.0, "vias_mm": 0.0, "pad_to_die_mm": 0.0, "vias": 0, "via_rows": []})
        board.add_track("A", "F.Cu", (12.0, 12.0), (15.0, 12.0), 0.2)           # a segment on a segment counts again
        self.assertEqual(tune.length(board, "A")["total_mm"], 10.0)
        self.assertEqual(tune.length(board, "B")["total_mm"], 0.0)              # a net without copper
        json.dumps(found)

    def test_an_arc_counts_its_own_length(self):
        arc = ('\t(arc (start 12 14) (mid 12.585786 12.585786) (end 14 12) (width 0.2) (layer "F.Cu") (net 1) '
               '(uuid "00000000-0000-4000-8000-000000000a01"))\n')
        board = board_of(extra=arc, name="arc")
        self.assertAlmostEqual(tune.length(board, "A")["total_mm"], math.pi, places=4)      # a quarter of a circle of 2 mm radius

    def test_a_through_via_counts_only_when_it_is_connected_on_both_outer_layers(self):
        board = board_of(name="vias")
        board.add_track("A", "F.Cu", (12.0, 12.0), (15.0, 12.0), 0.2)
        board.add_via("A", (15.0, 12.0), 0.6, 0.3)
        board.add_track("A", "B.Cu", (15.0, 12.0), (15.0, 16.0), 0.2)
        found = tune.length(board, "A")
        self.assertAlmostEqual(found["vias_mm"], F_TO_B, places=6)
        self.assertAlmostEqual(found["total_mm"], 7.0 + 1.535, places=6)
        self.assertEqual((found["vias"], found["via_rows"][0]["connected_on"], found["via_rows"][0]["at"]), (1, ["F.Cu", "B.Cu"], [15.0, 12.0]))
        board.add_track("B", "F.Cu", (12.0, 17.0), (15.0, 17.0), 0.2)           # from the top layer to an inner one: KiCad counts 0
        board.add_via("B", (15.0, 17.0), 0.6, 0.3)
        board.add_track("B", "In2.Cu", (15.0, 17.0), (18.0, 17.0), 0.2)
        found = tune.length(board, "B")
        self.assertEqual((found["total_mm"], found["vias_mm"], found["vias"]), (6.0, 0.0, 0))
        self.assertEqual(found["via_rows"][0]["connected_on"], ["F.Cu"])
        self.assertIn("F.Cu and B.Cu only", found["via_rows"][0]["why"])
        board = board_of(name="inner")                                         # between two inner layers: 0 as well
        board.add_track("A", "In1.Cu", (12.0, 12.0), (15.0, 12.0), 0.2)
        board.add_via("A", (15.0, 12.0), 0.6, 0.3)
        board.add_track("A", "In2.Cu", (15.0, 12.0), (15.0, 16.0), 0.2)
        found = tune.length(board, "A")
        self.assertEqual((found["total_mm"], found["via_rows"][0]["connected_on"]), (7.0, []))
        board.add_track("A", "F.Cu", (15.2, 12.0), (18.0, 12.0), 0.2)           # copper that TOUCHES the land joins: the track ends 0.2 mm off its centre
        board.add_track("A", "B.Cu", (15.0, 11.7), (15.0, 11.0), 0.2)
        found = tune.length(board, "A")
        self.assertAlmostEqual(found["total_mm"], 7.0 + 2.8 + 0.7 + 1.535, places=6)

    def test_a_pad_and_a_second_via_connect_a_via_too(self):
        board = board_of([("P1", 12, 12, "A", 0)], name="pad")
        board.add_via("A", (12.0, 12.0), 0.6, 0.3)                              # in the pad on F.Cu ...
        board.add_track("A", "B.Cu", (12.0, 12.0), (12.0, 15.0), 0.2)           # ... and a track on B.Cu
        found = tune.length(board, "A")
        self.assertAlmostEqual(found["total_mm"], 3.0 + 1.535, places=6)
        board.add_via("A", (12.0, 15.4), 0.6, 0.3)                              # a via whose land touches the track's end on B.Cu only
        self.assertEqual(tune.length(board, "A")["vias"], 1)
        board.add_via("A", (12.0, 15.9), 0.6, 0.3)                              # ... and one that touches that via: on every layer, F.Cu too
        rows = {tuple(row["at"]): row for row in tune.length(board, "A")["via_rows"]}
        self.assertEqual(rows[(12.0, 15.4)]["connected_on"], ["F.Cu", "B.Cu"])
        self.assertEqual(rows[(12.0, 15.9)]["connected_on"], ["F.Cu", "B.Cu"])
        self.assertEqual(tune.length(board, "A")["vias"], 3)

    def test_the_pad_to_die_length_of_every_pad_is_added(self):
        board = board_of([("P1", 12, 12, "A", 1.25), ("P2", 16, 12, "A", 0.5), ("P3", 12, 16, "B", 2.0)], name="die")
        board.add_track("A", "F.Cu", (12.0, 12.0), (16.0, 12.0), 0.2)
        found = tune.length(board, "A")
        self.assertEqual((found["pad_to_die_mm"], found["total_mm"]), (1.75, 5.75))
        self.assertEqual(tune.length(board, "B")["total_mm"], 2.0)

    def test_with_the_projects_via_heights_off_no_via_counts(self):
        board = board_of(name="off")
        board.add_track("A", "F.Cu", (12.0, 12.0), (15.0, 12.0), 0.2)
        board.add_via("A", (15.0, 12.0), 0.6, 0.3)
        board.add_track("A", "B.Cu", (15.0, 12.0), (15.0, 16.0), 0.2)
        found = tune.length(board, "A", use_height=False)
        self.assertEqual((found["total_mm"], found["vias_mm"], found["vias"]), (7.0, 0.0, 0))
        self.assertIn("use_height_for_length_calcs", found["via_rows"][0]["why"])

    def test_a_blind_via_is_read_by_the_same_loop_over_the_layer_ids(self):
        """KiCad 9's ids: F.Cu 0, B.Cu 2, In1.Cu 4, In2.Cu 6. From F.Cu to In1.Cu the loop runs from 0 to 4 and
        finds both ends; from In2.Cu (6) to B.Cu (2) it does not run at all."""
        self.assertEqual(tune.layer_ids(board_of(name="ids")), {"F.Cu": 0, "In1.Cu": 4, "In2.Cu": 6, "B.Cu": 2})
        board = board_of(name="blind")
        board.add_track("A", "F.Cu", (12.0, 12.0), (15.0, 12.0), 0.2)
        board.add_via("A", (15.0, 12.0), 0.6, 0.3, layers=("F.Cu", "In1.Cu"))
        board.add_track("A", "In1.Cu", (15.0, 12.0), (15.0, 16.0), 0.2)
        found = tune.length(board, "A")
        self.assertAlmostEqual(found["vias_mm"], 0.2 + (0.035 + 0.0175) / 2.0, places=6)
        board.add_track("B", "In2.Cu", (12.0, 17.0), (15.0, 17.0), 0.2)
        board.add_via("B", (15.0, 17.0), 0.6, 0.3, layers=("In2.Cu", "B.Cu"))
        board.add_track("B", "B.Cu", (15.0, 17.0), (18.0, 17.0), 0.2)
        found = tune.length(board, "B")
        self.assertEqual((found["vias_mm"], found["via_rows"][0]["connected_on"]), (0.0, []))
        self.assertIn("no two layers", found["via_rows"][0]["why"])

    def test_the_stack_distance_is_from_the_middle_of_the_copper_to_the_middle_of_the_copper(self):
        board = board_of(name="stack")
        self.assertAlmostEqual(tune.via_height(board, "F.Cu", "B.Cu"), 1.535, places=6)
        self.assertAlmostEqual(tune.via_height(board, "B.Cu", "F.Cu"), 1.535, places=6)
        self.assertAlmostEqual(tune.via_height(board, "F.Cu", "In1.Cu"), 0.22625, places=6)
        self.assertAlmostEqual(tune.via_height(board, "In1.Cu", "In2.Cu"), 1.0825, places=6)
        self.assertEqual(tune.via_height(board, "F.Cu", "F.Cu"), 0.0)

    def test_a_dielectric_of_several_sheets_counts_every_one_of_them(self):
        """MEASURED by CHECKER-2 on tinytapeout_rp2040 (B-403's first verdict, 2026-12-07): its prepregs are two sheets
        of 0.06813 mm each (`addsublayer` in the file), and every via counted 0.13626 mm short - one sheet of each."""
        self.assertEqual(SHEETS.count("addsublayer"), 2)
        board = Board.load(bare_file(copper=FOUR, stackup=SHEETS, vias=VIAS[:1], name="sheets"))
        self.assertAlmostEqual(tune.via_height(board, "F.Cu", "In1.Cu"), 0.22625, places=6)      # 0.0175 + 0.07 + 0.13 + 0.00875
        self.assertAlmostEqual(tune.via_height(board, "In2.Cu", "B.Cu"), 0.22625, places=6)
        self.assertAlmostEqual(tune.via_height(board, "In1.Cu", "In2.Cu"), 1.0825, places=6)     # the core has one sheet
        self.assertAlmostEqual(tune.via_height(board, "F.Cu", "B.Cu"), F_TO_B, places=6)
        self.assertAlmostEqual(tune.length(board, "TFB")["total_mm"], 5.0 + F_TO_B, places=6)
        whole = Board.load(bare_file(copper=FOUR, stackup=True, vias=VIAS[:1], name="one_sheet"))  # ... as with one sheet of 0.2 mm
        self.assertEqual(tune.length(board, "TFB")["total_mm"], tune.length(whole, "TFB")["total_mm"])

    def test_the_lengths_of_many_nets_at_once(self):
        board = board_of([("P1", 12, 12, "A", 0.5)], name="many")
        board.add_track("A", "F.Cu", (12.0, 12.0), (15.0, 12.0), 0.2)
        board.add_track("B", "B.Cu", (12.0, 17.0), (18.0, 17.0), 0.2)
        table = tune.lengths(board)
        self.assertEqual(sorted(table), ["A", "B"])
        self.assertEqual({net: found["total_mm"] for net, found in table.items()}, {"A": 3.5, "B": 6.0})
        self.assertEqual(table["A"], tune.length(board, "A"))
        self.assertEqual(sorted(tune.lengths(board, ["B"])), ["B"])

    def test_a_board_without_a_stack_up_has_kicads_default_one(self):
        """MEASURED against KiCad 9.0.6 (B-403, 2026-12-07; work/BUILDER-C/scratch/b403/probe_default_stackup.py): the
        board's thickness less 0.035 mm a copper layer and 0.01 mm a solder mask the board has, shared by the
        dielectrics; a via counts from the middle of the copper to the middle of the copper."""
        def height(first, second, **board):
            return tune.via_height(Board.load(bare_file(**board)), first, second)
        self.assertAlmostEqual(height("F.Cu", "B.Cu"), 1.545, places=6)                                 # 1.6 - 0.07 - 0.02 + 0.035
        self.assertAlmostEqual(height("F.Cu", "B.Cu", masks=("F.Mask",)), 1.555, places=6)
        self.assertAlmostEqual(height("F.Cu", "B.Cu", masks=()), 1.565, places=6)
        self.assertAlmostEqual(height("F.Cu", "B.Cu", thickness=1.0), 0.945, places=6)
        self.assertAlmostEqual(height("F.Cu", "In1.Cu", copper=FOUR), 0.515, places=6)                  # (1.6 - 0.14 - 0.02) / 3 + 0.035
        self.assertAlmostEqual(height("F.Cu", "In2.Cu", copper=FOUR), 1.03, places=6)
        self.assertAlmostEqual(height("In1.Cu", "In2.Cu", copper=FOUR), 0.515, places=6)
        self.assertAlmostEqual(height("F.Cu", "B.Cu", copper=FOUR), 1.545, places=6)
        self.assertAlmostEqual(height("F.Cu", "In1.Cu", copper=FOUR, masks=()), 0.521667, places=5)
        self.assertAlmostEqual(height("F.Cu", "In1.Cu", copper=SIX, thickness=2.0), 0.389, places=6)
        self.assertAlmostEqual(height("F.Cu", "In4.Cu", copper=SIX, thickness=2.0), 1.556, places=6)
        self.assertAlmostEqual(height("F.Cu", "B.Cu", copper=SIX, thickness=2.0), 1.945, places=6)
        board = Board.load(bare_file(vias=VIAS[:1]))                                                   # ... and a net's length with it
        self.assertAlmostEqual(tune.length(board, "TFB")["total_mm"], 5.0 + 1.545, places=6)

    def test_the_pad_to_die_sum_is_a_32_bit_number_of_nanometres(self):
        """KiCad 9.0.6 adds the pad-to-die lengths of a net in a signed 32-bit number of nanometres (MEASURED, B-403:
        scratch/b403/probe_pad_to_die.py, probe_total_wrap.py): two pads of -1518.485687 mm are +1257.995922 mm, two of
        1200 mm are -1894.967296 mm. One pad's own figure is taken as the file has it, a negative one too; the tracks
        and the vias are added to the sum in a wider number."""
        board = Board.load(die_file())
        for net, (_dies, total) in DIES.items():
            with self.subTest(net=net):
                found = tune.length(board, net)
                self.assertAlmostEqual(found["pad_to_die_mm"], total, places=6)
                self.assertAlmostEqual(found["total_mm"], 5.0 + total, places=6)
        self.assertEqual(tune.lengths(board, ["D3"])["D3"], tune.length(board, "D3"))

    def test_the_length_of_a_run_of_points(self):
        """`length_of_points`: what a meander's geometry (C-610) and its bookkeeping (B-402) both count - every straight
        piece in full, as `length` counts the segments laid on them."""
        self.assertEqual(tune.length_of_points([(0.0, 0.0), (3.0, 0.0), (3.0, 4.0)]), 7.0)
        self.assertEqual(tune.length_of_points([(1.0, 1.0), (4.0, 5.0)]), 5.0)
        self.assertEqual(tune.length_of_points([(1.0, 1.0)]), 0.0)
        self.assertEqual(tune.length_of_points([]), 0.0)
        straight = [(10.0, 10.0), (17.3, 12.9)]
        broken = [(10.0, 10.0), (11.46, 10.58), (14.38, 11.74), (17.3, 12.9)]                # the same line in three pieces
        self.assertAlmostEqual(tune.length_of_points(broken), tune.length_of_points(straight), places=9)
        bump = [(12.0, 12.0), (13.0, 12.0), (13.5, 12.5), (13.5, 13.5), (14.0, 14.0), (15.0, 14.0), (15.5, 13.5), (15.5, 12.5),
                (16.0, 12.0), (18.0, 12.0)]                                                   # a bump with 45-degree corners
        board = board_of(name="points")
        for start, end in zip(bump, bump[1:]):
            board.add_track("A", "F.Cu", start, end, 0.2)
        self.assertAlmostEqual(tune.length_of_points(bump), tune.length(board, "A")["total_mm"], places=6)
        self.assertAlmostEqual(tune.length_of_points(bump), 6.0 + 4 * math.sqrt(0.5), places=9)      # five straight pieces, four corners
        self.assertEqual(tune.length_of_points([[0, 0], [0, 2.5]]), 2.5)                      # lists as well as tuples
        # the points are taken as KiCad stores them - whole nanometres - BEFORE the length is counted (INTERFACES B.7)
        self.assertEqual(tune.length_of_points([(0.0, 0.0), (1.0000004, 0.0), (1.0000004, 2.0000004)]), 3.0)

    def test_a_straight_track_in_pieces_is_as_long_and_its_vias_count_as_before(self):
        """INTERFACES B.7 (3): a stretch replaced by a polyline with the same ends - what a meander does - changes
        nothing but the copper between them: the vias at its ends hang on what is connected on F.Cu and B.Cu, not on
        the number of segments."""
        def laid(points):
            board = board_of(name="pieces")
            board.add_via("A", (12.0, 12.0), 0.6, 0.3)
            board.add_via("A", (18.0, 12.0), 0.6, 0.3)
            board.add_track("A", "B.Cu", (12.0, 12.0), (12.0, 15.0), 0.2)
            board.add_track("A", "B.Cu", (18.0, 12.0), (18.0, 15.0), 0.2)
            for start, end in zip(points, points[1:]):
                board.add_track("A", "F.Cu", start, end, 0.2)
            return tune.length(board, "A")
        straight = laid([(12.0, 12.0), (18.0, 12.0)])
        self.assertAlmostEqual(straight["total_mm"], 6.0 + 6.0 + 2 * F_TO_B, places=6)
        self.assertEqual(laid([(12.0, 12.0), (13.5, 12.0), (16.25, 12.0), (18.0, 12.0)]), straight)
        bump = [(12.0, 12.0), (13.0, 12.0), (13.5, 12.5), (13.5, 13.5), (14.0, 14.0), (15.0, 14.0), (15.5, 13.5), (15.5, 12.5),
                (16.0, 12.0), (18.0, 12.0)]
        bumped = laid(bump)
        self.assertAlmostEqual(bumped["total_mm"] - straight["total_mm"], tune.length_of_points(bump) - 6.0, places=6)
        self.assertEqual((bumped["vias"], bumped["vias_mm"], bumped["via_rows"]),
                         (straight["vias"], straight["vias_mm"], straight["via_rows"]))

    def test_the_rules_that_make_kicad_say_a_length(self):
        text = judge.probe_rules(["/A", "/B"])
        # a MIN no net reaches beside the MAX no net keeps: KiCad prints the length of EVERY net, a negative one too
        self.assertEqual(text, '(rule "pcbx length probe 1" (condition "A.NetName == \'/A\' || A.NetName == \'/B\'") '
                               '(constraint length (min 2000mm) (max 0.001mm)))\n')
        # a quote cannot stand in a condition: `?` stands for it - KiCad's `==` takes `*` and `?` as wildcards, and
        # every net it then names comes back under its own name
        self.assertIn("A.NetName == 'Net-(U501-QH?)'", judge.probe_rules(["Net-(U501-QH')"]))
        self.assertIn("A.NetName == '/graphic/PROG*'", judge.probe_rules(["/graphic/PROG*"]))
        negative = {"violations": [
            {"type": "length_out_of_range", "description": "Track length out of range (rule 'pcbx length probe 1' min length 2000.0000 mm; "
                                                           "actual -1283.2450 mm)", "items": [{"description": "Pad 1 [!MIX_BYPASS] of U1 on F.Cu"}]}]}
        self.assertEqual(judge.read_lengths(negative), {"!MIX_BYPASS": -1283.245})
        report = {"violations": [
            {"type": "length_out_of_range", "description": "Track length out of range (rule 'pcbx length probe 1' max length 0.0010 mm; "
                                                           "actual 26.6478 mm)", "items": [{"description": "Pad 1 [/M1] of TP654 on F.Cu"}]},
            {"type": "length_out_of_range", "description": "Track length out of range (rule 'the designer's own' max length 5.0000 mm; "
                                                           "actual 7.0000 mm)", "items": [{"description": "Pad 1 [/X] of U1 on F.Cu"}]},
            {"type": "clearance", "description": "Clearance violation", "items": []}]}
        self.assertEqual(judge.read_lengths(report), {"/M1": 26.6478})


def said_by(*words) -> tuple:
    """`pcbx tune <words>` in this process -> (exit code, its ONE document)."""
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = tune_cli.main([str(word) for word in words])
    return code, json.loads(out.getvalue())


class TheCommand(unittest.TestCase):
    def test_length_says_every_nets_account_and_its_one_number(self):
        path = bare_file(vias=VIAS[:2], copper=FOUR, name="command")
        code, document = said_by("length", path)
        self.assertEqual((code, document["ok"], document["command"], document["errors"]), (0, True, "tune length", []))
        result = document["result"]
        self.assertEqual((result["nets"], sorted(result["lengths"]), result["use_height"]), (2, ["TF1", "TFB"], True))
        self.assertEqual(result["total_mm"], {"TFB": 6.545, "TF1": 5.0})
        self.assertEqual(result["lengths"]["TFB"], tune.length(Board.load(path), "TFB"))
        code, document = said_by("length", path, "--nets", "TFB")
        self.assertEqual((code, document["result"]["total_mm"]), (0, {"TFB": 6.545}))
        self.assertNotIn("kicad", document["result"])                                    # KiCad is asked only with --kicad


@unittest.skipIf(QUICK, "PCBX_QUICK=1: KiCad's own lengths are not asked for")
class AgainstKicad(unittest.TestCase):
    """pcbx's length against the length KiCad's DRC prints, net by net, on boards as their designers routed them."""

    def compare(self, name: str, most: int = 120):
        entries = json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))
        entries += json.loads((ROOT / "bench" / "boards_v2.json").read_text(encoding="utf-8"))["boards"]
        entry = next(e for e in entries if e["name"] == name)
        project = Project.open(ROOT / entry["pcb"])
        board = project.board()
        with_tracks = sorted({track.net for track in board.tracks if track.net})
        with_vias = {via.net for via in board.vias}
        nets = [net for net in with_tracks if net in with_vias][:most // 2]
        nets += [net for net in with_tracks if net not in nets][:most - len(nets)]
        said = judge.kicad_lengths(project, nets, TMP / name)
        own = tune.lengths(board, sorted(said), use_height=tune.height_counts(project))
        self.assertGreaterEqual(len(said), min(len(nets), 20), (name, len(nets), len(said)))
        wrong = {net: (own[net]["total_mm"], said[net]) for net in sorted(said) if abs(own[net]["total_mm"] - said[net]) > 0.001}
        self.assertEqual(wrong, {}, name)
        return said, own

    def test_on_the_owners_h743_with_its_stack_up(self):
        said, own = self.compare("h743_fc")
        counted = [net for net in said if own[net]["vias"]]
        silent = [net for net in said if own[net]["via_rows"] and not own[net]["vias"]]
        self.assertTrue(counted and silent, (len(counted), len(silent)))        # both kinds of via are on this board

    def test_on_a_two_layer_board(self):
        self.compare("pic_programmer")

    def test_on_a_board_without_a_stack_up(self):
        """public_devobordo has no stack-up in its file: KiCad counts 1.545 mm for a via through its 1.6 mm (the two
        solder masks taken off), pcbx counted 1.565 - 14 nets differed by 0.02 mm a via (B-403)."""
        said, own = self.compare("public_devobordo")
        self.assertTrue([net for net in said if own[net]["vias"]])

    def test_on_a_board_whose_dielectrics_have_sub_layers(self):
        """tinytapeout_rp2040: two sheets of 0.06813 mm under each outer layer - KiCad counts 1.5075 mm for a via from
        F.Cu to B.Cu, pcbx counted 1.37126 (CHECKER-2's finding on B-403: 68 of 104 nets over 0.01 mm)."""
        said, own = self.compare("tinytapeout_rp2040")
        counted = [net for net in said if own[net]["vias"]]
        self.assertGreater(len(counted), 20, len(counted))
        board = Project.open(ROOT / "boards" / "tinytapeout_rp2040" / "tinytapeout-demo.kicad_pcb").board()
        self.assertAlmostEqual(tune.via_height(board, "F.Cu", "B.Cu"), 1.50752, places=6)
        self.assertAlmostEqual(tune.via_height(board, "F.Cu", "In1.Cu"), 0.17126, places=6)

    def small(self, path: Path, nets, name: str):
        """A board made here: KiCad's own length of every net named, pcbx's beside it -> (KiCad's, pcbx's)."""
        project = Project.open(path)
        silent: list = []
        said = judge.kicad_lengths(project, list(nets), TMP / name, silent=silent)
        own = tune.lengths(Board.load(path), list(nets), use_height=tune.height_counts(project))
        self.assertEqual((sorted(said), silent), (sorted(nets), []), name)                 # KiCad answers for EVERY net
        wrong = {net: (own[net]["total_mm"], said[net]) for net in nets if abs(own[net]["total_mm"] - said[net]) > 0.001}
        self.assertEqual(wrong, {}, name)
        return said, own

    def test_through_blind_buried_and_micro_vias_with_and_without_a_stack_up(self):
        nets = [row[0] for row in VIAS]
        for name, board in (("vias_stackup", {"copper": FOUR, "stackup": True}), ("vias_default", {"copper": FOUR}),
                            ("vias_no_masks", {"copper": FOUR, "masks": ()}), ("vias_sheets", {"copper": FOUR, "stackup": SHEETS})):
            with self.subTest(board=name):
                said, own = self.small(bare_file(vias=VIAS, name=name, **board), nets, name)
                counted = sorted(net for net in nets if own[net]["vias"])
                self.assertEqual(counted, ["B12", "BF1", "BF2", "MF1", "TFB"])           # the others: KiCad 9.0.6 counts 0 (its loop)
                self.assertTrue(all(said[net] == 5.0 for net in nets if net not in counted), said)
        six = (("TFB", "through", "F.Cu", "B.Cu"), ("BF1", "blind", "F.Cu", "In1.Cu"), ("B23", "blind", "In2.Cu", "In3.Cu"),
               ("B4B", "blind", "In4.Cu", "B.Cu"), ("BF4", "blind", "F.Cu", "In4.Cu"))
        said, _own = self.small(bare_file(copper=SIX, thickness=2.0, vias=six, name="vias_six"), [row[0] for row in six], "vias_six")
        self.assertEqual(said, {"TFB": 6.945, "BF1": 5.389, "B23": 5.389, "B4B": 5.0, "BF4": 6.556})
        said, _own = self.small(bare_file(vias=VIAS[:1], masks=("F.Mask",), name="one_mask"), ["TFB"], "one_mask")
        self.assertEqual(said, {"TFB": 6.555})

    def test_the_command_asks_kicad_and_says_how_many_answered(self):
        path = die_file("command_kicad")
        code, document = said_by("length", path, "--kicad", "--out", TMP / "command_kicad_out")
        result = document["result"]
        self.assertEqual((code, document["errors"], document["warnings"]), (0, [], []))
        self.assertEqual((result["asked"], result["answered"], result["not_answered"], result["differs"]), (len(DIES), len(DIES), [], []))
        self.assertEqual(sorted(result["kicad"]), sorted(DIES))
        self.assertAlmostEqual(result["kicad"]["D4"], result["total_mm"]["D4"], places=3)   # a negative length, said by both

    def test_pad_to_die_sums_as_kicad_adds_them(self):
        said, own = self.small(die_file("dies_kicad"), list(DIES), "dies_kicad")
        self.assertLess(said["D4"], 0.0)                                                    # a NEGATIVE length is answered too
        self.assertAlmostEqual(said["D3"], 5.0 + 1257.9959, places=3)

    def test_a_net_whose_name_cannot_be_quoted_and_a_project_that_does_not_check_lengths(self):
        """`Net-(U501-QH')` (buspirate5) and `/graphic/PROG*` (video) got no answer; a project whose
        `rule_severities` say "ignore" for the length check got none for any net (B-403)."""
        names = ["Net-(U501-QH')", "/graphic/PROG*", "/graphic/PROG1", "PLAIN"]
        tracks = [(net, "F.Cu", 12.0, 10.0 + 3.0 * row, 12.0 + row, 10.0 + 3.0 * row) for row, net in enumerate(names, start=1)]
        path = bare_file(tracks=tracks, name="names")
        settings = {"board": {"design_settings": {"rule_severities": {"length_out_of_range": "ignore"}}},
                    "meta": {"filename": "length.kicad_pro", "version": 3}}
        path.with_suffix(".kicad_pro").write_text(json.dumps(settings, indent=2), encoding="utf-8")
        said, _own = self.small(path, names, "names")
        self.assertEqual(said, {"Net-(U501-QH')": 1.0, "/graphic/PROG*": 2.0, "/graphic/PROG1": 3.0, "PLAIN": 4.0})
        self.assertEqual(json.loads(path.with_suffix(".kicad_pro").read_text(encoding="utf-8")), settings)      # the project is as it was


if __name__ == "__main__":
    unittest.main()
