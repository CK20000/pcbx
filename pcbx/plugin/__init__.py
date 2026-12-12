"""
pcbx.plugin - the KiCad plugin: a toolbar button in the PCB editor that runs pcbx (BUILDER-C).

    pcbx/plugin/pcbx_kicad/     the plugin KiCad loads (an "action plugin"): link or copy THIS folder into
                                KiCad's scripting/plugins folder
        __init__.py             registers the button
        action.py               the button and its windows (wx); never touches the open board
        launcher.py             finds the ES folder, starts `ES\\.venv\\Scripts\\python.exe -m pcbx ...` as a
                                separate process on the SAVED board, collects the report (standard library only)
        icon.png                24 x 24 toolbar icon
    pcbx/plugin/push.py         `python -m pcbx.plugin.push <run folder>`: the new tracks and vias of a finished
                                `pcbx route` run into the board open in KiCad, through KiCad's IPC API (kipy), as
                                one undo step; a process of the ES Python that the button starts on request
    pcbx/plugin/install.py      prints the commands that install the plugin - it runs nothing and writes nothing
    pcbx/plugin/README.md       how to install, what the button does, what was tested and what was not

    .venv\\Scripts\\python.exe -m pcbx.plugin.install        print the install commands

The plugin has no engine of its own: the button starts the same command line as a terminal would (check, rules,
route, place, all), so the result of the plugin IS the result of the CLI (swarm/INTERFACES.md 8). Footprints are
never changed through KiCad's live API (hard rule HR-TOOL-03, CASE-021): the engine works on the saved file and
writes a COPY; through the live API only new tracks and vias are created, and only when the user asks for it.
"""
