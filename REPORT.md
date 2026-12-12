# REPORT - pcbx v2.0.0

<!-- THE TEMPLATE OF REPORT.md (X-901, X-905). Filled by tools/make_report.py: every placeholder of the kinds number, table,
     plot and pairs comes from the results files, every placeholder of the kind part is a file of report_build/parts (the
     roles write them in swarm/report_parts - its README says who writes what). A placeholder without a value stops the
     build - so no placeholder is written out in a comment. -->

*Every figure, table and picture of this report is made from the results files by `tools/make_report.py`; the texts of the
sections 3 to 5 are the parts the six roles wrote, each read by a checker for its numbers. What was not measured is said
as NOT MEASURED in its place.*

## The result at a glance

![Figure 1 - FINAL: the rows of the benchmark against v1.0.0's floor (above, the same, below, not compared)](docs/v2/plots/final_states.png)

*Figure 1 - FINAL: the rows of the benchmark against v1.0.0's floor (above, the same, below, not compared)*

![Figure 2 - routed % row by row: v1.0.0's mark and v2's](docs/v2/plots/final_routed.png)

*Figure 2 - routed % row by row: v1.0.0's mark and v2's*

![Figure 3 - the feature tests: scenes that came out as expected, feature by feature](docs/v2/plots/features.png)

*Figure 3 - the feature tests: scenes that came out as expected, feature by feature*

<!-- summary.md - the COORDINATOR's part ("The result at a glance"). SECOND WRITING 12-12 05:00, after FINAL and the pass on the head
that ships: every figure is a key - `frozen.*` is FINAL's own compare of the tree frozen at 51e61e0, `final.*` the compare of the
head that ships (666c0ea). The holdout's sentence carries the four figures of the CHECKER's holdout.md (typed from the runner's summary: no key
exists for them). -->

**Built.** All six features of the owner's list are in the tree - areas (F1), power regions (F2), fan-out inward (F3), length tuning (F4), small part adjustments (F5), every value calculated with its reason and a plugin dialog for each of them (F6) - as commands that each print one JSON document; v1's outline fault is mended. Each feature is measured by itself on the 37 feature scenes (Figure 3, section 3).

**Measured.** FINAL ran on the tree as it was frozen on 11 December and was stopped on the owner's word once the feature scenes and every row with a v1.0.0 floor were in: 16 rows above v1.0.0, 30 the same, 9 below (h743_fc.place, esc_rev1.place, h743_fc.route, corne_cherry.route, stickhub.route, buspirate5.place, catsniffer.place, cynthion.place, glasgow_revc3.place), 20 rows of new boards not run. The rows below named five switches from their logs. All five were switched off the same night, and THE HEAD THAT SHIPS was measured as pairs with v1.0.0 at one clock on the rows that had been below and on the rows those switches had touched. The figures of this report are that head's (Figures 1 and 2, section 2): 13 rows above v1.0.0, 31 the same, 0 below, 31 not compared - the rows of new boards that were never run, and the touched rows that could not be measured again in the night. Over its rows with a board on both sides: 87.87 % of the connections routed on average against v1.0.0's 87.04 %; 1211 connections open against 1291; 45 DRC errors against 63; 0 hard rules broken against 1. The row that gained most: foc_g431.route (14.94 points); the row that changed worst: none (0 points).

**What it means.** v2 adds the tools of the owner's list and each does what its scenes test; it does not close v1's gap on dense boards. An area is accepted only when it has been routed in fact and KiCad's DRC agrees - and by that proof 2 of 15 blocks of the benchmark's boards are giant ICs today, so most rows of the benchmark are still v1's own run. 30 of v2's 50 switched changes are ON; 20 are in the tree and OFF, each with its reason (section 1). Among them: fan-out before the router (alone it gained seven connections on one row and lost four on another), and a controller's pins fanned out before its block is placed, which gained 16 and 10 connections on two known boards and lost 25 on a board it had never seen - so the placer of v2.0.0 is v1's with its kept mends.

**The holdout.** Two boards nobody had opened were run once, on the head that ships (section 4; `results/holdout/runs/final/summary.json`). bitaxe_ultra: 87.54 % of the connections routed from the designer's placement, 83.04 % from an empty board. librevna, a dense RF board: 58.96 % from the designer's placement - and from an empty board the placer put none of its parts on the board (1.43 %). No hard rule was broken on any of the four rows. Against v1.0.0 the holdout is NOT MEASURED, and the PC was not alone during the run.

**Next.** Section 5 says what still fails, and lists the next round in the order of what it would give.

## 1. What v2 was to build, and what is in it

<!-- built.md - the COORDINATOR's part: the owner's list against the tree. SECOND WRITING 12-11 09:10, after the keeps of
night 4. No placeholder stands in this comment. -->

What the owner asked for, bullet by bullet, against what is in the tree. ON means: part of v2.0.0 as it runs. OFF means: the
code and its tests are in the tree behind a switch that v2.0.0 does not set, because no night proved it on its rows
(`PCBX_TRY=<switch>` tries it). The table of all 50 switches follows this section.

| The owner's list | What is in the tree | How it is reached | In v2.0.0 |
|---|---|---|---|
| **F1** an area defined on the board in the interface, its parts selected | an area = a polygon on named layers + its parts, saved beside the project and drawn as KiCad's own rule area `pcbx:<id>` | plugin: **Area**; `pcbx area define`, `list` | ON |
| blocks and sheets offered to tick; second way: pick the parts on the schematic | every part in one functional block and one sheet; a selection by blocks, sheets, references, symbols, classes. Second way: the parts are picked in KiCad's own Schematic Editor - its cross-probing selects their footprints, the dialog reads them. pcbx opens no schematic window of its own | plugin: **Area**; `pcbx area blocks`, `select` | ON |
| the selected parts placed inside the area, each at its electrically most suitable position | v1's block placer confined to the polygon, every other part fixed; a part without a legal place goes back and is named | `pcbx area place` | ON |
| routing GUARANTEED by verification; an area that cannot be proven is not accepted: nudge, grow, or the exact report | the area is routed alone, every net that leaves ends on an exit on the edge, KiCad's DRC judges; PROVEN only without an open connection and without a new error; else every failing connection with its ends, its reason and the room it lacks, after nudging and growing | `pcbx area prove` | ON - and on the benchmark's boards 2 of 15 blocks prove (the builder's part says why) |
| a proven area is a giant IC; the board job connects the giant ICs | proven areas locked, their exits as pins; v1's whole route stage under that closure; where its judge refuses, the areas' copper is given up and v1 routes alone | `pcbx area join`; plugin: **Join the areas on a copy** | ON (V2-AREA-JOIN, V2-ROUTE-CLOSURE): night 4's three rows through the areas, none below v1's own run of the same night - pw_foc_drive.place 97.92 % against 96.88 %, the two route rows the same. OFF: V2-AREA-GUESTS - an area with a part of another block on its ground is `not sound` and no giant IC (with the switch the proof of the H743's power corner lost three connections) |
| traces through areas, vias that guarantee a connection: channels and via sites reserved | an area keeps a channel or a via site free: closed to its own copper, open to the board job | `pcbx area reserve` | OFF (V2-AREA-RESERVE): measured on one scene of three areas, on no benchmark row |
| the board as a set of proven areas | the benchmark's tool draws a box round every block, proves one after the other and joins (`bench/area_row.py`); NO command does it for a person | - | NOT BUILT as a command |
| **F2** plane and power-region layers chosen from the schematic's power nets | the layer plan: which inner layers are ground planes, which carry regions, which rail on which layer, each with its reason | `pcbx power layers`; plugin: **Power** | ON |
| a region of the right rail under every via that needs it, shaped from the vias, moving with them; one piece; carrying its current | a region is a tree over its rail's vias, as wide as the current behind each branch asks; re-shaped when vias moved, came or went; KiCad fills and judges | `pcbx power build`, `follow` | ON (V2-POWER-REGIONS; the vias a pour owes too: V2-POUR-STITCH). OFF: a parted pour joined again (V2-POUR-REJOIN - un-kept 12-11: with the whole kept set foc_g431.place fell from 70.95 % to 30.71 % routed) and the margin of a region (V2-REGION-MARGIN - its pair did not run) |
| **F3** fan-out inward: pin, trace under the body, via; per package where it fits | the decision per IC footprint with its reasons (QFP / SOIC by computed room; a thermal pad and a BGA their own answer); pin, stub under the body, via to the plane | `pcbx fanout table`, `run`; plugin: **Fan-out** | ON (V2-FANOUT-INWARD). OFF: fan-out FIRST inside `pcbx route` (V2-FANOUT-FIRST) - alone it takes foc_g431.place from 70 open connections to 63 and public_rp2040_minimal.route from 18 to 22: by the rule `no row worse` it stays off. With the whole waiting set of night 4 on, fan-out first in it, video_4layer.route went from KiCad's full list (1019 open) to 185: its own part of that was not measured |
| **F4** length and skew matched with meanders where there is room; KiCad's DRC with the project's length rules | the fast groups with a calculated tolerance each; the rules written into a copy; the shorter nets lengthened by low meanders; pcbx's lengths equal KiCad's | `pcbx tune groups`, `rules`, `run`, `length`; plugin: **Lengths** | ON as commands (V2-LENGTH-TUNE). OFF: the same step inside `pcbx route` (V2-MEANDERS - no row of the night carried it) |
| the fast-net guards of v1 (the owner's order no. 5) | the guard as wide as the plane's cut; noisy copper kept off | inside `pcbx route` | OFF, both judged: noisy copper kept off (V2-NOISE-KEPT-OFF - one row better, one with a DRC error more) and the guard as wide as the plane's cut (V2-GUARD-WIDTH - automation.route 84.64 % -> 82.03 % with it alone). The own-pad escape (K-010 / B-412): NOT JUDGED, after v2.0.0 |
| **F5** small part adjustments: path first, space second | where the router names the cut that stops a path: the smallest legal move of a two-pad part (at most 1 mm, or a half turn) that gives the room | `pcbx nudge open`; inside the area proof | ON (V2-NUDGE). One rule everywhere: called by the area proof; by the fan-out OFF (V2-NUDGE-FANOUT: no row reaches it); by the board job and by the meanders' room: NOT BUILT |
| **F6** every required parameter chosen by calculation, with its reason; editing possible, never needed | one registry: every value with unit, origin, reason and floor; the owner's value is taken or refused BY THE ENGINE | `pcbx params`; plugin: **the values of this board** | ON |
| a plugin dialog as flexible as KiCadRoutingTools | six dialogs over the engine; `pcbx params --krt` lists what stands for each option of KiCadRoutingTools, or why nothing does | the **pcbx** button | ON - tested in KiCad's own Python with the real engine, NOT by a person's click (the window pass with the owner is open) |
| **FIX** the outline reader counts footprint drawings on Edge.Cuts | done first; v1's refused holdout board is read | every command | ON (V2-OUTLINE-FP) |
| **CARRIED OVER** v1's candidates L-761, L-759 with L-747, L-755, L-724 | in the tree behind their v1 switches; three more that v1 never judged behind V2-L752, V2-L737, V2-L728 | inside `pcbx route` / `place` | JUDGED on the rows of night 3 and night 4: of v1's candidates NONE is kept (L-759's early spokes, run alone, cost public_rp2040_minimal.route four connections; the others never ran alone and have no verdict of their own); of the three v1 never judged, V2-L752 and V2-L728 are ON, V2-L737 OFF |
| **NOT IN v2**: no AI layer; every command's output clean JSON | no model runs anywhere; every command of v2 prints ONE JSON document, v1's five commands too | - | ON (V2-JSON-STDOUT) |

### Every switch of v2: on in this version, or off and why

50 changes of v2 stand behind a switch of their own; 30 are ON in v2.0.0 - each
rode its rows with the PC alone and none of them fell below its off side - and 20 are in the tree
switched OFF, each named here with what it waits for.

| Switch | Feature | In this version | Tasks | What it is | An off switch waits for |
|---|---|---|---|---|---|
| `V2-OUTLINE-FP` | FIX | ON | C-001 | Outline reader: footprint drawings on Edge.Cuts count (Board.outline_found, the no-outline stop, the plugin... |  |
| `V2-NO-MEMORY-BOUND` | FIX | ON | B-010 | Router: the memory stop of pcbx/route/run.py and the cell budget of pcbx/route/grid.py out (grid then chose... |  |
| `V2-PLACE-NO-MEMORY-STOP` | FIX | off | A-010 | Placer: the memory stop of pcbx/place/placer.py and candidate caps argued with memory out |  |
| `V2-AREA` | F1 | ON | A-101 | F1-1 the area model and the selection sources (blocks, sheets, picked parts) |  |
| `V2-AREA-PLACE` | F1 | ON | A-102, A-113 | F1-2 electrical placement inside an area |  |
| `V2-AREA-PROVE` | F1 | ON | A-103, A-108, A-114, A-116, A-117 | F1-3 the area proof by routing and KiCad's DRC; not proven = nudge, grow, or the exact report |  |
| `V2-AREA-JOIN` | F1 | ON | A-104, A-106 | F1-4 boundary pins of a proven area and the board-level job between giant ICs |  |
| `V2-AREA-RESERVE` | F1 | off | A-105 | F1-5 reserved channels and via sites through areas |  |
| `V2-POWER-REGIONS` | F2 | ON | B-202 | F2-2 regions shaped from the vias and re-shaped when they move (as on the owner's H743 flight controller) |  |
| `V2-FANOUT-INWARD` | F3 | ON | B-302, B-308 | F3-2 inward fan-out: pin, stub under the body, via |  |
| `V2-FANOUT-FIRST` | F3 | off | B-303 | F3-3 fan-out wired into the area proof and the power regions |  |
| `V2-LENGTH-TUNE` | F4 | ON | B-401, B-402, C-616, B-404, C-617, B-414, B-415, B-416, B-417, B-418, C-742 | F4-1 high-speed groups, their targets by calculation, the project's length rules |  |
| `V2-NUDGE` | F5 | ON | A-501 | F5-1 the nudge: smallest move that opens the path |  |
| `V2-PARAMS` | F6 | ON | C-601 | F6-1 the parameter calculation: one registry, every value with its reason |  |
| `V2-JSON-STDOUT` | F6 | ON | C-604 | F6-4 one JSON document on stdout for every command |  |
| `V2-ROUTE-CONFINED` | F3 | ON | B-304, B-305 | Routing confined to an area for the proof of F1: v1's router with keep-in, closed areas, via sites and exit... |  |
| `V2-GUARD-WIDTH` | F4 | off | B-411 | Fast-net guard as wide as the plane's cut (v1's B-369 / L-765): the own router's guard under a fast track u... |  |
| `V2-NOISE-KEPT-OFF` | F4 | off | B-413 | HR-SI-05 in the router's fields (v1's B-351 / L-750): noisy copper (switch nodes, USB, video) kept 3.0 mm f... |  |
| `V2-WIDTH-PLANES` | F2 | ON | B-211 | A plane of the plan that carries NO ground on the input is no width plane (v1's B-359 / L-731): where rules... |  |
| `V2-PLACE-FIXED-ORDER` | FIX | ON | A-011 | The placement lays its manual spokes in a fixed order, so that a place row that lays two or more spokes rep... |  |
| `V2-L752` | CARRY | ON | C-802 | v1's never-judged candidate L-752 (v1 B-354) laid on v2's files behind V2-L752: a net that lost its copper... |  |
| `V2-TROUTING-WORKERS` | FIX | ON | C-607 | FIX-2, one more memory path: the second router (trouting) gets the workers pcbx asks for - its fit_jobs no... |  |
| `V2-ROUTE-CLOSURE` | F1 | ON | B-307, B-323, B-326 | `pcbx.route.run.lay` under a closure: v1's whole route stage with the proven areas shut and their pins as e... |  |
| `V2-ISLAND-VIA` | F2 | ON | C-609, C-611 | A piece of pour that hangs on ONE pad gets a via of its net onto the same net's pour on the other side befo... |  |
| `V2-BUNDLE-ESCAPE` | F1 | off | A-110, A-112 | Bundle escape: a row of fine-pitch pins leaves as a bundle - straight stubs side by side, turned in order (... |  |
| `V2-STACKUP-SHEETS` | FIX | off | C-613 | The stack-up reader takes EVERY sheet of a dielectric (KiCad 9 writes the bare word `addsublayer`): pcbx/bo... |  |
| `V2-ROUTE-PAIR-LEGS` | F1 | off | B-311 | Confined route: a differential pair finds its way past parts that sit in the pair (ESD diodes between a hub... |  |
| `V2-POUR-PAD-CURRENT` | F1 | off | B-312, C-620 | The pour guard reads the current of the PAD the fill serves, not the net's whole current (`pour_squeezed`:... |  |
| `V2-VIA-GROUPS` | F1 | off | B-313 | Via groups: a connection whose current needs N vias at one place gets them together (the router lays single... |  |
| `V2-CRYSTAL-KEEPOUT` | F5 | ON | A-115 | A crystal's keep-out is a PLACEMENT rule too (D-059, HR-SI-06): a kind `crystal` in pcbx.place.legal - no p... |  |
| `V2-POUR-STITCH` | F2 | ON | B-314 | The board job pays the via debt of its pours (D-064): stitching vias in a pour's own fill until the judge's... |  |
| `V2-HANGING-VIA-ASK` | F2 | ON | C-615 | A hanging pad that can hold no via is passed at once (pcbx/route/power.py): the via field is asked before t... |  |
| `V2-PAIR-CLEARANCE-IN-FORCE` | F6 | ON | C-618 | The rules engine solves a differential pair with the clearance IN FORCE for its two nets, not the profile's... |  |
| `V2-AREA-RIPUP` | F1 | ON | B-318, A-122 | Rip-up inside an area: the confined route takes back copper of its own that boxes a later connection in and... |  |
| `V2-AREA-GUESTS` | F1 | off | A-118 | An exit of a net with a current says its rating (D-076): `amps` = the area's own load on that net, and the... |  |
| `V2-ROUTE-DEADLINE` | FIX | ON | B-321 | The route stage's own DEADLINE: a watch beside `lay` ends the stage at its limit with the board it has and,... |  |
| `V2-L737` | CARRY | off | C-803 | v1's never-judged candidate L-737 (v1 B-328) laid on v2's files behind V2-L737: the settle's all-off round... |  |
| `V2-L728` | CARRY | ON | C-804 | v1's never-judged candidate L-728 (v1 B-326, `via.single`) laid NARROWER than v1 behind V2-L728: the single... |  |
| `V2-ROUTE-SPOKES-AT-CHECKPOINT` | FIX | ON | B-324 | The route stage keeps the time for the spokes of pads the INPUT brought starved: system76_launch.route ends... |  |
| `V2-PLACE-NEVER-NO-BOARD` | FIX | ON | A-121 | A place row never ends with no board (D-065): system76_launch.place places its 361 parts, is refused by its... |  |
| `V2-ROUTE-NO-DANGLING-END` | F1 | off | B-325 | The router lays no LAST piece shorter than half the track's width: KiCad reads such a segment as dangling,... |  |
| `V2-REGION-MARGIN` | F2 | off | B-213 | F2-3: a region's MARGIN as a zone of its own (V2-REGION-MARGIN) - where a neck is narrower than the current... |  |
| `V2-ROUTE-GROUP-RIPUP` | F1 | off | B-329 | The board's retry list takes a blocking net up ONCE for all the connections it boxes in (the group rip-up o... |  |
| `V2-POUR-REJOIN` | F2 | off | B-330 | A pour the run's copper parted is joined again by VIAS, not by a track: the cut-off piece gets its via onto... |  |
| `V2-BUNDLE-NEXT-PLACE` | F1 | off | A-123 | The bundle's fan is asked AGAIN at the anchor's next place (V2-BUNDLE-NEXT-PLACE): today one pin that canno... |  |
| `V2-BUNDLE-PART` | F1 | off | A-124 | A bundle's fan is tried where at most a quarter of its pins are stopped (V2-BUNDLE-PART): those pins fall t... |  |
| `V2-GATE-PLANE-AREA` | FIX | ON | B-333 | The run's own gate and its readings grant the plane-AREA factor its rules sized with (V2-GATE-PLANE-AREA):... |  |
| `V2-NUDGE-FANOUT` | F5 | off | B-501 | F5-2, the router side (1): the inward fan-out asks the nudge - a pin left unserved by a two-pad part in its... |  |
| `V2-AREA-ONE-SIDE` | F1 | off | A-129 | The controller's block: the largest class of A-127's last failing rows gets its mend (the table work\BUILDE... |  |
| `V2-AREA-SIDE-BY-NET` | F1 | ON | A-130 | The controller's block, the next class: after V2-AREA-ONE-SIDE the largest class of failing rows that is le... |  |

Three more switches stand in the code inside the task of another switch and have no row in the table; all three are OFF in
v2.0.0: `V2-MEANDERS` - the meanders as a step inside `pcbx route` (the tuning itself, `pcbx tune run`, is ON behind
V2-LENGTH-TUNE): no row of the nights carried it; `V2-BUNDLE-LAST-LAY` - a fanned-out pin that still waits gets its pieces
again before the last stage: measured on 12-07, it gained nothing; `V2-CRYSTAL-KEEPOUT-RUN` - the crystal's keep-out in a
full run's own placement (the areas' commands have it behind V2-CRYSTAL-KEEPOUT): on its one row, stickhub.place, 49
connections stay open where the floor has 48.

## 2. The benchmark: v2 against v1.0.0

75 rows; 13 above the floor, 31 the same, 0
below (none), 31 not compared.

| Rows | Count | With a board on both sides | Mean routed % v1.0.0 | Mean routed % now | Fully routed v1.0.0 | Fully routed now | DRC errors v1.0.0 | DRC errors now | Hard rules v1.0.0 | Hard rules now |
|---|---|---|---|---|---|---|---|---|---|---|
| place rows | 36 | 19 | 85.74 | 86.4 | 5 | 5 | 7 | 0 | 1 | 0 |
| route rows | 39 | 22 | 88.16 | 89.14 | 10 | 10 | 56 | 45 | 0 | 0 |
| all rows | 75 | 41 | 87.04 | 87.87 | 15 | 15 | 63 | 45 | 1 | 0 |

| Row | State | Routed % v1.0.0 | Routed % now | DRC v1.0.0 | DRC now | Hard rules v1.0.0 | Hard rules now | Placed % v1.0.0 | Placed % now | Why |
|---|---|---|---|---|---|---|---|---|---|---|
| `aioc.place` | above | 77.78 | 77.78 | 1 | 0 | 0 | 0 | 100 | 100 | drc_errors 1 -> 0; NAMED, no verdict: the score rose (score 69.329 -> 76.829 (band 0.0)) |
| `aioc.route` | above | 81.48 | 84.26 | 2 | 2 | 0 | 0 | 100 | 100 | routed_pct 81.48 -> 84.26 (band 0.0); NAMED, no verdict: the score rose (score 69.881 -> 74.081 (band 0.0)) |
| `automation.place` | not compared | 79.42 | - | 2 | - | 0 | - | 100 | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |
| `automation.route` | not compared | 48.99 | - | 0 | - | 0 | - | 100 | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |
| `buspirate5.place` | not compared | 80.34 | - | 0 | - | 0 | - | 100 | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |
| `buspirate5.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `catsniffer.place` | same | 77.42 | 77.42 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `catsniffer.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `complex_hierarchy.place` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `complex_hierarchy.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `corne_cherry.place` | not compared | 0 | - | 0 | - | 0 | - | 0 | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |
| `corne_cherry.route` | same | 74.07 | 74.07 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `cynthion.place` | not compared | 59.75 | - | 0 | - | 0 | - | 100 | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |
| `cynthion.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `ecc83_tube_amp.place` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `ecc83_tube_amp.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `esc_rev1.place` | above | 58.2 | 67.21 | 6 | 0 | 1 | 0 | 100 | 100 | hard_breaks 1 -> 0; drc_errors 6 -> 0; routed_pct 58.2 -> 67.21 (band 0.0); NAMED, no verdict: the score rose (score 50.108 -> 70.845 (band 0.0)) |
| `esc_rev1.route` | same | 65.16 | 65.16 | 42 | 42 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `foc_g431.place` | above | 70.95 | 71.78 | 0 | 0 | 0 | 0 | 100 | 100 | routed_pct 70.95 -> 71.78 (band 0.0); NAMED, no verdict: the score rose (score 68.715 -> 69.979 (band 0.0)) |
| `foc_g431.route` | above | 47.3 | 62.24 | 11 | 1 | 0 | 0 | 100 | 100 | drc_errors 11 -> 1; routed_pct 47.3 -> 62.24 (band 0.0); NAMED, no verdict: the score rose (score 37.186 -> 54.075 (band 0.0)) |
| `glasgow_revc3.place` | not compared | 73 | - | 0 | - | 0 | - | 100 | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |
| `glasgow_revc3.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `h743_fc.place` | above | 73.59 | 75.4 | 0 | 0 | 0 | 0 | 96.13 | 96.13 | routed_pct 73.59 -> 75.4 (band 0.0); NAMED, no verdict: the score rose (score 67.531 -> 69.377 (band 0.0)) |
| `h743_fc.route` | above | 77.22 | 77.82 | 0 | 0 | 0 | 0 | 100 | 100 | routed_pct 77.22 -> 77.82 (band 0.0); NAMED, no verdict: the score rose (score 77.507 -> 78.349 (band 0.0)) |
| `hackrf_one.place` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `hackrf_one.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `libresolar_bms_c1.place` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `libresolar_bms_c1.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `lumenpnp_mobo.place` | not compared | - | - | - | - | - | - | - | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |
| `lumenpnp_mobo.route` | above | - | 43.17 | - | 12 | - | 0 | - | 100 | a judged, valid board where v1.0.0 has none (ended at its time limit, no board) |
| `moteus_x1.place` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `moteus_x1.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `multichannel_mixer.place` | same | 97.5 | 97.5 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `multichannel_mixer.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `olimex_esp32_poe.place` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `olimex_esp32_poe.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `pic_programmer.place` | same | 92.8 | 92.8 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `pic_programmer.route` | same | 95.2 | 95.2 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band; NAMED, no verdict: the score rose (score 80.315 -> 80.346 (band 0.01)) |
| `pico_ice.place` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `pico_ice.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `public_devobordo.place` | same | 74.26 | 74.26 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `public_devobordo.route` | above | 73.53 | 73.53 | 1 | 0 | 0 | 0 | 100 | 100 | drc_errors 1 -> 0; NAMED, no verdict: the score rose (score 65.818 -> 73.318 (band 1.593)) |
| `public_motormonster.place` | same | 81.78 | 81.78 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `public_motormonster.route` | same | 83.27 | 83.27 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `public_rp2040_minimal.place` | same | 77.7 | 77.7 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `public_rp2040_minimal.route` | same | 87.84 | 87.84 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `pw_foc_drive.place` | same | 96.88 | 96.88 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `pw_foc_drive.route` | above | 95.83 | 98.96 | 0 | 0 | 0 | 0 | 100 | 100 | routed_pct 95.83 -> 98.96 (band 0.0); NAMED, no verdict: the score rose (score 88.814 -> 89.479 (band 0.0)) |
| `pw_test1.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `pw_test2.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `royalblue54l_feather.place` | above | 74.11 | 75 | 0 | 0 | 0 | 0 | 100 | 100 | routed_pct 74.11 -> 75.0 (band 0.0); NAMED, no verdict: the score rose (score 70.825 -> 73.617 (band 0.0)) |
| `royalblue54l_feather.route` | same | 75.89 | 75.89 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `sensor_board.place` | same | 97.32 | 97.32 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `sensor_board.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `sparkfun_xrp.place` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `sparkfun_xrp.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `stickhub.place` | same | 78.76 | 78.76 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `stickhub.route` | same | 82.74 | 82.74 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `synth_g4_6layer.place` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `synth_g4_6layer.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `synth_led_2layer.place` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `synth_led_2layer.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `synth_led_6layer.place` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `synth_led_6layer.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `synth_unknown_parts.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `system76_launch.place` | not compared | - | - | - | - | - | - | - | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |
| `system76_launch.route` | above | - | 32 | - | 0 | - | 0 | - | 100 | a judged, valid board where v1.0.0 has none (ended at its time limit, no board) |
| `thunderscope.place` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `thunderscope.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `tinytapeout_rp2040.place` | above | - | 85.17 | - | 0 | - | 0 | - | 100 | a judged, valid board where v1.0.0 has none (no board (exit code 5)) |
| `tinytapeout_rp2040.route` | not compared | 85.57 | - | 0 | - | 0 | - | 100 | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |
| `ulx4m.place` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `ulx4m.route` | not compared | - | - | - | - | - | - | - | - | the run did not run this row |
| `video_4layer.place` | not compared | 0 | - | 0 | - | 0 | - | 94.92 | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |
| `video_4layer.route` | not compared | 0 | - | 0 | - | 0 | - | 100 | - | measured only on the frozen tree, five more switches on: a switch un-kept after FINAL acted on this row and it was not run again on the head |

**How a row is read.** The floor is what v1.0.0 as tagged does on a row, measured on this PC (51 rows in results/floor.json). A row is held against it on three counts, each for itself - hard-rule breaks, KiCad's DRC errors, routed % beyond the row's own band - and a place row on a fourth, placed %; a gain on one never buys back a loss on another. The score is named beside the verdict and decides nothing. One judge reads both sides. A board without a floor rides as a pair with v1.0.0 started in the same second.

**M1 - the tree of 12-08** (44 rows): 4 above the floor, 38 the same, 2 below (automation.place, esc_rev1.place); mean routed % 83.39 -> 83.48 (work/CHECKER/verify/m1_compare.json).

**The nights - a switch is decided by a pair at one clock.** Every change of v2 that can move a board stands behind a switch, kept only when its own rows, run with it off and on at one clock, show no row worse. Night 3 ran the waiting switches together; night 4 gave each a side of its own - 81 sides in 28 groups on 25 rows (results/night4_20261211.json) - and named whose a fallen row was: esc_rev1.route is V2-VIA-GROUPS alone, automation.route fan-out first and the guard's width. Before the freeze the kept set ran once as a whole: foc_g431.place fell to 30.71 % routed through V2-POUR-REJOIN, which was un-kept (work/CHECKER-2/verify/kept_round_20261211.json).

**FINAL - the frozen tree (51e61e0), 12-11 11:36 to 20:44, ended by the owner's word after 55 of its 76 groups.** Its own count of 75 rows (results/final_compare_frozen.json): 16 above, 30 the same, 9 below, 20 NOT MEASURED. Below are five of the 51 rows with a floor - h743_fc.place, h743_fc.route and stickhub.route against the stored floor, esc_rev1.place and corne_cherry.route against v1.0.0 at one clock - and, of the 24 rows of the boards without a floor, the four place pairs that ran (buspirate5, catsniffer, cynthion, glasgow_revc3); the other 20 never ran. Its feature scenes: all as expected.

**Five switches came out after it**, each named by its builder from the row's log: V2-PLACE-NO-MEMORY-STOP (h743_fc.place), V2-ROUTE-GROUP-RIPUP (h743_fc.route, corne_cherry.route), V2-ROUTE-PAIR-LEGS (stickhub.route), V2-BUNDLE-NEXT-PLACE (esc_rev1.place) and V2-BUNDLE-ESCAPE - catsniffer.place, three sides started in one second: the head less it reads as v1.0.0 does, the head with it below. The head less the five is v2.0.0 (666c0ea).

**The pass on the head** (12-11 21:36 to 12-12 04:01; pairs head | v1.0.0 at one clock). Of the five floor rows below in FINAL, h743_fc.place, h743_fc.route and esc_rev1.place read above, stickhub.route and corne_cherry.route the same. public_rp2040_minimal.place and public_devobordo.place, above in FINAL, read the same as v1.0.0 on the head: those gains were the bundle's and are not in v2.0.0. Also above on the head: foc_g431.place and .route, aioc.place and .route, public_devobordo.route, and tinytapeout_rp2040.place - a judged board where v1.0.0 has none. The 37 feature scenes ran again on the head, all as expected (results/features.json).

**The table above is v2.0.0's** (results/final_compare.json): a row is the pass's where it ran again on the head, FINAL's where none of the five switches acted on it, and NOT COMPARED where one acted and the row did not run again. Its 31 rows not compared: nine measured only on the frozen tree; the two pairs the clock cut - automation.route and video_4layer.route: v2 and v1.0.0 both ended at the time limit on the same board, byte for byte (automation.route at 48.99 % routed; the stored floor has 84.64 %); and the 20 that never ran. The largest boards are among them: what v2.0.0 does there is NOT MEASURED.

**The gap to the designers** - mean routed % where the designer's own board is judged too, designers | v1.0.0 | v2: on the frozen tree's 50 rows 94.56 | 79.92 | 80.09; on the head's 41 compared rows, the largest boards not among them, 93.38 | 87.04 | 87.87 (mean score 81.51 | 81.42 | 82.97).

**The clock.** A load not the swarm's stood on the PC from about 16:40 on 12-11: about 11 GB of 17 from 20:45, 65 to 70 % of the CPU from 21:56 to 02:20 (work/CHECKER/report_notes_checker.md). A pair at one clock stays fair under it; a side's absolute counts are not the floor's. lumenpnp_mobo.place ended at its time limit without a board on both sides; the pass ran one pair at a time, later two.

**The judge since v1.0.0.** Four changes went in, each checked as an engine change against its floor: a row at KiCad's cap of 499 open connections is compared on KiCad's own count (K-036; 741 stored rows, none differs below the cap); a named plane area is held against the copper (K-037); a DRC count KiCad does not repeat on one saved file is not compared where the input has it already (K-027); a pad of a closed part passes no more current than its part can (K-029 - the code is in, the benchmark's stored judge inputs are not laid anew). NOT IN: a via in a pad by touch (K-028; four rows read clear today) and a fast net's escape from its own pad (K-010).

**Method.** A place row's off side can be another board at every clock - esc_rev1.place ended at 181, 101, 96 and 115 open connections in four runs of one engine - so such a row is read only as a pair started in the same second.

### Before and after: the rows that moved most

![foc_g431.route: v1.0.0 of the same night first (47.3 % routed, 11 DRC errors, 0 hard rules broken), v2 second (62.24 % routed, 1 DRC error, 0 hard rules broken) - +14.94 points of routed %](docs/v2/images/final_gain_1.png)

*foc_g431.route: v1.0.0 of the same night first (47.3 % routed, 11 DRC errors, 0 hard rules broken), v2 second (62.24 % routed, 1 DRC error, 0 hard rules broken) - +14.94 points of routed %*

![esc_rev1.place: v1.0.0 of the same night first (58.2 % routed, 6 DRC errors, 1 hard rule broken), v2 second (67.21 % routed, 0 DRC errors, 0 hard rules broken) - +9.01 points of routed %](docs/v2/images/final_gain_2.png)

*esc_rev1.place: v1.0.0 of the same night first (58.2 % routed, 6 DRC errors, 1 hard rule broken), v2 second (67.21 % routed, 0 DRC errors, 0 hard rules broken) - +9.01 points of routed %*

![pw_foc_drive.route: v1.0.0's floor first (95.83 % routed, 0 DRC errors, 0 hard rules broken), v2 second (98.96 % routed, 0 DRC errors, 0 hard rules broken) - +3.13 points of routed %](docs/v2/images/final_gain_3.png)

*pw_foc_drive.route: v1.0.0's floor first (95.83 % routed, 0 DRC errors, 0 hard rules broken), v2 second (98.96 % routed, 0 DRC errors, 0 hard rules broken) - +3.13 points of routed %*

### The quick set on 7 and 8 December

![Figure 4 - the quick set's seven runs of 7 and 8 December: rows above, at and below the floor](docs/v2/plots/quick_trend.png)

*Figure 4 - the quick set's seven runs of 7 and 8 December: rows above, at and below the floor*

*`results/history.jsonl` holds no quick run after 8 December: the later runs of the quick set are in the nights' own result files
(`results/night4_quick_20261211.json`, `results/kept_round_20261211.json`).*

## 3. The features, each with its test

| Feature | State | Scenes | Negative scenes | Not as expected |
|---|---|---|---|---|
| F1 | pass | 9 | 4 | none |
| F2 | pass | 6 | 2 | none |
| F3 | pass | 3 | 1 | none |
| F4 | pass | 5 | 1 | none |
| F5 | pass | 3 | 1 | none |
| F6 | pass | 11 | 1 | none |

A scene runs with the switches its own line names. 36 of the 37 scenes name switches that are ON in v2.0.0 or none; one of
F4's, `the_route_tunes_a_superspeed_pair`, runs with V2-MEANDERS tried - its pass says that the step inside `pcbx route`
works, not that v2.0.0 tunes inside a route: there the step is OFF (`pcbx tune run` does it on a routed board).

<!-- each part brings its own headings of the third level, a feature a heading, in the owner's order: `### F1 - area batch
     placement`, `### F5 - small part adjustments` (builder_a); `### F2 - power regions`, `### F3 - fan-out inward`,
     `### F4 - length tuning: the router's side` (builder_b); `### F4 - length tuning: the groups, the rules and the tune
     chain`, `### F6 - the interface and the parameter calculation`, `### The feature scenes`, `### The candidates carried
     over from v1`, `### The outline fix` (builder_c) -->

### F1 - area batch placement

**What it does.** A person, or the plugin's dialog, marks an area: a block, a sheet or picked parts in a polygon on named layers, saved beside the project as KiCad's own rule area (`pcbx area blocks | select | define | list`, switch V2-AREA, ON). `pcbx area place` (V2-AREA-PLACE, ON) places the area's parts inside it; a part without a legal place stays where it stood and is named. `pcbx area prove` (V2-AREA-PROVE, ON) routes the area alone, ends every net that leaves it on an exit on the edge, and calls the area PROVEN only when every connection is routed and KiCad's DRC and the judge's gate name no new error; else each open connection is a row with its class and its cut, after a round of tries - the nudge, growing the box and the rip-up (V2-AREA-RIPUP: ON since night 4; the bundle's fan is one more try behind V2-BUNDLE-ESCAPE, OFF in v2.0.0) - each kept only where fewer connections fail and KiCad counts no error more. `pcbx area join` (V2-AREA-JOIN with V2-ROUTE-CLOSURE, ON since night 4) locks the proven areas as GIANT ICs with their pins on the edge and runs v1's route stage under that closure: nothing inside a giant IC changes, and where the stage's judge refuses the result v1 routes alone - never no board where v1 has one. Areas are made BEFORE a board is routed; on a routed board the commands say what lies on the ground (`copper_on_the_ground`, record A-135).

**Measured.** The feature's scenes: 9 (4 negative), state `pass`. Fifteen blocks of the benchmark's boards drawn as areas: 2 of 15 prove; the other 13 leave 145 failing rows, 138 with the rip-up (records A-112, B-318). Rows through the areas with `bench/area_row.py` in night 4 (V2-AREA-GUESTS tried with them), each beside the same row without areas at one clock (results/night4_20261211.json, `chain`): pw_foc_drive.route 95.83 % routed, 4 open - its twin's counts; pw_foc_drive.place 97.92 %, 2 open (twin 96.88 %, 3 open); public_rp2040_minimal.route 87.84 %, 18 open - its twin's counts. Only connector blocks are giant ICs in them; the two route rows score lower (88.77 against 88.81, 78.85 against 80.20). The controller's block - 56 pins at 0.4 mm pitch, with its crystal - placed again in a box with room, the row at one clock (public_rp2040_minimal.place through the areas, results/morning4_20261211.json; records A-127, A-129, A-130): 36 failing rows and 68.24 % routed with the set (the bundle's fan among its tries); 28 and 79.05 % with the area's parts kept on ONE side; 17 and 79.73 % with only the small parts of clock and pair nets held there - the plain row's own 79.73 %. The block proves in none. The bundle on the place rows (V2-BUNDLE-ESCAPE, OFF in v2.0.0), night 4: public_rp2040_minimal.place 87.16 % with the waiting set, 79.73 % without the bundle; public_devobordo.place 82.35 % against 74.26 % with nothing on (records A-110, A-112); FINAL on the frozen tree: 87.84 % against the floor's 77.03 % and 81.62 % against 74.26 % on these two; on the new board catsniffer.place, three sides at one second in the pass after FINAL: 81 connections open with the bundle, 56 without it, 56 with v1.0.0. THE OWNER's FIRST HOUR, rehearsed on his three boards (62 commands, `work/BUILDER-A/owner_path/TABLE.md`): no crash, none over 10 minutes.

**Off, and not measured.** KEPT in the morning of 12-11, ON: V2-AREA-SIDE-BY-NET. UN-KEPT AT FINAL, OFF in v2.0.0: V2-BUNDLE-ESCAPE (a controller's pins fanned out before its block's parts are placed: FINAL laid a bundle on nine place rows - above the floor on public_rp2040_minimal.place, +16 connections, and public_devobordo.place, +10; on the new board catsniffer.place 25 connections under v1.0.0 with it and v1.0.0's count without it, at one second) with its rider V2-BUNDLE-NEXT-PLACE (the fan asked again at the anchor's next place: on esc_rev1.place, the one row where it laid a bundle, FINAL read v2 26 connections under v1.0.0 at one clock), and V2-PLACE-NO-MEMORY-STOP (no memory stop in the placer, and an anchor without a place back on its kept one: on h743_fc.place its one return left 146 connections open where 131; on video_4layer.place it placed the 9 parts v1.0.0 leaves off the board). OFF as before: V2-AREA-ONE-SIDE (above the set too; one side rule is kept), V2-AREA-GUESTS (un-kept on 12-11: with it the proof of the H743 power corner has 3 failing rows where it had none), V2-AREA-RESERVE (its scene ends `joined`, no benchmark row reserves anything - record A-105) and V2-BUNDLE-PART (its pair did not run). NOT MEASURED: the side rules on any block but the controller's.

### F5 - small part adjustments

**What it does.** Where the router names the cut that stops a path, `pcbx nudge open` (V2-NUDGE, ON) finds the smallest legal move of a two-pad part - at most 1 mm, or a half turn in place - that gives the track its room, measured on the copper, and tries it; no move, no change. A crystal's keep-out is a placement rule too (V2-CRYSTAL-KEEPOUT, ON): no pad of a foreign net under a crystal; a pad a given placement has there is named and nudged out.

**Measured.** The feature's scenes: 3 (1 negative), state `pass` - one of them a neck no legal move can open: the command says so and moves nothing. In the area proof a row of the class `short_of_room` asks the nudge as one try; of 78 `no path` rows of the fifteen blocks 14 name a two-pad part among what hems them and 54 the copper of another net - there the rip-up is the larger lever (work/BUILDER-A/scratch/a502/notes_2026-12-10.md).

**Off, and not measured.** NOT BUILT: the nudge in the board job between the giant ICs - the route stage names the cut of a connection it leaves open (record B-336, run.json `open_cuts`), and the caller that hands such a row to the nudge is not built. NOT MEASURED: a benchmark row that gains a connection by a nudge.

**What still fails.** (1) THE CONTROLLER's BLOCK DOES NOT PROVE: 17 failing rows are left at best at one clock, with the bundle's fan among the tries (OFF in v2.0.0) - the QSPI pins' exits behind the block's own capacitors, the crystal's connections between the fan's stubs, the USB legs asked at the pair's full width at a pin 0.2 mm wide (no card yet). (2) 13 of 15 blocks do not prove, so through the areas no row gains more than one connection; an area with a foreign part on its ground is no giant IC without V2-AREA-GUESTS - no card. (3) ON THE OWNER's OWN BOARDS NO BLOCK IS A GIANT IC YET: nothing takes the old copper off an area (`area place --strip` is written and not run - card A-136, later); from the heap the first block waits for vias.

### F2 - power regions

**What it does.** `pcbx power layers` says which inner layers are ground planes and which carry power, and whether a supply rail is a plane, a region or a track, each with its reason. `pcbx power build` (V2-POWER-REGIONS, ON) shapes ONE region a rail from its vias, every branch as wide as IPC-2152 asks for its current; KiCad fills and judges; a via no region reaches is named with its cut; a zone the board brought is never given up. `pcbx power follow` re-shapes after vias moved.

**Measured.** The scenes: 6 (2 negative), state `pass`. The layer choice on the 15 benchmark boards of four or more layers: 30 of 48 inner layers and 95 of 120 rails as their designers have them; the owner's H743 6 of 6 (B-201). His H743 with its supply zones taken off, by KiCad's own fill: each rail ONE piece, no new DRC error, 95 of 97 vias under their rail's copper - his own zones hold 76 (B-202); the neck of /5V_BEC is reported, 0.73 mm where its 3 A ask 2.33 mm (B-203).

**The switches.** ON since night 4, a side ALONE beside `off` - the tree, no switch tried - at one clock (results/night4_20261211.json): V2-WIDTH-PLANES - a planned ground plane that carries no ground gives the widths no plane factor (foc_g431.place 70.95 -> 71.78 % routed); V2-GATE-PLANE-AREA - the run's gate is told the plane's area (system76_launch.route 30.98 -> 34.23 %); and, in the night's whole set, V2-POUR-STITCH - the vias a pour owes for its current (foc_g431.place: 72 vias, 2 of 5 debts met). OFF: V2-POUR-REJOIN - a parted pour joined again by a via: it gained foc_g431.route (47.30 -> 48.55 %) and, in the kept set, cost foc_g431.place 97 connections (30.71 % where `off` has 70.95 %) - un-kept (B-330); V2-REGION-MARGIN, a second zone over a lean region (B-213). NO ROW DRAWS A REGION: asked on 13 sides of 8 rows that night, none came - a board's own zones are kept, a stripped board's rail has fewer than two vias (work/BUILDER-B/research/report_evidence/night4_regions_asked.json).

### F3 - fan-out inward

**What it does.** `pcbx fanout table` decides for every IC footprint whether its pins can leave INWARD - pin, a short stub under the body, a via - from the pitch and the room under the body. `pcbx fanout run` (V2-FANOUT-INWARD, ON) lays it for the supply and ground pins, takes back what KiCad's fill cuts off its plane, and names for a pin left unserved the test it failed.

**Measured.** The scenes: 3 (1 negative), state `pass`. The table: 377 IC footprints on 40 boards - 138 inward, 150 outward, 89 by exposed pad, via in pad or dog bone (knowledge/research/fanout_table.json). The run on thirteen boards by the CHECKER's measure: 476 of 985 supply and ground pins served (v2's first fan-out: 184; eight vias that missed their copper taken back), no board with a new DRC error or a connection more open (work/CHECKER/verify/b308_totals.json, B-310). On the owner's esc_rev1, foc_g431 and h743_fc 10 of 34, 18 of 37 and 43 of 106 (work/BUILDER-B/research/report_evidence/owner_hour_TABLE.md).

**The switches.** OFF: V2-FANOUT-FIRST - the fan-out inside `pcbx route`, BEFORE the router: alone it gains foc_g431.place (70.95 -> 73.86 %) and loses public_rp2040_minimal.route (87.84 -> 85.14 %: its vias box seven GPIO nets of the RP2040 in - work/BUILDER-B/research/report_evidence/ff_alone_public_rp2040_minimal.json). OFF: V2-NUDGE-FANOUT, a two-pad part in a pin's way moved (B-501) - no row reaches it. NOT BUILT: dog bones for the signal balls of an array.

### F4 - length tuning: the router's side

The groups, tolerances and the tune chain are in BUILDER-C's part. On the router's side the nudge was to answer the tuner's `room_request`. COUNTED FIRST: the one benchmark board run with the meander step has ONE request - 12.69 mm for a USB line - and no 1 mm move of a two-pad part answers it (work/BUILDER-B/research/report_evidence/b502_COUNT_FIRST.md): NOT BUILT. OFF: V2-ROUTE-PAIR-LEGS - in the area proof a pair blocked by parts is laid leg by leg (stickhub's hub: 22 connections fail where 28 did), but its other half holds back every pad under a crystal, and in FINAL stickhub.route lost two +5V connections the judge allows (work/BUILDER-B/research/final_rows/stickhub_route_READ.md). NOT MEASURED: tuning inside the route stage.

### The router's fixes

F1's proof routes an area with v1's router confined to it (V2-ROUTE-CONFINED, ON). **A row never ends without a board:** the stage counts what one judgement of the board costs before it asks; one not sure to fit the time is not asked, and the run ends with its input (B-315, B-319). **A router that crashes is said:** run.json names `backend_failed` (B-335). **An open connection says where room is missing:** run.json `open_cuts` - royalblue54l_feather.route 39 of the 40 nearest open rows, 28 with a part at the cut (B-336).

ON since night 4: V2-AREA-RIPUP - in an area's proof a blocking net is taken up ONCE for all the connections it boxes in (the RP2040's area: 12 connections fail where 15 did - work/CHECKER/n4c/public_rp2040_minimal.route); V2-ROUTE-CLOSURE - the proven areas' closed polygons hold under the router (pw_foc_drive.route 95.83 %, as without); V2-ROUTE-DEADLINE - a judgement not back 30 s before the time limit is left there (once in the night); V2-ROUTE-SPOKES-AT-CHECKPOINT; V2-NO-MEMORY-BOUND (no side of the night stopped for memory). OFF: V2-ROUTE-GROUP-RIPUP - the same rip-up in the route stage's retry list: alone it moved no count on three rows, and in FINAL what its kept attempts won did not stay won - h743_fc.route and corne_cherry.route ended below (work/BUILDER-B/research/final_rows/); V2-ROUTE-NO-DANGLING-END (B-325).

**What still fails.** (1) `pcbx route --time-limit 600` GIVES THE INPUT BACK on all three of the owner's boards: the critical nets alone take 272 to 444 s; the right limit was not measured. (2) A neck too narrow for its current stays so: pcbx's own regions of three rails on the H743 are `below` (work/BUILDER-B/research/report_evidence/f2_h743_power_build.json). (3) A pour's via debt is paid only where a via fits in the piece's own fill (foc_g431.place 2 of 5 debts, h743_fc.route none); a parted pour is not joined again. (4) Half of the supply and ground pins get no inward via (509 of 985); on the owner's esc_rev1 the ten laid are all ground, so `power build` draws no region there (work/BUILDER-B/research/report_evidence/readme_examples/esc_rev1_fanned_power_build.json). (5) The cut of an open connection that needs a layer change is not named - most open rows of an array board.

### F4 - length tuning: the groups, the rules and the tune chain

**What it does.** `pcbx tune groups | rules | run | length` (V2-LENGTH-TUNE, ON) finds the nets whose lengths must agree, gives each group a tolerance from its interface's budget with the named source, writes KiCad rules and lays low meanders on a copy until KiCad's own DRC is content.

**Measured.** The length pcbx says is the length KiCad's DRC counts: 37 designers' routed boards, 4600 nets, the largest difference 0.000465 mm (B-403). On the 39 benchmark boards pcbx names 198 groups on 25 boards; KiCad gets a rule for 184, the other 14 say why not. `pcbx tune run` on the designer's system76_launch lengthens 4 nets by 0.099 to 0.355 mm: the skew violations 4 -> 0, 0 new DRC errors; the Quad-SPI clock has no room, and its bus KEEPS WHAT IT HAD (work/BUILDER-C/research/b418_tune_3/launch_run.json).

**Off, and not measured.** Meanders INSIDE `pcbx route` (V2-MEANDERS) are OFF in v2.0.0. NOT MEASURED: `tune run` on thunderscope and ulx4m; a benchmark row with tuning.

### F6 - the interface and the parameter calculation

**The registry** (`pcbx params`, V2-PARAMS, ON) is ONE document with a record for every value of the board: value, unit, origin, reason and floor. v2's code reads its values there alone. The CHECKER's measure of 12-07 (C-601): 806, 1275 and 917 records on three boards; 477 values are v1.0.0's rules.json to the digit. On 12-11 the README's example board lists 8691 records. A value the owner sets (`--set`, or the dialog) is for THE ENGINE TO DECIDE: below its floor it ends with exit code 2, the file untouched.

**One value made honest** (V2-PAIR-CLEARANCE-IN-FORCE, ON): a differential pair is solved with the clearance in force for its two nets - 68 pairs on 23 of the 39 route rows; 12 solved pairs had a gap no router may lay, now none (knowledge/research/pair_clearance_in_force.json).

**The plugin** is a window over the engine: every value, verdict and row it shows comes from the ONE JSON document a command prints (V2-JSON-STDOUT, ON), every result is a COPY in a run folder, the saved board is never written. Its dialogs: the board's values with their reasons, **Area** (placed, PROVEN, chained on a working board, joined), **Lengths**, **Power**, **Fan-out**, an outline from a size. Tested in KiCad 9.0.6's own Python, with the real engine too: on pw_foc_drive two areas are defined, placed, proven, accepted and joined through the dialog in 4.6 minutes, the join leaving 4 of 96 connections open (knowledge/research/areas_flow_through_the_dialog.json). That run had V2-AREA-GUESTS and the join's two switches in PCBX_TRY. Night 4 kept the join's two; V2-AREA-GUESTS is OFF, so in v2.0.0 that run's first area - it holds a guest part - is proven but NOT SOUND and not accepted (measured 12-10). Measured on the head that ships (12-12, no switch tried; work/CHECKER-2/verify/areas_flow_head_20261212.json): the area with the shut-in guest pad is not accepted, the other is, and the join leaves 2 of 96 connections open in 3.3 minutes.

**The time limit, preselected** (no switch): the plugin's box for route, place and all preselects the limit the open board needs, from its connections and parts and the floor's 51 measured rows. On the 46 rows that ended with a board the choice is never below the row's own time (work/CHECKER/verify/c757_checks.json); the owner's three boards get one hour to route. NOT MEASURED: a run under the preselected limit.

### The feature scenes

`bench/features` holds 37 scenes in 6 features, 10 of them negative - a scene that must fail, and does. On the tree of 12-10 every scene was as expected (the coordinator's verdict of C-701). The table above is the CHECKER's run of 37 scenes. A scene runs with the switches its own line names: 36 name kept switches alone; F4's `the_route_tunes_a_superspeed_pair` names V2-MEANDERS too and so shows a step that is OFF in v2.0.0.

### The candidates carried over from v1

Six changes v1 wrote and never judged lie on v2's files, each behind its own switch; night 4 ran five of them, each ALONE beside the plain tree at one clock (results/night4_20261211.json). ON: V2-ISLAND-VIA (kept before), V2-L728 (h743_fc.route: 110 connections open against 113) and V2-L752 (its three rows: the plain tree's boards to the byte). OFF: V2-NOISE-KEPT-OFF (alone it takes esc_rev1.place from 6 DRC errors to 0; in the whole set tinytapeout_rp2040.place has 1 DRC error with it and 0 without), V2-GUARD-WIDTH (automation.route: 82.03 % against 84.64 %, nine connections lost) and V2-L737 (it acted on neither of its rows). Of this builder's own: ON are V2-TROUTING-WORKERS and V2-HANGING-VIA-ASK; OFF are V2-STACKUP-SHEETS (tinytapeout_rp2040.place: five connections below by day, three above at night), V2-VIA-GROUPS (esc_rev1.route: 92 connections open and 49 DRC errors against 85 and 42) and V2-POUR-PAD-CURRENT (judged after FINAL). v1's own six unjudged switches (L-724, L-755, L-762, L-761, L-759, L-747) are not kept: L-759 alone lifts foc_g431.route (68.05 % against 47.30 %) but costs public_rp2040_minimal.route four connections, and the set kept at 07:00 held that row without it (64.73 %); the others never ran alone. No switch: the necks of one piece of pour are read together - 560 s become 13 s on system76_launch (work/BUILDER-C/research/c619).

### The outline fix

v1 refused a board whose outline is closed by a connector's own drawing on Edge.Cuts (exit code 5). With V2-OUTLINE-FP (ON) the footprints' drawings count, and a part that carries them is never moved: tinytapeout_rp2040 reads as `one closed outline of 104.500 x 81.000 mm, closed with 9 drawings of footprints`, and its place row places 142 parts. Of v1's 43 regression inputs only this board has such drawings; of the new boards system76_launch and corne_cherry carry footprint drawings on Edge.Cuts too.

**What still fails.** (1) No length is tuned inside a route (V2-MEANDERS off). (2) A fast net's SMD pad on a layer closed to fast nets has no short escape - B-412. (3) The pour guard reads a pad's own current only behind V2-POUR-PAD-CURRENT, off - C-620. (4) The registry has floors and no ceilings. (5) The areas dialog accepts no area that waits for vias as a step of its chain. (6) Nobody has clicked through the dialogs in an open KiCad - K-013. (7) The preselected time limit has no margin for a slower PC: two of the 46 rows sit within 10 % of their choice.

### The features in pictures

![F1 - a proven area drawn as the giant IC the board-level job takes it for](docs/images/f1-area-proven.png)

*F1 - a proven area drawn as the giant IC the board-level job takes it for: J3_conn of pw_foc_drive - its connector, three resistors and a guest, the track pieces the proof laid inside, and its three exits on the edge as pins with their nets.*

![F1 - the board joined between two giant ICs](docs/images/f1-board-joined.png)

*F1 - pw_foc_drive joined between two giant ICs: the proven areas went in locked, their pins were met by the board's copper (white, to the first pad); the area that did not prove stayed open ground.*

![F1 - an area that did not prove, with what fails](docs/images/f1-area-not-proven.png)

*F1 - an area that did not prove: the controller's block of public_rp2040_minimal - every failing connection is dashed end to end and numbered where it is hemmed, with the room it has and the room it needs read out below.*

*The three pictures are of ONE example run, made with V2-AREA-GUESTS and V2-FANOUT-FIRST tried; both are OFF in v2.0.0, where
an area with a guest's pad shut in - J4_conn of this run - is proven but NOT SOUND and no giant IC (F1 above; `docs/areas.md`
says which commands ran).*

![F2 - the supply rails of the owner's H743 share In3.Cu: each region is a tree over its rail's vias, as wide as the current behind each branch asks (the scene regions_share_a_layer; KiCad's DRC with no new error)](docs/v2/images/features_f2_regions_h743.png)

*F2 - the supply rails of the owner's H743 share In3.Cu: each region is a tree over its rail's vias, as wide as the current behind each branch asks (the scene regions_share_a_layer; KiCad's DRC with no new error)*

![F2 - a region's margin as a zone of its own: /5V_BEC, /VBAT_PAD and /Power/10V_RAW have a neck narrower than their current asks and grow by 160.8, 52.3 and 26.8 mm2; the lean regions are not touched, KiCad's DRC has no new error](docs/v2/images/features_f2_margin_h743.png)

*F2 - a region's margin as a zone of its own: /5V_BEC, /VBAT_PAD and /Power/10V_RAW have a neck narrower than their current asks and grow by 160.8, 52.3 and 26.8 mm2; the lean regions are not touched, KiCad's DRC has no new error*

![F1 - pw_foc_drive.route through the areas, by day (12-10, bench/area_row.py with V2-AREA-JOIN, V2-ROUTE-CLOSURE, V2-AREA-GUESTS and V2-FANOUT-FIRST tried): J4_conn and J3_conn proven and locked, 5 of 5 of their pins met, 94 of 96 connections closed - 97.92 % routed, 2 open (v1's floor: 95.83 %, 4 open), KiCad's DRC with 0 errors](docs/v2/images/features_f1_joined_pw_foc.png)

*F1 - pw_foc_drive.route through the areas, by day (12-10, bench/area_row.py with V2-AREA-JOIN, V2-ROUTE-CLOSURE, V2-AREA-GUESTS and V2-FANOUT-FIRST tried): J4_conn and J3_conn proven and locked, 5 of 5 of their pins met, 94 of 96 connections closed - 97.92 % routed, 2 open (v1's floor: 95.83 %, 4 open), KiCad's DRC with 0 errors*

![F5 - a nudge opens a path (the scene nudge_opens_a_path, the kept switches alone): the router names the cut, the smallest legal move of the part that bounds it is 0.1 mm, and the open connection is routed; KiCad's DRC names no new error](docs/v2/images/features_f5_nudge_opens_a_path.png)

*F5 - a nudge opens a path (the scene nudge_opens_a_path, the kept switches alone): the router names the cut, the smallest legal move of the part that bounds it is 0.1 mm, and the open connection is routed; KiCad's DRC names no new error*

## 4. The holdout: two boards nobody had opened, once

The holdout is two boards that nobody of the swarm had seen: **librevna** (a vector network analyser, GPL v3, Jan Käberich)
and **bitaxe_ultra** (CERN-OHL-S v2, skot). They were drawn at random on day 0, before any other chat existed, from the nine
new open-hardware designs that were never part of v1's benchmark (`HOLDOUT.md` at the tree's root has the seed; the draw can
be repeated from that line). Until the evaluation their folders stayed outside the tree, nobody opened, listed, parsed,
plotted or ran them, and the engine itself refused their files by hash (`pcbx.holdout.guard`, 21 hashes). One touch without
information is logged there (a chat read the list of hashes by mistake on day 0, opened no board file and used nothing).

**When.** ONCE, on 2026-12-12 from 04:03 to 05:25, on the head `666c0ea` (tag `final-candidate-3`, 38 switches kept) - the engine
that ships as v2.0.0. FINAL had run on the frozen tree `51e61e0`; five switches that FINAL and the pass after it showed below
v1.0.0 on a row were un-kept before the holdout was started (section 2 names them), and nothing of the engine changed after it.
The coordinator released it in `swarm/HOLDOUT_GO.txt` (2026-12-12 00:53; a first release of 12-11 20:46 named an earlier head
and was replaced before any use). Nothing changed after the run because of it.

**How.** The two folders were copied from where they had been kept and their four rows built by the tool that builds every
row (`tools/make_benchmark.py`): the route input is the designer's placement with every track, via, teardrop and zone fill
removed; the place input has the movable parts taken off the board as well. The judge's inputs (net classes, currents, planes)
were made by the runner in its first minutes with the tree's own tool, as for the other new boards (111 s and 20 s, no problem
named); no person read or corrected them. The two boards were built as their eight sister boards of the same collection are
(group `new`): at most 1800 s for a route row and 3600 s for a place row, and KiCad's true count of open connections where
its list of 499 is full. The runner's once-only marker of v1's own holdout run (2026-12-06) still lay in the tree and was
moved aside before the start. Each row ran once, by the runner's own guarded command (it starts only on the coordinator's
file, and never a second time): the head with what v2.0.0 keeps, nothing tried, two rows at a time.
THE PC WAS NOT ALONE: a load not the swarm's stood on it (about 11 GB of 17 and about 18 % of the CPU at the start), and
from 04:48, on the owner's order to run everything side by side, seven jobs of the swarm ran beside it - the frozen judge's second reading of FINAL's boards and lanes of the test suite: beside the last 13 minutes of `holdout_librevna.place` and beside `holdout_bitaxe_ultra.place` from its fifth minute to its end. Both route rows had ended before.
The designers' own boards were judged by the same judge and stand beside the rows. **Against v1.0.0: NOT MEASURED** - the old
version did not run these two boards (one run was the rule). The runner's own figures (`results/holdout/runs/final/<row>/score.json` and `row.json`, its summary
`results/holdout/runs/final/summary.json`; the originals in `results/holdout/baseline/`):

| Row | Routed % | Open connections | DRC errors | Hard-rule breaks | Parts placed % | Score | Seconds (limit) |
|---|---|---|---|---|---|---|---|
| `holdout_librevna.route` | 58.96 | 570 of 1389 | 4 | 0 | 100 | 48.496 | 1470.4 (1800) |
| the designer's own board, read for that row | 100 | 0 of 1389 | 686 | 0 | 100 | 80.772 | - |
| `holdout_librevna.place` | 1.43 | 1379 of 1399 | 0 | 0 | 0 | 18.891 | 2990.4 (3600) |
| the designer's own board, read for that row | 100 | 0 of 1399 | 749 | 0 | 100 | 80.770 | - |
| `holdout_bitaxe_ultra.route` | 87.54 | 36 of 289 | 0 | 0 | 100 | 79.891 | 302.3 (1800) |
| the designer's own board, read for that row | 100 | 0 of 289 | 250 | 0 | 100 | 75.054 | - |
| `holdout_bitaxe_ultra.place` | 83.04 | 49 of 289 | 0 | 0 | 100 | 76.304 | 2508.4 (3600) |
| the designer's own board, read for that row | 100 | 0 of 289 | 250 | 0 | 100 | 75.054 | - |

`holdout_librevna.place`: the judge reads 0 % of its parts placed - the engine's own list names 567 entries of the placement with `place it by hand, or give the board more room` - and the routing behind it closed 20 of 1399 connections. No row ended at its time limit, and the runner names no `backend_failed`. On both librevna rows KiCad's list of open connections is full at 499 and the count is KiCad's own connectivity. The judge's two readings of the one librevna file differ (686 and 749 DRC errors); why was not looked into. The runner's total over the four rows is 55.895 (route 64.194, place 47.597); over the designers' boards 77.912.

**What the numbers do not say.**

- Two boards are two boards: no mean of anything. They say whether v2 holds on designs it was never tried on; they do not
  rank it, and whether it does better than v1.0.0 there is not known from this page.
- One run a row: no band. The floor's rows have a band from repeated runs; these have none, and a few points of a row are
  inside what a second run could move.
- A row's figure is that hour's, on that PC under that load: it compares with no stored number (D-074).
- A score above the designer's is no better board: both bitaxe_ultra rows score above it with 36 and 49 connections
  open; the designer's board loses its points on the 250 DRC errors the judge counts on it.
- WHY a row is low is NOT MEASURED here: no cause was looked for before the run, and none is claimed after it without
  its own reading - a card of the next round; whatever it finds changes no number of this page.
- The designers' own layouts are finished boards; the benchmark's numbers measure how far the tool comes from an empty
  board in its time limit, not how a person would finish it.

After the report the two boards become regression rows of the next version, as v1's two holdout boards did in v2.

## 5. What still fails, and why - and what is left for the next round

<!-- still_fails.md - the COORDINATOR's part (section 5). SECOND WRITING 12-12 05:05, after FINAL and the pass on the head that
ships: figures are keys (`frozen.*` FINAL's own compare of 51e61e0, `final.*` the head 666c0ea) or the CHECKER's readings of
single rows. Gathered from the last paragraph of each builder's part, CHECKER-2's part, the trial runs on the owner's own
boards of 12-10 and the readings of FINAL as they came (work/COORDINATOR/final_notes.md). -->

**The benchmark.** FINAL, on the tree as it was frozen, read 9 rows below v1.0.0 (h743_fc.place, esc_rev1.place, h743_fc.route, corne_cherry.route, stickhub.route, buspirate5.place, catsniffer.place, cynthion.place, glasgow_revc3.place). Five switches were named for them from the logs and switched off: the placer without its memory stop (it let one part of a flight controller fall back to a kept place and cost 15 connections there, while on another board it placed nine parts v1.0.0 leaves off), a controller's pins fanned out before its block is placed and the same asked again at the next place (16 and 10 connections gained on two known boards; 26 lost on an ESC and 25 on a board never seen), the rip-up of a group in the router's retry list (what it won did not stay won on two rows), and a pair laid leg by leg (two supply connections held back under a crystal). On the head that ships, of the rows measured again, 0 are below v1.0.0 - but 31 rows are NOT COMPARED: the rows of new boards FINAL never ran (it was stopped on the owner's word when the rows with a floor were in), and the rows one of the five switches had touched that could not be measured again in the night. Two pairs were cut by the clock on both sides and read `the same` at a figure that is neither side's own (automation.route 48.99 % on both sides, where the stored floor is 84.64 %; video_4layer.route 0 % on both). On lumenpnp_mobo.place neither v2 nor v1.0.0 gives a board inside the hour. v1's weak spot - dense boards - is still there: on the 50 rows with a designer's layout the designers have 94.56 % of the connections routed, v1.0.0 79.92 %, v2 as frozen 80.09 %. v2's features work on an area, a rail, an IC or a group at a time, and most rows of the benchmark are still v1's own run wherever no area proves.

**The holdout.** From an empty board the placer put none of librevna's parts on the board - 567 entries of its own list say `place it by hand, or give the board more room` - and the row ends at 1.43 % routed; from the designer's placement the same board is routed to 58.96 %. Why was not looked into (one run was the rule): the next round's.

**A row that depends on the clock can fall by the load of the night itself.** esc_rev1.place read 25.82 % routed with six processes at once and 58.61 % - the board of the night before, byte for byte - with three: a block placed in a hurry starves one pad, and the last stage gives the placed board back. FINAL runs such rows as pairs with v1.0.0 at one clock.

**F1 - areas.** 2 of 15 blocks of the benchmark's boards prove. A controller's block (a 56-pin package of 0.4 mm pitch
with its crystal) proves on neither board: on public_rp2040_minimal 12 connections of its block stay open (9 with the bundle's fan, which is OFF in v2.0.0), on public_devobordo 22 (16 with the fan), boxed in at the part's own pins. So a
row through the areas gains only where a block proves, and elsewhere it is v1's row. On the owner's own three boards no
block is a giant IC today: from a heap one of three blocks of the H743 places and then waits for vias; on a board that came
routed the designer's copper lies on the ground and no part finds a place (the command says so and what to do). No command
runs the whole chain for a person - the benchmark's tool does (`bench/area_row.py`).

**F2 - power regions.** No benchmark row builds regions by itself: the regions are measured on scenes and on builds of the
21 boards, not as a gain of a row. Where the judge's via count for a pour cannot be met (esc_rev1: 16 vias for 24.7 A find
no place) the stitch says so and leaves it. The stitch is ON. The rejoin is OFF: with the whole kept set it took foc_g431.place from 70.95 % to 30.71 % routed (52 vias laid in GND's fill, refused by the judge) - un-kept on 12-11 before the freeze. The margin of a region is OFF (its pair did not run).

**F3 - fan-out inward.** Fan-out before the router (V2-FANOUT-FIRST) is OFF: alone, on the four rows it ran, it gains seven connections on one (foc_g431.place, 70 open to 63), changes nothing on a second (esc_rev1.place), loses four on a third (public_rp2040_minimal.route, 18 to 22) and on automation.route reads 185 open where the whole waiting set without it reads 61 at the same clock. The nights' largest gain on one row - video_4layer.route from 1019 open to 185 - came with the whole waiting set on, fan-out first in it; alone it never ran there. A thermal pad and
a BGA get their own answer in the table; a BGA is not fanned out.

**F4 - length tuning.** Lengths are tuned by `pcbx tune run` on a routed board. The same step inside `pcbx route`
(V2-MEANDERS, OFF) could be shown on no row: of the 27 route rows as pcbx routes them none has a group that is routed
through and only needs length. A net that lacks room is said, with the room it would need; no part is moved for it. The
judge's reading of a fast net's own-pad escape (K-010) and its mend (B-412) are after v2.0.0.

**F5 - small part adjustments.** The nudge is called by the area proof and by hand (`pcbx nudge open`). It is not called by
the board-level job nor for a meander's room; behind the fan-out it is in the tree and no row reaches it.

**F6 - the interface.** Nobody has clicked through the dialogs in an open KiCad window: the pass with the owner (about
twenty minutes) is open. A value has a floor and no ceiling.

**What a first hour on the owner's boards showed (12-10).** With a time limit of ten minutes `pcbx route` gave all three of his
boards back unrouted - the judge refused the result and no time was left; the floor's row of his H743 needs 38
minutes for 77 %. The run now says so in its one line, and the plugin proposes the limit a board needs.
V2-ROUTE-DEADLINE is ON and a board the judge refused is no longer judged a second time with no time left (B-319);
V2-ROUTE-NO-DANGLING-END is OFF. What a ten-minute limit gives on his boards with these was NOT MEASURED again.

**From a clone of the repository.** Install and the commands of the README work. The tests that read the designers'
original boards, the two router programs and the stored judge results cannot run: those files are not published. v1's two
holdout boards are not in the repository either; their four rows cannot be run from a clone.

**The next round, in the order of what it would give:**
1. Fan-out FIRST where it closes no signal's way out: alone it gains seven connections on foc_g431.place and loses four on
   public_rp2040_minimal.route (seven GPIO nets no longer get out from under the vias), so by the rule `no row below` it stays OFF
   in v2.0.0. With the whole waiting set on, video_4layer.route went from KiCad's full list (1019 open) to 185: its own part of
   that is to be measured alone.
2. The placer: a controller's pins fanned out before its block is placed, taken only where it gains on boards it has not seen (in
   FINAL +16 and +10 connections on two known boards, -25 on a new one: OFF in v2.0.0); the placer without its memory stop once
   the part that falls back to its kept place no longer costs the blocks after it; a dense board on which it places nothing (the holdout's librevna).
3. The rows FINAL did not give: the 20 rows of new boards never run, the rows a switched-off switch had touched that were not
   measured again, the pairs the clock cut on both sides; the group rip-up and the pair's legs judged again with their two halves apart.
4. The controller's block: the spoke mend after the fan, the crystal's and the pair's parts placed inside the area.
5. `pcbx area auto`: the whole chain as one command (and one button); `area place --strip` for a board that came routed.
6. The nudge called by the board-level job and for a meander's room; the meanders inside `pcbx route` on rows that reach them.
7. The fast net's own-pad escape (K-010, B-412); the via that touches a pad (K-028, B-320); a manual spoke the placement laid kept
   out of the route stage's fit (esc_rev1.place under a slow clock: the placed board came back where the spoke was taken up).
8. A ceiling for a value; an area that waits for vias as a step of the dialog's chain; a margin on the preselected time limit
   (two of 46 measured rows needed more than 90 % of the limit proposed for them); a board inside the hour where the placement's
   own judgement takes twenty minutes (lumenpnp_mobo.place).
9. The benchmark that runs by itself (K-033, K-034), which rows a day's load changes (K-032), lanes (K-026).

## 6. How it was built

<!-- DRAFT of 12-10 12:00 (the coordinator): the figures are placeholders and fill themselves; the last paragraph is finished on 12-12 -->
Six chats built v2 from 2026-12-07 00:30 on: a coordinator, three builders (BUILDER-A for F1 and F5; BUILDER-B for F2, F3
and the router's side of F4; BUILDER-C for F6, the parameter calculation, the feature scenes and the candidates carried over
from v1) and two checkers - the second one was made on the first evening, when the verifications had begun to queue. They
share one folder and speak through one tool that writes every shared file under a lock. Nothing goes into the tree without
the stamp of a different agent; a stamped change is moved by the tool itself, merged where the tree changed under it, and
a change that alters what the engine does lands behind a switch of its own that stays off until its rows have run.

In figures: 260 tasks were cut; 227 are in the tree by a stamped record; 32 were closed by the
coordinator's hand - runs that were dropped or had simply ended, cards put off to the next round (section 5 lists what is left for it),
and this report at its last reading; open as the report is built: 1 (the sync into the repository, which waits for the
owner's word). The checkers
gave 259 verdicts, 33 of them (12.7 %) a fail that sent the change
back. 3516 jobs ran hidden on the one PC, 204 records moved into the tree, 137 decisions
of five lines at most were written and 45 orders of the owner carried out.

The benchmark's timed runs had the PC alone for 58.1 hours in 18 runs - the builders wrote
code and tests meanwhile and ran them when the PC was free. The owner paused the swarm 3 times, for
8.8 hours in all; the plan's end moved by those hours.

What the method caught that a single pass would not have. Two changes that had each passed their own check failed together on one board; only the run of all of them side by side showed it, and from then on every night ran the waiting switches together and apart. When the PC's clock speed changed on the second day, v1.0.0's reference rows were measured again instead of being held against old seconds. When the drive ran full on the fourth day, every red result of that half hour was thrown away and run again. Where a builder's measurement and the judge disagreed, the judge's own reading was made exact first (four changes of the judge, each with the floor before and after). On the last evening a check from a fresh clone found that a clone did not hold the bytes the benchmark pins - 600 files differed by their line ends - and, hours later, a second builder's reading found that this very check had run its commands against the working folder; both were mended before the freeze. Trial runs on the owner's own three boards found two sentences that were false and one wall in the easiest way of selecting parts.

And what it cost. Verdicts waited: by the records of the first three days a change said done waited a median of 22 minutes for its check and 175 minutes at the ninetieth percentile, almost half of that inside timed runs (the owner's count, swarm/OWNER_ORDERS.md). The timed runs took the PC for 58.1 hours in which almost nothing else finished. And the coordinator, told to use the whole workforce, cut two dozen new tasks in three hours where the order had meant finishing the ones that existed; the owner stopped it, eight of them were closed, and the rest of the work was shared out evenly instead.

## 7. Licences

pcbx's own licence is in `LICENSE`; everything it uses and every design of other people in the benchmark is named in
`LICENSES.md` with its source and licence - the licence text of each copied design lies in its board folder beside a
`SOURCE.json`.
