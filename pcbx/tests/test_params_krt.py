"""
Tests of pcbx.params.krt (task C-602): the table "option of KiCadRoutingTools' dialog -> what stands for it in pcbx".

* every option has a tab of the tool, a sentence, and a kind; nothing is said twice;
* every flag the table names is a flag of the VENDORED tool (its own krt_capabilities.py reads them from its scripts),
  and every default it names by name is in the tool's own routing_defaults.py;
* a key the table names is declared in the registry - or belongs to a package of pcbx v2 whose values are not in
  this build yet (kind "later"); where ANY key of such a prefix is declared, EVERY key of it the table names must be
  (else the row would lie). The registry the table is held against is THIS BUILD's whole one: every
  pcbx/<package>/values.py is imported first, whichever test runs first. Since the packages of F2 to F4 are in the
  tree no row is "later": the keys are named as those packages declare them (the repair of 2026-12-07);
* with a context, a value that holds for every board is read and shown with its reason;
* THE COMMAND (class TheCommand, with KiCad: the netlist of a copy of the small board): `pcbx params --krt` lays
  the table into the document as `result.krt` - whole, also where `--key` narrows the list of values - and only
  when it is asked for; `result.owner.entries` says which line of `parameters:` gave which value (a line without
  a net is every net's but the one that has a line of its own).

The classes TheTable and WithAContext need no KiCad.
"""
import contextlib
import importlib.util
import io
import json
import re
import shutil
import unittest
import uuid
from pathlib import Path

from pcbx import cli, kicad, params
from pcbx.params import krt, values

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "pcbx" / "ext" / "kicadroutingtools"
SMALL = ROOT / "bench" / "boards" / "synth_led_2layer" / "route"      # the small board of the benchmark, placed
STEM = "synth_led_2layer"
TMP = ROOT / "tmp" / "builder"
KINDS = ("value", "command", "none", "later")
ROWS_AT_LEAST = 90                               # the tool's dialog has about a hundred fields on its seven tabs


