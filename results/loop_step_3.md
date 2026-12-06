# The third judged step of the loop (K-512): each row its own pair on ONE kept state

Made 2026-12-06T00:21:34 by `python tmp/checker-b/step3_table.py` from the run folders `results/runs/step3*`, the pairs file `tmp/checker-b/step3_pairs.json` (9324befa90cc) and my jobs' END lines. Nothing here is judged again; the verdicts are the coordinator's.

The batch (frozen 2026-12-05 06:45, D-390): **L-742** (BUILDER-A, B-341: after a finding of KiCad that names no copper the nets are laid again only clear of the places it named), **L-740** (BUILDER-B, B-330: the exact check's solder mask openings as repaired; switch L-726) and **L-736** (BUILDER-A, B-327: the search asks the via count for the current behind the connection). Kept before the step: L-722, L-725, L-734.

How the step is run (the plan `tmp/checker-b/step3_plan.txt`, ruled by the coordinator: D-378, D-380, D-383, D-384, D-389, D-392, D-394, D-396, D-397, D-399): every row a candidate can move is its own pair on ONE kept state; a clock row is read against two BEFORE sides (side by side, or a bracket BEFORE - ON - BEFORE on a PC that runs nothing else of the swarm); the verdicts come in the order L-742, L-740, L-736, each when the candidate has all its rows; a side of a later candidate's pair carries, by PCBX_TRY, the switch of every candidate kept before it that can move the row. A side's name says its switches: off, r (L-742), m (L-726), v (L-736) and their sums; a 2 marks the second sample of a configuration.

## The state and the instruments

- The state run `step3_state`: engine 7d515053a05c, judge c95beb4ff416, knowledge 87cbefb8f644, judge_inputs 27a65717c54e; kept as `tmp/checker-b/step3_kept`; every side of every pair runs from that kept state (its fingerprints in every END line).
- The plan: `tmp/checker-b/step3_plan.txt` f7560e6e0c0b; the wrapper `pair_runs.py` 5f1a17214daf, the driver `bracket_with_watch.py` 635219d5b6eb, BUILDER-C's watcher `tmp/builder-c/b332/watch_reports.py` eb3a590ab715; the reading `step3_read.py` bb523cdf4c66 with `board_items.py` 333ed5dd0f46 ('the same board': the same bytes / the same items in another order / the same items but for their uuids).
- How a pair is read (D-378, D-380, D-396; the plan's section 3): NOTHING CHANGED - the ON side publishes the BEFORE board; EXACT - the row has repeated its board and no side carries a sign of a clock: the difference is the switch's. The repeat is either a second sample of this batch that publishes the BEFORE board, or (D-396, the coordinator 2026-12-05 15:43) the BEFORE side publishing K-504's board of the row, or (D-397, 16:21) K-504's board but for the uuids derived on load - every item that stands in one file only pairs off once its uuid is blanked, the side's own run.json holds `added_on_load` with `derived` above 0 and `left` 0, and the judge's numbers are K-504's; the column 'The repeat' says which an exact reading rests on. D-401 (17:12): KiCad's fill of one file is a coin on some boards - a side that differs from the board it is held against in a zone's fill alone ('A ZONE'S FILL ALONE DIFFERS') has repeated it when the judge's numbers of the two are the same and no side carries a sign (an ON side of that kind: NOTHING CHANGED); where the numbers are not the same the two faces of the fill have reached the judge and the row is read against two BEFORE sides like a clock row. D-402 (17:27): the uuids derived on load and a zone's fill at once is a repeat of K-504's board when both rules' conditions hold together. D-403 (17:34; it replaces the `added_on_load` condition): A SIDE HAS REPEATED THE BOARD IT IS HELD AGAINST when everything pairs off once the uuids are blanked (the zones' filled polygons left out where a fill differs too), the judge's numbers are the same and no side carries a sign - every new item's uuid hangs on the sha256 of KiCad's fill of the input, and that fill is a coin on some boards; the form is always named. D-406 (22:21): (1) THE SWITCH DID NOT ACT - a switch that was not asked moved nothing: where the ON side does not show that its switch acted (run.json `used` for a switch it names only where it can act) that side is one more sample of the BEFORE configuration and the row counts 0; (2) every side of the step that ran a row's BEFORE configuration on the kept state is a BEFORE sample of the row, whichever round it ran in - 'worse' is worse than every one of them; TWO BEFORE SIDES - otherwise: the ON side counts 0 inside the interval the two BEFORE sides span and its distance to the nearer end outside it, and is worse on a count only when worse than both; NOT DECIDED - one BEFORE sample and no repeat.

## The candidates, row by row

### L-742 (switch L-742)

| Row | Reading | Carried on every side | BEFORE: S / open / DRC / hard (each sample) | ON: S / open / DRC / hard | Counted difference of S | Worse on a count | The switch asked | The first BEFORE board beside K-504's | The repeat (exact rows) | Why |
|---|---|---|---|---|---|---|---|---|---|---|
| `automation.place` | TWO BEFORE SIDES | nothing | 58.325 / 107 / 2 / 0; 57.476 / 112 / 2 / 0 | 69.287 / 44 / 2 / 0 | +10.962 | no | yes | another board - only in one file: {'footprint': 36, 'segment': 433, 'via': 93, 'zone': 2} / {'footprint': 36, 'segment': 422, 'via': 93, 'zone': 2} | - | the row has not repeated (step3r_automation.place_off2: another board - only in one file: {'footprint': 12, 'segment': 281, 'via': 56, 'zone': 2} / {'footprint': 12, 'segment': 267, 'via': 55, 'zone': 2}; beside k504_baseline's board of the row: another board - only in one file: {'footprint': 36, 'segment': 433, 'via': 93, 'zone': 2} / {'footprint': 36, 'segment': 422, 'via': 93, 'zone': 2}); a sign: step3r_automation.place_off: returned its checkpoint, 'ran out of its time' x12, 'the time limit was near' x5, 'however near the time limit' x2, 'placed in a hurry' x5; step3r_automation.place_off2: returned its checkpoint, 'ran out of its time' x14, 'the time limit was near' x6, 'however near the time limit' x2, 'placed in a hurry' x6; step3r_automation.place_r: 'ran out of its time' x14, 'the time limit was near' x6, 'however near the time limit' x2, 'placed in a hurry' x6 |
| `pw_foc_drive.place` | NOTHING CHANGED | nothing | 77.869 / 14 / 0 / 0; 77.869 / 14 / 0 / 0 | 77.869 / 14 / 0 / 0 | +0.000 | no | yes | the same bytes | - | the ON side publishes the BEFORE board (the same bytes) |

**The sum of the counted differences: +10.962 over 2 of 2 rows (+0.2811 on the mean of the 39). Boards worse on a count: none. Rows not decided: none.**

The coordinator's verdict: KEPT (the coordinator, 2026-12-05 12:54, D-393): automation.place OFF 107 open / 58.325, r 44 open / 69.287 (its last board accepted), OFF2 112 open / 57.476 - counted +10.962 = +0.281 on the mean of the 39, no board worse; pw_foc_drive.place one board on three sides. From this verdict on every later side on the nine rows L-742 can move carries it by PCBX_TRY; knowledge/improvements.yaml gets it behind the step's last job.

### L-740 (switch L-726)

| Row | Reading | Carried on every side | BEFORE: S / open / DRC / hard (each sample) | ON: S / open / DRC / hard | Counted difference of S | Worse on a count | The switch asked | The first BEFORE board beside K-504's | The repeat (exact rows) | Why |
|---|---|---|---|---|---|---|---|---|---|---|
| `h743_fc.place` | NOTHING CHANGED | nothing | 66.72 / 138 / 0 / 0 | 66.72 / 138 / 0 / 0 | +0.000 | no | yes | the same bytes | - | the ON side publishes the BEFORE board (the same bytes) |
| `h743_fc.route` | NOTHING CHANGED | L-742 | 77.111 / 114 / 0 / 0 | 77.111 / 114 / 0 / 0 | +0.000 | no | yes | the same bytes | - | the ON side publishes the BEFORE board (the same bytes) |
| `public_motormonster.route` | NOTHING CHANGED | L-742 | 73.488 / 41 / 0 / 0 | 73.488 / 41 / 0 / 0 | +0.000 | no | yes | the same bytes | - | the ON side publishes the BEFORE board (the same bytes) |
| `stickhub.place` | EXACT | nothing | 72.858 / 50 / 0 / 0; 72.858 / 50 / 0 / 0 | 73.481 / 48 / 0 / 0 | +0.623 | no | yes | the same bytes | a second sample of this batch AND K-504's board | the row has repeated (a second sample of this batch - step3x2_stickhub.place_off: the same bytes; the BEFORE side publishes k504_baseline's board of the row - the same bytes (D-396)) and no side carries a sign |
| `public_rp2040_minimal.place` | NOTHING CHANGED | nothing | 71.671 / 34 / 0 / 0 | 71.671 / 34 / 0 / 0 | +0.000 | no | yes | the same bytes | - | the ON side publishes the BEFORE board (the same bytes) |
| `public_rp2040_minimal.route` | NOTHING CHANGED | nothing | 80.202 / 18 / 0 / 0 | 80.202 / 18 / 0 / 0 | +0.000 | no | yes | K-504's board but for the uuids derived on load, and the judge's numbers are K-504's; the side's run.json: added_on_load derived 68, left 0 (D-397) - another board - the items pair off without their uuids, under uuids the other file does not hold | - | the ON side publishes the BEFORE board (the same bytes) |
| `stickhub.route` | EXACT | nothing | 74.108 / 42 / 0 / 0; 74.108 / 42 / 0 / 0 | 74.367 / 41 / 0 / 0 | +0.259 | no | yes | the same bytes | a second sample of this batch AND K-504's board | the row has repeated (a second sample of this batch - step3x2_stickhub.route_off: the same bytes; the BEFORE side publishes k504_baseline's board of the row - the same bytes (D-396)) and no side carries a sign |
| `esc_rev1.route` | NOTHING CHANGED | nothing | 48.272 / 85 / 42 / 0; 48.272 / 85 / 42 / 0 | 48.272 / 85 / 42 / 0 | +0.000 | no | yes | the same items but for their uuids | - | the ON side publishes the BEFORE board (the same bytes) |
| `esc_rev1.place` | NOTHING CHANGED | L-742 | 56.379 / 99 / 1 / 0; 56.379 / 99 / 1 / 0 | 56.379 / 99 / 1 / 0 | +0.000 | no | yes | another board - only in one file: {'footprint': 68, 'segment': 330, 'via': 64, 'zone': 3} / {'footprint': 68, 'segment': 238, 'via': 65, 'zone': 3} | - | the ON side publishes the BEFORE board (the same bytes) |
| `public_motormonster.place` | NOTHING CHANGED | nothing | 74.391 / 45 / 0 / 0; 74.391 / 45 / 0 / 0 | 74.391 / 45 / 0 / 0 | +0.000 | no | yes | another board - only in one file: {'footprint': 21, 'segment': 421, 'via': 75, 'zone': 3} / {'footprint': 21, 'segment': 453, 'via': 85, 'zone': 3} | - | the ON side publishes the BEFORE board (the same bytes) |

**The sum of the counted differences: +0.882 over 10 of 10 rows (+0.0226 on the mean of the 39). Boards worse on a count: none. Rows not decided: none.**

The coordinator's verdict: KEPT (the coordinator, 2026-12-05 19:20, D-404): all ten rows - EXACT stickhub.place +0.623 (72.858 -> 73.481, 50 -> 48 open) and stickhub.route +0.259 (74.108 -> 74.367, 42 -> 41 open), both BEFORE sides K-504's board to the byte; NOTHING CHANGED on the other eight (the ON side publishes the BEFORE board, the same bytes); sum +0.882 = +0.0226 on the mean of the 39, no board worse, none undecided. From this verdict on its switch L-726 is carried by PCBX_TRY on every later side of its ten rows (step3v, step3y, step3c); knowledge/improvements.yaml is written behind the step's last job.

### L-736 (switch L-736)

| Row | Reading | Carried on every side | BEFORE: S / open / DRC / hard (each sample) | ON: S / open / DRC / hard | Counted difference of S | Worse on a count | The switch asked | The first BEFORE board beside K-504's | The repeat (exact rows) | Why |
|---|---|---|---|---|---|---|---|---|---|---|
| `automation.route` | EXACT | L-742 | 72.633 / 62 / 0 / 0 | 73.972 / 53 / 0 / 0 | +1.339 | no | yes | the same bytes | K-504's board | the row has repeated (the BEFORE side publishes k504_baseline's board of the row - the same bytes (D-396)) and no side carries a sign |
| `foc_g431.place` | TWO BEFORE SIDES | L-742 | 63.906 / 85 / 0 / 0; 63.906 / 85 / 0 / 0 | 64.134 / 84 / 0 / 0 | +0.228 | no | yes | another board - only in one file: {'footprint': 31, 'segment': 317, 'via': 69, 'zone': 1} / {'footprint': 31, 'segment': 387, 'via': 83, 'zone': 1} | - | the row has repeated (a second sample of this batch - step3f_foc_g431.place_r2: the same bytes); a sign: step3f_foc_g431.place_r: 'the time limit was near' x2, 'however near the time limit' x2, 'placed in a hurry' x2; step3f_foc_g431.place_r2: 'the time limit was near' x2, 'however near the time limit' x2, 'placed in a hurry' x2; step3f_foc_g431.place_vr: 'the time limit was near' x2, 'however near the time limit' x2, 'placed in a hurry' x2 |
| `foc_g431.route` | NOTHING CHANGED | L-742 | 37.186 / 127 / 11 / 0; 37.186 / 127 / 11 / 0 | 37.186 / 127 / 11 / 0 | +0.000 | no | yes | the same bytes | - | the ON side publishes the BEFORE board (the same bytes) |
| `automation.place` | NOT RUN YET | nothing | 69.287 / 44 / 2 / 0; not run | not run | - | no | - | - | - | no row.json: step3p_automation.place_r2, step3p_automation.place_vr |
| `public_motormonster.place` | TWO BEFORE SIDES | L-726 | 74.391 / 45 / 0 / 0; 74.391 / 45 / 0 / 0; 74.391 / 45 / 0 / 0 (another round: step3n) | 74.545 / 44 / 0 / 0 | +0.154 | no | yes | another board - only in one file: {'footprint': 21, 'segment': 421, 'via': 75, 'zone': 3} / {'footprint': 21, 'segment': 453, 'via': 85, 'zone': 3} | - | the row has repeated (a second sample of this batch - step3c_public_motormonster.place_m2: the same bytes; step3n_public_motormonster.place_m: the same bytes); a sign: step3c_public_motormonster.place_m: 'ran out of its time' x1; step3c_public_motormonster.place_m2: 'ran out of its time' x1; step3n_public_motormonster.place_m: 'ran out of its time' x1; step3c_public_motormonster.place_vm: 'ran out of its time' x1 |
| `esc_rev1.route` | NOTHING CHANGED | L-726 | 48.272 / 85 / 42 / 0; 48.272 / 85 / 42 / 0; 48.272 / 85 / 42 / 0 (another round: step3m) | 48.272 / 85 / 42 / 0 | +0.000 | no | yes | the same items but for their uuids | - | the ON side publishes the BEFORE board (the same bytes) |
| `esc_rev1.place` | THE SWITCH DID NOT ACT | L-726, L-742 | 37.357 / 140 / 7 / 1; 40.37 / 127 / 6 / 1; 56.379 / 99 / 1 / 0 (another round: step3m) | 49.746 / 114 / 1 / 0 | +0.000 | no | NO: L-736 | - | - | the ON side's run.json `used` does not hold L-736: a switch that was not asked moved nothing - the ON side is one more sample of the BEFORE configuration and the row counts 0 (D-406 (1)). The 4 samples of that configuration on the kept state: step3v_esc_rev1.place_mr 37.357 / 140 open; step3v_esc_rev1.place_mr2 40.37 / 127 open; step3m_esc_rev1.place_mr 56.379 / 99 open; step3v_esc_rev1.place_vmr 49.746 / 114 open - they span 19.022 of S |
| `h743_fc.place` | EXACT | L-726 | 66.72 / 138 / 0 / 0 | 67.531 / 131 / 0 / 0 | +0.811 | no | yes | the same bytes | a second sample of this batch AND K-504's board | the row has repeated (a second sample of this batch - step3x_h743_fc.place_off: the same bytes; the BEFORE side publishes k504_baseline's board of the row - the same bytes (D-396)) and no side carries a sign |
| `h743_fc.route` | EXACT | L-726, L-742 | 77.111 / 114 / 0 / 0 | 77.507 / 113 / 0 / 0 | +0.396 | no | yes | the same bytes | a second sample of this batch AND K-504's board | the row has repeated (a second sample of this batch - step3x_h743_fc.route_r: the same bytes; the BEFORE side publishes k504_baseline's board of the row - the same bytes (D-396)) and no side carries a sign |
| `public_motormonster.route` | NOTHING CHANGED | L-726, L-742 | 73.488 / 41 / 0 / 0 | 73.488 / 41 / 0 / 0 | +0.000 | no | yes | the same bytes | - | the ON side publishes the BEFORE board (the same bytes) |

