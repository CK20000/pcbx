r"""
THE AREAS FLOW END TO END THROUGH THE DIALOG, with the real engine (task C-750; the owner's F1 reached through F6).

ONE case. On a copy of the benchmark's pw_foc_drive (bench/boards/pw_foc_drive/route: the designer's placed board, no
area drawn on it, no area file beside it) the areas dialog (pcbx/plugin/pcbx_kicad/areas_window.py) - built in KiCad's
own Python and never shown - does what a person's clicks do, and its engine is the tree's own `python -m pcbx area ...`:

  1. THE LISTS fill: the board's blocks and sheets, no area yet;
  2. AREA ONE - an id and a box typed round the block of connector J4, the block ticked, `Which parts are these?`,
     `Place in the area`: pcbx writes the area into the area file beside the project (`area define`) - where another
     part stands on the area's ground the dialog SAYS SO FIRST (D-079) and the button is pressed once more -, places
     the block's parts inside the box on a copy (`area place`) and PROVES the area on that copy (`area prove`): proven
     and sound as a giant IC, it is ACCEPTED - the copy its proof wrote is the working board from then on;
  3. AREA TWO - the block of connector J3 - is defined, placed and proven ON THAT WORKING BOARD, and accepted;
  4. `Join the areas on a copy`: the board-level job between the two giant ICs (`area join`) on the working board -
     its verdict stands first.

HELD: every step's verdict is what the dialog shows - the model's lines of the engine's own documents -, and the engine
is asked for the right board each time (the saved board, then the copy the proof before wrote); every board of the
chain is a copy under the project's own pcbx_out; THE SAVED PROJECT IS BYTE FOR BYTE AS IT WAS - beside it stand the
area file the engine wrote for the first area, and pcbx_out; the seconds of every step are said (`figures`).
NOT HELD, on purpose: HOW MANY connections the join leaves open and which pins it meets - that is the engine's word
(its own tests and the rows through the areas hold it); here the verdict is shown, whichever of JOINED or OPEN it is.

THE SWITCHES. `area join` stands behind V2-AREA-JOIN and V2-ROUTE-CLOSURE, and a part that stands on an area's ground
without being its own makes the area NOT SOUND as a giant IC unless V2-AREA-GUESTS gives its nets pins. None of the
three is kept when this is written (2026-12-10): the case names them in PCBX_TRY, which the dialog's engine processes
inherit.

WITH THE KEPT SWITCHES ALONE the same clicks show (measured 2026-12-10, in the figures file): the first area PROVEN
FOR ITS OWN PARTS, NOT SOUND as a giant IC (a pad of the other part on its ground is shut in) and NOT accepted, the
second proven and accepted, the join answered with the engine's refusal. That is not this case: the stand-in cases of
test_plugin_areas hold what the dialog does with such answers.

    python pcbx/tests/test_plugin_areas_flow.py --figures <file.json>

runs the flow twice - with the case's switches, and with the kept switches alone - and writes the figures of both for
the report (knowledge/research/areas_flow_through_the_dialog.json was made so). The case needs KiCad and about six
minutes of engine time: left out under PCBX_QUICK=1.
"""
import datetime
import hashlib
import json
import os
import shutil
import sys
import time
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:                             # (run as a script for --figures)
    sys.path.insert(0, str(ROOT))

from pcbx import kicad                                    # noqa: E402

PLUGIN = ROOT / "pcbx" / "plugin"
TMP = ROOT / "tmp" / "builder"
BOARD = ROOT / "bench" / "boards" / "pw_foc_drive" / "route"
STEM = "FOC drive v2.1"
# the two areas: (id, the typed box x1 y1 x2 y2 in mm, the block ticked, the block's connector) - each the box round a
# connector's block; BUILDER-A's row pw_foc_chain4 (A-104) proves both as the designer placed them
AREAS = (("J4_conn", "120.805 92.63 136.43 98.17", "J4_conn", "J4"),
         ("J3_conn", "103.551 40.922 117.128 53.847", "J3_conn", "J3"))
