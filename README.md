# pcbx

![A real result: foc_g431.route, v1.0.0 on top (47.3 % routed, 11 DRC errors), v2 below (62.24 % routed, 1 DRC error), run the same night](docs/v2/images/final_gain_1.png)

*A real result, not a drawing: the same board (foc_g431.route, 71.4 x 30.5 mm, 112 parts), v1.0.0 on top and v2 below, both run the same night and judged by KiCad. v1.0.0: 47.3 % routed, 11 DRC errors. v2: 62.24 % routed, 1 DRC error. Neither broke a hard rule.*


An offline, rule-based placer, router and checker for KiCad 9 boards. pcbx is an expert system: it contains no language model at run time. It is a rule engine over a written knowledge base of layout rules, plus a block placer and a router. It calls KiCad only through `kicad-cli` and KiCad's own Python. Every result is written to a copy in a run folder; the board you give it is never modified.

**v2.0.0** adds six things to v1.0.0, each a command group of its own that prints one JSON document:

| | What | Command |
|---|---|---|
| F1 | **Areas**: mark an area and its parts; pcbx places them inside it and PROVES the area by routing it and asking KiCad's DRC. A proven area is a "giant IC" with pins on its edge; the board is routed between the giant ICs. | `pcbx area ...` |
| F2 | **Power regions**: plane and region layers chosen from the schematic's power nets; a region of the right rail under every via that needs it, in one piece, carrying its current. | `pcbx power ...` |
| F3 | **Fan-out inward**: an IC's pins leave INTO the room under its body and get their via there, package by package. | `pcbx fanout ...` |
| F4 | **Length tuning**: the fast groups found with a calculated tolerance each; length and skew matched with meanders; judged by KiCad's DRC under the project's own length rules. | `pcbx tune ...` |
| F5 | **Small part adjustments**: where a path has no room, the smallest legal move of a part that gives it - path first, space second. | `pcbx nudge ...` |
| F6 | **Every value calculated, with its reason** - and a KiCad plugin: one page over the whole engine (see "The pcbx page") and a dialog for each of the above; a value can be set, none has to be. | `pcbx params`, the plugin |


**Status - v2.0.0.** All six features are in the tree and each is measured by itself on 37 feature scenes. Against v1.0.0, the released head on the benchmark's 75 rows: 13 above, 31 the same, 0 below, 31 not compared; on the rows with a board on both sides 87.87 % of the connections routed on average against v1.0.0's 87.04 %. Five switches that made a row worse in the final run were switched off before the release, and the rows they touched were measured again as pairs with v1.0.0; the rows not compared are the new boards that were never run and the touched rows that could not be measured again. v2 does not close v1's gap on dense boards: a dense board still comes back needing work by hand - read "Known limits" before a first run.

## Install

Needs Python 3.12 (64-bit) and KiCad 9.

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt

pcbx finds KiCad through `kicad-cli` (on PATH, in the usual install folders, or set `PCBX_KICAD_CLI=D:\KiCad\bin\kicad-cli.exe`). The external routers are optional and not included; see "Third-party routers".

**From a fresh clone** (measured by `python tools/fresh_clone.py --skip-tests`: a clone of the commit in a new folder, a new environment, the three commands below). The clone holds the working folder's bytes: all of its 1799 tracked files are identical, and 569 of the benchmark's 573 pinned stage inputs - the other four belong to two boards that are kept out of the repository on purpose. `pip install -r requirements.txt` needs the network (the wheels are not in the repository); nothing else does.
With that, `python -m pcbx route` on the benchmark's smallest board ends with exit code 0 - 9 of 9 connections, the gate passed, 59 s - and `python -m pcbx area blocks` and `python -m pcbx params --short` end with exit code 0 in 26 s and 4 s. The clone of this measure lay inside the working folder and was made its own root by ONE laid file (the list of hashes `boards/holdout_hashes.json`); a clone that lies OUTSIDE the working folder was NOT MEASURED - the published repository is one, and is measured after the sync.
THE TESTS need data that is not in the repository - `boards/` (the designers' original projects: the benchmark's reference boards) and `sources/`: run `python run_tests.py --quick` in the working folder, not in a clone.
For the same reason the benchmark's human reference rows cannot be made again from a clone; its stage inputs are there for 37 of the 39 boards (71 of the 75 rows). Without the two router programs (`*.exe`, not in the repository) pcbx routes with its own router, as the route above did.

