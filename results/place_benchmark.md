# Place + route benchmark: `pcbx all` on the place rows, `pcbx route` on the route rows (task K-501)

Written 2026-12-02T17:21:34+05:30 by `python bench/verify/k501_report.py` (CHECKER-B). ONE full run of `bench/run_benchmark.py`: the engine runs `pcbx route` on the frozen route input of each of the 21 route rows (the human placement, every track and via removed) and `pcbx all` on the frozen place input of each of the 18 place rows (the parts beside the board, no copper) inside the row's time limit; the frozen `bench/score.py` judges what comes back with the judge of that state, beside the human original of the same board (the baseline of K-222). Human numbers stand in brackets. Nothing was adjusted.

## 1. The run

| | |
|---|---|
| Run folder | `results/runs/k501_all` |
| Label | K-501: pcbx all - the 39 place and route rows |
| Started / finished | 2026-12-02T11:45:39+05:30 / 2026-12-02T17:14:05+05:30 |
| Wall time | 328.8 min |
| Rows side by side | 3 |
| Backend of the route stage | the engine default (`own`) |
| Engine (the snapshot the run executed) | `09a3535b1256` |
| Judge | `175a0066e5b1` |
| Knowledge | `78212c8e8e37` |
| Inputs of the judge | `27a65717c54e` |
| One state from the first row to the last | yes |
| Human references not of this judge | 0 |
| Rows with a result | 37 of 39 |
| **Total score** (mean of S over the 39 rows, a row without a result counts 0) | **74.491** (human over the same 39 rows: 81.543) |
| Mean of S over the 37 rows with a result | 78.518 (human on those rows: 81.326 - what the frozen summary calls `human_total_score`) |
| By stage | route 77.852, place 70.57 |
| Largest process tree of a row | 2360.1 MB |
| Rows above 3072 MB | none |
| Rows ended because the PC ran out of memory | none |
| Least free memory of the PC during the run | 535.1 MB |
| Times the PC was short of memory by something outside the run | 5; 12:00:08 - 12:00:14 (least 887.0 MB free, largest row then `esc_rev1.route` with 976.2 MB); 12:01:09 - 12:01:54 (least 674.3 MB free, largest row then `esc_rev1.route` with 983.5 MB); 12:02:08 - 12:02:10 (least 1022.1 MB free, largest row then `esc_rev1.route` with 911.0 MB); 12:08:49 - 12:09:07 (least 726.2 MB free, largest row then `esc_rev1.route` with 907.3 MB); 14:08:11 - 14:08:13 (least 950.2 MB free, largest row then `video_4layer.route` with 1061.8 MB) |
| Load of the PC while the run was going (179 looks of mine, irregular) | CPU 6 - 100 %, mean 54 %; free memory 1283 - 7166 MB |

The PC (15.8 GB of memory, 12 logical processors) was shared with five other chats; beside the run they ran jobs of their own under the start gate in force at the hour (D-203 / D-221, from 15:03 D-230, from 16:26 D-236: a job of at most 600 MB that leaves 2 GB free; one job a chat, two from 16:26). A row's limit is wall-clock time: every time and every result here was measured under that load.

## 2. The 39 rows

K-501: pcbx all - the 39 place and route rows - 2026-12-02T17:14:04+05:30. full benchmark; jobs 3; engine 09a3535b1256 (snapshot); PC SHORT OF MEMORY 5 time(s) by something outside the run (least 674 MB free): its times are measured under that

Rows shown: 39; with a result: 37; 100 % routed, 0 DRC errors, valid and inside the time limit: 13. Mean score of these rows: **74.491** (human 81.326 over the 37 rows with a reference in the run). A row without a result counts 0. Human numbers in brackets.

