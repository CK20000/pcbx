# REPORT - pcbx

> **v1.0.0's final report, kept as it was written.** Its plots and pictures (`report_images/`) are not in the repository, so they do not show here. The report of v2.0.0 is [`REPORT.md`](../REPORT.md) at the top of the repository.

This is the final report of the run, closed on 2026-12-06 21:43 (+05:30) by the coordinator. Sections 1 to 4 stand as
they were written; section 5 holds the updates newest first - the first one is the final one, and every older one
says 'not final' of what it could not know yet; section 6 is the router benchmark; section 7 the holdout's result
as CHECKER-B measured it, once; section 8 what still fails and everything that is left for a later round; section 9
the pictures of the key boards before and after a run. Four plots stand at the head, before section 1. Every number
names the file it comes from. `REPORT.pdf` is this report as a PDF, made from this file by
`tools/make_report_pdf.py`; the plots and pictures are the PNG files in `report_images/`.

## The result in four plots

Added on the owner's order of 2026-12-06 20:36 (D-448). Each plot is drawn from files this report names; every
plotted number stands in `report_images/plot_data.json`. CHECKER-B held every plotted number and every printed label against its files (21:03): the numbers stand. The pictures of the key boards before and
after a run are section 9.

![Figure 1 - score per row against the human design](report_images/plot_score_per_row.png)

*Figure 1 - Score per row against the human design: the 39 rows of the last full run (K-504, 2026-12-04; mean 77.5 against 81.5) and the four rows of the final evaluation (K-701); what the loop gained since K-504 (+1.108 as a sum of pairs) is not in the 39 rows' bars - the four rows of the final evaluation ran on the final tree (`results/runs/k504_baseline/summary.json`; section 7).*

![Figure 2 - routed % per board](report_images/plot_routed_per_board.png)

*Figure 2 - Routed % per board in the same runs - the route row on the designer's placement, the place row on pcbx's own, the designer's layout as a black line (pw_test1 and pw_test2 have no human routing: their line lies at 0 %); video_4layer reads 0 % because KiCad lists at most 499 open connections (N-018) - by the runs' own count 1,019 and 1,011 of its 1,458 connections are open, about 30 % routed (`results/runs/k504_baseline/summary.json`; section 7).*

![Figure 3 - the loop's judged gain per candidate](report_images/plot_loop_gain.png)

*Figure 3 - The improvement loop's judged gain per candidate, in points on the mean of the 39 rows: 8 kept, 7 not kept, 2 withdrawn; the three kept above the line are inside K-504's mean, the five below it sum to +1.108 - a sum of pairs, never measured in one run; L-740 is the repaired return of L-726 and stands in the kept list under its switch's name, L-726 (`IMPROVEMENTS.md`; L-722's +0.322 is its three row gains divided by 39).*

![Figure 4 - the router benchmark](report_images/plot_router_benchmark.png)

*Figure 4 - The router benchmark of section 6 (K-301, 2026-12-02, before the loop): the 21 route rows with pcbx's own router, with the best of four open-source routers and with Freerouting alone - means 75.1, 75.4 and 74.6 against 77.9 for the designers' boards as those runs judged them (`results/runs/route_own/summary.json`, `route_best/summary.json`, `route_freerouting/summary.json`).*

## 1. Holdout: what was drawn, and the accident of 2026-12-01

**The draw.** Two boards were drawn at random on 2026-12-01 02:22 and recorded with their hashes in `HOLDOUT.md`
(frozen). Their copies in `boards/_holdout/` were made without reading them. Nobody opens, lists, parses or runs
them before the final evaluation; the loaders of pcbx refuse these files.

**The accident (04:14:10 - 04:16:14).** A new test of the benchmark runner (`bench/tests/test_runner.py`, "refuses
to run a second time") started the real final-evaluation code. The test replaced the "task K-701 is claimed"
check by True and relied on a redirected marker path; the path had been bound when the module was imported, so
the redirection had no effect, the real marker did not exist, and `final_holdout()` ran for two minutes with
`PCBX_FINAL_HOLDOUT=1`. It was the CHECKER's own test; the CHECKER reported it by itself five minutes later.

What ran:

1. `tools/make_benchmark.py --holdout` loaded the two holdout boards and built the stripped and unplaced inputs
   in `bench/holdout/` (5 files, 4.9 MB).
2. `bench/score.py human` judged the two human originals with KiCad; the score files went into the test's scratch
   folder, which the test deleted.
3. `python -m pcbx route | all` was started once on each of the 4 inputs. The engine at that time was the command
   line skeleton of 03:57 - no classifier, no rules engine, no router, no placer. No row got a result board.

What was recorded before it was removed: start and end time, 4 rows, each with score 0.0 and no routed %, no
unconnected count, no DRC count.

What was seen: according to the CHECKER, no board content and no holdout number was printed, logged to a kept
file or read. The coordinator read the marker's row names and zero scores when investigating, nothing else, and
did not open `bench/holdout/`. The BUILDER was not involved.

**Decision (D-080, as the rules say: reported plainly, nothing hidden, nothing weakened).** This was a breach of
"never look at, tune on or run them until the final evaluation": the two boards were loaded and judged by tools
two hours after the draw. It brought no information to the engine or to anybody who writes it: no result exists,
nothing of the run is kept, no tuning was possible. The two boards therefore remain the holdout, and the real
final evaluation still runs once at the end. Replacing them was not possible without changing the frozen
benchmark (every other board is a benchmark row).

**What was changed so that it cannot repeat.**

- The derived inputs (`bench/holdout/`) and the marker were deleted: the disk is as it was before the accident.
- The final evaluation now needs two independent keys: the environment variable `PCBX_FINAL_HOLDOUT=1` **and** the
  file `swarm/HOLDOUT_GO.txt`, which only the coordinator writes, once, when task K-701 is released (D-081). Both
  `pcbx.holdout.final_evaluation()`, `tools/make_benchmark.py --holdout` and the runner check it.
- The runner: the refusal is a pure function that starts and writes nothing; the work is a separate function that
  every test replaces by a recorder; a process that merely imported the module is refused; no test sets the K-701
  check to True on a path that can execute; tests use sandbox paths passed at call time.
- Since the owner's swarm change the holdout belongs to CHECKER-B alone (task K-701).

**Two later touches, both without information, both reported by CHECKER-B itself** (`HOLDOUT_LOG.md`): at 04:56 a
disk-size command walked `boards/` including the holdout folder (only the total of `boards/`, 91.4 MB, was
printed); at 05:10 CHECKER-B typed the real final-evaluation command once to see its refusal - the go-file guard
refused it (exit code 2), nothing was started, opened or written.

**Two more touches without information on 2026-12-02, both by a file search over the whole project folder instead
of a subfolder** (`HOLDOUT_LOG.md`): the coordinator's own at 12:47 (a text search for `RUNNING.json` in `*.py` /
`*.md` and a listing by file name) and CHECKER-V2's at 14:09 (one text search in `*.md`, reported by itself eight
minutes after it had started). the agent host's file tools walk whatever folder they are given and stopped after 50000
entries; whether the walk entered `boards/_holdout/` cannot be shown, so both are counted as walked. Nothing of a
holdout board was printed in either - no name, no line, no number. Since 14:15 every search names a subfolder
(`swarm/INTERFACES.md` 0).

The log of everything that ever happened to the two boards is `HOLDOUT_LOG.md`.

**Final evaluation:** not run yet. Its numbers will be reported here as they come out.

## 2. How the swarm is organised

Three chats started the work at 03:44 (COORDINATOR, BUILDER, CHECKER). At 04:35 the owner changed it to six:
BUILDER-A (rules chain and router core), BUILDER-B (widths and external routers), BUILDER-C (placer, escape
checker, plugin), CHECKER-V (the checks and the verification of every BUILDER task), CHECKER-B (benchmark runs,
results, the holdout). Who writes what: `swarm/INTERFACES.md` 0 and 0.1. Decisions: `DECISIONS.md` D-082 ... D-090.

The instruction first arrived as a message signed OWNER written straight into the coordinator's inbox file. It
was not applied from the file; the coordinator reported it and applied it six minutes later, when the owner
confirmed it in the chat (D-083).

