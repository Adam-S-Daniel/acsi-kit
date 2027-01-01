/* Does the guidance help at all? The whole-guidance headline. */
import { STRINGS } from '../core/strings.js';
import { h } from '../core/h.js';
import { chip } from '../core/charts.js';
import { sectionSpreadChart, weekPairsChart } from './wholecharts.js';
import { answerRows } from './models.js';
import { rangeKey } from './gain.js';
import { how } from './bits.js';

/* `whole` is core/items.js wholeGuidance(doc). */
export function wholeView(whole, refMs) {
  const rows = answerRows(whole.pooled, 'whole', true);
  return h('section', { class: 'headline' },
    h('div', { class: 'subject-head' }, h('h2', null, STRINGS.wholeHeading), chip(whole.chip, STRINGS.wholeRule)),
    h('p', { class: 'answer' }, STRINGS.wholeAnswer[whole.chip]),
    rows ? [rangeKey(STRINGS.barWholeFull, STRINGS.barWholeNone), rows] : h('p', null, STRINGS.notTried),
    how(h('p', null, STRINGS.wholeNote)),
    sectionSpreadChart(whole.spread, refMs), weekPairsChart(whole.weekly, refMs));
}
