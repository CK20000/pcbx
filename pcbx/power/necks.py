"""
pcbx.power.necks - what the fill of a region carries: ONE piece, and every neck against the current THROUGH it
(F2-3, task B-203; swarm/DECISIONS.md D-025; knowledge/research/power_regions.md).

    report = measure(filled, rails)                    on the board as KiCad filled it
    found = carries(island, source, ends, table)       each neck against the current through it
    found = narrowest(island, points, needed)          the narrowest neck against one width
    figures(tree, width_of) -> {"source", "source_name", "ends", "widths"}      what a rail's tree gives to be measured with
    figures_of(listed, width_of, whole) -> the same                              ... a rail without a tree (a plane)

THE MEASURE (D-025; the CHECKER's `carries_its_current` of work/CHECKER/feat/bench/features/measures.py asks the
same of a scene with the scene's own figures - this module is pcbx's own reading of its own result, written here
again, so that `build` can say what the judge will say):

  * the fill of the rail on its layer is ONE island (KiCad's fill; islands nothing hangs on count too);
  * a SOURCE (where the rail's current comes from), ENDS (the vias and through-hole pads the region feeds, each with
    the current it draws - a copper group's current once, its other terminals with 0 A) and a TABLE of the width a
    current needs (pcbx's rules engine through the registry: `region.width`), rising;
  * for every width w of the table the island is shrunk by w / 2. Ends that hang on one shrunk piece are one group;
    an end that hangs on none is a group of its own. A group that no longer hangs on the source hangs on a neck
    narrower than w; the current through that neck is the sum of the group's ends; so the group must need LESS than
    w, by the table. A source that hangs on nothing chokes everything. An end counts as held when the shrunk copper
    comes within w / 2 + `REACH_MM` of it (a via's own land and a neck at the end lie between);
  * beside it, reported and judging nothing: the narrowest place between the source and all ends against the width
    the rail's WHOLE current needs.

    report = {"regions": [{"net", "layer", "pieces", "one_piece", "amps", "ends", "assumed_ends", "carries": {"ok",
              "failures": [{"ends": [[x, y], ...], "names": [...], "amps" the sum of the ends behind the neck,
              "judged_amps" the current it was judged with (never above the rail's whole), "assumed" how many of
              those ends have no current of their own, "needed_mm", "cut_at_mm", "source_choked", "at": [x, y] |
              None}], "widths_asked": [...], "total_amps"} | None, "narrowest": {"ok", "narrowest_mm", "needed_mm",
              "at_least"} | None, "said"}],
              "ok": every region is one piece and carries its current, "not_one_piece": [...], "below": [...]}
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from shapely.geometry import Point
from shapely.ops import nearest_points, unary_union

REACH_MM = 0.6                # how far beyond half the width an end may lie from the shrunk copper and still hang on it
STEP_MM = 0.01                # the ruler of the narrowest neck
SEAM_MM = 0.0005              # B-213: fills of TWO zones of one net that touch in a point, or lie within a micron of each
#                               other, are one copper (`as_one_copper`). MEASURED 2026-12-10 on the owner's H743: the margin's
#                               fill of /5V_BEC comes in 92 parts round its lean region; their plain union is the rail's one
#                               piece of 382.17 mm2 and FOUR slivers (0.011 mm2 and three of no area) that touch it in a point -
#                               `5 islands ... not one piece`. A real gap between two pieces of fill is a clearance: 0.1 mm and more
SLIVER_MM2 = 0.01             # ASSUMED (B-213; CHECKER-2, 2026-12-10: sparkfun_xrp 5V `3 islands (..., 0 terminal(s) on 0 mm2)`): of
#                               the joined fills of a region and its margin a piece smaller than a square of 0.1 mm is no island
#                               beside a larger one - KiCad leaves such slivers where it cuts the margin's fill along the lean
#                               region, and no terminal stands on one (`solid_parts`)


def _parts(shape) -> list:
    if shape is None or shape.is_empty:
        return []
    return [part for part in getattr(shape, "geoms", [shape]) if part.geom_type == "Polygon" and not part.is_empty]


def solid_parts(shape) -> list:
    """B-213: the pieces of the joined fills of a region and its margin that count as islands - a sliver (smaller than
    SLIVER_MM2) beside a larger piece is none. Slivers alone stay what they are."""
    parts = _parts(shape)
    solid = [part for part in parts if part.area >= SLIVER_MM2]
    return solid or parts


def as_one_copper(fills: Sequence[object]):
    """B-213: the fills of a region and of its margin - two zones of ONE net on one layer - read as the copper they
    are. KiCad cuts the zone of the lower priority along the other's outline, so the two fills ABUT: their plain union
    leaves what touches in a point, or across a seam of the floats' last digits, as pieces of its own. The fills are
    joined across SEAM_MM (grown by it, united, shrunk by it again): pieces a micron apart are one, pieces a clearance
    apart stay two. -> the shape (None: no fill at all)."""
    shapes = [fill for fill in fills if fill is not None and not fill.is_empty]
    if not shapes:
        return None
    return unary_union([shape.buffer(SEAM_MM) for shape in shapes]).buffer(-SEAM_MM)


def needed_for(table: Sequence[Sequence[float]], amps: float) -> float:
    """The width the table asks for a current: the row with the smallest current that is not below it (the last
    row for a current above the table)."""
    rows = sorted((float(current), float(width)) for current, width in table)
    for current, width in rows:
        if amps <= current + 1e-12:
            return width
    return rows[-1][1]


def cut_off(island, source: Sequence[float], ends: Sequence[dict], width: float) -> Tuple[bool, List[List[int]], list, List[int]]:
    """The island shrunk by half of `width`: (the source hangs on nothing, the groups of ends - by index - that no
    longer hang on the source, the shrunk pieces, the numbers of the pieces the source hangs on)."""
    parts = _parts(island.buffer(-width / 2.0))
    reach = width / 2.0 + REACH_MM

    def near(at) -> List[int]:
        spot = Point(float(at[0]), float(at[1]))
        return [number for number, part in enumerate(parts) if part.distance(spot) <= reach]

    home = near(source)
    groups: Dict[object, List[int]] = {}
    for index, end in enumerate(ends):
        mine = near(end["at"])
        if set(home) & set(mine):
            continue
        groups.setdefault(min(mine) if mine else ("alone", index), []).append(index)
    return not home, list(groups.values()), parts, home


def carries(island, source: Sequence[float], ends: Sequence[dict], table: Sequence[Sequence[float]]) -> dict:
    """Each neck against the current through it (module text). `ends`: [{"at": [x, y], "amps", "name"?}]; `table`:
    [[amps, width_mm], ...]. -> {"ok", "failures": [...], "widths_asked", "total_amps"}"""
    total = sum(float(end.get("amps") or 0.0) for end in ends)
    most = max([float(current) for current, _width in table] or [0.0])     # the rail's whole current: no neck carries more
    asked = sorted({round(float(width), 4) for _current, width in table})
    failures, seen = [], set()
    for width in asked:
        choked, groups, parts, home = cut_off(island, source, ends, width)
        if choked:
            groups = [list(range(len(ends)))]
        for group in groups:
            amps = sum(float(ends[index].get("amps") or 0.0) for index in group)
            needed = needed_for(table, amps)
            key = tuple(group)
            if needed + 1e-9 < width or key in seen:
                continue
            seen.add(key)
            at = None
            if not choked and home:                           # where: between what the source holds and what the group holds
                here = unary_union([parts[number] for number in home])
                spots = [Point(float(ends[index]["at"][0]), float(ends[index]["at"][1])) for index in group]
                reach = width / 2.0 + REACH_MM
                held = [part for part in parts if any(part.distance(spot) <= reach for spot in spots)]
                there = unary_union(held) if held else unary_union(spots)
                a, b = nearest_points(here, there)
                at = [round((a.x + b.x) / 2.0, 4), round((a.y + b.y) / 2.0, 4)]
            failures.append({"ends": [[float(ends[index]["at"][0]), float(ends[index]["at"][1])] for index in group],
                             "names": [str(ends[index].get("name") or "") for index in group], "amps": round(amps, 6),
                             "judged_amps": round(min(amps, most), 6),      # the current the neck was judged with (D-025)
                             "assumed": sum(1 for index in group if ends[index].get("assumed")),
                             "needed_mm": needed, "cut_at_mm": width, "source_choked": choked, "at": at})
    return {"ok": not failures, "failures": failures, "widths_asked": asked, "total_amps": round(total, 6)}


def _joins_all(island, points: Sequence[Sequence[float]], width: float, reach: float) -> bool:
    """Does the island, shrunk by half of `width`, still hold every point in one piece?"""
    parts = _parts(island.buffer(-width / 2.0))
    if not parts:
        return False
    owner: Optional[set] = None
    for at in points:
        spot = Point(float(at[0]), float(at[1]))
        near = {number for number, part in enumerate(parts) if part.distance(spot) <= reach}
        owner = near if owner is None else (owner & near)
        if not owner:
            return False
    return True


def narrowest(island, points: Sequence[Sequence[float]], needed: float) -> dict:
    """The narrowest place on the way between the points, to 0.01 mm: the largest width at which the shrunk island
    still joins them all (searched between 0.02 mm and four times the needed width; `at_least`: wider than that)."""
    reach = needed / 2.0 + REACH_MM
    if not _joins_all(island, points, 0.02, reach):
        return {"ok": False, "narrowest_mm": 0.0, "needed_mm": needed, "at_least": False}
    low, high = 0.02, max(needed * 4.0, 0.1)
    if _joins_all(island, points, high, reach + high / 2.0):
        return {"ok": True, "narrowest_mm": round(high, 2), "needed_mm": needed, "at_least": True}
    while high - low > STEP_MM:
        middle = (low + high) / 2.0
        if _joins_all(island, points, middle, reach + middle / 2.0):
            low = middle
        else:
            high = middle
    return {"ok": low + 1e-9 >= needed, "narrowest_mm": round(low, 2), "needed_mm": needed, "at_least": False}


def figures(tree, width_of) -> dict:
    """What a rail's tree (pcbx.power.planner.Tree) gives the measure: its source (the root terminal), its ends (the
    other terminals it joined, each with the current it brought - 0 A where its copper group was there already) and
    the table of widths for the currents that flow in it (`width_of(amps) -> mm`: the registry's `region.width`):
    every end's own, every branch's sum, the rail's whole. A rail without a current has no table."""
    rail = tree.rail
    if tree.root is None:
        return {"source": None, "source_name": None, "ends": [], "widths": None}
    root = rail.terminals[tree.root]
    ends = [{"name": rail.terminals[index].name, "at": [float(rail.terminals[index].at[0]), float(rail.terminals[index].at[1])],
             "amps": round(float(tree.joined[index] or 0.0), 6)}
            for index in sorted(tree.joined) if index != tree.root]
    widths = None
    if rail.amps:
        whole = float(rail.amps)
        currents = {round(min(whole, float(end["amps"])), 6) for end in ends if end["amps"] > 0.0}
        currents |= {round(min(whole, float(chain["amps"])), 6) for chain in tree.chains() if chain.get("amps")}
        currents.add(round(whole, 6))
        widths = _no_current(ends) + [[amps, round(float(width_of(amps)), 4)] for amps in sorted(currents)]
    return {"source": [float(root.at[0]), float(root.at[1])], "source_name": root.name, "ends": ends, "widths": widths}


def _no_current(ends: Sequence[dict]) -> List[List[float]]:
    """The first row of a table where an end draws nothing (its copper group's current is counted at another end, or
    it is a capacitor's): 0 A asks for no width. Without it the table's first row would be asked of such an end - on
    the owner's H743 "0 A to 7 ends need 2.33 mm" (MEASURED 2026-12-07) - by this module and by the CHECKER's measure
    alike, which reads the same table."""
    return [[0.0, 0.0]] if any(float(end.get("amps") or 0.0) <= 0.0 for end in ends) else []


def figures_of(listed: Sequence[dict], width_of, whole: Optional[float]) -> dict:
    """The same for a rail that has no tree - a plane, a zone the designer drew: from its terminals as
    pcbx.power.regions.terminals lists them. The source is the terminal with the largest current (the first by name
    among equals); every other copper group is an end with its current once (its first terminal by name), the
    group's other terminals and those of the source's group with 0 A."""
    listed = sorted(listed, key=lambda terminal: terminal["name"])
    if len(listed) < 2:
        return {"source": None, "source_name": None, "ends": [], "widths": None}
    root = max(listed, key=lambda terminal: float(terminal.get("amps") or 0.0))      # (max keeps the first of equals)
    seen = {root["group"]}
    ends = []
    for terminal in listed:
        if terminal is root:
            continue
        first = terminal["group"] not in seen
        seen.add(terminal["group"])
        ends.append({"name": terminal["name"], "at": [float(terminal["at"][0]), float(terminal["at"][1])],
                     "amps": round(float(terminal.get("amps") or 0.0), 6) if first else 0.0,
                     "assumed": bool(first and terminal.get("assumed") and float(terminal.get("amps") or 0.0) > 0.0)})
    widths = None
    if whole:
        whole = float(whole)
        currents = {round(min(whole, end["amps"]), 6) for end in ends if end["amps"] > 0.0} | {round(whole, 6)}
        widths = _no_current(ends) + [[amps, round(float(width_of(amps)), 4)] for amps in sorted(currents)]
    return {"source": [float(root["at"][0]), float(root["at"][1])], "source_name": root["name"], "ends": ends, "widths": widths}


def measure(filled, rails: Sequence[dict]) -> dict:
    """The rails of a result of pcbx.power.regions on the board as KiCad filled it (module text). A rail is {"net",
    "layer", "source": [x, y] | None, "ends": [{"at", "amps", "name"}], "widths": [[amps, mm], ...] | None}."""
    regions = []
    for rail in rails:
        net, layer = rail["net"], rail["layer"]
        islands, zones = [], 0
        for zone in filled.copper_zones:
            if zone.net == net and layer in zone.layers:
                islands += _parts(zone.fill(layer))
                zones += 1
        if zones > 1 and len(islands) > 1:                     # B-213: a region and its margin are two zones of one net -
            islands = solid_parts(as_one_copper(islands))       # where their fills meet they are ONE piece of copper
        row = {"net": net, "layer": layer, "pieces": len(islands), "one_piece": len(islands) == 1, "amps": rail.get("amps"),
               "ends": len(rail.get("ends") or []),
               "assumed_ends": sum(1 for end in rail.get("ends") or [] if end.get("assumed")),
               "carries": None, "narrowest": None, "said": ""}
        regions.append(row)
        source, ends, table = rail.get("source"), rail.get("ends") or [], rail.get("widths")
        if not islands:
            row["said"] = "KiCad's fill has no copper of the rail on this layer"
            continue
        if len(islands) != 1:
            # which terminals stand on which piece: the pieces are fed apart, and the owner has to know which
            named = ([{"name": rail.get("source_name") or "the source", "at": source}] if source is not None else []) + list(ends)
            row["islands"] = [{"area_mm2": round(float(island.area), 3),
                               "terminals": sorted(str(end.get("name") or "") for end in named
                                                    if island.distance(Point(float(end["at"][0]), float(end["at"][1]))) <= REACH_MM)}
                              for island in sorted(islands, key=lambda part: -part.area)]
            row["said"] = (f"{len(islands)} islands of {net} on {layer}: the region is not one piece ("
                           + ", ".join(f"{len(piece['terminals'])} terminal(s) on {piece['area_mm2']:g} mm2" for piece in row["islands"][:6])
                           + ")")
            continue
        if source is None or not ends:
            row["said"] = "the rail has no source and ends to measure between (fewer than two terminals joined)"
            continue
        points = [source] + [end["at"] for end in ends]
        if not table:
            row["narrowest"] = narrowest(islands[0], points, 0.2)
            row["said"] = ("no current known for the rail: its necks cannot be judged against a current - the narrowest place "
                           "between its terminals is reported (give the current in currents.yaml)")
            continue
        row["carries"] = carries(islands[0], source, ends, table)
        whole = max(float(width) for _current, width in table)
        row["narrowest"] = narrowest(islands[0], points, whole)       # reported: it judges nothing (D-025)
        if not row["carries"]["ok"]:
            worst = row["carries"]["failures"][0]
            row["said"] = (f"{worst['judged_amps']:g} A to {len(worst['ends'])} end(s) need {worst['needed_mm']:g} mm (IPC-2152 for "
                           f"that current) and are cut off from the source at {worst['cut_at_mm']:g} mm"
                           + (" - the source itself stands on less" if worst["source_choked"] else "")
                           + (f"; {row['assumed_ends']} of the rail's {row['ends']} ends have no current of their own and are "
                              f"read with the rail's whole {float(rail.get('amps') or 0.0):g} A (give each pin's current in "
                              f"currents.yaml `pads:`)" if row["assumed_ends"] else ""))
    return {"regions": regions,
            "ok": all(row["one_piece"] and (row["carries"] is None or row["carries"]["ok"]) for row in regions),
            "not_one_piece": [f"{row['net']}@{row['layer']}" for row in regions if not row["one_piece"]],
            "below": [f"{row['net']}@{row['layer']}" for row in regions if row["carries"] is not None and not row["carries"]["ok"]]}
