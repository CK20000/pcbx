# ACCEPTANCE - how pcbx is judged

Written by the COORDINATOR on 2026-12-01, before any placer or router code existed. **Frozen:** this file, the
scoring script `bench/score.py`, the reference calculations `bench/reference_calc.py`, the judge's copy of the
foundation `bench/frozen/`, the benchmark inputs `bench/boards/` with `bench/manifest.json`, and `HOLDOUT.md`.
Their SHA-256 hashes are in `bench/FROZEN.json`; `python bench/score.py verify` and `tests/test_frozen.py` check
them. Nobody changes them - not the BUILDER, not the CHECKER, not the coordinator. An ambiguity is settled in
`ACCEPTANCE_NOTES.md` (coordinator, logged in `DECISIONS.md`): a note may say how a sentence here is read; it may
not change a limit, a weight or a formula.

Sources of the limits: `docs/TASK_BRIEF.md` (sections "Benchmark and acceptance", "Rigour rules") and the owner's
notes as cited in `knowledge/`.

## 1. Words

- **Row**: one board at one stage of the benchmark, for example `esc_rev1.route`.
- **Stage `route`**: the human placement with all tracks and vias removed; pcbx routes it.
- **Stage `place`**: the movable parts are off the board as well; pcbx places and routes it ("place + route").
- **Human reference**: the designer's original board (`boards/<board>/`), judged by the same procedure.
- **Judge inputs**: the net classification and the currents the checker uses for a board (section 5).

## 2. The benchmark set

39 rows: 21 `route` and 18 `place`, from 21 boards (`boards/registry.json`): the three boards the task names
(H743_FC, ESC rev1, automation), eleven test boards of kicad_plugin, four extra boards found on the PC, three
public boards. Two more boards are the holdout (`HOLDOUT.md`) and are in no row. Built by `tools/make_benchmark.py`:

- `route` input: every track, via and teardrop removed, zone fills dropped; zones and rule areas stay.
- `place` input: additionally every movable part is on the front side at 0 degrees in rows to the right of the
  board and unlocked; fixed parts keep their place and are **locked in the file**; zones (copper or solder-mask
  openings) that cover less than 60 % of the board outline are removed (board-wide planes and all rule areas stay).
- Fixed parts: locked in the original, or no pad with a net, or reference prefix J, P, CN, CON, USB, SW, BT, H,
  MH, TP, FID, ANT, RV. A board with fewer than 3 movable parts has no `place` row.
- Every stage folder holds the project file, the rules file, the schematic and the local libraries. They are the
  rules of the judge.
