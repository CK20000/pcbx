"""
pcbx_kicad.power_window - the dialog "the supply rails of this board" (task C-741, F6 x F2).

  The rails     `pcbx power layers`: a row a supply rail - carried by a PLANE, a REGION or tracks, on which layer, its
                current, how many parts hang on it. A board that has no inner layer for a region, or no rail that
                needs one, says so in ONE line and offers neither button.
  A chosen rail in full beside the list: WHY it is carried so (pcbx's own sentence), its current with its basis, the
                width a track of it would need, what the board's own zones say of it; under it the copper layers
                with their roles and reasons.
  Build         "Build the regions on a copy" - `pcbx power build`: every region is shaped from the vias and
                through-hole pads of its rail, as wide everywhere as the current through it needs, on a COPY of the
                board in a run folder of its own; KiCad fills and judges the copy.
  Follow        "Follow the vias" - `pcbx power follow`: the regions the saved board has are shaped again after vias
                moved, came or went; no terminal that stood under its rail's copper is left bare.
  The result    THE VERDICT FIRST: every region stands - or pcbx's own sentences for what does not (a terminal that
                is not covered, a fill that is not one piece, a neck too narrow for its current, an error KiCad names
                anew) -, then a line a rail, the necks as measured on KiCad's fill, every terminal no region reaches
                with the cut that stops it, the rails that were not drawn and why.

The dialog calculates nothing (pcbx_kicad.power_regions makes its lines from the engine's documents) and writes
nothing; it is NOT modal, and closing it ends a question in flight (pcbx_kicad.asking_window).

EVERY CONTROL HAS A wx NAME (D-047): the dialog is `pcbx.power` (NAME), a control `pcbx.power.<its attribute>` - head,
rail_list, detail, result, build_button, follow_button, open_button, close_button. What a click does is a method here
(`choose`, `build`, `follow`).
"""
import os

import wx

from . import power_regions
from .asking_window import EDGE, READING, AskingDialog

SIZE = (1180, 760)       # px the dialog opens with: the list beside the chosen rail's text, the result under them
LIST_HEIGHT = 250        # px of the list and of the text beside it
NO_ROW = "Choose a rail: how it is carried and why stands here, and the copper layers under it."
NO_RESULT = "What pcbx says of the regions it built or re-shaped stands here."
BUILD, FOLLOW = "power_build", "power_follow"        # the run folders' names: <project folder>/pcbx_out/<name>_<time>


