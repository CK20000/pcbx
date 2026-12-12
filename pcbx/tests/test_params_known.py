"""
C-601 (F6-1) - the numbers of pcbx's knowledge base as records of the registry (pcbx.params.known).

  * THE READER, on a small text: what is a value (a number, a truth value, a choice of one word, a list or a table
    of numbers, the entries of a list of named mappings) and what is not (sentences, sources, notes, examples, an
    empty value, the keys YAML reads as truth values); what the file says of a value (the comment of its line, of a
    value in braces over several lines, the lines above a key - a heading ends them -, the `what` of its mapping);
    the nearest source; the unit by the name; the path an override names; the comments of the hard rules' params;
  * THE KNOWLEDGE BASE AS IT IS: every number and truth value of knowledge/preferences.yaml, recovery.yaml and of
    the hard rules' params is read by exactly one record - counted by a walk of this test's own -, apart from what
    is named here as no parameter; each record's value is the engine's (pcbx.knowledge.load()), with an origin, a
    reason and its source; nothing is listed twice (the minima of a profile are fab.*);
  * values with the reasons the files give them: a cost with its source, a weight marked ASSUMED, a value in
    braces, a table, a choice, a limit of a hard rule, a step of a recipe;
  * these values hold for every board: an entry under `parameters:` is refused with the place the value belongs
    to - by the registry, and by a run that takes the owner's values; a plain v1 run does not load them at all;
  * a change of the improvement loop that replaces a value is said: the record names the change and the file's value.

Pure: no KiCad and no board.
"""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

import yaml

from pcbx import knowledge, params
from pcbx.params import known, values
from pcbx.rules import currents as currents_module
from pcbx.run import InputError

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_params_known_{uuid.uuid4().hex[:8]}"

SMALL = """\
# a file of the knowledge base
schema: 1

# ------------------------------------------------ routing
# What the router weighs.
# Two lines stand above this key.
routing:
  cost:                   # per mm
    via: 2.0
    bend: 0.1             # ASSUMED: small
    source: "NOTES.md:287"
  grid_mm: {coarse: 0.05, fine: 0.025}
  grid_source: "NOTES.md:185 (a # in quotes is no comment)"
  weights: {clock: 3.0, gnd: 0.2,
            power: 1.0}   # ASSUMED relative scale
  table_mm:               # volts: [inner, outer]
    15: [0.05, 0.10]
    30: [0.05, 0.10]
  method: "grid search with rip-up"
  mode: revised           # one word: a choice
  budget: null
  teardrops: {max_length_mm: 1.0, on: "signal nets", off: "supply"}
  examples_from_notes: {VBAT: 3.0}
  limits:
    what: "How far a thing may go."
    current_a_max: 30.0
    plating_um: 18
    note: "see the notes"
recipes:
  boxed_in:
    - {step: 1, do: reroute, cost: 2, what: "rip the net that hems the pad", source: "LESSONS.md:38"}
    - {step: 2, do: move_passive, cost: 5, limit_mm: 1.0, needs: placer, what: "move the passive", source: ["NOTES.md:222", "a guess - ASSUMED"]}
  never:
    - {what: "more vias", why: "3 of 52"}
"""
SMALL_RULES = """\
# rules pcbx never violates
schema: 1
rules:
  - id: HR-A-01
    title: A rule
    params: {gap_min_mm: 0.2, count_max: 3}     # both ASSUMED
    source: ["x.md:1"]
  - id: HR-A-02
    title: Another
    params:
      step_mm: 0.05
      share_min: 0.8       # ASSUMED: by eye
    origin: notes
"""


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)
    knowledge.load(refresh=True)


@contextlib.contextmanager
def in_force(overrides: dict = None, trying: str = ""):
    """The knowledge base with exactly these overrides of the improvement loop in force - none: the files as they are."""
    scratch = TMP / f"improvements_{uuid.uuid4().hex[:6]}.yaml"
    scratch.write_text(yaml.safe_dump({"kept": [], "reverted": [], "overrides": overrides or {}}), encoding="utf-8")
    try:
        with mock.patch.dict(os.environ, {"PCBX_IMPROVEMENTS_FILE": str(scratch), "PCBX_TRY": trying}):
            knowledge.load(refresh=True)
            yield
    finally:
        knowledge.load(refresh=True)                    # the knowledge base of this tree again


