# Length and skew matching, meanders - how others solve it, what pcbx v2 borrows (B-003, serves F4)

## 1. The problem in pcbx's words

The fast nets the classifier names (USB, video, differential pairs, any other fast net) must end with equal lengths
inside a tolerance that comes from their timing; v1 has no length tuning at all. F4 finds the groups and their targets
by calculation and writes them as the project's length rules (F4-1, B-401), adds meanders where there is room and says
what is missing where there is none (F4-2, B-402), and counts length exactly as KiCad does (F4-3, B-403). KiCad's DRC
with those rules is the judge.

## 2. Methods found

| Method | Where it comes from | What it does | What it costs | Source |
|---|---|---|---|---|
| 1 Length-matching router by Lagrangian relaxation | PCB research | routes all nets of a bus at once between a minimum and a maximum length; the room is shared out by multipliers that rise where nets compete | a router of its own; lattice-like pin fields assumed | Ozdal and Wong, TCAD 2006 |
| 2 BSG-Route | PCB research | the routing area is cut by a bounded-sliceline grid; every net gets its own area and is embedded in it until it has its length; general topology | a router of its own | Yan and Wong, ICCAD 2008 |
| 3 Obstacle-aware bus matching, detour routers | PCB research | detours of a routed bus re-planned round obstacles (flip operations); CAFE router and others | a router of its own | Yan and Chen, ISPD 2011; Kohira and Takahashi |
| 4 Region assignment by LP, then segment extension by dynamic programming, any direction | PCB research | a linear programme gives each trace a region of its own; a dynamic programme then places accordion patterns along each discretised segment under four rules (gap between legs, distance to obstacles, protected segment ends, mitre); a pair is tuned as its median trace and restored | average length error 1.3 to 3.3 % against Allegro's tuner; slower than it in dense spots; no public code | Fang et al., DAC 2024; Lin et al., TODAES 2026 |
| 5 KiCad's own tuner (PNS meander placer, tuning patterns) | open source (GPL-3) | meander shapes fitted one after the other along the base segment between a minimum and a maximum amplitude at a set spacing, corners 45 degrees or arcs, one- or two-sided; modes single track, differential pair, pair skew; the target is the rule's value | interactive only: KiCad 9 has no command to place one headless | KiCad source `pcbnew/router/pns_meander*.cpp`, manual |
| 6 `length_matching.py` of KiCadRoutingTools | open-source KiCad router | after routing: the longest net of a group is the target; on straight runs (longest first, the rest spills to the next run) trombone bumps with 45-degree chamfers, alternating sides; before each bump the room is tested against all foreign copper and the edge, the amplitude stepped down by 0.7 to a 0.2 mm floor, else the position skipped; pairs: the pair's centre line meandered for pair-to-pair, small bumps on the shorter leg inside a pair; via barrels and pad-to-die counted "as KiCad's DRC does"; the result is read off the copper that ships, not off the matcher's own figure | one module on top of an existing router; tolerance 0.1 mm or 1 ps | `docs/length-matching.md` |
| 7 Commercial tuners and their rules | commercial (Allegro AiDT, Altium) | accordion, trombone and sawtooth patterns fill the room beside a trace; rules of use: gap between legs at least 3 track widths (or 3 dielectric heights single-ended, 5 for pairs), a leg at most 15 heights long, 45-degree corners, a pair de-skewed at the end where the mismatch arises with low bumps on its shorter line (every straight piece at least 3 widths long; the gap of the pair at a bump under 2 of its gaps, so a bump is under one gap high), never over a plane split, trombones only for buses | - | Altium articles; TI SPRAAR7, SLLA414 |
| 8 Skew by wire snaking in clock trees | chip design (clock routing) | zero- or bounded-skew trees: where merging two branches cannot balance the delay, the shorter branch is lengthened by a detour ("snaking") | idea only: lengthen the short one, at the place nearest the imbalance | deferred-merge embedding literature |
| 9 KiCad's length and skew check | open source (GPL-3) - THE JUDGE | per rule, the matched tracks, arcs, vias and pads are grouped by net; length = track and arc lengths + via heights + pad-to-die; `length`: below min or above max is an error; `skew`: each net against the LONGEST net of the rule's group, or inside each coupled pair with `(within_diff_pairs)` | exists | `drc_test_provider_matched_length.cpp` (branch 9.0) |

