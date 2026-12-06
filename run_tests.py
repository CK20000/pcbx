"""
One command for every test of all roles:   python run_tests.py   [-k name] [-v] [--quick]
                                                                  [--only NAME ...] [--list]
                                                                  [--results FILE] [--resume FILE] [--module-limit-s N]

Looks for test_*.py in
    tests/                 coordinator: reader / writer, board model, scoring, knowledge, swarm protocol
    pcbx/tests/            BUILDER-A / -B / -C: engine (one test file per owner)
    pcbx/checker/tests/    CHECKER-V: checks and gate (test_batch_*: CHECKER-B)
    bench/tests/           CHECKER-B: benchmark runner
Standard library unittest; run it with the ES environment:  .venv\\Scripts\\python.exe run_tests.py

EVERY TEST MODULE RUNS IN A PROCESS OF ITS OWN, hidden, one at a time (C-710, 2026-12-05): as ONE process the command
kept every board a module had loaded - on 2026-12-02 it was ended at 1413 MB after 242 of the checker folder's 439 tests.
The numbers of the modules are summed - run, OK, failed, errors, skipped - per folder and in total, and EVERY SKIP IS
NAMED with its reason. Exit code 0 only when every module's process ended 0 and no module is missing from the sum: a
module that crashes, cannot be imported, is ended at its limit, or runs no test at all counts as failed and is named.

--quick              skips tests marked slow (they read the environment variable PCBX_QUICK=1)
-v                   every test's name as unittest prints it; without -v a module's own output is shown only when the
                     module is not green (the last 6000 characters: the traceback of what failed)
-k NAME              only the tests whose name holds NAME (a module that then runs no test is not counted as failed)
--only NAME          only the modules whose path holds NAME (may be given more than once)
--list               names the modules and starts nothing
--results FILE       one JSON line a module as it ends (module, exit, run, ok, failed, errors, skipped, skips, seconds,
                     peak_mb, why) - appended to FILE
--resume FILE        go on behind the modules FILE already holds a line for, and sum their numbers in; the new lines are
                     appended to the same FILE - so the whole can be run in pieces between the loop's rows
--module-limit-s N   a module that runs longer than N seconds is ended and counts as failed (default: no limit)
`-h` / `--help` prints this text and starts nothing; an argument the script does not know starts nothing (exit 2).
It is a heavy job: start it only through tools/job.py (swarm/INTERFACES.md 0), never to read its help.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEST_DIRS = ("tests", "pcbx/tests", "pcbx/checker/tests", "bench/tests")

FLAGS = ("--quick", "-v", "-h", "--help", "--list")
VALUED = ("-k", "--only", "--results", "--resume", "--module-limit-s", "--child", "--child-result")


# --------------------------------------------------------------------------- the arguments
def parse(argv):
    """(options, problems): the words this script knows; a word it does not know is a problem and starts nothing
    (2026-12-02 18:43: `run_tests.py -h` started the whole suite)."""
    options = {"quick": False, "verbose": False, "help": False, "list": False, "k": None, "only": [], "results": None,
               "resume": None, "module_limit_s": 0.0, "child": None, "child_result": None}
    problems = []
    index = 0
    while index < len(argv):
        word = argv[index]
        if word in VALUED:
            if index + 1 >= len(argv):
                problems.append(f"{word} without its value")
                break
            value = argv[index + 1]
            index += 2
            if word == "-k":
                options["k"] = value
            elif word == "--only":
                options["only"].append(value)
            elif word == "--module-limit-s":
                try:
                    options["module_limit_s"] = float(value)
                except ValueError:
                    problems.append(f"--module-limit-s {value!r} is no number")
            else:
                options[word.lstrip("-").replace("-", "_")] = value
            continue
        if word in FLAGS:
            options[{"--quick": "quick", "-v": "verbose", "-h": "help", "--help": "help", "--list": "list"}[word]] = True
        else:
            problems.append(word)
        index += 1
    return options, problems


# --------------------------------------------------------------------------- the modules
def packaged(folder: str) -> bool:
    """A test folder with an __init__.py all the way down is a package below ROOT; one without is searched on its own."""
    parts = Path(folder).parts
    return all((ROOT.joinpath(*parts[:depth + 1]) / "__init__.py").is_file() for depth in range(len(parts)))


def modules(only=()) -> list:
    """[(folder, path relative to ROOT with forward slashes)] of every test module, folder by folder, by name."""
    found = []
    for folder in TEST_DIRS:
        path = ROOT / folder
        if not path.is_dir():
            continue
        for module in sorted(path.rglob("test_*.py")):
            relative = module.relative_to(ROOT).as_posix()
            if "__pycache__" in module.parts:
                continue
            if only and not any(name in relative for name in only):
                continue
            found.append((folder, relative))
    return found


# --------------------------------------------------------------------------- one module, in its own process
OUTPUT_TAIL = 6000                  # of a module that is not green: so much of what its process printed is shown


class Counted(unittest.TextTestResult):
    """The tests that PASSED, counted. unittest keeps no such number, and `run - failed - errors - skipped` is wrong where
    a class is skipped or breaks in setUpClass (`skipped` / `errors` grow, the tests run do not) and where one test fails
    in several subtests (CHECKER-V2's reading of 2026-12-06, C-710)."""

    def __init__(self, *arguments, **keywords):
        super().__init__(*arguments, **keywords)
        self.passed = 0

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed += 1


def run_child(options) -> int:
    """The process of ONE module: load it as the one-process command did, run it, write its numbers as JSON."""
    relative = options["child"]
    module = ROOT / relative
    folder = next((name for name in TEST_DIRS if relative.startswith(name + "/")), str(Path(relative).parent.as_posix()))
    if options["quick"]:
        os.environ["PCBX_QUICK"] = "1"
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)
    loader = unittest.TestLoader()
    if options["k"]:
        loader.testNamePatterns = [f"*{options['k']}*"]
    top = str(ROOT) if packaged(folder) else str(ROOT / folder)
    suite = loader.discover(str(module.parent), pattern=module.name, top_level_dir=top)
    result = unittest.TextTestRunner(verbosity=2 if options["verbose"] else 1, resultclass=Counted).run(suite)
    numbers = {
        "run": result.testsRun,
        "failed": len(result.failures) + len(getattr(result, "unexpectedSuccesses", [])),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "skips": [[test.id(), str(reason)] for test, reason in result.skipped],
        "not_ok": [test.id() for test, _trace in list(result.failures) + list(result.errors)][:50],
    }
    numbers["ok"] = result.passed + len(getattr(result, "expectedFailures", []))    # counted, not computed
    numbers["peak_mb"] = own_peak_mb()
    if options["child_result"]:
        Path(options["child_result"]).write_text(json.dumps(numbers), encoding="utf-8")
    return 0 if result.wasSuccessful() else 1


