/* The range bar, the page's one mark: a line from the share of checks passed
   without a thing to the share passed with it. Rows of them, and the front
   page's picture of every evaluated skill and section at once. */
import { STRINGS } from '../core/strings.js';
import { fmtCount } from '../core/format.js';
import { h } from '../core/h.js';
import { sharesOf } from '../core/stats.js';
import { hashFor } from '../core/route.js';
import { signedPoints } from './range.js';

const pct = (x) => Math.round(x * 1000) / 10 + '%';
export const shareOf = (x) => x.p / x.t;
/* A label the loop has not turned into a decision yet draws faint. */
const OPEN = ['early', 'insufficient'];

/* s: { w: {p, t}, o: {p, t} }. */
export function rangeBar(s, opts) {
  const o = opts || {};
  const a = shareOf(s.o), b = shareOf(s.w);
  return h('span', { class: 'rb' + (b < a ? ' down' : '') + (o.thin ? ' thin' : ''), role: 'img', 'aria-label': STRINGS.gainLine(fmtCount(s.w.p), fmtCount(s.w.t), fmtCount(s.o.p), fmtCount(s.o.t)) },
    h('i', { style: 'left:' + pct(Math.min(a, b)) + ';width:' + pct(Math.abs(b - a)) }), h('u', { style: 'left:' + pct(a) }), h('b', { style: 'left:' + pct(b) }));
}

export function rangeKey(withText, withoutText) {
  return h('p', { class: 'rbkey' }, h('span', null, h('i', { class: 'o' }), withoutText || STRINGS.keyWithout), h('span', null, h('i'), withText || STRINGS.keyWith), h('span', null, h('i', { class: 'x' }), STRINGS.keyWorse));
}

/* rows: [{ name, s }]: a name, its range bar and the counts. */
export function rangeRows(rows) {
  return h('div', { class: 'rows' }, rows.flatMap((r) => [h('span', { class: 'k' }, r.name), rangeBar(r.s),
    h('span', { class: 'v' }, h('span', null, STRINGS.countWith(fmtCount(r.s.w.p), fmtCount(r.s.w.t)) + ','), ' ', h('span', null, STRINGS.countWithout(fmtCount(r.s.o.p), fmtCount(r.s.o.t))))]));
}

/* The evaluated items of one list, most gained first. */
export function fieldItems(items, subject) {
  return items.map((it) => ({ it, s: sharesOf(it.pooled.all, subject) })).filter((x) => x.s)
    .map((x) => ({ id: x.it.id || x.it.name, name: subject === 'guidance' ? x.it.raw.heading || x.it.id : x.it.name, chip: x.it.chip, s: x.s, gain: (shareOf(x.s.w) - shareOf(x.s.o)) * 100, route: subject }))
    .sort((a, b) => b.gain - a.gain || (a.name < b.name ? -1 : 1));
}

function show(col) {
  const box = col.closest('.field-box');
  box.querySelectorAll('.col.on').forEach((c) => c.classList.remove('on'));
  col.classList.add('on');
  const name = box.querySelector('.readout a');
  name.textContent = col.getAttribute('data-name');
  name.setAttribute('href', col.getAttribute('href'));
  box.querySelector('.readout p').textContent = col.getAttribute('data-line');
  box.querySelector('.readout .g').textContent = col.getAttribute('data-gain');
}
/* The column nearest the pointer, so a finger never has to hit a thin one. */
function nearest(e) {
  let best = null, d = Infinity;
  e.currentTarget.querySelectorAll('.col').forEach((c) => {
    const r = c.getBoundingClientRect(), x = Math.abs(r.left + r.width / 2 - e.clientX);
    if (x < d) { d = x; best = c; }
  });
  return best;
}

/* A keydown handler for a row of marks with one tab stop between them: the
   arrow keys move it along. */
export function rove(e) {
  const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
  const cols = Array.from(e.currentTarget.querySelectorAll('[tabindex]'));
  const to = step ? cols[cols.indexOf(e.target) + step] : null;
  if (!to) return;
  e.preventDefault();
  e.target.setAttribute('tabindex', '-1');
  to.setAttribute('tabindex', '0');
  to.focus();
}

const lineOf = (r) => STRINGS.fieldLine(STRINGS.chips[r.chip], fmtCount(r.s.w.p), fmtCount(r.s.w.t), fmtCount(r.s.o.p), fmtCount(r.s.o.t));

/* sets: [{ name, href, rows (fieldItems) }]. The picture and the line under
   it that names the column pointed at; it opens on the largest
   gain the loop has decided on. */
export function gainField(sets) {
  const all = sets.flatMap((x) => x.rows);
  if (!all.length) return null;
  const decided = all.filter((r) => r.chip === 'helps');
  const first = (decided.length ? decided : all).reduce((a, b) => (b.gain > a.gain ? b : a));
  const col = (r) => {
    const a = shareOf(r.s.o), b = shareOf(r.s.w);
    return h('a', { class: 'col' + (b < a ? ' down' : '') + (OPEN.includes(r.chip) ? ' thin' : '') + (r === first ? ' on' : ''), href: hashFor(r.route, r.id), tabindex: r === first ? 0 : -1,
      'aria-label': r.name + '. ' + lineOf(r), 'data-name': r.name, 'data-line': lineOf(r), 'data-gain': signedPoints(r.gain) },
    h('i', { style: 'bottom:' + pct(Math.min(a, b)) + ';height:' + pct(Math.abs(b - a)) }), h('u', { style: 'bottom:' + pct(a) }), h('b', { style: 'bottom:' + pct(b) }));
  };
  let touch = false;
  return h('div', { class: 'field-box' }, rangeKey(),
    h('div', { class: 'field' }, h('div', { class: 'plot', role: 'group', 'aria-label': STRINGS.fieldAria(all.length),
      onpointermove: (e) => show(nearest(e)),
      onpointerdown: (e) => { touch = e.pointerType !== 'mouse'; show(nearest(e)); },
      // A finger reads first; the name under the picture is the way in.
      onclick: (e) => { if (touch) e.preventDefault(); },
      onfocusin: (e) => { if (e.target.classList.contains('col')) show(e.target); },
      onkeydown: rove },
    [100, 50, 0].map((v) => h('span', { class: 'grid', style: 'bottom:' + v + '%', 'aria-hidden': 'true' }, h('span', null, v + '%'))),
    sets.filter((x) => x.rows.length).map((x) => h('div', { class: 'set', style: 'flex:' + x.rows.length }, x.rows.map(col),
      h('span', { class: 'set-name' }, h('a', { href: x.href }, x.name)))))),
    h('div', { class: 'readout' }, h('strong', null, h('a', { href: hashFor(first.route, first.id) }, first.name)),
      h('span', { class: 'gain' }, h('span', { class: 'g' }, signedPoints(first.gain)), ' ', h('small', null, STRINGS.ptsUnit)), h('p', null, lineOf(first))));
}
