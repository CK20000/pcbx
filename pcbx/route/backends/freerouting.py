"""
pcbx.route.backends.freerouting - Freerouting as a routing backend (BUILDER-B, task B-302).

    NAME = "freerouting"      LICENSE = "GPL-3.0"      available() -> (bool, why)
    run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path) -> dict

The program: Freerouting 2.6.0 (https://github.com/freerouting/freerouting, tag v2.6.0, GPL-3.0), the native
command-line build of the release, `pcbx/ext/freerouting/freerouting-cli.exe`. It needs no Java and no install.
When that file is missing, a `freerouting-*.jar` in the same folder is used with the `java` on the PATH
(Freerouting 2.6 needs Java 25 or later; the jar is not shipped with pcbx - it gave the same passes and the same
scores as the native program, at the same speed: 213 s against 173 s for 31 passes on public_devobordo, the jar
measured while two other routers were running; tmp/builder-b notes of 2026-12-01).

How it is called (docs/command_line_arguments.md and docs/settings.md of the release):

    freerouting-cli.exe -de board.dsn+board.kicad_dru+board.kicad_pro+board.kicad_pcb -do board.ses
        --gui.enabled=false --api_server.enabled=false --usage_and_diagnostic_data.disable_analytics=true
        --user_data_path=<scratch> --logging.file.enabled=false
        --router.job_timeout=HH:MM:SS --router.result_json=<scratch>/freerouting_report.json
        --router.autorouter.ignore_net_classes=pcbx_skip_1,...

  * The rules files are given beside the DSN on purpose: KiCad writes only net-class clearances into a DSN; with
    the .kicad_dru, .kicad_pro and .kicad_pcb Freerouting also keeps the custom clearance rules, the minimum track
    width, the copper-to-edge and hole clearances and the clearances of the zones - the rules KiCad's DRC will
    enforce (HR-TOOL-02).
  * `--router.job_timeout` makes it stop and write its best state (measured: asked for 60 s, ended after 61.7 s
    with a session file). pcbx ends the process itself when it is still running 45 s after that.
  * Analytics are switched off and no API or MCP server is started: nothing leaves the PC, nothing needs the
    network. Settings and logs go into the scratch folder of the call (the environment's profile folders are
    redirected as well), never into the user's profile.
  * The passes are repeatable (the same scores pass by pass in three runs); a run that is cut by the time limit
    ends where the clock says, so its result depends on the speed of the PC.

What comes back is judged by pcbx (`_adopt`): Freerouting counts ONE thermal spoke as a connection to a zone,
KiCad's DRC wants two (`starved_thermal`, measured on public_devobordo: 3 -> 15 errors after 60 s of routing), so
nets whose new copper starves a pad are taken off again by the gate. See pcbx/ext/ROUTER_SURVEY.md.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from ... import kicad
from . import _adopt, _common, _dsnflow

NAME = "freerouting"
LICENSE = "GPL-3.0"
VERSION = "2.6.0"
FOLDER = _common.EXT / "freerouting"
NATIVE = FOLDER / "freerouting-cli.exe"
JAVA_MIN = 25

DEFAULTS = dict(_dsnflow.DEFAULTS, **{
    "with_kicad_rules": True,     # give the .kicad_dru / .kicad_pro / .kicad_pcb beside the DSN (HR-TOOL-02)
    "max_passes": None,           # --router.autorouter.max_passes (None: Freerouting's own stop rules)
    "optimizer": True,            # --router.optimizer.enabled
    "max_threads": 3,             # --router.max_threads. 3 is what the benchmark of the backends measured (K-300:
                                  # three rows side by side); None = Freerouting's own choice, cores - 1 - on a PC
                                  # that others share, that many threads change what a time-limited run achieves
    "neck_width_um": None,        # --router.neck_width_um: the narrowest trace it may use (None: from the project)
    "via_costs": None,            # --router.via_costs (Freerouting's default: 50)
    "fanout": True,               # --router.fanout.enabled
    "via_touching_pad": None,     # --router.autorouter.via_touching_pad. Left alone, Freerouting 2.6.0 lets "the
                                  # board's own vias decide": one via of the board that touches a pad, and it puts
                                  # its own vias ON the SMD pads - which HR-MFG-03 forbids and the gate takes off
                                  # again. Measured 2026-12-01 on the board `pcbx route` hands over (the engine's
                                  # vias of the supply nets are on it): synth_g4_6layer 8 of 8 new vias with the
                                  # hole in a pad, 4 of 8 nets lost; with `false` 8 of 8 nets, nothing taken off.
                                  # None: false unless the hard rule allows a via in a pad (then it decides itself)
})

_java_checked: Optional[Tuple[Optional[str], int]] = None


def _java() -> Tuple[Optional[str], int]:
    """(path of java, major version) of the java on the PATH; (None, 0) when there is none."""
    global _java_checked
    if _java_checked is not None:
        return _java_checked
    path = shutil.which("java")
    major = 0
    if path:
        try:
            done = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=30,
                                  creationflags=_common.NO_WINDOW)
            text = (done.stderr or "") + (done.stdout or "")
            quoted = text.split('"')[1] if '"' in text else ""
            first = quoted.split(".")[0] if quoted else ""
            major = int(first) if first.isdigit() else 0
        except (OSError, subprocess.TimeoutExpired, IndexError, ValueError):
            major = 0
    _java_checked = (path, major)
    return _java_checked


def _jar() -> Optional[Path]:
    jars = sorted(FOLDER.glob("freerouting-*.jar"))
    return jars[-1] if jars else None


def program() -> Tuple[List[str], str]:
    """(the command that starts Freerouting, what it is). ([], why not) when it cannot run here."""
    if NATIVE.is_file() and NATIVE.stat().st_size > 1_000_000:
        return [str(NATIVE)], f"native command-line program {VERSION}"
    jar = _jar()
    if jar is not None:
        java, major = _java()
        if java and major >= JAVA_MIN:
            return [java, "-jar", str(jar)], f"{jar.name} on Java {major}"
        return [], f"{jar.name} needs Java {JAVA_MIN} or later on the PATH (found: {major or 'none'})"
    return [], f"no Freerouting in {FOLDER} (expected {NATIVE.name}; see pcbx/ext/LICENSES.md for the download)"


def available() -> Tuple[bool, str]:
    command, what = program()
    if not command:
        return False, what
    try:
        found = kicad.find()
    except kicad.KiCadError as error:
        return False, f"KiCad is needed for the Specctra export: {error}"
    if found.python is None:
        return False, f"{found} has no Python beside kicad-cli: the Specctra export needs it"
    return True, f"{what}; DSN through KiCad {found.version}"


def _command(context: dict) -> List[str]:
    settings = context["settings"]
    command, _ = program()
    design = str(context["dsn"])
    if settings.get("with_kicad_rules", True):
        for suffix in (".kicad_dru", ".kicad_pro"):
            if suffix in context["project_files"]:
                design += "+" + str(context["project_files"][suffix])
        design += "+" + str(context["board_copy"])
    arguments = ["-de", design, "-do", str(context["ses"]),
                 "--gui.enabled=false", "--api_server.enabled=false",
                 "--usage_and_diagnostic_data.disable_analytics=true",
                 f"--user_data_path={context['work'] / 'freerouting_user'}",
                 "--logging.file.enabled=false",
                 f"--router.job_timeout={_common.hhmmss(context['budget_s'])}",
                 f"--router.result_json={context['report']}"]
    if context["ignore_classes"]:
        arguments.append("--router.autorouter.ignore_net_classes=" + ",".join(context["ignore_classes"]))
    if settings.get("max_passes") is not None:
        arguments.append(f"--router.autorouter.max_passes={int(settings['max_passes'])}")
    if not settings.get("optimizer", True):
        arguments.append("--router.optimizer.enabled=false")
    if settings.get("max_threads") is not None:
        arguments.append(f"--router.max_threads={int(settings['max_threads'])}")
    if settings.get("neck_width_um") is not None:
        arguments.append(f"--router.neck_width_um={int(settings['neck_width_um'])}")
    if settings.get("via_costs") is not None:
        arguments.append(f"--router.via_costs={int(settings['via_costs'])}")
    if not settings.get("fanout", True):
        arguments.append("--router.fanout.enabled=false")
    touching = settings.get("via_touching_pad")
    if touching is None and not _adopt._limits()["via_in_pad_allowed"]:
        touching = False                                     # HR-MFG-03: the gate would take such a via off again
    if touching is not None:
        arguments.append("--router.autorouter.via_touching_pad=" + ("true" if touching else "false"))
    if settings.get("seed"):
        arguments.append(f"--router.autorouter.item_order_seed={int(settings['seed'])}")
    return command + arguments


def run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, judge=None) -> dict:
    """Route `nets` of the board copy `board_path` with Freerouting and write the adopted result to `out_path`.

    nets        names of the nets to route (None: every net that is not protected)
    protected   names of the nets whose copper may not change; their tracks and vias are locked for the router
    rules       the rules.json dict or None; `nets[net]["layers_allowed"]` is passed on;
                `backend_options["freerouting"]` overrides DEFAULTS of this module
    layer_plan  the layer_plan.json dict or None; plane and supply-region layers are closed for the router
    judge       B-318, optional: the engine's own question about a board with this router's copper on it -
                judge(candidate path, {"tracks", "vias"}) -> the verdict of the judgement the engine makes at
                the end; the adoption gate asks it once its own rounds pass (`_adopt.salvage`)
    -> the dict of swarm/INTERFACES.md section 7 (see _dsnflow for the further keys). `ok` is the verdict of
       pcbx's adoption gate, not Freerouting's.
    """
    ok, why = available()
    if not ok:
        return {"ok": False, "routed_nets": [], "failed_nets": sorted(nets or []), "seconds": 0.0,
                "notes": [f"freerouting cannot run: {why}"], "backend": NAME}
    settings = _common.options(NAME, DEFAULTS, rules)
    result = _dsnflow.route(NAME, settings, _command, board_path, out_path, nets, protected, rules, layer_plan,
                            time_limit_s, log_path, judge=judge)
    result["program"] = program()[1]
    return result
