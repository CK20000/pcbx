"""Tests of the flow for a board with two signal layers beside planes (BUILDER-B, task B-365; behind the switch L-761):
where the plan gives the board exactly two layers that carry signals and planes on every other one, and the row names
no router, the general nets go to the vendored router fastroute HELD TO ITS FIRST PASS, with the guard under the fast
tracks as wide as the ground zone's own clearance asks, and then to the own retry list with the look for its end.

    python -m unittest pcbx.tests.test_route_flow_backend        (PCBX_QUICK=1 leaves out the runs through the stage)

Without KiCad: the choice (`pcbx.route.run._flow_by_the_plan`) - which plans and which rows it is asked on, what it
needs, what it hands the backend; the backend's command line under those settings; the guard (`_adopt.keep_guards`)
on a four-layer board written with its fill.
With KiCad (class TheStageHandsTheGeneralNetsOver): `pcbx route` itself on a small four-layer board, the router
replaced by one that only records what it is handed - off, the run is what it was; on, the stage hands the general
nets over with the flow's settings and says so; a row that names its router is not touched.
"""
import io
import json
import os
import shutil
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from shapely.geometry import LineString, Polygon

from pcbx import improve
from pcbx.board import Board
from pcbx.route import run as run_module
from pcbx.route.backends import _adopt, _common, _dsnflow, fastroute

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder-b" / f"test_route_flow_backend_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "L-761"
ALL_ON = "L-761,L-702,L-724,L-762"

VIDEO = [("F.Cu", "signal"), ("In1.Cu", "gnd_plane"), ("In2.Cu", "power_regions"), ("B.Cu", "signal_no_fast")]
SIX = [("F.Cu", "signal"), ("In1.Cu", "gnd_plane"), ("In2.Cu", "power_regions"), ("In3.Cu", "signal_no_fast"),
       ("In4.Cu", "signal"), ("B.Cu", "signal_no_fast")]
THREE_SIGNALS = [("F.Cu", "signal"), ("In1.Cu", "gnd_plane"), ("In2.Cu", "signal"), ("B.Cu", "signal_no_fast")]
WITH_A_MIXED_LAYER = [("F.Cu", "signal"), ("In1.Cu", "gnd_plane"), ("In2.Cu", "mixed"), ("B.Cu", "signal_no_fast")]
TWO_LAYERS = [("F.Cu", "signal"), ("B.Cu", "mixed")]
TWO_SIGNALS_ALONE = [("F.Cu", "signal"), ("B.Cu", "signal_no_fast")]


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def plan_of(layers) -> dict:
    return {"layers": [{"name": name, "role": role} for name, role in layers]}


