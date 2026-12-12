"""
C-601 (F6-1) - v1's own values as records of the registry, `pcbx params`, and the owner's values honoured by the run.

  * every width, clearance and via of every net of a board is a record whose VALUE is v1's - what pcbx.rules.derive
    returns, the content of rules.json - compared number by number on synth_g4_6layer (six layers, nets with a
    current) and synth_led_2layer; each record has an origin of the seven, a reason, a trail whose candidates name
    their sources, and its floor; `params.problems` finds nothing; so are the stub width on every layer, the allowed
    layers, the via budget, the neck at a narrow pad and the width, gap and impedance of every differential pair
    (the last two kinds also from rules written by hand: a small board may hold none);
  * the IPC-2152 candidate of a net with a current carries every input v1 used: the frozen hand calculation
    (bench/reference_calc.py) gives the same width from the record alone, within 5 %;
  * `rules.current` hands on v1's basis and the owner's `currents:` is "owner"; `fab.*` are the profile's minima and
    the owner's `manufacturing:` of the board; `rules.temperature_rise` is 10 K, assumed;
  * a key nobody declared cannot be read; an entry under `parameters:` for a value whose owner's word stands
    elsewhere is refused with the place - also for a number of the knowledge base (pcbx.params.known; its own
    test is test_params_known.py), which is listed with the board's values, each once;
  * `pcbx params <project>`: ONE JSON document with EVERY value - one record for each scope the board has -,
    `--check` passes on a clean board and fails (exit code 1) on an owner's entry that names nothing; --key, --net
    and --short narrow it; the project is not written and no scratch folder stays;
  * THE OWNER'S VALUE IS HONOURED BY THE RUN (switch V2-PARAMS on): `parameters:` of <stem>.pcbx.yaml - a width for
    a net on every layer, a width on one layer, a clearance, a via drill, a temperature rise - stand in what
    pcbx.rules.derive returns, are marked there (`owner` of the net, `owner_values`), reach the rules pcbx writes
    for KiCad, and their records say "owner" with what was calculated beside it; rules_report.md lists them;
  * a value below its floor, a slip of the pen, a value given in the wrong place and two rises for one run end as an
    input that cannot be used (InputError, exit code 2) with the reason - nothing is weakened;
  * with the switch off `parameters:` change nothing; a board whose owner says nothing never meets the switch.

Needs KiCad (the netlist of a board is KiCad's).
"""
import contextlib
import hashlib
import importlib.util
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
from pcbx.params import values
from pcbx.project import Project
from pcbx.rules import currents as currents_module
from pcbx.run import InputError

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_params_values_{uuid.uuid4().hex[:8]}"
REGISTRY = {entry["name"]: entry for entry in json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))}
SWITCH = "V2-PARAMS"
SIX, TWO = "synth_g4_6layer", "synth_led_2layer"

_spec = importlib.util.spec_from_file_location("reference_calc", ROOT / "bench" / "reference_calc.py")
reference = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reference)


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


