"""
C-745 - THE CHAIN OF PROOFS in the areas dialog: the model pcbx/plugin/pcbx_kicad/area_chain.py (no KiCad, no wx).

The owner's F1: the board is a SET of proven areas, and the board-level job connects them - so every proof must
stand on the board the proof before it wrote. The chain says which board that is.

  * nothing accepted: the working board is the saved board, and the text says so;
  * a proof that held is accepted: its board is the working board, the next area is proven on it, and the chain
    remembers on which board each area was proven;
  * a proof that did not hold changes NOTHING of what was accepted - it is remembered for the list alone, with the
    engine's sentence; once the area is accepted that note is gone;
  * an area is accepted once; a proof that names no board is not accepted;
  * `Take the last area back` forgets the last step alone: the working board is the one before it - down to the
    saved board; taking back from an empty chain does nothing;
  * the list's words for an area: PROVEN, accepted (its place) / NOT PROVEN and why / routed, WAITS FOR VIAS / not yet
    tried / taken back; the chain in full, with what `Take the last area back` would return to;
  * the saved board is never a board of a step: no step writes it;
  * C-746, `Keep this copy anyway`: the copy of a proof that did NOT hold is the working board on the owner's word -
    its area is kept, NOT proven, and no accepted area; what was accepted is untouched; the next area is proven on
    the kept copy; taking it back says again what its proof said; `keepable` reads off the proof's document that
    it is not accepted and wrote a board all the same;
  * WHICH PROOF IS ACCEPTED is read off the proof's own document by pcbx_kicad.areas' readers (class TheProofsDocument,
    on the engine's own documents of fixtures/c/area_prove_documents.json): a proof that held and is sound - or says
    nothing of soundness, a document of before D-079 - is accepted; one that is not proven, waits for vias, is refused
    by KiCad's check, is not sound as a giant IC or names no board is not, and `tried` says each in a few words whose
    figures are the counts of the document's own rows.
NOT HERE: the dialog's use of the chain (which board `Prove the area` and `Place in the area` are asked for, the
button `Take the last area back`) - the window's cases, in KiCad's Python.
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
SAVED = "C:\\boards\\demo.kicad_pcb"
BUCK = "C:\\boards\\pcbx_out\\area_prove_buck_1\\demo.kicad_pcb"
MCU = "C:\\boards\\pcbx_out\\area_prove_mcu_2\\demo.kicad_pcb"
LDO = "C:\\boards\\pcbx_out\\area_prove_ldo_3\\demo.kicad_pcb"
PROOFS = json.loads((Path(__file__).resolve().parent / "fixtures" / "c" / "area_prove_documents.json").read_text(encoding="utf-8"))


def load_plugin(*names):
    """Modules of the plugin package by their files, under a package of the test's own (the real package registers
    its action when it is imported and needs KiCad's pcbnew and wx)."""
    package_name = f"pcbx_kicad_under_test_{uuid.uuid4().hex[:6]}"
    package = types.ModuleType(package_name)
    package.__path__ = [str(PACKAGE)]
    sys.modules[package_name] = package
    return [importlib.import_module(f"{package_name}.{name}") for name in names]


class TheChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chains = load_plugin("area_chain")[0]

    def test_nothing_accepted_the_working_board_is_the_saved_board(self):
        chain = self.chains.Chain(SAVED)
        self.assertEqual((chain.board(), chain.accepted(), chain.status("buck")), (SAVED, [], ("not_tried", "")))
        self.assertEqual(chain.status_said("buck"), "not yet tried")
        self.assertEqual(chain.lines(), ["No area is accepted yet: the next area is placed and proven on your saved board."])
        self.assertIsNone(chain.take_back())
        self.assertEqual(chain.board(), SAVED)

    def test_a_proof_that_held_hands_its_board_on(self):
        chain = self.chains.Chain(SAVED)
        self.assertTrue(chain.accept("buck", BUCK, "proven"))
        self.assertEqual(chain.board(), BUCK, "the next area is placed and proven on the board this proof wrote")
        self.assertTrue(chain.accept("mcu", MCU))
        self.assertEqual((chain.board(), chain.accepted()), (MCU, ["buck", "mcu"]))
        self.assertEqual([(step["area"], step["on"], step["board"]) for step in chain.steps],
                         [("buck", SAVED, BUCK), ("mcu", BUCK, MCU)], "each area with the board it was proven ON and the one it wrote")
        self.assertEqual((chain.status("buck"), chain.status("mcu")), (("accepted", 1), ("accepted", 2)))
        self.assertEqual(chain.status_said("buck"), "PROVEN, accepted (1 of 2 on the working board)")

    def test_a_proof_that_did_not_hold_changes_nothing_of_what_was_accepted(self):
        chain = self.chains.Chain(SAVED)
        chain.accept("buck", BUCK)
        before = (chain.board(), list(chain.steps))
        chain.note("neck", "not_proven", "2 connections are open: 0.22 mm are missing at 124.4,119.5 on F.Cu")
        chain.note("plane", "waits_for_vias", "2 pads of 1 net have no via yet")
        chain.note("lost", None, "pcbx gave no answer (exit code 4)")
        self.assertEqual((chain.board(), chain.steps), before)
        self.assertEqual(chain.status_said("neck"), "NOT PROVEN: 2 connections are open: 0.22 mm are missing at 124.4,119.5 on F.Cu")
        self.assertEqual(chain.status_said("plane"), "routed, WAITS FOR VIAS: 2 pads of 1 net have no via yet")
        self.assertEqual(chain.status_said("lost"), "pcbx gave no proof: pcbx gave no answer (exit code 4)")
        self.assertTrue(chain.accept("neck", MCU), "proven at last (after a nudge): the note of before is gone")
        self.assertEqual(chain.status("neck"), ("accepted", 2))
        self.assertNotIn("neck", chain.tried)
        chain.note("buck", "not_proven", "a second proof of an area that is accepted")      # an accepted area keeps its place
        self.assertEqual(chain.status("buck"), ("accepted", 1))

    def test_an_area_is_accepted_once_and_never_without_a_board(self):
        chain = self.chains.Chain(SAVED)
        self.assertTrue(chain.accept("buck", BUCK))
        self.assertFalse(chain.accept("buck", MCU), "it is on the working board already: take it back to prove it again")
        self.assertFalse(chain.accept("mcu", ""), "a proof that names no board hands nothing on")
        self.assertFalse(chain.accept("mcu", None))
        self.assertEqual((chain.board(), chain.accepted()), (BUCK, ["buck"]))

    def test_take_the_last_area_back_returns_to_the_board_before_it(self):
        chain = self.chains.Chain(SAVED)
        for name, board in (("buck", BUCK), ("mcu", MCU), ("ldo", LDO)):
            chain.accept(name, board)
        went = chain.take_back()
        self.assertEqual((went["area"], went["board"], went["on"]), ("ldo", LDO, MCU))
        self.assertEqual((chain.board(), chain.accepted(), chain.status("ldo")), (MCU, ["buck", "mcu"], ("taken_back", "")))
        self.assertEqual(chain.status_said("ldo"), "taken back (its proof had held)")
        self.assertEqual(chain.working_said(), "the board of mcu")
        self.assertTrue(chain.accept("ldo", LDO), "taken back, it can be proven and accepted again")
        self.assertEqual(chain.status("ldo"), ("accepted", 3))
        chain.take_back()
        chain.take_back()
        self.assertEqual((chain.board(), chain.accepted()), (BUCK, ["buck"]))
        chain.take_back()
        self.assertEqual((chain.board(), chain.accepted(), chain.working_said()), (SAVED, [], "your saved board"))
        self.assertIsNone(chain.take_back())

    def test_the_chain_in_full_and_the_saved_board_is_no_step(self):
        chain = self.chains.Chain(SAVED)
        chain.accept("buck", BUCK)
        self.assertEqual(chain.lines(), [
            "THE WORKING BOARD carries 1 proven area:",
            "  1. buck - proven on your saved board; its proof wrote " + BUCK,
            "The next area is placed and proven on the board of buck; 'Join the areas on a copy' runs on it.",
            "'Take the last area back' forgets buck: the working board is then your saved board.",
            "Your saved board is never written: every board of the chain is a copy in a run folder of its own."])
        chain.accept("mcu", MCU)
        lines = chain.lines()
        self.assertEqual(lines[0], "THE WORKING BOARD carries 2 proven areas:")
        self.assertEqual(lines[2], "  2. mcu - proven on the board of buck; its proof wrote " + MCU)
        self.assertEqual(lines[4], "'Take the last area back' forgets mcu: the working board is then the board of buck.")
        self.assertNotIn(SAVED, [step["board"] for step in chain.steps], "no step writes the saved board")

    def test_a_copy_kept_although_its_proof_did_not_hold_is_the_working_board_and_no_accepted_area(self):
        """C-746: `Keep this copy anyway` - the working board is the copy the proof wrote, its area is kept, NOT
        proven; nothing that was accepted changes; the next area is proven on the kept copy."""
        chain = self.chains.Chain(SAVED)
        chain.accept("buck", BUCK)
        chain.note("mcu", "not_proven", "2 connections or exits are open")
        accepted = [dict(step) for step in chain.steps]
        self.assertTrue(chain.keep("mcu", MCU, "area mcu: NOT PROVEN"))
        self.assertEqual((chain.board(), chain.accepted(), chain.kept(), chain.standing()), (MCU, ["buck"], ["mcu"], ["buck", "mcu"]))
        self.assertEqual(chain.steps[:1], accepted, "what was accepted is as it was")
        self.assertEqual((chain.steps[1]["on"], chain.steps[1]["proven"]), (BUCK, False))
        self.assertEqual((chain.status("mcu"), chain.status("buck")), (("kept", 2), ("accepted", 1)))
        self.assertEqual(chain.status_said("mcu"), "kept, NOT PROVEN (2 of 2 on the working board)")
        self.assertEqual(chain.status_said("buck"), "PROVEN, accepted (1 of 2 on the working board)")
        self.assertFalse(chain.keep("mcu", LDO), "it stands in the chain already")
        self.assertFalse(chain.accept("mcu", LDO), "... and is not accepted beside its kept copy: take it back first")
        self.assertFalse(chain.keep("ldo", ""), "a proof that names no board leaves nothing to keep")
        chain.note("mcu", "not_proven", "a later proof of a kept area")                 # a kept area keeps its place
        self.assertEqual(chain.status("mcu"), ("kept", 2))
        self.assertTrue(chain.accept("ldo", LDO), "the next area is proven on the kept copy")
        self.assertEqual((chain.steps[2]["on"], chain.board(), chain.accepted()), (MCU, LDO, ["buck", "ldo"]))

    def test_the_chain_in_full_names_a_kept_copy_and_taking_it_back_says_again_what_its_proof_said(self):
        chain = self.chains.Chain(SAVED)
        chain.accept("buck", BUCK)
        chain.note("mcu", "not_proven", "2 connections or exits are open")
        chain.keep("mcu", MCU)
        self.assertEqual(chain.lines(), [
            "THE WORKING BOARD carries 1 proven area and 1 copy kept although the proof did not hold:",
            "  1. buck - proven on your saved board; its proof wrote " + BUCK,
            "  2. mcu - KEPT, NOT PROVEN, on the board of buck; its proof wrote " + MCU,
            "The next area is placed and proven on the board of mcu; 'Join the areas on a copy' runs on it.",
            "At the join a kept area is open ground, no giant IC: what its proof laid goes on as ways out, or is taken off.",
            "'Take the last area back' forgets mcu: the working board is then the board of buck.",
            "Your saved board is never written: every board of the chain is a copy in a run folder of its own."])
        went = chain.take_back()
        self.assertEqual((went["area"], went["proven"], went["board"], went["on"]), ("mcu", False, MCU, BUCK))
        self.assertEqual((chain.board(), chain.kept(), chain.accepted()), (BUCK, [], ["buck"]))
        self.assertEqual(chain.status_said("mcu"), "NOT PROVEN: 2 connections or exits are open", "its row says again what its proof said")
        only = self.chains.Chain(SAVED)
        only.keep("mcu", MCU)                                                         # kept without a note of its proof
        self.assertEqual(only.lines()[0], "THE WORKING BOARD carries 0 proven areas and 1 copy kept although the proof did not hold:")
        only.take_back()
        self.assertEqual((only.board(), only.status("mcu")), (SAVED, ("not_proven", "")))


