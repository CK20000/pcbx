<!-- A copy kept by the coordinator for the owner and the report. Written by BUILDER-C, 2026-12-02 21:32;
     the original: tmp/builder-c/findings/power_pours_on_place_rows.md (sha256 fb0bf11f4426); copied 21:33. D-256. -->

# Finding: on the two power boards a place row cannot close its bridge connections - nobody makes the pours, and no pour of a run could pass the judge

BUILDER-C, 2026-12-02 (coordinator's order of 21:08, D-256). Read from K-501's kept rows, the judge inputs, the boards
and the code of the frozen tree; the designers' pours were measured by two jobs of 21:24 (END lines). No code is
proposed here: what the router and the judge would have to do is the owner's to decide.

## 1. What is open on the two rows, by cause (not by class)

Source: `results/runs/k501_all/<row>/out/open_nets.csv` and `.../out/rules.json`.

| row | open | on a net that only a pour can carry | sense lines held back | other nets, laid and taken off with ONE refusal of the judge | other |
|---|---|---|---|---|---|
| foc_g431.place (S 66.6, the designer 72.6) | 79 of 241 | 42: +BATT 18, GND 7, V 6, U 5, W 5, Tu 1 | 7 | 21: 3V3 5, 12V 3, 5V 3, gate drive 9, 1.65V 1 | 9 |
| esc_rev1.place (S 26.6, the designer 82.4) | 180 of 244 | 46: +BATT 19, GND 7, Tv 7, U 6, W 5, Tu 1, Tw 1 | 7 | 64 (63 with one text: "GND fill at pad Q4.3 on B.Cu") | 63 (55: the run ended before the net was tried) |

The class `power_no_corridor` (63 and 109 rows) names none of this: `pcbx/route/recovery.py` 48-52 and 198-201 give a
"taken off again" row the class of the FIRST rule of `GATE_CLASS` found in the judge's text (HR-PWR-01 ->
power_no_corridor), whatever the net; line 53 gives it to "wider than a track can be". It says which rule refused
the board, not that a lane between parts was missing. My reading of 19:30 ("mostly the placement's") was wrong.

## 2. What the 42 + 46 connections need

