"""
pcbx_kicad.area_chain - THE CHAIN OF PROOFS in the areas dialog (task C-745, F6 x F1): which board the next area is
placed and proven on, which areas are accepted, and what `Take the last area back` returns to.

THE OWNER's F1: `a proven area becomes a giant IC ... the board is then a set of guaranteed-routable areas, and the
board-level job is connecting these giant ICs`. A SET - so the proofs must stand on ONE board. Every proof of
`pcbx area prove` writes a COPY that carries the area's copper, and its area file beside it says the area is locked.
The chain hands that copy on:

    chain = Chain(saved_board)             nothing accepted: the working board is the owner's SAVED board
    chain.board()                          the board the next area is placed and proven on - the board the last
                                           accepted proof wrote, or the saved board
    chain.accept(area_id, board, said)     a proof HELD and wrote `board`: the area is accepted, `board` is the working
                                           board from now on -> True; False (and nothing changes) where it names no
                                           board, or the area is accepted already
    chain.note(area_id, state, said)       a proof that did NOT hold (or waits for vias): remembered for the list -
                                           NOTHING of what was accepted changes, the working board stays
    chain.keep(area_id, board, said)       `Keep this copy anyway` (C-746): the proof did NOT hold and wrote `board` -
                                           the owner goes on from that copy all the same: what the proof laid
                                           stays, the area is KEPT, NOT PROVEN (no giant IC: open ground for the
                                           board-level job) -> True; nothing that was accepted changes
    chain.take_back()                      the last step goes - accepted or kept: the working board is the one before
                                           it -> the step that went, None where the chain is empty; an accepted
                                           area's row says `taken back` until it is proven again, a kept one's says
                                           again what its proof had said
    chain.status(area_id)                  ("accepted", its place in the chain) | ("kept", its place) | (the state
                                           of its last proof, the engine's sentence) | ("not_tried", "")
    chain.status_said(area_id)             that in the list's words; chain.lines() - the chain in full, for the text

WHICH PROOF IS ACCEPTED is asked of the proof's own document, by the readers of pcbx_kicad.areas (handed in: this
module imports nothing of the plugin):

    accepts(answer, areas)                 the proof HELD - every connection laid, KiCad's check adds no error - AND the
                                           area is sound as a giant IC (D-079: no guest pad shut in - an area that is not
                                           sound is not locked, and the board-level job would call it open ground) AND
                                           the document names the board it wrote
    tried(answer, areas)                   a proof that is not accepted, for `note`: (state, the few words of why) -
                                           not_proven (how many connections or exits are open), waits_for_vias (how many
                                           pads of how many nets), refused (KiCad's check), not_sound (the engine's
                                           count of the guest pads), failed (pcbx's own sentence where it gave no proof)
    keepable(answer, areas)                a proof that is NOT accepted and wrote a board all the same (the engine
                                           writes what it could lay also where the proof does not hold): its copy
                                           can be kept

The saved board is NEVER written: every board of the chain is a copy in a run folder of its own, and taking an area
back only forgets a step - the copies stay where they are. The dialog asks pcbx for every placement and every proof;
this module holds no geometry and reckons nothing: it remembers which answer wrote which board.

No wx and no pcbnew here: this module is tested without KiCad.
"""

STATUS_SAID = {"not_tried": "not yet tried", "not_proven": "NOT PROVEN", "waits_for_vias": "routed, WAITS FOR VIAS",
               "refused": "REFUSED", "failed": "pcbx gave no proof", "not_sound": "PROVEN FOR ITS OWN PARTS, NOT ACCEPTED",
               "taken_back": "taken back (its proof had held)"}
NO_PROOF_FOLLOWS = ("No proof follows: this placement does not stand. 'Prove the area' proves the area on the WORKING board "
                    "as it stands - there these parts are NOT placed.")


def accepts(answer, areas):
    """Is this the answer of a proof the chain accepts (see the module text)? `areas`: pcbx_kicad.areas."""
    if not areas.proven(answer) or not areas.result_board(answer):
        return False
    return areas.soundness(answer.result) in ("", "sound")


def tried(answer, areas):
    """A proof that is NOT accepted, in the few words its area's row of the list says of it -> (state, why); see the
    module text. Every figure is the length of a list of the document, as pcbx_kicad.areas counts it."""
    if answer is None or not answer.ok:
        return "failed", (answer.said if answer is not None else "") or "it gave no reason"
    if areas.waits_for_vias(answer):
        rows = areas.waits_rows(answer)
        pads = sum(len(row["pads"]) for row in rows)
        return "waits_for_vias", (str(pads) + (" pad" if pads == 1 else " pads") + " of " + str(len(rows))
                                  + (" net" if len(rows) == 1 else " nets") + (" has" if pads == 1 else " have") + " no via yet")
    if areas.proven(answer):                               # it held for its own parts: no board named, or not sound
        sound = areas.soundness(answer.result)
        return ("not_sound", sound) if sound not in ("", "sound") else ("failed", "its document names no board")
    if answer.result.get("state") == "proven":             # every connection is laid, and KiCad's check names new errors
        return "refused", "KiCad's check names errors the board did not have"
    rows = areas.failing_rows(answer)
    return "not_proven", str(len(rows)) + (" connection or exit is" if len(rows) == 1 else " connections or exits are") + " open"


def keepable(answer, areas):
    """Can the copy of this proof be KEPT although the chain does not accept it (task C-746)? pcbx answered with a
    document that names the board it wrote - the copper the proof could lay is on it. At the board-level job such an
    area is no giant IC: what its proof laid goes on as ways out, or is taken off (the engine's own words)."""
    return bool(answer is not None and answer.ok and areas.result_board(answer) and not accepts(answer, areas))