**The improvement loop and the end** (owner's instruction of 2026-12-01 05:10): loop tasks L-7xx start when phase 5
is verified - each ONE change by one BUILDER behind a switch, judged by one full benchmark of CHECKER-B, kept only
if the total score improves and no board gets worse on DRC errors, routed % or a hard rule. The coordinator closes
the loop after 5 loop tasks in a row without gain, or at the latest on 2026-12-03 12:00 (+05:30); then the holdout
is run once, then this report and `README.md` are finished. One full benchmark can last up to about 9 h (26 h of
row time limits at 3 parallel jobs), so only a few loop tasks can be judged before that date.

**The stop of 2026-12-01.** At 11:26 the owner stopped the swarm for a power outage; every worker had written its
state by 11:41. It ran again from 14:43. No file was damaged (the 245 frozen files unchanged, every Python file
parses, all tests of the foundation pass). Lost were only background runs that had not finished: the last 8 of 18
placement rows of BUILDER-C's measurement, a run of the checker's test suite, 7 router calls of a verification and
one board of the baseline's side list - all repeated the same afternoon. On the owner's order the three claimed
tasks whose runs were lost (B-504, K-215, K-210) were set back to `todo` and claimed again by their chats within
minutes; the three that had lost nothing stayed with their owners (`DECISIONS.md` D-144).

**Drift check (owner's order of 2026-12-02 06:46, D-197).** Every four hours the coordinator holds the open work
against the owner's seven goals in `GOAL_CHECK.md` - every open task mapped to a goal or marked DRIFT, every
ruling since the last check as looser, stricter or neutral, the time left - and changes nothing because of it.
The first check (07:10) found two goals without an open task (crosstalk, capacitor placement), four tasks that
serve no goal, 25 looser against 17 stricter rulings since READY, and that 20 of the 44 tasks added on the way
follow from rulings on three gate rules for power copper while no task works on the 713 open connections of the
own router that are its own (no room, an end boxed in).

**The owner's desk: one job per chat, and nothing is ended that a chat did not start (2026-12-02, D-203 ... D-211).**
At 08:47 the PC stood at 100 % CPU with 0.9 GB of 15.8 GB free and one of the owner's windows did not respond:
after the moves that followed K-301 all five chats ran their test suites side by side. Since 08:48 a chat runs ONE
heavy job, holding less than 1 GB of RAM (up to 2 GB outside a judged run when it has measured 4 or 6 GB free);
only the benchmark runner has three rows side by side. Between 08:30 and 09:00 the owner was then asked for
permission to close KiCad: the chats had ended their own extra jobs with commands inside their tool calls - the
coordinator's order had said "within five minutes" and not how -, those jobs hold KiCad's command-line children,
and the agent host, which reads every tool call before it runs, cannot tell them from the owner's KiCad window. No call was
aimed at his window and none touched it. His order of 09:13: workers never ask him anything; a chat ends only what
it started itself. What is in place since: every heavy job is started through `tools/job.py` inside a Windows job
object of its own, with a time and a memory limit, and ends itself - a chat stops it by writing a file the job
watches, never by a command; every KiCad, kicad-cli and router process is written into `tmp/<folder>/pids.txt`;
the workers' own guards and helpers that listed or ended processes are gone. Two findings came with it and were
repaired the same morning: where the engine ended a job of its own at a time limit "with everything below it",
"below" was found by parent id - a number Windows gives out again, so that in a rare case a stranger's process
could have been taken for a child; the shared KiCad module and the router backends now end a child through its
job object, the system's own list of what it started (BUILDER-B's finding; CASE-086). And the coordinator's new
tool counted committed memory instead of the RAM a job holds and ended every engine row at its bound for half an
hour (found by BUILDER-C and BUILDER-A; CASE-087). Knowledge cases CASE-085 ... CASE-087.

**Jobs that say when they have ended, and verdicts that rest only on such jobs (owner's orders of 2026-12-02 12:42
and 13:07; D-223, D-225).** Chats had died that day while their jobs went on, and two things followed that could
have given a false result. A benchmark runner beat for its chat every five minutes, so a dead chat looked alive;
and at 12:49 a checker stamped B-303 PASS on rows of the full benchmark K-501, which was still running. Since
13:54 the tools hold what the owner ordered: `tools/job.py` gives every job an id, a folder of its own and ONE
last line `END {...}` in its log - exit code, finish time, the 12-digit hashes of the files it judged, hashed at
the start and again at the end - and enters it in `swarm/JOBS.json` while it runs; `tools/swarm.py verify` takes a
verdict only with the jobs it rests on and refuses a job without END line, one that was ended at a limit, one of
another task, or one that judged other bytes than the task's files have now; a job of the same name or task is
never started twice, and a chat that starts after a drop reads the list of jobs first; a runner's heartbeat is
kept apart from the chat's own, which alone moves the red mark and the 30-minute rule. The owner's check of the
verdicts stamped after noon found two: B-601 holds (both jobs ended by themselves and every step had printed the
hashes of the plugin files it read; a third job that was cut at its memory limit left 22 files of which none was
used); B-303's PASS did not hold and was taken back the same hour - it stays in the record as withdrawn. Three
readings of mine go with the rules and are the owner's to overturn: a job that was started before the END lines
existed counts by its status file if it ended by itself and the task's files were not written after its start;
for a benchmark the ROW is the job, so a run that is cut may be resumed row by row under the runner's own
fingerprint check; and the list of running jobs is `swarm/JOBS.json`, while `swarm/RUNNING.json` stays the mark
of the judged run that three programs read.

**A seventh chat, CHECKER-V2, since 2026-12-02 14:01** (owner's order of 13:20 and proposals of 13:29 and 13:48):
a third checker in the shared pool of verifications, with no engine and no judge code and no phase verdict. I
first held it until the benchmark's end (2.0 to 2.7 GB free, no verdict possible before that end; D-226) and gave
the hold up when the owner pointed to what it left out - three verifications prepared for the minute the run ends
(D-227). Under a judged run the tools refuse it a job above 300 MB or 10 minutes and any verdict. With it came the
owner's cap of 14:02: a checker holds at most two verifications in work, as a builder holds two claims. One
reservation of mine is built in and said to him: a verification that is measured to the end and waits only for
the END of the job its stamp rests on stays with its checker and does not count - released, B-303 and B-315
would have been measured a second time for verdicts that were already written (D-228).

## 3. Readings of ACCEPTANCE.md (`ACCEPTANCE_NOTES.md`)

`ACCEPTANCE.md` and the scoring script have not been changed since they were frozen
(`python bench/score.py verify`: 245 files, 0 changed). Sentences of section 6 that left a choice were each read
after a measurement on the owner's own H743, and no number or limit was touched:

| Note | Sentence | Reading | The measurement behind it |
|---|---|---|---|
| N-001 | "ground plane layer ... at least 80 % of the board outline" | the part of the outline where the board's own rule areas allow copper; the set is fixed per board from the human original | whole outline: In1 79.2 % (four grommet keep-outs) - no plane, and the owner's fast-net table cannot be reproduced; with the reading: In1 87.2 %, In6 82.4 %, and SPI2_MISO gives the 6.43 mm of the notes |
| N-002 | E1 "ground copper under the full track width" | the disc of the track's width lies inside the ground fill | reproduces the fast-net table on 23 of 23 nets within 0.3 mm (a cut across the track: 13 of 23 missed) |
| N-003 | E1 "via ends" | a track end on a via land whose other end lies outside it | stubs of 0.016 - 0.071 mm inside via lands would double the allowance |
| N-004 | E3 "longest run" | the sum of the stretches where one net runs beside the other | the owner's 14.76 mm is 9.35 + 5.43 mm; measured 14.78 mm |
| N-005 ... N-009 | E4, E5, E6, E7, E19, E20 (nine points) | exact copper gaps; supply pins from the netlist; bulk capacitor to the nearest power pin; all copper of a switch node is noisy; the input capacitor nearest to VIN; output capacitors count under the controller | the owner's `fc_check.py` re-implemented gives his numbers on the H743 (capacitors 64 of 68, converters 2 of 2, keep-outs 20 of 20, total 99 of 126) |
| N-010 | E10 "nearest plane in the stack" | plane = ground plane layer of N-001; distance from the stack-up; dT 10 K | with and without a plane the required width differs by about 2.2: engine and judge need one definition |
| **N-011** | E10 / E11: the current a segment or via group is sized for | the current that can flow through it: a stub that serves pads which cannot carry the net's current (a decoupling capacitor, a test point, an IC pin with a known supply current) is judged with those pad currents; everything between source and loads with the net's current | with the net's 3 A on every segment a 0402 ground pad would need a 0.94 mm stub: the human H743 fails on its 36 ground stubs of 0.2 mm and no small pad of a net with a current could be joined at all |
| N-012 ... N-015 | E8, E9, E17, E18 (the power checks) | the loop is closed by the capacitor nearest to both of its ends, and its path runs through ALL copper of the net; sense tracks are the tracks from the shunt pad to the amplifier; a ground gap is a split made on purpose, not a tear from routing | measured on esc_rev1: Kelvin pair gap 0.0 mm (E9 b) and 0 of 6 gate parts within their limit (E17) - findings of section 4 |
| **N-016** | N-011 made exact | pad currents by rule (a capacitor of at most 1 uF: 0 A; a resistor: V / R; a part that passes no load current: its typical supply current; every other pad: the net's current); a bridge to ONE pad may be as narrow as that pad over at most 2.0 mm | a 0.94 mm track cannot enter a 0.25 mm pin; HR-MFG-02 bounds a neck at 2 mm |
| N-017 | E10 on the ESC | NO new reading: copper on several layers is not added up | 24.7 A at 10 K ask for 83.7 mm of copper, the board is 30.9 mm wide: E10 fails on every power net for every layout, the owner's included (section 8) |
| N-019a, b, d, e | E10 / E12 on real copper | a track inside the fill of its own net is fill; a fill is judged where it is the only way between two sides of the net; E12 counts the pieces per zone; a signal pin on a rail carries 0 A | all 37 ground track pieces of the human H743 lie in a pour; /VBAT_PAD on In4 has two link zones |
| **N-019c** | E11 "vias within 2 mm of each other" | vias that are one of several ways between the same two pieces of copper count together, at any distance; the via that is the only way is judged alone | judged alone at the net's 3 A, 42 of 88 via groups of the human H743 would fail - every stitching via between two planes; with the reading: 49 of 65 pass |
| N-020 | E13, E14, E15, E16 | an island is fill that no ground via or pad touches; a via changes the reference when its layers have no plane in common; E15's class width is the width in force (the custom rule, else the net class) | measured on the H743 (K-208) |
| **N-021** | E12 "a layer the layer plan calls a power layer"; HR-SI-08 "a supply region" | E12's layers are found on the board itself (an inner layer with supply zones of two or more nets), never from the engine's own plan; a supply zone whose outline covers at least 80 % of the board is a PLANE - through vias of other nets pass, as through a ground plane; every other supply zone on an inner layer is a REGION (its rule: N-023) | the human originals have 745 (video_4layer), 172 (royalblue), 24 and 7 vias of other nets through such planes; read literally no layer change would be possible on four benchmark boards |
| N-023 (the owner's decision) | HR-SI-08 for planes and regions | plane: one connected piece, no new island, pads and vias kept, clearance holds; region: the same, and every neck a via of another net bounds still carries its current (IPC-2152); tracks of other nets never in the fill; the human reference judged by the same rule; the literal-rule numbers reported once | the owner, 2026-12-01 10:27: "Your own board has 220 such vias and works" |

**A limit of the frozen benchmark, found on the way (N-018).** KiCad's DRC report lists at most 499 unconnected items.
The unrouted video_4layer has 1345 open connections, so the frozen manifest counts 499 for it and Routed % of its
two rows reads too low for a partly routed result (499 or more open = 0 %); it never reads too high and 100 % is
exact. The manifest and the scoring script were left as they are; the tables of the runs show the true count beside
the scored one.

**Four readings of the coordinator are less strict than the most literal form of the sentence** (bold in the
table: N-011, N-016, N-019c, N-021); each is limited to the case that raised it, and each holds for the human
reference and for pcbx alike:

- **N-011 / N-016 (E10, E11: which current a piece of copper carries).** Read as "the net's current, for every
  segment" E10 fails every layout, human or pcbx, at every decoupling capacitor, and the hard-rule gate would refuse
  every board. The reading is limited to copper whose removal cuts off pads that cannot carry the net's current; the
  pad currents are fixed by rule in the note and frozen as judge inputs by CHECKER-V. The main paths are judged
  exactly as written: the 0.8 mm of /5V_BEC and /VBAT_PAD on the H743 against the 0.94 mm that 3 A at 10 K need stay
  a finding.
- **N-019c (E11: stitching vias).** Parallel vias between the same two pieces of copper share the current. The
  single via that is the only way - the owner's findings DC-1 and DC-2 - still fails.
- **N-021 (HR-SI-08: plane and region).** A board-wide supply zone is a plane and vias of other nets may pass.
  **Accepted by the owner on 2026-12-01 10:27 with safeguards** (N-023a): the plane stays one connected piece with
  no new island, keeps its pads and vias, clearance holds, and the human boards are judged by the same rule.

**One rule was changed by the owner himself (N-023b, 2026-12-01 10:27).** The region rule of his notes - no new via
may touch a supply region, region areas stay equal - "was meant to keep each power rail one piece with enough copper
for its current, not to forbid every via". As refined: a via of another net may pass through a supply region if the
region stays one connected piece, its narrowest part still carries its current (IPC-2152 width) and clearance
holds; tracks of other nets stay out; the same rule for every board and for the human reference. It is measured on
KiCad's own fill (pieces, pads and vias, and the necks exactly as E10 judges a fill). The frozen acceptance and the
score are untouched; what changed is what the hard-rule gate refuses and what the engine may lay. The result of
the literal rule is reported once, in section 8.

## 4. Findings on the existing boards so far (reported, not adjusted)

- **H743 without its rules file:** 906 DRC errors with the fill as saved (the notes say 907); 0 with the
  `.kicad_dru` beside it (CASE-031).
- **H743 Rev B, the human layout, under the engineering checks E1 - E3** (CHECKER-V, K-204): E1 passes on 22 of 23
  fast nets (SPI3_MISO 5.50 mm without ground under it against 3.13 mm allowed), E2 on 19 of 23 (SPI2_MISO 6.43,
  SPI3_MISO 6.79, VIDEO_AC 5.85, SPI2_MOSI 2.47 mm on In4 - the 21.5 mm of the notes), E3 on 97 of 115 signal
  nets: 18 nets run more than 3 mm beside another net on In4 / In5 (BOOT0 beside UART8_TX 7.2 mm, CAN_STB beside
  M6 5.85 mm). Only SPI3_MISO of these is in the notes; the slow nets are new.
- **H743, the human layout, under the placement checks** (CHECKER-V, K-205): E4 44 of 48 - U101.27 to C102
  1.045 mm and U502.21 to C503 1.049 mm against the 1.0 mm limit, C306 to L301.2 3.125 mm against 3.0 mm, and
  U101.6 (VBAT) with no capacitor of 1 uF or less within 1.0 mm (C101 is 1.79 mm away); E5 8 of 10; E6 36 of 53
  sensitive - noisy pairs at 3.0 mm or more copper to copper; E7 4 of 4; E19 15 of 15; E20 16 of 38.
- **H743: the USB pair is 0.15 mm wide where the project's own rule asks for 0.30 mm** (found by CHECKER-V's check
  E15, confirmed with the board model): /USB_DP 47.9 mm and /USB_DM 45.1 mm of track, most of it on In2.Cu. The
  custom rule "USB pair" (width 0.30 mm, gap 0.18 mm - the 90 ohm pair of the notes) has only an `opt` value, which
  KiCad's DRC does not enforce, so the board is DRC-clean with it.
- **KiCad-only score of the human layouts** (`results/baseline/`, 39 rows, total 59.912; 70.0 = routed and clean
  before the engineering checks exist): below 70 are esc_rev1 62.5 (1 DRC error), multichannel_mixer 55.6 (24
  errors), pic_programmer 58.0 (4), royalblue54l_feather 55.1 (186 errors above its inherent ones),
  synth_g4_6layer 55.2 (93), synth_led_2layer 57.1 (6), synth_led_6layer 58.8 (3), synth_unknown_parts 23.6
  (37.5 % routed), foc_g431 55.5 (95.4 % routed, 11 open, 4 errors), public_motormonster 62.5 (1),
  public_rp2040_minimal 62.5 / 60.0, pw_test1 and pw_test2 15.0 (they have no human routing).
- **The human layouts under all checks** (CHECKER-B, K-210; `results/baseline/REPORT.md`, `FINDINGS.md`; judge inputs
  as approved, D-140): 39 of 39 rows have a complete `check.json`; **human total 81.522** (84.796 over the 37 rows
  that have human routing). 34 rows are routed 100 %, 18 have no scored DRC error, 16 both. Of 4 957 items judged
  over the 21 boards 876 fail - per check, failed / judged: E1 85/146, E2 19/53, E3 108/696, E4 194/303, E5 25/70,
  E6 34/119, E7 6/16, E8 0/34, E9 8/19, E10 41/120, E11 42/429, E12 0/13, E13 54/258, E14 23/40, E15 7/84, E16
  185/2281, E17 6/6, E19 2/39, E20 37/231. Reproduced from the notes: the 30 DRC errors of esc_rev1 that
  `sources/simulation/AGENT_REPORT.md:57` names, the ESC decoupling table (`PCB_REPORT.md:537-553` = 11 items of E4
  within 0.15 mm), the loop path of phase W 41.33 -> 25.22 mm, the open connections of the H743 checkpoints (326, 61,
  23, 0). Different from the notes: see section 8, "where the judge is harder than the notes".
- **The owner's own H743 breaks the refined region rule at 8 places** (CHECKER-V, K-215; test `HumanH743AsARun`;
  `ACCEPTANCE_NOTES.md` N-023). Judged as if it were a run from its route input: every supply region is one piece
  with its pads and vias, no track lies in a fill, nothing is cut off (the six In3 regions lose 1.3 to 18.0 mm2, all
  of it the antipads of vias), both ground planes stay planes (In1 87.2 %, In6 82.4 %). But the rule also says "its
  narrowest part still carries its net's current": 20 necks of the regions on In3 / In4 are below the 2.326 mm that
  IPC-2152 asks for 3 A on that copper at 10 K; 12 are that narrow in the designer's outlines themselves, and 8 are
  narrower with the vias of other nets than without them - for example /VBAT_PAD at (146.52, 119.95): 1.350 mm
  between the vias of NAND_HOLD and ESC_CURR, the full width without them; /VBAT_PAD at (145.41, 113.74): 1.109 mm
  between the vias of /M4 and GND, 1.742 mm without; /5V_BEC at (139.35, 90.56): 0.905 mm between the vias of
  /I2C2_SCL and /I2C2_SDA, 1.061 mm without. Seven of the eight were below their width before any via. Under the
  rule as it was before 2026-12-01 10:27 the same board has 219 vias and 2 tracks on or beside a region.
- **Only 3 of the 21 human originals pass the hard-rule gate when they are judged as if they were a run of pcbx**
  (CHECKER-B's `human-gate`, K-210, with CHECKER-V's final gate of K-217; `results/baseline/<row>/gate.json`):
  complex_hierarchy, and pw_test1 / pw_test2, which have no human routing. The gate is the bar for pcbx; the human
  layouts are not exempt and are not the bar. Six originals break the region rule HR-SI-08, each by something the
  designer did: public_motormonster (37 signal tracks through the `+12V` region on In1), foc_g431 (a track 0.23 mm
  beside a `+BATT` zone whose own clearance is 1.0 mm: 13.7 mm2 of the zone gone), video_4layer (429 tracks in the
  `+5V` plane, the plane in 4 pieces), royalblue54l_feather (tracks in both `VDD` planes, one plane in 2 pieces),
  synth_g4_6layer (KiCad's own shorts at the `+3V3` plane) and the H743 (the 8 necks above). Three false alarms of
  the first version of this measure were found the same afternoon and taken out before any pcbx result was
  judged by it (`ACCEPTANCE_NOTES.md` N-023m, o, p; N-023n was ruled and withdrawn within the hour).
- **Schematic against board** (BUILDER-A, B-101): 17 of 22 boards without a difference; synth_g4 44 and
  synth_led_2layer / 6layer 13 each (stub schematics without wires), pw_foc_drive 4 footprints the schematic does
  not have, public_motormonster 1 schematic part missing on the board.
- **Supply planes in pieces on two public boards** (measured for the reading N-021): on video_4layer the `+5V`
  plane on In2 is in 4 pieces in the human original (19 399.7, 94.3, 0.5 and 0.5 mm2; 745 vias of other nets pass
  through the zone), on royalblue54l_feather `VDD` on In4 is in 2 pieces (783.5 and 35.0 mm2). Neither layer is an
  item of E12 (one supply net on the layer); the cause was not examined. pcbx keeps such a plane at no more pieces
  than it found.

## 5. Results per phase

The updates below stand newest first; the list of the phases behind them is the state of 2026-12-02 11:50 and is
kept as it was written. THE PHASES AT THE END (2026-12-06 21:43; an item counts only when it is done AND verified):

| Phase | Weight | Items done and verified | Percent |
|---|---|---|---|
| Phase 0 - notes, plan, knowledge base, boards, acceptance, holdout, dashboard | 10 | 13 of 13 | 100.0 % |
| Phase 1 - reader/writer, net classifier, rules engine (pcbx rules) | 15 | 10 of 10 | 100.0 % |
| Phase 2 - checker, the judge (pcbx check) | 12 | 10 of 10 | 100.0 % |
| Phase 3 - router benchmark and critical-net engine (pcbx route) | 18 | 9 of 9 | 100.0 % |
| Phase 4 - escape / routability checker for a placement | 8 | 4 of 4 | 100.0 % |
| Phase 5 - block placer with place-route-lock loop (pcbx place, pcbx all) | 17 | 8 of 8 | 100.0 % |
| Phase 6 - KiCad plugin (PCB editor toolbar) | 5 | 4 of 4 | 100.0 % |
| Phase 7 - self-improvement loop, final holdout evaluation, deliverables | 15 | 7 of 8 | 87.5 % |
| **All phases, by their weights** | 100 | **65 of 66** | **98.1 %** |

The one item that is not counted in this table is this report itself (task C-701, phase 7's item 6): it is counted
when the six chats have read the two documents as they are laid.

Whether these phases add up to what the owner asked for is the subject of `GOAL_CHECK.md`, written every four
hours since 2026-12-02 07:10:

### Update of 2026-12-06 21:43 - FINAL: the loop is closed by the owner's order; L-702 is kept (+0.480 on the mean of the 39 rows); L-756 (B-358) was finished, judged on its rows and is NOT kept; the owner's three additions and ten new sample boards are in the project; all 85 test modules are green on the final tree; the holdout was run once - three of its four rows have a board (91.2, 90.5 and 81.1 against 93.9, 93.9 and 80.6 for the designers' layouts), the fourth was stopped by the outline check added the same day

**The last day in the owner's orders** (each stands word for word at the end of `docs/SWARM_BRIEF.md`; the decision
that carried it out is named):

| When | The order | What was done |
|---|---|---|
| 11:16 | no closed outline on Edge.Cuts: stop with a clear message; the plugin offers a dialog for the size; mounting-hole parts of the schematic are placed first | D-427, D-440: `pcbx place` and `pcbx all` end with **exit code 5** and the sentence `draw a closed board outline on Edge.Cuts first` (run.json key `no_outline`; a second closed loop beside the outline is said and is no stop) - B-372, B-376; the plugin offers the outline from a size and runs again on a copy - B-373; mounting-hole parts of the schematic stand at the corners or edges before the first block, pcbx adds none - B-374. In the tree 14:41 - 14:45: 15 of the 18 files of the last move (the other three are L-759's and the clause of L-747's), each stamped by a checker that did not build it. NOT verified by an agent: the plugin's box in a real KiCad window. |
| 11:23 | a few open-source KiCad designs as new sample boards | D-429: ten boards in `boards_new/` (2, 4 and 6 layers; motor / power, RF and high-speed, mixed-signal, simple digital), licence, source and author of each in `boards_new/README.md` and `LICENSES.md`; not in the benchmark. Each licence was confirmed at its source and the 800 listed files (63.8 MB) were byte for byte the same when fetched a second time (K-520 is CHECKER-V's, the second look CHECKER-V2's); the four things a reader should know of them stand in `LICENSES.md`. |
| 11:47 | close the loop now; what needs a long run stays behind its switch, off | D-430, D-431, D-439: ONE closing step - L-702 alone on twelve short exact rows - and the list of everything left (section 8). |
| 13:38, 14:08 | run everything at once; no memory gate except for the holdout | D-435, D-436, D-442, D-443 (D-438 taken back): one switch in the swarm tool (`python tools/swarm.py gate-rule`) - outside the holdout no job is held at its start for RAM; one condition stayed, the old gate's floor of 1.0 GB of free commit. Looked at a second time by CHECKER-V2 (K-521: it holds). The holdout ran with the gate: the tool read 'ON' the minute K-701's run had started (19:22). |
| 14:16 | before the end: all test modules through `run_tests.py`, verified; B-358 finished, judged on its rows, kept if it passes | D-437, D-441: C-710 - all 85 test modules of today's list (65 at the order's count of 2026-12-05) ran through `run_tests.py` on the final tree: 2,130 tests, 2,125 OK, none failed, 5 skipped and named; the pass met ONE red module, a stale test of the coordinator's own, mended and run again; read and stamped PASS by CHECKER-V2 at 19:18 (`results/verify/C-710.md`), counted in phase 7; B-358 / L-756 was handed in as its second form, stamped (15:13), moved with the judge's side it needs (15:16) and judged by CHECKER-B on seven of its eight rows and two more - NOT KEPT: -12.8 points, a board worse on routed %. The holdout waited for both - it measures the bytes that are delivered. |

**The holdout (K-701).** The final evaluation ran once, 19:22 - 20:13, on the tree that is delivered, with the memory
gate and nothing beside it; section 7 prints CHECKER-B's record of it unchanged (`results/holdout/final_evaluation.md`).
Two boards that were set aside at the start; route and place + route of each:

| Row | pcbx | Routed | DRC errors | The designer's layout, same judge |
|---|---|---|---|---|
| holdout_sensor_board.route | 91.154 | 100.0 % | 0 | 93.856 |
| holdout_sensor_board.place (place + route) | 90.487 | 97.32 % | 0 | 93.856 |
| holdout_tinytapeout_rp2040.route | 81.145 | 85.57 % | 0 | 80.618 (75 DRC errors) |
| holdout_tinytapeout_rp2040.place (place + route) | NO RESULT (exit code 5) | - | - | 80.577 |

Three rows have a board, each without a DRC error: their mean is 87.595 against 89.443 for the designers' layouts of
the same three rows. The fourth row ended three seconds into `pcbx all` at the stop for a missing outline that the
owner had ordered the same morning (B-372): "draw a closed board outline on Edge.Cuts first" - the board's own
drawings on Edge.Cuts leave a gap of 9.24 mm, and what footprints draw there is not counted. No board, no score; the
runner's own total counts it as zero: **65.697 over the four rows** (route 86.149, place 45.243). The row stays as it
came out, nothing was run again and no byte of the engine was changed behind the evaluation (D-446). The limit had
been named by the stop's builder and by its checker when it was built, and the coordinator had not acted on it
(D-447); it stands first in section 8 with its mend and with the user's way out, measured on a toy board behind the
evaluation: draw the missing piece on Edge.Cuts and run again. On holdout_sensor_board.route the loop's last kept
candidate acted: the second router's board (L-702; kicadroutingtools') has no open connection and 204 vias where the
own router's had 2 open and 285 vias. Each row ran once; nothing says how far a row moves between two runs on these
boards.

**The closing step: L-702 KEPT** (K-517, CHECKER-B; `results/loop_step_5.md`; D-439). The second router: on a board
with two copper layers `pcbx route` - with its own router and every net, where that router ends with an open connection
or a via - starts ONE child run of `pcbx route --backend best` in the time that is left and takes its board only when
it has fewer open connections (or as many and fewer vias) AND this run's own judge accepts it. Twelve of the thirteen two-layer route rows where the switch is asked, each OFF against ON on one kept state,
every row read exact (every OFF side published the kept state's own board to the byte):

| Row | OFF | ON | Counted | What won |
|---|---|---|---|---|
| multichannel_mixer.route | 81.121 (6 open) | 91.913 (0 open) | +10.792 | freerouting's board: 44 vias for 82 |
| synth_unknown_parts.route | 96.385 | 100.000 | +3.615 | freerouting's board: 0 vias for 6 |
| pw_foc_drive.route | 85.896 | 88.814 | +2.918 | freerouting's board: 35 vias for 39 |
| pic_programmer.route | 79.249 (9 open) | 80.315 (6 open) | +1.066 | trouting's board |
| complex_hierarchy.route | 89.379 | 90.190 | +0.811 | freerouting's board: 17 vias for 58 |
| ecc83_tube_amp.route | 96.905 | 97.501 | +0.596 | freerouting's board: 1 via for 2 |
| stickhub.route | 74.367 | 74.888 | +0.521 | fastroute's board: 39 open for 41 |
| public_devobordo.route | 65.106 | 63.513 | **-1.593** | the child run's OWN router on a shorter clock (35 open for 37) |
| synth_led_2layer, pw_test1, pw_test2, public_rp2040_minimal (.route) | | | 0 | the switch did not act: the OFF board is published |

Sum **+18.726 = +0.480 on the mean of the 39 rows**; no board worse on DRC errors, routed % or a hard rule - the loop's
rule, so KEPT. Said with the verdict and not hidden in the sum: (a) its builder's own refuter - "a two-layer row ends
more than 0.1 below its OFF side" - IS MET by public_devobordo.route: the rule "fewer open, then fewer vias" does not
see what the judge counts as engineering, and on that row the "second" board was the child's own router; the mend is
one condition and is listed in section 8. (b) Inside the child run of multichannel_mixer.route the last of four
routers was ended at its hard limit and wrote no board; the winner ended by itself with nothing open and this run's
judge accepted its board - the row counts; without it the sum is +7.934 over eleven rows and the verdict the same.
(c) automation.route, the thirteenth row, was read in the sixth step: the second router is not asked there ("181 s of the time limit are left and a second run needs 1710 s") and the kept state's own board is published to the byte - nothing moves, the verdict stands. (d) What it costs, from the twelve pairs' own records (BUILDER-B's reading): the second run was started on ten rows, its board was taken on eight, the own board stayed on two (public_rp2040_minimal.route: 22 open against 18; synth_led_2layer.route: the same counts), and on two it was not asked (pw_test1.route, pw_test2.route: nothing open, no via). The twelve ON sides took 5,171 s together where the OFF sides took 1,599 s; one second run took 15.5 s to 1,115 s (stickhub.route 98.5 s -> 1,232 s for two connections, multichannel_mixer.route 300 s -> 1,316 s for six). Where no open-source router brings copper in the second run, that run's own router lays the nets on its shorter clock and its board is still taken when it has fewer open connections - under the heading "a second router's board", which is what happened on public_devobordo.route.

**The sixth step: L-756 NOT KEPT** (K-522 and K-523, CHECKER-B; `results/loop_step_6.md`; D-437, D-441, D-444). The
owner's order of 14:16: "B-358: the fix for esc_rev1.route's 40 isolated-copper errors - finish it, judge it on its rows,
and keep it if it passes." What it does: the designer's zones whose fill reaches no pad are tied to their net by vias
behind the critical nets, with the owner's word `via_in_pad: tabs` for the FETs' tabs (D-413, `ACCEPTANCE_NOTES.md` N-029;
the judge reads the word since the same move - the 39 human references were judged again and every number is the number
it was). Handed in as its second form, stamped by CHECKER-V2 (with the switch off five rows keep their bytes), judged on
seven of its eight rows (K-522, 19 sides) and on two rows outside them (K-523, four more) - 23 sides on one kept state,
each row's sides started in the same second: three sides (off, off again, on) on automation.route, foc_g431.route and
esc_rev1.route, four on esc_rev1.place (two samples a side), two on the short rows:

| Row | OFF | ON | Counted | What the tie did |
|---|---|---|---|---|
| esc_rev1.place | 49.629 (100 open; two samples, the same bytes) | 43.188 and 35.688 (164 open on both) | **-13.941** | 2 zones, 18 vias, the six isolated-copper errors gone - and both samples end on a checkpoint of 50 items where the run without the tie holds 186 (241 items of 22 nets are taken off) |
| esc_rev1.route | 48.272 (85 open, DRC 42; two samples, the same bytes) | 49.425 (81 open, DRC 24) | +1.153 | 59 vias for the 12 zones that hang (of 16 named): isolated_copper 40 -> 12; the eleven starved thermal reliefs the INPUT brings stay (starved_thermal 1 -> 11) - the run without the tie had the time at its end to give ten of them a manual spoke, the run with it was accepted 161 s later and had 132 s left where the spokes need about 257 s |
| automation.route | 73.972 (two samples, the same bytes) | 73.924 | -0.048 | 4 vias, paid in the vias part of the score |
| public_motormonster.route | 73.488 | 73.488 | 0.000 | 1 via; no number moved |
| royalblue54l_feather.route, public_rp2040_minimal.route, foc_g431.route | | | 0.000 | asked, nothing laid: the OFF board is published |
| synth_g4_6layer.route, synth_g4_6layer.place (outside its eight rows) | | | 0.000 | asked, nothing hanging |

Sum **-12.836 = -0.329 on the mean**, and a board WORSE ON A COUNT (esc_rev1.place: routed 59.02 % -> 32.79 %): by the
loop's rule and by the owner's own condition it does not pass. The verdict's word is `reverted`; nothing is taken out -
the code stays in the tree behind its switch, off. Why the place row loses: it is the copper, not the clock - the logs' counts show it on both samples, the second of
which reached its checkpoint as early as the runs without the tie, and both end on a checkpoint of 50 items where
those hold 186. The cause is its builder's reading, not shown by a record (the run folders keep only the first
words of a refusal): once the ground zones of the inner layers are joined by vias the judge reads them as part of
the ground's way, and copper of other nets that was fine beside dead zones is refused beside live ones. The mend is named by its builder and listed in section 8. Not run: h743_fc.route
(the verdict stood before it). The switch is asked on more rows than these (wherever KiCad's check of the input names
a zone under isolated_copper): h743_fc.place and video_4layer.place are "asked, not judged", automation.place "not
known" - read off the inputs by its builder's rule, not by KiCad's word (K-504's run folders do not keep the input's
report); by the published boards of K-504 the tie would find nothing hanging on them. Said beside every number of this
step: the rows ran several at once. On esc_rev1.place - the one row where it was measured - one judgement took 161 to
203 s on its four sides where K-504's log of that row has 82 s, 2.0 to 2.5 times as long; for the other rows no
judgement time of K-504 stands beside theirs, and foc_g431.route's first eight minutes also ran beside eight jobs of
other chats.

**What the judged steps of the loop add up to.** The last full run of all 39 rows is K-504 (2026-12-04): mean score
**77.496** against **81.543** for the human layouts of the same rows. Since then every gain was judged as pairs on
single rows: L-742 +0.281, L-740 +0.023, L-736 +0.075, L-751 +0.250, L-702 +0.480 - together 43.231 points over the 39 rows =
**+1.108**, which would put the mean at about **78.6**. THAT NUMBER IS A SUM, NOT A MEASUREMENT: the mean of
the 39 rows with every kept candidate together was never measured in one run (a full run costs six to eight hours on
this PC today), and a row that runs until its clock stops follows the load on the PC. IT ALSO LEAVES OUT PLAIN CODE
THAT MOVED BETWEEN THE STEPS: in the sixth step foc_g431.route read **50.936** (DRC 0) on the kept state with nothing
tried, where K-504 has 37.186 (DRC 11) - manual spokes for the eleven pads the input brings starved, +13.750 on that
row = +0.353 on the mean, which no pair of the loop ever counted. The loop in counts: 17
candidates reached the judge or were closed before it; 8 kept (L-722, L-725, L-734, L-742, L-740 behind the switch L-726, L-736, L-751, L-702), 7 not kept (L-701, L-703,
L-726 in its first form, L-732, L-733, L-735, L-756), 2 withdrawn without a benchmark (L-723, L-747).
The loop did not end by its own rule (five candidates in a row without gain) but by the owner's order.

**The tests (C-710).** All 85 test modules of today's list ran through `run_tests.py` on the final tree: **2,130 tests, 2,125 OK, none
failed, 5 skipped and named**. The pass was not green as it ran - it met one red module, a stale test of the
coordinator's own, mended without a byte of the engine and run again; the table per folder, the parts and that
sentence in full stand in the update of 19:16 below. Read and stamped PASS by CHECKER-V2 at 19:18 (`results/verify/C-710.md`): by its own calls on toy modules the runner does what its task asks; its own sums of the 85 lines are the runner's print; every module is green by its last line on its final bytes. Its stamp does not
say: the suites with a switch tried that is off in the tree, the three tests skipped behind `PCBX_BEST_REAL` and
`PCBX_MASK_STICKHUB`, or that the pass was one call - it ran in lanes and four jobs, summed by the runner's own
`--resume`. The small things of the runner it names are listed in section 8 (point 9).

**Kept switches change what "off" means - found on the last day.** With L-702 kept, thirteen tests of its
neighbours were red on the tree: the look's test that counts how often the judge is asked, three tests of the route
stage that plant a fault in the own router and read what its settling does (in two the second router's board had
become the result; in the third the judge was asked once more, about the second board, and refused it), and nine that took "not named in PCBX_TRY" for "off" - a kept id is on whatever that variable says.
The engine was right by its builder's reading; the tests were turned (B-377, two files, stamped by CHECKER-V 18:43: the look's test and three of the route stage's five red on the tree's files with L-702 kept, green on the turned ones with the id kept and with it not kept; B-378, six files, stamped by CHECKER-V2 18:25: the nine tests of four files red on the tree's files and green on the turned ones, with L-702 kept and with it not kept - and the two files of L-756 turned beforehand: on the tree's files three of their tests fail once L-756 is kept, on the turned ones none. Test files only, no byte of the engine). The lesson is the
loop's and stands as CASE-157 in `knowledge/cases/` and in section 8: a candidate's suites are run WITH ITS ID
KEPT before its verdict is written. The coordinator wrote the kept list first and asked nobody. A checker's look
found five of the thirteen 23 to 30 minutes later, by the chance that its copy carried the new list; the other
eight were found by their builders within the next hour - five by BUILDER-B's own jobs, three by BUILDER-A's reading.

### Update of 2026-12-06 19:16 - the full pass of the tests (C-710, the owner's order of 14:16): 85 modules, 2,130 tests, none failed on the final tree; the pass met ONE red module, a stale test of the coordinator's own, mended and run again (not final: CHECKER-V2's stamp on this pass, the holdout and the final update follow)

The owner's order of 14:16: "run all 65 test modules through run_tests.py, have it verified, and count it in
phase 7." The list has 85 modules today. `run_tests.py` runs every module in a hidden process of its own and sums
them, and names every skip with its reason. The pass that counts ran on the tree as it ships - L-702 kept, behind both
moves of the day and behind the turned test files of B-377 and B-378 - in four parts between 17:46 and 19:09, at
most five modules at a time; two passes of the afternoon were stopped for the judged rows and count for nothing.

| Folder | Modules | Tests run | OK | Failed | Errors | Skipped |
|---|---|---|---|---|---|---|
| `tests/` | 11 | 235 | 235 | 0 | 0 | 0 |
| `pcbx/tests/` | 59 | 1,294 | 1,291 | 0 | 0 | 3 |
| `pcbx/checker/tests/` | 12 | 459 | 458 | 0 | 0 | 1 |
| `bench/tests/` | 3 | 142 | 141 | 0 | 0 | 1 |
| **All** | **85** | **2,130** | **2,125** | **0** | **0** | **5** |

(the runner's own sum of `tmp/coordinator/c710/pass3_all.jsonl`, which holds every module's line on its final bytes;
job C-710_c710_pass3_sum_20261206-190916. The modules' own seconds add up to 235 minutes - the longest are
`pcbx/tests/test_placer.py` with 28 and `pcbx/tests/test_route_run.py` with 23 minutes - and the largest module took
1,971 MB.) **The pass was not green as it ran: it met ONE red module** - `tests/test_shared_modules.py`, 1 of 13, a
stale test of the coordinator's own. It held the parameter list of `pcbx.route.backends.best` without the keyword
`judge` that B-318R added (in the tree since 2026-12-06 00:08). Red in its lane and red again alone; the test was
mended, no byte of the engine, and the module run again: 13 of 13. It had been red for eighteen hours unseen: no
move of a shared package was followed by a run of that module, and a full pass had never been run to its end
(28 of 65 modules on 2026-12-05) - the coordinator's slip, and the reason the owner's order was right. The five skips, each by its own
words: two tests of the real external routers (`PCBX_BEST_REAL=1`), one of 101 runs of KiCad
(`PCBX_MASK_STICKHUB=1`), one whose stored dry run is no longer there, and one that describes the time before the
final evaluation was released. The pass was read by CHECKER-V2 from the eleven results files against the 85 modules on disk (its job C-710_c710_one_20261206-191144: its own sums are the runner's print, every module green by its last line, no test module written after its line's process started); its stamp is given behind this text and is named in the final update. What the pass does not cover is said in section 8: the suites
with a switch TRIED that is off in the tree.

The files: `run_tests.py` 5eb1adf8b1f6, `tests/test_run_tests.py` c7edd944cc71 (eight tests of the runner on toy
modules), `tests/test_shared_modules.py` 0e67b16335d2 (was 023a86dc34bb). The parts, in the order they ran, each a job
through `tools/job.py`: C-710_c710_pass3_first_20261206-174630 (76 modules, 17:46 - 18:28, 75 green and the red
one, in its lane and alone), C-710_c710_pass3_six_20261206-183030 (the six test files of B-378 on their moved bytes),
C-710_c710_pass3_mended_20261206-183530 (the mended module), C-710_c710_pass3_three_20261206-184530 (the two test
files of B-377 behind their move and `tests/test_rules_and_knowledge.py` behind the last change of a case; 18:45 -
19:09); their results are in `tmp/coordinator/c710/pass3_first/`, `pass3_six/`, `pass3_mended/`, `pass3_three/`.

### Update of 2026-12-06 08:40 - the fourth step is closed with one candidate kept; on the owner's first row three builders' rows moved the score from 23.5 to 48.6 (not judged yet); two rulings of the coordinator on a judge input and on a hard rule's reading, both the owner's to overrule (not final)

88.7 % by the phase weights, unchanged (`PROGRESS.json`).

