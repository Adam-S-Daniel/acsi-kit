/* Evolution: how the system itself has changed. One picture of four counts a
   week and the loop's share of the weekly limit (`evolution.loop`, whose words
   come with it) on one time axis, that share on each paid plan, the periods it
   went through (explorer/evolution.yml's words), what was tried and dropped,
   and every decision record. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, fmtCount, fmtCalendarDay, fmtDayKey, dayKeyMs } from '../core/format.js';
import { h, link } from '../core/h.js';
import { yours } from '../core/glosses.js';
import { panel, fold, how, table, basisLine } from './bits.js';
import { rove } from './gain.js';

const ROWS = ['checks', 'skills', 'words', 'evals'];
const isNum = (v) => typeof v === 'number';
const MONTH_MS = 86400000 * 30.44;

/* The index of the week each period begins in; -1 before the first week. */
const weekOf = (weeks, day) => weeks.reduce((at, w, i) => (dayKeyMs(w.week) <= dayKeyMs(day) ? i : at), -1);

const say = (t) => clean(yours(String(t)));

/* What the loop used of one weekly limit, in percent: an estimate, so whole percents from ten up. */
const used = (w) => w.evals + (w.tasks || 0);
const pct = (v) => '\u2248' + (v < 10 ? Math.round(v * 10) / 10 : fmtCount(Math.round(v))) + '%';

/* A row's y axis, at the right end: a line as tall as the bars, with the highest value they are drawn against. */
const axis = (top) => h('div', { class: 'ax', 'aria-hidden': 'true' }, top);

/* The empty weeks at a row's start say when its record begins; the share row's hold its key too. */
const before = (weeks, first, day, text, key) => (first > 0 ? h('div', { class: 'key', style: 'width:' + first / weeks.length * 100 + '%' }, h('p', null, text + ' ' + day(weeks[first])), key) : null);

/* That share a week, with the week's caps as marks across the bar (scripts/loop_share.py says which). */
function shareRow(weeks, L, at, day, best) {
  const S = STRINGS.evo, W = L.words, last = weeks.length - 1;
  const marks = (w) => w.marks || [];
  const top = Math.max(1, ...L.weeks.flatMap((w) => [used(w), ...marks(w).map((m) => m[1])]));
  const up = (v) => Math.round(v / top * 1000) / 10 + '%';
  const first = weeks.findIndex((w) => at.has(w.week));
  const now = at.get(weeks[last].week);
  return h('div', { class: 'er share' },
    h('div', { class: 'k' }, h('strong', null, say(W.row)), now ? h('span', null, S.soFar(pct(used(now)))) : null, h('span', null, S.most(pct(used(best)), day(best)))),
    h('div', { class: 'bars' }, weeks.map((x, i) => {
      const w = at.get(x.week);
      return h('i', null, w ? [h('b', { class: i === last ? 'on part' : 'on', style: 'height:' + up(used(w)) }),
        marks(w).map((m) => h('u', { class: m[0], style: 'bottom:' + up(m[1]) }))] : null);
    }), before(weeks, first, day, say(W.missing), ['caps', 'evals_cap'].filter((k) => L.weeks.some((w) => marks(w).some((m) => m[0] === k)))
      .map((k) => h('p', null, h('u', { class: k }), say(W.key[k]))))), axis(fmtCount(Math.round(top)) + '%'));
}

