"""
pcbx.ui.api_power - the Power panel's endpoint /api/ext/power (task B-805): `pcbx power` in the page.

GET  ?what=plan                  `pcbx power layers`: the role of every copper layer and how every supply rail is
                                 carried (track or region, its layer, the current and width it is sized for), as a
                                 view {state, intro, lines, tiles, tables, actions, jobs}; state "working" at first
GET  ?what=jobs | job&name=N     the build / follow jobs and one of them (pcbx.ui.tooljobs)
GET  ?what=picture[&name=N][&layers=all]   {"svg", "layers"}: the board, or a job's result with the regions lit -
                                 on the plan's region layer(s) alone unless layers=all
POST {"do": "build", "nets": "a,b"}   shape the regions of the plan's rails from their vias (a job; KiCad fills)
POST {"do": "follow"}            re-shape the regions after vias moved, came or went
POST {"do": "stop" | "open", "name"}
"""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Dict, Optional

from .tooljobs import Tool, generic_view, judge_outcome, line, mm, table, tile

ROLE_WORDS = {"signal": "signals", "signal_no_fast": "signals (no fast ones)", "gnd_plane": "ground plane",
              "power_regions": "supply regions", "power_plane": "supply plane", "plane": "plane",
              "mixed": "signals and supply regions"}
BASIS_WORDS = {"user": "your own value", "datasheet": "a value on the part (datasheet)",
               "part": "the rating of the part that feeds it", "connector": "the connector's rating",
               "sum of loads": "the sum of its loads", "ASSUMED": "assumed: nothing is known about it - give your value"}

INTRO = ("Which copper layer is a plane, which carries the regions of the rails, and how each rail is "
         "carried - a track sized for its current, or a region its parts reach through one via each.")


def _plan_words(query: dict):
    return ["layers"]


def _plan_view(result: dict) -> dict:
    rails = result.get("rails") or []
    regions = [r for r in rails if r.get("as") not in (None, "track")]
    layers = result.get("layers") or []
    view = {"intro": INTRO, "lines": [], "tiles": [], "tables": []}
    view["tiles"] = [
        tile("Copper layers", len(result.get("copper_layers") or [])),
        tile("Supply rails", len(rails)),
        tile("As regions", len(regions), "the others as tracks"),
        tile("Region layer", ", ".join(result.get("power_layers") or []) or "none",
             "no rail needs one" if not regions else "",
             tone="warn" if regions and not result.get("power_layers") else ""),
    ]
    agreement = result.get("agreement") or {}
    for side in ("layers", "rails"):
        part = agreement.get(side) or {}
        if part.get("of"):
            differ = part.get("differences") or []
            words = "; ".join(f"{d.get('net') or d.get('layer') or ''}: pcbx {_role(d.get('chosen'))}, your board "
                              f"{_role(d.get('designer'))}" for d in differ[:6])
            view["lines"].append(line("ok" if not differ else "info",
                                      f"Your board's own copper agrees with pcbx's plan on {part.get('same')} of "
                                      f"{part.get('of')} {side}" + (f" - differs: {words}" if words else "")))
    if not rails:
        view["lines"].append(line("warn", "pcbx found no supply rail on this board. It knows a supply by its name "
                                          "(+5V, VCC, VBUS ...) or by a regulator's output: name your supply nets so "
                                          "in the schematic (e.g. +250V for an HT line) and save."))
    elif not regions:
        view["lines"].append(line("info", "Every rail runs as a track sized for its current: no supply region "
                                          "to build."))
    view["tables"].append(table(
        "Layers", ["Layer", "Role", "Rails", "Why"],
        [[l.get("name"), _role(l.get("role")), ", ".join(l.get("rails") or []), _plain(l.get("reason"))]
         for l in layers]))
    view["tables"].append(table(
        "Rails", ["Rail", "Current", "Where the current comes from", "Carried as", "Layer", "Width"],
        [[r.get("net"), f"{float(r.get('amps') or 0):g} A", BASIS_WORDS.get(r.get("basis"), r.get("basis") or ""),
          "track" if r.get("as") in (None, "track") else "region", r.get("layer") or _track_layer(r),
          f"{mm(r.get('width_mm'), 2)} mm" if r.get("width_mm") else ""] for r in rails],
        numeric=[1, 5], note="pcbx's plan before a run: a run shows here the numbers it used."))
    view["details"] = [f"{r.get('net')}: {_plain(r.get('reason'))}" for r in rails if r.get("reason")]
    why_not = ""
    if not regions:
        why_not = ("nothing to build: no supply rail is carried as a region"
                   + (f" - {rails[0].get('reason')}" if rails and "copper layers" in str(rails[0].get("reason")) else
                      ("" if rails else " - the board has no supply rail")))
    view["actions"] = [
        {"do": "build", "label": "Build the regions", "primary": True, "disabled": not regions, "why_not": why_not,
         "hint": "pcbx shapes each rail's region from its vias on a copy; KiCad fills it and judges the board",
         "fields": [{"name": "nets", "label": "Only these rails", "kind": "text", "value": "",
                     "placeholder": "comma separated; empty: every rail of the plan"}]},
        {"do": "follow", "label": "Follow moved vias", "disabled": not regions,
         "why_not": "no regions to follow: the plan carries no rail as a region" if not regions else "",
         "hint": "re-shape the regions after vias moved, came or went"},
    ]
    return view


