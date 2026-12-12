"""
tools/dashboard/server.py - the small local server of the progress dashboard of pcbx v2 (task C-002).

    run_progress.bat                                              starts it hidden (pythonw: no console) and opens the browser
    .venv\\Scripts\\pythonw.exe tools\\dashboard\\server.py --open     the same by hand
    .venv\\Scripts\\python.exe tools\\dashboard\\server.py --once      one reading as JSON on stdout, no server
    ... server.py --look --port 8766 [--root <folder>]            a SECOND server for a look at a page that is not in the
                                                                  tree yet (or at a scratch root): it reads and REMEMBERS
                                                                  NOTHING, so the dashboard's own folder keeps one writer

It serves ONE page (page.html beside this file) on http://127.0.0.1:<port>/ and what the page shows on /api/state.
The page asks every 10 s; a reading is kept for MIN_AGE_S, so however many windows show the page the swarm's files
are read at most once in that time - NO POLLING FASTER THAN THE PAGE'S 10 s. It listens on this PC only (127.0.0.1).

IT READS THE SWARM'S FILES ONLY; IT NEVER WRITES THEM (tools/dashboard/data.py says what is read; the proof is
tests/test_dashboard_v2.py). Its own data - the ETA history, what it has seen of the refresher's log - lie in
<root>/work/BUILDER-C/dashboard. It is tiny on purpose: it is the one standing program that may run while a timed
benchmark run has the PC alone.

A second start finds the port taken: it opens the browser on the server that already runs and ends.
THE STANDING SERVER FOLLOWS THE TREE (task C-733): a move into the tree changes data.py or eta.py under the server
that runs. Before a reading it asks for the modification times of the two files and, where one has changed, loads
both again - so the page (read from its file at every request) and the data it draws are of one version, without a
restart. A file that cannot be loaded (caught half written) leaves the code as it was; the next reading asks again.
(server.py itself is not loaded again: a change of this file needs a new start.)

A SERVER FOR A LOOK (`--look`, task C-733): the page of a work copy is looked at before it is moved - on another port,
beside the standing server. Such a server writes nothing at all: a reading of it remembers nothing (no line of the ETA
history, no time of the refresher's log - `data.snapshot(root, remember=False)`; what the standing server has kept is
read), and it does not read v1's job records. Two servers that both remembered would write the same history twice.

ONE SLOW READING, ONCE, IN THE BACKGROUND (`warm`): v1's job records - some thousand small files in seven named
folders - give the scatter of a job's run time (tools/dashboard/eta.py). The server reads them in a thread of its own
after its start, keeps the scatter in its own folder and never reads them again; it waits with that reading while a
timed run has the PC alone (swarm/RUNNING.json), and a failure of it costs the page one thing only: a running job
shows its likely end without a late one.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import socket
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:                     # run as a script: the package `dashboard` lies in tools/
    sys.path.insert(0, str(HERE.parent))

from dashboard import data, eta                          # noqa: E402

DEFAULT_ROOT = HERE.parent.parent                        # the tree: <root>/tools/dashboard/server.py
DEFAULT_PORT = 8765
HOST = "127.0.0.1"
MIN_AGE_S = data.REFRESH_S - 5                           # a reading younger than this is handed out again
PAGE = HERE / "page.html"
WARM_WAIT_S = 60.0                                       # how often `warm` looks whether the timed run has ended


class Readings:
    """One reading of the swarm's files at a time, handed out again while it is young."""

    def __init__(self, root, remember: bool = True):
        self.root = Path(root)
        self.remember = remember                         # False: a server for a look - nothing is written (module text)
        self._lock = threading.Lock()
        self._taken = 0.0
        self._body = b""
        self.count = 0                                   # how many times the files were really read
        self._code = self.code_times()                   # data.py and eta.py as this server has them loaded
        self.reloads = 0                                 # how many times they were loaded again (module text)

    @staticmethod
    def code_times() -> tuple:
        """The modification times of the dashboard's data code - data.py, eta.py (None for one that cannot be asked)."""
        times = []
        for module in (data, eta):
            try:
                times.append(os.stat(module.__file__).st_mtime_ns)
            except (OSError, AttributeError, TypeError):
                times.append(None)
        return tuple(times)

    def follow_the_code(self) -> bool:
        """Load data.py and eta.py again where a file of theirs has changed since this server loaded them (a move into
        the tree) -> True where they were loaded again. A failure is asked again at the next reading; until then the
        code is what was loaded - where data.py came and eta.py did not (C-734, BUILDER-B's reading), the NEW data.py
        beside the OLD eta.py for that one reading."""
        now = self.code_times()
        if now == self._code or None in now:
            return False
        try:
            importlib.reload(data)
            importlib.reload(eta)
        except Exception:                                # a file caught half written: the next reading asks again
            return False
        self._code = now
        self.reloads += 1
        return True

    def body(self) -> bytes:
        with self._lock:
            if not self._body or time.monotonic() - self._taken >= MIN_AGE_S:
                self.follow_the_code()
                try:
                    state = data.snapshot(self.root, remember=self.remember)
                except Exception as error:               # the page says what failed; the server stays up
                    state = {"error": f"{type(error).__name__}: {error}", "generated": "", "root": str(self.root)}
                self._body = json.dumps(state, ensure_ascii=False).encode("utf-8")
                self._taken = time.monotonic()
                self.count += 1
            return self._body


