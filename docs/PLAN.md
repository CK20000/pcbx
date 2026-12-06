# PLAN - pcbx, an offline expert-system placer + router for KiCad

Written 2026-12-01 by the COORDINATOR after reading the owner's notes (STEP 0). The task is in
`docs/TASK_BRIEF.md`, the three-chat working mode in `docs/SWARM_BRIEF.md`. Only the coordinator edits this file.

## 1. What is built

`pcbx rules | place | route | check | all <project.kicad_pro>` and a KiCad PCB-editor toolbar button on the same
engine. It reads a KiCad project, classifies the nets from the schematic, derives rules, places block by block
(place, route, lock), routes, and has every result judged by KiCad's own DRC plus engineering checks. No AI, no
internet at run time, Python 3.12 with pinned wheels in `vendor/wheels`, KiCad 9.0.6 found through `kicad-cli`
(KiCad 10 files are read through the same lossless reader; KiCad 10 itself is not installed here, so it is untested).

## 2. What the notes say (the short form; the long form is `knowledge/`)

1. **Place-all-then-route failed.** H743: 326 open -> 89 -> 61 and stalled; 24 ends boxed in with no via site,
   7 with no reachable via site, 30 with no common path (`sources/FC/H743_FC/ROUTING_LESSONS.md:3`,
   `validation/ROUTING_BLOCKERS.csv`). The restart block by block reached 23, an autorouter run (locked copper,
   one adopted run of ten) and "path first, room second" nudging the rest.
2. **Via sites are the scarce resource, not tracks** (`ROUTING_LESSONS.md:12`). Reserve escapes first.
3. **Power belongs in planned regions**, one piece each, never as wide tracks through the signal field
   (`ROUTING_LESSONS.md:13`, `:68`; `LAYOUT_NOTES.md:137`). KiCad's fill is the judge of a region
   (`FAILURE_LOG.md:113`, `:115`).
4. **Every signal layer needs a reference next to it** (`FINDINGS.md:193`); fast nets were moved off In4 at a
   cost of length and vias (`REV_B_LOG.md:165`).
5. **Small transactions with an exact check and a per-net regression check** worked; a raster margin, a missing
   hole list or a solid-drawn keep-out made the tool lie (`ROUTING_LESSONS.md:27-29`, `:34`).
6. **The rules DRC enforces live in the .kicad_dru** (`ROUTING_LESSONS.md:11`).
7. **ESC:** the commutation loop is package-limited once the board share is small (5.5 of 6.7 nH), phase W showed
   what a missing local capacitor and a single strip cost (11.4 nH), Kelvin taps inside the shunt pads work, the
   ground is a star with moats (`sources/simulation/PCB_REPORT.md:104`, `:133`, `:512`).
8. **kicad_plugin** already has a KiCad reader, a schematic reader and a part classifier driven by
   `models/parts.yaml` (40 part classes) that were proven on 13 boards: reused, not rewritten.

## 3. Architecture

```
            .kicad_pro  .kicad_sch  .kicad_pcb  .kicad_dru          knowledge/*.yaml
                 |           |           |           |                     |
   pcbx.kfile / pcbx.sexpr (lossless, byte-identical round trip)      pcbx.knowledge
                 |           |           |
          pcbx.project  (one object: files, stackup, rules in force, KiCad found by kicad-cli)
                 |
   +-------------+--------------+----------------+-----------------+------------------+
   |             |              |                |                 |                  |
 netlist     pcbx.board      rules/           route/            place/           checker/   (CHECKER-V)
 classify    Board model     currents         grid, search      blocks           drc (kicad-cli)
 (twin part  pads, tracks,   ipc2152          critical nets     layer plan       E1..E21 checks
  classes)   vias, zones,    impedance        backends          escape           regress + gate
             edit + undo     spacing          rip-up, recovery  place-route-lock
   |             |           emit .pro/.dru       |                 |                  |
   +-------------+--------------+----------------+-----------------+------------------+
                 |
        run folder: board COPY, report.md, deviations.csv, open_nets.csv, before/after images
                 |
        bench/score.py (frozen): KiCad DRC + check.json -> score.json        results/ (CHECKER-B)
```

- **One board model** (`pcbx.board.Board`) is the data format between all modules: read from the file by the
  lossless reader, edited through `add_track / add_via / add_zone / move_footprint / remove / mark / undo`, written
  back through the same tree, so untouched text stays byte-identical. KiCad's own Python is used only where only
  KiCad can do the job: zone fill, Specctra DSN / SES, moving and flipping footprints.
- **The judge is outside the engine.** `pcbx/checker/` is written by CHECKER-V; the frozen `bench/score.py`
  runs KiCad's DRC itself and takes the engineering checks from the checker's `check.json`.
