"""Tests for File Links (offline): the tab page cmsFileLinks, the editor card cmsFileLinkCard, the shared link module
cmsFileLinkResolver and the Apex class CmsFileLinks.

Run: python3 tests/test_resolver.py   (most cases need node)
Background: a marketer sees no public link on a CMS document. Apex CmsFileLinks lists published documents and images
(delivery API); the browser reads each public file link from the CDN (cmsFileLinkResolver).
"""
import os
import json
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TAB = "CMS_File_Links"


class TabFilesTest(unittest.TestCase):
    """The tab page: LWC cmsFileLinks behind a CustomTab, visible through the permission set."""
    BASE = os.path.join(ROOT, "force-app", "main", "default")

    def read(self, *parts):
        with open(os.path.join(self.BASE, *parts), encoding="utf-8") as f:
            return f.read()

    def page_js(self):
        """The component and the plain module beside it (the list logic)."""
        return self.read("lwc", "cmsFileLinks", "cmsFileLinks.js") + self.read("lwc", "cmsFileLinks", "fileList.js")

    def test_component_wiring(self):
        # links of every title are generated together, and leaving the tab stops the background reading
        js = self.read("lwc", "cmsFileLinks", "cmsFileLinks.js")
        self.assertIn("Promise.all(", js)
        self.assertIn("disconnectedCallback()", js)
        self.assertIn("from './fileList'", js)
        self.assertNotIn("this.template", js.split("copyText(")[1][:40], "copyText needs no container")

    def test_tab_points_to_the_page_component(self):
        tab = self.read("tabs", TAB + ".tab-meta.xml")
        self.assertIn("<lwcComponent>cmsFileLinks</lwcComponent>", tab)
        self.assertIn("<label>File Links</label>", tab)
        self.assertIn("<target>lightning__Tab</target>", self.read("lwc", "cmsFileLinks", "cmsFileLinks.js-meta.xml"))

    def test_permission_set_shows_the_tab(self):
        ps = self.read("permissionsets", "CMS_File_Links.permissionset-meta.xml")
        self.assertRegex(ps, r"<tabSettings>\s*<tab>%s</tab>\s*<visibility>Visible</visibility>\s*</tabSettings>" % TAB)
        self.assertIn("<apexClass>CmsFileLinks</apexClass>", ps)

    def test_page_is_a_table_with_navigation_search_and_states(self):
        js = self.page_js()
        html = self.read("lwc", "cmsFileLinks", "cmsFileLinks.html")
        self.assertIn("lightning-datatable", html)
        self.assertIn("NavigationMixin", js)
        self.assertIn("standard__recordPage", js)
        self.assertIn("ManagedContent", js)
        self.assertIn('type="search"', html)
        self.assertIn("Refresh", html)
        for column in ("Title", "Workspace", "File name", "Type", "Size", "Published"):
            self.assertIn(f"label: '{column}'", js, column)
        self.assertIn("No published files", js + html)
        self.assertIn("No file matches", js + html)
        self.assertIn('role="alert"', html)

    def test_page_lists_documents_and_images_with_a_type_filter(self):
        js = self.read("lwc", "cmsFileLinks", "cmsFileLinks.js")
        html = self.read("lwc", "cmsFileLinks", "cmsFileLinks.html")
        self.assertIn("lightning-combobox", html)  # the same filter control as the native Content list
        for option in ("All Files", "Documents", "Images"):
            self.assertIn(f"label: '{option}'", js, option)
        cls = self.read("classes", "CmsFileLinks.cls")
        self.assertIn("sfdc_cms__image", cls)
        self.assertIn("sfdc_cms__document", cls)
        self.assertIn("@AuraEnabled public String contentType;", cls)

    def test_page_looks_like_the_native_content_list(self):
        # native list: header on the page background, count + filter + search under it, the table in a rounded white
        # container, title as a plain link. No bordered box around the whole page, no bold button in the title cell.
        js = self.read("lwc", "cmsFileLinks", "cmsFileLinks.js")
        html = self.read("lwc", "cmsFileLinks", "cmsFileLinks.html")
        css = self.read("lwc", "cmsFileLinks", "cmsFileLinks.css")
        self.assertIn("label: 'Title', fieldName: 'cmsUrl', type: 'url'", js)
        self.assertIn("GenerateUrl", js)
        self.assertIn('class="table"', html)
        self.assertRegex(css, r"\.table\s*\{[^}]*border-radius")
        self.assertNotRegex(css, r"\.page\s*\{[^}]*border:")

    def test_image_preview_opens_in_a_modal_like_the_cms_quick_view(self):
        # the public hash link of an image can answer 404; the CMS itself previews through the same-origin
        # /cms/media/<contentKey> address (logged-in users), shown in a modal
        js = self.page_js()
        self.assertIn("c/cmsFilePreview", js)
        self.assertIn("/cms/media/", js)
        modal = self.read("lwc", "cmsFilePreview", "cmsFilePreview.js")
        self.assertIn("LightningModal", modal)
        html = self.read("lwc", "cmsFilePreview", "cmsFilePreview.html")
        self.assertIn("lightning-modal-body", html)
        self.assertIn("<img", html)
        self.assertNotIn("no preview", js.lower())


    def test_preview_falls_back_and_says_so_when_the_image_cannot_be_shown(self):
        # a marketer who is not a member of the workspace gets nothing from /cms/media (dev1, non-admin): the modal
        # tries the public address first, then the CMS one, then says why there is no picture
        modal = self.read("lwc", "cmsFilePreview", "cmsFilePreview.js")
        html = self.read("lwc", "cmsFilePreview", "cmsFilePreview.html")
        self.assertIn("@api fallback", modal)
        self.assertIn("onerror={handleError}", html)
        self.assertIn("workspace", html)
        js = self.read("lwc", "cmsFileLinks", "cmsFileLinks.js")
        self.assertIn("fallback:", js)

    def test_preview_image_fits_the_window(self):
        # a 400x1200 poster ran out of the modal on a laptop screen (dev1, 27 files)
        css = self.read("lwc", "cmsFilePreview", "cmsFilePreview.css")
        self.assertRegex(css, r"max-height:\s*\d+vh")
        self.assertIn("max-width: 100%", css)

    def test_title_tooltip_shows_the_full_title(self):
        # long titles are cut in the column, so the hover text must be the title itself
        js = self.read("lwc", "cmsFileLinks", "cmsFileLinks.js")
        self.assertRegex(js, r"tooltip:\s*\{\s*fieldName:\s*'title'\s*\}")
    def test_page_filters_by_workspace(self):
        # a second picker next to the file kind, filled from the workspaces of the listed files
        js = self.page_js()
        html = self.read("lwc", "cmsFileLinks", "cmsFileLinks.html")
        self.assertEqual(html.count("<lightning-combobox"), 2)
        self.assertIn("options={workspaces}", html)
        self.assertIn("All Workspaces", js)
        self.assertIn("get workspaces()", js)

    def test_no_folder_column_without_a_supported_source(self):
        # the folder of an item is only in the REST authoring answer; Apex, SOQL and the public JSON do not carry it
        # (findings.md lists what was tried). A column is added only together with a real source for it.
        self.assertNotIn("Folder", self.read("lwc", "cmsFileLinks", "cmsFileLinks.js"))

    def test_lists_read_the_links_through_the_pool(self):
        # a few hundred files: never one burst of requests, and the table shows before the links are read
        self.assertIn("resolveAll", self.read("lwc", "cmsFileLinks", "cmsFileLinks.js"))

    def test_page_uses_the_shared_module_and_no_org_values(self):
        js = self.read("lwc", "cmsFileLinks", "cmsFileLinks.js")
        self.assertIn("from 'c/cmsFileLinkResolver'", js)
        for bad in ("fetch(", "sfdc_cms:media", "navigator.clipboard", "/cms/delivery/"):
            self.assertNotIn(bad, js, bad)
        folder = os.path.join(self.BASE, "lwc", "cmsFileLinks")
        for name in os.listdir(folder) + [os.path.join("..", "..", "tabs", TAB + ".tab-meta.xml")]:
            text = self.read("lwc", "cmsFileLinks", name)
            self.assertIsNone(re.search(r"\b(00D|0ap|0Zu|20Y)[A-Za-z0-9]{12,15}\b", text), name)
            self.assertNotIn("salesforce-experience.com", text, name)

    def test_the_tab_and_the_card_use_the_same_words_for_the_two_links(self):
        # preview link = opens the file in the browser; direct link = downloads it and survives a new file version
        for bundle in ("cmsFileLinks", "cmsFileLinkCard"):
            text = self.read("lwc", bundle, bundle + ".js") + self.read("lwc", bundle, bundle + ".html")
            self.assertIn("Copy direct link", text, bundle)
            self.assertIn("View file", text, bundle)
            self.assertNotIn("Open preview", text, bundle)
            self.assertNotIn("Copy link", text, bundle)
            self.assertNotIn("Open in a new tab", text, bundle)
            self.assertIn("directUrl", text, bundle)

    def test_apex_adds_the_workspace_name(self):
        cls = self.read("classes", "CmsFileLinks.cls")
        self.assertIn("@AuraEnabled public String workspace;", cls)
        self.assertIn("AuthoredManagedContentSpace.Name", cls)
        self.assertIn("workspace", self.read("classes", "CmsFileLinksTest.cls"))


