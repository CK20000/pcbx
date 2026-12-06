# pcbx

An offline, rule-based placer, router and checker for KiCad 9 boards. pcbx is an expert system: it contains no language model at run time. It is a rule engine over a written knowledge base of layout rules, plus a block placer and a router. It calls KiCad only through `kicad-cli` and KiCad's own Python. Every result is written to a copy in a run folder; the board you give it is never modified.

It started as a side effect of designing a flight controller. Review findings from that board were turned into written rules, the rules into tests, and the tests into a tool that could be measured against the original human layouts.

**Status: experimental.** The numbers below are from a frozen benchmark, not a guarantee. pcbx does not guarantee a routable result, and it was developed on one person's boards.

## Commands

    python -m pcbx rules  board.kicad_pro --out out    # classify nets, derive widths / vias / spacing, write rules on a copy
    python -m pcbx route  board.kicad_pro --out out    # route
    python -m pcbx place  board.kicad_pro --out out    # block placement
    python -m pcbx all    board.kicad_pro --out out    # place, route, lock loop
    python -m pcbx check  board.kicad_pro              # score a board with the judge

A KiCad plugin (PCB editor toolbar) is in `pcbx/plugin/`.

## How it is measured

- **Frozen benchmark:** 39 rows from 21 boards, including three public KiCad boards (`bench/`). Each row is scored by the same judge script that scores the designer's own layout (`bench/score.py`).
- **Holdout:** two further boards were drawn at random and set aside. They are not in this repository and are to be run once, at the end.
- **Improvement loop:** each change is made by one builder behind a switch and judged by a full benchmark. It is kept only if the total score rises and no board gets worse on DRC errors, routed percentage or a hard rule (`results/loop_*.md`).
- **Knowledge base:** hard rules, weights and models, and cases (each a past failure with its fix), in `knowledge/`.

## Results (4 Dec 2026 run, `results/latest.json`)

| Run | Total score (0-100) |
|---|---|
| Same boards, tracks stripped, no tool | 19.3 |
| First full run (2 Dec) | 74.5 |
| Latest full run (4 Dec) | 77.5 |
| Designer's own layouts, same judge | 81.5 |

Routing scores 78.5 with 8 of 21 boards completely routed; placement scores 76.4 with 5 of 18 complete. Per-row tables: `results/router_benchmark.md`, `results/place_benchmark.md`.

## Known limits

- No routability guarantee. The escape check is a sufficient test with a false-alarm rate, not a proof.
- ESC power-width rule is not implemented.
- Holdout not yet run. KiCad 10 untested.

## How it was built

Built with AI agents in six roles (a coordinator, three builders and two checkers). Builders wrote code; checkers measured it with their own scripts; a change was kept only when the judge said so. Models used included GPT Astra 6.2 and Claude Fable 5.2. Logs: `docs/REPORT.md`, `docs/IMPROVEMENTS.md`.

## Layout

    pcbx/        the tool (rules, route, place, checker, plugin)
    knowledge/   rules, cases, preferences
    bench/       frozen benchmark, scoring, boards
    tests/ run_tests.py   tests (python run_tests.py)
    results/     benchmark and loop results
    docs/        report, plan, acceptance, findings

## Third-party routers

`pcbx/ext/` holds notes and licences for external routers used as comparison and back ends (Freerouting, fastroute, KiCadRoutingTools, trouting). The Freerouting and fastroute executables are not included; download them from their own projects and see `pcbx/ext/LICENSES.md`.

## Licence

Choose a licence for this repository before publishing (none is set). Third-party licences are in `LICENSES.md` and `pcbx/ext/`.
