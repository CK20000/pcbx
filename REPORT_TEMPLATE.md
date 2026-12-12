# REPORT - pcbx v2.0.0

<!-- THE TEMPLATE OF REPORT.md (X-901, X-905). Filled by tools/make_report.py: every placeholder of the kinds number, table,
     plot and pairs comes from the results files, every placeholder of the kind part is a file of report_build/parts (the
     roles write them in swarm/report_parts - its README says who writes what). A placeholder without a value stops the
     build - so no placeholder is written out in a comment. -->

*Every figure, table and picture of this report is made from the results files by `tools/make_report.py`; the texts of the
sections 3 to 5 are the parts the six roles wrote, each read by a checker for its numbers. What was not measured is said
as NOT MEASURED in its place.*

## The result at a glance

{{plot:final_states|Figure 1 - FINAL: the rows of the benchmark against v1.0.0's floor (above, the same, below, not compared)}}

{{plot:final_routed|Figure 2 - routed % row by row: v1.0.0's mark and v2's}}

{{plot:features|Figure 3 - the feature tests: scenes that came out as expected, feature by feature}}

{{part:summary}}

## 1. What v2 was to build, and what is in it

{{part:built}}

### Every switch of v2: on in this version, or off and why

{{number:switches.total}} changes of v2 stand behind a switch of their own; {{number:switches.on}} are ON in v2.0.0 - each
rode its rows with the PC alone and none of them fell below its off side - and {{number:switches.off}} are in the tree
switched OFF, each named here with what it waits for.

{{table:switches}}

Three more switches stand in the code inside the task of another switch and have no row in the table; all three are OFF in
v2.0.0: `V2-MEANDERS` - the meanders as a step inside `pcbx route` (the tuning itself, `pcbx tune run`, is ON behind
V2-LENGTH-TUNE): no row of the nights carried it; `V2-BUNDLE-LAST-LAY` - a fanned-out pin that still waits gets its pieces
again before the last stage: measured on 12-07, it gained nothing; `V2-CRYSTAL-KEEPOUT-RUN` - the crystal's keep-out in a
full run's own placement (the areas' commands have it behind V2-CRYSTAL-KEEPOUT): on its one row, stickhub.place, 49
connections stay open where the floor has 48.

## 2. The benchmark: v2 against v1.0.0

{{number:final.rows}} rows; {{number:final.above}} above the floor, {{number:final.same}} the same, {{number:final.below}}
below ({{number:final.below_rows}}), {{number:final.not_compared}} not compared.

{{table:final_sums}}

{{table:final_rows}}

{{part:benchmark}}

### Before and after: the rows that moved most

{{pairs:final}}

### The quick set on 7 and 8 December

{{plot:quick_trend|Figure 4 - the quick set's seven runs of 7 and 8 December: rows above, at and below the floor}}

*`results/history.jsonl` holds no quick run after 8 December: the later runs of the quick set are in the nights' own result files
(`results/night4_quick_20261211.json`, `results/kept_round_20261211.json`).*

## 3. The features, each with its test

{{table:features}}

A scene runs with the switches its own line names. 36 of the 37 scenes name switches that are ON in v2.0.0 or none; one of
F4's, `the_route_tunes_a_superspeed_pair`, runs with V2-MEANDERS tried - its pass says that the step inside `pcbx route`
works, not that v2.0.0 tunes inside a route: there the step is OFF (`pcbx tune run` does it on a routed board).

<!-- each part brings its own headings of the third level, a feature a heading, in the owner's order: `### F1 - area batch
     placement`, `### F5 - small part adjustments` (builder_a); `### F2 - power regions`, `### F3 - fan-out inward`,
     `### F4 - length tuning: the router's side` (builder_b); `### F4 - length tuning: the groups, the rules and the tune
     chain`, `### F6 - the interface and the parameter calculation`, `### The feature scenes`, `### The candidates carried
     over from v1`, `### The outline fix` (builder_c) -->

{{part:builder_a}}

{{part:builder_b}}

{{part:builder_c}}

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

{{pairs:features}}

## 4. The holdout: two boards nobody had opened, once

{{part:holdout}}

## 5. What still fails, and why - and what is left for the next round

{{part:still_fails}}

## 6. How it was built

{{part:swarm}}

## 7. Licences

pcbx's own licence is in `LICENSE`; everything it uses and every design of other people in the benchmark is named in
`LICENSES.md` with its source and licence - the licence text of each copied design lies in its board folder beside a
`SOURCE.json`.
