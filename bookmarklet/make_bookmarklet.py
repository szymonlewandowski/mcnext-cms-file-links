#!/usr/bin/env python3
"""Pack bookmarklet.js into a bookmarklet (one `javascript:` address) and write bookmarklet.html.

  python3 make_bookmarklet.py        # rewrites bookmarklet.html next to this file

Why: a bookmark needs no extension and no admin rights. The marketer drags the link from bookmarklet.html to the
bookmarks bar and clicks it on the page of a published CMS document: the direct download link of the file is copied
and a panel on the page shows both public links. Nothing stays on the page but that panel.
Run this again after every change of bookmarklet.js (test_bookmarklet.py fails when the page is stale).
"""
import html
import os
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>CMS Copy link bookmark</title>
<style>
body {{ font: 15px/1.5 system-ui, sans-serif; max-width: 40rem; margin: 3rem auto; padding: 0 1rem; color: #181818; }}
a.bm {{ display: inline-block; padding: .5rem 1rem; border: 1px solid #0176d3; border-radius: .25rem; color: #0176d3;
        text-decoration: none; font-weight: 600; cursor: grab; }}
li {{ margin: .4rem 0; }}
</style>
</head>
<body>
<h1>CMS Copy link</h1>
<ol>
<li>Show the bookmarks bar (Chrome, Edge: Ctrl/Cmd+Shift+B).</li>
<li>Drag this link to the bookmarks bar: <a class="bm" href="{href}">CMS Copy link</a></li>
<li>In Salesforce open a published document (Marketing app, Content, then the document) and click the bookmark.</li>
</ol>
<p>One click does two things:</p>
<ul>
<li>the <b>direct link</b> of the file is copied to the clipboard (a link that downloads the file);</li>
<li>a small panel at the top of the Salesforce page says "Direct link copied" and shows two links, each with its own
button: the <b>direct link</b> (<b>Copy</b>) and the <b>view link</b>, which shows the file in the browser
(<b>Open</b>).</li>
</ul>
<p>Nothing opens by itself. If the browser refuses the copy, the panel says so: click <b>Copy</b>.</p>
<p>On any other page (not a document, or a document that is not published) nothing is copied and the panel
says why. After you publish a new version of the file, click the bookmark again: both links change.</p>
<p>Nothing is installed in the browser or in Salesforce. To remove it, delete the bookmark.</p>
</body>
</html>
"""


# Characters a URL may carry as they are; everything else (space, tab, line break, %, #, quotes, non-ASCII) is
# percent-encoded. A browser drops raw tabs and line breaks from an address, so line breaks are always encoded.
SAFE = "!*'();/?:@&=+$,[]"


def compact(source):
    """The script without comment lines, comment blocks that start a line, blank lines and indentation.

    Safe because bookmarklet.js keeps every string on one line (test_bookmarklet.py checks it). Line breaks stay, so
    automatic semicolons and trailing comments behave as in the source.
    """
    out, in_block = [], False
    for line in source.splitlines():
        text = line.strip()
        if in_block:
            in_block = "*/" not in text
            continue
        if text.startswith("/*"):
            in_block = "*/" not in text
            continue
        if text and not text.startswith("//"):
            out.append(text)
    return "\n".join(out)


def bookmarklet(source):
    """The compacted script as one `javascript:` address, ending in `void 0;` so the page stays."""
    return "javascript:" + quote(compact(source) + "\nvoid 0;", safe=SAFE)


def page(source):
    return PAGE.format(href=html.escape(bookmarklet(source), quote=True))


def main():
    with open(os.path.join(HERE, "bookmarklet.js"), encoding="utf-8") as f:
        source = f.read()
    out = os.path.join(HERE, "bookmarklet.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(page(source))
    print(f"{out}: bookmarklet of {len(bookmarklet(source))} characters")
    # the same page for GitHub Pages (served from /docs): a README cannot hold a javascript: link
    docs = os.path.join(os.path.dirname(HERE), "docs")
    if os.path.isdir(docs):
        with open(os.path.join(docs, "index.html"), "w", encoding="utf-8") as f:
            f.write(page(source))


if __name__ == "__main__":
    main()