- **Knowledge is data.** Hard rules, weights, recovery steps and cases are YAML with a source on every entry.
- Interfaces between the modules: `swarm/INTERFACES.md`.

## 4. Roles (swarm mode)

| Role | Writes | Does |
|---|---|---|
| COORDINATOR (this chat) | everything shared: `PLAN.md`, `STATE.md`, `DECISIONS.md`, `PROGRESS.json`, `IMPROVEMENTS.md`, `ACCEPTANCE.md`, `HOLDOUT.md`, `knowledge/`, `swarm/`, `tools/`, `tests/`, `run_tests.py`, `boards/`, `bench/score.py`, and before READY the foundation in `pcbx/` | STEP 0, reader / writer and board model, frozen benchmark, acceptance, scoring, interfaces; afterwards tasks, knowledge, conflicts, keep / revert decisions |
| BUILDER-A | its modules in `pcbx/` (run frame, netlist, classifier, rules engine, layer plan, router), `STATE_BUILDER-A.md` | rules chain and router core: classifier, currents, rules engine, own router core, critical-net engine, rip-up and recovery, `pcbx route` |
| BUILDER-B | the width / impedance / spacing maths, `pcbx/ext/`, the external modules of `pcbx/route/backends/`, `STATE_BUILDER-B.md` | widths and external routers (Freerouting, KiCadRoutingTools, survey of the others); helps BUILDER-A on router tasks when asked |
| BUILDER-C | `pcbx/place/`, `pcbx/escape.py`, `pcbx/congestion.py`, `pcbx/plugin/`, `STATE_BUILDER-C.md` | placer: placement groundwork, blocks, escape / routability checker, place-route-lock loop, the KiCad plugin |
| CHECKER-V | `pcbx/checker/` (not `batch/`), `results/judge/`, `results/verify/`, `STATE_CHECKER-V.md` | the checks and the gate (the judge), judge inputs, independent verification of every BUILDER task and of every phase |
| CHECKER-B | `bench/` (not the frozen files), `results/`, `pcbx/checker/batch/`, `STATE_CHECKER-B.md` | benchmark runner and queue, baseline of the human layouts, all full benchmarks and the scoring runs, the holdout once at the end |

Six chats since the owner's swarm change of 2026-12-01 04:35 (before: one BUILDER, one CHECKER; the owner's words
are at the end of `docs/SWARM_BRIEF.md`, the write areas in `swarm/INTERFACES.md` 0 and 0.1). The shared modules
of `pcbx/` (the foundation, the backend discovery) change only through the coordinator.

Communication only through `swarm/` (`python tools/swarm.py ...`). Every finished BUILDER task is verified by a
CHECKER with its own measurement, by the same five rules and never with its own benchmark numbers as the proof
(`swarm/INTERFACES.md` 10). Since the owner's order of 2026-12-01 23:34 verification is UNIVERSAL: EITHER checker
verifies any BUILDER task. There is one queue, oldest first (`python tools/swarm.py tasks --unverified`); a checker
with nothing of its own to run - and, for CHECKER-B, no queued benchmark - claims the oldest waiting one before it
starts (`verify-claim`), only the claimer gives the verdict, and a failed one goes back to the same checker unless it
is busy. The file areas stay (CHECKER-V: the judge, `results/judge/`, `results/verify/`; CHECKER-B: `bench/`,
`results/`, the benchmarks, the holdout); each writes its verification script in its own area and the report in
`results/verify/<task>.md`. Full benchmarks keep priority for CHECKER-B, and from the moment the improvement loop
starts it takes no new verification. `swarm/TASKS.json` records who verified each task (`python tools/swarm.py
verified`). A phase is done only when it has been verified against `ACCEPTANCE.md` - the phase verifications (K-101,
K-302, K-401, K-502, K-601) stay with CHECKER-V alone, because they rest on CHECKER-B's benchmark runs. Keep / revert
in the improvement loop is decided from CHECKER-B's numbers.

Who waits for whom (the dependencies of `swarm/TASKS.json`, unchanged by the swarm change):

    BUILDER-A   B-102 classifier -> B-103 currents -> B-105 rules engine -> B-301 router core -> B-303 critical nets
                -> B-304 rip-up / recovery -> B-305 pcbx route
    BUILDER-B   B-302 external routers (now) .................................. feeds B-305; then helps A on request
    BUILDER-C   B-500 groundwork (now), B-600 plugin shell (now); B-501 blocks after B-102; B-401 escape checker
                after B-301; B-502 placer loop and B-601 plugin after B-305
    CHECKER-V   K-204 ... K-209 checks and gate; K-203 judge inputs after B-103; verification of BUILDER tasks from
                the one queue, and of every phase
    CHECKER-B   K-211 runner taken over (now); K-210 baseline with check.json after K-209; K-301, K-501 full runs;
                verification of BUILDER tasks from the one queue between its runs (none once the loop has started)

