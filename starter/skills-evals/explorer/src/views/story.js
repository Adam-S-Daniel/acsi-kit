/* One real mistake followed to its end: what went wrong, the fix, whether the
   fix works, and the verdict. Every word comes with the document (`tour`,
   scripts/explorer_tour.py), and so does every number. On the left is the
   telling; on a tint is what was really said, written or asked. The marks it
   teaches (a square a trial, hollow without the fix, solid with it) are the
   ones the rest of the page is drawn in. */
import { STRINGS } from '../core/strings.js';
import { fmtCount, fmtRate, fmtDayKey, weekKeyOf, parseTime, friendlyModel } from '../core/format.js';
import { h, link } from '../core/h.js';
import { chip } from '../core/charts.js';
import { hashFor } from '../core/route.js';
import { skillItems, sectionItems } from '../core/items.js';
import { hookItems } from '../core/hooks.js';
import { navLink, badge, barHeight } from './bits.js';
import { hookVerdict, checkWeeks } from './hooks.js';
import { rangeBar, rangeKey } from './gain.js';

const ARMS = ['without', 'with'];
const ROUTE = { guidance: 'guidance', skill: 'skills', check: 'hooks' };
const fill = (text, v) => text.replace(/\{(\w+)\}/g, (m, k) => (k in v ? fmtCount(v[k]) : m));
const cap = (t) => t[0].toUpperCase() + t.slice(1);

/* The story an address asks for; the first for an unknown one, null for a document with none. */
export function storyOf(doc, id) {
  const all = (doc.tour && doc.tour.stories) || [];
  return all.find((s) => s.id === id) || all[0] || null;
}

