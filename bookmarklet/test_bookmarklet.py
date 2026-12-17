"""Tests for make_bookmarklet.py (offline; the run test needs node).

Run: python3 bookmarklet/test_bookmarklet.py
A bookmarklet is the userscript packed into one `javascript:` address: the marketer saves it as a bookmark and clicks
it on a Salesforce tab; no extension is installed. It must stay the same code as cms_links.user.js.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import unittest
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("make_bookmarklet", os.path.join(HERE, "make_bookmarklet.py"))
mb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mb)
SRC = open(os.path.join(HERE, "cms_links.user.js"), encoding="utf-8").read()


class BookmarkletTest(unittest.TestCase):
    def test_is_one_javascript_address_that_decodes_to_the_script(self):
        url = mb.bookmarklet(SRC)
        self.assertTrue(url.startswith("javascript:"))
        self.assertNotIn("\n", url)
        self.assertNotIn(" ", url)
        self.assertNotIn('"', url, "must fit an href attribute")
        self.assertIn(SRC.strip(), unquote(url[len("javascript:"):]))

    def test_returns_undefined_so_the_browser_does_not_replace_the_page(self):
        self.assertTrue(unquote(mb.bookmarklet(SRC)).rstrip().endswith("void 0;"))

    def test_page_has_a_link_to_drag_and_the_file_is_current(self):
        page = mb.page(SRC)
        self.assertIn('href="' + mb.bookmarklet(SRC) + '"', page)
        path = os.path.join(HERE, "bookmarklet.html")
        self.assertTrue(os.path.exists(path), "run python3 make_bookmarklet.py")
        self.assertEqual(open(path, encoding="utf-8").read(), page, "bookmarklet.html is stale: run make_bookmarklet.py")

    def test_bookmark_asks_for_the_one_shot_mode(self):
        code = unquote(mb.bookmarklet(SRC)[len("javascript:"):])
        self.assertTrue(code.startswith("window.__cmsFileLinksOneShot = true;"),
                        "the bookmark must run the one-shot action, not add the button")

    def test_page_describes_the_one_click_behaviour(self):
        page = mb.page(SRC)
        text = page[:page.index('href="javascript:')] + page[page.index("</a>"):]
        for word in ("direct link", "view link", "copied"):
            self.assertIn(word, text)
        self.assertNotIn("button appears", text, "the bookmark no longer adds the button")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_running_the_address_runs_once_and_keeps_no_poller(self):
        # A minimal window: on a page that is not a CMS document the code must only show a message.
        code = unquote(mb.bookmarklet(SRC)[len("javascript:"):])
        harness = r"""
const vm = require('vm');
const made = [];
function el(tag) { const e = { tagName: tag, children: [], style: {}, attrs: {}, _t: '',
  setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k] || null; },
  hasAttribute(k) { return k in this.attrs; }, appendChild(c) { this.children.push(c); return c; }, remove() {},
  addEventListener() {}, get textContent() { return this._t + this.children.map((c) => c.textContent).join(' '); },
  set textContent(v) { this._t = String(v); } }; made.push(e); return e; }
let intervals = 0, opened = 0;
const window = { location: { pathname: '/lightning/page/home', hostname: 'x' },
  document: { body: el('body'), createElement: el, querySelectorAll: () => [], addEventListener() {}, visibilityState: 'visible' },
  open() { opened++; return null; }, setTimeout: () => 0, clearTimeout() {}, setInterval() { intervals++; return 0; },
  focus() {}, console: { debug() {} }, navigator: {} };
window.top = window; window.window = window;
const result = vm.runInNewContext(CODE, { window: window });
setTimeout(() => {
  const panel = made.filter((e) => 'data-cms-file-links-panel' in e.attrs);
  process.stdout.write(JSON.stringify({ result: result === undefined ? null : String(result), intervals: intervals,
    opened: opened, flag: '__cmsFileLinksOneShot' in window, started: !!window.__cmsFileLinksStarted,
    panels: panel.length, text: panel.length ? panel[0].textContent : '' }));
}, 50);
"""
        r = subprocess.run([shutil.which("node"), "-e", "const CODE = %s;\n%s" % (json.dumps(code), harness)],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        out = json.loads(r.stdout)
        self.assertIsNone(out["result"], "the address must evaluate to undefined")
        self.assertEqual((out["intervals"], out["opened"], out["panels"]), (0, 0, 1))
        self.assertFalse(out["flag"], "the one-shot flag must not stay on the page")
        self.assertFalse(out["started"], "the bookmark must not mark the button script as started")
        self.assertIn("CMS document", out["text"])


if __name__ == "__main__":
    unittest.main()