**The sum of the counted differences: +2.928 over 9 of 10 rows (+0.0751 on the mean of the 39). Boards worse on a count: none. Rows not decided: `automation.place` (NOT RUN YET).**

The coordinator's verdict: KEPT (the coordinator, 2026-12-06 00:06, D-409): +2.928 on nine of its ten rows = +0.075 on the mean of the 39, no board worse - automation.route +1.339 EXACT (62 -> 53 open), h743_fc.place +0.811 EXACT (138 -> 131), h743_fc.route +0.396 EXACT (114 -> 113), foc_g431.place +0.228 by two BEFORE sides (85 -> 84), public_motormonster.place +0.154 by two BEFORE sides (45 -> 44); 0 on foc_g431.route, esc_rev1.route, public_motormonster.route (nothing changed) and esc_rev1.place (the switch did not act, D-406). automation.place, its tenth row, was NOT run (D-408, on the owner's order of 2026-12-05 23:23: a bracket of two to four hours for the tenth row of a small candidate is the effort his order moves) and is watched on its next sample. STEP 3 IS OVER - THREE KEPT (L-742, L-740 with its switch L-726, L-736); knowledge/improvements.yaml 0aae5f60922c lists kept [L-722, L-725, L-734, L-742, L-726, L-736].

## Every side

