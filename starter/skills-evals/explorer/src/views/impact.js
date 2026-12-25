/* Spend and use: what the loop cost, what agents made (checks, skills,
   guidance sections), and real-work use of skills and checks by week. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, dayKeyMs, fmtUtcDay, fmtDay, fmtDayKey, fmtWeekStart, fmtDateTime, fmtCount, fmtUsd } from '../core/format.js';
import { h, link } from '../core/h.js';
import { skillItems, usesOf, callersOf } from '../core/items.js';
import { hookItems, hookWeeks, cloudCounted } from '../core/hooks.js';
import { cloudNote, runsCell } from './hooks.js';
import { hashFor } from '../core/route.js';
import { table, panel, navLink, timesLine, srcLineFor, fold } from './bits.js';
import { VERDICT_CHIPS } from '../core/stats.js';
import { noUseShare } from './utility.js';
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
    cut && listed < cut.v ? h('p', { class: 'note' }, STRINGS.hookCutCause(fmtCount(listed))) : null,
    table([
      { label: STRINGS.colWeek, sort: (w) => w.week, cell: (w) => fmtWeekStart(w.week, refMs) },
      { label: STRINGS.colLocalRuns, num: true, sort: (w) => w.local.runs, cell: (w) => fmtCount(w.local.runs) },
      { label: STRINGS.colLocalBlocked, num: true, sort: (w) => w.local.blocked, cell: (w) => fmtCount(w.local.blocked) },
      { label: STRINGS.colCiRuns, num: true, sort: (w) => w.ci.runs, cell: (w) => fmtCount(w.ci.runs) },
      { label: STRINGS.colCiBlocked, num: true, sort: (w) => w.ci.blocked, cell: (w) => fmtCount(w.ci.blocked) },
      cloud ? { label: STRINGS.colCloudRuns, num: true, sort: (w) => w.cloud.runs, cell: (w) => fmtCount(w.cloud.runs) } : null,
      cloud ? { label: STRINGS.colCloudBlocked, num: true, sort: (w) => w.cloud.blocked, cell: (w) => fmtCount(w.cloud.blocked) } : null
    ].filter(Boolean), weeks), cloudNote(doc)];
}

function skillUseView(doc, refMs) {
  const u = doc.usage;
  const rows = skillItems(doc).filter((s) => usesOf(s.raw.usage) !== null);
  if (!rows.length || !u) return null;
  return [srcLineFor(doc, 'usage'), h('p', { class: 'note' }, STRINGS.impactUseSkillsNote(fmtUtcDay(parseTime(u.from), refMs), fmtUtcDay(parseTime(u.to), refMs))),
    table([
      { label: STRINGS.colName, sort: (s) => s.name, cell: (s) => navLink(hashFor('skills', s.name), clean(s.name)) },
      { label: STRINGS.colUses, num: true, sort: (s) => usesOf(s.raw.usage), cell: (s) => fmtCount(usesOf(s.raw.usage)) }
    ], rows.sort((a, b) => usesOf(b.raw.usage) - usesOf(a.raw.usage) || (a.name < b.name ? -1 : 1)), { tall: true })];
}

function checkUseView(doc) {
  const items = hookItems(doc).filter((it) => it.runs !== null || it.blocked);
  if (!items.length) return null;
  return table([
    { label: STRINGS.colCheck, sort: (it) => it.name, cell: (it) => navLink(hashFor('hooks', it.name), clean(it.name)) },
    { label: STRINGS.colRunsWindow(null), num: true, sort: (it) => (it.runs !== null ? it.runs : it.runsCounted), cell: runsCell },
    { label: STRINGS.colBlocked, num: true, sort: (it) => it.blocked, cell: (it) => fmtCount(it.blocked || 0) }
  ], items.slice().sort((a, b) => (b.runs !== null ? b.runs : b.runsCounted) - (a.runs !== null ? a.runs : a.runsCounted)));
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
const accountLines = (a) => (a ? [['account', a.account_ratio], ['loop hours', a.loop_ratio]].map(([what, r]) => h('p', { class: 'note' }, STRINGS.accountRatio(what, r)))
  .concat(h('p', { class: 'note' }, STRINGS.accountResets(a.unlisted_resets))) : []);

/* One panel for the loop's money: this week and last week side by side, the
   share of eval run spend that bought nothing, and every week below. */
