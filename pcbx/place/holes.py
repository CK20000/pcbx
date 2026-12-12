"""
Mounting holes first (task B-374; the owner's order of 2026-12-06 11:16, D-427: 'Mounting holes: mounting-hole parts that
come from the schematic are placed first, at the corners or edges of the outline, with their keep-outs; pcbx adds none of
its own.').

WHICH PART IS ONE (`why`) - by what the schematic and the footprint say themselves, not by a guess:
  * it COMES FROM THE SCHEMATIC: the footprint has a `path` (a symbol stands behind it) and is not `board_only`
    (a hole the designer dropped on the board alone - a REF**, KiCad's board-only parts - is his, not the schematic's);
  * and IT SAYS SO: the footprint's NAME behind the library nickname begins with 'MountingHole' (KiCad's own library
    names every one so, whatever nickname a project gives the library), or its `tags` / `descr` BEGIN with 'mounting
    hole' (KiCad's do: 'mounting hole 3.2mm m3'), or the Description it carries from its symbol does ('Mounting Hole
    without connection', '... with connection'). The words anywhere in a text are not enough: the description of a
    D-sub says 'distance of mounting holes 25mm'.
  NOT by the reference (P5, P101 with the value CONN_1 are mounting holes on two boards of the benchmark), NOT by the
  pads alone (a part with nothing but a hole can be a strap hole), NOT by 'MountingHole' anywhere in a name (a D-sub
  '..._MountingHolesOffset...' is a connector).

WHERE THEY GO (`first`) - before the first block, the mounting-hole parts the model would place (movable, still off the
board), in the order of their references:
  * the hole stands with its WHOLE COURTYARD on the board (KiCad draws the room of the screw's head there) - that is
    the distance from the edge the footprint gives; its copper and its hole keep the edge clearance, the hole clearances
    and every keep-out by the model's own test (pcbx.place.legal), which has the last word on every place;
  * the CORNERS first: four go to the four corners (clockwise from the upper left), three to three of them, two to
    opposite corners, one to the upper left - 'corner' is the place nearest to the corner of the outline's box where
    the courtyard is on the board (a rounded corner or a cut-out moves it inwards);
  * THEN THE EDGES: more than four are spread along the edges, the longer pair first, at even distances between the
    corners;
  * a hole for which the model has no legal place near its corner or edge place is NOT placed here: it is placed like
    any other part and named.
A part placed here stands like any placed part: its courtyard, its hole, its pad and the rule areas drawn inside the
footprint are kept by everything placed and routed afterwards. A pad on a net keeps its net - nothing of the footprint
is touched but its position. NO FOOTPRINT IS ADDED.
A board without such a part: `first` returns [] and nothing is said, moved or written.
"""
import math
import re
from typing import Callable, List, Optional, Tuple

import numpy as np
import shapely
from shapely.geometry import Point
from shapely.ops import nearest_points

WORDS = "mounting hole"
NAME = "mountinghole"
GAP_MM = 0.05                       # the courtyard stands this far inside the outline (a lattice step, no rule)
STEP_MM = 0.25                      # the grid on which another place near a corner or an edge place is looked for
REACH = 4.0                         # ... within this many courtyard radii of it (ASSUMED: farther away it is no corner)
CORNERS = ("upper left", "upper right", "lower right", "lower left")          # clockwise, KiCad's y pointing down
ORDER = {1: (0,), 2: (0, 2), 3: (0, 1, 2)}                                    # which corners fewer than four holes take


def why(fp) -> str:
    """'' unless the footprint is a mounting-hole part OF THE SCHEMATIC; else what says so."""
    if "board_only" in (getattr(fp, "attrs", None) or []):
        return ""
    if not str(getattr(fp, "path", "") or "").strip().strip("/"):
        return ""
    name = str(getattr(fp, "lib_id", "") or "").split(":")[-1]
    if name.lower().startswith(NAME):
        return f"its footprint is {name}"
    node = getattr(fp, "node", None)
    for key in ("tags", "descr"):
        said = str(node.value(key, "") or "") if node is not None else ""
        if said.strip().lower().startswith(WORDS):
            return f"the {key} of its footprint say '{said[:60]}'"
    said = str((getattr(fp, "properties", None) or {}).get("Description") or "")
    if said.strip().lower().startswith(WORDS):
        return f"its symbol is described as '{said[:60]}'"
    return ""


def _number(ref: str) -> Tuple[str, int, str]:
    found = re.match(r"^(\D*)(\d+)(.*)$", ref)
    return (found.group(1), int(found.group(2)), found.group(3)) if found else (ref, 0, "")


def parts(model) -> List[str]:
    """The mounting-hole parts of the schematic that the model would place: movable and still off the board."""
    return sorted((ref for ref in model.unplaced
                   if not model.parts[ref].duplicate and why(model.parts[ref].fp)), key=_number)


def _reach(model, ref: str) -> float:
    """How far the courtyard of the part reaches from its own position (a part without one: its pads and holes)."""
    shape = model.shape(ref)
    courts = [court for court in (shape.courts_full or shape.courts or {}).values() if court is not None and not court.is_empty]
    if courts:
        return max(math.hypot(x, y) for court in courts for x, y in court.exterior.coords)
    x0, y0, x1, y1 = shape.bounds
    return max(abs(x0), abs(x1), abs(y0), abs(y1))