SWITCHES = "V2-AREA-JOIN,V2-ROUTE-CLOSURE,V2-ROUTE-CONFINED,V2-AREA-GUESTS"      # see the module text
QUICK = os.environ.get("PCBX_QUICK") == "1"
VERDICTS = ("joined", "open")                             # what the join may say of a board whose areas all stand

# what runs in KiCad's own Python: argv = <plugin dir> <board file> <PCBX_TRY> <the areas as JSON [[id, box, block], ...]>
FLOW = r'''
import json
import os
import sys
import time

sys.path.insert(0, sys.argv[1])
os.environ["PCBX_TRY"] = sys.argv[3]          # the dialog's engine processes inherit it
import wx

app = wx.App(False)
from pcbx_kicad import area_join, areas, areas_window

board_path = sys.argv[2]
wanted = json.loads(sys.argv[4])
began = time.time()
dialog = areas_window.AreasDialog(None, board_path)
dialog.settle(900)
seen = {"blocks": [row["id"] for row in dialog.block_rows], "sheets": [row["name"] for row in dialog.sheet_rows],
        "areas_at_first": dialog.area_list.GetItems(), "head": dialog.head.GetLabel(), "steps": [],
        "seconds": {"lists": round(time.time() - began, 1)}}


def answer_of(answer):
    if answer is None:
        return None
    result = (answer.result or {}) if answer.ok else {}
    return {"ok": bool(answer.ok), "exit": answer.exit_code, "said": answer.said, "state": result.get("state"),
            "sound": result.get("sound"), "board": areas.result_board(answer)}


def one_area(area_id, box, block):
    """One area as the clicks do it: the id and the box typed, the block ticked, the parts asked for, `Place in the area`."""
    start = time.time()
    dialog.id_field.SetValue(area_id)
    dialog.box_field.SetValue(box)
    dialog.tick(blocks=[block])
    dialog.which_parts()
    dialog.settle(900)
    parts_said = dialog.parts_said.GetLabel()
    placed_on = dialog.chain.board()
    asked = dialog.place()
    dialog.settle(10800)
    paused = []
    if dialog.placed is None and dialog.asking is None:      # other parts on the area's ground: said first, pressed once more
        paused = dialog.result.GetValue().splitlines()
        asked = dialog.place()
        dialog.settle(10800)
    placed, proof = dialog.placed, dialog.proof
    seen["steps"].append({
        "area": area_id, "parts_said": parts_said, "asked": asked, "paused": paused,
        "placed_on": placed_on, "placed": answer_of(placed), "placed_stands": bool(placed is not None and areas.stands(placed)),
        "placed_lines": areas.placed_lines(placed) if placed is not None else [],
        "proof_on": dialog.proof_board, "proof": answer_of(proof), "proven": bool(proof is not None and areas.proven(proof)),
        "proof_lines": areas.proved_lines(proof) if proof is not None else [],
        "text": dialog.result.GetValue().splitlines(), "working": dialog.chain.board(), "accepted": dialog.chain.accepted(),
        "list": dialog.area_list.GetItems(), "join_live": dialog.join_button.IsEnabled(),
        "ways": [way for way in areas.WAYS if dialog.way_buttons[way].IsEnabled()], "seconds": round(time.time() - start, 1)})


for area_id, box, block in wanted:
    one_area(area_id, box, block)
start = time.time()
seen["joining"] = dialog.join()
seen["join_asked_for"] = dialog.joinable
dialog.settle(10800)
joined = dialog.joined
seen["join"] = {"ok": bool(joined is not None and joined.ok), "exit": joined.exit_code if joined is not None else None,
                "said": joined.said if joined is not None else "", "folder": dialog.run_folder,
                "state": area_join.state_of(joined) if joined is not None else "",
                "areas": [{"id": row.get("id"), "giant": row.get("giant"), "pins": row.get("pins"), "pins_reached": row.get("pins_reached"),
                           "unchanged": row.get("unchanged")}
                          for row in (((joined.document or {}).get("result") or {}).get("areas") or [])] if joined is not None else [],
                "lines": area_join.join_lines(joined) if joined is not None else [],
                "text": dialog.result.GetValue().splitlines()}
seen["seconds"]["join"] = round(time.time() - start, 1)
seen["seconds"]["all"] = round(time.time() - began, 1)
dialog.give_up()
dialog.Destroy()
print(json.dumps(seen))
'''


