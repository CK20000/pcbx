"""
bench/floor.py - the floor of pcbx v2 and every comparison with it (CHECKER; tasks K-002, K-003).

THE FLOOR is what v1.0.0 as tagged does on every row of the benchmark, measured in ES2 with the frozen engine
(`bench/run_benchmark.py run ... --engine work/CHECKER/v1.0.0 --jobs N`): results/floor.json. A change that makes
any row worse than its floor on a hard rule, on DRC errors or on routed % is not kept (the owner's order); on a
place row a part left unplaced where the floor's board has it placed is worse too (D-067).

    python bench/floor.py make RUN [RUN ...] [--repeats RUN ...] [--engine-name v1.0.0] [--note TEXT]
        results/floor.json from the rows of the named runs (a later run adds its rows: the floor of rows built
        later comes from the same frozen engine - swarm/DECISIONS.md D-009, D-023). `--repeats`: runs of the SAME
        engine on some of the rows again; the band of a row is what v1.0.0 itself moves between its runs.
    python bench/floor.py compare RUN [--label TEXT] [--no-history]
        every row of a run against its floor; prints ONE JSON document; appends one line to results/history.jsonl
        (swarm/FILES.md); exit code 0 = no row below its floor, 1 = at least one row below, 2 = it cannot be said
        (no floor, no such run, or a row of the run could not be compared).
    python bench/floor.py same-scorer REJUDGED_RUN
        proof that two versions of bench/score.py give the floor's rows the same numbers: REJUDGED_RUN is a floor
        run judged again (`run_benchmark.py rejudge RUN --engine <the frozen engine>`) by the newer scorer; every
        number of every row must be the one the run has. Only then are the two scorers written down as equal.
    python bench/floor.py show
        the floor in one line per row.

ONE JUDGE FOR BOTH SIDES. A run is judged by the checker of the engine it executes (run_benchmark.py, step 3): the
candidate's own pcbx/checker on the candidate's own board model, with the candidate's switch. The floor was judged
by v1.0.0's. A verdict needs one judge: a run whose judge is not the floor's is NOT compared - judge its boards
again with the floor's judge first (`python bench/run_benchmark.py rejudge RUN --engine work/CHECKER/v1.0.0`, no
timed run: the seconds are the run's) and compare `RUN.rejudged`. The scorer (bench/score.py, the tree's own file)
is named by every run since K-007 (`state.scorer`); a row judged by another scorer than its floor is compared only
when `same-scorer` has proven the two equal on the floor's rows.

HOW A ROW IS COMPARED (swarm/DECISIONS.md D-022 as corrected by D-033, 2026-12-07) - valid first, then THE THREE,
EACH FOR ITSELF: "worse on routed %, DRC errors or a hard rule is not kept" (the owner) - and on a PLACE row a
FOURTH, placed % (D-067, 2026-12-08). It is NOT lexical: a gain on one of them never buys back a loss on another.
    0. a result at all: the floor has a judged, valid board and the run has none (no board, refused, invalid)  -> below;
       the run has one where the floor has none                                                               -> above
    1. hard-rule breaks      more = worse, fewer = better           no band: one more is worse
    2. DRC errors            more = worse, fewer = better           no band
    3. routed %              lower than the floor by more than the row's band = worse; higher by more = better
    4. placed %              A PLACE ROW ONLY (the manifests' `stage`): lower = worse, higher = better; no band -
                             one part left unplaced where the floor's board has it placed is worse (D-067). On a
                             route row the parts stand as they came: it is not counted there.
    A ROW AT KICAD'S CUT-OFF LIST (task K-036, 2026-12-10): KiCad's report lists at most 499 open connections (N-018),
    and the frozen score counts routed % against that list - on a board with 499 or more of them it reads 0.0 whatever
    the copper is (video_4layer.place, night 3: 0.0 on both sides, 1011 open on one board and 661 on the other). Where
    the list is FULL on either side (`cap.unconnected_full`), count 3 is made on KiCad's OWN COUNT of the open
    connections of the two boards (`cap.open_true`, the runner's `open-count`; where a side's list is not full, its
    list is the count): fewer = better, more = worse, beyond the row's band of that count (`band.open_connections`:
    the spread of v1.0.0's own runs counted the same way; 0 where it was not measured). It stays count 3, `routed_pct`,
    in `worse` / `better` / `by`; the words say what was counted, and `open_connections` of the row's entry holds the
    two numbers. A side whose list is full and whose own count was not made is `not_compared`. The frozen score and its
    0.0 are not touched.
    BELOW  when ANY of them is worse (`worse` names every one, `better` what got better beside it);
    ABOVE  only when none is worse and at least one is better;
    SAME   otherwise.
    The score is shown beside them and is no verdict: a score that falls by more than the row's band while the counts
    hold is NAMED (`score: fell`, the document's `score_fell`), a score that rises likewise (`score: rose`).
THE BAND exists only for routed % and score, per row, and only where it was measured: the spread (largest minus
smallest) of v1.0.0's own runs of that row - the floor run and its repeats. A row that was not repeated has the band
0 and says so (`band.measured: false`). `could not be compared` (a row without a floor, a run row whose judgement is
missing where the floor has one) is a state of its own and never a pass.

Time is recorded (time_s) and not compared: the limit of a row bounds it.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
RUNS = RESULTS / "runs"
FLOOR = RESULTS / "floor.json"
HISTORY = RESULTS / "history.jsonl"
SETS = HERE / "sets.json"
MANIFESTS = (HERE / "manifest.json", HERE / "manifest_v2.json")
NUMBERS = ("routed_pct", "placed_pct", "unconnected", "drc_errors", "hard_breaks", "score", "time_s")      # swarm/FILES.md
BANDED = ("routed_pct", "score")
ROUND = 6                       # digits kept of a band: the numbers themselves have three at most
CAP_OPEN = 499                  # KiCad's DRC report lists at most this many open connections (N-018, K-036)


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def all_rows() -> List[str]:
    """The ids of every row of the benchmark: v1's manifest, then the rows of v2."""
    ids: List[str] = []
    for path in MANIFESTS:
        ids += [row["id"] for row in (read_json(path) or {}).get("rows", [])]
    return ids


