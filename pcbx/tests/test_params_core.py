"""
C-009 (F6-1, the core) - pcbx.params: a value is declared once and read through `resolve`, and what is read is a
record with its reason (swarm/INTERFACES.md C.3).

  * `declare`: a key is <group>.<name>; a constant needs origin, reason and source; a calculated value a function;
    a key cannot be declared by two modules;
  * `resolve`: a key nobody declared cannot be read (Undeclared) - there is no other door to a value; a scope word
    the declaration does not name is refused; the record carries value, unit, origin, reason, trail, rule, floor;
    one context calculates a key and scope once; `records()` is sorted, whatever the order of the reads;
  * the owner's value lies above the calculation: origin "owner", the calculated value kept beside it, the entry
    that names the most of the scope before the key alone - and below a hard floor it is refused, never taken; so is
    a value that is not of the parameter's kind: a word or '0.9mm' is no width, 2.5 no count (C-602's repair);
    an owner's key is read in one form however it was written, and an entry no value met is named (C-601);
  * a value whose owner's word stands elsewhere (`owner_in`: v1's `currents:`, `manufacturing:`): the calculation
    hands that word on with the origin "owner", and an entry under `parameters:` is refused with the place (C-601);
  * a step is said (`context.step`), and never goes below the floor;
  * `problems` names every record without origin or reason.

Pure Python: no board, no KiCad.
"""
import json
import unittest
from unittest import mock

from pcbx import params


def width_calc(context, amps, layer):
    """A calculation as a builder writes one: three candidates, the largest wins, the fab's least track is the floor."""
    by_current = round(0.2 * amps, 4)
    own = 0.20
    candidates = [
        {"what": "IPC-2152 width", "value": by_current, "unit": "mm", "formula": "w = 0.2 mm/A * I  (the test's stand-in)",
         "inputs": {"amps": {"value": amps, "unit": "A", "origin": "project", "source": "currents.yaml"},
                    "layer": {"value": layer, "origin": "stackup"}}, "source": "knowledge/preferences.yaml models.ipc2152"},
        {"what": "the project's own minimum", "value": own, "unit": "mm", "source": "x.kicad_dru rule 'power'"},
        {"what": "the fab's least track", "value": 0.127, "unit": "mm", "source": "preferences.yaml manufacturing.profiles.jlcpcb"},
    ]
    return params.Value(max(entry["value"] for entry in candidates), "calculated", f"IPC-2152: {amps} A on {layer}",
                        trail=candidates, rule="the largest of the three",
                        floor={"value": 0.127, "what": "the fab's least track", "source": "preferences.yaml manufacturing.profiles.jlcpcb"})


