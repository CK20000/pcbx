r"""
tools/fresh_clone.py - pcbx FROM A FRESH CLONE (task C-753): what a person gets who clones the repository and follows
the README - and what the clone LACKS that the working folder has.

    python tools/fresh_clone.py [--commit HEAD] [--into DIR] [--report DIR] [--wheels DIR] [--no-network]
                                [--skip-tests] [--tests-minutes 150] [--keep] [--root DIR]

ONE run does, without a window (every child process is hidden; KiCad is asked through kicad-cli and its own Python):

  1. THE CLONE      `git clone` of this repository into a new short folder (default <root>/tmp/fc_<commit>), the commit
                    checked out: TRACKED FILES ONLY, under the git settings a clone gets on this PC (core.autocrlf as git's
                    own configuration says - a clone has no setting of its own). Every tracked file of the clone is held
                    against the same file of the working folder: the same bytes? only the line ends different? other?
                    And the stage inputs the benchmark pins by sha256 (the two manifests) against the clone's bytes.
  2. THE ENVIRONMENT  `python -m venv .venv` in the clone with this Python's base interpreter, then the README's
                    `pip install -r requirements.txt`: from the clone's own vendor/wheels where it has them, else FROM
                    THE NETWORK (said so), and where the network gives nothing: from --wheels (default: the working
                    folder's vendor/wheels) - which a clone does not have, and the report says that.
  3. THREE COMMANDS in the clone with the clone's Python, as the README types them: `pcbx route` on the smallest
                    benchmark board (5 minutes at most), `pcbx area blocks` and `pcbx params --short` on a small board
                    with a schematic. Each: the exit code, the seconds, what its ONE document says.
  4. THE QUICK TESTS  `python run_tests.py --quick` in the clone (stopped after --tests-minutes, with what ran until then):
                    the modules that are not green there, each with its first lines, and the skips with their reasons.
  5. WHAT A CLONE LACKS, NAMED: the paths of the working folder that git does not track and that tracked code names
                    (`vendor`, `boards` ...), the files whose bytes a clone changes, the tests that miss something.

NO BOX ON THE SCREEN: a clone lacks files the working folder has, and a test that runs the plugin's REAL button on such a
file gets the button's message box - on the screen (2026-12-10 19:06: boards/ is not in git). So the clone's tests are
run ONLY where every test file that runs the real button (`PcbxAction().Run()`) has a stand-in for `wx.MessageBox`;
otherwise they are NOT RUN and the report names the files.
LOCAL DATA: a module that is not green in the clone only because it reads a path git does not track is named under
`needs_local_data` by that path - what a clone lacks, not what is broken.
THE CLONE IS ITS OWN ROOT: pcbx takes as its root the first parent folder that holds BOTH knowledge/ and boards/
(pcbx/__init__.py `_find_root`), and a clone has no boards/ - so a clone that lies INSIDE the working folder (as this
tool's does: <root>/tmp) would take the WORKING FOLDER as its root: its knowledge/, its boards/, its tmp/, and the
second router's child would even run the working folder's engine (found by BUILDER-B's reading of the first report,
2026-12-10). Before anything runs in the clone its own Python is asked what `pcbx.ROOT` is; where that is not the
clone, boards/holdout_hashes.json is laid into the clone - the hashes alone, as the benchmark's runner lays them into
an engine snapshot - and it is asked again. The report says both answers (`root`); where the clone is still not its
own root NOTHING is run in it.

WRITTEN: <report dir>/report.json (everything) and <report dir>/report.txt (ten lines; the README's sentence about a
fresh clone is written from them). Default report dir: <root>/results/fresh_clone/<commit>. The clone is removed at
the end unless --keep. Nothing of the working folder is written but the report (and the clone under tmp/).
The holdout's folders are never opened: a name that is not tracked is only NAMED, never listed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ROUTE_BOARD = "bench/boards/synth_led_2layer/route"            # the smallest route row of the benchmark
SMALL_BOARD = "bench/boards/public_rp2040_minimal/place"       # a small board with its schematic (blocks, values)
NEVER_LISTED = ("boards_new", "librevna", "bitaxe_ultra", "holdout")      # named at most, never opened (HOLDOUT.md)
OWN_FOLDERS = (".git", ".venv", "tmp", "_runs", "work", "swarm", "report_build", "__pycache__")   # the work itself, no input
ENV_OUT = ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PCBX_HOME", "PCBX_TRY", "PCBX_QUICK", "PCBX_PIDS_FILE", "VIRTUAL_ENV")
# not in git ON PURPOSE (the coordinator, 2026-12-10): said so wherever one of them is named as missing
ON_PURPOSE = {"bench/boards/sensor_board": "one of v1's two holdout boards (seen now): kept out of git on purpose",
              "bench/boards/tinytapeout_rp2040": "one of v1's two holdout boards (seen now): kept out of git on purpose"}


def run(command, cwd, timeout, env=None):
    """A hidden child process -> {"exit", "seconds", "stdout", "stderr", "timed_out"}; never raises for a non-zero exit."""
    started = time.time()
    try:
        done = subprocess.run([str(word) for word in command], cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW, timeout=timeout)
        return {"exit": done.returncode, "seconds": round(time.time() - started, 1), "stdout": done.stdout, "stderr": done.stderr,
                "timed_out": False}
    except subprocess.TimeoutExpired as late:
        text = lambda value: value.decode("utf-8", "replace") if isinstance(value, bytes) else (value or "")       # noqa: E731
        return {"exit": None, "seconds": round(time.time() - started, 1), "stdout": text(late.stdout), "stderr": text(late.stderr),
                "timed_out": True}
    except OSError as error:
        return {"exit": None, "seconds": round(time.time() - started, 1), "stdout": "", "stderr": f"{type(error).__name__}: {error}",
                "timed_out": False}


def git(*words, cwd=None, timeout=600):
    return run(["git", *words], cwd or ROOT, timeout)          # (ROOT at the call: --root may have named another)


def clean_env():
    """The environment of a person's fresh shell: nothing that points at the working folder."""
    env = {name: value for name, value in os.environ.items() if name not in ENV_OUT}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def remove_tree(folder: Path) -> None:
    """A folder with all it holds - git's own files in a clone are read-only: made writable where that stops it."""
    def writable(function, path, _info):
        os.chmod(path, stat.S_IWRITE)
        function(path)
    if folder.exists():
        if sys.version_info >= (3, 12):
            shutil.rmtree(folder, onexc=writable)
        else:
            shutil.rmtree(folder, onerror=writable)


