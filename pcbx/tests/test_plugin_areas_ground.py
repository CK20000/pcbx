"""
A-135's DIALOG HALF (task C-758): the engine's note of copper on the area's ground stands in the areas dialog after
`Prove the area` and in `The whole report` - until now only after `Place in the area`.

`area prove` gives `result.copper_on_the_ground` where the board CAME with copper on the area's ground, and ends its
`open` error with `; NOTE: ...` - the sentence that tells the owner what to do on a routed board (pcbx/area/cli.py).
The lines of a proof are the dialog's own (pcbx_kicad.areas.proved_lines), so that sentence never reached them.

* with the key and the note: the engine's sentence stands under the open rows, word for word, ONCE - in the lines
  after a proof and in the whole report (which begins with those lines);
* without the key the lines are to the byte what they were - also where an error says `NOTE:` for another reason;
  with the key and no note (a proven area: the engine adds none) nothing is added either;
* after a placement nothing changed: placed_lines prints the engine's whole message, as before.

Stand-in documents: the six real runs of `area prove` of the fixture (fixtures/c/area_prove_documents.json) with the
key and the note laid in as pcbx/area/cli.py writes them. NOT TESTED here: the real engine on a routed board - that is
CHECKER-2's measure of A-135 (esc_rev1's U9_ldo: 76 tracks, 8 vias).
"""
import importlib
import json
import sys
import types
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "pcbx" / "plugin" / "pcbx_kicad"
PROOFS = json.loads((Path(__file__).resolve().parent / "fixtures" / "c" / "area_prove_documents.json").read_text(encoding="utf-8"))
RUNS = sorted(name for name, said in PROOFS.items() if isinstance(said, dict) and "result" in said)       # (the file's `about` is no run)
CAME = {"tracks": 76, "vias": 8, "nets": ["3V3", "5V", "GND"]}
NOTE = ("NOTE: 76 tracks and 8 vias lay on the area's ground when the board came (`copper_on_the_ground`), and `area prove` reads only "
        "the copper it lays itself: `open` means NOT REACHED BY THIS PROOF; KiCad counts 4 unconnected items on the board as it came "
        "and 9 on the board that was written. Where the board is routed there, take the area's copper off first or prove on the "
        "board before it is routed")


def load_plugin(*names):
    """Modules of the plugin package by their files, under a package of the test's own (the real package registers
    its action when it is imported and needs KiCad's pcbnew and wx)."""
    package_name = f"pcbx_kicad_under_test_{uuid.uuid4().hex[:6]}"
    package = types.ModuleType(package_name)
    package.__path__ = [str(PACKAGE)]
    sys.modules[package_name] = package
    return [importlib.import_module(f"{package_name}.{name}") for name in names]


