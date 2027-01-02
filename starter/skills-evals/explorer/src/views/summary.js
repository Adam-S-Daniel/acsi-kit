/* The front page's three figures and latest changes, and when each source was
   read. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, fmtCount, fmtUtcDay, fmtDay, fmtDayKey, fmtTime, etDayKey, dayKeyOf } from '../core/format.js';
import { h, link } from '../core/h.js';
import { skillItems, sectionItems, wholeGuidance } from '../core/items.js';
import { hookTile } from '../core/hooks.js';
import { hashFor } from '../core/route.js';
import { term } from '../core/terms.js';
import { tile, srcTip, navLink, sourceTimes, TIME_KEYS, barHeight } from './bits.js';
import { changeRows, changeName } from './changes.js';
import { has } from '../core/util.js';

/* A fold (shut by default) listing every dated source grouped by its display-zone
   day, newest day first. What the build itself read (removal PRs, the lesson
   funnel, fixture checks) is one more source, dated by the build time. `url` is
   the data file, named with the commits it was built from. */
export function asOfLine(doc, refMs, url) {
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
  const src = doc.source || {};
  const short = (x) => (/^[0-9a-f]{7,40}$/.test(String(x || '')) ? String(x).slice(0, 12) : STRINGS.unknown);
  return h('div', { class: 'asof' },
    h('details', { class: 'asof-times' }, h('summary', null, STRINGS.timesFold), h('ul', { class: 'src' }, rows),
      url ? h('p', { class: 'src' }, STRINGS.dataFile(url), src.repository ? ' ' + STRINGS.source(clean(src.repository), short(src.repository_commit), short(src.results_commit)) : null) : null));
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
      h('span', { class: 'wb', style: barHeight(w.blocked, top) }),
      h('span', { class: 'wd' }, w.partial ? STRINGS.hooksSoFarWord : fmtUtcDay(Date.parse(w.week), refMs)))));
}

function hooksTile(doc, tip, refMs, lead) {
  const t = hookTile(doc, 6);
  if (!t) return tile({ label: STRINGS.tileHooks, lead, href: hashFor('hooks'), tip, value: STRINGS.noValue, note: STRINGS.tileStoppedNone });
  const last = t.last;
  return tile({ label: STRINGS.tileHooks, lead, href: hashFor('hooks'), tip,
    value: last ? fmtCount(last.blocked) : STRINGS.noValue,
    note: [
      h('span', { class: 'lede' }, last ? STRINGS.hooksLastWeek(fmtUtcDay(Date.parse(last.week), refMs), fmtCount(last.local), fmtCount(last.ci), t.cloud ? fmtCount(last.cloud) : null) : STRINGS.hooksNoFullWeek),
      hookBars(t, refMs),
      h('span', { class: 'fine' }, STRINGS.hooksSoFar(fmtCount(t.now.blocked), t.days), ' ', t.cloud ? null : STRINGS.hooksCloudNot)] });
}

function guidanceTile(doc, tip, lead) {
  const whole = wholeGuidance(doc);
  const g = whole.pooled.all.gain;
  const secs = sectionItems(doc);
  const counts = {};
  secs.forEach((s) => { counts[s.chip] = (counts[s.chip] || 0) + 1; });
  const parts = STRINGS.chipOrder.filter((k) => counts[k]).map((k) => ({ key: k, n: counts[k], label: STRINGS.chips[k], rule: STRINGS.chipRules[k] }));
  const models = whole.pooled.models.length;
  return tile({ label: STRINGS.tileGuidance, lead, href: hashFor('guidance'), tip,
    value: g === null || !isFinite(g) ? STRINGS.noValue : [(Math.round(g * 100) >= 0 ? '+' : '−') + Math.abs(Math.round(g * 100)), h('span', { class: 'unit' }, STRINGS.ptsUnit)],
    note: [
      h('span', { class: 'lede' }, g === null || !isFinite(g) ? STRINGS.guidanceNoRuns : STRINGS.guidanceGainLine(fmtCount(whole.pooled.all.n), models)),
      stateBar(parts, STRINGS.sectionsBarAria(secs.length)),
      h('span', { class: 'fine' }, STRINGS.sectionsOf(secs.length))] });
}

/* The three figures. `kinds` (the story's words)
   puts what each kind of fix is above its figure. */
export function figures(doc, kinds) {
  const lead = (k) => kinds && kinds[k].text;
  const refMs = parseTime(doc.generated_at);
  const tip = srcTip(STRINGS.srcDoc, refMs);
  const tested = skillItems(doc).filter((s) => s.raw.status === 'covered' || s.pooled.all.n > 0);
  const evaluated = tested.filter((s) => s.pooled.all.n > 0 || s.raw.verdict);
  const all = Array.isArray(doc.skills) ? doc.skills.filter(Boolean).length : tested.length;
  return h('div', { class: 'tiles' }, hooksTile(doc, tip, refMs, lead('check')),
    tile({ label: STRINGS.tileSkills, lead: lead('skill'), href: hashFor('skills'), tip,
      value: evaluated.length ? fmtCount(evaluated.filter((s) => s.chip === 'helps').length) : STRINGS.noValue,
      note: [h('span', { class: 'lede' }, evaluated.length ? STRINGS.skillsHelpLine(evaluated.length) : STRINGS.skillsNone),
        stateBar(skillStateCounts(doc, tested), STRINGS.skillsBarAria(all)) || STRINGS.skillStatesAll,
        h('span', { class: 'fine' }, STRINGS.skillsOf(all))] }),
    guidanceTile(doc, tip, lead('guidance')));
}

/* The newest `n` changes, one line each. */
export function latestChanges(doc, n) {
  const refMs = parseTime(doc.generated_at);
  const rows = changeRows(doc).slice(0, n);
  return rows.length ? [h('ul', { class: 'feed' }, rows.map((r) => h('li', null, changeName(r),
    h('span', { class: 't' }, fmtDay(r.when, refMs)), h('span', { class: 'w' }, r.why)))),
  h('p', { class: 'more' }, navLink(hashFor('changes'), STRINGS.frontAllChanges))] : null;
}