* The nets and their currents (`results/judge/<board>/currents.json`): foc_g431 - +BATT, U, V, W, Tu, Tw and GND at
  35 A ("FET Q1 QM6006D: 35 A continuous drain current"); esc_rev1 - +BATT, U, W, Tu, Tv, Tw and GND at 24.7 A (the user's file).
  "A pad without an entry counts with the net's current" (the file's own words): the pads of the FETs and of the bus
  capacitors have no entry.
* The widths the engine works with (`out/rules.json`, `nets[...].width_mm`): foc_g431 62.51 mm on F.Cu, 85.95 on
  B.Cu, 83.42 / 154.74 inside; esc_rev1 34.47 mm on F.Cu and B.Cu, 38.72 / 45.73 inside. The router lays no track
  above 3 mm (`pcbx/route/core.py` 54, 745-747: "needs 62.51 mm of copper: wider than a track can be ... a pour of
  that width, or more layers in parallel") - 19 rows on foc_g431 and 6 on esc_rev1 carry that text.
* The width the JUDGE reads for the same current is larger: 154.74 mm on foc_g431 and 83.73 mm on esc_rev1 on every
  layer (`results/baseline/<row>/check.json`, E10) - `results/judge/<board>/planes.json` counts no layer of either
  board as a ground plane, so no layer gets the width of a layer beside a plane.
* The zones: the place input of foc_g431 holds ONE zone (GND, board-wide, four layers;
  `bench/boards/foc_g431/place/foc_g431.kicad_pcb`); the designer's board holds 28
  (`boards/foc_g431/foc_g431.kicad_pcb`): +BATT 3, V 4, U 2, W 2, Tu 1, Tw 1, 1.65V 1, GND 14. esc_rev1: 3 zones in
  the input (all GND), 51 on the designer's board (+BATT 8, Tv 5, U 5, W 3, Tu 2, Tw 2, GND 23, three others). The
  pours of the bridge were stripped with the placement - they are drawn round the designer's positions.
* Nothing in the engine makes such a pour: a supply region is made only on a power layer of the plan
  (`pcbx/route/critical.py` 171; both plans say `power_layer: null`), and it is a trunk of 1.6 to 4 mm
  (`pcbx/route/power.py` 46-47).

## 3. Why no pour of a run can pass HR-PWR-01 as the gate reads it

`pcbx/checker/gate.py` 2109-2120: point (b) of HR-PWR-01 measures "the necks of zone fills: of zones the run laid";
a neck below its width in a zone of this run is a finding ("zone of this run"), in a zone of the input it is
inherited. The measurement is `pcbx/checker/checks_current.py` 1009-1105 (`measured_necks`; the rule in the module
text, 48-54): where a fill is the only way between two sides of the net, each side needs - for the smaller of the
pad-current sums on its two sides (`NECK_CURRENT = "sides"`, line 86) - (a) that much copper reaching it across
rings of 0.03 to 0.6 mm round its pads, and (b) a way of that width through the fill. Between a FET pad and the rest
of the bridge both sums are the net's current: 154.74 mm (foc_g431) or 83.73 mm (esc_rev1) of copper reaching ONE
pad, and a way that wide between two pads. The board of foc_g431 is 84 x 37 mm.
(In my line of 21:06 I wrote "NECK_CURRENT net" and "62.5 mm": the setting is "sides" - the same current at a FET pad
- and 62.5 mm is the engine's number for F.Cu; the judge's own is 154.74 mm.)

## 4. The designers' own pours, measured the same way

`measured_necks` on the designers' boards as they are saved, with the judge inputs of the boards
(`tmp/builder-c/findings/designer_necks.py`; results `designer_necks_foc_g431.json`, `designer_necks_esc_rev1.json`;
jobs B-508_finding_designer_necks_foc_g431_20261202-212425 and ..._esc_rev1_20261202-212443):

| board | net | zones | necks measured | below the width their current needs | the WIDEST neck | needs |
|---|---|---|---|---|---|---|
| foc_g431 | +BATT | 3 | 28 | 28 | 60.35 mm (the fill at pad Q3.2 and 74 more, F.Cu) | 154.74 mm |
| foc_g431 | U | 2 | 8 | 8 | 31.41 mm | 154.74 mm |
| foc_g431 | V | 4 | 8 | 8 | 13.56 mm | 154.74 mm |
| foc_g431 | W | 2 | 10 | 10 | 45.85 mm | 154.74 mm |
| esc_rev1 | +BATT | 8 | 16 | 16 | 76.26 mm | 83.73 mm |
| esc_rev1 | Tv | 5 | 8 | 8 | 7.91 mm | 83.73 mm |
| esc_rev1 | U | 5 | 8 | 8 | 19.89 mm | 83.73 mm |
| esc_rev1 | W | 3 | 10 | 10 | 11.21 mm | 83.73 mm |

96 of 96: not one neck of a bridge pour of the two designers would pass if a run had laid it. Their boards pass the
gate only because these are zones of the input (inherited); in the score they fail E10 as well (foc_g431 +BATT:
ratio 0.006, a 1.0 mm track read with 35 A; `results/baseline/foc_g431.place/check.json`). (Tu and Tw have zones on
both boards and no measured neck: their fill is nowhere the only way between two sides.)

## 5. What follows

* No placement closes the 42 + 46: they need copper that the judge refuses at any distance between the parts.
  "Lanes kept for the wide copper" (D-250) and the measurement named there would have changed nothing; both are
  withdrawn (D-256).
* A place row of these two boards can reach at most 199 of 241 and 198 of 244 routed connections while that holds
  (192 and 191 while the sense lines are held back as well) - and on esc_rev1.route / foc_g431.route the designers' pours carry the same nets only as inherited zones.
* Open, for the owner: (1) who draws the pours of a bridge on a board that comes without them (the last stage, from
  the pads of the net as they stand; or the placer, with the block); (2) how a pour laid by a run is read at 35 A so
  that a pour can meet it - the present reading cannot be met by the designers' own copper on either board; (3)
  whether the current of the judge inputs (the FET's rating, 35 A continuous) is the current the copper has to carry.
* Not part of this finding: the 21 + 64 other nets taken off with one refusal each (L-722's and L-701's ground,
  both in tonight's all-on run), and the 7 + 7 sense lines the router holds back until it can build the pair
  (`pcbx/route/power.py` 2005-2028).
