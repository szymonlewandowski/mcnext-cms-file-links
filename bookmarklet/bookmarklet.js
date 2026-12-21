/*
 * CMS document: copy the public link (Marketing Cloud Next). Source of the bookmark; make_bookmarklet.py packs it
 * into one javascript: address. Nothing is deployed to Salesforce and nothing is written to the org.
 *
 * A click on the bookmark, on the page of a published CMS document (/lightning/r/ManagedContent/<id>/view):
 *  1. asks Lightning, through the page's own Aura client ($A), for the two read-only records the page loads itself:
 *     the content item and its variant. The variant lists the delivery channels of the item: channel Id, org Id and
 *     CDN host come from there, so no org-specific value is stored in this file;
 *  2. reads the public delivery record of the document from the CDN (JSON, no login): the preview link (the file on
 *     the CDN, shown in the browser tab; it changes with every published file version), and builds the direct link
 *     (same file, answered as an attachment) with a stamp of the publication (&v=<published date in ms>): without it
 *     the CDN keeps serving the first file version it cached;
 *  3. copies the direct link and shows a panel with both links, each with its own button (Copy, Open). It opens no
 *     tab by itself: a pop-up blocker would spoil it, and the page would lose the focus the copy needs.
 *
 * Loaded by node (module.exports), the file only exports its helpers: the offline tests run them.
 * Keep every string on one line: the build strips indentation and comment lines.
 */
