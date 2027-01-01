/* Evolution: how the system itself has changed. One picture of four counts a
   week on one time axis, the periods it went through (explorer/evolution.yml's
   words), what was tried and dropped, and every decision record. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, fmtCount, fmtCalendarDay, fmtDayKey, dayKeyMs } from '../core/format.js';
import { h, link } from '../core/h.js';
import { yours } from '../core/glosses.js';
import { panel, fold, how, table } from './bits.js';
import { rove } from './gain.js';

const ROWS = ['checks', 'skills', 'words', 'evals'];
const isNum = (v) => typeof v === 'number';
const MONTH_MS = 86400000 * 30.44;

/* The index of the week each period begins in; -1 before the first week. */
const weekOf = (weeks, day) => weeks.reduce((at, w, i) => (dayKeyMs(w.week) <= dayKeyMs(day) ? i : at), -1);

function chart(weeks, eras, refMs) {
  const S = STRINGS.evo;
  const last = weeks.length - 1;
  const starts = new Map(eras.map((e, i) => [weekOf(weeks, e.from), i + 1]));
  const day = (w) => fmtDayKey(w.week, refMs);
  const row = (key) => {
    const vals = weeks.map((w) => w[key]);
    const top = Math.max(1, ...vals.filter(isNum));
    const now = vals[last], at = weeks[vals.indexOf(top)];
    return h('div', { class: 'er' },
      h('div', { class: 'k' }, h('strong', null, S.rows[key]),
        h('span', null, isNum(now) ? (key === 'evals' ? S.soFar : S.now)(fmtCount(now)) : STRINGS.unknown),
        at && top > now ? h('span', null, S.most(fmtCount(top), day(at))) : null),
      h('div', { class: 'bars' }, vals.map((v, i) => h('i', { class: v ? (key === 'evals' && i === last ? 'on part' : 'on') : null, style: v ? 'height:' + Math.round(v / top * 1000) / 10 + '%' : null }))));
  };
  const tip = (w) => S.tip(day(w), ROWS.filter((k) => isNum(w[k])).map((k) => S.rows[k].toLowerCase() + ' ' + fmtCount(w[k])));
  // A month's name stands at its first Monday.
  const month = (w) => { const [m, d] = day(w).split(' '); return parseInt(d, 10) <= 7 ? m : null; };
  return h('div', { class: 'evo' }, ROWS.map(row),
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
  const say = (t) => clean(yours(String(t)));
  const eras = e.eras || [];
  const a = weeks[0], z = weeks[weeks.length - 1];
  const whole = [a.words, z.checks, z.skills, z.words].every(isNum);
  const count = (k) => ({ label: S.rows[k], num: true, sort: (w) => w[k], cell: (w) => (isNum(w[k]) ? fmtCount(w[k]) : STRINGS.unknown) });
  return h('div', null,
    whole ? h('p', { class: 'lead' }, S.lead(Math.round((refMs - dayKeyMs(a.week)) / MONTH_MS), fmtCount(a.words), fmtCount(z.checks), fmtCount(z.skills), fmtCount(z.words))) : null,
    panel(S.chart, [eras.length ? h('p', { class: 'note' }, S.chartNote) : null, chart(weeks, eras, refMs), how(h('p', null, S.how))]),
    eras.length ? panel(S.eras, [h('p', { class: 'note' }, S.dates), h('ol', { class: 'eras' }, eras.map((x, i) => h('li', null,
      h('div', { class: 'era' }, h('b', { 'aria-hidden': 'true' }, String(i + 1)), h('h3', null, say(x.title)),
        h('span', { class: 't' }, eras[i + 1] ? S.span(on(x.from), on(eras[i + 1].from)) : S.since(on(x.from)))),
      h('div', null, h('p', null, say(x.text)),
        h('ul', { class: 'feed' }, x.events.map((v) => h('li', null, h('span', null, say(v.text)), h('span', { class: 't' }, link(v.url, on(v.date))))))))))]) : null,
    (e.dropped || []).length ? panel(S.dropped, table([
      { label: S.droppedCols[0], cls: 'name', sort: (r) => r.what, cell: (r) => say(r.what) },
      { label: S.droppedCols[1], cls: 'when', sort: (r) => r.to, cell: (r) => link(r.url, S.span(r.from && on(r.from), on(r.to))) },
      { label: S.droppedCols[2], sort: (r) => r.why, cell: (r) => say(r.why) }], e.dropped, { cls: 'stack' })) : null,
    fold(S.table, table([{ label: S.week, sort: (w) => w.week, cell: (w) => fmtDayKey(w.week, refMs) }, ...ROWS.map(count)], weeks.slice().reverse(), { tall: true })),
    (e.decisions || []).length ? fold(S.decisions(e.decisions.length), table([
      { label: S.decisionCols[0], sort: (r) => r.date, cell: (r) => on(r.date) },
      { label: S.decisionCols[1], cls: 'name', sort: (r) => r.title, cell: (r) => link(r.url, clean(r.title)) },
      { label: S.decisionCols[2], sort: (r) => r.repo, cell: (r) => clean(r.repo.split('/')[1]) }], e.decisions, { tall: true, cap: 20 })) : null);
}
