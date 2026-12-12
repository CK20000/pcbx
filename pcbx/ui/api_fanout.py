"""
pcbx.ui.api_fanout - the Fan-out panel's endpoint /api/ext/fanout (task B-805): `pcbx fanout` in the page.

GET  ?what=plan[&in_pad=yes|no][&refs=U1,U2]   `pcbx fanout table`: where an inward fan-out fits, the decision per
                                 IC footprint with its reason, as a view {state, intro, lines, tiles, tables, actions,
                                 jobs, highlight}; state "working" at first
GET  ?what=jobs | job&name=N     the fan-out jobs and one of them (pcbx.ui.tooljobs)
GET  ?what=picture[&name=N]      {"svg"}: the board with its ICs lit, or a job's result with the new stubs and vias lit
POST {"do": "run", "scope": "supply"|"all", "in_pad": "yes"|"no"|"", "refs": "U1,U2"}
                                 pin, stub under the body, via for the pins (a job; KiCad judges)
POST {"do": "stop" | "open", "name"}
"""
from __future__ import annotations

from .tooljobs import Tool, judge_line, line, mm, table, tile

INTRO = ("For every IC, whether its pins can reach a via UNDER the part's body (a stub from the pin, "
         "a via in the free middle or in the pad), so the field around the part stays free for routing.")
VERDICT_WORDS = {"inward": "inward", "inward_via_in_pad": "via in pad", "exposed_pad": "exposed pad",
                 "dog_bone": "dog bone", "outward": "outward (escapes around the part)"}
TEST_WORDS = {"edge": "the board edge is in the way", "foreign_copper": "other copper is in the way",
              "keepout": "a keep-out area is in the way", "body": "no room under the part",
              "clearance": "too close to other copper"}


def _flag_words(values: dict):
    words = []
    in_pad = str(values.get("in_pad") or "").lower()
    if in_pad in ("yes", "true", "1"):
        words.append("--in-pad")
    elif in_pad in ("no", "false", "0"):
        words.append("--no-in-pad")
    refs = values.get("refs") or ""
    if isinstance(refs, list):
        refs = ",".join(refs)
    refs = ",".join(r.strip() for r in str(refs).split(",") if r.strip())
    if refs:
        words += ["--ref", refs]
    return words


def _plan_words(query: dict):
    flat = {key: (value[0] if isinstance(value, list) and value else value) for key, value in (query or {}).items()}
    return ["table"] + _flag_words(flat)


def _plan_view(result: dict) -> dict:
    rows = result.get("rows") or []
    counts = result.get("verdicts") or {}
    view = {"intro": INTRO, "lines": [], "tiles": [], "tables": []}
    view["tiles"] = [tile("ICs", result.get("footprints", len(rows)))]
    for key, words in VERDICT_WORDS.items():
        if counts.get(key):
            view["tiles"].append(tile(words.capitalize(), counts[key], tone="warn" if key == "outward" else "ok"))
    view["tiles"].append(tile("Vias in pads", "allowed" if result.get("in_pad") else "not allowed",
                              f"your fab's rules: {result.get('profile')}" if result.get("profile") else ""))
    fit = [r for r in rows if r.get("verdict") != "outward"]
    if not rows:
        view["lines"].append(line("info", "This board has no IC to fan out."))
    elif not fit:
        view["lines"].append(line("warn", "No IC can fan out under its body: each one escapes around the part "
                                          "(the reasons are in the table)."))
    view["tables"].append(table(
        "ICs", ["Part", "Side", "Package", "Pins", "Pitch mm", "Decision", "Vias that fit", "Why"],
        [[r.get("ref"), r.get("side"), r.get("package"), r.get("pins"), mm(r.get("pitch_mm")),
          VERDICT_WORDS.get(r.get("verdict"), r.get("verdict")), r.get("vias_fit"), r.get("reason")] for r in rows],
        numeric=[3, 4, 6]))
    view["actions"] = [
        {"do": "run", "label": "Fan out", "primary": True, "disabled": not fit,
         "why_not": ("nothing to fan out: the board has no IC" if not rows else
                     "nothing to fan out: no IC can fan out under its body (the reasons are in the table)")
         if not fit else "",
         "hint": "pin, stub under the body and via for each pin, on a copy; KiCad judges the result",
         "fields": [
             {"name": "scope", "label": "Pins", "kind": "choice", "value": "supply",
              "choices": [["supply", "supply and ground"], ["all", "every connected pin"]]},
             {"name": "in_pad", "label": "Via in pad", "kind": "choice", "value": "",
              "choices": [["", "as the profile says"], ["yes", "allowed"], ["no", "not allowed"]]},
             {"name": "refs", "label": "Only these parts", "kind": "text", "value": "",
              "placeholder": "comma separated; empty: every IC"}]},
    ]
    view["highlight"] = [r.get("ref") for r in fit if r.get("ref")]
    return view


