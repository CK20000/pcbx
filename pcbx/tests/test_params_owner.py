"""
C-602 (F6-2, the part without a window) - pcbx.params.owner: one value of the owner is set in the user file and one is
taken back, and nothing else of the file changes.

  * a file that is not there is made with the block `parameters:` alone; a file with the owner's comments, sources
    and v1's sections gets the block at its end and keeps every other byte, line ends included;
  * in a block that is there, a value changes on its own line, which keeps the owner's spelling of the key and its
    comment; a new value follows the last one with the block's own indentation;
  * `reset_value` takes exactly one line out (pcbx's own value stands again); what is not there is not reset and
    nothing is written;
  * a key is found however it was written (quotes, blanks, the order of its scope words);
  * what cannot be changed line by line - `parameters:` written on one line, an entry over several lines, a file that
    is no YAML - is refused and the file is left as it is;
  * C-605, THE TWO SECTIONS OF v1 - a net's current is one line of `currents:` and a manufacturing minimum one line
    of `manufacturing:`, set and taken back the same way: a new block at the file's end, a new line at the block's
    own indentation, a line the owner wrote changed in place with its comment kept (a current he wrote with its
    source on the line becomes the new number), every other byte of the file as it was; a current is a number above
    0 A; an entry written over several lines is not touched.

Pure text: no board, no KiCad.
"""
import shutil
import unittest
import uuid
from pathlib import Path

import yaml

from pcbx import params
from pcbx.params import owner

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder"

OWNERS = """# H743 flight controller - what the owner's notes fix for this board.
schema: 1
board: H743_FC
currents:        # "Assumed loads ... (not measured)"
  /VBAT_PAD:      {amps: 3.0, basis: user, source: "LAYOUT_NOTES.md:156"}
  # a note between two entries
  /5V_BEC:        {amps: 3.0, basis: user, source: "LAYOUT_NOTES.md:156"}
voltages:
  "+BATT": 25.2            # 6S bus
manufacturing:
  profile: jlcpcb
  via_in_pad: true         # filled and capped vias
"""


class AFile(unittest.TestCase):
    """A user file of a test's own, in a folder that is taken away again."""

    def setUp(self):
        self.tmp = TMP / f"test_params_owner_{uuid.uuid4().hex[:8]}"
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = self.tmp / "H743_FC.pcbx.yaml"

    def text(self) -> str:
        return self.path.read_bytes().decode("utf-8")


