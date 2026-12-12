r"""
pcbx/tests/fixtures/c/make_power_fanout_documents.py - the REAL documents of `pcbx power ...` and `pcbx fanout ...`
that the plugin's models of the power regions and of the fan-out are tested on (task C-741;
pcbx/tests/test_plugin_power_fanout.py reads power_fanout_documents.json beside this file).

    <repo>\.venv\Scripts\python.exe pcbx\tests\fixtures\c\make_power_fanout_documents.py      (from the repository's root)

The boards are the inputs of the feature scenes of F2 and F3 (bench/features/scenes: boards whose supply zones were
taken off for exactly these commands, and KiCad's demo board `video`). Each project is copied into a scratch folder
under tmp\builder and the engine is asked as the plugin asks it, a process each (`build`, `follow` and `run` need KiCad):

    regions_layers, regions_build      pcbx power layers | build     F2/regions_share_a_layer      (H743_FC: rails that share a layer)
    plane_layers, plane_build          pcbx power layers | build     F2/plane_under_every_via      (RoyalBlue54L-Feather: a plane)
    follow                             pcbx power follow             F2/region_follows_a_moved_via (H743_FC, a via moved)
    table, run                         pcbx fanout table | run --ref U3      F3/supply_pins_reach_their_planes (video)

Each document is kept AS THE ENGINE PRINTED IT - every sentence word for word - but for what the file's own `cut`
names: the scratch folder's path reads `<scratch>`, `parameters` are left out (nothing of the plugin reads them here),
and the outline of every zone is its number of corners (`outline_corners`: the polygons are most of the bytes).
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
SCENES = ROOT / "bench" / "features" / "scenes"
ASKED = (       # name, the scene whose input it is, the project file, the words of the command (the run folder is added)
    ("regions_layers", "F2/regions_share_a_layer", "H743_FC.kicad_pro", ("power", "layers"), False),
    ("regions_build", "F2/regions_share_a_layer", "H743_FC.kicad_pro", ("power", "build"), True),
    ("plane_layers", "F2/plane_under_every_via", "RoyalBlue54L-Feather.kicad_pro", ("power", "layers"), False),
    ("plane_build", "F2/plane_under_every_via", "RoyalBlue54L-Feather.kicad_pro", ("power", "build"), True),
    ("follow", "F2/region_follows_a_moved_via", "H743_FC.kicad_pro", ("power", "follow"), True),
    ("table", "F3/supply_pins_reach_their_planes", "video.kicad_pro", ("fanout", "table"), False),
    ("run", "F3/supply_pins_reach_their_planes", "video.kicad_pro", ("fanout", "run", "--ref", "U3"), True),
)
CUT = {"parameters": "every document: the registry's records (nothing of the plugin reads them here)",
       "zones[].outline": "power build / follow: a zone's polygon is kept as `outline_corners`, the number of its corners",
       "<scratch>": "the scratch folder the documents were made in, wherever a document names a path"}


def asked(words, project, out=None):
    """`python -m pcbx <words> <project> [--out <out>]` as a process of its own -> its ONE document."""
    argv = [sys.executable, "-m", "pcbx", words[0], words[1], str(project)] + [str(word) for word in words[2:]]
    if out is not None:
        argv += ["--out", str(out)]
    done = subprocess.run(argv, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5400)
    start = done.stdout.find("{")
    if start < 0:
        raise SystemExit("no document for `pcbx " + " ".join(words) + "`: " + done.stderr[-600:])
    return json.loads(done.stdout[start:])


def without_the_scratch(value, scratch: Path):
    """The same value with the scratch folder's path read as `<scratch>` in every text (both ways of writing it)."""
    plain, doubled = str(scratch), str(scratch).replace("\\", "\\\\")
    text = json.dumps(value, ensure_ascii=False)
    return json.loads(text.replace(doubled, "<scratch>").replace(plain.replace("\\", "/"), "<scratch>"))


def main() -> int:
    scratch = ROOT / "tmp" / "builder" / ("make_power_fanout_documents_" + uuid.uuid4().hex[:8])
    documents = {}
    try:
        for name, scene, project_file, words, writes in ASKED:
            source = SCENES / scene / "in"
            if not (source / project_file).is_file():
                raise SystemExit(str(source / project_file) + ": the scene's input is not there")
            home = scratch / name / "project"
            shutil.copytree(source, home)
            document = asked(words, home / project_file, scratch / name / "out" if writes else None)
            result = document.get("result") or {}
            result.pop("parameters", None)
            for zone in result.get("zones") or []:
                if isinstance(zone, dict) and "outline" in zone:
                    zone["outline_corners"] = len(zone.pop("outline") or [])
            documents[name] = without_the_scratch(document, scratch)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    fixture = {"made": datetime.datetime.now().astimezone().isoformat(timespec="minutes"), "engine": head or "unknown",
               "how": "pcbx/tests/fixtures/c/make_power_fanout_documents.py - the engine's own documents, a process each",
               "asked": {name: {"scene": scene, "command": "pcbx " + " ".join(words)} for name, scene, _file, words, _writes in ASKED},
               "cut": CUT, "documents": documents}
    target = HERE / "power_fanout_documents.json"
    target.write_text(json.dumps(fixture, ensure_ascii=False, indent=None, separators=(",", ":"), sort_keys=True) + "\n",
                      encoding="utf-8", newline="\n")
    for name, document in sorted(documents.items()):
        print(name + ": exit " + str(document.get("exit_code")) + ", " + str(len(json.dumps(document))) + " characters")
    print("written " + str(target) + " (" + str(target.stat().st_size) + " bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
