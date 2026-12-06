# External routers for pcbx - what was looked at, what is kept, what was measured

Written by BUILDER-B (task B-302), 2026-12-01, KiCad 9.0.6, Windows x64, 12 logical cores.
Licences and downloads: `pcbx/ext/LICENSES.md`. The numbers here are BUILDER numbers from single runs on two or
three boards; the table over all 21 route rows is CHECKER-B's (`results/router_benchmark_external.md`, K-300).

## What a backend is

One module `pcbx/route/backends/<name>.py` with `NAME`, `LICENSE`, `available()` and
`run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path)`. A backend

1. works on a copy of the board in which every track and via that is already there is locked, and the thermal
   spokes of the pads are held by short locked guard tracks;
2. starts the program as a process of its own, with its temp and profile folders inside the scratch folder of the
   call, without network settings, and ends it at a hard time limit;
3. lays what the program returns on pcbx's own board model - only tracks and vias of the nets that were asked
   for, with known uuids; nothing that was on the board is rewritten;
4. hands the result to the adoption gate (`_adopt.py`): KiCad fills and checks the candidate; copper that breaks a
   hard rule is taken off, connection by connection, and KiCad is asked again; only a candidate that passes is
   written to `out_path`. `ok False` means: no file, the caller's board is as it was.

The whole call keeps to `time_limit_s`: the router gets the limit less a reserve for the gate (20 %, at least four
KiCad checks of that board, at most half the limit).

## Routers looked at

| Router | Version | Licence | What it is | Runs here without install, compiler, GPU or network | Kept |
|---|---|---|---|---|---|
| Freerouting | 2.6.0 | GPL-3.0 | The classic push-and-shove autorouter; reads Specctra DSN, writes SES. Native command-line program for Windows in the release | yes | **backend `freerouting`** |
| fastroute | 0.1.14 | GPL-3.0-or-later | A Rust rewrite that derives from Freerouting (its NOTICE says so); DSN in, SES out, one 4.4 MB program | yes | **backend `fastroute`** |
| KiCadRoutingTools | 0.24.2 | MIT | Grid router in Python with a prebuilt Rust core (`grid_router.pyd`); reads and writes `.kicad_pcb` itself; command line `route.py` | yes, with pcbx's own Python (numpy, scipy, shapely) | **backend `kicadroutingtools`** |
| Trouting | 0.4.8 | MIT | Negotiated-congestion router for dense two-layer boards with ground pours; Python with a prebuilt C core; reads and writes the board through KiCad's Python | yes, with pcbx's Python and KiCad's | **backend `trouting`** |
| Freerouting, Java archive | 2.6.0 | GPL-3.0 | The same router as a `.jar` | needs Java 25 or later (not on this PC by default) | no: measured against the native program on public_devobordo - the same passes and scores, 213 s against 173 s for 31 passes (the jar while two other routers ran). `freerouting.py` still uses a `freerouting-*.jar` in its folder when the native program is missing and a Java 25 is on the PATH |
| Visible Autorouter (imsaiguy) | 0.3.0 | MIT | Negotiated-congestion router that shows its passes in a browser; KiCad 10 plugin with a command line (`__main__.py`) and a prebuilt native part | written for KiCad 10; this PC has KiCad 9 | no: downloaded and read, **not run** - no time left in this task. A candidate for later |
| OrthoRoute | 1.0.0 | MIT | PathFinder on a Manhattan lattice, GPU accelerated | no: its `requirements.txt` asks for `kicad-python` (a running KiCad with the IPC server), `PyQt6`, `psutil`, `requests` and `cupy-cuda12x` (an NVIDIA GPU); none of these is in `vendor/wheels` | no |
| PcbRouter (The-OpenROAD-Project) | - | BSD-3-Clause | Academic C++ router for `.kicad_pcb` | no: source only, no program to download; pcbx may not need a compiler | no |
| Routers that run as a web service or need a paid licence | - | - | - | no: pcbx works offline and installs nothing | not looked at further |

## The four backends

### freerouting

`pcbx/ext/freerouting/freerouting-cli.exe -de board.dsn+board.kicad_dru+board.kicad_pro+board.kicad_pcb -do
board.ses --gui.enabled=false --api_server.enabled=false --usage_and_diagnostic_data.disable_analytics=true
--user_data_path=<scratch> --router.job_timeout=HH:MM:SS --router.autorouter.ignore_net_classes=...`

- KiCad writes the DSN (`pcbx.kicad.export_dsn`); pcbx reads the SES itself (`_specctra.py`), because KiCad's own
  importer removes every unlocked track and rewrites the file.
- `--router.job_timeout` is kept: asked for 60 s, it ended after 61.7 s with a session file. The passes repeat
  exactly (three runs, the same scores pass by pass); a run that the clock cuts ends where the PC's speed puts it.
- Options (`rules["backend_options"]["freerouting"]`): `max_threads` (default 3, see below), `max_passes`,
  `optimizer`, `fanout`, `via_costs`, `neck_width_um`, and the common ones below.

### fastroute

`pcbx/ext/fastroute/fastroute.exe -de board.dsn -do board.ses --max-time=<s> --report=<scratch>/fastroute_report.json
--router.autorouter.ignore_net_classes=... --router.min_trace_width_um=... --router.copper_to_edge_clearance_um=...`
- the same DSN / SES flow as Freerouting.

- `--max-time` is kept (asked for 150 s, ended after 150.1 s), and it rewrites the session whenever the routing
  improves, so even a run that has to be ended leaves one.
- It reads the DSN only: the minimum track width and the copper-to-edge clearance of the rules in force are
  passed as options.
- Its parallel passes make the result depend on thread timing: two runs of one input can differ (`--parity`
  would repeat Freerouting exactly and slower; not used). `threads` (default 3) sets its routing and optimiser
  threads.

### kicadroutingtools

`python -u pcbx/ext/kicadroutingtools/py_router/route.py in.kicad_pcb out.kicad_pcb --nets <names>
--keep-input-copper --no-fix-drc-settings --escalation off --fab-tier standard --no-smoothing
--same-net-pad-clearance 0.05 --track-width W --via-size D --via-drill d [--layers ...]`

- It has no time limit of its own: pcbx hands it the nets in groups of one size (wide first, short spans first),
  each group with a hard limit, and chains the groups. A group that is ended leaves its nets open; the groups
  before it are kept.
- One thread. Its helpers with a window and its helpers that call a language model are not shipped.
- pcbx takes only the NEW copper of the nets asked for out of the board it writes (`_common.take_new_copper`).

### trouting

`python -u -m trouting.cli in.kicad_pcb -o out.kicad_pcb --keep-tracks --no-suggest --max-minutes M`

