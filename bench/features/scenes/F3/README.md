# F3 scenes - the inward fan-out: `pcbx fanout run` (BUILDER-C, C-718, C-724; B-302's feature F3-2)

Three scenes, each a folder with `scene.json` (the harness's form, bench/features/run.py); one input in
`supply_pins_reach_their_planes/in/`, which the other two name.

| scene | part | expect | what is measured on the result as KiCad fills and joins it |
|---|---|---|---|
| `supply_pins_reach_their_planes` | U3, SOIC-20W, default scope | pass | the ground and the +5V pin each reach a via; every via that hangs on a pad of the part stands under its body; each via touches its net's plane (GND on In1.Cu, +5V on In2.Cu); no part moved; no new DRC error; one document, exit 0 |
| `every_pin_escapes_under_the_body` | U3, `--scope all` | pass | 20 of 20 pins reach a via (100 %), all of those vias under the body, the two supply pins on their planes; no part moved; no new DRC error |
| `no_room_under_a_fine_pitch_part` | U22, TQFP-100 at 0.5 mm pitch, `--scope all` | FAIL | NEGATIVE: the package takes no FULL inward fan-out - `pins_escaped` fails (the measure the scene is about): its 67 signal pins are `unserved` with the table's reason, exit code 0. Since B-308 its 19 ground and +5V pins are tried one by one: 18 of the 86 asked pins reach a via, all 18 under the body (`escapes_inward` passes), `supply_reaches_its_plane` fails with 18 of 19 (U22.100: a track of GND in its way); before B-308 none did (0 of 86, 0 of 19, `escapes_inward` cannot be run). Nothing moved, no new DRC error |

## The input

video_4layer of the benchmark, its ROUTE input (bench/boards/video_4layer/route, copied as it is: the board, the
project, the eight schematic sheets): the designer's placement with every track and via taken off, four copper
layers, the designer's two planes - GND on In1.Cu and +5V on In2.Cu. 499 and more connections are open on it; a
scene asks one part.

## The figures a scene names as its own

- `ref`: the part - chosen from the decision table of the fan-out for this board (knowledge/research/fanout_table.json,
  made by `pcbx fanout table`: U3 `inward`, 7.25 mm free under the body where one via row a side needs 2.18 mm;
  U22 `outward`, a 0.2 mm stub does not pass between its neighbours' vias at 0.5 mm pitch).
- `plane_layers`: {GND: In1.Cu, +5V: In2.Cu} - the two zones the board file itself has on its inner layers (read
  from the board, not from the command's result); U3 has pin 10 on GND and pin 20 on +5V, U22 eight pins on GND
  and eleven on +5V.
- `pins`: "supply" where the command runs in its default scope (the supply and ground pins alone are fanned out, and
  only the pads whose net stands in `plane_layers` are asked); left out with `--scope all` (every pad with a net that
  has another pad is asked: 20 of 20 on U3, 86 of the 100 on U22).
- WHY THE NEGATIVE SCENE ASKS `--scope all` (C-724, 2026-12-07): in the default scope B-308 serves U22's supply and
  ground pins pin by pin (18 of 19) - a scene that asked those alone would fail by ONE pin and say nothing of the
  package. What does not fit under a 0.5 mm TQFP is the FULL fan-out (every pin with its via, the stubs of one row
  between the vias of the other): that is geometry, and the scene stays a negative whatever is done for single pins.
  Looked for and not found on this board: a part with supply pins and no room at all (129 of its 130 supply and
  ground pins are served with B-308; its SOT-23 transistors are no IC for the command).
- `escape_target` 1.0: every asked pin.
