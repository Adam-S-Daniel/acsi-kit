/* The public front page: what the guidance does for Claude, every evaluated
   skill and section in one picture, the three figures and the latest changes. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, fmtCount, fmtUtcDay, fmtDay, fmtDayKey, fmtTime, etDayKey, dayKeyOf, friendlyModel } from '../core/format.js';
import { h, link } from '../core/h.js';
import { skillItems, sectionItems, wholeGuidance } from '../core/items.js';
import { hookTile } from '../core/hooks.js';
import { hashFor } from '../core/route.js';
import { term } from '../core/terms.js';
import { tile, srcTip, panel, navLink, sourceTimes, TIME_KEYS } from './bits.js';
import { trendingView } from './trending.js';
import { changeRows, KIND_ROUTE } from './changes.js';
import { rangeRows, gainField, fieldItems, shareOf } from './gain.js';
import { poolRuns, sharesOf } from '../core/stats.js';
import { has, guidanceSections } from '../core/util.js';

/* A fold (shut by default) listing every dated source grouped by its display-zone
   day, newest day first. What the build itself read (removal PRs, the lesson
   funnel, fixture checks) is one more source, dated by the build time. */
export function asOfLine(doc, refMs) {
  // Grouped by calendar day key: a display-zone day for a timed source, the
  // source's own day for one dated by a day only (lessons). Newest day first;
  // within a day, newest time first and day-only sources last.
  const times = sourceTimes(doc, TIME_KEYS);
  if (isFinite(refMs)) times.push({ key: 'build', label: STRINGS.timesAtBuildList, ms: refMs, day: false });
  const groups = new Map();
  for (const t of times) {
    const key = t.day ? dayKeyOf(t.ms) : etDayKey(t.ms);
    if (!key) continue;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(t);
  }
  const rows = Array.from(groups.keys()).sort().reverse().map((key) => {
    const items = groups.get(key).sort((a, b) => (a.day - b.day) || (b.ms - a.ms));
    return h('li', null, h('b', null, fmtDayKey(key, refMs)), ' ' + items.map((t) => (t.day ? t.label : t.label + ' ' + fmtTime(t.ms))).join(' \u00b7 '));
  });
  return h('div', { class: 'asof' },
    h('details', { class: 'asof-times' }, h('summary', null, STRINGS.timesFold), h('ul', { class: 'src' }, rows)));
}

/* Every skill's state, counted: [{key, n, label}] in chip order, then the
   untested ones (left out on purpose, not yet tested). */
export function skillStateCounts(doc, tested) {
  const counts = {};
  tested.forEach((s) => { counts[s.chip] = (counts[s.chip] || 0) + 1; });
  const out = STRINGS.chipOrder.filter((k) => counts[k]).map((k) => ({ key: k, n: counts[k], label: STRINGS.chips[k], rule: STRINGS.chipRules[k] }));
  const listed = Array.isArray(doc.skills) ? doc.skills.filter(Boolean) : [];
  const testedNames = new Set(tested.map((s) => s.name));
  const rest = { skipped: 0, gap: 0 };
  listed.forEach((s) => { if (!testedNames.has(String(s.name)) && has(rest, s.status)) rest[s.status] += 1; });
  for (const k of Object.keys(rest)) {
    if (rest[k]) out.push({ key: k, n: rest[k], label: STRINGS.skillStateExtra[k], rule: STRINGS.skillStateDefs[k] });
  }
  return out;
}

/* A bar split by state, then a legend whose names are definition buttons. */
export function stateBar(parts, aria) {
  const total = parts.reduce((a, p) => a + p.n, 0);
  if (!total) return null;
  return h('span', { class: 'statebar' },
    h('span', { class: 'sbar', role: 'img', 'aria-label': aria }, parts.map((p) =>
      h('span', { class: 'sb ' + p.key, style: 'flex-grow:' + p.n }))),
    h('span', { class: 'legend-mini' }, parts.map((p) =>
      h('span', { class: 'li' }, h('span', { class: 'sw ' + p.key, 'aria-hidden': 'true' }), h('b', null, fmtCount(p.n)), ' ',
        term(p.label.toLowerCase(), p.rule, { title: p.label })))));
}

