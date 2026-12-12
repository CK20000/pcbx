# F1 scenes - parts placed inside an area, and the area proven: `pcbx area place`, `pcbx area prove` (BUILDER-C, C-711 and C-712; A-102's and A-103's features F1-2 and F1-3)

Nine scenes, each a folder with `scene.json` (the harness's form, bench/features/run.py) and its input in `in/`.
Three place parts into an area, six prove a placed area. Four of the nine are NEGATIVE - the feature is asked for
what cannot be done, and the measure must say so.

| scene | input | expect | what is measured, on the result as KiCad reads it |
|---|---|---|---|
| `place_block_in_box` | c/place_loop: four parts of a buck block, off the board | pass | the four stand inside a box of 24 x 22 mm (courtyard, pads and holes); no other part moved; no new DRC error; one document, exit 0 |
| `place_mcu_block_real_board` | public_rp2040_minimal, unplaced (the bench's place input) | pass | the 18 parts of the MCU block inside a box of 21.7 x 29.7 mm; no other part moved; no new DRC error; exit 0 |
| `box_too_small` | c/place_loop, a box of 1.2 x 1.2 mm | FAIL | NEGATIVE: no part fits - `parts_inside_area` fails, nothing else moved; the command says so with exit 1 |
| `prove_block_as_drawn` | c/place_loop with the buck block placed in its box | pass | the two inner nets closed inside the box (KiCad's connectivity), VIN and GND ended on their exits on its edge, no copper of the proof outside the area, the polygon as drawn, no part moved, no new DRC error; exit 0 |
| `prove_nudge_decides` | a/nudge_proof: 0.48 mm free beside C7 where /SENSE needs 0.60 | pass | proven as drawn after the nudge (F5): the connection closed, ONLY C7 moved and by no more than the limit, the polygon as drawn, no new DRC error |
| `prove_area_grows_by_a_track` | a/area_neck: the neck of the area 1.1 mm high round C7 | pass | proven on GROWN ground: the connection closed inside the polygon the result names, that polygon holds the drawn one and grew over free ground only (`area_growth`: the scene allows it), no part moved, no new DRC error |
| `prove_small_area_without_growing` | the same area, `--no-grow` | FAIL | NEGATIVE: /SENSE stays open inside the area - `internal_connections_closed` fails; exit 1; the polygon is the drawn one, nothing moved |
| `prove_small_area_no_free_ground` | the same area fenced by two other areas of the file | FAIL | NEGATIVE: no free ground at the cut - growing gains nothing and is taken back; `internal_connections_closed` fails; exit 1; the polygon is the drawn one |
| `prove_too_small_on_purpose` | a/nudge_narrow: the board's own neck is 1.9 mm high | FAIL | NEGATIVE: no track passes beside the capacitors, no part can give way, growing gains nothing - `internal_connections_closed` fails, and `exits_reached` with it (VIN does not reach the edge: 7 of 8); exit 1; nothing moved |

## The inputs

Fixtures of the tree, byte for byte, each with the area file the scene names (`--areas {in}/<name>.pcbx_areas.json`):
`pcbx/tests/fixtures/c/place_loop.*` (a board of 60 x 40 mm with a USB connector on it and sixteen parts parked
beside it; BUILDER-A's scene of A-102), `pcbx/tests/fixtures/a/nudge_proof.*`, `area_neck.*` and `nudge_narrow.*`
(a board of two halves joined by a neck, a two-pad part on each side of it; BUILDER-A's scenes of A-103 / A-501:
`pcbx/tests/fixtures/a/make_nudge_scene.py` says how KiCad's own code made them), and the benchmark's place input of
public_rp2040_minimal (`bench/boards/public_rp2040_minimal/place`). No scene's project names `track_dangling`:
the exits of a proven area dangle by design and KiCad calls that a warning there (K-017 sets them apart where a
project calls it an error).

## The figures a scene names as its own

- The area: `polygon`, `layers`, `sides` and `parts` stand in the scene, word for word what its area file holds -
  the measure never reads the builder's file for them. Where the proof may grow the area (`area_may_grow`), the
  polygon that is measured is the one the RESULT names (`polygon_key`), and `f1_area_growth` asks that it holds the
  drawn one, grew over free ground only and is what `growth` says.
- The exits: the proof's own `pins` are a CLAIM (`pins_file: {stdout}`): every pin must lie on the area's edge, on
  a layer of the area, and KiCad's connectivity must join it to a pad of the area's parts on its net.
- `limit_mm` of `prove_nudge_decides`: the registry's record `nudge.passive_max` (1.0 mm).
- `expect_failing` names the ONE measure a negative scene is about; the harness asks that at least that one fails
  (bench/features/run.py). What fails beside it stands in the scene's text.
