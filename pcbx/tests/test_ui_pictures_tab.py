"""
pcbx/tests/test_ui_pictures_tab.py - the Pictures tab and the picture viewer (ROUND UI-3, BUILDER-B, B-831):
pcbx/ui/static/viewer.js (pcbx.ui.picture) and pcbx/ui/static/tabs/pictures.js, in the shell, in a hidden Edge.

    .venv\\Scripts\\python.exe -m unittest pcbx.tests.test_ui_pictures_tab -v

On a reviewer's real run (P04: place + route, U1 missing): Before / After / Schematic each draw their picture; the page
never scrolls at 990 x 650 or 1280 x 720; the tab's own words are 12 px (KiCad's 9 pt); the wheel zooms at the pointer,
a drag pans, Zoom to Fit brings the whole drawing back; the Appearance panel hides a layer and lights a group's parts;
a click on a part says what it is; the words of the picture are never drawn larger than 12 px on the screen; the ids of
the picture are unique per pane and its url(#id) references still find their target. The run is copied to a
temporary folder first: nothing of ux/work is written. Skipped when Microsoft Edge or that run is not on this PC.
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
PERSON, RUN = "P04", "all_20261212_160715"
SIZES = ((990, 650), (1280, 720))

WAIT_PICTURE = r"""(async (which) => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  let root = null;
  for (let i = 0; i < 120 && !(root = document.querySelector('[data-pictures]')); i += 1) await wait(250);
  if (!root) return {error: 'no Pictures tab'};
  if (which) root.querySelector(`.pt-tab[data-which="${which}"]`).click();
  const wanted = which === 'schematic';
  for (let i = 0; i < 160; i += 1) {
    const svg = root.querySelector('.pv-svg svg');
    if (svg && svg.hasAttribute('data-sheet') === wanted && svg.getAttribute('viewBox')) break;
    await wait(250);
  }
  await wait(300);
  const svg = root.querySelector('.pv-svg svg');
  const words = [...root.querySelectorAll('*')].filter(node => !node.closest('svg') && node.childNodes.length
    && [...node.childNodes].some(child => child.nodeType === 3 && child.textContent.trim()));
  const visible = node => { const box = node.getBoundingClientRect(); return box.width > 0 && box.height > 0; };
  return {
    svg: Boolean(svg), sheet: Boolean(svg && svg.hasAttribute('data-sheet')),
    note: root.querySelector('.pv-note').hidden ? '' : root.querySelector('.pv-note').textContent,
    pageScroll: document.scrollingElement.scrollHeight - innerHeight,
    pageScrollX: document.scrollingElement.scrollWidth - innerWidth,
    sizes: [...new Set(words.filter(visible).map(node => getComputedStyle(node).fontSize))],
    outside: [...root.querySelectorAll('*')].filter(node => !node.closest('svg') && visible(node)).filter(node => {
      const box = node.getBoundingClientRect();
      return box.right > innerWidth + 0.5 || box.bottom > innerHeight + 0.5;
    }).length,
    tabs: [...root.querySelectorAll('.pt-tab')].map(tab => tab.textContent.trim()),
    sideTabs: [...root.querySelectorAll('.pt-side-tab')].filter(tab => !tab.hidden).map(tab => tab.textContent.trim()),
    rows: [...root.querySelectorAll('.pt-row')].map(row => row.textContent.trim()),
    zoomTitles: [...root.querySelectorAll('.pv-tools button')].map(button => button.title),
    errors: window.__errors || [],
  };
})"""

HANDS = r"""(async () => {
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const root = document.querySelector('[data-pictures]');
  const svg = () => root.querySelector('.pv-svg svg');
  const box = () => svg().getAttribute('viewBox').split(/\s+/).map(Number);
  const stage = root.querySelector('.pv-stage');
  const frame = stage.getBoundingClientRect();
  const out = {fit: box()};
  stage.dispatchEvent(new WheelEvent('wheel', {deltaY: -400, clientX: frame.left + frame.width * 0.3,
    clientY: frame.top + frame.height * 0.4, bubbles: true, cancelable: true}));
  await wait(120);
  out.zoomed = box();
  const press = {pointerId: 7, bubbles: true, clientX: frame.left + 200, clientY: frame.top + 200, button: 0};
  stage.dispatchEvent(new PointerEvent('pointerdown', press));
  stage.dispatchEvent(new PointerEvent('pointermove', {...press, clientX: frame.left + 260, clientY: frame.top + 230}));
  stage.dispatchEvent(new PointerEvent('pointerup', {...press, clientX: frame.left + 260, clientY: frame.top + 230}));
  await wait(120);
  out.panned = box();
  root.querySelector('.pv-tools [data-zoom="fit"]').click();
  await wait(120);
  out.refit = box();
  for (let i = 0; i < 8; i += 1) {
    stage.dispatchEvent(new WheelEvent('wheel', {deltaY: -400, clientX: frame.left + frame.width / 2,
      clientY: frame.top + frame.height / 2, bubbles: true, cancelable: true}));
  }
  await wait(200);
  const tallest = () => Math.max(0, ...[...svg().querySelectorAll('text')]
    .filter(node => !node.closest('.pv-off, .pcbx-kicad')).map(node => node.getBoundingClientRect().height));
  out.tallestZoomed = tallest();
  root.querySelector('.pv-tools [data-zoom="fit"]').click();
  await wait(200);
  out.tallestFit = tallest();
  root.querySelector('.pt-side-tab[data-side="layers"]').click();
  await wait(50);
  out.layers = [...root.querySelectorAll('.pt-row')].map(row => row.textContent.trim());
  const back = root.querySelector('input[data-key="layer:B.Cu"]');
  back.click();
  await wait(50);
  out.backHidden = [...svg().querySelectorAll('[data-layer="B.Cu"]')].map(node => getComputedStyle(node).display);
  back.click();
  await wait(50);
  out.backShown = [...svg().querySelectorAll('[data-layer="B.Cu"]')].map(node => getComputedStyle(node).display);
  root.querySelector('.pt-side-tab[data-side="groups"]').click();
  await wait(50);
  const group = root.querySelector('.pt-name[data-group]');
  out.group = group ? group.dataset.group : '';
  if (group) {
    group.click();
    await wait(200);
  }
  out.groupParts = [...new Set([...svg().querySelectorAll(`[data-ref][data-block="${out.group}"]`)]
    .filter(node => !node.closest('[data-legend]')).map(node => node.getAttribute('data-ref')))].sort();
  out.lit = [...new Set([...svg().querySelectorAll('.pv-lit rect')].map(rect => rect.getAttribute('data-lit')))].sort();
  out.saidGroup = root.querySelector('.pt-picked').textContent;
  const part = svg().querySelector('[data-id="parts"] g[data-ref]');
  out.part = part.getAttribute('data-ref');
  part.querySelector('path').dispatchEvent(new MouseEvent('click', {bubbles: true}));
  await wait(120);
  out.saidPart = root.querySelector('.pt-picked').textContent;
  out.litPart = [...svg().querySelectorAll('.pv-lit rect')].map(rect => rect.getAttribute('data-lit'));
  const ids = [...svg().querySelectorAll('[id]')].map(node => node.id);
  out.ids = ids.length;
  out.idsPrefixed = ids.every(id => /^pv\d+-/.test(id));
  out.dataIds = [...svg().querySelectorAll('[data-id]')].map(node => node.getAttribute('data-id'));
  out.brokenRefs = [...svg().querySelectorAll('[fill^="url("], [stroke^="url("]')].filter(node => {
    const found = /url\(#([^)]+)\)/.exec(node.getAttribute('fill') || node.getAttribute('stroke'));
    return !found || !document.getElementById(found[1]);
  }).length;
  out.errors = window.__errors || [];
  return out;
})()"""


def _load_socket():
    spec = importlib.util.spec_from_file_location("pcbx_ux_kit_pictures", UX / "kit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._Socket


@unittest.skipUnless(EDGE.is_file() and (UX / "kit.py").is_file()
                     and (UX / "work" / PERSON / "board" / "pcbx_out" / RUN).is_dir(),
                     "needs Microsoft Edge and the reviewer's run in ux/work")
class PicturesTab(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = Path(tempfile.mkdtemp(prefix="pcbx_pictures_"))
        target = cls.temp / PERSON
        shutil.copytree(UX / "work" / PERSON / "board", target, ignore=shutil.ignore_patterns("*.lck", "edge"))
        for item in (target / "pcbx_out").iterdir():                   # only the case's run
            if item.is_dir() and item.name != RUN and not item.name.startswith("prepared_"):
                shutil.rmtree(item, ignore_errors=True)
            elif item.suffix == ".log" and item.stem != RUN:
                item.unlink()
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
        for width, height in SIZES:
            cls._call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
            cls._call("Page.navigate", url=cls.url + "&tab=pictures")
            time.sleep(1.5)
            for which in ("after", "before", "schematic"):
                cls.seen[(width, which)] = cls._js(f"{WAIT_PICTURE}('{which}')")
        cls._call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1, mobile=False)
        cls._call("Page.navigate", url=cls.url + "&tab=pictures")
        time.sleep(1.5)
        cls._js(f"{WAIT_PICTURE}('after')")
        cls.hands = cls._js(HANDS)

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

    # ------------------------------------------------------------------ one screen, every sub-tab
    def test_every_picture_is_drawn_and_the_page_never_scrolls(self):
        for (width, which), seen in self.seen.items():
            with self.subTest(width=width, which=which):
                self.assertTrue(seen["svg"], seen)
                self.assertEqual(seen["sheet"], which == "schematic")
                self.assertEqual(seen["note"], "", "no error words over the picture")
                self.assertLessEqual(seen["pageScroll"], 0, "the page itself never scrolls")
                self.assertLessEqual(seen["pageScrollX"], 0)
                self.assertEqual(seen["outside"], 0, "nothing of the tab is cut off at the window's edge")
                self.assertEqual(seen["errors"], [])

    def test_kicad_text_size_and_case(self):
        for (width, which), seen in self.seen.items():
            with self.subTest(width=width, which=which):
                self.assertEqual(seen["sizes"], ["12px"], "Segoe UI 9 pt = 12 px for every word of the tab")
                self.assertEqual(seen["tabs"], ["Before", "After", "Schematic"])
                self.assertEqual(seen["zoomTitles"], ["Zoom In", "Zoom Out", "Zoom to Fit"])
                for words in seen["rows"]:
                    self.assertFalse(words.endswith("."), words)
                    self.assertTrue(words[:1].isupper(), words)
        self.assertEqual(self.seen[(1280, "after")]["sideTabs"], ["Layers", "Objects", "Groups"])
        self.assertEqual(self.seen[(1280, "schematic")]["sideTabs"], ["Objects", "Groups"],
                         "a sheet has no copper layers")
        self.assertIn("Tracks", self.seen[(1280, "after")]["rows"])

    # ------------------------------------------------------------------ the hand
    def test_wheel_zooms_drag_pans_and_fit_comes_back(self):
        hands = self.hands
        fit, zoomed, panned, refit = hands["fit"], hands["zoomed"], hands["panned"], hands["refit"]
        self.assertLess(zoomed[2], fit[2] * 0.8, "the wheel zooms in")
        self.assertAlmostEqual(zoomed[2] / zoomed[3], fit[2] / fit[3], places=3)
        self.assertAlmostEqual(panned[2], zoomed[2], places=6, msg="a drag does not zoom")
        self.assertLess(panned[0], zoomed[0], "dragged right: the drawing moves right, the view left")
        self.assertLess(panned[1], zoomed[1])
        for got, want in zip(refit, fit):
            self.assertAlmostEqual(got, want, places=4)
        self.assertEqual(hands["errors"], [])

    def test_the_words_of_the_picture_stay_at_kicad_size(self):
        self.assertGreater(self.hands["tallestZoomed"], 0)
        self.assertLessEqual(self.hands["tallestZoomed"], 16.5, "12 px words (their box about 15 px) when zoomed in")
        self.assertLessEqual(self.hands["tallestFit"], 16.5)

    # ------------------------------------------------------------------ the Appearance panel
    def test_a_layer_hides_and_shows_again(self):
        self.assertEqual(self.hands["layers"], ["F.Cu", "B.Cu"], "front first, as KiCad lists them")
        self.assertTrue(self.hands["backHidden"])
        self.assertTrue(all(value == "none" for value in self.hands["backHidden"]))
        self.assertTrue(all(value != "none" for value in self.hands["backShown"]))

    def test_a_group_lights_its_parts_and_a_part_says_what_it_is(self):
        hands = self.hands
        self.assertTrue(hands["group"])
        self.assertTrue(hands["groupParts"])
        self.assertEqual(hands["lit"], hands["groupParts"], "every part of the group boxed, no other")
        self.assertIn(f"{len(hands['groupParts'])} part", hands["saidGroup"])
        self.assertTrue(hands["saidPart"].startswith(hands["part"]), hands["saidPart"])
        self.assertEqual(hands["litPart"], [hands["part"]])

    def test_ids_are_unique_per_pane_and_references_still_resolve(self):
        self.assertGreater(self.hands["ids"], 0)
        self.assertTrue(self.hands["idsPrefixed"])
        for name in ("tracks", "pads", "parts", "outline"):
            self.assertIn(name, self.hands["dataIds"])
        self.assertEqual(self.hands["brokenRefs"], 0, "url(#id) finds its renamed target")


if __name__ == "__main__":
    unittest.main()
