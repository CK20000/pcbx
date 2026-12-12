"""Tests of pcbx.ui.draw (the board as SVG) and pcbx.ui.schematic (the schematic tinted by block) - order 49.

    .venv\\Scripts\\python.exe -m unittest pcbx.tests.test_ui_draw
"""
import json
import re
import shutil
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from pcbx.ui import draw, schematic

ES2 = Path(__file__).resolve().parents[2]
TEST1 = ES2 / "work" / "COORDINATOR" / "test1"
RUN = TEST1 / "runs" / "full_place_1"
HIER = ES2 / "boards" / "complex_hierarchy" / "complex_hierarchy.kicad_pcb"
ZONED = ES2 / "boards" / "public_devobordo" / "devboard.kicad_pcb"
SVG_G = "{http://www.w3.org/2000/svg}g"
SVG_RECT = "{http://www.w3.org/2000/svg}rect"


def _kicad_cli() -> bool:
    try:
        from pcbx import kicad
        kicad.find()
        return True
    except Exception:
        return False


HAVE_RUN = (RUN / "blocks.json").is_file()
HAVE_CLI = _kicad_cli()


def _blocks():
    return json.loads((RUN / "blocks.json").read_text(encoding="utf-8"))


class BlockColours(unittest.TestCase):
    def test_stable_distinct_and_in_the_runs_order(self):
        blocks = {"blocks": [{"id": f"b{i}", "parts": [f"R{i}"]} for i in range(30)], "order": ["b5", "b0"]}
        colours = draw.block_colours(blocks)
        self.assertEqual(list(colours)[:2], ["b5", "b0"])
        self.assertEqual(colours, draw.block_colours(json.loads(json.dumps(blocks))))
        self.assertEqual(len(set(colours.values())), 30)
        self.assertTrue(all(re.fullmatch(r"#[0-9a-f]{6}", c) for c in colours.values()))
        self.assertEqual(draw.block_colours(None), {})
        self.assertEqual(draw.block_colours([]), {})
        self.assertEqual(draw.ref_blocks(blocks)["R7"], "b7")

    def test_legend_rows_in_order_with_the_kept_parts_last(self):
        blocks = {"blocks": [{"id": "a", "parts": ["R1", "R2"], "kind": "power"}, {"id": "b", "parts": ["U1"]}],
                  "order": ["b", "a"], "fixed": ["J1"]}
        rows = draw.legend(blocks)
        self.assertEqual([r["id"] for r in rows], ["b", "a", draw.FIXED_ID])
        self.assertEqual(rows[1]["count"], 2)
        self.assertEqual(rows[1]["colour"], draw.block_colours(blocks)["a"])
        self.assertEqual(rows[2]["colour"], draw.FIXED_COLOUR)