def line_ends(data: bytes) -> str:
    crlf = data.count(b"\r\n")
    lf = data.count(b"\n") - crlf
    return "crlf" if crlf and not lf else "lf" if lf and not crlf else "mixed" if crlf and lf else "none"


# ------------------------------------------------------------------------------------------------- 1. the clone
def clone(commit: str, into: Path) -> dict:
    told = {"folder": str(into)}
    remove_tree(into)
    into.parent.mkdir(parents=True, exist_ok=True)
    made = git("clone", "--quiet", "--no-checkout", str(ROOT), str(into), timeout=1800)
    if made["exit"] != 0:
        told["problem"] = "git clone: " + (made["stderr"] or "").strip()[-400:]
        return told
    out = git("checkout", "--quiet", "--detach", commit, cwd=into, timeout=1800)
    if out["exit"] != 0:
        told["problem"] = "git checkout: " + (out["stderr"] or "").strip()[-400:]
        return told
    told["commit"] = git("rev-parse", "HEAD", cwd=into)["stdout"].strip()
    told["subject"] = git("log", "-1", "--format=%s", cwd=into)["stdout"].strip()[:160]
    told["core.autocrlf"] = git("config", "--get", "core.autocrlf", cwd=into)["stdout"].strip() or "(not set)"
    told["gitattributes"] = bool(git("ls-files", ".gitattributes", cwd=into)["stdout"].strip())
    tracked = [name for name in git("ls-files", "-z", cwd=into)["stdout"].split("\0") if name]
    told["tracked_files"] = len(tracked)
    same, only_line_ends, other, gone = 0, [], [], []
    for name in tracked:
        mine, theirs = into / name, ROOT / name
        if not theirs.is_file():
            gone.append(name)
            continue
        cloned, working = mine.read_bytes(), theirs.read_bytes()
        if cloned == working:
            same += 1
        elif cloned.replace(b"\r\n", b"\n") == working.replace(b"\r\n", b"\n"):
            only_line_ends.append({"file": name, "clone": line_ends(cloned), "working_folder": line_ends(working)})
        else:
            other.append(name)
    by_kind = {}
    for row in only_line_ends:
        key = (Path(row["file"]).parts[0] if "/" in row["file"] else "(root)") + " " + (Path(row["file"]).suffix or "(none)")
        by_kind[key] = by_kind.get(key, 0) + 1
    told["against_the_working_folder"] = {
        "the_same_bytes": same, "only_the_line_ends_differ": len(only_line_ends), "other_content": len(other),
        "not_in_the_working_folder": len(gone),
        "line_ends_by_folder_and_kind": dict(sorted(by_kind.items(), key=lambda item: -item[1])[:40]),
        "line_ends_examples": only_line_ends[:12], "other_content_files": other[:40], "not_in_the_working_folder_files": gone[:20]}
    return told


