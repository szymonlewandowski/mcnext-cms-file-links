"""Offline tests of the shared link code (needs node; skipped without it).

Run: python3 tests/test_resolver.py
The module force-app/main/default/lwc/cmsFileLinkResolver has no platform imports, so node can run it with a fake
fetch: fresh link, old delivery record after a publish, failures, file sizes and names, direct link stamps.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RESOLVER_CASES = """
import { resolveLink, resolveAll, directLink, fileSize, fileName, iconFor, opensInBrowser } from './resolver.mjs';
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
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ResolverBehaviourTest(unittest.TestCase):
    """Runs the shared module in node with a fake fetch: fresh link, old version after a publish, failure."""

    @classmethod
    def setUpClass(cls):
        src = os.path.join(ROOT, "force-app", "main", "default", "lwc", "cmsFileLinkResolver", "cmsFileLinkResolver.js")
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(src, os.path.join(tmp, "resolver.mjs"))
            with open(os.path.join(tmp, "cases.mjs"), "w", encoding="utf-8") as f:
                f.write(RESOLVER_CASES)
            r = subprocess.run([shutil.which("node"), os.path.join(tmp, "cases.mjs")], capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, timeout=60)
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

    def test_helpers(self):
        self.assertEqual(self.out["sizes"], ["733 B", "2.0 KB", "5.0 MB", ""])
        self.assertEqual(self.out["name"], "My File.pdf")
        self.assertEqual(self.out["icons"], ["doctype:pdf", "doctype:word", "doctype:attachment", "doctype:image"])

    def test_view_is_offered_only_for_files_a_browser_shows(self):
        # a ZIP link downloads the file instead of showing it (seen in Chrome on dev1), so View file is off for it
        self.assertEqual(self.out["opens"], [True, True, True, True, True, True, False, False, False, False])
        self.assertEqual(self.out["opensByType"], [True, False])

    def test_tab_copies_the_external_address_of_an_item_without_a_file(self):
        # uat: 110 of 125 published images only point to an external address; that address is their public link
        js = open(os.path.join(ROOT, "force-app", "main", "default", "lwc", "cmsFileLinks", "cmsFileLinks.js"), encoding="utf-8").read()
        self.assertRegex(js, r"copyUrl\s*[:=]\s*r\.directUrl\s*\|\|\s*\(r\.external\s*\?\s*r\.url")
        self.assertIn("noDirect: !copyUrl", js)
        self.assertIn("External link copied", js)

    def test_tab_turns_view_off_for_files_a_browser_downloads(self):
        js = open(os.path.join(ROOT, "force-app", "main", "default", "lwc", "cmsFileLinks", "cmsFileLinks.js"), encoding="utf-8").read()
        self.assertIn("opensInBrowser", js)



if __name__ == "__main__":
    unittest.main()
