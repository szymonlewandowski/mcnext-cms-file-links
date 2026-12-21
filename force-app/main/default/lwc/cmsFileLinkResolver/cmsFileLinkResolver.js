// Reads the public links of a published CMS file (document or image); shared by cmsFileLinks (File Links tab) and
// cmsFileLinkCard (CMS editor extension). Two links per file:
//   url       = preview link: the file itself on the CDN, opens in the browser tab; a new file version gets a new one
//   directUrl = direct link: by content key, the browser downloads the file (see directLink)
// A plain module without platform imports, so it also runs in node (tests/test_resolver.py).

const MEDIA = 'sfdc_cms:media';
const IMAGE = 'sfdc_cms__image';
const POOL = 12;
const TIMEOUT_MS = 15000;
const ICONS = { pdf: 'doctype:pdf', doc: 'doctype:word', docx: 'doctype:word', xls: 'doctype:excel', xlsx: 'doctype:excel',
    ppt: 'doctype:ppt', pptx: 'doctype:ppt', csv: 'doctype:csv', txt: 'doctype:txt', zip: 'doctype:zip',
    png: 'doctype:image', jpg: 'doctype:image', jpeg: 'doctype:image', gif: 'doctype:image', webp: 'doctype:image',
    svg: 'doctype:image', bmp: 'doctype:image' };
// File kinds a browser shows (or plays) in a tab; any other public link downloads the file (ZIP, Office, CSV).
const VIEWABLE = new Set(['pdf', 'txt', 'png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp', 'wav', 'mp3', 'm4a', 'ogg', 'mp4', 'webm']);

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

// Lower-case extension of a file name; type (PDF, PNG as resolveLink returns it) when the name has none.
export function extensionOf(file, type) {
    const parts = (file || '').split('.');
    return (parts.length > 1 ? parts.pop() : type || '').toLowerCase();
}

export function opensInBrowser(file, type) {
    return VIEWABLE.has(extensionOf(file, type));
}

export function iconFor(file, type) {
    return ICONS[extensionOf(file, type)] || 'doctype:attachment';
}

// From the extension; an image can be stored without one (file name = title), then from the MIME type (image/png).
function fileType(file, mimeType) {
    const ext = extensionOf(file);
    if (ext) return ext.toUpperCase();
    const sub = (mimeType || '').split('/')[1] || '';
    return sub.split(/[+;]/)[0].toUpperCase();
}

function publishedMs(doc) {
    return doc && doc.publishedDate ? new Date(doc.publishedDate).getTime() : 0;
}

function parse(url) {
    try {
        return new URL(url);
    } catch (e) {
        return null;
    }
}

// The address when it is safe to open, copy or show: a CMS file only on the origin of its delivery record (the
// org's CDN); an external address (typed by an author) only as http(s). Otherwise undefined.
function safeUrl(url, { external, origin }) {
    const at = parse(url);
    if (!at) return undefined;
    if (external) return at.protocol === 'https:' || at.protocol === 'http:' ? url : undefined;
    return at.protocol === 'https:' && at.origin === origin ? url : undefined;
}

