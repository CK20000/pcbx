"""
C-605 (F6-1) - the owner's current of a net and the manufacturing minima of a board are set and taken back through
`pcbx params --set / --reset`, in v1's own sections of the user file, and what follows from them says so.

  * THE MINIMA (`fab.*`): the record carries the factory's own limit of the profile as its FLOOR ('never set a rule
    below these', knowledge/preferences.yaml); an owner's minimum of `manufacturing:` stands above or below the
    profile's, never below that floor; a word is no minimum; `via_in_pad` takes true, false and tabs; the nominal
    track is never thinner than the least one - the profile's own nominal is RAISED to an owner's stricter least
    width (the CHECKER's probe), only an owner's nominal below the least width is refused; every minimum made
    stricter, alone and all together, is taken by `pcbx params` and by a run; a run with such a line below the floor ends as an input that cannot
    be used - with the switch V2-PARAMS on; with it off the run is v1's, and a board without such lines gets the
    same rules either way;
  * A CURRENT (`rules.current`): with the owner's current in `currents:` the net's width is IPC-2152's for THAT
    current and its record says whose current it is; so do the via count, the stub and the neck; without the owner's
    word none of them says so;
  * THE COMMAND: `--set rules.current@net=<net> <A>` writes ONE line of `currents:`, `--set fab.<name> <value>` ONE
    line of `manufacturing:` - first on the copy, taken by the registry, then into the owner's file, whose other
    bytes stay; `--reset` takes the line out; refused with exit code 2 and the file as it was: a net the board does
    not have, a current that is no number above 0 A, a key that names no net or a minimum that is none, a minimum
    below the factory's limit;
  * A BOARD WHOSE CURRENTS STAND IN knowledge/boards/<stem>.yaml (the owner's H743): the line beside the project
    wins for its net; after `--reset` the knowledge file's word stands again and the command says so.

With KiCad (the netlist of the copies).
"""
import contextlib
import io
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

import yaml

from pcbx import classify, cli, improve, kicad, layerplan, params, rules as rules_module
from pcbx.params import owner, values
from pcbx.project import Project
from pcbx.rules import currents as currents_module
from pcbx.run import InputError

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_params_inputs_{uuid.uuid4().hex[:8]}"
REGISTRY = {entry["name"]: entry for entry in json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))}
SWITCH = "V2-PARAMS"
SIX, TWO, OWNERS = "synth_g4_6layer", "synth_led_2layer", "h743_fc"


def setUpModule():
    try:
        kicad.find()
    except kicad.KiCadError as error:
        raise unittest.SkipTest(f"no KiCad here: {error}")
    TMP.mkdir(parents=True, exist_ok=True)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


@contextlib.contextmanager
def switched(on: bool):
    """The switch V2-PARAMS on (tried) or off (neither kept nor tried), whatever this tree has kept."""
    kept = [name for name in improve.active()["kept"] if name != SWITCH]
    scratch = TMP / f"improvements_{uuid.uuid4().hex[:6]}.yaml"
    scratch.write_text(yaml.safe_dump({"kept": kept, "reverted": [], "overrides": {}}), encoding="utf-8")
    tried = [name for name in improve.trying() if name != SWITCH] + ([SWITCH] if on else [])
    with mock.patch.dict(os.environ, {"PCBX_IMPROVEMENTS_FILE": str(scratch), "PCBX_TRY": ",".join(tried)}):
        yield


def a_copy(name: str, folder: str, user: dict = None) -> Project:
    """A working copy of a registry board, with `user` as its <stem>.pcbx.yaml."""
    project = Project.open(ROOT / REGISTRY[name]["pcb"]).copy_to(TMP / folder / "work")
    if user is not None:
        (project.dir / f"{project.name}.pcbx.yaml").write_text(yaml.safe_dump(user, sort_keys=False), encoding="utf-8")
    return project


def derived(project: Project) -> dict:
    """v1's engine on a project, as a stage runs it: classes, currents, layer plan, rules."""
    classes = classify.classify_nets(project)
    currents = currents_module.estimate(project, classes)
    plan = layerplan.plan(project, classes)
    return {"classes": classes, "currents": currents, "plan": plan, "rules": rules_module.derive(project, classes, currents, plan=plan)}


