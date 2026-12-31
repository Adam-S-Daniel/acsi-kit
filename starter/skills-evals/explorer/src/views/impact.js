/* Spend and use: what the loop cost, what agents made (checks, skills,
   guidance sections), and real-work use of skills and checks by week. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, dayKeyMs, fmtUtcDay, fmtDay, fmtDayKey, fmtWeekStart, fmtDateTime, fmtCount, fmtUsd } from '../core/format.js';
import { h, link } from '../core/h.js';
import { callersOf } from '../core/items.js';
import { hookItems, hookWeeks, cloudCounted } from '../core/hooks.js';
import { cloudNote } from './hooks.js';
import { hashFor } from '../core/route.js';
import { table, panel, navLink, timesLine, fold, how } from './bits.js';
import { VERDICT_CHIPS } from '../core/stats.js';
import { utilityView, fleetGroups, hasUtility } from './utility.js';
import { legend } from '../core/charts.js';
import { weekChart, weekScale } from './weekchart.js';
import { spendText, fmtPoints } from '../core/points.js';
import { isNum } from '../core/util.js';
const num = (x) => (isNum(x) ? x : null);

const usd = (x) => (isNum(x) ? fmtUsd(x) : STRINGS.noValue);

function hookWeeksView(doc, refMs) {
  const weeks = hookWeeks(doc);
  if (!weeks.length) return null;
  const old = weeks.slice().reverse();
  const cloud = cloudCounted(doc) === true;
  const data = old.map((w) => ({ label: fmtDayKey(w.week, refMs), a: w.local.blocked + (cloud ? w.cloud.blocked : 0), b: w.ci.blocked }));
  const { cut } = weekScale(data);
  // What the listed checks add up to for the cut-off week, so the rest is named as unattributed.
  const surfaces = cut && cut.k === 1 ? ['ci'] : cloud ? ['local', 'cloud'] : ['local'];
  const listed = cut ? hookItems(doc).reduce((n, it) => n + it.use.filter((u) => u.week === old[cut.i].week && surfaces.includes(u.surface))
    .reduce((m, u) => m + (Number(u.blocked) || 0), 0), 0) : 0;
  return [weekChart(data, [cloud ? STRINGS.colLocalCloudBlocked : STRINGS.colLocalBlocked, STRINGS.colCiBlocked], STRINGS.impactUseWeeks, STRINGS.weekTitles.hooks, [STRINGS.weekDefs.local, STRINGS.weekDefs.ci]),
    h('details', { class: 'history' }, h('summary', null, STRINGS.spendAllWeeks), table([
      { label: STRINGS.colWeek, sort: (w) => w.week, cell: (w) => fmtWeekStart(w.week, refMs) },
      ...[['local', STRINGS.colLocalBlocked], ['ci', STRINGS.colCiBlocked], cloud ? ['cloud', STRINGS.colCloudBlocked] : null].filter(Boolean).map(([k, label]) => (
        { label, num: true, sort: (w) => w[k].blocked, cell: (w) => [fmtCount(w[k].blocked), second(STRINGS.ofRuns(fmtCount(w[k].runs)))] }))
    ], weeks)),
    how(
      cut && listed < cut.v ? h('p', null, STRINGS.hookCutCause(fmtCount(listed))) : null, cloudNote(doc))];
}

/* What the system uses of the allowance, eval runs plus scheduled tasks, in
   approximate points; no value when a part or a rate is missing. Development
   (project threads) never joins it. */
function allowanceTotal(a, b) {
  return a === null || b === null ? STRINGS.noValue : fmtPoints(a + b);
}

/* "Since Oct 19: ≈310.2 points (eval runs ≈150.1, scheduled tasks ≈60.1 from
   Nov 9) and $128.36 API credit for 12 decided verdicts, ≈25.9 points and
   $10.70 each", from spend.total; null for a document without one. Allowance
   spend is in points, the API credit in dollars, never summed. */
export function spendTotalLine(s) {
  const t = s && s.total;
  if (!t || typeof t !== 'object' || typeof t.api_usd !== 'number') return null;
  const v = t.verdicts || 0;
  const runs = num(t.run_points), sched = num(t.scheduled_points);
  return h('p', null, STRINGS.impactSpendTotal(fmtDayKey(t.since, NaN), allowanceTotal(runs, sched), fmtPoints(runs),
    fmtPoints(sched), t.scheduled_since ? fmtDayKey(t.scheduled_since, NaN) : '', usd(t.api_usd), fmtCount(v),
    v && runs !== null && sched !== null ? allowanceTotal(runs / v, sched / v) : STRINGS.noValue, v ? usd(t.api_usd / v) : STRINGS.noValue));
}

