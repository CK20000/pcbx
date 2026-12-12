# areas_and_routability - areas as blocks with boundary pins, the proof, the last open connections

Task A-001, BUILDER-A, written 2026-12-07 (night 0). Serves F1-1 (area model), F1-3 (the proof), F1-4 (giant IC),
F1-5 (channels and via sites), F1-6 (the whole board) and the diagnosis that F5-1 (the nudge) starts from.
How it was read: 28 questions through the agent's `web_search` (its summary plus the pages it cites); the answers with
their links lie in `work/BUILDER-A/research/raw/a001_*.md`. No paper was read in full; what is said of a source is
what that summary and its cited page say. v1's own knowledge: `docs/REPORT.md`, `docs/IMPROVEMENTS.md`, the code.

## 1. The problem in pcbx's words

An area - a polygon on the board, a layer set, the selected parts - is placed and then PROVEN: every connection
between its parts routed in fact, every outgoing net ended at a reachable exit on its edge, KiCad's DRC and
connectivity agreeing. A proven area is locked as a "giant IC" with pins on its boundary; the board-level job joins
giant ICs pin to pin, through channels and via sites that were reserved inside areas BEFORE their proof. What cannot
be proven is nudged (F5), grown, or reported net by net with its reason. v1 gives no such word: its block loop ends
at about 80 % routed on dense boards, and a block it cannot route is only placed again elsewhere.

## 2. Methods found

