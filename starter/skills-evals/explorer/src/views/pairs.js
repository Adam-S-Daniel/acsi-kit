/* Two models on the same tasks: the document's `model_pairs`, whose sentences
   and words come with it (scripts/model_pairs.py). The front page's chart, and
   the Models list of Results: each skill and section, where a mark a task says
   which model passed more, then the models themselves. */
import { STRINGS } from '../core/strings.js';
import { clean, fmtCount } from '../core/format.js';
import { h, second } from '../core/h.js';
import { hashFor } from '../core/route.js';
import { navLink, how, panel, fold, table } from './bits.js';
import { rangeBar, rangeKey } from './gain.js';
import { rosterView } from './roster.js';

const SIDES = ['a', 'b'], ARMS = ['without', 'with'];
const whole = (x) => Math.round(x * 100);
const pct = (x) => whole(x) + '%';
const cap = (t) => t[0].toUpperCase() + t.slice(1);

/* One model's average share without help and with it, a figure at each end. */
function shareBar(share, side, name, W) {
  const [o, w] = ARMS.map((arm) => share[arm][side]);
  const say = name + ': ' + pct(o) + ' ' + W.without + ', ' + pct(w) + ' ' + W.with;
  return h('span', { class: 'pb', 'data-tip': say }, h('span', null, pct(o)), rangeBar({ o: { p: whole(o), t: 100 }, w: { p: whole(w), t: 100 } }, { say }), h('span', null, pct(w)));
}

/* One group a pair; `all` adds the older versions against each other. */
export function pairsChart(M, all) {
  return [rangeKey(cap(M.words.with), null, !all), h('div', { class: 'mps' }, M.pairs.filter((p) => all || p.kind !== 'previous').map((p) => h('div', { class: 'mp' },
    SIDES.map((s) => [h('b', null, p.names[s]), shareBar(p.share, s, p.names[s], M.words)]), h('p', { class: 'note' }, p.said.over))))];
}

const called = (p, W, c) => W[c] || p.names[c] + ' ' + W.better;

/* A mark a task: up when the first model passed more, down for the second. */
function strip(p, W, r, arm) {
  const say = (t) => clean(t.task || r.name) + ': ' + called(p, W, t[arm].call);
  return h('span', { class: 'wl', role: 'img', 'aria-label': r.tasks.map(say).join('. ') }, r.tasks.map((t) =>
    h('i', { class: t[arm].call, 'data-tip': say(t) + ' ' + W[arm] + '. ' + SIDES.map((s) => STRINGS.barTip(p.names[s], fmtCount(t[arm][s].passed), fmtCount(t[arm][s].checks), pct(t[arm][s].passed / t[arm][s].checks))).join(', ') })));
}

function pairView(p, W) {
  const differ = (r, arm) => r.tasks.filter((t) => p.names[t[arm].call]).length;
  const col = (arm) => (s) => ({ label: p.names[s] + ' ' + W[arm], num: true, sort: (x) => x.t[arm][s].passed / x.t[arm][s].checks, cell: (x) => [STRINGS.trendOf(fmtCount(x.t[arm][s].passed), fmtCount(x.t[arm][s].checks)), second(STRINGS.ofRuns(fmtCount(x.t[arm][s].runs)))] });
  return panel(p.said.title, [ARMS.map((arm) => h('p', null, p.said[arm])), p.said.left ? h('p', { class: 'note' }, p.said.left) : null,
    h('p', { class: 'rbkey' }, ['a', 'b', 'close', 'few'].map((c) => h('span', null, h('span', { class: 'wl' }, h('i', { class: c })), called(p, W, c)))),
    table([{ label: STRINGS.colSubject, cls: 'name', sort: (r) => r.name, cell: (r) => [navLink(hashFor(r.kind, r.id), clean(r.name)), second(STRINGS.kinds[r.kind === 'skills' ? 'skill' : 'section'])] },
      ...SIDES.map((s) => ({ label: p.names[s], cls: 'rbcell', sort: (r) => r.share.with[s], cell: (r) => shareBar(r.share, s, p.names[s], W) })),
      ...ARMS.map((arm) => ({ label: (W.strip + ' ' + W[arm]).replace(/ /g, '\u00a0'), sort: (r) => differ(r, arm), cell: (r) => strip(p, W, r, arm) }))], p.rows, { cap: 8 }),
    fold(W.table, table([{ label: W.task, cls: 'name', sort: (x) => x.t.task, cell: (x) => [clean(x.t.task || x.r.name), second(clean(x.r.name))] },
      ...ARMS.flatMap((arm) => [...SIDES.map(col(arm)), { label: cap(W[arm]), sort: (x) => x.t[arm].call, cell: (x) => called(p, W, x.t[arm].call) }])],
    p.rows.flatMap((r) => r.tasks.map((t) => ({ r, t }))), { tall: true, cap: 20 }))]);
}

export function modelsView(doc) {
  const M = doc.model_pairs;
  const roster = rosterView(doc);
  if (!M) return h('div', null, h('p', null, STRINGS.noCards), roster);
  const W = M.words;
  return h('div', null, h('section', null, h('h2', null, W.heading), h('p', { class: 'lead' }, M.finding), h('p', { class: 'note' }, W.note),
    pairsChart(M, true), how(W.how.map((t) => h('p', null, t)))), M.pairs.map((p) => pairView(p, W)), roster);
}
