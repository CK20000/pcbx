# Escape and fan-out under IC bodies - how others solve it, what pcbx v2 borrows (B-002, serves F3)

## 1. The problem in pcbx's words

For ICs, routing starts at the pins and goes INTO the area under the body, then a via there, so a path to any plane is
guaranteed. Per package it must be decided with numbers where that fits (QFP, SOIC, TSSOP by the room between the pad
rows; a QFN's thermal pad and a BGA need their own handling). The vias it makes are what F2 shapes its regions from
and what F1's area proof calls first. Serves F3-1 (B-301 decision table), F3-2 (B-302 stub and via), F3-3 (B-303).

## 2. Methods found

| Method | Where it comes from | What it does | What it costs | Source |
|---|---|---|---|---|
| 1 Fanout rule per package class | commercial (Altium) | a rule table picks, by package class (BGA, LCC, SOIC, small parts under 5 pins, default), a STYLE (inline rows, staggered rows, BGA, under pads) and a DIRECTION (in only, out only, in then out, out then in, alternating in and out); the fan-out (pad, short track, via) is made before routing | a table and a pattern generator | Altium "Fanout Control" |
| 2 Create Fanout | commercial (Allegro, OrCAD X) | linear fan-out inward, outward or in/out for leaded parts; radial by quadrant for BGAs; via in pad; parameters pin-to-via spacing and minimum channel space | as row 1 | Cadence how-to pages |
| 3 BGA fan-out patterns | commercial practice (Pfeil, Mentor; AMD UG1099) | dog-bone vias in four quadrants keep straight channels through the via field; tracks between two pads or vias = floor((pitch - pad - clearance) / (width + clearance)) | a pattern | Pfeil 2008; UG1099 |
| 4 Network-flow escape routing | PCB research (Yan and Wong; Wu and Wong) | the pin array as tiles with a centre node and four side nodes; orthogonal and diagonal capacity on the edges; max-flow from the pins to the boundary = the number of pins that can escape: all escaped, or a proof that they cannot; staggered arrays, ordered escape (SAT, multi-commodity flow), B-Escape for two facing arrays | a graph builder and a flow solver; exact for uniform grids of equal pins | DAC 2009, TCAD 2012, ASP-DAC 2013 |
| 5 Pin access oracle (PAO) | chip detailed routing (TritonRoute, OpenROAD) | (1) per pin of each UNIQUE cell: candidate access points, each via checked by the DRC engine; (2) per cell: one access point per pin chosen by dynamic programming over the pins in order - cost of a point plus the compatibility of neighbouring pins' vias; (3) per row of cells: patterns of neighbouring cells chosen by a second dynamic programme | ISPD-2018 suite: 0 failed pins where the router before it failed up to 7816; 790 000 pins in under a minute | Kahng, Wang, Xu, DAC 2020 |
| 6 `qfn_fanout` of KiCadRoutingTools | open-source KiCad router | `stub`: straight out, then a 45-degree fan. `underpad`: a through via "just past each pad", neighbours STAGGERED along the escape axis (0.45 mm vias on 0.5 mm pitch with centres 0.56 mm apart); a ladder of signed offsets, inward first when via-in-pad is allowed; greedy per edge, retried under other stagger orders, the order that escapes most is kept; every via and stub checked against all foreign copper; each dropped pad named with the first test it failed | rotation by working in the footprint's own frame; an exposed pad is never via-dropped unless asked | `py_router/qfn_fanout/README.md` |
| 7 `bga_fanout` of KiCadRoutingTools | open-source KiCad router | channel escape with layer assignment; an "underpad" engine for full arrays; plane balls dropped to vias or served by the pour; the via sized to the pitch | - | `py_router/bga_fanout/README.md` |
| 8 Decoupling and package guidance | EMC research, vendors | planes under 0.25 mm apart: vias at the pads, no trace, the place of the capacitor is not critical; over 0.5 mm apart: at the pin of the farther plane; a via is never shared by parts on opposite sides; a trace costs about 1 nH per 2.5 mm, a via about 1 nH. QFN: thermal vias 0.3 mm drill at 1.0 to 1.2 mm pitch in the exposed pad, tented or filled against solder wicking; 0.25 mm at least between the exposed pad's land and the perimeter lands | rules, not a method | Hubing 2005; AMD UG583; TI SLOA122; ST AN6533; NXP AN4388 |
| 9 The escape check of pcbx v1 | pcbx v1 | per end pad: its island on its layer, the nearest legal via site within 1.6 mm, an escape lane; exact fields (`pcbx/escape.py`). L-703 (the controller's fan-out before its own capacitors) was judged and taken back | exists; it checks, it does not reserve | `pcbx/escape.py`, `docs/IMPROVEMENTS.md` |
| 10 The owner's H743 | the owner's own board | measured for this file: under the LQFP-100 (0.5 mm pitch, 13.75 mm free square inside the pad rows) stand 125 vias, 102 on the MCU's own nets; 23 of the 45 power and ground vias there stand 0.3 to 1.5 mm behind the inner pad ends; 7 of its 16 supply pins have a via of their net within 1.4 mm of the pad centre | lessons: "via sites first - they are the scarce thing, tracks are not"; "write down the pin order at both ends before drawing"; 24 of 61 open connections had an end boxed in with no via site | `boards/h743_fc`; `ROUTING_LESSONS.md` 1, 2, 7 |

No paper was found on the INWARD fan-out of perimeter-leaded packages itself: it lives in the commercial rule tables
(rows 1, 2), in vendor layout notes (row 8) and on boards like the owner's (row 10). The exact methods come from
neighbours: flow for arrays (row 4), ordered choice of access points for rows of pins (row 5).

## 3. The ONE chosen, and why

**Ordered access points under the body** - the decision of rows 1 and 2 computed from the footprint instead of read
from a class table, the staggering of row 6, the choice by dynamic programming of row 5, the formula of row 3.

*F3-1, the decision per package* - from the footprint's own pads in its own frame (any rotation, either side). With
pitch p, pad width b, via diameter d and clearance c, stub width w (all from the parameter registry, with reasons):

| Number | Formula | LQFP, p 0.5, b 0.3, d 0.45, c 0.1, w 0.15 |
|---|---|---|
| via rows needed, k | ceil((d + c) / p) - two vias of one row are k pitches apart | 2 |
| a stub passes between its neighbours' vias | p >= c + (w + d) / 2 - else a smaller via from the fab's ladder, or no fit | 0.5 >= 0.4: yes |
| depth between two rows, t | sqrt(max(0, (d + c)^2 - p^2)) | 0.23 mm |
| setback of the first row from the pad's inner end, e | sqrt(max(0, (d/2 + c)^2 - (p - b/2)^2)), and d/2 + the fab's pad-to-via web where via-in-pad is not allowed | 0, or 0.33 mm with a 0.1 web |
| depth of the via band, B | e + (k - 1) t + d/2 | 0.45 to 0.78 mm |
| it fits a two-row package | free width between the rows >= 2 B + c | - |
| it fits beside an exposed pad | (free width - pad) / 2 >= B + c - else the QFN handling below | - |
| tracks left between two vias of a row (inner layers) | floor((k p - d - c) / (w + c)) | 1 |

  The table says per footprint: fits inward (rows, band, sites per side, channels left), fits with via-in-pad only,
  or does not fit - with these numbers. LQFP-100 on the H743: band 0.78 mm of a 13.75 mm square - it fits, as built.
- *QFN and other exposed pads:* the room between the perimeter lands and the pad is 0.25 to 0.4 mm - no via fits.
  Ground pins run straight into a ground exposed pad, whose own via array is the way to the plane (count from
  the pad's current and the vendor's pitch; open vias in paste only when the board's fab profile says filled or
  tented); supply and signal pins escape outward (v1), or staggered in their own pads where the profile allows
  via-in-pad (the H743's does).
- *BGA:* a dog-bone via between four balls fits when p / sqrt(2) >= d/2 + ball land / 2 + c (0.8 mm pitch: yes with
  0.45 mm; 0.5 mm pitch: only via-in-pad). Supply and ground balls get it first; the two outer rows leave on the
  surface; the quadrant pattern of row 3 keeps the channels. The balls' tracks are the router's.

*F3-2, the fan-out itself* - for each IC, side by side:
1. *Access points.* For each pin in scope a short ladder of via sites on its own inward axis (row 1, row 2, ...; in
   the pad where allowed), each tested exactly: the via against all foreign copper and holes on EVERY layer (it is a
   through via: parts on the other side, tracks on inner layers), the stub on the pin's layer, rule areas, the edge.
2. *Supply pins ask F2 first.* A site of a supply pin is valid only where the rail's region reaches it (F2's reach
   on the region layer; D-017: on pcbx's own placements every via that needs a rail is set where its region is).
   A ground site is valid where the ground plane's fill is.
3. *One site per pin, in order.* Along a side the pins keep their order, so stubs cannot cross (the owner's
   pin-order lesson); a dynamic programme over the pins picks the sites: least stub length and depth, neighbours'
   vias compatible (clearance, hole to hole), the channels of the table kept open. Exact for this model, and cheap:
   at most a few hundred pins times a handful of sites.
4. *Neighbours.* Two ICs or an IC and a bottom-side capacitor that share room are settled by a second pass over
   the instances in a fixed order (row 5, step 3); a decoupling capacitor on the other side takes the pin's via
   beside its own pad - the shortest loop of row 8 - but two parts on opposite sides never share one via.
5. *What it returns:* stubs, vias, the via sites left free (reserved for F1's channels), and for every pin not
   served the first test each of its sites failed. Such a pin goes to v1's outward escape; then to the nudge (F5).

Scope and order: supply and ground pins always (the acceptance of F3-2); signal pins when the area proof or the
router asks for a layer change and the outward side is closed; pairs and fast nets stay on the surface unless they
must change layer (a via is a stub and a reference change, HR-SI rules of v1).

Why this one, by the numbers. The two commercial tools decide per package class and direction (rows 1, 2) - the
owner asks exactly that, but "from calculation": the table above is that calculation. Staggered rows are measured to
work at 0.4 to 0.5 mm pitch with 0.45 mm vias (row 6), and the owner's own board holds 125 vias under one LQFP
(row 10). The ordered choice is the method with the strongest result found - zero failed pins on a suite where
the plain router failed thousands (row 5) - and for one row of pins it is exact and tiny. The flow model (row 4) is
exact for uniform ball arrays, not for a row of leads with a free rectangle behind it; it stays the fallback
for a BGA whose pattern fails (cynthion's). Row 6's greedy with retries is what the dynamic programme replaces.

Fallback. Where the table says "does not fit" or a pin finds no site: v1's escape outward with its via site
(`pcbx.escape`), reported per pin; with the switch off, v1 unchanged.

## 4. What does not fit a PCB - and how the method is bent to it

- **A through via blocks every layer.** Chip pin access and the flow papers have a via stack per layer pair; here a
  via under the body takes the same room on all layers and on the other side. So every site is tested on all
  layers at once (v1's `Fields.via_ok`), and the table reports the channels the via rows leave for inner-layer tracks.
- **Parts of every shape, both sides.** Cells of a chip are rows of equal height; packages are not. The method
  works on the pads' own geometry (rows found from the pads, any rotation), per placed instance; passives and
  connectors under or beside the body are simply foreign copper in the exact test.
- **Exposed pads and solder.** An open via in a paste area wicks solder: no via in a pad unless the board's
  manufacturing profile allows it (`manufacturing.via_in_pad`, IPC-4761 type VII), and none in an exposed pad's
  paste windows otherwise; thermal via arrays follow the vendor's pitch.
- **High currents.** A supply pin's stub is sized for the pad's own current and the number of vias for the via's
  current (`pcbx/rules/ipc2152.py: via_current_a`); a power tab is its own plane connection.
- **Through-hole pins need no fan-out:** the pin is the via. They are terminals of F2 as they stand.
- **Fast nets and keep-outs.** No via inside a rule area (the IMU keep-out of the H743), no inward via on a
  differential pair unless asked; a crystal's pins stay on the surface.
- **Uniform-grid assumptions of the flow model** (equal pins, equal clearances) fail on mixed parts - the reason it
  is kept for ball arrays only.
- **IPC and fab rules** (annular ring, hole to hole, hole to copper, edge) stay pcbx's own (`pcbx/designrules.py`,
  `knowledge/hard_rules.yaml`): the fan-out asks them, it never loosens one to place a via.

## 5. Sources

- Altium, "Fanout Control" routing rule (styles, directions, the five default rules by package class).
- Cadence, "How to create fanouts in OrCAD X Presto" (EMA) and the Allegro routing guide's Create Fanout (linear in,
  out, in/out; radial; via in pad; pin-via spacing; minimum channel space) - summaries read.
- C. Pfeil, "BGA Breakouts and Routing", Mentor Graphics, 2nd ed.; "Fanout patterns, parts 1 to 4", PCD&F 2008;
  AMD UG1099 "Recommended design rules and strategies for BGA devices" (found by BUILDER-A, a001_q22).
- T. Yan, M. D. F. Wong, "A correct network flow model for escape routing", DAC 2009; "Correctly modeling the diagonal
  capacity in escape routing", IEEE TCAD 31(2), 2012, doi:10.1109/TCAD.2011.2169258; P.-C. Wu, M. D. F. Wong, "Network
  flow modeling for escape routing on staggered pin arrays", ASP-DAC 2013; T. Yan, M. D. F. Wong, "Recent research
  development in PCB layout", ICCAD 2010 (summaries; BUILDER-A's a001_q06).
- A. B. Kahng, L. Wang, B. Xu, "The Tao of PAO: anatomy of a pin access oracle for detailed routing", DAC 2020;
  TritonRoute in OpenROAD, `src/drt/src/pa/` (summary read; the code not read).
- KiCadRoutingTools: https://github.com/drandyhaas/KiCadRoutingTools - `py_router/qfn_fanout/README.md` (read in
  full), `py_router/bga_fanout/README.md` (features and escape methods read); the code not read.
- T. Hubing et al., "Effective strategies for choosing and locating printed circuit board decoupling capacitors",
  IEEE EMC 2005; AMD UG583 "Capacitor mounting inductance" (found by BUILDER-A, a002_q03, a002_q17).
- TI SLOA122 "QFN layout guidelines"; ST AN6533 "Assembly guidelines for QFN and SON packages"; NXP AN4388 "Quad flat
  package"; Silicon Labs AN203 (summaries read).
- `sources/FC/H743_FC/ROUTING_LESSONS.md` (all); `boards/h743_fc/H743_FC.kicad_pcb` (U101 and the vias under it,
  measured for this file); `pcbx/escape.py` (module text).

## 6. Licences

- KiCadRoutingTools: MIT, (c) 2026 drandyhaas (LICENSE read 2026-12-07). Ideas only; no code copied.
- OpenROAD / TritonRoute: BSD-3-Clause. The idea of the pin access oracle is used; no code copied.
- Altium's and Cadence's rules are documented product behaviour: the idea of a decision per package and direction is
  used; pcbx computes its own numbers. No patented method is used knowingly; none was found for inward fan-out.
- The papers and vendor notes: ideas and published design rules only.

## 7. THE CHOICE, in five lines

1. F3 decides per footprint by calculation (rows needed, depth between rows, setback, via band against the free
   room under the body, channels left): fits inward / only with via-in-pad / does not fit - a table with its numbers.
2. The fan-out is **ordered access points under the body**: per pin a ladder of via sites on its inward axis, each
   tested exactly on every layer; one site per pin chosen by a dynamic programme that keeps the pin order (no
   crossing) and the neighbours' clearance; supply pins take only sites that F2's region of their rail reaches.
3. QFN: ground pins into the exposed pad and its via array, the others outward or in-pad by the fab profile; BGA:
   dog-bone where p / sqrt(2) >= d/2 + land/2 + c, supply and ground balls first; else reported per pin.
4. Days: B-301 (the table as data, unit tests for QFP, SOIC, TSSOP, QFN with pad, BGA) day 1-2; B-302 day 3 (its
   via-site primitive earlier where F2 needs it); B-303 day 3; switch `V2-FANOUT-INWARD`; v1's escape as fallback.
5. Measured by: every supply and ground pin of the ICs in scope has stub and via inside the body outline, KiCad
   reports 0 unconnected on those nets and no DRC error; 100 % of pins escaped on the scenes; h743_fc.route and
   esc_rev1.route at or above the floor with the switch on.
