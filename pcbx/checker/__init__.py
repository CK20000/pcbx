"""
pcbx.checker - the judge of pcbx (written by the CHECKER; the engine never grades itself with its own code).

    pcbx.checker.drc.run(board_path, parity=True, refill=True, work_dir=None) -> dict     KiCad's own DRC after a fill
    pcbx.checker.regress.compare_opens(before, after) -> dict                              open connections PER NET
    pcbx.checker.regress.compare_errors(before, after) -> dict                             DRC errors PER TYPE
    pcbx.checker.regress.compare_regions(before_check, after_check, declared=()) -> dict   supply regions (HR-SI-08)
    pcbx.checker.run(board_path, classes, currents, out_dir, reference=None, layer_plan=None) -> dict   check.json
    pcbx.checker.gate(before_board, after_board, classes, currents, new_items, moved_parts=(), profile=None,
                      declared_regions=()) -> dict                                         the hard-rule gate
    pcbx.checker.cli_check(args) -> exit code                                              `python -m pcbx check`

Signatures and file formats: swarm/INTERFACES.md sections 4, 5.8 and 6. Definitions of the checks: ACCEPTANCE.md
section 6 (frozen). The limits are read from the frozen knowledge snapshot bench/frozen/knowledge_snapshot/, so a
later change of knowledge/ does not change the judge.

Rules of this package:
  * it imports the foundation modules only (pcbx.board, pcbx.geom, pcbx.kicad, pcbx.designrules, pcbx.project,
    pcbx.sexpr, pcbx.kfile, pcbx.knowledge, pcbx.holdout, pcbx.twin) and bench/reference_calc.py - never
    pcbx.route, pcbx.place or pcbx.rules (pcbx.escape only for the diagnostic check E21);
  * KiCad's DRC, after KiCad's own zone fill, is part of every verdict;
  * nothing is ever written beside the board that is checked: KiCad works on copies in a scratch folder.

Exit codes of `pcbx check` (CASE-004: a failed check is a result, not a crash):
    0  the checker ran and every check passed
    1  the checker ran and at least one check failed (check.json says which)
    2  the checker could not run (no such file, not a board, KiCad not found): one line on stderr, no traceback
"""
from __future__ import annotations

__version__ = "0.1.0"

EXIT_PASS = 0            # ran, every check passed
EXIT_FAIL = 1            # ran, at least one check failed - a result
EXIT_CANNOT_RUN = 2      # could not run - not a result


class CheckerError(RuntimeError):
    """The checker could not run on this input (exit code 2). The message is one line for the user."""


from . import drc, regress          # noqa: E402  (after CheckerError: both modules use it)
from . import gate, run             # noqa: E402  callable modules: pcbx.checker.run(...) and pcbx.checker.gate(...)
#                                     are the functions of INTERFACES section 4 (see the end of each module)


def cli_check(args=None) -> int:
    """`python -m pcbx check ...`: `args` is the argument list after the word `check` (or an argparse.Namespace
    with the attributes target, out, classes, currents, reference, before, escape). Returns the exit code
    0 / 1 / 2; never raises for a bad input."""
    return run.cli_check(args)