/* Blocked commits and pushes by week, the week in progress drawn apart. */
function hookBars(t, refMs) {
  const top = Math.max(1, ...t.weeks.map((w) => w.blocked));
  return h('span', { class: 'weekbars', role: 'img', 'aria-label': STRINGS.hooksBarsAria(t.weeks.map((w) => fmtUtcDay(Date.parse(w.week), refMs) + ' ' + w.blocked + (w.partial ? ' ' + STRINGS.hooksSoFarWord : '')).join(', ')) },
    t.weeks.map((w) => h('span', { class: 'wk' + (w.partial ? ' partial' : '') },
      h('span', { class: 'wn' }, fmtCount(w.blocked)),
      // Square root, so one bad week does not flatten every other bar.
      h('span', { class: 'wb', style: 'height:' + (w.blocked ? Math.max(8, Math.round(100 * Math.sqrt(w.blocked / top))) : 0) + '%' }),
      h('span', { class: 'wd' }, w.partial ? STRINGS.hooksSoFarWord : fmtUtcDay(Date.parse(w.week), refMs)))));
}

function hooksTile(doc, tip, refMs) {
  const t = hookTile(doc, 6);
  if (!t) return tile({ label: STRINGS.tileHooks, href: hashFor('hooks'), tip, value: STRINGS.noValue, note: STRINGS.tileStoppedNone });
  const last = t.last;
  return tile({ label: STRINGS.tileHooks, href: hashFor('hooks'), tip,
    value: last ? fmtCount(last.blocked) : STRINGS.noValue,
    note: [
      h('span', { class: 'lede' }, last ? STRINGS.hooksLastWeek(fmtUtcDay(Date.parse(last.week), refMs), fmtCount(last.local), fmtCount(last.ci), t.cloud ? fmtCount(last.cloud) : null) : STRINGS.hooksNoFullWeek),
      hookBars(t, refMs),
      h('span', { class: 'fine' }, STRINGS.hooksSoFar(fmtCount(t.now.blocked), t.days), ' ', t.cloud ? null : STRINGS.hooksCloudNot)] });
}

function guidanceTile(doc, tip) {
  const whole = wholeGuidance(doc);
  const g = whole.pooled.all.gain;
  const secs = sectionItems(doc);
  const counts = {};
  secs.forEach((s) => { counts[s.chip] = (counts[s.chip] || 0) + 1; });
  const parts = STRINGS.chipOrder.filter((k) => counts[k]).map((k) => ({ key: k, n: counts[k], label: STRINGS.chips[k], rule: STRINGS.chipRules[k] }));
  const models = whole.pooled.models.length;
  return tile({ label: STRINGS.tileGuidance, href: hashFor('guidance'), tip,
    value: g === null || !isFinite(g) ? STRINGS.noValue : [(Math.round(g * 100) >= 0 ? '+' : '−') + Math.abs(Math.round(g * 100)), h('span', { class: 'unit' }, STRINGS.ptsUnit)],
    note: [
      h('span', { class: 'lede' }, g === null || !isFinite(g) ? STRINGS.guidanceNoRuns : STRINGS.guidanceGainLine(fmtCount(whole.pooled.all.n), models)),
      stateBar(parts, STRINGS.sectionsBarAria(secs.length)),
      h('span', { class: 'fine' }, STRINGS.sectionsOf(secs.length))] });
}

/* The three figures, the same on both front pages. */
export function figures(doc) {
  const refMs = parseTime(doc.generated_at);
  const tip = srcTip(STRINGS.srcDoc, refMs);
  const tested = skillItems(doc).filter((s) => s.raw.status === 'covered' || s.pooled.all.n > 0);
  const all = Array.isArray(doc.skills) ? doc.skills.filter(Boolean).length : tested.length;
  return h('div', { class: 'tiles' }, hooksTile(doc, tip, refMs),
    tile({ label: STRINGS.tileSkills, href: hashFor('skills'), tip,
      value: fmtCount(tested.filter((s) => s.chip === 'helps').length),
      note: [h('span', { class: 'lede' }, STRINGS.skillsHelpLine(tested.length)),
        stateBar(skillStateCounts(doc, tested), STRINGS.skillsBarAria(all)) || STRINGS.skillStatesAll,
        h('span', { class: 'fine' }, STRINGS.skillsOf(all))] }),
    guidanceTile(doc, tip));
}