def pinned_inputs(into: Path) -> dict:
    """The stage inputs the benchmark pins by sha256 (bench/manifest.json, bench/manifest_v2.json: `files` of every row),
    held against the clone's bytes: a row whose pinned file a clone changes or lacks cannot be run there as it is pinned."""
    pins = {}
    for name in ("manifest.json", "manifest_v2.json"):
        path = into / "bench" / name
        if not path.is_file():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")).get("rows") or []:
            for entry in row.get("files") or []:
                pins.setdefault(entry["path"], {"sha256": entry["sha256"], "rows": []})["rows"].append(row.get("id"))
    same, changed, missing, rows_touched = 0, [], [], set()
    for path, pin in pins.items():
        there = into / path
        if not there.is_file():
            missing.append(path)
            rows_touched.update(pin["rows"])
        elif hashlib.sha256(there.read_bytes()).hexdigest() == pin["sha256"]:
            same += 1
        else:
            changed.append(path)
            rows_touched.update(pin["rows"])
    on_purpose = [path for path in missing if any(path.startswith(folder + "/") for folder in ON_PURPOSE)]
    return {"pinned_files": len(pins), "the_pinned_bytes": same, "other_bytes": len(changed), "not_in_the_clone": len(missing),
            "not_in_the_clone_on_purpose": len(on_purpose),
            "rows": len({row for pin in pins.values() for row in pin["rows"]}), "rows_not_as_pinned": sorted(rows_touched),
            "other_bytes_files": changed[:20], "not_in_the_clone_files": missing[:20]}


