"""
pcbx_kicad - the pcbx button of KiCad's PCB editor.

KiCad imports this package when it lies (linked or copied) in its scripting/plugins folder and gets one toolbar
button from it: "pcbx". The button runs pcbx on the SAVED board file in a process of its own and shows the report.
Install: `python -m pcbx.plugin.install` in the ES folder prints the command.
"""
from .action import PcbxAction, PcbxClassicAction

PcbxAction().register()
PcbxClassicAction().register()
