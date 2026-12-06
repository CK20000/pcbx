# The fourth judged step of the loop (K-513): each row its own pair on ONE kept state

Made 2026-12-06T08:20:05 by `python tmp/checker-b/step3_table.py` from the run folders `results/runs/step4*`, the pairs file `tmp/checker-b/step4_pairs.json` (37e772cc39a6) and my jobs' END lines. Nothing here is judged again; the verdicts are the coordinator's.

**THE STEP IS CLOSED (D-421, the coordinator 2026-12-06 08:17): L-751 is KEPT (D-412); L-747 was NOT RUN in this step - its two rows move to the step of tier 2.**

The batch (frozen 2026-12-06 00:44, D-411): **L-747** (BUILDER-A, B-348, tier 2: `_spokes` asks `_spoke_by_pad`, with its clause 'ended nearer') and **L-751** (BUILDER-A, B-353: the sense pads of a shunt held back on a shunt net without an estimated current), on the plain code B-342 (the manual spokes in a fixed order) and B-318R. Kept before the step: L-722, L-725, L-734, L-742, L-726, L-736 (knowledge/improvements.yaml 0aae5f60922c) - they are kept IN THE TREE, no side carries them by PCBX_TRY.

How the step is run (the plan `tmp/checker-b/step4_plan.txt`, made by `tmp/checker-b/step4_forms.py` from `tmp/checker-b/step4_batch.json`; ruled by the coordinator: D-378, D-380, D-392, D-396 ... D-403, D-406, D-408, D-410, D-411): every row a candidate can move is its own pair on ONE kept state; THE ORDER FOLLOWS THE TIERS of the owner's order of 2026-12-05 23:23 - what is read exact runs one side at a time beside a builder's row of tier 1, L-747's rounds of three behind it. A side's name says its switches: off (nothing tried), off2 (again), h (L-751), s (L-747). A side shows that its switch ACTED by a sentence of its log (BUILDER-A's rule, tmp/builder/b353_b342_interfaces_words.md): L-751 '... held back for their pair (L-751)', L-747 a line 'starved thermal relief of ...' that holds 'L-747'; a side whose switch did not act is one more BEFORE sample (D-406 (1)). Each row's board 'beside' is the board the kept state published before: K-504's where no kept candidate moved the row, else the kept candidate's own ON side of step 3.

## The state and the instruments

- The state run `step4_state`: engine fb7353e1446c, judge c95beb4ff416, knowledge ba70e6a7fdae, judge_inputs 27a65717c54e; kept as `tmp/checker-b/step4_kept`; every side of every pair runs from that kept state (its fingerprints in every END line).
- The plan: `tmp/checker-b/step4_plan.txt` f6eb66b9a34e; the wrapper `pair_runs.py` 5f1a17214daf, the driver `bracket_with_watch.py` 635219d5b6eb, BUILDER-C's watcher `tmp/builder-c/b332/watch_reports.py` eb3a590ab715; the reading `step3_read.py` 2e896bbc3513 with `board_items.py` 333ed5dd0f46 ('the same board': the same bytes / the same items in another order / the same items but for their uuids).
- How a pair is read (D-378, D-380, D-396; the plan's section 3): NOTHING CHANGED - the ON side publishes the BEFORE board; EXACT - the row has repeated its board and no side carries a sign of a clock: the difference is the switch's. The repeat is either a second sample of this batch that publishes the BEFORE board, or (D-396, the coordinator 2026-12-05 15:43) the BEFORE side publishing K-504's board of the row, or (D-397, 16:21) K-504's board but for the uuids derived on load - every item that stands in one file only pairs off once its uuid is blanked, the side's own run.json holds `added_on_load` with `derived` above 0 and `left` 0, and the judge's numbers are K-504's; the column 'The repeat' says which an exact reading rests on. D-401 (17:12): KiCad's fill of one file is a coin on some boards - a side that differs from the board it is held against in a zone's fill alone ('A ZONE'S FILL ALONE DIFFERS') has repeated it when the judge's numbers of the two are the same and no side carries a sign (an ON side of that kind: NOTHING CHANGED); where the numbers are not the same the two faces of the fill have reached the judge and the row is read against two BEFORE sides like a clock row. D-402 (17:27): the uuids derived on load and a zone's fill at once is a repeat of K-504's board when both rules' conditions hold together. D-403 (17:34; it replaces the `added_on_load` condition): A SIDE HAS REPEATED THE BOARD IT IS HELD AGAINST when everything pairs off once the uuids are blanked (the zones' filled polygons left out where a fill differs too), the judge's numbers are the same and no side carries a sign - every new item's uuid hangs on the sha256 of KiCad's fill of the input, and that fill is a coin on some boards; the form is always named. D-406 (22:21): (1) THE SWITCH DID NOT ACT - a switch that was not asked moved nothing: where the ON side does not show that its switch acted (run.json `used` for a switch it names only where it can act) that side is one more sample of the BEFORE configuration and the row counts 0; (2) every side of the step that ran a row's BEFORE configuration on the kept state is a BEFORE sample of the row, whichever round it ran in - 'worse' is worse than every one of them; TWO BEFORE SIDES - otherwise: the ON side counts 0 inside the interval the two BEFORE sides span and its distance to the nearer end outside it, and is worse on a count only when worse than both; NOT DECIDED - one BEFORE sample and no repeat.

## The candidates, row by row

### L-747 (switch L-747)

| Row | Reading | Carried on every side | BEFORE: S / open / DRC / hard (each sample) | ON: S / open / DRC / hard | Counted difference of S | Worse on a count | The switch asked | The first BEFORE board beside the kept state's board so far | The repeat (exact rows) | Why |
|---|---|---|---|---|---|---|---|---|---|---|
| `foc_g431.place` | NOT RUN YET | nothing | not run; not run | not run | - | no | - | - | - | no row.json: step4s_foc_g431.place_off, step4s_foc_g431.place_off2, step4s_foc_g431.place_s |
| `foc_g431.route` | NOT RUN YET | nothing | not run; not run | not run | - | no | - | - | - | no row.json: step4s_foc_g431.route_off, step4s_foc_g431.route_off2, step4s_foc_g431.route_s |

**The sum of the counted differences: +0.000 over 0 of 2 rows (+0.0000 on the mean of the 39). Boards worse on a count: none. Rows not decided: `foc_g431.place` (NOT RUN YET); `foc_g431.route` (NOT RUN YET).**

The coordinator's verdict: NO VERDICT - NOT RUN IN THIS STEP (D-421, the coordinator 2026-12-06 08:17, before any number of L-747): its two rows (`foc_g431.route`, `foc_g431.place`) move to the step of tier 2, where L-759 and L-756 name the same rows and the BEFORE sides serve all three; its code stays in the tree behind its switch. The six sides below were planned (the job `step4s`) and never started: no run folder of theirs exists.

### L-751 (switch L-751)

| Row | Reading | Carried on every side | BEFORE: S / open / DRC / hard (each sample) | ON: S / open / DRC / hard | Counted difference of S | Worse on a count | The switch asked | The first BEFORE board beside the kept state's board so far | The repeat (exact rows) | Why |
|---|---|---|---|---|---|---|---|---|---|---|
| `pw_foc_drive.route` | EXACT | nothing | 85.241 / 8 / 0 / 0 | 85.896 / 4 / 0 / 0 | +0.655 | no | yes | the same bytes | K-504's board | the row has repeated (the BEFORE side publishes k504_baseline's board of the row - the same bytes (D-396)) and no side carries a sign |
| `pw_foc_drive.place` | EXACT | nothing | 77.869 / 14 / 0 / 0 | 86.947 / 3 / 0 / 0 | +9.078 | no | yes | the same bytes | K-504's board | the row has repeated (the BEFORE side publishes k504_baseline's board of the row - the same bytes (D-396)) and no side carries a sign |

