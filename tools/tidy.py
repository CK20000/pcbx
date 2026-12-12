r"""
tools/tidy.py - the copies of tasks that are in the tree are listed for deletion (swarm/DECISIONS.md D-083 point 3, D-072).

    .venv\Scripts\python.exe tools\tidy.py [--hours 6] [--quiet-hours 12] [--roles BUILDER-A,BUILDER-B,BUILDER-C] [--dry]
                                           [--waiting-switches-too]

It appends full paths to swarm\DELETE_LIST.txt (one a line, LF line ends, ONE write); the owner's background script deletes
what is listed. It deletes nothing itself. A folder is listed only when ALL of this holds:
  * it is work\<ROLE>\<name> of one of --roles (the builders: a checker's copies hold measurements - the checker names
    them), holds .base.json (a work copy of tools\swarm.py) and is
        - the recorded source of exactly ONE task, and that task is complete, or
        - named for ONE complete task: [v_][n<digit>_]<its id without the dash>[one or two letters]  (b303d, v_b303b, v_n2_c613);
  * that task has been in the tree for --hours and its switch does not wait for rows (`switch_waits`) - with
    --waiting-switches-too a waiting switch holds no copy (the disk of 2026-12-10: the record's bytes ARE in the tree
    and its rows run on the tree's engine; every other condition stands);
  * its name is not a standing one (tree, feat, train, v1.0.0, verify, jobs, scratch, ...);
  * no open task has its source in it or names it, no task's evidence lies in it, no running job names it;
  * nothing in it changed for --quiet-hours;
  * every code file in it that differs from the copy's own base holds the BYTES of that task's record - a copy that
    holds work no record names (another file, or newer bytes in a recorded one) is never listed;
  * no open task is `built_on` its task, directly or up its line: the copy's bytes are the base of that task's merge at
    its move (D-082);
  * no timed run is on and no quiet slot is asked (a deletion beside a timed row would disturb it);
  * every junction or link in it could be taken out first - never followed (the tree's .venv stands behind one).
A closed task's copies and everything else stay the coordinator's hand. One JSON document says what was listed and why
the rest was not, and the role whose copy is listed is told a line for each (it has the owner's five minutes to object;
`workcopy` and `job --cwd` know nothing of the list).
"""
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("swarm_tool_for_tidy", str(HERE / "swarm.py"))
SWARM = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SWARM)

STANDING = {"tree", "feat", "train", "v1.0.0", "verify", "jobs", "scratch", "bench", "dashboard", "features", "research",
            "runs", "disk", "tool_patches", "crosscheck", "report_trial", "x906"}
BUILDERS = ("BUILDER-A", "BUILDER-B", "BUILDER-C")
OPEN = {"todo", "claimed", "done", "failed", "verified"}
BY_PRODUCT = (".before_sync",)                   # the tool's own leftovers of a sync: no work of anybody
REPARSE = 0x400


def is_link(entry) -> bool:
    """A junction or a symbolic link: never followed."""
    try:
        if entry.is_symlink():
            return True
        return bool(entry.stat(follow_symlinks=False).st_file_attributes & REPARSE)
    except (OSError, AttributeError):
        return True


def links_inside(root: Path) -> list:
    found, stack = [], [root]
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if is_link(entry):
                        found.append(Path(entry.path))
                    elif entry.is_dir(follow_symlinks=False):
                        stack.append(Path(entry.path))
        except OSError:
            pass
    return found


def newest_change(root: Path, limit_s: float = 40.0) -> float:
    newest, stack, started = 0.0, [root], time.time()
    while stack and time.time() - started < limit_s:
        folder = stack.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if is_link(entry):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(Path(entry.path))
                    else:
                        try:
                            newest = max(newest, entry.stat(follow_symlinks=False).st_mtime)
                        except OSError:
                            pass
        except OSError:
            pass
    if stack:
        return time.time()                    # not walked to its end: counted as changed just now, so it is not listed
    return newest


def in_tree_since(task: dict) -> str:
    return (task.get("moved") or {}).get("time") or task.get("completed_at") or ""


def same_folder(path_text: str) -> str:
    try:
        return str(Path(path_text).resolve()).lower()
    except (OSError, ValueError):
        return str(path_text).lower()


