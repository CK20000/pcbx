"""C-705 - the measurements of bench/verify/c705_low_ram.py (CHECKER-B's own; see that file's head).

Every tool that is started here is THE COPY'S FILE inside my own root tmp/checker-b/verify_c705/root (tools/job.py,
tools/swarm.py, tools/progress_dashboard.py - hash for hash the coordinator's copy); that root has its own `swarm/`
and `tmp/`, so no job of a scenario is written into the project's swarm/JOBS.json. The PC's free memory is made up in
root/pc_memory.json (PCBX_TEST_MEMORY_FILE, the tool's own door for tests); the grace of the rule is shortened by the
rule's own environment variables (PCBX_LOW_RAM_S, PCBX_LOW_RAM_WARN_S) - the numbers 20 s / 60 s themselves are read
from the code by the `static` part. The jobs of a scenario only sleep.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
COPY = ROOT / "tmp" / "coordinator" / "low_ram" / "copy"
WORK = ROOT / "tmp" / "checker-b" / "verify_c705"
MINE = WORK / "root"
TOOLS = ("tools/job.py", "tools/swarm.py", "tools/progress_dashboard.py")
FILES = TOOLS + ("tests/test_job_tool.py", "tests/test_dashboard_live.py")
PY = sys.executable
JOB = MINE / "tools" / "job.py"
SWARM_TOOL = MINE / "tools" / "swarm.py"
SWARM_DIR = MINE / "swarm"
SWITCH = SWARM_DIR / "LOW_RAM_END.txt"
RUNNING = SWARM_DIR / "RUNNING.json"
LOW_LOG = SWARM_DIR / "LOW_RAM.log"
MEMORY = MINE / "pc_memory.json"
GRACE, WARN = 3.0, 6.0                       # the rule's grace and the warning, shortened for the scenarios (20 s / 60 s)
LOOK = 5.0                                   # a running job looks every 5 s (tools/job.py)
SLACK = 25.0                                 # what a loaded PC may add to an end (a process at below-normal priority)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def stamp() -> str:
    return time.strftime("%H:%M:%S")


# ------------------------------------------------------------------------------------------------ my own root
def prepare() -> dict:
    """My own root with the copy's three tools, hash for hash; a scratch swarm folder; nothing of the project's."""
    said = {name: sha(COPY / name) for name in FILES}
    for name in TOOLS:
        target = MINE / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if sha(target) != said[name]:
            shutil.copyfile(COPY / name, target)
    (SWARM_DIR / "locks").mkdir(parents=True, exist_ok=True)
    (MINE / "tmp").mkdir(parents=True, exist_ok=True)
    mine = {name: sha(MINE / name) for name in TOOLS}
    return {"root": MINE.relative_to(ROOT).as_posix(), "copy": {name: said[name][:12] for name in FILES},
            "mine": {name: mine[name][:12] for name in TOOLS}, "the_same": all(mine[name] == said[name] for name in TOOLS)}


def env(**more) -> Dict[str, str]:
    values = {key: value for key, value in os.environ.items() if not key.startswith("PCBX_")}
    values.update(PCBX_TEST_MEMORY_FILE=str(MEMORY), PCBX_LOW_RAM_S=f"{GRACE:g}", PCBX_LOW_RAM_WARN_S=f"{WARN:g}")
    values.update({key: str(value) for key, value in more.items()})
    return values


def pc(ram: float, commit: float = 20000) -> None:
    temporary = MEMORY.with_name("pc_memory.tmp")
    temporary.write_text(json.dumps({"commit_free": commit, "ram_free": ram}), encoding="utf-8")
    os.replace(temporary, MEMORY)


def tool(*arguments, **more):
    done = subprocess.run([PY, str(SWARM_TOOL), *arguments], capture_output=True, text=True, env=env(**more), timeout=120)
    return done.returncode, (done.stdout + done.stderr).strip()


def clean_swarm() -> None:
    """The scratch swarm folder as a new scenario wants it: no switch, no judged run, an empty log, RAM plenty."""
    for path in (SWITCH, RUNNING, LOW_LOG):
        for _attempt in range(20):
            try:
                path.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.2)
    pc(8000)


class Scenario:
    """The jobs of one scenario (each in the chat folder root/tmp/<name>_<time>) and the checks it makes."""

    def __init__(self, name: str):
        self.name = name
        self.folder = MINE / "tmp" / f"{name}_{time.strftime('%H%M%S')}"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.checks: List[dict] = []
        self.facts: dict = {}
        self.jobs: Dict[str, subprocess.Popen] = {}
        clean_swarm()

    def check(self, what: str, ok: bool, got=None) -> bool:
        self.checks.append({"check": what, "ok": bool(ok), "got": got})
        print(f"  {'ok  ' if ok else 'FAIL'} {what}" + ("" if got is None else f" [{str(got)[:230]}]"), flush=True)
        return bool(ok)

    def start(self, job: str, seconds: float, role: str = "BUILDER-B", exit_code: int = 0, max_mb: int = 300,
              limit_s: Optional[float] = None, code: Optional[str] = None, **more) -> subprocess.Popen:
        """A chat's job through the copy's tools/job.py that only sleeps (or runs `code`); returns when it runs."""
        command = [PY, str(JOB), "run", "--folder", str(self.folder), "--name", job, "--role", role, "--max-mb", str(max_mb)]
        if limit_s:
            command += ["--limit-s", str(limit_s)]
        command += ["--", PY, "-c", code or f"import sys, time\ntime.sleep({seconds})\nsys.exit({exit_code})\n"]
        out = open(self.folder / f"{job}.out", "w", encoding="utf-8")
        running = subprocess.Popen(command, env=env(**more), stdout=out, stderr=subprocess.STDOUT, cwd=str(MINE))
        self.jobs[job] = running
        end = time.time() + 120
        while time.time() < end and running.poll() is None and "pid" not in (self.status(job) or {}):
            time.sleep(0.2)
        return running

    def status(self, job: str) -> Optional[dict]:
        try:
            return json.loads((self.folder / "jobs" / f"{job}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def end_line(self, job: str) -> dict:
        status = self.status(job) or {}
        try:
            last = (MINE / str(status.get("job_dir")) / "log.txt").read_text(encoding="utf-8").splitlines()[-1]
            return json.loads(last[4:]) if last.startswith("END ") else {}
        except (OSError, ValueError, IndexError):
            return {}

    def wait(self, job: str, seconds: float) -> Optional[int]:
        try:
            return self.jobs[job].wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            return None

    def low_lines(self) -> List[str]:
        try:
            return [line for line in LOW_LOG.read_text(encoding="utf-8").splitlines() if "\tLOW RAM\t" in line]
        except OSError:
            return []

    def close(self) -> dict:
        for job, running in self.jobs.items():
            if running.poll() is None:                       # a job a scenario left running ends by the tool's own stop file
                subprocess.run([PY, str(JOB), "stop", "--folder", str(self.folder), "--name", job], capture_output=True, env=env(), timeout=60)
        for job, running in self.jobs.items():
            try:
                running.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.facts.setdefault("still_running_after_stop", []).append(job)
        clean_swarm()
        return {"scenario": self.name, "ok": all(entry["ok"] for entry in self.checks), "checks": self.checks, "facts": self.facts}


# ------------------------------------------------------------------------------------------------ the scenarios
def off_by_default() -> dict:
    """Accept (2), and of (6) the one line per episode and the RAM a job holds in its sign of life."""
    s = Scenario("off")
    s.check("no switch file stands in the scratch swarm folder", not SWITCH.exists())
    code, line = tool("low-ram-end")
    s.check("the tool says OFF for no file", line.startswith("low-RAM self-end: OFF (no file swarm/LOW_RAM_END.txt"), line)
    job = s.start("mine", 44, exit_code=7)
    started = time.time()
    pc(300)
    time.sleep(GRACE * 3 + LOOK + 4)                       # 18 s: the grace three times over and a look more
    s.check(f"RAM free 300 MB for {time.time() - started:.0f} s (grace {GRACE:g} s): the job is NOT ended", job.poll() is None)
    lines = s.low_lines()
    s.check("ONE line in swarm/LOW_RAM.log for the episode", len(lines) == 1, lines)
    job_id = (s.status("mine") or {}).get("job_id")
    if lines:
        s.check("the line says that nothing is ended, names the job, its owner and the RAM it holds",
                all(text in lines[0] for text in ("self-end OFF: nothing is ended", str(job_id), "(BUILDER-B) holds ", "RAM free 300 MB")), lines[0])
    pc(8000)                                                # the episode ends ...
    time.sleep(LOOK + 3)
    pc(300)                                                 # ... and a second one begins
    time.sleep(WARN + LOOK + 5)
    lines = s.low_lines()
    s.check("a second episode gives a second line, no more", len(lines) == 2, lines)
    entry = (json.loads((SWARM_DIR / "JOBS.json").read_text(encoding="utf-8")).get("jobs") or {}).get(job_id) or {}
    s.facts["jobs_json_entry"] = {key: entry.get(key) for key in ("low_ram", "held_mb", "peak_mb", "max_mb", "owner")}
    s.check("swarm/JOBS.json: the job is marked `low_ram: switch` and carries held_mb and peak_mb (numbers)",
            entry.get("low_ram") == "switch" and isinstance(entry.get("held_mb"), (int, float)) and isinstance(entry.get("peak_mb"), (int, float)),
            s.facts["jobs_json_entry"])
    code = s.wait("mine", 60)
    status = s.status("mine") or {}
    s.check("the job ends by itself with ITS OWN exit code (7), also in its status and its END line",
            code == 7 and status.get("exit_code") == 7 and status.get("why") == "ended by itself" and s.end_line("mine").get("exit") == 7,
            {"exit": code, "why": status.get("why"), "END": s.end_line("mine").get("exit")})
    return s.close()


def the_rule_with_the_switch_on() -> dict:
    """Accept (1): on, the rule ends a chat's job as it did - exit 122, its sentence, after the grace."""
    s = Scenario("on")
    code, line = tool("low-ram-end", "on")
    s.check("`low-ram-end on` writes the file as `on` + a line end and says ON", code == 0 and SWITCH.read_bytes() == b"on\n"
            and line.startswith("low-RAM self-end: ON (swarm/LOW_RAM_END.txt says `on`"), line)
    job = s.start("mine", 120)
    pc(300)
    low = time.time()
    code = s.wait("mine", GRACE + LOOK + SLACK)
    took = time.time() - low
    status = s.status("mine") or {}
    s.facts.update(seconds_from_low_ram_to_the_end=round(took, 1), why=status.get("why"))
    s.check("the job ends ITSELF with exit 122", code == 122 and status.get("exit_code") == 122 and s.end_line("mine").get("exit") == 122,
            {"exit": code, "END": s.end_line("mine").get("exit")})
    s.check(f"not before the grace ({GRACE:g} s) and within the grace + a look + what a loaded PC adds", GRACE <= took <= GRACE + LOOK + SLACK, round(took, 1))
    s.check("its sentence is the rule's: RAM free, the bound 0.5 GB, 'this job ends itself, the youngest first'",
            all(text in str(status.get("why")) for text in ("RAM free 0.29 GB", "below 0.5 GB", "this job ends itself, the youngest first")), status.get("why"))
    s.check("no LOW RAM line is written when the switch is on", s.low_lines() == [], s.low_lines())
    return s.close()


