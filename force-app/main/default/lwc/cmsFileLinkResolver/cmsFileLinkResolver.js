// Shared by cmsFileLinks (tab page) and cmsFileLinkCard (CMS editor extension): reads the
// public links of a published CMS file (document or image). Two links per file:
//   url       = preview link: the file itself on the CDN, opens in the browser tab; a new file version gets a new one
//   directUrl = direct link: by content key, the browser downloads the file; see directLink().
// A plain module without platform imports, so it also runs in node (tests/test_resolver.py).

const MEDIA = 'sfdc_cms:media';
const ICONS = { pdf: 'doctype:pdf', doc: 'doctype:word', docx: 'doctype:word', xls: 'doctype:excel', xlsx: 'doctype:excel',
    ppt: 'doctype:ppt', pptx: 'doctype:ppt', csv: 'doctype:csv', txt: 'doctype:txt', zip: 'doctype:zip',
    png: 'doctype:image', jpg: 'doctype:image', jpeg: 'doctype:image', gif: 'doctype:image', webp: 'doctype:image',
    svg: 'doctype:image', bmp: 'doctype:image' };
const IMAGE = 'sfdc_cms__image';
const POOL = 12;

export function fileSize(bytes) {
    if (bytes === undefined || bytes === null) return '';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1048576) return `${(bytes / 1024).toFixed(bytes < 10240 ? 1 : 0)} KB`;
    return `${(bytes / 1048576).toFixed(1)} MB`;
}

export function fileName(url) {
    try {
        return decodeURIComponent(new URL(url).pathname.split('/').pop());
    } catch (e) {
        return '';
    }
}

// File kinds a browser shows (or plays) in a tab; any other public link downloads the file (ZIP, Office, CSV).
const VIEWABLE = new Set(['pdf', 'txt', 'png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp', 'wav', 'mp3', 'm4a', 'ogg', 'mp4', 'webm']);

export function opensInBrowser(file, type) {
    const parts = (file || '').split('.');
    return VIEWABLE.has((parts.length > 1 ? parts.pop() : type || '').toLowerCase());
}

// type: the file type as resolveLink returns it (PDF, PNG); used when the file name has no extension
export function iconFor(file, type) {
    const parts = (file || '').split('.');
    const ext = (parts.length > 1 ? parts.pop() : type || '').toLowerCase();
    return ICONS[ext] || 'doctype:attachment';
}

// From the extension; an image can be stored without one (file name = title), then from the MIME type (image/png).
function fileType(file, mimeType) {
    const parts = (file || '').split('.');
    if (parts.length > 1) return parts.pop().toUpperCase();
    const sub = (mimeType || '').split('/')[1] || '';
    return sub.split(/[+;]/)[0].toUpperCase();
}

function publishedMs(doc) {
    return doc && doc.publishedDate ? new Date(doc.publishedDate).getTime() : 0;
}