class Registry(unittest.TestCase):
    """Every test has a registry of its own (the declarations of the engine are put back afterwards)."""

    def setUp(self):
        patcher = mock.patch.dict(params._declared, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        params.declare("region.grid", unit="mm", group="Power regions", what="raster a region is grown on",
                       value=0.25, origin="assumed", reason="a quarter of the smallest via pitch that occurs",
                       source="knowledge/preferences.yaml routing.grid")
        params.declare("region.width", unit="mm", scope=("amps", "layer"), group="Power regions",
                       what="least width of a piece of a region that carries `amps`", calc=width_calc)


# =================================================================================== declare
class Declaring(Registry):
    def test_a_declaration_says_what_the_value_is_and_who_declared_it(self):
        listed = params.declared()
        self.assertEqual([entry.key for entry in listed], ["region.grid", "region.width"])          # sorted by key
        self.assertEqual(listed[1].as_dict(), {"key": "region.width", "unit": "mm", "scope": ["amps", "layer"],
                                               "group": "Power regions", "what": "least width of a piece of a region that carries `amps`",
                                               "kind": "calculated", "declared_in": __name__, "owner_in": "parameters:"})
        self.assertEqual(listed[0].as_dict()["kind"], "constant")
        self.assertTrue(params.is_declared("region.grid"))
        self.assertFalse(params.is_declared("region.pitch"))

    def test_what_is_not_well_formed_is_refused_with_a_sentence(self):
        good = dict(unit="mm", what="a gap", value=0.2, origin="assumed", reason="chosen", source="here")
        cases = {
            "named <group>.<name>": dict(good, key="grid"),
            "named <group>.<name> ": dict(good, key="Region.Grid"),
            "the unit 'mil'": dict(good, key="a.b", unit="mil"),
            "'Net' is no scope word": dict(good, key="a.b", scope=("Net",)),
            "'context' is no scope word": dict(good, key="a.b", scope=("context",)),
            "a scope word is named twice": dict(good, key="a.b", scope=("net", "net")),
            "`what` is missing": dict(good, key="a.b", what="  "),
            "EITHER a constant": dict(good, key="a.b", calc=width_calc),
            "EITHER a constant ": dict(unit="mm", what="a gap", key="a.b"),
            "a constant needs its origin": dict(good, key="a.b", origin=None),
            "a constant needs its origin ": dict(good, key="a.b", origin="owner"),
            "a reason and a source": dict(good, key="a.b", source=""),
            "a reason and a source ": dict(good, key="a.b", reason=None),
            "no finite number": dict(good, key="a.b", value=float("inf")),
            "not object": dict(good, key="a.b", value=object()),
            "calc must be a function": dict(unit="mm", what="a gap", key="a.b", calc="width_calc"),
        }
        for said, arguments in cases.items():
            with self.subTest(said=said.strip()), self.assertRaises(params.ParamError) as refused:
                params.declare(arguments.pop("key"), **arguments)
            self.assertIn(said.strip(), str(refused.exception))
        self.assertEqual([entry.key for entry in params.declared()], ["region.grid", "region.width"])     # nothing got in

    def test_a_key_belongs_to_one_module(self):
        again = params.declare("region.grid", unit="mm", what="raster", value=0.2, origin="assumed", reason="r", source="s")
        self.assertEqual(again.value, 0.2)                                           # the same module may declare again (a reload)
        with mock.patch.object(params, "_caller", return_value="pcbx.another.values"), self.assertRaises(params.ParamError) as twice:
            params.declare("region.grid", unit="mm", what="raster", value=0.3, origin="assumed", reason="r", source="s")
        self.assertEqual(str(twice.exception), f"region.grid is declared twice: in {__name__} and in pcbx.another.values")


# =================================================================================== resolve
class Reading(Registry):
    def test_a_value_nobody_declared_cannot_be_read(self):
        context = params.Context()
        with self.assertRaises(params.Undeclared) as missing:
            params.resolve("region.pitch", context)
        self.assertEqual(str(missing.exception), "the parameter 'region.pitch' was never declared: a value is read only "
                                                 "through params.declare + params.resolve (swarm/INTERFACES.md C.3)")
        self.assertIsInstance(missing.exception, params.ParamError)
        self.assertIsInstance(missing.exception, KeyError)
        self.assertEqual(context.records(), [])

    def test_a_constant_is_a_record_with_its_reason_and_source(self):
        record = params.resolve("region.grid", params.Context())
        self.assertEqual(record.as_dict(), {
            "key": "region.grid", "scope": {}, "value": 0.25, "unit": "mm", "origin": "assumed",
            "reason": "a quarter of the smallest via pitch that occurs",
            "trail": [{"what": "raster a region is grown on", "value": 0.25, "unit": "mm", "source": "knowledge/preferences.yaml routing.grid"}],
            "rule": "", "floor": None, "calculated": None, "owner": None, "stepped": None,
            "group": "Power regions", "what": "raster a region is grown on"})
        self.assertEqual(list(record.as_dict()), list(params.RECORD_KEYS))
        json.dumps(record.as_dict())

    def test_a_calculated_value_carries_its_trail_its_rule_and_its_floor(self):
        record = params.resolve("region.width", params.Context(), amps=2.4, layer="In2.Cu")
        self.assertEqual((record.value, record.unit, record.origin, record.reason), (0.48, "mm", "calculated", "IPC-2152: 2.4 A on In2.Cu"))
        self.assertEqual(record.scope, {"amps": 2.4, "layer": "In2.Cu"})
        self.assertEqual([entry["what"] for entry in record.trail], ["IPC-2152 width", "the project's own minimum", "the fab's least track"])
        self.assertEqual(record.trail[0]["inputs"]["amps"], {"value": 2.4, "unit": "A", "origin": "project", "source": "currents.yaml"})
        self.assertEqual((record.rule, record.floor["value"]), ("the largest of the three", 0.127))
        self.assertIn("region.width(amps=2.4, layer='In2.Cu') = 0.48 mm, calculated", repr(record))
        small = params.resolve("region.width", params.Context(), amps=0.1, layer="F.Cu")
        self.assertEqual(small.value, 0.20)                                          # the project's own minimum wins

    def test_a_scope_word_the_declaration_does_not_name_is_refused_and_a_missing_one_is_none(self):
        context = params.Context()
        with self.assertRaises(params.ParamError) as wrong:
            params.resolve("region.width", context, amps=1.0, net="+5V")
        self.assertEqual(str(wrong.exception), "region.width: net is no scope word of this parameter (declared: amps, layer)")
        with self.assertRaises(params.ParamError):
            params.resolve("region.grid", context, layer="F.Cu")
        seen = []
        params.declare("via.diameter", unit="mm", scope=("net_class",), what="a via's pad",
                       calc=lambda context, net_class: seen.append(net_class) or params.Value(0.6, "project", "the Default class"))
        self.assertEqual(params.resolve("via.diameter", context).scope, {"net_class": None})
        self.assertEqual(seen, [None])
        with self.assertRaises(params.ParamError):
            params.resolve("region.grid", {"not": "a context"})

    def test_one_context_calculates_a_key_and_scope_once_and_lists_its_records_sorted(self):
        calls = []

        def counted(context, amps, layer):
            calls.append((amps, layer))
            return width_calc(context, amps, layer)
        params.declare("region.width", unit="mm", scope=("amps", "layer"), what="width", calc=counted)
        first, second = params.Context(), params.Context()
        one = params.resolve("region.width", first, amps=3.0, layer="In2.Cu")
        self.assertIs(params.resolve("region.width", first, layer="In2.Cu", amps=3.0), one)       # the same record, not a second sum
        params.resolve("region.width", first, amps=1.0, layer="In2.Cu")
        params.resolve("region.grid", first)
        self.assertEqual(calls, [(3.0, "In2.Cu"), (1.0, "In2.Cu")])
        params.resolve("region.grid", second)                                        # ... the other context: another order of reads
        params.resolve("region.width", second, amps=1.0, layer="In2.Cu")
        params.resolve("region.width", second, amps=3.0, layer="In2.Cu")
        self.assertEqual([record.as_dict() for record in first.records()], [record.as_dict() for record in second.records()])
        self.assertEqual([(record.key, params.scope_text(record.scope)) for record in first.records()],
                         [("region.grid", ""), ("region.width", "amps=1.0,layer=In2.Cu"), ("region.width", "amps=3.0,layer=In2.Cu")])

    def test_a_calculation_that_gives_no_value_no_origin_or_no_reason_is_a_bug_of_its_module(self):
        cases = {"must return a params.Value, not float": lambda context: 0.5,
                 "gave the origin 'guessed'": lambda context: params.Value(0.5, "guessed", "because"),
                 "gave the origin 'owner'": lambda context: params.Value(0.5, "owner", "because"),
                 "gave no reason": lambda context: params.Value(0.5, "calculated", "  "),
                 "is no finite number": lambda context: params.Value(float("nan"), "calculated", "because"),
                 "the calculated value 0.1 mm is below the fab's least track: 0.127 mm":
                     lambda context: params.Value(0.1, "calculated", "because", floor={"value": 0.127, "what": "the fab's least track"})}
        for number, (said, calc) in enumerate(cases.items()):
            key = f"bad.value_{number}"
            params.declare(key, unit="mm", what="a bad one", calc=calc)
            with self.subTest(said=said), self.assertRaises(params.ParamError) as bug:
                params.resolve(key, params.Context())
            self.assertIn(said, str(bug.exception))


# =================================================================================== the owner's value
class TheOwnersValue(Registry):
    def test_it_lies_above_the_calculation_which_stays_visible(self):
        context = params.Context(owner={"region.width": 0.8, "region.grid": 0.2}, owner_source="x.pcbx.yaml parameters")
        record = params.resolve("region.width", context, amps=2.4, layer="In2.Cu")
        self.assertEqual((record.value, record.origin, record.owner, record.calculated), (0.8, "owner", 0.8, 0.48))
        self.assertEqual(record.reason, "x.pcbx.yaml parameters: 0.8 mm (calculated: 0.48 mm - IPC-2152: 2.4 A on In2.Cu)")
        self.assertEqual(len(record.trail), 3)                                       # the calculation is still all there
        grid = params.resolve("region.grid", context)
        self.assertEqual((grid.value, grid.origin, grid.calculated), (0.2, "owner", 0.25))
        untouched = params.resolve("region.width", params.Context(), amps=2.4, layer="In2.Cu")
        self.assertEqual((untouched.value, untouched.origin, untouched.owner, untouched.calculated), (0.48, "calculated", None, None))

    def test_the_entry_that_names_the_most_of_the_scope_comes_first_and_the_key_alone_last(self):
        context = params.Context(owner={"region.width": 0.8, "region.width@amps=2.4,layer=In2.Cu": 1.0,
                                        "region.width@layer=F.Cu": 5.0, "region.width@amps=9": 3.0})
        self.assertEqual(params.resolve("region.width", context, amps=2.4, layer="In2.Cu").value, 1.0)     # every word
        self.assertEqual(params.resolve("region.width", context, amps=2.4, layer="In1.Cu").value, 0.8)     # the key alone
        self.assertEqual(params.resolve("region.width", context, amps=1.0, layer="F.Cu").value, 5.0)       # one word: every amps on F.Cu
        self.assertEqual(params.resolve("region.width", context, amps=9, layer="F.Cu").value, 3.0)         # two entries of one word:
        self.assertEqual(context.owner_unmet(), [])                                                        # the declaration's earlier word

    def test_an_owner_s_key_is_read_in_one_form_and_an_entry_nothing_met_is_named(self):
        self.assertEqual(params.owner_key(" region.width @ layer=In2.Cu , amps=2.4 "), "region.width@amps=2.4,layer=In2.Cu")
        self.assertEqual(params.owner_key("route.clearance@net=Net-(R1,R2)-Pad1"), "route.clearance@net=Net-(R1,R2)-Pad1")   # a comma in a value
        self.assertEqual(params.owner_key("region.grid"), "region.grid")
        with self.assertRaises(params.ParamError) as refused:
            params.owner_key("region.width@In2.Cu")
        self.assertIn("after the @ come word=value pairs", str(refused.exception))
        context = params.Context(owner={"region.width@layer=In2.Cu, amps=2.4": 1.0, "region.width@layer=In9.Cu": 2.0, "region.pitch": 1.0})
        self.assertEqual(params.resolve("region.width", context, amps=2.4, layer="In2.Cu").value, 1.0)
        params.resolve("region.grid", context)
        self.assertEqual(context.owner_unmet(), ["region.pitch", "region.width@layer=In9.Cu"])            # no such key; no such layer was read

    def test_a_value_whose_owner_s_word_stands_elsewhere(self):
        def from_the_section(context, net):
            given = (context.user.get("currents") or {}).get(net)
            if given is not None:
                return params.Value(given, "owner", f"the owner's value ({context.user_source}: currents)", calculated=None)
            return params.Value(0.5, "assumed", "0.5 A for a supply net nothing is known about")
        params.declare("rules.amps", unit="A", scope=("net",), group="Currents", what="what the net carries",
                       calc=from_the_section, owner_in="`currents:` of the user file")
        self.assertEqual(params.declared()[-1].as_dict()["owner_in"], "`currents:` of the user file")
        context = params.Context(user={"currents": {"+5V": 2.0}}, user_source="x.pcbx.yaml", currents={"nets": {}})
        given = params.resolve("rules.amps", context, net="+5V")
        self.assertEqual((given.value, given.origin, given.owner, given.calculated), (2.0, "owner", 2.0, None))
        self.assertEqual(given.reason, "the owner's value (x.pcbx.yaml: currents)")
        self.assertEqual(params.resolve("rules.amps", context, net="+3V3").origin, "assumed")
        self.assertEqual((context.currents, context.user_source), ({"nets": {}}, "x.pcbx.yaml"))
        twice = params.Context(owner={"rules.amps@net=+5V": 3.0}, owner_source="x.pcbx.yaml parameters")
        with self.assertRaises(params.ParamError) as refused:
            params.resolve("rules.amps", twice, net="+5V")
        self.assertEqual(str(refused.exception), "rules.amps: the owner's value of this parameter is given as `currents:` of the user "
                                                 "file, not as `rules.amps` under `parameters:` (x.pcbx.yaml parameters)")
        with self.assertRaises(params.ParamError):                               # only a calculated value has such a place
            params.declare("rules.fixed", unit="A", what="a constant", value=1.0, origin="assumed", reason="r", source="s",
                           owner_in="`currents:` of the user file")

    def test_below_a_hard_floor_it_is_refused_and_nothing_is_recorded(self):
        context = params.Context(owner={"region.width": 0.1})
        with self.assertRaises(params.Refused) as refused:
            params.resolve("region.width", context, amps=2.4, layer="In2.Cu")
        self.assertEqual(str(refused.exception), "region.width: the owner's value 0.1 mm is below the fab's least track: 0.127 mm "
                                                 "(preferences.yaml manufacturing.profiles.jlcpcb) - nothing is weakened to make a value fit")
        self.assertEqual(context.records(), [])
        at_the_floor = params.Context(owner={"region.width": 0.127})
        self.assertEqual(params.resolve("region.width", at_the_floor, amps=2.4, layer="In2.Cu").value, 0.127)   # the floor itself is allowed
        self.assertIsInstance(refused.exception, params.ParamError)

    def test_a_value_that_is_not_of_the_parameter_s_kind_is_refused_and_nothing_is_recorded(self):
        """C-602's repair: a word is no width. Before it `wide` (and `0.9mm`) went into the rules as a width and ended
        the run that used them as a bug."""
        params.declare("region.rips", unit="count", group="Power regions", what="how often a plan may take branches up",
                       value=64, origin="assumed", reason="chosen", source="here")
        params.declare("region.fill", group="Power regions", what="is the region filled solid",
                       value=True, origin="assumed", reason="chosen", source="here")
        params.declare("region.style", group="Power regions", what="how a region joins a pad",
                       value="solid", origin="assumed", reason="chosen", source="here")
        params.declare("region.layers", group="Power regions", what="the layers a region may lie on",
                       value=["In2.Cu"], origin="assumed", reason="chosen", source="here")
        cases = (
            ("region.width", "wide", "region.width: the owner's value 'wide' is no number - the value is a number in mm, written "
                                     "without its unit"),
            ("region.width", "0.9mm", "region.width: the owner's value '0.9mm' is no number - the value is a number in mm, "
                                      "written without its unit"),
            ("region.width", True, "region.width: the owner's value True is no number - the value is a number in mm, written "
                                   "without its unit"),
            ("region.width", [0.9], "region.width: the owner's value [0.9] is no number - the value is a number in mm, written "
                                    "without its unit"),
            ("region.rips", 2.5, "region.rips: the owner's value 2.5 is no whole number - a count is one"),
            ("region.rips", "many", "region.rips: the owner's value 'many' is no whole number - a count is one"),
            ("region.fill", "yes", "region.fill: the owner's value 'yes' is neither true nor false"),
            ("region.fill", 1, "region.fill: the owner's value 1 is neither true nor false"),
            ("region.style", 3, "region.style: the owner's value 3 is no text - the value is a word such as 'solid'"),
            ("region.layers", "In3.Cu", "region.layers: the owner's value is a str, the value is a list"),
        )
        for key, own, said in cases:
            with self.subTest(key=key, own=own):
                context = params.Context(owner={key: own})
                scope = {"amps": 2.4, "layer": "In2.Cu"} if key == "region.width" else {}
                with self.assertRaises(params.ParamError) as refused:
                    params.resolve(key, context, **scope)
                self.assertEqual(str(refused.exception), said)
                self.assertNotIsInstance(refused.exception, params.Refused)        # not 'below a floor': no value at all
                self.assertEqual(context.records(), [])
        taken = params.Context(owner={"region.width": 1, "region.rips": 8, "region.fill": False, "region.style": "thermal",
                                      "region.layers": ["In3.Cu"]})
        self.assertEqual(params.resolve("region.width", taken, amps=2.4, layer="In2.Cu").value, 1)      # a whole number is a width
        self.assertEqual([params.resolve(key, taken).value for key in ("region.rips", "region.fill", "region.style", "region.layers")],
                         [8, False, "thermal", ["In3.Cu"]])


# =================================================================================== a step, and the check
class StepsAndTheCheck(Registry):
    def test_a_value_that_gave_way_is_said_with_requested_and_delivered(self):
        context = params.Context()
        record = params.resolve("region.width", context, amps=2.4, layer="In2.Cu")
        stepped = context.step(record, 0.3, "the neck between U1.5 and C7 has 0.3 mm of room")
        self.assertEqual((stepped.value, stepped.stepped), (0.3, {"requested": 0.48, "delivered": 0.3,
                                                                   "why": "the neck between U1.5 and C7 has 0.3 mm of room"}))
        self.assertEqual((record.value, record.stepped), (0.48, None))               # the record that was read stands
        self.assertEqual([entry.stepped is not None for entry in context.records()], [False, True])
        with self.assertRaises(params.Refused) as refused:
            context.step(record, 0.1, "no room at all")
        self.assertIn("the step 0.1 mm is below the fab's least track: 0.127 mm", str(refused.exception))
        with self.assertRaises(params.ParamError):
            context.step(record, 0.3, " ")

    def test_the_check_names_every_record_without_an_origin_or_a_reason(self):
        context = params.Context()
        good = [params.resolve("region.grid", context), params.resolve("region.width", context, amps=1.0, layer="F.Cu")]
        self.assertEqual(params.problems(good), [])
        bad = params.Record()
        for name in params.RECORD_KEYS:
            setattr(bad, name, None)
        bad.key, bad.scope, bad.unit, bad.origin, bad.reason = "x.y", {"net": "+5V"}, "furlong", "guessed", ""
        self.assertEqual(params.problems(good + [bad]), [
            "x.y(net=+5V): the origin 'guessed' is none of calculated, standard, fab, stackup, project, owner, assumed",
            "x.y(net=+5V): no reason", "x.y(net=+5V): the unit 'furlong' is not known"])

    def test_the_origins_and_units_are_the_contract_s(self):
        self.assertEqual(params.ORIGINS, ("calculated", "standard", "fab", "stackup", "project", "owner", "assumed"))
        self.assertEqual(params.UNITS, ("mm", "A", "V", "K", "ps", "ps/mm", "ohm", "count", "ratio", "s", ""))


if __name__ == "__main__":
    unittest.main()
