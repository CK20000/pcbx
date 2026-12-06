# External routers alone on the route rows of the benchmark - PRELIMINARY

Run `external_k300_v2` (2026-12-01T08:30:31+05:30 to 2026-12-01T10:50:07+05:30), written 2026-12-02T08:19:14+05:30 by `python -m pcbx.checker.batch external-table` (CHECKER-B, task K-300).

**What this is.** Every external routing backend of pcbx that can run on this PC, called alone through the contract of `swarm/INTERFACES.md` section 7 - `backends.load(NAME).run(board, out, nets=None, protected=[], rules, layer_plan, time_limit_s, log)` - on a copy of the frozen `route` input of each row (the human placement, every track and via removed). What is at `out` has passed the backend's own adoption gate (copper that breaks a rule is taken off net by net); it is judged by the frozen `bench/score.py`: KiCad fills the zones, runs its DRC with schematic parity, and counts.

**What this is not.** Not the acceptance run of the routing stage: that is `pcbx route --backend NAME` with the classifier, the rules engine and the critical-net router in front (task K-301). No `check.json` exists yet, so the engineering part and the critical-net part of the score are 0 for every backend alike - compare routed %, DRC errors and vias; the score S is given only as the frozen script prints it.

**Same conditions for every backend.** Budget per row: min(time limit of the row, 600 s) as `time_limit_s`; the process is ended 60 s after it. Rows side by side: 3. `nets` = None (every net), `protected` = []; `layer_plan` = the engine's derived layer plan of the row - `pcbx.layerplan.plan(project, pcbx.classify.classify_nets(project))`, made once per row outside every budget and handed to every backend alike (with no plan the routers lay tracks into the planes and the gate takes them off again); `rules` holds only the options of each backend (widths and clearances come from the project and rules files beside the board): `fastroute`: {"threads": 3, "keep_work": true}; `freerouting`: {"max_threads": 3, "keep_work": true}; `kicadroutingtools`: {"keep_work": true}; `trouting`: {"jobs": 3, "keep_work": true}. State: a snapshot of `pcbx/` (659 files) taken at the start; engine fingerprint `3be8d3fae3fb`.

**Load on the PC - every time and every result here was measured under it.** The PC was shared with five other chats for the whole run and was loaded most of the time (CPU at 80 to 100 % at times): beside the three rows of this run ran KiCad jobs of CHECKER-B's own verifications, test runs, and the work of the other chats. BUILDER-A measured at 10:20 that rows of its own took 3 to 6 times their usual time under this load. A budget is wall-clock time: under load a router gets less done inside it, so the routed % of every call that ran to its budget is lower than on a quiet PC, and seconds are not comparable between calls. The four backends ran one after the other (fastroute, freerouting, kicadroutingtools, trouting - each all 21 rows, three rows side by side), so the load was not the same for them either: this table ranks nothing finally.

**Two gates on the same routing.** No router was run a second time. 73 of the 84 calls of the first run kept the board as the router returned it (raw); these boards went through the adoption gate of a later state of the code, and what that gate adopted was judged by the same frozen script. A call without a raw board (the router did not come back, could not take the row, or handed no board out) keeps the result of the first run. First: run `external_k300_v2`, 2026-12-01T08:30:31+05:30 to 2026-12-01T10:50:07+05:30, engine `3be8d3fae3fb`, backends and their programs `27f348056c88` - gate before ruling N-021. Later: run `external_k300_k301`, 2026-12-02T07:39:05+05:30 to 2026-12-02T08:18:33+05:30, engine `7435df141911`, backends and their programs `f885d8b1681b` - gate of the K-301 snapshot (engine 7435df141911). The later gate had for each board 600 s; the seconds of a result marked † are the router's seconds of the first run plus the seconds of the later gate. Sections 1 to 5 use the later gate for the calls marked † and the first run for the others; section 6 puts the two gates side by side. BOTH REST ON THE ROUTING OF THE FIRST RUN: a difference between them is a difference of the gates alone, and which router is better is not decided by either.

## 1. The backends

| Backend | Licence | Available here | What it is | Rows run | With a board to judge | of these: nothing adopted (= input) | 100 % routed | 0 DRC errors | 100 % and 0 errors, valid, in time | Mean routed % (no board = 0) | Unconnected, summed | DRC errors, summed | Vias, summed | Time s, summed | Ended at the limit + 60 s |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| fastroute | GPL-3.0-or-later | yes | fastroute 0.1.14; DSN through KiCad 9.0.6 | 21 of 21 | 21 | 1 | 3 | 17 | 3 | 69.1 | 1491 | 90 | 573 | 4374 | 0 |
| freerouting | GPL-3.0 | yes | native command-line program 2.6.0; DSN through KiCad 9.0.6 | 21 of 21 | 21 | 1 | 8 | 17 | 8 | 79.6 | 1270 | 90 | 1524 | 6000 | 0 |
| kicadroutingtools | MIT | yes | KiCadRoutingTools 0.24.2 with python.exe 3.12 | 21 of 21 | 21 | 0 | 7 | 17 | 7 | 75.1 | 1570 | 93 | 381 | 5751 | 0 |
| trouting | MIT | yes | Trouting 0.4.8; board I/O through KiCad 9.0.6 | 21 of 21 | 21 | 6 | 4 | 17 | 4 | 61.9 | 1895 | 92 | 251 | 5558 | 0 |

## 2. Per row: the adopted results beside the human reference

Human: routed % / unconnected / DRC errors / vias of the designer's board. Backend: routed % / unconnected / DRC errors above the inherent ones of the input / vias / seconds of the whole call. "= input": the call came back without an adopted result - its gate rejected the candidate, or it did not route (section 4 says which) - so the board is the input: what its planes connect by themselves.