/* The same weeks as percents of each paid plan's own weekly limit. */
function plansView(L, best, day) {
  const W = L.words;
  const last = L.weeks[L.weeks.length - 1];
  const full = L.weeks.filter((w) => w !== last && isNum(w.tasks)).map(used).sort((a, b) => a - b);
  const n = full.length;
  const cap = last.caps[last.caps.length - 1];
  const rows = [cap, used(last), n ? (full[(n - 1) >> 1] + full[n >> 1]) / 2 : null, used(best)].map((v, i) => ({ label: W.rows[i], v, exact: !i })).filter((r) => isNum(r.v));
  const plans = (of) => L.plans.map((p) => ({ label: p.name + (p.was ? ' (' + W.was + ' ' + p.was + ')' : ''), num: true, sort: of, cell: (r) => (r.exact && p.scale === 1 ? r.v + '%' : pct(of(r) * p.scale)) }));
  const part = (k) => ({ label: W[k], num: true, sort: (w) => w[k], cell: (w) => (isNum(w[k]) ? pct(w[k]) : STRINGS.unknown) });
  return [h('h3', null, say(W.plans)), h('p', { class: 'note' }, say(L.ratio)),
    table([{ label: '', cls: 'name', cell: (r) => say(r.label) }, ...plans((r) => r.v)], rows, { cls: 'plans', flat: true }),
    how(h('p', null, say(W.plans_how), L.plans.filter((p) => /^https:\/\/support\.claude\.com\//.test(p.url)).map((p) => [' ', h('a', { href: p.url, rel: 'noopener', target: '_blank' }, p.name + ' ' + W.source)]))),
    fold(say(W.weeks), table([{ label: STRINGS.evo.week, sort: (w) => w.week, cell: day }, part('evals'), part('tasks'), ...plans(used),
      { label: W.caps, cell: (w) => say(w.note) }], L.weeks.slice().reverse()))];
}

function chart(weeks, eras, day, L, best) {
  const S = STRINGS.evo;
  const at = new Map(L ? L.weeks.map((w) => [w.week, w]) : []);
  const last = weeks.length - 1;
  const starts = new Map(eras.map((e, i) => [weekOf(weeks, e.from), i + 1]));
  const row = (key) => {
    const vals = weeks.map((w) => w[key]);
    const top = Math.max(1, ...vals.filter(isNum));
    const now = vals[last], at = weeks[vals.indexOf(top)];
    return h('div', { class: 'er' },
      h('div', { class: 'k' }, h('strong', null, S.rows[key]),
        h('span', null, isNum(now) ? (key === 'evals' ? S.soFar : S.now)(fmtCount(now)) : STRINGS.unknown),
        at && top > now ? h('span', null, S.most(fmtCount(top), day(at))) : null),
      h('div', { class: 'bars' }, vals.map((v, i) => h('i', { class: v ? (key === 'evals' && i === last ? 'on part' : 'on') : null, style: v ? 'height:' + Math.round(v / top * 1000) / 10 + '%' : null })),
        S.before[key] ? before(weeks, vals.findIndex(Boolean), day, S.before[key]) : null), axis(fmtCount(top)));
  };
  const tip = (w) => {
    const l = at.get(w.week);
    return S.tip(day(w), ROWS.filter((k) => isNum(w[k])).map((k) => S.rows[k].toLowerCase() + ' ' + fmtCount(w[k])))
      + (l ? '. ' + say(L.words.row) + ' ' + L.plans.map((p) => pct(used(l) * p.scale) + ' ' + p.name).join(', ') + '. ' + say(l.note) : '');
  };
  // A month's name stands at its first Monday.
  const month = (w) => { const [m, d] = day(w).split(' '); return parseInt(d, 10) <= 7 ? m : null; };
  return h('div', { class: 'evo' }, ROWS.map(row), L ? shareRow(weeks, L, at, day, best) : null,
    h('div', { class: 'months', 'aria-hidden': 'true' }, weeks.map((w) => h('span', null, month(w)))),
    h('div', { class: 'hit', role: 'group', 'aria-label': S.chartAria, onkeydown: rove }, weeks.map((w, i) =>
      h('span', { class: starts.has(i) ? 'e' : null, role: 'img', tabindex: i === last ? 0 : -1, 'aria-label': tip(w), 'data-tip': tip(w) }, starts.has(i) ? h('b', { 'aria-hidden': 'true' }, String(starts.get(i))) : null))));
}

export function evolutionView(doc) {
  const S = STRINGS.evo;
  const e = doc.evolution;
  const weeks = e && Array.isArray(e.weeks) ? e.weeks.filter((w) => w && isFinite(dayKeyMs(w.week))) : [];
  if (weeks.length < 2) return h('p', null, S.none);
  const refMs = parseTime(doc.generated_at);
  const on = (key) => fmtCalendarDay(key, refMs);
  const eras = e.eras || [];
  const L = e.loop && e.loop.weeks.length ? e.loop : null;
  const best = L && L.weeks.reduce((a, b) => (used(b) > used(a) ? b : a));
  const day = (w) => fmtDayKey(w.week, refMs);
  const a = weeks[0], z = weeks[weeks.length - 1];
  const whole = [a.words, z.checks, z.skills, z.words].every(isNum);
  const count = (k) => ({ label: S.rows[k], num: true, sort: (w) => w[k], cell: (w) => (isNum(w[k]) ? fmtCount(w[k]) : STRINGS.unknown) });
  return h('div', null,
    whole ? h('p', { class: 'lead' }, S.lead(Math.round((refMs - dayKeyMs(a.week)) / MONTH_MS), fmtCount(a.words), fmtCount(z.checks), fmtCount(z.skills), fmtCount(z.words))) : null,
    panel(S.chart, [eras.length ? h('p', { class: 'note' }, S.chartNote) : null, L ? basisLine(doc, 'evolution', 'spend') : null, chart(weeks, eras, day, L, best), how(h('p', null, S.how), L ? h('p', null, say(L.words.how)) : null), L ? plansView(L, best, day) : null]),
    eras.length ? panel(S.eras, [h('p', { class: 'note' }, S.dates), h('ol', { class: 'eras' }, eras.map((x, i) => h('li', null,
      h('div', { class: 'era' }, h('b', { 'aria-hidden': 'true' }, String(i + 1)), h('h3', null, say(x.title)),
        h('span', { class: 't' }, eras[i + 1] ? S.span(on(x.from), on(eras[i + 1].from)) : S.since(on(x.from)))),
      h('div', null, h('p', null, say(x.text)),
        h('ul', { class: 'feed' }, x.events.map((v) => h('li', null, h('span', null, say(v.text)), h('span', { class: 't' }, link(v.url, on(v.date))))))))))]) : null,
    (e.dropped || []).length ? panel(S.dropped, table([
      { label: S.droppedCols[0], cls: 'name', sort: (r) => r.what, cell: (r) => say(r.what) },
      { label: S.droppedCols[1], cls: 'when', sort: (r) => r.to, cell: (r) => link(r.url, S.span(r.from && on(r.from), on(r.to))) },
      { label: S.droppedCols[2], sort: (r) => r.why, cell: (r) => say(r.why) }], e.dropped, { cls: 'stack' })) : null,
    fold(S.table, table([{ label: S.week, sort: (w) => w.week, cell: day }, ...ROWS.map(count)], weeks.slice().reverse(), { tall: true })),
    (e.decisions || []).length ? fold(S.decisions(e.decisions.length), table([
      { label: S.decisionCols[0], sort: (r) => r.date, cell: (r) => on(r.date) },
      { label: S.decisionCols[1], cls: 'name', sort: (r) => r.title, cell: (r) => link(r.url, clean(r.title)) },
      { label: S.decisionCols[2], sort: (r) => r.repo, cell: (r) => clean(r.repo.split('/')[1]) }], e.decisions, { tall: true, cap: 20 })) : null);
}
