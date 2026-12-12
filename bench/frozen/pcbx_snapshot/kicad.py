"""
pcbx.kicad - every call into KiCad itself, in one place.

pcbx reads and writes KiCad files with its own lossless reader (pcbx.sexpr, pcbx.board). KiCad is called only
for what only KiCad can do, each time in a process of its own (one board per process: sources/FC/H743_FC/
FAILURE_LOG.md:26):

    kicad-cli            version, DRC with schematic parity (JSON), netlist export, plots
    KiCad's own Python   zone fill, footprint moves / flips, Specctra DSN export and SES import,
                         pad polygons for the verification of pcbx's own geometry

KiCad is found by `find()`: environment variable PCBX_KICAD_CLI, then kicad-cli on PATH, then the usual
install folders. Its Python is the python.exe beside kicad-cli. The version is read from `kicad-cli version`.
Supported: KiCad 9 (tested with 9.0.6). KiCad 10 uses the same commands; the calls that differ are guarded by
`KiCad.major`.

No function here writes to the path it was given as input: results go to `out` paths the caller names.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from . import ROOT

TMP = ROOT / "tmp"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class KiCadError(RuntimeError):
    """KiCad could not be found or a KiCad call failed (the message holds the command and its output)."""


@dataclass
class KiCad:
    cli: Path
    python: Optional[Path]
    version: str

    @property
    def major(self) -> int:
        try:
            return int(self.version.split(".")[0])
        except ValueError:
            return 0

    def __str__(self) -> str:
        return f"KiCad {self.version} ({self.cli})"


_found: Optional[KiCad] = None
last_stderr = ""          # what KiCad's Python wrote to stderr in the last run_python call (warnings of KiCad)

# Every KiCad Python job starts with this: messages KiCad would show in a window go to stderr instead, so a
# batch run never waits for somebody to click (a "Message" window appeared once while a board was loaded).
# Asserts of wxWidgets are switched off as well, as the engine's pcbx/kicad.py has done since 2026-12-01 (K-020,
# 2026-12-07: a "wxWidgets Debug Alert" window of a job started through THIS file stood on the owner's screen at
# 20:47 - KiCad met a length beyond its 32-bit nanometres - and held the job until somebody clicked). The call
# changes no number a job returns: where KiCad would have asked, it goes on as it does after a click on "No".
_PREAMBLE = """
try:
    import wx
    wx.Log.SetActiveTarget(wx.LogStderr())
    try:
        wx.DisableAsserts()
    except Exception:
        pass
except Exception:
    pass
