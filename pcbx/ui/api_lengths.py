"""
pcbx.ui.api_lengths - the Lengths panel's endpoint /api/ext/lengths (task B-805): `pcbx tune` in the page.

GET  ?what=plan                  `pcbx tune groups`: the high-speed groups of the board (pairs, buses), each one's
                                 tolerance by calculation with its source, and how the routed board stands against
                                 them (every net's length, skew, inside / outside), as a view {state, intro, lines,
                                 tiles, tables, actions, jobs}; state "working" at first
GET  ?what=jobs | job&name=N     the rules / tuning / KiCad-length jobs and one of them (pcbx.ui.tooljobs)
GET  ?what=picture[&name=N]      {"svg"}: the board, or a job's result with the new meanders lit
POST {"do": "rules"}             the groups' length and skew rules written into a copy of the project
POST {"do": "run", "keep_partial": bool, "locked": bool}   lengthen the shorter nets by meanders (KiCad judges)
POST {"do": "kicad"}             the lengths as KiCad 9's own DRC counts them, on a copy, beside pcbx's
POST {"do": "stop" | "open", "name"}
"""
from __future__ import annotations

from .tooljobs import Tool, generic_view, judge_outcome, line, mm, net_name, table, tile

INTRO = ("The board's high-speed groups - differential pairs and buses - with the tolerance each may differ "
         "by (from its interface's timing budget and the layer's delay), and how the routed nets stand against it.")
KIND_WORDS = {"pair_skew": "pair skew", "match": "matched group", "window": "length window"}


def _plan_words(query: dict):
    return ["groups"]


def _plan_view(result: dict) -> dict:
    groups = result.get("groups") or []
    account = result.get("account") or {}
    rows = {r.get("id"): r for r in account.get("rows") or []}
    not_held = {r.get("id"): r.get("why") for r in account.get("not_held") or []}
    view = {"intro": INTRO, "lines": [], "tiles": [], "tables": []}
    outside = account.get("groups_outside") or 0
    view["tiles"] = [
        tile("Groups", len(groups)),
        tile("With a tolerance", result.get("with_rule", sum(1 for g in groups if g.get("rule")))),
        tile("Inside", account.get("groups_inside", 0), tone="ok" if account.get("groups_inside") else ""),
        tile("Outside", outside, tone="stop" if outside else ""),
        tile("With an open net", account.get("groups_with_an_open_net", 0),
             tone="warn" if account.get("groups_with_an_open_net") else ""),
    ]
    if not groups:
        view["lines"].append(line("info", "pcbx found no high-speed group on this board, so there is nothing to "
                                          "match. It finds pairs and buses by their names (USB_D+ / USB_D-, "
                                          "..._P / ..._N, DQ0 ... DQ7) or by a KiCad net class: name the nets so in "
                                          "the schematic, save, then press Refresh."))
    for name in result.get("unnamed") or []:
        view["lines"].append(line("info", f"A group pcbx could not name: {name}"))
    group_rows = []
    for group in groups:
        found = rows.get(group.get("id")) or {}
        if found:
            state = "inside" if found.get("ok") else ("open net" if found.get("open") else "outside")
        else:
            state = "no rule" if not group.get("rule") else "not routed"
        reason = group.get("reason") or {}
        group_rows.append([group.get("what") or group.get("id"), KIND_WORDS.get(group.get("kind"), group.get("kind")),
                           ", ".join(net_name(n) for n in group.get("nets") or []), mm(group.get("tolerance_mm")),
                           mm(found.get("spread_mm")) if found else "", state,
                           not_held.get(group.get("id")) or reason.get("said") or reason.get("formula") or ""])
    view["tables"].append(table("Groups", ["Group", "Kind", "Nets", "Tolerance mm", "Spread mm", "State", "Why"],
                                group_rows, numeric=[3, 4]))
    net_rows = []
    for group_id, found in rows.items():
        for net in found.get("nets") or []:
            net_rows.append([net_name(group_id), net_name(net.get("net")), mm(net.get("length_mm")), mm(net.get("skew_mm")),
                             net.get("state"), mm(net.get("by_mm")) if net.get("by_mm") else ""])
    if net_rows:
        view["tables"].append(table("Nets", ["Group", "Net", "Length mm", "Skew mm", "State", "Short by mm"],
                                    net_rows, numeric=[2, 3, 5]))
    held = [g for g in groups if g.get("rule")]
    why_not = "" if held else ("nothing to tune: the board has no high-speed group" if not groups else
                               "nothing to tune: every group's nets can differ more than this board makes them "
                               "differ (the reasons are in the table)")
    view["actions"] = [
        {"do": "run", "label": "Tune the lengths", "primary": True, "disabled": not held, "why_not": why_not,
         "hint": "meanders on the shorter nets of every group with a rule, on a copy; KiCad judges the result",
         "fields": [{"name": "keep_partial", "label": "A net that does not get there keeps its bumps", "kind": "tick",
                     "value": False},
                    {"name": "locked", "label": "Locked tracks of the groups may be bent too", "kind": "tick",
                     "value": False}]},
        {"do": "rules", "label": "Write the rules", "disabled": not held, "why_not": why_not,
         "hint": "the groups' length and skew rules for KiCad's DRC, into a copy of the project"},
        {"do": "kicad", "label": "Lengths as KiCad counts them",
         "hint": "KiCad 9's own DRC length of every net, on a copy, beside pcbx's count"},
    ]
    return view


def _job_view(answer, row) -> dict:
    view = generic_view(answer)
    if isinstance(answer, dict) and isinstance(answer.get("lengths"), dict):
        lengths = answer["lengths"]
        kicad = answer.get("kicad") or {}
        rows = []
        differs = {str(d.get("net") if isinstance(d, dict) else d) for d in answer.get("differs") or []}
        for net, value in sorted(lengths.items()):
            total = value.get("total_mm") if isinstance(value, dict) else value
            theirs = kicad.get(net) if isinstance(kicad, dict) else None
            if isinstance(theirs, dict):
                theirs = theirs.get("total_mm")
            vias = value.get("vias") if isinstance(value, dict) else ""
            rows.append([net_name(net), mm(total), mm(theirs) if theirs is not None else "", vias,
                         "differs" if net in differs else ""])
        view["tables"] = [t for t in view["tables"] if t["title"] not in ("lengths", "total mm", "kicad")]
        view["tables"].insert(0, table("Lengths", ["Net", "pcbx mm", "KiCad mm", "Vias", ""], rows, numeric=[1, 2, 3]))
        view["tiles"] = [t for t in view["tiles"] if not t["label"].startswith(("lengths", "total mm", "kicad"))]
        if "answered" in answer:
            view["lines"].insert(0, line("ok" if not differs else "warn",
                                         f"KiCad counted {answer.get('answered')} of {answer.get('asked')} nets; "
                                         + (f"{len(differs)} differ from pcbx's count" if differs
                                            else "every one as pcbx counts it")))
    return view


def _run_words(body: dict):
    words = []
    if body.get("keep_partial"):
        words.append("--keep-partial")
    if body.get("locked"):
        words.append("--locked")
    return words


TOOL = Tool("tune", _plan_words, _plan_view, _job_view,
            actions={"run": ("run", _run_words, "tune the lengths"),
                     "rules": ("rules", lambda body: [], "write the rules"),
                     "kicad": ("length", lambda body: ["--kicad"], "lengths as KiCad counts them")},
            outcome=judge_outcome)


def get(board_path, query):
    return TOOL.get(board_path, query)


def post(board_path, body):
    return TOOL.post(board_path, body)