- No net selection: it routes every open connection; pcbx takes the new copper of the nets asked for.
- No layer option: it sees every copper layer (the gate still judges the planes).
- It starts KiCad's Python itself for reading and writing the board; `--jobs` set-ups run side by side
  (the tool's default is every core; pcbx gives it `jobs` = 3).
- The smallest `time_limit_s` it accepts is about 110 s (the limit less the gate's reserve less 45 s for its own
  writing must leave 20 s).

Common options of all four: `keep_work` (keep the scratch folder; `result["raw"]` is then the board with ALL the
copper the router laid), `lock_existing`, `guard_spokes` (default 2), `salvage_rounds` (6), `reserve_s`,
`check_manufacturing`, `seed`, and for the DSN routers `use_layers`, `use_sizes`, `extra_args`.

## One call for all of them

`pcbx.route.backends.best(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path,
names=None)` (task B-310, `_best.py`) tries the backends one after the other on the SAME input inside ONE time
limit - each in a process of its own, so that a router that hangs is ended when its share of the time is over
(CASE-046) - and writes the adopted board with the fewest open connections to `out_path` (ties: fewer items taken
off at the gate, then fewer vias). A board nobody improves comes back byte for byte. The order of the backends,
the share of the time each one gets, the least time it needs and the boards it is made for are DATA:
`pcbx/route/backends/_order.json`, rewritten from a benchmark run of the backends with
`python -m pcbx.route.backends._best --from-run results/runs/<run> --write` (CHECKER-B's K-300).

The order in the file since 2026-12-01 11:01 comes from `results/runs/external_k300_v2` (CHECKER-B, all 21 route
rows x 4 backends, limit 600 s, the gate as it was at 08:30 - before the plane ruling N-021): mean routed share of
the adopted boards kicadroutingtools 69.5 %, freerouting 62.0 %, trouting 60.9 %, fastroute 58.9 %. It is
rewritten when CHECKER-B's second set (gate after N-023) is there.

`best()` with that order, measured 2026-12-01 11:02 to 11:12 (BUILDER numbers, single runs, the engine's layer
plan, `pcbx/tests/test_backend_best.py::RealRouters`):

| Row | Limit | Whole call | Backend | Open before -> after | Vias | Taken off at the gate | Its time | Outcome |
|---|---|---|---|---|---|---|---|---|
| public_devobordo.route | 600 s | 576 s | kicadroutingtools | 95 -> 80 | 3 | 3 items | 261 s of 290 s | lost: 80 open against 60 |
| | | | freerouting | 95 -> 60 | 30 | 133 items | 145 s of 160 s | **the winner** |
| | | | trouting | no board | - | - | 99 s of 112 s | still in its first set-up, ended (CASE-046) |
| | | | fastroute | 95 -> 66 | 20 | 226 items | 71 s of 84 s | lost: 66 open against 60 |
| synth_g4_6layer.route | 300 s | 42 s | kicadroutingtools | 32 -> 0 | 20 | nothing | 42 s of 140 s | **the winner**; no net left open, the search ends |
| | | | freerouting, fastroute | - | - | - | - | not started: nothing left open |
| | | | trouting | - | - | - | - | not started: made for boards of up to 2 copper layers |

What it shows: one call costs each router time - Freerouting alone with the whole 600 s reached 79.4 % on
public_devobordo in K-300 v2 (28 open), with its 160 s share here 55.9 % (60 open). The share of the time
(`share` in the file) is data and can be moved to the first backends when the second K-300 set says so.

### A kept raw board through the gate again

    result = pcbx.route.backends._adopt.adopt_raw(board_path, raw_path, out_path, nets=None, protected=None,
                                                  rules=None, layer_plan=None, time_limit_s=600.0, log_path=None,
                                                  name="raw")

A board that a router returned EARLIER (`result["raw"]` of a backend call; the benchmark of the backends keeps them
in `results/runs/<run>/<backend>/<row>/raw/`) goes through the gate exactly as a backend's `run()` ends: the new
copper is found by comparing the two boards (every track and via of the raw board whose uuid the input does not
have), the candidate is judged under the project of the input, copper that breaks a rule is taken off while the
time limit covers one more check by KiCad, and the adopted board is written to `out_path` - or nothing. The result
is that of `run()`, with `"backend": name`. So a second benchmark set under a changed gate needs no second routing
(coordinator's ruling D-145).

## What the routers do not know, and what pcbx does about it

Each line was measured on the boards named; the tests are in `pcbx/tests/test_backend_*.py`.

1. **One thermal spoke is a connection for them, two for KiCad.** Freerouting on public_devobordo, 60 s:
   `starved_thermal` 3 -> 15. pcbx reads the spokes from KiCad's fill, holds two per pad with locked guard tracks
   in the routing copy, and the gate takes off the connection that took a spoke
   (`test_backend_specctra.WithKiCad.test_spokes_read_from_the_fill_agree_with_kicads_drc`, CASE-041).
2. **A pour is copper that will be poured again.** Tracks and vias are laid through the ground pour; after KiCad's
   refill a pad sits on an island (CASE-005 / CASE-007). h743_fc, Freerouting, 600 s: /GND 1 -> 25 open
   connections. The gate compares the pieces of every net before and after (`pcbx.route.connectivity`) and takes
   off the new copper that stands BETWEEN the part that was cut off and the rest of the pour (finding 13; until
   B-314 everything in the moat round the part).
3. **A supply zone on an inner layer is no obstacle for them.** What the gate holds a result to since the owner's
   decision of 2026-12-01 on the region rule (HR-SI-08 as refined, ACCEPTANCE_NOTES N-023a ... q; task B-312,
   `_adopt.py` + `_necks.py`), on KiCad's fill of the candidate against KiCad's fill of the input, for every zone
   of a supply net on an inner layer - a PLANE when its outline covers 80 % of the board outline (the foundation's
   `board.supply_planes`), else a REGION: no more pieces; the pads and vias it held; no TRACK of another net on or
   beside the fill it had; "no cut" - no connected part of what it lost outside the antipads of the new vias is
   larger than 0.1 mm2 (a part that vias fenced off and KiCad deleted is a cut although the zone stays "one
   piece"; a pocket of at most 0.1 mm2 between antipads is reported); and for a region every
   neck that is the only way between two sides of its net at least the IPC-2152 width of rules.json for the
   current that crosses it, or not narrower than on the input's fill. A VIA of another net may pass through a
   plane and through a region. Where a point breaks, only the copper at the break goes: the fence, the vias at
   the neck (N-023c). Of the zones of the layers the plan gives to ground planes, the copper they had may not
   fall into more pieces and no part of more than 1.0 mm2 may go outside the antipads. What the rule as it was
   written before would have refused is counted in the result's notes (N-023e). A caller that hands no rules.json
   gets the widths derived from the input's project; where that cannot be done the regions are held to the old
   rule.
   Measured offline on the raw boards of CHECKER-B's run external_k300_v2 (Freerouting 2.6.0, 600 s; the gate
   alone, no router run; BUILDER numbers of 2026-12-01, the B-312 lines at 21:26 - 21:35 on the files as they
   are now, three KiCad jobs side by side):

   | Row | Gate | Vias kept of those laid | Tracks kept | Taken off: items / nets | Open before -> after | Vias of other nets through the regions |
   |---|---|---|---|---|---|---|
   | h743_fc.route | B-308, the rule as written | 84 of 266 | 572 of 1326 | 936 / 97 | 298 -> 210 | 0 (173 laid there) |
   | h743_fc.route | B-312, N-023 | 141 of 266 | 692 of 1326 | 759 / 84 | 298 -> 230 | 81 |
   | public_motormonster.route | B-308 | the whole result rejected (one starved thermal at a pad of U3 it could not blame; In1.Cu, a `signal` layer for the plan, was not looked at) | | 63 / 6 before the rejection | 129 -> 129 (20 before the rejection) | - |
   | public_motormonster.route | B-312 | 31 of 102 | 236 of 535 | 370 / 33 | 129 -> 60 | 10 (74 laid there; 90 tracks laid in the regions, all taken off) |

   What the table says: more copper stays on the H743 (57 more vias; 81 vias of other nets stand on or beside
   its regions) and FEWER connections close (68 against 88). The loss is not at the regions: with their vias
   left in, the first KiCad check sees the ground pours of the signal layers cut 23 times (B-308: 3 times, after
   its first step had taken 830 items off), and the blame for a cut pour takes all new copper in the moat of
   every piece that was cut off: 379 items of 83 nets go in that round, 73 of them named by the checks of the
   supply zones (pieces, cuts, necks). That blame is the next thing to make finer ("Next").
   /3V3_MCU on In3.Cu is nowhere wider than 0.9 mm: a 0.4 mm via anywhere in it parts it, under the refined rule
   as under the old one. On MotorMonster the three regions lie on In1.Cu, which the engine's layer plan calls
   `signal`: Freerouting used it as a routing layer. The backends close such a layer now (`_adopt.closed_layers`:
   an inner layer whose supply zones cover half the board outline or more; 0.5 is ASSUMED).
   On a stripped input an inner supply zone is connected to nothing, and KiCad fills such a zone differently - the
   input's fill is then no fair "before". The coordinator's rulings for it (2026-12-01, both gates):
   **N-023m** - KiCad keeps every piece of a zone that is connected to nothing and deletes the pieces without a pad
   with the zone's first connection (MotorMonster +12V on In1.Cu: 5 pieces on the input, four islands of 0.39 mm2;
   1 piece once +12V has a via): a whole piece without pad or via that is gone is no cut - never the largest piece
   of the zone; **N-023o** - a zone without any fill on the input (foc_g431: +BATT on In1.Cu and In2.Cu) has no
   "before": one piece is its due, and where the run laid copper of other nets at its outline the gate asks KiCad
   for one more fill - the candidate without that copper, one fill for each net that has such a zone - and
   measures against that (foc_g431 with Freerouting: the tracks laid through the +BATT region of In2.Cu cut
   26.36 mm2 off it, 110.80 -> 58.16 mm2, and go); **N-023p** - the lost copper is counted in connected parts: a
   part nowhere wider than 0.01 mm is a seam of the file and no copper (KiCad hangs every hole of a fill on its
   outline by a slit, and two fills have different slits: of the 1115 parts the +5V plane of video_4layer "lost"
   with fastroute, 938 are seams of 0.00003 mm2 together), a part of at most 0.1 mm2 is a pocket between antipads
   and is reported, a part above it is a cut (that plane: one part of 0.17 mm2 - a cut - and three pockets of
   0.021, 0.008 and 0.003 mm2).
   A fourth ruling, N-023n - copper "lost to another zone of the input" is no cut - was withdrawn the same
   afternoon (D-159): it rested on my explanation of a number, not on a measurement. Measured since (CHECKER-V on
   KiCad 9.0.6, and here): KiCad takes a zone out of a zone of lower priority whether it has fill or not, so a
   via that fills a zone takes nothing from the zone under it; of the 40.27 mm2 that +12V loses outside the
   antipads on the designer's own MotorMonster (the four islands of 1.56 mm2 among them), 38.32 mm2 lie within
   clearance + minimum thickness of his 38 tracks of other nets at the region, and 0.00 mm2 in the zones of the
   phase nets. What a pour of lower priority DOES get is a piece of its own under the land of each of its vias
   that passes a zone lying over it (a GND pour of priority 0 under a region of priority 1 on the six-layer
   synthetic board, six GND vias across the region: the pour goes from 1 to 5 pieces, the four new ones 0.323 mm2
   each, none of it fill before; the pour does not flow into the 4.24 mm2 the region lost beyond the fence;
   `test_backend_necks.APourUnderARegion`). Five of the 21 route inputs have zones of different nets lying over
   each other on an inner layer (h743_fc, esc_rev1, foc_g431, royalblue54l_feather, public_motormonster).
   CHECKER-V measured the same with the judge's gate for a supply net (a +5V region under a +3V3 pour: a second
   piece of 0.2741 mm2, wholly inside the land of the +5V via), and the coordinator ruled **N-023q**: a piece of
   the result's fill of which none was fill on the input, that holds a via or a pad of its net and lies wholly
   inside that land grown by the zone's clearance, is reported and is no piece of the zone - not for "no more
   pieces", not for the one piece of a zone without fill on the input (`_adopt._lands_alone`,
   `test_backend_necks.ASupplyPourUnderARegion`). A ground plane of the plan's plane layers is held to the pieces
   of the copper it had. Any other new piece counts, and where no copper of another net lies between the pieces
   the run's own copper of the net that holds it is named, so that one connection goes and not the whole result.
   A board-wide supply zone is a PLANE (N-021, task B-308): video_4layer In2 (+5V), royalblue54l_feather In2 / In4
   (VDD), synth_g4_6layer In2 (+3V3), synth_led_6layer In2 (+9V). fastroute's raw board of video_4layer: 277 of
   278 vias kept, 6 items of 1 net taken off for the one part of 0.17 mm2 of the +5V plane (counted as a sum of
   all parts, 0.21 mm2, it was 16 items of 2 nets), open 1345 -> 375; of synth_g4_6layer 18 of 18 vias through
   the +3V3 plane, open 32 -> 5.
