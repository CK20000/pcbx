"""
tools/swarm.py - the ONE way the chats of the pcbx v2 swarm touch the shared files in ES2/swarm/.

Roles: COORDINATOR, BUILDER-A, BUILDER-B, BUILDER-C, CHECKER, CHECKER-2 (the second checker, D-051: it verifies F2, F3, F4;
the CHECKER keeps the benchmark and the timed runs).  SINCE THE OWNER'S ORDER no. 19 (2026-12-08, as v1 did) THERE IS ONE
SHARED VERIFICATION QUEUE, oldest first: a task said `done` waits for `CHECKERS`, and a checker with nothing of its own to
run takes the oldest one (`take`) before it starts.  Every file in swarm/*.json is written by this tool
only (one lock, atomic replace); DECISIONS.md, START_*.md and STATE_*.md are written by hand.  Formats: swarm/FILES.md.
Run it with the ES2 environment:   .venv\\Scripts\\python.exe tools\\swarm.py <command> ...

  status                                         everything at a glance
  heartbeat ROLE "what I am doing" [--state working|waiting|stopped] [--task ID] [--waits-for WHO]   (`waiting` ONLY WITH --waits-for)
                 [--progress "12/39 rows"] [--eta hh:mm] [--new-chat] [--ask-refresh] [--runner]
                                                 WHO: PC | STAMP | COORDINATOR | BUILDER-A | BUILDER-B | BUILDER-C |
                                                 CHECKER | CHECKER-2 | OWNER.  The words REFRESH and HANDOVER (any case, also
                                                 inside a longer word) make the owner's refresher restart the chat:
                                                 refused without --ask-refresh.
  send TO FROM "text"                            TO is a role or ALL
  inbox ROLE [--all] [--peek]                    unread messages (marks them read unless --peek)
  wait ROLE [--seconds 240] [--for WHO]          the idle step of a chat: its sign of life, then it waits and returns
                                                 early when the inbox has something, STOP.txt appears, a timed run
                                                 starts or ends, or one of the role's own jobs ends (590 s at most)
  tasks [--role R] [--status S] [--phase P] [--unverified] [--id ID]
  add ID ROLE "title" --phase P [--item ITEM] [--kind build|fix|test|bench|tool|doc|design] [--size S|M|L|XL]
                 [--stakes none|small|feature] [--accept "..."] [--depends A,B] [--switch V2-NAME] [--by ROLE]
  claim ID ROLE                                  todo -> claimed (every depends_on complete - or SAID done, not yet in the
                                                 tree: the next task is built on that record's bytes, `--built-on`; the
                                                 role's own record or another role's (D-105: then a fail of that record is
                                                 a sync of this one). The owner's order no. 30: no builder sits idle)
  done ID ROLE "result" [--from WORKCOPY] [--files a b ...] [--delete a b ...] [--switch V2-NAME] [--built-on ID]
                                                 claimed/failed -> done: the candidate files and their SHA-256 are
                                                 written down; the task waits for its verification from this moment.
                                                 --switch: the change's switch (pcbx.improve); the move writes it into `kept`
                                                 --built-on: the record this one was developed from (its lineage, D-082):
                                                 a merged move takes that record's bytes as the base. The text names its
                                                 rows and tests on two lines: `ROWS: ...` and `TESTS: tests/test_a.py ...`
                                                 (or `none`). The line is read BEFORE anything is written: one that names
                                                 no test file (test_<name>.py with its folder) or a file that is nowhere
                                                 is REFUSED; what was read is said back (`TESTS read: 2 file(s): ...`).
                                                 The SAME bytes said again (another text, another base) keep their place
  verify ID ROLE pass|fail "what was measured" [--evidence PATH ...] [--switch-later "the rows it waits for"]
                                                 the stamp. Never by the task's own role; a task of stakes `feature`
                                                 only by a checker (the one `tasks --id` names), `small` by any other role.
                                                 --switch-later: PART 1 of a verdict in two parts (D-080) - the code is
                                                 right and with its switch off the quick boards are byte-identical;
                                                 the move then leaves the switch OUT of `kept` (`switch_waits`)
  take ROLE [ID]                                 a checker takes a verification BEFORE it starts it: the OLDEST waiting one
                                                 that is free (never its own task); by ID only with the reason in its
                                                 heartbeat. Only the checker that took a task gives its verdict.
  give-back ID ROLE "why"                        the checker that took it (or the coordinator) puts it back into the queue
  keep ID ROLE yes|no "what was measured"        PART 2, a checker's: the switch of a task moved with its switch off is
                                                 written into `kept` and committed (yes) or stays off (no) - by its rows
  move ID ROLE [--dry] [--tests "what ran green"] [--merged-into DIR]
                                                 the move script: the stamped files go into the tree and are committed.
                                                 SINCE D-083 THE TOOL MOVES BY ITSELF at a pass stamp, and tries again
                                                 after every move and at a run's end; by hand only when it says why not.
                                                 REFUSES a file without a stamp (bytes changed after the stamp). Where the
                                                 tree changed under a stamped file it merges three ways ITSELF (the tree /
                                                 the base / the stamped bytes; a record `built_on` another: over that
                                                 record's bytes): a clean merge moves with --tests (what ran green on the
                                                 merged bytes; --dry --merged-into DIR writes them for that run), a real
                                                 conflict moves nothing (the builder and the coordinator are told once)
  hold ID "why" | hold ID --off                  the coordinator: a stamped task does not move while its hold stands
  crosscheck ID ROLE [--stamp]                   a small record laid over a scratch export of the tree and its tests run
                                                 there - the files of its `TESTS:` line AND its own new tests, whatever
                                                 the line says; one JSON document. `reader` says whether the record needs
                                                 a second reader: NONE where it holds only data, text or a NEW test and
                                                 its tests are green (the owner's order no. 22, D-091); one where code, an
                                                 existing test or its data changed, an existing text that a test reads
                                                 (bench/FROZEN.json pins it, or a test names it), a file is deleted or
                                                 there is no test to run. With --stamp it gives the stamp ITSELF where no
                                                 reader is needed: pass where every module RAN a test green (the counts
                                                 stand in the stamp), fail on a red test, NOTHING where a module ran no
                                                 test (all skipped) or did not end in time - never where a reader is needed
  release ID ROLE "why" | close ID "how it ended" (coordinator) | reopen ID "why" (coordinator)
  workcopy ROLE [--name tree] [--sync] [--resolved PATH ...]   a role's own copy of the code tree, and its rebase
  workcopy ROLE --name N --delete                the ONLY way a copy is deleted: it holds a junction to the tree's .venv,
                                                 which is unlinked first (a recursive delete by hand could follow it)
  job ROLE NAME [--task ID] [--expect-min N] [--limit-min N] [--cwd DIR] [--log FILE] [--timed] [--env K=V ...]
                 -- command ...                  start a job HIDDEN (no window); log with START / END lines. Refused
                                                 while a timed run has the PC alone, and under STOP.txt. No memory rule.
  jobs [--role R] [--all]                        running jobs (last PROGRESS line of each log), lately ended ones
  job-end JOB ROLE "why"                         end one's OWN job (its whole process tree)
  run-start ROLE "label" [--expect-min N] [--snapshot] [--anyway]     a TIMED benchmark run starts: the PC is its alone
  run-end ROLE ["note"]
  slot-ask ROLE "label" [--at HH:MM] [--minutes 15]   a QUIET SLOT is asked (D-080: the next full hour that is ten minutes
                                                 ahead, fifteen minutes at most): from ten minutes before it no new job
                                                 starts, unless its --expect-min ends a minute before the slot. The
                                                 slot begins with the asker's `run-start` and is forgotten twenty
                                                 minutes after its time if no run began.
  slot-drop ROLE "why"                           the asked slot is given up
  bench-request ROLE "label" "what changed" [--scope quick|full] [--boards a,b]
  bench-next [ROLE] | bench-finish ID done|failed "result" [--score X]        the CHECKER's queue
  progress                                       recompute swarm/PROGRESS.json from the tasks (done by every task command)
  stop "why" [--end-jobs] | resume               coordinator: swarm/STOP.txt - every role writes its handover and stops;
                                                 running jobs go on to their END lines unless --end-jobs (the PC goes down)

A job reports how far it is with lines `PROGRESS <done>/<total> <unit>` in its log (the dashboard reads the last one).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(os.environ.get("PCBX_SWARM_ROOT") or Path(__file__).resolve().parent.parent)
SWARM = Path(os.environ.get("PCBX_SWARM_DIR") or ROOT / "swarm")       # PCBX_SWARM_DIR: the sandbox of v1's tests, honoured
IN_A_WORK_COPY = (ROOT / ".base.json").is_file()      # a work copy's own tool acts on the copy's own swarm\ folder, never on the real one
WORK = ROOT / "work"
ROLES = ("COORDINATOR", "BUILDER-A", "BUILDER-B", "BUILDER-C", "CHECKER", "CHECKER-2")
CHECKERS = ("CHECKER", "CHECKER-2")                 # two checkers since D-051
SECOND_PHASES = ("F2", "F3", "F4")                  # the router side is CHECKER-2's once its chat has started
BENCH_ROLE = "CHECKER"                              # the benchmark and every timed run stay ONE queue
SHARED = "CHECKERS"                                 # the owner's order no. 19: ONE verification queue, oldest first
WAIT_LIMIT_S = 5400                                 # D-080: no task waits more than 1.5 hours for its verdict
SLOT_NOTICE_S = 600                                 # D-080: a quiet slot is said ten minutes ahead - no new job from then
SLOT_STALE_S = 1200                                 # ... and an asked slot that never began is forgotten after twenty
WAITS = ("PC", "STAMP", "OWNER") + ROLES
STATES = ("working", "waiting", "stopped")
KINDS = ("build", "fix", "test", "bench", "tool", "doc", "design")
SIZES = ("S", "M", "L", "XL")                      # S up to 2 h, M up to 6 h, L up to a day, XL more
STAKES = ("none", "small", "feature")
OPEN = ("todo", "claimed", "done", "verified", "failed")
SETTLED = ("complete", "closed")
ENGINE_FILE = re.compile(r"^(pcbx/(?!tests/)(?!checker/)(?!plugin/)(?!.*/tests/).+\.py$|knowledge/[^/]+\.yaml$)")   # on a pcbx command's path (D-036);
#                                the plugin's own files are loaded by KiCad alone, by no pcbx command and no benchmark row (D-049)
TEXT_FILE = re.compile(r"\.(md|rst)$", re.IGNORECASE)                # D-091 (the owner's order no. 22): what a SMALL record
DATA_FILE = re.compile(r"\.(json|jsonl|csv|tsv|txt|ya?ml|toml|ini|xml|svg|png|jpe?g|gif|pdf|kicad_[a-z]+|dsn|ses|net|dru)$",
                       re.IGNORECASE)                                # may hold to need no second reader: text, data,
TEST_FILE = re.compile(r"(^|/)test_[^/]+\.py$|(^|/)tests?/(.*/)?__init__\.py$")           # ... or a NEW test
LEANED_ON = re.compile(r"^(bench|tests|results|boards|sources)/|(^|/)tests?/")   # data a test, the judge or the benchmark reads
ENGINE_DATA = re.compile(r"^(pcbx|knowledge)/(?!(?:.*/)?tests?/)")    # data a pcbx command may load
TESTS_LINE = re.compile(r"(?m)^[ \t]*TESTS:[ \t]*(.*)$")             # rule 2.12: a line that BEGINS with the word, as written -
TEST_NAME = re.compile(r"(^|/)test_[^/]+\.py$")                       # ... and what it may name: run_tests.py is no test
SAME_BYTES = "done again: the same bytes"                             # history: said again with another text or base
ROWS_LINE = re.compile(r"(?m)^[ \t]*ROWS:[ \t]*(.*)$")               # 'the tests: ...' inside a sentence names nothing
REFRESH_WORDS = re.compile(r"refresh|handover", re.IGNORECASE)      # in any case, also inside a longer word
CODE_SET = ("pcbx", "bench", "knowledge", "tests", "tools", "run_tests.py", "requirements.txt")   # hashed in a work copy
COPY_SET = CODE_SET + ("boards", "results/judge", "results/baseline", "sources", "docs")    # copied into a work copy:
#                                the judge's inputs and what the knowledge base cites (sources\, docs\) are part of a working tree
DATA_SET = ("boards", "bench/boards", "results/judge", "results/baseline", "sources", "docs")    # not hashed; a sync adds what is new
SKIP_DIRS = {"__pycache__", "_runs", "tmp", ".git", "_holdout"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
BREAKAWAY = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
ENDED_KEPT = 300


class Refused(SystemExit):
    """A command that may not be carried out: one line why, exit code 2, nothing written."""

    def __init__(self, why: str):
        self.why = why
        print("REFUSED: " + why)
        super().__init__(2)


# --------------------------------------------------------------------------------------------- small helpers
def now() -> str:
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def age_s(stamp: str) -> float:
    try:
        return max(0.0, (datetime.now().astimezone() - datetime.fromisoformat(stamp)).total_seconds())
    except (TypeError, ValueError):
        return float("inf")


_PAUSES = {"size": -1, "closed": [], "open": None}


def _seconds(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def pauses() -> list:
    """The periods swarm/STOP.txt stood, [(start, end)] in seconds since the epoch (an open one ends now), read from
    EVENTS.jsonl (`stop` ... `resume`): the owner's pauses and the PC's off hours inside them. NO WAIT OF A TASK COUNTS
    THEM (12-09: three pauses took 8.7 hours of one day and every wait read hours too long)."""
    path = SWARM / "EVENTS.jsonl"
    try:
        size = path.stat().st_size
    except OSError:
        return []
    if size != _PAUSES["size"]:
        closed, opened = [], None
        with open(path, "rb") as handle:
            for raw in handle:
                if b'"stop"' not in raw and b'"resume"' not in raw:
                    continue
                try:
                    line = json.loads(raw.decode("utf-8"))
                    stamp = _seconds(line["time"])
                except (ValueError, KeyError, TypeError):
                    continue
                if line.get("event") == "stop" and opened is None:
                    opened = stamp
                elif line.get("event") == "resume" and opened is not None:
                    closed.append((opened, stamp))
                    opened = None
        _PAUSES.update(size=size, closed=closed, open=opened)
    return _PAUSES["closed"] + ([(_PAUSES["open"], time.time())] if _PAUSES["open"] is not None else [])


def waited_s(since: str, until: str = "") -> float:
    """The seconds a task has waited from `since` to `until` (now), the pauses taken out; inf where a stamp is none."""
    try:
        start = _seconds(since)
        end = _seconds(until) if until else time.time()
    except (TypeError, ValueError):
        return float("inf")
    paused = sum(max(0.0, min(end, stop) - max(start, begin)) for begin, stop in pauses())
    return max(0.0, end - start - paused)


def wait_text(since: str) -> str:
    """How long a task waits, as `age_text` says an age - the pauses not counted."""
    seconds = waited_s(since)
    if seconds == float("inf"):
        return "never"
    if seconds < 90:
        return f"{seconds:.0f} s"
    if seconds < 5400:
        return f"{seconds / 60:.0f} min"
    return f"{seconds / 3600:.1f} h"


def age_text(stamp: str) -> str:
    seconds = age_s(stamp)
    if seconds == float("inf"):
        return "never"
    if seconds < 90:
        return f"{seconds:.0f} s"
    if seconds < 5400:
        return f"{seconds / 60:.0f} min"
    return f"{seconds / 3600:.1f} h"


def role_name(text: str) -> str:
    role = str(text).strip().upper()
    if role not in ROLES:
        raise Refused(f"'{text}' is no role; the roles are {', '.join(ROLES)}")
    return role


def sha256_of(path: Path):
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def read_json(path: Path, default):
    for _attempt in range(20):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return default
        except (OSError, ValueError):
            time.sleep(0.05)
    return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    for _attempt in range(100):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:                       # a reader holds it for a moment
            time.sleep(0.05)
    raise PermissionError(f"could not replace {path}")


@contextlib.contextmanager
def locked(name: str = "swarm", stale_s: float = 60.0, wait_s: float = 45.0):
    """One writer at a time. The lock is a folder (made in one step by Windows); one older than `stale_s` is a dead
    writer's and is taken over."""
    lock = SWARM / "locks" / f"{name}.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + wait_s
    while True:
        try:
            os.mkdir(lock)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > stale_s:
                    os.rmdir(lock)
                    continue
            except OSError:
                pass
            if time.time() > deadline:
                raise Refused(f"the lock {lock.name} is held for more than {wait_s:.0f} s: try again")
            time.sleep(0.05)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            os.rmdir(lock)


