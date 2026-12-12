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
                         style=wx.DEFAULT_FRAME_STYLE)
        import wx.html2 as html2
        # Edge keeps its profile in a folder of ours, not beside KiCad's program files
        os.environ.setdefault("WEBVIEW2_USER_DATA_FOLDER", os.path.join(launcher.find_home(), "tmp", "webview2"))
        backend = html2.WebViewBackendDefault
        if html2.WebView.IsBackendAvailable(html2.WebViewBackendEdge):
            backend = html2.WebViewBackendEdge
        self.board_path = board_path
        self.view = html2.WebView.New(self, url=url, backend=backend)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.view, 1, wx.EXPAND)
        self.SetSizer(sizer)
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self._fit_to_screen(parent)
        self.CentreOnParent()
        self.url = url
        self.sent = None
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self.on_timer, self.timer)
        self.timer.Start(SELECTION_MS)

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
        self.timer.Stop()
        _frames.pop(self.board_path, None)
        event.Skip()


def open_page(parent, board_path):
    """Show the page of this board (a window inside KiCad; the browser where no web view can be made)."""
    frame = _frames.get(board_path)
    if frame:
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
