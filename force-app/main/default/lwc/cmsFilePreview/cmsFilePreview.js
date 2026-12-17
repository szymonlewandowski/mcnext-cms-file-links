import { api } from 'lwc';
import LightningModal from 'lightning/modal';

// Quick view of a CMS image, the way the CMS shows it: the image centred in a footless modal.
// src is tried first, then fallback; when neither loads, a short text says why there is no picture.
// The page passes the public address of the file first and the same-origin /cms/media/<contentKey> address second:
// the second answers only for logged-in members of the workspace, the first for anyone when the CDN serves it.
export default class CmsFilePreview extends LightningModal {
    @api label;
    @api src;
    @api fallback;
    tried = 0;

    get current() {
        return [this.src, this.fallback].filter(Boolean)[this.tried];
    }

    get failed() {
        return !this.current;
    }

    handleError() {
        this.tried += 1;
    }
}
