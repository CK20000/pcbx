r"""
pcbx.ui - the interface of pcbx: one local page, shown inside KiCad by the plugin (or in a browser).

    .venv\Scripts\python.exe -m pcbx.ui <board.kicad_pcb>            starts the page's server, prints ONE JSON line with its address
    .venv\Scripts\python.exe -m pcbx.ui <board.kicad_pcb> --browser  ... and opens it in the system's browser

What the page is for (the owner's order of 2026-12-12): nothing pcbx knows stays unsaid, and what a run did is SEEN.

    facts      the health check of the saved board BEFORE a run: what pcbx would work on, what is missing, what to do
    draw       the board as a drawing (SVG): parts, copper, blocks
    schematic  the schematic as KiCad draws it, with the place of every symbol
    prepare    a COPY of the project made ready for a run: an outline from a size, the parts lifted off the board
    runs       a run as a process of its own: started, watched (its log read as it grows), stopped; its result as numbers
    server     the page's server: 127.0.0.1 only, a token in every address, standard library only

Nothing here writes the user's project: every run and every prepared input is a COPY under <project>/pcbx_out/ (HR-OUT-01).
"""
