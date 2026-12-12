| Row | State | Routed % v1.0.0 | Routed % now | DRC v1.0.0 | DRC now | Hard rules v1.0.0 | Hard rules now | Placed % v1.0.0 | Placed % now | Why |
|---|---|---|---|---|---|---|---|---|---|---|
| `aioc.place` | above | 77.78 | 77.78 | 1 | 0 | 0 | 0 | 100 | 100 | drc_errors 1 -> 0; NAMED, no verdict: the score rose (score 69.329 -> 76.829 (band 0.0)) |
| `aioc.route` | same | 81.48 | 81.48 | 2 | 2 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `automation.place` | below | 88.12 | 83.77 | 2 | 2 | 0 | 0 | 100 | 100 | routed_pct 88.12 -> 83.77 (band 0.0); NAMED, no verdict: the score fell (score 70.748 -> 66.654 (band 0.0)) |
| `automation.route` | same | 84.64 | 84.64 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `complex_hierarchy.place` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `complex_hierarchy.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `ecc83_tube_amp.place` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `ecc83_tube_amp.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `esc_rev1.place` | below | 52.87 | 59.43 | 1 | 6 | 0 | 1 | 99 | 100 | hard_breaks 0 -> 1; drc_errors 1 -> 6 - not bought back by routed_pct 52.87 -> 59.43 (band 0.0); placed_pct 99.0 -> 100.0; NAMED, no verdict: the score fell (sc |
| `esc_rev1.route` | same | 65.16 | 65.16 | 42 | 42 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `foc_g431.place` | above | 70.12 | 70.95 | 0 | 0 | 0 | 0 | 100 | 100 | routed_pct 70.12 -> 70.95 (band 0.0); NAMED, no verdict: the score rose (score 68.236 -> 68.715 (band 0.0)) |
| `foc_g431.route` | same | 47.3 | 47.3 | 11 | 11 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `h743_fc.place` | same | 73.59 | 73.59 | 0 | 0 | 0 | 0 | 96.13 | 96.13 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `h743_fc.route` | same | 77.22 | 77.22 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `multichannel_mixer.place` | same | 97.5 | 97.5 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `multichannel_mixer.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `pic_programmer.place` | same | 92.8 | 92.8 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `pic_programmer.route` | same | 95.2 | 95.2 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band; NAMED, no verdict: the score rose (score 80.315 -> 80.346 (band 0.01)) |
| `public_devobordo.place` | same | 74.26 | 74.26 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `public_devobordo.route` | above | 74.26 | 73.53 | 1 | 0 | 0 | 0 | 100 | 100 | drc_errors 1 -> 0; NAMED, no verdict: the score rose (score 63.513 -> 73.147 (band 1.593)) |
| `public_motormonster.place` | same | 81.78 | 81.78 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `public_motormonster.route` | same | 83.27 | 83.27 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `public_rp2040_minimal.place` | same | 77.03 | 77.03 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same; NAMED, no verdict: the score fell (score 71.671 -> 71.484 (band 0.0)) |
| `public_rp2040_minimal.route` | same | 87.84 | 87.84 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `pw_foc_drive.place` | same | 96.88 | 96.88 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `pw_foc_drive.route` | same | 95.83 | 95.83 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `pw_test1.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `pw_test2.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `royalblue54l_feather.place` | above | 74.11 | 75.45 | 0 | 0 | 0 | 0 | 100 | 100 | routed_pct 74.11 -> 75.45 (band 0.0); NAMED, no verdict: the score rose (score 70.825 -> 74.365 (band 0.0)) |
| `royalblue54l_feather.route` | same | 75.89 | 75.89 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `sensor_board.place` | same | 97.32 | 97.32 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `sensor_board.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `stickhub.place` | same | 78.76 | 78.76 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `stickhub.route` | same | 82.74 | 82.74 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `synth_g4_6layer.place` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `synth_g4_6layer.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `synth_led_2layer.place` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `synth_led_2layer.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `synth_led_6layer.place` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `synth_led_6layer.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `synth_unknown_parts.route` | same | 100 | 100 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `tinytapeout_rp2040.route` | same | 85.57 | 85.57 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
| `video_4layer.place` | same | 0 | 0 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band, placed % the same |
| `video_4layer.route` | same | 0 | 0 | 0 | 0 | 0 | 0 | 100 | 100 | hard rules and DRC errors the same, routed % inside the row's band |
