<!-- swarm/report_parts/readme_values_tune.md - BUILDER-C, C-751. WHERE THE FIGURES COME FROM: `params --short` (8691 records and their origins) and `tune groups | length | rules` are the head's of 2026-12-11 09:12 (work/BUILDER-C/research/c751_head_1211/runs) and the same leaf for leaf, but for paths, on commit 51e61e0 at 11:36 (work/BUILDER-C/research/c751_frozen/runs); `tune run` is the head's of 09:12 (as on 12-10 but for the version word and the paths); `params --net | --set | below the floor | --reset` are the run of 2026-12-10 17:08 (work/BUILDER-C/research/c751/runs), NOT run again. NOTHING of this page was measured on v2.0.0's head 14cf116 (51e61e0 with four switches taken out of the kept list). The seconds are two runs' (a loaded and a free PC). -->
## The calculated values and the length tuning from the command line

Both are commands of v2: each prints exactly ONE JSON document on stdout - `{"ok", "command", "version", "exit_code", "result", "warnings", "errors"}` - and writes nothing into your project but what is named below. Every example is one run on the routed keyboard board of a feature scene, `bench/features/scenes/F4/superspeed_pairs_get_their_bumps/in/launch.kicad_pro` (`<project>` below), copied from what the command printed on 10 and 11 Dec 2026.

### The values of a board: `pcbx params`

    python -m pcbx params <project> --short

lists every value pcbx works with for this board - here 8691 records in 8 to 15 s (`result.counts.by_origin`: 4656 calculated, 1735 from the project's own rules, 1021 from a standard, 711 from the manufacturer, 564 assumed, 4 from the stack-up). `--key PREFIX` and `--net NAME` narrow the list; `--check` adds to each record the `trail` of the numbers behind it. A record, as `--short --key route.track_width --net +3V3` printed it (one of four, a layer each):

    {"key": "route.track_width", "scope": {"net": "+3V3", "layer": "F.Cu"}, "value": 0.25, "unit": "mm",
     "origin": "project",
     "reason": "the project prefers 0.25 mm for the net (net class 'Default'); the least width is 0.12 mm",
     "rule": "the largest of the candidates; the IPC-2152 width rounded up to 0.01 mm",
     "floor": {"value": 0.12,
               "what": "the least width of the net on this layer (the project's minimum, the manufacturing minimum and IPC-2152 for its current)",
               "source": "pcbx.rules: HR-TOOL-02, HR-MFG-01, HR-PWR-01"},
     "calculated": null, "owner": null, "stepped": null, "group": "Tracks and vias",
     "what": "width pcbx lays the net's trunk with on the layer"}

A caller reads `result.parameters[]`, `result.counts` and `result.owner` (the file and the lines of your own values).

**A value of your own** is one line of `<stem>.pcbx.yaml` beside the project, written by the engine:

    python -m pcbx params <project> --set route.track_width@net=+3V3 0.4

ends with exit code 0 and `result.changed`, and `launch.pcbx.yaml` then holds

    parameters:        # values the owner set in place of pcbx's own (`pcbx params` shows both)
      "route.track_width@net=+3V3": 0.4

The record now reads `"value": 0.4, "origin": "owner", "calculated": 0.25, "owner": 0.4`, on each of the net's layers, and every run honours it. THE ENGINE DECIDES: the same command with `0.1` ends with exit code 2, `"result": null` and one error - *the owner's value 0.1 mm is below the least width of the net on this layer (...): 0.12 mm (pcbx.rules: HR-TOOL-02, HR-MFG-01, HR-PWR-01) - nothing is weakened to make a value fit* - and the file is as it was. `--reset route.track_width@net=+3V3` takes the line out again.

### Length tuning: `pcbx tune`

    python -m pcbx tune groups <project>

finds the nets whose lengths must agree and gives each group its tolerance by calculation: here 43 groups in 7 to 15 s - 30 USB 3 pairs, 12 USB 2 pairs, one Quad-SPI bus against its clock. A group of `result.groups[]` has `id`, `kind`, `nets`, `interface`, `tolerance_mm`, `rule` and its `reason`; for `pair /USB/CL_RX1+ /USB/CL_RX1-`: `"tolerance_mm": 0.15`, `"formula": "tolerance = budget / delay = 0.85 ps / 5.5891 ps/mm = 0.15 mm (rounded down to 0.01 mm)"`, `"source": "TI SPRAAR7 High-Speed Interface Layout Guidelines, appendix A; TI SLLU149 ..."`. `result.account` says where every group stands on the board as routed: `"groups_inside": 38, "groups_outside": 5`, and a row a group with each net's `length_mm`, `state` and `by_mm`.

    python -m pcbx tune length <project> --nets /USB/CL_RX1+,/USB/CL_RX1-

prints each net's length as KiCad's DRC counts it - `"total_mm": {"/USB/CL_RX1+": 24.111356, "/USB/CL_RX1-": 23.89286}` - and under `result.lengths` its tracks, its vias and why each via counts.

    python -m pcbx tune rules <project> --out <project folder>/pcbx_out/tune_rules

writes the groups' length and skew rules (`result.rules`, 44 here) into the `.kicad_dru` of a COPY of the project (`result.file`): open the copy, and KiCad's DRC judges the board under them.

    python -m pcbx tune run <project> --out <project folder>/pcbx_out/tune_run

lengthens the shorter nets of every group by low meanders on a copy (`result.tuned`) and has KiCad's DRC judge it. Here, in 67 s: `"nets_lengthened": 4` (11 bumps, 0.10 to 0.36 mm a net); `result.judge` has `"skew_violations_before": 4, "skew_violations": 0, "errors_new": {}`; and the exit code is 1 with three `open` errors, because the Quad-SPI clock has no room for the 4.46 mm it lacks - *group qspi U24: keeps what it had* (`warnings`). A caller reads `result.groups[].nets[]` (`before_mm`, `after_mm`, `bumps`, `state`, `reason`), `result.judge` and `errors`.

### Not done yet

- A value has a floor and no ceiling.
- `pcbx params` lists a value only where its scope has a list for a board; `result.not_listed` names the one that has none (`region.neck_width`).
- Lengths are tuned by `pcbx tune run` on a routed board; the step inside `pcbx route` (switch V2-MEANDERS) is off.
- A net that lacks room is said, not solved: the run names the room a meander would need (`room_request`) and moves no part for it.