class Chain(object):
    """See the module text. `saved`: the owner's saved board - the board of an empty chain, never written."""

    def __init__(self, saved):
        self.saved = saved
        self.steps = []                # the steps in their order: {"area", "board", "on", "said", "proven"} - a proof that
        #                                held and was accepted (`proven` True), or a copy kept all the same (False, C-746)
        self.tried = {}                # {area id: (state, said)} - the last proof of an area that did not hold

    def board(self):
        """The board the next area is placed and proven on (and `Join the areas` runs on)."""
        return self.steps[-1]["board"] if self.steps else self.saved

    def accepted(self):
        """The ids of the accepted areas, in the order of the chain."""
        return [step["area"] for step in self.steps if step["proven"]]

    def kept(self):
        """The ids of the areas whose copy was kept although their proof did not hold (C-746)."""
        return [step["area"] for step in self.steps if not step["proven"]]

    def standing(self):
        """The ids of every area that has a step of the chain - accepted or kept -, in its order."""
        return [step["area"] for step in self.steps]

    def accept(self, area_id, board, said=""):
        """A proof of `area_id` HELD and wrote `board` (see the module text). -> was it accepted?"""
        area_id = str(area_id)
        if not board or area_id in self.standing():
            return False
        self.steps.append({"area": area_id, "board": board, "on": self.board(), "said": str(said or ""), "proven": True})
        self.tried.pop(area_id, None)
        return True

    def keep(self, area_id, board, said=""):
        """`Keep this copy anyway` (task C-746): a proof of `area_id` did NOT hold and wrote `board` - the owner goes on
        from that copy: what the proof laid stays on the working board, the area is NOT accepted (no giant IC). What
        was accepted is untouched. -> was it kept? False where it names no board or the area stands in the chain."""
        area_id = str(area_id)
        if not board or area_id in self.standing():
            return False
        self.steps.append({"area": area_id, "board": board, "on": self.board(), "said": str(said or ""), "proven": False,
                           "tried": self.tried.pop(area_id, None)})
        return True

    def note(self, area_id, state, said=""):
        """A proof of `area_id` that did not hold: `state` as its document says it (not_proven, waits_for_vias ...;
        'failed' where pcbx gave no document), `said` the engine's own sentence. Nothing accepted changes."""
        area_id = str(area_id)
        if area_id not in self.standing():
            self.tried[area_id] = (str(state or "failed"), str(said or ""))

    def take_back(self):
        """'Take the last area back': the last step goes - an accepted area, or a kept copy (C-746) -, the working board
        is the one its proof was asked for; an accepted area's row says `taken back` until it is proven again, a kept
        one's says again what its proof had said.
        -> the step that went ({"area", "board", "on", "said", "proven"}), None where the chain is empty."""
        if not self.steps:
            return None
        step = self.steps.pop()
        self.tried[step["area"]] = ("taken_back", "") if step["proven"] else (step.get("tried") or ("not_proven", ""))
        return step

    def status(self, area_id):
        """Where an area of the list stands in the chain (see the module text)."""
        area_id = str(area_id)
        names = self.standing()
        if area_id in names:
            return ("accepted" if area_id in self.accepted() else "kept"), names.index(area_id) + 1
        if area_id in self.tried:
            return self.tried[area_id]
        return "not_tried", ""

    def status_said(self, area_id):
        """An area's place in the chain in the few words its row of the list says right behind its id."""
        state, more = self.status(area_id)
        if state == "accepted":
            return "PROVEN, accepted (" + str(more) + " of " + str(len(self.steps)) + " on the working board)"
        if state == "kept":
            return "kept, NOT PROVEN (" + str(more) + " of " + str(len(self.steps)) + " on the working board)"
        return STATUS_SAID.get(state, str(state)) + (": " + str(more) if more else "")

    def working_said(self):
        """The working board in a few words: 'your saved board', or 'the board of <the area accepted last>'."""
        return "the board of " + self.steps[-1]["area"] if self.steps else "your saved board"

    def lines(self):
        """The chain in full, for the dialog's text: the saved board, then a line a step with the copy its proof wrote -
        an accepted area, or a copy kept although its proof did not hold (C-746); the last one is the working board -
        and what `Take the last area back` would return to."""
        if not self.steps:
            return ["No area is accepted yet: the next area is placed and proven on your saved board."]
        proven, kept = len(self.accepted()), len(self.kept())
        head = "THE WORKING BOARD carries " + str(proven) + (" proven area" if proven == 1 else " proven areas")
        if kept:
            head += " and " + str(kept) + (" copy" if kept == 1 else " copies") + " kept although the proof did not hold"
        lines = [head + ":"]
        for number, step in enumerate(self.steps, 1):
            on = "your saved board" if step["on"] == self.saved else "the board of " + self.steps[number - 2]["area"]
            lines.append("  " + str(number) + ". " + step["area"] + (" - proven on " if step["proven"] else " - KEPT, NOT PROVEN, on ")
                         + on + "; its proof wrote " + str(step["board"]))
        last = self.steps[-1]
        lines.append("The next area is placed and proven on the board of " + last["area"] + "; 'Join the areas on a copy' runs on it.")
        if kept:
            lines.append("At the join a kept area is open ground, no giant IC: what its proof laid goes on as ways out, or is "
                         "taken off.")
        lines.append("'Take the last area back' forgets " + last["area"] + ": the working board is then "
                     + ("your saved board" if last["on"] == self.saved else "the board of " + self.steps[-2]["area"]) + ".")
        lines.append("Your saved board is never written: every board of the chain is a copy in a run folder of its own.")
        return lines
