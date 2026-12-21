# Changelog

## 1.1.0 (2026-12-21)

- Install manifest lists every component (the image preview window was missing).
- Copy shows "copy by hand" when the browser refuses, instead of failing silently.
- Links from the CDN are accepted only from the org's CDN (or http(s) for external image addresses).
- CDN requests give up after 15 s; Apex errors reach the page as one plain message.
- Faster tab: one filter and sort per change, title links generated together, reading stops when the tab closes,
  Apex pages of 250.
- Bookmark: same direct link as the tab (18-character org Id), clear message when Salesforce changes the page,
  address 52 KB to 19 KB. Userscript, browser extension and the Copy link button removed.

## 1.0.0 (2026-12-17)

First public version.

- File Links tab: published CMS documents and images of every workspace, View file, Copy direct link, filters by
  kind and workspace, search, sorting, image preview window.
- Public Link card in the CMS editor of a document (optional).
- Browser bookmark 0.3.0: one click on a published document copies the direct link and shows a small panel with
  both links (Copy, Open). It opens no tab by itself.
