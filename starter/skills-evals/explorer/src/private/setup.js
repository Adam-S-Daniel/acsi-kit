/* The Setup tab: every component of the system in setup order, the pieces each
   needs, and whether they are in place. The rows are the `setup` dataset's
   (dashboard/setup_status.py), which already holds every judgment; this only
   draws it. */
import { KIT_URL } from '../config.js';
import { h } from '../core/h.js';
import { clean, fmtDay, parseTime } from '../core/format.js';
import { how } from '../views/bits.js';
import { listCell } from './datasets.js';
import { P } from './strings.js';

/* A redraw (any dataset loading) starts from fresh nodes: what the reader
   opened and which filter they chose live here. */
const opened = new Map();
let show = 'all';

const SAFE = /^https:\/\/(github\.com|claude\.ai)\//;
/* Color never carries a state alone: each square holds its own sign. */
const SIGN = { in: '\u2713', failing: '!', missing: '\u00d7', part: '\u2013', none: '', off: '\u2013', unknown: '?' };

const sign = (state, label) => h('i', { class: 'ps ' + state, 'aria-hidden': label ? null : 'true', role: label ? 'img' : null, 'aria-label': label || null, 'data-tip': label || null }, SIGN[state] || '');
/* An optional piece nobody set up is an open choice, not a fault. */
const pieceState = (p, c) => (p.state === 'missing' && (p.optional || c.state === 'none') ? 'none' : p.state);

const onOff = (rows, f) => rows.filter(f).length;

function jump(row) {
  return h('button', { type: 'button', class: 'linkish', onclick: () => {
    const el = document.getElementById('part-' + row.id);
    if (!el) return;
    el.open = true;
    pick(el.closest('.setup'), 'all');
    el.scrollIntoView({ block: 'center' });
    el.querySelector('summary').focus({ preventScroll: true });
  } }, clean(row.title));
}

function pick(root, key) {
  show = key;
  root.setAttribute('data-show', key);
  root.querySelectorAll('.seg button').forEach((b) => b.setAttribute('aria-pressed', b.getAttribute('data-k') === key ? 'true' : 'false'));
}

function pieceRow(p, c) {
  const state = pieceState(p, c);
  const at = parseTime(p.at);
  const place = clean(p.where || '');
  return h('li', null, sign(state),
    h('div', { class: 'pw' }, h('strong', null, clean(p.what)), p.optional ? h('span', { class: 'opt' }, P.setupOptional) : null,
      p.why ? h('p', null, clean(p.why)) : null,
      h('p', { class: 'at' }, SAFE.test(p.url || '') ? h('a', { href: p.url, rel: 'noopener', target: '_blank' }, place) : place)),
    h('p', { class: 'pd' }, h('span', { class: 'pst ' + state }, clean(p.detail || P.setupPieces[p.state])),
      isFinite(at) ? h('span', { class: 'when' }, fmtDay(at, Date.now())) : null));
}

function component(c, byId, users) {
  const need = c.pieces.filter((p) => !p.optional);
  const on = onOff(need, (p) => p.state === 'in');
  const links = (label, ids) => {
    const list = ids.map((id) => byId.get(id)).filter(Boolean);
    return list.length ? h('p', { class: 'deps' }, h('span', null, label), h('span', null, list.map(jump))) : null;
  };
  const open = opened.has(c.id) ? opened.get(c.id) : ['part', 'missing', 'failing'].includes(c.state);
  return h('details', { class: 'comp', id: 'part-' + c.id, open: open ? 'open' : null, 'data-todo': c.state === 'in' ? null : '', 'data-opt': c.optional ? '' : null,
    ontoggle: (e) => { opened.set(c.id, e.currentTarget.open); } },
  h('summary', null, sign(c.state),
    h('span', { class: 'pn' }, h('strong', null, clean(c.title)), c.optional ? h('span', { class: 'opt' }, P.setupOptional) : null, h('span', { class: 'pa' }, clean(c.what))),
    h('span', { class: 'strip' }, c.pieces.map((p) => sign(pieceState(p, c), clean(p.what) + ': ' + P.setupPieces[p.state]))),
    h('span', { class: 'pst ' + c.state }, P.setupStates[c.state], h('small', null, P.setupPiecesIn(on, need.length)))),
  h('div', { class: 'pb-in' },
    h('ul', { class: 'pieces' }, c.pieces.map((p) => pieceRow(p, c))),
    links(P.setupNeeds, c.needs), links(P.setupUsedBy, users.get(c.id) || []),
    c.guide && c.state !== 'in' ? h('p', { class: 'more' }, h('a', { href: KIT_URL + '/blob/main/docs/' + c.guide, rel: 'noopener', target: '_blank' }, P.setupGuide)) : null));
}

export function setupView(raw) {
  if (!raw || !raw.length) return h('p', null, P.setupEmpty);
  const rows = raw.map((r) => Object.assign({}, r, { pieces: listCell(r.pieces), needs: listCell(r.needs) }));
  const byId = new Map(rows.map((r) => [r.id, r]));
  const users = new Map();
  for (const r of rows) for (const id of r.needs) users.set(id, (users.get(id) || []).concat(r.id));
  const groups = [];
  for (const r of rows) {
    const g = groups.find((x) => x.title === r.group);
    if (g) g.rows.push(r); else groups.push({ title: r.group, about: r.group_about, rows: [r] });
  }
  const isIn = (r) => r.state === 'in';
  const todo = onOff(rows, (r) => !isIn(r));
  const counts = { all: rows.length, todo, opt: onOff(rows, (r) => r.optional) };
  const rest = ['failing', 'part', 'missing', 'off', 'unknown', 'none'].map((s) => [s, onOff(rows, (r) => r.state === s)]).filter((x) => x[1]);
  const words = new Map();
  for (const [s, n] of rest) words.set(P.setupStates[s], (words.get(P.setupStates[s]) || 0) + n);
  return h('div', { class: 'setup', 'data-show': show },
    h('p', { class: 'headline-num' }, P.setupCount(rows.length - todo, rows.length)),
    todo ? h('p', { class: 'note' }, P.setupRest(Array.from(words, ([w, n]) => n + ' ' + w.charAt(0).toLowerCase() + w.slice(1)).join(', '))) : null,
    h('div', { class: 'seg', role: 'group', 'aria-label': P.setupShow }, Object.keys(P.setupFilters).map((k) => h('button', { type: 'button', 'data-k': k, 'aria-pressed': k === show ? 'true' : 'false',
      onclick: (e) => pick(e.currentTarget.closest('.setup'), k) }, P.setupFilters[k] + ' ' + counts[k]))),
    todo ? null : h('p', { class: 'all-in' }, P.setupNoneHere),
    h('ol', { class: 'stages' }, groups.map((g) => h('li', { 'data-todo': g.rows.every(isIn) ? null : '', 'data-opt': g.rows.some((r) => r.optional) ? '' : null },
      h('h2', null, clean(g.title), h('span', { class: 'tally' }, P.setupGroup(onOff(g.rows, isIn), g.rows.length))),
      h('p', { class: 'note' }, clean(g.about)),
      g.rows.map((r) => component(r, byId, users))))),
    how(P.setupHow.map((t) => h('p', null, t))));
}