/* The newest `n` changes, one line each. */
export function latestChanges(doc, extra, n) {
  const refMs = parseTime(doc.generated_at);
  const rows = changeRows(doc, extra).slice(0, n);
  return rows.length ? [h('ul', { class: 'feed' }, rows.map((r) => h('li', null,
    h('span', null, STRINGS.changeKinds[r.kind] + ': ', r.subject ? navLink(hashFor(KIND_ROUTE[r.kind], r.subject), clean(r.subject)) : r.pr ? link(r.pr.url, clean(r.pr.title)) : STRINGS.noValue),
    h('span', { class: 't' }, fmtDay(r.when, refMs)), h('span', { class: 'w' }, r.why)))),
  h('p', { class: 'more' }, navLink(hashFor('changes'), STRINGS.frontAllChanges))] : null;
}

/* The share of checks passed on the models the evals use now, said apart when
   it gains less than every model pooled: the headline must not hide it. */
function nowLine(doc, all) {
  const arms = doc.roster && Array.isArray(doc.roster.arms) ? doc.roster.arms.map((a) => a && a.model).filter(Boolean) : [];
  const secs = guidanceSections(doc).filter(Boolean);
  const runs = secs.flatMap((x) => (Array.isArray(x.runs) ? x.runs : []).filter((r) => r && arms.includes(r.model)));
  const s = sharesOf(poolRuns(runs, 'whole', parseTime(doc.generated_at), arms).all, 'whole');
  if (!s || shareOf(s.w) - shareOf(s.o) >= shareOf(all.w) - shareOf(all.o)) return null;
  const refMs = parseTime(doc.generated_at);
  const n = secs.filter((x) => sharesOf(poolRuns((x.runs || []).filter((r) => r && arms.includes(r.model)), 'whole', refMs, arms).all, 'whole')).length;
  return h('p', null, STRINGS.frontNow(arms.map(friendlyModel).join(STRINGS.frontAnd), fmtCount(s.w.p), fmtCount(s.w.t), fmtCount(s.o.p), fmtCount(s.o.t), n));
}

export function summaryView(doc) {
  const whole = wholeGuidance(doc);
  const all = sharesOf(whole.pooled.all, 'whole');
  const models = whole.pooled.models.map((m) => ({ name: friendlyModel(m.model).replace(/^Claude /, ''), s: sharesOf(m, 'whole') })).filter((r) => r.s);
  const whole100 = (x) => Math.round(shareOf(x) * 100) + '%';
  return h('div', null,
    h('div', { class: 'grid2' },
      h('div', null, h('h1', null, all ? STRINGS.frontHead(whole100(all.w), whole100(all.o)) : STRINGS.frontHeadNone),
        h('p', { class: 'lead' }, STRINGS.frontLead), all ? nowLine(doc, all) : null),
      models.length ? h('div', null, h('p', { class: 'chart-title' }, STRINGS.frontModels), rangeRows(models)) : null),
    panel(STRINGS.fieldHeading, [h('p', { class: 'note' }, STRINGS.fieldNote), gainField([
      { name: STRINGS.tileSkills, href: hashFor('skills'), rows: fieldItems(skillItems(doc), 'skills') },
      { name: STRINGS.tileGuidance, href: hashFor('guidance'), rows: fieldItems(sectionItems(doc), 'guidance') }])]),
    panel(STRINGS.frontFigures, figures(doc)),
    panel(STRINGS.frontLately, latestChanges(doc, [], 6)),
    trendingView(doc, 'all'),
    asOfLine(doc, parseTime(doc.generated_at)));
}