| Row | Routed % (human) | Placed % | Unconnected | DRC errors (human) | Vias (human) | Engineering score (human) | Critical-net checks | Time s | Limit s | Score S (human) | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `public_devobordo.route` | 72.79 (100) | - | 37 | 2 (0) | 59 (46) | 65.35 (79.32) | 11/21 | 238 | 600 | 62.606 (93.007) |  |
| `public_devobordo.place` | 74.26 (100) | 100 | 35 | 0 (0) | 58 (46) | 69.44 (79.32) | 8/21 | 490 | 1200 | 72.836 (93.007) |  |
| `h743_fc.route` | 79.03 (100) | - | 104 | 0 (0) | 370 (470) | 75.01 (85.06) | 126/196 | 3214 | 3600 | 79.898 (95.583) |  |
| `esc_rev1.route` | 40.98 (100) | - | 144 | 60 (1) | 10 (618) | 39.41 (63.63) | 12/77 | 1674 | 1800 | 32.227 (82.369) |  |
| `automation.route` | 83.19 (100) | - | 58 | 0 (0) | 206 (293) | 54.54 (59.49) | 9/27 | 3466 | 3600 | 74.995 (84.861) |  |
| `automation.place` | 85.8 (100) | 100 | 49 | 1 (0) | 195 (293) | 66.18 (59.49) | 11/27 | 6883 | 7200 | 71.998 (84.861) |  |
| `complex_hierarchy.route` | 100 (100) | - | 0 | 0 (0) | 58 (0) | 69.91 (65.62) | 5/5 | 109 | 1800 | 89.379 (93.124) |  |
| `complex_hierarchy.place` | 100 (100) | 100 | 0 | 0 (0) | 63 (0) | 87.45 (65.62) | 5/5 | 357 | 3600 | 92.858 (93.124) |  |
| `ecc83_tube_amp.route` | 100 (100) | - | 0 | 0 (0) | 2 (0) | 91.67 (91.67) | - | 27 | 600 | 96.905 (98.334) |  |
| `ecc83_tube_amp.place` | 100 (100) | 100 | 0 | 0 (0) | 3 (0) | 91.67 (91.67) | - | 71 | 1200 | 96.459 (98.334) |  |
| `multichannel_mixer.route` | 99.5 (100) | - | 1 | 0 (24) | 90 (29) | 67.15 (67.5) | 2/2 | 207 | 1800 | 89.961 (79.1) |  |
| `multichannel_mixer.place` | 97.5 (100) | 100 | 5 | 0 (24) | 155 (29) | 92.91 (67.5) | 2/2 | 1612 | 3600 | 93.368 (79.1) |  |
| `pic_programmer.route` | 92.8 (100) | - | 9 | 0 (4) | 51 (6) | 53.44 (46.7) | 5/8 | 340 | 1800 | 79.249 (73.59) |  |
| `pic_programmer.place` | 92.8 (100) | 100 | 9 | 0 (4) | 73 (6) | 74.39 (46.7) | 5/8 | 1377 | 3600 | 83.182 (73.59) |  |
| `royalblue54l_feather.route` | 75.89 (100) | - | 54 | 0 (186) | 136 (183) | 62.36 (84.4) | 36/90 | 838 | 1800 | 73.213 (81.516) |  |
| `royalblue54l_feather.place` | - (-) | - | - | - (-) | - (-) | - (-) | - | - | 3600 | 0 (-) | NO RESULT (refused by the gate: # REFUSED - pcbx all on RoyalBlue54L-Feather The candidate board broke a hard rule and was not publi) |
| `stickhub.route` | 81.42 (100) | - | 42 | 0 (0) | 53 (87) | 54.98 (55.05) | 9/27 | 96 | 1800 | 74.108 (83.603) |  |
| `synth_g4_6layer.route` | 100 (100) | - | 0 | 0 (93) | 23 (32) | 75 (75) | 11/11 | 41 | 600 | 95 (80.16) |  |
| `synth_g4_6layer.place` | 100 (100) | 100 | 0 | 0 (93) | 21 (32) | 95.83 (75) | 11/11 | 89 | 1200 | 99.166 (80.16) |  |
| `synth_led_2layer.route` | 100 (100) | - | 0 | 0 (6) | 4 (3) | 100 (100) | 2/2 | 20 | 600 | 99.444 (87.143) |  |
| `synth_led_2layer.place` | 100 (100) | 100 | 0 | 0 (6) | 4 (3) | 100 (100) | 2/2 | 27 | 1200 | 99.444 (87.143) |  |
| `synth_led_6layer.route` | 100 (100) | - | 0 | 0 (3) | 6 (13) | 100 (100) | 4/4 | 23 | 600 | 100 (88.75) |  |
| `synth_led_6layer.place` | 100 (100) | 100 | 0 | 0 (3) | 6 (13) | 100 (100) | 4/4 | 33 | 1200 | 100 (88.75) |  |
| `synth_unknown_parts.route` | 100 (37.5) | - | 0 | 0 (4) | 6 (0) | 95.56 (64.44) | - | 12 | 600 | 96.385 (46.513) |  |
| `video_4layer.route` | 0 (100) | - | at least 499 (KiCad's connectivity: 1019, not scored) | 0 (0) | 252 (808) | 38.66 (60.23) | 33/424 | 3557 | 3600 | 23.51 (89.593) |  |
| `video_4layer.place` | - (-) | - | - | - (-) | - (-) | - (-) | - | - | 7200 | 0 (-) | NO RESULT (refused by the gate: # REFUSED - pcbx all on video The candidate board broke a hard rule and was not published. It is kep) |
| `foc_g431.route` | 49.38 (95.44) | - | 122 | 11 (4) | 32 (425) | 40.91 (53.08) | 17/82 | 1694 | 1800 | 38.663 (72.569) |  |
| `pw_foc_drive.route` | 91.67 (100) | - | 8 | 0 (0) | 38 (66) | 68.35 (81.82) | 5/8 | 88 | 1800 | 85.337 (95.114) |  |
| `pw_foc_drive.place` | 86.46 (100) | 100 | 13 | 0 (0) | 28 (66) | 68.51 (81.82) | 4/8 | 305 | 3600 | 81.254 (95.114) |  |
| `pw_test1.route` | 100 (0) | - | 0 | 0 (0) | 0 (0) | 100 (33.33) | 4/4 | 21 | 600 | 100 (21.666) |  |
| `pw_test2.route` | 100 (0) | - | 0 | 0 (0) | 0 (0) | 100 (26.32) | 2/2 | 25 | 600 | 100 (20.264) |  |
| `public_motormonster.route` | 83.67 (100) | - | 40 | 0 (1) | 68 (246) | 43.92 (54.49) | 51/127 | 664 | 1800 | 73.82 (80.17) |  |
| `public_motormonster.place` | 81.78 (100) | 100 | 45 | 0 (1) | 79 (246) | 51.49 (54.49) | 51/124 | 2047 | 3600 | 74.391 (80.17) | REFUSED BY A HARD RULE (2 broken) |
| `public_rp2040_minimal.route` | 87.84 (100) | - | 18 | 2 (1) | 83 (34) | 64.33 (83.07) | 22/34 | 330 | 600 | 70.202 (88.526) |  |
| `public_rp2040_minimal.place` | 77.03 (100) | 100 | 34 | 0 (2) | 58 (34) | 61.22 (83.07) | 12/34 | 624 | 1200 | 71.671 (86.026) |  |
| `h743_fc.place` | 73.99 (100) | 96.13 | 129 | 0 (0) | 309 (470) | 47.86 (85.06) | 84/191 | 3597 | 7200 | 68.09 (95.583) |  |
| `esc_rev1.place` | 26.23 (100) | 99 | 180 | 7 (1) | 0 (618) | 48.07 (63.63) | 6/77 | 3043 | 3600 | 26.55 (82.369) |  |
| `stickhub.place` | 76.99 (100) | 100 | 52 | 0 (0) | 66 (87) | 64.18 (55.05) | 6/27 | 698 | 3600 | 72.403 (83.603) |  |
| `foc_g431.place` | 67.22 (95.44) | 100 | 79 | 0 (4) | 74 (425) | 48.06 (53.08) | 41/82 | 3198 | 3600 | 66.583 (72.569) | REFUSED BY A HARD RULE (1 broken) |

KiCad's DRC report is cut off (CASE-048, ACCEPTANCE_NOTES N-018): it lists at most 499 unconnected items and 499 clearance violations, and at most 199 violations of any other type. The frozen score counts the list. 'at least N' marks a count at that cap; the number of open connections from KiCad's own connectivity (after KiCad's fill) is shown beside it and is NOT scored. Routed % of such a row reads too low for a partly routed result, never too high. At a cap: `video_4layer.route`: the list of unconnected items is full; KiCad's connectivity counts 1019.

Unconnected of the human references (the table gives their routed %; KiCad's count in the baseline of K-222): 0 on 34 of the 39 rows; open connections of the others: `synth_unknown_parts.route` 5 of 8, `foc_g431.route` 11 of 241, `pw_test1.route` 10 of 10, `pw_test2.route` 8 of 8, `foc_g431.place` 11 of 241. A human reference has no run time.

## 3. By stage

| Stage | Rows | With a result | 100 % routed | 0 DRC errors | 100 % routed, 0 DRC errors, no hard rule broken, inside the limit | A hard rule broken | Exit 0 / 1 / other | Mean S over all rows of the stage, a row without a result counts 0 (human over all its rows) | Mean S over the rows with a result (human on those rows) |
|---|---|---|---|---|---|---|---|---|---|
| route | 21 | 21 | 8 | 17 | 8 | 0 | 8 / 13 / 0 | 77.852 (77.884) | 77.852 (77.884) |
| place | 18 | 16 | 5 | 14 | 5 | 2 | 5 / 11 / 2 | 70.570 (85.812) | 79.391 (85.844) |

Rows with a refusal, a broken hard rule, a returned checkpoint, an exit code other than 0 / 1 or no score:

- `esc_rev1.route`: the engine returned its last checkpoint the judge had accepted (what it laid after it was refused or ran out of time)
- `royalblue54l_feather.place`: NO SCORE: exit 3 - the engine refused its own candidate and published no board (REFUSED.md in the row's out folder); the engine's own gate refused: HR-SI-08; invalid: no result; exit code 3
- `video_4layer.route`: the engine returned its last checkpoint the judge had accepted (what it laid after it was refused or ran out of time)
- `video_4layer.place`: NO SCORE: exit 3 - the engine refused its own candidate and published no board (REFUSED.md in the row's out folder); the engine's own gate refused: HR-SI-08; invalid: no result; exit code 3; the engine returned the input unchanged
- `foc_g431.route`: the engine returned its last checkpoint the judge had accepted (what it laid after it was refused or ran out of time)
- `public_motormonster.place`: the judge (`pcbx check` with the judge inputs, against the row's input): 2 hard rule(s) broken - HR-SI-01, HR-PWR-01 - although the engine's own gate had accepted the board
- `foc_g431.place`: the judge (`pcbx check` with the judge inputs, against the row's input): 1 hard rule(s) broken - HR-PWR-01 - although the engine's own gate had accepted the board

What the coordinator wrote about two of these rows (2026-12-02 16:54; BUILDER-C's measurement and the coordinator's reading - NOT measured by this benchmark, which reports the row as it came):

- `video_4layer.place`: its exit 3 is the GATE's count, not the placement - two bars of thermal spokes of 0.5 mm2 were counted as pieces of the +5V plane (ACCEPTANCE_NOTES N-023s; task K-223). The row is run once more for the loop's baseline when K-223 and B-504R are in the tree.
- `royalblue54l_feather.place`: its exit 3 is the placement's (task B-509).

## 4. esc_rev1.place: the commutation loops (E8) beside the human ones

The row in run `k501_all`: exit code 1, 3043.3 s of 3600 s; 99 of 100 parts placed, 0 of 14 blocks locked; 180 of 244 connections open; score 26.55, routed 26.23 %, 7 DRC errors, hard rules broken 0; the gate: ok.

Definition (the judge's): nearest capacitor: smallest sum of the centre distances capacitor+ to high-side drain and low-side source to capacitor-; path: copper of the three nets from pad to pad, zone fills and via barrels included, the way through the parts not counted.


| Half bridge | Human: capacitor | Human: loop area mm2 | Human: path mm (supply / switch node / return) | pcbx: capacitor | pcbx: loop area mm2 | pcbx: path mm (supply / switch node / return) | Area pcbx / human | Path pcbx / human | E8 passes |
|---|---|---|---|---|---|---|---|---|---|
| Q5/Q6 | C32 | 59.82 | 9.2 (0.9 / 5.82 / 2.48) | C14 | 25.98 | NO COPPER PATH (no copper / no copper / 4.38) | 0.43 | - | area yes, path NO |
| Q7/Q8 | C8 | 63.77 | 10.49 (1.1 / 5.98 / 3.41) | C8 | 4.83 | NO COPPER PATH (no copper / no copper / no copper) | 0.08 | - | area yes, path NO |
| Q1/Q2 | C5 | 45.94 | 18.01 (2.77 / 1.9 / 13.34) | C34 | 5.79 | NO COPPER PATH (no copper / no copper / no copper) | 0.13 | - | area yes, path NO |
| Q3/Q4 | C5 | 59.98 | 9.18 (1.0 / 5.7 / 2.48) | C5 | 8.63 | NO COPPER PATH (no copper / no copper / no copper) | 0.14 | - | area yes, path NO |
| Q9/Q10 | C9 | 57.62 | 22.71 (0.9 / 1.9 / 19.91) | C33 | 5.08 | NO COPPER PATH (no copper / no copper / 14.41) | 0.09 | - | area yes, path NO |
| Q11/Q12 | C9 | 33.89 | 41.33 (2.67 / 5.41 / 33.25) | C9 | 7.21 | NO COPPER PATH (no copper / no copper / no copper) | 0.21 | - | area yes, path NO |

Of 6 half bridges the loop area is smaller than the human one on 6 and larger on 0; the copper path round the loop is NOT CLOSED on 6 (a leg of it - supply, switch node or return - has no copper: the nets are not routed through) and longer than the human one on 0 of the others. E8 items passed: 6 of 12 (the human reference: 12 of 12 - it is its own limit; an area passes up to the human value + 2 %, a path that is not closed fails).

## 5. Rows bound by time

A row counts as bound by time when it ended at its limit, used 90% of it or more, or - a place row - had a block out of its routing time or within 10 % of its budget, or the blocks' stage within 10 % of its share. Such a row depends on the load of the PC; a second run of it need not give the same result (section 7). 12 of 39 rows:

- `esc_rev1.route`: 1674 of 1800 s
- `automation.route`: 3466 of 3600 s
- `automation.place`: 6883 of 7200 s; block out of its time: U5_mcu, U1_ldo, U2_ldo, U18_transceiver, U19_memory, U20_opamp, U6_optocoupler, U8_optocoupler, U9_optocoupler, U10_optocoupler, U11_optocoupler, U12_optocoupler, U13_optocoupler, U14_optocoupler, U15_optocoupler, U16_optocoupler, U17_optocoupler, U26_optocoupler, U27_optocoupler, U28_optocoupler, U29_optocoupler, U30_optocoupler, U31_optocoupler, U32_optocoupler, U33_optocoupler; block at 90 % of its budget or more: U3_buck 62 of 42 s, U7_optocoupler 67 of 68 s, J7_conn 173 of 150 s; the blocks' stage 3447 of 3596 s
- `pic_programmer.place`: block at 90 % of its budget or more: U3_ldo 32 of 30 s
- `royalblue54l_feather.place`: block at 90 % of its budget or more: U1_mcu 164 of 150 s, U2_unknown 143 of 150 s
- `video_4layer.route`: 3557 of 3600 s
- `video_4layer.place`: 7178 of 7200 s; block out of its time: U11_mcu, U23_unknown, U24_unknown, U10_unknown, U20_unknown, U9_unknown, U8_unknown, U22_unknown, U2_unknown, U3_logic, RR7_resistor_network, U4_logic, RR8_resistor_network, U12_unknown, U13_unknown, U14_unknown, U15_unknown, U16_unknown, U17_unknown, U18_unknown, U19_unknown, U5_logic, U6_logic, RR1_resistor_network, RR2_resistor_network, RR3_resistor_network, RR4_resistor_network, RR5_resistor_network, RR6_resistor_network, U7_unknown, U21_unknown, L6_unknown, U1_unknown, BUS1_conn, W4_conn, W5_conn; the blocks' stage 4751 of 3591 s
- `foc_g431.route`: 1694 of 1800 s
- `public_motormonster.place`: block out of its time: U_S1_unknown; block at 90 % of its budget or more: U1_ldo 32 of 34 s
- `public_rp2040_minimal.place`: block at 90 % of its budget or more: U3_mcu 158 of 150 s
- `esc_rev1.place`: block out of its time: U9_ldo, U4_current_sense_amp, U1_current_sense_amp, U6_opamp; block at 90 % of its budget or more: Q11_bridge 54 of 56 s, U3_buck 64 of 33 s, U5_buck 62 of 29 s, U8_gate_driver 107 of 100 s; the blocks' stage 1765 of 1776 s
- `foc_g431.place`: block at 90 % of its budget or more: U3_buck 49 of 49 s, U5_buck 70 of 43 s, U9_ldo 66 of 43 s, U8_gate_driver 166 of 150 s

Seconds of each row (the engine's step is what the limit is held against; judging = `pcbx check` with the judge inputs and the frozen score after it; wall = from the row's start to its score, as the stamps of its `log.txt` say):

| Row | Engine s | Limit s | % of the limit | Judging s | Wall s | Largest process tree MB | Bound by time |
|---|---:|---:|---:|---:|---:|---:|---|
| `public_devobordo.route` | 238 | 600 | 40 | 33 | 271 | 747.5 |  |
| `public_devobordo.place` | 490 | 1200 | 41 | 35 | 525 | 753.7 |  |
| `h743_fc.route` | 3214 | 3600 | 89 | 84 | 3298 | 1625.6 |  |
| `esc_rev1.route` | 1674 | 1800 | 93 | 145 | 1819 | 1254.7 | yes |
| `automation.route` | 3466 | 3600 | 96 | 66 | 3532 | 1079.6 | yes |
| `automation.place` | 6883 | 7200 | 96 | 159 | 7042 | 1974.8 | yes |
| `complex_hierarchy.route` | 109 | 1800 | 6 | 18 | 127 | 603.7 |  |
| `complex_hierarchy.place` | 357 | 3600 | 10 | 18 | 375 | 707.8 |  |
| `ecc83_tube_amp.route` | 27 | 600 | 4 | 16 | 43 | 402.9 |  |
| `ecc83_tube_amp.place` | 71 | 1200 | 6 | 13 | 84 | 419.5 |  |
| `multichannel_mixer.route` | 207 | 1800 | 12 | 50 | 257 | 1012.5 |  |
| `multichannel_mixer.place` | 1612 | 3600 | 45 | 40 | 1652 | 1049.1 |  |
| `pic_programmer.route` | 340 | 1800 | 19 | 32 | 372 | 1020.3 |  |
| `pic_programmer.place` | 1377 | 3600 | 38 | 22 | 1399 | 1496.6 | yes |
| `royalblue54l_feather.route` | 838 | 1800 | 47 | 58 | 896 | 880.7 |  |
| `royalblue54l_feather.place` | 3220 | 3600 | 89 | - | 3220 | 1236.4 | yes |
| `stickhub.route` | 96 | 1800 | 5 | 24 | 121 | 456.4 |  |
| `synth_g4_6layer.route` | 41 | 600 | 7 | 16 | 57 | 517.0 |  |
| `synth_g4_6layer.place` | 89 | 1200 | 7 | 14 | 103 | 550.7 |  |
| `synth_led_2layer.route` | 20 | 600 | 3 | 13 | 33 | 329.6 |  |
| `synth_led_2layer.place` | 27 | 1200 | 2 | 12 | 39 | 348.9 |  |
| `synth_led_6layer.route` | 23 | 600 | 4 | 13 | 36 | 385.4 |  |
| `synth_led_6layer.place` | 33 | 1200 | 3 | 12 | 45 | 446.2 |  |
| `synth_unknown_parts.route` | 12 | 600 | 2 | 10 | 22 | 270.1 |  |
| `video_4layer.route` | 3557 | 3600 | 99 | 92 | 3649 | 1355.1 | yes |
| `video_4layer.place` | 7178 | 7200 | 100 | - | 7178 | 2360.1 | yes |
| `foc_g431.route` | 1694 | 1800 | 94 | 156 | 1850 | 897.3 | yes |
| `pw_foc_drive.route` | 88 | 1800 | 5 | 22 | 110 | 670.6 |  |
| `pw_foc_drive.place` | 305 | 3600 | 8 | 24 | 329 | 708.9 |  |
| `pw_test1.route` | 21 | 600 | 4 | 17 | 38 | 472.9 |  |
| `pw_test2.route` | 25 | 600 | 4 | 11 | 36 | 461.3 |  |
| `public_motormonster.route` | 664 | 1800 | 37 | 51 | 715 | 1427.2 |  |
| `public_motormonster.place` | 2047 | 3600 | 57 | 64 | 2111 | 1200.3 | yes |
| `public_rp2040_minimal.route` | 330 | 600 | 55 | 21 | 351 | 512.3 |  |
| `public_rp2040_minimal.place` | 624 | 1200 | 52 | 18 | 642 | 665.6 | yes |
| `h743_fc.place` | 3597 | 7200 | 50 | 48 | 3645 | 1255.1 |  |
| `esc_rev1.place` | 3043 | 3600 | 85 | 38 | 3081 | 986.0 | yes |
| `stickhub.place` | 698 | 3600 | 19 | 15 | 713 | 468.6 |  |
| `foc_g431.place` | 3198 | 3600 | 89 | 161 | 3359 | 845.0 | yes |
| **all 39 rows** | 51533 | | | 1641 | 53175 | | 12 rows |

The run took 328.8 min with 3 rows side by side: 14.77 row-hours in 5.48 hours (2.70 rows at work on average).

## 6. The route rows against K-301 (`route_own`: the same rows and limits, the engine before the repairs)

K-301 ran engine `7435df141911` with the judge `c251b12a7710`; this run engine `09a3535b1256` with the judge `175a0066e5b1`. The two judges differ (K-221): a difference of S is the engine's AND the judge's; routed %, open connections, DRC errors and vias are KiCad's counts.

| Row | Routed % K-301 -> now | Open | DRC errors | Vias | Hard rules broken | S K-301 -> now | Seconds |
|---|---|---|---|---|---|---|---|
| `public_devobordo.route` | 72.79 | 37 | 2 | 59 | 0 | 62.606 | 238 |
| `h743_fc.route` | 64.52 -> 79.03 | 176 -> 104 | 0 | 187 -> 370 | 0 | 67.547 -> 79.898 | 2193 -> 3214 |
| `esc_rev1.route` | 45.90 -> 40.98 | 132 -> 144 | 73 -> 60 | 6 -> 10 | 0 | 35.625 -> 32.227 | 1282 -> 1674 |
| `automation.route` | 80.87 -> 83.19 | 66 -> 58 | 0 | 169 -> 206 | 0 | 69.310 -> 74.995 | 1904 -> 3466 |
| `complex_hierarchy.route` | 100.00 | 0 | 0 | 58 | 0 | 89.379 | 121 -> 109 |
| `ecc83_tube_amp.route` | 100.00 | 0 | 0 | 2 | 0 | 96.905 | 24 -> 27 |
| `multichannel_mixer.route` | 97.00 -> 99.50 | 6 -> 1 | 0 | 82 -> 90 | 0 | 81.121 -> 89.961 | 275 -> 207 |
| `pic_programmer.route` | 92.80 | 9 | 0 | 52 -> 51 | 0 | 79.263 -> 79.249 | 330 -> 340 |
| `royalblue54l_feather.route` | 58.48 -> 75.89 | 93 -> 54 | 0 | 39 -> 136 | 0 | 59.966 -> 73.213 | 811 -> 838 |
| `stickhub.route` | 80.09 -> 81.42 | 45 -> 42 | 0 | 51 -> 53 | 0 | 71.942 -> 74.108 | 88 -> 96 |
| `synth_g4_6layer.route` | 100.00 | 0 | 0 | 23 | 0 | 95.000 | 32 -> 41 |
| `synth_led_2layer.route` | 100.00 | 0 | 0 | 4 | 0 | 98.704 -> 99.444 | 18 -> 20 |
| `synth_led_6layer.route` | 100.00 | 0 | 0 | 6 | 0 | 100.000 | 21 -> 23 |
| `synth_unknown_parts.route` | 100.00 | 0 | 0 | 6 | 0 | 96.385 | 10 -> 12 |
| `video_4layer.route` | 3.01 -> 0.00 | 484 -> 499 | 0 | 885 -> 252 | 0 | 30.537 -> 23.510 | 3561 -> 3557 |
| `foc_g431.route` | 40.66 -> 49.38 | 143 -> 122 | 11 | 8 -> 32 | 0 | 31.757 -> 38.663 | 1575 -> 1694 |
| `pw_foc_drive.route` | 83.33 -> 91.67 | 16 -> 8 | 0 | 30 -> 38 | 0 | 74.199 -> 85.337 | 105 -> 88 |
| `pw_test1.route` | 100.00 | 0 | 0 | 0 | 0 | 100.000 | 19 -> 21 |
| `pw_test2.route` | 100.00 | 0 | 0 | 0 | 0 | 100.000 | 24 -> 25 |
| `public_motormonster.route` | 79.18 -> 83.67 | 51 -> 40 | 0 | 70 -> 68 | 0 | 70.182 -> 73.820 | 1078 -> 664 |
| `public_rp2040_minimal.route` | 87.16 -> 87.84 | 19 -> 18 | 2 | 75 -> 83 | 0 | 66.434 -> 70.202 | 400 -> 330 |

Routed %: higher on 9 rows, lower on 2, the same on 10. Mean S of the 21 route rows: 75.089 -> 77.852.

## 7. Run to run: not yet measured

No row of this run has been measured a second time yet. Three rows are to be run once more on the same state (`public_rp2040_minimal.place`: a block ran past its budget; `esc_rev1.route`: at 93 % of its limit, returned its checkpoint; `royalblue54l_feather.route`: ended at 47 % of its limit) - decided with the coordinator 2026-12-02 16:58 / 17:05: later, as the first thing of the improvement loop's first judged run, so that the verifications that waited for this run could start at once.

The runner removes its snapshot when a run ends, so the state of this run was kept before it ended: `tmp/checker-b/k501_kept/` (the engine, the judge and the knowledge base as the snapshot held them: engine 09a3535b1256 (296 files), judge 175a0066e5b1 (15 files), knowledge 78212c8e8e37 (96 files); the judge inputs and the human references as they were). Until the repeats are measured, how far a row moves between two runs of one state is not known for this benchmark, and D-219's 0.1 points for the total stay ASSUMED.