/* The two newest weeks side by side: eval runs and scheduled tasks (allowance
   spend, their points estimated from token counts by type), the API credit in
   dollars, and development apart in dollars. A part a week does not carry
   reads as no value. */
export function spendWeeks(doc) {
  const s = doc.spend;
  const weeks = s && Array.isArray(s.weeks) ? s.weeks.filter((w) => w && typeof w.week === 'string').slice().sort((a, b) => (a.week < b.week ? 1 : -1)) : [];
  return weeks.slice(0, 2).map((w) => ({ week: w.week, evals: num(w.run_points), sched: num(w.scheduled_points), api: num(w.api_usd), dev: num(w.thread_spend_usd) }));
}

/* The week's boundary: a spend week starts on its Monday label at the time of day of the account week's
   anchor, which the data document carries (calendar, from evals/account-week.yml), never a hard-coded hour.
   A document without a calendar has no boundary: NaN, shown as unknown. */
const DAY_MS = 86400000;
const WEEK_MS = 7 * DAY_MS;
export const weekFrom = (w, doc) => {
  const c = doc && doc.calendar;
  const anchor = c && typeof c.anchor === 'string' ? Date.parse(c.anchor) : NaN;
  return dayKeyMs(w) + (((anchor % DAY_MS) + DAY_MS) % DAY_MS);
};
const weekStart = (w, doc) => fmtDateTime(weekFrom(w, doc));
/* "this" for the week that contains the data's time, "last" for the one before
   it, else a plain "Week": a page of old data does not call an old week this one. */
const weekWhich = (w, refMs, doc) => {
  const from = weekFrom(w, doc);
  return refMs >= from && refMs < from + WEEK_MS ? 'this' : refMs - WEEK_MS >= from && refMs - WEEK_MS < from + WEEK_MS ? 'last' : '';
};

/* The account checks (checks/account.json), one line for each ratio and one for the pressed resets the calendar
   lacks; information only, applied to no figure. A document without them shows none. */
const accountLines = (a) => (a ? [['account', a.account_ratio], ['loop hours', a.loop_ratio]].map(([what, r]) => h('p', null, STRINGS.accountRatio(what, r)))
  .concat(h('p', null, STRINGS.accountResets(a.unlisted_resets))) : []);

/* The newest two weeks in words: the answer the page opens with. */
export function spendAnswer(doc, refMs) {
  return spendWeeks(doc).map((w) => {
    const which = weekWhich(w.week, refMs, doc) || fmtWeekStart(w.week, refMs);
    if (w.evals !== null && w.sched !== null) return STRINGS.spendUsed(which, fmtPoints(w.evals + w.sched));
    return w.evals === null ? '' : STRINGS.spendUsedEvals(which, fmtPoints(w.evals));
  }).filter(Boolean).join(' ');
}

/* One stacked bar a week, oldest on the left: eval runs under scheduled
   tasks. Only the newest and the largest bar carry a number. */
