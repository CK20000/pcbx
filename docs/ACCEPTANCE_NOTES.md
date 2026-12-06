# ACCEPTANCE_NOTES - how a sentence of ACCEPTANCE.md is read where its text leaves a choice

`ACCEPTANCE.md` is frozen (its hash is in `bench/FROZEN.json`). This file never changes a number, a limit, a
weight or an item list of it. It records - with the measurement that raised the question - how an ambiguous
sentence is read, so that the judge reads it the same way for the human reference and for every pcbx result.
Only the coordinator writes it. Every note is reported to the owner in `REPORT.md`.

## N-001 (2026-12-01) - "ground plane layer" (section 6)

**The sentence.** "A ground plane layer is a copper layer whose ground copper covers at least 80 % of the board
outline and which carries at most 5 % of the board's signal track length."

**The measurement that raised the question** (CHECKER, KiCad's saved fills of the human originals; filled ground
copper inside the outline / area of the outline):

| Board | Layer | of the whole outline | of the part where copper may be poured | signal tracks on it |
|---|---|---:|---:|---:|
| h743_fc | In1.Cu | 79.2 % | 87.2 % | - |
| h743_fc | In6.Cu | 82.4 % | 82.4 % | - |
| h743_fc | In4.Cu (pour, 925 mm2; the notes say 924.8) | 71.8 % | 79.0 % | 9.3 % |
| h743_fc | In5.Cu / In2.Cu (pours) | 61.7 % / 55.0 % | | |
| esc_rev1 | In1.Cu, In4.Cu | 68.8 % | 70.5 % | |
| royalblue54l_feather | In1 / In3 / In6 | 74.2 % | 78.1 % | |
| video_4layer | In1.Cu | 76.6 % | 76.6 % | |
| foc_g431 | In1.Cu | 50.6 % | | |
| public_motormonster | In2.Cu | 93.6 % | | |
| public_motormonster | F.Cu | 80.2 % | | 58.6 % |
| synth_g4_6layer | In1.Cu, B.Cu | 92.4 % | | |
| synth_led_6layer | | 88.7 % | | |

Four rule areas of the H743 (the grommets: no copper pour on F, In1 ... In4, B) take about 10 % of its outline.

**What the sentence leaves open.** (a) Which area "the board outline" is when the board itself forbids copper in
part of it. (b) On which board the definition is evaluated: on each judged result, or once per board.

**Reading.**

1. *Area.* The coverage is taken over the part of the board outline in which the board's own rule areas allow a
   copper fill on that layer. The numbers 80 % and 5 % stand.
2. *Once per board.* The set of ground plane layers is a **judge input of the board** (section 5): measured once on
   the human original - it has the tracks the second condition needs - or, for a board without human routing, on
   the benchmark input after KiCad's fill. It is stored with the measured values in
   `results/judge/<board>/planes.json`, approved by the coordinator like the other judge inputs, and used unchanged
   for the human reference and for every result of the board's rows (route and place), in E2, E3 (which layer
   pairs couple), E5 and E14. E1 does not use the set: as section 6 says, it looks for ground copper - plane or
   pour - on the two neighbouring layers.
   "Signal track" for the second condition: a track of a net that is not a ground net.
3. *Reported, not hidden.* For every judged board the checker writes the two measured values of each layer of the
   set into `check.json`; a result that takes a layer of the set below the definition is listed there as a finding.
   It is not scored through E2: the ground that is really missing under a fast net is what E1 measures.

**Why this reading and not the literal one.**

- The same paragraph of section 6 cites the owner's fast-net table and "In4 of the H743 ... is a layer without a
  reference": In1 and In6 are the references of that board (the layer plan of `LAYOUT_NOTES.md`). With the whole
  outline as the area, In1 (79.2 %) is no plane and SPI2_MISO measures 37.96 mm "without a reference" instead of
  the 6.43 mm of the owner's table (CASE-027) - on the human board and on every result alike. A reading under
  which the owner's own table cannot be reproduced is not what the sentence meant. Where no copper may be poured
  there is neither a track nor a reference to miss.
- Section 5: "The item list of a check depends only on the benchmark input and the judge inputs - never on what a
  result happens to have routed." Evaluated on each result, about 100 additional vias (In6 has 2.4 % margin) would
  turn a plane into "no plane" and every fast net beside it into a failure; and a result that destroyed every
  plane would make E2 "not applicable". A set fixed per board has neither effect.
- Not the stripped benchmark input where a human original exists: without tracks the second condition is empty,
  and the ground pours of signal layers (H743 In4, In5, In2) would count as planes.

**What it does not change.** No limit, no weight, no item list; E2 still requires 0 mm. On the human H743 the
check still fails for SPI2_MISO (6.43 mm on In4.Cu): a finding of the owner's own notes, and it stays one.

**Confirmed by measurement** (CHECKER-V, K-204, 2026-12-01 04:49): the human H743 after a fresh fill gives In1
87.2 % and In6 82.4 %: the set {In1.Cu, In6.Cu}. Its stripped benchmark input after KiCad's fill has In1 95.3 %,
In2 95.3 %, In4 94.1 %, In5 89.8 %, In6 89.8 % under ground and no track: five "planes" - which is why the set
is not measured there. With the set {In1, In6} the checker reproduces the owner's numbers: on In4.Cu 15.11 /
30.10 mm (Rev A) and 0.00 / 6.43 mm (Rev B) for SPI3_SCK / SPI2_MISO (CASE-027).

**Expected sets** (to be confirmed by `planes.json` of every board, task K-203): h743_fc {In1.Cu, In6.Cu};
public_motormonster {In2.Cu}; synth_g4_6layer and synth_led_6layer their plane layers; esc_rev1,
royalblue54l_feather, video_4layer, foc_g431: no ground plane layer, so E2 is not applicable there - for the
human original and for pcbx alike.

## N-002 (2026-12-01) - E1 "ground copper under the full track width"

**Reading.** At each sample point (every 0.05 mm) the disc with the track's width as its diameter must lie inside
the ground fill of a neighbouring layer.

**Why.** Measured on the H743 (CHECKER-V, K-204): a cut across the track instead of the disc gives 0.085 to
0.115 mm less per via end and misses the owner's fast-net table on 13 of 23 nets. The disc gives clearance-hole
radius + half a track width = 0.395 mm per via end - the owner's "about 0.4 mm per via end", the allowance section
6 itself uses - and reproduces the table on 23 of 23 nets within 0.3 mm (CASE-028).

## N-003 (2026-12-01) - E1 "via ends"

**Reading.** A via end is a track end on a via land whose other end lies outside that land.

**Why.** The H743 has stubs of 0.016 to 0.071 mm that lie completely inside a via land; counted as ends they
would double the allowance (USB_DM: 8 "ends" on 2 vias instead of 4). The reading gives the smaller allowance.

## N-004 (2026-12-01) - E3 "longest run" of two nets

**Reading.** The run of a pair of nets is the whole length over which the one runs beside the other on the
neighbouring layer (centre lines within 0.6 mm, the foot of the perpendicular on the other piece, within
8 degrees) - the sum of the stretches, not the longest unbroken stretch. Ground tracks are not "the other net";
supply tracks are. Coupled layer pairs: neighbours in the stack, neither a ground plane layer (N-001), at least
one an inner layer.

**Why.** The owner's 14.76 mm for SPI2_MISO beside UART6_TX in Rev A is such a sum of two stretches (9.35 +
5.43 mm); the longest unbroken stretch would say 9.35 mm. The checker measures 14.78 mm, and 3.74 mm for
SPI3_MISO beside FLASH_CS in Rev B (notes: 3.72) - CASE-029. It is the stricter of the two readings.

**Finding it brings on the human H743 (Rev B), reported as it is:** E1 passes on 22 of 23 fast nets (SPI3_MISO
5.50 mm against 3.13 mm allowed), E2 on 19 of 23, E3 on 97 of 115 signal nets: 18 nets have a run above 3 mm on
In4 / In5 (BOOT0 beside UART8_TX 7.2 mm, CAN_STB beside M6 5.85 mm ...). Among the fast nets only SPI3_MISO, as
the notes say; the slow ones are not in the notes.

## N-005 ... N-009 (2026-12-01) - the placement checks E4, E5, E6, E7, E19, E20

Measured by CHECKER-V on the human H743 (K-205). The owner's own `fc_check.py`, re-implemented on the board model,
gives his numbers there: capacitors 64 of 68, converters 2 of 2, keep-outs 20 of 20, total 99 of 126, C102 1.05 mm,
C106 3.04 mm (CASE-030). The generalised checks of section 6 on the same board: E4 44 of 48, E5 8 of 10, E6 36 of
53, E7 4 of 4, E19 15 of 15, E20 16 of 38.

