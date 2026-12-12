"""
pcbx.ui.api_push - 'Put the new tracks into the open board' from the page (the owner's order no. 49, task A-809):
the classic run window's button (pcbx_kicad.launcher.PushJob) as the endpoint /api/ext/push.

GET  /api/ext/push?name=<run>      what a push of that run would create, read from its folder alone (KiCad is not
                                   asked): {"name", "can": bool, "tracks", "vias", "label", "why"} - `why` is pcbx's
                                   own sentence where the push is refused (the run moved parts, the board was saved
                                   again since the run, it laid no copper ...); the page shows the button with `label`
                                   where `can`, else `why` beside it.
POST /api/ext/push {"name", "dry_run": false}
                                   the push: `python -m pcbx.plugin.push <run folder>` as a hidden process of its own,
                                   as the run window starts it - the new tracks and vias are created in the board OPEN
                                   in KiCad through its IPC API, in ONE commit (one Undo takes them back); nothing is
                                   saved, no footprint and no zone is touched (HR-TOOL-03).
                                   -> {"pushed": bool, "exit_code", "said": its last line, "meaning": what the exit
                                   code means (pcbx_kicad.launcher.PUSH_MEANING), "level": ok | warn | stop}

The run folder is <project>/pcbx_out/<name>/ (pcbx.ui.runs). A refusal before the push is raised as a plain sentence
(PushError, a ValueError: the server answers it as 400).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PUSH_TIMEOUT_S = 180          # the push reads two boards and makes one commit in KiCad: seconds (ASSUMED upper bound)
LEVELS = {0: "ok", 2: "warn", 5: "warn"}                 # every other exit code: stop


class PushError(ValueError):
    """The push cannot be asked for; the message says why."""


def run_folder(board_path, name: str) -> Path:
    from . import runs
    if not name or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise PushError(f"no run {name!r}")
    folder = runs.out_root(board_path) / name
    if not folder.is_dir():
        raise PushError(f"no run {name!r} in {runs.out_root(board_path)}")
    return folder


def meanings() -> dict:
    """The exit codes of pcbx.plugin.push as the run window says them (pcbx_kicad.launcher.PUSH_MEANING)."""
    from .api_area import plugin
    plugin()                                             # loads the plugin's modules without the package's wx / pcbnew
    import importlib
    return dict(importlib.import_module("pcbx_ui_plugin_parts.launcher").PUSH_MEANING)


def get(board_path, query: dict) -> dict:
    """What a push of the run would create (see the module text)."""
    from ..plugin import push
    name = (query.get("name") or [""])[0]
    folder = run_folder(board_path, name)
    try:
        wanted = push.push(folder, dry_run=True)
    except push.PushRefused as error:
        return {"name": name, "can": False, "tracks": 0, "vias": 0, "label": "", "why": str(error)}
    tracks, vias = int(wanted.get("tracks") or 0), int(wanted.get("vias") or 0)
    if not tracks and not vias:
        return {"name": name, "can": False, "tracks": 0, "vias": 0, "label": "", "why": wanted.get("message") or ""}
    label = (f"Put {tracks} {'track' if tracks == 1 else 'tracks'} and {vias} {'via' if vias == 1 else 'vias'} "
             f"into the open board")
    answer = {"name": name, "can": True, "tracks": tracks, "vias": vias, "label": label,
              "why": "one commit in KiCad: one Undo takes it back; nothing is saved - press B to refill the zones"}
    try:                                                 # round UI-2 (A-824): what the result changes, before the push
        from . import api_changes
        changed = api_changes.get(board_path, {"run": [name]})
        answer["changes"] = {"summary": changed["summary"], "tracks": changed["tracks"], "vias": changed["vias"],
                             "parts_moved": sum(1 for row in changed["parts"] if not row["added"] and not row["removed"])}
    except Exception:
        answer["changes"] = None
    return answer


def post(board_path, body: dict) -> dict:
    """The push of a run's new copper into the board open in KiCad (see the module text)."""
    folder = run_folder(board_path, str(body.get("name") or ""))
    argv = [sys.executable, "-m", "pcbx.plugin.push", str(folder)] + (["--dry-run"] if body.get("dry_run") else [])
    try:
        done = subprocess.run(argv, cwd=str(ROOT), capture_output=True, stdin=subprocess.DEVNULL, timeout=PUSH_TIMEOUT_S,
                              creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return {"pushed": False, "exit_code": None, "level": "stop",
                "said": f"the push did not end within {PUSH_TIMEOUT_S} s - look at the board in KiCad: one Undo takes back "
                        f"what a push created", "meaning": ""}
    lines = [line for line in done.stdout.decode("utf-8", "replace").splitlines() if line.strip()]
    said = lines[-1].strip() if lines else ""
    meaning = meanings().get(done.returncode, f"ended with exit code {done.returncode}")
    if body.get("dry_run") and done.returncode == 0:
        meaning = "a dry run: KiCad was not asked, nothing was created"
    return {"pushed": done.returncode == 0 and not body.get("dry_run"), "exit_code": done.returncode,
            "level": LEVELS.get(done.returncode, "stop"), "said": said or meaning, "meaning": meaning,
            "dry_run": bool(body.get("dry_run"))}


def main(argv: Optional[list] = None) -> int:
    import json
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: python -m pcbx.ui.api_push <board.kicad_pcb> <run name>   (what a push would create)", file=sys.stderr)
        return 2
    print(json.dumps(get(argv[0], {"name": [argv[1]]}), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
