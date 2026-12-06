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
        try:
            job = launcher.start(action, board_path, time_limit=time_limit)
        except launcher.LauncherError as error:
            wx.MessageBox(str(error), TITLE, wx.OK | wx.ICON_ERROR, parent)
            return
        except OSError as error:
            wx.MessageBox("pcbx could not be started: " + str(error), TITLE, wx.OK | wx.ICON_ERROR, parent)
            return
        RunWindow(parent, job).Show()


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
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for button in (self.folder_button, self.report_button, self.push_button):
            buttons.Add(button, 0, wx.RIGHT, 8)
        buttons.AddStretchSpacer()
        buttons.Add(self.stop_button, 0, wx.RIGHT, 8)
        buttons.Add(self.close_button, 0)
        self.buttons = buttons
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.status, 0, wx.EXPAND | wx.ALL, EDGE)
        sizer.Add(self.text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, EDGE)
        sizer.Add(buttons, 0, wx.EXPAND | wx.ALL, EDGE)
        panel.SetSizer(sizer)
        self.folder_button.Bind(wx.EVT_BUTTON, lambda _event: _open(self.job.out))
        self.report_button.Bind(wx.EVT_BUTTON, lambda _event: _open(self.job.report_path() or self.job.out))
        self.push_button.Bind(wx.EVT_BUTTON, self.on_push)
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
        self.fit_the_buttons()                               # the button is as wide as its label ...
        self.panel.Layout()                                  # ... and the row is laid out for it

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