function spendChart(weeks, refMs) {
  const rows = weeks.slice().sort((a, b) => (a.week < b.week ? -1 : 1))
    .map((w) => ({ week: w.week, a: num(w.run_points), b: num(w.scheduled_points) }))
    .map((w) => Object.assign(w, { t: (w.a || 0) + (w.b || 0) }));
  const top = Math.max(0, ...rows.map((w) => w.t));
  if (!(top > 0)) return null;
  const W = 400, H = 160, L = 30, R = 398, T = 18, B = 138;
  const step = (R - L) / rows.length;
  const bw = Math.max(3, Math.min(26, step - 6));
  const at = (v) => B - (v / top) * (B - T);
  const lab = { 'font-size': 11, fill: 'var(--muted)' };
  const names = [STRINGS.spendTests, STRINGS.spendScheduled];
  const largest = rows.findIndex((w) => w.t === top);
  const kids = [h('line', { x1: L, x2: R, y1: B, y2: B, stroke: 'var(--axis)', 'stroke-width': 1 }),
    h('text', Object.assign({ x: L - 4, y: B, 'text-anchor': 'end' }, lab), '0')];
  rows.forEach((w, i) => {
    const cx = L + step * i + step / 2;
    let base = 0;
    [[w.a, 'var(--s1)'], [w.b, 'var(--s3)']].forEach(([v, fill]) => {
      if (v > 0) kids.push(h('rect', { x: (cx - bw / 2).toFixed(1), y: at(base + v).toFixed(1), width: bw, height: (at(base) - at(base + v)).toFixed(1), fill, 'pointer-events': 'none' }));
      base += v || 0;
    });
    if (i === largest || i === rows.length - 1) {
      kids.push(h('text', { x: cx.toFixed(1), y: (at(w.t) - 5).toFixed(1), 'text-anchor': i === rows.length - 1 ? 'end' : 'middle', dx: i === rows.length - 1 ? bw / 2 : 0, 'font-size': 11, 'font-weight': 700, fill: 'var(--ink)' }, fmtPoints(w.t).replace(/ points?$/, '')));
    }
    kids.push(h('rect', { x: (cx - step / 2).toFixed(1), y: T, width: step.toFixed(1), height: B - T, fill: 'transparent', class: 'mark', tabindex: 0,
      'data-tip': STRINGS.spendTip(fmtWeekStart(w.week, refMs), w.a === null ? STRINGS.noValue : fmtPoints(w.a), w.b === null ? STRINGS.noValue : fmtPoints(w.b)) }));
    if ((rows.length - 1 - i) % (rows.length > 8 ? 2 : 1) === 0) {
      kids.push(h('text', Object.assign({ x: cx.toFixed(1), y: B + 16, 'text-anchor': 'middle' }, lab), fmtDayKey(w.week, refMs)));
    }
  });
  return [legend(names.map((label, i) => ({ label, color: i ? 'var(--s3)' : 'var(--s1)' }))),
    h('svg', { viewBox: '0 0 ' + W + ' ' + H, class: 'chart spend', role: 'img', 'aria-label': STRINGS.spendChartAria(rows.length) }, kids)];
}

/* The loop's money: the answer in words, a bar a week, the table of weeks,
   and every caveat behind "How to read this". `noDev` leaves development out
   where a panel of its own holds it. */
function spendView(doc, refMs, noDev) {
  const s = doc.spend;
  if (!s || !Array.isArray(s.weeks) || !s.weeks.length) return null;
  const two = spendWeeks(doc);
  const which = (w) => (weekWhich(w.week, refMs, doc) === 'this' ? 'this week' : weekWhich(w.week, refMs, doc) === 'last' ? 'last week' : fmtWeekStart(w.week, refMs));
  return [h('p', { class: 'lead' }, spendAnswer(doc, refMs)),
    h('p', { class: 'meta' }, STRINGS.spendPointIs),
    spendChart(s.weeks, refMs),
    h('details', { class: 'history' }, h('summary', null, STRINGS.spendAllWeeks),
      table([
        { label: STRINGS.colWeek, sort: (w) => w.week, cell: (w) => fmtWeekStart(w.week, refMs) },
        { label: STRINGS.colRunPoints, num: true, sort: (w) => w.run_points, cell: (w) => [fmtPoints(num(w.run_points)), w.eval_runs === null ? null : second(STRINGS.ofRuns(fmtCount(w.eval_runs)))] },
        { label: STRINGS.colSchedPoints, num: true, sort: (w) => w.scheduled_points, cell: (w) => fmtPoints(num(w.scheduled_points)) },
        { label: STRINGS.colApi, num: true, sort: (w) => w.api_usd, cell: (w) => usd(w.api_usd) }
      ], s.weeks.slice().sort((a, b) => (a.week < b.week ? 1 : -1)), { cap: 12 })),
    how(
      spendTotalLine(s), h('p', null, STRINGS.impactSpendNote),
      two.length ? h('p', null, STRINGS.spendWeeksNote(two.map((w) => which(w) + ' from ' + weekStart(w.week, doc)).join(', '), doc)) : null,
      accountLines(doc.account),
      two.length && !noDev ? h('p', null, STRINGS.spendDev(two.map((w) => which(w) + ' ' + spendText(w.dev, 'thread')).join(', '),
        s.total && typeof s.total.thread_spend_usd === 'number' ? spendText(s.total.thread_spend_usd, 'thread') : '')) : null)];
}

const KIND_ROUTE = { check: 'hooks', skill: 'skills', section: 'guidance' };

/* The agent_made block as rows: one per kind with its counts, and the
   agent-made items newest first. Null when the document has none. */
