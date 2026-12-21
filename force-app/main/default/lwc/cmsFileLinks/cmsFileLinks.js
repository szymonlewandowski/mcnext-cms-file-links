import { LightningElement } from 'lwc';
import { NavigationMixin } from 'lightning/navigation';
import { ShowToastEvent } from 'lightning/platformShowToastEvent';
import listDocuments from '@salesforce/apex/CmsFileLinks.listDocuments';
import { resolveAll, copyText } from 'c/cmsFileLinkResolver';
import CmsFilePreview from 'c/cmsFilePreview';
import { tableRow, previewAddress, viewCache, workspaceOptions } from './fileList';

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

// links are read in slices: the table shows at once and fills in slice by slice
const SLICE = 48;

export default class CmsFileLinks extends NavigationMixin(LightningElement) {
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
    viewOf = viewCache();

    connectedCallback() {
        this.load();
    }

    disconnectedCallback() {
        // a load still reading links stops at its next step
        this.run += 1;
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
        const urls = await Promise.all(docs.map((d) => this[NavigationMixin.GenerateUrl]({
            type: 'standard__recordPage',
            attributes: { recordId: d.id, objectApiName: 'ManagedContent', actionName: 'view' }
        })));
        return new Map(docs.map((d, i) => [d.id, urls[i]]));
    }

    get view() {
        return this.viewOf(this.docs, {
            kind: this.kind, workspace: this.workspace, query: this.query, sortedBy: this.sortedBy,
            sortDirection: this.sortDirection, loading: this.loading, reading: this.reading
        });
    }

    get rows() {
        return this.view.rows;
    }

    get hasRows() {
        return !this.loading && !this.error && this.view.rows.length > 0;
    }

    get emptyText() {
        return this.error ? undefined : this.view.emptyText;
    }

    get countText() {
        return this.view.countText;
    }

    get workspaces() {
        return workspaceOptions(this.docs, this.workspace);
    }

    handleQuery(event) {
        this.query = event.target.value || '';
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
                    const cms = previewAddress(row.contentKey);
                    // the public address first (works without workspace access), the CMS's own address second
                    await CmsFilePreview.open({ size: 'medium', label: row.title, src: row.url || cms, fallback: row.url ? cms : undefined });
                } else if (row.url) {
                    window.open(row.url, '_blank', 'noopener');
                }
                break;
            case 'copy':
                if (!row.copyUrl) break;
                if (await copyText(row.copyUrl)) {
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
