// ==UserScript==
// @name         CMS document: Copy public link (Marketing Cloud Next)
// @namespace    cms-file-links
// @version      0.3.0
// @description  Adds a "Copy link" button next to "Edit" on a published CMS document (PDF and other files): copies the direct download link and shows both public links.
// @match        https://*.lightning.force.com/*
// @run-at       document-idle
// @grant        none
// @noframes
// ==/UserScript==

/*
 * How it works (nothing is deployed to Salesforce, nothing is written to the org):
 *  1. On a ManagedContent record page (/lightning/r/ManagedContent/<id>/view) the script asks Lightning, through the
 *     page's own Aura client ($A), for the same two read-only records the page loads itself: the content item and
 *     its variant. The variant lists the delivery channels of the item: channel Id, org Id and CDN host come from
 *     there, so no org-specific value is stored in this file.
 *  2. For a published document it adds one button before "Edit".
 *  3. A click reads the public delivery record of the document from the CDN (JSON, no login). From it the script
 *     takes the preview link (the file on the CDN, shown in the browser tab; it changes with every published file
 *     version) and builds the direct download link (same file, answered as an attachment). The download link gets
 *     a stamp of the publication (&v=<published date in ms>): without it the CDN keeps serving the first file
 *     version it cached. Then the download link is copied and a panel on the page shows both links, each with its
 *     own button (Copy, Open). The script opens no tab by itself.
 *
 * One-shot mode (the bookmark built by make_bookmarklet.py): when window.__cmsFileLinksOneShot is set before this
 * file runs, no button is added; the same action runs once for the page that is open.
 *
 * The script needs the page's JavaScript world (window.$A): "@grant none" in a userscript manager, "world": "MAIN"
 * in a Chrome extension. Without $A it can still work from the CONFIG block below (channelId + orgId filled in).
 */
