import { LightningElement } from 'lwc';
import { NavigationMixin } from 'lightning/navigation';
import { ShowToastEvent } from 'lightning/platformShowToastEvent';
import listDocuments from '@salesforce/apex/CmsFileLinks.listDocuments';
import { resolveAll, copyText, opensInBrowser } from 'c/cmsFileLinkResolver';
import CmsFilePreview from 'c/cmsFilePreview';

// Tab page "File Links": every published CMS document and image with its workspace and its two public links.
// Title = the item's page in the CMS; View file = the public link that shows the file, in a new browser tab; Copy direct link = the
// download link (see c/cmsFileLinkResolver for what the two links are).
const COLUMNS = [
    { label: 'Title', fieldName: 'cmsUrl', type: 'url', sortable: true,
        typeAttributes: { label: { fieldName: 'title' }, target: '_self', tooltip: { fieldName: 'title' } } },
    { label: 'Workspace', fieldName: 'workspace', sortable: true },
    { label: 'File name', fieldName: 'fileText', sortable: true },
    { label: 'Type', fieldName: 'type', sortable: true, initialWidth: 90 },
    { label: 'Size', fieldName: 'size', sortable: true, initialWidth: 100 },
    { label: 'Published', fieldName: 'publishedDate', type: 'date', sortable: true, initialWidth: 190,
        typeAttributes: { year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' } },
    { type: 'button', initialWidth: 150, hideDefaultActions: true,
        typeAttributes: { label: 'View file', name: 'open', variant: 'base', iconName: 'utility:new_window',
            title: 'Open the public link that shows the file in a new browser tab', disabled: { fieldName: 'noOpen' } } },
    { type: 'button', initialWidth: 180, hideDefaultActions: true,
        typeAttributes: { label: 'Copy direct link', name: 'copy', iconName: 'utility:link',
            title: 'Copy the public download link', disabled: { fieldName: 'noDirect' } } }
];
const KINDS = [
    { label: 'All Files', value: 'all' },
    { label: 'Documents', value: 'sfdc_cms__document' },
    { label: 'Images', value: 'sfdc_cms__image' }
];
// what a column sorts by when it is not the text it shows
const SORT_KEYS = { size: 'bytes', publishedDate: 'publishedMs', cmsUrl: 'title' };
const IMAGE = 'sfdc_cms__image';
// links are read in slices: the table shows at once and fills in slice by slice
const SLICE = 48;

function fileText(r) {
    if (r.reading) return 'Reading the link…';
    if (r.pending) return 'New version is being published. Refresh in a moment.';
    if (r.failed) return 'The link could not be read. Refresh to try again.';
    if (r.external) return `${r.file} (external address)`;
    return r.file;
}

function tableRow(r) {
    // an item that only points to an external address has no file in the CMS: that address is its public link
    const copyUrl = r.directUrl || (r.external ? r.url : undefined);
    const modal = r.contentType === IMAGE && !r.external && !!r.contentKey && !r.reading && !r.pending && !r.failed;
    return {
        ...r,
        workspace: r.workspace || '',
        fileText: fileText(r),
        publishedMs: r.publishedDate ? new Date(r.publishedDate).getTime() : 0,
        // an image previews in a modal through the CMS's own address, also when its public preview link is dead
        modal,
        // no View file for a kind the browser would download instead of showing (ZIP, Office, CSV)
        noOpen: !modal && (!r.url || (!r.external && !opensInBrowser(r.file, r.type))),
        copyUrl,
        noDirect: !copyUrl
    };
}

export default class CmsFileLinksPage extends NavigationMixin(LightningElement) {
    columns = COLUMNS;
    kinds = KINDS;
    kind = 'all';
    workspace = 'all';
    docs = [];
    query = '';
    loading = true;
    reading = 0;
    error;
    sortedBy = 'publishedDate';
    sortDirection = 'desc';
    run = 0;

    connectedCallback() {
        this.load();
    }

    async load() {
        const run = (this.run += 1);
        this.loading = true;
        this.error = undefined;
        try {
            const docs = await listDocuments();
            if (run !== this.run) return;
            const urls = await this.cmsUrls(docs);
            if (run !== this.run) return;
            this.docs = docs.map((d) => tableRow({ ...d, cmsUrl: urls.get(d.id), file: '', reading: true }));
            this.reading = docs.length;
            this.loading = false;
            for (let from = 0; from < docs.length; from += SLICE) {
                // eslint-disable-next-line no-await-in-loop
                const rows = await resolveAll(docs.slice(from, from + SLICE));
                if (run !== this.run) return;
                const done = new Map(rows.map((r) => [r.id, tableRow({ ...r, cmsUrl: urls.get(r.id) })]));
                this.docs = this.docs.map((d) => done.get(d.id) || d);
                this.reading = Math.max(0, docs.length - from - SLICE);
            }
        } catch (e) {
            if (run !== this.run) return;
            this.docs = [];
            this.error = (e && e.body && e.body.message) || (e && e.message) || 'The file list could not be loaded.';
        }
        this.reading = 0;
        this.loading = false;
    }

    // address of each item's page in the CMS, from the navigation service (no path is built by hand)
    async cmsUrls(docs) {
        const urls = new Map();
        for (const d of docs) {
            // eslint-disable-next-line no-await-in-loop
            urls.set(d.id, await this[NavigationMixin.GenerateUrl]({
                type: 'standard__recordPage',
                attributes: { recordId: d.id, objectApiName: 'ManagedContent', actionName: 'view' }
            }));
        }
        return urls;
    }

    get rows() {
        const q = this.query.trim().toLowerCase();
        const key = SORT_KEYS[this.sortedBy] || this.sortedBy;
        const sign = this.sortDirection === 'asc' ? 1 : -1;
        return this.docs
            .filter((d) => this.kind === 'all' || d.contentType === this.kind)
            .filter((d) => this.workspace === 'all' || d.workspace === this.workspace)
            .filter((d) => !q || `${d.title} ${d.file} ${d.workspace}`.toLowerCase().includes(q))
            .sort((a, b) => {
                const x = a[key] === undefined || a[key] === null ? '' : a[key];
                const y = b[key] === undefined || b[key] === null ? '' : b[key];
                if (typeof x === 'number' && typeof y === 'number') return sign * (x - y);
                return sign * String(x).localeCompare(String(y), undefined, { sensitivity: 'base' });
            });
    }

    get hasRows() {
        return !this.loading && !this.error && this.rows.length > 0;
    }

    get emptyText() {
        if (this.loading || this.error || this.rows.length) return undefined;
        return this.docs.length
            ? 'No file matches the search or the filters.'
            : 'No published files yet. Upload a document or an image to the CMS and publish it; then refresh.';
    }

    get countText() {
        if (this.loading) return 'Loading';
        const all = this.docs.length;
        const shown = this.rows.length;
        const noun = all === 1 ? 'published file' : 'published files';
        const count = shown === all ? `${all} ${noun} · all workspaces` : `${shown} of ${all} ${noun}`;
        return this.reading ? `${count} · reading links, ${this.reading} to go` : count;
    }

    handleQuery(event) {
        this.query = event.target.value || '';
    }

    // workspaces of the listed files; the chosen one stays selectable even when a refresh no longer returns it
    get workspaces() {
        const names = new Set(this.docs.map((d) => d.workspace).filter(Boolean));
        if (this.workspace !== 'all') names.add(this.workspace);
        const sorted = [...names].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }));
        return [{ label: 'All Workspaces', value: 'all' }, ...sorted.map((n) => ({ label: n, value: n }))];
    }

    handleWorkspace(event) {
        this.workspace = event.detail.value;
    }

    handleKind(event) {
        this.kind = event.detail.value;
    }

    handleSort(event) {
        this.sortedBy = event.detail.fieldName;
        this.sortDirection = event.detail.sortDirection;
    }

    async handleRowAction(event) {
        const row = event.detail.row;
        switch (event.detail.action.name) {
            case 'open':
                if (row.modal) {
                    const cms = `/cms/media/${row.contentKey}`;
                    // the public address first (works without workspace access), the CMS's own address second
                    await CmsFilePreview.open({ size: 'medium', label: row.title, src: row.url || cms, fallback: row.url ? cms : undefined });
                } else if (row.url) {
                    window.open(row.url, '_blank', 'noopener');
                }
                break;
            case 'copy':
                if (!row.copyUrl) break;
                if (await copyText(row.copyUrl, this.template)) {
                    this.dispatchEvent(new ShowToastEvent({ title: row.directUrl ? 'Direct link copied' : 'External link copied',
                        message: row.file || row.title, variant: 'success' }));
                } else {
                    this.dispatchEvent(new ShowToastEvent({ title: 'Copy the direct link by hand', message: row.copyUrl, variant: 'warning', mode: 'sticky' }));
                }
                break;
            default:
        }
    }
}
