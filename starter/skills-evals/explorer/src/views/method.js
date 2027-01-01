/* How it works: the loop's stages, an eval, the labels, the models, the words. */
import { STRINGS } from '../core/strings.js';
import { h } from '../core/h.js';
import { evalView, labelsView, wordsView } from './intro.js';
import { rosterView } from './roster.js';
import { engineersView } from './engineers.js';
import { panel } from './bits.js';

export function stagesView() {
  return [h('ol', { class: 'stages row' }, STRINGS.loopStages.map(([name, text]) => h('li', null, h('strong', null, name), ' ', text))),
    h('p', { class: 'note' }, STRINGS.loopStagesNote)];
}

export function methodView(doc, ctx) {
  const ext = ctx && ctx.ext;
  return h('div', null,
    panel(STRINGS.loopHeading, stagesView()),
    evalView(), labelsView(),
    rosterView(doc, ext && ext.rosterWhy ? (m) => ext.rosterWhy(ctx, m) : null),
    wordsView(),
    engineersView(doc, ctx && ctx.url));
}
