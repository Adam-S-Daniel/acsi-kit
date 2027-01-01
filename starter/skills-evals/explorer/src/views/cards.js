/* The lines a subject's page and the Skills and Guidance lists share, and the list itself. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, fmtDay, fmtUtcDay, fmtWeekStart, fmtDayKey, dayKeyOf, dayKeyMs, isDayKey, wordsFor, fmtCount } from '../core/format.js';
import { spendText } from '../core/points.js';
import { h, link } from '../core/h.js';
import { chip } from '../core/charts.js';
import { purposeOf, nextKey, usesOf, callersOf } from '../core/items.js';
import { gainOf, gainPer100Words, sharesOf } from '../core/stats.js';
import { hashFor } from '../core/route.js';
import { navLink, table, badge } from './bits.js';
import { signedPoints } from './range.js';
import { rangeBar, rangeKey } from './gain.js';
import { has, isNum } from '../core/util.js';

/* A subject whose decision is to remove it is not tested again: it has no
   next-test line, and the decision line says where the removal stands. */
export const REMOVING = ['retire', 'retire-pending'];
const isRemoving = (v) => REMOVING.includes(v);
/* The removal states in which nothing is being removed right now (the
   planner re-checks the subject: plan_week.removal_frozen), so its next
   test shows beside the status. */
const RECHECKED = ['declined', 'owner', 'blocked'];
const noTest = (v, removal) => isRemoving(v) && !(removal && typeof removal === 'object' && RECHECKED.includes(removal.state));

export function verdictLine(v, removal, refMs) {
  if (v === null || v === undefined || v === '') return null;
  const key = String(v);
  const known = has(STRINGS.verdict, key);
  const text = known ? STRINGS.verdict[key] : STRINGS.verdictOther(clean(key));
  const r = removal && typeof removal === 'object' && has(STRINGS.removal, removal.state) ? STRINGS.removal[removal.state] : null;
  if (!r || !isRemoving(key)) return h('p', { class: 'meta' }, text);
  const since = parseTime(removal.since);
  const where = r.link ? link(removal.url, r.link) : null;
  // A merged removal replaces the decision line; any other state follows the plain one.
  const status = r.text(isFinite(since) ? fmtDay(since, refMs) : null, removal.reason, removal.waiting);
  return h('p', { class: 'meta' }, removal.state === 'removed' ? [status] : [text, ' ', status], where ? [' ', where] : null);
}

/* The gate's reason in plain words, or as written with a capital and a stop. */
export function verdictWhy(text) {
  const t = clean(text);
  const known = STRINGS.verdictWhy.find(([start]) => t.startsWith(start));
  return known ? known[1] : t.charAt(0).toUpperCase() + t.slice(1) + (/[.!?]$/.test(t) ? '' : '.');
}

export function nextText(nt, refMs, kind) {
  const n = nt && typeof nt === 'object' ? nt : {};
  if (n.band === 'asked') return STRINGS.nextAsked;
  if (typeof n.position === 'number' && isFinite(n.position)) return STRINGS.nextQueued(n.position, kind);
  if (isFinite(parseTime(n.due))) return STRINGS.nextDue(fmtDay(parseTime(n.due), refMs));
  return n.scheduled ? STRINGS.nextNone : STRINGS.nextUnscheduled;
}
export const nextLine = (nt, refMs, kind, verdict, removal) => (noTest(verdict, removal) ? null : h('p', { class: 'meta' }, nextText(nt, refMs, kind)));

export function stakesLine(st) {
  if (!st || typeof st !== 'object' || typeof st.reason !== 'string') return null;
  if (st.level === 'high') return h('p', { class: 'meta' }, STRINGS.stakesHigh(clean(st.reason)));
  if (st.level === 'none' && typeof st.covered_by === 'string') return h('p', { class: 'meta' }, STRINGS.stakesNone(clean(st.reason), clean(st.covered_by)));
  return null;
}

// The owner, 2026-11-07: the recorded runs the decision does not count, their
// list-price cost and the top reasons; nothing when `discarded_runs` is null
// (unknown) or empty.
export function discardedLine(d) {
  if (!d || typeof d !== 'object' || !Number.isInteger(d.total) || d.total <= 0) return null;
  const usd = typeof d.cost_usd === 'number' && isFinite(d.cost_usd) ? spendText(d.cost_usd, 'eval') : STRINGS.noValue;
  const rows = Object.entries(d.by_reason && typeof d.by_reason === 'object' ? d.by_reason : {})
    .filter(([, r]) => r && Number.isInteger(r.runs) && r.runs > 0)
    .sort((a, b) => b[1].runs - a[1].runs || (a[0] < b[0] ? -1 : 1))
    .slice(0, 3)
    .map(([k, r]) => (has(STRINGS.discardedReasons, k) ? STRINGS.discardedReasons[k] : clean(k)) + ' (' + r.runs + ')');
  const unknown = Number.isInteger(d.cost_unknown) ? d.cost_unknown : 0;
  return h('p', { class: 'meta' }, STRINGS.discarded(d.total, usd, unknown, rows.join(', ')));
}

