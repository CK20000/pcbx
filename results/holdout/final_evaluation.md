# The final evaluation on the two holdout boards (K-701) - CHECKER-B's record, written to be printed unchanged

Written 20:16 on 2026-12-06 from the runner's own files. Every number below is copied from them; the three sums of my own
are marked as mine.

## When, how, on what

- Started 2026-12-06 19:22:25 on the coordinator's release (`swarm/HOLDOUT_GO.txt` 21306ed8645b, written 19:20:14; D-445),
  by `python bench/run_benchmark.py --final-holdout --go "HOLDOUT GO by the coordinator 2026-12-06 19:20 D-445 - the loop is closed, the tree is final, all 85 test modules are green on it, K-701 runs once and is reported as it is" --jobs 2`
  (the command file `tmp/checker-b/k701_run.cmd` 516e87400907; job k701 of the job tool). Ended 20:12:55, exit 0, 3030 s.
- IT RAN ONCE. The marker `bench/results/holdout_final.json` a01003bb086e was written in the run's first second and refuses a
  second start. Nothing was run again and no file of the engine changed behind it (D-446).
- THE STATE: the runner's own snapshot of the tree at its start - engine 15f5f5afd9d6, judge 7e9967c114b1, knowledge
  bae8f5f5a30f, judge inputs b4ef4beadcd0; on every row the kept list L-722 L-725 L-734 L-742 L-726 L-736 L-751 L-702,
  nothing tried.
- THE BOARDS WERE NEVER OPENED BEFORE: the runner built their stage inputs itself in its first minute
  (`tools/make_benchmark.py --holdout`), made the judge inputs of each board from its human original (both made, no
  findings, 93.2 s), judged the four human originals, then ran the four rows, two side by side.
- NOTHING RAN BESIDE IT: no job of any chat stood in the swarm's list at 19:21 (before the start) nor at 20:13 (behind the
  end); the swarm tool's start gate was ON by the run's label from 19:22:11 to 20:13:25. RAM free at the start: 5.3 GB.

## The boards as the runner read them (its first lines)

```
holdout_sensor_board.route         tier 2 connections  149 filled-open  101 inherent {}  5s
holdout_sensor_board.place         tier 2 connections  149 filled-open  133 inherent {} movable 43 6s
holdout_tinytapeout_rp2040.route   tier 3 connections  499 filled-open  352 inherent {'courtyards_overlap': 8, 'copper_edge_clearance': 40}  22s
holdout_tinytapeout_rp2040.place   tier 3 connections  499 filled-open  442 inherent {'courtyards_overlap': 7, 'copper_edge_clearance': 21} movable 273 22s
```

The limits: 1800 s (route) and 3600 s (place + route) for the tier-2 board, 3600 s and 7200 s for the tier-3 board. No row
was ended at its limit.

## The four human originals, judged by the same judge (the runner's lines)

```
  holdout_sensor_board.route         scored with check.json   score 93.856  routed 100.0 %  unconnected 0  DRC 0  vias 104  eng 69.28
  holdout_sensor_board.place         scored with check.json   score 93.856  routed 100.0 %  unconnected 0  DRC 0  vias 104  eng 69.28
  holdout_tinytapeout_rp2040.route   scored with check.json   score 80.618  routed 99.8 %  unconnected 1  DRC 75  vias 405  eng 81.89
  holdout_tinytapeout_rp2040.place   scored with check.json   score 80.577  routed 99.8 %  unconnected 1  DRC 95  vias 405  eng 81.89
```

## The four rows, as the runner prints them, in the order they ended

```
  holdout_sensor_board.place         score  90.487  routed 97.32 %  DRC 0  vias 161  626.0 s
  holdout_sensor_board.route         score  91.154  routed 100.0 %  DRC 0  vias 204  1001.2 s
  holdout_tinytapeout_rp2040.place   NO SCORE (exit 5)
  holdout_tinytapeout_rp2040.route   score  81.145  routed 85.57 %  DRC 0  vias 302  2051.2 s
total 65.697 over 4 rows (3 scored); stages {'route': 86.149, 'place': 45.243}; human 89.443
```

HOW THE RUNNER COUNTS THE ROW WITHOUT A SCORE: as 0.0 in the total and in its stage. Its total 65.697 is
(90.487 + 91.154 + 81.145 + 0) / 4; its `route` 86.149 is (91.154 + 81.145) / 2; its `place` 45.243 is (90.487 + 0) / 2.
Its `human 89.443` is the mean of the human originals of the THREE SCORED rows only. MY OWN SUMS, from the same numbers:
the three scored rows have a mean of 87.595 against 89.443 for their human originals; the four human
originals together have 87.227.

## The rows one by one (the marker's fields)