def event(what: str, **fields) -> None:
    """One line per change of state: the recorded data the dashboard's ETAs are measured from."""
    SWARM.mkdir(parents=True, exist_ok=True)
    line = dict({"time": now(), "event": what}, **{key: value for key, value in fields.items() if value not in (None, "")})
    with open(SWARM / "EVENTS.jsonl", "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")


def stop_reason() -> str:
    path = SWARM / "STOP.txt"
    try:
        return path.read_text(encoding="utf-8").strip() or "STOP"
    except OSError:
        return ""


def timed_run() -> dict:
    return read_json(SWARM / "RUNNING.json", {}) or {}


def asked_slot() -> dict:
    """The quiet slot that is asked (swarm/SLOT.json: {label, by, asked, at, minutes}) - {} when none is, or when its
    time passed SLOT_STALE_S ago without a run: a slot nobody began holds no job back."""
    slot = read_json(SWARM / "SLOT.json", {}) or {}
    if not isinstance(slot, dict) or not slot.get("at"):
        return {}
    try:
        late = (datetime.now().astimezone() - datetime.fromisoformat(slot["at"])).total_seconds()
    except (TypeError, ValueError):
        return {}
    if late > SLOT_STALE_S:
        with contextlib.suppress(OSError):
            (SWARM / "SLOT.json").unlink()
        return {}
    return dict(slot, begins_in_s=-late)


