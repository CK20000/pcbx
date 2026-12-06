"""
bench/reference_calc.py - the hand calculations of ACCEPTANCE.md, as code.  FROZEN (hash in bench/FROZEN.json).

This is the reference the rules engine of pcbx is checked against (stage "rules": widths within 5 %). It is a
plain transcription of the formulas in knowledge/preferences.yaml (sections ipc2152, impedance, spacing) and of
hard rule HR-PWR-05, with their sources:

  * IPC-2152 universal chart, curve fit and correction factors: L. Rozenblat, "PCB Trace Width Calculator and
    Equations", https://www.smps.us/pcb-calculator.html and https://www.smps.us/pcbtrace.js (read 2026-12-01;
    coefficients after J. Olson's reading of IPC-2152 Fig. 5-2 and appendix A). Example of the source:
    10 A, 20 K -> 513.1 mil2 (the chart itself: 500).
  * IPC-2141A surface microstrip, stripline and edge-coupled pair formulas; the owner's USB calculation
    (sources/FC/H743_FC/LAYOUT_NOTES.md:79) gives 90.00 ohm with them.
  * IPC-2221B Table 6-1 conductor spacing.
  * Solder as a second sheet: sources/simulation/PCB_REPORT.md:71.

    python bench/reference_calc.py          prints the reference cases of ACCEPTANCE.md section 8
Standard library only. Nothing here may be changed after the freeze.
"""
from __future__ import annotations

import math
from typing import Optional

MIL2_TO_MM2 = 0.0254 ** 2
MM_TO_MIL = 1.0 / 0.0254
RHO_CU = 1.72e-8          # ohm m, copper at 20 C   (sources/simulation/PCB_REPORT.md:71)
RHO_SOLDER = 1.32e-7      # ohm m, SAC305           (same line)


# --------------------------------------------------------------------------------------------- IPC-2152
def ipc2152_area_mil2(current_a: float, dt_k: float) -> float:
    """Cross-section (mil2) for a current (A rms) and a temperature rise (K): fit of the universal chart."""
    return (117.555 * dt_k ** -0.913 + 1.15) * current_a ** (0.84 * dt_k ** -0.108 + 1.159)


def copper_class(t_cu_um: float) -> str:
    if t_cu_um >= 87.5:
        return "3oz"
    if t_cu_um >= 52.5:
        return "2oz"
    return "1oz"


def ipc2152_modifiers(current_a: float, t_cu_um: float, board_mm: float, plane_area_in2: Optional[float],
                      plane_dist_mm: Optional[float]) -> dict:
    """The four correction factors (ratio of the real to the chart temperature rise)."""
    weight = copper_class(t_cu_um)
    if weight == "3oz":
        m_cu = 1.0
    elif weight == "2oz":
        m_cu = -0.0185 * math.log(current_a) + 0.9861
    else:
        m_cu = -0.0318 * math.log(current_a) + 0.9128
    m_board = 25.959 * (board_mm * MM_TO_MIL) ** -0.7666
    m_area, m_dist = 1.0, 1.0
    if plane_dist_mm is not None:
        area = plane_area_in2 or 0.0
        m_area = 0.89 if area >= 40.0 else (0.94 if area >= 20.0 else 1.0)
        d_mil = plane_dist_mm * MM_TO_MIL
        m_dist = 1.0 if d_mil > 125.0 else 0.0031 * d_mil + 0.4054
    return {"m_cu": m_cu, "m_board": m_board, "m_plane_area": m_area, "m_plane_dist": m_dist,
            "product": m_cu * m_board * m_area * m_dist}


def ipc2152_width_mm(current_a: float, dt_k: float, t_cu_um: float, board_mm: float = 1.6,
                     plane_area_in2: Optional[float] = None, plane_dist_mm: Optional[float] = None,
                     mode: str = "revised") -> dict:
    """Track width (mm) for a current. mode 'universal': the chart at dt_k; 'revised': the chart at
    dt_k / (product of the correction factors). Returns every intermediate value."""
    modifiers = ipc2152_modifiers(current_a, t_cu_um, board_mm, plane_area_in2, plane_dist_mm)
    dt_eff = dt_k if mode == "universal" else dt_k / modifiers["product"]
    area_mil2 = ipc2152_area_mil2(current_a, dt_eff)
    area_mm2 = area_mil2 * MIL2_TO_MM2
    width = area_mm2 / (t_cu_um / 1000.0)
    extrapolated = current_a > 30.0 or not (2.0 <= dt_eff <= 100.0)
    return {"width_mm": width, "area_mil2": area_mil2, "area_mm2": area_mm2, "dt_eff_k": dt_eff,
            "mode": mode, "extrapolated": extrapolated, **modifiers}


