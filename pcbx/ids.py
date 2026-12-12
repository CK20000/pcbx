"""
pcbx.ids - THE IDS OF A BOARD FILE: whose they are, and a reading of a board WITH ITS IDS APART (task A-120; rule 2.7:
the same input, the same output).

WHOSE IDS. Every item of a .kicad_pcb carries a uuid (an older file: a tstamp). Three hands write them:
  * the user's file has its own - pcbx never touches one;
  * pcbx gives a new track, via or zone an id that is DERIVED, never drawn at random: after
    pcbx.board.Board.seed_uuids the n-th new item's id depends on the sha256 of the loaded file, the seed and n;
  * KiCad gives what IT adds an id drawn AT RANDOM. KiCad 9 gives a footprint the properties it lacks - a board saved
    by KiCad 7 has no "Datasheet" and no "Description" - whenever it writes that board: after a fill
    (pcbx.kicad.refill_zones), after its own moves (pcbx.kicad.apply_placement).
A flow that loads a file KiCad wrote inherits those random ids, and its own derived ids hang on them through the
file's sha256: two runs of one input end with other bytes - in uuid lines only. v1's route stage met it first (task
B-333: public_rp2040_minimal.route, 68 lines of the fill and every track and via of the result), the area proof next
(CHECKER-2, 2026-12-08: rp2040_memory and tight_rp2040_mcu - the same 68 lines of 34 footprints, and every segment
and via a round laid).

`own(written, loaded= | known=)` - THE MEND, on a file of the flow's OWN (never the user's): a footprint property
whose id the board KiCad was given does not hold gets sha256("pcbx property:<the footprint's own id>:<the property's
name>"), shaped as a uuid. These are B-333's words to the letter (pcbx.route.run._own_identities): ONE board, ONE id
for a property, whichever stage meets it first. An id KiCad made up for anything else is counted and LEFT as it is:
where one is left the bytes of the result do not repeat, and the caller says so.

`apart(text)` - THE CANONICAL READING of a board with its ids apart: every id is replaced by the number of its first
appearance. Two boards that differ only in WHAT their ids are read the same; two boards that differ in anything else
- a coordinate, a net, the order of two items, which items share an id - do not. `same(a, b)`, `sha256_apart(path)`,
`compare(a, b)` and the command

    python -m pcbx.ids <a.kicad_pcb> <b.kicad_pcb>

(ONE JSON document, no clock; exit 0: the same bytes, or the same reading with the ids apart; 1: another board) are
for the proofs, the checkers and bench/auto.py wherever a result is held against another "byte for byte" (rule
2.12) and ids of KiCad's own may stand in it.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import uuid as uuid_module
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Set

from . import sexpr

# an id as KiCad writes it: 8-4-4-4-12 hexadecimal digits
ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
# ... where it NAMES an item: (uuid "...") - an older file: (tstamp ...)
ID_OF_AN_ITEM = re.compile(r'\((?:uuid|tstamp)\s+"?(' + ID.pattern + r')"?\s*\)')
PROPERTY_WORDS = "pcbx property"          # the first words of a derived property id: B-333's, never to be changed -
#                                           every result of an old-format board hangs on them


def of_items(text: str) -> Set[str]:
    """The ids that name an item in a board's text - (uuid ...) and (tstamp ...) - in lower case."""
    return {found.lower() for found in ID_OF_AN_ITEM.findall(text)}


def derived(footprint_id: str, name: str, again: int = 0) -> str:
    """THE ID OF A PROPERTY KiCad ADDED: sha256("pcbx property:<the footprint's own id>:<the property's name>"), its
    first 16 bytes shaped as a uuid. `again`: one name twice in one footprint (KiCad allows none; held all the same)
    - ":<again>" is added to the words."""
    words = f"{PROPERTY_WORDS}:{footprint_id}:{name}" + (f":{again}" if again else "")
    return str(uuid_module.UUID(bytes=hashlib.sha256(words.encode("utf-8")).digest()[:16], version=4))