def sha_of_folder(folder: Path) -> dict:
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def pcbx(*argv):
    """python -m pcbx ... in this process -> (exit code, the ONE document, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main([str(a) for a in argv])
    lines = out.getvalue().splitlines()
    assert len(lines) == 1, f"stdout holds {len(lines)} lines, not one document: {out.getvalue()[:400]}"
    return code, json.loads(lines[0]), err.getvalue()


# =================================================================================== the values are v1's
class V1sValues(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = {}
        with switched(False):
            for name in (SIX, TWO):
                cls.contexts[name] = params.Context.open(a_copy(name, f"values_{name}"))

    def test_every_width_clearance_and_via_is_v1_s_number_with_its_reason(self):
        read = 0
        for name, context in self.contexts.items():
            nets = context.rules["nets"]
            self.assertGreater(len(nets), 2, name)
            for net, entry in nets.items():
                for layer, width in entry["width_mm"].items():
                    record = params.resolve("route.track_width", context, net=net, layer=layer)
                    self.assertEqual((record.value, record.unit), (width, "mm"), f"{name} {net} {layer}")
                    self.assertEqual(record.floor["value"], entry["width_min_mm"][layer], f"{name} {net} {layer}")
                    self.assertLessEqual(record.floor["value"], record.value)
                self.assertEqual(params.resolve("route.clearance", context, net=net).value, entry["clearance_mm"], f"{name} {net}")
                via = {part: params.resolve(f"route.via_{part}", context, net=net).value for part in ("diameter", "drill", "count")}
                self.assertEqual(via, {part: entry["via"][part] for part in via}, f"{name} {net}")
                self.assertEqual(params.resolve("route.via", context, net=net).value, via)
                self.assertEqual(params.resolve("route.via_diameter", context, net=net).floor["value"], entry["via"]["smallest"]["diameter"])
                self.assertEqual(params.resolve("route.via_drill", context, net=net).floor["value"], entry["via"]["smallest"]["drill"])
            records = context.records()
            read += len(records)
            self.assertEqual(params.problems(records), [], name)
            for record in records:
                where = f"{name} {record.key}({params.scope_text(record.scope)})"
                self.assertIn(record.origin, params.ORIGINS, where)
                self.assertTrue(record.reason and record.group and record.what, where)
                self.assertTrue(record.trail, where)
                for candidate in record.trail:
                    self.assertTrue(candidate.get("what") and candidate.get("source") and "value" in candidate, f"{where}: {candidate}")
        self.assertGreater(read, 150)                                           # two boards, every net, every layer

    def test_a_width_from_a_current_carries_every_input_and_recomputes_by_hand(self):
        context = self.contexts[SIX]
        with_current = {net: entry for net, entry in context.rules["nets"].items() if entry["amps"]}
        self.assertTrue(with_current, "the board has no net with a current: the test has lost its board")
        checked = 0
        for net, entry in with_current.items():
            for layer, item in entry["width_inputs"].items():
                record = params.resolve("route.track_width", context, net=net, layer=layer)
                (candidate,) = [one for one in record.trail if one["what"].startswith("IPC-2152")]
                given = {name: one["value"] for name, one in candidate["inputs"].items()}
                hand = reference.ipc2152_width_mm(given["current"], given["temperature rise"], given["copper thickness of the layer"],
                                                  given["board thickness"], given["area of that plane"], given["distance to it"],
                                                  given["reading of the chart"])
                self.assertLessEqual(abs(candidate["value"] - hand["width_mm"]), 0.05 * hand["width_mm"] + 1e-4, f"{net} {layer}")
                self.assertEqual((given["current"], given["temperature rise"]), (entry["amps"], context.rules["dt_k"]))
                self.assertIn("117.555", candidate["formula"])
                self.assertIn("IPC-2152", candidate["source"])
                self.assertEqual(candidate["inputs"]["current"]["origin"], params.resolve("rules.current", context, net=net).origin)
                checked += 1
                if record.origin == "calculated":
                    self.assertGreaterEqual(record.value, hand["width_mm"] - 1e-9)             # rounded UP to 0.01 mm
                    self.assertIn(f"{entry['amps']:g} A", record.reason)
            count = params.resolve("route.via_count", context, net=net)
            self.assertEqual(count.value, reference.via_count(entry["amps"], entry["via"]["drill"], 18.0, context.rules["dt_k"]), net)
            self.assertIn("IPC-2152 on the barrel", count.trail[0]["what"])
        self.assertGreater(checked, 5)

    def test_the_candidate_that_decides_is_the_record_s_origin(self):
        """A net of numbers written here (no board): which of the four candidates gives the width says the origin."""
        item = {"current_a": 3.0, "dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "plane_layer": None, "plane_dist_mm": None,
                "plane_area_in2": None, "mode": "revised", "dt_eff_k": 10.0, "area_mil2": 60.0, "ipc_width_mm": 1.1034,
                "extrapolated": False, "project_width_mm": 0.25, "project_min_mm": 0.2}

        def a_net(width, least, own_least, inputs=None, netclass="Default", preferred=0.25):
            return {"class": "power_rail", "amps": 3.0 if inputs else None, "width_mm": {"F.Cu": width}, "width_min_mm": {"F.Cu": least},
                    "width_inputs": {"F.Cu": dict(inputs)} if inputs else {}, "clearance_mm": 0.2, "clearance_reason": "",
                    "via": {"diameter": 0.6, "drill": 0.3, "count": 3 if inputs else 1, "amps_per_via": 1.2,
                            "smallest": {"diameter": 0.4, "drill": 0.2}},
                    "project": {"netclass": netclass, "netclasses": [netclass], "track_width": preferred,
                                "track_width_min": {"F.Cu": own_least}, "clearance": 0.2}}
        nets = {"BY_CURRENT": a_net(1.11, 1.11, 0.2, item),
                "BEYOND_THE_FIT": a_net(1.11, 1.11, 0.2, dict(item, extrapolated=True)),
                "PREFERRED": a_net(0.25, 0.2, 0.2),
                "PREFERRED_OVER_CURRENT": a_net(1.5, 1.11, 0.2, dict(item, project_width_mm=1.5), netclass="Power"),
                "OWN_MINIMUM": a_net(0.2, 0.2, 0.2),
                "OWN_MINIMUM_OVER_CURRENT": a_net(1.2, 1.2, 1.2, dict(item, project_width_mm=1.2, project_min_mm=1.2)),
                "MANUFACTURING": a_net(0.1, 0.1, 0.0)}
        currents = {"nets": {net: {"amps": 3.0, "basis": "part", "source": "U1: output rating 3 A"} for net, entry in nets.items() if entry["amps"]}}
        context = params.Context(rules={"nets": nets, "dt_k": 10.0}, currents=currents)
        found = {net: params.resolve("route.track_width", context, net=net, layer="F.Cu") for net in nets}
        self.assertEqual({net: record.origin for net, record in found.items()},
                         {"BY_CURRENT": "calculated", "BEYOND_THE_FIT": "assumed", "PREFERRED": "project", "PREFERRED_OVER_CURRENT": "project",
                          "OWN_MINIMUM": "project", "OWN_MINIMUM_OVER_CURRENT": "project", "MANUFACTURING": "fab"})
        self.assertEqual({net: record.value for net, record in found.items()}, {net: entry["width_mm"]["F.Cu"] for net, entry in nets.items()})
        self.assertEqual(found["BY_CURRENT"].reason, "IPC-2152: 3 A at 10 K rise on 35 um copper needs 1.1034 mm, rounded up to 1.11 mm")
        self.assertIn("EXTRAPOLATED", found["BEYOND_THE_FIT"].reason)
        self.assertEqual(found["PREFERRED"].reason, "the project prefers 0.25 mm for the net (net class 'Default'); the least width is 0.2 mm")
        self.assertIn("net class 'Power'", found["PREFERRED_OVER_CURRENT"].reason)
        self.assertEqual(found["OWN_MINIMUM"].reason, "the project's own minimum for the net on F.Cu: 0.2 mm")
        self.assertIn("IPC-2152 asks 1.1034 mm for its current: less", found["OWN_MINIMUM_OVER_CURRENT"].reason)
        self.assertEqual(found["MANUFACTURING"].reason, "the manufacturing minimum, 0.1 mm: no current is known for the net and the "
                                                        "project asks for no more")
        for net, record in found.items():
            self.assertEqual(record.floor["value"], nets[net]["width_min_mm"]["F.Cu"], net)
            self.assertEqual([candidate["value"] for candidate in record.trail[:2]], [nets[net]["project"]["track_width_min"]["F.Cu"], 0.1], net)
        self.assertEqual(params.resolve("route.via_count", context, net="BY_CURRENT").reason,
                         "3 A over 1.2 A per via (drill 0.3 mm, 18 um plating, 10 K rise): 3")
        self.assertEqual(params.resolve("route.via_count", context, net="PREFERRED").trail[0]["what"], "a layer change needs a via")
        self.assertEqual(params.resolve("route.clearance", context, net="PREFERRED").origin, "project")           # 0.2 mm: the project's own
        self.assertEqual(params.resolve("route.via_diameter", context, net="PREFERRED").origin, "project")        # 0.6 mm > the minimum 0.4

    def test_currents_the_rise_and_the_manufacturing_minima(self):
        context = self.contexts[SIX]
        listed = context.currents["nets"]
        self.assertTrue(listed)
        for net, entry in listed.items():
            if net not in context.rules["nets"]:
                continue
            record = params.resolve("rules.current", context, net=net)
            self.assertEqual((record.value, record.unit), (float(entry["amps"]), "A"), net)
            self.assertEqual(record.origin, {"user": "owner", "datasheet": "project", "part": "standard", "connector": "standard",
                                             "sum of loads": "calculated", "ASSUMED": "assumed"}[entry["basis"]], net)
            self.assertIn(entry["source"], record.reason)
        signal = next(net for net, entry in sorted(context.rules["nets"].items()) if not entry["amps"])
        with self.assertRaises(params.ParamError) as none:
            params.resolve("rules.current", context, net=signal)
        self.assertIn("no current is listed", str(none.exception))
        rise = params.resolve("rules.temperature_rise", context)
        self.assertEqual((rise.value, rise.unit, rise.origin, rise.floor["value"]), (10.0, "K", "assumed", 2.0))
        design = yaml.safe_load((ROOT / "knowledge" / "preferences.yaml").read_text(encoding="utf-8"))["manufacturing"]["profiles"]["jlcpcb"]["design_min"]
        for key, name, _unit, _what, _factory in values.FAB:
            record = params.resolve(key, context)
            self.assertEqual((record.value, record.origin), (design[name], "fab"), key)
            self.assertIn(f"design_min.{name}", record.trail[0]["source"])
        self.assertEqual(values.minima(context), design)
        factory = params.resolve("fab.track", context).trail[1]
        self.assertEqual((factory["value"], "factory_limits.track_space_1oz_mm" in factory["source"]), (0.09, True))       # six layers: multilayer
        self.assertEqual(params.resolve("fab.track", self.contexts[TWO]).trail[1]["value"], 0.10)                          # two layers

    def test_the_owner_s_word_of_v1_s_own_sections_is_owner_and_parameters_is_not_their_place(self):
        base = self.contexts[SIX]
        supply = sorted(net for net in base.currents["nets"] if net in base.rules["nets"])[0]
        project = a_copy(SIX, "sections", user={"currents": {supply: 7.5}, "manufacturing": {"profile": "jlcpcb", "via_in_pad": True,
                                                                                               "clearance_mm": 0.15}})
        with switched(False):
            context = params.Context.open(project)
        current = params.resolve("rules.current", context, net=supply)
        self.assertEqual((current.value, current.origin, current.owner, current.calculated), (7.5, "owner", 7.5, None))
        in_pad = params.resolve("fab.via_in_pad", context)
        self.assertEqual((in_pad.value, in_pad.origin, in_pad.calculated), (True, "owner", False))
        clearance = params.resolve("fab.clearance", context)
        self.assertEqual((clearance.value, clearance.origin, clearance.calculated), (0.15, "owner", 0.10))
        self.assertIn("manufacturing.clearance_mm", clearance.reason)
        self.assertEqual(params.resolve("fab.track", context).origin, "fab")                # not named by the owner: the profile's
        for entry, place in (({f"rules.current@net={supply}": 3.0}, "`currents:` of the user file"),
                             ({"fab.track": 0.2}, "`manufacturing:` of the user file"),
                             ({f"route.via@net={supply}": 0.6}, "its three parts")):
            wrong = params.Context(rules=base.rules, currents=base.currents, classes=base.classes, board=base.board, owner=entry)
            with self.assertRaises(params.ParamError) as refused:
                params.resolve(next(iter(entry)).partition("@")[0], wrong, **({"net": supply} if "@" in next(iter(entry)) else {}))
            self.assertIn(place, str(refused.exception))

    def test_stub_widths_layers_via_budgets_necks_and_pairs_are_v1_s_too(self):
        read = {"stub": 0, "layers": 0, "budget": 0}
        for name, context in self.contexts.items():
            roles = {layer["name"]: layer["role"] for layer in context.layer_plan["layers"]}
            for net, entry in context.rules["nets"].items():
                for layer, width in entry["stub_width_mm"].items():
                    record = params.resolve("route.stub_width", context, net=net, layer=layer)
                    self.assertEqual((record.value, record.unit, record.origin), (width, "mm", "calculated"), f"{name} {net} {layer}")
                    self.assertLessEqual(record.value, params.resolve("route.track_width", context, net=net, layer=layer).floor["value"] + 1e-9)
                    read["stub"] += 1
                for pad, neck in entry["neck"].items():
                    found = [params.resolve(f"route.neck_{part}", context, net=net, pad=pad).value for part in ("width", "length")]
                    self.assertEqual(found, [neck["width_mm"], neck["length_mm"]], f"{name} {net} {pad}")
                layers = params.resolve("route.layers", context, net=net)
                self.assertEqual((layers.value, layers.origin, layers.trail[0]["value"]), (entry["layers_allowed"], "calculated", roles),
                                 f"{name} {net}")
                read["layers"] += 1
                if entry["via_budget"] is None:
                    with self.assertRaises(params.ParamError) as none:
                        params.resolve("route.via_budget", context, net=net)
                    self.assertIn("no via budget", str(none.exception))
                else:
                    budget = params.resolve("route.via_budget", context, net=net)
                    self.assertEqual((budget.value, budget.unit, budget.origin), (entry["via_budget"], "count", "standard"), f"{name} {net}")
                    self.assertIn(f"net_classes.{entry['class']}.via_budget", budget.reason)
                    read["budget"] += 1
            for pair in context.rules["pairs"]:
                for key, field, unit, _what in values.PAIR:
                    if pair[field] is not None:
                        for line in (pair["p"], pair["n"]):
                            record = params.resolve(key, context, net=line)
                            self.assertEqual((record.value, record.unit), (pair[field], unit), f"{name} {key} {line}")
                            self.assertIn(record.origin, ("calculated", "project", "assumed"))
            listed = values.scopes(context)
            self.assertEqual(len(listed["route.stub_width"]), len(listed["route.track_width"]), name)
            self.assertEqual(len(listed["route.neck_width"]), sum(len(entry["neck"]) for entry in context.rules["nets"].values()), name)
        self.assertGreater(read["stub"], 20)
        self.assertGreater(read["budget"], 0)
        self.assertEqual(read["layers"], sum(len(context.rules["nets"]) for context in self.contexts.values()))

    def test_a_value_nobody_declared_cannot_be_read_and_a_net_without_rules_says_so(self):
        context = self.contexts[TWO]
        with self.assertRaises(params.Undeclared):
            params.resolve("route.track_pitch", context)
        with self.assertRaises(params.ParamError) as none:
            params.resolve("route.clearance", context, net="NO_SUCH_NET")
        self.assertIn("has no rules", str(none.exception))
        with self.assertRaises(params.ParamError) as none:
            params.resolve("route.track_width", params.Context(), net="GND", layer="F.Cu")
        self.assertIn("params.Context.open(project)", str(none.exception))


# =================================================================================== values a small board may not have
class ValuesOfRulesWrittenHere(unittest.TestCase):
    """A neck at a pad, a stub narrower than its trunk and the three kinds of a differential pair - read from rules
    written by hand (no board), so that each is met whatever the benchmark's small boards hold."""

    def setUp(self):
        def a_net(net_class="slow_digital", **more):
            entry = {"class": net_class, "amps": None, "width_mm": {"F.Cu": 0.15, "B.Cu": 0.15}, "width_min_mm": {"F.Cu": 0.1, "B.Cu": 0.1},
                     "stub_width_mm": {"F.Cu": 0.1, "B.Cu": 0.1}, "pad_amps": {}, "neck": {}, "width_inputs": {},
                     "via": {"diameter": 0.4, "drill": 0.2, "count": 1, "amps_per_via": None, "smallest": {"diameter": 0.4, "drill": 0.2}},
                     "clearance_mm": 0.1, "clearance_reason": "", "layers_allowed": ["F.Cu", "B.Cu"], "via_budget": 2,
                     "project": {"netclass": "Default", "netclasses": ["Default"], "track_width": 0.15,
                                 "track_width_min": {"F.Cu": 0.0, "B.Cu": 0.0}, "clearance": 0.1}}
            entry.update(more)
            return entry
        solved = {"p": "USB_DP", "n": "USB_DM", "kind": "usb", "layer": "F.Cu", "reference": "In1.Cu", "target_ohm": 90.0,
                  "width_mm": 0.2, "gap_mm": 0.15, "z_diff_ohm": 90.1, "formula": "Zdiff = 2 * Z0 * (1 - 0.48 * exp(-0.96 * s / h))",
                  "h_mm": 0.11, "er": 4.3, "t_mm": 0.035, "basis": "solved for 90 ohm; gap: 0.8 h", "solved": True}
        kept = dict(solved, p="CAN_P", n="CAN_N", kind="can", target_ohm=120.0, width_mm=0.25, gap_mm=0.2, z_diff_ohm=131.0, solved=False,
                    basis="pair geometry of the project (net class or custom rule): kept",
                    alternative={"width_mm": 0.18, "gap_mm": 0.2, "z_diff_ohm": 119.6})
        blind = {"p": "ETH_P", "n": "ETH_N", "kind": "ethernet", "layer": "F.Cu", "reference": None, "target_ohm": 100.0,
                 "width_mm": 0.15, "gap_mm": 0.1, "z_diff_ohm": None, "formula": None, "h_mm": None, "er": None, "solved": False,
                 "basis": "no reference layer next to F.Cu: impedance cannot be computed; class width and clearance are used"}
        nets = {"+5V": a_net("power_rail", amps=2.0, width_mm={"F.Cu": 0.6, "B.Cu": 0.6}, width_min_mm={"F.Cu": 0.6, "B.Cu": 0.6},
                             stub_width_mm={"F.Cu": 0.2, "B.Cu": 0.2}, pad_amps={"U1.3": 0.05, "J1.1": 2.0},
                             neck={"U1.3": {"width_mm": 0.25, "length_mm": 2.0}}, via_budget=None,
                             via={"diameter": 0.4, "drill": 0.2, "count": 2, "amps_per_via": 1.19, "smallest": {"diameter": 0.4, "drill": 0.2}}),
                "LED1": a_net()}
        nets.update({line: a_net("diff_pair") for pair in (solved, kept, blind) for line in (pair["p"], pair["n"])})
        self.rules = {"nets": nets, "dt_k": 10.0, "profile": "jlcpcb", "pairs": [solved, kept, blind]}
        self.context = params.Context(rules=self.rules)

    def read(self, key, **scope):
        return params.resolve(key, self.context, **scope)

    def test_a_stub_a_neck_the_layers_and_the_budget(self):
        stub = self.read("route.stub_width", net="+5V", layer="F.Cu")
        self.assertEqual((stub.value, stub.unit, stub.origin), (0.2, "mm", "calculated"))
        self.assertEqual(stub.reason, "a stub to a pad that carries 0.05 A may be 0.2 mm wide; the trunk needs 0.6 mm (N-011: what a pad "
                                      "can source or sink)")
        self.assertEqual(stub.trail[1]["inputs"]["least pad current"]["value"], 0.05)
        self.assertEqual(self.read("route.stub_width", net="LED1", layer="B.Cu").reason,
                         "as wide as the trunk's least width, 0.1 mm: no pad of the net is known to carry less than the net")
        width, length = self.read("route.neck_width", net="+5V", pad="U1.3"), self.read("route.neck_length", net="+5V", pad="U1.3")
        self.assertEqual((width.value, width.origin, length.value, length.origin), (0.25, "calculated", 2.0, "standard"))
        self.assertIn("the pad U1.3 is narrower than the width its current needs", width.reason)
        self.assertIn("N-016 (5)", length.reason)
        with self.assertRaises(params.ParamError) as none:
            self.read("route.neck_width", net="+5V", pad="J1.1")
        self.assertIn("needs no neck", str(none.exception))
        layers = self.read("route.layers", net="LED1")
        self.assertEqual((layers.value, layers.unit, layers.origin), (["F.Cu", "B.Cu"], "", "calculated"))
        self.assertIn("a net of the class slow_digital may be laid on F.Cu, B.Cu", layers.reason)
        self.assertEqual(self.read("route.via_budget", net="LED1").value, 2)
        with self.assertRaises(params.ParamError):
            self.read("route.via_budget", net="+5V")
        self.assertEqual(params.problems(self.context.records()), [])

    def test_the_three_kinds_of_a_pair(self):
        for line in ("USB_DP", "USB_DM"):                                       # either line names its pair
            width, gap, ohm = (self.read(key, net=line) for key, *_rest in values.PAIR)
            self.assertEqual((width.value, gap.value, ohm.value), (0.2, 0.15, 90.1))
            self.assertEqual((width.origin, gap.unit, ohm.unit), ("calculated", "mm", "ohm"))
        self.assertEqual(width.reason, "USB_DP / USB_DM (usb, 90 ohm): solved for 90 ohm; gap: 0.8 h -> 90.1 ohm on F.Cu over In1.Cu")
        candidate = width.trail[0]
        self.assertEqual((candidate["formula"], candidate["source"]), (self.rules["pairs"][0]["formula"], "IPC-2141A (pcbx.rules.impedance)"))
        self.assertEqual({name: one["value"] for name, one in candidate["inputs"].items()},
                         {"target": 90.0, "layer": "F.Cu", "reference plane": "In1.Cu", "height over the plane (stripline: between the two planes)": 0.11,
                          "relative permittivity of the dielectric": 4.3, "copper thickness of the layer": 0.035})
        kept = self.read("route.pair_width", net="CAN_N")
        self.assertEqual((kept.value, kept.origin, [entry["value"] for entry in kept.trail]), (0.25, "project", [0.25, 0.18]))
        self.assertIn("pair geometry of the project", kept.reason)
        blind = self.read("route.pair_gap", net="ETH_P")
        self.assertEqual((blind.value, blind.origin), (0.1, "assumed"))
        self.assertIn("impedance cannot be computed", blind.reason)
        with self.assertRaises(params.ParamError) as none:
            self.read("route.pair_impedance", net="ETH_P")
        self.assertIn("no value - no reference layer next to F.Cu", str(none.exception))
        with self.assertRaises(params.ParamError) as none:
            self.read("route.pair_gap", net="LED1")
        self.assertIn("LED1 is no line of a differential pair", str(none.exception))
        self.assertEqual(params.problems(self.context.records()), [])

    def test_every_scope_is_listed_once_and_the_owner_s_word_for_them_stands_elsewhere(self):
        listed = values.scopes(self.context)
        self.assertEqual(listed["route.neck_width"], [{"net": "+5V", "pad": "U1.3"}])
        self.assertEqual(listed["route.neck_length"], [{"net": "+5V", "pad": "U1.3"}])
        self.assertEqual([scope["net"] for scope in listed["route.via_budget"]], sorted(net for net in self.rules["nets"] if net != "+5V"))
        self.assertEqual(listed["route.pair_width"], [{"net": "USB_DP"}, {"net": "CAN_P"}, {"net": "ETH_P"}])      # a pair once: its P line
        self.assertEqual(listed["route.pair_impedance"], [{"net": "USB_DP"}, {"net": "CAN_P"}])
        self.assertEqual(len(listed["route.stub_width"]), 2 * len(self.rules["nets"]))
        for key, scopes in listed.items():                                       # ... and every listed value can be read
            for scope in scopes:
                self.assertTrue(params.resolve(key, self.context, **scope).reason, f"{key} {scope}")
        for entry, scope, place in (("route.pair_gap@net=USB_DP", {"net": "USB_DP"}, "the project's own rules"),
                                    ("route.stub_width@net=+5V", {"net": "+5V", "layer": "F.Cu"}, "the currents of the net's pads"),
                                    ("route.layers@net=LED1", {"net": "LED1"}, "`layer_plan:` of the user file"),
                                    ("route.neck_width@net=+5V", {"net": "+5V", "pad": "U1.3"}, "pcbx's own values")):
            wrong = params.Context(rules=self.rules, owner={entry: 0.3})
            with self.assertRaises(params.ParamError) as refused:
                params.resolve(entry.partition("@")[0], wrong, **scope)
            self.assertIn(place, str(refused.exception), entry)
        run = values.Honoured(params.Context(owner={"route.pair_gap@net=USB_DP": 0.3}, user_source="x.pcbx.yaml"))      # a run says it too
        with self.assertRaises(InputError) as refused:
            run.nets(self.rules["nets"], 10.0)
        self.assertIn("route.pair_gap@net=USB_DP (the owner's value of route.pair_gap is given as the project's own rules", str(refused.exception))