def _role(role) -> str:
    return ROLE_WORDS.get(str(role or ""), str(role or "").replace("_", " "))


def _plain(text) -> str:
    """The engine's reasons in a user's words."""
    words = str(text or "")
    for engine, user in ((" or v1's choice", " choice"), ("the designer's", "your"), ("designer's", "your"),
                         ("v1's", "pcbx's older"), ("channel(s)", "channels")):
        words = words.replace(engine, user)
    return words


def _track_layer(rail: dict) -> str:
    sized = (rail.get("width_inputs") or {}).get("layer")
    return f"signal layers (sized on {sized})" if sized else "signal layers"


# ---------------------------------------------------------------------------------------------- what the run used
def last_run(board_path) -> Optional[Path]:
    """The newest run folder of this board that wrote its currents (the numbers a run used)."""
    root = Path(board_path).resolve().parent / "pcbx_out"
    if not root.is_dir():
        return None
    found = []
    for folder in root.iterdir():
        mark = folder / "currents.yaml"
        if folder.is_dir() and mark.is_file():
            found.append((mark.stat().st_mtime, folder))
    return max(found)[1] if found else None


def _widths(rules: dict) -> Dict[str, Dict[str, float]]:
    """{net: {layer or "": width mm}} from a run's rules.json: its per-layer rules, else its net class."""
    out: Dict[str, Dict[str, float]] = {}
    for netclass in rules.get("netclasses") or []:
        for net in netclass.get("nets") or []:
            if netclass.get("track_width"):
                out.setdefault(net, {})[""] = float(netclass["track_width"])
    for rule in rules.get("custom_rules") or []:
        found = re.search(r"A\.NetName == '([^']+)'", str(rule.get("condition") or ""))
        if not found:
            continue
        for kind, limits in rule.get("constraints") or []:
            if kind == "track_width" and isinstance(limits, dict):
                value = limits.get("opt") or limits.get("min")
                try:
                    out.setdefault(found.group(1), {})[rule.get("layer") or ""] = float(str(value).replace("mm", ""))
                except ValueError:
                    continue
    return out