# ------------------------------------------------------------------------------------------------- 2. the environment
def environment(into: Path, wheels: Path, network: bool) -> dict:
    base = Path(sys.base_prefix) / ("python.exe" if os.name == "nt" else "bin/python3")
    told = {"python": sys.version.split()[0], "tried": []}
    made = run([base, "-m", "venv", into / ".venv"], into, 900, clean_env())
    told["venv"] = {"exit": made["exit"], "seconds": made["seconds"], "said": (made["stderr"] or "").strip()[-300:]}
    python = into / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    told["python_exe"] = str(python)
    if made["exit"] != 0 or not python.is_file():
        told["problem"] = "the environment could not be made"
        return told
    ways = []
    if (into / "vendor" / "wheels").is_dir():
        ways.append(("the clone's own vendor/wheels", ["--no-index", "--find-links", str(into / "vendor" / "wheels")]))
    if network:
        ways.append(("the network (the README's `pip install -r requirements.txt`)", ["--retries", "2", "--timeout", "30"]))
    if wheels.is_dir():
        ways.append((f"the working folder's wheels ({wheels.relative_to(ROOT).as_posix() if wheels.is_relative_to(ROOT) else wheels}) - "
                     "A CLONE DOES NOT HAVE THEM", ["--no-index", "--find-links", str(wheels)]))
    for name, words in ways:
        done = run([python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", *words, "-r", "requirements.txt"],
                   into, 3600, clean_env())
        last = [line for line in (done["stdout"] + "\n" + done["stderr"]).splitlines() if line.strip()][-3:]
        told["tried"].append({"from": name, "exit": done["exit"], "seconds": done["seconds"], "last_lines": [line[:300] for line in last]})
        if done["exit"] == 0:
            told["installed_from"] = name
            break
    else:
        told["problem"] = "pip installed the requirements by none of the ways"
    frozen = run([python, "-m", "pip", "freeze", "--disable-pip-version-check"], into, 300, clean_env())
    told["packages"] = len([line for line in frozen["stdout"].splitlines() if "==" in line])
    return told


# ------------------------------------------------------------------------------------------------- 3. three commands
ROOT_BY = "boards/holdout_hashes.json"       # what makes a snapshot of pcbx its own root: the hashes alone, no board


def own_root(into: Path, python: Path) -> dict:
    """Is the clone ITS OWN ROOT for pcbx (see the module text)? -> {"as_cloned": what the clone's Python says pcbx.ROOT
    is, "laid": the file laid into the clone to make it its own root (None: none was needed), "root": what it says
    then, "is_the_clone": bool, "problem": why nothing may run in the clone (only where it is not its own root)}."""
    def asked() -> str:
        said = run([python, "-c", "import pcbx; print(pcbx.ROOT)"], into, 120, clean_env())
        return (said["stdout"] or "").strip().splitlines()[-1].strip() if (said["stdout"] or "").strip() else ""

    def same(folder: str) -> bool:
        try:
            return bool(folder) and Path(folder).resolve() == into.resolve()
        except OSError:
            return False

    told = {"as_cloned": asked(), "laid": None}
    told["root"] = told["as_cloned"]
    if not same(told["root"]):
        source = ROOT / ROOT_BY
        if source.is_file():
            target = into / ROOT_BY
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            told["laid"] = ROOT_BY
            told["root"] = asked()
    told["is_the_clone"] = same(told["root"])
    if not told["is_the_clone"]:
        told["problem"] = (f"the clone is not its own root: pcbx.ROOT is {told['root'] or 'not said'} - nothing is run in it "
                           f"(pcbx takes the first parent with knowledge/ and boards/; {ROOT_BY} "
                           + ("was laid in and did not help" if told["laid"] else "is not in the working folder to lay in") + ")")
    return told


def document_of(stdout: str):
    lines = [line for line in stdout.splitlines() if line.strip()]
    try:
        return json.loads(lines[-1]) if lines else None
    except ValueError:
        return None


def commands(into: Path, python: Path) -> list:
    def first(folder, *patterns):                         # a project file where the board has one, else its board file
        return next((path for pattern in patterns for path in sorted((into / folder).glob(pattern))), None)

    route_project = first(ROUTE_BOARD, "*.kicad_pro", "*.kicad_pcb")
    small_board = first(SMALL_BOARD, "*.kicad_pcb")
    small_project = first(SMALL_BOARD, "*.kicad_pro", "*.kicad_pcb")
    asked = [
        ("route", ["route", route_project, "--out", into / "out_route", "--time-limit", "300", "--no-images"], 1500,
         lambda result: {"connections_total": (result.get("run") or {}).get("connections_total"),
                         "connections_open": (result.get("run") or {}).get("connections_open"),
                         "gate": str((result.get("run") or {}).get("gate"))[:120], "board": bool(result.get("board"))}),
        ("area blocks", ["area", "blocks", small_board], 900,
         lambda result: {"footprints": result.get("footprints"), "blocks": len(result.get("blocks") or []),
                         "sheets": len(result.get("sheets") or [])}),
        ("params", ["params", small_project, "--short"], 900,
         lambda result: {"parameters": (result.get("counts") or {}).get("parameters"), "problems": len(result.get("problems") or [])}),
    ]
    told = []
    for name, words, limit, read in asked:
        row = {"command": name}
        if any(word is None for word in words):
            row["problem"] = "the board of this command is not in the clone"
            told.append(row)
            continue
        row["as_typed"] = "python -m pcbx " + " ".join(Path(word).relative_to(into).as_posix() if isinstance(word, Path) else str(word)
                                                       for word in words)
        done = run([python, "-m", "pcbx", *words], into, limit, clean_env())
        document = document_of(done["stdout"])
        row.update(exit=done["exit"], seconds=done["seconds"], timed_out=done["timed_out"], one_document=document is not None,
                   stderr_last=[line[:300] for line in (done["stderr"] or "").splitlines() if line.strip()][-3:])
        if document is not None:
            row["errors"] = [{"code": entry.get("code"), "message": str(entry.get("message"))[:300]} for entry in document.get("errors") or []]
            try:
                row["says"] = read(document.get("result") or {})
            except Exception as error:                                       # noqa: BLE001 - a document of another shape is said
                row["says"] = f"its result could not be read: {type(error).__name__}: {error}"
        told.append(row)
    return told


# ------------------------------------------------------------------------------------------------- 4. the quick tests
MISSING = re.compile(r"""(?:No such file or directory|cannot find the (?:file|path) specified|is not here|does not exist|not found)[^\n]{0,40}?"""
                     r"""['"]([^'"\n]{3,260})['"]""", re.IGNORECASE)
RAISED = re.compile(r"^\s*((?:[A-Za-z_][\w.]*)?(?:Error|Exception|Failure)|AssertionError|KeyError|StopIteration)\b:? ?(.*)$")


def why_not_green(printed: str, into: Path) -> dict:
    """What the modules that are not green printed, read: per module the exceptions that were raised (the last line of
    each traceback) and the paths that were missing - told relative to the clone, so that a path names WHAT A CLONE LACKS."""
    modules, current = {}, None
    inside = re.compile(re.escape(str(into)).replace(r"\\", r"\\{1,2}") + r"""\\{1,2}([^\s'",;)<>|*?]+)""")
    for line in printed.splitlines():
        head = re.match(r"^\[\d+/\d+\] (\S+)$", line)
        if head:
            current = head.group(1)
            continue
        if current is None:
            continue
        text = line.strip()
        row = modules.setdefault(current, {"raised": {}, "missing": {}})
        raised = RAISED.match(text)
        if raised and not text.startswith(("ERROR:", "FAIL:")):
            said = (raised.group(1) + ": " + raised.group(2))[:220]
            row["raised"][said] = row["raised"].get(said, 0) + 1
        found = [path.replace("\\\\", "\\") for path in MISSING.findall(text)]
        if raised or found:                                  # ... and every path of the clone such a line names
            found += [str(into) + "\\" + rest.replace("\\\\", "\\") for rest in inside.findall(text)]
        for path in dict.fromkeys(found):
            try:
                shown = Path(path.rstrip(".")).resolve().relative_to(into.resolve()).as_posix()
            except (ValueError, OSError):
                shown = path
            row["missing"][shown] = row["missing"].get(shown, 0) + 1
    return {name: {"raised": dict(sorted(row["raised"].items(), key=lambda item: -item[1])[:6]),
                   "missing": dict(sorted(row["missing"].items(), key=lambda item: -item[1])[:8])}
            for name, row in modules.items() if row["raised"] or row["missing"]}


BUTTON_RUN = "Pcbx" + "Action().Run()"               # the plugin's real button, run by a test
BOX_STAND_IN = re.compile(r"wx\.MessageBox\s*=")      # ... is harmless only where its message box is a stand-in


def box_hazard(into: Path) -> list:
    """The clone's test files that run the plugin's real button with NO stand-in for its message box -> their names.
    In a clone a file such a test names may not be there, and the button answers a missing board with a box on the
    screen: the tests are run only where this list is empty."""
    found = []
    for folder in ("pcbx/tests", "pcbx/checker/tests", "tests", "bench/tests"):
        for path in sorted((into / folder).glob("test_*.py")):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if BUTTON_RUN in text and not BOX_STAND_IN.search(text):
                found.append(path.relative_to(into).as_posix())
    return found


def needs_local_data(not_green: list, names: list) -> dict:
    """The modules that are not green, by the path git does not track that they missed: {"by_path": {name: [modules]},
    "other": [modules that missed none of them]}. `not_green`: the rows of quick_tests (each with `read.missing`);
    `names`: the untracked names of the working folder (`boards`, `results/judge`, `pcbx/ext/fastroute/fastroute.exe` ...).
    A module is named under EVERY untracked path it missed."""
    by_path, other = {}, []
    ordered = sorted((str(name).strip("/") for name in names if name), key=len, reverse=True)
    for row in not_green:
        missed = list(((row.get("read") or {}).get("missing") or {}))
        hit = set()
        for path in missed:
            shown = str(path).replace("\\", "/").strip("/")
            for name in ordered:
                if shown == name or shown.startswith(name + "/"):
                    hit.add(name)
                    break
        for name in sorted(hit):
            by_path.setdefault(name, []).append(row.get("module"))
        if not hit:
            other.append(row.get("module"))
    return {"by_path": dict(sorted(by_path.items(), key=lambda item: (-len(item[1]), item[0]))), "other": other}


def quick_tests(into: Path, python: Path, report: Path, minutes: float) -> dict:
    results = report / "tests.jsonl"
    if results.exists():
        results.unlink()
    done = run([python, "run_tests.py", "--quick", "--results", results], into, minutes * 60.0, clean_env())
    (report / "tests_printed.txt").write_text(done["stdout"] or "", encoding="utf-8", errors="replace")
    rows = []
    if results.is_file():
        for line in results.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    not_green = [row for row in rows if not row.get("green")]
    skips = {}
    for row in rows:
        for skip in row.get("skips") or []:
            reason = str(skip[-1] if isinstance(skip, (list, tuple)) and skip else skip.get("why") if isinstance(skip, dict) else skip)[:200]
            skips[reason] = skips.get(reason, 0) + 1
    read = why_not_green(done["stdout"] or "", into)
    lacking = {}
    for name, row in read.items():
        for path, count in row["missing"].items():
            parts = path.replace("\\", "/").split("/")
            key = "/".join(parts[:2]) if len(parts) > 1 and ":" not in parts[0] else path
            entry = lacking.setdefault(key, {"times": 0, "modules": []})
            entry["times"] += count
            if name not in entry["modules"]:
                entry["modules"].append(name)
    told = {"exit": done["exit"], "seconds": done["seconds"], "stopped_at_the_limit": done["timed_out"], "limit_minutes": minutes,
            "modules_run": len(rows), "modules_green": len(rows) - len(not_green), "tests_run": sum(row.get("run") or 0 for row in rows),
            "tests_ok": sum(row.get("ok") or 0 for row in rows), "tests_failed": sum(row.get("failed") or 0 for row in rows),
            "tests_errors": sum(row.get("errors") or 0 for row in rows), "tests_skipped": sum(row.get("skipped") or 0 for row in rows),
            "not_green": [{"module": row.get("module"), "exit": row.get("exit"), "failed": row.get("failed"), "errors": row.get("errors"),
                           "why": str(row.get("why") or "")[:300], "not_ok": [str(name)[:200] for name in (row.get("not_ok") or [])[:6]],
                           "read": read.get(str(row.get("module")))}
                          for row in not_green],
            "paths_the_tests_missed": dict(sorted(((key, {"times": entry["times"], "modules": len(entry["modules"]),
                                                         "examples": entry["modules"][:4]}) for key, entry in lacking.items()),
                                                  key=lambda item: -item[1]["modules"])[:40]),
            "skips_by_reason": dict(sorted(skips.items(), key=lambda item: -item[1])[:40]),
            "printed": "tests_printed.txt (beside this report): everything run_tests.py printed",
            "last_lines": [line[:200] for line in (done["stdout"] or "").splitlines()[-6:]]}
    return told


# ------------------------------------------------------------------------------------------------- 5. what a clone lacks
def not_tracked() -> list:
    """The top-level names of the working folder that git does not track (untracked or ignored) and that are no folder of
    the work itself - each only NAMED; whether tracked code names it; never opened."""
    listed = git("--no-optional-locks", "status", "--porcelain", "--ignored", "--untracked-files=normal")["stdout"].splitlines()
    paths = [line[3:].strip().strip('"') for line in listed if line[:2] in ("??", "!!")]
    paths = [path for path in paths if "__pycache__" not in path and not path.endswith((".pyc", ".log"))]
    # a folder git lists whole (`vendor/`) is named as it is; an untracked path inside a tracked folder by its own name
    names = sorted({path.rstrip("/") for path in paths if path.split("/")[0] not in OWN_FOLDERS})       # as git lists them
    sources = [name for name in git("ls-files", "-z", "--", "*.py", "*.md", "*.bat", "*.txt")["stdout"].split("\0") if name]
    texts = {}
    told = []
    for name in names:
        if not name or name in OWN_FOLDERS or name.endswith((".pyc", ".log")):
            continue
        row = {"name": name, "kind": "folder" if (ROOT / name).is_dir() else "file",
               "git_says": "ignored" if any(line[:2] == "!!" and line[3:].strip().strip('"').startswith(name) for line in listed)
               else "untracked"}
        if any(word in name.lower() for word in NEVER_LISTED):
            row["said"] = "the holdout's: named, never opened"
            told.append(row)
            continue
        if name in ON_PURPOSE:
            row["said"] = ON_PURPOSE[name]
        pattern = re.compile(r"""["']""" + re.escape(name).replace("/", r"[/\\]") + r"""["'/\\]""")   # a path that BEGINS with it
        found = []
        for source in sources:
            if source not in texts:
                try:
                    texts[source] = (ROOT / source).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    texts[source] = ""
            if source.endswith(".py") and pattern.search(texts[source]):
                found.append(source)
        row["named_by_tracked_code"] = len(found)
        row["examples"] = found[:5]
        told.append(row)
    return told


def ten_lines(report: dict) -> list:
    made, env, tests = report.get("clone") or {}, report.get("environment") or {}, report.get("tests") or {}
    against = made.get("against_the_working_folder") or {}
    lines = [f"pcbx from a fresh clone - commit {str(made.get('commit'))[:10]} ({made.get('tracked_files')} tracked files), "
             f"{report['made']}, {report['minutes']} minutes"]
    pinned = made.get("pinned_inputs") or {}
    lines.append(f"1. THE CLONE's BYTES (git's core.autocrlf: {made.get('core.autocrlf')}; .gitattributes: "
                 f"{'yes' if made.get('gitattributes') else 'none'}): {against.get('the_same_bytes')} files as in the working folder, "
                 f"{against.get('only_the_line_ends_differ')} with other line ends, {against.get('other_content')} with other content; "
                 f"of the benchmark's {pinned.get('pinned_files')} pinned stage inputs {pinned.get('the_pinned_bytes')} have the pinned "
                 f"bytes, {pinned.get('other_bytes')} other bytes, {pinned.get('not_in_the_clone')} are not in the clone"
                 + (f" ({pinned.get('not_in_the_clone_on_purpose')} of them of v1's two holdout boards, out of git on purpose)"
                    if pinned.get("not_in_the_clone_on_purpose") else "")
                 + f" - {len(pinned.get('rows_not_as_pinned') or [])} of {pinned.get('rows')} rows touched")
    tried = "; ".join(f"{row['from'].split(' (')[0]}: exit {row['exit']} in {row['seconds']} s" for row in env.get("tried") or [])
    root = report.get("root") or {}
    rooted = ("" if not root else "; pcbx's root: " + (
        "NOT THE CLONE - " + str(root.get("problem")) if root.get("problem")
        else "the clone itself" + (f" (as cloned it was {root.get('as_cloned')}: {root.get('laid')} was laid in)" if root.get("laid") else "")))
    lines.append(f"2. THE ENVIRONMENT (Python {env.get('python')}): installed from {env.get('installed_from') or 'NOTHING - ' + str(env.get('problem'))}"
                 f" [{tried}]" + rooted)
    ran = report.get("commands") or []
    for number, row in enumerate(ran, start=3):
        lines.append(f"{number}. `{row.get('as_typed') or 'pcbx ' + row['command']}`: "
                     + (row["problem"] if row.get("problem") else f"exit {row.get('exit')} in {row.get('seconds')} s, {row.get('says')}"
                        + (f", errors {[entry['code'] for entry in row.get('errors') or []]}" if row.get("errors") else "")))
    for number in range(3 + len(ran), 6):                     # no environment, or the clone not its own root: said, line for line
        lines.append(f"{number}. A COMMAND OF THE README: NOT RUN")
    if tests.get("not_run"):
        lines += [f"6. `run_tests.py --quick`: NOT RUN - {tests['not_run']}: {', '.join(tests.get('files') or [])}",
                  "7. NOT GREEN IN THE CLONE: NOT RUN"]
    elif tests:
        lines.append(f"6. `run_tests.py --quick`: {tests.get('modules_run')} modules run, {tests.get('modules_green')} green"
                     + (f" - STOPPED at {tests.get('limit_minutes')} minutes" if tests.get("stopped_at_the_limit") else "")
                     + f"; tests {tests.get('tests_ok')} ok, {tests.get('tests_failed')} failed, {tests.get('tests_errors')} errors, "
                       f"{tests.get('tests_skipped')} skipped ({tests.get('seconds')} s)")
        missed = tests.get("paths_the_tests_missed") or {}
        local = tests.get("needs_local_data") or {}
        if local.get("by_path"):
            lines.append(f"7. NOT GREEN IN THE CLONE: {len(tests.get('not_green') or [])} modules - FOR DATA THAT IS NOT IN GIT: "
                         + "; ".join(f"{path} ({len(modules)} modules)" for path, modules in list(local["by_path"].items())[:8])
                         + f"; for something else: {len(local.get('other') or [])}"
                         + (f" ({', '.join(str(name).split('/')[-1] for name in local['other'][:6])})" if local.get("other") else ""))
        else:
            lines.append(f"7. NOT GREEN IN THE CLONE: {len(tests.get('not_green') or [])} modules; THE PATHS THEY MISSED: "
                         + ("; ".join(f"{path} ({entry['modules']} modules)" for path, entry in list(missed.items())[:8]) or "none named"))
    else:
        lines += ["6. `run_tests.py --quick`: NOT RUN", "7. NOT GREEN IN THE CLONE: NOT RUN"]
    lacks = [row for row in report.get("not_tracked") or [] if row.get("named_by_tracked_code")]
    lines.append("8. NOT TRACKED AND NAMED BY TRACKED CODE: " + ("; ".join(f"{row['name']} ({row['named_by_tracked_code']} files)" for row in lacks)
                                                                 or "nothing"))
    lines.append("9. WHAT NEEDS THE NETWORK: `pip install -r requirements.txt` (vendor/wheels is not tracked); nothing else was asked of it")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="pcbx from a fresh clone: clone, environment, three commands, the quick tests")
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--into", default=None, help="the clone's folder (default: <root>/tmp/fc_<commit>)")
    parser.add_argument("--report", default=None, help="the report's folder (default: <root>/results/fresh_clone/<commit>)")
    parser.add_argument("--wheels", default=None, help="wheels to fall back on where the network gives nothing "
                                                      "(default: <root>/vendor/wheels)")
    parser.add_argument("--no-network", action="store_true", help="do not ask the network (then only wheels install)")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--tests-minutes", type=float, default=150.0)
    parser.add_argument("--keep", action="store_true", help="leave the clone where it is")
    parser.add_argument("--root", default=None, help="the repository to clone (default: the one this file lies in)")
    args = parser.parse_args(argv)
    global ROOT
    if args.root:
        ROOT = Path(args.root).resolve()
    if not args.wheels:
        args.wheels = str(ROOT / "vendor" / "wheels")
    started = time.time()
    resolved = git("rev-parse", "--short=10", args.commit)["stdout"].strip()
    if not resolved:
        print(f"no such commit: {args.commit}", file=sys.stderr)
        return 2
    into = Path(args.into).resolve() if args.into else ROOT / "tmp" / f"fc_{resolved[:7]}"
    target = Path(args.report).resolve() if args.report else ROOT / "results" / "fresh_clone" / resolved
    target.mkdir(parents=True, exist_ok=True)
    report = {"what": "pcbx from a fresh clone (tools/fresh_clone.py, task C-753)", "made": datetime.now().astimezone().isoformat(timespec="seconds"),
              "asked": {"commit": args.commit, "network": not args.no_network, "tests": not args.skip_tests}, "minutes": 0.0}

    def write():
        report["minutes"] = round((time.time() - started) / 60.0, 1)
        (target / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        (target / "report.txt").write_text("\n".join(ten_lines(report)) + "\n", encoding="utf-8", newline="\n")

    report["clone"] = clone(git("rev-parse", args.commit)["stdout"].strip(), into)
    if not report["clone"].get("problem"):
        report["clone"]["pinned_inputs"] = pinned_inputs(into)
    write()
    print(f"the clone: {report['clone'].get('problem') or report['clone']['against_the_working_folder']}", flush=True)
    if not report["clone"].get("problem"):
        report["not_tracked"] = not_tracked()
        report["environment"] = environment(into, Path(args.wheels), not args.no_network)
        write()
        print(f"the environment: {report['environment'].get('installed_from') or report['environment'].get('problem')}", flush=True)
        python = Path(report["environment"].get("python_exe") or "")
        if not report["environment"].get("problem"):
            report["root"] = own_root(into, python)
            write()
            print(f"the clone's root: {report['root'].get('problem') or report['root']}", flush=True)
        if not report["environment"].get("problem") and not report["root"].get("problem"):
            report["commands"] = commands(into, python)
            write()
            for row in report["commands"]:
                print(f"{row['command']}: exit {row.get('exit')} in {row.get('seconds')} s - {row.get('says') or row.get('problem')}", flush=True)
            if not args.skip_tests:
                hazard = box_hazard(into)
                if hazard:
                    report["tests"] = {"not_run": "a test file of this commit runs the plugin's real button with no stand-in for its "
                                                  "message box: in a clone the box would stand on the screen", "files": hazard}
                else:
                    report["tests"] = quick_tests(into, python, target, args.tests_minutes)
                    report["tests"]["needs_local_data"] = needs_local_data(
                        report["tests"]["not_green"], [row["name"] for row in report.get("not_tracked") or []])
                write()
    if not args.keep:
        try:
            remove_tree(into)
        except OSError as error:                                       # a file a child still holds: said, not fatal
            report["clone"]["not_removed"] = f"{type(error).__name__}: {error}"[:300]
        report["clone"]["removed"] = not into.exists()
    write()
    print("\n".join(ten_lines(report)))
    print(f"written: {target / 'report.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
