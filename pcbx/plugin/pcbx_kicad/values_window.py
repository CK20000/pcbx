"""
pcbx_kicad.values_window - the dialog "the values of this board" (task C-602, F6-2).

Before a run the plugin shows what pcbx will work with - and nothing has to be typed:

  * page "This board": every value pcbx calculated for the saved board - widths, clearances, vias per net, the
    currents behind them, the manufacturing minima - each with where it comes from and WHY. A value in bold is YOURS.
  * page "pcbx's own numbers": the knowledge base and the named numbers of the engine, read-only, with their reasons.
  * page "KiCadRoutingTools' options": for each field of that tool's dialog, what stands for it in pcbx or why
    nothing does.

Under the list: the reason of the selected row in full; a field for YOUR value and "Reset to calculated". The engine
decides whether a value is taken (pcbx_kicad.board_values): one that is below its floor, no number, or not a value of
one board is not, and the line beside the field says why - the list stays as it was. A value that is taken is one line
in <stem>.pcbx.yaml beside your project; the run you start then honours it and its report marks it.

pcbx answers as a process of its own, and on a large board that takes a while: the dialog is there at once, says
that pcbx is reading the board, and fills when the answer has come (a timer looks for it; KiCad stays usable).
"Run ..." closes the dialog with wx.ID_OK and the plugin starts the command as ever - also while the list is still
being read, and where pcbx could not list its values: a run does not need the list. "Close" starts nothing.
Of KiCad's API nothing is used here; the open board is never changed (HR-TOOL-03).

EVERY CONTROL HAS A wx NAME (D-047: for who drives the dialog from outside, as the GUI pass in an open KiCad does):
the dialog is `pcbx.values` (NAME), a control `pcbx.values.<its attribute>` - head, book, only_mine, detail, field,
set_button, reset_button, said, run_button, close_button - and the controls each page has of its own
`pcbx.values.filters.<view>` and `pcbx.values.lists.<view>` (view: board, own, krt). `wx.FindWindowByName(name,
dialog)` finds it; `ValuesDialog.named()` gives them all. A value set into a control by wx sends no event: what a
click does is a method here (`select`, `set_value`, `reset`).
"""
import time

import wx

from . import board_values

EDGE = 8                 # px between the dialog's edge and what stands in it (as in the result window)
POLL_MS = 300            # how often the dialog looks whether pcbx has answered
DETAIL_HEIGHT = 130      # px of the text under the list: the reason of one row in full (six lines)
FIELD_WIDTH = 160        # px of the field for the owner's value: a number with its digits, or a short list
SIZE = (1180, 720)       # px the dialog opens with: the reason column is readable without scrolling sideways
REFUSED = (170, 30, 30)  # the colour of the line that says why a value was not taken (a dark red)
PAGES = ((board_values.BOARD, "This board"), (board_values.OWN, "pcbx's own numbers"),
         (board_values.KRT, "KiCadRoutingTools' options"))
# the columns of each page with their widths in px; the LAST one takes the room that is left (never less than its own)
COLUMNS = {board_values.BOARD: (("What", 320), ("For", 180), ("Value", 80), ("Unit", 45), ("From", 150), ("Why", 300)),
           board_values.OWN: (("What", 330), ("For", 60), ("Value", 90), ("Unit", 45), ("From", 150), ("Why", 300)),
           board_values.KRT: (("Tab", 85), ("Its option", 200), ("Its default", 90), ("In pcbx", 290), ("What pcbx does", 300))}
SCROLLBAR = 24           # px kept free for the list's own scrollbar when the last column is sized to the room that is left
NAME = "pcbx.values"     # the dialog's wx name; a control's is NAME + "." + its attribute (D-047, see the module text)
CONTROLS = ("head", "book", "only_mine", "detail", "field", "set_button", "reset_button", "said", "run_button",
            "close_button")   # the attributes that are ONE control each; `filters` and `lists` hold one a page
READING = "pcbx is reading the saved board ..."
SELECT_A_ROW = "Select a row: its reason is shown here in full."