/* Real text, set apart. What is code or an address in it is set as code. */
const said = (text, label) => h('div', { class: 'said' }, label ? h('p', { class: 'lab' }, label) : null,
  h('p', null, text.split(/`([^`]+)`|(https?:\/\/[^\s)]+)/).map((t, i) => (i % 3 && t ? h('code', null, t) : t))));

/* One square a trial, the passed ones first, in even lines of at most 32; they fill in turn. */
const squares = (on, n, say) => h('span', { class: 'sqs', role: 'img', 'aria-label': say, style: '--n:' + Math.ceil(n / Math.ceil(n / 32)) },
  Array.from({ length: n }, (_, i) => h('i', i < on ? { class: 'on', style: 'animation-delay:' + Math.round(i / n * 350) + 'ms' } : null)));

/* The page's bar for a pair of counts, from 0% to 100%, under its two shares. */
const bar = (x) => (x.total && x.total_without ? [rangeKey(fmtRate(x.with, x.total) + STRINGS.story.ends[1], fmtRate(x.without, x.total_without) + STRINGS.story.ends[0], true, x.with / x.total < x.without / x.total_without),
  h('p', { class: 'pb' }, h('span', null, '0%'), rangeBar({ w: { p: x.with, t: x.total }, o: { p: x.without, t: x.total_without } }), h('span', null, '100%'))] : null);

/* The switch: both sides are in the page, so it only says which one shows. */
function flip(e) {
  const on = e.currentTarget, box = on.closest('.try');
  box.querySelectorAll('.tog button').forEach((b) => b.setAttribute('aria-pressed', String(b === on)));
  box.querySelectorAll('.arm').forEach((a) => a.classList.toggle('off', a.getAttribute('data-k') !== on.getAttribute('data-k')));
}

function arm(e, W, k) {
  const r = e.replies && e.replies[k];
  const total = (c) => (k === 'with' ? c.of || e.attempts : c.of_without || e.attempts_without || e.attempts);
  return h('div', { class: 'arm ' + k + (k === 'with' ? ' off' : ''), 'data-k': k },
    r ? said(r.text, W.replied + ' (' + friendlyModel(e.replies.model) + ')') : null,
    h('ul', { class: 'cks' + (e.checks.length > 4 ? ' many' : '') }, e.checks.slice().sort((a, b) => b.with - b.without - a.with + a.without).map((c) => {
      const n = total(c), count = STRINGS.trendOf(fmtCount(c[k]), fmtCount(n)), ok = r && r.passed.includes(c.id);
      return h('li', null, r ? h('b', { class: 'tick' + (ok ? '' : ' no'), role: 'img', 'aria-label': STRINGS.story.ticks[ok ? 0 : 1] }, ok ? '\u2713' : '\u2717') : null,
        h('span', { class: 'ck' }, c.label), h('b', null, count), squares(c[k], n, count));
    })));
}

function evalStep(e, W) {
  const all = Object.assign({ tasks: e.tasks }, e.all);
  return [[W.about ? h('p', null, W.about) : null, said(e.prompt, W.task)], h('div', { class: 'try' }, h('p', null, STRINGS.story.tries(fmtCount(e.attempts_without || e.attempts), fmtCount(e.attempts))),
    h('div', { class: 'tog', role: 'group', 'aria-label': W.steps[2] }, ARMS.map((k) =>
      h('button', { type: 'button', 'data-k': k, 'aria-pressed': String(k === 'without'), onclick: flip }, h('i', { class: k === 'with' ? null : 'o' }), W[k]))),
    h('div', { class: 'arms' }, ARMS.map((k) => arm(e, W, k))),
    h('p', { class: 'note' }, W.attempts),
    h('p', null, e.tasks > 1 ? fill(W.across, all) : STRINGS.gainLine(...[all.with, all.total, all.without, all.total_without].map(fmtCount))), bar(all))];
}

/* What a hard check ran on each week in the repos the data names, and each
   thing it blocked there as a square. */
function weeksOf(rows, refMs) {
  const top = Math.max(1, ...rows.map((w) => w.runs));
  const S = STRINGS.story, say = (w) => fmtDayKey(w.week, refMs) + ': ' + STRINGS.blockedOf(fmtCount(w.no), fmtCount(w.runs));
  return [h('p', { class: 'rbkey' }, h('span', null, h('i', { class: 'sq' }), S.ran), h('span', null, h('i', { class: 'sq on' }), S.blocked)),
    h('div', { class: 'weekbars looks', role: 'img', 'aria-label': rows.map(say).join(', ') }, rows.map((w, i) =>
      h('span', { class: 'wk' + (w.week === weekKeyOf(refMs) ? ' partial' : ''), 'data-tip': say(w) },
        h('span', { class: 'sqs' }, Array.from({ length: w.no }, () => h('i', { class: 'on' }))),
        h('span', { class: 'wn' }, fmtCount(w.runs)), h('span', { class: 'wb', style: barHeight(w.runs, top) }),
        h('span', { class: 'wd' }, i % 2 ? '\u00a0' : fmtDayKey(w.week, refMs)))))];
}

function checkStep(s, it, W, refMs) {
  const b = s.before, sum = (k) => rows.reduce((a, w) => a + w[k], 0);
  const rows = it ? checkWeeks(it).map((w) => ({ week: w.week, runs: w.localRuns + w.cloudRuns + (w.ciRuns || 0), no: w.localBlocked + w.cloudBlocked + w.ciBlocked })) : [];
  return [b && b.total ? [h('p', null, fill(b.text, b)), bar(b)] : null,
    rows.length ? [h('p', null, fill(s.after, { runs: sum('runs'), blocked: sum('no') })), weeksOf(rows, refMs)] : null];
}

/* The way back from an item's page to the story about it on the front page. */
export function followLine(doc, route, name) {
  const t = doc.tour, s = t && t.stories && t.stories.find((x) => x.subject === name && ROUTE[x.kind] === route);
  return s && t.words.follow ? h('p', { class: 'lead' }, navLink(hashFor('summary', s.id), t.words.follow)) : null;
}

/* The picker, one story in four steps, and the way to the next. `route` is the page that holds it. */
export function storyView(doc, s, route) {
  const { words: W, stories } = doc.tour, S = STRINGS.story, refMs = parseTime(doc.generated_at);
  const items = s.kind === 'check' ? hookItems(doc) : s.kind === 'skill' ? skillItems(doc) : sectionItems(doc);
  const it = items.find((x) => (x.id || x.name) === s.subject), kind = W.kinds[s.kind];
  const next = stories[(stories.indexOf(s) + 1) % stories.length];
  const day = (x) => (x.date ? h('span', { class: 'sub' }, ' ' + fmtDayKey(x.date, refMs)) : null);
  const step = (title, left, right) => h('li', null, h('div', { class: right ? null : 'wide' }, h('h2', null, title), left), right ? h('div', null, right) : null);
  const from = (x, text) => h('p', { class: 'more' }, link(x.url, text));
  const [task, scored] = s.eval ? evalStep(s.eval, W) : checkStep(s, it, W, refMs);
  const quote = s.mistake.quote;
  return [h('nav', { class: 'picks', 'aria-label': S.pick }, stories.map((x) => h('a', { id: 'pick-' + x.id, href: hashFor(route, x.id), 'aria-current': x === s ? 'true' : null },
    x.tab, h('small', null, W.kinds[x.kind].name + ', ' + W[x.outcome])))),
  h('ol', { class: 'steps' },
    step([W.steps[0], day(s.mistake)], [h('p', null, s.mistake.text), quote ? null : from(s.mistake, S.record)], quote ? [said(quote), from(s.mistake, S.record)] : null),
    step([W.steps[1], day(s.fix)], [h('p', null, badge(kind.name), ' ', kind.text), s.fix.text ? h('p', null, s.fix.text) : null], [said(s.fix.quote), from(s.fix, S.fix)]),
    step(s.eval ? W.steps[2] : W.check_step, task, scored),
    step(W.steps[3] + ': ' + W[s.outcome], [h('p', { class: 'end' }, s.verdict), it ? h('p', null, S.label, s.kind === 'check' ? hookVerdict(it) : chip(it.chip)) : null,
      h('p', { class: 'more' }, it ? navLink(hashFor(ROUTE[s.kind], s.subject), S.page) : link(s.removal_url, S.removal))])),
  next === s ? null : h('p', { class: 'more next' }, S.next, h('a', { href: hashFor(route, next.id), onclick: (e) => {
    // Back to the picker first: the address then changes the story in place (app.js).
    const to = e.currentTarget.ownerDocument.getElementById('pick-' + next.id);
    to.parentNode.scrollIntoView();
    to.focus({ preventScroll: true });
  } }, next.tab))];
}
