#!/usr/bin/env python3
"""Offline tests of cms_links.user.js (no org, no browser, no arguments).

The userscript exports its pure helpers when it is loaded by node (module.exports), so the helpers are run
with made-up Ids and hosts. Static checks cover the metadata block, the copies in extension/ and the rule that
no org-specific Id or domain is hard-coded. Tests that need node are skipped when node is missing.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "cms_links.user.js"
EXT = HERE / "extension"
NODE = shutil.which("node")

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
            % (json.dumps(str(SCRIPT)), expr))
    r = subprocess.run([NODE, "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if r.returncode != 0:
        raise AssertionError("node failed: " + r.stderr[-800:])
    return json.loads(r.stdout)


def J(value):
    return json.dumps(value)


class StaticChecks(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.exists(), "cms_links.user.js is missing")
        self.src = SCRIPT.read_text(encoding="utf-8")

    def test_metadata_block(self):
        m = re.search(r"// ==UserScript==\n(.*?)// ==/UserScript==", self.src, re.S)
        self.assertIsNotNone(m, "no userscript metadata block")
        self.assertTrue(self.src.lstrip().startswith("// ==UserScript=="), "metadata block must come first")
        meta = dict(re.findall(r"// @(\S+)\s+(.+)", m.group(1)))
        for key in ("name", "namespace", "version", "description", "match", "grant", "run-at"):
            self.assertIn(key, meta, "metadata key @%s missing" % key)
        matches = re.findall(r"// @match\s+(\S+)", m.group(1))
        self.assertIn("https://*.lightning.force.com/*", matches)
        for pat in matches:
            self.assertTrue(pat.startswith("https://*."), "@match must be generic, got " + pat)
        # The script calls Aura in the page: it must run in the page's own JavaScript world.
        self.assertEqual(meta["grant"].strip(), "none")
        self.assertRegex(meta["version"].strip(), r"^\d+\.\d+\.\d+$")

    def test_no_org_specific_values(self):
        # Ids: a 15/18-character Salesforce Id starts with a 3-character key prefix followed by an instance part.
        for prefix in ("00D", "0ap", "20Y", "0Zu", "9Ps", "005"):
            hits = re.findall(r"\b%s[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?\b" % prefix, self.src)
            self.assertEqual(hits, [], "hard-coded Id in the userscript: %s" % hits)
        # Domains: no concrete My Domain host, only suffixes.
        hosts = re.findall(r"[A-Za-z0-9-]+(?:--[A-Za-z0-9-]+)?(?:\.sandbox)?\.(?:lightning\.force|my\.salesforce|"
                           r"cdn\.salesforce-experience|my\.site)\.com", self.src)
        self.assertEqual(hosts, [], "hard-coded org host in the userscript: %s" % hosts)
        self.assertNotIn("cl1789649819337", self.src)

    def test_single_config_block(self):
        self.assertEqual(len(re.findall(r"^\s*// =+ CONFIG", self.src, re.M)), 1, "one marked CONFIG block expected")
        self.assertEqual(len(re.findall(r"^\s*// =+ END CONFIG", self.src, re.M)), 1)

    def test_no_secrets_or_remote_code(self):
        low = self.src.lower()
        for bad in ("eval(", "new function(", "@require", "document.cookie", "sid="):
            self.assertNotIn(bad, low, "userscript must not use " + bad)
        # The Aura token is never read: actions go through the page's own $A.
        self.assertNotIn("AuraClientService.token", self.src)

    def test_extension_is_in_sync(self):
        if not EXT.exists():
            self.skipTest("no extension/ folder")
        man = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(man["manifest_version"], 3)
        cs = man["content_scripts"]
        self.assertEqual(len(cs), 1)
        self.assertEqual(cs[0]["world"], "MAIN", "the script needs the page's $A: MAIN world")
        self.assertIn("https://*.lightning.force.com/*", cs[0]["matches"])
        self.assertEqual(man.get("permissions", []), [], "no extension permissions are needed")
        self.assertNotIn("host_permissions", man)
        for name in cs[0]["js"]:
            self.assertEqual((EXT / name).read_text(encoding="utf-8"), self.src,
                             "extension/%s differs from cms_links.user.js (copy it again)" % name)
        ver = re.search(r"// @version\s+(\S+)", self.src).group(1)
        self.assertEqual(man["version"], ver)


@unittest.skipUnless(NODE, "node is not installed")
class Helpers(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.exists(), "cms_links.user.js is missing")

    def test_loading_in_node_has_no_side_effects(self):
        keys = js("Object.keys(h).sort()")
        for name in ("CONFIG", "recordIdFromPath", "to18", "to15", "pickChannel", "apiVersionOf", "describeVariant",
                     "deliveryJsonUrl", "linkFromDelivery", "cdnOriginFromLightningHost", "start", "runOnce",
                     "publicationStamp", "downloadUrl", "linksFromDelivery"):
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

    def test_cdn_origin_from_lightning_host(self):
        self.assertEqual(js("h.cdnOriginFromLightningHost(%s)" % J(LIGHTNING_HOST)), CDN_ORIGIN)
        self.assertEqual(js("h.cdnOriginFromLightningHost('acme.lightning.force.com')"),
                         "https://acme.cdn.salesforce-experience.com")
        self.assertIsNone(js("h.cdnOriginFromLightningHost('example.com')"))

    def test_pick_channel_prefers_public_cdn_channel(self):
        ch = js("h.pickChannel(%s, h.CONFIG)" % J(variant()["deliveryUrls"]))
        self.assertEqual(ch, {"channelId": CHANNEL15, "orgId": ORG18, "cdnOrigin": CDN_ORIGIN})

    def test_pick_channel_none(self):
        only_site = variant()["deliveryUrls"][:1]
        self.assertIsNone(js("h.pickChannel(%s, h.CONFIG)" % J(only_site)))
        self.assertIsNone(js("h.pickChannel(null, h.CONFIG)"))
        self.assertIsNone(js("h.pickChannel([{channelId: 'x', channelType: 'UserPermission', url: 'not a url'}], h.CONFIG)"))

    def test_pick_channel_config_override(self):
        cfg = {"channelId": "0apxx00000000Qq", "orgId": ORG18, "cdnOrigin": "https://cdn.example.com"}
        ch = js("h.pickChannel(%s, Object.assign({}, h.CONFIG, %s))" % (J(variant()["deliveryUrls"]), J(cfg)))
        self.assertEqual(ch, cfg)

    def test_pick_channel_rejects_plain_http(self):
        urls = [{"channelId": CHANNEL15, "channelType": "UserPermission",
                 "url": "http://acme.cdn.salesforce-experience.com/cms/delivery/media/K?channelId=x&oid=" + ORG18}]
        self.assertIsNone(js("h.pickChannel(%s, h.CONFIG)" % J(urls)))

    def test_api_version(self):
        self.assertEqual(js("h.apiVersionOf(%s, h.CONFIG)" % J(variant())), "v77.0")
        fallback = js("h.apiVersionOf({}, h.CONFIG)")
        self.assertRegex(fallback, r"^v\d+\.0$")
        self.assertEqual(fallback, js("h.CONFIG.apiVersion"))

    def test_describe_variant(self):
        d = js("h.describeVariant(%s, h.CONFIG)" % J(variant()))
        self.assertEqual(d["state"], "ready")
        self.assertEqual(d["channel"]["channelId"], CHANNEL15)
        self.assertEqual(d["contentId"], CONTENT18)
        self.assertEqual(d["apiVersion"], "v77.0")
        email = variant(contentType={"fullyQualifiedName": "sfdc_cms__email"})
        self.assertEqual(js("h.describeVariant(%s, h.CONFIG)" % J(email))["state"], "hidden")
        self.assertEqual(js("h.describeVariant(null, h.CONFIG)")["state"], "hidden")
        draft = js("h.describeVariant(%s, h.CONFIG)" % J(variant(isPublished=False)))
        self.assertEqual(draft["state"], "disabled")
        self.assertIn("ublish", draft["reason"])
        nochannel = js("h.describeVariant(%s, h.CONFIG)" % J(variant(deliveryUrls=[])))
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
        ready = js("h.describeVariant(%s, h.CONFIG)" % J(variant()))
        self.assertEqual(ready["contentKey"], KEY)
        email = variant(contentType={"fullyQualifiedName": "sfdc_cms__email"})
        self.assertIn("not a document", js("h.describeVariant(%s, h.CONFIG)" % J(email))["reason"])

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


STAMP = 1893553445000  # 2030-01-02T03:04:05Z in milliseconds
DOWNLOAD_URL = "%s/cms/delivery/media/%s?channelId=%s&oid=%s&v=%d" % (CDN_ORIGIN, KEY, CHANNEL15, ORG18, STAMP)
DELIVERY = {"title": "Terms", "publishedDate": "2030-01-02T03:04:05.000Z", "contentKey": KEY,
            "contentType": {"fullyQualifiedName": "sfdc_cms__document"},
            "contentBody": {"sfdc_cms:media": {"url": FILE_URL}}}

# A fake browser window for the one-shot (bookmark) mode: records the order of clipboard writes and opened tabs.
HARNESS = r"""
const h = require(SCRIPT_PATH);
const events = [];
function el(tag) {
  return {
    tagName: String(tag).toUpperCase(), children: [], style: {}, attrs: {}, listeners: {}, _text: '', parent: null,
    isConnected: true, value: '',
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    hasAttribute(k) { return k in this.attrs; }, removeAttribute(k) { delete this.attrs[k]; },
    appendChild(c) { this.children.push(c); c.parent = this; return c; },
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
    querySelectorAll() { return flat(body, []).slice(1); },
    execCommand() { if (O.execCopy) { events.push('exec-copy'); } return !!O.execCopy; },
  },
  navigator: { clipboard: { writeText(t) {
    if (O.clipboard === 'reject') { return Promise.reject(new Error('Document is not focused')); }
    events.push('clipboard:' + t); return Promise.resolve();
  } } },
  fetch(url) {
    events.push('fetch');
    win.lastFetch = url;
    if (!O.delivery) { return Promise.resolve({ status: 404, ok: false, json: () => Promise.reject(new Error('x')) }); }
    return Promise.resolve({ status: 200, ok: true, json: () => Promise.resolve(O.delivery) });
  },
  open(url) { events.push('open:' + url); return O.popup === 'blocked' ? null : { opener: win }; },
  focus() {}, setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, console: { debug() {} },
};
if (O.aura) {
  win.$A = { get: (n) => (n.startsWith('c.') ? action(n.split('.').pop()) : null), enqueueAction: (a) => a.run(),
             getCallback: (f) => f };
}
h.runOnce(win).then((result) => {
  const panels = flat(body, []).filter((e) => e.hasAttribute('data-cms-file-links-panel'));
  const panel = panels[panels.length - 1];
  const before = events.length;
  let prevented = 0, stopped = 0;
  if (panel) {
    flat(panel, []).filter((e) => e.hasAttribute('data-cms-file-links-url') && e.listeners.click).forEach((a) => a.listeners.click(
      { preventDefault() { prevented++; }, stopPropagation() { stopped++; } }));
  }
  const linkClicks = { events: events.slice(before), prevented: prevented, stopped: stopped };
  process.stdout.write(JSON.stringify({
    result: result, events: events.slice(0, before).filter((e) => e !== 'fetch'), linkClicks: linkClicks, panels: panels.length, fetch: win.lastFetch || null,
    panelState: panel ? panel.getAttribute('data-cms-file-links-panel') : null, text: panel ? panel.textContent : '',
    links: panel ? flat(panel, []).filter((e) => e.hasAttribute('data-cms-file-links-url')).map((a) => a.getAttribute('data-cms-file-links-url')) : [],
    anchors: panel ? flat(panel, []).filter((e) => e.tagName === 'A').length : 0,
    tails: panel ? flat(panel, []).filter((e) => e.hasAttribute('data-cms-file-links-tail')).map((e) => e.textContent) : [],
    hrefs: panel ? flat(panel, []).filter((e) => e.tagName === 'A').map((a) => a.href) : [],
    buttons: panel ? flat(panel, []).filter((e) => e.tagName === 'BUTTON').map((b) => b.textContent) : [],
  }));
  process.exit(0);
}, (e) => { process.stderr.write(String(e && e.stack)); process.exit(1); });
"""


def scenario(**over):
    opts = {"path": "/lightning/r/ManagedContent/%s/view" % CONTENT18, "host": LIGHTNING_HOST, "variant": variant(),
            "delivery": DELIVERY, "aura": True, "clipboard": "ok", "execCopy": False, "popup": "ok"}
    opts.update(over)
    code = "const SCRIPT_PATH = %s; const O = %s;\n%s" % (json.dumps(str(SCRIPT)), json.dumps(opts), HARNESS)
    r = subprocess.run([NODE, "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if r.returncode != 0:
        raise AssertionError("node failed: " + r.stderr[-1500:])
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class OneShot(unittest.TestCase):
    """The bookmark: copy the direct link and show a panel with both links. Nothing opens by itself."""

    def test_copies_the_direct_link_and_opens_nothing(self):
        out = scenario()
        self.assertEqual(out["events"], ["clipboard:" + DOWNLOAD_URL], "no new tab on its own")
        self.assertEqual(out["result"]["state"], "done")
        self.assertTrue(out["result"]["copied"])
        self.assertNotIn("opened", out["result"])
        self.assertEqual(out["result"]["downloadUrl"], DOWNLOAD_URL)
        self.assertEqual(out["result"]["previewUrl"], FILE_URL)
        self.assertEqual((out["panels"], out["panelState"]), (1, "done"))
        self.assertIn("copied", out["text"].lower())
        self.assertIn(DOWNLOAD_URL, out["links"])
        self.assertIn("_cb=", out["fetch"])

    def test_a_pop_up_blocker_changes_nothing(self):
        # The script opens no tab by itself any more, so a blocker cannot spoil the click.
        out = scenario(popup="blocked")
        self.assertEqual(out["result"]["state"], "done")
        self.assertEqual(out["events"], ["clipboard:" + DOWNLOAD_URL])
        self.assertIn(FILE_URL, out["links"])

    def test_clipboard_refused_shows_the_link_and_a_copy_button(self):
        out = scenario(clipboard="reject")
        self.assertEqual(out["result"]["state"], "partial")
        self.assertFalse(out["result"]["copied"])
        self.assertIn(DOWNLOAD_URL, out["links"])
        self.assertIn("not copied", out["text"].lower())
        self.assertTrue(any("Copy" in b for b in out["buttons"]), out["buttons"])
        self.assertIn(FILE_URL, out["links"])

    def test_clipboard_refused_falls_back_to_the_legacy_copy(self):
        out = scenario(clipboard="reject", execCopy=True)
        self.assertTrue(out["result"]["copied"])
        self.assertEqual(out["events"], ["exec-copy"])

    def test_panel_uses_the_words_of_the_file_links_tab_and_stays_compact(self):
        # The first panel read like a debug dump (two wrapped URLs, long captions). Now: a short title, one line per
        # link with its own button, the same words as the File Links tab (direct link / view), a close cross.
        out = scenario()
        self.assertIn("Direct link copied", out["text"])
        self.assertNotIn("Download link", out["text"])
        self.assertNotIn("Preview link", out["text"])
        self.assertEqual([b for b in out["buttons"] if b != "\u00d7"], ["Copy", "Open"])
        self.assertNotIn("Close", out["buttons"])
        self.assertIn("\u00d7", out["buttons"])
        # the two addresses share the host: the host is the part that gives way, so the paths stay readable
        self.assertIn("/cms/delivery/media/", out["tails"][0])
        self.assertIn("/_scs/cms/", out["tails"][1])
        self.assertFalse(any(t.startswith("http") for t in out["tails"]))

    def test_panel_always_offers_both_links_by_hand(self):
        out = scenario()
        self.assertIn(FILE_URL, out["links"])
        self.assertIn(DOWNLOAD_URL, out["links"])
        self.assertTrue(any("Copy" in b for b in out["buttons"]))

    def test_panel_links_are_opened_by_the_script_not_by_the_page(self):
        # The panel's links are real <a> elements (right-click, keyboard), but the script opens them itself and
        # keeps the click away from Lightning's own link handling.
        out = scenario()
        self.assertEqual(out["anchors"], 2)
        self.assertEqual(out["hrefs"], out["links"])
        self.assertEqual(out["linkClicks"]["events"], ["open:" + DOWNLOAD_URL, "open:" + FILE_URL])
        self.assertEqual((out["linkClicks"]["prevented"], out["linkClicks"]["stopped"]), (2, 2))
        # When the browser blocks even that, the link's own action is left alone.
        blocked = scenario(popup="blocked")["linkClicks"]
        self.assertEqual((blocked["prevented"], blocked["stopped"]), (0, 2))

    def assert_nothing_happened(self, out, word):
        self.assertEqual(out["events"], [], "nothing may be copied or opened")
        self.assertEqual(out["result"]["state"], "info")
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

    def test_no_aura_and_no_config(self):
        self.assert_nothing_happened(scenario(aura=False), "CONFIG")

    def test_second_click_replaces_the_panel(self):
        # One panel at a time is checked in the browser test; here: the result is a fresh run each time.
        self.assertEqual(scenario()["panels"], 1)


if __name__ == "__main__":
    unittest.main()
