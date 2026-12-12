# pcbx v2.0.0 - the holdout's final evaluation (run once, 2026-12-12 04:03 to 05:25)

*The CHECKER's record, as it stands in `REPORT.md` section 4. v1's own record of its holdout boards is
`results/holdout/final_evaluation.md`; v1's marker of that run is `bench/results/holdout_final_of_v1.json`.*

The holdout is two boards that nobody of the swarm had seen: **librevna** (a vector network analyser, GPL v3, Jan Käberich)
and **bitaxe_ultra** (CERN-OHL-S v2, skot). They were drawn at random on day 0, before any other chat existed, from the nine
new open-hardware designs that were never part of v1's benchmark (`HOLDOUT.md` at the tree's root has the seed; the draw can
be repeated from that line). Until the evaluation their folders stayed outside the tree, nobody opened, listed, parsed,
plotted or ran them, and the engine itself refused their files by hash (`pcbx.holdout.guard`, 21 hashes). One touch without
information is logged there (a chat read the list of hashes by mistake on day 0, opened no board file and used nothing).

**When.** ONCE, on 2026-12-12 from 04:03 to 05:25, on the head `666c0ea` (tag `final-candidate-3`, 38 switches kept) - the engine
that ships as v2.0.0. FINAL had run on the frozen tree `51e61e0`; five switches that FINAL and the pass after it showed below
v1.0.0 on a row were un-kept before the holdout was started (section 2 names them), and nothing of the engine changed after it.
The coordinator released it in `swarm/HOLDOUT_GO.txt` (2026-12-12 00:53; a first release of 12-11 20:46 named an earlier head
and was replaced before any use). Nothing changed after the run because of it.

**How.** The two folders were copied from where they had been kept and their four rows built by the tool that builds every
row (`tools/make_benchmark.py`): the route input is the designer's placement with every track, via, teardrop and zone fill
removed; the place input has the movable parts taken off the board as well. The judge's inputs (net classes, currents, planes)
were made by the runner in its first minutes with the tree's own tool, as for the other new boards (111 s and 20 s, no problem
named); no person read or corrected them. The two boards were built as their eight sister boards of the same collection are
(group `new`): at most 1800 s for a route row and 3600 s for a place row, and KiCad's true count of open connections where
its list of 499 is full. The runner's once-only marker of v1's own holdout run (2026-12-06) still lay in the tree and was
moved aside before the start. Each row ran once, by the runner's own guarded command (it starts only on the coordinator's
file, and never a second time): the head with what v2.0.0 keeps, nothing tried, two rows at a time.
THE PC WAS NOT ALONE: a load not the swarm's stood on it (about 11 GB of 17 and about 18 % of the CPU at the start), and
from 04:48, on the owner's order to run everything side by side, seven jobs of the swarm ran beside it - the frozen judge's second reading of FINAL's boards and lanes of the test suite: beside the last 13 minutes of `holdout_librevna.place` and beside `holdout_bitaxe_ultra.place` from its fifth minute to its end. Both route rows had ended before.
The designers' own boards were judged by the same judge and stand beside the rows. **Against v1.0.0: NOT MEASURED** - the old
version did not run these two boards (one run was the rule). The runner's own figures (`results/holdout/runs/final/<row>/score.json` and `row.json`, its summary
`results/holdout/runs/final/summary.json`; the originals in `results/holdout/baseline/`):

| Row | Routed % | Open connections | DRC errors | Hard-rule breaks | Parts placed % | Score | Seconds (limit) |
|---|---|---|---|---|---|---|---|
| `holdout_librevna.route` | 58.96 | 570 of 1389 | 4 | 0 | 100 | 48.496 | 1470.4 (1800) |
| the designer's own board, read for that row | 100 | 0 of 1389 | 686 | 0 | 100 | 80.772 | - |
| `holdout_librevna.place` | 1.43 | 1379 of 1399 | 0 | 0 | 0 | 18.891 | 2990.4 (3600) |
| the designer's own board, read for that row | 100 | 0 of 1399 | 749 | 0 | 100 | 80.770 | - |
| `holdout_bitaxe_ultra.route` | 87.54 | 36 of 289 | 0 | 0 | 100 | 79.891 | 302.3 (1800) |
| the designer's own board, read for that row | 100 | 0 of 289 | 250 | 0 | 100 | 75.054 | - |
| `holdout_bitaxe_ultra.place` | 83.04 | 49 of 289 | 0 | 0 | 100 | 76.304 | 2508.4 (3600) |
| the designer's own board, read for that row | 100 | 0 of 289 | 250 | 0 | 100 | 75.054 | - |

`holdout_librevna.place`: the judge reads 0 % of its parts placed - the engine's own list names 567 entries of the placement with `place it by hand, or give the board more room` - and the routing behind it closed 20 of 1399 connections. No row ended at its time limit, and the runner names no `backend_failed`. On both librevna rows KiCad's list of open connections is full at 499 and the count is KiCad's own connectivity. The judge's two readings of the one librevna file differ (686 and 749 DRC errors); why was not looked into. The runner's total over the four rows is 55.895 (route 64.194, place 47.597); over the designers' boards 77.912.

**What the numbers do not say.**

- Two boards are two boards: no mean of anything. They say whether v2 holds on designs it was never tried on; they do not
  rank it, and whether it does better than v1.0.0 there is not known from this page.
- One run a row: no band. The floor's rows have a band from repeated runs; these have none, and a few points of a row are
  inside what a second run could move.
- A row's figure is that hour's, on that PC under that load: it compares with no stored number (D-074).
- A score above the designer's is no better board: both bitaxe_ultra rows score above it with 36 and 49 connections
  open; the designer's board loses its points on the 250 DRC errors the judge counts on it.
- WHY a row is low is NOT MEASURED here: no cause was looked for before the run, and none is claimed after it without
  its own reading - a card of the next round; whatever it finds changes no number of this page.
- The designers' own layouts are finished boards; the benchmark's numbers measure how far the tool comes from an empty
  board in its time limit, not how a person would finish it.

After the report the two boards become regression rows of the next version, as v1's two holdout boards did in v2.
