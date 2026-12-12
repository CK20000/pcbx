"""
pcbx_kicad.areas_window - the dialog "an area of this board" (task C-603, F6-3).

The owner marks an AREA - a rule area named `pcbx:<id>` he drew in KiCad, or a box he types here - and says which
parts shall stand in it: the blocks and sheets he ticks, or the parts he picked on the schematic (KiCad selects their
footprints on the board; the button hands their paths to this dialog). pcbx then places exactly these parts inside
the area, on a COPY of the board, and says what it did.

  The area      the areas the saved board has - drawn on it, or kept in <stem>.pcbx_areas.json beside the project;
                or a new one: an id and a box "x1 y1 x2 y2" in mm (two opposite corners, board coordinates).
  Its parts     the tick lists of the board's blocks and sheets (`pcbx area blocks`), or "the parts selected in
                KiCad". "Which parts are these?" asks pcbx (`pcbx area select`) and shows them BEFORE anything is
                written.
  Place         `pcbx area define` writes the area with its selection into the area file beside the project (the
                ONE file this dialog has written - by the engine), then `pcbx area place` places the parts in a run
                folder of its own: the result is a copy to open, the open board and the board file stay as they are.
  The proof     follows a placement that stands, on the copy it wrote (`pcbx area prove`, a run folder of its own):
                the area AS IT IS DRAWN AND PLACED - every net of it laid inside its polygon, every net that leaves
                it ended on an exit on its edge, and KiCad's check adds no error. PROVEN: what was laid is shown and
                the result is a copy to open. NOT PROVEN: every open connection with its reason and the place where
                room is missing, and THREE WAYS ON, each a button the owner presses himself - "Nudge parts" (pcbx
                may move the parts that hem a path a little), "Let the area grow" (the area may become larger where
                room is missing), "The whole report" (it stays not proven: the account net by net). IT WAITS FOR
                VIAS (all that the proof lays is routed; pads of plane or region nets have no via yet): the nets
                and their pads are named, and the report is the only button - the fan-out and the power regions
                give those vias, not this dialog. "Prove the area" proves the chosen area on the saved board as
                it stands, without placing.

The dialog calculates nothing and asks pcbx for everything, each time as a process of its own that it does not wait
for inside KiCad (pcbx_kicad.areas, pcbx_kicad.board_values.Asking): a timer looks for the answer. The button shows
it NOT modal: KiCad stays usable while pcbx places and proves, and closing the dialog ends a question in flight.
Of KiCad's API nothing is used here (HR-TOOL-03).

OTHER PARTS ON THE AREA'S GROUND (D-079, task C-621) - parts that stand in the polygon without being among the parts
the owner named - are said BEFORE pcbx places or proves: how many, which, and the two ways on (tick them too; redraw
the box). pcbx is not asked for the placement or the proof then; the same button pressed once more, for the same area
and the same parts, goes on with these parts where they stand (`pause_for_guests`). No field is added and no value is
edited. After a proof the verdict says whether the area is sound as a giant IC (areas.soundness).

A PLACEMENT THAT DOES NOT STAND - a part found no place, or KiCad's check names an error the board did not have - is
said in ONE line with its reason, no proof follows it, and a sentence says what 'Prove the area' would then prove:
the SAVED board, on which these parts are not placed (areas.NO_PROOF_FOLLOWS).
A ROW THAT IS LONGER THAN ITS LIST - the sheets of a hierarchical project, a block with its sheet's path - can be
read whole: the three lists scroll sideways, and the row under the pointer is the list's tooltip (`show_row`).

EVERY CONTROL HAS A wx NAME (D-047, task C-723: for who drives the dialog from outside, as the GUI pass in an open
KiCad does): the dialog is `pcbx.areas` (NAME), a control `pcbx.areas.<its attribute>` - head, area_list, block_list,
sheet_list, id_field, box_field, layers_field, by_ticks, by_picked, which_button, parts_said, result, place_button,
prove_button, fanout_button, open_button, close_button - and the three ways on `pcbx.areas.way_buttons.<way>` (way: nudge, grow,
report). `wx.FindWindowByName(name, dialog)` finds it; `AreasDialog.named()` gives them all. A value set into a
control by wx sends no event: what a click does is a method here (`choose_area`, `tick`, `which_parts`, `place`,
`prove`, `take`).

THE BOARD-LEVEL JOB (task C-744): a proven area is a GIANT IC - once a proof HELD, `Join the areas on a copy`
(`join_button`, named `pcbx.areas.join_button` like the others; the method `join`) asks `pcbx area join` for the
board that proof wrote, held against the saved board, and shows what pcbx_kicad.area_join makes of its document:
the verdict first, a line an area (a giant IC, or open ground and why), a line an exit, the result board.

THE PROOFS ARE CHAINED (task C-745; the owner's F1: `the board is then a set of guaranteed-routable areas, and the
board-level job is connecting these giant ICs`). A proof that HELD - proven, KiCad's check adds no error, sound as a
giant IC - is ACCEPTED: the copy it wrote is THE WORKING BOARD from then on, and the next area is defined, placed and
proven on THAT board (`pcbx area ...` reads the area file beside the project it is given, and a proof writes the
whole area set into its own run folder - so the working board's file knows every accepted area as locked). The saved
board is the working board while nothing is accepted, and it is NEVER written. A proof that does not hold changes
nothing of what was accepted. Each row of the area list says RIGHT BEHIND THE AREA'S ID where the area stands (a
list is narrower than its longest row): `PROVEN, accepted (n of m on the working board)`, `NOT PROVEN: ...` /
`routed, WAITS FOR VIAS: ...` with the few words of why, or `not yet tried`. `Take the last area back` (`back_button`, named `pcbx.areas.back_button`; the method `take_back`) forgets
the area accepted last: the working board is the board before its proof - no file is deleted. `Join the areas on a
copy` runs on the working board: every accepted area is a giant IC there. An accepted area is not placed or proven
again before it is taken back. What the chain remembers is pcbx_kicad.area_chain (no wx).

KEEP THIS COPY ANYWAY (task C-746): a proof that did NOT hold wrote a board all the same - what it could lay. `Keep
this copy anyway` (`keep_button`, named `pcbx.areas.keep_button`; the method `keep`) goes on from that copy on the
owner's click: it is the working board, its area is `kept, NOT PROVEN` in the list - no giant IC: at the join it is
open ground, and what its proof laid goes on as ways out or is taken off. Nothing that was accepted changes, and
`Take the last area back` forgets a kept copy as it forgets an accepted area.

THE SECOND WAY IS SAID WHERE THE OWNER LOOKS (task C-747; his F1: `as a second way it shows the schematic so the owner
can pick parts there`): KiCad shows the schematic and selects the footprints of the symbols picked there (its
cross-probing); the button reads that selection ONCE, as the dialog opens. How it goes, and what does not work, is
areas.PICKED_HOW - the tooltip of the row's label `Its parts:` (`parts_label`: always live - Windows shows no tooltip
of a grey control, and with nothing picked the second choice is grey) and of the second choice (`by_picked`);
`Which parts are these?` with nothing ticked points there. No control is added, no name changes.
"""
import os
import time

