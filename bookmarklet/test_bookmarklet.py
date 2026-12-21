#!/usr/bin/env python3
"""Offline tests of the CMS Copy link bookmark (no org, no browser).

Run: python3 bookmarklet/test_bookmarklet.py
bookmarklet.js exports its pure helpers when node loads it (module.exports), so the helpers run with made-up Ids and
hosts; the one-shot click runs in node against a fake window. make_bookmarklet.py packs the script into one
`javascript:` address. Tests that need node are skipped when node is missing.
"""
import html
import importlib.util
import json
import os
import re
import shutil
import subprocess
import unittest
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "bookmarklet.js")
NODE = shutil.which("node")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


spec = importlib.util.spec_from_file_location("make_bookmarklet", os.path.join(HERE, "make_bookmarklet.py"))
mb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mb)
SRC = read(SCRIPT)

# Made-up values: nothing here belongs to a real org.
LIGHTNING_HOST = "acme--dev1.sandbox.lightning.force.com"
CDN_ORIGIN = "https://acme--dev1.sandbox.cdn.salesforce-experience.com"
ORG18 = "00Dxx0000001gPLEAY"
CHANNEL15 = "0apxx00000000Ab"
CONTENT18 = "20Yxx0000000001EAA"
KEY = "MCABCDEFGHIJKLMNOPQRSTUVWXYZ"
FILE_URL = CDN_ORIGIN + "/_scs/cms/00Dxx0000001gPL/0apxx00000000Ab/0123456789abcdef0123456789abcdef/Terms.pdf"


def variant(**over):
    v = {
        "contentKey": KEY,
        "managedContentId": CONTENT18,
        "managedContentVariantId": "9Psxx0000000001CAA",
        "contentType": {"fullyQualifiedName": "sfdc_cms__document"},
        "contentSpace": {"id": "0Zuxx0000000001CAA", "resourceUrl": "/services/data/v77.0/connect/cms/spaces/0Zuxx"},
        "isPublished": True,
        "language": "en_US",
        "title": "Terms",
        "deliveryUrls": [
            {"channelId": "0apxx00000000Zz", "channelName": "A site", "channelType": "Community",
             "url": "https://acme--dev1.sandbox.my.site.com/shop/cms/delivery/media/" + KEY
                    + "?channelId=0apxx00000000Zz&oid=" + ORG18},
            {"channelId": CHANNEL15, "channelName": "Marketing Messages", "channelType": "UserPermission",
             "url": CDN_ORIGIN + "/cms/delivery/media/" + KEY + "?channelId=" + CHANNEL15 + "&oid=" + ORG18},
        ],
    }
    v.update(over)
    return v


def js(expr):
    """Evaluate a JS expression against the helpers (bound to `h`) in node and return the JSON result."""
    code = ("const h = require(%s); const out = (%s); process.stdout.write(JSON.stringify(out === undefined ? null : out));"
            % (json.dumps(SCRIPT), expr))
    r = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise AssertionError("node failed: " + r.stderr[-800:])
    return json.loads(r.stdout)


def J(value):
    return json.dumps(value)


class ScopeTest(unittest.TestCase):
    """The browser side is the bookmark only: no userscript, no extension, no button that polls the page."""

    def test_one_source_file_and_no_extension(self):
        self.assertTrue(os.path.isfile(os.path.join(HERE, "bookmarklet.js")))
        self.assertFalse(os.path.exists(os.path.join(HERE, "cms_links.user.js")))
        self.assertFalse(os.path.exists(os.path.join(HERE, "extension")))
        self.assertFalse(os.path.exists(os.path.join(HERE, "test_userscript.py")))

    def test_source_has_no_button_mode(self):
        src = read(os.path.join(HERE, "bookmarklet.js"))
        for gone in ("==UserScript==", "setInterval", "__cmsFileLinksOneShot", "__cmsFileLinksStarted", "EditAction",
                     "useAura", "function start("):
            self.assertNotIn(gone, src, gone)