4. **Keep-out shapes written into the DSN are not kept reliably.** Six boxes without pads as `(keepout ...)`:
   5 tracks inside; keep-outs over the thermal spokes: 34 tracks inside (Freerouting and fastroute). Hence guard
   tracks - locked copper is kept: KiCad exports a locked item as `(type fix)`, and no fixed item was ever moved
   or removed (`test_backend_adopt`, CASE-011: every locked item identical by uuid and geometry, or the result is
   rejected).
5. **The DSN carries the net-class numbers only.** h743_fc has one net class (0.2 mm, vias 0.6 / 0.3) and custom
   rules: 0.8 mm for the battery nets, 0.4 mm for the supplies, vias 0.4 / 0.2. From the plain DSN Freerouting
   laid 1247 tracks of 0.2 mm: `track_width` 0 -> 199 and more (KiCad's report ends at 199 per type). pcbx now
   writes width, clearance and via of the rules in force into classes of the DSN (`_specctra.set_sizes`, a via
   size the file lacks gets its own padstack): 4 width errors were left, their connections taken off by the gate.
6. **A board may name its copper layers.** ecc83_tube_amp calls them `top_cu` and `bottom_cu`; KiCad writes these
   names into the DSN and the session answers with them. The DSN's layers are mapped to the board's by their
   place in the stack (`_specctra.layer_names`); before that, nothing was laid on this board.
7. **Vias in SMD pads.** Trouting on synth_led_2layer: all 9 connections closed, three of them by a via in a pad;
   the hard rule HR-MFG-03 forbids it, the gate takes them off, 3 connections stay open.
8. **Copper left hanging.** A stretch that ends nowhere is one more thing to connect for KiCad; the gate takes it
   off (it is found as a piece of the net without a pad).
9. **KiCad's DRC report is capped** (CASE-048): 499 unconnected items and clearance errors, 199 of every other
   type. On the unrouted video_4layer (1345 open connections) the nets beyond the cap read "0 open" and came
   back as new open connections once a router had closed others: 52 nets "worse", the whole result rejected.
   When a list of unconnected items is at the cap, the gate now counts the open connections of both boards from
   their copper (`pcbx.route.connectivity`). An error count at 199 / 499 is still "at least".

What the gate can know without KiCad - manufacturing limits and item 3 - is taken off before the first check;
everything else needs KiCad's fill. A check of the routed h743_fc takes 20 to 35 s, of a two-layer board 5 to 8 s.
10. **What CHECKER-B's run of the four backends on 21 rows showed** (external_k300_v2: 84 calls). Eight calls threw
    a WHOLE result away for one finding the gate could blame on no copper, two never ran. Repaired with task B-312,
    each with a test (`pcbx/tests/test_backend_adopt.py::WhatK300Showed`), and measured again on the raw boards of
    that run - the gate alone, no router run (BUILDER numbers, 2026-12-01 21:26 - 21:35 on the files as they are
    now, three KiCad jobs side by side):

    | Row / backend | K-300 v2 | Cause | Now |
    |---|---|---|---|
    | pic_programmer / freerouting | rejected at 86 -> 8 open | KiCad's report names a layer as the BOARD names it (`bottom_layer`, not `B.Cu`); so do complex_hierarchy, ecc83_tube_amp, video_4layer | adopted, 86 -> 11 |
    | public_motormonster / freerouting | rejected at 129 -> 20 | U3 has ten pads numbered 57: the pad is found by its name AND the place the report gives | adopted, 129 -> 60 (In1.Cu is judged now: finding 3) |
    | multichannel_mixer / freerouting | rejected at 173 -> 22 | the zone's clearance is 0 (its net class's holds): the moat that was searched was 0.08 mm wide | adopted, 173 -> 30 |
    | foc_g431 / kicadroutingtools | rejected at 160 -> 124 | a pad starved although nothing changed at it: the piece of pour it hangs on was cut 8 mm away | adopted, 160 -> 122 |
    | foc_g431 / freerouting | rejected at 160 -> 62 | `pieces 0 -> 1`: a zone without fill in the input comes alive with the first via of its net | adopted, 160 -> 73 (the tracks through the +BATT region of In2.Cu are a cut against the second fill, N-023o, and go) |
    | automation / freerouting | rejected at 248 -> 17 | a starved thermal (R4.2) whose cause is not at the pad | adopted, 248 -> 106 - at a price: the pour the pad hangs on fell from 7612 to 4420 mm2 in 18 places and the gate takes all that lies between, 811 items of 60 nets |
    | automation / fastroute | rejected | the same | adopted, 248 -> 190 (1345 items of 92 nets) |
    | automation / kicadroutingtools | rejected | the same | still rejected: after three rounds (1709 items of 60 nets off, 248 -> 186) the pad is starved and nothing is left to blame |
    | pw_foc_drive / freerouting, fastroute | no run: "KiCad wrote no Specctra DSN" | four mounting holes are all called `REF**`: KiCad's export returns False, without a word, for a board on which two parts share a reference | the routing copy names them apart (`_common.own_references`), KiCad writes the DSN (76 KB); the routers were not run again |

    The starved thermal without a cause at the pad is not understood yet: on automation and foc_g431 the pad has one
    spoke in KiCad's fill of the input (not reported) and one after the run (reported). Halving the new copper with
    KiCad on foc_g431 named one track 8 mm from the pad that cut the pour. What the gate does is safe - KiCad is
    asked again after every strip - and too coarse on automation.
