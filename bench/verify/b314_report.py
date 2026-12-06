"""
bench/verify/b314_report.py - results/verify/B-314.md from the data of bench/verify/b314_adopt.py (CHECKER-B's
verification of B-314, BUILDER-B: the adoption gate's finer blame).

    python bench/verify/b314_report.py --verdict pass|fail --summary "..." [--jobs "id; id"] [--tests-log FILE]
    python bench/verify/b314_report.py --look          the tables and the accept points as the data stands, no file

It measures nothing: it reads results/verify_data/B-314/*.json, the gate's own logs in tmp/checker-b/verify_b314/
(their lines are copied into results/verify_data/B-314/gate_logs.json, the scratch folder does not last) and the log
of the BUILDER's tests as my job ran them.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "results" / "verify_data" / "B-314"
SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b314"
EVIDENCE = ROOT / "results" / "verify" / "B-314.md"
TWELVE = (("h743_fc.route", "freerouting"), ("public_motormonster.route", "freerouting"),
          ("video_4layer.route", "fastroute"), ("automation.route", "freerouting"), ("automation.route", "fastroute"),
          ("automation.route", "kicadroutingtools"), ("foc_g431.route", "freerouting"),
          ("foc_g431.route", "kicadroutingtools"), ("royalblue54l_feather.route", "freerouting"),
          ("synth_g4_6layer.route", "fastroute"), ("multichannel_mixer.route", "freerouting"),
          ("pic_programmer.route", "freerouting"))
WATCHED = ("HR-OUT-02", "HR-OUT-03", "HR-SI-08", "HR-MFG-01", "HR-MFG-02", "HR-MFG-03")
# what the BUILDER's note of `done B-314` says for the twelve (open after the gate) - quoted, to be compared
BUILDER_SAYS = {("h743_fc.route", "freerouting"): 210, ("public_motormonster.route", "freerouting"): 59,
                ("video_4layer.route", "fastroute"): 376, ("automation.route", "freerouting"): 33,
                ("automation.route", "fastroute"): 66, ("automation.route", "kicadroutingtools"): 131,
                ("foc_g431.route", "freerouting"): 38, ("foc_g431.route", "kicadroutingtools"): 115,
                ("royalblue54l_feather.route", "freerouting"): 82, ("synth_g4_6layer.route", "fastroute"): 5,
                ("multichannel_mixer.route", "freerouting"): 25, ("pic_programmer.route", "freerouting"): 11}


# what the same note says the crystal check costs in open connections (20 on the twelve)
BUILDER_COST = {"h743_fc.route / freerouting": 3, "video_4layer.route / fastroute": 1, "automation.route / freerouting": 7,
                "automation.route / fastroute": 0, "automation.route / kicadroutingtools": 1,
                "foc_g431.route / freerouting": 5, "foc_g431.route / kicadroutingtools": 3,
                "royalblue54l_feather.route / freerouting": 0, "public_motormonster.route / freerouting": 0}


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    temporary.replace(path)


def last(pair):
    return pair[-1] if isinstance(pair, (list, tuple)) and pair else None


def first(pair):
    return pair[0] if isinstance(pair, (list, tuple)) and pair else None


def gate_lines(tag: str) -> List[str]:
    """The lines of the gate's own log of one call: what it took off before the first check, and every round."""
    try:
        text = (SCRATCH / tag / "gate.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line.strip()[:520] for line in text.splitlines()
            if re.search(r"before the first check|adoption round|adoption stopped|adopted:|rejected|new tracks and", line)]


def collect() -> dict:
    """Everything the report says, from the data files; the gate's log lines are saved beside the data."""
    kept_logs = read_json(DATA / "gate_logs.json", {}) or {}
    rows = []
    for row_id, backend in TWELVE:
        data = read_json(DATA / f"adopt_{row_id}_{backend}.json")
        free = read_json(DATA / f"adopt_{row_id}_{backend}_nocrystal.json")
        for tag in (f"{row_id}.{backend}", f"{row_id}.{backend}.nocrystal"):
            lines = gate_lines(tag)
            if lines:
                kept_logs[tag] = lines
        rows.append({"row": row_id, "backend": backend, "data": data, "nocrystal": free,
                     "log": kept_logs.get(f"{row_id}.{backend}") or [],
                     "log_nocrystal": kept_logs.get(f"{row_id}.{backend}.nocrystal") or []})
    if kept_logs:
        write_json(DATA / "gate_logs.json", kept_logs)
    return {"rows": rows, "before_crystals": read_json(DATA / "before_crystals.json") or {},
            "dsn": {path.stem[4:]: read_json(path) for path in sorted(DATA.glob("dsn_*.json"))}}


