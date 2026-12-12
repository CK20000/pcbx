# F2 scenes - the power regions of `pcbx power build` and `pcbx power follow` (BUILDER-C, C-713 and C-714; B-202's feature F2-2)

Changed 2026-12-08 by BUILDER-B with the coordinator's hand (task B-316: a zone pcbx did not draw is never given up): the input of `plane_under_every_via` has the designer's GROUND zone taken off In3.Cu as well - its one multi-layer zone of GND (F.Cu, B.Cu, In1.Cu, In3.Cu, In5.Cu, In6.Cu) lost that layer and its one fill there, nothing else in the file is touched - so that the scene measures the PLAN on a layer without zones, as it means to; and `no_plane_over_a_zone_of_the_board` beside it keeps the input as it was (the ground zone on In3.Cu) and asks for what must not be done; `a_zone_of_the_board_stands` runs on that same input and forces what a negative scene can only report - the harness takes a negative scene as expected as soon as ONE of its named measures fails, whatever the others say.

Six scenes, each a folder with `scene.json` (the harness's form, bench/features/run.py); four inputs in `in/`.

| scene | input | expect | what is measured on KiCad's own fill |
|---|---|---|---|
| `plane_under_every_via` | RoyalBlue54L-Feather | pass | VDD, the only rail of In3.Cu, is a plane: 13 of 13 vias under its copper, one piece, no neck below 0.1 mm; no new DRC error; one document |
| `regions_share_a_layer` | H743_FC | pass | four of the rails that share In3.Cu, every via of each under its rail's copper (/5V_BEC 18, /VBAT_PAD 20, /5V_SYS 15, /Power/10V_RAW 7), each region one piece, no neck below 0.2 mm; the two bare vias of the other rails are named; no new DRC error; one document |
| `via_no_region_can_reach` | H743_FC (the input of `regions_share_a_layer`) | FAIL | NEGATIVE: every via of /10V_VTX and /3V3_MCU is asked for - one via of each cannot be reached (5 of 6, 28 of 29): `region_under_every_via` fails for both, and both vias are named in `uncovered` |
| `no_plane_over_a_zone_of_the_board` | RoyalBlue54L-Feather WITH its designer's ground zone on In3.Cu | FAIL | NEGATIVE (B-316): VDD is asked under a plane on In3.Cu, where the board's own ground zone lies - a zone pcbx did not draw is never given up: NO plane is laid (`region_under_every_via VDD@In3.Cu` fails, 0 of 13), the 13 vias of VDD are named in `uncovered` as not served, the command ends `open`, and the ground's fill on In3.Cu stands as it came (every ground via under it, one piece, no neck below 0.127 mm); no new DRC error; one document |
| `a_zone_of_the_board_stands` | the input of `no_plane_over_a_zone_of_the_board` | pass | (B-316) what the negative scene can only report is FORCED here: after `pcbx power build` the ground's fill on In3.Cu is one piece with every ground via under it and no neck below 0.127 mm, the 13 vias of VDD are named in `uncovered`, the command ends `open`; no new DRC error; one document |
| `region_follows_a_moved_via` | H743_FC with pcbx's regions, two vias moved | pass | `power follow`, asked of ALL SEVEN rails of In3.Cu: every via the input has under its rail's copper is under it after the follow, and the two moved vias too (/5V_BEC 18, /5V_SYS 15, /Power/10V_RAW 7, /VBAT_PAD 20, /Power/5V_AUX 2: all; /3V3_MCU 28 and /10V_VTX 5 by name - one via of each was bare before and stays named), each region one piece, no neck below the zone's least thickness (0.2 mm, /Power/5V_AUX 0.1 mm); every bare via named; no new DRC error; one document |

## The inputs

A board that came with its vias, the designer's supply zones taken off: exactly the inputs the CHECKER measured B-202
on (work/CHECKER/verify/b202_measure.py, 2026-12-07; its folders `b202_measure_h743_work/h743_fc/in` and
`b202_measure_two_work/royalblue54l_feather/in`, copied without the `.kicad_prl`). KiCad's own Python made them from
the registry's boards (`boards/h743_fc`, `boards/royalblue54l_feather`): every zone of the rails `pcbx power layers`
names was taken off the INNER layers, the vias and everything else stay where the designer put them -

- H743_FC: nine zones removed - /3V3_MCU, /Power/10V_RAW, /5V_SYS, /10V_VTX, /VBAT_PAD, /5V_BEC on In3.Cu and the
  three local strips of /VBAT_PAD (two) and /3V3_MCU on In4.Cu; 40 zones on the outer layers stay. The input has 43
  open connections, all on these rails; KiCad's DRC names no error on it.
- RoyalBlue54L-Feather: the one VDD zone on In2.Cu and In4.Cu removed; 7 zones stay. 11 open connections on VDD;
  the board's own DRC errors (clearance, courtyards, copper to edge, drill) are the designer's and must not grow.

- H743_FC for `power follow` (`region_follows_a_moved_via/in`): the CHECKER's folder
  `b202_measure_h743_work/h743_fc/moved` - the board above AFTER `pcbx power build` (pcbx's own seven regions on
  In3.Cu), and then one via of /5V_BEC moved from 163.5, 116.0 to 164.466, 116.259 and one via of /3V3_MCU moved
  likewise (to 157.849, 91.638), each with a link track on F.Cu so that its copper still hangs together. Both
  stand bare beside their regions in the input. Under their rail's copper as KiCad fills the INPUT (the harness's
  own functions, the project's rules): /5V_BEC 17 of 18, /3V3_MCU 27 of 29, /10V_VTX 5 of 6, /5V_SYS 15 of 15,
  /Power/10V_RAW 7 of 7, /Power/5V_AUX 2 of 2, /VBAT_PAD 20 of 20 - the bare ones are the two moved vias and the
  one via of /3V3_MCU (147.7, 119.45) and of /10V_VTX (132.0, 114.975) no region could reach when they were built.
  The scene asks the follow for all of these and the two moved ones: `must_cover` of /3V3_MCU and /10V_VTX names
  them one by one, the other five rails are asked for every via. The scene's measures on the input AS IT STANDS
  (`run.py measure <scene> --board in/H743_FC.kicad_pcb`, no follow) fail on the two moved vias.
  The scene asks ALL SEVEN rails for every via they had, because a follow can give up copper elsewhere: the
  command as it first stood covered the two moved vias and took the copper from four vias that had it
  (/3V3_MCU 27 -> 26 of 29, /Power/5V_AUX 2 -> 0 of 2: BUILDER-A's cross-check of C-714; mended by B-204, the
  follow keeps and extends).

The owner's currents of the H743's rails stand in knowledge/boards/H743_FC.yaml (pcbx reads it by the board's stem).

## The figures a scene names as its own

- `width_mm` of a rail: the registry's record `zone.min_thickness(net, layer)` for the input (`pcbx params
  <project> --short`: 0.2 mm for six of the H743's rails on In3.Cu, 0.1 mm for /Power/5V_AUX there and for VDD) -
  the least thickness of the region's fill, what F2-2 holds: the measure `no_neck_below_width <rail>` (K-014; it
  was printed as `carries_its_current <rail>, one width`) says that no neck between the rail's ends is narrower.
  It is no current. The width a rail's CURRENT needs through each neck (`source`, `terminals`, `widths` of
  `f2_regions`: the measure `carries_its_current`, D-025) is F2-3's and gets its own scenes with B-203.
- The pass scene of the build on the H743 names the four rails without a bare via: asked for EVERY via,
  `no_neck_below_width` cannot be run on a rail whose fill leaves a via bare, and a scene that could not run is
  never a pass. The two rails with one unreachable via each are the NEGATIVE scene's.
- Exit code 1 (`open`) is taken on the H743: the command says so for the two vias it names and for the necks.
- `must_cover` of the follow scene: the vias KiCad's fill of the INPUT covers (read with the harness's own
  `islands_of` / `via_shape`, never from the command's result) and the moved via of the rail. With `must_cover`
  the NAMED ends are the ones asked (K-014): the neck is looked for between them, and the one via of /3V3_MCU and
  of /10V_VTX that stays bare does not stop the measure - a named end that is bare does.

Tried through the harness (with K-011's fill under the project's rules) before they were handed in: see the task's
result for the run and each measure.