**The sum of the counted differences: +9.733 over 2 of 2 rows (+0.2496 on the mean of the 39). Boards worse on a count: none. Rows not decided: none.**

The coordinator's verdict: KEPT (the coordinator, 2026-12-06 01:16, D-412): pw_foc_drive.place +9.078 (77.869 -> 86.947, 14 -> 3 open) and pw_foc_drive.route +0.655 (85.241 -> 85.896, 8 -> 4 open), both EXACT (each BEFORE side K-504's board to the byte), DRC 0 and hard 0 on all four sides: +9.733 = +0.250 on the mean of the 39 - the builder's own pairs to the third decimal. knowledge/improvements.yaml gets L-751 behind step 4's last job (the tree is frozen; no row of L-747 asks it).

## Every side

| Row | Side of | Run | Tried | S | Open | Routed % | DRC errors | Hard rules | Seconds of the limit | How it ended | Signs | Manual spokes | Board sha256 | Against the first BEFORE board |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `foc_g431.place` | BEFORE | `step4s_foc_g431.place_off` | - | not run | | | | | | | | | | |
| `foc_g431.place` | BEFORE | `step4s_foc_g431.place_off2` | - | not run | | | | | | | | | | |
| `foc_g431.place` | ON of L-747 | `step4s_foc_g431.place_s` | - | not run | | | | | | | | | | |
| `foc_g431.route` | BEFORE | `step4s_foc_g431.route_off` | - | not run | | | | | | | | | | |
| `foc_g431.route` | BEFORE | `step4s_foc_g431.route_off2` | - | not run | | | | | | | | | | |
| `foc_g431.route` | ON of L-747 | `step4s_foc_g431.route_s` | - | not run | | | | | | | | | | |
| `pw_foc_drive.route` | BEFORE | `step4h_pw_foc_drive.route_off` | nothing | 85.241 | 8 | 91.67 | 0 | 0 | 141 of 1800 | last board accepted | none | 0 | af0f295797d6 | - |
| `pw_foc_drive.route` | ON of L-751 | `step4h_pw_foc_drive.route_h` | L-751 | 85.896 | 4 | 95.83 | 0 | 0 | 150 of 1800 | last board accepted | none | 0 | f6372ed5a106 | another board - only in one file: {'footprint': 8, 'segment': 107, 'via': 23, 'zone': 5} / {'footprint': 8, 'segment': 111, 'via': 20, 'zone': 5} |
| `pw_foc_drive.place` | BEFORE | `step4h_pw_foc_drive.place_off` | nothing | 77.869 | 14 | 85.42 | 0 | 0 | 384 of 3600 | last board accepted | none | 0 | c0fba11a87b0 | - |
| `pw_foc_drive.place` | ON of L-751 | `step4h_pw_foc_drive.place_h` | L-751 | 86.947 | 3 | 96.88 | 0 | 0 | 338 of 3600 | last board accepted | none | 0 | 6ea517897cd3 | another board - only in one file: {'footprint': 6, 'segment': 175, 'via': 26, 'zone': 2} / {'footprint': 6, 'segment': 208, 'via': 34, 'zone': 2} |

