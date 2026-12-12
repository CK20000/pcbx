# F4 scenes - length and skew: `pcbx tune` (BUILDER-C, C-727 and C-730; the features F4-1 B-401, F4-2 B-402, F4-3 B-403, the geometry C-610)

Five scenes, each a folder with `scene.json` (the harness's form, bench/features/run.py). THE FIRST TWO (C-727) run
on the commands of B-403 behind V2-LENGTH-TUNE, kept: they measure a length group inside its tolerance and pcbx's
own lengths - no meander is laid in either; their one input stands in `pairs_as_designed_stand_inside/in/`, which
the other names. THE THREE OF B-402 (C-730) are the scenes in which meanders ARE laid: `pcbx tune run` on a board
with groups outside their tolerance, its NEGATIVE scene (a bus with no room: its nets are named with the length
they miss, and the measure says FAIL - the scene expects that), and the step inside `pcbx route` (switch
V2-MEANDERS, which the scene names itself: it is not kept yet). With them F4 has its three scenes and a negative
one.

| scene | command | expect | what is measured on the result as KiCad counts it |
|---|---|---|---|
| `pairs_as_designed_stand_inside` | `tune run {project} --out {out}` | pass | every one of the board's eight USB pairs inside 3 mm of skew by KiCad's DRC under the scene's own rules (`within_tolerance usb_up`, `usb_1` .. `usb_7`); no part moved; no new DRC error; one document, exit 0 |
| `lengths_are_kicads_own` | `tune length {project}` | pass | the same eight verdicts on the input's own copy, and `pcbx_length_equals_kicad`: the length pcbx prints for each of the sixteen nets is the length KiCad's DRC counts, within 0.001 mm; one document, exit 0 |
| `superspeed_pairs_get_their_bumps` | `tune run {project} --out {out}` on the designer's system76_launch | pass | MEANDERS ARE LAID: the four USB 3 SuperSpeed pairs to the USB-C sockets, routed 0.22 to 0.43 mm apart, stand inside 0.15 mm by KiCad's count after one to four low bumps on the shorter line (`within_tolerance ss_rx1`, `ss_rx2`, `ss_tx1`, `ss_tx2`); no part moved; no new DRC error; one document; exit code 1 (the Quad-SPI bus of the same run: the negative scene) |
| `no_room_for_a_quad_spi_net` | the same board and command | FAIL | NEGATIVE: each signal of the Quad-SPI bus of the flash U24 may be 8.94 mm from its clock /QSCK - the BASE of the group; the select is left out - and /QD1 and /QD2 are routed 13.40 and 9.19 mm from it (KiCad's own count: the clock 4.10 mm, /QD1 17.50, /QD2 13.29); the clock has no room on its short stretches, so the bus KEEPS WHAT IT HAD and says so; `within_tolerance qspi` fails by KiCad's own count, net by net against the clock (the measure the scene is about); exit code 1 |
| `the_route_tunes_a_superspeed_pair` | `route {project} --out {out} --no-images --time-limit 300`, switch V2-MEANDERS | pass | THE STEP INSIDE THE ROUTE: on a board of the scene's own (30 x 20 mm, four layers, a ground plane on In1.Cu, two parts and two SuperSpeed pairs, one pad of each pair 0.9 mm farther out) `pcbx route` lays the four nets (17.65 and 18.55 mm a pair), the step lengthens the shorter line of each pair by one bump (to 18.475 mm) before the judge is asked, and both pairs stand inside 0.15 mm by KiCad's count (`within_tolerance sstx`, `ssrx`); no part moved; no new DRC error; one document, exit 0 |

## The inputs

- StickHub as its designer routed it (boards/stickhub, copied as it is: the project, the board, the one schematic
  sheet): a seven-port USB 2.0 hub on two copper layers - the upstream pair `/D+` `/D-` and seven downstream pairs
  `/U1D+` `/U1D-` .. `/U7D+` `/U7D-`, every one routed through. In `pairs_as_designed_stand_inside/in/`.
- system76_launch as its designer routed it (boards/system76_launch, copied as it is: project, board, three
  schematic sheets, the designer's .kicad_dru, the two library tables) - in `superspeed_pairs_get_their_bumps/in/`,
  which the negative scene names.
- `the_route_tunes_a_superspeed_pair/in/ss_pair.kicad_pcb` and `.kicad_pro`: written by hand for the scene (the
  project file is StickHub's with its name changed: Default class 0.15 mm clearance and track, vias 0.5 / 0.3 mm).
  Parts U1 at (15, 20) and J1 at (33, 20), each with four SMD pads 0.4 mm square at 0.8 mm pitch and a
  through-hole ground pad; J1's pads 2 and 3 stand 0.9 mm farther out; a ground zone on In1.Cu over the whole
  board.

## The figures a scene names as its own

- `groups`: the eight pairs by their net names, each `pair_skew` with `tolerance_mm` 3.0. The harness writes ITS
  OWN rules from this list (bench/features/measures.py `length_rules`: one skew rule a group over the net names,
  and a probe rule that makes KiCad print the length it counts for every net) - nothing of what pcbx wrote into
  its copy is read. 3 mm is pcbx's own figure for a USB 2.0 pair on this board (`pcbx tune groups`, the reason of
  every group): 25 ps - Intel's High Speed USB Platform Design Guidelines rev 1.0, section 5.1, a pair mismatch
  of at most 150 mil - are 4.47 mm at the board's 5.5891 ps/mm on F.Cu; knowledge/preferences.yaml `routing.usb`
  caps a USB pair at 3 mm, the smaller of the two.
- What stands on the board (pcbx's lengths, `pcbx tune run` of 2026-12-08): the pairs differ by 0.097, 0.009,
  1.133, 0.034, 0.001, 0.020, 0.017 and 0.067 mm - the widest, `/U2D+` `/U2D-`, by 1.13 mm of its 3.
- `lengths_file` / `lengths_key` (`lengths_are_kicads_own`): the command's one document, `result.lengths` - pcbx's
  length of every net with a track; the harness holds the sixteen nets of the groups against KiCad's count.
- 0.15 mm (the three scenes of B-402): pcbx's figure for a USB 3.x SuperSpeed pair where F.Cu's delay is
  5.5891 ps/mm - 0.85 ps, an intra-pair skew of at most 5 mil (TI SPRAAR7 appendix A; TI SLLU149). A pair that is a
  LEG of a lane cut by series parts (system76_launch's two TX pairs, before and behind their capacitors) has a share
  of it - 0.07 mm a leg (B-415) - and is held to the sum over its lane's legs, the lane's 0.15 mm (B-418): the
  scene's 0.15 mm is the lane's for them, the other leg of each taking 0.000 and 0.002 mm of it.
- 8.94 mm (`no_room_for_a_quad_spi_net`): its figure for a Quad-SPI bus there - 50 ps between each signal and the
  clock (AMD UG583, 'QSPI').
- `base`, `compared` and `left_out` (the same scene's group `qspi`: `"base": "/QSCK"`, `"compared": "base"`,
  `"left_out": ["/~{QCS}"]`; K-035): A CLOCKED BUS IS JUDGED AGAINST ITS CLOCK. For a group that names its `base` and
  is `compared: base` (the default where a base is named) the harness writes NO skew rule - KiCad's `skew` holds
  every net of a rule against the rule's LONGEST net, which on a bus is whatever runs farthest, not the clock - and
  `within_tolerance` holds each net of the group against the base's own length, either way, by the lengths KiCad
  counts for both under the probe rule: its value is the largest |net - base|, allowed `each net within 8.94 mm of
  /QSCK`, and on a fail every net outside is named with its signed distance. THE LANES OF A PORT ARE NOT SUCH A
  GROUP: their budget is between ANY two lanes, so a group of lanes says `"compared": "longest"` (pcbx's own word
  for it in `pcbx tune groups`) and is judged as before, base or no base. A net in `left_out` (the select: not timed
  against the clock; a name, or a row `{"net", "why"}` as pcbx writes it) is in no rule and no verdict; its length is
  shown where KiCad prints one (`left_out_mm`), it need not be routed and is not asked of pcbx. `nets` holds the base
  and at least one net more; a base that is no net of its group gives no verdict. A group WITHOUT a base (every
  pair here) is judged as before: KiCad's skew rule and the spread of its nets.
- Measured 2026-12-08 on B-402's record: `superspeed_pairs_get_their_bumps` pass in 149 s,
  `no_room_for_a_quad_spi_net` fail as expected in 168 s, `the_route_tunes_a_superspeed_pair` pass in 210 s
  (BUILDER-C's jobs of 08:36 and 09:00, again on the third record 11:22; CHECKER-2's own run for his PASS of
  16:27: 3 of 3 as expected).

## Run

    python bench/features/run.py run --feature F4 --no-write
    python bench/features/run.py run --feature F4 --engine <a copy with a candidate> --scenes <that copy>/bench/features/scenes