def pcbx(*argv):
    """python -m pcbx ... in this process -> (exit code, the ONE document, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main([str(a) for a in argv])
    lines = out.getvalue().splitlines()
    assert len(lines) == 1, f"stdout holds {len(lines)} lines, not one document: {out.getvalue()[:400]}"
    return code, json.loads(lines[0]), err.getvalue()


def record_of(document: dict, key: str, **scope) -> dict:
    return next(one for one in document["result"]["parameters"] if one["key"] == key
                and all(one["scope"].get(word) == value for word, value in scope.items()))


# =================================================================================== the minima
class TheMinima(unittest.TestCase):
    def context(self, name: str, folder: str, manufacturing: dict = None) -> params.Context:
        user = None if manufacturing is None else {"manufacturing": manufacturing}
        with switched(False):                                # the records alone: no run honours anything here
            return params.Context.open(a_copy(name, folder, user=user))

    def test_the_factory_s_own_limit_is_the_floor_of_a_minimum(self):
        six, two = self.context(SIX, "floor_six"), self.context(TWO, "floor_two")
        track = params.resolve("fab.track", six)
        self.assertEqual((track.value, track.origin), (0.1, "fab"))
        self.assertEqual(track.floor, {"value": 0.09, "what": "the factory's own limit for 1 oz copper",
                                       "source": "knowledge/preferences.yaml manufacturing.profiles.jlcpcb.factory_limits.track_space_1oz_mm"})
        self.assertEqual(params.resolve("fab.track", two).floor["value"], 0.1, "a two-layer board: the factory's 0.10 mm")
        floors = {key: (params.resolve(key, six).floor or {}).get("value") for key, *_rest in values.FAB}
        self.assertEqual(floors, {"fab.track": 0.09, "fab.track_nominal": 0.1, "fab.clearance": 0.09, "fab.via_diameter": 0.25,
                                  "fab.via_drill": 0.15, "fab.hole_to_hole": 0.2, "fab.hole_to_copper": None,
                                  "fab.copper_to_edge": 0.2, "fab.via_in_pad": None})
        self.assertEqual(params.resolve("fab.track_nominal", six).floor["source"], "fab.track")

    def test_the_owner_s_minimum_stands_above_or_below_the_profile_s_never_below_the_floor(self):
        context = self.context(SIX, "own_minima", {"clearance_mm": 0.2, "via_drill_mm": 0.15, "via_in_pad": "tabs"})
        clearance, drill, in_pad = (params.resolve(key, context) for key in ("fab.clearance", "fab.via_drill", "fab.via_in_pad"))
        self.assertEqual((clearance.value, clearance.origin, clearance.calculated), (0.2, "owner", 0.1))     # above the profile's
        self.assertEqual((drill.value, drill.origin, drill.calculated), (0.15, "owner", 0.2))               # below it, AT the floor
        self.assertEqual((in_pad.value, in_pad.origin, in_pad.calculated), ("tabs", "owner", False))
        self.assertIn("the profile 'jlcpcb' says 0.1 mm", clearance.reason)
        for manufacturing, key, said in (
                ({"track_mm": 0.05}, "fab.track", "fab.track: the owner's value 0.05 mm is below the factory's own limit for 1 oz copper: 0.09 mm"),
                ({"via_drill_mm": 0.1}, "fab.via_drill", "is below the factory's own limit: 0.15 mm"),
                ({"track_nominal_mm": 0.08}, "fab.track_nominal", "is below the least track width pcbx designs to (fab.track): 0.1 mm"),
                ({"clearance_mm": "wide"}, "fab.clearance", "fab.clearance: the owner's value 'wide' is no number - the value is a number in mm"),
                ({"via_in_pad": "maybe"}, "fab.via_in_pad", "fab.via_in_pad: the owner's value 'maybe' is none of true, false, tabs")):
            with self.subTest(manufacturing=manufacturing):
                context = self.context(SIX, f"refused_{key.replace('.', '_')}", manufacturing)
                with self.assertRaises(params.ParamError) as refused:
                    params.resolve(key, context)
                self.assertIn(said, str(refused.exception))

    def test_a_run_with_a_minimum_below_the_floor_ends_as_an_input_that_cannot_be_used(self):
        project = a_copy(SIX, "run_below", user={"manufacturing": {"clearance_mm": 0.05}})
        with switched(True), self.assertRaises(InputError) as stopped:
            derived(project)
        self.assertIn("fab.clearance: the owner's value 0.05 mm is below the factory's own limit", str(stopped.exception))
        with switched(True):
            taken = derived(a_copy(SIX, "run_above", user={"manufacturing": {"clearance_mm": 0.2}}))
        self.assertEqual({entry["clearance_mm"] for entry in taken["rules"]["nets"].values()}, {0.2}, "every net keeps the owner's 0.2 mm")

    def test_a_least_track_width_stricter_than_the_profile_s_nominal_lifts_the_nominal(self):
        """The CHECKER's probe of 2026-12-07 (it failed C-605's first candidate): `manufacturing: track_mm: 0.2` written by
        hand, where the profile's nominal track is 0.15 mm. A stricter minimum weakens nothing: the profile's own nominal
        is raised to the owner's least width and says so; only an OWNER's nominal below the least width is refused -
        and a run with such a file derives its rules, no net thinner than the owner's least width."""
        stricter = self.context(SIX, "stricter_track", {"track_mm": 0.2})
        least, nominal = params.resolve("fab.track", stricter), params.resolve("fab.track_nominal", stricter)
        self.assertEqual((least.value, least.origin, least.calculated), (0.2, "owner", 0.1))
        self.assertEqual((nominal.value, nominal.origin, nominal.rule), (0.2, "calculated", "the larger of the two"))
        self.assertEqual(nominal.reason, "the profile 'jlcpcb' says 0.15 mm - raised to the owner's least track width, 0.2 mm "
                                         "(fab.track): no track of a signal net is thinner than the least one")
        self.assertEqual([(entry["value"], entry.get("origin")) for entry in nominal.trail], [(0.15, None), (0.2, "owner")])
        self.assertEqual(nominal.floor, {"value": 0.2, "what": "the least track width pcbx designs to (fab.track)", "source": "fab.track"})
        found = values.minima(stricter)
        self.assertEqual((found["track_mm"], found["track_nominal_mm"]), (0.2, 0.2))
        plain = params.resolve("fab.track_nominal", self.context(SIX, "nominal_plain"))
        self.assertEqual((plain.value, plain.origin, plain.reason), (0.15, "fab", "the profile 'jlcpcb': track width of a signal net nothing "
                                                                     "else is known about"))
        both = params.resolve("fab.track_nominal", self.context(SIX, "stricter_both", {"track_mm": 0.2, "track_nominal_mm": 0.25}))
        self.assertEqual((both.value, both.origin, both.calculated), (0.25, "owner", 0.15))
        with self.assertRaises(params.ParamError) as refused:           # his two words contradict each other
            params.resolve("fab.track_nominal", self.context(SIX, "nominal_below", {"track_mm": 0.2, "track_nominal_mm": 0.18}))
        self.assertIn("fab.track_nominal: the owner's value 0.18 mm is below the least track width pcbx designs to (fab.track): 0.2 mm",
                      str(refused.exception))
        project = a_copy(SIX, "stricter_run", user={"manufacturing": {"track_mm": 0.25}})
        with switched(True):                                 # the run the first candidate ended with exit 2
            rules = derived(project)["rules"]
            code, document, stderr = pcbx("params", project.pcb_path, "--short", "--key", "fab")
        self.assertGreaterEqual(min(min(entry["width_mm"].values()) for entry in rules["nets"].values() if entry.get("width_mm")),
                                0.25, "no net is thinner than the owner's least width")
        self.assertEqual((code, document["errors"]), (0, []), stderr)
        self.assertEqual((record_of(document, "fab.track")["value"], record_of(document, "fab.track_nominal")["value"]), (0.25, 0.25))

    def test_every_minimum_made_stricter_is_taken_alone_and_all_together(self):
        """A stricter minimum weakens nothing and must stop nothing: each numeric minimum 0.1 mm above the profile's, alone
        and all together - `pcbx params` reads every record with the owner's value, a run derives its rules, and the
        rules hold the owner's least width and clearance. (That such a file gives the SAME rules as the tree without
        this task is measured across two copies, not here: scratch/c605_rules_dump.py in the task's result.)"""
        base = self.context(SIX, "stricter_base")
        profile = {name: params.resolve(key, base).value for key, name, unit, _what, _limit in values.FAB if unit == "mm"}
        self.assertEqual(len(profile), 8)
        stricter = {name: round(value + 0.1, 4) for name, value in profile.items()}
        for manufacturing in [{name: value} for name, value in stricter.items()] + [stricter]:
            name = "all" if len(manufacturing) > 1 else next(iter(manufacturing))
            with self.subTest(manufacturing=name):
                project = a_copy(SIX, f"stricter_{name}", user={"manufacturing": manufacturing})
                with switched(True):
                    rules = derived(project)["rules"]
                    code, document, stderr = pcbx("params", project.pcb_path, "--short", "--key", "fab")
                self.assertEqual((code, document["errors"]), (0, []), stderr)
                for key, minimum, _unit, _what, _limit in values.FAB:
                    if minimum in manufacturing:
                        record = record_of(document, key)
                        self.assertEqual((record["value"], record["origin"]), (manufacturing[minimum], "owner"), key)
                self.assertGreaterEqual(record_of(document, "fab.track_nominal")["value"], record_of(document, "fab.track")["value"])
                nets = rules["nets"].values()
                if "track_mm" in manufacturing:
                    self.assertGreaterEqual(min(min(entry["width_mm"].values()) for entry in nets if entry.get("width_mm")),
                                            manufacturing["track_mm"])
                if "clearance_mm" in manufacturing:
                    self.assertGreaterEqual(min(entry["clearance_mm"] for entry in nets), manufacturing["clearance_mm"])

    def test_with_the_switch_off_a_run_is_v1_s_and_a_board_without_such_lines_never_meets_the_code(self):
        """V2-PARAMS off: the stage runs as v1.0.0 does - the floor of a minimum is the registry's, and the registry is
        not asked. And with the switch ON a board whose owner wrote no such line gets the rules it gets with it off."""
        with switched(False):                                # v1 takes the owner's `manufacturing:` word as it stands
            as_v1 = derived(a_copy(SIX, "off_below", user={"manufacturing": {"clearance_mm": 0.05}}))
        self.assertTrue(as_v1["rules"]["nets"])
        project = a_copy(SIX, "no_such_lines")
        with switched(False):
            off = derived(project)["rules"]
        with switched(True):
            on = derived(project)["rules"]
        for rules in (off, on):
            rules.pop("generated")                           # the clock of the run, nothing of the board
        self.assertEqual(json.dumps(on, sort_keys=True, default=str), json.dumps(off, sort_keys=True, default=str))


