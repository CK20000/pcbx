<!-- still_fails.md - the COORDINATOR's part (section 5). SECOND WRITING 12-12 05:05, after FINAL and the pass on the head that
ships: figures are keys (`frozen.*` FINAL's own compare of 51e61e0, `final.*` the head 666c0ea) or the CHECKER's readings of
single rows. Gathered from the last paragraph of each builder's part, CHECKER-2's part, the trial runs on the owner's own
boards of 12-10 and the readings of FINAL as they came (work/COORDINATOR/final_notes.md). -->

**The benchmark.** FINAL, on the tree as it was frozen, read {{number:frozen.below}} rows below v1.0.0 ({{number:frozen.below_rows}}). Five switches were named for them from the logs and switched off: the placer without its memory stop (it let one part of a flight controller fall back to a kept place and cost 15 connections there, while on another board it placed nine parts v1.0.0 leaves off), a controller's pins fanned out before its block is placed and the same asked again at the next place (16 and 10 connections gained on two known boards; 26 lost on an ESC and 25 on a board never seen), the rip-up of a group in the router's retry list (what it won did not stay won on two rows), and a pair laid leg by leg (two supply connections held back under a crystal). On the head that ships, of the rows measured again, {{number:final.below}} are below v1.0.0 - but {{number:final.not_compared}} rows are NOT COMPARED: the rows of new boards FINAL never ran (it was stopped on the owner's word when the rows with a floor were in), and the rows one of the five switches had touched that could not be measured again in the night. Two pairs were cut by the clock on both sides and read `the same` at a figure that is neither side's own (automation.route 48.99 % on both sides, where the stored floor is 84.64 %; video_4layer.route 0 % on both). On lumenpnp_mobo.place neither v2 nor v1.0.0 gives a board inside the hour. v1's weak spot - dense boards - is still there: on the {{number:frozen.designers.rows}} rows with a designer's layout the designers have {{number:frozen.designers.routed_pct_mean.designers}} % of the connections routed, v1.0.0 {{number:frozen.designers.routed_pct_mean.reference_v1}} %, v2 as frozen {{number:frozen.designers.routed_pct_mean.v2}} %. v2's features work on an area, a rail, an IC or a group at a time, and most rows of the benchmark are still v1's own run wherever no area proves.

**The holdout.** From an empty board the placer put none of librevna's parts on the board - 567 entries of its own list say `place it by hand, or give the board more room` - and the row ends at 1.43 % routed; from the designer's placement the same board is routed to 58.96 %. Why was not looked into (one run was the rule): the next round's.

**A row that depends on the clock can fall by the load of the night itself.** esc_rev1.place read 25.82 % routed with six processes at once and 58.61 % - the board of the night before, byte for byte - with three: a block placed in a hurry starves one pad, and the last stage gives the placed board back. FINAL runs such rows as pairs with v1.0.0 at one clock.

**F1 - areas.** 2 of 15 blocks of the benchmark's boards prove. A controller's block (a 56-pin package of 0.4 mm pitch
with its crystal) proves on neither board: on public_rp2040_minimal 12 connections of its block stay open (9 with the bundle's fan, which is OFF in v2.0.0), on public_devobordo 22 (16 with the fan), boxed in at the part's own pins. So a
row through the areas gains only where a block proves, and elsewhere it is v1's row. On the owner's own three boards no
block is a giant IC today: from a heap one of three blocks of the H743 places and then waits for vias; on a board that came
routed the designer's copper lies on the ground and no part finds a place (the command says so and what to do). No command
runs the whole chain for a person - the benchmark's tool does (`bench/area_row.py`).

**F2 - power regions.** No benchmark row builds regions by itself: the regions are measured on scenes and on builds of the
21 boards, not as a gain of a row. Where the judge's via count for a pour cannot be met (esc_rev1: 16 vias for 24.7 A find
no place) the stitch says so and leaves it. The stitch is ON. The rejoin is OFF: with the whole kept set it took foc_g431.place from 70.95 % to 30.71 % routed (52 vias laid in GND's fill, refused by the judge) - un-kept on 12-11 before the freeze. The margin of a region is OFF (its pair did not run).

**F3 - fan-out inward.** Fan-out before the router (V2-FANOUT-FIRST) is OFF: alone, on the four rows it ran, it gains seven connections on one (foc_g431.place, 70 open to 63), changes nothing on a second (esc_rev1.place), loses four on a third (public_rp2040_minimal.route, 18 to 22) and on automation.route reads 185 open where the whole waiting set without it reads 61 at the same clock. The nights' largest gain on one row - video_4layer.route from 1019 open to 185 - came with the whole waiting set on, fan-out first in it; alone it never ran there. A thermal pad and
a BGA get their own answer in the table; a BGA is not fanned out.

**F4 - length tuning.** Lengths are tuned by `pcbx tune run` on a routed board. The same step inside `pcbx route`
(V2-MEANDERS, OFF) could be shown on no row: of the 27 route rows as pcbx routes them none has a group that is routed
through and only needs length. A net that lacks room is said, with the room it would need; no part is moved for it. The
judge's reading of a fast net's own-pad escape (K-010) and its mend (B-412) are after v2.0.0.

**F5 - small part adjustments.** The nudge is called by the area proof and by hand (`pcbx nudge open`). It is not called by
the board-level job nor for a meander's room; behind the fan-out it is in the tree and no row reaches it.

**F6 - the interface.** Nobody has clicked through the dialogs in an open KiCad window: the pass with the owner (about
twenty minutes) is open. A value has a floor and no ceiling.

**What a first hour on the owner's boards showed (12-10).** With a time limit of ten minutes `pcbx route` gave all three of his
boards back unrouted - the judge refused the result and no time was left; the floor's row of his H743 needs 38
minutes for 77 %. The run now says so in its one line, and the plugin proposes the limit a board needs.
V2-ROUTE-DEADLINE is ON and a board the judge refused is no longer judged a second time with no time left (B-319);
V2-ROUTE-NO-DANGLING-END is OFF. What a ten-minute limit gives on his boards with these was NOT MEASURED again.

**From a clone of the repository.** Install and the commands of the README work. The tests that read the designers'
original boards, the two router programs and the stored judge results cannot run: those files are not published. v1's two
holdout boards are not in the repository either; their four rows cannot be run from a clone.

**The next round, in the order of what it would give:**
1. Fan-out FIRST where it closes no signal's way out: alone it gains seven connections on foc_g431.place and loses four on
   public_rp2040_minimal.route (seven GPIO nets no longer get out from under the vias), so by the rule `no row below` it stays OFF
   in v2.0.0. With the whole waiting set on, video_4layer.route went from KiCad's full list (1019 open) to 185: its own part of
   that is to be measured alone.
2. The placer: a controller's pins fanned out before its block is placed, taken only where it gains on boards it has not seen (in
   FINAL +16 and +10 connections on two known boards, -25 on a new one: OFF in v2.0.0); the placer without its memory stop once
   the part that falls back to its kept place no longer costs the blocks after it; a dense board on which it places nothing (the holdout's librevna).
3. The rows FINAL did not give: the 20 rows of new boards never run, the rows a switched-off switch had touched that were not
   measured again, the pairs the clock cut on both sides; the group rip-up and the pair's legs judged again with their two halves apart.
4. The controller's block: the spoke mend after the fan, the crystal's and the pair's parts placed inside the area.
5. `pcbx area auto`: the whole chain as one command (and one button); `area place --strip` for a board that came routed.
6. The nudge called by the board-level job and for a meander's room; the meanders inside `pcbx route` on rows that reach them.
7. The fast net's own-pad escape (K-010, B-412); the via that touches a pad (K-028, B-320); a manual spoke the placement laid kept
   out of the route stage's fit (esc_rev1.place under a slow clock: the placed board came back where the spoke was taken up).
8. A ceiling for a value; an area that waits for vias as a step of the dialog's chain; a margin on the preselected time limit
   (two of 46 measured rows needed more than 90 % of the limit proposed for them); a board inside the hour where the placement's
   own judgement takes twenty minutes (lumenpnp_mobo.place).
9. The benchmark that runs by itself (K-033, K-034), which rows a day's load changes (K-032), lanes (K-026).
