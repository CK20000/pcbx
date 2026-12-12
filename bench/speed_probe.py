"""THE SPEED PROBE (the CHECKER's, D-074, 2026-12-08; taken into bench/ for bench/auto.py, K-031): a FIXED unit of work,
timed - so that the machine's speed at a run is a number in the record and not a memory (turbo on / off, heat in a
long night, the builders' jobs beside a run by day).

THE UNIT (the same work every time, the standard library only - nothing of numpy's threads):
    loop    4 000 000 rounds of integer and float arithmetic in a Python loop
    hash    SHA-256 over 96 MB of a fixed buffer (C code)
    sort    a fixed list of 1 500 000 pseudo-random floats sorted
`at_once(4)` runs the unit in 4 processes AT THE SAME TIME (the load of a run with jobs 4: what the all-core clock
gives, not one core's burst) -> the seconds of each and their median. `alone()` is one unit in this process - used
DURING a run, beside its rows. `around(run_id, body)` is what a step is wrapped in: the probe before, every ten
minutes beside the rows, and after; written to results/auto/runs/<run_id>.speed.json (or `record_to`) and said in the
log. `parallel`: the units at once before and after - the run's own --jobs (2 by day: four units at once beside the
builders' jobs would be a load of their own).
THE NUMBER THAT COMPARES is `before` / `after` at the same `parallel` on a quiet PC (2026-12-08, turbo on, 4 at once:
1.60-1.76 s quiet, about 2.0 s straight after other work). A reading DURING a step depends on how many rows run beside
it and compares with nothing.

    python speed_probe.py unit               one unit in this process, one JSON line
    python speed_probe.py at-once [N]        N units at once (4), one JSON line
"""
import hashlib
import json
import os
import random
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

UNIT = "loop 4e6 + sha256 96 MB + sort 1.5e6 (work/CHECKER/speed_probe.py, 2026-12-08)"       # the unit itself is unchanged
ES2 = Path(__file__).resolve().parents[1]
RECORDS = ES2 / "results" / "auto"                        # this copy writes under results/auto only
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EVERY_S = 600.0


def unit() -> dict:
    started = time.perf_counter()
    total, value = 0, 1.0
    for index in range(4_000_000):
        total += (index * index) % 7
        value = (value * 1.0000001 + index) % 1000.0
    after_loop = time.perf_counter()
    block = bytes(range(256)) * 4096                          # 1 MB, fixed
    digest = hashlib.sha256()
    for _round in range(96):
        digest.update(block)
    after_hash = time.perf_counter()
    numbers = random.Random(20261208).sample(range(10_000_000), 1_500_000)
    numbers = [float(number) * 0.5 for number in numbers]
    prepared = time.perf_counter()
    numbers.sort()
    after_sort = time.perf_counter()
    loop, hashed, sorting = after_loop - started, after_hash - after_loop, after_sort - prepared
    return {"loop_s": round(loop, 4), "hash_s": round(hashed, 4), "sort_s": round(sorting, 4),
            "unit_s": round(loop + hashed + sorting, 4),
            "check": [total, digest.hexdigest()[:12], round(numbers[750_000], 1)]}


def _said(results: list, label: str, parallel: int, started: float) -> dict:
    units = sorted(entry["unit_s"] for entry in results)
    return {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "label": label, "parallel": parallel, "unit": UNIT,
            "unit_s_median": round(statistics.median(units), 4), "unit_s_all": units,
            "loop_s_median": round(statistics.median(entry["loop_s"] for entry in results), 4),
            "hash_s_median": round(statistics.median(entry["hash_s"] for entry in results), 4),
            "sort_s_median": round(statistics.median(entry["sort_s"] for entry in results), 4),
            "check_same": len({json.dumps(entry["check"]) for entry in results}) == 1,
            "logical_cpus": os.cpu_count(), "took_s": round(time.time() - started, 2)}


def alone(label: str = "one beside the rows") -> dict:
    started = time.time()
    return _said([unit()], label, 1, started)


def at_once(parallel: int = 4, label: str = "") -> dict:
    started = time.time()
    children = [subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "unit"], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True, creationflags=NO_WINDOW)
                for _ in range(parallel)]
    results = []
    for child in children:
        out, _ = child.communicate(timeout=600)
        results.append(json.loads(out.strip().splitlines()[-1]))
    return _said(results, label or f"{parallel} at once", parallel, started)


def around(run_id: str, body, say=print, parallel: int = 4, record_to=None):
    """A step with the probe round it. -> what `body()` returns. A probe that fails is SAID and never stops a run."""
    record = {"run": run_id, "unit": UNIT, "every_s": EVERY_S, "parallel": parallel, "before": None, "during": [],
              "after": None, "problems": []}

    def safely(what, label):
        try:
            return what(label=label)
        except Exception as error:                            # the probe must never cost the run
            record["problems"].append(f"{label}: {type(error).__name__}: {str(error)[:200]}")
            return None

    record["before"] = safely(lambda label: at_once(parallel, label), f"before, {parallel} at once")
    if record["before"]:
        say(f"=== SPEED before {run_id}: unit {record['before']['unit_s_median']} s as the median of {parallel} at once "
            f"{record['before']['unit_s_all']}")
    stop = threading.Event()

    def beside():
        while not stop.wait(EVERY_S):
            entry = safely(alone, "during, 1 beside the rows")
            if entry:
                record["during"].append(entry)
                say(f"=== SPEED during {run_id} at {entry['at'][11:]}: unit {entry['unit_s_median']} s (1 beside the rows)")

    watcher = threading.Thread(target=beside, daemon=True)
    watcher.start()
    try:
        return body()
    finally:
        stop.set()
        watcher.join(timeout=60)
        record["after"] = safely(lambda label: at_once(parallel, label), f"after, {parallel} at once")
        if record["after"]:
            say(f"=== SPEED after {run_id}: unit {record['after']['unit_s_median']} s as the median of {parallel} at once "
                f"{record['after']['unit_s_all']}")
        try:
            target = Path(record_to) if record_to else RECORDS / "runs" / f"{run_id}.speed.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(record, indent=1), encoding="utf-8", newline="\n")
            say(f"=== SPEED record of {run_id}: {target}")
            history = RECORDS / "speed_history.jsonl"            # one line a step, every run
            history.parent.mkdir(parents=True, exist_ok=True)
            during = [entry["unit_s_median"] for entry in record["during"]]
            with open(history, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps({
                    "run": run_id, "written": time.strftime("%Y-%m-%dT%H:%M:%S"), "parallel": parallel,
                    "before_at_once_s": (record["before"] or {}).get("unit_s_median"),
                    "after_at_once_s": (record["after"] or {}).get("unit_s_median"),
                    "during_1_beside_s": {"n": len(during), "min": min(during) if during else None,
                                          "median": round(statistics.median(during), 4) if during else None,
                                          "max": max(during) if during else None}}) + "\n")
        except OSError as error:
            say(f"=== SPEED record of {run_id} NOT WRITTEN: {error}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "unit":
        print(json.dumps(unit()), flush=True)
    else:
        count = int(sys.argv[2]) if len(sys.argv) > 2 else 4
        print(json.dumps(at_once(count)), flush=True)
