# The pcbx page

The pcbx button in KiCad's PCB editor opens ONE page in a window of KiCad (KiCad's own web view, Edge on Windows). The window has no Windows title bar: pcbx draws its own thin bar with its logo and name on the left and minimize, maximize and close on the right; the bar moves the window and a double click maximizes it. The v2.0.0 dialogs stay in Tools > External Plugins > "pcbx: classic dialogs".

Outside KiCad the same page opens in a browser:

    .venv\Scripts\python.exe -m pcbx.ui <board.kicad_pcb> --browser

## Three rounds

1. **The first page**: one long page with the health check, the run, the progress, the result and the tools below each other.
2. **After a review by 20 simulated users** (an AI playing a student, a lead designer, a fab engineer, a colour-blind user and others, each driving the page on a copy of one of 8 boards): plain words instead of engine codes, one honest verdict that is never green while a connection is open, a part is missing or KiCad's check has errors, a shorter page, a "Ready for the fab?" box, a "what changed" list. Simulated users find friction; they do not replace real ones.
3. **One screen in KiCad's own look**: the page never scrolls; a toolbar, tabs with counts, a status bar; Segoe UI at KiCad's text size; light, and dark where KiCad is dark.

## The layout

- **Toolbar** (one row): board name and saved state, What to run, Time limit, Start / Stop, Refresh, Theme.
- **Tabs**, each with a count where it has findings: Board, Run, Result, Pictures, Fab, Tools, Values, History, Log. Start switches to Run; the end of a run switches to Result.
- **Status bar** (one row): the state of the run in one line, or the last verdict.
- Board, Run and Result keep a list on the left and the board picture on the right. The list is like KiCad's design-rules dialog: one line per finding with an icon, filters with counts, what to do and a button for the selected one.

| Tab | Shows | Made by |
|---|---|---|
| Board | the health check of the SAVED board, worst first, each with what to do | `pcbx.ui.facts`, `static/tabs/board.js` |
| Run | what to run, the time limit with its reason, "Place all parts again" (on a copy), an outline from a size; progress read from the run's own log | `pcbx.ui.estimate`, `prepare`, `runs`, `draw` |
| Result | the verdict, the reasons, the board after the run, Open in KiCad, Copy Report for AI | `pcbx.ui.server` |
| Pictures | the board before and after the run and the schematic, every group in its colour, with an Appearance panel (Layers, Objects, Groups) like KiCad's | `pcbx.ui.schematic`, `static/tabs/pictures.js` |
| Fab | what was proven and what was not checked, what changed against the input, the order files | `pcbx.ui.api_fab`, `api_changes`, `api_order` |
| Tools | areas, power, fan-out, lengths: one panel each | `static/panels/<name>.js` over `pcbx/ui/api_<name>.py` |
| Values | every value pcbx calculates, with its reason (`pcbx params`) | `pcbx.ui.values` |
| History, Log | earlier runs; the run's log | `static/tabs/history.js`, `log.js` |

Every run writes into `<project>/pcbx_out/<command>_<time>/`; the board file is never written.

## The tabs in pictures

A small test board (11 parts, 2 layers). On the left its U1 is in the schematic but not on the board; on the right the same board with U1 on it.

| U1 not on the board | U1 on the board |
|---|---|
| ![Board tab](pictures/ui_board.png)<br>**Board** (dark theme): the saved board's health check, worst first; U1 is missing, with the footprint it needs and a button that adds it to pcbx's copy | ![Run tab](pictures/ui_run.png)<br>**Run**: the stages, the time against its limit, the groups being placed and the board as it is now |
| ![Result tab, not ready](pictures/ui_result.png)<br>**Result**: "Not ready" and why, one line each; C1 over the board edge is marked on the picture | ![Result tab, done](pictures/ui_result_done.png)<br>**Result**: "Check 1 thing" - 11 of 11 parts, 21 of 21 connections, KiCad's check without errors; a click on the warning zooms to C1 |
| ![Fab tab, not yet](pictures/ui_fab.png)<br>**Fab** (dark theme): "Not yet" - one problem to solve first, and what changed against the input | ![Fab tab, ready](pictures/ui_fab_ready.png)<br>**Fab**: "Ready to order, as far as pcbx can check", the order files and what changed |

![Pictures tab](pictures/ui_pictures.png)

**Pictures**: the board after the run (or before it, or the schematic), every group in its colour, with an Appearance panel like KiCad's.

## The server (`pcbx.ui.server`)

127.0.0.1 only; the address carries a token (the first page load turns it into a SameSite cookie); standard library only; it ends by itself after 30 idle minutes without a running run.

| Address | Answer |
|---|---|
| `GET /api/hello`, `GET /api/facts` | the board and theme; the health check |
| `GET /api/runs`, `GET /api/run?name=` | the runs with their progress; one run with its log, run.json, result numbers, report |
| `POST /api/start`, `/api/stop`, `/api/open` | start a command (optionally `place_again`, `outline`), stop it, open its result board or folder |
| `GET /api/ai?name=` | the run as one Markdown text for an AI chat |
| `GET /api/estimate`, `/api/values` | the time limit with its reason; every value with its reason |
| `GET /api/board.svg?run=&which=before\|after\|live`, `/api/schematic.svg?run=&page=`, `/api/schematic/pages`, `/api/blocks` | the pictures |
| `GET /api/tabs`, `GET /api/panels` | the tab files and the tool panels the page loads |
| `GET\|POST /api/selection` | the parts selected in KiCad (the plugin window sends them) |
| `GET\|POST /api/ext/<name>` | the tool panels' and the Fab tab's own endpoints (`pcbx.ui.api_<name>`) |