def run_numbers(folder: Path) -> dict:
    """What a run used: {"when", "currents": {net: {amps, basis, source}}, "layers": [...], "widths": {...}}."""
    import yaml
    currents = (yaml.safe_load((folder / "currents.yaml").read_text(encoding="utf-8")) or {}).get("nets") or {}
    plan, rules = {}, {}
    for name, into in (("layer_plan.json", "plan"), ("rules.json", "rules")):
        try:
            data = json.loads((folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if into == "plan":
            plan = data
        else:
            rules = data
    stamp = datetime.datetime.fromtimestamp((folder / "currents.yaml").stat().st_mtime)
    return {"when": stamp.strftime("%d %b %H:%M"), "name": folder.name, "currents": currents,
            "layers": plan.get("layers") or [], "widths": _widths(rules)}


def _plain_source(text: str) -> str:
    """'U1 AMS1117-3.3: output rating 1 A (parts.yaml: x1117 ...)' -> 'U1 AMS1117-3.3: output rating 1 A'."""
    return re.sub(r"\s*\((parts\.yaml|knowledge|sources?)[^)]*\)?.*$", "", str(text or "")).strip()


def with_run(view: dict, numbers: dict, plan_rails) -> dict:
    """The Rails and Layers tables as the last run used them (the run's currents, layer plan and widths)."""
    layers = numbers["layers"]
    region_of: Dict[str, str] = {}
    for layer in layers:
        for net in list(layer.get("supply_planes") or []) + list(layer.get("supply_zones") or []):
            region_of.setdefault(net, layer.get("name"))
    signal_layers = [l.get("name") for l in layers if str(l.get("role") or "").startswith("signal")]
    rows = []
    for net, value in numbers["currents"].items():
        if not isinstance(value, dict) or float(value.get("voltage_v") or 0) == 0 and net.upper().startswith("GND"):
            continue
        region = region_of.get(net)
        width = _width_words(numbers["widths"].get(net) or {}, signal_layers)
        rows.append([net, f"{float(value.get('amps') or 0):g} A",
                     _plain_source(value.get("source")) or BASIS_WORDS.get(value.get("basis"), ""),
                     "region" if region else "track", region or ", ".join(signal_layers) or "signal layers",
                     "" if region else width])
    if rows:
        view["tables"] = [t for t in view["tables"] if t["title"] not in ("Rails", "Layers")]
        view["tables"].insert(0, table(
            "Rails", ["Rail", "Current", "Where the current comes from", "Carried as", "Layer", "Width the run lays"],
            rows, numeric=[1], note=f"As your last run used them ({numbers['when']})."))
        view["tables"].insert(1, table(
            "Layers", ["Layer", "Role", "Rails on it", "Its reference plane"],
            [[l.get("name"), _role(l.get("role")),
              ", ".join(dict.fromkeys(list(l.get("supply_planes") or []) + list(l.get("supply_zones") or []))),
              l.get("reference") or ""] for l in layers],
            note=f"As your last run used them ({numbers['when']})."))
        planned = {r.get("net"): r for r in plan_rails or []}
        differ = [net for net, *_ in rows if net in planned and
                  ("region" if planned[net].get("as") not in (None, "track") else "track") !=
                  ("region" if region_of.get(net) else "track")]
        if differ:
            view["lines"].append(line("info", f"pcbx's plan for the next run carries {', '.join(differ)} "
                                              "differently from your last run: the tables show what the run used."))
    if rows:
        view.setdefault("details", []).append(f"the numbers of the run {numbers['name']} (currents.yaml, "
                                              "layer_plan.json, rules.json)")
        view["lines"].append(line("info", "Your own current for a rail always wins: write it into the settings file "
                                          "beside the board (Details)."))
        view["details"].append("<board>.pcbx.yaml beside the board, e.g.  currents:  {+5V: 2.5}  (amperes)")
    return view


def _width_words(widths: Dict[str, float], layers) -> str:
    """'0.2 mm' or '0.2 mm (0.3 mm on F.Cu)': the width on most of the rail's layers, then the ones that differ."""
    if not widths:
        return ""
    on = {layer: widths.get(layer, widths.get("")) for layer in layers if widths.get(layer, widths.get("")) is not None}
    if not on:
        return f"{widths.get('', next(iter(widths.values()))):g} mm"
    counts: Dict[float, int] = {}
    for value in on.values():
        counts[value] = counts.get(value, 0) + 1
    usual = max(counts, key=lambda value: (counts[value], value == widths.get("")))
    other = [f"{value:g} mm on {layer}" for layer, value in on.items() if value != usual]
    return f"{usual:g} mm" + (f" ({', '.join(other)})" if other else "")


def _job_view(answer, row) -> dict:
    view = generic_view(answer)
    if isinstance(answer, dict):
        regions = answer.get("regions") or answer.get("rails")
        if isinstance(regions, list) and regions and isinstance(regions[0], dict):
            view["tiles"].insert(0, tile("Regions", len(regions)))
    return view


def _build_words(body: dict):
    nets = body.get("nets") or ""
    if isinstance(nets, list):
        nets = ",".join(nets)
    nets = ",".join(n.strip() for n in str(nets).split(",") if n.strip())
    return ["--nets", nets] if nets else []


def _region_layers(result: dict):
    """The pictures show the layer(s) of the regions, where the plan has one (the rest hides them)."""
    return list(result.get("power_layers") or [])


TOOL = Tool("power", _plan_words, _plan_view, _job_view,
            actions={"build": ("build", _build_words, "build the regions"),
                     "follow": ("follow", lambda body: [], "follow moved vias")},
            layers=_region_layers, outcome=judge_outcome)


def get(board_path, query):
    out = TOOL.get(board_path, query)
    if out.get("state") == "done" and "tables" in out:
        folder = last_run(board_path)
        if folder is not None:
            try:
                state = __import__("pcbx.ui.tooljobs", fromlist=["ask"]).ask(board_path, "power", ["layers"])
                plan_rails = (state.get("result") or {}).get("rails") if state.get("state") == "done" else None
                out = with_run(out, run_numbers(folder), plan_rails)
            except Exception as error:            # the plan stays; the page says why the run's numbers are missing
                out.setdefault("details", []).append(f"the last run's numbers could not be read: {error}")
    return out


def post(board_path, body):
    return TOOL.post(board_path, body)
