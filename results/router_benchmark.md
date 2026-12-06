# Router benchmark: `pcbx route` per backend on the route rows

Written 2026-12-02T08:23:23+05:30 by `python -m pcbx.checker.batch router-benchmark` (CHECKER-B, task K-301). Every number is taken from the `summary.json` / `run.json` of a run of `bench/run_benchmark.py`: the engine runs `pcbx route --backend NAME` on the frozen route input of each row (the human placement, every track and via removed) inside the row's time limit, and the frozen `bench/score.py` judges what comes back - KiCad's fill, its DRC with schematic parity, `pcbx check`.

Rows: the 21 route rows of `bench/manifest.json`, the same rows and limits for every backend. Backends run in full: `own`, `best`, `freerouting`.

**Load on the PC - every time and every result here was measured under it.** The PC (15.8 GB of memory, 12 logical processors) was shared with five other chats all night; beside a judged run each of them may have one heavy process below 1 GB. A sampler of mine read the PC every 5 minutes (the CPU load Windows reports, free memory, the processes above 150 MB with their command lines). `own` (01:10 - 02:51, 19 samples): CPU 19 - 100 %, mean 63 %; free memory 1447 - 5593 MB; processes of other chats above 150 MB 0 to 4 at a time (mean 2.4), the largest 1338 MB. `best` (02:52 - 04:57, 25 samples): CPU 39 - 100 %, mean 71 %; free memory 1588 - 3795 MB; processes of other chats above 150 MB 0 to 4 at a time (mean 1.9), the largest 741 MB; 3 samples of pool workers counted apart. `freerouting` (04:58 - 07:07, 26 samples): CPU 10 - 99 %, mean 63 %; free memory 1264 - 4974 MB; processes of other chats above 150 MB 0 to 3 at a time (mean 1.6), the largest 1290 MB. `best_again` (07:09 - 07:30, 4 samples): CPU 37 - 80 %, mean 60 %; free memory 3041 - 4575 MB; processes of other chats above 150 MB 0 to 2 at a time (mean 1.0), the largest 353 MB. `own_again` (07:31 - 07:38, 2 samples): CPU 76 - 80 %, mean 78 %; free memory 3130 - 3363 MB; processes of other chats above 150 MB 2 to 3 at a time (mean 2.5), the largest 372 MB. The runner's own watch saw the free memory of the PC go down to 908 MB (own), 1199 MB (best) and 547 MB (freerouting) between the samples. From about 06:39 the owner worked at the PC as well. A time limit is wall-clock time: a result that was cut by its limit depends on this load, and the three runs did not have the same load. Where a chat had more than its one process, or one above 1 GB, is listed in the last note.

## 1. The runs

| Run | own | best | freerouting |
|---|---|---|---|
| Run folder | `results/runs/route_own` | `results/runs/route_best` | `results/runs/route_freerouting` |
| `--backend` | own | best | freerouting |
| Started | 2026-12-02T01:10:34+05:30 | 2026-12-02T02:52:06+05:30 | 2026-12-02T04:58:18+05:30 |
| Finished | 2026-12-02T02:51:16+05:30 | 2026-12-02T04:57:34+05:30 | 2026-12-02T07:07:44+05:30 |
| Wall time min | 101.1 | 125.8 | 129.8 |
| Rows side by side | 3 | 3 | 3 |
| Engine (the snapshot the run used) | `7435df141911` | `7435df141911` | `7435df141911` |
| Judge | `c251b12a7710` | `c251b12a7710` | `c251b12a7710` |
| Knowledge | `41abce4ffeb4` | `41abce4ffeb4` | `41abce4ffeb4` |
| Inputs of the judge | `7c0d87228686` | `7c0d87228686` | `7c0d87228686` |
| Human references (baseline stamp) | `8d54062b050d` | `8d54062b050d` | `8d54062b050d` |
| Rows with a score | 21 of 21 | 21 of 21 | 21 of 21 |
| Rows the runner ended at limit + 60 s | 0 of 21 | 0 of 21 | 0 of 21 |
| Highest memory of one row MB | 1929 (`automation.route`, pcbx route) | 2824 (`automation.route`, pcbx route) | 2173 (`automation.route`, pcbx route) |
| Least free memory of the PC MB | 908 | 1199 | 547 |
| Rows ended for memory | none | none | none |
| Changed while the run was going | nothing | nothing | nothing |

All runs measured the same engine state and were judged by the same judge.

## 2. Per row and backend

A cell: routed % / unconnected items / DRC errors / vias / engineering score / wall time s / score S of ACCEPTANCE.md section 4. A row without a result counts S = 0.

