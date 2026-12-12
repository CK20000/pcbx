# Calculated parameters with their reasons, and the dialog that shows them (C-003, serves F6)

## 1. The problem in pcbx's words

The owner never has to edit a value: for EVERY parameter the engine needs (widths, clearances, via sizes, spacing, area
margins, meander geometry, fan-out vias, plane necks, grids) pcbx chooses the value from calculation and shows the
reason - formula, inputs, source (IPC-2152 / IPC-2221, the fab's capability, the stack-up, the project's own rules).
Editing stays possible, never needed; "100 % with a reason" must be checked by machine. Serves F6-1 (C-601: the
registry), F6-2 (C-602: the dialog), F6-4 (C-604: one JSON document per command carries the same records).

## 2. Methods found

| Method | Where it comes from | What it does | What it costs | Source |
|---|---|---|---|---|
| 1 Declared variables | chip physical design, open source (OpenLane 2) | every configuration variable is ONE declared object: name, type, description, default, units, deprecated names, "comes from the PDK"; an unknown key is an error (or a warning, by a switch); the reference documentation is generated from the declarations; a run writes `resolved.json` - every value as it was used | a dataclass and a loader: hours. No derivation: a value is a default or the user's | openlane2 `config/variable.py`, docs |
| 2 Report of parameters | FPGA tool, commercial (Vivado) | `report_param` lists every parameter with value, description and whether it is the default; `-non_default` shows what the user changed; `reset_property` goes back | built in; shows WHAT differs, not WHY a value is what it is | UG835 |
| 3 Resolution report | PCB tool, open source (KiCad 7-9, Inspect > Clearance / Constraints Resolution) | for two chosen items it prints the trail: the items and their net classes, "Checking netclass 'Default' clearance: 0.2000 mm. Constraint applied. Board minimum clearance: 0.1524 mm. Resolved min clearance: 0.2 mm" - every rule that was looked at, in order, and which one won | read only, per pair of items; the pattern of a TRAIL: candidates, the winner, the floor | KiCad docs, `board_inspection_tool.cpp` (GPL: form only) |
| 4 Rule priority and inheritance marks | PCB tools, commercial (Altium, Allegro Constraint Manager) | Altium: rules are tried from the highest priority down, "Applicable Unary/Binary Rules" ticks the one in force; Allegro: a constraint is inherited down a hierarchy, an inherited cell is plain, an overridden one bold blue | the owner must still WRITE the rules; only the origin of a value is shown | Altium docs; Cadence docs |
| 5 Requested, floor, delivered | PCB router, open source (KiCadRoutingTools 0.24) | each size has a default with a named origin ("the board's Default net class, else 0.3"); a FAB TIER (standard, advanced, auto) is the floor; `--escalation fab/board/off` says how far a value may step down when a route does not fit; every narrowing is reported as requested against delivered with net and place (`JSON_SUMMARY`), `--strict-sizes` makes any narrowing a failed run; `--fab-overrides` for an own floor | part of the router we vendor (MIT): its 112 flags are the yardstick of F6 | `docs/configuration.md`; `krt_capabilities.py` run on our copy |
| 6 Physics in, geometry out | PCB tool, commercial (Quilter) | the user gives stack-up, fab limits and targets (impedance, current); the tool computes trace widths, gaps and current widths (IPC-2221, 20 K rise) itself; after the run each "physics rule check" shows the measured value against the allowed range: green pass, orange fail, red "could not run" | closed; the pattern: the owner states physics, never geometry, and every check shows measured against allowed | docs.quilter.ai |
| 7 Fab rules with a source for every number | open-source KiCad rule sets (kicad-druid, Adom wiki, KiCad-DesignRules) | rules are GENERATED from one data record per fab; every capability value carries the URL it was read from and the date | data upkeep; a rule alone gives no reason for a value above the fab's floor | repositories (search summary) |
| 8 The calculation sheet | structural engineering; Python `handcalcs`; Saturn PCB Toolkit, KiCad's calculator, DigiKey's | a value is shown as symbol = formula = formula with the numbers put in = result with its unit, with the clause of the standard beside it; calculators add the range in which the fit is valid | a renderer of three lines per value; checkable by a person with a pocket calculator | handcalcs docs; KiCad `TRACK_WIDTH_CALCULATIONS`; Saturn help |
| 9 Value with its origin on screen | software (browser DevTools "Computed", VS Code settings, chrome://policy, `git config --show-origin`) | the EFFECTIVE value is shown first; beside it where it comes from; an overridden value stays visible, struck through; a changed setting is marked and has "reset" | a table with three columns and one button | Chrome DevTools docs; VS Code docs |
| 10 Settings layers with provenance | software libraries (Dynaconf `inspect_settings`, jsonargparse, vivarium ConfigTree, pydantic-settings) | values come from layers (default, file, environment, command line); the library can say which layer wrote each key; strict modes refuse undeclared keys | a dependency; they track WHERE a value was written, not HOW it was calculated | library docs (search summary) |
| 11 v1's own record | pcbx v1.0.0 `pcbx.rules` | `rules.json` holds for every net `width_inputs`: each input and the formula result, so that `bench/reference_calc.py` recomputes the number; the report prints them | exists - for widths, vias and clearances of nets only; grids, margins, costs are constants in the code or in `preferences.yaml` | `pcbx/rules/__init__.py` |

## 3. The ONE chosen, and why

**A registry of declared parameters whose every value carries its trail** - method 1's declaration and strictness, method
3's trail (candidates, winner, floor), method 5's "requested, floor, delivered" for a value that had to step, method 8's
three lines for a formula, shown as method 9 shows it (effective value, origin, the owner's change marked, reset).

    params.declare("route.track_width", unit="mm", scope=("net", "layer"), group="Tracks",
                   what="least width of a track of this net on this layer")            # once, where the module is defined
    record = params.resolve("route.track_width", net="+5V", layer="In2.Cu")        # the engine READS through this
    record.value -> 0.74      record.origin -> "calculated"                        # calculated | standard | fab | stackup |
    record.reason -> "IPC-2152: 2.4 A, 20 K rise, 35 um inner copper, plane 0.2 mm away"   # project | owner | assumed
    record.trail  -> [{"what": "IPC-2152 width", "value": 0.74, "formula": "A = (117.555 dT^-0.913 + 1.15) I^(0.84 dT^-0.108 + 1.159)",
                       "inputs": {...each with its own origin...}, "source": "knowledge/preferences.yaml models.ipc2152"},
                      {"what": "the project's own minimum", "value": 0.20, "source": "x.kicad_dru rule 'power'"},
                      {"what": "the fab's floor", "value": 0.127, "source": "preferences.yaml manufacturing.profiles.jlcpcb"}]
    record.rule   -> "the largest of the three"         record.owner -> None (or the owner's value: then origin "owner")

Why this one, against the others: (a) it is the only one that answers WHY a value is what it is - methods 2, 4, 9 and
10 say where a value was written, not how it was calculated; (b) "100 % with a reason" becomes a test: `resolve` of a
key that was never declared raises (method 1), a record without `reason` and `origin` fails `pcbx params --check`, and
a new module that holds a number outside `declare` fails a source test; (c) it costs days, not weeks: v1 already
computes the trail for widths, vias and clearances (method 11) - the registry wraps it and adds the constants that
hide in code; (d) the same records are the dialog's rows and the JSON document's `parameters`, so nothing is told
twice. The owner's change is a layer above the calculation, never instead of it: the calculated value stays visible,
one click resets, and a value below a HARD floor (the project's own rule, the fab, IPC) is refused with the reason -
no rule is weakened to make a value fit.
**Fallback** if the trail per net and layer is too heavy for the dialog on a large board: the dialog shows one row
per net CLASS (the worst case of its nets) and opens the per-net trail on demand from the same records.

## 4. What does not fit a PCB

- Chip flows declare ONE value per variable for a whole technology. A board has one per net, class, layer, pad or
  part: the registry is keyed by (key, scope), and a row of the dialog is a class with "from ... to ..." where nets differ.
- Values hang together: a via's annular ring on its drill, a clearance on the net's voltage (IPC-2221B), a width on
  current, copper thickness and the nearest plane (IPC-2152), a pair's gap on the stack-up. An input is itself a
  record with an origin - the trail is a small tree, not a line.
- Through-hole vias and wide power tracks make "step down when it does not fit" (method 5) dangerous: a width that
  carries a current is a FLOOR and never steps; only values above their floor may step, and every step is reported.
- The project's own rules are law (HR-TOOL-02): pcbx may be stricter than the designer's rule, never looser - the
  trail always holds the project's value as a candidate.
- An ASSUMED input (a current nobody gave, a temperature rise) must look different from a calculated one: origin
  "assumed", listed first in the dialog, because it is the one thing the owner may want to give.

## 5. Sources

- OpenLane 2: `openlane/config/variable.py`, configuration reference (openlane2.readthedocs.io) - search summaries of the
  fields of `Variable`, `on_unknown_key`, `resolved.json`, the generated variable documentation.
- AMD Vivado UG835 `report_param` - search summary.
- KiCad 8 documentation (Inspect menu) and `pcbnew/tools/board_inspection_tool.cpp`; forum posts quoting the report's
  text (forum.kicad.info t/48948, t/47870) - search summaries; the example text above is from a forum post.
- Altium "Defining, Scoping & Managing PCB Design Rules"; Cadence Allegro Constraint Manager - search summaries.
- KiCadRoutingTools 0.24.2 (github.com/drandyhaas/KiCadRoutingTools): `docs/configuration.md` - search summary of the
  defaults, fab tiers, escalation, `--strict-sizes`; OUR VENDORED COPY `pcbx/ext/kicadroutingtools`: LICENSE and
  `krt_capabilities.py` read, and run - `route.py` 112 flags, `route_diff.py` 97, `route_planes.py` 48,
  `repair_planes.py` 46, `bga_fanout.py` 35, `qfn_fanout.py` 28, `check_drc.py` 24 (list kept in
  `work/BUILDER-C/research/raw/krt_capabilities.json`).
- Quilter documentation (docs.quilter.ai: how it works, fabricator constraints, review and edit constraints) - search summary.
- github.com/Cimos/kicad-druid, wiki.adom.inc PCB design rules, github.com/jrhuerta/KiCad-DesignRules - search summary only.
- handcalcs (handcalcs.structuralpython.com), KiCad `TRACK_WIDTH_CALCULATIONS` (doxygen), Saturn PCB Toolkit help,
  DigiKey trace width calculator - search summaries.
- Chrome DevTools CSS reference ("Computed" pane), VS Code settings documentation - search summaries.
- pcbx v1.0.0: `pcbx/rules/__init__.py` (read: `width_inputs`, what a net gets), `knowledge/preferences.yaml`.
- Raw answers with their links: `work/BUILDER-C/research/raw/c003_q01 ... c003_q13`.

## 6. Licences

No code is borrowed. Ideas only, written anew: OpenLane 2 (Apache-2.0), KiCad (GPL-3.0 - the form of its report, no
line of it), handcalcs (Apache-2.0), DevTools and VS Code (documentation). KiCadRoutingTools is MIT (LICENSE in our
vendored copy, read): its option names may be quoted in the dialog's table. Fab capability numbers come from pcbx's
own `preferences.yaml` profiles; if a number is ever taken from kicad-druid (MIT by the search - to be read before
use) its URL and date go into the record's `source`. Quilter and Vivado: documentation read as a pattern, nothing taken.

## 7. THE CHOICE, in five lines

1. `pcbx/params`: `declare` + `resolve` -> a record {key, scope, value, unit, origin, reason, trail, rule, owner};
   a read of an undeclared key raises; v1's rules (`pcbx.rules`, IPC math untouched) are wrapped, not replaced. Day 2 (C-601).
2. `pcbx params <project> [--check]` prints ONE JSON document with every record; `--check` fails where a record has
   no reason or an origin outside the seven. BUILDER-A and -B register their values by the same two calls (INTERFACES C).
3. The dialog (C-602, day 3) is a table of these records: value, origin badge, one-line reason; a row opens its trail
   as formula = numbers = result; the owner's change is marked, the calculated value stays beside it, one click resets.
4. A value that had to step is shown as requested -> delivered with the reason; a floor never steps; a value below
   a hard floor is refused. Assumed inputs stand first.
5. Measured by: 100 % of the records a run reads have reason and origin (machine check on the quick set); the
   table of KiCadRoutingTools' options against pcbx's rows has no empty cell without a reason; a source test finds
   no number outside `declare` in v2's new modules.