class StaticChecks(unittest.TestCase):
    def test_no_org_specific_values(self):
        # Ids: a 15/18-character Salesforce Id starts with a 3-character key prefix followed by an instance part.
        for prefix in ("00D", "0ap", "20Y", "0Zu", "9Ps", "005"):
            hits = re.findall(r"\b%s[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?\b" % prefix, SRC)
            self.assertEqual(hits, [], "hard-coded Id in the bookmark: %s" % hits)
        hosts = re.findall(r"[A-Za-z0-9-]+(?:--[A-Za-z0-9-]+)?(?:\.sandbox)?\.(?:lightning\.force|my\.salesforce|"
                           r"cdn\.salesforce-experience|my\.site)\.com", SRC)
        self.assertEqual(hosts, [], "hard-coded org host in the bookmark: %s" % hosts)

    def test_no_secrets_or_remote_code(self):
        low = SRC.lower()
        for bad in ("eval(", "new function(", "document.cookie", "sid=", "auraclientservice.token", "innerhtml"):
            self.assertNotIn(bad, low, "the bookmark must not use " + bad)


@unittest.skipUnless(NODE, "node is not installed")
class Helpers(unittest.TestCase):
    def test_loading_in_node_has_no_side_effects(self):
        keys = js("Object.keys(h).sort()")
        for name in ("recordIdFromPath", "to18", "to15", "pickChannel", "apiVersionOf", "describeVariant",
                     "deliveryJsonUrl", "linkFromDelivery", "runOnce", "publicationStamp", "downloadUrl",
                     "linksFromDelivery"):
            self.assertIn(name, keys)

    def test_record_id_from_path(self):
        self.assertEqual(js("h.recordIdFromPath('/lightning/r/ManagedContent/%s/view')" % CONTENT18), CONTENT18)
        self.assertEqual(js("h.recordIdFromPath('/lightning/r/ManagedContent/%s/view/')" % CONTENT18[:15]),
                         CONTENT18[:15])
        for path in ("/lightning/r/Account/001xx000003DGb2AAG/view", "/lightning/cms/content",
                     "/lightning/r/ManagedContent/%s/edit" % CONTENT18, "/lightning/r/ManagedContent/short/view",
                     "/lightning/r/ManagedContentSpace/%s/view" % CONTENT18, ""):
            self.assertIsNone(js("h.recordIdFromPath(%s)" % J(path)), path)

    def test_id_conversion(self):
        # Known pair from the Salesforce documentation of the 18-character checksum.
        self.assertEqual(js("h.to18('001A000000K1nYp')"), "001A000000K1nYpIAJ")
        self.assertEqual(js("h.to18('00Dxx0000001gPL')"), ORG18)
        self.assertEqual(js("h.to18(%s)" % J(ORG18)), ORG18)
        self.assertEqual(js("h.to15(%s)" % J(ORG18)), ORG18[:15])
        self.assertIsNone(js("h.to18('nope')"))
        self.assertIsNone(js("h.to18(null)"))

    def test_pick_channel_prefers_public_cdn_channel(self):
        ch = js("h.pickChannel(%s)" % J(variant()["deliveryUrls"]))
        self.assertEqual(ch, {"channelId": CHANNEL15, "orgId": ORG18, "cdnOrigin": CDN_ORIGIN})

    def test_pick_channel_none(self):
        only_site = variant()["deliveryUrls"][:1]
        self.assertIsNone(js("h.pickChannel(%s)" % J(only_site)))
        self.assertIsNone(js("h.pickChannel(null)"))
        self.assertIsNone(js("h.pickChannel([{channelId: 'x', channelType: 'UserPermission', url: 'not a url'}])"))

    def test_pick_channel_rejects_plain_http(self):
        urls = [{"channelId": CHANNEL15, "channelType": "UserPermission",
                 "url": "http://acme.cdn.salesforce-experience.com/cms/delivery/media/K?channelId=x&oid=" + ORG18}]
        self.assertIsNone(js("h.pickChannel(%s)" % J(urls)))

    def test_api_version(self):
        self.assertEqual(js("h.apiVersionOf(%s)" % J(variant())), "v77.0")
        self.assertRegex(js("h.apiVersionOf({})"), r"^v\d+\.0$")

    def test_describe_variant(self):
        d = js("h.describeVariant(%s)" % J(variant()))
        self.assertEqual(d["state"], "ready")
        self.assertEqual(d["channel"]["channelId"], CHANNEL15)
        self.assertEqual(d["contentId"], CONTENT18)
        self.assertEqual(d["apiVersion"], "v77.0")
        email = variant(contentType={"fullyQualifiedName": "sfdc_cms__email"})
        self.assertEqual(js("h.describeVariant(%s)" % J(email))["state"], "hidden")
        self.assertEqual(js("h.describeVariant(null)")["state"], "hidden")
        draft = js("h.describeVariant(%s)" % J(variant(isPublished=False)))
        self.assertEqual(draft["state"], "disabled")
        self.assertIn("ublish", draft["reason"])
        nochannel = js("h.describeVariant(%s)" % J(variant(deliveryUrls=[])))
        self.assertEqual(nochannel["state"], "disabled")
        self.assertIn("channel", nochannel["reason"])

    def test_delivery_json_url(self):
        url = js("h.deliveryJsonUrl({cdnOrigin: %s, apiVersion: 'v77.0', channelId: %s, contentId: %s, orgId: %s,"
                 " language: 'en_US', cacheBust: 'abc 1'})" % (J(CDN_ORIGIN), J(CHANNEL15), J(CONTENT18), J(ORG18)))
        self.assertEqual(url, "%s/cms/delivery/v77.0/%s/contents/%s?oid=%s&language=en_US&_cb=abc%%201"
                         % (CDN_ORIGIN, js("h.to18(%s)" % J(CHANNEL15)), CONTENT18, ORG18))
        nolang = js("h.deliveryJsonUrl({cdnOrigin: %s, apiVersion: 'v77.0', channelId: %s, contentId: %s, orgId: %s,"
                    " cacheBust: 'x'})" % (J(CDN_ORIGIN), J(CHANNEL15), J(CONTENT18), J(ORG18)))
        self.assertNotIn("language=", nolang)
        self.assertTrue(nolang.endswith("&_cb=x"))

    def test_link_from_delivery(self):
        body = {"title": "Terms", "publishedDate": "2030-01-02T03:04:05.000Z",
                "contentBody": {"sfdc_cms:media": {"url": FILE_URL}}}
        self.assertEqual(js("h.linkFromDelivery(%s)" % J(body)),
                         {"url": FILE_URL, "title": "Terms", "publishedDate": "2030-01-02T03:04:05.000Z"})
        for bad in ({}, None, {"contentBody": {}}, {"contentBody": {"sfdc_cms:media": {"url": "/cms/media/x"}}},
                    {"contentBody": {"sfdc_cms:media": {"url": "javascript:alert(1)"}}},
                    {"contentBody": {"sfdc_cms:media": {"url": "http://insecure.example.com/a.pdf"}}}):
            self.assertIsNone(js("h.linkFromDelivery(%s)" % J(bad)), bad)

    def test_hidden_and_ready_carry_what_the_one_shot_mode_needs(self):
        ready = js("h.describeVariant(%s)" % J(variant()))
        self.assertEqual(ready["contentKey"], KEY)
        email = variant(contentType={"fullyQualifiedName": "sfdc_cms__email"})
        self.assertIn("not a document", js("h.describeVariant(%s)" % J(email))["reason"])

    def test_publication_stamp(self):
        self.assertEqual(js("h.publicationStamp('2030-01-02T03:04:05.000Z', %s)" % J(FILE_URL)), str(STAMP))
        # Same publication, same stamp: never a random value.
        self.assertEqual(js("h.publicationStamp('2030-01-02T03:04:05.000Z', null)"), str(STAMP))
        # No usable date: the hash of the file in the preview link.
        self.assertEqual(js("h.publicationStamp(null, %s)" % J(FILE_URL)), "0123456789abcdef0123456789abcdef")
        self.assertEqual(js("h.publicationStamp('garbage', %s)" % J(FILE_URL)), "0123456789abcdef0123456789abcdef")
        self.assertIsNone(js("h.publicationStamp(null, 'https://cdn.example.com/a.pdf')"))

    def test_download_url(self):
        url = js("h.downloadUrl({cdnOrigin: %s, contentKey: %s, channelId: %s, orgId: %s, stamp: '123'})"
                 % (J(CDN_ORIGIN), J(KEY), J(CHANNEL15 + "AAA"), J(ORG18[:15])))
        self.assertEqual(url, DOWNLOAD_URL.replace("v=%d" % STAMP, "v=123"))
        for missing in ("cdnOrigin", "contentKey", "channelId", "orgId", "stamp"):
            parts = {"cdnOrigin": CDN_ORIGIN, "contentKey": KEY, "channelId": CHANNEL15, "orgId": ORG18, "stamp": "1"}
            parts[missing] = None
            self.assertIsNone(js("h.downloadUrl(%s)" % J(parts)), missing)
        self.assertIsNone(js("h.downloadUrl({cdnOrigin: %s, contentKey: 'a/b?c', channelId: %s, orgId: %s, stamp: '1'})"
                             % (J(CDN_ORIGIN), J(CHANNEL15), J(ORG18))), "content key must be a plain key")

    def test_links_from_delivery(self):
        channel = {"channelId": CHANNEL15, "orgId": ORG18, "cdnOrigin": CDN_ORIGIN}
        links = js("h.linksFromDelivery(%s, %s, null)" % (J(DELIVERY), J(channel)))
        self.assertEqual(links["previewUrl"], FILE_URL)
        self.assertEqual(links["downloadUrl"], DOWNLOAD_URL)
        self.assertEqual(links["title"], "Terms")
        # The key of the page's own record is used when the public record has none.
        nokey = dict(DELIVERY); del nokey["contentKey"]
        self.assertEqual(js("h.linksFromDelivery(%s, %s, %s)" % (J(nokey), J(channel), J(KEY)))["downloadUrl"],
                         DOWNLOAD_URL)
        self.assertIsNone(js("h.linksFromDelivery(%s, %s, null)" % (J(nokey), J(channel))))
        self.assertIsNone(js("h.linksFromDelivery({}, %s, %s)" % (J(channel), J(KEY))))


