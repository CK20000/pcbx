"""
pcbx_kicad.window - the pcbx page inside KiCad (order no. 49): a window of its own with KiCad's web view (Edge on
Windows) showing the page of `python -m pcbx.ui <board>` (pcbx.ui.server), started from the ES folder's Python.

    open_page(parent, board_path)     # one window per board; pressed again it comes to the front

The theme is KiCad's: dark only where KiCad (the system) is dark. Where no web view can be made, the page opens in the
system's browser instead. The open board is never read or changed here: the page works on the SAVED file.
"""
import json
import os
import subprocess
import threading
import webbrowser

import wx

from . import launcher

NAME = "pcbx.page"
SELECTION_MS = 1000         # how often the parts selected in KiCad are handed to the page
START_TIMEOUT_S = 60
_servers = {}      # board path -> (process, url)
_frames = {}       # board path -> PageFrame


def theme():
    """'dark' where KiCad / the system draws dark windows, else 'light'."""
    try:
        return "dark" if wx.SystemSettings.GetAppearance().IsDark() else "light"
    except Exception:
        colour = wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW)
        return "dark" if colour.Red() + colour.Green() + colour.Blue() < 384 else "light"


def server_url(board_path):
    """The address of the page's server for this board: started once, reused while it runs."""
    known = _servers.get(board_path)
    if known and known[0].poll() is None:
        return known[1]
    home = launcher.find_home()
    argv = [launcher.engine_python(home), "-m", "pcbx.ui", board_path, "--theme", theme()]
    process = subprocess.Popen(argv, cwd=home, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               stdin=subprocess.DEVNULL, creationflags=launcher.NO_WINDOW, text=True)
    first = [None]

    def read():
        first[0] = process.stdout.readline()

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(START_TIMEOUT_S)
    if not first[0]:
        process.kill()
        raise RuntimeError(f"the pcbx page did not start within {START_TIMEOUT_S} s ({' '.join(argv)})")
    url = json.loads(first[0])["url"]
    _servers[board_path] = (process, url)
    return url