class ComponentFilesTest(unittest.TestCase):
    LWC = os.path.join(ROOT, "force-app", "main", "default", "lwc")
    CLS = os.path.join(ROOT, "force-app", "main", "default", "classes")

    def read(self, *parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()

    def test_no_org_specific_values_in_the_code(self):
        files = [os.path.join(self.CLS, "CmsFileLinks.cls"), os.path.join(self.CLS, "CmsFileLinksTest.cls")]
        for bundle in ("cmsFileLinks", "cmsFilePreview", "cmsFileLinkCard", "cmsFileLinkResolver"):
            folder = os.path.join(self.LWC, bundle)
            files += [os.path.join(folder, n) for n in os.listdir(folder)]
        for path in files:
            text = self.read(path)
            self.assertIsNone(re.search(r"\b(00D|0ap|0Zu|20Y)[A-Za-z0-9]{12,15}\b", text), f"record Id in {path}")
            self.assertNotIn("my.site.com", text, path)
            self.assertNotIn("salesforce-experience.com", text, path)

    def test_apex_reads_documents_through_the_delivery_api(self):
        cls = self.read(self.CLS, "CmsFileLinks.cls")
        self.assertIn("with sharing", cls)
        self.assertIn("getManagedContentsForChannel", cls)
        self.assertIn("sfdc_cms__document", cls)


    def test_apex_reads_in_large_pages_and_says_how_it_reads(self):
        # 250 is the largest page the delivery API accepted (findings); the channel query is system mode on purpose:
        # a marketer needs no read access to the channel setup object, and only published (public) items come back
        cls = self.read(self.CLS, "CmsFileLinks.cls")
        self.assertRegex(cls, r"pageSize\s*=\s*250\b")
        self.assertRegex(cls, r"FROM ManagedContentChannel WHERE Type = 'UserPermission' WITH SYSTEM_MODE")
        self.assertNotIn("USER_MODE", cls, "user mode turns a blank workspace column into an empty tab")
        self.assertNotIn("source == null", cls, "no test-only branch in the class")

    def test_apex_errors_reach_the_browser_as_a_plain_message(self):
        cls = self.read(self.CLS, "CmsFileLinks.cls")
        self.assertIn("AuraHandledException", cls)
        self.assertIn(".setMessage(READ_FAILED)", cls, "without setMessage getMessage() says 'Script-thrown exception'")
        self.assertIn("failureReachesTheBrowserAsAPlainMessage", self.read(self.CLS, "CmsFileLinksTest.cls"))

    def test_apex_returns_one_document_by_id_or_content_key(self):
        cls = self.read(self.CLS, "CmsFileLinks.cls")
        self.assertRegex(cls, r"@AuraEnabled\s+public static Doc getDocument\(String idOrKey\)")
        self.assertIn("getDocument", self.read(self.CLS, "CmsFileLinksTest.cls"))


class LinkCardTest(unittest.TestCase):
    """cmsFileLinkCard: the link of the open document, as an extension of the CMS content editor (Edit > puzzle icon)."""
    LWC = os.path.join(ROOT, "force-app", "main", "default", "lwc")

    def read(self, bundle, name):
        with open(os.path.join(self.LWC, bundle, name), encoding="utf-8") as f:
            return f.read()

    def test_card_is_an_editor_extension_for_documents_only(self):
        meta = self.read("cmsFileLinkCard", "cmsFileLinkCard.js-meta.xml")
        self.assertIn("<isExposed>true</isExposed>", meta)
        self.assertIn("<target>lightning__CmsEditorExtension</target>", meta)
        self.assertIn('<targetConfig targets="lightning__CmsEditorExtension">', meta)
        self.assertIn("sfdc_cms__document", meta, "not offered on emails, images or landing pages")

    def test_card_reads_the_open_item_from_the_editor_and_one_document_from_apex(self):
        js = self.read("cmsFileLinkCard", "cmsFileLinkCard.js")
        self.assertIn("from 'experience/cmsEditorApi'", js)
        self.assertIn("getContext", js)
        self.assertIn("@salesforce/apex/CmsFileLinks.getDocument", js)

    def test_card_has_copy_and_open_and_the_states_without_a_link(self):
        html = self.read("cmsFileLinkCard", "cmsFileLinkCard.html")
        js = self.read("cmsFileLinkCard", "cmsFileLinkCard.js")
        self.assertIn("View file", html)
        self.assertIn('variant="brand"', html)
        self.assertIn("Copy direct link", js + html)
        self.assertIn("not published", js + html)
        self.assertIn("being published", js + html)

    def test_link_reading_lives_in_one_shared_module(self):
        resolver = self.read("cmsFileLinkResolver", "cmsFileLinkResolver.js")
        self.assertIn("export async function resolveLink", resolver)
        self.assertNotIn("from 'lwc'", resolver, "a plain module: no component, no platform imports")
        for bundle in ("cmsFileLinks", "cmsFileLinkCard"):
            js = self.read(bundle, bundle + ".js")
            self.assertIn("from 'c/cmsFileLinkResolver'", js, bundle)
            self.assertNotIn("fetch(", js, f"{bundle} must not read the delivery record itself")
            self.assertNotIn("sfdc_cms:media", js, bundle)
            self.assertNotIn("navigator.clipboard", js, bundle)


RESOLVER_CASES = """
import * as R from './resolver.mjs';
import { createRequire } from 'module';
const { resolveLink, resolveAll, directLink, fileSize, fileName, iconFor, opensInBrowser } = R;
const bookmark = createRequire(import.meta.url)(process.env.BOOKMARKLET);
const PUB = '2026-02-01T10:00:00.000Z';
const body = (published, url) => ({ publishedDate: published,
    contentBody: { 'sfdc_cms:media': { url, source: { type: 'file', size: 2048 } } } });
const fetcher = (answers, calls) => async (url) => {
    calls.push(url);
    const a = answers[Math.min(calls.length, answers.length) - 1];
    return { ok: a !== null, status: a === null ? 500 : 200, json: async () => a };
};
const doc = { id: 'X', title: 'T', publishedDate: PUB, jsonUrl: 'https://cdn.example.com/rec?a=1' };
const real = { id: 'X', contentKey: 'MCKEY123', publishedDate: PUB,
    jsonUrl: 'https://cdn.example.com/cms/delivery/v68.0/0ap000000000001AAA/contents/a0X000000000001AAA?oid=00D000000000001EAA&language=en_US' };
const out = {};
let calls = [];
out.fresh = await resolveLink(doc, fetcher([body(PUB, 'https://cdn.example.com/f/My%20File.pdf')], calls));
out.freshCalls = calls;
calls = [];
out.stale = await resolveLink(doc, fetcher([body('2026-01-01T10:00:00.000Z', 'https://cdn.example.com/f/old.pdf')], calls));
out.staleCalls = calls.length;
calls = [];
out.second = await resolveLink(doc, fetcher([body('2026-01-01T10:00:00.000Z', 'https://cdn.example.com/f/old.pdf'),
    body(PUB, 'https://cdn.example.com/f/new.pdf')], calls));
out.failed = await resolveLink(doc, fetcher([null], []));
out.sizes = [fileSize(733), fileSize(2048), fileSize(5 * 1048576), fileSize(undefined)];
out.name = fileName('https://cdn.example.com/a/b/My%20File.pdf');
out.opens = ['a.PDF', 'a.txt', 'a.wav', 'a.m4a', 'a.mp4', 'a.png', 'a.zip', 'a.docx', 'a.csv', 'a.bin'].map((f) => opensInBrowser(f));
out.opensByType = [opensInBrowser('Banner', 'PNG'), opensInBrowser('Thing', '')];
out.icons = [iconFor('a.PDF'), iconFor('a.docx'), iconFor('a.bin'), iconFor('Banner', 'PNG')];
out.direct = directLink(real);
out.directLater = directLink({ ...real, publishedDate: '2026-02-02T10:00:00.000Z' });
out.directNone = [directLink(doc), directLink({ ...real, contentKey: '' }), directLink({ ...real, publishedDate: null })];
out.realFresh = await resolveLink(real, fetcher([body(PUB, 'https://cdn.example.com/f/My%20File.pdf')], []));
out.realStale = await resolveLink(real, fetcher([body('2026-01-01T10:00:00.000Z', 'https://cdn.example.com/f/old.pdf')], []));
const image = { ...real, id: 'I', contentType: 'sfdc_cms__image' };
const imageBody = (url, source) => ({ publishedDate: PUB, contentBody: { 'sfdc_cms:media': { url, source } } });
const typed = (bodyAnswer, headOk, calls) => async (url, options) => {
    const head = !!options && options.method === 'HEAD';
    calls.push((head ? 'HEAD ' : 'GET ') + url);
    return head ? { ok: headOk, status: headOk ? 200 : 404 } : { ok: true, status: 200, json: async () => bodyAnswer };
};
const png = imageBody('https://cdn.example.com/f/h1/BannerImage', { type: 'file', size: 884, mimeType: 'image/png' });
calls = [];
out.image = await resolveLink(image, typed(png, true, calls));
out.imageCalls = calls;
out.imageNoPreview = await resolveLink(image, typed(png, false, []));
out.imageExternal = await resolveLink(image, typed(imageBody('https://img.example.com/pics/a.jpg',
    { type: 'url', url: 'https://img.example.com/pics/a.jpg' }), true, []));
calls = [];
await resolveLink({ ...real, contentType: 'sfdc_cms__document' }, typed(body(PUB, 'https://cdn.example.com/f/a.pdf'), true, calls));
out.documentCalls = calls.length;
let running = 0;
let peak = 0;
const slow = async () => {
    running += 1;
    peak = Math.max(peak, running);
    await new Promise((done) => setTimeout(done, 2));
    running -= 1;
    return { ok: true, status: 200, json: async () => body(PUB, 'https://cdn.example.com/f/a.pdf') };
};
const many = Array.from({ length: 300 }, (_, i) => ({ ...real, id: 'D' + i }));
const all = await resolveAll(many, { fetchFn: slow, limit: 8 });
out.pool = { count: all.length, peak, ordered: all.every((r, i) => r.id === 'D' + i), linked: all.every((r) => !!r.url) };
out.poolEmpty = (await resolveAll([], { fetchFn: slow })).length;

// --- audit 2026-12-21: unsafe addresses, timeouts, copy without throwing, one direct-link format ---
const answer = (bodyAnswer) => async () => ({ ok: true, status: 200, json: async () => bodyAnswer });
out.otherOrigin = await resolveLink(real, answer(body(PUB, 'https://evil.example.net/f/a.pdf')));
out.scriptUrl = await resolveLink(real, answer(body(PUB, 'javascript:alert(1)')));
out.externalScript = await resolveLink(image, answer(imageBody('javascript:alert(1)', { type: 'url', url: 'javascript:alert(1)' })));
out.externalData = await resolveLink(image, answer(imageBody('data:image/png;base64,AAAA', { type: 'url' })));
out.externalHttp = await resolveLink(image, answer(imageBody('http://img.example.com/a.jpg', { type: 'url' })));
const hang = (onHead) => (url, options) => {
    if (onHead && !(options && options.method === 'HEAD')) return answer(png)();
    return new Promise(() => {});
};
// the harness never hangs: a call that ignores the timeout comes back as { hung: true } after a second
const guard = (p) => Promise.race([p, new Promise((done) => setTimeout(() => done({ hung: true }), 1000))]);
let t0 = Date.now();
out.getTimeout = await guard(resolveLink(real, hang(false), { timeoutMs: 30 }));
out.getTimeoutMs = Date.now() - t0;
t0 = Date.now();
out.headTimeout = await guard(resolveLink(image, hang(true), { timeoutMs: 30 }));
out.headTimeoutMs = Date.now() - t0;
const withClipboard = async (clipboard) => {
    Object.defineProperty(globalThis, 'navigator', { value: clipboard === undefined ? {} : { clipboard }, configurable: true });
    try { return await R.copyText('x'); } catch (e) { return 'threw: ' + e.message; }
};
out.copy = {
    ok: await withClipboard({ writeText: async () => {} }),
    refused: await withClipboard({ writeText: async () => { throw new Error('Document is not focused'); } }),
    missing: await withClipboard(undefined),
};
out.ext = typeof R.extensionOf === 'function'
    ? [R.extensionOf('a.PDF'), R.extensionOf('Banner', 'PNG'), R.extensionOf('my.file.tar.gz'), R.extensionOf('', ''), R.extensionOf(null)]
    : 'missing';
const oid18 = '00Dxx0000001gPLEAY';
const contract = (oid, published) => {
    const d = { contentKey: 'MCKEY123', publishedDate: published,
        jsonUrl: `https://cdn.example.com/cms/delivery/v68.0/0apxx00000000AbAAA/contents/20Yxx0000000001EAA?oid=${oid}` };
    const fromBookmark = bookmark.downloadUrl({ cdnOrigin: 'https://cdn.example.com', contentKey: d.contentKey,
        channelId: '0apxx00000000AbAAA', orgId: oid, stamp: bookmark.publicationStamp(published, null) });
    return [directLink(d), fromBookmark];
};
out.contract = [contract(oid18, PUB), contract(oid18.slice(0, 15), PUB), contract(oid18, '2026-02-01T10:00:00.123Z')];
console.log(JSON.stringify(out));
process.exit(0);
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ResolverBehaviourTest(unittest.TestCase):
    """Runs the shared module in node with a fake fetch: fresh link, old version after a publish, failure."""

    @classmethod
    def setUpClass(cls):
        src = os.path.join(ROOT, "force-app", "main", "default", "lwc", "cmsFileLinkResolver", "cmsFileLinkResolver.js")
        bookmark = os.path.join(ROOT, "bookmarklet", "bookmarklet.js")
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(src, os.path.join(tmp, "resolver.mjs"))
            with open(os.path.join(tmp, "cases.mjs"), "w", encoding="utf-8") as f:
                f.write(RESOLVER_CASES)
            r = subprocess.run([shutil.which("node"), os.path.join(tmp, "cases.mjs")], capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, timeout=60, env={**os.environ, "BOOKMARKLET": bookmark})
        if r.returncode:
            raise AssertionError(r.stderr[-800:])
        cls.out = json.loads(r.stdout)

    def test_fresh_record_gives_the_link_file_name_and_size(self):
        fresh = self.out["fresh"]
        self.assertEqual(fresh["url"], "https://cdn.example.com/f/My%20File.pdf")
        self.assertEqual(fresh["file"], "My File.pdf")
        self.assertEqual(fresh["size"], "2.0 KB")
        self.assertFalse(fresh["pending"])
        self.assertEqual(fresh["title"], "T", "the document fields are kept")

    def test_publication_time_is_part_of_the_address(self):
        # the CDN caches an address for an hour, query string included
        self.assertEqual(len(self.out["freshCalls"]), 1)
        self.assertTrue(self.out["freshCalls"][0].startswith("https://cdn.example.com/rec?a=1&_=1769940000000"))

    def test_old_version_after_a_publish_gives_no_link(self):
        stale = self.out["stale"]
        self.assertTrue(stale["pending"])
        self.assertIsNone(stale.get("url"), "an old link must never be offered for copying")
        self.assertEqual(self.out["staleCalls"], 2, "one retry with a new address")

    def test_retry_that_returns_the_new_version_gives_its_link(self):
        self.assertEqual(self.out["second"]["url"], "https://cdn.example.com/f/new.pdf")
        self.assertFalse(self.out["second"]["pending"])

    def test_unreadable_record_is_marked_failed(self):
        self.assertTrue(self.out["failed"]["failed"])
        self.assertIsNone(self.out["failed"].get("url"))

    def test_direct_link_is_built_from_the_delivery_address_and_the_publication_time(self):
        # by content key on the CDN origin; channel Id in its 15-character form, org Id as given, v = publication ms
        self.assertEqual(self.out["direct"], "https://cdn.example.com/cms/delivery/media/MCKEY123"
                         "?channelId=0ap000000000001&oid=00D000000000001EAA&v=1769940000000")

    def test_direct_link_changes_with_every_publication_and_only_then(self):
        # the CDN keeps a media address for 30 days: a new publication needs a new address, the same one the same
        self.assertTrue(self.out["directLater"].endswith("&v=1770026400000"))
        self.assertNotEqual(self.out["direct"], self.out["directLater"])

    def test_no_direct_link_without_its_parts(self):
        self.assertEqual(self.out["directNone"], ["", "", ""])

    def test_resolved_document_carries_both_links_type_and_bytes(self):
        fresh = self.out["realFresh"]
        self.assertEqual(fresh["url"], "https://cdn.example.com/f/My%20File.pdf")
        self.assertEqual(fresh["directUrl"], self.out["direct"])
        self.assertEqual(fresh["type"], "PDF")
        self.assertEqual(fresh["bytes"], 2048)

    def test_old_version_after_a_publish_gives_no_direct_link_either(self):
        # asking the CDN for the new address too early would store the old file under it for 30 days
        self.assertTrue(self.out["realStale"]["pending"])
        self.assertFalse(self.out["realStale"].get("directUrl"))

    def test_image_gets_its_type_from_the_mime_type_and_a_checked_preview_link(self):
        image = self.out["image"]
        self.assertEqual(image["url"], "https://cdn.example.com/f/h1/BannerImage")
        self.assertEqual(image["file"], "BannerImage")
        self.assertEqual(image["type"], "PNG", "the file name of an image can come without an extension")
        self.assertEqual(image["directUrl"], self.out["direct"])
        self.assertEqual(len(self.out["imageCalls"]), 2)
        self.assertEqual(self.out["imageCalls"][1], "HEAD https://cdn.example.com/f/h1/BannerImage")

    def test_image_whose_preview_address_does_not_answer_keeps_only_the_direct_link(self):
        # seen in an org: the delivery record of an image names an address that answers 404
        image = self.out["imageNoPreview"]
        self.assertIsNone(image.get("url"))
        self.assertTrue(image["noPreview"])
        self.assertFalse(image["failed"])
        self.assertEqual(image["directUrl"], self.out["direct"])

    def test_image_by_external_url_has_no_file_of_its_own(self):
        image = self.out["imageExternal"]
        self.assertTrue(image["external"])
        self.assertEqual(image["url"], "https://img.example.com/pics/a.jpg", "preview opens the external address")
        self.assertIsNone(image.get("directUrl"), "nothing in the CMS to download")
        self.assertEqual(image["type"], "JPG")
        self.assertFalse(image["failed"])

    def test_document_preview_is_not_checked(self):
        self.assertEqual(self.out["documentCalls"], 1)

    def test_pool_reads_many_files_a_few_at_a_time_and_keeps_the_order(self):
        pool = self.out["pool"]
        self.assertEqual(pool["count"], 300)
        self.assertTrue(pool["ordered"] and pool["linked"])
        self.assertLessEqual(pool["peak"], 8)
        self.assertGreater(pool["peak"], 1)
        self.assertEqual(self.out["poolEmpty"], 0)

    def test_file_address_from_another_origin_is_refused(self):
        # the delivery record lives on the org's CDN: a file address elsewhere is never offered
        self.assertTrue(self.out["otherOrigin"]["failed"])
        self.assertIsNone(self.out["otherOrigin"].get("url"))
        self.assertIsNone(self.out["otherOrigin"].get("directUrl"))
        self.assertTrue(self.out["scriptUrl"]["failed"])
        self.assertIsNone(self.out["scriptUrl"].get("url"))

    def test_external_address_must_be_a_web_address(self):
        # an external image address is typed by an author: only http(s) is opened or copied
        for case in ("externalScript", "externalData"):
            self.assertTrue(self.out[case]["failed"], case)
            self.assertIsNone(self.out[case].get("url"), case)
        self.assertEqual(self.out["externalHttp"]["url"], "http://img.example.com/a.jpg")
        self.assertTrue(self.out["externalHttp"]["external"])

    def test_a_cdn_that_does_not_answer_gives_up_after_the_timeout(self):
        self.assertTrue(self.out["getTimeout"]["failed"])
        self.assertLess(self.out["getTimeoutMs"], 2000)
        self.assertTrue(self.out["headTimeout"]["noPreview"], "image preview check that hangs counts as no preview")
        self.assertFalse(self.out["headTimeout"]["failed"])
        self.assertTrue(self.out["headTimeout"]["directUrl"], "the direct link stays")
        self.assertLess(self.out["headTimeoutMs"], 2000)

    def test_copy_reports_false_instead_of_throwing(self):
        self.assertEqual(self.out["copy"], {"ok": True, "refused": False, "missing": False})

    def test_extension_of_a_file(self):
        self.assertEqual(self.out["ext"], ["pdf", "png", "gz", "", ""])

    def test_tab_and_bookmark_build_the_same_direct_link(self):
        for tab, bookmark in self.out["contract"]:
            self.assertTrue(tab)
            self.assertEqual(tab, bookmark)
        self.assertIn("oid=00Dxx0000001gPLEAY", self.out["contract"][1][0], "a 15-character org Id becomes 18")

    def test_helpers(self):
        self.assertEqual(self.out["sizes"], ["733 B", "2.0 KB", "5.0 MB", ""])
        self.assertEqual(self.out["name"], "My File.pdf")
        self.assertEqual(self.out["icons"], ["doctype:pdf", "doctype:word", "doctype:attachment", "doctype:image"])

    def test_view_is_offered_only_for_files_a_browser_shows(self):
        # a ZIP link downloads the file instead of showing it (seen in Chrome on dev1), so View file is off for it
        self.assertEqual(self.out["opens"], [True, True, True, True, True, True, False, False, False, False])
        self.assertEqual(self.out["opensByType"], [True, False])


FILELIST_CASES = """
import * as L from './fileList.mjs';
const out = {};
const PUB = '2026-02-01T10:00:00.000Z';
const base = { id: 'A', title: 'a', contentKey: 'MCKEYA', publishedDate: PUB, workspace: 'W1', contentType: 'sfdc_cms__document',
    file: 'a.pdf', type: 'PDF', url: 'https://cdn.example.com/f/a.pdf', directUrl: 'https://cdn.example.com/m/A', bytes: 10 };
const row = (over) => L.tableRow({ ...base, ...over });
const pick = (r) => ({ copyUrl: r.copyUrl || null, noDirect: r.noDirect, noOpen: r.noOpen, modal: r.modal, fileText: r.fileText });
out.pdf = pick(row({}));
out.zip = pick(row({ file: 'a.zip', type: 'ZIP', url: 'https://cdn.example.com/f/a.zip' }));
out.external = pick(row({ contentType: 'sfdc_cms__image', external: true, directUrl: undefined, url: 'http://img.example.com/a.jpg', file: 'a.jpg' }));
out.image = pick(row({ contentType: 'sfdc_cms__image', file: 'b.png', type: 'PNG' }));
out.imageNoPreview = pick(row({ contentType: 'sfdc_cms__image', url: undefined, noPreview: true }));
out.reading = pick(row({ reading: true, url: undefined, directUrl: undefined }));
out.pending = pick(row({ pending: true, url: undefined, directUrl: undefined }));
out.failed = pick(row({ failed: true, url: undefined, directUrl: undefined }));
const docs = [
    row({ id: '1', title: 'beta', bytes: 900, publishedDate: '2026-01-02T00:00:00Z', workspace: 'Wb', file: 'beta.pdf' }),
    row({ id: '2', title: 'Alpha', bytes: 10000, publishedDate: '2026-01-03T00:00:00Z', workspace: 'Wa', contentType: 'sfdc_cms__image', file: 'alpha.png' }),
    row({ id: '3', title: 'gamma', bytes: 50, publishedDate: '2026-01-01T00:00:00Z', workspace: '', file: 'g.pdf' }),
];
const ids = (rows) => rows.map((r) => r.id);
const state = (over) => ({ kind: 'all', workspace: 'all', query: '', sortedBy: 'publishedDate', sortDirection: 'desc', loading: false, reading: 0, ...over });
out.byDate = ids(L.buildView(docs, state({})).rows);
out.bySizeAsc = ids(L.buildView(docs, state({ sortedBy: 'size', sortDirection: 'asc' })).rows);
out.byTitleAsc = ids(L.buildView(docs, state({ sortedBy: 'cmsUrl', sortDirection: 'asc' })).rows);
out.images = ids(L.buildView(docs, state({ kind: 'sfdc_cms__image' })).rows);
out.workspace = ids(L.buildView(docs, state({ workspace: 'Wb' })).rows);
out.query = ids(L.buildView(docs, state({ query: '  ALPHA ' })).rows);
out.queryWorkspace = ids(L.buildView(docs, state({ query: 'wb' })).rows);
const counts = (over) => L.buildView(docs, state(over)).countText;
out.counts = [counts({}), counts({ kind: 'sfdc_cms__image' }), counts({ reading: 2 }), counts({ loading: true }),
    L.buildView(docs.slice(0, 1), state({})).countText];
out.empty = [L.buildView([], state({})).emptyText, L.buildView(docs, state({ query: 'zzz' })).emptyText,
    L.buildView(docs, state({})).emptyText || null, L.buildView([], state({ loading: true })).emptyText || null];
out.options = L.workspaceOptions(docs, 'all').map((o) => o.value);
out.optionsKeepChoice = L.workspaceOptions(docs, 'Gone').map((o) => o.value);
out.preview = L.previewAddress('MC/KEY 1');
const view = L.viewCache();
const first = view(docs, state({}));
out.cache = { same: view(docs, state({})) === first, newState: view(docs, state({ query: 'a' })) !== first,
    newDocs: view(docs.slice(), state({ query: 'a' })) !== view(docs, state({ query: 'a' })) };
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TabLogicTest(unittest.TestCase):
    """The File Links list logic (cmsFileLinks/fileList.js) run in node: what each row offers, filters, sort, counts."""

    @classmethod
    def setUpClass(cls):
        lwc = os.path.join(ROOT, "force-app", "main", "default", "lwc")
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(os.path.join(lwc, "cmsFileLinkResolver", "cmsFileLinkResolver.js"), os.path.join(tmp, "resolver.mjs"))
            with open(os.path.join(lwc, "cmsFileLinks", "fileList.js"), encoding="utf-8") as f:
                module = f.read().replace("from 'c/cmsFileLinkResolver'", "from './resolver.mjs'")
            with open(os.path.join(tmp, "fileList.mjs"), "w", encoding="utf-8") as f:
                f.write(module)
            with open(os.path.join(tmp, "cases.mjs"), "w", encoding="utf-8") as f:
                f.write(FILELIST_CASES)
            r = subprocess.run([shutil.which("node"), os.path.join(tmp, "cases.mjs")], capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, timeout=60)
        if r.returncode:
            raise AssertionError(r.stderr[-800:])
        cls.out = json.loads(r.stdout)

    def test_a_document_offers_view_and_copy(self):
        self.assertEqual(self.out["pdf"], {"copyUrl": "https://cdn.example.com/m/A", "noDirect": False, "noOpen": False,
                                           "modal": False, "fileText": "a.pdf"})

    def test_view_is_off_for_files_a_browser_downloads(self):
        # a ZIP link downloads the file instead of showing it (seen in Chrome on dev1)
        self.assertTrue(self.out["zip"]["noOpen"])
        self.assertFalse(self.out["zip"]["noDirect"])

    def test_an_external_image_copies_its_address_and_never_previews_in_the_page(self):
        # uat: 110 of 125 published images only point to an external address; that address is their public link.
        # It is opened in a new tab, never put into the page as a picture.
        ext = self.out["external"]
        self.assertEqual(ext["copyUrl"], "http://img.example.com/a.jpg")
        self.assertFalse(ext["noDirect"])
        self.assertFalse(ext["modal"])
        self.assertIn("external address", ext["fileText"])

    def test_a_cms_image_previews_in_the_modal_even_without_a_public_preview(self):
        self.assertTrue(self.out["image"]["modal"])
        self.assertTrue(self.out["imageNoPreview"]["modal"])
        self.assertFalse(self.out["imageNoPreview"]["noOpen"])

    def test_rows_without_a_link_say_why_and_offer_nothing(self):
        for case, word in (("reading", "Reading"), ("pending", "being published"), ("failed", "could not be read")):
            self.assertIn(word, self.out[case]["fileText"], case)
            self.assertTrue(self.out[case]["noDirect"], case)
            self.assertTrue(self.out[case]["noOpen"], case)
            self.assertFalse(self.out[case]["modal"], case)

    def test_sorting_by_date_size_and_title(self):
        self.assertEqual(self.out["byDate"], ["2", "1", "3"], "newest first by default")
        self.assertEqual(self.out["bySizeAsc"], ["3", "1", "2"], "size sorts by bytes, not by the text '9.8 KB'")
        self.assertEqual(self.out["byTitleAsc"], ["2", "1", "3"], "title ignores case")

    def test_filters_and_search(self):
        self.assertEqual(self.out["images"], ["2"])
        self.assertEqual(self.out["workspace"], ["1"])
        self.assertEqual(self.out["query"], ["2"], "search trims and ignores case")
        self.assertEqual(self.out["queryWorkspace"], ["1"], "search covers the workspace name")

    def test_counts(self):
        self.assertEqual(self.out["counts"], ["3 published files \u00b7 all workspaces", "1 of 3 published files",
                                              "3 published files \u00b7 all workspaces \u00b7 reading links, 2 to go",
                                              "Loading", "1 published file \u00b7 all workspaces"])

    def test_empty_texts(self):
        none_yet, no_match, has_rows, loading = self.out["empty"]
        self.assertIn("No published files", none_yet)
        self.assertIn("No file matches", no_match)
        self.assertIsNone(has_rows)
        self.assertIsNone(loading)

    def test_workspace_options_keep_the_chosen_one(self):
        self.assertEqual(self.out["options"], ["all", "Wa", "Wb"])
        self.assertEqual(self.out["optionsKeepChoice"], ["all", "Gone", "Wa", "Wb"])

    def test_view_is_computed_once_per_state(self):
        # the template reads rows, the empty text and the count: one filter and sort per change, not per getter
        self.assertEqual(self.out["cache"], {"same": True, "newState": True, "newDocs": True})

    def test_preview_address_encodes_the_content_key(self):
        self.assertEqual(self.out["preview"], "/cms/media/MC%2FKEY%201")


class ManifestTest(unittest.TestCase):
    """manifest/package.xml installs the whole feature: a deploy by it never misses a dependency."""
    LWC = os.path.join(ROOT, "force-app", "main", "default", "lwc")

    def members(self):
        path = os.path.join(ROOT, "manifest", "package.xml")
        self.assertTrue(os.path.exists(path), "manifest/package.xml is missing")
        with open(path, encoding="utf-8") as f:
            xml = f.read()
        out = {}
        for block in re.findall(r"<types>(.*?)</types>", xml, re.S):
            name = re.search(r"<name>([^<]+)</name>", block).group(1)
            out[name] = set(re.findall(r"<members>([^<]+)</members>", block))
        return out

    def test_every_dependency_of_the_tab_and_the_card_is_listed(self):
        members = self.members()
        bundles, classes, todo = set(), set(), ["cmsFileLinks", "cmsFileLinkCard"]
        while todo:
            bundle = todo.pop()
            if bundle in bundles:
                continue
            bundles.add(bundle)
            folder = os.path.join(self.LWC, bundle)
            for name in os.listdir(folder):
                if name.endswith(".js"):
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        js = f.read()
                    todo += re.findall(r"from 'c/(\w+)'", js)
                    classes |= set(re.findall(r"@salesforce/apex/(\w+)\.", js))
        self.assertEqual(members.get("LightningComponentBundle"), bundles)
        self.assertEqual(members.get("ApexClass"), classes | {c + "Test" for c in classes})
        self.assertEqual(members.get("CustomTab"), {TAB})
        self.assertEqual(members.get("PermissionSet"), {"CMS_File_Links"})
        self.assertEqual(set(members), {"LightningComponentBundle", "ApexClass", "CustomTab", "PermissionSet"})


if __name__ == "__main__":
    unittest.main()
