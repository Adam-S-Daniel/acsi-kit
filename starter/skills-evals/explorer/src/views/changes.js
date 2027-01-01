/* Changes: what the loop changed, newest first, with the reason, then the
   rest of the loop's own record (trending toward removal, where lessons went,
   fixture requests, lesson proposals). The list is built from facts the
   document already holds: the loop's merged pull requests, the removed-skill
   and removed-section lists, and the checks and sections agents made. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, fmtDay, fmtCount } from '../core/format.js';
import { h, link } from '../core/h.js';
import { hashFor } from '../core/route.js';
import { panel, fold, navLink, timesLine, guard } from './bits.js';
import { LOOP_KINDS, isLoopPull, funnelView, fixtureRequestsFold } from './loop.js';
import { lessonsView } from './lessons.js';
import { trendingView } from './trending.js';

export const CHANGE_DAYS = 30;
const DAY_MS = 86400000;
export const KIND_ROUTE = { newSkill: 'skills', editSkill: 'skills', removeSkill: 'skills', removeSection: 'guidance', editGuidance: 'guidance', newSection: 'guidance', newCheck: 'hooks' };
export const REMOVALS = ['removeSkill', 'removeSection'];

/* What kind of change a loop pull request is: by its head branch when the
   document carries one (the lasting rule; a branch that matches no kind is no
   loop change whatever its title says), else by the title the gate gives it. */
export function pullKind(p) {
  const byRef = typeof p.head_ref === 'string';
  const hit = LOOP_KINDS.find((k) => (byRef ? k.branch.test(p.head_ref) : k.title.test(String(p.title || ''))));
  return hit ? hit.kind : null;
}

