# pcbx in KiCad - the toolbar button

A button in the PCB editor of KiCad 9 that runs pcbx on the board you have open - on the file as you last **saved**
it - and shows the report. It is the same engine and the same command as in a terminal:

    <repo>\.venv\Scripts\python.exe -m pcbx check | rules | route | place | all <board.kicad_pcb> --out <project folder>\pcbx_out\<command>_<time> [--time-limit <seconds>]

so what the button gives is what the command line gives: the routed board of a run started by the button and of a
run started in a terminal are the same file, byte for byte (tested). The result of every command is a COPY in the
run folder; your board file is never written.

## Install (once)

    cd C:\Users\user\Desktop\ES
    .venv\Scripts\python.exe -m pcbx.plugin.install

prints two commands for a Command Prompt - a link (recommended) or a copy of `pcbx\plugin\pcbx_kicad` in KiCad's
own plugin folder `%USERPROFILE%\Documents\KiCad\9.0\scripting\plugins`. The script only prints: KiCad's folder
lies outside ES, and pcbx never writes there itself. Run the command, restart KiCad (or *Tools > External Plugins >
Refresh Plugins*): the toolbar of the PCB editor shows the button **pcbx**; the same entry is under
*Tools > External Plugins*.

A copied plugin finds the ES folder through `pcbx_home.txt` beside it (the second printed command writes it), a
linked one through the link; the environment variable `PCBX_HOME` wins over both.

## Use

1. Save the board (KiCad does not tell a plugin whether there are unsaved changes; the first window names the file
   and when it was saved).
2. Press **pcbx** and choose:
   - **Check** - KiCad's DRC with schematic parity and the engineering checks; writes `check.json`.
   - **Rules** - classifies the nets, estimates currents, derives net classes and custom rules and writes them on a
     COPY of the project, with `rules_report.md`, `classify_report.md`, `currents.yaml`.
   - **Route** - routes the board on the placement it has.
   - **Place** - places the parts block by block (place, route, lock).
   - **All** - rules, placement and routing in one run.

   For route, place and all a second question asks how long pcbx may work: 5 minutes, 20 minutes, 1 hour or no
   limit (`--time-limit`; at the limit pcbx stops cleanly and writes the best state it reached). THE BOX
   PRESELECTS THE LIMIT THIS BOARD NEEDS and says why in one sentence: it counts the open board's connections,
   parts and copper layers and reads how long the benchmark's boards of that size took (`time_limit.py`; the
   rows are v1.0.0's floor, measured on one PC - an estimate, not a promise). The other choices stay; a limit
   that is too short gives the board back as it came.

   Before rules, route, place and all start, a dialog shows **the values of this board** (the next section):
   everything pcbx calculated for the saved board, each value with its reason. Nothing has to be typed -
   **Run ...** starts the command, **Close** starts nothing.
3. A window shows what pcbx prints while it runs (KiCad stays usable; **Stop** ends the run) and then the verdict,
   the summary and the beginning of the report. **Open the run folder** opens the folder in Explorer, **Open the
   report** hands the report to the program Windows has for such a file. A check writes no report - its counts are
   the summary in the window, every item is in `check.json` - so after **Check** that button reads **Open
   check.json**, the file it then opens.
   After **Stop** the verdict reads *stopped by you after N s - NO result*, and the lines under it list what the
   run folder holds: Stop ends the run at once and does not write the best state reached - no report, no
   `run.json`, nothing that can be put into the open board. (A stop in a run's last seconds can leave its board
   file already copied there: without `run.json` it is no result and may be cut off. Only a stop that reaches a
   run after its last file, `run.json`, was written reads *... but the run had already finished, its result is
   whole: done ...* - that result is used as after any run.) To get the best state pcbx reaches within a time,
   give it a time limit instead of stopping it.
4. The result board is the file the window names ("result board (a COPY ...)"). Open it in KiCad to look at it; to
   take it over, save it over your board yourself.

Once the plugin has started a run, KiCad shows the board as changed - a star in its title - although pcbx changes
nothing in the open board: KiCad sets that mark itself after a plugin of this kind has run, and it asks to save
when you close it, even after a mere check - the board is as it was, and *Discard Changes* loses nothing of pcbx:
its results are files in the run folder. With the star KiCad also leaves one undo step of its own, without a
name: *Edit > Undo* is live and reads just *Undo*, before anything was pushed. If you want the new tracks of a
route run in the open board, push them BEFORE you save: a save that changes the file makes the push refuse
(*saved again since the run*), and pcbx then has to run again on the saved board.

Exit codes are those of the command line: 0 done, 1 done with open connections or failed checks, 2 the input
cannot be used, 3 refused by the hard-rule gate (no result board; `REFUSED.md` says why), 4 internal error,
5 **Place** or **All** on a board without one closed outline on Edge.Cuts: nothing was placed (the next section).
A 1 of pcbx's own comes with a file pcbx writes before it ends: `check.json` after a check, `run.json` - a run's
last file - after the other four. When the engine ends with 1 and that file is not in the run folder, the 1 is
not pcbx's (Python's own when the engine did not start - a module missing in `<repo>\.venv`, a broken install - or a
process that was ended from outside), and the window does not call it *done*: it reads *ended with exit code 1
and left no check.json: that is no verdict of the check ...* (*no run.json ... of the run* after the other
four), and what the engine printed, if anything, stands in the window.