def scalars(value) -> int:
    """How many numbers and truth values a tree holds - this test's own walk."""
    if isinstance(value, (bool, int, float)):
        return 1
    if isinstance(value, dict):
        return sum(scalars(entry) for entry in value.values())
    if isinstance(value, (list, tuple)):
        return sum(scalars(entry) for entry in value)
    return 0


def numbers_at(value, path: str = ""):
    """[the dotted path of every number and truth value] - this test's own walk (an entry of a list by its index)."""
    if isinstance(value, (bool, int, float)):
        return [path]
    if isinstance(value, dict):
        return [found for name, entry in value.items() for found in numbers_at(entry, f"{path}.{name}".lstrip("."))]
    if isinstance(value, (list, tuple)):
        return [found for index, entry in enumerate(value) for found in numbers_at(entry, f"{path}.{index}".lstrip("."))]
    return []


# =================================================================================== the reader
class TheReader(unittest.TestCase):
    def setUp(self):
        self.tree = yaml.safe_load(SMALL)
        self.said = known.comments(SMALL)

    def test_what_is_a_value_and_what_is_not(self):
        self.assertEqual(known.leaves(self.tree), [
            (("routing", "cost", "via"), 2.0), (("routing", "cost", "bend"), 0.1),
            (("routing", "grid_mm", "coarse"), 0.05), (("routing", "grid_mm", "fine"), 0.025),
            (("routing", "weights", "clock"), 3.0), (("routing", "weights", "gnd"), 0.2), (("routing", "weights", "power"), 1.0),
            (("routing", "table_mm"), {15: [0.05, 0.10], 30: [0.05, 0.10]}),          # a table: ONE value
            (("routing", "mode"), "revised"),                                        # a choice of one word
            (("routing", "teardrops", "max_length_mm"), 1.0),                        # beside `on:` and `off:`
            (("routing", "limits", "current_a_max"), 30.0), (("routing", "limits", "plating_um"), 18),
            (("recipes", "boxed_in", "reroute", "step"), 1), (("recipes", "boxed_in", "reroute", "cost"), 2),
            (("recipes", "boxed_in", "move_passive", "step"), 2), (("recipes", "boxed_in", "move_passive", "cost"), 5),
            (("recipes", "boxed_in", "move_passive", "limit_mm"), 1.0), (("recipes", "boxed_in", "move_passive", "needs"), "placer"),
        ])
        self.assertEqual(sum(scalars(value) for _path, value in known.leaves(self.tree)) + 2, scalars(self.tree))   # schema, the example
        mixed = {"odd": {"VBAT": 3.0, "5V_BEC": 3.0}, "steps": [{"do": "a", "cost": 1}, {"do": "a", "cost": 2}, {"do": "b", "cost": 3}],
                 "rows": [{"cost": 1}, {"cost": 2}], "empty": [], "words": ["a", "b"], "pair": [1, 2.5], "flag": True}
        self.assertEqual(known.leaves(mixed), [
            (("odd",), {"VBAT": 3.0, "5V_BEC": 3.0}),                                # no name is lost: one value
            (("steps", "a", "cost"), 1), (("steps", "a_2", "cost"), 2), (("steps", "b", "cost"), 3),      # two of one name
            (("rows",), [{"cost": 1}, {"cost": 2}]),                                 # rows without a name: one value of numbers
            (("pair",), [1, 2.5]), (("flag",), True)])                               # an empty list, a list of words: no value

    def test_what_the_file_says_of_a_value(self):
        self.assertEqual(self.said, {
            ("schema",): "a file of the knowledge base",
            ("routing",): "What the router weighs. Two lines stand above this key.",          # the heading ended what stood above
            ("routing", "cost"): "per mm",
            ("routing", "cost", "bend"): "ASSUMED: small",
            ("routing", "weights"): "ASSUMED relative scale",                                  # behind the last line of the braces
            ("routing", "table_mm"): "volts: [inner, outer]",
            ("routing", "mode"): "one word: a choice"})
        self.assertEqual(known.said_of(self.said, ("routing", "cost", "via")), "per mm")                  # its mapping's
        self.assertEqual(known.said_of(self.said, ("routing", "cost", "bend")), "ASSUMED: small")         # its own
        self.assertEqual(known.said_of(self.said, ("routing", "grid_mm", "fine")), "What the router weighs. Two lines stand above this key.")
        self.assertEqual(known.said_of(self.said, ("recipes", "boxed_in")), "")
        self.assertEqual(known.what_of(self.tree, ("routing", "limits", "plating_um")), "How far a thing may go.")
        self.assertEqual(known.what_of(self.tree, ("recipes", "boxed_in", "move_passive", "cost")), "move the passive")
        self.assertEqual(known.what_of(self.tree, ("routing", "cost", "via")), "")

    def test_the_nearest_source(self):
        for path, sources in ((("routing", "cost", "via"), ["NOTES.md:287"]),                              # `source` beside it
                              (("routing", "grid_mm", "fine"), ["NOTES.md:185 (a # in quotes is no comment)"]),      # grid_source above
                              (("routing", "weights", "clock"), []),
                              (("recipes", "boxed_in", "reroute", "cost"), ["LESSONS.md:38"]),             # the step's own
                              (("recipes", "boxed_in", "move_passive", "limit_mm"), ["NOTES.md:222", "a guess - ASSUMED"]),
                              (("routing", "no_such", "value"), [])):
            self.assertEqual(known.sources_of(self.tree, path), sources, path)

    def test_the_unit_by_the_name_and_the_path_an_override_names(self):
        for path, value, unit in ((("routing", "cost", "via"), 2.0, ""),
                                  (("routing", "cost_per_net", "void_mm"), 8.0, ""),             # a cost per mm is no length
                                  (("routing", "grid_mm", "coarse"), 0.05, "mm"),                # its mapping's name
                                  (("routing", "table_mm"), {15: [0.05, 0.1]}, "mm"),
                                  (("routing", "limits", "current_a_max"), 30.0, "A"),           # the unit before _max
                                  (("routing", "limits", "plating_um"), 18, ""),                 # no unit of the registry: the name says it
                                  (("placement", "weights", "wire_length_per_mm", "gnd"), 0.2, ""),      # a rate
                                  (("placement", "weights", "bulk_over_limit_per_mm"), 8.0, ""),
                                  (("placement", "distances_mm", "decoupling_to_pin_max"), 1.0, "mm"),
                                  (("ipc2152", "default_dT_k"), 10.0, "K"), (("ipc2152", "validity", "dT_eff_k"), [2.0, 100.0], "K"),
                                  (("power_regions", "drop_limit_fraction"), 0.02, "ratio"),
                                  (("impedance", "targets_ohm", "usb_diff"), 90.0, "ohm"),
                                  (("fine_pitch_pin_count_min",), 32, "count"), (("rho_cu_ohm_m",), 1.72e-8, ""),
                                  (("spacing", "column_default", "inner"), 0, ""),
                                  (("routing", "mode"), "revised", ""), (("pours", "same_net_zones"), True, "")):
            self.assertEqual(known.unit_of(path, value), unit, path)
        self.assertEqual(known.dotted_of(self.tree, ("recipes", "boxed_in", "move_passive", "cost")), "recipes.boxed_in.1.cost")
        self.assertEqual(known.dotted_of(self.tree, ("routing", "grid_mm", "fine")), "routing.grid_mm.fine")

    def test_a_value_has_a_source_or_is_assumed(self):
        begins = "pcbx's knowledge base (a.b)"
        self.assertEqual(known._judged(begins, "", ["x.md:1"]), ("standard", f"{begins}; source: x.md:1"))
        self.assertEqual(known._judged(begins, "why", ["x.md:1", "y.md:2", "z"]), ("standard", f"{begins}: why; source: x.md:1 (and 2 more)"))
        self.assertEqual(known._judged(begins, "ASSUMED scale", ["x.md:1"]), ("assumed", f"{begins}: ASSUMED scale; source: x.md:1"))
        self.assertEqual(known._judged(begins, "", []), ("assumed", f"{begins}; no source is named: ASSUMED"))
        self.assertEqual(known._judged(begins, "", ["a guess - ASSUMED"])[0], "assumed")                  # every source is doubted
        self.assertEqual(known._judged(begins, "", ["x.md:1", "a guess - ASSUMED"]),
                         ("standard", f"{begins}; source: x.md:1 (and 1 more); one of its sources is marked ASSUMED there"))

    def test_the_comments_of_the_hard_rules_params(self):
        self.assertEqual(known.rule_comments(SMALL_RULES), {("HR-A-01", ""): "both ASSUMED", ("HR-A-02", "share_min"): "ASSUMED: by eye"})


