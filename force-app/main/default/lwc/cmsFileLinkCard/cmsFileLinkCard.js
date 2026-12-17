import { LightningElement, wire } from 'lwc';
import { getContext, getContent } from 'experience/cmsEditorApi';
import getDocument from '@salesforce/apex/CmsFileLinks.getDocument';
import { resolveLink, iconFor, copyText } from 'c/cmsFileLinkResolver';

// Extension of the CMS content editor (open a document, Edit, puzzle icon "Open extensions"): the public links of the
// document that is open (direct link to copy, preview to open; see c/cmsFileLinkResolver). The editor gives the item (getContext); the link comes from the published delivery record.
export default class CmsFileLinkCard extends LightningElement {
    itemId;
    contentKey;
    draftTitle;
    doc;
    state = 'loading'; // loading | ready | unpublished | pending | failed | error
    error;
    copied = false;
    manual = false;

    @wire(getContext, {})
    wiredContext({ data }) {
        if (!data) return;
        const changed = data.managedContentId !== this.itemId || data.contentKey !== this.contentKey;
        this.itemId = data.managedContentId;
        this.contentKey = data.contentKey;
        if (changed) this.load();
    }

    @wire(getContent, {})
    wiredContent({ data }) {
        if (data && data.title) this.draftTitle = data.title;
    }

    async load() {
        const key = this.itemId || this.contentKey;
        if (!key) return;
        this.state = 'loading';
        this.error = undefined;
        this.copied = false;
        this.manual = false;
        try {
            const found = await getDocument({ idOrKey: key });
            if (!found) {
                this.doc = undefined;
                this.state = 'unpublished';
                return;
            }
            this.doc = await resolveLink(found);
            this.state = this.doc.url ? 'ready' : this.doc.pending ? 'pending' : 'failed';
        } catch (e) {
            this.doc = undefined;
            this.error = (e && e.body && e.body.message) || (e && e.message) || 'The link could not be loaded.';
            this.state = 'error';
        }
    }

    get loading() {
        return this.state === 'loading';
    }

    get ready() {
        return this.state === 'ready';
    }

    get title() {
        return (this.doc && (this.doc.file || this.doc.title)) || this.draftTitle || 'Document';
    }

    get icon() {
        return iconFor(this.doc && this.doc.file);
    }

    get size() {
        return this.doc && this.doc.size;
    }

    get publishedDate() {
        return this.doc && this.doc.publishedDate;
    }

    get url() {
        return this.doc && this.doc.url;
    }

    get directUrl() {
        return this.doc && this.doc.directUrl;
    }

    get message() {
        switch (this.state) {
            case 'unpublished':
                return 'This document is not published, so it has no public link yet. Publish it, then refresh.';
            case 'pending':
                return 'A new version is being published. Refresh in a moment to get its link.';
            case 'failed':
                return 'The link could not be read. Refresh to try again.';
            case 'error':
                return this.error;
            default:
                return undefined;
        }
    }

    get messageIcon() {
        return this.state === 'error' || this.state === 'failed' ? 'utility:warning' : 'utility:info';
    }

    get copyLabel() {
        return this.copied ? 'Copied' : 'Copy direct link';
    }

    get copyIcon() {
        return this.copied ? 'utility:check' : 'utility:link';
    }

    async handleCopy() {
        if (!this.directUrl) return;
        this.copied = await copyText(this.directUrl, this.template);
        this.manual = !this.copied;
    }

    handleOpen() {
        if (this.url) window.open(this.url, '_blank', 'noopener');
    }

    handleSelect(event) {
        event.target.select();
    }
}
