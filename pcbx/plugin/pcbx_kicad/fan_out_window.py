"""
pcbx_kicad.fan_out_window - the dialog "the fan-out of this board's ICs" (task C-741, F6 x F3).

  The ICs       `pcbx fanout table`: a row an IC with its package, its pins and pitch and THE VERDICT - inward (its
                pins can have their vias under the body), inward with a via in the pad, by its exposed pad, dog-bone,
                outward. Every row is ticked; untick the parts that shall be left out. A board without an IC says so
                in ONE line and offers nothing.
  A chosen IC   in full beside the list: the verdict and WHY, in pcbx's own numbers (the pitch against the via and
                its clearance, the band the vias need against the room under the body), and what it was reckoned with.
  The scope     the owner's choice, each with what it means: the supply and ground pins (they reach their planes; the
                signal pins are the router's) - or every connected pin.
  Fan out       "Fan out on a copy" - `pcbx fanout run`: pin, stub under the body, via, for the ticked parts, on a COPY
                of the board in a run folder of its own; KiCad fills and judges the copy.
  The result    THE VERDICT FIRST: the pins that have their way and the vias - or pcbx's own sentences for what is not
                in order -, then, on KiCad's fill, which served pins stand ON THEIR PLANE, a line a part, every pin
                without a site with the test that failed (it leaves outward: v1's escape), what was taken back.

`board_path` is the saved board - or, from the area dialog, the COPY a proof wrote whose pads wait for vias (`refs`:
the parts those pads belong to; only they are ticked).

The dialog calculates nothing (pcbx_kicad.fan_out makes its lines from the engine's documents) and writes nothing; it
is NOT modal, and closing it ends a question in flight (pcbx_kicad.asking_window).

EVERY CONTROL HAS A wx NAME (D-047): the dialog is `pcbx.fanout` (NAME), a control `pcbx.fanout.<its attribute>` - head,
part_list, detail, scope_supply, scope_all, result, run_button, open_button, close_button. What a click does is a
method here (`choose`, `tick`, `fan`).
"""
import os

import wx

from . import fan_out
from .asking_window import EDGE, READING, AskingDialog

SIZE = (1180, 760)       # px the dialog opens with: the list beside the chosen IC's text, the result under them
LIST_HEIGHT = 250        # px of the list and of the text beside it
NO_ROW = "Choose an IC: its verdict and why stands here."
NO_RESULT = "What pcbx says of the fan-out stands here."
RUN = "fanout_run"       # the run folder's name: <project folder>/pcbx_out/fanout_run_<time>


