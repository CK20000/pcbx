"""
pcbx/tests/test_ui_page.py - the page itself (pcbx/ui/static: app.js, index.html, style.css) on real runs, in a hidden
Edge (ROUND UI-2, BUILDER-C: C-921 ... C-925).

    .venv\\Scripts\\python.exe -m unittest pcbx.tests.test_ui_page -v

Rule 1: ONE honest verdict at the top of the Result - a pill with an icon AND a word, red / amber / green as the run
really ended; every coloured tile has its icon and its word; no counter negative or above its total.
Rule 2: no engine word on the screen (codes, exit codes, file names, run ids are only inside a closed Details).
Rule 4: a problem has its next step (the button that does it).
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

# reviewer: (the run, the pill's word, its tone, the next step's label or None)
CASES = {
    "P03": ("all_20261212_160518", "Not ready", "stop", "Run Again With 20 Minutes"),
    "P04": ("all_20261212_160715", "Not ready", "stop", "Add U1 and Run Again"),
    "P07": ("route_20261212_160922", "Check 1 thing", "warn", "Open the Result in KiCad"),
    "P14": ("all_20261212_161904", "Check 1 thing", "warn", "Open the Result in KiCad"),   # 13 pads differ (the fab check)
}
RUNNING_ON = "P14"            # the reviewer whose copy also gets a run that looks running (the run card)
RUN_CARD = r"""(() => {
  const section = document.querySelector('#progress');
  if (!section || section.hidden) return null;
  const said = document.querySelector('#p-limit-said');
  return {
    stages: [...section.querySelectorAll('#p-stages li')].map(item => [item.textContent.trim(), item.className]),
    work: (document.querySelector('#p-work') || {}).textContent || '',
    notices: [...section.querySelectorAll('#p-notices li')].map(item => item.textContent.trim()),
    limitSaid: said && !said.hidden ? said.textContent.trim() : '',
    logOpen: Boolean(document.querySelector('#p-log-box[open]')),
    stop: (document.querySelector('#p-stop') || {}).textContent || '',
  };
})()"""
ACTIONS_ON = "P04"
ACTIONS_PROBE = r"""(async () => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const out = {};
  pcbx.select('result');
  for (let i = 0; i < 40 && !document.querySelector('#r-pic svg [data-ref]'); i += 1) await wait(250);
  const rows = [...document.querySelectorAll('#tab-result .k-row')];
  const withRefs = rows.find(row => row.dataset.refs);
  out.lineRefs = withRefs ? withRefs.dataset.refs : '';
  const ref = out.lineRefs.split(' ')[0];
  const part = ref ? document.querySelector(`#r-pic svg [data-ref="${ref}"]`) : null;
  out.partRef = part ? ref : '';
  if (part) {
    rows[0].click();
    await wait(100);
    part.dispatchEvent(new MouseEvent('click', {bubbles: true, button: 0}));
    await wait(300);
  }
  const selected = document.querySelector('#tab-result .k-row[aria-selected="true"]');
  out.selectedRefs = selected ? selected.dataset.refs || '' : '';
  out.viewerOpen = !document.querySelector('#viewer').hidden;
  out.showForMissing = (RESULT.items || []).some(item => (item.refs || []).includes('U1'));
  out.buttons = [...document.querySelectorAll('#r-buttons button')].map(button => button.textContent.trim());
  const open = [...document.querySelectorAll('#r-buttons button')].find(button => /open (the result )?in kicad/i.test(button.textContent));
  if (open) {
    open.click();
    for (let i = 0; i < 20; i += 1) {
      await wait(250);
      const said = [...document.querySelectorAll('#tab-result .said')].find(node => !node.hidden && /kicad|open/i.test(node.textContent));
      if (said) { out.openSaid = said.textContent.trim(); break; }
    }
  }
  return out;
})()"""
ENGINE_WORDS = ("exit code", "gate passed", "gate failed", "the judge", "Deviations", "_unknown", "run.json",
                "open_nets.csv", "PLACED IN A HURRY", "bulk:", "owner's")

VISIBLE_TEXT = r"""(() => {
  const out = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const element = node.parentElement;
    const words = node.textContent.trim();
    if (!words || !element || element.closest('[hidden], script, style, .toast')) continue;
    const folded = element.closest('details:not([open])');
    if (folded && !element.closest('summary')) continue;
    if (element.closest('svg')) continue;
    const style = getComputedStyle(element);
    if (style.display === 'none' || style.visibility === 'hidden') continue;
    out.push(words.replace(/\s+/g, ' '));
  }
  return out.join(' | ');
})()"""

PAGE_SHAPE = r"""(() => {
  const visible = element => {
    const box = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    return box.width > 0 && box.height > 0 && style.display !== 'none' && style.visibility !== 'hidden';
  };
  const all = [...document.querySelectorAll('body *')].filter(visible);
  return {
    ellipsis: all.filter(element => !element.closest('.nb-own'))          // a tab file's own look is its builder's
      .filter(element => getComputedStyle(element).textOverflow === 'ellipsis').map(element => element.className).slice(0, 5),
    bigText: [...document.querySelectorAll('body *')].filter(visible).filter(element => !element.closest('svg'))
      .filter(element => [...element.childNodes].some(child => child.nodeType === 3 && child.textContent.trim()))
      .filter(element => parseFloat(getComputedStyle(element).fontSize) > 13).length,
    toolOpen: [...document.querySelectorAll('#tools-body .tool-body')].some(visible),
    logOpen: [...document.querySelectorAll('details')].some(box => box.open && box.querySelector('pre.log')),
    height: document.documentElement.scrollHeight,
    inner: innerHeight,
  };
})()"""

RESULT_STATE = r"""(() => {
  const head = document.querySelector('#r-head');
  if (!head || !head.querySelector('.k-pill')) return null;
  const tone = ['stop', 'warn', 'ok'].find(level => head.classList.contains('t-' + level)) || '';
  const tiles = [...document.querySelectorAll('#r-summary .rs-item')].map(tile => ({
    tone: ['stop', 'warn', 'ok'].find(level => tile.classList.contains('t-' + level)) || '',
    label: (tile.querySelector('.rs-lab') || {}).textContent || '',
    number: (tile.querySelector('.rs-num') || {}).textContent || '',
    word: ((tile.querySelector('.rs-state') || {}).textContent || '').trim(),
    icon: Boolean(tile.querySelector('.rs-state .icon svg')),
  }));
  const next = document.querySelector('#r-buttons button.primary');
  return {
    pill: ((head.querySelector('.k-pill b') || {}).textContent || '').trim(),
    pillIcon: Boolean(head.querySelector('.k-pill svg.k-icon')),
    tone,
    title: ((document.querySelector('#r-title') || {}).textContent || '').trim(),
    next: next ? next.textContent.trim() : null,
    tiles,
    lines: [...document.querySelectorAll('#tab-result .k-row')].map(row => [row.dataset.level, row.textContent.trim()]),
    detailsClosed: [...document.querySelectorAll('#tab-result details')].every(box => !box.open),
    fabSettled: typeof S !== 'undefined' && Boolean(S.fab[(shownRun() || {}).name]) && !S.fab[(shownRun() || {}).name].loading,
    shownRun: typeof S !== 'undefined' ? S.pinned : '',
  };
})()"""


def _load_kit_socket():
    spec = importlib.util.spec_from_file_location("pcbx_ux_kit", UX / "kit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._Socket


@unittest.skipUnless(EDGE.is_file() and (UX / "kit.py").is_file()
                     and all((UX / "work" / person / "board" / "pcbx_out" / run).is_dir()
                             for person, (run, *_rest) in CASES.items()),
                     "needs Microsoft Edge and the reviewers' runs in ux/work")
class PageOnRealRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = Path(tempfile.mkdtemp(prefix="pcbx_page_"))
        cls.servers = {}
        cls.urls = {}
        environment = {**os.environ, "PCBX_UI_REVIEW": "1"}
        for person, (run, *_rest) in CASES.items():
            source = UX / "work" / person / "board"
            target = cls.temp / person
            shutil.copytree(source, target, ignore=shutil.ignore_patterns("*.lck", "edge"))
            for folder in (target / "pcbx_out").iterdir():           # only the run of the case: a short list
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
        cls._call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1, mobile=False)
        cls._call("Page.addScriptToEvaluateOnNewDocument", source=(
            "window.__errors=[];window.addEventListener('error',e=>window.__errors.push(String(e.message)));"
            "window.addEventListener('unhandledrejection',e=>window.__errors.push(String(e.reason)));"))
        cls.states = {}
        cls.shapes = {}
        cls.texts = {}
        cls.errors = {}
        cls.keep_fresh = True
        threading.Thread(target=cls._touch_fake_log, daemon=True).start()
        for person, (run, *_rest) in CASES.items():
            cls._call("Page.navigate", url=cls.urls[person] + "&tab=result")
            state = None
            deadline = time.time() + 60
            while time.time() < deadline:
                time.sleep(0.5)
                state = cls._js(RESULT_STATE)
                if state and state["pill"] and state["fabSettled"]:
                    break
            time.sleep(1.0)
            cls.states[person] = cls._js(RESULT_STATE)
            cls.shapes[person] = cls._js(PAGE_SHAPE)
            cls.texts[person] = cls._js(VISIBLE_TEXT) or ""
            cls.errors[person] = cls._js("window.__errors") or []
            if person == RUNNING_ON:
                time.sleep(2.0)
                cls.card = cls._js(RUN_CARD)
            if person == ACTIONS_ON:
                cls.actions = cls._js(ACTIONS_PROBE)

    @classmethod
    def _fake_running_run(cls, out):
        """A run that looks running to the server (a fresh log, no result yet): 3 groups, one placed in a hurry,
        started 120 s ago with a 60 s limit - the card must say the limit is over."""
        name = "all_20991231_235900"
        (out / name).mkdir(parents=True, exist_ok=True)
        head = {"argv": ["python", "-m", "pcbx", "all"], "started": time.time() - 120, "time_limit": 60, "label": ""}
        (out / f"{name}.log").write_text(json.dumps(head) + "\n", encoding="utf-8")
        log = out / name / "log.txt"
        log.write_text("\n".join([
            "23:59:01     1.0s  place: 3 blocks in this order: U1_unknown, P1_conn, P2_conn",
            "23:59:30    30.0s  U1_unknown: LOCKED",
            "23:59:50    50.0s  P1_conn: PLACED IN A HURRY",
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
        for process in [cls.browser, *cls.servers.values()]:      # the whole tree: the venv's python starts a child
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

    def test_no_script_errors(self):
        for person in CASES:
            with self.subTest(person=person):
                self.assertEqual(self.errors[person], [])

    def test_one_honest_verdict(self):
        for person, (run, word, tone, _next) in CASES.items():
            with self.subTest(person=person):
                state = self.states[person]
                self.assertIsNotNone(state, "no verdict on the page")
                self.assertEqual(state["pill"], word)
                self.assertEqual(state["tone"], tone)
                self.assertTrue(state["pillIcon"], "the verdict's word needs its icon")
                self.assertTrue(state["title"], "the verdict needs its sentence")

    def test_tiles_have_icon_and_word_and_sane_numbers(self):
        for person in CASES:
            for tile in self.states[person]["tiles"]:
                with self.subTest(person=person, tile=tile["label"]):
                    if tile["tone"]:
                        self.assertTrue(tile["word"] and tile["icon"], f"colour alone: {tile}")
                    self.assertNotIn("-", tile["number"].split(" ")[0], f"a negative counter: {tile}")
                    parts = tile["number"].replace("\u00a0", " ").split(" of ")
                    if len(parts) == 2 and parts[0].strip().isdigit():
                        self.assertLessEqual(int(parts[0]), int(parts[1].split()[0]), f"above its total: {tile}")

    def test_green_only_when_all_done(self):
        for person in CASES:
            state = self.states[person]
            if state["tone"] != "ok":
                continue
            for tile in state["tiles"]:
                with self.subTest(person=person, tile=tile["label"]):
                    self.assertNotIn(tile["tone"], ("stop", "warn"), "a green verdict over a red or amber tile")

    def test_next_step(self):
        for person, (_run, _word, _tone, label) in CASES.items():
            with self.subTest(person=person):
                if label:
                    self.assertEqual(self.states[person]["next"], label)

    def test_no_engine_words_on_screen(self):
        for person, (run, *_rest) in CASES.items():
            seen = self.texts[person]
            for word in ENGINE_WORDS + (run,):
                with self.subTest(person=person, word=word):
                    self.assertNotIn(word, seen)

    def test_short_page(self):
        """Rule 3: nothing cut off with "...", helper text at body size, the tools and the log closed, a few screens."""
        for person in CASES:
            shape = self.shapes[person]
            with self.subTest(person=person):
                self.assertEqual(shape["ellipsis"], [])
                self.assertEqual(shape["bigText"], 0, "ROUND UI-3: KiCad's text size, 12 px (titles at most 13 px)")
                self.assertFalse(shape["toolOpen"], "a tool is open before it is used")
                self.assertFalse(shape["logOpen"], "a log is open by default")
                self.assertLessEqual(shape["height"], shape["inner"], "ROUND UI-3: the page itself never scrolls")

    def test_run_card(self):
        """C-924: the stages by name and state, the groups done, notices in plain words, what the time limit does."""
        card = self.card
        self.assertIsNotNone(card, "no run card for a running run")
        self.assertEqual([name for name, _state in card["stages"]][:2], ["Reading the board(done)", "Placing parts(now)"])
        self.assertIn("st-now", card["stages"][1][1])
        self.assertIn("of 3", card["work"])
        self.assertTrue(any("placed quickly" in notice and "P1" in notice for notice in card["notices"]), card["notices"])
        self.assertIn("time limit", card["limitSaid"].lower())
        self.assertFalse(card["logOpen"])
        self.assertEqual(card["stop"], "Stop")

    def test_result_actions(self):
        """C-932 (KiCad's DRC dialog): a click on a part of the After picture selects its line (not the zoom); the
        buttons row; Open with its message; no line lights U1, which is not on the board."""
        actions = self.actions
        self.assertTrue(actions["partRef"], f"no line with a part on the After picture: {actions}")
        self.assertIn(actions["partRef"], actions["selectedRefs"].split(), actions)
        self.assertFalse(actions["viewerOpen"], "a click on a part opened the zoom instead")
        self.assertIn("Make Order Files", actions["buttons"])
        self.assertIn("Copy Report for AI", actions["buttons"])
        self.assertFalse(actions["showForMissing"], "a line lights U1, which is not on the board")
        self.assertIn("not touched", actions.get("openSaid", ""))

    def test_result_is_a_drc_list(self):
        """C-932: one line per reason with its level, the first selected, the filters counted, never redder than the verdict."""
        allowed = {"stop": {"error", "warning", "note", "ok"}, "warn": {"warning", "note", "ok"}, "ok": {"note", "ok"}}
        for person in CASES:
            state = self.states[person]
            with self.subTest(person=person):
                levels = [level for level, _text in state["lines"]]
                self.assertTrue(levels, "no line in the list")
                self.assertTrue(set(levels) <= allowed[state["tone"]], f"a line redder than the verdict: {state['lines']}")
                order = ["error", "warning", "note", "ok"]
                self.assertEqual(levels[:-1], sorted(levels[:-1], key=order.index), "the most severe lines first")
                self.assertEqual(levels[-1], "note", "the technical details line comes last")
                for _level, text in state["lines"]:
                    self.assertFalse(text.endswith("."), f"a list line ends with a period: {text}")

    def test_details_closed_by_default(self):
        for person in CASES:
            with self.subTest(person=person):
                self.assertTrue(self.states[person]["detailsClosed"])


if __name__ == "__main__":
    unittest.main()