| Row | Side of | Run | Tried | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Signs | Manual spokes | Board sha256 | Against the first BEFORE board |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `automation.place` | BEFORE | `step3r_automation.place_off` | nothing | 58.325 | 107 | 68.99 | 2 | 0 | 6995 of 7200 | it returned its checkpoint | returned its checkpoint; 'ran out of its time' x12; 'the time limit was near' x5; 'however near the time limit' x2; 'placed in a hurry' x5 | 2 | 7b849cb6b23a | - |
| `automation.place` | BEFORE | `step3r_automation.place_off2` | nothing | 57.476 | 112 | 67.54 | 2 | 0 | 6714 of 7200 | it returned its checkpoint | returned its checkpoint; 'ran out of its time' x14; 'the time limit was near' x6; 'however near the time limit' x2; 'placed in a hurry' x6 | 2 | 456068aecd22 | another board - only in one file: {'footprint': 12, 'segment': 281, 'via': 56, 'zone': 2} / {'footprint': 12, 'segment': 267, 'via': 55, 'zone': 2} |
| `automation.place` | ON of L-742 | `step3r_automation.place_r` | L-742 | 69.287 | 44 | 87.25 | 2 | 0 | 6520 of 7200 | last board accepted | 'ran out of its time' x14; 'the time limit was near' x6; 'however near the time limit' x2; 'placed in a hurry' x6 | 0 | 3b9278bf4f04 | another board - only in one file: {'footprint': 66, 'segment': 535, 'via': 113, 'zone': 2} / {'footprint': 66, 'segment': 1126, 'via': 248, 'zone': 2} |
| `pw_foc_drive.place` | BEFORE | `step3w_pw_foc_drive.place_off` | nothing | 77.869 | 14 | 85.42 | 0 | 0 | 356 of 3600 | last board accepted | none | 0 | c0fba11a87b0 | - |
| `pw_foc_drive.place` | BEFORE | `step3w_pw_foc_drive.place_off2` | nothing | 77.869 | 14 | 85.42 | 0 | 0 | 357 of 3600 | last board accepted | none | 0 | c0fba11a87b0 | the same bytes |
| `pw_foc_drive.place` | ON of L-742 | `step3w_pw_foc_drive.place_r` | L-742 | 77.869 | 14 | 85.42 | 0 | 0 | 273 of 3600 | last board accepted | none | 0 | c0fba11a87b0 | the same bytes |
| `h743_fc.place` | BEFORE | `step3x_h743_fc.place_off` | nothing | 66.72 | 138 | 72.18 | 0 | 0 | 3022 of 7200 | last board accepted | none | 0 | 67d654e84916 | - |
| `h743_fc.place` | ON of L-740 | `step3x_h743_fc.place_m` | L-726 | 66.72 | 138 | 72.18 | 0 | 0 | 3006 of 7200 | last board accepted | none | 0 | 67d654e84916 | the same bytes |
| `h743_fc.route` | BEFORE | `step3x_h743_fc.route_r` | L-742 | 77.111 | 114 | 77.02 | 0 | 0 | 2728 of 3600 | last board accepted | none | 0 | cecf22a323f7 | - |
| `h743_fc.route` | ON of L-740 | `step3x_h743_fc.route_mr` | L-726, L-742 | 77.111 | 114 | 77.02 | 0 | 0 | 2757 of 3600 | last board accepted | none | 0 | cecf22a323f7 | the same bytes |
| `public_motormonster.route` | BEFORE | `step3x_public_motormonster.route_r` | L-742 | 73.488 | 41 | 83.27 | 0 | 0 | 786 of 1800 | last board accepted | none | 0 | bb8bd5345639 | - |
| `public_motormonster.route` | ON of L-740 | `step3x_public_motormonster.route_mr` | L-726, L-742 | 73.488 | 41 | 83.27 | 0 | 0 | 786 of 1800 | last board accepted | none | 0 | bb8bd5345639 | the same bytes |
| `stickhub.place` | BEFORE | `step3x_stickhub.place_off` | nothing | 72.858 | 50 | 77.88 | 0 | 0 | 682 of 3600 | last board accepted | none | 0 | 8f425fb46ed8 | - |
| `stickhub.place` | BEFORE | `step3x2_stickhub.place_off` | nothing | 72.858 | 50 | 77.88 | 0 | 0 | 610 of 3600 | last board accepted | none | 0 | 8f425fb46ed8 | the same bytes |
| `stickhub.place` | ON of L-740 | `step3x_stickhub.place_m` | L-726 | 73.481 | 48 | 78.76 | 0 | 0 | 659 of 3600 | last board accepted | none | 0 | f085c31ec925 | another board - only in one file: {'footprint': 30, 'segment': 397, 'via': 69, 'zone': 2} / {'footprint': 30, 'segment': 395, 'via': 66, 'zone': 2} |
| `public_rp2040_minimal.place` | BEFORE | `step3x_public_rp2040_minimal.place_off` | nothing | 71.671 | 34 | 77.03 | 0 | 0 | 646 of 1200 | last board accepted | none | 0 | 770f56f6d87d | - |
| `public_rp2040_minimal.place` | ON of L-740 | `step3x_public_rp2040_minimal.place_m` | L-726 | 71.671 | 34 | 77.03 | 0 | 0 | 646 of 1200 | last board accepted | none | 0 | 770f56f6d87d | the same bytes |
| `public_rp2040_minimal.route` | BEFORE | `step3x_public_rp2040_minimal.route_off` | nothing | 80.202 | 18 | 87.84 | 0 | 0 | 333 of 600 | last board accepted | none | 2 | 67a15590ce31 | - |
| `public_rp2040_minimal.route` | ON of L-740 | `step3x_public_rp2040_minimal.route_m` | L-726 | 80.202 | 18 | 87.84 | 0 | 0 | 333 of 600 | last board accepted | none | 2 | 67a15590ce31 | the same bytes |
| `stickhub.route` | BEFORE | `step3x_stickhub.route_off` | nothing | 74.108 | 42 | 81.42 | 0 | 0 | 100 of 1800 | last board accepted | none | 0 | 13e481f5d8f5 | - |
| `stickhub.route` | BEFORE | `step3x2_stickhub.route_off` | nothing | 74.108 | 42 | 81.42 | 0 | 0 | 95 of 1800 | last board accepted | none | 0 | 13e481f5d8f5 | the same bytes |
| `stickhub.route` | ON of L-740 | `step3x_stickhub.route_m` | L-726 | 74.367 | 41 | 81.86 | 0 | 0 | 99 of 1800 | last board accepted | none | 0 | ce17ba737472 | another board - only in one file: {'footprint': 2, 'segment': 9, 'via': 2, 'zone': 2} / {'footprint': 2, 'segment': 34, 'via': 8, 'zone': 2} |
| `esc_rev1.route` | BEFORE | `step3m_esc_rev1.route_off` | nothing | 48.272 | 85 | 65.16 | 42 | 0 | 1361 of 1800 | last board accepted | none | 10 | 09fd5dd04ac4 | - |
| `esc_rev1.route` | BEFORE | `step3m_esc_rev1.route_off2` | nothing | 48.272 | 85 | 65.16 | 42 | 0 | 1361 of 1800 | last board accepted | none | 10 | 09fd5dd04ac4 | the same bytes |
| `esc_rev1.route` | ON of L-740 | `step3m_esc_rev1.route_m` | L-726 | 48.272 | 85 | 65.16 | 42 | 0 | 1362 of 1800 | last board accepted | none | 10 | 09fd5dd04ac4 | the same bytes |
| `esc_rev1.place` | BEFORE | `step3m_esc_rev1.place_r` | L-742 | 56.379 | 99 | 59.43 | 1 | 0 | 3388 of 3600 | last board accepted | 'ran out of its time' x4; 'the time limit was near' x3; 'of the time limit were left' x1; 'however near the time limit' x2; 'placed in a hurry' x3 | 0 | 5f6ebe302a6b | - |
| `esc_rev1.place` | BEFORE | `step3m_esc_rev1.place_r2` | L-742 | 56.379 | 99 | 59.43 | 1 | 0 | 3388 of 3600 | last board accepted | 'ran out of its time' x4; 'the time limit was near' x3; 'of the time limit were left' x1; 'however near the time limit' x2; 'placed in a hurry' x3 | 0 | 5f6ebe302a6b | the same bytes |
| `esc_rev1.place` | ON of L-740 | `step3m_esc_rev1.place_mr` | L-726, L-742 | 56.379 | 99 | 59.43 | 1 | 0 | 3387 of 3600 | last board accepted | 'ran out of its time' x5; 'the time limit was near' x3; 'of the time limit were left' x1; 'however near the time limit' x2; 'placed in a hurry' x3 | 0 | 5f6ebe302a6b | the same bytes |
| `public_motormonster.place` | BEFORE | `step3n_public_motormonster.place_off` | nothing | 74.391 | 45 | 81.78 | 0 | 0 | 2153 of 3600 | last board accepted | 'ran out of its time' x1 | 0 | 1bb025126c49 | - |
| `public_motormonster.place` | BEFORE | `step3n_public_motormonster.place_off2` | nothing | 74.391 | 45 | 81.78 | 0 | 0 | 2142 of 3600 | last board accepted | 'ran out of its time' x1 | 0 | 1bb025126c49 | the same bytes |
| `public_motormonster.place` | ON of L-740 | `step3n_public_motormonster.place_m` | L-726 | 74.391 | 45 | 81.78 | 0 | 0 | 2159 of 3600 | last board accepted | 'ran out of its time' x1 | 0 | 1bb025126c49 | the same bytes |
| `automation.route` | BEFORE | `step3x_automation.route_r` | L-742 | 72.633 | 62 | 82.03 | 0 | 0 | 3227 of 3600 | last board accepted | none | 1 | a675ea2f0a39 | - |
| `automation.route` | ON of L-736 | `step3x_automation.route_vr` | L-736, L-742 | 73.972 | 53 | 84.64 | 0 | 0 | 2962 of 3600 | last board accepted | none | 1 | 261fafc42489 | another board - only in one file: {'footprint': 6, 'segment': 555, 'via': 149, 'zone': 2} / {'footprint': 6, 'segment': 634, 'via': 155, 'zone': 2} |
| `foc_g431.place` | BEFORE | `step3f_foc_g431.place_r` | L-742 | 63.906 | 85 | 64.73 | 0 | 0 | 3041 of 3600 | last board accepted | 'the time limit was near' x2; 'however near the time limit' x2; 'placed in a hurry' x2 | 0 | d4bab2186581 | - |
| `foc_g431.place` | BEFORE | `step3f_foc_g431.place_r2` | L-742 | 63.906 | 85 | 64.73 | 0 | 0 | 3043 of 3600 | last board accepted | 'the time limit was near' x2; 'however near the time limit' x2; 'placed in a hurry' x2 | 0 | d4bab2186581 | the same bytes |
| `foc_g431.place` | ON of L-736 | `step3f_foc_g431.place_vr` | L-736, L-742 | 64.134 | 84 | 65.15 | 0 | 0 | 3034 of 3600 | last board accepted | 'the time limit was near' x2; 'however near the time limit' x2; 'placed in a hurry' x2 | 0 | 19453afd1392 | another board - only in one file: {'segment': 8, 'zone': 1} / {'segment': 15, 'via': 2, 'zone': 1} |
| `foc_g431.route` | BEFORE | `step3f_foc_g431.route_r` | L-742 | 37.186 | 127 | 47.3 | 11 | 0 | 1630 of 1800 | it returned its checkpoint | returned its checkpoint | 0 | a6199b759de6 | - |
| `foc_g431.route` | BEFORE | `step3f_foc_g431.route_r2` | L-742 | 37.186 | 127 | 47.3 | 11 | 0 | 1630 of 1800 | it returned its checkpoint | returned its checkpoint | 0 | a6199b759de6 | the same bytes |
| `foc_g431.route` | ON of L-736 | `step3f_foc_g431.route_vr` | L-736, L-742 | 37.186 | 127 | 47.3 | 11 | 0 | 1588 of 1800 | it returned its checkpoint | returned its checkpoint | 0 | a6199b759de6 | the same bytes |
| `automation.place` | BEFORE | `step3p_automation.place_r2` | - | not run | | | | | | | | | | |
| `automation.place` | ON of L-736 | `step3p_automation.place_vr` | - | not run | | | | | | | | | | |
| `public_motormonster.place` | BEFORE | `step3c_public_motormonster.place_m` | L-726 | 74.391 | 45 | 81.78 | 0 | 0 | 2170 of 3600 | last board accepted | 'ran out of its time' x1 | 0 | 1bb025126c49 | - |
| `public_motormonster.place` | BEFORE | `step3c_public_motormonster.place_m2` | L-726 | 74.391 | 45 | 81.78 | 0 | 0 | 2201 of 3600 | last board accepted | 'ran out of its time' x1 | 0 | 1bb025126c49 | the same bytes |
| `public_motormonster.place` | ON of L-736 | `step3c_public_motormonster.place_vm` | L-736, L-726 | 74.545 | 44 | 82.19 | 0 | 0 | 2182 of 3600 | last board accepted | 'ran out of its time' x1 | 0 | d655821df0b8 | another board - only in one file: {'segment': 78, 'via': 5, 'zone': 3} / {'segment': 80, 'via': 7, 'zone': 3} |
| `esc_rev1.route` | BEFORE | `step3v_esc_rev1.route_m` | L-726 | 48.272 | 85 | 65.16 | 42 | 0 | 1671 of 1800 | last board accepted | the PC short of memory beside it x1 | 10 | 09fd5dd04ac4 | - |
| `esc_rev1.route` | BEFORE | `step3v_esc_rev1.route_m2` | L-726 | 48.272 | 85 | 65.16 | 42 | 0 | 1669 of 1800 | last board accepted | the PC short of memory beside it x1 | 10 | 09fd5dd04ac4 | the same bytes |
| `esc_rev1.route` | ON of L-736 | `step3v_esc_rev1.route_vm` | L-736, L-726 | 48.272 | 85 | 65.16 | 42 | 0 | 1673 of 1800 | last board accepted | the PC short of memory beside it x1 | 10 | 09fd5dd04ac4 | the same bytes |
| `esc_rev1.place` | BEFORE | `step3v_esc_rev1.place_mr` | L-726, L-742 | 37.357 | 140 | 42.62 | 7 | 1 | 3393 of 3600 | it returned its checkpoint | returned its checkpoint; 'ran out of its time' x9; 'the time limit was near' x4; 'however near the time limit' x2; 'placed in a hurry' x4 | 0 | 281909bfe22e | - |
| `esc_rev1.place` | BEFORE | `step3v_esc_rev1.place_mr2` | L-726, L-742 | 40.37 | 127 | 47.95 | 6 | 1 | 3300 of 3600 | last board accepted | 'ran out of its time' x8; 'the time limit was near' x4; 'however near the time limit' x2; 'placed in a hurry' x4 | 1 | f2ec080bae08 | another board - only in one file: {'footprint': 39, 'segment': 125, 'via': 28, 'zone': 3} / {'footprint': 39, 'segment': 189, 'via': 39, 'zone': 3} |
| `esc_rev1.place` | ON of L-736 | `step3v_esc_rev1.place_vmr` | L-736, L-726, L-742 | 49.746 | 114 | 53.28 | 1 | 0 | 3439 of 3600 | last board accepted | 'ran out of its time' x9; 'the time limit was near' x4; 'of the time limit were left' x1; 'however near the time limit' x2; 'placed in a hurry' x4 | 0 | 13a47f2cbef0 | another board - only in one file: {'footprint': 51, 'segment': 125, 'via': 28, 'zone': 3} / {'footprint': 51, 'segment': 216, 'via': 49, 'zone': 3} |
| `h743_fc.place` | ON of L-736 | `step3y_h743_fc.place_vm` | L-736, L-726 | 67.531 | 131 | 73.59 | 0 | 0 | 3787 of 7200 | last board accepted | none | 0 | 4a3dc0902559 | another board - only in one file: {'segment': 623, 'via': 223, 'zone': 8} / {'segment': 626, 'via': 232, 'zone': 8} |
| `h743_fc.route` | ON of L-736 | `step3y_h743_fc.route_vmr` | L-736, L-726, L-742 | 77.507 | 113 | 77.22 | 0 | 0 | 2403 of 3600 | last board accepted | none | 0 | a5b1103b8b75 | another board - only in one file: {'segment': 365, 'via': 47, 'zone': 7} / {'segment': 369, 'via': 48, 'zone': 7} |
| `public_motormonster.route` | ON of L-736 | `step3y_public_motormonster.route_vmr` | L-736, L-726, L-742 | 73.488 | 41 | 83.27 | 0 | 0 | 695 of 1800 | last board accepted | none | 0 | bb8bd5345639 | the same bytes |