def stages() -> Dict[str, str]:
    """{row id: 'route' | 'place'} as the manifests say it (`stage`). A row the manifests give no stage is not in
    it: `stage_of` reads its id then."""
    found: Dict[str, str] = {}
    for path in MANIFESTS:
        for row in (read_json(path) or {}).get("rows", []):
            if row.get("id") and row.get("stage"):
                found[row["id"]] = str(row["stage"])
    return found


def stage_of(row_id: str, known: Optional[Dict[str, str]] = None) -> str:
    """The stage of a row: what the manifests say (`known` = stages()), else what its id ends with - a row id is
    <board>.<stage>."""
    return (known or {}).get(row_id) or row_id.rsplit(".", 1)[-1]


def row_of_run(run_dir: Path, row_id: str) -> Optional[dict]:
    """What a run says about one row, in the form of the floor - None when the run did not run the row.

    `result` is True when a board was written, judged and is valid (no entry in the judge's `invalid`). The
    numbers of a row without such a result are None, and `why` says what happened."""
    row_dir = Path(run_dir) / row_id
    record = read_json(row_dir / "row.json")
    if record is None:
        return None
    score = read_json(row_dir / "score.json")
    entry = {name: None for name in NUMBERS}
    entry.update(result=False, why=None, exit_code=record.get("exit_code"))
    if score is None:
        entry["time_s"] = record.get("seconds")
        entry["why"] = (record.get("error") or ("refused by the hard-rule gate" if record.get("refused") else None)
                        or ("ended at its time limit, no board" if record.get("ended_at_limit") else None)
                        or (f"no board (exit code {record.get('exit_code')})" if not record.get("board")
                            else "a board, but the judge gave no score"))
        return entry
    invalid = list(score.get("invalid") or [])
    entry.update(routed_pct=score.get("routed_pct"), placed_pct=score.get("placed_pct"), unconnected=score.get("unconnected"),
                 drc_errors=score.get("drc_errors"), hard_breaks=score.get("hard_rule_breaks"), score=score.get("score"),
                 time_s=score.get("time_s") if score.get("time_s") is not None else record.get("seconds"),
                 result=not invalid, why=("invalid: " + str(invalid[0])[:160]) if invalid else None,
                 connections_total=score.get("connections_total"), check=bool(score.get("check_present")),
                 over_time=bool(score.get("over_time")), board_sha256=score.get("board_sha256"))
    if record.get("cap"):
        entry["cap"] = record["cap"]                     # KiCad's list was full: the count means "at least" (N-018)
    if record.get("peak_memory_mb") is not None:
        entry["peak_memory_mb"] = record["peak_memory_mb"]
    return entry