def _highlight(result: dict):
    return [r.get("ref") for r in result.get("rows") or [] if r.get("verdict") != "outward" and r.get("ref")]


def _unserved(answer: dict):
    """[(part, pin, net, plain why, test)] of the pins that got no via."""
    out = []
    for part in answer.get("parts") or []:
        for pin in part.get("unserved") or []:
            pad = str(pin.get("pad") or "")
            test = ((pin.get("first_failed") or {}).get("test") or "")
            out.append((part.get("ref") or pad.split(".")[0], pad, pin.get("net") or "",
                        TEST_WORDS.get(test, str(pin.get("reason") or "no place for a via")), test))
    return out


def _main_reason(answer: dict) -> str:
    missing = _unserved(answer)
    if not missing:
        return ""
    edge = sorted({ref for ref, _, _, _, test in missing if test == "edge"})
    if edge and len(edge) == len({ref for ref, *_ in missing}):
        return (f"{', '.join(edge)} {'is' if len(edge) == 1 else 'are'} not inside the board yet - place "
                f"{'it' if len(edge) == 1 else 'them'} first (Start place), then fan out")
    counts = {}
    for _, _, _, why, _ in missing:
        counts[why] = counts.get(why, 0) + 1
    why, count = max(counts.items(), key=lambda item: item[1])
    return f"{why} ({count} pin{'s' if count != 1 else ''})"


def _outcome(answer) -> dict:
    """What the fan-out achieved: never "done" for 0 of N pins."""
    if not isinstance(answer, dict):
        return {"level": "warn", "text": "The fan-out gave no answer."}
    totals = answer.get("totals") or {}
    pins = int(totals.get("pins") or 0)
    made = min(pins, int(totals.get("served") or 0) + int(totals.get("kept") or 0))
    vias = int(totals.get("vias") or 0)
    if not pins:
        return {"level": "warn", "text": "No pin to fan out: the parts asked have no pin of this kind."}
    if made == pins:
        return {"level": "ok", "text": f"{made} of {pins} pins have their via ({vias} new via{'s' if vias != 1 else ''})."}
    reason = _main_reason(answer)
    if made == 0:
        return {"level": "stop", "text": f"0 of {pins} pins got a via: {reason}."}
    return {"level": "warn", "text": f"{made} of {pins} pins got a via; {pins - made} did not: {reason}."}


def _job_view(answer, row) -> dict:
    view = {"lines": [], "tiles": [], "tables": [], "details": []}
    if not isinstance(answer, dict):
        return view
    totals = answer.get("totals") or {}
    pins = int(totals.get("pins") or 0)
    made = min(pins, int(totals.get("served") or 0) + int(totals.get("kept") or 0))
    verdict = _outcome(answer)
    view["verdict"] = verdict
    view["tiles"] = [tile("Pins with a via", f"{made} of {pins}",
                          tone="ok" if pins and made == pins else ("stop" if not made else "warn")),
                     tile("New vias", totals.get("vias", 0)),
                     tile("Parts", totals.get("parts", 0))]
    if isinstance(answer.get("judge"), dict):
        view["lines"].append(judge_line(answer["judge"]))
    missing = _unserved(answer)
    if missing:
        view["tables"].append(table("Pins without a via", ["Pin", "Connection", "Why"],
                                    [[pad, net, why] for _, pad, net, why, _ in missing]))
    for record in answer.get("parameters") or []:
        if isinstance(record, dict):
            view["details"].append(f"{record.get('key')} = {record.get('value')} {record.get('unit') or ''}: "
                                   f"{record.get('reason') or ''}")
    return view


def _run_words(body: dict):
    scope = body.get("scope") if body.get("scope") in ("supply", "all") else "supply"
    return ["--scope", scope] + _flag_words(body)


TOOL = Tool("fanout", _plan_words, _plan_view, _job_view,
            actions={"run": ("run", _run_words, "fan out")}, highlight=_highlight, outcome=_outcome)


def get(board_path, query):
    out = TOOL.get(board_path, query)
    if out.get("state") == "done" and out.get("tables"):
        try:                                   # an IC beside the board cannot fan out: say so before the run
            from .draw import parts_over_edge
            ics = {row[0] for row in out["tables"][0]["rows"]}
            away = sorted(r["ref"] for r in parts_over_edge(board_path) if r["ref"] in ics and r["state"] == "off")
        except Exception:
            away = []
        if away:
            out["lines"].insert(0, line("warn", f"{', '.join(away)} {'is' if len(away) == 1 else 'are'} not on the "
                                                "board yet: a fan-out needs the part inside the outline - run Place "
                                                "first, then fan out."))
    return out


def post(board_path, body):
    return TOOL.post(board_path, body)
