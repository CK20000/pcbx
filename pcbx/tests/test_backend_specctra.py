"""
B-302 - Specctra DSN / SES handling of the external backends (pcbx/route/backends/_specctra.py, _thermals.py).

  * the parser reads KiCad's design files (the lone quote of `(string_quote ")`, quoted names) and keeps offsets;
  * a session file becomes wires and vias in mm, Y down, vias sized from KiCad's via names;
  * the session is laid on a pcbx Board without touching anything that was there: the file text of the result
    minus the new items is the text of the input; a piece that is already on the board is not laid twice;
  * nets are moved between net classes without changing a byte outside the (class ...) expressions;
  * pcbx's importer lays the same copper as KiCad's own importer (pcbnew.ImportSpecctraSES) - needs KiCad;
  * KiCad exports locked copper as `fix` and unlocked copper as `route` - needs KiCad;
  * the thermal spokes read from KiCad's fill agree with KiCad's DRC: the pads KiCad calls starved are the pads
    with fewer spokes than the board asks for - needs KiCad.

The board is boards/synth_led_2layer (human-routed, 4 nets) and its stripped copy in bench/boards (read-only: the
tests work on copies in tmp/builder-b/tests). PCBX_QUICK=1 skips the tests that call KiCad.
"""
import os
import shutil
import unittest
import uuid
from pathlib import Path

from pcbx import kicad
from pcbx.board import Board
from pcbx.route.backends import _specctra as sp
from pcbx.route.backends import _thermals

ROOT = Path(__file__).resolve().parents[2]
ROUTED = ROOT / "boards" / "synth_led_2layer" / "synth_led_2layer.kicad_pcb"
STRIPPED = ROOT / "bench" / "boards" / "synth_led_2layer" / "route" / "synth_led_2layer.kicad_pcb"
TMP = ROOT / "tmp" / "builder-b" / "tests"
QUICK = os.environ.get("PCBX_QUICK") == "1"

DSN = '''(pcb "C:\\work\\demo.dsn"
  (parser
    (string_quote ")
    (space_in_quoted_tokens on)
    (host_cad "KiCad's Pcbnew")
    (host_version "9.0.6")
  )
  (resolution um 10)
  (unit um)
  (structure
    (layer F.Cu
      (type signal)
    )
    (layer B.Cu
      (type signal)
    )
    (boundary
      (path pcb 0  100000 -100000  0 -100000  0 0  100000 0  100000 -100000)
    )
    (via "Via[0-1]_600:300_um")
    (rule
      (width 200)
      (clearance 200)
    )
  )
  (network
    (net GND
      (pins C1-2 U1-4)
    )
    (net "Net-(U1-Pad3)"
      (pins U1-3 R1-1)
    )
    (net "/SPI1_SCK"
      (pins U1-5 U2-6)
    )
    (class kicad_default "" GND "Net-(U1-Pad3)"
      (circuit
        (use_via "Via[0-1]_600:300_um")
      )
      (rule
        (width 200)
        (clearance 200)
      )
    )
    (class Fast "/SPI1_SCK"
      (circuit
        (use_via "Via[0-1]_600:300_um")
      )
      (rule
        (width 150)
        (clearance 150)
      )
    )
  )
  (wiring
    (wire (path F.Cu 200  10000 -10000  20000 -10000)(net GND)(type fix))
    (wire (path F.Cu 200  20000 -10000  20000 -20000)(net GND)(type route))
    (via "Via[0-1]_600:300_um"  20000 -20000 (net GND)(type fix))
  )
)
'''

LIBRARY = '''  (library
    (padstack "Via[0-1]_600:300_um"
      (shape (circle F.Cu 600))
      (shape (circle B.Cu 600))
      (attach off)
    )
  )
'''
DSN_WITH_VIA = DSN.replace("  (network\n", LIBRARY + "  (network\n", 1)
NAMED_LAYERS = DSN.replace("(layer F.Cu\n      (type signal)\n    )",
                           "(layer top_cu\n      (type signal)\n      (property\n        (index 0)\n      )\n    )"
                           ).replace("(layer B.Cu\n      (type signal)\n    )",
                                     "(layer bottom_cu\n      (type signal)\n      (property\n        (index 1)\n      )\n    )")


