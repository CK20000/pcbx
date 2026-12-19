"""
pcbx/tests/test_ui_tabs_a.py - BUILDER-A's tabs of the one-screen page (ROUND UI-3, order 53): Board (A-831), Fab and
Values (A-832), on the reviewers' real boards and runs, in a hidden Edge at 990 x 650 and 1280 x 720.

    .venv\\Scripts\\python.exe -m unittest pcbx.tests.test_ui_tabs_a -v

Every tab: the page itself never scrolls, no script error, KiCad's text size (12 px; nothing above 13 px) and its text
case (Title Case buttons without a trailing period). Board: KiCad's DRC list - one line per health item with its icon,
the first problem selected with its What to do and its button, its own lines (the pads that differ) in the detail.
The boards are copied to a temporary folder first; nothing of ux/work is written. Skipped without Edge or the runs.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ES2 = Path(__file__).resolve().parents[2]
UX = ES2 / "ux"
PYTHON = ES2 / ".venv" / "Scripts" / "python.exe"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SIZES = ((990, 650), (1280, 720))
BOARDS = {           # reviewer: the run kept in the copy (the others are left out: a short history)
    "P04": "all_20261212_160715",       # U1 missing: an error line with its button
    "P14": "all_20261212_161904",       # 13 pads whose net differs: a warning with its own lines
    "P19": "all_20261212_163920",       # the big board (216 parts, 205 not in the schematic)
}

SHAPE = r"""(() => {
  const visible = element => {
    const box = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    return box.width > 0 && box.height > 0 && style.display !== 'none' && style.visibility !== 'hidden';
  };
  const all = [...document.querySelectorAll('body *')].filter(element => !element.closest('svg') && visible(element));
  const texts = all.filter(element => [...element.childNodes].some(node => node.nodeType === 3 && node.textContent.trim()));
  return {
    scroll: document.scrollingElement.scrollHeight,
    inner: innerHeight,
    width: document.scrollingElement.scrollWidth,
    innerWidth: innerWidth,
    sizes: [...new Set(texts.map(element => parseFloat(getComputedStyle(element).fontSize)))],
    buttons: all.filter(element => element.tagName === 'BUTTON').map(element => element.textContent.trim()).filter(Boolean),
    errors: window.__errors || [],
  };
})()"""

BOARD_TAB = r"""(async () => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  for (const end = Date.now() + 90000; Date.now() < end && !document.querySelector('.bx-tab .k-row');) await wait(250);
  await wait(400);
  const tab = document.querySelector('.bx-tab');
  if (!tab) return null;
  const rows = [...tab.querySelectorAll('.k-row')];
  const chosen = tab.querySelector('.k-row[aria-selected="true"]');
  const detail = tab.querySelector('.k-detail');
  const strip = document.querySelector('#nb-tab-board');
  return {
    rows: rows.map(row => ({level: row.dataset.level, text: row.textContent.trim(), icon: Boolean(row.querySelector('svg'))})),
    chosen: chosen ? chosen.textContent.trim() : '',
    fix: detail ? ((detail.querySelector('.k-d-fix') || {}).textContent || '').trim() : '',
    button: detail ? ((detail.querySelector('.k-d-acts button') || {}).textContent || '').trim() : '',
    lines: detail ? [...detail.querySelectorAll('.bx-lines li')].map(item => item.textContent.trim()) : [],
    filters: [...tab.querySelectorAll('.k-filters label')].map(label => label.textContent.trim()),
    summary: ((tab.querySelector('.bx-summary') || {}).textContent || '').trim(),
    picture: Boolean(tab.querySelector('.bx-picture svg')),
    strip: strip ? strip.textContent.trim() : '',
    repeatedIcons: tab.querySelectorAll('.k-filters .k-icon, .k-detail .k-icon').length
      + (strip ? strip.querySelectorAll('.k-icon').length : 0),
    filterBoxes: tab.querySelectorAll('.k-filters input[type="checkbox"]').length,
    leftScrolls: (() => { const box = tab.querySelector('.k-rows'); return box ? getComputedStyle(box).overflowY : ''; })(),
  };
})()"""


FAB_TAB = r"""(async () => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  for (const end = Date.now() + 90000; Date.now() < end && !document.querySelector('.fx-tab .k-row');) await wait(250);
  for (const end = Date.now() + 15000; Date.now() < end && /Reading/.test((document.querySelector('.fx-changes') || {}).textContent || '');) await wait(250);
  await wait(400);
  const tab = document.querySelector('.fx-tab');
  if (!tab) return null;
  const detail = tab.querySelector('.k-detail');
  const strip = document.querySelector('#nb-tab-fab');
  return {
    pill: ((tab.querySelector('.fx-pill .k-pill') || {}).textContent || '').trim(),
    title: ((tab.querySelector('.fx-title') || {}).textContent || '').trim(),
    rows: [...tab.querySelectorAll('.k-row')].map(row => ({level: row.dataset.level, text: row.textContent.trim()})),
    chosen: ((tab.querySelector('.k-row[aria-selected="true"]') || {}).textContent || '').trim(),
    button: detail ? ((detail.querySelector('.k-d-acts button') || {}).textContent || '').trim() : '',
    order: [...tab.querySelectorAll('.fx-order button')].map(button => button.textContent.trim()),
    changes: ((tab.querySelector('.fx-sum') || {}).textContent || '').trim(),
    changeRows: [...tab.querySelectorAll('.fx-lab')].map(label => label.textContent.trim()),
    strip: strip ? strip.textContent.trim() : '',
  };
})()"""

VALUES_TAB = r"""(async () => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  for (const end = Date.now() + 90000; Date.now() < end && !document.querySelector('.vx-table tr[data-key]');) await wait(250);
  await wait(300);
  const tab = document.querySelector('.vx-tab');
  if (!tab) return null;
  const read = () => ({
    count: ((tab.querySelector('.vx-count') || {}).textContent || '').trim(),
    rows: [...tab.querySelectorAll('.vx-table tr[data-key]')].map(row => row.textContent.trim()),
    groups: [...tab.querySelectorAll('.vx-group .vx-g-name')].map(name => name.textContent.trim()),
    why: ((tab.querySelector('.vx-why') || {}).textContent || '').trim(),
    gridScrolls: getComputedStyle(tab.querySelector('.vx-grid')).overflowY,
  });
  const first = read();
  const search = tab.querySelector('.vx-search');
  search.value = 'clearance';
  search.dispatchEvent(new Event('input', {bubbles: true}));
  await wait(500);
  const searched = read();
  search.value = '';
  search.dispatchEvent(new Event('input', {bubbles: true}));
  const own = tab.querySelector('input[data-role="own"]');
  own.click();
  await wait(500);
  const all = read();
  own.click();
  return {first, searched, all};
})()"""

TOOL = r"""(async (name) => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  for (const end = Date.now() + 15000; Date.now() < end && ![...document.querySelectorAll('#tools-tabs button')].some(b => b.textContent.trim() === name);) await wait(250);
  const button = [...document.querySelectorAll('#tools-tabs button')].find(b => b.textContent.trim() === name);
  if (!button) return null;
  button.click();
  await wait(300);
  return true;
})"""

AREAS_TOOL = TOOL + r"""('Areas').then(async found => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  if (!found) return null;
  for (const end = Date.now() + 90000; Date.now() < end && !document.querySelector('.ax-right .area-pick svg');) await wait(250);
  const left = document.querySelector('.ax-left');
  const right = document.querySelector('.ax-right');
  const svg = document.querySelector('.ax-right .area-pick svg');
  if (!left || !right || !svg) return {split: Boolean(left && right), picture: false};
  const pane = right.getBoundingClientRect();
  const box = svg.getBoundingClientRect();
  const fire = (type, x, y) => svg.dispatchEvent(new PointerEvent(type, {bubbles: true, clientX: x, clientY: y, button: 0, pointerId: 1}));
  fire('pointerdown', box.left + box.width * 0.3, box.top + box.height * 0.3);
  fire('pointermove', box.left + box.width * 0.6, box.top + box.height * 0.6);
  fire('pointerup', box.left + box.width * 0.6, box.top + box.height * 0.6);
  await wait(300);
  return {
    split: true,
    picture: true,
    fills: box.height / pane.height,
    leftScrolls: getComputedStyle(left).overflowY,
    box: [...document.querySelectorAll('.ax-left input[data-act="box"]')].map(input => input.value),
    buttons: [...document.querySelectorAll('.ax-panel button')].map(button => button.textContent.trim()).filter(Boolean),
  };
})"""

CHECKS_TOOL = TOOL + r"""('Checks').then(async found => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  if (!found) return null;
  for (const end = Date.now() + 90000; Date.now() < end && !(document.querySelector('.cx-panel .k-row') || /No check/.test((document.querySelector('.cx-title') || {}).textContent || ''));) await wait(250);
  await wait(300);
  const panel = document.querySelector('.cx-panel');
  if (!panel) return null;
  return {
    start: ((panel.querySelector('[data-act="start"]') || {}).textContent || '').trim(),
    pill: ((panel.querySelector('.cx-pill') || {}).textContent || '').trim(),
    title: ((panel.querySelector('.cx-title') || {}).textContent || '').trim(),
    sum: ((panel.querySelector('.cx-sum') || {}).textContent || '').trim(),
    rows: [...panel.querySelectorAll('.k-row')].map(row => ({level: row.dataset.level, text: row.textContent.trim()})),
    chosen: ((panel.querySelector('.k-row[aria-selected="true"]') || {}).textContent || '').trim(),
    lines: [...panel.querySelectorAll('.cx-lines li')].map(item => item.textContent.trim()),
    empty: ((panel.querySelector('.k-empty') || {}).textContent || '').trim(),
    filters: [...panel.querySelectorAll('.k-filters label')].map(label => label.textContent.trim()),
  };
})"""

HISTORY_TAB = r"""(async () => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  for (const end = Date.now() + 60000; Date.now() < end && !document.querySelector('.hx-tab tr[data-name]');) await wait(250);
  await wait(300);
  const tab = document.querySelector('.hx-tab');
  if (!tab) return null;
  const out = {
    rows: [...tab.querySelectorAll('tr[data-name]')].map(row => ({
      word: row.querySelector('.hx-res').textContent.trim(), icon: Boolean(row.querySelector('.hx-res svg, .hx-res .k-spin')),
      selected: row.getAttribute('aria-selected') === 'true', says: row.querySelector('.hx-says').textContent.trim()})),
    filters: [...tab.querySelectorAll('.hx-filters label')].map(label => label.textContent.trim()),
    buttons: [...tab.querySelectorAll('.hx-acts button')].map(button => button.textContent.trim()),
    strip: ((document.querySelector('#nb-tab-history') || {}).textContent || '').trim(),
  };
  const last = [...tab.querySelectorAll('tr[data-name]')].pop();
  if (last) {
    last.click();
    for (const end = Date.now() + 30000; Date.now() < end && document.querySelector('#nb-tab-result') && document.querySelector('#nb-tab-result').getAttribute('aria-selected') !== 'true';) await wait(250);
  }
  out.resultSelected = (document.querySelector('#nb-tab-result') || {getAttribute: () => ''}).getAttribute('aria-selected') === 'true';
  return out;
})()"""

LOG_TAB = r"""(async () => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  for (const end = Date.now() + 90000; Date.now() < end && !/lines/.test((document.querySelector('.lx-meta') || {}).textContent || '');) await wait(250);
  await wait(300);
  const tab = document.querySelector('.lx-tab');
  if (!tab) return null;
  const lines = () => (tab.querySelector('.lx-pane').textContent || '').split('\n').filter(Boolean);
  const out = {meta: tab.querySelector('.lx-meta').textContent.trim(), all: lines().length,
               font: getComputedStyle(tab.querySelector('.lx-pane')).fontFamily,
               paneScrolls: getComputedStyle(tab.querySelector('.lx-pane')).overflowY};
  const only = tab.querySelector('input[data-role="only"]');
  only.click();
  await wait(400);
  out.problems = lines();
  only.click();
  const filter = tab.querySelector('input[data-role="filter"]');
  filter.value = 'LOCKED';
  filter.dispatchEvent(new Event('input', {bubbles: true}));
  await wait(500);
  out.filtered = lines();
  filter.value = '';
  filter.dispatchEvent(new Event('input', {bubbles: true}));
  return out;
})()"""

PROBES = {"board": BOARD_TAB, "fab": FAB_TAB, "values": VALUES_TAB, "areas": AREAS_TOOL, "checks": CHECKS_TOOL,
          "history": HISTORY_TAB, "log": LOG_TAB}
TABS = {"board": ("P04", "P14", "P19"), "fab": ("P04", "P14"), "values": ("P04", "P14"), "areas": ("P04",),
        "checks": ("P04", "P19"), "history": ("P19",), "log": ("P04",)}
URL_TAB = {"areas": "tools", "checks": "tools"}
ROOTS = {"board": ".bx-tab", "fab": ".fx-tab", "values": ".vx-tab", "areas": "#tools-tabs button", "checks": "#tools-tabs button",
         "history": ".hx-tab", "log": ".lx-tab"}         # the tab file has loaded and drawn itself


def _socket_class():
    spec = importlib.util.spec_from_file_location("pcbx_ux_kit", UX / "kit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._Socket


def _ready():
    return EDGE.is_file() and (UX / "kit.py").is_file() and all(
        (UX / "work" / person / "board" / "pcbx_out" / run).is_dir() for person, run in BOARDS.items())


@unittest.skipUnless(_ready(), "needs Microsoft Edge and the reviewers' runs in ux/work")
class TabsOnRealBoards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = Path(tempfile.mkdtemp(prefix="pcbx_tabs_a_"))
        cls.servers = {}
        cls.urls = {}
        environment = {**os.environ, "PCBX_UI_REVIEW": "1"}
        for person, run in BOARDS.items():
            target = cls.temp / person
            shutil.copytree(UX / "work" / person / "board", target, ignore=shutil.ignore_patterns("*.lck", "edge"))
            for folder in (target / "pcbx_out").iterdir():
                kept = folder.name.startswith(("prepared_", "check_"))          # pcbx's copies and the board's checks
                if folder.is_dir() and folder.name != run and not kept:
                    shutil.rmtree(folder, ignore_errors=True)
                elif folder.suffix == ".log" and folder.stem != run and not kept:
                    folder.unlink()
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
        cls.socket = _socket_class()(page["webSocketDebuggerUrl"])
        cls.counter = 0
        cls._call("Page.enable")
        cls._call("Runtime.enable")
        cls._call("Page.addScriptToEvaluateOnNewDocument", source=(
            "window.__errors=[];window.addEventListener('error',e=>window.__errors.push(String(e.message)));"
            "window.addEventListener('unhandledrejection',e=>window.__errors.push(String(e.reason)));"))
        cls.seen = {}
        for tab, people in TABS.items():
            for person in people:
                for width, height in SIZES:
                    cls._call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1,
                              mobile=False)
                    cls._open(f"{cls.urls[person]}&theme=light&tab={URL_TAB.get(tab, tab)}", URL_TAB.get(tab, tab), ROOTS[tab])
                    probe = cls._js(f"Promise.race([{PROBES[tab]}, new Promise(done => setTimeout(() => done('timed out'), 110000))])")
                    time.sleep(0.3)
                    cls.seen[(tab, person, width)] = {"probe": probe, "shape": cls._js(SHAPE)}

    @classmethod
    def tearDownClass(cls):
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
    def _open(cls, url, tab, root):
        """Go to the page and wait until THAT document shows its tab, drawn by the tab file (a big board on a busy
        machine may take a minute; the old page's work must not answer the probe)."""
        cls._call("Page.navigate", url=url)
        port = url.split("/")[2]
        deadline = time.time() + 150
        while time.time() < deadline:
            time.sleep(0.5)
            try:
                ready = cls._js(f"location.host === {json.dumps(port)} && location.search.includes('tab={tab}') "
                                f"&& document.readyState === 'complete' && Boolean(window.pcbx && pcbx.current "
                                f"&& pcbx.current() === {json.dumps(tab)}) && Boolean(document.querySelector({json.dumps(root)}))")
            except RuntimeError:
                ready = False
            if ready:
                return True
        return False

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

    # ------------------------------------------------------------------ every tab
    def test_one_screen_no_page_scroll_and_kicad_text(self):
        for (tab, person, width), seen in self.seen.items():
            with self.subTest(tab=tab, person=person, width=width):
                shape = seen["shape"]
                self.assertLessEqual(shape["scroll"], shape["inner"], "the page itself scrolls")
                self.assertLessEqual(shape["width"], shape["innerWidth"], "the page scrolls sideways")
                self.assertEqual(shape["errors"], [])
                self.assertTrue(shape["sizes"], "no text on the screen")
                self.assertLessEqual(max(shape["sizes"]), 13, shape["sizes"])
                self.assertIn(12, shape["sizes"])

    def test_buttons_in_title_case_without_a_period(self):
        small = {"a", "an", "the", "and", "or", "to", "of", "in", "on", "at", "by", "for", "with", "as", "from"}
        for (tab, person, width), seen in self.seen.items():
            for label in seen["shape"]["buttons"]:
                with self.subTest(tab=tab, person=person, label=label):
                    self.assertFalse(label.endswith(".") and not label.endswith("..."), label)   # "Reading ..." is a state
                    words = [word for word in re.split(r"\s+", label) if word and word[0].isalpha()]
                    for index, word in enumerate(words):
                        if 0 < index < len(words) - 1 and word in small:
                            continue
                        self.assertFalse(word[0].islower() and not word.startswith("pcbx"), label)

    # ------------------------------------------------------------------ Board (A-831)
    def test_board_is_a_drc_list_with_icons_and_counted_filters(self):
        for (tab, person, width), seen in self.seen.items():
            if tab != "board":
                continue
            with self.subTest(person=person, width=width):
                board = seen["probe"]
                self.assertIsNotNone(board, "no Board tab")
                self.assertGreaterEqual(len(board["rows"]), 4)
                self.assertTrue(all(row["icon"] for row in board["rows"]))
                self.assertEqual(board["repeatedIcons"], 0)
                self.assertEqual(board["filterBoxes"], len(board["filters"]))
                self.assertNotIn("pcbx could not read the board", [row["text"] for row in board["rows"]])
                levels = [row["level"] for row in board["rows"]]
                order = ["error", "warning", "note", "ok"]
                self.assertEqual(levels, sorted(levels, key=order.index), "the worst first")
                self.assertTrue(any(re.match(r"^Errors \d+$", text) for text in board["filters"]), board["filters"])
                self.assertIn(board["leftScrolls"], ("auto", "scroll"))
                self.assertTrue(board["picture"], "no board picture on the right")
                self.assertRegex(board["summary"], r"^\d+ parts")

    def test_board_selects_the_first_problem_with_what_to_do_and_its_button(self):
        board = self.seen[("board", "P04", 990)]["probe"]
        self.assertEqual(board["chosen"], "U1 (ECC83) is in the schematic but not on the board")
        self.assertIn("Valve:Valve_ECC-83-2", board["fix"])
        self.assertEqual(board["button"], "Add U1 (Valve:Valve_ECC-83-2) to the Copy")
        self.assertRegex(board["strip"], r"^Board \(2\)$")

    def test_board_detail_lists_the_pads_that_differ(self):
        board = self.seen[("board", "P14", 990)]["probe"]
        self.assertTrue(board["chosen"].startswith("All 13 pads"), board["chosen"])
        self.assertEqual(len(board["lines"]), 13)
        self.assertIn("C1.1: board +9V → schematic no wire", board["lines"])

    def test_big_board_reads(self):
        board = self.seen[("board", "P19", 1280)]["probe"]
        self.assertTrue(any("parts on the board that the schematic does not have" in row["text"] for row in board["rows"]))

    # ------------------------------------------------------------------ Fab (A-832)
    def test_fab_says_not_yet_with_the_missing_part_first_and_its_button(self):
        for width, _height in SIZES:
            with self.subTest(width=width):
                fab = self.seen[("fab", "P04", width)]["probe"]
                self.assertIsNotNone(fab, "no Fab tab")
                self.assertEqual(fab["pill"], "Not Yet")
                self.assertEqual(fab["rows"][0]["level"], "error")
                self.assertEqual(fab["chosen"], "U1 is in the schematic but not on the board.")
                self.assertEqual(fab["button"], "Add U1 and Run Again")
                self.assertEqual(fab["order"], ["Make Order Files Anyway"])
                self.assertEqual(fab["changes"], "10 parts moved, 19 tracks added, nothing removed")
                self.assertEqual(fab["changeRows"], ["Parts", "Copper", "Copper zones", "Design rules", "KiCad's check"])
                self.assertEqual(fab["strip"], "Fab (2)")          # the error and the warning; a note is not counted
                levels = [row["level"] for row in fab["rows"]]
                self.assertIn("ok", levels)                          # what pcbx proved
                self.assertIn("note", levels)                        # what it did not check

    def test_fab_check_first_when_only_a_warning_is_left(self):
        fab = self.seen[("fab", "P14", 990)]["probe"]
        self.assertEqual(fab["pill"], "Check First")
        self.assertNotIn("error", [row["level"] for row in fab["rows"]])
        self.assertTrue(fab["changes"].startswith("5 parts moved"), fab["changes"])

    # ------------------------------------------------------------------ Values (A-832)
    def test_values_grid_with_groups_search_and_why(self):
        for person in TABS["values"]:
            with self.subTest(person=person):
                values = self.seen[("values", person, 990)]["probe"]
                self.assertIsNotNone(values, "no Values tab")
                first = values["first"]
                self.assertRegex(first["count"], r"^\d+ shown · \d+ of this board · \d+ in all$")
                self.assertEqual(first["groups"][0], "All")
                self.assertIn("Tracks and vias", first["groups"])
                self.assertGreater(len(first["rows"]), 5)
                self.assertIn(first["gridScrolls"], ("auto", "scroll"))
                self.assertTrue(first["why"], "the Why pane is empty")
                searched = values["searched"]
                self.assertTrue(searched["rows"])
                self.assertLess(len(searched["rows"]), len(first["rows"]))
                self.assertGreater(len(values["all"]["rows"]), len(first["rows"]), "unticking 'Only this board's own' shows more")

    # ------------------------------------------------------------------ the Areas and Checks pages of Tools (A-833)
    def test_areas_page_fits_its_pane_with_the_board_filling_the_right(self):
        for width, _height in SIZES:
            with self.subTest(width=width):
                areas = self.seen[("areas", "P04", width)]["probe"]
                self.assertIsNotNone(areas, "no Areas page")
                self.assertTrue(areas["split"] and areas["picture"], areas)
                self.assertGreater(areas["fills"], 0.6, "the board picture does not fill the right pane")
                self.assertIn(areas["leftScrolls"], ("auto", "scroll"))
                self.assertTrue(all(areas["box"]), f"a box dragged on the board fills its corners: {areas['box']}")
                self.assertIn("Define the Area", areas["buttons"])

    def test_checks_page_is_kicads_drc_list(self):
        checks = self.seen[("checks", "P19", 990)]["probe"]
        self.assertIsNotNone(checks, "no Checks page")
        self.assertEqual(checks["start"], "Start a Check")
        self.assertEqual(checks["pill"], "Check")
        self.assertRegex(checks["sum"], r"^KiCad's errors 0 · Not connected 472 · Board vs schematic 199 · pcbx's checks")
        self.assertEqual(checks["rows"][0], {"level": "warning", "text": "472 connections not made yet, in 124 nets"})
        self.assertEqual(checks["chosen"], "472 connections not made yet, in 124 nets")
        self.assertIn("/GND: 144", checks["lines"])
        self.assertIn("Notes 19", checks["filters"])
        empty = self.seen[("checks", "P04", 990)]["probe"]
        self.assertEqual(empty["empty"], "No check of this board yet: press Start a Check")
        self.assertEqual(empty["rows"], [])

    # ------------------------------------------------------------------ History and Log (A-834)
    def test_history_lists_the_runs_with_their_verdicts_and_loads_one_in_result(self):
        for width, _height in SIZES:
            with self.subTest(width=width):
                history = self.seen[("history", "P19", width)]["probe"]
                self.assertIsNotNone(history, "no History tab")
                self.assertEqual([row["word"] for row in history["rows"]], ["Not ready", "Checked"])
                self.assertTrue(all(row["icon"] for row in history["rows"]))
                self.assertTrue(history["rows"][0]["selected"], "the run the Result tab shows is selected")
                self.assertEqual(history["rows"][0]["says"], "Not ready: 5 of 155 parts were not placed.")
                self.assertIn("Not ready 1", history["filters"])
                self.assertEqual(history["buttons"], ["Show in Result", "Open in KiCad", "Open the Folder"])
                self.assertEqual(history["strip"], "History (2)")
                self.assertTrue(history["resultSelected"], "a click on a run shows it in the Result tab")

    def test_log_in_a_monospace_pane_with_a_filter_and_only_problems(self):
        log = self.seen[("log", "P04", 990)]["probe"]
        self.assertIsNotNone(log, "no Log tab")
        self.assertRegex(log["meta"], r"^\d+ lines · \d+ problems?$")
        self.assertGreater(log["all"], 10)
        self.assertIn("Consolas", log["font"])
        self.assertIn(log["paneScrolls"], ("auto", "scroll"))
        self.assertLess(len(log["problems"]), log["all"])
        self.assertTrue(log["filtered"])
        self.assertTrue(all("locked" in line.lower() or line.startswith("No line") for line in log["filtered"]), log["filtered"][:3])


if __name__ == "__main__":
    unittest.main()
