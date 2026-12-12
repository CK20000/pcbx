"""
hidden_desktop - run a job of YOUR OWN where its windows do no harm, and read from outside what it opened.

Written by the COORDINATOR on 2026-12-07 (work/COORDINATOR/kimath/hidden_desktop.py, D-052) after a `wxWidgets Debug
Alert` of KiCad's Python stood on the owner's screen and held its job until somebody clicked; taken into the tests by
BUILDER-C (task C-612) with two things more: a desktop name of the caller's own for every run, and the command line
of a window's owner. Since C-614 (D-058, the same evening) it has TWO WAYS, because of what the owner HEARD.

WHO SEES AND HEARS WHAT
  * A MESSAGE BOX RINGS: Windows plays the system's sound the moment one opens - KiCad's alert is a message box -
    and it plays it ALSO for a box on a desktop nobody sees. The owner heard every alert that was opened 'hidden'.
  * run(...) - THE PRIVATE DESKTOP, for a job that should open NO window and for a window that makes no sound. A
    process started with STARTUPINFO.lpDesktop on a desktop of its own - and everything it starts - can open what it
    likes: nothing reaches the screen, and this side reads what opened (title, texts, owner) with EnumDesktopWindows.
    The job is ended with all it started as soon as a window shows (`stop_at_window`) or at the limit. The owner sees
    nothing, and hears nothing UNLESS a message box opens there - SO NEVER OPEN ONE THERE ON PURPOSE.
  * run(..., visible=True) - THE ORDINARY DESKTOP, for a job that opens a message box on purpose or may open one
    (every job of KiCad's Python). The owner's word of 2026-12-07 22:20: 'do not take cases out just pop the msg
    visible so i can press cancel on them'. The window opens where he sees it, is put on top WITHOUT taking his
    keyboard and stands up to `stand_s` seconds for his press; after his press the job goes on and ends by itself,
    and where nobody pressed the launcher ends it. He sees that one window and hears its one sound. Of all the other
    windows on his desktop NONE is read and none is touched: only windows of the job's own processes count (the job's
    processes are those its root started, each begun after the one that started it).
WHAT IS ENDED: the job - the process this launcher started and everything that one started, each by its own number
and only while it is the process that began after its starter (never Windows' own tree by starter numbers: a
number is given away again, and an old process of somebody else must not go with the job). When `run` returns,
nothing of the job runs any more - also after an error on the way, also where the root ended before what it
started - and no window of it stays behind. Nothing else is ever ended.
NEVER IN A LOOP: every job that opens a message box is one window and one sound on the owner's side.

    told = run([python, "script.py"], cwd=folder, limit_s=120)
    told["windows"]    [{"title", "pid", "texts": [{"class", "text"}], "owner": its command line}]   ([]: none opened)
    told["exit"], told["timed_out"] (ended with no window read), told["root_pid"], told["desktop"], told["visible"]
    told["ended_by"]   "itself" | "window" (ended at a window: private desktop) | "stand" (nobody pressed) | "limit"
    told["family"]     the ids of every process the job had while it was looked at (the root first of all)
    with visible=True: told["processes"] (how many processes the job had at most), told["stood_s"] (how long a window
    stood before the job ended; None: none stood), and a window's "on_top" (whether Windows put it above the others)

Windows only (ctypes, no other package); `available()` says whether it can be used here.
"""
import ctypes
import os
import subprocess
import time
import uuid

NO_WINDOW = 0x08000000
GENERIC_ALL = 0x10000000
LOOK_EVERY_MS = 300                   # how often the desktop is looked at while the job runs
ORDINARY = "Default"                  # Windows' name of the desktop the owner looks at (WinSta0\Default)
DESKTOP_READ = 0x0041                 # DESKTOP_READOBJECTS | DESKTOP_ENUMERATE: all that reading its windows takes
TH32CS_SNAPPROCESS = 0x00000002       # a snapshot of the processes: each names the process that started it
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
END_ROUNDS = 5                        # the job's processes are read and ended again this often while one still runs
STILL_ACTIVE = 259                    # the exit code Windows gives for a process that has not ended
ON_TOP_FLAGS = 0x0013                 # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE: above the others, NOT the keyboard


def available() -> bool:
    return os.name == "nt"