/* The skill or section a loop pull request is about, read from its title. */
export function pullSubject(p) {
  const t = String(p.title || '').replace(/`/g, '');
  const m = /^New skill: (\S+)/.exec(t) || /^Proposed (\S+) (?:SKILL\.md|guidance) edit/.exec(t) || /^Improve (\S+)/.exec(t) || /^Trim (\S+)/.exec(t)
    || /^Remove (?:skill )?(?:[\w.-]+\/)?([\w.-]+): /.exec(t) || /^Retire (?:skill|guidance section) ([\w.-]+?):?(?: |$)/.exec(t);
  return m ? m[1] : null;
}

/* One sentence for why a removal happened, from the reason its pull request
   title gives; the generic one when there is no title to read. */
function removalWhy(kind, title) {
  const W = STRINGS.changeWhy;
  if (kind === 'removeSection') return W.removeSection;
  if (/: unused/.test(title || '')) return W.removeUnused;
  if (/no (marginal )?benefit/.test(title || '')) return W.removeNoBenefit;
  if (/: retire verdict/.test(title || '')) return W.removeRetireVerdict;
  return W.removeSkill;
}

const num = (v) => (Number.isInteger(v) ? v : 0);
/* A check's runs are null when CI ran it: CI counts only its blocks, so the
   counted runs are a floor and blocks alone still show that it ran. */
export function checkWhy(m) {
  const W = STRINGS.changeWhy, blocked = num(m && m.blocked);
  if (m && Number.isInteger(m.runs) && m.runs > 0) return W.checkRan(fmtCount(m.runs), fmtCount(blocked));
  const counted = num(m && m.runs_counted);
  if (counted) return W.checkRanAtLeast(fmtCount(counted), fmtCount(blocked));
  return blocked ? W.checkCiBlocked(fmtCount(blocked)) : W.checkNew;
}

/* The rows of the list, newest first: { kind, when, subject, why, pr, undo }.
   `extra` is more pull requests in the document's own shape, which the private
   build adds from its live reads; one already listed (same address) is skipped.
   The window is the last CHANGE_DAYS before the document; every removal is
   kept, so the removals-only view is the whole history. */
export function changeRows(doc, extra) {
  const refMs = parseTime(doc.generated_at);
  const since = isFinite(refMs) ? refMs - CHANGE_DAYS * DAY_MS : -Infinity;
  const a = doc.activity;
  const seen = new Set();
  const pulls = (a && Array.isArray(a.pulls) ? a.pulls : []).concat(Array.isArray(extra) ? extra : [])
    .filter((p) => p && typeof p === 'object' && isLoopPull(p) && p.state === 'merged' && !seen.has(p.url) && seen.add(p.url));
  const lessons = (doc.lessons && Array.isArray(doc.lessons.items) ? doc.lessons.items : []).filter((l) => l && l.kind === 'new-skill');
  const rows = [];
  const claimed = new Set();
  const removed = [['removeSkill', doc.removed_skills, 'name'], ['removeSection', doc.guidance && doc.guidance.removed, 'id']]
    .flatMap(([kind, list, key]) => (Array.isArray(list) ? list : []).filter((r) => r && typeof r[key] === 'string' && typeof r.date === 'string')
      .map((r) => ({ kind, subject: r[key], date: r.date, undo: r.reverse_url })));
  for (const r of removed) {
    const pr = pulls.find((p) => pullKind(p) === r.kind && pullSubject(p) === r.subject);
    if (pr) claimed.add(pr.url);
    rows.push({ kind: r.kind, when: parseTime(r.date + 'T12:00:00Z'), subject: r.subject, why: removalWhy(r.kind, pr && pr.title), pr: pr || null, undo: r.undo });
  }
  for (const p of pulls) {
    const kind = pullKind(p);
    const when = parseTime(p.merged_at);
    if (!kind || claimed.has(p.url) || !(when >= since)) continue;
    const subject = pullSubject(p);
    let why;
    if (kind === 'newSkill') {
      const l = lessons.find((x) => x.subject === subject);
      why = l && Number.isInteger(l.evidence_count) ? STRINGS.changeWhy.newSkillLessons(fmtCount(l.evidence_count)) : STRINGS.changeWhy.newSkill;
    } else if (REMOVALS.includes(kind)) why = removalWhy(kind, p.title);
    else why = STRINGS.changeWhy[kind];
    rows.push({ kind, when, subject, why, pr: p, undo: null });
  }
  // Checks and sections an agent or the loop made have no pull request in the
  // document; a skill is listed here only when no new-skill pull request is.
  const made = doc.agent_made && Array.isArray(doc.agent_made.items) ? doc.agent_made.items : [];
  const listedSkills = new Set(rows.filter((r) => r.kind === 'newSkill').map((r) => r.subject));
  for (const i of made) {
    if (!i || (i.origin !== 'agent' && i.origin !== 'loop') || typeof i.id !== 'string') continue;
    const when = parseTime(i.created);
    if (!(when >= since)) continue;
    if (i.kind === 'check') rows.push({ kind: 'newCheck', when, subject: i.id, why: checkWhy(i.impact), pr: null, undo: null });
    else if (i.kind === 'section') rows.push({ kind: 'newSection', when, subject: i.id, why: STRINGS.changeWhy.newSection, pr: null, undo: null });
    else if (i.kind === 'skill' && !listedSkills.has(i.id)) rows.push({ kind: 'newSkill', when, subject: i.id, why: STRINGS.changeWhy.newSkill, pr: null, undo: null });
  }
  return rows.sort((x, y) => (y.when - x.when) || (x.subject < y.subject ? -1 : x.subject > y.subject ? 1 : 0));
}

/* Rows in their order, gathered under each run of one key: [[key, rows]]. */
export function byKey(rows, keyOf) {
  const out = [];
  for (const r of rows) {
    const k = keyOf(r);
    if (!out.length || out[out.length - 1][0] !== k) out.push([k, []]);
    out[out.length - 1][1].push(r);
  }
  return out;
}

/* Days stay open until this many changes show; the rest fold away. */
const OPEN_ROWS = 20;

const changeItem = (r) => h('li', null,
  h('span', null, STRINGS.changeKinds[r.kind] + ': ', r.subject ? navLink(hashFor(KIND_ROUTE[r.kind], r.subject), clean(r.subject)) : r.pr ? link(r.pr.url, clean(r.pr.title)) : STRINGS.noValue),
  h('span', { class: 'w' }, r.why, r.pr ? [' ', link(r.pr.url, clean(String(r.pr.repo).split('/').pop()) + ' #' + r.pr.number)] : null,
    r.undo ? [r.pr ? ' \u00b7 ' : ' ', link(r.undo, STRINGS.changeUndo)] : null));

/* All or removals only; the two keep their own addresses. */
function viewSwitch(removed) {
  const button = (on, hash, text) => h('button', { type: 'button', 'aria-pressed': on ? 'true' : 'false',
    onclick: (e) => { e.currentTarget.ownerDocument.defaultView.location.hash = hash; } }, text);
  return h('div', { class: 'seg', role: 'group', 'aria-label': STRINGS.changesShow },
    button(!removed, hashFor('changes'), STRINGS.changesAll), button(removed, hashFor('changes', 'removed'), STRINGS.changesRemovedOnly));
}

export function changesList(doc, filter, extra) {
  const all = changeRows(doc, extra);
  const refMs = parseTime(doc.generated_at);
  const rows = filter === 'removed' ? all.filter((r) => REMOVALS.includes(r.kind)) : all.filter((r) => !isFinite(refMs) || r.when >= refMs - CHANGE_DAYS * DAY_MS);
  const days = byKey(rows, (r) => fmtDay(r.when, refMs));
  let shown = 0, open = 0;
  while (open < days.length && shown < OPEN_ROWS) shown += days[open++][1].length;
  const dayBlocks = (list) => list.map(([day, items]) => [h('h3', { class: 'day' }, day), h('ul', { class: 'feed' }, items.map(changeItem))]);
  return [h('p', { class: 'note' }, filter === 'removed' ? STRINGS.changesRemovedNote : STRINGS.changesNote(CHANGE_DAYS)), viewSwitch(filter === 'removed'),
    rows.length ? [dayBlocks(days.slice(0, open)), fold(STRINGS.changesEarlier(rows.length - shown), open < days.length ? dayBlocks(days.slice(open)) : null)]
      : h('p', null, filter === 'removed' ? STRINGS.removedNone : STRINGS.changesNone(CHANGE_DAYS))];
}

export function changesView(doc, ctx) {
  const ext = ctx && ctx.ext;
  const extra = ext && ext.changePulls ? ext.changePulls() : [];
  const filter = ctx && ctx.route && ctx.route.id === 'removed' ? 'removed' : null;
  return h('div', null,
    panel(STRINGS.changesHeading, changesList(doc, filter, extra)),
    ext && ext.changesBottom ? guard(null, () => ext.changesBottom(ctx)) : null,
    filter ? null : [trendingView(doc, 'all'), panel(STRINGS.funnelHeading, funnelView(doc)), fixtureRequestsFold(doc, parseTime(doc.generated_at)), lessonsView(doc, 'all')],
    timesLine(doc, filter ? ['activity'] : ['activity', 'runs', 'queue', 'lessons']));
}