def cells(view, row):
    """The texts of one row of a page, in the order of its columns."""
    if view == board_values.KRT:
        return (row["tab"], row["option"], row["default_said"], row["pcbx"], row["says"])
    return (row["what"], row["scope"], row["value"], row["unit"],
            board_values.ORIGIN_SAID.get(row["origin"], row["origin"]), row["reason"])


class ValuesList(wx.ListCtrl):
    """A list that asks for its texts row by row: two thousand values cost nothing."""

    def __init__(self, parent, view):
        super().__init__(parent, style=wx.LC_REPORT | wx.LC_VIRTUAL | wx.LC_SINGLE_SEL | wx.LC_HRULES)
        self.view, self.rows = view, []
        for index, (title, width) in enumerate(COLUMNS[view]):
            self.InsertColumn(index, title, width=width)
        self.yours = wx.ItemAttr() if hasattr(wx, "ItemAttr") else wx.ListItemAttr()
        self.yours.SetFont(self.GetFont().Bold())
        self.Bind(wx.EVT_SIZE, self.on_size)

    def on_size(self, event):
        event.Skip()
        self.fit_last_column()

    def fit_last_column(self):
        """The last column (the reason) takes the room the others leave: no sideways scrolling while the dialog is
        wide enough; its text in full stands under the list anyway."""
        widths = [width for _title, width in COLUMNS[self.view]]
        room = self.GetClientSize().GetWidth() - sum(widths[:-1]) - SCROLLBAR
        self.SetColumnWidth(len(widths) - 1, max(widths[-1], room))

    def show(self, rows):
        self.rows = list(rows)
        self.SetItemCount(len(self.rows))
        self.Refresh()

    def OnGetItemText(self, item, column):
        return str(cells(self.view, self.rows[item])[column])

    def OnGetItemAttr(self, item):
        return self.yours if self.rows[item].get("owner") else None

    def chosen(self):
        """The row that is selected, or None."""
        index = self.GetFirstSelected()
        return self.rows[index] if 0 <= index < len(self.rows) else None