import wx

from . import areas, fan_out, fan_out_window, launcher
from . import area_join                                  # (C-744; a line of its own: the line above is another record's too)
from . import area_chain                                 # (C-745; a line of its own)

EDGE = 8                 # px between the dialog's edge and what stands in it (as in the result window)
POLL_MS = 300            # how often the dialog looks whether pcbx has answered
SIZE = (1180, 760)       # px the dialog opens with: three lists side by side, the text of a result under them, two rows of buttons
LIST_HEIGHT = 230        # px of each of the three lists: about twelve rows
LIST_WIDTH = 120         # px a list asks for at least (C-744): its share of the dialog's width is the sizer's, 4 : 3 : 2 -
#                          not its longest row's, which squeezed the last list to nothing (such a row scrolls sideways)
BOX_WIDTH = 230          # px of the field for a typed box: four numbers with their decimals
READING = "pcbx is reading the saved board ..."
INTRO = ("Mark an area and the parts that shall stand in it: pcbx places exactly these parts inside the area, on a COPY of "
         "the board. An area is a rule area named pcbx:<id> drawn in KiCad, or a box typed here.")
NO_RESULT = "What pcbx says stands here."
NAME = "pcbx.areas"      # the dialog's wx name; a control's is NAME + "." + its attribute (D-047, see the module text)
CONTROLS = ("head", "area_list", "block_list", "sheet_list", "id_field", "box_field", "layers_field", "by_ticks", "by_picked",
            "which_button", "parts_said", "result", "place_button", "prove_button", "fanout_button", "open_button", "close_button")
FANOUT_LABEL = "Fan out for the pads that wait"     # C-741: live where a proof WAITS FOR VIAS - the fan-out dialog on its copy
#                        the attributes that are ONE control each; `way_buttons` holds one a way on
CONTROLS += ("join_button",)                           # C-744: the board-level job between the proven areas
JOIN_LABEL = "Join the areas on a copy"                # live once a proof HELD - `pcbx area join` on the board it wrote
CONTROLS += ("back_button",)                           # C-745: the chain of proofs
BACK_LABEL = "Take the last area back"                 # live where an area is accepted: the working board is the one before it
CONTROLS += ("keep_button",)                           # C-746: go on from the copy of a proof that did not hold
KEEP_LABEL = "Keep this copy anyway"                   # live after a proof that did not hold and wrote a board


