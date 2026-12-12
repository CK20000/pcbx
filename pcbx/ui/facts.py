"""
pcbx.ui.facts - the health check of a saved board: what pcbx would work on, said in plain words BEFORE a run.

    found = facts.gather(board_path)        # a dict that is JSON as it stands; nothing is written
    found["items"]                          # the findings, the worst first: {"id", "level", "title", "text", "fix"}
    found["project"], found["board"], found["parts"], found["missing"], found["suggest"]

    .venv\\Scripts\\python.exe -m pcbx.ui.facts <board.kicad_pcb>         the same as ONE JSON document

Why it exists (the owner's test of 2026-12-12): a board fresh from "Update PCB from Schematic" has every part inside
the outline that was drawn round the heap; `pcbx place` places only parts that lie OUTSIDE the outline, so it placed
nothing, routed the heap and said nothing. And a symbol whose footprint KiCad could not find was not on the board at
all - nobody said that either. Every such thing is an ITEM here, with what to do about it.

Levels of an item:
    stop   a run cannot give a useful result before this is mended
    warn   a run works, but not on what the user probably means
    info   worth knowing
    ok     as it should be

What is read: the saved board file (pcbx.board), the placement model's own view of it (pcbx.place.model: fixed, movable,
placed), the schematic's netlist through KiCad (pcbx.netlist: parts of the schematic that are not on the board) and the
footprint library tables of this KiCad (to say WHY a part is missing and which library has its footprint).
"""
from __future__ import annotations

import copy
import datetime
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

LEVELS = ("stop", "warn", "info", "ok")
# the reasons of pcbx.place.model for which a part keeps its place only because it LIES on the board: such a part can be
# given a place again; a locked part, a part of the profile, a carrier of the outline, a hole and a drawing cannot
LIFTABLE = ("connector", "switch", "test_point", "antenna", "edge")
# how full a board may be before a run is warned about (ASSUMED): the share of the outline the courtyards cover
FULL_WARN = 0.60
# the share of the outline the courtyards cover on a board that is drawn from a size here (ASSUMED: about a third on
# two copper layers leaves room for the tracks between through-hole parts; more layers carry more of the routing)
FILL_TWO_LAYERS = 0.33
FILL_MORE_LAYERS = 0.45
SIZE_STEP_MM = 5.0             # a suggested size is rounded up to this
SIZE_RATIO = 4.0 / 3.0         # ... and has about this shape (ASSUMED: the usual shape of a small board)
_CACHE: Dict[tuple, Tuple[tuple, dict]] = {}       # (board, with the netlist) -> (the files' stamp, the facts)
_LOCK = threading.Lock()


def _ago(seconds: float) -> str:
    seconds = max(0.0, seconds)
    if seconds < 90:
        return f"{int(seconds)} seconds ago"
    if seconds < 5400:
        return f"{int(round(seconds / 60.0))} minutes ago"
    if seconds < 172800:
        return f"{seconds / 3600.0:.1f} hours ago"
    return f"{int(seconds // 86400)} days ago"


def _named(refs, limit: int = 8) -> str:
    refs = list(refs)
    shown = ", ".join(refs[:limit])
    return shown + (f" and {len(refs) - limit} more" if len(refs) > limit else "")


def _natural(ref: str):
    return [(0, int(piece), "") if piece.isdigit() else (1, 0, piece) for piece in re.findall(r"\d+|\D+", ref or "")]


def _plural(count: int, word: str, many: Optional[str] = None) -> str:
    return f"{count} {word if count == 1 else (many or word + 's')}"


# ------------------------------------------------------------------------------------------- footprint libraries
def _config_folders(version: str) -> List[Path]:
    """Where this KiCad keeps its own tables: <config>/kicad/<major.minor>/."""
    short = ".".join((version or "").split(".")[:2])
    found: List[Path] = []
    home = os.environ.get("KICAD_CONFIG_HOME")
    if home:
        found.append(Path(home))
    if os.name == "nt":
        base = os.environ.get("APPDATA")
        if base and short:
            found.append(Path(base) / "kicad" / short)
    else:
        if short:
            found.append(Path.home() / ".config" / "kicad" / short)
            found.append(Path.home() / "Library" / "Preferences" / "kicad" / short)
    return found


_LIB_ROW = re.compile(r'\(lib\s*\(name\s+("(?:[^"\\]|\\.)*"|[^\s()]+)\)\s*\(type\s+("(?:[^"\\]|\\.)*"|[^\s()]+)\)\s*'
                      r'\(uri\s+("(?:[^"\\]|\\.)*"|[^\s()]+)\)', re.S)


def _bare(word: str) -> str:
    return word[1:-1].replace('\\"', '"') if word.startswith('"') and word.endswith('"') and len(word) >= 2 else word


def _resolve(uri: str, project_dir: Path, share: Optional[Path], major: int) -> Optional[Path]:
    """A table's address as a folder; None where a variable of it is not known here."""
    def value_of(name: str) -> Optional[str]:
        if name == "KIPRJMOD":
            return str(project_dir)
        if name in os.environ:
            return os.environ[name]
        if share is not None and re.fullmatch(r"KICAD\d*_FOOTPRINT_DIR|KISYSMOD", name):
            return str(share / "footprints")
        if share is not None and re.fullmatch(r"KICAD\d*_3DMODEL_DIR", name):
            return str(share / "3dmodels")
        return None

    missing = []

    def put(match):
        value = value_of(match.group(1))
        if value is None:
            missing.append(match.group(1))
            return ""
        return value

    text = re.sub(r"\$\{([^}]+)\}", put, uri)
    if missing:
        return None
    return Path(text)