- **holdout_sensor_board.route** - score 91.154; routed 100.0 %; placed 100.0 %; unconnected 0; DRC errors 0; vias 204; engineering 67.73; critical 9/9; 1001.2 s of 1800. The human original:
  score 93.856; routed 100.0 %; DRC errors 0; vias 104; engineering 69.28. On this row the second router (L-702, kept) acted: `best` ran on the same
  input for 835 s of its 1537 s; its board - kicadroutingtools' - has 0 open and 204 vias where the own router's board has 2
  and 285, and the run's own judge accepted it (run.json `second_router`).
- **holdout_sensor_board.place** (place + route) - score 90.487; routed 97.32 %; placed 100.0 %; unconnected 4; DRC errors 0; vias 161; engineering 68.17; critical 9/9; 626.0 s of 3600. The human original:
  score 93.856; routed 100.0 %; DRC errors 0; vias 104; engineering 69.28.
- **holdout_tinytapeout_rp2040.route** - score 81.145; routed 85.57 %; placed 100.0 %; unconnected 72; DRC errors 0; vias 302; engineering 66.59; critical 34/59; 2051.2 s of 3600. The human original:
  score 80.618; routed 99.8 %; DRC errors 75; vias 405; engineering 81.89.
- **holdout_tinytapeout_rp2040.place** (place + route) - NO RESULT. The marker's row: score 0.0, invalid ['no result'],
  missing true, every other field empty. `pcbx all` ended after 3.3 s with exit code 5 (row.json: exit_code 5, 7.5 s of
  7200, scored false, no board). The engine's own lines:

  ```
  draw a closed board outline on Edge.Cuts first
  Edge.Cuts: the outline on Edge.Cuts does not close: it is open between (80.1300, 53.9000) and (89.3700, 53.9000) mm, a gap of 9.2400 mm; 9 drawings of footprints on Edge.Cuts move with their parts and are not asked. Nothing was placed, no result board is written
  exit code 5: no closed board outline on Edge.Cuts: nothing was placed, no result board (see `no_outline` in run.json)
  ```

  run.json `no_outline`: found 'not_closed', items 11, loops 0, gap 9.24 mm. It is the stop the owner ordered on 2026-12-06
  11:16 (B-372, in the tree since 14:41 of that day), acting on a holdout board. The row stays as it came out (D-446). Its
  human original: score 80.577; routed 99.8 %; DRC errors 95; vias 405.

## What these numbers do not say

1. The row without a score is a board the engine refused to place, not a board it placed badly: the runner's total of 65.697
   holds a zero for it.
2. Nobody opened that board to see whether the nine footprint drawings close its outline as KiCad reads it. The engine's
   line is all that is known of it.
3. Each row ran once. No row was repeated: nothing says how far a row moves between two runs on these boards.
4. The rows ran two side by side on a PC that ran nothing else of the swarm; the benchmark's own 39 rows were last measured
   as a whole three side by side (K-504).
5. On holdout_tinytapeout_rp2040.route the engine's board scores above the human original (81.145 against 80.618) with
   85.57 % of the connections routed and 72 open: the human original has 75 DRC errors by this judge, the engine's board none.

## The files (sha256, first twelve)

- `bench/results/holdout_final.json` a01003bb086e - the marker: started, the release's words, the four rows.
- `results/holdout/runs/final/summary.json` 01d8ff34431c; `results/holdout/runs/final/run.json` acd7aea28d79.
- per row, `results/holdout/runs/final/<row>/`: holdout_sensor_board.route - row.json 0f19d4daccee; score.json b39317e4a667; out/run.json ded327cff973; out/check.json 71558f9018d9;
  holdout_sensor_board.place - row.json 12ed14ab4b22; score.json 9988525b9047; out/run.json 5b8961a60015; out/check.json 8ad9f205edd0;
  holdout_tinytapeout_rp2040.route - row.json 68babd4b77b2; score.json ab8337d90e81; out/run.json d5c716a4a3c2; out/check.json 98ce0bd1805c;
  holdout_tinytapeout_rp2040.place - row.json 11eff84cd3cc; score.json - (not written); out/run.json a80002a0e181; out/check.json - (not written).
- the human originals' scores: `results/holdout/baseline/<row>/score.json`.
- the runner's own lines: `tmp/checker-b/k701_run.log` 23c3b999dd8f.

## Three sentences for README's section 'How good it is'

The holdout - two boards that no part of pcbx was ever tuned on, run once at the end (K-701, 2026-12-06): three of its four
rows have a score - holdout_sensor_board 91.2 (route) and 90.5 (place + route) against 93.9 for the human layout, and
holdout_tinytapeout_rp2040 81.1 (route, 85.6 % of the connections routed, no DRC error) against 80.6 for the human layout
(which has 75 DRC errors by the same judge). The fourth row, place + route of holdout_tinytapeout_rp2040, has NO RESULT:
`pcbx all` stopped after three seconds with "draw a closed board outline on Edge.Cuts first" - the board's own drawings on
Edge.Cuts leave a gap of 9.24 mm and drawings that belong to footprints are not counted. The runner's total over the four
rows is therefore 65.7, with a zero for that row; the three scored rows have 87.6 against 89.4 for their human layouts.
