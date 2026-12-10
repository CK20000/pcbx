# pcbx

![pcbx placements on three boards](docs/images/title.jpg)

An offline, rule-based placer, router and checker for KiCad 9 boards. pcbx is an expert system: it contains no language model at run time. It is a rule engine over a written knowledge base of layout rules, plus a block placer and a router. It calls KiCad only through `kicad-cli` and KiCad's own Python. Every result is written to a copy in a run folder; the board you give it is never modified.

It started as a side effect of designing a flight controller. Review findings from that board were turned into written rules, the rules into tests, and the tests into a tool that could be measured against the original human layouts.

**Status: experimental. Version 1.0 was closed on 6 Dec 2026; version 2 is in progress and the numbers below are v1's.** All 66 items of the project checklist are verified, the 85 test modules pass (2,130 tests: 2,125 passed, 5 skipped, 0 failed) and the two held-out boards were run once. pcbx is a working tool, not a replacement for a designer: on real, dense boards it is about 10 points behind a human layout and leaves roughly a fifth of the connections unrouted (numbers below). It does not guarantee a routable result, and it was developed and tested on one person's boards, on Windows with KiCad 9.0.6.

## Install

Needs Python 3.12 (64-bit) and KiCad 9.

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt

pcbx finds KiCad through `kicad-cli` (on PATH, in the usual install folders, or set `PCBX_KICAD_CLI=D:\KiCad\bin\kicad-cli.exe`). The external routers are optional and not included; see "Third-party routers".

## Use

    python -m pcbx rules  board.kicad_pro --out out    # classify nets, derive widths / vias / spacing, write rules on a copy
    python -m pcbx route  board.kicad_pro --out out --time-limit 1200
    python -m pcbx place  board.kicad_pro --out out    # block placement: place a block, route it, lock it, next
    python -m pcbx all    board.kicad_pro --out out    # rules, placement and routing in one run
    python -m pcbx check  board.kicad_pcb --out out    # score a board with the judge (add --before <input board> for the hard-rule gate)

- **rules:** classifies every net with a reason, estimates currents, derives track widths and via counts (IPC-2152), impedance and spacing, and decides the layer plan. Your own values win: put `<board name>.pcbx.yaml` beside the project (keys: `knowledge/boards/README.md`).
- **route:** critical nets first (power at the width its current needs, Kelvin pairs, differential pairs, crystals, fast nets on a layer with a reference), then the rest with pcbx's own router or, with `--backend best | freerouting | fastroute | kicadroutingtools | trouting`, an external router whose copper passes an adoption gate. What could not be routed is listed with its blocker in `open_nets.csv`.
- **check:** KiCad's DRC and parity plus engineering checks (reference planes, parallel runs, decoupling distance, loop area, Kelvin sense, current capacity, rails in one piece).
- **KiCad plugin:** a PCB editor toolbar button that runs the same commands on the saved board (`pcbx/plugin/README.md`). It was driven by real clicks in KiCad 9.0.6 once. The box that asks for a board size when the board has no outline was tested only through its code, not in a real KiCad window.

Exit codes: `0` done, nothing open, gate passed; `1` done with open connections or failed checks (a valid result); `2` the input cannot be used; `3` refused by the hard-rule gate (`REFUSED.md` says why); `4` internal error; `5` no closed board outline on Edge.Cuts (place and all only).

Tests: `python run_tests.py --quick` (or without `--quick` for all). These commands were run in the original working folder, not from a fresh clone of this repository.

## Use it inside KiCad (external plugin)

pcbx has a KiCad 9 PCB editor plugin: a **pcbx** button in the toolbar (and under *Tools > External Plugins*) that runs the same engine on the board you have open, as last saved. It needs the Python environment from the install step above.