# --------------------------------------------------------------------------------------------- inbox
def send(to: str, sender: str, text: str) -> list:
    sender = role_name(sender)
    named = re.match(r"\s*(" + "|".join(sorted(ROLES, key=len, reverse=True)) + r")(?![\w-])\s+to\b", text)
    if named and named.group(1) != sender:
        raise Refused(f"the text begins '{named.group(1)} to ...' but FROM is {sender}: a message goes out under its own "
                      f"role's name. Nothing was written - send it with FROM {named.group(1)} if you are "
                      f"{named.group(1)}, or begin the text with '{sender} to ...'.")
    targets = [role for role in ROLES if role != sender] if str(to).strip().upper() == "ALL" else [role_name(to)]
    folder = SWARM / "inbox"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = now()
    for target in targets:
        path = folder / f"{target}.md"
        with locked(f"inbox_{target}"):
            if not path.exists():
                with open(path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(f"# Inbox of {target}\n\nNewest message at the bottom. Others only append "
                                 f"(`python tools/swarm.py send {target} <FROM> \"text\"`).\n")
            with open(path, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(f"\n## {stamp} | from {sender}\n\n{text.strip()}\n")
    event("message", role=sender, to=",".join(targets), text=text.strip()[:200])
    return targets


def unread(role: str, everything: bool = False, mark: bool = True) -> str:
    role = role_name(role)
    path = SWARM / "inbox" / f"{role}.md"
    marker = SWARM / "inbox" / f".{role}.read"
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    try:
        offset = 0 if everything else int(marker.read_text(encoding="ascii").strip() or 0)
    except (OSError, ValueError):
        offset = 0
    offset = min(offset, len(raw))
    if mark:
        marker.write_text(str(len(raw)), encoding="ascii")
    return raw[offset:].decode("utf-8", errors="replace").strip()


# --------------------------------------------------------------------------------------------- heartbeat
def heartbeat(role: str, text: str, state: str = "working", task: str = "", waits_for: str = "", progress: str = "",
              eta: str = "", new_chat: bool = False, ask_refresh: bool = False, runner: bool = False) -> dict:
    role = role_name(role)
    if state not in STATES:
        raise Refused(f"--state is one of {', '.join(STATES)}")
    if waits_for and waits_for.upper() not in WAITS:
        raise Refused(f"--waits-for is one of {', '.join(WAITS)}")
    if state == "waiting" and not waits_for and not runner:        # the owner's order no. 42 (12-11): nobody waits without saying for what
        raise Refused("a `waiting` names FOR WHOM it waits: --waits-for " + " | ".join(WAITS) + " - and its text says for WHAT and until when "
                      "(`waiting for CHECKER-2's stamp of B-510, about 09:00`). Nothing was written.")
    if REFRESH_WORDS.search(" ".join((text, task, progress, eta))) and not ask_refresh:
        raise Refused("the words REFRESH and HANDOVER (in any case, also inside a longer word) in a heartbeat make the "
                      "owner's refresher restart this chat. They stand there only when you ask for it: after the "
                      "coordinator's grant, with --ask-refresh. Nothing was written - say it in other words "
                      "('reload', 'new chat', 'hand-over note').")
    stamp = now()
    with locked():
        data = read_json(SWARM / "HEARTBEAT.json", {})
        entry = dict(data.get(role) or {})
        if runner:                                    # a job's own beat: it never makes a silent chat look alive
            entry["runner"] = {"text": text[:300], "time": stamp}
        else:
            waits = waits_for.upper() if state == "waiting" else ""
            if entry.get("state") != state or (entry.get("waits_for") or "") != waits:
                entry["since"] = stamp
            entry.update(role=role, task=text[:600], time=stamp, state=state, waits_for=waits)
            found = re.search(r"\b([A-Z]-\d{3}[A-Z]?)\b", task or text)
            entry["task_id"] = found.group(1) if found else ""
            if new_chat or not entry.get("chat_started"):
                entry["chat_started"] = stamp
                entry["chats"] = int(entry.get("chats") or 0) + 1
            entry.pop("asks_refresh", None)
            entry["asks_restart"] = bool(ask_refresh)         # no key or value of this file holds the two words unasked
            match = re.fullmatch(r"\s*(\d+)\s*(?:/|of)\s*(\d+)\s*(.*?)\s*", progress or "")
            if match:
                entry["progress"] = {"done": int(match.group(1)), "total": int(match.group(2)), "unit": match.group(3),
                                     "time": stamp}
            elif not progress:
                entry.pop("progress", None)
            if eta:
                entry["eta"] = eta
            else:
                entry.pop("eta", None)
        data[role] = entry
        write_json(SWARM / "HEARTBEAT.json", data)
    if not runner:
        event("heartbeat", role=role, state=state, waits_for=entry.get("waits_for"), task=entry.get("task_id"),
              new_chat=new_chat or None, asks_restart=ask_refresh or None)
    return entry


def wait(role: str, seconds: float = 240.0, waits_for: str = "") -> list:
    """A chat's idle step: its own sign of life, then up to `seconds` of waiting. Returns early - and says why - when
    its inbox has something unread, STOP.txt appears, a timed run starts or ends, or one of its own jobs ends."""
    role = role_name(role)
    if waits_for and waits_for.upper() not in WAITS:
        raise Refused(f"--for is one of {', '.join(WAITS)}")
    stamp = now()
    with locked():
        data = read_json(SWARM / "HEARTBEAT.json", {})
        entry = dict(data.get(role) or {"role": role, "task": "waiting", "state": "waiting", "chat_started": stamp, "chats": 1})
        if waits_for and (entry.get("state") != "waiting" or entry.get("waits_for") != waits_for.upper()):
            entry.update(state="waiting", waits_for=waits_for.upper(), since=stamp)
        entry["time"] = stamp
        data[role] = entry
        write_json(SWARM / "HEARTBEAT.json", data)

    def mine() -> set:
        return {job_id for job_id, job in load_jobs()["jobs"].items() if job["owner"] == role}

    stopped, running, jobs = bool(stop_reason()), timed_run().get("label"), mine()
    deadline = time.time() + max(0.0, min(float(seconds), 590.0))
    while True:
        news = []
        text = unread(role, mark=False)
        if text:
            news.append(f"UNREAD: {text.count(chr(10) + '## ') + text.startswith('## ')} message(s) - read them with `inbox {role}`")
        if bool(stop_reason()) != stopped:
            news.append("STOP.txt STANDS: write your handover and stop" if not stopped else "STOP.txt is gone: the swarm is resumed")
        if timed_run().get("label") != running:
            news.append(f"TIMED RUN STARTED: {timed_run().get('label')} - no jobs" if timed_run() else "TIMED RUN ENDED: the PC is free")
        ended = jobs - mine()
        if ended:
            done_jobs = {job["job"]: job for job in load_jobs()["ended"]}
            news.extend(f"JOB ENDED: {job_id} exit {done_jobs.get(job_id, {}).get('exit')} after "
                        f"{done_jobs.get(job_id, {}).get('seconds', '?')} s ({done_jobs.get(job_id, {}).get('why', '?')})"
                        for job_id in sorted(ended))
        if news or time.time() >= deadline:
            return news
        time.sleep(2.0)


# --------------------------------------------------------------------------------------------- tasks
def load_tasks() -> dict:
    data = read_json(SWARM / "TASKS.json", None)
    return data if isinstance(data, dict) and isinstance(data.get("tasks"), list) else {"schema": 2, "tasks": []}


def save_tasks(data: dict) -> None:
    data["updated"] = now()
    write_json(SWARM / "TASKS.json", data)
    recompute_progress(data["tasks"])


def find_task(data: dict, task_id: str) -> dict:
    for task in data["tasks"]:
        if task["id"] == task_id:
            return task
    raise Refused(f"no task {task_id}")


def note_history(task: dict, what: str, by: str, text: str = "") -> None:
    task.setdefault("history", []).append({"time": now(), "event": what, "by": by, "text": text[:400]})


def set_waiting(task: dict, who: str = "", what: str = "") -> None:
    """Who the task waits for, and SINCE WHEN: the age of a wait counts from this moment (never from the first done)."""
    if who:
        task["waiting"] = {"for": who, "what": what, "since": now()}
    else:
        task.pop("waiting", None)


def second_checker_works() -> bool:
    """CHECKER-2 takes work from its first heartbeat on (D-051); before it everything is the CHECKER's."""
    return isinstance(read_json(SWARM / "HEARTBEAT.json", {}).get("CHECKER-2"), dict)


def checker_of(task: dict) -> str:
    """The checker a task waits for: the one its `checker` field names (the coordinator's hand); a checker's own task
    goes to the other one; else by the phase - F2, F3, F4 are CHECKER-2's, everything else the CHECKER's."""
    if not second_checker_works():
        return "CHECKER"
    if task.get("role") in CHECKERS:
        return next(name for name in CHECKERS if name != task["role"])
    if task.get("checker") in CHECKERS:
        return task["checker"]
    return "CHECKER-2" if task.get("phase") in SECOND_PHASES else "CHECKER"


def queue_name(task: dict) -> str:
    """Whom a task said `done` waits for when a checker verifies it: the ONE shared queue (the owner's order no. 19) -
    `CHECKERS`; a checker's own task waits for the other checker; before CHECKER-2's first heartbeat everything is the
    CHECKER's."""
    if not second_checker_works():
        return "CHECKER"
    if task.get("role") in CHECKERS:
        return next(name for name in CHECKERS if name != task["role"])
    return SHARED


def verification_queue(data: dict) -> list:
    """Every task that waits for a checker's verdict, the oldest wait first."""
    waiting = [task for task in data["tasks"] if task.get("status") == "done"
               and (task.get("waiting") or {}).get("what") == "verification"
               and (task.get("waiting") or {}).get("for") in (SHARED,) + CHECKERS]
    return sorted(waiting, key=lambda task: str(task["waiting"].get("since", "")))


def free_for(data: dict, role: str) -> list:
    """The waiting verifications `role` may take now, oldest first: nobody has taken them, they are not its own."""
    return [task for task in verification_queue(data) if not task.get("verifying") and role not in (task.get("owner"), task.get("role"))
            and task["waiting"].get("for") in (SHARED, role)]


def verifier_of(task: dict) -> str:
    if task.get("stakes") == "feature":
        return queue_name(task)
    if (task.get("stakes") == "small" and task.get("role") not in CHECKERS
            and any(ENGINE_FILE.match(entry["path"]) for entry in task.get("files", []))):
        return queue_name(task)                                       # D-036: a file a pcbx command loads
    if task.get("stakes") == "small":
        return "any other role"
    return ""


def named_tests(result: str) -> list:
    """The test files a `done` text names: every word on a line that BEGINS with `TESTS:` (rule 2.12) whose file is a
    test's, test_<name>.py. What stands behind the name is put aside - a colon (`a.py: 12 green`), a count (`a.py (60)`),
    a test's own id (`a.py::T::t` names a.py); `run_tests.py`, a module name and a script of another name are no test.
    A sentence that merely holds the word names nothing (BUILDER-C's findings of 12-09: the first line with 'tests:' in
    any case was read; a name with a colon behind it was dropped and `run_tests.py` on the line was run as a test)."""
    found = []
    for line in TESTS_LINE.findall(result or ""):
        for word in re.split(r"[\s,;]+", line):
            word = word.strip(" ,;:`'\"().").split("::", 1)[0].replace("\\", "/")
            name = Path(word).as_posix() if word else ""
            if TEST_NAME.search(name) and name not in found:
                found.append(name)
    return found


def tests_line(result: str) -> tuple:
    """What a `done` text says of its tests: (a line begins with `TESTS:`, the test files named, a line says `none`)."""
    lines = TESTS_LINE.findall(result or "")
    says_none = any(re.match(r"none\b", line.strip(" \t`'\"(.").lower()) for line in lines)
    return bool(lines), named_tests(result), says_none


def text_read_by(path: str) -> str:
    """'' or what READS the text `path` of the tree, so that a change of it is no text alone: bench/FROZEN.json pins its
    bytes, or a test of the tree names it by its file name (BUILDER-C's reading of 12-09: docs/ACCEPTANCE.md,
    bench/frozen/README.md, pcbx/ext/LICENSES.md and pcbx/ext/ROUTER_SURVEY.md are read by tests - a record of such a text
    was stamped with nothing run and left a red test in the tree)."""
    if path in ((read_json(ROOT / "bench" / "FROZEN.json", {}) or {}).get("files") or {}):
        return "bench/FROZEN.json pins its bytes"
    name = path.rsplit("/", 1)[-1].encode("utf-8")
    for relative in walk_code(ROOT):
        if TEST_NAME.search(relative):
            try:
                if name in (ROOT / relative).read_bytes():
                    return f"the test {relative} names it"
            except OSError:
                pass
    return ""


def reader_of(task: dict, tests=()) -> str:
    """The owner's order no. 22 (D-091): a SMALL record that holds only data, text or a NEW test, with its tests green,
    needs no second reader. '' where none is needed; else why one reader (or a checker) is: code, an existing test or
    its data changed, an existing text that a test reads, a deletion, data a pcbx command may load, a file of the root,
    or no test to run (`tests`: the files the program runs - the named ones and the record's own new tests)."""
    files = task.get("files") or []
    if task.get("stakes") != "small":
        return f"its stakes are `{task.get('stakes')}`, not `small`"
    if not files:
        return "it has no files: there is nothing a program can hold"
    text_alone = True
    for entry in files:
        path = entry["path"]
        new = entry.get("base") is None
        if ENGINE_FILE.match(path):
            return f"{path} is on the engine's path: a checker's stamp (D-036)"
        if entry.get("delete"):
            return f"{path} is deleted"
        if "/" not in path:
            return f"{path} is a file of the tree's root"
        if TEXT_FILE.search(path):
            read_by = "" if new else text_read_by(path)
            if read_by:
                return f"{path}: {read_by} - a text that a test reads is no text alone"
            continue
        text_alone = False
        if TEST_FILE.search(path):
            if not new:
                return f"{path}: an existing test is changed"
        elif DATA_FILE.search(path):
            if ENGINE_DATA.match(path):
                return f"{path}: data a pcbx command may load"
            if LEANED_ON.search(path) and not new:
                return f"{path}: the data of an existing test or of the benchmark is changed"
        else:
            return f"{path} is code"
    if not text_alone and not tests:
        return "it names no test file on a line `TESTS: ...` and holds no new test"
    return ""


def add_task(task_id: str, role: str, title: str, phase: str, item: str = "", kind: str = "build", size: str = "M",
             stakes: str = "feature", accept: str = "", depends: str = "", switch: str = "", by: str = "COORDINATOR") -> dict:
    role, by = role_name(role), role_name(by)
    if by not in ("COORDINATOR", role):
        raise Refused(f"{by} adds tasks for itself only; a task for {role} comes from the COORDINATOR")
    if not re.fullmatch(r"[A-Z]-\d{3}[A-Z]?", task_id):
        raise Refused("a task id is a letter, a dash and three digits (A-101), with one letter behind for a repair")
    if kind not in KINDS or size not in SIZES or stakes not in STAKES:
        raise Refused(f"--kind {'|'.join(KINDS)}  --size {'|'.join(SIZES)}  --stakes {'|'.join(STAKES)}")
    if role in CHECKERS and stakes == "feature" and not second_checker_works():
        raise Refused("a task of the CHECKER cannot be of stakes `feature` (the CHECKER would verify itself): small or none "
                      "- until the second checker has started; then the other checker verifies it")
    with locked():
        data = load_tasks()
        if any(task["id"] == task_id for task in data["tasks"]):
            raise Refused(f"the id {task_id} is taken")
        task = {"id": task_id, "role": role, "title": title, "phase": phase, "item": item, "kind": kind, "size": size,
                "stakes": stakes, "accept": accept, "depends_on": [d.strip() for d in depends.split(",") if d.strip()],
                "switch": switch, "status": "todo", "owner": "", "added_at": now(), "added_by": by, "history": []}
        note_history(task, "added", by)
        data["tasks"].append(task)
        save_tasks(data)
    event("task_added", role=by, task=task_id, to=role, phase=phase, kind=kind, size=size, stakes=stakes)
    return task


def claim(task_id: str, role: str) -> dict:
    role = role_name(role)
    with locked():
        data = load_tasks()
        task = find_task(data, task_id)
        if task["role"] != role:
            raise Refused(f"{task_id} is {task['role']}'s task")
        if task["status"] != "todo":
            raise Refused(f"{task_id} is {task['status']}, not todo")
        others = {other["id"]: other for other in data["tasks"]}
        open_ones, own_said, others_said = [], [], []
        for needed in task.get("depends_on", []):
            other = others.get(needed) or {}
            if other.get("status") in SETTLED:
                continue
            if other.get("status") in ("done", "verified"):
                # the owner's order no. 30: no builder sits idle - a record SAID done that waits for its stamp or its move does
                # not hold the next one: it is built on those bytes. The role's own record, or another role's (D-105: the
                # claimer's risk - if that record fails its check, this one follows its repair). A record only claimed holds.
                if other.get("owner") == role:
                    own_said.append(needed)
                else:
                    others_said.append(f"{other.get('owner')}'s {needed}")
                continue
            open_ones.append(needed)
        if open_ones:
            raise Refused(f"{task_id} depends on {', '.join(open_ones)} (not complete yet)")
        task.update(status="claimed", owner=role, claimed_at=now())
        built_on = ([f"its own {', '.join(own_said)}"] if own_said else []) + others_said
        note_history(task, "claimed", role, f"on {' and '.join(built_on)}, said done and not yet in the tree (the owner's "
                                            f"order no. 30): `done ... --built-on`" if built_on else "")
        set_waiting(task)
        save_tasks(data)
    event("task_claimed", role=role, task=task_id, kind=task.get("kind"), size=task.get("size"), phase=task.get("phase"))
    return task


def base_of(copy_root: Path) -> dict:
    return (read_json(copy_root / ".base.json", {}) or {}).get("files", {})


def done(task_id: str, role: str, result: str, source: str = "", files=(), deletes=(), switch: str = "",
         built_on: str = "") -> dict:
    role = role_name(role)
    if switch and not re.fullmatch(r"V2-[A-Z0-9][A-Z0-9-]{1,30}", switch):
        raise Refused("a v2 switch is named V2-<NAME> in capitals, digits and dashes (V2-AREA-PROOF)")
    with locked():
        data = load_tasks()
        task = find_task(data, task_id)
        if task.get("owner") != role:
            raise Refused(f"{task_id} is not claimed by {role}")
        if task["status"] not in ("claimed", "failed", "done", "verified"):
            # `done` again: the candidate changed before its stamp - or AFTER it, before its move (the tree changed under a
            # stamped record: synced, merged, said done again; BUILDER-B 2026-12-08). The old stamp goes with it.
            raise Refused(f"{task_id} is {task['status']}: only a claimed, a failed or a not yet moved task is said done")
        if switch:
            task["switch"] = switch
        if built_on:
            find_task(data, built_on)                                  # D-082: the record this one was developed from
            if built_on == task_id:
                raise Refused("a record is not built on itself")
            task["built_on"] = built_on
        copy_root = Path(source) if source else WORK / role / "tree"
        if not copy_root.is_absolute():
            copy_root = ROOT / copy_root
        candidates = []
        if files or deletes:
            there, named, says_none = tests_line(result)                # rule 2.12, asked BEFORE anything is written:
            if there and not named and not says_none:                   # a refusal costs nothing, a second `done` a wait
                raise Refused("the line `TESTS:` of your text names no test file and does not say `none`. A test is named "
                              "by its file with its folder (`TESTS: tests/test_a.py pcbx/tune/tests/test_b.py`); a module "
                              "name, `run_tests.py` or a file that is not test_<name>.py names none. Nothing is written.")
            nowhere = [name for name in named if not (copy_root / name).is_file() and not (ROOT / name).is_file()]
            if nowhere:
                raise Refused(f"the line `TESTS:` names {', '.join(nowhere)}: neither in your copy ({copy_root}) nor in "
                              f"the tree. Nothing is written: say `done` with the name as it stands.")
            base = base_of(copy_root)
            for relative in list(files) + list(deletes):
                relative = Path(relative).as_posix()
                deleting = relative in [Path(d).as_posix() for d in deletes]
                candidate = copy_root / relative
                digest = None if deleting else sha256_of(candidate)
                if not deleting and digest is None:
                    raise Refused(f"{candidate} cannot be read")
                in_tree = sha256_of(ROOT / relative)
                based_on = base.get(relative, in_tree) if base else in_tree
                if in_tree != based_on:
                    raise Refused(f"the tree's {relative} changed since your copy was made: `workcopy {role} --sync`, "
                                  f"merge, test again, then `done`")
                if deleting and in_tree is None:
                    raise Refused(f"{relative} is not in the tree: nothing to delete")
                candidates.append({"path": relative, "sha256": digest, "base": based_on, "delete": deleting})
        held = [(entry["path"], entry["sha256"], entry["delete"]) for entry in task.get("files") or []]
        text_again = (task["status"] == "done" and bool(candidates) and bool(task.get("waiting"))
                      and held == [(entry["path"], entry["sha256"], entry["delete"]) for entry in candidates])
        task.update(status="done", finished_at=task.get("finished_at") if text_again else now(), result=result,
                    files=candidates, source=str(copy_root) if candidates else "")
        task.pop("verified", None)
        note_history(task, SAME_BYTES if text_again else "done", role, result)
        who = verifier_of(task)
        if text_again:                  # the SAME BYTES with another text (a `TESTS:` line set right) or other bases (the
            pass                        # copy synced after its parent's move): the record keeps its place and its checker
        else:
            task.pop("verifying", None)                              # a new `done` is a new wait in the queue
            if who == SHARED:                                         # ... but a repair goes back to the checker who failed it
                failed_by = [entry.get("by") for entry in task.get("verifications") or [] if entry.get("result") == "fail"]
                if failed_by and failed_by[-1] in CHECKERS:
                    task["verifying"] = {"by": failed_by[-1], "since": now(), "again": True}
            if who:
                set_waiting(task, who, "verification")
            elif candidates:
                raise Refused(f"{task_id} has files and stakes `none`: files move only with a stamp - stakes small or feature")
            else:
                task["status"] = "complete"
                task["completed_at"] = now()
                set_waiting(task)
        save_tasks(data)
    event("task_done", role=role, task=task_id, kind=task.get("kind"), size=task.get("size"), files=len(candidates),
          **({"text": "the same bytes, said again"} if text_again else {}))
    if task["status"] == "done":
        who = verifier_of(task)
        engine_note = ", on the engine path: D-036" if task["stakes"] == "small" and who in (SHARED,) + CHECKERS else ""
        same = " - THE SAME BYTES are said again (another text or base): the record keeps its place in the queue" if text_again else ""
        if who == SHARED:                                             # the ONE queue: both checkers are told
            again = (task.get("verifying") or {}).get("by")
            for checker in ((again,) if again else CHECKERS):
                send(checker, role, f"{role} to {checker} - VERIFY {task_id} ({task['stakes']}{engine_note}): "
                                    f"{task['title'][:120]} - {result[:300]}"
                     + (same + (" and stays yours." if again else ".") if text_again else
                        " - A REPAIR: it comes back to you, who failed it (`give-back` if you cannot take it)." if again else
                        " - THE SHARED QUEUE, oldest first: whoever has nothing of its own to run takes the oldest "
                        "(`take <ROLE>`) before starting."))
        else:
            to_checker = who in CHECKERS and role != who
            send(who if to_checker else "ALL", role,
                 f"{role} to {who if to_checker else 'ALL'} - VERIFY {task_id} ({task['stakes']}"
                 f"{engine_note if to_checker else ''}): "
                 f"{task['title'][:120]} - {result[:300]}" + (same + "." if text_again else ""))
    return task


def verify(task_id: str, role: str, verdict: str, measured: str, evidence=(), switch_later: str = "") -> dict:
    role = role_name(role)
    if verdict not in ("pass", "fail"):
        raise Refused("the verdict is pass or fail")
    if switch_later and (verdict != "pass" or role not in CHECKERS):
        raise Refused("--switch-later is a checker's PASS of part 1 (D-080): the code is right and, with its switch off, the "
                      "quick boards are byte-identical - the switch itself waits for its rows")
    with locked():
        data = load_tasks()
        task = find_task(data, task_id)
        if task["status"] != "done":
            raise Refused(f"{task_id} is {task['status']}: only a task said done is verified")
        if role == task.get("owner"):
            raise Refused("verification is always by a different agent")
        if task.get("stakes") == "feature" and role not in CHECKERS:
            raise Refused(f"{task_id} is of stakes `feature`: a checker verifies it")
        held = task.get("verifying") or {}
        if held.get("by") in CHECKERS and held["by"] != role and role in CHECKERS:
            raise Refused(f"{task_id} is being verified by {held['by']} (since {str(held.get('since'))[11:16]}): only the "
                          f"checker that took it gives its verdict - `give-back {task_id} {held['by']} \"why\"` frees it")
        if task.get("stakes") == "none":
            raise Refused(f"{task_id} is of stakes `none`: it needs no verification")
        engine = [entry["path"] for entry in task.get("files", []) if ENGINE_FILE.match(entry["path"])]
        if verdict == "pass" and engine and role not in CHECKERS and task.get("role") not in CHECKERS:
            raise Refused(f"{task_id} changes the engine ({', '.join(engine[:4])}): whatever its stakes, a change in a file a "
                          f"pcbx command loads is stamped by a checker (D-036). Send the checkers what you checked.")
        if switch_later and not (task.get("switch") and task.get("files")):
            raise Refused(f"{task_id} has no switch (or no files): there is no part 2 to wait for - a change that cannot be "
                          f"switched off is stamped whole, with its rows")
        stamped = {}
        if verdict == "pass":
            for entry in task.get("files", []):
                digest = None if entry["delete"] else sha256_of(Path(task["source"]) / entry["path"])
                if digest != entry["sha256"]:
                    raise Refused(f"{entry['path']} changed since `done` ({task['source']}): no stamp on bytes nobody "
                                  f"said done - its builder says `done` again")
                stamped[entry["path"]] = digest
        task["verified"] = {"result": verdict, "by": role, "time": now(), "note": measured,
                            "evidence": list(evidence), "files": stamped}
        if switch_later:
            task["verified"]["switch_later"] = switch_later
        task.setdefault("verifications", []).append({"result": verdict, "by": role, "time": now(), "note": measured[:400]})
        task.pop("verifying", None)
        note_history(task, "verified " + verdict, role,
                     (f"PART 1 - the switch {task['switch']} stays off until: {switch_later[:120]} | " if switch_later else "") + measured)
        if verdict == "fail":
            task["status"] = "failed"
            set_waiting(task, task["owner"], "repair")
        elif task.get("files"):
            task["status"] = "verified"
            set_waiting(task, task["owner"], "move")
        else:
            task["status"] = "complete"
            task["completed_at"] = now()
            set_waiting(task)
        save_tasks(data)
    event("task_verified", role=role, task=task_id, result=verdict, kind=task.get("kind"), size=task.get("size"))
    by_itself = automation("move_at_stamp") and task["status"] == "verified"       # D-083: the tool moves at the stamp
    how = "it moves by itself (the tool says MOVED, or why not)" if by_itself else "move it with `move`"
    send(task["owner"], role, f"{role} to {task['owner']} - {task_id} {verdict.upper()}: {measured[:500]}"
         + (f" - PART 1 OF TWO (D-080): {how}; its switch {task['switch']} stays OFF until `keep` - it waits "
            f"for: {switch_later[:200]}." if switch_later and task["status"] == "verified" else
            f" - {how}." if task["status"] == "verified" else
            " - WAITING FOR REPAIR (say `done` again when it is mended)." if verdict == "fail" else ""))
    if by_itself:
        retry_moves()
        return find_task(load_tasks(), task_id)
    return task


def git(*arguments: str):
    done_ = subprocess.run(["git", "-C", str(ROOT), *arguments], capture_output=True, text=True, creationflags=NO_WINDOW)
    return done_.returncode, (done_.stdout or "").strip(), (done_.stderr or "").strip()


def commit_paths(paths: list, message: str) -> str:
    """Commit exactly these paths of the tree. Paths git ignores (boards\\ and other local data) are in the tree all the
    same - they are left out of the commit, and the lists go through files so that hundreds of paths fit."""
    listing = SWARM / "locks" / f"paths_{os.getpid()}.txt"
    listing.parent.mkdir(parents=True, exist_ok=True)
    try:
        done_ = subprocess.run(["git", "-C", str(ROOT), "-c", "core.quotepath=off", "check-ignore", "--stdin"],
                               input=("\n".join(paths) + "\n").encode("utf-8"), capture_output=True, creationflags=NO_WINDOW)
        ignored = {line.strip().strip('"') for line in done_.stdout.decode("utf-8", errors="replace").splitlines() if line.strip()}
        tracked = [path for path in paths if path not in ignored]
        if not tracked:
            return "nothing for git: every path is local data"
        listing.write_bytes(("\n".join(tracked) + "\n").encode("utf-8"))          # LF only: a CR would become part of a path
        code, _out, error = git("add", "-A", f"--pathspec-from-file={listing}")
        if code == 0:
            code, _out, error = git("commit", "-m", message, f"--pathspec-from-file={listing}")
        if code != 0:
            # nothing of these paths differs from HEAD: an earlier move carried the same bytes (A-117 behind A-116,
            # 2026-12-08: git then says `no changes added to commit` and only CRLF warnings stand in its error text)
            changed, status_code = "", 0                             # `git status` takes no pathspec file: the paths themselves
            for first in range(0, len(tracked), 40):
                one_code, one_out, _error = git("status", "--porcelain", "--", *tracked[first:first + 40])
                status_code, changed = status_code or one_code, changed + one_out
            if "nothing to commit" in (_out + error) or (status_code == 0 and not changed.strip()):
                return git("rev-parse", "--short", "HEAD")[1] + " (the tree held these bytes already)"
        return (git("rev-parse", "--short", "HEAD")[1] + (f" ({len(ignored)} local data files not in git)" if ignored else "")
                if code == 0 else f"NOT COMMITTED: {error[:200]}")
    finally:
        with contextlib.suppress(OSError):
            listing.unlink()


def take(role: str, task_id: str = "") -> tuple:
    """The owner's order no. 19 (as v1 did): a checker takes a verification BEFORE it starts it - the OLDEST waiting one
    that is free, or the one named. -> (task, note). No two checkers hold the same task."""
    role = role_name(role)
    if role not in CHECKERS:
        raise Refused(f"a verification is taken by {' or '.join(CHECKERS)}, not by {role}")
    note = ""
    with locked():
        data = load_tasks()
        free = free_for(data, role)
        if task_id:
            task = find_task(data, task_id)
            if task not in verification_queue(data):
                raise Refused(f"{task_id} does not wait for a checker's verdict (status {task['status']})")
            if role in (task.get("owner"), task.get("role")):
                raise Refused("verification is always by a different agent")
            held = task.get("verifying") or {}
            if held and held.get("by") != role:
                raise Refused(f"{task_id} is being verified by {held.get('by')} since {str(held.get('since'))[11:16]}: take the "
                              f"next one")
            if free and free[0]["id"] != task_id and not held:
                note = (f"the oldest free one is {free[0]['id']} (waiting since {str(free[0]['waiting'].get('since'))[11:16]}): "
                        f"say in your heartbeat why {task_id} comes first")
        else:
            if not free:
                rest = [f"{task['id']} ({(task.get('verifying') or {}).get('by') or 'its own'})" for task in verification_queue(data)]
                raise Refused("no verification waits that is free" + (f" - in work: {', '.join(rest)}" if rest else ""))
            task = free[0]
        if (task.get("verifying") or {}).get("by") != role:
            task["verifying"] = {"by": role, "since": now()}
            note_history(task, "taken", role, "")
            save_tasks(data)
    event("verification_taken", role=role, task=task["id"])
    return task, note


def give_back(task_id: str, role: str, why: str) -> dict:
    """A taken verification goes back into the queue: by the checker that took it, or by the coordinator."""
    role = role_name(role)
    with locked():
        data = load_tasks()
        task = find_task(data, task_id)
        held = task.get("verifying") or {}
        if not held:
            raise Refused(f"{task_id} is taken by nobody")
        if role not in (held.get("by"), "COORDINATOR"):
            raise Refused(f"{task_id} is {held.get('by')}'s: that checker or the coordinator gives it back")
        task.pop("verifying")
        note_history(task, "given back", role, why)
        save_tasks(data)
    event("verification_given_back", role=role, task=task_id, text=why)
    return task


def bytes_by_hash(relative: str, wanted: str, depth: int = 80):
    """A tree file's bytes as they were when its sha256 was `wanted`: the working file, else git's history (the
    repository may keep LF where the tree's file is CRLF: both readings are tried). None when they are not found."""
    if not wanted:
        return None
    working = ROOT / relative
    if working.is_file():
        data = working.read_bytes()
        if hashlib.sha256(data).hexdigest() == wanted:
            return data
    if not (ROOT / ".git").exists():
        return None
    listed = subprocess.run(["git", "-C", str(ROOT), "log", f"-n{depth}", "--format=%H", "--", relative], capture_output=True,
                            stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    for commit in listed.stdout.decode("ascii", "replace").split() if listed.returncode == 0 else []:
        shown = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{relative}"], capture_output=True,
                               stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        if shown.returncode != 0:
            continue
        for reading in (shown.stdout, shown.stdout.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")):
            if hashlib.sha256(reading).hexdigest() == wanted:
                return reading
    return None


def merge_three(ours: bytes, base: bytes, theirs: bytes):
    """`git merge-file` on bytes: (0, merged) when the merge is clean, (n, b"") with n conflicts (or a failure) else."""
    folder = SWARM / "locks" / f"merge_{os.getpid()}_{time.time_ns()}"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        names = []
        for label, data in (("ours", ours), ("base", base), ("theirs", theirs)):
            (folder / label).write_bytes(data)
            names.append(str(folder / label))
        try:
            done_ = subprocess.run(["git", "merge-file", "-p", *names], capture_output=True, stdin=subprocess.DEVNULL,
                                   creationflags=NO_WINDOW, timeout=120)
        except (OSError, subprocess.SubprocessError):
            return 255, b""
        return (0, done_.stdout) if done_.returncode == 0 else (done_.returncode or 255, b"")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def lineage_base(data: dict, task: dict, entry: dict):
    """The bytes a stamped file is merged over when the tree changed under it: the bytes of the NEAREST record up its
    `built_on` line that holds the file (D-082's lineage; BUILDER-C's B-418 of 12-09 was built on B-416 and held files of
    B-414, two records up - over its own old base their merge met B-414's lines), else the record's own base by its hash;
    None = no base known."""
    by_id = {other["id"]: other for other in data["tasks"]}
    seen, parent_id = set(), task.get("built_on")
    while parent_id and parent_id not in seen:
        seen.add(parent_id)
        parent = by_id.get(parent_id) or {}
        for item in parent.get("files") or []:
            if item["path"] == entry["path"] and item.get("sha256"):
                held = Path(parent.get("source") or "") / entry["path"]
                if parent.get("source") and sha256_of(held) == item["sha256"]:
                    return held.read_bytes()
                return bytes_by_hash(entry["path"], item["sha256"])
        parent_id = parent.get("built_on")
    return bytes_by_hash(entry["path"], entry.get("base"))


def keep_switch(switch: str) -> bool:
    """Put a switch id into `kept` of knowledge/improvements.yaml (the list on one line). True when it was written."""
    path = ROOT / "knowledge" / "improvements.yaml"
    try:
        text = path.read_bytes().decode("utf-8")
    except OSError:
        return False
    match = re.search(r"(?m)^kept:[ \t]*\[(.*?)\]", text)
    if not match:
        raise Refused("knowledge/improvements.yaml has no `kept: [...]` line: the switch is not written")
    kept = [word.strip() for word in match.group(1).split(",") if word.strip()]
    if switch in kept:
        return False
    kept.append(switch)
    text = text[:match.start()] + f"kept: [{', '.join(kept)}]" + text[match.end():]
    path.write_bytes(text.encode("utf-8"))
    return True


def automation(name: str) -> bool:
    """A piece of the tool's own work that the coordinator switches on in swarm/AUTO.json ({"move_at_stamp": true}) - and
    off again at once if it misbehaves. Nothing is automatic where the file does not say so."""
    return bool((read_json(SWARM / "AUTO.json", {}) or {}).get(name))


def move(task_id: str, role: str, dry: bool = False, auto: bool = False, tests: str = "", merged_into: str = "") -> dict:
    """The move script. `auto`: the tool's own move at a stamp (D-083) - a refusal is then said by its caller, once."""
    role = role_name(role)
    with locked():
        data = load_tasks()
        task = find_task(data, task_id)
        if role not in (task.get("owner"), "COORDINATOR"):
            raise Refused(f"{task_id} is moved by its builder {task.get('owner')} (the coordinator only on a conflict)")
        stamp = task.get("verified") or {}
        if task["status"] != "verified" or stamp.get("result") != "pass":
            raise Refused(f"{task_id} has no stamp (status {task['status']}): nothing moves without one")
        if task.get("hold") and not dry:
            raise Refused(f"{task_id} is HELD by the coordinator ({(task.get('hold') or {}).get('why')}): it moves when the hold "
                          f"is lifted")
        known = {other["id"]: other for other in data["tasks"]}
        # THE ORDER, whatever files the records hold (D-105: records are built on records that are not in the tree yet -
        # C-743 on C-742, 12-10: its tests are red on a tree without its parent). `built_on` names ONE record; a task claimed
        # on two said-done records has the other one in `depends_on` (BUILDER-C's reading of 978bf54): every one holds
        for name in dict.fromkeys([task.get("built_on") or ""] + list(task.get("depends_on") or [])):
            parent = known.get(name)
            if parent and parent.get("status") in OPEN:
                raise Refused(f"{task_id} is built on {parent['id']}, which is {parent['status']} - not in the tree yet: "
                              f"{parent['id']} moves first, then the tool tries {task_id} again by itself. No conflict of "
                              f"bytes is known: no new `done`, the stamp stands.")
        going = timed_run()
        if going and not going.get("snapshot"):
            raise Refused(f"a timed run is on ({going.get('label')}) and it runs the tree itself: move after its end")
        source = Path(task["source"])
        later = stamp.get("switch_later") if task.get("switch") else ""      # D-080: the switch waits for its rows
        plan, conflicts, merged = [], [], {}
        for entry in task["files"]:
            relative = entry["path"]
            if relative not in stamp.get("files", {}):
                raise Refused(f"{relative} is not in the stamp: nothing moves without one")
            digest = None if entry["delete"] else sha256_of(source / relative)
            if digest != stamp["files"][relative]:
                raise Refused(f"{relative} changed after the stamp: a file without a stamp does not move "
                              f"(say `done` again and have it verified)")
            in_tree = sha256_of(ROOT / relative)
            if in_tree != entry["base"] and in_tree != digest:          # the tree changed under it: the tool's own merge
                clean = None
                if not entry["delete"] and in_tree is not None:
                    base_bytes = lineage_base(data, task, entry)
                    if base_bytes is not None:
                        code, merged_bytes = merge_three((ROOT / relative).read_bytes(), base_bytes, (source / relative).read_bytes())
                        if code == 0:
                            clean = merged_bytes
                if clean is None:
                    conflicts.append(relative)
                else:
                    merged[relative] = clean
            plan.append((relative, entry["delete"]))
        if conflicts:              # (a child before its parent never comes here: the order is asked above)
            if not dry and not auto:
                send("COORDINATOR", role, f"{role} to COORDINATOR - CONFLICT at the move of {task_id}: the tree changed "
                                          f"under {', '.join(conflicts)} since the candidate was made. Not moved.")
            raise Refused(f"CONFLICT: the tree changed under {', '.join(conflicts)}. The coordinator is told. "
                          f"`workcopy {role} --sync`, merge, `done` again, a new stamp.")
        if dry:
            written = ""
            if merged and merged_into:
                for relative, clean in merged.items():
                    target = Path(merged_into).resolve() / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(clean)
                written = f" (written into {Path(merged_into).resolve()})"
            print(f"DRY: {task_id} would move {len(plan)} file(s): " + ", ".join(path for path, _ in plan)
                  + (f"; MERGED three ways by the tool: {', '.join(merged)}{written} - it moves with --tests" if merged else "")
                  + (f"; switch {task['switch']} stays OFF, it waits for: {later}" if later else
                     f"; switch {task['switch']} into `kept`" if task.get("switch") else ""))
            return task
        if merged and not tests.strip():
            raise Refused(f"the tree changed under {', '.join(merged)} and the tool's own three-way merge is CLEAN: run the "
                          f"record's tests on the merged bytes (`move {task_id} {role} --dry --merged-into <folder>` writes "
                          f"them) and move with `--tests \"<what ran green on them>\"` - no second `done`, no second stamp")
        moved = []
        for relative, deleting in plan:
            target = ROOT / relative
            if deleting:
                with contextlib.suppress(FileNotFoundError):
                    target.unlink()
            elif relative in merged:
                target.write_bytes(merged[relative])
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source / relative, target)
            moved.append(relative)
        if task.get("switch") and not later and keep_switch(task["switch"]):
            moved.append("knowledge/improvements.yaml")
        record = read_json(source / ".base.json", None)
        if record and isinstance(record.get("files"), dict):          # the mover's copy: its base is the tree as it is now
            for relative in moved:
                digest = sha256_of(ROOT / relative)
                if digest is None:
                    record["files"].pop(relative, None)
                elif sha256_of(source / relative) == digest:
                    record["files"][relative] = digest
            write_json(source / ".base.json", record)
        commit = ""
        if (ROOT / ".git").exists():
            commit = commit_paths(moved, f"{task_id}: {task['title'][:100]} (verified by {stamp.get('by')}"
                                         + (", merged three ways by the tool" if merged else "") + ")")
        said = {"time": now(), "by": role, "files": moved, "commit": commit}
        if auto:
            said["auto"] = True
        if merged:
            said["merged"] = {relative: {"stamped": stamp["files"][relative], "moved": hashlib.sha256(clean).hexdigest()}
                              for relative, clean in merged.items()}
            said["tests"] = tests.strip()
        task.update(status="complete", completed_at=now(), moved=said)
        task.pop("move_waits", None)
        note_history(task, "moved", role, commit)
        if later:
            task["switch_waits"] = {"switch": task["switch"], "since": now(), "for": later, "checker": stamp.get("by")}
        set_waiting(task)
        save_tasks(data)
    event("task_moved", role=role, task=task_id, files=len(moved), commit=commit)
    send("ALL", role, f"{role} to ALL - MOVED {task_id} into the tree{' by the tool at its stamp' if auto else ''} ({commit}): "
                      f"{', '.join(moved)[:600]}. "
                      + (f"Merged three ways by the tool: {', '.join(merged)[:300]} (its tests: {tests.strip()[:200]}). " if merged else "")
                      + (f"Its switch {task['switch']} is NOT kept yet (D-080: it waits for {later[:160]}). " if later else "")
                      + "Sync your work copy before your next `done` (`workcopy <ROLE> --sync`).")
    if not auto:
        retry_moves()                                                 # a move can free the next stamped record of a chain
    return task


def note_move_wait(task_id: str, why: str) -> None:
    """Why a stamped task is not in the tree yet (`move_waits` {why, since}): written when the reason changes, said once."""
    owner = ""
    with locked():
        data = load_tasks()
        task = find_task(data, task_id)
        short = why[:400]
        if task["status"] != "verified" or (task.get("move_waits") or {}).get("why") == short:
            return
        task["move_waits"] = {"why": short, "since": now()}
        save_tasks(data)
        owner = task.get("owner") or ""
    if owner and owner != "COORDINATOR":
        send(owner, "COORDINATOR", f"COORDINATOR to {owner} - (the tool) {task_id} is stamped but NOT MOVED: {short} The tool "
                                   f"tries again after every move and at a run's end.")
        if short.startswith("CONFLICT"):
            send("COORDINATOR", owner, f"{owner} to COORDINATOR - CONFLICT at the move of {task_id} (the tool's own try): {short}")


def retry_moves() -> list:
    """D-083: the tool moves every stamped task that can go in - the oldest stamp first, and again while a move frees
    another (a record built on the one before it). Only where swarm/AUTO.json says `move_at_stamp`."""
    moved = []
    if not automation("move_at_stamp") or stop_reason():
        return moved
    try:
        return _retry_moves(moved)
    except (Exception, Refused) as trouble:   # the tool's own try never breaks the command it rides on (a stamp, a run's end)
        said = f"{type(trouble).__name__}: {getattr(trouble, 'why', trouble)}"[:300]
        with contextlib.suppress(Exception):
            event("auto_move_trouble", role="COORDINATOR", text=said)
            send("COORDINATOR", "COORDINATOR", f"COORDINATOR to COORDINATOR - (the tool) its own move met trouble and "
                                               f"stopped: {said}. Nothing else is touched; moves by hand.")
        return moved


def _retry_moves(moved: list) -> list:
    for _round in range(25):
        waiting = [task for task in load_tasks()["tasks"] if task["status"] == "verified" and task.get("files")
                   and (task.get("verified") or {}).get("result") == "pass" and task.get("owner")]
        waiting.sort(key=lambda task: (task.get("verified") or {}).get("time", ""))
        progressed = False
        for task in waiting:
            try:
                with contextlib.redirect_stdout(io.StringIO()):       # the tool's own try: a refusal is not the caller's
                    move(task["id"], task["owner"], auto=True)
            except Refused as refusal:
                note_move_wait(task["id"], refusal.why)
                continue
            moved.append(task["id"])
            progressed = True
        if not progressed:
            break
    return moved


def hold(task_id: str, why: str = "", off: bool = False) -> dict:
    """The coordinator's hand: a stamped task does not move while its hold stands (a night laid on the tree's bytes)."""
    with locked():
        data = load_tasks()
        task = find_task(data, task_id)
        if off:
            if not task.get("hold"):
                raise Refused(f"{task_id} is not held")
            task.pop("hold")
            note_history(task, "hold lifted", "COORDINATOR", "")
        else:
            if not why.strip():
                raise Refused("a hold says why")
            task["hold"] = {"why": why.strip(), "by": "COORDINATOR", "since": now()}
            note_history(task, "held", "COORDINATOR", why)
        save_tasks(data)
    if off:
        retry_moves()
    return find_task(load_tasks(), task_id)


def keep(task_id: str, role: str, verdict: str, measured: str) -> dict:
    """PART 2 of a verdict in two parts (D-080): the switch of a task that moved with its switch off is kept - written into
    `kept` of knowledge/improvements.yaml and committed - or it is not. By a checker, on the rows with the switch on."""
    role = role_name(role)
    if verdict not in ("yes", "no"):
        raise Refused("keep says yes or no")
    with locked():
        data = load_tasks()
        task = find_task(data, task_id)
        waits = task.get("switch_waits")
        if not waits:
            raise Refused(f"{task_id} has no switch that waits: only a task moved after a stamp with --switch-later has one")
        if role not in CHECKERS + ("COORDINATOR",) or role == task.get("owner"):
            raise Refused("a switch is kept by a checker - never by the task's own role (the coordinator only by his hand)")
        commit = ""
        if verdict == "yes":
            going = timed_run()
            if going and not going.get("snapshot"):
                raise Refused(f"a timed run is on ({going.get('label')}) and it runs the tree itself: keep after its end")
            if keep_switch(waits["switch"]) and (ROOT / ".git").exists():
                commit = commit_paths(["knowledge/improvements.yaml"], f"{task_id}: switch {waits['switch']} kept (by {role})")
        task.pop("switch_waits")
        task["switch_verdict"] = {"switch": waits["switch"], "kept": verdict == "yes", "by": role, "time": now(),
                                  "note": measured, "commit": commit, "waited_since": waits.get("since")}
        note_history(task, "switch kept" if verdict == "yes" else "switch not kept", role, measured)
        save_tasks(data)
    event("switch_kept" if verdict == "yes" else "switch_not_kept", role=role, task=task_id, text=waits["switch"])
    if verdict == "yes":
        send("ALL", role, f"{role} to ALL - KEPT {waits['switch']} ({task_id}{', ' + commit if commit else ''}): the tree's rows "
                          f"change where it acts. Sync your work copy before your next `done` (`workcopy <ROLE> --sync`). "
                          f"{measured[:300]}")
    else:
        send(task["owner"], role, f"{role} to {task['owner']} - {task_id}: its switch {waits['switch']} is NOT KEPT - "
                                  f"{measured[:500]} (the code stays in the tree, switched off; a repair is a new candidate)")
    return task


def release(task_id: str, role: str, why: str) -> dict:
    role = role_name(role)
    with locked():
        data = load_tasks()
        task = find_task(data, task_id)
        if role not in (task.get("owner"), "COORDINATOR") or task["status"] not in ("claimed", "failed"):
            raise Refused(f"{task_id} is not {role}'s claimed task")
        task.update(status="todo", owner="")
        note_history(task, "released", role, why)
        set_waiting(task)
        save_tasks(data)
    event("task_released", role=role, task=task_id)
    return task


def close(task_id: str, how: str, reopen: bool = False) -> dict:
    with locked():
        data = load_tasks()
        task = find_task(data, task_id)
        if reopen:
            task.update(status="todo", owner="")
            task.pop("verified", None)
            note_history(task, "reopened", "COORDINATOR", how)
        else:
            task.update(status="closed", closed={"time": now(), "how": how, "was": task["status"]})
            note_history(task, "closed", "COORDINATOR", how)
        set_waiting(task)
        save_tasks(data)
    event("task_reopened" if reopen else "task_closed", role="COORDINATOR", task=task_id)
    return task


# --------------------------------------------------------------------------------------------- progress
def floor1(value: float) -> float:
    return math.floor(value * 10 + 1e-9) / 10            # nothing is rounded up


def recompute_progress(tasks=None) -> dict:
    """swarm/PROGRESS.json from the tasks: an item is `done` when every task linked to it is complete (stamped where
    a stamp is due, moved where it has files); phase % = items done / items; overall % = phases weighted."""
    path = SWARM / "PROGRESS.json"
    progress = read_json(path, None)
    if not isinstance(progress, dict) or "phases" not in progress:
        return {}
    tasks = load_tasks()["tasks"] if tasks is None else tasks
    by_item = {}
    for task in tasks:
        if task.get("item") and task["status"] != "closed":
            by_item.setdefault(task["item"], []).append(task)
    stamp = now()
    weight_sum = weighted = weighted_tasks = 0.0
    items_done = items_total = 0
    for phase in progress["phases"]:
        done_here, fractions = 0, 0.0
        for item in phase.get("items", []):
            linked = by_item.get(item.get("id"), [])
            complete = sum(1 for task in linked if task["status"] == "complete")
            if linked and complete == len(linked):
                state = "done"
            elif any(task["status"] == "failed" for task in linked):
                state = "failed"
            elif any(task["status"] != "todo" for task in linked):
                state = "doing"
            else:
                state = "todo"
            if item.get("state") != state:
                item["state"] = state
                item["changed"] = stamp
            item.update(tasks_total=len(linked), tasks_complete=complete, task_ids=[task["id"] for task in linked])
            done_here += state == "done"
            fractions += (complete / len(linked)) if linked else 0.0
        total = len(phase.get("items", []))
        phase.update(items_done=done_here, items_total=total,
                     percent=floor1(100.0 * done_here / total) if total else 0.0,
                     percent_tasks=floor1(100.0 * fractions / total) if total else 0.0)
        states = [item.get("state") for item in phase.get("items", [])]
        phase["status"] = ("done" if total and done_here == total else "failed" if "failed" in states
                           else "running" if any(state in ("doing", "done") for state in states) else "todo")
        weight = float(phase.get("weight", 1))
        weight_sum += weight
        weighted += weight * phase["percent"]
        weighted_tasks += weight * phase["percent_tasks"]
        items_done += done_here
        items_total += total
    progress.update(updated=stamp, items_done=items_done, items_total=items_total,
                    overall_percent=floor1(weighted / weight_sum) if weight_sum else 0.0,
                    overall_percent_tasks=floor1(weighted_tasks / weight_sum) if weight_sum else 0.0)
    write_json(path, progress)
    return progress


# --------------------------------------------------------------------------------------------- work copies
def walk_code(root: Path):
    """Every file of the code set under `root`, as posix paths relative to it (boards and binaries are not hashed)."""
    for top in CODE_SET:
        start = root / top
        if start.is_file():
            yield top
        elif start.is_dir():
            for folder, names, files in os.walk(start):
                names[:] = [name for name in names if name not in SKIP_DIRS
                            and not (Path(folder) == start and top == "bench" and name == "boards")]
                for name in files:
                    if not name.endswith((".pyc", ".exe", ".tmp")):
                        yield (Path(folder) / name).relative_to(root).as_posix()


def link_environment(copy_root: Path) -> bool:
    """`<copy>\\.venv` as a junction to the tree's .venv (the plugin's launcher takes the engine's Python from there).
    Nothing is copied. A copy is deleted with `workcopy --delete`, which takes the junction away first."""
    target, link = ROOT / ".venv", copy_root / ".venv"
    if os.name != "nt" or not target.is_dir() or link.exists():
        return False
    done_ = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True,
                           creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    return done_.returncode == 0


def delete_copy(role: str, name: str) -> dict:
    """Delete a work copy of one's own: every junction in it is unlinked first (never followed), then the folder goes."""
    role = role_name(role)
    copy_root = WORK / role / name
    if not (copy_root / ".base.json").is_file():
        raise Refused(f"{copy_root} is no work copy of this tool")
    unlinked = []
    for folder, names, _files in os.walk(copy_root):
        for entry in list(names):
            path = Path(folder) / entry
            if os.path.isjunction(path) or path.is_symlink():
                os.rmdir(path) if os.path.isjunction(path) else path.unlink()
                unlinked.append(str(path.relative_to(copy_root)))
                names.remove(entry)
    shutil.rmtree(copy_root)
    event("workcopy_delete", role=role, text=name)
    return {"deleted": str(copy_root), "junctions_unlinked": unlinked}


def workcopy(role: str, name: str = "tree", sync: bool = False, resolved=()) -> dict:
    role = role_name(role)
    copy_root = WORK / role / name
    report = {"copy": str(copy_root), "copied": 0, "updated": [], "conflicts": [], "kept_yours": 0}
    head = git("rev-parse", "--short", "HEAD")[1] if (ROOT / ".git").exists() else ""
    if not sync:
        if copy_root.exists():
            raise Refused(f"{copy_root} exists: `--sync` brings it up to the tree, or choose another --name")
        disk_room("a work copy (0.9 GB)", 2 * DISK_MIN_GB)
        for top in COPY_SET:
            source = ROOT / top
            if source.is_dir():
                shutil.copytree(source, copy_root / top, ignore=shutil.ignore_patterns(*SKIP_DIRS, "*.pyc"))
            elif source.is_file():
                copy_root.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, copy_root / top)
        # a move that landed WHILE the tree was copied left old bytes in the copy under the tree's new hashes (CHECKER-2,
        # 2026-12-08). A move holds the lock from its first file to its commit: under it the copy is made whole - what
        # differs from the tree is copied again - and the base is the hash of what the copy HOLDS.
        with locked():
            files = {}
            for relative in walk_code(ROOT):
                if sha256_of(copy_root / relative) != sha256_of(ROOT / relative):
                    (copy_root / relative).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(ROOT / relative, copy_root / relative)
                    report["copied_again"] = report.get("copied_again", 0) + 1
                files[relative] = sha256_of(copy_root / relative)
            for relative in set(walk_code(copy_root)) - set(files):        # ... and what the move took out of the tree goes
                with contextlib.suppress(OSError):
                    (copy_root / relative).unlink()
        report["copied"] = len(files)
        write_json(copy_root / ".base.json", {"made": now(), "commit": head, "role": role, "files": files})
        report["venv_linked"] = link_environment(copy_root)
        event("workcopy", role=role, text=name)
        return report
    base_file = copy_root / ".base.json"
    record = read_json(base_file, None)
    if not record:
        raise Refused(f"{copy_root} is no work copy of this tool (no .base.json)")
    base = record["files"]
    if link_environment(copy_root):
        report["venv_linked"] = True
    for top in DATA_SET:                                              # data: boards, bench rows, the judge's inputs, sources
        if not (ROOT / top).is_dir():
            continue
        for folder, names, files in os.walk(ROOT / top):
            names[:] = [name for name in names if name not in SKIP_DIRS]
            for name in files:
                source_file = Path(folder) / name
                relative = source_file.relative_to(ROOT)
                target = copy_root / relative
                if not target.exists():                               # new in the tree: brought into the copy
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source_file, target)
                    report["data_added"] = report.get("data_added", 0) + 1
                elif target.stat().st_size != source_file.stat().st_size:      # never overwritten: yours may be meant
                    report.setdefault("data_differs", []).append(relative.as_posix())
    with locked():        # a sync beside a move would read half of it: the tree is compared while no move is under way
        for relative in [Path(path).as_posix() for path in resolved]:
            base[relative] = sha256_of(ROOT / relative)                   # merged by hand: the tree's bytes are the base now
            with contextlib.suppress(OSError):
                (copy_root / (relative + ".tree")).unlink()
        for relative in sorted(set(walk_code(ROOT)) | set(base)):
            in_tree, mine, was = sha256_of(ROOT / relative), sha256_of(copy_root / relative), base.get(relative)
            if in_tree == was:
                report["kept_yours"] += mine != was
                continue
            if mine == was or mine == in_tree:                            # only the tree changed (or both the same way)
                if in_tree is None:
                    with contextlib.suppress(OSError):
                        (copy_root / relative).unlink()
                    base.pop(relative, None)
                else:
                    if mine != in_tree:
                        (copy_root / relative).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(ROOT / relative, copy_root / relative)
                    base[relative] = in_tree
                report["updated"].append(relative)
            else:                                                         # both changed: merged three ways by the tool (D-083)
                clean = None
                if in_tree is not None and mine is not None and was is not None:
                    base_bytes = bytes_by_hash(relative, was)
                    if base_bytes is not None:
                        code, merged_bytes = merge_three((copy_root / relative).read_bytes(), base_bytes,
                                                         (ROOT / relative).read_bytes())
                        if code == 0:
                            clean = merged_bytes
                if clean is not None:                                     # yours and the tree's, no conflict: yours is kept
                    shutil.copyfile(copy_root / relative, copy_root / (relative + ".before_sync"))     # ... beside it
                    (copy_root / relative).write_bytes(clean)
                    base[relative] = in_tree
                    report.setdefault("merged", []).append(relative)
                    continue
                if in_tree is not None:                                   # a real conflict: the builder merges by hand
                    shutil.copyfile(ROOT / relative, copy_root / (relative + ".tree"))
                report["conflicts"].append(relative)
        record.update(files=base, synced=now(), commit=head)
        write_json(base_file, record)
    event("workcopy_sync", role=role, text=name, files=len(report["updated"]) + len(report.get("merged", [])),
          conflicts=len(report["conflicts"]))
    return report


def export_tree(scratch: Path) -> int:
    """The working tree as a test may read it, COPIED under `scratch`: the code set and the data beside it (boards, the
    bench's inputs, the judge's inputs and floor, sources, docs) - what a work copy holds, about 0.5 GB, and no link
    anywhere (a link into the tree could be written or deleted through). Returns the number of top entries copied.
    Before 12-09 only the tops a record touched were exported, without any `boards` folder: a test that walks the tree
    (C-731's: every scene input against the folder it is copied from) failed there for want of the tree, not of the
    record."""
    copied = 0
    for top in COPY_SET:
        source = ROOT / top
        if source.is_dir():
            shutil.copytree(source, scratch / top, ignore=shutil.ignore_patterns(*SKIP_DIRS, "*.pyc"), dirs_exist_ok=True)
            copied += 1
        elif source.is_file():
            (scratch / top).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, scratch / top)
            copied += 1
    return copied


