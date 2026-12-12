"""
pcbx.route.tabs - how the engine reads `manufacturing: via_in_pad` of the owner's board file, and which pads of a
board are TABS (BUILDER-B, task B-358; the value `tabs` behind the switch L-756 of pcbx.improve).

The owner's word has three values (ACCEPTANCE_NOTES N-029, the coordinator's ruling D-413 of 2026-12-06):

    false / nothing   no via of a run stands with its hole on an SMD pad (HR-MFG-03)
    true              any may (the H743: filled and capped vias)
    tabs              a via of the run may stand in an SMD pad WHEN it is of the pad's own net, the pad's smaller side
                      is at least 3.0 mm and the pad lies to 0.9 in zone fill of its own net - the tabs of power
                      parts on their own pours, where the designer's via fields stand

THE WORD AND THE MEASURE ARE THE CHECKER's, read in one place each (pcbx.checker.checks_misc, K-515): `via_in_pad_of`
says which of the three the mapping holds - a word it does not know is an error of the owner's file, not `true` -
and `tab_pads` names the tabs of a board. The judge's rule, E15's count and the engine cannot drift apart.

    in_pad, in_tabs = read(owner)     the route stage's reader. `owner`: the `manufacturing` mapping of the owner's file
                                      (pcbx.classify.user_file) or None. `tabs` -> (False, improve.on("L-756")): THE
                                      SWITCH IS ASKED ONLY WHERE THE FILE SAYS `tabs`, and off it reads as no via in a
                                      pad - the kept state keeps its boards. `true` -> (True, False); else (False, False).
    in_pad = plain(owner)             a reader that lays no via in a tab whatever the switch says (the placement
                                      stage: a part it moves has no fill round its pads yet): `tabs` -> False, and the
                                      switch is not asked.
    names = pads(board)               {pad name: net} of the SMD pads of `board` that are tabs, asked ONCE a board.
                                      `board`: as KiCad filled it - a pad whose pour has no fill there is no tab. A
                                      name that a pad which is no tab carries too (two pads of one footprint with one
                                      number) is left out: the exact check knows a pad by its name. THE NUMBERS OF
                                      THE MEASURE (3.0 mm, 0.9) ARE THE CHECKER's OWN, as the gate reads them: the
                                      owner's file names the word alone and no number of it is read here (the
                                      coordinator's ruling of 2026-12-06 04:20 - the judge's profile.json carries no
                                      `tab_min_side_mm`, so a number there would be live here and dead for the judge).

WHO USES THE NAMES: pcbx.route.exact (`Exact.tabs`: the hole of a via of the tab's own net over that tab is no
`via_in_pad` problem) and pcbx.route.islands (where a zone's tie may stand). The search's own via sites
(pcbx.route.grid.Fields.via_ok) stay off every SMD pad: only copper proposed straight to the exact check can stand
in a tab.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

SWITCH = "L-756"
WORD = "tabs"


def word(owner: Optional[dict]):
    """False, True or 'tabs': what the owner's `manufacturing` mapping says of a via in a pad (None: nothing, False).
    A word the checker does not know ends the run as an error of its input."""
    if not isinstance(owner, dict):
        return False
    from ..checker import CheckerError, checks_misc
    try:
        return checks_misc.via_in_pad_of(owner)
    except (CheckerError, ValueError) as error:
        from ..run import InputError
        raise InputError(f"the owner's board file, manufacturing: {error}") from error


def plain(owner: Optional[dict]) -> bool:
    """`via_in_pad` for a reader that knows no tabs: true only for the owner's `true`."""
    return word(owner) is True


def read(owner: Optional[dict]) -> Tuple[bool, bool]:
    """(a via may stand in ANY SMD pad, a via may stand in a TAB of its own net) - see the module's text."""
    said = word(owner)
    if said != WORD:
        return said is True, False
    from .. import improve
    return False, bool(improve.on(SWITCH))


def pads(board) -> Dict[str, str]:
    """{pad name: net} of the pads of the filled `board` the checker calls a tab - `tab_pads` WITH ITS OWN NUMBERS, the
    board and nothing else handed to it; a via of that net may stand in it."""
    from ..checker import checks_misc
    found = checks_misc.tab_pads(board)
    tabs = {id(pad) for pad in found}
    names: Dict[str, str] = {}
    for pad in found:
        # the exact check knows a pad by its NAME, and two pads of one footprint may carry one number (CHECKER-V,
        # 2026-12-06): a name is a tab's only when EVERY SMD pad of that name is a tab - else none of them is one here
        same = [other for other in pad.fp.pads if other.smd and other.number == pad.number]
        if pad.net and all(id(other) in tabs for other in same):
            names[pad.name] = pad.net
    return names