| Note | Sentence of section 6 | Reading | Why |
|---|---|---|---|
| N-005a | E4 "pad-to-pad gap, copper to copper, projected" | the exact distance between the two copper shapes | fc_check approximates pads by circles (C106 to pin 100: 3.04 mm; exact copper gap 2.35 mm); the text says copper to copper |
| N-005b | E4 "each supply pin of each IC" | a pin of KiCad type power_in on a supply net, read from the judge input `results/judge/<board>/pins.json` (netlist export); a regulator output is no such item; a pin whose net has no capacitor of 1 uF or less anywhere is no item | the board file of the H743 carries a pin type on 223 of 716 pads only; a capacitor the schematic does not have cannot be placed |
| N-005c | E4 "each bulk capacitor above 1 uF with its regulator pin or inductor" | with the nearest power pin on its net: regulator pin, converter inductor pad, or the supply pin of an IC | the owner's own table pairs bulk capacitors with IC pins (C106 at U101, 0.12 mm under pin 6) |
| N-006 | E6 "noisy: switch-node pads, inductors ..., USB and video copper" | all copper of a switch node (pads, tracks, zones), not its pads alone | the owner's notes measure it so (finding BK-3: crystal Y101 on the BUCK1 switch-node copper, 0.0 mm); the stricter reading |
| N-007 | E7 (b) "input-capacitor" when a converter has several | the input capacitor nearest to the VIN pin | the smallest polygon would prefer a far capacitor that happens to lie in line with the pins |
| N-008 | E19 "switch-node capacitor" | capacitors on a switch net AND output capacitors (above 1 uF between the converter's output net and ground) | fc_check lists the output capacitors; with both the check has exactly the owner's nine items on the H743 |
| N-009a | E5 (a) "routed leg length" | the shortest copper path from the crystal pad to the IC pin; limit max(5.0 mm, human) | |
| N-009b | E20 on a board smaller than 50 x 50 mm | only the four bus kinds the sentence names have a target (USB and SPI 12 mm, UART and motor outputs 15 mm); I2C, CAN, SDIO are no items there | the sentence gives no number for them |
| N-009c | an item whose limit is "the human reference" | left out for everybody when the human original has no value for it | section 5 says so for boards without human routing |

**Findings they bring on the human H743, reported as they are:** E4 fails four items - U101.27 to C102 1.045 mm and
U502.21 to C503 1.049 mm (limit 1.0 mm), C306 to L301.2 3.125 mm (limit 3.0 mm), and U101.6 (VBAT) whose nearest
capacitor of 1 uF or less is C101 at 1.79 mm. E6: 17 of 53 sensitive - noisy pairs are closer than 3.0 mm copper to
copper (centre to centre the keep-out group of fc_check holds its 8 mm: smallest 8.7 mm). E5 8 of 10, E20 16 of 38.

## N-010 (2026-12-01) - E10 "nearest plane in the stack"

**The sentence.** "... the required width is `bench/reference_calc.py ipc2152_width_mm` (mode revised, dT 10 K, copper
thickness of the segment's layer, board thickness, nearest plane in the stack)."

**What it leaves open.** Which layers are planes, how the distance and the area of the plane are measured, and what
holds for a segment that lies on a plane layer itself. With and without a plane the required width differs by a
factor of about 2.2 (BUILDER-A), so the engine's rules and the judge must use one definition.

**Reading.**

1. *Plane* = a ground plane layer of the board as N-001 defines it (`planes.json`). A board without one has no
   plane: the plane factors are 1.0. Supply regions and ground pours of signal layers are not planes.
2. *Distance* = the distance in the stack-up between the copper of the segment's layer and the nearest such layer
   (the thicknesses of everything between them, `Board.stackup.distance`).
3. *Area* = the filled ground copper of that plane layer, as measured for `planes.json`.
4. A segment on a plane layer takes the nearest OTHER plane layer; if there is none, no plane.
5. dT is 10 K, as the sentence says, for every net.

**Why.** Section 6 defines one kind of plane, and it is the only one the judge can measure the same way on every
board. Fewer planes mean wider required tracks: the reading does not make E10 easier. The engine derives its widths
with the ground plane layers of its own layer plan, which must come out as the same layers (the layers next to the
outer layers that carry a complete ground zone; on the H743: In1 and In6).

## N-011 (2026-12-01) - E10 and E11: which current a piece of copper has to carry

**The sentences.** E10: "smallest ratio over its track segments of width / required width, where the required width
is `bench/reference_calc.py ipc2152_width_mm` (...)" for a "net with a current in the judge inputs". E11: "vias in the
group / `via_count` ... for the net's current". Hard rule HR-PWR-01, title: "Conductors carry their current".

**The measurement that raised the question** (BUILDER-A, `pcbx.rules.derive` on the human H743; 3 A, 10 K, plane In1
at 0.116 mm): GND, /VBAT_PAD and /5V_BEC need 0.94 mm on the outer layers and 2.24 to 2.75 mm on the inner ones
(15 um copper). The human board joins its capacitors to the ground plane with 36 pieces of 0.2 mm track (pad to
via); a 0402 pad is 0.5 mm wide. With the net's current demanded of every segment, no small pad of a net with a
current can be joined by a track at all: about 200 ground pads of the H743 would stay open or the hard-rule gate
would refuse every board, and the human original fails on the same pieces.

**What the sentences leave open.** E10 names the function but not the current it is called with for a given
segment. A stub from one capacitor pad to its via does not carry the 3 A of the net.

**Reading.** The current of a piece of copper is the current that can flow through it:

1. The judge inputs give the net's current and, per pad, the current that pad can source or sink
   (`currents.json` -> `pads`). Pad currents by rule, fixed here so that nobody chooses them freely:
   - a decoupling or load capacitor (1 uF or less), a test point, a pull-up / pull-down / divider resistor: 0 A
     (its stub is as wide as the project's own minimum for the net, never narrower);
   - a supply pin of an IC whose supply current the part knowledge gives: that current (the whole part's, not
     divided by its pins);
   - every other pad - connector, regulator, inductor, FET, fuse, shunt, diode, bulk / converter input / converter
     output / DC-link capacitor, any part without a known current: the net's current.
   A pad without an entry counts with the net's current: with no detail the reading is the literal one.
2. A track segment or a via group whose removal splits the net's copper in two is a bridge. Its current is the
   smaller of the two sums of pad currents on its sides, and never more than the net's current. A stub that serves one
   capacitor pad: 0 A. A branch to an IC and its capacitors: the IC's current. Anything between the source and the
   loads: the net's current.
3. Copper that is not a bridge (a mesh, a filled zone: "the narrowest neck of the filled zone between its pads")
   counts with the net's current.
4. E11 uses the same current for a via group as E10 for a segment.
5. The same rule holds for the hard rule HR-PWR-01 in the gate (new copper) and for the engine's own widths.

**Why.** The title of the owner's rule says it: conductors carry *their* current; its sources are about the main
paths (the battery input through one via, single vias carrying the full load, pours where no 0.8 mm corridor exists).
Kirchhoff bounds the current through a cut by the pad currents on either side of it. The owner's own layout rule
"0.10 mm tracks only for escapes < 2 mm" (HR-MFG-02) knows short narrow pieces at pads. The literal reading measures
nothing: every layout, human or pcbx, fails it on every decoupling capacitor.

**This note makes E10 and E11 less strict than their most literal reading for one kind of copper: bridges to pads
that cannot carry the net's current.** Everything between the pads that source and sink the current is judged
exactly as before. It is reported to the owner in `REPORT.md` for that reason.

**What stays a finding on the human H743:** /5V_BEC and /VBAT_PAD run at 0.8 mm (the owner's own rule "high current
copper") where 3 A at 10 K needs 0.94 mm on an outer layer: ratio 0.85. /EXT_5V 0.4 mm and 5V_AUX 0.3 mm are judged
with their own currents.

## N-012 ... N-015 (2026-12-01) - the power checks E8, E9, E17, E18

Measured by CHECKER-V on the ESC (rev1 and revB), pw_foc_drive and MotorMonster (K-206).

| Note | Sentence of section 6 | Reading | Why |
|---|---|---|---|
| N-012a | E8 "with the nearest capacitor between its supply and its return" | the capacitor with the smallest sum of the centre distances capacitor+ to high-side drain and low-side source (through the shunt, where the half bridge has one) to capacitor-; decided from the placement alone | the capacitor that closes the loop is the one nearest to both ends of it |
| N-012b | E8 "pad centres" of a FET terminal with several pads | the centre of area of all its pads on that net | a drain of five pads has no single centre |
| N-012c | E8 (b) "shortest copper path round that loop" | the sum of the copper legs supply / switch node / return (and behind the shunt), pad copper to pad copper through ALL copper of the net - tracks, zone fills, via barrels; the way through the parts is not counted; a leg without copper has no value and fails | a loop closes through pours on the ESC; the path is found on a 0.1 mm grid (at most 2.7 % long) |
| N-013 | E9 "sense tracks" | the tracks from the shunt's pad to the part that picks the voltage up (a series part in front of the amplifier, or the amplifier pin) and on to the amplifier. (a) is yes only when tracks alone join the tap to the shunt pad - a tap that reaches the pad through poured copper is no; (b) the gap is copper to copper, and only for a shunt measured on both pads; (c) counts copper of other high_current / switch_node nets on the layers of the sense track, pads included | HR-PWR-02: the sense track ends inside the shunt pad, not on the power copper beside it |
| N-014 | E17 "pad-to-pad gap to the gate pad / to the FET" | gate-source resistor: to the nearest gate pad of the FETs it pulls down, directly or behind the gate resistor; snubber: to the nearest pad of its FET | |
| N-015 | E18 "a gap between two ground islands" and "distance to the nearest tie point" | a gap is a split made on purpose (HR-PWR-04): between the fills of two ground nets, or a moat (a rule area that forbids the pour) with ground on both sides - also when both sides are one piece joined elsewhere (the star of the ESC); gaps that routing tore into a pour are not splits. The distance is half the shortest way through the ground copper from where the track leaves the ground to where it is over ground again. The item list follows the routing, as the sentence itself defines it | the return current has to go round through the tie: half of that way is the distance from the crossing to the tie |

**Findings they bring on the human originals, reported as they are:**

- esc_rev1 / esc_revB, E8 (b), the copper path round the commutation loop: rev1 U 18.0, V 10.5, W 41.3 mm - W the
  largest, as the notes say; revB W 25.2 mm, U and V unchanged. The notes' statement that W is "like the others" in
  revB is one about inductance (6.70 / 6.09 / 6.95 nH): the planes lie over each other there, which a length of copper
  cannot see - by length W stays 1.4 times U (CASE-032: three of four statements reproduced, this one not).
- E9: both shunts of the ESC are tapped inside their pads (CASE-033). (b) the sense pair runs together on 0.0 of its
  length on esc_rev1 R22 / R23 and on pw_foc_drive R19: the amplifier's two inputs are on opposite sides of its
  package and the tracks never come nearer than 4.6 mm - with the parts where they are no router can pass this item,
  human or pcbx. MotorMonster: both shunt taps reach the pads only through poured copper ((a) = no).
- E17: esc_rev1 0 of 6 - the gate-source pull-downs R26 ... R31 sit 10 to 15.5 mm from the gate pads, at the driver.
- E18: esc_rev1 no crossing; esc_revB the gate tracks of Q9 / Q10 / Q12 cross the In1 moat 43 mm from the tie.

## N-016 (2026-12-01) - N-011 made exact: pad currents and the neck at a pad

BUILDER-A implemented N-011 in the rules engine (B-105) and named three points where its words were not exact, and
one consequence: an IC without a typical current in the part knowledge counted with the net's current, so the
stub to a SOT-23 pin on a 3 A rail would have to be 0.94 mm wide - wider than the pad. The rules, as CHECKER-V
checks them when it freezes `currents.json`:

1. **Capacitor**: 0 A, unless it is above 1 uF, a converter input or output capacitor, or a DC-link capacitor of a
   half bridge (the roles of the frozen `classes.json`) - those carry ripple or load: the net's current.
2. **Resistor**: the smaller of the net's current and V / R (V = the higher voltage of its two nets, where unknown
   the highest supply voltage of the board). A shunt: the net's current. **Test point**: 0 A.
3. **A part that passes no load current** (not a regulator, converter, switch, driver output stage, FET, inductor,
   fuse, connector): its typical supply current from the part knowledge on every pad it has on a net with a current
   (supply, ground, strapped pins); where the part knowledge has a value only for its class, that value, marked
   ASSUMED in `currents.yaml`; a part of unknown kind: the net's current.
4. **Every other pad**: the net's current.
5. **Neck at a pad.** A bridge that serves one pad may be as narrow as that pad (its smaller dimension, never below
   the project's minimum track width) over at most 2.0 mm from the pad; beyond that it has the width for its
   current. (A 0.94 mm track cannot enter a 0.25 mm pin; the owner's rule HR-MFG-02 knows necks and bounds their
   length at 2 mm.)

The same holds for the gate (HR-PWR-01 on new copper) and for the engine's own widths. Nothing here changes what
is asked of the copper between the pads that source and sink the current.

## N-018 (2026-12-01) - KiCad's DRC report is capped, and what that does to "Routed %"

**The sentences.** Section 3: "*Connections* = unconnected items with the zones unfilled". Section 4: "*Unconnected* =
number of `unconnected_items` in KiCad's report after the fill; *Routed %* = 100 x (1 - Unconnected / Connections of
the row's input)".

**The measurement** (BUILDER-B, 2026-12-01, KiCad 9.0.6): KiCad's DRC report lists at most 499 unconnected items and
at most 499 clearance violations, and at most 199 violations of every other type (`--all-track-errors` does not lift
it). The filled input of video_4layer lists exactly 499 unconnected items; KiCad's own connectivity counts 1345, and
so does pcbx's connectivity module. The frozen `bench/manifest.json` therefore has Connections = 499 for
video_4layer.route and video_4layer.place. No other row is at a cap (the next largest: h743_fc 496, automation 345).

**What is NOT done.** The manifest and the scoring script are frozen and stay as they are. The sentences are
literal - "the number of unconnected_items in KiCad's report" - and the score follows them.

**What follows, and how it is reported.**

- On the two video_4layer rows the scale of Routed % is compressed: a result with 499 or more open connections
  reads 0 %, one with 300 reads 39.9 % where 77.7 % would be true. It never reads too high, and 100 % is exact
  (nothing open is nothing listed). The row can only cost pcbx points, not give it any.
- Every table of a benchmark run shows, for a row whose list is at the cap, the true number of open connections
  from KiCad's connectivity beside the scored one, marked as not scored. Error counts of exactly 199 (or 499
  clearance) are marked "at least".
- The judge's own bookkeeping must not be fooled by the cap: where the list of a board is at the cap, the open
  connections per net for the hard-rule gate (no new open net, HR-OUT-02) come from the copper itself, not from the
  cut-off list.

## N-019 (2026-12-01) - E10, E11, E12 on real copper: fills, stitching vias, signal pins

Measured by CHECKER-V when it built the checks (K-207): the copper of a net as a graph of pads, vias, pieces of zone
fill and track pieces, joined the way KiCad 9 joins them; every net of eight human boards comes out as one
component where KiCad lists nothing open (one miss in about 750 nets).

| Note | What the sentences leave open | Reading | The measurement behind it |
|---|---|---|---|
| N-019a | E10: a track that lies in the zone fill of its own net | when 90 % or more of its length lies in that fill it is part of the fill and is not judged as a track | on the human H743 all 37 ground track pieces lie in the F.Cu ground pour and each closes a loop with it: as a "mesh" each would be judged at 3 A and ground would fail at 0.2 mm on every board with a pour |
| N-019b | E10: "the narrowest neck of the filled zone between its pads" | a fill is judged where it is the ONLY way between two sides of the net (taken out, the net falls apart), each side with the bridge current of N-011: (a) the copper that reaches the side (what crosses rings of 0.03 to 0.6 mm round its pads and vias - the spokes of a thermal relief add up), (b) the widest way through the fill to the other sides. Fill that only doubles a joint the net has anyway is not measured | with every neck at the net's current, every stitching via in a narrow web of a pour fails ground |
| N-019c | E11: which vias form "a group" | a group that carries 0 A (the via of a capacitor's stub) is no item; a via group that is the only way is judged with its bridge current; **vias that are one of several ways between the same two pieces of copper count together**: all vias of the net that join those two pieces are one group, also when they lie more than 2 mm apart | with each stitching via judged alone at the net's current, every single ground via between two planes "needs" three: 42 of 88 groups of the human H743 fail for that reason alone. Parallel vias share the current; what the owner's notes warn of (DC-1, DC-2) is the single via that is the only way - those still fail (CASE-037) |
| N-019d | E12: "pieces of KiCad's fill" when a net has several zones on a layer | per zone: the value is the number of pieces of the worst zone of the net on that layer (two separate link zones are two zones, not a split rail) | /VBAT_PAD on In4 of the H743 has two link zones |
| N-019e | pad currents (N-016): a signal pin on a rail | a pin of KiCad type input or output (a feedback, enable, sense or strapped pin) of ANY part counts with 0 A; the supply and load pins of a part that passes load current keep the net's current | U301.6 of the H743 is a feedback pin on the 5 V rail: at the net's 3 A it would need a 0.94 mm track |

**N-019c makes E11 less strict than its most literal form for one kind of via: parallel ones.** A via group that
is the only way for its current is judged exactly as written.

*How "the same two pieces" is decided* (CHECKER-V, confirmed 2026-12-01 08:06): a piece of copper is what hangs
together without any via (a through-hole pad joins its layers). The piece is taken out; all vias that join it to
ONE part of what is left are one group, at any distance; its current is the smaller pad-current sum of that part
and the rest, at most the net's current. Vias at the two ends of a track are in series and are never added up; a
via that only doubles a through-hole pad, or joins two planes that hold no pad current, is no item. With it the
human H743 has 49 of 65 groups passing (before: 46 of 88); the 16 that fail are all single or too small groups
that are the only way (5V_BEC 8, VBAT_PAD 3, GND 2, 5V_AUX 2, 10V_VTX 1).

**What stays a finding on the human originals** (with the engine's current estimate; the frozen judge inputs follow
with K-203): H743 E10 - /VBAT_PAD: a 0.38 mm link zone on In4 where 3 A need 2.33 mm (ratio 0.16); /5V_BEC and
/VBAT_PAD tracks 0.8 mm (0.86); Rev A's single vias on /VBAT_PAD, /10V_RAW and /10V_VTX fail E11 (1 of 3, 1 of 2, 1 of
2), Rev B has 5 and 2 there. The six In3 supply regions of the H743 are one piece each (E12 8 of 8). ESC: E10 1 of
12 - see N-017 when it is ruled.

## N-017 (2026-12-01) - E10 on the ESC: copper on several layers in parallel - NO new reading

**The question** (BUILDER-A): 24.7 A at the judge's 10 K ask for 83.7 mm of 35 um copper on every layer of the ESC;
the board is 30.9 mm wide. Should zones of one net that join the same pads on several layers count together?

**The measurement** (CHECKER-V, esc_rev1; esc_revB is the same to the third digit): the widest way through the fill
between two groups of pads, per layer, and the sum of the ratios over the layers.

| Net | Width per layer | Ratio per layer | Sum over the layers |
|---|---|---|---|
| +BATT (37 pairs of pad groups) | 3.0 to 7.5 mm | 0.036 to 0.090 | 0.036 to 0.179 (drains Q1/Q3 to drains Q5/Q7: F.Cu 7.5 + B.Cu 7.5 mm) |
| phase U / V / W | 1.6 to 5.0 mm | 0.02 to 0.06 | 0.020 to 0.060 |
| GND (90 pairs) | best pair 3.1 to 11.1 mm on six layers | 0.037 to 0.133 | best 0.555, median 0.014 |

**Decision.** The sum is not introduced. It changes no verdict on the board that raised the question - what decides
there is the 83.7 mm, not the reading -, it needs an ASSUMED rule for which via belongs to which group of pads, and
it costs 110 to 170 s per net. E10 stays as built (N-019b).

**What it means, said plainly.** On the two ESC boards E10 fails on every power net for every layout, the owner's
included: the sentence fixes 10 K, and at 10 K the IPC-2152 chart asks for more copper than the board is wide. Even
at the 100 K where the chart ends, the 1.6 to 5 mm of phase copper between FET and shunt would be 2 to 7 times too
narrow: the chart describes long conductors, not the short necks between the tabs of a power stage, which the
owner's own report judges by resistance and loss (3.84 mOhm battery to motor, 6.57 W at the current limit). The
item is scored as it is written; the same failure on both sides takes nothing from the comparison with the human
layout. For the engine the hard rule HR-PWR-01 holds as written: new copper of these nets narrower than the
required width is not laid; the link stays open and is logged with what would close it.

## N-020 (2026-12-01) - E13, E14, E15, E16

Measured by CHECKER-V on the H743 (K-208). With it all twenty checks E1 ... E20 exist.

| Note | Sentence of section 6 | Reading | Why |
|---|---|---|---|
| N-020a | E13 (b) "filled islands" and (c) | an island is a piece of fill that no ground via and no ground pad touches (KiCad's meaning), counted below 1.0 mm2; a piece without any via or pad counts as 99 mm in (c) | |
| N-020b | E14 "a via ... that changes the reference plane" | the reference of a layer is the plane layer of `planes.json` directly beside it; a via changes it when the layers on which copper of its net arrives at the via have no plane in common (a layer without any plane beside it included); distance centre to centre to a via of a ground net; not applicable without a plane layer | |
| N-020c | E15 (a) "narrower than the net's class width" | the width the rules in force lay for the net: the `opt` of a custom rule, else the track width of its net class | on the H743 the net class says 0.2 mm and the custom rules lay 0.15 mm (HR-TOOL-02, CASE-031): with the net class every signal track of the board would be "narrow" |
| N-020d | E15 (c) "vias whose hole overlaps an SMD pad" | a via counts when its HOLE touches the pad | the owner's "49 vias inside SMD pads" lies between the counts of the hole wholly inside (37), the centre inside (53) and the hole touching (77) |
| N-020e | E16 | two items per signal net: its vias (only for classes with a budget) and its detour; the detour passes at 3.0 or when at most 25 mm over | the sentence as written |

**Findings on the human H743, reported as they are:**

- **E15 (a): the USB pair is laid at 0.15 mm where the project's own rule "USB pair" asks for 0.30 mm** (/USB_DP
  47.9 mm, /USB_DM 45.1 mm of track, most of it on In2.Cu; checked by the coordinator with the board model). The
  longest run narrower than its width in force is 39.8 mm; /UART2_TX has 3.66 mm at 0.12 to 0.13 mm in one run. The
  owner's list "0.10 - 0.12 mm track: 2.8 mm in 6 pieces, each below 2 mm" is reproduced exactly (2.77 mm in 6).
- E13: Rev B 15 of 15 (five ground pours on signal layers, clearance 0.20, no island); Rev A 6 of 9 with clearance
  0.12 on three pours - exactly REV_B_LOG 2a.
- E14: 225 signal vias, 164 change the reference, 88 have no ground via within 1 mm (FINDINGS SI-5: 212 / 153 / 89).
  The two nets that were moved have 9 vias, 3 of them with a ground via within 1.0 mm and one at 1.014 mm; the log
  says "4 of the 10" (CASE-040: reproduced in kind, not in that count).
- E15 (c): 77 vias whose hole touches an SMD pad (Rev A 68; FINDINGS MF-2: 72; LAYOUT_NOTES: 49). E16: 169 of 207.


## N-021 (2026-12-01) - E12 / HR-SI-08: a board-wide supply plane is not a supply region

Raised by BUILDER-B (B-302, 08:17): its adoption gate applies HR-SI-08 as written - "a new via or track may not
touch a supply region of another net", region areas equal to 0.01 mm2 - on every layer the derived layer plan
calls `power_regions`. On boards whose inner layer holds ONE board-wide supply zone, every through via of
another net is then a break, and no layer change is possible at all. Measured by the coordinator on the human
originals of the benchmark (supply zones on inner layers; outline of the zone over the board outline; vias of
OTHER nets inside the zone outline):

| Board | Layer | Net | Supply nets on the layer | Outline cover | Pieces of the fill | Vias of other nets inside |
|---|---|---|---|---|---|---|
| h743_fc | In3 | six regions | 6 | 0.035 ... 0.232 (0.47 together) | 1 each | 0 ... 45 (existing vias, each in its own hole of the fill) |
| public_motormonster | In1 | +12V / Vdrive / +3V3 | 3 | 0.353 / 0.399 / 0.066 | 1 each | 90 / 18 / 18 |
| royalblue54l_feather | In2 | VDD / +BATT | 2 | 0.897 / 0.080 | 1 / 1 | 172 / 9 |
| royalblue54l_feather | In4 | VDD | 1 | 0.897 | 2 | 172 |
| video_4layer | In2 | +5V | 1 | 0.939 | 4 | 745 |
| synth_g4_6layer | In2 | +3V3 | 1 | 0.924 | 1 | 24 |
| synth_led_6layer | In2 | +9V | 1 | 0.887 | 1 | 7 |
| esc_rev1, foc_g431 | In1 ... In4 | +BATT | 1 | 0.040 / 0.055 | 5 / 1 | 0 |

| Note | Sentence | Reading | Why |
|---|---|---|---|
| N-021a | E12 "a layer the layer plan calls a power layer (an inner layer with supply zones of two or more nets)" | the layers are found by the judge on the board itself with the words in the brackets (supply nets from the frozen `classes.json` of the judge inputs) - never from the engine's `layer_plan.json` | the engine's plan (ASSUMED thresholds in `pcbx/layerplan.py`) called a single supply plane `power_regions`; with that plan E12 would judge layers the frozen text does not name, and an engine could move the judge by renaming a layer. H743: In3 and In4 (8 items), as measured in N-019 |
| N-021b (its REGION clause is replaced by the owner's decision N-023b; the plane / region measure stands) | HR-SI-08 "a supply region of another net" (the engine's rule and the gate; E12 has no area clause) | a supply zone on an inner layer whose OUTLINE covers at least 80 % of the board outline is a **plane**; every other supply zone on an inner layer is a **region**. For a region the rule holds in full: no new via or track of another net touches its fill, its filled area stays equal to 0.01 mm2 unless its own net was routed in the step, one piece, the same pads and vias. Through a plane a new through via of another net may pass with its antipad, as through a ground plane; a TRACK of another net may not be laid in it; after KiCad's fill the plane has no more pieces than before and holds every pad and via of its net it held before; the area it lost is written into the report | the owner's rule was made for the In3 regions of the H743 (FAILURE_LOG.md:113, :115: strips of 0.45 and 0.75 mm between via holes), and the task's sentence is "each power rail on a power layer stays one connected piece" - both are kept for every zone. 80 % is the measure ACCEPTANCE section 6 uses for a board-wide ground zone. The designers' own boards have 745, 172, 24 and 7 vias through such planes; read the other way pcbx could not change layers on video_4layer, royalblue54l_feather, synth_g4_6layer and synth_led_6layer at all |

**Less strict than the most literal form on one layer of the benchmark:** royalblue54l_feather In2, where the
board-wide VDD zone shares the layer with a +BATT region (two supply nets = a power layer in the words of E12).
Read literally no new via of another net could touch VDD there. E12 itself (pieces, pads and vias) is judged on
that layer unchanged, for the human reference and for pcbx alike. On the single-plane layers (video_4layer In2,
synth_g4_6layer In2, synth_led_6layer In2, royalblue In4) the reading is STRICTER than the frozen text, which does
not name those layers at all: pcbx still keeps their piece count, pads and vias. public_motormonster In1 (three
regions, 82 % of the board together) and the H743 keep the rule in full: vias only outside the fill of the regions.


## N-022 (2026-12-01) - pad currents (N-016, N-019e) as CHECKER-V fixed them in the judge inputs (K-203)

When the judge inputs were made (`python -m pcbx.checker.judge make`, 2428 pads on nets with a current on 22 boards:
capacitor 0 A 481, capacitor with load 262, input pin 0 A 102, resistor V / R 195, shunt 16, test point 57, part
without load current 326, the net's current 989) five points of N-016 / N-019e needed a decision. Each pad carries
its rule text in `currents.json` (`pads_rule`).

| Note | Point | Reading | Why |
|---|---|---|---|
| N-022a | N-019e "a pin of KiCad type input or output ... counts with 0 A" | an INPUT pin counts with 0 A on any part; an OUTPUT pin only on a part that passes no load current | the SW pins of the H743 bucks (U301.3, U302.3) are typed output and carry the load - the second half of N-019e says so already |
| N-022b | a supply or load pin that an old symbol types "input" | it keeps its current: a pin the part knowledge names as supply / load (roles in, out, gnd, sw, vdd ...) or whose own name is a supply name (VCC, GND, +3.3V ...) is judged as that, whatever the symbol's type | 55 pads on 4 boards (video_4layer 45); read literally every supply pin of video_4layer's logic would carry 0 A. STRICTER than the literal N-019e |
| N-022c | N-016 (2) "V = the higher voltage of its two nets" | the higher KNOWN voltage above 0 V of the two nets, else the highest supply voltage of the board | a net without a known voltage must not make the resistor current zero |
| N-022d | N-016 (1) "unless it is above 1 uF": a capacitor whose value cannot be read | the net's current (it is not known to be at most 1 uF) | the line of N-016: what is not known counts with the net's current (rule 3 for a part of unknown kind, rule 4). One pad of the benchmark (pic_programmer C4, value '0'); CHECKER-V had proposed 0 A - corrected by the coordinator |
| N-022e | parts marked DNP | no pad current | a part that is not populated carries nothing |

The engine's own pad currents (`pcbx.rules.pad_amps`) differed from these on 113 of the 2428 pads when the inputs were
made (101 input pins judged at the net's current - stricter than the judge; 11 pads of one IC at 0.02 A instead of the
class value 0.1 A; the capacitor of N-022d). BUILDER-A brings the engine to the same rules; the judge inputs are the
reference.


## N-023 (2026-12-01) - THE OWNER'S DECISIONS on N-021 and on the region rule (HR-SI-08)

Not a reading of the coordinator: the owner decided both points in the coordinator chat on 2026-12-01 10:27
(verbatim in `docs/SWARM_BRIEF.md`). This note says how his words are measured. `ACCEPTANCE.md`, the scoring script
and the frozen knowledge snapshot are unchanged: E12 and E10 judge every layout as before; what changes is the
hard rule HR-SI-08 - what the gate refuses and what the engine may lay.

| Note | The owner's words | How it is measured | Remarks |
|---|---|---|---|
| N-023a | "N-021 accepted, with safeguards: a plane must stay one connected piece (no islands or cuts from vias), clearance holds, and the same rule judges the human boards." | PLANE = a supply zone on an inner layer whose outline covers at least 80 % of the board outline (N-021b, `board.supply_planes`). After KiCad's fill of the result: (1) no more pieces than the fill of the input had - one piece where it was one - and no new island (a piece that holds no pad and no via of its net); (2) every pad and via of its net that the input's fill held is still in it; (3) KiCad's DRC reports no additional error; (4) no track of another net in its fill. The filled area it lost is reported | this is N-021b's plane clause with the owner's safeguards spelled out |
| N-023b | "vias of other nets may pass through a power region if the region stays one connected piece, its narrowest part still carries its net's current (IPC-2152 width from rules.json) and clearance holds." | REGION = every other supply zone on an inner layer. After KiCad's fill of the result: (1), (2), (3), (4) as for a plane, and (5) **the narrowest part**: for every two sides of the net that the zone joins as their only way (the necks E10 judges on a fill, N-019b), the widest way through the fill is at least the IPC-2152 width for the current that crosses there - the net's current between its source and its loads, the pad currents of N-016 on a stub - or, where the input's zone was narrower there already, not narrower than before (to 0.01 mm). The area clause (equal to 0.01 mm2) and the no-touch clause of the earlier rule no longer refuse a result | **replaces the region clause of N-021b and D-127.** "Its net's current" is read with N-011 / N-016, as E10 reads it: a neck that only serves a decoupling capacitor's via does not have to carry 3 A |
| N-023c | blame (the gate judges a run, `judged_on: no_regress`) | a neck below its width breaks the rule when a via of another net that the run laid bounds it: the same neck measured with the run's vias of other nets taken out and the zone filled again is wider. A neck the designer's own outline makes too narrow is inherited - reported, not blocking | the H743's own regions have necks of 0.40 to 0.98 mm (LAYOUT_NOTES.md:158) where 3 A ask for 0.94 mm |
| N-023d | "Apply the same rule to every board and to the human reference." | the gate applies N-023 to every board; the human original of every row is judged the same way (as a run from the row's route input) and its verdict stands beside pcbx's in the tables. In the frozen SCORE both are judged by E12 and E10 as before | no reference is exempt, none is judged harder |
| N-023e | "Report the literal-rule result once for comparison." | `check.json` carries, without any effect on the verdict, what the earlier rule would have said: the vias and tracks of other nets on or beside the fill of the input's regions, and the regions whose filled area changed by more than 0.01 mm2. `REPORT.md` section 8 gives these numbers once, for the human originals and for pcbx | the human H743 judged as a run: 220 vias (26 / 31 / 75 / 24 / 22 / 42 in the six In3 regions) |

**N-023f - "no cuts from vias" (added 2026-12-01 11:20 on a measurement of CHECKER-B).** On synth_led_6layer a fence
of 34 through vias of one signal net across the board passed points (1) to (4): KiCad's fill DELETES the part of a
zone that is left without a pad or via of its net, so the `+9V` plane stayed "one piece", lost no pad, DRC added
nothing - and its filled area went from 1049.9 to 264.4 mm2 (the ground plane on In1 the same). The owner's words
are "no islands or cuts from vias"; so one more point is measured, for planes and regions alike:

| Note | Point | How it is measured |
|---|---|---|
| N-023f | (6) no cut: a via takes its antipad out of the zone and nothing more | the copper the zone lost between the fill of the input and the fill of the result, outside the antipads of the vias of other nets the run laid (via land + the zone's clearance, grown by the zone's minimum thickness - the thin webs KiCad prunes), is at most 0.1 mm2 (ASSUMED tolerance for rounding). A part that the fill deletes because vias fenced it off is a cut, whether or not it held a pad |
| N-023g | the ground planes of the judge inputs (`planes.json`, N-001) | a ground plane layer has to be a plane in the RESULT as well: where a run leaves it with ground copper over less than 80 % of the fillable outline (the definition of ACCEPTANCE section 6, re-measured on the result's fill), it is no reference any more - HR-SI-01 is judged without it and the gate names the loss; point (6) is measured on it and reported |

**N-023h ... N-023l - what N-023f / g left open, ruled when the gate was built (K-215, CHECKER-V's five readings,
2026-12-01 15:45).**

| Note | Left open | Reading | Why |
|---|---|---|---|
| N-023h | N-023f names the antipads of the run's vias; a `place` run also moves parts | the pads and holes of parts the run MOVED get the same allowance as its vias (pad or land + clearance, hole + hole clearance, each grown by the zone's minimum thickness) | without it no placement could set a through-hole part into a plane |
| N-023i | a TRACK of another net beside a supply zone | no allowance: what the clearance band of a new track takes from a zone counts as copper lost under point (6), tolerance 0.1 mm2. The sentence of N-023b "the area clause and the no-touch clause no longer refuse" is about VIAS - for them the owner changed the rule; for tracks nothing was relaxed: not in a fill (4), no copper taken from beside it (6). On a layer with supply zones the engine keeps new tracks at the ZONE's own clearance from the fill | the owner's words allow vias. The human H743 loses 0.00 mm2 to tracks, so the reference keeps this reading; the other one would need the blame of point (5) extended from vias to tracks - today a neck narrowed by a track alone would be "inherited" |
| N-023j | N-023g: what is re-measured on the result | only the 80 % - ground copper over the fillable outline on KiCad's fill of the result. The 5 % track share of the definition is how a plane layer is FOUND on the input (N-001); the tracks a run lays there show as ground lost. There is no blame clause: a plane layer of `planes.json` is a plane on the input (measured: all 12 inputs with plane layers keep them after KiCad's fill; lowest public_rp2040_minimal B.Cu 84.8 %, the human layout 84.1 %) | **consequence:** on the two-layer boards whose plane is B.Cu (public_rp2040_minimal, synth_led_2layer) a run has about 5 points of the outline for its tracks on B.Cu; beyond that every new fast-net track on F.Cu breaks HR-SI-01. The human layout stays above (84.1 %) |
| N-023k | point (3) "no added DRC error" at a zone | KiCad's errors of a type whose count rose (HR-OUT-03), on the run's copper on or beside the zone | the count per type is the rule; the place decides what the break names |
| N-023l | whom a break of HR-SI-01 by a lost plane names | the copper that took the ground - the vias / tracks at the part the fill deleted, else the run's tracks of other nets on that layer - not the fast net | it is what an engine has to take off |

**N-023m - point (6) and the islands of an unconnected zone (ruled 2026-12-01 16:00 on a measurement of BUILDER-A).**
On the route input of public_motormonster the fill of the region `+12V` on In1 has five pieces: the body and four
squares of 0.389 mm2 between the pads of U3 that hold no pad. On a stripped input an inner supply zone has no
connection at all, and KiCad keeps EVERY piece of an unconnected zone; at the zone's first connection it deletes
each piece without a pad or via of the net. The run laid +12V's own via - 1.56 mm2 "lost", no via of another net
within 0.8 mm, and the gate said "cut"; the stage took the net off again and it stayed open. This meets every
stripped row with an inner region or plane, and the human originals judged as runs. Reading: point (6) is measured
piece by piece of the input's fill -

- a piece that still has copper on the result's fill: what it lost outside the antipads counts, as before (the
  fence of CASE-062: the piece survives in part);
- a piece that is gone entirely and held no pad and no via of its net on the input's fill is an island deleted by
  KiCad's own rule - reported, not a cut - **unless it is the largest piece of that zone on the input's fill**: the
  body of a zone may not vanish (a run that ties the net to a scrap and lets KiCad delete the region is a cut);
- a piece that held a pad or a via and is gone is point (2), as before.

**N-023n and N-023o - the same family (ruled 2026-12-01 16:10 on CHECKER-B's `human-gate` and a measurement of
BUILDER-B).** Six human originals broke HR-SI-08 when they were judged as runs for the first time; three of the
causes are one fact: on a stripped input an inner supply zone is unconnected, and KiCad fills an unconnected zone
differently - it keeps every scrap (N-023m), or nothing at all, and the zones of other nets drawn over it are
empty too. The input's fill is then no fair "before".

| Note | Measured | Reading |
|---|---|---|
| N-023n | public_motormonster, In1: the zones of the phase nets 1A+, 1A-, 1B- have no fill on the input and 36.4 mm2 each on the designer's board, taken out of `+12V` by their priority; `+12V` lost 38.73 mm2 outside the antipads of its 239 vias in 39 parts, and 37 tracks of 1A+ lay "in its fill" | copper that a zone loses to the result's fill of ANOTHER ZONE OF THE INPUT (grown by the clearance between the two and by the minimum thickness) is not lost by a cut: the designer's priorities at work once that zone's net is connected. For point (4) the same: a track that lies in the result's fill of an input zone of its own net is not a track in the region's fill. A zone the run creates gets no such allowance |
| N-023o | foc_g431: `+BATT` on In1 and In2 has no fill at all on the input; "pieces 0 -> 1" was a break | 0 -> 1 is no break. A zone without fill on the input has no "before" there: its fill on the result must be one piece (0 -> 2 or more breaks, as for a new zone); points (2) and (6) are measured only where the run laid copper of other nets on or beside its outline, and then against KiCad's fill of the result without that copper (the second fill of N-023c, with the allowance of N-023n) - a fence across such a zone is still a cut. No extra fill otherwise |

**N-023n IS WITHDRAWN (16:55, D-159).** CHECKER-V measured on KiCad 9.0.6 what the note assumed: a zone is taken out
of a lower-priority zone by its OUTLINE, whether it has fill or not - a +5V region under a +3V3 pour has 202.19 mm2
before and after the pour's first via, and on public_motormonster the fill of `+12V` has 0.000 mm2 inside the
outlines of the phase zones on the input already. A via that fills another zone of the input takes nothing from
the region round it; the case does not arise. The note was ruled on a conclusion (the phase zones "take that
copper"), not on a measurement. Its row above is kept as the record; it is not in the gate.

**Corrected by measurement the same half hour (CHECKER-V, 16:31):** N-023n takes nothing off the human
MotorMonster. The 37 tracks "in `+12V`" are of 14 nets and none lies in a zone of its own net; of the 38.72 mm2
lost outside the antipads, 37.31 mm2 are the clearance bands of the designer's 73 tracks on In1, and the knock-outs
of the phase zones lie inside the antipads of the vias in them. The designer routed signals through the region:
that board breaks points (4) and (6) for real. N-023n stands as the reading for a RUN (a via that fills a zone
of the input).

**N-023p - seams and pockets (ruled 16:35 on CHECKER-V's measurement of BUILDER-A's video_4layer run: 2.77 mm2 lost
outside the antipads in 1548 parts).** 1538 of the parts are seams of the file - nowhere wider than 0.01 mm,
together 0.0001 mm2: KiCad writes a piece of fill with its holes as one ring, each hole hung on the outline by a
slit, and two fills have different slits. The rest are 10 pockets, islands KiCad deleted between the antipads of
1 to 4 vias: 1.30, 0.56, 0.48, 0.29 mm2 and six of at most 0.08 mm2 (0.13 mm2 together). Reading: (i) a part
nowhere wider than 0.01 mm is a seam and no copper; (ii) the lost copper is counted in connected parts and the
tolerance of 0.1 mm2 holds for EACH part - a pocket of at most 0.1 mm2 is reported, a part above it is a cut.
Per part because a sum grows with the number of vias and a fence does not (CASE-062: one part of 36 to more than
1000 mm2). The human H743 has no pocket at all (0.000 to 0.001 mm2 outside the antipads).

What stays a break on the human originals judged as runs, by the coordinator's reading of the six verdicts:
public_motormonster (73 tracks of other nets through the `+12V` region on In1),
royalblue54l_feather (66 tracks of other nets in the `VDD` plane on In2; `VDD` on In4 in 2 pieces), synth_g4_6layer
(KiCad's own `shorting_items` at the `+3V3` plane), h743_fc (the 8 necks below), and what of video_4layer's `+5V`
plane (pieces 3 -> 4, 429 tracks of `+3.3V`) is not the work of a `+3.3V` zone of the input. **Lesson, the
coordinator's own: N-023f went to the gate from one fixture (the fence); it should have been measured on the 21
human originals first - the first run of `human-gate` showed false alarms within minutes. And N-023n was
ruled on a worker's explanation of a number instead of on the number: CHECKER-V's fixture took an hour to
show that the explanation was wrong.**

**Measured with the final gate (K-217, CHECKER-V, 17:19; `gate.py` sha256 4a364ba3e834...): the six human originals
that break HR-SI-08 as runs break it before and after N-023m / o / p - none changes side.** public_motormonster: 37
tracks of 14 nets through the `+12V` region on In1, cut 38.68 mm2 in 4 parts (4 islands of 1.558 mm2 and one pocket
not counted). foc_g431: "pieces 0 -> 1" is no break any more (N-023o), but against the second fill the designer's
track of /current sensing/U, 0.23 mm beside a `+BATT` zone whose own clearance is 1.0 mm, costs a strip of 0.77 x
18.5 mm - a cut of 13.74 mm2 on In1 and of 0.57 mm2 on In2 (N-023i). video_4layer: the `+5V` plane on In2 in 3 -> 4
pieces, 429 tracks of other nets in it, cut 1737.68 mm2 in 43 parts (1475 seams out of the count). 
royalblue54l_feather: `VDD` on In4 in 1 -> 2 pieces, 66 and 127 tracks in the two `VDD` planes, cuts of 84.84 and
130.76 mm2. synth_g4_6layer: 41 errors of KiCad's own at the `+3V3` plane. h743_fc: the 8 necks, text for text.
The second fill of N-023c / N-023o is made PER NET - the result without the run's copper of other nets at the zones
of that net: a via of `+5V` through a `+3V3` plane is the `+5V` zone's own tie and must stay in the fill its zone
is compared with (one more KiCad fill for each net that needs one; the H743: 2, before 1).

**N-023q - a via's land in another zone's hole is no piece of the rail (ruled 2026-12-01 20:45 on CHECKER-V's
measurement; point (1) and check E12).** KiCad takes a zone out of a zone of lower priority by its fill as it stands
before its islands are removed, grown by the clearance between the two. Where that fill keeps a hole round a via
of the LOWER zone's own net, the lower zone fills what the clearance leaves of the hole: the via's land. Measured on
KiCad's fill through the gate: a `+5V` region on In3 under a `+3V3` pour of higher priority, the run lays one `+5V`
via inside the pour, tied to a pad - `+5V` on In3 goes from 1 piece of 624.920 mm2 to 2 pieces of 625.194 mm2; the
second piece has 0.2741 mm2, none of it was fill before, and it lies wholly inside the via's land. The gate read
"pieces 1 -> 2" and named no copper. Five of the 21 route inputs have such pairs of zones on an inner layer (h743_fc,
esc_rev1, foc_g431, royalblue54l_feather, public_motormonster); it was not seen on a run or a human board.
Reading: a piece of the result's fill is not counted by point (1) - nor towards "one piece" of a zone without fill
on the input (N-023o), nor by E12 (N-019d: "pieces of KiCad's fill" of a rail) - when (a) none of it was fill of
the zone on the input, (b) it holds a via or a pad of its net, and (c) it lies wholly inside the land of that via
or the copper of that pad, grown by the zone's clearance. It is reported (`lands_alone`), no break and no island.
A piece made of copper the zone HAD stays a split (royalblue54l_feather `VDD` on In4, video_4layer `+5V` on In2:
nothing changes on the human originals). E12 follows on the condition that no E12 value of the 39 baseline rows
moves (task K-218 shows it).

**The ruler** (coordinator's observation, 14:43): the three widths point (5) compares - the neck on the result, on the
input, on the result without the run's vias of other nets - are searched to 0.001 mm (12 halvings of the width asked
for); the tolerance stays 0.01 mm. E10 keeps its 7 halvings, so no value of `check.json` moves. Before, the values
were multiples of 0.018 mm: necks of 1.015 and 1.005 mm read the same, 1.000 and 0.998 mm read 0.018 mm apart.

**Measured with the finished gate (CHECKER-V, 15:28; test `HumanH743AsARun`): the owner's own H743, judged as a run
from its route input, breaks the refined rule at 8 necks.** Every region is one piece with its pads and vias, no
track lies in a fill, nothing is cut (the six In3 regions lost 1.3 to 18.0 mm2, all of it antipads; 0.000 to 0.001 mm2
outside them), both ground planes stay planes (In1 87.2 %, In6 82.4 %). But 20 necks of the In3 / In4 regions are
below the 2.326 mm that IPC-2152 asks for their 3 A; 12 are as narrow in the input (the designer's outline:
inherited), and 8 are narrower with the vias of other nets than without them - result / without, in mm: /5V_BEC
1.119 / 1.357, 0.899 / 1.042, 0.999 / 1.065, 0.905 / 1.061, 0.972 / 1.060, 0.972 / 1.060; /VBAT_PAD 1.350 / 2.326
and more, 1.109 / 1.742. Seven of the eight were below their width before any via; one - /VBAT_PAD at (146.52,
119.95), between the vias of NAND_HOLD and ESC_CURR - went from the full width to 1.350 mm. Literal rule: 219 vias +
2 tracks. The owner's premise at 10:27 was that his board "has 220 such vias and works": it holds for "one
connected piece", not for "its narrowest part still carries its net's current" as his words are measured here.
Nothing is changed for it: the human original stands in the tables with this verdict (N-023d), and the owner was
told on 2026-12-01 at the restart.

**What the engine may rely on (a sufficient condition, not the rule).** A via of another net is safe in a region
where, on the fill as it stands at that moment, region copper at least as wide as the IPC-2152 width for the net's
whole current (plus the zone's minimum thickness) lies all round the via's antipad: then nothing is cut, no neck is
made, and KiCad's pruning of thin webs cannot take the ring. Closer sites are allowed by the rule when the fill
shows it; the judge decides on KiCad's fill, and a via it refuses is taken off again.

**Why the owner changed the rule** (his words): it "was meant to keep each power rail one piece with enough copper
for its current, not to forbid every via"; his own board has 220 such vias and works. The two failures that made
the earlier rule (FAILURE_LOG.md:113 - a region split, invisible to DRC; :115 - a bridge removed, and a predicted
fill that was wrong) are each caught by a measurement on KiCad's own fill: the piece count with the pads and vias,
and the neck against its current.

## N-024 (2026-12-01) - three observations on the judge inputs: NOT changed

CHECKER-B's baseline of the human layouts (K-210, `results/baseline/FINDINGS.md` 4.3) shows three places where the
judge is harder than the owner's notes, each for a reason that is not physics:

1. **H743, E11:** the single via of /5V_BEC at U303 pin 3 (the input of the power mux) is judged at the rail's 3 A
   (3 vias); `REV_B_CHANGES.md:172` wants 1 via at 0.5 A - behind the mux is /5V_SYS with 0.8 A.
2. **ESC, E11:** the single +BATT via 0.44 mm from C14 serves the input of the 5 V buck converter and is judged at the
   24.7 A of the bus (16 vias).
3. **ESC, E4:** the seven 22 uF DC-link ceramics at the half bridges are paired, as "bulk" capacitors, with the VIN pin
   of the buck converter 14 to 19 mm away and all fail the 3.0 mm; E8 judges their place at the bridges.

Behind 1 and 2 is N-016 rule 4 ("every other pad - regulator, switch, ...: the net's current"): the input pin of a
part that passes current on carries what the net it FEEDS draws, not what the rail it hangs on can deliver (D-134
dealt with the same thing for two nets of the H743). Behind 3 is the item list of E4, which does not know that a
DC-link capacitor of a half bridge is no bulk capacitor of a regulator pin.

**Reading: unchanged for now.** The judge inputs stay as approved (D-140) at least through the router benchmark
K-301. Why: the nine items are judged the same way for the human layout and for pcbx; the engine could not follow
before K-301 in any case; and the approved inputs are what the baseline of 81.522 rests on. A change remains
possible later at the cost of a new approval and of judging the kept boards again (the runner does that, K-213) -
it would read: (a) the pad of a regulator, converter or switch INPUT carries at most the current of the net it
feeds (a step-up converter excepted), (b) a DC-link capacitor of a half bridge is no bulk item of E4. Reported in
`REPORT.md` 8 and put to the owner on 2026-12-01 (D-151).

## N-011b (2026-12-01 22:17) - a joint is counted once: a short piece in series carries the bridge current

**What was measured** (BUILDER-A's observation of 20:48, CHECKER-V's measurement of 22:07, `tmp/checker/e10_short/`):
the judge calls a track piece "mesh" - and asks of it the net's WHOLE current (N-011, N-016) - whenever the copper
graph has a second contact beside it. A piece shorter than the track is wide always has one: the round end of its
neighbour reaches over it and touches the piece behind (or a pad or via touches both its ends). Model: a 0.3 mm
trunk of a 2 A net with 0.5 A through it - a piece of 0.31 mm in it is a bridge (0.5 A, E10 6.82), a piece of 0.30
or 0.20 mm is "mesh" (2 A, E10 0.619, FAIL); the same for the 8 chords of an arc, for a last piece of 0.4 mm into a
pad and of 0.07 mm into a via. On the 21 human originals 4119 of 6132 track pieces of nets with a current are
"mesh"; 1208 of them (29 %) are pieces in series.

**Reading (ruled by the coordinator; a defect of the measurement, not a change of the rule).** A joint is counted
once. Where a track piece touches a pad, a via or the copper of a track segment at both its ends and no place
without copper lies between them, the second touch is no second way: the piece is in series and carries the bridge
current. A real ring - copper round a place without copper - stays a mesh. The neck of N-016 (5) is measured along
the track from where the copper touches the pad.

**What moves** (CHECKER-V's candidate on the 39 baseline rows): connectivity the same on all 21 boards; E11 0 of 443
items; E10 15 of 120 items on 7 boards (first written as 8: a miscount), 11 up, 4 down, ONE flips (esc_rev1 `Net-(D17-K)` 0.616 FAIL -> 1.026 pass);
the four that go down stay passes (a piece that was mesh at the net's current is a bridge at 0 A now, and 0 A asks
for the project's own minimum width). The gate's HR-PWR-01 (a) uses the same function: fewer false refusals for
every router (BUILDER-A's /5V_BEC on the H743: 6 pieces "0.800 mm for 3 A (mesh)" -> 1, the piece beside the fill
of the net's own zone, a real second way). Task K-219; the human baseline is judged again by CHECKER-B's runner at
the start of K-301.

## N-025 (2026-12-01 22:17) - HR-PWR-01 (b): the neck of a zone of the input is judged for every net with a current, and the copper that squeezed it is named

**What was read in the gate** (CHECKER-V, 22:07, `pcbx/checker/gate.py` rule_pwr_01): point (b) - "the way of a
zone of the input to a pad is narrower now than its current needs" - is asked only for nets that have NEW copper
of the run, and its finding names all new copper of the zone's OWN net. So a pour that tracks or vias of OTHER
nets squeeze is judged only when its own net happens to have new copper too, and the router is told to take off
the wrong copper: BUILDER-A's run took 127 own items of /GND off, the squeezing tracks stayed, and the next
judgement was silent because /GND had no new copper left - a result that breaks HR-PWR-01 passed.

**Reading (ruled by the coordinator; a hole in the measurement of a hard rule).** (b) is asked for every net with a
current that has zone fill on the input, whether or not the net has new copper. The finding names the run's
copper of OTHER nets that lies at the neck (within the needed width plus the zone's clearance, on its layer), and
says so when there is none. This refuses more results, never fewer; the human originals judged as runs are not
expected to move (all their copper is new). Task K-219, together with N-011b, BEFORE the router benchmark K-301:
a judge that refuses correct supply stubs and passes squeezed supply necks is not the judge to run it on.

## N-023r (2026-12-01 22:47) - a via site closer than the sufficient condition, decided on the saved fill: a prediction the engine may use

**The question** (BUILDER-A, B-311 report 22:16): on the H743 the sufficient condition of N-023 opens no site - no
region is as wide as the antipad plus the IPC width plus the minimum thickness all round a via. May a site count as
legal where the region is narrower but the via does not narrow any way through it, shown by a local test on the fill
SAVED in the file, before the via is laid? N-023 says: "Closer sites are allowed by the rule when the fill shows
it; the judge decides on KiCad's fill, and a via it refuses is taken off again."

**Reading.** Yes - as a PREDICTION of the engine, not as a proof. The rule is what the judge measures on KiCad's fill
of the result (one piece, pads and vias kept, no part above 0.1 mm2 cut off, no neck narrower than its current needs
unless it was as narrow on the input). A test before laying may let a via stand closer under four conditions:

1. The fill it reads is KiCad's own - the filled polygons of the file, or a refill KiCad made during the run - never
   a fill computed by pcbx. It is the fill of the board AS IT STANDS: every via and track the run has laid since that
   fill counts with its antipad as a hole, or KiCad fills again first.
2. It keeps the measure of the rule: with the antipad taken out, every way of the region past the via is still as
   wide as its current needs, or no narrower than it was; and no web thinner than the zone's minimum thickness is
   left (KiCad removes such a web: that is a cut the test did not see - FAILURE_LOG.md:115).
3. The judge stays the proof. A via the judge refuses is taken off, and a site the test called legal and the judge
   refused is a DEFECT of the test: the run counts both (sites predicted legal / refused by the judge), and one
   refused site makes a case.
4. Off by default until it is measured: on h743_fc.route and public_motormonster.route the judge refuses none of the
   sites it opens, and the nine tier 1 rows are no worse.

## N-025b (2026-12-01 23:01) - HR-PWR-01 (b): "narrower than it was" is asked of each neck at its own place

**What was read in the gate** (CHECKER-V, 22:58, while building N-025): (b) decides "narrower than it was" by ONE
number per net - the smallest ratio width / needed width of ALL necks of that net on the input - and a neck of the
result is a finding only below that number. So (1) a neck that the run squeezes from wide to too narrow passes as
"inherited" while any other neck of the net is narrower as a share (a thermal relief at a pad is enough), and (2)
where the net's zone has no neck at all on the input, every narrow neck of the result is inherited. For supply
regions HR-SI-08 (5) already compares neck by neck; pours on outer layers and planes have only (b).

**Reading (ruled by the coordinator; a hole in the measurement of a hard rule, so it goes into K-219).** A neck of
the result is a finding of HR-PWR-01 (b) when it is narrower than its current needs AND narrower than the copper
was at the same place on the reference fill - the comparison HR-SI-08 (5) uses (`checks_current.neck_on`, ruler
0.001 mm, tolerance 0.01 mm; the reference is the input's fill, and for a zone without fill on the input the second
fill of N-023o). No neck on the input is no licence: where the copper was wide, a neck below the needed width is
a finding. One defect, one rule: a neck that HR-SI-08 (5) judges - a neck of a supply region - is not named a second
time by (b). The human originals judged as runs are measured with it and reported as they come out, not adjusted.

## N-026 (2026-12-01 23:02) - HR-OUT-03 counts KiCad's errors as written: a starved thermal with unchanged copper at the pad is still a new error

**What was measured** (BUILDER-B, 22:38 - 22:55, `tmp/builder-b/exp_starved_*.py`, pictures in
`tmp/builder-b/pictures/`): two results were rejected whole for ONE `starved_thermal` more than their input, at a pad
where KiCad's fill of the pad's net is the same on input and result as far as it was compared - public_devobordo
inside `pcbx route --backend freerouting` (pad J5.13, GND, B.Cu: "4 spokes connected to isolated island"; fill within
2.0 mm identical; KiCad stops reporting it when ONE new track 2.65 mm away is taken off) and automation /
kicadroutingtools (pad R4.2, GND, F.Cu: "zone min spoke count 2; actual 1"; fill within 3.0 mm identical; it stops
when the new copper of ONE net is taken off whose nearest piece is 17.6 mm away). BUILDER-B asked: count such a
finding as the input's own, not for HR-OUT-03.

**Reading: NO - unchanged.** HR-OUT-03 is written as a count: "the number of KiCad DRC errors ... of the output may
not be higher than that of the input, per violation type. No DRC exclusion is ever added and no rule is relaxed to
get there." A finding KiCad reports on the result and not on the input is one more, whatever the copper at the pad
looks like; taking it out of the count is a relaxation only the owner can make. And both measurements say that
new copper CAUSES it (taking one track, one net off makes it go) - the equal fill near the pad shows where the cause
is not, not that there is none: a pocket of the pour that the pad's spokes feed can lose its last link to the rest
of the pour many millimetres away.

**What follows for the engine** (BUILDER-B's B-314, BUILDER-A's `_beside_kicads_findings`): the blame is found on
the PIECE, not in a radius - the connected piece of KiCad's fill that the pad's spokes touch, on the input and on the
result: where the piece of the result is smaller, the new copper along the lost copper is the culprit; where it is
the same piece with the same items, KiCad's count is not repeatable, and that would be a case and a matter for the
owner. A pad that cannot be explained may be MENDED (copper of its own net from the pad into the pour) - the rule
forbids new errors, not new copper. Put to the owner as an observation (told, not asked).

## N-027 (2026-12-01 23:56) - HR-OUT-03 on a placement: every type counts, also the ones "no layout work changes"

**The question** (BUILDER-C, B-502, 23:51): the gate's HR-OUT-03 counts KiCad's errors of EVERY type. ACCEPTANCE.md
section 4 scores only the "scored types" and says of the rest - library and footprint comparisons, silkscreen, text
sizes, parity lists - "no layout work changes it". For routing that holds. A placement changes two kinds of them:

1. **Silkscreen** (`silk_overlap`, `silk_over_copper`, `silk_edge_clearance`; errors in six of the projects): where a
   part stands decides them.
2. **Library comparison** (`lib_footprint_mismatch`): measured on the input of esc_rev1.place with KiCad 9.0.6 - four
   parts turned in place by KiCad's own code, nothing else touched: at 0 and 180 degrees KiCad reports the input's
   own 23 findings, at 90 and -90 degrees 25 (two TO-252-2 footprints "do not match the copy in the library" at a
   quarter turn; a third part mismatches once it is flipped). The footprint's text is the same but for the angle:
   the count follows a rounding of KiCad's comparison, not anything of the layout.

**Reading: the rule stays as it is written, for both kinds.** "The number of KiCad DRC errors ... of the output may
not be higher than that of the input, per violation type" names no list of types, and section 4's sentence is a
statement about the SCORE that the measurement shows to be wrong for a placement - it is not a licence. The gate
keeps counting every type whose severity the project sets to error.

- Silkscreen is layout work on a place row: the placement model has to know it (BUILDER-C: the texts of parts are
  hidden as deviations, pads and outlines keep off the board's own letters; outline against outline is still to
  come). A placement that puts silkscreen over copper has added an error.
- `lib_footprint_mismatch`: no exception by the coordinator - an exception to a hard rule is the owner's. What the
  engine may do without one: ask KiCad ONCE PER PROJECT (kept by the hash of the footprints and the library) which
  poses of which footprint add a finding where the project counts the type as an error, and close those poses to
  the placer. That bends a layout to a quirk of the tool on the projects concerned (esc_rev1, public_rp2040_minimal)
  and is said so in the report of every such row; the owner is told what it costs and can lift it with one word.

**Why not the other way.** A result published with one error more of a type the owner's rule counts cannot be
mended afterwards if he reads his rule as it is written; a pose that was closed without need can be opened again
the same day. Same ground as N-026.

## N-011c (2026-12-02 00:01) - a manual spoke is part of its pad's connection to the pour - ruled, built AFTER K-301

**The case** (BUILDER-A, 23:55, with BUILDER-C's `pcbx.place.mend.Spokes`; `tmp/builder/logs/spoke_replay_esc.out`):
a pad that KiCad calls starved can be given a second way - a short track from the pad onto the fill of its own
zone, which KiCad's zone-connection test counts as a spoke. Measured with KiCad 9.0.6 on esc_rev1, pad Q10.3 (GND,
B.Cu): one track of 1.75 mm, 0.4 mm wide, and KiCad counts 12 starved pads as on the input where 13 were, no type
with more errors; today's remedy takes the gate driver's connection off for it (5 items). But by N-011 / N-011b
such a track closes a ring round the thermal gap, is a mesh and is asked for the NET's whole current under HR-PWR-01
(a) - 24.7 A, 83.7 mm on the ESC's ground - although it can never carry more than its pad does.

**Reading.** A track piece with one end in a pad and the other end on the fill of a zone of the same net - the same
connected piece of fill that the pad's own spokes reach - and no longer than the zone's thermal gap plus 2.0 mm
(ASSUMED; a longer piece would lie in parallel with the pour and could take a share of the pour's own current) is a
MANUAL SPOKE: part of that pad's connection to its pour. It is judged with that connection under HR-PWR-01 (b) -
the pad's current (N-016) against the pour's spokes and the track together - and not as a conductor of the net
under (a) or E10. It can only add copper to what the pour gives the pad.

**When.** This makes the judge milder in one place; it lets nothing broken pass. By D-171 it therefore waits: K-301
runs on the judge of K-219, and N-011c is built after it (task K-221). Until then the engine lays a manual spoke
only where the track is wide enough for the net's whole current - none on the ESC - and answers the others by
taking copper off, as today.

## N-025c (2026-12-02 00:20) - HR-PWR-01 (b) as built in K-219: what is blamed, the fill it is compared with, what the engines meet

CHECKER-V built N-025 and N-025b with four decisions of its own inside the ruling (K-219, done 00:11; gate.py
`74f5c44c275e`, checks_current.py `298b07542708`; `results/verify/K-219_judge_change.md`). They are accepted:

1. **Blame.** The letter of N-025 - "within the needed width plus the zone's clearance" - named the whole layer
   where a net asks for more width than a board has (+BATT of foc_g431: 35 A, 154.7 mm; one finding named 718 items).
   Blamed is the run's copper of other nets within min(needed width, the width the copper had at that place) plus the
   clearance of the narrowest place; round a pad, via or track end within 0.7 mm plus the clearance. Where the copper
   was wide enough the number is that of N-025.
2. **The reference where the input has no fill at the place.** The second fill of N-023o where HR-SI-08 made one;
   else one fill by KiCad per net - only when copper of other nets of the run lies at the zone's outline, otherwise
   the neck is the designer's. Without KiCad such a board is not judged.
3. **A region neck.** Named by HR-SI-08 (5) alone when (5) names it or finds it as narrow on the input; a region
   neck that (5) lets pass although it is narrower than it was (a track beside the region, outside its fill) is
   judged by (b). No neck is left that neither rule names.
4. **More and fewer.** Against the one number per net, N-025b names 9 necks of h743_fc that passed and inherits 20
   that were named (they are as narrow at their own place on the input).

**What the engines meet** (CHECKER-V's words, kept as measured): on a net whose current asks for a width no board
has - 35 A on foc_g431, 24.7 A on esc_rev1 - every neck of its pours is below its width, so every track or via of
the run that takes 0.01 mm off such a pour at a measured place breaks HR-PWR-01; a thermal spoke cut at a capacitor
pad is enough. The human esc_rev1 and foc_g431, judged as runs from their route inputs, are refused for 43 and 39
such necks (no verdict of the 21 changes side: both were refused before). It will cost every router connections on
these two boards. That is the rule as it is written; it stays, and goes into `REPORT.md` 8 with the numbers of K-301.

## N-025d (2026-12-02 00:40) - a break of HR-PWR-01 (b) names what squeezed the pour, never the pour's own net; what the gate names when the way moved - read so now, built into the judge after K-301

**The case** (BUILDER-A 00:05 - 00:23, both engines on h743_fc under the gate of K-219; CHECKER-V 00:29). The F.Cu
pour of /GND reaches pad D103.1 by a way 0.659 mm wide on the input. A run parted the pour 3 to 7 mm from the pad;
the widest way between the same pads fell to 0.369 mm, at a sliver whose copper is the same on both boards. The gate
looks for the squeezing copper round the narrowest place of the RESULT, finds none ("no copper of another net of
this run lies within R mm of it") and gives `nets` = [the squeezed net], `uuids` = []. `pcbx route` read `nets` as
the nets to take off - `INTERFACES.md` 4 said so - and took the run's copper of /GND off, round after round, until
the board had 0 new items. On the 21 human originals all 102 necks of (b) have their squeezing copper named; the
case belongs to a board that is routed in part.

**Reading (in force now, without a change of the judge).** An item of HR-PWR-01 that contains "(zone of the input"
is about a pour that was squeezed, and the net it begins with is the VICTIM. No engine takes copper of that net off
for it. The copper to take off is the copper of other nets the break names in `uuids`; where it names none the judge
has no culprit near the neck: the engine looks itself for the run's copper of other nets on that layer (BUILDER-A:
in a growing radius), and when there is none the board the judge accepted before stands (task B-315).

**After K-301 (K-221, part b).** The gate names the run's copper of other nets that lies across the INPUT's way -
the corridor of the width the way had, between the two sides, on the input's fill - whatever its distance from the
narrowest place of the result, and it says in a key of its own which nets are squeezed, so that no engine has to
read a text. That changes what a break names and says, not what is refused; by D-171 it waits for K-301.

## N-016b (2026-12-02 00:40) - an indicator LED counts with the forward current of its class, not with its net's current - after K-301

**The case** (BUILDER-A's point 5 of 00:23, CHECKER-V 00:29; measured by the coordinator on the frozen inputs of
h743_fc, `results/judge/h743_fc/currents.json`). D103 ("RED 0402", class `led`) stands with pad 1 on /GND and counts
with the net's 3 A: every track that parts the outer ground pour near it narrows a neck "below its width". Of the
331 pads on nets with a current, 137 count with the net's current. N-016 (3) gives a part that passes no load
current the value of its class from the part knowledge. `pcbx/twin/models/parts.yaml` has that value for the class
`led` - `if_max_a: 0.02` - under a key that neither `pcbx.rules.currents` nor `pcbx.checker.judge` reads; both read
`i_typ_class_a`, and an LED falls through to "every other pad".

**Reading.** N-016 (3) as it is written: the class `led` gets a class value of its own - what an LED draws, never
its net's current. It is one line of the part knowledge (`i_typ_class_a` with its source). Engine and judge read the
same key, so they stay equal.

**The value is 0.06 A (ASSUMED, as every class value is) - put straight 2026-12-02 07:50 (D-201).** This note said
0.02 A, the `if_max_a` of the class, when it was ruled at 00:40. The line that was prepared at 01:12, measured (12
pads on 8 boards), told to BUILDER-A and CHECKER-V, tested (`pcbx/tests/test_currents.py`
`test_n016b_an_led_carries_what_it_draws_not_the_current_of_its_net`) and moved into the tree at 07:43 says 0.06 A:
three dies at the class's `if_max_a` - an RGB or addressable LED at full white; a single indicator LED draws a third
of it. The class value has to hold for every part of the class, so it is the larger number; it is the stricter of the
two, and at either value the width an LED's stub needs is far below the narrowest track of any profile. The note and
the data disagreed for seven hours; found by the drift check of 07:10 (`GOAL_CHECK.md`).

**When.** The line changes the judge inputs of every board with an LED on a net with a current (every frozen
`currents.json` carries the fingerprint of the part knowledge). By D-171 it waits: the coordinator prepares and
measures it in a copy, and swaps it in when K-302 has re-checked K-301 on the judge the runs had (task C-703);
CHECKER-V freezes the currents again together with K-221; the baseline is judged once more before K-501.

**Not ruled.** The ground pin of a linear regulator (it carries the quiescent current; the rule says the net's), a
push button to ground, a small-signal diode whose rating is far below the current of its net: by the words of N-016
these are parts that pass load current, a change would be a new reading, and it needs numbers first. They are idea
I-10 of `knowledge/loop_ideas.md`, to be measured on the rows of K-301.

## N-028 (2026-12-02 02:10) - HR-SI-06 "down to the first solid ground plane": which plane, and what an engine may free

**The question** (BUILDER-B, 02:00, building the crystal rule into the adoption gate, B-314). The rule frees the
layers below the first solid ground plane under a crystal. Which layer is one depends on who measures: the judge
of the benchmark takes the board's ground plane layers from the judge inputs (`results/judge/<board>/planes.json`,
N-001: fixed per board from the human original); the engine's own call of the gate (`pcbx.gate.judge`,
`Run.finish`) measures them on the result. Measured on the boards the tree's gate adopts: 95 findings of HR-SI-06
on 7 boards the second way, 97 on 8 the first. On video_4layer KiCad's fill of the stripped input shows In1.Cu as a
ground plane and `planes.json` holds none; two new tracks on B.Cu under X3 are findings for the benchmark's judge
and none for a gate that measures the plane itself. On h743_fc both name In1.Cu and In6.Cu.

**Reading.** The plane that frees a layer is the JUDGE's (N-001). No engine reads the judge inputs - they come from
the human original, which a run does not see - so an engine frees NO layer: new copper of another net stays out of
the grown courtyard of a crystal on every layer. The own router already does so (`Router.keep_out_crystals`); the
adoption gate of the external routers does so from B-314 on, before KiCad is asked. A layer freed by an engine's own
measurement would be a break under the benchmark's judge on every board where the two measures differ, and a break
of a hard rule refuses the whole board.

**What it costs, said plainly.** The engines are stricter than the rule: on h743_fc up to 8 of the 13 connections
under its two crystals could run below In1.Cu and are not laid there; on video_4layer / fastroute one connection
(376 open against 375). In B-314 this one connection stands against its accept point "no board has more open
connections than before": the crystal rule comes first. What would lift it is a plane set that engine and judge
share by an honest way - the owner's project file naming the ground plane layers of a board - and that is idea
I-12 for the loop, not a change of tonight.

## N-011c, made exact (2026-12-02 02:15) - the length of a manual spoke is measured outside the pad

**The question** (CHECKER-V, building K-221 (a) in its copy). N-011c bounds a manual spoke at "the zone's thermal gap
plus 2.0 mm". The engine lays it from the MIDDLE of the pad (`pcbx.place.mend.Spokes`: half the pad, the gap, and a
step of 0.15 to 3.0 mm); read on the whole piece the bound would depend on the size of the pad, and a pad more than
about 3 mm wide could have no manual spoke at all.

**Reading.** The length is measured on what lies OUTSIDE the pad's copper - from where the copper of the track
leaves the pad, as N-011b and N-016 (5) measure a neck at a pad - against the thermal gap plus 2.0 mm (esc_rev1
Q10.3: a piece of 1.75 mm, 0.65 mm of it outside the pad of 2.2 mm). Only what lies outside the pad can lie in
parallel with the pour. A piece that reaches further is no manual spoke and stays a conductor under HR-PWR-01 (a).

**What follows for the engines** (CHECKER-V's remark, no new rule): judged with its pad under (b), a pad that lost a
pour spoke of 0.5 mm to the run's copper and got a manual spoke of 0.4 mm has less copper than on the input - a
finding where the pad's current needs more, as it is today without the manual spoke. A manual spoke at least as wide
as the pour's own spoke (the zone's thermal bridge width) leaves the pad what it had.

**And (03:20, CHECKER-V's two further points).** "The same connected piece of fill" is read as copper: fills of zones
of ONE net that meet are one piece (esc_rev1 Q10.3 lies solid in a small zone of its own whose fill meets the pour's).
A manual spoke stays ONE track piece from inside a pad onto the fill, as KiCad's own spoke count reads it - a run of
pieces, a stub with a bend or a track along the pour is a conductor of the net (on the critical stage's own esc_rev1
board 19 of 182 pieces below their width become manual spokes, 163 stay findings: the stage's to stop laying, B-303).

**And (04:10): a pad-to-via piece inside the pour is a manual spoke too.** CHECKER-V's human gate on the candidate
(20 of the 21 originals): the designers' boards HAVE such pieces - 309 on 9 boards (stickhub 103, esc_rev1 57,
public_motormonster 46, h743_fc 31, royalblue54l_feather 24, public_devobordo 22, multichannel_mixer 15,
public_rp2040_minimal 9, foc_g431 2): the short piece from a pad to its via where the pour of the same layer floods
both. The far end of a manual spoke has to stand on the piece of fill the pad's spokes reach; what stands at its foot
- nothing or a via - does not matter: the via stands in the fill with its whole land, and the piece can carry no more
than its pad takes and the pad's own spokes let through. So the expectation written into K-221 ('no human board has
such a piece, nothing moves') was wrong, and what moves is reported as measured: no verdict changes side (3 pass, 17
refused); 3 of 3492 check items move, all E10, none changes side (esc_rev1 two sense nets 0.004 -> 0.204,
multichannel_mixer GND 6.085 -> 18.388); 21 '(mesh)' findings of HR-PWR-01 (a) and one of (b) go on esc_rev1,
foc_g431 and h743_fc, which stay refused (415 / 176 / 34 findings).

## N-025e (2026-12-02 06:40) - HR-PWR-01 (b) on a result whose run moved parts: the reference is the placed board without the run's copper

**The case** (BUILDER-C, 06:32, esc_rev1.place with the pose list and the thermal spokes in its scratch engine;
`tmp/builder-c/judge_probe/esc_rev1_judged_3.json`, `esc_rev1_human_as_place.json`). The placement alone passes the
gate (the rule is asked of new copper only). The same placement with four short tracks: 32 findings of one kind -
"GND fill at pad C15.2 on F.Cu: 2.000 mm for 24.7 A, needs 41.385 mm (zone of the input, 7.567 mm at this place on
the input: narrower now; no copper of another net of this run lies within 1.20 mm of it)". On a place input no part
stands where the run puts it: the pour is bare there, and the pad's own thermal relief - four spokes of 0.5 mm, the
zone's setting - is "narrower than it was". The designer's own placement, judged as a result of that row with one
track of 0.1 mm, is refused the same way. No placement and no routing can pass; the loop strips all copper.

**Reading.** N-025b compares a neck with "the copper at the same place on the reference fill" and took the input's
fill for it - right while the parts stand where they stood. Where the run MOVED parts, the reference is KiCad's fill
of the PLACED board without the run's copper (its tracks, its vias, the zones it created): (b) names what the run's
COPPER squeezed, as it does on a route row, where that board is the input. What a placement itself does to a pour is
judged where it is written: a pad that keeps too few spokes by HR-OUT-03 (`starved_thermal`, N-026), pieces and
pads of a region by HR-SI-08 (N-023h gives a moved part's pads the allowance of a via), the rail in one piece by
E12. The width of a relief that is the zone's own setting is the designer's, on the placed board as on his own.

**What it does not relax.** A track or via of the run that cuts a spoke or narrows a way of a pour is a finding
exactly as before - now measured against the pour as the placement left it. On a route row nothing changes.

**When.** With K-221 (part e), before K-501: without it every place row with a pour, thermal reliefs and a net with
a current ends without copper.

## N-023s (2026-12-02 16:53) - HR-SI-08 point (1): a bar of thermal spokes between two pads of the plane's own net is no piece of the plane

**The case** (K-501, row video_4layer.place, ended 16:17:30 with exit 3 and no board; measured by BUILDER-C on KiCad's
own fill of the refused, placed board - 180 of 189 footprints on it, no track, no via:
`tmp/builder-c/b509/which_parts_cut_video.txt`, job `b509_which_parts_cut_video_kicad`). The gate read "plane +5V @
In2.Cu: pieces 1 -> 3" at its first look at the placed board, again with all the blocks' copper taken off, and again at
the end; no board of the row was ever accepted and `pcbx all` returned the input. KiCad's fill of that plane: 24979.1 mm2
in three polygons - 24978.1 mm2, and two of 0.5 mm2 each (0.3 x 1.8 mm). Each small one lies between pads 7 and 8 of one
part (U21, U1): both pads are `+5V`, 2.54 mm apart, and it is the two thermal spokes that face each other; the two pads'
relief gaps meet round it. Each of the two pads keeps its other spokes into the plane. The bars are there WHEREVER these
two parts stand on the plane: KiCad's fill of the DESIGNER's own layout has the same two (`..._video_human.txt`: 19399.7,
94.3, 0.5 and 0.5 mm2 - the 94.3 mm2 is a real piece behind a line of antipads). On the row's input no part stands on the
plane, so the count goes from one to three whatever is placed; on the route row the parts stand on the input already and
the count does not move. No placement and no routing can pass.

**The owner's words** (N-023a): "a plane must stay ONE CONNECTED PIECE (no islands or cuts from vias), clearance holds,
and the same rule judges the human boards."

**Reading.** "Connected" is the copper of the plane's net on that layer as it conducts: KiCad's fill TOGETHER with the
lands of the pads and vias of that net. A polygon of the result's fill is not counted by point (1) - nor as an island -
when ALL of this holds: (a) it touches the copper of at least one pad or via of the plane's net; (b) it lies wholly
inside the copper of those pads or vias grown by the zone's thermal relief gap and its clearance - it is nothing but
relief spokes; (c) every pad or via it touches is joined to the plane's main piece by a spoke of its own on the same
fill - so the bar hangs on the plane through that land, and no pad is left on it alone. It is reported (`spokes_alone`,
with its area and the pads), no break. N-023q said the same of a via's land in another zone's hole; its sentence "a piece
made of copper the zone HAD stays a split" stays for every piece that is more than such a bar - the 94.3 mm2 on the
designer's video_4layer stays a piece, and so does every piece behind a line of antipads.

**What it does not relax.** A piece that holds fill beyond the relief of its pads; a piece whose pads have no spoke of
their own into the main piece (then the pads hang on the bar alone: that is a cut); points (2), (3), (4) of N-023a; the
neck clause of a region (N-023b). E12 (the scored check of a rail in one piece) is NOT changed by this note: it follows
only if CHECKER-V shows that no E12 value of the 39 human rows and of K-501's rows moves - else it stays as it is and
the difference is reported.

**Looser or stricter.** Looser than the count of KiCad's polygons by exactly these bars; not looser than the owner's
words, which ask for one CONNECTED piece - the bars are connected. Reported to the owner as such.

**When and by whom.** The measurement above is a BUILDER's. CHECKER-V repeats it with the gate's own functions before a
line of `pcbx/checker` changes (task K-223) and says what else of K-501's 39 rows and of the 39 human rows this reading
moves in HR-SI-08; if its numbers differ, this note is corrected before the code. Not before `K-501 runs ended`, and
after K-502 - K-502 judges the run as it ran. It is a repair the benchmark cannot run a row without (the owner's order
of 2026-12-02 08:16, point 3): until it is in, video_4layer.place can publish no board whatever is placed or routed.

## N-001b (2026-12-02 18:15) - a ground plane the RESULT really has counts for its hard rules (the union), measured by the judge

**The case** (K-501; CHECKER-V, `results/verify/phase5_verification.md` section 4.4; BUILDER-B 15:54). Two published
place rows break hard rules by the benchmark's check although the engine's own gate had said ok:
`public_motormonster.place` (HR-PWR-01 on 196 conductors, HR-SI-01 on 5 fast nets) and `foc_g431.place` (HR-PWR-01 on
19 conductors: "12V on F.Cu ... 0.470 mm for 2 A, needs 0.974 mm"). The judge takes the plane set of the judge inputs
(N-001 (2): measured once per board, on the human original): `[In2.Cu]` and `[]`. The RESULTS have, by the
definition's own two numbers on KiCad's fill, another plane: In1.Cu on both (96.1 % and 88.1 % ground of the fillable
outline, no signal track, ONE piece of copper). A place row is where a run may plan the layers anew; the widths and
the fast nets' reference of both boards are right by the copper that is there. Of the 16 published place rows the
two sets differ on four (also esc_rev1.place: `[]` against In3.Cu / In4.Cu; public_rp2040_minimal.place: `[B.Cu]`
against none - B.Cu carries 13.3 % of the signal track length on the result).

**Reading - the UNION, for the hard rules only.** For the hard rules of a judged result that give credit for a ground
plane (HR-PWR-01: the plane beside a conductor; HR-SI-01: the reference of a fast net), a layer counts as a ground plane
layer when (a) it is in the board's set of the judge inputs, as today - or (b) it meets the definition ON THE RESULT,
measured by the JUDGE on KiCad's fill of the result: the LARGEST piece of the layer's ground copper covers at least
80 % of the fillable outline (N-001 (1)) and the layer carries at most 5 % of the board's signal track length. Not
the engine's word: a layer the run names and the judge does not measure as (b) gets no credit - and the engine's own
gate call is held to the same measurement (on esc_rev1.place it took `width_planes` In1.Cu on its word; In1.Cu has
0 % ground on the published board). The check's report says with which set each hard rule was judged
(`planes.union`, beside `plane_layers` and `measured_here`).

**What stays as it is.** The E-checks (E1 ... E20) keep the board's set and their item lists (ACCEPTANCE 5: "the item
list of a check depends only on the benchmark input and the judge inputs"): E10 goes on listing a conductor as too
narrow that HR-PWR-01 accepts by a plane only the result has - the two numbers of a row are then named with their
sets. A layer of the board's set that a result takes below the definition stays a plane for the hard rules and a
FINDING in the report (N-001 (3)); that such a layer is not a "signal layer" for HR-SI-03 although it carries tracks
(public_motormonster.place In2.Cu, 11.0 %) is today's reading and is NOT changed here - it is named in the report.
The human references: the result IS the board the set was measured on, (a) and (b) give the same layers; nothing moves.

**Looser or stricter.** Looser than N-001 (2) by exactly the planes a result really has in one piece; nothing that
passes today can fail by it (the pure replacement would have turned public_rp2040_minimal.place's HR-SI-01 to "not
applicable"). Measured on K-501's 16 published place rows (CHECKER-V, 17:37 - 18:08): under the union no row breaks a
hard rule; the three breaks of the two rows go; esc_rev1.place and public_rp2040_minimal.place keep their verdict.
The score of no row moves (hard rules are not in S); `hard_rule_breaks` enters the loop's KEEP / REVERT (ACCEPTANCE
9), so the rows it moves are judged again before the loop compares them. Reported to the owner as a ruling of the
coordinator that is his to overrule.

**Corrected the same evening (18:42), before a line of code, on CHECKER-V's reading of the gate (inbox 18:41).**
Two sentences above do not stand as written:

1. *"Nothing that passes today can fail by it" was not true for HR-SI-01 as the union was worded.* Where the board's
   set is EMPTY, HR-SI-01 says "not applicable: the board has no ground plane layer" today and breaks nothing; with a
   plane only the result has in the set, the rule would become applicable and every layer without that plane beside
   it would be "a layer without a plane" for the new tracks of fast nets - on ROUTE rows too (video_4layer.route: set
   `[]`, the result measures In1.Cu; esc_rev1.route: set `[]`, the result measures In3.Cu; five of K-501's 37
   published rows have a result-only plane). **The reading that keeps the promise, and the one that holds:** WHETHER
   HR-SI-01 applies to a board is decided by the board's set, as today. Where it applies, a layer counts as referenced
   when a kept layer of the board's set OR a ground plane the result has (by (b) above) lies beside it. The union only
   ever ADDS a reference. HR-PWR-01 has no such edge: a plane more is only credit.
2. *"The engine's own gate call is held to the same measurement" is NOT part of this note's task.* The engine's call
   judges every intermediate board of a run; "at most 5 % of the signal track length" asked of the tracks laid so far
   would take the credit away after the first short track, and the run would take off copper it had sized with the
   plane: that changes what the engine DOES and has to be judged as a change of the engine (an OFF / ON pair; the id
   L-731 is kept for it), not slipped in with a reading of the judge. It stays a FINDING: on a published board the
   benchmark's judge measures, so a plane the engine named and the result does not have (esc_rev1.place In1.Cu, 0 %
   ground) earns no credit there and a width sized with it shows as a break of the row.

K-224 builds the judge's half with point 1 as corrected.

**When and by whom.** Task K-224 (CHECKER-V), after K-223; into the tree on the coordinator's word, with K-223 in one
step where both are ready. Then CHECKER-B judges public_motormonster.place and foc_g431.place of K-501 again (the
runner's `rejudge` on the kept result boards) and names both judges in the table.

## N-029 (2026-12-06 01:57) - HR-MFG-03: `via_in_pad: tabs` - a via of the run in an SMD pad that is a tab on its own pour; for the board foc_g431_rev1, from the owner's own report

**The question.** HR-MFG-03 breaks for every via a run lays with its hole on an SMD pad unless the board's
manufacturing profile says `via_in_pad: true` (the board H743_FC has it: 'the board as built has 49 vias in pads
and is ordered with filled and capped vias', LAYOUT_NOTES.md:367). The profile of the board foc_g431_rev1 (rows
esc_rev1.route, esc_rev1.place) says `jlcpcb` and nothing of vias in pads, so the rule forbids them all. The owner's
own report of that board says: 'the existing via field at the tabs' (sources/simulation/PCB_REPORT.md:242), 'the
tabs already sit on via fields' (325, 498), 'vias not filled' (603). The board as built has 223 vias in SMD pads on
60 pads: nine TO-252 tabs of 6.40 x 5.80 mm carry 139 (each tab 0.96 to 1.00 in zone fill of its own net, every via
of the pad's net), the two shunts' pads of 1.65 x 5.30 mm 34, and 46 small pads one via each (CHECKER-V's count
with the judge's own list, `tmp/checker-v/k514/PROPOSAL.md` e26d10d4b28a).

**The reading (D-413).** A third value, `via_in_pad: tabs`: a via the run laid may have its hole on an SMD pad when
(1) the via is of the pad's own net, (2) the pad's smaller side is at least 3.0 mm (`tab_min_side_mm`), and (3) the
pad lies to at least 0.9 in zone fill of its own net on its layer. Every other new via with its hole on an SMD pad
is a finding of HR-MFG-03 as before. E15 is not touched: it never asked the profile and counts a result's vias in
SMD pads against the human reference's own count.

**What it does not allow.** The fields in the shunts' pads and the single vias in small pads the designer's board
also has: the report names neither, and an unfilled via in a small pad is not what 'tabs' says. Under the value 84
of the designer's 223 vias in pads stay findings of the rule (all 223 are today; a human reference is not held to
the hard rules in its score).

**Which boards.** foc_g431_rev1 only. The board foc_g431 (rows foc_g431.route, foc_g431.place) keeps the default:
no document of the owner's speaks of it.

**When and by whom.** The gate and the engine read any word as true today, so the code comes first: K-515
(CHECKER-V: `tab_pad` and HR-MFG-03's reading, tests red first), the engine's reading of the same measure behind
the switch L-756 (BUILDER-B, B-358: with the switch off the engine lays no via in a pad on this board, as today).
Then `knowledge/boards/foc_g431_rev1.yaml` (the coordinator) and `results/judge/esc_rev1/profile.json` (CHECKER-B);
the human reference of esc_rev1 is judged again under the new input (ACCEPTANCE.md section 5) and K-504's 39
published boards by the new gate - none holds a via in a pad, each must read what it read. Reported to the owner
as a ruling of the coordinator that is his to overrule.

**Added 2026-12-06 04:10 - the gate's reading as built (K-515, CHECKER-V; its report
`tmp/checker-v/k515/REPORT.md` 28b8acef7c42), ruled to stand where the note above is silent.** The board has
TWELVE TO-252 tabs (pad 2 of Q1 - Q12; nine of them hold vias on the board as built); on KiCad's fill of the route
input all twelve are tabs (least share 0.9744), on the place input none is (its zones are removed, so no fill).
(a) The tab is measured on the fill of the RESULT the judge judges, not of the input. (b) A hole that lies on two
SMD pads needs both to be tabs of the via's net. (c) The 3.0 mm and the share 0.9 are numbers of the measure, the same for the engine and the judge; the gate would
read `tab_min_side_mm` from profile.json, but `profile_document` does not carry that key and the board's file
does not name it (ruled 04:20 on CHECKER-V's question: a number in the owner's file that the engine reads and the
judge does not would let the two part) - a board that needs another number is a change of the profile document. (d) A pad's smaller side is the smaller of
its width and its height. (e) The profile's words are strict: `false`, `true` and `tabs` are read; anything else
(0, 1, 'true', 'yes', 'Tabs') is an error of the profile, said with the profile even when the run laid no via.
The file `knowledge/boards/foc_g431_rev1.yaml` says `tabs` only once the engine's readers (B-358) are in the tree:
today's engine reads any word as true.

## N-030 (2026-12-06 08:34) - HR-SI-01: the way from a fast net's own pad off a layer without a reference - at most 2.0 mm to its first via, counted in HR-SI-02

**The question.** HR-SI-01 says 'pcbx lays no fast-net copper on a layer without one' (a reference layer beside it)
and counts every millimetre of a fast net's new track on such a layer (`fast_net_mm_on_unreferenced_layer_max: 0.0`).
Where an SMD pad of a fast net itself stands on such a layer, the net can then not be joined at all. On three rows of
the baseline that is the case: video_4layer.route (28 pads on B.Cu, 28 open connections), public_motormonster.route
(34 pads on F.Cu - every one of the board's 15 fast nets -, 19 open connections) and foc_g431.place (4 pads the run
placed on the back). On the owner's own H743 no SMD pad stands on such a layer (both part layers have a ground plane
beside them); the rule was written for its inner layer In4 (CHECKER-V's proposal `tmp/checker-v/k516/PROPOSAL.md`
87a2c32f027b, sections 2 and 3).

**The reading (D-422).** Where an SMD pad of a fast net stands on a layer without a reference (the pad has copper on
no other layer), the net's track on that layer from that pad to its first via - one way, nothing else hanging on it,
at most 2.0 mm along its centre line (`own_pad_escape_mm_max`) - is not copper 'laid on a layer without one': it is
the way off the layer. Every millimetre of it stays in HR-SI-02's measure, whose allowance does not change. Every
other track of a fast net on such a layer is a finding of HR-SI-01 as before. E2, E1, HR-SI-02 and the frozen score
are not touched.

**The ground.** The brief: 'move them off layers without one' (docs/TASK_BRIEF.md 86 - 88) - a pad that stands there
can be moved off only by such a piece; 'fan out every MCU pin to a via or stub on the right layer' (74 - 75); 'every
pad has a via site and an escape lane' (79 - 80); '0.10 mm tracks only for escapes < 2 mm' (111 - 112) - the only
length the owner has put to the word escape, his word for another purpose, taken here as the bound. His measure of
the harm is length without ground under the track ('about 0.4 mm per via end is unavoidable', REV_B_LOG.md 175 - 176):
that is HR-SI-02, which bounds an escape without help (1.4 mm for a net with one such pad, 0.9 mm each for two).

**What it does not allow.** A fast net run on such a layer; anything on an inner layer (no SMD pad stands there: the
owner's Rev B stays named for its four nets on In4, SPI2_MISO's 6.43 mm at the via in the pad of U503 pin 4 among
them); a way from a through-hole pad; a way with a branch; a way that ends on a second pad without a via; a way
longer than 2.0 mm. The same reading without a bound is not ruled.

**Which boards.** Every board, by the rule's own condition. Where the judge's set of ground planes is empty the gate
does not apply HR-SI-01 at all (video_4layer, foc_g431): there the reading binds the ENGINE's own layer plan, which
closes such a layer to fast nets by the same sentence. K-504's 39 published boards read what they read under it
(none holds such a way; the reading only takes copper out of a count); the designers' boards keep their verdicts
(public_motormonster 15 nets, the H743 four).

**When and by whom.** The gate first: `rule_si_01` and one function that says what such a way is, shared by the gate
and by the engine's own call (K-519, CHECKER-V, tests red first); `knowledge/hard_rules.yaml` and its frozen copy
(the coordinator, CHECKER-B); then the engine's candidate behind the switch L-764 (B-370: BUILDER-A's plan, rules and
search, BUILDER-C's via site where the run places) - in one batch. Worth at the most 51 connections and 7.8 points on
three rows (+0.20 on the mean); not measured: no engine has laid an escape. Reported to the owner as a ruling of the
coordinator that is his to overrule.