## What the PC did beside the sides of a row read against two BEFORE sides (D-380, D-392)

Per side its mean CPU load over its own window, the lowest free RAM a load line saw, the other chats' jobs beside it and the episodes `memory.short_outside` in its window. Sides are MARKED when two of them stand 15 points of CPU or 0.5 jobs apart, or one had an episode and the other not. A mark a job of the swarm caused voids a bracket (D-380); a mark the owner's own use of his PC caused voids only what the extra load could have produced (D-392): (1) a gain counts unless the ON side had the lighter PC by the mark than the BEFORE side at the upper end of the span; (2) 'worse' counts unless the ON side ran under the heavier PC by the mark than a BEFORE side; (3) where that leaves the row undecided its bracket is run again at a quiet hour. Which clause applies is said here; the reading is the coordinator's.

No such row has been read yet.

## The jobs

| Job | Started | Ended | Exit | How | Seconds | Peak MB | END line |
|---|---|---|---|---|---|---|---|
| `K-513_step4_state_20261206-004643` | 2026-12-06T00:46:43 | 2026-12-06T00:51:57 | 0 | ended by itself | 314.3 | 791.8 | yes |
| `K-513_step4d2_20261206-020405` | 2026-12-06T02:04:05 | 2026-12-06T02:49:07 | 0 | ended by itself | 2701.8 | 1548.3 | yes |
| `K-513_step4h_20261206-005314` | 2026-12-06T00:53:14 | 2026-12-06T01:14:09 | 0 | ended by itself | 1254.6 | 924.2 | yes |

## The DRC reports the watcher kept (tmp/checker-b/step4_reports/<job>/<run id>/)

- `step4d2`: `step4d2_h743_fc.route_off` 7 reports, 1.57 MB - 1.57 MB
- `step4h`: `step4h_pw_foc_drive.place_h` 9 reports, 0.71 MB; `step4h_pw_foc_drive.place_off` 9 reports, 0.73 MB; `step4h_pw_foc_drive.route_h` 6 reports, 0.21 MB; `step4h_pw_foc_drive.route_off` 4 reports, 0.17 MB - 1.82 MB