(function () {
  'use strict';

  // ===================== CONFIG (the only place to adjust the script) =====================
  const CONFIG = {
    buttonLabel: 'Copy link',
    copiedLabel: 'Copied',
    failedLabel: 'Not copied',
    // Content type that gets the button.
    contentType: 'sfdc_cms__document',
    // Channel type whose links are public on the CDN (the channel marketing workspaces publish to).
    channelType: 'UserPermission',
    // Public delivery hosts end with this suffix; the Lightning host ends with lightningHostSuffix.
    cdnHostSuffix: '.cdn.salesforce-experience.com',
    lightningHostSuffix: '.lightning.force.com',
    // Used only when the version cannot be read from the page's own data.
    apiVersion: 'v68.0',
    // Leave these three empty: they are discovered at run time. Fill channelId and orgId (15 or 18 characters) only
    // if discovery fails in your org; cdnOrigin ("https://host") is then derived from the Lightning host if empty.
    channelId: '',
    orgId: '',
    cdnOrigin: '',
    // false = never call Aura; requires channelId and orgId above.
    useAura: true,
    pollMs: 800,
    cacheMs: 20000,
    timeoutMs: 15000,
  };
  // ===================== END CONFIG =====================

  const MARK = 'data-cms-file-links';
  const PANEL = 'data-cms-file-links-panel';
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

  /** Fallback only: the CDN origin that belongs to a Lightning host (same My Domain prefix). */
  function cdnOriginFromLightningHost(host, cfg) {
    const c = cfg || CONFIG;
    const h = String(host || '').toLowerCase();
    if (!h.endsWith(c.lightningHostSuffix) || h.length === c.lightningHostSuffix.length) { return null; }
    return 'https://' + h.slice(0, -c.lightningHostSuffix.length) + c.cdnHostSuffix;
  }

  function parseHttpsUrl(text) {
    try {
      const u = new URL(String(text));
      return u.protocol === 'https:' ? u : null;
    } catch (e) {
      return null;
    }
  }

  /**
   * The public CDN channel of a content item: {channelId, orgId, cdnOrigin}, or null.
   * deliveryUrls comes from the variant record; values in the CONFIG block win when both Ids are set.
   */
  function pickChannel(deliveryUrls, cfg, lightningHost) {
    if (cfg.channelId && cfg.orgId) {
      const origin = cfg.cdnOrigin || cdnOriginFromLightningHost(lightningHost, cfg);
      return origin ? { channelId: cfg.channelId, orgId: cfg.orgId, cdnOrigin: origin } : null;
    }
    for (const d of Array.isArray(deliveryUrls) ? deliveryUrls : []) {
      if (!d || d.channelType !== cfg.channelType || !to15(d.channelId)) { continue; }
      const u = parseHttpsUrl(d.url);
      if (!u || !u.hostname.endsWith(cfg.cdnHostSuffix)) { continue; }
      const orgId = u.searchParams.get('oid');
      if (!to15(orgId)) { continue; }
      return { channelId: d.channelId, orgId: orgId, cdnOrigin: u.origin };
    }
    return null;
  }

  /** API version used by the page's own records ("v68.0"), or the CONFIG fallback. */
  function apiVersionOf(record, cfg) {
    let text = '';
    try { text = JSON.stringify(record) || ''; } catch (e) { /* keep the fallback */ }
    const m = /\/services\/data\/(v\d+\.\d+)\//.exec(text);
    return m ? m[1] : cfg.apiVersion;
  }

  /** What to show for a content record: hidden, disabled (with a reason) or ready (with what the click needs). */
  function describeVariant(variant, cfg, lightningHost) {
    const type = variant && variant.contentType && variant.contentType.fullyQualifiedName;
    if (!variant || type !== cfg.contentType || !to15(variant.managedContentId)) {
      return { state: 'hidden', reason: 'This content is not a document.' };
    }
    if (variant.isPublished === false) {
      return { state: 'disabled', reason: 'Publish the document to get a public link.' };
    }
    const channel = pickChannel(variant.deliveryUrls, cfg, lightningHost);
    if (!channel) {
      return { state: 'disabled', reason: 'No public (CDN) channel found for this document.' };
    }
    return {
      state: 'ready',
      channel: channel,
      contentId: variant.managedContentId,
      contentKey: variant.contentKey || null,
      apiVersion: apiVersionOf(variant, cfg),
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
   * Stamp of a publication for the download link: the published date in milliseconds, or the file hash of the
   * preview link when there is no date. The same publication always gives the same stamp (never a random value),
   * so the CDN caches one copy per publication.
   */
  function publicationStamp(publishedDate, previewUrl) {
    const ms = typeof publishedDate === 'string' ? Date.parse(publishedDate) : NaN;
    if (!isNaN(ms)) { return String(ms); }
    const m = /\/([0-9a-f]{32})\//.exec(String(previewUrl || ''));
    return m ? m[1] : null;
  }

  /** Direct download link (content-disposition: attachment) of a published file, or null when a part is missing. */
  function downloadUrl(p) {
    const channel = to15(p && p.channelId);
    const org = to18(p && p.orgId);
    if (!p || !p.cdnOrigin || !channel || !org || !p.stamp || !/^[A-Za-z0-9]+$/.test(p.contentKey || '')) { return null; }
    return p.cdnOrigin + '/cms/delivery/media/' + p.contentKey + '?channelId=' + channel + '&oid=' + org +
      '&v=' + encodeURIComponent(String(p.stamp));
  }

  /** Both public links of a delivery record: {previewUrl, downloadUrl, title, publishedDate}, or null. */
  function linksFromDelivery(body, channel, fallbackKey) {
    const link = linkFromDelivery(body);
    if (!link || !channel) { return null; }
    const download = downloadUrl({
      cdnOrigin: channel.cdnOrigin, contentKey: body.contentKey || fallbackKey, channelId: channel.channelId,
      orgId: channel.orgId, stamp: publicationStamp(link.publishedDate, link.url),
    });
    if (!download) { return null; }
    return { previewUrl: link.url, downloadUrl: download, title: link.title, publishedDate: link.publishedDate };
  }

  // ---------- browser part ----------

  /** What the button and the bookmark share: reading the page's records, the action, the panel. */
  function runtime(win) {
    const doc = win.document;

    function log() {
      try { win.console.debug.apply(win.console, ['[cms-links]'].concat([].slice.call(arguments))); } catch (e) { /* ignore */ }
    }

    /** Runs a read-only action of the standard CMS controller through the page's Aura client. */
    function auraAction(name, params) {
      return new Promise(function (resolve, reject) {
        const $A = win.$A;
        if (!$A || typeof $A.get !== 'function' || typeof $A.enqueueAction !== 'function') {
          reject(new Error('Aura is not available in this JavaScript world'));
          return;
        }
        const action = $A.get('c.aura://ManagedContentController.' + name);
        if (!action) { reject(new Error('Unknown Aura action ' + name)); return; }
        const timer = win.setTimeout(function () { reject(new Error(name + ' timed out')); }, CONFIG.timeoutMs);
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

    function fetchDelivery(info) {
      const url = deliveryJsonUrl({
        cdnOrigin: info.channel.cdnOrigin, apiVersion: info.apiVersion, channelId: info.channel.channelId,
        contentId: info.contentId, orgId: info.channel.orgId, language: info.language, cacheBust: Date.now(),
      });
      // Public record: no cookies are sent.
      return win.fetch(url, { credentials: 'omit', cache: 'no-store' }).then(function (resp) {
        if (resp.status === 404) { return null; }
        if (!resp.ok) { throw new Error('The public record answered HTTP ' + resp.status); }
        return resp.json();
      });
    }

    /** Decides what a record Id allows (see describeVariant). */
    function resolve(id) {
      const host = win.location.hostname;
      if (CONFIG.useAura && win.$A) {
        return auraAction('getManagedContent', { contentKeyOrId: id }).then(function (content) {
          const first = describeVariant(content, CONFIG, host);
          if (first.state === 'hidden' || first.state === 'ready') { return first; }
          // The content record may lack the channel list: the variant record has it.
          const variantId = content.managedContentVariantId;
          if (!variantId) { return first; }
          return auraAction('getManagedContentVariant', { variantId: variantId }).then(function (variant) {
            return describeVariant(variant, CONFIG, host);
          });
        });
      }
      // No Aura: only the CONFIG block can tell the channel; the public record tells whether it is a document.
      const channel = pickChannel(null, CONFIG, host);
      if (!channel) {
        return Promise.resolve({
          state: 'hidden',
          reason: 'The page data cannot be read here. Fill channelId and orgId in the CONFIG block of the script.',
        });
      }
      const info = {
        state: 'ready', channel: channel, contentId: id, contentKey: null, apiVersion: CONFIG.apiVersion, language: null,
      };
      return fetchDelivery(info).then(function (body) {
        const type = body && body.contentType && body.contentType.fullyQualifiedName;
        if (body && type === CONFIG.contentType && linksFromDelivery(body, channel, null)) { return info; }
        return { state: 'hidden', reason: 'This content is not a published document.' };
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

    function removePanels() {
      const old = doc.querySelectorAll('[' + PANEL + ']');
      for (let i = 0; i < old.length; i++) {
        if (old[i].hasAttribute && old[i].hasAttribute(PANEL)) { old[i].remove(); }
      }
    }

    function hideLater(box, ms) {
      win.setTimeout(function () { box.remove(); }, ms);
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
      done: { color: '#2e844a', sign: '✓' },
      partial: { color: '#a96404', sign: '!' },
      info: { color: '#747474', sign: 'i' },
      busy: { color: '#747474', sign: '…' },
    };
    const DIRECT = 'Direct link (downloads the file)';

    function showPanel(result) {
      removePanels();
      const box = node('div', 'position:fixed;top:16px;left:50%;transform:translateX(-50%);z-index:2147483000;' +
        'box-sizing:border-box;width:30rem;max-width:92vw;background:#fff;color:#181818;border:1px solid #c9c9c9;' +
        'border-radius:8px;box-shadow:0 2px 12px rgba(0,0,0,.2);padding:12px 16px 16px;font:' + FONT + ';text-align:left');
      box.setAttribute(PANEL, result.state);
      box.setAttribute('role', 'status');
      const titles = {
        done: 'Direct link copied',
        partial: 'Direct link not copied',
        info: 'No link copied',
        busy: 'Reading the public links',
      };
      const head = node('div', 'display:flex;align-items:center');
      const mark = MARKS[result.state];
      head.appendChild(node('span', 'flex:none;width:20px;height:20px;margin-right:8px;border-radius:50%;' +
        'background:' + mark.color + ';color:#fff;font-size:12px;font-weight:700;line-height:20px;text-align:center', mark.sign));
      head.appendChild(node('div', 'flex:1 1 auto;font-size:14px;font-weight:700', titles[result.state]));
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
      if (result.state === 'done') { hideLater(box, 20000); }
      if (result.state === 'info') { hideLater(box, 8000); }
      return box;
    }

    function finish(result) {
      showPanel(result);
      return result;
    }

    /**
     * The action of the button and of the bookmark: copy the direct link and show both links. No tab is opened by
     * the script itself (a pop-up blocker would spoil it, and the page would lose the focus the copy needs).
     */
    function act(info) {
      return fetchDelivery(info).then(function (body) {
        const links = body ? linksFromDelivery(body, info.channel, info.contentKey) : null;
        if (!links) {
          return finish({ state: 'info', message: 'No published file found. Publish the document and try again.' });
        }
        return copyText(links.downloadUrl).then(function () { return true; }, function () { return false; })
          .then(function (copied) {
            return finish({
              state: copied ? 'done' : 'partial', copied: copied,
              downloadUrl: links.downloadUrl, previewUrl: links.previewUrl, title: links.title,
            });
          });
      }).catch(function (err) {
        return finish({ state: 'info', message: 'The public record could not be read: ' + ((err && err.message) || err) });
      });
    }

    return { log: log, resolve: resolve, act: act, finish: finish, showPanel: showPanel };
  }

  /** One-shot mode (the bookmark): act once on the page that is open; nothing stays on the page but the panel. */
  function runOnce(win) {
    const rt = runtime(win);
    const id = recordIdFromPath(win.location.pathname);
    if (!id) {
      return Promise.resolve(rt.finish({
        state: 'info',
        message: 'This is not a CMS document page. Open a published document in Content and click the bookmark again.',
      }));
    }
    rt.showPanel({ state: 'busy', message: 'Looking up the public links of this document...' });
    return rt.resolve(id).then(function (info) {
      if (info.state === 'ready') { return rt.act(info); }
      return rt.finish({ state: 'info', message: info.reason || 'No public link for this content.' });
    }, function (err) {
      return rt.finish({ state: 'info', message: 'The page data could not be read: ' + ((err && err.message) || err) });
    });
  }

  /** Button mode (userscript, extension): keeps a "Copy link" button next to "Edit" on published documents. */
  function start(win) {
    const doc = win.document;
    const rt = runtime(win);
    const cache = new Map(); // record Id -> {at, info} or {pending: true}
    let mine = null; // the <li> this script added last

    function lookup(id) {
      const hit = cache.get(id);
      if (hit && (hit.pending || Date.now() - hit.at < CONFIG.cacheMs)) { return hit; }
      cache.set(id, { pending: true });
      rt.resolve(id).then(function (info) {
        cache.set(id, { at: Date.now(), info: info });
      }, function (err) {
        rt.log('lookup failed', err && err.message);
        cache.set(id, { at: Date.now(), info: { state: 'hidden' } });
      });
      return cache.get(id);
    }

    /** querySelectorAll that also looks inside (synthetic or native) shadow roots. */
    function deepQueryAll(selector, root, out) {
      out = out || [];
      let nodes;
      try { nodes = root.querySelectorAll('*'); } catch (e) { return out; }
      for (let i = 0; i < nodes.length; i++) {
        const el = nodes[i];
        if (el.matches && el.matches(selector)) { out.push(el); }
        if (el.shadowRoot) { deepQueryAll(selector, el.shadowRoot, out); }
      }
      return out;
    }

    function isVisible(el) {
      return !!(el && el.isConnected && el.getClientRects().length);
    }

    /** The visible <li> that holds the Edit action of the content header, or null. */
    function findEditItem() {
      const items = deepQueryAll('li[data-target-selection-name$=".EditAction"]', doc).filter(isVisible);
      const cms = items.filter(function (li) {
        return li.getAttribute('data-target-selection-name').indexOf('ManagedContent') !== -1;
      });
      return cms[0] || null;
    }

    function copyScopeAttributes(from, to) {
      // LWC scopes its CSS with attributes named lwc-<token>: carry them over so the same rules apply.
      if (!from || !from.attributes) { return; }
      for (let i = 0; i < from.attributes.length; i++) {
        const a = from.attributes[i];
        if (/^lwc-/.test(a.name) && !/-host$/.test(a.name)) { to.setAttribute(a.name, a.value); }
      }
    }

    function onClick(button, info) {
      button.disabled = true;
      rt.act(info).then(function (result) {
        if (result.copied) { button.setAttribute(MARK + '-copied', result.downloadUrl); }
        button.textContent = result.copied ? CONFIG.copiedLabel : CONFIG.failedLabel;
        win.setTimeout(function () {
          button.textContent = CONFIG.buttonLabel;
          button.disabled = false;
        }, 2500);
      });
    }

    function buildItem(id, info, editItem) {
      const li = doc.createElement('li');
      li.className = 'visible';
      li.setAttribute('role', 'presentation');
      li.setAttribute(MARK, id);
      copyScopeAttributes(editItem, li);
      const button = doc.createElement('button');
      button.type = 'button';
      button.className = 'slds-button slds-button_neutral';
      button.textContent = CONFIG.buttonLabel;
      const editButton = deepQueryAll('button', editItem)[0];
      copyScopeAttributes(editButton, button);
      if (info.state === 'ready') {
        button.title = 'Copy the direct link of the published file and show both public links';
        button.addEventListener('click', function () { onClick(button, info); });
      } else {
        button.disabled = true;
        button.title = info.reason;
      }
      li.appendChild(button);
      return li;
    }

    function removeStale(list, keepId) {
      let kept = null;
      const items = [].slice.call(list.children);
      for (let i = 0; i < items.length; i++) {
        const el = items[i];
        if (!el.hasAttribute || !el.hasAttribute(MARK)) { continue; }
        if (!kept && keepId && el.getAttribute(MARK) === keepId) { kept = el; } else { el.remove(); }
      }
      return kept;
    }

    function tick() {
      const id = recordIdFromPath(win.location.pathname);
      if (!id) { return; }
      if (mine && mine.getAttribute(MARK) === id && isVisible(mine)) { return; }
      const editItem = findEditItem();
      if (!editItem || !editItem.parentNode) { return; }
      const list = editItem.parentNode;
      const hit = lookup(id);
      if (hit.pending) { removeStale(list, null); return; }
      if (hit.info.state === 'hidden') { removeStale(list, null); return; }
      const kept = removeStale(list, id);
      if (kept) { mine = kept; return; }
      // The URL can change before the header is redrawn: act only if the page still shows this record.
      if (recordIdFromPath(win.location.pathname) !== id) { return; }
      mine = buildItem(id, hit.info, editItem);
      list.insertBefore(mine, editItem);
    }

    win.setInterval(function () {
      try { tick(); } catch (e) { rt.log('tick failed', e && e.message); }
    }, CONFIG.pollMs);
  }

  const api = {
    CONFIG: CONFIG, recordIdFromPath: recordIdFromPath, to15: to15, to18: to18,
    cdnOriginFromLightningHost: cdnOriginFromLightningHost, pickChannel: pickChannel, apiVersionOf: apiVersionOf,
    describeVariant: describeVariant, deliveryJsonUrl: deliveryJsonUrl, linkFromDelivery: linkFromDelivery,
    publicationStamp: publicationStamp, downloadUrl: downloadUrl, linksFromDelivery: linksFromDelivery,
    start: start, runOnce: runOnce,
  };

  if (typeof module === 'object' && module && module.exports) { module.exports = api; return; }
  if (typeof window === 'undefined' || window.top !== window) { return; }
  if (window.__cmsFileLinksOneShot) {
    // The bookmark: run the action once; the button mode (if it is installed too) is left alone.
    try { delete window.__cmsFileLinksOneShot; } catch (e) { window.__cmsFileLinksOneShot = false; }
    runOnce(window);
    return;
  }
  if (window.__cmsFileLinksStarted) { return; }
  window.__cmsFileLinksStarted = true;
  start(window);
})();
