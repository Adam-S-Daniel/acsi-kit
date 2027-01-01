/* One route's content for one document: the front page, the subject lists and
   pages, and the other groups, each under the question it answers and over the
   word list. */
import { STRINGS, useEvalMode } from '../core/strings.js';
import { parseTime } from '../core/format.js';
import { useRates } from '../core/points.js';
import { h } from '../core/h.js';
import { skillItems, sectionItems, wholeGuidance, purposeOf, usesOf } from '../core/items.js';
import { groupOf, GROUPS, hashFor } from '../core/route.js';
import { DEFAULT_DATA_URL } from '../adapters/web.js';
import { wholeView } from './whole.js';
import { subjectList } from './cards.js';
import { coverageView } from './coverage.js';
import { alertsView } from './alerts.js';
import { hooksList, hookPage } from './hooks.js';
import { modelsView } from './pairs.js';
import { subjectPage } from './subject.js';
import { changesView } from './changes.js';
import { evolutionView } from './evolution.js';
import { impactView } from './impact.js';
import { opsView } from './ops.js';
import { searchItems, searchView } from './search.js';
import { navLink, how, timesLine, fold } from './bits.js';
import { fmtUtcDay } from '../core/format.js';
import { indexDoc } from '../core/terms.js';
import { glossOf, TERMS, GLOSSARY } from '../core/glosses.js';

/* How many tested skills had no real-work use in the census window: the ones
   whose count is 0. Nothing without a census. */
function unusedSkills(items, u, refMs) {
  const have = items.filter((i) => usesOf(i.raw.usage) !== null);
  if (!u || !have.length) return null;
  const none = have.filter((i) => usesOf(i.raw.usage) === 0).length;
  return h('p', null, STRINGS.unusedLine(none, have.length, fmtUtcDay(parseTime(u.from), refMs), fmtUtcDay(parseTime(u.to), refMs), cloudFrom(u, refMs)));
}

/* The day cloud skill uses are counted from, or null when the census counts
   none (an older document has no `cloud`). */
function cloudFrom(u, refMs) {
  const c = u && u.cloud;
  return c && c.from && Number.isFinite(parseTime(c.from)) ? fmtUtcDay(parseTime(c.from), refMs) : null;
}

/* The Skills or the Guidance list: one table row per subject, the coverage and
   that kind's alerts. */
export function buildPage(doc, mode, opts) {
  const o = opts || {};
  const refMs = parseTime(doc.generated_at);
  if (mode === 'guidance') {
    const items = sectionItems(doc);
    return h('div', null,
      h('section', null, h('h2', null, STRINGS.sectionsHeading),
        items.length ? subjectList(items, 'guidance', refMs) : h('p', null, STRINGS.noCards)),
      wholeView(wholeGuidance(doc), refMs),
      coverageView(doc, mode), alertsView(doc, mode, true), timesLine(doc, ['runs']));
  }
  const items = skillItems(doc);
  const u = doc.usage;
  return h('div', null,
    h('section', null, h('h2', null, STRINGS.skillsHeading),
      items.length ? subjectList(items, 'skills', refMs) : h('p', null, STRINGS.noCards),
      how(u && typeof u.sessions_scanned === 'number' ? h('p', null, STRINGS.usageNote(u.sessions_scanned.toLocaleString('en-US'), cloudFrom(u, refMs))) : null,
        unusedSkills(items, u, refMs))),
    coverageView(doc, mode), alertsView(doc, mode, true), timesLine(doc, ['runs', 'coverage', 'usage']));
}

/* The front page (front.js), set by the entries. */
let front = () => null;
export function useFront(view) { front = view; }

function subNav(current) {
  return h('nav', { class: 'subnav', 'aria-label': STRINGS.subNavLabel }, GROUPS.results.map((name) =>
    navLink(hashFor(name), STRINGS.subTabs[name], { id: 'sub-' + name, 'aria-current': name === current ? 'page' : null })));
}

function isSearching(q) {
  return !!(q && (q.text || q.registry || q.verdict || q.model || q.stakes));
}

/* The routes that count days or weeks in UTC and say so once, at the foot. */
export const UTC_ROUTES = ['summary', 'hooks', 'spend'];
/* The skills and guidance lists show the usage census window by its UTC day edges; their pages draw the per-day run chart. */
export const usesUtcDays = (route) => UTC_ROUTES.includes(route.name) || ['skills', 'guidance'].includes(route.name);

/* opts: { url, notice, search, onFilter, onClear }. */
export function renderRoute(doc, route, opts) {
  const o = opts || {};
  useEvalMode(doc);
  useRates(doc);
  indexDoc(doc, purposeOf, glossOf);
  const ctx = { doc, route, url: o.url || DEFAULT_DATA_URL, onFilter: o.onFilter, onClear: o.onClear };
  if (isSearching(o.search)) return h('div', null, searchView(searchItems(doc), o.search, ctx));
  const group = groupOf(route.name), words = doc.tour && doc.tour.words;
  const lead = words && words.pages[group];
  let body;
  switch (route.name) {
    case 'hooks': body = route.id ? hookPage(doc, route.id) : hooksList(doc); break;
    case 'skills': body = route.id ? subjectPage(doc, 'skills', route.id, ctx) : buildPage(doc, 'skills', o); break;
    case 'guidance': body = route.id ? subjectPage(doc, 'guidance', route.id, ctx) : buildPage(doc, 'guidance', o); break;
    case 'models': body = modelsView(doc); break;
    case 'changes': body = changesView(doc, ctx); break;
    case 'evolution': body = evolutionView(doc); break;
    case 'spend': body = impactView(doc); break;
    case 'activity': body = opsView(doc); break;
    default: body = front(doc, ctx);
  }
  return h('div', null,
    // The front page and a subject's own page bring their own title.
    route.name === 'summary' || route.id && group === 'results' ? null : [h('h1', { class: 'group-title' }, STRINGS.groups[group]), lead ? h('p', { class: 'lead' }, lead) : null],
    group === 'results' && !route.id ? subNav(route.name) : null,
    o.notice ? h('p', { class: 'panel failure' }, o.notice) : null,
    body,
    h('div', { class: 'foot' }, fold(STRINGS.glossaryHeading, h('dl', { class: 'gloss' }, GLOSSARY.map((k) => [h('dt', null, TERMS[k].label), h('dd', null, TERMS[k].text)]))),
      usesUtcDays(route) ? h('p', { class: 'note utc-note' }, route.name === 'spend' ? STRINGS.utcNoteSpend : STRINGS.utcNote) : null));
}