# =================================================================================== a current
class ACurrent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with switched(False):
            cls.base = params.Context.open(a_copy(SIX, "current_base"))
            nets = cls.base.rules["nets"]
            cls.power = sorted(net for net, entry in nets.items() if entry["amps"])[0]
            cls.layer = list(nets[cls.power]["width_mm"])[0]
            cls.amps = 6.0
            cls.owned = params.Context.open(a_copy(SIX, "current_owned", user={"currents": {cls.power: cls.amps}}))

    def test_the_width_is_ipc_2152_s_for_the_owner_s_current_and_says_whose_it_is(self):
        current = params.resolve("rules.current", self.owned, net=self.power)
        self.assertEqual((current.value, current.origin), (self.amps, "owner"))
        width = params.resolve("route.track_width", self.owned, net=self.power, layer=self.layer)
        before = params.resolve("route.track_width", self.base, net=self.power, layer=self.layer)
        self.assertGreater(width.value, before.value)
        self.assertEqual(width.value, self.owned.rules["nets"][self.power]["width_mm"][self.layer])          # the engine's own number
        self.assertTrue(width.reason.startswith(f"IPC-2152: the owner's 6 A at "), width.reason)
        by_current = next(entry for entry in width.trail if entry["what"].startswith("IPC-2152"))
        self.assertEqual(by_current["inputs"]["current"], {"value": self.amps, "unit": "A", "origin": "owner", "source": "rules.current"})
        self.assertNotIn("the owner's", before.reason)

    def test_the_via_count_the_stub_and_what_else_follows_say_so_too(self):
        count = params.resolve("route.via_count", self.owned, net=self.power)
        self.assertTrue(count.reason.startswith("the owner's 6 A over "), count.reason)
        self.assertEqual(count.trail[-1]["origin"], "owner")
        self.assertGreaterEqual(count.value, params.resolve("route.via_count", self.base, net=self.power).value)
        stub = params.resolve("route.stub_width", self.owned, net=self.power, layer=self.layer)
        self.assertTrue(stub.reason.endswith(" - it follows the owner's current of the net, 6 A"), stub.reason)
        self.assertEqual(stub.trail[-1], {"what": "the net's current, which the widths of the net are sized for", "value": self.amps,
                                          "unit": "A", "origin": "owner", "source": "rules.current"})
        plain = params.resolve("route.stub_width", self.base, net=self.power, layer=self.layer)
        self.assertNotIn("the owner's", plain.reason)
        self.assertEqual(plain.trail[-1]["source"], "rules.current", "the trail names the current whoever said it")
        self.assertNotEqual(plain.trail[-1]["origin"], "owner")
        necks = [(net, pad) for net, entry in self.owned.rules["nets"].items() for pad in entry.get("neck") or {} if net == self.power]
        for net, pad in necks[:2]:
            neck = params.resolve("route.neck_width", self.owned, net=net, pad=pad)
            self.assertTrue(neck.reason.endswith(" - it follows the owner's current of the net, 6 A"), neck.reason)