def open_connections(entry: Optional[dict]) -> dict:
    """Task K-036 - the open connections of a row's board AS THEY CAN BE COMPARED: {"open": n | None, "full": bool}.
    Where KiCad's list of them is full (`cap.unconnected_full` of the row's end record: the runner writes it for every
    judged row since K-018) `open` is KiCad's own count (`cap.open_true`, made once by the runner:
    `python -m pcbx.checker.batch open-count`) - None where that count was not made. Where the list is not full it
    is the count itself (`unconnected`). A row without cap facts is read as its list says."""
    entry = entry or {}
    cap = entry.get("cap") or {}
    if cap.get("unconnected_full"):
        counted = cap.get("open_true")
        good = isinstance(counted, (int, float)) and not isinstance(counted, bool)
        return {"open": counted if good else None, "full": True}
    return {"open": entry.get("unconnected"), "full": False}


def run_facts(run_id: str) -> dict:
    """What a run was: its label, jobs, engine, judge and scorer (run.json).

    A run that was judged again (`run_benchmark.py rejudge`, folder <run>.rejudged): the ENGINE is the one that made
    the boards (the run it was judged again from), the JUDGE and the knowledge are those that judged them again."""
    run = read_json(RUNS / run_id / "run.json") or {}
    prints = run.get("fingerprint_end") or run.get("fingerprint_start") or {}
    state = run.get("state") or {}
    first = lambda part, where: str((where.get(part) or {}).get("sha256", ""))[:12]
    engine, source = first("engine", prints), run.get("rejudged_from")
    scorer = run.get("scorer") or state.get("scorer") or ""
    if source:
        origin = read_json(RUNS / source / "run.json") or {}
        engine = first("engine", origin.get("fingerprint_end") or origin.get("fingerprint_start") or {})
        scorer = run.get("scorer") or ""                  # the state is the first run's: its scorer is not this one's
    return {"run": run_id, "label": run.get("label"), "jobs": run.get("jobs"), "try": run.get("try"),
            "started": run.get("started"), "finished": run.get("finished"), "seconds": run.get("seconds"),
            "engine": engine, "judge": first("judge", prints), "knowledge": first("knowledge", prints),
            "scorer": scorer, "rejudged_from": source,
            "engine_source": state.get("engine_source"), "one_state": not run.get("parts_changed"),
            "rows": list(run.get("rows") or [])}


def scorers_equal(floor: dict, one: str, other: str) -> bool:
    """Are two versions of bench/score.py on record as giving the floor's rows the same numbers (`same-scorer`)?
    Equal scorers form chains: a - b and b - c make a - c."""
    if one == other:
        return True
    reached, edges = {one}, [set(entry["scorers"]) for entry in floor.get("scorers_equal") or []]
    grew = True
    while grew:
        grew = False
        for pair in edges:
            if pair & reached and not pair <= reached:
                reached |= pair
                grew = True
    return other in reached


