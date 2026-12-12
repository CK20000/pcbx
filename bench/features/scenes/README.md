# The scenes' inputs - where each comes from, and the licence of a copied board (BUILDER-C, C-731; D-089)

Every scene folder that holds an `in/` says in ONE line of its `scene.json` where that input comes from:

    "source": {"from": the folder of the tree its files are copied from | null (written for the scene),
               "board": "boards/<name>" - the registry's board a file of the input is, or was made from | null,
               "whose": whose that board is, as far as the tree says | "pcbx's own",
               "licence": a licence file of that board folder | null (the folder holds none),
               "changed": {a file of in/: what it is}}

`changed` names the scene's own files (the area it asks) and the copied files that were changed for the scene; every
other file of `in/` is the file of the same name under `from`, BYTE FOR BYTE - `bench/tests/test_features.py`
(`WhereAnInputComesFrom`) holds each line against the files, so 'copied as it is' is proven and not said. A scene
without an `in/` names the input of a scene that has one. The harness (`run.py`) does not read the line.

## The boards the inputs come from

| board folder | whose | its licence file | the scenes that hold a file of it |
|---|---|---|---|
| `boards/public_rp2040_minimal` | Raspberry Pi Ltd and Tommy Gilligan - https://github.com/tommy-gilligan/RP2040-minimal-design @ 7a3e5234447a (`boards/SOURCES.md`) | `LICENSE.txt` (BSD 3-Clause) | F1 `place_mcu_block_real_board` (the bench's place input, as it is) |
| `boards/system76_launch` | System76 - https://github.com/system76/launch @ 04dc963adad4 (`boards/system76_launch/SOURCE.json`) | `LICENSE.md` (GNU GPL version 3) | F4 `superspeed_pairs_get_their_bumps` (as it is; `no_room_for_a_quad_spi_net` names it) |
| `boards/royalblue54l_feather` | Lord's Boards, by the board's title block (RoyalBlue - nRF54L15, rev 0.0.1, the Open Hardware logo); KiCad's demo `royalblue54L_feather`, tag 9.0.6 (X-906) | NONE yet (at its source: CERN-OHL-P v2) | F2 `plane_under_every_via`, `no_plane_over_a_zone_of_the_board` (the board changed: zones taken off; `a_zone_of_the_board_stands` names the second) |
| `boards/video_4layer` | KiCad's demo project `video`, tag 9.0.6 (X-906; its title blocks: Kicad EDA, rev 2.0B, 'KiCad demo') | NONE yet (at its source: CC BY-SA 4.0, KiCad's LICENSE.README) | F3 `supply_pins_reach_their_planes` (the bench's route input, as it is; the other two scenes of F3 name it) |
| `boards/stickhub` | Stefan Hamminga (https://rbts.co), by the board's title block; KiCad's demo `stickhub`, tag 9.0.6 (X-906) | NONE yet (at its source: CC BY-NC-SA 4.0 with a commercial-use exemption - NON-COMMERCIAL) | F4 `pairs_as_designed_stand_inside` (as it is; `lengths_are_kicads_own` names it) and `the_route_tunes_a_superspeed_pair` (its project file alone, name and sheet list changed) |
| `boards/h743_fc` | the owner's own design (`boards/SOURCES.md`: copied from his design folder) | NONE - his to give | F2 `regions_share_a_layer`, `region_follows_a_moved_via` (the board changed: zones taken off, regions built, vias moved; `via_no_region_can_reach` names the first) |
| `boards/synth_led_2layer` | the owner's own: a synthetic fixture of his earlier project (its title block: 'synthetic test fixture - tools/make_synth_boards.py') | NONE - his to give | F6, ten scenes (the board itself, and the bench's place and route inputs, as they are) |

pcbx's own: `pcbx/tests/fixtures/a` and `pcbx/tests/fixtures/c` (F1's eight other scenes, F5's three, F6
`no_outline_document`) and the board written by hand for F4 `the_route_tunes_a_superspeed_pair`.

## What cannot travel yet

A scene whose board folder holds NO licence file stands in ONE of two lists of the test, and both may only shrink
(17 scenes on 2026-12-09, all of them `NOT_CLEARED` then; since C-736, 2026-12-10: `READ_AT_THE_SOURCE` five - F2 two,
F3 one, F4 two - and `NOT_CLEARED` twelve - F2 two, F6 ten):

- `READ_AT_THE_SOURCE` - the board is a demo project of KiCad's own tree, byte for byte: the scene's `whose` names
  KiCad's folder, the tag and the licence that stands there, as X-906 read it. What is still missing is the licence
  FILE in the board folder: a folder that gets it makes the test fail until the scene's `licence` names the file and
  the scene leaves the list.
- `NOT_CLEARED` - the owner's own boards: whether and under which licence they leave is his word, and nobody writes a
  licence for them. Such a scene cannot go to another repository as it is.

- `boards/royalblue54l_feather`, `boards/video_4layer`, `boards/stickhub` were copied on 2026-12-01 from the owner's
  local folder of test boards (`boards/SOURCES.md`): no origin and no licence is recorded in the board folders.
  THE COORDINATOR READ THEM AT THEIR SOURCE on 2026-12-09 (card X-906; `work/COORDINATOR/x906/FOUND.md` has the links,
  the commit, the files and the hashes): the three are demo projects of KiCad's own source tree, BYTE FOR BYTE the
  tag 9.0.6 (sha256 of the board file against GitLab's). KiCad's LICENSE.README: 'Licensed under CC BY-SA 4.0: - All
  the demo files provided in demos/*' - that holds for `video`; two demos carry a file of their own:
  `stickhub/LICENSE.md` = CC BY-NC-SA 4.0 with a commercial-use exemption (NON-COMMERCIAL: put to the owner),
  `royalblue54L_feather/LICENSE` = CERN-OHL-P v2. The five scenes SAY this in their `source` line (`whose`: KiCad's
  folder, the tag, the licence at its source) and stand in `READ_AT_THE_SOURCE` with `licence: null` until the licence
  FILES stand in the board folders (X-906's record lays them, with a SOURCE.json a folder); then the test fails for
  them until each names its file.
- SHARE-ALIKE: a scene input that is a CHANGED copy says what was changed - the `changed` field of its `source` line
  is that statement (F2's two RoyalBlue boards: zones taken off, the file saved again by KiCad; the project file one
  line more). These three and h743_fc have travelled in the public repository since v1.0.0 as
  `bench/boards/<name>/{place,route}` (the coordinator's check of the tag): nothing new leaves with the scenes.
- `boards/h743_fc` and `boards/synth_led_2layer` are the owner's own: no third party's licence travels with them,
  and whether and under which licence they leave is his word.
