/* One route's content on the private dashboard: Today, Activity, Private use
   and cost, Setup, a private skill's page, and the short page for what moved to the
   ACSI Explorer. */
import { STRINGS, useEvalMode } from '../core/strings.js';
import { fmtDateTime, parseTime, clean } from '../core/format.js';
import { useRates } from '../core/points.js';
import { indexDoc } from '../core/terms.js';
import { glossOf, TERMS, GLOSSARY } from '../core/glosses.js';
import { h } from '../core/h.js';
import { skillItems, purposeOf } from '../core/items.js';
import { hashFor } from '../core/route.js';
import { skillList } from '../core/util.js';
import { guard, panel, fold, navLink } from '../views/bits.js';
import { subjectPage } from '../views/subject.js';
import { subjectList } from '../views/cards.js';
import { searchItems, searchView } from '../views/search.js';
import { outLink } from './explorer.js';
import { P } from './strings.js';

/* The link every page carries in its top bar: the Explorer's front page. */
export const barLink = (ext) => h('span', { class: 'to-explorer' }, outLink(ext.explorer(), '', P.toExplorer));

const privateSkills = (doc) => skillList(doc).filter((s) => s && s.private === true);

/* Private-skill results, tested ones in the usual table, the rest by name. */
export function privateSkillsPanel(doc) {
  const all = privateSkills(doc);
  if (!all.length) return null;
  const items = skillItems(Object.assign({}, doc, { skills: all }));
  const listed = new Set(items.map((i) => i.name));
  const rest = all.filter((s) => !listed.has(String(s.name)));
  return panel(P.privateSkills, [
    items.length ? subjectList(items, 'skills', parseTime(doc.generated_at)) : null,
    rest.length ? [h('p', { class: 'note' }, P.privateUntested), h('ul', { class: 'plain' }, rest.map((s) => h('li', null, navLink(hashFor('skills', s.name), clean(s.name)))))] : null]);
}

function movedView(base, hash) {
  return h('div', null, h('h1', { class: 'group-title' }, P.movedHeading),
    h('p', null, P.movedText, base ? [' ', outLink(base, hash, P.movedOpen)] : null));
}

function activityView(ext) {
  const body = [guard(P.syH, () => ext.standingYes()), guard(P.routinesTable, () => ext.opsTop()), guard(P.runsHeading, () => ext.runs()),
    guard(P.prsHeading, () => ext.prs()), guard(P.issuesHeading, () => ext.issues()), guard(null, () => ext.opsBottom())].flat().filter(Boolean);
  return body.length ? body : h('p', null, P.activityEmpty);
}

function useAndCost(doc, ext) {
  const body = [guard(P.costHeading, () => ext.cost(doc)), guard(P.conversionHeading, () => ext.costPanels(doc)),
    guard(P.useHeading, () => ext.impactUse()), guard(P.modelsHeading, () => ext.models()),
    guard(P.privateSkills, () => privateSkillsPanel(doc))].flat().filter(Boolean);
  return body.length ? body : h('p', null, P.privateEmpty);
}

/* The dashboard's own clock, at the foot of a page that shows its datasets. */
function snapshotLine(ext) {
  const ms = ext.snapshot();
  return isFinite(ms) ? h('p', { class: 'src times-line' }, STRINGS.timesLine(P.snapshotTime + ' ' + fmtDateTime(ms))) : null;
}

/* opts: { ext (private/views.js makeExt), url, notice, search, onFilter, onClear }. */
export function renderPrivate(doc, route, opts) {
  const o = opts || {};
  const ext = o.ext;
  useEvalMode(doc);
  useRates(doc);
  indexDoc(doc, purposeOf, glossOf);
  const ctx = { doc, route, url: o.url, onFilter: o.onFilter, onClear: o.onClear, back: { href: hashFor('private'), label: P.tabs.private } };
  const q = o.search;
  if (q && (q.text || q.registry || q.verdict || q.model || q.stakes)) {
    const mine = { generated_at: doc.generated_at, alerts: doc.alerts, roster: doc.roster, skills: privateSkills(doc) };
    return h('div', null, searchView(searchItems(mine, ext.searchExtra()), q, ctx));
  }
  const base = ext.explorer();
  let title = null, body, foot = null;
  if (route.name === 'activity') {
    title = P.tabs.activity;
    body = activityView(ext);
    foot = snapshotLine(ext);
  } else if (route.name === 'private') {
    title = P.tabs.private;
    body = useAndCost(doc, ext);
    foot = [snapshotLine(ext), h('p', { class: 'note utc-note' }, STRINGS.utcNote)];
  } else if (route.name === 'setup') {
    title = P.tabs.setup;
    body = guard(null, () => ext.setup());
    foot = snapshotLine(ext);
  } else if (route.name === 'skills') {
    if (privateSkills(doc).some((s) => s.name === route.id)) body = subjectPage(doc, 'skills', route.id, ctx);
    else body = ext.loadingPrivate() ? h('p', null, P.loadingPrivate) : movedView(base, hashFor('skills', route.id));
  } else if (route.name === 'moved') body = movedView(base, route.id);
  else body = ext.needs(ctx);
  return h('div', null,
    title ? h('h1', { class: 'group-title' }, title) : null,
    ext.banner(),
    base === null ? h('p', { class: 'note unlinked' }, P.unlinked) : null,
    o.notice ? h('p', { class: 'panel failure' }, o.notice) : null,
    body,
    h('div', { class: 'foot' }, fold(STRINGS.glossaryHeading, h('dl', { class: 'gloss' }, GLOSSARY.map((k) => [h('dt', null, TERMS[k].label), h('dd', null, TERMS[k].text)]))), foot));
}