# =================================================================================== `pcbx params`
class TheCommand(unittest.TestCase):
    def scratch_folders(self):
        return sorted(path.name for path in kicad.TMP.glob("params_*"))

    def test_one_document_with_every_value_of_the_board(self):
        project = a_copy(SIX, "command")
        before, scratch = sha_of_folder(project.dir), self.scratch_folders()
        with switched(False):
            code, document, stderr = pcbx("params", project.pcb_path, "--check")
            base = derived(project)
        self.assertEqual((code, document["ok"], document["command"], document["errors"]), (0, True, "params", []), stderr)
        result = document["result"]
        nets = base["rules"]["nets"]
        layers = len(project.board().copper_layers)
        with_current = [net for net in base["currents"]["nets"] if net in nets]
        mine = [record for record in result["parameters"] if record["key"].startswith(values.OWN_GROUPS)]
        necks = sum(len(entry["neck"]) for entry in nets.values())
        budgets = sum(1 for entry in nets.values() if entry["via_budget"] is not None)
        of_pairs = sum(1 for pair in base["rules"]["pairs"] for _key, field, _unit, _what in values.PAIR if pair[field] is not None)
        self.assertEqual(len(mine), len(values.FAB) + 1 + len(with_current) + 2 * len(nets) * layers + 6 * len(nets)
                         + 2 * necks + budgets + of_pairs)                      # EVERY value: widths and stubs on every layer ...
        self.assertEqual(len(result["parameters"]), result["counts"]["parameters"])
        self.assertEqual((result["board"], result["profile"], result["problems"]), (project.name, "jlcpcb", []))
        self.assertEqual(result["switch"], {"name": SWITCH, "on": False})
        self.assertEqual(result["owner"], {"file": None, "parameters": 0, "entries": {}})
        self.assertEqual(sum(result["counts"]["by_origin"].values()), result["counts"]["parameters"])
        keys = [(record["key"], params.scope_text(record["scope"])) for record in result["parameters"]]
        self.assertEqual(keys, sorted(keys))                                    # the same board gives the same list
        declared_here = {entry["key"] for entry in result["declared"] if entry["declared_in"] == "pcbx.params.values"}
        may_be_absent = ({"route.neck_width", "route.neck_length", "route.via_budget", "route.via_single"}
                         | {key for key, *_rest in values.PAIR})
        self.assertLessEqual({record["key"] for record in mine}, declared_here)
        self.assertEqual({record["key"] for record in mine} | may_be_absent, declared_here)     # (a board may have no neck and no pair)
        known = values.knowledge_base()                                         # ... and the knowledge base's numbers, each once
        self.assertEqual([record["key"] for record in result["parameters"] if record["key"].startswith(known.PREFIXES)],
                         sorted(known.KEYS))
        self.assertGreater(len(known.KEYS), 250)
        code = values.code_constants()                                          # ... and the named numbers of pcbx's own code
        self.assertEqual([record["key"] for record in result["parameters"] if record["key"].startswith(code.PREFIXES)],
                         sorted(code.KEYS))
        for record in result["parameters"]:
            self.assertEqual(list(record), list(params.RECORD_KEYS))
            self.assertTrue(record["reason"] and record["origin"] in params.ORIGINS and record["trail"], record["key"])
        width = next(record for record in result["parameters"] if record["key"] == "route.track_width")
        self.assertEqual(width["value"], nets[width["scope"]["net"]]["width_mm"][width["scope"]["layer"]])
        self.assertEqual(sha_of_folder(project.dir), before)                    # the project is read, never written
        self.assertEqual(self.scratch_folders(), scratch)                       # ... and the copy it was read on is gone
        self.assertNotIn("tmp/params_", json.dumps(document))                   # the scratch folder is nobody's business

    def test_narrowed_by_key_and_net_and_without_the_trails(self):
        project = a_copy(TWO, "narrow")
        with switched(False):
            net = sorted(derived(project)["rules"]["nets"])[0]
            code, document, _stderr = pcbx("params", project.pcb_path, "--key", "route.clearance", "--net", net, "--short")
        self.assertEqual(code, 0)
        (record,) = document["result"]["parameters"]
        self.assertEqual((record["key"], record["scope"]), ("route.clearance", {"net": net}))
        self.assertNotIn("trail", record)
        with switched(False):
            code, document, _stderr = pcbx("params", project.pcb_path, "--key", "fab.")
        self.assertEqual([record["key"] for record in document["result"]["parameters"]], sorted(key for key, *_rest in values.FAB))

    def test_the_check_fails_on_an_owner_s_entry_that_names_nothing(self):
        project = a_copy(TWO, "slip", user={"parameters": {"route.track_width@net=NO_SUCH_NET": 0.5, "route.pitch": 1.0}})
        with switched(False):
            code, document, _stderr = pcbx("params", project.pcb_path, "--check")
            self.assertEqual((code, document["errors"][0]["code"]), (1, "open"))
            said = document["result"]["problems"]
            self.assertIn("names no parameter, net or layer of this board: route.pitch", said[-2])
            self.assertIn("route.track_width@net=NO_SUCH_NET", said[-1])
            self.assertEqual(document["result"]["owner"], {"file": f"{project.name}.pcbx.yaml", "parameters": 2, "entries": {}})
            code, document, _stderr = pcbx("params", project.pcb_path)          # without --check: said, and no error
        self.assertEqual((code, document["errors"], document["result"]["problems"]), (0, [], said))
        self.assertTrue(any(f"{len(said)} problems" in text for text in document["warnings"]))
        self.assertTrue(any(f"the switch {SWITCH} is off" in text for text in document["warnings"]))

    def test_the_owner_s_value_is_set_through_the_registry_and_taken_back(self):
        project = a_copy(TWO, "set")
        user_file = project.dir / f"{project.name}.pcbx.yaml"
        there = sorted(path.name for path in project.dir.iterdir())
        with switched(False):
            base = derived(project)["rules"]["nets"]
            net = sorted(base)[0]
            gap = round(base[net]["clearance_mm"] + 0.1, 2)
            key = f"route.clearance@net={net}"
            code, document, stderr = pcbx("params", project.pcb_path, "--set", key, gap, "--short")
            self.assertEqual((code, document["errors"]), (0, []), stderr)
            self.assertEqual(document["result"]["changed"], [{"key": key, "value": gap, "was": None, "file": str(user_file)}])
            self.assertEqual(yaml.safe_load(user_file.read_text(encoding="utf-8")), {"parameters": {key: gap}})
            record = next(one for one in document["result"]["parameters"] if one["key"] == "route.clearance" and one["scope"] == {"net": net})
            self.assertEqual((record["value"], record["origin"], record["owner"], record["calculated"]),
                             (gap, "owner", gap, base[net]["clearance_mm"]))
            before = user_file.read_bytes()
            for wrong, said in (((key, "0.01"), "is below"), (("route.pitch", "1"), "names no parameter, net or layer"),
                                (("route.clearance@net=NO_SUCH_NET", "0.3"), "names no parameter, net or layer"),
                                (("fab.track", "0.05"), "is below the factory's own limit"),     # C-605: a minimum is one line of
                                ((key, "[1, 2]"), "a value is a number"),                        # `manufacturing:`, never below that
                                ((key, "wide"), "'wide' is no number - the value is a number in mm, written without its unit"),
                                ((key, "0.9mm"), "'0.9mm' is no number"), ((key, "true"), "True is no number"),      # C-602's repair
                                (("route.via_count@net=" + net, "2.5"), "2.5 is no whole number - a count is one"),
                                (("pref.routing.grid_mm.coarse", "0.1"), "a line of pcbx's knowledge base, knowledge/preferences.yaml"),
                                (("hard.hr_si_03.max_parallel_mm", "5"), "a hard rule of pcbx, knowledge/hard_rules.yaml")):
                code, document, stderr = pcbx("params", project.pcb_path, "--set", *wrong)
                self.assertEqual((code, document["errors"][0]["code"], document["result"]), (2, "input", None), wrong)
                self.assertIn(said, document["errors"][0]["message"], wrong)
                self.assertNotIn("params_", document["errors"][0]["message"], "the owner's file is named, not the copy it was read in")
                self.assertEqual(user_file.read_bytes(), before, wrong)                      # not taken: the file is left as it is
            code, document, _stderr = pcbx("params", project.pcb_path, "--set", key, "wide")        # the sentence, whole
            self.assertIn("route.clearance: the owner's value 'wide' is no number - the value is a number in mm, written without "
                          "its unit", document["errors"][0]["message"])
            code, document, _stderr = pcbx("params", project.pcb_path, "--reset", key, "--reset", "route.via_drill@net=" + net, "--short")
            self.assertEqual(code, 0)
            self.assertEqual([(entry["key"], entry["value"], entry["was"]) for entry in document["result"]["changed"]],
                             [(key, None, gap), ("route.via_drill@net=" + net, None, None)])
            self.assertTrue(any("the file had no such entry" in text for text in document["warnings"]))
            record = next(one for one in document["result"]["parameters"] if one["key"] == "route.clearance" and one["scope"] == {"net": net})
            self.assertEqual((record["value"], record["owner"]), (base[net]["clearance_mm"], None))        # pcbx's own value stands again
            self.assertEqual(yaml.safe_load(user_file.read_text(encoding="utf-8")), {"parameters": None})
        self.assertEqual(sorted(path.name for path in project.dir.iterdir()), sorted(there + [user_file.name]))      # the owner's file, nothing else

    def test_a_project_that_cannot_be_read_is_an_input_error(self):
        code, document, stderr = pcbx("params", TMP / "nothing_here.kicad_pro")
        self.assertEqual((code, document["result"], document["errors"][0]["code"]), (2, None, "input"))
        self.assertIn("nothing_here", document["errors"][0]["message"])
        self.assertNotIn("Traceback", stderr)


