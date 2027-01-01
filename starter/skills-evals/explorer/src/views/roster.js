/* Which models are measured, and why: the foot of the Models list. */
import { STRINGS } from '../core/strings.js';
import { clean, friendlyModel } from '../core/format.js';
import { h } from '../core/h.js';
import { table, how } from './bits.js';

export function rosterView(doc) {
  const r = doc.roster || {};
  const rows = (Array.isArray(r.arms) ? r.arms : []).filter(Boolean).map((a) => ({ role: STRINGS.rosterArm, m: a }));
  if (r.judge && r.judge.model) rows.push({ role: STRINGS.rosterJudge, m: r.judge });
  return h('section', null, h('h2', null, STRINGS.rosterHeading),
    rows.length ? [h('p', null, STRINGS.rosterIntro), table([
      { label: STRINGS.colModel, cls: 'name', cell: (x) => friendlyModel(x.m.model) },
      { label: STRINGS.colRole, cell: (x) => x.role }
    ], rows), how(rows.filter((x) => x.m.reason).map((x) => h('p', null, h('strong', null, friendlyModel(x.m.model)), ': ' + clean(x.m.reason))))]
      : h('p', null, STRINGS.rosterEmpty));
}
