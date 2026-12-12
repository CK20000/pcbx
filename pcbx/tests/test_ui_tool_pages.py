"""
pcbx/tests/test_ui_tool_pages.py - the Power, Fan-out and Lengths pages of the Tools tab at KiCad's density
(ROUND UI-3, BUILDER-B, B-832): pcbx/ui/static/panels/power.js, fanout.js, lengths.js in the shell, in a hidden Edge.

    .venv\\Scripts\\python.exe -m unittest pcbx.tests.test_ui_tool_pages -v

On a reviewer's board (P04, a copy in a temporary folder), at 990 x 650 and 1280 x 720: each page fills the Tools tab's
page and neither the window nor that page scrolls, nothing is cut off at its right; every word is 12 px; buttons and
tabs are in KiCad's header capitalization; the plan's numbers are one row (no tiles); the Plan / Jobs / Picture tabs
work and the Picture tab draws the board in the zooming viewer. A job (Lengths as KiCad counts them, a few seconds)
shows in Jobs with its verdict. Skipped when Microsoft Edge or the reviewer's board is not on this PC.
"""
import importlib.util
import json
import os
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
PERSON = "P04"
TOOLS = ("power", "fanout", "lengths")
SIZES = ((990, 650), (1280, 720))
SMALL_WORDS = {"a", "an", "the", "and", "or", "nor", "but", "of", "to", "in", "on", "for", "with", "by", "at", "as",
               "from", "into", "per", "via"}

OPEN_TOOL = r"""(async (id) => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  for (let i = 0; i < 120 && !document.querySelector(`#tools-tabs [data-id="${id}"]`); i += 1) await wait(250);
  document.querySelector(`#tools-tabs [data-id="${id}"]`).click();
  let box = null;
  for (let i = 0; i < 240; i += 1) {
    box = document.querySelector(`[data-panel="${id}"] .bp`);
    if (box && !box.querySelector('.loading') && box.querySelector('.bp-actions').children.length) break;
    await wait(250);
  }
  await wait(400);
  const page = box.closest('.setup-page');
  const pageBox = page.getBoundingClientRect();
  const visible = node => { const b = node.getBoundingClientRect(); return b.width > 0 && b.height > 0; };
  const worded = [...box.querySelectorAll('*')].filter(node => !node.closest('svg') && visible(node)
    && [...node.childNodes].some(child => child.nodeType === 3 && child.textContent.trim()));
  return {
    pageScroll: document.scrollingElement.scrollHeight - innerHeight,
    setupScrollY: page.scrollHeight - page.clientHeight,
    setupScrollX: page.scrollWidth - page.clientWidth,
    cut: [...box.querySelectorAll('button, input, select')].filter(visible)
      .filter(node => node.getBoundingClientRect().right > pageBox.right + 0.5).map(node => node.textContent || node.placeholder),
    sizes: [...new Set(worded.map(node => getComputedStyle(node).fontSize))],
    buttons: [...box.querySelectorAll('button')].filter(node => visible(node) && !node.closest('.bp-seg'))
      .map(node => node.textContent.trim()).filter(Boolean),          // a choice's options are labels: sentence case
    tabs: [...box.querySelectorAll('.bp-tab')].map(node => node.textContent.trim()),
    tiles: box.querySelectorAll('.tile').length,
    summary: box.querySelector('.bp-sum').hidden ? '' : box.querySelector('.bp-sum').textContent,
    errors: window.__errors || [],
  };
})"""

PICTURE = r"""(async (id) => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const box = document.querySelector(`[data-panel="${id}"] .bp`);
  box.querySelector('.bp-tab[data-page="picture"]').click();
  for (let i = 0; i < 160 && !box.querySelector('.bp-view .pv-svg svg'); i += 1) await wait(250);
  const view = box.querySelector('.bp-view');
  const svg = view.querySelector('.pv-svg svg');
  for (let i = 0; i < 40 && view.getBoundingClientRect().height < 250; i += 1) await wait(125);
  const shown = view.getBoundingClientRect();
  box.querySelector('.bp-tab[data-page="plan"]').click();
  const sizes = ['.bp-head', '.bp-sum', '.bp-tabs', '.bp-pane', '.bp-picture', '.bp-actions']
    .map(name => `${name} ${Math.round(box.querySelector(name).getBoundingClientRect().height)}`).join(', ');
  return {svg: Boolean(svg), tools: [...view.querySelectorAll('.pv-tools button')].map(node => node.title),
          height: shown.height, caption: box.querySelector('.bp-cap').textContent,
          laid: `root ${box.style.height || 'auto'} = ${Math.round(box.getBoundingClientRect().height)}: ${sizes}`,
          setupScrollY: box.closest('.setup-page').scrollHeight - box.closest('.setup-page').clientHeight};
})"""

JOB = r"""(async () => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const box = document.querySelector('[data-panel="lengths"] .bp');
  box.querySelector('.bp-actions button[data-do="kicad"]').click();
  let verdict = '';
  for (let i = 0; i < 240; i += 1) {
    await wait(250);
    const found = box.querySelector('.bp-verdict');
    if (found && !box.querySelector('.bp-bar')) { verdict = found.textContent.trim(); break; }
  }
  const selected = box.querySelector('.bp-tab[aria-selected="true"]');
  return {verdict, page: selected ? selected.textContent.trim() : '',
          rows: box.querySelectorAll('.bp-pane tbody tr[data-act="job"]').length,
          buttons: [...box.querySelectorAll('.bp-buttons button')].map(node => node.textContent.trim()),
          errors: window.__errors || []};
})()"""