- Tier: 1 = up to 45 parts, 2 = up to 125, 3 = more. Time limits: tier 1 600 s (`route`) / 1200 s (`place`),
  tier 2 1800 / 3600 s, tier 3 3600 / 7200 s, wall clock, for the pcbx run alone (the judge's time is not counted).

Measured by KiCad 9.0.6 on each input: *Connections* = unconnected items with the zones unfilled (what the netlist
needs); *Open after fill* = unconnected items once KiCad has filled the zones (what the planes already join);
*Inherent errors* = DRC errors of the input with the zones unfilled (no routing can remove them).

| Row | Tier | Layers | Parts | Nets | Connections | Open after fill | Movable | Limit s | Human routing | Inherent errors of the input (scored types) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| `public_devobordo.route` | 1 | 2 | 40 | 57 | 136 | 95 | - | 600 | yes | - |
| `public_devobordo.place` | 1 | 2 | 40 | 57 | 136 | 120 | 33 | 1200 | yes | - |
| `h743_fc.route` | 3 | 8 | 216 | 179 | 496 | 298 | - | 3600 | yes | - |
| `esc_rev1.route` | 2 | 6 | 120 | 84 | 244 | 160 | - | 1800 | yes | - |
| `automation.route` | 3 | 2 | 143 | 188 | 345 | 248 | - | 3600 | yes | hole_clearance 4 |
| `automation.place` | 3 | 2 | 143 | 188 | 345 | 334 | 128 | 7200 | yes | hole_clearance 4 |
| `complex_hierarchy.route` | 2 | 2 | 68 | 52 | 112 | 87 | - | 1800 | yes | - |
| `complex_hierarchy.place` | 2 | 2 | 68 | 52 | 112 | 107 | 59 | 3600 | yes | - |
| `ecc83_tube_amp.route` | 1 | 2 | 15 | 13 | 20 | 14 | - | 600 | yes | - |
| `ecc83_tube_amp.place` | 1 | 2 | 15 | 13 | 20 | 18 | 7 | 1200 | yes | - |
| `multichannel_mixer.route` | 2 | 2 | 114 | 80 | 200 | 173 | - | 1800 | yes | - |
| `multichannel_mixer.place` | 2 | 2 | 114 | 80 | 200 | 190 | 92 | 3600 | yes | - |
| `pic_programmer.route` | 2 | 2 | 63 | 111 | 125 | 86 | - | 1800 | yes | - |
| `pic_programmer.place` | 2 | 2 | 63 | 111 | 125 | 119 | 52 | 3600 | yes | - |
| `royalblue54l_feather.route` | 2 | 8 | 71 | 95 | 224 | 146 | - | 1800 | yes | clearance 10, courtyards_overlap 11, copper_edge_clearance 28 |
| `royalblue54l_feather.place` | 2 | 8 | 71 | 95 | 224 | 204 | 45 | 3600 | yes | clearance 10, courtyards_overlap 11, copper_edge_clearance 28 |
| `stickhub.route` | 2 | 2 | 94 | 47 | 226 | 128 | - | 1800 | yes | - |
| `synth_g4_6layer.route` | 1 | 6 | 17 | 11 | 33 | 32 | - | 600 | yes | - |
| `synth_g4_6layer.place` | 1 | 6 | 17 | 11 | 33 | 32 | 15 | 1200 | yes | - |
| `synth_led_2layer.route` | 1 | 2 | 7 | 4 | 9 | 9 | - | 600 | yes | - |
| `synth_led_2layer.place` | 1 | 2 | 7 | 4 | 9 | 9 | 5 | 1200 | yes | - |
| `synth_led_6layer.route` | 1 | 6 | 7 | 4 | 9 | 9 | - | 600 | yes | - |
| `synth_led_6layer.place` | 1 | 6 | 7 | 4 | 9 | 9 | 5 | 1200 | yes | - |
| `synth_unknown_parts.route` | 1 | 2 | 4 | 5 | 8 | 8 | - | 600 | yes | - |
| `video_4layer.route` | 3 | 4 | 189 | 588 | 499 | 499 | - | 3600 | yes | - |
| `video_4layer.place` | 3 | 4 | 189 | 588 | 499 | 499 | 177 | 7200 | yes | - |
| `foc_g431.route` | 2 | 4 | 112 | 80 | 241 | 160 | - | 1800 | yes | - |
| `pw_foc_drive.route` | 2 | 2 | 50 | 30 | 96 | 65 | - | 1800 | yes | - |
| `pw_foc_drive.place` | 2 | 2 | 50 | 30 | 96 | 95 | 42 | 3600 | yes | - |
| `pw_test1.route` | 1 | 2 | 6 | 82 | 10 | 10 | - | 600 | no | courtyards_overlap 4 |
| `pw_test2.route` | 1 | 2 | 13 | 78 | 8 | 8 | - | 600 | no | - |
| `public_motormonster.route` | 2 | 4 | 83 | 109 | 245 | 129 | - | 1800 | yes | - |
| `public_motormonster.place` | 2 | 4 | 83 | 109 | 247 | 243 | 79 | 3600 | yes | - |
| `public_rp2040_minimal.route` | 1 | 2 | 34 | 52 | 148 | 89 | - | 600 | yes | zones_intersect 1, copper_edge_clearance 2 |
| `public_rp2040_minimal.place` | 1 | 2 | 34 | 52 | 148 | 106 | 26 | 1200 | yes | copper_edge_clearance 2 |
| `h743_fc.place` | 3 | 8 | 216 | 179 | 496 | 472 | 155 | 7200 | yes | - |
| `esc_rev1.place` | 2 | 6 | 120 | 84 | 244 | 240 | 100 | 3600 | yes | - |
| `stickhub.place` | 2 | 2 | 94 | 47 | 226 | 206 | 80 | 3600 | yes | - |
| `foc_g431.place` | 2 | 4 | 112 | 80 | 241 | 239 | 98 | 3600 | yes | - |

"Full benchmark" = all 39 rows. "Quick benchmark" = the tier 1 rows; it is for the BUILDER's own tests and
decides nothing.

## 3. The judging procedure for one row (`bench/score.py row`)

1. The board to judge is copied into a scratch folder beside the project files of the row's **frozen** stage
   folder (never the project files that came with the result).
2. KiCad fills every zone (KiCad's own Python, `ZONE_FILLER`) and runs its design rules check with schematic
   parity on the filled file: `kicad-cli pcb drc --format json --severity-all --all-track-errors
   --schematic-parity`.
3. Integrity. The result is **invalid (score 0)** when: the netlist changed (footprints, pad numbers or pad nets
   differ from the input); a part that is locked in the input moved (more than 0.001 mm, any rotation, the other
   side); in a `route` row another part moved more than 1.0 mm (`knowledge/recovery.yaml`: passives may be
   nudged up to 1 mm); a track end or a via lies outside the board outline.
4. Numbers are taken from the filled file and KiCad's report (section 4), the engineering checks from the
   checker's `check.json` (section 5).
5. `score.json` is written. The human reference of the row is read from `results/baseline/<row>/score.json`.

KiCad's DRC is part of every score. A result that KiCad cannot load has no score.

## 4. Numbers per row

| Number | Definition |
|---|---|
| **Unconnected** | number of `unconnected_items` in KiCad's report after the fill |
| **Routed %** | 100 x (1 - Unconnected / Connections of the row's input), clipped to 0..100 |
| **Placed %** (`place` rows) | share of the movable parts whose connected pads all lie inside the board outline |
| **DRC errors** | violations with severity *error*, not excluded, of the **scored types**, per type above the row's inherent count: sum over types of max(0, count - inherent) |
| **Vias** | via count of the filled file |
| **Track length** | sum of the track segment and arc lengths, mm |
| **Critical-net checks** | items passed / items total of the checks marked critical in section 6 |
| **Engineering score** | section 7 |
| **Run time** | wall-clock seconds of the pcbx run, measured by the benchmark runner |
| **Hard-rule breaks** | hard rules the checker's gate reports as broken by the run (`check.json` -> `hard_rules`) |

Scored DRC types (what copper and placement decide): clearance, shorting_items, tracks_crossing, track_width,
track_angle, track_segment_length, annular_width, drill_out_of_range, microvia_drill_out_of_range,
hole_clearance, hole_to_hole, holes_co_located, copper_edge_clearance, items_not_allowed, zones_intersect,
isolated_copper, starved_thermal, via_dangling, track_dangling, connection_width, copper_sliver,
length_out_of_range, skew_out_of_range, too_many_vias, diff_pair_gap_out_of_range,
diff_pair_uncoupled_length_too_long, solder_mask_bridge, creepage, courtyards_overlap, pth_inside_courtyard,
npth_inside_courtyard. Every other type (library and footprint comparisons, silkscreen, text sizes, parity lists)
is reported as "not scored": no layout work changes it. Severities are those of the board's own project file.

## 5. Judge inputs and the checker's output

- The engineering checks need to know what a net is (fast, sensitive, supply ...) and what it carries. These
  **judge inputs** are, per board, `results/judge/<board>/classes.json` and `results/judge/<board>/currents.json`.
  They are made once from the classifier and the rules engine of phase 1, verified by the CHECKER, approved by the
  coordinator (logged in `DECISIONS.md` with their hashes) and then used unchanged for the human reference and
  for every pcbx result of that board. If they must change, the human reference of that board is judged again
  with the new inputs before any comparison, and the change is logged.
- The item list of a check depends only on the benchmark input and the judge inputs - never on what a result
  happens to have routed. **An item that cannot be measured because its net is not completely routed fails.**
- `check.json` (written by `pcbx check`, format in `swarm/INTERFACES.md`): for every check its id, `applicable`,
  and the items, each with `item`, `value`, `limit`, `unit`, `pass`. A check with no item is "not applicable".
- A limit that is "the human reference" is the value the same check measures on the human original of the board
  (`results/baseline/`), with 2 % tolerance. A board without human routing has no such limit: the item is left
  out for everybody.

## 6. The engineering checks

Limits come from `knowledge/hard_rules.yaml` and `knowledge/preferences.yaml` as they stand in the frozen copy
`bench/frozen/knowledge_snapshot/` (later changes of the knowledge base do not change the judge).
"Fast nets" are the nets of the classes clock_crystal, high_speed and diff_pair; "sensitive" and "noisy" as marked
in the class table. "Ground copper" is the filled copper of a zone of a ground net (plane or pour) as KiCad
filled it. A **ground plane layer** is a copper layer whose ground copper covers at least 80 % of the board
outline and which carries at most 5 % of the board's signal track length. Supply regions are not a reference
(the owner's fast-net table counts ground only: `sources/FC/H743_FC/analysis/REV_B_LOG.md:175`; In4 of the H743,
under the In3 supply regions, is "a layer without a reference": `LAYOUT_NOTES.md:359`).

| Id | Check | Weight | Critical | One item per | Value | Passes when |
|---|---|---:|---|---|---|---|
| E1 | Ground under fast nets | 10 | yes | fast net | length (mm) of its tracks without ground copper under the full track width on at least one of the two neighbouring copper layers (on a 2-layer board: the other side), sampled every 0.05 mm | value <= 0.4 mm x via ends + max(1.0 mm, 10 % of the routed length). Not applicable when the board has no ground zone at all. |
| E2 | Fast nets on layers without a reference | 8 | yes | fast net | length (mm) of its tracks on copper layers that have no ground plane layer as a direct neighbour in the stack | value = 0. Not applicable when the board has no ground plane layer. |
| E3 | Parallel runs on adjacent signal layers | 6 | yes | pair of nets with such a run | longest run (mm) of two tracks of different nets on two neighbouring layers with no plane between them, at least one an inner layer, parallel within 8 degrees, centre lines at most 0.6 mm apart | value <= 3.0 mm. Applicable to boards with at least one inner signal layer; the item list is every signal net (one item per net: its longest such run). |
| E4 | Decoupling distance | 10 | no | capacitor - supply pin pair (each supply pin of each IC with its nearest capacitor of 1 uF or less on the same supply net and ground; each bulk capacitor above 1 uF with its regulator pin or inductor) | pad-to-pad gap (mm), copper to copper, projected (both sides allowed when the capacitor lies under the pin) | <= 1.0 mm for the small capacitor, <= 3.0 mm for the bulk capacitor |
| E5 | Crystal | 6 | yes | crystal or oscillator net (legs), and crystal part | (a) routed leg length (mm); (b) length of foreign-net track and number of foreign vias inside the courtyard grown by 0.2 mm, on the part's layer and every layer down to the first ground plane; (c) load capacitor to crystal pad gap (mm) | (a) <= 5.0 mm, or the human reference when that is longer; (b) 0; (c) <= 1.0 mm |
| E6 | Sensitive parts away from noisy copper | 6 | no | sensitive part - noisy item pair within 12 mm (noisy: switch-node pads, inductors of converters, half-bridge phase nodes, USB and video copper) | smallest copper-to-copper distance (mm), projected | >= 3.0 mm |
| E7 | Converter switch node and hot loop | 6 | no | switching converter | (a) switch pin to inductor pad, Manhattan distance of the pad centres (mm); (b) area (mm2) of the polygon through the centres of input-capacitor supply pad, VIN pin, PGND pin, input-capacitor ground pad | (a) <= 3.0 mm; (b) <= the human reference |
| E8 | Commutation loop | 8 | yes | half bridge (two FETs sharing a switch node, with the nearest capacitor between its supply and its return) | (a) area (mm2) of the polygon through the pad centres capacitor+ -> high-side drain -> high-side source -> low-side drain -> low-side source -> (shunt) -> capacitor-; (b) length (mm) of the shortest copper path round that loop | (a) <= the human reference; (b) <= 1.10 x the human reference |
| E9 | Kelvin sense | 6 | yes | shunt | (a) both sense tracks end inside the shunt's own pads (yes / no); (b) share of the shorter sense track that runs within 0.5 mm of the other one; (c) smallest distance (mm) from a sense track to copper of a high_current or switch_node net other than its own shunt | (a) yes; (b) >= 0.8; (c) >= 1.0 mm |
| E10 | Track width for the current | 10 | yes | net with a current in the judge inputs | smallest ratio over its track segments of width / required width, where the required width is `bench/reference_calc.py ipc2152_width_mm` (mode revised, dT 10 K, copper thickness of the segment's layer, board thickness, nearest plane in the stack). A net joined by a zone on the layer counts with the narrowest neck of the filled zone between its pads. | ratio >= 1.0 |
| E11 | Vias for the current | 5 | no | layer change of a net with a current (a group of vias of the net within 2 mm) | vias in the group / `via_count` of `bench/reference_calc.py` for the net's current (drill of the vias, 18 um plating, 10 K) | ratio >= 1.0 |
| E12 | Power rail in one piece | 6 | yes | supply-net zone on a layer the layer plan calls a power layer (an inner layer with supply zones of two or more nets), per net and layer | pieces of KiCad's fill | 1 piece, and every pad and via of the net inside the zone outline is in it |
| E13 | Ground pours on signal layers | 3 | no | ground zone on a layer that also carries signal tracks | (a) zone clearance (mm); (b) filled islands below 1.0 mm2; (c) largest distance (mm) from a point of the fill to a ground via or ground pad of the fill, sampled on a 1 mm grid | (a) >= 0.2; (b) 0; (c) <= 10 mm |
| E14 | Return via at a layer change | 3 | no | via of a fast net that changes the reference plane | distance (mm) to the nearest ground via | <= 1.0 mm |
| E15 | Manufacturing | 5 | no | board (four items) | (a) longest continuous run (mm) of track narrower than the net's class width; (b) smallest via diameter and drill; (c) vias whose hole overlaps an SMD pad; (d) track narrower than the minimum of the rules in force | (a) < 2.0 mm; (b) >= 0.40 / 0.20 mm, or the smallest via of the human reference when that is smaller; (c) <= the human reference; (d) 0 |
| E16 | Route quality | 4 | no | signal net | (a) vias on the net; (b) routed length / length of the rectilinear minimum spanning tree of its pads | (a) <= the via budget of its class (`preferences.yaml` net_classes), or the human reference when larger; (b) <= 3.0, or 25 mm over |
| E17 | Gate-drive parts at the FET | 3 | no | gate-source resistor, snubber part | pad-to-pad gap (mm) to the gate pad / to the FET | <= 3.0 mm / <= 5.0 mm |
| E18 | Signals across a ground split | 3 | no | track that crosses a gap between two ground islands of the reference layer | distance (mm) from the crossing to the nearest tie point of the two islands | <= 10 mm |
| E19 | Switching parts under the controller | 2 | no | converter IC, inductor or switch-node capacitor on the other side inside the MCU outline | count | 0 |
| E20 | Bus length targets | 2 | no | net of a bus group that starts at the main controller | Manhattan distance (mm) from the controller pin to the farthest pad of the net | USB <= 12, SPI <= 12, UART <= 15, motor outputs <= 15 mm when the board is smaller than 50 x 50 mm; otherwise <= 0.5 x (board width + height) |
| E21 | Escape (diagnostic, weight 0) | 0 | no | pad that needs a layer change or an escape | legal via site within 1.6 mm or free escape lane (yes / no) | yes |

Sources of the limits: E1/E2 `HR-SI-01/02`; E3 `HR-SI-03`; E4, E7a, E19, E20 `sources/FC/H743_FC/fc_check.py`
and the design report section 6.2; E5 `HR-SI-06`, `preferences.yaml` placement.distances_mm; E6 `HR-SI-05`; E8
`docs/TASK_BRIEF.md` (commutation loop) and `sources/simulation/PCB_REPORT.md:129`; E9 `HR-PWR-02`; E10/E11
`HR-PWR-01`; E12 `HR-SI-08`; E13 `HR-SI-04` (the 10 mm of (c) is ASSUMED); E14 `preferences.yaml`
routing.stitch_via_radius_mm; E15 `HR-MFG-01..03`; E16 `preferences.yaml` net classes and the 3x / 25 mm rule of
the KiCad layout practice (ASSUMED as a limit); E17 `HR-PWR-03`; E18 `HR-PWR-04`; E21 `HR-METHOD-06` and
`sources/FC/H743_FC/LAYOUT_NOTES.md:179` (no legal via site within 1.6 mm).

## 7. Scores

**Engineering score** of a board, 0..100: over the checks that have at least one item,

    100 x sum(weight x items passed / items total) / sum(weight)

**Score of a row**, 0..100:

    S = 100 x (0.50 R + 0.15 D + 0.20 E + 0.10 C + 0.05 V)

| Part | Meaning |
|---|---|
| R | Routed % / 100; in a `place` row multiplied by Placed % / 100 |
| D | 1 / (1 + DRC errors) |
| E | Engineering score / 100 (1.0 when the checker ran and no check applies; 0 without a `check.json`) |
| C | critical-net items passed / total (1.0 when the checker ran and no critical check applies; 0 without a `check.json`) |
| V | min(1, (human vias + 5) / (vias + 5)) x R; 1.0 x R on a board without human routing |

An invalid result (section 3) scores 0. A row that ran over its time limit is flagged and cannot count towards a
stage limit. A row without a result scores 0.

**Total score** of a benchmark run = the mean of S over all 39 rows. The **human total** is the mean over the rows
that have a human reference.

## 8. Stage limits

### Rules (`pcbx rules`)

1. Every net of every benchmark board has exactly one class of the eleven (`knowledge/preferences.yaml`
   net_classes) and a reason that names the evidence (part class, pin name or type, value, net name).
2. Widths and via counts are within 5 % of the hand calculation. The hand calculation is `bench/reference_calc.py`:

       A [mil2] = (117.555 dT^-0.913 + 1.15) x I^(0.84 dT^-0.108 + 1.159)          width = A / copper thickness
       revised:  dT_eff = dT / (m_cu x m_board x m_plane_area x m_plane_dist)       (factors in the script)

   Reference cases (the rules engine must give these widths within 5 % and these via counts exactly):

| Case | I (A) | dT (K) | Copper (um) | Board (mm) | Plane (area in2, distance mm) | Mode | Factors | dT_eff (K) | Area (mil2) | Width (mm) |
|---|---:|---:|---:|---:|---|---|---:|---:|---:|---:|
| W1 | 1.0 | 10 | 35.0 | 1.6 | none | universal | 0.9893 | 10.000 | 15.51 | **0.2860** |
| W2 | 3.0 | 10 | 35.0 | 1.6 | none | universal | 0.9514 | 10.000 | 113.82 | **2.0981** |
| W3 | 10.0 | 20 | 35.0 | 1.6 | none | universal | 0.9099 | 20.000 | 513.09 | **9.4579** |
| W4 | 0.5 | 10 | 35.0 | 1.6 | none | revised | 1.0132 | 9.870 | 4.46 | **0.0822** |
| W5 | 3.0 | 10 | 35.0 | 1.6 | 2.0, 0.2 | revised | 0.4089 | 24.454 | 51.49 | **0.9492** |
| W6 | 3.0 | 20 | 15.2 | 1.6 | 2.0, 0.3 | revised | 0.4206 | 47.557 | 30.25 | **1.2838** |
| W7 | 1.2 | 20 | 15.2 | 1.6 | 2.0, 0.1528 | revised | 0.4168 | 47.979 | 6.26 | **0.2657** |
| W8 | 20.0 | 30 | 70.0 | 1.6 | none | universal | 1.0087 | 30.000 | 1180.81 | **10.8830** |
| W9 | 35.0 | 30 | 70.0 | 1.6 | 6.0, 0.2 | revised | 0.4287 | 69.976 | 1456.67 | **13.4255** (extrapolated: above 30 A) |

| Case | Drill (mm) | Plating (um) | dT (K) | Current per via (A) | Net current (A) | Vias |
|---|---:|---:|---:|---:|---:|---:|
| V1 | 0.2 | 18.0 | 10 | **1.122** | 3.0 | **3** |
| V2 | 0.2 | 20.0 | 10 | **1.195** | 2.0 | **2** |
| V3 | 0.3 | 18.0 | 10 | **1.381** | 3.0 | **3** |
| V4 | 0.4 | 18.0 | 20 | **2.245** | 20.0 | **9** |

   One of them by hand, W3: K1 = 117.555 x 20^-0.913 + 1.15 = 8.778; K2 = 0.84 x 20^-0.108 + 1.159 = 1.7668;
   A = 8.778 x 10^1.7668 = 513.1 mil2 = 0.3310 mm2; width = 0.3310 / 0.035 = 9.458 mm.
   For every net with a current on every benchmark board the CHECKER recomputes the width with the script from
   the inputs printed in `rules_report.md`; each must agree within 5 %.
3. Impedance and spacing come from the stack-up and the standards (within 2 % and exactly):

| Case | Formula | w | s | h or b | t | er | Result (ohm) |
|---|---|---:|---:|---:|---:|---:|---:|
| Z1 | microstrip_zdiff | 0.3 | 0.18 | 0.2234 | 0.035 | 4.25 | **90.0** |
| Z2 | microstrip_z0 | 0.2 | - | 0.1164 | 0.035 | 4.16 | **46.91** |
| Z3 | stripline_z0 | 0.15 | - | 0.468 | 0.0152 | 4.4 | **53.88** |
| Z4 | microstrip_zdiff | 0.2 | 0.15 | 0.1164 | 0.035 | 4.16 | **80.74** |

| Case | Volts | Where | Spacing (mm) |
|---|---:|---|---:|
| S1 | 12.0 | outer_masked | **0.05** |
| S2 | 25.2 | outer_masked | **0.05** |
| S3 | 48.0 | outer_masked | **0.13** |
| S4 | 60.0 | inner | **0.1** |
| S5 | 230.0 | outer_bare | **1.25** |
| S6 | 400.0 | outer_masked | **0.8** |

   Solder on open mask (HR-PWR-05): 0.1 mm on 35 um copper adds 37.2 % to the sheet conductance, 0.3 mm 111.7 %.
4. The human original of every benchmark board, judged with the rules pcbx wrote (net classes and custom rules
   on a COPY), has no more DRC errors than with its own rules - or every additional violation is listed in
   `rules_report.md` as a finding with net, place, measured value and the rule that asks for more.

### Route (stage `route`, on the human placement)

On at least **4** rows of stage `route` that have human routing: Routed % = 100, DRC errors = 0, the result is
valid and inside its time limit, and every item of E1, E2 and E3 passes (a check without items counts as passed).

### Place + route (stage `place`)

On at least **3** rows of stage `place`: Routed % = 100, Placed % = 100, DRC errors = 0, valid, inside the time
limit, and Engineering score >= the Engineering score of the human reference of the same board. The engineering
score includes the commutation loop (E8), so the ESC counts among the three only with its loop no larger than the
human one; `esc_rev1.place` is reported with its E8 values beside the human ones whatever the result.

### Holdout

The two holdout boards are run once, at the end, by the CHECKER (`route` and `place` each), and reported as they
come out. No limit.

## 9. Keep or revert (self-improvement loop)

`python bench/score.py compare BEFORE AFTER` on two full-benchmark summaries: **KEEP** only when the total score
is higher AND no row has more DRC errors, a lower Routed %, more hard-rule breaks, or became invalid or missing.
Anything else is **REVERT**. The coordinator decides from the CHECKER's summaries only.

## 10. What a pass is not

"It ran without an error" is not a pass. A number without a file, a formula or a measurement behind it is marked
ASSUMED. A failure is reported as a failure, with its number. No rule and no test is weakened to make a result
pass, and the owner's original boards are never edited.
