r"""
pcbx/tests/fixtures/c/make_tune_documents.py - the REAL documents of `pcbx tune ...` that the plugin's model of the
lengths is tested on (task C-737; pcbx/tests/test_plugin_lengths.py reads tune_documents.json beside this file).

    <repo>\.venv\Scripts\python.exe pcbx\tests\fixtures\c\make_tune_documents.py          (from the repository's root)

For each board - the designers' routed system76_launch and buspirate5 - the project is copied (Project.copy_to: what
a run copies) into a scratch folder under tmp\builder, and the engine is asked as the plugin asks it, a process each:

    pcbx tune groups <copy>                         the groups
    pcbx tune length <copy> --nets <their nets>     the lengths of their nets
    pcbx tune rules <copy> --out <scratch>\rules    the rules, into a copy
    pcbx tune run <copy> --out <scratch>\run        the meanders on a copy; KiCad judges (needs KiCad)

Each document is kept AS THE ENGINE PRINTED IT - every sentence word for word - but for two things, both named in the
file's own `cut`: the scratch folder's path reads `<scratch>` (the file must not hold the path of the PC it was made
on), and the members nothing of the plugin reads are left out where they repeat what another document holds
(`parameters` everywhere, `found` of a run - it is `groups` of the groups' document, held equal here before it is
cut -, `lengths` of `tune length`: each net's whole account beside its one number).
"""
import datetime
import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))          # run as a FILE the script's own folder leads the path: the engine is this root's
BOARDS = {"launch": ROOT / "boards" / "system76_launch", "buspirate5": ROOT / "boards" / "buspirate5"}
CUT = {"parameters": "every document: the registry's records of tune.* (nothing of the plugin reads them here)",
       "found": "tune run: the groups as found - equal to `groups` of the groups' document (held equal before the cut)",
       "lengths": "tune length: each net's whole account; `total_mm`, the net's one number, stays",
       "<scratch>": "the scratch folder the documents were made in, wherever a document names a path"}


def asked(*words):
    """`python -m pcbx tune <words>` as a process of its own -> (exit code, its ONE document)."""
    done = subprocess.run([sys.executable, "-m", "pcbx", "tune"] + [str(word) for word in words], cwd=str(ROOT),
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600)
    start = done.stdout.find("{")
    if start < 0:
        raise SystemExit("no document for `tune " + " ".join(str(word) for word in words) + "`: " + done.stderr[-600:])
    return done.returncode, json.loads(done.stdout[start:])


def without_the_scratch(value, scratch: Path):
    """The same value with the scratch folder's path read as `<scratch>` in every text (both ways of writing it)."""
    plain, doubled = str(scratch), str(scratch).replace("\\", "\\\\")
    text = json.dumps(value, ensure_ascii=False)
    return json.loads(text.replace(doubled, "<scratch>").replace(plain.replace("\\", "/"), "<scratch>"))


def main() -> int:
    from pcbx.project import Project
    scratch = ROOT / "tmp" / "builder" / ("make_tune_documents_" + uuid.uuid4().hex[:8])
    documents = {}
    try:
        for name, folder in BOARDS.items():
            projects = sorted(folder.glob("*.kicad_pro"))
            if len(projects) != 1:
                raise SystemExit(str(folder) + ": " + str(len(projects)) + " project files, one is asked")
            copy = Project.open(str(projects[0])).copy_to(scratch / name / "project")
            board = scratch / name / "project" / (copy.name + ".kicad_pcb")
            code, groups = asked("groups", board)
            if code != 0:
                raise SystemExit(name + ": `tune groups` ended with " + str(code))
            nets = sorted({net for group in groups["result"]["groups"] for net in group["nets"]})
            if not nets or any("," in net for net in nets):
                raise SystemExit(name + ": no group, or a net with a comma in its name - not a board for this fixture")
            _code, length = asked("length", board, "--nets", ",".join(nets))
            _code, rules = asked("rules", board, "--out", scratch / name / "rules")
            _code, run = asked("run", board, "--out", scratch / name / "run")
            if run.get("result") and run["result"].get("found") != groups["result"]["groups"]:
                raise SystemExit(name + ": the run's `found` is not the groups' document - nothing is cut on a guess")
            for document in (groups, length, rules, run):
                result = document.get("result") or {}
                result.pop("parameters", None)
            (run.get("result") or {}).pop("found", None)
            (length.get("result") or {}).pop("lengths", None)
            for kind, document in (("groups", groups), ("length", length), ("rules", rules), ("run", run)):
                documents[name + "_" + kind] = without_the_scratch(document, scratch)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    fixture = {"made": datetime.datetime.now().astimezone().isoformat(timespec="minutes"), "engine": head or "unknown",
               "how": "pcbx/tests/fixtures/c/make_tune_documents.py - the engine's own documents, a process each",
               "boards": {name: folder.relative_to(ROOT).as_posix() for name, folder in BOARDS.items()},
               "cut": CUT, "documents": documents}
    target = HERE / "tune_documents.json"
    target.write_text(json.dumps(fixture, ensure_ascii=False, indent=None, separators=(",", ":"), sort_keys=True) + "\n",
                      encoding="utf-8", newline="\n")
    for name, document in sorted(documents.items()):
        print(name + ": exit " + str(document.get("exit_code")) + ", " + str(len(json.dumps(document))) + " characters")
    print("written " + str(target) + " (" + str(target.stat().st_size) + " bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