class FanOutDialog(AskingDialog):
    """See the module text. `engine`: pcbx_kicad.fan_out, or a stand-in of a test; `refs`: the only parts that are
    ticked (the area dialog's: the parts whose pads wait for a via) - none given: every IC."""

    NAME = "pcbx.fanout"
    CONTROLS = ("head", "part_list", "detail", "scope_supply", "scope_all", "result", "run_button", "open_button", "close_button")

    def __init__(self, parent, board_path, engine=fan_out, out=None, refs=()):
        super().__init__(parent, "pcbx - the fan-out of this board's ICs", SIZE, board_path, engine, out)
        self.table, self.rows, self.made = None, [], None
        self.refs = [str(ref) for ref in refs]
        self.head = wx.StaticText(self, label="")
        self.part_list = wx.CheckListBox(self, size=(-1, LIST_HEIGHT), style=wx.LB_HSCROLL)
        self.detail = wx.TextCtrl(self, size=(-1, LIST_HEIGHT), style=wx.TE_MULTILINE | wx.TE_READONLY, value=NO_ROW)
        self.scope_supply = wx.RadioButton(self, label="the supply and ground pins", style=wx.RB_GROUP)
        self.scope_all = wx.RadioButton(self, label="every connected pin")
        self.scope_supply.SetToolTip(fan_out.SCOPE_SAID["supply"])
        self.scope_all.SetToolTip(fan_out.SCOPE_SAID["all"])
        self.scope_supply.SetValue(True)
        self.result = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, value=NO_RESULT)
        self.run_button = wx.Button(self, label="Fan out on a copy")
        self.run_button.SetToolTip("pcbx lays pin, stub under the body and via for the ticked parts on a COPY of the board; "
                                   "KiCad fills and judges it (pcbx fanout run)")
        self.open_button = wx.Button(self, label="Open the result folder")
        self.close_button = wx.Button(self, wx.ID_CANCEL, "Close")
        self.open_button.Enable(False)

        def column(title, control):
            sizer = wx.BoxSizer(wx.VERTICAL)
            sizer.Add(wx.StaticText(self, label=title), 0, wx.BOTTOM, EDGE // 2)
            sizer.Add(control, 1, wx.EXPAND)
            return sizer

        two = wx.BoxSizer(wx.HORIZONTAL)
        two.Add(column("The ICs of the board (ticked: fanned out)", self.part_list), 1, wx.EXPAND | wx.RIGHT, EDGE)
        two.Add(column("The chosen IC", self.detail), 1, wx.EXPAND)
        how = wx.BoxSizer(wx.HORIZONTAL)
        how.Add(wx.StaticText(self, label="Which pins:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, EDGE)
        how.Add(self.scope_supply, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 2 * EDGE)
        how.Add(self.scope_all, 0, wx.ALIGN_CENTER_VERTICAL)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(self.run_button, 0, wx.RIGHT, 3 * EDGE)
        buttons.Add(self.open_button, 0)
        buttons.AddStretchSpacer()
        buttons.Add(self.close_button, 0)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.head, 0, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(two, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, EDGE)
        sizer.Add(how, 0, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(self.result, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)
        sizer.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)
        self.SetSizer(sizer)
        self.part_list.Bind(wx.EVT_LISTBOX, lambda _event: self.choose(self.part_list.GetSelection()))
        self.part_list.Bind(wx.EVT_CHECKLISTBOX, lambda _event: self.live())
        self.part_list.Bind(wx.EVT_MOTION, lambda event: self.on_over(self.part_list, event))
        self.run_button.Bind(wx.EVT_BUTTON, lambda _event: self.fan())
        self.open_button.Bind(wx.EVT_BUTTON, lambda _event: self.open_result())
        self.Bind(wx.EVT_BUTTON, self.on_leave, self.close_button)
        self.begin()
        self.say_head(READING)
        self.ask(engine.start(board_path, "table"), self.got_table)

    def ticked(self):
        """The references of the ticked rows, in the list's order."""
        return [self.rows[index]["ref"] for index in self.part_list.GetCheckedItems() if 0 <= index < len(self.rows)]

    def live(self):
        """The button acts only while no question is in flight - and only with a part ticked."""
        self.run_button.Enable(self.asking is None and bool(self.ticked()))

    def got_table(self, answer):
        """`fanout table` has answered: the rows - all ticked, or the parts that were handed in -, the first in full."""
        self.table = answer
        self.rows = fan_out.part_rows(answer)
        self.part_list.Set([row["said"] for row in self.rows])
        wanted = [index for index, row in enumerate(self.rows) if not self.refs or row["ref"] in self.refs]
        self.part_list.SetCheckedItems(wanted)
        head = fan_out.head_line(answer)
        missing = [ref for ref in self.refs if ref not in [row["ref"] for row in self.rows]]
        if missing and answer.ok:                                     # a pad that waits belongs to a part that is no IC
            head += " Not an IC of this board, and not fanned out: " + ", ".join(missing) + "."
        self.say_head(head)
        if self.rows:
            self.choose(wanted[0] if wanted else 0)

    def tick(self, refs):
        """Tick exactly these parts (what the clicks on the list's boxes do). -> the parts that are ticked now."""
        self.part_list.SetCheckedItems([index for index, row in enumerate(self.rows) if row["ref"] in list(refs)])
        self.live()
        return self.ticked()

    def choose(self, index):
        """A row of the list is chosen (what a click on it does): the IC in full. -> the lines shown."""
        if not 0 <= index < len(self.rows):
            return []
        if self.part_list.GetSelection() != index:
            self.part_list.SetSelection(index)
        lines = fan_out.part_lines(self.rows[index])
        self.detail.SetValue("\n".join(lines))
        return lines

    def scope(self):
        return "all" if self.scope_all.GetValue() else "supply"

    def fan(self):
        """'Fan out on a copy': `pcbx fanout run` for the ticked parts into a run folder of its own. -> was pcbx asked?"""
        chosen = self.ticked()
        if self.asking is not None or not chosen:
            return False
        self.run_folder, self.made = self.folder_of(RUN), None
        self.open_button.Enable(False)
        refs = [] if len(chosen) == len(self.rows) else chosen        # every IC: the command's own default, no list
        self.say("pcbx is laying pin, stub and via for " + str(len(chosen)) + (" part" if len(chosen) == 1 else " parts")
                 + " on a copy of the board, and KiCad fills and judges it ... (this can take minutes)")
        self.ask(self.engine.start(self.board_path, "run", *fan_out.run_words(self.run_folder, self.scope(), refs)), self.got_made)
        return True

    def got_made(self, answer):
        self.made = answer
        self.say(fan_out.fanned_lines(answer))
        self.open_button.Enable(os.path.isdir(self.run_folder))