Everything pcbx writes goes into `<project folder>\pcbx_out\`: one folder per run and a `.log` beside it with what
the engine printed. Delete old ones when you like.

## The values of this board

Before **Rules**, **Route**, **Place** and **All** the button shows what pcbx will work with. The dialog asks the
engine - `python -m pcbx params <board> --short --krt`, a process of its own like every run - and is there at
once. pcbx needs a while for its answer (it classifies the nets and derives the rules, as a run does; measured
2026-12-07 on the benchmark's boards: 5 s on the smallest, 9 s on H743_FC with its 3900 values, 22 s on the
largest, video_4layer with 6300): until then the line at the top reads *pcbx is reading the saved board ...*,
KiCad stays usable, and **Run ...** can be pressed already - a run does not need the list.

Three pages:

- **This board** - every value pcbx calculated for the saved board: the width of every net (ONE row where it is
  the same on every layer), its clearance, its via and the number of vias a layer change needs, the current
  behind them, the temperature rise, the least widths of stubs and necks, the layers a net may use, the geometry
  of the pairs, the manufacturing minima. The columns say what the value is, for which net and layer, the value
  and its unit, where it comes from (*calculated*, *a standard / the notes*, *the manufacturer's minimum*, *the
  board's stack-up*, *the project's own rules*, *YOURS*, *assumed by pcbx*) and why. What every router's dialog
  asks for stands first.
- **pcbx's own numbers** - the knowledge base (`pref.*`, `recovery.*`, `hard.*`) and the named numbers of the
  engine's own code (`code.*`), each with its reason. They hold for every board and are not edited here.
- **KiCadRoutingTools' options** - for each field of that tool's dialog (its seven tabs, 98 options) what stands
  for it in pcbx: the keys of the values, with the value itself where it holds for every board - or the reason
  why pcbx has nothing for it.

*Show the rows that hold* narrows a page to the rows that hold a text (a net's name, `via`, `IPC`); *only my
values* leaves the rows you have set.

Select a row: its reason stands in full under the list. For a value of *This board* the field **Your value**
holds it; type another one and press **Set my value** (or Enter). THE ENGINE DECIDES whether it is taken: a value
below its floor (the project's own minimum, the manufacturer's, IPC), a text that is no number, a net the board
does not have are not - the line beside the field says why, in red, and the list and your file stay as they were.
A value that is taken is ONE line under `parameters:` of `<stem>.pcbx.yaml` beside your project - written by the
engine, every other byte of that file stays - and its row is shown in bold as YOURS, with what pcbx had
calculated beside it. Every run from then on honours it: `rules.json` marks it (`owner`, `owner_values`),
`rules_report.md` lists it, and the net gets a KiCad net class of its own so that no other net moves with it.
**Reset to calculated** takes the line out again. Where your value stands in a line that holds for more than the
row (`route.clearance` without a net is every net's), the text under the list says so: *Reset* takes that line
out for all of them, *Set my value* gives the one row a line of its own.

**The current of a net and the manufacturing minima are edited the same way** - they are what you are most
likely to know better than pcbx's estimate. Select the row *the current the net carries* of a rail, type the amps
and press **Set my value**: the engine writes the net's line into `currents:` of the same file (v1's own section:
`"+5V": 2.5`), and the list comes back with the net's width, the number of vias a layer change needs, its stubs and
necks calculated for YOUR current - each of these rows says so in its reason (*IPC-2152: the owner's 2.5 A ...*,
*it follows the owner's current of the net*). A current is a number above 0 A, for a net of the board. A minimum -
*least track width pcbx designs to*, *least clearance*, the via's diameter and drill ... - is one line of
`manufacturing:` (`track_mm: 0.15`); it may be larger or smaller than the profile's, never below the factory's own
limit of the profile. A stricter minimum weakens nothing: a least track width above the profile's width for an
ordinary signal net takes that width up with it (its row says *raised to the owner's least track width*).
**Reset to calculated** takes the line out again: pcbx's estimate, or the profile's value, stands again - or, where
`knowledge\boards\<stem>.yaml` of the ES folder names a value for the board, that one (the line under the list
says so; the plugin and the engine never write that file). After the last line of a block is taken out the block's
head stays in your file as `currents: {}` (or `manufacturing: {}`): an empty block that v1 reads as 'nothing said'.

Not edited in the dialog: the values that FOLLOW others (a net's stub width, its necks, the layers it may use, the
impedance of a pair) - the row says what they follow - and pcbx's own numbers.

The dialog never touches the open board and never writes your board file; of your project it changes nothing but
that one line of `<stem>.pcbx.yaml`, and only through the engine. (In a build where the switch `V2-PARAMS` is not
kept yet, a note at the top says that the runs do not take the values under `parameters:` so far.)

## An area of this board

The last choice of the first box, **Area**, opens a dialog of its own: you mark a part of the board and say which
parts shall stand in it; pcbx places exactly these parts inside the area and PROVES that they can be routed there.
It works on the saved board and writes only copies - and one file beside your project, `<stem>.pcbx_areas.json`,
which holds the areas (written by the engine, never by the plugin). The dialog is not modal: KiCad stays usable
while pcbx works, and closing the dialog ends a question that is still in flight.

- **The area** - a rule area you drew in KiCad and named `pcbx:<id>` (Place > Rule Area; its name in the properties),
  or a box you type: an id and `x1 y1 x2 y2` in mm, two opposite corners in board coordinates. The list shows the
  areas the saved board has; choosing one fills the fields and ticks its blocks.
  FOR NOW (2026-12-07, until pcbx takes a drawn area as it is - decision D-040, in work): KiCad starts every new
  rule area with *Keep out tracks*, *Keep out vias* and *Keep out pads* ticked, and pcbx sets no pad into an area
  that forbids pads - it would look for a place for a long time and find none. Untick the three in the rule
  area's properties and save the board before you place into it. A box typed into the dialog needs nothing.
- **Its parts** - tick the blocks and sheets of the two lists (every part of the board is in exactly one block and
  one sheet), OR - THE SECOND WAY - pick the parts on the schematic: select their symbols in KiCad's Schematic
  Editor, KiCad selects their footprints on the board (cross-probing), then press the pcbx button and choose
  **Area** - the dialog offers *the N parts selected in KiCad (picked on the schematic)*. The button reads which
  footprints are selected ONCE, when it is pressed; to pick others, close the dialog, select them and press it
  again. Footprints selected on the board itself count the same.
  WHAT DOES NOT WORK: the selection is KiCad's own cross-probing, and pcbx opens no schematic window of its own.
  KiCad cross-probes only between editors opened from the project's KiCad window: with the Schematic Editor closed
  or started on its own (standalone) nothing is selected - and neither where *Preferences > PCB Editor > Display
  Options > Select/highlight items corresponding to schematic selection* is off (KiCad ticks it by default). The
  choice then stays grey - *the parts selected in KiCad (none is selected)*: select the footprints on the board
  instead. A footprint without a symbol is left out. The dialog says all this where the pointer rests on
  *Its parts:* or on the second choice.
  **Which parts are these?** names the parts of the selection before anything is written.
- **Place in the area** - pcbx writes the area with its parts into the area file, places the parts inside the
  polygon in a run folder of its own (`pcbx_out\area_place_<id>_<time>`), and - where every part found its place -
  proves the area on that copy, as it is drawn and placed: every net that stays inside is routed inside the
  polygon, every net that leaves ends on an exit on its edge, and KiCad's check adds no error.
- **Other parts in the area** - where parts stand in the polygon that are NOT among the parts you named, the dialog
  says so BEFORE it places or proves: how many, which, and the two ways on - tick them too (they are placed and
  proven with the area), or redraw the box so that it holds your parts alone. pcbx never moves such a part, and the
  area has to answer for every pad of it. Nothing is asked of pcbx then; press the same button once more to go on
  with these parts where they stand. After a proof the verdict says whether the area is *sound as a giant IC* -
  or *NOT SOUND as a giant IC: n guest pads shut in* (a pad of such a part that no pin of the area serves): that
  area is proven for its own parts only and is not locked.
- **PROVEN** - the text names the nets and the exits; the result is a copy (`pcbx_out\area_prove_<id>_<time>`): open
  it with **Open the result folder**. Your board file and the open board are as they were.
  Under the verdict stand ITS PINS - the area as a giant IC: a line an exit with its net, its place on the edge, its
  layer, the width of its track and its RATING in amps (the area's own load on that net: the board never routes more
  through a pin than it says), the pad it starts from and where it goes - and the nets that leave by a region of
  their own, which have no pin. Every figure is pcbx's own; the dialog reckons none.
- **NOT PROVEN** - every open connection stands in the text with its reason and the place where room is missing
  (*0.22 mm are missing at 124.4,119.5 on F.Cu next to part:C7*), and three buttons are live - the three ways on:
  **Nudge parts, prove again** (pcbx may move the parts that hem a path by the little that is missing - never a
  fixed part, never out of the area), **Let the area grow, prove again** (the area may become larger where a
  connection lacks room, over free ground only; the polygon of the proof is the area from then on and the text says
  by how much it grew), **The whole report** (the area stays not proven: every open connection with what hems it
  and everything pcbx tried). A way that was tried and did not help is no longer offered.
  The whole report names the area's pins too - one the proof did not reach reads NOT REACHED - and the way on that
  is yours alone: REDRAW the area in KiCad, save the board and prove it again.
- **ROUTED, NOT YET PROVEN - IT WAITS FOR VIAS** - everything the proof lays is laid inside the area, but pads of
  nets that live on a plane or a supply region (ground, a rail) have no via yet: the text names each net with
  its pads. No nudge and no larger area mends that - the fan-out and the power regions give these pads their
  vias (`pcbx fanout`, `pcbx power`) -, so of the ways on only **The whole report** is live. **Fan out for the pads
  that wait** opens the fan-out dialog on the copy this proof wrote, with the parts of those pads ticked; prove the
  area again on the board the fan-out writes.
- **Prove the area** proves the chosen area on the working board as it stands (your saved board while no area is
  accepted), without placing - for a board whose parts stand in the area already.
- **Join the areas on a copy** (`pcbx area join`; live once a proof HELD) - a proven area is a GIANT IC: its polygon
  is closed for the rest of the board and its exits are its pins. The board-level job routes what is left between
  those pins and the parts outside every area - v1's whole route stage - on the copy the last proof wrote, judged
  against your saved board. THE VERDICT STANDS FIRST (*JOINED*, *OPEN*, *REFUSED*, *CHANGED - this is no result*) with
  pcbx's own sentence; then a line an area - *a GIANT IC: 3 of 3 pins met; it holds 5 parts, 24 tracks, 0 vias -
  UNCHANGED*, or *no giant IC, open ground for the job:* and pcbx's reason (an area that is not proven hands on
  nothing) -, a line an exit (net, layer, place, its rating: *met* or *NOT MET:* and why), the nets between two giant
  ICs, KiCad's count of the open connections, what the stage's judge names - a kind of DRC error that got more is one
  of its findings - or that it names no finding, and the result board. Where the stub of an exit nobody met was TAKEN
  OFF the published board, the area's line says how many tracks and vias went (no copper hangs on nothing). Where the
  judge refused the board under the areas' closure and pcbx FELL BACK to v1's own route stage, the verdict says
  so: the published board is then v1's own and no area is joined on it. The job runs on THE WORKING BOARD: every area
  that is accepted there is a giant IC for it.
- **The working board - the proofs are chained.** A proof that HELD (proven, KiCad's check adds no error, the area
  sound as a giant IC) is ACCEPTED: the copy it wrote is the working board from then on, and the next area is
  defined, placed and proven on THAT board - so the board is a SET of proven areas, and the job between them finds
  each one. Your saved board is the working board while nothing is accepted, and it is never written. Each row of the
  area list says right behind the area's id where it stands: *PROVEN, accepted (2 of 3 on the working board)*, *NOT
  PROVEN: 2 connections or exits are open*, *routed, WAITS FOR VIAS: 3 pads of 2 nets have no via yet*, *not yet tried*. A proof
  that does not hold changes nothing of what was accepted. **Take the last area back** forgets the area accepted
  last: the working board is the board before its proof (no file is deleted - every board of the chain stays in its
  run folder). An accepted area is not placed or proven again before it is taken back. NOT YET: an area that waits
  for vias is not accepted - the copy the fan-out writes is no step of the chain.
- **Keep this copy anyway** - a proof that did NOT hold wrote a board all the same: what it could lay. On your click
  that copy becomes the working board: its area is *kept, NOT PROVEN* in the list - no giant IC; at the join it is open
  ground, and what its proof laid goes on as ways out or is taken off. Nothing that was accepted changes, the next
  area is proven on the kept copy, and **Take the last area back** forgets a kept copy like an accepted area.

Tested (2026-12-07): the dialog built in KiCad 9.0.6's own Python with a stand-in engine (the lists, a chosen area,
the selection by ticks and by picked parts, the placement, the proof and its three ways on, an area that waits for
vias, closing); with the REAL engine the lists, the selection (two blocks ticked and the same parts picked on the
schematic give one part set), the area written beside the project, a block placed in its box with the proof that
follows, AN AREA DRAWN ON THE BOARD (a rule area `pcbx:two` that KiCad's own pcbnew draws and saves; two blocks
ticked: their eight parts placed inside it, the proof that follows PROVEN and shown), and an area that is not
proven as it stands and proven after 'Nudge parts, prove again'; the proof's texts on what `pcbx area prove` said
in six real runs.
THE FLOW END TO END (2026-12-10; `pcbx/tests/test_plugin_areas_flow.py`): with the REAL engine on a copy of the
benchmark's pw_foc_drive two areas - each the box round a connector's block - are defined, placed, proven and
accepted through the dialog, the second on the working board the first proof wrote, and then joined; every step's
verdict is the dialog's own line, every board a copy under the project's own `pcbx_out`, the saved project byte for
byte as it was (about six minutes; the lines and the seconds of one run:
`knowledge/research/areas_flow_through_the_dialog.json`). That case names V2-AREA-GUESTS and the join's switches
(V2-AREA-JOIN, V2-ROUTE-CLOSURE) in PCBX_TRY. WITH THE KEPT SWITCHES ALONE (2026-12-10, the same file) the same clicks
show: the first area PROVEN FOR ITS OWN PARTS, NOT SOUND as a giant IC - a pad of the other part on its ground is
shut in - and not accepted; the second proven and accepted; the join answered with the engine's refusal.
Since 2026-12-11 the join's two switches are kept: the join is no longer refused for its switch, and these clicks
were NOT MEASURED again.
Not verified: a person's click in an open KiCad window.

## The lengths of this board

The choice **Lengths** of the first box (it stands before **Area**) opens a dialog of its own for the nets whose
lengths must agree: the two lines of a pair, a bus against its clock, the lanes of one port. pcbx finds these groups on
the saved board, gives each its tolerance BY CALCULATION and says why. Nothing is typed and no value is edited here;
the dialog is not modal, and closing it ends a question that is still in flight.

- **The groups** - a row a group (`pcbx tune groups`): what it is, what its nets are held to (*its two lines within
  0.07 mm of each other*, *each net within 8.94 mm of /QSCK, either way*), and whether KiCad gets a rule for it. A pair
  by its name whose interface nobody names is a row too - *(no group)*: pcbx gives it no tolerance on a guess. A board
  without a group says so in ONE line and offers neither button. pcbx needs as long as for the values of the board
  (it classifies the nets). THE SAME ANSWER SAYS WHERE EVERY GROUP STANDS ON THE BOARD AS ROUTED - no tuning run is
  needed for it: the line above the list counts them (*As routed: 38 inside, 5 OUTSIDE.*), and a row ends *inside*,
  *OUTSIDE (1 too short)* or *NOT ROUTED THROUGH: <net>*. Each net's length as KiCad 9's DRC counts it stands in
  that answer too; `pcbx tune length` is asked only for the nets of a group that is held to nothing (no rule).
- **A chosen group** - in full beside the list: *AS ROUTED* in one sentence, then each net with its length and where
  it stands - *inside*, *TOO SHORT by 0.2803 mm*, *TOO LONG by 4.4613 mm*, and its length against the net the group
  is measured by (a pair's longer line, a bus's clock); a leg of a lane with the sum over its lane -, the
  nets that are left out and why (a select frames a transfer and is no line of the data's timing), the rule KiCad
  gets - or why it gets none - and **why this tolerance**: pcbx's own sentence with its formula and its source (the
  interface's budget of the registry, the share of a lane that series parts cut, your own limits from the board's
  knowledge file).
- **Write the rules into a copy** (`pcbx tune rules`) - the groups' length and skew rules stand in the `.kicad_dru` of
  a COPY of the project (`pcbx_out\tune_rules_<time>\work`). Open that copy in KiCad and its DRC judges the board
  under them. A rule that stands round a length AS ROUTED - a bus round its clock, a leg of a lane round its lane's
  other legs - is named with that length: write the rules again when such a net is moved.
- **Tune on a copy** (`pcbx tune run`) - the shorter nets of every group are lengthened by meanders on a COPY of the
  board (`pcbx_out\tune_run_<time>\candidate`), and KiCad's DRC judges the result. THE VERDICT STANDS FIRST:
  *EVERY GROUP STANDS INSIDE ITS TOLERANCE* - or *NOT EVERY GROUP STANDS INSIDE* with pcbx's own sentences, then every
  net that could not be brought inside with its reason (no room beside a stretch, a pair your project's own rules
  forbid to bend, a net that is not routed through, a finding of KiCad), every net that was bent with its bumps and
  millimetres, KiCad's count of the violations before and after, and the result board. **Every net of the run** shows
  the whole account: each net before and after, where it stands and why.
  The box *locked tracks of the groups' nets may be bent too* hands on `--locked`: a board pcbx routed has the tracks
  of its critical nets locked, and without it a locked track is left as it is.
- **Where a net stands** - inside or outside, and by how many millimetres - is pcbx's word in both places: on the
  board as routed the `account` of `pcbx tune groups`, after a tuning the run's own rows. The dialog shows the
  figures and reckons nothing: a leg of a lane is in order by the SUM over its lane, a bus by its clock, and that
  reckoning is pcbx's, not the dialog's.

Your board file and the open board are never written: both buttons work on the saved file and leave a copy in a run
folder of their own, which **Open the result folder** opens.

Tested (2026-12-10; `pcbx/tests/test_plugin_lengths.py`): the lines of the dialog on what `pcbx tune groups | length |
rules | run` printed for the designers' routed system76_launch and buspirate5, word for word
(`pcbx/tests/fixtures/c/tune_documents.json`); the dialog built in KiCad 9.0.6's own Python with a stand-in engine
that answers with those documents (the list, the lengths, a chosen group, both buttons, the box, the account, a board
without a group, a refused run folder, an engine without an answer, closing, the wx name of every control:
`pcbx.lengths.<attribute>`); the button's choice; and with the REAL engine on a copy of the designer's routed StickHub
- its eight USB pairs with their lengths, the rules in a copy under the project's own `pcbx_out`, the tuning with
every group inside and nothing bent, the project byte for byte as it was; and where each group stands as routed
(`pcbx/tests/test_plugin_lengths_account.py`: the lines on documents with an account, word for word, and on the
engine's own of system76_launch; in KiCad the page filled from the one answer). NOT tested: the dialog on a person's
screen
in an open KiCad; a tuning that BENDS through the dialog with the real engine (the engine's own tests and scenes hold
that: `bench/features/scenes/F4`).

## The supply rails of this board

The choice **Power** of the first box opens a dialog of its own for the supply rails. A rail is carried by a PLANE (it
has an inner layer to itself), by a REGION (it shares an inner layer with other rails: a zone shaped from its vias, as
wide everywhere as the current through it needs) or by tracks; pcbx chooses that from the supply nets of the saved
board and says why. Nothing is typed; the dialog is not modal.

- **The rails** - a row a rail (`pcbx power layers`): how it is carried and on which layer, its current, how many
  parts hang on it. A board without an inner layer for a region, or without a rail that needs one, says so in ONE line
  and offers neither button.
- **A chosen rail** - in full beside the list: WHY it is carried so (*14 parts hang on it: each reaches the rail
  through one via instead of a tree of tracks*), its current with its basis, the width a track of it would need, what
  the board's own zones say of it; under it the copper layers with their roles and reasons.
- **Build the regions on a copy** (`pcbx power build`) - every region is shaped from the vias and through-hole pads
  of its rail on a COPY of the board (`pcbx_out\power_build_<time>\candidate`); KiCad fills and judges the copy.
- **Follow the vias** (`pcbx power follow`) - the regions the saved board has are shaped again after vias moved, came
  or went (`pcbx_out\power_follow_<time>`); no terminal that stood under its rail's copper is left bare.
- **The result** - THE VERDICT FIRST: *EVERY REGION STANDS* - or *NOT EVERYTHING IS IN ORDER* with pcbx's own sentences
  (a terminal that is not covered, a fill that is not one piece, a neck narrower than the current through it needs, an
  error KiCad names anew) -, then a line a rail (its terminals under its copper; on KiCad's fill: one piece?), the
  necks as measured on that fill, every terminal no region reaches with the cut that stops it (*0.18 mm of room
  where 0.45 mm are needed between ...*), and the rails that were not drawn with the reason (a zone you drew is never
  given up).

## The fan-out of this board's ICs

The choice **Fan-out** of the first box opens a dialog of its own for the inward fan-out: pin, a short stub, a via
UNDER THE BODY of the part, so that the supply and ground pins reach their planes and regions without a track leaving
the package. Whether that fits is calculated per package from the footprint's own pads.

- **The ICs** - a row an IC (`pcbx fanout table`) with its package, its pins and pitch and the verdict: *inward*,
  *inward with a via in the pad*, *by its exposed pad*, *dog-bone*, *outward*. Every row is ticked; untick the parts
  that shall be left out. A board without an IC says so in ONE line.
- **A chosen IC** - in full beside the list: the verdict and WHY, in pcbx's own numbers (the band the vias need
  against the room under the body), and the via and stub it was reckoned with.
- **Which pins** - your choice: *the supply and ground pins* (they reach their planes; the signal pins are the
  router's) or *every connected pin* (the supply pins are settled first).
- **Fan out on a copy** (`pcbx fanout run`) - for the ticked parts, on a COPY of the board
  (`pcbx_out\fanout_run_<time>\candidate`); KiCad fills and judges the copy.
- **The result** - THE VERDICT FIRST: *THE FAN-OUT STANDS: 8 of 9 pins ... have their way under the body* - or *NOT IN
  ORDER* with pcbx's own sentences -, then, on KiCad's fill, how many of the served pins stand ON THEIR PLANE by their
  via, a line a part, every pin without a site with the test that failed (it leaves outward, as without a fan-out),
  and what was taken back because KiCad's fill left its via on copper that is not its plane.

Where the proof of an area WAITS FOR VIAS, the area dialog offers **Fan out for the pads that wait**: this dialog on the
copy the proof wrote, with the parts of those pads ticked.

Both dialogs work on the saved file (or on the copy they were opened for) and leave a copy in a run folder of their
own; your board file and the open board are never written. Tested (2026-12-10;
`pcbx/tests/test_plugin_power_fanout.py`): the lines of both dialogs on documents in the shape the engine's own texts
give, line for line, and on what the commands printed for the inputs of the feature scenes of F2 and F3
(`pcbx/tests/fixtures/c/power_fanout_documents.json`: every key the dialogs read is in the engine's documents); both
dialogs built in KiCad 9.0.6's own Python with a stand-in engine; the button's two choices; and both dialogs with the
REAL engine on copies of the inputs of two feature scenes (F2 `plane_under_every_via`, F3
`supply_pins_reach_their_planes`): the rails read and the plane built, the ICs named and the ticked one fanned out,
the run folders under each project's own `pcbx_out`, the projects as they were. NOT tested: the dialogs on a person's
screen in an open KiCad.

## A board without an outline: draw it from a size

**Place** and **All** place no part on a board that has no closed outline on Edge.Cuts: pcbx stops before any work
(exit code 5) and the window reads *nothing was placed - draw a closed board outline on Edge.Cuts first: ...* with
what it found there. That is the board as *Update PCB from Schematic* leaves it: the parts in a heap, no outline.

Where the board itself has **nothing** on Edge.Cuts - a slot or a cut-out that a part draws there moves with its
part and is no outline -, a line under the verdict offers **Draw the outline from a size ...**:

1. A box asks for the **width** and the **height** in mm and nothing else (`80`, `62.5` or `62,5`; read to
   0.001 mm). It says the least size the parts can stand on and where the rectangle will lie.
2. **Draw it and run place again** (or *all*): pcbx draws ONE rectangle with square corners on Edge.Cuts, centred
   on the parts as they lie, into a **COPY of the project** in `<project folder>\pcbx_out\outline_<time>\`, and
   starts the same command with the same time limit on that copy. A new window shows that run; its text names the
   copy and the size. `pcbx_out` then holds both: the copy in `outline_<time>` and beside it that run's own folder,
   `place_<time>` or `all_<time>`. **Cancel** draws nothing and starts nothing.
3. The result board of that run has the outline and the placed parts. Open it in KiCad; to take it over, save it
   over your board yourself - as after every place run.

Your board file is never written and the open board is not touched: after the run your own board has no outline
still. The box refuses a size that is no positive number, and a size smaller than the parts can stand on - with
the bound: the board's area is at least half of all courtyards (both sides full) and at least the courtyards of
the through-hole parts of one side; its shorter side is at least the largest of the parts' shorter sides, its
longer side at least the largest of their longer sides (the placer turns parts by quarter turns). At that bound
the courtyards touch and no track has room. How much more a board needs to be routed is not measured here: the
size is yours to choose.

An outline that IS drawn but does not close, or holds no area, is yours to mend in KiCad: the window says what pcbx
found - for an open outline the two ends and the gap - and offers nothing. Not built: a template instead of a size,
rounded corners, the outline put straight into the open board.

The same without KiCad (exit code 0 drawn, 2 refused with the reason, 4 a bug; the last line printed is the answer
as JSON):

    <repo>\.venv\Scripts\python.exe -m pcbx.plugin.outline <board.kicad_pcb> --ask
    <repo>\.venv\Scripts\python.exe -m pcbx.plugin.outline <board.kicad_pcb> --width=80 --height=50 [--out=<folder>]

## After Route: the new tracks and vias into the open board

When a **route** run has ended with a result and moved no part, the window offers one more button: **Put the new
tracks and vias into the open board**. It starts

    <repo>\.venv\Scripts\python.exe -m pcbx.plugin.push <run folder>            (add --dry-run to ask no KiCad)

- a second process of the ES Python that talks to KiCad through its IPC API (`kipy`, the package kicad-python) and
creates exactly the tracks and through vias that the result board has and your saved board has not, as ONE commit:
one **Undo** in KiCad takes the whole push back. Afterwards press **B** in KiCad to refill the zones (the push
does not touch zones).

It needs *Preferences > Plugins > Enable KiCad API* switched on in KiCad - in a fresh KiCad it is off, and the push then
ends with exit code 3 and says so.

When KiCad is reached but takes no call just then - its sources say it does so while a tool other than the selection
tool is active, while a zone fill runs or while a box is open - the push creates nothing, says **KiCad is busy - end the
tool or close the box, then press the button again** with KiCad's own words in brackets, and ends with exit code 5; the
button of the result window is live again (it stays grey only after a push that went through). Press Esc until
the tool is ended - one Esc may not end it: with *Route Single Track* active in a real KiCad 9.0.6 the first Esc
left KiCad busy and the second ended the tool.

The push is refused, with the reason (exit code 2), when the copper could land on a board it was not made for:

- the run moved parts (place, all), changed zones, took copper of the input off, laid an arc or a blind / buried
  via - open the result board instead;
- your board file was saved again since the run (its SHA-256 is not the run's input any more);
- the board open in KiCad is another file, or it does not hold exactly as many tracks and vias as the saved file
  (unsaved changes - KiCad does not tell a client whether a board is modified, so the copper is counted);
- a net of the new copper does not exist in the open board.

Exit code 3: KiCad's API was not reached (KiCad not running, the API switched off, or kicad-python missing in
`<repo>\.venv`), or KiCad stopped answering during the push (the line says whether a commit was open). Exit code 5: KiCad
answered and refused the call (busy) - nothing was created, an open commit was dropped. Exit code 4: an internal error.

## What the plugin does to your board

The package KiCad loads (`pcbx_kicad`) does nothing to it: `action.py` calls two things of KiCad's API,
`pcbnew.GetBoard()` and `.GetFileName()`. The engine is a separate process that reads the saved file and writes a
copy (hard rule HR-OUT-01). An outline drawn from a size goes into a copy of the project as well (`outline.py`):
neither the open board nor your board file gets it.

The only thing that ever writes into the open board is the push above, when you press its button and confirm:
new tracks and vias, nothing else. Footprints are never changed through KiCad's live API (HR-TOOL-03; CASE-021: on
KiCad 9.0.6 an `update_items` on 205 footprints moved them into one group and dropped properties) - that is why
the result of **place** and **all** is always opened as a file. Of KiCad's board API `push.py` calls `get_board`,
`name`, `get_project`, `get_nets`, `get_tracks`, `get_vias`, `begin_commit`, `create_items`, `push_commit`,
`drop_commit` - and a test reads the plugin's sources and fails when another call appears.

## Files

| File | What it is |
|---|---|
| `pcbx_kicad/__init__.py` | registers the button when KiCad loads the plugin |
| `pcbx_kicad/action.py` | the button (a `pcbnew.ActionPlugin`) and its windows (wx) |
| `pcbx_kicad/launcher.py` | finds ES, builds the command, starts the engine (and the push) in a process of its own, collects the result; standard library only |
| `pcbx_kicad/board_values.py` | the values of a board as the dialog shows them: asks `pcbx params` as a process, reads its one document, makes the rows; `--set` / `--reset` for a value of yours; standard library only |
| `pcbx_kicad/values_window.py` | the dialog *the values of this board* (wx): three pages, the reason in full, *Set my value*, *Reset to calculated* |
| `pcbx_kicad/areas.py` | the areas of a board as the dialog shows them: asks `pcbx area blocks / list / select / define / place / prove` as processes, makes the lists and the lines of a placement and of a proof; standard library only |
| `pcbx_kicad/areas_window.py` | the dialog *an area of this board* (wx): the area, its parts by ticks or picked on the schematic, *Place in the area*, the proof and its three ways on |
| `pcbx_kicad/lengths.py` | the length groups of a board as the dialog shows them: asks `pcbx tune groups / length / rules / run` as processes, makes the lines from their documents; standard library only |
| `pcbx_kicad/power_regions.py` | the supply rails of a board as the dialog shows them: asks `pcbx power layers / build / follow` as processes, makes the lines from their documents; standard library only |
| `pcbx_kicad/power_window.py` | the dialog *the supply rails of this board* (wx): the rails, the chosen one with its reason, *Build the regions on a copy*, *Follow the vias* |
| `pcbx_kicad/fan_out.py` | the inward fan-out of a board's ICs as the dialog shows it: asks `pcbx fanout table / run` as processes, makes the lines from their documents; standard library only |
| `pcbx_kicad/fan_out_window.py` | the dialog *the fan-out of this board's ICs* (wx): the ICs with their verdicts, the scope, *Fan out on a copy* |
| `pcbx_kicad/asking_window.py` | what the dialogs over one group of commands share (wx): a question to pcbx waited for by a timer, the names of the controls, closing |
| `pcbx_kicad/lengths_window.py` | the dialog *the lengths of this board* (wx): the groups, the chosen one with its reason, *Write the rules into a copy*, *Tune on a copy* |
| `pcbx_kicad/icon.png` | 24 x 24 toolbar icon (drawn by `make_icon.py`) |
| `push.py` | `python -m pcbx.plugin.push <run folder>`: the new tracks and vias of a route run into the open board through KiCad's IPC API; runs in the ES Python, never inside KiCad |
| `outline.py` | `python -m pcbx.plugin.outline <board> --width=W --height=H`: ONE rectangle on Edge.Cuts into a COPY of the project, for a board that has no outline; runs in the ES Python, never inside KiCad |
| `install.py` | prints the install commands |
| `pcbx_kicad/area_join.py` | the board-level job between the proven areas as the areas dialog shows it: asks `pcbx area join` as a process, makes the lines from its document; standard library only |
| `pcbx_kicad/area_chain.py` | the chain of proofs of the areas dialog: which copy is the working board, which areas are accepted, what *Take the last area back* returns to; asks nothing, standard library only |

## Tested, and not tested

**Tested by `pcbx/tests/test_plugin_shell.py` and `pcbx/tests/test_plugin_engine.py`** (KiCad 9.0.6, its Python
3.11.5, started through `pcbx.kicad.run_python`). These tests open no KiCad window, and the push talks to a STAND-IN
for KiCad in them, never to a running KiCad:

- the package imports in KiCad's Python and registers its action without an error; name, category, toolbar flag
  and icon file are set;
- from KiCad's Python the launcher starts `<repo>\.venv\Scripts\python.exe -m pcbx check` and `... rules` as a process
  of its own on a saved board; the exit code, the run folder and the report text come back; the board file is byte
  for byte what it was;
- **the plugin result is the CLI result**: `route` on `bench/boards/synth_led_2layer/route`, once started by the
  launcher from KiCad's Python and once typed as a command line, on two copies of the project: the two result
  boards have the same SHA-256; the input board is unchanged;
- the command of every action is the command line of pcbx, with `--time-limit` for route / place / all only;
- **Stop** ends the run WITHOUT a result: the engine is ended from outside and writes nothing more (a result on
  Stop is not built). The window's handler greys **Stop** and says *stopping ...*; then the status line and the
  first line of the text read *stopped by you after N s - NO result: ... nothing can be put into the open board*
  and never *done* for a run that had not finished - a run that had written its last file, `run.json`, before
  the stop reached it reads *stopped by you after N s - but the run had already finished, its result is whole:
  done ...*, and its push is live as after any run; the lines under the verdict list what the run folder holds;
  the push stays grey unless this run's own `run.json` and the result board it names are there. Held with a
  real `rules` run stopped through the launcher and through the window's own handler (the window built in
  KiCad's Python, never shown), and with a small process of the test's own over a run folder in each state:
  empty, stage files only, a board file without `run.json`, `run.json` without its board, a whole result, and
  a folder that held a former run (its files are never called this run's result; the button always takes a
  new folder). A run that ended by itself reads as before;
- the push, against the stand-in (it fails on every call that is not on the list above): it creates the tracks and
  vias that run.json names as new - KiCad's own item types (`kipy` Track / Via), the net and layer of each - in one
  commit, with the calls in their order; every coordinate and size is the whole number of nanometres of the value
  the result board names, rounded (the client library's own conversion cuts: 133.45 mm would lose a nanometre);
  it is refused, and creates nothing, for another board name, another project folder, another count of copper in
  the open board, a missing net, a run that moved parts, a board file saved again; `--dry-run` from the command
  line asks no KiCad;
- **a KiCad that answers but refuses** (the stand-in answers 'busy' at one call after the other - the open board, its
  project, its name, its tracks, its vias, its nets, the start of the commit, the creation, the commit itself): each
  time ONE sentence and exit code 5, nothing created, an open commit dropped first - and the sentence says so when
  the drop is refused too; **a KiCad that stops answering** after the connect: exit code 3 with a sentence of its
  own; no KiCad and no open board at the first request stay exit code 3; anything else stays exit code 4, the open
  commit dropped;
- the push is offered only after a `route` run that ended with a result and moved nothing; the button is live again
  after a push that did not go through and stays grey after one that did;
- the result window, built in KiCad's Python with wx but never shown: status line, report text, which buttons are
  enabled after a finished run;
- the ES folder is found through the link location, through `pcbx_home.txt` of a copied plugin and through
  `PCBX_HOME`; a missing board file, an unknown command and a missing ES folder give a plain message;
- `python -m pcbx.plugin.install` prints the commands and writes nothing (without `--kicad 9.0` it asks the
  installed KiCad for its version with `kicad-cli version`; with it, it starts nothing);
- the sources of `pcbx_kicad` call nothing of KiCad's API but `ActionPlugin`, `GetBoard` and `GetFileName`; no
  source under `pcbx/plugin` updates an item in place, touches a footprint, a pad or a zone, or saves a board;
- **the outline from a size** (`pcbx/tests/test_plugin_outline.py`; no KiCad window is opened). THE FUNCTION
  ALONE, on a board without an outline: the copy reads as ONE closed outline by pcbx's own reading - the check
  that stops **Place** and **All** passes on it -, its size is the entered one to 0.001 mm, the copy is the given
  file byte for byte plus the one new item, the given file and its folder are as they were; a size that is no
  positive number and a size smaller than the parts can stand on are refused with the reason and nothing is
  written; a board whose own Edge.Cuts is not empty is refused, while a loose line that a PART draws there is no
  outline - the rectangle is drawn and the stop passes; the bound is computed a second time by the test.
  THE LAUNCHER: the window's sentence for exit code 5 only over a run folder whose `run.json` says so, the offer
  only where the board itself has nothing on Edge.Cuts. THE BOX AND THE WINDOW, BUILT IN KiCad's PYTHON AND NEVER
  SHOWN: the offer's
  line is there only after such a stop and takes no room otherwise; the box says the bound, refuses through its
  own handler and stays, **Cancel** leaves the project folder as it was; with a drawn outline the window starts
  the same command line with the same time limit on the copy, and that run - a real `place` run - does not stop
  for the outline a second time.

- **the values of this board** (`pcbx/tests/test_plugin_values.py`; no KiCad window is opened). THE MODEL ALONE,
  without KiCad: a document of `pcbx params` becomes the rows of the three pages - a width that is the same on
  every layer is one row, layers that differ a row each; a value of yours is marked and says what was calculated;
  a value whose word stands elsewhere says where; the line of the owner's file behind a value is the one *Reset*
  names; the engine as a process: its one document is read whatever else it prints, and no document, a crash, a
  timeout, an engine that cannot be started and a board without a file are sentences, never exceptions.
  THE DIALOG, BUILT IN KiCad's PYTHON AND NEVER SHOWN, with a stand-in for the engine: it is there before pcbx
  has answered and says so; then every row of its three pages is filled in; a refused value leaves the list as it
  was and says why; a value that is taken is bold and counted; *Reset to calculated*; where pcbx cannot list the
  values a run can still be started; closing the dialog ends a question in flight.
  THE DIALOG AND THE ENGINE (the acceptance of F6-2), on a copy of `bench/boards/synth_led_2layer/route`: every
  field is filled in with its value and its reason; a run with no edit completes; ONE EDITED VALUE - a clearance,
  typed with a decimal comma - is taken, stands as one line in `<stem>.pcbx.yaml`, and the `rules` run that
  follows has it in `rules.json` with the net's `owner` mark and `owner_values`, no other net touched; a value
  below its floor is refused and the file stays; *Reset to calculated* takes the line out and the next run has
  pcbx's own value again; the table has every option of KiCadRoutingTools' dialog with its counterpart or the
  reason there is none (`pcbx/tests/test_params_krt.py` holds the table itself: every flag is one of the vendored
  tool's own, every default it names is in that tool's `routing_defaults.py`, every key is declared in pcbx's
  registry or belongs to a package of pcbx v2 that is not in the build yet); the board file is never written.

**In a real KiCad** this README claims nothing. What was done against a real KiCad 9.0.6, and what was not, stands,
each with its date and its result, in `results/verify/phase6_verification.md`: section 2 has the table of what was
tested inside the KiCad window and what was not, section 7 every try in a KiCad window with what it reached. Read
it before the first push into a board of your own, make that push on a COPY of the project, and look at the board
before you save it.

**Not held by the tests above** (whether a real KiCad was tried for it stands in that document):

- **the box for the outline's size in a real KiCad window: NOT VERIFIED BY AN AGENT.** No agent opens a KiCad
  window (the owner's word of 2026-12-04). That the line and its button appear under the verdict, that the box
  shows, takes what is typed, stays open on a refusal and closes on **Cancel**, and that the second window opens:
  nobody has seen any of it. What is held is the logic behind it, through the box's and the window's own handlers
  (see above). It stays so until the owner allows a window or tries it himself;
- **the dialog of the values in a real KiCad window: NOT VERIFIED BY AN AGENT** (no agent opens a KiCad window).
  That it appears after the choice of the command, takes a click on a row, a typed value and the buttons, and that
  **Run ...** then starts the run: nobody has seen it in KiCad. What is held is the dialog's own code through its
  handlers, built in KiCad's Python (see above); and the dialog was LOOKED AT once as a picture - shown far off
  the screen by a process of KiCad's Python, with the real values of a board, and drawn by Windows into a file
  (2026-12-07; no KiCad window, nothing on the screen);
- **a pcbx that does not answer the box**: when the box opens pcbx reads the board once (the least size), and
  again when it draws - a second or two on the boards tried. For that time the plugin waits in KiCad's own
  thread under the waiting cursor, and KiCad answers nothing; after 120 s at most the box says that pcbx did not
  answer and nothing was drawn. A pcbx that hangs there was not tried;
- **the push against a running KiCad**: a test must never connect to a KiCad that may be the user's own session. What
  the tests hold is everything up to the socket - the items are built with KiCad's own client library and handed to
  the stand-in. The client library hands back one entry per item whatever KiCad made of it; the push counts the
  entries and does not look into them: that KiCad keeps the net, the layer, the width and the position of every
  item is not checked by the push itself;
- **the push into a board of some size**: how long KiCad takes to create many items and to close the commit was not
  measured. The push waits 5 seconds for each answer; when one does not come in time it says so (exit code 3: *look
  at the board*, one Undo takes back what did go in), the button is live again, and a second press cannot lay the
  copper twice - the open board would hold more tracks and vias than the saved file, and the push is refused;
- with more than one KiCad running, the push talks to the one that answers on KiCad's default API socket; it is
  refused when that one has another board open;
- that KiCad 9 shows the button in its toolbar once the folder is linked (the registration call itself is tested);
- the windows as a person sees them: the choice of the command and of the time limit, the live log, the press on
  **Stop** (what follows it is tested through the window's handler, see above), the *Open* buttons, the push button
  and its question;
- a real run stopped in its last seconds, when its board file is already copied into the run folder and `run.json`
  is not yet written: the tests hold that state with a run folder they make themselves (it was measured outside
  the tests on 2026-12-04, twice, with `route` on synth_led_2layer: the board file was there, `run.json` was not);
- the behaviour with a board that has unsaved changes (the plugin can only say which saved file it uses; the push
  refuses when the count of tracks and vias differs, it cannot see a moved part that was not saved);
- closing KiCad, or the board, while pcbx runs: not tried. By the sources the run is a process of its own, and the
  window, when it is closed while the run goes on, asks *pcbx is still running. Stop it?* and ends the run on a
  yes; whether KiCad's own exit closes the window that way, or leaves the run going to its end or its time limit,
  is not known;
- place and all through the button on a board (their commands are tested as command lines; the runs themselves are
  the tests of `pcbx all` in `pcbx/tests/test_placer.py`);
- any system but Windows: the launcher has the paths for others, nothing was run there;
- KiCad 10: not installed on this PC. `pcbnew.ActionPlugin` is the SWIG interface, which KiCad calls deprecated in
  favour of the IPC API; the button would have to be registered as an IPC plugin there.
