"""
pcbx.rules.spacing - minimum conductor spacing by voltage (IPC-2221B Table 6-1).

    spacing_mm(volts, kind="outer_masked") -> mm          kind: 'inner' (B1) | 'outer_bare' (B2) | 'outer_masked' (B4)
    explain(volts, kind="outer_masked") -> dict           the same with the table row, the column and the source

`volts` is the voltage between the two conductors (DC or AC peak). The table is data: knowledge/preferences.yaml,
section spacing (table_mm, above_500_per_volt_mm, column_default). Up to 500 V the value of the first row whose
limit is not below the voltage applies; above 500 V the 500 V value plus the per-volt increment.

This is the electrical minimum of the standard, not a safety clearance: mains or anything above about 50 V falls
under the product's safety standard (creepage). pcbx reports that and claims no compliance. The rules engine
never goes below the manufacturing profile's minimum clearance (`never_below`), whatever this table allows.
The judge's reference is bench/reference_calc.py (values must be equal).
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

COLUMN_NAMES = ("B1 internal conductors", "B2 external conductors, uncoated, sea level to 3050 m",
                "B4 external conductors with permanent polymer coating (solder mask)")
SOURCE = "IPC-2221B Table 6-1 (knowledge/preferences.yaml spacing)"
# the table as it stands in the knowledge base on 2026-12-01; used only when the knowledge base cannot be read
_FALLBACK_TABLE = [(15, (0.05, 0.10, 0.05)), (30, (0.05, 0.10, 0.05)), (50, (0.10, 0.60, 0.13)),
                   (100, (0.10, 0.60, 0.13)), (150, (0.20, 0.60, 0.40)), (170, (0.20, 1.25, 0.40)),
                   (250, (0.20, 1.25, 0.40)), (300, (0.20, 1.25, 0.40)), (500, (0.25, 2.50, 0.80))]
_FALLBACK_PER_VOLT = (0.0025, 0.005, 0.00305)
_FALLBACK_COLUMNS = {"inner": 0, "outer_masked": 2, "outer_bare": 1}
_cache: Optional[Tuple[List[Tuple[float, Tuple[float, ...]]], Tuple[float, ...], Dict[str, int]]] = None


def _data():
    """(rows [(volts_max, (B1, B2, B4))], per-volt increments above 500 V, column of each kind)."""
    global _cache
    if _cache is None:
        try:
            from .. import knowledge
            section = knowledge.load().pref["spacing"]
            rows = sorted((float(limit), tuple(float(v) for v in values)) for limit, values in section["table_mm"].items())
            per_volt = tuple(float(v) for v in section["above_500_per_volt_mm"])
            columns = {str(kind): int(column) for kind, column in section["column_default"].items()}
            _cache = (rows, per_volt, columns)
        except Exception:                     # the tool still computes when the knowledge folder is missing
            _cache = (list(_FALLBACK_TABLE), _FALLBACK_PER_VOLT, dict(_FALLBACK_COLUMNS))
    return _cache


def spacing_mm(volts: float, kind: str = "outer_masked") -> float:
    """Minimum spacing in mm for the voltage between two conductors."""
    rows, per_volt, columns = _data()
    if kind not in columns:
        raise ValueError(f"kind must be one of {sorted(columns)}, not {kind!r}")
    column = columns[kind]
    volts = abs(float(volts))
    for limit, values in rows:
        if volts <= limit:
            return values[column]
    top_limit, top_values = rows[-1]
    return top_values[column] + (volts - top_limit) * per_volt[column]


def explain(volts: float, kind: str = "outer_masked") -> dict:
    """The spacing with what it was read from: {"mm", "row_volts_max", "column", "inputs", "formula", "source", "note"}."""
    rows, per_volt, columns = _data()
    value = spacing_mm(volts, kind)
    column = columns[kind]
    magnitude = abs(float(volts))
    row = next((limit for limit, _values in rows if magnitude <= limit), None)
    if row is None:
        formula = (f"above {rows[-1][0]:g} V: {rows[-1][1][column]} mm + (V - {rows[-1][0]:g}) x {per_volt[column]} mm/V")
    else:
        formula = f"table row 'up to {row:g} V', column {COLUMN_NAMES[column].split()[0]}"
    note = ""
    if magnitude > 50.0:
        note = ("above about 50 V the product's safety standard (creepage and clearance) applies as well; "
                "this value is the electrical minimum of IPC-2221B only")
    return {"mm": value, "row_volts_max": row, "column": COLUMN_NAMES[column],
            "inputs": {"volts": volts, "kind": kind}, "formula": formula, "source": SOURCE, "note": note}
