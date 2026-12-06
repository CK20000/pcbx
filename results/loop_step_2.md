# The second judged step (K-503, 2026-12-03): three candidates on the kept state, side by side

Candidates: **A = L-701 + L-732** (the critical stage's copper stands; copper that hangs on nothing is swept), **B = L-734 + L-733** (a spoke at the neck for a starved pad without a current of its own; a run that falls back to its checkpoint publishes it with its spokes), **C = L-703 + L-735** (the controller's fan-out before its capacitors; a pad the blocks' own copper starves newly gets that copper taken off again). The verdicts are the coordinator's; this file holds what was measured.

The state: the moved tree of 2026-12-03 09:29 with `kept: [L-722, L-725]`, `reverted: [L-726]` - engine 207cea6a7fcb, judge 3419885f7c60, knowledge f70d24215e16, judge inputs 27a65717c54e (the runner's fingerprints of the state run `step2_state`, whose snapshot is kept as `tmp/checker-b/step2_kept`). Every side below is its own runner process started from that kept state; all sides of a row start in the same second; `off` is the kept state with nothing tried.

How it ran: 'ON RUN GO' 10:26:29, `run-start` 10:26:54. S0, the state run `step2_state` (job `K-503_step2_state_20261203-102655`, 10:26:55 - 10:30:50, exit 0): `public_devobordo.route` with nothing tried through the plain runner on the moved tree - 65.106 / 37 open / DRC 1, its board byte for byte the ON board of that row in the first batch (sha256 bf988573328f); its snapshot (744 files) was kept as `tmp/checker-b/step2_kept` while it ran, and the check said 'the kept state IS the state of the run'. Then ONE job, `K-503_step2_20261203-103137` (`tmp/checker-b/pair_runs.py pair --id step2 ... --at-once 3 --budget-mb 4800`, started 10:31:37): eleven rows in the order below, a row's sides in the same second, the next row when memory let it in. Before the run-start `kept:` of knowledge/improvements.yaml read `[L-722, L-725]`, `reverted: [L-726]` (the file's sha256 cfba31937fa7).
How it is read (the coordinator's rules, written before the numbers): a row inside its limit is the same bytes under any load on one state and is read exactly; a row that ends by its clock has several ends on one state, so a candidate's side counts against BOTH samples of the off state of its round (D-288) - on a route row the side b is the second sample of the routing (B's switches act on the accepted board, after the search), on a place row the side off2. B's two switches are read each on what it shows by itself; a switch that acted on no side has shown no gain (D-295).
The load: lot 1 ran at 58 % CPU of the PC; lots 2 and 3 at 82 to 94 % (five and six row processes of this step at once, 0.5 to 0.9 jobs of other chats beside) - heavier than any judged run of the night; lot 4 at 70 %; the last lot is in the table. A row inside its limit is exact all the same; `foc_g431.route`'s three sides had no time left for the stage 'other nets' under that load (0.03 s on each side).

## `esc_rev1.route` (10:32:03 - 10:58:11)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 43.979 | 105 | 56.97 | 52 | 0 | 1 | 1448 of 1800 | last board accepted | - | kept, 9 pad(s) | 1290 | ddedc5f2fcf9 | CPU 58.5 %, jobs of other chats beside 0.21 on average, 2 at most |
| a (L-701 + L-732) | 45.423 | 93 | 61.89 | 51 | 0 | 1 | 1338 of 1800 | last board accepted | - | kept, 8 pad(s) | 1103 | 6f364961de8a | CPU 58.6 %, jobs of other chats beside 0.17 on average, 2 at most |
| b (L-734 + L-733) | 43.991 | 105 | 56.97 | 50 | 0 | 1 | 1457 of 1800 | last board accepted | - | kept, 11 pad(s) | 1270 | 34b2722d0e6a | CPU 58.5 %, jobs of other chats beside 0.21 on average, 2 at most |

Side against side (routed %, DRC errors, hard rules): off is worse than a in routed %, DRC errors; off is worse than b in DRC errors; a is worse than b in DRC errors; b is worse than a in routed %.

The copper (tracks and vias of the published boards): off / a: 74 items in both, 89 only on off, 118 only on a; off / b: 163 items in both, 0 only on off, 2 only on b (GND 2 track(s)); a / b: 74 items in both, 118 only on a, 91 only on b.

The off side's copper is the ON board of the first batch, item for item (163). Side b holds every one of them and 2 GND spoke tracks more (starved thermals 3 -> 1): the off state routed the same way twice in this round. Side a is another routing: 12 connections more than both samples, DRC 51 against 52 and 50 (isolated copper 48 -> 47), the critical part of its score lower (E3 16/47 -> 11/47, E16 31/94 -> 21/94). No side returned its checkpoint. The engine's record on side a (`swept` in out/run.json; the off sides have none): round 1, 6 items (GND 3, DSHOT 1, VL 1, WL 1). The published boards hold no GND via on any side (25 vias on each).

## `foc_g431.route` (10:58:48 - 11:26:48)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 40.413 | 122 | 49.38 | 4 | 0 | 1 | 1448 of 1800 | last board accepted | - | kept, 7 pad(s) | 1061 | d4968de4e308 | CPU 84.7 %, jobs of other chats beside 0.86 on average, 2 at most |
| a (L-701 + L-732) | 38.924 | 127 | 47.3 | 4 | 0 | 1 | 1422 of 1800 | last board accepted | - | kept, 7 pad(s) | 877 | 4c654e41a6e3 | CPU 84.7 %, jobs of other chats beside 0.86 on average, 2 at most |
| b (L-734 + L-733) | 52.413 | 122 | 49.38 | 0 | 0 | 1 | 1448 of 1800 | last board accepted | - | kept, 11 pad(s) | 1011 | 10c16f719de2 | CPU 84.7 %, jobs of other chats beside 0.86 on average, 2 at most |

Side against side (routed %, DRC errors, hard rules): off is worse than b in DRC errors; a is worse than off in routed %; a is worse than b in routed %, DRC errors.

The copper (tracks and vias of the published boards): off / a: 30 items in both, 104 only on off, 80 only on a; off / b: 134 items in both, 0 only on off, 4 only on b (GND 4 track(s)); a / b: 30 items in both, 80 only on a, 108 only on b.

No side had time for the stage 'other nets' (0.03 s; the critical nets 455 s, their settle 713 to 762 s, the gate 597 to 712 s): the off side's copper is the checkpoint routing of the night (the 127 items of `batch1_on_three`) plus 7 spokes - though each side says 'last board accepted'. Side b = the off side's copper + 4 GND spoke tracks: starved thermals 4 -> 0. Side a is another routing (30 items in both) and five connections below both samples of the off state (127 against 122 and 122). The run's own GND vias on the published boards (neither frozen input holds a via): off 7 (32 vias in all), a 0 (21), b 7 (32); side a's record: `swept` round 0: 3 items of GND, round 1: 7 of 3V3, and its `mended` is empty where the off side mended GND three times (2 + 3 + 2 = 7 items). No side returned its checkpoint.

## `public_rp2040_minimal.place` (10:58:48 - 11:11:39)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 71.671 | 34 | 77.03 | 0 | 0 | 1 | 750 of 1200 | last board accepted | block at 90 % of its budget or more: U3_mcu 160 of 150 s | - | 703 | 47f97fbf6613 | CPU 82.4 %, jobs of other chats beside 0.54 on average, 2 at most |
| c (L-703 + L-735) | 75.015 | 21 | 85.81 | 0 | 0 | 1 | 730 of 1200 | last board accepted | block at 90 % of its budget or more: U3_mcu 156 of 150 s | - | 816 | ec309764e90b | CPU 82.4 %, jobs of other chats beside 0.54 on average, 2 at most |

Side against side (routed %, DRC errors, hard rules): off is worse than c in routed %.

The copper (tracks and vias of the published boards): off / c: 42 items in both, 343 only on off, 511 only on c.

The off side is K-501's number (71.671); its copper differs from K-501's board by one GND track on each side. Side c is another placement and routing (42 items in both).

## `public_devobordo.place` (11:12:17 - 11:20:48)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 72.836 | 35 | 74.26 | 0 | 0 | 1 | 482 of 1200 | last board accepted | - | - | 710 | aa97ddebde2b | CPU 85.2 %, jobs of other chats beside 1.04 on average, 2 at most |
| c (L-703 + L-735) | 67.232 | 27 | 80.15 | 1 | 0 | 1 | 470 of 1200 | last board accepted | - | not kept, 0 pad(s) (no pad got a spoke - a pad whose spokes end on an island of its pour, or that has its manu) | 781 | 21a43af00ec6 | CPU 85.2 %, jobs of other chats beside 1.04 on average, 2 at most |

Side against side (routed %, DRC errors, hard rules): off is worse than c in routed %; c is worse than off in DRC errors.

The copper (tracks and vias of the published boards): off / c: 85 items in both, 302 only on off, 384 only on c.

The off side is K-501's copper item for item (387). Side c routes eight connections more and has ONE DRC error more, a starved thermal (0 -> 1; E4 8/8 -> 7/8); it laid no spokes. The row is inside its limit on both sides (482 and 470 of 1200 s): read exactly, that is a loss by rule 9's letter. BUILDER-C's own pair had 74.949 and no starved thermal with the same two switches on its copy.

## `stickhub.route` (11:21:27 - 11:24:00)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 74.108 | 42 | 81.42 | 0 | 0 | 1 | 111 of 1800 | last board accepted | - | - | 512 | c9c6513dbd57 | CPU 87.4 %, jobs of other chats beside 1.00 on average, 2 at most |
| a (L-701 + L-732) | 74.108 | 42 | 81.42 | 0 | 0 | 1 | 131 of 1800 | last board accepted | - | - | 527 | 0b67749674a0 | CPU 87.3 %, jobs of other chats beside 1.12 on average, 2 at most |

Side against side (routed %, DRC errors, hard rules): no side is worse than another.

The copper (tracks and vias of the published boards): off / a: 639 items in both, 0 only on off, 4 only on a (GND 3 track(s) + 1 via(s)).

The off side is byte for byte the OFF board of the first batch (c9c6513dbd57). Side a holds the same 639 copper items and 4 more (3 GND tracks, 1 via), no connection more.

## `public_rp2040_minimal.route` (11:24:41 - 11:32:59)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 79.184 | 21 | 85.81 | 0 | 0 | 1 | 462 of 600 | last board accepted | - | kept, 2 pad(s) | 669 | 2a20acf1ee5d | CPU 94.1 %, jobs of other chats beside 1.17 on average, 3 at most |
| a (L-701 + L-732) | 79.184 | 21 | 85.81 | 0 | 0 | 1 | 468 of 600 | last board accepted | - | kept, 2 pad(s) | 586 | 36986f22830e | CPU 94.1 %, jobs of other chats beside 1.17 on average, 3 at most |
| b (L-734 + L-733) | 79.184 | 21 | 85.81 | 0 | 0 | 1 | 472 of 600 | last board accepted | - | kept, 2 pad(s) | 667 | 6bd274ede0a1 | CPU 94.1 %, jobs of other chats beside 1.17 on average, 3 at most |

Side against side (routed %, DRC errors, hard rules): no side is worse than another.

The copper (tracks and vias of the published boards): off / a: the same copper (510 items); off / b: the same copper (510 items); a / b: the same copper (510 items).

The same copper on all three sides (510 items - the ON board's of the first batch): neither A nor B acts on this row. 462 to 472 of 600 s under the lot's load.

## `public_devobordo.route` (11:27:30 - 11:32:54)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 65.106 | 37 | 72.79 | 1 | 0 | 1 | 274 of 600 | last board accepted | - | kept, 1 pad(s) | 712 | bf988573328f | CPU 95.3 %, jobs of other chats beside 1.36 on average, 3 at most |
| a (L-701 + L-732) | 65.106 | 37 | 72.79 | 1 | 0 | 1 | 289 of 600 | last board accepted | - | kept, 1 pad(s) | 736 | 00585161ed64 | CPU 95.3 %, jobs of other chats beside 1.36 on average, 3 at most |
| b (L-734 + L-733) | 65.106 | 37 | 72.79 | 1 | 0 | 1 | 276 of 600 | last board accepted | - | kept, 1 pad(s) | 754 | bf988573328f | CPU 95.3 %, jobs of other chats beside 1.36 on average, 3 at most |

Side against side (routed %, DRC errors, hard rules): no side is worse than another.

The copper (tracks and vias of the published boards): off / a: 392 items in both, 22 only on off (+1V1 1 track(s), GPIO1 2 track(s), GPIO16 2 track(s), GPIO2 2 track(s), GPIO23 2 track(s), GPIO24 3 track(s), GPIO27{slash}ADC1 2 track(s), ), 0 only on a; off / b: the same copper (414 items); a / b: 392 items in both, 0 only on a, 22 only on b (+1V1 1 track(s), GPIO1 2 track(s), GPIO16 2 track(s), GPIO2 2 track(s), GPIO23 2 track(s), GPIO24 3 track(s), GPIO27{slash}ADC1 2 track(s), ).

off and b are byte for byte the state run's board (bf988573328f). Side a holds 22 copper items fewer (392 of the 414, none of its own) with the same connections open: its record says `swept` round 2: 22 items of 11 nets.

## `esc_rev1.place` (11:33:39 - 12:33:25)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 49.398 | 106 | 56.56 | 7 | 1 | 1 | 3421 of 3600 | last board accepted | 3421 of 3600 s; block out of its time: Q7_bridge, Q1_bridge, Q3_bridge, Q9_bridge, Q11_bridge, U9_ldo, U8_gate_driver, U4_current_sense_amp, U1_current_sense_am | not kept, 0 pad(s) (188 s of the time limit were left and the spokes with one more judgement take about 299 s) | 1204 | 55d0184a5579 | CPU 69.7 %, jobs of other chats beside 0.51 on average, 2 at most |
| off2 (nothing tried, a second time) | 37.963 | 139 | 43.03 | 7 | 1 | 1 | 3431 of 3600 | it returned its checkpoint | 3431 of 3600 s; block out of its time: Q7_bridge, Q1_bridge, Q9_bridge, Q11_bridge, U8_gate_driver, U4_current_sense_amp, U1_current_sense_amp, U6_opamp; block  | - | 1361 | a22b4f7a1a96 | CPU 69.7 %, jobs of other chats beside 0.51 on average, 2 at most |
| c (L-703 + L-735) | NO BOARD | None | None | None | None | 3 | 3305 of 3600 | the gate refused the result (HR-OUT-03: 1 violation type(s) with more DRC errors than in the input: starved_thermal 1 -> 2) | 3305 of 3600 s; block out of its time: Q7_bridge, Q1_bridge, Q3_bridge, Q9_bridge, Q11_bridge, U8_gate_driver, U4_current_sense_amp, U1_current_sense_amp, U6_op | - | 1344 | - | CPU 71.1 %, jobs of other chats beside 0.53 on average, 2 at most |

Side against side (routed %, DRC errors, hard rules): off2 is worse than off in routed %; c is worse than off in no board; c is worse than off2 in no board.

The copper (tracks and vias of the published boards): off / off2: 31 items in both, 279 only on off, 136 only on off2.

The two samples of the off state are two placements (31 copper items in both boards; 310 and 167 items) and 33 connections apart: off had its last board accepted, off2 returned its checkpoint; DRC errors and hard rules are equal (6 isolated copper + 1 starved thermal; HR-PWR-01). Side c has NO board: the gate refused the result for HR-OUT-03 ('1 violation type(s) with more DRC errors than in the input: starved_thermal 1 -> 2'), 180 of 244 connections open, exit 3 - worse than both samples.

## `stickhub.place` (11:33:39 - 11:52:05)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 72.403 | 52 | 76.99 | 0 | 0 | 1 | 826 of 3600 | last board accepted | - | - | 618 | a95b6a011a9e | CPU 86.8 %, jobs of other chats beside 1.13 on average, 2 at most |
| c (L-703 + L-735) | 71.645 | 49 | 78.32 | 0 | 0 | 1 | 1089 of 3600 | last board accepted | - | - | 592 | 64bc37d3dab2 | CPU 85.8 %, jobs of other chats beside 1.12 on average, 2 at most |

Side against side (routed %, DRC errors, hard rules): off is worse than c in routed %.

The copper (tracks and vias of the published boards): off / c: 84 items in both, 368 only on off, 438 only on c.

Inside its limit on both sides. Side c is another placement (84 copper items in both): three connections more, DRC and hard rules equal; S 0.758 lower by its parts (critical 0.222 -> 0.185, engineering 0.642 -> 0.586; E11 11/12 -> 4/6). The off side has the night's number (72.403) though 7 + 9 copper items of one net differ from the OFF board of the first batch (the moved placer files).

## `foc_g431.place` (12:34:05 - 13:29:19)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 61.798 | 96 | 60.17 | 0 | 1 | 1 | 3117 of 3600 | last board accepted | block at 90 % of its budget or more: U3_buck 57 of 46 s, U5_buck 64 of 39 s, U9_ldo 63 of 39 s, U8_gate_driver 157 of 141 s, U1_current_sense_amp 78 of 84 s; th | - | 980 | b62fde3e8de6 | CPU 65.6 %, jobs of other chats beside 0.03 on average, 1 at most |
| off2 (nothing tried, a second time) | 65.548 | 80 | 66.8 | 0 | 1 | 1 | 2925 of 3600 | last board accepted | block at 90 % of its budget or more: U3_buck 59 of 46 s, U5_buck 63 of 39 s, U9_ldo 63 of 39 s, U8_gate_driver 160 of 141 s; the blocks' stage 1680 of 1795 s | - | 937 | 24cac28bc5a5 | CPU 66.5 %, jobs of other chats beside 0.03 on average, 1 at most |
| c (L-703 + L-735) | 62.895 | 94 | 61.0 | 0 | 1 | 1 | 3185 of 3600 | last board accepted | block out of its time: U1_current_sense_amp, U6_opamp; block at 90 % of its budget or more: U3_buck 58 of 45 s, U5_buck 64 of 42 s, U9_ldo 61 of 38 s, U8_gate_d | - | 1103 | 1ac965a937b9 | CPU 65.1 %, jobs of other chats beside 0.03 on average, 1 at most |

Side against side (routed %, DRC errors, hard rules): off is worse than off2 in routed %; off is worse than c in routed %; c is worse than off2 in routed %.

The copper (tracks and vias of the published boards): off / off2: 166 items in both, 235 only on off, 242 only on off2; off / c: 57 items in both, 344 only on off, 280 only on c; off2 / c: 64 items in both, 344 only on off2, 273 only on c.

The two samples of the off state are 16 connections apart in one round (96 and 80 open; 166 copper items in both boards): off2 is byte for byte the OFF board of the first batch (sha256 24cac28bc5a5, 408 items), off is another end of the same state. Side c (another placement, 57 items in both with off) lies between them: 94 open - worse than off2 and better than off in routed %, DRC errors and hard rules equal on all three (DRC 0; HR-PWR-01). No side returned its checkpoint.

## `royalblue54l_feather.place` (12:34:05 - 13:15:14)

| Side | S | Open | Routed % | DRC errors | Hard rules | Exit | Seconds of the limit | How it ended | The clock's signs | Spokes | Peak MB | Board sha256 | Load |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| off (nothing tried) | 70.414 | 59 | 73.66 | 0 | 0 | 1 | 2422 of 3600 | last board accepted | block at 90 % of its budget or more: U1_mcu 162 of 150 s, U2_unknown 145 of 150 s | - | 1439 | 7b298a39fedc | CPU 68.7 %, jobs of other chats beside 0.04 on average, 1 at most |

Side against side (routed %, DRC errors, hard rules): no side is worse than another.

The kept state alone - the row once, with nothing tried (the coordinator's ask of 09:10: the judged row of the first batch ran with L-726 on, and L-726 is not kept). It publishes a board, and that board is byte for byte the ON board of the first batch (sha256 7b298a39fedc, 743 copper items): the kept state's own score of the row is 70.414, 59 of 224 connections open, DRC 0, no hard rule fails. L-726 did nothing on this row.

## Each candidate's side against the off side of its round

- **A = L-701 + L-732**: `esc_rev1.route` S 43.979 -> 45.423 (+1.444), open 105 -> 93, DRC 52 -> 51; `foc_g431.route` S 40.413 -> 38.924 (-1.489), open 122 -> 127, DRC 4 -> 4; `stickhub.route` S 74.108 -> 74.108 (+0.000), open 42 -> 42, DRC 0 -> 0; `public_rp2040_minimal.route` S 79.184 -> 79.184 (+0.000), open 21 -> 21, DRC 0 -> 0; `public_devobordo.route` S 65.106 -> 65.106 (+0.000), open 37 -> 37, DRC 1 -> 1. THE SUM over the 5 rows it was run on, each against the off side of its round: -0.045 (-0.001 on the mean of the 39 rows; a side without a board counts 0).
- **B = L-734 + L-733**: `esc_rev1.route` S 43.979 -> 43.991 (+0.012), open 105 -> 105, DRC 52 -> 50; `foc_g431.route` S 40.413 -> 52.413 (+12.000), open 122 -> 122, DRC 4 -> 0; `public_rp2040_minimal.route` S 79.184 -> 79.184 (+0.000), open 21 -> 21, DRC 0 -> 0; `public_devobordo.route` S 65.106 -> 65.106 (+0.000), open 37 -> 37, DRC 1 -> 1. THE SUM over the 4 rows it was run on, each against the off side of its round: +12.012 (+0.308 on the mean of the 39 rows; a side without a board counts 0).
- **C = L-703 + L-735**: `public_rp2040_minimal.place` S 71.671 -> 75.015 (+3.344), open 34 -> 21, DRC 0 -> 0; `public_devobordo.place` S 72.836 -> 67.232 (-5.604), open 35 -> 27, DRC 0 -> 1; `esc_rev1.place` NO BOARD (off 49.398: -49.398); `stickhub.place` S 72.403 -> 71.645 (-0.758), open 52 -> 49, DRC 0 -> 0; `foc_g431.place` S 61.798 -> 62.895 (+1.097), open 96 -> 94, DRC 0 -> 0. THE SUM over the 5 rows it was run on, each against the off side of its round: -51.319 (-1.316 on the mean of the 39 rows; a side without a board counts 0).

## What the step says, candidate by candidate (the numbers; the verdicts are the coordinator's)

- **A = L-701 + L-732**, five route rows. `esc_rev1.route`: 12 connections more than both samples of the off state (93 against 105 and 105), DRC 51 against 52 and 50. `foc_g431.route`: five connections below both samples (127 against 122 and 122), under 85 % CPU, where no side had time for the stage 'other nets'. The three rows inside or near their limit: no number moves (`stickhub.route` 4 copper items more, `public_devobordo.route` 22 swept, `public_rp2040_minimal.route` the same copper). The sweep's own record: 3 GND items swept on `foc_g431.route` and on `esc_rev1.route`; on `foc_g431.route` side a publishes no GND via where off and b hold 7 of the run's own and mended nothing where the off side mended three times - BUILDER-A's finding of 12:02 (the sweep takes plane vias that stand in a fill) is borne out in the count; the kind of the swept items is not in the record.
- **B = L-734 + L-733**, four route rows. More starved pads healed on the same routing: `esc_rev1.route` starved thermals 3 -> 1 (+0.012), `foc_g431.route` 4 -> 0 (+12.000); nothing on `public_rp2040_minimal.route` (none left) and on `public_devobordo.route` (its one starved pad stays). NO b side returned its checkpoint - every one says 'last board accepted' - so L-733 (spokes on a returned checkpoint) acted on no side of this step; what the b sides show is L-734's.
- **C = L-703 + L-735**, five place rows. `public_rp2040_minimal.place` +3.344 (13 connections more, inside its limit). `stickhub.place` -0.758 (three connections more, DRC equal; inside its limit). `public_devobordo.place` -5.604: one DRC error more (a starved thermal) on a row inside its limit, eight connections more. `esc_rev1.place`: NO BOARD (the gate refused: starved thermals 1 -> 2) where both samples of the off state have one. `foc_g431.place`: between the two samples of the off state.
- **`royalblue54l_feather.place` on the kept state alone**: the board of the first batch's ON run, byte for byte - 70.414.

## What was not run

- A on the place rows (a further side there is three to four times the row's peak memory).
- C on `automation.place` (112 min alone), `royalblue54l_feather.place`, `video_4layer.place` and on `public_motormonster.place`, `h743_fc.place`, `pic_programmer.place` (BUILDER-C: not measured by it either).
- No side was run twice: a row inside its limit needs no second sample; of the clock rows `esc_rev1.route` and `foc_g431.route` have the side b as the second sample of the off routing, `esc_rev1.place` and `foc_g431.place` a second off side; a candidate's own side has one sample each.

Made 2026-12-03T13:32:20+05:30 by `python tmp/checker-b/step2_table.py` from results/runs/step2_*/ and tmp/checker-b/loop_load_fine.csv.