11. **The same raw board, two results.** foc_g431 with Freerouting (the raw board of external_k300_v2) through
    `adopt_raw`, as a backend call ends, kept 403 tracks and 69 vias (160 -> 75 open); through the same `salvage`
    called from a scratch script 422 tracks and 71 vias (160 -> 73). Each way repeated itself (4 and 9 runs, five
    values of PYTHONHASHSEED among them). The candidate of the second round was the same file byte for byte, and
    KiCad's fill of it too; the gate named 3 culprits of 2 nets on one way and 2 of 1 net on the other. What was
    found, measured on that candidate (2026-12-01 20:45 - 21:15):
    - `pcbx.route.connectivity` kept its items under id(item) in Python sets and walked them as they came: WHAT
      is joined was always the same, but the pieces of a net, the items of a piece and the neighbours in `graph`
      came in the order of the memory addresses of the process - on a second load of the same file the pieces of
      45 of the 80 nets came in another order, and `opens()` named other pairs. A pour of /inverter/V had fallen
      into two parts with the same number of pads; the gate kept the one that came first and took off what lay in
      the moat of the other. Connectivity answers in the order of the board file now
      (`test_route_connectivity.Order`: two tests that fail on the order as it was), and the gate weighs the parts
      of a net by their pads, then their copper (`_adopt._weight`;
      `test_backend_adopt.Helpers.test_of_two_parts_of_a_pour_with_equal_pads_the_one_with_less_copper_was_cut_off`).
      Both ways into the gate give 160 -> 73 since.
    - KiCad's own list of unconnected items is not the same list twice. Six DRC runs over that one file report 72
      open connections each and the same number for each of the 34 nets - but only 48 of the 72 entries name the
      same pair of ends in all six (the pairs of 8 nets change). The count is KiCad's; where a net came apart, the
      gate takes from the pieces of the net on the two fills. Only where those name no culprit does it read the
      ends of an open connection from KiCad's list - and there two runs over one board may still differ ("Next").