## Use

    python -m pcbx rules  board.kicad_pro --out out    # classify nets, derive widths / vias / spacing, write rules on a copy
    python -m pcbx route  board.kicad_pro --out out --time-limit 1200
    python -m pcbx place  board.kicad_pro --out out    # block placement: place a block, route it, lock it, next
    python -m pcbx all    board.kicad_pro --out out    # rules, placement and routing in one run
    python -m pcbx check  board.kicad_pcb --out out    # score a board with the judge (add --before <input board> for the hard-rule gate)

- **rules:** classifies every net with a reason, estimates currents, derives track widths and via counts (IPC-2152), impedance and spacing, and decides the layer plan. Your own values win: `pcbx params --set` writes them into `<board name>.pcbx.yaml` beside the project.
- **route:** critical nets first (power at the width its current needs, Kelvin pairs, differential pairs, crystals, fast nets on a layer with a reference), then the rest with pcbx's own router or, with `--backend best | freerouting | fastroute | kicadroutingtools | trouting`, an external router whose copper passes an adoption gate. What could not be routed is listed with its blocker in `open_nets.csv`; a backend whose program crashed is named (`backend_failed` in `run.json`).
- **check:** KiCad's DRC and parity plus engineering checks (reference planes, parallel runs, decoupling distance, loop area, Kelvin sense, current capacity, rails in one piece).
- `python -m pcbx --help` names the five commands and the six groups of v2; `python -m pcbx <group> --help` a group's commands.

Exit codes: `0` done, nothing open, gate passed; `1` done with open connections or failed checks (a valid result); `2` the input cannot be used; `3` refused by the hard-rule gate (`REFUSED.md` says why); `4` internal error; `5` no closed board outline on Edge.Cuts (place and all only - the plugin then offers to draw one from a size).

**Switches.** A change of v2 that could move a benchmark row stands behind a switch of its own. 30 of the 50 switches with a task of their own are ON in v2.0.0: each rode its rows with the PC alone and fell below v1.0.0 on none. The other 20, and three that stand inside another switch's task (`V2-MEANDERS`, `V2-BUNDLE-LAST-LAY`, `V2-CRYSTAL-KEEPOUT-RUN`), are in the code, OFF, and named with what they wait for in `REPORT.md` section 1. A switch that is off is tried with the environment variable `PCBX_TRY=<NAME>[,<NAME>...]`.

Tests: `python run_tests.py --quick` (or without `--quick` for all).

## Areas and nudges from the command line

An **area** is a polygon of the board with the parts that belong in it. pcbx places those parts inside it (`pcbx area place`), routes every connection that lies inside and ends every net that leaves on an exit on its edge (`pcbx area prove`); the area is then **proven**, and the board-level job (`pcbx area join`) takes it for ONE GIANT IC: nothing inside it changes, its exits are its pins. An area that is not proven names each open connection - its ends, its reason and the cut that stops it. `pcbx nudge open` moves the part that bounds a path by what is missing. Areas are made on a board before it is routed, and most blocks of real boards do not prove yet: 2 of 15 in our measure.

Define, place, prove, accept and join on a benchmark board, with what each command printed: [docs/areas.md](docs/areas.md).

## Power regions and the inward fan-out from the command line

A **region** is the copper of one supply rail on an inner layer, shaped from the rail's own vias; the **inward fan-out** gives an IC's pins their vias under its body. `pcbx power layers` says which layer carries what, and why; `pcbx power build` draws the regions on a copy and has KiCad fill and judge them - every neck against the current through it; `pcbx power follow` joins vias that have moved to their regions. `pcbx fanout table` gives every IC its verdict with the numbers behind it, `pcbx fanout run` lays the vias and their stubs. A region comes only where vias of its rail stand, and a neck too narrow for its current is reported, not widened.

The five commands on two boards, the exit codes and what they do not do yet: [docs/power-and-fanout.md](docs/power-and-fanout.md).

## The calculated values and the length tuning from the command line

`pcbx params <project>` lists every value pcbx works with for a board - its unit, where it comes from and why; `--set` writes a value of your own as one line of `<stem>.pcbx.yaml`, and the engine decides: a value below its floor is refused, nothing is weakened to make it fit. `pcbx tune groups` finds the nets whose lengths must agree and gives each group its tolerance by calculation, with the formula and its source; `pcbx tune rules` writes them as KiCad's own rules into a copy of the project; `pcbx tune run` lengthens the shorter nets by low meanders on a copy and has KiCad's DRC judge the result. A net that lacks room is said, not solved.