@unittest.skipUnless(HAVE_RUN, "no test run folder")
class BoardPicture(unittest.TestCase):
    def test_every_part_with_its_block_and_the_highlight(self):
        blocks = _blocks()
        before, after = draw.run_boards(RUN)
        self.assertTrue(after is not None and after.is_file())
        self.assertEqual(before.resolve(), (TEST1 / "full" / "test1.kicad_pcb").resolve())
        svg = draw.board_svg(after, blocks=blocks, highlight="U1_unknown")
        root = ET.fromstring(svg)
        self.assertTrue(root.get("viewBox"))
        self.assertEqual(root.get("data-units"), "mm")
        colours = draw.block_colours(blocks)
        of_ref = draw.ref_blocks(blocks)
        parts = {g.get("data-ref"): g for g in root.iter(SVG_G) if g.get("data-ref")}
        self.assertLessEqual(set(of_ref), set(parts))
        for ref, block in of_ref.items():
            self.assertEqual(parts[ref].get("data-block"), block)
            self.assertIn(colours[block], svg)
        self.assertEqual(parts["P1"].get("opacity"), "0.35")      # the highlight fades the other parts
        self.assertIsNone(parts["U1"].get("opacity"))
        for piece in ('id="tracks"', draw.LAYER_COLOURS["F.Cu"], 'id="outline"'):
            self.assertIn(piece, svg)

    def test_the_view_holds_parts_outside_the_outline(self):
        board = TEST1 / "full" / "test1.kicad_pcb"
        root = ET.fromstring(draw.board_svg(board, legend=False))
        x, y, w, h = (float(v) for v in root.get("viewBox").split())
        from pcbx.board import Board
        for fp in Board.load(board).footprints:
            bx0, by0, bx1, by1 = fp.courtyard().bounds
            self.assertTrue(x <= bx0 and y <= by0 and bx1 <= x + w and by1 <= y + h, fp.ref)

    def test_the_runs_new_copper_is_lit_on_after_and_live_not_before(self):
        after = draw.run_svg(RUN, "after")
        before = draw.run_svg(RUN, "before")
        live = draw.run_svg(RUN, "live")
        for svg in (after, before, live):
            ET.fromstring(svg)
        new_ids = json.loads((RUN / "run.json").read_text(encoding="utf-8"))["new_items"]
        self.assertIn("new-copper", after)
        self.assertIn(f"{len(new_ids['tracks'])} new tracks", after)
        self.assertIn(f"{len(new_ids['vias'])} new vias", after)
        self.assertNotIn('data-new="1"', before)
        self.assertIn("new-copper", live)                       # the input had no copper: all of it is new
        self.assertIsNotNone(draw.live_board(RUN))
        legend_rows = [g for g in ET.fromstring(after).iter(SVG_G) if g.get("data-legend")]
        self.assertEqual([g.get("data-block") for g in legend_rows], draw.block_order(_blocks()))
        tints = [e for e in ET.fromstring(after).iter("{http://www.w3.org/2000/svg}path") if e.get("data-ref")]
        self.assertTrue(tints and all(e.get("data-block") for e in tints))

    def test_drawn_once_per_file_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "test1.kicad_pcb"
            shutil.copyfile(RUN / "test1.kicad_pcb", copy)
            tag = draw.svg_version(copy)
            first = draw.board_svg(copy)
            started = time.perf_counter()
            self.assertIs(draw.board_svg(copy), first)
            self.assertLess(time.perf_counter() - started, 0.05)
            time.sleep(0.02)
            copy.write_text(copy.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            self.assertNotEqual(draw.svg_version(copy), tag)
            self.assertIsNot(draw.board_svg(copy), first)


@unittest.skipUnless(ZONED.is_file(), "no board with zone fills")
class FastLoading(unittest.TestCase):
    def test_every_zone_fill_is_read_by_the_fast_loader(self):
        from pcbx.board import Board
        full = Board.load(ZONED)
        fast, fills = draw._load(ZONED)
        rings = sum(len(zone.fill_rings(layer)) for zone in full.zones for layer in zone.layers)
        self.assertGreater(rings, 0)
        self.assertEqual(len(fills), rings)
        self.assertEqual(sum(len(zone.fill_rings(layer)) for zone in fast.zones for layer in zone.layers), 0)
        self.assertEqual(len(fast.tracks), len(full.tracks))
        self.assertEqual(len(fast.footprints), len(full.footprints))


@unittest.skipUnless(HAVE_RUN, "no test run folder")
class LivePicture(unittest.TestCase):
    """The newest board a run writes: never the gate's copy of the input, never a file being written."""

    def _run_folder(self, tmp: Path) -> Path:
        folder = tmp / "place_x"
        out = folder / "work" / "pcbx_out"
        for part in ("blocks/001_U1", "gate/before/src"):
            (out / part).mkdir(parents=True)
        shutil.copyfile(RUN / "test1.kicad_pcb", out / "blocks/001_U1/test1.kicad_pcb")
        shutil.copyfile(TEST1 / "full" / "test1.kicad_pcb", out / "gate/before/src/test1.kicad_pcb")
        old = time.time() - 30
        import os
        os.utime(out / "blocks/001_U1/test1.kicad_pcb", (old, old))
        (folder / "run.json").write_text(json.dumps({"input": str(TEST1 / "full" / "test1.kicad_pcb"),
                                                     "result": "test1.kicad_pcb"}), encoding="utf-8")
        return folder

    def test_the_gates_copy_of_the_input_is_no_live_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self._run_folder(Path(tmp))
            self.assertEqual(draw.live_board(folder).parent.name, "001_U1")

    def test_a_file_written_this_second_waits_and_a_broken_one_keeps_the_last_picture(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self._run_folder(Path(tmp))
            out = folder / "work" / "pcbx_out"
            first = draw.run_svg(folder, "live")
            self.assertIn("new-copper", first)                   # the run's copper: its input had none
            (out / "placed").mkdir()
            fresh = out / "placed" / "test1.kicad_pcb"
            fresh.write_text("(kicad_pcb (version 2024", encoding="utf-8")      # half written, this second
            self.assertEqual(draw.live_board(folder).parent.name, "001_U1")
            time.sleep(draw.SETTLE_S + 0.2)
            self.assertEqual(draw.live_board(folder), fresh)
            self.assertEqual(draw.run_svg(folder, "live"), first)               # unreadable: the last picture


@unittest.skipUnless(HAVE_RUN, "no test run folder")
class Layers(unittest.TestCase):
    def test_only_the_layers_asked_for(self):
        svg = draw.board_svg(RUN / "test1.kicad_pcb", layers=["B.Cu"], legend=False)
        root = ET.fromstring(svg)
        self.assertEqual(root.get("data-layers"), "B.Cu")
        drawn = {e.get("data-layer") for e in root.iter() if e.get("data-layer")}
        self.assertNotIn("F.Cu", drawn)
        self.assertIn("B.Cu", drawn)
        every = ET.fromstring(draw.board_svg(RUN / "test1.kicad_pcb", legend=False))
        self.assertEqual(every.get("data-layers"), "B.Cu,F.Cu")


@unittest.skipUnless(HAVE_RUN and HAVE_CLI, "no test run folder or no kicad-cli")
class SchematicPicture(unittest.TestCase):
    def test_boxes_match_kicads_drawing(self):
        src = TEST1 / "src"
        with tempfile.TemporaryDirectory() as tmp:
            svgs = schematic.pages(src / "test1.kicad_pro", tmp)
            self.assertEqual(len(svgs), 1)
            boxes = schematic.symbol_boxes(svgs[0])
            units = schematic.symbol_boxes(svgs[0], units=True)
        self.assertLessEqual({"R1", "C1", "U1", "P1"}, set(boxes))
        self.assertFalse(any(r.startswith("#") for r in boxes))
        self.assertEqual(len(units["U1"]), 3)                   # the valve's three units, each where it is drawn
        # R1's body as KiCad drew it (180 degrees): <rect x="164.084" y="92.71" width="2.032" height="5.08">
        x0, y0, x1, y1 = boxes["R1"]
        self.assertTrue(x0 <= 164.084 and y0 <= 92.71 and x1 >= 166.116 and y1 >= 97.79)
        self.assertTrue(x1 - x0 < 8 and y1 - y0 < 12)
        self.assertEqual(set(schematic.symbol_boxes(src / "test1.kicad_sch")), set(boxes))

    def test_page_tints_blocks_in_the_boards_colours(self):
        blocks = _blocks()
        board = TEST1 / "src" / "test1.kicad_pcb"
        svg = schematic.page_svg(board, page=0, blocks=blocks)
        root = ET.fromstring(svg.encode("utf-8"))
        tints = [e for e in root.iter(SVG_RECT) if e.get("data-ref")]
        colours = draw.block_colours(blocks)
        of_ref = draw.ref_blocks(blocks)
        self.assertEqual({e.get("data-ref") for e in tints}, set(of_ref))
        for rect in tints:
            ref = rect.get("data-ref")
            if ref in of_ref:
                self.assertEqual(rect.get("fill"), colours[of_ref[ref]])
                self.assertEqual(rect.get("data-block"), of_ref[ref])
        names = [g for g in root.iter(SVG_G) if g.get("data-label")]
        self.assertIn("Group around U1", " ".join("".join(g.itertext()) for g in names))   # plain, at its anchor
        shown = " ".join("".join(e.itertext()) for e in root.iter("{http://www.w3.org/2000/svg}text")
                         if e.get("opacity") != "0")
        self.assertNotIn("U1_unknown", shown)
        self.assertEqual(root.get("data-sheet"), "1")                         # the page's dark theme can find it
        self.assertIn(':root[data-theme="dark"]', svg)
        legend_rows = [g.get("data-block") for g in root.iter(SVG_G) if g.get("data-legend")]
        self.assertEqual(legend_rows, draw.block_order(blocks))
        self.assertIn("no page 9", schematic.page_svg(board, page=9, blocks=blocks))

    def test_every_symbol_is_pointable_even_in_no_block(self):
        board = TEST1 / "src" / "test1.kicad_pcb"
        svg = schematic.page_svg(board, page=0, blocks={"blocks": [{"id": "x", "parts": ["R1"]}]})
        root = ET.fromstring(svg.encode("utf-8"))
        marks = {e.get("data-ref"): e for e in root.iter(SVG_RECT) if e.get("data-ref")}
        self.assertLessEqual({"R1", "R2", "C1", "U1", "P1"}, set(marks))
        self.assertEqual(marks["R1"].get("data-block"), "x")
        self.assertEqual(marks["R2"].get("fill-opacity"), "0")
        self.assertIsNone(marks["R2"].get("data-block"))

    @unittest.skipUnless(HIER.is_file(), "no hierarchical board")
    def test_every_sheet_instance_is_a_page_with_its_own_references(self):
        listing = schematic.page_list(HIER)
        self.assertEqual(len(listing), 3)
        self.assertEqual(listing[0]["name"], "/")
        self.assertTrue(any(r.startswith("C2") for r in listing[1]["refs"]))
        self.assertTrue(any(r.startswith("C3") for r in listing[2]["refs"]))
        self.assertFalse(set(listing[1]["refs"]) & set(listing[2]["refs"]))


class NoSchematic(unittest.TestCase):
    def test_a_picture_that_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            board = Path(tmp) / "lonely.kicad_pcb"
            board.write_text("(kicad_pcb (version 20240108))", encoding="utf-8")
            svg = schematic.page_svg(board)
        self.assertIn("no schematic", svg)
        ET.fromstring(svg)


SVG_TEXT = "{http://www.w3.org/2000/svg}text"
RAW_BLOCK_ID = re.compile(r"\b[A-Z]+\d+_[a-z]+\b")


class ReadablePictures(unittest.TestCase):
    """B-821 (round UI-2): Okabe-Ito colours, the blocks' plain names, a layer key, parts over the edge in words."""

    def test_okabe_ito_first_and_plain_block_names(self):
        blocks = {"blocks": [{"id": f"b{i}", "parts": [f"R{i}"]} for i in range(9)]}
        self.assertEqual(list(draw.block_colours(blocks).values())[:7], list(draw.PALETTE))
        self.assertEqual(draw.PALETTE[:3], ("#e69f00", "#56b4e9", "#009e73"))
        self.assertEqual(draw.block_title("U1_unknown"), "Group around U1")
        self.assertEqual(draw.block_title("U3_mcu"), "Group around U3 (microcontroller)")
        self.assertEqual(draw.block_title("P2_conn", "connector", "P2"), "Group around P2 (connector)")
        self.assertEqual(draw.block_title("U201_ldo"), "Group around U201 (regulator)")
        self.assertEqual(draw.block_title("power corner"), "power corner")        # a name a person gave
        self.assertEqual(draw.block_title(draw.FIXED_ID), "Kept in place")
        rows = draw.legend({"blocks": [{"id": "U1_unknown", "parts": ["U1", "C1"], "anchor": "U1"}], "fixed": ["J1"]})
        self.assertEqual([r["title"] for r in rows], ["Group around U1", "Kept in place"])

    @unittest.skipUnless(HAVE_RUN, "no test run folder")
    def test_names_on_the_result_in_words_not_codes(self):
        after = ET.fromstring(draw.run_svg(RUN, "after"))
        labels = [g for g in after.iter(SVG_G) if g.get("data-label")]
        self.assertTrue(labels)
        words = ["".join(e.itertext()) for g in labels for e in g.iter(SVG_TEXT)]
        self.assertTrue(all(w.startswith("Group around ") for w in words), words)
        shown = " ".join("".join(e.itertext()) for e in after.iter(SVG_TEXT))
        self.assertIsNone(RAW_BLOCK_ID.search(shown), shown)                # codes only in data attributes
        before = ET.fromstring(draw.run_svg(RUN, "before"))
        self.assertFalse([g for g in before.iter(SVG_G) if g.get("data-label")])   # not placed yet: no frames

    @unittest.skipUnless(HAVE_RUN, "no test run folder")
    def test_every_part_pointable_bottom_tracks_dashed_and_a_layer_key(self):
        board = RUN / "test1.kicad_pcb"
        root = ET.fromstring(draw.board_svg(board, blocks=_blocks()))
        from pcbx.board import Board
        loaded = Board.load(board)
        parts = [g for g in root.iter(SVG_G) if g.get("data-ref") and g.get("data-side")]
        self.assertEqual(sorted(g.get("data-ref") for g in parts), sorted(fp.ref for fp in loaded.footprints))
        anchored = [g for g in parts if g.get("data-anchor")]
        self.assertTrue(anchored)
        tracks = next(g for g in root.iter(SVG_G) if g.get("id") == "tracks")
        bottom = [p for g in tracks.iter(SVG_G) if g.get("data-layer") == "B.Cu" for p in g]
        self.assertTrue(bottom and all(p.get("stroke-dasharray") for p in bottom))
        top = [p for g in tracks.iter(SVG_G) if g.get("data-layer") == "F.Cu" for p in g]
        self.assertTrue(top and not any(p.get("stroke-dasharray") for p in top))
        keys = {g.get("data-key") for g in root.iter(SVG_G) if g.get("data-key")}
        self.assertLessEqual({"F.Cu (top)", "B.Cu (bottom)"}, keys)
        self.assertEqual(root.get("data-outline"), "110 45 165 90")

    @unittest.skipUnless(HAVE_RUN, "no test run folder")
    def test_a_part_over_the_edge_is_marked_in_words(self):
        from pcbx.board import Board
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "test1.kicad_pcb"
            board = Board.load(RUN / "test1.kicad_pcb")
            board.move_footprint("C1", x=113.0)              # its 13 mm courtyard: 3.5 mm over the left edge
            board.save(copy)
            found = {r["ref"]: r for r in draw.parts_over_edge(copy)}
            self.assertEqual(found["C1"]["state"], "over")
            self.assertGreater(found["C1"]["by_mm"], 3.0)
            self.assertFalse(found["C1"]["meant"])
            svg = draw.board_svg(copy, blocks=_blocks())
            root = ET.fromstring(svg)
            self.assertIn("C1", root.get("data-over-edge").split(","))
            marked = [g for g in root.iter(SVG_G) if g.get("data-ref") == "C1" and g.get("data-edge") == "over"]
            self.assertTrue(marked)
            self.assertIn("C1 over the edge", svg)
            self.assertIn("sticks out", svg)
            quiet = ET.fromstring(draw.board_svg(copy, blocks=_blocks(), edge="none"))
            self.assertEqual(quiet.get("data-over-edge"), "")

    def test_parts_beside_the_outline_are_off_the_board_only_on_a_result(self):
        board = TEST1 / "full" / "test1.kicad_pcb"
        if not board.is_file():
            self.skipTest("no board with parts beside its outline")
        offs = draw.parts_over_edge(board)
        self.assertTrue(offs and all(r["state"] == "off" for r in offs))
        self.assertEqual(ET.fromstring(draw.board_svg(board, legend=False)).get("data-off-board"), "")
        result = ET.fromstring(draw.board_svg(board, legend=False, edge="all"))
        self.assertEqual(sorted(result.get("data-off-board").split(",")), sorted(r["ref"] for r in offs))


class SheetWords(unittest.TestCase):
    """B-824 (round UI-2): the footprint names KiCad prints run over each other - they are left out."""

    def test_footprint_and_field_texts_are_dropped_reference_and_value_stay(self):
        def pair(words, colour):
            return (f'<g style="fill:none; \nstroke:{colour}; stroke-width:0.15;">\n<text x="1" y="1" opacity="0">'
                    f'{words}</text>\n<g class="stroked-text"><desc>{words}</desc>\n<path d="M1 1\nL2 2\n" />\n'
                    f'</g></g>\n')
        page = ("<svg>" + pair("R1", "#006464") + pair("10k", "#006464")
                + pair("Resistor_SMD:R_0805_2012Metric", "#840084") + pair("Unpolarized capacitor", "#840084")
                + pair("Package_QFP:LQFP-32_7x7mm_P0.8mm", "#006464") + "</svg>")
        kept = schematic.drop_footprint_texts(page)
        for words in ("R1", "10k"):
            self.assertIn(f">{words}</text>", kept)
        for words in ("Resistor_SMD", "Unpolarized capacitor", "LQFP-32"):
            self.assertNotIn(words, kept)


if __name__ == "__main__":
    unittest.main()
