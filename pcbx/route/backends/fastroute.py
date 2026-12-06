"""
pcbx.route.backends.fastroute - fastroute as a routing backend (BUILDER-B, task B-302).

    NAME = "fastroute"      LICENSE = "GPL-3.0-or-later"      available() -> (bool, why)
    run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path) -> dict

The program: fastroute 0.1.14 (https://github.com/parisxmas/fastroute, tag v0.1.14, GPL-3.0-or-later), a Rust port
of Freerouting (of its source of 2026-09-25, pcbx/ext/fastroute/NOTICE) with parallel passes, several starting
orders at once and a wall-clock stop. One file, `pcbx/ext/fastroute/fastroute.exe` (4.4 MB), no Java, no install.

How it is called (`fastroute --help` of that version):

    fastroute.exe -de board.dsn -do board.ses --max-time=<seconds> --report=<scratch>/fastroute_report.json
        --router.autorouter.ignore_net_classes=pcbx_skip_1,...
        --router.min_trace_width_um=<board minimum>  --router.copper_to_edge_clearance_um=<edge clearance>

  * `--max-time` makes it stop and write the best result (measured: asked for 150 s, ended after 150.1 s); the
    session file is also rewritten whenever the routing improves, so even a run that pcbx has to end leaves one.
  * It reads the DSN only. The board minima KiCad does not write into a DSN are therefore passed as options:
    the minimum track width (no neck narrower than that) and the copper-to-edge clearance, both taken from the
    rules KiCad's DRC enforces (pcbx.designrules: board setup AND custom rules, HR-TOOL-02).
  * `--parity` would make it repeat Freerouting bit for bit (slower); pcbx does not use it. The parallel passes
    make the result depend on thread timing: two runs of the same input can differ.

What comes back is judged by pcbx (`_adopt`), like every external router's result. See pcbx/ext/ROUTER_SURVEY.md.
"""
from __future__ import annotations

from typing import List, Tuple

from ... import kicad
from . import _common, _dsnflow

NAME = "fastroute"
LICENSE = "GPL-3.0-or-later"
VERSION = "0.1.14"
FOLDER = _common.EXT / "fastroute"
PROGRAM = FOLDER / "fastroute.exe"

DEFAULTS = dict(_dsnflow.DEFAULTS, **{
    "board_minima": True,         # pass the minimum track width and the edge clearance of the rules in force
    "max_passes": None,           # -mp (None: fastroute's own stop rules)
    "optimizer": True,            # --router.optimizer.enabled
    "multi_start": None,          # --multi-start=N (None: fastroute's default 4)
    "threads": 3,                 # --router.autorouter.max_threads / --router.optimizer.max_threads; 3 as measured
                                  # in the benchmark of the backends (K-300); None = fastroute's own choice
    "fanout": True,               # --router.fanout.enabled
    "via_costs": None,            # --router.scoring.via_costs
})


def available() -> Tuple[bool, str]:
    if not PROGRAM.is_file() or PROGRAM.stat().st_size < 100_000:
        return False, f"no fastroute in {FOLDER} (expected {PROGRAM.name}; see pcbx/ext/LICENSES.md for the download)"
    try:
        found = kicad.find()
    except kicad.KiCadError as error:
        return False, f"KiCad is needed for the Specctra export: {error}"
    if found.python is None:
        return False, f"{found} has no Python beside kicad-cli: the Specctra export needs it"
    return True, f"fastroute {VERSION}; DSN through KiCad {found.version}"


def _board_minima(board_copy) -> dict:
    """{"min_track_width", "edge_clearance"} in mm from the rules KiCad's DRC enforces; {} when unreadable."""
    try:
        from ...project import Project
        limits = Project.open(board_copy).rules().board
        return {key: float(limits[key]) for key in ("min_track_width", "edge_clearance")
                if limits.get(key) is not None}
    except Exception:
        return {}


def _command(context: dict) -> List[str]:
    settings = context["settings"]
    arguments = [str(PROGRAM), "-de", str(context["dsn"]), "-do", str(context["ses"]),
                 f"--max-time={max(1, int(context['budget_s']))}", f"--report={context['report']}"]
    if context["ignore_classes"]:
        arguments.append("--router.autorouter.ignore_net_classes=" + ",".join(context["ignore_classes"]))
    if settings.get("board_minima", True):
        minima = _board_minima(context["board_copy"])
        if minima.get("min_track_width", 0.0) > 0.0:
            arguments.append(f"--router.min_trace_width_um={int(round(minima['min_track_width'] * 1000))}")
        if minima.get("edge_clearance", 0.0) > 0.0:
            arguments.append(f"--router.copper_to_edge_clearance_um={int(round(minima['edge_clearance'] * 1000))}")
    if settings.get("max_passes") is not None:
        arguments += ["-mp", str(int(settings["max_passes"]))]
    if not settings.get("optimizer", True):
        arguments.append("--router.optimizer.enabled=false")
    if settings.get("multi_start") is not None:
        arguments.append(f"--multi-start={int(settings['multi_start'])}")
    if settings.get("threads") is not None:
        arguments.append(f"--router.autorouter.max_threads={int(settings['threads'])}")
        arguments.append(f"--router.optimizer.max_threads={int(settings['threads'])}")
    if not settings.get("fanout", True):
        arguments.append("--router.fanout.enabled=false")
    if settings.get("via_costs") is not None:
        arguments.append(f"--router.scoring.via_costs={int(settings['via_costs'])}")
    return arguments


def run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, judge=None) -> dict:
    """Route `nets` of the board copy `board_path` with fastroute and write the adopted result to `out_path`.
    Arguments and result as pcbx.route.backends.freerouting.run; `backend_options["fastroute"]` overrides the
    DEFAULTS of this module."""
    ok, why = available()
    if not ok:
        return {"ok": False, "routed_nets": [], "failed_nets": sorted(nets or []), "seconds": 0.0,
                "notes": [f"fastroute cannot run: {why}"], "backend": NAME}
    settings = _common.options(NAME, DEFAULTS, rules)
    result = _dsnflow.route(NAME, settings, _command, board_path, out_path, nets, protected, rules, layer_plan,
                            time_limit_s, log_path, judge=judge)
    result["program"] = f"fastroute {VERSION}"
    return result