if available():
    import ctypes.wintypes as wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    HWND_TOPMOST = wintypes.HWND(-1)
    INVALID_HANDLE = wintypes.HANDLE(-1).value

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                    ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                    ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                    ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
                    ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE), ("dwProcessId", wintypes.DWORD),
                    ("dwThreadId", wintypes.DWORD)]

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]

    user32.CreateDesktopW.restype = wintypes.HANDLE
    user32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                      ctypes.c_void_p]
    user32.OpenDesktopW.restype = wintypes.HANDLE
    user32.OpenDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.EnumDesktopWindows.argtypes = [wintypes.HANDLE, ENUM_PROC, wintypes.LPARAM]
    user32.EnumChildWindows.argtypes = [wintypes.HWND, ENUM_PROC, wintypes.LPARAM]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    wintypes.UINT]
    kernel32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL,
                                        wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOW),
                                        ctypes.POINTER(PROCESS_INFORMATION)]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.FILETIME),
                                         ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME),
                                         ctypes.POINTER(wintypes.FILETIME)]


def _text(window, size=4000) -> str:
    buffer = ctypes.create_unicode_buffer(size)
    user32.GetWindowTextW(window, buffer, size)
    return buffer.value


def _owner(pid: int) -> str:
    """The command line of a process, asked of Windows ('' where it cannot be asked: the process is gone)."""
    try:
        asked = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-CimInstance Win32_Process -Filter \"ProcessId={int(pid)}\").CommandLine"],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return " ".join((asked.stdout or "").split())[:600]


def _report(window, name_owner: bool) -> dict:
    owner = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
    texts = []

    def child(handle, _unused):
        name = ctypes.create_unicode_buffer(100)
        user32.GetClassNameW(handle, name, 100)
        if _text(handle):
            texts.append({"class": name.value, "text": _text(handle)[:1500]})
        return True

    user32.EnumChildWindows(window, ENUM_PROC(child), 0)
    return {"title": _text(window, 400), "pid": owner.value, "texts": texts,
            "owner": _owner(owner.value) if name_owner else ""}


def _began(pid: int):
    """When a process began, in Windows' own count (None where it cannot be asked: gone, or not ours to ask)."""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return None
    try:
        made, ended, in_kernel, in_user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not kernel32.GetProcessTimes(handle, ctypes.byref(made), ctypes.byref(ended), ctypes.byref(in_kernel),
                                        ctypes.byref(in_user)):
            return None
        return (made.dwHighDateTime << 32) | made.dwLowDateTime
    finally:
        kernel32.CloseHandle(handle)


