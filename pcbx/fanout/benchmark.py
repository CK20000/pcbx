"""
pcbx.fanout.benchmark - the decision table of the inward fan-out AS DATA, for every IC footprint of the benchmark
(F3-1, task B-301): knowledge/research/fanout_table.json.

    python -m pcbx.fanout.benchmark                     make the table and say its totals (nothing is written)
    python -m pcbx.fanout.benchmark --out FILE          ... and write it
    python -m pcbx.fanout.benchmark --check             ... and compare it with the stored file: exit 1 where they differ
                                    [--only a,b]        these boards only

    boards(root) -> [{"name", "pcb"}]                   the boards of the benchmark: boards/registry.json and the boards
                                                        bench/manifest_v2.json adds (the designer's own board of each)
    rows_of(root, entry) -> dict                        what `pcbx fanout table <pcb>` gives for one of them
    table(root, only=None, say=None) -> dict            the whole file

A board's entry is {"pcb", "profile", "in_pad", "footprints", "verdicts", "rows"}; a row is the row of
pcbx.fanout.decide for one IC: free_mm = the room under the body between the pads' inner ends (both ways), needs_mm =
what the via rows ask of it, vias_fit = how many vias have a site there, the via / clearance / stub of the board's own
rules, the verdict and its reason in numbers. Nothing in the file depends on the clock or the machine: made twice,
it is the same file. pcbx/tests/test_fanout_decide.py (StoredTable) holds the stored file to the code.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable, List, Optional, Sequence

ROOT = Path(__file__).resolve().parents[2]
STORED = Path("knowledge") / "research" / "fanout_table.json"
WHAT = ("The decision table of pcbx's inward fan-out (F3-1) for every IC footprint of the benchmark: per board the result "
        "of `pcbx fanout table <pcb>` on the board as its designer made it (boards/registry.json and the boards "
        "bench/manifest_v2.json adds). One row per part that v1's classification calls an IC; free_mm = the room under "
        "the body between the pads' inner ends, needs_mm = what the via rows ask of it, vias_fit = how many vias have a "
        "site there; the via, the clearance and the stub are the board's own rules; in_pad is the owner's manufacturing "
        "answer for the board, else what the profile says. Made by `python -m pcbx.fanout.benchmark --out <this file>`; "
        "pcbx/tests/test_fanout_decide.py (StoredTable) holds it to the code.")


def boards(root: Path = ROOT) -> List[dict]:
    """The boards of the benchmark by name: the registry's, then those the manifest of v2's benchmark adds."""
    root = Path(root)
    found = [{"name": entry["name"], "pcb": str(entry["pcb"]).replace("\\", "/")}
             for entry in json.loads((root / "boards" / "registry.json").read_text(encoding="utf-8"))]
    known = {entry["name"] for entry in found}
    manifest = root / "bench" / "manifest_v2.json"
    if manifest.exists():
        for row in json.loads(manifest.read_text(encoding="utf-8")).get("rows") or []:
            if row.get("board") not in known and row.get("reference"):
                known.add(row["board"])
                found.append({"name": row["board"], "pcb": str(row["reference"]).replace("\\", "/")})
    return sorted(found, key=lambda entry: entry["name"])


def rows_of(root: Path, entry: dict) -> dict:
    """One board's entry of the table: exactly what the command gives (as a file holds it: tuples are lists)."""
    from . import cli
    result, _warnings, _errors = cli._table(argparse.Namespace(project=str(Path(root) / entry["pcb"]), in_pad=None, ref=""))
    return json.loads(json.dumps({"pcb": entry["pcb"], "profile": result["profile"], "in_pad": result["in_pad"],
                                  "footprints": result["footprints"], "verdicts": result["verdicts"], "rows": result["rows"]}))


def table(root: Path = ROOT, only: Optional[Sequence[str]] = None, say: Optional[Callable[[str], None]] = None) -> dict:
    out = {"what": WHAT, "boards": {}, "totals": {}, "failed": {}}
    counted: dict = {}
    for entry in boards(root):
        if only and entry["name"] not in only:
            continue
        try:
            made = rows_of(root, entry)
        except Exception as error:                        # a board that cannot be read is said; the others go on
            out["failed"][entry["name"]] = f"{type(error).__name__}: {error}"
            continue
        out["boards"][entry["name"]] = made
        for row in made["rows"]:
            counted[row["verdict"]] = counted.get(row["verdict"], 0) + 1
        if say:
            say(f"{entry['name']}: {made['footprints']} ICs, in_pad {made['in_pad']}, "
                + ", ".join(f"{verdict} {count}" for verdict, count in sorted(made["verdicts"].items()) if count))
    out["totals"] = {"boards": len(out["boards"]), "footprints": sum(made["footprints"] for made in out["boards"].values()),
                     "verdicts": dict(sorted(counted.items()))}
    return out


def text_of(made: dict) -> str:
    return json.dumps(made, indent=1, sort_keys=True) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pcbx.fanout.benchmark",
                                     description="the decision table of the inward fan-out for every IC of the benchmark")
    parser.add_argument("--out", default="", help="write the table to this file")
    parser.add_argument("--check", action="store_true", help=f"compare with {STORED.as_posix()}: exit 1 where they differ")
    parser.add_argument("--only", default="", help="these boards only, comma separated")
    args = parser.parse_args(argv)
    only = [name.strip() for name in args.only.split(",") if name.strip()] or None
    made = table(ROOT, only=only, say=lambda line: print(line, flush=True))
    print(json.dumps(made["totals"]), "failed:", json.dumps(made["failed"]), flush=True)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text_of(made), encoding="utf-8")
    code = 1 if made["failed"] else 0
    if args.check:
        stored = json.loads((ROOT / STORED).read_text(encoding="utf-8"))
        for name, entry in made["boards"].items():
            if stored["boards"].get(name) != entry:
                print(f"DIFFERENT from the stored table: {name}", flush=True)
                code = 1
        if not only and (set(stored["boards"]) != set(made["boards"]) or stored["totals"] != made["totals"]):
            print("DIFFERENT from the stored table: the boards or the totals", flush=True)
            code = 1
        print("the stored table is what the code gives" if code == 0 else "NOT the stored table", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
