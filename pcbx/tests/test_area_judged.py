"""
WHAT THE GATE'S VERDICT MEANS FOR THE PROOF OF AN AREA (pcbx.area.judged, task A-116; decisions D-063, D-064).
Without KiCad and without the judge: verdicts made up in the gate's own form (pcbx.checker.gate `fail`: a break is
{"rule", "detail", "findings", "items": [every finding's text], "nets", "uuids", "parts", "squeezed"}).

  * a VIA COUNT of HR-PWR-01 (c) is PUT OFF to the board job and named: {rule, what: 'via_count', net, at, vias, amps,
    needs, owes, why} - `owes` is what the whole board still owes that piece of pour (D-064); it is no break and no
    failing row, and the proof stands;
  * every other finding on the proof's copper is a BREAK: the proof gets one failing row a net and rule, reason
    `refused_by_the_gate`, with the judge's own sentence; a finding that names no net gets one row all the same;
  * one break of HR-PWR-01 with a via count AND a track too narrow: the count is put off, the track is the break,
    and each net is named with what is its own;
  * HR-OUT-03 is set apart (KiCad's DRC per type is the proof's own comparison, D-039) and breaks nothing here;
  * the nets with a current that leave the area are named `judged_again_on_the_board`, once each, in a fixed order;
  * a judge that lists no findings (kind "drc only") keeps its one sentence, and nothing is read out of it;
  * THE GATE'S OWN ROWS (K-024: `rows` beside `items`, one a finding with what THAT finding blames) are read where
    a break carries them: a row of kind "vias" is the count that is put off, with the numbers the row has; the
    break that is left names the nets, the copper and the parts of ITS findings only; a "vias" row without its
    numbers is read by its sentence;
  * THE SENTENCE of the via count is the CHECKER's: it is pinned here to his code, letter by letter - a change of
    it fails this test, not silently the proof.
"""
import inspect
import unittest

from pcbx.area import judged

COUNT = "+BATT at (101.25, 87.50): 6 via(s) of 0.3 mm drill for 24.7 A (the pads of U8 on one side), 16 needed"
THIN = "/SW on F.Cu at (99.10, 84.40): 0.250 mm for 3 A (bridge), needs 1.100 mm"       # (a), in the judge's words


def a_break(rule: str, items, nets=(), uuids=(), parts=()) -> dict:
    items = list(items)
    return {"rule": rule, "detail": f"{len(items)} finding(s): " + "; ".join(items[:3]), "findings": len(items),
            "items": items, "items_capped": False, "nets": sorted(nets), "uuids": sorted(uuids), "parts": sorted(parts),
            "squeezed": []}


def a_verdict(*breaks, inherited=()) -> dict:
    return {"ok": not breaks, "breaks": list(breaks), "inherited": list(inherited), "new_open_nets": [],
            "kind": "gate", "by": "pcbx.checker.gate", "covers": None, "complete": None}