## L-742 carried on the seven rows that are not its own (D-389)

The step has no OFF side of these rows once L-742 is kept. Two readings instead: L-742's own sentence in the logs of every side that carries it ('mend <net>: laid again only clear of the <k> place(s) KiCad named' - the mend laid a net under the guard), and the first such side of a row beside `k504_baseline`'s board of the row (another state). A finding is 'another board' on an exact row, or the sentence on any side; on a clock row the board is information.

| Row | Run | Tried | Exact row | L-742's sentence in its logs | Its board beside K-504's (first side of the row) | Finding |
|---|---|---|---|---|---|---|
| `multichannel_mixer.route` | `step3x_multichannel_mixer.route_r` | L-742 | yes | 0 | the same bytes | none |
| `automation.route` | `step3x_automation.route_r` | L-742 | yes | 0 | the same bytes | none |
| `automation.route` | `step3x_automation.route_vr` | L-736, L-742 | yes | 0 | - | none |
| `h743_fc.route` | `step3x_h743_fc.route_r` | L-742 | yes | 0 | the same bytes | none |
| `h743_fc.route` | `step3x_h743_fc.route_mr` | L-726, L-742 | yes | 0 | - | none |
| `public_motormonster.route` | `step3x_public_motormonster.route_r` | L-742 | yes | 0 | the same bytes | none |
| `public_motormonster.route` | `step3x_public_motormonster.route_mr` | L-726, L-742 | yes | 0 | - | none |
| `esc_rev1.place` | `step3m_esc_rev1.place_r` | L-742 | no (clock) | 0 | another board - only in one file: {'footprint': 68, 'segment': 330, 'via': 64, 'zone': 3} / {'footprint': 68, 'segment': 238, 'via': 65, 'zone': 3} | none |
| `esc_rev1.place` | `step3m_esc_rev1.place_r2` | L-742 | no (clock) | 0 | - | none |
| `esc_rev1.place` | `step3m_esc_rev1.place_mr` | L-726, L-742 | no (clock) | 0 | - | none |
| `foc_g431.place` | `step3f_foc_g431.place_r` | L-742 | no (clock) | 0 | another board - only in one file: {'footprint': 31, 'segment': 317, 'via': 69, 'zone': 1} / {'footprint': 31, 'segment': 387, 'via': 83, 'zone': 1} | none |
| `foc_g431.place` | `step3f_foc_g431.place_r2` | L-742 | no (clock) | 0 | - | none |
| `foc_g431.place` | `step3f_foc_g431.place_vr` | L-736, L-742 | no (clock) | 0 | - | none |
| `foc_g431.route` | `step3f_foc_g431.route_r` | L-742 | no (clock) | 0 | the same bytes | none |
| `foc_g431.route` | `step3f_foc_g431.route_r2` | L-742 | no (clock) | 0 | - | none |
| `foc_g431.route` | `step3f_foc_g431.route_vr` | L-736, L-742 | no (clock) | 0 | - | none |
| `esc_rev1.place` | `step3v_esc_rev1.place_mr` | L-726, L-742 | no (clock) | 0 | - | none |
| `esc_rev1.place` | `step3v_esc_rev1.place_mr2` | L-726, L-742 | no (clock) | 0 | - | none |
| `esc_rev1.place` | `step3v_esc_rev1.place_vmr` | L-736, L-726, L-742 | no (clock) | 0 | - | none |
| `h743_fc.route` | `step3y_h743_fc.route_vmr` | L-736, L-726, L-742 | yes | 0 | - | none |
| `public_motormonster.route` | `step3y_public_motormonster.route_vmr` | L-736, L-726, L-742 | yes | 0 | - | none |

