/* The private ACSI Dashboard (dashboard/page/index.html, a claude.ai
   Dashboard artifact): only what the public Explorer does not show. Today,
   Activity, Private use and cost, and Setup, from the dashboard's own datasets and
   the part of the public document in `explorer`. Private-skill results
   (dataset `explorer_private`) merge in with a "Private" badge. Never
   imported by public.js. */
import { useVoice } from '../core/strings.js';
import { readDashboard, dashboardSource, DATASET_ID } from '../adapters/dashboard.js';
import { boot } from '../app.js';
import { registerLoaders } from '../private/loaders.js';
import { mergePrivate } from '../private/merge.js';
import { makeExt, attentionRows, attentionGroups, capUse, routineHealth, snapshotMs, staleHours } from '../private/views.js';
import { rowsOf, some } from '../private/datasets.js';
import { parsePrivate, tabOf, TABS } from '../private/route.js';
import { renderPrivate, barLink } from '../private/render.js';
import { P } from '../private/strings.js';

export const PRIVATE_DATASET_ID = 'explorer_private';
export const GROUPS = TABS;

/* The adapter the private page boots from: the public document, with the
   private one merged in whenever it has loaded. */
export function privateSource(dash) {
  const base = dashboardSource(dash, DATASET_ID);
  return {
    start({ onDoc, onFail }) {
      base.start({
        onDoc(doc, url) {
          const p = readDashboard(dash, PRIVATE_DATASET_ID);
          onDoc(p.ok ? mergePrivate(doc, p.doc) : doc, url);
        },
        onFail
      });
    }
  };
}

export const EXPORTS = { readDashboard, dashboardSource, privateSource, DATASET_ID, PRIVATE_DATASET_ID,
  GROUPS, makeExt, attentionRows, attentionGroups, capUse, routineHealth, snapshotMs, staleHours, mergePrivate, rowsOf, some, useVoice, themeOf,
  parsePrivate, renderPrivate };

/* 'light' or 'dark', read from the host's own background color: the host picks
   its theme by a setting the page is not told about. Null when it sets none. */
export function themeOf(rgb) {
  const m = /^rgba?\((\d+)[, ]+(\d+)[, ]+(\d+)/.exec(String(rgb || ''));
  return m ? (0.299 * m[1] + 0.587 * m[2] + 0.114 * m[3] < 128 ? 'dark' : 'light') : null;
}
function followTheme() {
  const root = document.documentElement, probe = document.createElement('i');
  probe.style.cssText = 'display:none;background-color:var(--color-bg)';
  document.body.appendChild(probe);
  const mark = () => {
    const t = getComputedStyle(root).getPropertyValue('--color-bg').trim() ? themeOf(getComputedStyle(probe).backgroundColor) : null;
    if (t) { if (root.getAttribute('data-ex') !== t) root.setAttribute('data-ex', t); } else root.removeAttribute('data-ex');
  };
  mark();
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', mark);
  new MutationObserver(mark).observe(root, { attributes: true, attributeFilter: ['class', 'style', 'data-theme', 'data-mode'] });
}

/* Start the dashboard, given its `dash` runtime. */
export function startDashboard(dash) {
  useVoice('you');
  try { followTheme(); } catch (e) { /* the system setting decides */ }
  registerLoaders(dash);
  const ext = makeExt(dash);
  boot(privateSource(dash), {
    groups: GROUPS, parse: parsePrivate, tabOf, tab: (g) => ({ href: '#/' + g, label: P.tabs[g] }), home: '#/needs',
    rootId: 'ex-app', tipId: 'ex-tip', searchLabel: P.searchLabel, searchPlaceholder: P.searchPlaceholder,
    render: (doc, route, o) => renderPrivate(doc, route, Object.assign({ ext }, o)),
    badge: () => { const due = ext.due(); return { group: 'needs', count: due, label: P.dueLabel(due) }; },
    bar: () => barLink(ext),
    onRoute: (hash) => { if (typeof dash.setLink === 'function') dash.setLink(hash); }
  });
}

if (typeof globalThis.dash !== 'undefined' && typeof document !== 'undefined' && typeof globalThis.module === 'undefined') {
  startDashboard(globalThis.dash);
}
if (typeof globalThis.module !== 'undefined') globalThis.module.exports = EXPORTS;