class OwnerFile(AFile):
    def test_a_file_that_is_not_there_is_made_with_the_block_alone(self):
        self.assertEqual(owner.entries(self.path), {})
        self.assertIsNone(owner.set_value(self.path, "route.track_width@net=+5V", 0.8))
        self.assertEqual(self.text(), 'parameters:        # values the owner set in place of pcbx\'s own (`pcbx params` shows both)\n'
                                      '  "route.track_width@net=+5V": 0.8\n')
        self.assertEqual(owner.entries(self.path), {"route.track_width@net=+5V": 0.8})
        self.assertEqual(yaml.safe_load(self.text()), {"parameters": {"route.track_width@net=+5V": 0.8}})
        self.assertEqual(sorted(path.name for path in self.tmp.iterdir()), ["H743_FC.pcbx.yaml"])       # no scratch file stays

    def test_the_owner_s_file_keeps_every_other_byte(self):
        for end in ("\n", "\r\n"):
            with self.subTest(line_end=repr(end)):
                before = OWNERS.replace("\n", end)
                self.path.write_bytes(before.encode("utf-8"))
                owner.set_value(self.path, "rules.temperature_rise", 20)
                owner.set_value(self.path, "route.clearance@net=/5V_BEC", 0.3)
                after = self.text()
                self.assertTrue(after.startswith(before))                                   # what was there: byte for byte
                self.assertEqual(after[len(before):],
                                 end + "parameters:        # values the owner set in place of pcbx's own (`pcbx params` shows both)" + end
                                 + "  \"rules.temperature_rise\": 20" + end + "  \"route.clearance@net=/5V_BEC\": 0.3" + end)
                self.assertEqual(after.count("\n"), after.count(end))                       # one kind of line end, the file's own
                read = yaml.safe_load(after)
                self.assertEqual(read["parameters"], {"rules.temperature_rise": 20, "route.clearance@net=/5V_BEC": 0.3})
                self.assertEqual((read["currents"]["/VBAT_PAD"]["amps"], read["manufacturing"]["via_in_pad"]), (3.0, True))
                self.assertEqual(owner.reset_value(self.path, "rules.temperature_rise"), 20)
                self.assertEqual(owner.reset_value(self.path, "route.clearance@net=/5V_BEC"), 0.3)
                self.assertEqual(self.text(), before + end + "parameters:        # values the owner set in place of pcbx's own "
                                                             "(`pcbx params` shows both)" + end)
                self.assertEqual(owner.entries(self.path), {})                              # an empty block is no value

    def test_a_value_changes_on_its_own_line_and_a_new_one_follows_the_last(self):
        block = ("parameters:      # mine\n"
                 "    route.track_width@net=+5V :   0.8     # the regulator's output\n"
                 "    # the next one is for the oscillator\n"
                 "    'route.clearance@net=/OSC_IN': 0.25\n"
                 "\n"
                 "# what follows is v1's\n")
        self.path.write_bytes((block + OWNERS).encode("utf-8"))
        self.assertEqual(owner.set_value(self.path, "route.track_width@net=+5V", 1.2), 0.8)
        self.assertIsNone(owner.set_value(self.path, "route.via_drill@net=+5V", 0.4))
        self.assertEqual(self.text(), "parameters:      # mine\n"
                                      "    route.track_width@net=+5V :   1.2     # the regulator's output\n"
                                      "    # the next one is for the oscillator\n"
                                      "    'route.clearance@net=/OSC_IN': 0.25\n"
                                      "    \"route.via_drill@net=+5V\": 0.4\n"
                                      "\n"
                                      "# what follows is v1's\n" + OWNERS)
        self.assertEqual(owner.entries(self.path), {"route.track_width@net=+5V": 1.2, "route.clearance@net=/OSC_IN": 0.25,
                                                    "route.via_drill@net=+5V": 0.4})
        self.assertEqual(owner.reset_value(self.path, "route.clearance@net=/OSC_IN"), 0.25)
        self.assertNotIn("OSC_IN", self.text())
        self.assertIn("    # the next one is for the oscillator\n", self.text())           # the owner's comment is his
        self.assertEqual(yaml.safe_load(self.text())["currents"]["/5V_BEC"]["amps"], 3.0)

    def test_what_is_not_there_is_not_reset_and_nothing_is_written(self):
        self.assertIsNone(owner.reset_value(self.path, "route.track_width@net=+5V"))
        self.assertFalse(self.path.exists())
        self.path.write_bytes(OWNERS.encode("utf-8"))
        stamp = self.path.stat().st_mtime_ns
        self.assertIsNone(owner.reset_value(self.path, "route.track_width@net=+5V"))
        self.assertEqual((self.text(), self.path.stat().st_mtime_ns), (OWNERS, stamp))

    def test_a_key_is_found_however_it_was_written(self):
        self.path.write_bytes(b'parameters:\n  "route.track_width @ net=+5V, layer=F.Cu": 0.5\n')
        self.assertEqual(owner.entries(self.path), {"route.track_width@layer=F.Cu,net=+5V": 0.5})
        self.assertEqual(owner.set_value(self.path, " route.track_width@layer=F.Cu , net=+5V ", 0.6), 0.5)
        self.assertEqual(self.text(), 'parameters:\n  "route.track_width @ net=+5V, layer=F.Cu": 0.6\n')      # the owner's spelling stays
        context = params.Context(owner=owner.entries(self.path))
        self.assertEqual(context.owner_value("route.track_width", {"net": "+5V", "layer": "F.Cu"}), (True, 0.6))
        self.assertEqual(owner.reset_value(self.path, "route.track_width@net=+5V,layer=F.Cu"), 0.6)
        self.assertEqual(self.text(), "parameters:\n")

    def test_a_truth_value_and_a_text_are_values_too(self):
        owner.set_value(self.path, "area.locked", True)
        owner.set_value(self.path, "area.name@area=ldo", "the regulator: 3.3 V # one")
        self.assertEqual(owner.entries(self.path), {"area.locked": True, "area.name@area=ldo": "the regulator: 3.3 V # one"})
        with self.assertRaises(owner.OwnerFileError):
            owner.set_value(self.path, "area.corners", [1, 2])
        self.assertEqual(len(owner.entries(self.path)), 2)

    def test_an_empty_mapping_on_the_line_becomes_a_block(self):
        self.path.write_bytes(b"schema: 1\nparameters: {}   # nothing yet\nvoltages:\n  +5V: 5.0\n")
        owner.set_value(self.path, "route.clearance@net=+5V", 0.3)
        self.assertEqual(self.text(), 'schema: 1\nparameters:   # nothing yet\n  "route.clearance@net=+5V": 0.3\nvoltages:\n  +5V: 5.0\n')

    def test_what_cannot_be_changed_line_by_line_is_refused_and_the_file_is_left(self):
        cases = {"written on one line": "parameters: {route.clearance@net=+5V: 0.2}\n",
                 "could not be changed line by line": "parameters:\n  route.clearance@net=+5V:\n    0.2\n",
                 "is not valid YAML": "parameters:\n  a.b: [1, 2\n",
                 "must be a mapping": "parameters: [1, 2]\n"}
        for said, text in cases.items():
            with self.subTest(said):
                self.path.write_bytes(text.encode("utf-8"))
                with self.assertRaises(owner.OwnerFileError) as refused:
                    owner.set_value(self.path, "route.clearance@net=+5V", 0.3)
                self.assertIn(said, str(refused.exception))
                self.assertEqual(self.text(), text)
                self.assertIsInstance(refused.exception, params.ParamError)

    def test_the_file_of_a_project_is_the_one_beside_it(self):
        class Project:
            dir, name = self.tmp / "board", "H743_FC"
        self.assertEqual(owner.file_of(Project), self.tmp / "board" / "H743_FC.pcbx.yaml")