def targets(outline, count: int) -> List[dict]:
    """Where `count` holes are wanted on an outline, in the order they are given out: [{'where': 'corner' | 'edge',
    'name', 'at': the point of the outline's BOX the hole is to stand nearest to}]."""
    x0, y0, x1, y1 = outline.bounds
    corner_points = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    taken = ORDER.get(count, (0, 1, 2, 3))
    out = [{"where": "corner", "name": f"the {CORNERS[index]} corner", "at": corner_points[index]} for index in taken]
    more = count - len(out)
    if more <= 0:
        return out
    wide = (x1 - x0) >= (y1 - y0)
    edges = [("the upper edge", (x0, y0), (x1, y0)), ("the lower edge", (x1, y1), (x0, y1)),
             ("the left edge", (x0, y1), (x0, y0)), ("the right edge", (x1, y0), (x1, y1))]
    if not wide:
        edges = edges[2:] + edges[:2]
    counts = [more // 4 + (1 if number < more % 4 else 0) for number in range(4)]
    for (name, start, end), holes_here in zip(edges, counts):
        for number in range(1, holes_here + 1):
            share = number / (holes_here + 1)
            out.append({"where": "edge", "name": name,
                        "at": (start[0] + share * (end[0] - start[0]), start[1] + share * (end[1] - start[1]))})
    return out


def _place_near(model, ref: str, inner, at: Tuple[float, float], reach: float, margin: float):
    """The legal place nearest to `at` where the courtyard is on the board (`inner`: the outline shrunk by the
    courtyard's reach), looked for on a grid of STEP_MM within REACH courtyard radii of the nearest such point.
    -> (x, y) or None."""
    if inner is None or inner.is_empty:
        return None
    nearest = nearest_points(inner, Point(at))[0]
    fp = model.parts[ref].fp
    first = (round(nearest.x / GAP_MM) * GAP_MM, round(nearest.y / GAP_MM) * GAP_MM)
    if not shapely.contains_xy(inner, first[0], first[1]):
        first = (nearest.x, nearest.y)
    if shapely.intersects_xy(inner, first[0], first[1]) and model.legal(ref, first[0], first[1], fp.rot, fp.side, margin=margin).ok:
        return first
    span = max(REACH * reach, 4 * STEP_MM)
    steps = int(span / STEP_MM)
    offsets = np.arange(-steps, steps + 1) * STEP_MM
    grid_x, grid_y = np.meshgrid(first[0] + offsets, first[1] + offsets)
    xs, ys = grid_x.ravel(), grid_y.ravel()
    keep = shapely.intersects_xy(inner, xs, ys) & (np.hypot(xs - first[0], ys - first[1]) <= span + 1e-9)
    xs, ys = xs[keep], ys[keep]
    if not len(xs):
        return None
    order = np.lexsort((xs, ys, np.round(np.hypot(xs - at[0], ys - at[1]), 6)))      # the nearest to the box's point first
    xs, ys = xs[order], ys[order]
    ok = np.asarray(model.legal_many(ref, xs, ys, rot=fp.rot, side=fp.side, margin=margin).ok, dtype=bool)
    hits = np.flatnonzero(ok)
    if not len(hits):
        return None
    return float(xs[hits[0]]), float(ys[hits[0]])


def first(model, margin: float = 0.0, say: Optional[Callable[[str], None]] = None) -> List[dict]:
    """Place the mounting-hole parts of the schematic that are still off the board: corners first, then edges (the
    module text). -> one entry per such part: {'ref', 'why', 'where' ('corner' | 'edge' | None), 'name', 'place'
    [x, y, rot, side] or None, 'from_the_box_mm' [dx, dy] - how far it stands from the two nearer sides of the outline's
    box, 'said'}. [] when the board has none (then nothing is said)."""
    refs = parts(model)
    if not refs or model.outline is None:
        return []
    outline = model.outline
    x0, y0, x1, y1 = outline.bounds
    wanted = targets(outline, len(refs))
    out: List[dict] = []
    free = list(range(len(wanted)))
    for ref in refs:
        part = model.parts[ref]
        reach = _reach(model, ref)
        inner = outline.buffer(-(reach + GAP_MM))
        entry = {"ref": ref, "why": why(part.fp), "where": None, "name": "", "place": None, "from_the_box_mm": None, "said": ""}
        for number in list(free):
            target = wanted[number]
            found = _place_near(model, ref, inner, target["at"], reach, margin)
            if found is None:
                continue
            fp = part.fp
            try:
                model.move(ref, found[0], found[1], fp.rot, fp.side, margin=margin)
            except Exception:                                # the model's last word: not this place
                continue
            free.remove(number)
            entry.update(where=target["where"], name=target["name"],
                         place=[round(part.fp.x, 4), round(part.fp.y, 4), part.fp.rot, part.fp.side],
                         from_the_box_mm=[round(min(part.fp.x - x0, x1 - part.fp.x), 3), round(min(part.fp.y - y0, y1 - part.fp.y), 3)])
            entry["said"] = (f"{ref} ({entry['why']}) stands at {target['name']}, {entry['from_the_box_mm'][0]:g} mm and "
                             f"{entry['from_the_box_mm'][1]:g} mm from the sides of the outline: its courtyard of "
                             f"{reach:g} mm is on the board")
            break
        if entry["place"] is None:
            entry["said"] = (f"{ref} ({entry['why']}) finds no legal place at a corner or an edge of the outline with its "
                             f"courtyard of {reach:g} mm on the board: it is placed like any other part")
        out.append(entry)
    if say is not None:
        placed = [entry for entry in out if entry["place"] is not None]
        say(f"mounting holes of the schematic, placed before the first block: {len(placed)} of {len(out)} "
            f"({', '.join(entry['ref'] + ' at ' + entry['name'] for entry in placed) or 'none'})"
            + ("; no corner or edge place for " + ", ".join(entry["ref"] for entry in out if entry["place"] is None)
               + " - placed like any other part" if len(placed) < len(out) else ""))
    return out
