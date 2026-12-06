"""
pcbx.checker.batch - the judge over MANY boards or rows (CHECKER-B; swarm/INTERFACES.md section 0.1).

Judging ONE board is `pcbx.checker` (CHECKER-V): the checks, `check.json`, the gate. This package only reads what
the judge and the frozen scoring script wrote for many rows and turns it into the tables and reports of the
benchmark; the runs themselves are made by `bench/run_benchmark.py`.

    pcbx.checker.batch.report.load_baseline(baseline_dir, rows) -> entries        score.json + check.json per row
    pcbx.checker.batch.report.baseline_report(entries, ...) -> markdown           results/baseline/REPORT.md
    pcbx.checker.batch.report.run_table(summary, ...) -> markdown                 one run beside the human reference
    pcbx.checker.batch.report.backend_table({name: summary}, ...) -> markdown     the same rows per routing backend
    pcbx.checker.batch.other.other_boards() -> [...]                              boards of the owner that are in no row
    pcbx.checker.batch.weakness.write(run_dir, ...)                               where a run loses its score
    pcbx.checker.batch.rules_data.board_data(board_id, board, work_dir, ...)      the data of phase 1 for one board
    pcbx.checker.batch.rules_data.merge(records, meta) / markdown(data)           results/phase1_rules_data.*
    python -m pcbx.checker.batch baseline-report | other-boards | run-table | backend-table | weakness |
                                 external-table | rules-data-board | rules-data-report              (see __main__.py)

Rules of this package:
  * it computes no score and no check of its own: every number comes from a `score.json` (bench/score.py, frozen),
    a `check.json` (pcbx check) or KiCad's report; a number that is missing is shown as missing, never filled in;
  * it never looks into the holdout folders;
  * it writes only where it is told to (results/, the area of CHECKER-B).
"""
from __future__ import annotations

__all__ = ["report", "other", "weakness", "rules_data"]
