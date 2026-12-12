"""
C-612 / C-614 - KiCad's own Python, started by pcbx, never opens a window (the owner's screen, 2026-12-07 20:47).

What happened: a `wxWidgets Debug Alert` ("kimathLogOverflow(): Overflow converting value ... to int") stood on the
owner's screen and held its job until somebody clicked. MEASURED the same evening (work/BUILDER-C/research/c612_*):
KiCad's code raises that alert whenever a number does not fit its 32 bits - unless wxWidgets' asserts are switched
off BEFORE the script runs. The engine's `pcbx.kicad.run_python` does that in its beginning (`wx.DisableAsserts()`,
since 2026-12-01) and opens no window; the job that did open one was started by a copy of that module whose
beginning did not have the line (the judge's frozen snapshot: task K-020, mended the same evening). No `wx.App` is
made: with one, KiCad may show message boxes it now writes to stderr.

These tests keep the engine's beginning honest:
  * THE LAUNCHER (pcbx/tests/hidden_desktop.py): a child runs on a Windows desktop nobody sees; a window it opens is
    read from outside and the child is ended at once, a child that only waits is ended at the limit; on the ordinary
    desktop only the job's own windows count; a driver that outlives its ended job brings no VALUE;
  * THE BEGINNING: the script file `pcbx.kicad.run_python` writes switches the asserts off before the script's first
    line (pure: no KiCad is started);
  * THE ENGINE: an overflow in KiCad's own code (a track rotated out of the 32-bit range - no board file) through
    `pcbx.kicad.run_python` opens NO window and the job ends by itself with the clamped value;
  * THE MEASURE CAN FAIL: the same job with a beginning that does not switch the asserts off DOES open the alert.

WHO SEES AND HEARS WHAT (C-614, D-058 - the owner's word of 2026-12-07 22:20: 'do not take cases out just pop the msg
visible so i can press cancel on them'). A message box RINGS the moment it opens, ALSO on a desktop nobody sees: he
heard every alert the first form of this module opened 'hidden'. So:
  * ONE WINDOW A RUN IS SEEN AND HEARD - the alert of 'the measure can fail'. It opens on the ORDINARY desktop, on
    top, without taking the keyboard, and stands up to 60 s for the owner's press: Cancel (KiCad goes on), No, Yes
    or nobody - each counts; the case asserts THAT the alert opened and what it said, not how it ended. After it
    nothing is left: the launcher ends what still runs.
  * THE ENGINE'S OWN JOB runs on the ordinary desktop too. It opens nothing; should the guard ever be lost, the alert
    stands where it is seen instead of ringing unseen - and where the line is missing from the beginning the case
    fails BEFORE KiCad is started (BUILDER-A's remark).
  * THE LAUNCHER'S OWN WINDOW is a plain window that makes NO sound (not a message box), on the private desktop:
    nobody sees it, nobody hears it. The launcher's other cases open nothing.
  * UNDER PCBX_QUICK=1 NO WINDOW OPENS AT ALL: the case with the plain window and the two of KiCad are left out.
NEVER RUN THIS MODULE IN A LOOP OR AS A REPEAT JOB: every run that is not quick is one alert on the owner's screen.
The launcher's tests need Windows only; the engine's need KiCad's Python.
"""
import json
import os
import shutil
import sys
import textwrap
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx import kicad
from pcbx.tests import hidden_desktop

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_no_window_{uuid.uuid4().hex[:8]}"
LAST_ALERT = ROOT / "tmp" / "builder" / "test_no_window_last_alert.json"      # what the launcher told of the last alert
QUICK = os.environ.get("PCBX_QUICK") == "1"
STILL_RUNNING = 259                   # the exit code Windows gives for a process that has not ended
STAND_S = 60.0                        # how long a window of KiCad stands for the owner's press (D-058)
DRIVER_S = 120.0                      # the engine's own limit inside the driver: beyond the stand, so that the launcher
#                                       is the one that ends a job nobody answered
LIMIT_S = 180.0                       # the launcher's watchdog of a KiCad job: KiCad's start, the stand, the reading