def footprint_libraries(project_dir, kicad_found=None) -> Dict[str, Path]:
    """The footprint libraries this KiCad knows for this project: {nickname: folder}. The project's own table wins."""
    from .. import kicad
    project_dir = Path(project_dir)
    try:
        installation = kicad_found or kicad.find()
    except Exception:
        installation = None
    share = None
    major = 0
    version = ""
    if installation is not None:
        version, major = installation.version, installation.major
        candidate = installation.cli.parent.parent / "share" / "kicad"
        share = candidate if candidate.is_dir() else None
    libraries: Dict[str, Path] = {}

    def read(table: Path, depth: int = 0) -> None:
        try:
            text = table.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        for name, kind, uri in _LIB_ROW.findall(text):
            name, kind, uri = _bare(name), _bare(kind), _bare(uri)
            folder = _resolve(uri, project_dir, share, major)
            if folder is None:
                continue
            if kind.lower() == "table":
                if depth < 2:
                    read(folder if folder.is_file() else folder / "fp-lib-table", depth + 1)
                continue
            libraries[name] = folder

    for folder in _config_folders(version):
        read(folder / "fp-lib-table")
    read(project_dir / "fp-lib-table")
    return libraries


def explain_missing(ref: str, part: dict, libraries: Dict[str, Path]) -> dict:
    """Why a part of the schematic is not on the board, and what to do - from its footprint field and the libraries.
    `use`: the footprint pcbx can add to its copy (pcbx.ui.prepare.add_missing), '' when no library here has it."""
    footprint = (part.get("footprint") or "").strip()
    answer = {"ref": ref, "value": part.get("value") or "", "footprint": footprint, "found_in": [], "why": "", "fix": "",
              "use": ""}
    update = "Then in the PCB editor: Tools > Update PCB from Schematic (F8), and save."
    if not footprint:
        answer["why"] = "it has no footprint in the schematic"
        answer["fix"] = f"Give {ref} a footprint in the schematic (Tools > Assign Footprints). {update}"
        return answer
    nickname, _, name = footprint.partition(":")
    if not name:
        nickname, name = "", footprint
    found_in = sorted(nick for nick, folder in libraries.items() if (folder / f"{name}.kicad_mod").is_file())
    answer["found_in"] = found_in
    elsewhere = [nick for nick in found_in if nick != nickname]
    if found_in:
        answer["use"] = f"{nickname}:{name}" if nickname in found_in else f"{elsewhere[0]}:{name}"
    if nickname and nickname not in libraries:
        answer["why"] = (f"its footprint {footprint} names the library {nickname}, and this KiCad has no library "
                         f"of that name")
    elif nickname and nickname not in found_in:
        answer["why"] = f"its footprint {footprint}: the library {nickname} has no footprint named {name}"
    elif not nickname:
        answer["why"] = f"its footprint {footprint} names no library"
    else:
        answer["why"] = "the board has not been updated from the schematic since it was added"
        answer["fix"] = "In the PCB editor: Tools > Update PCB from Schematic (F8), and save."
        return answer
    if elsewhere:
        answer["fix"] = (f"The library {elsewhere[0]} has a footprint of that name: in the schematic set {ref}'s "
                         f"footprint to {elsewhere[0]}:{name}. {update}")
    else:
        answer["fix"] = (f"Choose a footprint for {ref} that this KiCad has (in the schematic: Tools > Assign Footprints), "
                         f"or add the library {nickname or name} (Preferences > Manage Footprint Libraries). {update}")
    return answer


def missing_item(entry: dict) -> dict:
    """The health check's card of a part of the schematic that the board lacks (A-821): what it means, the button that
    adds it to pcbx's copy when a library here has its footprint (pcbx.ui.prepare.add_missing), and how to mend the
    user's own board. The footprint field and the libraries searched go into `details`."""
    ref, use = entry["ref"], entry.get("use") or ""
    named = f"{ref} ({entry['value']})" if entry.get("value") else ref
    why = entry.get("why") or ""
    footprint = entry.get("footprint") or ""
    nickname = footprint.partition(":")[0] if ":" in footprint else ""
    if not footprint:
        short = "It has no footprint in the schematic, so the board lacks it."
    elif "has not been updated" in why:
        short = "The board was not updated from the schematic since it was added."
    elif nickname and "no library of that name" in why:
        short = f"Its footprint names the library {nickname}, which this KiCad does not have."
    else:
        short = "This KiCad has no footprint of the name the schematic gives it."
    if use:
        fix = f"Add it to pcbx's copy with the footprint {use}; your board is not touched."
        button = {"label": f"Add {ref} ({use}) to the copy", "kind": "prepare",
                  "args": {"refs": [ref], "lib_ids": {ref: use}}}
    else:
        fix = (f"Give {ref} a footprint this KiCad has (in the schematic: Tools > Assign Footprints), then update the "
               f"board (F8).")
        button = None
    name = footprint.partition(":")[2] or footprint
    details = [f"Why: {why}." if why else "", f"footprint in the schematic: {footprint or 'none'}"]
    if name:
        details.append(f"libraries of this KiCad with a footprint {name}: {', '.join(entry.get('found_in') or []) or 'none'}")
    details.append(f"To mend your own board: {entry.get('fix') or ''}")
    return {"id": f"missing:{ref}", "level": "stop", "title": f"{named} is in the schematic but not on the board",
            "text": short, "fix": fix, "ref": ref, "refs": [ref], "button": button,
            "details": [line for line in details if line]}


