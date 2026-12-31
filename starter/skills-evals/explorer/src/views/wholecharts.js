/* The whole-guidance comparison taken apart, so a change in WHICH tasks were
   tested is never read as a change in how much the guidance helps: one row
   per section, then week-to-week panels on the tasks both weeks share
   (core/stats.js sectionSpread and weekPairs). */
import { STRINGS } from '../core/strings.js';
import { clean, fmtDay, fmtCount, fmtRate } from '../core/format.js';
import { rangeBar, rangeKey } from './gain.js';
import { signedPoints } from './range.js';
import { hashFor } from '../core/route.js';
import { h } from '../core/h.js';
import { chartTitle } from '../core/charts.js';
import { navLink, how } from './bits.js';

/* The newest week pairs drawn, and the weeks listed under them. */
export const PAIR_CAP = 6;
/* A week is called out when one task took at least this share of its eval runs. */
export const TOP_TASK_SHARE = 1 / 3;

/* Arm labels by kind of comparison: the first is the solid dot, the second the hollow one. */
const armsOf = (kind) => (kind === 'skills' ? [STRINGS.barWith, STRINGS.barWithout] : kind === 'guidance' ? [STRINGS.barAll, STRINGS.barAblated] : [STRINGS.barWholeFull, STRINGS.barWholeNone]);

const pct = (x) => Math.round(x * 100) + '%';
const weekDay = (w, refMs) => fmtDay(w.start + 1000, refMs);

/* The most section rows shown before "Show all". */
export const SPREAD_CAP = 12;

function spreadRow(r, refMs, hidden) {
  const name = clean(r.heading);
  return h('div', { class: 'spread-row', hidden: hidden ? true : null,
    'data-tip': STRINGS.spreadTip(name, fmtCount(r.wp), fmtCount(r.wt), fmtRate(r.wp, r.wt), fmtCount(r.op), fmtCount(r.ot), fmtRate(r.op, r.ot)) },
    h('span', { class: 'spread-name' }, navLink(hashFor('guidance', r.id), name)),
    rangeBar({ w: { p: r.wp, t: r.wt }, o: { p: r.op, t: r.ot } }),
    h('span', { class: 'spread-nums' }, STRINGS.spreadNums(fmtCount(r.wp), fmtCount(r.wt), fmtCount(r.op), fmtCount(r.ot)),
      h('span', { class: 'sub' }, STRINGS.spreadMeta(r.n, r.tasks, fmtDay(r.last, refMs)))));
}

/* rows: core/stats.js sectionSpread, biggest gain first. */
export function sectionSpreadChart(rows, refMs) {
  if (!rows.length) return null;
  let at = 0;
  const group = (title, list) => {
    if (!list.length) return null;
    const first = at;
    const body = list.map((r) => spreadRow(r, refMs, at++ >= SPREAD_CAP));
    return [h('p', { class: 'spread-group', hidden: first >= SPREAD_CAP ? true : null }, title), body];
  };
  const on = rows.filter((r) => r.tested), off = rows.filter((r) => !r.tested);
  const list = h('div', { class: 'spread' }, group(STRINGS.spreadOn(on.length), on), group(STRINGS.spreadOff(off.length), off));
  const all = rows.length > SPREAD_CAP ? h('button', { type: 'button', class: 'linkish show-all', onclick: (e) => {
    const btn = e.currentTarget;
    btn.parentNode.querySelectorAll('[hidden]').forEach((x) => { x.hidden = false; });
    btn.hidden = true;
  } }, STRINGS.showAll(rows.length)) : null;
  return h('div', { class: 'spread-wrap' }, h('h3', null, STRINGS.spreadTitle), rangeKey(STRINGS.barWholeFull, STRINGS.barWholeNone), list, all,
    how(h('p', null, STRINGS.spreadCaption), off.length ? h('p', null, STRINGS.spreadOffNote) : null));
}

