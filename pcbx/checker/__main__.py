"""python -m pcbx.checker <board.kicad_pcb | project.kicad_pro> [options]  -  the same as `python -m pcbx check`.

The judge's own entry: it works without the engine's command line (pcbx/__main__.py belongs to the BUILDER).
"""
import sys

from . import cli_check

if __name__ == "__main__":
    sys.exit(cli_check(sys.argv[1:]))
