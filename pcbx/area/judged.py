"""
pcbx.area.judged - what the gate's verdict means for the proof of an area (task A-116; decisions D-063, D-064).

    told = judged.read(verdict, leaving=[nets with a current that leave the area])
    rows = judged.failing(told)                 # the failing rows of the proof for what the gate refuses

`pcbx area prove` asks the gate ONCE, on the board that passed the route and KiCad's DRC: pcbx.gate.judge(input board,
the proof's board, new_items = the copper the proof laid, moved_parts = the parts it nudged). The gate judges a
board that is to be PUBLISHED; a proof's board has ONE area routed. So its verdict is read rule by rule:

  BREAKS         a finding of a hard rule on the proof's own copper (the gate names findings on new copper only; what
                 the input brought is `inherited`): the area is NOT PROVEN, one failing row a net, the row names the
                 rule and carries the judge's own sentence.
  PUT OFF        to the board-level job, where the gate judges the board that is whole - NAMED, never silent:
                 HR-PWR-01 (c), the COUNT OF VIAS of a layer change. The judge counts all vias between one piece of
                 copper and the rest; on a proof's board a pour has the vias of ONE area (esc_gate_driver: 6 where 16
                 are needed - a count no area can meet). Each row says what the whole board still OWES that piece
                 (`owes` = needs - vias; pcbx.power.stitch pays it at the board job, B-314). One list, two users:
                 pcbx.fanout.first's `counts_put_off` has the same keys.
  JUDGED AGAIN   on the board: every net with a current that leaves the area. A bridge - a track or a single via that
                 is the only way - is read with the smaller sum of pad currents on its two sides FROM THE COPPER AS IT
                 STANDS; in an area the far side ends at the exit, so a pass here is a lower bound, not a promise.
  SET APART      HR-OUT-03: KiCad's DRC per type is the proof's own comparison, with the exits' dangling ends set
                 apart (D-039) - the gate does not know an exit.

WHICH FINDING IS A VIA COUNT. The gate says it itself where it carries `rows` (K-024: one row a finding - {"text",
"kind", "nets", "uuids", "parts", "squeezed"}; HR-PWR-01's kinds are "track", "neck" and "vias", and a "vias" row has
its numbers: "at", "vias", "drill", "amps", "needs", "why"). A gate without `rows` is read by its sentence -
"<net> at (x, y): N via(s) of D mm drill for A A (<why>), M needed" (`VIA_COUNT`; a test pins the pattern to the
judge's source). Nothing here judges: the verdict is the gate's, this module only sorts it.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional

SET_APART = ("HR-OUT-03",)
REASON = "refused_by_the_gate"        # the reason of a failing row of the proof that the gate made
PUT_OFF_RULE, PUT_OFF_KIND = "HR-PWR-01", "vias"
# the gate's own words for a via count (pcbx.checker.gate.rule_pwr_01, (c))
VIA_COUNT = re.compile(r"^(?P<net>.+) at \((?P<x>-?\d+(?:\.\d+)?), (?P<y>-?\d+(?:\.\d+)?)\): (?P<vias>\d+) via\(s\) of "
                       r"(?P<drill>\d+(?:\.\d+)?) mm drill for (?P<amps>[-+0-9.eE]+) A \((?P<why>.*)\), (?P<needs>\d+) needed")
LOWER_BOUND = ("a bridge is read with the pad currents of the copper as it stands, and the far side of this net ends at "
               "the area's exit: a pass on the area's board is a lower bound, the board-level job judges it again")


def _put_off(rule: str, net: str, at, vias, amps, needs, why) -> dict:
    vias, needs = int(vias), int(needs)
    return {"rule": rule, "what": "via_count", "net": str(net), "at": [float(at[0]), float(at[1])], "vias": vias,
            "amps": float(amps), "needs": needs, "owes": max(needs - vias, 0), "why": str(why)}


def via_count(rule: str, item: str) -> Optional[dict]:
    """The put-off row of one finding read by its SENTENCE (a gate without `rows`), or None where the finding is no
    via count."""
    found = VIA_COUNT.match(str(item)) if rule == PUT_OFF_RULE else None
    if found is None:
        return None
    return _put_off(rule, found.group("net"), (found.group("x"), found.group("y")), found.group("vias"),
                    found.group("amps"), found.group("needs"), found.group("why"))


def via_count_of(rule: str, row: dict) -> Optional[dict]:
    """The put-off row of one finding as the gate's own `rows` tell it (K-024), or None where it is no via count."""
    if rule != PUT_OFF_RULE or row.get("kind") != PUT_OFF_KIND:
        return None
    nets = [str(net) for net in row.get("nets") or []]
    if not nets or row.get("at") is None or row.get("needs") is None or row.get("vias") is None:
        return via_count(rule, str(row.get("text", "")))        # a row without its numbers: its sentence has them
    return _put_off(rule, nets[0], row["at"], row["vias"], row.get("amps") or 0.0, row["needs"], row.get("why") or "")