# a number KiCad's code cannot hold: a track 2 m from the origin, turned by 45 degrees - 2.83e9 nm in 32 bits
OVERFLOW = """
import json, pcbnew
track = pcbnew.PCB_TRACK(pcbnew.BOARD())
track.SetStart(pcbnew.VECTOR2I(2000000000, 2000000000))
track.SetEnd(pcbnew.VECTOR2I(2000000000, 1000000000))
track.Rotate(pcbnew.VECTOR2I(0, 0), pcbnew.EDA_ANGLE(45.0, pcbnew.DEGREES_T))
print("START" + json.dumps([track.GetStart().x, track.GetStart().y]))
"""
# the beginning of a job as it was before 2026-12-01: KiCad's messages to stderr, the asserts left on
BARE = """
try:
    import wx
    wx.Log.SetActiveTarget(wx.LogStderr())
except Exception:
    pass
"""
# a plain window with a title and a text - NOT a message box: it makes no sound. It answers Windows and waits.
QUIET_WINDOW = """
import ctypes
import ctypes.wintypes as wintypes
import time

user32 = ctypes.WinDLL("user32")
make = user32.CreateWindowExW
make.restype = wintypes.HWND
make.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                 ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
top = make(0, "STATIC", "pcbx test window", 0x00C00000, 40, 40, 380, 120, None, None, None, None)   # a title; not shown
make(0, "STATIC", "a text nobody answers", 0x50000000, 10, 10, 340, 40, top, None, None, None)     # its child, a text
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow(top, 4)                             # shown when its text is in place - without the keyboard
message = wintypes.MSG()
until = time.time() + 120.0
while time.time() < until:
    while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
        user32.DispatchMessageW(ctypes.byref(message))
    time.sleep(0.05)
"""


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def kicad_python():
    try:
        return kicad.find().python
    except kicad.KiCadError:
        return None


def value_of(said):
    """The VALUE a driver brought back - None where it brought none: it was ended before it could write, or what it
    wrote is an error (a driver that outlives its ended job writes one: CHECKER-2's finding of 2026-12-07 22:20)."""
    return (said or {}).get("stdout")


def through_run_python(name: str, script: str = OVERFLOW, beginning=None, stand_in=None, visible: bool = True,
                       limit_s: float = LIMIT_S) -> dict:
    """One job of `pcbx.kicad.run_python` with `script`, in a driver of its own under the launcher.
    `beginning`: None = the engine's own, else the text that stands in its place. `stand_in`: a Python that takes the
    place of KiCad's (no KiCad is started then). `visible`: True = on the ORDINARY desktop - a job of KiCad's Python
    may open a message box, and a message box must be seen (it rings); False = on a private one.
    -> what the launcher tells, with "said": what the driver wrote down ({"stdout"} | {"error"} | None)."""
    driver, result = TMP / f"{name}.py", TMP / f"{name}.json"
    driver.write_text(textwrap.dedent(f"""
        import json, sys
        from pathlib import Path
        sys.path.insert(0, {str(ROOT)!r})
        from pcbx import kicad
        kicad.TMP = Path({str(TMP)!r})                    # the job's script file lies with this test's own files
        beginning, stand_in = {beginning!r}, {stand_in!r}
        if beginning is not None:
            kicad._PREAMBLE = beginning
        if stand_in is not None:
            kicad.find = lambda refresh=False: kicad.KiCad(Path("kicad-cli"), Path(stand_in), "none")
        told = {{}}
        try:
            told["stdout"] = kicad.run_python({script!r}, timeout={DRIVER_S!r})
        except BaseException as error:
            told["error"] = type(error).__name__ + ": " + str(error)[:300]
        Path(sys.argv[1]).write_text(json.dumps(told), encoding="utf-8")
    """), encoding="utf-8")
    told = hidden_desktop.run([sys.executable, str(driver), str(result)], cwd=ROOT, limit_s=limit_s, visible=visible,
                              stand_s=STAND_S)
    try:
        told["said"] = json.loads(result.read_text(encoding="utf-8"))
    except (OSError, ValueError):                         # no file, or the driver was ended while it wrote
        told["said"] = None
    return told


