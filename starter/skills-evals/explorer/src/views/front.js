/* The public front page: what the guidance does for Claude, how the models
   compare, every evaluated skill and section in one picture, the three figures
   and the latest changes. Only the public entries import it: the private
   page's front is its Today page. */
import { STRINGS } from '../core/strings.js';
import { ACSI } from '../core/public-strings.js';
import { KIT_URL } from '../config.js';
import { parseTime } from '../core/format.js';
import { h } from '../core/h.js';
import { skillItems, sectionItems, wholeGuidance } from '../core/items.js';
import { hashFor } from '../core/route.js';
import { sharesOf } from '../core/stats.js';
import { panel, navLink } from './bits.js';
import { trendingView } from './trending.js';
import { gainField, fieldItems, shareOf } from './gain.js';
import { pairsChart } from './pairs.js';
import { asOfLine, figures, latestChanges } from './summary.js';

export function summaryView(doc) {
  const whole = wholeGuidance(doc);
  const all = sharesOf(whole.pooled.all, 'whole');
  const M = doc.model_pairs;
  const whole100 = (x) => Math.round(shareOf(x) * 100) + '%';
  return h('div', null,
    h('div', { class: 'grid2' },
      h('div', null, h('h1', null, all ? STRINGS.frontHead(whole100(all.w), whole100(all.o)) : STRINGS.frontHeadNone),
        h('p', { class: 'lead' }, STRINGS.frontLead),
        h('p', null, ACSI.what, ' ', h('a', { href: KIT_URL }, ACSI.kit)), M ? [h('p', null, M.finding), h('p', { class: 'more' }, navLink(hashFor('models'), M.words.more))] : null),
      M ? h('div', null, h('p', { class: 'chart-title' }, M.words.title), h('p', { class: 'note' }, M.words.note), pairsChart(M)) : null),
    panel(STRINGS.fieldHeading, [h('p', { class: 'note' }, STRINGS.fieldNote), gainField([
      { name: STRINGS.tileSkills, href: hashFor('skills'), rows: fieldItems(skillItems(doc), 'skills') },
      { name: STRINGS.tileGuidance, href: hashFor('guidance'), rows: fieldItems(sectionItems(doc), 'guidance') }])]),
    panel(STRINGS.frontFigures, figures(doc)),
    panel(STRINGS.frontLately, latestChanges(doc, [], 6)),
    trendingView(doc, 'all'),
    asOfLine(doc, parseTime(doc.generated_at)));
}