## 5. Phases

| # | Phase | Usable result | Who | Done when |
|---|---|---|---|---|
| 0 | Notes, plan, knowledge base, boards, acceptance, holdout, dashboard, swarm set-up | this file, `knowledge/`, `boards/`, `bench/`, `ACCEPTANCE.md`, `HOLDOUT.md`, `swarm/READY.txt` | COORDINATOR | READY written |
| 1 | Reader / writer + classifier + rules engine | `pcbx rules` | COORDINATOR (reader, board model), BUILDER-A, BUILDER-B (maths) | stage "rules" of ACCEPTANCE verified by CHECKER-V |
| 2 | Checker | `pcbx check`, baseline of all human layouts | CHECKER-V (checks), CHECKER-B (baseline) | checks reproduce the cases with numbers from the notes |
| 3 | Router benchmark + critical-net engine | `pcbx route` | BUILDER-A (own router), BUILDER-B (external routers), benchmarks by CHECKER-B, verified by CHECKER-V | stage "route" measured by a full benchmark |
| 4 | Escape / routability checker | `pcbx check --escape`, used by the placer | BUILDER-C, verified by CHECKER-V | H743 checkpoints: CASE-026 |
| 5 | Block placer with place-route-lock | `pcbx place`, `pcbx all` | BUILDER-C, benchmarks by CHECKER-B, verified by CHECKER-V | stage "place + route" measured |
| 6 | KiCad plugin | toolbar button | BUILDER-C, verified by CHECKER-V | same result as the CLI |
| 7 | Self-improvement loop, final holdout run, README, REPORT | improved engine, honest report | loop tasks L-7xx: the three BUILDERs, judged by CHECKER-B's full benchmark, kept or reverted by the coordinator; holdout: CHECKER-B | loop closed (5 loop tasks in a row without gain, or 2026-12-03 12:00), holdout run once and reported, README and REPORT final |

Phases 1 (BUILDER-A) and 2 (CHECKER-V) run in parallel from READY; since the swarm change the external routers
(BUILDER-B), the placement groundwork and the plugin shell (BUILDER-C) and the runner (CHECKER-B) run beside them.
The self-improvement loop also starts whenever a
phase stalls.

### The improvement loop and the end (owner's instruction of 2026-12-01 05:10; protocol in `swarm/INTERFACES.md` 10.1)

    K-502 (phase 5 verified)
      -> L-701 (BUILDER-A)  L-702 (BUILDER-B)  L-703 (BUILDER-C, after the plugin)      one improvement each:
           hypothesis from the weakest metric of the latest full benchmark (weakness.md)
           -> ONE change behind pcbx.improve.on("L-7xx") -> full benchmark by CHECKER-B (kept state + this change,
              one run at a time, from a snapshot) -> KEPT / REVERTED by the coordinator from CHECKER-B's numbers
           -> lesson into knowledge/ -> the next loop task of that BUILDER is created
      -> C-700: the coordinator closes the loop after 5 loop tasks in a row without gain,
                or at the latest on 2026-12-03 12:00 (+05:30)
      -> K-701: the two holdout boards, once (CHECKER-B)  -> C-701: README.md and REPORT.md final

One full benchmark lasts up to about 9 h in the worst case (26 h of row limits at 3 jobs), so the number of loop
tasks that can be judged before the deadline is small; the three BUILDERs prepare their changes in parallel and
the benchmark queue decides the order.

## 6. What is reused, and from where

| From | What | Used as |
|---|---|---|
| `kicad_plugin/tools/progress_dashboard.py`, `progress_update.py`, `run_progress.bat` | live progress window and its writer | `tools/progress_dashboard.py` (tabs Benchmark / Improvements / Swarm added), `tools/progress_update.py`, `run_progress.bat` |
| `kicad_plugin/twinlib/sexpr.py`, `kicad_pcb.py`, `kicad_sch.py` | proven S-expression reading, pad transforms, arcs, stackup, outline chaining, schematic hierarchy | reference for `pcbx/board.py`; vendored unchanged in `pcbx/twin/` for the classifier |
| `kicad_plugin/twinlib/partlib.py`, `classify.py`, `circuit.py`, `units.py` + `models/parts.yaml` | part classification by data (resistor ... gate_driver, current_sense_amp, mcu), value parsing, pin roles | `pcbx/twin/` (vendored), the base of the net classifier |
| `FC/H743_FC/fc_check.py` | placement checks of one board | generalised in the checker (E4, E6, E7, E19, E20); reproduced in CASE-030 |
| `FC/H743_FC` notes, CSVs, checkpoints | rules, weights, recovery steps, 40 cases, before / after boards | `knowledge/`, `boards/h743_fc_checkpoints/` |
| `FC/.../LAYOUT_NOTES.md:287` | the owner's route cost weights | `knowledge/preferences.yaml` routing.cost_per_net |
| `simulation/PCB_REPORT.md` and its models | loop, Kelvin, star ground, solder model, ESC reference numbers | checks E8, E9, E18; `HR-PWR-05`; CASE-032, 033, 039 |
| KiCad itself | DRC, parity, zone fill, DSN / SES, netlist export, plots | `pcbx/kicad.py` |

