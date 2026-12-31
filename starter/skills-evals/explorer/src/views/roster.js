/* Which models are measured, and why. */
import { STRINGS } from '../core/strings.js';
import { clean, friendlyModel } from '../core/format.js';
import { h } from '../core/h.js';
import { table, how } from './bits.js';

/* `whyFor(model)`, when given, supplies the reason shown for a model in place
   of the document's own (the private build's per-model notes). */
export function rosterView(doc, whyFor) {
  const r = doc.roster || {};
  const why = (m) => (whyFor && whyFor(m.model)) || m.reason;
  const rows = (Array.isArray(r.arms) ? r.arms : []).filter(Boolean).map((a) => ({ role: STRINGS.rosterArm, m: a }));
  if (r.judge && r.judge.model) rows.push({ role: STRINGS.rosterJudge, m: r.judge });
  return h('section', null, h('h2', null, STRINGS.rosterHeading),
    rows.length ? [h('p', null, STRINGS.rosterIntro), table([
      { label: STRINGS.colModel, cls: 'name', cell: (x) => friendlyModel(x.m.model) },
      { label: STRINGS.colRole, cell: (x) => x.role }
    ], rows), how(rows.filter((x) => why(x.m)).map((x) => h('p', null, h('strong', null, friendlyModel(x.m.model)), ': ' + clean(why(x.m)))))]
      : h('p', null, STRINGS.rosterEmpty));
}