**Findings: none.**

## What the PC did beside the sides of a row read against two BEFORE sides (D-380, D-392)

Per side its mean CPU load over its own window, the lowest free RAM a load line saw, the other chats' jobs beside it and the episodes `memory.short_outside` in its window. Sides are MARKED when two of them stand 15 points of CPU or 0.5 jobs apart, or one had an episode and the other not. A mark a job of the swarm caused voids a bracket (D-380); a mark the owner's own use of his PC caused voids only what the extra load could have produced (D-392): (1) a gain counts unless the ON side had the lighter PC by the mark than the BEFORE side at the upper end of the span; (2) 'worse' counts unless the ON side ran under the heavier PC by the mark than a BEFORE side; (3) where that leaves the row undecided its bracket is run again at a quiet hour. Which clause applies is said here; the reading is the coordinator's.

**`automation.place` (L-742; a bracket: one side after the other)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3r_automation.place_off` | 06:52:11 - 08:53:16 | 27.9 | 2382 | 0.0 / 0 | 0 | 100 % (355 lines) |
| BEFORE | `step3r_automation.place_off2` | 10:43:54 - 12:39:28 | 21.8 | 2357 | 0.0 / 0 | 0 | 100 % (350 lines) |
| ON | `step3r_automation.place_r` | 08:54:01 - 10:43:26 | 21.3 | 2361 | 0.0 / 0 | 0 | 100 % (326 lines) |

- the sides are alike in what the PC did: no mark

**`pw_foc_drive.place` (L-742; its sides not all at the same time - see their windows)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3w_pw_foc_drive.place_off` | 12:40:39 - 12:46:54 | 36.5 | 3091 | 0.0 / 0 | 0 | 100 % (18 lines) |
| BEFORE | `step3w_pw_foc_drive.place_off2` | 12:40:38 - 12:46:54 | 36.5 | 3091 | 0.0 / 0 | 0 | 100 % (18 lines) |
| ON | `step3w_pw_foc_drive.place_r` | 12:47:23 - 12:52:14 | 23.9 | 3770 | 0.0 / 0 | 0 | 100 % (16 lines) |

