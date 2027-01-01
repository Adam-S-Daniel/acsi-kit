/* Links from the dashboard to the ACSI Explorer. Its address is the
   `explorer_url` of the `refresh` dataset's row, which dashboard/build.py
   writes from config/site.json. */
import { h } from '../core/h.js';
import { rowsOf } from './datasets.js';

/* The address; null when there is none to link (or it is not https); and
   undefined while the refresh row has not loaded, so the page claims nothing. */
export function explorerUrl(dash) {
  const r = (rowsOf(dash, 'refresh') || [])[0];
  if (!r) return undefined;
  return typeof r.explorer_url === 'string' && /^https:\/\/[^\s]+$/i.test(r.explorer_url) ? r.explorer_url : null;
}

/* A link to the Explorer's page for `hash`, or the words alone without an address. */
export function outLink(base, hash, text, attrs) {
  return base ? h('a', Object.assign({ href: base.replace(/#.*$/, '') + hash, rel: 'noopener', target: '_blank' }, attrs || {}), text) : text;
}