/* Uses are sessions that called the skill plus reads; the split shows only when some use was a read,
   so a skill used only through the Skill tool reads as before. */
export function usageLine(u, window, refMs) {
  const n = usesOf(u);
  if (n === null || !window) return null;
  const reads = Number.isInteger(u.reads) ? u.reads : 0;
  return h('p', { class: 'meta' }, STRINGS.used(n, fmtUtcDay(parseTime(window.from), refMs), fmtUtcDay(parseTime(window.to), refMs))
    + (reads > 0 ? ' ' + STRINGS.usedSplit(callersOf(u), reads) : ''));
}

/* The use-by line of a skill: the last day a use still keeps it from being
   removed as unused (data `use_by`, null for a skill the census does not
   cover). The numbers in the sentence come from `policy`, never from here. */
const USE_BY_STATES = ['date', 'due', 'not-at-pace', 'exempt', 'local-only', 'unknown'];
export function useByLine(ub, policy, refMs) {
  if (!ub || typeof ub !== 'object' || !USE_BY_STATES.includes(ub.state)) return null;
  const S = STRINGS.useBy;
  const num = (v) => (isNum(v) ? v : null);
  const p = policy && typeof policy === 'object' ? policy : {};
  let text;
  if (ub.state === 'date') {
    if (!isDayKey(ub.use_by)) return null;
    const late = isFinite(refMs) && dayKeyMs(ub.use_by) < dayKeyMs(dayKeyOf(refMs));
    text = late ? S.late : S.date(fmtWeekStart(ub.use_by, refMs));
  } else if (ub.state === 'due') text = S.due(num(p.floor_weeks));
  else if (ub.state === 'not-at-pace') text = S.notAtPace(num(p.value_per_use_usd));
  else text = S[ub.state === 'local-only' ? 'localOnly' : ub.state];
  return h('p', { class: 'meta' }, text, ' (', link(STRINGS.removalRuleUrl, S.link), ')');
}

/* The Use by cell and its sort key: dated skills by date (due first), then
   no date, unknown, local-only, exempt, and a skill without the field last. */
const USE_BY_RANK = { 'not-at-pace': 1e14, unknown: 2e14, 'local-only': 3e14, exempt: 4e14 };
export function useBySort(ub) {
  if (!ub || typeof ub !== 'object') return 5e14;
  if (ub.state === 'due') return 0;
  if (ub.state === 'date') return isDayKey(ub.use_by) ? dayKeyMs(ub.use_by) : 2e14;
  return USE_BY_RANK[ub.state] || 5e14;
}
export function useByCell(ub, refMs) {
  if (!ub || typeof ub !== 'object') return STRINGS.noValue;
  if (ub.state === 'date') {
    if (!isDayKey(ub.use_by)) return STRINGS.useByCell.unknown;
    const late = isFinite(refMs) && dayKeyMs(ub.use_by) < dayKeyMs(dayKeyOf(refMs));
    return late ? STRINGS.useByCell.late : fmtDayKey(ub.use_by, refMs);
  }
  const k = ub.state === 'not-at-pace' ? 'notAtPace' : ub.state === 'local-only' ? 'localOnly' : ub.state;
  return STRINGS.useByCell[k] || STRINGS.noValue;
}

// #562: uses by which copy they loaded, counted from `copies.loaded`; nothing
// when `copies` is null (no census of copies: unknown, not zero).
export function copiesLine(c) {
  if (!c || !Array.isArray(c.loaded)) return null;
  const n = { match: 0, older: 0, unknown: 0 };
  for (const e of c.loaded) {
    if (!e || !Number.isInteger(e.invocations)) continue;
    const k = e.vs_main === 'current' || e.vs_main === 'in-window' ? 'match' : e.vs_main === 'older' ? 'older' : 'unknown';
    n[k] += callersOf(e);
  }
  if (n.match + n.older + n.unknown === 0) return h('p', { class: 'meta' }, STRINGS.copiesNone);
  return h('p', { class: 'meta' }, STRINGS.copies(n.match, n.older, n.unknown));
}

/* Best first: the loop's keep, then early signs, trending toward removal,
   no difference, the test cannot tell, not enough data. */
const TABLE_RANK = ['helps', 'alone', 'early', 'worse', 'none', 'canttell', 'insufficient'];
/* The Next test column in a few words. */
function nextCell(nt, refMs, verdict, removal) {
  if (noTest(verdict, removal)) return STRINGS.nextCell.removing;
  const n = nt && typeof nt === 'object' ? nt : {};
  if (n.band === 'asked') return STRINGS.nextCell.asked;
  if (typeof n.position === 'number' && isFinite(n.position)) return STRINGS.nextCell.queued(n.position);
  if (isFinite(parseTime(n.due))) return STRINGS.nextCell.due(fmtDay(parseTime(n.due), refMs));
  return n.scheduled ? STRINGS.nextCell.none : STRINGS.nextCell.unscheduled;
}

/* The label filters above a list: one button per label the list holds, each
   with its count, and a line with the chosen label's rule. They hide rows
   already on the page, so nothing re-renders. */
