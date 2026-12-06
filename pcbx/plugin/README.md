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
   limit (`--time-limit`; at the limit pcbx stops cleanly and writes the best state it reached).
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
| `pcbx_kicad/icon.png` | 24 x 24 toolbar icon (drawn by `make_icon.py`) |
| `push.py` | `python -m pcbx.plugin.push <run folder>`: the new tracks and vias of a route run into the open board through KiCad's IPC API; runs in the ES Python, never inside KiCad |
| `outline.py` | `python -m pcbx.plugin.outline <board> --width=W --height=H`: ONE rectangle on Edge.Cuts into a COPY of the project, for a board that has no outline; runs in the ES Python, never inside KiCad |
| `install.py` | prints the install commands |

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