@unittest.skipUnless(hidden_desktop.available(), "a desktop of its own is a thing of Windows")
class TheLauncher(unittest.TestCase):
    @unittest.skipIf(QUICK, "PCBX_QUICK=1: no window opens at all")
    def test_a_window_a_child_opens_is_read_and_the_child_is_ended(self):
        """A plain window that makes no sound, where nobody sees it (a message box would ring there too)."""
        script = TMP / "quiet_window.py"
        script.write_text(QUIET_WINDOW, encoding="utf-8")
        started = time.time()
        told = hidden_desktop.run([sys.executable, str(script)], cwd=ROOT, limit_s=60.0)
        self.assertLess(time.time() - started, 30.0)                               # it did not wait for a click
        self.assertEqual([window["title"] for window in told["windows"]], ["pcbx test window"])
        window = told["windows"][0]
        self.assertIn("a text nobody answers", [entry["text"] for entry in window["texts"]])
        self.assertIn("quiet_window.py", window["owner"])                          # ... and whose window it was
        self.assertEqual((told["timed_out"], told["ended_by"], told["exit"] != STILL_RUNNING), (False, "window", True))
        self.assertEqual(told["visible"], False)

    def test_a_child_that_opens_nothing_ends_by_itself(self):
        told = hidden_desktop.run([sys.executable, "-c", "print(1)"], cwd=ROOT, limit_s=60.0)
        self.assertEqual((told["windows"], told["timed_out"], told["exit"]), ([], False, 0))
        self.assertEqual(told["ended_by"], "itself")

    def test_the_limit_ends_a_child_that_only_waits(self):
        started = time.time()
        told = hidden_desktop.run([sys.executable, "-c", "import time; time.sleep(120)"], cwd=ROOT, limit_s=2.0)
        self.assertLess(time.time() - started, 30.0)
        self.assertEqual((told["windows"], told["timed_out"], told["exit"] != STILL_RUNNING), ([], True, True))
        self.assertEqual(told["ended_by"], "limit")

    def test_two_runs_have_a_desktop_each(self):
        first = hidden_desktop.run([sys.executable, "-c", "pass"], cwd=ROOT, limit_s=60.0)
        second = hidden_desktop.run([sys.executable, "-c", "pass"], cwd=ROOT, limit_s=60.0)
        self.assertNotEqual(first["desktop"], second["desktop"])

    def test_on_the_ordinary_desktop_a_job_that_opens_nothing_has_no_window_read(self):
        """The way of the alert's case WITHOUT any window: the job and what it started are found - here a child that
        starts a child and writes that one's number down - and of all the windows on the owner's desktop none is
        read: they are not the job's."""
        script, noted = TMP / "starts_a_child.py", TMP / "started.txt"
        script.write_text(textwrap.dedent(f"""
            import subprocess, sys
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"], creationflags=0x08000000)
            with open({str(noted)!r}, "w") as note:
                note.write(str(child.pid))
            child.wait()
        """), encoding="utf-8")
        told = hidden_desktop.run([sys.executable, str(script)], cwd=ROOT, limit_s=60.0, visible=True, stand_s=5.0)
        self.assertEqual((told["windows"], told["timed_out"], told["ended_by"], told["exit"]), ([], False, "itself", 0))
        self.assertEqual((told["visible"], told["desktop"]), (True, hidden_desktop.ORDINARY))
        self.assertIn(told["root_pid"], told["family"])
        self.assertIn(int(noted.read_text(encoding="utf-8")), told["family"])      # the child's child was found too:
        self.assertGreaterEqual(told["processes"], 2)                              # (whatever Python this is - a venv's
        #                                                                            python.exe starts the real one)

    def test_a_driver_that_outlives_its_ended_job_brings_no_value(self):
        """CHECKER-2's finding of 2026-12-07 22:20 (1 run of 19 of 'the measure can fail' failed by the clock): when
        a job is ended from outside, its driver may outlive it by a moment and - woken by that ending - still write
        down what it then knows: an ERROR. (That evening the launcher ended the deepest process first; it ends the
        oldest first now, so a driver is gone before its job - but another hand may end a job too.) 'Nothing was
        written' is not what holds; 'no VALUE came back' is. Here without KiCad and without a window: this Python
        stands in for KiCad's and only waits, and the limit ends the job."""
        told = through_run_python("clock", script="import time\ntime.sleep(120)\n", stand_in=sys.executable,
                                  visible=False, limit_s=4.0)
        self.assertEqual((told["windows"], told["timed_out"], told["ended_by"]), ([], True, "limit"))
        self.assertNotEqual(told["exit"], STILL_RUNNING)
        self.assertIn(sorted(told["said"] or {}), ([], ["error"]))                 # nothing or an error - by the clock
        self.assertIsNone(value_of(told["said"]))