def the_younger_job_goes_first() -> dict:
    """Accept (1), my own try: 15 s more for every younger job, the youngest first. The younger job is given a grace
    it cannot reach (its own PCBX_LOW_RAM_S), so the older one's wait is the rule's: its grace + 15 s for the one
    younger job - against the same job alone in the scenario before. Then three jobs of three ages: the order."""
    s = Scenario("young")
    tool("low-ram-end", "on")
    old = s.start("old", 150)
    time.sleep(1.5)
    young = s.start("young", 150, PCBX_LOW_RAM_S="600")
    pc(300)
    low = time.time()
    code = s.wait("old", GRACE + 15 + LOOK + SLACK)
    took = time.time() - low
    s.facts["older_job_seconds_with_one_younger_job_running"] = round(took, 1)
    s.check("the older job ends itself (122) while a younger one runs", code == 122, code)
    s.check(f"... but only after its grace + 15 s for the younger job ({GRACE + 15:g} s), not after the grace alone",
            GRACE + 15 <= took <= GRACE + 15 + LOOK + SLACK, round(took, 1))
    s.check("the younger job (grace 600 s of its own) still runs", young.poll() is None)
    first = s.close()

    s = Scenario("order")
    tool("low-ram-end", "on")
    for name in ("first", "second", "third"):
        s.start(name, 150)
        time.sleep(1.5)
    pc(300)
    low = time.time()
    ends = {}
    deadline = time.time() + GRACE + 3 * LOOK + 30 + SLACK
    while time.time() < deadline and len(ends) < 3:
        for name, running in s.jobs.items():
            if name not in ends and running.poll() is not None:
                ends[name] = (round(time.time() - low, 1), running.returncode)
        time.sleep(0.1)
    s.facts["ends_seconds_after_low_ram"] = ends
    order = [name for name, _when in sorted(ends.items(), key=lambda item: item[1][0])]
    s.check("three jobs of three ages all end themselves with 122", len(ends) == 3 and all(code == 122 for _when, code in ends.values()), ends)
    s.check("the YOUNGEST first, the oldest last", order == ["third", "second", "first"], order)
    second = s.close()
    return {"scenario": "younger_first", "ok": first["ok"] and second["ok"], "checks": first["checks"] + second["checks"],
            "facts": {**first["facts"], **second["facts"]}}


