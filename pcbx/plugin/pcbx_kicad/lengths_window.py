"""
pcbx_kicad.lengths_window - the dialog "the lengths of this board" (task C-737, F6 x F4).

The nets whose LENGTHS MUST AGREE - the two lines of a pair, a bus against its clock, the lanes of one port - are
found by pcbx on the saved board, each group with the tolerance pcbx calculated for it and the reason. This dialog
shows them and has pcbx do two things with them, each on a COPY:

  The groups    `pcbx tune groups`: a row a group - what it is, what its nets are held to, whether KiCad gets a rule
                for it, and WHERE IT STANDS ON THE BOARD AS ROUTED (C-743: inside, outside, a net that is not
                routed through - the document's own `account`) - and a row for every pair by name whose interface
                nobody names (no group, no rule). A board without a group says so in ONE line. ONE question:
                `pcbx tune length` is asked only for the nets the account does not count - those of a group that
                is held to nothing (no rule) - and for every net where the document has no account (an engine
                before C-742).
  A chosen row  in full: its nets with their lengths - each inside, too short or too long BY HOW MANY mm against
                the net its group is measured by; a leg of a lane with the sum over its lane -, the nets that are
                left out and why, the rule KiCad gets - and WHY THIS TOLERANCE: the engine's own sentence with its
                formula and its source (the interface's budget, the lane's share, the owner's limits). Nothing is
                edited here.
  The rules     "Write the rules into a copy" - `pcbx tune rules`: the groups' length and skew rules stand in the
                .kicad_dru of a COPY of the project, in a run folder of its own; KiCad's DRC of that copy judges the
                board under them.
  The tuning    "Tune on a copy" - `pcbx tune run`: the shorter nets of every group are lengthened by meanders on a
                COPY of the board and KiCad's DRC judges the result. THE VERDICT STANDS FIRST: every group inside -
                or what could not be brought inside and why (no room beside a stretch, a pair the project's own
                rules forbid to bend, a net that is not routed through, a finding of KiCad) -, then what was bent
                and by how much, KiCad's count before and after, the result board. "Every net of the run" shows
                the whole account: each net before, after, where it stands and the engine's reason.
                The box "locked tracks may be bent too" hands on `--locked`: a board pcbx routed has the tracks of
                its critical nets locked, and without it a locked track is left as it is.

WHERE A NET STANDS - inside or outside, by how many millimetres - is the engine's word: on the board as routed the
`account` of `tune groups`, after a tuning the run's document; the dialog shows both and reckons nothing
(pcbx_kicad.lengths).

The dialog calculates nothing and asks pcbx for everything, each time as a process of its own that it does not wait
for inside KiCad (pcbx_kicad.lengths, pcbx_kicad.board_values.Asking): a timer looks for the answer. The button shows
it NOT modal: KiCad stays usable while pcbx works, and closing the dialog ends a question in flight. The saved board
and the open board are never written; of KiCad's API nothing is used here (HR-TOOL-03).

EVERY CONTROL HAS A wx NAME (D-047): the dialog is `pcbx.lengths` (NAME), a control `pcbx.lengths.<its attribute>` -
head, group_list, detail, result, locked_box, rules_button, run_button, account_button, open_button, close_button.
`wx.FindWindowByName(name, dialog)` finds it; `LengthsDialog.named()` gives them all. A value set into a control by
wx sends no event: what a click does is a method here (`choose`, `write_rules`, `tune`, `show_account`).
"""
import os
import time

import wx

from . import launcher, lengths

EDGE = 8                 # px between the dialog's edge and what stands in it (as in the result window)
POLL_MS = 300            # how often the dialog looks whether pcbx has answered
SIZE = (1180, 760)       # px the dialog opens with: the list beside the chosen row's text, the result under them
LIST_HEIGHT = 250        # px of the list and of the text beside it: about thirteen rows
READING = "pcbx is reading the saved board ..."
COUNTING = "pcbx is counting the lengths of the groups' nets as KiCad's DRC counts them ..."
NO_ROW = "Choose a group: its nets, what they are held to and why stand here."
NO_RESULT = "What pcbx says of the rules and of the tuning stands here."
NAME = "pcbx.lengths"    # the dialog's wx name; a control's is NAME + "." + its attribute (D-047, see the module text)
CONTROLS = ("head", "group_list", "detail", "result", "locked_box", "rules_button", "run_button", "account_button",
            "open_button", "close_button")
RULES, RUN = "tune_rules", "tune_run"        # the run folders' names: <project folder>/pcbx_out/<name>_<time>


