"""
pcbx.holdout - the guard round the two holdout boards (HOLDOUT.md).

The holdout boards are never looked at, tuned on or run until the final evaluation. Every loader of pcbx calls
`guard(path)`: it compares the SHA-256 of the file with the list in boards/holdout_hashes.json (hashes only - the
names are in HOLDOUT.md, which only the coordinator and CHECKER-B open) and refuses a holdout file unless the
final evaluation was started explicitly by CHECKER-B (environment variable PCBX_FINAL_HOLDOUT=1, set by
`bench/run_benchmark.py --final-holdout` and by nothing else).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import ROOT

HASH_FILE = ROOT / "boards" / "holdout_hashes.json"
_hashes = None


class HoldoutError(PermissionError):
    """A holdout board was about to be opened outside the final evaluation."""


def hashes() -> frozenset:
    """The SHA-256 of every holdout file. Where the benchmark boards are (a folder boards/ beside knowledge/) the
    list MUST be readable: without it the guard would let every file through, so it refuses instead. (A benchmark
    run executes a snapshot of pcbx: the runner copies boards/holdout_hashes.json into it.) A plain installation
    without boards/ has no holdout and no list."""
    global _hashes
    if _hashes is None:
        try:
            _hashes = frozenset(json.loads(HASH_FILE.read_text(encoding="utf-8"))["sha256"])
        except (OSError, ValueError, KeyError) as error:
            if HASH_FILE.parent.is_dir():
                raise HoldoutError(f"the list of holdout hashes cannot be read ({HASH_FILE}: {type(error).__name__}): "
                                   f"no board is opened without it") from error
            _hashes = frozenset()
    return _hashes


def is_holdout(path) -> bool:
    path = Path(path)
    if any(part in ("_holdout", "holdout") for part in path.parts):      # boards/_holdout, bench/holdout, results/holdout
        return True
    known = hashes()
    if not known or not path.is_file():
        return False
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest() in known


GO_FILE = ROOT / "swarm" / "HOLDOUT_GO.txt"       # written by the coordinator, once, for task K-701


def final_evaluation() -> bool:
    """True only in the final evaluation: the environment variable is set AND the coordinator has written
    swarm/HOLDOUT_GO.txt. (The variable alone is not enough since 2026-12-01: a test of the benchmark runner
    started the final path by accident - HOLDOUT_LOG.md.)"""
    return os.environ.get("PCBX_FINAL_HOLDOUT") == "1" and GO_FILE.is_file()


def guard(path) -> None:
    """Raise HoldoutError when `path` is a holdout file and the final evaluation is not running."""
    if final_evaluation():
        return
    if is_holdout(path):
        raise HoldoutError("this file belongs to a holdout board (HOLDOUT.md): it may be opened only in the "
                           "final evaluation, which CHECKER-B starts once at the end")