@unittest.skipUnless(NODE, "node is not installed")
class SameOrigin(unittest.TestCase):
    def test_preview_link_must_live_on_the_channel_cdn(self):
        channel = {"channelId": CHANNEL15, "orgId": ORG18, "cdnOrigin": CDN_ORIGIN}
        foreign = dict(DELIVERY, contentBody={"sfdc_cms:media": {"url": "https://evil.example.net/Terms.pdf"}})
        self.assertIsNone(js("h.linksFromDelivery(%s, %s, null)" % (J(foreign), J(channel))))
        self.assertIsNotNone(js("h.linksFromDelivery(%s, %s, null)" % (J(DELIVERY), J(channel))))


STAMP = 1893553445000  # 2030-01-02T03:04:05Z in milliseconds
DOWNLOAD_URL = "%s/cms/delivery/media/%s?channelId=%s&oid=%s&v=%d" % (CDN_ORIGIN, KEY, CHANNEL15, ORG18, STAMP)
DELIVERY = {"title": "Terms", "publishedDate": "2030-01-02T03:04:05.000Z", "contentKey": KEY,
            "contentType": {"fullyQualifiedName": "sfdc_cms__document"},
            "contentBody": {"sfdc_cms:media": {"url": FILE_URL}}}

# A fake browser window for the one-shot (bookmark) mode: records the order of clipboard writes and opened tabs.
# A fake browser window. The bookmark runs the way a browser runs it: the built javascript: address, tabs and line
# breaks dropped, percent-decoded, evaluated with the window as its global. Records clipboard writes and opened tabs
# and keeps every panel the script showed.
HARNESS = r"""
const vm = require('vm');
const events = [];
const shown = [];
function el(tag) {
  return {
    tagName: String(tag).toUpperCase(), children: [], style: {}, attrs: {}, listeners: {}, _text: '', parent: null,
    isConnected: true, value: '',
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    hasAttribute(k) { return k in this.attrs; }, removeAttribute(k) { delete this.attrs[k]; },
    appendChild(c) { this.children.push(c); c.parent = this; if (this.tagName === 'BODY') { shown.push(c); } return c; },
    remove() { if (this.parent) { this.parent.children = this.parent.children.filter((x) => x !== this); } },
    addEventListener(t, f) { this.listeners[t] = f; }, select() {}, focus() {}, setSelectionRange() {},
    querySelectorAll() { return []; }, getClientRects() { return [1]; },
    get textContent() { return this._text + this.children.map((c) => c.textContent).join(' '); },
    set textContent(v) { this._text = String(v); this.children = []; },
  };
}
function flat(e, out) { out.push(e); e.children.forEach((c) => flat(c, out)); return out; }
const body = el('body');
function action(name) {
  return {
    setParams(p) { this.p = p; },
    setCallback(_s, cb) { this.cb = cb; },
    run() {
      const v = name === 'getManagedContent' ? Object.assign({}, O.variant, { deliveryUrls: undefined }) : O.variant;
      this.cb({ getState: () => 'SUCCESS', getReturnValue: () => v, getError: () => [] });
    },
  };
}
const win = {
  location: { pathname: O.path, hostname: O.host },
  document: {
    body: body, visibilityState: 'visible', createElement: el, addEventListener() {}, removeEventListener() {},
    querySelectorAll() { return flat(body, []).slice(1).filter((e) => e.hasAttribute('data-cms-file-links-panel')); },
    execCommand() { if (O.execCopy) { events.push('exec-copy'); } return !!O.execCopy; },
  },
  navigator: { clipboard: { writeText(t) {
    if (O.clipboard === 'reject') { return Promise.reject(new Error('Document is not focused')); }
    events.push('clipboard:' + t); return Promise.resolve();
  } } },
  fetch(url, init) {
    win.lastFetch = url;
    if (O.delivery === 'hang') {
      return new Promise((_ok, fail) => init && init.signal && init.signal.addEventListener('abort', () => fail(new Error('aborted'))));
    }
    if (!O.delivery) { return Promise.resolve({ status: 404, ok: false, json: () => Promise.reject(new Error('x')) }); }
    return Promise.resolve({ status: 200, ok: true, json: () => Promise.resolve(O.delivery) });
  },
  open(url) { events.push('open:' + url); return O.popup === 'blocked' ? null : { opener: win }; },
  focus() {}, setTimeout: O.fastTimers ? (f, ms) => setTimeout(f, ms / 100) : setTimeout, clearTimeout: clearTimeout, console: { debug() {} },
  AbortController: AbortController, URL: URL,
};
if (O.aura) {
  win.$A = { get: (n) => (n.startsWith('c.') ? action(n.split('.').pop()) : null), enqueueAction: (a) => a.run(),
             getCallback: (f) => f };
}
win.window = win;
const code = decodeURIComponent(ADDRESS.replace(/[\t\n\r]/g, '').slice('javascript:'.length));
const value = vm.runInNewContext(code, win);
const started = Date.now();
(function wait() {
  const last = shown[shown.length - 1];
  const state = last ? last.getAttribute('data-cms-file-links-panel') : null;
  if ((!state || state === 'busy') && Date.now() - started < O.waitMs) { setTimeout(wait, 5); return; }
  const panel = last;
  const before = events.length;
  let prevented = 0, stopped = 0;
  if (panel) {
    flat(panel, []).filter((e) => e.hasAttribute('data-cms-file-links-url') && e.listeners.click).forEach((a) => a.listeners.click(
      { preventDefault() { prevented++; }, stopPropagation() { stopped++; } }));
  }
  process.stdout.write(JSON.stringify({
    value: value === undefined ? null : String(value), events: events.slice(0, before),
    linkClicks: { events: events.slice(before), prevented: prevented, stopped: stopped },
    panels: flat(body, []).filter((e) => e.hasAttribute('data-cms-file-links-panel')).length, fetch: win.lastFetch || null,
    panelState: state, text: panel ? panel.textContent : '', elapsed: Date.now() - started,
    links: panel ? flat(panel, []).filter((e) => e.hasAttribute('data-cms-file-links-url')).map((a) => a.getAttribute('data-cms-file-links-url')) : [],
    anchors: panel ? flat(panel, []).filter((e) => e.tagName === 'A').length : 0,
    tails: panel ? flat(panel, []).filter((e) => e.hasAttribute('data-cms-file-links-tail')).map((e) => e.textContent) : [],
    hrefs: panel ? flat(panel, []).filter((e) => e.tagName === 'A').map((a) => a.href) : [],
    buttons: panel ? flat(panel, []).filter((e) => e.tagName === 'BUTTON').map((b) => b.textContent) : [],
  }));
  process.exit(0);
})();
"""