def files_of(folder):
    """{relative name: sha256} of every file of a project folder that is not in a run folder of pcbx."""
    found = {}
    for path in sorted(Path(folder).rglob("*")):
        relative = path.relative_to(folder)
        if path.is_file() and relative.parts[0] != kicad.RUN_FOLDER_NAME:
            found[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def run_flow(home, switches=SWITCHES):
    """The flow on the project in `home` (a copy of BOARD) -> what was seen: the dialog's own words at every step, the
    boards pcbx was asked for, the seconds - and what became of the project's files."""
    home = Path(home)
    before = files_of(home)
    started = time.time()
    out = kicad.run_python(FLOW, [str(PLUGIN), str(home / f"{STEM}.kicad_pcb"), switches,
                                  json.dumps([list(area[:3]) for area in AREAS])], timeout=4 * 3600)
    seen = json.loads(out.strip().splitlines()[-1])
    after = files_of(home)
    seen["minutes"] = round((time.time() - started) / 60.0, 1)
    seen["project_changed"] = sorted(name for name in before if before[name] != after.get(name))
    seen["project_new"] = sorted(name for name in after if name not in before)
    seen["folder_new"] = sorted(path.name for path in home.iterdir() if path.name not in {name.split("/")[0] for name in before})
    return seen


def figures(seen):
    """The flow's figures for the report: every step's verdict AS THE DIALOG SHOWED IT, and the seconds it took."""
    steps = [{"step": "the lists", "said": f"{len(seen['blocks'])} blocks, {len(seen['sheets'])} sheets, "
                                           f"{len(seen['areas_at_first'])} areas", "seconds": seen["seconds"]["lists"]}]
    for step in seen["steps"]:
        row = next((line for line in step["list"] if line.startswith(step["area"] + "  -  ")), "")
        steps.append({"step": "area " + step["area"], "parts": step["parts_said"],
                      "said_first": step["paused"][0] if step["paused"] else "",
                      "placed": step["placed_lines"][0] if step["placed_lines"] else "",
                      "proof": step["proof_lines"][0] if step["proof_lines"] else "",
                      "in_the_list": row.split("  -  ")[1] if row else "", "accepted": step["accepted"], "seconds": step["seconds"]})
    join = seen["join"]
    steps.append({"step": "the join", "verdict": join["text"][0] if join["text"] else "", "said": join["said"], "state": join["state"],
                  "areas": join["areas"], "seconds": seen["seconds"]["join"]})
    return {"steps": steps, "seconds": seen["seconds"]["all"], "minutes": seen["minutes"],
            "project_changed": seen["project_changed"], "project_new": seen["project_new"]}


@unittest.skipIf(QUICK, "about six minutes of engine time: left out under PCBX_QUICK=1")
class TheFlowWithTheEngine(unittest.TestCase):
    """See the module text: one run of the flow for the whole class, each test a part of what it must have shown."""

    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        if not (BOARD / f"{STEM}.kicad_pcb").is_file():
            raise unittest.SkipTest(f"the board of the flow is not here: {BOARD}")
        cls.tmp = TMP / f"test_plugin_areas_flow_{uuid.uuid4().hex[:8]}"
        cls.home = cls.tmp / "project"
        shutil.copytree(BOARD, cls.home)
        cls.seen = run_flow(cls.home)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_lists_are_the_boards_own_and_no_area_stands_at_first(self):
        seen = self.seen
        self.assertEqual(seen["areas_at_first"], [], "the board has no area drawn and no area file: both are made here")
        for _area, _box, block, _anchor in AREAS:
            self.assertIn(block, seen["blocks"])
        self.assertIn("/", seen["sheets"])
        self.assertTrue(seen["head"].startswith("Mark an area and the parts that shall stand in it"), seen["head"])

    def test_each_area_is_defined_placed_proven_and_accepted_the_second_on_the_working_board(self):
        out = str(self.home / kicad.RUN_FOLDER_NAME) + os.sep
        working, accepted = str(self.home / f"{STEM}.kicad_pcb"), []          # the saved board, while nothing is accepted
        self.assertEqual([step["area"] for step in self.seen["steps"]], [area[0] for area in AREAS])
        for step, (area, _box, _block, anchor) in zip(self.seen["steps"], AREAS):
            with self.subTest(area=area):
                # WHICH PARTS: the block's, named before anything is written - its connector among them
                self.assertRegex(step["parts_said"], r"^\d+ parts: ")
                self.assertIn(anchor, [name.strip() for name in step["parts_said"].split(":")[1].split("(")[0].split(",")])
                # another part on the area's ground is SAID FIRST (D-079); the button pressed once more goes on
                if step["paused"]:
                    self.assertRegex(step["paused"][0], rf"^\d+ OTHER PARTS? STANDS? IN THE AREA {area} ")
                self.assertTrue(step["asked"])
                # PLACED: on the working board as it stood, into a copy; the placement stands
                self.assertEqual(step["placed_on"], working, "the area is defined and placed on the working board")
                self.assertEqual((step["placed"]["ok"], step["placed"]["state"], step["placed_stands"]), (True, "placed", True),
                                 step["placed_lines"])
                self.assertRegex(step["placed_lines"][0], rf"^area {area}: (1 part|\d+ parts) placed inside it - KiCad's check finds no new error$")
                # PROVEN: on the copy the placement wrote - the flow stands on two areas that prove
                self.assertEqual(step["proof_on"], step["placed"]["board"], "the proof follows on the copy that was placed")
                self.assertTrue(step["proven"], step["proof_lines"][:1])
                self.assertTrue(step["proof_lines"][0].startswith(f"area {area}: PROVEN - "), step["proof_lines"][0])
                self.assertIn("sound as a giant IC", step["proof_lines"][0])
                # WHAT THE DIALOG SHOWS: the placement's verdict, under it the proof's, and that the area is accepted
                text = step["text"]
                self.assertEqual(text[0], step["placed_lines"][0])
                self.assertIn(step["proof_lines"][0], text)
                self.assertLess(text.index(step["placed_lines"][0]), text.index(step["proof_lines"][0]))
                self.assertIn(f"ACCEPTED: the area {area} stands on the working board now.", text)
                # ACCEPTED: the copy its proof wrote is the working board, and the list says where each area stands
                accepted.append(area)
                self.assertEqual(step["accepted"], accepted)
                self.assertEqual(step["working"], step["proof"]["board"])
                self.assertEqual([row.split("  -  ")[:2] for row in step["list"]],
                                 [[name, f"PROVEN, accepted ({place} of {len(accepted)} on the working board)"]
                                  for place, name in enumerate(accepted, start=1)])
                self.assertTrue(step["join_live"], "a proof held: the board-level job is offered")
                self.assertEqual(step["ways"], ["report"], "proven: the report is the only way on")
                for board in (step["placed"]["board"], step["proof"]["board"]):          # copies, under the project's own pcbx_out
                    self.assertTrue(board.startswith(out), board)
                    self.assertTrue(os.path.isfile(board), board)
                working = step["working"]

    def test_the_join_runs_on_the_working_board_and_its_verdict_stands_first(self):
        seen, join = self.seen, self.seen["join"]
        self.assertTrue(seen["joining"])
        self.assertEqual(seen["join_asked_for"], seen["steps"][-1]["working"], "the job runs on the working board")
        self.assertTrue(join["ok"], join["said"])                              # pcbx answered with its document
        self.assertIn(join["state"], VERDICTS, join["said"])                   # JOINED or OPEN - never REFUSED or CHANGED here
        self.assertEqual(join["text"], "\n".join(join["lines"]).splitlines(), "the dialog shows the model's lines of the engine's document")
        self.assertTrue(join["text"][0].startswith(("JOINED", "OPEN")), join["text"][0])
        self.assertEqual([row["id"] for row in join["areas"]], [area[0] for area in AREAS])
        for row in join["areas"]:
            with self.subTest(area=row["id"]):
                self.assertTrue(row["giant"], "an accepted area is a giant IC for the job")
                self.assertTrue(row["unchanged"], "the job changes nothing inside a proven area")
                self.assertGreater(row["pins"], 0)
        self.assertTrue(join["folder"].startswith(str(self.home / kicad.RUN_FOLDER_NAME) + os.sep), join["folder"])
        self.assertTrue(os.path.isdir(join["folder"]))

    def test_the_saved_project_is_byte_for_byte_as_it_was(self):
        seen = self.seen
        self.assertEqual(seen["project_changed"], [], "a file of the saved project changed")
        self.assertEqual(seen["project_new"], [f"{STEM}.pcbx_areas.json"], "beside the project: the area file, written by the engine")
        self.assertEqual(seen["folder_new"], sorted([f"{STEM}.pcbx_areas.json", kicad.RUN_FOLDER_NAME]))
        # the saved project's area file holds the FIRST area alone: the second was written beside the working board
        written = json.loads((self.home / f"{STEM}.pcbx_areas.json").read_text(encoding="utf-8"))
        self.assertEqual([area["id"] for area in written["areas"]], [AREAS[0][0]])
        self.assertEqual(written["areas"][0]["selection"]["blocks"], [AREAS[0][2]])

    def test_the_seconds_of_every_step_are_said(self):
        told = figures(self.seen)
        self.assertEqual([row["step"] for row in told["steps"]], ["the lists"] + ["area " + area[0] for area in AREAS] + ["the join"])
        for row in told["steps"]:
            with self.subTest(step=row["step"]):
                self.assertGreater(row["seconds"], 0.0)
        self.assertGreaterEqual(told["seconds"] + 1.0, sum(row["seconds"] for row in told["steps"]))
        self.assertEqual([row["in_the_list"] for row in told["steps"][1:-1]],
                         [f"PROVEN, accepted ({place} of {place} on the working board)" for place in range(1, len(AREAS) + 1)])
        self.assertEqual((told["project_changed"], told["project_new"]), ([], [f"{STEM}.pcbx_areas.json"]))


def main(arguments):
    """`--figures <file.json>`: the flow twice, each on a copy under tmp - with the case's switches, and with the kept
    switches alone (what an owner's KiCad shows today) - and the figures of both written for the report."""
    if len(arguments) != 2 or arguments[0] != "--figures":
        print(__doc__)
        return 2
    target = Path(arguments[1]).resolve()
    told = {"what": "THE AREAS FLOW END TO END THROUGH THE PLUGIN'S AREAS DIALOG with the real engine (task C-750): on a copy of "
                    "bench/boards/pw_foc_drive/route two areas - each the box round a connector's block - are defined, placed and "
                    "proven through the dialog (built in KiCad's own Python, never shown), the second on the working board the "
                    "first proof wrote where that proof was accepted; then `Join the areas on a copy`. Every `said`, `placed`, "
                    "`proof` and `verdict` below is the dialog's own line.",
            "made": datetime.datetime.now().astimezone().isoformat(timespec="seconds") + " by `python "
                    "pcbx/tests/test_plugin_areas_flow.py --figures <this file>`; ONE run each - the seconds are of that run, "
                    "beside whatever else the PC did",
            "board": "bench/boards/pw_foc_drive/route/" + STEM + ".kicad_pcb",
            "areas": [{"id": area, "box_mm": box, "block": block} for area, box, block, _anchor in AREAS],
            "kicad": str(getattr(kicad.find(), "version", "") or "")}
    for name, switches, said in (
            ("with_the_switches", SWITCHES, "the case of the test: V2-AREA-GUESTS and the join's switches named in PCBX_TRY"),
            ("with_the_kept_switches_alone", "", "PCBX_TRY empty: what the same clicks show in an owner's KiCad while those "
                                                 "switches are not kept")):
        tmp = TMP / f"areas_flow_figures_{uuid.uuid4().hex[:8]}"
        shutil.copytree(BOARD, tmp / "project")
        try:
            seen = run_flow(tmp / "project", switches)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        told[name] = {"PCBX_TRY": [word for word in switches.split(",") if word], "said": said, "figures": figures(seen)}
        print(name + ":")
        for row in told[name]["figures"]["steps"]:
            print(f"   {row['step']}: {row.get('verdict') or row.get('proof') or row.get('said')} ({row['seconds']} s)")
        print(f"   {told[name]['figures']['minutes']} minutes")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(told, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"written {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