def _own(entry: dict) -> List[dict]:
    """The findings of one break, one a row: {"text", "nets", "uuids", "parts", "off": the put-off row | None}. From the
    gate's `rows` where it carries them, else from `items` - then what a finding blames is the break's (the union)."""
    rule = str(entry.get("rule"))
    rows = entry.get("rows")
    if isinstance(rows, list) and rows:
        return [{"text": str(row.get("text", "")), "nets": [str(net) for net in row.get("nets") or []],
                 "uuids": [str(uuid) for uuid in row.get("uuids") or []], "parts": [str(part) for part in row.get("parts") or []],
                 "off": via_count_of(rule, row)} for row in rows if isinstance(row, dict)]
    items = [str(item) for item in entry.get("items") or []]
    if not items:                                              # a judge that lists no findings (kind "drc only"): its
        items = [str(entry.get("detail", ""))]                 # one sentence stands, and nothing is read out of it
        return [{"text": items[0], "nets": None, "uuids": None, "parts": None, "off": None}]
    return [{"text": item, "nets": None, "uuids": None, "parts": None, "off": via_count(rule, item)} for item in items]


def read(verdict: dict, leaving: Iterable[str] = ()) -> dict:
    """The gate's verdict as the proof reads it (module text) -> {"asked": True, "ok", "by", "kind", "breaks": [{"rule",
    "items", "nets", "uuids", "parts"}], "put_off": [...], "judged_again_on_the_board": [{"net", "why"}],
    "set_apart": [rules], "inherited": n}. `ok`: no break is left once the put-off counts are taken out and HR-OUT-03
    is set apart."""
    breaks, put_off, apart = [], [], []
    for entry in verdict.get("breaks") or []:
        rule = str(entry.get("rule"))
        if rule in SET_APART:
            apart.append(rule)
            continue
        findings = _own(entry)
        off = [finding["off"] for finding in findings if finding["off"] is not None]
        kept = [finding for finding in findings if finding["off"] is None]
        put_off.extend(off)
        if not kept:
            continue
        if all(finding["nets"] is not None for finding in kept):       # the gate said what EACH finding blames
            nets = sorted({net for finding in kept for net in finding["nets"]})
            uuids = sorted({uuid for finding in kept for uuid in finding["uuids"]})
            parts = sorted({part for finding in kept for part in finding["parts"]})
        else:                                                  # the break's own lists: the union over all its findings -
            gone = {row["net"] for row in off}                 # a net that only a put-off count names is left out
            texts = [finding["text"] for finding in kept]
            nets = [str(net) for net in entry.get("nets") or [] if any(str(net) in text for text in texts) or net not in gone]
            uuids, parts = [str(uuid) for uuid in entry.get("uuids") or []], [str(part) for part in entry.get("parts") or []]
        breaks.append({"rule": rule, "items": [finding["text"] for finding in kept], "nets": nets, "uuids": uuids,
                       "parts": parts})
    put_off.sort(key=lambda row: (row["rule"], row["net"], row["at"]))
    return {"asked": True, "ok": not breaks, "by": verdict.get("by"), "kind": verdict.get("kind"),
            "breaks": breaks, "put_off": put_off,
            "judged_again_on_the_board": [{"net": net, "why": LOWER_BOUND} for net in sorted(set(leaving))],
            "set_apart": sorted(set(apart)), "inherited": len(verdict.get("inherited") or [])}


def failing(told: dict) -> List[dict]:
    """The failing rows of the proof for what the gate refuses: one a net and rule (a break that names no net: one row
    with the net '(the gate names none)'), each with the judge's own sentence."""
    rows: List[dict] = []
    seen: Dict[tuple, bool] = {}
    for entry in told.get("breaks") or []:
        nets = list(entry.get("nets") or []) or ["(the gate names none)"]
        for net in nets:
            if (net, entry["rule"]) in seen:
                continue
            seen[(net, entry["rule"])] = True
            own = [item for item in entry["items"] if net in item] or entry["items"]
            rows.append({"net": net, "ends": [], "reason": REASON, "said": f"{entry['rule']}: {own[0]}"
                         + (f" (and {len(own) - 1} more)" if len(own) > 1 else ""),
                         "cut": {"between": [f"rule:{entry['rule']}"], "room_mm": None, "needed_mm": None, "layer": None,
                                 "at": None},
                         "hemmed_by": [f"rule:{entry['rule']}"], "tried": []})
    return rows


__all__ = ["LOWER_BOUND", "PUT_OFF_KIND", "PUT_OFF_RULE", "REASON", "SET_APART", "VIA_COUNT", "failing", "read",
           "via_count", "via_count_of"]
