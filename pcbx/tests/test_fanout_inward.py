"""
B-302 (F3-2) - the inward fan-out: pin, stub under the body, via (pcbx.fanout.inward; knowledge/research/fanout.md
section 3; switch V2-FANOUT-INWARD).

  * the supply and ground pins of an IC get a stub from the pad's centre straight inward and a via under the body,
    at the first site of the pin's ladder; with scope "all" every pin does; on a fine pitch neighbours take turns
    in two rows, chosen so that the stubs are as short as they can be;
  * every site is tested exactly by v1's own check: where foreign copper stands on the first site the pin takes
    the next one behind it; where every site of its axis is taken the pin is `unserved` with the test that failed,
    with what stands there and where;
  * a supply pin takes only a site that F2's reach allows; a ground pin only a site in a zone of its net where the
    board has one on another layer; no site in a reserved polygon;
  * a package that takes no inward fan-out returns every pin `unserved` with the reason of the decision; a pad that
    has a track already is `kept`;
  * `apply=False` leaves the board as it was and returns the same result; the same input gives the same copper;
    with the switch off the call refuses; what is not well formed is said.

No KiCad is needed: a two-layer board of 20 x 20 mm with KiCad's default rules (track 0.2 mm, clearance 0.2 mm,
via 0.6 / 0.3 mm, hole to hole 0.25 mm, edge clearance 0.5 mm), the part U1 in its middle.
"""
import math
import os
import shutil
import unittest
import unittest.mock
import uuid
from pathlib import Path

from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

from pcbx import fanout
from pcbx.board import Board, BoardError
from pcbx.designrules import Rules
from pcbx.fanout import inward
from pcbx.fanout.inward import FanoutError, SwitchOff, fan_out, fan_out_board
from pcbx.project import Project
from pcbx.route.exact import Exact

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_fanout_{uuid.uuid4().hex[:8]}"
SWITCH = "V2-FANOUT-INWARD"
CLASSES = {"supply_nets": ["VCC"], "ground_nets": ["GND"]}
_env_before = None

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
"""


HEAD_4 = HEAD.replace('\t\t(2 "B.Cu" signal)\n', '\t\t(4 "In1.Cu" signal)\n\t\t(6 "In2.Cu" signal)\n\t\t(2 "B.Cu" signal)\n')
QUICK = os.environ.get("PCBX_QUICK") == "1"


def setUpModule():
    global _env_before
    _env_before = os.environ.get("PCBX_TRY")
    os.environ["PCBX_TRY"] = SWITCH


def tearDownModule():
    if _env_before is None:
        os.environ.pop("PCBX_TRY", None)
    else:
        os.environ["PCBX_TRY"] = _env_before
    shutil.rmtree(TMP, ignore_errors=True)


def two_rows(per_side, pitch, centre, length, width):
    """(number, x, y, w, h) of a SOIC-like part in KiCad's order: down the left, then up the right."""
    first = -(per_side - 1) * pitch / 2.0
    left = [(number + 1, -centre, first + number * pitch, length, width) for number in range(per_side)]
    right = [(per_side + number + 1, centre, -first - number * pitch, length, width) for number in range(per_side)]
    return left + right


SOIC_8 = two_rows(4, 1.27, 2.475, 1.95, 0.6)                    # free room 3.0 mm; inner pad ends at x = 18.5 and 21.5
FINE_8 = two_rows(4, 0.65, 2.8625, 1.475, 0.4)                  # a TSSOP's pitch; inner pad ends at x = 17.875 and 22.125
SOT_6 = two_rows(3, 0.95, 1.1375, 1.325, 0.6)                   # free room 0.95 mm: no via fits
NETS = {4: "GND", 8: "VCC"}                                     # of the SOIC; the other pins carry S1 .. S8


def part_board(pads=SOIC_8, nets=None, name: str = "part", turned: float = 0.0, head: str = HEAD, no_pad=()) -> Board:
    """U1 at (20, 20) with these pads on F.Cu; every net of U1 has one more pad P<n> in a row at y = 12 (so that it
    is a net with two pads) - but the nets of `no_pad`. `nets`: {pad number: net} (default: 4 GND, 8 VCC, the others
    S<number>). `head`: the board's layers (HEAD: two; HEAD_4: four)."""
    nets = dict(NETS if nets is None else nets)
    of_pad = {number: nets.get(number, f"S{number}") for number, *_rest in pads}
    names = sorted(set(of_pad.values()))
    code = {net: number + 1 for number, net in enumerate(names + ["WALL"])}
    text = head + "".join(f'\t(net {number} "{net}")\n' for net, number in code.items())
    text += f"""	(footprint "T:U" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000aa") (at 20 20{f' {turned:g}' if turned else ''})
		(property "Reference" "U1" (at 0 -4 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001aa") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "U" (at 0 4 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002aa") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
"""
    for number, x, y, w, h in pads:
        net = of_pad[number]
        angle = f" {turned:g}" if turned else ""
        text += (f'\t\t(pad "{number}" smd rect (at {x:g} {y:g}{angle}) (size {w:g} {h:g}) (layers "F.Cu") (net {code[net]} "{net}") '
                 f'(uuid "00000000-0000-4000-8000-00000003{number:04d}"))\n')
    text += "\t)\n"
    for number, net in enumerate(names):
        if net in no_pad:
            continue
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000004{tail}") (at {12 + 1.5 * number:g} 12)
		(property "Reference" "P{number + 1}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000005{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000006{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {code[net]} "{net}") (uuid "00000000-0000-4000-8000-0000000007{tail}"))
	)