function spendView(doc, refMs) {
  const s = doc.spend;
  if (!s || !Array.isArray(s.weeks) || !s.weeks.length) return null;
  const two = spendWeeks(doc);
  const share = noUseShare(doc, refMs);
  const cell = (w, k) => (k === 'total' ? allowanceTotal(w.evals, w.sched) : k === 'evals' || k === 'sched' ? fmtPoints(w[k])
    : w[k] === null ? STRINGS.noValue : usd(w[k]));
  const rows = [{ label: STRINGS.spendTests, k: 'evals' }, { label: STRINGS.spendScheduled, k: 'sched' }, { label: STRINGS.spendTotal, k: 'total' }, { label: STRINGS.spendApi, k: 'api' }];
  const which = (w) => (weekWhich(w.week, refMs, doc) === 'this' ? 'this week' : weekWhich(w.week, refMs, doc) === 'last' ? 'last week' : fmtWeekStart(w.week, refMs));
  return [h('p', { class: 'note' }, STRINGS.impactSpendNote), two.length ? h('p', { class: 'note' }, STRINGS.spendWeeksNote(two.map((w) => which(w) + ' from ' + weekStart(w.week, doc)).join(', '), doc)) : null, s.generated_at ? srcLineFor(doc, 'spend') : null,
    ...accountLines(doc.account),
    two.length ? table([{ label: '', cell: (r) => r.label }].concat(two.map((w) => ({ label: STRINGS.spendWeekHead(weekWhich(w.week, refMs, doc), fmtWeekStart(w.week, refMs)), num: true,
      cell: (r) => cell(w, r.k) }))), rows) : null,
    share ? h('p', null, STRINGS.spendNoUse(Math.round(share.share * 100) + '%', spendText(share.noUse, 'eval'), spendText(share.total, 'eval'), share.top.map(([name, cost]) => name + ' (' + spendText(cost, 'eval') + ')').join(' and ')),
      ' ', navLink(hashFor('summary'), STRINGS.spendUsefulnessLink)) : null,
    spendTotalLine(s),
    h('details', { class: 'history' }, h('summary', null, STRINGS.spendAllWeeks),
      table([
        { label: STRINGS.colWeek, sort: (w) => w.week, cell: (w) => fmtWeekStart(w.week, refMs) },
        { label: STRINGS.colEvalRuns, num: true, sort: (w) => w.eval_runs, cell: (w) => (w.eval_runs === null ? STRINGS.noValue : fmtCount(w.eval_runs)) },
        { label: STRINGS.colRunPoints, num: true, sort: (w) => w.run_points, cell: (w) => fmtPoints(num(w.run_points)) },
        { label: STRINGS.colSchedPoints, num: true, sort: (w) => w.scheduled_points, cell: (w) => fmtPoints(num(w.scheduled_points)) },
        { label: STRINGS.colApi, num: true, sort: (w) => w.api_usd, cell: (w) => usd(w.api_usd) }
      ], s.weeks)),
    two.length ? h('p', { class: 'note' }, STRINGS.spendDev(two.map((w) => which(w) + ' ' + spendText(w.dev, 'thread')).join(', '),
      s.total && typeof s.total.thread_spend_usd === 'number' ? spendText(s.total.thread_spend_usd, 'thread') : '')) : null];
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

const COUNTS = [['colAsked', 'asked'], ['colApproved', 'approved'], ['colUnasked', 'unasked'], ['colUnclassified', 'unclassified'], ['colFromMemory', 'fromMemory']];
const countCol = ([label, key]) => ({ label: STRINGS[label], num: true, sort: (k) => k[key], cell: (k) => fmtCount(k[key]) });
const itemCause = (i) => (i.trigger ? STRINGS.agentCause[i.trigger] + (i.source ? ' \u00b7 ' + STRINGS.agentCause[i.source] : '') : STRINGS.colUnclassified);

/* On a phone each item is a card: the name and what it enforces span the
   card, the impact takes two places and the short fields sit side by side
   (the `cards` table class). */
const itemsTable = (rows, refMs) => table([
  { label: STRINGS.colName, cls: 'wide', sort: (i) => i.id, cell: (i) => navLink(hashFor(KIND_ROUTE[i.kind], i.id), clean(i.id)) },
  { label: STRINGS.colKind, sort: (i) => i.kind, cell: (i) => STRINGS.agentMadeKind[i.kind] },
  { label: STRINGS.colMade, sort: (i) => i.created, cell: (i) => fmtDay(parseTime(i.created), refMs) },
  { label: STRINGS.colAfterRule, sort: (i) => (i.under_rule ? 1 : 0), cell: (i) => (i.under_rule ? '✓' : '') },
  { label: STRINGS.colCause, sort: (i) => itemCause(i), cell: (i) => itemCause(i) },
  { label: STRINGS.colImpact, cls: 'span2', sort: (i) => itemImpact(i), cell: (i) => itemImpact(i) },
  { label: STRINGS.colEnforces, cls: 'wide', sort: (i) => i.what || '', cell: (i) => i.what || STRINGS.noValue }
], rows, { tall: true, cls: 'cards' });

/* Items made in the last 30 days show; older ones fold away. */
export const AGENT_MADE_DAYS = 30;

function agentMadeView(doc, refMs) {
  const r = agentMadeRows(doc);
  if (!r) return null;
  const cut = isFinite(refMs) ? refMs - AGENT_MADE_DAYS * 86400000 : -Infinity;
  const recent = r.items.filter((i) => !(parseTime(i.created) < cut)), older = r.items.filter((i) => parseTime(i.created) < cut);
  return [h('p', { class: 'note' }, STRINGS.agentMadeNote(r.since ? fmtDay(parseTime(r.since), refMs) : STRINGS.unknown)),
    r.unmatched ? h('p', { class: 'note' }, r.unmatched) : null,
    table([
      { label: STRINGS.colKind, sort: (k) => k.kind, cell: (k) => STRINGS.agentMadeKinds[k.kind] },
      { label: STRINGS.colTotal, num: true, sort: (k) => k.total, cell: (k) => fmtCount(k.total) },
      ...COUNTS.slice(0, 4).map(countCol),
      { label: STRINGS.colAfterRule, num: true, sort: (k) => k.afterRule, cell: (k) => fmtCount(k.afterRule) },
      { label: STRINGS.colByLoop, num: true, sort: (k) => k.loop, cell: (k) => fmtCount(k.loop) },
      { label: STRINGS.colLoopEdits, num: true, sort: (k) => k.loopEdits, cell: (k) => fmtCount(k.loopEdits) },
      { label: STRINGS.colByPeople, num: true, sort: (k) => k.person, cell: (k) => fmtCount(k.person) },
      r.kinds.some((k) => k.unknown) ? { label: STRINGS.colUnknown, num: true, sort: (k) => k.unknown, cell: (k) => fmtCount(k.unknown) } : null,
      countCol(COUNTS[4]),
      { label: STRINGS.colAgentImpact, sort: (k) => k.impact, cell: (k) => k.impact }
    ].filter(Boolean), r.kinds),
    recent.length ? itemsTable(recent, refMs) : null, fold(STRINGS.agentMadeOlder(older.length), older.length ? itemsTable(older, refMs) : null)];
}

export function impactView(doc, ctx) {
  const refMs = parseTime(doc.generated_at);
  const ext = ctx && ctx.ext;
  const covers = (k) => !!(ext && ext.covers && ext.covers(k));
  return h('div', null,
    timesLine(doc, ['spend', 'usage', 'hooksLocal', 'hooksCi', 'hooksCloud']),
    panel(STRINGS.impactSpend, spendView(doc, refMs)),
    covers('cost') ? ext.cost(ctx, doc) : null,
    panel(STRINGS.agentMade, agentMadeView(doc, refMs)),
    panel(STRINGS.impactUseWeeks, hookWeeksView(doc, refMs)),
    // The private usage table covers both lists, private repos included.
    covers('use') ? ext.impactUse(ctx) : [panel(STRINGS.impactUseChecks, checkUseView(doc)), panel(STRINGS.impactUseSkills, skillUseView(doc, refMs))]);
}