export function labelFilter(items, order = STRINGS.chipOrder, labels = STRINGS.chips, swatch = (k) => k, rules = null) {
  const counts = {};
  items.forEach((i) => { counts[i.chip] = (counts[i.chip] || 0) + 1; });
  const keys = order.filter((k) => counts[k]);
  if (keys.length < 2) return null;
  const pick = (e) => {
    const b = e.currentTarget, k = b.getAttribute('data-k');
    b.parentNode.querySelectorAll('button').forEach((x) => x.setAttribute('aria-pressed', x === b ? 'true' : 'false'));
    if (rules) b.closest('.seg').nextElementSibling.textContent = rules[k] || '';
    b.closest('section').querySelectorAll('tbody tr').forEach((tr) => { tr.hidden = !!k && tr.getAttribute('data-chip') !== k; });
  };
  const btn = (k, kids) => h('button', { type: 'button', 'data-k': k, 'aria-pressed': k ? 'false' : 'true', onclick: pick }, kids);
  return h('div', null, h('div', { class: 'seg', role: 'group', 'aria-label': STRINGS.filterLabel }, btn('', STRINGS.filterAll(items.length)),
    keys.map((k) => btn(k, [h('span', { class: 'sw ' + swatch(k), 'aria-hidden': 'true' }), labels[k] + ' ' + counts[k]]))),
  rules && h('p', { class: 'rule', 'aria-live': 'polite' }));
}

/* The filters and one sortable row per skill or section: what it is, its
   label, its range bar, and how much it is used or costs. The next eval shows
   only while some subject has one planned; the loop's own decision is on the
   subject's page, since the label already says it. */
export function subjectList(items, kind, refMs) {
  const guidance = kind === 'guidance';
  const subject = guidance ? 'guidance' : 'skills';
  const uses = (it) => (usesOf(it.raw.usage) === null ? -1 : usesOf(it.raw.usage));
  const gain = (it) => gainOf(it.pooled.all, subject);
  const shares = (it) => sharesOf(it.pooled.all, subject);
  const planned = (it) => nextKey(it.raw.next_test)[0] < 2 || noTest(it.raw.verdict, it.raw.removal);
  const rows = items.slice().sort((a, b) => TABLE_RANK.indexOf(a.chip) - TABLE_RANK.indexOf(b.chip) || (guidance ? 0 : uses(b) - uses(a)) || gain(b) - gain(a));
  const what = (it) => (guidance ? null : purposeOf(it.raw.description));
  return [labelFilter(items, undefined, undefined, undefined, STRINGS.chipRules), rangeKey(), table([
    { label: STRINGS.colName, cls: 'name', sort: (it) => it.name, cell: (it) => [navLink(hashFor(kind, it.id || it.name), clean(guidance ? it.raw.heading || it.id : it.name)), it.raw.private === true ? [' ', badge(STRINGS.privateBadge, 'private')] : null,
      what(it) ? h('span', { class: 'desc' }, clean(what(it))) : null] },
    { label: STRINGS.colStatus, sort: (it) => TABLE_RANK.indexOf(it.chip), cell: (it) => chip(it.chip) },
    { label: STRINGS.colShare, cls: 'rbcell', sort: (it) => gain(it), cell: (it) => (shares(it) ? rangeBar(shares(it), { thin: ['early', 'insufficient'].includes(it.chip) }) : STRINGS.noValue) },
    { label: STRINGS.colGain, num: true, sort: (it) => gain(it), cell: (it) => (gain(it) === null ? STRINGS.noValue : signedPoints(gain(it) * 100)) },
    { label: STRINGS.colWithWithout, num: true, sort: (it) => { const s = shares(it); return s ? s.w.t : 0; }, cell: (it) => { const s = shares(it); return s ? STRINGS.withWithout(fmtCount(s.w.p), fmtCount(s.w.t), fmtCount(s.o.p), fmtCount(s.o.t)) : STRINGS.noValue; } },
    guidance ? { label: STRINGS.colSize, num: true, cls: 'extra', sort: (it) => it.bytes, cell: (it) => fmtCount(wordsFor(it.bytes)) }
      : { label: STRINGS.colUses, num: true, sort: uses, cell: (it) => (uses(it) < 0 ? STRINGS.noValue : fmtCount(uses(it))) },
    guidance ? { label: STRINGS.colPerKb, num: true, cls: 'extra', sort: (it) => gainPer100Words(it.pooled, it.bytes), cell: (it) => { const g = gainPer100Words(it.pooled, it.bytes); return g === null ? STRINGS.noValue : g.toFixed(1).replace('-', '\u2212'); } } : null,
    guidance ? null : { label: STRINGS.colUseBy, sort: (it) => useBySort(it.raw.use_by), cell: (it) => useByCell(it.raw.use_by, refMs) },
    items.some(planned) ? { label: STRINGS.colNext, sort: (it) => { const k = nextKey(it.raw.next_test); return k[0] * 1e14 + k[1]; }, cell: (it) => nextCell(it.raw.next_test, refMs, it.raw.verdict, it.raw.removal) } : null
  ].filter(Boolean), rows, { rowAttrs: (it) => ({ 'data-chip': it.chip }) })];
}
