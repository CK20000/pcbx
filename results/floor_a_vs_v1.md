# RUN A (v1.0.0 as tagged, frozen engine, --jobs 4) beside v1's own records

Run `floor_a`: K-002 RUN A: v1.0.0 as tagged, 43 regression rows + aioc, jobs 4; started 2026-12-07T02:33:50+05:30, finished 2026-12-07T06:36:56+05:30.

| row | RUN A | routed % | DRC | hard | s | K-504 | K-504 routed % | K-504 DRC | K-504 s | diff | repeats (quick set) | what explains it |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| public_devobordo.route | 63.513 | 74.26 | 1 | 0 | 441.1 | 65.106 | 72.79 | 1 | 212.7 | -1.593 |  | L-702 (the second router, kept after K-504): REPORT's ON side 63.513 = RUN A to the digit |
| public_devobordo.place | 72.836 | 74.26 | 0 | 0 | 373.4 | 72.836 | 74.26 | 0 | 382.8 | 0.000 |  | K-504's number to the digit |
| h743_fc.route | 77.507 | 77.22 | 0 | 0 | 2262.9 | 77.111 | 77.02 | 0 | 2326.5 | 0.396 |  | L-736's ON side (IMPROVEMENTS.md: 77.507 / 113 open): 77.507 = RUN A to the digit |
| esc_rev1.route | 48.272 | 65.16 | 42 | 0 | 1256.0 | 48.272 | 65.16 | 42 | 1308.9 | 0.000 |  | K-504's number to the digit |
| automation.route | 73.972 | 84.64 | 0 | 0 | 2593.2 | 72.633 | 82.03 | 0 | 2843.9 | 1.339 |  | L-736's ON side (IMPROVEMENTS.md: 73.972 / 53 open; loop_step_6: the kept state's board since L-736): 73.972 = RUN A to the digit |
| automation.place | 70.748 | 88.12 | 2 | 0 | 6614.3 | 58.161 | 68.99 | 2 | 6784.4 | 12.587 |  | L-742's ON side (IMPROVEMENTS.md: 69.287 / 44 open / DRC 2) - a row that runs to its clock: 69.287 - RUN A differs by +1.461 |
| complex_hierarchy.route | 90.190 | 100.00 | 0 | 0 | 214.0 | 89.379 | 100.00 | 0 | 86.2 | 0.811 |  | L-702 (the second router, kept after K-504): REPORT's ON side 90.190 = RUN A to the digit |
| complex_hierarchy.place | 92.858 | 100.00 | 0 | 0 | 271.8 | 92.858 | 100.00 | 0 | 265.0 | 0.000 |  | K-504's number to the digit |
| ecc83_tube_amp.route | 97.501 | 100.00 | 0 | 0 | 50.8 | 96.905 | 100.00 | 0 | 16.6 | 0.596 |  | L-702 (the second router, kept after K-504): REPORT's ON side 97.501 = RUN A to the digit |
| ecc83_tube_amp.place | 96.459 | 100.00 | 0 | 0 | 48.5 | 96.459 | 100.00 | 0 | 47.2 | 0.000 |  | K-504's number to the digit |
| multichannel_mixer.route | 91.913 | 100.00 | 0 | 0 | 1294.7 | 81.121 | 97.00 | 0 | 220.5 | 10.792 |  | L-702 (the second router, kept after K-504): REPORT's ON side 91.913 = RUN A to the digit |
| multichannel_mixer.place | 93.368 | 97.50 | 0 | 0 | 1148.0 | 93.368 | 97.50 | 0 | 1096.4 | 0.000 |  | K-504's number to the digit |
| pic_programmer.route | 80.315 | 95.20 | 0 | 0 | 958.7 | 79.249 | 92.80 | 0 | 231.1 | 1.066 |  | L-702 (the second router, kept after K-504): REPORT's ON side 80.315 = RUN A to the digit |
| pic_programmer.place | 83.200 | 92.80 | 0 | 0 | 883.8 | 83.200 | 92.80 | 0 | 885.0 | 0.000 |  | K-504's number to the digit |
| royalblue54l_feather.route | 73.213 | 75.89 | 0 | 0 | 657.1 | 73.213 | 75.89 | 0 | 671.2 | 0.000 |  | K-504's number to the digit |
| royalblue54l_feather.place | 70.825 | 74.11 | 0 | 0 | 1947.2 | 70.825 | 74.11 | 0 | 1899.5 | 0.000 |  | K-504's number to the digit |
| stickhub.route | 74.888 | 82.74 | 0 | 0 | 1192.3 | 74.108 | 81.42 | 0 | 82.1 | 0.780 |  | L-702 (the second router, kept after K-504): REPORT's ON side 74.888 = RUN A to the digit |
| synth_g4_6layer.route | 95.000 | 100.00 | 0 | 0 | 27.4 | 95.000 | 100.00 | 0 | 26.8 | 0.000 |  | K-504's number to the digit |
| synth_g4_6layer.place | 99.166 | 100.00 | 0 | 0 | 62.2 | 99.166 | 100.00 | 0 | 62.5 | 0.000 |  | K-504's number to the digit |
| synth_led_2layer.route | 99.444 | 100.00 | 0 | 0 | 39.9 | 99.444 | 100.00 | 0 | 14.5 | 0.000 |  | K-504's number to the digit |
| synth_led_2layer.place | 99.444 | 100.00 | 0 | 0 | 19.3 | 99.444 | 100.00 | 0 | 19.5 | 0.000 |  | K-504's number to the digit |
| synth_led_6layer.route | 100.000 | 100.00 | 0 | 0 | 17.4 | 100.000 | 100.00 | 0 | 17.5 | 0.000 |  | K-504's number to the digit |
| synth_led_6layer.place | 100.000 | 100.00 | 0 | 0 | 22.6 | 100.000 | 100.00 | 0 | 22.7 | 0.000 |  | K-504's number to the digit |
| synth_unknown_parts.route | 100.000 | 100.00 | 0 | 0 | 26.4 | 96.385 | 100.00 | 0 | 8.3 | 3.615 |  | L-702 (the second router, kept after K-504): REPORT's ON side 100.000 = RUN A to the digit |
| video_4layer.route | 23.510 | 0.00 | 0 | 0 | 3469.5 | 23.510 | 0.00 | 0 | 3512.4 | 0.000 |  | K-504's number to the digit |
| video_4layer.place | 25.926 | 0.00 | 0 | 0 | 7135.7 | 25.926 | 0.00 | 0 | 7124.6 | 0.000 |  | K-504's number to the digit |
| foc_g431.route | 37.186 | 47.30 | 11 | 0 | 1523.6 | 37.186 | 47.30 | 11 | 1648.8 | 0.000 |  | K-504's number to the digit; REPORT.md counts 50.936 / DRC 0 for this row on the sixth step's kept state (spokes for the 11 pads the input brings starved, +0.353 on the mean); in the tag that code is behind L-759, not kept - v1.0.0 as tagged gives K-504's board |
| pw_foc_drive.route | 88.814 | 95.83 | 0 | 0 | 310.8 | 85.241 | 91.67 | 0 | 108.0 | 3.573 |  | L-702 (the second router, kept after K-504): REPORT's ON side 88.814 = RUN A to the digit |
| pw_foc_drive.place | 86.947 | 96.88 | 0 | 0 | 290.8 | 77.869 | 85.42 | 0 | 360.2 | 9.078 |  | L-751's ON side (IMPROVEMENTS.md: 86.947 / 3 open): 86.947 = RUN A to the digit |
| pw_test1.route | 100.000 | 100.00 | 0 | 0 | 15.4 | 100.000 | 100.00 | 0 | 16.8 | 0.000 |  | K-504's number to the digit |
| pw_test2.route | 100.000 | 100.00 | 0 | 0 | 17.0 | 100.000 | 100.00 | 0 | 17.3 | 0.000 |  | K-504's number to the digit |
| public_motormonster.route | 73.488 | 83.27 | 0 | 0 | 661.1 | 73.488 | 83.27 | 0 | 666.3 | 0.000 |  | K-504's number to the digit |
| public_motormonster.place | 74.816 | 81.78 | 0 | 0 | 2060.6 | 74.641 | 81.38 | 0 | 1984.2 | 0.175 |  | L-736's ON side (IMPROVEMENTS.md: 74.545 / 44 open) - a row that runs to its clock: 74.545 - RUN A differs by +0.271 |
| public_rp2040_minimal.route | 80.202 | 87.84 | 0 | 0 | 464.3 | 80.202 | 87.84 | 0 | 281.6 | 0.000 |  | K-504's number to the digit |
| public_rp2040_minimal.place | 71.671 | 77.03 | 0 | 0 | 585.2 | 71.671 | 77.03 | 0 | 574.8 | 0.000 |  | K-504's number to the digit |
| h743_fc.place | 67.531 | 73.59 | 0 | 0 | 3523.3 | 66.720 | 72.18 | 0 | 3079.5 | 0.811 |  | L-736's ON side (IMPROVEMENTS.md: 67.531 / 131 open): 67.531 = RUN A to the digit |
| esc_rev1.place | 50.561 | 52.87 | 1 | 0 | 3413.7 | 50.561 | 52.87 | 1 | 3392.1 | 0.000 |  | the sixth step's OFF sides (loop_step_6.md: 49.629 / 100 open / DRC 7; step 3 had 56.379, K-504 50.561) - a row that runs to its clock on every state: 49.629 - RUN A differs by +0.932; K-504's number to the digit |
| stickhub.place | 73.481 | 78.76 | 0 | 0 | 553.9 | 72.858 | 77.88 | 0 | 572.9 | 0.623 |  | L-740's ON side (IMPROVEMENTS.md: 73.481 / 48 open): 73.481 = RUN A to the digit |
| foc_g431.place | 68.236 | 70.12 | 0 | 0 | 2849.6 | 68.236 | 70.12 | 0 | 2663.3 | 0.000 |  | L-736's ON side (IMPROVEMENTS.md: 64.134 / 84 open) - a row that runs to its clock: 64.134 - RUN A differs by +4.102; K-504's number to the digit |
| sensor_board.route | 91.154 | 100.00 | 0 | 0 | 841.8 | - | - | - | - | - |  | v1's final evaluation (jobs 2): 91.154 / 100.0 % |
| sensor_board.place | 90.487 | 97.32 | 0 | 0 | 639.9 | - | - | - | - | - |  | v1's final evaluation (jobs 2): 90.487 / 97.32 % |
| tinytapeout_rp2040.route | 81.145 | 85.57 | 0 | 0 | 1863.6 | - | - | - | - | - |  | v1's final evaluation (jobs 2): 81.145 / 85.57 % |
| tinytapeout_rp2040.place | NO SCORE (exit 5) | - | - | - | 6.7 | - | - | - | - | - |  | v1's final evaluation (jobs 2): no score, exit 5 |
| aioc.route | 69.881 | 81.48 | 2 | 0 | 1121.2 | - | - | - | - | - |  |  |
| aioc.place | 69.329 | 77.78 | 1 | 0 | 285.3 | - | - | - | - | - |  |  |

The 39 rows that both have: mean 78.641 in RUN A, 77.496 in K-504 (difference +1.145).
