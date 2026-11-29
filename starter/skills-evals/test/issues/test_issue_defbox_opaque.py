"""Every definition popup on the Improvement Loop Explorer is opaque and whole.

A term button opens a definition box (explorer/src/core/terms.js) inserted
next to the button. The scoreboard's notes are each a stacking context
(`z-index: 1` in explorer/template/base.css), so a box opened in one tile's
note was painted UNDER the next tile's note, and the Guidance column's text,
bars and legend showed through it on a phone (2026-11-28).

A box opened from a chart legend took the legend's `display: inline-flex`
(`.ex .legend span` outranks `.ex .defbox`), so its title, text and Close sat
side by side and the title and Close wrapped a few letters to a line.

This test opens every visible term on each top-level route of
tool/index.html in a real Chromium, at a phone width and a desktop width, and
asks the browser what is on top at a grid of points inside the open box
(`document.elementFromPoint`). Every point must hit the box or something
inside it, the box's own background must be fully opaque, and its title,
text and Close must stack top to bottom. The data is tool/test/fixture.json,
served in place of the live file; every other request is refused and reduced
motion is on, so no entrance animation is mid-flight and the run is
deterministic.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "test"))
from prereqs import require_prerequisite  # noqa: E402

PAGE = ROOT / "tool" / "index.html"
FIXTURE = ROOT / "tool" / "test" / "fixture.json"
DATA_HOST = "https://raw.githubusercontent.com/"
VIEWPORTS = {"phone": (390, 844), "desktop": (1280, 900)}
# Every top-level route (explorer/src/core/route.js): a box opened in a chart
# legend, a table or a scoreboard tile sits under different parents.
ROUTES = ("summary", "changes", "hooks", "skills", "guidance", "method", "spend", "activity")
GRID = 9  # sample points per side inside each open box

# Runs in the page: opens each visible term in turn and reports every one
# whose box is covered anywhere, or whose background is not opaque.
PROBE = """(grid) => {
  const problems = [];
  const terms = [...document.querySelectorAll('button.term')]
    .filter((t) => t.checkVisibility());  // not hidden, nor in a closed <details>
  for (const t of terms) {
    t.scrollIntoView({ block: 'center' });
    t.click();
    const box = document.querySelector('.defbox');
    const label = t.textContent.trim();
    if (!box) { problems.push(label + ': no box opened'); continue; }
    const bg = getComputedStyle(box).backgroundColor;
    const alpha = /rgba\\(/.test(bg) ? parseFloat(bg.split(',')[3]) : 1;
    if (bg === 'transparent' || alpha < 1) problems.push(label + ': background ' + bg);
    const r = box.getBoundingClientRect();
    const covers = new Set();
    let sampled = 0;
    for (let i = 1; i <= grid; i += 1) {
      for (let j = 1; j <= grid; j += 1) {
        const x = r.left + (r.width * i) / (grid + 1);
        const y = r.top + (r.height * j) / (grid + 1);
        if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
        sampled += 1;
        const hit = document.elementFromPoint(x, y);
        if (!hit || !box.contains(hit)) {
          covers.add(hit ? hit.tagName.toLowerCase() + (hit.className && typeof hit.className === 'string'
            ? '.' + hit.className.trim().split(/\\s+/).join('.') : '') : 'nothing');
        }
      }
    }
    if (sampled === 0) problems.push(label + ': box is off screen');
    if (covers.size) problems.push(label + ': covered by ' + [...covers].join(', '));
    // The title, the text and Close stack top to bottom, each on its own
    // rows: a parent's layout rule (a flex legend) must not lay them out
    // side by side, which squeezes the title and Close to a letter a line.
    const parts = ['.defbox-title', '.defbox-text', '.defbox-close']
      .map((s) => box.querySelector(s).getBoundingClientRect());
    for (let k = 1; k < parts.length; k += 1) {
      if (parts[k].top < parts[k - 1].bottom - 1) {
        problems.push(label + ': parts side by side, not stacked');
        break;
      }
    }
    box.querySelector('.defbox-close').click();
  }
  return { count: terms.length, problems };
}"""


class DefinitionBoxOpaqueTests(unittest.TestCase):
    maxDiff = None
    @classmethod
    def setUpClass(cls) -> None:
        try:
            from playwright.sync_api import Error as PlaywrightError, sync_playwright
        except ImportError:
            PlaywrightError, sync_playwright = None, None
        require_prerequisite(sync_playwright is not None,
                             "the `playwright` Python package and its Chromium")
        cls._pw = sync_playwright().start()
        try:
            cls._browser = cls._pw.chromium.launch()
        except PlaywrightError as exc:
            cls._pw.stop()
            missing = re.sub(r"\s+", " ", str(exc))[:200]
            require_prerequisite(False, f"Playwright's Chromium ({missing})",
                                 "python3 -m playwright install chromium")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._browser.close()
        cls._pw.stop()

    def probe(self, width: int, height: int) -> dict:
        """Each route's term count and problems at one viewport."""
        context = self._browser.new_context(viewport={"width": width, "height": height},
                                            reduced_motion="reduce")
        try:
            page = context.new_page()
            body = FIXTURE.read_bytes()

            def serve(route) -> None:
                if route.request.url.startswith(DATA_HOST):
                    route.fulfill(status=200, content_type="application/json", body=body)
                elif route.request.url.startswith("file://"):
                    route.continue_()
                else:
                    route.abort()

            page.route("**/*", serve)
            results = {}
            for route in ROUTES:
                page.goto(f"{PAGE.as_uri()}#/{route}")
                page.wait_for_selector(".content h1")
                results[route] = page.evaluate(PROBE, GRID)
            return results
        finally:
            context.close()

    def test_every_definition_box_is_opaque_and_on_top(self) -> None:
        for name, (width, height) in VIEWPORTS.items():
            with self.subTest(viewport=name):
                results = self.probe(width, height)
                self.assertGreater(sum(r["count"] for r in results.values()), 0,
                                   "the page rendered no term buttons")
                problems = [f"#/{route} {p}" for route, r in results.items() for p in r["problems"]]
                self.assertEqual(problems, [],
                                 f"at {width}x{height}, a definition box is covered or misshapen")


if __name__ == "__main__":
    unittest.main()