class TheNoteOfCopperOnTheGround(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.areas, cls.values = load_plugin("areas", "board_values")

    def answer(self, name, came=None, note="", more_errors=()):
        """The Answer of one of the fixture's real runs - with the key and the note laid in as the engine writes them."""
        said = json.loads(json.dumps(PROOFS[name]))
        result, errors = said["result"], list(said["errors"]) + list(more_errors)
        if came is not None:
            result["copper_on_the_ground"] = came
        if note:
            self.assertTrue(errors, f"{name}: the engine ends an error with the note - this run has none")
            errors[0] = dict(errors[0], message=str(errors[0].get("message")) + "; " + note)
        document = {"ok": said["exit_code"] == 0, "command": "area prove", "version": "0.1.0", "exit_code": said["exit_code"],
                    "result": result, "warnings": list(said["warnings"]), "errors": errors}
        return self.values.Answer(document, exit_code=said["exit_code"])

    def test_after_a_proof_the_engines_sentence_stands_under_the_open_rows_once(self):
        before = self.areas.proved_lines(self.answer("not_proven"))
        lines = self.areas.proved_lines(self.answer("not_proven", CAME, NOTE))
        self.assertEqual(lines.count(NOTE), 1, "the engine's sentence, word for word, as one line")
        self.assertEqual([line for line in lines if line != NOTE], before, "every other line is what it was")
        rows = len(self.areas.failing_rows(self.answer("not_proven", CAME, NOTE)))
        self.assertGreater(rows, 0)
        self.assertEqual(lines.index(NOTE), 1 + rows, "the verdict, the open rows, then what to do about them")
        self.assertEqual(self.areas.ground_said(self.answer("not_proven", CAME, NOTE)), NOTE)

    def test_the_whole_report_has_it_once_too(self):
        before = self.areas.report_lines(self.answer("not_proven"))
        report = self.areas.report_lines(self.answer("not_proven", CAME, NOTE))
        self.assertEqual(report.count(NOTE), 1)
        self.assertEqual([line for line in report if line != NOTE], before)
        self.assertLess(report.index(NOTE), report.index("EVERY OPEN CONNECTION:"), "it stands with the verdict, above the long account")

    def test_without_the_key_every_line_is_what_it_was(self):
        for name in RUNS:
            with self.subTest(run=name):
                plain = self.answer(name)
                self.assertEqual(self.areas.ground_said(plain), "")
                self.assertFalse(any("copper_on_the_ground" in line for line in self.areas.report_lines(plain)))
                if PROOFS[name]["errors"]:                    # an error that says NOTE for another reason, no key: nothing more
                    noted = self.answer(name, None, NOTE)
                    self.assertEqual(self.areas.proved_lines(noted), self.areas.proved_lines(plain))
                    self.assertEqual(self.areas.report_lines(noted), self.areas.report_lines(plain))

    def test_with_the_key_and_no_note_nothing_is_added(self):
        for name in RUNS:
            with self.subTest(run=name):
                self.assertEqual(self.areas.proved_lines(self.answer(name, CAME)), self.areas.proved_lines(self.answer(name)),
                                 "the plugin words nothing of its own: without the engine's sentence there is none")
        other = [{"code": "open", "message": "something else; NOTE: this note names another matter"}]
        self.assertEqual(self.areas.ground_said(self.answer("not_proven", CAME, "", other)), "", "a note that does not name the key is not this note")
        self.assertEqual(self.areas.ground_said(None), "")

    def test_the_note_of_a_later_error_is_found_and_only_from_its_note_on(self):
        later = [{"code": "open", "message": "area x: something is open; " + NOTE}]
        answer = self.answer("not_proven", CAME, "", later)
        self.assertEqual(self.areas.ground_said(answer), NOTE, "from `NOTE:` on - what stands before it is the proof's verdict, said already")
        self.assertEqual(self.areas.proved_lines(answer).count(NOTE), 1)

    def test_after_a_placement_nothing_changed(self):
        result = {"area": {"id": "ldo"}, "state": "open", "placed": 0, "unplaced": [{"part": "U9", "why": "no legal place inside the area"}],
                  "copper_on_the_ground": CAME, "drc": {"asked": False}}
        message = ("area ldo: 1 of 1 parts found no place inside it (U9) - grow the area or take parts out of it; the board that was "
                   "written is to look at, it is no result; NOTE: 76 tracks and 8 vias lie on the area's ground as the board came "
                   "(`copper_on_the_ground`) - a pad may not stand on the copper of another net")
        document = {"ok": False, "command": "area place", "version": "0.1.0", "exit_code": 1, "result": result, "warnings": [],
                    "errors": [{"code": "open", "message": message}]}
        lines = self.areas.placed_lines(self.values.Answer(document, exit_code=1))
        self.assertEqual(lines, ["area ldo: NOT all parts are placed - 0 placed, 1 not", "  U9: no legal place inside the area", message],
                         "placed_lines prints the engine's whole message, the note in it - once")


if __name__ == "__main__":
    unittest.main()