What the judge counts, read from KiCad 9.0's source (pcbx runs 9.0.6) - this decides B-403:
- every track segment and arc of the net that the rule matches, at its full centre-line length: nothing is cut off
  inside pads or vias and overlapping segments are not merged (the net inspector and KiCad 10 measure differently);
- a via: the stackup distance between the outermost layers on which it is connected to a track, arc, via or pad -
  zone fills do not count - with half the copper thickness of those two layers and everything between in full; zero
  when it is connected on one layer only, and zero for all vias when the board's `use_height_for_length_calcs` is off
  (`board.design_settings.rules` of the project file; default on).
  **CORRECTED BY MEASUREMENT (2026-12-07, B-403; probe: a rule `(constraint length (max 0.001mm))` on a copy of the
  owner's H743 makes the DRC of 9.0.6 print "actual X mm" for every net):** that is the source's INTENT. What 9.0.6
  DOES: `PCB_VIA::GetOutermostConnectedLayers` counts `layer = TopLayer() .. BottomLayer()` over KiCad 9's layer ids
  (F.Cu 0, B.Cu 2, In1.Cu 4, ...), so of a through via only F.Cu and B.Cu are ever looked at. A through via counts
  the whole F.Cu - B.Cu distance (H743: 1.5646 mm = half of each outer copper + everything between) when it is
  connected on F.Cu AND on B.Cu, and 0 mm otherwise - a via between an outer and an inner layer, or between two
  inner layers, counts nothing. Measured: /USB_DP 47.9256 = its tracks 47.925592 alone (two vias F.Cu - In2.Cu and
  In2.Cu - B.Cu: + 0); /SPI1_MOSI 17.1794 = 15.614844 + 1.5646 (one via F.Cu - B.Cu); /M1 26.6478 = 25.083174 +
  1.5646 (two vias, one of them F.Cu - B.Cu). `pcbx.tune.length` counts what the judge counts;
- the pad-to-die length of every pad of the net that the rule matches;
- skew = the net's length minus the longest length among the nets the rule matched (the rules' help text says
  "average": the code is what judges).

## 3. The ONE chosen, and why

**Post-route bump insertion, measured the judge's way** - row 6's method, with KiCad's own arithmetic (row 9), the
rules of row 7 as computed parameters, row 8's "where" for pairs, and row 4's dynamic programme as the second try.

1. *Groups (B-401).* From the classifier: each differential pair (skew inside the pair), each bus or group that
   shares a clock or a connector (skew across the group), any net with a length window of its own.