1. From the repository folder, with the environment active, run `python -m pcbx.plugin.install`. It only prints two commands: a link (recommended) or a copy of `pcbx/plugin/pcbx_kicad` into KiCad's plugin folder, `%USERPROFILE%\Documents\KiCad\9.0\scripting\plugins`. Run one of them in a Command Prompt.
2. Restart KiCad, or use *Tools > External Plugins > Refresh Plugins*. The environment variable `PCBX_HOME` (or `pcbx_home.txt` beside a copied plugin) tells the plugin where this repository is.
3. Save your board, press **pcbx**, and choose **Check**, **Rules**, **Route**, **Place** or **All** (for route, place and all, also a time limit). A window shows the progress and the verdict; **Stop** ends a run.
4. Results are a copy in `<project folder>\pcbx_out\`. Your board is never written. After a route run a button can push the new tracks and vias into the open board.

Details, including the exit codes and the push step: `pcbx/plugin/README.md`. If the board has no closed outline on Edge.Cuts, `place` and `all` stop with exit code 5 and the plugin offers to draw an outline from a size you give.

## How it is measured

- **Frozen benchmark:** 39 rows from 21 boards, including three public KiCad boards (`bench/`). Each row is scored by the same judge script that scores the designer's own layout (`bench/score.py`).
- **Holdout:** two further boards (`sensor_board`, `tinytapeout_rp2040`) were drawn at random on day one and set aside. They are not in this repository. They were run once, on the final tree, on 6 Dec; nothing was changed afterwards. (A test started the evaluation's code by mistake on 1 Dec; it showed nobody anything, and `docs/REPORT.md` section 1 records it.)
- **Improvement loop:** each change is made by one builder behind a switch and judged on every row it can move, on one kept state. It is kept only if the score rises and no board gets worse on DRC errors, routed percentage or a hard rule (`results/loop_*.md`). 17 candidates were judged: 8 kept, 7 not kept, 2 withdrawn before judging.
- **Knowledge base:** 35 hard rules, weights and models, and 161 cases (each a past failure with its fix; 86 have a passing test, the rest are partly tested or still to do), in `knowledge/`.

## Results

Total score (0 to 100) of each full benchmark run (`results/history.jsonl`, `results/latest.json`):

![total score history](docs/images/score-history.png)

| Run | Total score |
|---|---|
| Same boards, tracks stripped, no tool | 19.3 |
| First full run (2 Dec) | 74.5 |
| Last full run of all 39 rows (4 Dec) | 77.5 |
| Designer's own layouts, same judge | 81.5 |

The 77.5 against 81.5 looks closer than it is. Three rows (`pw_test1.route`, `pw_test2.route`, `synth_unknown_parts.route`) are test boards with no real human routing, so the "designer" scores only 20 to 47 there and pcbx wins by default. Without them (36 rows, from `results/latest.json`):

| 36 rows with a real human layout | pcbx | Designers |
|---|---:|---:|
| Mean score | 75.7 | 85.9 |
| Connections routed (mean) | 80.0 % | 99.7 % |
| Rows fully routed with 0 DRC errors | 10 of 36 | - |

pcbx scores higher than the designer on 10 of the 36 rows, but 6 of those are synthetic boards; the real ones are the two small boards `multichannel_mixer` and `pic_programmer`. Route rows alone average 75.1 against 86.0 and place rows 76.4 against 85.8, so the placer is not the only gap. On the 4 Dec run 13 of 39 rows were complete.

![score of every row against the designer](docs/images/plot-score-per-row.png)

![share of connections routed per board](docs/images/plot-routed-per-board.png)

`video_4layer` reads 0 % routed because KiCad lists at most 499 open connections; by the run's own count about 30 % of its 1,458 connections were routed.

**Routing on the designer's own placement is competitive with open-source routers.** On the 21 route rows of the 2 Dec router benchmark (`results/router_benchmark_external_k301.md`): pcbx's own router 75.1, the best of four open-source routers 75.4, Freerouting alone 74.6, designers 77.9.

### Holdout (run once, 6 Dec 2026, final tree)

| Row | pcbx score | Designer score | Routed % | Open | DRC errors (pcbx / designer) |
|---|---:|---:|---:|---:|---:|
| `sensor_board.route` | 91.2 | 93.9 | 100.0 | 0 | 0 / 0 |
| `sensor_board.place` (place + route) | 90.5 | 93.9 | 97.3 | 4 | 0 / 0 |
| `tinytapeout_rp2040.route` | 81.1 | 80.6 | 85.6 | 72 | 0 / 75 |
| `tinytapeout_rp2040.place` | no result | 80.6 | - | - | - / 95 |

The three scored rows average 87.6 against 89.4 for the designers; the runner counts the missing row as zero and reports 65.7 over four rows. How to read it:

- `sensor_board`: 91 against 94, fully routed with no DRC error on the route row. This is a good result.
- `tinytapeout_rp2040.route` scores above the designer only on the scoring rules: pcbx left 72 connections unrouted, while the designer's board has one open connection but 75 DRC errors, which the score punishes more.
- `tinytapeout_rp2040.place` has no result because pcbx's own outline check (added the same morning) stopped with exit code 5: "draw a closed board outline on Edge.Cuts first", gap 9.24 mm. The check does not count footprint drawings on Edge.Cuts (nine on this board), so it may have refused a board KiCad accepts. This is a limit of the check, not a measured placement failure. The builder and the checker had named this limit when the check was built, and it was not fixed before the run (decision D-447).

| sensor_board, input | sensor_board, routed by pcbx |
|---|---|
| ![sensor_board input](docs/images/holdout-sensor-route-before.jpg) | ![sensor_board routed](docs/images/holdout-sensor-route-after.jpg) |

The two holdout boards are no longer unseen, since their pictures are in the report; a later round needs new set-aside boards. `boards_new/` in the original working folder holds ten open-source sample boards collected for that; they are not in this repository.

### The flight controller, routed by pcbx

The H743 flight controller is one of the dense boards where pcbx is far behind: route row 77.1 against 95.6 for the human layout, 77 % routed, 114 open (4 Dec run).

| Input (tracks removed) | Routed by pcbx |
|---|---|
| ![H743 input](docs/images/h743-route-before.jpg) | ![H743 routed](docs/images/h743-route-after.jpg) |

### Benchmark table: route rows (21), 4 Dec baseline

Each board has its tracks removed and is routed again; "Designer score" is the same judge on the original layout.

| Row | pcbx score | Designer score | Routed % | Open connections | DRC errors | Hard-rule breaks |
|---|---:|---:|---:|---:|---:|---:|
| `automation.route` | 72.6 | 84.9 | 82.0 | 62 | 0 | 0 |
| `complex_hierarchy.route` | 89.4 | 93.1 | 100.0 | 0 | 0 | 0 |
| `ecc83_tube_amp.route` | 96.9 | 98.3 | 100.0 | 0 | 0 | 0 |
| `esc_rev1.route` | 48.3 | 82.4 | 65.2 | 85 | 42 | 0 |
| `foc_g431.route` | 37.2 | 72.6 | 47.3 | 127 | 11 | 0 |
| `h743_fc.route` | 77.1 | 95.6 | 77.0 | 114 | 0 | 0 |
| `multichannel_mixer.route` | 81.1 | 79.1 | 97.0 | 6 | 0 | 0 |
| `pic_programmer.route` | 79.2 | 73.6 | 92.8 | 9 | 0 | 0 |
| `public_devobordo.route` | 65.1 | 93.0 | 72.8 | 37 | 1 | 0 |
| `public_motormonster.route` | 73.5 | 80.2 | 83.3 | 41 | 0 | 0 |
| `public_rp2040_minimal.route` | 80.2 | 88.5 | 87.8 | 18 | 0 | 0 |
| `pw_foc_drive.route` | 85.2 | 95.1 | 91.7 | 8 | 0 | 0 |
| `pw_test1.route` | 100.0 | 21.7 | 100.0 | 0 | 0 | 0 |
| `pw_test2.route` | 100.0 | 20.3 | 100.0 | 0 | 0 | 0 |
| `royalblue54l_feather.route` | 73.2 | 81.5 | 75.9 | 54 | 0 | 0 |
| `stickhub.route` | 74.1 | 83.6 | 81.4 | 42 | 0 | 0 |
| `synth_g4_6layer.route` | 95.0 | 80.2 | 100.0 | 0 | 0 | 0 |
| `synth_led_2layer.route` | 99.4 | 87.1 | 100.0 | 0 | 0 | 0 |
| `synth_led_6layer.route` | 100.0 | 88.8 | 100.0 | 0 | 0 | 0 |
| `synth_unknown_parts.route` | 96.4 | 46.5 | 100.0 | 0 | 0 | 0 |
| `video_4layer.route` | 23.5 | 89.6 | 0.0 | 499 | 0 | 0 |

### Benchmark table: place rows (18), 4 Dec baseline

Each board is placed again by pcbx (with the routing step of the place-route loop) and judged like the designer's layout.

| Row | pcbx score | Designer score | Routed % | Open connections | DRC errors | Hard-rule breaks |
|---|---:|---:|---:|---:|---:|---:|
| `automation.place` | 58.2 | 84.9 | 69.0 | 107 | 2 | 0 |
| `complex_hierarchy.place` | 92.9 | 93.1 | 100.0 | 0 | 0 | 0 |
| `ecc83_tube_amp.place` | 96.5 | 98.3 | 100.0 | 0 | 0 | 0 |
| `esc_rev1.place` | 50.6 | 82.4 | 52.9 | 115 | 1 | 1 |
| `foc_g431.place` | 68.2 | 72.6 | 70.1 | 72 | 0 | 1 |
| `h743_fc.place` | 66.7 | 95.6 | 72.2 | 138 | 0 | 0 |
| `multichannel_mixer.place` | 93.4 | 79.1 | 97.5 | 5 | 0 | 0 |
| `pic_programmer.place` | 83.2 | 73.6 | 92.8 | 9 | 0 | 0 |
| `public_devobordo.place` | 72.8 | 93.0 | 74.3 | 35 | 0 | 0 |
| `public_motormonster.place` | 74.6 | 80.2 | 81.4 | 46 | 0 | 2 |
| `public_rp2040_minimal.place` | 71.7 | 86.0 | 77.0 | 34 | 0 | 0 |
| `pw_foc_drive.place` | 77.9 | 95.1 | 85.4 | 14 | 0 | 0 |
| `royalblue54l_feather.place` | 70.8 | 81.5 | 74.1 | 58 | 0 | 0 |
| `stickhub.place` | 72.9 | 83.6 | 77.9 | 50 | 0 | 0 |
| `synth_g4_6layer.place` | 99.2 | 80.2 | 100.0 | 0 | 0 | 0 |
| `synth_led_2layer.place` | 99.4 | 87.1 | 100.0 | 0 | 0 | 0 |
| `synth_led_6layer.place` | 100.0 | 88.8 | 100.0 | 0 | 0 | 0 |
| `video_4layer.place` | 25.9 | 89.6 | 0.0 | 499 | 0 | 0 |

Per-row detail with the individual engineering checks: `results/latest.json`. Older tables: `results/router_benchmark.md`, `results/place_benchmark.md`.

### After the 4 Dec run: the loop's last changes

The five changes kept after the 4 Dec run (L-742, L-740 with switch L-726, L-736, L-751, L-702) were judged as pairs on single rows. Their gains add up to +1.108 on the mean of the 39 rows, which would be about 78.6. **That figure is a sum of pairs and was never measured in one run**: a full run of the 39 rows takes six to eight hours and was not made after the loop. Three of the eight kept changes (L-722, L-725, L-734) were judged before the 4 Dec run, so they are already inside 77.5. The largest later gain is L-702, a second router run on two-layer boards (+0.480 on the mean, +18.7 points over twelve rows; the row `public_devobordo.route` got 1.6 points worse). L-756 was judged on the last day and not kept (-12.8 over seven rows).

![judged gain of each loop candidate](docs/images/plot-loop-gain.png)

Examples from the judged steps (S is the row score):

| Change | Row | Before | After |
|---|---|---|---|
| L-742 (step 3) | `automation.place` | S 58.3 / 57.5, 107 / 112 connections open | S 69.3, 44 open |
| L-751 (step 4) | `pw_foc_drive.place` | S 77.9, 14 open | S 86.9, 3 open |
| L-751 (step 4) | `pw_foc_drive.route` | S 85.2, 8 open | S 85.9, 4 open |

All with DRC and hard-rule counts unchanged. Details: `results/loop_step_3.md` to `results/loop_step_6.md`. Several further changes are in the tree but switched off, because they were not judged before the loop closed; `PCBX_TRY=<ids>` turns one on (list in `docs/REPORT.md`).

Project progress at the close (66 of 66 checklist items verified). This shows the checklist, not how good the tool is:

![progress dashboard](docs/images/progress-dashboard.png)

## Version 2: in progress

Version 2 started on 6 Dec 2026 in a separate working folder; v1.0.0 stays the tagged, measured state described above. The plan has 51 items in six features and is due to end on 11 Dec 2026 with a final benchmark run, one run of two new set-aside boards and a report. Snapshot from **10 Dec 2026, 13:38 (UTC+5:30)**: **38 of 51 plan items done (70.8 % weighted by phase, 82.2 % by linked tasks)**.

![v2 plan progress by phase](docs/images/v2-progress-dashboard.png)

![v2 plan items done over time](docs/images/v2-progress-timeline.png)

This percentage measures the plan, not how good the tool is: v1 reached 100 % of its plan and still trailed human layouts by about 10 points on real boards. Nothing in v2 has been measured against the benchmark or the holdout yet; the features are what is being built, not results.

| Feature | What it is | Items done |
|---|---|---|
| F1 Area batch placement | You draw an area and pick its parts by block, sheet or reference list; the parts are placed with the routing between and out of them. Each routable area then acts like a large IC with pins for the top-level routing. | 4 of 6 |
| F2 Power region manager | A plane is chosen for each power net, and a power region follows the vias so one lies right under every via that needs it. | 2 of 4 |
| F3 IC fan-out inward | Pins of an IC fan out inward under the body, then through a via. | 3 of 3 |
| F4 Length tuning | High-speed groups (USB, video and similar) are found automatically and their lengths matched. | 3 of 4 |
| F5 Small part adjustments | Parts move slightly when a path cannot be routed: path first, space second. | 1 of 2 |
| F6 Flexible interface | Every routing parameter is chosen automatically, and can be overridden, in a KiCadRoutingTools-like dialog with areas. | 3 of 4 |

## What it produces

Placement results on the benchmark boards (each coloured region is one block; fixed connectors stay grey):

| stickhub | devobordo (public board) |
|---|---|
| ![stickhub placement](docs/images/placement-stickhub.png) | ![devobordo placement](docs/images/placement-devobordo.png) |

A larger benchmark board, the automation board (92.4 x 113.4 mm, 143 parts), front and back copper:

![automation board layers](docs/images/placement-automation.jpg)

## Known limits

- **Dense real boards:** about 10 points behind the designers and roughly 80 % of connections routed, so a board from pcbx usually needs finishing by hand. The placer is the weaker half. There is no routability guarantee; the escape check is a sufficient test with a false-alarm rate, not a proof.
- **Outline stop:** `place` and `all` refuse a board whose outline closes only together with footprint drawings on Edge.Cuts. Drawing the missing piece on Edge.Cuts and running again works on a toy board. A fix was written and unit-tested in a copy but is not in the tree.
- **ESC power-width rule:** on a dense power board the power nets cannot meet the width rule at the board's size, and pcbx refuses to lay narrower copper. The designer's own ESC layouts fail the same check, so this needs a design decision.
- **No full re-run after the loop:** 77.5 is from 4 Dec; later gains are single-row comparisons and the holdout rows ran once each, so how much a row moves between runs is not known. Several rows are noisy (KiCad's zone fill differs between runs on some boards).
- **Crosstalk rule:** it only covers nets stacked on neighbouring layers.
- **Plugin:** the outline-size box was never seen in a real KiCad window. KiCad 10 is untested. Developed on Windows only.

## How it was built

Built with AI agents in six roles (a coordinator, three builders and two checkers). Builders wrote code, about 63,000 lines in the engine and 47,000 lines of tests; checkers measured it with their own scripts; a change was kept only when the judge said so. Models used included GPT Astra 6.2 and Claude Fable 5.2. Logs: `docs/REPORT.md` (the full final report, in text), `docs/IMPROVEMENTS.md`.

## Layout

    pcbx/        the tool (rules, route, place, checker, plugin)
    knowledge/   rules, cases, preferences
    bench/       frozen benchmark, scoring, boards
    tests/ run_tests.py   tests
    results/     benchmark and loop results
    docs/        report, plan, acceptance, findings

## Third-party routers

`pcbx/ext/` holds notes and licences for external routers used as comparison and back ends (Freerouting, fastroute, KiCadRoutingTools, trouting). The Freerouting and fastroute executables are not included; download them from their own projects and see `pcbx/ext/LICENSES.md`.

## Licence

MIT, see `LICENSE`. Third-party licences are in `LICENSES.md` and `pcbx/ext/`.