def session_text(stem: str, wires, vias, padstack: str = "Via[0-1]_600:300_um") -> str:
    """A session file as the routers write it. wires: (net, layer, width mm, [(x, y) mm ...]); vias: (net, x, y)."""
    lines = [f"(session {stem}", f"  (base_design {stem})", "  (placement", "    (resolution um 10)", "  )",
             "  (was_is", "  )", "  (routes ", "    (resolution um 10)", "    (parser",
             "      (host_cad \"KiCad's Pcbnew\")", "      (host_version \"9.0.6\")", "    )",
             "    (library_out ", f"      (padstack \"{padstack}\"", "        (shape",
             "          (circle F.Cu 6000 0 0)", "        )", "        (shape", "          (circle B.Cu 6000 0 0)",
             "        )", "        (attach off)", "      )", "    )", "    (network_out "]
    nets = []
    for net in [w[0] for w in wires] + [v[0] for v in vias]:
        if net not in nets:
            nets.append(net)
    for net in nets:
        lines.append(f"      (net {sp.quote(net)}")
        for name, layer, width, points in wires:
            if name != net:
                continue
            lines.append("        (wire")
            lines.append(f"          (path {layer} {int(round(width * 10000))}")
            for x, y in points:
                lines.append(f"            {int(round(x * 10000))} {int(round(-y * 10000))}")
            lines.append("          )")
            lines.append("        )")
        for name, x, y in vias:
            if name == net:
                lines.append(f"        (via \"{padstack}\" {int(round(x * 10000))} {int(round(-y * 10000))}")
                lines.append("        )")
        lines.append("      )")
    lines += ["    )", "  )", ")", ""]
    return "\n".join(lines)


def real_tracks(board: Board):
    """The tracks with a length (the synthetic board carries four zero-length segments; a session's zero-length
    pieces are not laid)."""
    return [t for t in board.tracks if t.length > 1e-4]


def copper(board: Board):
    tracks = sorted((t.net, t.layer, tuple(sorted([(round(t.start[0], 4), round(t.start[1], 4)),
                                                   (round(t.end[0], 4), round(t.end[1], 4))])), round(t.width, 4))
                    for t in real_tracks(board))
    vias = sorted((v.net, round(v.x, 4), round(v.y, 4), round(v.size, 4), round(v.drill, 4)) for v in board.vias)
    return tracks, vias


def session_of(board: Board, nets) -> str:
    wires = [(t.net, t.layer, t.width, [t.start, t.end]) for t in board.tracks if t.net in nets]
    vias = [(v.net, v.x, v.y) for v in board.vias if v.net in nets]
    return session_text("synth_led_2layer", wires, vias)