"""


def _candidates() -> List[Path]:
    out: List[Path] = []
    env = os.environ.get("PCBX_KICAD_CLI")
    if env:
        out.append(Path(env))
    which = shutil.which("kicad-cli")
    if which:
        out.append(Path(which))
    cache = ROOT / "tools" / "local_tools.json"
    try:
        out.append(Path(json.loads(cache.read_text(encoding="utf-8"))["kicad_cli"]))
    except (OSError, ValueError, KeyError):
        pass
    for base in (Path(r"C:\Program Files\KiCad"), Path(r"D:\KiCad"), Path(r"D:\kicad"), Path(r"C:\KiCad")):
        if base.is_dir():
            out.append(base / "bin" / "kicad-cli.exe")
            for sub in sorted(base.iterdir(), reverse=True):
                out.append(sub / "bin" / "kicad-cli.exe")
    for unix in ("/usr/bin/kicad-cli", "/usr/local/bin/kicad-cli",
                 "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"):
        out.append(Path(unix))
    return out


def find(refresh: bool = False) -> KiCad:
    """The KiCad installation pcbx uses. Raises KiCadError with the places that were tried."""
    global _found
    if _found is not None and not refresh:
        return _found
    tried = []
    for cli in _candidates():
        tried.append(str(cli))
        if not cli.is_file():
            continue
        try:
            done = subprocess.run([str(cli), "version"], capture_output=True, text=True, timeout=60,
                                  creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            continue
        version = (done.stdout or "").strip().splitlines()[-1].strip() if done.stdout.strip() else ""
        if done.returncode != 0 or not version:
            continue
        python = None
        for name in ("python.exe", "python3", "python"):
            if (cli.parent / name).is_file():
                python = cli.parent / name
                break
        _found = KiCad(cli=cli, python=python, version=version)
        return _found
    raise KiCadError("kicad-cli was not found. Set PCBX_KICAD_CLI to its full path. Tried: " + "; ".join(tried))


def run_cli(args: Sequence[str], timeout: float = 600.0, cwd=None, check: bool = False) -> subprocess.CompletedProcess:
    """kicad-cli with the given arguments, no window, output captured."""
    kicad = find()
    done = subprocess.run([str(kicad.cli), *map(str, args)], capture_output=True, text=True, timeout=timeout,
                          cwd=str(cwd) if cwd else None, creationflags=NO_WINDOW, encoding="utf-8", errors="replace")
    if check and done.returncode != 0:
        raise KiCadError(f"kicad-cli {' '.join(map(str, args))} exited {done.returncode}: "
                         f"{(done.stderr or done.stdout)[-800:]}")
    return done


def run_python(script: str, args: Sequence[str] = (), timeout: float = 600.0) -> str:
    """A script in KiCad's own Python (it has `pcbnew`). Returns stdout; raises KiCadError on a non-zero exit.
    The script file is written to ES/tmp and removed afterwards."""
    kicad = find()
    if kicad.python is None:
        raise KiCadError(f"{kicad} has no Python beside kicad-cli; zone fill and footprint moves need it")
    TMP.mkdir(parents=True, exist_ok=True)
    path = TMP / f"kpy_{uuid.uuid4().hex[:10]}.py"
    path.write_text(_PREAMBLE + textwrap.dedent(script), encoding="utf-8")
    try:
        done = subprocess.run([str(kicad.python), str(path), *map(str, args)], capture_output=True, text=True,
                              timeout=timeout, creationflags=NO_WINDOW, encoding="utf-8", errors="replace")
    finally:
        try:
            path.unlink()
        except OSError:
            pass
    global last_stderr
    last_stderr = done.stderr or ""
    if done.returncode != 0:
        raise KiCadError(f"KiCad Python exited {done.returncode} (0x{done.returncode & 0xFFFFFFFF:X}): "
                         f"{(done.stderr or '')[-1200:]}\n{(done.stdout or '')[-400:]}")
    return done.stdout


# --------------------------------------------------------------------------------------------- DRC
def drc(board: Path, out_json: Optional[Path] = None, parity: bool = True, all_track_errors: bool = True,
        timeout: float = 900.0) -> dict:
    """KiCad's design rules check on a SAVED board file, as a dict (kicad-cli pcb drc --format json).

    The .kicad_pro and .kicad_dru beside the board are the rules KiCad applies (without them KiCad falls back to
    its defaults: sources/FC/H743_FC/analysis/FINDINGS.md:360). Zones are NOT refilled by KiCad 9's command line:
    call refill_zones() first when copper changed. `parity` needs the schematic beside the board.

    Keys of the result: 'violations', 'unconnected_items', 'schematic_parity' (lists), 'kicad_version', 'source'.
    """
    board = Path(board)
    own_file = out_json is None
    if own_file:
        TMP.mkdir(parents=True, exist_ok=True)
        out_json = TMP / f"drc_{uuid.uuid4().hex[:10]}.json"
    args = ["pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", "--output", str(out_json)]
    if all_track_errors:
        args.append("--all-track-errors")
    if parity:
        args.append("--schematic-parity")
    args.append(str(board))
    done = run_cli(args, timeout=timeout)
    try:
        report = json.loads(Path(out_json).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise KiCadError(f"kicad-cli pcb drc wrote no readable report for {board.name} (exit {done.returncode}): "
                         f"{(done.stderr or done.stdout)[-600:]}") from error
    finally:
        if own_file:
            try:
                Path(out_json).unlink()
            except OSError:
                pass
    report.setdefault("violations", [])
    report.setdefault("unconnected_items", [])
    report.setdefault("schematic_parity", [])
    return report


def drc_summary(report: dict) -> dict:
    """Counts of a DRC report: errors and warnings by type (excluded findings left out), unconnected, parity."""
    errors: Dict[str, int] = {}
    warnings: Dict[str, int] = {}
    for violation in report.get("violations", []):
        if violation.get("excluded"):
            continue
        bucket = errors if violation.get("severity") == "error" else warnings
        bucket[violation.get("type", "?")] = bucket.get(violation.get("type", "?"), 0) + 1
    parity_errors = sum(1 for p in report.get("schematic_parity", [])
                        if p.get("severity") == "error" and not p.get("excluded"))
    return {"errors": sum(errors.values()), "errors_by_type": errors,
            "warnings": sum(warnings.values()), "warnings_by_type": warnings,
            "unconnected": len([u for u in report.get("unconnected_items", []) if not u.get("excluded")]),
            "parity": len(report.get("schematic_parity", [])), "parity_errors": parity_errors,
            "kicad_version": report.get("kicad_version", "")}


# --------------------------------------------------------------------------------------------- KiCad Python jobs
_FILL = r'''
import sys, json, pcbnew
src, dst = sys.argv[1], sys.argv[2]
board = pcbnew.LoadBoard(src)
if board is None:
    print(json.dumps({"error": "KiCad could not load the board"})); sys.exit(3)
zones = board.Zones()
filler = pcbnew.ZONE_FILLER(board)
filler.Fill(zones)
filled = sum(1 for z in zones if z.IsFilled())
pcbnew.SaveBoard(dst, board, True)            # True: the project file is left alone
print(json.dumps({"zones": len(zones), "filled": filled, "version": pcbnew.GetBuildVersion()}))
'''


def refill_zones(board: Path, out: Path, timeout: float = 900.0) -> dict:
    """Have KiCad fill every zone of `board` and save the result as `out` (a different file).

    KiCad rewrites the whole file in its own format, so `out` is not byte-comparable with `board`. The project
    file beside `out` is not touched; copy the .kicad_pro / .kicad_dru beside `board` first if `out` is in
    another folder, because the fill uses the project's clearances.
    """
    board, out = Path(board), Path(out)
    if board.resolve() == out.resolve():
        raise KiCadError("refill_zones never writes over its input: give another output path")
    out.parent.mkdir(parents=True, exist_ok=True)
    result = json.loads(run_python(_FILL, [board, out], timeout=timeout).strip().splitlines()[-1])
    if "error" in result:
        raise KiCadError(f"{result['error']}: {board}")
    return result


_PLACE = r'''
import sys, json, pcbnew
src, dst, job = sys.argv[1], sys.argv[2], json.load(open(sys.argv[3], encoding="utf-8"))
board = pcbnew.LoadBoard(src)
if board is None:
    print(json.dumps({"error": "KiCad could not load the board"})); sys.exit(3)
done, missing = [], []
for move in job["moves"]:
    fp = board.FindFootprintByReference(move["ref"])
    if fp is None:
        missing.append(move["ref"]); continue
    want_back = move.get("side") == "B"
    if move.get("side") in ("F", "B") and want_back != fp.IsFlipped():
        # flip about the footprint's own position, left-right, so the result does not depend on a user setting
        try:
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        except (AttributeError, TypeError):
            fp.Flip(fp.GetPosition(), True)
    if "rot" in move and move["rot"] is not None:
        fp.SetOrientationDegrees(float(move["rot"]))
    if "x" in move and move["x"] is not None:
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(float(move["x"])), pcbnew.FromMM(float(move["y"]))))
    if "locked" in move:
        fp.SetLocked(bool(move["locked"]))
    done.append(move["ref"])
if job.get("fill"):
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(dst, board, True)
print(json.dumps({"moved": len(done), "missing": missing}))
'''


def apply_placement(board: Path, out: Path, moves: List[dict], fill: bool = False, timeout: float = 900.0) -> dict:
    """Move footprints with KiCad's own code and save as `out`.

    moves: [{"ref": "C12", "x": 101.5, "y": 80.25, "rot": 90.0, "side": "F" | "B", "locked": bool}, ...] -
    x / y in mm (board coordinates), rot in degrees as KiCad shows it, every key but `ref` optional.
    The order of operations per part is: side, then rotation, then position - the same order pcbx.board uses
    for its in-memory prediction. Footprints are never changed through the live editor API (HR-TOOL-03).
    """
    board, out = Path(board), Path(out)
    if board.resolve() == out.resolve():
        raise KiCadError("apply_placement never writes over its input: give another output path")
    TMP.mkdir(parents=True, exist_ok=True)
    job = TMP / f"place_{uuid.uuid4().hex[:10]}.json"
    job.write_text(json.dumps({"moves": moves, "fill": fill}), encoding="utf-8")
    try:
        result = json.loads(run_python(_PLACE, [board, out, job], timeout=timeout).strip().splitlines()[-1])
    finally:
        try:
            job.unlink()
        except OSError:
            pass
    if "error" in result:
        raise KiCadError(f"{result['error']}: {board}")
    return result


_DSN = r'''
import sys, json, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
ok = pcbnew.ExportSpecctraDSN(board, sys.argv[2])
print(json.dumps({"ok": bool(ok)}))
'''

_SES = r'''
import sys, json, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
ok = pcbnew.ImportSpecctraSES(board, sys.argv[2])
if len(sys.argv) > 4 and sys.argv[4] == "fill":
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(sys.argv[3], board, True)
print(json.dumps({"ok": bool(ok), "tracks": len(board.GetTracks())}))
'''


def export_dsn(board: Path, dsn: Path, timeout: float = 600.0) -> bool:
    """Specctra DSN of a saved board (the input format of Freerouting and other external routers)."""
    Path(dsn).parent.mkdir(parents=True, exist_ok=True)
    return bool(json.loads(run_python(_DSN, [board, dsn], timeout=timeout).strip().splitlines()[-1])["ok"])


def import_ses(board: Path, ses: Path, out: Path, fill: bool = True, timeout: float = 900.0) -> dict:
    """Bring a Specctra session file back onto `board` and save as `out`."""
    if Path(board).resolve() == Path(out).resolve():
        raise KiCadError("import_ses never writes over its input: give another output path")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    return json.loads(run_python(_SES, [board, ses, out, "fill" if fill else "nofill"], timeout=timeout)
                      .strip().splitlines()[-1])


_PADS = r'''
import sys, json, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
ERR = pcbnew.FromMM(0.002)
layer_ids = [l for l in board.GetEnabledLayers().CuStack()]
out = {"version": pcbnew.GetBuildVersion(), "footprints": {}}
for fp in board.GetFootprints():
    ref = fp.GetReference()
    pos = fp.GetPosition()
    entry = {"x": pcbnew.ToMM(pos.x), "y": pcbnew.ToMM(pos.y), "rot": fp.GetOrientationDegrees(),
             "side": "B" if fp.IsFlipped() else "F", "pads": []}
    for pad in fp.Pads():
        p = pad.GetPosition()
        polys = {}
        for lid in layer_ids:
            if not pad.IsOnLayer(lid):
                continue
            poly = pcbnew.SHAPE_POLY_SET()
            try:
                pad.TransformShapeToPolygon(poly, lid, 0, ERR, pcbnew.ERROR_INSIDE)
            except Exception as e:
                continue
            if poly.OutlineCount() == 0:
                continue
            line = poly.Outline(0)
            pts = [(pcbnew.ToMM(line.CPoint(i).x), pcbnew.ToMM(line.CPoint(i).y)) for i in range(line.PointCount())]
            polys[pcbnew.LayerName(lid)] = {"area": pcbnew.ToMM(pcbnew.ToMM(poly.Area())), "pts": pts if len(sys.argv) > 3 else None,
                                              "bbox": [pcbnew.ToMM(poly.BBox().GetLeft()), pcbnew.ToMM(poly.BBox().GetTop()),
                                                       pcbnew.ToMM(poly.BBox().GetRight()), pcbnew.ToMM(poly.BBox().GetBottom())]}
        entry["pads"].append({"number": pad.GetNumber(), "x": pcbnew.ToMM(p.x), "y": pcbnew.ToMM(p.y),
                              "net": pad.GetNetname(), "drill": pcbnew.ToMM(pad.GetDrillSize().x),
                              "polys": polys})
    out["footprints"].setdefault(ref, []).append(entry)
json.dump(out, open(sys.argv[2], "w", encoding="utf-8"))
print(json.dumps({"footprints": len(out["footprints"])}))
'''


def pad_dump(board: Path, out_json: Path, with_points: bool = False, timeout: float = 900.0) -> dict:
    """Pad positions, nets and copper polygons (area, bounding box per layer) as KiCad itself computes them.
    Used by the tests that check pcbx's own geometry against KiCad's (CASE-018)."""
    args = [board, out_json] + (["points"] if with_points else [])
    run_python(_PADS, args, timeout=timeout)
    return json.loads(Path(out_json).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------------- schematic
def export_netlist(schematic: Path, out: Path, fmt: str = "kicadsexpr", timeout: float = 300.0) -> Path:
    """The netlist of a root schematic (all sheets), written by KiCad: kicad-cli sch export netlist."""
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    run_cli(["sch", "export", "netlist", "--format", fmt, "--output", str(out), str(schematic)], timeout=timeout,
            check=True)
    if not Path(out).is_file():
        raise KiCadError(f"kicad-cli wrote no netlist for {schematic}")
    return Path(out)


def erc(schematic: Path, timeout: float = 300.0) -> dict:
    """KiCad's electrical rules check of a root schematic as a dict (kicad-cli sch erc --format json)."""
    TMP.mkdir(parents=True, exist_ok=True)
    out = TMP / f"erc_{uuid.uuid4().hex[:10]}.json"
    run_cli(["sch", "erc", "--format", "json", "--severity-all", "--output", str(out), str(schematic)], timeout=timeout)
    try:
        return json.loads(out.read_text(encoding="utf-8"))
    finally:
        try:
            out.unlink()
        except OSError:
            pass