| # | Method | Where it comes from | What it does | What it costs | Source |
|---|---|---|---|---|---|
| 1 | Hardened block with an abstract; pins assigned top-down | chip physical design (Cadence Innovus `assignPtnPin`, Synopsys ICC2 `place_pins`, OpenROAD's block flow) | A flat trial global route is cut at the partition boundaries: the crossing points become the block's pins. Each block is then placed and routed alone ("hardened"), written as an abstract (boundary, pin shapes per layer, obstructions) and used above as a fixed macro. | 3-4 days on v1's placer and router; run time = one route per area | S1 S2 S3 S4 |
| 2 | Feedthroughs and channels | chip physical design (channelled against abutted floorplans, `insertPtnFeedthrough`) | A net that has to cross a block gets a reserved way and a pin on both edges inside it BEFORE the block is hardened; a channelled floorplan keeps routing room between blocks. | part of 1 | S1 S5 |
| 3 | Partition pins and contained routing | FPGA (Vivado DFX: Pblock, PartPin, `CONTAIN_ROUTING`; Quartus Logic Lock) | A region keeps all of its routing inside; interface nets end on fixed partition pins; region and rest are implemented apart and checked (`pr_verify`). A region that is too small ends in an error - never in a silent partial result. | the rule of conduct, no code | S6 S7 |
| 4 | Bottom-up rigid macros | open-source PCB (yapnr, for KiCad boards) | Each sub-circuit is placed and routed alone in several trial outlines; the best becomes a rigid macro with its copper; the top level places macros and routes only the nets between them (Freerouting). Its documents: "a partially-routed board is not a board" - an open net fails the build. Nothing guarantees the top level. | AGPL: ideas only | S8 |
| 5 | Rooms | commercial PCB (Altium rooms per schematic sheet, Allegro X AI hard rooms with a component association file, Quilter regions); KiCad 9 rule areas with a placement source (sheet name, component class) | A polygon with a membership rule; the parts are arranged inside it. No routing guarantee anywhere. KiCad 9 stores the membership in the rule area itself; Quilter reads the ECAD tool's own rooms. | the area model: 1 day | S9 S10 S11 S12 |
| 6 | Flow planning, bus planning | commercial PCB (Allegro Interconnect Flow Planning: bundles and flows), PCB research (Kong, Yan, Wong) | The board-level job: bundles are routed globally on a lumped graph, given layers so that every layer stays planar, then improved; the order of escape at a component's boundary is matched to the plan. | idea for F1-4, 1 day | S13 S14 |
| 7 | The cut condition (critical cuts) on a rubber-band sketch | theory (Cole-Siegel, Leiserson-Maley, Maley; Gao et al.), topological routers (SURF, IBM's Hama-Etoh, TopoR, gEDA's toporouter) | On ONE layer with a given topology a design-rule-correct routing exists if and only if no critical cut carries more wire (widths plus clearances) than its length. Tested incrementally on a constrained Delaunay triangulation in O(n^2 log n). | exact on one layer only; as a pre-check 1 day | S15 S16 S17 S18 |
| 8 | Network-flow escape | PCB research (Yan-Wong, Ozdal-Wong, Wu-Wong) | Maximum flow from the pins to the boundary on a tile graph whose edges carry the orthogonal and diagonal gap capacities: the flow is the number of pins that can leave at once, the minimum cut is the bottleneck. | 1 day on v1's capacity fields with `scipy.sparse.csgraph.maximum_flow` | S19 S20 S21 |
| 9 | Demand against capacity before routing | chip design (RUDY, probabilistic maps; trial route / early global route with overflow and hotspot limits), PCB (wiring demand over capacity, tracks per channel) | Per cell border: wire demand against track capacity. A floorplan is taken on only under a limit; over it: padding, blockages, a larger floorplan. v1 has it: `pcbx.congestion` (mm of channel per border and layer, 19 of 19 hand cases) and `pcbx.escape` (one false alarm in twenty). | exists | S22 S23 S24 |
| 10 | Exact routing (SAT, ILP) with a diagnosis | chip design (ROAD; Hougardy-Schurks), FPGA (Nam-Sakallah-Rutenbar) | The routing instance as a SAT or ILP problem: UNSAT proves that no routing exists, a minimal unsatisfiable subset names the nets and rules in conflict. Reported: 90-grid cases under 2 minutes, 40,000 grid points within an hour. | too slow by two orders (see 3.), and a solver pcbx does not ship | S25 S26 |
| 11 | Negotiated congestion; rip-up and reroute; weak and strong modification; push and shove | FPGA (PathFinder), chip design (Mighty, TritonRoute), PCB (Specctra's passes, Freerouting, KiCad's PNS, Situs' "Completion" pass) | Nets may share a resource at first; its price - (base + history) x present - rises pass by pass until every net has its own way. Mighty reroutes the blocking piece (weak) or rips it up (strong). Specctra lets crossings stand in early passes and removes them later; Freerouting raises the rip-up cost per pass. | exists in v1 (`route/ripup.py`, four external routers) - BUILDER-B's field | S27 S28 S29 S30 |
| 12 | Conflict-based search (multi-agent path finding) | robotics and AI; applied to PCB routing in 2025 (Cao, Cai, Xu) | Nets are agents; a conflict of two paths splits the search into two branches with one more constraint each; complete on its graph, exponential in the worst case. Reported better than a commercial router; no code published. | 3+ days, nothing to read | S31 S32 |
| 13 | Capacity mesh | open-source PCB (tscircuit's autorouter, MIT) | The board is cut into mesh nodes with a capacity from size, layers, track and via size; nets are pathed over the mesh, then solved inside each node; the nodes most likely to fail are planned again. | the same idea as 8 and 9 | S33 |
| 14 | Channels kept free in a via field | PCB practice (Pfeil's BGA breakout book, AMD UG1099) | Fan-out vias are set in a pattern (dog-bone by quadrant) that leaves straight channels through the field; tracks between two pads = floor((pitch - pad - clearance) / (width + clearance)). | the rule for F1-5's via sites | S34 |

## 3. The ONE chosen, and why

**Harden - abstract - connect (method 1 with 2 and the conduct of 3), proven in two steps: a flow pre-check (8 on
9's fields), then the real route and KiCad's DRC (the only "yes"); the minimum cut is the report and the nudge's aim.**

The way of one area:

0. **Reservations first** (2, 14): channels and via sites through the area are closed to its own parts and copper
   before anything is placed; they stay free in the proof and are named in the abstract.
1. **The edge budget**: per layer of the area's layer set the boundary is cut into slots of one pitch (width plus
   clearance of the net's class). Nets that leave are counted against the slots - tracks per mm of boundary and
   layer. A net that lives on a plane or a supply region leaves by a via (BUILDER-B's F2, F3) and takes no slot.
2. **Pin assignment** (1; OpenROAD's pin placer does the same on a die edge): every outgoing net gets ONE slot by a
   minimum-cost assignment (`scipy.optimize.linear_sum_assignment`): cost = way from its pad to the slot plus way
   from the slot to where the net goes (the partner area, a fixed part, the board-level plan of F1-4 once it
   exists), the order along a side kept so that two stubs do not cross on a layer.
3. **The pre-check** (8 on 9): maximum flow from the pads of the outgoing nets to their slots, and between the pads
   of every internal net, over v1's capacity fields (mm of channel per cell border and layer; a net costs its width
   plus clearance; via sites as their own resource). A deficit means: not provable as placed. Its minimum cut names
   the neck - which borders, which parts or copper bound it, how many mm are missing - before a second of routing
   is spent. It can only say NO, and say WHY.
4. **The proof**: the internal connections and the exit stubs are routed by pcbx's router confined to the polygon
   (3: contained routing), with negotiated rip-up among the area's own nets (11). Then `pcbx check` on the result:
   no new DRC error (a starved thermal relief counts), every internal connection closed, every stub on its pin.
   Proven means this and nothing less; the CHECKER proves it again from KiCad's own connectivity.
5. **Not proven** - the ladder, PATH FIRST, SPACE SECOND: per open connection the minimum cut on the routed state
   (laid copper is an obstacle) gives the blocking set. (a) rip up the copper in the cut and lay the failed net
   first (Mighty's strong modification); (b) nudge a movable part that bounds the cut by the deficit (F5-1);
   (c) grow the polygon by the deficit on the cut's side; (d) refuse the area and report: net, pins, the cut, what
   blocks, what was tried.
6. **Proven**: parts and copper are locked; the abstract is written (4's LEF abstract in PCB terms): polygon, pins
   (position, layer, net, width class, current), obstruction per layer, free channels and via sites. The board-level
   job (6) sees abstracts only and never reaches inside.

Why this one, by the numbers that decide:

- **Against bottom-up macros (4)**: proving the inside is half of the owner's sentence. yapnr's own documents end a
  build on any open net at the top; a guarantee at the top needs exits where the board job wants them (top-down
  pins) and ways through areas (feedthroughs) - both are in 1 and 2, and both have been daily practice in chip
  design for decades.
- **Against an exact proof (10)**: the strongest word, but by its own numbers 40,000 grid points take up to an hour.
  An area of 30 x 20 mm on two layers on a 0.1 mm grid is 120,000 points, a dense four-layer area more: hours per
  area, and a SAT solver that is not among pcbx's pinned packages. Its IDEA is kept - a failed proof must name the
  conflict: the minimum cut does that on a graph of a few thousand borders (expected: milliseconds; measured in A-103).
- **Against the cut condition as the proof (7)**: exact on one layer with a given topology only; vias and several
  layers break the theorem. It is what the pre-check is: necessary, never sufficient.
- **Against conflict-based search (12)**: no code to read, exponential, 3+ days; pcbx has a router with rip-up and
  four external routers (11), and they are BUILDER-B's.
- **What it guarantees**: an area called proven HAS its copper, DRC-clean, in the file. Nothing is promised from an
  estimate. **What it costs**: A-101 day 1, A-103 day 2, A-104 and A-105 day 3, A-106 day 4 - the plan's days.

**Fallback.** (i) Where no board-level plan exists yet, pins are assigned bottom-up (the nearest free slot toward the
net's partner); when the board job later asks for another slot only the stub is laid again and the area is checked
again - its inside stands. (ii) Should the pre-check raise false alarms (v1's escape check: 1 in 20), it never
refuses an area by itself: it orders the nudges; refusing stays with step 4. (iii) Should contained routing by the
own router fail on a dense area, the same area goes to an external router through v1's backends with the polygon
as a keep-in, and step 4's check judges that copper the same way.

## 4. What does not fit a PCB

- **Shapes and layers.** A chip block is a rectangle on one track grid under six or more routing layers, and the
  top level routes over it. A PCB area is any polygon on 2 to 8 layers whose own pads close the outer layers: "over
  the block" exists only where a channel was reserved (F1-5). Capacity is counted on pcbx's raster of the real
  copper (pads of every shape), not on a regular tile array as the escape papers assume.
- **Through-hole vias and pads close every layer.** A boundary pin on an inner layer costs a via site inside the
  area. Via sites are a resource of their own (v1's H743 lesson: "via-starved, not track-starved"), reserved like
  channels and counted in the pre-check.
- **High currents, wide tracks.** Widths differ tenfold (0.15 mm signal, 3 mm supply by IPC-2152), so capacity is in
  mm of channel and a net's demand is its width plus clearance; with unequal widths the flow's whole-number answer
  is not exact, one more reason why it is a pre-check. A high-current exit is a boundary SEGMENT with a width (or a
  pour's neck), not a point; a net on a plane has no boundary pin at all.
- **Only KiCad says yes.** An FPGA's fabric is exact - a route found is a route. On a board clearances by voltage,
  thermal reliefs, solder mask and edge rules decide; v1's L-703 (fan-out first) gained 13, 8 and 3 connections and
  was taken back for ONE starved pad. So an area's proof includes KiCad's DRC with every type the project counts.
- **IPC rules stay pcbx's own**: widths from currents, clearances, DFM come from `pcbx.rules` and BUILDER-C's
  registry; nothing of a chip flow's rule deck is borrowed.
- **Planarity.** With two signal layers the order of pins along an edge matters as on a chip's single layer; the
  assignment keeps the order per side and layer, and the board plan (6) decides layers so that each stays planar.

## 5. Sources

- S1 Cadence blog, feedthrough insertion and partition pins (`assignPtnPin`, `insertPtnFeedthrough`): https://community.cadence.com/cadence_blogs_8/b/di/posts/advanced-maneuvers-in-feedthrough-insertion-maximizing-routability-while-minimizing-port-creation
- S2 Synopsys IC Compiler II Design Planning User Guide (global-route based `place_pins`): https://studylib.net/doc/28742949/ic-compiler%E2%84%A2-ii-design-planning-user-2021
- S3 OpenROAD: block flow https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/discussions/1614 ; pin placer (slots, Hungarian matching) https://openroad.readthedocs.io/en/latest/main/openroad/ppl/README.html ; macro placement https://openroad.readthedocs.io/en/latest/main/openroad/mpl/README.html
- S4 LEF/DEF 5.8 Language Reference (MACRO: SIZE, PIN, OBS, FEEDTHRU): https://coriolis.lip6.fr/doc/lefdef/lefdefref/lefdefref.pdf
- S5 UPenn ESE 5700 lecture 17, floorplanning: https://rise.engineering.upenn.edu/slides/ese-5700-lec-17/ ; textbook: Kahng, Lienig, Markov, Hu, "VLSI Physical Design: From Graph Partitioning to Timing Closure" (named, not opened)
- S6 AMD Vivado UG909, partition pins: https://docs.amd.com/r/2025.1-English/ug909-vivado-partial-reconfiguration/Partition-Pins ; UG905 floorplan: https://docs.amd.com/r/en-US/ug905-vivado-hierarchical-design/Build-an-Effective-Floorplan
- S7 RapidStream 2.0 (ACM TRETS 2023): https://dl.acm.org/doi/full/10.1145/3593025
- S8 yapnr: https://github.com/Studio-Fug/yapnr ; https://studio-fug.github.io/yapnr/docs/constraints-and-hierarchy.html
- S9 Altium rooms: https://www.altium.com/documentation/altium-designer/pcb/rooms
- S10 Allegro X AI inputs (rooms, association file): https://www.ema-eda.com/ema-resources/product-guide/x-ai/setup-recommended-inputs/
- S11 Quilter placement regions: https://docs.quilter.ai/design-parameters/placement-regions
- S12 KiCad 9 rule areas and the multichannel tool: https://docs.kicad.org/9.0/en/pcbnew/pcbnew.html ; https://dev-docs.kicad.org/en/file-formats/sexpr-pcb/index.html ; https://github.com/KiCad/kicad-source-mirror/blob/c81ed537/pcbnew/tools/multichannel_tool.cpp (the tokens are to be read from a file KiCad 9.0.6 itself saved before A-101 relies on them)
- S13 Allegro flow planning: https://www.ema-eda.com/how-to-page/how-to-plan-routing-on-a-pcb-with-allegro-x/
- S14 Kong, Yan, Wong, "Automatic bus planner for dense PCBs" (DAC 2009): https://dl.acm.org/doi/10.1145/1629911.1630000 ; Kong's thesis: https://hdl.handle.net/2142/18462
- S15 Maley, "Compaction with automatic jog introduction" (MIT 1986): https://hdl.handle.net/1721.1/149639 ; Cole and Siegel (FOCS 1984) and Leiserson and Maley (STOC 1985) named there
- S16 Gao, Jerrum, Kaufmann, Mehlhorn, Ruelling, "On continuous homotopic one layer routing": https://doi.org/10.1145/73393.73433
- S17 Dai, Dayan, Staepelaere, "Topological routing in SURF" (DAC 1991): http://dl.acm.org/doi/10.1145/127601.127622 ; Dai, Kong, Sato, "Routability of a rubber-band sketch": https://doi.org/10.1145/127601.127623
- S18 Hama and Etoh, incremental routability test (ASP-DAC 1997): https://www.cecs.uci.edu/~papers/compendium94-03/papers/1997/aspdac97/pdffiles/09c_4.pdf ; TopoR: https://www.electronics.ru/journal/article/112 ; gEDA toporouter: https://github.com/russdill/pcb/blob/master/src/toporouter.h
- S19 Yan and Wong, "A correct network flow model for escape routing" (DAC 2009): https://dl.acm.org/doi/pdf/10.1145/1629911.1630001 ; TCAD 2012: https://doi.org/10.1109/tcad.2011.2169258
- S20 Ozdal and Wong, simultaneous escape routing and layer assignment: https://doi.org/10.1109/tcad.2005.857376
- S21 Wu and Wong, staggered pin arrays (ASP-DAC 2013): https://doi.org/10.1109/aspdac.2013.6509595
- S22 Spindler and Johannes, RUDY (DATE 2007): https://past.date-conference.com/proceedings-archive/2007/DATE07/PDFFILES/08.7_1.PDF
- S23 Westra, Bartels, Groeneveld, probabilistic congestion (ISPD 2004): https://www.cs.york.ac.uk/rts/docs/SIGDA-Compendium-1994-2004/papers/2004/ispd04/pdffiles/p204.pdf
- S24 Early global route checks, overflow and hotspot: https://pdverse.net/innovus/chapter-10 ; the fixes: https://coursetron.com/vlsi/routing-congestion-in-vlsi
- S25 Park et al., ROAD (ISPD 2019): https://doi.org/10.1145/3299902.3309752 ; TCAD 2020: https://doi.org/10.1109/tcad.2020.2977066
- S26 Nam, Sakallah, Rutenbar, SAT-based FPGA routing: https://users.ece.cmu.edu/~rutenbar/pdf/rutenbar-satisfpga99.pdf ; Hougardy and Schurks 2023: http://www.or.uni-bonn.de/~hougardy/paper/HougardySchurks2023%20Decision-guided%20SAT%20for%20standard%20cell%20routing.pdf
- S27 McMurchie and Ebeling, PathFinder: http://ee.sharif.edu/~asic/References/Physical%20Design%20Papers/pathfinder-TR3.pdf
- S28 Shin and Sangiovanni-Vincentelli, Mighty: https://doi.org/10.1109/tcad.1987.1270336 ; Dees and Karger: https://doi.org/10.1145/800263.809241
- S29 Freerouting, how the autorouter works: https://freerouting.org/freerouting/autorouter-algorithm ; Specctra: https://cdn.hackaday.io/files/1666717130852064/specctra.pdf , http://www.coppercad.com/CDNLive_2005_Specctra_Presentation.pdf
- S30 Altium Situs: https://www.altium.com/documentation/altium-designer/pcb/routing/situs-topological-autorouter
- S31 Sharon et al., conflict-based search: https://sites.ualberta.ca/~nathanst/papers/sharon2015cbsjournal.pdf ; Ma et al., priority-based search: https://arxiv.org/abs/1812.06356
- S32 Cao, Cai, Xu, CBS for PCB routing: https://doi.org/10.1007/s11227-025-07569-0 ; https://doi.org/10.1016/j.vlsi.2025.102533
- S33 tscircuit autorouter: https://github.com/tscircuit/tscircuit-autorouter
- S34 Pfeil, "BGA Breakouts and Routing": https://www.mikrocontroller.net/attachment/408593/BGA_Breakouts_and_Routing.pdf ; AMD UG1099: https://docs.amd.com/r/en-US/ug1099-bga-device-design-rules/Layer-Count-Optimization
- S35 pcbx v1: `docs/REPORT.md` (sections 5, 8), `docs/IMPROVEMENTS.md` (L-703), `pcbx/congestion.py`, `pcbx/escape.py`, `pcbx/place/loop.py`

## 6. Licences

- No code is copied from anywhere. What is borrowed are published ideas, written anew in pcbx (MIT).
- OpenROAD (BSD-3-Clause): the ideas of the block abstract and of slots with a minimum-cost assignment.
- yapnr (AGPL-3.0-or-later), gEDA's toporouter (GPL-2+), Freerouting (GPL-3): not read as code, not copied.
  Freerouting stays what it is in v1: an external program pcbx starts.
- tscircuit autorouter (MIT): not copied; its capacity mesh is the idea pcbx's own `congestion.py` already has.
- Algorithms: maximum flow and the Hungarian method are textbook algorithms, used through SciPy (BSD-3-Clause),
  which is among pcbx's pinned packages. PathFinder (1995), Mighty (1987) and the cut condition (1984-86) are
  published papers; no patent on them was named in what was read.
- Named as patented, NOT used: US 9,201,999 (feedthrough buffers in a chip floorplan) - pcbx reserves copper
  channels on a board and inserts no buffers. Specctra, TopoR, Situs, Allegro, Innovus and ICC2 are closed
  products: only what their public documents describe is used, as ideas.

## 7. THE CHOICE, in five lines

1. BUILD `pcbx/area/`: an area is a soft block that is hardened - reservations (channels, via sites) first, then
   placement, then boundary slots and a minimum-cost pin assignment, then the proof, then lock and abstract.
2. THE PROOF has two steps: a flow pre-check on v1's capacity fields (it can only say no, and its minimum cut says
   why), then the real route confined to the polygon and `pcbx check` (KiCad's DRC and connectivity) - the only yes.
3. NOT PROVEN -> rip up what the cut names, nudge (F5), grow, or the exact report (net, pins, cut, what blocks).
4. THE BOARD is a set of abstracts; the board-level job joins boundary pins through reserved channels only.
5. DAYS AND TESTS: A-101 day 1 (model), A-103 day 2 (proof, with A-501), A-104/A-105 day 3, A-106 day 4; measured
   by the feature test "area proven or not" (the CHECKER's own proof) and routed % of the place rows against the floor.

## 8. ADDENDUM 2026-12-07 (task A-110, D-041): THE BUNDLE ESCAPE - how a row of fine-pitch pins leaves

Why: on the floor 770 of 3,321 open connections end `no path` at a fine-pitch part (539 end_boxed_in, 231
ends_free_no_path); on public_devobordo.place 34 of the 35 open connections end at the RP2040 (QFN-56, 0.4 mm pitch,
track 0.2 mm, clearance 0.2 mm: pitch = track + clearance, NO slack). Measured with the area step of A-106: of 42
exits the one-net-at-a-time router reaches 16 - every bend of a track that leaves first lies in front of its
neighbour's pad. How it was read: five questions through `web_search` (raw: work/BUILDER-A/research/raw/a110_*.md).

What was found
| # | Method | What it does | Use here | Source |
|---|---|---|---|---|
| R1 | River routing (Leiserson and Pinter 1983; Hsu 1983; Mirzaian) | an ORDERED set of nets between two rows of terminals on one layer; routable iff a_(i+t) - b_i >= t and b_(i+t) - a_i >= t; the constructive greedy: wire after wire, each following the contour of the one before | the theory of the bundle: order kept = planar; the stagger rule below is its 45-degree form | S36 |
| R2 | Ordered escape by SAT (Luo and Wong 2008) | exact, also non-monotonic detours; a Boolean variable per pin and slot | too heavy for a row of pins; no SAT solver among pcbx's packages | S37 |
| R3 | B-Escape (Luo, Yan, Ma, Wong, Shibuya 2010) | a net follows the BOUNDARY of what is still routable, the order chosen by tentative routing and the count of trapped pins; 14 of 14 industrial cases where Allegro routes 7 | the fallback where a pattern does not fit (a row with parts in its way) - not built first | S38 |
| R4 | Perimeter pitch expansion (the practice of fan-out tools: Specctra / Allegro fanout, Altium, the open qfn_fanout and WayriCAD plug-ins) | tracks launched STRAIGHT out of the pads, then 45-degree bends that widen the pitch, a via where the pitch has become the via's; staggered reach where the pitch is tight | THE METHOD: constructive, exact, order kept by construction | S39 |
| R5 | Bus planning (Kong, Yan, Wong 2009) | whole buses assigned to layers, routed planar | the board-level sequel (A-104 / A-105 channels), not this task | S37 |

THE METHOD CHOSEN - the PERIMETER FAN, per side of the part, built as geometry and checked exactly (no search):
1. THE PINS of one side that have to leave, in their order along the side (a pin that stays - supply, a net of the
   block - is a gap, it gets no track); the side's middle is where the fan parts: pins above it turn one way, pins
   below it the other.
2. THE LAUNCH: every pin's track runs straight along the pad's axis, as wide as the pad allows (never wider than
   what crosses there needs), to beyond the pads' outer ends by one clearance.
3. THE TURN, IN ORDER: each track turns by 45 degrees away from the middle - THE OUTER TRACK FIRST. Two neighbours
   that turn the same way keep their distance iff the outer one turns at least d = sqrt(2) (w + c) - p before the
   inner one (their diagonals are (d + p) / sqrt(2) apart; RP2040: d = 0.166 mm). This is river routing's
   separation rule for 45-degree wires; it holds for every pitch, with d = 0 where p >= sqrt(2) (w + c).
4. THE NEW PITCH: a track runs on its diagonal until it is P' / p times as far from the middle as its pad, then
   straight on. P' is what the next step needs side by side: the via's diameter and one clearance where the nets
   change layer there (a through via at every tip: an end both layers reach), the track's own pitch where they run
   on as a bus to the area's edge (the exits of pcbx.area.pins, in the same order - no two cross).
5. EVERY PIECE IS TESTED by v1's exact check (pcbx.route.core.Router._problems: copper, holes, edge, rule areas,
   pours) before it is laid, through v1's Transaction; a pin whose pattern is not free keeps its pad as it is and
   falls to the router - its neighbours keep their own. The room of the fan (the ways of A-102, as deep as the fan)
   is kept free of the block's own parts BEFORE they are placed; where the decoupling rule and a way contend, the
   way is said and the capacitor's distance is a warning (HR-METHOD-03: the fan-out comes first).
Budgets are counts (pins, pieces); nothing is searched, so the same board gives the same copper. Behind a switch.
Fallbacks: (a) no room for the expansion - the launch alone (step 2) and the router from the tips; (b) a side whose
fan is cut by a part that keeps its place - R3's boundary-following for that side, later; (c) the fan is inert
where pitch >= 2 (w + c): such pins are no bundle. Licences: published ideas only; qfn_fanout and WayriCAD were
read as descriptions (their READMEs), no code was opened or copied.
- S36 Leiserson and Pinter: https://doi.org/10.1137/0212029 ; Hsu: https://doi.org/10.1109/dac.1983.1585712 ; Mirzaian: https://www.eecs.yorku.ca/%7Eandy/pubs/River.pdf
- S37 Luo and Wong: https://cecs.uci.edu/~papers/aspdac08/pdf/p244_3A-4.pdf ; Kong, Yan, Wong: https://dl.acm.org/doi/10.1145/1629911.1630000
- S38 B-Escape: https://dl.acm.org/doi/10.1145/1735023.1735033 ; Luo's thesis: https://hdl.handle.net/2142/24504
- S39 qfn_fanout: https://github.com/drandyhaas/KiCadRoutingTools/blob/768c9e85e72b0d45fba2c6c82e815211a43fc3ec/py_router/qfn_fanout/README.md ; WayriCAD: https://github.com/wayri/WayriCAD/blob/develop/fanout_generator_plugin/ReadMe.md ; Altium: https://www.altium.com/documentation/cstu/fanout-options
