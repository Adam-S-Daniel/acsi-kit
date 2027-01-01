/* The private dashboard's hash routes: #/needs (Today), #/activity,
   #/private (use and cost), #/setup (what is in place) and #/skills/<name> (a private skill's page).
   Everything else the dashboard used to show is on the ACSI Explorer, so an
   old address for it opens a short page with a link to the same one there. */
import { has } from '../core/util.js';

export const TABS = ['needs', 'activity', 'private', 'setup'];
const HERE = { needs: 'needs', overview: 'needs', activity: 'activity', ops: 'activity', cleanup: 'activity', work: 'activity',
  routines: 'activity', console: 'activity', decisions: 'activity', private: 'private', spend: 'private', impact: 'private', costbenefit: 'private', setup: 'setup' };
/* Old route name -> the Explorer route it moved to. The Explorer has no
   #/method: its stories are on the front page, under #/summary. */
const MOVED = { hooks: 'hooks', skills: 'skills', guidance: 'guidance', models: 'models', changes: 'changes', loop: 'changes',
  evals: 'skills', removed: 'changes/removed', evolution: 'evolution', summary: 'summary', method: 'summary' };
/* The names an old tab link used without a slash, as `#overview`. */
const BARE = ['overview', 'loop', 'impact', 'costbenefit', 'spend', 'evals', 'cleanup', 'work', 'routines', 'console', 'decisions'];
/* The old names whose trailing part meant nothing. */
const NO_REST = ['loop', 'evals', 'removed'];

export const moved = (hash) => ({ name: 'moved', id: hash });

/* { name, id } from location.hash and location.search. `moved` carries the
   Explorer hash as its id; anything unknown is Today. */
export function parsePrivate(hash, search) {
  const m = /^#(\/?)([a-z]+)(?:\/(.*))?$/.exec(String(hash || ''));
  if (!m || !m[1] && (!BARE.includes(m[2]) || m[3] !== undefined)) {
    if (!m && new URLSearchParams(search || '').get('subject') === 'guidance') return moved('#/guidance');
    return { name: 'needs', id: null };
  }
  const name = m[2], rest = m[3];
  if (has(HERE, name)) return { name: HERE[name], id: null };
  if (name === 'skills' && rest) {
    try { return { name: 'skills', id: decodeURIComponent(rest) }; } catch (e) { return moved('#/skills'); }
  }
  if (!has(MOVED, name)) return { name: 'needs', id: null };
  return moved('#/' + MOVED[name] + (rest && !NO_REST.includes(name) ? '/' + rest : ''));
}

/* The tab a route sits under; a moved page sits under none. */
export const tabOf = (name) => (name === 'skills' ? 'private' : TABS.includes(name) ? name : null);