- **The fourth step (CHECKER-B's table `results/loop_step_4.md`).** L-751 - the sense pads of a shunt are held back also on
  a shunt net without an estimated current - is KEPT (01:16, D-412): pw_foc_drive.place 77.869 -> 86.947 (14 -> 3
  connections open) and pw_foc_drive.route 85.241 -> 85.896 (8 -> 4), both rows read exact (each side without it is the
  baseline's board byte for byte): +9.733 = **+0.250 on the mean of the 39**. **Said plainly: the step's other candidate,
  L-747, was NOT judged in it** (D-421, 08:17). Its rounds were moved three times in the night behind builders' rows on
  video_4layer, then the owner paused the run for a disk move (06:03 - 07:17), and since the resume his own programs
  hold about 2 GB more of the PC's memory: a round of three sides asks 3.7 to 4.4 GB and 3.8 are free. The one place the
  PC has goes to his first thing; L-747's two rows are judged in the step of his second thing, where two more candidates
  name the same rows. It has no verdict - neither kept nor reverted. The loop's count: kept 7, without gain 7, 0 in a row.
  **Since the baseline (77.496): +0.63 on the mean by the rows' counted differences** (L-742 +0.281, L-740 +0.023, L-736
  +0.075, L-751 +0.250; a full run of the 39 on the new state has not been made).
- **The owner's first thing, video_4layer - builders' rows, one clock sample each, NONE JUDGED:**

  | row | the baseline | what was tried | the row | what it says |
  |---|---|---|---|---|
  | video_4layer.route | 23.510 (499 of KiCad's 499 open) | the last judgement answered (L-724, stamped) | 30.180, 487 open | +6.67; its builder had said +6.5 |
  | | | L-724 + a via that stands on the 0.1 mm lattice (L-754) | 31.055, 475 open | +0.875 where +14 was said: REFUTED BY ITS OWN ROW, said by its builder first; not put before the judge (D-417), its task closed on a checker's FAIL |
  | | | L-724 + the vendored router fastroute for the general nets, the own router for the rest ('the flow', L-761) | **48.55, 325 open, DRC 0, no hard rule broken** | +25.04; built as a candidate (B-365), its row by the benchmark's own call runs this morning |
  | video_4layer.place | 25.926 (the same) | L-724 + the plane promised on the placed board (L-755, stamped) | 29.378: the first board of this row that carries every net (615 of 1458 open where the baseline's has 1011) | +3.452; its builder's count of connections was wrong and it said so first (D-420) |

  Under KiCad's cap of 499 listed connections every connection more is 0.110 point of the route row. What the flow's 325
  open connections end on (a checker's reading of the row's files): 235 the engine's own retry list never came to for the
  clock (a candidate: every open net asked once before any rip-up, its builder's number +4.0), 204 shut in at a pin - by
  the critical stage's copper 77, by fastroute's own 65, by the retry list's 36, by the placement 26 (a candidate: a
  reserved way out), and 24 fast nets whose pad stands on the back of the board (the second ruling below).
- **The owner's second thing:** esc_rev1.route with the designer's zones tied by vias and vias allowed in the FETs' tabs
  (L-756) was REFUTED AS RUN on its builder's row: 38.196 against 48.272 - the ties cost the row its clock and the power
  stage took one group of them back; its builder mends two faults of its own before any other row. **esc_rev1.place is a
  coin of fifteen points on every state since 2026-12-02** (D-415): five of its ten published samples have no ground
  plane on one inner layer (mean 38.3), five have it (mean 53.2) - the plan's ground zone there touches no pad and is
  filled only when a via of the run happens to reach it. Every reading of that row so far was a reading of the coin too,
  the baseline's 50.561 included. Its cure is the same tie.
- **Two rulings that change what the judge reads - each as narrow as the owner's own documents, each his to overrule:**
  (1) **D-413 / N-029:** the board foc_g431_rev1 gets `via_in_pad: tabs` - a via of the pad's own net on a pad whose
  smaller side is at least 3.0 mm and that lies in its own pour: the twelve FET tabs, nothing else. The ground is his
  report ('the tabs already sit on via fields', sources/simulation/PCB_REPORT.md 242, 325, 498, 603). 84 of the
  designer's own 223 vias in pads stay findings. The gate's reading is built in a copy; the board's file is changed only
  when gate and engine move together. (2) **D-422 / N-030:** HR-SI-01 does not count the way from a fast net's own SMD
  pad that stands on a layer without a reference to its first via - one way, at most 2.0 mm (the brief's word for an
  escape, lines 111 - 112), every millimetre still in HR-SI-02's measure. Without it such a net can never be joined: on
  public_motormonster that is all 15 fast nets of the board. No verdict of any board judged so far changes under either
  ruling; his own H743 stays named for its four nets on In4. Nothing of (2) is built yet.
- **A correction of the last update's source:** GOAL_CHECK 22 had said three rows of the baseline break a hard rule at the
  bench. By the judge as it stands they break none - the three breaks were the judge of 2026-12-04, before the planes'
  union (N-001b); CHECKER-B's second judgement of the same boards reads no hard rule broken.
- **The pause for a disk move (the owner's order of 05:58; D-418, D-419).** All six roles and the coordinator stopped
  between 06:10 and 06:20 with nothing ended; resumed 07:17 on his word. The folder now stands on another disk behind a
  junction at its old path; the job tool, the engine and one exact row (the same bytes as before the move) were shown
  before anything else ran.
- **Slips of this night, mine:** I named a memory bound of 3000 MB for a row known to hold 2850 - 2900; the job tool
  ended it 524 s in, 14 MB over (D-416: nine minutes and a later start of the judged rounds). I named a row of 2200 MB
  without giving its word in the tool: six minutes at the gate. A line of mine reached a builder that was waiting for
  its start minute. The judge gave no verdict from 01:16 to this hour - by choice until 06:00 (the builders' rows
  above), by the pause and the memory since.
- **Next:** the fifth step, frozen when the flow and the second-router candidate (L-702) are stamped: L-702's six exact
  pairs first (its builder's number +17 points over six rows), then video_4layer.route with five sides, one at a time
  while the memory is what it is - L-724 and the flow judged together.

### Update of 2026-12-06 00:24 - the third step is judged: three candidates, three kept; by the owner's order of 23:23 the loop now works on the rows that lose most - what the baseline's own files say of them (not final: no candidate for those rows is judged yet)

88.7 % by the phase weights, unchanged (`PROGRESS.json`).

- **The verdict on L-736 (00:06; D-409; CHECKER-B's table `results/loop_step_3.md`).** L-736 - the search lays one via
  where the judge reads no more than one via's current behind the connection - is KEPT on nine of its ten rows:

  | row | without it: score / open | with it: score / open | counted | how the row was read |
  |---|---|---|---|---|
  | automation.route | 72.633 / 62 | **73.972 / 53** | **+1.339** | exact: the side without it is the baseline's board byte for byte |
  | h743_fc.place | 66.720 / 138 | **67.531 / 131** | **+0.811** | exact, the same way |
  | h743_fc.route | 77.111 / 114 | **77.507 / 113** | **+0.396** | exact, the same way |
  | foc_g431.place | 63.906 / 85 (twice) | **64.134 / 84** | **+0.228** | a round of three sides at once, the two sides without it 0 apart |
  | public_motormonster.place | 74.391 / 45 (twice) | **74.545 / 44** | **+0.154** | the same way |
  | foc_g431.route, esc_rev1.route, public_motormonster.route | the same board | the same board | 0.000 | the side with it publishes the same bytes |
  | esc_rev1.place | - | - | 0.000 | the switch was never asked on that side (D-406) |
  | automation.place | - | - | not read | NOT RUN - see below |

  Sum +2.928 over nine rows = +0.075 on the mean of the 39; no board worse on DRC errors, routed % or a hard rule. Its
  builder had said +0.396 for h743_fc.route before any number; the gain on automation.route was not foreseen.
- **Said plainly about the tenth row:** automation.place needs a round of two to four hours during which nothing else may
  run on the PC. It was not run (D-408, D-409): the owner's order of 23:23 gives those hours to the rows that lose most.
  The row stands as 'not read'; its next sample on the kept state carries the switch and is read against this morning's
  (69.287 / 44 open) - a board worse than every earlier sample reopens the verdict.
- **The third step in sum:** L-742 +0.281, L-740 +0.023, L-736 +0.075 = **+0.379 on the mean of the 39 by the rows'
  counted differences** (77.496 at the baseline; a full run of the 39 on the new state has not been made). The loop's count:
  kept 6, without gain 7, 0 in a row. The swarm's own tool was swapped at 00:02:40 (C-709R: the guard round the job
  list's take-over), with no job running.
- **The owner's order of 23:23** (verbatim in `docs/SWARM_BRIEF.md`; D-408): the loop's effort goes first to video_4layer's
  two rows, then to esc_rev1.route, foc_g431.route and esc_rev1.place, then to the ten rows at 65 - 78 % routed; candidates
  for other rows wait. These five worst rows lose 8.07 of the 22.50 points the mean stands below 100. What the baseline's
  files say of them, read tonight by the coordinator, three builders and a checker (files only; nothing judged):

  | rows | what is read | whose work it is now |
  |---|---|---|
  | video_4layer.route 23.5, .place 25.9 | '0 % of 499' is KiCad's list: it ends at 499 items and the frozen score counts it. The board has 1458 connections; the published boards have 1019 and 1011 open, and a row reads 0 % until fewer than 499 are open | a fact of the measure (N-018); nothing of the score is changed |
  | the same | both rows publish only their critical nets: the one judgement of the full board was refused 52 s and 23 s too late to be answered. The board that was thrown away had about 462 and 476 connections open | B-350 / L-724 (built; its two rows run since 00:16) |
  | the same | 356 (route) and 244 (place) connections are never laid: on this board's 0.1 mm grid a new via stands 0.7 mm from a track's centre line where 0.7445 mm is needed, the exact check refuses it, and the search moves a track by what is missing but gives a via up | B-356 / L-754 (BUILDER-A: 'a via follows a push') |
  | video_4layer.place | the run promises the judge a ground plane on the fill of the board BEFORE the parts are placed (94.5 %); placed it is 83.0 %, routed under 80 % - 27 fast nets refused for a rule the benchmark does not apply to this board. All 189 parts go on the front (the designer: 103 on the back); the slow nets' spanning trees are 1.5 times the designer's | B-357 / L-755 (BUILDER-C) |
  | esc_rev1.route 48.3 | 40 of its 42 DRC errors are ten copper zones of the designer on the four inner layers whose fill reaches no pad: his 618 vias went with his tracks, the run lays 37. The score's DRC part pays for the LAST errors: 42 errors cost 14.65 of 15 points, one still 7.5 | B-358 / L-756 (BUILDER-B) |
  | foc_g431.route 37.2, esc_rev1.place 50.6 | 77 of 127 and 57 of 115 open connections went with a board that was refused for ONE starved thermal relief; foc_g431.route then publishes its critical nets alone | L-747 (built, stamped; judged in step 4) |
  | esc_rev1.place | its time: 1754 s for the blocks, 1135 s in the gate, 694 s in the judge on the blocks, 177 s for the other nets; and a board left the run's own gate that the judge refuses (a plane of the plan that carries no ground) | BUILDER-C's next reading; B-359 (a repair) |
  | the rows at 65 - 78 % routed | 'no path: the pads cannot be reached on the allowed layers' ends nearly every open connection; on the place rows the controller's pins without a way out | BUILDER-C behind B-357 |

- **A fact about the reference of two rows** (CHECKER-V's reading, `tmp/checker-v/t2_reading/READING.md`): the designer's
  finished boards of esc_rev1 and foc_g431 break 6 and 8 hard rules by the gate (HR-PWR-01: 415 and 176 findings) - his
  0.25 to 1.0 mm tracks on the 24.7 A and 35 A nets are a few thousandths of what the frozen calculator asks, and the
  rule measures a pour's neck against a route input in which every pour is at its widest (no track, no via). The run
  refuses what the gate refuses; 41 of esc_rev1.route's 85 open connections are of that kind. Reported, not adjusted.

### Update of 2026-12-05 19:22 - L-740 is KEPT: the second judged gain of the step (+0.023 on the mean of the 39 rows) (not final: the verdict on L-736 follows with the step's end)

88.7 % by the phase weights, unchanged (`PROGRESS.json`).

- **The verdict (19:20; D-404; CHECKER-B's table `results/loop_step_3.md`).** L-740 - the router's exact check
  knows KiCad's solder mask openings, the repaired return of L-726, which the loop took back on 2026-12-03 - was read on all
  ten rows it can move:

  | row | without it: score / open | with it: score / open | counted | how the row was read |
  |---|---|---|---|---|
  | stickhub.place | 72.858 / 50 | **73.481 / 48** | **+0.623** | exact: the side without it is the baseline's board byte for byte |
  | stickhub.route | 74.108 / 42 | **74.367 / 41** | **+0.259** | exact, the same way |
  | h743_fc.place, h743_fc.route, public_motormonster.route, public_rp2040_minimal.place, public_rp2040_minimal.route | the same board | the same board | 0.000 | the side with it publishes the same bytes |
  | esc_rev1.route, esc_rev1.place, public_motormonster.place | the same board twice | the same board | 0.000 | a round of three sides at once: all three one sha256 |

  Sum +0.882 over 10 of 10 rows = +0.023 on the mean of the 39; no board worse on DRC errors, routed % or a hard rule; no
  row undecided. Its builder had said +0.625 and +0.259 before any number.
- **The loop's count:** kept 5, without gain 7, 0 in a row. This step so far: L-742 +0.281 (noon), L-740 +0.023; L-736 has
  one row read (automation.route 62 -> 53 connections open, +1.339) and nine to come; its verdict about 01:20 or 03:20.
- **Two things about reading a row, found today and written into the rules of the step before a judged side showed them:**
  KiCad's own fill of one board file comes out two ways (one builder's 41 fills of two files: about one in four with other
  vertices in two zones; the judge asked six times about one board saw both and gave the same answer leaf for leaf), and
  the baseline's bytes cannot repeat on a board whose footprints get properties on load. 'The same board' is therefore
  read from what the engine laid, item for item, and from the judge's numbers (D-397, D-401, D-402, D-403).
- **Said plainly about the rounds of three:** on two place rows today's three sides agree to the byte with each other and
  stand elsewhere than the baseline's run of the row (esc_rev1.place 56.379 / 99 open against 50.561 / 115). The sides
  of one round share their clock; such a round reads a change against its own two samples and says nothing about the
  row's level on another day.

### Update of 2026-12-05 16:00 - the step runs in a faster form by the owner's order of 14:56 (not final: the verdicts on L-740 and L-736 are still to come)

88.7 % by the phase weights, unchanged (`PROGRESS.json`).

- **The owner's order (14:56 - 15:00, verbatim at the end of `docs/SWARM_BRIEF.md`):** 'use everything the PC and the
  six roles have, and speed up the loop', and to decide whether jobs may run during judged runs. **Decided (D-394,
  D-395):** what may run beside a judged round goes by the round's kind - beside rows that are read exactly (a row that
  publishes the same board every time) test jobs and builders' own rows may run, at most three jobs of the chats at a
  time; beside a row that ends by its clock only light jobs, at most two; beside a bracket nothing. The numbers behind
  it are the swarm's own probe: a thread keeps 89.5 % of its speed beside two busy low-priority threads and 77 % beside
  four, and the slowest exact row needed 79 % of its time limit. 'All jobs' stood for eight minutes and was narrowed on
  those numbers.
- **The rest of the step in its fast form (CHECKER-B's plan `tmp/checker-b/step3_plan.txt`):** three of the clock rows
  are run as rounds of three sides at once instead of brackets one after the other, the rounds follow each other
  without gaps, and the rounds that do not hang on a verdict run while the verdict is given. 520 - 638 judged minutes
  remain behind the round that runs now; the step ends in the night instead of tomorrow afternoon. The price, said
  plainly: a round of three sides at once reads a clock row less sharply than a bracket (two samples of the same state
  have stood 3.75 and 11.4 points apart on such rows) - a row that decides nothing in its round gets its bracket after
  all.
- **A row that has repeated (D-396):** a side without the candidate that publishes the baseline's board byte for byte
  HAS repeated its board; its pair is read exactly without a second sample.
- **First numbers behind the verdict on L-742** (`results/loop_step_3.md`; one row each, no verdict yet): L-736 on
  automation.route - 62 connections open without it, 53 with it, 72.633 -> 73.972 (+1.339), 0 DRC errors on both
  sides; L-740 on h743_fc.place - the same board with and without it. L-742, carried on two of the seven rows it is
  watched on so far (multichannel_mixer.route, automation.route), published the baseline's board on both.

### Update of 2026-12-05 13:51 - L-742 is KEPT: the first judged gain since the baseline (+0.281 on the mean of the 39 rows) (not final: two more verdicts of this step follow, and L-742 is watched on seven more rows)

88.7 % by the phase weights, unchanged (`PROGRESS.json` counts phases; the loop's gain shows in the scores below).

- **The verdict (12:54; D-393; CHECKER-B's table `results/loop_step_3.md`).** automation.place, read as a bracket of three
  sides one after the other on a PC that ran no job of the swarm beside them:

  | side | score | open connections (of 345) | routed | DRC errors | how it ended |
  |---|---|---|---|---|---|
  | without the change | 58.325 | 107 | 68.99 % | 2 | its checkpoint returned |
  | **with L-742** | **69.287** | **44** | **87.25 %** | 2 | its last board accepted |
  | without the change, again | 57.476 | 112 | 67.54 % | 2 | its checkpoint returned |

  The side with the change stands above both samples without it: counted +10.962 on the row, +0.281 on the mean of the 39
  rows. No board is worse on DRC errors, routed % or a hard rule; the sides' load was 6.6 points apart at most. Its second
  row, pw_foc_drive.place, published one board on all three sides (nothing changed; three judgements fewer). Before any
  number its builder had named 55 - 70 open and 'an even chance'.
- **What the change is (B-341, pcbx/route/run.py behind the switch L-742):** when KiCad's report names a place and no
  copper, the route stage used to take the nearest copper off and its mend laid the same copper back - a circle that
  ended at the time limit and left pads on islands of their pour, for which the board was then refused. Now the take-off
  asks the adoption gate against the board without the run's copper, and a net that went for such a finding is laid again
  only clear of the places KiCad named. On automation.place the islands do not form at all (read from KiCad's report of
  every judgement of the three sides).
- **What is NOT yet known, said plainly:** the change's path is also walked on seven other rows where its builder
  expected no board to move. Two builders' own sides of today show it at work there (once for the better: foc_g431.route
  passed its last judgement with 98 open where the baseline has 127). The judged step reads those rows with the change
  carried; a row that moves gets a side without it, joins the change's rows, and the verdict is read again (D-389). The
  kept list is written into `knowledge/improvements.yaml` only behind the step's last job.
- **The loop's count:** kept 4, without gain 7, 0 in a row (it closes after 5 in a row). L-740 and L-736 follow.
- **C-709 (the swarm's own lock), verified today: NOT YET** by the letter of one accept point - with six waiters at one
  stale lock the log held more than the one line asked for; no lock was lost in any round. Cause (a rename on Windows is
  no exclusive test) repaired in the copy the same hour; its second look is the next gap's; nothing is swapped during
  the step.

### Update of 2026-12-05 07:21 - the loop's third step is running: three candidates stamped, moved behind their switches and frozen; the seventh failed verification is closed on its repair's PASS (not final: no judged number of the step exists yet)

88.7 % by the phase weights, unchanged (`PROGRESS.json`). What changed since the lines of 04:26:

- **B-318, the last of the seven failed verifications, is CLOSED (06:00) on its repair's PASS** (B-318R, CHECKER-V2 05:59:
  no KiCad job is started for a question to the engine's judge; a question takes 3 - 6 s where it took 9 - 14). The repair
  lives in its builder's copy behind the switch L-702, off, and moves into the tree AFTER the step (its stand-in of
  pcbx/route/run.py is made again on the moved file, fourteen of its sixteen test jobs are green on it, D-388). The
  dashboard's queue shows no failed verification.
- **The batch of step 3 (D-386, D-390).** One of four candidates was taken back by its own builder before the batch
  (L-728: on its builder's row esc_rev1.route published the checkpoint, 35.900 against 48.272). Three were `done`,
  stamped PASS and moved in one quiet stretch (06:27:53 - 06:28:48; every file hashed before and after by its mover and
  twice by the coordinator), all switches OFF:

  | loop task | the change (builder's task, files) | what its builder expects, said before any number | its rows |
  |---|---|---|---|
  | L-742 | B-341, pcbx/route/run.py: after a finding of KiCad that names no copper the take-off is no longer blind, and the mend lays the net again only clear of the places KiCad named | automation.place ends on an accepted board near what its refused boards had - 55 to 70 open instead of 107 - 111 - 'an even chance'; pw_foc_drive.place the same board with fewer take-offs | automation.place, pw_foc_drive.place |
  | L-740 | B-330 (the repair of L-726, which the loop took back on 2026-12-03; the switch keeps its id), pcbx/route/exact.py: the router's exact check knows KiCad's solder mask openings | +0.259 and +0.625 on the two stickhub rows = +0.023 on the mean of 39 | the ten rows whose input carries a mask part |
  | L-736 | B-327, pcbx/route/core.py: one via where the judge reads no more than one via's current behind a connection | a part of a bound of +0.131 on the mean (35 of the 82 connections the baseline left open for their via count, on four rows); no row worse | the ten rows whose rules ask a group of vias |

  Before the freeze CHECKER-V ran the three test modules and the quick route suites on the moved tree: 157 tests OK with
  every switch off, 157 OK with the three together. The state run (public_devobordo.route, nothing tried) published the
  baseline's board byte for byte.
- **How the step is judged** (CHECKER-B's plan `tmp/checker-b/step3_plan.txt`; about 25 hours of judged rows, the gaps
  between them not counted): each row a candidate can move is its own pair on one kept state; a row that ends by its
  clock is read against TWO samples of the state without the candidate, and automation.place - 117 minutes a side - as a
  bracket on a PC that runs nothing else. A verdict is given when a candidate has all its rows: L-742 first (about
  13:02), L-740 second, L-736 last; a kept candidate is carried on the later sides of the rows it can move. KEPT
  only when the sum of the counted differences is above 0 and no board is worse on DRC errors, routed % or a hard rule.
  One rule was fixed today before any judged number (D-389): L-742's path is also walked on seven rows where its builder
  expects no board to move - if it is kept, those rows are watched (the baseline's board beside the first carried side;
  the change's own sentence in every carried side's log), and a finding reopens its verdict.
- **Ideas that ended at a reading, at the cost of no build:** BUILDER-B's `guards` (B-344: none of the pads the baseline's
  refusals name as starved has a thin guard) and its held line for a seam of KiCad's saved fill (read out of its shape
  eleven minutes after its task was written). What the second reading found instead is a candidate for step 4: at a
  refusal for a starved thermal relief the route stage asks its manual spoke for the NET's whole current and lays none
  (three rows of the baseline, one pad each; foc_g431.route publishes its checkpoint with 127 of 241 open for that one
  pad) - B-348, the spoke at the pad's own current as the kept change L-734 has it.
- **Two tool defects found and repaired in copies by the coordinator (the owner's order of 03:49), neither in force yet:**
  the lock of the swarm's own files let TWO WRITERS IN AT ONCE under contention (seven new tests, all failing on the tool
  in force; C-709 - its verification is owed by CHECKER-V2), and `run_tests.py` now runs every test module in a hidden
  process of its own (C-710, in the tree; ONE full run of all modules is still owed).
- **NOT DONE, said plainly:** CHECKER-V2's chat was to be replaced by a fresh one at 06:07 and the new chat had not started
  at 07:21 - it needs the owner's script; C-709's verification and six second looks wait for it. `python tools/swarm.py
  changed` says: 14 verified task(s) whose files changed after the verification - the three files of the batch moved under their stamps; the checkers lay those
  second looks during the step. Disk: 9.95 GB of the 15 allowed (13.07 at 04:42). 48 knowledge cases (CASE-105 ...
  CASE-152) are written and staged; they enter `knowledge/` after the step's last job, because `knowledge/` is part of
  the state the step is judged on.

### Update of 2026-12-05 04:26 - the seven failed verifications are ended, each in one of the owner's three ways; the method rule HR-METHOD-03 is named as not followed (not final: step 3 of the loop is being prepared, no candidate is judged yet)

88.7 % by the phase weights, unchanged (`PROGRESS.json`). What changed since the lines of 02:43:

- **The owner's orders of 03:49 and 03:51 (word for word in `docs/SWARM_BRIEF.md`):** 'check the to-do list for any open
  task that is not part of the loop, and handle it yourself', and 'Do the same for the 7 failed items in the verification
  queue (B-506, B-318, B-322, B-321, B-508, B-324, B-322R): repair, verify again, or close each one.' The dashboard had
  shown each of the seven as 'FAILED: its builder repairs, then its checker again' - for up to 2 days 16 hours - and for
  six of them that sentence was true of nobody: their repairs had been built under task numbers of their own and the failed
  task itself was never looked at again (D-382).
- **How each of the seven ended.** A closed task carries its reason in `swarm/TASKS.json` (status `closed`, field
  `closed`); no checker's failed stamp was changed, and every reason was read by the task's builder and its checker against
  their own files and stamps (three sentences corrected, D-384, D-385).

  | task | what its verification failed on | how it ended |
  |---|---|---|
  | B-321 (manual spokes for every starved thermal relief; L-722) | four starved pads of foc_g431 were left without a spoke: the net's 35 A was asked where `rules.json` gives the pads a neck | CLOSED - repaired by B-321R (passed), IN FORCE: the loop kept L-722 and L-734 (foc_g431.route 40.413 -> 52.413, starved reliefs 4 -> 0) |
  | B-506 (the placement model counts a pad's spokes) | on one board the model is sure of two spokes at one pad (C4.2 of public_devobordo) where KiCad's fill counts one | CLOSED - repaired by B-506R (passed), which stands behind the switch L-738, OFF: a known limit in force (below) |
  | B-322 and B-322R (the router's exact check knows KiCad's solder mask openings; L-726) | the check against KiCad at a touch of an arc, below a micrometre at curves, and at a drawing without a stroke | CLOSED - the loop took L-726 back on 2026-12-03; both are repaired in B-330 (passed 02:38), which is a candidate of step 3 (L-740) |
  | B-324 (copper that hangs on nothing is swept off; L-732) | the sweep took plane vias that stand in a fill, and a track end beside its pad | CLOSED - the loop took L-732 back on 2026-12-03; its repair B-324R is built, NOT yet verified, and returns to the loop as L-739 |
  | B-508 (the controller's fan-out before its own capacitors; L-703) | by the letter of HR-METHOD-03: a lane kept free is not a reserved via site, not every pin, the IC's own layer | CLOSED - the loop took L-703 back on 2026-12-03; its repair B-508R was never built and is closed with it (below) |
  | B-318 (an external router's copper held to the engine's judgement; L-702) | every question to the engine's judge started two KiCad runs of its own | OPEN, REPAIRED TODAY - B-318R is built (its sixteen test jobs were green at 00:53 and run again on the tree of now); its two rows and its checker's measurement run before the batch of step 3 closes |

- **HR-METHOD-03 AS WRITTEN IS NOT FOLLOWED BY THE ENGINE IN FORCE.** The owner's method rule asks that every pin of the
  main controller is fanned out before ANY other part is placed in its breakout zone. The placer in force places the
  controller's own decoupling capacitors first and routes the block afterwards (D-204, D-214). The rule as written was built
  behind a switch (B-508, L-703: a lane kept free for every pin that leaves the block) and judged by the loop on 2026-12-03
  together with L-735: inside their time limit public_rp2040_minimal.place 34 -> 21 open (+3.344), stickhub.place -0.758,
  public_devobordo.place 35 -> 27 open with one starved thermal relief (-5.604); by its clock esc_rev1.place ended without a
  board (a hole of the tree that B-510 has closed since); -51.319 summed over the five rows: TAKEN BACK. Its lines stand
  in the tree, off. What a repair by the letter would meet, measured by BUILDER-A without a row
  (`tmp/builder/b508r/numbers.md`): a lane for EVERY pin leaves 2 of the 5 supply inputs of public_devobordo's controller
  and 7 of the 11 of public_rp2040_minimal's no place for their capacitor inside 1.0 mm - the rule as written and the
  judge's limit for decoupling capacitors cannot both be kept at those pins. The fan-out first can return only as a new
  loop task with a hypothesis on today's engine; its builder names none before the starved 'island' pads it costs on
  public_devobordo are held (twice the row gained the same eight connections and paid with the same pad).
- **A known limit of the placement model in force (B-506).** A pad whose two spokes are joined by a neighbour's copper
  inside the pad's grown outline is counted as two spokes by the model and as one piece by KiCad's fill: C4.2 of
  public_devobordo (the same shape without a starved pad: R205.2 / R305.2 of complex_hierarchy). What the model misses
  KiCad's own check still names on the board the judge is handed. The repair (B-506R) is in the tree behind L-738, off; on
  the kept state its builder's row scored as without it (72.836, 35 of 136 open; one sample a side), so it is no candidate
  of the loop - after step 3 its rows are measured off and on, and if no board changes it goes in force as a repair. Also
  true of B-506 and never stamped: its accept point 'the small place rows no worse than before' is not met by its letter
  on one row - public_devobordo.place has 35 of 136 connections open against 29 in B-502's report, written before the
  thermal rule; the rule itself is the cause by the checker's measurement (without it 27 open and one starved pad,
  S 69.288; with it 35 open and none, S 72.836; one sample a side).
- **The baseline judged again with the repaired judge (K-224 `done` 03:58).** Broken hard rules 4 -> 0 in three place rows
  (public_motormonster.place 2 -> 0, esc_rev1.place 1 -> 0, foc_g431.place 1 -> 0) BY THE JUDGE'S READING of the planes
  that carry a return current, not by the engine; no score moved (mean 77.496), the 39 human references the same (81.543);
  told to the owner at 02:18 before any number, and at 03:46 with the result. Phase 3's verification holds on the rejudged
  rows (the same six route rows count where four are needed).
- **Step 3 of the loop, named before any number.** Candidates: the set L-728 + L-736 (the via count a current asks),
  L-740 (the mask openings, repaired), L-742 (the route stage's circle of take-off and mend on automation.place, the
  baseline's largest known loss). CHECKER-B's plan (`tmp/checker-b/step3_plan.txt` c8bb08c1c50a): 1486 minutes = 24 h 46
  from its first job, on a PC whose free memory carries two sides at a time; a verdict after each candidate. How a row is
  read was ruled before the first pair (D-378, D-383, D-384): a row has repeated its board when the two files hold the
  same bytes, the same items in another order, or the same items but for their identifiers - found tonight: a row that
  lays several manual spokes lays them in the order of KiCad's report, which is not fixed, so the same copper can stand
  under another checksum (its repair is B-342, after the step).
- **What the coordinator builds itself on the order of 03:49 (D-381):** the lock of the swarm's own files judged by the
  lock file's age (C-709); `run_tests.py` running every test module in a hidden process of its own - 62 modules, 1673 test
  methods by CHECKER-V's count, too much memory for one process (C-710); the night's cases written into `knowledge/`.
  Stamps stay the checkers', and a role deletes only in its own area.

### Update of 2026-12-05 02:43 - phase 6 is complete: the plugin was driven by real clicks in KiCad 9.0.6; the loop runs again on the owner's order (not final: its third step is being prepared, no candidate is judged yet)

88.7 % by the phase weights (`PROGRESS.json`; phases 3, 5 and 6 complete; phase 7 at 2 of 8 items - the loop `doing`). What
changed since the lines of 2026-12-04 23:22:

- **The owner's order of 00:19 (word for word in `docs/SWARM_BRIEF.md`): 'start the loop as soon as phase 6 is complete.'** The
  loop was started in the minute `done K-601` came, 02:37 (D-375, D-379), after 30 hours and 51 minutes of halt. No deadline
  is named: it closes by its rule, five candidates in a row without gain (the count stands at two).
- **K-601: what the plugin did in a real KiCad 9.0.6 (CHECKER-V; a KiCad it started itself on a scratch copy;
  `results/verify/phase6_verification.md` section 7.4, evidence `results/verify/k601_gui/`).** BY REAL CLICKS, sent 00:43 -
  01:17, 01:22 - 01:40 and 02:19 - 02:33: the entry under Tools > External Plugins; the first window with the saved board and
  its save time; 'Route' and the time; the run window while the run goes and when it is done (9 connections, 0 open, gate ok);
  **the result board byte for byte the command line's, in four whole runs** - the last with the repaired judge as its gate; a
  push while a tool is on refused in one plain sentence with the button live again; the push by its button - 26 tracks and 4
  vias, every item compared with the result file, 0 nanometres off, footprints and zone untouched; ONE Undo by KiCad's own menu
  ('Undo pcbx route: 26 tracks, 4 vias'); a run ended with Stop ('NO result', the folder holding what the window names); a Stop
  that arrives as the run finishes (the result whole, the push live - seen once); a check whose line and button name
  check.json; File > Quit by the menu. THROUGH KiCad's API, without a click: the push and its Undo, a second push without
  doubles, five refusals with nothing created. Nothing was ever saved.
- **What was NOT seen in the real window - said first to the owner, written as NO in the report.** The box 'Enable KiCad API'
  in KiCad's Preferences: that menu opens by no click the tool can send (the API answered every read and every push); the
  passing label 'stopping ...'; on the final bytes the wrap of a verdict line longer than the window (measured instead in the
  plugin's window built in KiCad's own Python and never shown: 720 readings at 100 / 125 / 150 %); a screen scaled above 100 %;
  the two 'Open ...' buttons were never pressed. NOT SETTLED: the exact rule by which a clicked menu of KiCad opens - at times
  none did; the same in a fresh KiCad that had never run the plugin, and one real click into the frame brought them back, so
  it is not the plugin's (CHECKER-B's probe of the closed run window: nothing left alive, the parent enabled, 16 closings).
- **Eight defects of the plugin were found and repaired in two evenings (three on 2026-12-04, five in B-604); two of them only the real window could show - the button's label after a check and the seconds after a push.**
  B-602 (a push into a busy KiCad ended in a traceback), the nanometre cut by the client library's `from_mm()`, B-603 (a
  stopped run was called 'done') - 2026-12-04; and B-604, in the tree 2026-12-05 02:16:36 (D-377): the verdict line of a
  stopped run was cut at the window's edge and the window could be narrower than its own buttons (CHECKER-B's measurement);
  after a check the button said 'Open the report' and opened check.json (seen in the window); a run that could not start was
  called 'a result, not a crash' (BUILDER-B, reading the diff before `done`); after a push the run's seconds were counted anew -
  '16 s' became '434 s' (seen in the window at 00:5x, built and verified by 02:05). Each later finding was ruled INTO the
  open task instead of a task of its own: one verdict, one set of stamps, one move.
- **K-224, a repair of the judge, is in the tree (02:17:29; D-377):** for the two hard rules that give credit for a ground
  plane, a plane the RESULT really has counts, measured by the judge on the result. It moved on its builder's own proof, as the
  judge's two earlier repairs did; what stands for a second look is the judge's suite in the tree (447 tests, running) and the
  rejudge of the baseline run, which names every row that moves. SAID BEFORE ANY NUMBER OF IT EXISTS: the broken hard rules are
  expected to go from 4 to 0 in three place rows by the judge's reading, not by the engine; no score is expected to move.
- **How a gain is read from the third step on (D-378; fixed before any number of the step).** The bar 'a gain counts from 0.1
  on the mean' was our own, 'assumed until measured'. Measured since (CHECKER-B's records): a run in which no clock ended
  anything publishes the same board byte for byte (12 of 12 pairs under two loads); the only runs that differed carried a
  sign of a clock. So every row a candidate can move is its own pair, OFF and ON on one frozen state; where the OFF side
  repeats the kept board and no clock shows, the difference is the change's and the owner's rule applies as it reads (the
  total improves, no board worse - read on the counts); where a clock shows, the row carries a second OFF side and counts
  only beyond the difference of the two.
- **The candidates of the third step, each named before a number:** the via count a current asks (L-728 + L-736; on the
  baseline 82 open connections on 8 rows carry the router's sentence 'its current needs N vias at one and the router lays
  single vias'; the set reaches 40 of them - bound +0.166 on the mean; 37 need a GROUP of vias at a layer change, which
  nobody has built); the solder mask openings in the exact check, repaired (L-740; +0.023 expected); the sweep of hanging
  copper, repaired (L-739; a loss undone); the placer's starved pads (L-741). And the largest known loss, read tonight by
  BUILDER-C down to its lines: automation.place publishes its checkpoint with 111 open connections where its refused boards
  had 48 - 51, because the route stage takes copper off and its mend lays it back at once - 0.42 of the 0.55 points the
  baseline lost on the mean; the change that ends it is asked of the route stage's builder. The judged step, once its batch
  is in the tree: 15 rows, six of them with a second OFF sample, about nine hours (CHECKER-B's plan).
- **Slips, said as they were (the coordinator's):** a reason read from code by the builder of a change was written into a
  ruling as a fact and proved wrong after the move (D-374; the ruling stood on its other reason); a minute was typed from the
  head four times and '55 hours' once (30 h 51 min) - each set right before it was used; `PROGRESS.json` showed 86.8 % for 45
  seconds at the loop's start because an item was counted from 0 (D-379; the helper finds the item by its text now).

### Update of 2026-12-04 23:22 - phase 6: the plugin's repairs are in the tree and its push is measured against a real KiCad for the first time; what is left is the rest of the plugin's window (not final: K-601 is open, the loop waits for the owner's word after phase 6)

87.5 % by the phase weights (`PROGRESS.json`; phase 6 at 3 of 4 - its four builder tasks B-600 ... B-603 are verified and in the
tree, K-601 is `doing`; phase 7 holds the halted loop). What changed since the lines of 09:32:

- **The owner's orders of the day (word for word in `docs/SWARM_BRIEF.md`).** 18:48: phase 6, the plugin, is finished BEFORE the
  loop starts (D-363; it takes the place of his order of 2026-12-03 21:44). 20:23: nothing of the swarm shows on his screen (D-366).
  21:09: phase 6 before phase 7, as fast as possible, every role that can shorten it; K-601's part in a real KiCad window is
  allowed again for K-601 only; 21:12: nobody tells or asks him when to leave the PC (D-368). The loop stays halted until his
  word after phase 6.
- **The pause came as a power cut** (13:54 - 18:31; D-360, D-361): `swarm\STOP.txt` was written at 13:54:12 on battery, the PC went
  down about 13:57 and started again 18:27; all six workers came up in new chats from their own handovers; three jobs that were
  cut ran again from their start; nothing else was lost.
- **Two moves into the tree, each on stamps laid on the very bytes that moved, each hashed twice after it.** 21:45 (D-369): B-339 -
  the placer's thermal kind no longer calls a spoke between two rule areas 'blocked' without asking (in force, no switch; the six
  tier 1 place rows byte for byte the baseline's, `results/verify/K-510.md`; 15 probes the same) - and B-602, the plugin's push.
  23:17 (D-372): B-603, the plugin's Stop. `python tools/swarm.py changed` names no task of phase 6.
- **Three defects of the plugin were found tonight before a user met them - two by reading, one by a checker's measurement, none
  by the window.** (1) A push into a KiCad that is busy (a tool active, a box open) ended in a traceback; now one plain sentence,
  exit code 5, nothing created, and the push button is live again (B-602). (2) The push cut one nanometre from some coordinates:
  the client library's `from_mm()` truncates (133.45 mm became 133449999 nm; 2 of 19 tracks of synth_led_6layer) - B-601's code,
  whose verification of 2026-12-02 ran on two boards that hold no such value; mended by rounding, with a test of every item
  (CHECKER-B's finding, 21:20). (3) A run ended with **Stop** was called 'done - with open connections': the stopped engine has
  exit code 1; now 'stopped by you after N s - NO result ...', said from what the run folder really holds, the push grey (B-603).
- **K-601 against the real KiCad 9.0.6 (CHECKER-V, a KiCad it started itself on a scratch copy; `results/verify/phase6_verification.md`,
  sections 2 and 7).** WITHOUT A PRESS, through KiCad's own API - until tonight this stood on a stand-in only: a route run started
  as the plugin's window starts it (9 connections, 0 open) is PUSHED INTO THE OPEN BOARD - 26 tracks and 4 vias, every item
  compared with the result file: 0 of 30 differ, to the nanometre; the 7 footprints and the zone untouched; nothing saved. ONE
  Undo takes exactly that copper back. A second push lays the same 30 items, no doubles. THREE REFUSALS, each one plain sentence
  with nothing created: another board's run (exit 2), the board saved again since the run (exit 2 - measured after the owner saved
  the scratch board by accident at 22:22), KiCad busy because a box is open (exit 5). BY A PRESS: at 22:32:45 Tools > External
  Plugins > pcbx - the plugin's first window opened, names the saved board and its save time and offers Check / Rules / Route /
  Place / All. **STILL OPEN:** the choice and the run through the window, the result window, a push while a tool is on, and exit
  code 3 (KiCad not running). Presses are sent only while CHECKER-V's chat is the open one in the agent host and KiCad's windows are on
  the screen; the pass stands at that first window since 22:37.
- **The owner's screen.** One idle KiCad window stood on it for an hour (19:23 - 20:24, 30 presses refused), and several hundred
  console windows flashed from the chats' Python tools until his picture of 20:23 showed one: a plain `subprocess` call from a
  chat's Python tool gets a console of its own. Mended in all seven chats - every such start carries CREATE_NO_WINDOW (D-366,
  D-367).
- **Beside phase 6, nothing of the loop.** B-333 (the same bytes from the same input whatever identities KiCad adds on load) was
  taken back by its builder at 20:26 - on `pcbx all` the first build held a PLACED board's fill against the user's input - and is
  `done` again 22:28 on the mend; a limit is named and not built: `pcbx all` on an old-format input whose placement moves a part
  (no bench row is such a case). K-224 (the judge counts a ground plane the result really has) is prepared; its move and ONE
  rejudge of the baseline follow phase 6 - the rejudge will show the broken hard rules 4 -> 0 in three rows by the judge's
  reading, not by the engine. B-318R and B-324R are green in copies; their rows wait for the owner's word.
- **Slips, said as they were (the coordinator's):** 'mains off, a stop at 19:13' told on one source and taken back after four
  minutes (D-364: the battery decides); 'not the workers' told at 20:25 and taken back at 20:31; the push and its Undo stood
  behind the first press in every plan although they need none - two hours of the pass waited for nothing (D-370); the dashboard
  showed 35 unread lines because the read mark was not moved (D-371, mended in the tool).

### Update of 2026-12-04 09:32 - the loop is halted by the owner; phases 3 and 5 are closed in the tree; the new baseline of the 39 rows is measured (not final: the loop waits for the owner's word, the work pauses at 15:00)

87.5 % by the phase weights (`PROGRESS.json`; 59 of 66 items; phase 3 and phase 5 have every item done and verified, phase 6 is
`blocked` - WAITING, by the owner's order after phase 7 -, phase 7 holds the halted loop). What changed since the lines of 2026-12-03 13:39:

- **The owner's orders of 2026-12-03 19:46 and 21:44 (word for word in `docs/SWARM_BRIEF.md`; D-310, D-329).** The improvement loop is
  HALTED: no loop step is judged and no loop task started until phase 3 is complete, B-323 and B-510 are in the tree and ONE full run
  of the 39 rows on that state is the new baseline - then the coordinator's report and the owner's word. Plugin work (phase 6) comes
  after phase 7; K-601 stays open and uncounted (it needs about 20 minutes with one chat showing in the agent host).
- **Four moves into the tree, each on stamps given on the very bytes that moved, each hashed twice after it.** M1 (2026-12-03
  22:52): B-323 (the route order) and B-334 (B-303R in force as plain code). M2 (00:58): B-510 and B-512 - `pcbx all` never ends
  without a board - and B-506R behind its switch L-738. M3 (02:34): B-500R - a refusal of the thermal kind is lifted where an exact
  count of the pad's spokes says KiCad would not name it (designers' positions refused 65 -> 46 on 18 layouts, false alarms 23 ->
  4). M4 (09:02): B-336 - that exact count by KiCad's own rules (the island rule, KiCad's prune of small pieces, a manual spoke only
  where its far end is seen on copper KiCad keeps; where the count would have to guess it lifts nothing and claims nothing); on the
  checker's scene of 53 cells filled by KiCad 9.0.6 a refusal lifted for a pad KiCad names: 0, where the bytes before had 10.
  Phase 3 was called complete 00:13, phase 5 after M4.
- **THE NEW BASELINE (K-504, `results/loop_baseline.md`; D-354).** One full run of the 39 rows, 02:51 - 07:34, one state from the
  first row to the last (engine 9e0fc0367398; kept L-722, L-725, L-734; nothing tried). **Mean of the 39 rows 77.496** - 21 route
  rows 78.455, 18 place rows 76.378. EVERY ROW HAS A BOARD (K-501 of 2026-12-02: 37 of 39). Beside K-501 74.491; beside 'nothing
  kept' (the frozen tree's samples) 75.988: **+1.509**; beside each row's last judged sample 78.045: **-0.548**. `bench/score.py
  acceptance`: route PASS (6 rows meet the limit, 4 needed), place PASS (5 rows, 3 needed). 13 rows are complete (no open
  connection, no DRC error) - the same 13 as in K-501. Engineering checks on K-501's 37 rows: E3 318 of 964 (293), E4 278 of 523
  (276); hard-rule breaks 4 in three rows (3 in two).
- **What got better against the last sample:** foc_g431.place +6.4 (open 96 -> 72), esc_rev1.route +4.3 (105 -> 85, DRC errors 52
  -> 42), video_4layer.place +3.2, esc_rev1.place +1.2 (DRC 7 -> 1), public_rp2040_minimal.route +1.0; royalblue54l_feather.place
  and video_4layer.place end with a board where K-501 had none.
- **What got worse - and how it is read.** Nine rows are worse than their last judged sample beyond the spread they had shown;
  seven of them had ONE earlier sample, K-501's, on an earlier tree. Each gets a side-by-side pair [the state of its last sample |
  the baseline state] under one load (K-509). The two that are in: multichannel_mixer.route (1 -> 6 open, -8.8) and
  pw_foc_drive.place (13 -> 14 open, -3.4) - each state repeats its own result: THE LOSS IS THE TREE'S, made by the repairs and
  kept changes between 2026-12-02 and the baseline, not by the load. Still running at the time of writing: automation.place
  (routed 90.4 -> 69.0 %, open 33 -> 107, at its clock, below all five earlier samples - the one large loss), foc_g431.route (DRC
  errors 4 -> 11), h743_fc.route (104 -> 114 open), h743_fc.place (129 -> 138), automation.route (58 -> 62),
  public_motormonster.route and .place (one connection each). Their sentences are in `results/loop_baseline_pairs.md`.
- **THE PAIRS, ALL IN (added 13:41; K-509, ended 13:35; `results/loop_baseline_pairs.md`).** THE LOSS IS THE TREE'S on seven of the
  nine named rows - each state repeats its own result side by side, four rows byte for byte: automation.place (35 -> 111 open),
  multichannel_mixer.route (1 -> 6), h743_fc.route (104 -> 114), h743_fc.place (129 -> 138), automation.route (58 -> 62),
  pw_foc_drive.place (13 -> 14), public_motormonster.route (40 -> 41). NOT THE TREE'S on two: foc_g431.route's DRC errors 4 -> 11
  (the older state has 11 too under the same load; both sides return their checkpoint) and public_motormonster.place (both states
  give 45 open today - the baseline's 46 was scatter). The same row on four kept states: multichannel_mixer.route lost its five
  connections between K-501's snapshot and the frozen tree of batch 1 (not by the loop's kept changes and not by M1 - M3);
  pw_foc_drive.place its one between the second step's state and the baseline. WHY automation.place (read from the two runs' own
  files, no row): the route stage of `pcbx all` falls back to its checkpoint after five refusals in a row - from the fourth on for
  HR-OUT-03 alone, 4 - 5 starved thermal reliefs where the input has 2 - and gives a board with 48 - 51 open up for the
  checkpoint's 111; no manual spoke is tried before the fall-back. Nothing is taken apart by a row and nothing repaired: the loop
  is halted.
- **Rows bound by time:** five end at their time limit (automation.place, video_4layer.place, video_4layer.route, esc_rev1.place,
  foc_g431.route), four more at a block's budget; none is over its limit. video_4layer routes nothing in either stage (499 open).
- **A lesson of the baseline, said as it is:** the loop judges a change against its own off side; the repairs that went into the
  tree without a switch between the two full runs were watched on tier 1 rows only. Six rows lost connections without anybody
  seeing it until the full run. A move without a switch should have a full run behind it, or the pair of the two states on every
  row with a single sample.
- **What the thermal kind is known to miss (`results/verify/B-336.md`, its last section; D-356).** The exact count is right where
  it is asked; the count of distances, which the placer's search asks at every place, lets pass 9 of the scene's 53 cells that
  KiCad names (a spoke into an island of fill; a spoke between two rule areas that KiCad lays at exactly the zone's minimum
  width). A miss is a DRC error on the published board, which the judge counts. B-339 repairs the second class; B-506's own
  failed point (C4.2 of public_devobordo.place) stays with the loop.
- **The swarm's own rules:** a job is no longer ended in the middle on low RAM (the owner's decision of 2026-12-03 22:27; the
  switch `swarm/LOW_RAM_END.txt` is off) and no longer by its cap while RAM is free (C-706: `swarm/CAP_RULE.txt` = soft since
  09:03 - of 42 jobs the cap had cut, 21 had a cap too low for what they needed). ES is 12.44 GB of 15.

NOT STARTED, AND WHY: the improvement loop and the holdout - they wait for the owner's word on the baseline (his order of
19:46). Phase 6 is not finished: K-601 must be done in the real KiCad window.

### Update of 2026-12-03 13:39 - the second step is judged: one switch kept, five not; two defects found from the judged files; K-601's window waits for the owner (not final: the run pauses at 15:00)

85.5 % by the phase weights (`PROGRESS.json`; 57 of 65 items; phase 6 item 3 is `blocked` since 13:37). What changed since the lines of 10:28:

- **The verdict of the second judged step (13:34, D-301; `IMPROVEMENTS.md`; CHECKER-B's table `results/loop_step_2.md`).** Three candidates
  side by side from the kept state [L-722, L-725] of the moved tree, 27 sides of 11 rows in one job (10:31:37 - 13:29:27), every side its
  own runner process from one kept snapshot, every row that ends by its clock with a second sample of its off state. How it is read was
  written before a number of it existed (D-294).
  **L-734 KEPT** - a manual spoke takes the pad's own current, else the pad's neck of rules.json, else the net's: on the two long route rows
  its side holds every copper item of the off side and spokes more. foc_g431.route 40.413 -> 52.413 (starved thermal reliefs 4 -> 0, DRC
  errors 4 -> 0; the four pads on a 35 A net get their spokes at their necks), esc_rev1.route 43.979 -> 43.991 (3 -> 1); the two public route
  rows unchanged. +12.012 summed = +0.308 on the mean of the 39 rows, no clock in it, no row worse.
  **L-701 + L-732 REVERTED** - esc_rev1.route 93 of 244 open against 105 and 105 on the two samples of the off routing (+1.444);
  foc_g431.route 127 of 241 open against 122 and 122 (-1.489): worse than both samples, a loss that counts; nothing on three small rows;
  sum -0.045.
  **L-733 REVERTED, meaning not kept** - no run of the step fell back to its checkpoint; it made its copy on one row (10.9 s) and changed
  no published board. The coordinator reads a set's switches each on what it shows by itself (D-295, written after the lots that hold
  its rows and said so; the stricter of two readings, the owner's to overrule).
  **L-703 + L-735 REVERTED** - inside their limit: public_rp2040_minimal.place 34 -> 21 open (+3.344), stickhub.place 52 -> 49 open
  (-0.758 by the score's parts), public_devobordo.place 35 -> 27 open with ONE starved thermal where the off state has none (-5.604; rule 9).
  By their clock: esc_rev1.place ended with EXIT 3 AND NO BOARD where both samples of the off state have one (49.398 / 106 open and
  37.963 / 139 open); foc_g431.place 94 open between its two off samples (96 and 80), counts for neither. Sum -51.319.
- **The kept state.** First batch, by the kept two's own rows: 75.988 -> 78.115 - and royalblue54l_feather.place, run once on the kept
  state alone in this step, has its board at 70.414, byte for byte the night's ON board (what L-725's verdict had left unmeasured). With
  L-734's rows: 78.423. The kept state as a whole has still not been run on the 39 rows.
- **Added 14:36 - the last gap (13:30 - 14:35), every job ended by itself.** The kept list is in the tree since 14:35: `kept: [L-722, L-725, L-734]` (`knowledge/improvements.yaml`, sha256 ddaeee030121; D-307). Stamps: B-321R PASS (14:01), B-325 PASS (14:05), B-324 FAIL by measurement (13:30); B-502, B-507, B-504, B-100, B-102, B-103, B-501, B-105 PASS at a second look; B-330 and B-500 measured, not stamped; B-506R `done` in a copy. THE ROUTER'S WALK BY MEMORY ADDRESS (B-323) HAS ITS PROOF: on the tree two runs of ONE state end public_rp2040_minimal.route with 18 and with 21 connections open (CHECKER-V2); with the walk in the graph's own order four runs - two sets of files, and one state twice - end it with 18 and the same copper (BUILDER-A), and two different exact.py files route stickhub.route to the same bytes (BUILDER-B). Its move waits for the owner's word (D-249, D-304). That row's BYTES still differ from run to run for a second reason - KiCad 9 gives random uuids to the properties it adds to an old-format input (task B-333, D-305). B-511R is written (L-735's answer must hold against the last stage; its builder's pair: L-703 alone 64.76 with two starved pads, with L-735 67.232 with one).
- **What a second sample of the off state is worth.** In ONE round, on ONE state: esc_rev1.place 106 and 139 open (two placements; one
  accepted its last board, one returned its checkpoint), foc_g431.place 96 and 80 open; esc_rev1.route and foc_g431.route the same routing
  twice, copper for copper. On the rows where the off state repeated itself, a difference of five connections was the candidate's own -
  and was looked into; on the rows where it did not, a difference of two connections counted for nothing.
- **Two defects found from the judged files within the step's own hours, each with a task.** (1) L-732's sweep (D-298): `ripup.hanging`
  called a via hanging when it joins nothing but fills of its net, and held a track's end only when the end point lies in the pad; side a
  swept three GND vias on each long row and publishes no GND via on foc_g431.route where the off state has seven. Found by BUILDER-A on
  its own side 36 minutes after it ended, measured by CHECKER-V2 with KiCad's own check; B-324 is stamped FAIL on that clause, the repair
  B-324R is built in a copy (KiCad asked on five boards: no item named that KiCad does not call dangling). (2) THE LAST STAGE'S FALL-BACK
  (D-300): on esc_rev1.place with L-703 + L-735 the placed board was accepted WITH a manual spoke (C23.2); the last stage took that
  spoke off as 'copper of this run' with everything it had laid, could not lay it again, and ended 'no accepted board to fall back to'.
  That hole is in the tree without any switch - the same end can meet the kept state and a holdout board. B-510's clause (2) ('a row
  that has had an accepted board never ends without one') is read by its letter for it; task B-332 (a place that is legal only because
  block copper stands in all of a pad's spokes) is added. Nothing of either is in the tree.
- **Stamps.** B-324 FAIL on one clause, by measurement (13:30). B-321R and B-325 are measured and wait for rows of the last gap; a clause
  whose job was never run is no FAIL - such a stamp waits, also over the pause (D-297). B-303's one failed point stays open on the kept
  state: its repair B-303R (PASS) sits behind L-701, which is not kept; phase 3 stays at 8 of 9 items.
- **Phase 6: K-601's part in a KiCad window is blocked for the owner's hand (D-302).** CHECKER-V started KiCad on the coordinator's word
  at 13:31; KiCad 9.0 opened with its own first-time window 'Data Collection Opt In'. That choice is the owner's: no chat pressed,
  answered, closed or went round it. Until it is answered nothing in that KiCad can be used and the window part is 'not reached'.
- **The loop's count:** kept 3, without gain 7, 'in a row' 2 by the order the rows ended. The six verdicts are one step; entered with
  the kept one first the count would read 5, the number that closes the loop - the rule was written for changes judged one after
  another, and the reading is the owner's. No deadline of the loop stands (D-271).
- **Dropped and corrected on the way:** task B-331 (its builder took its premise back within the hour, D-296); the hypotheses of six
  loop tasks (four had carried L-722's by a copying slip of the coordinator, D-299).

### Update of 2026-12-03 10:28 - the first batch is judged, the changes it waited for are in the tree, phase 3 is verified (not final: the run pauses at 15:00)

85.5 % by the phase weights (`PROGRESS.json`; 57 of 65 items). What changed since the lines of 02:30:

- **The verdict of the loop's first batch (09:08, D-292; `IMPROVEMENTS.md`): L-722 KEPT, L-725 KEPT, L-726 REVERTED, L-723 withdrawn.**
  `batch1_off` against `batch1_on_three` (the three switches together; one snapshot, 12 rows, CHECKER-B): the differences of S sum to
  +91.270 = +2.340 on the mean of the 39 rows (75.988 -> 78.328). Inside their limit, exact: public_devobordo.route 62.606 -> 65.106,
  stickhub.route 74.108 -> 74.367, stickhub.place 72.403 -> 73.028, multichannel_mixer.place 93.368 = 93.368. A board where there was none:
  royalblue54l_feather.place 70.414 (59 of 224 connections open, DRC 0). Ended by their clock: esc_rev1.route +0.041, public_rp2040_minimal.route
  +10.000, esc_rev1.place +11.111, video_4layer.place +1.015, automation.place +4.932 (with one DRC error more), foc_g431.route -6.924,
  foc_g431.place -2.703. `bench/score.py compare` on the two runs says REVERT by its letter; the three rows that were worse were run again
  side by side (D-261).
- **What the side-by-side rounds showed - and what they could not.** foc_g431.route, four sides in one second: 94 of 241 open with nothing
  on, 100 with the set, with L-726 alone and with L-722 alone; the three are ONE routing (L-726 alone is the OFF run's board to the byte, the
  set is that board plus seven spokes, DRC errors 11 -> 4), and the off side laid 14 items more in the last 1.6 seconds of its last stage.
  foc_g431.place: one board on four sides. automation.place, two sides: 51 open with nothing on, 58 with the set, one DRC error on both.
  **A row that ends by its clock has several ends on ONE state** - foc_g431.route 94 / 100 / 122 open with nothing on, foc_g431.place 80 /
  88 / 113, automation.place 49 / 51 / 94 - so 'no row worse' cannot be read on one sample of such a row, and not on one side against one
  side either. The coordinator's reading (D-288, looser than the letter, the owner's to overrule): a loss is a switch's when both sides
  that carry it are worse than both that do not. For the two-sided round the rule written beforehand said it counts: L-726 is reverted on
  it - and on its own gain, +0.023 on the mean of 39, below the 0.1 from which a gain counts. Its builder's reading afterwards (no row, not
  yet a checker's): the mask rule does not exist on automation.place at all; what the switch costs there is a read of the board at every
  rebuild of the check's index. The verdict stands; the entry says all of it.
- **What the kept two rest on:** L-722 - three accepted boards against the same boards with their spokes (+2.500, +0.041, +10.000; the
  routing under them is the OFF run's) and foc_g431.route side by side; L-725 - royalblue54l_feather.place's board. By their own rows the
  kept two stand at 78.115; the kept state as such is being run inside the second step.
- **The moves (09:27, D-293), each file hashed by its mover and by the coordinator:** the late set of the router (L-734 a spoke at the pad's
  own neck, L-733 a published checkpoint with its spokes, L-732 copper that hangs on nothing swept off; six files), the placer's set (B-508 /
  L-703 the controller's fan-out first, B-511 / L-735 a stitching via for a pad the blocks starve newly; five files), one test file (B-329).
  With every switch off the nine small route rows are what they were on eight; public_rp2040_minimal.route has its two ends on one engine
  (18 or 21 open - the router hands work out by memory address; its repair B-323 waits for the owner's word).
- **Phase 3 is verified: K-302 PASS (10:07, CHECKER-V).** ACCEPTANCE 8 'Route' is met on the state K-301 ran: the frozen script passes on
  each of the three runs, the checker's own gate passes 19 of 20 published boards (the twentieth is the board B-317 repaired), and no task
  of the phase stands changed since its verification - nine were verified again on the moved tree. B-303R (the ways-out guard, L-701) is
  stamped PASS: esc_rev1.route with it on a quiet PC 85 of 244 open against 105 without - and 160 at 97 % CPU: the row follows the load.
- **Phase 6: the plugin passed below the button** (K-601, 05:25: the plugin's launcher under KiCad 9.0.6's own Python and the command line
  give the same board for public_devobordo). The owner installed the plugin at 06:46 and allowed a worker's own KiCad window; CHECKER-V
  tries the button, its windows, 'Enable KiCad API', the push and its Undo after the second step (D-290). Until then the item is not counted.
- **Stamps of the morning by their letter:** PASS - B-509, B-511, B-329, B-303R and seven second looks on the moved tree; FAIL on one clause -
  B-508 (HR-METHOD-03: a lane kept free is not a reserved via site; repair B-508R) and B-322R (a mask drawing without a stroke that is not
  filled: KiCad takes 0.1 mm; no benchmark input has one; repair B-330).
- **The second judged step runs since 10:26** (to about 13:35): L-701 + L-732, L-734 + L-733 and L-703 + L-735 against the kept state, side
  by side, every clock row with a second sample of its off state. Its numbers follow here.

### Update of 2026-12-03 02:30 - the night of the first batch (not final: the judged pair replaces the builders' numbers)

83.5 % by the phase weights (`PROGRESS.json`). The run PAUSES at 15:00 on 2026-12-03 by the owner's order (D-271): the
loop is not closed, the holdout is not run, this report is not final. What changed since the lines of 21:30:

- **Phase 5 is at 100 % of its checklist: the block loop without the router is verified** (B-504R PASS 01:24, B-504 PASS
  02:20, both CHECKER-V, `results/verify/B-504R.md`, `results/verify/B-504.md`). On the frozen tree every place report says
  how many blocks were placed without their measure, sets or second try; video_4layer.place keeps the measure for 36 of 36
  blocks inside its limit and publishes a board (K-501: none). Said in the stamps and not hidden here: 23 of that board's
  36 blocks are still placed in a hurry and 9 of 177 parts have no place; KiCad names starved thermal reliefs on
  placed-only boards (public_rp2040_minimal 10, public_devobordo 3), which is B-506's matter and unstamped; the count of
  blocks stands in the placement section of `report.md`, not in its head table (D-270, the looser of two readings).
- **The batch, first half - the frozen tree with every switch off (`batch1_off`, ended 00:58; engine 117bca2133fa, judge
  3419885f7c60), 12 rows, 11 with a score.** Four rows inside their time limit repeat K-501 to the digit:
  public_devobordo.route 62.606, multichannel_mixer.place 93.368, stickhub.route 74.108, stickhub.place 72.403.
  royalblue54l_feather.place has no board again (exit 3). video_4layer.place has a board: 21.664. The rows that end by
  their clock moved with the load, on one state: esc_rev1.route 43.938 (105 open; K-501 32.227), foc_g431.route 45.587
  (100 open; K-501 38.663), automation.place 69.513 (94 open; K-501 71.998 with 49 open), esc_rev1.place 49.151,
  foc_g431.place 65.548, public_rp2040_minimal.route 69.184 (21 open). No keep and no revert is read from one sample of
  such a row: a loss, or a gain a keep would hang on, counts only when it shows again side by side (D-261).
- **The batch, second half - the ON run started 02:07 with THREE switches: L-722, L-725, L-726** (`batch1_on_three`).
  L-701 was taken out before the run existed (D-273): on a checker's own row under load esc_rev1.route ended with 160
  of 244 connections open - the input's count - because the first judgement refused two track ends that hang on
  nothing, no accepted board stood to fall back to, and the take-off emptied the result. The cure of that flaw (L-732)
  is built; L-701 is judged together with it in a second step.
- **What the builders' own rows of the night say about the changes that wait (BUILDER numbers, not judged):** L-734 (a
  starved pad without a current of its own gets its spoke at the neck `rules.json` gives it): foc_g431.route starved
  11 -> 0 where L-722 alone leaves 4, +12.0 points, all of it DRC. L-733 (spokes on a checkpoint that is published): a
  defect found by its builder's probe - not ready. L-703 (the controller's fan-out before its own capacitors): pins
  without a way out 13 -> 4 and 23 -> 19, 8 and 7 connections more - and public_devobordo.place falls from 72.836 to
  65.007 by two starved thermals the first block's copper closes in; it is tried only together with a cure of its own
  (B-511 / L-735: a stitching via into the island; KiCad's own fill and DRC on the board of that row: 2 -> 0, nothing
  else moves; D-274).
- **Verifications since 21:30:** PASS - B-504R, B-504, B-313 ('(a) met with the bound of D-262', the looser reading), and
  six second looks for the phase verdict of the router (B-304, B-312, B-308, B-309, B-301, B-306). FAIL on one clause -
  B-321 (the necks; its repair B-321R is done by its builder, and its checker found one more hole before the stamp: a
  reader that does not know KiCad's 'PTH pad'). The route phase's verdict (K-302): its first clause passes; the third
  waits for three second looks that follow the next move of `pcbx/route/run.py`.
- **How the night was run, where it touches a number:** the first gap between the two runs was filled to its memory
  bound; the PC ran at 97 % CPU and every clock-bound row measured in it was worth nothing (three foc runs and one esc
  row came back empty). Two short jobs (41 s and 95 s, low priority) ran into the first 85 seconds of the ON run because
  the coordinator opened it nine minutes before the minute it had announced; the run stands, the rows are named in the
  pair's table (D-276).

### Update of 2026-12-02 21:30 - the first full measurement, the phase verdict, the loop's first batch

81.0 % by the phase weights (`PROGRESS.json`). What changed since the lines of 11:50 below:

- **Phase 5: the full benchmark of `pcbx all` (K-501) ended 17:14 - total 74.491 over 39 rows** (`results/place_benchmark.md`;
  one state: engine 09a3535b1256). Route, 21 rows: mean 77.852, 8 rows complete, 1136 connections open. Place + route, 18
  rows: mean 70.570 - 5 complete (exit 0), 11 with a board and connections open (exit 1), **2 without a board** (exit 3,
  0 points: royalblue54l_feather and video_4layer). On the 37 rows with a board pcbx 78.518, the designers' own boards
  81.326. 12 of the 39 rows ran to their time limit. **The phase verdict K-502: PASS, 18:11**
  (`results/verify/phase5_verification.md`): five place rows count where three were needed - the five smallest boards.
  The repair of the block loop the owner ordered (B-504R) is in the tree since 20:31: the measure is made after EVERY
  block and kept between tries (video_4layer: 36 of 36 blocks, 3.8 s a measure instead of 20 s) and every place report
  says in one sentence how many blocks were placed without their measure, sets or second try; the 17 other rows stand
  part by part as before (1251 parts, 0 otherwise; BUILDER-C's proof, its verification is open).
- **Phase 2, the judge, moved twice more by rulings on how a result is read** - both the owner's to overrule: N-023s (a
  bar of thermal spokes between pads of a plane's own net is no piece of that plane; K-223, in the tree 20:05 - of 39 + 39
  rows ONE verdict moves: K-501's refused place board of video_4layer passes) and N-001b (a ground plane the result
  really has counts for HR-PWR-01 / HR-SI-01; K-224, built and measured in a copy - two published rows lose their
  hard-rule break, no score moves - and NOT in the tree before the loop's last judged run, D-257). After K-223 the 39
  human references were judged again: no number moved, mean 81.543; K-501 again: 74.491.
- **Phase 7: the loop is open since 18:11, and its first batch is being judged since 21:28.** The tree was frozen at 20:33
  with four changes behind switches that are off - L-722 (a manual spoke for every starved thermal on the accepted board,
  kept only if better), L-701 (the stage's copper read with the judge's own measure before the judge is asked), L-725 (a
  footprint's own pour keep-out takes no fill of a supply plane), L-726 (the router's exact check knows KiCad's solder
  mask openings). ONE run with every switch off over 12 rows, then ONE run with all four on over the same rows; rule 9
  of ACCEPTANCE.md is asked of that pair (D-253). The builders' own numbers, one run a side and NOT judged: royalblue
  from no board to 71.4; public_rp2040_minimal.route +10.0, public_devobordo.route +2.5; esc_rev1.route 144 -> 126 open,
  +4.08; stickhub +0.26 / +0.63. The judged numbers replace this paragraph.
- **Verifications since 11:50** (`results/verify/`): PASS - B-315, B-505, B-314 (with one miss by the letter written as it
  is), B-320 (which stays out of the tree: with it public_rp2040_minimal.route has 22 connections open against 18).
  FAIL on one point each - B-303 a second time (repair B-303R: built, moved 20:33, unverified), B-318 (B-318R), B-322 by
  the letter of its accept (the exact check against KiCad at a touch of an arc and below a micrometre at curves; B-322R),
  and B-321 on one clause the checker measured (four starved pads of foc_g431 could get their spoke at the neck
  `rules.json` gives them and the code asks 154.74 mm instead; B-321R - worth up to 13.75 points on that row).

The lines of 11:50:

- **Phase 0** done.
- **Phase 1** (`pcbx rules`) **verified 11:23** (K-101, `results/verify/phase1_verification.md`; CHECKER-V's own
  code on the tree as it stands, 22 boards): rule 1 - 1949 of 1949 nets of the 21 benchmark boards have one class,
  a reason and evidence; rule 2 - 530 of 530 net x layer within 0.124 % of the hand calculation (602 of 602 with
  esc_revB), 317 of 317 via counts exact; the 8 printed widths below 0.001 mm that missed the letter by the
  rounding of the print (D-183) are printed with four significant digits since B-316 and agree within 0.025 %;
  rule 3 - impedances within 0.007 %, spacings exact; rule 4 - 19 of 21 originals show the same DRC errors under
  the rules pcbx writes, esc_rev1 +2 and foc_g431 +9, each listed in the report. **What the verdict does not
  cover** (found the same morning, B-320): the rules solve a USB pair for 90 ohm also where no pad takes the
  width - 2.195 mm on a two-layer board - and 34 connections of two boards stay open for it (section 8).
- **Phase 2** (`pcbx check`, the judge) done: all checks E1 - E20, the hard-rule gate under the owner's region
  rule, the judge inputs. Its last change (K-221, in the tree 08:21, done 09:29: a manual spoke read with its
  pad, the naming of a squeezed pour, an LED pad at 0.06 A, place rows, the engine's own call with its planes)
  was followed by a new judgement of the designers' boards (K-222, 11:20): 39 rows, 21 gate verdicts and 15 other
  boards on ONE judge fingerprint; against K-220 six of 4957 items move in value (three manual spokes, three LED
  pads; one changes side), 26 in a note or a count, none unexplained; human total 81.543. No change of the judge
  is planned before the loop closes.
- **Phase 3** (`pcbx route`) at 77.7 %: verified - the own router core, rip-up and recovery (B-304), `pcbx route`
  end to end (B-305), the own router and the adoption gate under the owner's region rule (B-311, B-312), the layer
  plan with supply planes (B-309), and since 10:29 the four external backends behind the adoption gate (B-302:
  16 calls of the checker's own on two boards, every backend inside its time limit, the input untouched, a
  protected net's copper back as it was). **The critical-net engine (B-303)** failed its first verification on
  one point (02:12: track laid below the width of its current); the repair is in the tree since 09:04 and its
  second look measures that point cured - 0 of 130 track pieces below their width on the ESC's power stage (182
  of 348 before) - while 23 % of the stage's copper there is still taken off again for squeezing ground fills,
  a gap no task's accept covers (D-217); the stamp waits for the row esc_rev1.route of the full benchmark. In
  the queue: B-314, B-315, B-317. **The router benchmark (K-301) ran 01:10 - 07:38** - section 6: the own router
  75.09, the best of own and external 75.35, Freerouting 74.62, the designers 77.88; 8 / 9 / 9 rows complete
  where the designers have 17. The phase verdict K-302 is CHECKER-V's and not given yet.
- **Phase 4** (escape checker) at 100 %, **verified 07:49** (K-401, `results/verify/phase4_verification.md`): the
  owner's 61-open checkpoint is reproduced by a model of the checker's own that shares no code with the engine - 25
  of the 31 ends he names as blocked (25 asked; `pcbx.escape` reports 27, the two agree on 25). On his FINISHED
  board the check still reports 21 of 433 end pads (4.8 %) as without a way out, and he joined every one: 10 by a
  via within 1.6 mm at a place the rule areas close, 4 by a via farther than 1.6 mm, 6 by a small zone of the pad's
  own net, 1 at a free place the check did not see. So the check is a sufficient test with one false alarm in
  twenty, not a proof that a placement can be routed; in the placer every alarm keeps a block from being locked
  (idea I-19). The congestion estimate agrees with hand numbers on 19 of 19 cases (B-402).
- **Phase 5** (`pcbx place`, `pcbx all`) at 71.4 %: **the block placer with the router is verified on the six
  small place rows** (B-502, 09:32, `results/verify/B-502.md`): all six results valid, every part placed, 0 DRC
  errors, 0 hard-rule breaks; four complete with every block locked (scores 96.5 - 100.0), public_devobordo 35 of
  136 and public_rp2040_minimal 33 of 148 connections open with 2 of 5 and 2 of 4 blocks locked - handed out with
  exit code 1 and never called routable (D-204). The measured cause on those two rows: 13 of 57 and 23 of 66
  pins of the controller have no way out, hemmed in by the block's own capacitors, which the placer sets before
  the controller's fan-out (D-214; the fan-out first is prepared for the loop, B-508). **The block loop without
  the router (B-504) failed its verification on one point** (09:47): on the largest board at 1500 s 31 of 36
  blocks were placed without their measure and the report did not say so; every other point is met on all 18
  place rows (1198 of 1198 parts placed; small capacitors inside their distance 130 of 201, the designers' boards
  62). Its repair is the owner's task B-504R (10:56): the reports say how many blocks were placed without their
  measure, and the measure is made cheap enough to be kept for every block - first number: it takes 20 s a time
  on that board, 41 % of a block's seconds. **The full benchmark of `pcbx all` (K-501, 39 rows) runs since
  11:45**; the phase verdict K-502 follows it and B-504's second verification.
- **Phase 6** at 25 %: the plugin shell is verified; the plugin with the engine behind its button is built (B-601,
  08:25: a run started by the button's launcher gives the same result file as the command line) and waits for
  its verification. The button has not been pressed on a screen: the only KiCad window is the owner's.
- **Phase 7** at 25 %: the loop is set up and has not started; four changes are prepared for it in the builders'
  copies, each behind a switch (B-318 external routers held to the engine's judgement, B-319 the own router's
  ways out, B-320 the pair width, B-508 the controller's fan-out first).

The live numbers are in `PROGRESS.json`; what is RUNNING is on the first tab of the dashboard (`run_progress.bat`,
tab "Live").

## 6. Router benchmark: pcbx against the open-source routers

**The benchmark itself (K-301: full `pcbx route` runs with `--backend own`, `--backend best` and `--backend
freerouting`, 21 rows each, three rows side by side) RAN 2026-12-02 01:10 - 07:38**, from one snapshot of the engine
and on the judge of K-219 (fingerprint `c251b12a7710`). It started about four hours later than it could have:
three repairs of the judge (D-171, D-174) and one of the engine's answer to it (B-315) came first, because a
benchmark on a judge known to be wrong would have had to be run again. Its table
(`results/router_benchmark.md`) replaces the first numbers below when run 3 is through (about 06:00).

**Run 1 of 3 - the own router** (`--backend own`; ended 2026-12-02 02:51 after 101 minutes; CHECKER-B's
`results/runs/route_own/summary.json`, engine snapshot `7435df141911`; the phase verdict K-302 is CHECKER-V's and is
not given yet). Mean score over the 21 route rows **75.09**; the human layouts of the same rows **77.88**. The frozen
`bench/score.py acceptance` on that summary: **route: pass** - six rows at 100 % routed, 0 DRC errors, valid, inside
their time limit and with every item of E1 - E3 passed (complex_hierarchy, ecc83_tube_amp, synth_g4_6layer,
synth_led_2layer, synth_led_6layer, synth_unknown_parts; four are needed). pw_test1 and pw_test2 are complete too
but have no human routing to count against. No row breaks a hard rule. The peak of a row was 1.9 GB of memory.

| Row | Tier | Human score | Own: score | routed % | open | DRC | vias | Best: score | routed % | open | DRC | vias |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ecc83_tube_amp | 1 | 98.33 | 96.91 | 100.0 | 0 | 0 | 2 | 97.50 | 100.0 | 0 | 0 | 1 |
| public_devobordo | 1 | 93.01 | 62.61 | 72.8 | 37 | 2 | 59 | 61.84 | 71.3 | 39 | 1 | 57 |
| public_rp2040_minimal | 1 | 88.53 | 66.43 | 87.2 | 19 | 2 | 75 | 64.61 | 85.1 | 22 | 2 | 44 |
| pw_test1 | 1 | 21.67 | 100.00 | 100.0 | 0 | 0 | 0 | 100.00 | 100.0 | 0 | 0 | 0 |
| pw_test2 | 1 | 20.26 | 100.00 | 100.0 | 0 | 0 | 0 | 100.00 | 100.0 | 0 | 0 | 0 |
| synth_g4_6layer | 1 | 80.16 | 95.00 | 100.0 | 0 | 0 | 23 | 95.00 | 100.0 | 0 | 0 | 29 |
| synth_led_2layer | 1 | 87.14 | 98.70 | 100.0 | 0 | 0 | 4 | 98.70 | 100.0 | 0 | 0 | 4 |
| synth_led_6layer | 1 | 88.75 | 100.00 | 100.0 | 0 | 0 | 6 | 100.00 | 100.0 | 0 | 0 | 8 |
| synth_unknown_parts | 1 | 46.51 | 96.39 | 100.0 | 0 | 0 | 6 | 100.00 | 100.0 | 0 | 0 | 0 |
| complex_hierarchy | 2 | 93.12 | 89.38 | 100.0 | 0 | 0 | 58 | 90.19 | 100.0 | 0 | 0 | 17 |
| esc_rev1 | 2 | 82.37 | 35.62 | 45.9 | 132 | 73 | 6 | 28.40 | 34.4 | 160 | 73 | 0 |
| foc_g431 | 2 | 72.57 | 31.76 | 40.7 | 143 | 11 | 8 | 31.76 | 40.7 | 143 | 11 | 8 |
| multichannel_mixer | 2 | 79.10 | 81.12 | 97.0 | 6 | 0 | 82 | 91.91 | 100.0 | 0 | 0 | 44 |
| pic_programmer | 2 | 73.59 | 79.26 | 92.8 | 9 | 0 | 52 | 78.24 | 91.2 | 11 | 0 | 11 |
| public_motormonster | 2 | 80.17 | 70.18 | 79.2 | 51 | 0 | 70 | 67.76 | 75.5 | 60 | 0 | 32 |
| pw_foc_drive | 2 | 95.11 | 74.20 | 83.3 | 16 | 0 | 30 | 74.14 | 83.3 | 16 | 0 | 29 |
| royalblue54l_feather | 2 | 81.47 | 59.97 | 58.5 | 93 | 0 | 39 | 55.09 | 51.8 | 108 | 0 | 29 |
| stickhub | 2 | 83.60 | 71.94 | 80.1 | 45 | 0 | 51 | 72.46 | 81.0 | 43 | 0 | 48 |
| automation | 3 | 84.86 | 69.31 | 80.9 | 66 | 0 | 169 | 69.60 | 82.3 | 61 | 0 | 181 |
| h743_fc | 3 | 95.58 | 67.55 | 64.5 | 176 | 0 | 187 | 63.16 | 57.9 | 209 | 0 | 133 |
| video_4layer | 3 | 89.59 | 30.54 | 3.0 | 484 | 0 | 885 | 42.02 | 25.4 | 372 | 0 | 560 |
| **mean of the 21 rows** | | **77.88** | **75.09** | | | | | **75.35** | | | | |

**Run 2 of 3 - the best of the external routers** (`--backend best`: Freerouting, KiCadRoutingTools, fastroute and
Trouting in turn on the same input, each with a share of the row's time, the result with the fewest open
connections kept, then the engine's own stages; ended 04:57 after 126 minutes;
`results/runs/route_best/summary.json`). Mean score **75.35** - the same as the own router's 75.09 within what a
second run of the same rows moves. Row by row they differ: the external routers are better on 7 rows
(video_4layer 30.5 -> 42.0, multichannel_mixer 81.1 -> 91.9 and complete), the own router on 8 (h743_fc 67.6 against
63.2, esc_rev1 35.6 against 28.4, royalblue54l_feather 60.0 against 55.1, public_motormonster 70.2 against 67.8),
6 are equal. `bench/score.py acceptance`: route pass with 7 rows. **But two results of this run break a hard rule
under the benchmark's judge** although the engine's own last gate call had passed them: video_4layer (HR-SI-06, four
new tracks under crystal X3 on B.Cu) and public_rp2040_minimal (HR-SI-01, four fast nets on F.Cu over a B.Cu ground
that covers 73.2 % of the board in the result where 80 % are asked). Both rows carry copper of an external router;
the own router's run has no hard-rule break in its 21 rows. They keep the score the frozen script gives them and are
marked as refused; a backend that hands out such a board is not recommended as the default until the cause is
repaired (D-190: the engine's own gate measured a ground plane on its result that the judge's inputs do not name -
N-028 - and one more difference that is being looked for). So the own router is the recommended default today;
taking the better of the two per board is the first candidate for the improvement loop once both judges agree.

**Run 3 of 3 - Freerouting alone for the general nets** (`--backend freerouting`; ended 07:07 after 129 minutes;
`results/runs/route_freerouting/summary.json`). Mean score **74.62**; nine rows complete; one result refused by the
judge (public_rp2040_minimal, HR-SI-01: the ground of B.Cu taken by the router's copper, 109 items named). It is
alone on top on one row (foc_g431, 32.8 against 31.8), behind on h743_fc (58.8 with 233 open; the own router 67.5
with 176) and reads 0 % on video_4layer's compressed scale.

**The three runs together** (K-301 ended 2026-12-02 07:38, all from engine snapshot `7435df141911`, judge
`c251b12a7710`; 21 of 21 rows scored in each, none ended by the runner or for memory; CHECKER-B's table
`results/router_benchmark.md` has the rows, the notes and the load):

| | own | best | freerouting | the designers |
|---|---:|---:|---:|---:|
| mean score of the 21 route rows | 75.09 | 75.35 | 74.62 | 77.88 |
| rows complete (100 % routed, 0 DRC errors) | 8 | 9 | 9 | 17 |
| mean routed % | 80.3 | 80.0 | 78.7 | 87.3 |
| open connections listed, all rows | 1277 | 1244 | 1390 | |
| vias laid, all rows | 1812 | 1235 | 1534 | |
| results the judge refuses for a hard rule | 0 | 2 | 1 | |
| rows on which it is alone on top | 7 | 3 | 1 | |

Five rows are equal for all three, five more are shared by two. The three backends are within 0.7 points of each
other and all three are 2.5 to 3.3 points behind the designers' boards - on a score of which half is "routed". The
mean of the better of own and best per row is 76.43 (of all three 76.48): a chooser could gain 1.3 points, no more
(idea I-14). By D-190 the default stays `own`: it is the only backend none of whose results the judge refuses.
Run to run, three rows a second time from the same snapshot: the own router gave the same three scores to the
third decimal; `best` gave two the same and one 0.4 higher (public_rp2040_minimal 64.611 -> 65.008, 44 -> 39
vias; CHECKER-V's second process ran beside that row for five minutes). video_4layer, not scored: KiCad's own
connectivity counts 1345 connections on the unrouted input, of which the own router closes 861 (64.0 %), `best` 973
(72.3 %), Freerouting 630 (46.8 %); the frozen score sees 3.0 %, 25.4 % and 0 % (N-018).

**Where the open connections of the own router come from** (the coordinator's count of 2026-12-02 07:00 on
`results/runs/route_own/*/out/open_nets.csv`, 1277 lines - the number KiCad lists):

| Cause, as the engine logs it | Open | Mostly on |
|---|---:|---|
| no room for the track ("short of room") | 368 | video_4layer 347 |
| an end boxed in by other copper | 229 | video_4layer 92, h743_fc 31, public_motormonster 30 |
| both ends free and no path found | 106 | video_4layer 27, h743_fc 21, stickhub 20 |
| not laid because the router itself saw a cut pour, no corridor for the width or a split region | 10 | video_4layer 5 |
| **the router's own: together** | **713** | |
| laid, and taken off again because it cut a ground pour (HR-OUT-02: a net newly open) | 230 | h743_fc 73, esc_rev1 72, royalblue54l_feather 66 |
| laid, and taken off for the width its current asks (HR-PWR-01) | 182 | foc_g431 59, esc_rev1 48, h743_fc 48 |
| laid, and taken off for a new DRC error (HR-OUT-03, most often one more starved thermal relief) | 114 | foc_g431 74, automation 32 |
| laid, and taken off for HR-PWR-02 / HR-SI-02 / HR-SI-08 | 38 | esc_rev1, pw_foc_drive, video_4layer |
| **refused by the judge after it was laid: together** | **564** | |

So 44 % of what stays open was routed once and given back to a hard rule, and 56 % was never routed. The table
counts the FIRST rule a refusal names; a refusal often names several (HR-PWR-01 stands in the lines of 343 open
connections, HR-SI-02 in 122, the crosstalk rule HR-SI-03 in 90: two refusals, on esc_rev1 and foc_g431). The drift
check of 07:10 (`GOAL_CHECK.md`) rests on this table: the rulings and judge changes of the last day dealt with the
rules of the second block, and no open task works on the first.

**The 564 were lost in 35 refusals.** The engine lays a batch of copper, asks the judge, and on a refusal takes the
batch off again: the eight largest refusals cost 391 connections (foc_g431 74 for one more starved thermal relief,
two fast nets short of reference and one parallel run of 3.88 mm; h743_fc 63 for a ground pour cut in six more
places; esc_rev1 56 and royalblue54l_feather 56 for a ground pour cut in three), sixteen refusals of ten or more
cost 483. What a refusal costs is decided less by the rule than by how much copper goes with it - the first
question for the router's loop task (idea I-20). The engine takes off what the breaks name, by four ways (its
`run.json` says which): in run 1 it took 4706 tracks and vias of 289 nets off in 35 steps, and 3395 of them (172
nets) in nine steps of one kind - a cut ground pour, where until 07:43 every new item in the cut's moat went.
Since 07:43 the tree takes only the fence (B-314); no engine run has measured it yet - the next full benchmark
will.

**The same 564, put to the ONE cause of each take-off** (BUILDER-A, 2026-12-02 10:05, read from the judge's
findings and from how the copper to take off was found; `tmp/builder/note_given_back_k301.md`, a count anybody
can repeat on a run folder; BUILDER numbers, not verified by a checker). 552 connections were laid and given back -
515 after one of the 35 take-offs, 37 because foc_g431 fell back to its checkpoint at the time limit - and 12
Kelvin sense lines of esc_rev1 were never laid:

| Cause of the take-off | Take-offs | Items taken off | Connections left open |
|---|---|---|---|
| A - the critical stage's own copper below the width the judge reads (HR-PWR-01, 42 to 626 findings at the first judgement) | 7 | 2505 | 142 (foc_g431 74, automation 30, esc_rev1 16, h743_fc 10) |
| B - one net laid again and refused again for its width | 6 | 407 | 30 |
| C - a ground pour cut by other nets (21 cuts) | 6 | 1033 | 204 (royalblue54l_feather 66, h743_fc 63, esc_rev1 56) |
| D - a neck of an input pour narrower now, the copper to blame found by nearness or not at all | 7 | 255 | 95 (h743_fc 48, esc_rev1 37) |
| E - another new error of KiCad (starved thermal, solder-mask bridge) | 3 | 336 | 8 |
| F - a fast net with too little reference (HR-SI-02) | 4 | 54 | 18 |
| G - a Kelvin pair (HR-PWR-02) | 2 | 116 | 18 (and the 12 never laid) |
| H - the time limit before the board passed | - | - | 37 (foc_g431) |
| **together** | **35** | **4706** | **552** |

479 of the 552 (A to E) have their change in the tree since the benchmark - the stage that reads its copper as
the judge will (B-303, B-313), the fence instead of the moat and the pour's guard (B-314), the squeezers the
judge names (K-219, K-221), the spoke judged with its pad (N-011c) - and K-501 is the first run that measures
them. 73 (F, G, H) have nothing yet, and the refusals at the END of the general stage left 243 behind: asking
the judge inside that stage, batch by batch, is one of the candidates BUILDER-A weighs for the loop (B-319),
beside the 713 that were never routed.

What the weak rows are, as far as one run shows: video_4layer is scored on the compressed scale of N-018 (484 listed
open connections; 885 vias laid in an hour); on esc_rev1 and foc_g431 the power nets cannot be laid (N-017), and on
esc_rev1 all 674 items of the critical stage were taken off again after the judge's refusal (B-303, section 5). The
73 and 11 DRC errors left on these two are no more per type than their route inputs have - the gate refuses a board
otherwise - while the designers' finished boards have 1 and 4. h743_fc ends with 176 of 496 connections open. The
eight rows above the human score are rows whose human reference is unfinished or carries DRC errors of its own
(pw_test1 / 2 and synth_unknown_parts routed 0 / 0 / 37.5 %; the three other synth rows, multichannel_mixer and
pic_programmer with 93 / 6 / 3 / 24 / 4 DRC errors).

What existed before the benchmark, kept for the record:

- **The external routers alone** (K-300, CHECKER-B; `results/router_benchmark_external.md`): four routers - fastroute
  0.1.14, Freerouting 2.6.0, KiCadRoutingTools 0.24.2, Trouting 0.4.8 - called through the backend contract on the 21
  route inputs, 600 s a row, on a PC loaded by five other chats; no classifier, rules engine or critical-net router
  in front, and the engineering part of the score is 0 for all alike. The same routing was put through two gates:
  the first (08:30, before the owner's region rule) and the later one (22:12, B-312, the owner's rule N-023). Mean
  routed % over the 21 rows, first -> later gate: freerouting 62.0 -> 77.5, kicadroutingtools 69.5 -> 73.3,
  fastroute 58.9 -> 67.6, trouting 60.9 -> 59.9; rows routed 100 %: 6 -> 8, 5 -> 7, 3 -> 3, 4 -> 4; nets taken off
  by the gate: 563 -> 255, 123 -> 126, 573 -> 310, 219 -> 219. By the rule of K-301 (highest mean score) the first
  external backend is now freerouting; the order of `--backend best` is freerouting, kicadroutingtools, fastroute,
  trouting. Of the 73 raw boards 23 have fewer open connections under the later gate, 43 the same, 7 more.
- **The own router under the owner's region rule** (B-311, BUILDER numbers, one engine state each, PC at 73 - 84 %
  load; before = B-305): public_motormonster.route 97 -> 56 open of 245 (1225 s of 1800), h743_fc.route 298 -> 264
  of 496 (2906 s of 3600; an earlier state of the same day gave 192 - one break of the /GND pour near the end takes
  290 - 335 items off again, the subject of B-313), video_4layer.route 1345 -> 850 of 1458 (the board came back
  unchanged before). Seven of the nine tier 1 route rows complete, public_devobordo 38 of 136 open. The judge passes
  all of these results; none has a cut zone, and under the LITERAL rule only motormonster would break (13 vias).
- **Found on the way to it** (each with its case or decision): Freerouting inside the engine set its own
  `via_touching_pad` and put vias onto SMD pads (CASE-069, cured); the same raw board got two verdicts from one gate
  (CASE-066, cured); KiCad's list of unconnected items names other ends on every run (CASE-067); a short track piece
  in series was judged at the net's whole current and a squeezed pour could pass (N-011b, N-025, N-025b: K-219);
  KiCad reports a starved thermal on two results where the copper near the pad is unchanged and new copper far off
  causes it - counted as the rule is written (N-026).
- **What the adoption gate of the measured state let through** (BUILDER-B, 2026-12-02 01:55, on the 12 raw boards of
  the external routers it kept from K-300): the gate as K-301 ran it adopted boards on which the judge then found
  new copper of other nets under crystals (HR-SI-06: 95 items on 7 of the 12 boards). Since B-314 (in the tree
  08:03) the gate takes such copper off before KiCad is asked: 0 of 12 afterwards. BUILDER numbers; B-314's
  verification is open and K-501 is its first judged run.

## 7. Holdout results

The final evaluation ran ONCE, on 2026-12-06 from 19:22:25 to 20:12:55 (task K-701, CHECKER-B), on the tree that is
delivered, behind the coordinator's release `swarm/HOLDOUT_GO.txt` (19:20:14, D-445), with the memory gate on and no
other job beside it. Between the two rules below stands CHECKER-B's record of it, printed unchanged - its words and
numbers; only its headings are set two levels lower to stand in this section. The file is
`results/holdout/final_evaluation.md` (sha256 76415c351544...). Below the second rule: the coordinator's ruling on
the row without a score.

---

### The final evaluation on the two holdout boards (K-701) - CHECKER-B's record, written to be printed unchanged

Written 20:16 on 2026-12-06 from the runner's own files. Every number below is copied from them; the three sums of my own
are marked as mine.

#### When, how, on what

- Started 2026-12-06 19:22:25 on the coordinator's release (`swarm/HOLDOUT_GO.txt` 21306ed8645b, written 19:20:14; D-445),
  by `python bench/run_benchmark.py --final-holdout --go "HOLDOUT GO by the coordinator 2026-12-06 19:20 D-445 - the loop is closed, the tree is final, all 85 test modules are green on it, K-701 runs once and is reported as it is" --jobs 2`
  (the command file `tmp/checker-b/k701_run.cmd` 516e87400907; job k701 of the job tool). Ended 20:12:55, exit 0, 3030 s.
- IT RAN ONCE. The marker `bench/results/holdout_final.json` a01003bb086e was written in the run's first second and refuses a
  second start. Nothing was run again and no file of the engine changed behind it (D-446).
- THE STATE: the runner's own snapshot of the tree at its start - engine 15f5f5afd9d6, judge 7e9967c114b1, knowledge
  bae8f5f5a30f, judge inputs b4ef4beadcd0; on every row the kept list L-722 L-725 L-734 L-742 L-726 L-736 L-751 L-702,
  nothing tried.
- THE BOARDS WERE NEVER OPENED BEFORE: the runner built their stage inputs itself in its first minute
  (`tools/make_benchmark.py --holdout`), made the judge inputs of each board from its human original (both made, no
  findings, 93.2 s), judged the four human originals, then ran the four rows, two side by side.
- NOTHING RAN BESIDE IT: no job of any chat stood in the swarm's list at 19:21 (before the start) nor at 20:13 (behind the
  end); the swarm tool's start gate was ON by the run's label from 19:22:11 to 20:13:25. RAM free at the start: 5.3 GB.

#### The boards as the runner read them (its first lines)

```
holdout_sensor_board.route         tier 2 connections  149 filled-open  101 inherent {}  5s
holdout_sensor_board.place         tier 2 connections  149 filled-open  133 inherent {} movable 43 6s
holdout_tinytapeout_rp2040.route   tier 3 connections  499 filled-open  352 inherent {'courtyards_overlap': 8, 'copper_edge_clearance': 40}  22s
holdout_tinytapeout_rp2040.place   tier 3 connections  499 filled-open  442 inherent {'courtyards_overlap': 7, 'copper_edge_clearance': 21} movable 273 22s
```

The limits: 1800 s (route) and 3600 s (place + route) for the tier-2 board, 3600 s and 7200 s for the tier-3 board. No row
was ended at its limit.

#### The four human originals, judged by the same judge (the runner's lines)

```
  holdout_sensor_board.route         scored with check.json   score 93.856  routed 100.0 %  unconnected 0  DRC 0  vias 104  eng 69.28
  holdout_sensor_board.place         scored with check.json   score 93.856  routed 100.0 %  unconnected 0  DRC 0  vias 104  eng 69.28
  holdout_tinytapeout_rp2040.route   scored with check.json   score 80.618  routed 99.8 %  unconnected 1  DRC 75  vias 405  eng 81.89
  holdout_tinytapeout_rp2040.place   scored with check.json   score 80.577  routed 99.8 %  unconnected 1  DRC 95  vias 405  eng 81.89
```

#### The four rows, as the runner prints them, in the order they ended

```
  holdout_sensor_board.place         score  90.487  routed 97.32 %  DRC 0  vias 161  626.0 s
  holdout_sensor_board.route         score  91.154  routed 100.0 %  DRC 0  vias 204  1001.2 s
  holdout_tinytapeout_rp2040.place   NO SCORE (exit 5)
  holdout_tinytapeout_rp2040.route   score  81.145  routed 85.57 %  DRC 0  vias 302  2051.2 s
total 65.697 over 4 rows (3 scored); stages {'route': 86.149, 'place': 45.243}; human 89.443
```

HOW THE RUNNER COUNTS THE ROW WITHOUT A SCORE: as 0.0 in the total and in its stage. Its total 65.697 is
(90.487 + 91.154 + 81.145 + 0) / 4; its `route` 86.149 is (91.154 + 81.145) / 2; its `place` 45.243 is (90.487 + 0) / 2.
Its `human 89.443` is the mean of the human originals of the THREE SCORED rows only. MY OWN SUMS, from the same numbers:
the three scored rows have a mean of 87.595 against 89.443 for their human originals; the four human
originals together have 87.227.

#### The rows one by one (the marker's fields)

- **holdout_sensor_board.route** - score 91.154; routed 100.0 %; placed 100.0 %; unconnected 0; DRC errors 0; vias 204; engineering 67.73; critical 9/9; 1001.2 s of 1800. The human original:
  score 93.856; routed 100.0 %; DRC errors 0; vias 104; engineering 69.28. On this row the second router (L-702, kept) acted: `best` ran on the same
  input for 835 s of its 1537 s; its board - kicadroutingtools' - has 0 open and 204 vias where the own router's board has 2
  and 285, and the run's own judge accepted it (run.json `second_router`).
- **holdout_sensor_board.place** (place + route) - score 90.487; routed 97.32 %; placed 100.0 %; unconnected 4; DRC errors 0; vias 161; engineering 68.17; critical 9/9; 626.0 s of 3600. The human original:
  score 93.856; routed 100.0 %; DRC errors 0; vias 104; engineering 69.28.
- **holdout_tinytapeout_rp2040.route** - score 81.145; routed 85.57 %; placed 100.0 %; unconnected 72; DRC errors 0; vias 302; engineering 66.59; critical 34/59; 2051.2 s of 3600. The human original:
  score 80.618; routed 99.8 %; DRC errors 75; vias 405; engineering 81.89.
- **holdout_tinytapeout_rp2040.place** (place + route) - NO RESULT. The marker's row: score 0.0, invalid ['no result'],
  missing true, every other field empty. `pcbx all` ended after 3.3 s with exit code 5 (row.json: exit_code 5, 7.5 s of
  7200, scored false, no board). The engine's own lines:

  ```
  draw a closed board outline on Edge.Cuts first
  Edge.Cuts: the outline on Edge.Cuts does not close: it is open between (80.1300, 53.9000) and (89.3700, 53.9000) mm, a gap of 9.2400 mm; 9 drawings of footprints on Edge.Cuts move with their parts and are not asked. Nothing was placed, no result board is written
  exit code 5: no closed board outline on Edge.Cuts: nothing was placed, no result board (see `no_outline` in run.json)
  ```

  run.json `no_outline`: found 'not_closed', items 11, loops 0, gap 9.24 mm. It is the stop the owner ordered on 2026-12-06
  11:16 (B-372, in the tree since 14:41 of that day), acting on a holdout board. The row stays as it came out (D-446). Its
  human original: score 80.577; routed 99.8 %; DRC errors 95; vias 405.

#### What these numbers do not say

1. The row without a score is a board the engine refused to place, not a board it placed badly: the runner's total of 65.697
   holds a zero for it.
2. Nobody opened that board to see whether the nine footprint drawings close its outline as KiCad reads it. The engine's
   line is all that is known of it.
3. Each row ran once. No row was repeated: nothing says how far a row moves between two runs on these boards.
4. The rows ran two side by side on a PC that ran nothing else of the swarm; the benchmark's own 39 rows were last measured
   as a whole three side by side (K-504).
5. On holdout_tinytapeout_rp2040.route the engine's board scores above the human original (81.145 against 80.618) with
   85.57 % of the connections routed and 72 open: the human original has 75 DRC errors by this judge, the engine's board none.

#### The files (sha256, first twelve)

- `bench/results/holdout_final.json` a01003bb086e - the marker: started, the release's words, the four rows.
- `results/holdout/runs/final/summary.json` 01d8ff34431c; `results/holdout/runs/final/run.json` acd7aea28d79.
- per row, `results/holdout/runs/final/<row>/`: holdout_sensor_board.route - row.json 0f19d4daccee; score.json b39317e4a667; out/run.json ded327cff973; out/check.json 71558f9018d9;
  holdout_sensor_board.place - row.json 12ed14ab4b22; score.json 9988525b9047; out/run.json 5b8961a60015; out/check.json 8ad9f205edd0;
  holdout_tinytapeout_rp2040.route - row.json 68babd4b77b2; score.json ab8337d90e81; out/run.json d5c716a4a3c2; out/check.json 98ce0bd1805c;
  holdout_tinytapeout_rp2040.place - row.json 11eff84cd3cc; score.json - (not written); out/run.json a80002a0e181; out/check.json - (not written).
- the human originals' scores: `results/holdout/baseline/<row>/score.json`.
- the runner's own lines: `tmp/checker-b/k701_run.log` 23c3b999dd8f.

#### Three sentences for README's section 'How good it is'

The holdout - two boards that no part of pcbx was ever tuned on, run once at the end (K-701, 2026-12-06): three of its four
rows have a score - holdout_sensor_board 91.2 (route) and 90.5 (place + route) against 93.9 for the human layout, and
holdout_tinytapeout_rp2040 81.1 (route, 85.6 % of the connections routed, no DRC error) against 80.6 for the human layout
(which has 75 DRC errors by the same judge). The fourth row, place + route of holdout_tinytapeout_rp2040, has NO RESULT:
`pcbx all` stopped after three seconds with "draw a closed board outline on Edge.Cuts first" - the board's own drawings on
Edge.Cuts leave a gap of 9.24 mm and drawings that belong to footprints are not counted. The runner's total over the four
rows is therefore 65.7, with a zero for that row; the three scored rows have 87.6 against 89.4 for their human layouts.

---

**Behind the record.** CHECKER-B's record was written at 20:16, before the owner ordered the two boards' pictures into
this report (20:36): its sentences "nobody opened that board" and "the engine's line is all that is known of it" hold
for the evaluation. The pictures of the four rows' inputs and of the three boards pcbx published are section 9.1;
Figure 11 is the input of the row without a result.

**The coordinator's ruling on the row without a score (D-446, D-447, D-450; `DECISIONS.md`).** The row is reported as it
came out: no board, no score, the engine's own words. Nothing was run again - the final evaluation runs once, and a
second run behind a change would be tuning on a holdout board. No byte of the engine was changed behind the
evaluation: the tree that is delivered is the tree these four rows measured and the tests ran on. What the row showed
of the stop for a missing outline - a limit that its builder and its checker had named when it was built on the same
day and that the coordinator had not acted on - stands first in section 8, with what was measured of it on a toy board
behind the evaluation (the user's way out, which works) and with its mend, written and unit-tested in a copy and not
in the tree. Beside the runner's total of 65.697, which holds a zero for that row, the three rows that have a board
stand one by one above: 91.154, 90.487 and 81.145, each without a DRC error, against 93.856, 93.856 and 80.618 for
the designers' layouts.

## 8. What still fails, and why

This section has two parts. First the list the owner's order of 2026-12-06 11:47 asks for: everything that was
built, read or planned and is left for a later round. Then the findings on what still fails, as they were written
while the work ran: each keeps the date and the words of its day, also where it says 'not final' or names a task
that was closed since; where a later change mended one, the update of that day in section 5 says so. They were
not measured again at the end.

### Left for a later round (the list the owner's order of 2026-12-06 11:47 asks for)

Everything below was built, read or planned and is NOT part of what the final evaluation measured as "kept". Each of
the six chats wrote its own list in full, with paths and hashes: `docs/later/later_BUILDER-A.md`, `later_BUILDER-B.md`,
`later_BUILDER-C.md`, `later_CHECKER-V.md`, `later_CHECKER-V2.md`, `later_CHECKER-B.md`. This is their sum.

**First, what the final evaluation showed (K-701; D-446, D-447): the stop for a missing outline is stricter than the
outline the placer reads - a limit that was named when the stop was built and not acted on.** The place row of the
second holdout board ended 3.3 s into `pcbx all` (the row took 7.5 s) with exit code 5: "the outline on Edge.Cuts does not close: it is
open between (80.1300, 53.9000) and (89.3700, 53.9000) mm, a gap of 9.2400 mm; 9 drawings of footprints on Edge.Cuts
move with their parts and are not asked. Nothing was placed, no result board is written." `Board.outline_found`
(B-372, the owner's addition of 2026-12-06) asks the board's own drawings alone wherever the board draws on
Edge.Cuts; `Board.outline`, which the placer works on, chains ALL Edge.Cuts lines, those of footprints included. A
board whose outline closes only together with a footprint's edge lines - an edge connector that brings its own cut,
for example - is therefore stopped as "does not close". Whether that is the case on this board is NOT MEASURED: the
run's own words carry a gap of 9.24 mm in the board's own drawings and nine footprint drawings that are not asked, no
more; nobody opened the board for the evaluation, and the row is reported as it came out and is not run again. The
picture of the row's input, laid behind the evaluation on the owner's order (section 9, Figure 11), shows by
CHECKER-B's look a notch at the top edge at a connector where the gap is named - a look at a picture, not a
reading of the board: it does not say whether the nine footprint drawings close the outline as KiCad reads it.
THE LIMIT WAS NAMED BEFORE THE HOLDOUT, three times: by its builder at `done` ("an outline that only closes together
with a footprint's line is `not_closed` for the stop ..., while `Board.outline` would close it",
`tmp/builder/report_B-372.md`), by its checker's report under "told, not judged" with a case of its own
(`results/verify/B-372.md`, `side_of_a_part`) and in the checker's later-file. The accept did not ask it, no test
builds such a board, no input of the benchmark has an Edge.Cuts drawing in a footprint - and the coordinator read
"edges", asked no ruling and gave no task. The final evaluation did not find the limit; it showed a real board on which it may decide.
WHAT IS MEASURED OF SUCH A BOARD - one toy, by CHECKER-V2: three sides drawn by the board, the fourth by a line of a
resistor's footprint. (i) On the engine as it was BEFORE the stop, the resistor not locked and lying off the board
with the unplaced parts: the placer moved it, the judge refused the placed board at every judgement
(invalid_outline 0 -> 2 to 4) and the run published the input as it came - exit code 1, 9 of 9 connections open,
40 s, the reason in its report and its log. There the stop takes no placed board away: it adds the place of the gap
in mm and what to do, in 3 s. (ii) On the tree as it ships (job_way_out_20261206-201457, behind the evaluation): a
part that already STANDS ON THE BOARD is not moved by the placer, locked or not. So the case in which the stop
refuses a board the engine could have placed is a part that stands on the board; the engine of before the stop was
not run on that case.
THE USER'S WAY OUT TODAY IS MEASURED on that toy in four forms: draw the missing piece on Edge.Cuts and run again -
`pcbx place` in all four forms and `pcbx all` in three end with exit code 0, every part that lay off the board
placed, 0 of 9 connections open, the judge's gate ok: with the part that carries the edge line standing on the board
free, standing on it locked, with the footprint's own line taken off Edge.Cuts, and - `pcbx place` alone - with the
part lying off the board (it is then placed with its line). As long as the footprint's
line stays on Edge.Cuts under the drawn piece, KiCad's DRC reports `invalid_outline` (1) on that board - on the
input and on the result alike, which is why the judge does not refuse it; taking the footprint's line off
Edge.Cuts gives a board without it. Not measured: a turned part, a cut of more than one line, any board but this toy.
THE MEND, in its builder's words (BUILDER-A names it a miss of B-372, not an intention: the rule "the board's own
drawings first" was made for a part's closed cut-out that lies beside the board with its unplaced part), three
places: (a) `outline_found()` - the board's own drawings first, as today; where they close NO loop, ask ALL
Edge.Cuts lines together, the very lines `Board.outline` chains: if they close, the answer is 'one' and names the
footprints whose drawings the outline needs; if they close nothing either, the stop as today; (b) the run says one
line in `log.txt` and `report.md` - the outline closes only together with the drawings of these parts; (c) a part
whose drawing closes the outline must not move, or the board that is published has no outline: the placer counts
"draws a piece of the outline" as one more reason for a fixed part (`PlacementModel._classify`). By the toy above
(a) alone would place nothing where the part lies off the board - there it needs (c). WHERE THE MEND STANDS: (a) and (b) are WRITTEN AND UNIT-TESTED IN A COPY - not stamped, not in the tree (BUILDER-A; its
new forms of the package's geom.py eef6d6063906, board.py 7d78dc98e708, run.py 71fed2789601 and of the test module
test_no_outline.py 85eff2acbe78 lie flat in `tmp/builder/d446_files/` and at their places in the copy
`tmp/builder/engine_1206_d446`, which differs from the tree in these four files). In it the stop STAYS where a part that carries a piece of the outline is not locked - with the part
named and "lock it in KiCad and run the command again" (written before the way out above was measured: drawing the
piece is the other way) - and there is NO stop where every such part is locked. Its one job behind the evaluation
(job_d446_job_20261206-201523): the module's 40 tests green, the 28 of before among them; two real `pcbx place` on a
made-up board whose outline is closed by a capacitor's drawing - the part free: exit code 5 in 0.5 s, the part named;
the part locked: the run goes on, the judge says ok three times, the published board reads one closed outline - on
a board where no part had to be placed, so it shows the stage going on, not a placement around the held part.
(c) is WRITTEN AND UNIT-TESTED IN A CLONE of that copy (BUILDER-C; its new forms of the placer's model.py 81072fd38129 and
run.py 8bbc361fccd0 (there as place_run.py) and the new test module test_place_outline_parts.py 64f206ff82d7 lie flat in
`tmp/builder-c/d446/next/` and at their places in the clone `tmp/builder-c/engine_d446_c` -
seven tests, one of them a whole `pcbx place` on a made-up board whose notch is drawn by a capacitor that lies off
the board): five of the seven fail without (c), all are green with it, and every other place module is green in
the clone - four whole (test_place_mounting_holes, test_place_mounting_holes_whole_run, test_place_prejudge,
test_place_promise), seven in their quick form (test_place_model, test_place_loop, test_placer,
test_place_candidates, test_place_measure, test_place_planes, test_place_thermal). WHAT THE MEND STILL NEEDS before it can go into a
tree, none of it done: the stop's text is to name both ways out; with (c) laid in, two tests of (a) and (b) are
turned by design (three failures in `test_no_outline`); no checker has stamped any of its seven files. That
board is no holdout for the mend any more - and since the owner's order of 2026-12-06 20:36 put the pictures of both
set-aside boards into this report (section 9), neither is a board that nobody has seen: a later round needs new
set-aside boards.

**1. In the tree behind a switch, OFF, never judged** (each stamped by a checker: with the switch off every run publishes
the same board - measured on rows' bytes for some, read in the code and held by the suites for L-759 and the clause
of L-747; run.json names a switch that was asked, on or off; `PCBX_TRY=<id>` turns one on for a single run):

| Switch | What it does | What is known of it | What a judgement needs |
|---|---|---|---|
| L-761 (B-365, third form) | the flow for a board with two signal layers beside planes: an external router lays the general nets first | builders' rows on video_4layer.route: 48.55 (night, quiet PC - with `--backend fastroute` NAMED on the command line, not the flow's own choice), 43.584 and 44.236 (in forms changed on those rows) against K-504's 23.510. NO ROW RAN ON THE THIRD FORM's BYTES. Its builder's number for the route row: 48.5 (low 44, high 52); no place row ran in any form. It acts only with L-724 AND L-762 tried beside it: `PCBX_TRY=L-761,L-724,L-762` - alone it changes nothing and says so in the log | the row as a pair with two OFF sides (about an hour a side; 1.8 GB at its height, 3.0 GB committed), then video_4layer.place |
| L-759 (B-362) with the clause of L-747 (B-348, B-371) | the pads the input brings starved get their spokes before the checkpoint is judged; a pad the run's own copper starves gets its track ended nearer | ONE clock sample of its builder with both on: foc_g431.route 64.542 / 78 of 241 open / no DRC error, against the kept state's own 50.936 / 127 open / no DRC error with neither (the sixth step's OFF sides; K-504: 37.186 / 127 / 11 errors); an earlier sample with L-759 alone read 47.151 / 113 open / 1 error, ended at its checkpoint under another row's load | foc_g431.route and foc_g431.place as pairs (61 and 92 minutes a side); L-747 itself ended the loop as WITHDRAWN = not judged |
| L-763 (B-367) | the retry list asks every net a backend left open once, plainly, before any rip-up | its builder's one row with the flow: 55.323 / 263 open against 44.236 / 354; two things that row showed against it (fast nets asked plainly lose their reference; the nets the list had worked on end 13 connections worse) are to be mended first | the mend, then video_4layer.route with L-761 |
| L-724 (B-350) | the look: an accepted look at the board is the checkpoint a refused run falls back to | 30.180 on its builder's row (video_4layer.route) | its row as a pair |
| L-755 (B-357) | a run that placed tells the last stage so, and the ground planes promised to the judge are measured on the placed board as well | video_4layer.place 29.378 with L-751, L-724 and L-755 tried against K-504's 25.926 (a builder's row) | video_4layer.place as a pair |
| L-762 (B-366) | the exact check measures copper at the board's edge against the Edge.Cuts lines as the file has them | asked on ten rows of the 39 (its builder's scan). Two pairs ran: ecc83_tube_amp.route and complex_hierarchy.route, both sides K-504's bytes - 0.000. On K-504's boards the two measures decide differently about no track or via; what it can move are the two video rows, where a router presses copper to the edge | the two video rows, with L-761 |
| L-756 (B-358) | the designer's zones whose fill hangs on nothing are tied to their net by vias (esc_rev1's isolated copper), with the owner's word `via_in_pad: tabs` | JUDGED on 2026-12-06 and NOT kept: esc_rev1.route +1.153 (isolated_copper 40 -> 12; the input's eleven starved thermal reliefs stay where the run without it had the time for ten manual spokes - with that time its builder's morning row read 49.825), esc_rev1.place -13.941 (routed 59 % -> 33 %: the tied ground zones are read by the judge and 241 items go at the checkpoint), automation.route -0.048, six rows 0.000; h743_fc.route not run; asked and not judged: h743_fc.place, video_4layer.place (automation.place not known) | its mend (point 5), then pairs on esc_rev1.place and esc_rev1.route |

What no pass of the tests covers: the suites WITH ONE OF THESE SWITCHES TRIED on the bytes of the two last moves of
2026-12-06 - each was green with its switch on in its builder's and its checker's copies before those moves, and the
full pass of the tests runs the tree as it ships, with every one of them off (the own modules of L-763 and L-755,
`pcbx/tests/test_route_ask_first.py` and `test_place_promise.py`, turn their switch on themselves and are in the
pass; `test_backend_adopt` and `test_route_run` were never run with L-763 tried). Nor did anybody run the eight test
files turned on the last day (B-377, B-378) with their id TRIED - named in `PCBX_TRY` on an improvements file that
does not keep it: they were run with L-702 kept and with it not kept.

**Also in the tree behind a switch, off:** the four candidates the loop judged and took back on 2026-12-03 whose code
was not taken out - L-703 (the controller's fan-out before its own capacitors), L-732 (the sweep of copper that
hangs on nothing; its repair is B-324R, point 2), L-733 (a checkpoint published with its spokes), L-735 (a stitching
via for a pad the blocks' own copper starves) - each with its entry in `IMPROVEMENTS.md`; and L-738 (B-506R: the
placement model counts two spokes that a neighbour's copper joins as ONE piece, as KiCad's fill does), stamped and
never a candidate - with it the place rows do not stand part by part (D-342; one sample: public_devobordo.place
62.8 with it against 72.8 without on a state with nothing kept, the same score on the kept state).

**2. Built or stamped, NOT in the tree:** B-332 / L-741 (a place is legal for a pad's thermal relief on the placement
alone - stamped, never moved); B-343 / L-744 and B-345 (built and tested, their rows not run); B-326 / L-749 (the key
`via.single` of rules.json - built and tested, its pair not judged); B-324R (the repair of L-732's sweep); B-328 / L-737 and
B-354 / L-752 (built and unit-tested on the route stage's file of 2026-12-03 and of 2026-12-05, their rows never run;
to be laid on today's file again); B-347 / L-746 (a module and 13 tests written, in no copy, never run); B-355 / L-753 (no code: a measuring script
whose job never ran); B-369 / L-765 (written, no job run; its number +0.13); K-519 (the judge's side of the escape of a fast net's own SMD pad, D-422 /
N-030: fifteen tests and the drafts of the gate's two functions are written, no job ran, nothing is laid in).

**3. Refuted by its own row and closed:** B-356 / L-754 (the via that stands on the lattice, second form: built as
its accept asks, video_4layer.route 31.055 against 30.180 where +14 was said, and the other nets with fewer
connections laid - FAILED by CHECKER-V2, `results/verify/B-356.md`; not in the tree, D-417). B-351 / L-750 (HR-SI-05
in the router's fields: h743_fc.place 61.5 against 66.7, D-426). Its reading is worth more than the candidate (B-375's table,
`tmp/builder-c/b375/TABLE.md`): 339 of K-504's 2,284 open connections end on a take-off's sentence ("taken off
again: the judge refused the board with this copper"; 22 of the 39 rows hold a take-off), 180 of them at a run's
end, in take-offs nothing follows; a take-off of EVERYTHING the run laid stands in one row of the 39,
h743_fc.place. The tasks that would work on it (B-354 / L-752, B-328 / L-737; point 2) are not in the tree and were
never judged. Two more
places that L-750's row showed are held by no task (`tmp/builder-c/report_B-351.txt`, section 5 c): the settle's
last round falls back BELOW the board that was accepted with the placed board (on that row the 550 accepted items
of the blocks went with the rest, and the checkpoint was accepted with 0 items); and a net refused twice for the
same finding is laid the same way a third time (/UART3_TX three times into the same neck, about 100 s each).

**4. A reading and a number, no code:** B-363 / L-760 (the last stage leaves a third to a half of a row's time
unused: +0.12 said), B-370 / L-764 (the escape of a fast net's own SMD pad, D-422 / N-030 - the engine's side, not started), B-359 / L-731
(a plane of the plan that carries no ground on the input is no width plane), B-361 / L-758 (a block is not placed and
routed twice for connections no place can change), B-511R (behind L-735).

**5. Mends that are named and not built:**
- L-702 (kept): on public_devobordo.route the "second router's board" was the child run's OWN router on a shorter
  clock, and the row lost 1.593. The mend is one condition in `pcbx/route/backends/_second.py` (`_opinion`: the second
  board is taken only where the child's record names an external router) and a look at `room` (the time kept back).
  The rule "fewer open, then fewer vias" does not see what the judge counts as engineering.
- L-702 (kept), a second mend, in two places of two files: a run that stopped laying copper because its memory limit
  was reached (D-148: "a result, not a PC without memory") still starts the child run - `lay` hands nothing of the
  memory on in what it tells `_opinion` (`pcbx/route/run.py`), and `_opinion` asks the layers, the switch, open
  connections or vias and the time, not the memory stop. No row of the judged twelve showed it; found by
  CHECKER-V's reading on 2026-12-06 and MEASURED by BUILDER-A the same evening in a test (pw_test2 with a memory
  limit of 1 MB, L-702 kept: the child run was started behind the memory stop, ran 11 s and brought 8 open and no
  via; the own board stayed). Not changed: the tree was frozen for L-756's judgement and final behind it.
- L-702 (kept), what it costs the tests: every `pcbx route` with the own router on a two-layer board that ends with an
  open connection or a via and has room starts a child run; a test that plants a fault in the own router and reads
  what its settling does now asks for the own router alone (B-377 turned seven tests of `pcbx/tests/test_route_look.py` and `pcbx/tests/test_route_run.py` that way: they run the own router alone, and no test asserts what the kept engine does behind their faults).
- L-756 (not kept), by its builder's reading of the judged sides: (a) the tie BEHIND the checkpoint, as a step of its own with a
  judgement of its own, and only where that judgement fits beside what the clock holds back - the critical nets are accepted
  then and a refusal costs the tie's vias alone; (b) before a via is laid between two pieces of a net's copper, the zone it
  would make live is read as the judge will read it (the necks of its fill under the net's current), and a zone whose necks
  would be refused is left as it came; (c) on esc_rev1.route the twelve pieces of /current sensing/U stay untied - the tie's
  own reading of the judge asks no count for the one via in the tab, the run's reading on KiCad's real fill asks 18 and takes
  the via off again; the cause is not known; (d) the row's end needs the time for the spokes of the input - the
  judged side was accepted with 132 s left where they take about 257 s. Not measured: a row through an external
  router; which other tests see another engine where L-756 is kept (measured on four of 46 modules).
- L-763: the two things of point 1.
- The flow's first-pass hold and its wider guard were taken out on its own rows (D-424, D-428); each could come back
  as a candidate of its own.

**6. Not run:** the fifth step of the loop as it was planned (CHECKER-B's forms are kept); L-747's rounds;
video_4layer.place in any step; h743_fc.route for L-756; and ONE FULL RUN OF THE 39 ROWS WITH EVERYTHING KEPT TOGETHER -
every gain of the loop is a sum of pairs on single rows, the mean of the 39 with all kept candidates in one run was
never measured (K-504, the last full run, is of 2026-12-04; a full run costs six to eight hours on this PC today).

**7. The owner's three additions of 2026-12-06 - what is not in them:** what B-373 added to the plugin - the line
'Draw the outline from a size ...' in the report window, its box and the second run window - was never seen in a
real KiCad window by an agent: the owner allowed a real window for K-601 alone (2026-12-05, real clicks in KiCad
9.0.6, `results/verify/phase6_verification.md`), and the box was built after it; its handlers are tested with the
window built in KiCad's own Python and never shown. What K-601 itself did not see in a real window stands in that
file (among it: `place` and `all` through the button, the two 'Open ...' buttons, a screen scaled above 100 %). A
template instead of a size, rounded corners and drawing into the open board through KiCad's API are not built. The
box's least size is a necessary bound only (the parts' area and the two sides of the largest part): a board at it
cannot be routed, and no bound says how much room the tracks need; `all` through the box was never run, the run
behind the box was tried on one small fixture, and KiCad's own check of the drawn rectangle was not asked. Mounting holes: a hole whose corner is taken
stands along the edge and is still named for the corner; a locked hole is not moved; a hole without a symbol is not
placed first - the loop places it like any other part (CHECKER-V2's case: four board-only holes laid off the board
end in a row near the upper edge); a hole of the schematic that already stands on the board, unlocked, was not
measured (every such part of the 18 place inputs is locked). ONE whole run of `pcbx place` on a real board was made by its builder (BUILDER-C, 17:42 - 17:48;
`tmp/builder-c/b374/REAL_RUN.md`): public_rp2040_minimal's place input with its four mounting holes unlocked and laid
off the board - the four stand before the first block, one in each corner region, each 9.25 mm and 3.0 mm from the
sides with its whole courtyard on the board (the corners themselves are taken by locked pin headers; the designer has
them 12.0 mm and 4.0 / 3.8 mm in); the run ends with exit code 1, 39 of 148 connections open - 34 of them on the nets
between the blocks, which `pcbx place` leaves to `pcbx route`, 5 inside blocks this run did not close. It is one run on one board beside six other jobs - no pair, no row, no score; `pcbx all` on such an input and
a board whose holes come from a schematic alone were not measured. The stop for
a missing outline: the edges CHECKER-V2 names in `results/verify/B-372.md`, and its builder's own - a board whose
only closed loop on Edge.Cuts is drawn in a footprint takes that loop for its outline, and `pcbx route` on a board
without an outline routes on the board's bounds as before (`docs/later/later_BUILDER-A.md`).

**8. Rulings that are the owner's to overrule** (each made so that work could go on, each written down where it was
made): D-413 / `ACCEPTANCE_NOTES.md` N-029 (`via_in_pad: tabs` - a via of the pad's own net may stand in a FET's tab
on its own pour, on the ground of his own report of that board); D-422 / N-030 (the escape from a fast net's own
pad); D-430 (what "judged without a long new run" means); D-436 / D-443 (what "only the holdout keeps the gate"
means, and the one condition that stayed: the old gate's floor of free commit); and the older ones of this section.

**9. Tools and tests:**
- Two runs of one test module in one tree share its scratch folder and can take each other's files away (found
  during the full pass of 2026-12-06: `pcbx/_runs/...` carries no process id). Copies are the swarm's answer; a
  folder name with the process id would end it.
- A test that means "this switch is off" must say so through `PCBX_IMPROVEMENTS_FILE`, because `PCBX_TRY` cannot
  turn a kept id off (nine tests of B-378 and three of B-377 were turned that way on 2026-12-06, with four more of B-377 that were green only by a tie or by the child run's luck; the look's test that counts the judge's askings was turned the other way - it takes L-702 as the engine has it and reads from run.json which board it was. Two more classes say 'off' by the plain environment and are green only because their ids are not kept - `pcbx/tests/test_placer.py` for L-703 and `pcbx/tests/test_place_prejudge.py` for L-735, read by BUILDER-C and not run). CASE-157 names ten red tests, as were known when it was written -
  thirteen were measured.
- A move of a shared package is to be followed by `tests/test_shared_modules.py`: its test of
  `pcbx.route.backends.best` was red for eighteen hours behind B-318R's keyword `judge` and was found by the full
  pass alone. Every stamp of those hours ran the modules its change touched; "run everything" is another
  instrument and had never been run to its end.
- The runner `run_tests.py`, by CHECKER-V2's reading (`results/verify/C-710.md`): an unexpected success is counted
  under 'failed' and not named; `--results` beside `--resume` is not read; an `--only` that matches nothing ends
  with exit code 1 and 'TOTAL 0 modules'; a module's own children print into its output file; a module whose every
  class is skipped before a test starts counts as not green (`pcbx/tests/test_route_identities.py` would, on a PC
  where KiCad is not found); the task's title and accept still say 65 / 62 modules where the list has 85.
- `knowledge/improvements.yaml` does NOT name L-756 under `reverted`, and its last comment still says that L-756
  'is judged'. The verdict stands in `swarm/TASKS.json` and `IMPROVEMENTS.md`; the list is read only by the form
  check 'both kept and reverted' (`pcbx/improve.py`) and changes no run. It was found between the tests' stamp and
  the holdout's release and left as it was, so that the tests and the holdout measured the bytes that are
  delivered; the id is to be added with the next change of that file.
- The memory gate as it is left (CHECKER-V2, `results/verify/K-521.md`): with the three switches as they stand at
  the run's end (gate rule `k701`, cap rule `soft`, low-RAM self-end `off`) no job is held at its start for RAM and
  none is ended for short RAM outside a run whose label names K-701 - a job ends for its memory only above its
  ceiling (twice its `--max-mb`, at most 3 GB); that run is known by its LABEL alone, which the tool does
  not check; `start_gate`'s doc string still describes the gate of before. `python tools/swarm.py gate-rule on`
  brings the gate back for every job.
- A coordinator's task has no checker in the swarm tool: `verify-claim` takes BUILDER tasks only. For C-710 the
  claim was written by the coordinator's hand under the checker's name; the stamp is the checker's own call.
- The knowledge base holds 161 cases (`knowledge/cases/`); by the field `status` of each case's test 86 say `pass`,
  55 `partial`, 17 `todo`, 2 `implemented` and 1 `open` - 73 cases whose test is not whole. Their form is held by
  `tests/test_rules_and_knowledge.py`; what each still owes is its own field `note`.
- `pcbx/checker/tests/test_batch_weakness.py` has one test skipped (CHECKER-B's: its stored dry run is no longer
  there); the second runs' own records are removed with the row's folder.
- The new sample boards in `boards_new/` have no profile, no judge input and no row - seven of the ten are in
  KiCad 6's or 7's format and want a copy in KiCad 9's before pcbx reads them. Five points of them are left to the
  owner (K-520): four on licences, named in `LICENSES.md`, and KiCad 9's own check of two boards - `buspirate5`'s
  outline is read as not closed (9 x invalid_outline) and `cynthion` has 4 shorting_items (`boards_new/README.md`).

### What still fails, and why - the findings as they were written


- **Found in the night of 2026-12-02 / 03 (not final; each is a finding, none is mended in the judged state):**
  (1) *A row can come back empty under load.* When the first judgement of the critical nets is late and refuses, and no
  accepted board stands to fall back to, the take-off 'at the last judgement that fits' removes everything and the empty
  board is accepted with 700 to 850 s of the row's time held back (esc_rev1.route, foc_g431.route at 97 % CPU). It is
  the tree's own rule, not a switch's; a task follows its builder's line.
  (2) *The gate counts starved thermal reliefs; it does not compare them by the pad's name.* A result that starves two
  new pads where the input, filled, has two others passes (public_devobordo.place with L-703; D-274). The score still
  takes 5 to 7.5 points for each.
  (3) *A kept verdict can name files of another board.* The run judges in one scratch folder and keeps verdicts by the
  board's hash; a later judgement overwrites the files an earlier verdict points to (found with L-733; D-275).
  (4) *The bytes of a result can follow how the engine is entered* (stickhub.route: a script that imports one module
  before another ends with 603 other lines and the same score in every part) - one more face of the walk by memory
  address (B-323, not done).
  (5) *A reader of KiCad's report knew 'Pad' and not 'PTH pad'*: in one path a starved through-hole pad kept neither its
  spoke nor its name in the log (public_devobordo.route, J5.8; mended with B-321R's next file).
- **The power nets of the ESC cannot meet the width rule, and pcbx will not lay new copper for them.** 24.7 A at the
  10 K of the acceptance ask for 83.7 mm of 35 um copper by IPC-2152; the board is 30.9 mm wide. The owner's own
  layout has 3.0 to 7.5 mm per layer for +BATT and 1.6 to 5 mm between FET and shunt (ratio 0.02 to 0.09), so E10
  fails there for the human layout and for pcbx alike (`ACCEPTANCE_NOTES.md` N-017). The hard rule HR-PWR-01 forbids
  pcbx to lay copper narrower than required, so on the ESC *place* rows the power nets stay open and are logged; on
  the *route* rows the human's power zones are part of the input. What would change it is the owner's decision,
  not a tuning of pcbx: an allowed temperature rise or heavier copper for these nets in the board file, or a rule
  that sizes the short links of a power stage by resistance and loss, as `PCB_REPORT.md` itself does (3.84 mOhm,
  6.57 W at the current limit).
  **In numbers on K-501's rows (2026-12-02, `docs/findings/power_pours_on_place_rows.md`, BUILDER-C; D-256):** the same
  holds for foc_g431 - 35 A, for which the judge reads 154.74 mm on every layer of a board of 84 x 37 mm. On the two
  place rows 88 open connections (foc_g431 42 of 79, esc_rev1 46 of 180) lie on these nets: the place input comes
  without the designer's power pours (27 and 48 zones go with the placement), nothing in pcbx draws one, and a pour laid
  by a run would be read neck by neck at the net's current and refused. Measured the same way, the designers' own bridge
  pours have 96 necks on the two boards and NOT ONE passes (the widest: 60.35 of 154.74 mm, 76.26 of 83.73 mm); they
  pass the gate only as copper of the input. While that holds a place row of these boards can reach at most 199 of 241
  and 198 of 244 connections. Three questions are the owner's: who draws a bridge's pours on a board that comes without
  them, how a pour laid by a run is read so that a pour can meet it, and whether the FET's rated current is the current
  the copper has to carry.
- **A row's result can follow things that are not the design** (found 2026-12-02; D-242, D-246, D-249). (1) The router
  hands out the pieces of a net in the order of their memory addresses (`pcbx/route/core.py:532`, a `set.pop()`), so a
  row can end differently when ANY file of the tree changes: public_rp2040_minimal.route 18 open / 70.202 on the tree's
  files, 21 open / 69.184 with one unrelated file changed. A repair of five lines is measured on the nine small route
  rows - two end with other copper, none with another score - and waits as task B-323: ACCEPTANCE 9 keeps a change only
  when the total is higher, and this one moves no score by its nature. (2) A row that routes until its clock says stop
  follows the LOAD on the PC: the same row, 18 open with one judgement at 15.8 s, 24 open with four jobs beside and a
  judgement at 93.6 s (BUILDER-A, 21:08). So every pair of the loop is run with every switch off and on ON ONE
  SNAPSHOT of the files, under the same rule for what may run beside it, and the table of a pair names the seconds of
  a judgement and the load per row.
- **Two rows published no board in K-501** (0 points each): royalblue54l_feather.place - the antenna module's own
  keep-out stood 1.12 mm over the VDD plane (the placement's; L-725 in tonight's batch) - and video_4layer.place - the
  gate counted two bars of thermal spokes of 0.5 mm2 as pieces of the +5V plane (the judge's; N-023s, in the judge since
  20:05). Whether both have a board now is the batch's to say.
- **Where the judge is harder than the owner's notes, for a reason that is not physics** (N-024; found by CHECKER-B's
  baseline; NOT changed, put to the owner on 2026-12-01). (1) H743: the single via of /5V_BEC at the input pin of
  the power mux U303 is judged at the rail's 3 A (3 vias asked) where `REV_B_CHANGES.md:172` wants one at 0.5 A.
  (2) ESC: the +BATT via at the input of the 5 V buck converter is judged at the 24.7 A of the bus (16 vias). (3)
  ESC: the seven 22 uF DC-link ceramics at the half bridges are judged as "bulk" capacitors of the buck's VIN pin 14
  to 19 mm away and fail E4, where the notes conclude that no supply loop limits anything. The cause of 1 and 2: a
  regulator, converter or switch pad counts with the current of the rail it hangs on, not with what the net it
  feeds draws. The human layout and pcbx are judged alike, so no comparison is bent; pcbx itself lays such an input
  stub as wide as the rail, or leaves it open where that does not fit. Also: the two 10 V rails of the H743 are
  judged at the 1.2 A of `LAYOUT_NOTES.md:156`, the owner's analysis uses 2 A as the design current (D-147).
- **Where a finding of KiCad that no layout work was thought to change refuses a result** (N-026, N-027; counted as
  the rule is written - HR-OUT-03 allows no violation type more errors than the input has -, and the owner's to
  relax). (1) A `starved_thermal` that KiCad reports although the copper near the pad is unchanged: on automation a
  seam of KiCad's own saved fill had counted as a second spoke on the input, and a new track 17.6 mm away ended it
  (CASE-071). The engines now find such a cause and take off what made it, or give the pad a second spoke; the
  count itself stands. (2) `lib_footprint_mismatch` follows the ROTATION of a part: on esc_rev1 KiCad reports 23
  mismatches as the board came and 25 with two TO-252 footprints at a quarter turn (CASE-075). Where a project
  counts the type as an error the placer therefore may not use such poses - on esc_rev1 for 13 parts; a FET may
  not stand at a quarter turn there for a reason that has nothing to do with the layout. (3) Silkscreen: where a
  project counts silkscreen findings as errors (6 of the 18 place rows) the placer keeps the drawn outlines of
  parts apart by the project's silk clearance and off the board's own texts, and hides part texts that still
  collide (CASE-074).
- **A pad counts with the whole current of its net unless the part knowledge says what it can draw** (N-011, N-016;
  idea I-10). On the H743 137 of the 331 pads on nets with a current count with the net's current - 74 of them on
  ground: connectors and large capacitors rightly, but also the ground pin of a linear regulator, a push button, a
  small diode. Since every pour on a net with a current is judged neck by neck (N-025), a track that parts an outer
  ground pour near such a pad is refused, and the own router pays for it in connections (section 6, 'copper taken
  off again after a refusal'). One case is an error of the inputs and is cured after the router benchmark: an
  indicator LED counted with its net's 3 A because its forward current stood in the part knowledge under a key that
  neither engine nor judge read (N-016b: 12 pads on 8 boards, 0.06 A afterwards). The others are the rule as it is
  written and stay until the numbers of the benchmark say what they cost.
- **`pcbx all` on the ESC is expected to be refused** (BUILDER-C's trial of 900 s, before two of its answers were
  in): beside the library finding above, 34 necks of ground and supply pours are narrowed by parts of other nets
  that the placer puts into them (HR-PWR-01 on a 25 A board) - a cause the placement model does not see yet; one
  judgement of that board takes 160 to 200 s.
- **A pair that is solved for an impedance gets a width no pad of it takes** (B-320, BUILDER-B's table of
  2026-12-02 11:37, `tmp/builder-b/b320/pairs_table.md`; BUILDER numbers). The rules solve 13 of the 20 pairs of
  the 21 boards for their impedance. On the two-layer boards (1.51 mm to the reference) that is 2.195 mm wide and
  1.21 mm apart for 90 ohm, where the pads of the pair are 0.2 to 0.6 mm wide and the designers laid 0.15 to
  0.2 mm: the router finds in a tenth of a second that 'the pads cannot be reached', and 34 connections stay
  open for it - 32 of stickhub's 45 open connections, 2 on public_rp2040_minimal. In all 68 of the 76 connections
  of the 20 pairs are open in the router benchmark (10 more because a layer plan closes the layer their pads
  are on to fast nets, 2 because a pair has no neck into a narrower pad, 22 for the reasons other nets have).
  The owner's notes say what an expert does (`FINDINGS.md` SI-7: full-speed USB needs no controlled impedance;
  `LAYOUT_NOTES.md:79`: narrow breakouts, 'an end-to-end 90 ohm path is NOT claimed'); a rule that asks the
  impedance width only where it enters the pads, and says what impedance the class width gives, is prepared for
  the loop. Phase 1 was verified on the arithmetic of these widths, which is right; this is the rule that applies
  it.
- **The placer sets a controller's own capacitors before its fan-out** (D-214; BUILDER-C's measurement for
  B-507). On the two small place rows that stay incomplete 13 of 57 and 23 of 66 pins of the controller have no
  way out: a pad of one of the block's own decoupling capacitors, or its via, stands 0.43 to 0.58 mm in front of
  them. More places for the block change nothing (34 against 35 connections open). The owner's method rule
  HR-METHOD-03 asks for the fan-out before ANY other part enters the breakout zone; the coordinator had read it
  as 'a part of a later block' (D-204). The fan-out first is prepared for the loop (B-508).
- **A block placed when the time runs out has neither its measure nor a second try** (B-504's failed point; the
  owner's repair task B-504R of 2026-12-02 10:56). On video_4layer at 1500 s 31 of 36 blocks were placed that
  way and the report did not say so. One measure costs 20 s on that board (41 % of a block's seconds) and the
  loop holds 39 MB more for every block it has measured; a measure that is kept between the tries and gives the
  same numbers is being built, and every place report will say how many blocks went without.
- **Fast nets whose pads stand on a layer without a ground reference beside it cannot be laid at all**
  (HR-SI-01 as the knowledge base has it; D-221). public_motormonster: the judge's ground plane is In2.Cu, the
  only neighbour of F.Cu is In1.Cu with its supply regions, and the rule allows a fast net no length on such a
  layer (parameter 0.0 mm; the allowance of 0.4 mm per via end plus 1 mm belongs to the reference-copper rule
  HR-SI-02 alone). The pads of 19 fast connections of that board - 8 of pairs, 6 high-speed, 5 at the crystal -
  are on F.Cu: no router can leave them except by a via in the pad. The designers laid these nets on F.Cu. The
  parameter was written from the owner's note on an INNER layer (H743: keep fast nets off In4), where a net can
  stay away altogether. What would change it is the owner's decision - a stub allowance for the pad's own
  layer as HR-SI-02 has it, vias in pads, or a supply plane counted as reference - and a change of the judge;
  nothing is changed before the loop closes.
- **video_4layer is scored on a compressed scale** (N-018): KiCad's report lists at most 499 open connections where
  the board has 1345.
- **Supply regions and vias: the literal rule, reported once for comparison** (the owner's instruction of
  2026-12-01 10:27). Until that hour HR-SI-08 was applied as the notes had it: no new via may touch a supply region,
  region areas stay equal to 0.01 mm2. On a route row the input is the board with every via removed and the zone
  fills dropped, so KiCad fills the regions solid and the literal rule closes all of that copper to the router. What
  that meant, measured: on the H743 the six In3 regions cover 47 % of the board; the designer's own finished board
  has 470 vias, of which the gate - judging his board as if it were a run from the route input - names 220 on or
  beside a region (107 with their centre inside an outline by the coordinator's count, 209 with land plus clearance
  by BUILDER-C's); for pcbx 473 via sites remained outside the regions for about 250 vias, and 64 pads had no via
  site within 1.6 mm. On public_motormonster three regions cover 82 % of In1 (126 vias of other nets inside their
  outlines on the designer's board): under the literal rule that row could not come near 100 %. **The owner refined
  the rule** (N-023): a via may pass where the region stays one piece, keeps its pads and vias, and its necks still
  carry their current. The numbers of pcbx under both rules are added here after the router benchmark (K-301):
  vias of other nets through regions in pcbx's results (literal rule: each one a break), and the connections that
  the refined rule lets close.
- **Which layers are ground planes is decided on the designer's finished board, which an engine never sees** (N-001,
  D-190 ... D-194, D-198). The judge takes the plane layers of a board from the judge inputs, measured once on the
  human original; a run has only the stripped input, on which the plane the designer kept (public_rp2040_minimal
  B.Cu, 84.8 % ground) cannot be told from the one he gave up (automation B.Cu, 87.6 %). In run 2 of the router
  benchmark two results were handed out by the engine and refused by the judge for it (public_rp2040_minimal
  HR-SI-01, video_4layer HR-SI-06). The cure (B-317, in the tree since 2026-12-02 08:00, its verification in work):
  the engine's own last check
  holds a result to the planes its OWN layer plan relies on - the layers of role `gnd_plane` and the reference of
  every pure signal layer -, if they are planes on KiCad's fill of the input. On the 21 boards that promise covers
  every plane of the judge's sets. **One number in it is ASSUMED and was chosen with these 21 boards in view:** an
  inner ground plane of a derived plan is promised only from 86 % ground on the input (royalblue54l_feather 81.8 %
  and video_4layer 83.7 % are not promised - the designers' own boards end at 78.1 % and 76.6 % there and have
  no plane for the judge -, synth_led_6layer 87.5 % is). The two holdout boards are its only test.

## 9. The key boards before and after (pictures)

Added on the owner's order of 2026-12-06 20:36 (D-448): the two boards of the final evaluation, video_4layer,
esc_rev1, h743_fc and multichannel_mixer. BEFORE is the input a row gives pcbx - on a route row the designer's
placement with every track and via taken off, on a place row the outline with the parts that are fixed, every other
part still to be placed. AFTER is the board pcbx published for that row. The pictures are the engine's own: every run
writes `before.png` and `after.png` into its folder, one panel a copper layer; the coloured copper is the input's
(pads and zones), the white copper is what the run laid ("white = highlighted" in the picture's own title line).
They are copied into `report_images/`, not drawn again; each caption names the file it was copied from.

Which runs: for the two set-aside boards the final evaluation itself (K-701; the seven pictures were laid by
CHECKER-B, whose evaluation it was). For the four benchmark boards the last full run of all 39 rows (K-504,
2026-12-04). What the loop kept since then moved these rows little, with one exception that is shown:
multichannel_mixer.route, where the second router (L-702) completes the board. Figures 19 and 23 say where a place
row left parts unplaced. By CHECKER-B's files the kept state's
own boards of two more of these rows are slightly other ones - h743_fc.route 77.507 with 113 connections open and
h743_fc.place 67.531 with 131 open since L-736 (`results/runs/step3y_h743_fc.route_vmr`,
`results/runs/step3y_h743_fc.place_vm`) - and esc_rev1.place runs to its clock: the sixth step's sides without the
tie read 49.629 with 100 open.

### 9.1 The two boards of the final evaluation (K-701)

The numbers are those of section 7. The pictures were laid behind the evaluation, after CHECKER-B's record was
written; with them the two boards are no longer boards that nobody has seen (section 8).

![Figure 5 - holdout_sensor_board, route row: the input](report_images/holdout_sensor_board_route_before.png)

*Figure 5 - holdout_sensor_board, route row - the input: 150 x 100 mm, 64 parts on the designer's placement, no track and no via (CHECKER-B's copy of the row's `before.png`, 5d67f0adae86).*

![Figure 6 - holdout_sensor_board, route row: pcbx's board](report_images/holdout_sensor_board_route_after.png)

*Figure 6 - holdout_sensor_board, route row - pcbx's board: score 91.154 against 93.856 for the designer's layout, every connection routed, no DRC error, 1,411 track pieces and 204 vias - the second router's board (L-702) (CHECKER-B's copy of the row's `after.png`, ff33d60382b4).*

![Figure 7 - holdout_sensor_board, place + route row: the input](report_images/holdout_sensor_board_place_before.png)

*Figure 7 - holdout_sensor_board, place + route row - the input: the outline with the fixed parts; 43 of the 64 parts are placed by the run (CHECKER-B's copy of the row's `before.png`, d63784f1b74f).*

![Figure 8 - holdout_sensor_board, place + route row: pcbx's board](report_images/holdout_sensor_board_place_after.png)

*Figure 8 - holdout_sensor_board, place + route row - pcbx's board: score 90.487 against 93.856 for the designer's layout, 97.32 % routed (4 connections open), no DRC error, 567 track pieces and 161 vias (CHECKER-B's copy of the row's `after.png`, fb040a9d6376).*

![Figure 9 - holdout_tinytapeout_rp2040, route row: the input](report_images/holdout_tinytapeout_rp2040_route_before.png)

*Figure 9 - holdout_tinytapeout_rp2040, route row - the input: 104.5 x 81.0 mm, 309 parts on the designer's placement (the board's own name is tinytapeout-demo), no track and no via (CHECKER-B's copy of the row's `before.png`, 154ba788fb60).*

![Figure 10 - holdout_tinytapeout_rp2040, route row: pcbx's board](report_images/holdout_tinytapeout_rp2040_route_after.png)

*Figure 10 - holdout_tinytapeout_rp2040, route row - pcbx's board: score 81.145 against 80.618 for the designer's layout (which has 75 DRC errors by the same judge), 85.57 % routed (72 connections open), no DRC error, 1,314 track pieces and 302 vias (CHECKER-B's copy of the row's `after.png`, dc7bd9099d38).*

![Figure 11 - holdout_tinytapeout_rp2040, place + route row: the input - the row has no result](report_images/holdout_tinytapeout_rp2040_place_before.png)

*Figure 11 - holdout_tinytapeout_rp2040, place + route row - the input, and the only picture of this row: `pcbx all` stopped with exit code 5 at the outline check and published no board; by CHECKER-B's look the outline has a notch at the top edge at a connector, where the engine names its gap of 9.24 mm - the look does not say whether the nine footprint drawings close the outline as KiCad reads it (CHECKER-B's copy of the row's `before.png`, ddaca5c988e9).*

### 9.2 video_4layer - the board on which pcbx is furthest from the designer

Both rows end with KiCad's list of open connections full: 499 are listed where the published boards have 1,019 and
1,011 open (the unrouted input: 1,345 of the board's 1,458; N-018), so the score reads the copper that was laid only
through the engineering checks. The flow that lays this board's general nets with an
external router first (L-761) is in the tree, off and not judged (section 8, point 1).

![Figure 12 - video_4layer, route row: the input](report_images/board_video_4layer_route_before.png)

*Figure 12 - video_4layer, route row - the input: the designer's placement with every track and via taken off (`results/runs/k504_baseline/video_4layer.route/out/before.png`).*

![Figure 13 - video_4layer, route row: pcbx's board](report_images/board_video_4layer_route_after.png)

*Figure 13 - video_4layer, route row - pcbx's board in the last full run (K-504): score 23.510 against 89.593 for the designer's layout, 499 open connections listed (the list's end, N-018; 1,019 of 1,458 are open), no DRC error, 252 vias (`results/runs/k504_baseline/video_4layer.route/out/after.png`).*

![Figure 14 - video_4layer, place + route row: the input](report_images/board_video_4layer_place_before.png)

*Figure 14 - video_4layer, place + route row - the input: the outline with the fixed parts, every other part still to be placed (`results/runs/k504_baseline/video_4layer.place/out/before.png`).*

![Figure 15 - video_4layer, place + route row: pcbx's board](report_images/board_video_4layer_place_after.png)

*Figure 15 - video_4layer, place + route row - pcbx's board in K-504: score 25.926 against 89.593 for the designer's layout, 499 open connections listed (N-018; 1,011 of 1,458 are open), no DRC error, 244 vias (`results/runs/k504_baseline/video_4layer.place/out/after.png`).*

### 9.3 esc_rev1 - the owner's ESC (the board's file is named foc_g431_rev1)

The power nets of this board cannot meet the width rule (section 8), so on both rows they stay open and are named;
of the route row's 42 DRC errors 40 are isolated copper of the designer's own zones, which the change L-756 ties to
their net - judged on the last day and not kept (section 5).

![Figure 16 - esc_rev1, route row: the input](report_images/board_esc_rev1_route_before.png)

*Figure 16 - esc_rev1, route row - the input: the designer's placement and his copper zones (ground, battery, phases), every track and via taken off (`results/runs/k504_baseline/esc_rev1.route/out/before.png`).*

![Figure 17 - esc_rev1, route row: pcbx's board](report_images/board_esc_rev1_route_after.png)

*Figure 17 - esc_rev1, route row - pcbx's board in the last full run (K-504): score 48.272 against 82.369 for the designer's layout, 65.16 % routed (85 connections open), 42 DRC errors, 37 vias (`results/runs/k504_baseline/esc_rev1.route/out/after.png`).*

![Figure 18 - esc_rev1, place + route row: the input](report_images/board_esc_rev1_place_before.png)

*Figure 18 - esc_rev1, place + route row - the input: the outline with the fixed parts, every other part still to be placed (`results/runs/k504_baseline/esc_rev1.place/out/before.png`).*

![Figure 19 - esc_rev1, place + route row: pcbx's board](report_images/board_esc_rev1_place_after.png)

*Figure 19 - esc_rev1, place + route row - pcbx's board in the last full run (K-504): score 50.561 against 82.369 for the designer's layout, 52.87 % routed (115 connections open), 1 DRC error, 65 vias, 1 of the 100 parts to place left unplaced (`results/runs/k504_baseline/esc_rev1.place/out/after.png`).*

### 9.4 h743_fc - the owner's flight controller, eight copper layers

![Figure 20 - h743_fc, route row: the input](report_images/board_h743_fc_route_before.png)

*Figure 20 - h743_fc, route row - the input: the designer's placement with every track and via taken off (`results/runs/k504_baseline/h743_fc.route/out/before.png`).*

![Figure 21 - h743_fc, route row: pcbx's board](report_images/board_h743_fc_route_after.png)

*Figure 21 - h743_fc, route row - pcbx's board in the last full run (K-504): score 77.111 against 95.583 for the designer's layout, 77.02 % routed (114 connections open), no DRC error, 360 vias (`results/runs/k504_baseline/h743_fc.route/out/after.png`).*

![Figure 22 - h743_fc, place + route row: the input](report_images/board_h743_fc_place_before.png)

*Figure 22 - h743_fc, place + route row - the input: the outline with the fixed parts, every other part still to be placed (`results/runs/k504_baseline/h743_fc.place/out/before.png`).*

![Figure 23 - h743_fc, place + route row: pcbx's board](report_images/board_h743_fc_place_after.png)

*Figure 23 - h743_fc, place + route row - pcbx's board in the last full run (K-504): score 66.720 against 95.583 for the designer's layout, 72.18 % routed (138 connections open), no DRC error, 306 vias, 6 of the 155 parts to place left unplaced (`results/runs/k504_baseline/h743_fc.place/out/after.png`).*

### 9.5 multichannel_mixer - two copper layers, and what the last kept change does

On a board with two copper layers the kept change L-702 starts a second run that hands the general nets to the
open-source routers and takes its board when it is the better one: on this row the second run's board - freerouting
for the general nets - closes the six connections the own router leaves open, with 44 vias for 82 (section 5, the
closing step; the picture is of that step's side with L-702 on, not of a new run of the delivered tree).

![Figure 24 - multichannel_mixer, route row: the input](report_images/board_multichannel_mixer_route_before.png)

*Figure 24 - multichannel_mixer, route row - the input: the designer's placement with every track and via taken off (`results/runs/k504_baseline/multichannel_mixer.route/out/before.png`).*

![Figure 25 - multichannel_mixer, route row: the own router's board](report_images/board_multichannel_mixer_route_after.png)

*Figure 25 - multichannel_mixer, route row - the own router's board in the last full run (K-504; the closing step's side without L-702 published the same bytes): score 81.121 against 79.100 for the designer's layout, 97 % routed (6 connections open), no DRC error, 82 vias - the designer's layout has 24 DRC errors by the same judge (`results/runs/k504_baseline/multichannel_mixer.route/out/after.png`).*

![Figure 26 - multichannel_mixer, route row: the second router's board (L-702, kept)](report_images/board_multichannel_mixer_route_after_second_router.png)

*Figure 26 - multichannel_mixer, route row - the second run's board (freerouting for the general nets) on the closing step's side with L-702 on, the switches of today's kept list: score 91.913, every connection routed, no DRC error, 44 vias - taken because it has 0 open and 44 vias where the own router's has 6 and 82 (`results/runs/step5y_multichannel_mixer.route_t/multichannel_mixer.route/out/after.png`).*

![Figure 27 - multichannel_mixer, place + route row: the input](report_images/board_multichannel_mixer_place_before.png)

*Figure 27 - multichannel_mixer, place + route row - the input: the outline with the fixed parts, every other part still to be placed (`results/runs/k504_baseline/multichannel_mixer.place/out/before.png`).*

![Figure 28 - multichannel_mixer, place + route row: pcbx's board](report_images/board_multichannel_mixer_place_after.png)

*Figure 28 - multichannel_mixer, place + route row - pcbx's board in the last full run (K-504): score 93.368 against 79.100 for the designer's layout, 97.5 % routed (5 connections open), no DRC error, 155 vias (`results/runs/k504_baseline/multichannel_mixer.place/out/after.png`).*
