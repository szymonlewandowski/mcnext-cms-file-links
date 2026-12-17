# Public links of CMS documents (browser side)

A marketer who uploads a PDF to the CMS of Marketing Cloud Next sees no public link to the file. This script gives
both public links of a published document with one click:

- the **direct link** is copied to the clipboard (a link that downloads the file; paste it into an email, an SMS,
  a landing page);
- a small panel at the top of the Salesforce page says "Direct link copied" and shows two links, each on one line
  with its own button: the direct link (**Copy**) and the **view link**, which shows the file in the browser
  (**Open**).

Nothing opens by itself.

It comes as a bookmark (nothing to install) or as a **Copy link** button to the left of **Edit**. Both do the same.
It runs only in your browser. Nothing is installed in Salesforce, and the script only reads.

## Install

Pick one of the three.

**A. Userscript manager (Chrome, Edge, Firefox)**

1. Install Tampermonkey or Violentmonkey from your browser's extension store.
2. Open the manager's dashboard, choose "Create a new script", replace the content with the content of
   `cms_links.user.js`, and save.
3. Chrome and Edge only: open `chrome://extensions`, switch on "Developer mode" (Tampermonkey needs it to run
   scripts; newer versions show "Allow user scripts" in the extension's details instead).
4. Reload the Salesforce tab.

**B. Unpacked Chrome / Edge extension (no userscript manager)**

1. Open `chrome://extensions` and switch on "Developer mode".
2. Click "Load unpacked" and choose the `extension/` folder.
3. Reload the Salesforce tab.

**C. Bookmark (nothing to install)**

1. Open `bookmarklet.html` in the browser and drag the **CMS Copy link** link to the bookmarks bar.
2. That is all: the bookmark adds no button. You click it on the page of a document, every time you need the links.

## Use

1. In the Marketing app open Content, then a document (a PDF, for example) that is published.
2. Click the bookmark (install C) or the **Copy link** button next to **Edit** (install A or B).
3. The direct link is now in the clipboard and the panel on the Salesforce page shows both links. Paste the direct
   link where you need it; click **Open** to see the file the way customers will.

If the browser refuses the copy, the panel says "Direct link not copied": click **Copy** in the panel.

What you see on other content:

- Bookmark: a short message says why nothing happened (not a CMS document page, not a document, not published).
  Nothing is copied or opened.
- Button: not shown on content that is not a document (email, image, form); greyed out on a document that was never
  published (hover it to read why).

## Good to know

- Both links point to the file version that is published now. After you publish a new version of the file, click
  again and replace the link where you used it: a link you copied earlier may keep serving the earlier file for up
  to 30 days (the CDN caches each link). Right after publishing, wait a few seconds before you click.
- Clicking twice without a new publication gives the same links.
- The links are public: anyone who has one can get the file without logging in.
- The script reads the channel, the org and the CDN address from the page itself, so it works in any org without
  changes. If the button does not appear in your org, an admin can fill `channelId` and `orgId` in the `CONFIG`
  block at the top of the script.
- The script depends on how Salesforce builds this page and on its internal data calls. After a Salesforce release
  the button may disappear, or the bookmark may say that the content is not a document, until the script is updated;
  nothing else breaks.
- Company-managed browsers may block userscript managers or unpacked extensions; ask IT in that case.

## Remove

- Userscript: delete (or switch off) the script in the Tampermonkey / Violentmonkey dashboard.
- Extension: remove it on `chrome://extensions`.
- Bookmark: delete the bookmark (no reload needed).

After removing the userscript or the extension reload the Salesforce tab. Nothing is left in Salesforce.

## For maintainers

- `cms_links.user.js` is the single source; `extension/cms_links.user.js` must be an identical copy
  (`cp cms_links.user.js extension/`), and the versions in the metadata block and `extension/manifest.json` must match.
- `bookmarklet.html` is built from it: run `python3 make_bookmarklet.py` after every change of the script. The
  bookmark is the script with `window.__cmsFileLinksOneShot = true;` in front: the script then runs its action once
  (`runOnce`) instead of adding the button (`start`).
- Offline tests (no org needed; most need `node`): `python3 test_userscript.py` and `python3 test_bookmarklet.py`
  (the second fails when `bookmarklet.html` is stale).
- Download link: `<cdn>/cms/delivery/media/<contentKey>?channelId=<15>&oid=<18>&v=<publishedDate in ms>`. The `v`
  stamp is required: without it the CDN keeps serving the first file version it cached. It comes from the
  publication, never from a random value, so one publication has one link.
- The action copies the direct link and shows the panel; it opens no tab by itself (a pop-up blocker would spoil
  it and the page would lose the focus the copy needs). A real bookmark click cannot be automated: the tests open
  the bookmark address like an address-bar navigation in headless Chromium.
- The script must run in the page's JavaScript world (`@grant none`, extension `"world": "MAIN"`): it calls the
  read-only Aura actions `ManagedContentController.getManagedContent` and `getManagedContentVariant` through the
  page's `$A`, takes the channel of type `UserPermission` from `deliveryUrls`, and at click time reads
  `contentBody["sfdc_cms:media"].url` (the preview link), `contentKey` and `publishedDate` from the public delivery
  record on the CDN.
- The button finds the header through `li[data-target-selection-name$=".EditAction"]` (name containing `ManagedContent`).