def own_peak_mb() -> float | None:
    """The peak working set of THIS process (a module's own interpreter says it of itself: the handle its parent holds
    may be a launcher's - a virtual environment's python.exe starts the real one); None where it cannot be had."""
    try:
        if os.name != "nt":
            import resource
            return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        get = ctypes.windll.psapi.GetProcessMemoryInfo
        get.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        get.restype = wintypes.BOOL
        if get(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return round(counters.PeakWorkingSetSize / 2 ** 20, 1)
    except Exception:                                     # a number that cannot be had is left out, never guessed
        return None
    return None


def run_module(relative: str, options) -> dict:
    """Start one module in a hidden process of its own and say how it ended."""
    handle, result_file = tempfile.mkstemp(prefix="run_tests_", suffix=".json")
    os.close(handle)
    command = [sys.executable, str(Path(__file__).resolve()), "--child", relative, "--child-result", result_file]
    if options["quick"]:
        command.append("--quick")
    if options["verbose"]:
        command.append("-v")
    if options["k"]:
        command += ["-k", options["k"]]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    started = time.time()
    # A hidden process has no console anybody sees: what the module prints - the names under -v, the traceback of a
    # test that fails - is kept in a file and printed by `main` under -v and for a module that is not green
    # (CHECKER-V2's measurement of 2026-12-06: with -v not one line of a module reached the caller).
    out_handle, out_file = tempfile.mkstemp(prefix="run_tests_", suffix=".out")
    why = ""
    with os.fdopen(out_handle, "wb") as sink:
        process = subprocess.Popen(command, cwd=str(ROOT), creationflags=flags, stdin=subprocess.DEVNULL,
                                   stdout=sink, stderr=subprocess.STDOUT)
        try:
            code = process.wait(timeout=options["module_limit_s"] or None)
        except subprocess.TimeoutExpired:
            process.kill()
            code = process.wait()
            why = f"ended at its limit of {options['module_limit_s']:.0f} s"
    try:
        printed = Path(out_file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        printed = ""
    finally:
        try:
            os.remove(out_file)
        except OSError:
            pass
    row = {"module": relative, "exit": code, "seconds": round(time.time() - started, 1), "peak_mb": None,
           "ended": datetime.now().astimezone().isoformat(timespec="seconds")}
    try:
        numbers = json.loads(Path(result_file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        numbers = None
    finally:
        try:
            os.remove(result_file)
        except OSError:
            pass
    if numbers is None:
        # no numbers: the process went down, was ended, or the module could not be imported before a test ran
        row.update(run=0, ok=0, failed=0, errors=0, skipped=0, skips=[], not_ok=[],
                   why=why or f"the module's process ended with exit code {code} and left no numbers (a crash)")
    else:
        row.update(numbers, why=why)
        if not why and code not in (0, 1):
            row["why"] = f"exit code {code}"
        if not why and code == 0 and numbers["run"] == 0 and not options["k"]:
            row["why"] = "ran no test at all"
    row["green"] = bool(code == 0 and numbers is not None and not row["why"])
    row["_printed"] = printed                                   # for `main` alone: never written into a results file
    return row


# --------------------------------------------------------------------------- the whole
def earlier_rows(path) -> dict:
    """{module: its last line} of a results file (--resume); a line that cannot be read is no line."""
    rows = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("module"):
            rows[str(row["module"])] = row
    return rows


def summary(rows: list, wanted: list, seconds: float) -> tuple:
    """(lines, all green?) - per folder and in total, every skip, every module that is not green or is missing."""
    lines = []
    by_module = {row["module"]: row for row in rows}
    total = {"modules": 0, "run": 0, "ok": 0, "failed": 0, "errors": 0, "skipped": 0}
    for folder in TEST_DIRS:
        mine = [by_module[module] for where, module in wanted if where == folder and module in by_module]
        if not any(where == folder for where, _module in wanted):
            continue
        numbers = {key: sum(int(row.get(key) or 0) for row in mine) for key in ("run", "ok", "failed", "errors", "skipped")}
        lines.append(f"{folder:22s} {len(mine):3d} modules   run {numbers['run']:5d}   OK {numbers['ok']:5d}   "
                     f"failed {numbers['failed']:3d}   errors {numbers['errors']:3d}   skipped {numbers['skipped']:3d}")
        total["modules"] += len(mine)
        for key in numbers:
            total[key] += numbers[key]
    lines.append(f"{'TOTAL':22s} {total['modules']:3d} modules   run {total['run']:5d}   OK {total['ok']:5d}   "
                 f"failed {total['failed']:3d}   errors {total['errors']:3d}   skipped {total['skipped']:3d}   |   "
                 f"{seconds:.0f} s")
    skips = [(row["module"], test, reason) for row in rows for test, reason in row.get("skips") or []]
    if skips:
        lines.append(f"SKIPPED ({len(skips)}):")
        lines += [f"  {module}: {test} - {reason}" for module, test, reason in skips]
    missing = [module for _folder, module in wanted if module not in by_module]
    not_green = [row for row in rows if not row.get("green")]
    if not_green:
        lines.append(f"NOT GREEN ({len(not_green)}):")
        for row in not_green:
            said = row.get("why") or f"failed {row.get('failed', 0)}, errors {row.get('errors', 0)}"
            names = ", ".join((row.get("not_ok") or [])[:5])
            lines.append(f"  {row['module']}: {said}" + (f" - {names}" if names else ""))
    if missing:
        lines.append(f"NOT RUN ({len(missing)}): " + ", ".join(missing))
    peaks = [(row["peak_mb"], row["module"]) for row in rows if isinstance(row.get("peak_mb"), (int, float))]
    if peaks:
        top = max(peaks)
        lines.append(f"largest module by memory: {top[1]} {top[0]:.0f} MB (each module had a process of its own)")
    green = not not_green and not missing and bool(wanted)
    lines.append("ALL GREEN" if green else "NOT ALL GREEN")
    return lines, green


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    options, problems = parse(argv)
    if options["help"]:                                   # asked for the help: print it and start NOTHING
        print(__doc__.strip())
        return 0
    if problems:
        print(f"run_tests.py: unknown argument(s) {problems} - nothing was started.\n\n" + __doc__.strip())
        return 2
    if options["child"]:
        return run_child(options)
    wanted = modules(options["only"])
    if options["list"]:
        for folder, module in wanted:
            print(module)
        print(f"{len(wanted)} test modules - nothing was started")
        return 0
    results_file = options["resume"] or options["results"]
    known = earlier_rows(options["resume"]) if options["resume"] else {}
    rows = [known[module] for _folder, module in wanted if module in known]
    if known:
        print(f"--resume: {len(rows)} of {len(wanted)} modules stand in {options['resume']} and are not run again",
              flush=True)
    started = time.time()
    for position, (_folder, module) in enumerate(wanted, 1):
        if module in known:
            continue
        print(f"[{position}/{len(wanted)}] {module}", flush=True)
        row = run_module(module, options)
        printed = row.pop("_printed", "")
        rows.append(row)
        print(f"    exit {row['exit']}   run {row['run']}   OK {row['ok']}   failed {row['failed']}   errors "
              f"{row['errors']}   skipped {row['skipped']}   {row['seconds']:.0f} s"
              + (f"   peak {row['peak_mb']:.0f} MB" if isinstance(row.get("peak_mb"), (int, float)) else "")
              + (f"   - {row['why']}" if row.get("why") else ""), flush=True)
        if printed.strip() and (options["verbose"] or not row["green"]):
            shown = printed if options["verbose"] else printed[-OUTPUT_TAIL:]
            print("    what the module's process printed" + ("" if options["verbose"] or len(printed) <= OUTPUT_TAIL
                                                          else f" (its last {OUTPUT_TAIL} characters)") + ":", flush=True)
            print("\n".join("      " + line for line in shown.rstrip("\n").split("\n")), flush=True)
        if results_file:
            with open(results_file, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(row) + "\n")
    lines, green = summary(rows, wanted, time.time() - started)
    print("\n".join(lines), flush=True)
    return 0 if green else 1


if __name__ == "__main__":
    sys.exit(main())
