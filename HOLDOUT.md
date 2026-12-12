# HOLDOUT (v2) - two boards set aside until the final evaluation

Drawn on 2026-12-07T00:04:52+05:30 by the COORDINATOR, on day 0, before any other chat of the v2 swarm existed.

**Rule (the owner's):** nobody opens, lists, searches, parses, plots or runs these two boards until the final evaluation
on day 5. They are run once then, and the result is reported as it is.

## The draw

- Pool: the new boards of `D:\vector\ES\boards_new` (ten open-source designs, collected by v1's task K-520 on
  2026-12-06 and never part of v1's benchmark). Nine of the ten, sorted: `bitaxe_ultra`, `buspirate5`, `corne_cherry`, `cynthion`, `hackrf_one`, `libresolar_bms_c1`, `librevna`, `lumenpnp_mobo`, `system76_launch`.
- Left out of the pool before the draw: `aioc` - it stands open in a KiCad window on the swarm's desktop since
  2026-12-06 22:06, and a board on screen cannot be held out.
- Draw: `random.Random(int(seed_hex, 16)).sample(sorted(pool), 2)` with seed_hex = `74342c8449d0d7bd6130dbb71bbc232f`
  (16 bytes from `os.urandom`). The draw can be repeated from this line.
- Result: **librevna** and **bitaxe_ultra**.

## The boards

| Board | Where it stays until day 5 | Board file | SHA-256 of the board file | Licence |
|---|---|---|---|---|
| librevna | `D:\vector\ES\boards_new\librevna` | `Hardware/Kicad/VNA.kicad_pcb` | `c615ce83fc1cb99bcdc7fefaaae2b71f3d7b29a76b7a0451d4e8ff365677df48` | GPL v3 (Jan Käberich) |
| bitaxe_ultra | `D:\vector\ES\boards_new\bitaxe_ultra` | `bitaxeUltra.kicad_pcb` | `267a1aa4475efa098e13af90b2f5280f69b5e9ed2fc7f71da87dccb56a8adec9` | CERN-OHL-S v2 (skot) |

Every file of both folders with its hash: `boards/holdout.json`.

## Guards

1. **They are not in ES2.** The two folders were never copied: `ES2\boards_new` holds the other eight. The originals
   stay in the v1 folder (`C:\Users\user\Desktop\ES` is the same folder as `D:\vector\ES`, a junction).
2. **The engine refuses them.** `pcbx.holdout.guard` (v1's guard, unchanged) compares the SHA-256 of every file it is
   given with `boards/holdout_hashes.json` (21 hashes: every `.kicad_pcb`, `.kicad_sch`, `.kicad_pro` of the two)
   and refuses unless the final evaluation runs (`PCBX_FINAL_HOLDOUT=1` AND `swarm/HOLDOUT_GO.txt`, which the
   coordinator writes once, on day 5).
3. **Rule for every chat:** no listing and no search of `D:\vector\ES\boards_new` (nor through the junction), and
   nothing of `librevna` or `bitaxe_ultra` is opened anywhere - not in KiCad, not from their source repositories on
   the web. What may be known of them: their two rows in `boards_new\README.md` (kind, layer count, counts, licence -
   written by v1 before the draw).
4. v1's two holdout boards (`sensor_board`, `tinytapeout_rp2040`) are seen now: they are regression rows
   (`boards/sensor_board`, `boards/tinytapeout_rp2040`) and are not in the guard's list.

## What was touched at the draw

- File level only: a script hashed the files of both folders (SHA-256, 63 and 42 files); nothing of their
  content was shown, parsed or plotted.
- Before the draw (v1, K-520): footprints, nets, tracks and vias were counted from the files' text and KiCad's DRC ran
  on a copy; those counts stand in `boards_new\README.md`. Neither board was opened in a KiCad window since its
  download: the folders hold exactly the downloaded files (63 and 42 with the two files K-520 wrote), no by-product of
  KiCad - unlike `aioc` and `cynthion`, whose project files KiCad rewrote on 2026-12-06 22:06 (restored in ES2's copies
  from the sources, hash-checked).

## Log

| When (+05:30) | Who | What |
|---|---|---|
| 2026-12-07 00:04 | COORDINATOR | Drawn and recorded; files hashed for the guard. Not opened, not copied. |
| 2026-12-07 01:11 | BUILDER-C | **A touch without information, reported by itself at 01:12.** It read the record `boards/holdout.json` in its work copy, taking it for v1's holdout rows: its output showed the two folders, the board file names and a few file names with hashes. No file of the two boards was opened; nothing of it is used. Rule from now: that record is read by nobody but the CHECKER on day 5. |