# =================================================================================== the knowledge base as it is
class TheKnowledgeBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = contextlib.ExitStack()
        cls.files.enter_context(in_force())             # the files as they are: no change of the loop replaces a value
        cls.kb = knowledge.load()
        cls.records = {key: params.resolve(key, params.Context()) for key in known.KEYS}

    @classmethod
    def tearDownClass(cls):
        cls.files.close()

    def of(self, prefix: str):
        return {key: record for key, record in self.records.items() if key.startswith(prefix)}

    def not_read(self, prefix: str, tree) -> list:
        read = [known.dotted_of(tree, known.path_of(key)[1]) for key in self.of(prefix)]
        return [path for path in numbers_at(tree) if not any(path == one or path.startswith(one + ".") for one in read)]

    def test_every_number_of_the_knowledge_base_is_read_by_one_record(self):
        pref, recovery = self.kb.pref, self.kb.recovery
        minima = sum(scalars(profile.get("design_min")) for profile in pref["manufacturing"]["profiles"].values())
        self.assertGreater(minima, 5)                                                   # they are fab.*, not listed twice
        self.assertFalse([key for key in known.KEYS if "design_min" in key])
        no_parameter = {"pref.": ["schema", "currents.examples_from_notes"], "recovery.": ["schema"]}
        for prefix, tree in (("pref.", pref), ("recovery.", recovery)):
            apart = [path for path in self.not_read(prefix, tree) if ".design_min." not in path]
            self.assertEqual(sorted({path for path in apart if not path.startswith(tuple(no_parameter[prefix]))}), [], prefix)
            read = sum(scalars(record.value) for record in self.of(prefix).values())
            self.assertEqual(read + len(self.not_read(prefix, tree)), scalars(tree), prefix)        # ... and none twice
        in_rules = sum(scalars(rule.get("params")) for rule in self.kb.hard.values())
        self.assertEqual(sum(scalars(record.value) for record in self.of("hard.").values()), in_rules)
        self.assertGreater(len(self.of("pref.")), 100)
        self.assertGreater(len(self.of("recovery.")), 90)
        self.assertGreater(len(self.of("hard.")), 30)
        self.assertEqual(len(self.records), len(known.KEYS))
        self.assertEqual(len(set(known.KEYS)), len(known.KEYS))
        self.assertEqual(known.NOT_DECLARED, [])
        self.assertIs(values.knowledge_base(), known)                                   # loaded where the records are needed ...
        self.assertEqual((values.known_failure, values.KNOWN_PREFIXES), ("", known.PREFIXES))
        plain = subprocess.run([sys.executable, "-c", "import sys; import pcbx.params.values, pcbx.rules, pcbx.rules.currents; "
                                                      "print('pcbx.params.known' in sys.modules)"],
                               cwd=str(ROOT), capture_output=True, text=True, timeout=300)
        self.assertEqual((plain.returncode, plain.stdout.strip()), (0, "False"), plain.stderr[-400:])       # ... and not by a plain v1 run

    def test_each_record_is_the_engines_value_with_origin_reason_and_source(self):
        trees = {"preferences.yaml": self.kb.pref, "recovery.yaml": self.kb.recovery}
        for key in known.KEYS:
            record = self.records[key]
            file, path = known.path_of(key)
            if file == known.HARD_FILE:
                there, value = True, self.kb.hard[path[0]]["params"][path[2]]
            else:
                there, value = known._at(trees[file], path)
            self.assertTrue(there, key)
            self.assertEqual(record.value, json.loads(json.dumps(value)), key)
            self.assertIn(record.origin, ("standard", "assumed"), key)
            self.assertIn(record.unit, params.UNITS, key)
            self.assertTrue(record.reason.startswith(("pcbx's knowledge base (", "hard rule ")), key)
            self.assertEqual(len(record.trail), 1, key)
            self.assertTrue(record.trail[0]["source"] and record.trail[0]["what"].startswith(f"knowledge/{file} "), key)
            self.assertEqual(record.trail[0]["value"], value, key)
            self.assertEqual((record.calculated, record.owner, record.stepped, record.scope), (None, None, None, {}), key)
            self.assertTrue(record.what and record.group, key)
            self.assertEqual("ASSUMED" in record.reason, record.origin == "assumed" or "one of its sources is marked" in record.reason, key)
        self.assertEqual(params.problems(list(self.records.values())), [])
        mine = [declaration for declaration in params.declared() if declaration.key.startswith(known.PREFIXES)]
        self.assertEqual(sorted(declaration.key for declaration in mine), sorted(known.KEYS))
        for declaration in mine:
            self.assertEqual(declaration.module, "pcbx.params.known", declaration.key)
            self.assertIn("knowledge/", declaration.owner_in, declaration.key)          # no value of one board
        self.assertEqual({record.group.partition(":")[0] for record in self.records.values()}, {"Knowledge base", "Recovery", "Hard rules"})

    def test_values_as_the_files_give_them(self):
        pick = self.records
        via = pick["pref.routing.cost_per_net.via"]
        self.assertEqual((via.value, via.unit, via.origin), (2.0, "", "standard"))
        self.assertEqual(via.reason, "pcbx's knowledge base (routing.cost_per_net.via): the owner's route-optimisation cost (per mm, or "
                                     "per item for vias, bends, missing stitch vias); source: sources/FC/H743_FC/LAYOUT_NOTES.md:287")
        self.assertEqual(via.trail, [{"what": "knowledge/preferences.yaml routing.cost_per_net.via", "value": 2.0, "unit": "",
                                      "source": "sources/FC/H743_FC/LAYOUT_NOTES.md:287"}])
        for key, value, unit, origin, says in (
                ("pref.placement.tier_tolerance", 0.02, "", "assumed", ["ASSUMED: two layouts within 2 % in a tier", "no source is named: ASSUMED"]),
                ("pref.placement.weights.wire_length_per_mm.clock_crystal", 3.0, "", "assumed", ["ASSUMED relative scale"]),      # in braces
                ("pref.placement.distances_mm.bulk_cap_to_pin_max", 3.0, "mm", "standard",
                 ["(placement.distances_mm.bulk_cap_to_pin_max); source: sources/FC/H743_FC/report/H743_FC_Design_Report.html section 6.2 "
                  "table 16 (placement rules) (and 3 more)"]),
                ("pref.placement.objective_tiers.routability.tier", 1, "", "standard",
                 ["global-routing congestion with real layer capacity", "source: docs/TASK_BRIEF.md#the-tool item 4"]),
                ("pref.ipc2152.default_dt_k", 10.0, "K", "assumed", ["ASSUMED default"]),
                ("pref.ipc2152.mode_default", "revised", "", "standard", ["'revised' applies the modifiers"]),                    # a choice
                ("pref.ipc2152.validity.current_a_max", 30.0, "A", "standard", ["(and 4 more)"]),
                ("pref.routing.usb.high_speed.skew_max_mm", 4.0, "mm", "standard", ["one of its sources is marked ASSUMED there"]),
                ("pref.manufacturing.teardrops.max_length_mm", 1.0, "mm", "standard",                                             # beside on: / off:
                 ["(manufacturing.teardrops.max_length_mm); source: sources/FC/H743_FC/LAYOUT_NOTES.md:370"]),
                ("pref.manufacturing.profiles.jlcpcb.factory_limits.track_space_1oz_mm.multilayer", 0.09, "mm", "standard",
                 ["never set a rule below these"]),
                ("pref.manufacturing.default_profile", "jlcpcb", "", "assumed", ["no source is named: ASSUMED"]),
                ("pref.net_classes.switch_node.via_budget", 0, "", "standard", ["The vocabulary of the classifier"]),             # the lines above
                ("recovery.limits.rip_up_depth_max", 6, "", "standard", ["nets ripped for one open connection", "(and 1 more)"]),
                ("recovery.limits.rip_ups_per_net_max", 3, "", "assumed", ["ASSUMED: a net is ripped at most three times"]),
                ("recovery.limits.passive_move_max_mm", 1.0, "mm", "standard", ["the same numbers as preferences.yaml -> placement.nudges"]),
                ("recovery.recipes.end_boxed_in.move_passive.cost", 5, "", "standard",
                 ["move the passive to the nearest place where BOTH pads are clear", "source: sources/FC/H743_FC/validation/ROUTING_BLOCKERS.csv"]),
                ("recovery.recipes.end_boxed_in.move_passive.limit_mm", 1.0, "mm", "standard", []),
                ("recovery.recipes.end_boxed_in.move_passive.step", 6, "", "standard", []),
                ("recovery.recipes.end_boxed_in.via_in_pad.needs", "profile", "", "standard", ["a via in the pad"]),
                ("hard.hr_si_03.max_parallel_mm", 3.0, "mm", "standard",
                 ["hard rule HR-SI-03 (No parallel overlap longer than 3 mm between signals on adjacent signal layers); source: docs/TASK_BRIEF.md"]),
                ("hard.hr_si_02.sample_step_mm", 0.05, "mm", "standard", ["hard rule HR-SI-02 ("]),
                ("hard.hr_si_02.allowance_fraction_of_length", 0.10, "", "assumed", ["ASSUMED; chosen so that"]),                 # its own line
                ("hard.hr_pwr_03.snubber_to_fet_max_mm", 5.0, "mm", "assumed", ["both distances ASSUMED"]),                       # the line of all
                ("hard.hr_method_03.fine_pitch_pin_count_min", 32, "count", "assumed", ["ASSUMED threshold"]),
                ("hard.hr_mfg_03.via_in_pad_allowed", False, "", "standard", [])):
            record = pick[key]
            self.assertEqual((record.value, record.unit, record.origin), (value, unit, origin), key)
            for text in says:
                self.assertIn(text, record.reason, key)
        table = pick["pref.spacing.table_mm"]
        self.assertEqual((table.value["50"], table.unit, table.origin), ([0.10, 0.60, 0.13], "mm", "standard"))                   # ONE record
        self.assertIn("volts_max: [B1 internal, B2 external uncoated, B4 external with solder mask]; source: IPC-2221B", table.reason)
        self.assertEqual(pick["hard.hr_si_03.max_parallel_mm"].rule, "a hard rule: pcbx writes no board that breaks it, and nothing weakens it")
        for no_parameter in ("pref.schema", "pref.currents.examples_from_notes", "pref.net_classes.gnd.title", "pref.net_classes.gnd.via_budget",
                             "pref.bus_groups.patterns", "pref.ipc2152.area_mil2", "pref.manufacturing.profiles.jlcpcb.design_min.track_mm",
                             "recovery.schema", "recovery.recipes.end_boxed_in.move_passive.do", "hard.hr_out_01.title"):
            self.assertFalse(params.is_declared(no_parameter), no_parameter)

    def test_an_entry_under_parameters_is_refused_with_the_place_the_value_belongs_to(self):
        for key, place in (("pref.routing.grid_mm.coarse", "a line of pcbx's knowledge base, knowledge/preferences.yaml (it holds for every board)"),
                           ("recovery.limits.rip_up_depth_max", "a line of pcbx's knowledge base, knowledge/recovery.yaml (it holds for every board)"),
                           ("hard.hr_si_03.max_parallel_mm", "a hard rule of pcbx, knowledge/hard_rules.yaml (it holds for every board and is never weakened)")):
            context = params.Context(owner={key: 9}, owner_source="the owner's value in x.pcbx.yaml (parameters:)")
            with self.assertRaises(params.ParamError) as refused:
                params.resolve(key, context)
            self.assertIn(f"is given as {place}, not as `{key}` under `parameters:`", str(refused.exception))
            run = values.Honoured(params.Context(owner={key: 9}, user_source="x.pcbx.yaml"))            # ... and by a run with the switch on
            with self.assertRaises(InputError) as refused:
                run.nets({}, currents_module.default_dt_k())
            self.assertIn(f"x.pcbx.yaml: `parameters:` names no parameter, net or layer of this board: {key} (the owner's value of {key} is "
                          f"given as {place})", str(refused.exception))
        other = values.Honoured(params.Context(owner={"confined.width": 0.3}, user_source="x.pcbx.yaml"))           # another module's key:
        self.assertEqual(other.nets({}, currents_module.default_dt_k()), [])                                        # its own module answers