def powershell_writes(text: str, how: str) -> bytes:
    """The switch as a hand writes it in a real PowerShell or cmd.exe; returns the bytes that stand in the file
    afterwards. The file is taken away first: what is returned was written by THIS call or is empty."""
    target = str(SWITCH)
    for _attempt in range(20):
        try:
            SWITCH.unlink(missing_ok=True)
            break
        except PermissionError:
            time.sleep(0.2)
    if how == "powershell >":
        command = ["powershell", "-NoProfile", "-Command", f"'{text}' > '{target}'"]
    elif how == "powershell Set-Content":
        command = ["powershell", "-NoProfile", "-Command", f"Set-Content -Path '{target}' -Value '{text}'"]
    elif how == "powershell Out-File utf8":
        command = ["powershell", "-NoProfile", "-Command", f"'{text}' | Out-File -Encoding utf8 '{target}'"]
    elif how == "cmd echo":
        command = f'cmd.exe /c echo {text}> "{target}"'     # one string: cmd.exe reads its own line, quotes as typed
    else:
        command = f'cmd.exe /c echo {text} > "{target}"'
    subprocess.run(command, capture_output=True, timeout=120, env=env())
    return SWITCH.read_bytes() if SWITCH.exists() else b""


def a_flip_reaches_a_running_job() -> dict:
    """Accept (3): the switch is read at every check - off -> on ends a job that is running (the file written by a
    real PowerShell), on -> off lets it go on; and, my own try, on -> off -> on on ONE job: the grace starts anew."""
    s = Scenario("flip")
    job = s.start("mine", 200, PCBX_LOW_RAM_S="12")
    pc(300)
    time.sleep(12 + LOOK + 6)
    s.check("no file: the job runs on through low RAM (23 s, its grace is 12 s)", job.poll() is None)
    written = powershell_writes("on", "powershell >")
    flipped = time.time()
    s.facts["the_file_as_powershell_wrote_it"] = written.hex()
    s.check("a real PowerShell `'on' > file` wrote UTF-16 with its mark", written[:2] == b"\xff\xfe" and b"o\x00n\x00" in written, written.hex())
    code = s.wait("mine", 12 + LOOK + SLACK)
    took = time.time() - flipped
    s.facts["seconds_from_the_flip_to_the_end"] = round(took, 1)
    s.check("THAT running job ends itself (122) after the flip - no restart", code == 122, code)
    s.check("its grace began when it first saw the switch on (12 s after the flip at the earliest)", 12 <= took <= 12 + LOOK + SLACK, round(took, 1))
    first = s.close()

    s = Scenario("flip2")
    tool("low-ram-end", "on")
    job = s.start("mine", 200, PCBX_LOW_RAM_S="12")
    pc(300)
    low = time.time()
    time.sleep(5.5)                                         # inside the grace: one look has seen 'on' and low RAM
    code, line = tool("low-ram-end", "off")
    s.check("`low-ram-end off` while the job is in its grace says OFF", line.startswith("low-RAM self-end: OFF (swarm/LOW_RAM_END.txt says `off`"), line)
    time.sleep(12 + LOOK + 5)
    s.check(f"on -> off: the job runs on ({time.time() - low:.0f} s of low RAM, its grace was 12 s)", job.poll() is None)
    code, line = tool("low-ram-end", "on")
    again = time.time()
    code = s.wait("mine", 12 + LOOK + SLACK)
    took = time.time() - again
    s.facts["seconds_from_the_second_on_to_the_end"] = round(took, 1)
    s.check("off -> on again: the job ends itself (122)", code == 122, code)
    s.check("... a full grace after the second flip (the time before it does not count)", 12 <= took <= 12 + LOOK + SLACK, round(took, 1))
    second = s.close()
    return {"scenario": "flip", "ok": first["ok"] and second["ok"], "checks": first["checks"] + second["checks"],
            "facts": {**first["facts"], **second["facts"]}}


def the_word_run() -> dict:
    """Accept (6) `run`: on only while a judged run is going. Accept (1): never a job of the judged run itself."""
    s = Scenario("run")
    code, line = tool("low-ram-end", "run")
    s.check("`low-ram-end run` with no judged run going says OFF (none is going)",
            line.startswith("low-RAM self-end: OFF (swarm/LOW_RAM_END.txt says `run`") and "none is going" in line, line)
    job = s.start("mine", 200, role="CHECKER-V")
    pc(300)
    time.sleep(GRACE * 3 + LOOK + 3)
    s.check("`run`, no judged run: a chat's job runs on through low RAM", job.poll() is None)
    RUNNING.write_text(json.dumps({"label": "a judged run made up by c705_low_ram.py", "by": "CHECKER-B", "started": time.strftime("%Y-%m-%dT%H:%M:%S+05:30")}),
                       encoding="utf-8")
    going = time.time()
    code = s.wait("mine", GRACE + LOOK + SLACK)
    s.facts["seconds_from_the_judged_run_to_the_end"] = round(time.time() - going, 1)
    s.check("`run`, a judged run begins: the chat's job ends itself (122)", code == 122, code)
    code, line = tool("low-ram-end")
    s.check("the line says ON while the judged run is going", line.startswith("low-RAM self-end: ON (") and "one is going" in line, line)
    # the judged run's own job: with the switch plainly on it is never ended
    tool("low-ram-end", "on")
    pc(8000)
    own = s.start("row", GRACE * 3 + LOOK + 6, role="CHECKER-B", max_mb=0)
    status = s.status("row") or {}
    s.check("a job of the chat whose judged run is going is the run (gate class `run`)", (status.get("gate") or {}).get("cls") == "run", status.get("gate"))
    pc(300)
    code = s.wait("row", GRACE * 3 + LOOK + 6 + SLACK)
    s.check("switch ON, RAM low: the judged run's own job is NOT ended - it ends by itself, exit 0",
            code == 0 and (s.status("row") or {}).get("why") == "ended by itself", {"exit": code, "why": (s.status("row") or {}).get("why")})
    return s.close()


class Lock:
    """The switch file opened by THIS process with no sharing: every other read of it fails (a sharing violation)."""

    def __init__(self, path: Path):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel = kernel
        self.handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)      # GENERIC_READ, share nothing, OPEN_EXISTING
        self.ok = self.handle not in (None, wintypes.HANDLE(-1).value)

    def release(self) -> None:
        if self.ok:
            self.kernel.CloseHandle(self.handle)
            self.ok = False


def dashboard_line(more_code: str = "") -> str:
    """The dashboard's own line, from the copy's tools/progress_dashboard.py in a process of its own."""
    code = ("import sys\nsys.path.insert(0, r'%s')\nimport progress_dashboard as d\n%sprint(d.low_ram_end_line())\n"
            % (str(MINE / "tools"), more_code))
    done = subprocess.run([PY, "-c", code], capture_output=True, text=True, env=env(), timeout=120, cwd=str(MINE))
    return (done.stdout + done.stderr).strip().splitlines()[-1] if (done.stdout + done.stderr).strip() else ""


