# placement_and_adjustment - parts at their electrically best positions; legalisation and small moves

Task A-002, BUILDER-A, written 2026-12-07 (night 0). Serves F1-2 (electrical placement inside an area) and F5-1,
F5-2 (the nudge: PATH FIRST, SPACE SECOND). How it was read: 22 questions through the agent's `web_search` (its summary
plus the pages it cites); the answers with their links lie in `work/BUILDER-A/research/raw/a002_*.md`. No paper was
read in full. v1's own knowledge: `knowledge/preferences.yaml` (placement), `knowledge/recovery.yaml`, the placer.

## 1. The problem in pcbx's words

Inside an area every selected part is to stand at its electrically most suitable position - the capacitor at its
supply pin, the crystal at its pins, small switching loops, sense and feedback parts at their nets, connectors
toward their edge - and legally (courtyards, clearances, keep-outs). When a path then cannot be made, parts move a
little: PATH FIRST, SPACE SECOND; hard rules never give way. v1's placer is good at distances (130 of 201 small
capacitors inside their limit on its 18 place rows; the designers' own boards: 62) and pays for it in ways out: 13
of 57 and 23 of 66 controller pins hemmed in by the block's own capacitors. v1's recovery names "move the
passive" and "turn it" as fixes and never applies them (`route/recovery.py`: three steps applied, none moves a part).

## 2. Methods found