class TestAViaCountIsPutOff(unittest.TestCase):
    def test_it_is_named_with_what_the_board_still_owes_and_breaks_nothing(self):
        told = judged.read(a_verdict(a_break("HR-PWR-01", [COUNT], nets=["+BATT"], uuids=["v1", "v2"])))
        self.assertEqual((told["asked"], told["ok"], told["breaks"]), (True, True, []))
        self.assertEqual(told["put_off"], [{"rule": "HR-PWR-01", "what": "via_count", "net": "+BATT", "at": [101.25, 87.5],
                                            "vias": 6, "amps": 24.7, "needs": 16, "owes": 10,
                                            "why": "the pads of U8 on one side"}])
        self.assertEqual(judged.failing(told), [])
        self.assertEqual((told["kind"], told["by"], told["set_apart"], told["inherited"]), ("gate", "pcbx.checker.gate", [], 0))

    def test_only_a_count_of_hr_pwr_01_is_read_as_one(self):
        self.assertIsNone(judged.via_count("HR-MFG-02", COUNT))
        self.assertIsNone(judged.via_count("HR-PWR-01", THIN))
        row = judged.via_count("HR-PWR-01", "/a net at (x) at (-3.00, 0.50): 16 via(s) of 0.25 mm drill for 1e+02 A (w (x), y), 16 needed")
        self.assertEqual((row["net"], row["at"], row["vias"], row["needs"], row["owes"], row["amps"], row["why"]),
                         ("/a net at (x)", [-3.0, 0.5], 16, 16, 0, 100.0, "w (x), y"))

    def test_the_rows_stand_in_a_fixed_order(self):
        other = COUNT.replace("+BATT", "+3V3").replace("16 needed", "9 needed")
        nearer = COUNT.replace("(101.25, 87.50)", "(90.00, 87.50)")
        first = judged.read(a_verdict(a_break("HR-PWR-01", [COUNT, other, nearer], nets=["+3V3", "+BATT"])))
        turned = judged.read(a_verdict(a_break("HR-PWR-01", [nearer, other, COUNT], nets=["+3V3", "+BATT"])))
        self.assertEqual(first["put_off"], turned["put_off"])
        self.assertEqual([(row["net"], row["at"][0], row["owes"]) for row in first["put_off"]],
                         [("+3V3", 101.25, 3), ("+BATT", 90.0, 10), ("+BATT", 101.25, 10)])


class TestABreakOnTheProofsCopper(unittest.TestCase):
    def test_the_proof_gets_a_failing_row_that_names_the_rule(self):
        told = judged.read(a_verdict(a_break("HR-PWR-01", [THIN], nets=["/SW"], uuids=["t1"])))
        self.assertEqual((told["ok"], told["put_off"]), (False, []))
        self.assertEqual(told["breaks"], [{"rule": "HR-PWR-01", "items": [THIN], "nets": ["/SW"], "uuids": ["t1"], "parts": []}])
        self.assertEqual(judged.failing(told),
                         [{"net": "/SW", "ends": [], "reason": "refused_by_the_gate", "said": f"HR-PWR-01: {THIN}",
                           "cut": {"between": ["rule:HR-PWR-01"], "room_mm": None, "needed_mm": None, "layer": None, "at": None},
                           "hemmed_by": ["rule:HR-PWR-01"], "tried": []}])

    def test_a_count_and_a_narrow_track_in_one_break_are_told_apart(self):
        told = judged.read(a_verdict(a_break("HR-PWR-01", [COUNT, THIN], nets=["+BATT", "/SW"], uuids=["t1", "v1"])))
        self.assertEqual([row["net"] for row in told["put_off"]], ["+BATT"])
        self.assertEqual([(entry["rule"], entry["items"], entry["nets"]) for entry in told["breaks"]],
                         [("HR-PWR-01", [THIN], ["/SW"])])
        self.assertEqual([row["net"] for row in judged.failing(told)], ["/SW"])
        # a net with a count AND a track too narrow is named for its track
        thin_too = THIN.replace("/SW", "+BATT")
        both = judged.read(a_verdict(a_break("HR-PWR-01", [COUNT, thin_too], nets=["+BATT"])))
        self.assertEqual(([row["net"] for row in both["put_off"]], both["breaks"][0]["nets"]), (["+BATT"], ["+BATT"]))
        self.assertEqual(judged.failing(both)[0]["said"], f"HR-PWR-01: {thin_too}")

    def test_one_row_a_net_and_rule_with_the_first_sentence_and_how_many_more(self):
        second = THIN.replace("(99.10, 84.40)", "(97.30, 84.00)")
        crystal = "D2.2 of /DP inside the keep-out of the crystal Y1"
        told = judged.read(a_verdict(a_break("HR-PWR-01", [THIN, second], nets=["/SW"]),
                                     a_break("HR-SI-06", [crystal], nets=["/DP"], parts=["D2"]),
                                     a_break("HR-MFG-02", ["a via in a pad of U1"])))
        rows = judged.failing(told)
        self.assertEqual([(row["net"], row["said"]) for row in rows],
                         [("/SW", f"HR-PWR-01: {THIN} (and 1 more)"), ("/DP", f"HR-SI-06: {crystal}"),
                          ("(the gate names none)", "HR-MFG-02: a via in a pad of U1")])
        self.assertEqual(told["breaks"][1]["parts"], ["D2"])