class AreasDialog(wx.Dialog):
    """See the module text. `picked`: the symbol paths of the footprints selected in KiCad (the parts picked on the
    schematic). `engine`: who is asked - pcbx_kicad.areas, or a stand-in of a test."""

    def __init__(self, parent, board_path, picked=(), engine=areas, out=None):
        super().__init__(parent, title="pcbx - an area of this board", size=SIZE,
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        self.board_path, self.picked, self.engine, self.out = board_path, list(picked), engine, out
        self.lists = areas.Lists()
        self.area_rows, self.block_rows, self.sheet_rows = [], [], []
        self.asking, self.then = None, None
        self.parts, self.placed, self.result_board = None, None, None
        self.proof, self.proof_board, self.taken, self.before_proof = None, None, set(), []
        self.guests_seen = None                                       # what was said of an area's guests last (pause_for_guests)
        self.closed = False                                           # True once the dialog was closed (and went)
        self.head = wx.StaticText(self, label="")
        # a row longer than its list is not lost: the lists scroll sideways, and `show_row` makes the row under the
        # pointer the list's tooltip (the CHECKER, 2026-12-07: the sheets of a hierarchical project were cut)
        self.area_list = wx.ListBox(self, size=(LIST_WIDTH, LIST_HEIGHT), style=wx.LB_SINGLE | wx.LB_HSCROLL)
        self.block_list = wx.CheckListBox(self, size=(LIST_WIDTH, LIST_HEIGHT), style=wx.LB_HSCROLL)
        self.sheet_list = wx.CheckListBox(self, size=(LIST_WIDTH, LIST_HEIGHT), style=wx.LB_HSCROLL)
        self.id_field = wx.TextCtrl(self, size=(120, -1))
        self.box_field = wx.TextCtrl(self, size=(BOX_WIDTH, -1))
        self.layers_field = wx.TextCtrl(self, size=(120, -1), value=",".join(areas.LAYERS))
        self.by_ticks = wx.RadioButton(self, label="the blocks and sheets ticked here", style=wx.RB_GROUP)
        self.by_picked = wx.RadioButton(self, label=self.picked_label())
        self.by_picked.Enable(bool(self.picked))
        self.which_button = wx.Button(self, label="Which parts are these?")
        self.parts_said = wx.StaticText(self, label="")
        self.result = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, value=NO_RESULT)
        self.place_button = wx.Button(self, label="Place in the area")
        self.prove_button = wx.Button(self, label="Prove the area")
        self.prove_button.SetToolTip("pcbx proves the chosen area on the working board as it stands - your saved board while "
                                     "no area is accepted: every net of the area laid inside it, on a copy")
        self.way_buttons = {}
        for way in areas.WAYS:                                        # the three ways on from an area that is not proven
            self.way_buttons[way] = wx.Button(self, label=areas.WAY_LABELS[way])
            self.way_buttons[way].SetToolTip(areas.WAY_SAID[way])
            self.way_buttons[way].Enable(False)
        # C-741: where a proof waits for vias the owner is not sent to a terminal - the fan-out dialog opens on the COPY
        # the proof wrote, with the parts whose pads wait ticked (`fanout_class`: a test puts a stand-in there)
        self.fanout_button = wx.Button(self, label=FANOUT_LABEL)
        self.fanout_button.SetToolTip("the fan-out dialog on the copy this proof wrote: pin, stub and via for the parts whose "
                                      "pads wait for a via - then prove the area again on the board it writes")
        self.fanout_button.Enable(False)
        self.fanout_dialog = None
        self.open_button = wx.Button(self, label="Open the result folder")
        self.close_button = wx.Button(self, wx.ID_CANCEL, "Close")
        self.open_button.Enable(False)
        # C-744: a proven area is a giant IC - the board-level job between them (`pcbx area join`: v1's whole route stage
        # under their closure) on the COPY the last proof that held wrote, judged against the saved board as it came
        self.join_button = wx.Button(self, label=JOIN_LABEL)
        self.join_button.SetToolTip("the board-level job: what is left of the board is routed between the pins of the proven "
                                    "areas, on a copy - nothing inside a proven area changes (pcbx area join)")
        self.join_button.Enable(False)
        self.joinable, self.joined = "", None                        # the board of the last proof that held; the job's answer
        # C-745: the proofs are CHAINED - a proof that held is accepted, the copy it wrote is the working board, and the
        # next area is placed and proven on THAT board: `Join` then finds every accepted area as a giant IC
        self.chain = area_chain.Chain(board_path)
        self.back_button = wx.Button(self, label=BACK_LABEL)
        self.back_button.SetToolTip("the area that was accepted last goes: the working board is the board before its proof - "
                                    "your saved board, or the copy of the area before it; no file is deleted")
        self.back_button.Enable(False)
        # C-746: a proof that did NOT hold wrote what it could lay - on the owner's click that copy is the working board
        self.keep_button = wx.Button(self, label=KEEP_LABEL)
        self.keep_button.SetToolTip("the proof did not hold: go on from the copy it wrote all the same - what it laid stays; "
                                    "its area is no giant IC: open ground for the join")
        self.keep_button.Enable(False)
        self.SetName(NAME)
        for name, control in self.named().items():        # D-047: who drives the dialog finds each control by its name
            control.SetName(name)

        def column(title, control, below=None):
            sizer = wx.BoxSizer(wx.VERTICAL)
            sizer.Add(wx.StaticText(self, label=title), 0, wx.BOTTOM, EDGE // 2)
            sizer.Add(control, 1, wx.EXPAND)
            if below is not None:
                sizer.Add(below, 0, wx.EXPAND | wx.TOP, EDGE)
            return sizer

        typed = wx.FlexGridSizer(cols=2, vgap=EDGE // 2, hgap=EDGE)
        for label, field in (("id:", self.id_field), ("box x1 y1 x2 y2 (mm):", self.box_field), ("layers:", self.layers_field)):
            typed.Add(wx.StaticText(self, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            typed.Add(field, 0)
        three = wx.BoxSizer(wx.HORIZONTAL)
        three.Add(column("The area", self.area_list, typed), 4, wx.EXPAND | wx.RIGHT, EDGE)
        three.Add(column("Blocks", self.block_list), 3, wx.EXPAND | wx.RIGHT, EDGE)
        three.Add(column("Sheets", self.sheet_list), 2, wx.EXPAND)
        # C-747: HOW the second way goes, and what does not work - where the owner looks: the tooltip of the row's label
        # (always live: Windows shows no tooltip of a grey control, and with nothing picked the choice is grey) and of the choice
        self.parts_label = wx.StaticText(self, label="Its parts:")
        for control in (self.parts_label, self.by_picked):
            control.SetToolTip(areas.PICKED_HOW)
        how = wx.BoxSizer(wx.HORIZONTAL)
        how.Add(self.parts_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, EDGE)
        how.Add(self.by_ticks, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 2 * EDGE)
        how.Add(self.by_picked, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 2 * EDGE)
        how.Add(self.which_button, 0)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(self.place_button, 0, wx.RIGHT, EDGE)
        buttons.Add(self.prove_button, 0, wx.RIGHT, 3 * EDGE)
        for way in areas.WAYS:
            buttons.Add(self.way_buttons[way], 0, wx.RIGHT, EDGE)
        buttons.Add(self.fanout_button, 0, wx.RIGHT, EDGE)
        # C-744: TWO ROWS OF BUTTONS - what is done with the chosen AREA above, what is done with the BOARD below (the job
        # between the areas, the result folder, Close). One row of them all is wider than the dialog opens, and wx then
        # squeezes the last ones: `Close` was 0 px wide (seen 12-10; the test of the buttons' places holds it)
        board_row = wx.BoxSizer(wx.HORIZONTAL)
        board_row.Add(self.join_button, 0, wx.RIGHT, EDGE)
        board_row.Add(self.back_button, 0, wx.RIGHT, EDGE)
        board_row.Add(self.keep_button, 0, wx.RIGHT, EDGE)
        board_row.Add(self.open_button, 0, wx.LEFT, 2 * EDGE)
        board_row.AddStretchSpacer()
        board_row.Add(self.close_button, 0)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.head, 0, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(three, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, EDGE)
        sizer.Add(how, 0, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(self.parts_said, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, EDGE)
        sizer.Add(self.result, 1, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)
        sizer.Add(board_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)
        self.SetSizer(sizer)
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.area_list.Bind(wx.EVT_LISTBOX, lambda _event: self.choose_area(self.area_list.GetSelection()))
        for control in (self.area_list, self.block_list, self.sheet_list):
            control.Bind(wx.EVT_MOTION, lambda event, control=control: self.on_over(control, event))
        self.which_button.Bind(wx.EVT_BUTTON, lambda _event: self.which_parts())
        self.place_button.Bind(wx.EVT_BUTTON, lambda _event: self.place())
        self.prove_button.Bind(wx.EVT_BUTTON, lambda _event: self.prove())
        for way in areas.WAYS:
            self.way_buttons[way].Bind(wx.EVT_BUTTON, lambda _event, way=way: self.take(way))
        self.fanout_button.Bind(wx.EVT_BUTTON, lambda _event: self.fan_out())
        self.open_button.Bind(wx.EVT_BUTTON, lambda _event: self.open_result())
        self.join_button.Bind(wx.EVT_BUTTON, lambda _event: self.join())
        self.back_button.Bind(wx.EVT_BUTTON, lambda _event: self.take_back())
        self.keep_button.Bind(wx.EVT_BUTTON, lambda _event: self.keep())
        self.Bind(wx.EVT_BUTTON, self.on_leave, self.close_button)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.say_head(READING)
        self.ask(engine.start(board_path, "blocks"), self.got_blocks)

    def named(self):
        """Every control of the dialog under its wx name (D-047) -> {name: control}: `pcbx.areas.<attribute>`, and
        `pcbx.areas.way_buttons.<way>` for the three ways on."""
        controls = {name: getattr(self, name) for name in CONTROLS}
        for way in areas.WAYS:
            controls["way_buttons." + way] = self.way_buttons[way]
        return {NAME + "." + name: control for name, control in controls.items()}

    def on_over(self, control, event):
        """The pointer moves over one of the lists: the row under it is shown whole."""
        event.Skip()
        self.show_row(control, control.HitTest(event.GetPosition()))

    def show_row(self, control, index):
        """What the pointer over a row of a list does: the row's WHOLE text is the list's tooltip - a row longer than the
        list is wide is cut at its edge. Beside the rows the list has none. -> the text shown ("" for none)."""
        said = control.GetString(index) if 0 <= index < control.GetCount() else ""
        if said != (control.GetToolTipText() or ""):
            if said:
                control.SetToolTip(said)
            else:
                control.UnsetToolTip()
        return said

    # ------------------------------------------------------------------------------------------- asking pcbx
    def ask(self, asking, then):
        """Wait for a question to pcbx without holding KiCad: the timer looks for its end, `then(answer)` gets it."""
        self.asking, self.then = asking, then
        self.live()
        self.timer.Start(POLL_MS)

    def on_timer(self, _event):
        if self.asking is None or not self.asking.done():
            return
        asking, then = self.asking, self.then
        self.asking, self.then = None, None
        self.timer.Stop()
        then(asking.answer())
        self.live()

    def settle(self, seconds=600):
        """Let the question in flight (and those that follow it) end - the timer's work, done at once: for the tests of
        a dialog that is never shown. -> is nothing in flight any more?"""
        ends = time.time() + seconds
        while self.asking is not None and time.time() < ends:
            self.on_timer(None)
            if self.asking is not None:
                time.sleep(0.05)
        return self.asking is None

    def live(self):
        """The buttons act only while no question is in flight."""
        free = self.asking is None
        self.which_button.Enable(free)
        self.place_button.Enable(free)
        self.prove_button.Enable(free)
        for row in areas.ways_on(self.proof, self.taken):             # a way on is live for a proof that is not proven
            self.way_buttons[row["way"]].Enable(free and row["live"])
        self.join_button.Enable(free and self.joinable != "")                # C-744: a proof held and wrote its board
        self.back_button.Enable(free and bool(self.chain.steps))             # C-745: an area is accepted
        self.keep_button.Enable(free and self.keepable_board() != "")        # C-746: a proof did not hold and wrote a board
        self.fanout_button.Enable(free and self.waiting_board() != "")        # C-741: a proof that waits for vias

    # ------------------------------------------------------------------------------------------- what the board has
    def got_blocks(self, answer):
        self.blocks_answer = answer
        self.ask(self.engine.start(self.board_path, "list"), self.got_list)

    def got_list(self, answer):
        self.lists = areas.Lists(self.blocks_answer, answer)
        self.area_rows, self.block_rows, self.sheet_rows = self.lists.area_rows(), self.lists.block_rows(), self.lists.sheet_rows()
        self.area_list.Set(self.listed())
        self.block_list.Set([row["said"] for row in self.block_rows])
        self.sheet_list.Set([row["said"] for row in self.sheet_rows])
        lines = [INTRO] if not self.lists.said else ["pcbx could not read the board: " + "; ".join(self.lists.said)]
        lines += ["Note: " + str(text) for text in self.lists.notes[:3]]
        self.say_head("\n".join(lines))
        if len(self.area_rows) == 1:
            self.choose_area(0)

    def show_areas(self, chosen=None):
        """The list of the areas as `self.lists` has it now. The area `chosen` stays the chosen one; the fields, the
        ticks and the text below are not touched."""
        self.area_rows = self.lists.area_rows()
        self.area_list.Set(self.listed())
        index = next((number for number, row in enumerate(self.area_rows) if str(row["id"]) == str(chosen)), wx.NOT_FOUND)
        self.area_list.SetSelection(index)

    def listed(self):
        """The rows of the area list as they are shown (C-745): the area's id, WHERE IT STANDS in the chain of proofs -
        accepted, not proven and the few words of why, or not yet tried - and then its own words (the extent, the
        layers, the parts). The chain's words stand in front: a list is narrower than its longest row."""
        return [self.row_said(row) for row in self.area_rows]

    def row_said(self, row):
        """One row of the area list: `<id>  -  <where it stands>  -  <the rest of the area's own words>`."""
        name, own = str(row["id"]), str(row["said"])
        rest = own[len(name):] if own.startswith(name + "  -  ") else "  -  " + own
        return name + "  -  " + self.chain.status_said(row["id"]) + rest

    def relist(self):
        """The rows said anew - an area was accepted, tried or taken back: the chosen row stays the chosen one, the
        fields, the ticks and the text below are not touched."""
        chosen = self.area_list.GetSelection()
        self.area_list.Set(self.listed())
        if 0 <= chosen < len(self.area_rows):
            self.area_list.SetSelection(chosen)

    def say_head(self, sentence):
        self.head.SetLabel(sentence)
        self.head.Wrap(max(200, self.GetClientSize().GetWidth() - 2 * EDGE))
        self.Layout()

    def picked_label(self):
        count = len(self.picked)
        return ("the " + str(count) + (" part" if count == 1 else " parts") + " selected in KiCad (picked on the schematic)"
                if count else "the parts selected in KiCad (none is selected)")

    def choose_area(self, index):
        """An area of the list is chosen (what a click does): its id, its box and layers in the fields, its blocks
        and sheets ticked. -> the row."""
        if not 0 <= index < len(self.area_rows):
            return None
        row = self.area_rows[index]
        self.area_list.SetSelection(index)
        self.id_field.ChangeValue(str(row["id"]))
        xs, ys = [x for x, _y in row["polygon"]], [y for _x, y in row["polygon"]]
        self.box_field.ChangeValue(" ".join(areas.number(value) for value in (min(xs), min(ys), max(xs), max(ys))) if xs else "")
        self.layers_field.ChangeValue(",".join(row["layers"]) or ",".join(areas.LAYERS))
        chosen = row.get("selection") or {}
        self.block_list.SetCheckedItems([number for number, block in enumerate(self.block_rows) if block["id"] in (chosen.get("blocks") or [])])
        self.sheet_list.SetCheckedItems([number for number, sheet in enumerate(self.sheet_rows) if sheet["name"] in (chosen.get("sheets") or [])])
        self.parts, self.parts_shown = None, None
        self.parts_said.SetLabel(str(len(row["parts"])) + " parts stand in the area file for it" if row["parts"] else "")
        self.forget_proof()
        return row

    def tick(self, blocks=(), sheets=()):
        """Tick blocks and sheets by their names (what clicks do)."""
        self.block_list.SetCheckedItems([number for number, row in enumerate(self.block_rows) if row["id"] in blocks])
        self.sheet_list.SetCheckedItems([number for number, row in enumerate(self.sheet_rows) if row["name"] in sheets])
        self.by_ticks.SetValue(True)

    # ------------------------------------------------------------------------------------------- what is asked for
    def selection_words(self):
        """The words of the selection as it stands in the dialog now - by ticks, or by what was picked."""
        if self.by_picked.GetValue() and self.picked:
            return areas.selection(symbols=self.picked)
        return areas.selection(blocks=[self.block_rows[number]["id"] for number in self.block_list.GetCheckedItems()],
                               sheets=[self.sheet_rows[number]["name"] for number in self.sheet_list.GetCheckedItems()])

    def area_words(self):
        """(the words of `area define` for the area as it stands in the fields, "") or (None, why not)."""
        name = self.id_field.GetValue().strip()
        if not name:
            return None, "give the area an id (a short name: letters, digits, _ . -)"
        row = next((one for one in self.area_rows if str(one["id"]) == name), None)
        typed = self.box_field.GetValue().strip()
        if row is not None and typed == " ".join(areas.number(value) for value in self.extent_of(row)):
            corners = row["polygon"]                                  # the area as it is drawn: its own polygon, untouched
        else:
            corners, why = areas.typed_box(typed)
            if corners is None:
                return None, "the box of the area: " + why
        layers = ",".join(part.strip() for part in self.layers_field.GetValue().split(",") if part.strip())
        if not layers:
            return None, "name the copper layers the area may use (F.Cu,B.Cu)"
        return ["--id", name, "--polygon", areas.polygon_text(corners), "--layers", layers], ""

    @staticmethod
    def extent_of(row):
        xs, ys = [x for x, _y in row["polygon"]], [y for _x, y in row["polygon"]]
        return (min(xs), min(ys), max(xs), max(ys)) if xs else ()

    def say(self, lines):
        self.result.SetValue("\n".join(lines) if not isinstance(lines, str) else lines)

    # ------------------------------------------------------------------------------------------- which parts
    def which_parts(self):
        """'Which parts are these?': pcbx names the parts of the selection; nothing is written. -> was it asked?"""
        words = self.selection_words()
        if not words:
            self.parts_said.SetLabel("tick a block or a sheet - or select parts in KiCad before you press the pcbx button "
                                     "(how: rest the pointer on 'Its parts:')")
            return False
        self.parts_said.SetLabel("pcbx is naming the parts ...")
        self.ask(self.engine.start(self.chain.board(), "select", *words), self.got_parts)       # (C-745: the working board)
        return True

    def got_parts(self, answer):
        if not answer.ok:
            self.parts, self.parts_shown = None, "pcbx could not name the parts: " + (answer.said or "it gave no reason")
        else:
            self.parts = list(answer.result.get("parts") or [])
            fixed = list(answer.result.get("fixed") or [])
            self.parts_shown = (str(len(self.parts)) + (" part: " if len(self.parts) == 1 else " parts: ") + ", ".join(self.parts)
                                + ("   (" + str(len(fixed)) + " of them fixed: they keep their place)" if fixed else ""))
        self.parts_said.SetLabel(self.parts_shown)
        self.parts_said.Wrap(max(200, self.GetClientSize().GetWidth() - 2 * EDGE))
        self.Layout()

    # ------------------------------------------------------------------------------------------- place in the area
    def place(self):
        """'Place in the area': the area with its selection is written to the area file by pcbx, then pcbx places its
        parts in a run folder of its own. -> was it asked?"""
        words, why = self.area_words()
        if words is None:
            self.say(why)
            return False
        if self.chain.status(words[1])[0] in ("accepted", "kept"):   # C-745, C-746: it stands on the working board already
            self.say(self.accepted_said(words[1], "placed"))
            return False
        chosen = self.selection_words()
        row = next((one for one in self.area_rows if str(one["id"]) == words[1]), None)
        if not chosen and not (row and row["parts"]):
            self.say("say which parts shall stand in the area: tick a block or a sheet, or select parts in KiCad")
            return False
        self.placed, self.result_board = None, None
        self.forget_proof()
        self.open_button.Enable(False)
        self.area_id = words[1]
        if not chosen:                                                # the area file has the parts already: place them
            if self.pause_for_guests(self.lists.guests(self.area_id), "place", ()):
                return False
            return self.start_place(None)
        self.say("pcbx is writing the area " + self.area_id + " into the area file ...")
        # C-745: `area define` writes into the area file BESIDE THE PROJECT IT IS GIVEN - the working board's, where the
        # accepted areas stand as locked (the saved project's own file while nothing is accepted, as before)
        self.ask(self.engine.start(self.chain.board(), "define", *(words + chosen)), self.start_place)
        return True

    def pause_for_guests(self, guests, what, words):
        """D-079 (C-621): other parts stand on the area's ground. That is said ONCE before pcbx places or proves - how
        many, which, the two ways on - and pcbx is not asked; the same button (`what`: place, prove) pressed again for
        the same area, the same parts (`words`: the selection as it was asked) and the same guests goes on.
        -> was it said now (and nothing asked)?"""
        lines = areas.guests_lines(self.area_id, guests)
        key = (what, str(self.area_id), tuple(str(word) for word in words),
               tuple(sorted(str(row.get("ref")) for row in guests or [] if isinstance(row, dict))))
        if not lines or self.guests_seen == key:
            return False
        self.guests_seen = key
        self.say(lines + ["", areas.GUESTS_GO_ON[what]])
        return True

    def start_place(self, defined):
        if defined is not None and not defined.ok:
            self.say("pcbx did not take the area: " + (defined.said or "it gave no reason"))
            return False
        if defined is not None and self.lists.took((defined.result or {}).get("area"), areas.defined_guests(defined)):
            self.show_areas(self.area_id)                             # the area file has it now: the list says so
        if defined is not None and self.pause_for_guests(areas.defined_guests(defined), "place", self.selection_words()):
            return False                                              # said before anything is placed: the owner decides
        folder = self.out or launcher.default_out(self.board_path, "area_place_" + self.area_id)
        self.run_folder = folder
        self.say("pcbx is placing the parts of the area " + self.area_id + " ... (a copy of the board; this can take minutes)")
        self.ask(self.engine.start(self.chain.board(), "place", "--id", self.area_id, "--out", folder), self.got_placed)
        return True

    def got_placed(self, answer):
        self.placed = answer
        lines = areas.placed_lines(answer)
        self.say(lines)
        self.open_button.Enable(bool(answer.ok) and os.path.isdir(self.run_folder))
        self.result_board = areas.result_board(answer) or None
        if areas.stands(answer) and self.result_board:
            self.before_proof = lines + [""]                          # a placement that stands: its proof follows
            self.start_proof(self.result_board)
        elif answer.ok and not areas.stands(answer):                  # pcbx answered, and the placement does not stand:
            self.say(lines + ["", area_chain.NO_PROOF_FOLLOWS if self.chain.steps else areas.NO_PROOF_FOLLOWS])
            #                                                           what 'Prove the area' would prove now is said

    # ------------------------------------------------------------------------------------------- the proof
    def forget_proof(self):
        """Another area, or the same placed anew: the proof of before and the ways taken for it are no longer its."""
        self.proof, self.proof_board, self.taken, self.before_proof = None, None, set(), []
        self.live()

    def proof_folder(self, way=""):
        """The run folder of a proof - one for each way, so that what a way on gave stands beside what it came from."""
        if self.out:
            return self.out + "_prove" + ("_" + way if way else "")
        return launcher.default_out(self.board_path, "area_prove_" + self.area_id + ("_" + way if way else ""))

    def prove(self):
        """'Prove the area': the chosen area on the WORKING board as it stands (C-745: the saved board while no area is
        accepted, else the copy the last accepted proof wrote) - no placing. -> was pcbx asked?"""
        name = self.id_field.GetValue().strip()
        if not name:
            self.say("choose the area to prove (or give its id): pcbx proves the area as it stands on the saved board")
            return False
        if self.chain.status(name)[0] in ("accepted", "kept"):       # C-745, C-746: it stands on the working board already
            self.say(self.accepted_said(name, "proven"))
            return False
        self.forget_proof()
        self.area_id = name
        if self.pause_for_guests(self.lists.guests(name), "prove", ()):
            return False                                              # said before anything is proven: the owner decides
        return self.start_proof(self.chain.board())

    def start_proof(self, board, way=""):
        """Ask pcbx for the proof of the area on `board` (the copy `area place` wrote, or the saved board): as it is
        drawn and placed, or - `way` - with what the owner allowed: nudge, or grow (which holds the nudge)."""
        self.proof_board = board
        if way:
            self.taken.add(way)
        self.run_folder = self.proof_folder(way)
        how = {"": "as it is drawn and placed", "nudge": "and may nudge parts", "grow": "and may nudge parts and let the area grow"}[way]
        self.say(self.before_proof + ["pcbx is proving the area " + self.area_id + " " + how + " ... (every net of the area "
                                      "is laid inside it, on a copy; this can take minutes)"])
        self.ask(self.engine.start(board, "prove", *areas.prove_words(self.area_id, self.run_folder, nudge=way in ("nudge", "grow"),
                                                                     grow=way == "grow")), self.got_proof)
        return True

    def got_proof(self, answer):
        self.proof = answer
        lines = areas.proved_lines(answer)
        chained = self.chain_proof(answer, lines)                 # C-745: accepted onto the working board, or remembered
        ways = [row for row in areas.ways_on(answer, self.taken) if row["live"]]
        if areas.waits_for_vias(answer):                          # nothing is open: no nudge and no growth is a way on
            lines += ["", "'" + areas.WAY_LABELS["report"] + "' (the button below) names every pad that waits and "
                      "what the proof laid."]
            if areas.result_board(answer):                        # C-741: the fan-out from here, not from a terminal
                lines.append("'" + FANOUT_LABEL + "' opens the fan-out dialog on the copy this proof wrote, with the parts "
                             "of these pads ticked; prove the area again on the board the fan-out writes.")
        elif answer.ok and not areas.proven(answer) and ways:
            lines += ["", "THE WAYS ON (the buttons below):"] + ["  " + row["label"] + " - " + row["said"] for row in ways]
        self.say(self.before_proof + lines + chained)
        self.open_button.Enable(os.path.isdir(self.run_folder))

    def chain_proof(self, answer, lines):
        """C-745: a proof that HELD (pcbx_kicad.area_chain.accepts) is ACCEPTED - the copy it wrote is the working board
        from now on, and the board `Join the areas on a copy` runs on; any other proof is remembered for the list and
        changes nothing of what was accepted. -> the lines that say so under the verdict - none where nothing is
        accepted and this proof is not either: the text is then as it always was."""
        said = []
        if area_chain.accepts(answer, areas) and self.chain.accept(self.area_id, areas.result_board(answer), lines[0]):
            self.joinable = self.chain.board()
            said = ["", "ACCEPTED: the area " + str(self.area_id) + " stands on the working board now."] + self.chain.lines()
        else:
            self.chain.note(self.area_id, *area_chain.tried(answer, areas))
            if self.chain.steps:
                said = ["", "NOT ACCEPTED - nothing of what was accepted changes: the working board is still "
                        + self.chain.working_said() + "."]
            if area_chain.keepable(answer, areas):                    # C-746: what it laid is on the copy it wrote
                said = (said or [""]) + ["'" + KEEP_LABEL + "' goes on from the copy this proof wrote all the same: what it laid "
                                         "stays, and at the join the area is open ground - no giant IC."]
        self.relist()                                                 # the list says where the area stands now
        return said

    def accepted_said(self, name, done):
        """What is said where an area that STANDS IN THE CHAIN - accepted (C-745), or its copy kept (C-746) - is asked to
        be placed or proven again: pcbx is not asked."""
        state, place = self.chain.status(name)
        return ["the area " + str(name) + (" is PROVEN and accepted (" if state == "accepted" else " is kept, NOT PROVEN (")
                + str(place) + " of " + str(len(self.chain.steps))
                + " on the working board): it is not " + done + " again while it stands there.",
                "'" + BACK_LABEL + "' forgets the area that was accepted last (" + self.chain.steps[-1]["area"]
                + "); an area before it comes back once those after it are taken back."]

    def keepable_board(self):
        """The COPY the last proof wrote where that proof did NOT hold and its copy can be kept (C-746) - '' where no
        proof stands, it held, it names no board, or its area stands in the chain already."""
        if self.proof is None or not area_chain.keepable(self.proof, areas):
            return ""
        if self.chain.status(self.area_id)[0] in ("accepted", "kept"):
            return ""
        return areas.result_board(self.proof)

    def keep(self):
        """'Keep this copy anyway' (task C-746): the last proof did NOT hold, and the owner goes on from the copy it
        wrote: that copy is the working board, its area is `kept, NOT PROVEN` - no giant IC: at the join it is open
        ground, and what the proof laid goes on as ways out or is taken off (the engine's own reading). pcbx is not
        asked, nothing that was accepted changes. -> was it kept?"""
        board = self.keepable_board()
        if self.asking is not None or not board:
            return False
        name = str(self.area_id)
        if not self.chain.keep(name, board, areas.proved_lines(self.proof)[0]):
            return False
        self.joinable = self.chain.board()
        self.forget_proof()                                           # its ways on were for the board before this copy
        self.relist()
        self.say(["KEPT, NOT PROVEN: the copy the proof of " + name + " wrote is the working board now - what it laid stays.",
                  "At the join " + name + " is open ground, no giant IC: its copper goes on as ways out, or is taken off.", ""]
                 + self.chain.lines())
        self.live()
        return True

    def take_back(self):
        """'Take the last area back' (task C-745): the area that was accepted last is no longer accepted - the working
        board is the board its proof was asked for (the saved board, or the copy of the area before it). pcbx is not
        asked and no file is deleted: the copies stay in their run folders. -> the step that went ({"area", "board",
        "on", "said"}), None where nothing is accepted or a question is in flight."""
        if self.asking is not None or not self.chain.steps:
            return None
        step = self.chain.take_back()
        self.joinable = self.chain.board() if self.chain.steps else ""
        self.relist()
        self.say(["TAKEN BACK: the area " + step["area"] + (" is no longer accepted" if step["proven"] else "'s kept copy goes")
                  + " - the working board is "
                  + self.chain.working_said() + " again.", "The copy its proof wrote stays where it is: " + str(step["board"]),
                  ""] + self.chain.lines())
        self.live()
        return step

    def take(self, way):
        """One of the three ways on from a proof (what its button does): nudge and grow prove the area again on the
        board the proof was asked for, the report shows the whole account. -> was pcbx asked?"""
        if self.proof is None or not next((row["live"] for row in areas.ways_on(self.proof, self.taken) if row["way"] == way), False):
            return False
        if way == "report":
            self.say(areas.report_lines(self.proof))
            return False
        return self.start_proof(self.proof_board, way)

    fanout_class = fan_out_window.FanOutDialog                        # (a test's stand-in takes its place)

    def waiting_board(self):
        """The COPY a proof wrote whose pads wait for vias - '' where no proof waits (or it names no board)."""
        if self.proof is None or not areas.waits_for_vias(self.proof):
            return ""
        return areas.result_board(self.proof) or ""

    def fan_out(self):
        """'Fan out for the pads that wait' (task C-741): the fan-out dialog, NOT modal, on the copy the proof wrote, the
        parts whose pads wait for a via ticked (pcbx_kicad.fan_out.waiting_refs). -> the dialog, None where no proof
        waits. Nothing is fanned out here: the owner sees the verdicts first and presses 'Fan out on a copy' there."""
        board = self.waiting_board()
        if not board:
            return None
        self.fanout_dialog = self.fanout_class(self.GetParent(), board, refs=fan_out.waiting_refs(self.proof))
        self.fanout_dialog.Show()
        return self.fanout_dialog

    def open_result(self):
        if getattr(self, "run_folder", None) and os.path.isdir(self.run_folder):
            os.startfile(self.run_folder)

    # ------------------------------------------------------------------------------------------- the board-level job
    join_engine = area_join                                           # (a test's stand-in takes its place)

    def join_folder(self):
        """The run folder of the board-level job - the stage's own, beside the proofs'."""
        if self.out:
            return self.out + "_join"
        return launcher.default_out(self.board_path, "area_join")

    def join(self):
        """'Join the areas on a copy' (task C-744): `pcbx area join` on the board the last proof that held wrote - its
        area file lies beside it; every area that is locked, sound and proven there is a giant IC, every other is open
        ground and pcbx says why -, held against the SAVED board as it came (`--before`). -> was pcbx asked?"""
        if self.asking is not None or not self.joinable:
            return False
        self.run_folder = self.join_folder()
        self.open_button.Enable(False)
        self.say(["pcbx is joining the proven areas: what is left of the board is routed between their pins, on a copy ... "
                  "(v1's whole route stage under the areas' closure: as long as a route of the board)"])
        self.ask(self.join_engine.start(self.joinable, self.run_folder, before=self.board_path), self.got_joined)
        return True

    def got_joined(self, answer):
        self.joined = answer
        self.say(area_join.join_lines(answer))
        self.open_button.Enable(os.path.isdir(self.run_folder))

    # ------------------------------------------------------------------------------------------- leaving
    def give_up(self):
        """Nobody waits any more: the timer stops and a question in flight is ended."""
        self.timer.Stop()
        if self.asking is not None:
            self.asking.cancel()
            self.asking, self.then = None, None

    def on_leave(self, _event):
        """'Close': the same way out as the window's own close box."""
        self.Close()

    def on_close(self, _event):
        """The dialog goes: a question in flight is ended; shown modal it ends its loop, shown beside KiCad (the
        button shows it NOT modal, so that KiCad stays usable while pcbx works) it destroys itself."""
        self.give_up()
        self.closed = True
        if self.IsModal():
            self.EndModal(wx.ID_CANCEL)
        else:
            self.Destroy()                                            # wx takes the window away when it is idle next