# =================================================================================== a change of the improvement loop
class AChangeOfTheLoop(unittest.TestCase):
    def test_a_value_a_change_in_force_replaces_names_the_change_and_the_files_value(self):
        key, step = "pref.routing.cost_per_net.via", "recovery.recipes.end_boxed_in.move_passive.cost"
        overrides = {"L-7991": {"preferences": {"routing.cost_per_net.via": 25, "routing.grid_mm": {"coarse": 0.1, "fine": 0.05}},
                                "recovery": {"recipes.end_boxed_in.5.cost": 7}}}
        with in_force(overrides, trying="L-7991"):
            record = params.resolve(key, params.Context())
            self.assertEqual((record.value, record.origin), (25, "assumed"))
            self.assertEqual(record.reason, "pcbx's knowledge base (routing.cost_per_net.via): replaced by L-7991 - a change of the improvement "
                                            "loop that is in force (knowledge/improvements.yaml overrides); the file has 2.0")
            self.assertEqual([(entry["value"], entry["what"]) for entry in record.trail],
                             [(25, "knowledge/improvements.yaml overrides, L-7991"), (2.0, "knowledge/preferences.yaml routing.cost_per_net.via (replaced)")])
            grid = params.resolve("pref.routing.grid_mm.coarse", params.Context())                  # the mapping above it was replaced
            self.assertEqual((grid.value, grid.origin), (0.1, "assumed"))
            self.assertIn("replaced by L-7991", grid.reason)
            self.assertIn("the file has 0.05", grid.reason)
            cost = params.resolve(step, params.Context())                                           # a step of a recipe: by its index
            self.assertEqual((cost.value, cost.origin), (7, "assumed"))
            self.assertIn("the file has 5", cost.reason)
            beside = params.resolve("pref.routing.cost_per_net.bend", params.Context())
            self.assertEqual((beside.value, beside.origin), (0.1, "standard"))                      # what stands beside it is the file's
        with in_force(overrides):                                                                   # written down, but not in force
            self.assertEqual(params.resolve(key, params.Context()).value, 2.0)
        with in_force():
            back = params.resolve(key, params.Context())
            self.assertEqual((back.value, back.origin), (2.0, "standard"))
            self.assertEqual(params.resolve(step, params.Context()).value, 5)


if __name__ == "__main__":
    unittest.main()