def a_file_that_cannot_be_read() -> dict:
    """Accept (7): a file that cannot be read counts as off and ends no job - while a job is IN ITS GRACE with the
    switch on, the file is locked by another process; then it is let go again."""
    s = Scenario("locked")
    tool("low-ram-end", "on")
    job = s.start("mine", 240, PCBX_LOW_RAM_S="12")
    pc(300)
    time.sleep(5.5)                                         # in its grace
    lock = Lock(SWITCH)
    locked = time.time()
    s.check("the switch file is locked by my process (no sharing)", lock.ok)
    try:
        open(SWITCH, "rb").close()
        readable = True
    except OSError as error:
        readable = False
        s.facts["what_a_read_gets"] = type(error).__name__
    s.check("another read of the file fails", not readable, s.facts.get("what_a_read_gets"))
    code, line = tool("low-ram-end")
    s.check("the tool says OFF and why: the file cannot be read", line.startswith("low-RAM self-end: OFF (") and "cannot be read" in line, line)
    s.check("`status` carries the same OFF line", any(text.startswith("low-RAM self-end: OFF (") and "cannot be read" in text for text in tool("status")[1].splitlines()))
    board = dashboard_line()
    s.check("the dashboard's line says OFF too", board.startswith("low-RAM self-end: OFF ("), board)
    time.sleep(12 + LOOK + 6)
    s.check(f"the file unreadable for {time.time() - locked:.0f} s (the grace was 12 s): the job is NOT ended", job.poll() is None)
    lock.release()
    freed = time.time()
    code = s.wait("mine", 12 + LOOK + SLACK)
    took = time.time() - freed
    s.facts["seconds_from_the_release_to_the_end"] = round(took, 1)
    s.check("the file readable again and still `on`: the job ends itself (122), a full grace later", code == 122 and took >= 12, {"exit": code, "s": round(took, 1)})
    return s.close()


ON_BYTES = [b"on", b"on\n", b"ON\r\n", b" On \r\n", b"\ton\t\n", "on\r\n".encode("utf-16"), "on".encode("utf-16-le"), "on".encode("utf-16-be"),
            b"\xef\xbb\xbfon\n", b'"on"\r\n', b"'on'\n", b"on\n\n", b"\r\n on \r\n\r\n"]
OFF_BYTES = [b"off", b"off\n", "off\r\n".encode("utf-16"), b"OFF", b"", b"\r\n", b"\xff\xfe", b"\xef\xbb\xbf", b"yes\n", b"1", b"true", b"onn\n", b"o n\n",
             b"ON!\n", b"on now\n", b"on - until the run ends\n", b"on off\n", b"on\noff\n", b"off\non\n", b"on # a note\n", b"on   # the owner, 23:10\n",
             b'"on" "on"\n', b"run on\n", b"\x00\x00", b"\x80\x81\xfe\xfa", "on now".encode("utf-16"), "on\r\noff\r\n".encode("utf-16")]


def state_of(line: str) -> str:
    return "ON" if line.startswith("low-RAM self-end: ON (") else ("OFF" if line.startswith("low-RAM self-end: OFF (") else "?")


LINES_HELPER = r"""
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
import importlib.util
import progress_dashboard as board
spec = importlib.util.spec_from_file_location("the_copys_swarm", os.path.join(sys.argv[1], "swarm.py"))
swarm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(swarm)
switch, contents = sys.argv[2], json.loads(sys.stdin.read())
out = []
for item in contents:
    data = bytes.fromhex(item["hex"])
    for attempt in range(50):
        try:
            with open(switch, "wb") as handle:
                handle.write(data)
            break
        except PermissionError:
            time.sleep(0.05)
    if item.get("sleep"):
        time.sleep(item["sleep"])
    out.append({"hex": item["hex"], "status": swarm.low_ram_end_line(), "dashboard": board.low_ram_end_line()})
print(json.dumps(out))
"""


def lines_of(contents: List[dict]) -> List[dict]:
    """`status`'s line (the copy's swarm.low_ram_end_line) and the dashboard's, in ONE process that lives on like the
    dashboard's window does, for each content written into the switch file in turn."""
    done = subprocess.run([PY, "-c", LINES_HELPER, str(MINE / "tools"), str(SWITCH)], input=json.dumps(contents), capture_output=True, text=True,
                          env=env(), timeout=600, cwd=str(MINE))
    try:
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return [{"error": (done.stdout + done.stderr)[-800:]}]