Copied files with hashes: `boards/SOURCES.md`. Vendored code keeps a header naming its origin.

## 7. Benchmark and judging (details in ACCEPTANCE.md)

- 20 boards in `boards/` (3 named by the task, 10 kicad_plugin test boards, 4 extra boards found, 3 public
  boards), frozen variants in `bench/boards/`: `route` = human placement, tracks and vias stripped;
  `place` = movable parts unplaced as well. 2 holdout boards are set aside (`HOLDOUT.md`, coordinator and
  CHECKER-B only; what happened to them is in `HOLDOUT_LOG.md`).
- Judge per board: KiCad DRC after a refill (errors, unconnected, parity) run by `bench/score.py` itself, vias
  and track length from the board file, critical-net checks and engineering score from the checker's `check.json`.
- The human original of every board is scored the same way and is the reference.

## 8. Risks, and what is done about them

| Risk | Effect | Measure |
|---|---|---|
| Place + route of real boards (H743, ESC) at human quality in a week is not certain | stage "place + route" may be met only on the smaller boards | staged boards of rising difficulty; honest numbers per board; route-only mode stays useful on its own |
| The placer accepts positions it cannot route | the 61-open story again | HR-METHOD-01/06/07 built into the loop; escape checker (phase 4) before the placer (phase 5) |
| The tool grades itself | meaningless scores | KiCad DRC inside the frozen score; the checker is written by another role than the engine; judge inputs frozen at the baseline |
| External routers (Freerouting needs Java, KiCadRoutingTools has compiled parts) are missing on the PC later | `pcbx route` loses its backend | own router always present as a backend; external tools live in `tools/` with licences; run without a compiler |
| pcbnew's Python API changes with KiCad 10 / 11 | fill and footprint moves break | all KiCad calls in one module (`pcbx/kicad.py`), each a separate process with a version check; geometry never read through pcbnew |
| Three chats write at once | lost edits | ownership by folder, locks for shared files, one writer per file, tasks claimed through `tools/swarm.py` |
| A worker chat stops | claimed tasks hang | heartbeat; claimed tasks go back to todo after 30 min of silence; `STATE_<ROLE>.md` for the replacement |
| Tuning to the benchmark | a tool that only routes these boards | 2 holdout boards, never opened before the end; changes kept only on CHECKER-B's full-benchmark numbers |
| Disk (17 GB free on C: at the start) | the PC fills up | budget 15 GB for ES, in practice below 3 GB: per board only the best and the latest run are kept; `tmp/` cleared after each job |
| Numbers without a source creep in | wrong rules | every knowledge entry cites file:line; ASSUMED is written where it is one; reports take numbers from files |
| Vias of other nets through supply regions (HR-SI-08; the literal rule of the notes closed every region to them - on the H743 route row 473 via sites were left for about 250 vias; **refined by the owner on 2026-12-01**: a via may pass where the region stays one piece, keeps its pads and vias and its necks still carry their current) | a via that splits a region or takes a neck is invisible to KiCad's DRC (FAILURE_LOG.md:113, :115); a region drawn wide still costs via sites (a ring of copper round each via) | judged on KiCad's own fill by the gate (pieces, pads and vias, necks against IPC-2152: K-215); the engine lays such a via only where copper of the net's width lies all round it and takes off what the judge refuses (B-311, B-312); a board-wide supply plane is passed freely (N-021, N-023a); the literal-rule numbers are reported once (REPORT 8); the congestion estimate counts the via sites left after every block (CASE-059) |

## 9. Housekeeping

- `STATE.md` (coordinator) and `STATE_<ROLE>.md` of each worker: done / doing / next, current after every item.
- `DECISIONS.md`: every decision with its reason. `IMPROVEMENTS.md`: every loop iteration, kept or reverted.
- `PROGRESS.json` + `run_progress.bat`: the live window. `python tools/swarm.py status`: the swarm at a glance.
- `python run_tests.py`: all tests of all roles.
