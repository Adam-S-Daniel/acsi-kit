/* Checks: one row per check, and a page per check. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, fmtCount, fmtDayKey, fmtWeekStart, fmtDay } from '../core/format.js';
import { h, link } from '../core/h.js';
import { hookItems, hookNext, cloudCounted, HOOK_RANK } from '../core/hooks.js';
import { hashFor } from '../core/route.js';
import { table, navLink, panel, fold, badge, timesLine, how } from './bits.js';
import { labelFilter } from './cards.js';
import { weekChart } from './weekchart.js';
import { has } from '../core/util.js';
import { followLine } from './story.js';

const pct = (x) => Math.round(x * 100) + '%';
/* The window's weeks from the data (evals/hook-policy.yml), or null. */
const weeksOf = (w) => (Number.isInteger(w.weeks) && w.weeks > 0 ? w.weeks : null);

/* The Runs cell: the counted (local and cloud) runs. CI never records how
   often a check ran, for any check, so the column header says so once
   rather than only on the rows that happen to have a red CI run. */
export function runsCell(it) {
  if (it.runs !== null) return fmtCount(it.runs);
  if (it.runsCounted) return fmtCount(it.runsCounted);
  return h('span', { class: 'muted' }, STRINGS.runsNotCounted);
}

export function hookVerdict(it) {
  const label = it.verdict && has(STRINGS.hookVerdicts, it.verdict) ? STRINGS.hookVerdicts[it.verdict] : STRINGS.hookVerdictNone;
  return badge(label, 'hv ' + (it.verdict || 'none'));
}

function overrides(it) {
  if (!it.measured) return h('span', { class: 'muted', title: STRINGS.hookOverridesNote }, STRINGS.overridesNotCounted);
  return fmtCount(it.overridden || 0) + (it.overrideRate !== null ? ' (' + pct(it.overrideRate) + ')' : '');
}

/* The next step for a check, with its date in the display zone. */
export function nextStep(it, weeks, refMs) {
  const n = hookNext(it, weeks, refMs);
  return STRINGS.hookNext[n.key](n.at === null ? null : fmtDay(n.at, refMs), weeks);
}

/* The swatch each verdict's filter button carries. */
const SWATCH = { earning: 'helps', 'overridden-often': 'worse', 'never-blocked': 'insufficient', 'never-fires': 'insufficient', 'never-ran': 'none' };
const shortRepo = (r) => String(r || '').split('/').pop();
/* A check's address: its name, or name@repo when two repos hold a check of that name. */
const idOf = (it, items) => (items.filter((x) => x.name === it.name).length > 1 ? it.name + '@' + shortRepo(it.repo) : it.name);
const describe = (it) => (typeof it.raw.description === 'string' && it.raw.description.trim() !== '' ? clean(it.raw.description) : null);

/* The number blocked, over a bar scaled by square root to the largest. */
function blockedBar(it, top) {
  if (it.blocked === null) return STRINGS.noValue;
  return h('span', { class: 'blk' }, fmtCount(it.blocked), it.blocked > 0 ? h('i', { style: 'width:' + Math.max(3, Math.round(Math.sqrt(it.blocked / top) * 100)) + '%' }) : null);
}

export function hooksList(doc) {
  const refMs = parseTime(doc.generated_at);
  const hk = doc.hooks;
  if (!hk || typeof hk !== 'object') return h('section', { class: 'block' }, h('h2', null, STRINGS.hooksHeading), h('p', null, STRINGS.hooksNone));
  const items = hookItems(doc).map((it) => Object.assign(it, { chip: it.verdict || 'none' }))
    .sort((a, b) => (b.blocked || 0) - (a.blocked || 0) || (a.name < b.name ? -1 : 1));
  const w = hk.window || {};
  const anyMeasured = items.some((it) => it.measured);
  const top = Math.max(1, ...items.map((it) => it.blocked || 0));
  // What happens next is said only where something might.
  const next = (it) => (['young', 'due', 'unknown'].includes(hookNext(it, weeksOf(w), refMs).key) ? h('span', { class: 'desc' }, nextStep(it, weeksOf(w), refMs)) : null);
  const rows = table([
    { label: STRINGS.colCheck, cls: 'name', sort: (it) => it.name, cell: (it) => [navLink(hashFor('hooks', idOf(it, items)), clean(it.name)),
      it.where === 'repo' ? h('span', { class: 'desc' }, STRINGS.hookRepoOnly(clean(shortRepo(it.repo)))) : null,
      describe(it) ? h('span', { class: 'desc' }, describe(it)) : null] },
    { label: STRINGS.colStatus, sort: (it) => it.verdict || '', cell: (it) => [hookVerdict(it), next(it)] },
    { label: STRINGS.colBlocked, sort: (it) => it.blocked, cell: (it) => blockedBar(it, top) },
    { label: STRINGS.colRuns, num: true, sort: (it) => (it.runs !== null ? it.runs : it.runsCounted), cell: runsCell },
    anyMeasured ? { label: STRINGS.colOverrides, num: true, sort: (it) => (it.measured ? it.overridden : -1), cell: overrides } : null,
    { label: STRINGS.colSince, cls: 'when extra', sort: (it) => it.since, cell: (it) => (it.since === null ? STRINGS.noValue : fmtDay(it.since, refMs)) }
  ].filter(Boolean), items, { cls: 'hooks', rowAttrs: (it) => ({ 'data-chip': it.chip }) });
  const policy = hk.policy || {};
  const p = (text) => h('p', null, text);
  return h('div', null, h('section', { class: 'block' }, h('h2', null, STRINGS.hooksHeading),
    w.from ? h('p', { class: 'note' }, STRINGS.hooksWindow(w.weeks, fmtDayKey(w.from, refMs), fmtDayKey(w.to, refMs))) : null,
    items.length ? [labelFilter(items, HOOK_RANK.concat('none'), Object.assign({ none: STRINGS.hookVerdictNone }, STRINGS.hookVerdicts), (k) => SWATCH[k] || 'none'), rows] : p(STRINGS.hooksNone),
    how(w.from ? p(STRINGS.hooksNote) : null,
      typeof policy.max_override_rate === 'number' ? p(STRINGS.hookRule(pct(policy.max_override_rate), weeksOf(w))) : null,
      items.length ? p(STRINGS.hookRunsNote) : null,
      items.length && !anyMeasured ? p(STRINGS.hookOverridesNote) : null,
      cloudNote(doc),
      Number.isInteger(hk.unlisted) && hk.unlisted > 0 ? p(STRINGS.hookUnlisted(hk.unlisted)) : null,
      hk.private_repos_shown ? p(STRINGS.hookPrivateFold) : null)),
  timesLine(doc, ['hooksLocal', 'hooksCi', 'hooksCloud']));
}