export function agentMadeRows(doc) {
  const a = doc && doc.agent_made;
  if (!a || !a.summary || !Array.isArray(a.items)) return null;
  const kinds = ['check', 'skill', 'section'].filter((k) => a.summary[k]).map((k) => {
    const s = a.summary[k];
    const verdicts = Object.keys(s.agent_verdicts || {}).filter((v) => v !== 'none').sort()
      .map((v) => verdictLabel(k, v) + ' ' + s.agent_verdicts[v]).join(', ');
    const use = k === 'check' ? STRINGS.agentMadeImpact.checks(fmtCount(s.agent_runs || 0), fmtCount(s.agent_blocked || 0))
      : k === 'skill' ? STRINGS.agentMadeImpact.skill(fmtCount(s.agent_invocations || 0)) : '';
    const t = s.agent_triggers || {};
    const asked = t.asked || 0, approved = t.approved || 0, unasked = t.unasked || 0;
    return { kind: k, total: s.total, agent: s.by_origin.agent, asked, approved, unasked,
      unclassified: typeof t.unknown === 'number' ? t.unknown : s.by_origin.agent - asked - approved - unasked, fromMemory: s.agent_from_memory || 0, loop: s.by_origin.loop, loopEdits: s.loop_edits || 0, person: s.by_origin.person, unknown: s.by_origin.unknown || 0,
      afterRule: s.agent_under_rule, impact: [use, STRINGS.agentMadeVerdicts(verdicts)].filter(Boolean).join('; ') };
  });
  const items = a.items.filter((i) => i && i.origin === 'agent')
    .sort((x, y) => (x.created < y.created ? 1 : x.created > y.created ? -1 : (x.id < y.id ? -1 : 1)));
  return { since: a.rule_since, kinds, items, unmatched: unmatchedCaptures(a.unmatched_captures) };
}

/* The Captures trailers that name nothing the page lists, as "8 Captures
   trailers in guidance and 1 in acsi-agentskills"; null when none. A repository
   that could not be read is absent from the map, so it is never shown as 0. */
function unmatchedCaptures(m) {
  const found = m && typeof m === 'object' ? Object.keys(m).sort((x, y) => (x === 'guidance' ? -1 : y === 'guidance' ? 1 : x < y ? -1 : 1)).filter((k) => typeof m[k] === 'number' && m[k] > 0) : [];
  if (!found.length) return null;
  const parts = found.map((k, i) => fmtCount(m[k]) + (i ? '' : ' Captures trailers') + ' in ' + k);
  return STRINGS.agentMadeUnmatched(parts.length > 1 ? parts.slice(0, -1).join(', ') + ' and ' + parts[parts.length - 1] : parts[0]);
}

/* A verdict key in plain words: a check's by the hook labels, a skill's or
   section's by the label of the chip it earns. */
function verdictLabel(kind, v) {
  if (kind === 'check') return STRINGS.hookVerdicts[v] || clean(v);
  if (STRINGS.agentVerdicts[v]) return STRINGS.agentVerdicts[v];
  const chip = VERDICT_CHIPS[v] || v;
  return STRINGS.chips[chip] || clean(v);
}

/* A check CI ran has null runs (CI counts only blocks): say so rather than "0 runs". */
function checkUse(m) {
  const A = STRINGS.agentMadeImpact, blocked = fmtCount(m.blocked || 0);
  if (Number.isInteger(m.runs)) return A.check(fmtCount(m.runs), blocked);
  return m.runs_counted ? A.checkAtLeast(fmtCount(m.runs_counted), blocked) : A.checkCi(blocked);
}

function itemImpact(i) {
  const m = i.impact || {};
  const use = i.kind === 'check' ? checkUse(m)
    : i.kind === 'skill' ? STRINGS.agentMadeImpact.skill(fmtCount(callersOf(m))) : '';
  return [use, m.verdict ? verdictLabel(i.kind, m.verdict) : null].filter(Boolean).join('; ') || STRINGS.noValue;
}

const itemCause = (i) => (i.trigger ? STRINGS.agentCause[i.trigger] + (i.source ? ' \u00b7 ' + STRINGS.agentCause[i.source] : '') : STRINGS.colUnclassified);

/* One kind's counts as three short lines: who made them, how the agent's
   came about, and what they have done since. */