def _ux_module():
    """tools/dashboard/ux.py loaded by its path (the server runs as a script), again when the file changed."""
    import importlib.util
    path = Path(__file__).resolve().parent / "ux.py"
    stamp = path.stat().st_mtime_ns
    cached = globals().get("_UX_LOADED")
    if cached and cached[0] == stamp:
        return cached[1]
    spec = importlib.util.spec_from_file_location("dashboard_ux_tab", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    globals()["_UX_LOADED"] = (stamp, module)
    return module


class Handler(BaseHTTPRequestHandler):
    readings: Readings = None                            # set by make_server
    server_version = "pcbx-dashboard/2"

    def do_GET(self):                                    # noqa: N802 (the name is http.server's)
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            try:
                self._send(200, "text/html; charset=utf-8", PAGE.read_bytes())
            except OSError as error:
                self._send(500, "text/plain; charset=utf-8", f"page.html cannot be read: {error}".encode("utf-8"))
        elif path == "/api/state":
            self._send(200, "application/json; charset=utf-8", self.readings.body())
        elif path in ("/ux", "/ux.html"):                  # the UX review tab (the owner's order 51)
            try:
                self._send(200, "text/html; charset=utf-8", (Path(__file__).resolve().parent / "ux.html").read_bytes())
            except OSError as error:
                self._send(500, "text/plain; charset=utf-8", f"ux.html cannot be read: {error}".encode("utf-8"))
        elif path == "/api/ux":
            ux_tab = _ux_module()
            root = getattr(self.readings, "root", None) or Path(__file__).resolve().parents[2]
            self._send(200, "application/json; charset=utf-8", json.dumps(ux_tab.snapshot(root)).encode("utf-8"))
        elif path.startswith("/ux/shot/"):
            from urllib.parse import parse_qs, urlparse
            ux_tab = _ux_module()
            root = getattr(self.readings, "root", None) or Path(__file__).resolve().parents[2]
            name = parse_qs(urlparse(self.path).query).get("n", [""])[0]
            body = ux_tab.shot(root, path.rsplit("/", 1)[-1], name)
            self._send(200 if body else 404, "image/png" if body else "text/plain", body or b"no picture yet")
        elif path == "/api/ping":
            self._send(200, "application/json; charset=utf-8", b'{"pcbx_dashboard": 2}')
        else:
            self._send(404, "text/plain; charset=utf-8", b"not here")

    def _send(self, code: int, kind: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:               # pythonw has no console: nothing is printed
        return


def make_server(root, port: int = DEFAULT_PORT, remember: bool = True) -> ThreadingHTTPServer:
    """The server for `root` on 127.0.0.1:`port` (0: a free port), not yet serving; `server.readings` are its Readings.
    `remember=False`: a server for a look - its readings write nothing (module text)."""
    readings = Readings(root, remember)
    handler = type("BoundHandler", (Handler,), {"readings": readings})
    server = ThreadingHTTPServer((HOST, port), handler)
    server.daemon_threads = True
    server.readings = readings
    return server


def warm(root, wait_s: float = WARM_WAIT_S, sleep=time.sleep) -> bool:
    """Read v1's job records once and keep their scatter in the dashboard's own folder (eta.warm_v1_jobs) - not while
    a timed run has the PC alone: then it looks again every `wait_s` seconds. -> True where the scatter is kept now.
    Nothing it meets ends the server: without the scatter a running job has a likely end and no late one."""
    try:
        while isinstance(data.read_json(Path(root) / "swarm" / "RUNNING.json", None), dict):
            sleep(wait_s)
        return bool(eta.warm_v1_jobs(root).get("folders"))
    except Exception:                                    # a folder that cannot be read, a full disk: the page says "no late end yet"
        return False


def runs_already(port: int) -> bool:
    try:
        with socket.create_connection((HOST, port), timeout=1.0):
            return True
    except OSError:
        return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="The progress dashboard of pcbx v2: a small local page. It only reads.")
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="the folder that holds swarm\\ (default: the tree)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--open", action="store_true", help="open the page in the browser")
    parser.add_argument("--once", action="store_true", help="print one reading as JSON and end (no server)")
    parser.add_argument("--look", action="store_true",
                        help="a second server for a look (another --port): it reads and remembers nothing")
    args = parser.parse_args(argv)
    address = f"http://{HOST}:{args.port}/"
    if args.once:
        text = json.dumps(data.snapshot(args.root, remember=False), ensure_ascii=False)
        if sys.stdout is not None:
            sys.stdout.write(text + "\n")
        return 0
    if runs_already(args.port):
        if args.open:
            webbrowser.open(address)
        return 0
    if args.look:                                        # a look: nothing is written, v1's job records are not read
        server = make_server(args.root, args.port, remember=False)
    else:
        server = make_server(args.root, args.port)
        threading.Thread(target=warm, args=(args.root,), name="warm-v1-job-records", daemon=True).start()
    if args.open:
        threading.Timer(0.6, webbrowser.open, args=(address,)).start()
    try:
        server.serve_forever(poll_interval=1.0)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
