"""CHECKER-B: two judgements of the same boards side by side - does a number, a check item or a hard rule move?

    python bench/verify/judged_diff.py --old results/runs/k501_all --new results/runs/k501_all.rejudged
    python bench/verify/judged_diff.py --old tmp/checker-b/k501_kept/results/baseline --new results/baseline --baseline

Reads score.json and check.json of every row of bench/manifest.json in both folders (a run keeps check.json in
<row>/out/, a baseline in <row>/). Nothing is written and nothing is judged. Compared: the keys
bench/run_benchmark.py names as repeatable (SAME_KEYS), every check item (pass, value, limit), KiCad's counts, the
status of every hard rule; a hard rule whose status is the same but whose text differs is counted apart.
Used for K-503 (the human references and run k501_all before and after the judge of K-223) and by
bench/verify/k503_report.py.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench import run_benchmark  # noqa: E402  (SAME_KEYS, score_differences)


def read(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def check_facts(check: dict) -> dict:
    """What a check.json says without its times, paths and free texts."""
    facts = {}
    for entry in check.get("checks") or []:
        items = entry.get("items") or []
        facts[str(entry.get("id"))] = {
            "applicable": entry.get("applicable"),
            "states": [[item.get("item"), item.get("pass"), item.get("value"), item.get("limit")] for item in items],
        }
    kicad = check.get("kicad") or {}
    facts["kicad"] = {key: kicad.get(key) for key in ("errors", "scored_errors", "unconnected", "errors_by_type")}
    facts["complete"] = check.get("complete")
    facts["totals"] = check.get("totals")
    return facts


def rules_of(check: dict) -> dict:
    return {str(rule.get("id")): (rule.get("status"), rule.get("detail")) for rule in (check.get("hard_rules") or [])}


def compare(old_dir: Path, new_dir: Path, baseline: bool = False) -> dict:
    """{"rows", "same", "moved": [[row, [what]]], "texts": [row + rule], "no_result": [rows], "one_side": [..],
    "mean_old", "mean_new"} - the means are sums of the scores over ALL rows of the manifest (no result counts 0)."""
    rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
    moved, texts, no_result, one_side, same = [], [], [], [], 0
    total_old, total_new = 0.0, 0.0
    sub = "" if baseline else "out"
    for row in rows:
        old_row, new_row = Path(old_dir) / row["id"], Path(new_dir) / row["id"]
        old_score, new_score = read(old_row / "score.json"), read(new_row / "score.json")
        if old_score is None and new_score is None:
            no_result.append(row["id"])
            continue
        total_old += (old_score or {}).get("score") or 0.0
        total_new += (new_score or {}).get("score") or 0.0
        if old_score is None or new_score is None:
            one_side.append(f"{row['id']} ({'no score before' if old_score is None else 'no score now'})")
            continue
        differences = run_benchmark.score_differences(old_score, new_score)
        old_check, new_check = read(old_row / sub / "check.json"), read(new_row / sub / "check.json")
        if (old_check is None) != (new_check is None):
            differences.append("check.json: on one side only")
        elif old_check is not None:
            first, second = check_facts(old_check), check_facts(new_check)
            for key in sorted(set(first) | set(second)):
                if first.get(key) != second.get(key):
                    differences.append(f"check {key} differs")
            first_rules, second_rules = rules_of(old_check), rules_of(new_check)
            for rule in sorted(set(first_rules) | set(second_rules)):
                before, after = first_rules.get(rule, (None, None)), second_rules.get(rule, (None, None))
                if before[0] != after[0]:
                    differences.append(f"{rule}: {before[0]} -> {after[0]}")
                elif before[1] != after[1]:
                    texts.append(f"{row['id']} {rule}")
        if differences:
            moved.append([row["id"], differences])
        else:
            same += 1
    count = len(rows)
    return {"rows": count, "same": same, "moved": moved, "texts": texts, "no_result": no_result, "one_side": one_side,
            "mean_old": round(total_old / count, 3), "mean_new": round(total_new / count, 3)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    parser.add_argument("--baseline", action="store_true", help="check.json lies beside score.json (results/baseline)")
    args = parser.parse_args(argv)
    result = compare(ROOT / args.old, ROOT / args.new, args.baseline)
    print(f"rows: {result['rows']}; with a result on both sides and the same in every repeatable number, check item "
          f"and hard rule status: {result['same']}; different: {len(result['moved'])}; no result on either side: "
          f"{len(result['no_result'])}; a result on one side only: {len(result['one_side'])}")
    for row_id, differences in result["moved"]:
        print(f"  MOVED {row_id}: " + "; ".join(differences[:8])
              + (f" ... and {len(differences) - 8} more" if len(differences) > 8 else ""))
    for name in result["one_side"]:
        print(f"  ONE SIDE {name}")
    if result["no_result"]:
        print("  no result on either side: " + ", ".join(result["no_result"]))
    print(f"a hard rule with the same status and another text: {len(result['texts'])}"
          + (": " + ", ".join(result["texts"][:12]) if result["texts"] else ""))
    print(f"sum of the scores / {result['rows']} rows: old {result['mean_old']:.3f}, new {result['mean_new']:.3f}")
    return 1 if result["moved"] or result["one_side"] else 0


if __name__ == "__main__":
    sys.exit(main())
