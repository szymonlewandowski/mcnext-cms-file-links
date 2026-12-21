// List logic of the File Links tab: what each row offers, filters, sort, counts. A plain module (only the shared
// link module is imported), so it also runs in node (tests/test_resolver.py).
import { opensInBrowser } from 'c/cmsFileLinkResolver';

const IMAGE = 'sfdc_cms__image';
// what a column sorts by when it is not the text it shows
const SORT_KEYS = { size: 'bytes', publishedDate: 'publishedMs', cmsUrl: 'title' };

function fileText(r) {
    if (r.reading) return 'Reading the link…';
    if (r.pending) return 'New version is being published. Refresh in a moment.';
    if (r.failed) return 'The link could not be read. Refresh to try again.';
    if (r.external) return `${r.file} (external address)`;
    return r.file;
}

// One table row: the resolved file (see c/cmsFileLinkResolver) plus what its buttons do.
export function tableRow(r) {
    const settled = !r.reading && !r.pending && !r.failed;
    // an item that only points to an external address has no file in the CMS: that address is its public link
    const copyUrl = settled ? r.directUrl || (r.external ? r.url : undefined) : undefined;
    // a CMS image previews in a modal through the CMS's own address, also when its public preview link is dead;
    // an external address is never put into the page as a picture
    const modal = settled && r.contentType === IMAGE && !r.external && !!r.contentKey;
    return {
        ...r,
        workspace: r.workspace || '',
        fileText: fileText(r),
        publishedMs: r.publishedDate ? new Date(r.publishedDate).getTime() : 0,
        modal,
        // no View file for a kind the browser would download instead of showing (ZIP, Office, CSV)
        noOpen: !modal && (!settled || !r.url || (!r.external && !opensInBrowser(r.file, r.type))),
        copyUrl,
        noDirect: !copyUrl
    };
}

// Same-origin address the CMS itself previews an image with (logged-in workspace members only).
export function previewAddress(contentKey) {
    return `/cms/media/${encodeURIComponent(contentKey)}`;
}

function compareBy(sortedBy, sortDirection) {
    const key = SORT_KEYS[sortedBy] || sortedBy;
    const sign = sortDirection === 'asc' ? 1 : -1;
    return (a, b) => {
        const x = a[key] === undefined || a[key] === null ? '' : a[key];
        const y = b[key] === undefined || b[key] === null ? '' : b[key];
        if (typeof x === 'number' && typeof y === 'number') return sign * (x - y);
        return sign * String(x).localeCompare(String(y), undefined, { sensitivity: 'base' });
    };
}

// state: { kind, workspace, query, sortedBy, sortDirection, loading, reading }.
// Returns { rows, emptyText, countText }: everything the template shows about the list.
export function buildView(docs, state) {
    const q = (state.query || '').trim().toLowerCase();
    const rows = docs
        .filter((d) => state.kind === 'all' || d.contentType === state.kind)
        .filter((d) => state.workspace === 'all' || d.workspace === state.workspace)
        .filter((d) => !q || `${d.title} ${d.file} ${d.workspace}`.toLowerCase().includes(q))
        .sort(compareBy(state.sortedBy, state.sortDirection));
    let emptyText;
    if (!state.loading && !rows.length) {
        emptyText = docs.length
            ? 'No file matches the search or the filters.'
            : 'No published files yet. Upload a document or an image to the CMS and publish it; then refresh.';
    }
    let countText = 'Loading';
    if (!state.loading) {
        const noun = docs.length === 1 ? 'published file' : 'published files';
        countText = rows.length === docs.length ? `${docs.length} ${noun} · all workspaces` : `${rows.length} of ${docs.length} ${noun}`;
        if (state.reading) countText += ` · reading links, ${state.reading} to go`;
    }
    return { rows, emptyText, countText };
}

// buildView with a memory of the last call: the same docs and state give the same view without filtering and
// sorting again (the template reads several parts of it on every render).
export function viewCache() {
    let lastDocs;
    let lastKey;
    let last;
    return (docs, state) => {
        const key = JSON.stringify(state);
        if (docs !== lastDocs || key !== lastKey) {
            lastDocs = docs;
            lastKey = key;
            last = buildView(docs, state);
        }
        return last;
    };
}

// Workspaces of the listed files; the chosen one stays selectable even when a refresh no longer returns it.
export function workspaceOptions(docs, selected) {
    const names = new Set(docs.map((d) => d.workspace).filter(Boolean));
    if (selected !== 'all') names.add(selected);
    const sorted = [...names].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }));
    return [{ label: 'All Workspaces', value: 'all' }, ...sorted.map((n) => ({ label: n, value: n }))];
}
