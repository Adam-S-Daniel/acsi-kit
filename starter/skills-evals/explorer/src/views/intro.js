/* How an eval works, what the labels mean, and the word list. */
import { STRINGS } from '../core/strings.js';
import { TERMS, GLOSSARY } from '../core/glosses.js';
import { h } from '../core/h.js';
import { chip } from '../core/charts.js';
import { fold } from './bits.js';

const gloss = (pairs) => h('dl', { class: 'gloss' }, pairs.map(([t, d]) => [h('dt', null, t), h('dd', null, d)]));

export function evalView() {
  return h('section', null, h('h2', null, STRINGS.howEvalHeading), STRINGS.howEval.map((p) => h('p', null, p)));
}
export function labelsView() {
  return h('section', null, h('h2', null, STRINGS.labelsHeading), gloss(STRINGS.chipOrder.map((k) => [chip(k), STRINGS.chipRules[k]])));
}
export function wordsView() {
  return h('section', null, fold(STRINGS.glossaryHeading, gloss(GLOSSARY.map((k) => [TERMS[k].label, TERMS[k].text]))));
}