def _unwired(net) -> bool:
    """No connection: no net, or one of KiCad's "unconnected-(...)" nets of a single pin."""
    return not net or str(net).startswith("unconnected-(")


def net_differences(differences: List[dict], schematic_nets: Dict[str, list], board_nets: Dict[str, list],
                    common_refs, pads_total: int = 0) -> Optional[dict]:
    """The card of the pads whose net differs from the schematic (A-821), listed: `items` one line per pad ("C1.1:
    board +9V -> schematic: no wire"; a net that only has another name is one line), `rows` the same as data, and the
    answer the reviewers asked for: fix this first, or safe to run. None when nothing differs.

    kinds:  unwired   the schematic has no wire at the pin, the board connects the pad
            no_net    the schematic connects the pin, the pad has no net on the board
            renamed   the same pads, another name (harmless for the routing)
            other     the pad is on another net than the pin
            no_pad    a connected pin has no pad on the footprint
            no_pin    a pad with a net has no pin on the symbol"""
    if not differences:
        return None
    common = set(common_refs)

    def members(nets: Dict[str, list], name) -> set:
        return {tuple(node) for node in nets.get(name) or () if node[0] in common}

    rows: List[dict] = []
    renamed: Dict[Tuple[str, str], List[str]] = {}
    for entry in differences:
        ref, _, number = str(entry.get("pad") or "").partition(".")
        wanted, found = entry.get("schematic"), entry.get("board")
        if found is None:
            kind = "no_pad"
        elif wanted is None:
            kind = "no_pin"
        elif _unwired(wanted):
            kind = "unwired"
        elif _unwired(found):
            kind = "no_net"
        elif members(board_nets, found) == members(schematic_nets, wanted):
            kind = "renamed"
            renamed.setdefault((found, wanted), []).append(f"{ref}.{number}")
        else:
            kind = "other"
        rows.append({"ref": ref, "pad": number, "board": found, "schematic": wanted, "kind": kind})
    rows.sort(key=lambda row: (_natural(row["ref"]), _natural(row["pad"])))
    items: List[str] = []
    for row in rows:
        board_net = row["board"] if row["board"] and not _unwired(row["board"]) else ""
        pin_net = row["schematic"] if row["schematic"] and not _unwired(row["schematic"]) else ""
        pad = f"{row['ref']}.{row['pad']}"
        if row["kind"] == "renamed":
            continue
        if row["kind"] == "no_pad":
            items.append(f"{pad}: the footprint has no pad {row['pad']} → schematic {pin_net}")
        elif row["kind"] == "no_pin":
            items.append(f"{pad}: board {board_net} → the symbol has no pin {row['pad']}")
        else:
            items.append(f"{pad}: board {board_net or 'no net'} → schematic {pin_net or 'no wire'}")
    for (found, wanted), pads in sorted(renamed.items()):
        items.append(f"{found} on the board is {wanted} in the schematic ({_plural(len(pads), 'pad')}: {_named(pads)}) "
                     f"- only the name differs")
    kinds = {}
    for row in rows:
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    count = len(rows)
    whole = f"All {count} pads of the board are" if pads_total and count >= pads_total else f"{_plural(count, 'pad')} {'is' if count == 1 else 'are'}"
    title = f"{whole} connected differently than in the schematic"
    phrases = {"unwired": "no wire in the schematic", "no_net": "no net on the board", "other": "another net on the board",
               "renamed": "a net of another name only", "no_pad": "no pad on the footprint", "no_pin": "no pin on the symbol"}
    said = "; ".join(f"{kinds[kind]} with {phrases[kind]}" for kind in ("other", "no_net", "no_pad", "no_pin", "unwired", "renamed")
                     if kinds.get(kind))
    update = "In the PCB editor: Tools > Update PCB from Schematic (F8), save, then press Refresh."
    explain = [f"what differs: {said}", "pcbx routes what the BOARD connects"]
    if set(kinds) == {"renamed"}:
        level = "info"
        text = "Only net names differ; the connections are the same, so it is safe to run."
        fix = "Nothing to do for the run."
        explain.append("Update PCB from Schematic (F8) in the PCB editor brings the names in step.")
    elif set(kinds) <= {"unwired", "renamed"}:
        level = "warn"
        nothing = all(_unwired(name) for name in schematic_nets) if schematic_nets else True
        text = ("Safe to run if the board is right: the schematic has no wires " + ("at all" if nothing else "at these pads")
                + ", and pcbx routes what the board connects.")
        fix = "Run as it is, or draw the wires in the schematic and update the board (F8)."
        explain.append("To bring the schematic in step: draw the wires in the schematic, then " + update[0].lower() + update[1:])
    else:
        level = "warn"
        text = "Fix this first: pcbx routes what the board connects, so the result would not match your schematic here."
        fix = update
    refs = sorted({row["ref"] for row in rows}, key=_natural)
    details = explain + [f"{row['ref']}.{row['pad']}: board net {row['board']!r}, schematic net {row['schematic']!r} "
                         f"({row['kind']})" for row in rows]
    return {"id": "nets", "level": level, "title": title, "text": text, "fix": fix, "items": items, "count": count,
            "refs": refs, "rows": rows, "kinds": kinds, "details": details}