- the sides are alike in what the PC did: no mark

**`stickhub.place` (L-740; its sides not all at the same time - see their windows)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3x_stickhub.place_off` | 16:40:17 - 16:51:52 | 65.2 | 3436 | 2.44 / 3 | 0 | 100 % (32 lines) |
| BEFORE | `step3x2_stickhub.place_off` | 00:10:09 - 00:20:33 | 48.2 | 3265 | 0.94 / 2 | 0 | 100 % (31 lines) |
| ON | `step3x_stickhub.place_m` | 16:40:47 - 16:51:59 | 65.0 | 3436 | 2.42 / 3 | 0 | 100 % (31 lines) |

- A JOB OF THE SWARM stood beside one side more than beside another: THE BRACKET IS VOID (D-380, D-392 (4))

**`stickhub.route` (L-740; its sides not all at the same time - see their windows)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3x_stickhub.route_off` | 17:10:25 - 17:12:22 | 62.3 | 4391 | 2.57 / 3 | 0 | 100 % (7 lines) |
| BEFORE | `step3x2_stickhub.route_off` | 00:10:09 - 00:12:03 | 55.8 | 3630 | 0.43 / 1 | 0 | 99 % (7 lines) |
| ON | `step3x_stickhub.route_m` | 17:10:35 - 17:12:32 | 61.8 | 4391 | 2.5 / 3 | 0 | 99 % (6 lines) |

- A JOB OF THE SWARM stood beside one side more than beside another: THE BRACKET IS VOID (D-380, D-392 (4))

**`esc_rev1.route` (L-740; its sides at the same time)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3m_esc_rev1.route_off` | 17:14:13 - 17:38:44 | 59.8 | 3153 | 0.81 / 2 | 0 | 100 % (47 lines) |
| BEFORE | `step3m_esc_rev1.route_off2` | 17:14:13 - 17:38:43 | 59.8 | 3153 | 0.81 / 2 | 0 | 100 % (47 lines) |
| ON | `step3m_esc_rev1.route_m` | 17:14:13 - 17:38:44 | 59.8 | 3153 | 0.81 / 2 | 0 | 100 % (47 lines) |

- the sides are alike in what the PC did: no mark

**`esc_rev1.place` (L-740; its sides at the same time)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3m_esc_rev1.place_r` | 17:39:17 - 18:38:46 | 63.5 | 2484 | 1.12 / 2 | 0 | 100 % (145 lines) |
| BEFORE | `step3m_esc_rev1.place_r2` | 17:39:17 - 18:38:45 | 63.5 | 2484 | 1.12 / 2 | 0 | 100 % (145 lines) |
| ON | `step3m_esc_rev1.place_mr` | 17:39:17 - 18:38:44 | 63.5 | 2484 | 1.12 / 2 | 0 | 100 % (145 lines) |

- the sides are alike in what the PC did: no mark

**`public_motormonster.place` (L-740; its sides at the same time)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3n_public_motormonster.place_off` | 18:40:38 - 19:17:45 | 63.1 | 2601 | 1.33 / 2 | 0 | 100 % (89 lines) |
| BEFORE | `step3n_public_motormonster.place_off2` | 18:40:37 - 19:17:35 | 63.2 | 2601 | 1.33 / 2 | 0 | 100 % (89 lines) |
| ON | `step3n_public_motormonster.place_m` | 18:40:38 - 19:17:51 | 63.1 | 2601 | 1.33 / 2 | 0 | 100 % (89 lines) |

- the sides are alike in what the PC did: no mark

**`foc_g431.place` (L-736; its sides at the same time)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3f_foc_g431.place_r` | 19:19:30 - 20:13:33 | 68.6 | 2437 | 1.35 / 2 | 0 | 100 % (114 lines) |
| BEFORE | `step3f_foc_g431.place_r2` | 19:19:30 - 20:13:36 | 68.6 | 2437 | 1.35 / 2 | 0 | 100 % (114 lines) |
| ON | `step3f_foc_g431.place_vr` | 19:19:30 - 20:13:26 | 68.6 | 2437 | 1.35 / 2 | 0 | 100 % (113 lines) |