(function () {
  'use strict';

  const DOCUMENT_TYPE = 'sfdc_cms__document';
  // The channel type whose links are public on the CDN (the channel marketing workspaces publish to).
  const PUBLIC_CHANNEL = 'UserPermission';
  // Used only when the version cannot be read from the page's own data.
  const API_VERSION = 'v68.0';
  const TIMEOUT_MS = 15000;
  const PANEL = 'data-cms-file-links-panel';
  const MARK = 'data-cms-file-links';
  const ID_RE = /^[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?$/;

  // ---------- pure helpers (also run by the offline tests in node) ----------

  /** ManagedContent Id of a record view page, or null for any other page. */
  function recordIdFromPath(pathname) {
    const m = /^\/lightning\/r\/ManagedContent\/([A-Za-z0-9]+)\/view\/?$/.exec(String(pathname || ''));
    return m && ID_RE.test(m[1]) ? m[1] : null;
  }

  function to15(id) {
    return typeof id === 'string' && ID_RE.test(id) ? id.slice(0, 15) : null;
  }

  /** 18-character (case-insensitive) form of a Salesforce Id. */
  function to18(id) {
    const base = to15(id);
    if (!base) { return null; }
    const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ012345';
    let suffix = '';
    for (let block = 0; block < 3; block++) {
      let bits = 0;
      for (let i = 0; i < 5; i++) {
        const c = base.charAt(block * 5 + i);
        if (c >= 'A' && c <= 'Z') { bits += 1 << i; }
      }
      suffix += alphabet.charAt(bits);
    }
    return base + suffix;
  }

  function parseHttpsUrl(text) {
    try {
      const u = new URL(String(text));
      return u.protocol === 'https:' ? u : null;
    } catch (e) {
      return null;
    }
  }

  /** The public CDN channel of a content item from the variant's deliveryUrls: {channelId, orgId, cdnOrigin}, or null. */
  function pickChannel(deliveryUrls) {
    for (const d of Array.isArray(deliveryUrls) ? deliveryUrls : []) {
      if (!d || d.channelType !== PUBLIC_CHANNEL || !to15(d.channelId)) { continue; }
      const u = parseHttpsUrl(d.url);
      const orgId = u && u.searchParams.get('oid');
      if (!to15(orgId)) { continue; }
      return { channelId: d.channelId, orgId: orgId, cdnOrigin: u.origin };
    }
    return null;
  }

  /** API version used by the page's own records ("v68.0"), or the fallback. */
  function apiVersionOf(record) {
    let text = '';
    try { text = JSON.stringify(record) || ''; } catch (e) { /* keep the fallback */ }
    const m = /\/services\/data\/(v\d+\.\d+)\//.exec(text);
    return m ? m[1] : API_VERSION;
  }

  /** What a content record allows: not a document, no link yet (with the reason) or ready (with what the click needs). */
  function describeVariant(variant) {
    const type = variant && variant.contentType && variant.contentType.fullyQualifiedName;
    if (!variant || type !== DOCUMENT_TYPE || !to15(variant.managedContentId)) {
      return { state: 'hidden', reason: 'This content is not a document.' };
    }
    if (variant.isPublished === false) {
      return { state: 'disabled', reason: 'Publish the document to get a public link.' };
    }
    const channel = pickChannel(variant.deliveryUrls);
    if (!channel) {
      return { state: 'disabled', reason: 'No public (CDN) channel found for this document.' };
    }
    return {
      state: 'ready',
      channel: channel,
      contentId: variant.managedContentId,
      contentKey: variant.contentKey || null,
      apiVersion: apiVersionOf(variant),
      language: /^[a-z]{2}(_[A-Z]{2})?$/.test(variant.language || '') ? variant.language : null,
    };
  }

  /** Address of the public delivery record (JSON). cacheBust makes the CDN read a fresh copy. */
  function deliveryJsonUrl(p) {
    let url = p.cdnOrigin + '/cms/delivery/' + p.apiVersion + '/' + (to18(p.channelId) || p.channelId) +
      '/contents/' + p.contentId + '?oid=' + encodeURIComponent(p.orgId);
    if (p.language) { url += '&language=' + encodeURIComponent(p.language); }
    return url + '&_cb=' + encodeURIComponent(String(p.cacheBust));
  }

  /** {url, title, publishedDate} from a delivery record, or null when it holds no absolute https file link. */
  function linkFromDelivery(body) {
    const media = body && body.contentBody && body.contentBody['sfdc_cms:media'];
    const u = media && typeof media.url === 'string' ? parseHttpsUrl(media.url) : null;
    if (!u) { return null; }
    return { url: media.url, title: body.title || null, publishedDate: body.publishedDate || null };
  }

  /**
   * Stamp of a publication for the direct link: the published date in milliseconds, or the file hash of the
   * preview link when there is no date. The same publication always gives the same stamp (never a random value),
   * so the CDN caches one copy per publication.
   */
  function publicationStamp(publishedDate, previewUrl) {
    const ms = typeof publishedDate === 'string' ? Date.parse(publishedDate) : NaN;
    if (!isNaN(ms)) { return String(ms); }
    const m = /\/([0-9a-f]{32})\//.exec(String(previewUrl || ''));
    return m ? m[1] : null;
  }

  /** Direct (download) link of a published file, or null when a part is missing. */
  function downloadUrl(p) {
    const channel = to15(p && p.channelId);
    const org = to18(p && p.orgId);
    if (!p || !p.cdnOrigin || !channel || !org || !p.stamp || !/^[A-Za-z0-9]+$/.test(p.contentKey || '')) { return null; }
    return p.cdnOrigin + '/cms/delivery/media/' + p.contentKey + '?channelId=' + channel + '&oid=' + org +
      '&v=' + encodeURIComponent(String(p.stamp));
  }

  /**
   * Both public links of a delivery record: {previewUrl, downloadUrl, title, publishedDate}, or null. The file must
   * live on the channel's own CDN origin: an address anywhere else is never offered.
   */
  function linksFromDelivery(body, channel, fallbackKey) {
    const link = linkFromDelivery(body);
    if (!link || !channel || new URL(link.url).origin !== channel.cdnOrigin) { return null; }
    const download = downloadUrl({
      cdnOrigin: channel.cdnOrigin, contentKey: body.contentKey || fallbackKey, channelId: channel.channelId,
      orgId: channel.orgId, stamp: publicationStamp(link.publishedDate, link.url),
    });
    if (!download) { return null; }
    return { previewUrl: link.url, downloadUrl: download, title: link.title, publishedDate: link.publishedDate };
  }

  // ---------- browser part ----------

  /** Reading the page's records, the action and the panel, bound to one window. */
  function runtime(win) {
    const doc = win.document;

    /** Runs a read-only action of the standard CMS controller through the page's Aura client. */
    function auraAction(name, params) {
      return new Promise(function (resolve, reject) {
        const $A = win.$A;
        const action = $A.get('c.aura://ManagedContentController.' + name);
        if (!action) { reject(new Error('Unknown Aura action ' + name)); return; }
        const timer = win.setTimeout(function () { reject(new Error(name + ' timed out')); }, TIMEOUT_MS);
        action.setParams(params);
        action.setCallback(null, function (response) {
          win.clearTimeout(timer);
          if (response.getState() === 'SUCCESS') { resolve(response.getReturnValue()); return; }
          const errors = response.getError ? response.getError() : null;
          reject(new Error((errors && errors[0] && errors[0].message) || name + ' failed'));
        });
        $A.getCallback(function () { $A.enqueueAction(action); })();
      });
    }

    function hasAura() {
      const $A = win.$A;
      return !!($A && typeof $A.get === 'function' && typeof $A.enqueueAction === 'function');
    }

    /** The public delivery record (JSON), null when there is none; gives up after TIMEOUT_MS. */
    function fetchDelivery(info) {
      const url = deliveryJsonUrl({
        cdnOrigin: info.channel.cdnOrigin, apiVersion: info.apiVersion, channelId: info.channel.channelId,
        contentId: info.contentId, orgId: info.channel.orgId, language: info.language, cacheBust: Date.now(),
      });
      const controller = win.AbortController ? new win.AbortController() : null;
      return new Promise(function (resolve, reject) {
        const timer = win.setTimeout(function () {
          if (controller) { controller.abort(); }
          reject(new Error('the CDN did not answer in time, try again in a moment'));
        }, TIMEOUT_MS);
        win.fetch(url, { cache: 'no-store', signal: controller ? controller.signal : undefined }).then(function (resp) {
          if (resp.status === 404) { return null; }
          if (!resp.ok) { throw new Error('the CDN answered HTTP ' + resp.status); }
          return resp.json();
        }).then(function (body) {
          win.clearTimeout(timer);
          resolve(body);
        }, function (err) {
          win.clearTimeout(timer);
          reject(err);
        });
      });
    }

    /** Decides what a record Id allows (see describeVariant). */
    function resolve(id) {
      if (!hasAura()) {
        // The bookmark reads the page through Lightning's internal Aura client; a Salesforce release can remove it.
        return Promise.resolve({
          state: 'hidden',
          reason: 'This page no longer offers the data the bookmark reads (Salesforce changed it): the bookmark needs an update.',
        });
      }
      return auraAction('getManagedContent', { contentKeyOrId: id }).then(function (content) {
        const first = describeVariant(content);
        if (first.state === 'hidden' || first.state === 'ready') { return first; }
        // The content record may lack the channel list: the variant record has it.
        const variantId = content.managedContentVariantId;
        if (!variantId) { return first; }
        return auraAction('getManagedContentVariant', { variantId: variantId }).then(describeVariant);
      });
    }

    function copyText(text) {
      const legacy = function () {
        const area = doc.createElement('textarea');
        area.value = text;
        area.setAttribute('readonly', '');
        area.style.cssText = 'position:fixed;top:0;left:0;opacity:0';
        doc.body.appendChild(area);
        area.select();
        let ok = false;
        try { ok = doc.execCommand('copy'); } catch (e) { ok = false; }
        area.remove();
        if (!ok) { throw new Error('The browser refused to copy'); }
      };
      try { win.focus(); } catch (e) { /* ignore */ }
      if (win.navigator.clipboard && win.navigator.clipboard.writeText) {
        return win.navigator.clipboard.writeText(text).catch(legacy);
      }
      return new Promise(function (ok) { legacy(); ok(); });
    }

    /** Opens a new tab; false when the browser blocked it. The new tab gets no handle on this page. */
    function openTab(url) {
      let tab = null;
      try { tab = win.open(url, '_blank'); } catch (e) { tab = null; }
      if (!tab) { return false; }
      try { tab.opener = null; } catch (e) { /* ignore */ }
      return true;
    }

    // ----- the panel: says what was copied and offers both links, each on one line with its own button -----
    // Looks like a Lightning notification: white card, a small status mark, a title, a close cross.

    const FONT = '13px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif';

    function node(tag, css, text) {
      const el = doc.createElement(tag);
      if (css) { el.style.cssText = css; }
      if (text) { el.textContent = text; }
      return el;
    }

    function panelButton(label) {
      const b = node('button', 'flex:none;margin:0 0 0 8px;padding:0 16px;height:32px;border-radius:16px;' +
        'cursor:pointer;font:' + FONT + ';font-weight:600;border:1px solid #747474;background:#fff;color:#0250d9', label);
      b.type = 'button';
      return b;
    }

    /** One link: a small caption, the address on one line (cut with an ellipsis) and one button. */
    function linkRow(box, label, url, buttonLabel) {
      const row = node('div', 'margin-top:12px');
      const caption = node('div', 'font-size:12px;color:#5c5c5c;margin-bottom:2px', label);
      const line = node('div', 'display:flex;align-items:center');
      const a = node('a', 'flex:1 1 auto;min-width:0;box-sizing:border-box;height:32px;line-height:30px;' +
        'padding:0 12px;border:1px solid #c9c9c9;border-radius:4px;background:#f3f3f3;color:#181818;' +
        'text-decoration:none;white-space:nowrap;overflow:hidden;display:flex');
      // Both links start with the same host. The host is the part that gives way, so the paths stay readable.
      const cut = /^https?:\/\/[^/]+/.exec(url);
      const host = cut ? cut[0] : '';
      const clip = 'overflow:hidden;text-overflow:ellipsis;white-space:nowrap;';
      a.appendChild(node('span', clip + 'flex:0 1000 auto;min-width:5.5em', host));
      const tail = node('span', clip + 'flex:0 1 auto;min-width:0', url.slice(host.length));
      tail.setAttribute(MARK + '-tail', '');
      a.appendChild(tail);
      a.href = url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.title = url;
      a.setAttribute(MARK + '-url', url);
      // Open the link here and keep the click away from Lightning's own link handling. If the browser blocks
      // even this, the link's own action is left alone.
      a.addEventListener('click', function (event) {
        event.stopPropagation();
        if (openTab(url)) { event.preventDefault(); }
      });
      const button = panelButton(buttonLabel);
      line.appendChild(a);
      line.appendChild(button);
      row.appendChild(caption);
      row.appendChild(line);
      box.appendChild(row);
      return { caption: caption, button: button };
    }

    const MARKS = {
      done: { color: '#2e844a', sign: '✓', title: 'Direct link copied' },
      partial: { color: '#a96404', sign: '!', title: 'Direct link not copied' },
      info: { color: '#747474', sign: 'i', title: 'No link copied' },
      busy: { color: '#747474', sign: '…', title: 'Reading the public links' },
    };
    const DIRECT = 'Direct link (downloads the file)';

    /** Replaces any earlier panel; returns the result it shows. */
    function showPanel(result) {
      const old = doc.querySelectorAll('[' + PANEL + ']');
      for (let i = 0; i < old.length; i++) { old[i].remove(); }
      const box = node('div', 'position:fixed;top:16px;left:50%;transform:translateX(-50%);z-index:2147483000;' +
        'box-sizing:border-box;width:30rem;max-width:92vw;background:#fff;color:#181818;border:1px solid #c9c9c9;' +
        'border-radius:8px;box-shadow:0 2px 12px rgba(0,0,0,.2);padding:12px 16px 16px;font:' + FONT + ';text-align:left');
      box.setAttribute(PANEL, result.state);
      box.setAttribute('role', 'status');
      const head = node('div', 'display:flex;align-items:center');
      const mark = MARKS[result.state];
      head.appendChild(node('span', 'flex:none;width:20px;height:20px;margin-right:8px;border-radius:50%;' +
        'background:' + mark.color + ';color:#fff;font-size:12px;font-weight:700;line-height:20px;text-align:center', mark.sign));
      head.appendChild(node('div', 'flex:1 1 auto;font-size:14px;font-weight:700', mark.title));
      if (result.state !== 'busy') {
        const close = node('button', 'flex:none;width:24px;height:24px;margin:0;padding:0;border:0;border-radius:4px;' +
          'background:transparent;color:#5c5c5c;font-size:20px;line-height:22px;cursor:pointer', '×');
        close.type = 'button';
        close.title = 'Close';
        close.setAttribute('aria-label', 'Close');
        close.addEventListener('click', function () { box.remove(); });
        head.appendChild(close);
      }
      box.appendChild(head);
      const note = result.message || (result.state === 'partial'
        ? 'The browser refused to copy. Click Copy, or select the link and copy it by hand.' : '');
      if (note) { box.appendChild(node('div', 'margin:4px 0 0 28px;color:#444', note)); }
      if (result.downloadUrl) {
        const direct = linkRow(box, DIRECT, result.downloadUrl, 'Copy');
        direct.button.addEventListener('click', function () {
          copyText(result.downloadUrl).then(function () {
            direct.caption.textContent = DIRECT + ': copied';
            box.setAttribute(PANEL + '-copied', result.downloadUrl);
          }, function () {
            direct.caption.textContent = DIRECT + ': still not copied, select it and copy by hand';
          });
        });
        const view = linkRow(box, 'View link (shows the file in the browser)', result.previewUrl, 'Open');
        view.button.addEventListener('click', function () { openTab(result.previewUrl); });
      }
      doc.body.appendChild(box);
      if (result.state === 'done') { win.setTimeout(function () { box.remove(); }, 20000); }
      if (result.state === 'info') { win.setTimeout(function () { box.remove(); }, 8000); }
      return result;
    }

    /** Copies the direct link and shows both links. */
    function act(info) {
      return fetchDelivery(info).then(function (body) {
        const links = body ? linksFromDelivery(body, info.channel, info.contentKey) : null;
        if (!links) {
          return showPanel({ state: 'info', message: 'No published file found. Publish the document and try again.' });
        }
        return copyText(links.downloadUrl).then(function () { return true; }, function () { return false; })
          .then(function (copied) {
            return showPanel({
              state: copied ? 'done' : 'partial', copied: copied,
              downloadUrl: links.downloadUrl, previewUrl: links.previewUrl, title: links.title,
            });
          });
      }).catch(function (err) {
        return showPanel({ state: 'info', message: 'The public record could not be read: ' + ((err && err.message) || err) });
      });
    }

    return { resolve: resolve, act: act, showPanel: showPanel };
  }

  /** The bookmark's click: act once on the page that is open; nothing stays on the page but the panel. */
  function runOnce(win) {
    const rt = runtime(win);
    const id = recordIdFromPath(win.location.pathname);
    if (!id) {
      return Promise.resolve(rt.showPanel({
        state: 'info',
        message: 'This is not a CMS document page. Open a published document in Content and click the bookmark again.',
      }));
    }
    rt.showPanel({ state: 'busy', message: 'Looking up the public links of this document...' });
    return rt.resolve(id).then(function (info) {
      if (info.state === 'ready') { return rt.act(info); }
      return rt.showPanel({ state: 'info', message: info.reason || 'No public link for this content.' });
    }, function (err) {
      return rt.showPanel({ state: 'info', message: 'The page data could not be read: ' + ((err && err.message) || err) });
    });
  }

  const api = {
    recordIdFromPath: recordIdFromPath, to15: to15, to18: to18, pickChannel: pickChannel, apiVersionOf: apiVersionOf,
    describeVariant: describeVariant, deliveryJsonUrl: deliveryJsonUrl, linkFromDelivery: linkFromDelivery,
    publicationStamp: publicationStamp, downloadUrl: downloadUrl, linksFromDelivery: linksFromDelivery, runOnce: runOnce,
  };

  if (typeof module === 'object' && module && module.exports) { module.exports = api; return; }
  if (typeof window !== 'undefined') { runOnce(window); }
})();