class Parser(unittest.TestCase):
    def test_reads_the_lone_quote_and_quoted_names(self):
        root = sp.parse(DSN)
        self.assertEqual(root.head, "pcb")
        quote = root.child("parser").child("string_quote")
        self.assertEqual(list(quote.atoms()), ['"'])
        nets = [str(net.atoms()[0]) for net in root.child("network").children("net")]
        self.assertEqual(nets, ["GND", "Net-(U1-Pad3)", "/SPI1_SCK"])
        self.assertEqual(root.child("network").children("net")[1].atoms()[0].raw, '"Net-(U1-Pad3)"')

    def test_offsets_point_at_the_expression(self):
        root = sp.parse(DSN)
        cls = root.child("network").children("class")[1]
        self.assertTrue(DSN[cls.start:cls.end].startswith("(class Fast"))
        self.assertTrue(DSN[cls.start:cls.end].endswith(")"))

    def test_unbalanced_text_is_refused(self):
        with self.assertRaises(sp.SpecctraError):
            sp.parse("(pcb (structure (layer F.Cu)")
        with self.assertRaises(sp.SpecctraError):
            sp.parse('(pcb "never closed)')

    def test_names_are_quoted_as_kicad_quotes_them(self):
        self.assertEqual(sp.quote("GND"), "GND")
        self.assertEqual(sp.quote("Net-(U1-Pad3)"), '"Net-(U1-Pad3)"')
        self.assertEqual(sp.quote("+3V3"), "+3V3")
        self.assertEqual(sp.quote("A-B"), '"A-B"')
        self.assertEqual(sp.quote(""), '""')
        self.assertEqual(sp.quote("#RESET"), '"#RESET"')

    def test_describe_counts_what_kicad_exported(self):
        seen = sp.describe(DSN)
        self.assertEqual(seen["layers"], ["F.Cu", "B.Cu"])
        self.assertEqual(seen["nets"], 3)
        self.assertEqual(seen["classes"], {"kicad_default": 3, "Fast": 1})
        self.assertEqual(seen["wiring"], {"wire:fix": 1, "wire:route": 1, "via:fix": 1})