- the sides are alike in what the PC did: no mark

**`foc_g431.route` (L-736; its sides at the same time)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3f_foc_g431.route_r` | 20:14:21 - 20:45:14 | 64.1 | 2346 | 1.11 / 2 | 0 | 100 % (85 lines) |
| BEFORE | `step3f_foc_g431.route_r2` | 20:14:21 - 20:45:14 | 64.1 | 2346 | 1.11 / 2 | 0 | 100 % (85 lines) |
| ON | `step3f_foc_g431.route_vr` | 20:14:21 - 20:44:34 | 64.1 | 2346 | 1.11 / 2 | 0 | 100 % (83 lines) |

- the sides are alike in what the PC did: no mark

**`public_motormonster.place` (L-736; its sides not all at the same time - see their windows)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3c_public_motormonster.place_m` | 23:23:48 - 00:01:10 | 57.6 | 1827 | 0.23 / 1 | 0 | 100 % (102 lines) |
| BEFORE | `step3c_public_motormonster.place_m2` | 23:23:48 - 00:01:37 | 57.5 | 1827 | 0.22 / 1 | 0 | 100 % (103 lines) |
| ON | `step3c_public_motormonster.place_vm` | 23:23:48 - 00:01:22 | 57.6 | 1827 | 0.22 / 1 | 0 | 100 % (103 lines) |

- the sides are alike in what the PC did: no mark