| # | Method | Where it comes from | What it does | What it costs | Source |
|---|---|---|---|---|---|
| 1 | Simulated annealing | chip design (TimberWolf), FPGA (VPR), analog (KOAN), PCB (SA-PCB) | Random moves, any cost function (KOAN: overlap, area, wire length, proximity, critical-net length bounds). Slow; a result depends on the seed; SA-PCB is reported not to converge on large boards. | 2 days; minutes to hours per board | T6 T7 T2 |
| 2 | Analytical placement: quadratic / force-directed, electrostatic | chip design (Kraftwerk2, SimPL, ePlace, DREAMPlace), PCB (Cypress, GPU) | Wire length plus a density field, spread by gradients; Cypress adds a net-crossing term, two sides and rotation, legalises with Tetris then Abacus and is judged by Freerouting's routed pin pairs. Electrical rules enter only as weights. | 3+ days; a GPU; a legaliser on top | T1 T6 |
| 3 | Mathematical programming, hierarchical | PCB research (HiePlace) | Core chips with their passives are groups by connection priority; first-priority parts are set along the chip's edge unrolled to ONE dimension by dynamic programming, the rest by a relaxed programme. Under 2 hours on its largest case; no second side, no free rotation, routability only as crossings. | 3+ days; hours | T2 |
| 4 | Constraint-driven hybrid | PCB research (Tsou, Lin, Hung, Chang) | Pad alignment by annealing to cut wire crossings, force-directed global placement pulled by anchor points from the power flow, window-based legalisation for clearances; +13.5 % routability against ePlace-MS. | 3+ days | T3 |
| 5 | Constraints read from the netlist, then placed | analog layout (ALIGN, MAGICAL, KOAN) | Pattern recognition turns the netlist into constraints - proximity, alignment, order, symmetry, length bounds of critical nets - and a placer honours them as constraints, not as wishes. pcbx's classifier and blocks already do the first half. | exists in part | T7 |
| 6 | Constructive cluster placement with an assignment | open-source PCB (TraceMaker), commercial (Allegro X AI component associations, Quilter's circuit comprehension), v1's placer | Support parts are bound to their IC; TraceMaker deals decoupling capacitors to supply pins by the Hungarian method; v1 sets the need with the fewest places left first and looks one step ahead. Deterministic, legal by construction, every place has a reason. | v1 has it; the assignment 1 day | T8 T9 T21 |
| 7 | The physics of the best position | EMC research (Hubing), vendor notes (AMD UG583, ST AN2867, TI, NXP, Linear AN139) | Decoupling: planes under 0.25 mm apart - location is not critical, connection inductance is (vias at the pads, no trace); planes over 0.5 mm apart - close to the pin whose plane lies farthest; no planes - least loop area. About 1 nH per via, 1 nH per 2.5 mm of trace. Crystal within 5-12 mm; series resistor within 12.7 mm of its driver; a converter's input capacitor within 2 mm of the IC; a plane 0.12 mm under the hot loop: 187 nH -> 13 nH. | values for the registry | T10 T11 T12 |
| 8 | No-fit and inner-fit polygons (nesting) | cutting and packing | The exact set of legal positions of a shape inside a container and beside other shapes; bottom-left fill; no optimum promised; rotations in steps. | not needed: v1's `legal.py` tests true shapes at 10,000 places a second | T15 |
| 9 | Legalisation: Tetris, Abacus; constraint graph with LP; MILP with slicing; VPSC | chip design; PCB research (Ou, Chen, Chang); graph drawing | Rows (Tetris, Abacus) or separation constraints between neighbours solved for the least movement: L1 by a linear programme x then y (Heng, Chen, Tan; Cong, Xie), squared by VPSC, exact with irregular shapes sliced into rectangles by MILP. | LP by SciPy's HiGHS: 1 day | T14 T4 |
| 10 | Room where wires need it | chip design (CRISP, Ripple, RePlAce; white space allocation) | Cells in congested bins are inflated and the placement spread again; RePlAce bounds the inflation to 10 % of the white space; white space allocation reached 100 % routing on its benchmarks. | half a day on v1's congestion fields | T16 |
| 11 | Routing with cell movement | chip design (ICCAD 2020 and 2021 contests: Starfish, ATLAS, ILPGRC) | A bounded number of cells is moved to cut routing: candidates from the median box of a cell's nets, the gain estimated, the nets laid again by a partial A* reroute, kept if better. | the nudge's loop: 1 day | T17 |
| 12 | Minimum constraint displacement / removal; movable obstacles | robotics (Hauser; Stilman and Kuffner) | Find a path AND the smallest displacement of obstacles that frees it; removal counts obstacles, displacement counts distance; NP-hard, solved by sampling with greedy, exact or back-checking search. | the nudge's aim; sampling not usable | T18 |
| 13 | Compaction with wires as constraints | theory (Maley; homotopic compaction) | Two features must stand apart by at least the width of the wires that pass between them; a constraint graph and a longest path give the least spreading. | the nudge's arithmetic | T19 |
| 14 | Pushing parts in interactive tools | commercial PCB (Altium push mode and component re-route, Pulsonix, TopoR's automatic shifting of parts and vias) | A moved part pushes unlocked neighbours within the clearance rules; attached tracks are laid again; TopoR shifts parts and vias and recomputes the wire shapes. | the user's picture of F5 | T20 |

## 3. The ONE chosen, and why

**Constraints first, by tiers, legal by construction (5, 6) - and afterwards a part moves only by the smallest
displacement a path asks for (12, 13, in the loop of 11).** One model serves both features: the same constraint
that puts a capacitor at its pin says how far a nudge may take it.

**Placement inside an area (F1-2).** v1's constructive placer is kept - deterministic, legal by construction, with
the owner's rule distances - and works inside the polygon. Four things are borrowed:

1. **Tiers** (3, 5): fixed and locked parts; anchors (ICs, connectors toward the edge their nets leave by); parts
   bound to pins (decoupling, crystal and load capacitors, hot loop, feedback, sense); the rest by the pull of
   their nets. A lower tier never displaces a higher one.
2. **The ways out before the satellites** (3's edge of the chip; v1's own finding D-214): round every anchor a ring
   of slots at its pins; every pin that has to leave on that layer takes its gap FIRST, then the satellites take
   slots. BUILDER-B's inward fan-out (F3) takes pins off the ring: a pin that drops to a plane under the body
   needs no gap. v1's L-703 did this as a switch and gained 13, 8 and 3 connections; it fell on a starved pad -
   which the area's proof now judges with KiCad's DRC (A-001).
3. **Satellites dealt to slots by a minimum-cost assignment** (6; `scipy.optimize.linear_sum_assignment`): cost =
   what v1's score already counts (mm over the limit, loop area, wire length by class). One optimum for the whole
   set where v1 decides one need at a time; v1's look-ahead stays for members that are not alike.
4. **Limits and weights from physics, by the stack-up** (7): where planes lie under 0.25 mm apart the via at the
   pad counts and distance weighs less; where they lie far apart or are missing, distance to the pin and loop area
   decide. The values with their reasons come through BUILDER-C's parameter registry; v1's 1.0 mm is the start.
   Room is shared out where the pre-check's borders are tight (10), not by v1's fixed factor `block_room` 2.0.

**The nudge (F5).** v1's `recovery.yaml` already writes the owner's recipe - "search a zero-width line, then make
room" - and its costs; what is new is that it is applied, to parts as well, and proven:

1. **Path first**: for the open connection the path with the least missing width is searched on the capacity
   graph of A-001 (a shortest path whose cost is the missing mm; deterministic, no sampling). Each pinch on it has
   two bounding features and a deficit in mm - Maley's separation: at least the width of what passes between.
2. **Space second**: per pinch the candidates are the smallest moves that give the deficit - a track sideways, a
   via shifted, a two-pad part turned, a passive moved, a support part moved - cheapest first by v1's recipe costs
   and inside its limits (track and via 0.5 mm, passive 1.0 mm - to become calculated values of the registry). A
   move that pushes a neighbour is a chain; the chain with the least summed displacement is taken (9: separation
   constraints, L1).
3. **Proven like everything else** (11): the move is tested by `pcbx.place.legal`, the nets it touches are laid
   again, the failed connection is laid; kept only if nothing is lost and KiCad's DRC agrees; else the next
   candidate. A nudge reports what moved, by how much, for which net.
4. **What gives way and what never does**: spacing PREFERENCES give way (free space round the controller, the
   preferred distance noisy to sensitive above its hard minimum, margins above the courtyard rule). HARD rules do
   not: courtyards, clearances, keep-outs, mounting holes, locked parts, parts that carry the outline - and no
   electrical limit the judge counts (a capacitor stays inside its distance).

Why this one, by the numbers that decide:

- **Against annealing and analytical placers (1, 2, 4)**: their objective is wire length and density; pcbx's first
  two tiers are routability and rules (`preferences.yaml`). Cypress needs a GPU and still a legaliser; HiePlace
  needs up to 2 hours and has no second side. An area holds tens to a few hundred parts: there a constructive
  search with exact legality (10,000 places a second) is cheaper than any of them and says why a part stands
  where it stands - which F6 has to show.
- **Against a fresh placer of any kind**: v1 already beats the designers on distances (130 against 62 of 201);
  its weak number - 13 of 57 and 23 of 66 pins without a way out - has a measured cause, the order "capacitors
  before ways out", and items 2 and 3 answer exactly that. Five days do not pay for a second placer beside
  v1's 850 kB of tested placement code.
- **Against sampling for the nudge (12)**: the result must be the same on every run; the minimum cut and the
  least-deficit path are exact on their graph and take milliseconds (to be measured in A-501).
- **Cost in the five days**: A-102 day 1-2, A-501 day 2 beside the proof, A-502 day 4.

**Fallback.** If the ring with the assignment does not beat v1's set placement on the scenes (pins with a way
out, capacitors inside their limit), v1's sets stay and only the reserved gaps are kept. If the cut names no movable
feature, the nudge falls back to v1's written recipe as it stands (the nearest legal place within the limit where
both pads are clear and have a way out; a half turn), and behind that to growing the area (A-001, step 5).

