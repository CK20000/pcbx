# Power regions and power distribution - how others solve it, what pcbx v2 borrows (B-001, serves F2)

## 1. The problem in pcbx's words

After the batch placement and the fan-out every rail has its vias on the board. On the layers the plan gives to power
regions, copper of the right rail must lie under every via that needs it; each rail's copper is ONE piece and every way
through it carries its current (IPC-2152, inner layer: the neck counts). When vias move, the copper follows them.
Serves F2-1 (B-201: which layers, which rail where), F2-2 (B-202: regions from the vias), F2-3 (B-203: one piece, necks).

## 2. Methods found

| Method | Where it comes from | What it does | What it costs | Source |
|---|---|---|---|---|
| 1 Skeleton, then grow | commercial PCB tool (Mentor Graphics), patented 2003 | a "wireframe" per voltage from the supply to its loads; crossings between wireframes removed by reconnecting; every segment sized for the current through it; then widened until the layer is full | the base idea of rows 2, 3, 4 and 10 | US 7,124,390 B2 |
| 2 kicad-splitplane 0.8 | open-source KiCad plugin (ETH Zurich) | seeds = the nets' vias and through-hole pads on the layer, every other via, pad and hole an obstacle with its real size; per net a tree of 45-degree paths (Prim with Dijkstra, the middle of free space preferred, up to 24 orders of the nets tried); every other cell goes to the nearest SPINE measured around obstacles - a Voronoi diagram of the spines, not of the vias, so a region grown from one connected spine is connected; on warnings a second growth "width first" | typical board 9 s, nine in ten within 45 s (122 real boards). Joins 95.6 % of the supply vias (the designers' own copper on the same boards: 84 %). Boards with a known split: 99.3 % solved with 3x the minimum width of room, 93.7 % with 2x | README, `docs/split-plane-problem.md` |
| 3 KiCadRoutingTools "spine split" (`route_planes.py`) | open-source KiCad router | MST of each net's points; each edge routed as "the middle of a plane neck": it keeps via radius + zone clearance + half the zone's minimum width from foreign vias (a hard margin, no cost); Voronoi of points and spine samples; a net keeps its share only inside its REACH (an octagon round each cluster, a 3 mm corridor along each spine); one net is the background sheet; a raster model of KiCad's fill; resistance and current per zone printed; islands repaired later (flood fill, Kruskal, A*) | one step of a 130-module router; runs BEFORE fan-out and routing ("pours first") | `docs/route-plane.md` |
| 4 Balanced IR drop by negotiation (OpenPlane) | chip-package research (CUHK) | skeleton source -> drains (BFS); flood fill, first come first served; unit-resistor network solved by Gauss-Seidel; boundary cells move from the net with the lowest drop to the one with the highest; skeletons stay fixed, so every net stays connected | minutes for a 70 x 70 grid with 4 nets, under 5000 s on the paper's industrial cases; knows no minimum width | Liang et al., IEEE TCAD 45(1), 2026; repository |
| 5 SPROUT | board-level PDN research (Rochester, Qualcomm) | free space as a graph of tiles; seed = a Dijkstra path source -> load; then the nodes that carry the most current (nodal analysis) are added until an area budget is used; refinement moves metal from quiet zones to hot spots; other rails are taken out of the free space | six rails in 11 minutes; optimises impedance of few-terminal rails, not the coverage of many vias | Bairamkulov et al., DAC 2021, TCAD 2022 |
| 6 Voronoi planes on redistribution layers | 3D-IC package research | Voronoi cells of the power/ground sites in the white space, signal routing as blockage, redundant vias chosen with it | only the abstract was read | Lin et al., DAC 2024 |
| 7 Genetic search round a classifier (GOMLP) | Cadence and CMU | a partition with as few islands per net as possible, found by a genetic search round a perceptron; its BASELINE is skeleton-then-grow | training data and search time; pins are points: no width, gap, obstacle | Liao et al., arXiv 2210.16314 |
| 8 Reinforcement learning | research | MST start, A* refinement by a learned policy towards a target DC resistance | training; not deterministic | Manoharan et al., EMC+SIPI 2025 |
| 9 Negotiated congestion (PathFinder) between rails | FPGA routing | rails bid for cells; the price of a shared cell rises each round | TRIED by the owner on the H743: 16 rail pairs still clashing after 40 rounds - the rails cross, one layer cannot hold all of them | `sources/FC/H743_FC/LAYOUT_NOTES.md:139` |
| 10 The owner's H743 method: grid region-growing with rip-up local search | the owner's own board, the model of F2 | grid 0.1 mm; per rail a minimum-width tree over its vias (Prim/Dijkstra on the free-distance field), extended to missed vias with branch rip-up; each branch widened to twice the IPC width of its current; contested space split by a weighted Voronoi rule with a 0.2 mm gap; outlines smoothed; six zones with priorities; fitness = current-weighted drop (resistor grid) + area + foreign vias punched + uncovered vias | 68 of 84 power vias inside (54 of 81 before), every rail one piece, rail copper 42 % of the layer (67 % before); two necks under the rule remain | `LAYOUT_NOTES.md:132-181`; `boards/h743_fc` |
| 11 Dynamic shapes, split planes | commercial (Allegro, Altium, Xpedition) | the DESIGNER draws the boundary or the split line; the tool voids round foreign objects, re-pours when something moves, removes islands; current and drop are checked afterwards by a PDN analysis | no shape from the vias (Allegro's package tool has a "Power Delivery Generator" that makes planes from pin and via clusters inside drawn boundaries) | Cadence and Altium documentation |
| 12 Current-driven routing | analog IC layout (Lienig, Jerke; Adler, Barke) | terminal currents are carried through the tree by Kirchhoff's law: every segment gets the width ITS current needs; the tree is chosen by current x distance, not by length alone | a tree walk | ASP-DAC 2002 and 2003, DATE 2000 |
| 13 Cut conditions of single-layer routing | VLSI theory (river routing) | for a FIXED topology a single-layer routing with widths exists exactly when, across every cut between two features, the wires forced through it fit side by side; an overfull cut is the proof that it cannot be done | exact only with the topology given; with a free topology the problem is believed NP-hard, and without widths it is always solvable | Cole-Siegel 1984, Leiserson-Maley 1985, Maley 1987 (after `split-plane-problem.md`) |
| 14 `plan_region` of pcbx v1 | pcbx v1 | a supply region drawn as ONE trunk corridor (1.6 to 4.0 mm wide) on the plan's power layer; `Pours` estimates KiCad's fill, `Squeeze` guards a pad's way through it | exists; a trunk for one rail, not a shape from the vias | `pcbx/route/power.py` |

What the designer's board shows (measured on `boards/h743_fc/H743_FC.kicad_pcb`): In3.Cu carries exactly six rail zones
(`L4_*`, priorities 1 to 6), each a tree of corridors through its vias: mean width 0.67 mm (3V3_MCU, 0.5 A), 0.87 mm
(5V_SYS, 0.8 A), 2.0 to 2.1 mm (10V_RAW, 10V_VTX at 1.2 A; 5V_BEC at 3 A), 2.6 mm (VBAT_PAD, 3 A); 3V3_A and EXT_5V stay
tracks. Three facts of `split-plane-problem.md` decide the form of the method: (i) with zero width a split ALWAYS exists,
for any number of nets and any order - every failure is a passage too narrow for what must go through it; (ii) on 5200
boards with a known split the skeleton step never failed - all 631 failures of version 0.6 came afterwards, from the
way the room was divided ("width is checked at the end, not guaranteed by construction"); keeping a corridor of the
minimum width round every skeleton BEFORE the rest is shared raised the planted boards from 85.4 % to 95.5 %;
(iii) on real boards neither tool nor designer reaches every via at full width (designers join 84 % through the plane
and the rest by tracks) - so the vias have to be put where a region can reach them. In pcbx they are: F3 chooses them.

## 3. The ONE chosen, and why

**Skeleton first, width first, KiCad fills** - rows 1, 2 and 10 in one, with the widths of row 12 and the proof of row 13.

1. *Terminals.* For each rail on a region layer: the vias and through-hole pads that need it, each with its current
   (`pcbx.rules.pad_amps`, the regulator's output as the source), handed over by the fan-out (F3) or read from the board.
2. *Skeleton with its widths.* Per rail a tree over its terminals on pcbx's own exact clearance field
   (`pcbx.route.grid.Fields`): Prim with Dijkstra, as the owner did. A cell is passable for a branch only where a
   corridor of the branch's width fits (free distance >= half the width + the zone clearance): the neck is guaranteed
   by construction, never found afterwards. The width of a branch is the IPC-2152 inner-layer width (`pcbx.rules`)
   of the current that flows through THAT branch (Kirchhoff on the tree, row 12) - a branch to one 50 mA pin is thin,
   the trunk from the regulator carries the sum. Rails are routed hardest first (current x terminals); with four
   rails or fewer every order is tried (24 at most, row 2) and the one with the fewest unreached terminals, then the
   shortest trees, is kept - a fixed, repeatable choice.
3. *Growth.* Every rail keeps its corridors and a disc round each terminal; the free cells inside its REACH (the
   corridor widened by a factor from the parameter registry - the owner used 2 - not the whole layer, row 3 and 10)
   go to the nearest skeleton, measured around obstacles and weighted by current; rails keep the zone clearance
   between them. No cell changes hands if that would cut a corridor.
4. *Zones, fill, judgement.* One KiCad zone per rail and layer (an outline without holes, smaller zones with the
   higher priority), filled by KiCad itself; on the FILL the judge's own measures decide (`pcbx.checker`: connected
   groups, `measured_necks` against `required_width`), and KiCad's DRC.
5. *Moving with the vias.* The region is a function of (terminals, obstacles, rules). When a via moves, comes or
   goes, only the branches it touches are ripped up and joined again by one Prim step (the owner's local search),
   then steps 3 and 4 run for the rails that changed.
6. *A terminal that cannot be reached* is reported with the cut that stops it - between which two features, how
   many mm there are and how many the rails that must pass need (row 13) - and with the nearest place where it
   could be reached: the hand-over to the fan-out's choice of site, to the nudge (F5), or to a track on another layer.
7. *F2-1, the layers.* A rail gets a region when its current or its number of sinks asks for one (else it stays a
   track, as 3V3_A on the H743); rails whose trees must cross (their terminals interleave) cannot share a layer:
   they are spread over the plan's region layers by colouring that conflict graph, the reason written per rail.

Why this one, by the numbers. It is the only family measured on real boards: 95.6 % of supply vias joined in a
typical 9 s (row 2), 68 of 84 on the owner's board (row 10); its known weakness - width divided afterwards - is
measured and mended by "width first" (85.4 -> 95.5 %), which step 2 builds in from the start. Rows 4 and 5 optimise
a voltage drop that F2 does not ask for, take 11 minutes to 5000 s and know no minimum width; rows 7 and 8 need
training and are not repeatable; row 9 failed on the very board that is the model; row 11 needs a designer's line.
From row 4 pcbx keeps one idea (the skeleton stays with its net, room goes first to the net that needs it) and from
row 3 two (the spine as the middle of a neck, the reach). The drop per rail (a resistor grid, as in the owner's
fitness) is reported, not optimised.

Fallback. A rail whose tree cannot be closed on its layer: its unreached terminals go to a second region layer when
the plan has one; else v1's trunk and stubs (`plan_region`, tracks on signal layers - what the designers do for
16 % of their vias), each reported with its cut. If the step as a whole fails on a board, v1's behaviour stays.

## 4. What does not fit a PCB - and how the method is bent to it

- **Through vias of every other net punch the region layer.** Package and chip papers know pins as points on a free
  grid. Here every foreign via is a hole of via radius + clearance in the copper: the skeleton's corridors are routed
  in the exact field that already holds them (and pads of through-hole parts, mounting holes with their keep-out,
  cut-outs, the edge clearance, rule areas), so "swiss cheese" narrows a corridor only where the field says it fits.
- **The source is not "the first cell".** OpenPlane takes the first pad of a net as its source. On a board the
  source is the regulator's or connector's via, the sinks are IC supply pins with their own currents: pcbx's
  `currents.yaml` and `pad_amps` give both, so branch currents are real.
- **High currents, IPC rules.** kicad-splitplane and KiCadRoutingTools size by the IPC-2221 fit (the latter's
  document says itself that it under-credits inner layers about 2x against IPC-2152). pcbx keeps its own rule engine
  (IPC-2152 with the plane factors, `pcbx/rules`); a short neck is judged as v1's judge does (HR-PWR-01).
- **KiCad's fill is the copper, not the outline.** Minimum thickness removes slivers, island removal removes unfed
  pieces, thermal reliefs can starve a through-hole pad, equal priorities of overlapping zones are a DRC error
  (ROUTING_LESSONS no. 9): one zone per rail and layer, own priorities, vias connected solid, and every claim is
  measured on the fill KiCad made (hidden, through `pcbx.kicad`).
- **Few layers; the region layer is also a reference.** A full partition (row 2) gives the neighbour signal layer
  the most reference copper, corridors (row 10) the least. v1's layer plan already closes the neighbour of a region
  layer for fast nets (`signal_no_fast`, HR-SI-01), so F2 grows to the reach and leaves the rest free - free copper
  is also what later vias need. Where a fast net must cross, the gap is reported to F4 and the judge.
- **Parts of every shape on both sides.** The terminals come from where parts were placed; a region under a
  switch node or an antenna keep-out is a rule area in the field, not a special case.
- **A layer change costs a via site**, the scarce thing on dense boards (ROUTING_LESSONS, section 1 and 7): regions
  are grown before signal routing, and a region never claims a cell inside the area F1 reserves for channels and
  via sites (section B of `swarm/INTERFACES.md`).

## 5. Sources

- `sources/FC/H743_FC/LAYOUT_NOTES.md` lines 132-181 (the owner's method and its figures), `ROUTING_LESSONS.md` (all);
  `boards/h743_fc/H743_FC.kicad_pcb` (zones and vias of In3.Cu, measured for this file).
- kicad-splitplane: https://github.com/atuzlak/kicad-splitplane - README and `docs/split-plane-problem.md` read in
  full (formal statement, prior work, benchmark of 8200 generated and 122 real boards); the code not read.
- KiCadRoutingTools: https://github.com/drandyhaas/KiCadRoutingTools - `docs/route-plane.md` (multi-net layers,
  resistance analysis, repair), README; the code not read.
- OpenPlane: https://github.com/syliang1999/OpenPlane (README read); S. Liang, Z. Zhuang, K.-Y. Chao, B. Yu, T.-Y. Ho,
  "Multilayer package power/ground planes synthesis with balanced DC IR drops", IEEE TCAD 45(1), 453-465, 2026,
  doi:10.1109/TCAD.2025.3577971 (summary read).
- R. Bairamkulov, A. Roy, M. Nagarajan, V. Srinivas, E. G. Friedman, "SPROUT - smart power routing tool for
  board-level exploration and prototyping", DAC 2021, doi:10.1109/DAC18074.2021.9586128; TCAD 2022,
  doi:10.1109/TCAD.2021.3101411 (summaries read).
- C.-W. Lin et al., "Voronoi diagram-based multiple power plane generation on redistribution layers in 3D ICs",
  DAC 2024, doi:10.1145/3649329.3657315 (abstract). H. Liao et al., arXiv:2210.16314, 2022 (summary).
- D. J. Smith, E. F. Smith (Mentor Graphics), US patent 7,124,390 B2, "Generating a split power plane of a multi-layer
  printed circuit board", filed 2003-07-25, granted 2006-10-17 (summary and status read).
- J. Lienig, G. Jerke, "Current-driven wire planning for electromigration avoidance in analog circuits", ASP-DAC
  2003; T. Adler, E. Barke, "Single step current driven routing of multiterminal signal nets", DATE 2000 (summaries).
- Cut conditions: R. Cole, A. Siegel, FOCS 1984; C. Leiserson, F. M. Maley, STOC 1985; F. M. Maley, PhD thesis MIT 1987
  (as cited and explained in `split-plane-problem.md`; not read themselves).
- Cadence: "Creating and managing copper shapes" (dynamic shapes), island removal; Altium: "Internal power and split
  planes" (vendor pages, summaries read).

## 6. Licences

- kicad-splitplane: MIT, (c) 2026 Aleksandar Tuzlak. KiCadRoutingTools: MIT, (c) 2026 drandyhaas. OpenPlane: MIT,
  (c) 2026 Siyuan Liang. Each LICENSE file was read on 2026-12-07. No code of them is copied: pcbx has its own grid,
  fields, search and fill estimate, and the method is written anew on them. Should a piece be taken over after all,
  its copyright line and the MIT text go with it into `pcbx/power/` and into the NOTICE of the release.
- US 7,124,390 B2 (Mentor Graphics): a PATENTED method - wireframes, sizing by current, widening. Filed 2003-07-25;
  the search reports it expired (20 years from filing). pcbx copies no code of that tool.
- KiCad (GPL-3): only run as a program (`kicad-cli`, its Python in a process of its own) to fill and to judge.
- The papers of rows 4 to 8, 12 and 13: ideas only.

## 7. THE CHOICE, in five lines

1. F2 is built as **skeleton first, width first, KiCad fills**: per rail a tree over the vias that need it (Prim with
   Dijkstra on pcbx's exact clearance field), each branch passable only where the IPC-2152 width of ITS current fits.
2. Each rail keeps its corridors, grows only inside its reach, and becomes ONE KiCad zone per layer; KiCad's fill,
   KiCad's DRC and the judge's neck measure decide - never pcbx's own polygons alone.
3. The regions follow the vias: a moved via re-grows only the branches it touches; a via that cannot be reached is
   reported with the cut that stops it (mm there, mm needed) and the nearest reachable place - for F3's sites and F5.
4. Days: B-201 (layers and rails, conflict colouring, reasons) day 1; B-202 (regions from the vias, re-shaped on a
   move) and B-203 (one piece, necks) day 2; switch `V2-POWER-REGIONS`; v1's trunk stays as the fallback.
5. Measured by: strip the power zones of h743_fc, esc_rev1 and royalblue54l_feather, keep the vias, build again -
   every via the designer's regions served is in KiCad's fill of its rail, one piece per rail, no neck under the
   IPC-2152 width, no new DRC error, under a minute a board; then the same after a script has moved the vias.