| Row | Connections | Layers | Human | fastroute | freerouting | kicadroutingtools | trouting |
|---|---:|---:|---|---|---|---|---|
| `public_devobordo.route` | 136 | 2 | 100 / 0 / 0 / 46 | 65.44 / 47 / 3 / 20 / 502 † | 79.41 / 28 / 2 / 62 / 548 † | 66.91 / 45 / 3 / 25 / 262 † | 30.15 / 95 / 3 / 0 / 528 (= input) |
| `h743_fc.route` | 496 | 8 | 100 / 0 / 0 / 470 | 60.28 / 197 / 0 / 70 / 553 † | 53.63 / 230 / 0 / 141 / 797 † | 45.77 / 269 / 0 / 19 / 527 † | 39.92 / 298 / 0 / 0 / 529 (= input) |
| `esc_rev1.route` | 244 | 6 | 100 / 0 / 1 / 618 | 34.43 / 160 / 73 / 0 / 24 | 34.43 / 160 / 73 / 0 / 112 | 38.93 / 149 / 73 / 6 / 546 † | 39.34 / 148 / 73 / 1 / 538 † |
| `automation.route` | 345 | 2 | 100 / 0 / 0 / 293 | 76.52 / 81 / 0 / 82 / 522 † | 92.46 / 26 / 0 / 189 / 644 † | 60.58 / 136 / 0 / 45 / 523 † | 28.12 / 248 / 0 / 0 / 528 (= input) |
| `complex_hierarchy.route` | 112 | 2 | 100 / 0 / 0 / 0 | 69.64 / 34 / 0 / 0 / 42 † | 100 / 0 / 0 / 0 / 31 † | 88.39 / 13 / 0 / 4 / 72 † | 100 / 0 / 0 / 26 / 158 † |
| `ecc83_tube_amp.route` | 20 | 2 | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 / 12 † | 100 / 0 / 0 / 0 / 19 † | 100 / 0 / 0 / 2 / 36 † | 100 / 0 / 0 / 0 / 53 † |
| `multichannel_mixer.route` | 200 | 2 | 100 / 0 / 24 / 29 | 20 / 160 / 0 / 1 / 58 † | 85 / 30 / 0 / 23 / 413 † | 86.5 / 27 / 0 / 68 / 242 † | 25.5 / 149 / 0 / 33 / 347 † |
| `pic_programmer.route` | 125 | 2 | 100 / 0 / 4 / 6 | 86.4 / 17 / 0 / 0 / 40 † | 91.2 / 11 / 0 / 0 / 46 † | 92.8 / 9 / 0 / 32 / 126 † | 96 / 5 / 0 / 42 / 397 † |
| `royalblue54l_feather.route` | 224 | 8 | 100 / 0 / 186 / 183 | 64.29 / 80 / 0 / 41 / 538 † | 60.71 / 88 / 0 / 67 / 550 † | 34.82 / 146 / 0 / 0 / 487 | 34.82 / 146 / 0 / 0 / 529 (= input) |
| `stickhub.route` | 226 | 2 | 100 / 0 / 0 / 87 | 65.04 / 79 / 0 / 8 / 162 † | 93.36 / 15 / 0 / 57 / 512 † | 93.36 / 15 / 0 / 70 / 443 † | 80.09 / 45 / 0 / 18 / 99 † |
| `synth_g4_6layer.route` | 33 | 6 | 100 / 0 / 93 / 32 | 84.85 / 5 / 0 / 18 / 43 † | 100 / 0 / 0 / 29 / 46 † | 100 / 0 / 0 / 20 / 38 † | 45.45 / 18 / 0 / 2 / 67 † |
| `synth_led_2layer.route` | 9 | 2 | 100 / 0 / 6 / 3 | 100 / 0 / 0 / 2 / 13 † | 100 / 0 / 0 / 3 / 12 † | 100 / 0 / 0 / 2 / 27 † | 66.67 / 3 / 0 / 0 / 33 † |
| `synth_led_6layer.route` | 9 | 6 | 100 / 0 / 3 / 13 | 88.89 / 1 / 0 / 4 / 18 † | 100 / 0 / 0 / 8 / 18 † | 100 / 0 / 0 / 3 / 27 † | 33.33 / 6 / 0 / 0 / 40 † |
| `synth_unknown_parts.route` | 8 | 2 | 37.5 / 5 / 4 / 0 | 87.5 / 1 / 0 / 0 / 14 † | 100 / 0 / 0 / 0 / 13 † | 100 / 0 / 0 / 2 / 21 † | 87.5 / 1 / 0 / 0 / 23 † |
| `video_4layer.route` | 499 | 4 | 100 / 0 / 0 / 808 | 24.85 / 375 / 0 / 277 / 644 † | 0 / at least 499 (KiCad's connectivity: 866, not scored) / 0 / 791 / 587 † | 0 / at least 499 (KiCad's connectivity: 1255, not scored) / 0 / 20 / 499 † | 0 / at least 499 (KiCad's connectivity: 1345, not scored) / 0 / 0 / 529 (= input) |
| `foc_g431.route` | 241 | 4 | 95.44 / 11 / 4 / 425 | 59.75 / 97 / 11 / 25 / 458 † | 78.84 / 51 / 10 / 92 / 563 † | 53.53 / 112 / 11 / 26 / 561 † | 70.54 / 71 / 11 / 59 / 218 † |
| `pw_foc_drive.route` | 96 | 2 | 100 / 0 / 0 / 66 | 32.29 / 65 / 0 / 0 / 14 (= input) | 32.29 / 65 / 0 / 0 / 9 (= input) | 100 / 0 / 0 / 20 / 226 † | 92.71 / 7 / 0 / 38 / 142 † |
| `pw_test1.route` | 10 | 2 | 0 / 10 / 0 / 0 | 100 / 0 / 0 / 0 / 16 † | 100 / 0 / 0 / 0 / 16 † | 90 / 1 / 0 / 2 / 41 † | 100 / 0 / 0 / 0 / 49 † |
| `pw_test2.route` | 8 | 2 | 0 / 8 / 0 / 0 | 75 / 2 / 0 / 0 / 16 † | 100 / 0 / 0 / 0 / 17 † | 100 / 0 / 0 / 0 / 34 † | 100 / 0 / 0 / 0 / 52 † |
| `public_motormonster.route` | 245 | 4 | 100 / 0 / 1 / 246 | 74.29 / 63 / 0 / 16 / 589 † | 75.51 / 60 / 0 / 31 / 543 † | 61.63 / 94 / 0 / 2 / 525 † | 47.35 / 129 / 0 / 0 / 527 (= input) |
| `public_rp2040_minimal.route` | 148 | 2 | 100 / 0 / 1 / 34 | 81.76 / 27 / 3 / 9 / 96 † | 95.27 / 7 / 5 / 31 / 501 † | 62.84 / 55 / 6 / 13 / 486 † | 81.76 / 27 / 5 / 32 / 172 † |

† the raw board of the first run through the later gate (gate of the K-301 snapshot (engine 7435df141911)).

KiCad's DRC report is cut off (CASE-048, ACCEPTANCE_NOTES N-018): it lists at most 499 unconnected items and 499 clearance violations, and at most 199 violations of any other type. The frozen score counts the list. 'at least N' marks a count at that cap; the number of open connections from KiCad's own connectivity (after KiCad's fill) is shown beside it and is NOT scored. Routed % of such a row reads too low for a partly routed result, never too high. At a cap: `freerouting video_4layer.route`: the list of unconnected items is full; KiCad's connectivity counts 866; `freerouting video_4layer.route (raw)`: the list of unconnected items is full; KiCad's connectivity counts 866; `kicadroutingtools video_4layer.route`: the list of unconnected items is full; KiCad's connectivity counts 1255; `kicadroutingtools video_4layer.route (raw)`: the list of unconnected items is full; KiCad's connectivity counts 1255; `trouting video_4layer.route`: the list of unconnected items is full; KiCad's connectivity counts 1345.

## 3. Raw against adopted: what the adoption gate took off

Adopted = the board at `out`, after the backend's gate took off the copper that broke a rule (KiCad fills and checks the candidate; no new DRC error, no lost net, locked copper identical, rails in one piece). Raw = the board as the router returned it, judged by the same frozen script - shown where the backend hands that board out. Routed % / unconnected / DRC errors / vias. "Gate": open connections before -> after the call, rounds of the gate, new items taken off, its first reason.

### fastroute

| Row | Raw | Adopted | Nets routed | Nets still open | Nets stripped by the gate | Gate |
|---|---|---|---:|---:|---:|---|
| `public_devobordo.route` | 71.32 / 39 / 3 / 32 | 65.44 / 47 / 3 / 20 | 27 | 30 | 8 | open 95 -> 47; 2 rounds, 154 new items taken off: HR-MFG-02 manufacturing: 8 run(s) of 2.0 mm or more narrower than the class width, longest 4.44 mm on GPIO17 |
| `h743_fc.route` | 84.07 / 79 / 98 / 202 | 60.28 / 197 / 0 / 70 | 51 | 73 | 53 | open 298 -> 197; 2 rounds, 1105 new items taken off: HR-MFG-02 manufacturing: 13 run(s) of 2.0 mm or more narrower than the class width, longest 4.55 mm on /SPI3_MISO |
| `esc_rev1.route` | not handed out | 34.43 / 160 / 73 / 0 | 0 | 59 | 0 |  |
| `automation.route` | 91.3 / 30 / 1 / 158 | 76.52 / 81 / 0 / 82 | 96 | 44 | 42 | open 248 -> 81; 2 rounds, 719 new items taken off: HR-MFG-02 manufacturing: 39 run(s) of 2.0 mm or more narrower than the class width, longest 23.90 mm on cs |
| `complex_hierarchy.route` | 83.93 / 18 / 2 / 0 | 69.64 / 34 / 0 / 0 | 26 | 23 | 17 | open 87 -> 34; 2 rounds, 176 new items taken off: HR-MFG-02 manufacturing: 7 run(s) of 2.0 mm or more narrower than the class width, longest 8.72 mm on Net-(D203-A) |
| `ecc83_tube_amp.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 8 | 0 | 0 | open 14 -> 0; 0 rounds |
| `multichannel_mixer.route` | 20 / 160 / 0 / 1 | 20 / 160 / 0 / 1 | 3 | 75 | 0 | open 173 -> 160; 0 rounds |
| `pic_programmer.route` | 97.6 / 3 / 7 / 0 | 86.4 / 17 / 0 / 0 | 26 | 7 | 7 | open 86 -> 17; 2 rounds, 110 new items taken off: HR-MFG-02 manufacturing: 8 run(s) of 2.0 mm or more narrower than the class width, longest 19.93 mm on /CLOCK-RB6 |
| `royalblue54l_feather.route` | 74.55 / 57 / 0 / 55 | 64.29 / 80 / 0 / 41 | 20 | 47 | 11 | open 146 -> 80; 2 rounds, 175 new items taken off: HR-MFG-02 manufacturing: 12 new track(s) below 0.10 mm, narrowest 0.094 mm |
| `stickhub.route` | 89.82 / 23 / 5 / 38 | 65.04 / 79 / 0 / 8 | 13 | 32 | 32 | open 128 -> 79; 1 rounds, 310 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: GND 2 -> 21 |
| `synth_g4_6layer.route` | 87.88 / 4 / 0 / 18 | 84.85 / 5 / 0 / 18 | 9 | 2 | 1 | open 32 -> 5; 1 rounds, 4 new items taken off: HR-MFG-02 manufacturing: 1 run(s) of 2.0 mm or more narrower than the class width, longest 2.73 mm on /ADC_IN1 |
| `synth_led_2layer.route` | 100 / 0 / 0 / 2 | 100 / 0 / 0 / 2 | 4 | 0 | 0 | open 9 -> 0; 0 rounds |
| `synth_led_6layer.route` | 88.89 / 1 / 0 / 4 | 88.89 / 1 / 0 / 4 | 3 | 1 | 0 | open 9 -> 1; 0 rounds |
| `synth_unknown_parts.route` | 100 / 0 / 0 / 0 | 87.5 / 1 / 0 / 0 | 4 | 1 | 1 | open 8 -> 1; 1 rounds, 5 new items taken off: HR-MFG-02 manufacturing: 1 run(s) of 2.0 mm or more narrower than the class width, longest 3.17 mm on N5 |
| `video_4layer.route` | 25.05 / 374 / 0 / 278 | 24.85 / 375 / 0 / 277 | 173 | 198 | 1 | open at least 1345 -> 375; 1 rounds, 6 new items taken off: HR-SI-08 no cut: 1 zone(s) cut, first: the plane of +5V on In2.Cu: 0.17 mm2 of the fill gone outside the antipads of the new vias in 1 part(s) of more than 0.1  |
| `foc_g431.route` | 84.65 / 37 / 13 / 96 | 59.75 / 97 / 11 / 25 | 13 | 43 | 41 | open 160 -> 97; 3 rounds, 685 new items taken off: HR-MFG-02 manufacturing: 13 run(s) of 2.0 mm or more narrower than the class width, longest 11.15 mm on +BATT |
| `pw_foc_drive.route` | not handed out | 32.29 / 65 / 0 / 0 | 0 | 23 | 0 |  |
| `pw_test1.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 4 | 0 | 0 | open 10 -> 0; 0 rounds |
| `pw_test2.route` | 100 / 0 / 0 / 0 | 75 / 2 / 0 / 0 | 2 | 2 | 2 | open 8 -> 2; 1 rounds, 19 new items taken off: HR-MFG-02 manufacturing: 2 run(s) of 2.0 mm or more narrower than the class width, longest 60.81 mm on /SCL{slash}21 |
| `public_motormonster.route` | 88.57 / 28 / 4 / 67 | 74.29 / 63 / 0 / 16 | 34 | 40 | 32 | open 129 -> 63; 2 rounds, 361 new items taken off: HR-MFG-02 manufacturing: 10 run(s) of 2.0 mm or more narrower than the class width, longest 5.51 mm on 1B- |
| `public_rp2040_minimal.route` | 91.89 / 12 / 5 / 20 | 81.76 / 27 / 3 / 9 | 39 | 12 | 11 | open 89 -> 27; 1 rounds, 90 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: +3V3 10 -> 11 |

### freerouting

| Row | Raw | Adopted | Nets routed | Nets still open | Nets stripped by the gate | Gate |
|---|---|---|---:|---:|---:|---|
| `public_devobordo.route` | 81.62 / 25 / 5 / 66 | 79.41 / 28 / 2 / 62 | 36 | 21 | 4 | open 95 -> 28; 1 rounds, 38 new items taken off: HR-OUT-03 no new DRC error: starved_thermal 3 -> 5 |
| `h743_fc.route` | 56.85 / 214 / 6 / 266 | 53.63 / 230 / 0 / 141 | 14 | 109 | 84 | open 298 -> 230; 2 rounds, 759 new items taken off: HR-OUT-02 no net lost: 4 net(s) with more open connections: /GND 1 -> 24, /IO/CANH 1 -> 2, /M5 1 -> 2, /UART8_TX 2 -> 3 |
| `esc_rev1.route` | not handed out | 34.43 / 160 / 73 / 0 | 0 | 59 | 0 |  |
| `automation.route` | 95.07 / 17 / 1 / 216 | 92.46 / 26 / 0 / 189 | 124 | 16 | 9 | open 248 -> 26; 2 rounds, 149 new items taken off: HR-MFG-02 manufacturing: 1 run(s) of 2.0 mm or more narrower than the class width, longest 3.83 mm on PHO |
| `complex_hierarchy.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 49 | 0 | 0 | open 87 -> 0; 0 rounds |
| `ecc83_tube_amp.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 8 | 0 | 0 | open 14 -> 0; 0 rounds |
| `multichannel_mixer.route` | 99 / 2 / 7 / 51 | 85 / 30 / 0 / 23 | 69 | 10 | 11 | open 173 -> 30; 2 rounds, 235 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: GND 0 -> 2 |
| `pic_programmer.route` | 100 / 0 / 1 / 0 | 91.2 / 11 / 0 / 0 | 31 | 3 | 3 | open 86 -> 11; 2 rounds, 40 new items taken off: HR-MFG-02 manufacturing: 4 run(s) of 2.0 mm or more narrower than the class width, longest 49.18 mm on /pic_sockets/VCC_PIC |
| `royalblue54l_feather.route` | 65.62 / 77 / 0 / 74 | 60.71 / 88 / 0 / 67 | 13 | 55 | 12 | open 146 -> 88; 2 rounds, 96 new items taken off: HR-MFG-02 manufacturing: 50 new track(s) below 0.10 mm, narrowest 0.076 mm |
| `stickhub.route` | 98.23 / 4 / 15 / 72 **INVALID** | 93.36 / 15 / 0 / 57 | 38 | 7 | 6 | open 128 -> 15; 2 rounds, 85 new items taken off: HR-OUT-03 no new DRC error: solder_mask_bridge 0 -> 15 |
| `synth_g4_6layer.route` | 100 / 0 / 0 / 29 | 100 / 0 / 0 / 29 | 11 | 0 | 0 | open 32 -> 0; 0 rounds |
| `synth_led_2layer.route` | 100 / 0 / 0 / 3 | 100 / 0 / 0 / 3 | 4 | 0 | 0 | open 9 -> 0; 0 rounds |
| `synth_led_6layer.route` | 100 / 0 / 0 / 8 | 100 / 0 / 0 / 8 | 4 | 0 | 0 | open 9 -> 0; 0 rounds |
| `synth_unknown_parts.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 5 | 0 | 0 | open 8 -> 0; 0 rounds |
| `video_4layer.route` | 0 / at least 499 (KiCad's connectivity: 866, not scored) / 0 / 791 | 0 / at least 499 (KiCad's connectivity: 866, not scored) / 0 / 791 | 69 | 302 | 0 | open at least 1345 -> at least 866; 0 rounds |
| `foc_g431.route` | 95.85 / 10 / 12 / 140 | 78.84 / 51 / 10 / 92 | 33 | 23 | 22 | open 160 -> 51; 2 rounds, 319 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: GND 7 -> 9 |
| `pw_foc_drive.route` | not handed out | 32.29 / 65 / 0 / 0 | 0 | 23 | 0 |  |
| `pw_test1.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 4 | 0 | 0 | open 10 -> 0; 0 rounds |
| `pw_test2.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 4 | 0 | 0 | open 8 -> 0; 0 rounds |
| `public_motormonster.route` | 95.1 / 12 / 14 / 102 | 75.51 / 60 / 0 / 31 | 34 | 41 | 33 | open 129 -> 60; 2 rounds, 370 new items taken off: HR-MFG-02 manufacturing: 2 run(s) of 2.0 mm or more narrower than the class width, longest 14.35 mm on S1En |
| `public_rp2040_minimal.route` | 95.27 / 7 / 5 / 31 | 95.27 / 7 / 5 / 31 | 50 | 1 | 0 | open 89 -> 7; 0 rounds |

### kicadroutingtools

| Row | Raw | Adopted | Nets routed | Nets still open | Nets stripped by the gate | Gate |
|---|---|---|---:|---:|---:|---|
| `public_devobordo.route` | 66.91 / 45 / 3 / 25 | 66.91 / 45 / 3 / 25 | 16 | 41 | 0 | open 95 -> 45; 0 rounds |
| `h743_fc.route` | 47.38 / 261 / 0 / 27 | 45.77 / 269 / 0 / 19 | 26 | 98 | 6 | open 298 -> 269; 1 rounds, 89 new items taken off: HR-OUT-02 no net lost: 2 net(s) with more open connections: /GND 1 -> 2, /Sensors/3V3_IMU1 3 -> 4 |
| `esc_rev1.route` | 47.54 / 128 / 179 / 43 | 38.93 / 149 / 73 / 6 | 3 | 56 | 20 | open 160 -> 149; 3 rounds, 278 new items taken off: HR-SI-08 supply regions: 21 new track(s) of other nets on or beside the region(s) of +BATT |
| `automation.route` | 64.06 / 124 / 1 / 63 | 60.58 / 136 / 0 / 45 | 91 | 49 | 14 | open 248 -> 136; 1 rounds, 558 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: GND 5 -> 8 |
| `complex_hierarchy.route` | 88.39 / 13 / 0 / 4 | 88.39 / 13 / 0 / 4 | 45 | 4 | 0 | open 87 -> 13; 0 rounds |
| `ecc83_tube_amp.route` | 100 / 0 / 0 / 2 | 100 / 0 / 0 / 2 | 9 | 0 | 0 | open 14 -> 0; 0 rounds |
| `multichannel_mixer.route` | 100 / 0 / 160 / 93 | 86.5 / 27 / 0 / 68 | 64 | 15 | 16 | open 173 -> 27; 1 rounds, 371 new items taken off: HR-OUT-03 no new DRC error: clearance 0 -> 160 |
| `pic_programmer.route` | 100 / 0 / 12 / 36 | 92.8 / 9 / 0 / 32 | 31 | 3 | 3 | open 86 -> 9; 1 rounds, 162 new items taken off: HR-OUT-03 no new DRC error: clearance 0 -> 9, shorting_items 0 -> 3 |
| `royalblue54l_feather.route` | not handed out | 34.82 / 146 / 0 / 0 | 0 | 69 | 0 |  |
| `stickhub.route` | 93.36 / 15 / 0 / 70 | 93.36 / 15 / 0 / 70 | 34 | 11 | 0 | open 128 -> 15; 0 rounds |
| `synth_g4_6layer.route` | 100 / 0 / 0 / 20 | 100 / 0 / 0 / 20 | 11 | 0 | 0 | open 32 -> 0; 0 rounds |
| `synth_led_2layer.route` | 100 / 0 / 0 / 2 | 100 / 0 / 0 / 2 | 4 | 0 | 0 | open 9 -> 0; 0 rounds |
| `synth_led_6layer.route` | 100 / 0 / 0 / 3 | 100 / 0 / 0 / 3 | 4 | 0 | 0 | open 9 -> 0; 0 rounds |
| `synth_unknown_parts.route` | 100 / 0 / 0 / 2 | 100 / 0 / 0 / 2 | 5 | 0 | 0 | open 8 -> 0; 0 rounds |
| `video_4layer.route` | 0 / at least 499 (KiCad's connectivity: 1255, not scored) / 0 / 20 | 0 / at least 499 (KiCad's connectivity: 1255, not scored) / 0 / 20 | 64 | 307 | 0 | open at least 1345 -> at least 1255; 0 rounds |
| `foc_g431.route` | 58.09 / 101 / 12 / 36 | 53.53 / 112 / 11 / 26 | 18 | 38 | 10 | open 160 -> 112; 3 rounds, 149 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: GND 7 -> 8 |
| `pw_foc_drive.route` | 100 / 0 / 0 / 20 | 100 / 0 / 0 / 20 | 23 | 0 | 0 | open 65 -> 0; 0 rounds |
| `pw_test1.route` | 100 / 0 / 2 / 2 | 90 / 1 / 0 / 2 | 3 | 1 | 1 | open 10 -> 1; 1 rounds, 180 new items taken off: HR-OUT-03 no new DRC error: copper_edge_clearance 0 -> 2 |
| `pw_test2.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 4 | 0 | 0 | open 8 -> 0; 0 rounds |
| `public_motormonster.route` | 63.27 / 90 / 0 / 8 | 61.63 / 94 / 0 / 2 | 29 | 44 | 4 | open 129 -> 94; 2 rounds, 77 new items taken off: HR-SI-08 supply regions: 4 new track(s) of other nets on or beside the region(s) of +12V |
| `public_rp2040_minimal.route` | 62.84 / 55 / 6 / 13 | 62.84 / 55 / 6 / 13 | 26 | 25 | 0 | open 89 -> 55; 0 rounds |

### trouting

| Row | Raw | Adopted | Nets routed | Nets still open | Nets stripped by the gate | Gate |
|---|---|---|---:|---:|---:|---|
| `public_devobordo.route` | not handed out | 30.15 / 95 / 3 / 0 | 0 | 57 | 0 |  |
| `h743_fc.route` | not handed out | 39.92 / 298 / 0 / 0 | 0 | 126 | 0 |  |
| `esc_rev1.route` | 99.59 / 1 / 157 / 201 | 39.34 / 148 / 73 / 1 | 6 | 53 | 53 | open 160 -> 148; 4 rounds, 1379 new items taken off: HR-MFG-03 manufacturing: 74 new via(s) with the hole in an SMD pad, first at (167.250, 66.450) on GND |
| `automation.route` | not handed out | 28.12 / 248 / 0 / 0 | 0 | 140 | 0 |  |
| `complex_hierarchy.route` | 100 / 0 / 0 / 26 | 100 / 0 / 0 / 26 | 49 | 0 | 0 | open 87 -> 0; 0 rounds |
| `ecc83_tube_amp.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 8 | 0 | 0 | open 14 -> 0; 0 rounds |
| `multichannel_mixer.route` | 100 / 0 / 0 / 282 | 25.5 / 149 / 0 / 33 | 7 | 72 | 72 | open 173 -> 149; 1 rounds, 869 new items taken off: HR-MFG-03 manufacturing: 204 new via(s) with the hole in an SMD pad, first at (188.250, 110.450) on Net-(IC1B-IN+) |
| `pic_programmer.route` | 100 / 0 / 0 / 45 | 96 / 5 / 0 / 42 | 31 | 2 | 2 | open 86 -> 5; 1 rounds, 25 new items taken off: HR-MFG-03 manufacturing: 3 new via(s) with the hole in an SMD pad, first at (146.850, 97.700) on VCC |
| `royalblue54l_feather.route` | not handed out | 34.82 / 146 / 0 / 0 | 0 | 69 | 0 |  |
| `stickhub.route` | 100 / 0 / 15 / 85 | 80.09 / 45 / 0 / 18 | 25 | 20 | 20 | open 128 -> 45; 2 rounds, 363 new items taken off: HR-MFG-03 manufacturing: 41 new via(s) with the hole in an SMD pad, first at (156.350, 88.550) on GND |
| `synth_g4_6layer.route` | 100 / 0 / 0 / 21 | 45.45 / 18 / 0 / 2 | 9 | 2 | 2 | open 32 -> 18; 1 rounds, 33 new items taken off: HR-MFG-03 manufacturing: 19 new via(s) with the hole in an SMD pad, first at (137.950, 97.000) on GND |
| `synth_led_2layer.route` | 100 / 0 / 0 / 3 | 66.67 / 3 / 0 / 0 | 3 | 1 | 1 | open 9 -> 3; 1 rounds, 6 new items taken off: HR-MFG-03 manufacturing: 3 new via(s) with the hole in an SMD pad, first at (119.400, 103.400) on GND |
| `synth_led_6layer.route` | 100 / 0 / 0 / 6 | 33.33 / 6 / 0 / 0 | 2 | 2 | 2 | open 9 -> 6; 1 rounds, 12 new items taken off: HR-MFG-03 manufacturing: 6 new via(s) with the hole in an SMD pad, first at (117.400, 104.600) on +9V |
| `synth_unknown_parts.route` | 100 / 0 / 0 / 2 | 87.5 / 1 / 0 / 0 | 4 | 1 | 1 | open 8 -> 1; 1 rounds, 5 new items taken off: HR-MFG-03 manufacturing: 1 new via(s) with the hole in an SMD pad, first at (115.500, 86.200) on N2 |
| `video_4layer.route` | not handed out | 0 / at least 499 (KiCad's connectivity: 1345, not scored) / 0 / 0 | 0 | 371 | 0 |  |
| `foc_g431.route` | 97.51 / 6 / 11 / 188 | 70.54 / 71 / 11 / 59 | 12 | 44 | 44 | open 160 -> 71; 2 rounds, 504 new items taken off: HR-MFG-03 manufacturing: 57 new via(s) with the hole in an SMD pad, first at (177.900, 62.850) on GND |
| `pw_foc_drive.route` | 100 / 0 / 0 / 49 | 92.71 / 7 / 0 / 38 | 19 | 4 | 6 | open 65 -> 7; 2 rounds, 55 new items taken off: HR-MFG-03 manufacturing: 7 new via(s) with the hole in an SMD pad, first at (140.150, 53.200) on GND |
| `pw_test1.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 4 | 0 | 0 | open 10 -> 0; 0 rounds |
| `pw_test2.route` | 100 / 0 / 0 / 0 | 100 / 0 / 0 / 0 | 4 | 0 | 0 | open 8 -> 0; 0 rounds |
| `public_motormonster.route` | not handed out | 47.35 / 129 / 0 / 0 | 0 | 76 | 0 |  |
| `public_rp2040_minimal.route` | 96.62 / 5 / 7 / 57 | 81.76 / 27 / 5 / 32 | 46 | 5 | 5 | open 89 -> 27; 2 rounds, 59 new items taken off: HR-MFG-03 manufacturing: 20 new via(s) with the hole in an SMD pad, first at (93.250, 100.900) on GND |

## 4. Rows a backend could not take, or where nothing was adopted

| Backend | Row | What | Why |
|---|---|---|---|
| fastroute | `pw_foc_drive.route` | nothing adopted: the board is the input | KiCad wrote no Specctra DSN for the board: e image handler for 'IFF file' Adding duplicate image handler for 'Windows icon file' Adding duplicate image handler for 'Windows cursor file' Adding duplicate image handler for 'Windows animated c |
| freerouting | `pw_foc_drive.route` | nothing adopted: the board is the input | KiCad wrote no Specctra DSN for the board: e image handler for 'IFF file' Adding duplicate image handler for 'Windows icon file' Adding duplicate image handler for 'Windows cursor file' Adding duplicate image handler for 'Windows animated c |
| trouting | `public_devobordo.route` | nothing adopted: the board is the input | the tool wrote no board (exit 1, ended at the hard limit); last output: setup via 8.0, plane 1.5: 45 unrouted, 66 vias, 294 mm (66 rounds, 305s, no calmer round) \| setup via 8.0, plane 2.5: 45 unrouted, 59 vias, 306 mm (65 rounds, 361s, no  |
| trouting | `h743_fc.route` | nothing adopted: the board is the input | the tool wrote no board (exit 1, ended at the hard limit); last output: reading H743_FC.kicad_pcb \| dumped 8 copper layers, 216 footprints, 701 pads, 179 nets, 0 tracks, 0 vias \| board read: 723 x 723 cells x 8 layers, 124 nets to join (20. |
| trouting | `automation.route` | nothing adopted: the board is the input | the tool wrote no board (exit 1, ended at the hard limit); last output: reading automation.kicad_pcb \| dumped 2 copper layers, 143 footprints, 537 pads, 188 nets, 238 tracks, 0 vias \| board read: 1852 x 2272 cells x 2 layers, 140 nets to jo |
| trouting | `royalblue54l_feather.route` | nothing adopted: the board is the input | the tool wrote no board (exit 1, ended at the hard limit); last output: setup via 11.0, plane 2.5: 0 unrouted, 207 vias, 1418 mm (15 rounds, 330s) \| setup via 8.0, plane 1.5: 0 unrouted, 215 vias, 1397 mm (20 rounds, 396s) \| setup via 8.0,  |
| trouting | `video_4layer.route` | nothing adopted: the board is the input | the tool wrote no board (exit 1, ended at the hard limit); last output: dumped 4 copper layers, 189 footprints, 2118 pads, 588 nets, 230 tracks, 0 vias \| board read: 6244 x 2137 cells x 4 layers, 371 nets to join (122.5s) \| 1 at a time inst |
| trouting | `public_motormonster.route` | nothing adopted: the board is the input | the tool wrote no board (exit 1, ended at the hard limit); last output: board read: 2193 x 1303 cells x 4 layers, 76 nets to join (21.2s) \| 89 nets on fine-pitch pins take the board's smaller via size (0.6/0.3 mm) \| 1 at a time instead of 3 |

## 5. What follows - and what does not

By the rule fixed for K-301 (highest mean score over the rows; within 0.5 points: fewer DRC errors, then less run time) the numbers above point to **freerouting**: highest mean score over the 21 rows: 56.323 (next: 53.276). Mean score S per backend (no board = 0; E = C = 0 for all): fastroute 50.577, freerouting 56.323, kicadroutingtools 53.276, trouting 46.156.

This is a PRELIMINARY indication for the choice of the default backend. It says nothing about the critical nets, the layer plan or the engineering checks: those belong to `pcbx route` and to K-301.

## 6. The two gates on the same routing

First gate = gate before ruling N-021 (run `external_k300_v2`, 2026-12-01T08:30:31+05:30 to 2026-12-01T10:50:07+05:30, engine `3be8d3fae3fb`, backends and their programs `27f348056c88`). Later gate = gate of the K-301 snapshot (engine 7435df141911) (run `external_k300_k301`, 2026-12-02T07:39:05+05:30 to 2026-12-02T08:18:33+05:30, engine `7435df141911`, backends and their programs `f885d8b1681b`). Every number is "first gate -> later gate", over all rows of the table; a call without a raw board has the same result on both sides.

| Backend | Calls with a raw board (through the later gate) | Mean routed % (no board = 0) | 100 % routed | 0 DRC errors | 100 % and 0 errors, valid, in time | Unconnected, summed | DRC errors, summed | Vias, summed | Nothing adopted (= input) | Nets stripped by the gate, summed | Mean score S | Seconds of the later gate, summed |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fastroute | 19 of 21 | 58.9 -> 69.1 | 3 -> 3 | 17 -> 17 | 3 -> 3 | 1937 -> 1491 | 90 -> 90 | 64 -> 573 | 4 -> 1 | 573 -> 259 | 44.949 -> 50.577 | 957 |
| freerouting | 19 of 21 | 62 -> 79.6 | 6 -> 8 | 17 -> 17 | 6 -> 8 | 1907 -> 1270 | 91 -> 90 | 254 -> 1524 | 7 -> 1 | 563 -> 184 | 46.65 -> 56.323 | 1228 |
| kicadroutingtools | 20 of 21 | 69.5 -> 75.1 | 5 -> 7 | 17 -> 17 | 5 -> 7 | 1747 -> 1570 | 93 -> 93 | 270 -> 381 | 3 -> 0 | 123 -> 74 | 50.232 -> 53.276 | 826 |
| trouting | 15 of 21 | 60.9 -> 61.9 | 4 -> 4 | 17 -> 17 | 4 -> 4 | 1929 -> 1895 | 91 -> 92 | 232 -> 251 | 7 -> 6 | 219 -> 208 | 45.648 -> 46.156 | 422 |

Per call that had a raw board. Adopted: routed % / unconnected / DRC errors / vias / seconds; raw (the same board for both gates): routed % / unconnected / DRC errors / vias. "Gate s / left": the seconds the later gate took, and what the first call had left of its budget when its router came back (budget less the router's seconds) - a gate that took longer would not have fitted that call. "Gate": what the later gate did.

| Row | Backend | Adopted, first gate | Adopted, later gate | Raw | Gate s / left | Gate |
|---|---|---|---|---|---|---|
| `public_devobordo.route` | fastroute | 65.44 / 47 / 3 / 20 / 501 | 65.44 / 47 / 3 / 20 / 502 | 71.32 / 39 / 3 / 32 | 30 / 128 | open 95 -> 47; 2 rounds, 154 new items taken off: HR-MFG-02 manufacturing: 8 run(s) of 2.0 mm or more narrower than the class width, longest 4.44 mm on GPIO17 |
| `public_devobordo.route` | freerouting | 79.41 / 28 / 2 / 61 / 510 | 79.41 / 28 / 2 / 62 / 548 | 81.62 / 25 / 5 / 66 | 69 / 121 | open 95 -> 28; 1 rounds, 38 new items taken off: HR-OUT-03 no new DRC error: starved_thermal 3 -> 5 |
| `public_devobordo.route` | kicadroutingtools | 66.91 / 45 / 3 / 25 / 257 | 66.91 / 45 / 3 / 25 / 262 | 66.91 / 45 / 3 / 25 | 32 / 369 | open 95 -> 45; 0 rounds |
| `h743_fc.route` | fastroute | 55.85 / 219 / 0 / 22 / 527 | 60.28 / 197 / 0 / 70 / 553 | 84.07 / 79 / 98 / 202 | 87 / 134 | open 298 -> 197; 2 rounds, 1105 new items taken off: HR-MFG-02 manufacturing: 13 run(s) of 2.0 mm or more narrower than the class width, longest 4.55 mm on /SPI3_MISO |
| `h743_fc.route` | freerouting | 57.66 / 210 / 0 / 84 / 537 | 53.63 / 230 / 0 / 141 / 797 | 56.85 / 214 / 6 / 266 | 325 / 128 **longer** | open 298 -> 230; 2 rounds, 759 new items taken off: HR-OUT-02 no net lost: 4 net(s) with more open connections: /GND 1 -> 24, /IO/CANH 1 -> 2, /M5 1 -> 2, /UART8_TX 2 -> 3 |
| `h743_fc.route` | kicadroutingtools | 44.35 / 276 / 0 / 8 / 516 | 45.77 / 269 / 0 / 19 / 527 | 47.38 / 261 / 0 / 27 | 100 / 172 | open 298 -> 269; 1 rounds, 89 new items taken off: HR-OUT-02 no net lost: 2 net(s) with more open connections: /GND 1 -> 2, /Sensors/3V3_IMU1 3 -> 4 |
| `esc_rev1.route` | kicadroutingtools | 39.34 / 148 / 73 / 8 / 521 | 38.93 / 149 / 73 / 6 / 546 | 47.54 / 128 / 179 / 43 | 92 / 145 | open 160 -> 149; 3 rounds, 278 new items taken off: HR-SI-08 supply regions: 21 new track(s) of other nets on or beside the region(s) of +BATT |
| `esc_rev1.route` | trouting | 34.43 / 160 / 73 / 0 / 521 | 39.34 / 148 / 73 / 1 / 538 | 99.59 / 1 / 157 / 201 | 102 / 164 | open 160 -> 148; 4 rounds, 1379 new items taken off: HR-MFG-03 manufacturing: 74 new via(s) with the hole in an SMD pad, first at (167.250, 66.450) on GND |
| `automation.route` | fastroute | 28.12 / 248 / 0 / 0 / 524 | 76.52 / 81 / 0 / 82 / 522 | 91.3 / 30 / 1 / 158 | 60 / 138 | open 248 -> 81; 2 rounds, 719 new items taken off: HR-MFG-02 manufacturing: 39 run(s) of 2.0 mm or more narrower than the class width, longest 23.90 mm on cs |
| `automation.route` | freerouting | 28.12 / 248 / 0 / 0 / 532 | 92.46 / 26 / 0 / 189 / 644 | 95.07 / 17 / 1 / 216 | 175 / 130 **longer** | open 248 -> 26; 2 rounds, 149 new items taken off: HR-MFG-02 manufacturing: 1 run(s) of 2.0 mm or more narrower than the class width, longest 3.83 mm on PHO |
| `automation.route` | kicadroutingtools | 28.12 / 248 / 0 / 0 / 537 | 60.58 / 136 / 0 / 45 / 523 | 64.06 / 124 / 1 / 63 | 81 / 159 | open 248 -> 136; 1 rounds, 558 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: GND 5 -> 8 |
| `complex_hierarchy.route` | fastroute | 69.64 / 34 / 0 / 0 / 33 | 69.64 / 34 / 0 / 0 / 42 | 83.93 / 18 / 2 / 0 | 28 / 586 | open 87 -> 34; 2 rounds, 176 new items taken off: HR-MFG-02 manufacturing: 7 run(s) of 2.0 mm or more narrower than the class width, longest 8.72 mm on Net-(D203-A) |
| `complex_hierarchy.route` | freerouting | 100 / 0 / 0 / 0 / 17 | 100 / 0 / 0 / 0 / 31 | 100 / 0 / 0 / 0 | 26 / 596 | open 87 -> 0; 0 rounds |
| `complex_hierarchy.route` | kicadroutingtools | 88.39 / 13 / 0 / 4 / 76 | 88.39 / 13 / 0 / 4 / 72 | 88.39 / 13 / 0 / 4 | 16 / 544 | open 87 -> 13; 0 rounds |
| `complex_hierarchy.route` | trouting | 100 / 0 / 0 / 26 / 149 | 100 / 0 / 0 / 26 / 158 | 100 / 0 / 0 / 26 | 23 / 465 | open 87 -> 0; 0 rounds |
| `ecc83_tube_amp.route` | fastroute | 100 / 0 / 0 / 0 / 9 | 100 / 0 / 0 / 0 / 12 | 100 / 0 / 0 / 0 | 12 / 600 | open 14 -> 0; 0 rounds |
| `ecc83_tube_amp.route` | freerouting | 100 / 0 / 0 / 0 / 10 | 100 / 0 / 0 / 0 / 19 | 100 / 0 / 0 / 0 | 18 / 599 | open 14 -> 0; 0 rounds |
| `ecc83_tube_amp.route` | kicadroutingtools | 100 / 0 / 0 / 2 / 34 | 100 / 0 / 0 / 2 / 36 | 100 / 0 / 0 / 2 | 12 / 576 | open 14 -> 0; 0 rounds |
| `ecc83_tube_amp.route` | trouting | 100 / 0 / 0 / 0 / 52 | 100 / 0 / 0 / 0 / 53 | 100 / 0 / 0 / 0 | 12 / 559 | open 14 -> 0; 0 rounds |
| `multichannel_mixer.route` | fastroute | 20 / 160 / 0 / 1 / 48 | 20 / 160 / 0 / 1 / 58 | 20 / 160 / 0 / 1 | 38 / 580 | open 173 -> 160; 0 rounds |
| `multichannel_mixer.route` | freerouting | 13.5 / 173 / 0 / 0 / 384 | 85 / 30 / 0 / 23 / 413 | 99 / 2 / 7 / 51 | 72 / 259 | open 173 -> 30; 2 rounds, 235 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: GND 0 -> 2 |
| `multichannel_mixer.route` | kicadroutingtools | 86.5 / 27 / 0 / 68 / 234 | 86.5 / 27 / 0 / 68 / 242 | 100 / 0 / 160 / 93 | 63 / 421 | open 173 -> 27; 1 rounds, 371 new items taken off: HR-OUT-03 no new DRC error: clearance 0 -> 160 |
| `multichannel_mixer.route` | trouting | 25.5 / 149 / 0 / 33 / 352 | 25.5 / 149 / 0 / 33 / 347 | 100 / 0 / 0 / 282 | 40 / 293 | open 173 -> 149; 1 rounds, 869 new items taken off: HR-MFG-03 manufacturing: 204 new via(s) with the hole in an SMD pad, first at (188.250, 110.450) on Net-(IC1B-IN+) |
| `pic_programmer.route` | fastroute | 86.4 / 17 / 0 / 0 / 36 | 86.4 / 17 / 0 / 0 / 40 | 97.6 / 3 / 7 / 0 | 38 / 598 | open 86 -> 17; 2 rounds, 110 new items taken off: HR-MFG-02 manufacturing: 8 run(s) of 2.0 mm or more narrower than the class width, longest 19.93 mm on /CLOCK-RB6 |
| `pic_programmer.route` | freerouting | 31.2 / 86 / 0 / 0 / 30 | 91.2 / 11 / 0 / 0 / 46 | 100 / 0 / 1 / 0 | 36 / 590 | open 86 -> 11; 2 rounds, 40 new items taken off: HR-MFG-02 manufacturing: 4 run(s) of 2.0 mm or more narrower than the class width, longest 49.18 mm on /pic_sockets/VCC_PIC |
| `pic_programmer.route` | kicadroutingtools | 92.8 / 9 / 0 / 32 / 117 | 92.8 / 9 / 0 / 32 / 126 | 100 / 0 / 12 / 36 | 42 / 516 | open 86 -> 9; 1 rounds, 162 new items taken off: HR-OUT-03 no new DRC error: clearance 0 -> 9, shorting_items 0 -> 3 |
| `pic_programmer.route` | trouting | 96 / 5 / 0 / 42 / 404 | 96 / 5 / 0 / 42 / 397 | 100 / 0 / 0 / 45 | 23 / 226 | open 86 -> 5; 1 rounds, 25 new items taken off: HR-MFG-03 manufacturing: 3 new via(s) with the hole in an SMD pad, first at (146.850, 97.700) on VCC |
| `royalblue54l_feather.route` | fastroute | 52.23 / 107 / 0 / 1 / 526 | 64.29 / 80 / 0 / 41 / 538 | 74.55 / 57 / 0 / 55 | 77 / 139 | open 146 -> 80; 2 rounds, 175 new items taken off: HR-MFG-02 manufacturing: 12 new track(s) below 0.10 mm, narrowest 0.094 mm |
| `royalblue54l_feather.route` | freerouting | 52.68 / 106 / 0 / 8 / 523 | 60.71 / 88 / 0 / 67 / 550 | 65.62 / 77 / 0 / 74 | 80 / 130 | open 146 -> 88; 2 rounds, 96 new items taken off: HR-MFG-02 manufacturing: 50 new track(s) below 0.10 mm, narrowest 0.076 mm |
| `stickhub.route` | fastroute | 67.26 / 74 / 0 / 8 / 161 | 65.04 / 79 / 0 / 8 / 162 | 89.82 / 23 / 5 / 38 | 28 / 466 | open 128 -> 79; 1 rounds, 310 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: GND 2 -> 21 |
| `stickhub.route` | freerouting | 93.36 / 15 / 0 / 57 / 503 | 93.36 / 15 / 0 / 57 / 512 | 98.23 / 4 / 15 / 72 **INVALID** | 37 / 125 | open 128 -> 15; 2 rounds, 85 new items taken off: HR-OUT-03 no new DRC error: solder_mask_bridge 0 -> 15 |
| `stickhub.route` | kicadroutingtools | 93.36 / 15 / 0 / 70 / 447 | 93.36 / 15 / 0 / 70 / 443 | 93.36 / 15 / 0 / 70 | 22 / 180 | open 128 -> 15; 0 rounds |
| `stickhub.route` | trouting | 80.09 / 45 / 0 / 18 / 115 | 80.09 / 45 / 0 / 18 / 99 | 100 / 0 / 15 / 85 | 32 / 533 | open 128 -> 45; 2 rounds, 363 new items taken off: HR-MFG-03 manufacturing: 41 new via(s) with the hole in an SMD pad, first at (156.350, 88.550) on GND |
| `synth_g4_6layer.route` | fastroute | 39.39 / 20 / 0 / 0 / 41 | 84.85 / 5 / 0 / 18 / 43 | 87.88 / 4 / 0 / 18 | 14 / 571 | open 32 -> 5; 1 rounds, 4 new items taken off: HR-MFG-02 manufacturing: 1 run(s) of 2.0 mm or more narrower than the class width, longest 2.73 mm on /ADC_IN1 |
| `synth_g4_6layer.route` | freerouting | 48.48 / 17 / 0 / 7 / 41 | 100 / 0 / 0 / 29 / 46 | 100 / 0 / 0 / 29 | 13 / 567 | open 32 -> 0; 0 rounds |
| `synth_g4_6layer.route` | kicadroutingtools | 69.7 / 10 / 0 / 9 / 34 | 100 / 0 / 0 / 20 / 38 | 100 / 0 / 0 / 20 | 13 / 575 | open 32 -> 0; 0 rounds |
| `synth_g4_6layer.route` | trouting | 42.42 / 19 / 0 / 0 / 69 | 45.45 / 18 / 0 / 2 / 67 | 100 / 0 / 0 / 21 | 12 / 545 | open 32 -> 18; 1 rounds, 33 new items taken off: HR-MFG-03 manufacturing: 19 new via(s) with the hole in an SMD pad, first at (137.950, 97.000) on GND |
| `synth_led_2layer.route` | fastroute | 100 / 0 / 0 / 2 / 10 | 100 / 0 / 0 / 2 / 13 | 100 / 0 / 0 / 2 | 12 / 600 | open 9 -> 0; 0 rounds |
| `synth_led_2layer.route` | freerouting | 100 / 0 / 0 / 3 / 9 | 100 / 0 / 0 / 3 / 12 | 100 / 0 / 0 / 3 | 11 / 598 | open 9 -> 0; 0 rounds |
| `synth_led_2layer.route` | kicadroutingtools | 100 / 0 / 0 / 2 / 24 | 100 / 0 / 0 / 2 / 27 | 100 / 0 / 0 / 2 | 10 / 583 | open 9 -> 0; 0 rounds |
| `synth_led_2layer.route` | trouting | 66.67 / 3 / 0 / 0 / 33 | 66.67 / 3 / 0 / 0 / 33 | 100 / 0 / 0 / 3 | 9 / 576 | open 9 -> 3; 1 rounds, 6 new items taken off: HR-MFG-03 manufacturing: 3 new via(s) with the hole in an SMD pad, first at (119.400, 103.400) on GND |
| `synth_led_6layer.route` | fastroute | 44.44 / 5 / 0 / 0 / 13 | 88.89 / 1 / 0 / 4 / 18 | 88.89 / 1 / 0 / 4 | 16 / 597 | open 9 -> 1; 0 rounds |
| `synth_led_6layer.route` | freerouting | 55.56 / 4 / 0 / 3 / 11 | 100 / 0 / 0 / 8 / 18 | 100 / 0 / 0 / 8 | 14 / 596 | open 9 -> 0; 0 rounds |
| `synth_led_6layer.route` | kicadroutingtools | 66.67 / 3 / 0 / 1 / 25 | 100 / 0 / 0 / 3 / 27 | 100 / 0 / 0 / 3 | 9 / 582 | open 9 -> 0; 0 rounds |
| `synth_led_6layer.route` | trouting | 33.33 / 6 / 0 / 0 / 39 | 33.33 / 6 / 0 / 0 / 40 | 100 / 0 / 0 / 6 | 9 / 569 | open 9 -> 6; 1 rounds, 12 new items taken off: HR-MFG-03 manufacturing: 6 new via(s) with the hole in an SMD pad, first at (117.400, 104.600) on +9V |
| `synth_unknown_parts.route` | fastroute | 87.5 / 1 / 0 / 0 / 8 | 87.5 / 1 / 0 / 0 / 14 | 100 / 0 / 0 / 0 | 14 / 600 | open 8 -> 1; 1 rounds, 5 new items taken off: HR-MFG-02 manufacturing: 1 run(s) of 2.0 mm or more narrower than the class width, longest 3.17 mm on N5 |
| `synth_unknown_parts.route` | freerouting | 100 / 0 / 0 / 0 / 8 | 100 / 0 / 0 / 0 / 13 | 100 / 0 / 0 / 0 | 12 / 599 | open 8 -> 0; 0 rounds |
| `synth_unknown_parts.route` | kicadroutingtools | 100 / 0 / 0 / 2 / 19 | 100 / 0 / 0 / 2 / 21 | 100 / 0 / 0 / 2 | 8 / 587 | open 8 -> 0; 0 rounds |
| `synth_unknown_parts.route` | trouting | 87.5 / 1 / 0 / 0 / 22 | 87.5 / 1 / 0 / 0 / 23 | 100 / 0 / 0 / 2 | 8 / 585 | open 8 -> 1; 1 rounds, 5 new items taken off: HR-MFG-03 manufacturing: 1 new via(s) with the hole in an SMD pad, first at (115.500, 86.200) on N2 |
| `video_4layer.route` | fastroute | 0 / at least 499 (KiCad's connectivity: 1345, not scored) / 0 / 0 / 584 | 24.85 / 375 / 0 / 277 / 644 | 25.05 / 374 / 0 / 278 | 185 / 140 **longer** | open at least 1345 -> 375; 1 rounds, 6 new items taken off: HR-SI-08 no cut: 1 zone(s) cut, first: the plane of +5V on In2.Cu: 0.17 mm2 of the fill gone outside the antipads of the new vias in 1 part( |
| `video_4layer.route` | freerouting | 0 / at least 499 (KiCad's connectivity: 1345, not scored) / 0 / 0 / 588 | 0 / at least 499 (KiCad's connectivity: 866, not scored) / 0 / 791 / 587 | 0 / at least 499 (KiCad's connectivity: 866, not scored) / 0 / 791 | 120 / 132 | open at least 1345 -> at least 866; 0 rounds |
| `video_4layer.route` | kicadroutingtools | 0 / at least 499 (KiCad's connectivity: 1345, not scored) / 0 / 0 / 578 | 0 / at least 499 (KiCad's connectivity: 1255, not scored) / 0 / 20 / 499 | 0 / at least 499 (KiCad's connectivity: 1255, not scored) / 0 / 20 | 92 / 192 | open at least 1345 -> at least 1255; 0 rounds |
| `foc_g431.route` | fastroute | 48.55 / 124 / 11 / 1 / 396 | 59.75 / 97 / 11 / 25 / 458 | 84.65 / 37 / 13 / 96 | 100 / 242 | open 160 -> 97; 3 rounds, 685 new items taken off: HR-MFG-02 manufacturing: 13 run(s) of 2.0 mm or more narrower than the class width, longest 11.15 mm on +BATT |
| `foc_g431.route` | freerouting | 33.61 / 160 / 11 / 0 / 511 | 78.84 / 51 / 10 / 92 / 563 | 95.85 / 10 / 12 / 140 | 90 / 127 | open 160 -> 51; 2 rounds, 319 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: GND 7 -> 9 |
| `foc_g431.route` | kicadroutingtools | 33.61 / 160 / 11 / 0 / 521 | 53.53 / 112 / 11 / 26 / 561 | 58.09 / 101 / 12 / 36 | 98 / 137 | open 160 -> 112; 3 rounds, 149 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: GND 7 -> 8 |
| `foc_g431.route` | trouting | 67.63 / 78 / 11 / 50 / 211 | 70.54 / 71 / 11 / 59 / 218 | 97.51 / 6 / 11 / 188 | 59 / 441 | open 160 -> 71; 2 rounds, 504 new items taken off: HR-MFG-03 manufacturing: 57 new via(s) with the hole in an SMD pad, first at (177.900, 62.850) on GND |
| `pw_foc_drive.route` | kicadroutingtools | 100 / 0 / 0 / 20 / 225 | 100 / 0 / 0 / 20 / 226 | 100 / 0 / 0 / 20 | 26 / 401 | open 65 -> 0; 0 rounds |
| `pw_foc_drive.route` | trouting | 92.71 / 7 / 0 / 38 / 139 | 92.71 / 7 / 0 / 38 / 142 | 100 / 0 / 0 / 49 | 35 / 494 | open 65 -> 7; 2 rounds, 55 new items taken off: HR-MFG-03 manufacturing: 7 new via(s) with the hole in an SMD pad, first at (140.150, 53.200) on GND |
| `pw_test1.route` | fastroute | 100 / 0 / 0 / 0 / 9 | 100 / 0 / 0 / 0 / 16 | 100 / 0 / 0 / 0 | 16 / 600 | open 10 -> 0; 0 rounds |
| `pw_test1.route` | freerouting | 100 / 0 / 0 / 0 / 10 | 100 / 0 / 0 / 0 / 16 | 100 / 0 / 0 / 0 | 16 / 599 | open 10 -> 0; 0 rounds |
| `pw_test1.route` | kicadroutingtools | 90 / 1 / 0 / 2 / 38 | 90 / 1 / 0 / 2 / 41 | 100 / 0 / 2 / 2 | 19 / 578 | open 10 -> 1; 1 rounds, 180 new items taken off: HR-OUT-03 no new DRC error: copper_edge_clearance 0 -> 2 |
| `pw_test1.route` | trouting | 100 / 0 / 0 / 0 / 49 | 100 / 0 / 0 / 0 / 49 | 100 / 0 / 0 / 0 | 12 / 563 | open 10 -> 0; 0 rounds |
| `pw_test2.route` | fastroute | 75 / 2 / 0 / 0 / 10 | 75 / 2 / 0 / 0 / 16 | 100 / 0 / 0 / 0 | 15 / 600 | open 8 -> 2; 1 rounds, 19 new items taken off: HR-MFG-02 manufacturing: 2 run(s) of 2.0 mm or more narrower than the class width, longest 60.81 mm on /SCL{slash}21 |
| `pw_test2.route` | freerouting | 100 / 0 / 0 / 0 / 10 | 100 / 0 / 0 / 0 / 17 | 100 / 0 / 0 / 0 | 16 / 599 | open 8 -> 0; 0 rounds |
| `pw_test2.route` | kicadroutingtools | 100 / 0 / 0 / 0 / 37 | 100 / 0 / 0 / 0 / 34 | 100 / 0 / 0 / 0 | 10 / 577 | open 8 -> 0; 0 rounds |
| `pw_test2.route` | trouting | 100 / 0 / 0 / 0 / 50 | 100 / 0 / 0 / 0 / 52 | 100 / 0 / 0 / 0 | 12 / 560 | open 8 -> 0; 0 rounds |
| `public_motormonster.route` | fastroute | 47.35 / 129 / 0 / 0 / 506 | 74.29 / 63 / 0 / 16 / 589 | 88.57 / 28 / 4 / 67 | 121 / 133 | open 129 -> 63; 2 rounds, 361 new items taken off: HR-MFG-02 manufacturing: 10 run(s) of 2.0 mm or more narrower than the class width, longest 5.51 mm on 1B- |
| `public_motormonster.route` | freerouting | 47.35 / 129 / 0 / 0 / 509 | 75.51 / 60 / 0 / 31 / 543 | 95.1 / 12 / 14 / 102 | 74 / 130 | open 129 -> 60; 2 rounds, 370 new items taken off: HR-MFG-02 manufacturing: 2 run(s) of 2.0 mm or more narrower than the class width, longest 14.35 mm on S1En |
| `public_motormonster.route` | kicadroutingtools | 62.45 / 92 / 0 / 4 / 522 | 61.63 / 94 / 0 / 2 / 525 | 63.27 / 90 / 0 / 8 | 62 / 136 | open 129 -> 94; 2 rounds, 77 new items taken off: HR-SI-08 supply regions: 4 new track(s) of other nets on or beside the region(s) of +12V |
| `public_rp2040_minimal.route` | fastroute | 82.43 / 26 / 3 / 9 / 54 | 81.76 / 27 / 3 / 9 / 96 | 91.89 / 12 / 5 / 20 | 67 / 570 | open 89 -> 27; 1 rounds, 90 new items taken off: HR-OUT-02 no net lost: 1 net(s) with more open connections: +3V3 10 -> 11 |
| `public_rp2040_minimal.route` | freerouting | 95.27 / 7 / 5 / 31 / 490 | 95.27 / 7 / 5 / 31 / 501 | 95.27 / 7 / 5 / 31 | 26 / 126 | open 89 -> 7; 0 rounds |
| `public_rp2040_minimal.route` | kicadroutingtools | 62.84 / 55 / 6 / 13 / 497 | 62.84 / 55 / 6 / 13 / 486 | 62.84 / 55 / 6 / 13 | 18 / 132 | open 89 -> 55; 0 rounds |
| `public_rp2040_minimal.route` | trouting | 72.3 / 41 / 4 / 25 / 166 | 81.76 / 27 / 5 / 32 / 172 | 96.62 / 5 / 7 / 57 | 33 / 461 | open 89 -> 27; 2 rounds, 59 new items taken off: HR-MFG-03 manufacturing: 20 new via(s) with the hole in an SMD pad, first at (93.250, 100.900) on GND |

3 of the 73 later gates took longer than the first call had left of its budget (measured on the PC as it was loaded then).