def facts(found: dict) -> dict:
    """The accept points as numbers."""
    measured = [entry for entry in found["rows"] if entry["data"]]
    out = {"measured": len(measured), "missing": [f"{entry['row']} / {entry['backend']}" for entry in found["rows"]
                                                  if not entry["data"]]}
    worse, better, same, table = [], [], [], []
    sum_before = sum_after = 0
    for entry in measured:
        data = entry["data"]
        before, gate, judge = data.get("before") or {}, data.get("gate") or {}, data.get("judge") or {}
        raw_open = first(before.get("opens")) if first(before.get("opens")) is not None else first(gate.get("opens"))
        before_open = last(before.get("opens")) if before.get("ok") else raw_open       # nothing adopted: the input's
        after_open = last(gate.get("opens")) if gate.get("ok") else first(gate.get("opens"))
        name = f"{entry['row']} / {entry['backend']}"
        if isinstance(before_open, int) and isinstance(after_open, int):
            sum_before += before_open
            sum_after += after_open
            (worse if after_open > before_open else better if after_open < before_open else same).append(
                f"{name} {before_open} -> {after_open}")
        table.append({"name": name, "before_ok": before.get("ok"), "before_open": before_open, "after_ok": gate.get("ok"),
                      "after_open": after_open, "judge_open": last(judge.get("open_connections")),
                      "kicad_count": data.get("kicad_open_count_adopted"),
                      "builder": BUILDER_SAYS.get((entry["row"], entry["backend"]))})
    out.update(table=table, worse=worse, better=better, same=same, sum_before=sum_before, sum_after=sum_after)
    adopted = [entry for entry in measured if (entry["data"].get("gate") or {}).get("ok")]
    out["adopted"] = len(adopted)
    out["watched_broken"] = {f"{entry['row']} / {entry['backend']}": (entry["data"].get("judge") or {}).get("watched_rules_broken")
                             for entry in adopted if (entry["data"].get("judge") or {}).get("watched_rules_broken")}
    out["new_open_nets"] = {f"{entry['row']} / {entry['backend']}": (entry["data"].get("judge") or {}).get("new_open_nets_count")
                            for entry in adopted if (entry["data"].get("judge") or {}).get("new_open_nets_count")}
    out["judge_errors"] = {f"{entry['row']} / {entry['backend']}": (entry["data"].get("judge") or {}).get("error")
                           for entry in adopted if (entry["data"].get("judge") or {}).get("error")}
    out["hr_si_06_judge"] = sum(int((entry["data"].get("judge") or {}).get("hr_si_06_findings") or 0) for entry in adopted)
    out["crystals_mine_adopted"] = sum(int(((entry["data"].get("crystals_mine") or {}).get("adopted") or {}).get("findings") or 0)
                                       for entry in adopted)
    out["crystals_mine_raw"] = sum(int(((entry["data"].get("crystals_mine") or {}).get("raw") or {}).get("findings") or 0)
                                   for entry in adopted)
    out["judge_counts_as_the_gate"] = all(
        last((entry["data"].get("judge") or {}).get("open_connections")) == last((entry["data"].get("gate") or {}).get("opens"))
        for entry in adopted)
    out["nothing_changed"] = all(all((entry["data"].get("unchanged") or {}).values()) for entry in measured)
    out["no_foreign_copper"] = all(((entry["data"].get("mine") or {}).get("copper_of_the_input_gone") == 0
                                    and (entry["data"].get("mine") or {}).get("adopted_copper_not_of_the_raw_board") == 0)
                                   for entry in adopted)
    out["out_of_time"] = [f"{entry['row']} / {entry['backend']}" for entry in measured
                          if any("no time left" in line for line in entry["log"])
                          or (entry["data"].get("gate") or {}).get("timed_out")]
    cost = []
    for entry in measured:
        free = entry["nocrystal"]
        if free and (free.get("gate") or {}).get("ok") and (entry["data"].get("gate") or {}).get("ok"):
            with_check, without = last(entry["data"]["gate"].get("opens")), last(free["gate"].get("opens"))
            cost.append({"name": f"{entry['row']} / {entry['backend']}", "with": with_check, "without": without,
                         "cost": with_check - without if isinstance(with_check, int) and isinstance(without, int) else None})
    out["crystal_cost"] = cost
    return out