def scenario(**over):
    opts = {"path": "/lightning/r/ManagedContent/%s/view" % CONTENT18, "host": LIGHTNING_HOST, "variant": variant(),
            "delivery": DELIVERY, "aura": True, "clipboard": "ok", "execCopy": False, "popup": "ok", "waitMs": 3000, "fastTimers": False}
    opts.update(over)
    code = "const ADDRESS = %s; const O = %s;\n%s" % (json.dumps(mb.bookmarklet(SRC)), json.dumps(opts), HARNESS)
    r = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise AssertionError("node failed: " + r.stderr[-1500:])
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class OneShot(unittest.TestCase):
    """The bookmark's click: copy the direct link and show a panel with both links. Nothing opens by itself."""

    def test_copies_the_direct_link_and_opens_nothing(self):
        out = scenario()
        self.assertIsNone(out["value"], "the address must evaluate to undefined, or the browser replaces the page")
        self.assertEqual(out["events"], ["clipboard:" + DOWNLOAD_URL], "no new tab on its own")
        self.assertEqual((out["panels"], out["panelState"]), (1, "done"))
        self.assertIn("copied", out["text"].lower())
        self.assertEqual(out["links"], [DOWNLOAD_URL, FILE_URL])
        self.assertIn("_cb=", out["fetch"])

    def test_a_pop_up_blocker_changes_nothing(self):
        out = scenario(popup="blocked")
        self.assertEqual(out["panelState"], "done")
        self.assertEqual(out["events"], ["clipboard:" + DOWNLOAD_URL])

    def test_clipboard_refused_shows_the_link_and_a_copy_button(self):
        out = scenario(clipboard="reject")
        self.assertEqual(out["panelState"], "partial")
        self.assertEqual(out["links"], [DOWNLOAD_URL, FILE_URL])
        self.assertIn("not copied", out["text"].lower())
        self.assertTrue(any("Copy" in b for b in out["buttons"]), out["buttons"])

    def test_clipboard_refused_falls_back_to_the_legacy_copy(self):
        out = scenario(clipboard="reject", execCopy=True)
        self.assertEqual(out["panelState"], "done")
        self.assertEqual(out["events"], ["exec-copy"])

    def test_panel_uses_the_words_of_the_file_links_tab_and_stays_compact(self):
        out = scenario()
        self.assertIn("Direct link copied", out["text"])
        self.assertNotIn("Download link", out["text"])
        self.assertNotIn("Preview link", out["text"])
        self.assertEqual([b for b in out["buttons"] if b != "×"], ["Copy", "Open"])
        self.assertIn("×", out["buttons"])
        # the two addresses share the host: the host is the part that gives way, so the paths stay readable
        self.assertIn("/cms/delivery/media/", out["tails"][0])
        self.assertIn("/_scs/cms/", out["tails"][1])
        self.assertFalse(any(t.startswith("http") for t in out["tails"]))

    def test_panel_links_are_opened_by_the_script_not_by_the_page(self):
        out = scenario()
        self.assertEqual(out["anchors"], 2)
        self.assertEqual(out["hrefs"], out["links"])
        self.assertEqual(out["linkClicks"]["events"], ["open:" + DOWNLOAD_URL, "open:" + FILE_URL])
        self.assertEqual((out["linkClicks"]["prevented"], out["linkClicks"]["stopped"]), (2, 2))
        blocked = scenario(popup="blocked")["linkClicks"]
        self.assertEqual((blocked["prevented"], blocked["stopped"]), (0, 2))

    def assert_nothing_happened(self, out, word):
        self.assertEqual(out["events"], [], "nothing may be copied or opened")
        self.assertEqual((out["panels"], out["panelState"]), (1, "info"))
        self.assertIn(word, out["text"])
        self.assertEqual(out["links"], [])

    def test_not_a_cms_page(self):
        self.assert_nothing_happened(scenario(path="/lightning/page/home"), "CMS document")

    def test_not_a_document(self):
        email = variant(contentType={"fullyQualifiedName": "sfdc_cms__email"})
        self.assert_nothing_happened(scenario(variant=email), "not a document")

    def test_not_published(self):
        self.assert_nothing_happened(scenario(variant=variant(isPublished=False)), "ublish")

    def test_no_public_record(self):
        self.assert_nothing_happened(scenario(delivery=None), "ublish")

    def test_no_aura_says_the_bookmark_needs_an_update(self):
        # the bookmark leans on the page's internal Aura client; a Salesforce release can take it away
        self.assert_nothing_happened(scenario(aura=False), "bookmark needs an update")

    def test_a_file_address_off_the_org_cdn_is_never_offered(self):
        foreign = dict(DELIVERY, contentBody={"sfdc_cms:media": {"url": "https://evil.example.net/Terms.pdf"}})
        self.assert_nothing_happened(scenario(delivery=foreign), "ublish")

    def test_a_cdn_that_does_not_answer_ends_with_a_message(self):
        # the record read has a time limit: the panel must not stay on "Reading the public links"
        out = scenario(delivery="hang", fastTimers=True)  # the window's clock runs 100 times faster
        self.assert_nothing_happened(out, "did not answer")
        self.assertLess(out["elapsed"], 1000)


