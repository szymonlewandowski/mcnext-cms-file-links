# CMS File Links for Marketing Cloud Next

Public links of the files you publish in the Salesforce CMS (PDFs, images, any document), one click away.

Background, tests and screenshots: [the article](https://szymonlewandowski.pl/blog/marketing-cloud-next/cms-file-links) and the [tool page with the bookmark](https://szymonlewandowski.pl/tools/mc-next-cms-file-links).

When you publish a PDF in the CMS of Marketing Cloud Next, the file gets a public address, but the document page
does not show it. This repo gives you two independent ways to get it:

| | **File Links tab** (in the org) | **Bookmark** (in the browser) |
| --- | --- | --- |
| What it is | A tab that lists every published document and image with **View file** and **Copy direct link** | A browser bookmark you click on the page of a published document: it copies the direct link and shows both links |
| Who installs it | A Salesforce admin, once | Each user, by dragging a link to the bookmarks bar |
| Changes in the org | 1 Apex class + test, 4 Lightning web components, 1 tab, 1 permission set | None |
| Depends on | Public Connect API and the public delivery record | Internal page calls of the CMS page: may stop working after a Salesforce release |
| Read more | This page | [bookmarklet/README.md](bookmarklet/README.md) |

![File Links tab](docs/img/file-links-page.png)

## What you get

- **One list for all workspaces.** Published documents and images, with title, workspace, file name, type, size
  and publication date. Filter by kind and workspace, search, sort.
- **Copy direct link.** A public link that downloads the file. It carries a version stamp, so it points to the
  file version that is published at the moment you copy it.
- **View file.** Opens the public link that shows the file in the browser (PDF, text, audio, video). Images open in
  a preview window. The button is off for kinds a browser downloads anyway (ZIP, Office files, CSV).
- **Title** takes you to the item in the CMS.
- **Public Link card (optional).** The same two links inside the CMS editor of a document:
  open a document, **Edit**, the puzzle icon, **Public Link**.

## Before you install

- You need Marketing Cloud Next (Marketing Cloud on Core) with the CMS, and at least one CMS channel of the type
  that publishes to the public CDN. In a standard setup that is the channel **Marketing Messages**. The list shows
  what is published to such channels; a workspace that does not publish there does not appear.
- Install in a sandbox first.
- You need the [Salesforce CLI](https://developer.salesforce.com/tools/salesforcecli) and an admin login.

## Install

```bash
git clone https://github.com/szymonlewandowski/mcnext-cms-file-links.git
cd mcnext-cms-file-links
sf org login web -a my-org                      # add -r https://test.salesforce.com for a sandbox

# 1. check without changing anything
sf project deploy start --manifest manifest/package.xml -o my-org \
  --test-level RunSpecifiedTests --tests CmsFileLinksTest --dry-run

# 2. install
sf project deploy start --manifest manifest/package.xml -o my-org \
  --test-level RunSpecifiedTests --tests CmsFileLinksTest

# 3. give yourself access
sf org assign permset -n CMS_File_Links -o my-org
```

`RunSpecifiedTests` runs only this repo's test class (5 tests, 100% coverage of the one class). Without it, a
production deploy runs every test in your org.
In a sandbox the deploy may report 0 tests run; run them yourself to see the result:
`sf apex run test -n CmsFileLinksTest -c -r human -o my-org`.

Then:

1. Assign the permission set **CMS File Links** to the marketers who should see the tab
   (Setup, Permission Sets, CMS File Links, Manage Assignments).
2. Open the App Launcher (the nine dots) and search **File Links**. To keep it in the navigation bar of the
   Marketing app, click the pencil at the right end of the bar, **Add More Items**, pick **File Links**.
   An admin can add it for everybody in Setup, App Manager.

## Remove

```bash
# unassign the permission set from every user first (Setup, Permission Sets, CMS File Links, Manage Assignments)
sf project deploy start --manifest manifest/empty-package.xml \
  --post-destructive-changes manifest/destructiveChanges.xml -o my-org
```

Nothing else is left in the org: the tool stores no data.

## The two links

| | View file | Copy direct link |
| --- | --- | --- |
| Address | `https://<domain>.cdn.salesforce-experience.com/_scs/cms/<org id>/<channel id>/<file hash>/<file name>` | `https://<domain>.cdn.salesforce-experience.com/cms/delivery/media/<content key>?channelId=…&oid=…&v=<published time>` |
| In the browser | Shows the file | Downloads the file |
| After you publish a new file version | The address changes (it contains a hash of the file). The old address keeps serving the old file | Copy it again: the new `v` stamp makes the CDN serve the new file |

Both links are public: anyone who has one can open the file without logging in. That is how the CMS publishes
files; this tool does not make anything public, it only shows addresses that already exist.

**After every new file version, copy the link again and replace it where you used it.** The CDN caches each
address for 30 days, so a link you copied earlier can keep serving the earlier file.

## What it does in your org (security notes)

- **Read-only.** No object, field or record is created or changed. No data leaves the org.
- **Apex:** one class, `CmsFileLinks`, `with sharing`. It calls `ConnectApi.ManagedContentDelivery` for the
  channels of type `UserPermission` and reads the workspace name of each item with one SOQL query on
  `ManagedContent`. No callouts, no remote site settings, no named credentials.
- **Browser:** the page reads the public delivery record of each file from your org's own CDN domain
  (`…cdn.salesforce-experience.com`), the same record anyone on the internet can read. No other host is contacted,
  no CSP or CORS setting is needed.
- **Permission set `CMS File Links`:** access to the Apex class and visibility of the tab. Nothing else.
- **Who sees what:** a user with the permission set sees the titles and public links of **all** files published to
  the public channels, also from workspaces they are not a member of. Those links are public anyway, but give the
  permission set only to people who may see the list. For workspaces the user is not a member of, the Workspace
  column is empty and the title link does not open the item.
- No org Id, domain or channel Id is stored in the code; everything is read at run time.

## Known limits

- Tested on sandboxes (Winter '27, API 65.0/68.0), in Chromium. **Not tested on a production org** (the code reads
  the CDN address from Salesforce, so the different domain should not matter) and not in Safari or Firefox.
- No Folder column: code running in the org has no way to read the folder of a CMS item.
- Items that only point to an external address (common for Commerce product images) are listed with
  "(external address)"; Copy copies that address.
- Up to 1,000 items per channel and type are listed. Tested with 125.
- Images made by Salesforce wizards and system templates may have no working "show in the browser" address; the
  preview window then uses the CMS's own address, which needs workspace access. The direct link works for all.
- The browser console can show failed `HEAD` requests for such images. They are harmless: it is how the page
  finds out that the address does not work.
- Unpublishing or deleting a file: not tested what happens to links already copied.

## Develop

```
force-app/main/default/
  classes/CmsFileLinks.cls            list of published files (typed fields only)
  classes/CmsFileLinksTest.cls
  lwc/cmsFileLinks/                   the tab page
  lwc/cmsFilePreview/                 image preview window
  lwc/cmsFileLinkResolver/            shared code: reads the public record, builds both links
  lwc/cmsFileLinkCard/                optional card in the CMS editor
  tabs/CMS_File_Links.tab-meta.xml
  permissionsets/CMS_File_Links.permissionset-meta.xml
bookmarklet/                          the browser bookmark (source, builder, tests, extension variant)
docs/index.html                       page with the draggable bookmark (GitHub Pages)
tests/test_resolver.py                offline tests of the shared link code (python3 + node)
manifest/                             package.xml, destructiveChanges.xml
```

Tests without an org:

```bash
python3 tests/test_resolver.py
python3 bookmarklet/test_userscript.py
python3 bookmarklet/test_bookmarklet.py
```

Apex tests in an org: `sf apex run test -n CmsFileLinksTest -c -r human -o my-org`.

Why the Apex class returns so little: the delivery API gives the file address inside `contentBody`, which Apex
receives as an opaque object it can neither read nor serialize. So Apex returns the typed fields (title, content
key, publication date, address of the public record) and the browser reads the file address from the public record.

## License

MIT, see [LICENSE](LICENSE). No warranty; not a Salesforce product. Found a security problem? Open a private
security advisory on GitHub instead of a public issue.
