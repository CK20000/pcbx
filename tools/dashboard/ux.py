"""
dashboard.ux - the UX review tab of the dashboard (the owner's order 51): P01 ... P20 try the pcbx page as real users.
It reads ES2\\ux only (personas.json, opened.json, work\\<P>\\status.json and shots, reviews\\<P>.md); it writes nothing.
"""
import datetime
import json
import re
from pathlib import Path

SCORE_LINE = re.compile(r"([a-z][a-z ]+?)\s*=\s*(\d+(?:\.\d+)?)", re.IGNORECASE)


def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _review(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    scores = {}
    goal = ""
    verdict = ""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.lower().startswith("scores"):
            scores = {name.strip().lower(): float(value) for name, value in SCORE_LINE.findall(line.split(":", 1)[-1])}
        elif line.lower().startswith("goal reached"):
            goal = line.split(":", 1)[-1].strip()
        elif line.lower().startswith("## verdict"):
            verdict = next((later.strip() for later in lines[index + 1:] if later.strip()), "")
    return {"scores": scores, "goal": goal, "verdict": verdict[:300], "lines": len(lines)}


def snapshot(root) -> dict:
    ux = Path(root) / "ux"
    personas = _json(ux / "personas.json", {})
    opened = _json(ux / "opened.json", {})
    now = datetime.datetime.now()
    people = []
    for pid in sorted(key for key in personas if key != "P00"):
        persona = personas[pid]
        work = ux / "work" / pid
        status = _json(work / "status.json", {})
        shots = sorted((work / "shots").glob("*.png")) if (work / "shots").is_dir() else []
        review = _review(ux / "reviews" / f"{pid}.md")
        age = None
        if status.get("time"):
            try:
                age = int((now - datetime.datetime.fromisoformat(status["time"])).total_seconds())
            except ValueError:
                age = None
        if review:
            state = "reviewed"
        elif status.get("action") == "finished":
            state = "finished"
        elif status:
            state = "trying"
        elif (opened.get(pid) or {}).get("status") == "opened":
            state = "opened"
        elif (opened.get(pid) or {}).get("status") == "failed":
            state = "failed"
        else:
            state = "waiting"
        people.append({"id": pid, "name": persona.get("name", ""), "who": persona.get("who", ""),
                       "scenario": persona.get("scenario", ""), "goal": persona.get("goal", ""), "state": state,
                       "opened": opened.get(pid) or {}, "action": status.get("action", ""), "steps": status.get("steps", 0),
                       "age_s": age, "shots": len(shots), "shot": shots[-1].name if shots else None, "review": review})
    reviewed = [person for person in people if person["review"].get("scores")]
    averages = {}
    for person in reviewed:
        for name, value in person["review"]["scores"].items():
            averages.setdefault(name, []).append(value)
    return {"read": now.isoformat(timespec="seconds"), "people": people,
            "counts": {state: sum(1 for person in people if person["state"] == state)
                       for state in ("waiting", "opened", "failed", "trying", "finished", "reviewed")},
            "averages": {name: round(sum(values) / len(values), 1) for name, values in averages.items()},
            "report": (ux / "REPORT.md").is_file()}


def shot(root, pid: str, name: str = "") -> bytes:
    folder = Path(root) / "ux" / "work" / re.sub(r"[^A-Z0-9]", "", pid.upper()) / "shots"
    shots = sorted(folder.glob("*.png"))
    if name:
        shots = [path for path in shots if path.name == Path(name).name] or shots
    return shots[-1].read_bytes() if shots else b""