class TheSectionsOfV1(AFile):
    """C-605: `currents:` and `manufacturing:` - where v1 reads the owner's current of a net and the minima of a board."""

    CURRENTS_HEAD = "currents:        # the current a net carries, in A: the owner's word, it stands before every estimate of pcbx"
    MINIMA_HEAD = "manufacturing:        # the manufacturing minima of this board: the owner's word in place of the profile's"

    def test_a_file_that_is_not_there_is_made_with_the_block_alone(self):
        self.assertEqual((owner.currents(self.path), owner.minima(self.path)), ({}, {}))
        self.assertIsNone(owner.set_current(self.path, "+5V", 2.5))
        self.assertEqual(self.text(), self.CURRENTS_HEAD + '\n  "+5V": 2.5\n')
        self.assertEqual(owner.currents(self.path), {"+5V": 2.5})
        self.assertIsNone(owner.set_minimum(self.path, "track_mm", 0.15))
        self.assertEqual(self.text(), self.CURRENTS_HEAD + '\n  "+5V": 2.5\n\n' + self.MINIMA_HEAD + "\n  track_mm: 0.15\n")
        self.assertEqual(yaml.safe_load(self.text()), {"currents": {"+5V": 2.5}, "manufacturing": {"track_mm": 0.15}})
        self.assertEqual(owner.entries(self.path), {}, "`parameters:` is another block")
        self.assertEqual(sorted(path.name for path in self.tmp.iterdir()), ["H743_FC.pcbx.yaml"])

    def test_a_current_changes_on_its_own_line_and_the_file_keeps_every_other_byte(self):
        for end in ("\n", "\r\n"):
            with self.subTest(line_end=repr(end)):
                before = OWNERS.replace("\n", end)
                self.path.write_bytes(before.encode("utf-8"))
                was = owner.set_current(self.path, "/5V_BEC", 2.0)
                self.assertEqual(was, {"amps": 3.0, "basis": "user", "source": "LAYOUT_NOTES.md:156"})      # what the owner had written
                old_line = '  /5V_BEC:        {amps: 3.0, basis: user, source: "LAYOUT_NOTES.md:156"}'
                self.assertEqual(self.text(), before.replace(old_line, "  /5V_BEC:        2.0"))            # that line, nothing else
                self.assertIsNone(owner.set_current(self.path, "/Power/10V_RAW", 1.2))                     # a net the block has not
                lines = self.text().split(end)
                at = lines.index("  /5V_BEC:        2.0")
                self.assertEqual(lines[at + 1:at + 3], ['  "/Power/10V_RAW": 1.2', "voltages:"])           # behind the block's last line
                read = yaml.safe_load(self.text())
                self.assertEqual(read["currents"], {"/VBAT_PAD": {"amps": 3.0, "basis": "user", "source": "LAYOUT_NOTES.md:156"},
                                                    "/5V_BEC": 2.0, "/Power/10V_RAW": 1.2})
                self.assertEqual((read["voltages"], read["manufacturing"]), ({"+BATT": 25.2}, {"profile": "jlcpcb", "via_in_pad": True}))
                self.assertEqual(owner.reset_current(self.path, "/Power/10V_RAW"), 1.2)
                self.assertEqual(owner.reset_current(self.path, "/VBAT_PAD")["amps"], 3.0)
                self.assertEqual(self.text(), before.replace(old_line, "  /5V_BEC:        2.0").replace(
                    '  /VBAT_PAD:      {amps: 3.0, basis: user, source: "LAYOUT_NOTES.md:156"}' + end, ""))
                self.assertIn("  # a note between two entries" + end, self.text())                          # the owner's comment is his
                self.assertEqual(self.text().count("\n"), self.text().count(end))
                self.assertIsNone(owner.reset_current(self.path, "/VBAT_PAD"), "what is not there is not reset")

    def test_a_minimum_changes_on_its_own_line_with_its_comment(self):
        self.path.write_bytes(OWNERS.encode("utf-8"))
        self.assertIsNone(owner.set_minimum(self.path, "clearance_mm", 0.15))
        self.assertEqual(self.text(), OWNERS + "  clearance_mm: 0.15\n")                                  # at the block's own indentation
        self.assertIs(owner.set_minimum(self.path, "via_in_pad", "tabs"), True)
        self.assertIn('  via_in_pad: "tabs"         # filled and capped vias\n', self.text())              # the line's comment stays
        self.assertEqual(owner.minima(self.path), {"profile": "jlcpcb", "via_in_pad": "tabs", "clearance_mm": 0.15})
        self.assertEqual(owner.reset_minimum(self.path, "clearance_mm"), 0.15)
        self.assertEqual(owner.reset_minimum(self.path, "via_in_pad"), "tabs")
        self.assertEqual(self.text(), OWNERS.replace("  via_in_pad: true         # filled and capped vias\n", ""))
        self.assertIsNone(owner.reset_minimum(self.path, "track_mm"))
        self.assertEqual(yaml.safe_load(self.text())["currents"]["/5V_BEC"]["amps"], 3.0)

    def test_a_current_is_a_number_above_nothing(self):
        self.path.write_bytes(OWNERS.encode("utf-8"))
        for wrong in (0, -1.5, "2", True, None, float("nan"), [2]):
            with self.subTest(amps=wrong):
                with self.assertRaises(owner.OwnerFileError) as refused:
                    owner.set_current(self.path, "/5V_BEC", wrong)
                self.assertIn("a current is a number above 0 A", str(refused.exception))
        with self.assertRaises(owner.OwnerFileError):
            owner.set_current(self.path, "  ", 1.0)
        with self.assertRaises(owner.OwnerFileError):
            owner.set_minimum(self.path, "track_mm", [0.1])
        self.assertEqual(self.text(), OWNERS)

    def test_an_entry_over_several_lines_is_not_touched_and_a_new_one_stands_beside_it(self):
        text = ("currents:\n"
                "  +5V:\n"
                "    amps: 2.0\n"
                "    source: measured on the bench\n"
                "  # the battery\n"
                "  '+BATT': 24.7\n"
                "voltages:\n"
                "  +5V: 5.0\n")
        self.path.write_bytes(text.encode("utf-8"))
        with self.assertRaises(owner.OwnerFileError) as refused:
            owner.set_current(self.path, "+5V", 3.0)
        self.assertIn("could not be changed line by line", str(refused.exception))
        self.assertIn("change `+5V` in it by hand", str(refused.exception))
        with self.assertRaises(owner.OwnerFileError):
            owner.reset_current(self.path, "+5V")
        self.assertEqual(self.text(), text)
        self.assertEqual(owner.set_current(self.path, "+BATT", 30), 24.7)                # the entry on one line changes, quotes kept
        self.assertIsNone(owner.set_current(self.path, "amps", 1.0))                     # a net named like a word of the nested entry
        self.assertEqual(self.text(), text.replace("'+BATT': 24.7", "'+BATT': 30").replace("voltages:", '  "amps": 1.0\nvoltages:'))
        self.assertEqual(owner.currents(self.path), {"+5V": {"amps": 2.0, "source": "measured on the bench"}, "+BATT": 30, "amps": 1.0})

    def test_what_cannot_be_changed_line_by_line_is_refused_and_the_file_is_left(self):
        cases = {"`currents:` is written on one line": ("currents: {+5V: 2.0}\n", lambda: owner.set_current(self.path, "+5V", 3.0)),
                 "`manufacturing:` is written on one line": ("manufacturing: {profile: jlcpcb}\n",
                                                             lambda: owner.set_minimum(self.path, "track_mm", 0.2)),
                 "`currents:` must be a mapping": ("currents: [1, 2]\n", lambda: owner.set_current(self.path, "+5V", 3.0)),
                 "is not valid YAML": ("currents:\n  +5V: [1, 2\n", lambda: owner.reset_current(self.path, "+5V"))}
        for said, (text, change) in cases.items():
            with self.subTest(said):
                self.path.write_bytes(text.encode("utf-8"))
                with self.assertRaises(owner.OwnerFileError) as refused:
                    change()
                self.assertIn(said, str(refused.exception))
                self.assertEqual(self.text(), text)

    def test_an_empty_block_of_v1_s_is_never_left_behind(self):
        """v1 lays <stem>.pcbx.yaml over knowledge/boards/<stem>.yaml section by section: `currents:` with nothing under
        it reads as None and would take the knowledge file's currents away - every one of them. `{}` adds nothing."""
        owner.set_current(self.path, "+5V", 2.5)
        owner.set_minimum(self.path, "track_mm", 0.15)
        self.assertEqual(owner.reset_current(self.path, "+5V"), 2.5)
        self.assertEqual(owner.reset_minimum(self.path, "track_mm"), 0.15)
        self.assertEqual(self.text(), self.CURRENTS_HEAD.replace("currents:", "currents: {}") + "\n\n"
                         + self.MINIMA_HEAD.replace("manufacturing:", "manufacturing: {}") + "\n")
        self.assertEqual(yaml.safe_load(self.text()), {"currents": {}, "manufacturing": {}})
        known = {"currents": {"/5V_SYS": 0.8, "/5V_BEC": 3.0}, "manufacturing": {"profile": "jlcpcb", "via_in_pad": True}}
        merged = dict(known)                                                    # pcbx.classify.user_file's own lines
        for key, value in yaml.safe_load(self.text()).items():
            merged[key] = {**merged[key], **value} if isinstance(value, dict) and isinstance(merged.get(key), dict) else value
        self.assertEqual(merged, known, "the knowledge file's sections stand")
        self.assertIsNone(owner.set_current(self.path, "+5V", 3))                # and the block is a block again
        self.assertEqual(self.text(), self.CURRENTS_HEAD + '\n  "+5V": 3\n\n' + self.MINIMA_HEAD.replace("manufacturing:", "manufacturing: {}") + "\n")
        text = "currents:   # mine\n  # measured 2026-11\n  +5V: 2.0\nvoltages:\n  +5V: 5.0\n"
        self.path.write_bytes(text.encode("utf-8"))
        owner.reset_current(self.path, "+5V")
        self.assertEqual(self.text(), "currents: {}   # mine\n  # measured 2026-11\nvoltages:\n  +5V: 5.0\n")     # his comments stay
        self.assertEqual(yaml.safe_load(self.text()), {"currents": {}, "voltages": {"+5V": 5.0}})

    def test_the_three_blocks_live_beside_each_other(self):
        owner.set_value(self.path, "route.clearance@net=+5V", 0.3)
        owner.set_current(self.path, "+5V", 2.5)
        owner.set_minimum(self.path, "via_drill_mm", 0.3)
        owner.set_current(self.path, "Net-(U1-Pad3)", 0.25)
        self.assertEqual(yaml.safe_load(self.text()), {"parameters": {"route.clearance@net=+5V": 0.3},
                                                       "currents": {"+5V": 2.5, "Net-(U1-Pad3)": 0.25},
                                                       "manufacturing": {"via_drill_mm": 0.3}})
        self.assertEqual(owner.reset_value(self.path, "route.clearance@net=+5V"), 0.3)
        self.assertEqual((owner.entries(self.path), owner.currents(self.path)), ({}, {"+5V": 2.5, "Net-(U1-Pad3)": 0.25}))


if __name__ == "__main__":
    unittest.main()
