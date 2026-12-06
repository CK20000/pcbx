# pcbx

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

## How it is measured

- **Frozen benchmark:** 39 rows from 21 boards, including three public KiCad boards (`bench/`). Each row is scored by the same judge script that scores the designer's own layout (`bench/score.py`).
- **Holdout:** two further boards were drawn at random and set aside. They are not in this repository and are to be run once, at the end.
- **Improvement loop:** each change is made by one builder behind a switch and judged on every row it can move, on one kept state. It is kept only if the score rises and no board gets worse on DRC errors, routed percentage or a hard rule (`results/loop_*.md`).
- **Knowledge base:** hard rules, weights and models, and cases (each a past failure with its fix), in `knowledge/`.

## Results

Full benchmark runs (total score 0 to 100, `results/history.jsonl`, `results/latest.json`):

| Run | Total score |
|---|---|
| Same boards, tracks stripped, no tool | 19.3 |
| First full run (2 Dec) | 74.5 |
| Baseline after the first kept changes (4 Dec) | 77.5 |
| Designer's own layouts, same judge | 81.5 |

At the 4 Dec baseline, routing scored 78.5 (8 of 21 boards completely routed) and placement 76.4 (5 of 18 complete). Per-row tables: `results/router_benchmark.md`, `results/place_benchmark.md`.

Since then the loop has kept more changes. Seven are kept so far. Their effect is measured row by row, not with a new full run, so the 77.5 above has not been re-measured. Examples from the judged steps (S is the row score):

| Change | Row | Before | After |
|---|---|---|---|
| L-742 (step 3) | `automation.place` | S 58.3 / 57.5, 107 / 112 connections open | S 69.3, 44 open |
| L-751 (step 4) | `pw_foc_drive.place` | S 77.9, 14 open | S 86.9, 3 open |
| L-751 (step 4) | `pw_foc_drive.route` | S 85.2, 8 open | S 85.9, 4 open |

All with DRC and hard-rule counts unchanged. Details and the rules for reading each pair are in `results/loop_step_3.md` and `results/loop_step_4.md`.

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