12. **A pad that KiCad calls starved although nothing changed at it** (B-314; KiCad 9.0.6). Three causes were
    measured, and each has its own answer (`_adopt._thermal_culprits`):
    - *The pad was starved on the input already.* KiCad lists it there too, under the same name, layer and place:
      the gate leaves it alone (`_starved_pads`). foc_g431 through `adopt_raw` with this alone: 73 -> 54 open with
      Freerouting, 122 -> 112 with KiCadRoutingTools (51 and 112 with all three).
    - *KiCad counts a seam of its own saved fill as a spoke.* A fill with a hole is saved as one point list; the
      hole hangs on the outline by a slit of no width, drawn from the hole's leftmost corner to the next edge on
      its left. Where that slit runs through the ring KiCad lays round a pad, the DRC counts it as a spoke.
      automation R4.2, zone GND on F.Cu: the filled input holds ONE spoke 0.5 mm wide at the pad and such a seam
      from (115.324, 76.072) to (138.922, 76.072) - KiCad reports nothing. On the candidate the spoke is the same
      to the micrometre, a new track of another net crosses the seam's line at x = 136, the seam is drawn
      elsewhere, and KiCad says 'min spoke count 2; actual 1'. The gate names the new copper on the seam's line
      between the pad and the hole (`_seams_at`, `_seam_cutters`); the case for the owner is in
      tmp/builder-b/cases/automation_R4_2/.
    - *Neither.* public_devobordo J5.13 ('4 spokes connected to isolated island'): asked item by item, KiCad feeds
      the pad again without one new track 2.65 mm away. The gate then names the nearest new copper of ONE other net
      within 3 mm (ASSUMED reach), one net a round (`_nearest_net`).
    Measured on the twelve raw boards of external_k300_v2: automation 106 -> 26 open with Freerouting, 190 -> 81
    with fastroute, and with KiCadRoutingTools - rejected whole before - adopted at 136.
13. **The fence** (B-314). When new copper parts a pour, the gate named everything in the moat round the part that
    was cut off: h743_fc with Freerouting, first round - 24 pieces cut off the ground pours, 303 items of 52 nets in
    their moats, 110 connections. Named now is one shortest chain of new copper from the part to the REST of the
    pour (`_adopt._cutters`, `_Walls.chain`: items closer to the fill than its clearance plus half its minimum
    thickness, linked where no fill fits between them): 25 items of 15 nets, 23 connections. What else stands in
    the moats is kept apart and goes only when two rounds of fences have not let the pour close, or in the last
    round that fits the time (`salvage`, `FENCE_ROUNDS`). The twelve raw boards against the gate before it: 7
    better, 5 the same, none worse, open summed 1205 -> 1131; h743_fc 230 -> 207 (913 tracks and 177 vias kept
    where 692 and 141 were), automation / fastroute 81 -> 66, foc_g431 / freerouting 51 -> 33, royalblue 88 -> 82.
    All 73 raw boards of that run through the gate with findings 12 to 14, against the gate of B-312 (CHECKER-B's
    external_k300_owner): adopted 71 -> 73, open summed 5752 -> 5168, 21 boards better, 43 the same, 9 worse - and
    each of the nine has its B-312 number or less when the crystal check is off: what they lose ran under a
    crystal (finding 14). Fences were named on 22 boards, in 26 rounds; in 25 of them the rest of the moat could
    stay. Mean routed share over the 21 rows: freerouting 77.5 -> 79.9 %, kicadroutingtools 73.3 -> 74.9 %,
    fastroute 67.6 -> 71.7 %, trouting 59.9 -> 62.7 %.
14. **Under a crystal** (B-314, HR-SI-06). No router knows the rule. On the twelve boards the gate adopted before,
    the judge found 95 new items of other nets under crystals on 7 boards; with its own inputs
    (results/judge/<board>/planes.json) 97 on 8. The gate takes that copper off before KiCad is asked
    (`_adopt._under_crystals`: a track by its centre line, a via by its land, inside the courtyard grown by
    0.2 mm). The crystals are the caller's (`rules["crystals"]`, `rules["ground_nets"]`) or pcbx.classify's for
    the input - the same from the board alone as with the schematic on 9 of 9 boards. EVERY layer is kept free:
    the rule frees the layers below the first solid ground plane, but which layer is one depends on who measures
    - KiCad's fill of the stripped video_4layer shows In1.Cu as a plane, the judge's inputs, measured on the human
    original, hold none, and two tracks on B.Cu under X3 are findings there. It costs 20 open connections on the
    twelve boards (h743_fc 3, video_4layer 1, automation 7 / 0 / 1, foc_g431 5 / 3); video_4layer ends at 376
    where it had 375. Where it is dearest among the 73: h743_fc / fastroute 16 connections, h743_fc /
    kicadroutingtools 8, stickhub 5 (freerouting) and 7 (kicadroutingtools) - USB data lines under Y1.
15. **Freerouting 2.6.0 puts vias on SMD pads when the board already carries vias** - it "lets the board's own vias
    decide". Inside `pcbx route` the board comes with the engine's vias: on synth_g4_6layer 4 of 8 nets were lost
    to HR-MFG-03 at the gate. `--router.autorouter.via_touching_pad=false` is passed unless the hard rule allows a
    via in a pad (option `via_touching_pad`): 8 of 8.
16. **The gate's time.** KiCad's own check takes 2 to 18 s a round on the twelve boards; what the gate works out
    once for the input makes the first round the long one (h743_fc 60 s, video_4layer 65 s of its own work), and
    a check after the first takes 42 to 89 % of the first. `salvage` therefore measures "one more check" by the
    LAST check, not the longest, and a backend keeps eight times the input's check for the gate
    (`_common.gate_reserve`). h743_fc through `adopt_raw` with a limit of 121 s is still rejected for time: the
    gate needs about 130 s for its rounds there.
17. **A layer that holds supply regions is closed for the router** (`closed_layers`, B-312). public_motormonster
    with In1.Cu closed, a real Freerouting call: 129 -> 36 open, where the raw board of external_k300_v2 - routed
    with In1.Cu open - comes through the gate at 59 (60 before B-314).
18. **A tool that is ended can leave a child behind - with a window on the owner's desktop.** K-301, 2026-12-02
    04:13, stickhub with `--backend best`: trouting was ended at its hard limit while one of its three pool workers
    was starting; the worker lost its parent, died, and Windows showed 'python.exe - Application Error' until
    CHECKER-B ended the process. `_common.run_program` now starts every program with the error mode that shows no
    fault window (Windows hands it on to all its children) and inside a Windows job that is closed when the program
    has ended - by itself or at its limit - so that nothing of it outlives the call. Measured with a program that
    starts a child and ends: the child was still running three seconds later before, and is gone now.