# --------------------------------------------------------------------------------------------- the floor
def make(runs: List[str], repeats: List[str], engine_name: str, note: str, scorer: str = "") -> int:
    """`scorer`: the first 12 digits of the SHA-256 of the bench/score.py that judged the named runs - only for runs
    made before the runner wrote it into run.json (K-007); a run that names its scorer is never overruled."""
    floor = read_json(FLOOR) or {"schema": 1, "engine": engine_name, "runs": [], "repeats": [], "rows": {}}
    if floor.get("engine") != engine_name:
        print(f"{FLOOR.name} is the floor of {floor.get('engine')}, not of {engine_name}: nothing written")
        return 2
    known = {entry["run"] for entry in floor["runs"]}
    scorer_of = dict(floor.get("scorer_of") or {})
    for run_id in list(runs) + list(repeats):
        facts = run_facts(run_id)
        if not facts["rows"]:
            print(f"no run {run_id} in {RUNS}")
            return 2
        named = facts["scorer"] or scorer_of.get(run_id) or scorer
        if not named:
            print(f"run {run_id} does not say which bench/score.py judged it (it was made before run.json named the "
                  f"scorer): name it with --scorer <the first 12 digits of that file's SHA-256>. Nothing written")
            return 2
        scorer_of[run_id] = named
    for run_id in runs:
        facts = run_facts(run_id)
        if not facts["rows"]:
            print(f"no run {run_id} in {RUNS}")
            return 2
        if facts["rejudged_from"]:
            print(f"run {run_id} is a run judged again: a floor is made of the runs themselves. Nothing written")
            return 2
        for other in floor["runs"]:
            for key in ("jobs", "engine", "judge"):
                if other.get(key) != facts.get(key):
                    print(f"run {run_id} has another {key} ({facts.get(key)}) than run {other['run']} ({other.get(key)}): "
                          f"one floor is one engine, one judge, one --jobs. Nothing written")
                    return 2
        for row_id in facts["rows"]:
            entry = row_of_run(RUNS / run_id, row_id)
            if entry is None:
                continue                                  # the run was cut before this row: it has no floor yet
            if row_id in floor["rows"] and floor["rows"][row_id].get("from_run") != run_id:
                print(f"{row_id}: its floor is from run {floor['rows'][row_id].get('from_run')} - kept (run {run_id} does not replace it)")
                continue
            entry["from_run"] = run_id
            entry["band"] = {name: 0.0 for name in BANDED}
            entry["band"].update(measured=False, runs=[run_id])
            floor["rows"][row_id] = entry
        if run_id not in known:
            floor["runs"].append(dict({key: facts[key] for key in ("run", "label", "jobs", "engine", "judge", "knowledge",
                                                                   "engine_source", "started", "finished", "seconds",
                                                                   "one_state")}, scorer=scorer_of[run_id]))
    for run_id in repeats:
        facts = run_facts(run_id)
        if not facts["rows"]:
            print(f"no run {run_id} in {RUNS}")
            return 2
        first = floor["runs"][0] if floor["runs"] else {}
        if any(first.get(key) != facts.get(key) for key in ("jobs", "engine", "judge")) or (
                first and not scorers_equal(floor, first.get("scorer") or scorer_of.get(first.get("run"), ""), scorer_of[run_id])):
            print(f"repeat {run_id} is not the floor's engine, judge, scorer and --jobs: its rows give no band. Nothing written")
            return 2
        if run_id not in floor["repeats"]:
            floor["repeats"].append(run_id)
    # the band of a row: the spread of v1.0.0's own runs of it (the floor run and every repeat that judged it)
    for row_id, entry in floor["rows"].items():
        seen = {name: [entry[name]] for name in BANDED}
        used = [entry["from_run"]]
        for run_id in floor["repeats"]:
            again = row_of_run(RUNS / run_id, row_id)
            if again is None:
                continue
            used.append(run_id)
            for name in BANDED:
                seen[name].append(again[name] if again["result"] else None)
        band = {"measured": len(used) > 1, "runs": used}
        for name in BANDED:
            values = [value for value in seen[name] if isinstance(value, (int, float))]
            band[name] = round(max(values) - min(values), ROUND) if len(values) > 1 else 0.0
            band[name + "_seen"] = seen[name]
        band["result_every_time"] = all(value is not None for value in seen["score"]) or not entry["result"]
        # K-036: a row whose list of open connections was full in one of v1.0.0's runs: the band of KiCad's own count
        opens = [open_connections(entry)] + [open_connections(again) if again and again["result"] else {"open": None, "full": False}
                                             for again in (row_of_run(RUNS / run_id, row_id) for run_id in used[1:])]
        if any(one["full"] for one in opens):
            counted = [one["open"] for one in opens if isinstance(one["open"], (int, float))]
            band["open_connections"] = round(max(counted) - min(counted), ROUND) if len(counted) > 1 else 0.0
            band["open_connections_seen"] = [one["open"] for one in opens]
        entry["band"] = band
    first = floor["runs"][0] if floor["runs"] else {}
    wanted = all_rows()
    floor.update(run=first.get("run"), jobs=first.get("jobs"), engine_fingerprint=first.get("engine"),
                 judge_fingerprint=first.get("judge"), written=now(), scorer_of=scorer_of,
                 scorers_equal=list(floor.get("scorers_equal") or []),
                 rows_missing=[row_id for row_id in wanted if row_id not in floor["rows"]],
                 how=("v1.0.0 as tagged, run from a frozen copy of the engine with its judge and knowledge "
                      "(bench/run_benchmark.py --engine); every run compared with this floor uses the same --jobs. "
                      "band: the spread of v1.0.0's own runs of a row, for routed % and score only (D-022)"))
    if note:
        floor["note"] = note
    floor["rows"] = {row_id: floor["rows"][row_id] for row_id in wanted if row_id in floor["rows"]}      # manifest order
    write_json(FLOOR, floor)
    with_result = sum(1 for entry in floor["rows"].values() if entry["result"])
    banded = sum(1 for entry in floor["rows"].values() if entry["band"]["measured"])
    print(f"floor of {engine_name}: {len(floor['rows'])} rows ({with_result} with a judged board), band measured on {banded}, "
          f"{len(floor['rows_missing'])} rows of the benchmark without a floor yet -> {FLOOR}")
    return 0


