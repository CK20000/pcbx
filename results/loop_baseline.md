# The new baseline (K-504): one full run of the 39 rows on the tree with phase 3 complete

The owner's order of 2026-12-03 19:46 (D-310): the improvement loop is halted until phase 3 is complete (B-334: B-303R in force; K-302), B-323 and B-510 are in the tree and ONE full run of the 39 rows on that state is the new baseline. This file holds what that run measured. **No verdict hangs on it**: it is the state every later round is read against, and the loop goes on only on the owner's word.

## The run

- Run `k504_baseline`: 39 of 39 rows judged, 39 with a board and a score; `--jobs 3`; started 2026-12-04 02:51:33, finished 2026-12-04 07:34:01; 16967 s.
- The job: `K-504_k504_run_20261204-025114` - started 2026-12-04 02:51:14, ended 2026-12-04 07:34:05 (ended by itself), exit 0, 16970.8 s, peak 5121.5 MB in its process tree (7400.4 MB committed); the tool's END line is there.
- The state it executed (the runner's fingerprints, a snapshot of the tree): engine 9e0fc0367398, judge 3419885f7c60, knowledge bd6820be227d, judge inputs 27a65717c54e; ONE STATE from the first row to the last; the human references it was scored against: stamp 5ebfea065fd1, 0 of them judged by another judge.
- Tried: NOTHING (`try` of run.json is empty; no row had a switch on).
- The kept state (evidence; never to be changed): `tmp/checker-b/k504_kept` - copied 2026-12-04 02:51:55 from the run's snapshot; it IS the state of the run (the four fingerprints); its knowledge/improvements.yaml says `kept: [L-722, L-725, L-734]; reverted: [L-726, L-701, L-732, L-733, L-703, L-735]; overrides: {}`.
- Memory (the runner's watch): the largest row tree 2676.7 MB; rows above its bound: none; rows ended for memory: none; the PC short of memory by something outside the run: 1 time(s); least free 647.4 MB.
- The load (tmp/checker-b/loop_load_fine.csv, 794 lines inside the run): CPU 44.1 % on average, 79.5 % at most; RAM free at least 937.0 MB, commit free at least 4175.0 MB; jobs of other chats beside it 0.23 on average, 3 at most.

**What the tree held (the label's M1, M2, M3).** M1 (2026-12-03 22:52:47): B-323 + B-334. M2 (2026-12-04 00:57:58): B-510 + B-512 + B-506R. M3 (2026-12-04 02:34:48): B-500R's three files and the repaired pcbx/tests/test_place_planes.py. **The engine hash 9e0fc0367398 is the baseline's.** The tree may change after this run by B-336 (pcbx/place/thermal.py and its test file; the move M4): the baseline's rows then count for the moved tree by K-508 - the six tier 1 place rows on the M4 candidate against the same rows on this state, and one line that names the files between the two hashes (results/verify/K-508.md) - and by B-336's own probe table, not by the engine hash.
**The same state, run alone.** The six tier 1 place rows ran on this state before the baseline as a run of their own, one row at a time (`m3b_tier1_place`, engine 9e0fc0367398; K-507). All 6 publish the same board in the full run, three rows side by side, byte for byte: `public_devobordo.place` (cc91eebfa997; 439.0 s alone, 382.8 s in the full run); `ecc83_tube_amp.place` (562fcf414d45; 58.2 s alone, 47.2 s in the full run); `synth_g4_6layer.place` (12080d0e320a; 79.4 s alone, 62.5 s in the full run); `synth_led_2layer.place` (05a6e5062cd6; 24.3 s alone, 19.5 s in the full run); `synth_led_6layer.place` (2cf17e74dcc9; 26.5 s alone, 22.7 s in the full run); `public_rp2040_minimal.place` (770f56f6d87d; 620.5 s alone, 574.8 s in the full run).

## The mean of the 39 rows

- **This run: 77.496** (the frozen `bench/score.py total`; 39 of 39 rows with a score; by stage: {"route": 78.455, "place": 76.378}; the human originals over the scored rows: 81.543). Added up here from the rows' score.json, a row without a board counting 0: 77.496 over 39 rows.
- Nothing kept, the same sum: 75.988 - 12 rows of `batch1_off` and 27 rows of K-501 (39 of 39 rows have such a sample). THIS RUN AGAINST IT: +1.509 on the mean of the 39.
- Each row's last judged sample (on a kept state where it has one: 14 rows; else the sample above), the same sum: 78.045. THIS RUN AGAINST IT: -0.548 on the mean of the 39.
- One judge? every sample beside the run was judged by the run's judge 3419885f7c60.

## `bench/score.py acceptance` on the run's summary

- **route: PASS** - 6 rows meet the stage's limit, 4 needed (complex_hierarchy.route, ecc83_tube_amp.route, synth_g4_6layer.route, synth_led_2layer.route, synth_led_6layer.route, synth_unknown_parts.route).
- **place: PASS** - 5 rows meet the stage's limit, 3 needed (complex_hierarchy.place, ecc83_tube_amp.place, synth_g4_6layer.place, synth_led_2layer.place, synth_led_6layer.place); esc_loop_check_E8: {"passed": 6, "total": 12, "applicable": true}; esc_counts: false.

Repeat: `python bench/score.py acceptance results/runs/k504_baseline/summary.json`.

<!-- K-511 (3): the run judged again after K-224 - start (tmp/checker-b/k511_rejudge_section.py) -->
## Under the judge after K-224 (K-511, 2026-12-05)

Every number of this file is that of 2026-12-04 under judge 3419885f7c60 and stays as it was written. K-224 changed the judge on 2026-12-05 (now c95beb4ff416); the 39 boards of this run were judged again - nothing was run again, the boards are those of 2026-12-04, byte for byte.

- The job: `K-511_k511_rejudge_20261205-031004` - `python bench/run_benchmark.py rejudge k504_baseline --jobs 2`; started 2026-12-05 03:10:04, ended 2026-12-05 03:29:33 (ended by itself), exit 0, 1169 s, peak 1235 MB. It wrote `results/runs/k504_baseline.rejudged/` (score.json and out/check.json of every row; the boards and everything else stay in `results/runs/k504_baseline/`).
- The runner's END line: judge c95beb4ff416, judge inputs 27a65717c54e, knowledge bd6820be227d; engine fe28e9a0eca7 is the tree of that minute - the boards were made by engine 9e0fc0367398.
- **The mean of the 39 rows: 77.496 -> 77.496** (route 78.455 -> 78.455, place 76.378 -> 76.378; the human originals 81.543 -> 81.543; 39 of 39 rows with a score).
- **Broken hard rules: 4 -> 0, in 3 rows. NO SCORE MOVED, in no row.** In the 39 score.json files the leaves that differ are `hard_rule_breaks` (public_motormonster.place, esc_rev1.place, foc_g431.place) and `time`, the minute of the judgement, in every row. No check item changed its pass, its value or its limit and no row its totals. (Read here: 39 rows, 0 without a file on a side; 9158 check items, each beside itself.)

| Row | Broken hard rules | The rule | 2026-12-04, judge 3419885f7c60 | Now, judge c95beb4ff416 | S | Open | Routed % | DRC errors |
|---|---|---|---|---|---|---|---|---|
| `public_motormonster.place` | 2 -> 0 | HR-PWR-01 | fail (197 findings): 197 conductor(s) too small for their current (E10 / E11 on new copper, and the necks of zone fills this run made narrower): 1A+ on F.Cu at (88.05, 45.35): 0.840 mm for 3.54 A (bridge), needs 1.102 mm; 1A+ on F.Cu at (88.90, 45 ... | pass: 17 net(s) with a current and new copper: 491 new track piece(s), 17 layer change(s) with a new via, wide enough and enough vias for their current; ... ; the plane beside a conductor is taken from the union of the board's set and the ground plane(s) the result has in one piece (N-001b): In1.Cu | 74.641 -> 74.641 | 46 -> 46 | 81.38 -> 81.38 | 0 -> 0 |
|  |  | HR-SI-01 | fail (5 findings): 5 fast net(s) laid on a layer without a plane beside it (F.Cu, In2.Cu): /XTAL_O 1.00 mm on F.Cu; D+ 13.41 mm on F.Cu; D- 18.68 mm on F.Cu; DBUS- 13.30 mm on F.Cu; XTAL_IN 0.55 mm on F.Cu | pass: no new track of a fast net on a layer without a plane beside it (the board has none); ALSO A REFERENCE (N-001b: a ground plane the result has in one piece, not in the board's set): In1.Cu: one piece of ground over 95.9 % of the fillable outline |  |  |  |  |
| `esc_rev1.place` | 1 -> 0 | HR-PWR-01 | fail (12 findings): 12 conductor(s) too small for their current (E10 / E11 on new copper, and the necks of zone fills this run made narrower): 12V on B.Cu at (154.40, 66.33): 0.470 mm for 2 A (bridge), needs 0.974 mm; 12V on B.Cu at (154.35, 61.0 ... | pass: 8 net(s) with a current and new copper: 60 new track piece(s), 3 layer change(s) with a new via, wide enough and enough vias for their current; ... ; the plane beside a conductor is taken from the union of the board's set and the ground plane(s) the result has in one piece (N-001b): In1.Cu, In4.Cu | 50.561 -> 50.561 | 115 -> 115 | 52.87 -> 52.87 | 1 -> 1 |
| `foc_g431.place` | 1 -> 0 | HR-PWR-01 | fail (18 findings): 18 conductor(s) too small for their current (E10 / E11 on new copper, and the necks of zone fills this run made narrower): 12V on B.Cu at (181.75, 62.85): 0.600 mm for 2 A (bridge), needs 0.974 mm; 12V on B.Cu at (179.55, 59.2 ... | pass: 8 net(s) with a current and new copper: 109 new track piece(s), 2 layer change(s) with a new via, wide enough and enough vias for their current; ... ; the plane beside a conductor is taken from the union of the board's set and the ground plane(s) the result has in one piece (N-001b): In1.Cu | 68.236 -> 68.236 | 72 -> 72 | 70.12 -> 70.12 | 0 -> 0 |

- The same status with another text, 2 rows: `video_4layer.route` HR-PWR-01 (pass); `video_4layer.place` HR-PWR-01 (pass) - the text now ends with what the judge took: 'the plane beside a conductor is taken from the union of the board's set and the ground plane(s) the result has in one piece (N-001b): In1.Cu'.
- The other 34 rows: the same in every leaf of score.json but `time`, in every check item and in the status and the text of every hard rule.
- So the column `Hard rules` of the table below reads 0 in every row under the judge of today; every other column of it stands. `bench/score.py acceptance` gives the same answer on both summaries, row for row (route: PASS, 6 rows of 4 needed; place: PASS, 5 rows of 3 needed).
- Repeat: `python tmp/checker-b/judged_diff.py --old results/runs/k504_baseline --new results/runs/k504_baseline.rejudged` (its answer of 2026-12-05 03:35 is kept: `tmp/checker-b/k511_rejudge_diff.txt`); this section: `python tmp/checker-b/k511_rejudge_section.py`.

<!-- K-511 (3): the run judged again after K-224 - end -->

## The 39 rows of this run

| Row | S | Open | Routed % | DRC errors | Hard rules | Valid | Exit | Seconds of the limit | Peak MB | How it ended | The clock's signs | Board sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `public_devobordo.route` | 65.106 | 37 | 72.79 | 1 | 0 | yes | 1 | 213 of 600 | 703 | last board accepted | - | 5c11e78446a5 |
| `public_devobordo.place` | 72.836 | 35 | 74.26 | 0 | 0 | yes | 1 | 383 of 1200 | 722 | last board accepted | - | cc91eebfa997 |
| `h743_fc.route` | 77.111 | 114 | 77.02 | 0 | 0 | yes | 1 | 2326 of 3600 | 1470 | last board accepted | - | cecf22a323f7 |
| `esc_rev1.route` | 48.272 | 85 | 65.16 | 42 | 0 | yes | 1 | 1309 of 1800 | 823 | last board accepted | - | 1c1efcb53fd5 |
| `automation.route` | 72.633 | 62 | 82.03 | 0 | 0 | yes | 1 | 2844 of 3600 | 1263 | last board accepted | - | a675ea2f0a39 |
| `automation.place` | 58.161 | 107 | 68.99 | 2 | 0 | yes | 1 | 6784 of 7200 | 2022 | it returned its checkpoint | 6784 of 7200 s; block out of its time: U2_ldo, U6_optocoupler, U8_optocoupler, U10_optocoupler, U11_optocoupler, U12_optocoupler, U13_optocoupler, U14 | 4e03c900a29e |
| `complex_hierarchy.route` | 89.379 | 0 | 100.00 | 0 | 0 | yes | 0 | 86 of 1800 | 592 | last board accepted | - | 3dc9658cb429 |
| `complex_hierarchy.place` | 92.858 | 0 | 100.00 | 0 | 0 | yes | 0 | 265 of 3600 | 674 | last board accepted | - | e88de18e52a3 |
| `ecc83_tube_amp.route` | 96.905 | 0 | 100.00 | 0 | 0 | yes | 0 | 17 of 600 | 390 | last board accepted | - | 9de4ca7756f4 |
| `ecc83_tube_amp.place` | 96.459 | 0 | 100.00 | 0 | 0 | yes | 0 | 47 of 1200 | 412 | last board accepted | - | 562fcf414d45 |
| `multichannel_mixer.route` | 81.121 | 6 | 97.00 | 0 | 0 | yes | 1 | 220 of 1800 | 1026 | last board accepted | - | d8fdbeeae83e |
| `multichannel_mixer.place` | 93.368 | 5 | 97.50 | 0 | 0 | yes | 1 | 1096 of 3600 | 995 | last board accepted | - | 43ce61cc9694 |
| `pic_programmer.route` | 79.249 | 9 | 92.80 | 0 | 0 | yes | 1 | 231 of 1800 | 1019 | last board accepted | - | 3dc2a6788b29 |
| `pic_programmer.place` | 83.200 | 9 | 92.80 | 0 | 0 | yes | 1 | 885 of 3600 | 1528 | last board accepted | - | 83e4a3ed9129 |
| `royalblue54l_feather.route` | 73.213 | 54 | 75.89 | 0 | 0 | yes | 1 | 671 of 1800 | 916 | last board accepted | - | 99395ed3eda0 |
| `royalblue54l_feather.place` | 70.825 | 58 | 74.11 | 0 | 0 | yes | 1 | 1900 of 3600 | 1195 | last board accepted | block at 90 % of its budget or more: U1_mcu 162 of 150 s | 76467e52f6c6 |
| `stickhub.route` | 74.108 | 42 | 81.42 | 0 | 0 | yes | 1 | 82 of 1800 | 458 | last board accepted | - | 13e481f5d8f5 |
| `synth_g4_6layer.route` | 95.000 | 0 | 100.00 | 0 | 0 | yes | 0 | 27 of 600 | 416 | last board accepted | - | f82bb6ac79f5 |
| `synth_g4_6layer.place` | 99.166 | 0 | 100.00 | 0 | 0 | yes | 0 | 62 of 1200 | 513 | last board accepted | - | 12080d0e320a |
| `synth_led_2layer.route` | 99.444 | 0 | 100.00 | 0 | 0 | yes | 0 | 14 of 600 | 330 | last board accepted | - | 0bba7f2960bd |
| `synth_led_2layer.place` | 99.444 | 0 | 100.00 | 0 | 0 | yes | 0 | 20 of 1200 | 345 | last board accepted | - | 05a6e5062cd6 |
| `synth_led_6layer.route` | 100.000 | 0 | 100.00 | 0 | 0 | yes | 0 | 18 of 600 | 386 | last board accepted | - | 21dd4b2b1b62 |
| `synth_led_6layer.place` | 100.000 | 0 | 100.00 | 0 | 0 | yes | 0 | 23 of 1200 | 346 | last board accepted | - | 2cf17e74dcc9 |
| `synth_unknown_parts.route` | 96.385 | 0 | 100.00 | 0 | 0 | yes | 0 | 8 of 600 | 273 | last board accepted | - | 95f3bfe5a7e5 |
| `video_4layer.route` | 23.510 | 499 | 0.00 | 0 | 0 | yes | 1 | 3512 of 3600 | 1358 | it returned its checkpoint | 3512 of 3600 s | d3378b881b6d |
| `video_4layer.place` | 25.926 | 499 | 0.00 | 0 | 0 | yes | 1 | 7125 of 7200 | 2677 | it returned its checkpoint | 7125 of 7200 s; block out of its time: U11_mcu, U23_unknown, U24_unknown, U10_unknown, U20_unknown, U9_unknown, U8_unknown, U22_unknown, U2_unknown, U | f56b7295706c |
| `foc_g431.route` | 37.186 | 127 | 47.30 | 11 | 0 | yes | 1 | 1649 of 1800 | 858 | it returned its checkpoint | 1649 of 1800 s | a6199b759de6 |
| `pw_foc_drive.route` | 85.241 | 8 | 91.67 | 0 | 0 | yes | 1 | 108 of 1800 | 637 | last board accepted | - | af0f295797d6 |
| `pw_foc_drive.place` | 77.869 | 14 | 85.42 | 0 | 0 | yes | 1 | 360 of 3600 | 892 | last board accepted | - | c0fba11a87b0 |
| `pw_test1.route` | 100.000 | 0 | 100.00 | 0 | 0 | yes | 0 | 17 of 600 | 465 | last board accepted | - | 1709b0a80e80 |
| `pw_test2.route` | 100.000 | 0 | 100.00 | 0 | 0 | yes | 0 | 17 of 600 | 365 | last board accepted | - | 310f7888d7cc |
| `public_motormonster.route` | 73.488 | 41 | 83.27 | 0 | 0 | yes | 1 | 666 of 1800 | 1503 | last board accepted | - | bb8bd5345639 |
| `public_motormonster.place` | 74.641 | 46 | 81.38 | 0 | 2 | yes | 1 | 1984 of 3600 | 1057 | last board accepted | block at 90 % of its budget or more: U_S1_unknown 172 of 150 s | 119c47319e57 |
| `public_rp2040_minimal.route` | 80.202 | 18 | 87.84 | 0 | 0 | yes | 1 | 282 of 600 | 598 | last board accepted | - | e67f83841828 |
| `public_rp2040_minimal.place` | 71.671 | 34 | 77.03 | 0 | 0 | yes | 1 | 575 of 1200 | 639 | last board accepted | block at 90 % of its budget or more: U3_mcu 154 of 150 s | 770f56f6d87d |
| `h743_fc.place` | 66.720 | 138 | 72.18 | 0 | 0 | yes | 1 | 3080 of 7200 | 1259 | last board accepted | - | 67d654e84916 |
| `esc_rev1.place` | 50.561 | 115 | 52.87 | 1 | 1 | yes | 1 | 3392 of 3600 | 946 | last board accepted | 3392 of 3600 s; block out of its time: U8_gate_driver, U4_current_sense_amp, U1_current_sense_amp; block at 90 % of its budget or more: U3_buck 57 of  | 68cb6907c9c4 |
| `stickhub.place` | 72.858 | 50 | 77.88 | 0 | 0 | yes | 1 | 573 of 3600 | 539 | last board accepted | - | 8f425fb46ed8 |
| `foc_g431.place` | 68.236 | 72 | 70.12 | 0 | 1 | yes | 1 | 2663 of 3600 | 998 | last board accepted | block at 90 % of its budget or more: U5_buck 52 of 54 s, U9_ldo 52 of 56 s | 18c242c50ebb |

## Each row beside `nothing kept` and beside its last judged sample on a kept state

S / open / routed % / DRC errors / hard rules. `Nothing kept`: `batch1_off` (B1), else K-501 judged again (K5). `Last sample`: the off side of the second step (S2), else `batch1_on_three` (ON3); a row with neither was last judged in the column before.

| Row | This run | Nothing kept | dS | Against it | Last sample on a kept state | dS | Against it | The row's spread (one state, nothing tried) | Worse than its last sample? |
|---|---|---|---|---|---|---|---|---|---|
| `public_devobordo.route` | 65.106/37/72.79/1/0 | B1: 62.606/37/72.79/2/0 | +2.500 | S +2.500; DRC 2 -> 1 | S2: 65.106/37/72.79/1/0 | +0.000 | another board, the same numbers | routed 0.00, DRC 0, hard 0 (5 with nothing tried, 8 in all) | - |
| `public_devobordo.place` | 72.836/35/74.26/0/0 | K5: 72.836/35/74.26/0/0 | +0.000 | another board, the same numbers | S2: 72.836/35/74.26/0/0 | +0.000 | another board, the same numbers | 0 (one sample a state; 5 with nothing tried, 6 in all) | - |
| `h743_fc.route` | 77.111/114/77.02/0/0 | K5: 79.898/104/79.03/0/0 | -2.787 | S -2.787; open 104 -> 114 | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | **NAMED: routed % 79.03 -> 77.02 (spread 0.00)** |
| `esc_rev1.route` | 48.272/85/65.16/42/0 | B1: 43.938/105/56.97/61/0 | +4.334 | S +4.334; open 105 -> 85; DRC 61 -> 42 | S2: 43.979/105/56.97/52/0 | +4.293 | S +4.293; open 105 -> 85; DRC 52 -> 42 | routed 15.99, DRC 1, hard 0 (4 with nothing tried, 7 in all) | - |
| `automation.route` | 72.633/62/82.03/0/0 | K5: 74.995/58/83.19/0/0 | -2.362 | S -2.362; open 58 -> 62 | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | **NAMED: routed % 83.19 -> 82.03 (spread 0.00)** |
| `automation.place` | 58.161/107/68.99/2/0 | B1: 69.513/94/72.75/0/0 | -11.352 | S -11.352; open 94 -> 107; DRC 0 -> 2 | ON3: 74.445/33/90.43/1/0 | -16.284 | S -16.284; open 33 -> 107; DRC 1 -> 2 | routed 12.47, DRC 1, hard 0 (3 with nothing tried, 5 in all) | **NAMED: routed % 90.43 -> 68.99 (spread 12.47)** |
| `complex_hierarchy.route` | 89.379/0/100.00/0/0 | K5: 89.379/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | - |
| `complex_hierarchy.place` | 92.858/0/100.00/0/0 | K5: 92.858/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | - |
| `ecc83_tube_amp.route` | 96.905/0/100.00/0/0 | K5: 96.905/0/100.00/0/0 | +0.000 | another board, the same numbers | - | - | - | 0 (one sample a state; 2 with nothing tried, 2 in all) | - |
| `ecc83_tube_amp.place` | 96.459/0/100.00/0/0 | K5: 96.459/0/100.00/0/0 | +0.000 | another board, the same numbers | - | - | - | 0 (one sample a state; 4 with nothing tried, 4 in all) | - |
| `multichannel_mixer.route` | 81.121/6/97.00/0/0 | K5: 89.961/1/99.50/0/0 | -8.840 | S -8.840; open 1 -> 6 | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | **NAMED: routed % 99.50 -> 97.00 (spread 0.00)** |
| `multichannel_mixer.place` | 93.368/5/97.50/0/0 | B1: 93.368/5/97.50/0/0 | +0.000 | another board, the same numbers | ON3: 93.368/5/97.50/0/0 | +0.000 | another board, the same numbers | 0 (one sample a state; 2 with nothing tried, 3 in all) | - |
| `pic_programmer.route` | 79.249/9/92.80/0/0 | K5: 79.249/9/92.80/0/0 | +0.000 | the same board, byte for byte | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | - |
| `pic_programmer.place` | 83.200/9/92.80/0/0 | K5: 83.182/9/92.80/0/0 | +0.018 | S +0.018 | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | - |
| `royalblue54l_feather.route` | 73.213/54/75.89/0/0 | K5: 73.213/54/75.89/0/0 | +0.000 | the same board, byte for byte | - | - | - | routed 0.00, DRC 0, hard 0 (2 with nothing tried, 2 in all) | - |
| `royalblue54l_feather.place` | 70.825/58/74.11/0/0 | B1: NO BOARD | +70.825 | A BOARD (there none, exit 3) | S2: 70.414/59/73.66/0/0 | +0.411 | S +0.411; open 59 -> 58 | 0 (one sample a state; 3 with nothing tried, 4 in all) | - |
| `stickhub.route` | 74.108/42/81.42/0/0 | B1: 74.108/42/81.42/0/0 | +0.000 | another board, the same numbers | S2: 74.108/42/81.42/0/0 | +0.000 | another board, the same numbers | routed 0.00, DRC 0, hard 0 (5 with nothing tried, 9 in all) | - |
| `synth_g4_6layer.route` | 95.000/0/100.00/0/0 | K5: 95.000/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | 0 (one sample a state; 2 with nothing tried, 2 in all) | - |
| `synth_g4_6layer.place` | 99.166/0/100.00/0/0 | K5: 99.166/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | 0 (one sample a state; 4 with nothing tried, 4 in all) | - |
| `synth_led_2layer.route` | 99.444/0/100.00/0/0 | K5: 99.444/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | routed 0.00, DRC 0, hard 0 (3 with nothing tried, 3 in all) | - |
| `synth_led_2layer.place` | 99.444/0/100.00/0/0 | K5: 99.444/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | routed 0.00, DRC 0, hard 0 (6 with nothing tried, 7 in all) | - |
| `synth_led_6layer.route` | 100.000/0/100.00/0/0 | K5: 100.000/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | 0 (one sample a state; 2 with nothing tried, 2 in all) | - |
| `synth_led_6layer.place` | 100.000/0/100.00/0/0 | K5: 100.000/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | 0 (one sample a state; 4 with nothing tried, 4 in all) | - |
| `synth_unknown_parts.route` | 96.385/0/100.00/0/0 | K5: 96.385/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | routed 0.00, DRC 0, hard 0 (6 with nothing tried, 9 in all) | - |
| `video_4layer.route` | 23.510/499/0.00/0/0 | K5: 23.510/499/0.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | - |
| `video_4layer.place` | 25.926/499/0.00/0/0 | B1: 21.664/499/0.00/0/0 | +4.262 | S +4.262 | ON3: 22.679/499/0.00/0/0 | +3.247 | S +3.247 | 0 (one sample a state; 2 with nothing tried, 3 in all) | - |
| `foc_g431.route` | 37.186/127/47.30/11/0 | B1: 45.587/100/58.51/11/0 | -8.401 | S -8.401; open 100 -> 127 | S2: 40.413/122/49.38/4/0 | -3.227 | S -3.227; open 122 -> 127; DRC 4 -> 11 | routed 2.49, DRC 0, hard 0 (4 with nothing tried, 10 in all) | **NAMED: DRC errors 4 -> 11 (spread 0); against side b (L-734 on): DRC errors 0 -> 11 (spread 0)** |
| `pw_foc_drive.route` | 85.241/8/91.67/0/0 | K5: 85.337/8/91.67/0/0 | -0.096 | S -0.096 | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | - |
| `pw_foc_drive.place` | 77.869/14/85.42/0/0 | K5: 81.254/13/86.46/0/0 | -3.385 | S -3.385; open 13 -> 14 | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | **NAMED: routed % 86.46 -> 85.42 (spread 0.00)** |
| `pw_test1.route` | 100.000/0/100.00/0/0 | K5: 100.000/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | 0 (one sample a state; 2 with nothing tried, 2 in all) | - |
| `pw_test2.route` | 100.000/0/100.00/0/0 | K5: 100.000/0/100.00/0/0 | +0.000 | the same board, byte for byte | - | - | - | 0 (one sample a state; 2 with nothing tried, 2 in all) | - |
| `public_motormonster.route` | 73.488/41/83.27/0/0 | K5: 73.820/40/83.67/0/0 | -0.332 | S -0.332; open 40 -> 41 | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | **NAMED: routed % 83.67 -> 83.27 (spread 0.00)** |
| `public_motormonster.place` | 74.641/46/81.38/0/2 | K5: 74.391/45/81.78/0/2 | +0.250 | S +0.250; open 45 -> 46 | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | **NAMED: routed % 81.78 -> 81.38 (spread 0.00)** |
| `public_rp2040_minimal.route` | 80.202/18/87.84/0/0 | B1: 69.184/21/85.81/2/0 | +11.018 | S +11.018; open 21 -> 18; DRC 2 -> 0 | S2: 79.184/21/85.81/0/0 | +1.018 | S +1.018; open 21 -> 18 | 0 (one sample a state; 4 with nothing tried, 7 in all) | - |
| `public_rp2040_minimal.place` | 71.671/34/77.03/0/0 | K5: 71.671/34/77.03/0/0 | +0.000 | another board, the same numbers | S2: 71.671/34/77.03/0/0 | +0.000 | another board, the same numbers | routed 0.00, DRC 0, hard 0 (6 with nothing tried, 7 in all) | - |
| `h743_fc.place` | 66.720/138/72.18/0/0 | K5: 68.090/129/73.99/0/0 | -1.370 | S -1.370; open 129 -> 138 | - | - | - | 0 (one sample a state; 1 with nothing tried, 1 in all) | **NAMED: routed % 73.99 -> 72.18 (spread 0.00)** |
| `esc_rev1.place` | 50.561/115/52.87/1/1 | B1: 49.151/118/51.64/1/1 | +1.410 | S +1.410; open 118 -> 115 | S2: 49.398/106/56.56/7/1 | +1.163 | S +1.163; open 106 -> 115; DRC 7 -> 1 | routed 13.53, DRC 0, hard 0 (4 with nothing tried, 6 in all) | worse inside its spread: routed % 56.56 -> 52.87 |
| `stickhub.place` | 72.858/50/77.88/0/0 | B1: 72.403/52/76.99/0/0 | +0.455 | S +0.455; open 52 -> 50 | S2: 72.403/52/76.99/0/0 | +0.455 | S +0.455; open 52 -> 50 | 0 (one sample a state; 3 with nothing tried, 5 in all) | - |
| `foc_g431.place` | 68.236/72/70.12/0/1 | B1: 65.548/80/66.80/0/1 | +2.688 | S +2.688; open 80 -> 72 | S2: 61.798/96/60.17/0/1 | +6.438 | S +6.438; open 96 -> 72 | routed 13.69, DRC 0, hard 0 (5 with nothing tried, 10 in all) | - |

### Rows the second step sampled more than once

`off2`: a second run of the kept state with nothing tried, started in the same second as `off`. `b`: L-734 + L-733 on that state - L-734 is kept since (D-301), L-733 acted on no side.

| Row | This run | S2 off | S2 off2 | S2 b (L-734 + L-733) | This run against b |
|---|---|---|---|---|---|
| `public_devobordo.route` | 65.106/37/72.79/1/0 | 65.106/37/72.79/1/0 | - | 65.106/37/72.79/1/0 | another board, the same numbers |
| `esc_rev1.route` | 48.272/85/65.16/42/0 | 43.979/105/56.97/52/0 | - | 43.991/105/56.97/50/0 | S +4.281; open 105 -> 85; DRC 50 -> 42 |
| `foc_g431.route` | 37.186/127/47.30/11/0 | 40.413/122/49.38/4/0 | - | 52.413/122/49.38/0/0 | S -15.227; open 122 -> 127; DRC 0 -> 11 |
| `public_rp2040_minimal.route` | 80.202/18/87.84/0/0 | 79.184/21/85.81/0/0 | - | 79.184/21/85.81/0/0 | S +1.018; open 21 -> 18 |
| `esc_rev1.place` | 50.561/115/52.87/1/1 | 49.398/106/56.56/7/1 | 37.963/139/43.03/7/1 | - | - |
| `foc_g431.place` | 68.236/72/70.12/0/1 | 61.798/96/60.17/0/1 | 65.548/80/66.80/0/1 | - | - |

## Rows that end otherwise than their last judged sample

- `h743_fc.route`: S -2.787; open 104 -> 114 (against k501_all.rejudged)
- `esc_rev1.route`: S +4.293; open 105 -> 85; DRC 52 -> 42 (against step2_esc_rev1.route_off)
- `automation.route`: S -2.362; open 58 -> 62 (against k501_all.rejudged)
- `automation.place`: S -16.284; open 33 -> 107; DRC 1 -> 2 (against batch1_on_three)
- `multichannel_mixer.route`: S -8.840; open 1 -> 6 (against k501_all.rejudged)
- `pic_programmer.place`: S +0.018 (against k501_all.rejudged)
- `royalblue54l_feather.place`: S +0.411; open 59 -> 58 (against step2_royalblue54l_feather.place_off)
- `video_4layer.place`: S +3.247 (against batch1_on_three)
- `foc_g431.route`: S -3.227; open 122 -> 127; DRC 4 -> 11 (against step2_foc_g431.route_off)
- `pw_foc_drive.route`: S -0.096 (against k501_all.rejudged)
- `pw_foc_drive.place`: S -3.385; open 13 -> 14 (against k501_all.rejudged)
- `public_motormonster.route`: S -0.332; open 40 -> 41 (against k501_all.rejudged)
- `public_motormonster.place`: S +0.250; open 45 -> 46 (against k501_all.rejudged)
- `public_rp2040_minimal.route`: S +1.018; open 21 -> 18 (against step2_public_rp2040_minimal.route_off)
- `h743_fc.place`: S -1.370; open 129 -> 138 (against k501_all.rejudged)
- `esc_rev1.place`: S +1.163; open 106 -> 115; DRC 7 -> 1 (against step2_esc_rev1.place_off)
- `stickhub.place`: S +0.455; open 52 -> 50 (against step2_stickhub.place_off)
- `foc_g431.place`: S +6.438; open 96 -> 72 (against step2_foc_g431.place_off)

14 of 39 rows published the board of their last judged sample byte for byte: `complex_hierarchy.route`, `complex_hierarchy.place`, `pic_programmer.route`, `royalblue54l_feather.route`, `synth_g4_6layer.route`, `synth_g4_6layer.place`, `synth_led_2layer.route`, `synth_led_2layer.place`, `synth_led_6layer.route`, `synth_led_6layer.place`, `synth_unknown_parts.route`, `video_4layer.route`, `pw_test1.route`, `pw_test2.route`.

## Rows worse than their last judged sample in routed %, DRC errors or hard rules

**NAMED - worse beyond the spread the row has shown** (each gets one side-by-side pair before the owner is told):
- `h743_fc.route` - routed % 79.03 -> 77.02 (spread 0.00) [last sample: k501_all.rejudged; the row's spread: 0 (one sample a state; 1 with nothing tried, 1 in all)]
- `automation.route` - routed % 83.19 -> 82.03 (spread 0.00) [last sample: k501_all.rejudged; the row's spread: 0 (one sample a state; 1 with nothing tried, 1 in all)]
- `automation.place` - routed % 90.43 -> 68.99 (spread 12.47) [last sample: batch1_on_three; the row's spread: routed 12.47, DRC 1, hard 0 (3 with nothing tried, 5 in all)]
- `multichannel_mixer.route` - routed % 99.50 -> 97.00 (spread 0.00) [last sample: k501_all.rejudged; the row's spread: 0 (one sample a state; 1 with nothing tried, 1 in all)]
- `foc_g431.route` - DRC errors 4 -> 11 (spread 0); against side b (L-734 on): DRC errors 0 -> 11 (spread 0) [last sample: step2_foc_g431.route_off; the row's spread: routed 2.49, DRC 0, hard 0 (4 with nothing tried, 10 in all)]
- `pw_foc_drive.place` - routed % 86.46 -> 85.42 (spread 0.00) [last sample: k501_all.rejudged; the row's spread: 0 (one sample a state; 1 with nothing tried, 1 in all)]
- `public_motormonster.route` - routed % 83.67 -> 83.27 (spread 0.00) [last sample: k501_all.rejudged; the row's spread: 0 (one sample a state; 1 with nothing tried, 1 in all)]
- `public_motormonster.place` - routed % 81.78 -> 81.38 (spread 0.00) [last sample: k501_all.rejudged; the row's spread: 0 (one sample a state; 1 with nothing tried, 1 in all)]
- `h743_fc.place` - routed % 73.99 -> 72.18 (spread 0.00) [last sample: k501_all.rejudged; the row's spread: 0 (one sample a state; 1 with nothing tried, 1 in all)]

Worse, inside the spread the row has shown:
- `esc_rev1.place` - routed % 56.56 -> 52.87 [last sample: step2_esc_rev1.place_off; the row's spread: routed 13.53, DRC 0, hard 0 (4 with nothing tried, 6 in all)]

## Rows bound by time

9 of 39 rows (the rule of bench/loop_rows.py: at its limit, at 90 % of a limit or a budget, a block out of its time):

- `automation.place`: 6784 of 7200 s; block out of its time: U2_ldo, U6_optocoupler, U8_optocoupler, U10_optocoupler, U11_optocoupler, U12_optocoupler, U13_optocoupler, U14_optocoupler, U15_optocoupler, U16_optocoupler, U17_optocoupler, U27_optocoupler, U29_optocoupler, U30_optocou
- `royalblue54l_feather.place`: block at 90 % of its budget or more: U1_mcu 162 of 150 s
- `video_4layer.route`: 3512 of 3600 s
- `video_4layer.place`: 7125 of 7200 s; block out of its time: U11_mcu, U23_unknown, U24_unknown, U10_unknown, U20_unknown, U9_unknown, U8_unknown, U22_unknown, U2_unknown, U3_logic, RR7_resistor_network, U4_logic, RR8_resistor_network, U12_unknown, U13_unknown, U14_unknown, U15_unkn
- `foc_g431.route`: 1649 of 1800 s
- `public_motormonster.place`: block at 90 % of its budget or more: U_S1_unknown 172 of 150 s
- `public_rp2040_minimal.place`: block at 90 % of its budget or more: U3_mcu 154 of 150 s
- `esc_rev1.place`: 3392 of 3600 s; block out of its time: U8_gate_driver, U4_current_sense_amp, U1_current_sense_amp; block at 90 % of its budget or more: U3_buck 57 of 36 s, U5_buck 64 of 33 s, U9_ldo 63 of 28 s, U6_opamp 89 of 71 s; the blocks' stage 1754 of 1780 s
- `foc_g431.place`: block at 90 % of its budget or more: U5_buck 52 of 54 s, U9_ldo 52 of 56 s

Over its time limit (bench/score.py counts `over_time` from the first second; the seconds are the row's own, as the runner measured its process): 0 of 39 rows.

- none

Made 2026-12-04T07:35:15+05:30 by `python bench/verify/k504_report.py` from results/runs/k504_baseline/ and the runs since K-501 (63 run folders read for the samples).