Every command on a routed keyboard board, copied from what it printed: [docs/values-and-tuning.md](docs/values-and-tuning.md).

## Use it inside KiCad (external plugin)

pcbx has a plugin for KiCad 9's PCB Editor: a **pcbx** button in the toolbar (also under *Tools > External Plugins*). `python -m pcbx.plugin.install` prints the one command that links it into KiCad's plugin folder. The button opens **the pcbx page** (next section). The v2.0.0 dialogs - **Area**, **Power**, **Fan-out**, **Lengths** - stay one menu entry away: *Tools > External Plugins > pcbx: classic dialogs*; in them every value pcbx calculated can be read and replaced by your own, and the engine refuses one below its floor. Every command runs as a process of its own on the board **as last saved**, every result is a COPY in `<project folder>\pcbx_out\`, and your board file is never written. After a route run the new tracks and vias can be put into the open board as ONE undo step - the only thing the plugin ever writes into it. A person has run place and route from the button in KiCad 9.0.6 on Windows; not every dialog has been clicked through by hand.

The classic dialogs in the order a board meets them, and what the plugin does not reach: [docs/plugin.md](docs/plugin.md).

## The pcbx page

The **pcbx** button in KiCad's PCB Editor opens one page in a window of KiCad (KiCad's own web view), with pcbx's own thin title bar in place of the Windows one. It is built the way KiCad's own dialogs are: one screen that never scrolls, a toolbar (what to run, time limit, Start), tabs with counts, a status bar, KiCad's light theme and its dark one where KiCad is dark. Your board file is never written: every run works on a copy in `pcbx_out`.

| Tab | What it says |
|---|---|
| Board | what pcbx sees on the saved board, worst first, each with what to do (for example: a part of the schematic that is not on the board, and the footprint it needs) |
| Run | what to run, the time limit with the reason for it, the board as it is now, progress while a run goes |
| Result | the verdict first, then the reasons one line each with an icon, next to the board after the run; a click on a line finds the part. The verdict is never green while a connection is open, a part is missing or KiCad's design check has errors |
| Fab | "ready to order?": what was proven, what was not checked (voltages, the fab's own limits, silkscreen, assembly), what changed against the input, and the order files |
| Pictures, Tools, Values, History, Log | the board before and after the run and the schematic, each group in its colour, with an Appearance panel like KiCad's; areas, power regions, fan-out and length tuning; every calculated value with its reason; earlier runs; the run's log |

| Board tab | Result tab | Fab tab |
|---|---|---|
| ![The pcbx window in KiCad, Board tab: what pcbx sees on the saved board, worst first](docs/pictures/ui_window_board.jpg) | ![The Result tab: Ready, 243 of 243 connections, KiCad's design check with no errors, and what was not checked](docs/pictures/ui_window_result.jpg) | ![The Fab tab: ready to order as far as pcbx can check, the order files and what changed](docs/pictures/ui_window_fab.jpg) |

*The pcbx window as it is now, on a 4-layer 36 x 36 mm flight controller with 107 parts. That board was already fully routed, so this Route run kept all its copper and laid no new track: the pictures show the checks and the verdict, not routing. The Result and Fab tabs still list what pcbx did not check (voltages, the fab's own limits, silkscreen and assembly).*

The pictures below were taken before the title bar and header changed; the tabs are the same.

| Board tab (dark) | Result tab (light) | Fab tab (dark) |
|---|---|---|
| ![The Board tab: U1 is in the schematic but not on the board, with what to do](docs/pictures/ui_board.png) | ![The Result tab: Not ready, with the reasons and the board after the run](docs/pictures/ui_result.png) | ![The Fab tab: not ready to order, what changed](docs/pictures/ui_fab.png) |

*The page on a small test board (11 parts) whose U1 is in the schematic but not on the board, so the page says "Not ready" and what to do instead of a green "Done".*

| Run tab, while a run goes (light) | Pictures tab, after the run (light) | Fab tab, after the run (light) |
|---|---|---|
| ![The Run tab: the stages, the time against its limit, the groups being placed and the board as it is now](docs/pictures/ui_run.png) | ![The Pictures tab: the board after the run, each group in its colour, with the Appearance panel](docs/pictures/ui_pictures.png) | ![The Fab tab: Yes - ready to order, as far as pcbx can check; the order files and what changed](docs/pictures/ui_fab_ready.png) |

*The same board with U1 on it. While the run goes: its stages, the time against the limit and the board as it is now. After it: 11 of 11 parts placed, 21 of 21 connections routed, KiCad's design check without errors - "ready to order, as far as pcbx can check", with one thing to look at (C1 sits 5.2 mm from U1, the main part of its group). The Result tab of this run: [docs/pictures/ui_result_done.png](docs/pictures/ui_result_done.png).*

The page went through three rounds. The first was a single long page. The second came after 20 simulated users (an AI playing a student, a lead designer, a fab engineer and others) drove it on 8 boards and reported what they could not read or trust: engine words, a green "Done" next to problems, a time limit that did not hold. Simulated users find friction; they do not replace real ones. The third round put everything on one screen in KiCad's own look. Details: [docs/ui.md](docs/ui.md).

## How it is measured

- **The floor:** v1.0.0 as tagged, run from a frozen copy of its engine with its judge, on every row of the benchmark (51 rows) with the PC alone: `results/floor.json`. A change that makes a row worse on routed %, DRC errors or a hard rule is not kept.
- **Rows whose result depends on the clock** are compared as pairs run at one clock, never against a stored number.
- **Feature scenes:** 37 small scenes in `bench/features`, a few of each feature NEGATIVE (a scene that must fail, and does): an area proven or not, every pin escaped, a region under every via, lengths and skew inside their tolerance, the fan-out reaching a plane.
- **Holdout:** two of the new boards were drawn at random on day 0 and opened by nobody until the end; they were run once, on the final tree.
- **One judge:** every board of the final run is read a second time by the frozen judge of v1.0.0.

## Results

![The final run: the rows of the benchmark against v1.0.0's floor](docs/v2/plots/final_states.png)

*The final run: the rows of the benchmark against v1.0.0's floor*

75 rows: 13 above the floor, 31 the same, 0 below (none), 31 not compared.

| Rows | Count | With a board on both sides | Mean routed % v1.0.0 | Mean routed % now | Fully routed v1.0.0 | Fully routed now | DRC errors v1.0.0 | DRC errors now | Hard rules v1.0.0 | Hard rules now |
|---|---|---|---|---|---|---|---|---|---|---|
| place rows | 36 | 19 | 85.74 | 86.4 | 5 | 5 | 7 | 0 | 1 | 0 |
| route rows | 39 | 22 | 88.16 | 89.14 | 10 | 10 | 56 | 45 | 0 | 0 |
| all rows | 75 | 41 | 87.04 | 87.87 | 15 | 15 | 63 | 45 | 1 | 0 |

Most rows moved by less than a point, so a before and after picture of most boards looks the same; the picture at the top is the biggest gain of the run (`foc_g431.route`), not a typical row. The two next-biggest gains (`esc_rev1.place`, +9.01 points, and `pw_foc_drive.route`, +3.13) are in `docs/v2/images/final_gain_2.png` and `final_gain_3.png`.

![Routed % row by row: v1.0.0's mark and v2's](docs/v2/plots/final_routed.png)

*Routed % row by row: v1.0.0's mark and v2's*

![The feature tests: scenes that came out as expected, feature by feature](docs/v2/plots/features.png)

*The feature tests: scenes that came out as expected, feature by feature*

![A nudge opens a path: before, the connection cannot pass between C7 and the board edge; after, C7 moved 0.1 mm and the connection is routed](docs/v2/images/features_f5_nudge_opens_a_path.png)

*One of the 37 feature scenes, a small board made for that feature (not a benchmark row): the connection /SENSE cannot pass between C7 and the board edge (0.5 mm where 0.6 mm are needed); pcbx moves C7 by 0.1 mm and routes it, and KiCad names no new error.*


**The holdout.** Two boards nobody had opened - librevna (a vector network analyser) and bitaxe_ultra - were run once, on the released head. bitaxe_ultra: 87.54 % of the connections routed from the designer's placement, 83.04 % from an empty board. librevna: 58.96 % from the designer's placement; from an empty board the placer put none of its parts on the board (1.43 %). No hard rule was broken on any of the four rows. v1.0.0 was not run beside them - against v1.0.0 the holdout is NOT MEASURED; the designers' own layouts of the two boards were judged beside, and the PC was not alone during the run (`REPORT.md` section 4). (v1's two holdout boards are rows of the benchmark now.)

The full report, row by row, with every feature's test and what still fails: `REPORT.md` (`REPORT.pdf`).

## Known limits


- **Dense real boards** are still the weak spot: in the final run the rows with a board on both sides came out at 80.09 % of the connections routed on average with v2 as it was frozen and 79.92 % with v1.0.0 - a board from pcbx usually needs finishing by hand. The designers' own layouts of these boards have 94.56 % on the 50 rows that have one (v1.0.0 79.92 %, v2 80.09 % on the same rows).
- **The placer can give up a whole board:** on one of the two holdout boards, a dense RF design, `pcbx place` put none of the parts on the board inside the hour and said so for each (`place it by hand, or give the board more room`).
- **Areas (F1):** an area is accepted only when it has been routed in fact and KiCad's DRC agrees. By that proof 2 of 15 blocks of the benchmark's boards are giant ICs; a controller's block (56 pins at 0.4 mm pitch, with its crystal) does not prove. Define, place, prove and join are separate commands (and buttons): no single command runs the whole chain, and a channel or via site through an area (`pcbx area reserve`) is switched off. On a board that came routed nothing takes the old copper off an area - the commands say so.
- **Power regions (F2), fan-out (F3), length tuning (F4)** run as their own commands on demand (`pcbx power build`, `pcbx fanout run`, `pcbx tune run`). Inside `pcbx route` and `pcbx all`, fan-out before the router and the meanders are switched OFF and a parted pour is not joined again. The placer is v1's: a controller's pins fanned out before its block is placed (the bundle) gained on two known boards and lost on a new one, and is switched OFF. A BGA is not fanned out. A net that lacks the room for its meander is named with the room it needs; no part is moved for it.
- **Small part adjustments (F5)** are called by the area proof and by hand (`pcbx nudge open`), not by the board-level job.
- **The plugin (F6)** is tested in KiCad 9.0.6's own Python with the real engine, and a person has run place and route from its button in an open KiCad 9.0.6; not every classic dialog has been clicked through by hand. KiCad 10 is untested. Developed on Windows only. A calculated value has a floor and no ceiling.
- **Time:** a dense board needs its minutes (v1.0.0's own row of an STM32H743 flight controller takes 38 minutes for 77 % routed). With a limit too short `pcbx route` gives the board back unrouted and says so in its one line; the plugin proposes the limit a board needs.
- **Rows that end at their time limit depend on the clock:** one row read 25.82 % routed with six processes at once and 58.61 % with three. The benchmark compares such rows only as pairs run at one clock.
- **Power-width rule (from v1, unchanged):** on a dense power board (the ESC of the benchmark) the power nets cannot meet the width rule at the board's size, and pcbx lays no narrower copper: a run its judge refuses gives the board back and says why.
- **Crosstalk rule (from v1, unchanged):** it reads parallel runs on neighbouring signal layers only, nothing on one layer.
- **From a clone:** install and the commands of this README work; the tests that read the designers' original boards, the external routers and the stored judge results cannot run - those files are not published.

## How it was built

Built with AI agents in six roles - a coordinator, three builders and two checkers - on one PC, from 2026-12-07 00:30 on. Builders wrote the code and its tests; a change entered the tree only with the stamp of a different agent, and a change that alters what the engine does sits behind a switch that stays off until its benchmark rows have run at night with the PC alone. In figures: 260 tasks, 259 verdicts of the checkers (12.7 % sent a change back), 3516 hidden jobs, 18 timed benchmark runs over 58.1 hours. How it went, with what the method caught: `REPORT.md` section 6.

## Layout

    pcbx/            the tool: rules, route, place, checker, plugin - and v2's area, power, fanout, tune, nudge, params
    knowledge/       rules, cases, preferences, the kept switches (improvements.yaml), research notes
    bench/           the benchmark: boards, the runner, the floor, the feature scenes (bench/features)
    tests/ run_tests.py   tests
    tools/           the report's tool (make_report.py), the swarm's tool and its dashboard
    results/         the floor, the final run, the holdout
    docs/            pictures and tables of README.md and REPORT.md, v1's documents

## Third-party routers

`pcbx/ext/` holds notes and licences for external routers used as comparison and back ends (Freerouting, fastroute, KiCadRoutingTools, trouting). The Freerouting and fastroute executables are not included; download them from their own projects and see `pcbx/ext/LICENSES.md`.

## Licence

MIT, see `LICENSE`. Third-party licences - the routers, the libraries and every design of other people in the benchmark, each with its source - are in `LICENSES.md`, `pcbx/ext/` and beside each copied board (`SOURCE.json` with its licence text).