def candidates(tasks: list, roles) -> dict:
    """{folder: [task ids]} - the recorded source of one complete task, and the copies named for one."""
    complete = {task["id"]: task for task in tasks if task.get("status") == "complete"}
    by_source = {}
    for task in tasks:
        if task.get("source"):
            by_source.setdefault(same_folder(task["source"]), []).append(task["id"])
    found = {}
    for key, ids in by_source.items():
        if len(ids) == 1 and ids[0] in complete:
            found[Path(key)] = [ids[0]]
    names = {task_id.replace("-", "").lower(): task_id for task_id in complete}
    for role in roles:
        folder = SWARM.WORK / role
        if not folder.is_dir():
            continue
        for child in folder.iterdir():
            match = re.fullmatch(r"(?:v_)?(?:n\d_)?([a-z]\d{3})[a-z]{0,2}", child.name.lower())
            if match and match.group(1) in names and child.is_dir():
                held = found.setdefault(Path(same_folder(str(child))), [])
                if names[match.group(1)] not in held:
                    held.append(names[match.group(1)])
    return found


def words_of(value):
    """Every string inside a task's record."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for inner in value.values():
            yield from words_of(inner)
    elif isinstance(value, (list, tuple)):
        for inner in value:
            yield from words_of(inner)


def unrecorded_work(folder: Path, own: list) -> str:
    """'' when every code file that differs from the copy's own base holds the BYTES of its task's record; else the
    first file that does not. A recorded PATH with other bytes is work that nobody said done (BUILDER-C's reading of
    12-09: the builder goes on in the same file and the copy was listed)."""
    base = SWARM.base_of(folder)
    if not base:
        return "its base is not known (.base.json names no files)"
    recorded = {}
    for task in own:
        for entry in task.get("files") or []:
            recorded.setdefault(entry["path"], set()).add(entry.get("sha256"))
    for relative in SWARM.walk_code(folder):
        if relative.endswith(BY_PRODUCT):
            continue
        digest = SWARM.sha256_of(folder / relative)
        if digest == base.get(relative) or digest in recorded.get(relative, ()):
            continue
        if relative in recorded:
            return f"it holds work that no record names: {relative} (newer bytes than its record's)"
        return f"it holds work that no record names: {relative}"
    return ""


def refusal(folder: Path, own: list, tasks: list, jobs: dict, hours: float, quiet_hours: float, roles,
            waiting_too: bool = False) -> str:
    """'' when the folder may be listed, else why not."""
    try:
        resolved = folder.resolve(strict=True)
        relative = resolved.relative_to(SWARM.WORK.resolve())
    except (OSError, ValueError):
        return "it is not a folder under work\\"
    if len(relative.parts) != 2 or relative.parts[0] not in SWARM.ROLES:
        return "it is not work\\<ROLE>\\<name>"
    if relative.parts[0] not in roles:
        return f"a copy of {relative.parts[0]} is named by {relative.parts[0]} (--roles)"
    if relative.parts[1].lower() in STANDING:
        return "a standing folder is never listed"
    if not (resolved / ".base.json").is_file():
        return "it is no work copy of the tool (no .base.json)"
    for task in own:
        if task.get("status") != "complete":
            return f"{task['id']} is {task.get('status')}, not complete"
        if task.get("switch_waits") and not waiting_too:
            return f"the switch of {task['id']} still waits for its rows"
        if not in_tree_since(task):
            return f"when {task['id']} went into the tree is not known"
        if SWARM.age_s(in_tree_since(task)) < hours * 3600:
            return f"{task['id']} is in the tree for less than {hours:g} h"
    own_ids = {task["id"] for task in own}
    by_id = {task["id"]: task for task in tasks}
    for other in tasks:                                                # D-082: `move` merges a record over the bytes of the
        if other.get("status") not in OPEN:                            # nearest record up its `built_on` line that holds
            continue                                                   # the file - read from THAT record's copy
        line, parent_id = [], other.get("built_on")
        while parent_id and parent_id not in line:
            line.append(parent_id)
            if parent_id in own_ids:
                through = f" through {', '.join(line[:-1])}" if line[:-1] else ""
                return (f"the open task {other['id']} is built on {parent_id}{through}: this copy's bytes are the base of "
                        f"its merge (D-082)")
            parent_id = (by_id.get(parent_id) or {}).get("built_on")
    lowered = str(resolved).lower()
    named = ("work\\" + relative.parts[0] + "\\" + relative.parts[1]).lower()
    names_it = re.compile(re.escape(named) + r"(?![\w.-])")
    for other in tasks:
        if other.get("status") in OPEN:
            source = same_folder(other["source"]) if other.get("source") else ""
            if source and (source == lowered or source.startswith(lowered + "\\")):
                return f"it holds the source of the open task {other['id']}"
            if any(names_it.search(word.replace("/", "\\").lower()) for word in words_of(other)):
                return f"the open task {other['id']} names it"
        for proof in (other.get("verified") or {}).get("evidence") or []:
            proof = Path(str(proof)) if Path(str(proof)).is_absolute() else SWARM.ROOT / str(proof)
            if same_folder(str(proof)).startswith(lowered + "\\"):
                return f"the evidence of {other['id']} lies in it"
    for job in jobs.values():
        text = " ".join([str(job.get("cwd", "")), *[str(word) for word in job.get("command", [])], str(job.get("log", ""))]).lower()
        if lowered in text:
            return f"the running job {job.get('job')} names it"
    newest = newest_change(resolved)
    if newest and time.time() - newest < quiet_hours * 3600:
        return f"something in it changed {(time.time() - newest) / 3600:.1f} h ago"
    return unrecorded_work(resolved, own)


def make_ready(folder: Path) -> str:
    """Every junction or link in it taken out (never followed); '' when it is ready, else why not."""
    for link in links_inside(folder):
        try:
            if os.path.isjunction(link):
                os.rmdir(link)
            elif link.is_symlink():
                link.unlink()
            else:
                return f"a reparse point of another kind stands in it: {link}"
        except OSError as trouble:
            return f"a link could not be taken out: {trouble}"
    if links_inside(folder):
        return "a link is still in it"
    if (SWARM.ROOT / ".venv").exists() and not (SWARM.ROOT / ".venv" / "Scripts" / "python.exe").is_file() \
            and not (SWARM.ROOT / ".venv" / "bin" / "python").is_file():
        raise SystemExit("the tree's environment is not where it was - nothing is listed")
    return ""


def option(words: list, name: str, default: str) -> str:
    return words[words.index(name) + 1] if name in words and words.index(name) + 1 < len(words) else default


def main(argv=None) -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry" in words
    waiting_too = "--waiting-switches-too" in words
    hours = float(option(words, "--hours", "6"))
    quiet_hours = float(option(words, "--quiet-hours", "12"))
    roles = tuple(SWARM.role_name(word) for word in option(words, "--roles", ",".join(BUILDERS)).split(",") if word.strip())
    told = {"time": SWARM.now(), "hours": hours, "quiet_hours": quiet_hours, "roles": list(roles), "dry": dry, "listed": [],
            "not_listed": {}}
    if SWARM.timed_run() or SWARM.asked_slot():
        told["nothing_done"] = "a timed run is on or a quiet slot is asked"
        print(json.dumps(told, indent=1))
        return 0
    tasks = SWARM.load_tasks()["tasks"]
    by_id = {task["id"]: task for task in tasks}
    jobs = SWARM.load_jobs().get("jobs", {})
    list_file = SWARM.SWARM / "DELETE_LIST.txt"
    already, raw = set(), b""
    if list_file.is_file():
        raw = list_file.read_bytes()
        already = {line.strip().lower() for line in raw.decode("utf-8", "replace").splitlines() if line.strip()}
    lines = []
    for folder, task_ids in sorted(candidates(tasks, roles).items()):
        if not folder.is_dir() or str(folder).lower() in already:
            continue
        why = refusal(folder, [by_id[task_id] for task_id in task_ids], tasks, jobs, hours, quiet_hours, roles, waiting_too)
        if not why and not dry:
            why = make_ready(folder)
        if why:
            told["not_listed"][str(folder)] = why
            continue
        lines.append(str(folder.resolve()))
        told["listed"].append({"folder": str(folder.resolve()), "task": ", ".join(task_ids)})
    if lines and not dry:
        with open(list_file, "ab") as handle:
            handle.write((("\n" if raw and not raw.endswith(b"\n") else "") + "\n".join(lines) + "\n").encode("utf-8"))
        log = SWARM.WORK / "COORDINATOR" / "disk" / "tidy_log.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "ab") as handle:
            handle.write((json.dumps({"time": told["time"], "listed": told["listed"]}) + "\n").encode("utf-8"))
        for entry in told["listed"]:                                   # the copy's role hears of it from the program itself
            role = Path(entry["folder"]).parent.name.upper()
            if role in SWARM.ROLES:
                SWARM.send(role, "COORDINATOR",
                           f"TIDY (tools\\tidy.py, {told['time'][11:16]}): your copy {entry['folder']} of {entry['task']} - in the "
                           f"tree for {hours:g} h, nothing in it changed for {quiet_hours:g} h, every changed file holds its "
                           f"record's bytes - is LISTED in swarm\\DELETE_LIST.txt; the owner's script deletes it within "
                           f"minutes. Start no job and no sync in it.")
                entry["told"] = role
    print(json.dumps(told, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