def a_row(text: str, kind=None, nets=(), uuids=(), parts=(), **numbers) -> dict:
    """One entry of a break's `rows` as pcbx.checker.gate writes it since K-024."""
    return dict({"text": text, "kind": kind, "nets": sorted(nets), "uuids": sorted(uuids), "parts": sorted(parts),
                 "squeezed": []}, **numbers)


def with_rows(entry: dict, rows) -> dict:
    return dict(entry, rows=list(rows))


class TestTheGatesOwnRows(unittest.TestCase):
    """K-024: where a break carries `rows`, nobody reads a sentence."""
    NUMBERS = {"at": [101.25, 87.5], "vias": 6, "drill": 0.3, "amps": 24.7, "needs": 16, "why": "the pads of U8 on one side"}

    def test_a_row_of_kind_vias_is_the_count_that_is_put_off(self):
        entry = with_rows(a_break("HR-PWR-01", ["no sentence that the pattern knows"], nets=["+BATT"], uuids=["v1", "v2"]),
                          [a_row("no sentence that the pattern knows", "vias", ["+BATT"], ["v1", "v2"], **self.NUMBERS)])
        told = judged.read(a_verdict(entry))
        self.assertEqual((told["ok"], told["breaks"]), (True, []))
        self.assertEqual(told["put_off"], [{"rule": "HR-PWR-01", "what": "via_count", "net": "+BATT", "at": [101.25, 87.5],
                                            "vias": 6, "amps": 24.7, "needs": 16, "owes": 10,
                                            "why": "the pads of U8 on one side"}])
        self.assertEqual(judged.failing(told), [])

    def test_the_break_that_is_left_blames_what_its_own_findings_blame(self):
        entry = with_rows(a_break("HR-PWR-01", [COUNT, THIN], nets=["+BATT", "/SW"], uuids=["t1", "v1", "v2"], parts=["U8"]),
                          [a_row(COUNT, "vias", ["+BATT"], ["v1", "v2"], ["U8"], **self.NUMBERS),
                           a_row(THIN, "track", ["/SW"], ["t1"])])
        told = judged.read(a_verdict(entry))
        self.assertEqual([row["net"] for row in told["put_off"]], ["+BATT"])
        self.assertEqual(told["breaks"], [{"rule": "HR-PWR-01", "items": [THIN], "nets": ["/SW"], "uuids": ["t1"], "parts": []}])
        self.assertEqual([(row["net"], row["said"]) for row in judged.failing(told)], [("/SW", f"HR-PWR-01: {THIN}")])

    def test_a_neck_and_a_rule_with_one_kind_of_finding_are_breaks(self):
        neck = "+5V neck on F.Cu at (12.00, 8.00): 0.200 mm for 2 A, needs 0.600 mm (zone of the input, squeezed by GND)"
        crystal = "D2.2 of /DP inside the keep-out of the crystal Y1"
        told = judged.read(a_verdict(
            with_rows(a_break("HR-PWR-01", [neck], nets=["GND"], uuids=["g1"]), [a_row(neck, "neck", ["GND"], ["g1"])]),
            with_rows(a_break("HR-SI-06", [crystal], nets=["/DP"], parts=["D2"]), [a_row(crystal, None, ["/DP"], [], ["D2"])])))
        self.assertEqual([(entry["rule"], entry["nets"], entry["uuids"], entry["parts"]) for entry in told["breaks"]],
                         [("HR-PWR-01", ["GND"], ["g1"], []), ("HR-SI-06", ["/DP"], [], ["D2"])])
        self.assertEqual(told["put_off"], [])
        self.assertEqual([row["net"] for row in judged.failing(told)], ["GND", "/DP"])

    def test_a_vias_row_without_its_numbers_is_read_by_its_sentence(self):
        entry = with_rows(a_break("HR-PWR-01", [COUNT], nets=["+BATT"]), [a_row(COUNT, "vias", ["+BATT"], ["v1"])])
        told = judged.read(a_verdict(entry))
        self.assertEqual([(row["net"], row["vias"], row["needs"], row["owes"]) for row in told["put_off"]], [("+BATT", 6, 16, 10)])
        # ... and a count of another rule is no count of this list, whatever its kind says
        other = with_rows(a_break("HR-MFG-02", [COUNT], nets=["+BATT"]), [a_row(COUNT, "vias", ["+BATT"], **self.NUMBERS)])
        self.assertEqual((judged.read(a_verdict(other))["put_off"], len(judged.read(a_verdict(other))["breaks"])), ([], 1))

    def test_the_row_keys_are_the_gates_where_the_gate_has_them(self):
        """Pinned to the CHECKER's code once K-024 is in the tree; before it the gate has no `rows` and nothing to pin."""
        from pcbx.checker import gate as checker_gate
        keys = getattr(checker_gate, "ROW_KEYS", None)
        if keys is None:
            self.skipTest("pcbx.checker.gate has no ROW_KEYS yet (K-024 is not in this tree): the sentence is read")
        self.assertEqual(tuple(keys), ("text", "kind", "nets", "uuids", "parts", "squeezed"))
        source = inspect.getsource(checker_gate)
        for word in ('"vias"', '"needs"', '"amps"', '"at"', '"why"'):
            self.assertIn(word, source, word)