def _family(root: int) -> dict:
    """{process id: when it began} of the process `root` and of everything it started, from one snapshot of the
    processes. A process counts only where it BEGAN AFTER the one it names as its starter: Windows gives the number of
    a process that is gone to a new one, so an old process of somebody else may name a number that now is the job's -
    it is never taken for the job's child (its windows are the owner's own: not read, not touched, and it is never
    ended). What a process started is found while that process still runs: `run` therefore keeps every family it saw."""
    family = {int(root): _began(root)}
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == INVALID_HANDLE:
        return family
    started_by = {}
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(entry)
    try:
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            started_by[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    refused = set()
    grown = True
    while grown:
        grown = False
        for pid, starter in started_by.items():
            if starter not in family or pid in family or pid in refused:
                continue
            began = _began(pid)
            if began is not None and family[starter] is not None and began >= family[starter]:
                family[pid] = began
                grown = True
            else:
                refused.add(pid)
    return family


def _end(known: dict, process) -> None:
    """End the job: every process `run` saw in its family (`known`: {id: when it began}) and what the family holds
    now - EXACTLY those, each by its own number and only while it is still the process that began then; the oldest
    first, so that a driver is gone before the job it waits for and cannot write down that job's ending. Never by
    Windows' own tree (`taskkill /T` follows the starter numbers alone: an old process of somebody else that names a
    number the job has now would go with it - BUILDER-A's reading of 2026-12-07). Read and ended again while one still
    runs; then the root is waited for. A process that has ended already is left as it is."""
    for _round in range(END_ROUNDS):
        known.update(_family(process.dwProcessId))
        running = 0
        for pid in sorted(known, key=lambda number: (known[number] is None, known[number] or 0, number)):
            handle = kernel32.OpenProcess(PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not handle:
                continue                                           # gone, or not ours to end
            try:
                code = wintypes.DWORD()
                still = kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value == STILL_ACTIVE
                if still and known[pid] is not None and _began(pid) == known[pid]:
                    running += 1
                    kernel32.TerminateProcess(handle, 1)
            finally:
                kernel32.CloseHandle(handle)
        if not running:
            break
        kernel32.WaitForSingleObject(process.hProcess, 50)         # a moment for what was ended to go
    kernel32.WaitForSingleObject(process.hProcess, 8000)


def _on_top(window) -> bool:
    """Put a window above the others WITHOUT giving it the keyboard - True where Windows did it."""
    try:
        return bool(user32.SetWindowPos(window, HWND_TOPMOST, 0, 0, 0, 0, ON_TOP_FLAGS))
    except (OSError, ctypes.ArgumentError):
        return False


def run(command, cwd, limit_s: float = 300.0, stop_at_window: bool = True, desktop: str = "", name_owner: bool = True,
        visible: bool = False, stand_s: float = 60.0) -> dict:
    """Start `command` (a list) and wait: what it opened and how the job ended.

    visible=False - on a desktop of its own, whose name is this run's own unless `desktop` names one (two runs must
    never look at each other's windows). Every window there is the job's; the job is ended with all it started as
    soon as one shows (`stop_at_window`) or at the limit. FOR A JOB THAT SHOULD OPEN NONE, OR ONE THAT MAKES NO SOUND.

    visible=True - on the ORDINARY desktop, for a job that opens or may open a message box: it rings, so it must be
    SEEN. Only windows of the job's own processes are read. One that shows is put on top without the keyboard and
    stands up to `stand_s` seconds for the owner's press - the job is not ended at it (`stop_at_window` does not
    count here). After his press the job goes on and ends by itself; where nobody pressed, the launcher ends it."""
    if not available():
        raise OSError("a desktop of its own is a thing of Windows")
    if visible:
        name = ORDINARY
        handle = user32.OpenDesktopW(name, 0, False, DESKTOP_READ)
    else:
        name = desktop or f"pcbx_hidden_{os.getpid()}_{uuid.uuid4().hex[:8]}"
        handle = user32.CreateDesktopW(name, None, None, 0, GENERIC_ALL, None)
    if not handle:
        raise OSError(f"{'OpenDesktopW' if visible else 'CreateDesktopW'} failed: {ctypes.get_last_error()}")
    startup = STARTUPINFOW()
    startup.cb = ctypes.sizeof(startup)
    startup.lpDesktop = "WinSta0\\" + name
    process = PROCESS_INFORMATION()
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(part) for part in command]))
    told = {"windows": [], "timed_out": False, "desktop": name, "visible": bool(visible), "ended_by": "itself"}
    if visible:
        told["processes"] = 0
    seen, first_seen = set(), None
    known = {}                                                     # every process the job had: {id: when it began}
    try:
        if not kernel32.CreateProcessW(None, line, None, None, False, NO_WINDOW, None, str(cwd), ctypes.byref(startup),
                                       ctypes.byref(process)):
            raise OSError(f"CreateProcessW failed: {ctypes.get_last_error()}")
        told["root_pid"] = process.dwProcessId
        deadline = time.time() + limit_s
        while True:
            state = kernel32.WaitForSingleObject(process.hProcess, LOOK_EVERY_MS)
            family = _family(process.dwProcessId)
            known.update(family)
            if visible:
                told["processes"] = max(told["processes"], len(family))
            shown = []

            def top(window, _unused):
                if visible:                                        # on the owner's desktop: the job's own windows alone
                    owner = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
                    if owner.value not in family:
                        return True                                # somebody else's window: not read, not touched
                if user32.IsWindowVisible(window) and _text(window, 300):
                    shown.append(window)
                return True

            user32.EnumDesktopWindows(handle, ENUM_PROC(top), 0)
            for window in shown:
                if window in seen:
                    continue                                       # every window is told once
                seen.add(window)
                on_top = _on_top(window) if visible else None      # first of all: it must be seen
                told["windows"].append(_report(window, name_owner))
                if visible:
                    told["windows"][-1]["on_top"] = on_top
            if visible and seen and first_seen is None:
                first_seen = time.time()                           # from here it stands for the owner's press
            if state == 0:
                break
            now = time.time()
            at_a_window = bool(shown) and stop_at_window and not visible
            stood = first_seen is not None and now > first_seen + stand_s
            if at_a_window or stood or now > deadline:
                told["timed_out"] = not told["windows"]
                told["ended_by"] = "window" if at_a_window else "stand" if stood else "limit"
                _end(known, process)
                break
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(process.hProcess, ctypes.byref(code))
        told["exit"] = code.value
        if visible:
            told["stood_s"] = round(time.time() - first_seen, 1) if first_seen is not None else None
    finally:
        try:
            if process.hProcess:
                _end(known, process)                               # whatever happened - an error on the way, a root
        except Exception:                                          # that ended before what it started: NOTHING OF THE
            pass                                                   # JOB RUNS ON, and no window of it stays behind
        told["family"] = sorted(known)
        for owned in (process.hThread, process.hProcess):
            if owned:
                kernel32.CloseHandle(owned)
        user32.CloseDesktop(handle)
    return told