// Direct (download) link of a published document, built from the address of its delivery record
// (<origin>/cms/delivery/v<N>/<channelId>/contents/<id>?oid=<orgId>) and its content key. The CDN keeps a media
// address for 30 days, query string included, so the bare address goes on serving the first file version; v = the
// publication time makes one address per publication. Returns '' when a part is missing.
export function directLink(doc) {
    const published = publishedMs(doc);
    if (!doc || !doc.contentKey || !doc.jsonUrl || !published) return '';
    try {
        const at = new URL(doc.jsonUrl);
        const channel = (at.pathname.match(/\/cms\/delivery\/v[\d.]+\/([A-Za-z0-9]{15,18})\/contents\//) || [])[1];
        const org = at.searchParams.get('oid');
        if (!channel || !org) return '';
        return `${at.origin}/cms/delivery/media/${encodeURIComponent(doc.contentKey)}?channelId=${channel.slice(0, 15)}&oid=${org}&v=${published}`;
    } catch (e) {
        return '';
    }
}

async function deliveryRecord(jsonUrl, stamp, fetchFn) {
    const res = await fetchFn(`${jsonUrl}${jsonUrl.includes('?') ? '&' : '?'}_=${stamp}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
}

function isOlder(body, published) {
    const seen = body && body.publishedDate ? new Date(body.publishedDate).getTime() : 0;
    return !!published && seen < published - 1000;
}

// doc: { contentKey, contentType, publishedDate, jsonUrl, ... } as CmsFileLinks returns it. Returns the doc plus url,
// directUrl, file, type, size, bytes, pending, failed, noPreview, external.
// The delivery record is public JSON on the CDN; it carries the file link Apex cannot read.
// The CDN keeps each address for an hour, query string included: the publication time in the address gives a
// fresh answer after every publish. Right after a publish the origin can still answer with the old version;
// such a document gets no link (an old link would be copied, and an early request for the new direct address would
// store the old file under it) and pending = true until a later call returns the new one.
// Images: the preview address in the record does not always answer (seen: 404 for images a wizard created), so it is
// checked with a HEAD request and dropped when it fails (noPreview); the direct link still works. An image that only
// points to an external address (source.type = url) has no file in the CMS: external = true, preview = that
// address, no direct link.
export async function resolveLink(doc, fetchFn) {
    const get = fetchFn || ((url, options) => fetch(url, options));
    const row = { ...doc, url: undefined, directUrl: undefined, file: '', type: '', size: '', bytes: undefined,
        pending: false, failed: false, noPreview: false, external: false };
    const published = publishedMs(doc);
    try {
        let body = await deliveryRecord(doc.jsonUrl, published, get);
        if (isOlder(body, published)) body = await deliveryRecord(doc.jsonUrl, `${published}-${Date.now()}`, get);
        if (isOlder(body, published)) {
            row.pending = true;
            return row;
        }
        const media = (body.contentBody || {})[MEDIA] || {};
        const source = media.source || {};
        if (!media.url) {
            row.failed = true;
            return row;
        }
        row.url = media.url;
        row.file = fileName(media.url);
        row.type = fileType(row.file, source.mimeType);
        row.bytes = source.size;
        row.size = fileSize(row.bytes);
        if (source.type === 'url') {
            row.external = true;
            return row;
        }
        row.directUrl = directLink(doc) || undefined;
        if (doc.contentType === IMAGE && !(await answers(media.url, get))) {
            row.url = undefined;
            row.noPreview = true;
        }
    } catch (e) {
        row.failed = true;
    }
    return row;
}

async function answers(url, get) {
    try {
        return !!(await get(url, { method: 'HEAD' })).ok;
    } catch (e) {
        return false;
    }
}

// resolveLink for a list, at most `limit` files in flight at a time (a few hundred files must not become one burst of
// requests). Results come back in the order of docs. options: { fetchFn, limit }.
export async function resolveAll(docs, options) {
    const { fetchFn, limit = POOL } = options || {};
    const rows = new Array(docs.length);
    let next = 0;
    const worker = async () => {
        while (next < docs.length) {
            const i = next;
            next += 1;
            // eslint-disable-next-line no-await-in-loop
            rows[i] = await resolveLink(docs[i], fetchFn);
        }
    };
    await Promise.all(Array.from({ length: Math.min(limit, docs.length) }, worker));
    return rows;
}

// Copies text to the clipboard; container is a node of the calling component (its template) for the fallback.
export async function copyText(text, container) {
    try {
        await navigator.clipboard.writeText(text);
        return true;
    } catch (e) {
        const area = document.createElement('textarea');
        area.value = text;
        area.style.position = 'fixed';
        area.style.opacity = '0';
        container.appendChild(area);
        area.select();
        let ok = false;
        try {
            ok = document.execCommand('copy');
        } catch (e2) {
            ok = false;
        }
        container.removeChild(area);
        return ok;
    }
}