class TestWhatIsSetApartAndJudgedAgain(unittest.TestCase):
    def test_kicads_drc_per_type_is_the_proofs_own_comparison(self):
        told = judged.read(a_verdict(a_break("HR-OUT-03", ["track_dangling: 0 -> 3"]), inherited=[{"rule": "HR-SI-02", "detail": "x"}]))
        self.assertEqual((told["ok"], told["breaks"], told["set_apart"], told["inherited"]), (True, [], ["HR-OUT-03"], 1))
        self.assertEqual(judged.failing(told), [])

    def test_the_nets_with_a_current_that_leave_the_area_are_judged_again_on_the_board(self):
        told = judged.read(a_verdict(), leaving=["/SW", "+BATT", "/SW"])
        self.assertEqual(told["judged_again_on_the_board"],
                         [{"net": "+BATT", "why": judged.LOWER_BOUND}, {"net": "/SW", "why": judged.LOWER_BOUND}])
        self.assertEqual(judged.read(a_verdict())["judged_again_on_the_board"], [])
        self.assertIn("lower bound", judged.LOWER_BOUND)

    def test_a_judge_that_lists_no_findings_keeps_its_one_sentence(self):
        only = {"rule": "HR-OUT-02", "detail": "net /SW: new open connection"}
        told = judged.read({"ok": False, "breaks": [only], "kind": "drc only", "by": "pcbx.checker.drc.run"})
        self.assertEqual(told["breaks"], [{"rule": "HR-OUT-02", "items": ["net /SW: new open connection"], "nets": [],
                                           "uuids": [], "parts": []}])
        counted = {"rule": "HR-PWR-01", "detail": "1 conductor(s) too small: " + COUNT}        # never read out of a detail
        self.assertEqual(judged.read({"breaks": [counted]})["put_off"], [])


class TestTheSentenceIsTheCheckers(unittest.TestCase):
    def test_the_words_of_the_via_count_are_those_of_his_code(self):
        from pcbx.checker import gate as checker_gate
        source = inspect.getsource(checker_gate)
        self.assertIn("via(s) of {drill:g} mm drill for {group['amps']:g} A \"", source)
        self.assertIn("f\"({group['why']}), {needed} needed\"", source)
        self.assertEqual(checker_gate._at(101.25, 87.5), "(101.25, 87.50)")
        said = (f"+BATT at {checker_gate._at(101.25, 87.5)}: {6} via(s) of {0.3:g} mm drill for {24.7:g} A "
                f"(the pads of U8 on one side), {16} needed")
        self.assertEqual(said, COUNT)
        self.assertIsNotNone(judged.via_count("HR-PWR-01", said))


if __name__ == "__main__":
    unittest.main()
