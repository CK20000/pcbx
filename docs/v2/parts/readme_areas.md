## Areas and nudges from the command line

An **area** is a polygon of the board with the parts that belong in it. pcbx places those parts inside it, routes every connection that lies inside it and ends every net that leaves it on an exit on its edge. Then the area is **proven**, and the board-level job takes it for ONE GIANT IC: nothing inside it changes, its exits are its pins. Every command prints one JSON document `{command, ok, exit_code, errors, warnings, result, version}`, writes only its run folder (`--out`, default `<project folder>\pcbx_out\...`) and never the project it was given. The example is one run on the benchmark board pw_foc_drive (`FOC drive v2.1`) as its designer placed it, WITH HIS COPPER TAKEN OFF - areas are made on a board before it is routed -, copied from its files with the paths shortened.

![A proven area drawn as a giant IC](docs/images/f1-area-proven.png)

**1. Define.** `pcbx area blocks <project>` puts every footprint into one functional block and one sheet; `pcbx area select <project> --blocks J4_conn` (or `--sheets`, `--refs`, `--symbols`, `--classes`) names the parts a selection means before anything is written. Then:

```
pcbx area define "FOC drive v2.1.kicad_pro" --id J4_conn --layers F.Cu,B.Cu --blocks J4_conn
     --polygon "120.805,92.63 136.43,92.63 136.43,98.17 120.805,98.17"
```

It writes `FOC drive v2.1.pcbx_areas.json` beside the project and answers `parts: ["C11", "J4"]`, `fixed: ["J4"]` (a connector keeps its place) and one of `guests`: R9 stands on that ground and is not the area's part. A fixed part that a ticked block brings and that stands elsewhere on the board - a test point, a connector - is not the area's part: `fixed_elsewhere` names it. A rule area named `pcbx:<id>` drawn in KiCad is an area too; `pcbx area list <project>` shows both kinds and their `problems`.

**2. Place.** `pcbx area place "FOC drive v2.1.kicad_pro" --id J4_conn --out run_place` - exit 0 after 25 s: `state: "placed"`, `placed: 1` of `to_place: 1`, `parts: [{part: "C11", at: [132.0, 94.0], rot: -90.0, side: "F"}]`, `kept_their_place: [J4]`. What did not fit is in `unplaced`, `over_a_limit` and `break_a_hard_rule`. The run folder is a whole project: the next command is given THAT project.

**3. Prove.** `pcbx area prove "run_place\FOC drive v2.1.kicad_pro" --id J4_conn --out run_prove` - exit 0 after 49 s: `state: "proven"`, `router_count: {connections: 4, joined: 4, open: 0}`, two `pins` on the edge (`net`, `layer`, `at`, `width_mm`, `current_a`, `ok`), `failing: []`. An area that is not proven exits 1, and `failing[]` names each open connection: its `ends`, its `reason` and its `cut` - `between` what, the `room_mm` it has, the `needed_mm` it needs, `at` where. Before it gives up, parts are nudged and the polygon grows over free ground (`nudges`, `growth`; `--no-nudge`, `--no-grow`).

**4. Accept.** There is no accept command. The proof writes the area as `locked: true`, with its pins, into the area file of ITS run folder: going on from that folder accepts it, going back to the folder before rejects it. Prove the next area on the proven project, and the proofs chain.

**5. The board job.** `pcbx area join "run_prove\FOC drive v2.1.kicad_pro" --before "FOC drive v2.1.kicad_pcb" --out run_join` routes the rest of the board with every locked area closed (`--before`: the board as it came - the result is judged against it). `areas[]` says which went in as a giant IC and `why_not`, `exits[]` whether the board's copper met each pin, `connections: {total, open}` counts the board. Here, after 121 s: exit 1 (`open`), 92 of 96 connections closed, 2 of 2 pins met, `nets_open: ["/p+", "1.65v", "Motor out"]`, a row for each open connection in `open_nets.csv`.

![The board joined between two giant ICs](docs/images/f1-board-joined.png)

**A nudge by itself.** `pcbx nudge open <project> --net /SENSE --out run_nudge` routes the open connections of a net and, where a path lacks room, moves the part that bounds it by what is missing. On the scene `bench/features/scenes/F5/nudge_opens_a_path`: `state: "routed"`, `open_before: 1`, `open_after: 0`, and `moves[]` says why C7 went 0.1 mm (`needed_mm: 0.6`, `room_before_mm: 0.5`).

**Exit codes.** 0 done | 1 `open`: a result that names what is open | 2 input | 3 `refused`: KiCad's DRC names a new error | 4 internal | 5 no board outline.

**Switches.** Every command above is part of v2.0.0 but `area reserve`, which answers with its refusal unless the environment names `PCBX_TRY=V2-AREA-RESERVE`. THE EXAMPLE RAN WITH `PCBX_TRY=V2-AREA-GUESTS,V2-FANOUT-FIRST` in the environment - two switches that are in the tree and OFF in v2.0.0. Without V2-AREA-GUESTS the proof of step 3 gives the guest R9's net no pin: it names the pad in `shut_in`, says `sound: false` and does not lock the area, and step 5 then has no giant IC to join.

**What it does NOT do yet.**

- On a board that is ROUTED where the area lies - your finished board - nothing takes the old copper off: `area place` moves no copper with a part and may find no place, `area prove` reads only the copper it lays itself and calls a net `open` that your tracks join. Both say so (`copper_on_the_ground`, a NOTE in the verdict): delete the area's tracks in KiCad first, or start from the board before it is routed.
- No command draws the polygons or runs the whole chain. The benchmark does both with `bench/area_row.py`: a box round each of v1's blocks where its parts stand, proven one after the other, then the join.
- Most blocks of real boards do not prove yet - 2 of 15 in our measure, and a controller's block fails at its own pins (third picture). Such an area is no giant IC: it stays open ground, and where no area is one the board is v1's own run.
- An area whose proof waits for vias, or that is not sound (a guest's pad that no pin serves), is no giant IC either.
- A nudge moves a part by at most 1 mm and never the copper of another net. `pcbx route` does not nudge by itself: `nudge open` is called by hand.

![An area that did not prove, with what fails](docs/images/f1-area-not-proven.png)