**`esc_rev1.route` (L-736; its sides at the same time)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3v_esc_rev1.route_m` | 20:46:30 - 21:16:38 | 75.5 | 367 | 1.19 / 3 | 1 | 100 % (69 lines) |
| BEFORE | `step3v_esc_rev1.route_m2` | 20:46:28 - 21:16:35 | 75.5 | 367 | 1.19 / 3 | 1 | 100 % (69 lines) |
| ON | `step3v_esc_rev1.route_vm` | 20:46:28 - 21:16:38 | 75.5 | 367 | 1.19 / 3 | 1 | 100 % (69 lines) |

- the sides are alike in what the PC did: no mark

**`esc_rev1.place` (L-736; its sides at the same time)**

| Side | Run | Its window | CPU % mean | Lowest free RAM MB | The other chats' jobs (mean / most) | Short of memory beside it | Covered by load lines |
|---|---|---|---|---|---|---|---|
| BEFORE | `step3v_esc_rev1.place_mr` | 21:17:26 - 22:17:13 | 63.8 | 1771 | 0.76 / 2 | 0 | 100 % (167 lines) |
| BEFORE | `step3v_esc_rev1.place_mr2` | 21:17:25 - 22:15:33 | 64.1 | 1771 | 0.75 / 2 | 0 | 100 % (163 lines) |
| ON | `step3v_esc_rev1.place_vmr` | 21:17:25 - 22:17:29 | 63.7 | 1771 | 0.76 / 2 | 0 | 100 % (168 lines) |

- the sides are alike in what the PC did: no mark

## The jobs

| Job | Started | Ended | Exit | How | Seconds | Peak MB | END line |
|---|---|---|---|---|---|---|---|
| `K-512_step3c_20261205-232314` | 2026-12-05T23:23:14 | 2026-12-06T00:01:46 | 0 | ended by itself | 2311.4 | 3300.0 | yes |
| `K-512_step3f_20261205-191848` | 2026-12-05T19:18:48 | 2026-12-05T20:45:26 | 0 | ended by itself | 5197.9 | 2569.5 | yes |
| `K-512_step3m_20261205-171345` | 2026-12-05T17:13:45 | 2026-12-05T18:38:57 | 0 | ended by itself | 5112.5 | 3023.7 | yes |
| `K-512_step3n_20261205-183954` | 2026-12-05T18:39:54 | 2026-12-05T19:18:00 | 0 | ended by itself | 2286.6 | 3616.3 | yes |
| `K-512_step3r_20261205-065150` | 2026-12-05T06:51:50 | 2026-12-05T12:39:35 | 0 | ended by itself | 20864.5 | 2185.1 | yes |
| `K-512_step3v_20261205-204600` | 2026-12-05T20:46:00 | 2026-12-05T22:17:38 | 0 | ended by itself | 5497.9 | 2647.1 | yes |
| `K-512_step3w_20261205-124013` | 2026-12-05T12:40:13 | 2026-12-05T12:52:24 | 0 | ended by itself | 731.0 | 2031.3 | yes |
| `K-512_step3x2_20261206-000932` | 2026-12-06T00:09:32 | 2026-12-06T00:20:43 | 0 | ended by itself | 671.3 | 1020.2 | yes |
| `K-512_step3x_20261205-135052` | 2026-12-05T13:50:52 | 2026-12-05T17:12:41 | 0 | ended by itself | 12109.1 | 3074.3 | yes |
| `K-512_step3y_20261205-221822` | 2026-12-05T22:18:22 | 2026-12-05T23:22:54 | 0 | ended by itself | 3872.1 | 2213.3 | yes |

## The DRC reports the watcher kept (tmp/checker-b/step3_reports/<job>/<run id>/)

- `step3c`: `step3c_public_motormonster.place_m` 7 reports, 2.25 MB; `step3c_public_motormonster.place_m2` 7 reports, 2.25 MB; `step3c_public_motormonster.place_vm` 7 reports, 2.25 MB - 6.75 MB
- `step3f`: `step3f_foc_g431.place_r` 13 reports, 2.08 MB; `step3f_foc_g431.place_r2` 13 reports, 2.08 MB; `step3f_foc_g431.place_vr` 13 reports, 2.08 MB; `step3f_foc_g431.route_r` 13 reports, 1.77 MB; `step3f_foc_g431.route_r2` 13 reports, 1.77 MB; `step3f_foc_g431.route_vr` 9 reports, 1.25 MB - 11.03 MB
- `step3m`: `step3m_esc_rev1.place_mr` 10 reports, 1.25 MB; `step3m_esc_rev1.place_r` 10 reports, 1.25 MB; `step3m_esc_rev1.place_r2` 10 reports, 1.25 MB; `step3m_esc_rev1.route_m` 6 reports, 0.84 MB; `step3m_esc_rev1.route_off` 6 reports, 0.84 MB; `step3m_esc_rev1.route_off2` 6 reports, 0.84 MB - 6.27 MB
- `step3n`: `step3n_public_motormonster.place_m` 7 reports, 2.25 MB; `step3n_public_motormonster.place_off` 7 reports, 2.25 MB; `step3n_public_motormonster.place_off2` 7 reports, 2.25 MB - 6.75 MB
- `step3r`: `step3r_automation.place_off` 19 reports, 3.14 MB; `step3r_automation.place_off2` 19 reports, 3.13 MB; `step3r_automation.place_r` 8 reports, 1.45 MB - 7.72 MB
- `step3v`: `step3v_esc_rev1.place_mr` 18 reports, 2.26 MB; `step3v_esc_rev1.place_mr2` 10 reports, 1.36 MB; `step3v_esc_rev1.place_vmr` 11 reports, 1.45 MB; `step3v_esc_rev1.route_m` 6 reports, 0.84 MB; `step3v_esc_rev1.route_m2` 6 reports, 0.84 MB; `step3v_esc_rev1.route_vm` 6 reports, 0.84 MB - 7.59 MB
- `step3w`: `step3w_pw_foc_drive.place_off` 15 reports, 1.15 MB; `step3w_pw_foc_drive.place_off2` 15 reports, 1.15 MB; `step3w_pw_foc_drive.place_r` 9 reports, 0.73 MB - 3.03 MB
- `step3x`: `step3x_automation.route_r` 7 reports, 0.86 MB; `step3x_automation.route_vr` 7 reports, 0.84 MB; `step3x_h743_fc.place_m` 10 reports, 2.83 MB; `step3x_h743_fc.place_off` 10 reports, 2.83 MB; `step3x_h743_fc.route_mr` 7 reports, 1.57 MB; `step3x_h743_fc.route_r` 7 reports, 1.57 MB; `step3x_multichannel_mixer.route_r` 7 reports, 1.78 MB; `step3x_public_motormonster.route_mr` 7 reports, 1.24 MB; `step3x_public_motormonster.route_r` 7 reports, 1.24 MB; `step3x_public_rp2040_minimal.place_m` 7 reports, 0.4 MB; `step3x_public_rp2040_minimal.place_off` 7 reports, 0.4 MB; `step3x_public_rp2040_minimal.route_m` 4 reports, 0.17 MB; `step3x_public_rp2040_minimal.route_off` 4 reports, 0.17 MB; `step3x_stickhub.place_m` 6 reports, 0.69 MB; `step3x_stickhub.place_off` 7 reports, 0.8 MB; `step3x_stickhub.route_m` 3 reports, 0.36 MB; `step3x_stickhub.route_off` 4 reports, 0.45 MB - 18.2 MB
- `step3x2`: `step3x2_stickhub.place_off` 7 reports, 0.8 MB; `step3x2_stickhub.route_off` 4 reports, 0.45 MB - 1.25 MB
- `step3y`: `step3y_h743_fc.place_vm` 10 reports, 2.81 MB; `step3y_h743_fc.route_vmr` 7 reports, 1.57 MB; `step3y_public_motormonster.route_vmr` 7 reports, 1.24 MB - 5.62 MB

## What was not run

- step3p (automation.place for L-736: v+r and r2 beside step3r's r) WAS NOT RUN: D-408 of 2026-12-05 23:40 on the owner's order of 23:23 ('put the loop's effort where the mean loses most ... small candidates come after these'). L-736 was given its verdict on nine rows; the row is watched on its next sample.

## Remarks

- During step3r (the first bracket) the PC carried load that is not the swarm's from about 08:05 to 09:12 and again from about 11:00: no job of the swarm ran beside any side; the mean CPU load and the lowest free RAM of every side stand in the section on the load (D-392).
- step3x (13:50 - 17:12, 17 sides two at a time, exit 0, 12109 s): no side carries a sign. From 15:00 on jobs of the other chats ran beside it by the coordinator's count (D-394: at most two, then three; a fourth by a slip from 16:34:46 to 16:37:52 beside public_motormonster.route r and m+r, which both published K-504's bytes without a sign), and load that is not the swarm's stood beside it at times.
- The proof behind step3x (a second BEFORE side of an exact row) was NOT RUN - it was empty: by D-396 a BEFORE side that publishes K-504's board of its row has repeated, and every BEFORE side of step3x did so (public_rp2040_minimal.route's but for the uuids derived on load, D-397, where the ON side changed nothing anyway). L-742 carried on the four exact rows of its seven published K-504's bytes on all four: no finding, no OFF side of them was needed (D-389).
- D-399 / D-401 (facts of BUILDER-B's own OFF side of h743_fc.route and of his five fills of one file, outside this step's runs): KiCad's fill of a zone can differ by a point or two between two fills of ONE file - a coin. A side that differs from the board it is held against in a zone's fill alone is named 'A ZONE'S FILL ALONE DIFFERS'; by D-401 it has repeated that board when the judge's numbers of the two are the same and no side carries a sign. No side of this step has shown it so far.
- esc_rev1.place in step3m (the coordinator's reading of 18:42, D-389: no finding, no OFF round): the three sides r, r2 and m+r of ONE round publish one board to the byte (56.379, 99 open) though every one carries the clock's signs, while K-504's run of the row stood at 50.561 / 115 open - the boards part in the PLACEMENT, before any line of L-742 runs (run.json `placement.over_a_limit`, the judge on the blocks asked 4 times against 7), and L-742's branch is not entered today: the clock of another afternoon. WHAT IT TEACHES: the sides of a side-by-side round share their clock - 'the two BEFORE sides stand 0 apart' measures the ROUND, not the row; it is the reason a clock row's BEFORE and ON sides belong into one round. They share it often, not always: on this very row step 2's `off` and `off2`, started in the same second, stood 11.4 points apart (49.398 / 106 open and 37.963 / 139 open) - a round whose BEFORE sides stand apart is read by its interval.
- step3v, esc_rev1.route (20:46 - 21:16): each of the three sides m, m2 and v+m carries the sign `short_outside` x1 - the runner saw 213 MB of RAM free from 21:02:27 to 21:02:44 (my load lines: 367 MB at 21:02:35, 1.2 - 1.9 GB from 20:58:36 on, 2.1 GB again at 21:03:09; Windows let the page file grow). Beside the round stood two light jobs of the chats (205 and 255 MB); the owner was at his PC in those minutes (the coordinator's reading of 21:04 from the desktop's own record: his Task Manager, the Properties of the ES folder, his dashboard and other programs) - THE OWNER's OWN USE (D-392), a sign on all three sides alike. No row was ended for memory, and the three sides publish one board to the byte - the very sha256 of step3m's three sides of the afternoon (09fd5dd04ac4): the reading 'nothing changed' does not hang on the sign.
- esc_rev1.place for L-736 (step3v, D-406, the coordinator 22:21): COUNTED 0.000, the row is not asked again. THE FOUR SAMPLES of the configuration m+r (L-726 and L-742 carried) on the kept state, with their rounds: step3m (17:38 - 18:38) 56.379 / 99 open / DRC 1 / hard 0; step3v (21:16 - 22:17) m+r 37.357 / 140 open / DRC 7 / hard 1 (it returned its checkpoint), m+r2 40.370 / 127 open / DRC 6 / hard 1, and the side that tried L-736, 49.746 / 114 open / DRC 1 / hard 0 - 19.0 points on one state in one day. THE SWITCH WAS NOT ASKED ON THE ON SIDE: its run.json `used` does not hold L-736 (the boards part in the placement: 39 footprints stand otherwise between the two BEFORE sides, 51 between m+r and the ON side; `placement.over_a_limit` [C4, C13, C21] on m+r, [C4, C13, C18, C21] on the other two, [L1, C4, C13] in step3m). The two BEFORE sides of this round carry ONE HARD RULE broken, HR-PWR-01 (7 and 4 conductors too small for their current) - the kept state's own matter on a hurried placement, for its builders; the ON side and step3m's sample break none.
- THE TWO GAINS OF L-740 REST ON BOTH REPEATS (step3x2, 2026-12-06 00:09 - 00:20, on step 3's own kept state; the coordinator's yes of 2026-12-05 21:03): a second BEFORE sample of stickhub.route (off: 74.108 / 42 open, 95 s) and of stickhub.place (off: 72.858 / 50 open, 610 s) each published the first sample's board to the byte (13e481f5d8f5 and 8f425fb46ed8), no sign on either - so beside D-396's repeat (the BEFORE side is K-504's board, the same bytes) each row has repeated within this batch too. The readings stand as they stood: stickhub.place EXACT +0.623, stickhub.route EXACT +0.259. The job ran after the verdicts (L-740 kept 19:20) and carries none; nothing of the swarm ran beside it.