def the_two_lines_agree() -> dict:
    """Accept (5) as amended 23:01: the WHOLE content of the file is the word; `status` and the dashboard agree for
    every way the file can be written; anything else is OFF and said."""
    s = Scenario("lines")
    wanted = [(data, "ON") for data in ON_BYTES] + [(data, "OFF") for data in OFF_BYTES]
    got = lines_of([{"hex": data.hex()} for data, _state in wanted])
    s.facts["lines"] = []
    wrong, differ, unsaid = [], [], []
    for (data, state), entry in zip(wanted, got):
        if "error" in entry:
            s.check("the helper ran", False, entry["error"])
            return s.close()
        status, board = state_of(entry["status"]), state_of(entry["dashboard"])
        s.facts["lines"].append({"content": repr(data), "wanted": state, "status": status, "dashboard": board, "status_line": entry["status"][:150]})
        if status != state:
            wrong.append(repr(data))
        if board != status:
            differ.append(repr(data))
        if state == "OFF" and data.strip() not in (b"off", b"OFF") and data.decode("utf-16", errors="ignore").strip() != "off" \
                and "counted as off" not in entry["status"]:
            unsaid.append(repr(data))
    s.check(f"`status` says ON for each of the {len(ON_BYTES)} ways to write `on` and OFF for each of the {len(OFF_BYTES)} other contents", not wrong, wrong)
    s.check("the dashboard's line agrees with `status` on every one of them (one process that lives on, as its window does)", not differ, differ)
    s.check("a content that is none of the three words is SAID in the line ('counted as off')", not unsaid, unsaid)
    # written by a real hand's tools
    for how, text, state, wanted_bytes in (
            ("powershell >", "on", "ON", "on\r\n".encode("utf-16")),
            ("powershell Set-Content", "on", "ON", b"on\r\n"),
            ("powershell Out-File utf8", "on", "ON", b"\xef\xbb\xbfon\r\n"),
            # cmd.exe: `echo on` is cmd's OWN switch (command echo on) and prints nothing - the file it leaves is EMPTY.
            # So a hand that types `echo on > swarm\LOW_RAM_END.txt` in cmd.exe has NOT switched the rule on: OFF, and said.
            ("cmd echo", "on", "OFF", b""),
            ("cmd echo", "run", "OFF", b"run\r\n"),            # a word cmd does print: `run` (no judged run is going here)
            ("cmd echo with a blank", "run", "OFF", b"run \r\n"),
            ("powershell >", "off", "OFF", "off\r\n".encode("utf-16")),
            ("powershell >", "on now", "OFF", "on now\r\n".encode("utf-16"))):
        written = powershell_writes(text, how)
        code, line = tool("low-ram-end")
        board = dashboard_line()
        s.facts.setdefault("written_by_a_shell", []).append({"how": how, "text": text, "bytes": written.hex(), "the_bytes_that_shell_writes": written == wanted_bytes,
                                                             "status": state_of(line), "dashboard": state_of(board)})
        s.check(f"{how} `{text}`: the shell wrote the file ({written.hex()}), and `status` and the dashboard both say {state}",
                written == wanted_bytes and state_of(line) == state and state_of(board) == state,
                {"bytes": written.hex(), "wanted": wanted_bytes.hex(), "status": line[:80], "dashboard": board[:80]})
    # the word run: both follow swarm/RUNNING.json
    SWITCH.write_bytes(b"run\n")
    code, line = tool("low-ram-end")
    board = dashboard_line()
    s.check("`run`, no judged run: both say OFF", state_of(line) == "OFF" and state_of(board) == "OFF", {"status": line[:110], "dashboard": board[:110]})
    RUNNING.write_text(json.dumps({"label": "made up", "by": "CHECKER-B", "started": "x"}), encoding="utf-8")
    code, line = tool("low-ram-end")
    board = dashboard_line()
    s.check("`run`, a judged run going: both say ON", state_of(line) == "ON" and state_of(board) == "ON", {"status": line[:110], "dashboard": board[:110]})
    # fast flips between contents of the SAME size, the judged run still standing: off (OFF), run (ON), ' on' (ON)
    cycle = [(b"off\n", "OFF"), (b"run\n", "ON"), (b"off\n", "OFF"), (b" on\n", "ON"), (b"run\n", "ON"), (b"off\n", "OFF")] * 12
    got = lines_of([{"hex": data.hex()} for data, _state in cycle])
    stale = [index for index, ((data, state), entry) in enumerate(zip(cycle, got))
             if "error" in entry or state_of(entry["status"]) != state or state_of(entry["dashboard"]) != state]
    s.facts["fast_flips"] = {"flips": len(cycle), "wrong_at": stale[:20]}
    s.check(f"{len(cycle)} flips between contents of the same size with no pause: the dashboard's line is right after every one", not stale, stale[:20])
    got = lines_of([{"hex": b"run\n".hex()}, {"hex": b"off\n".hex(), "sleep": 7.0}, {"hex": b"off\n".hex(), "sleep": 0.0}])
    s.check("... and still right 7 s after the last change", all("error" not in entry for entry in got) and state_of(got[1]["dashboard"]) == "OFF"
            and state_of(got[2]["dashboard"]) == "OFF", [entry.get("dashboard", entry.get("error"))[:70] for entry in got])
    RUNNING.unlink(missing_ok=True)
    return s.close()


RETRY_HELPER = r"""
import importlib.util, json, os, sys, threading, time
spec = importlib.util.spec_from_file_location("the_copys_swarm", os.path.join(sys.argv[1], "swarm.py"))
swarm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(swarm)
path = swarm.SWARM / swarm.LOW_RAM_END_FILE
path.write_bytes(b"off\n")
out = {}
started = time.time()
swarm.low_ram_end_set("run")                       # nobody has the file open: how long the writer takes by itself
out["seconds_alone"] = round(time.time() - started, 2)
handle = open(path, "rb")                          # a reader has the file open
probe = str(path) + ".probe"
open(probe, "wb").write(b"probe\n")
try:
    os.replace(probe, path)
    out["a_plain_replace_while_open"] = "went through"
except PermissionError:
    out["a_plain_replace_while_open"] = "PermissionError"
    os.remove(probe)
threading.Timer(1.2, handle.close).start()        # ... and lets it go after 1.2 s
started = time.time()
try:
    out["line"] = swarm.low_ram_end_set("on")
except Exception as error:
    out["line"] = "RAISED " + type(error).__name__
out["seconds_with_a_reader"] = round(time.time() - started, 2)
out["file"] = path.read_bytes().decode("utf-8", "replace")
print(json.dumps(out))
"""


def the_command() -> dict:
    """Accept (6): the one-line command; accept (5): the line in `status`."""
    s = Scenario("command")
    code, line = tool("low-ram-end", "maybe")
    s.check("`low-ram-end maybe` is refused and writes no file", code != 0 and not SWITCH.exists(), {"exit": code, "said": line[-90:]})
    for word, state in (("on", "ON"), ("run", "OFF"), ("off", "OFF")):
        code, line = tool("low-ram-end", word)
        s.check(f"`low-ram-end {word}`: exit 0, the file is `{word}` + a line end, the line says {state}",
                code == 0 and SWITCH.read_bytes() == (word + "\n").encode() and state_of(line) == state, line[:120])
    log = LOW_LOG.read_text(encoding="utf-8") if LOW_LOG.exists() else ""
    s.check("every flip by the command is one SWITCH line in swarm/LOW_RAM.log", all(f"\tSWITCH\t{word}\t" in log for word in ("on", "run", "off")), log[-300:])
    code, text = tool("status")
    lines = [line for line in text.splitlines() if line.startswith("low-RAM self-end: ")]
    s.check("`status` has ONE line `low-RAM self-end: ...`", code == 0 and len(lines) == 1, lines)
    # the writer while a reader has the file open (a job or the window reading it at that instant): in ONE process, so
    # that it is certain the file IS open when the writer comes - a reader's handle is let go after 1.2 s
    done = subprocess.run([PY, "-c", RETRY_HELPER, str(MINE / "tools")], capture_output=True, text=True, env=env(), timeout=120, cwd=str(MINE))
    try:
        got = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        got = {"error": (done.stdout + done.stderr)[-500:]}
    s.facts["the_writer_while_a_reader_has_the_file_open"] = got
    s.check("a plain replace of the file is refused while a reader has it open (so the case is real)", got.get("a_plain_replace_while_open") == "PermissionError", got)
    s.check("`low_ram_end_set` waits for the reader and then writes: it returns only after the handle is let go (1.2 s), the file says `on`",
            got.get("file") == "on\n" and got.get("seconds_with_a_reader", 0) >= 1.0 and got.get("seconds_alone", 9) < 1.0
            and str(got.get("line", "")).startswith("low-RAM self-end: ON ("), got)
    return s.close()


PRIORITY = ("import ctypes, sys\nk = ctypes.WinDLL('kernel32')\nk.GetCurrentProcess.restype = ctypes.c_void_p\n"
            "k.GetPriorityClass.argtypes = [ctypes.c_void_p]\nopen(sys.argv[1], 'w').write(str(k.GetPriorityClass(k.GetCurrentProcess())))\n")