2. *Tolerance by calculation, with its reason.* skew in mm = (timing budget in ps) / (delay in ps per mm).
   The budget, in this order of trust: the interface's own figure (USB 2.0 high speed: 150 mil of pair mismatch,
   Intel's guideline - about 25 ps, 5 % of the 500 ps minimum rise time; USB 3 SuperSpeed: 5 mil; v1's knowledge
   already holds 3 mm for full speed and 4 mm for high speed), else a share of the rise time or of the unit interval
   (the rule of thumb found: 0.1 to 0.2; the share is a registry parameter, shown as ASSUMED). The delay comes from
   the board's own stackup: t_pd = sqrt(er_eff) / c, 3.336 ps/mm in vacuum - about 5.5 to 6.2 ps/mm for an outer
   layer of FR-4 (er_eff from the track's width over height), 6.7 to 7.1 ps/mm inside (er of the dielectric). A
   group that uses several layers gets the smallest tolerance of them. Every value: number, unit, formula, inputs, source.
3. *Rules into the project.* A marked block appended to `<project>.kicad_dru`, the designer's own rules untouched:
   `(rule "pcbx skew <group>" (condition "A.NetName == '<n1>' || ...") (constraint skew (max <t>mm)))`,
   `(rule "pcbx length <net>" (condition "A.NetName == '<n>'") (constraint length (min <a>mm) (max <b>mm)))`.
   A PAIR is written as a group of its two net names too (MEASURED on 9.0.6, 2026-12-07): KiCad pairs nets only by
   the endings P / N and + / - - `/USB_DP`, `/USB_DM` are no pair for it, `A.inDiffPair('/USB_D')` matches nothing
   and `(within_diff_pairs)` finds no pair - while a skew rule over the two names works and says "actual -2.8327
   mm; target net length 47.9256 mm (from /USB_DP); actual 45.0929 mm": each net against the LONGEST of the rule.
4. *Length, the judge's way (B-403).* One function, the arithmetic of section 2 on pcbx's board model; it is
   tested against KiCad itself: a scratch copy with a rule no net can meet makes `kicad-cli pcb drc` print its
   "actual" length for every net - pcbx's figure must equal it within 0.01 mm.
5. *Meanders (B-402).* Target = the longest net of the group (KiCad's skew measure) or the window's minimum. For
   each shorter net: its straight runs on one layer, longest first; bumps with 45-degree chamfers on alternating
   sides; leg gap, largest amplitude, chamfer and the smallest leg from the registry (row 7's rules against the
   track width and the dielectric height). Each bump is tested by pcbx's exact checker against all foreign copper,
   holes, the edge, rule areas and the net's own copper; where it does not fit the amplitude steps down, then the
   place is skipped. A bump of amplitude A with chamfer m adds 2 A - 2.343 m; the last bump's amplitude is solved from
   the remainder, so the net lands inside the tolerance exactly, not within a bump. If longest-first leaves a
   remainder, a dynamic programme over ALL runs' free places picks the bumps (row 4). Inside a pair the shorter
   leg gets small bumps at the end where the mismatch arises (row 8); pair against pair, the pair is meandered as
   one - centre line bumps, both legs re-laid at the pair's own gap.
6. *No room.* The net is reported with the mm it still misses and what stands in the way at its best run; the
   request (a rectangle beside that run) goes to the nudge (F5): PATH FIRST, SPACE SECOND. Nothing is skipped silently.
7. *Judgement.* KiCad's DRC with the project's rules: 0 length and 0 skew violations on the tuned groups, no new error.

Why this one, by the numbers. Rows 1 to 3 are routers of their own for bus fields between two arrays - weeks, and
they would replace the router that the floor is measured with. Row 4 is the best published result on real boards
but has no public code and its gain (a few percent of length error in dense spots) matters only where the plain
method fails - so it is the second try, not the first. Row 5 cannot be driven headless. Row 6 is a complete,
documented, deterministic method of the size five days allow, written against the same judge (KiCad's DRC), and its
document names the traps: the length must be read off the shipped copper; KiCad's measure differs between versions;
a comb of legs too close adds less delay than length. What pcbx adds to it: the exact landing of the last bump, the
tolerance from calculation instead of a flag, and the rules written into the project so that KiCad itself checks.

Fallback. If bump insertion cannot bring a group inside its tolerance, the group is reported (per net: length,
target, missing mm, reason) and the board is published as routed - a tuned net that fails its exact check is put
back as it was. With the switch off, v1 unchanged.

## 4. What does not fit a PCB - and how the method is bent to it

- **The papers match pin-to-pin wires of one width between two arrays.** A routed pcbx net has branches, vias, arcs,
  pads with pad-to-die lengths, and KiCad's DRC counts ALL copper of the net: a stub left by the router counts.
  So F4 measures the whole net the judge's way and removes dead stubs before it tunes.
- **Through vias have height.** A layer change adds the stackup distance between the layers the via joins (about 1.5 mm
  on a 1.6 mm board against a tolerance of 0.13 to 4 mm): two nets of a group with different via counts differ before any
  meander. The measure counts it as KiCad does; a board without a stackup gets none (said in the report).
- **Length is not delay.** KiCad 9's rules are lengths; layers differ in delay (outer about 6, inner about 7 ps/mm).
  Until KiCad 10's time-domain rules, the tolerance of a mixed group is the smallest of its layers, and the report
  also gives the delay in ps by layer.
- **Meanders couple to themselves and to neighbours.** Leg gap and leg length are computed parameters (row 7), not
  the minimum clearance; a meander never crosses a gap between two power regions of F2 or leaves its reference
  plane - the layer plan already keeps fast nets off layers without a ground neighbour (HR-SI-01).
- **Parts of every shape; little room.** Bumps are placed only where the exact checker finds room on the net's own
  layer; channels and via sites that F1 reserved inside an area are no room. The request for more goes to F5.
- **High currents and wide tracks are never tuned;** a tuned track keeps its width and its class's clearance, and
  no bump has an acute angle or a segment shorter than the fab's minimum (v1's hard rules).
- **A meander is plain track segments.** KiCad's "tuning pattern" objects are an editor convenience; DRC judges
  segments. Writing them as generated patterns for later hand editing is left to the plugin (F6), if wanted.

## 5. Sources

- KiCad 9.0 source, read for behaviour: `pcbnew/drc/drc_test_provider_matched_length.cpp` (grouping by rule and net,
  the sum, the skew against the longest, `within_diff_pairs`), `pcbnew/drc/drc_rule_parser.cpp` (the option's
  syntax), `pcbnew/board_stackup_manager/board_stackup.cpp` (`GetLayerDistance`: halves of the end layers),
  `pcbnew/pcb_track.cpp` (`GetOutermostConnectedLayers`: tracks, arcs, vias, pads - no zones),
  `pcbnew/board_design_settings.cpp` (`rules.use_height_for_length_calcs`, default true), `pcbnew/router/pns_meander.h`
  (the tuner's settings); the rules help `panel_setup_rules_help_2constraints.md`, `..._8expression_functions.md`.
- KiCadRoutingTools: https://github.com/drandyhaas/KiCadRoutingTools - `docs/length-matching.md` (read to the
  section on differential pairs), `docs/differential-pairs.md` (headings); the code not read.
- M. M. Ozdal, M. D. F. Wong, "A length-matching routing algorithm for high-performance printed circuit boards",
  IEEE TCAD 25(12), 2006, doi:10.1109/TCAD.2006.882584; T. Yan, M. D. F. Wong, "BSG-Route: a length-matching router
  for general topology", ICCAD 2008; J.-T. Yan, Z.-W. Chen, "Obstacle-aware length-matching bus routing", ISPD 2011,
  doi:10.1145/1960397.1960412 (summaries read).
- W. Fang, L. Guo, J. Lin, S. Xiong, H. He, J. Xu, J. Chen, "Obstacle-aware length-matching routing for any-direction
  traces in printed circuit board", DAC 2024, arXiv:2407.19195; J. Lin, L. Guo, W. Fang, "LP-based area assignment for
  length-matching routing of complex multilayer PCBs with any-direction wires", ACM TODAES 2026 (summaries read).
- Skew budgets: Intel, "High Speed USB Platform Design Guidelines" rev 1.0 (150 mil pair mismatch; cited through TI
  SWCA124 "TUSB121x USB 2.0 board guidelines" and v1's `knowledge/preferences.yaml` routing.usb); TI SLLA414 and
  SPRAAR7 "High-speed interface layout guidelines" (5 mil for SuperSpeed pairs; 0.1 to 0.2 of the unit interval or
  rise time as a rule of thumb) - summaries read; the numbers are checked against the documents in B-401.
- Meander rules: Altium, "Length matching for high-speed signals: trombone, accordion and sawtooth tuning" and
  "Differential pair length matching"; TI E2E on sawtooth matching (summaries read).
- `boards/h743_fc/H743_FC.kicad_pro` (`use_height_for_length_calcs`, `tuning_pattern_settings`), `H743_FC.kicad_dru`
  (the "USB pair" rule that F4 extends); `pcbx/rules/impedance.py` (the stackup formulas pcbx already has).

## 6. Licences

- KiCad: GPL-3. Its source was read to learn what the judge counts; no code is copied - pcbx's length function is
  written anew from the description in section 2 and proven against `kicad-cli` itself.
- KiCadRoutingTools: MIT, (c) 2026 drandyhaas (LICENSE read 2026-12-07). Ideas only; no code copied.
- The papers of rows 1 to 4 and 8: ideas only; row 4 has no public code. No patented method is used knowingly.
- The interface figures (USB) are published design guidelines; each is stored with its source in the registry.

## 7. THE CHOICE, in five lines

1. F4 measures length exactly as KiCad 9's DRC does (tracks and arcs in full, via height between the outermost
   connected layers, pad-to-die; skew against the longest net of the rule) - proven against `kicad-cli` to 0.01 mm.
2. Groups come from the classifier; each tolerance = timing budget / the stackup's delay per mm, the interface's own
   figure first, with reason and source; the rules go into the project's `.kicad_dru` in a marked block.
3. Tuning is **post-route bump insertion**: 45-degree bumps on straight runs, each tested by the exact checker, the
   last bump solved for the remainder; pairs de-skewed on the shorter leg at the mismatched end; a dynamic programme
   over all runs as the second try.
4. No room: the net is reported with the mm it misses and the room it asks of F5 - never skipped silently.
5. Days: B-401 day 3-4, B-402 and B-403 day 4; switch `V2-LENGTH-TUNE`; measured by KiCad's DRC with the project's
   rules: 0 length and 0 skew violations on the tuned groups of cynthion, system76_launch, h743_fc, video_4layer and
   stickhub, no new error.
