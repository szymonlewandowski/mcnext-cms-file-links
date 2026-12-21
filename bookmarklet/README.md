# Public links of CMS documents: the bookmark

A marketer who uploads a PDF to the CMS of Marketing Cloud Next sees no public link to the file. This bookmark gives
both public links of a published document with one click:

- the **direct link** is copied to the clipboard (a link that downloads the file; paste it into an email, an SMS,
  a landing page);
- a small panel at the top of the Salesforce page says "Direct link copied" and shows two links, each on one line
  with its own button: the direct link (**Copy**) and the **view link**, which shows the file in the browser
  (**Open**).

Nothing opens by itself. Nothing is installed in the browser or in Salesforce, and the bookmark only reads.
In the org, the same links are on the File Links tab (`cmsFileLinks`) for every published file at once.

## Install

1. Open `bookmarklet.html` in the browser.
2. Show the bookmarks bar (Chrome, Edge: Ctrl/Cmd+Shift+B) and drag the **CMS Copy link** link onto it.

## Use

1. In the Marketing app open Content, then a document (a PDF, for example) that is published.
2. Click the bookmark.
3. The direct link is now in the clipboard and the panel shows both links. Paste the direct link where you need it;
   click **Open** to see the file the way customers will.

If the browser refuses the copy, the panel says "Direct link not copied": click **Copy** in the panel. On any other
page (not a CMS document, not a document, not published) nothing is copied and the panel says why.

## Good to know

- Both links point to the file version that is published now. After you publish a new version, click again and
  replace the link where you used it: a link copied earlier may keep serving the earlier file for up to 30 days (the
  CDN caches each link). Right after publishing, wait a few seconds before you click.
- Clicking twice without a new publication gives the same links.
- The links are public: anyone who has one can get the file without logging in.
- The bookmark reads the channel, the org and the CDN address from the page itself, so it works in any org without
  changes. It depends on how Salesforce builds this page and on its internal data calls: after a Salesforce release
  the panel may say "the bookmark needs an update"; nothing else breaks.
- It works only from the bookmarks bar (or the address bar). The Salesforce page's security policy blocks a
  `javascript:` link placed inside the page, so it cannot be put in a Salesforce page or in an email to click.
- To remove it, delete the bookmark.

## For maintainers

- `bookmarklet.js` is the source. `python3 make_bookmarklet.py` packs it into one `javascript:` address and rewrites
  `bookmarklet.html`; run it after every change (`test_bookmarklet.py` fails when the page is stale).
- The build drops comment lines and indentation and percent-encodes every character a URL may not carry as it is
  (line breaks included: a browser drops raw ones, and a line comment would then swallow the rest of the script). Keep
  every string on one line, no template literals (a test checks it).
- Offline tests: `python3 test_bookmarklet.py` (most need `node`). The click scenarios run the **built** address the
  way a browser does (line breaks dropped, percent-decoded, the window as the global) against a fake page.
- Direct link: `<cdn>/cms/delivery/media/<contentKey>?channelId=<15>&oid=<18>&v=<publishedDate in ms>`. The `v` stamp
  is required: without it the CDN keeps serving the first file version it cached. It comes from the publication,
  never from a random value, so one publication has one link. The File Links tab builds the same address
  (`cmsFileLinkResolver.directLink`); a test in `tests/test_resolver.py` keeps the two equal.
- The bookmark calls the read-only Aura actions `ManagedContentController.getManagedContent` and
  `getManagedContentVariant` through the page's `$A`, takes the channel of type `UserPermission` from `deliveryUrls`,
  and at click time reads `contentBody["sfdc_cms:media"].url` (the view link, accepted only on that channel's CDN
  origin), `contentKey` and `publishedDate` from the public delivery record (15 s time limit).