class PowerDialog(AskingDialog):
    """See the module text. `engine`: pcbx_kicad.power_regions, or a stand-in of a test."""

    NAME = "pcbx.power"
    CONTROLS = ("head", "rail_list", "detail", "result", "build_button", "follow_button", "open_button", "close_button")

    def __init__(self, parent, board_path, engine=power_regions, out=None):
        super().__init__(parent, "pcbx - the supply rails of this board", SIZE, board_path, engine, out)
        self.plan, self.rows, self.done = None, [], None
        self.head = wx.StaticText(self, label="")
        self.rail_list = wx.ListBox(self, size=(-1, LIST_HEIGHT), style=wx.LB_SINGLE | wx.LB_HSCROLL)
        self.detail = wx.TextCtrl(self, size=(-1, LIST_HEIGHT), style=wx.TE_MULTILINE | wx.TE_READONLY, value=NO_ROW)
        self.result = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, value=NO_RESULT)
        self.build_button = wx.Button(self, label="Build the regions on a copy")
        self.build_button.SetToolTip("pcbx shapes every region from the vias of its rail, on a COPY of the board; KiCad fills "
                                     "and judges it (pcbx power build)")
        self.follow_button = wx.Button(self, label="Follow the vias")
        self.follow_button.SetToolTip("pcbx shapes the regions the saved board has again, after vias moved, came or went - on a "
                                      "COPY (pcbx power follow)")
        self.open_button = wx.Button(self, label="Open the result folder")
        self.close_button = wx.Button(self, wx.ID_CANCEL, "Close")
        self.open_button.Enable(False)

        def column(title, control):
            sizer = wx.BoxSizer(wx.VERTICAL)
            sizer.Add(wx.StaticText(self, label=title), 0, wx.BOTTOM, EDGE // 2)
            sizer.Add(control, 1, wx.EXPAND)
            return sizer

        two = wx.BoxSizer(wx.HORIZONTAL)
        two.Add(column("The supply rails of the saved board", self.rail_list), 1, wx.EXPAND | wx.RIGHT, EDGE)
        two.Add(column("The chosen rail, and the copper layers", self.detail), 1, wx.EXPAND)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(self.build_button, 0, wx.RIGHT, EDGE)
        buttons.Add(self.follow_button, 0, wx.RIGHT, 3 * EDGE)
        buttons.Add(self.open_button, 0)
        buttons.AddStretchSpacer()
        buttons.Add(self.close_button, 0)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.head, 0, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(two, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, EDGE)
        sizer.Add(self.result, 1, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)
        self.SetSizer(sizer)
        self.rail_list.Bind(wx.EVT_LISTBOX, lambda _event: self.choose(self.rail_list.GetSelection()))
        self.rail_list.Bind(wx.EVT_MOTION, lambda event: self.on_over(self.rail_list, event))
        self.build_button.Bind(wx.EVT_BUTTON, lambda _event: self.build())
        self.follow_button.Bind(wx.EVT_BUTTON, lambda _event: self.follow())
        self.open_button.Bind(wx.EVT_BUTTON, lambda _event: self.open_result())
        self.Bind(wx.EVT_BUTTON, self.on_leave, self.close_button)
        self.begin()
        self.say_head(READING)
        self.ask(engine.start(board_path, "layers"), self.got_plan)

    def has_rails(self):
        """Has the board a rail pcbx carries by copper area - what the two buttons act on?"""
        return bool(power_regions.carried(self.plan))

    def live(self):
        """The buttons act only while no question is in flight - and only on a board with a rail for a region."""
        free = self.asking is None
        self.build_button.Enable(free and self.has_rails())
        self.follow_button.Enable(free and self.has_rails())

    def got_plan(self, answer):
        """`power layers` has answered: the rows, the one line above them, the first rail in full."""
        self.plan = answer
        self.rows = power_regions.rail_rows(answer)
        self.rail_list.Set([row["said"] for row in self.rows])
        self.say_head(power_regions.head_line(answer))
        if self.rows:
            self.choose(0)
        else:
            self.detail.SetValue("\n".join(power_regions.layer_lines(answer)) or power_regions.head_line(answer))

    def choose(self, index):
        """A row of the list is chosen (what a click on it does): the rail in full, the layers under it. -> the lines."""
        if not 0 <= index < len(self.rows):
            return []
        if self.rail_list.GetSelection() != index:
            self.rail_list.SetSelection(index)
        lines = power_regions.rail_lines(self.rows[index])
        layers = power_regions.layer_lines(self.plan)
        if layers:
            lines += ["", "THE COPPER LAYERS:"] + ["  " + line for line in layers]
        self.detail.SetValue("\n".join(lines))
        return lines

    def run(self, action, kind, working):
        if self.asking is not None or not self.has_rails():
            return False
        self.run_folder, self.done = self.folder_of(kind), None
        self.open_button.Enable(False)
        self.say(working)
        self.ask(self.engine.start(self.board_path, action, "--out", self.run_folder), lambda answer: self.got_done(answer, action))
        return True

    def build(self):
        """'Build the regions on a copy': `pcbx power build` into a run folder of its own. -> was pcbx asked?"""
        return self.run("build", BUILD, "pcbx is shaping the regions from their vias on a copy of the board, and KiCad fills and "
                                        "judges it ... (this can take minutes)")

    def follow(self):
        """'Follow the vias': `pcbx power follow` into a run folder of its own. -> was pcbx asked?"""
        return self.run("follow", FOLLOW, "pcbx is shaping the board's regions again after its vias, on a copy, and KiCad fills "
                                          "and judges it ... (this can take minutes)")

    def got_done(self, answer, action):
        self.done = answer
        self.say(power_regions.built_lines(answer, action))
        self.open_button.Enable(os.path.isdir(self.run_folder))