class ValuesDialog(wx.Dialog):
    """See the module text. `answer`: an Answer that is there already; else `asking` (or a question the dialog starts
    itself) is waited for by the timer. `engine`: who is asked - pcbx_kicad.board_values, or a stand-in of a test."""

    def __init__(self, parent, board_path, action, answer=None, asking=None, engine=board_values):
        super().__init__(parent, title="pcbx " + action + " - the values of this board", size=SIZE,
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        self.board_path, self.action, self.engine = board_path, action, engine
        self.answer = board_values.Answer()
        self.asking, self.then = None, None
        self.head = wx.StaticText(self, label="")
        self.book = wx.Notebook(self)
        self.lists, self.filters = {}, {}
        self.only_mine = None
        for view, title in PAGES:
            page = wx.Panel(self.book)
            row = wx.BoxSizer(wx.HORIZONTAL)
            row.Add(wx.StaticText(page, label="Show the rows that hold:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, EDGE)
            self.filters[view] = wx.TextCtrl(page)
            row.Add(self.filters[view], 1, wx.RIGHT, EDGE)
            if view == board_values.BOARD:
                self.only_mine = wx.CheckBox(page, label="only my values")
                row.Add(self.only_mine, 0, wx.ALIGN_CENTER_VERTICAL)
                self.only_mine.Bind(wx.EVT_CHECKBOX, lambda _event: self.fill(board_values.BOARD))
            self.lists[view] = ValuesList(page, view)
            sizer = wx.BoxSizer(wx.VERTICAL)
            sizer.Add(row, 0, wx.EXPAND | wx.ALL, EDGE)
            sizer.Add(self.lists[view], 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)
            page.SetSizer(sizer)
            self.book.AddPage(page, title)
            self.filters[view].Bind(wx.EVT_TEXT, lambda _event, view=view: self.fill(view))
            self.lists[view].Bind(wx.EVT_LIST_ITEM_SELECTED, lambda _event: self.show_chosen())
        self.detail = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, DETAIL_HEIGHT))
        self.field = wx.TextCtrl(self, size=(FIELD_WIDTH, -1), style=wx.TE_PROCESS_ENTER)
        self.set_button = wx.Button(self, label="Set my value")
        self.reset_button = wx.Button(self, label="Reset to calculated")
        self.said = wx.StaticText(self, label="")
        self.run_button = wx.Button(self, wx.ID_OK, "Run " + action)
        self.close_button = wx.Button(self, wx.ID_CANCEL, "Close")
        self.SetName(NAME)
        for name, control in self.named().items():        # D-047: who drives the dialog finds each control by its name
            control.SetName(name)
        edit = wx.BoxSizer(wx.HORIZONTAL)
        edit.Add(wx.StaticText(self, label="Your value:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, EDGE)
        edit.Add(self.field, 0, wx.RIGHT, EDGE)
        edit.Add(self.set_button, 0, wx.RIGHT, EDGE)
        edit.Add(self.reset_button, 0, wx.RIGHT, 2 * EDGE)
        edit.Add(self.said, 1, wx.ALIGN_CENTER_VERTICAL)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.AddStretchSpacer()
        buttons.Add(self.run_button, 0, wx.RIGHT, EDGE)
        buttons.Add(self.close_button, 0)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.head, 0, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(self.book, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, EDGE)
        sizer.Add(self.detail, 0, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(edit, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, EDGE)
        sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, EDGE)
        self.SetSizer(sizer)
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.set_button.Bind(wx.EVT_BUTTON, lambda _event: self.set_value(self.field.GetValue()))
        self.field.Bind(wx.EVT_TEXT_ENTER, lambda _event: self.set_value(self.field.GetValue()))
        self.reset_button.Bind(wx.EVT_BUTTON, lambda _event: self.reset())
        self.book.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self.on_page)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Bind(wx.EVT_BUTTON, self.on_leave, self.run_button)
        self.Bind(wx.EVT_BUTTON, self.on_leave, self.close_button)
        if answer is not None:
            self.first_answer(answer)
        else:
            self.say_head(READING)
            self.show_chosen()
            self.ask(asking if asking is not None else engine.start_read(board_path), self.first_answer)

    def named(self):
        """Every control of the dialog under its wx name (D-047) -> {name: control}: `pcbx.values.<attribute>`, and
        `pcbx.values.filters.<view>` / `pcbx.values.lists.<view>` for the two controls each page has of its own."""
        controls = {name: getattr(self, name) for name in CONTROLS}
        for view, _title in PAGES:
            controls["filters." + view] = self.filters[view]
            controls["lists." + view] = self.lists[view]
        return {NAME + "." + name: control for name, control in controls.items()}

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
        """Let the question in flight end - the timer's work, done at once (the tests of a dialog that is never
        shown call this; a shown dialog never does). -> is nothing in flight any more?"""
        ends = time.time() + seconds
        while self.asking is not None and time.time() < ends:
            self.on_timer(None)
            if self.asking is not None:
                time.sleep(0.05)
        return self.asking is None

    def first_answer(self, answer):
        if answer.ok:
            self.refill(answer)
            return
        self.say_head("pcbx could not list the values of this board: " + (answer.said or "it gave no reason")
                      + "\nA run does not need the list: 'Run " + self.action + "' starts it with what pcbx calculates.")
        self.show_chosen()

    # ------------------------------------------------------------------------------------------- what is shown
    def view(self):
        return PAGES[max(0, self.book.GetSelection())][0]

    def say_head(self, sentence):
        self.head.SetLabel(sentence)
        self.head.Wrap(max(200, self.GetClientSize().GetWidth() - 2 * EDGE))
        self.Layout()

    def refill(self, answer):
        """Show an answer of the engine: the three lists, the line above them."""
        self.answer = answer
        count, mine = answer.counts()
        head = (str(count) + " values pcbx calculated for the saved board" + (", " + str(mine) + " of them yours" if mine else "")
                + " - nothing has to be typed. Select a row to read why; a value of yours is written to the user file beside "
                  "the project and every run honours it.")
        self.say_head("\n".join([head] + ["Note: " + text for text in answer.warnings[:3]]))
        for view, _title in PAGES:
            self.fill(view)
        self.show_chosen()

    def fill(self, view):
        only = bool(self.only_mine.GetValue()) if view == board_values.BOARD and self.only_mine is not None else False
        self.lists[view].show(self.answer.rows(view, text=self.filters[view].GetValue(), only_owner=only))
        if view == self.view():
            self.show_chosen()

    def rows_shown(self, view=None):
        return list(self.lists[view or self.view()].rows)

    def select(self, index, view=None):
        """Select a row of a page (what a click does) -> the row."""
        view = view or self.view()
        self.book.SetSelection([name for name, _title in PAGES].index(view))
        self.lists[view].Select(index)
        self.lists[view].EnsureVisible(index)
        self.show_chosen()
        return self.lists[view].chosen()

    def chosen(self):
        return self.lists[self.view()].chosen()

    def show_chosen(self):
        """The reason of the selected row in full; the field with its value; the buttons live where they can act."""
        row = self.chosen()
        self.detail.SetValue("\n".join(self.answer.detail(row)) if row else SELECT_A_ROW)
        self.field.ChangeValue(row["value"] if row and self.view() == board_values.BOARD else "")
        self.live()

    def live(self):
        """Which controls can act now: an edit needs a row that is edited here, and no question in flight."""
        row = self.chosen()
        free = self.asking is None
        editable = free and bool(row) and self.view() == board_values.BOARD and bool(row.get("editable"))
        self.field.Enable(editable)
        self.set_button.Enable(editable)
        self.reset_button.Enable(editable and bool(row.get("owner")))
        # a value on its way to the user file must be there before the run reads the file; the first reading of the
        # board is no reason to wait
        self.run_button.Enable(free or self.then == self.first_answer)

    def on_page(self, event):
        event.Skip()
        self.show_chosen()

    def say(self, sentence, refused=False):
        self.said.SetForegroundColour(wx.Colour(*REFUSED) if refused else wx.NullColour)
        self.said.SetLabel(sentence)
        self.said.Wrap(max(200, self.said.GetSize().GetWidth()))
        self.Layout()

    # ------------------------------------------------------------------------------------------- the owner's value
    def _ask_for(self, start, taken, meanwhile):
        row = self.chosen()
        if row is None or self.view() != board_values.BOARD:
            self.say("select a value of this board first", refused=True)
            return False
        if self.asking is not None:
            self.say("pcbx is still answering - one moment", refused=True)
            return False
        key = row["key"]

        def then(answer):
            if not answer.ok:
                self.say("not taken: " + answer.said, refused=True)          # the list stays as it was
                return
            self.refill(answer)
            again = [index for index, one in enumerate(self.rows_shown(board_values.BOARD)) if one["key"] == key]
            if again:
                self.select(again[0], board_values.BOARD)
            self.say(taken(answer))

        self.say(meanwhile)
        self.ask(start(row), then)
        return True

    def set_value(self, text):
        """'Set my value': the engine takes it or says why not. -> was it asked?"""
        return self._ask_for(lambda row: self.engine.start_change(self.board_path, row, text),
                             lambda answer: "taken - written to " + str((answer.changed or [{}])[0].get("file", "the user file")),
                             "pcbx is taking your value ...")

    def reset(self):
        """'Reset to calculated': the owner's value is taken out again. -> was it asked?"""
        return self._ask_for(lambda row: self.engine.start_reset(self.board_path, row), board_values.after_reset,
                             "pcbx is taking your value out ...")

    # ------------------------------------------------------------------------------------------- leaving
    def give_up(self):
        """Nobody waits any more: the timer stops and a question in flight is ended."""
        self.timer.Stop()
        if self.asking is not None:
            self.asking.cancel()
            self.asking, self.then = None, None

    def on_leave(self, event):
        self.give_up()
        event.Skip()

    def on_close(self, event):
        self.give_up()
        event.Skip()