class TheBeginning(unittest.TestCase):
    def test_the_asserts_are_switched_off_before_the_script_and_no_app_is_made(self):
        seen = {}

        def captured(command, timeout, cwd=None):
            seen["text"] = Path(command[1]).read_text(encoding="utf-8")
            return kicad.subprocess.CompletedProcess(list(command), 0, "", "")

        with mock.patch.object(kicad, "find", return_value=kicad.KiCad(Path("kicad-cli"), Path("python"), "9.0.6")), \
                mock.patch.object(kicad, "_run_captured", side_effect=captured), mock.patch.object(kicad, "TMP", TMP):
            kicad.run_python("import pcbnew\nprint(1)\n")
        text = seen["text"]
        self.assertIn("wx.DisableAsserts()", text)
        self.assertLess(text.index("wx.DisableAsserts()"), text.index("import pcbnew"))
        self.assertLess(text.index("wx.Log.SetActiveTarget(wx.LogStderr())"), text.index("import pcbnew"))
        self.assertNotIn("wx.App(", text)                                          # with an app KiCad may show message boxes

    def test_a_value_is_what_run_python_returned_and_nothing_else(self):
        self.assertEqual(value_of({"stdout": "START[2147483646, 0]\n"}), "START[2147483646, 0]\n")
        self.assertIsNone(value_of(None))                                          # the driver was ended before it wrote
        self.assertIsNone(value_of({"error": "KiCadError: KiCad Python exited 1 (0x1): ..."}))    # it outlived its job


@unittest.skipUnless(hidden_desktop.available(), "a desktop of its own is a thing of Windows")
@unittest.skipIf(QUICK, "PCBX_QUICK=1: KiCad is not asked, and no window opens at all")
@unittest.skipIf(kicad_python() is None, "no KiCad Python beside kicad-cli")
class TheEngine(unittest.TestCase):
    def test_an_overflow_in_kicads_code_opens_no_window_through_run_python(self):
        if "wx.DisableAsserts()" not in kicad._PREAMBLE:                           # before KiCad is started at all
            self.fail("the engine's beginning has lost `wx.DisableAsserts()`: the job is NOT started - it would open "
                      "the alert (TheBeginning says the same without KiCad)")
        told = through_run_python("engine")
        self.assertEqual((told["windows"], told["timed_out"], told["exit"]), ([], False, 0))
        self.assertEqual(told["said"], {"stdout": "START[2147483646, 0]\n"})       # KiCad clamps it, and says so to nobody

    def test_with_the_asserts_left_on_the_same_job_opens_the_alert(self):
        """The measure can fail: this is the window of 2026-12-07 20:47. IT OPENS ON THE OWNER'S SCREEN, ON PURPOSE,
        ONCE A RUN, on top and without the keyboard, and stands up to 60 s for his press (D-058). Cancel, No, Yes or
        nobody: what is asserted is THAT the alert opened and what it said - not how it ended."""
        told = through_run_python("bare", beginning=BARE)
        LAST_ALERT.write_text(json.dumps({"when": time.strftime("%Y-%m-%dT%H:%M:%S"), **told}, indent=1),
                              encoding="utf-8")                               # how it ended, for whoever asks
        alerts = [window for window in told["windows"] if window["title"] == "wxWidgets Debug Alert"]
        self.assertTrue(alerts, f"no alert was read: {told}")
        said = " ".join(entry["text"] for entry in alerts[0]["texts"])
        self.assertIn("kimathLogOverflow()", said)
        self.assertIn("Overflow converting value 2828427124", said)
        owner = alerts[0]["owner"]                                                 # asked of Windows after the reading:
        self.assertTrue(owner == "" or "kpy_" in owner, owner)                     # KiCad's Python with pcbx's job script
        #                                                                            ('' where his press was quicker)
        self.assertEqual((told["visible"], told["desktop"]), (True, hidden_desktop.ORDINARY))     # where he sees it
        self.assertNotEqual(told["exit"], STILL_RUNNING)                           # and nothing is left standing


if __name__ == "__main__":
    unittest.main()
