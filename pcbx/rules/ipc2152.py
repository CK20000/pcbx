"""
pcbx.rules.ipc2152 - conductor width and via count for a current (IPC-2152).

    width_mm(current_a, dt_k, t_cu_um, board_mm=1.6, plane_area_in2=None, plane_dist_mm=None, mode="revised") -> dict
    via_current_a(drill_mm, plating_um=18.0, dt_k=10.0) -> float        via_count(current_a, drill_mm, ...) -> int
    via(current_a, drill_mm, plating_um=18.0, dt_k=10.0) -> dict        the same with inputs and formula
    current_for_width_a(width_mm, dt_k, t_cu_um, ...) -> float          what a given width carries (the inverse)

The model (knowledge/preferences.yaml, section ipc2152; every result carries its inputs and the formula):

    A [mil2] = (117.555 * dT**-0.913 + 1.15) * I**(0.84 * dT**-0.108 + 1.159)      fit of the universal chart, Fig. 5-2
    width    = A / t_cu                                                              t_cu from the board's stack-up
    revised: the chart is read at dT_eff = dT / (m_cu * m_board * m_plane_area * m_plane_dist)
        m_cu          3 oz and heavier 1.0 ; 2 oz -0.0185 ln(I) + 0.9861 ; 1 oz and lighter -0.0318 ln(I) + 0.9128
        m_board       25.959 * h_mil**-0.7666                (1.0 at 70 mil)
        m_plane_area  no plane 1.0 ; plane >= 40 in2 0.89 ; >= 20 in2 0.94 ; smaller 1.0
        m_plane_dist  no plane or more than 125 mil away 1.0 ; else 0.0031 * d_mil + 0.4054
    via: barrel cross-section pi * (d_drill + t_plating) * t_plating carries the current whose chart area equals
         it at dT (no correction factors); count = ceil(I / I_via), at least 1.

Sources: L. Rozenblat, "PCB Trace Width Calculator and Equations", https://www.smps.us/pcb-calculator.html and
pcbtrace.js (coefficients after J. Olson's reading of IPC-2152 Fig. 5-2 and appendix A; example 10 A, 20 K ->
513.1 mil2); IPC-2152 (2009). The fit is valid up to 30 A and for 2 K <= dT_eff <= 100 K: outside it the result
is flagged `extrapolated` and has to be reported as ASSUMED. The same chart serves inner and outer conductors;
the difference comes from the copper thickness of the layer and its distance to a plane.

The judge's reference for these numbers is bench/reference_calc.py (frozen); this module is the engine's own
implementation and is compared with it in pcbx/tests/test_rules_math.py (widths within 5 %, via counts exactly).
"""
from __future__ import annotations

import math
from typing import Optional

MIL_PER_MM = 1.0 / 0.0254
MM2_PER_MIL2 = 0.0254 ** 2
CURRENT_MAX_A = 30.0
DT_EFF_RANGE_K = (2.0, 100.0)
DEFAULT_DT_K = 10.0
DEFAULT_PLATING_UM = 18.0          # JLCPCB average hole copper (preferences.yaml ipc2152.via.plating_um)
FORMULA_AREA = "A[mil2] = (117.555*dT^-0.913 + 1.15) * I^(0.84*dT^-0.108 + 1.159); width = A / t_cu"
FORMULA_REVISED = "dT_eff = dT / (m_cu * m_board * m_plane_area * m_plane_dist)"
FORMULA_VIA = "A_barrel = pi*(d_drill + t_plating)*t_plating; I_via = (A_barrel[mil2] / K1)^(1/K2) at dT; count = ceil(I / I_via)"
SOURCE = "IPC-2152 Fig. 5-2 curve fit and correction factors (smps.us/pcb-calculator.html; knowledge/preferences.yaml ipc2152)"


def _k(dt_k: float):
    return 117.555 * dt_k ** -0.913 + 1.15, 0.84 * dt_k ** -0.108 + 1.159


def area_mil2(current_a: float, dt_k: float) -> float:
    """Chart cross-section in square mil for a current (A rms) and a temperature rise (K)."""
    k1, k2 = _k(dt_k)
    return k1 * current_a ** k2


def copper_weight(t_cu_um: float) -> str:
    """'1oz' (and lighter), '2oz' or '3oz' (and heavier): which m_cu line applies."""
    if t_cu_um >= 87.5:
        return "3oz"
    if t_cu_um >= 52.5:
        return "2oz"
    return "1oz"


def modifiers(current_a: float, t_cu_um: float, board_mm: float = 1.6, plane_area_in2: Optional[float] = None,
              plane_dist_mm: Optional[float] = None) -> dict:
    """The four correction factors and their product. No plane = `plane_dist_mm` None."""
    weight = copper_weight(t_cu_um)
    if weight == "3oz":
        m_cu = 1.0
    elif weight == "2oz":
        m_cu = -0.0185 * math.log(current_a) + 0.9861
    else:
        m_cu = -0.0318 * math.log(current_a) + 0.9128
    m_board = 25.959 * (board_mm * MIL_PER_MM) ** -0.7666
    m_area = m_dist = 1.0
    if plane_dist_mm is not None:
        area = plane_area_in2 or 0.0
        m_area = 0.89 if area >= 40.0 else 0.94 if area >= 20.0 else 1.0
        d_mil = plane_dist_mm * MIL_PER_MM
        m_dist = 1.0 if d_mil > 125.0 else 0.0031 * d_mil + 0.4054
    return {"m_cu": m_cu, "m_board": m_board, "m_plane_area": m_area, "m_plane_dist": m_dist,
            "product": m_cu * m_board * m_area * m_dist, "copper_weight": weight}


