r"""
tools/time_limit_rows.py - the measured rows behind the plugin's time limit (task C-757): pcbx/plugin/pcbx_kicad/time_limit_rows.json.

    python tools/time_limit_rows.py            writes the file again from its sources
    python tools/time_limit_rows.py --check    says whether the file is what its sources give (exit 1 where it is not)
    ... --root DIR                             reads the sources in DIR (a work copy holds no results/: the tree's are read)

THE SOURCES: results/floor.json (v1.0.0's floor: every row's seconds and whether it ended with a board), the two
manifests of the benchmark (each row's stage, parts, copper layers, time limit and input board) and the input boards
themselves: a board's CONNECTIONS are counted here as the plugin counts them on the open board - per net its pads less
one, summed (pcbx_kicad.time_limit.size_of) - because the manifest's own count stops at 499.
A place row of the benchmark runs `pcbx all`: its command is `all`. An input board that is not there (the two boards git
does not hold) keeps the connections the file has; --check says which.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROWS_FILE = ROOT / "pcbx" / "plugin" / "pcbx_kicad" / "time_limit_rows.json"
PAD_NET = re.compile(r'\(net\s+(\d+)\s+"(?:[^"\\]|\\.)*"\)')        # a pad's net, and the board's own declaration of it (once)


def connections_of(board_text: str) -> int:
    """Per net its pads less one, summed - from a board file's text (KiCad 9: a pad says `(net N "name")`, a track `(net N)`)."""
    counts = {}
    for code in PAD_NET.findall(board_text):
        counts[code] = counts.get(code, 0) + 1
    return sum(count - 2 for code, count in counts.items() if code != "0" and count > 2)      # one of them is the declaration


def manifest_rows(root: Path = ROOT) -> dict:
    found = {}
    for name in ("manifest.json", "manifest_v2.json"):
        for row in json.loads((root / "bench" / name).read_text(encoding="utf-8")).get("rows") or []:
            found.setdefault(row.get("id") or f"{row.get('board')}.{row.get('stage')}", row)
    return found


def make(root: Path = ROOT, stored=None):
    """-> (the file's document, the rows whose input board is not here). `stored`: the document as it stands, for the
    connections of a board that is not here."""
    floor = json.loads((root / "results" / "floor.json").read_text(encoding="utf-8"))
    manifest = manifest_rows(root)
    before = {row["row"]: row for row in (stored or {}).get("rows") or []}
    rows, not_here = [], []
    for name in sorted(floor.get("rows") or {}):
        measured, row = floor["rows"][name], manifest.get(name)
        if row is None or measured.get("time_s") is None:
            continue
        board = root / str(row.get("input"))
        if board.is_file():
            connections = connections_of(board.read_text(encoding="utf-8", errors="replace"))
        elif name in before:
            connections = before[name]["connections"]
            not_here.append(name)
        else:
            not_here.append(name)
            continue
        rows.append({"row": name, "command": "route" if row.get("stage") == "route" else "all", "connections": connections,
                     "parts": row.get("footprints"), "layers": row.get("copper_layers"), "seconds": measured.get("time_s"),
                     "limit_s": row.get("time_limit_s"), "board": bool(measured.get("result"))})
    document = {"what": "the benchmark's measured rows behind the plugin's time limit (pcbx_kicad.time_limit, task C-757)",
                "made_by": "python tools/time_limit_rows.py",
                "from": {"results/floor.json": {"written": floor.get("written"), "engine": floor.get("engine")},
                         "bench/manifest.json + bench/manifest_v2.json": "stage, footprints, copper_layers, time_limit_s, input",
                         "connections": "per net its pads less one, summed, counted in each row's input board"},
                "rows": rows}
    return document, not_here


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    root = Path(argv[argv.index("--root") + 1]).resolve() if "--root" in argv and argv.index("--root") + 1 < len(argv) else ROOT
    stored = json.loads(ROWS_FILE.read_text(encoding="utf-8")) if ROWS_FILE.is_file() else None
    document, not_here = make(root, stored)
    if "--check" in argv:
        same = stored is not None and stored.get("rows") == document["rows"]
        print(f"{ROWS_FILE.relative_to(ROOT).as_posix()}: {len(document['rows'])} rows; "
              + ("as its sources give it" if same else "NOT what its sources give") + f" (sources read in {root})"
              + (f"; input boards that are not there (their connections as stored): {', '.join(not_here)}" if not_here else ""))
        return 0 if same else 1
    ROWS_FILE.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {ROWS_FILE} ({len(document['rows'])} rows; sources read in {root})" + (f"; not there: {', '.join(not_here)}" if not_here else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