def export_svg(board: Path, out_dir: Path, layers: Sequence[str], timeout: float = 300.0, black_and_white: bool = False,
               page_size_mode: int = 2) -> subprocess.CompletedProcess:
    """Plot layers of a saved board to SVG (one file, layers overlaid): the before / after images of a run."""
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    args = ["pcb", "export", "svg", "--output", str(out_dir), "--layers", ",".join(layers),
            "--page-size-mode", str(page_size_mode), "--exclude-drawing-sheet"]
    if black_and_white:
        args.append("--black-and-white")
    args.append(str(board))
    return run_cli(args, timeout=timeout)


# --------------------------------------------------------------------------------------------- project copies
PROJECT_SUFFIXES = (".kicad_pro", ".kicad_dru", ".kicad_sch", ".kicad_sym", ".kicad_wks")
PROJECT_NAMES = ("fp-lib-table", "sym-lib-table")


def copy_project_context(source_dir: Path, target_dir: Path, source_stem: str, target_stem: Optional[str] = None,
                         with_schematic: bool = True) -> List[Path]:
    """Copy what KiCad needs beside a board to judge it: <stem>.kicad_pro, <stem>.kicad_dru, the schematic
    sheets (all .kicad_sch of the folder tree), library tables and local libraries. The board itself is not
    copied. With `target_stem` the project and rules files are renamed to match a renamed board; the root
    schematic too (KiCad pairs board and schematic by name)."""
    source_dir, target_dir = Path(source_dir), Path(target_dir)
    target_stem = target_stem or source_stem
    copied: List[Path] = []
    target_dir.mkdir(parents=True, exist_ok=True)
    for path in sorted(source_dir.rglob("*")):
        if not path.is_file() or "_holdout" in path.parts:
            continue
        relative = path.relative_to(source_dir)
        suffix = path.suffix.lower()
        wanted = path.name in PROJECT_NAMES or suffix in PROJECT_SUFFIXES or suffix == ".kicad_mod"
        if not wanted:
            continue
        if suffix in (".kicad_pro", ".kicad_dru") and path.stem != source_stem:
            continue
        if suffix == ".kicad_sch" and not with_schematic:
            continue
        name = relative
        if len(relative.parts) == 1 and path.stem == source_stem and suffix in (".kicad_pro", ".kicad_dru", ".kicad_sch"):
            name = Path(target_stem + path.suffix)
        destination = target_dir / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
        copied.append(destination)
    return copied