def via_barrel_area_mm2(drill_mm: float, plating_um: float = 18.0) -> float:
    t = plating_um / 1000.0
    return math.pi * (drill_mm + t) * t


def via_current_a(drill_mm: float, plating_um: float = 18.0, dt_k: float = 10.0) -> float:
    """The current whose chart area equals the barrel cross-section (no correction factors)."""
    area_mil2 = via_barrel_area_mm2(drill_mm, plating_um) / MIL2_TO_MM2
    k1 = 117.555 * dt_k ** -0.913 + 1.15
    k2 = 0.84 * dt_k ** -0.108 + 1.159
    return (area_mil2 / k1) ** (1.0 / k2)


def via_count(current_a: float, drill_mm: float, plating_um: float = 18.0, dt_k: float = 10.0) -> int:
    return max(1, int(math.ceil(current_a / via_current_a(drill_mm, plating_um, dt_k) - 1e-9)))


# --------------------------------------------------------------------------------------------- IPC-2141
def microstrip_z0(w: float, h: float, t: float, er: float) -> float:
    return 87.0 / math.sqrt(er + 1.41) * math.log(5.98 * h / (0.8 * w + t))


def microstrip_zdiff(w: float, s: float, h: float, t: float, er: float) -> float:
    return 2.0 * microstrip_z0(w, h, t, er) * (1.0 - 0.48 * math.exp(-0.96 * s / h))


def stripline_z0(w: float, b: float, t: float, er: float) -> float:
    return 60.0 / math.sqrt(er) * math.log(1.9 * b / (0.8 * w + t))


def stripline_zdiff(w: float, s: float, b: float, t: float, er: float) -> float:
    return 2.0 * stripline_z0(w, b, t, er) * (1.0 - 0.347 * math.exp(-2.9 * s / b))


# --------------------------------------------------------------------------------------------- IPC-2221B Table 6-1
SPACING_TABLE = [(15, 0.05, 0.10, 0.05), (30, 0.05, 0.10, 0.05), (50, 0.10, 0.60, 0.13), (100, 0.10, 0.60, 0.13),
                 (150, 0.20, 0.60, 0.40), (170, 0.20, 1.25, 0.40), (250, 0.20, 1.25, 0.40), (300, 0.20, 1.25, 0.40),
                 (500, 0.25, 2.50, 0.80)]
SPACING_PER_VOLT_ABOVE_500 = (0.0025, 0.005, 0.00305)
SPACING_COLUMN = {"inner": 0, "outer_bare": 1, "outer_masked": 2}          # B1, B2, B4


def spacing_mm(volts: float, kind: str = "outer_masked") -> float:
    column = SPACING_COLUMN[kind]
    for limit, *values in SPACING_TABLE:
        if volts <= limit:
            return values[column]
    return SPACING_TABLE[-1][1 + column] + (volts - 500.0) * SPACING_PER_VOLT_ABOVE_500[column]


# --------------------------------------------------------------------------------------------- solder on open mask
def sheet_conductance_s(t_cu_um: float, t_solder_mm: float = 0.0) -> float:
    """Sheet conductance (siemens per square): copper and solder as two sheets in parallel (HR-PWR-05)."""
    return (t_cu_um * 1e-6) / RHO_CU + (t_solder_mm * 1e-3) / RHO_SOLDER


# --------------------------------------------------------------------------------------------- the reference cases
WIDTH_CASES = [
    # id, current A, dT K, copper um, board mm, plane area in2, plane distance mm, mode
    ("W1", 1.0, 10.0, 35.0, 1.6, None, None, "universal"),
    ("W2", 3.0, 10.0, 35.0, 1.6, None, None, "universal"),
    ("W3", 10.0, 20.0, 35.0, 1.6, None, None, "universal"),
    ("W4", 0.5, 10.0, 35.0, 1.6, None, None, "revised"),
    ("W5", 3.0, 10.0, 35.0, 1.6, 2.0, 0.2, "revised"),
    ("W6", 3.0, 20.0, 15.2, 1.6, 2.0, 0.3, "revised"),
    ("W7", 1.2, 20.0, 15.2, 1.6, 2.0, 0.1528, "revised"),
    ("W8", 20.0, 30.0, 70.0, 1.6, None, None, "universal"),
    ("W9", 35.0, 30.0, 70.0, 1.6, 6.0, 0.2, "revised"),
]
VIA_CASES = [
    # id, drill mm, plating um, dT K, current to carry A
    ("V1", 0.20, 18.0, 10.0, 3.0),
    ("V2", 0.20, 20.0, 10.0, 2.0),
    ("V3", 0.30, 18.0, 10.0, 3.0),
    ("V4", 0.40, 18.0, 20.0, 20.0),
]
IMPEDANCE_CASES = [
    # id, kind, w, s, h or b, t, er   (mm)
    ("Z1", "microstrip_zdiff", 0.30, 0.18, 0.2234, 0.035, 4.25),
    ("Z2", "microstrip_z0", 0.20, None, 0.1164, 0.035, 4.16),
    ("Z3", "stripline_z0", 0.15, None, 0.4680, 0.0152, 4.4),
    ("Z4", "microstrip_zdiff", 0.20, 0.15, 0.1164, 0.035, 4.16),
]
SPACING_CASES = [("S1", 12.0, "outer_masked"), ("S2", 25.2, "outer_masked"), ("S3", 48.0, "outer_masked"),
                 ("S4", 60.0, "inner"), ("S5", 230.0, "outer_bare"), ("S6", 400.0, "outer_masked")]