# --------------------------------------------------------------------------------------------- one row against its floor
def compare_row(row_id: str, floor_row: Optional[dict], run_row: Optional[dict], stage: Optional[str] = None) -> dict:
    """{"row", "state": above | same | below | not_compared, "by": the first number that decided, "floor", "run", "why",
    "worse": [...], "better": [...] of hard_breaks / drc_errors / routed_pct - and placed_pct on a place row (D-067) -,
    "score": fell | rose | None} (D-033). `stage`: 'place' | 'route' as the manifests say it; not given, the row's id
    says it (<board>.<stage>)."""
    placing = (stage or stage_of(row_id)) == "place"
    def brief(entry):
        if entry is None:
            return None
        said = {name: entry.get(name) for name in NUMBERS + ("result", "why")}
        if open_connections(entry)["full"]:                # K-036: KiCad's own count beside the list that is cut off
            said["open_true"] = open_connections(entry)["open"]
        return said
    out = {"row": row_id, "state": "not_compared", "by": None, "why": None, "floor": brief(floor_row), "run": brief(run_row)}
    if run_row is None:
        out["why"] = "the run did not run this row"
        return out
    if floor_row is None:
        out["why"] = "no floor for this row yet (v1.0.0 has not been run on it)"
        return out
    if not floor_row["result"] and not run_row["result"]:
        out.update(state="same", by="result", why=f"no valid result, as on the floor ({run_row.get('why')})")
        return out
    if floor_row["result"] and not run_row["result"]:
        out.update(state="below", by="result", why=f"no valid result where v1.0.0 has one: {run_row.get('why')}")
        return out
    if run_row["result"] and not floor_row["result"]:
        out.update(state="above", by="result", why=f"a judged, valid board where v1.0.0 has none ({floor_row.get('why')})")
        return out
    band = floor_row.get("band") or {}
    out["band"] = {name: band.get(name, 0.0) for name in BANDED}
    out["band"]["measured"] = bool(band.get("measured"))
    worse, better, score = [], [], None
    counts = [("hard_breaks", False), ("drc_errors", False), ("routed_pct", True)]
    if placing:                                            # the fourth count, a place row only, no band (D-067)
        counts.append(("placed_pct", False))
    # K-036: where KiCad's list of open connections is full on either side, routed % says nothing (0.0 whatever the
    # copper is): count 3 is made on KiCad's own count of the open connections of the two boards
    opens = {"floor": open_connections(floor_row), "run": open_connections(run_row)}
    at_the_cap = [side for side in ("floor", "run") if opens[side]["full"]]
    if at_the_cap:
        out["open_connections"] = {"floor": opens["floor"]["open"], "run": opens["run"]["open"], "list_full_on": at_the_cap,
                                   "band": float(band.get("open_connections", 0.0))}
    for name, banded in counts + [("score", True)]:
        old, new = floor_row.get(name), run_row.get(name)
        if name == "routed_pct" and at_the_cap:
            old, new = opens["floor"]["open"], opens["run"]["open"]
            if not isinstance(old, (int, float)) or not isinstance(new, (int, float)):
                out.update(state="not_compared", by=name,
                           why=f"KiCad's list of open connections is full ({CAP_OPEN}) on this row and its own count of them "
                               f"is missing: {old!r} open on the floor, {new!r} in the run (the runner's `open-count` makes it)")
                return out
            slack = float(band.get("open_connections", 0.0))
            said = (f"open connections {old} -> {new} (KiCad's own count; its list is full at {CAP_OPEN} on "
                    f"{' and '.join('the ' + side for side in at_the_cap)}, routed % says nothing there"
                    + (f"; band {slack:g}" if slack else "") + ")")
            if new > old + slack + 1e-9:
                worse.append((name, said))
            elif new < old - slack - 1e-9:
                better.append((name, said))
            continue
        if not isinstance(old, (int, float)) or not isinstance(new, (int, float)):
            if old is None and new is None:
                continue                                   # neither side was judged on it (no check.json on both)
            out.update(state="not_compared", by=name, why=f"{name} is {old!r} on the floor and {new!r} in the run")
            return out
        lower_is_better = name in ("hard_breaks", "drc_errors")
        slack = float(band.get(name, 0.0)) if banded else 0.0
        said = f"{name} {old} -> {new}" + (f" (band {slack})" if banded else "")
        is_worse = (new > old) if lower_is_better else (new < old - slack - 1e-9)
        is_better = (new < old) if lower_is_better else (new > old + slack + 1e-9)
        if name == "score":                                # shown beside the counts, named where it moves: no verdict (D-033)
            score = ("fell", said) if is_worse else ("rose", said) if is_better else None
        elif is_worse:
            worse.append((name, said))
        elif is_better:
            better.append((name, said))
    out.update(worse=[name for name, _said in worse], better=[name for name, _said in better], score=score[0] if score else None)
    named = "" if not score else f"; NAMED, no verdict: the score {score[0]} ({score[1]})"
    if worse:                                              # ANY of them worse: a gain on another never buys it back
        out.update(state="below", by=worse[0][0],
                   why="; ".join(said for _name, said in worse)
                       + ("" if not better else " - not bought back by " + "; ".join(said for _name, said in better)) + named)
    elif better:                                           # none worse and one better
        out.update(state="above", by=better[0][0], why="; ".join(said for _name, said in better) + named)
    else:
        routed = ("routed % inside the row's band" if not at_the_cap else
                  f"open connections {opens['floor']['open']} -> {opens['run']['open']} inside the row's band (KiCad's own "
                  f"count; its list is full at {CAP_OPEN}, routed % says nothing there)")
        out.update(state="same", why=f"hard rules and DRC errors the same, {routed}"
                                    + (", placed % the same" if placing else "") + named)
    return out


