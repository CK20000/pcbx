# pcbx

![pcbx placements on three boards](docs/images/title.jpg)

An offline, rule-based placer, router and checker for KiCad 9 boards. pcbx is an expert system: it contains no language model at run time. It is a rule engine over a written knowledge base of layout rules, plus a block placer and a router. It calls KiCad only through `kicad-cli` and KiCad's own Python. Every result is written to a copy in a run folder; the board you give it is never modified.

It started as a side effect of designing a flight controller. Review findings from that board were turned into written rules, the rules into tests, and the tests into a tool that could be measured against the original human layouts.

**Status: experimental, work in progress (6 Dec 2026).** Phases 0 to 6 of the plan are done and verified; the self-improvement loop (phase 7) is running and the final holdout run has not been made. The project checklist stood at 60 of 66 items verified (88.7 %) on 5 Dec. pcbx does not guarantee a routable result, and it was developed and tested on one person's boards, on Windows with KiCad 9.0.6.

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
- **KiCad plugin:** a PCB editor toolbar button that runs the same commands on the saved board (`pcbx/plugin/README.md`). It has been tested below the button; the button itself has not been tested on a screen.

Exit codes: `0` done, nothing open, gate passed; `1` done with open connections or failed checks (a valid result); `2` the input cannot be used; `3` refused by the hard-rule gate (`REFUSED.md` says why); `4` internal error.

Tests: `python run_tests.py --quick` (or without `--quick` for all). These commands are from the project's own notes and have been run in the original working folder, not yet from a fresh clone of this repository.

## Use it inside KiCad (external plugin)

pcbx has a KiCad 9 PCB editor plugin: a **pcbx** button in the toolbar (and under *Tools > External Plugins*) that runs the same engine on the board you have open, as last saved. It needs the Python environment from the install step above.

1. From the repository folder, with the environment active, run `python -m pcbx.plugin.install`. It only prints two commands: a link (recommended) or a copy of `pcbx/plugin/pcbx_kicad` into KiCad's plugin folder, `%USERPROFILE%\Documents\KiCad\9.0\scripting\plugins`. Run one of them in a Command Prompt.
2. Restart KiCad, or use *Tools > External Plugins > Refresh Plugins*. The environment variable `PCBX_HOME` (or `pcbx_home.txt` beside a copied plugin) tells the plugin where this repository is.
3. Save your board, press **pcbx**, and choose **Check**, **Rules**, **Route**, **Place** or **All** (for route, place and all, also a time limit). A window shows the progress and the verdict; **Stop** ends a run.
4. Results are a copy in `<project folder>\pcbx_out\`. Your board is never written. After a route run a button can push the new tracks and vias into the open board.

Details, including the exit codes and the push step: `pcbx/plugin/README.md`. The toolbar button has been tested through the same code path but not yet pressed on a screen.

## How it is measured

- **Frozen benchmark:** 39 rows from 21 boards, including three public KiCad boards (`bench/`). Each row is scored by the same judge script that scores the designer's own layout (`bench/score.py`).
- **Holdout:** two further boards were drawn at random and set aside. They are not in this repository and are to be run once, at the end.
- **Improvement loop:** each change is made by one builder behind a switch and judged on every row it can move, on one kept state. It is kept only if the score rises and no board gets worse on DRC errors, routed percentage or a hard rule (`results/loop_*.md`).
- **Knowledge base:** hard rules, weights and models, and cases (each a past failure with its fix), in `knowledge/`.

## Results

Total score (0 to 100) of each full benchmark run (`results/history.jsonl`, `results/latest.json`):

![total score history](docs/images/score-history.png)

| Run | Total score |
|---|---|
| Same boards, tracks stripped, no tool | 19.3 |
| First full run (2 Dec) | 74.5 |
| Baseline after the first kept changes (4 Dec) | 77.5 |
| Designer's own layouts, same judge | 81.5 |

At the 4 Dec baseline, routing scored 78.5 (8 of 21 boards completely routed) and placement 76.4 (5 of 18 complete).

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

### Since the baseline

The loop has kept more changes. Seven are kept so far. Their effect is measured row by row, not with a new full run, so the 77.5 above has not been re-measured. Examples from the judged steps (S is the row score):

| Change | Row | Before | After |
|---|---|---|---|
| L-742 (step 3) | `automation.place` | S 58.3 / 57.5, 107 / 112 connections open | S 69.3, 44 open |
| L-751 (step 4) | `pw_foc_drive.place` | S 77.9, 14 open | S 86.9, 3 open |
| L-751 (step 4) | `pw_foc_drive.route` | S 85.2, 8 open | S 85.9, 4 open |

All with DRC and hard-rule counts unchanged. Details and the rules for reading each pair are in `results/loop_step_3.md` and `results/loop_step_4.md`.

Project progress on 5 Dec (60 of 66 checklist items verified):

![progress dashboard](docs/images/progress-dashboard.png)

## What it produces

Placement results on the benchmark boards (each coloured region is one block; fixed connectors stay grey):

| stickhub | devobordo (public board) |
|---|---|
| ![stickhub placement](docs/images/placement-stickhub.png) | ![devobordo placement](docs/images/placement-devobordo.png) |

A larger benchmark board, the automation board (92.4 x 113.4 mm, 143 parts), front and back copper:

![automation board layers](docs/images/placement-automation.jpg)

## Known limits

- No routability guarantee. The escape check is a sufficient test with a false-alarm rate, not a proof.
- The ESC power-width rule is not implemented.
- Holdout not yet run. KiCad 10 untested. Developed on Windows only.
- Several benchmark rows are noisy (KiCad's zone fill differs between runs on some boards), so small score differences on a single row are not evidence.

## How it was built

Built with AI agents in six roles (a coordinator, three builders and two checkers). Builders wrote code; checkers measured it with their own scripts; a change was kept only when the judge said so. Models used included GPT Astra 6.2 and Claude Fable 5.2. Logs: `docs/REPORT.md`, `docs/IMPROVEMENTS.md`.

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
