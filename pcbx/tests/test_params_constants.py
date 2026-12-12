"""
C-601 (F6-1) - the named numbers of pcbx's own code as records of the registry (pcbx.params.constants).

  * THE READER, on a small module text: a constant is a name in capitals assigned once at the top level to a number,
    a truth value, a tuple or list of numbers, arithmetic of numbers, or a mapping with text keys (its entries that
    are such values); texts, names, calls, what stands indented or inside a text over several lines are none; a name
    assigned twice is said; the comment is the line's own with the lines that continue it, else the lines above;
  * AGAINST PYTHON'S OWN PARSER: on EVERY module of this tree the reader finds the same names, lines and values as
    `ast` does - the reader works on lines (it runs with every `pcbx params`), the parser says what is true;
  * THE TREE AS IT IS: every key reads; its record names the file and the line, and that line of the file holds the
    name; origin and reason follow the comment (a source named: standard; ASSUMED, no source, no comment: assumed);
    file formats, exit codes and unit constants are no parameters;
  * what the reader found is kept with each module's size and time, and a module is opened again only when one of
    the two changed; a cache that cannot be read changes nothing;
  * these values hold for every board: an entry under `parameters:` is refused with the file and the line, by the
    registry and by a run that takes the owner's values.

Pure: no KiCad and no board.
"""
import ast
import json
import re
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx import params
from pcbx.params import constants, values
from pcbx.rules import currents as currents_module
from pcbx.run import InputError

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_params_code_{uuid.uuid4().hex[:8]}"
NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")