def compare(run_id: str, label: str = "", history: bool = True, scorer: str = "") -> int:
    """`scorer`: names the bench/score.py of a run made before run.json said it (K-007); never overrules run.json."""
    floor = read_json(FLOOR)
    facts = run_facts(run_id)
    if floor is None or not facts["rows"]:
        print(json.dumps({"ok": False, "error": f"no floor ({FLOOR.name})" if floor is None else f"no run {run_id}"}))
        return 2
    facts["scorer"] = facts["scorer"] or scorer
    scorer_of = floor.get("scorer_of") or {}
    rows, numbers, known = [], {}, stages()
    for row_id in facts["rows"]:
        run_row, floor_row = row_of_run(RUNS / run_id, row_id), floor["rows"].get(row_id)
        entry = compare_row(row_id, floor_row, run_row, stage=stage_of(row_id, known))
        if entry["state"] != "not_compared":
            judged = scorer_of.get(floor_row.get("from_run"), "")
            if not facts["scorer"] or not judged or not scorers_equal(floor, judged, facts["scorer"]):
                entry.update(state="not_compared", by="scorer",
                             why=f"judged by bench/score.py {facts['scorer'] or '(not named)'}, its floor by "
                                 f"{judged or '(not named)'}: no proof on record that both give the floor's rows the "
                                 f"same numbers (floor.py same-scorer)")
        rows.append(entry)
        if run_row is not None:
            numbers[row_id] = {name: run_row.get(name) for name in NUMBERS}
            numbers[row_id]["result"] = run_row["result"]
    states = {state: [entry["row"] for entry in rows if entry["state"] == state] for state in ("above", "same", "below", "not_compared")}
    score_fell = [entry["row"] for entry in rows if entry.get("score") == "fell" and entry["state"] in ("above", "same")]
    sets = read_json(SETS) or {}
    every = set(all_rows())
    kind = ("full" if set(facts["rows"]) == every else
            "quick" if set(facts["rows"]) == set(sets.get("QUICK") or ["-"]) else "part")
    cautions = []
    if facts["jobs"] != floor.get("jobs"):
        cautions.append(f"--jobs {facts['jobs']} is not the floor's {floor.get('jobs')}: the time limits are wall clock")
    floor_knowledge = (floor.get("runs") or [{}])[0].get("knowledge")
    if facts["judge"] != floor.get("judge_fingerprint") or facts["knowledge"] != floor_knowledge:
        cautions.append(f"the judge {facts['judge']} with the knowledge {facts['knowledge']} is not the floor's "
                        f"({floor.get('judge_fingerprint')}, {floor_knowledge}): one judge for both sides - judge the "
                        f"run's boards again with the floor's (python bench/run_benchmark.py rejudge "
                        f"{facts['rejudged_from'] or run_id} --engine <the frozen engine>) and compare "
                        f"{facts['rejudged_from'] or run_id}.rejudged")
    if not facts["one_state"]:
        cautions.append("the run did not execute one state (files changed while it ran)")
    document = {"ok": True, "command": "floor compare", "run": run_id, "label": label or facts["label"], "set": kind,
                "engine": facts["engine"], "try": facts["try"], "jobs": facts["jobs"], "judge": facts["judge"],
                "scorer": facts["scorer"], "rejudged_from": facts["rejudged_from"],
                "floor": {"engine": floor.get("engine"), "run": floor.get("run"), "jobs": floor.get("jobs"),
                          "judge": floor.get("judge_fingerprint")},
                "rows_compared": len(rows), "above": states["above"], "same": len(states["same"]),
                "below_floor": states["below"], "not_compared": states["not_compared"],
                "score_fell": score_fell,           # named, no verdict: the counts hold and the score fell beyond its band
                "cautions": cautions,
                "verdict": ("BELOW THE FLOOR" if states["below"] else "NOT SAID" if states["not_compared"] or cautions
                            else "AT OR ABOVE THE FLOOR"),
                "rows": rows}
    write_json(RUNS / run_id / "floor_compare.json", document)
    if history:
        line = {"time": now(), "label": document["label"], "set": kind, "engine": facts["engine"], "try": facts["try"],
                "run_id": run_id, "jobs": facts["jobs"], "rows": numbers, "below_floor": states["below"],
                "above_floor": states["above"], "not_compared": states["not_compared"], "score_fell": score_fell,
                "verdict": document["verdict"],
                "judge": facts["judge"], "scorer": facts["scorer"]}
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        with open(HISTORY, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    print(json.dumps(document, indent=1, ensure_ascii=False))
    return 1 if states["below"] else (2 if states["not_compared"] or cautions else 0)


def same_scorer(rejudged: str) -> int:
    """Proof that two versions of bench/score.py give a floor run's rows the same numbers. `rejudged`: the folder
    of a run of the floor (or one of its repeats) judged again by the floor's own judge and the newer scorer. Every
    number of every row must be the run's own; only then are the two scorers written into the floor as equal."""
    floor, facts = read_json(FLOOR), run_facts(rejudged)
    source = facts["rejudged_from"]
    if floor is None or not facts["rows"] or not source:
        print(f"no floor, no run {rejudged}, or {rejudged} is not a run judged again (run_benchmark.py rejudge)")
        return 2
    old, new = (floor.get("scorer_of") or {}).get(source, ""), facts["scorer"]
    if not old or not new:
        print(f"the scorer of {source} ({old or 'not a run of the floor'}) or of {rejudged} ({new or 'not named'}) is not known")
        return 2
    if facts["judge"] != floor.get("judge_fingerprint"):
        print(f"{rejudged} was judged again by the judge {facts['judge']}, not by the floor's "
              f"{floor.get('judge_fingerprint')}: it says nothing about the scorer alone")
        return 2
    compared, different = 0, []
    for row_id in facts["rows"]:
        before, after = row_of_run(RUNS / source, row_id), row_of_run(RUNS / rejudged, row_id)
        if before is None:
            continue
        compared += 1
        if after is None:
            different.append(f"{row_id}: not judged again")
            continue
        for name in NUMBERS + ("result",):
            if before.get(name) != after.get(name):
                different.append(f"{row_id}: {name} {before.get(name)} -> {after.get(name)}")
    if different or not compared:
        print(f"bench/score.py {new} does NOT give run {source} the numbers of {old}: {len(different)} differences in "
              f"{compared} rows - " + "; ".join(different[:12]))
        return 1
    if not scorers_equal(floor, old, new):
        floor.setdefault("scorers_equal", []).append({"scorers": [old, new], "proved_by": rejudged, "rows": compared,
                                                      "time": now()})
        write_json(FLOOR, floor)
    print(f"bench/score.py {new} gives the {compared} rows of run {source} the same numbers as {old}: written into {FLOOR.name}")
    return 0


def show() -> int:
    floor = read_json(FLOOR)
    if floor is None:
        print(f"no {FLOOR}")
        return 2
    print(f"floor of {floor.get('engine')}: run {floor.get('run')}, --jobs {floor.get('jobs')}, engine "
          f"{floor.get('engine_fingerprint')}, judge {floor.get('judge_fingerprint')}, written {floor.get('written')}")
    for row_id, entry in floor["rows"].items():
        band = entry.get("band") or {}
        print(f"  {row_id:34s} " + (f"score {entry['score']:7.3f}  routed {entry['routed_pct']:6.2f} %  DRC {entry['drc_errors']}  "
                                    f"hard {entry['hard_breaks']}  {entry['time_s']} s" if entry["result"] else f"NO RESULT ({entry.get('why')})")
              + (f"  band routed {band.get('routed_pct')} score {band.get('score')}" if band.get("measured") else ""))
    if floor.get("rows_missing"):
        print(f"  without a floor yet ({len(floor['rows_missing'])}): " + ", ".join(floor["rows_missing"]))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("make")
    p.add_argument("runs", nargs="*")
    p.add_argument("--repeats", nargs="*", default=[])
    p.add_argument("--engine-name", default="v1.0.0")
    p.add_argument("--note", default="")
    p.add_argument("--scorer", default="", help="the bench/score.py (first 12 digits of its SHA-256) of runs made "
                                                "before run.json named it")
    p = sub.add_parser("compare")
    p.add_argument("run")
    p.add_argument("--label", default="")
    p.add_argument("--no-history", action="store_true")
    p.add_argument("--scorer", default="", help="as for make: only for a run made before run.json named its scorer")
    p = sub.add_parser("same-scorer")
    p.add_argument("run", help="a run of the floor judged again: <run>.rejudged")
    sub.add_parser("show")
    args = parser.parse_args(argv)
    if args.command == "make":
        return make(args.runs, args.repeats, args.engine_name, args.note, scorer=args.scorer)
    if args.command == "compare":
        return compare(args.run, args.label, history=not args.no_history, scorer=args.scorer)
    if args.command == "same-scorer":
        return same_scorer(args.run)
    return show()


if __name__ == "__main__":
    sys.exit(main())