def _post(url, path, body):
    """POST to the page's server with its token (the address the page was opened with)."""
    import urllib.request
    base, _, query = url.partition("/?")
    try:
        request = urllib.request.Request(base + path + "?" + query, data=json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
        urllib.request.urlopen(request, timeout=5).read()
    except Exception:
        pass


def _page_icons():
    """The plugin's own logo. A lone 24 px toolbar image misses the window and task switcher sizes on Windows."""
    logo = wx.Image(os.path.join(os.path.dirname(__file__), "icon.png"), wx.BITMAP_TYPE_PNG)
    icons = wx.IconBundle()
    if logo.IsOk():
        for size in (16, 20, 24, 32, 40, 48, 64):
            icon = wx.Icon()
            icon.CopyFromBitmap(wx.Bitmap(logo.Scale(size, size, wx.IMAGE_QUALITY_HIGH)))
            icons.AddIcon(icon)
    return icons


# The page may override KiCad's theme. Watch its choice without changing the browser page or exposing window actions.
_WATCH_THEME = """
(() => {
    const root = document.documentElement;
    const report = () => window.pcbxTheme.postMessage(root.dataset.theme || 'auto');
    new MutationObserver(report).observe(root, {attributeFilter: ['data-theme']});
    report();
})();
"""


class TitleBar(wx.Panel):
    """Only the buttons are children: the whole remaining strip, including the logo and name, is a drag handle."""

    def __init__(self, frame):
        super().__init__(frame, name="pcbx.title", style=wx.TAB_TRAVERSAL | wx.BORDER_NONE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetFont(self.GetFont().Scaled(1.3).Bold())
        self._anchor = None
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.AddStretchSpacer()
        self.minimize = self._button("−", "Minimize", frame.Iconize)
        self.maximize = self._button("□", "Maximize", frame.toggle_maximize)
        self.close = self._button("×", "Close", frame.Close)
        for button in (self.minimize, self.maximize, self.close):
            row.Add(button, 0, wx.BOTTOM, 1)
        self.SetSizer(row)
        self.set_theme(theme())
        self.Bind(wx.EVT_PAINT, self._paint)
        self.Bind(wx.EVT_LEFT_DOWN, self._start_drag)
        self.Bind(wx.EVT_LEFT_DCLICK, lambda _event: frame.toggle_maximize())
        self.Bind(wx.EVT_MOTION, self._drag)
        self.Bind(wx.EVT_LEFT_UP, self.end_drag)
        self.Bind(wx.EVT_MOUSE_CAPTURE_LOST, self.end_drag)

    def _button(self, glyph, name, action):
        button = wx.Button(self, label=glyph, name=name, size=self.FromDIP(wx.Size(38, 25)),
                           style=wx.BORDER_NONE | wx.BU_EXACTFIT)
        button.SetFont(self.GetParent().GetFont().Scaled(1.6))
        button.SetToolTip(name)
        button.Bind(wx.EVT_BUTTON, lambda _event: action())
        return button

    def show_maximized(self, maximized):
        name = "Restore" if maximized else "Maximize"
        self.maximize.SetLabel("❐" if maximized else "□")
        self.maximize.SetName(name)
        self.maximize.SetToolTip(name)

    def set_theme(self, choice):
        # --k-dialog, --k-text and --k-border in the page's existing palette.
        dark = (choice if choice in ("dark", "light") else theme()) == "dark"
        background, text, border = ("#2b2b2b", "#e0e0e0", "#3f3f46") if dark else ("#f0f0f0", "#000000", "#d9d9d9")
        self._border = wx.Pen(border)
        self.GetParent().SetBackgroundColour(background)
        self.GetParent().Refresh()
        for control in (self, self.minimize, self.maximize, self.close):
            control.SetBackgroundColour(background)
            control.SetForegroundColour(text)
            control.Refresh()

    def _paint(self, _event):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetBackgroundColour()))
        dc.Clear()
        width, height = self.GetClientSize()
        x = self.FromDIP(6)
        icon = self.GetParent().GetIcons().GetIcon(self.FromDIP(16), wx.IconBundle.FALLBACK_NEAREST_LARGER)
        if icon.IsOk():
            dc.DrawIcon(icon, x, (height - icon.GetHeight()) // 2)
            x += icon.GetWidth() + self.FromDIP(5)
        dc.SetFont(self.GetFont())
        dc.SetTextForeground(self.GetForegroundColour())
        dc.DrawText("pcbx", x, (height - dc.GetTextExtent("pcbx").height) // 2)
        dc.SetPen(self._border)
        dc.DrawLine(0, height - 1, width, height - 1)

    def _start_drag(self, event):
        if not self.HasCapture():
            self._anchor = self.ClientToScreen(event.GetPosition()) - self.GetParent().GetScreenPosition()
            self.CaptureMouse()

    def _drag(self, event):
        if self._anchor is not None and self.HasCapture():
            if event.LeftIsDown():
                frame = self.GetParent()
                pointer = self.ClientToScreen(event.GetPosition())
                if frame.IsMaximized():
                    # Keep the grabbed point under the pointer when dragging out of a maximized window.
                    motion = pointer - frame.GetScreenPosition() - self._anchor
                    if max(abs(motion.x), abs(motion.y)) < self.FromDIP(4):
                        return
                    fraction = self._anchor.x / frame.GetSize().width
                    frame.toggle_maximize()
                    self._anchor.x = round(fraction * frame.GetSize().width)
                frame.Move(pointer - self._anchor)
            else:
                self.end_drag()

    def end_drag(self, _event=None):
        self._anchor = None
        if self.HasCapture():
            self.ReleaseMouse()


class PageFrame(wx.Frame):
    def _fit_to_screen(self, parent) -> None:
        """1320 x 860 at the screen's own scale (FromDIP), never more than 94 % of its work area - a fixed size in pixels
        came out as 1005 x 688 on a 130 % screen, too small for the page (ROUND UI-3)."""
        try:
            index = wx.Display.GetFromWindow(parent) if parent else 0
            area = wx.Display(index if index >= 0 else 0).GetClientArea()
            want = self.FromDIP(wx.Size(1320, 860)) if hasattr(self, "FromDIP") else wx.Size(1320, 860)
            self.SetSize(min(want.width, int(area.width * 0.94)), min(want.height, int(area.height * 0.94)))
            self.SetMinSize(self.FromDIP(wx.Size(990, 650)) if hasattr(self, "FromDIP") else wx.Size(990, 650))
        except Exception:                                   # an old wx: keep the size given at creation
            pass

    def __init__(self, parent, board_path, url):
        super().__init__(parent, title=f"pcbx - {os.path.basename(board_path)}", size=(1320, 900), name=NAME,
                         style=wx.BORDER_NONE | wx.CLIP_CHILDREN | wx.MINIMIZE_BOX | wx.MAXIMIZE_BOX)
        self.SetIcons(_page_icons())
        import wx.html2 as html2
        # Edge keeps its profile in a folder of ours, not beside KiCad's program files
        os.environ.setdefault("WEBVIEW2_USER_DATA_FOLDER", os.path.join(launcher.find_home(), "tmp", "webview2"))
        backend = html2.WebViewBackendDefault
        if html2.WebView.IsBackendAvailable(html2.WebViewBackendEdge):
            backend = html2.WebViewBackendEdge
        self.board_path = board_path
        self.title_bar = TitleBar(self)
        self.view = html2.WebView.New(self, backend=backend, style=wx.BORDER_NONE)
        if hasattr(self.view, "AddScriptMessageHandler") and self.view.AddScriptMessageHandler("pcbxTheme"):
            self.view.Bind(html2.EVT_WEBVIEW_LOADED, lambda _event: self.view.RunScriptAsync(_WATCH_THEME))
            self.view.Bind(html2.EVT_WEBVIEW_SCRIPT_MESSAGE_RECEIVED, self._on_theme)
        self.view.LoadURL(url)
        # A native resize border leaves a white strip above a captionless frame on Windows. Use the
        # frame's own background as a narrow resize target instead, with no inset when maximized.
        self._grip = self.FromDIP(4)
        self._sizing = None
        self._maximized = False
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.title_bar, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, self._grip)
        sizer.Add(self.view, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, self._grip)
        self.SetSizer(sizer)
        self.Bind(wx.EVT_SIZE, self._on_size)
        self.Bind(wx.EVT_SET_CURSOR, self._on_cursor)
        self.Bind(wx.EVT_LEFT_DOWN, self._begin_resize)
        self.Bind(wx.EVT_MOTION, self._resize)
        self.Bind(wx.EVT_LEFT_UP, self._end_resize)
        self.Bind(wx.EVT_MOUSE_CAPTURE_LOST, self._end_resize)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self._fit_to_screen(parent)
        self.CentreOnParent()
        self.url = url
        self.sent = None
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.timer.Start(SELECTION_MS)

    def toggle_maximize(self):
        self.Maximize(not self.IsMaximized())

    def _on_size(self, event):
        event.Skip()
        if self.IsIconized():
            return
        if self.IsMaximized() != self._maximized:
            self._maximized = self.IsMaximized()
            self.title_bar.show_maximized(self._maximized)
            for item in self.GetSizer().GetChildren():
                item.SetBorder(0 if self._maximized else self._grip)
        if self._maximized and wx.Platform == "__WXMSW__":
            # Windows also covers the taskbar when returning from minimized to maximized.
            index = wx.Display.GetFromWindow(self)
            if index >= 0:
                area = wx.Display(index).GetClientArea()
                if self.GetRect() != area:
                    self.SetSize(area)

    def _edges(self, point):
        if self.IsMaximized():
            return 0, 0
        width, height = self.GetClientSize()
        x, y = point
        return (int(x >= width - self._grip) - int(x < self._grip),
                int(y >= height - self._grip) - int(y < self._grip))

    def _on_cursor(self, event):
        dx, dy = self._edges((event.GetX(), event.GetY()))
        if not dx and not dy:
            event.Skip()
            return
        if dx and dy:
            cursor = wx.CURSOR_SIZENWSE if dx == dy else wx.CURSOR_SIZENESW
        else:
            cursor = wx.CURSOR_SIZEWE if dx else wx.CURSOR_SIZENS
        event.SetCursor(wx.Cursor(cursor))

    def _begin_resize(self, event):
        edges = self._edges(event.GetPosition())
        if edges != (0, 0) and not self.HasCapture():
            self._sizing = edges, self.ClientToScreen(event.GetPosition()), self.GetRect()
            self.CaptureMouse()

    def _resize(self, event):
        if self._sizing is None:
            return
        if not event.LeftIsDown() or not self.HasCapture():
            self._end_resize()
            return
        (dx, dy), origin, rect = self._sizing
        delta = self.ClientToScreen(event.GetPosition()) - origin
        minimum = self.GetMinSize()
        width = max(minimum.width, rect.width + dx * delta.x)
        height = max(minimum.height, rect.height + dy * delta.y)
        left = rect.x + (rect.width - width if dx < 0 else 0)
        top = rect.y + (rect.height - height if dy < 0 else 0)
        self.SetSize(left, top, width, height, wx.SIZE_ALLOW_MINUS_ONE)

    def _end_resize(self, _event=None):
        self._sizing = None
        if self.HasCapture():
            self.ReleaseMouse()

    def _on_theme(self, event):
        if event.GetMessageHandler() == "pcbxTheme":
            self.title_bar.set_theme(event.GetString())

    def on_timer(self, _event):
        """The footprints selected in the open board (picked there or on the schematic: KiCad's cross-probing) go to
        the page - a READ of the open board, nothing is set. Sent only when the selection changed."""
        try:
            import pcbnew
            board = pcbnew.GetBoard()
            picked = [(fp.GetReference(), fp.GetPath().AsString()) for fp in board.GetFootprints() if fp.IsSelected()]
        except Exception:
            return
        if picked == self.sent:
            return
        self.sent = picked
        threading.Thread(target=_post, args=(self.url, "/api/selection",
                                             {"refs": [ref for ref, _ in picked], "paths": [path for _, path in picked]}),
                         daemon=True).start()

    def on_close(self, event):
        self._end_resize()
        self.title_bar.end_drag()
        self.timer.Stop()
        _frames.pop(self.board_path, None)
        event.Skip()


def open_page(parent, board_path):
    """Show the page of this board (a window inside KiCad; the browser where no web view can be made)."""
    frame = _frames.get(board_path)
    if frame:
        if frame.IsIconized():
            frame.Iconize(False)
        frame.Raise()
        return frame
    with wx.BusyCursor():
        url = server_url(board_path)
    try:
        frame = PageFrame(parent, board_path, url)
    except Exception:
        webbrowser.open(url)
        return None
    _frames[board_path] = frame
    frame.Show()
    return frame