// 18-character (case-insensitive) form of a Salesforce Id, as the bookmark writes the org Id into the direct link.
function to18(id) {
    if (!/^[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?$/.test(id || '')) return '';
    const base = id.slice(0, 15);
    const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ012345';
    let suffix = '';
    for (let block = 0; block < 3; block += 1) {
        let bits = 0;
        for (let i = 0; i < 5; i += 1) {
            const c = base.charAt(block * 5 + i);
            if (c >= 'A' && c <= 'Z') bits += 1 << i;
        }
        suffix += alphabet.charAt(bits);
    }
    return base + suffix;
}

// Direct (download) link of a published document, built from the address of its delivery record
// (<origin>/cms/delivery/v<N>/<channelId>/contents/<id>?oid=<orgId>) and its content key. The CDN keeps a media
// address for 30 days, query string included, so the bare address goes on serving the first file version; v = the
// publication time makes one address per publication. Returns '' when a part is missing.
// The bookmark (bookmarklet/bookmarklet.js, downloadUrl) builds the same address; a test keeps them equal.
export function directLink(doc) {
    const published = publishedMs(doc);
    if (!doc || !doc.contentKey || !doc.jsonUrl || !published) return '';
    const at = parse(doc.jsonUrl);
    if (!at) return '';
    const channel = (at.pathname.match(/\/cms\/delivery\/v[\d.]+\/([A-Za-z0-9]{15,18})\/contents\//) || [])[1];
    const org = to18(at.searchParams.get('oid'));
    if (!channel || !org) return '';
    return `${at.origin}/cms/delivery/media/${encodeURIComponent(doc.contentKey)}?channelId=${channel.slice(0, 15)}&oid=${org}&v=${published}`;
}

// fetch with a time limit: a CDN request that never answers must not hold a worker of the pool for ever.
async function fetchWithin(get, url, options, timeoutMs) {
    const controller = typeof AbortController === 'function' ? new AbortController() : undefined;
    let timer;
    const timeout = new Promise((resolve, reject) => {
        timer = setTimeout(() => {
            if (controller) controller.abort();
            reject(new Error('timed out'));
        }, timeoutMs);
    });
    try {
        return await Promise.race([get(url, { ...options, signal: controller && controller.signal }), timeout]);
    } finally {
        clearTimeout(timer);
    }
}

async function deliveryRecord(jsonUrl, stamp, get, timeoutMs) {
    const res = await fetchWithin(get, `${jsonUrl}${jsonUrl.includes('?') ? '&' : '?'}_=${stamp}`, {}, timeoutMs);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
}

async function answers(url, get, timeoutMs) {
    try {
        return !!(await fetchWithin(get, url, { method: 'HEAD' }, timeoutMs)).ok;
    } catch (e) {
        return false;
    }
}

function isOlder(body, published) {
    const seen = body && body.publishedDate ? new Date(body.publishedDate).getTime() : 0;
    return !!published && seen < published - 1000;
}

// doc: { contentKey, contentType, publishedDate, jsonUrl, ... } as CmsFileLinks returns it. Returns the doc plus url,
// directUrl, file, type, size, bytes, pending, failed, noPreview, external. options: { timeoutMs }.
// The delivery record is public JSON on the CDN; it carries the file link Apex cannot read.
// The CDN keeps each address for an hour, query string included: the publication time in the address gives a
// fresh answer after every publish. Right after a publish the origin can still answer with the old version;
// such a document gets no link (an old link would be copied, and an early request for the new direct address would
// store the old file under it) and pending = true until a later call returns the new one.
// Images: the preview address in the record does not always answer (seen: 404 for images a wizard created), so it is
// checked with a HEAD request and dropped when it fails (noPreview); the direct link still works. An image that only
// points to an external address (source.type = url) has no file in the CMS: external = true, preview = that
// address, no direct link.
export async function resolveLink(doc, fetchFn, options) {
    const get = fetchFn || ((url, init) => fetch(url, init));
    const timeoutMs = (options && options.timeoutMs) || TIMEOUT_MS;
    const row = { ...doc, url: undefined, directUrl: undefined, file: '', type: '', size: '', bytes: undefined,
        pending: false, failed: false, noPreview: false, external: false };
    const published = publishedMs(doc);
    try {
        let body = await deliveryRecord(doc.jsonUrl, published, get, timeoutMs);
        if (isOlder(body, published)) body = await deliveryRecord(doc.jsonUrl, `${published}-${Date.now()}`, get, timeoutMs);
        if (isOlder(body, published)) {
            row.pending = true;
            return row;
        }
        const media = (body.contentBody || {})[MEDIA] || {};
        const source = media.source || {};
        const external = source.type === 'url';
        const url = safeUrl(media.url, { external, origin: new URL(doc.jsonUrl).origin });
        if (!url) {
            row.failed = true;
            return row;
        }
        row.url = url;
        row.file = fileName(url);
        row.type = fileType(row.file, source.mimeType);
        row.bytes = source.size;
        row.size = fileSize(row.bytes);
        if (external) {
            row.external = true;
            return row;
        }
        row.directUrl = directLink(doc) || undefined;
        if (doc.contentType === IMAGE && !(await answers(url, get, timeoutMs))) {
            row.url = undefined;
            row.noPreview = true;
        }
    } catch (e) {
        row.failed = true;
    }
    return row;
}

// resolveLink for a list, at most `limit` files in flight at a time (a few hundred files must not become one burst of
// requests). Results come back in the order of docs. options: { fetchFn, limit, timeoutMs }.
export async function resolveAll(docs, options) {
    const { fetchFn, limit = POOL, timeoutMs } = options || {};
    const rows = new Array(docs.length);
    let next = 0;
    const worker = async () => {
        while (next < docs.length) {
            const i = next;
            next += 1;
            // eslint-disable-next-line no-await-in-loop
            rows[i] = await resolveLink(docs[i], fetchFn, { timeoutMs });
        }
    };
    await Promise.all(Array.from({ length: Math.min(limit, docs.length) }, worker));
    return rows;
}

// Copies text to the clipboard; false (never an exception) when the browser refuses, so the caller can offer the
// link to copy by hand. Called straight from a click, where Lightning grants the clipboard.
export async function copyText(text) {
    try {
        await navigator.clipboard.writeText(text);
        return true;
    } catch (e) {
        return false;
    }
}