/* Whether cloud Claude Code sessions are in the counts, and how many runs of
   automated jobs are not, said wherever hook counts appear; null when the
   document has no hook totals. */
export function cloudNote(doc) {
  const c = cloudCounted(doc);
  if (c === null) return null;
  const from = doc.hooks && typeof doc.hooks.cloud_from === 'string' ? fmtDayKey(doc.hooks.cloud_from) : null;
  return h('p', { class: 'note' }, c ? STRINGS.hooksCloudFrom(from) : STRINGS.hooksCloudNotLong, ' ', doc.hooks.left_out);
}

/* One check's weeks, oldest first, summed over repos. */
export function checkWeeks(it) {
  const by = new Map();
  for (const u of it.use) {
    if (!by.has(u.week)) by.set(u.week, { week: u.week, localRuns: 0, localBlocked: 0, ciRuns: 0, ciBlocked: 0, cloudRuns: 0, cloudBlocked: 0, ciUnknown: false, overridden: null });
    const r = by.get(u.week);
    const s = u.surface === 'ci' || u.surface === 'cloud' ? u.surface : 'local';
    // A null count is unknown, not zero: the sum stays unknown.
    if (Number.isInteger(u.invocations)) r[s + 'Runs'] += u.invocations; else r[s + 'Unknown'] = true;
    r[s + 'Blocked'] += Number(u.blocked) || 0;
    if (Number.isInteger(u.overridden)) r.overridden = (r.overridden || 0) + u.overridden;
  }
  const out = Array.from(by.values());
  // A week with a CI block but no CI run count has unknown CI runs; one with
  // neither has none to show either, as CI rows exist only for red runs.
  for (const r of out) r.ciRuns = r.ciUnknown || !r.ciRuns ? null : r.ciRuns;
  return out.sort((a, b) => (a.week < b.week ? -1 : 1));
}

/* What the check's window totals hold beyond its published rows: the
   private repos the data counts but does not list (too few to show as a
   row), or null when nothing is held back. */
export function hiddenPrivate(it, w) {
  const t = it.raw.window_totals;
  if (!t || typeof t !== 'object' || !w || typeof w.from !== 'string') return null;
  let runs = 0, blocked = 0;
  for (const u of it.use) {
    if (u.week < w.from) continue;
    if (Number.isInteger(u.invocations)) runs += u.invocations;
    blocked += Number(u.blocked) || 0;
  }
  const r = Number.isInteger(t.invocations_counted) ? t.invocations_counted - runs : 0;
  const b = Number.isInteger(t.blocked) ? t.blocked - blocked : 0;
  return r > 0 || b > 0 ? { runs: Math.max(r, 0), blocked: Math.max(b, 0) } : null;
}

const fact = (label, value) => (value === null || value === undefined ? null : h('div', null, h('dt', null, label), h('dd', null, value)));