## What was not run

- esc_rev1.place for L-747 is NOT READ (D-415, the coordinator 2026-12-06 03:41, before any number of L-747's rounds): the row is a coin of fifteen points on every state since 2026-12-02 - BUILDER-B counted its ten published samples (tmp/builder-b/b359/NUMBER.md cebfab995c74): five without the plane (In1.Cu carries 0.0 % ground, each with the same six isolated_copper) mean 38.3, five with it (88 to 92 %) mean 53.2; a round of three there reads the coin, not the candidate. The first side of the row on a state where the plane is tied (L-756) is read against that state's BEFORE sides, and a board worse than every one of them reopens the verdict. L-747's sentence stood on it 1, 1, 1 in step3m and 1, 0, 0 in step3v.
- L-747's two rounds of three (`foc_g431.route`, then `foc_g431.place`: off, off2 and s at once each; the job `step4s`) were NOT RUN (D-421, the coordinator 2026-12-06 08:17). The owner paused the swarm 06:03 - 07:17 for a disk move (the folder stands on `D:\vector\ES` now, its old name is a junction to it); since then the PC has less RAM free (memory that is not the swarm's; the coordinator's number for before the pause: 5.5 GB with no job of a chat): my 13 looks of `tools/free_memory.py` 07:36 - 08:17 show 2.45 - 3.85 GB, and with no job of the chats in the list 3.30 - 3.85 GB (4 looks; at the hold, 08:14:36 and 08:15:35: 3.85 and 3.82 GB). A round of three needs 3.7 - 4.3 GB on `foc_g431.route` (2574 MB of sides by K-504's peaks, 3183 MB by the highest peak of the row's 14 sides so far, plus the runner's floor of 1024 MB and about 100 MB for driver, wrapper and watchers) and 4.1 - 4.4 GB on `foc_g431.place` (2995 / 3309 MB of sides). The coordinator gave the one place of about 3.8 GB to tier 1 (the owner's order of 23:23). Prepared and not used, kept beside the step's files (which stand as frozen by D-411): the two rounds as two jobs (`tmp/checker-b/step4_batch_two_jobs_adc049618114.json`, its plan `step4_plan_two_jobs_af46ddb3d426.txt`, its pairs `step4_pairs_two_jobs_d753bf4acca2.json`) and each row as two pairs, two sides at once - off beside s, then off2 beside s2, the weaker ON sample counting (`tmp/checker-b/step4_batch_pairs_form.json`, `step4_plan_pairs_form.txt`, `step4_pairs_pairs_form.json`); both forms were planned by the wrapper's own `--plan` with no instrument changed.

## Remarks

- The state run step4_state (00:46:43 - 00:51:57): public_devobordo.route with nothing tried published K-504's board to the byte (65.106, 37 open; one manual spoke: B-342 moved nothing there); the judge is step 3's (c95beb4ff416), so no board held beside a side had to be judged again.
- step4h (00:53:14 - 01:14:09) ran ONE SIDE AT A TIME beside BUILDER-A's two rows of tier 1 (video_4layer.route and video_4layer.place, 1.1 - 1.4 GB and 1.1 - 2.7 GB): the free RAM stood between 1.9 and 3.4 GB, no side carries a sign.
- A BEFORE BOARD FOR LATER STEPS (step4d2, 02:04:05 - 02:49:07; the coordinator's words of 02:02 and 02:15): h743_fc.route with nothing tried on step 4's kept state (kept L-722, L-725, L-734, L-742, L-726, L-736 in the tree) publishes step 3's ON board of L-736 on the row TO THE BYTE - a5b1103b8b75, the board of step3y_h743_fc.route_vmr: 77.507, 113 open, DRC 0, hard 0; 2567 of 3600 s, no sign. So the three kept by PCBX_TRY in step 3 and the same three kept in the tree give one board there, and it is the BEFORE board of every candidate that names the row on the kept six. The side ran its first 15 minutes as a judged run and went on without that mark from 02:19 (the tool's gate had to let tier 1's rows start): an exact side repeats its bytes or it does not, whatever runs beside it - it repeated.