def _load_socket():
    spec = importlib.util.spec_from_file_location("pcbx_ux_kit_tool_pages", UX / "kit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._Socket


def header_case(words):
    """KiCad's header capitalization: every word capitalized but the small ones (never the first)."""
    for index, word in enumerate(words.split()):
        if not word[0].isalpha():
            continue
        if index and word.lower() in SMALL_WORDS:
            continue
        if not word[0].isupper():
            return False
    return True


@unittest.skipUnless(EDGE.is_file() and (UX / "kit.py").is_file() and (UX / "work" / PERSON / "board").is_dir(),
                     "needs Microsoft Edge and the reviewer's board in ux/work")
class ToolPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = Path(tempfile.mkdtemp(prefix="pcbx_tool_pages_"))
        target = cls.temp / PERSON
        shutil.copytree(UX / "work" / PERSON / "board", target, ignore=shutil.ignore_patterns("*.lck", "edge"))
        boards = sorted(target.glob("*.kicad_pcb"))
        board = next((path for path in boards if (target / (path.stem + ".kicad_pro")).is_file()), boards[0])
        cls.server = subprocess.Popen([str(PYTHON), "-m", "pcbx.ui", str(board), "--theme", "light"], cwd=str(ES2),
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                      creationflags=NO_WINDOW, text=True, env={**os.environ, "PCBX_UI_REVIEW": "1"})
        cls.url = json.loads(cls.server.stdout.readline())["url"]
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
        cls.socket = _load_socket()(page["webSocketDebuggerUrl"])
        cls.counter = 0
        cls._call("Page.enable")
        cls._call("Runtime.enable")
        cls._call("Page.addScriptToEvaluateOnNewDocument", source=(
            "window.__errors=[];window.addEventListener('error',e=>window.__errors.push(String(e.message)));"
            "window.addEventListener('unhandledrejection',e=>window.__errors.push(String(e.reason)));"))
        cls.seen = {}
        cls.pictures = {}
        for width, height in SIZES:
            cls._call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
            cls._call("Page.navigate", url=cls.url + "&tab=tools")
            time.sleep(1.5)
            for tool in TOOLS:
                cls.seen[(width, tool)] = cls._js(f"{OPEN_TOOL}('{tool}')")
                if width == 990:
                    cls.pictures[tool] = cls._js(f"{PICTURE}('{tool}')")
        cls.job = cls._js(JOB)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.socket.close()
        finally:
            for process in (cls.browser, cls.server):
                try:
                    process.kill()
                    process.wait(timeout=10)
                except Exception:
                    pass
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
            raise RuntimeError(str(result["exceptionDetails"])[:400])
        return result.get("result", {}).get("value")

    def test_each_page_fits_its_pane(self):
        for (width, tool), seen in self.seen.items():
            with self.subTest(width=width, tool=tool):
                self.assertLessEqual(seen["pageScroll"], 0, "the window never scrolls")
                self.assertLessEqual(seen["setupScrollY"], 1, "the Tools tab's page does not scroll: the pane inside does")
                self.assertLessEqual(seen["setupScrollX"], 0)
                self.assertEqual(seen["cut"], [], "nothing cut off at the right")
                self.assertEqual(seen["errors"], [])

    def test_kicad_density_and_words(self):
        for (width, tool), seen in self.seen.items():
            with self.subTest(width=width, tool=tool):
                self.assertEqual(seen["sizes"], ["12px"], "Segoe UI 9 pt = 12 px for every word")
                self.assertEqual(seen["tiles"], 0, "the numbers are one row, not tiles")
                self.assertTrue(seen["summary"])
                self.assertEqual(seen["tabs"][0], "Plan")
                self.assertTrue(seen["tabs"][1].startswith("Jobs"))
                self.assertEqual(seen["tabs"][2], "Picture")
                for words in seen["buttons"]:
                    self.assertTrue(header_case(words), f"not in KiCad's header capitalization: {words!r}")
                    self.assertFalse(words.endswith("."), words)

    def test_the_picture_tab_draws_the_board_in_the_viewer(self):
        for tool, picture in self.pictures.items():
            with self.subTest(tool=tool):
                self.assertTrue(picture["svg"], picture)
                self.assertEqual(picture["tools"], ["Zoom In", "Zoom Out", "Zoom to Fit"])
                self.assertGreater(picture["height"], 250, f"the picture fills the page: {picture['laid']}")
                self.assertTrue(picture["caption"].startswith("The board as saved"))
                self.assertLessEqual(picture["setupScrollY"], 1)

    def test_a_job_shows_in_jobs_with_its_verdict(self):
        job = self.job
        self.assertTrue(job["page"].startswith("Jobs"), job)
        self.assertGreaterEqual(job["rows"], 1)
        self.assertIn("done", job["verdict"].lower())
        self.assertIn("Open Folder", job["buttons"])
        self.assertIn("Close", job["buttons"])
        self.assertEqual(job["errors"], [])


if __name__ == "__main__":
    unittest.main()