19. **Held to the engine's own judgement at adoption** (B-318; behind the switch L-702 of pcbx.improve, off by
    default). K-301 showed that the external routers bring more than the own router and lose it afterwards: the
    engine judges the whole board at the end of its stage and takes off what its judge names, coarsely
    (royalblue54l_feather 50 -> 109 open for 419 items; h743_fc 561 items for one neck). A backend's `run()` takes
    an optional ninth argument `judge` - the engine's own question, `judge(candidate path, {"tracks", "vias"})` ->
    the verdict of the call the engine makes at its end, with `take_off`: what the engine's own blame would take
    of the router's copper (INTERFACES 7). `_adopt.salvage` puts it when its own rounds pass and the time covers
    the answer and one more check, takes off the pieces it names (a fence where the break is a cut) and checks
    again - at most three asks; `--backend best` puts it to the WINNER, in the parent. HR-MFG-04 (the teardrop
    flags) is never asked about: the engine sets them itself after it took the board over. Measured inside `pcbx
    route --backend freerouting` on K-301's engine with B-314 (BUILDER numbers, one run each; open connections with
    the switch / without / in K-301): royalblue54l_feather 52 / 55 / 109, public_rp2040_minimal 20 / 23 / 23,
    pic_programmer 6 / 11 / 11, public_motormonster 51 / not run / 60. No hard rule is broken on three of the
    four; public_rp2040_minimal breaks HR-SI-01 in all three columns - K-301's engine does not hold its promised
    plane at its end (B-317, in the tree since, does; a row on that engine was not measured). An ask costs one
    judgement of the engine: 5 to 26 s on these boards;
    public_motormonster needed two (46 s) - the first named HR-PWR-01 / HR-PWR-02 and 59 items went for it, the
    second named nothing but the teardrop flags. A backend keeps back the gate's reserve plus one answer and one
    round, at most 10 % of its limit on top (the first plan starved the router: 252 s of 786 on royalblue).
    What B-314 alone is worth shows in the same rows: royalblue's 109 -> 55 is the gate of B-314 (196 items of 17
    nets go at adoption - 100 tracks below 0.10 mm, 17 narrow runs, 2 tracks under a crystal - and the engine's
    later take-off is 23 items where K-301 had 419).