class Classes(unittest.TestCase):
    def test_nets_move_into_a_copy_of_their_class(self):
        text, made = sp.split_classes(DSN, ["GND", "/SPI1_SCK", "not on the board"])
        self.assertEqual(made, ["pcbx_skip_1", "pcbx_skip_2"])
        classes = sp.class_of_nets(text)
        self.assertEqual(classes["GND"], "pcbx_skip_1")
        self.assertEqual(classes["/SPI1_SCK"], "pcbx_skip_2")
        self.assertEqual(classes["Net-(U1-Pad3)"], "kicad_default")
        # the copy has the rules of its class
        root = sp.parse(text)
        by_name = {str(c.atoms()[0]): c for c in root.child("network").children("class")}
        self.assertEqual([str(a) for a in by_name["pcbx_skip_2"].child("rule").child("width").atoms()], ["150"])
        self.assertEqual([str(a) for a in by_name["pcbx_skip_1"].child("rule").child("clearance").atoms()], ["200"])
        self.assertEqual(str(by_name["pcbx_skip_1"].child("circuit").child("use_via").atoms()[0]), "Via[0-1]_600:300_um")

    def test_nothing_else_changes(self):
        text, _ = sp.split_classes(DSN, ["GND"])
        network_at = DSN.index("(class kicad_default")
        self.assertEqual(text[:network_at], DSN[:network_at])
        self.assertEqual(text[text.index("(wiring"):], DSN[DSN.index("(wiring"):])
        self.assertEqual(sp.describe(text)["nets"], 3)
        same, made = sp.split_classes(DSN, [])
        self.assertEqual((same, made), (DSN, []))

    def test_an_existing_class_name_is_not_reused(self):
        text, made = sp.split_classes(DSN.replace("(class Fast", "(class pcbx_skip_1"), ["GND"])
        self.assertEqual(made, ["pcbx_skip_2"])
        self.assertEqual(sp.class_of_nets(text)["GND"], "pcbx_skip_2")

    def test_allowed_layers_become_use_layer(self):
        text, made = sp.restrict_layers(DSN, {"/SPI1_SCK": ["F.Cu"], "GND": ["F.Cu", "B.Cu"], "Net-(U1-Pad3)": ["B.Cu"]})
        self.assertEqual(len(made), 2)
        root = sp.parse(text)
        layers = {}
        for cls in root.child("network").children("class"):
            use = cls.child("circuit").child("use_layer")
            for net in cls.atoms()[1:]:
                layers[str(net)] = [str(a) for a in use.atoms()] if use is not None else None
        self.assertEqual(layers["/SPI1_SCK"], ["F.Cu"])
        self.assertEqual(layers["Net-(U1-Pad3)"], ["B.Cu"])
        self.assertIsNone(layers["GND"])                       # every layer allowed: left where it was

    def test_a_boards_own_layer_names_are_mapped_by_their_place_in_the_stack(self):
        self.assertEqual(sp.layer_names(DSN, ["F.Cu", "B.Cu"]), {"F.Cu": "F.Cu", "B.Cu": "B.Cu"})
        self.assertEqual(sp.layer_names(NAMED_LAYERS, ["F.Cu", "B.Cu"]), {"top_cu": "F.Cu", "bottom_cu": "B.Cu"})

    def test_sizes_of_the_rules_in_force_go_into_classes_of_their_own(self):
        text, made = sp.set_sizes(DSN_WITH_VIA, {
            "GND": {"width": 0.8, "clearance": 0.2, "via": 0.6, "drill": 0.3},              # wider, the same via
            "Net-(U1-Pad3)": {"width": 0.2, "clearance": 0.2, "via": 0.6, "drill": 0.3},    # exactly its class
            "/SPI1_SCK": {"width": 0.15, "clearance": 0.1, "via": 0.4, "drill": 0.2},       # closer, a smaller via
            "not on the board": {"width": 1.0}})
        self.assertEqual(made, ["pcbx_size_1", "pcbx_size_2"])
        root = sp.parse(text)
        by_name = {str(c.atoms()[0]): c for c in root.child("network").children("class")}
        members = sp.class_of_nets(text)
        self.assertEqual((members["GND"], members["Net-(U1-Pad3)"], members["/SPI1_SCK"]),
                         ("pcbx_size_1", "kicad_default", "pcbx_size_2"))

        def numbers(name):
            cls = by_name[name]
            return (str(cls.child("rule").child("width").atoms()[0]), str(cls.child("rule").child("clearance").atoms()[0]),
                    str(cls.child("circuit").child("use_via").atoms()[0]))

        self.assertEqual(numbers("pcbx_size_1"), ("800", "200", "Via[0-1]_600:300_um"))
        self.assertEqual(numbers("pcbx_size_2"), ("150", "100", "Via[0-1]_400:200_um"))
        self.assertEqual(numbers("kicad_default"), ("200", "200", "Via[0-1]_600:300_um"))
        self.assertEqual(numbers("Fast"), ("150", "150", "Via[0-1]_600:300_um"))       # the class itself is as it was
        # the new via has a padstack (the circles of the old one, resized) and is offered to the router
        stacks = {str(p.atoms()[0]): p for p in root.child("library").children("padstack")}
        circles = [[str(a) for a in c.atoms()] for c in stacks["Via[0-1]_400:200_um"].find("circle")]
        self.assertEqual(circles, [["F.Cu", "400"], ["B.Cu", "400"]])
        self.assertEqual([str(a) for a in root.child("structure").child("via").atoms()],
                         ["Via[0-1]_600:300_um", "Via[0-1]_400:200_um"])
        self.assertEqual(sp.via_from_name("Via[0-1]_400:200_um")["drill"], 0.2)
        # nothing else moved
        self.assertEqual(text[text.index("(wiring"):], DSN_WITH_VIA[DSN_WITH_VIA.index("(wiring"):])
        self.assertEqual(sp.describe(text)["nets"], 3)
        self.assertEqual(sp.set_sizes(DSN_WITH_VIA, {}), (DSN_WITH_VIA, []))
        same = {"GND": {"width": 0.2, "clearance": 0.2, "via": 0.6, "drill": 0.3}, "/SPI1_SCK": {"width": 0.0}}
        self.assertEqual(sp.set_sizes(DSN_WITH_VIA, same), (DSN_WITH_VIA, []))
        # and the passes that follow carry the sizes along
        again, skipped = sp.split_classes(text, ["GND"])
        moved = {str(c.atoms()[0]): c for c in sp.parse(again).child("network").children("class")}[skipped[0]]
        self.assertEqual(str(moved.child("rule").child("width").atoms()[0]), "800")


