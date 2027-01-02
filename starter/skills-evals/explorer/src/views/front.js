/* The public front page: one mistake followed to its end (story.js), then
   every evaluated skill and section in one picture, the three kinds of fix, how
   the models compare and the latest changes, all in marks the story has just
   taught. Without a `tour` it opens on the picture. Only the public entries
   import it: the private page's front is its Today page. */
import { STRINGS } from '../core/strings.js';
import { ACSI } from '../core/public-strings.js';
import { KIT_URL } from '../config.js';
import { parseTime } from '../core/format.js';
import { h } from '../core/h.js';
import { skillItems, sectionItems } from '../core/items.js';
import { hashFor } from '../core/route.js';
import { panel, navLink } from './bits.js';
import { gainField, fieldItems } from './gain.js';
import { pairsChart } from './pairs.js';
import { storyOf, storyView } from './story.js';
import { asOfLine, figures, latestChanges } from './summary.js';

export function summaryView(doc, ctx) {
  const M = doc.model_pairs;
  const s = storyOf(doc, ctx.route.id), W = s && doc.tour.words;
  const sets = [{ name: STRINGS.tileSkills, href: hashFor('skills'), rows: fieldItems(skillItems(doc), 'skills') },
    { name: STRINGS.tileGuidance, href: hashFor('guidance'), rows: fieldItems(sectionItems(doc), 'guidance') }];
  const it = s && sets.flatMap((x) => x.rows).find((r) => r.id === (s.before ? s.before.section : s.subject));
  return h('div', null,
    // A line breaks between the sentences first.
    h('h1', null, (W ? W.head : STRINGS.frontHeadNone).match(/[^.]+\.?/g).map((t) => [h('span', null, t), ' '])), h('p', { class: 'lead' }, W ? W.lead : STRINGS.frontLead), W ? null : h('p', null, ACSI.what),
    s ? storyView(doc, s, 'summary') : null,
    panel(W ? W.field : STRINGS.fieldHeading, sets.some((x) => x.rows.length) ? [h('p', { class: 'note' }, STRINGS.fieldNote, it ? STRINGS.story.marked : null), gainField(sets, it)]
      : h('p', null, STRINGS.noCards)),
    panel(W ? W.kinds_head : STRINGS.frontFigures, [W ? h('p', { class: 'note' }, W.kinds_note) : null, figures(doc, W && W.kinds)]),
    M ? panel(W ? W.models_head : M.words.heading, h('div', { class: 'grid2 tell' },
      h('div', null, h('p', null, M.finding), h('p', { class: 'more' }, navLink(hashFor('models'), M.words.more))),
      h('div', null, h('p', { class: 'chart-title' }, M.words.title), h('p', { class: 'note' }, M.words.note), pairsChart(M)))) : null,
    panel(STRINGS.frontLately, latestChanges(doc, 6)),
    h('p', { class: 'more' }, h('a', { href: KIT_URL }, ACSI.kit)),
    asOfLine(doc, parseTime(doc.generated_at), ctx.url));
}