"""
    text += """	(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "part.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def with_holes(board: Board, number: int, net: str, places) -> Board:
    """The same board with through-hole pads of U1's pad `number` at `places` (the footprint's frame): thermal vias
    drawn as pads of the footprint, as KiCad's `..._ThermalVias` footprints have them."""
    path = Path(board.path)
    text = path.read_text(encoding="utf-8")
    code = next(line.split()[1] for line in text.splitlines() if line.strip().startswith("(net ") and line.strip().endswith(f'"{net}")'))
    holes = "".join(f'\t\t(pad "{number}" thru_hole circle (at {x:g} {y:g}) (size 0.5 0.5) (drill 0.2) (layers "*.Cu") '
                    f'(net {code} "{net}") (uuid "00000000-0000-4000-8000-00000008{index:04d}"))\n'
                    for index, (x, y) in enumerate(places))
    marker = f'(uuid "00000000-0000-4000-8000-00000003{number:04d}"))\n'
    assert text.count(marker) == 1, marker
    path.write_text(text.replace(marker, marker + holes), encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def with_part_below(board: Board, ref: str, net: str, at, size=(0.6, 0.6)) -> Board:
    """The same board with one more part on the BOTTOM side: `ref`, one SMD pad of `net` at `at` on B.Cu (a decoupling
    capacitor under the IC)."""
    path = Path(board.path)
    drawn = path.read_text(encoding="utf-8")
    code = next(line.split()[1] for line in drawn.splitlines() if line.strip().startswith("(net ") and line.strip().endswith(f'"{net}")'))
    part = (f'\t(footprint "T:C" (layer "B.Cu") (uuid "00000000-0000-4000-8000-0000000009aa") (at {at[0]:g} {at[1]:g})\n'
            f'\t\t(property "Reference" "{ref}" (at 0 -1 0) (layer "B.Fab") (uuid "00000000-0000-4000-8000-0000000009ab") '
            f'(effects (font (size 1 1) (thickness 0.15))))\n'
            f'\t\t(property "Value" "C" (at 0 1 0) (layer "B.Fab") (uuid "00000000-0000-4000-8000-0000000009ac") '
            f'(effects (font (size 1 1) (thickness 0.15))))\n'
            f'\t\t(attr smd)\n'
            f'\t\t(pad "1" smd rect (at 0 0) (size {size[0]:g} {size[1]:g}) (layers "B.Cu") (net {code} "{net}") '
            f'(uuid "00000000-0000-4000-8000-0000000009ad"))\n'
            f'\t)\n')
    outline = "\t(gr_rect (start 10 10)"
    assert drawn.count(outline) == 1, outline
    path.write_text(drawn.replace(outline, part + outline), encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def fan(board, **what):
    """fan_out of U1: KiCad's default rules, no rules.json, the classification that names VCC and GND."""
    what.setdefault("classes", CLASSES)
    return fan_out(board, "U1", {"nets": {}}, Rules(board, None, None), **what)


def by_pad(rows):
    return {row["pad"]: row for row in rows}


class OnePart(unittest.TestCase):
    def assert_clean(self, board, in_pad: bool = False):
        """Everything the fan-out laid passes v1's exact check against the rest of the board: each new piece is taken
        off the board, checked as a candidate against what stays, and put back in thought (the board is not kept)."""
        new = [("via", via) for via in board.vias] + [("track", track) for track in board.tracks if track.net != "WALL"]
        candidates = []
        for kind, item in new:
            if kind == "via":
                candidates.append({"kind": "via", "net": item.net, "at": (item.x, item.y), "size": item.size, "drill": item.drill})
            else:
                candidates.append({"kind": "track", "net": item.net, "layer": item.layer, "start": tuple(item.start),
                                   "end": tuple(item.end), "width": item.width})
            board.remove(item)
        problems = Exact(board, Rules(board, None, None)).check(candidates)
        if in_pad:                                                    # (the exact check names every via in a pad: the caller decides)
            problems = [problem for problem in problems if problem["type"] != "via_in_pad"]
        self.assertEqual([(problem["type"], problem["other"]) for problem in problems], [])

    def test_the_supply_and_ground_pins_get_a_stub_and_a_via_under_the_body(self):
        board = part_board()
        result = fan(board)
        self.assertEqual((result["ref"], result["verdict"], result["scope"], result["pins"]), ("U1", "inward", "supply", 2))
        self.assertEqual((result["unserved"], result["kept"], result["short"]), ([], [], []))
        vias, stubs = by_pad(result["vias"]), by_pad(result["stubs"])
        self.assertEqual(sorted(vias), ["U1.4", "U1.8"])
        # the first site: half the via and the pad-to-via web (0.3 + 0.1 mm) behind the pad's inner end, on the pin's own axis
        self.assertEqual((vias["U1.4"]["at"], vias["U1.8"]["at"]), ([18.9, 21.905], [21.1, 18.095]))
        self.assertEqual((vias["U1.4"]["net"], vias["U1.4"]["needs"], vias["U1.8"]["net"], vias["U1.8"]["needs"]),
                         ("GND", "gnd_plane", "VCC", "region"))
        for row in result["vias"]:
            self.assertEqual((row["diameter_mm"], row["drill_mm"], row["rung"], row["in_pad"], row["amps"]), (0.6, 0.3, 0, False, None))
        self.assertEqual(stubs["U1.4"]["points"], [[17.525, 21.905], [18.9, 21.905]])       # from the pad's centre to the via
        self.assertEqual(stubs["U1.8"]["points"], [[22.475, 18.095], [21.1, 18.095]])
        for row in result["stubs"]:
            self.assertEqual(row["layer"], "F.Cu")
            self.assertTrue(0.0 < row["width_mm"] <= 0.6, row)                                  # no wider than the pad
        self.assertEqual((len(board.vias), len(board.tracks)), (2, 2))
        self.assertEqual(sorted(via.uuid for via in board.vias), sorted(row["uuid"] for row in result["vias"]))
        self.assertEqual(sorted(track.uuid for track in board.tracks), sorted(row["uuid"] for row in result["stubs"]))
        free_room = box(18.5, 17.795, 21.5, 22.205).buffer(1e-6)    # between the inner pad ends: under the body
        for via in board.vias:
            self.assertTrue(free_room.contains(Point(via.x, via.y).buffer(via.size / 2.0)), (via.x, via.y))
        # the sites nobody took are offered: the six other pins' own first sites
        self.assertEqual(sorted(site["pad"] for site in result["sites_free"]), ["U1.1", "U1.2", "U1.3", "U1.5", "U1.6", "U1.7"])
        self.assertEqual(by_pad(result["sites_free"])["U1.1"], {"at": [18.9, 18.095], "side": "left", "pad": "U1.1", "net": "S1"})
        self.assert_clean(board)

    def test_with_scope_all_every_pin_is_fanned_out(self):
        board = part_board()
        result = fan(board, scope="all")
        self.assertEqual((result["pins"], len(result["vias"]), len(result["stubs"]), result["unserved"]), (8, 8, 8, []))
        self.assertEqual({row["rung"] for row in result["vias"]}, {0})          # 1.27 mm pitch: one row
        self.assertEqual(sorted(row["at"][0] for row in result["vias"]), [18.9] * 4 + [21.1] * 4)
        self.assertEqual({row["needs"] for row in result["vias"]}, {"gnd_plane", "region", "layer_change"})
        self.assertEqual(result["sites_free"], [])
        self.assert_clean(board)
        only = fan(part_board(), nets=["S2", "S6"])                   # ... and `nets` names exactly whose pins
        self.assertEqual((only["scope"], sorted(row["pad"] for row in only["vias"])), ("nets", ["U1.2", "U1.6"]))

    def test_on_a_fine_pitch_neighbours_take_turns_in_two_rows(self):
        """0.65 mm pitch, a via of 0.6 mm with 0.2 mm clearance: two vias side by side need 0.8 mm. The second row
        lies sqrt(0.8^2 - 0.65^2) = 0.467 mm behind the first."""
        board = part_board(FINE_8, name="fine")
        result = fan(board, scope="all")
        self.assertEqual((result["verdict"], result["row"]["rows"], len(result["vias"]), result["unserved"]), ("inward", 2, 8, []))
        vias = by_pad(result["vias"])
        for side in ((1, 2, 3, 4), (5, 6, 7, 8)):
            rungs = [vias[f"U1.{number}"]["rung"] for number in side]
            self.assertTrue(set(rungs) == {0, 1} and all(a != b for a, b in zip(rungs, rungs[1:])), rungs)
        depth = {0: 0.4, 1: 0.867}                                    # behind the inner pad ends at x = 17.875 and 22.125
        for number in range(1, 9):
            row = vias[f"U1.{number}"]
            wanted = 17.875 + depth[row["rung"]] if number <= 4 else 22.125 - depth[row["rung"]]
            self.assertAlmostEqual(row["at"][0], wanted, places=4, msg=number)
        places = [row["at"] for row in result["vias"]]
        for index, first in enumerate(places):
            for second in places[index + 1:]:
                self.assertGreaterEqual(math.hypot(first[0] - second[0], first[1] - second[1]), 0.8 - 1e-6)
        self.assert_clean(board)

    def test_foreign_copper_on_the_first_site_sends_the_pin_to_the_next_one(self):
        """A track of another net on B.Cu crosses the first site of pin 4: a through via cannot stand there. The stub
        on F.Cu may pass over it, so the pin takes the first site behind it that keeps the via's clearance."""
        board = part_board(name="behind")
        board.add_track("WALL", "B.Cu", (18.9, 21.6), (18.9, 22.2), 0.2)
        result = fan(board)
        via = by_pad(result["vias"])["U1.4"]
        self.assertEqual((via["rung"], via["at"]), (2, [19.7, 21.905]))        # rungs 0.4 mm apart: 18.9 (on it), 19.3 (0.3 mm off), 19.7
        self.assertEqual(result["unserved"], [])
        self.assertEqual(by_pad(result["vias"])["U1.8"]["rung"], 0)
        self.assert_clean(board)

    def test_a_pin_whose_axis_is_closed_is_unserved_with_what_stands_there(self):
        """The same wall on F.Cu: the via cannot stand on it and no stub can cross it."""
        board = part_board(name="closed")
        board.add_track("WALL", "F.Cu", (18.9, 21.6), (18.9, 22.2), 0.2)
        result = fan(board)
        self.assertEqual(sorted(by_pad(result["vias"])), ["U1.8"])
        self.assertEqual(len(result["unserved"]), 1)
        row = result["unserved"][0]
        self.assertEqual((row["pad"], row["net"], row["first_failed"]["test"]), ("U1.4", "GND", "foreign_copper"))
        self.assertIn("WALL", row["first_failed"]["by"])
        self.assertIn("foreign_copper", row["reason"])
        self.assertLess(math.hypot(row["first_failed"]["at"][0] - 18.9, row["first_failed"]["at"][1] - 21.905), 0.6)
        self.assertEqual([track.net for track in board.tracks if track.net == "GND"], [])      # nothing laid for it

    def test_a_supply_pin_asks_for_the_reach_of_its_region(self):
        asked = []

        def reach(net, x, y):
            asked.append((net, x, y))
            return x < 20.7                                           # the region of VCC cannot come to the first site (x = 21.1)

        board = part_board(name="reach")
        result = fan(board, reach=reach)
        vias = by_pad(result["vias"])
        self.assertEqual((vias["U1.8"]["rung"], vias["U1.8"]["at"]), (2, [20.3, 18.095]))       # 21.1 and 20.7 refused
        self.assertEqual({net for net, _x, _y in asked}, {"VCC"})     # ground is not a rail of F2
        self.assertEqual(vias["U1.4"]["rung"], 0)
        board = part_board(name="reach")
        result = fan(board, reach=lambda net, x, y: False)
        row = by_pad(result["unserved"])["U1.8"]
        self.assertEqual((row["first_failed"]["test"], row["first_failed"]["at"]), ("region_reach", [21.1, 18.095]))
        self.assertEqual(sorted(by_pad(result["vias"])), ["U1.4"])

    def test_a_ground_pin_takes_a_site_over_its_plane(self):
        """The board has a ground zone on B.Cu that ends at x = 19.2: the first site of pin 4 (x = 18.9) is not over
        it, the next one (19.3) is."""
        board = part_board(name="plane")
        board.add_zone("GND", ["B.Cu"], [(19.2, 11.0), (29.0, 11.0), (29.0, 29.0), (19.2, 29.0)], name="ground")
        result = fan(board)
        via = by_pad(result["vias"])["U1.4"]
        self.assertEqual((via["rung"], via["at"], via["needs"]), (1, [19.3, 21.905], "gnd_plane"))
        board = part_board(name="plane")                             # a zone on the part's own layer is no plane to reach
        board.add_zone("GND", ["F.Cu"], [(25.0, 11.0), (29.0, 11.0), (29.0, 29.0), (25.0, 29.0)], name="pour")
        self.assertEqual(by_pad(fan(board)["vias"])["U1.4"]["rung"], 0)

    def test_no_via_stands_in_a_reserved_polygon(self):
        board = part_board(name="reserved")
        result = fan(board, reserved=[[[18.6, 21.5], [19.1, 21.5], [19.1, 22.3], [18.6, 22.3]]])
        via = by_pad(result["vias"])["U1.4"]
        self.assertEqual((via["rung"], via["at"]), (2, [19.7, 21.905]))         # 19.3 still reaches into it with its land
        self.assertNotIn("U1.4", [site["pad"] for site in result["sites_free"]])
        with self.assertRaises(FanoutError):
            fan(part_board(name="reserved"), reserved=[[[1.0]]])

    def test_a_package_without_room_returns_its_pins_unserved_with_the_reason(self):
        """A SOT-23-6: no via fits under it. Its signal pins are not tried at all (the table's word stands: `outward`);
        its supply and ground pins are tried one by one since B-308 - class PinByPin - and find no site either."""
        board = part_board(SOT_6, nets={2: "GND", 5: "VCC"}, name="sot")
        result = fan(board, scope="all")
        self.assertEqual((result["verdict"], result["pins"], result["vias"], result["stubs"]), ("outward", 6, [], []))
        self.assertIn("does not fit inward", result["row"]["reason"])
        rows = by_pad(result["unserved"])
        self.assertEqual(sorted(rows), [f"U1.{number}" for number in range(1, 7)])
        for name, row in rows.items():
            if name in ("U1.2", "U1.5"):                              # the ground and the supply pin: tried alone, no site
                self.assertEqual((row["first_failed"]["test"], row["first_failed"]["by"]), ("no_room", "no site on the pin's axis"))
            else:
                self.assertEqual((row["first_failed"]["test"], row["first_failed"]["by"]), ("no_room", "outward"))
                self.assertIn("does not fit inward", row["reason"])
        self.assertEqual((len(board.vias), len(board.tracks)), (0, 0))

    def test_a_pad_that_has_a_track_already_is_kept(self):
        board = part_board(name="kept")
        board.add_track("GND", "F.Cu", (17.525, 21.905), (16.0, 21.905), 0.2)       # pin 4 leaves outward already
        result = fan(board)
        self.assertEqual([(row["pad"], row["net"]) for row in result["kept"]], [("U1.4", "GND")])
        self.assertEqual(sorted(by_pad(result["vias"])), ["U1.8"])
        self.assertEqual(result["unserved"], [])

    def test_a_part_that_is_turned_is_fanned_out_in_its_own_frame(self):
        """U1 turned by 90 degrees (KiCad turns counter-clockwise on the screen: the footprint's +x points up, to -y):
        the vias stand on the pins' axes, under the body, as far behind the pad ends as on the part that is not turned."""
        board = part_board(name="turned", turned=90.0)
        result = fan(board)
        self.assertEqual((result["verdict"], len(result["vias"]), result["unserved"]), ("inward", 2, []))
        part = board.fp("U1")
        for row in result["vias"]:
            pad = part.pad(row["pad"].split(".")[1])
            centre = pad.pos
            self.assertAlmostEqual(math.hypot(row["at"][0] - centre[0], row["at"][1] - centre[1]), 0.975 + 0.4, places=4)    # half the pad + the setback
            self.assertLess(math.hypot(row["at"][0] - 20.0, row["at"][1] - 20.0), math.hypot(centre[0] - 20.0, centre[1] - 20.0))
            stub = by_pad(result["stubs"])[row["pad"]]
            self.assertEqual(stub["points"], [[round(centre[0], 6), round(centre[1], 6)], row["at"]])
        self.assert_clean(board)


EP_PADS = two_rows(4, 0.8, 1.5, 0.8, 0.3) + [(9, 0.0, 0.0, 1.4, 2.8)]      # a DFN-8: inner pad ends at x = 18.9 and 21.1, the pad 1.4 x 2.8
EP_NETS = {1: "GND", 4: "GND", 8: "VCC", 9: "GND"}


class BehindAndBeside(unittest.TestCase):
    """Where a pin's first sites are all taken, it is offered the sites behind them (`fanout.reach_mm`) and beside its
    axis (`fanout.sidesteps` half pitches): a part on the other side takes the sites straight under a pad row."""

    def test_a_wall_under_the_pins_axis_sends_the_via_beside_it_on_a_stub_of_two_pieces(self):
        """A track of another net on B.Cu runs along the axis of pin 4, from the pad row to the middle of the body: no
        through via can stand on that axis. Half a pitch aside (0.635 mm) the via keeps its clearance; the stub goes
        straight inward on F.Cu - over the wall, which is on the other side - and then at 45 degrees."""
        board = part_board(name="beside")
        board.add_track("WALL", "B.Cu", (18.6, 21.905), (20.2, 21.905), 0.2)
        result = fan(board)
        self.assertEqual(result["unserved"], [])
        via = by_pad(result["vias"])["U1.4"]
        self.assertEqual((via["aside"], via["rung"], via["in_pad"]), (-1, 1, False))       # towards pin 3, on the second rung
        self.assertEqual(via["at"], [19.3, 21.27])
        pieces = [row for row in result["stubs"] if row["pad"] == "U1.4"]
        self.assertEqual(len(pieces), 2)
        self.assertEqual(pieces[0]["points"], [[17.525, 21.905], [18.665, 21.905]])        # from the pad's centre straight inward
        self.assertEqual(pieces[1]["points"], [[18.665, 21.905], [19.3, 21.27]])           # then at 45 degrees to the via
        bend = pieces[1]["points"]
        self.assertAlmostEqual(abs(bend[1][0] - bend[0][0]), abs(bend[1][1] - bend[0][1]), places=6)
        self.assertGreaterEqual(bend[0][0], 18.5)                                          # the bend lies behind the pads' ends
        self.assertEqual(by_pad(result["vias"])["U1.8"]["aside"], 0)                       # the other pin: straight, as ever
        self.assertEqual((len(board.vias), len(board.tracks)), (2, 4))                     # two vias, three pieces of stub, the wall
        OnePart.assert_clean(self, board)

    def test_no_site_is_offered_beyond_the_end_of_the_pad_rows(self):
        """Pin 4 is the last of its row. With its own axis and the row half a pitch towards pin 3 both closed by copper of
        another net on B.Cu, the site half a pitch the OTHER way would stand beyond the end of the pad rows - not under
        the body (the hull of the part's pads): it is never offered. The pin takes a site deeper under the body, or
        none and is said (found on esc_rev1's U5, 2026-12-07: three ground vias 0.34 mm beyond the last pads)."""
        board = part_board(name="end")
        board.add_track("WALL", "B.Cu", (18.6, 21.905), (20.2, 21.905), 0.2)               # under the pin's own axis
        board.add_track("WALL", "B.Cu", (18.6, 21.27), (20.2, 21.27), 0.2)                 # ... and half a pitch towards pin 3
        result = fan(board)
        hull = unary_union([pad.polygon() for pad in board.fp("U1").pads]).convex_hull.buffer(1e-6)
        for via in result["vias"]:
            self.assertTrue(hull.covers(Point(via["at"])), via)
        four = by_pad(result["vias"]).get("U1.4")
        if four is None:
            self.assertEqual([row["pad"] for row in result["unserved"]], ["U1.4"])
        else:
            self.assertLessEqual(four["at"][1], 22.205 + 1e-6)                             # not beyond the last pad's outer edge
        OnePart.assert_clean(self, board)

    def test_the_sites_beside_are_asked_only_where_the_pins_own_are_taken(self):
        board = part_board(name="straight")
        result = fan(board, scope="all")
        self.assertEqual({row["aside"] for row in result["vias"]}, {0})
        self.assertEqual(len(result["stubs"]), 8)                                          # one piece each

    def test_a_long_package_offers_sites_behind_the_first_three(self):
        """A body 8 mm wide between the pad rows: a pad of another part on the other side covers the first 1.6 mm behind
        pin 4's row - its three first sites - and the pin takes the first rung behind it."""
        wide = two_rows(4, 1.27, 5.0, 2.0, 0.6)                       # inner pad ends at x = 16 and 24
        board = part_board(wide, name="behind")
        board.add_track("WALL", "B.Cu", (16.4, 21.905), (17.6, 21.905), 1.6)       # a broad piece of copper: x 15.6 .. 18.4, y +- 0.8
        result = fan(board)
        self.assertEqual(result["unserved"], [])
        via = by_pad(result["vias"])["U1.4"]
        self.assertGreaterEqual(via["rung"], 3)                       # behind the registry's three
        self.assertLessEqual(via["at"][0], 16.0 + 0.4 + 2.0 + 1e-6)   # ... and no further than fanout.reach_mm behind the first row
        if via["aside"] == 0:
            self.assertGreaterEqual(via["at"][0], 18.4 + 0.2 + 0.3 - 1e-6)     # clear of the copper: its edge, the clearance, half the via
        OnePart.assert_clean(self, board)

    def test_a_pin_without_a_site_of_its_own_takes_the_via_of_its_neighbour_on_the_same_net(self):
        """Pins 3 and 4 are both ground. A broad piece of copper of another net on B.Cu lies under pin 4's axis and under
        the sites half a pitch to either side of it: pin 4 has no place for a via. Pin 3's via stands 1.27 mm away, on
        the same net: pin 4's stub runs to it."""
        board = part_board(nets={3: "GND", 4: "GND", 8: "VCC"}, name="shared")
        board.add_track("WALL", "B.Cu", (18.6, 21.905), (20.2, 21.905), 1.0)
        result = fan(board)
        self.assertEqual(result["unserved"], [])
        self.assertEqual(result["served"], ["U1.3", "U1.4", "U1.8"])
        vias = by_pad(result["vias"])
        self.assertEqual(sorted(vias), ["U1.3", "U1.8"])                                   # no via of pin 4's own
        self.assertEqual(result["shared"], [{"pad": "U1.4", "net": "GND", "at": [18.9, 20.635], "via": vias["U1.3"]["uuid"]}])
        own = [row for row in result["stubs"] if row["pad"] == "U1.4"]
        self.assertEqual(len(own), 1)
        self.assertEqual(own[0]["points"], [[17.525, 21.905], [18.9, 20.635]])             # from its pad to the neighbour's via
        self.assertEqual((len(board.vias), len([track for track in board.tracks if track.net == "GND"])), (2, 2))
        OnePart.assert_clean(self, board)

    def test_a_via_is_not_shared_where_the_two_currents_ask_for_two(self):
        class Asked:
            def vias_needed(self, net, amps):
                return 2 if amps > 1.0 else 1

        pin = {"frame": {}, "pad": None, "net": "VCC", "sized": 0.8}                       # two such pins: 1.6 A on one via
        self.assertIsNone(inward._share(Asked(), pin, 5.0, None))

    def test_two_sites_are_compatible_only_when_their_stubs_keep_their_clearance_too(self):
        def site(net, at, points, width=0.2):
            stubs = [{"kind": "track", "net": net, "layer": "F.Cu", "start": first, "end": second, "width": width}
                     for first, second in zip(points, points[1:])]
            return {"via": {"kind": "via", "net": net, "at": at, "size": 0.6, "drill": 0.3}, "stubs": stubs, "clearance": 0.2}

        straight = site("A", (2.0, 0.0), [(0.0, 0.0), (2.0, 0.0)])
        far = site("B", (2.0, 1.27), [(0.0, 1.27), (2.0, 1.27)])
        self.assertTrue(inward._compatible(straight, far, 0.25, 0.25))
        crossing = site("B", (3.0, -1.0), [(0.0, 1.27), (1.0, 1.27), (3.0, -1.0)])     # its second piece crosses the other's stub
        self.assertFalse(inward._compatible(straight, crossing, 0.25, 0.25))
        same_net = site("A", (3.0, -1.0), [(0.0, 1.27), (1.0, 1.27), (3.0, -1.0)])     # copper of one net may touch
        self.assertTrue(inward._compatible(straight, same_net, 0.25, 0.25))
        into_pad = {"via": None, "stubs": far["stubs"], "clearance": 0.2}              # a pin that runs into the exposed pad: no via
        self.assertTrue(inward._compatible(straight, into_pad, 0.25, 0.25))
        close = {"via": None, "stubs": site("B", (0, 0), [(0.0, 0.35), (2.0, 0.35)])["stubs"], "clearance": 0.2}
        self.assertFalse(inward._compatible(straight, close, 0.25, 0.25))              # 0.15 mm of copper to copper, and the via


class ExposedPad(unittest.TestCase):
    """A package whose exposed pad leaves no room for a via row (knowledge/research/fanout.md section 3): the pad's own
    vias, the pins of its net straight into it, every other pin in its own pad - where a via may stand in a pad."""

    def test_the_pad_gets_its_vias_and_its_pins_run_into_it(self):
        board = part_board(EP_PADS, nets=EP_NETS, name="ep")
        result = fan(board, in_pad=True)
        self.assertEqual((result["verdict"], result["pins"]), ("exposed_pad", 3))
        self.assertEqual(result["unserved"], [])
        self.assertEqual(result["served"], ["U1.1", "U1.4", "U1.8"])
        said = result["exposed"]
        self.assertEqual([(row["pad"], row["net"], row["needs"], row["vias"], row["first_failed"]) for row in said],
                         [("U1.9", "GND", "gnd_plane", 3, None)])
        own = [row for row in result["vias"] if row["pad"] == "U1.9"]
        self.assertEqual(sorted(row["at"] for row in own), [[20.0, 19.0], [20.0, 20.0], [20.0, 21.0]])     # on the pad's long axis, 1.0 mm apart
        pad = board.fp("U1").pad("9").polygon()
        for row in own:
            self.assertEqual((row["in_pad"], row.get("exposed"), row["net"]), (True, True, "GND"))
            self.assertTrue(pad.contains(Point(row["at"]).buffer(row["diameter_mm"] / 2.0 - 1e-6)))    # the whole land in the pad
        into = [row for row in result["stubs"] if row.get("into")]
        self.assertEqual(sorted(row["pad"] for row in into), ["U1.1", "U1.4"])
        for row in into:
            self.assertEqual((row["into"], row["net"], row["layer"]), ("U1.9", "GND", "F.Cu"))
            self.assertEqual(row["points"][0][1], row["points"][1][1])                      # straight inward
            self.assertTrue(pad.buffer(1e-6).contains(Point(row["points"][1])))             # it ends in the pad
        self.assertEqual([row["pad"] for row in result["vias"] if row["pad"] in ("U1.1", "U1.4")], [])     # no via of their own
        vcc = by_pad(result["vias"])["U1.8"]
        self.assertEqual((vcc["in_pad"], vcc["needs"], vcc["net"]), (True, "region", "VCC"))
        self.assertTrue(board.fp("U1").pad("8").polygon().buffer(1e-6).contains(Point(vcc["at"])))
        self.assertEqual([row for row in result["stubs"] if row["pad"] == "U1.8"], [])     # the via stands in the pad: no stub
        OnePart.assert_clean(self, board, in_pad=True)

    def test_where_no_via_may_stand_in_a_pad_the_package_is_left_to_the_outward_escape(self):
        board = part_board(EP_PADS, nets=EP_NETS, name="ep_no")
        result = fan(board, in_pad=False)
        self.assertEqual((result["verdict"], result["vias"], result["stubs"], result["served"]), ("exposed_pad", [], [], []))
        self.assertEqual(result["exposed"][0]["first_failed"]["test"], "via_in_pad")
        self.assertEqual(sorted(by_pad(result["unserved"])), ["U1.1", "U1.4", "U1.8"])
        for row in result["unserved"]:
            self.assertEqual(row["first_failed"]["test"], "via_in_pad")
            self.assertIn("outward", row["reason"])
        self.assertEqual((len(board.vias), len(board.tracks)), (0, 0))

    def test_a_pad_that_has_no_site_keeps_its_pins_out_too(self):
        """A plane of the pad's net on the other side that does not come under the part: no site of the pad is over
        it - the pad gets no via, and its pins are not run into a pad that leads nowhere."""
        board = part_board(EP_PADS, nets=EP_NETS, name="ep_far")
        board.add_zone("GND", ["B.Cu"], [(25.0, 11.0), (29.0, 11.0), (29.0, 29.0), (25.0, 29.0)], name="ground far away")
        result = fan(board, in_pad=True)
        self.assertEqual((result["exposed"][0]["vias"], result["exposed"][0]["first_failed"]["test"]), (0, "region_reach"))
        self.assertEqual([row for row in result["stubs"] if row.get("into")], [])
        self.assertIn("U1.8", result["served"])                       # the supply pin's own pad is another matter

    def test_the_grid_of_a_pad(self):
        self.assertEqual(inward._grid_in(1.4, 2.4, 0.3, 1.0, 9), [(0.0, -0.5), (0.0, 0.5)])
        self.assertEqual(inward._grid_in(0.48, 0.48, 0.2, 1.0, 9), [(0.0, 0.0)])                # a pad of half a millimetre: its middle
        nine = inward._grid_in(3.4, 3.4, 0.2, 1.0, 9)
        self.assertEqual((len(nine), nine[0], nine[-1]), (9, (-1.0, -1.0), (1.0, 1.0)))
        self.assertEqual(len(inward._grid_in(5.0, 3.4, 0.2, 1.0, 9)), 9)                        # five by three would be fifteen: cut to nine
        self.assertEqual(len(inward._grid_in(5.0, 3.4, 0.2, 1.0, 4)), 4)


def quad(per_side, pitch, centre, length, width):
    """(number, x, y, w, h) of a QFP-like part in KiCad's order: down the left, along the bottom, up the right, back
    along the top."""
    first = -(per_side - 1) * pitch / 2.0
    left = [(number + 1, -centre, first + number * pitch, length, width) for number in range(per_side)]
    bottom = [(per_side + number + 1, first + number * pitch, centre, width, length) for number in range(per_side)]
    right = [(2 * per_side + number + 1, centre, -first - number * pitch, length, width) for number in range(per_side)]
    top = [(3 * per_side + number + 1, -first - number * pitch, -centre, width, length) for number in range(per_side)]
    return left + bottom + right + top


PLANE = [(10.6, 10.6), (29.4, 10.6), (29.4, 29.4), (10.6, 29.4)]


def island_scene(name: str) -> Board:
    """The SOIC on four layers, and the ground on In1.Cu in TWO zones that do not touch: a strip along the top of the
    board (y 10.6 to 15, a via of GND in it: the plane) and a square of 1.8 mm under the first site of the ground pin
    U1.4 - copper of GND that nothing joins to the plane."""
    probe = part_board(name=f"{name}_probe", head=HEAD_4)
    probe.add_zone("GND", ["In1.Cu"], PLANE, name="ground plane", connect_pads="yes")
    site = by_pad(fan(probe)["vias"])["U1.4"]["at"]
    board = part_board(name=name, head=HEAD_4)
    board.add_zone("GND", ["In1.Cu"], [(10.6, 10.6), (29.4, 10.6), (29.4, 15.0), (10.6, 15.0)], name="ground plane", connect_pads="yes")
    board.add_zone("GND", ["In1.Cu"], [(site[0] - 0.9, site[1] - 0.9), (site[0] + 0.9, site[1] - 0.9), (site[0] + 0.9, site[1] + 0.9),
                                       (site[0] - 0.9, site[1] + 0.9)], name="a piece of ground", connect_pads="yes")
    board.add_via("GND", (20.0, 13.4), 0.6, 0.3)
    return board


TSSOP_16 = two_rows(8, 0.5, 2.8625, 1.475, 0.3)                # 0.5 mm pitch: with KiCad's default via (0.6 mm) no stub passes
                                                               # between two vias of a row - the table says `outward`


class PinByPin(unittest.TestCase):
    """B-308: the table's verdict is for a FULL fan-out. Where it says `outward`, the supply and ground pins - the
    default scope - are still tried one by one: each its own ladder, every site by the exact check."""

    def test_a_package_too_fine_for_a_full_fan_out_still_takes_its_supply_pins(self):
        board = part_board(TSSOP_16, nets={8: "GND", 16: "VCC"}, name="alone")
        result = fan(board)
        self.assertEqual((result["verdict"], result["pin_by_pin"], result["pins"]), ("outward", True, 2))
        self.assertIn("does not pass between its neighbours' vias", result["row"]["reason"])
        self.assertEqual((result["served"], result["unserved"]), (["U1.8", "U1.16"], []))
        vias = by_pad(result["vias"])
        self.assertEqual({name: (row["rung"], row["aside"], row["needs"]) for name, row in vias.items()},
                         {"U1.8": (0, 0, "gnd_plane"), "U1.16": (0, 0, "region")})
        for name, row in vias.items():                                                  # straight inward of the pad, under the body
            pad = board.fp("U1").pad(name.split(".")[1])
            self.assertAlmostEqual(row["at"][1], pad.pos[1], places=6)
            self.assertLess(abs(row["at"][0] - 20.0), abs(pad.pos[0] - 20.0))
            self.assertEqual(by_pad(result["stubs"])[name]["points"], [[round(pad.pos[0], 6), round(pad.pos[1], 6)], row["at"]])
        OnePart.assert_clean(self, board)

    def test_two_pins_of_one_net_side_by_side_take_two_rows(self):
        board = part_board(TSSOP_16, nets={7: "GND", 8: "GND", 16: "VCC"}, name="pair")
        result = fan(board)
        self.assertEqual((result["served"], result["unserved"]), (["U1.7", "U1.8", "U1.16"], []))
        vias = by_pad(result["vias"])
        self.assertEqual(sorted((vias["U1.7"]["rung"], vias["U1.8"]["rung"])), [0, 1])
        OnePart.assert_clean(self, board)

    def test_two_pins_of_different_nets_side_by_side_both_find_a_site(self):
        """VCC beside GND, as the supply pairs of a controller stand: with both vias straight inward the second stub
        cannot pass the first via. Each is offered the sites beside its axis and behind the first row as well, and the
        side's programme takes a pair that keeps its distances."""
        board = part_board(TSSOP_16, nets={7: "VCC", 8: "GND", 16: "VCC"}, name="twins")
        result = fan(board)
        self.assertEqual((result["served"], result["unserved"]), (["U1.7", "U1.8", "U1.16"], []))
        vias = by_pad(result["vias"])
        self.assertGreaterEqual(math.hypot(vias["U1.7"]["at"][0] - vias["U1.8"]["at"][0], vias["U1.7"]["at"][1] - vias["U1.8"]["at"][1]),
                                0.6 + 0.2 - 1e-6)                                       # via to via: land and clearance
        OnePart.assert_clean(self, board)

    def test_only_the_supply_and_ground_pins_are_tried_alone(self):
        nets = {number: f"N{(number - 1) % 6 + 1}" for number in range(2, 8)}           # six signals, each on two pins of the part
        nets.update({number: f"N{(number - 1) % 6 + 1}" for number in range(10, 16)})
        nets.update({8: "GND", 16: "GND", 1: "VCC", 9: "VCC"})
        board = part_board(TSSOP_16, nets=nets, name="scope", no_pad=tuple(sorted(set(nets.values()))))
        result = fan(board, scope="all")
        self.assertEqual((result["verdict"], result["pin_by_pin"], result["pins"]), ("outward", True, 16))
        self.assertEqual(result["served"], ["U1.1", "U1.8", "U1.9", "U1.16"])
        self.assertEqual(len(result["unserved"]), 12)
        for row in result["unserved"]:                                                  # the others: the table's word, as before
            self.assertEqual((row["first_failed"]["test"], row["first_failed"]["by"]), ("no_room", "outward"))
            self.assertNotIn("tried", row)

    def test_a_pin_that_finds_no_site_names_every_site_it_was_offered(self):
        """A wall of another net on B.Cu under the whole pad row of pin 8: no through via stands on its axis, behind or
        beside it. The pin is `unserved`, and `tried` has every site with the first test it failed, the nearest first."""
        board = part_board(TSSOP_16, nets={8: "GND", 16: "VCC"}, name="tried")
        pad = board.fp("U1").pad("8")
        board.add_track("WALL", "B.Cu", (pad.pos[0] + 0.5, pad.pos[1] - 1.2), (pad.pos[0] + 3.2, pad.pos[1] - 1.2), 0.2)
        board.add_track("WALL", "B.Cu", (pad.pos[0] + 0.5, pad.pos[1] - 0.6), (pad.pos[0] + 3.2, pad.pos[1] - 0.6), 0.2)
        board.add_track("WALL", "B.Cu", (pad.pos[0] + 0.5, pad.pos[1]), (pad.pos[0] + 3.2, pad.pos[1]), 0.2)
        result = fan(board)
        self.assertEqual(result["served"], ["U1.16"])
        row = result["unserved"][0]
        self.assertEqual((row["pad"], row["first_failed"]["test"]), ("U1.8", "foreign_copper"))
        self.assertGreaterEqual(len(row["tried"]), 3)
        self.assertEqual({site["test"] for site in row["tried"]}, {"foreign_copper"})
        self.assertEqual((row["tried"][0]["rung"], row["tried"][0]["aside"], row["tried"][0]["at"]), (0, 0, row["first_failed"]["at"]))
        for site in row["tried"]:
            self.assertEqual(sorted(site), ["aside", "at", "by", "in_pad", "rung", "test", "via_mm"])
            self.assertIn("WALL", site["by"])
        # B-310 (b): `first_failed` IS the first row of `tried` - the same site, the same test, one rounding; a site once
        self.assertEqual(row["first_failed"], {key: row["tried"][0][key] for key in ("test", "by", "at")})
        self.assertEqual(len({(site["at"][0], site["at"][1], site["via_mm"]) for site in row["tried"]}), len(row["tried"]))

    def test_the_supply_balls_of_an_array_get_a_dog_bone(self):
        """A 4 x 4 array at 1.5 mm with lands of 0.5 mm: the table says `dog_bone` (a via fits between four lands). The
        supply and ground balls each get a stub at 45 degrees to a via in the middle of four lands - the cell towards
        the middle of the package first -, a signal ball is not fanned out yet and says so."""
        first = -2.25
        pads = [(row * 4 + column + 1, first + column * 1.5, first + row * 1.5, 0.5, 0.5) for row in range(4) for column in range(4)]
        nets = {number: f"N{(number - 1) % 5 + 1}" for number in range(1, 17)}
        nets.update({1: "GND", 6: "VCC", 11: "GND", 16: "VCC"})
        board = part_board(pads, nets=nets, name="array", head=HEAD_4, no_pad=tuple(sorted(set(nets.values()))))
        board.add_zone("GND", ["In1.Cu"], PLANE, name="ground plane", connect_pads="yes")
        board.add_zone("VCC", ["In2.Cu"], PLANE, name="supply plane", connect_pads="yes")
        result = fan(board, scope="all")
        self.assertEqual((result["verdict"], result["row"]["package"], result["pin_by_pin"], result["pins"]), ("dog_bone", "array", True, 16))
        self.assertEqual(result["served"], ["U1.1", "U1.6", "U1.11", "U1.16"])
        vias, stubs = by_pad(result["vias"]), by_pad(result["stubs"])
        for name in result["served"]:
            pad = board.fp("U1").pad(name.split(".")[1])
            at = vias[name]["at"]
            self.assertAlmostEqual(abs(at[0] - pad.pos[0]), 0.75, places=6)             # the middle of four lands: half a pitch
            self.assertAlmostEqual(abs(at[1] - pad.pos[1]), 0.75, places=6)             # away on both axes
            self.assertEqual(stubs[name]["points"], [[round(pad.pos[0], 6), round(pad.pos[1], 6)], at])
            self.assertEqual((vias[name]["in_pad"], vias[name]["rung"]), (False, None))
        # the cell towards the middle of the package first: U1.6 takes the middle one; U1.11, across it, the next
        self.assertEqual([round(value, 6) for value in vias["U1.6"]["at"]], [20.0, 20.0])
        self.assertEqual(round(math.hypot(vias["U1.11"]["at"][0] - 20.0, vias["U1.11"]["at"][1] - 20.0), 6), 1.5)
        self.assertEqual(len({(round(row["at"][0], 6), round(row["at"][1], 6)) for row in result["vias"]}), 4)      # a cell is one ball's
        self.assertEqual(len(result["unserved"]), 12)
        for row in result["unserved"]:
            self.assertEqual(row["first_failed"]["test"], "no_room")
            self.assertIn("is not fanned out yet", row["reason"])
        OnePart.assert_clean(self, board)

    def test_a_package_without_room_is_tried_and_says_that_no_site_lies_on_the_pins_axis(self):
        board = part_board(SOT_6, nets={2: "GND", 5: "VCC"}, name="sot_alone")
        result = fan(board)
        self.assertEqual((result["verdict"], result["pin_by_pin"], result["served"]), ("outward", True, []))
        for row in result["unserved"]:
            self.assertEqual((row["first_failed"]["test"], row["first_failed"]["by"], row["tried"]),
                             ("no_room", "no site on the pin's axis", []))
        self.assertEqual((len(board.vias), len(board.tracks)), (0, 0))


class KeepingThePlanes(unittest.TestCase):
    """B-302's repair (the CHECKER's measure of 2026-12-07: with every pin of an LQFP-48 fanned out the clearance holes
    of the vias closed a ring on both planes, and three supply vias inside it lost their plane): what `_Planes` says of
    the copper areas under a part, read on v1's estimate of their fill - no fill in the file, no layer plan."""

    def test_the_hole_that_would_close_a_ring_round_a_via_of_a_plane_is_refused(self):
        from pcbx.route.core import Transaction
        board = part_board(name="ring", head=HEAD_4)
        board.add_zone("GND", ["In1.Cu"], PLANE, name="ground plane", connect_pads="yes")
        centre = (20.0, 20.0)
        board.add_via("GND", centre, 0.6, 0.3)
        router = inward._router_for(board, Rules(board, None, None), {"nets": {}}, CLASSES, None, False)
        watch = inward._Planes(router, board.fp("U1"))
        self.assertIs(watch.stands("GND", centre, ["F.Cu"]), True)
        self.assertIsNone(watch.stands("VCC", centre, ["F.Cu"]))                        # no area of VCC anywhere: nothing to ask
        self.assertIsNone(watch.stands("GND", centre, ["F.Cu", "In1.Cu"]))              # ... nor on a layer of its own
        ring = [(centre[0] + 1.1 * math.cos(math.radians(45.0 * number)), centre[1] + 1.1 * math.sin(math.radians(45.0 * number)))
                for number in range(8)]                 # eight vias 0.84 mm apart: each hole (0.3 + 0.2 + 0.125 mm) meets the next

        def lay(at):
            transaction = Transaction(router)
            transaction.lay([{"kind": "via", "net": "S1", "at": at, "size": 0.6, "drill": 0.3}])
            transaction.commit()
        for at in ring[:-1]:
            self.assertIsNone(watch.cuts("S1", at, 0.6), at)                            # the ring stays open: nothing is cut
            lay(at)
        self.assertIs(watch.stands("GND", centre, ["F.Cu"]), True)
        said = watch.cuts("S1", ring[-1], 0.6)                                          # the eighth would close it
        self.assertEqual(said, "the via of GND at (20, 20) would lose the copper of GND on In1.Cu: the clearance hole of this via "
                               "closes the ring round it")
        self.assertIsNone(watch.cuts("GND", ring[-1], 0.6))                             # (a via of the plane's own net makes no hole)
        lay(ring[-1])                                                                   # laid all the same, past the watch:
        self.assertIs(watch.stands("GND", centre, ["F.Cu"]), False)                     # the via stands on an island now

    def test_a_ground_pin_takes_no_site_on_copper_that_nothing_joins_to_its_plane(self):
        board = island_scene("island")
        result = fan(board)
        self.assertEqual(result["served"], ["U1.8"])
        self.assertEqual([entry["pad"] for entry in result["unserved"]], ["U1.4"])
        failed = result["unserved"][0]["first_failed"]
        self.assertEqual((failed["test"], failed["by"]),
                         ("region_reach", "the copper of GND under this place is an island: nothing joins it to its plane"))
        self.assertEqual([via.net for via in board.vias if via.net == "GND"], ["GND"])  # only the scene's own via of GND

    def test_under_scope_all_the_supply_pins_get_the_sites_of_the_default_scope(self):
        nets = {1: "GND", 4: "GND", 5: "VCC", 8: "VCC"}
        sites = []
        for scope in ("supply", "all"):
            board = part_board(FINE_8, nets=nets, name=f"waves_{scope}", head=HEAD_4)
            board.add_zone("GND", ["In1.Cu"], PLANE, name="ground plane", connect_pads="yes")
            board.add_zone("VCC", ["In2.Cu"], PLANE, name="supply plane", connect_pads="yes")
            result = fan(board, scope=scope)
            self.assertEqual(result["unserved"], [], scope)
            sites.append({row["pad"]: (row["at"], row["rung"]) for row in result["vias"] if row["net"] in ("GND", "VCC")})
            self.assertEqual(len(result["vias"]), 4 if scope == "supply" else 8)
        self.assertEqual(sites[0], sites[1])
        self.assertEqual(sorted(sites[0]), ["U1.1", "U1.4", "U1.5", "U1.8"])

    def test_the_copper_of_a_fan_out_is_laid_again_on_another_picture_of_the_board(self):
        board = part_board(FINE_8, name="again")
        result = fan(board, scope="all")
        was = {row["uuid"] for kind in ("vias", "stubs") for row in result[kind]}
        other = Board.load(board.path)                                                  # the same file, loaded once more
        other.seed_uuids(7)
        twin = inward.lay_again(other, {"parts": [result], "order": ["U1"]})
        self.assertEqual(set(twin), was)
        self.assertEqual(sorted((via.net, round(via.x, 6), round(via.y, 6), via.size, via.drill) for via in other.vias),
                         sorted((via.net, round(via.x, 6), round(via.y, 6), via.size, via.drill) for via in board.vias))
        self.assertEqual(sorted((track.net, track.layer, track.width, tuple(round(value, 6) for value in track.start + track.end))
                                for track in other.tracks),
                         sorted((track.net, track.layer, track.width, tuple(round(value, 6) for value in track.start + track.end))
                                for track in board.tracks))
        there = {item.uuid for item in list(other.vias) + list(other.tracks)}
        self.assertEqual({row["uuid"] for kind in ("vias", "stubs") for row in result[kind]}, there)      # the rows name the new items
        self.assertEqual(there & was, set())

    def test_the_copper_of_a_pin_is_taken_back_with_what_shares_its_via(self):
        """What `pcbx fanout run` does with a pin KiCad's own fill leaves on a cut-off island: its via and stubs leave
        the board and the result, the pin is `unserved` with the reason, the others stay."""
        board = part_board(FINE_8, name="back")
        result = fan(board, scope="all")
        whole = {"parts": [result], "totals": {"served": 8, "vias": 8, "unserved": 0, "short": 0}}
        before = (len(board.vias), len(board.tracks))
        mine = [row["uuid"] for kind in ("vias", "stubs") for row in result[kind] if row["pad"] == "U1.3"]
        stood = dict(by_pad(result["vias"])["U1.3"])
        lost = inward.take_back(board, whole, ["U1.3", "U9.9"], "KiCad says so")
        self.assertEqual(lost, ["U1.3"])                                                # (a pin that was not served is nobody's)
        self.assertEqual((len(board.vias), len(board.tracks)), (before[0] - 1, before[1] - (len(mine) - 1)))
        self.assertEqual({item.uuid for item in list(board.vias) + list(board.tracks)} & set(mine), set())
        self.assertNotIn("U1.3", result["served"])
        self.assertEqual([row for kind in ("vias", "stubs") for row in result[kind] if row["pad"] == "U1.3"], [])
        entry = by_pad(result["unserved"])["U1.3"]
        self.assertEqual((entry["net"], entry["reason"], entry["first_failed"]["test"], entry["first_failed"]["by"]),
                         ("S3", "taken back: KiCad says so", "region_reach", "KiCad says so"))
        self.assertEqual(whole["totals"], {"served": 7, "vias": 7, "unserved": 1, "short": 0})
        self.assertEqual(len(result["served"]), 7)
        # B-310 (c): the site that was laid and did not hold is told like a site that was refused - and it is the first
        self.assertEqual(entry["tried"], [{"at": [round(stood["at"][0], 4), round(stood["at"][1], 4)], "rung": stood["rung"],
                                           "aside": stood["aside"], "in_pad": False, "via_mm": stood["diameter_mm"],
                                           "test": "region_reach", "by": "KiCad says so"}])
        self.assertEqual(entry["first_failed"], {"test": "region_reach", "by": "KiCad says so", "at": entry["tried"][0]["at"]})

    def test_an_exposed_pad_no_pin_runs_into_is_named(self):
        """A wide package (free room 6 mm) with a pad of 1.6 x 1.6 mm in its middle on GND: the vias of the pins fit beside
        it (`inward`), no pin is on its net - the pad is in `exposed` all the same, with its own vias where a via may
        stand in a pad and with the reason where none may."""
        pads = two_rows(4, 1.27, 4.0, 1.95, 0.6) + [(9, 0.0, 0.0, 1.6, 1.6)]
        nets = {8: "VCC", 9: "GND"}
        board = part_board(pads, nets=nets, name="lonely", head=HEAD_4)
        board.add_zone("GND", ["In1.Cu"], PLANE, name="ground plane", connect_pads="yes")
        result = fan(board, in_pad=False)
        self.assertEqual(result["verdict"], "inward")
        self.assertEqual(result["exposed"], [{"pad": "U1.9", "net": "GND", "needs": "gnd_plane", "vias": 0, "vias_needed": 1, "by": [],
                                              "first_failed": {"test": "via_in_pad", "at": [20.0, 20.0],
                                                               "by": "no via may stand in a pad on this board (manufacturing: via_in_pad)"}}])
        board = part_board(pads, nets=nets, name="lonely_in_pad", head=HEAD_4)
        board.add_zone("GND", ["In1.Cu"], PLANE, name="ground plane", connect_pads="yes")
        result = fan(board, in_pad=True)
        entry = result["exposed"][0]
        self.assertEqual((entry["pad"], entry["by"], entry["first_failed"]), ("U1.9", [], None))
        self.assertGreaterEqual(entry["vias"], 1)
        own = [via for via in result["vias"] if via["pad"] == "U1.9"]
        self.assertEqual(len(own), entry["vias"])
        self.assertTrue(all(via.get("exposed") and via["needs"] == "gnd_plane" for via in own))
        self.assertEqual(result["served"], ["U1.8"])                                    # (the pad is no pin of the ring)

    def test_an_exposed_pad_with_plated_holes_of_its_own_is_carried_by_them(self):
        """B-308 (the CHECKER's measure on pico_ice: the RP2040's pad 57 is one SMD pad and nine through-hole pads): an
        exposed pad that brings its own plated holes stands on its planes by them. Without them a ground pin's stub
        runs on into the pad, which so shares the pin's via; with them no stub runs into it, it asks for no via of the
        fan-out (`vias_needed` 0, `own_holes`), and nothing is said to have failed."""
        pads = two_rows(4, 1.27, 4.0, 1.95, 0.6) + [(9, 0.0, 0.0, 1.6, 4.4)]
        nets = {4: "GND", 8: "VCC", 9: "GND"}
        board = part_board(pads, nets=nets, name="ep_bare", head=HEAD_4)
        board.add_zone("GND", ["In1.Cu"], PLANE, name="ground plane", connect_pads="yes")
        result = fan(board, in_pad=False)
        self.assertEqual(result["verdict"], "inward")
        self.assertEqual([stub["into"] for stub in result["stubs"] if stub.get("into")], ["U1.9"])     # the pad shares pin 4's via
        self.assertEqual((result["exposed"][0]["vias"], result["exposed"][0]["by"]), (1, ["U1.4"]))
        board = with_holes(part_board(pads, nets=nets, name="ep_holes", head=HEAD_4), 9, "GND", [(0.0, -1.5), (0.0, 0.0), (0.0, 1.5)])
        board.add_zone("GND", ["In1.Cu"], PLANE, name="ground plane", connect_pads="yes")
        result = fan(board, in_pad=False)
        self.assertEqual((result["verdict"], result["served"]), ("inward", ["U1.4", "U1.8"]))
        self.assertEqual([stub for stub in result["stubs"] if stub.get("into")], [])
        self.assertEqual(result["exposed"], [{"pad": "U1.9", "net": "GND", "needs": "gnd_plane", "vias": 0, "vias_needed": 0,
                                              "first_failed": None, "own_holes": 3, "by": []}])
        self.assertEqual(sorted(via["pad"] for via in result["vias"]), ["U1.4", "U1.8"])


@unittest.skipIf(QUICK, "PCBX_QUICK=1: KiCad fills and checks three scenes (about a minute)")
class ReachingAPlane(unittest.TestCase):
    """THE FEATURE TEST `inward fan-out reaching a plane` (F3-2's acceptance), JUDGED BY KICAD: a part on a four-layer
    board with a ground plane on In1.Cu and a supply plane on In2.Cu. Every power and ground pin of the IC has its stub
    and its via under the body; KiCad fills the planes and counts NO unconnected item on these nets; every served pin
    stands on its plane by its via (`judge.reaches`); every via stands inside the body (the hull of the part's pads);
    KiCad's DRC has no error the board did not have. With scope `all` every pin is escaped: 100 %. A package with an
    exposed pad: the pad's own vias carry it and the pins of its net that run into it."""

    def scene(self, pads, nets, name: str, **what):
        drawn = part_board(pads, nets=nets, name=name, head=HEAD_4, no_pad=("GND", "VCC"))
        ring = [(10.6, 10.6), (29.4, 10.6), (29.4, 29.4), (10.6, 29.4)]
        drawn.add_zone("GND", ["In1.Cu"], ring, name="ground plane", connect_pads="yes")
        drawn.add_zone("VCC", ["In2.Cu"], ring, name="supply plane", connect_pads="yes")
        folder = TMP / f"scene_{name}_{uuid.uuid4().hex[:6]}"
        (folder / "project").mkdir(parents=True)
        project = Project.open(drawn.save(folder / "project" / "scene.kicad_pcb"))      # the scene IS the project: KiCad's 'before'
        board = project.board()
        board.seed_uuids(0)
        result = fan_out_board(board, {"nets": {}}, Rules(board, None, None), classes=CLASSES, **what)
        result["judge"] = inward.judge(project, board, folder / "kicad", result)
        return board, result

    def under_the_body(self, board, part):
        hull = unary_union([pad.polygon() for pad in board.fp("U1").pads]).convex_hull.buffer(0.01)
        for via in part["vias"]:
            self.assertTrue(hull.contains(Point(via["at"])), via)
        for stub in part["stubs"]:
            self.assertTrue(hull.contains(LineString(stub["points"])), stub)

    def test_every_power_and_ground_pin_stands_on_its_plane_by_a_via_under_the_body(self):
        board, result = self.scene(SOIC_8, {1: "GND", 4: "GND", 5: "VCC", 8: "VCC"}, "supply")
        part = result["parts"][0]
        self.assertEqual((part["verdict"], part["unserved"], part["served"]), ("inward", [], ["U1.1", "U1.4", "U1.5", "U1.8"]))
        self.assertEqual(sorted(stub["pad"] for stub in part["stubs"]), ["U1.1", "U1.4", "U1.5", "U1.8"])     # a stub each
        self.assertEqual(sorted(via["pad"] for via in part["vias"]), ["U1.1", "U1.4", "U1.5", "U1.8"])        # ... and a via each
        self.under_the_body(board, part)
        judged = result["judge"]
        self.assertEqual(judged["filled_by"], "kicad")
        self.assertEqual(judged["errors_new"], {}, judged["errors_by_type"])                # DRC clean
        self.assertEqual(judged["unconnected_on"], {"GND": 0, "VCC": 0})                    # KiCad: nothing open on these nets
        measured = judged["reaches"]
        self.assertEqual((measured["asked"], measured["reached"], measured["missing"], measured["outside_the_body"]), (4, 4, [], []))
        self.assertEqual(measured["parts"]["U1"]["reached"], 4)
        self.assertLess(judged["unconnected"], judged["unconnected_before"])                # ... and two connections closed for KiCad
        # the open connections are COUNTED ON THE COPPER (pcbx.route.connectivity on KiCad's fill), never read from the
        # list of KiCad's report, which holds 499 items at most: here, where the list is whole, the two agree
        from pcbx.route.connectivity import Connectivity
        counted = Connectivity(Board.load(judged["board"])).by_net()
        self.assertEqual((judged["open"], judged["open"]), (sum(counted.values()), judged["unconnected"]))
        self.assertEqual((judged["open_before"], judged["unconnected_on_before"]), (judged["unconnected_before"], {"GND": 1, "VCC": 1}))
        self.assertEqual(judged["more_open"], {})

    def test_with_scope_all_every_pin_is_escaped(self):
        board, result = self.scene(SOIC_8, {1: "GND", 4: "GND", 5: "VCC", 8: "VCC"}, "all", scope="all")
        part = result["parts"][0]
        self.assertEqual(part["unserved"], [])
        self.assertEqual(len(part["served"]), 8)                                            # every pin escaped: 100 %
        self.assertEqual(sorted(via["pad"] for via in part["vias"]), sorted(f"U1.{number}" for number in range(1, 9)))
        self.under_the_body(board, part)
        judged = result["judge"]
        self.assertEqual(judged["errors_new"], {}, judged["errors_by_type"])
        self.assertEqual((judged["unconnected_on"]["GND"], judged["unconnected_on"]["VCC"]), (0, 0))
        measured = judged["reaches"]                                                    # (a signal's via has no plane: not asked)
        self.assertEqual((measured["asked"], measured["reached"], measured["missing"], measured["outside_the_body"]), (4, 4, [], []))

    def test_a_package_with_an_exposed_pad_stands_on_the_plane_by_the_pads_own_vias(self):
        board, result = self.scene(EP_PADS, {1: "GND", 4: "GND", 5: "VCC", 8: "VCC", 9: "GND"}, "exposed", in_pad=True)
        part = result["parts"][0]
        self.assertEqual((part["verdict"], part["unserved"]), ("exposed_pad", []))
        self.assertEqual(part["served"], ["U1.1", "U1.4", "U1.5", "U1.8"])
        self.assertGreaterEqual(part["exposed"][0]["vias"], 1)
        self.assertEqual(sorted(stub["pad"] for stub in part["stubs"] if stub.get("into")), ["U1.1", "U1.4"])
        self.under_the_body(board, part)
        judged = result["judge"]
        self.assertEqual(judged["errors_new"], {}, judged["errors_by_type"])
        self.assertEqual(judged["unconnected_on"], {"GND": 0, "VCC": 0})
        measured = judged["reaches"]
        self.assertEqual((measured["asked"], measured["reached"], measured["missing"], measured["outside_the_body"]), (5, 5, [], []))

    def test_a_via_on_copper_that_nothing_joins_to_the_plane_is_not_reached(self):
        """The ground in two pieces (`island_scene`), and the watch of the fan-out put out: the ground pin's via stands on
        the small piece. KiCad fills both; the via TOUCHES fill of its net, and `reaches` does not call that reached -
        the plane is the piece of copper with the largest island (`cut_off`). With the watch the pin takes no such site."""
        drawn = island_scene("cut_off")
        folder = TMP / f"scene_cut_off_{uuid.uuid4().hex[:6]}"
        (folder / "project").mkdir(parents=True)
        project = Project.open(drawn.save(folder / "project" / "scene.kicad_pcb"))
        board = project.board()
        board.seed_uuids(0)
        with unittest.mock.patch.object(inward._Planes, "stands", return_value=None):
            result = fan_out_board(board, {"nets": {}}, Rules(board, None, None), classes=CLASSES)
        self.assertEqual(result["parts"][0]["served"], ["U1.4", "U1.8"])
        judged = inward.judge(project, board, folder / "kicad", result)
        measured = judged["reaches"]
        self.assertEqual((measured["asked"], measured["reached"], measured["cut_off"]), (2, 0, ["U1.4"]))
        self.assertEqual(measured["missing"], ["U1.4", "U1.8"])                          # (VCC has no copper at all: missing, not cut off)
        self.assertEqual(judged["errors_new"], {}, judged["errors_by_type"])
        self.assertEqual(judged["more_open"], {})                                       # (the pin was open before, and is still)
        self.assertEqual(judged["unconnected_on"]["GND"], judged["unconnected_on_before"]["GND"])
        self.assertEqual(measured["plane_elsewhere"], [])                               # (B-310: neither is `beside its plane`)

    def test_a_via_that_touches_no_copper_of_a_net_that_has_its_plane_is_named(self):
        """B-310 (a): the supply plane lies in a corner of the board (a via of VCC holds it) and does not come under the
        part. The supply pin's via touches no copper of its net: `missing`, not `cut_off` - and `plane_elsewhere`,
        because the net HAS its plane on this board: no region comes to that via by itself. (A net with no copper at
        all is not named there - see the test above: F2 shapes its region from the vias.)"""
        drawn = part_board(name="elsewhere", head=HEAD_4, no_pad=("GND", "VCC"))
        drawn.add_zone("GND", ["In1.Cu"], PLANE, name="ground plane", connect_pads="yes")
        drawn.add_zone("VCC", ["In2.Cu"], [(25.0, 25.0), (29.4, 25.0), (29.4, 29.4), (25.0, 29.4)], name="supply in a corner",
                       connect_pads="yes")
        drawn.add_via("VCC", (27.2, 27.2), 0.6, 0.3)
        folder = TMP / f"scene_elsewhere_{uuid.uuid4().hex[:6]}"
        (folder / "project").mkdir(parents=True)
        project = Project.open(drawn.save(folder / "project" / "scene.kicad_pcb"))
        board = project.board()
        board.seed_uuids(0)
        result = fan_out_board(board, {"nets": {}}, Rules(board, None, None), classes=CLASSES)
        self.assertEqual(result["parts"][0]["served"], ["U1.4", "U1.8"])
        measured = inward.judge(project, board, folder / "kicad", result)["reaches"]
        self.assertEqual((measured["asked"], measured["reached"], measured["missing"], measured["cut_off"]), (2, 1, ["U1.8"], []))
        self.assertEqual((measured["plane_elsewhere"], measured["parts"]["U1"]["plane_elsewhere"]), (["U1.8"], ["U1.8"]))


class TheCheckersFourRemarks(unittest.TestCase):
    """B-310, the remarks of the CHECKER's 13-board measure of B-308 that need no KiCad ((a) is judged on KiCad's fill:
    ReachingAPlane): (c) `tried` on a pin of an `exposed_pad` package, (d) no land on another pad of the via's net."""

    def test_a_pin_whose_own_pad_takes_no_via_names_the_sites_that_were_tested(self):
        """(c) A track of another net on the other side under the supply pin's pad: no via stands in the pad. The pin
        is `unserved` and carries `tried` like a pin of a ring - every site in its pad with the test it failed -, and
        `first_failed` is the first row of it."""
        board = part_board(EP_PADS, nets=EP_NETS, name="ep_tried")
        pad = board.fp("U1").pad("8")
        board.add_track("WALL", "B.Cu", (pad.pos[0] - 0.6, pad.pos[1]), (pad.pos[0] + 0.6, pad.pos[1]), 0.2)
        result = fan(board, in_pad=True)
        self.assertEqual(result["served"], ["U1.1", "U1.4"])                           # (the ground pins run into the pad, as before)
        row = by_pad(result["unserved"])["U1.8"]
        self.assertGreaterEqual(len(row["tried"]), 2)
        for site in row["tried"]:
            self.assertEqual(sorted(site), ["aside", "at", "by", "in_pad", "rung", "test", "via_mm"])
            self.assertEqual((site["in_pad"], site["test"]), (True, "foreign_copper"))
            self.assertIn("WALL", site["by"])
            self.assertTrue(pad.polygon().buffer(1e-6).contains(Point(site["at"])))     # a site in the pin's own pad
        self.assertEqual(row["first_failed"], {key: row["tried"][0][key] for key in ("test", "by", "at")})
        self.assertEqual(len({tuple(site["at"]) + (site["via_mm"],) for site in row["tried"]}), len(row["tried"]))

    def test_a_pin_for_which_no_site_was_tested_carries_no_list(self):
        """(c) the other way round: where no via may stand in a pad nothing is tested for the pins of such a package."""
        board = part_board(EP_PADS, nets=EP_NETS, name="ep_none")
        for row in fan(board, in_pad=False)["unserved"]:
            self.assertNotIn("tried", row)

    def test_no_land_lies_on_another_pad_of_its_net_where_no_via_may_stand_in_a_pad(self):
        """(d) A capacitor on the bottom side, its GND pad 0.25 mm beside the first site of the ground pin: the HOLE of a
        via there is clear of the pad, its LAND lies 0.05 mm on it. No clearance is broken - the pad is of the via's own
        net -, so the exact check is silent. Where no via may stand in a pad the site is refused all the same
        (`via_in_pad`) and the pin takes one whose land lies on no pad; where a via may, the first site is the pin's."""
        first = [18.9, 21.905]                                                          # the ground pin's first site (OnePart)
        below = (first[0] - 0.55, first[1])                                             # a pad of 0.6 mm: its edge 0.25 mm from the site
        board = with_part_below(part_board(name="below"), "C9", "GND", below)
        result = fan(board, in_pad=False)
        self.assertEqual(result["served"], ["U1.4", "U1.8"])
        via = by_pad(result["vias"])["U1.4"]
        self.assertNotEqual(via["at"], first)
        pad = board.fp("C9").pad("1").polygon()
        self.assertGreaterEqual(pad.distance(Point(via["at"])), via["diameter_mm"] / 2.0 - 1e-6)     # the land is off the pad
        self.assertEqual(by_pad(result["vias"])["U1.8"]["at"], [21.1, 18.095])           # the other pin: as without the capacitor
        OnePart.assert_clean(self, board)
        # the site itself says why: asked alone, it fails `via_in_pad` by that pad - and nothing else
        board = with_part_below(part_board(name="below_asked"), "C9", "GND", below)
        router = inward._router_for(board, Rules(board, None, None), {"nets": {}}, CLASSES, None, False)
        site = {"via": {"kind": "via", "net": "GND", "at": tuple(first), "size": 0.6, "drill": 0.3}, "stubs": []}
        served = board.fp("U1").pad("4")
        self.assertIsNone(inward._first_problem(router, site, "GND", "gnd_plane", None, {}, served.copper_layers, []))
        problem = inward._first_problem(router, site, "GND", "gnd_plane", None, {}, served.copper_layers, [], serves=served, in_pad=False)
        self.assertEqual(problem["test"], "via_in_pad")
        self.assertIn("C9.1", problem["by"])
        self.assertIsNone(inward._pad_under(router, "GND", (first[0] + 0.7, first[1]), 0.3, served))      # 0.95 mm away: on no pad
        self.assertIsNone(inward._pad_under(router, "GND", tuple(served.pos), 0.3, served))             # its OWN pad is the pin's
        # where a via may stand in a pad nothing of this is asked: the pin takes the site it takes without the capacitor
        plain = by_pad(fan(part_board(name="plain_in_pad"), in_pad=True)["vias"])["U1.4"]["at"]
        board = with_part_below(part_board(name="below_in_pad"), "C9", "GND", below)
        self.assertEqual(by_pad(fan(board, in_pad=True)["vias"])["U1.4"]["at"], plain)


class TheCall(unittest.TestCase):
    def test_apply_false_leaves_the_board_as_it_was_and_the_same_input_gives_the_same_copper(self):
        results = []
        for apply in (True, True, False):
            board = part_board(FINE_8, name="twice")
            before = board.dumps()
            result = fan(board, scope="all", apply=apply)
            results.append(([(row["pad"], row["at"], row["rung"]) for row in result["vias"]],
                            [(row["pad"], row["points"], row["width_mm"]) for row in result["stubs"]]))
            if apply:
                self.assertNotEqual(board.dumps(), before)
            else:
                self.assertEqual(board.dumps(), before)             # byte for byte
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], results[2])
        self.assertEqual(len(results[0][0]), 8)

    def test_the_parts_of_a_board_go_one_after_the_other_on_one_router(self):
        board = part_board(name="board")
        result = fan_out_board(board, {"nets": {}}, Rules(board, None, None), classes=CLASSES)
        self.assertEqual([part["ref"] for part in result["parts"]], ["U1"])     # the single pads P1 .. are no ICs
        self.assertEqual(result["totals"], {"parts": 1, "pins": 2, "served": 2, "vias": 2, "unserved": 0, "kept": 0, "short": 0})
        self.assertEqual(len(board.vias), 2)
        board = part_board(name="board")
        before = board.dumps()
        again = fan_out_board(board, {"nets": {}}, Rules(board, None, None), classes=CLASSES, apply=False)
        self.assertEqual(again["totals"], result["totals"])
        self.assertEqual(board.dumps(), before)
        with self.assertRaises(FanoutError):
            fan_out_board(board, {"nets": {}}, Rules(board, None, None), classes=CLASSES, refs=["P1"])

    def test_what_is_not_well_formed_is_said(self):
        board = part_board(name="said")
        with self.assertRaises(FanoutError) as raised:
            fan(board, scope="some")
        self.assertIn("scope", str(raised.exception))
        with self.assertRaises(BoardError):
            fan_out(board, "U99", {"nets": {}}, Rules(board, None, None), classes=CLASSES)
        self.assertEqual((len(board.vias), len(board.tracks)), (0, 0))

    def test_with_the_switch_off_the_call_refuses(self):
        """Off = not named in PCBX_TRY and not kept in knowledge/improvements.yaml (after the move it IS kept there:
        the test reads a file of its own in which nothing is kept)."""
        from pcbx import improve
        board = part_board(name="off")
        nothing_kept = TMP / "improvements_nothing_kept.yaml"
        nothing_kept.parent.mkdir(parents=True, exist_ok=True)
        nothing_kept.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
        file_before = os.environ.get(improve.ENV_FILE)
        os.environ["PCBX_TRY"] = ""
        os.environ[improve.ENV_FILE] = str(nothing_kept)
        try:
            with self.assertRaises(SwitchOff):
                fan(board)
            with self.assertRaises(SwitchOff):
                fan_out_board(board, {"nets": {}}, Rules(board, None, None), classes=CLASSES)
            self.assertEqual(fanout.decide(fanout.pads_of(board.fp("U1")))["verdict"], "inward")     # the decision lays nothing: no switch
            # ... and the COMMAND refuses before it writes or fills anything (the CHECKER, 2026-12-07 16:52: the repaired
            # command had KiCad fill the board into <out>/before first): exit 2, one document, no folder
            import contextlib
            import io
            import json
            from pcbx.fanout import cli as fanout_cli
            out = TMP / f"off_out_{uuid.uuid4().hex[:6]}"
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                code = fanout_cli.main(["run", str(board.path), "--out", str(out)])
            document = json.loads(said.getvalue())
            self.assertEqual((code, document["exit_code"], document["errors"][0]["code"]), (2, 2, "input"))
            self.assertIn("V2-FANOUT-INWARD", document["errors"][0]["message"])
            self.assertFalse(out.exists())
        finally:
            os.environ["PCBX_TRY"] = SWITCH
            if file_before is None:
                os.environ.pop(improve.ENV_FILE, None)
            else:
                os.environ[improve.ENV_FILE] = file_before
        self.assertEqual((len(board.vias), len(board.tracks)), (0, 0))

    def test_the_names_of_the_tests_are_the_ones_the_result_uses(self):
        self.assertEqual(sorted(set(inward.TESTS.values())),
                         ["edge", "foreign_copper", "foreign_region", "hole", "pour", "rule_area", "size", "via_in_pad"])
        self.assertEqual(LineString([(0, 0), (1, 0)]).length, 1.0)   # (shapely is what the module measures with)


if __name__ == "__main__":
    unittest.main()