function pairPanel(p, refMs, kind) {
  const kd = STRINGS.pairKinds[kind] || {};
  const [labWith, labWithout] = armsOf(kind);
  const from = weekDay(p.from, refMs), to = weekDay(p.to, refMs);
  const head = h('p', { class: 'pair-head' }, STRINGS.pairHead(from, to));
  if (!p.shared) return h('div', { class: 'pair' }, head, h('p', { class: 'note' }, STRINGS.pairNone));
  const W = 180, H = 118, XL = 44, XR = 136, YT = 12, YB = 96;
  const y = (rate) => YB - Math.max(0, Math.min(1, rate)) * (YB - YT);
  const lab = { 'font-size': 11, fill: 'var(--muted)' };
  const kids = [
    h('line', { x1: XL, x2: XR, y1: YT, y2: YT, stroke: 'var(--grid)', 'stroke-dasharray': '3 3', 'stroke-width': 1 }),
    h('line', { x1: XL, x2: XR, y1: y(0.5), y2: y(0.5), stroke: 'var(--grid)', 'stroke-dasharray': '3 3', 'stroke-width': 1 }),
    h('line', { x1: XL, x2: XR, y1: YB, y2: YB, stroke: 'var(--axis)', 'stroke-width': 1 }),
    h('text', { ...lab, x: XL, y: H - 6, 'text-anchor': 'middle' }, from),
    h('text', { ...lab, x: XR, y: H - 6, 'text-anchor': 'middle' }, to)
  ];
  // The two value labels on one side are pushed apart when the lines end close together.
  const labelYs = (a, b) => { const ya = y(a), yb = y(b); if (Math.abs(ya - yb) >= 12) return [ya, yb]; const mid = (ya + yb) / 2; return ya <= yb ? [mid - 6, mid + 6] : [mid + 6, mid - 6]; };
  const [twY, toY] = labelYs(p.then.with, p.then.without), [nwY, noY] = labelYs(p.now.with, p.now.without);
  const arms = [
    { key: 'with', label: labWith, color: 'var(--s1)', text: 'var(--ink)', ys: [twY, nwY], pk: 'wp', tk: 'wt', hollow: false },
    { key: 'without', label: labWithout, color: 'var(--axis)', text: 'var(--muted)', ys: [toY, noY], pk: 'op', tk: 'ot', hollow: true }
  ];
  for (const a of arms) {
    kids.push(h('line', { x1: XL, x2: XR, y1: y(p.then[a.key]).toFixed(1), y2: y(p.now[a.key]).toFixed(1), stroke: a.color, 'stroke-width': 2, 'stroke-linecap': 'round' }));
    [[XL, p.then, p.from, a.ys[0], 'end', -9], [XR, p.now, p.to, a.ys[1], 'start', 9]].forEach(([cx, s, wk, ly, anchor, dx]) => {
      const cy = y(s[a.key]);
      kids.push(h('circle', { cx, cy: cy.toFixed(1), r: 4, fill: a.hollow ? 'var(--page)' : a.color, stroke: a.hollow ? a.color : 'var(--page)', 'stroke-width': a.hollow ? 2 : 1.5, 'pointer-events': 'none' }));
      kids.push(h('text', { x: cx + dx, y: ly.toFixed(1), 'font-size': 11, 'font-weight': 600, fill: a.text, 'text-anchor': anchor, 'dominant-baseline': 'middle', 'pointer-events': 'none' }, pct(s[a.key])));
      kids.push(h('circle', { cx, cy: cy.toFixed(1), r: 10, fill: 'transparent', class: 'mark', tabindex: 0, 'data-tip-pos': 'below',
        'data-tip': STRINGS.pairTip(a.label, weekDay(wk, refMs), pct(s[a.key]), p.shared, fmtCount(s[a.pk]), fmtCount(s[a.tk]), s.n) }));
    });
  }
  return h('div', { class: 'pair' }, head,
    h('svg', { viewBox: '0 0 ' + W + ' ' + H, class: 'pair-chart', role: 'img', 'aria-label': STRINGS.pairAria(from, to, pct(p.then.with), pct(p.then.without), pct(p.now.with), pct(p.now.without), ...(kd.arms || [])) }, kids),
    h('p', { class: 'pair-gap' }, STRINGS.pairShort(signedPoints((p.then.with - p.then.without) * 100), signedPoints((p.now.with - p.now.without) * 100), p.shared)));
}

/* What each week tested: how much, and whether one task took most of it. */
function weekLine(w, refMs, single) {
  const big = w.n > 1 && w.top.n / w.n >= TOP_TASK_SHARE - 1e-9 && w.tasks > 1;
  return h('li', null, single ? STRINGS.weekMixOne(weekDay(w, refMs), w.n, w.tasks) : STRINGS.weekMix(weekDay(w, refMs), w.n, w.tasks, w.sections),
    big ? [' ', h('strong', null, single ? STRINGS.weekTopOne(w.top.n, w.n, clean(w.top.fixture))
      : STRINGS.weekTop(w.top.n, w.n, clean(w.top.heading), clean(w.top.fixture)))] : null);
}

/* weekly: core/stats.js weekPairs; kind: 'whole' (default), 'skills' or 'guidance'. */
export function weekPairsChart(weekly, refMs, kind = 'whole') {
  if (!weekly.weeks.length) return h('p', { class: 'trend-cap' }, STRINGS.trendNone);
  const kd = STRINGS.pairKinds[kind] || { title: STRINGS.pairTitle, caption: STRINGS.pairCaption };
  const [labWith, labWithout] = armsOf(kind);
  const weeks = weekly.weeks.slice(-PAIR_CAP).reverse();
  const list = h('ul', { class: 'plain weekmix' }, weeks.map((w) => weekLine(w, refMs, kind !== 'whole')));
  const mix = [h('p', null, STRINGS.weekMixTitle + ':'), list];
  if (!weekly.pairs.length) return h('div', { class: 'week-pairs' }, h('h3', null, kd.title), h('p', { class: 'trend-cap' }, STRINGS.pairOneWeek), how(mix));
  const pairs = weekly.pairs.slice(-PAIR_CAP);
  const detail = (p) => h('li', null, STRINGS.pairHead(weekDay(p.from, refMs), weekDay(p.to, refMs)) + ': '
    + (p.shared ? STRINGS.pairGap(Math.round((p.then.with - p.then.without) * 100), Math.round((p.now.with - p.now.without) * 100), kd.noun) + ' ' : '')
    + STRINGS.pairMix(p.shared, p.dropped, p.added));
  return h('div', { class: 'week-pairs' }, h('h3', null, kd.title), rangeKey(labWith, labWithout),
    h('div', { class: 'pairs' }, pairs.map((p) => pairPanel(p, refMs, kind))),
    how(h('p', null, kd.caption), h('ul', { class: 'plain' }, pairs.slice().reverse().map(detail)), mix));
}