20. **Guard tracks, not rule areas** (B-318). What a router is to keep clear of - the reference layer under the
    engine's fast tracks, and every layer round a crystal - is laid into ITS COPY as locked tracks of a ground
    net (`_adopt.keep_guards`: under a fast track a guard of the track's own width; round a crystal a fence and
    a hatch of 0.15 mm tracks, 0.25 mm apart; never of a net the router is asked for), the way the thermal
    spokes are held (finding 1). A rule area would say it more plainly, but KiCad
    writes a rule area into the DSN as a keep-out, and a keep-out is not kept (finding 4). The guards exist only
    in the copy: `_common.without_guards` drops an answer track that lies on one, and on the adopted board there
    is no track with a guard's uuid, no new ground track, the nets and zones as given (shown by uuid on the kept
    engine rows of royalblue54l_feather - 412 guards in the copy, 195 of this kind - and public_rp2040_minimal -
    219, 74 of this kind; `TheAdoptedBoardHoldsNoGuard`). On pic_programmer the guards are the whole difference
    of the row: without them the engine's last judgement refuses HR-SI-02 and 22 items of one net go; with them
    nothing is taken off after the backend (11 -> 6 open).
    MEASURED PER TOOL, each call a backend call of its own (no engine process), the guards before the router:
    * public_rp2040_minimal as the engine hands it over (35 nets asked, 17 protected, 219 guards, 300 s):
      Freerouting laid 174 tracks and 33 vias - none across a guard, none nearer than the 0.15 mm class clearance
      (nearest 0.168 mm); fastroute 212 tracks and 33 vias - none across, none nearer (nearest 0.157 mm).
      trouting wrote no board for that input, neither with its three set-ups in 300 s nor with one in 600 s (in
      K-301 `best` did not start it there: it needs 120 s and 113 were left); kicadroutingtools held more than
      1 GB of memory after 86 s there and was not run to its end.
    * the small board with A WALL (synth_led_2layer; a locked fast track laid across the way of +9V, so that the
      short way leads under it, through its reference guards on B.Cu; +9V asked for; 30 guards; 150 s), each tool
      once without the guards and once with them: Freerouting and trouting take the short way without them (one
      track on B.Cu under the fast track each) and go round with them - Freerouting on F.Cu, trouting past a guard
      at 0.225 mm where the clearance is 0.2 mm. kicadroutingtools and fastroute go round on F.Cu either way, so
      for these two the test shows only that the guards do them no harm: nothing across, nothing returned
      (fastroute's +9V was then taken off for two narrow runs, which is the class width, not the guards).
    Not shown for any tool: a board on which the guards close the only way.
21. **Freerouting follows a trace cost per layer - and leaves vias hanging when it does** (B-318 (2); a
    measurement, nothing built). Freerouting 2.6.0 alone, every net of the row's input, 300 s, through the gate;
    a rules file with `(autoroute_settings ... (layer_rule B.Cu ... (preferred_direction_trace_costs N)))` handed
    over with `-dr` (the release calls the flag deprecated: `-de <design>+<rules>` is to replace it). B.Cu is the
    mixed layer that carries the ground on both boards (ground share of the layer on KiCad's fill of the input:
    84.8 % / 83.6 %):

    | Row | Setting | Open after the gate | The gate took off | New track on B.Cu | New vias | Ground share of B.Cu |
    |---|---|---|---|---|---|---|
    | public_rp2040_minimal.route (89 open) | no file | 3 | 0 | 357 mm (32 %) | 50 | 76.7 % |
    | | file, B.Cu as F.Cu | 8 | 18 items of 2 nets (under crystal Y1) | 362 mm (33 %) | 62 | 72.7 % |
    | | file, B.Cu x3 | 29 | 172 items of 21 nets (24 vias left hanging) | 66 mm (9 %) | 48 | 82.8 % |
    | | file, B.Cu x6 | 26 | 179 items of 22 nets (Y1; 21 vias left hanging) | 69 mm (11 %) | 52 | 82.7 % |
    | pic_programmer.route (86 open) | no file | 11 | 40 items of 3 nets (narrow runs) | 845 mm (62 %) | 0 | 76.7 % |
    | | file, B.Cu as F.Cu | 10 | 38 items of 2 nets | 720 mm (53 %) | 2 | 77.6 % |
    | | file, B.Cu x3 | 11 | 49 items of 2 nets | 140 mm (11 %) | 4 | 82.4 % |
    | | file, B.Cu x6 | 10 | 55 items of 1 net | 53 mm (3 %) | 6 | 83.0 % |

    The router obeys: with B.Cu three times as dear its track there falls from a third (rp2040) or a half
    (pic_programmer) of the new length to a tenth, and the ground share of the layer stays above the 80 % a
    promised plane is held to (D-194) where it fell to 73 - 78 % before. On pic_programmer that costs no
    connection. On public_rp2040_minimal the sessions with the dearer layer came back with 24 and 21 vias that
    join nothing on their second layer (none without the file, none with equal costs; the router was at its time
    budget in all four runs); before the gate's round the boards had 6 open connections - the gate takes the
    whole piece a hanging via sits on, 172 and 159 items of 21 and 20 nets, and they end at 29 and 26.
    NOT DONE, for the loop: (a) `layer_costs` for a layer the plan promises as a plane (on today's tree the
    engine's judge takes a third of Freerouting's copper off pic_programmer for that promise: 67 of 188 items
    named at the first ask); (b) a hanging via taken off ALONE - it joins nothing, so its piece can stay; the
    same four vias cost public_rp2040_minimal four nets (13 to 34 items) in every Freerouting row of K-301 and of
    these runs.
22. **How much memory a call holds** (2026-12-02, when the PC ran out of it). RAM held by the whole job, measured
    by tools/job.py: a backend call of its own on public_rp2040_minimal - Freerouting and fastroute about 0.4 GB
    (the trace-cost runs 382 - 395 MB), trouting 0.46 GB with one set-up (0.96 GB with its three, by the process
    tree); kicadroutingtools above 1 GB after 86 s (CHECKER-B measured 1034 MB on public_devobordo, 691 MB on
    stickhub). On the small board all four stay below 0.4 GB. An engine row is another matter: the engine's own
    process held 0.9 - 1.0 GB on public_motormonster and on pic_programmer before a router was counted, 1.26 GB
    as a tree on pic_programmer - so `--backend best`, which runs its programs side by side, needs room for the
    engine and the largest of them at once.
23. **The gate and the engine's judge ask KiCad under two rule sets - and what the gate hands over** (B-318R; with
    the switch L-702 of finding 19). B-318 was measured to pay KiCad twice: every ask of the engine's judge
    started one fill and one check of its own on a candidate the gate's round had just filled and checked -
    public_rp2040_minimal asks of 11 s and 9 s, pic_programmer 14 s and 10 s, where one fill and check of that
    board alone takes 11.9 s and 7.0 s (CHECKER-V2, results/verify/B-318.md). The two runs could not simply be
    shared: the gate fills and checks its candidate beside the COPY's project - the rules in force after
    `pcbx.rules.emit`, the ones the published result carries (INTERFACES 5.6) - and without parity; the judge
    (`pcbx.gate.judge`) stages the candidate beside the INPUT's project and checks it with parity. Read from the
    two kept rows (`_adopt.rules_apart`, no KiCad): on public_rp2040_minimal the copy has one net class more
    (`pcbx_pair_usb_f`, with the clearance its two nets had before) and no rule more; on pic_programmer one class
    more (`pcbx_power_1A0`, the same clearance) and one rule, `pcbx width Net-(D1-K)`, a least track width. Of
    the 39 rows of K-501 the result's rules differ from the input's in LEAST TRACK WIDTHS ALONE on 33; on 4 in
    more (synth_g4_6layer.place / .route: the input is a bare board without a project; public_motormonster.place
    / .route: a pair gap of 0.105 mm below the clearance of 0.2 mm); 2 have no result board; none carries an
    emitted `pcbx clearance`.
    WHAT IS BUILT. Where the two rule sets differ in least track widths alone (`rules_apart` -> `widths_only`: the
    same board set-up; the input's classes and rules as they were and in their order; a rule the copy has more
    holds `track_width` only; every net the same clearance, least via and pair gap on every layer) KiCad's fill
    reads the same under both and its check can differ in `track_width` alone. Then - with the switch on and a
    question that names its project (`ask.context_of`, `ask.parity`) - the gate asks KiCad THE JUDGE'S WAY in
    every round (`checked_by_kicad`: beside the input's project, with parity, filled again) and holds the widths
    the copy asks for ITSELF (`_least_widths`: the break `HR-OUT-03 the least width in force`, in whole
    nanometres as KiCad counts). A round's result carries what was checked - the sha256 of the bytes filled, the
    project, parity, the sha256 of the filled board and of the report as the round made them - and `salvage`
    hands it to the ask; the judge (`pcbx.gate.checked_already`) uses it only where the board's sha256 is that
    of the bytes filled, the filled board and the report are still the files the round made (the checker's gate
    reads both again), every project file beside the filled copy has the sha256 of the judge's own staging, the
    board is filled, parity was asked where there is a schematic, and both checks name the same KiCad (the
    last two conditions are CHECKER-V's, 2026-12-04); its verdict says `after_checked` {used, why}. Only the
    engine's own ask takes a handed-in check: `pcbx check` and the benchmark's check of a published result
    always fill and check the board themselves. Anything else - an emitted clearance, a
    class that changes a clearance, a pair gap, a bare input, a question that names no project - and the gate
    asks KiCad beside the copy's project as before; an ask then pays its own fill and check, as in B-318.
    `salvage` returns "hand_over" {judges_way, why} and `history[n]["culprit_items"]` for every round.
    MEASURED (BUILDER numbers). On the board the backend was given and three kept candidates of each of the two
    rows (0 / 193 / 174 / 110 and 0 / 201 / 188 / 117 new items) KiCad names the same errors, item for item,
    under the copy's rules and under the input's - 0 only under the one, 0 only under the other -, the open
    connections are the same net for net (42 / 19 / 20 / 27 and 56 / 6 / 8 / 17), the zone fills differ by
    0.0 mm2 (6 fills on public_rp2040_minimal, 1 on pic_programmer), and a fill and check takes 3.5 to 6.4 s
    either way. With KiCad on ecc83-pp (`AnEmittedRuleIsHeldAtTheGate`): a piece of track 0.5 mm wide and
    0.889 mm long where the copy asks 0.8 mm is named by KiCad under the copy's rules (1 `track_width`) and not
    under the input's (0); the gate, asking the judge's way, refuses it by `HR-OUT-03 the least width in force`,
    takes that one piece off and adopts the rest. An emitted `pcbx clearance` of 3 mm keeps the gate under the
    copy's rules: KiCad's `clearance` refuses the tracks and nothing is handed over. And the real judge reads the
    round's check: 0 KiCad jobs inside every ask, 2 a round in the gate, and the same verdict (ok, breaks, drc,
    new open nets, hard rules) as from its own fill and check of the same board (2 jobs).
    THE TWO ROWS WITH THE SWITCH ON (BUILDER numbers, 2026-12-05; `pcbx route --backend freerouting`, every KiCad
    job and every ask written down to the millisecond; a KiCad job is inside an ask when it starts between the
    ask's start and its end). public_rp2040_minimal.route: 2 asks of 5.3 s and 3.4 s, 0 KiCad jobs inside either
    (B-318: 2 inside each, 11 s and 9 s); both answers read the gate's own fill and check (`after_checked` used);
    24 KiCad jobs in the whole run, 48.5 s of its 563 s; 19 of 148 connections open, gate ok. pic_programmer.route:
    2 asks of 5.9 s and 2.4 s, 0 KiCad jobs inside either (B-318: 2 inside each, 14 s and 10 s); both answers read
    the gate's fill and check; 20 KiCad jobs in the run, 42.9 s of its 355 s; 9 of 125 open, gate ok. The seconds
    an ask still takes are the judge's own reading of the filled board; no KiCad job is started inside one.

## Numbers (BUILDER numbers, single runs)

Routed % as the benchmark counts it: connections of the board less KiCad's unconnected items after a fill, over
the connections. "New errors": DRC errors above those of the unrouted input. Every adopted result passed the gate.
The runs marked * were made on 2026-12-01 between 07:58 and 08:14 while CHECKER-B's benchmark K-300 ran three
rows side by side on the same PC; a router that the clock cuts gets less done then (kicadroutingtools: the same
first group took 82 s alone and 136 s under that load).

| Backend | Row | Limit | Open after / connections | Routed | New errors | Vias | Wall | What the gate did |
|---|---|---|---|---|---|---|---|---|
| (unrouted input) | public_devobordo.route | - | 95 / 136 | 30.1 % | - | 0 | - | - |
| human original | public_devobordo | - | 0 / 136 | 100 % | 0 | 46 | - | - |
| freerouting * | public_devobordo.route | 150 s | 39 / 136 | 71.3 % | 0 | 31 | 106 s | nothing to take off |
| fastroute * | public_devobordo.route | 150 s | 67 / 136 | 50.7 % | 0 | 18 | 133 s | 258 items of 19 nets off in 2 rounds (ground pour cut) |
| kicadroutingtools * | public_devobordo.route | 300 s | 80 / 136 | 41.2 % | 0 | 3 | 261 s | 3 items off; its second group of 28 nets was ended at its limit |
| kicadroutingtools (alone, 06:10) | public_devobordo.route | 300 s | 45 / 136 | 66.9 % | 0 | 25 | 198 s | nothing to take off |
| trouting * | public_devobordo.route | 150 s | 95 / 136 | 30.1 % | - | - | 164 s | no result: its first set-up was not finished when it had to be ended (the call now ends inside its limit) |
| Freerouting, no limit, no gate | public_devobordo.route | - | 13 / 136 | 90.4 % | 12 (`starved_thermal`) | - | 1932 s | not judged: the raw board |
| (unrouted input) | stickhub.route | - | 128 / 226 | 43.4 % | - | 0 | - | - |
| human original | stickhub | - | 0 / 226 | 100 % | 0 | 87 | - | - |
| freerouting (alone, 05:54) | stickhub.route | 300 s | 14 / 226 | 93.8 % | 0 | 46 | 273 s | the connections of 5 nets off in 2 rounds (`solder_mask_bridge` 0 -> 12) |
| kicadroutingtools (alone, 06:13) | stickhub.route | 420 s | 15 / 226 | 93.4 % | 0 | 70 | 324 s | nothing to take off |
| fastroute * | stickhub.route | 300 s | 74 / 226 | 67.3 % | 0 | 8 | 117 s | 295 items of 29 nets off (GND 2 -> 21 open, `solder_mask_bridge` 0 -> 5) |
| trouting * | stickhub.route | 300 s | 34 / 226 | 85.0 % | 0 | 19 | 68 s | 36 vias in SMD pads: their connections off before the first check; 283 items of 18 nets in all |
| freerouting | ecc83_tube_amp.route | 90 s | 0 / 20 | 100 % | 0 | 0 | 15 s | nothing to take off |
| trouting | synth_led_2layer.route | 240 s | 3 / 9 | 66.7 % | 0 | 0 | 22 s | 3 ground vias in SMD pads off (the raw board had 0 open) |
| (unrouted input) | h743_fc.route | - | 298 / 496 | 39.9 % | - | 0 | - | - |
| freerouting | h743_fc.route | 600 s | 205 / 496 | 58.7 % | 0 | 85 | 471 s router + 61 s gate | of 1313 tracks and 263 vias on 123 nets: 817 items of 95 nets off before the first check (supply regions, HR-SI-08), 87 more after it; 587 tracks and 85 vias kept |

The h743_fc line is the router's result of the run of 07:40 put through the gate as it is now (the gate of that
run, one fix older, ran out of time in its third check and rejected everything - the reason for the fix).
The two "alone" lines of 05:54 to 06:13 were measured before the DSN carried the sizes of the rules and before
the gate's last changes; they are kept because they show the routers without load.

What the numbers say:

- On two-layer boards without supply regions, Freerouting and KiCadRoutingTools close 67 to 94 % in 3 to 5
  minutes with no new DRC error after the gate; the human boards are at 100 %.
- fastroute is the fastest and loses the most to the gate: it cuts the ground pour more often.
- Trouting needs minutes per set-up on a board of 200 pads and puts vias into SMD pads, which the hard rules
  forbid; what is left after the gate was still ahead of fastroute on stickhub.
- On h743_fc two thirds of what Freerouting lays broke the rule about supply regions as it was written; since
  the owner's decision N-023 vias pass where the region stays whole (81 of them stay on or beside the regions
  of its raw board), and what is lost now is lost to the blame for cut ground pours - finding 3 and "Next".