def reference_table() -> dict:
    """Every reference case with its result (what ACCEPTANCE.md section 8 prints)."""
    widths = []
    for case_id, current, dt, copper, board, area, dist, mode in WIDTH_CASES:
        result = ipc2152_width_mm(current, dt, copper, board, area, dist, mode)
        widths.append({"id": case_id, "current_a": current, "dt_k": dt, "copper_um": copper, "board_mm": board,
                       "plane_area_in2": area, "plane_dist_mm": dist, "mode": mode,
                       "area_mil2": round(result["area_mil2"], 2), "width_mm": round(result["width_mm"], 4),
                       "dt_eff_k": round(result["dt_eff_k"], 3), "product": round(result["product"], 4),
                       "extrapolated": result["extrapolated"]})
    vias = []
    for case_id, drill, plating, dt, current in VIA_CASES:
        vias.append({"id": case_id, "drill_mm": drill, "plating_um": plating, "dt_k": dt, "current_a": current,
                     "via_current_a": round(via_current_a(drill, plating, dt), 3),
                     "count": via_count(current, drill, plating, dt)})
    impedances = []
    for case_id, kind, w, s, h, t, er in IMPEDANCE_CASES:
        if kind == "microstrip_zdiff":
            value = microstrip_zdiff(w, s, h, t, er)
        elif kind == "microstrip_z0":
            value = microstrip_z0(w, h, t, er)
        elif kind == "stripline_z0":
            value = stripline_z0(w, h, t, er)
        else:
            value = stripline_zdiff(w, s, h, t, er)
        impedances.append({"id": case_id, "kind": kind, "w_mm": w, "s_mm": s, "h_mm": h, "t_mm": t, "er": er,
                           "ohm": round(value, 2)})
    spacings = [{"id": case_id, "volts": volts, "kind": kind, "mm": spacing_mm(volts, kind)}
                for case_id, volts, kind in SPACING_CASES]
    gain = lambda solder: sheet_conductance_s(35.0, solder) / sheet_conductance_s(35.0) - 1.0      # noqa: E731
    return {"widths": widths, "vias": vias, "impedances": impedances, "spacings": spacings,
            "solder_gain": {"0.1mm": round(gain(0.1), 4), "0.3mm": round(gain(0.3), 4)}}


if __name__ == "__main__":
    table = reference_table()
    print("IPC-2152 widths")
    for row in table["widths"]:
        plane = "none" if row["plane_dist_mm"] is None else f"{row['plane_area_in2']} in2 at {row['plane_dist_mm']} mm"
        print(f"  {row['id']}: {row['current_a']:5.1f} A  dT {row['dt_k']:4.0f} K  Cu {row['copper_um']:5.1f} um  "
              f"plane {plane:22s} {row['mode']:9s} factors {row['product']:.4f}  dT_eff {row['dt_eff_k']:8.3f} K  "
              f"A {row['area_mil2']:9.2f} mil2  w {row['width_mm']:8.4f} mm" + ("  (extrapolated)" if row["extrapolated"] else ""))
    print("vias")
    for row in table["vias"]:
        print(f"  {row['id']}: drill {row['drill_mm']} mm, plating {row['plating_um']} um, dT {row['dt_k']} K -> "
              f"{row['via_current_a']} A per via; {row['current_a']} A needs {row['count']}")
    print("impedance")
    for row in table["impedances"]:
        print(f"  {row['id']}: {row['kind']} w {row['w_mm']} s {row['s_mm']} h {row['h_mm']} t {row['t_mm']} er {row['er']} -> {row['ohm']} ohm")
    print("spacing")
    for row in table["spacings"]:
        print(f"  {row['id']}: {row['volts']} V {row['kind']} -> {row['mm']} mm")
    print("solder gain on 35 um copper:", table["solder_gain"])