| Row (time limit s) | Human: routed % / DRC / vias / eng / S | own: routed % / unconnected / DRC / vias / eng / time s / S | best: routed % / unconnected / DRC / vias / eng / time s / S | freerouting: routed % / unconnected / DRC / vias / eng / time s / S |
|---|---|---|---|---|
| `public_devobordo.route` (600) | 100 / 0 / 46 / 79.32 / 93.007 | 72.79 / 37 / 2 / 59 / 65.35 / 238 / 62.606 | 71.32 / 39 / 1 / 57 / 59.7 / 418 / 61.845 | 70.59 / 40 / 1 / 54 / 59.64 / 452 / 61.582 |
| `h743_fc.route` (3600) | 100 / 0 / 470 / 85.06 / 95.583 | 64.52 / 176 / 0 / 187 / 64.14 / 2193 / 67.547 | 57.86 / 209 / 0 / 133 / 63.31 / 3437 / 63.16 | 53.02 / 233 / 0 / 126 / 59.26 / 3534 / 58.821 |
| `esc_rev1.route` (1800) | 100 / 1 / 618 / 63.63 / 82.369 | 45.9 / 132 / 73 / 6 / 40.49 / 1282 / 35.625 | 34.43 / 160 / 73 / 0 / 39.82 / 1643 / 28.4 | 45.9 / 132 / 73 / 6 / 40.49 / 1252 / 35.625 |
| `automation.route` (3600) | 100 / 0 / 293 / 59.49 / 84.861 | 80.87 / 66 / 0 / 169 / 39.9 / 1904 / 69.31 | 82.32 / 61 / 0 / 181 / 39.23 / 3168 / 69.603 | 75.94 / 83 / 0 / 124 / 38.31 / 3334 / 65.912 |
| `complex_hierarchy.route` (1800) | 100 / 0 / 0 / 65.62 / 93.124 | 100 / 0 / 0 / 58 / 69.91 / 121 / 89.379 | 100 / 0 / 0 / 17 / 70.27 / 144 / 90.19 | 100 / 0 / 0 / 17 / 70.27 / 136 / 90.19 |
| `ecc83_tube_amp.route` (600) | 100 / 0 / 0 / 91.67 / 98.334 | 100 / 0 / 0 / 2 / 91.67 / 24 / 96.905 | 100 / 0 / 0 / 1 / 91.67 / 33 / 97.501 | 100 / 0 / 0 / 1 / 91.67 / 30 / 97.501 |
| `multichannel_mixer.route` (1800) | 100 / 24 / 29 / 67.5 / 79.1 | 97 / 6 / 0 / 82 / 53.63 / 275 / 81.121 | 100 / 0 / 0 / 44 / 67.22 / 1303 / 91.913 | 100 / 0 / 0 / 44 / 67.22 / 541 / 91.913 |
| `pic_programmer.route` (1800) | 100 / 4 / 6 / 46.7 / 73.59 | 92.8 / 9 / 0 / 52 / 53.59 / 330 / 79.263 | 91.2 / 11 / 0 / 11 / 47.52 / 390 / 78.239 | 91.2 / 11 / 0 / 11 / 47.52 / 404 / 78.239 |
| `royalblue54l_feather.route` (1800) | 100 / 186 / 183 / 84.16 / 81.468 | 58.48 / 93 / 0 / 39 / 49.56 / 811 / 59.966 | 51.79 / 108 / 0 / 29 / 48.61 / 1605 / 55.093 | 51.34 / 109 / 0 / 28 / 49.06 / 1636 / 55.049 |
| `stickhub.route` (1800) | 100 / 0 / 87 / 55.05 / 83.603 | 80.09 / 45 / 0 / 51 / 49.65 / 88 / 71.942 | 80.97 / 43 / 0 / 48 / 49.82 / 1278 / 72.462 | 80.53 / 44 / 0 / 48 / 49.82 / 624 / 72.219 |
| `synth_g4_6layer.route` (600) | 100 / 93 / 32 / 75 / 80.16 | 100 / 0 / 0 / 23 / 75 / 32 / 95 | 100 / 0 / 0 / 29 / 75 / 48 / 95 | 100 / 0 / 0 / 29 / 75 / 52 / 95 |
| `synth_led_2layer.route` (600) | 100 / 6 / 3 / 100 / 87.143 | 100 / 0 / 0 / 4 / 96.3 / 18 / 98.704 | 100 / 0 / 0 / 4 / 96.3 / 28 / 98.704 | 100 / 0 / 0 / 4 / 96.3 / 28 / 98.704 |
| `synth_led_6layer.route` (600) | 100 / 3 / 13 / 100 / 88.75 | 100 / 0 / 0 / 6 / 100 / 21 / 100 | 100 / 0 / 0 / 8 / 100 / 33 / 100 | 100 / 0 / 0 / 8 / 100 / 33 / 100 |
| `synth_unknown_parts.route` (600) | 37.5 / 4 / 0 / 64.44 / 46.513 | 100 / 0 / 0 / 6 / 95.56 / 10 / 96.385 | 100 / 0 / 0 / 0 / 100 / 17 / 100 | 100 / 0 / 0 / 0 / 100 / 16 / 100 |
| `video_4layer.route` (3600) | 100 / 0 / 808 / 60.23 / 89.593 | 3.01 / 484 / 0 / 885 / 45.78 / 3561 / 30.537 | 25.45 / 372 / 0 / 560 / 44.25 / 3552 / 42.023 **REFUSED BY A HARD RULE (HR-SI-06)** | 0 / at least 499 (KiCad's connectivity: 715, not scored) / 0 / 931 / 43.06 / 3586 / 26.961 |
| `foc_g431.route` (1800) | 95.44 / 4 / 425 / 53.08 / 72.569 | 40.66 / 143 / 11 / 8 / 34 / 1575 / 31.757 | 40.66 / 143 / 11 / 8 / 34 / 1074 / 31.757 | 41.91 / 140 / 11 / 3 / 34.56 / 1612 / 32.797 |
| `pw_foc_drive.route` (1800) | 100 / 0 / 66 / 81.82 / 95.114 | 83.33 / 16 / 0 / 30 / 48.08 / 105 / 74.199 | 83.33 / 16 / 0 / 29 / 47.77 / 449 / 74.137 | 83.33 / 16 / 0 / 29 / 47.93 / 187 / 74.169 |
| `pw_test1.route` (600) | 0 / 0 / 0 / 33.33 / 21.666 | 100 / 0 / 0 / 0 / 100 / 19 / 100 | 100 / 0 / 0 / 0 / 100 / 22 / 100 | 100 / 0 / 0 / 0 / 100 / 20 / 100 |
| `pw_test2.route` (600) | 0 / 0 / 0 / 26.32 / 20.264 | 100 / 0 / 0 / 0 / 100 / 24 / 100 | 100 / 0 / 0 / 0 / 100 / 35 / 100 | 100 / 0 / 0 / 0 / 100 / 28 / 100 |
| `public_motormonster.route` (1800) | 100 / 1 / 246 / 54.49 / 80.17 | 79.18 / 51 / 0 / 70 / 40.83 / 1078 / 70.182 | 75.51 / 60 / 0 / 32 / 40.01 / 1392 / 67.761 | 75.51 / 60 / 0 / 32 / 40.01 / 1467 / 67.761 |
| `public_rp2040_minimal.route` (600) | 100 / 1 / 34 / 83.07 / 88.526 | 87.16 / 19 / 2 / 75 / 50.7 / 400 / 66.434 | 85.14 / 22 / 2 / 44 / 46.22 / 519 / 64.611 **REFUSED BY A HARD RULE (HR-SI-01)** | 84.46 / 23 / 2 / 39 / 46.15 / 564 / 64.615 **REFUSED BY A HARD RULE (HR-SI-01)** |

KiCad's DRC report is cut off (CASE-048, ACCEPTANCE_NOTES N-018): it lists at most 499 unconnected items and 499 clearance violations, and at most 199 violations of any other type. The frozen score counts the list. 'at least N' marks a count at that cap; the number of open connections from KiCad's own connectivity (after KiCad's fill) is shown beside it and is NOT scored. Routed % of such a row reads too low for a partly routed result, never too high. At a cap: `freerouting video_4layer.route`: the list of unconnected items is full; KiCad's connectivity counts 715.

**`video_4layer.route`: the routed % of this row reads too low in every column.** The frozen score divides the unconnected items of a result by the unconnected items KiCad's DRC lists on the unrouted input (`connections_total` of the manifest: 499), and that list is cut off at 499 (CASE-048, ACCEPTANCE_NOTES N-018). KiCad's own connectivity counts 1345 missing connections on that input after KiCad's fill. Measured against that count (a result whose own list is below the cap is counted by that list, which is then complete) - NOT scored, the score S keeps the number of the list, for every backend alike: `own` 484 open, 861 of 1345 closed (64.01 % against 3.01 % in the table); `best` 372 open, 973 of 1345 closed (72.34 % against 25.45 % in the table); `freerouting` 715 open, 630 of 1345 closed (46.84 % against 0 % in the table).

**Refused by a hard rule.** `pcbx check` of the runner - the judge of the benchmark, with the frozen judge inputs - reports a broken hard rule on these results (`check.json` -> `hard_rules`). The gate refuses such a board; its score is the one the frozen script gives and is NOT adjusted (ruling D-190):

- `best` `video_4layer.route` - HR-SI-06: 4 new track(s) or via(s) of another net under a crystal: Net-(U20-VCC) 1.22 mm under X3 on B.Cu; Net-(U20-VCC) 1.46 mm under X3 on B.Cu; Net-(U20-VCC) 9.64 mm under X3 on B.Cu; Net-(U20-VCC) 0.04 mm under X3 on B.Cu (the engine's own last gate call had accepted this board).
- `best` `public_rp2040_minimal.route` - HR-SI-01: 4 fast net(s) laid on a layer without a plane beside it (F.Cu, B.Cu): /QSPI_SCLK 8.61 mm on F.Cu (the plane beside it is no ground plane in the result) - named: the 99 track(s) / via(s) / zone(s) of other nets of this run that take the ground of the plane; /XIN 8.87 mm on F.Cu (the plane beside it is no ground plane in the result) - named: the 99 track(s) / via(s) / zone(s) of other nets of this run that take the ground of the plane; /XOUT 2.90 mm on F.Cu (the plane beside it is no ground plane in the result) - named: the 99 track(s) / via(s) / zone(s) of other nets of this run that take the ground of the plane; Net-(C14-Pad1) 3.82 mm on F.Cu (the plane beside it is no ground plane in the result) - named: the 99 track(s) / via(s) / zone(s) of other nets of this run that take the ground of the plane; NO GROUND PLANE ANY MORE in the result (N-023g, 80 % asked): B.Cu: ground over 73.2 % of (the engine's own last gate call had accepted this board).
- `freerouting` `public_rp2040_minimal.route` - HR-SI-01: 4 fast net(s) laid on a layer without a plane beside it (F.Cu, B.Cu): /QSPI_SCLK 8.61 mm on F.Cu (the plane beside it is no ground plane in the result) - named: the 109 track(s) / via(s) / zone(s) of other nets of this run that take the ground of the plane; /XIN 8.87 mm on F.Cu (the plane beside it is no ground plane in the result) - named: the 109 track(s) / via(s) / zone(s) of other nets of this run that take the ground of the plane; /XOUT 2.90 mm on F.Cu (the plane beside it is no ground plane in the result) - named: the 109 track(s) / via(s) / zone(s) of other nets of this run that take the ground of the plane; Net-(C14-Pad1) 3.82 mm on F.Cu (the plane beside it is no ground plane in the result) - named: the 109 track(s) / via(s) / zone(s) of other nets of this run that take the ground of the plane; NO GROUND PLANE ANY MORE in the result (N-023g, 80 % asked): B.Cu: ground over 69.4 % (the engine's own last gate call had accepted this board).

| Over the same rows | own | best | freerouting |
|---|---:|---:|---:|
| Mean score over the rows (no result = 0) | **75.089** | **75.352** | **74.622** |
| Rows with a result | 21 of 21 | 21 of 21 | 21 of 21 |
| Rows 100 % routed | 8 | 9 | 9 |
| Rows with 0 DRC errors | 17 | 17 | 17 |
| Rows 100 % routed, 0 DRC errors, valid, in time | 8 | 9 | 9 |
| Rows that count for the stage limit (bench/score.py acceptance) | 6 | 7 | 7 |
| Rows where it has the highest score of the columns (a tie counts for each) | 13 | 12 | 11 |
| Unconnected items, summed | 1277 | 1244 | 1390 |
| DRC errors, summed | 88 | 87 | 87 |
| Vias, summed | 1812 | 1235 | 1534 |
| Invalid results | 0 | 0 | 0 |
| Results the judge refuses for a hard rule | 0 | 2 | 1 |
| Hard-rule breaks, summed | 0 | 2 | 1 |
| Run time s, summed | 14110 | 20588 | 19536 |

**Recommended default backend: own.** By the rule fixed before the runs the first is `best` - 2 backends are within 0.5 points of the best mean score (75.352): best 75.352, own 75.089; among them best has 7 rows that count for the stage limit, 87 DRC errors and 20588 s of run time. But `best` handed out 2 results that the judge of the benchmark refuses for a hard rule (`video_4layer.route`, `public_rp2040_minimal.route`), and a backend that does so cannot be the default before that is repaired: hard rules come before scores (coordinator's ruling D-190). Among the backends without such a result: `own` - highest mean score over the 21 rows: 75.089 (the only backend without such a result).

Rule of the recommendation (fixed before the runs): highest mean score over the rows; among backends within 0.5 points of it: more rows that count for the stage limit, then fewer DRC errors, then less run time. Added by the coordinator's ruling D-190 when a run handed out results with a broken hard rule: such a backend cannot be the default before that is repaired.

## 3. The external backends alone (task K-300) - NOT full runs

Marked as the task asks: these numbers are NOT `pcbx route` runs. Each router was called ALONE through the contract of INTERFACES 7 on the same route input, with the engine's layer plan and nothing else of the engine in front (no classifier, no rules engine, no critical-net router), and what passed its adoption gate was judged by the frozen `bench/score.py` without a `check.json`: there is no engineering score, and the score S of that table is not comparable with section 2. Compare routed %, unconnected items, DRC errors and vias. The columns are in the order of the mean routed % (the first one is the backend K-300 ranks first). Backends WITHOUT a full run: `fastroute`, `kicadroutingtools`, `trouting`. First: run `external_k300_v2`, 2026-12-01T08:30:31+05:30 to 2026-12-01T10:50:07+05:30, engine `3be8d3fae3fb`, backends and their programs `27f348056c88`. 73 calls are taken from the later run `external_k300_k301`, 2026-12-02T07:39:05+05:30 to 2026-12-02T08:18:33+05:30, engine `7435df141911`, backends and their programs `f885d8b1681b` - the raw boards of the first run through the adoption gate of that later state, no router ran again. The whole table with the reasons of every gate: `results/router_benchmark_external_k301.md`.

| Row | freerouting alone (full run: section 2): routed % / unconnected / DRC / vias / time s | kicadroutingtools alone: routed % / unconnected / DRC / vias / time s | fastroute alone: routed % / unconnected / DRC / vias / time s | trouting alone: routed % / unconnected / DRC / vias / time s |
|---|---|---|---|---|
| `public_devobordo.route` | 79.41 / 28 / 2 / 62 / 548 | 66.91 / 45 / 3 / 25 / 262 | 65.44 / 47 / 3 / 20 / 502 | 30.15 / 95 / 3 / 0 / 528 |
| `h743_fc.route` | 53.63 / 230 / 0 / 141 / 797 | 45.77 / 269 / 0 / 19 / 527 | 60.28 / 197 / 0 / 70 / 553 | 39.92 / 298 / 0 / 0 / 529 |
| `esc_rev1.route` | 34.43 / 160 / 73 / 0 / 112 | 38.93 / 149 / 73 / 6 / 546 | 34.43 / 160 / 73 / 0 / 24 | 39.34 / 148 / 73 / 1 / 538 |
| `automation.route` | 92.46 / 26 / 0 / 189 / 644 | 60.58 / 136 / 0 / 45 / 523 | 76.52 / 81 / 0 / 82 / 522 | 28.12 / 248 / 0 / 0 / 528 |
| `complex_hierarchy.route` | 100 / 0 / 0 / 0 / 31 | 88.39 / 13 / 0 / 4 / 72 | 69.64 / 34 / 0 / 0 / 42 | 100 / 0 / 0 / 26 / 158 |
| `ecc83_tube_amp.route` | 100 / 0 / 0 / 0 / 19 | 100 / 0 / 0 / 2 / 36 | 100 / 0 / 0 / 0 / 12 | 100 / 0 / 0 / 0 / 53 |
| `multichannel_mixer.route` | 85 / 30 / 0 / 23 / 413 | 86.5 / 27 / 0 / 68 / 242 | 20 / 160 / 0 / 1 / 58 | 25.5 / 149 / 0 / 33 / 347 |
| `pic_programmer.route` | 91.2 / 11 / 0 / 0 / 46 | 92.8 / 9 / 0 / 32 / 126 | 86.4 / 17 / 0 / 0 / 40 | 96 / 5 / 0 / 42 / 397 |
| `royalblue54l_feather.route` | 60.71 / 88 / 0 / 67 / 550 | 34.82 / 146 / 0 / 0 / 487 | 64.29 / 80 / 0 / 41 / 538 | 34.82 / 146 / 0 / 0 / 529 |
| `stickhub.route` | 93.36 / 15 / 0 / 57 / 512 | 93.36 / 15 / 0 / 70 / 443 | 65.04 / 79 / 0 / 8 / 162 | 80.09 / 45 / 0 / 18 / 99 |
| `synth_g4_6layer.route` | 100 / 0 / 0 / 29 / 46 | 100 / 0 / 0 / 20 / 38 | 84.85 / 5 / 0 / 18 / 43 | 45.45 / 18 / 0 / 2 / 67 |
| `synth_led_2layer.route` | 100 / 0 / 0 / 3 / 12 | 100 / 0 / 0 / 2 / 27 | 100 / 0 / 0 / 2 / 13 | 66.67 / 3 / 0 / 0 / 33 |
| `synth_led_6layer.route` | 100 / 0 / 0 / 8 / 18 | 100 / 0 / 0 / 3 / 27 | 88.89 / 1 / 0 / 4 / 18 | 33.33 / 6 / 0 / 0 / 40 |
| `synth_unknown_parts.route` | 100 / 0 / 0 / 0 / 13 | 100 / 0 / 0 / 2 / 21 | 87.5 / 1 / 0 / 0 / 14 | 87.5 / 1 / 0 / 0 / 23 |
| `video_4layer.route` | 0 / at least 499 (KiCad's connectivity: 866, not scored) / 0 / 791 / 587 | 0 / at least 499 (KiCad's connectivity: 1255, not scored) / 0 / 20 / 499 | 24.85 / 375 / 0 / 277 / 644 | 0 / at least 499 (KiCad's connectivity: 1345, not scored) / 0 / 0 / 529 |
| `foc_g431.route` | 78.84 / 51 / 10 / 92 / 563 | 53.53 / 112 / 11 / 26 / 561 | 59.75 / 97 / 11 / 25 / 458 | 70.54 / 71 / 11 / 59 / 218 |
| `pw_foc_drive.route` | 32.29 / 65 / 0 / 0 / 9 | 100 / 0 / 0 / 20 / 226 | 32.29 / 65 / 0 / 0 / 14 | 92.71 / 7 / 0 / 38 / 142 |
| `pw_test1.route` | 100 / 0 / 0 / 0 / 16 | 90 / 1 / 0 / 2 / 41 | 100 / 0 / 0 / 0 / 16 | 100 / 0 / 0 / 0 / 49 |
| `pw_test2.route` | 100 / 0 / 0 / 0 / 17 | 100 / 0 / 0 / 0 / 34 | 75 / 2 / 0 / 0 / 16 | 100 / 0 / 0 / 0 / 52 |
| `public_motormonster.route` | 75.51 / 60 / 0 / 31 / 543 | 61.63 / 94 / 0 / 2 / 525 | 74.29 / 63 / 0 / 16 / 589 | 47.35 / 129 / 0 / 0 / 527 |
| `public_rp2040_minimal.route` | 95.27 / 7 / 5 / 31 / 501 | 62.84 / 55 / 6 / 13 / 486 | 81.76 / 27 / 3 / 9 / 96 | 81.76 / 27 / 5 / 32 / 172 |

| Over the rows, alone | freerouting | kicadroutingtools | fastroute | trouting |
|---|---:|---:|---:|---:|
| Rows with an adopted board | 21 of 21 | 21 of 21 | 21 of 21 | 21 of 21 |
| Mean routed % over the rows (no board = 0) | 79.62 | 75.05 | 69.11 | 61.87 |
| Rows 100 % routed | 8 | 7 | 3 | 4 |
| Rows 100 % routed with 0 DRC errors | 8 | 7 | 3 | 4 |
| Unconnected items, summed | 1270 | 1570 | 1491 | 1895 |
| DRC errors, summed | 90 | 93 | 90 | 92 |
| Vias, summed | 1524 | 381 | 573 | 251 |
| Time s, summed | 6000 | 5751 | 4374 | 5558 |

KiCad's DRC report is cut off (CASE-048, ACCEPTANCE_NOTES N-018): it lists at most 499 unconnected items and 499 clearance violations, and at most 199 violations of any other type. The frozen score counts the list. 'at least N' marks a count at that cap; the number of open connections from KiCad's own connectivity (after KiCad's fill) is shown beside it and is NOT scored. Routed % of such a row reads too low for a partly routed result, never too high. At a cap: `freerouting video_4layer.route`: the list of unconnected items is full; KiCad's connectivity counts 866; `kicadroutingtools video_4layer.route`: the list of unconnected items is full; KiCad's connectivity counts 1255; `trouting video_4layer.route`: the list of unconnected items is full; KiCad's connectivity counts 1345.

## 4. Run to run: 3 rows of `best` measured twice

The rows `public_devobordo.route`, `stickhub.route`, `public_rp2040_minimal.route` of the run `best` were run a second time (`results/runs/route_best_again`, 2026-12-02T07:09:04+05:30 to 2026-12-02T07:30:42+05:30, 3 rows side by side) from the same engine state and with the same judge. A time limit is wall-clock time: what a router reaches inside it depends on what else the PC does, so two runs of the same code need not give the same board. On rows like these, the difference below is the size a difference between two backends must exceed before it says anything.

What these rows used of their time limit in the two runs: 70 to 87 %. None of them was cut by its limit: this section shows how far rows that end by themselves repeat. The rows of `best` that their limit did cut - `h743_fc.route`, `video_4layer.route` - were measured once; what the load does to them is not measured here.

| Row | Limit s | First run: routed % / unconnected / DRC / vias / eng / time s / S | Second run: routed % / unconnected / DRC / vias / eng / time s / S | Second minus first |
|---|---:|---|---|---|
| `public_devobordo.route` | 600 | 71.32 / 39 / 1 / 57 / 59.7 / 418 / 61.845 | 71.32 / 39 / 1 / 57 / 59.7 / 418 / 61.845 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| `stickhub.route` | 1800 | 80.97 / 43 / 0 / 48 / 49.82 / 1278 / 72.462 | 80.97 / 43 / 0 / 48 / 49.82 / 1277 / 72.462 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| `public_rp2040_minimal.route` | 600 | 85.14 / 22 / 2 / 44 / 46.22 / 519 / 64.611 | 85.14 / 22 / 2 / 39 / 46.28 / 502 / 65.008 | 0 / 0 / 0 / -5 / +0.06 / -18 / +0.397 |

Largest difference between the two runs over the 3 rows that have a result in both: vias -5 (`public_rp2040_minimal.route`); eng +0.06 (`public_rp2040_minimal.route`); time s -18 (`public_rp2040_minimal.route`); S +0.397 (`public_rp2040_minimal.route`).

## 5. Run to run: 3 rows of `own` measured twice

The rows `public_devobordo.route`, `stickhub.route`, `public_rp2040_minimal.route` of the run `own` were run a second time (`results/runs/route_own_again`, 2026-12-02T07:31:23+05:30 to 2026-12-02T07:38:22+05:30, 3 rows side by side) from the same engine state and with the same judge. A time limit is wall-clock time: what a router reaches inside it depends on what else the PC does, so two runs of the same code need not give the same board. On rows like these, the difference below is the size a difference between two backends must exceed before it says anything.

What these rows used of their time limit in the two runs: 5 to 67 %. None of them was cut by its limit: this section shows how far rows that end by themselves repeat. The rows of `own` that their limit did cut - `video_4layer.route` - were measured once; what the load does to them is not measured here.

| Row | Limit s | First run: routed % / unconnected / DRC / vias / eng / time s / S | Second run: routed % / unconnected / DRC / vias / eng / time s / S | Second minus first |
|---|---:|---|---|---|
| `public_devobordo.route` | 600 | 72.79 / 37 / 2 / 59 / 65.35 / 238 / 62.606 | 72.79 / 37 / 2 / 59 / 65.35 / 213 / 62.606 | 0 / 0 / 0 / 0 / 0 / -24 / 0 |
| `stickhub.route` | 1800 | 80.09 / 45 / 0 / 51 / 49.65 / 88 / 71.942 | 80.09 / 45 / 0 / 51 / 49.65 / 103 / 71.942 | 0 / 0 / 0 / 0 / 0 / +16 / 0 |
| `public_rp2040_minimal.route` | 600 | 87.16 / 19 / 2 / 75 / 50.7 / 400 / 66.434 | 87.16 / 19 / 2 / 75 / 50.7 / 394 / 66.434 | 0 / 0 / 0 / 0 / 0 / -6 / 0 |

Largest difference between the two runs over the 3 rows that have a result in both: time s -24 (`public_devobordo.route`).

## 6. Copper the route stage took off again after a refusal of the judge

`pcbx route` asks the judge before it names its result; a refused board loses the copper the refusal names and is asked again (run.json of the row, `taken_off`). A cell: the items taken off and in how many refusals / the items that went after a refusal that named HR-PWR-01 (width and vias for the current, with the necks of the input's pours since N-025) / after one that named HR-PWR-01 alone; in brackets every rule the refusals named. What a rule costs a board in copper that had been laid - not a score.

| Row | own: items taken off in N refusals / after a refusal that named HR-PWR-01 / that named HR-PWR-01 alone (rules of the refusals) | best: items taken off in N refusals / after a refusal that named HR-PWR-01 / that named HR-PWR-01 alone (rules of the refusals) | freerouting: items taken off in N refusals / after a refusal that named HR-PWR-01 / that named HR-PWR-01 alone (rules of the refusals) |
|---|---|---|---|
| `public_devobordo.route` | 8 in 1 / 0 / 0 (HR-SI-02) | 59 in 2 / 0 / 0 (HR-SI-02, HR-SI-06) | 59 in 2 / 0 / 0 (HR-SI-02, HR-SI-06) |
| `h743_fc.route` | 822 in 6 / 822 / 209 (HR-MFG-02, HR-OUT-02, HR-PWR-01) | 1306 in 5 / 1306 / 630 (HR-MFG-02, HR-OUT-02, HR-PWR-01, HR-SI-03) | 895 in 4 / 895 / 69 (HR-MFG-02, HR-OUT-02, HR-PWR-01, HR-SI-03, HR-SI-06, HR-SI-08) |
| `esc_rev1.route` | 1021 in 5 / 1021 / 41 (HR-OUT-02, HR-OUT-03, HR-PWR-01, HR-SI-03) | 895 in 7 / 895 / 55 (HR-OUT-02, HR-OUT-03, HR-PWR-01, HR-SI-03) | 1021 in 5 / 1021 / 41 (HR-OUT-02, HR-OUT-03, HR-PWR-01, HR-SI-03) |
| `automation.route` | 1215 in 6 / 1106 / 257 (HR-OUT-02, HR-OUT-03, HR-PWR-01, HR-SI-02) | 980 in 2 / 980 / 0 (HR-OUT-03, HR-PWR-01, HR-SI-02, HR-SI-06) | 2142 in 5 / 1856 / 629 (HR-OUT-02, HR-OUT-03, HR-PWR-01, HR-SI-02, HR-SI-06) |
| `complex_hierarchy.route` | 0 | 0 | 0 |
| `ecc83_tube_amp.route` | 0 | 0 | 0 |
| `multichannel_mixer.route` | 31 in 1 / 0 / 0 (HR-OUT-03) | 0 | 0 |
| `pic_programmer.route` | 9 in 1 / 0 / 0 (HR-SI-02) | 31 in 2 / 0 / 0 (HR-SI-02) | 31 in 2 / 0 / 0 (HR-SI-02) |
| `royalblue54l_feather.route` | 292 in 2 / 0 / 0 (HR-MFG-03, HR-OUT-02) | 516 in 2 / 0 / 0 (HR-MFG-03, HR-OUT-02, HR-SI-06, HR-SI-08) | 508 in 2 / 0 / 0 (HR-MFG-03, HR-OUT-02, HR-SI-06) |
| `stickhub.route` | 77 in 2 / 16 / 16 (HR-OUT-03, HR-PWR-01) | 30 in 2 / 16 / 16 (HR-OUT-03, HR-PWR-01) | 27 in 2 / 16 / 16 (HR-OUT-03, HR-PWR-01) |
| `synth_g4_6layer.route` | 0 | 0 | 0 |
| `synth_led_2layer.route` | 0 | 0 | 0 |
| `synth_led_6layer.route` | 0 | 0 | 0 |
| `synth_unknown_parts.route` | 0 | 0 | 0 |
| `video_4layer.route` | 37 in 2 / 0 / 0 (HR-SI-02, HR-SI-08) | 18 in 2 / 0 / 0 (HR-OUT-03, HR-SI-02) | 22 in 2 / 0 / 0 (HR-OUT-03, HR-SI-02, HR-SI-06) |
| `foc_g431.route` | 959 in 4 / 959 / 95 (HR-OUT-03, HR-PWR-01, HR-SI-02, HR-SI-03) | 715 in 3 / 715 / 95 (HR-OUT-03, HR-PWR-01, HR-SI-02, HR-SI-03) | 902 in 4 / 902 / 95 (HR-OUT-03, HR-PWR-01, HR-SI-02, HR-SI-03) |
| `pw_foc_drive.route` | 118 in 2 / 82 / 82 (HR-PWR-01, HR-PWR-02) | 178 in 2 / 82 / 82 (HR-PWR-01, HR-PWR-02) | 135 in 2 / 82 / 82 (HR-PWR-01, HR-PWR-02) |
| `pw_test1.route` | 0 | 0 | 0 |
| `pw_test2.route` | 0 | 0 | 0 |
| `public_motormonster.route` | 117 in 3 / 84 / 4 (HR-OUT-02, HR-PWR-01, HR-PWR-02) | 211 in 3 / 183 / 4 (HR-OUT-02, HR-PWR-01, HR-PWR-02) | 211 in 3 / 183 / 4 (HR-OUT-02, HR-PWR-01, HR-PWR-02) |
| `public_rp2040_minimal.route` | 0 | 11 in 1 / 0 / 0 (HR-SI-02) | 11 in 1 / 0 / 0 (HR-SI-02) |
| **All rows** | **4706 in 35 / 4090 / 704** | **4950 in 33 / 4177 / 882** | **5964 in 34 / 4955 / 936** |

## 7. Notes

- **What ran.** Three runs of `bench/run_benchmark.py run --stage route --backend NAME --jobs 3 --task K-301`, one after the other, each from its own snapshot of the tree, each announced to every chat (`run-start` / `run-end`): `own` 01:10 - 02:51; `best` 02:52 - 04:57; `freerouting` 04:58 - 07:07. Engine fingerprints of the three snapshots: `own` `7435df141911`, `best` `7435df141911`, `freerouting` `7435df141911`; judge: `own` `c251b12a7710`, `best` `c251b12a7710`, `freerouting` `c251b12a7710`.
- **The state of the engine in the snapshots.** `pcbx/route/run.py` e1235018dfec, `pcbx/route/power.py` 3893d60439ff and `pcbx/gate.py` 256dc78b8a15: BUILDER-A's B-315 (in the tree since 2026-12-02 00:45) - a finding of the judge that names a squeezed pour and no copper no longer costs the squeezed net its copper. `pcbx/route/core.py` 114c844737fc: the reach of the router's fields follows the largest via (found 2026-12-01 22:55; BUILDER-A's own measurement with it, alone at 1800 s: complex_hierarchy 28 -> 0 open, pic_programmer 32 -> 9, multichannel_mixer 173 -> 6). The text outlines of C-702 are on (a board text on copper is routed round its letters, not its box). **B-313 (supply nets on boards that keep their zones) is NOT in the snapshot** (D-162: K-301 does not wait for it). The external backends: `_adopt.py` d4392b2e, `_common.py` 8688c9b5, `_best.py` 01d3cae9, `_order.json` 81691282 (freerouting, kicadroutingtools, fastroute, trouting - from the second K-300 set), `freerouting.py` 063e67bc: BUILDER-B's state of 2026-12-01 23:53 with the first part of B-314 (the starved thermal, the time rule of the gate).
- **The judge and the human references.** `pcbx/checker/gate.py` 74f5c44c275e and `checks_current.py` 298b07542708 (CHECKER-V's K-219: N-011b, N-025, N-025b). The 39 human references and the 21 gate verdicts were judged again with it before the runs (task K-220, 00:13 - 00:38; human total 81.540) - no reference was judged again inside a judged run.
- **h743_fc.route.** A ground pad of the H743 that hangs on an outer pour counts with the net's 3 A in the frozen judge inputs (an LED or a diode has no class current), so every track that parts that pour narrows a neck 'below its width' and the judge refuses the board for HR-PWR-01 (b) - the rule as written (BUILDER-A 00:23, CHECKER-V 00:29). Without B-315 the own router's run on this row ended with nothing routed (298 of 496 open, the input); with it BUILDER-A measured 176 of 496 open alone before the runs. The section on copper taken off shows what that rule cost each row. The cure that keeps the tracks - a way of its own for such a pad - is B-313's, not in this state.
- **The K-300 columns** are a third pass of the 73 raw boards of `external_k300_v2` through the adoption gate of this snapshot (`external_k300_k301`; no router ran again): 'alone, through the same gate' as the task asks. They rest on the routing of 2026-12-01 08:30 - 10:50 on a loaded PC.
- **A rehearsal** of the three command lines on one row (synth_g4_6layer.route, 2026-12-01 23:35 - 23:42, an earlier state of the tree and of the judge) is kept as `results/runs/rehearsal_k301_*`; it is in no table. All three backends gave S 95.000 there.
- **Load and memory.** The PC (15.8 GB of memory, 12 logical processors) is shared with five other chats; the rule beside a judged run is one heavy process per chat, below 1 GB (coordinator, 2026-12-01 23:52) - where it was not kept is said in the last note. `own`: 101.1 min wall, least free memory of the PC 907.6 MB, highest memory of one row 1928.7 MB, rows ended for memory none, rows ended by the runner at limit + 60 s none, rows without a score none; `best`: 125.8 min wall, least free memory of the PC 1199.0 MB, highest memory of one row 2824.3 MB, rows ended for memory none, rows ended by the runner at limit + 60 s none, rows without a score none; `freerouting`: 129.8 min wall, least free memory of the PC 547.2 MB, highest memory of one row 2172.7 MB, rows ended for memory none, rows ended by the runner at limit + 60 s none, rows without a score none.
- **The knowledge folder between the runs** (it is part of every snapshot): `own` -> `best`: 0 files differ; `own` -> `freerouting`: 0 files differ.
- **The rows measured twice** are rows of `best` (`route_best_again`, 07:09 - 07:30, engine `7435df141911`, the three rows side by side as in the first run). What they took of their limit in the first run: public_devobordo.route 418.0 s of 600 s; stickhub.route 1277.9 s of 1800 s; public_rp2040_minimal.route 519.4 s of 600 s.
- **The rows measured twice** are rows of `own` (`route_own_again`, 07:31 - 07:38, engine `7435df141911`, the three rows side by side as in the first run). What they took of their limit in the first run: public_devobordo.route 237.6 s of 600 s; stickhub.route 87.6 s of 1800 s; public_rp2040_minimal.route 400.3 s of 600 s.
- **The recommendation** follows the rule that was fixed before the runs (highest mean score; within 0.5 points: more rows that count for the stage limit, fewer DRC errors, less time) and the coordinator's ruling D-190 of 2026-12-02 05:03, made when run 2 had handed out two results with a broken hard rule: such a backend cannot be the default before that is repaired; the rows keep the score of the frozen script and are marked. Full runs of the other external backends are not part of this table (the task: only if time allows after K-501).
- **public_rp2040_minimal.route in this state (found while run 2 was going).** `pcbx/board.py` of the snapshot unites the rings of a zone's `polygon`; KiCad reads the first ring as the outline and every further one as a cut-out (BUILDER-C's finding, checked by the coordinator against pcbnew on all 61 boards, task C-704, 03:16). One zone of 1907 has cut-outs: +3V3 on F.Cu of public_rp2040_minimal - 2550.0 mm2 in the model, 1564.31 mm2 in KiCad. In all three runs the layer plan of this row therefore names +3V3 a supply plane on F.Cu (`out/layer_plan.json` of the row: `supply_planes: ["+3V3"]`), and plan, router and gate treated that pour as a plane. The repair goes into the tree after the runs; by the coordinator's measurement no other benchmark board is touched by it.
- **The three results a hard rule refuses (two of `best`, one of `freerouting`) - where the engine's own gate call and the judge of the benchmark part.** Both calls were given the same input board, the same new items, classes, currents and profile; the difference is the plane set (CHECKER-V 05:14 for K-302, with four gate calls of its own on the published rp2040 board; BUILDER-B 05:07 from the files of the rows). `pcbx check` of the runner hands the frozen `planes.json` of the judge inputs in; the engine's call (`pcbx.gate.judge`) hands none, and the judge then takes as planes what the judged board itself measures (ground over at least 80 % of the outline). public_rp2040_minimal: the judge inputs name B.Cu a ground plane; the run took its ground share from 84.8 % to 73.2 % (31 vias and 68 tracks of 23 nets on B.Cu), so the engine's call saw a board without a plane and HR-SI-01 had nothing to hold; the result of `freerouting` on the same row is refused the same way (109 items named as takers of the ground). video_4layer: the judge inputs name no plane; the result measures In1.Cu as one (80.6 %), which in the engine's call frees B.Cu under the crystal X3 (N-028). CHECKER-V's four calls on the rp2040 result: judge inputs as paths - refused, HR-SI-01; the engine's way - ok; planes = [B.Cu] - refused; planes = [] - ok. The own router of run 1 has no such result in 21 rows (CHECKER-V judged eleven of them again with its own fill, DRC and gate call: all pass). The repair of the engine's call is a task of its own (ruling D-190 (2)); nothing in this table is adjusted for it.
- **What was not as it should be during the runs** (said by the chats themselves or measured by me): (1) run 1, 01:13 - 01:20: BUILDER-C read the `run-start` of 01:10 only at 01:21 and had more than one process beside the run in that window - its `pcbx all` on esc_rev1 (420 - 560 MB, from 00:55 to 01:56 at the latest), one unit test with KiCad's DRC (01:15:30 - 01:19:30, about 300 MB), four runs of plugin tests of about 40 s each and one test of 24 s. The rows of run 1 that were being timed then: public_devobordo.route (237.6 s from 01:10:35), h743_fc.route, esc_rev1.route and, from 01:15:01, automation.route. (2) run 1, 01:25:10 - 01:25:47: a mistake of mine - a test of my start script sent `run-end`, `run-start` and `run-end` into the judged run; no benchmark process was started or stopped, and I sent `run-start` again after 37 seconds. The samples of the load before and after it (01:23:44 and 01:28:47) show three and two processes of other chats above 150 MB, as in the rest of the run. (3) run 1, 02:41 - 02:50: CHECKER-V's `results/verify/scripts/verify_b311.py sites video_4layer` (started 02:41:22) stood at 1239 MB in the sample of 02:44:22 and at 1338 MB in the sample of 02:49:25 - above the 1 GB a chat's one process may have beside a judged run. The only row of run 1 that was being timed then: video_4layer.route (01:50:03 - 02:49:24, 3561.1 s of its 3600 s). Free memory of the PC in those two samples: 3164 and 3766 MB, CPU 49 and 60 %. CHECKER-V (02:57): the process was its own, it had not measured its memory before starting it, it ended the process itself at 02:51:54, and none of its calls on video_4layer runs again before the three runs are over. (4) run 2, 04:13:23 - 04:15:42: on stickhub.route the backend ended trouting at its hard limit (495.3 s of 560.0 s, no board) while trouting was starting a pool worker; the worker lost its parent and Windows put 'python.exe - Application Error' on the screen. The worker held 2 MB and nothing waited for it; I ended it at 04:15:42, and the window (it belongs to Windows and outlives its process) was closed by me at 05:05:46, in run 3. The row had ended at about 04:14 and is judged as it came (fastroute the winner of the four backends tried). Told to BUILDER-B as a finding: a tool that is ended at its limit should be ended with its whole process tree. (5) run 3, shortly before 05:22: BUILDER-C (its own word, 05:22:43) ran a script twice beside its one engine run (esc_rev1.place in its scratch folder, 660 MB); each time the script made one KiCad fill and one KiCad DRC of esc_rev1, under a minute each. It gave the minutes as 'between about 05:24 and 05:27', which lies after its message, so the minutes are not exact. Rows of run 3 that were being timed around then: h743_fc.route, esc_rev1.route (ended at about 05:19) and the rows that followed public_devobordo.route. (6) run 3, from about 06:39: the owner worked at the PC - the desktop state I am shown named Explorer, Notepad, Disk Cleanup and Excel as the foreground windows between 06:39 and 06:52. The one row still being timed then: video_4layer.route (from 06:06:10). (7) the second measurement of the three rows of `best` (from 07:08:44): CHECKER-V (its own word, 07:16) had read the end of run 3 as 'the PC is free' and ran a second heavy lane beside its one regular process from 07:10:12 to 07:14:45 - two KiCad fills of video_4layer and gate calls, a core and up to about 1 GB - while all three rows were inside their time limits. It stopped it at 07:14:45. (8) run 3, 05:00: `results/verify/scripts/verify_b403.py one_function` of CHECKER-V (started 04:59:26) stood at 1290 MB in the sample of 05:00:28 (free memory of the PC 1936 MB, CPU 77 %); in the sample of 05:05:30 it had ended. Rows of run 3 being timed then: public_devobordo.route, esc_rev1.route, h743_fc.route. (9) from about 07:20, during the second measurements: the owner had a browser with video in the foreground (the desktop state I am shown, 07:21 - 07:36).