# =================================================================================== honoured by the run
class TheOwnersValuesInTheRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with switched(False):
            cls.base = derived(a_copy(SIX, "base"))
        with switched(True):
            cls.at_20 = derived(a_copy(SIX, "at_20", user={"parameters": {"rules.temperature_rise": 20}}))
        nets = cls.base["rules"]["nets"]
        cls.power = sorted(net for net, entry in nets.items() if entry["amps"])[0]
        cls.signal = sorted(net for net, entry in nets.items() if not entry["amps"])[0]
        cls.layers = list(nets[cls.power]["width_mm"])
        cls.wide = round(max(nets[cls.power]["width_mm"].values()) + 0.2, 2)
        cls.thin = round(nets[cls.signal]["width_mm"][cls.layers[0]] + 0.1, 2)
        cls.gap = round(nets[cls.signal]["clearance_mm"] + 0.1, 2)
        cls.drill = round(nets[cls.power]["via"]["drill"] + 0.1, 2)
        cls.said = {"parameters": {f"route.track_width@net={cls.power}": cls.wide,
                                   f"route.track_width @ layer={cls.layers[0]}, net={cls.signal}": cls.thin,
                                   f"route.clearance@net={cls.signal}": cls.gap,
                                   f"route.via_drill@net={cls.power}": cls.drill,
                                   "rules.temperature_rise": 20}}
        cls.project = a_copy(SIX, "owner", user=cls.said)
        with switched(True):
            cls.ran = derived(cls.project)

    def test_the_values_stand_in_the_rules_and_are_marked(self):
        rules, currents = self.ran["rules"], self.ran["currents"]
        self.assertEqual((currents["default_dt_k"], rules["dt_k"]), (20.0, 20.0))                # one rise for the whole run
        power, signal = rules["nets"][self.power], rules["nets"][self.signal]
        calculated = self.at_20["rules"]["nets"]
        self.assertEqual(power["width_mm"], {layer: self.wide for layer in self.layers})          # the net on every layer
        for layer in self.layers:
            self.assertEqual(power["owner"][f"route.track_width@layer={layer},net={self.power}"],
                             {"value": self.wide, "calculated": calculated[self.power]["width_mm"][layer]})
        self.assertEqual(power["width_min_mm"], calculated[self.power]["width_min_mm"])           # the floor is pcbx's, as it was
        self.assertEqual(signal["width_mm"], dict(calculated[self.signal]["width_mm"], **{self.layers[0]: self.thin}))       # one layer
        self.assertEqual((signal["clearance_mm"], signal["owner"][f"route.clearance@net={self.signal}"]),
                         (self.gap, {"value": self.gap, "calculated": calculated[self.signal]["clearance_mm"]}))
        self.assertIn("the owner's value", signal["clearance_reason"])
        via = power["via"]
        self.assertEqual(via["drill"], self.drill)
        self.assertGreaterEqual(via["diameter"], self.drill)                                      # the diameter follows the drill
        self.assertEqual(via["count"], reference.via_count(power["amps"], self.drill, 18.0, 20.0))
        self.assertAlmostEqual(via["amps_per_via"], reference.via_current_a(self.drill, 18.0, 20.0), places=3)
        self.assertGreaterEqual(len(rules["owner_values"]), len(self.layers) + 3)
        self.assertTrue(all("the owner's" in text for text in rules["owner_values"]))
        untouched = sorted(net for net in rules["nets"] if net not in (self.power, self.signal))
        self.assertTrue(untouched)
        for net in untouched:
            self.assertNotIn("owner", rules["nets"][net])
            self.assertEqual(rules["nets"][net]["width_mm"], calculated[net]["width_mm"], net)
        self.assertIn(SWITCH, improve.used())                                                     # this board met the switch

    def test_they_reach_the_rules_pcbx_writes_for_kicad_and_the_report(self):
        rules = self.ran["rules"]
        rules_module.emit(self.project, rules)
        self.assertEqual([text for text in rules_module.in_force(self.project, rules) if text.startswith("LOOSENED")], [])
        written = Project.open(self.project.pcb_path).rules()
        self.assertGreaterEqual(written.for_net(self.signal).clearance, self.gap - 1e-9)          # KiCad's DRC holds the owner's clearance
        self.assertTrue(any(rule["name"] == f"pcbx clearance {self.signal}" for rule in rules["custom_rules"]))
        for group in rules["netclasses"]:                                       # where the project left the net in Default: a class of
            if self.power in group["nets"]:                                     # its OWN - nets of the same current keep pcbx's values
                self.assertEqual((group["nets"], group["track_width"], group["via_drill"]), ([self.power], self.wide, self.drill))
                self.assertRegex(group["name"], r"^pcbx_.*_owner_\d+$")
        self.assertFalse([group["name"] for group in self.at_20["rules"]["netclasses"] if "_owner_" in group["name"]])
        self.assertEqual(rules["nets"][self.signal]["width_mm"][self.layers[0]], self.thin)       # what pcbx lays: rules.json
        report = rules_module.report_md(rules, self.ran["currents"], self.ran["plan"])
        self.assertIn("## The owner's values", report)
        self.assertIn(f"route.clearance@net={self.signal}: the owner's value {self.gap:g} mm stands for the calculated", report)

    def test_the_records_say_owner_and_keep_what_was_calculated(self):
        with switched(True):
            context = params.Context.open(self.project, **{name: self.ran[name] for name in ("classes", "currents", "plan", "rules")})
        calculated = self.at_20["rules"]["nets"]
        width = params.resolve("route.track_width", context, net=self.power, layer=self.layers[-1])
        self.assertEqual((width.value, width.origin, width.owner, width.calculated),
                         (self.wide, "owner", self.wide, calculated[self.power]["width_mm"][self.layers[-1]]))
        self.assertIn(f"{self.project.name}.pcbx.yaml (parameters:)", width.reason)
        self.assertIn("calculated:", width.reason)
        gap = params.resolve("route.clearance", context, net=self.signal)
        self.assertEqual((gap.value, gap.origin, gap.calculated), (self.gap, "owner", calculated[self.signal]["clearance_mm"]))
        self.assertNotIn("stands for it", gap.reason)                                             # v1's sentence, not the run's note
        rise = params.resolve("rules.temperature_rise", context)
        self.assertEqual((rise.value, rise.origin, rise.calculated), (20, "owner", 10.0))
        drill = params.resolve("route.via_drill", context, net=self.power)
        self.assertEqual((drill.value, drill.origin, drill.calculated), (self.drill, "owner", calculated[self.power]["via"]["drill"]))
        via = params.resolve("route.via", context, net=self.power)
        self.assertEqual((via.origin, via.value["drill"], via.calculated["drill"]), ("owner", self.drill, calculated[self.power]["via"]["drill"]))
        other = params.resolve("route.track_width", context, net=self.signal, layer=self.layers[-1])
        self.assertEqual((other.origin == "owner", other.owner), (False, None))                   # the layer the owner did not name
        for key, scopes in values.scopes(context).items():
            for scope in scopes:
                params.resolve(key, context, **scope)
        self.assertEqual(context.owner_unmet(), [])                                               # every entry of the owner met a value
        self.assertEqual(params.problems(context.records()), [])

    def refused(self, entry: dict, folder: str) -> str:
        project = a_copy(SIX, folder, user={"parameters": entry})
        with switched(True), self.assertRaises(InputError) as stopped:
            derived(project)
        self.assertIn(f"{project.name}.pcbx.yaml: ", str(stopped.exception))                      # the file that says it, first
        return str(stopped.exception)

    def test_nothing_is_weakened_and_nothing_is_passed_over(self):
        floor = self.base["rules"]["nets"][self.power]["width_min_mm"][self.layers[0]]
        said = self.refused({f"route.track_width@net={self.power}": round(floor - 0.05, 2)}, "below")
        self.assertIn("is below the least width of the net on this layer", said)
        self.assertIn("nothing is weakened to make a value fit", said)
        said = self.refused({f"route.clearance@net={self.signal}": 0.01}, "loosened")
        self.assertIn("a rule is never loosened", said)
        said = self.refused({f"route.via_count@net={self.power}": 0}, "no_via")
        self.assertIn("is below the vias the net's current needs", said)
        said = self.refused({"route.track_width@net=NO_SUCH_NET": 1.0}, "slip")
        self.assertIn("`parameters:` names no parameter, net or layer of this board: route.track_width@net=NO_SUCH_NET", said)
        said = self.refused({"route.track_width@F.Cu": 1.0}, "form")
        self.assertIn("after the @ come word=value pairs", said)
        said = self.refused({f"route.via@net={self.signal}": 0.6}, "whole_via")
        self.assertIn("its three parts", said)
        said = self.refused({"fab.track": 0.2, f"route.clearance@net={self.signal}": self.gap}, "wrong_place")
        self.assertIn("`manufacturing:` of the user file", said)
        large = round(self.base["rules"]["nets"][self.signal]["via"]["diameter"] + 0.5, 2)
        said = self.refused({f"route.via_drill@net={self.signal}": large,                         # a drill as large as the via
                             f"route.via_diameter@net={self.signal}": round(large - 0.05, 2)}, "ring")
        self.assertIn("two annular rings", said)
        # a word is no width (C-602's repair): before it `wide` stood in rules.json as a width and `pcbx rules` ended as a bug
        said = self.refused({f"route.track_width@net={self.power}": "wide"}, "a_word")
        self.assertIn("the owner's value 'wide' is no number - the value is a number in mm, written without its unit", said)
        said = self.refused({f"route.clearance@net={self.signal}": "0.3mm"}, "with_its_unit")
        self.assertIn("'0.3mm' is no number", said)
        said = self.refused({"rules.temperature_rise": "warm"}, "a_warm_rise")
        self.assertIn("'warm' is no number - the value is a number in K", said)

    def test_one_rise_for_one_run(self):
        with switched(True):
            self.assertEqual(values.given_rise(self.project, 10.0), 20.0)       # the default of --dt does not overwrite the owner's
            self.assertEqual(values.given_rise(self.project, 20.0), 20.0)
            with self.assertRaises(InputError) as two:
                values.given_rise(self.project, 30.0)
            self.assertIn("two rises for one run", str(two.exception))
            plain = a_copy(TWO, "no_rise")
            self.assertEqual(values.given_rise(plain, 30.0), 30.0)              # no owner's rise: the option, as in v1.0.0
            currents = dict(self.ran["currents"], default_dt_k=30.0)            # a caller that brings another rise of its own
            with self.assertRaises(InputError) as two:
                rules_module.derive(self.project, self.ran["classes"], currents, plan=self.ran["plan"])
            self.assertIn("two rises for one run", str(two.exception))
        with switched(False):
            self.assertEqual(values.given_rise(self.project, 10.0), 10.0)

    def test_with_the_switch_off_nothing_changes_and_a_board_without_a_word_never_meets_it(self):
        with switched(False):
            off = derived(self.project)                                         # the same file under `parameters:`
        self.assertNotIn("owner_values", off["rules"])
        self.assertEqual(off["currents"]["default_dt_k"], 10.0)
        self.assertEqual({net: entry["width_mm"] for net, entry in off["rules"]["nets"].items()},
                         {net: entry["width_mm"] for net, entry in self.base["rules"]["nets"].items()})
        self.assertEqual(json.dumps(off["rules"]["netclasses"], sort_keys=True), json.dumps(self.base["rules"]["netclasses"], sort_keys=True))
        plain = a_copy(SIX, "no_word", user={"currents": {self.power: 4.0}, "manufacturing": {"profile": "jlcpcb", "via_in_pad": True}})
        with switched(True), mock.patch.object(improve, "_used", []):
            derived(plain)
            self.assertNotIn(SWITCH, improve.used())                            # no `parameters:`, no other minimum: not even asked
        with switched(True), mock.patch.object(improve, "_used", []):
            tighter = derived(a_copy(SIX, "tighter", user={"manufacturing": {"profile": "jlcpcb", "clearance_mm": 0.3}}))
            self.assertIn(SWITCH, improve.used())
        self.assertTrue(all(entry["clearance_mm"] >= 0.3 for entry in tighter["rules"]["nets"].values()))      # derive takes the owner's minimum
        self.assertEqual(tighter["rules"]["owner_values"], [])


if __name__ == "__main__":
    unittest.main()