def tool_flags() -> set:
    """Every command-line flag of the vendored tool, as its own inventory reads them from its scripts."""
    spec = importlib.util.spec_from_file_location("krt_capabilities_of_the_tool", TOOL / "krt_capabilities.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    found = set()
    for flags in module.capabilities()["flags"].values():
        found.update(flags)
    return found


def the_whole_registry():
    """Every value of THIS BUILD declared: every pcbx/<package>/values.py imported (as `pcbx params` does it), the
    knowledge base's numbers and the code's - whichever test of this module runs first. -> what could not be loaded."""
    from pcbx.params import cli as params_cli
    _modules, failed, _noted = params_cli.values_modules()
    return failed


class TheTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.failed = the_whole_registry()
        cls.rows = krt.table()
        cls.declared = {declaration.key for declaration in params.declared()}

    def test_the_registry_of_this_build_is_whole(self):
        self.assertEqual(self.failed, [], "a values module that cannot be loaded would hide its keys from this test")
        for prefix in ("route.", "fab.", "pref.", "code.", "region.", "zone.", "tune.", "fanout."):
            with self.subTest(prefix=prefix):
                self.assertTrue(any(key.startswith(prefix) for key in self.declared), "the package's values are in this build")

    def test_every_option_has_its_tab_its_kind_and_a_sentence(self):
        self.assertGreaterEqual(len(self.rows), ROWS_AT_LEAST)
        seen = set()
        for row in self.rows:
            with self.subTest(option=f"{row['tab']}: {row['option']}"):
                self.assertIn(row["tab"], krt.TABS)
                self.assertIn(row["kind"], KINDS)
                self.assertTrue(row["option"].strip())
                self.assertGreater(len(row["says"].split()), 5, "a sentence says how pcbx gets the value, or why it has none")
                self.assertNotIn((row["tab"], row["option"]), seen)
                seen.add((row["tab"], row["option"]))
        self.assertEqual({row["tab"] for row in self.rows}, set(krt.TABS))

    def test_every_flag_is_one_of_the_vendored_tool(self):
        known = tool_flags()
        self.assertGreater(len(known), 50)
        named = 0
        for row in self.rows:
            for flag in re.findall(r"--[a-z0-9][a-z0-9-]*", row["flag"] or ""):
                named += 1
                with self.subTest(option=row["option"], flag=flag):
                    self.assertIn(flag, known)
        self.assertGreater(named, 60)

    def test_a_default_named_by_name_is_in_the_tools_own_file(self):
        defaults = krt.tool_defaults()
        self.assertGreater(len(defaults), 20, "the vendored routing_defaults.py is read as text")
        by_name = 0
        for tab, option, _flag, default, _keys, _says in krt.OPTIONS:
            if re.fullmatch(r"[A-Z][A-Z0-9_]+", default):
                by_name += 1
                with self.subTest(option=f"{tab}: {option}", default=default):
                    self.assertIn(default, defaults)
        self.assertGreater(by_name, 30)
        for row in self.rows:
            self.assertIn("value", row["default"])

    def test_a_key_is_declared_or_belongs_to_a_package_that_is_not_in_this_build(self):
        later_declared = {prefix for prefix in krt.LATER if any(key.startswith(prefix) for key in self.declared)}
        for row in self.rows:
            for entry in row["counterpart"]:
                key = entry["key"]
                with self.subTest(option=row["option"], key=key):
                    self.assertTrue(params.KEY_FORM.match(key), "a key of the registry")
                    self.assertEqual(entry["declared"], key in self.declared)
                    if key not in self.declared:
                        self.assertTrue(key.startswith(krt.LATER), "a key of v1 the table names is in the registry")
                        self.assertFalse(key.startswith(tuple(later_declared)) if later_declared else False,
                                         "its package declares values in this build - but not this key: the row lies")
            with self.subTest(option=row["option"]):
                here = [entry for entry in row["counterpart"] if entry["declared"]]
                if here:
                    self.assertEqual(row["kind"], "value")
                elif row["counterpart"]:
                    self.assertEqual(row["kind"], "later")
                else:
                    self.assertIn(row["kind"], ("command", "none"))

    def test_the_kinds_are_all_there(self):
        kinds = {kind: sum(1 for row in self.rows if row["kind"] == kind) for kind in KINDS}
        self.assertGreater(kinds["value"], 30, kinds)
        self.assertGreater(kinds["none"], 5, kinds)
        self.assertGreater(kinds["command"], 3, kinds)

    def test_the_values_of_pcbx_v2_are_named_as_their_packages_declare_them(self):
        """The repair of 2026-12-07 10:40: the table named region.grid, region.reach_factor, tune.chamfer,
        tune.segment_min and four via.* keys - names of the plan, not of the packages that came (B-202, B-301, B-401)."""
        named = {entry["key"] for row in self.rows for entry in row["counterpart"]}
        self.assertEqual(sorted(key for key in named if key not in self.declared), [], "every key the table names is in this build")
        for gone in ("region.grid", "region.reach_factor", "tune.chamfer", "tune.segment_min", "via.clearance", "via.diameter",
                     "via.drill", "via.pad_web", "place.ring_gap"):
            self.assertNotIn(gone, named)
        by_option = {(row["tab"], row["option"]): [entry["key"] for entry in row["counterpart"]] for row in self.rows}
        self.assertEqual(by_option[("Differential", "Chamfer extra multiplier")], ["tune.chamfer_widths"])
        self.assertEqual(by_option[("Fanout", "Via size")], ["route.via_diameter", "fanout.via_diameter"])
        self.assertEqual(by_option[("Planes", "Voronoi seed interval")], ["region.width", "region.rips", "region.neck_mm"])
        self.assertIn("code.route.grid.grid_step_mm", by_option[("Planes", "Analysis grid step")])
        self.assertEqual([row["kind"] for row in self.rows].count("later"), 0, "no row waits for a package any more")


class WithAContext(unittest.TestCase):
    def test_a_value_that_holds_for_every_board_is_shown_with_its_reason(self):
        the_whole_registry()
        rows = krt.table(params.Context())
        shown = [entry for row in rows for entry in row["counterpart"] if "value" in entry]
        self.assertGreater(len(shown), 20)
        for entry in shown:
            with self.subTest(key=entry["key"]):
                self.assertTrue(entry["reason"])
                self.assertIn(entry["origin"], params.ORIGINS)
        per_net = [entry for row in rows for entry in row["counterpart"] if entry.get("note")]
        self.assertTrue(per_net, "a key with a scope has one value per net: the row says where they are listed")
        self.assertFalse([entry for row in rows for entry in row["counterpart"] if entry.get("error")])


def pcbx(*argv):
    """python -m pcbx ... in this process -> (exit code, the ONE document, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main([str(a) for a in argv])
    lines = out.getvalue().splitlines()
    assert len(lines) == 1, f"stdout holds {len(lines)} lines, not one document: {out.getvalue()[:400]}"
    return code, json.loads(lines[0]), err.getvalue()


class TheCommand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            kicad.find()
        except kicad.KiCadError as error:
            raise unittest.SkipTest(f"no KiCad here: {error}")
        cls.tmp = TMP / f"test_params_krt_{uuid.uuid4().hex[:8]}"
        shutil.copytree(SMALL, cls.tmp / "in")
        cls.board = cls.tmp / "in" / f"{STEM}.kicad_pcb"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_table_comes_with_the_document_when_it_is_asked_for(self):
        code, plain, _stderr = pcbx("params", self.board, "--short", "--key", "fab.")
        self.assertEqual(code, 0)
        self.assertNotIn("krt", plain["result"])
        code, document, _stderr = pcbx("params", self.board, "--short", "--krt", "--key", "fab.")
        self.assertEqual(code, 0, document["errors"])
        rows = document["result"]["krt"]
        self.assertEqual([(row["tab"], row["option"]) for row in rows], [(tab, option) for tab, option, *_rest in krt.OPTIONS])
        self.assertTrue(all(record["key"].startswith("fab.") for record in document["result"]["parameters"]))    # the LIST is narrowed ...
        by_option = {(row["tab"], row["option"]): row for row in rows}
        cost = by_option[("Route", "Via cost")]["counterpart"][0]                                                # ... the table is whole
        self.assertEqual((cost["key"], cost["declared"]), ("pref.routing.cost_per_net.via", True))
        self.assertTrue(cost["reason"] and "value" in cost)
        holes = by_option[("Route", "Hole-to-hole clearance")]["counterpart"][0]
        listed = {record["key"]: record for record in document["result"]["parameters"]}
        self.assertEqual((holes["key"], holes["value"]), ("fab.hole_to_hole", listed["fab.hole_to_hole"]["value"]))    # this board's own value
        self.assertFalse([entry for row in rows for entry in row["counterpart"] if entry.get("error")])
        self.assertEqual([row["kind"] for row in rows].count("value") > 30, True)

    def test_which_line_of_the_owners_file_gave_a_value(self):
        code, document, _stderr = pcbx("params", self.board, "--short", "--key", "route.clearance")
        nets = sorted(record["scope"]["net"] for record in document["result"]["parameters"])
        self.assertGreater(len(nets), 2)
        self.assertEqual(document["result"]["owner"], {"file": None, "parameters": 0, "entries": {}})
        own = nets[0]
        user = self.tmp / "in" / f"{STEM}.pcbx.yaml"
        user.write_text(f'parameters:\n  route.clearance: 0.3\n  "route.clearance@net={own}": 0.4\n', encoding="utf-8")
        try:
            code, document, _stderr = pcbx("params", self.board, "--short")
        finally:
            user.unlink()
        self.assertEqual(code, 0, document["errors"])
        owner = document["result"]["owner"]
        self.assertEqual(owner["parameters"], 2)
        self.assertEqual(owner["entries"], {
            "route.clearance": [f"route.clearance(net={net})" for net in nets[1:]],          # every net but the one with a line of its own
            f"route.clearance@net={own}": [f"route.clearance(net={own})"]})
        values_of = {record["scope"]["net"]: record["value"] for record in document["result"]["parameters"] if record["key"] == "route.clearance"}
        self.assertEqual((values_of[own], {values_of[net] for net in nets[1:]}), (0.4, {0.3}))


if __name__ == "__main__":
    unittest.main()