HOLDS = "import sys, time\nheld = bytearray(int(sys.argv[1]) * 1024 * 1024)\nfor index in range(0, len(held), 4096):\n    held[index] = 1\ntime.sleep(60)\n"
GATE_HELPER = r"""
import importlib.util, json, os, sys
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
tree, copy = load("tree_swarm", sys.argv[1]), load("copy_swarm", sys.argv[2])
cases, out = json.loads(sys.stdin.read()), []
for case in cases:
    running = os.path.join(sys.argv[3], "RUNNING.json")
    if case["judged"]:
        open(running, "w").write(json.dumps({"label": "made up", "by": "CHECKER-B", "started": "x"}))
    elif os.path.exists(running):
        os.remove(running)
    answers = []
    for module in (tree, copy):
        try:
            answers.append(module.start_gate(case["owner"], [], case["max_mb"], case["commit"], case["ram"]))
        except SystemExit as error:
            answers.append({"raised": str(error)})
    out.append({"case": case, "same": answers[0] == answers[1], "tree": answers[0], "copy": answers[1]})
if os.path.exists(os.path.join(sys.argv[3], "RUNNING.json")):
    os.remove(os.path.join(sys.argv[3], "RUNNING.json"))
print(json.dumps(out))
"""


def everything_else() -> dict:
    """Accept (4): --limit-s (124), the stop file (125), --max-mb (126), never twice (123), below-normal priority, and
    the start gate - the gate asked of the TREE's tools/swarm.py and of the copy's with the same questions."""
    s = Scenario("else")
    job = s.start("limit", 120, limit_s=6)
    code = s.wait("limit", 6 + SLACK + 15)
    s.check("--limit-s 6: the job is ended at its limit, exit 124", code == 124 and "time limit" in str((s.status("limit") or {}).get("why")),
            {"exit": code, "why": (s.status("limit") or {}).get("why")})
    job = s.start("stopped", 120)
    stop = subprocess.run([PY, str(JOB), "stop", "--folder", str(s.folder), "--name", "stopped"], capture_output=True, text=True, env=env(), timeout=60)
    code = s.wait("stopped", SLACK + 15)
    s.check("the stop file: the job ends itself, exit 125", code == 125 and (s.status("stopped") or {}).get("why") == "stop file",
            {"exit": code, "why": (s.status("stopped") or {}).get("why"), "stop": stop.returncode})
    job = s.start("twin", 30)
    again = subprocess.run([PY, str(JOB), "run", "--folder", str(s.folder), "--name", "twin", "--role", "BUILDER-B", "--max-mb", "300", "--", PY, "-c", "print(1)"],
                           capture_output=True, text=True, env=env(), timeout=120, cwd=str(MINE))
    s.check("never twice: a second job of the same name while the first runs is NOT STARTED, exit 123", again.returncode == 123 and "NOT STARTED" in again.stdout,
            {"exit": again.returncode, "said": again.stdout.strip()[:120]})
    job = s.start("heavy", 0, max_mb=40, code=HOLDS.replace("int(sys.argv[1])", "90"))
    code = s.wait("heavy", SLACK + 30)
    status = s.status("heavy") or {}
    s.facts["memory_bound"] = {"exit": code, "why": status.get("why"), "in_a_job_of_its_own": status.get("in_a_job_of_its_own"), "peak_mb": status.get("peak_mb")}
    s.check("--max-mb 40 with a command that holds 90 MB: ended for memory, exit 126", code == 126 and "memory above 40 MB" in str(status.get("why")), s.facts["memory_bound"])
    mark = s.folder / "priority.txt"
    job = s.start("priority", 0, code=PRIORITY.replace("sys.argv[1]", repr(str(mark))))       # the command writes its own priority class there
    s.wait("priority", SLACK + 30)
    said = mark.read_text().strip() if mark.exists() else ""
    s.facts["priority_class_of_a_chats_job"] = said
    s.check("a chat's job runs at below-normal priority (class 0x4000 = 16384)", said == "16384", said)
    cases = [{"owner": owner, "max_mb": max_mb, "ram": ram, "commit": commit, "judged": judged}
             for owner in ("BUILDER-A", "CHECKER-V", "CHECKER-V2", "CHECKER-B")
             for max_mb in (0, 300, 600, 1000, 2500)
             for ram in (700, 1400, 2400, 4000, 9000)
             for commit in (800, 20000)
             for judged in (False, True)]
    done = subprocess.run([PY, "-c", GATE_HELPER, str(ROOT / "tools" / "swarm.py"), str(SWARM_TOOL), str(SWARM_DIR)], input=json.dumps(cases),
                          capture_output=True, text=True, env=env(PCBX_SWARM_DIR=str(SWARM_DIR)), timeout=600, cwd=str(MINE))
    try:
        answers = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        answers = []
        s.facts["gate_helper_said"] = (done.stdout + done.stderr)[-600:]
    differing = [entry["case"] for entry in answers if not entry["same"]]
    s.facts["gate"] = {"questions": len(answers), "answered_ok_by_the_copy": sum(1 for entry in answers if entry["copy"].get("ok")),
                       "refused_by_the_copy": sum(1 for entry in answers if entry["copy"].get("ok") is False), "differing": differing[:10]}
    s.check(f"the start gate: {len(cases)} questions (4 roles x 5 bounds x 5 RAM x 2 commit x a judged run or none) - the copy answers each as the tree does",
            len(answers) == len(cases) and not differing, s.facts["gate"])
    return s.close()


def the_coordinators_tests() -> dict:
    """What the accept itself names: the two old tests of the rule pass with the switch on (1), the test file as a whole
    is green in the copy (4), a test for both states (5). Run in the coordinator's copy, as it asked - its tests, not
    mine: each of my own scenarios above stands without them."""
    out = {"scenario": "the_copys_own_tests", "checks": [], "facts": {}}
    plain = {key: value for key, value in os.environ.items() if not key.startswith("PCBX_")}
    for name, target in (("the five tests of the switch", "tests.test_job_tool.TheOwnersSwitchOfTheSelfEndOnLowRam"),
                         ("the two old tests of the rule (the class of the judged run)", "tests.test_job_tool.AJobThatGivesWayToVerificationsAndToAJudgedRun"),
                         ("the dashboard's tests", "tests.test_dashboard_live"),
                         ("tests/test_job_tool.py as a whole", "tests.test_job_tool")):
        started = time.time()
        done = subprocess.run([PY, "-m", "unittest", target], capture_output=True, text=True, env=plain, cwd=str(COPY), timeout=2400)
        tail = [line for line in (done.stdout + done.stderr).strip().splitlines() if line.strip()][-3:]
        ok = done.returncode == 0 and any(line.startswith("OK") for line in tail)
        out["facts"][target] = {"exit": done.returncode, "seconds": round(time.time() - started, 1), "last_lines": tail}
        out["checks"].append({"check": f"{name}: `python -m unittest {target}` in the copy is green", "ok": ok, "got": tail})
        print(f"  {'ok  ' if ok else 'FAIL'} {name}: {tail} ({time.time() - started:.0f} s)", flush=True)
    out["ok"] = all(entry["ok"] for entry in out["checks"])
    return out


