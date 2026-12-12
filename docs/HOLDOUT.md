# HOLDOUT - two boards set aside until the final evaluation

Drawn on 2026-12-01T02:21:42+05:30, before any board of the pool was opened, parsed, plotted or run.

**Rule (from the task):** these two boards are never looked at, tuned on or run until the final evaluation at the end.
They are run once then, and the result is reported as it is.

## How they were drawn

- Pool: every distinct local design that (a) is not one of the three boards the task names for the benchmark
  (H743_FC, ESC rev1, automation) and not another revision of one of them, (b) has its root schematic beside the
  board, (c) has human routing to compare with, (d) is not a generated synthetic fixture (`synth_*`) and has at
  least 10 footprints. Eligibility was decided from file-level counts only (file size, number of `(footprint`,
  `(segment` and `(via` tokens, presence of `.kicad_sch`); no content was read.
- Pool (10 boards, sorted): `pw/FOC_drive_v2.1`, `sensor_board`, `tb/complex_hierarchy`, `tb/ecc83_tube_amp_k8`, `tb/multichannel_mixer`, `tb/pic_programmer_k8`, `tb/royalblue54l_feather`, `tb/stickhub`, `tb/tinytapeout_rp2040`, `tb/video_4layer`
- Draw: `random.Random(int(seed_hex, 16)).sample(sorted(pool), 2)` with seed_hex = `e38ded32b3bade79e9fe95c0de0dfd0b` (16 bytes from
  `os.urandom`). The draw can be repeated from this line.
- Result: **sensor_board** and **tb/tinytapeout_rp2040**.

## The boards

| Board | Original folder | Board file | SHA-256 of the board file |
|---|---|---|---|
| sensor_board | `C:\Users\user\Desktop\sensor board\hardware\kicad` | `sensor_board.kicad_pcb` | `48c2fd00cdd6c3508893f1b4a8b2e2232c7a0052f397c73b93ec5507c89859ff` |
| tb/tinytapeout_rp2040 | `C:\Users\user\Desktop\kicad_plugin\test_boards\tinytapeout_rp2040` | `tinytapeout-demo.kicad_pcb` | `0d26bf9b6d561e32cf610d428541d6433e60b45e1838f34f73467e25b9144814` |

All project files with their hashes: `boards/holdout.json`. Byte copies (made without reading them) are in
`boards/_holdout/`; every copied file is listed in `boards/SOURCES.md`.

## Guard in the code

- `pcbx` and the benchmark runner compare the SHA-256 of every board they are given with `boards/holdout.json`
  and refuse to load a holdout board unless the final evaluation is started explicitly
  (`python bench/run_benchmark.py --final-holdout`, which writes the date and the result to `bench/results/holdout_final.json`
  and refuses to run a second time).
- Scripts that scan `boards/` skip `boards/_holdout/`.
- The public boards and all other boards are free for development and tuning.

## Log

| When | What |
|---|---|
| 2026-12-01T02:21:42+05:30 | Drawn and recorded. Not opened. |
