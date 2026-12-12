"""
pcbx.plugin.install - PRINTS how to put the pcbx button into KiCad. It installs nothing and writes nothing.

    .venv\\Scripts\\python.exe -m pcbx.plugin.install                  for the KiCad that pcbx uses
    .venv\\Scripts\\python.exe -m pcbx.plugin.install --kicad 9.0

Without --kicad it asks the installed KiCad for its version (one call of `kicad-cli version` through
pcbx.kicad.find) to name the right settings folder; with --kicad it starts nothing at all. The text is the same.

Installing means one link (or one copy) in KiCad's own plugin folder, which lies outside the ES folder. pcbx never
writes outside ES (docs/TASK_BRIEF.md "Folders"; swarm/INTERFACES.md 8): the owner runs the printed command himself.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

PLUGIN_NAME = "pcbx_kicad"


def kicad_series(version: Optional[str] = None) -> str:
    """'9.0' from '9.0.6' - the name of KiCad's settings folder. Without a version: the KiCad pcbx finds, else 9.0."""
    if not version:
        try:
            from .. import kicad
            version = kicad.find().version
        except Exception:
            version = "9.0"
    parts = [part for part in str(version).split(".") if part.isdigit()]
    return ".".join((parts + ["0", "0"])[:2])


def lines(series: str, home: Path) -> List[str]:
    """The text that is printed."""
    source = home / "pcbx" / "plugin" / PLUGIN_NAME
    folder = "%USERPROFILE%\\Documents\\KiCad\\" + series + "\\scripting\\plugins"
    target = folder + "\\" + PLUGIN_NAME
    return [
        "pcbx button for the PCB editor of KiCad " + series + " - how to install it.",
        "NOTHING HAS BEEN INSTALLED OR WRITTEN: copy the commands into a Command Prompt (cmd.exe) yourself.",
        "",
        "  plugin (in ES):        " + str(source),
        "  KiCad's plugin folder: " + folder,
        "                         (PCB editor: Tools > External Plugins > Reveal Plugin Folder in Explorer shows it)",
        "",
        "A. As a link - recommended: KiCad always loads the plugin of this ES folder.",
        "",
        "    if not exist \"" + folder + "\" mkdir \"" + folder + "\"",
        "    mklink /J \"" + target + "\" \"" + str(source) + "\"",
        "",
        "B. As a copy - then the second command tells the copy where the ES folder is.",
        "",
        "    xcopy /E /I /Y \"" + str(source) + "\" \"" + target + "\"",
        "    echo " + str(home) + "> \"" + target + "\\pcbx_home.txt\"",
        "",
        "Then restart KiCad, or in the PCB editor: Tools > External Plugins > Refresh Plugins.",
        "The toolbar of the PCB editor shows the button 'pcbx'. It runs on the SAVED board file:",
        "    " + str(home / ".venv" / "Scripts" / "python.exe") + " -m pcbx check | rules | route | place | all <board> --out <project folder>\\pcbx_out\\...",
        "and shows the report. The result is a COPY in the run folder; the open board is not changed - unless you press",
        "'Put the new tracks and vias into the open board' after a route run (KiCad: Preferences > Plugins > Enable KiCad API).",
        "",
        "To remove it:",
        "    rmdir \"" + target + "\"            (a link: the ES folder is not touched)",
        "    rmdir /S /Q \"" + target + "\"      (a copy)",
    ]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pcbx.plugin.install",
                                     description="Print the commands that install the pcbx plugin into KiCad. "
                                                 "Nothing is run and nothing is written.")
    parser.add_argument("--kicad", default=None, metavar="9.0", help="KiCad series (default: the KiCad pcbx uses)")
    args = parser.parse_args(argv)
    home = Path(__file__).resolve().parent.parent.parent
    print("\n".join(lines(kicad_series(args.kicad), home)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
