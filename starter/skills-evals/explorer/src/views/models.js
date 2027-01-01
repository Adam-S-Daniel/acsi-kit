/* The answer for one subject: share of checks passed with it and without it,
   as one range bar for all models and one per model. */
import { STRINGS } from '../core/strings.js';
import { friendlyModel, fmtCount } from '../core/format.js';
import { h } from '../core/h.js';
import { defn } from '../core/terms.js';
import { sharesOf } from '../core/stats.js';
import { rangeBar } from './gain.js';

/* `key` picks the pair of arms: 'guidance' is all the guidance against all but
   the section; anything else is with against without. The judge scores belong
   to the second pair. `pooledOnly` leaves out the rows per model, for a pair
   each model ran on different tasks. Null with no eval run of that pair. */
export function answerRows(pooled, key, pooledOnly) {
  const list = pooled.models.map((m) => ({ name: friendlyModel(m.model), acc: m, s: sharesOf(m, key) })).filter((x) => x.s);
  if (!list.length) return null;
  if (list.length > 1) list.unshift({ name: STRINGS.allModels, acc: pooled.all, s: sharesOf(pooled.all, key) });
  if (pooledOnly) list.length = 1;
  return h('div', { class: 'rows arms' }, list.flatMap(({ name, acc, s }) => {
    const n = key === 'guidance' ? acc.nAbl : acc.n;
    const judged = key !== 'guidance' && acc.judgeWith !== null && acc.judgeWithout !== null;
    return [h('span', { class: 'k' }, name, h('span', { class: 'sub muted' }, n + ' ', defn('comparisonRun', n === 1 ? 'comparison run' : 'comparison runs'))),
      rangeBar(s),
      h('span', { class: 'v' }, h('span', null, STRINGS.countWith(fmtCount(s.w.p), fmtCount(s.w.t)) + ','), ' ', h('span', null, STRINGS.countWithout(fmtCount(s.o.p), fmtCount(s.o.t))),
        judged ? h('span', { class: 'judge' }, defn('judge', 'Judge'), ' ' + STRINGS.judgeLine(acc.judgeWith.toFixed(1), acc.judgeWithout.toFixed(1))) : null)];
  }));
}

/* Whether a section's pooled runs carry its section-alone pair (only this
   section vs no guidance), which the data file publishes only when it
   factors into the section's decision. */
export function hasAlone(pooled) { return pooled.models.some((m) => m.n > 0); }