class Session(unittest.TestCase):
    def test_wires_and_vias_in_mm_with_y_down(self):
        TMP.mkdir(parents=True, exist_ok=True)
        path = TMP / f"session_{uuid.uuid4().hex[:8]}.ses"
        path.write_text(session_text("demo", [("GND", "F.Cu", 0.2, [(10.0, 20.0), (12.5, 20.0), (12.5, 22.25)]),
                                              ("Net-(U1-Pad3)", "B.Cu", 0.15, [(1.0, 2.0), (3.0, 2.0)])],
                                     [("GND", 12.5, 22.25)]), encoding="utf-8")
        try:
            session = sp.read_session(path)
        finally:
            path.unlink()
        self.assertEqual(session.base_design, "demo")
        self.assertEqual(session.nets(), ["GND", "Net-(U1-Pad3)"])
        self.assertEqual(session.wires[0], {"net": "GND", "layer": "F.Cu", "width": 0.2,
                                            "points": [(10.0, 20.0), (12.5, 20.0), (12.5, 22.25)]})
        via = session.vias[0]
        self.assertEqual((via["x"], via["y"], via["size"], via["drill"], via["first"], via["last"]),
                         (12.5, 22.25, 0.6, 0.3, 0, 1))
        self.assertEqual(session.summary()["segments"], 3)

    def test_via_sizes_come_from_kicads_via_name(self):
        self.assertEqual(sp.via_from_name("Via[0-1]_600:300_um"), {"first": 0, "last": 1, "size": 0.6, "drill": 0.3})
        self.assertEqual(sp.via_from_name("Via[0-7]_400:200_um"), {"first": 0, "last": 7, "size": 0.4, "drill": 0.2})
        self.assertIsNone(sp.via_from_name("Round_pad"))

    def test_a_design_file_is_not_a_session(self):
        TMP.mkdir(parents=True, exist_ok=True)
        path = TMP / f"design_{uuid.uuid4().hex[:8]}.dsn"
        path.write_text(DSN, encoding="utf-8")
        try:
            with self.assertRaises(sp.SpecctraError):
                sp.read_session(path)
        finally:
            path.unlink()


