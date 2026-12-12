## Use it inside KiCad (external plugin)

> **Since the round UI (12-12):** the pcbx button opens the pcbx page in a window of KiCad - the health check of the saved board, the run with its live progress and the board growing as it is placed, the result as pictures (board before / after, the schematic with its blocks in the board's colours), the tools (Areas, Power, Fan-out, Lengths, Checks) and Copy for AI. See `docs/ui.md`. The dialogs described below stay in Tools > External Plugins > "pcbx: classic dialogs".


pcbx has a plugin for KiCad 9's PCB Editor: a **pcbx** button in the toolbar (also under *Tools > External Plugins*). It is a window over the engine - what it shows of a board is what a command of pcbx printed: every command runs as a process of its own on the board **as last saved**, every result is a COPY in `<project folder>\pcbx_out\`, and your board file is never written.

**Install (once).** From the repository folder, with the environment of the install step, run `python -m pcbx.plugin.install`. It only prints two commands - a link (recommended) or a copy of `pcbx/plugin/pcbx_kicad` into `%USERPROFILE%\Documents\KiCad\9.0\scripting\plugins`. Run one in a Command Prompt, then restart KiCad or use *Tools > External Plugins > Refresh Plugins*.

**The button.** Save the board and press **pcbx**. The first box names the file and when it was saved, and offers nine choices. **Check**, **Rules**, **Route**, **Place** and **All** are the commands of the command line. Route, place and all ask for a time limit, and the box PRESELECTS the one this board needs - estimated from its connections and parts by the times the benchmark's boards of that size took - and says why in one sentence (`This board: 244 connections, 120 parts, 6 copper layers - the 9 benchmark boards of this size took 8 to 43 minutes to route: 1 hour is preselected.`); a limit that is too short gives the board back as it came. A window shows what pcbx prints, then the verdict and the report; **Stop** ends a run without a result. After a route run **Put the new tracks and vias into the open board** creates them through KiCad's API as ONE undo step (*Preferences > Plugins > Enable KiCad API*) - the only thing the plugin ever writes into the open board. **Power**, **Fan-out**, **Lengths** and **Area** open a dialog each; none is modal.

**The dialogs, in the order a board meets them.**

1. **The values of this board** - before rules, route, place and all: every value pcbx calculated, with its unit, where it comes from and why. **Set my value** hands a value to the engine, and the engine decides: below its floor it is refused and nothing is written; taken, it is a line of `<stem>.pcbx.yaml` beside the project. **Reset to calculated** takes it out again.
2. **Draw the outline from a size** - offered where place or all stop because the board draws nothing on Edge.Cuts: a width and a height, ONE rectangle in a copy of the project, and the same command runs on it.
3. **Area** - an area of the board (a rule area named `pcbx:<id>`, or a typed box) and its parts: the blocks and sheets ticked, or the parts picked on the schematic (KiCad's cross-probing selects their footprints; the button reads them once). **Place in the area** places exactly these parts inside it and PROVES it: every net of the area laid inside, every net that leaves ended on an exit on its edge, no new DRC error. An area that is not proven names each open connection with its reason and three ways on: nudge parts, let the area grow, the whole report. Where the board CAME with tracks on the area's ground - a routed board - the verdict ends with a NOTE that says so and what to do: take the area's copper off first, or place and prove before the board is routed. A proven area is a giant IC with its pins; the proofs are chained on a working board, and **Join the areas on a copy** routes the rest of the board between them.
4. **Power** - the supply rails, how each is carried (a plane, a region, tracks) and why; **Build the regions on a copy**, **Follow the vias**.
5. **Fan-out** - which ICs can have their vias under the body, and why; **Fan out on a copy**.
6. **Lengths** - the nets whose lengths must agree, each tolerance with its reason, where every group stands as routed; **Write the rules into a copy**, **Tune on a copy**.

**Not reached from the plugin.**

- `pcbx nudge open` and `pcbx area reserve` have no dialog.
- An area whose proof waits for vias, or that is proven but NOT SOUND (a part of another block stands on its ground), is no step of the chain; a selection made after the areas dialog is open is not read; pcbx opens no schematic window of its own.
- Parts are never moved in the open board: the result of place and all is a file to open.
- NOT TESTED by anybody: a person's click in an open KiCad window. Every dialog is tested in KiCad 9.0.6's own Python, never shown, with a stand-in engine and with the real one.

Every dialog in full, the exit codes and the push step: `pcbx/plugin/README.md`.
