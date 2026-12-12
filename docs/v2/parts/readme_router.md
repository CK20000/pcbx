## Power regions and the inward fan-out from the command line

A **region** is the copper of one supply rail on an inner layer, shaped from the rail's own vias; the **inward fan-out** gives an IC's pins their vias under its body. Every command prints one JSON document `{command, ok, exit_code, errors, warnings, result, version}`, writes only its run folder (`--out`: under `<project folder>\pcbx_out\`, or outside the project) and never the project it was given; the result is a whole project in `<out>\candidate\`, KiCad's fill of it in `<out>\judge\`. The examples are runs of 2026-12-10 on the features' own scenes, the paths shortened: the owner's H743 flight controller with its supply zones taken off the inner layers and his vias left (`bench/features/scenes/F2/regions_share_a_layer`), and KiCad's demo `video` without a track (`bench/features/scenes/F3/supply_pins_reach_their_planes`).

**1. Which layer carries what.** `pcbx power layers H743_FC.kicad_pro` - exit 0 after 9 s. `layers[]` gives every copper layer its `role` and `reason`: In1.Cu and In6.Cu `gnd_plane`, In3.Cu `power_regions` with its eight `rails`, the rest `signal`. `rails[]` says for each supply net its `amps`, the `width_mm` they need, and `as`: `plane`, `region` or `track`, with the `reason` - `/10V_VTX`: `1.2 A needs a 0.903 mm track on 15.2 um copper (IPC-2152, 10 K ...): 5 routing channels wide (3 or more) - a region`. `agreement` holds the choice against the designer's own board (`layers: {same: 6, of: 6}`).

**2. Build the regions.**

```
pcbx power build H743_FC.kicad_pro --out run_build        (--nets a,b: only these rails)
```

Exit 1 (`open`) after 118 s: seven `zones[]` on In3.Cu (`net`, `layer`, `priority`, `outline`), and in `rails[]` for each rail its `terminals` and how many are `covered` - 95 of 97 here (/5V_BEC 18 of 18, /3V3_MCU 28 of 29, /10V_VTX 5 of 6). `uncovered[]` names each via left out with its `reason` and its `cut`: `via@132,114.975` of /10V_VTX, `no way to its tree at 0.25 mm`, `room_mm: 0.1186` of `needed_mm: 1.0`, `between: ["net:/VBAT_PAD", "net:/MCU/BOOT0", "net:/GND"]`. `judge` is KiCad's own fill and DRC of the result: `errors_new: {}`, `rails.<net>: {pieces, terminals, in_fill, filled_mm2}`, and `necks`, every neck against the current through it - `below: ["/5V_BEC@In3.Cu", "/VBAT_PAD@In3.Cu", "/Power/10V_RAW@In3.Cu"]`, each region with its `said`: `3 A to 17 end(s) need 2.33 mm (IPC-2152 for that current) and are cut off from the source at 2.33 mm ...`. A rail of the plan that has no via yet is a warning, not an error: `/EXT_5V on In3.Cu: no via or through-hole pad of this rail stands on the layer yet: no region is drawn (fan out or route first)`.

**3. Follow.** After vias moved, `pcbx power follow H743_FC.kicad_pro --out run_follow` joins what stands bare to its region and gives up no copper (the scene `region_follows_a_moved_via`: pcbx's regions, two vias moved by 1 mm). Exit 1 after 80 s: `follow.said: "2 terminal(s) joined to their regions as they stand; 2 terminal(s) stand in no region"`; `extended[]` is each corridor - `via@164.466,116.259` of /5V_BEC: `width_mm: 0.8`, `needed_mm: 0.8`, `necked: false`, `length_mm: 0.6`; the one of /3V3_MCU goes `through: ["/5V_SYS"]` and names in `rejoined` the via of that rail it joined again.

**4. The fan-out table.** `pcbx fanout table video.kicad_pro` - exit 0 after 16 s: `footprints: 12`, `verdicts: {inward: 7, inward_via_in_pad: 0, exposed_pad: 0, dog_bone: 0, outward: 5}`, and a row for every IC with the numbers behind its verdict. U3, a SOIC-20W: `pitch_mm: 1.27`, `free_mm: [7.25, 12.03]`, `needs_mm: 2.179`, `vias_fit: 20`, `verdict: "inward"`, `reason: "fits inward: 1 via row of 0.889 mm vias ... the free room under the body is 7.25 mm, 2.18 mm needed"`.

**5. Lay it.** `pcbx fanout run video.kicad_pro --ref U3 --out run_fanout` - exit 0 after 153 s: `scope: "supply"` (the pins on supply and ground nets), `totals: {pins: 2, served: 2, vias: 2, unserved: 0}`; `parts[].vias[]` has each via (`pad: "U3.10"`, `net: "GND"`, `at`, `needs: "gnd_plane"`, `in_pad: false`) and `stubs[]` its track (`layer: "B.Cu"`, `width_mm: 0.2`); `judge: {filled_by: "kicad", errors_new: {}}`; `taken_back: []` - a via KiCad's fill cuts off its plane would be named there. With `--scope all`: 20 of 20 pins, 20 vias, 181 s. Without `--ref`: every IC of the board. A pin that gets no via says why - on the owner's esc_rev1: `unserved[]: {pad: "U1.6", net: "3V3", reason: "no via site under the body: region_reach by the region of 3V3 cannot come here", first_failed, tried[]}`, with one warning a part: `U1: 1 of 2 pins found no site under the body (inward): they fall to v1's escape outward`.

**Exit codes.** 0 done | 1 `open`: a terminal no region covers, an open connection on a rail, a fill in pieces, a neck below its current, a new DRC error | 2 input.

**Switches.** `power layers | build | follow` (V2-POWER-REGIONS) and `fanout table | run` (V2-FANOUT-INWARD) are part of v2.0.0; so is, inside `pcbx route`, V2-POUR-STITCH (the vias a pour owes for its current). In the tree and off - `PCBX_TRY=<name>,<name>` in the environment tries them for one run: V2-REGION-MARGIN (a second zone over a lean region), V2-POUR-REJOIN (a parted pour joined again by a via), V2-FANOUT-FIRST (the fan-out and the regions under its vias inside `pcbx route`, before the router), V2-NUDGE-FANOUT (a two-pad part in a pin's way is moved). `fanout run --in-pad | --no-in-pad`: default what the manufacturing profile says.

**What it does NOT do yet.**

- A region comes only where vias or through-hole pads of its rail stand. For a rail that has none yet `power build` draws nothing, and says so in `warnings`.
- The fan-out before the regions does not always help: on the owner's esc_rev1 as the router gets it `fanout run` serves 10 of 34 pins, all ten on GND - no pin of 3V3, 5V or 12V gets a via (12 of the 24 left: `region_reach`), and `power build` on that candidate draws no region.
- A neck too narrow for its current is reported (`necks.below`), not widened: the margin is off.
- No command runs fan-out, regions and route as one chain; `pcbx route` does so only with V2-FANOUT-FIRST - off: alone it gained one benchmark row and lost one.
- Signal balls of an array get no dog bone.
- A rail's current is never guessed: without one in `<stem>.pcbx.yaml` its copper is laid at the least width of its class and no neck is judged (a warning says so).
- Length tuning inside the route stage is off (V2-MEANDERS).