WINDOW_HELPER = r"""
import ctypes, importlib.util, json, os, sys, time
from ctypes import wintypes
from pathlib import Path
tools, root_dir = sys.argv[1], Path(sys.argv[2])
sys.path.insert(0, tools)
import progress_dashboard as dash
spec = importlib.util.spec_from_file_location("the_copys_swarm", os.path.join(tools, "swarm.py"))
swarm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(swarm)
import tkinter as tk

switch, running, progress = root_dir / "swarm" / "LOW_RAM_END.txt", root_dir / "swarm" / "RUNNING.json", root_dir / "PROGRESS.json"
out = {"steps": [], "facts": {}}
root = tk.Tk()
root.overrideredirect(True)                  # as the dashboard's own --selftest: no title bar, no task bar button
root.attributes("-alpha", 0.0)               # mapped, so the layout is real - but not visible
board = dash.Dashboard(root, progress, size="1080x700")
board.log_watch.scan()
board.refresh()                              # from here on the window's OWN timer refreshes it (every REFRESH_MS)
root.update()


def label():
    return str(board.low_ram_label.cget("text")), str(board.low_ram_label.cget("foreground"))


def state_of(line):
    return "ON" if line.startswith("low-RAM self-end: ON (") else ("OFF" if line.startswith("low-RAM self-end: OFF (") else "?")


def pump(seconds, until=None):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        if until is not None and until(label()[0]):
            return True
        time.sleep(0.05)
    return until is None


def write(data):
    for attempt in range(60):
        try:
            with open(switch, "wb") as handle:
                handle.write(data)
            return
        except PermissionError:
            time.sleep(0.05)


def gone(path):
    for attempt in range(60):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.05)


tabs = {str(board.notebook.tab(tab, "text")).strip(): str(tab) for tab in board.notebook.tabs()}
out["built"] = {"tabs": list(tabs), "the_labels_parent_is_the_swarm_tab": str(board.low_ram_label.master) == tabs.get("Swarm"),
                "manager": board.low_ram_label.winfo_manager(), "first_text": label()[0], "refresh_ms": dash.REFRESH_MS,
                "colours": {"text": dash.TEXT, "muted": dash.MUTED}, "status_line_at_the_bottom": str(board.status_label.cget("text"))}

STEPS = [
    ("no file", lambda: (gone(switch), gone(running)), "OFF", "no file"),
    ("`on` written", lambda: write(b"on\n"), "ON", "says `on`"),
    ("`off` written", lambda: write(b"off\n"), "OFF", "says `off`"),
    ("`run` written, no judged run", lambda: write(b"run\n"), "OFF", "none is going"),
    ("`run`, a judged run begins", lambda: running.write_text(json.dumps({"label": "made up", "by": "CHECKER-B", "started": "x"}), encoding="utf-8"), "ON", "one is going"),
    ("`run`, the judged run ends", lambda: gone(running), "OFF", "none is going"),
    ("`on` as PowerShell's > writes it (UTF-16)", lambda: write("on\r\n".encode("utf-16")), "ON", "says `on`"),
    ("`on now` written", lambda: write(b"on now\n"), "OFF", "counted as off"),
    ("`on` again", lambda: write(b"on\n"), "ON", "says `on`"),
    ("the file taken away", lambda: gone(switch), "OFF", "no file"),
]
for name, act, wanted, part in STEPS:
    started = time.time()
    act()
    reached = pump(12.0, until=lambda text: state_of(text) == wanted and part in text)
    text, colour = label()
    said = swarm.low_ram_end_line()
    out["steps"].append({"step": name, "wanted": wanted, "reached": reached, "seconds": round(time.time() - started, 2), "label": text,
                         "colour": colour, "status": said, "the_two_agree": state_of(text) == state_of(said)})

# ---- a file another process holds with no sharing: (i) right after a change, (ii) after it has rested
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.CreateFileW.restype = wintypes.HANDLE
kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
kernel.CloseHandle.argtypes = [wintypes.HANDLE]


def locked_look(rest_s, name):
    write(b"on\n")
    pump(12.0, until=lambda text: state_of(text) == "ON")
    pump(rest_s)
    handle = kernel.CreateFileW(str(switch), 0x80000000, 0, None, 3, 0, None)
    held = handle not in (None, ctypes.c_void_p(-1).value)
    changed = pump(8.0, until=lambda text: "cannot be read" in text)
    text, colour = label()
    said = swarm.low_ram_end_line()
    if held:
        kernel.CloseHandle(handle)
    back = pump(12.0, until=lambda text: state_of(text) == "ON" and "says `on`" in text)
    out["facts"][name] = {"rested_s": rest_s, "locked": held, "the_label_said_cannot_be_read": changed, "label_while_locked": text,
                          "status_while_locked": said, "the_two_agree_while_locked": state_of(text) == state_of(said),
                          "label_after_the_release": label()[0], "on_again_after_the_release": back}


locked_look(0.0, "locked_right_after_a_change")
locked_look(7.0, "locked_after_7_s_of_rest")

# ---- PROGRESS.json cannot be read: refresh() does not reach the Swarm tab then
write(b"on\n")
pump(12.0, until=lambda text: state_of(text) == "ON")
away = progress.with_name("PROGRESS.json.away")
os.replace(progress, away)
pump(3.0)
write(b"off\n")
followed = pump(7.0, until=lambda text: state_of(text) == "OFF")
out["facts"]["progress_json_gone"] = {"the_label_followed_the_flip_to_off": followed, "label": label()[0],
                                      "status": swarm.low_ram_end_line(), "bottom_line": str(board.status_label.cget("text")),
                                      "bottom_line_is_red": str(board.status_label.cget("foreground")) == dash.RED}
os.replace(away, progress)
started = time.time()
again = pump(12.0, until=lambda text: state_of(text) == "OFF")
out["facts"]["progress_json_back"] = {"the_label_follows_again": again, "seconds": round(time.time() - started, 2), "label": label()[0]}

# ---- does the line fit into the tab? (the Swarm tab on screen, the window 1080 px wide as it opens)
board.notebook.select(tabs["Swarm"])
root.update()
fits = []
for name, data, wanted in (("`off`", b"off\n", "OFF"), ("`on`", b"on\n", "ON"), ("`run`", b"run\n", "OFF"),
                           ("a long wrong word", b"on - until the run ends\n", "OFF")):
    write(data)
    pump(12.0, until=lambda text, wanted=wanted, data=data: state_of(text) == wanted and (data.decode()[:5].strip() in text))
    root.update_idletasks()
    fits.append({"content": name, "characters": len(label()[0]), "needs_px": board.low_ram_label.winfo_reqwidth(),
                 "has_px": board.low_ram_label.winfo_width(), "label": label()[0]})
gone(switch)
pump(12.0, until=lambda text: "no file" in text)
fits.append({"content": "no file", "characters": len(label()[0]), "needs_px": board.low_ram_label.winfo_reqwidth(),
             "has_px": board.low_ram_label.winfo_width(), "label": label()[0]})
out["facts"]["fit"] = {"window_px": root.winfo_width(), "lines": fits}
root.destroy()
print(json.dumps(out))
"""