class TheProofsDocument(unittest.TestCase):
    """`accepts` and `tried` on the engine's own documents of `pcbx area prove` (the fixture of C-603), read by
    pcbx_kicad.areas' own readers - the chain reckons nothing of its own."""

    @classmethod
    def setUpClass(cls):
        cls.launcher, cls.values, cls.areas, cls.chains = load_plugin("launcher", "board_values", "areas", "area_chain")

    def answer(self, name, exit_code=None, **changed):
        said = PROOFS[name]
        document = {"ok": said["exit_code"] == 0, "command": "area prove", "version": "0.1.0", "exit_code": said["exit_code"],
                    "result": dict(said["result"], **changed), "warnings": said["warnings"], "errors": said["errors"]}
        return self.values.Answer(document, exit_code=said["exit_code"] if exit_code is None else exit_code)

    def test_a_proof_that_held_and_is_sound_is_accepted(self):
        for name in ("proven", "grown", "nudged"):
            with self.subTest(document=name):
                self.assertNotIn("sound", PROOFS[name]["result"], "a document of before D-079: it says nothing of soundness")
                self.assertTrue(self.chains.accepts(self.answer(name), self.areas))
        self.assertTrue(self.chains.accepts(self.answer("proven", sound=True, shut_in=[]), self.areas))

    def test_a_proof_that_does_not_hold_is_not_accepted_and_says_why_in_the_documents_own_counts(self):
        for name in ("not_proven", "not_proven_no_grow", "not_proven_refused"):
            with self.subTest(document=name):
                answer = self.answer(name)
                self.assertFalse(self.chains.accepts(answer, self.areas))
                rows = len(self.areas.failing_rows(answer))
                self.assertEqual(self.chains.tried(answer, self.areas),
                                 ("not_proven", str(rows) + (" connection or exit is" if rows == 1 else " connections or exits are") + " open"))
        self.assertEqual(self.chains.tried(self.answer("not_proven_no_grow"), self.areas), ("not_proven", "1 connection or exit is open"))
        self.assertEqual(self.chains.tried(self.answer("not_proven"), self.areas), ("not_proven", "5 connections or exits are open"))

    def test_an_area_that_waits_for_vias_is_refused_by_kicad_or_is_not_sound_is_not_accepted(self):
        waits = self.answer("proven", exit_code=1, state="waits_for_vias", waits=[
            {"net": "GND", "pads": ["C6.2", "U2.3"], "of": 3, "why": "it lives on the ground plane In1.Cu"}])
        self.assertFalse(self.chains.accepts(waits, self.areas))
        self.assertEqual(self.chains.tried(waits, self.areas), ("waits_for_vias", "2 pads of 1 net have no via yet"))
        refused = self.answer("proven", exit_code=3, drc={"asked": True, "ok": False, "added": {"clearance": [0, 2]}})
        self.assertFalse(self.chains.accepts(refused, self.areas))
        self.assertEqual(self.chains.tried(refused, self.areas), ("refused", "KiCad's check names errors the board did not have"))
        shut = [{"pad": "R5.2", "net": "GND", "part": "R5"}, {"pad": "C9.1", "net": "/FB", "part": "C9"}]
        guests = self.answer("proven", sound=False, shut_in=shut)                    # proven for its own parts, exit 0 (D-079)
        self.assertTrue(self.areas.proven(guests), "the engine's state is `proven` and its exit code 0")
        self.assertFalse(self.chains.accepts(guests, self.areas), "an area that is not sound is not locked: no giant IC")
        self.assertEqual(self.chains.tried(guests, self.areas),
                         ("not_sound", "NOT SOUND as a giant IC: 2 guest pads shut in (R5.2, C9.1)"))
        chain = self.chains.Chain(SAVED)
        chain.note("crowded", *self.chains.tried(guests, self.areas))
        self.assertEqual(chain.status_said("crowded"),
                         "PROVEN FOR ITS OWN PARTS, NOT ACCEPTED: NOT SOUND as a giant IC: 2 guest pads shut in (R5.2, C9.1)")

    def test_a_proof_without_a_board_or_without_an_answer_is_not_accepted(self):
        nowhere = self.answer("proven", board="", out="")
        self.assertFalse(self.chains.accepts(nowhere, self.areas))
        self.assertEqual(self.chains.tried(nowhere, self.areas), ("failed", "its document names no board"))
        silent = self.values.Answer(said="pcbx gave no answer (exit code 4): ValueError: boom")
        self.assertFalse(self.chains.accepts(silent, self.areas))
        self.assertEqual(self.chains.tried(silent, self.areas), ("failed", "pcbx gave no answer (exit code 4): ValueError: boom"))
        self.assertEqual(self.chains.tried(None, self.areas), ("failed", "it gave no reason"))
        self.assertFalse(self.chains.accepts(None, self.areas))
        chain = self.chains.Chain(SAVED)
        chain.note("lost", *self.chains.tried(silent, self.areas))
        self.assertEqual(chain.status_said("lost"), "pcbx gave no proof: pcbx gave no answer (exit code 4): ValueError: boom")

    def test_the_copy_of_a_proof_that_did_not_hold_can_be_kept_where_it_names_its_board(self):
        """C-746: `keepable` - the proof is NOT accepted and wrote a board all the same; a proof that held is accepted,
        not kept; without a board or without an answer there is nothing to keep."""
        for name in ("not_proven", "not_proven_no_grow", "not_proven_refused"):
            with self.subTest(document=name):
                self.assertTrue(self.chains.keepable(self.answer(name), self.areas))
        waits = self.answer("proven", exit_code=1, state="waits_for_vias", waits=[
            {"net": "GND", "pads": ["C6.2", "U2.3"], "of": 3, "why": "it lives on the ground plane In1.Cu"}])
        self.assertTrue(self.chains.keepable(waits, self.areas), "routed, waiting for vias: its copy can be kept as it is")
        guests = self.answer("proven", sound=False, shut_in=[{"pad": "R5.2", "net": "GND", "part": "R5"}])
        self.assertTrue(self.chains.keepable(guests, self.areas), "not sound as a giant IC: no accepted area, but a copy to keep")
        for name in ("proven", "grown", "nudged"):
            self.assertFalse(self.chains.keepable(self.answer(name), self.areas), "a proof that held is accepted, not kept")
        self.assertFalse(self.chains.keepable(self.answer("not_proven", board="", out=""), self.areas))
        self.assertFalse(self.chains.keepable(self.values.Answer(said="pcbx gave no answer (exit code 4)"), self.areas))
        self.assertFalse(self.chains.keepable(None, self.areas))


if __name__ == "__main__":
    unittest.main()