def tests_of(log_path: Optional[Path]) -> dict:
    """What the log of my job says about the BUILDER's tests: the last 'Ran N tests' and the word after it."""
    if not log_path or not Path(log_path).is_file():
        return {}
    text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    ran = re.findall(r"Ran (\d+) tests? in ([0-9.]+)s\s+(OK|FAILED)([^\n]*)", text)
    if not ran:
        return {"log": Path(log_path).relative_to(ROOT).as_posix(), "found": False}
    count, seconds, word, rest = ran[-1]
    return {"log": Path(log_path).relative_to(ROOT).as_posix(), "found": True, "tests": int(count), "seconds": float(seconds),
            "result": (word + rest).strip()}


def table(header: List[str], body: List[List[object]]) -> List[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + [
        "| " + " | ".join("-" if cell is None else str(cell) for cell in line) + " |" for line in body]


def report(verdict: Optional[str], summary: str, jobs: str, tests_log: Optional[Path], look: bool) -> int:
    found = collect()
    numbers = facts(found)
    tests = tests_of(tests_log)
    under = next((entry["data"].get("under_test_sha256") for entry in found["rows"] if entry["data"]), {}) or {}
    lines = ["# B-314 - the adoption gate's finer blame: verification by CHECKER-B (own measurement)", ""]
    lines += [f"Written {time.strftime('%Y-%m-%dT%H:%M:%S%z')} by `python bench/verify/b314_report.py`. Task B-314 "
              "(BUILDER-B: `pcbx/route/backends/_adopt.py`, `_thermals.py`, `pcbx/tests/test_backend_adopt.py`). CHECKER-V "
              "claimed this verification at 12:23, measured two of the twelve boards and gave it back at 17:35 on the "
              "coordinator's word (its notes stood in this file until now and are quoted in section 7 - help, not proof); "
              "claimed by CHECKER-B 17:37.", ""]
    lines += ["**How it was measured.** Nothing of the BUILDER's drivers, tests or fixtures was used for the numbers. The "
              "'before' is my own run `results/runs/external_k300_owner` (2026-12-01 22:12 - 22:42): the raw boards the "
              "four routers returned in my run `external_k300_v2`, put through the gate of B-312 by my harness "
              "(`bench/external_routers.py regate`). The 'after' puts the SAME raw boards (same file, by hash) through the "
              "gate that is in the tree now, with the same call - `_adopt.adopt_raw(input, raw, out, nets=None, "
              "protected=[], layer_plan=<the engine's plan of the input>, time_limit_s=600)` - one board per process "
              "(`bench/verify/b314_adopt.py adopt`). On every adopted board: the new tracks and vias counted from the "
              "files; `pcbx.gate.judge` (the judge `pcbx.checker.gate`, asked as point (10) of the B-312 report asked it: "
              "classes, currents, the owner's manufacturing profile, the new items by uuid, no plane promise handed in); "
              "KiCad's own count of the open connections on the judge's fill; and MY count of new copper of another net "
              "under a crystal (crystals and ground nets of the judge inputs `results/judge/<board>/classes.json`, a track "
              "by its centre line, a via by its land, the courtyard grown by 0.2 mm, every layer - no KiCad run). The copy "
              "of each input is written by my `b306_exact.board_with` (line ends normalised: the same content as the "
              "frozen input).", ""]
    if verdict:
        lines += [f"**Verdict: {verdict.upper()}** - {summary}", ""]
    lines += ["**The files measured** (sha256, first 12; read by every measuring process): "
              + ", ".join(f"`{name}` {value}" for name, value in under.items())
              + ". `_adopt.py` 4c6624438c35 and `_thermals.py` c41836e4c9ad are the files of the BUILDER's `done` note; "
              "`_common.py` (a70278f38f1a in that note) and `test_backend_adopt.py` (d06b3ef7dccb) were changed after it "
              "by the move of B-302; the files of B-318 are not in the tree.", ""]
    if jobs:
        lines += [f"**Jobs** (each through `tools/job.py`, each ended by itself): {jobs}", ""]

    # ---- 1. the first sentence
    lines += ["## 1. The first sentence of the accept text: the DSN of a tier 1 row inside `pcbx route --backend freerouting`", ""]
    if not found["dsn"]:
        lines += ["Not measured.", ""]
    for board_name, data in found["dsn"].items():
        data = data or {}
        said, compared = data.get("dsn") or {}, data.get("compared") or {}
        skipped = compared.get("nets_in_a_skip_class") or []
        lines += [("**A LOOK at the run folder of an earlier call, not a measurement.** " if data.get("read_again_without_a_run") else "")
                  + f"`{data.get('command')}` on a copy of `{data.get('row')}` (tier {data.get('tier')}) with "
                  f"`PCBX_KEEP_BACKEND_WORK=1`: exit code {data.get('exit_code')}, {data.get('seconds')} s. The DSN the router "
                  f"got: `{said.get('file')}` ({said.get('sha256')}; unit {said.get('unit')}), layers "
                  f"{', '.join(said.get('layers') or [])}, {len(said.get('classes') or [])} classes holding "
                  f"{said.get('nets_in_classes')} nets. Against the run's own `rules.json` ({compared.get('nets_of_rules_json')} "
                  f"nets): **{compared.get('nets_compared')} nets are the router's to route** - the width of the net's class in "
                  f"the DSN, on every layer the net may use, is the width `rules.json` gives the net on that layer on all but "
                  f"**{compared.get('width_differs_count')}** of them, and the layers its class may use (`use_layer`) are "
                  f"`layers_allowed` of `rules.json` on all but **{compared.get('layers_differ_count')}**. {len(skipped)} net(s)"
                  + (f" ({', '.join(skipped[:10])})" if skipped else "")
                  + f" stand in the classes {', '.join(compared.get('skip_classes_of_the_dsn') or []) or '-'}, which the router "
                  f"was told to leave alone (its own report `freerouting_report.json`: ignore_net_classes "
                  f"{compared.get('skip_classes_the_router_was_told_to_ignore')}; its command line: "
                  f"{compared.get('ignore_net_classes_on_the_command_line')}) - the engine laid them before the backend was "
                  f"called and their copper stands in the DSN as fixed wires. {compared.get('nets_not_in_a_dsn_class')} net(s) of "
                  f"`rules.json` stand in no class of the DSN"
                  + (f" ({', '.join((compared.get('nets_of_rules_json_not_in_a_dsn_class') or [])[:8])})"
                     if compared.get("nets_not_in_a_dsn_class") else "") + ".", ""]
        nets_table = [item for item in (compared.get("nets") or []) if item.get("routed_by_the_backend")]

        def spread(widths) -> str:
            if isinstance(widths, dict):
                values = sorted(set(widths.values()))
                return f"{values[0]}" if len(values) == 1 else ", ".join(f"{layer} {value}" for layer, value in widths.items())
            return str(widths)

        if nets_table:
            lines += table(["Net the router routes", "Class in rules.json", "Class in the DSN", "Width mm in rules.json",
                            "Width mm of the DSN class", "layers_allowed", "use_layer"],
                           [[f"`{item['net']}`", item.get("class_of_rules_json"), item.get("dsn_class"),
                             spread(item.get("width_rules_json_mm")),
                             str(item.get("width_dsn_mm")) + ("; " + spread(item["width_per_layer_dsn_mm"])
                                                              if item.get("width_per_layer_dsn_mm") else ""),
                             ", ".join(item.get("layers_allowed_rules_json") or []) or "-",
                             ", ".join(item.get("use_layer_dsn") or []) or "(none: every layer)"]
                            for item in nets_table[:40]])
            if len(nets_table) > 40:
                lines += [f"... and {len(nets_table) - 40} more nets (all in `results/verify_data/B-314/dsn_{board_name}.json`)."]
            lines += [""]
        for label, key in (("Width differs", "width_differs"), ("Layers differ", "layers_differ")):
            if compared.get(key):
                lines += [f"{label}: " + "; ".join(json.dumps(item, ensure_ascii=False) for item in compared[key][:8]), ""]

    if found["dsn"]:
        # is there a tier 1 row on which a width could tell the run's rules.json from the board's default? The kept
        # rules.json of the nine tier 1 route rows of run k501_all: the widths of the nets on the top layer
        manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
        one_width, several = [], []
        for row in manifest:
            if row["tier"] != 1 or row["stage"] != "route":
                continue
            kept = read_json(ROOT / "results" / "runs" / "k501_all" / row["id"] / "out" / "rules.json") or {}
            widths = set()
            for entry in (kept.get("nets") or {}).values():
                value = entry.get("width_mm") if isinstance(entry, dict) else None
                widths.add(value.get("F.Cu") if isinstance(value, dict) else value)
            (one_width if len(widths) <= 1 else several).append(f"{row['board']} {sorted(str(width) for width in widths)}")
        lines += ["Said plainly: on both rows every net the router routes has in `rules.json` the width of the board's own "
                  "default class, so the widths agree - and would agree as well if the backend had not read `rules.json`. No "
                  f"tier 1 row can show more: in the `rules.json` the engine wrote for the {len(one_width) + len(several)} tier 1 "
                  f"route rows in run `k501_all`, {len(one_width)} have one width for all their nets on the top layer"
                  + (f" (several widths: {'; '.join(several)})" if several else "")
                  + ". What does show that the run's own `rules.json` and layer plan reached the router are the LAYERS - on "
                  "synth_g4_6layer the eight nets may use `F.Cu In3.Cu In4.Cu B.Cu`, four of the board's six layers, and that is "
                  "the `use_layer` of their class - and the classes that exist only because of it: the skip classes of the nets "
                  "the engine laid first, `pcbx_power_1A0` / `pcbx_gnd_1A0` (named after the nets' currents) and "
                  "`pcbx_pair_usb_f` (the pair of `rules.json`).", ""]

    # ---- 2. the twelve
    lines += ["## 2. The twelve raw boards of `external_k300_v2`: the gate of B-312 (before) and the gate in the tree (after)", ""]
    body = []
    for entry in found["rows"]:
        data = entry["data"]
        if not data:
            body.append([f"{entry['row']} / {entry['backend']}", "NOT MEASURED"] + [None] * 10)
            continue
        before, gate, judge, mine = data.get("before") or {}, data.get("gate") or {}, data.get("judge") or {}, data.get("mine") or {}
        crystals = data.get("crystals_mine") or {}
        free = entry["nocrystal"] or {}
        body.append([
            f"{entry['row']} / {entry['backend']}",
            first(gate.get("opens")),
            ("adopted, " if before.get("ok") else "REJECTED, ") + f"{last(before.get('opens'))} ({before.get('rounds')} rounds, "
            f"{before.get('stripped_items')} off, {before.get('seconds_gate')} s)",
            ("adopted, " if gate.get("ok") else "REJECTED, ") + f"**{last(gate.get('opens'))}** ({gate.get('rounds')} rounds, "
            f"{gate.get('stripped_items')} off, {data.get('seconds_adopt_raw')} s)",
            BUILDER_SAYS.get((entry["row"], entry["backend"])),
            f"{last(judge.get('open_connections'))} / {data.get('kicad_open_count_adopted')}",
            f"{mine.get('adopted_new_tracks')} / {mine.get('adopted_new_vias')} of {mine.get('raw_new_tracks')} / {mine.get('raw_new_vias')}",
            ", ".join(judge.get("watched_rules_broken") or []) or "none",
            judge.get("new_open_nets_count"),
            ", ".join(f"{rule} {count}" for rule, count in sorted((judge.get("breaks_by_rule") or {}).items())) or "none",
            f"{(crystals.get('raw') or {}).get('findings')} -> {(crystals.get('adopted') or {}).get('findings')}",
            last((free.get("gate") or {}).get("opens")) if free else None,
            f"{(data.get('load_at_start') or {}).get('jobs_running')} jobs, {(data.get('load_at_start') or {}).get('sum_max_mb')} MB",
        ])
    lines += table(["Row / backend", "Open on the input", "B-312's gate (my run of 2026-12-01): open after", "This gate: open after",
                    "The BUILDER's note says", "The judge's DRC / KiCad's own count", "New tracks / vias kept of raw",
                    "Watched rules broken (judge)", "New open nets", "What the judge names (rule findings)",
                    "Under a crystal, my count: raw -> adopted", "Open without the crystal check", "Other jobs at the start"],
                   body) + [""]
    lines += [f"Summed over the {numbers['measured']} measured boards (a board the gate rejects counts with the open "
              f"connections of its input): **{numbers['sum_before']} -> {numbers['sum_after']}** open. Fewer open on "
              f"{len(numbers['better'])}, the same on {len(numbers['same'])}, MORE on {len(numbers['worse'])}"
              + (f": {'; '.join(numbers['worse'])}" if numbers["worse"] else "") + ".", ""]

    # ---- 3. the accept points
    by_name = {f"{entry['row']} / {entry['backend']}": entry for entry in found["rows"]}

    def gate_of(name: str) -> dict:
        return ((by_name[name]["data"] or {}).get("gate") or {}) if by_name.get(name) else {}

    lines += ["## 3. The accept points", ""]
    krt = gate_of("automation.route / kicadroutingtools")
    krt_before = ((by_name["automation.route / kicadroutingtools"]["data"] or {}).get("before") or {})
    lines += [f"**(1) automation / kicadroutingtools is adopted, not rejected whole.** Under B-312's gate: "
              f"{'adopted' if krt_before.get('ok') else 'REJECTED'} after {krt_before.get('rounds')} rounds "
              f"({krt_before.get('stripped_items')} items off, the board stayed at {first(krt_before.get('opens'))} open). "
              f"Under this gate: **{'adopted' if krt.get('ok') else 'REJECTED'}**, open {krt.get('opens')}, {krt.get('rounds')} "
              f"rounds, {krt.get('stripped_items')} items of {krt.get('stripped_nets')} nets off, {krt.get('new_tracks')} tracks "
              f"and {krt.get('new_vias')} vias kept.", ""]
    h743 = gate_of("h743_fc.route / freerouting")
    lines += [f"**(2) h743_fc / freerouting closes more connections than 230 open, and no board of the twelve has more open "
              f"connections than before.** h743_fc / freerouting: {last(h743.get('opens'))} open ({h743.get('rounds')} rounds, "
              f"{h743.get('stripped_items')} items off; 230 under B-312's gate). Boards with more open connections than "
              f"under B-312's gate: {'; '.join(numbers['worse']) or 'none'}.", ""]
    if numbers["crystal_cost"]:
        measured_cost = sum(item["cost"] or 0 for item in numbers["crystal_cost"])
        said_cost = sum(BUILDER_COST.get(item["name"], 0) for item in numbers["crystal_cost"])
        lines += ["What the crystal check costs - the accept text asks that it is STATED; the BUILDER's note states 20 open "
                  "connections on the twelve (h743_fc 3, video_4layer 1, automation 7 / 0 / 1, foc_g431 5 / 3). Measured "
                  "here by the same call with rules that name no crystal:", ""]
        lines += table(["Row / backend", "Open with the check", "Open without it", "Cost (mine)", "Cost the BUILDER states"],
                       [[item["name"], item["with"], item["without"], item["cost"], BUILDER_COST.get(item["name"], 0)]
                        for item in numbers["crystal_cost"]])
        lines += ["", f"Measured on {len(numbers['crystal_cost'])} of the 9 calls whose board has a crystal: {measured_cost} "
                  f"connections, where the BUILDER states {said_cost} for the same calls.", ""]
    video = next((item for item in numbers["crystal_cost"] if item["name"].startswith("video_4layer")), None)
    if any(text.startswith("video_4layer.route / fastroute") for text in numbers["worse"]):
        video_free = (by_name["video_4layer.route / fastroute"]["nocrystal"] or {})
        lines += ["**The one board with more open connections is the case the coordinator ruled on before the task was "
                  "done** (`DECISIONS.md` D-186, `ACCEPTANCE_NOTES.md` N-028, 2026-12-02 02:10): 'Cost: up to 8 connections "
                  "on h743_fc, 1 on video_4layer / fastroute (376 open against 375) - there accept point (3) of B-314 comes "
                  "before its point (2).' Measured here: with the crystal check this gate ends at "
                  f"{last(gate_of('video_4layer.route / fastroute').get('opens'))} open; the same call with rules that name "
                  f"no crystal ends at {video['without'] if video else '-'} - the number of B-312's gate - and leaves "
                  f"{((video_free.get('crystals_mine') or {}).get('adopted') or {}).get('findings')} new tracks of another "
                  "net under the crystal X3 on B.Cu by my count (the judge names no HR-SI-06 there: it frees the layers "
                  "below the board's ground plane, the gate frees none - the difference D-186 is about). So the one "
                  "connection is the price of point (3) and of nothing else; by the letter of point (2) it is a miss, by "
                  "the coordinator's ruling it is accepted, and it is said here as it is.", ""]
    before_crystals = found["before_crystals"]
    lines += [f"**(3) HR-SI-06: on the boards the gate adopts no new copper of another net under a crystal, found without a "
              f"KiCad run, the cost stated.** The judge's HR-SI-06 findings on the {numbers['adopted']} adopted boards: "
              f"**{numbers['hr_si_06_judge']}**. My own count on the same boards: **{numbers['crystals_mine_adopted']}** "
              f"(on their raw boards: {numbers['crystals_mine_raw']}; on the boards B-312's gate adopted: "
              f"{before_crystals.get('findings')} on {before_crystals.get('boards_with_findings')} of 12 - my count of "
              f"items on every layer, not the judge's count of findings). Found before KiCad is asked: the gate's own log "
              f"has the line 'before the first check' with the HR-SI-06 text ahead of its first round on every board whose "
              f"raw result has such copper (section 4), and `_adopt.salvage` calls `precheck` - which only reads the two "
              f"board files and the fill of the input - before its first `judge` (read in the source, lines 2064 - 2120 of "
              f"`_adopt.py` 4c6624438c35).", ""]
    lines += [f"**(4) `pcbx.gate.judge` on the adopted boards: no break of HR-OUT-02 / 03, HR-SI-08, HR-MFG-01 / 02 / 03, no "
              f"new open net.** Adopted boards judged: {numbers['adopted']}; with a watched rule broken: "
              f"{json.dumps(numbers['watched_broken']) if numbers['watched_broken'] else 'none'}; with a new open net: "
              f"{json.dumps(numbers['new_open_nets']) if numbers['new_open_nets'] else 'none'}; the judge's DRC counts the "
              f"open connections the gate reports on {'every board' if numbers['judge_counts_as_the_gate'] else 'NOT every board'}"
              + (f"; the judge could not be asked on: {json.dumps(numbers['judge_errors'])}" if numbers["judge_errors"] else "")
              + ". What the judge does name on these boards are rules the adoption gate does not judge (the column 'what the "
              "judge names': HR-MFG-04 teardrop flags, HR-PWR-01, HR-SI-01 / 02) - as in point (10) of the B-312 report.", ""]
    lines += [f"**Nothing but the result was written.** The frozen input folder, my copy of the input and the raw board are "
              f"byte for byte the same after every call: {'yes, on every board' if numbers['nothing_changed'] else 'NO'}; "
              f"no copper of the input is missing on an adopted board and every new item of an adopted board is an item of "
              f"its raw board: {'yes, on every board' if numbers['no_foreign_copper'] else 'NO'}. Calls that ran out of "
              f"their 600 s: {', '.join(numbers['out_of_time']) or 'none'}.", ""]
    if tests:
        lines += [f"**A test for each cure; the tests green in the tree.** `python run_tests.py -k "
                  f"pcbx.tests.test_backend_adopt.` as my job on the tree's files: "
                  + (f"{tests.get('tests')} tests in {tests.get('seconds'):.0f} s: **{tests.get('result')}**"
                     if tests.get("found") else "NO RESULT LINE in the log") + f" (`{tests.get('log')}`). The file has tests "
                  "for the seam of a saved fill (2), the starved pads of a report and the nearest net (3), the fence and the "
                  "moat (4), copper under a crystal and where the crystals come from (4), the time of the last check (1), a "
                  "program that leaves a child behind / opens no fault window (2); three classes run KiCad's own fill "
                  "(AStarvedPadThatNothingAtItExplains, APourCutInTwo, UnderACrystal).", ""]

    lines += ["**Which state K-301 ran** (the accept text asks the report to say it). The BUILDER's note: `_adopt.py` "
              "d4392b2e8e94, `_common.py` 8688c9b5db11, in the tree from 23:43 on 2026-12-01 until 'K-301 runs ended' - the "
              "cures for the starved thermals, the gate's time and via_touching_pad in it, the fence and HR-SI-06 not. My own "
              "record agrees: my verification of B-312 measured `_adopt.py` d4392b2e and `_common.py` 8688c9b5 in the tree at "
              "00:41 - 01:05 on 2026-12-02 (`results/verify/B-312.md`), and the snapshot of K-301's first run was taken at "
              "01:10:34 (`results/runs/route_own/run.json`, engine 7435df141911, the engine of all three runs).", ""]

    # ---- 4. the gate's own words
    lines += ["## 4. What the gate's own log says, call by call", ""]
    for entry in found["rows"]:
        if entry["log"]:
            lines += [f"`{entry['row']} / {entry['backend']}`:", ""] + [f"- {line}" for line in entry["log"][:14]] + [""]
        if entry["log_nocrystal"]:
            lines += [f"`{entry['row']} / {entry['backend']}` with rules that name no crystal:", ""] \
                + [f"- {line}" for line in entry["log_nocrystal"][:10]] + [""]

    # ---- 5. the boards of before
    rows_before = before_crystals.get("rows") or []
    if rows_before:
        lines += ["## 5. New copper of another net under a crystal on the boards B-312's gate adopted (my count, no KiCad run)", ""]
        lines += table(["Row / backend", "Crystals measured", "On the raw board", "On the board B-312's gate adopted", "Where"],
                       [[f"{item['row']} / {item['backend']}", ", ".join((item.get("raw") or {}).get("crystals_measured") or []) or "none",
                         (item.get("raw") or {}).get("findings"), (item.get("adopted") or {}).get("findings"),
                         "; ".join(f"{ref}: {value['tracks']} tracks, {value['vias']} vias ({', '.join(value['layers'])})"
                                   for ref, value in ((item.get("adopted") or {}).get("per_crystal") or {}).items()) or "-"]
                        for item in rows_before]) + [""]
    text = "\n".join(lines).rstrip("\n") + "\n"
    if look:
        print(text)
        print(json.dumps({key: value for key, value in numbers.items() if key != "table"}, indent=1, ensure_ascii=False)[:3000])
        return 0
    appendix = DATA / "checker_v_notes.md"
    if appendix.is_file():
        text += "\n## 7. The notes CHECKER-V left when it gave the verification back (kept as they were)\n\n" \
            + "\n".join("> " + line for line in appendix.read_text(encoding="utf-8").splitlines()) + "\n"
    EVIDENCE.write_text(text, encoding="utf-8", newline="\n")
    print(f"written: {EVIDENCE} ({len(text.splitlines())} lines)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verdict", choices=("pass", "fail"))
    parser.add_argument("--summary", default="")
    parser.add_argument("--jobs", default="")
    parser.add_argument("--tests-log", default=str(ROOT / "tmp" / "checker-b" / "b314_rest.log"))
    parser.add_argument("--look", action="store_true")
    args = parser.parse_args(argv)
    if not args.look and not args.verdict:
        parser.error("--verdict or --look")
    return report(args.verdict, args.summary, args.jobs, Path(args.tests_log) if args.tests_log else None, args.look)


if __name__ == "__main__":
    sys.exit(main())