def the_window_shows_the_line() -> dict:
    """Accept (5), the WINDOW: the label of the Swarm tab itself, in a window built as the dashboard's own --selftest
    builds one (no title bar, alpha 0: laid out, not visible) and refreshed by ITS OWN timer - does the tab show the
    line, does it follow the file, does it agree with `status`? (Asked by the coordinator 23:42 as an added line.)"""
    s = Scenario("window")
    progress = MINE / "PROGRESS.json"
    shutil.copyfile(ROOT / "PROGRESS.json", progress)        # the window shows its tabs only when it can read this file
    done = subprocess.run([PY, "-c", WINDOW_HELPER, str(MINE / "tools"), str(MINE)], capture_output=True, text=True, env=env(),
                          timeout=900, cwd=str(MINE))
    try:
        got = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        s.check("the window was built and the helper ran to its end", False, (done.stdout + done.stderr)[-900:])
        return s.close()
    built, steps, facts = got["built"], got["steps"], got["facts"]
    s.facts.update(built=built, steps=steps, **facts)
    s.check("the window was built (as --selftest builds it) with a tab named Swarm", "Swarm" in built["tabs"], built["tabs"])
    s.check("the label of the line is a child of the Swarm tab's frame and is packed there",
            built["the_labels_parent_is_the_swarm_tab"] and built["manager"] == "pack", built["manager"])
    s.check("at its start, with no file, the tab says OFF (no file)", built["first_text"].startswith("low-RAM self-end: OFF (no file"),
            built["first_text"])
    for step in steps:
        s.check(f"{step['step']}: by its own timer the tab's label says {step['wanted']} - and `status` says the same",
                step["reached"] and step["the_two_agree"], {"seconds": step["seconds"], "label": step["label"][:120], "status": step["status"][:60]})
    slowest = max((step["seconds"] for step in steps), default=0.0)
    s.facts["slowest_step_s"] = slowest
    s.check(f"every change is on the tab within two refreshes of the window ({2 * built['refresh_ms'] / 1000:g} s) and what a "
            "loaded PC adds", slowest <= 2 * built["refresh_ms"] / 1000 + 4.0, slowest)
    wrong_colour = [step["step"] for step in steps
                    if step["colour"] != (built["colours"]["text"] if step["wanted"] == "ON" else built["colours"]["muted"])]
    s.check("ON stands in the text colour, OFF in the muted one", not wrong_colour, wrong_colour)
    first = facts.get("locked_right_after_a_change") or {}
    s.check("a file another process holds, right after a change: the tab says OFF (cannot be read), as `status` does - and ON "
            "again when it is let go", bool(first.get("locked")) and first.get("the_label_said_cannot_be_read")
            and first.get("the_two_agree_while_locked") and first.get("on_again_after_the_release"),
            {key: str(value)[:110] for key, value in first.items()})
    # the dashboard's own two other doors, in my root
    board_file = MINE / "tools" / "progress_dashboard.py"
    text_mode = subprocess.run([PY, str(board_file), "--check", str(progress)], capture_output=True, text=True, env=env(), timeout=300, cwd=str(MINE))
    lines = [line for line in (text_mode.stdout + text_mode.stderr).splitlines() if line.startswith("low-RAM self-end: ")]
    s.check("`progress_dashboard.py --check` prints the line once", len(lines) == 1 and lines[0].startswith("low-RAM self-end: OFF (no file"), lines)
    selftest = subprocess.run([PY, str(board_file), "--selftest", str(progress)], capture_output=True, text=True, env=env(), timeout=300, cwd=str(MINE))
    s.facts["selftest_in_my_root"] = {"exit": selftest.returncode, "said": (selftest.stdout + selftest.stderr).strip().splitlines()[-4:]}
    progress.unlink(missing_ok=True)
    return s.close()


SCENARIOS = {"off": off_by_default, "on": the_rule_with_the_switch_on, "young": the_younger_job_goes_first, "flip": a_flip_reaches_a_running_job,
             "run": the_word_run, "locked": a_file_that_cannot_be_read, "lines": the_two_lines_agree, "command": the_command,
             "else": everything_else, "tests": the_coordinators_tests, "window": the_window_shows_the_line}


def measure(only: List[str]) -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    made = prepare()
    print(f"{stamp()} my root {made['root']}: the three tools are the copy's hash for hash: {made['the_same']} {made['mine']}", flush=True)
    if not made["the_same"]:
        return 3
    target = WORK / "measure.json"
    known = {}
    if target.is_file():                                    # a scenario run again replaces its own result, the others stay -
        try:
            earlier = json.loads(target.read_text(encoding="utf-8"))
            if earlier.get("copy") == made["copy"]:        # ... as long as the copy is the one they were measured on
                known = {entry["scenario_key"]: entry for entry in earlier.get("scenarios", [])}
        except ValueError:
            pass
    for key, scenario in SCENARIOS.items():
        if (only and key not in only) or (not only and key == "tests"):     # the copy's own tests: a job of their own (--only tests)
            continue
        print(f"{stamp()} --- {key}: {(scenario.__doc__ or '').strip().splitlines()[0]}", flush=True)
        started = time.time()
        try:
            result = scenario()
        except Exception as error:                           # noqa: BLE001 - a scenario that breaks is a scenario that failed, said as such
            result = {"scenario": key, "ok": False, "checks": [{"check": "the scenario ran to its end", "ok": False, "got": f"{type(error).__name__}: {error}"}], "facts": {}}
            print(f"  FAIL the scenario broke: {type(error).__name__}: {error}", flush=True)
            clean_swarm()
        result.update(scenario_key=key, seconds=round(time.time() - started, 1), time=time.strftime("%Y-%m-%dT%H:%M:%S"))
        known[key] = result
        print(f"{stamp()} {key}: {'ok' if result['ok'] else 'NOT OK'} - {sum(1 for entry in result['checks'] if entry['ok'])} of {len(result['checks'])} checks, "
              f"{result['seconds']:.0f} s", flush=True)
    after = {name: sha(COPY / name)[:12] for name in FILES}
    data = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "copy": made["copy"], "copy_after": after, "the_copy_stood_still": after == made["copy"],
            "mine": made["mine"], "grace_s": GRACE, "warn_s": WARN, "scenarios": [known[key] for key in SCENARIOS if key in known]}
    target.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")
    bad = [entry["scenario_key"] for entry in data["scenarios"] if not entry["ok"]]
    print(f"{stamp()} written: {target.relative_to(ROOT).as_posix()}; scenarios {len(data['scenarios'])}, not ok: {bad or 'none'}; "
          f"the copy stood still while I measured: {data['the_copy_stood_still']}", flush=True)
    return 1 if bad or not data["the_copy_stood_still"] else 0
