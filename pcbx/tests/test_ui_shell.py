"""
pcbx/tests/test_ui_shell.py - the page's shell in KiCad's own look (ROUND UI-3, BUILDER-C: C-931 ... C-933), on real
runs, in a hidden Edge.

    .venv\\Scripts\\python.exe -m unittest pcbx.tests.test_ui_shell -v

One screen: at 990 x 650 (the pcbx window in KiCad at its smallest) and at 1280 x 720, on EVERY tab, the page itself never
scrolls (document.scrollingElement.scrollHeight <= innerHeight), the toolbar with Start and the status bar stay in view,
nothing is cut off at the window's edge, no text is larger than 13 px (Segoe UI 9 pt = 12 px), buttons and tabs are in
Title Case. The notebook has its tabs with counts; a tab file takes a built-in tab over; the kit's pieces work.
The reviewers' boards and runs (ux/work/Pnn/board) are copied to a temporary folder first: nothing of them is written.
Skipped when Microsoft Edge or those runs are not on this PC.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ES2 = Path(__file__).resolve().parents[2]
UX = ES2 / "ux"
PYTHON = ES2 / ".venv" / "Scripts" / "python.exe"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

CASES = {                      # reviewer: the run shown (P03 time ran out, P04 U1 missing, P07 DRC already there, P14 ready)
    "P03": "all_20261212_160518",
    "P04": "all_20261212_160715",
    "P07": "route_20261212_160922",
    "P14": "all_20261212_161904",
}
RUNNING_ON = "P14"             # this copy also gets a run that looks running: the status bar's running line, the Run tab
SIZES = [(990, 650), (1280, 720)]
TABS = ["board", "run", "result", "pictures", "fab", "tools", "values", "history", "log"]
MINOR = {"a", "an", "the", "and", "or", "but", "nor", "for", "in", "of", "on", "to", "at", "by", "as", "per", "vs"}

SHAPE = r"""(() => {
  const visible = node => {
    const box = node.getBoundingClientRect();
    const style = getComputedStyle(node);
    return box.width > 0 && box.height > 0 && style.display !== 'none' && style.visibility !== 'hidden';
  };
  const cut = [];
  for (const node of document.querySelectorAll('body *')) {
    if (!visible(node) || node.closest('svg')) continue;
    const box = node.getBoundingClientRect();
    if (box.right <= innerWidth + 1 && box.bottom <= innerHeight + 1 && box.left >= -1 && box.top >= -1) continue;
    let inPane = false;
    for (let up = node.parentElement; up && up !== document.body; up = up.parentElement) {
      const style = getComputedStyle(up);
      if (/(auto|scroll|hidden)/.test(style.overflowX + ' ' + style.overflowY)) {
        const frame = up.getBoundingClientRect();
        if (frame.right <= innerWidth + 1 && frame.bottom <= innerHeight + 1) { inPane = true; break; }
      }
    }
    if (!inPane) cut.push(node.id ? '#' + node.id : String(node.className || node.tagName).slice(0, 40));
  }
  let biggest = 0, biggestAt = '';
  for (const node of document.querySelectorAll('body *')) {
    if (node.closest('svg') || !visible(node)) continue;
    if (![...node.childNodes].some(child => child.nodeType === 3 && child.textContent.trim())) continue;
    const size = parseFloat(getComputedStyle(node).fontSize);
    if (size > biggest) { biggest = size; biggestAt = (node.id ? '#' + node.id : String(node.className || node.tagName)) + ': ' + node.textContent.trim().slice(0, 30); }
  }
  const box = selector => { const node = document.querySelector(selector); if (!node || !visible(node)) return null;
    const frame = node.getBoundingClientRect(); return {top: frame.top, bottom: frame.bottom, left: frame.left, right: frame.right, height: frame.height}; };
  const page = document.querySelector('.nb-page:not([hidden])');
  const start = document.querySelector('#tb-start');
  let startOffset = null;
  if (start && visible(start)) {
    const range = document.createRange();
    range.selectNodeContents(start);
    const label = range.getBoundingClientRect();
    const button = start.getBoundingClientRect();
    startOffset = [(label.left + label.right - button.left - button.right) / 2,
                   (label.top + label.bottom - button.top - button.bottom) / 2];
  }
  return {
    startOffset,
    scrollHeight: document.scrollingElement.scrollHeight, scrollWidth: document.scrollingElement.scrollWidth,
    innerHeight, innerWidth, tab: pcbx.current(), shownPage: page ? page.dataset.tab : '',
    cut: cut.slice(0, 6), biggest, biggestAt,
    toolbar: box('#toolbar'), status: box('#statusbar'), start: box('#tb-start') || box('#tb-stop'), pages: box('#nb-pages'),
    errors: window.__errors || [],
  };
})()"""

TEXTS = r"""(() => ({
  buttons: [...document.querySelectorAll('#toolbar button')].filter(node => !node.hidden).map(node => node.textContent.trim()),
  tabs: [...document.querySelectorAll('#nb-tabs .nb-tab')].map(node => ({
    id: node.dataset.tab, title: (node.querySelector('.nb-title') || {}).textContent || '',
    count: ((node.querySelector('.nb-count') || {}).textContent || '').trim(), selected: node.getAttribute('aria-selected')})),
  status: (document.querySelector('#sb-main') || {}).textContent || '',
  statusPill: Boolean(document.querySelector('#sb-main .k-pill .k-icon')),
  statusSpin: Boolean(document.querySelector('#sb-main .k-spin')),
  start: pcbx.current(),
  labels: [...document.querySelectorAll('#toolbar .tb-field')].filter(node => !node.hidden).map(node => node.firstChild.textContent.trim()),
}))()"""

KIT = r"""(async () => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const out = {};
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;left:0;top:0;width:600px;height:300px';
  document.body.appendChild(box);
  const halves = pcbx.ui.split(box, {left: '<b>L</b>', right: 'R', ratio: 0.4});
  out.split = [Math.round(halves.left.getBoundingClientRect().width), Math.round(halves.right.getBoundingClientRect().width),
    halves.left.textContent, halves.right.textContent];
  let picked = null;
  let ran = 0;
  const list = pcbx.ui.list(halves.left, [
    {level: 'error', text: 'U1 is missing', fix: 'Add it', action: {label: 'Add U1', run: () => { ran += 1; }}, refs: ['U1']},
    {level: 'warn', text: 'C1 over the edge'},
    {level: 'note', text: 'A note'},
    {level: 'info', text: 'Another note'},
  ], {onSelect: item => { picked = item; }});
  out.counts = list.counts();
  out.filters = [...list.element.querySelectorAll('.k-filters label')].map(label => label.textContent.replace(/\s+/g, ' ').trim());
  list.element.querySelector('.k-row[data-level="error"]').click();
  await wait(50);
  out.picked = picked && picked.text;
  out.detail = list.element.querySelector('.k-detail').textContent.replace(/\s+/g, ' ').trim();
  list.element.querySelector('.k-detail button').click();
  out.ran = ran;
  const notes = list.element.querySelector('.k-filters input[data-level="note"]');
  notes.click();
  await wait(50);
  out.rowsAfterFilter = list.element.querySelectorAll('.k-row').length;
  out.rowRefs = (list.element.querySelector('.k-row[data-level="error"]') || {dataset: {}}).dataset.refs || '';
  const pill = pcbx.ui.pill('error', 'Not ready');
  out.pill = [pill.textContent, Boolean(pill.querySelector('svg.k-icon'))];
  const form = pcbx.ui.form(halves.right, [{label: 'Time limit', control: '<select><option>5 minutes</option></select>', hint: 'why'}]);
  out.form = form.querySelectorAll('.k-label').length + ':' + form.querySelectorAll('select').length;
  out.button = pcbx.ui.button('Make Order Files', () => {}, {primary: true}).className;
  box.remove();
  pcbx.tab({id: 'history', title: 'History', order: 80, render: container => { container.innerHTML = '<p id="own-history">mine</p>'; }});
  pcbx.select('history');
  await wait(50);
  out.takeover = {own: Boolean(document.querySelector('#tab-history #own-history')),
    legacyHidden: document.querySelector('#history').hidden, shown: !document.querySelector('#tab-history').hidden,
    count: ((document.querySelector('#nb-tab-history .nb-count') || {}).textContent || '').trim()};
  pcbx.select('result');
  await wait(50);
  out.afterSelect = [pcbx.current(), document.querySelector('#tab-result').hidden, document.querySelector('#tab-history').hidden];
  return out;
})()"""


def _load_kit_socket():
    spec = importlib.util.spec_from_file_location("pcbx_ux_kit", UX / "kit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._Socket


def title_case_ok(label):
    """KiCad's header capitalization: every word capitalized but the short minor ones (not the first)."""
    words = [word for word in label.replace("+", " ").split() if word[:1].isalpha()]
    for index, word in enumerate(words):
        if index and word.lower() in MINOR:
            continue
        if word[0].islower():
            return False
    return True


