# The pcbx page (round UI, the owner's order no. 49)

The pcbx button in KiCad's PCB editor opens ONE page in a window of KiCad (KiCad's own web view, Edge on Windows).
It follows KiCad's theme: light, and dark only where KiCad / the system is dark (Auto / Light / Dark in its corner).
The v2.0.0 dialogs stay in Tools > External Plugins > "pcbx: classic dialogs".

Outside KiCad the same page opens in a browser:

    .venv\Scripts\python.exe -m pcbx.ui <board.kicad_pcb> --browser

## What the page shows

| Section | What it says | Made by |
|---|---|---|
| Before a run | The health check of the SAVED board, worst first, each with what to do: a part of the schematic that is not on the board and why (its footprint's library), nothing to place (every part already inside the outline), no outline (with a suggested size), how full the board is, locked parts | `pcbx.ui.facts` |
| Run | Check, Rules, Route, Place, Place + route; the time limit preselected with its reason (`pcbx.ui.estimate`); "Place all parts again" (the parts are lifted off the board in a COPY first: `pcbx.ui.prepare`); an outline drawn from a size | the page, `pcbx.ui.prepare` |
| Progress | The stage, the blocks placed of all, the nets routed of all, the time against the limit, the last log lines, Stop - read from the run's own log as it grows; the board as the run has it now | `pcbx.ui.runs`, `pcbx.ui.draw` |
| Result | The verdict, tiles (parts placed, connections routed, KiCad's DRC errors, new copper, time, deviations), the board before and after, the schematic with every block in the board's colour, deviations and open nets; Open the result in KiCad, Open the folder, Copy report for AI | `pcbx.ui.runs`, `pcbx.ui.draw`, `pcbx.ui.schematic` |
| Tools | Areas, Power, Fan-out, Lengths - one panel each (`pcbx/ui/static/panels/<name>.js` over `pcbx/ui/api_<name>.py`) | the builders of each feature |
| Values | Every value pcbx calculates, with its reason (`pcbx params`) | `pcbx.ui.values` |

Every run writes into `<project>/pcbx_out/<command>_<time>/` as before: the board file is never written.

## The server (`pcbx.ui.server`)

127.0.0.1 only; the address carries a token (the first page load turns it into a SameSite cookie); standard library only;
it ends by itself after 30 idle minutes without a running run.

| Address | Answer |
|---|---|
| `GET /api/facts` | the health check |
| `GET /api/runs`, `GET /api/run?name=` | the runs with their progress; one run with its log, run.json, result numbers, report |
| `POST /api/start`, `/api/stop`, `/api/open` | start a command (optionally `place_again`, `outline`), stop it, open its result board or folder |
| `GET /api/ai?name=` | the run as one Markdown text for an AI chat (health, result, deviations, open nets, log, report) |
| `GET /api/estimate`, `/api/values` | the time limit with its reason; every value with its reason |
| `GET /api/board.svg?run=&which=before\|after\|live`, `/api/schematic.svg?run=&page=`, `/api/schematic/pages`, `/api/blocks` | the pictures |
| `GET /api/panels`, `GET\|POST /api/ext/<name>` | the tool panels and their own endpoints (`pcbx.ui.api_<name>`) |