export function hookPage(doc, name) {
  const refMs = parseTime(doc.generated_at);
  const all = hookItems(doc);
  const it = all.find((x) => idOf(x, all) === name) || all.find((x) => x.name === name);
  const back = h('p', { class: 'back' }, navLink(hashFor('hooks'), STRINGS.back(STRINGS.hookBack)));
  if (!it) return h('div', null, back, h('p', null, STRINGS.hookNotFound));
  const weeks = checkWeeks(it);
  const win = (doc.hooks && doc.hooks.window) || {};
  const cloud = cloudCounted(doc) === true;
  const src = link(it.raw.source_url, STRINGS.hookSourceLink);
  const byRepo = new Map();
  for (const u of it.use) {
    const k = (u.repo || STRINGS.unknown) + '|' + u.surface;
    if (!byRepo.has(k)) byRepo.set(k, { repo: u.repo || STRINGS.unknown, surface: u.surface, runs: 0, blocked: 0 });
    const r = byRepo.get(k);
    r.runs = r.runs === null || !Number.isInteger(u.invocations) ? null : r.runs + u.invocations;
    r.blocked += Number(u.blocked) || 0;
  }
  const hidden = hiddenPrivate(it, doc.hooks && doc.hooks.window);
  const next = ['young', 'due', 'overridden', 'unknown'].includes(hookNext(it, weeksOf(win), refMs).key) ? nextStep(it, weeksOf(win), refMs) : null;
  // "4 blocked of 30 runs" for a surface; a CI week has no run count.
  const of = (blocked, runs) => (runs === null ? STRINGS.blockedOnly(fmtCount(blocked)) : STRINGS.blockedOf(fmtCount(blocked), fmtCount(runs)));
  const weekTable = weeks.length ? table([
    { label: STRINGS.colWeek, cls: 'name', sort: (w) => w.week, cell: (w) => fmtWeekStart(w.week, refMs) },
    { label: STRINGS.colLocal, sort: (w) => w.localBlocked, cell: (w) => of(w.localBlocked, w.localRuns) },
    { label: STRINGS.colCi, sort: (w) => w.ciBlocked, cell: (w) => of(w.ciBlocked, w.ciRuns) },
    cloud ? { label: STRINGS.colCloud, sort: (w) => w.cloudBlocked, cell: (w) => of(w.cloudBlocked, w.cloudRuns) } : null,
    it.measured ? { label: STRINGS.colOverrides, num: true, sort: (w) => w.overridden, cell: (w) => (w.overridden !== null ? fmtCount(w.overridden) : STRINGS.overridesNotCounted) } : null
  ].filter(Boolean), weeks.slice().reverse(), { cap: 12 }) : null;
  return h('div', null, back,
    h('div', { class: 'subject-head' }, h('h2', { class: 'title' }, clean(it.name)), hookVerdict(it)),
    h('p', { class: 'lead' }, describe(it) || STRINGS.hookEnforcesMissing), followLine(doc, 'hooks', it.name),
    h('div', { class: 'grid2' },
      h('section', null,
        h('p', { class: 'headline-num' }, STRINGS.hookAnswer(it.blocked === null ? null : fmtCount(it.blocked), it.runs === null ? null : fmtCount(it.runs), weeksOf(win))),
        hidden ? h('p', { class: 'note' }, STRINGS.hookPrivateHidden(hidden.runs > 0 ? fmtCount(hidden.runs) : null, fmtCount(hidden.blocked))) : null,
        it.measured ? null : how(h('p', null, STRINGS.hookOverridesNote))),
      h('section', null, h('dl', { class: 'facts' },
        fact(STRINGS.colWhere, [STRINGS.hookWhereLine(it.where, it.repo ? clean(it.repo) : null), src ? [' (', src, ')'] : null]),
        fact(STRINGS.colRuns, runsCell(it)),
        fact(STRINGS.colOverrides, overrides(it)),
        fact(STRINGS.colSince, it.since === null ? null : fmtDay(it.since, refMs)),
        fact(STRINGS.colNextStep, next)))),
    panel(STRINGS.hookByWeek, weeks.length ? [
      weekChart(weeks.map((w) => ({ label: fmtDayKey(w.week, refMs), short: fmtDayKey(w.week, refMs), a: w.localBlocked + (cloud ? w.cloudBlocked : 0), b: w.ciBlocked })),
        [cloud ? STRINGS.colLocalCloudBlocked : STRINGS.colLocalBlocked, STRINGS.colCiBlocked], STRINGS.hookByWeek, STRINGS.weekTitles.hooks, [STRINGS.weekDefs.local, STRINGS.weekDefs.ci]),
      fold(STRINGS.hookWeekTable, [weekTable, cloudNote(doc)])] : null),
    panel(STRINGS.hookByRepo, byRepo.size ? table([
      { label: STRINGS.colRepo, cls: 'name', sort: (r) => r.repo, cell: (r) => [h('span', { title: clean(r.repo) }, clean(shortRepo(r.repo))), h('span', { class: 'desc' }, r.surface)] },
      { label: STRINGS.colRuns, num: true, sort: (r) => (r.runs === null ? -1 : r.runs), cell: (r) => (r.runs === null ? STRINGS.runsNotCounted : fmtCount(r.runs)) },
      { label: STRINGS.colBlocked, num: true, sort: (r) => r.blocked, cell: (r) => fmtCount(r.blocked) }
    ], Array.from(byRepo.values()).sort((a, b) => (b.runs === null ? -1 : b.runs) - (a.runs === null ? -1 : a.runs) || b.blocked - a.blocked), { cap: 12 }) : null),
    timesLine(doc, ['hooksLocal', 'hooksCi', 'hooksCloud']));
}