# ------------------------------------------------------------------------------------------- the facts
def _item(into: List[dict], ident: str, level: str, title: str, text: str, fix: str = "", **more) -> None:
    """One line of the health check into `into`; `more` may carry the line's own `items` (the parts it lists)."""
    entry = {"id": ident, "level": level, "title": title, "text": text, "fix": fix}
    entry.update({key: value for key, value in more.items() if value is not None})
    into.append(entry)


def suggested_size(courtyards_mm2: float, narrow_mm: float, long_mm: float, copper_layers: int,
                   edge_mm: float = 0.5) -> dict:
    """A size for a board that has none: the courtyards cover about a third of it (two layers) and its shape is 4:3;
    never below the least sides. Every number with its reason - the user may enter any other size."""
    share = FILL_TWO_LAYERS if copper_layers <= 2 else FILL_MORE_LAYERS
    area = courtyards_mm2 / share if courtyards_mm2 > 0 else 0.0
    height = (area / SIZE_RATIO) ** 0.5 if area > 0 else 0.0
    width = height * SIZE_RATIO

    def up(value: float) -> float:
        return float(SIZE_STEP_MM * max(1, -(-value // SIZE_STEP_MM)))

    width = up(max(width, long_mm + 2.0 * edge_mm + 2.0))
    height = up(max(height, narrow_mm + 2.0 * edge_mm + 2.0))
    filled = courtyards_mm2 / (width * height) if width * height > 0 else 0.0
    return {"width_mm": width, "height_mm": height, "share": round(filled, 3),
            "why": (f"the parts' courtyards ({courtyards_mm2:.0f} mm2) cover about {round(100 * filled)} % of "
                    f"{width:g} x {height:g} mm: room for the tracks on {copper_layers} copper layers "
                    f"(pcbx aims at {round(100 * share)} %)")}


def _parts(model) -> Tuple[List[dict], dict]:
    rows: List[dict] = []
    for ref, part in model.parts.items():
        fp = part.fp
        placed = bool(model.is_placed(ref))
        reasons = list(part.reasons)
        liftable = part.fixed and can_lift(part, "all")
        rows.append({
            "ref": ref, "value": fp.value, "footprint": fp.lib_id, "kind": part.kind,
            "x": round(fp.x, 3), "y": round(fp.y, 3), "rot": fp.rot, "side": fp.side,
            "locked": bool(fp.locked), "fixed": bool(part.fixed), "why_fixed": reasons,
            "on_board": bool(part.on_board), "placed": placed, "pins": int(part.pins),
            "to_place": (not part.fixed) and not placed, "liftable": liftable,
            "area_mm2": round(float(part.area), 2), "through_hole": bool(fp.through_hole),
        })
    rows.sort(key=lambda row: _natural(row["ref"]))
    counts = {
        "total": len(rows),
        "fixed": sum(1 for row in rows if row["fixed"]),
        "movable": sum(1 for row in rows if not row["fixed"]),
        "to_place": [row["ref"] for row in rows if row["to_place"]],
        "placed_movable": [row["ref"] for row in rows if not row["fixed"] and row["placed"]],
        "locked": [row["ref"] for row in rows if row["locked"]],
        "kept_by_kind": [row["ref"] for row in rows if row["liftable"]],
        "with_nets": sum(1 for row in rows if row["pins"] > 0),
    }
    return rows, counts


def can_lift(part, mode: str) -> bool:
    """Whether 'Place all parts again' takes this part (of pcbx.place.model) off the board - THE rule of
    pcbx.ui.prepare as well. mode "parts": every movable part; mode "all": connectors, switches, test points,
    antennas and edge parts too (they keep their place only because they lie on the board). Never a locked part,
    a second part of one reference, a part the profile fixes, a carrier of the outline, a hole or a drawing."""
    if part.fp.locked or part.duplicate:
        return False
    if not part.fixed:
        return True
    return mode == "all" and all(reason in LIFTABLE for reason in part.reasons)


def connections_needed(board_path, board) -> int:
    """The connections the netlist needs, counted as a run counts them (pcbx.route.run: the board without its tracks,
    vias and fills, through pcbx.route.connectivity) - so the page shows ONE number for it before and after a run.
    Pads of one footprint that share a number count each: KiCad joins them only through copper. The board already
    loaded is used (A-812: a second load cost 1.4 s on h743_fc): its routing is taken off for the count and put back
    (Board.mark / undo)."""
    try:
        from ..route.connectivity import Connectivity
        mark = board.mark()
        try:
            board.strip_routing()
            return int(Connectivity(board).open_count())
        finally:
            board.undo(mark)
    except Exception:                                   # the count of the pads is the fallback, as in the run
        return int(board.connections_total())


def _place_choices(counts: dict) -> List[dict]:
    """What each choice of 'Place all parts again' takes off the board (the page shows it beside the tick)."""
    movable = sorted(set(counts["to_place"]) | set(counts["placed_movable"]), key=_natural)
    kept = list(counts["kept_by_kind"])
    rest = f"; {_named(kept)} keep{'s' if len(kept) == 1 else ''} {'its' if len(kept) == 1 else 'their'} place" \
        if kept else ""
    choices = [{"mode": "parts", "label": "Movable parts", "parts": movable, "count": len(movable),
                "text": f"{_named(movable)} {'is' if len(movable) == 1 else 'are'} placed again{rest}."}]
    if kept:
        everything = sorted(movable + kept, key=_natural)
        choices.append({"mode": "all", "label": "All parts, connectors too", "parts": everything,
                        "count": len(everything),
                        "text": f"{_named(everything)} {'is' if len(everything) == 1 else 'are'} placed again - "
                                f"connectors, switches and edge parts too. Locked parts keep their place."})
    return choices


class _Export(threading.Thread):
    """KiCad's netlist export of the schematic, in a thread of its own (kicad-cli works while pcbx reads the board)."""

    def __init__(self, schematic):
        super().__init__(daemon=True)
        self.schematic = schematic
        self.value = None
        self.error = None
        self.start()

    def run(self):
        from .. import netlist as netlist_module
        try:
            self.value = netlist_module.export(self.schematic)
        except Exception as error:                      # handed to the reader of the result
            self.error = error

    def result(self):
        self.join()
        if self.error is not None:
            raise self.error
        return self.value


def _stamp(board_path: Path) -> tuple:
    """What the facts depend on, as saved: the board, the project and rules, every schematic sheet, the tables."""
    folder = board_path.parent
    files = [board_path, board_path.with_suffix(".kicad_pro"), board_path.with_suffix(".kicad_dru"),
             board_path.with_name(board_path.stem + ".pcbx.yaml"), folder / "fp-lib-table", folder / "sym-lib-table"]
    try:
        files += sorted(path for path in folder.rglob("*.kicad_sch") if "pcbx_out" not in path.parts)
    except OSError:
        pass
    stamp = []
    for path in files:
        try:
            stat = path.stat()
            stamp.append((str(path), stat.st_mtime_ns, stat.st_size))
        except OSError:
            stamp.append((str(path), None, None))
    return tuple(stamp)


def gather(board_path, with_netlist: bool = True, use_cache: bool = True) -> dict:
    """The health check of the saved board file - kept until one of its files is saved again (A-812): the second
    ask of the page is answered at once. See _gather."""
    board_path = Path(board_path)
    key = (str(board_path.resolve()), bool(with_netlist))
    stamp = _stamp(board_path)
    with _LOCK:
        cached = _CACHE.get(key)
    if use_cache and cached is not None and cached[0] == stamp:
        found = copy.deepcopy(cached[1])
        _freshen(found, board_path)
        found["cached"] = True
        return found
    found = _gather(board_path, with_netlist)
    if found.get("project", {}).get("saved"):           # a board never saved is asked again
        with _LOCK:
            _CACHE[key] = (stamp, copy.deepcopy(found))
    found["cached"] = False
    return found


def _freshen(found: dict, board_path: Path) -> None:
    """The sentence of the saved time, as of now."""
    try:
        ago = _ago(time.time() - board_path.stat().st_mtime)
    except OSError:
        return
    project = found.get("project") or {}
    old = project.get("saved_ago")
    project["saved_ago"] = ago
    for item in found.get("items") or []:
        if item.get("id") == "saved" and old and old in item.get("text", ""):
            item["text"] = item["text"].replace(f"({old})", f"({ago})")


def _gather(board_path, with_netlist: bool = True) -> dict:
    """The health check of the saved board file. Never raises for what a board can be: a part of the check that
    cannot be made becomes an item that says so."""
    from .. import __version__
    from .. import kicad
    from ..project import Project

    started = time.time()
    board_path = Path(board_path)
    items: List[dict] = []
    found: dict = {"schema": 1, "pcbx": __version__, "items": items, "project": {}, "board": {}, "parts": {},
                   "part_rows": [], "missing": [], "extra": [], "suggest": {}, "can_run": False}
    project_facts = found["project"]
    project_facts.update({"board": str(board_path), "name": board_path.stem, "folder": str(board_path.parent)})

    if not board_path.is_file():
        _item(items, "saved", "stop", "The board has no file yet",
              "pcbx works on the saved board file, and this board has never been saved.",
              "Save the board in the PCB editor (Ctrl+S), then press Refresh.", details=[str(board_path)])
        return _finish(found, started)
    stamp = board_path.stat().st_mtime
    project_facts["saved"] = datetime.datetime.fromtimestamp(stamp).isoformat(timespec="seconds")
    project_facts["saved_ago"] = _ago(time.time() - stamp)

    try:
        installation = kicad.find()
        project_facts["kicad"] = installation.version
    except Exception as error:
        installation = None
        _item(items, "kicad", "stop", "KiCad's command line was not found",
              "pcbx needs KiCad's command-line program and did not find it.",
              "Set PCBX_KICAD_CLI to the full path of kicad-cli and start pcbx again.", details=[str(error)])

    exporting = None
    try:
        project = Project.open(board_path)
        if with_netlist and installation is not None and project.has_schematic:
            exporting = _Export(project.sch_path)         # KiCad exports the netlist while pcbx reads the board
        board = project.board()
    except Exception as error:
        _item(items, "board", "stop", "The board file cannot be read", "pcbx could not read the saved board file.",
              "Open the board in KiCad, save it again, then press Refresh.",
              details=[f"{type(error).__name__}: {error}", str(board_path)])
        return _finish(found, started)
    project_facts["name"] = project.name
    schematic = getattr(project, "sch_path", None)
    has_schematic = bool(project.has_schematic)
    project_facts["schematic"] = str(schematic) if has_schematic and schematic else None

    _item(items, "saved", "info", "pcbx works on the saved file",
          f"Saved at {project_facts['saved'][11:]} ({project_facts['saved_ago']}); changes not saved yet are not seen.",
          "Save in the PCB editor (Ctrl+S) and press Refresh to work on the latest board.",
          details=[str(board_path)])

    # ---- the board itself
    summary = board.summary()
    outline_found = board.outline_found()
    outline = board.outline if outline_found.get("found") == "one" else None
    board_facts = found["board"]
    board_facts.update({
        "copper_layers": list(board.copper_layers), "footprints": summary["footprints"], "pads": summary["pads"],
        "nets": summary["nets"], "connections": summary["connections"], "tracks": summary["tracks"],
        "vias": summary["vias"], "zones": summary["zones"], "track_mm": summary["track_mm"],
        "outline": {"found": outline_found.get("found"), "detail": outline_found.get("detail", "")},
    })
    if outline is not None:
        x0, y0, x1, y1 = outline.bounds
        board_facts["size_mm"] = [round(x1 - x0, 3), round(y1 - y0, 3)]
        board_facts["area_mm2"] = round(float(outline.area), 2)
        board_facts["box"] = [round(value, 3) for value in (x0, y0, x1, y1)]

    if not board.footprints:
        _item(items, "empty", "stop", "The board has no parts yet",
              "The board holds no footprint, so there is nothing to place or to route.",
              "In the PCB editor: Tools > Update PCB from Schematic (F8), save, then press Refresh.")
        return _finish(found, started)
    if not board.copper_layers:
        _item(items, "layers", "stop", "The board has no copper layer", "The board file names no copper layer.",
              "Open File > Board Setup > Board Stackup in the PCB editor, save, then press Refresh.")
        return _finish(found, started)

    # ---- the parts as the placer sees them
    rows: List[dict] = []
    counts: dict = {}
    try:
        from ..place.model import Model
        model = Model.open(project)
        rows, counts = _parts(model)
    except Exception as error:
        _item(items, "parts", "warn", "The parts could not be sorted into fixed and movable",
              "pcbx could not tell which parts it may move.", "Save the board in KiCad again, then press Refresh.",
              details=[f"{type(error).__name__}: {error}"])
    found["part_rows"] = rows
    found["parts"] = counts
    fresh = (summary["tracks"] == 0 and summary["vias"] == 0 and summary["zones"] == 0
             and not any(fp.locked for fp in board.footprints))
    found["parts"]["fresh"] = fresh

    # ---- the schematic against the board
    missing: List[dict] = []
    differing = None
    if not has_schematic:
        _item(items, "schematic", "warn", "No schematic beside the board",
              "pcbx cannot check for missing parts and groups the parts by their nets only.",
              "Keep the schematic in the same folder as the board, then press Refresh.",
              details=[f"looked for {project.name}.kicad_sch beside the board",
                       "without it pcbx reads the nets from the board alone, not by the sheets of the schematic"])
    elif with_netlist and installation is not None:
        try:
            from .. import netlist as netlist_module
            schematic_parts, schematic_nets = exporting.result() if exporting is not None else netlist_module.export(project.sch_path)
            if not schematic_parts:
                raise ValueError(f"{project.sch_path.name} holds no part")
            board_parts, board_nets = netlist_module._board_side(board)
            parity = netlist_module.parity_of(schematic_parts, board_parts)
            only_schematic = list(parity.get("only_in_schematic") or [])
            libraries = footprint_libraries(project.pcb_path.parent, installation) if only_schematic else {}
            for ref in only_schematic:
                missing.append(explain_missing(ref, schematic_parts.get(ref, {}), libraries))
            found["extra"] = sorted(set(parity.get("only_on_board") or []), key=_natural)
            found["net_differences"] = len(parity.get("net_differences") or [])
            differing = net_differences(parity.get("net_differences") or [], schematic_nets, board_nets,
                                        set(schematic_parts) & set(board_parts), int(summary.get("pads") or 0))
            found["net_difference_rows"] = differing["rows"] if differing else []
        except Exception as error:
            _item(items, "netlist", "warn", "The schematic could not be compared with the board",
                  "KiCad could not read the schematic for pcbx.", "Open the schematic in KiCad, save it, then press Refresh.",
                  details=[f"{type(error).__name__}: {error}"])
    found["missing"] = missing
    for entry in missing:
        items.append(missing_item(entry))
    addable = [entry for entry in missing if entry.get("use")]
    if len(addable) > 1:                                # one button for all of them, on the first card
        refs = [entry["ref"] for entry in addable]
        items[-len(missing)]["button_all"] = {
            "label": f"Add all {len(refs)} ({_named(refs)}) to the copy", "kind": "prepare",
            "args": {"refs": refs, "lib_ids": {entry["ref"]: entry["use"] for entry in addable}}}
    if found.get("extra"):
        extra = found["extra"]
        _item(items, "extra", "info", f"{_plural(len(extra), 'part')} on the board that the schematic does not have",
              f"{_named(extra)}: pcbx leaves them where they are when they carry no net.", "",
              items=list(extra) if len(extra) > 8 else None, count=len(extra), refs=list(extra))
    if differing:
        items.append(differing)

    # ---- the outline
    courtyards = sum(row["area_mm2"] for row in rows if row["pins"] > 0)
    least = None
    try:
        from ..plugin import outline as outline_module
        least = outline_module.least_of(outline_module.parts_of(board))
    except Exception:
        least = None
    if least:
        found["suggest"]["least"] = {"area_mm2": round(least["area_mm2"], 2), "narrow_mm": round(least["narrow_mm"], 3),
                                     "long_mm": round(least["long_mm"], 3),
                                     "courtyards_mm2": round(least["courtyards_mm2"], 2),
                                     "sentence": outline_module.bound_sentence(least)}
        found["suggest"]["size"] = suggested_size(least["courtyards_mm2"], least["narrow_mm"], least["long_mm"],
                                                  len(board.copper_layers))
    state = outline_found.get("found")
    if state == "no_item":
        size = found["suggest"].get("size")
        said = f"pcbx suggests {size['width_mm']:g} x {size['height_mm']:g} mm: {size['why']}." if size else ""
        _item(items, "outline", "stop", "The board has no outline",
              "Nothing is drawn on Edge.Cuts, so pcbx does not know where the board ends.",
              "Enter a size below and pcbx draws the outline in its copy (tick 'Place all parts again' with it), "
              "or draw it in KiCad (Edge.Cuts) and press Refresh.",
              action="outline", details=[line for line in (
                  said, "The outline is drawn round the parts where they lie, and Place moves only parts OUTSIDE it: "
                        "that is why 'Place all parts again' goes with it.") if line])
        if counts and (counts["movable"] or counts["kept_by_kind"]):
            fresh_now = found["parts"].get("fresh")
            found["suggest"]["place_again"] = {
                "offer": True, "default": "all" if fresh_now else "parts",
                "why": "the outline is drawn round the parts where they lie: inside it they would keep their place",
                "parts": counts["movable"] + len(counts["kept_by_kind"]), "choices": _place_choices(counts)}
    elif state != "one":
        _item(items, "outline", "stop", "The outline is not ONE closed shape",
              "pcbx places nothing until the board edge is one closed shape.",
              "Close the outline in the PCB editor (one closed shape on Edge.Cuts), save, then press Refresh.",
              details=[f"on Edge.Cuts: {outline_found.get('detail') or state}"])
    else:
        width, height = board_facts["size_mm"]
        _item(items, "outline", "ok", f"Board outline {width:g} x {height:g} mm",
              f"One closed outline, {len(board.copper_layers)} copper layers.", "",
              details=[f"{board_facts['area_mm2']:.0f} mm2", f"copper layers: {', '.join(board.copper_layers)}"])

    # ---- what a placement would have to do
    if counts and state == "one":
        to_place = counts["to_place"]
        placed_movable = counts["placed_movable"]
        kept = counts["kept_by_kind"]
        locked = counts["locked"]
        if to_place:
            first = f"{_plural(len(to_place), 'part')} lie{'s' if len(to_place) == 1 else ''} outside the outline: Place gives " \
                    f"{'it a place' if len(to_place) == 1 else 'them places'} ({_named(to_place)})."
            more = []
            if placed_movable:
                more.append(f"{_plural(len(placed_movable), 'part')} already on the board stay where they are and are "
                            f"only routed: {_named(placed_movable)}.")
            if kept:
                more.append(f"{_plural(len(kept), 'connector, switch or edge part', 'connectors, switches and edge parts')} "
                            f"on the board keep their place: {_named(kept)}.")
            if placed_movable and fresh:
                # a heap where KiCad dropped the parts, the outline round it: most parts would keep that place
                more.append("No track is laid and no part is locked: the parts inside look like the heap where KiCad "
                            "dropped them, not places given by hand.")
                _item(items, "place", "warn",
                      f"Only {len(to_place)} of {counts['total']} parts would be placed",
                      f"The other {len(placed_movable)} lie inside the outline where KiCad dropped them, and Place "
                      f"moves only parts outside it.",
                      "Tick 'Place all parts again' to place every part in pcbx's copy.", action="place_again",
                      details=[first] + more + ["Lock a part in KiCad (or choose 'Movable parts') to keep its place."])
                found["suggest"]["place_again"] = {
                    "offer": True, "default": "all", "parts": counts["movable"] + len(kept),
                    "why": "nothing is routed and nothing is locked, so the parts inside the outline lie where KiCad "
                           "dropped them", "choices": _place_choices(counts)}
            else:
                _item(items, "place", "ok", f"{_plural(len(to_place), 'part')} to place", first, "", details=more)
                found["suggest"]["place_again"] = {"offer": bool(placed_movable or kept), "default": "no",
                                                   "why": "parts outside the outline are placed; the others keep "
                                                          "their place", "choices": _place_choices(counts)}
        elif counts["movable"] or kept:
            everything = counts["movable"] + len(kept)
            text = (f"All {counts['total']} parts already lie inside the outline, so Place would only route them where "
                    f"they lie.")
            more = ["Place gives a place only to parts that lie OUTSIDE the outline."]
            if fresh:
                more.append("No track is laid and no part is locked: this looks like a board fresh from Update PCB, "
                            "with the parts where KiCad dropped them.")
                default, why = "all", ("nothing is routed and nothing is locked, so no part - and no connector - has "
                                       "been given its place by hand yet")
            else:
                default, why = "parts", ("the board is worked on already: connectors, switches and locked parts keep "
                                         "their place, the other parts are placed again")
            _item(items, "place", "warn", "Nothing to place as the board stands", text,
                  "Tick 'Place all parts again' to place them in pcbx's copy where they belong electrically.",
                  action="place_again",
                  details=more + ["Lock a part in KiCad (or choose 'Movable parts') to keep its place."])
            found["suggest"]["place_again"] = {"offer": True, "default": default, "why": why, "parts": everything,
                                               "choices": _place_choices(counts)}
        else:
            _item(items, "place", "info", "No part can be moved",
                  f"All {counts['total']} parts are locked or fixed: pcbx can route this board, not place it.", "")
            found["suggest"]["place_again"] = {"offer": False, "default": "no", "why": "every part is locked or fixed"}
        if locked:
            _item(items, "locked", "info", f"{_plural(len(locked), 'locked part')} keep{'s' if len(locked) == 1 else ''} "
                  f"{'its' if len(locked) == 1 else 'their'} place", f"Locked in KiCad: {_named(locked)}.", "",
                  refs=list(locked))
        # ---- does it fit: each side of the board holds the courtyards of the parts on it (BUILDER-B, 14:08: h743_fc
        # has 1211 mm2 of parts on the front and 539 mm2 on the back of a 1288 mm2 board - that fits)
        area = board_facts.get("area_mm2") or 0.0
        if area > 0 and courtyards > 0:
            sides = {"F": 0.0, "B": 0.0}
            through = {"F": 0.0, "B": 0.0}
            for row in rows:
                if row["pins"] > 0:
                    side = "B" if row["side"] == "B" else "F"
                    sides[side] += row["area_mm2"]
                    if row.get("through_hole"):
                        through[side] += row["area_mm2"]
            fuller = max(sides, key=lambda side: sides[side])
            share = sides[fuller] / area
            word = {"F": "front", "B": "back"}
            on = f" on the {word[fuller]}" if sides["B"] > 0 else ""
            board_facts["courtyard_share"] = round(share, 3)
            board_facts["courtyards_mm2"] = {side: round(value, 1) for side, value in sides.items()}
            if courtyards > 2.0 * area or max(through.values()) > area:
                _item(items, "room", "stop", "The parts do not fit on this board",
                      (f"The parts' courtyards need {courtyards:.0f} mm2 and the board has {area:.0f} mm2 a side."
                       if courtyards > 2.0 * area else
                       f"The through-hole parts on the {word[max(through, key=lambda side: through[side])]} alone need "
                       f"{max(through.values()):.0f} mm2 and the board has {area:.0f} mm2 (a through-hole part keeps "
                       f"its side)."),
                      "Draw a larger outline in the PCB editor, save, then press Refresh.")
            elif share > 1.0:
                _item(items, "room", "warn", "The parts need both sides of the board",
                      f"The courtyards of the parts on the {word[fuller]} need {sides[fuller]:.0f} mm2 and the board has "
                      f"{area:.0f} mm2: pcbx has to put parts on the other side, where the rules let it.",
                      "A larger outline keeps the parts on one side.")
            elif share > FULL_WARN:
                _item(items, "room", "warn", f"The board is {round(100 * share)} % full of parts{on}",
                      "Little room is left for tracks: expect parts without a place or open connections.",
                      "A larger outline gives the placer and the router room.",
                      details=[f"the part outlines (courtyards) cover {sides[fuller]:.0f} of {area:.0f} mm2{on}; pcbx "
                               f"warns above {round(100 * FULL_WARN)} %"])
    # ---- the routing that stands
    summary["connections"] = connections_needed(board_path, board)
    board_facts["connections"] = summary["connections"]
    if summary["connections"]:
        if summary["tracks"] or summary["vias"]:
            _item(items, "copper", "info", f"{summary['tracks']} track pieces and {summary['vias']} vias are on the board",
                  f"Route keeps them and adds what is missing of the {summary['connections']} connections.", "",
                  details=["'Place all parts again' takes the tracks of the parts it lifts off the board."])
        else:
            _item(items, "copper", "info", f"{summary['connections']} connections to route",
                  f"{summary['nets']} nets, nothing routed yet.", "")
    found["can_run"] = not any(item["level"] == "stop" and item["id"] in ("saved", "kicad", "board", "empty", "layers")
                               for item in items)
    return _finish(found, started)


def _finish(found: dict, started: float) -> dict:
    order = {level: index for index, level in enumerate(LEVELS)}
    found["items"].sort(key=lambda item: order.get(item["level"], 9))
    found["worst"] = found["items"][0]["level"] if found["items"] else "ok"
    found["counts"] = {level: sum(1 for item in found["items"] if item["level"] == level) for level in LEVELS}
    found["seconds"] = round(time.time() - started, 2)
    return found


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        print("usage: python -m pcbx.ui.facts <board.kicad_pcb>", file=sys.stderr)
        return 2
    print(json.dumps(gather(argv[0]), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