class LengthsDialog(wx.Dialog):
    """See the module text. `engine`: who is asked - pcbx_kicad.lengths, or a stand-in of a test; `out`: the run
    folders' common beginning (a test's; the button gives none: <project folder>/pcbx_out/tune_..._<time>)."""

    def __init__(self, parent, board_path, engine=lengths, out=None):
        super().__init__(parent, title="pcbx - the lengths of this board", size=SIZE,
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        self.board_path, self.engine, self.out = board_path, engine, out
        self.found, self.counted, self.rows = None, None, []
        self.asking, self.then = None, None
        self.written, self.tuned, self.run_folder = None, None, None
        self.closed = False                                           # True once the dialog was closed (and went)
        self.head = wx.StaticText(self, label="")
        # a row longer than the list is not lost: the list scrolls sideways and `show_row` makes the row under the
        # pointer its tooltip (as in the area dialog)
        self.group_list = wx.ListBox(self, size=(-1, LIST_HEIGHT), style=wx.LB_SINGLE | wx.LB_HSCROLL)
        self.detail = wx.TextCtrl(self, size=(-1, LIST_HEIGHT), style=wx.TE_MULTILINE | wx.TE_READONLY, value=NO_ROW)
        self.result = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, value=NO_RESULT)
        self.locked_box = wx.CheckBox(self, label="locked tracks of the groups' nets may be bent too")
        self.locked_box.SetToolTip("a board pcbx routed has the tracks of its critical nets locked: without this a locked "
                                   "track is left as it is (pcbx tune run --locked)")
        self.rules_button = wx.Button(self, label="Write the rules into a copy")
        self.rules_button.SetToolTip("pcbx writes the groups' length and skew rules into the .kicad_dru of a COPY of the "
                                     "project (pcbx tune rules)")
        self.run_button = wx.Button(self, label="Tune on a copy")
        self.run_button.SetToolTip("pcbx lengthens the shorter nets of every group by meanders on a COPY of the board, and "
                                   "KiCad's DRC judges the result (pcbx tune run)")
        self.account_button = wx.Button(self, label="Every net of the run")
        self.open_button = wx.Button(self, label="Open the result folder")
        self.close_button = wx.Button(self, wx.ID_CANCEL, "Close")
        self.account_button.Enable(False)
        self.open_button.Enable(False)
        self.SetName(NAME)
        for name, control in self.named().items():        # D-047: who drives the dialog finds each control by its name
            control.SetName(name)

        def column(title, control):
            sizer = wx.BoxSizer(wx.VERTICAL)
            sizer.Add(wx.StaticText(self, label=title), 0, wx.BOTTOM, EDGE // 2)
            sizer.Add(control, 1, wx.EXPAND)
            return sizer

        two = wx.BoxSizer(wx.HORIZONTAL)
        two.Add(column("The length groups of the saved board", self.group_list), 1, wx.EXPAND | wx.RIGHT, EDGE)
        two.Add(column("The chosen group", self.detail), 1, wx.EXPAND)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(self.rules_button, 0, wx.RIGHT, EDGE)
        buttons.Add(self.run_button, 0, wx.RIGHT, EDGE)
        buttons.Add(self.locked_box, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 3 * EDGE)
        buttons.Add(self.account_button, 0, wx.RIGHT, EDGE)
        buttons.Add(self.open_button, 0, wx.LEFT, 2 * EDGE)
        buttons.AddStretchSpacer()
        buttons.Add(self.close_button, 0)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.head, 0, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(two, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, EDGE)
        sizer.Add(self.result, 1, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)
        self.SetSizer(sizer)
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.group_list.Bind(wx.EVT_LISTBOX, lambda _event: self.choose(self.group_list.GetSelection()))
        self.group_list.Bind(wx.EVT_MOTION, lambda event: self.on_over(self.group_list, event))
        self.rules_button.Bind(wx.EVT_BUTTON, lambda _event: self.write_rules())
        self.run_button.Bind(wx.EVT_BUTTON, lambda _event: self.tune())
        self.account_button.Bind(wx.EVT_BUTTON, lambda _event: self.show_account())
        self.open_button.Bind(wx.EVT_BUTTON, lambda _event: self.open_result())
        self.Bind(wx.EVT_BUTTON, self.on_leave, self.close_button)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.say_head(READING)
        self.ask(engine.start(board_path, "groups"), self.got_groups)

    def named(self):
        """Every control of the dialog under its wx name (D-047) -> {name: control}: `pcbx.lengths.<attribute>`."""
        return {NAME + "." + name: getattr(self, name) for name in CONTROLS}

    def on_over(self, control, event):
        """The pointer moves over the list: the row under it is shown whole."""
        event.Skip()
        self.show_row(control, control.HitTest(event.GetPosition()))

    def show_row(self, control, index):
        """What the pointer over a row of the list does: the row's WHOLE text is the list's tooltip - a row longer than
        the list is wide is cut at its edge. Beside the rows the list has none. -> the text shown ("" for none)."""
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

    def has_groups(self):
        return bool(lengths.groups_of(self.found))

    def live(self):
        """The buttons act only while no question is in flight - and only on a board that has a group."""
        free = self.asking is None
        self.rules_button.Enable(free and self.has_groups())
        self.run_button.Enable(free and self.has_groups())
        self.locked_box.Enable(free and self.has_groups())
        self.account_button.Enable(free and self.tuned is not None and bool(self.tuned.ok))

    # ------------------------------------------------------------------------------------------- what the board has
    def say_head(self, sentence):
        self.head.SetLabel(sentence)
        self.head.Wrap(max(200, self.GetClientSize().GetWidth() - 2 * EDGE))
        self.Layout()

    def got_groups(self, answer):
        """`tune groups` has answered: the rows, the one line above them and the first row in full - its document says
        every net's length and where it stands (C-743). `tune length` is asked only for what the account does not
        count: the nets of a group that is held to nothing - and every net where the document has no account."""
        self.found = answer
        self.rows = lengths.group_rows(answer)
        self.group_list.Set([row["said"] for row in self.rows])
        self.say_head(lengths.head_line(answer))
        if not self.has_groups():                                     # no group (or no answer): nothing to count
            self.detail.SetValue(NO_ROW if self.rows else lengths.head_line(answer))
            return
        words = lengths.nets_words(answer)
        if lengths.account_of(answer):                                # C-743: ONE document says the lengths itself ...
            left = lengths.uncounted_nets(answer)                     # ... but of a group that is held to nothing (no rule)
            if not left:
                self.got_lengths(None)
                return
            words = lengths.nets_words(answer, left)
        self.detail.SetValue(COUNTING)
        self.ask(self.engine.start(self.board_path, "length", *words), self.got_lengths)

    def got_lengths(self, answer):
        """`tune length` has answered (None: it was not asked - the groups' document has its account): the first row is
        shown in full, with its nets' lengths."""
        self.counted = answer
        chosen = self.group_list.GetSelection()
        self.choose(chosen if chosen != wx.NOT_FOUND else 0)

    def choose(self, index):
        """A row of the list is chosen (what a click on it does): it is shown in full. -> the lines shown."""
        if not 0 <= index < len(self.rows):
            return []
        if self.group_list.GetSelection() != index:
            self.group_list.SetSelection(index)
        lines = lengths.detail_lines(self.rows[index], self.counted)
        if self.counted is not None and not self.counted.ok:
            lines += ["", "pcbx could not count the lengths: " + (self.counted.said or "it gave no reason")]
        self.detail.SetValue("\n".join(lines))
        return lines

    def say(self, lines):
        self.result.SetValue("\n".join(lines) if isinstance(lines, (list, tuple)) else str(lines))

    # ------------------------------------------------------------------------------------------- rules and tuning
    def folder_of(self, kind):
        """The run folder of a command - one for each, so that a tuning stands beside the rules written before it."""
        if self.out:
            return self.out + "_" + kind
        return launcher.default_out(self.board_path, kind)

    def write_rules(self):
        """'Write the rules into a copy': `pcbx tune rules` into a run folder of its own. -> was pcbx asked?"""
        if self.asking is not None or not self.has_groups():
            return False
        self.run_folder = self.folder_of(RULES)
        self.open_button.Enable(False)
        self.say("pcbx is writing the rules of the groups into a copy of the project ...")
        self.ask(self.engine.start(self.board_path, "rules", "--out", self.run_folder), self.got_rules)
        return True

    def got_rules(self, answer):
        self.written = answer
        self.say(lengths.rules_lines(answer))
        self.open_button.Enable(bool(answer.ok) and os.path.isdir(self.run_folder))

    def tune(self):
        """'Tune on a copy': `pcbx tune run` into a run folder of its own; KiCad judges the copy. -> was pcbx asked?"""
        if self.asking is not None or not self.has_groups():
            return False
        self.run_folder = self.folder_of(RUN)
        self.tuned = None
        self.open_button.Enable(False)
        words = ["--out", self.run_folder] + (["--locked"] if self.locked_box.GetValue() else [])
        self.say("pcbx is lengthening the shorter nets of every group on a copy of the board, and KiCad judges the result "
                 "... (this can take minutes)")
        self.ask(self.engine.start(self.board_path, "run", *words), self.got_run)
        return True

    def got_run(self, answer):
        self.tuned = answer
        self.say(lengths.run_lines(answer))
        self.open_button.Enable(os.path.isdir(self.run_folder))

    def show_account(self):
        """'Every net of the run': the whole account behind the verdict. -> the lines shown."""
        if self.tuned is None or not self.tuned.ok:
            return []
        lines = lengths.account_lines(self.tuned)
        self.say(lines)
        return lines

    def open_result(self):
        if self.run_folder and os.path.isdir(self.run_folder):
            os.startfile(self.run_folder)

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
