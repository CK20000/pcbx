"""
Lossless reader / writer: every KiCad file of every board in boards/ and bench/boards/ is written back byte for
byte when nothing changes (docs/TASK_BRIEF.md "The tool" item 1).  The holdout boards are not opened.
"""
import json
import unittest
from pathlib import Path

from pcbx import kfile, sexpr

ROOT = Path(__file__).resolve().parent.parent
SUFFIXES = (".kicad_pcb", ".kicad_sch", ".kicad_pro", ".kicad_dru", ".kicad_sym", ".kicad_mod", ".kicad_wks")


def board_files():
    files = []
    for top in ("boards", "bench/boards"):
        base = ROOT / top
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix.lower() in SUFFIXES and "_holdout" not in path.parts:
                files.append(path)
    return files


class RoundTrip(unittest.TestCase):
    def test_every_file_is_byte_identical(self):
        files = board_files()
        self.assertGreater(len(files), 100, "the board copies are missing")
        different, by_suffix = [], {}
        for path in files:
            if kfile.roundtrip_bytes(path) != path.read_bytes():
                different.append(str(path.relative_to(ROOT)))
            by_suffix[path.suffix] = by_suffix.get(path.suffix, 0) + 1
        self.assertEqual(different, [], f"{len(different)} of {len(files)} files are not written back identically")
        for suffix in (".kicad_pcb", ".kicad_sch", ".kicad_pro", ".kicad_dru"):
            self.assertGreater(by_suffix.get(suffix, 0), 0, f"no {suffix} file was tested")

    def test_known_kicad_defect_is_read_and_kept(self):
        # KiCad 9.0.0 wrote "(curved_edges no)filter_ratio 0.9)" - KiCad reads it, so pcbx must (CASE: twinlib defect list)
        text = "(pad (teardrops (curved_edges no)filter_ratio 0.9)\n\t(enabled yes)))"
        doc = sexpr.loads(text)
        self.assertEqual(doc.dumps(), text)
        self.assertEqual(doc.defects, 1)
        node = next(doc.root.walk("filter_ratio"))
        self.assertEqual(node.values(), ["0.9"])
        self.assertTrue(doc.root.child("teardrops").has_flag("enabled"))

    def test_edit_changes_only_what_it_touches(self):
        text = '(kicad_pcb\n\t(version 20241229)\n\t(segment\n\t\t(start 1 2)\n\t\t(end 3 4)\n\t\t(width 0.2)\n\t)\n)\n'
        doc = sexpr.loads(text)
        segment = doc.root.child("segment")
        segment.child("width").set_atoms(0.25)
        self.assertEqual(doc.dumps(), text.replace("(width 0.2)", "(width 0.25)"))
        via = sexpr.build(["via", ["at", 10, 20.5], ["size", 0.4], ["layers", sexpr.Q("F.Cu"), sexpr.Q("B.Cu")]],
                          indent=1, style=doc.style)
        doc.root.append(via)
        again = sexpr.loads(doc.dumps())
        self.assertEqual(again.root.child("via").child("at").values(), ["10", "20.5"])
        self.assertEqual(again.root.child("via").child("layers").values(), ["F.Cu", "B.Cu"])
        doc.root.remove(via)
        self.assertEqual(doc.dumps(), text.replace("(width 0.2)", "(width 0.25)"))

    def test_malformed_text_is_refused(self):
        for bad in ("(a (b)", "(a))", '(a "unterminated)'):
            with self.assertRaises(sexpr.SexprError):
                sexpr.loads(bad)

    def test_quoting_and_numbers(self):
        self.assertEqual(sexpr.Atom.of("F.Cu").raw, "F.Cu")
        self.assertEqual(sexpr.Atom.of(sexpr.Q("F.Cu")).raw, '"F.Cu"')
        self.assertEqual(sexpr.Atom.of('a "b" c').value, 'a "b" c')
        self.assertEqual(sexpr.fmt_number(0.1 + 0.2), "0.3")
        self.assertEqual(sexpr.fmt_number(-0.0000001), "0")
        self.assertEqual(sexpr.fmt_number(148.500000), "148.5")
        self.assertEqual(sexpr.fmt_number(7), "7")

    def test_project_file_reserialised_only_when_changed(self):
        projects = [p for p in board_files() if p.suffix == ".kicad_pro"]
        self.assertGreater(len(projects), 10)
        for path in projects[:6]:
            project = kfile.ProjectFile.load(path)
            self.assertFalse(project.changed)
            self.assertEqual(project.dumps().encode("utf-8"), path.read_bytes())
            project.data.setdefault("pcbx", {})["touched"] = True
            self.assertTrue(project.changed)
            again = json.loads(project.dumps())
            self.assertTrue(again["pcbx"]["touched"])
            del again["pcbx"]
            del project.data["pcbx"]
            self.assertEqual(again, project.data)
            self.assertEqual(project.dumps().encode("utf-8"), path.read_bytes())

    def test_dru_rules_are_parsed_and_comments_kept(self):
        path = ROOT / "boards" / "h743_fc" / "H743_FC.kicad_dru"
        dru = kfile.DruFile.load(path)
        self.assertEqual(dru.dumps().encode("utf-8"), path.read_bytes())
        rules = dru.rules
        self.assertGreater(len(rules), 2)
        widths = [c.get("min") for r in rules for c in r.constraints if c["type"] == "track_width"]
        self.assertIn(0.8, widths)       # sources/FC/H743_FC/ROUTING_LESSONS.md:10 - 0.8 mm minimum for VBAT, 5V_BEC, 10 V
        self.assertIn(0.4, widths)
        dru.add_rule("pcbx_test", "A.NetClass == 'Power'", [("track_width", {"min": "0.5mm"})], comment="added by a test")
        again = kfile.DruFile(sexpr.loads(dru.dumps(), comments=True))
        self.assertEqual(again.rules[-1].name, "pcbx_test")
        self.assertEqual(again.rules[-1].constraints[0]["min"], 0.5)
        self.assertEqual(len(again.rules), len(rules) + 1)


if __name__ == "__main__":
    unittest.main()