SMALL = '''"""
A module of the engine. In its text a line may look like a constant:
IN_THE_TEXT = 5
"""
from typing import Dict

SCHEMA = 1
BOARD_WIDE = 0.80            # ACCEPTANCE section 6: ground copper over at least 80 % of the outline
POUR_SIDE = 0.50             # ASSUMED: a two-layer side with a ground zone over half the board
READ_ROUNDS = 3              # ASSUMED (B-303R): how often one settle reads the fill, and
#                              takes copper back for it
# A block of its own: it stands above the next name and belongs to it.
# Two lines of it (D-148).
MEMORY_LIMIT_MB = 2500.0
NO_WORD = 7

# ---------------------------------------------------------------- a heading is no comment
AFTER_A_HEADING = -1.5e-3
TIMEOUT_S: float = 60 * 5    # five minutes
PAIR = (0.1, 0.2)            # a pair of numbers
NAMES = ("a", "b")
TEXT = "5"
BUILT = BOARD_WIDE * 2
CALLED = float("0.5")
NOTHING = None
DEFAULTS = {
    "max_groups": 6,          # ASSUMED: more groups cost more starts than they gain
    "grid_step": None,        # the tool's own
    "share": 0.5, "quick": True,
    "name": "x",
}
BY_NUMBER = {1: 2.0}
TWICE = 1                    # the first
TWICE = 2
lower_case = 9
if True:
    INDENTED = 4


class Holder:
    INSIDE = 3
'''


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def by_parser(text: str) -> dict:
    """{name: {"line", "value" | None, "entries" | None, "twice"}} of a module's source by Python's own parser: the first
    assignment of a name in capitals at the top level, where its value is made of numbers alone - this test's own reading."""
    def number(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (bool, int, float)):
            return node.value
        allowed = (ast.BinOp, ast.UnaryOp, ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Pow, ast.USub, ast.UAdd)
        inner = list(ast.walk(node))
        if isinstance(node, (ast.BinOp, ast.UnaryOp)) and all(isinstance(one, allowed) for one in inner) and all(
                isinstance(one.value, (int, float)) and not isinstance(one.value, bool) for one in inner if isinstance(one, ast.Constant)):
            return eval(compile(ast.Expression(node), "<constant>", "eval"), {"__builtins__": {}})      # numbers and + - * / alone
        raise ValueError

    def value_of(node):
        if isinstance(node, (ast.Tuple, ast.List)):
            if not node.elts:
                raise ValueError
            return [number(element) for element in node.elts]
        return number(node)

    seen, found = set(), {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name, right = node.targets[0].id, node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            name, right = node.target.id, node.value
        else:
            continue
        if not NAME.match(name):
            continue
        if name in seen:
            if name in found:
                found[name]["twice"] = True
            continue
        seen.add(name)
        if isinstance(right, ast.Dict):
            if not all(isinstance(key, ast.Constant) and isinstance(key.value, str) for key in right.keys):
                continue
            entries = {}
            for key, held in zip(right.keys, right.values):
                try:
                    entries[key.value] = value_of(held)
                except ValueError:
                    pass
            if entries:
                found[name] = {"line": node.lineno, "value": None, "entries": entries, "twice": False}
            continue
        try:
            found[name] = {"line": node.lineno, "value": value_of(right), "entries": None, "twice": False}
        except ValueError:
            continue
    return found


def by_reader(text: str) -> dict:
    return {record["name"]: {"line": record["line"], "value": record["value"], "twice": record["twice"],
                             "entries": None if record["entries"] is None else {key: held["value"] for key, held in record["entries"].items()}}
            for record in constants.scan(text)}


# =================================================================================== the reader
class TheReader(unittest.TestCase):
    def setUp(self):
        self.found = {record["name"]: record for record in constants.scan(SMALL)}

    def test_what_is_a_constant_and_what_is_not(self):
        self.assertEqual([record["name"] for record in constants.scan(SMALL)],
                         ["SCHEMA", "BOARD_WIDE", "POUR_SIDE", "READ_ROUNDS", "MEMORY_LIMIT_MB", "NO_WORD", "AFTER_A_HEADING",
                          "TIMEOUT_S", "PAIR", "DEFAULTS", "TWICE"])
        self.assertEqual({name: record["value"] for name, record in self.found.items() if record["entries"] is None},
                         {"SCHEMA": 1, "BOARD_WIDE": 0.8, "POUR_SIDE": 0.5, "READ_ROUNDS": 3, "MEMORY_LIMIT_MB": 2500.0, "NO_WORD": 7,
                          "AFTER_A_HEADING": -0.0015, "TIMEOUT_S": 300, "PAIR": [0.1, 0.2], "TWICE": 1})
        self.assertEqual({key: held["value"] for key, held in self.found["DEFAULTS"]["entries"].items()},
                         {"max_groups": 6, "share": 0.5, "quick": True})                 # None and a text are no values
        self.assertEqual([name for name, record in self.found.items() if record["twice"]], ["TWICE"])
        self.assertEqual(self.found["BOARD_WIDE"]["line"], SMALL.split("\n").index(
            "BOARD_WIDE = 0.80            # ACCEPTANCE section 6: ground copper over at least 80 % of the outline") + 1)
        self.assertEqual(by_reader(SMALL), by_parser(SMALL))                             # ... as Python's own parser reads it

    def test_statements_over_several_lines_and_texts_that_look_like_code(self):
        tricky = ('A = (\n    0.1, 0.2,   # two\n)\nB = foo("""\ntext ( [ {\nC = 1\n""")\nD = 3   # after\nE = """one line"""\nF = 4\n'
                  'G = "a # b"  # real\nH = {"x": (1,\n           2)}\nI = 5\n')
        self.assertEqual(by_reader(tricky), by_parser(tricky))
        self.assertEqual({name: held["value"] if held["entries"] is None else held["entries"] for name, held in by_reader(tricky).items()},
                         {"A": [0.1, 0.2], "D": 3, "F": 4, "H": {"x": [1, 2]}, "I": 5})          # C stands in a text: no constant
        self.assertEqual([record["comment"] for record in constants.scan(tricky)], ["two", "after", "", "", ""])

    def test_the_comment_of_a_constant(self):
        said = {name: record["comment"] for name, record in self.found.items()}
        self.assertEqual(said["BOARD_WIDE"], "ACCEPTANCE section 6: ground copper over at least 80 % of the outline")
        self.assertEqual(said["READ_ROUNDS"], "ASSUMED (B-303R): how often one settle reads the fill, and takes copper back for it")
        self.assertEqual(said["MEMORY_LIMIT_MB"], "A block of its own: it stands above the next name and belongs to it. Two lines of it (D-148).")
        self.assertEqual((said["SCHEMA"], said["NO_WORD"], said["AFTER_A_HEADING"]), ("", "", ""))       # none; a heading is none
        self.assertEqual(said["TIMEOUT_S"], "five minutes")
        entries = self.found["DEFAULTS"]["entries"]
        self.assertEqual(entries["max_groups"]["comment"], "ASSUMED: more groups cost more starts than they gain")
        self.assertEqual((entries["share"]["comment"], entries["quick"]["comment"]), ("", ""))
        self.assertEqual(entries["max_groups"]["line"], self.found["DEFAULTS"]["line"] + 1)

    def test_origin_and_reason_follow_the_comment(self):
        begins = "pcbx's code (pcbx/x.py LIMIT)"
        self.assertEqual(constants.judged("pcbx/x.py", "LIMIT", "N-016 (5): the neck of a pad is at most this long"),
                         ("standard", f"{begins}: N-016 (5): the neck of a pad is at most this long"))
        self.assertEqual(constants.judged("pcbx/x.py", "LIMIT", "ASSUMED (B-303R): by eye"), ("assumed", f"{begins}: ASSUMED (B-303R): by eye"))
        self.assertEqual(constants.judged("pcbx/x.py", "LIMIT", "an external backend without --time-limit"),
                         ("assumed", f"{begins}: an external backend without --time-limit; no source is named there: ASSUMED"))
        self.assertEqual(constants.judged("pcbx/x.py", "LIMIT", ""), ("assumed", f"{begins}; the code says nothing of it: ASSUMED"))
        for comment, cited in (("ACCEPTANCE.md E21, LAYOUT_NOTES.md:179", True), ("HR-MFG-02: a run stays below 2.0 mm", True),
                               ("the 3 GB of D-148", True), ("measured on synth_led_2layer: 3 of 3", True), ("IPC-2152", True),
                               ("knowledge/preferences.yaml power_regions.neck_min_mm", True), ("what KiCad's DRC counts", False),
                               ("the raster what lies on the board is drawn on", False), ("... and at most this wide", False)):
            self.assertIs(constants.cites(comment), cited, comment)

    def test_the_key_of_a_constant(self):
        self.assertEqual(constants.key_of("pcbx/layerplan.py", "BOARD_WIDE"), "code.layerplan.board_wide")
        self.assertEqual(constants.key_of("pcbx/route/backends/_adopt.py", "NEAR_MM"), "code.route.backends.adopt.near_mm")
        self.assertEqual(constants.key_of("pcbx/rules/__init__.py", "NECK_LENGTH_MM"), "code.rules.neck_length_mm")
        self.assertEqual(constants.key_of("pcbx/route/backends/kicadroutingtools.py", "DEFAULTS", "max_groups"),
                         "code.route.backends.kicadroutingtools.defaults.max_groups")
        for name in ("SCHEMA", "KICAD_SCHEMA", "EXIT_BUG", "BUSY_EXIT", "UUID_FORMAT", "SQRT2", "MM2_PER_IN2", "NM", "UNITS", "KIND_IDS",
                     "LAYER_COLOURS", "SHEETS_MM"):
            self.assertTrue(constants.NO_PARAMETER.match(name), name)
        for name in ("BOARD_WIDE", "NEAR_MM", "DEFAULTS", "RANK", "LAYER_COST", "EPS"):
            self.assertFalse(constants.NO_PARAMETER.match(name), name)


# =================================================================================== against Python's own parser
class AgainstPythonsOwnParser(unittest.TestCase):
    def test_on_every_module_of_the_tree_the_reader_finds_what_the_parser_finds(self):
        listed = constants.modules()
        self.assertGreater(len(listed), 100)
        self.assertFalse([file for file, _path in listed if "/tests/" in file or "/ext/" in file])
        met = 0
        for file, path in listed:
            text = path.read_text(encoding="utf-8")
            read, true = by_reader(text), by_parser(text)
            self.assertEqual(sorted(read), sorted(true), file)
            for name in true:
                self.assertEqual(read[name], true[name], f"{file} {name}")
            met += len(true)
        self.assertGreater(met, 300)


# =================================================================================== the tree as it is
class TheTree(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {key: params.resolve(key, params.Context()) for key in constants.KEYS}
        cls.lines = {}

    def line_of(self, file: str, line: int) -> str:
        if file not in self.lines:
            self.lines[file] = (ROOT / file).read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
        return self.lines[file][line - 1]

    def test_every_key_reads_and_names_its_file_and_line(self):
        self.assertGreater(len(constants.KEYS), 350)
        self.assertEqual(len(set(constants.KEYS)), len(constants.KEYS))
        for key in constants.KEYS:
            record = self.records[key]
            file, line, name = constants.place_of(key)
            self.assertTrue(key.startswith("code.") and (ROOT / file).is_file(), key)
            word = name.partition("[")[2].strip("]'") or name                    # an entry: its own word stands on its line
            self.assertIn(word, self.line_of(file, line), key)
            self.assertEqual((record.trail, record.scope), ([{"what": f"{file}:{line} {name}", "value": record.value, "unit": record.unit,
                                                              "source": f"{file}:{line}"}], {}), key)
            self.assertIn(record.origin, ("standard", "assumed"), key)
            self.assertTrue(record.reason.startswith(f"pcbx's code ({file} {name})"), key)
            self.assertEqual("ASSUMED" in record.reason, record.origin == "assumed", key)
            self.assertIn(record.unit, params.UNITS, key)
            self.assertTrue(record.group.startswith("Code: ") and record.what.startswith(f"{name} of {file}"), key)
            self.assertFalse(constants.NO_PARAMETER.match(name.partition("[")[0]), key)
        self.assertEqual(params.problems(list(self.records.values())), [])
        mine = [declaration for declaration in params.declared() if declaration.key.startswith(constants.PREFIXES)]
        self.assertEqual(sorted(declaration.key for declaration in mine), sorted(constants.KEYS))
        for declaration in mine:
            self.assertEqual(declaration.module, "pcbx.params.constants", declaration.key)
            self.assertIn("a constant of pcbx's code (pcbx/", declaration.owner_in, declaration.key)
        for line in constants.NOT_DECLARED:                                           # what is not a record is said with its place
            self.assertRegex(line, r"^pcbx/[\w/]+\.py(:\d+ \S+)?: ")
        self.assertEqual((values.code_constants(), values.constants_failure, values.CODE_PREFIXES), (constants, "", constants.PREFIXES))

    def test_values_as_the_code_gives_them(self):
        for key, value, unit, origin, says in (
                ("code.layerplan.board_wide", 0.8, "", "standard",
                 "pcbx's code (pcbx/layerplan.py BOARD_WIDE): ACCEPTANCE section 6: ground copper over at least 80 % of the outline"),
                ("code.layerplan.pour_side", 0.5, "", "assumed",
                 "pcbx's code (pcbx/layerplan.py POUR_SIDE): ASSUMED: a two-layer side with a ground zone over half the board is the pour side"),
                ("code.layerplan.plane_signal_share", 0.05, "ratio", "assumed", "; no source is named there: ASSUMED"),
                ("code.route.run.read_rounds", 3, "", "assumed",                             # the comment goes on in the next line
                 "as the judge will read it, and takes copper back for it, before the judge is asked"),
                ("code.route.run.backend_default_s", 900.0, "s", "assumed", "an external backend without --time-limit; no source is named"),
                ("code.route.power.neck_search_mm", 2.0, "mm", "standard", "N-016 (5): the neck of a pad is at most this long"),
                ("code.rules.neck_length_mm", 2.0, "mm", "standard", "ACCEPTANCE_NOTES N-016 (5)"),
                ("code.route.grid.grid_step_mm", 0.05, "mm", None, "pcbx/route/grid.py GRID_STEP_MM"),
                ("code.rules.currents.fallback_supply_a", 0.5, "A", None, "FALLBACK_SUPPLY_A"),
                ("code.route.backends.kicadroutingtools.defaults.max_groups", 6, "", "assumed",
                 "pcbx's code (pcbx/route/backends/kicadroutingtools.py DEFAULTS['max_groups']); the code says nothing of it: ASSUMED"),
                ("code.route.backends.kicadroutingtools.defaults.group_limit_factor", 1.6, "", "assumed",
                 "a group may take this many times its even share of the time that is left")):
            record = self.records[key]
            self.assertEqual((record.value, record.unit), (value, unit), key)
            if origin is not None:
                self.assertEqual(record.origin, origin, key)
            self.assertIn(says, record.reason, key)
        for no_parameter in ("code.layerplan.schema", "code.run.exit_no_outline", "code.place.candidates.units.p",
                             "code.route.run.drc_rules", "code.route.backends.kicadroutingtools.defaults.grid_step",
                             "code.route.backends.kicadroutingtools.version"):
            self.assertFalse(params.is_declared(no_parameter), no_parameter)

    def test_an_entry_under_parameters_is_refused_with_the_file_and_the_line(self):
        key = "code.layerplan.board_wide"
        file, line, _name = constants.place_of(key)
        place = f"a constant of pcbx's code ({file}, line {line}): it holds for every board, and changing it is a change of the engine"
        with self.assertRaises(params.ParamError) as refused:
            params.resolve(key, params.Context(owner={key: 0.7}))
        self.assertIn(f"is given as {place}, not as `{key}` under `parameters:`", str(refused.exception))
        run = values.Honoured(params.Context(owner={key: 0.7}, user_source="x.pcbx.yaml"))
        with self.assertRaises(InputError) as refused:
            run.nets({}, currents_module.default_dt_k())
        self.assertIn(f"names no parameter, net or layer of this board: {key} (the owner's value of {key} is given as {place})",
                      str(refused.exception))


# =================================================================================== what was read is kept
class WhatWasReadIsKept(unittest.TestCase):
    def setUp(self):
        self.root = TMP / f"kept_{uuid.uuid4().hex[:6]}" / "pkg"
        (self.root / "sub").mkdir(parents=True)
        (self.root / "tests").mkdir()
        (self.root / "a.py").write_text("LIMIT_MM = 2.0   # N-016: the limit\n", encoding="utf-8")
        (self.root / "sub" / "_b.py").write_text("ROUNDS = 3\nROUNDS = 4\nBUDGET_S = 60 * 2   # ASSUMED\n", encoding="utf-8")
        (self.root / "tests" / "test_a.py").write_text("NOT_READ = 1\n", encoding="utf-8")
        self.cache = self.root.parent / "scan.json"

    def opened(self):
        """Path.read_text with every file that is opened written down."""
        real, seen = Path.read_text, []

        def read_text(path, *args, **kwargs):
            seen.append(Path(path).name)
            return real(path, *args, **kwargs)
        return mock.patch.object(Path, "read_text", autospec=True, side_effect=read_text), seen

    def test_a_module_is_opened_again_only_when_it_changed(self):
        first, failed = constants.scanned(self.root, self.cache)
        self.assertEqual((sorted(first), failed), (["pkg/a.py", "pkg/sub/_b.py"], []))                  # the tests are not read
        self.assertEqual([(record["name"], record["value"], record["twice"]) for record in first["pkg/sub/_b.py"]],
                         [("ROUNDS", 3, True), ("BUDGET_S", 120, False)])
        kept = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual((kept["schema"], sorted(kept["modules"])), (constants.CACHE_SCHEMA, ["pkg/a.py", "pkg/sub/_b.py"]))
        patch, seen = self.opened()
        with patch:
            again, _failed = constants.scanned(self.root, self.cache)
        self.assertEqual((again, seen), (first, ["scan.json"]))                                         # no module was opened
        (self.root / "a.py").write_text("LIMIT_MM = 2.5   # N-016: the limit, now wider\nNEW = 1\n", encoding="utf-8")
        patch, seen = self.opened()
        with patch:
            changed, _failed = constants.scanned(self.root, self.cache)
        self.assertEqual(sorted(seen), ["a.py", "scan.json"])                                           # the one that changed
        self.assertEqual([(record["name"], record["value"]) for record in changed["pkg/a.py"]], [("LIMIT_MM", 2.5), ("NEW", 1)])
        self.assertEqual(changed["pkg/sub/_b.py"], first["pkg/sub/_b.py"])
        (self.root / "sub" / "_b.py").unlink()                                                          # a module that is gone
        gone, _failed = constants.scanned(self.root, self.cache)
        self.assertEqual(sorted(gone), ["pkg/a.py"])
        self.assertEqual(sorted(json.loads(self.cache.read_text(encoding="utf-8"))["modules"]), ["pkg/a.py"])

    def test_a_cache_that_cannot_be_used_changes_nothing(self):
        plain, _failed = constants.scanned(self.root)                                 # no cache at all
        self.assertFalse(self.cache.exists())
        self.cache.write_text("{ not json", encoding="utf-8")
        self.assertEqual(constants.scanned(self.root, self.cache)[0], plain)          # ... one that cannot be read: read again, written anew
        self.assertEqual(json.loads(self.cache.read_text(encoding="utf-8"))["schema"], constants.CACHE_SCHEMA)
        other = json.loads(self.cache.read_text(encoding="utf-8"))
        other["reader"] = [1, 2]                                                 # ... one another reader wrote
        other["modules"]["pkg/a.py"]["constants"] = []
        self.cache.write_text(json.dumps(other), encoding="utf-8")
        self.assertEqual(constants.scanned(self.root, self.cache)[0], plain)
        self.assertEqual(constants.scanned(self.root, self.root / "no" / "such" / "folder" / "scan.json")[0], plain)

    def test_the_constants_of_a_folder_are_declared_with_what_could_not_be(self):
        with mock.patch.dict(params._declared), mock.patch.dict(constants._declared_at, clear=True), mock.patch.object(constants, "NOT_DECLARED", []):
            keys = constants.declare_all(self.root, self.cache)
            self.assertEqual(keys, ["code.a.limit_mm", "code.sub.b.budget_s"])
            limit = params.resolve("code.a.limit_mm", params.Context())
            self.assertEqual((limit.value, limit.unit, limit.origin, limit.reason),
                             (2.0, "mm", "standard", "pcbx's code (pkg/a.py LIMIT_MM): N-016: the limit"))
            self.assertEqual(params.resolve("code.sub.b.budget_s", params.Context()).value, 120)
            self.assertEqual(len(constants.NOT_DECLARED), 1)
            self.assertIn("pkg/sub/_b.py:1 ROUNDS: assigned twice at the top of the module", constants.NOT_DECLARED[0])
        self.assertFalse(params.is_declared("code.a.limit_mm"))


if __name__ == "__main__":
    unittest.main()