## 4. What does not fit a PCB

- **No rows, no equal cells.** Tetris and Abacus need rows; density fields assume cells of like size. A board
  holds a 100-pin controller beside 0402 parts (areas 1000 to 1), in any of four rotations, on two sides.
- **Parts of every shape.** MILP legalisation must slice shapes into rectangles; pcbx tests the true courtyard,
  pad and hole geometry directly (`pcbx.place.legal`) and enumerates places on a grid instead.
- **A through-hole part closes every layer.** Moving it changes the capacity of all layers: it is the dearest
  thing to nudge and is only moved inside an area that is not yet locked.
- **A part carries copper.** A chip cell moves between grid cells and its nets are simply laid again. A board
  part's pads hold laid tracks, vias and thermal spokes: a nudge counts and re-lays the copper it touches, and a
  pad in a pour must keep its spokes (KiCad's `starved_thermal`).
- **High currents.** A part pushed into a pour narrows a neck (v1 on the 25 A board: 34 necks narrowed by parts
  of other nets); after a nudge the necks of BUILDER-B's regions are judged again - KiCad's DRC and the judge.
- **IPC rules stay pcbx's own.** Courtyard and assembly spacing, clearances by voltage, widths by current are not
  taken from any placer; the borrowed methods only decide WHERE inside what the rules allow.
- **No random numbers, no learning.** Annealing, sampling planners, reinforcement learning (RL_PCB) and
  LLM-made constraint graphs (ModuPlace) are named and not used: pcbx stays deterministic and without an AI layer.

## 5. Sources

- T1 Cypress (ISPD 2025): https://www.csl.cornell.edu/~zhiruz/pdfs/cypress-ispd2025.pdf ; https://github.com/NVlabs/Cypress/
- T2 HiePlace (IEEE TCAD): https://www.cse.cuhk.edu.hk/~byu/papers/J156-TCAD2026-HiePlace.pdf ; https://doi.org/10.1109/tcad.2025.3580511
- T3 Tsou, Lin, Hung, Chang, "Modern automatic PCB placement with complex constraints": https://doi.org/10.1109/tcad.2025.3618936 ; https://doi.org/10.1145/3649329.3663495
- T4 Ou, Chen, Chang, constraint-graph PCB legalisation with irregular, any-oriented parts (DAC 2025): https://doi.org/10.1109/dac63849.2025.11133304
- T5 ModuPlace: https://yhhan.com/PDFs/ModuPlace_paper.pdf ; RL_PCB: https://github.com/LukeVassallo/RL_PCB
- T6 Chang, Jiang, Chen, "Essential issues in analytical placement algorithms": https://doi.org/10.2197/ipsjtsldm.2.145 ; DREAMPlace: https://yibolin.com/publications/papers/PLACE_CSTIC2020_Lin.pdf ; Abboud, Groetschel, Koch, "Mathematical methods for physical layout of printed circuit boards": https://www.zib.de/userpage/groetschel/pubnew/paper/abboudgroetschelkoch2008.pdf
- T7 ALIGN: http://people.ece.umn.edu/users/sachin/conf/ispd23align.pdf ; its constraints: https://align-analoglayout.github.io/ALIGN-public/notes/const.html ; MAGICAL: https://github.com/magical-eda/MAGICAL ; KOAN/ANAGRAM II: https://users.ece.cmu.edu/~rutenbar/pdf/rutenbar-kajssc91.pdf
- T8 TraceMaker: https://github.com/DingoOz/TraceMaker ; https://dingooz.github.io/TraceMaker/dev/04-placement/
- T9 Allegro X AI component associations: https://www.ema-eda.com/how-to-page/how-to-define-component-associations-for-allegro-x-ai/ ; Quilter placement guide: https://docs.quilter.ai/guides/placement-guide
- T10 Hubing et al., "Effective strategies for choosing and locating printed circuit board decoupling capacitors": https://scholarsmine.mst.edu/cgi/viewcontent.cgi?article=2572&context=ele_comeng_facwork ; https://learnemc.com/decoupling-for-boards-with-closely-spaces-power-planes ; https://learnemc.com/decoupling-for-boards-with-widely-spaced-planes
- T11 AMD UG583, capacitor mounting inductance: https://docs.amd.com/r/en-US/ug583-ultrascale-pcb-design/Capacitor-Mounting-Inductance ; H. Johnson, bypass capacitor layout: https://sigcon.com/Pubs/news/2_3.htm
- T12 ST AN2867: https://www.st.com/resource/en/application_note/cd00221665.pdf ; TI SLAA770: https://www.ti.com/lit/an/slaa770/slaa770.pdf ; NXP AN14518: https://docs.nxp.com/bundle/AN14518/page/topics/xtal_layout_recommendations.html ; Linear AN139: https://theengineer.markallengroup.com/production/content/uploads/2015/01/an139f.pdf ; TI AN-1229: https://www.ti.com/lit/an/snva054c/snva054c.pdf ; the 2 mm of a converter's input capacitor: a Monolithic Power layout note the summary named without a link
- T13 PowerSynth (loop inductance as an objective of layout synthesis): https://e3da.csce.uark.edu/release/PowerSynth/
- T14 Abacus: https://doi.org/10.1145/1353629.1353640 ; Cong and Xie: https://doi.org/10.1109/tcad.2008.925792 ; Dwyer, Marriott, Stuckey, VPSC: https://doi.org/10.1007/11618058_15 ; Heng, Chen, Tan, minimum perturbation: https://www.cecs.uci.edu/~papers/compendium94-03/papers/1997/ispd97/pdffiles/06_3.pdf ; Brenner: https://past.date-conference.com/proceedings-archive/2012/PDFFILES/11.7_2.PDF
- T15 Burke et al., no-fit polygon: https://www.graham-kendall.com/papers/bhkw2007.pdf ; SVGnest: https://github.com/jack000/svgnest
- T16 CRISP: https://web.eecs.umich.edu/~imarkov/pubs/conf/iccad09-crisp.pdf ; Ripple: http://www.cse.cuhk.edu.hk/~fyyoung/paper/iccad11_ripple.pdf ; Li et al., white space allocation: https://dl.acm.org/doi/10.1109/TCAD.2006.884575
- T17 ICCAD 2020 contest, routing with cell movement: https://dl.acm.org/doi/pdf/10.1145/3400302.3415738 ; Starfish: https://wfz0755.github.io/CV/archive/2021-ICCAD-Starfish.pdf ; ATLAS: https://wfz0755.github.io/CV/archive/2022-ICCAD-Atlas.pdf ; ILPGRC: https://doi.org/10.1109/tcad.2023.3305579
- T18 Hauser, minimum constraint displacement: https://motion.cs.illinois.edu/papers/RSS2013_MinimumConstraintDisplacement.pdf ; minimum constraint removal: https://hauserlab.web.illinois.edu/papers/ijrr2014-MCR-preprint.pdf ; Stilman and Kuffner, movable obstacles: https://publications.ri.cmu.edu/storage/publications/pub_files/pub4/stilman_michael_2005_3/stilman_michael_2005_3.pdf
- T19 Maley, "Compaction with automatic jog introduction": https://hdl.handle.net/1721.1/149639 ; homotopic compaction: https://dl.acm.org/doi/pdf/10.1145/72935.72964
- T20 Altium push mode: https://www.altium.com/documentation/altium-designer/pcb/placing-components/advanced-tools ; component re-route: https://www.altium.com/documentation/altium-designer/pcb/placement-editing-techniques ; Pulsonix: https://pulsonix.com/docs/14.0/Options/idh_options_placement ; TopoR: https://www.eremex.ru/products/delta-design/topor/
- T21 pcbx v1: `knowledge/preferences.yaml` (placement: tiers, distances, weights, nudges), `knowledge/recovery.yaml` (blocker classes, recipes, limits), `pcbx/place/loop.py`, `candidates.py`, `legal.py`, `docs/REPORT.md` (sections 5 and 8), `docs/IMPROVEMENTS.md` (L-703)

## 6. Licences

- No code is copied. Ideas only, written anew in pcbx (MIT).
- TraceMaker (GPL-3.0-or-later): its code is not read and not copied; dealing capacitors to pins by an
  assignment is the textbook Hungarian method (Kuhn 1955), used through SciPy (BSD-3-Clause).
- Cypress (Apache-2.0), ALIGN and MAGICAL (BSD-3-Clause), RL_PCB (MIT), SVGnest (MIT): named, nothing taken.
- VPSC's library (adaptagrams, LGPL-2.1+) is not used: separation constraints go to SciPy's linear programme
  (HiGHS, MIT, shipped inside SciPy).
- The papers' methods (minimum perturbation, cell movement, constraint displacement, compaction) are published
  algorithms; no patent on them was named in what was read. Altium, Pulsonix, TopoR, Allegro X AI and Quilter
  are closed products: only what their public documents describe is used, as a picture of the behaviour.
- The numbers of section 2, row 7 are quoted from vendor notes and papers as engineering knowledge; each value
  pcbx uses gets its source line in `knowledge/*.yaml` or the parameter registry.

## 7. THE CHOICE, in five lines

1. PLACE (A-102, day 1-2): v1's deterministic constructive placer inside the polygon, in constraint tiers; the
   ways out of every pin that must leave are reserved before a satellite is set; satellites are dealt to pin slots
   by a minimum-cost assignment; limits and weights come from physics by the stack-up, through the registry.
2. ROOM goes where the wires need it: the pre-check's tight borders share out the free area, not a fixed factor.
3. NUDGE (A-501 day 2, A-502 day 4): path first - the least-deficit path; space second - per pinch the smallest
   legal move of a feature that bounds it, cheapest first; touched nets laid again; kept only if nothing is lost.
4. NEVER: a hard rule gives way, a locked or outline-carrying part moves, an electrical limit the judge counts
   is spent on a spacing preference.
5. MEASURED BY: controller pins without a way out (v1: 13 of 57, 23 of 66) with the capacitors inside their limit
   not below v1 (130 of 201), connections closed and mm moved per nudge on the F5 scenes, routed % of the place
   rows against the floor.