def own(written, loaded=None, known: Optional[Iterable[str]] = None, say: Optional[Callable[[str], None]] = None) -> dict:
    """WHAT KiCad ADDED WHEN IT WROTE `written` GETS AN ID OF ITS OWN. `written`: a board file KiCad wrote for this
    flow - the flow's OWN copy, never the user's file. What KiCad was GIVEN to write it is named once, either way:
    `loaded` - the file it loaded - or `known` - the ids of the board it was handed (`of_items(board.dumps())` where
    pcbx staged the board itself: pcbx.board.Board.save). Copper a flow laid before stands in what KiCad was given
    and is no addition of KiCad.
    A footprint property whose id is not known gets `derived(<the footprint's own id>, <its name>)` (a footprint
    keeps its id: KiCad writes a tstamp of the input as the uuid). An id that is not known and is no footprint
    property is counted and left. Where KiCad added nothing the file is NOT written: its bytes, and every id that
    hangs on them, are what they were. Once more on the same file changes nothing.
    `say`: gets ONE line when something was derived or left.
    -> {"derived": n, "left": n}"""
    written = Path(written)
    if known is None:
        if loaded is None:
            raise ValueError("pcbx.ids.own: name what KiCad was given - `loaded` (the file) or `known` (its ids)")
        known = of_items(Path(loaded).read_text(encoding="utf-8", errors="replace"))
    held = {str(found).lower() for found in known}
    if of_items(written.read_text(encoding="utf-8", errors="replace")) <= held:
        return {"derived": 0, "left": 0}                      # (two readings of text: no tree is built for a board of today)
    document = sexpr.load(written)
    made: Set[str] = set()
    for footprint in document.root.children("footprint"):
        footprint_id = str(footprint.value("uuid") or footprint.value("tstamp") or "")
        for entry in footprint.children("property"):
            holder = entry.child("uuid")
            if holder is None or str(holder.value() or "").lower() in held:
                continue
            name, again = str(entry.value() or ""), 0
            while True:
                found = derived(footprint_id, name, again)
                if found not in held and found not in made:
                    break
                again += 1
            holder.set_atoms(sexpr.Q(found))
            made.add(found)
    left = sum(1 for holder in document.root.walk("uuid")
               if str(holder.value() or "").lower() not in held and str(holder.value() or "") not in made)
    if made:
        sexpr.dump(document, written)
    if say is not None and (made or left):
        said = (f"KiCad added {len(made)} footprint propert{'y' if len(made) == 1 else 'ies'} when it wrote the board (the "
                f"board it was given has none of them): each got an id derived from its footprint and its name, on this "
                f"flow's own copy" if made else "")
        if left:
            said += ("; " if said else "") + (f"{left} more id(s) of KiCad's file are not in the board it was given and are "
                                              f"no footprint property - left as they are (where KiCad made them up, the "
                                              f"bytes of this result do not repeat: hold it against another with its ids "
                                              f"apart, pcbx.ids.same)")
        say(said)
    return {"derived": len(made), "left": left}


def apart(text: str) -> str:
    """THE CANONICAL READING OF A BOARD WITH ITS IDS APART: every id in the text - wherever it stands: naming an item,
    in a group's member list, in a sheet path - is replaced by "id:<n>", n the number of its first appearance. What
    two boards' ids ARE does not show in it; everything else does, and so does which places share one id."""
    numbers: Dict[str, int] = {}

    def number(match) -> str:
        return f"id:{numbers.setdefault(match.group(0).lower(), len(numbers) + 1)}"

    return ID.sub(number, text)


def _text(path) -> str:
    return Path(path).read_bytes().decode("utf-8", errors="replace")


def sha256_apart(path) -> str:
    """The sha256 of a board file's canonical reading (`apart`): the same for two files that differ only in what
    their ids are."""
    return hashlib.sha256(apart(_text(path)).encode("utf-8")).hexdigest()


def same(first, second) -> bool:
    """Are two board files the same - byte for byte, or with their ids apart?"""
    one, other = Path(first).read_bytes(), Path(second).read_bytes()
    return one == other or apart(one.decode("utf-8", errors="replace")) == apart(other.decode("utf-8", errors="replace"))


def compare(first, second) -> dict:
    """Two board files held against each other -> {"same_bytes", "same_ids_apart", "sha256": [a, b], "sha256_apart":
    [a, b], "ids": [how many different ids each holds], "lines_that_differ": n (in the files as they are; None where
    their line counts differ), "first_difference": None | {"line", "first", "second"} - the first line of the
    CANONICAL readings that differs, cut to 200 characters}. No clock, no path: the same for the same two files."""
    one, other = Path(first).read_bytes(), Path(second).read_bytes()
    texts = [one.decode("utf-8", errors="replace"), other.decode("utf-8", errors="replace")]
    readings = [apart(text) for text in texts]
    lines = [text.splitlines() for text in texts]
    difference = None
    if readings[0] != readings[1]:
        rows = [reading.splitlines() for reading in readings]
        for number in range(max(len(rows[0]), len(rows[1]))):
            here = rows[0][number] if number < len(rows[0]) else None
            there = rows[1][number] if number < len(rows[1]) else None
            if here != there:
                difference = {"line": number + 1, "first": None if here is None else here[:200],
                              "second": None if there is None else there[:200]}
                break
    return {
        "same_bytes": one == other,
        "same_ids_apart": readings[0] == readings[1],
        "sha256": [hashlib.sha256(one).hexdigest(), hashlib.sha256(other).hexdigest()],
        "sha256_apart": [hashlib.sha256(reading.encode("utf-8")).hexdigest() for reading in readings],
        "ids": [len({found.lower() for found in ID.findall(text)}) for text in texts],
        "lines_that_differ": (sum(1 for here, there in zip(lines[0], lines[1]) if here != there)
                              if len(lines[0]) == len(lines[1]) else None),
        "first_difference": difference,
    }


def main(argv: Optional[List[str]] = None) -> int:
    """python -m pcbx.ids <a> <b>: `compare` as ONE JSON document. Exit 0: the same (bytes, or with the ids apart);
    1: another board; 2: the call is not two files."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if len(arguments) != 2 or not all(Path(argument).is_file() for argument in arguments):
        print(json.dumps({"errors": [{"code": "usage", "message": "python -m pcbx.ids <a.kicad_pcb> <b.kicad_pcb>: two "
                                                                   "board files that exist"}]}))
        return 2
    told = compare(arguments[0], arguments[1])
    print(json.dumps(told, indent=1))
    return 0 if told["same_ids_apart"] else 1


if __name__ == "__main__":
    sys.exit(main())