# =================================================================================== the command
class TheCommand(unittest.TestCase):
    def test_a_current_is_set_changed_and_taken_back(self):
        with switched(True):
            project = a_copy(SIX, "command_current")
            user_file = project.dir / f"{project.name}.pcbx.yaml"
            there = sorted(path.name for path in project.dir.iterdir())
            code, document, stderr = pcbx("params", project.pcb_path, "--short")
            self.assertEqual(code, 0, stderr)
            net = sorted(one["scope"]["net"] for one in document["result"]["parameters"] if one["key"] == "rules.current")[0]
            layer = record_of(document, "route.track_width", net=net)["scope"]["layer"]
            estimate = record_of(document, "rules.current", net=net)
            width_before = record_of(document, "route.track_width", net=net, layer=layer)["value"]
            key = f"rules.current@net={net}"
            code, document, stderr = pcbx("params", project.pcb_path, "--short", "--set", key, 6)
            self.assertEqual((code, document["errors"]), (0, []), stderr)
            self.assertEqual(document["result"]["changed"], [{"key": key, "value": 6, "was": None, "file": str(user_file)}])
            self.assertEqual(user_file.read_text(encoding="utf-8"),
                             "currents:        # the current a net carries, in A: the owner's word, it stands before every estimate "
                             f"of pcbx\n  {json.dumps(net)}: 6\n")
            current, width = record_of(document, "rules.current", net=net), record_of(document, "route.track_width", net=net, layer=layer)
            self.assertEqual((current["value"], current["origin"]), (6.0, "owner"))
            self.assertGreater(width["value"], width_before)
            self.assertTrue(width["reason"].startswith("IPC-2152: the owner's 6 A at "), width["reason"])
            self.assertTrue(record_of(document, "route.via_count", net=net)["reason"].startswith("the owner's 6 A over "))
            code, document, _stderr = pcbx("params", project.pcb_path, "--short", "--set", key, 4.5)       # the line changes in place
            self.assertEqual((code, document["result"]["changed"][0]["was"]), (0, 6))
            self.assertEqual(yaml.safe_load(user_file.read_text(encoding="utf-8")), {"currents": {net: 4.5}})
            before = user_file.read_bytes()
            for wrong, said in ((("rules.current@net=NO_SUCH_NET", "1"), "the board has no net 'NO_SUCH_NET'"),
                                ((key, "0"), "a current is a number above 0 A, not 0"),
                                ((key, "-2"), "a current is a number above 0 A, not -2"),
                                ((key, "much"), "a current is a number above 0 A, not 'much'"),
                                (("rules.current", "2"), "a current is the current of ONE net - rules.current@net=<its name>"),
                                ((f"rules.current@layer=F.Cu,net={net}", "2"), "a current is the current of ONE net"),
                                (("fab.nothing", "0.2"), "the manufacturing minima of a board are fab.clearance, fab.copper_to_edge"),
                                (("fab.track@net=" + net, "0.2"), "one value each"),
                                (("fab.track", "0.05"), "is below the factory's own limit"),
                                (("fab.clearance", "wide"), "'wide' is no number")):
                code, document, stderr = pcbx("params", project.pcb_path, "--set", *wrong)
                self.assertEqual((code, document["errors"][0]["code"], document["result"]), (2, "input", None), wrong)
                self.assertIn(said, document["errors"][0]["message"], wrong)
                self.assertNotIn("params_", document["errors"][0]["message"], wrong)
                self.assertEqual(user_file.read_bytes(), before, wrong)                      # not taken: the file is left as it is
            code, document, _stderr = pcbx("params", project.pcb_path, "--short", "--reset", key)
            self.assertEqual((code, document["result"]["changed"]), (0, [{"key": key, "value": None, "was": 4.5, "file": str(user_file)}]))
            back = record_of(document, "rules.current", net=net)
            self.assertEqual((back["value"], back["origin"]), (estimate["value"], estimate["origin"]))    # pcbx's estimate stands again
            self.assertEqual(record_of(document, "route.track_width", net=net, layer=layer)["value"], width_before)
            self.assertEqual(document["warnings"], [warning for warning in document["warnings"] if not warning.startswith("--reset")])
            self.assertEqual(yaml.safe_load(user_file.read_text(encoding="utf-8")), {"currents": {}}, "an empty block is never left: {}")
        self.assertEqual(sorted(path.name for path in project.dir.iterdir()), sorted(there + [user_file.name]))

    def test_a_minimum_is_set_and_taken_back_and_the_rules_follow(self):
        with switched(True):
            project = a_copy(SIX, "command_minimum", user={"voltages": {"+5V": 5.0}})
            user_file = project.dir / f"{project.name}.pcbx.yaml"
            before = user_file.read_text(encoding="utf-8")
            code, document, stderr = pcbx("params", project.pcb_path, "--short", "--set", "fab.clearance", 0.2)
            self.assertEqual((code, document["errors"]), (0, []), stderr)
            self.assertEqual(document["result"]["changed"], [{"key": "fab.clearance", "value": 0.2, "was": None, "file": str(user_file)}])
            self.assertEqual(user_file.read_text(encoding="utf-8"),
                             before + "\nmanufacturing:        # the manufacturing minima of this board: the owner's word in place of "
                                      "the profile's\n  clearance_mm: 0.2\n")
            minimum = record_of(document, "fab.clearance")
            self.assertEqual((minimum["value"], minimum["origin"], minimum["calculated"]), (0.2, "owner", 0.1))
            clearances = {one["value"] for one in document["result"]["parameters"] if one["key"] == "route.clearance"}
            self.assertEqual(clearances, {0.2}, "every net's clearance follows the owner's minimum")
            code, document, _stderr = pcbx("params", project.pcb_path, "--short", "--set", "fab.via_in_pad", "tabs",
                                           "--set", "fab.via_drill", 0.15)
            self.assertEqual(code, 0, document["errors"])
            self.assertEqual(yaml.safe_load(user_file.read_text(encoding="utf-8"))["manufacturing"],
                             {"clearance_mm": 0.2, "via_in_pad": "tabs", "via_drill_mm": 0.15})
            code, document, _stderr = pcbx("params", project.pcb_path, "--short", "--reset", "fab.clearance", "--reset", "fab.via_in_pad",
                                           "--reset", "fab.via_drill", "--reset", "fab.track")
            self.assertEqual(code, 0)
            self.assertEqual([(entry["key"], entry["was"]) for entry in document["result"]["changed"]],
                             [("fab.clearance", 0.2), ("fab.via_in_pad", "tabs"), ("fab.via_drill", 0.15), ("fab.track", None)])
            self.assertIn("--reset fab.track: the file had no such entry", document["warnings"])
            self.assertEqual((record_of(document, "fab.clearance")["value"], record_of(document, "fab.clearance")["origin"]), (0.1, "fab"))
            self.assertEqual(yaml.safe_load(user_file.read_text(encoding="utf-8")), {"voltages": {"+5V": 5.0}, "manufacturing": {}})
            self.assertTrue(user_file.read_text(encoding="utf-8").startswith(before))        # what the owner wrote: byte for byte
            # the CHECKER's probe through the command: a least track width above the profile's nominal is taken with ONE
            # --set (the first candidate wanted the nominal raised first) and the nominal follows it; back with --reset
            code, document, stderr = pcbx("params", project.pcb_path, "--short", "--key", "fab", "--set", "fab.track", 0.2)
            self.assertEqual((code, document["errors"]), (0, []), stderr)
            nominal = record_of(document, "fab.track_nominal")
            self.assertEqual((record_of(document, "fab.track")["value"], nominal["value"], nominal["origin"]), (0.2, 0.2, "calculated"))
            self.assertIn("raised to the owner's least track width, 0.2 mm", nominal["reason"])
            held = user_file.read_bytes()
            code, document, _stderr = pcbx("params", project.pcb_path, "--set", "fab.track_nominal", 0.18)
            self.assertEqual((code, document["errors"][0]["code"], user_file.read_bytes()), (2, "input", held))
            self.assertIn("is below the least track width pcbx designs to (fab.track): 0.2 mm", document["errors"][0]["message"])
            code, document, _stderr = pcbx("params", project.pcb_path, "--short", "--key", "fab", "--reset", "fab.track")
            nominal = record_of(document, "fab.track_nominal")
            self.assertEqual((code, record_of(document, "fab.track")["value"], nominal["value"], nominal["origin"]), (0, 0.1, 0.15, "fab"))

    def test_on_a_board_whose_currents_stand_in_the_knowledge_file_the_line_beside_the_project_wins(self):
        """The owner's H743: knowledge/boards/H743_FC.yaml gives /5V_SYS 0.8 A. A line of <stem>.pcbx.yaml beside the
        project wins for the net; when it is taken out again the knowledge file's word stands, and the command says so."""
        with switched(True):
            project = a_copy(OWNERS, "command_h743")
            user_file = project.dir / f"{project.name}.pcbx.yaml"
            knowledge_file = ROOT / "knowledge" / "boards" / f"{project.name}.yaml"
            knowledge = knowledge_file.read_bytes()
            key = "rules.current@net=/5V_SYS"
            code, document, stderr = pcbx("params", project.pcb_path, "--short", "--net", "/5V_SYS", "--set", key, 1.5)
            self.assertEqual((code, document["errors"]), (0, []), stderr)
            self.assertEqual(yaml.safe_load(user_file.read_text(encoding="utf-8")), {"currents": {"/5V_SYS": 1.5}})
            current = record_of(document, "rules.current", net="/5V_SYS")
            self.assertEqual((current["value"], current["origin"]), (1.5, "owner"))
            self.assertIn(f"{project.name}.pcbx.yaml", current["reason"])
            others = record_of(document, "rules.current", net="/5V_BEC")
            self.assertEqual((others["value"], others["origin"]), (3.0, "owner"), "the other nets keep the knowledge file's word")
            code, document, _stderr = pcbx("params", project.pcb_path, "--short", "--reset", key)
            self.assertEqual((code, document["result"]["changed"][0]["was"]), (0, 1.5))
            back = record_of(document, "rules.current", net="/5V_SYS")
            self.assertEqual((back["value"], back["origin"]), (0.8, "owner"))
            said = [warning for warning in document["warnings"] if warning.startswith(f"--reset {key}: ")]
            self.assertEqual(len(said), 1, document["warnings"])
            self.assertIn("still says 0.8 A for it - that word stands", said[0])
            self.assertIn("knowledge/boards/H743_FC.yaml", said[0])
            self.assertEqual(knowledge_file.read_bytes(), knowledge, "pcbx never writes the knowledge file")


if __name__ == "__main__":
    unittest.main()