class BookmarkletTest(unittest.TestCase):
    """The build: one javascript: address, safe to put in an href and to store as a bookmark."""

    def address(self):
        return mb.bookmarklet(SRC)

    def test_is_one_javascript_address_ending_in_undefined(self):
        url = self.address()
        self.assertTrue(url.startswith("javascript:"))
        self.assertTrue(unquote(url).rstrip().endswith("void 0;"), "the browser must not replace the page")

    def test_address_has_only_url_safe_characters(self):
        # a browser drops raw tabs and line breaks from an address: a line comment would then swallow the rest
        body = self.address()[len("javascript:"):]
        self.assertRegex(body, r"^[A-Za-z0-9\-_.!~*'();/?:@&=+$,\[\]%]*$")
        self.assertIsNone(re.search(r"%(?![0-9A-Fa-f]{2})", body), "every % starts an escape")
        self.assertNotIn('"', body, "must fit an href attribute")
        self.assertIn("%0A", body, "line breaks are kept, encoded")

    def test_source_keeps_every_string_on_one_line(self):
        # the build strips indentation and comment lines; that is safe only without multi-line strings
        self.assertNotIn("`", SRC, "no template literals")
        self.assertIsNone(re.search(r"\\\n", SRC), "no line continuation inside a string")
        for line in SRC.splitlines():
            text = line.strip()
            if text.startswith("/*") and "*/" in text:
                self.assertTrue(text.endswith("*/"), "no code after a one-line comment block: " + text)

    def test_address_stays_small(self):
        # Firefox keeps bookmark addresses up to about 64K characters; comments and indentation stay out
        self.assertLess(len(self.address()), 20000)
        self.assertNotIn("How it works", unquote(self.address()))

    def test_page_has_a_link_to_drag_and_the_file_is_current(self):
        page = mb.page(SRC)
        self.assertIn('href="' + html.escape(self.address(), quote=True) + '"', page)
        path = os.path.join(HERE, "bookmarklet.html")
        self.assertTrue(os.path.exists(path), "run python3 make_bookmarklet.py")
        self.assertEqual(read(path), page, "bookmarklet.html is stale: run make_bookmarklet.py")

    def test_page_describes_the_one_click_behaviour(self):
        page = mb.page(SRC)
        text = page[:page.index('href="javascript:')] + page[page.index("</a>"):]
        for word in ("direct link", "view link", "copied"):
            self.assertIn(word, text)
        self.assertNotIn("button appears", text)


if __name__ == "__main__":
    unittest.main()
