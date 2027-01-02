/* The public page's hash routes: #/summary, #/summary/<story>, #/changes,
   #/changes/removed, #/hooks, #/hooks/<check>, #/skills, #/skills/<name>,
   #/guidance, #/guidance/<id>, #/models, #/evolution, #/spend, #/activity.
   A claude.ai artifact page is handed only a plain `#name` from its address,
   so each route also answers to one with hyphens: #changes, #skills-<name>.
   The private dashboard has its own (private/route.js). */
import { has } from './util.js';

/* Each top-level group and the routes it holds. The first route of a group is
   where its tab leads. */
export const GROUPS = {
  summary: ['summary'],
  results: ['hooks', 'skills', 'guidance', 'models'],
  changes: ['changes'],
  evolution: ['evolution'],
  spend: ['spend'],
  activity: ['activity']
};
/* Tab names from before the six groups, as `#loop`. */
export const LEGACY = { loop: 'changes', impact: 'spend', costbenefit: 'spend', evals: 'skills',
  cleanup: 'activity', work: 'activity', routines: 'activity', console: 'activity', decisions: 'activity' };
/* Route names an older link used (`#/loop`), and where each opens now,
   whatever trails them (`#/loop/x`, `#/removed/`). */
export const ALIASES = { loop: { name: 'changes', id: null }, impact: { name: 'spend', id: null }, ops: { name: 'activity', id: null },
  removed: { name: 'changes', id: 'removed' } };
/* The filters the changes list takes as its id. */
export const CHANGE_FILTERS = ['removed'];
export const SUBJECT_ROUTES = ['hooks', 'skills', 'guidance'];
/* The routes whose id is a story of the front page (views/story.js). */
export const STORY_ROUTES = ['summary'];

export function groupOf(name) {
  for (const g of Object.keys(GROUPS)) if (GROUPS[g].includes(name)) return g;
  return 'summary';
}

/* { name, id } from location.hash and location.search; anything unknown, or a
   group this build does not have, is the front page. ?subject=guidance with
   no hash opens #/guidance. */
export function parseRoute(hash, search, groups) {
  const have = groups || Object.keys(GROUPS);
  const front = () => ({ name: 'summary', id: null });
  const raw = String(hash || '');
  // The old tab links (#loop, #evals, ...) open their new home.
  if (/^#[a-z]+$/.test(raw) && has(LEGACY, raw.slice(1))) {
    const to = LEGACY[raw.slice(1)];
    return have.includes(groupOf(to)) ? { name: to, id: null } : front();
  }
  const plain = /^#([a-z]+)(?:-(.+))?$/.exec(raw);
  const m = plain || /^#\/([a-z]+)(?:\/(.*))?$/.exec(raw);
  if (!m) {
    const q = new URLSearchParams(search || '');
    if (q.get('subject') === 'guidance') return { name: 'guidance', id: null };
    return front();
  }
  if (has(ALIASES, m[1])) {
    const to = ALIASES[m[1]];
    return have.includes(groupOf(to.name)) ? { name: to.name, id: to.id } : front();
  }
  const name = m[1];
  const g = groupOf(name);
  if (!GROUPS[g].includes(name) || !have.includes(g)) return front();
  let id = null;
  if (m[2] && SUBJECT_ROUTES.includes(name)) {
    try { id = decodeURIComponent(m[2]); } catch (e) { id = null; }
  } else if (m[2] && (STORY_ROUTES.includes(name) || name === 'changes' && CHANGE_FILTERS.includes(m[2]))) id = m[2];
  return { name, id };
}

export function hashFor(name, id) {
  return '#/' + name + (id ? '/' + encodeURIComponent(id) : '');
}

/* A `#/name/id` route in the plain form a claude.ai artifact's address can
   carry (letters, digits and hyphens). An id with any other character has no
   plain form, so its link opens the list it is in. */
export function plainHash(hash) {
  const m = /^#\/([a-z]+)(?:\/(.*))?$/.exec(hash);
  if (!m) return hash;
  return '#' + m[1] + (m[2] && /^[A-Za-z0-9-]+$/.test(m[2]) ? '-' + m[2] : '');
}
