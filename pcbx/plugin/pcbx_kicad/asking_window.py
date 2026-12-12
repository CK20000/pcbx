"""
pcbx_kicad.asking_window - what the dialogs over ONE group of pcbx's commands share (task C-741: the power regions
and the fan-out; built as the area dialog and the lengths dialog are).

Such a dialog calculates nothing and asks pcbx for everything, each time as a process of its own that it does not
wait for inside KiCad (pcbx_kicad.board_values.Asking): a timer looks for the answer. It is shown NOT modal: KiCad
stays usable while pcbx works, and closing the dialog ends a question in flight. Of KiCad's API nothing is used.

    class MyDialog(AskingDialog):
        NAME = "pcbx.mine"                    the dialog's wx name; a control's is NAME + "." + its attribute (D-047)
        CONTROLS = ("head", "result", ...)    the attributes that are ONE control each
        def live(self): ...                   which buttons act now (none while a question is in flight)

    self.begin()                     at the end of __init__: the names are set, the timer and the close box are bound
    self.ask(asking, then)           wait for a question without holding KiCad; `then(answer)` gets its Answer
    self.settle(seconds)             the timer's work done at once - for the tests of a dialog that is never shown
    self.named()                     {wx name: control}
    self.show_row(control, index)    the row under the pointer is its list's tooltip (a row longer than the list)
    self.folder_of(kind)             the run folder of a command: <project folder>/pcbx_out/<kind>_<time>
"""
import os
import time

import wx

from . import launcher

EDGE = 8                 # px between a dialog's edge and what stands in it (as in the result window)
POLL_MS = 300            # how often a dialog looks whether pcbx has answered
READING = "pcbx is reading the saved board ..."


class AskingDialog(wx.Dialog):
    """See the module text. `engine`: who is asked - a model module of the plugin, or a stand-in of a test; `out`: the
    run folders' common beginning (a test's; the button gives none)."""

    NAME = "pcbx.dialog"
    CONTROLS = ()

    def __init__(self, parent, title, size, board_path, engine, out=None):
        super().__init__(parent, title=title, size=size,
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        self.board_path, self.engine, self.out = board_path, engine, out
        self.asking, self.then = None, None
        self.run_folder = None
        self.closed = False                                           # True once the dialog was closed (and went)
        self.timer = wx.Timer(self)

    def begin(self):
        """The controls are made: each gets its wx name, the timer and the ways out are bound."""
        self.SetName(self.NAME)
        for name, control in self.named().items():        # D-047: who drives the dialog finds each control by its name
            control.SetName(name)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.Bind(wx.EVT_CLOSE, self.on_close)

    def named(self):
        """Every control of the dialog under its wx name (D-047) -> {name: control}: `<NAME>.<attribute>`."""
        return {self.NAME + "." + name: getattr(self, name) for name in self.CONTROLS}

    def on_over(self, control, event):
        """The pointer moves over a list: the row under it is shown whole."""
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

    def say_head(self, sentence):
        self.head.SetLabel(sentence)
        self.head.Wrap(max(200, self.GetClientSize().GetWidth() - 2 * EDGE))
        self.Layout()

    def say(self, lines):
        self.result.SetValue("\n".join(lines) if isinstance(lines, (list, tuple)) else str(lines))

    # ------------------------------------------------------------------------------------------- asking pcbx
    def live(self):
        """Which buttons act now - the dialog's own word; none while a question is in flight."""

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

    def folder_of(self, kind):
        """The run folder of a command - one for each, so that what one wrote stands beside what another did."""
        if self.out:
            return self.out + "_" + kind
        return launcher.default_out(self.board_path, kind)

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