def unittest_counts(said: str) -> tuple:
    """(tests run, tests skipped) as `python -m unittest` says them at its end: `Ran N tests in ...`, `OK (skipped=M)`.
    (None, 0) where it said no `Ran N`."""
    ran = re.findall(r"(?m)^Ran (\d+) tests? in ", said or "")
    skipped = re.findall(r"skipped=(\d+)", (said or "").rsplit("\nRan ", 1)[-1])
    return (int(ran[-1]) if ran else None), (int(skipped[-1]) if skipped else 0)


def crosscheck(task_id: str, role: str, timeout_s: float = 900.0, stamp: bool = False) -> dict:
    """D-083 (4): a small record laid over a scratch export of the tree, and its tests run there: the test files its `done`
    text names on a line `TESTS: a.py b.py` AND the record's own new tests, whatever the line says. One document.
    `reader` says whether a second reader is needed (D-091, the owner's order no. 22: none where the record holds only
    data, text or a new test and its tests are green). Without `stamp` it stamps nothing - the reader stamps; with it the
    program's result IS the stamp where no reader is needed. GREEN is a module that ended with 0 and RAN a test (`Ran N`
    with N - skipped > 0); a red module is the program's fail; a module that ran nothing or did not end in time is neither
    - nothing is stamped and a reader looks (BUILDER-C's reading of 12-09)."""
    role = role_name(role)
    if timed_run():
        raise Refused("a timed run has the PC alone: a cross-check's tests are a job like any other")
    task = find_task(load_tasks(), task_id)
    if task["status"] != "done":
        raise Refused(f"{task_id} is {task['status']}: a record said done is cross-checked")
    if role == task.get("owner"):
        raise Refused("a cross-check is by a different agent")
    files = task.get("files") or []
    named = named_tests(task.get("result") or "")
    own_new = [entry["path"] for entry in files
               if TEST_NAME.search(entry["path"]) and entry.get("base") is None and not entry.get("delete")]
    tests = named + [path for path in own_new if path not in named]
    for entry in files:
        if not entry["delete"] and sha256_of(Path(task["source"]) / entry["path"]) != entry["sha256"]:
            raise Refused(f"{entry['path']} changed since `done` ({task['source']}): its builder says `done` again")
    scratch = WORK / role / "crosscheck" / task_id
    if scratch.exists():
        shutil.rmtree(scratch)
    report = {"task": task_id, "scratch": str(scratch), "laid": {}, "tests": {}, "ok": False,
              "engine_path": [entry["path"] for entry in files if ENGINE_FILE.match(entry["path"])]}
    if tests:                                                         # nothing to run: no half gigabyte is exported for it
        scratch.mkdir(parents=True, exist_ok=True)
        report["exported"] = export_tree(scratch)                     # the whole tree a test may read: no partial export
        for entry in files:
            target = scratch / entry["path"]
            if entry["delete"]:
                with contextlib.suppress(FileNotFoundError):
                    target.unlink()
                report["laid"][entry["path"]] = "deleted"
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path(task["source"]) / entry["path"], target)
            report["laid"][entry["path"]] = "the record's bytes"
    else:
        report["scratch"] = "none (no test to run: nothing was exported)"
        report["exported"] = 0
    red, unsure = [], []
    for test in tests:
        module = Path(test).with_suffix("").as_posix().replace("/", ".")
        try:
            done_ = subprocess.run([sys.executable, "-m", "unittest", module], cwd=str(scratch), capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
                                   timeout=timeout_s, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
            said = ((done_.stderr or "") + (done_.stdout or "")).strip()
            ran, skipped = unittest_counts(said)
            report["tests"][test] = {"exit": done_.returncode, "ran": ran, "skipped": skipped, "said": said.splitlines()[-4:]}
            if done_.returncode == 0 and (ran or 0) - skipped > 0:
                continue
            if done_.returncode == 0 or (ran == 0 and done_.returncode == 5):      # python 3.12: 5 where no test ran
                unsure.append(f"{test} ran no test ({ran or 0} run, {skipped} skipped)")
            else:
                red.append(test)
        except subprocess.TimeoutExpired:
            report["tests"][test] = {"exit": None, "ran": None, "skipped": 0, "said": [f"not ended within {timeout_s:.0f} s"]}
            unsure.append(f"{test} did not end within {timeout_s:.0f} s")
    green = bool(tests) and not red and not unsure
    report["ok"] = green
    if own_new and [path for path in own_new if path not in named]:
        report["own_new_tests"] = [path for path in own_new if path not in named]     # run though the line did not name them
    if not tests:
        report["why"] = "no line of the `done` text BEGINS with `TESTS:` and names a test file, and the record holds no new test"
    why_reader = reader_of(task, tests)
    report["reader"] = why_reader or "none: only data, text or a new test (the owner's order no. 22, D-091)"
    event("crosscheck", role=role, task=task_id, text="green" if green else "not green")
    if stamp and not why_reader:
        fresh = find_task(load_tasks(), task_id)
        if ((fresh["status"], fresh.get("finished_at"), fresh.get("files"), fresh.get("result"))
                != ("done", task.get("finished_at"), files, task.get("result"))):
            raise Refused(f"{task_id} changed while its tests ran: nothing is stamped - run the cross-check again")
        kinds = {"text": 0, "new test": 0, "data": 0}
        for entry in files:
            kinds["text" if TEXT_FILE.search(entry["path"]) else "new test" if TEST_FILE.search(entry["path"]) else "data"] += 1
        held = ", ".join(f"{count} {kind}" for kind, count in kinds.items() if count)
        counted = ", ".join(f"{test} (Ran {said['ran']}, skipped {said['skipped']})" for test, said in report["tests"].items())
        if red:
            told = "; ".join(f"{test}: exit {report['tests'][test]['exit']} - {' | '.join(report['tests'][test]['said'][-2:])[:200]}"
                             for test in red)
            verify(task_id, role, "fail", f"THE PROGRAM (D-091, no reader): the record's tests are NOT green over a scratch "
                   f"export of the tree - {told}")
            report["stamped"] = "fail"
        elif unsure:                                                 # nothing red, but not every module ran a test: no stamp
            report["stamped"] = ""
            report["not_stamped"] = ("a reader looks - nothing is red, but " + "; ".join(unsure)
                                     + ": the program stamps only where every module RAN a test and ended")
        else:                                                        # green - or text alone, which has nothing to run
            verify(task_id, role, "pass", f"NO SECOND READER (the owner's order no. 22, D-091): the record holds only "
                   f"data, text or a new test ({len(files)} files: {held}) and the program ran "
                   + (f"{counted} green over a scratch export of the tree." if tests else
                      "nothing - text alone has no test, and no test of the tree names these texts."))
            report["stamped"] = "pass"
    elif stamp:
        report["stamped"] = ""
        report["not_stamped"] = f"a reader is needed: {why_reader}"
    if tests and not red:                                            # half a gigabyte a record: kept only where a test is red
        shutil.rmtree(scratch, ignore_errors=True)
        report["scratch"] = "removed (no test was red)"
    return report


# --------------------------------------------------------------------------------------------- jobs
def load_jobs() -> dict:
    data = read_json(SWARM / "JOBS.json", None)
    if not isinstance(data, dict):
        data = {}
    data.setdefault("schema", 2)
    data.setdefault("jobs", {})
    data.setdefault("ended", [])
    return data


def alive(pid: int) -> bool:
    """Is OUR OWN recorded process still there? (asked of Windows for this one pid; no process is listed)"""
    if not pid:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    kernel = ctypes.windll.kernel32
    handle = kernel.OpenProcess(0x1000, False, int(pid))              # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = ctypes.c_ulong()
    kernel.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel.CloseHandle(handle)
    return code.value == 259                                          # STILL_ACTIVE


def last_progress(log: str) -> str:
    try:
        with open(log, "rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - 20000))
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    found = re.findall(r"(?m)^PROGRESS\s+(\d+\s*/\s*\d+[^\r\n]*)", tail)
    return found[-1].strip() if found else ""


def reap_jobs(data: dict) -> list:
    """Jobs whose runner is gone without an END line are LOST (never: ended)."""
    lost = []
    for job_id, job in list(data["jobs"].items()):
        if age_s(job.get("started", "")) > 20 and not alive(job.get("runner_pid", 0)):
            job.update(ended=now(), why="LOST: its runner is gone and wrote no END line", exit=None)
            data["ended"].append(data["jobs"].pop(job_id))
            lost.append(job_id)
    data["ended"] = data["ended"][-ENDED_KEPT:]
    return lost


DISK_MIN_GB = float(os.environ.get("PCBX_SWARM_DISK_MIN_GB") or 3.0)     # (a test sets it: a test's disk is not full)
JOBS_AT_ONCE = int(os.environ.get("PCBX_SWARM_JOBS_AT_ONCE") or 8)       # jobs at once in all (the owner's order no. 37)
JOBS_A_ROLE, JOBS_A_CHECKER = 2, 3                                       # ... of one role; of a checker


def disk_room(what: str, need_gb: float) -> None:
    """REFUSED where the working drive is nearly full: on 2026-12-10 it stood at zero free for twenty minutes, and jobs
    came out red - a project that could not be copied, a board that was not written - by the disk, not by their code."""
    try:
        free = shutil.disk_usage(str(ROOT)).free / 2 ** 30
    except OSError:
        return
    if free < need_gb:
        raise Refused(f"the disk has {free:.1f} GB free (under {need_gb:g}): {what} into a full disk comes out wrong by the "
                      f"disk, not by its code. Delete the copies of records that are in the tree (`workcopy <ROLE> --name N "
                      f"--delete`) and the scratch runs whose figures are written down, then start it again.")


def start_job(role: str, name: str, command: list, task: str = "", expect_min: float = 0.0, limit_min: float = 0.0,
              cwd: str = "", log: str = "", timed: bool = False, env=()) -> dict:
    role = role_name(role)
    if not command:
        raise Refused("no command behind `--`")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,60}", name):
        raise Refused("a job's name is letters, digits, _ . - (60 at most)")
    if stop_reason():
        raise Refused(f"swarm/STOP.txt stands ({stop_reason()[:120]}): no job starts; write your handover and stop")
    disk_room("a job", DISK_MIN_GB)
    if not timed:                 # the owner's order no. 37 (2026-12-10): more jobs at once finish LATER - 22 at once did
        running = [other for other in load_jobs().get("jobs", {}).values()       # four jobs' worth on the 12 threads
                   if not other.get("ended") and not other.get("timed")]
        own = sum(1 for other in running if other.get("owner") == role)
        most = JOBS_A_CHECKER if role in CHECKERS else JOBS_A_ROLE
        if len(running) >= JOBS_AT_ONCE or own >= most:
            raise Refused(f"{len(running)} jobs run ({own} of them yours): {JOBS_AT_ONCE} at once in all, {most} for you - more at "
                          f"once finish later on this PC's 12 threads. Start it when one ends; chain test modules into ONE job.")
    going = timed_run()
    if going and not (timed and going.get("by") == role):
        raise Refused(f"a TIMED RUN has the PC alone: {going.get('label')} (by {going.get('by')}, since "
                      f"{str(going.get('started'))[11:16]}, expected end {str(going.get('expected_end'))[11:16] or '?'}). "
                      f"Write code meanwhile, start no jobs.")
    slot = asked_slot()
    if slot and not (timed and slot.get("by") == role) and slot["begins_in_s"] <= SLOT_NOTICE_S:
        fits = expect_min > 0 and expect_min * 60 <= slot["begins_in_s"] - 60
        if not fits:
            raise Refused(f"a QUIET SLOT begins at {str(slot.get('at'))[11:16]} ({slot.get('label')}, by {slot.get('by')}, "
                          f"{slot.get('minutes', 15)} minutes at most): start your job after it - or now with an --expect-min "
                          f"that ends a minute before the slot.")
    job_id = f"{role}_{name}_{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    folder = WORK / role / "jobs" / job_id
    folder.mkdir(parents=True, exist_ok=True)
    job = {"job": job_id, "owner": role, "name": name, "task": task, "command": command,
           "cwd": str(Path(cwd).resolve()) if cwd else str(ROOT), "log": str(Path(log).resolve()) if log else str(folder / "log.txt"),
           "folder": str(folder), "started": now(), "expect_s": round(expect_min * 60), "limit_s": round(limit_min * 60),
           "expected_end": datetime.fromtimestamp(time.time() + expect_min * 60).astimezone().replace(microsecond=0).isoformat()
           if expect_min else "", "timed": bool(timed), "env": dict(pair.split("=", 1) for pair in env)}
    write_json(folder / "job.json", job)
    arguments = [sys.executable, str(Path(__file__).resolve()), "_run", str(folder / "job.json")]
    environment = dict(os.environ)            # nothing of the swarm's own folders is handed down to a job (2026-12-07 01:08:
    runner = None                             # a test run as a job wrote three messages into the real inboxes)
    for flags in (NO_WINDOW | NEW_GROUP | BREAKAWAY, NO_WINDOW | NEW_GROUP):
        try:
            runner = subprocess.Popen(arguments, cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True, env=environment)
            break
        except OSError:
            continue
    if runner is None:
        raise Refused("the job's runner could not be started")
    job["runner_pid"] = runner.pid
    with locked():
        data = load_jobs()
        reap_jobs(data)
        data["jobs"][job_id] = job
        data["updated"] = now()
        write_json(SWARM / "JOBS.json", data)
    event("job_start", role=role, job=job_id, task=task, expect_s=job["expect_s"], timed=timed or None)
    return job


def run_job(job_file: str) -> int:
    """The runner (a hidden process of its own): starts the command hidden, holds its whole tree in a Windows job so
    that it can be ended as one, writes START and END into the log and the END into swarm/JOBS.json."""
    job_path = Path(job_file)
    job = read_json(job_path, None)
    if not job:
        return 2
    log_path = Path(job["log"])
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    environment = dict(os.environ)
    environment.update(PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    environment.update(job.get("env") or {})         # a job's own value wins - a name that stood on both sides lost the job
    environment["PCBX_JOB_ID"] = job["job"]            # ... but its id is the runner's, always
    handle = kernel = None
    why, code = "ended by itself", None
    with open(log_path, "ab") as log:
        log.write(f"=== START {job['job']} {now()} | {subprocess.list2cmdline(job['command'])} ===\n".encode("utf-8"))
        log.flush()
        try:
            process = subprocess.Popen(job["command"], cwd=job["cwd"], stdin=subprocess.DEVNULL, stdout=log,
                                       stderr=subprocess.STDOUT, creationflags=NO_WINDOW, env=environment)
        except OSError as error:
            process = None
            why, code = f"could not start: {error}", 127
        if process is not None:
            if os.name == "nt":
                with contextlib.suppress(Exception):
                    import ctypes
                    kernel = ctypes.windll.kernel32
                    kernel.CreateJobObjectW.restype = ctypes.c_void_p
                    kernel.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
                    kernel.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                    handle = kernel.CreateJobObjectW(None, None)
                    if handle and not kernel.AssignProcessToJobObject(handle, int(process._handle)):
                        handle = None
            with locked():
                data = load_jobs()
                if job["job"] in data["jobs"]:
                    data["jobs"][job["job"]].update(pid=process.pid, runner_pid=os.getpid())
                    write_json(SWARM / "JOBS.json", data)
            request = Path(job["folder"]) / "END_REQUEST.txt"
            while True:
                try:
                    code = process.wait(timeout=3)
                    break
                except subprocess.TimeoutExpired:
                    pass
                asked = request.read_text(encoding="utf-8").strip() if request.exists() else ""
                over = job.get("limit_s") and time.time() - started > job["limit_s"]
                if asked or over:
                    why = f"ended on request: {asked}" if asked else f"ended at its own limit of {job['limit_s']} s"
                    if handle:
                        kernel.TerminateJobObject(handle, 1)
                    else:
                        process.kill()
                    code = process.wait()
                    break
        seconds = round(time.time() - started, 1)
        log.write(f"=== END {job['job']} {now()} | exit {code} | {seconds} s | {why} ===\n".encode("utf-8"))
    with locked():
        data = load_jobs()
        entry = data["jobs"].pop(job["job"], dict(job))
        entry.update(ended=now(), exit=code, seconds=seconds, why=why, progress=last_progress(job["log"]))
        data["ended"] = (data["ended"] + [entry])[-ENDED_KEPT:]
        data["updated"] = now()
        write_json(SWARM / "JOBS.json", data)
    event("job_end", role=job["owner"], job=job["job"], task=job.get("task"), exit=code, seconds=seconds,
          expect_s=job.get("expect_s"), text=why if why != "ended by itself" else None)
    return 0


def end_job(job_id: str, role: str, why: str) -> None:
    role = role_name(role)
    data = load_jobs()
    job = data["jobs"].get(job_id)
    if not job:
        raise Refused(f"no running job {job_id}")
    if job["owner"] != role:
        raise Refused(f"{job_id} is {job['owner']}'s job: a chat ends only what it started")
    with open(Path(job["folder"]) / "END_REQUEST.txt", "w", encoding="utf-8") as handle:
        handle.write(f"{role}: {why}")
    event("job_end_asked", role=role, job=job_id, text=why)


def slot_ask(role: str, label: str, at: str = "", minutes: float = 15.0) -> dict:
    """A quiet slot is asked: the next full hour that is SLOT_NOTICE_S ahead, or `at` HH:MM (today, else tomorrow)."""
    role = role_name(role)
    if role not in (BENCH_ROLE, "COORDINATOR"):
        raise Refused(f"quiet slots are the {BENCH_ROLE}'s (the benchmark is one queue)")
    if stop_reason():
        raise Refused("swarm/STOP.txt stands")
    present = datetime.now().astimezone().replace(microsecond=0)
    if at:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
            raise Refused("--at is HH:MM")
        when = present.replace(hour=int(at[:2]), minute=int(at[3:]), second=0)
        if when <= present:
            when = datetime.fromtimestamp(when.timestamp() + 86400).astimezone()
    else:
        when = datetime.fromtimestamp(present.replace(minute=0, second=0).timestamp() + 3600).astimezone()   # the LOCAL full hour
        if (when - present).total_seconds() < SLOT_NOTICE_S:
            when = datetime.fromtimestamp(when.timestamp() + 3600).astimezone()
    with locked():
        if timed_run():
            raise Refused(f"a timed run is on already: {timed_run().get('label')}")
        if asked_slot():
            raise Refused(f"a slot is asked already for {str(asked_slot().get('at'))[11:16]}: {asked_slot().get('label')}")
        entry = {"label": label, "by": role, "asked": now(), "at": when.isoformat(), "minutes": minutes}
        write_json(SWARM / "SLOT.json", entry)
    event("slot_asked", role=role, text=label, expect_s=round(minutes * 60))
    send("ALL", role, f"{role} to ALL - QUIET SLOT at {entry['at'][11:16]} ({minutes:.0f} minutes at most): {label}. From "
                      f"ten minutes before it no new job starts (a job whose --expect-min ends a minute before the slot "
                      f"may); let your running jobs end by then.")
    return entry


def slot_drop(role: str, why: str) -> dict:
    role = role_name(role)
    with locked():
        slot = asked_slot()
        if not slot:
            raise Refused("no slot is asked")
        if role not in (slot.get("by"), "COORDINATOR"):
            raise Refused(f"the slot is {slot.get('by')}'s")
        (SWARM / "SLOT.json").unlink()
    event("slot_dropped", role=role, text=why)
    send("ALL", role, f"{role} to ALL - THE QUIET SLOT of {str(slot.get('at'))[11:16]} IS GIVEN UP: {why}. Jobs start again.")
    return slot


def run_start(role: str, label: str, expect_min: float = 0.0, snapshot: bool = False, anyway: bool = False) -> dict:
    role = role_name(role)
    if role not in (BENCH_ROLE, "COORDINATOR"):
        raise Refused(f"timed benchmark runs are the {BENCH_ROLE}'s: ask with bench-request")
    if stop_reason():
        raise Refused("swarm/STOP.txt stands")
    with locked():
        if timed_run():
            raise Refused(f"a timed run is on already: {timed_run().get('label')}")
        data = load_jobs()
        reap_jobs(data)
        others = [job_id for job_id, job in data["jobs"].items() if not job.get("timed")]
        if others and not anyway:
            raise Refused("the PC is not alone - these jobs still run: " + ", ".join(others)
                          + ". Wait for their END lines (or `--anyway` when they are light and yours).")
        entry = {"label": label, "by": role, "started": now(), "expect_s": round(expect_min * 60), "snapshot": bool(snapshot),
                 "expected_end": datetime.fromtimestamp(time.time() + expect_min * 60).astimezone().replace(microsecond=0).isoformat()
                 if expect_min else ""}
        write_json(SWARM / "RUNNING.json", entry)
        with contextlib.suppress(OSError):                    # an asked slot has begun (or a longer run took its place)
            (SWARM / "SLOT.json").unlink()
    event("run_start", role=role, text=label, expect_s=entry["expect_s"])
    send("ALL", role, f"{role} to ALL - TIMED RUN STARTED: {label}"
                      + (f", expected end {entry['expected_end'][11:16]}" if entry["expected_end"] else "")
                      + ". The PC is its alone until 'TIMED RUN ENDED': write code, start no jobs."
                      + (" It runs a snapshot: moves into the tree are allowed." if snapshot else " No move into the tree."))
    return entry


def run_end(role: str, note: str = "") -> dict:
    role = role_name(role)
    with locked():
        going = timed_run()
        if not going:
            raise Refused("no timed run is on")
        if role not in (going.get("by"), "COORDINATOR"):
            raise Refused(f"the run is {going.get('by')}'s")
        (SWARM / "RUNNING.json").unlink()
    event("run_end", role=role, text=going.get("label"), seconds=round(age_s(going.get("started", ""))),
          expect_s=going.get("expect_s"))
    send("ALL", role, f"{role} to ALL - TIMED RUN ENDED: {going.get('label')} (started {str(going.get('started'))[11:16]})."
                      + (f" {note}" if note else "") + " The PC is free again.")
    retry_moves()                                                     # D-083: what was stamped during the run moves now
    return going


# --------------------------------------------------------------------------------------------- the benchmark queue
def bench_request(role: str, label: str, what: str, scope: str = "quick", boards: str = "") -> str:
    role = role_name(role)
    with locked():
        data = read_json(SWARM / "BENCH_QUEUE.json", {"schema": 1, "requests": []})
        number = 1 + max([int(request["id"].split("-")[1]) for request in data["requests"]] or [0])
        request = {"id": f"BQ-{number:03d}", "requested_by": role, "time": now(), "label": label, "what": what,
                   "scope": scope, "boards": [board for board in boards.split(",") if board], "status": "queued",
                   "started": "", "finished": "", "result": "", "total_score": None}
        data["requests"].append(request)
        write_json(SWARM / "BENCH_QUEUE.json", data)
    event("bench_request", role=role, text=label)
    return request["id"]


def bench_next():
    with locked():
        data = read_json(SWARM / "BENCH_QUEUE.json", {"schema": 1, "requests": []})
        for request in data["requests"]:
            if request["status"] == "running":
                return {"busy": request["id"]}
        for request in data["requests"]:
            if request["status"] == "queued":
                request.update(status="running", started=now())
                write_json(SWARM / "BENCH_QUEUE.json", data)
                return request
    return None


def bench_finish(request_id: str, status: str, result: str, score=None) -> None:
    with locked():
        data = read_json(SWARM / "BENCH_QUEUE.json", {"schema": 1, "requests": []})
        for request in data["requests"]:
            if request["id"] == request_id:
                request.update(status=status, finished=now(), result=result, total_score=score)
        write_json(SWARM / "BENCH_QUEUE.json", data)
    event("bench_finish", role=BENCH_ROLE, text=f"{request_id} {status}")


# --------------------------------------------------------------------------------------------- views
def task_line(task: dict) -> str:
    waiting = task.get("waiting") or {}
    wait = f" | waits for {waiting['for']} ({waiting.get('what')}) since {wait_text(waiting['since'])}" if waiting else ""
    if waiting.get("what") == "verification" and waiting.get("for") in (SHARED,) + CHECKERS:
        held = task.get("verifying") or {}
        wait += f" - TAKEN by {held.get('by')} {str(held.get('since'))[11:16]}" if held else " - FREE"
    if task.get("hold"):
        wait += f" | HELD by the coordinator: {str((task.get('hold') or {}).get('why'))[:80]}"
    elif task.get("move_waits") and task.get("status") == "verified":
        wait += f" | not moved by the tool: {str(task['move_waits'].get('why'))[:110]}"
    later = task.get("switch_waits") or {}
    if later:
        wait += f" | its switch {later.get('switch')} is off and waits for its rows since {wait_text(later.get('since', ''))}"
    return (f"{task['id']:7} {task['status']:9} {task['role']:11} {task.get('phase', ''):6} {task.get('kind', ''):6} "
            f"{task.get('size', ''):2} {task.get('stakes', ''):7} {task['title'][:78]}{wait}")


def verdict_waits(tasks: list, hours: float = 24.0) -> list:
    """The minutes every verdict of the last `hours` took, counted from the `done` it answers (D-080)."""
    minutes = []
    for task in tasks:
        said = ""
        for entry in task.get("history") or []:
            what = str(entry.get("event", ""))
            if what == "done":
                said = entry.get("time", "")
            elif what.startswith("verified") and said:
                waited = waited_s(said, entry.get("time", ""))                 # the pauses are no wait
                if age_s(entry.get("time", "")) <= hours * 3600 and waited == waited and waited != float("inf"):
                    minutes.append(max(0.0, waited / 60.0))
                said = ""
    return sorted(minutes)


def status_text() -> str:
    lines = []
    if stop_reason():
        lines.append(f"*** STOP.txt STANDS: {stop_reason()[:200]} - write your handover and stop ***")
    going = timed_run()
    if going:
        lines.append(f"*** TIMED RUN: {going.get('label')} by {going.get('by')} since {str(going.get('started'))[11:16]}"
                     f" (expected end {str(going.get('expected_end'))[11:16] or '?'}) - the PC is its alone: no jobs ***")
    slot = asked_slot()
    if slot:
        lines.append(f"*** QUIET SLOT asked for {str(slot.get('at'))[11:16]} by {slot.get('by')} ({slot.get('minutes', 15):.0f} min at "
                     f"most): {slot.get('label')} - no new job from ten minutes before it ***")
    beats = read_json(SWARM / "HEARTBEAT.json", {})
    lines.append(f"clock {now()[11:19]}")
    for role in ROLES:
        beat = beats.get(role) or {}
        waits = f" for {beat['waits_for']}" if beat.get("waits_for") else ""
        lines.append(f"  {role:11} {beat.get('state', '-'):8}{waits:16} beat {age_text(beat.get('time', '')):>7} ago | "
                     f"{str(beat.get('task', 'no heartbeat yet'))[:90]}")
    data = load_jobs()
    lines.append(f"jobs running: {len(data['jobs'])}")
    for job_id, job in data["jobs"].items():
        lines.append(f"  {job_id} since {age_text(job['started'])}"
                     + (f", expected end {job['expected_end'][11:16]}" if job.get("expected_end") else "")
                     + (f" | {last_progress(job['log'])}" if last_progress(job["log"]) else ""))
    tasks = load_tasks()["tasks"]
    counts = {}
    for task in tasks:
        counts[task["status"]] = counts.get(task["status"], 0) + 1
    lines.append("tasks: " + (", ".join(f"{count} {status}" for status, count in sorted(counts.items())) or "none"))
    queue = sorted((task for task in tasks if task.get("waiting")), key=lambda task: task["waiting"]["since"])
    late = [task for task in queue if task["waiting"].get("what") == "verification"
            and waited_s(task["waiting"]["since"]) > WAIT_LIMIT_S]
    if late:
        lines.append("*** OVER 1.5 h FOR A VERDICT (D-080): " + ", ".join(
            f"{task['id']} ({task['waiting']['for']}, {wait_text(task['waiting']['since'])})" for task in late) + " ***")
    checkers_queue = verification_queue({"tasks": tasks})
    if checkers_queue:
        lines.append("THE VERIFICATION QUEUE - one, oldest first; a checker with nothing of its own to run takes the oldest "
                     "(`take <ROLE>`): " + ", ".join(
                         f"{task['id']} {(task.get('verifying') or {}).get('by') or 'FREE'} {wait_text(task['waiting']['since'])}"
                         for task in checkers_queue))
    if queue:
        lines.append("waiting (oldest first):")
        lines.extend("  " + task_line(task) for task in queue[:25])
    switches = sorted((task for task in tasks if task.get("switch_waits")), key=lambda task: task["switch_waits"].get("since", ""))
    if switches:
        lines.append("switches that are off in the tree and wait for their rows (D-080, part 2 - `keep`):")
        lines.extend(f"  {task['id']:7} {task['switch_waits'].get('switch')} since {wait_text(task['switch_waits'].get('since', ''))}"
                     f" ({task['switch_waits'].get('checker')}) - {str(task['switch_waits'].get('for'))[:110]}" for task in switches)
    minutes = verdict_waits(tasks)
    if minutes:
        middle = minutes[len(minutes) // 2] if len(minutes) % 2 else (minutes[len(minutes) // 2 - 1] + minutes[len(minutes) // 2]) / 2
        lines.append(f"verdicts of the last 24 h: {len(minutes)}, median wait {middle:.0f} min, longest {minutes[-1] / 60:.1f} h, "
                     f"over 1.5 h: {sum(1 for value in minutes if value * 60 > WAIT_LIMIT_S)}")
    progress = read_json(SWARM / "PROGRESS.json", {})
    if progress:
        lines.append(f"progress: {progress.get('overall_percent', 0)} % of the items ("
                     + ", ".join(f"{phase['id']} {phase.get('percent', 0)}" for phase in progress.get("phases", [])) + ")")
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------- the command line
def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(Exception):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if argv[:1] == ["_run"]:
        return run_job(argv[1])
    if IN_A_WORK_COPY and not os.environ.get("PCBX_SWARM_ROOT") and not os.environ.get("PCBX_SWARM_DIR"):
        print(f"NOTE: this is the tool of a work copy - it acts on {SWARM}, NOT on the swarm's files. "
              f"The swarm's tool is tools\\swarm.py of the tree.", file=sys.stderr)
    command_tail = []
    if "--" in argv:
        split = argv.index("--")
        argv, command_tail = argv[:split], argv[split + 1:]
    parser = argparse.ArgumentParser(prog="swarm.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(command_name, *positional, **options):
        entry = sub.add_parser(command_name)
        for word in positional:
            if word.endswith("?"):
                entry.add_argument(word.rstrip("?"), nargs="?", default="")
            else:
                entry.add_argument(word)
        for flag, kind in options.items():
            flag_name = "--" + flag.replace("_", "-")
            if kind is bool:
                entry.add_argument(flag_name, action="store_true")
            elif kind is list:
                entry.add_argument(flag_name, nargs="*", default=[])
            else:
                entry.add_argument(flag_name, type=kind, default=kind())
        return entry

    add("status")
    add("heartbeat", "role", "text", state=str, task=str, waits_for=str, progress=str, eta=str, new_chat=bool,
        ask_refresh=bool, runner=bool)
    add("send", "to", "sender", "text")
    add("inbox", "role", all=bool, peek=bool)
    add("wait", "role", seconds=float, **{"for": str})
    add("tasks", role=str, status=str, phase=str, unverified=bool, id=str)
    add("add", "id", "role", "title", phase=str, item=str, kind=str, size=str, stakes=str, accept=str, depends=str,
        switch=str, by=str)
    add("claim", "id", "role")
    add("done", "id", "role", "result", files=list, delete=list, switch=str, built_on=str, **{"from": str})
    add("verify", "id", "role", "verdict", "measured", evidence=list, switch_later=str)
    add("move", "id", "role", dry=bool, tests=str, merged_into=str)
    add("hold", "id", "why?", off=bool)
    add("crosscheck", "id", "role", stamp=bool)
    add("keep", "id", "role", "verdict", "measured")
    add("take", "role", "id?")
    add("give-back", "id", "role", "why")
    add("release", "id", "role", "why")
    add("close", "id", "how")
    add("reopen", "id", "why")
    add("workcopy", "role", name=str, sync=bool, resolved=list, delete=bool)
    add("job", "role", "name", task=str, expect_min=float, limit_min=float, cwd=str, log=str, timed=bool, env=list)
    add("jobs", role=str, all=bool)
    add("job-end", "job", "role", "why")
    add("run-start", "role", "label", expect_min=float, snapshot=bool, anyway=bool)
    add("run-end", "role", "note?")
    add("slot-ask", "role", "label", at=str, minutes=float)
    add("slot-drop", "role", "why")
    add("bench-request", "role", "label", "what", scope=str, boards=str)
    add("bench-next", "role?")
    add("bench-finish", "id", "status", "result", score=str)
    add("progress")
    add("stop", "why", end_jobs=bool)
    add("resume")
    args = parser.parse_args(argv)
    name = args.command

    if name == "status":
        print(status_text())
    elif name == "heartbeat":
        entry = heartbeat(args.role, args.text, args.state or "working", args.task, args.waits_for, args.progress, args.eta,
                          args.new_chat, args.ask_refresh, args.runner)
        if not args.runner:
            extra = []
            if stop_reason():
                extra.append(f"*** STOP.txt STANDS ({stop_reason()[:120]}): write your handover and stop ***")
            if timed_run():
                extra.append(f"timed run on: {timed_run().get('label')} - no jobs")
            if entry["role"] in CHECKERS:                              # the owner's order no. 19: the oldest free one is said
                with contextlib.suppress(Exception):
                    free = free_for(load_tasks(), entry["role"])
                    if free:
                        extra.append(f"VERIFY: {len(free)} free in the shared queue, the oldest {free[0]['id']} since "
                                     f"{str(free[0]['waiting'].get('since'))[11:16]} - with nothing of your own to run, take it "
                                     f"before you start: take {entry['role']}")
            waiting = unread(args.role, mark=False)
            if waiting:
                extra.append(f"UNREAD in your inbox: {waiting.count(chr(10) + '## ') + waiting.startswith('## ')} message(s)")
            print(f"beat {entry['time'][11:19]} {entry['role']} {entry['state']}" + ("".join("\n" + line for line in extra)))
    elif name == "send":
        print("sent to " + ", ".join(send(args.to, args.sender, args.text)))
    elif name == "inbox":
        text = unread(args.role, everything=args.all, mark=not args.peek)
        print(text or "(nothing unread)")
    elif name == "wait":
        news = wait(args.role, args.seconds or 240.0, getattr(args, "for"))
        print("\n".join(news) if news else f"(nothing new for {args.role} - {now()[11:19]})")
    elif name == "tasks":
        tasks = load_tasks()["tasks"]
        if args.id:
            print(json.dumps(find_task({"tasks": tasks}, args.id), indent=1, ensure_ascii=False))
            return 0
        chosen = [task for task in tasks
                  if (not args.role or task["role"] == args.role.upper()) and (not args.status or task["status"] == args.status)
                  and (not args.phase or task.get("phase") == args.phase)
                  and (not args.unverified or task["status"] in ("done", "failed", "verified"))]
        print("\n".join(task_line(task) for task in chosen) or "(none)")
    elif name == "add":
        add_task(args.id, args.role, args.title, args.phase, args.item, args.kind or "build", args.size or "M",
                 args.stakes or "feature", args.accept, args.depends, args.switch, args.by or "COORDINATOR")
        print(f"added {args.id}")
    elif name == "claim":
        claimed = claim(args.id, args.role)
        print(task_line(claimed))
        on_own = (claimed.get("history") or [{}])[-1].get("text", "")
        if on_own:
            print(f"CLAIMED {on_own}. Develop it from that record's bytes; if that record changes, yours follows it.")
    elif name == "done":
        said_done = done(args.id, args.role, args.result, getattr(args, "from"), args.files, args.delete, args.switch,
                         args.built_on)
        print(task_line(said_done))
        if args.files or args.delete:                                # rule 2.12: said at once, not found out at the stamp
            there, named, _says_none = tests_line(args.result)
            if there:                                                # what the program READ, said back: a dropped word is seen
                print(f"TESTS read: {len(named)} file(s): {', '.join(named)}" if named else "TESTS read: none")
            else:
                print("NOTE: no line of this text BEGINS with `TESTS:` - no program finds a test in it (rule 2.12, D-091). "
                      "Say `done` again with a line `TESTS: tests/test_a.py ...` (or `TESTS: none`): with the same bytes the "
                      "record keeps its place in the queue.")
            if not ROWS_LINE.search(args.result):
                print("NOTE: no line of this text BEGINS with `ROWS:` (rule 2.12): `ROWS: a.route, b.place` or `ROWS: none`.")
            if (said_done.get("history") or [{}])[-1].get("event") == SAME_BYTES:
                print("THE SAME BYTES said again (another text or base): the record keeps its place in the queue and its checker.")
    elif name == "verify":
        print(task_line(verify(args.id, args.role, args.verdict, args.measured, args.evidence, args.switch_later)))
    elif name == "move":
        print(task_line(move(args.id, args.role, args.dry, False, args.tests, args.merged_into)))
    elif name == "hold":
        print(task_line(hold(args.id, args.why, args.off)))
    elif name == "crosscheck":
        print(json.dumps(crosscheck(args.id, args.role, stamp=args.stamp), indent=1, ensure_ascii=False))
    elif name == "keep":
        print(task_line(keep(args.id, args.role, args.verdict, args.measured)))
    elif name == "take":
        taken, note = take(args.role, args.id)
        print(task_line(taken) + (f"\nNOTE: {note}" if note else ""))
    elif name == "give-back":
        print(task_line(give_back(args.id, args.role, args.why)))
    elif name == "release":
        print(task_line(release(args.id, args.role, args.why)))
    elif name == "close":
        print(task_line(close(args.id, args.how)))
    elif name == "reopen":
        print(task_line(close(args.id, args.why, reopen=True)))
    elif name == "workcopy":
        if args.delete:
            print(json.dumps(delete_copy(args.role, args.name or "tree"), indent=1))
        else:
            print(json.dumps(workcopy(args.role, args.name or "tree", args.sync, args.resolved), indent=1))
    elif name == "job":
        job = start_job(args.role, args.name, command_tail, args.task, args.expect_min, args.limit_min, args.cwd, args.log,
                        args.timed, args.env)
        print(f"started hidden: {job['job']}\nlog: {job['log']}")
    elif name == "jobs":
        with locked():
            data = load_jobs()
            lost = reap_jobs(data)
            if lost:
                write_json(SWARM / "JOBS.json", data)
        for job_id, job in data["jobs"].items():
            if not args.role or job["owner"] == args.role.upper():
                print(f"RUNNING {job_id} since {age_text(job['started'])}"
                      + (f", expected end {job['expected_end'][11:16]}" if job.get("expected_end") else "")
                      + f" | {last_progress(job['log']) or 'no PROGRESS line'} | log {job['log']}")
        for job in data["ended"][-(40 if args.all else 8):]:
            if not args.role or job["owner"] == args.role.upper():
                print(f"ended   {job['job']} exit {job.get('exit')} after {job.get('seconds', '?')} s | {job.get('why')}")
        if not data["jobs"]:
            print("(no job is running)")
    elif name == "job-end":
        end_job(args.job, args.role, args.why)
        print(f"asked {args.job} to end; its END line follows in its log")
    elif name == "run-start":
        entry = run_start(args.role, args.label, args.expect_min, args.snapshot, args.anyway)
        print(f"timed run started {entry['started'][11:19]}: every role is told")
    elif name == "run-end":
        going = run_end(args.role, args.note)
        print(f"timed run ended: {going.get('label')}")
    elif name == "slot-ask":
        entry = slot_ask(args.role, args.label, args.at, args.minutes or 15.0)
        print(f"quiet slot asked for {entry['at'][11:16]}: every role is told")
    elif name == "slot-drop":
        slot_drop(args.role, args.why)
        print("the slot is given up: every role is told")
    elif name == "bench-request":
        print(bench_request(args.role, args.label, args.what, args.scope or "quick", args.boards))
    elif name == "bench-next":
        print(json.dumps(bench_next()))
    elif name == "bench-finish":
        bench_finish(args.id, args.status, args.result, float(args.score) if args.score else None)
    elif name == "progress":
        progress = recompute_progress()
        print(f"overall {progress.get('overall_percent')} % ({progress.get('items_done')}/{progress.get('items_total')} items)")
    elif name == "stop":
        with open(SWARM / "STOP.txt", "w", encoding="utf-8", newline="\n") as handle:
            handle.write(f"{now()} COORDINATOR: {args.why}\n")
        event("stop", role="COORDINATOR", text=args.why)
        send("ALL", "COORDINATOR", f"COORDINATOR to ALL - STOP ({args.why}). Finish the step you are in, start nothing, write "
                                   f"your handover at the top of your STATE file, send a last heartbeat "
                                   f"'SAVED - ...' with --state stopped (without the refresher's two words), and stop.")
        if args.end_jobs:                                 # only on the owner's word (the PC goes down): the swarm's own jobs
            for job in load_jobs()["jobs"].values():
                with open(Path(job["folder"]) / "END_REQUEST.txt", "w", encoding="utf-8") as handle:
                    handle.write(f"COORDINATOR: STOP - {args.why}")
        print("STOP.txt written; every role is told" + ("; every running job is asked to end" if args.end_jobs else
                                                         "; running jobs go on to their END lines"))
    elif name == "resume":
        with contextlib.suppress(FileNotFoundError):
            (SWARM / "STOP.txt").unlink()
        event("resume", role="COORDINATOR")
        print("STOP.txt is gone")
    return 0


if __name__ == "__main__":
    sys.exit(main())
