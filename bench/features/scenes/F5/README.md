# F5 scenes - the smallest move that opens a path: `pcbx nudge open` (BUILDER-C, C-716 and C-717; A-501's feature F5-1)

Three scenes, each a folder with `scene.json` (the harness's form, bench/features/run.py) and its input in `in/`.

| scene | input | expect | what is measured, from the two boards as KiCad reads them |
|---|---|---|---|
| `nudge_opens_a_path` | a neck 2.22 mm high, C7 beside the path of /SENSE | pass | KiCad counts fewer open connections of /SENSE than on the input (PATH FIRST); C7 moved no farther than 1.0 mm, not turned, not flipped; no other part moved; no new DRC error (SPACE SECOND); one document, exit 0 |
| `nudge_is_the_smallest_move` | the first board with C7 0.05 mm lower: 0.05 mm are missing above it | pass | the move is no larger than what the path lacks, rounded up to the placer's grid - C7 by 0.05 mm at most (the scene's limit; the owner's 1.0 mm is not asked here); fewer open connections of /SENSE; no other part moved; no new DRC error; exit 0 |
| `neck_too_narrow_for_a_nudge` | the same board with a neck of 1.90 mm | FAIL | NEGATIVE: no move can open the path - `path_gained` fails (as many open connections of /SENSE as before), nothing moved, no new DRC error; the command says `open` with exit code 1 |

## The inputs

BUILDER-A's fixtures of A-501, byte for byte: `pcbx/tests/fixtures/a/nudge_blocked.*` and `nudge_narrow.*` (how they
were made: `pcbx/tests/fixtures/a/make_nudge_scene.py` - KiCad's own code moved the parts of the fixture
c/place_loop and wrote the boards). A board of two halves joined by a neck; U1 on the left half, R1 on the right
one; the one connection of /SENSE (U1.7 - R1.1) has to pass the neck, where a two-pad part stands on each side of
the board (C7 on the front, C6 on the back). The board edge keeps copper 0.5 mm away.

The input of `nudge_is_the_smallest_move` is nudge_blocked with C7 moved from 125.0, 120.0 to 125.0, 120.05 by
KiCad's own code (pcbnew: SetPosition, SaveBoard - as the fixtures themselves were made); nothing else differs.
The neck's edges lie at y = 118.89 and 121.11; the pads of C7 are 0.62 mm high, so their copper then ends 0.85 mm
below the upper edge (0.80 mm in the fixture as it stands, where 0.10 mm are missing and the move is 0.10 mm).

## The figures a scene names as its own

- `limit_mm` 1.0: the registry's record `nudge.passive_max` - the owner's standing approval for what recovery may
  move without asking (knowledge/preferences.yaml placement.nudges.passive_move_max_mm, his layout notes). How far
  the part really moves is the command's (what the cut lacks, rounded up to the placer's grid): the measure only
  holds it under the limit.
- `limit_mm` 0.05 in `nudge_is_the_smallest_move`: what the path lacks there, from the board and the registry - a
  track of /SENSE above C7 needs 0.2 mm (route.track_width) + 0.2 mm to the pad (route.clearance) + 0.5 mm to the
  board's edge (fab.copper_to_edge) = 0.9 mm, 0.85 mm are free, 0.05 mm are missing - rounded up to the grid a
  nudged part lands on (nudge.step, 0.05 mm): one step.
- `may_move`: C7 alone in the two pass scenes (the part that bounds the cut); nothing at all in the negative one.
- `net`: /SENSE - the connection the nudge is asked for; `path_gained` counts KiCad's open connections of that net.

A nudge inside the proof of an area (`pcbx area prove`, where a part of the area gives way) has its scene with F1:
`F1/prove_nudge_decides`.