class Apply(unittest.TestCase):
    """The session of the human routing, laid on the stripped board."""

    def setUp(self):
        self.work = TMP / f"apply_{uuid.uuid4().hex[:8]}"
        self.work.mkdir(parents=True)
        self.routed = Board.load(ROUTED)
        self.ses = self.work / "synth_led_2layer.ses"
        self.ses.write_text(session_of(self.routed, set(self.routed.nets())), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_the_session_brings_the_human_copper_back(self):
        board = Board.load(STRIPPED)
        self.assertEqual((len(board.tracks), len(board.vias)), (0, 0))
        board.seed_uuids(0)
        report = sp.apply_session(board, sp.read_session(self.ses))
        self.assertEqual((len(report["tracks"]), len(report["vias"])),
                         (len(real_tracks(self.routed)), len(self.routed.vias)))
        self.assertEqual(report["zero_length"], len(self.routed.tracks) - len(real_tracks(self.routed)))
        self.assertEqual(copper(board), copper(self.routed))
        self.assertEqual(report["unknown_nets"], [])
        self.assertEqual(sorted(report["nets"]), sorted({t.net for t in self.routed.tracks}))

    def test_what_was_on_the_board_stays_byte_for_byte(self):
        board = Board.load(STRIPPED)
        before = STRIPPED.read_bytes().decode("utf-8")
        board.seed_uuids(0)
        report = sp.apply_session(board, sp.read_session(self.ses), only_nets=["MID"])
        self.assertEqual({t.net for t in board.tracks}, {"MID"})
        out = board.save(self.work / "out.kicad_pcb")
        again = Board.load(out)
        for item in list(again.tracks) + list(again.vias):
            again.remove(item)
        self.assertEqual(again.dumps(), before)
        self.assertEqual(len(report["tracks"]), sum(1 for t in real_tracks(self.routed) if t.net == "MID"))

    def test_copper_that_is_there_is_not_laid_twice(self):
        board = Board.load(ROUTED)                               # the session's copper is all there already
        report = sp.apply_session(board, sp.read_session(self.ses))
        self.assertEqual((report["tracks"], report["vias"]), ([], []))
        self.assertEqual(report["duplicates"], len(real_tracks(self.routed)) + len(self.routed.vias))
        self.assertEqual(copper(board), copper(self.routed))

    def test_repeatable_uuids(self):
        first, second = Board.load(STRIPPED), Board.load(STRIPPED)
        for board in (first, second):
            board.seed_uuids(7)
            sp.apply_session(board, sp.read_session(self.ses))
        self.assertEqual(first.dumps(), second.dumps())

    def test_a_net_the_board_does_not_have_is_reported_not_laid(self):
        self.ses.write_text(session_text("synth_led_2layer", [("NO_SUCH_NET", "F.Cu", 0.3, [(1.0, 1.0), (2.0, 1.0)]),
                                                              ("MID", "In9.Cu", 0.3, [(1.0, 1.0), (2.0, 1.0)])], []),
                            encoding="utf-8")
        board = Board.load(STRIPPED)
        report = sp.apply_session(board, sp.read_session(self.ses))
        self.assertEqual(report["unknown_nets"], ["NO_SUCH_NET"])
        self.assertEqual(report["unknown_layers"], ["In9.Cu"])
        self.assertEqual(len(board.tracks), 0)

    def test_a_session_in_the_boards_own_layer_names_is_laid_on_the_right_layers(self):
        """KiCad writes a board's own layer names into the DSN (top_cu / bottom_cu on ecc83_tube_amp) and the
        router answers with them: without the map of the DSN nothing would be laid (K-300 trial, 2026-12-01)."""
        wires = [("MID", "top_cu", 0.3, [(119.0, 96.0), (127.0, 96.0)]), ("MID", "bottom_cu", 0.3, [(127.0, 96.0), (134.0, 104.0)])]
        self.ses.write_text(session_text("synth_led_2layer", wires, [("MID", 127.0, 96.0)]).replace("circle F.Cu", "circle top_cu")
                            .replace("circle B.Cu", "circle bottom_cu"), encoding="utf-8")
        board = Board.load(STRIPPED)
        report = sp.apply_session(board, sp.read_session(self.ses))
        self.assertEqual((report["unknown_layers"], len(board.tracks)), (["bottom_cu", "top_cu"], 0))
        board = Board.load(STRIPPED)
        report = sp.apply_session(board, sp.read_session(self.ses), layer_names={"top_cu": "F.Cu", "bottom_cu": "B.Cu"})
        self.assertEqual(report["unknown_layers"], [])
        self.assertEqual(sorted(t.layer for t in board.tracks), ["B.Cu", "F.Cu"])
        self.assertEqual([tuple(v.layers) for v in board.vias], [("F.Cu", "B.Cu")])

    def test_replacing_takes_the_whole_session(self):
        board = Board.load(ROUTED)
        kept = [t for t in board.tracks if t.net == "+9V"]
        for track in kept:
            board.set_locked(track, True)
        self.ses.write_text(session_of(self.routed, {"MID"}), encoding="utf-8")
        with self.assertRaises(sp.SpecctraError):
            sp.apply_session(board, sp.read_session(self.ses), only_nets=["MID"], replace_unlocked=True)
        report = sp.apply_session(board, sp.read_session(self.ses), replace_unlocked=True)
        # everything unlocked went, the session's MID came back, the locked +9V stayed
        self.assertEqual({t.net for t in board.tracks}, {"+9V", "MID"})
        self.assertEqual(report["removed"], len(self.routed.tracks) + len(self.routed.vias) - len(kept))
        self.assertEqual(sum(1 for t in board.tracks if t.net == "MID"),
                         sum(1 for t in real_tracks(self.routed) if t.net == "MID"))
        self.assertTrue(all(t.locked for t in board.tracks if t.net == "+9V"))


@unittest.skipIf(QUICK, "calls KiCad")
class WithKiCad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = TMP / f"kicad_{uuid.uuid4().hex[:8]}"
        cls.work.mkdir(parents=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_same_copper_as_kicads_own_importer(self):
        routed = Board.load(ROUTED)
        ses = self.work / "synth_led_2layer.ses"
        ses.write_text(session_of(routed, set(routed.nets())), encoding="utf-8")
        stripped = self.work / "in" / STRIPPED.name
        stripped.parent.mkdir()
        shutil.copyfile(STRIPPED, stripped)
        kicad.copy_project_context(STRIPPED.parent, stripped.parent, STRIPPED.stem, with_schematic=False)
        by_kicad = self.work / "kicad" / STRIPPED.name
        self.assertTrue(kicad.import_ses(stripped, ses, by_kicad, fill=False)["ok"])
        mine = Board.load(stripped)
        sp.apply_session(mine, sp.read_session(ses))
        self.assertEqual(copper(mine), copper(Board.load(by_kicad)))

    def test_kicad_exports_locked_copper_as_fix(self):
        board = Board.load(ROUTED)
        locked = [item for item in list(board.tracks) + list(board.vias) if item.net in ("+9V", "GND")]
        for item in locked:
            board.set_locked(item, True)
        copy = board.save(self.work / "locked" / ROUTED.name)
        kicad.copy_project_context(ROUTED.parent, copy.parent, ROUTED.stem, with_schematic=False)
        dsn = copy.with_suffix(".dsn")
        self.assertTrue(kicad.export_dsn(copy, dsn))
        # KiCad joins segments into paths, so wires are counted per net and type, not per track
        kinds = {}
        for item in sp.parse(dsn.read_text(encoding="utf-8")).child("wiring").children():
            net = str(item.child("net").atoms()[0])
            kinds.setdefault((item.head, net), set()).add(str(item.child("type").atoms()[0]))
        for (head, net), types in kinds.items():
            self.assertEqual(types, {"fix"} if net in ("+9V", "GND") else {"route"}, (head, net))
        self.assertIn(("wire", "+9V"), kinds)
        self.assertIn(("via", "GND"), kinds)
        self.assertIn(("wire", "MID"), kinds)

    def test_spokes_read_from_the_fill_agree_with_kicads_drc(self):
        from pcbx.checker import drc
        from pcbx.route.backends import _adopt
        result = drc.run(STRIPPED, parity=False, refill=True, work_dir=self.work / "spokes")
        filled = Board.load(result["filled_board"])
        regions = _thermals.spoke_regions(filled)
        self.assertTrue(regions, "the board has pads with thermal reliefs in its ground pour")
        need = _adopt.min_spokes(STRIPPED)
        starved = {(region["pad"], region["layer"]) for region in regions if region["spokes"] < need}
        named = set()
        for violation in drc.load_report(result).get("violations", []):
            if violation.get("type") == "starved_thermal" and "island" not in violation.get("description", ""):
                layer = _adopt._LAYER_IN_TEXT.search(violation["description"]).group(1)
                for item in violation.get("items", []):
                    pad = _adopt._PAD_IN_ITEM.search(item.get("description", ""))
                    if pad:
                        named.add((f"{pad.group(2)}.{pad.group(1)}", layer))
        self.assertEqual(starved, named)
        for region in regions:
            self.assertEqual(len(region["bars"]), len(region["axes"]))
            self.assertLessEqual(region["spokes"], 4)
        guards = _thermals.guards(regions, keep=2, class_clearance=0.2)
        per_pad = {}
        for guard in guards:
            per_pad[(guard["pad"], guard["layer"])] = per_pad.get((guard["pad"], guard["layer"]), 0) + 1
            self.assertGreaterEqual(guard["width"], 0.1)
        self.assertTrue(all(count <= 2 for count in per_pad.values()))
        self.assertEqual(_thermals.guards(regions, keep=0), [])


if __name__ == "__main__":
    unittest.main()