## Next (not done in B-302)

- **The finer blame for a cut pour and for a starved thermal is done** (B-314, findings 12 and 13). What is left of
  it: the fence is found on the fills as they are, not proved by a second fill - where it does not let the pour
  close, a round of KiCad is spent before the moat goes; and under a crystal the 8 connections of h743_fc that
  pass below the first ground plane of the judge's inputs could stay if the gate were told those planes.
- **The ends of an open connection from the copper, not from KiCad's list.** Where the pieces of a net name no
  culprit, `_adopt._open_culprits` still reads the two ends of an open connection from KiCad's DRC report,
  and KiCad names other pairs of ends from run to run (finding 11). `Connectivity.opens()` gives the same
  connections in a fixed order; using it there makes the gate repeat itself in every case.
- **Guard the necks.** What remains of "guard copper over supply regions" after the owner's decision (vias may
  pass through a region): hold only the narrow parts of a region in the routing copy - /3V3_MCU on In3.Cu of the
  H743 is nowhere wider than 0.9 mm, every via in it parts it - so that the router does not lay what the gate
  takes off again. Only if the numbers of K-301 ask for it.
- **Ground pads on boards with an inner ground plane**: leave the outer-layer pours out of the DSN, so that the
  router must connect each ground pad by a via to the plane instead of counting on a pour it then cuts.
- **Visible Autorouter** on a PC with KiCad 10.
- Threads: the defaults of the backends are 3 threads for Freerouting and fastroute and 3 set-ups side by side
  for Trouting - what K-300 measured with three rows side by side, and what a PC shared with other work can
  bear (a time-limited run achieves less when the PC is full: kicadroutingtools' first group took 136 s
  instead of 82 s). What Freerouting gains from its own default of cores - 1 threads on a quiet PC was not
  measured; `max_threads: null` gives it.