def width_mm(current_a: float, dt_k: float, t_cu_um: float, board_mm: float = 1.6,
             plane_area_in2: Optional[float] = None, plane_dist_mm: Optional[float] = None,
             mode: str = "revised") -> dict:
    """Track width for a current.

    current_a  A rms            dt_k  allowed temperature rise, K          t_cu_um  copper thickness of the layer
    board_mm   board thickness  plane_area_in2 / plane_dist_mm  nearest plane (None = no plane)
    mode       'revised' reads the chart at dT_eff (correction factors applied); 'universal' at dT itself.

    -> {"width_mm", "area_mil2", "area_mm2", "dt_eff_k", "mode", "extrapolated", "m_cu", "m_board",
        "m_plane_area", "m_plane_dist", "product", "copper_weight", "inputs": {...}, "formula", "source"}
    """
    if mode not in ("revised", "universal"):
        raise ValueError(f"mode must be 'revised' or 'universal', not {mode!r}")
    if not current_a > 0.0:
        raise ValueError(f"current must be above 0 A, not {current_a!r}")
    if not dt_k > 0.0 or not t_cu_um > 0.0 or not board_mm > 0.0:
        raise ValueError("temperature rise, copper thickness and board thickness must be above 0")
    factors = modifiers(current_a, t_cu_um, board_mm, plane_area_in2, plane_dist_mm)
    dt_eff = dt_k if mode == "universal" else dt_k / factors["product"]
    area = area_mil2(current_a, dt_eff)
    area_mm2 = area * MM2_PER_MIL2
    width = area_mm2 / (t_cu_um / 1000.0)
    extrapolated = current_a > CURRENT_MAX_A or not (DT_EFF_RANGE_K[0] <= dt_eff <= DT_EFF_RANGE_K[1])
    return {"width_mm": width, "area_mil2": area, "area_mm2": area_mm2, "dt_eff_k": dt_eff, "mode": mode,
            "extrapolated": extrapolated, **factors,
            "inputs": {"current_a": current_a, "dt_k": dt_k, "t_cu_um": t_cu_um, "board_mm": board_mm,
                       "plane_area_in2": plane_area_in2, "plane_dist_mm": plane_dist_mm, "mode": mode},
            "formula": FORMULA_AREA + ("" if mode == "universal" else "; " + FORMULA_REVISED),
            "source": SOURCE}


def current_for_width_a(width: float, dt_k: float, t_cu_um: float, board_mm: float = 1.6,
                        plane_area_in2: Optional[float] = None, plane_dist_mm: Optional[float] = None,
                        mode: str = "revised") -> float:
    """The current (A) a track of this width carries at the temperature rise: the inverse of width_mm.
    (In 'revised' mode m_cu depends on the current, so the inverse is found by bisection, to 1e-6 A.)"""
    if width <= 0.0:
        return 0.0
    low, high = 1e-6, 1.0
    while width_mm(high, dt_k, t_cu_um, board_mm, plane_area_in2, plane_dist_mm, mode)["width_mm"] < width:
        high *= 2.0
        if high > 1e5:
            return high
    for _ in range(80):
        middle = 0.5 * (low + high)
        if width_mm(middle, dt_k, t_cu_um, board_mm, plane_area_in2, plane_dist_mm, mode)["width_mm"] < width:
            low = middle
        else:
            high = middle
        if high - low < 1e-7:
            break
    return 0.5 * (low + high)


def barrel_area_mm2(drill_mm: float, plating_um: float = DEFAULT_PLATING_UM) -> float:
    """Copper cross-section of a plated hole: pi * (d_drill + t_plating) * t_plating."""
    t = plating_um / 1000.0
    return math.pi * (drill_mm + t) * t


def via_current_a(drill_mm: float, plating_um: float = DEFAULT_PLATING_UM, dt_k: float = DEFAULT_DT_K) -> float:
    """The current one via carries at the temperature rise (chart area = barrel area, no correction factors)."""
    k1, k2 = _k(dt_k)
    return (barrel_area_mm2(drill_mm, plating_um) / MM2_PER_MIL2 / k1) ** (1.0 / k2)


def via_count(current_a: float, drill_mm: float, plating_um: float = DEFAULT_PLATING_UM,
              dt_k: float = DEFAULT_DT_K) -> int:
    """Vias a layer change of this current needs: ceil(I / I_via), at least 1."""
    per_via = via_current_a(drill_mm, plating_um, dt_k)
    return max(1, int(math.ceil(current_a / per_via - 1e-9)))


def via(current_a: float, drill_mm: float, plating_um: float = DEFAULT_PLATING_UM,
        dt_k: float = DEFAULT_DT_K) -> dict:
    """Via count with everything that went into it."""
    per_via = via_current_a(drill_mm, plating_um, dt_k)
    return {"count": via_count(current_a, drill_mm, plating_um, dt_k), "amps_per_via": per_via,
            "barrel_area_mm2": barrel_area_mm2(drill_mm, plating_um),
            "inputs": {"current_a": current_a, "drill_mm": drill_mm, "plating_um": plating_um, "dt_k": dt_k},
            "formula": FORMULA_VIA, "source": SOURCE}