class switched:
    """THE FLOW's FOUR SWITCHES (L-761 and the three it needs) exactly as `value` names them for a piece of a test, and
    all as it was afterwards: PCBX_TRY is `value`, and pcbx.improve reads a scratch copy of the improvements file in
    force that keeps none of the four (B-378: L-702 is KEPT since 2026-12-06 14:43 - 'PCBX_TRY without it' was not
    'off' any more, and the test that takes one of the three away saw the flow act. PCBX_IMPROVEMENTS_FILE, as
    pcbx/tests/test_route_exact_mask.py does it for L-726)."""

    def __init__(self, value: str = ""):
        self.value = value

    def __enter__(self):
        import yaml
        self.had, self.had_file = os.environ.get(improve.ENV_TRY), os.environ.get(improve.ENV_FILE)
        source = Path(self.had_file) if self.had_file else improve.FILE
        raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
        held = ALL_ON.split(",")
        raw["kept"] = [name for name in raw.get("kept") or [] if str(name) not in held]
        self.scratch = TMP / f"improvements_without_the_four_{uuid.uuid4().hex[:8]}.yaml"
        self.scratch.parent.mkdir(parents=True, exist_ok=True)
        self.scratch.write_text(yaml.safe_dump(raw), encoding="utf-8")
        os.environ[improve.ENV_FILE] = str(self.scratch)
        if self.value:
            os.environ[improve.ENV_TRY] = self.value
        else:
            os.environ.pop(improve.ENV_TRY, None)

    def __exit__(self, *_):
        for name, value in ((improve.ENV_TRY, self.had), (improve.ENV_FILE, self.had_file)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        try:
            self.scratch.unlink()
        except OSError:
            pass


class Said:
    """A run as far as the choice needs one: its log."""

    def __init__(self):
        self.lines = []

    def log(self, line: str) -> None:
        self.lines.append(line)


class Stub:
    """A router in the place of fastroute: it is there, and it records what it is handed."""
    NAME = "fastroute"

    def __init__(self, usable: bool = True):
        self.usable = usable
        self.calls = []

    def available(self):
        return self.usable, "a stand-in of the test" if self.usable else "taken away by the test"

    def run(self, board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, judge=None) -> dict:
        self.calls.append({"nets": list(nets), "rules": rules, "judge": judge is not None, "limit": time_limit_s})
        return {"ok": False, "routed_nets": [], "failed_nets": sorted(nets), "notes": ["the stand-in of the test lays nothing"],
                "backend": self.NAME}


def choice(layers, options=None, switches: str = ALL_ON, stub: Stub = None):
    """-> (what `_flow_by_the_plan` gives back, the lines it logged, the switches it asked about)."""
    said, asked, real = Said(), [], improve.on
    stub = stub or Stub()
    real_backend = run_module._backend

    def recording(change_id):
        asked.append(change_id)
        return real(change_id)

    with switched(switches), mock.patch.object(improve, "on", recording), \
            mock.patch.object(run_module, "_backend", lambda name: stub if name == stub.NAME else real_backend(name)):
        found = run_module._flow_by_the_plan(said, dict(options or {}), plan_of(layers))
    return found, said.lines, asked


class TheChoice(unittest.TestCase):
    def test_two_signal_layers_beside_planes_give_the_flow(self):
        stub = Stub()
        found, lines, asked = choice(VIDEO, stub=stub)
        self.assertIsNotNone(found)
        self.assertEqual(found["backend"], "fastroute")
        self.assertIs(found["module"], stub)
        self.assertEqual(found["fact"]["switch"], SWITCH)
        self.assertEqual(found["fact"]["signal_layers"], ["F.Cu", "B.Cu"])
        self.assertEqual(asked, [SWITCH, "L-702", "L-724", "L-762"])
        self.assertEqual(len(lines), 1)
        self.assertIn("with its own passes", lines[0])
        self.assertNotIn("first pass", lines[0])                       # (D-424: the hold is out)
        self.assertIn(SWITCH, lines[0])

    def test_the_router_keeps_its_own_passes_and_its_own_guards(self):
        # D-424, D-428 (2026-12-06): the router held to its first pass, and the guard asked wide - each tried in a row
        # of its own, both out: nothing is asked of the router beyond its own settings
        self.assertEqual(run_module.FLOW_SETTINGS, {})
        found, _lines, _asked = choice(VIDEO)
        rules = {"nets": {"A": {"class": "slow_digital"}},
                 "backend_options": {"fastroute": {"threads": 2}, "freerouting": {"seed": 3}}}
        handed = found["rules"](rules)
        self.assertEqual(handed["backend_options"]["fastroute"], {"threads": 2})
        self.assertEqual(handed["backend_options"]["freerouting"], {"seed": 3})
        self.assertIs(handed["nets"], rules["nets"])
        self.assertEqual(rules["backend_options"], {"fastroute": {"threads": 2}, "freerouting": {"seed": 3}}, "the run's rules stay")
        self.assertEqual(found["rules"]({})["backend_options"], {"fastroute": dict(run_module.FLOW_SETTINGS)})

    def test_with_the_switch_off_nothing_is_done_and_nothing_is_said(self):
        found, lines, asked = choice(VIDEO, switches="L-702,L-724,L-762")
        self.assertIsNone(found)
        self.assertEqual(lines, [])
        self.assertEqual(asked, [SWITCH])                       # asked, and off: no other switch is touched

    def test_other_plans_do_not_ask_the_switch(self):
        for layers in (SIX, THREE_SIGNALS, WITH_A_MIXED_LAYER, TWO_LAYERS, TWO_SIGNALS_ALONE, []):
            found, lines, asked = choice(layers)
            self.assertIsNone(found, layers)
            self.assertEqual((lines, asked), ([], []), layers)

    def test_a_row_that_names_its_router_or_its_nets_is_not_touched(self):
        for options in ({"backend": "own"}, {"backend": "fastroute"}, {"backend": "freerouting"}, {"nets": ["A"]}):
            found, lines, asked = choice(VIDEO, options=options)
            self.assertIsNone(found, options)
            self.assertEqual((lines, asked), ([], []), options)

    def test_where_one_of_the_three_it_needs_is_off_it_does_not_act_and_says_which(self):
        for off in ("L-702", "L-724", "L-762"):
            on = ",".join(switch for switch in ALL_ON.split(",") if switch != off)
            found, lines, _asked = choice(VIDEO, switches=on)
            self.assertIsNone(found, off)
            self.assertEqual(len(lines), 1, off)
            self.assertIn(f"{off} is off", lines[0])
            self.assertIn("it does not act on this run", lines[0])
        found, lines, _asked = choice(VIDEO, switches=SWITCH)
        self.assertIsNone(found)
        self.assertIn("L-702, L-724, L-762 are off", lines[0])

    def test_without_the_router_it_does_not_act_and_says_so(self):
        found, lines, _asked = choice(VIDEO, stub=Stub(usable=False))
        self.assertIsNone(found)
        self.assertEqual(len(lines), 1)
        self.assertIn("fastroute is not available (taken away by the test)", lines[0])


class TheRoutersCommandLine(unittest.TestCase):
    def command(self, rules) -> list:
        settings = dict(_common.options("fastroute", fastroute.DEFAULTS, rules), board_minima=False)
        return fastroute._command({"settings": settings, "dsn": "b.dsn", "ses": "b.ses", "budget_s": 1700.0,
                                   "report": "report.json", "ignore_classes": [], "board_copy": None})

    def test_under_the_flows_settings_fastroute_is_called_with_its_own_passes(self):
        found, _lines, _asked = choice(VIDEO)
        arguments = self.command(found["rules"]({}))
        self.assertEqual(arguments, self.command({}))             # the router's own call: no pass count, its optimizer,
        self.assertNotIn("-mp", arguments)                        # its own starts (D-424: the hold is out)
        self.assertNotIn("--router.optimizer.enabled=false", arguments)
        self.assertFalse([argument for argument in arguments if argument.startswith("--multi-start")])
        self.assertIn("--max-time=1700", arguments)

    def test_without_them_it_is_called_as_it_was(self):
        arguments = self.command({})
        self.assertNotIn("-mp", arguments)
        self.assertNotIn("--router.optimizer.enabled=false", arguments)
        self.assertFalse([argument for argument in arguments if argument.startswith("--multi-start")])

    def test_the_guards_option_is_one_of_the_backends_and_is_off(self):
        self.assertIs(_dsnflow.DEFAULTS["guard_zone_clearance"], False)
        self.assertIs(fastroute.DEFAULTS["guard_zone_clearance"], False)
        with self.assertRaises(_common.BackendError):
            _common.options("fastroute", fastroute.DEFAULTS, {"backend_options": {"fastroute": {"guard_zone": True}}})


HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(4 "In1.Cu" signal)
		(6 "In2.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "GND")
	(net 2 "+5V")
	(net 3 "CLK")
	(net 4 "S")
"""
NETS = {"GND": 1, "+5V": 2, "CLK": 3, "S": 4}
GUARD_RULES = {"crystals": [], "ground_nets": ["GND"],
               "nets": {"CLK": {"class": "clock_crystal", "clearance_mm": 0.2}, "GND": {"class": "gnd", "clearance_mm": 0.2},
                        "+5V": {"class": "power_rail"}, "S": {"class": "slow_digital"}}}
GUARD_PLAN = {"layers": [{"name": "F.Cu", "role": "signal", "reference": "In1.Cu"}, {"name": "In1.Cu", "role": "gnd_plane"},
                         {"name": "In2.Cu", "role": "power_regions"}, {"name": "B.Cu", "role": "signal_no_fast"}]}
# the ground fill on In1.Cu: wide round the track's left half (x up to 26), and from x = 26 on its edge runs 0.2 mm beside
# the track's centre line (y = 20) - room for a guard of the track's width there, not for a wider one
FILL = [(10, 10), (26, 10), (26, 19.8), (40, 19.8), (40, 30), (10, 30)]
TRACK = ((14.0, 20.0), (36.0, 20.0), 0.2)


def pad(ref: str, x: float, y: float, net: str, number: int, size: float = 1.0) -> str:
    tail = f"{number:02d}"
    return f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -2 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 2 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size {size} {size}) (layers "F.Cu") (net {NETS[net]} "{net}") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""


def zone(net: str, layer: str, points, clearance: float, number: int, filled: bool) -> str:
    listed = " ".join(f"(xy {x} {y})" for x, y in points)
    text = f"""	(zone (net {NETS[net]}) (net_name "{net}") (layer "{layer}") (uuid "00000000-0000-4000-8000-00000000a0{number:02d}") (hatch edge 0.5)
		(connect_pads (clearance {clearance})) (min_thickness 0.25) (filled_areas_thickness no)
		(fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5))
		(polygon (pts {listed}))
"""
    if filled:
        text += f'		(filled_polygon (layer "{layer}") (pts {listed}))\n'
    return text + "	)\n"


def board_for_the_guard(zone_clearance: float) -> Path:
    """A four-layer board, 40 x 30 mm: ONE track of the fast net CLK on F.Cu (y = 20, x 14 .. 36) over a ground zone on
    In1.Cu whose fill is written with the file (FILL) and whose own clearance is `zone_clearance`."""
    start, end, width = TRACK
    text = HEAD + zone("GND", "In1.Cu", FILL, zone_clearance, 1, True)
    text += (f'\t(segment (start {start[0]} {start[1]}) (end {end[0]} {end[1]}) (width {width}) (layer "F.Cu") (net 3) '
             f'(uuid "00000000-0000-4000-8000-00000000f001"))\n')
    text += """	(gr_rect (start 5 5) (end 45 35) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"guard_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "guard.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    return path


def guards_on(path: Path, **more) -> list:
    with switched(_adopt.SWITCH):                               # the guards are B-318's: laid where L-702 is on
        found = _adopt.keep_guards(path, Board.load(path), path, ["S"], GUARD_RULES, GUARD_PLAN, **more)
    return sorted((guard for guard in found if guard["pad"] == "the reference under CLK"), key=lambda guard: guard["start"])


class TheGuardAsWideAsTheZoneAsks(unittest.TestCase):
    """The zone keeps 0.4 mm to other copper, the routers keep the net class's 0.2 mm to the guard."""

    def test_as_it_was_the_guard_has_the_tracks_width(self):
        path = board_for_the_guard(0.4)
        for found in (guards_on(path), guards_on(path, zone_clearance=False)):
            self.assertEqual([(guard["net"], guard["layer"], guard["width"]) for guard in found], [("GND", "In1.Cu", 0.2)])
            self.assertEqual((found[0]["start"], found[0]["end"]), ((14.0, 20.0), (36.0, 20.0)))

    def test_asked_wide_it_is_wider_by_twice_the_difference_where_the_fill_holds_it(self):
        found = guards_on(board_for_the_guard(0.4), zone_clearance=True)
        self.assertEqual([guard["width"] for guard in found], [0.64, 0.2])      # 0.2 + 2 x (0.4 - 0.2) + two slacks of 0.02
        wide, narrow = found
        self.assertEqual(wide["start"], (14.0, 20.0))
        # the fill's corner (26, 19.8) is 0.2 mm below the track: a guard of half width 0.32 with its slack ends where the
        # corner is 0.34 mm away - sqrt(0.34^2 - 0.2^2) = 0.275 mm before x = 26
        self.assertAlmostEqual(wide["end"][0], 26.0 - 0.275, places=2)
        self.assertAlmostEqual(narrow["start"][0], wide["end"][0], places=3)
        self.assertEqual(narrow["end"], (36.0, 20.0))
        fill = Polygon(FILL)
        for guard in found:
            body = LineString([guard["start"], guard["end"]]).buffer(guard["width"] / 2.0)
            self.assertTrue(fill.contains(body), "a guard lies in the ground copper of the fill")
            self.assertEqual((guard["start"][1], guard["end"][1]), (20.0, 20.0), "... and exactly under the fast track")

    def test_the_wide_guard_keeps_a_vias_hole_off_the_ground_under_the_track(self):
        """The arithmetic of the finding (video_4layer, 2026-12-06): a router sets a via as near the track as the guard
        lets it - land radius + the class's clearance + the guard's half width from the centre line; KiCad cuts the
        via's hole into the plane with the ZONE's clearance; the judge wants ground under the track's full width."""
        land, class_clearance, zone_clearance, track = 0.445, 0.2, 0.4, TRACK[2]
        wide, narrow = guards_on(board_for_the_guard(zone_clearance), zone_clearance=True)
        for guard, whole in ((wide, True), (narrow, False)):
            centre = land + class_clearance + guard["width"] / 2.0           # the via's centre from the track's centre line
            hole_ends = centre - (land + zone_clearance)                     # ... and where its hole in the plane ends
            self.assertEqual(hole_ends >= track / 2.0, whole, guard["width"])

    def test_a_zone_that_keeps_no_more_than_the_class_gets_the_guard_it_had(self):
        for zone_clearance in (0.2, 0.15):
            found = guards_on(board_for_the_guard(zone_clearance), zone_clearance=True)
            self.assertEqual([guard["width"] for guard in found], [0.2], zone_clearance)


def run_command(argv):
    from pcbx import cli
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main([str(a) for a in argv])
        except SystemExit as leave:
            code = leave.code
    return code, out.getvalue(), err.getvalue()


def board_for_the_stage() -> Path:
    """A four-layer board, 40 x 30 mm, not routed and not filled: a ground zone over the whole of In1.Cu and a +5V zone
    over the whole of In2.Cu (the plan: F.Cu signal, In1.Cu gnd_plane, In2.Cu power_regions, B.Cu signal_no_fast), and
    on F.Cu two pads of the net S, 14 mm apart, and one pad each of GND and +5V."""
    whole = [(5, 5), (45, 5), (45, 35), (5, 35)]
    text = HEAD + pad("R1", 18, 20, "S", 1) + pad("R2", 32, 20, "S", 2) + pad("C1", 12, 12, "GND", 3) + pad("C2", 38, 12, "+5V", 4)
    text += zone("GND", "In1.Cu", whole, 0.4, 1, False) + zone("+5V", "In2.Cu", whole, 0.4, 2, False)
    text += """	(gr_rect (start 5 5) (end 45 35) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"stage_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "flow.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    # the owner's file beside the board: a board without a schematic has no class by which a net is ground or a rail
    (folder / "flow.pcbx.yaml").write_text('classes:\n  GND: gnd\n  "+5V": power_rail\n', encoding="utf-8")
    return path


class ThePlanOfTheStagesBoard(unittest.TestCase):
    def test_the_plan_gives_it_two_signal_layers_beside_planes(self):
        from pcbx import classify, layerplan
        from pcbx.project import Project
        project = Project.open(board_for_the_stage())
        plan = layerplan.plan(project, classify.classify_nets(project))
        self.assertEqual([(layer["name"], layer["role"]) for layer in plan["layers"]], VIDEO)


@unittest.skipIf(QUICK, "slow: three runs of `pcbx route` with KiCad")
class TheStageHandsTheGeneralNetsOver(unittest.TestCase):
    """`pcbx route` itself; fastroute replaced by a stand-in that records what it is handed and lays nothing - so the
    own router lays the general nets behind it, as the stage does where a backend brings nothing."""

    @classmethod
    def setUpClass(cls):
        cls.had = os.environ.get(improve.ENV_TRY)
        held = switched("")                                    # B-378: the flow's four are off unless `route` names
        held.__enter__()                                       # them - also on a tree that keeps one (L-702, D-439)
        cls.addClassCleanup(held.__exit__)
        os.environ.pop(improve.ENV_TRY, None)
        cls.source = board_for_the_stage()

    @classmethod
    def tearDownClass(cls):
        if cls.had is None:
            os.environ.pop(improve.ENV_TRY, None)
        else:
            os.environ[improve.ENV_TRY] = cls.had

    def route(self, switches: str, *more):
        folder = TMP / f"run_{uuid.uuid4().hex[:6]}"
        stub, real_backend, asked, real_on = Stub(), run_module._backend, [], improve.on

        def recording(change_id):                               # (run.json's `used` is the whole process's, not this run's)
            asked.append(change_id)
            return real_on(change_id)

        if switches:
            os.environ[improve.ENV_TRY] = switches
        try:
            with mock.patch.object(improve, "on", recording), \
                    mock.patch.object(run_module, "_backend", lambda name: stub if name == stub.NAME else real_backend(name)):
                code, out, err = run_command(["route", self.source, "--out", folder, "--no-images", "--time-limit", "300", *more])
        finally:
            os.environ.pop(improve.ENV_TRY, None)
        record = json.loads((folder / "run.json").read_text(encoding="utf-8")) if (folder / "run.json").is_file() else {}
        log = (folder / "log.txt").read_text(encoding="utf-8") if (folder / "log.txt").is_file() else ""
        return code, folder, record, log, stub, asked, (out + err)[-800:]

    def test_off_the_run_is_what_it_was(self):
        code, folder, record, log, stub, asked, said = self.route("")
        self.assertIn(code, (0, 1), said)
        self.assertEqual(stub.calls, [])
        self.assertEqual(record["backend"], "own")
        self.assertNotIn("flow", record)
        self.assertEqual(asked.count(SWITCH), 1)                          # a board on which the switch is asked - and off
        self.assertNotIn(SWITCH, log)

    def test_on_the_stage_hands_the_general_nets_to_the_router_with_its_own_passes(self):
        code, folder, record, log, stub, asked, said = self.route(ALL_ON)
        self.assertIn(code, (0, 1), said)
        self.assertEqual(len(stub.calls), 1, said)
        self.assertEqual(asked.count(SWITCH), 1)
        call = stub.calls[0]
        self.assertEqual(call["nets"], ["S"])
        self.assertEqual(call["rules"]["backend_options"]["fastroute"], {})
        self.assertEqual(record["flow"]["settings"], {})
        self.assertTrue(call["judge"], "L-702: the stage's own question goes to the adoption with it")
        self.assertEqual(record["backend"], "fastroute")
        self.assertEqual(record["flow"]["switch"], SWITCH)
        self.assertEqual(record["flow"]["signal_layers"], ["F.Cu", "B.Cu"])
        self.assertIn("the general nets go to fastroute with its own passes", log)
        self.assertNotIn("backend_options", json.loads((folder / "rules.json").read_text(encoding="utf-8")))
        # the stand-in laid nothing: the own router laid the net behind it, and the judge took the board
        self.assertEqual(record["connections_open"], 0, said)
        self.assertEqual(record["gate"], {"ok": True, "breaks": []})

    def test_a_row_that_names_its_router_is_not_touched(self):
        code, folder, record, log, stub, asked, said = self.route(ALL_ON, "--backend", "own")
        self.assertIn(code, (0, 1), said)
        self.assertEqual(stub.calls, [])
        self.assertEqual(record["backend"], "own")
        self.assertNotIn(SWITCH, asked)
        self.assertNotIn(SWITCH, log)


if __name__ == "__main__":
    unittest.main()