@unittest.skipUnless(EDGE.is_file() and (UX / "kit.py").is_file()
                     and all((UX / "work" / person / "board" / "pcbx_out" / run).is_dir() for person, run in CASES.items()),
                     "needs Microsoft Edge and the reviewers' runs in ux/work")
class ShellOnRealRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = Path(tempfile.mkdtemp(prefix="pcbx_shell_"))
        cls.servers = {}
        cls.urls = {}
        environment = {**os.environ, "PCBX_UI_REVIEW": "1"}
        for person, run in CASES.items():
            target = cls.temp / person
            shutil.copytree(UX / "work" / person / "board", target, ignore=shutil.ignore_patterns("*.lck", "edge"))
            for folder in (target / "pcbx_out").iterdir():
                if folder.is_dir() and folder.name != run and not folder.name.startswith("prepared_"):
                    shutil.rmtree(folder, ignore_errors=True)
                elif folder.suffix == ".log" and folder.stem != run:
                    folder.unlink()
            if person == RUNNING_ON:
                cls.fake_log = cls._fake_running_run(target / "pcbx_out")
            boards = sorted(target.glob("*.kicad_pcb"))
            board = next((path for path in boards if (target / (path.stem + ".kicad_pro")).is_file()), boards[0])
            server = subprocess.Popen([str(PYTHON), "-m", "pcbx.ui", str(board)], cwd=str(ES2), stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
                                      text=True, env=environment)
            cls.servers[person] = server
            cls.urls[person] = json.loads(server.stdout.readline())["url"]
        profile = cls.temp / "edge"
        profile.mkdir()
        cls.browser = subprocess.Popen([str(EDGE), "--headless=new", "--disable-gpu", "--no-first-run",
                                        "--no-default-browser-check", f"--user-data-dir={profile}",
                                        "--remote-debugging-port=0", "--window-size=1280,720", "about:blank"],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=NO_WINDOW)
        port_file = profile / "DevToolsActivePort"
        deadline = time.time() + 60
        while not port_file.exists() and time.time() < deadline:
            time.sleep(0.2)
        port = int(port_file.read_text().split()[0])
        targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=30).read())
        page = next(target for target in targets if target.get("type") == "page")
        cls.socket = _load_kit_socket()(page["webSocketDebuggerUrl"])
        cls.counter = 0
        cls._call("Page.enable")
        cls._call("Runtime.enable")
        cls._call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
        cls._call("Page.addScriptToEvaluateOnNewDocument", source=(
            "window.__errors=[];window.addEventListener('error',e=>window.__errors.push(String(e.message)));"
            "window.addEventListener('unhandledrejection',e=>window.__errors.push(String(e.reason)));"))
        cls.keep_fresh = True
        threading.Thread(target=cls._touch_fake_log, daemon=True).start()
        cls.shapes = {}                # (person, width, tab) -> SHAPE
        cls.texts = {}
        for person in CASES:
            for width, height in SIZES:
                cls._call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
                cls._call("Page.navigate", url=cls.urls[person] + "&theme=light")
                cls._wait_ready()
                if width == SIZES[0][0]:
                    cls.texts[person] = cls._js(TEXTS)
                for tab in TABS:
                    cls._js(f"pcbx.select('{tab}')")
                    time.sleep(0.8 if tab not in ("result", "pictures", "board") else 1.6)
                    cls.shapes[(person, width, tab)] = cls._js(SHAPE)
        cls._call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1, mobile=False)
        cls._call("Page.navigate", url=cls.urls["P04"] + "&theme=light")
        cls._wait_ready()
        cls.kit = cls._js(KIT)

    @classmethod
    def _wait_ready(cls):
        deadline = time.time() + 60
        while time.time() < deadline:
            time.sleep(0.5)
            ready = cls._js("Boolean(window.pcbx && pcbx.current && pcbx.current() && document.querySelector('#nb-tabs .nb-tab')"
                            " && typeof S !== 'undefined' && S.facts && S.runs.length && S.details[S.runs[0].name])")
            if ready:
                break
        time.sleep(2.0)

    @classmethod
    def _fake_running_run(cls, out):
        """A run that looks running (a fresh log, no result yet): 3 groups, started 120 s ago with a 60 s limit."""
        name = "all_20991231_235900"
        (out / name).mkdir(parents=True, exist_ok=True)
        head = {"argv": ["python", "-m", "pcbx", "all"], "started": time.time() - 120, "time_limit": 60, "label": ""}
        (out / f"{name}.log").write_text(json.dumps(head) + "\n", encoding="utf-8")
        log = out / name / "log.txt"
        log.write_text("\n".join([
            "23:59:01     1.0s  place: 3 blocks in this order: U1_unknown, P1_conn, P2_conn",
            "23:59:30    30.0s  U1_unknown: LOCKED",
        ]) + "\n", encoding="utf-8")
        return log

    @classmethod
    def _touch_fake_log(cls):
        """The server holds a run without its process running while its pcbx_out/<name>.log is fresh (< 20 s)."""
        while getattr(cls, "keep_fresh", False):
            for path in (cls.fake_log, cls.fake_log.parent.parent / f"{cls.fake_log.parent.name}.log"):
                try:
                    os.utime(path, None)
                except OSError:
                    pass
            time.sleep(3)

    @classmethod
    def tearDownClass(cls):
        cls.keep_fresh = False
        try:
            cls.socket.close()
        except Exception:
            pass
        for process in [cls.browser, *cls.servers.values()]:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True,
                           stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        time.sleep(1.0)
        shutil.rmtree(cls.temp, ignore_errors=True)

    @classmethod
    def _call(cls, method, **params):
        cls.counter += 1
        mine = cls.counter
        cls.socket.send(json.dumps({"id": mine, "method": method, "params": params}))
        while True:
            message = json.loads(cls.socket.receive())
            if message.get("id") == mine:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message.get("result", {})

    @classmethod
    def _js(cls, expression):
        result = cls._call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in result:
            raise RuntimeError(str(result["exceptionDetails"])[:300])
        return result.get("result", {}).get("value")

    # ------------------------------------------------------------------------------------------ one screen
    def test_no_page_scroll_on_any_tab(self):
        for (person, width, tab), shape in self.shapes.items():
            with self.subTest(person=person, width=width, tab=tab):
                self.assertEqual(shape["tab"], tab)
                self.assertEqual(shape["shownPage"], tab)
                self.assertLessEqual(shape["scrollHeight"], shape["innerHeight"], "the page scrolls")
                self.assertLessEqual(shape["scrollWidth"], shape["innerWidth"], "the page scrolls sideways")

    def test_toolbar_and_status_bar_in_view(self):
        for (person, width, tab), shape in self.shapes.items():
            with self.subTest(person=person, width=width, tab=tab):
                self.assertIsNotNone(shape["toolbar"])
                self.assertIsNotNone(shape["status"])
                self.assertIsNotNone(shape["start"], "no Start / Stop in the toolbar")
                self.assertLessEqual(shape["toolbar"]["height"], 34)
                self.assertLessEqual(shape["status"]["height"], 24)
                self.assertLessEqual(shape["status"]["bottom"], shape["innerHeight"] + 0.5)
                self.assertLessEqual(shape["start"]["right"], shape["innerWidth"])
                if person != RUNNING_ON:
                    self.assertIsNotNone(shape["startOffset"])
                    for offset in shape["startOffset"]:
                        self.assertLessEqual(abs(offset), 1.0, "Start label is not centered")
                self.assertLessEqual(shape["pages"]["bottom"], shape["status"]["top"] + 0.5)

    def test_nothing_cut_off(self):
        for (person, width, tab), shape in self.shapes.items():
            with self.subTest(person=person, width=width, tab=tab):
                self.assertEqual(shape["cut"], [])

    def test_text_size_is_kicads(self):
        for (person, width, tab), shape in self.shapes.items():
            with self.subTest(person=person, width=width, tab=tab):
                self.assertLessEqual(shape["biggest"], 13, shape["biggestAt"])

    def test_no_script_errors(self):
        for (person, width, tab), shape in self.shapes.items():
            with self.subTest(person=person, width=width, tab=tab):
                self.assertEqual(shape["errors"], [])

    # ------------------------------------------------------------------------------------------ the notebook
    def test_tabs_with_counts(self):
        for person, texts in self.texts.items():
            with self.subTest(person=person):
                titles = [tab["title"] for tab in texts["tabs"]]
                self.assertEqual(titles, ["Board", "Run", "Result", "Pictures", "Fab", "Tools", "Values", "History", "Log"])
                counts = {tab["id"]: tab["count"] for tab in texts["tabs"]}
                self.assertRegex(counts["history"], r"^\(\d+\)$")
                self.assertRegex(counts["result"], r"^\(\d+\)$", "the Result tab has no count")
                self.assertEqual(sum(tab["selected"] == "true" for tab in texts["tabs"]), 1)

    def test_start_tab(self):
        self.assertEqual(self.texts["P04"]["start"], "board")
        self.assertEqual(self.texts[RUNNING_ON]["start"], "run", "a running run opens the Run tab")

    def test_toolbar_words(self):
        for person, texts in self.texts.items():
            with self.subTest(person=person):
                for label in texts["buttons"]:
                    self.assertTrue(title_case_ok(label), f"not Title Case: {label!r}")
                    self.assertFalse(label.endswith("."), label)
                self.assertIn("What to run", texts["labels"])

    def test_status_bar(self):
        done = self.texts["P04"]
        self.assertTrue(done["statusPill"], "the last verdict needs its pill with its icon")
        self.assertIn("Not ready", done["status"])
        running = self.texts[RUNNING_ON]
        self.assertTrue(running["statusSpin"], running["status"])
        self.assertIn("Place + route", running["status"])
        self.assertIn("of 1:00", running["status"])
        self.assertIn("Stop", running["buttons"])

    # ------------------------------------------------------------------------------------------ the kit
    def test_kit_pieces(self):
        kit = self.kit
        self.assertEqual(kit["split"][2:], ["L", "R"])
        self.assertLess(abs(kit["split"][0] / max(1, kit["split"][0] + kit["split"][1]) - 0.4), 0.03, kit["split"])
        self.assertEqual(kit["counts"]["error"], 1)
        self.assertEqual(kit["counts"]["warning"], 1)
        self.assertEqual(kit["counts"]["note"], 2)
        self.assertEqual(kit["filters"][:3], ["Errors 1", "Warnings 1", "Notes 2"])
        self.assertEqual(kit["picked"], "U1 is missing")
        self.assertIn("What to do: Add it", kit["detail"])
        self.assertEqual(kit["ran"], 1)
        self.assertEqual(kit["rowsAfterFilter"], 2)
        self.assertEqual(kit["rowRefs"], "U1")
        self.assertEqual(kit["pill"], ["Not ready", True])
        self.assertEqual(kit["form"], "1:1")
        self.assertIn("primary", kit["button"])

    def test_tab_file_takes_a_tab_over(self):
        takeover = self.kit["takeover"]
        self.assertTrue(takeover["own"])
        self.assertTrue(takeover["legacyHidden"])
        self.assertTrue(takeover["shown"])
        self.assertRegex(takeover["count"], r"^\(\d+\)$", "the built-in count is kept")
        self.assertEqual(self.kit["afterSelect"], ["result", False, True])


if __name__ == "__main__":
    unittest.main()
