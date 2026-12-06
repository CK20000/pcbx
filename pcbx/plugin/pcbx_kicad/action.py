"""
pcbx_kicad.action - the "pcbx" button of the PCB editor and its windows.

What the button does, and what it never does:

  * It asks what to run (check, rules, route, place or all - and for the last three how long), then starts the
    pcbx engine of the ES folder as a SEPARATE process on the board file as it was last SAVED
    (pcbx_kicad.launcher). KiCad stays usable while the engine works.
  * When the engine has ended, a window shows the verdict, what pcbx printed and the beginning of the report,
    and can open the run folder. The result of every command is a COPY in that folder - your board file is
    never written. A run that was ended with Stop is called 'stopped by you', not 'done': it leaves no result -
    unless the run had written its last file before the stop reached it, then the verdict says so. The verdict
    is one sentence above the text: where it is wider than the window it is wrapped, never cut at the edge. The
    window is never narrower than its row of buttons needs. After a check the button that opens the report reads
    'Open check.json': a check writes no report.
  * After `route`, one more button: "Put the new tracks and vias into the open board". It starts a second
    process of the ES Python (pcbx.plugin.push) that creates exactly those tracks and vias through KiCad's API,
    as ONE undo step - or says why it will not (then the button is live again: KiCad may only have been busy).
    Parts are never moved that way: the result of `place` and `all` is opened as a file.
  * Where `place` or `all` stopped because the board has no outline at all (pcbx's exit code 5 with 'no_item': the
    board itself draws nothing on Edge.Cuts; a slot a part draws there is no outline), a line under the verdict
    offers "Draw the outline from a size ...". Its box asks for a width and
    a height in mm and nothing else, says the least size the parts can stand on, and has a process of the ES
    Python (pcbx.plugin.outline) draw ONE rectangle on Edge.Cuts into a COPY of the project; then the same
    command is started again on that copy, by the same call as the button's. Cancel draws nothing and starts
    nothing. Neither the open board nor your board file gets the outline: the result is a file to open.
  * This file itself never changes the open board: of KiCad's API it calls GetBoard() and GetFileName() and
    nothing else. Footprints are never changed through the live editor (hard rule HR-TOOL-03; CASE-021: on
    KiCad 9.0.6 that moved 205 footprints into one group and dropped properties).

KiCad cannot tell a plugin whether the board has unsaved changes, so the first window says which file is used and
when it was last saved.
"""
import datetime
import os

import pcbnew
import wx

from . import launcher

TITLE = "pcbx"
POLL_MS = 500
EDGE = 8                 # px between the window's edge and the status line, the text box and the row of buttons