function kindFacts(k) {
  const counts = (pairs) => pairs.filter(([v]) => v).map(([v, word]) => fmtCount(v) + ' ' + (Array.isArray(word) ? word[v === 1 ? 0 : 1] : word)).join(', ');
  const W = STRINGS.agentCounts;
  const made = counts([[k.agent, W.agent], [k.loop, W.loop], [k.person, W.person], [k.unknown, W.unknown]]);
  const how = counts([[k.asked, W.asked], [k.approved, W.approved], [k.unasked, W.unasked], [k.unclassified, W.unclassified], [k.fromMemory, W.fromMemory], [k.afterRule, W.afterRule], [k.loopEdits, W.loopEdits]]);
  return h('div', null, h('dt', null, STRINGS.agentMadeKinds[k.kind] + ': ' + fmtCount(k.total)),
    h('dd', null, h('p', null, STRINGS.agentMadeBy(made)), how ? h('p', null, STRINGS.agentMadeOf(how)) : null, h('p', null, k.impact.charAt(0).toUpperCase() + k.impact.slice(1))));
}

const second = (kids) => h('span', { class: 'sub', style: 'display:block' }, kids);

const itemsTable = (rows, refMs, cap) => table([
  { label: STRINGS.colName, cls: 'name', sort: (i) => i.id, cell: (i) => [navLink(hashFor(KIND_ROUTE[i.kind], i.id), clean(i.id)),
    h('span', { class: 'desc' }, STRINGS.agentMadeKind[i.kind] + (i.what ? ': ' + clean(i.what) : ''))] },
  { label: STRINGS.colMade, sort: (i) => i.created, cell: (i) => [fmtDay(parseTime(i.created), refMs), i.under_rule ? second(STRINGS.afterRuleMark) : null] },
  { label: STRINGS.colCause, sort: (i) => itemCause(i), cell: (i) => itemCause(i) },
  { label: STRINGS.colImpact, sort: (i) => itemImpact(i), cell: (i) => itemImpact(i) }
], rows, { tall: !cap, cap });

/* Items made in the last 30 days show; older ones fold away. */
export const AGENT_MADE_DAYS = 30;

function agentMadeView(doc, refMs) {
  const r = agentMadeRows(doc);
  if (!r) return null;
  const cut = isFinite(refMs) ? refMs - AGENT_MADE_DAYS * 86400000 : -Infinity;
  const recent = r.items.filter((i) => !(parseTime(i.created) < cut)), older = r.items.filter((i) => parseTime(i.created) < cut);
  return [h('p', { class: 'note' }, STRINGS.agentMadeLead),
    h('dl', { class: 'kinds' }, r.kinds.map(kindFacts)),
    recent.length ? itemsTable(recent, refMs, 8) : null, fold(STRINGS.agentMadeOlder(older.length), older.length ? itemsTable(older, refMs) : null),
    how(
      h('p', null, STRINGS.agentMadeNote(r.since ? fmtDay(parseTime(r.since), refMs) : STRINGS.unknown)),
      r.unmatched ? h('p', null, r.unmatched) : null)];
}

export function impactView(doc, ctx) {
  const refMs = parseTime(doc.generated_at);
  const ext = ctx && ctx.ext;
  const covers = (k) => !!(ext && ext.covers && ext.covers(k));
  return h('div', null,
    panel(STRINGS.impactSpend, spendView(doc, refMs, !!(ext && ext.costPanels))),
    covers('cost') ? ext.cost(ctx, doc) : null,
    hasUtility(doc) ? fold(STRINGS.utilityFleetHeading, utilityView(fleetGroups(doc), refMs)) : null,
    ext && ext.costPanels ? ext.costPanels(ctx, doc) : null,
    panel(STRINGS.agentMade, agentMadeView(doc, refMs)),
    panel(STRINGS.impactUseWeeks, hookWeeksView(doc, refMs)),
    // The Hard checks and Skills lists carry each one's runs, blocks and uses;
    // the private tables add the private repos.
    covers('use') ? ext.impactUse(ctx) : panel(STRINGS.impactUse, h('p', null, STRINGS.impactUseSee, ' ',
      navLink(hashFor('hooks'), STRINGS.subTabs.hooks), ' \u00b7 ', navLink(hashFor('skills'), STRINGS.subTabs.skills))),
    timesLine(doc, ['spend', 'usage', 'hooksLocal', 'hooksCi', 'hooksCloud'], ext && ext.times ? ext.times() : []));
}