class PcbxAction(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "pcbx: check / rules / route / place on the saved board"
        self.category = "pcbx"
        self.description = ("Runs the pcbx engine (expert-system placer + router) on the SAVED board file in a "
                            "process of its own and shows the report. The open board is never changed.")
        self.show_toolbar_button = True
        self.icon_file_name = os.path.join(os.path.dirname(__file__), "icon.png")

    def Run(self):
        board_path = pcbnew.GetBoard().GetFileName()
        parent = _editor_window()
        if not board_path or not os.path.isfile(board_path):
            wx.MessageBox("This board has no file yet. Save it first: pcbx works on the saved file.", TITLE,
                          wx.OK | wx.ICON_INFORMATION, parent)
            return
        action = _ask_action(parent, board_path)
        if action is None:
            return
        time_limit = None
        if action in launcher.TIMED:
            asked = _ask_time(parent, action)
            if asked is None:
                return
            time_limit = asked[0]
        job = _start(parent, action, board_path, time_limit)
        if job is not None:
            RunWindow(parent, job).Show()


def _start(parent, action, board_path, time_limit, **more):
    """Start a run of pcbx -> its Job, or None after a box has said why it did not start. The ONE call a run is
    started by: the button's, and the run that follows a drawn outline (RunWindow.run_again, B-373)."""
    try:
        return launcher.start(action, board_path, time_limit=time_limit, **more)
    except launcher.LauncherError as error:
        wx.MessageBox(str(error), TITLE, wx.OK | wx.ICON_ERROR, parent)
    except OSError as error:
        wx.MessageBox("pcbx could not be started: " + str(error), TITLE, wx.OK | wx.ICON_ERROR, parent)
    return None


def _wants_outline(job):
    """Did this run stop for a board without any outline, so that the window offers to draw one (B-373)? A Job of
    the launcher says so itself."""
    wants = getattr(job, "wants_outline", None)
    return bool(wants()) if callable(wants) else False


def _widest(control):
    """The width in px of the widest line a static text shows now."""
    return max(control.GetTextExtent(line).GetWidth() for line in control.GetLabel().split("\n"))


def _wrap_text(control, sentence, most):
    """Put `sentence` into a static text, wrapped by wx at blanks so that no line of it is wider than `most` px -
    the way RunWindow.wrap_status() does it for the status line: wx adds up the letters' widths, a whole line can
    come out wider; then once more, narrower."""
    control.SetLabel(sentence)
    width, tries = most, 0
    while most > 0 and tries < 5 and _widest(control) > most:
        control.SetLabel(sentence)
        control.Wrap(width)
        width, tries = width - EDGE, tries + 1


def _busy(call):
    """Run `call` with the waiting cursor shown: pcbx reads the board once, a second or two."""
    wx.BeginBusyCursor()
    try:
        return call()
    finally:
        wx.EndBusyCursor()


def _editor_window():
    """The PCB editor's frame as the parent of our windows (None is fine too)."""
    for window in wx.GetTopLevelWindows():
        title = window.GetTitle() if hasattr(window, "GetTitle") else ""
        if "PCB Editor" in title or "Pcbnew" in title:
            return window
    return None


def _ask_action(parent, board_path):
    """Which command? -> a key of launcher.ACTIONS | None. The text names the file and when it was saved."""
    saved = datetime.datetime.fromtimestamp(os.path.getmtime(board_path)).strftime("%Y-%m-%d %H:%M:%S")
    names = [name for name in launcher.ORDER if name in launcher.ACTIONS]
    message = ("pcbx runs on the SAVED file - changes you have not saved are not seen:\n\n"
               + board_path + "\n(last saved " + saved + ")\n\nWhat shall it do?")
    dialog = wx.SingleChoiceDialog(parent, message, TITLE, [launcher.ACTIONS[name] for name in names])
    try:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return names[dialog.GetSelection()]
    finally:
        dialog.Destroy()


def _ask_time(parent, action):
    """How long may it work? -> (seconds or None for no limit,) | None when the question was closed."""
    labels = [label for _seconds, label in launcher.TIME_LIMITS]
    dialog = wx.SingleChoiceDialog(parent, "pcbx " + action + " stops cleanly at the time limit and writes the best "
                                   "state it reached.\n\nHow long may it work?", TITLE, labels)
    dialog.SetSelection(1)
    try:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return (launcher.TIME_LIMITS[dialog.GetSelection()][0],)
    finally:
        dialog.Destroy()


class RunWindow(wx.Frame):
    """Shows a running job, then its result. Not modal: KiCad stays usable.

    The status line above the text is ONE sentence (self.sentence), and the window shows all of it: say() wraps it to
    the width the window gives, again whenever that width changes. The window is never narrower than its row of
    buttons needs (fit_the_buttons())."""

    def __init__(self, parent, job):
        super().__init__(parent, title=TITLE + " " + job.action, size=(900, 640),
                         style=wx.DEFAULT_FRAME_STYLE | (wx.FRAME_FLOAT_ON_PARENT if parent is not None else 0))
        self.job = job
        panel = wx.Panel(self)
        self.panel = panel
        self.sentence = "pcbx " + job.action + " is running on the saved board ..."
        self.status = wx.StaticText(panel, label=self.sentence)
        self.text = wx.TextCtrl(panel, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_DONTWRAP)
        self.text.SetFont(wx.Font(9, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL))
        self.folder_button = wx.Button(panel, label="Open the run folder")
        self.report_button = wx.Button(panel, label=launcher.report_label(None))
        self.push_button = wx.Button(panel, label="Put the new tracks and vias into the open board")
        self.stop_button = wx.Button(panel, label="Stop")
        self.close_button = wx.Button(panel, label="Close")
        self.folder_button.Disable()
        self.report_button.Disable()
        self.push_button.Disable()
        self.push_job = None
        # B-373: a line of its own under the verdict, shown only where the run stopped for a board without any
        # outline; the row of buttons below stays as it is
        self.outline_text = wx.StaticText(panel, label=launcher.OUTLINE_OFFER)
        self.outline_button = wx.Button(panel, label=launcher.OUTLINE_BUTTON)
        self.outline_text.Hide()
        self.outline_button.Hide()
        offer = wx.BoxSizer(wx.HORIZONTAL)
        offer.Add(self.outline_text, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        offer.Add(self.outline_button, 0, wx.ALIGN_CENTER_VERTICAL)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for button in (self.folder_button, self.report_button, self.push_button):
            buttons.Add(button, 0, wx.RIGHT, 8)
        buttons.AddStretchSpacer()
        buttons.Add(self.stop_button, 0, wx.RIGHT, 8)
        buttons.Add(self.close_button, 0)
        self.buttons = buttons
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.status, 0, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(offer, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)     # takes no room while it is hidden
        sizer.Add(self.text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, EDGE)
        sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, EDGE)
        panel.SetSizer(sizer)
        self.folder_button.Bind(wx.EVT_BUTTON, lambda _event: _open(self.job.out))
        self.report_button.Bind(wx.EVT_BUTTON, lambda _event: _open(self.job.report_path() or self.job.out))
        self.push_button.Bind(wx.EVT_BUTTON, self.on_push)
        self.outline_button.Bind(wx.EVT_BUTTON, self.on_outline)
        self.stop_button.Bind(wx.EVT_BUTTON, self.on_stop)
        self.close_button.Bind(wx.EVT_BUTTON, lambda _event: self.Close())
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.Bind(wx.EVT_SIZE, self.on_size)
        self.fit_the_buttons()
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.timer.Start(POLL_MS)

    def say(self, sentence):
        """Show `sentence` in the status line - all of it. It is kept as ONE sentence in self.sentence; the line's
        control holds it wrapped: a line break stands where the sentence would have run over the window's edge."""
        self.sentence = sentence
        self.wrap_status()

    def status_room(self):
        """The width the window gives the status line: the window's inside less the border on both sides."""
        return self.GetClientSize().GetWidth() - 2 * EDGE

    def widest_line(self):
        """The width in px of the widest line the status line shows now."""
        return max(self.status.GetTextExtent(line).GetWidth() for line in self.status.GetLabel().split("\n"))

    def wrap_status(self):
        """Put self.sentence into the status line, wrapped by wx at blanks so that the line's control, with every line
        of it, lies inside the room the window gives. (At the window's own 900 px the verdicts of a stopped run were
        wider than the room: they lost their end at the window's edge and nothing marked the cut - on a larger text
        scale every one of them.)"""
        most = self.status_room() - 1                        # wx gives a line of text one pixel more than the text is wide
        lines_before = self.status.GetLabel().count("\n")
        self.status.Freeze()                                 # one repaint for the steps below
        try:
            self.status.SetLabel(self.sentence)
            width, tries = most, 0
            while most > 0 and tries < 5 and self.widest_line() > most:
                self.status.SetLabel(self.sentence)
                self.status.Wrap(width)                      # wx breaks at blanks, adding up the letters' widths ...
                width, tries = width - EDGE, tries + 1       # ... a whole line can come out wider: once more, narrower
        finally:
            self.status.Thaw()
        if self.status.GetLabel().count("\n") != lines_before:
            self.panel.Layout()                              # more or fewer lines: the text box takes the rest

    def fit_the_buttons(self):
        """The window is never narrower than its row of buttons needs: with a larger text the buttons are wider and
        the window's 900 px are not - at a text scale of 1.5 'Close' had no room at all."""
        needed = self.buttons.GetMinSize().GetWidth() + 2 * EDGE
        self.SetMinClientSize(wx.Size(needed, -1))
        inside = self.GetClientSize()
        if 0 < inside.GetWidth() < needed:
            self.SetClientSize(wx.Size(needed, inside.GetHeight()))

    def on_size(self, event):
        """The window's size has changed: room for the row of buttons first, then the status line wrapped again."""
        event.Skip()                                         # the window's own handler lays the panel out
        if self.GetClientSize().GetWidth() > 0:              # not while the window is minimized
            self.fit_the_buttons()
            self.wrap_status()
            self.wrap_offer()

    def on_timer(self, _event):
        job = self.job
        if self.push_job is not None:                      # the second process: the push into the open board
            if self.push_job.done():
                self.timer.Stop()
                self.say("pcbx " + job.action + ": " + job.meaning())
                self.text.SetValue("--- tracks and vias into the open board ---\n" + self.push_job.text() + "\n\n" + job.text())
                # a push that did not go through (KiCad was busy or not reached, another board was open) can be asked
                # again in this window; after a push that went through the button stays grey
                self.push_button.Enable(self.push_job.exit_code != 0 and job.can_push())
                self.push_job = None
            return
        if not job.done():
            if getattr(job, "stopped_after", None) is not None:   # Stop was pressed: the engine's processes are going
                self.say("pcbx " + job.action + ": stopping ...")
                return
            self.say("pcbx " + job.action + " is running on the saved board ... " + ("%.0f" % job.seconds) + " s")
            self.text.SetValue(job.log(3000))
            self.text.ShowPosition(self.text.GetLastPosition())
            return
        self.timer.Stop()
        self.say("pcbx " + job.action + ": " + job.meaning())
        self.text.SetValue(job.text())
        self.stop_button.Disable()
        self.folder_button.Enable(os.path.isdir(job.out))
        self.report_button.SetLabel(launcher.report_label(job.report_path()))   # 'Open check.json' after a check
        self.report_button.Enable(job.report_path() is not None)
        self.push_button.Enable(job.can_push())
        self.offer_outline(_wants_outline(job))              # B-373: `place` / `all` stopped for a board without one
        self.fit_the_buttons()                               # the button is as wide as its label ...
        self.panel.Layout()                                  # ... and the row is laid out for it

    def offer_room(self):
        """The width the window gives the line that offers the outline: the status line's room less its button."""
        return self.status_room() - self.outline_button.GetBestSize().GetWidth() - 8

    def wrap_offer(self):
        """The line that offers the outline, wrapped to the room beside its button: no word of it is cut."""
        if self.outline_text.IsShown():
            lines_before = self.outline_text.GetLabel().count("\n")
            _wrap_text(self.outline_text, launcher.OUTLINE_OFFER, self.offer_room() - 1)
            if self.outline_text.GetLabel().count("\n") != lines_before:
                self.panel.Layout()

    def offer_outline(self, offer):
        """Show - or take away - the line under the verdict that offers to draw the outline from a size (B-373)."""
        if bool(offer) == self.outline_button.IsShown():
            return
        self.outline_text.Show(bool(offer))
        self.outline_button.Show(bool(offer))
        self.wrap_offer()
        self.panel.Layout()

    def on_outline(self, _event):
        """'Draw the outline from a size ...': the box asks for the size and has pcbx draw it; with a drawn outline
        the same command runs again on the copy, in a window of its own. Cancel: nothing was drawn, nothing is
        started."""
        dialog = OutlineDialog(self, self.job)
        try:
            if dialog.ShowModal() != wx.ID_OK or not dialog.drawn:
                return
            drawn = dialog.drawn
        finally:
            dialog.Destroy()
        window = self.run_again(drawn)
        if window is not None:
            window.Show()

    def run_again(self, drawn):
        """Start the run that follows a drawn outline -> its window, not shown yet (None after a box has said why it
        did not start). The same call as the button's - _start() with this run's own command and time limit - on the
        COPY that has the outline; the run folder lies beside the user's project, where every run of the button
        lies."""
        job = _start(self, self.job.action, drawn["board"], self.job.time_limit, home=self.job.home,
                     out=launcher.default_out(self.job.board_path, self.job.action), drawn=drawn)
        if job is None:
            return None
        self.offer_outline(False)                            # this run is answered: the new window shows the next
        return RunWindow(self.GetParent(), job)

    def on_push(self, _event):
        question = ("pcbx will create the tracks and vias of this run in the board that is open here, as ONE undo step.\n\n"
                    "It does so only if the board is still the saved file the run was made from; no part is moved, no zone "
                    "is changed (press B afterwards to refill the zones).\n\nGo on?")
        if wx.MessageBox(question, TITLE, wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
            return
        try:
            self.push_job = self.job.push()
        except OSError as error:
            wx.MessageBox("The push could not be started: " + str(error), TITLE, wx.OK | wx.ICON_ERROR, self)
            return
        self.push_button.Disable()
        self.say("pcbx: putting the new tracks and vias into the open board ...")
        self.timer.Start(POLL_MS)

    def on_stop(self, _event):
        self.stop_button.Disable()
        self.say("pcbx " + self.job.action + ": stopping ...")               # until the timer shows the verdict
        self.job.cancel()                                    # ends the run and notes that the user did (B-603)

    def on_close(self, event):
        if not self.job.done():
            answer = wx.MessageBox("pcbx is still running. Stop it?", TITLE, wx.YES_NO | wx.ICON_QUESTION, self)
            if answer != wx.YES:
                event.Veto()
                return
            self.job.cancel()
        self.timer.Stop()
        self.Destroy()


class OutlineDialog(wx.Dialog):
    """Asks for the size of the board outline - a width and a height in mm, nothing else - and has pcbx draw it into
    a COPY of the project (launcher.outline_draw -> pcbx.plugin.outline, a process of the ES Python).

    `drawn` is None until an outline was drawn, then the answer of pcbx.plugin.outline ('board': the copy's board
    file). A size pcbx refuses - no positive number, smaller than the parts can stand on - leaves the box open with
    pcbx's sentence in it. Cancel draws nothing. What the box does is in on_draw() and on_cancel(); they need no
    shown window. Every text of the box is wrapped to its room and the box is sized to what it holds."""

    ROOM = 560                # px for the texts; more where the row of the fields or of the buttons needs more

    def __init__(self, parent, job, asked=None):
        super().__init__(parent, title=TITLE + ": the board outline")
        self.job = job
        self.drawn = None
        if asked is None:                                    # the least size and where the rectangle will lie
            asked = _busy(lambda: launcher.outline_ask(job.board_path, home=job.home))
        self.asked = asked
        can_draw = bool(asked.get("can_draw"))
        self.intro_sentence = launcher.OUTLINE_INTRO + (" " + str(asked["where"]) if asked.get("where") else "")
        self.bound_sentence = str(asked.get("bound") or "")
        self.sentence = ""                                   # what the last press on the button was answered
        if not can_draw:
            self.sentence = "Nothing can be drawn: " + str(asked.get("why_not") or asked.get("refused")
                                                            or "pcbx gave no reason")
        self.intro = wx.StaticText(self, label=self.intro_sentence)
        self.bound = wx.StaticText(self, label=self.bound_sentence)
        self.width_label = wx.StaticText(self, label="Width (mm):")
        self.width_field = wx.TextCtrl(self, size=(110, -1))
        self.height_label = wx.StaticText(self, label="Height (mm):")
        self.height_field = wx.TextCtrl(self, size=(110, -1))
        self.message = wx.StaticText(self, label=self.sentence)
        self.draw_button = wx.Button(self, wx.ID_OK, "Draw it and run " + job.action + " again")
        self.cancel_button = wx.Button(self, wx.ID_CANCEL, "Cancel")
        for control in (self.width_field, self.height_field, self.draw_button):
            control.Enable(can_draw)
        self.field_row = wx.BoxSizer(wx.HORIZONTAL)
        self.field_row.Add(self.width_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        self.field_row.Add(self.width_field, 0, wx.RIGHT, 16)
        self.field_row.Add(self.height_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        self.field_row.Add(self.height_field, 0)
        self.button_row = wx.BoxSizer(wx.HORIZONTAL)
        self.button_row.AddStretchSpacer()
        self.button_row.Add(self.draw_button, 0, wx.RIGHT, 8)
        self.button_row.Add(self.cancel_button, 0)
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(self.intro, 0, wx.ALL, EDGE)
        box.Add(self.bound, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)
        box.Add(self.field_row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)
        box.Add(self.message, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, EDGE)
        box.Add(self.button_row, 0, wx.EXPAND | wx.ALL, EDGE)
        self.SetSizer(box)
        self.draw_button.Bind(wx.EVT_BUTTON, self.on_draw)
        self.cancel_button.Bind(wx.EVT_BUTTON, self.on_cancel)
        self.Bind(wx.EVT_CLOSE, self.on_cancel)
        if can_draw:
            self.draw_button.SetDefault()
        self.lay_out()

    def text_room(self):
        """The width the box gives its texts: ROOM px, more where the row of its fields or of its buttons needs more
        (a larger text scale)."""
        return max(self.ROOM, self.field_row.GetMinSize().GetWidth(), self.button_row.GetMinSize().GetWidth())

    def lay_out(self):
        """Wrap the box's three texts to its room and size the box to what it holds: no text is cut at its edge."""
        room = self.text_room()
        for control, sentence in ((self.intro, self.intro_sentence), (self.bound, self.bound_sentence),
                                  (self.message, self.sentence)):
            _wrap_text(control, sentence, room)
        self.Layout()
        self.Fit()

    def say(self, sentence):
        """Show `sentence` above the buttons - all of it."""
        self.sentence = sentence
        self.lay_out()

    def on_draw(self, _event):
        """The press on 'Draw it ...': pcbx reads the size as it was typed and draws the outline into a COPY of the
        project - or says why not, and the box stays open for another size."""
        answer = _busy(lambda: launcher.outline_draw(self.job.board_path, self.width_field.GetValue(),
                                                     self.height_field.GetValue(), home=self.job.home))
        if not answer.get("drawn"):
            self.say("Not drawn: " + str(answer.get("refused") or "pcbx gave no reason (exit code "
                                         + str(answer.get("exit_code")) + ")"))
            return
        self.drawn = answer
        self.leave(wx.ID_OK)

    def on_cancel(self, _event):
        """Cancel, or the box closed: nothing is drawn and nothing is started."""
        self.drawn = None
        self.leave(wx.ID_CANCEL)

    def leave(self, code):
        """End the box with `code` - as a modal box ends, and for a box that was never shown: its return code."""
        if self.IsModal():
            self.EndModal(code)
        else:
            self.SetReturnCode(code)


def _open(path):
    """Open a folder or a file with the program the system uses for it."""
    try:
        if hasattr(os, "startfile"):
            os.startfile(path)
        else:
            import subprocess
            subprocess.Popen(["xdg-open", path])
    except OSError as error:
        wx.MessageBox("Could not open " + path + ": " + str(error), TITLE, wx.OK | wx.ICON_ERROR)
