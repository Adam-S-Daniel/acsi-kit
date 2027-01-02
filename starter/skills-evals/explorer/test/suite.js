// Tests for explorer/: the dashboard adapter, the public bundle's contents and
// the build's output. Plain Node plus the pinned devDependencies, no network.
// Run: npm test   (in explorer/; exits nonzero on any failure)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as acorn from 'acorn';
import vm from 'node:vm';
import os from 'node:os';
import zlib from 'node:zlib';
import { spawnSync } from 'node:child_process';
import { bundle, bundleResult, bundleModule, loadDisplay, applyIssueRepos, buildDatasets, buildPublicPage, buildPrivatePage, buildArtifactPage, singleQuoted, compactCss, nestScope } from '../build.js';
import { validateDisplay } from '../display-check.js';
import { registerLoaders, PACKED } from '../src/private/loaders.js';
import { readDashboard, dashboardSource, DATASET_ID } from '../src/adapters/dashboard.js';
import { DEFAULT_DATA_URL, DATA_URL_PREFIX, allowedDataUrl } from '../src/adapters/web.js';
import * as artifactAdapter from '../src/adapters/artifact.js';
import * as webAdapter from '../src/adapters/web.js';
import { DATA_REPO } from '../src/config.js';
import { SCHEMA_VERSION } from '../src/core/rules.js';
import { fixtureQueue, requestIssue } from '../src/core/fixtures.js';
import { privateSource, PRIVATE_DATASET_ID, GROUPS } from '../src/entries/private.js';
import { makeExt, attentionRows, attentionGroups, capUse, routineHealth, snapshotMs, staleHours, etSchedule, byLine, taskCostLine } from '../src/private/views.js';
import { mergePrivate } from '../src/private/merge.js';
import { renderPrivate, privateSkillsPanel, barLink } from '../src/private/render.js';
import { parsePrivate, tabOf, TABS } from '../src/private/route.js';
import { explorerUrl, outLink } from '../src/private/explorer.js';
import { P } from '../src/private/strings.js';
import { rowsOf, some } from '../src/private/datasets.js';
import { judgeCell } from '../src/views/subject.js';
import { rangeBar, gainField } from '../src/views/gain.js';
import { answerRows } from '../src/views/models.js';
import { labelFilter, verdictWhy } from '../src/views/cards.js';
import { prTable } from '../src/views/loop.js';
import { sharesOf } from '../src/core/stats.js';
import { EXPORTS as PRIVATE_EXPORTS } from '../src/entries/private.js';
import { useByLine, useBySort, useByCell } from '../src/views/cards.js';
import { renderRoute, useFront, usesUtcDays } from '../src/views/page.js';
import { summaryView } from '../src/views/front.js';
import { ACSI } from '../src/core/public-strings.js';
import { buildFailure } from '../src/views/failure.js';
import { runName, hasCron } from '../src/views/ops.js';
import { applyCap, SKIP_OVER, refreshCap, markScroller, skipTarget } from '../src/views/bits.js';
import { runsTable } from '../src/views/subject.js';
import { agentMadeRows, spendWeeks, spendAnswer, weekFrom } from '../src/views/impact.js';
import { conversionTotals, conversionView, conversionBody, PLANNER_CHANGE } from '../src/private/conversion.js';
import { utilityTotals, periodStart, inPeriod, NO_USE } from '../src/views/utility.js';
import { textOf, findAll, h, toDom, SVG_TAGS } from '../src/core/h.js';
// The href attribute values read off the rendered links, as a set: a link is matched by exact equality, never as a substring.
const hrefSet = (hrefs) => new Set(hrefs);
import { hashFor, parseRoute, plainHash, GROUPS as ROUTE_GROUPS } from '../src/core/route.js';
import { sectionItems, skillItems } from '../src/core/items.js';
import { trendingRows, changeNodes } from '../src/views/trending.js';
import { changeRows, pullKind, pullSubject, checkWhy } from '../src/views/changes.js';
import { LOOP_KINDS, LOOP_TITLE, LOOP_BRANCH, isLoopPull, LIST_CAP } from '../src/views/loop.js';
import { fmtUsd, fmtDay, fmtCalendarDay, fmtDayKey, fmtWeekStart, fmtResetLabel, weekKeyOf, dayKeysBetween } from '../src/core/format.js';
import { weekChart } from '../src/views/weekchart.js';
import { STRINGS, useVoice } from '../src/core/strings.js';

// The front page is set by the public entries (src/entries/public.js, artifact.js).
useFront(summaryView);

const HERE = path.dirname(fileURLToPath(import.meta.url));
/* The display file the suite runs under (test/run.js pins explorer/display.json to it for every src import). */
const TEST_DISPLAY = path.join(HERE, 'display.test.json');
const EXPLORER = path.resolve(HERE, '..');
const REPO = path.resolve(EXPLORER, '..');
const PAGE = path.join(REPO, 'tool', 'index.html');
const PRIVATE_PAGE = path.join(REPO, 'dashboard', 'page', 'index.html');
const DATASETS = path.join(REPO, 'dashboard', 'page', 'datasets.json');
const ARTIFACT_PAGE = path.join(EXPLORER, 'dist', 'artifact', 'index.html');

let passed = 0;
const failures = [];
async function test(name, fn) {
  try { await fn(); passed += 1; } catch (e) { failures.push(name + ': ' + e.message); }
}
function eq(actual, expected, what) {
  if (actual !== expected) throw new Error((what || 'value') + ': expected ' + JSON.stringify(expected) + ', got ' + JSON.stringify(actual));
}
function ok(cond, what) { if (!cond) throw new Error(what || 'assertion failed'); }

/* A fake Dashboard runtime: dash.data(id) answers { status, data } from a
   table the test sets, dash.onData(fn) records fn, fire() calls them all. */
function fakeDash(table) {
  const listeners = [];
  const reads = [];
  return {
    table, reads, listeners,
    data(id) { reads.push(id); return Object.prototype.hasOwnProperty.call(table, id) ? table[id] : { status: 'error' }; },
    onData(fn) { listeners.push(fn); },
    fire() { listeners.forEach((fn) => fn()); }
  };
}
/* The account week the data document carries (evals/account-week.yml). */
const CALENDAR = { anchor: '2026-10-26T17:00:00Z', manual_resets: ['2026-11-04T18:15:00Z'], cost_start: '2026-10-19T17:00:00Z' };
const doc = (extra) => Object.assign({ schema_version: SCHEMA_VERSION, generated_at: '2026-10-31T21:00:00Z', skills: [], guidance: { sections: [] }, calendar: CALENDAR }, extra);
/* Display rates (spend.rates): $0.50 of eval runs and $10 of threads per point, so points read off by eye. */
const RATES = { eval_usd_per_point: 0.5, scheduled_task_usd_per_point: 2, thread_usd_per_point: 10 };
const SPEND_RATES = { generated_at: '2026-11-12T01:00:00Z', weeks: [], total: null, rates: RATES };

/* Every string a script holds as data: string literals and template text. */
function stringsIn(js) {
  const out = [];
  const ast = acorn.parse(js, { ecmaVersion: 'latest', sourceType: 'script' });
  (function walk(n) {
    if (!n || typeof n.type !== 'string') return;
    if (n.type === 'Literal' && typeof n.value === 'string') out.push(n.value);
    if (n.type === 'TemplateElement') out.push(n.value.cooked);
    for (const [k, v] of Object.entries(n)) {
      if (k === 'type') continue;
      if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === 'object') walk(v);
    }
  })(ast);
  return out;
}
/* Every identifier a script names, `dash` in `dash.data` included. */
function identifiersIn(js) {
  const out = new Set();
  const ast = acorn.parse(js, { ecmaVersion: 'latest', sourceType: 'script' });
  (function walk(n) {
    if (!n || typeof n.type !== 'string') return;
    if (n.type === 'Identifier') out.add(n.name);
    for (const [k, v] of Object.entries(n)) {
      if (k === 'type') continue;
      if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === 'object') walk(v);
    }
  })(ast);
  return out;
}
/* A tree's text on one line; a table's head cells; many rows for a capped list. */
const flat = (node) => textOf(node).replace(/\s+/g, ' ');
/* A page without the word list at its foot, which names every term. */
const aboveFoot = (node) => ({ ...node, children: node.children.filter((n) => !(n.attrs && n.attrs.class === 'foot')) });
const rowsOfTable = (node, i) => findAll(node, (n) => n.tag === 'table')[i || 0];
const headsOf = (t) => findAll(t, (n) => n.tag === 'th').map((th) => th.children.map(textOf).join('').trim());
const manyPulls = (n) => Array.from({ length: n }, (_, i) => ({ repo: 'o/r', number: i + 1, title: 'T' + i, head_ref: 'b', state: i % 2 ? 'merged' : 'open', created_at: '2026-11-10T00:00:00Z',
  updated_at: '2026-11-11T00:00:00Z', merged_at: i % 2 ? '2026-11-11T00:00:00Z' : null, url: 'https://github.com/o/r/pull/' + (i + 1) }));
const manyIssues = (n) => Array.from({ length: n }, (_, i) => ({ repo: 'o/r', number: i + 1, title: 'I' + i, state: 'open', created_at: '2026-11-10T00:00:00Z', updated_at: '2026-11-11T00:00:00Z', url: 'https://github.com/o/r/issues/' + (i + 1) }));

/* What a bundle leaks of the private dashboard: dataset ids (other than
   `explorer`, the one the dashboard adapter reads) held as strings, and any
   reference to the dashboard runtime. */
function privateLeaks(js) {
  const ids = Object.keys(JSON.parse(fs.readFileSync(DATASETS, 'utf8'))).filter((id) => id !== DATASET_ID);
  if (ids.length < 5) throw new Error('dashboard/page/datasets.json lists only ' + ids.length + ' datasets');
  const strings = new Set(stringsIn(js));
  const leaks = ids.filter((id) => strings.has(id)).map((id) => 'dataset id ' + id);
  if (identifiersIn(js).has('dash')) leaks.push('identifier dash');
  if (/\bdash\./.test(js)) leaks.push('text dash.');
  return leaks;
}
const inlineScripts = (html) => [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script\b[^>]*>/gi)].map((m) => m[1]);

await test('every SVG element name the page draws is in SVG_TAGS, so it gets the SVG namespace', () => {
  const known = ['svg', 'g', 'path', 'rect', 'line', 'polyline', 'polygon', 'circle', 'ellipse', 'text', 'tspan', 'title', 'defs', 'use', 'clipPath', 'linearGradient', 'stop', 'marker'];
  const used = new Set();
  const walkDir = (d) => fs.readdirSync(d, { withFileTypes: true }).forEach((e) => {
    const f = path.join(d, e.name);
    if (e.isDirectory()) return walkDir(f);
    if (!f.endsWith('.js')) return;
    (function walk(n) {
      if (!n || typeof n.type !== 'string') return;
      if (n.type === 'CallExpression' && n.callee.type === 'Identifier' && n.callee.name === 'h' && n.arguments[0] && n.arguments[0].type === 'Literal') used.add(n.arguments[0].value);
      for (const [k, v] of Object.entries(n)) { if (k === 'type') continue; if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === 'object') walk(v); }
    })(acorn.parse(fs.readFileSync(f, 'utf8'), { ecmaVersion: 'latest', sourceType: 'module' }));
  });
  walkDir(path.join(EXPLORER, 'src'));
  const svg = known.filter((t) => used.has(t));
  ok(svg.includes('polygon') && svg.includes('rect'), 'the scan finds the drawn tags: ' + svg);
  const missing = svg.filter((t) => !SVG_TAGS.has(t));
  eq(missing.join(','), '', 'drawn SVG tags missing from SVG_TAGS');
});
await test('the weekly chart break mark becomes an SVG-namespace element', () => {
  const made = [];
  const doc = { createTextNode: (t) => ({ text: t }), createElement: (t) => ({ ns: null, t, setAttribute() {}, addEventListener() {}, appendChild() {} }),
    createElementNS: (ns, t) => { const e = { ns, t, setAttribute() {}, addEventListener() {}, appendChild() {} }; made.push(e); return e; } };
  const wk = (a, b) => ({ label: 'w', a, b });
  toDom(weekChart([wk(0, 0), wk(498, 0), wk(1, 11), wk(0, 3)], ['Local blocks', 'CI blocks'], 'a', 't', []), doc);
  const poly = made.filter((e) => e.t === 'polygon');
  eq(poly.length, 1, 'one break mark');
  eq(poly[0].ns, 'http://www.w3.org/2000/svg');
});
await test('gray means "without the fix", so the weekly chart draws no series in it', () => {
  const node = weekChart([{ label: 'w', a: 2, b: 3 }], ['Local blocks', 'CI blocks'], 'a', 't', []);
  const fills = findAll(node, (n) => n.tag === 'rect' && /--s/.test(n.attrs.fill || '')).map((n) => n.attrs.fill);
  eq(fills.join(), 'var(--s1),var(--s3)');
});
// --- dashboard adapter ---------------------------------------------------------
// --- drawing errors are not file errors (the dashboard's Activity log, Dec 9) ---
await test('a drawing error is reported as one, with its message, not as an unreadable file', () => {
  const t = textOf(buildFailure({ kind: 'render', url: DEFAULT_DATA_URL, detail: 'TypeError: x is undefined' }));
  ok(t.includes('TypeError: x is undefined'), 'names the error');
  ok(!t.includes(STRINGS.failParse), 'does not blame the file');
  ok(!t.includes(STRINGS.failFile(DEFAULT_DATA_URL)), 'does not point at the file');
});
await test('the app reports a thrown view as a drawing error, never as kind parse', () => {
  const src = fs.readFileSync(path.join(EXPLORER, 'src', 'app.js'), 'utf8');
  ok(src.includes("buildFailure({ kind: 'render'"), 'the drawing catch reports kind render');
  ok(!src.includes("buildFailure({ kind: 'parse'"), 'the app itself never claims the file is unreadable; only the loader can');
});
await test('one throwing Activity log panel stays in its panel; the rest still draw', () => {
  const boom = () => { throw new TypeError('rows.map is not a function'); };
  const ext = Object.assign(makeExt(fakeDash({ run_stream: { status: 'ok', data: [{ key: 'k1', at: '2026-11-12T10:00:00Z', kind: 'workflow', source: 's', name: 'N', title: 'T', state: 'Failed', duration_s: 5, link: null }] } })), { opsTop: boom, opsBottom: boom });
  const quiet = console.error; console.error = () => {};
  let t;
  try { t = textOf(renderPrivate(doc(), { name: 'activity', id: null }, { ext })); } finally { console.error = quiet; }
  ok(t.includes(STRINGS.panelFail('TypeError: rows.map is not a function')), 'the failing panel says why');
  ok(t.includes(P.runsHeading), 'the other panels still draw');
});
await test('readDashboard returns the document from the explorer dataset', () => {
  const d = doc({ newest_run: '2026-10-30T00:00:00Z' });
  const dash = fakeDash({ explorer: { status: 'ok', data: d } });
  const res = readDashboard(dash);
  eq(res.ok, true);
  eq(res.doc, d, 'the same object, unchanged');
  eq(dash.reads.join(','), 'explorer', 'reads the explorer dataset only');
});
await test('readDashboard reports loadData-shaped failures', () => {
  eq(readDashboard(fakeDash({ explorer: { status: 'loading' } })).kind, 'loading');
  eq(readDashboard(fakeDash({ explorer: { status: 'error' } })).kind, 'fetch');
  eq(readDashboard(fakeDash({})).kind, 'fetch', 'no such dataset');
  eq(readDashboard({ data() { throw new Error('runtime gone'); } }).kind, 'fetch', 'a throwing runtime');
  eq(readDashboard(fakeDash({ explorer: { status: 'ok', data: [1, 2] } })).kind, 'parse', 'rows, not a document');
  const old = readDashboard(fakeDash({ explorer: { status: 'ok', data: doc({ schema_version: 99 }) } }));
  eq(old.kind, 'schema'); eq(old.got, '99');
});
await test('dashboardSource renders now and again on every onData', () => {
  const dash = fakeDash({ explorer: { status: 'loading' } });
  const seen = [];
  dashboardSource(dash).start({ onDoc: (d, url) => seen.push(['doc', d.generated_at, url]), onFail: (r) => seen.push(['fail', r.kind]) });
  eq(dash.listeners.length, 1, 'subscribes once');
  eq(seen.length, 0, 'a loading dataset reports nothing yet');
  dash.table.explorer = { status: 'ok', data: doc() };
  dash.fire();
  dash.table.explorer = { status: 'ok', data: doc({ generated_at: '2026-11-01T00:00:00Z' }) };
  dash.fire();
  dash.table.explorer = { status: 'error' };
  dash.fire();
  eq(JSON.stringify(seen), JSON.stringify([['doc', '2026-10-31T21:00:00Z', null], ['doc', '2026-11-01T00:00:00Z', null], ['fail', 'fetch']]));
});
await test('dashboardSource reports a ready dataset at once', () => {
  const dash = fakeDash({ explorer: { status: 'ok', data: doc() } });
  let n = 0;
  dashboardSource(dash).start({ onDoc: () => { n += 1; }, onFail: () => { throw new Error('no failure expected'); } });
  eq(n, 1);
});

// --- the private build's own pieces -----------------------------------------------------
const okData = (rows) => ({ status: 'ok', data: rows });
await test('privateSource merges explorer_private in with a Private mark, and works without it', () => {
  const pub = doc({ skills: [{ name: 'example-public' }], evals: { runs: [{ id: 1 }], bare_runs: [] } });
  const priv = doc({ skills: [{ name: 'example-private' }], evals: { runs: [{ id: 2 }], bare_runs: [{ id: 3 }] } });
  const seen = [];
  const dash = fakeDash({ explorer: okData(pub), explorer_private: okData(priv) });
  privateSource(dash).start({ onDoc: (d) => seen.push(d), onFail: () => { throw new Error('no failure expected'); } });
  eq(seen.length, 1);
  eq(seen[0].skills.map((x) => x.name + ':' + (x.private === true)).join(','), 'example-public:false,example-private:true');
  eq(seen[0].evals.runs.length, 2); eq(seen[0].evals.bare_runs.length, 1);
  eq(pub.skills.length, 1, 'the public document is not changed in place');
  const alone = [];
  privateSource(fakeDash({ explorer: okData(pub), explorer_private: { status: 'loading' } })).start({ onDoc: (d) => alone.push(d), onFail: () => {} });
  eq(alone[0], pub, 'without the optional dataset the document passes through');
  eq(PRIVATE_DATASET_ID, 'explorer_private');
  eq(mergePrivate(pub, null), pub);
});
await test('placeholder rows never reach a panel, and an empty dataset hides it', () => {
  const dash = fakeDash({ waiting: okData([{ id: 'none', item: 'Nothing' }]), checkins: okData([{ id: 'none' }, { id: 'k', when: '2026-10-26' }]),
    routines: { status: 'loading' } });
  eq(rowsOf(dash, 'waiting').length, 0);
  eq(some(dash, 'waiting'), null);
  eq(rowsOf(dash, 'checkins').length, 1);
  eq(rowsOf(dash, 'routines'), null, 'loading');
  eq(rowsOf(dash, 'no_such'), null, 'missing');
  const ext = makeExt(dash);
  eq(ext.runs(), null, 'no run_stream: the panel hides, with no public runs in its place');
  eq(ext.cost(doc()), null);
});
await test('the Needs you list merges half-built issues, document alerts and fires without results, medium first', () => {
  const dash = fakeDash({ half_built_issues: okData([{ key: 'k1', state: 'open', kind: 'partial', severity: 'low', title: 'Low one', url: 'https://github.com/example-owner/r/issues/1' },
    { key: 'k2', state: 'closed', kind: 'broken', severity: 'high', title: 'Closed', url: null }]) });
  const d = doc({ alerts: [{ kind: 'retire', name: 'example-skill', subject: 'skill', text: 'due for removal' }],
    fires_without_results: { without_results: 2, rejected: 0, counted: 9, since: '2026-10-30T00:00:00Z', sweeps: [] } });
  const rows = attentionRows(dash, d);
  eq(rows.length, 3, 'the closed issue is left out');
  eq(rows[0].severity, 'medium');
  ok(rows.map((r) => r.what).join(' | ').includes('Low one'), 'the half-built issue');
  ok(rows.map((r) => r.what).join(' | ').includes('2 of 9 eval starts'), 'the fires line says out of how many');
  eq(attentionRows(fakeDash({}), doc()).length, 0);
});
await test('a fixture-queue finding filed as an open half-built issue is listed once, as the issue', () => {
  const id = 'skills-evals/fixture-queue-unused-fixture-guidance-example-section-fx';
  const other = 'skills-evals/fixture-queue-unused-fixture-guidance-example-section-gx';
  const dash = fakeDash({ half_built_issues: okData([{ key: 'k1', state: 'open', kind: 'broken', severity: 'high', title: 'Filed', url: 'https://github.com/example-owner/r/issues/1', finding_id: id },
    { key: 'k2', state: 'closed', kind: 'broken', severity: 'high', title: 'Closed', url: null, finding_id: other }]) });
  const f = (fid) => ({ finding_id: fid, kind: 'broken', severity: 'high', subject: 'guidance/example-section', url: 'https://github.com/example-owner/r/tree/main/x' });
  const rows = attentionRows(dash, doc({ fixture_queue: { findings: [f(id), f(other)] } }));
  eq(rows.length, 2, JSON.stringify(rows));
  eq(rows.filter((r) => r.family === 'half-built').length, 1, 'the issue');
  eq(rows.filter((r) => r.family === 'fixture').length, 1, 'only the finding with no open issue');
});
await test('a regression alert is not a Needs attention row: it is trending toward removal, in its own table', () => {
  const d = doc({ alerts: [{ kind: 'regression', name: 'example-skill', subject: 'skill', model: 'claude-opus-5-5', fixture: 'fx-one', verdict: 'regressed', measure: 'judge',
    previous: 7.5, current: 6.0000000000000009, drop: 1.5000000000000009, threshold: 1, noise: 0.472189541352795, text: 'x', url: 'https://github.com/example-owner/r/issues/5' }] });
  eq(attentionRows(fakeDash({}), d).length, 0, 'not an attention row');
  const t = textOf(renderRoute(d, { name: 'changes', id: null }, {}));
  ok(!textOf(aboveFoot(renderPrivate(d, { name: 'needs', id: null }, { ext: makeExt(fakeDash({})) }))).includes(STRINGS.trendingHeading), 'Needs you no longer repeats it');
  ok(t.includes(STRINGS.trendingHeading) && /fell from 7\.50 to 6\.00, a drop of 1\.50\.\s+An alert needs a drop of at least 1\.00/.test(t.replace(/\s+/g, ' ')), t);
  ok(!/\d\.\d{3,}/.test(t), 'no long decimal on the page: ' + t);
});
await test('a regression alert on a subject the loop decided to keep is not trending toward removal', () => {
  const reg = (name, subject) => ({ kind: 'regression', name: name, subject: subject, model: 'claude-sonnet-5-5', fixture: 'fx-one', verdict: 'regressed',
    measure: 'objective', previous: 0.75, current: 0.25, drop: 0.5, threshold: 0.15, noise: 0.31, text: name + ' regressed on fx-one.', url: 'https://github.com/example-owner/r/issues/7' });
  const d = doc({ alerts: [reg('kept-section', 'guidance'), reg('open-section', 'guidance'), reg('kept-skill', 'skill')],
    skills: [{ name: 'kept-skill', status: 'covered', verdict: 'keep', runs: [] }],
    guidance: { sections: [{ id: 'kept-section', verdict: 'keep', runs: [] }, { id: 'open-section', verdict: 'insufficient', runs: [] }] } });
  const chips = Object.fromEntries(sectionItems(d).map((s) => [s.id, s.chip]));
  eq(chips['kept-section'], 'helps', 'a kept section keeps its verdict chip');
  eq(chips['open-section'], 'worse', 'an undecided section with a regression still trends toward removal');
  eq(skillItems(d)[0].chip, 'helps', 'a kept skill keeps its verdict chip');
  eq(trendingRows(d, 'all').map((r) => r.name).join(','), 'open-section', 'only the undecided subject is in the trending table');
  // A fall on a decided subject decides nothing, so it never needs attention:
  // it is a table of its own, information only.
  eq(trendingRows(d, 'all', true).map((r) => r.name).join(','), 'kept-section,kept-skill', 'the decided subjects are in the verdict-stands table');
  eq(attentionRows(fakeDash({}), d).length, 0, 'no regression is a Needs attention row');
  // Each Results list keeps the decided subjects, folded.
  const listed = (name) => textOf(renderRoute(d, { name, id: null }, {})).replace(/\s+/g, ' ');
  for (const [route, count, subject] of [['guidance', 1, 'kept-section'], ['skills', 1, 'kept-skill']]) {
    const t = listed(route);
    ok(t.includes(STRINGS.alertRegressionDecided + ' (' + count + ')') && t.includes(subject), route + ' folds the decided subjects: ' + t);
    ok(t.includes(STRINGS.settledNote.slice(0, 40)), 'with the note that nothing is needed');
    ok(!t.includes(STRINGS.alertRegressionDecided + ': ' + subject), 'not as an alert line');
  }
  ok(!textOf(renderRoute(d, { name: 'summary', id: null }, {})).includes(STRINGS.alertRegressionDecided), 'the public summary lists no alerts');
});
await test('an alert filed as a half-built issue is listed once, as the issue', () => {
  const copy = { kind: 'loaded-copy', subject: 'skill', name: 'some-skill', surface: 'cloud', loaded: 'aaaaaaaaaaaa', main: 'bbbbbbbbbbbb',
    finding_id: 'skills-evals/loaded-copy-some-skill-cloud' };
  const d = doc({ alerts: [copy] });
  eq(attentionRows(fakeDash({}), d).length, 1, 'with no issue yet the alert is the row');
  const dash = fakeDash({ half_built_issues: okData([{ key: 'k1', state: 'open', kind: 'broken', severity: 'medium', title: 'Loaded copy: cloud sessions load an old copy of some-skill',
    url: 'https://github.com/example-owner/r/issues/9', repo: 'example-owner/r', finding_id: 'skills-evals/loaded-copy-some-skill-cloud' }]) });
  const rows = attentionRows(dash, d);
  eq(rows.length, 1, 'one row, not two');
  eq(rows[0].family, 'half-built', 'the issue is the row');
});
await test('the allowance and routine health come from their datasets', () => {
  const cap = capUse([{ points: 40.5, account_week_used: 70, account_reading_at: '2026-11-04T03:30:10Z', week_resets_at: '2026-11-09T17:00:00Z' }],
    [{ setting: 'weekly_cap', value: 1 }, { setting: 'stop_when_account_above', value: 0.9 }, { setting: 'per_run_cap', value: 0.01 }, { setting: 'per_run_overrun', value: 0.002 }]);
  eq(cap.spent, 40.5); eq(cap.cap, 100); eq(cap.stop, 90); eq(cap.room, 59.5);
  eq(Math.round(cap.reservation * 1000) / 1000, 1.2);
  eq(capUse(null, []), null);
  const rh = routineHealth([{ health: 'OK' }, { health: 'Stalled' }, { health: 'Not run yet' }]);
  eq(JSON.stringify(rh), '{"active":3,"ok":1,"fresh":1,"attention":1,"due":2}');
  // Every shape of mix: healthy, not run yet and needing a look always add up to the rows the table lists.
  for (const mix of [[], ['OK'], ['Not run yet'], ['OK', 'Late', 'Not run yet', 'Failing', 'Paused', 'Check', 'Not run yet']]) {
    const r = routineHealth(mix.map((health) => ({ health })));
    eq(r.ok + r.fresh + r.attention, r.active, mix.join(','));
    eq(r.active, mix.length);
    eq(r.due, r.ok + r.attention, 'on time counts only routines with a run due: ' + mix.join(','));
  }
});
await test('the private build has four tabs, Today first, and speaks to "you"', () => {
  eq(GROUPS.join(','), 'needs,activity,private,setup');
  eq(GROUPS.map((g) => P.tabs[g]).join(','), 'Today,Activity,Private use and cost,Setup');
  const dash = fakeDash({ waiting: okData([{ id: 'w1', item: 'Approve the example hook', where: 'example-owner/r', link: 'https://github.com/example-owner/r/pull/3', since: '2026-10-30T00:00:00Z' }]) });
  useVoice('you');
  try {
    const node = renderPrivate(doc(), { name: 'needs', id: null }, { ext: makeExt(dash) });
    const t = textOf(node);
    eq(flat(findAll(node, (n) => n.tag === 'h1')[0]).trim(), '1 thing is waiting on you');
    ok(t.includes('Approve the example hook') && t.includes('example-owner/r') && P.tabs.needs === 'Today', t);
    ok(!/the owner/.test(t), 'no third person in the private voice');
    const hrefs = findAll(node, (n) => n.tag === 'a').map((n) => n.attrs.href);
    ok(hrefSet(hrefs).has('https://github.com/example-owner/r/pull/3'), 'the waiting item links to its page');
    ok(hrefs.every((u) => /^(https:\/\/github\.com\/|#\/[a-z]+$)/.test(u)), 'only GitHub and this page: ' + hrefs.join(' '));
  } finally { useVoice('owner'); }
  const pub = textOf(renderRoute(doc(), { name: 'needs', id: null }, {}));
  ok(!pub.includes('Approve the example hook'), 'no Needs you content without the private overlays');
});
await test('every route renders with the private overlays and every dataset empty or loading', () => {
  const ext = makeExt(fakeDash({}));
  for (const [name, id] of [['needs', null], ['activity', null], ['private', null], ['skills', 'x'], ['moved', '#/hooks']]) {
    ok(textOf(renderPrivate(doc(), { name, id }, { ext })).length > 0, name);
  }
});

// --- made by agents (agent_made, _agent-guidance#451) ---------------------------------------
const amRow = (o) => ({ total: 0, by_origin: { agent: 0, loop: 0, person: 0, unknown: 0 }, agent_under_rule: 0, agent_verdicts: {}, ...o });
const amDoc = () => doc({ agent_made: {
  rule_since: '2026-10-26T14:40:02Z',
  items: [
    { kind: 'check', id: 'demo-check', origin: 'agent', created: '2026-10-30T00:00:00Z', commit: 'aaaaaaaaaaaa', method: 'trailer', under_rule: true, trigger: 'approved', source: 'session', impact: { runs: 12, blocked: 3, verdict: 'blocks' } },
    { kind: 'skill', id: 'demo-skill', origin: 'agent', created: '2026-09-24T00:00:00Z', commit: 'bbbbbbbbbbbb', method: 'first-add', under_rule: false, trigger: null, source: null, impact: { invocations: 5, verdict: 'keep' } },
    { kind: 'section', id: 'demo-section', origin: 'person', created: '2026-08-01T00:00:00Z', commit: 'cccccccccccc', method: 'first-appearance', under_rule: false, impact: { verdict: null, current_text_runs: 0 } }],
  summary: {
    check: amRow({ total: 1, by_origin: { agent: 1, loop: 0, person: 0, unknown: 0 }, agent_under_rule: 1, agent_verdicts: { blocks: 1 }, agent_triggers: { asked: 0, approved: 1, unasked: 0, unknown: 0 }, agent_from_memory: 1, agent_runs: 12, agent_blocked: 3 }),
    skill: amRow({ total: 1, by_origin: { agent: 1, loop: 0, person: 0, unknown: 0 }, agent_verdicts: { keep: 1 }, agent_triggers: { asked: 0, approved: 0, unasked: 0, unknown: 1 }, agent_invocations: 5, loop_edits: 2 }),
    section: amRow({ total: 1, by_origin: { agent: 0, loop: 0, person: 1, unknown: 0 } }) } } });
await test('made by agents: absent is not reported', () => {
  for (const d of [doc(), doc({ agent_made: null })]) eq(agentMadeRows(d), null);
  ok(!textOf(renderRoute(doc(), { name: 'spend', id: null }, {})).includes(STRINGS.agentMade), 'no panel without the block');
});
await test('made by agents: counts by kind, agent items newest first, linked to their pages', () => {
  const r = agentMadeRows(amDoc());
  eq(r.kinds.map((k) => [k.kind, k.total, k.agent, k.afterRule].join(':')).join(','), 'check:1:1:1,skill:1:1:0,section:1:0:0');
  // The summed line counts check executions, not hook runs (2026-12-08).
  eq(r.kinds[0].impact, '12 check executions, 3 blocked; verdicts: blocks 1');
  eq(r.kinds.map((k) => k.loopEdits).join(','), '0,2,0');
  const facts = flat(renderRoute(amDoc(), { name: 'spend', id: null }, {}));
  ok(facts.includes('2 loop edits') && facts.includes('Made by 1 agent.') && facts.includes('Made by 1 person.'), 'loop edits counted: ' + facts);
  for (const line of ['Hard checks: 1', 'Skills: 1', 'Guidance sections: 1']) ok(facts.includes(line), line + ': ' + facts);
  eq(r.items.map((i) => i.id).join(','), 'demo-check,demo-skill');
  const node = renderRoute(amDoc(), { name: 'spend', id: null }, {});
  ok(textOf(node).includes(STRINGS.agentMade), 'panel shown');
  const hrefs = findAll(node, (n) => n.tag === 'a').map((n) => n.attrs.href);
  ok(hrefSet(hrefs).has('#/hooks/demo-check') && hrefSet(hrefs).has('#/skills/demo-skill'), hrefs.join(' '));
  ok(!hrefSet(hrefs).has('#/guidance/demo-section'), 'person-made items are counted, not listed');
});

await test('made by agents: Captures trailers that name nothing listed are noted, only when there are some', () => {
  const withKey = (u) => { const d = amDoc(); d.agent_made.unmatched_captures = u; return d; };
  const note = (d) => textOf(renderRoute(d, { name: 'spend', id: null }, {}));
  const shown = 'Not counted: 8 Captures trailers in guidance and 1 in acsi-agentskills name nothing this page lists.';
  ok(note(withKey({ guidance: 8, 'acsi-agentskills': 1 })).includes(shown), 'shown with counts');
  ok(note(withKey({ guidance: 0, 'acsi-agentskills': 2 })).includes('Not counted: 2 Captures trailers in acsi-agentskills name nothing'), 'zero counts are left out');
  ok(!note(withKey({ guidance: 0, 'acsi-agentskills': 0 })).includes('Not counted'), 'all zero: omitted');
  ok(!note(amDoc()).includes('Not counted'), 'key missing: omitted');
});

await test('made by agents: the split by cause reads as counts per kind, with a cause per item', () => {
  const r = agentMadeRows(amDoc());
  eq(r.kinds.map((k) => [k.asked, k.approved, k.unasked, k.unclassified, k.fromMemory].join('')).join(','), '01001,00010,00000');
  const text = flat(renderRoute(amDoc(), { name: 'spend', id: null }, {}));
  const W = STRINGS.agentCounts;
  ok(text.includes('1 ' + W.approved + ', 1 ' + W.fromMemory + ', 1 ' + W.afterRule), text);
  ok(text.includes('1 ' + W.unclassified + ', 2 loop edits'), text);
  ok(!text.includes('0 ' + W.asked) && !text.includes('0 ' + W.unasked), 'no zero counts');
  ok(text.includes(STRINGS.colCause) && text.includes('Approved \u00b7 session'), 'a classified item reads its cause');
  ok(!text.includes('By agents'), 'the single column is gone');
});

await test('made by agents: each item says what it enforces under its name, and phones stack the items', () => {
  const d = amDoc();
  d.agent_made.items[0].what = 'Refuses a demo commit.';
  const node = renderRoute(d, { name: 'spend', id: null }, {});
  const tables = findAll(node, (n) => n.tag === 'table' && /\bstack\b/.test(n.attrs.class || '') && headsOf(n).includes(STRINGS.colCause));
  ok(tables.length === 2, 'the recent and the older items stack');
  const names = tables.flatMap((t) => findAll(t, (n) => n.tag === 'td' && n.attrs['data-label'] === STRINGS.colName));
  ok(names.every((n) => n.attrs.class === 'name'), 'the name cell is the wide one');
  // No description (an older document): the kind alone, never a stray colon.
  eq(names.map((n) => flat(findAll(n, (x) => x.attrs && x.attrs.class === 'desc')[0]).trim()).join('|'), 'Hard check: Refuses a demo commit.|Skill');
});

// --- fixture requests (ported from dashboard/build.py's fixture_queue) ----------------------
const FQ_REF = Date.parse('2026-11-03T12:00:00Z');
const fqDoc = (kw) => ({ fixture_queue: Object.assign({
  schema: 1, generated_at: '2026-11-03T10:00:00Z',
  requests: [
    { issue: 11, kind: 'needs-fixtures', subject: 'demo-new', state: 'open', opened_at: '2026-11-02T12:00:00Z', closed_at: null, prs: [] },
    { issue: 12, kind: 'needs-harder-fixtures', subject: 'demo-old', state: 'open', opened_at: '2026-10-30T00:00:00Z', closed_at: null,
      prs: [{ number: 40, state: 'closed', merged_at: null }, { number: 44, state: 'merged', merged_at: '2026-11-01T00:00:00Z' }] },
    { issue: 13, kind: 'needs-trigger-set', subject: 'demo-done', state: 'closed', opened_at: '2026-10-01T00:00:00Z', closed_at: '2026-10-05T00:00:00Z', prs: [] }],
  fixtures: [
    { path: 'evals/demo-old/a', subject: 'demo-old', origin_kind: 'real-work', request: 12, runs: 4, cost_usd: 1.25 },
    { path: 'evals/demo-old/b', subject: 'demo-old', origin_kind: 'invented', request: 12, runs: 2, cost_usd: 0.5 },
    { path: 'evals/other/c', subject: 'other', origin_kind: 'invented', request: 99, runs: 7, cost_usd: 9.0 }],
  totals: { requests_open: 2, requests_closed: 1 }, findings: [] }, kw || {}) });
await test('fixture requests: null or absent is not reported', () => {
  for (const d of [{}, { fixture_queue: null }, { fixture_queue: { schema: 1 } }]) eq(fixtureQueue(d, FQ_REF), null);
});
await test('fixture requests fold in PRs and fixtures and sort open, oldest first', () => {
  const q = fixtureQueue(fqDoc(), FQ_REF);
  eq(q.rows.map((r) => r.issue).join(','), '12,11,13');
  const old = q.rows[0];
  eq([old.kind, old.subject, old.state].join('|'), 'harder evals|demo-old|open');
  eq(old.ageDays, 4.5, 'full precision; the view rounds');
  eq([old.prs, old.prUrl, old.merged].join('|'), '2|https://github.com/' + DATA_REPO + '/pull/44|true');
  eq([old.fixtures, old.realWork, old.runs, old.costUsd].join('|'), '2|1|6|1.75');
  eq(old.issueUrl, 'https://github.com/' + DATA_REPO + '/issues/12');
  const nw = q.rows[1];
  eq([nw.kind, nw.prs, nw.prUrl, nw.merged, nw.fixtures].join('|'), 'new evals|0||false|0');
  const done = q.rows[2];
  eq([done.kind, done.state, done.ageDays].join('|'), 'trigger set|closed|');
  eq(fixtureQueue(fqDoc({ findings: [{ kind: 'stuck-pr', severity: 'high' }] }), FQ_REF).findings.length, 1);
  eq(fixtureQueue(fqDoc({ requests: [], fixtures: [] }), FQ_REF).rows.length, 0);
});
await test('a guidance regression names its pair, so its alone and in-situ alerts differ', () => {
  const base = { kind: 'regression', subject: 'guidance', name: 's', fixture: null, measure: 'advantage', previous: 0.2, current: 0 };
  const said = (a) => changeNodes(a).map((n) => (typeof n === 'string' ? n : textOf(n))).join('');
  ok(said(Object.assign({ pair: 'alone' }, base)).startsWith(STRINGS.alertPair.alone));
  ok(said(Object.assign({ pair: 'in_situ' }, base)).startsWith(STRINGS.alertPair.in_situ));
  ok(said(Object.assign({ pair: 'alone' }, base)) !== said(Object.assign({ pair: 'in_situ' }, base)));
  eq(said(base), said(Object.assign({ pair: 'other' }, base)), 'no or unknown pair adds nothing');
});
await test('fixture requests: a claimed request reads as claimed and sorts with the open ones', () => {
  const reqs = fqDoc().fixture_queue.requests.map((r) => (r.issue === 11 ? Object.assign({}, r, { claimed: true }) : r));
  const q = fixtureQueue(fqDoc({ requests: reqs }), FQ_REF);
  eq(q.rows.map((r) => r.issue + ':' + r.state).join(','), '12:open,11:claimed,13:closed');
  eq(q.rows[1].ageDays, 1, 'a claimed request is still open, so it has an age');
});

// --- review 2026-11-12, batch A: each fix is tested through the public entry points ----------
await test('C1: fixtures join their request whether it is a number or an issue URL, and the rows add up to the totals', () => {
  const url = (n) => 'https://github.com/' + DATA_REPO + '/issues/' + n;
  const q = fixtureQueue(fqDoc({ fixtures: [
    { path: 'a', subject: 's', origin_kind: 'real-work', request: url(12), runs: 4, cost_usd: 1.25 },
    { path: 'b', subject: 's', origin_kind: 'invented', request: 12, runs: 2, cost_usd: 0.5 },
    { path: 'c', subject: 'o', origin_kind: 'invented', request: url(99), runs: 7, cost_usd: 9 },
    { path: 'd', subject: 'o', origin_kind: 'invented', request: null, runs: 1, cost_usd: 0 },
    { path: 'e', subject: 'o', origin_kind: 'invented', request: 'https://github.com/other-owner/other-repo/issues/12', runs: 1, cost_usd: 0 },
    { path: 'f', subject: 'o', origin_kind: 'invented', request: '12', runs: 1, cost_usd: 0 }] }), FQ_REF);
  eq(q.rows.find((r) => r.issue === 12).fixtures, 3, 'a URL, a numeric and a bare-digit request all reach issue 12');
  eq(q.unlisted.fixtures, 1, 'the fixtures of requests not listed');
  eq(q.noRequest.fixtures, 2, 'no request, or a request in another repository, names no issue here');
  eq(requestIssue('https://github.com/other-owner/other-repo/issues/12'), null);
  eq(requestIssue('12abc'), null); eq(requestIssue(undefined), null); eq(requestIssue(0), null);
  eq(q.rows.reduce((t, r) => t + r.fixtures, 0) + q.unlisted.fixtures + q.noRequest.fixtures, 6, 'rows add up to every fixture');
  eq(q.rows.reduce((t, r) => t + r.runs, 0) + q.unlisted.runs + q.noRequest.runs, 16);
  const text = textOf(renderRoute(doc({ fixture_queue: fqDoc({ fixtures: [{ path: 'c', origin_kind: 'invented', request: url(99), runs: 7, cost_usd: 9 }] }).fixture_queue }), { name: 'changes', id: null }, {}));
  ok(text.includes(STRINGS.fqUnlisted), 'the page shows the unlisted row');
  const node = renderRoute(doc({ fixture_queue: fqDoc({ fixtures: [{ path: 'c', origin_kind: 'invented', request: url(99), runs: 7, cost_usd: 9 }, { path: 'n', origin_kind: 'invented', runs: 1 }] }).fixture_queue }), { name: 'changes', id: null }, {});
  const foot = findAll(node, (n) => n.tag === 'tfoot');
  eq(foot.length, 1, 'the summary rows sit in a tfoot, so sorting cannot move them');
  ok(textOf(foot[0]).includes(STRINGS.fqUnlisted) && textOf(foot[0]).includes(STRINGS.fqNoRequest), textOf(foot[0]));
});
const PULL = (n, title, head, extra) => Object.assign({ repo: 'example-adopter/acsi-agentskills', number: n, title, head_ref: head, state: 'merged',
  created_at: '2026-11-07T10:00:00Z', updated_at: '2026-11-07T11:00:00Z', merged_at: '2026-11-07T11:00:00Z', url: 'https://github.com/example-adopter/acsi-agentskills/pull/' + n }, extra || {});
await test('C2: loop pull requests are selected by head-branch prefix, with the title rule for data older than head_ref', () => {
  const forms = [
    [PULL(1, 'Proposed workflow-path-audit SKILL.md edit (improvement run r1)', 'eval-improve/workflow-path-audit'), 'improve skill'],
    [PULL(2, 'Proposed some-section guidance edit (improvement run r2)', 'eval-guidance-improve/some-section'), 'improve guidance'],
    [PULL(3, 'Add a skill', 'draft-skill/new-thing'), 'draft by branch'],
    [PULL(4, 'Whatever the gate says', 'retire-skill/old-thing'), 'retire skill by branch'],
    [PULL(5, 'Whatever the gate says', 'retire-guidance/old-section'), 'retire guidance by branch'],
    [PULL(6, 'Proposed older-skill SKILL.md edit (improvement run r6)', null), 'title only, old data'],
    [PULL(7, 'Retire skill x: no benefit on every roster model (#70)', null), 'retire title only'],
    [PULL(8, 'Fix a typo', 'fix/typo'), 'not the loop'],
    [PULL(9, 'Improve the docs', 'claude/x'), 'a loop-looking title on a non-loop branch'],
    [PULL(10, 'Remove some-plugin/some-skill: unused (skills-evals removal policy)', null), 'unused removal title only']];
  const rows = changeRows(doc({ generated_at: '2026-11-12T17:00:00Z', activity: { fetched_at: '2026-11-12T17:00:00Z', since: '2026-10-29T17:00:00Z', repos: [], issues: [], runs: [], pulls: forms.map((f) => f[0]) } }));
  const listed = rows.map((r) => r.pr && r.pr.number);
  for (const [p, what] of forms.filter((f) => ![8, 9].includes(f[0].number))) ok(listed.includes(p.number), what + ' is listed');
  ok(!listed.includes(8), 'an ordinary pull request is not');
  ok(!listed.includes(9), 'a known non-loop branch decides, whatever the title says');
});
const ALLOW = (over) => okData([Object.assign({ measure: 'eval_spend_since_reset', points: 54.4, account_week_used: 40, account_reading_at: '2026-11-12T17:00:00Z', week_resets_at: '2026-11-16T17:00:00Z' }, over || {})]);
const BUDGET = okData([{ setting: 'weekly_cap', value: 0.25 }, { setting: 'stop_when_account_above', value: 0.9 }, { setting: 'per_run_cap', value: 0.01 }, { setting: 'per_run_overrun', value: 0.002 }]);
const P_PAST_CAP = 'Use is above the weekly cap, but the guard still reports room';
const needs = (allow) => renderPrivate(doc(), { name: 'needs', id: null }, { ext: makeExt(fakeDash({ eval_allowance: allow, budget: BUDGET })) });
await test('C3: the allowance label names its basis and reset, and a bar over the cap is not red while there is room', () => {
  const full = (n) => findAll(n, (x) => x.tag === 'div' && String(x.attrs && x.attrs.class || '').split(' ').includes('over')).length;
  const rolling = needs(ALLOW({ measure: 'eval_spend_7d', room_points: 3 }));
  ok(textOf(rolling).includes('54.4 of 25 points used in the last 7 days.'), textOf(rolling));
  eq(full(rolling), 0, 'room above 0, so no red bar');
  const reset = textOf(needs(ALLOW({ points: 7 }))).replace(/\s+/g, ' ');
  ok(reset.includes('7.0 of 25 points used since the Monday noon ET reset.'), reset);
  const midweek = textOf(needs(ALLOW({ points: 7, window_start: '2026-11-11T19:15:00Z' }))).replace(/\s+/g, ' ');
  ok(midweek.includes('7.0 of 25 points used since the Wednesday 2:15 PM ET reset.'), 'a manual mid-week reset is labeled from window_start: ' + midweek);
  const sinceOver = needs(ALLOW({ points: 54.4, room_points: 3 }));
  ok(textOf(sinceOver).includes(P_PAST_CAP), 'the since-reset basis gets the note too');
  eq(full(sinceOver), 0);
  const none = needs(ALLOW({ measure: 'eval_spend_7d', points: 90 }));
  eq(full(none), 1, 'no room and over the cap is red');
});
await test('C3: the guard\'s own room_points is used when present, and rows without it still re-derive room', () => {
  const rows = (extra) => [Object.assign({ points: 54.4, pace_room_points: 14.1, account_reading_at: '2026-11-12T17:00:00Z', week_resets_at: '2026-11-16T17:00:00Z' }, extra)];
  const budget = BUDGET.data;
  eq(capUse(rows({ room_points: 3.5 }), budget).room, 3.5, 'room_points wins');
  eq(capUse(rows({ room_points: 0, points: 5 }), budget).room, 0, 'zero room is zero, not the cap left');
  eq(capUse(rows({}), budget).room, 0, 'past the cap a row without it has no room, whatever pace_room_points an old row carries');
  eq(capUse(rows({ points: 5 }), budget).room, 20, 'under the cap it is the cap left');
  const t = textOf(needs(ALLOW({ room_points: 0, points: 90 }))).replace(/\s+/g, ' ');
  ok(t.includes('The limit is reached: no eval starts before the reset, Nov 16, 2026, 12:00 PM ET.'), t);
  ok(flat(needs(ALLOW({ room_points: 3.5 }))).includes('Room for new evals now: about 3.5 points.'), 'room is stated while there is some');
});
await test('the account line says how much of its figure the guard carried over a reset the calendar lacks, only when there is some', () => {
  const rows = (extra) => [Object.assign({ points: 5, account_week_used: 52, account_reading_at: '2026-11-12T17:00:00Z', week_resets_at: '2026-11-16T17:00:00Z' }, extra)];
  const budget = BUDGET.data;
  eq(capUse(rows({ account_carried_points: 38 }), budget).carried, 38, 'passed through');
  for (const none of [{}, { account_carried_points: 0 }, { account_carried_points: null }]) eq(capUse(rows(none), budget).carried, 0, JSON.stringify(none));
  const t = textOf(needs(ALLOW({ account_week_used: 52, account_carried_points: 38 }))).replace(/\s+/g, ' ');
  ok(t.includes('Whole account this week: 52 points, including 38 points from before a limit reset the loop\'s calendar does not list, evals stop at 90 points.'), t);
  for (const none of [{}, { account_carried_points: 0 }]) {
    const u = textOf(needs(ALLOW(Object.assign({ account_week_used: 52 }, none)))).replace(/\s+/g, ' ');
    ok(u.includes('Whole account this week: 52 points, evals stop at 90 points.') && !u.includes('before a limit reset'), u);
  }
});
await test('C4: each panel prints its own block time, never one document time, and the page names its own sources\' times', () => {
  const d = doc({ generated_at: '2026-11-12T16:54:13Z', activity: { fetched_at: '2026-11-12T17:45:57Z', since: '2026-10-29T17:00:00Z', repos: ['example-adopter/skills-evals'],
    runs: [{ repo: 'example-adopter/skills-evals', run_id: 5, workflow: 'CI', title: 'CI', event: 'push', state: 'completed', conclusion: 'success', created_at: '2026-11-12T17:36:00Z', updated_at: '2026-11-12T17:40:00Z', url: 'https://github.com/Adam-S-Daniel/skills-evals/actions/runs/5' }],
    pulls: [], issues: [] }, fixture_queue: Object.assign({}, fqDoc().fixture_queue, { generated_at: '2026-11-12T17:45:00Z' }) });
  const ops = textOf(renderRoute(d, { name: 'activity', id: null }, {})).replace(/\s+/g, ' ');
  ok(ops.includes('Data times: GitHub activity Nov 12, 2026, 12:45 PM ET.'), ops);
  ok(!ops.includes('Data read between'), 'no page-wide range: ' + ops);
  const loop = textOf(renderRoute(d, { name: 'changes', id: null }, {})).replace(/\s+/g, ' ');
  ok(loop.includes('Requests for new evals (') && /Data times: [^.]*new eval requests [^.]*Nov 12, 2026, 12:45 PM ET/.test(loop), 'the queue keeps its own time in the foot line: ' + loop);
  ok(!loop.includes('From the results document') && !ops.includes('From the results document'), 'no per-panel source line');
});
await test('times line: the summary dates every source by its own time, and a page names only the sources it shows', () => {
  const d = doc({ generated_at: '2026-11-15T00:37:06Z', newest_run: '2026-11-12T02:26:42Z',
    coverage: Object.assign({}, doc().coverage, { as_of: '2026-11-12T16:53:31Z' }),
    usage: Object.assign({}, doc().usage, { to: '2026-11-14T17:37:16Z' }),
    hooks: Object.assign({}, doc().hooks, { read_at: { local: '2026-11-14T17:37:16Z', ci: '2026-11-14T13:49:46Z' } }) });
  const node = renderRoute(d, { name: 'summary', id: null }, {});
  const sum = textOf(node).replace(/\s+/g, ' ');
  ok(!sum.includes('Built Nov 14') && !sum.includes('newest eval run Nov 11, 2026'), 'no built-and-newest-run line above the fold: ' + sum);
  const fold = findAll(node, (n) => n.tag === 'details' && String(n.attrs && n.attrs.class || '').includes('asof-times'))[0];
  ok(fold && !fold.attrs.open, 'the data times fold is shut by default');
  const days = findAll(fold, (n) => n.tag === 'li').map((n) => textOf(n).replace(/\s+/g, ' ').trim());
  eq(days[0], 'Nov 14 removal pull requests (opened by "remove" verdicts), where lessons went, checks on new evals 7:37 PM \u00b7 local skill use 12:37 PM \u00b7 local hard check counts 12:37 PM \u00b7 CI hard check counts 8:49 AM', 'newest Eastern day first, newest time first, what the build read merged into its day: ' + days.join(' | '));
  eq(days[1], 'Nov 12 skill coverage count 11:53 AM');
  eq(days[2], 'Nov 11 newest eval run 9:26 PM');
  eq(days.length, 3, 'no "Read at build" row: ' + days.join(' | '));
  const alone = findAll(renderRoute(doc({ generated_at: '2026-11-15T00:37:06Z', newest_run: '2026-11-12T02:26:42Z' }), { name: 'summary', id: null }, {}), (n) => n.tag === 'li' && /checks on new evals/.test(textOf(n))).map((n) => textOf(n).replace(/\s+/g, ' ').trim());
  ok(alone.length === 1 && /^Nov 14 .*checks on new evals 7:37 PM/.test(alone[0]), 'the build day gets a row when no source shares it: ' + alone.join(' | '));
  ok(!sum.includes('Data read between'), sum);
  ok(!sum.includes('cloud hard check counts'), 'an undated source is left out, never given the document time: ' + sum);
  const hooks = textOf(renderRoute(d, { name: 'hooks', id: null }, {})).replace(/\s+/g, ' ');
  ok(hooks.includes('Data times: local hard check counts Nov 14, 2026, 12:37 PM ET \u00b7 CI hard check counts Nov 14, 2026, 8:49 AM ET.'), hooks);
  ok(!hooks.includes('skill coverage count'), 'the hooks page does not date the census: ' + hooks);
  const old = textOf(renderRoute(doc({ generated_at: '2026-11-15T00:37:06Z', hooks: Object.assign({}, d.hooks, { read_at: undefined }) }), { name: 'hooks', id: null }, {})).replace(/\s+/g, ' ');
  ok(old.includes('carries no time of its own; the results document was built Nov 14, 2026, 7:37 PM ET.'), 'undated hook counts are not stamped with the build time as if it were theirs: ' + old);
});
await test('data times fold: newest day first even when a day-only source (lessons) mixes with Eastern times', () => {
  const rows = (extra) => findAll(renderRoute(doc(Object.assign({ generated_at: '2026-11-15T02:00:00Z' }, extra)), { name: 'summary', id: null }, {}),
    (n) => n.tag === 'li' && n.children && findAll(n, (x) => x.tag === 'b').length).map((n) => textOf(n).replace(/\s+/g, ' ').trim());
  // A run at 01:00Z on Nov 15 is Nov 14 in Eastern time; lessons dated Nov 15 is the newer day.
  const a = rows({ newest_run: '2026-11-15T01:00:00Z', lessons: Object.assign({}, doc().lessons, { date: '2026-11-15' }) });
  ok(a[0].startsWith('Nov 15 lessons') && a[1].startsWith('Nov 14 ') && a[1].endsWith('checks on new evals 9:00 PM \u00b7 newest eval run 8:00 PM'), a.join(' | '));
  // Same day: the timed source first, the day-only one last.
  const c = rows({ newest_run: '2026-11-14T20:00:00Z', lessons: Object.assign({}, doc().lessons, { date: '2026-11-14' }) });
  ok(c[0].startsWith('Nov 14 ') && c[0].endsWith('checks on new evals 9:00 PM \u00b7 newest eval run 3:00 PM \u00b7 lessons'), c.join(' | '));
});
await test('times line: a subject page dates its own newest run, not the fleet\'s', () => {
  const d = doc({ generated_at: '2026-11-15T00:37:06Z', newest_run: '2026-11-12T02:26:42Z',
    skills: [{ name: 'demo-skill', status: 'covered', verdict: 'keep', runs: [{ at: '2026-11-03T15:00:00Z' }, { at: '2026-11-05T15:00:00Z' }] }] });
  const text = textOf(renderRoute(d, { name: 'skills', id: 'demo-skill' }, {})).replace(/\s+/g, ' ');
  ok(text.includes('its newest eval run Nov 5, 2026, 10:00 AM ET'), text);
  ok(!text.includes('newest eval run Nov 11'), text);
});
await test('money is printed with thousands separators everywhere', () => {
  eq(fmtUsd(5541.65), '$5,541.65'); eq(fmtUsd(0), '$0.00'); eq(fmtUsd(12.5), '$12.50');
  const dir = path.join(EXPLORER, 'src');
  const bad = [];
  (function scan(d) {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) { scan(p); continue; }
      if (!p.endsWith('.js')) continue;
      (function walk(n) {
        if (!n || typeof n.type !== 'string') return;
        if (n.type === 'BinaryExpression' && n.operator === '+' && n.left.type === 'Literal' && n.left.value === '$'
          && n.right.type === 'CallExpression' && n.right.callee.property && n.right.callee.property.name === 'toFixed') bad.push(path.relative(dir, p));
        for (const [k, v] of Object.entries(n)) { if (k === 'type') continue; if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === 'object') walk(v); }
      })(acorn.parse(fs.readFileSync(p, 'utf8'), { ecmaVersion: 'latest', sourceType: 'module' }));
    }
  })(dir);
  eq(bad.join(','), '', 'format dollars with fmtUsd');
});
await test('C5: allowance spend reads as approximate points, the API credit stays in dollars, and the two never add up', () => {
  const weeks = [{ week: '2026-11-09', eval_runs: 3, plan_meter_points: 1, api_usd: 14, thread_spend_usd: 400, run_usd: 100, scheduled_usd: 20, run_points: 200, scheduled_points: 10, cost_per_verdict: 99 },
    { week: '2026-11-02', eval_runs: 5, plan_meter_points: 2, api_usd: 200, thread_spend_usd: 3600, run_usd: 900, scheduled_usd: 60, run_points: 1800, scheduled_points: 30, cost_per_verdict: null }];
  const total = { since: '2026-10-19', usd: 1294, run_usd: 1000, scheduled_usd: 80, run_points: 2000, scheduled_points: 40, scheduled_since: '2026-11-02', thread_spend_usd: 4000, api_usd: 214, verdicts: 10, cost_per_verdict: 129.4 };
  const t = textOf(renderRoute(doc({ spend: { generated_at: '2026-11-12T01:00:00Z', weeks, total, rates: RATES } }), { name: 'spend', id: null }, {})).replace(/\s+/g, ' ');
  // The estimated points the data carries (2,000 eval + 40 scheduled), not dollars at a rate. Development
  // ($4,000 of threads at $10 a point) is never in it.
  ok(t.includes('Since Oct 19: \u22482040.0 points (eval runs \u22482000.0 points, scheduled tasks \u224840.0 points from Nov 2) and $214.00 API credit for 10 verdicts, \u2248204.0 points and $21.40 each.'), t);
  ok(t.includes(STRINGS.colRunPoints) && t.includes(STRINGS.colSchedPoints) && t.includes(STRINGS.colApi), 'points columns and the API credit column');
  ok(!t.includes('Thread points') && !t.includes('2440.0') && !t.includes('\u2248240.0 points'), 'no development in a system column or total');
  ok(t.includes('Development (project threads building ACSI), at the usual rate and apart from all of the above') && t.includes('\u2248400.0 points in all'), 'development is reported apart: ' + t);
  ok(!t.includes('$5,214') && !t.includes('$1,000.00') && !t.includes('$4,000.00'), 'no allowance spend in dollars, and no grand total mixing the two');
  ok(!t.includes('Meter points'), 'the meter column is gone');
  const strip = (o) => Object.fromEntries(Object.entries(o).filter(([k]) => !k.endsWith('_points') || k === 'plan_meter_points'));
  const none = textOf(renderRoute(doc({ spend: { generated_at: '2026-11-12T01:00:00Z', weeks: weeks.map(strip), total: strip(total), rates: RATES } }), { name: 'spend', id: null }, {}));
  ok(!none.includes('$1,000.00') && !none.includes('\u22482000.0') && none.includes('$214.00'), 'without estimated points allowance spend reads as no value, never dollars or dollars at a rate');
});

// --- web adapter and config ------------------------------------------------------
await test('the data URL is built from the one DATA_REPO value', () => {
  eq(DEFAULT_DATA_URL, 'https://raw.githubusercontent.com/' + DATA_REPO + '/persistent/eval-results/explorer/latest.json');
  eq(DATA_URL_PREFIX, 'https://raw.githubusercontent.com/' + DATA_REPO + '/');
  eq(allowedDataUrl(DEFAULT_DATA_URL), DEFAULT_DATA_URL);
  eq(allowedDataUrl('https://raw.githubusercontent.com/' + DATA_REPO + '-x/main/x'), null);
});
await test('no source file names the data owner/repo: config.js derives it from display.json', () => {
  const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)]);
  const files = walk(path.join(EXPLORER, 'src')).concat(walk(path.join(EXPLORER, 'template')));
  ok(files.length > 10, 'found the source files');
  const naming = files.filter((f) => fs.readFileSync(f, 'utf8').includes(DATA_REPO)).map((f) => path.relative(EXPLORER, f));
  eq(naming.join(','), '');
});

// --- the public bundle -------------------------------------------------------------
const publicJs = await bundle('public.js');
// The negative controls below need the private bundle readable (names kept, so
// the leak check can see `dash`), which the shipped private page is not.
const privateJs = await bundle('private.js', { minifySyntax: false, minifyWhitespace: false, minifyIdentifiers: false });
// Which source files went into a bundle, from esbuild's metafile: a fact about
// the build, where a path comment in the output text is only a habit of the printer.
const inputsOf = async (entry) => new Set(Object.keys((await bundleResult(entry, { minifySyntax: true, minifyWhitespace: false, minifyIdentifiers: false })).metafile.inputs));
const PUBLIC_INPUTS = await inputsOf('public.js'), PRIVATE_INPUTS = await inputsOf('private.js'), ARTIFACT_INPUTS = await inputsOf('artifact.js');
await test('the leak check sees the dashboard adapter in the private bundle', () => {
  // The negative control: the same check must flag what it exists to keep out.
  const leaks = privateLeaks(privateJs);
  ok(leaks.includes('identifier dash') && leaks.includes('text dash.'), 'private bundle leaks: ' + leaks.join('; '));
  ok(stringsIn(privateJs).includes(DATASET_ID), 'the private bundle reads the explorer dataset');
});
await test('the public bundle holds no private dataset id and no dash reference', () => {
  eq(privateLeaks(publicJs).join('; '), '');
});
await test('the committed page holds no private dataset id and no dash reference', () => {
  const scripts = inlineScripts(fs.readFileSync(PAGE, 'utf8'));
  eq(scripts.length, 1, 'one inline script');
  eq(privateLeaks(scripts[0]).join('; '), '');
});
await test('the public bundle leaves out the dashboard adapter, the private entry and every private view', () => {
  // The negative control: the private bundle carries the same markers.
  for (const m of ['src/adapters/dashboard.js', 'src/entries/private.js', 'src/private/views.js', 'src/private/strings.js']) {
    ok(PRIVATE_INPUTS.has(m), 'the private bundle includes ' + m);
    ok(!PUBLIC_INPUTS.has(m), 'the public bundle includes ' + m);
  }
  const privateOnly = ['Nothing is waiting on you.', 'Half-built and broken features'];
  for (const t of privateOnly) {
    ok(stringsIn(privateJs).some((x) => x.includes(t)), 'the private bundle holds ' + t);
    ok(!stringsIn(publicJs).some((x) => x.includes(t)), 'the public bundle holds ' + t);
  }
  ok(!stringsIn(publicJs).includes(DATASET_ID), 'no explorer dataset id');
});

await test('the leak check counts explorer_private as private', () => {
  ok(Object.keys(JSON.parse(fs.readFileSync(DATASETS, 'utf8'))).includes(PRIVATE_DATASET_ID));
  ok(privateLeaks(privateJs).includes('dataset id ' + PRIVATE_DATASET_ID), 'the private bundle names it');
});

// --- the built page ------------------------------------------------------------------
/* The committed pages against a build with the COMMITTED display.json: the one
   thing the suite checks about that file, so it runs the real build in a child
   process (`node build.js --check`), which reads the committed file; the suite's
   own imports are pinned to test/display.test.json. */
const FRESH = (() => {
  const r = spawnSync(process.execPath, ['build.js', '--check'], { cwd: EXPLORER, encoding: 'utf8' });
  return { code: r.status, out: String(r.stdout) + String(r.stderr) };
})();
const freshCheck = (name) => ok(FRESH.out.includes(name + ' matches a fresh build'), name + ' differs from a build with the committed display.json: run `npm run build` in explorer/ and commit every page (' + FRESH.out.trim() + ')');
await test('the suite runs with display.json pinned to the test file, not the committed one', async () => {
  const pinned = await import('../src/core/display.js');
  eq(pinned.TIME_ZONE, 'America/New_York');
  eq(DATA_REPO, JSON.parse(fs.readFileSync(TEST_DISPLAY, 'utf8')).issue_repos[0]);
  eq(pinned.ISSUE_REPOS.join(','), loadDisplay(TEST_DISPLAY).issueRepos.join(','));
});
await test('tool/index.html is a fresh build of explorer/src', () => freshCheck('tool/index.html'));
/* The one resource a page may load: base.css's Google Fonts stylesheet. Fonts
   only change the look; every stack ends in faces readers already have. */
const FONT_IMPORT = /@import url\("https:\/\/fonts\.googleapis\.com\/css2\?[^"\s]*"\);/g;
function loadsOnlyFonts(html) {
  const imports = html.match(/@import\b/g) || [];
  const fonts = html.match(FONT_IMPORT) || [];
  const remote = (html.replace(FONT_IMPORT, '').match(/url\(\s*["']?(?!data:)(?:[a-z]+:|\/\/)/gi) || []);
  return imports.length === 1 && fonts.length === 1 && remote.length === 0;
}
await test('tool/index.html is one self-contained file', () => {
  const html = fs.readFileSync(PAGE, 'utf8');
  ok(!/<script\b[^>]*\bsrc\s*=/i.test(html), 'no external script');
  ok(!/<link\b/i.test(html), 'no linked stylesheet or other resource');
  ok(loadsOnlyFonts(html), 'no CSS import or remote url() but the one Google Fonts stylesheet');
  eq((html.match(/<style>/g) || []).length, 1, 'one inline style block');
  ok(html.includes('raw.githubusercontent.com/' + loadDisplay().issueRepos[0] + '/persistent/eval-results/explorer/latest.json'), 'the noscript text names the data file of the committed display.json');
  ok(!html.includes('{{') && !html.includes('__BUNDLE__'), 'no template marker left');
});

await test('dashboard/page/index.html is a fresh build of explorer/src', () => freshCheck('dashboard/page/index.html'));
await test('the private page fits an ArtifactData document once JSON-serialized', async () => {
  // The console stores the page as the `text` field of files/index.html, a
  // document capped at 262,144 bytes of UTF-8 after JSON.stringify.
  const page = await buildPrivatePage();
  const size = Buffer.byteLength(JSON.stringify({ text: page }), 'utf8');
  ok(size < 262144, 'serialized private page is ' + size + ' bytes, over the 262,144 limit');
});
await test('the private page\'s stylesheet drops only whitespace no rule needs', () => {
  eq(compactCss('.a > .b ,\n  .c { color: red; font-family: "A B", \'C: D\'; }\n@container (max-width: 560px) { .d { x: 1; } }'),
    '.a>.b,.c{color:red;font-family:"A B",\'C: D\'}@container (max-width:560px){.d{x:1}}');
  eq(compactCss('.ex td:not([data-label=""])::before { content: attr(data-label); }'), '.ex td:not([data-label=""])::before{content:attr(data-label)}');
});
await test('the private page\'s string literals are requoted without changing a value', () => {
  const src = 'module.exports=["plain","it\'s","say \\"hi\\"","back\\\\slash","line\\nbreak","\\u00e9",`tpl "kept"`,/"re"/.source,{"key-1":"v"}["key-1"]];';
  const out = singleQuoted(src);
  const run = (js) => { const sb = { module: { exports: null } }; vm.runInNewContext(js, sb); return JSON.stringify(sb.module.exports); };
  eq(run(out), run(src), 'the same values');
  ok(out.includes("'plain'") && out.includes('`tpl "kept"`') && out.includes('/"re"/'), 'only string literals are rewritten: ' + out);
  ok(JSON.stringify(out).length < JSON.stringify(src).length, 'smaller once JSON-serialized');
});
// The shipped private page is minified (syntax, whitespace and identifiers); every
// other test runs the readable bundle, so run the committed script itself too.
await test('the committed private page script runs and answers like the readable bundle', () => {
  const scripts = inlineScripts(fs.readFileSync(PRIVATE_PAGE, 'utf8'));
  eq(scripts.length, 1, 'one inline script');
  const sandbox = { module: { exports: {} }, URL, URLSearchParams, Intl, console, Date, Math, JSON };
  vm.runInNewContext(scripts[0], sandbox, { filename: 'dashboard-page.js' });
  const shipped = sandbox.module.exports;
  eq(Object.keys(shipped).sort().join(','), Object.keys(exportsOf(privateJs)).sort().join(','), 'the same exports');
  eq(JSON.stringify(shipped.routineHealth([{ health: 'OK' }, { health: 'Late' }, { health: 'Not run yet' }])), '{"active":3,"ok":1,"fresh":1,"attention":1,"due":2}');
  eq(shipped.staleHours(Date.parse('2026-11-12T01:00:00Z'), Date.parse('2026-11-12T20:00:00Z'), 12), 19);
  eq(shipped.staleHours(Date.parse('2026-11-12T01:00:00Z'), Date.parse('2026-11-12T20:00:00Z'), 24), null);
});
// Headroom: each page must stay at least 8 KB under its cap, so a change that
// eats the margin fails here, before the page can no longer be stored. The
// private cap is the ArtifactData document limit (JSON-serialized); the public
// 256 KB budget is a size choice for a page that is one self-contained file
// people open straight from the repository (tool/test/run.js holds the cap).
await test('evals only when needed: the next-test line, the notes and the glossary follow eval_mode', () => {
  const skill = (name, next_test) => ({ name, status: 'covered', runs: [], next_test });
  const skills = [skill('asked-skill', { position: null, band: 'asked', due: null, scheduled: true }),
    skill('idle-skill', { position: null, band: null, due: null, scheduled: true })];
  const d = doc({ eval_mode: 'on-demand', skills });
  const page = (dd, id) => textOf(renderRoute(dd, { name: 'skills', id }, {}));
  ok(page(d, 'asked-skill').includes('Next eval run: asked for, waiting for its eval.'), 'asked for');
  ok(page(d, 'idle-skill').includes('No eval planned: evals run only when asked for.'), 'nothing planned');
  // The same subject in a document without the field reads as before, after an on-demand one was drawn.
  const old = doc({ skills });
  ok(page(old, 'idle-skill').includes('Next eval run: none planned right now.'), 'an old document');
  ok(!page(old, 'idle-skill').includes('only when asked for'), 'no on-demand wording left over');
  ok(!STRINGS.onDemand, 'the strings are restored');
  renderRoute(d, { name: 'method', id: null }, {});
  ok(STRINGS.settledNote.includes('no re-check is planned') && STRINGS.trendingCols.recheck === 'Next eval', 'the trending tables');
  ok([STRINGS.chipRules.worse, STRINGS.chipRules.none, STRINGS.trendingNote].every((s) => s.includes('only when its eval was asked for')), 'no label says a removal follows by itself');
  ok(STRINGS.fqNote.includes('only for a target someone asks about') && STRINGS.lessonWaiting['fixture-candidate'].startsWith('Waiting'), 'new evals wait for a request');
  renderRoute(doc({ eval_mode: 'continuous' }), { name: 'method', id: null }, {});
  ok(STRINGS.settledNote.includes('its re-check retests it') && STRINGS.trendingCols.recheck === 'Next re-check', 'continuous is unchanged');
});

// The private page's margin went from 8 KB to 4 KB on 2026-12-29, when the
// on-demand wording (evals/on-demand.yml) took about 3 KB of it.
await test('the pages keep headroom under their caps', () => {
  const HEADROOM = 8 * 1024, PRIVATE_HEADROOM = 4 * 1024;
  const priv = Buffer.byteLength(JSON.stringify({ text: fs.readFileSync(PRIVATE_PAGE, 'utf8') }), 'utf8');
  const pub = fs.statSync(PAGE).size;
  ok(priv <= 262144 - PRIVATE_HEADROOM, 'private page serialized is ' + priv + ' bytes, within 4 KB of 262,144');
  ok(pub <= 256 * 1024 - HEADROOM, 'public page is ' + pub + ' bytes, within 8 KB of 256 KB');
});
await test('dashboard/page/index.html is one self-contained Dashboard fragment', () => {
  const html = fs.readFileSync(PRIVATE_PAGE, 'utf8');
  ok(html.startsWith('<style>'), 'starts with its style block');
  ok(!/<script\b[^>]*\bsrc\s*=/i.test(html) && !/<link\b/i.test(html) && loadsOnlyFonts(html), 'nothing loaded from elsewhere but the font stylesheet');
  eq((html.match(/<style>/g) || []).length, 1, 'one inline style block');
  eq(inlineScripts(html).length, 1, 'one inline script');
  ok(!html.includes('{{') && !html.includes('__BUNDLE__') && !html.includes('__CSS__'), 'no template marker left');
  ok(!/<html|<body|<!doctype/i.test(html), 'a fragment, not a document: the Dashboard wraps it');
  ok(!/\bExample Adopter(?:'s|\s)/.test(html), 'names no person (the repository owner/name aside)');
});

await test('motion plays only for readers who have not asked for less', () => {
  // base.css ends with one reduce block that switches off everything under .ex;
  // so every animation and transition must sit on a selector that block covers.
  const css = fs.readFileSync(path.join(HERE, '..', 'template', 'base.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
  ok(css.includes('@media (prefers-reduced-motion: reduce) { .ex *, .ex *::before { animation: none !important; transition: none !important; } }'), 'base.css has the reduced-motion block');
  let moving = 0;
  for (const [, selectors, body] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const decls = body.match(/(?:^|[;\s])(?:-webkit-)?(?:animation|transition)(?:-[a-z-]+)?\s*:\s*[^;]+/g) || [];
    if (!decls.some((d) => !/:\s*none/.test(d))) continue;
    moving += 1;
    for (const sel of selectors.split(',').map((x) => x.trim()).filter(Boolean)) {
      ok(/^\.ex\s/.test(sel) && !/::(?!before)/.test(sel), 'motion the reduce block does not reach: ' + sel);
    }
  }
  ok(moving >= 3, 'the check saw the moving rules: ' + moving);
});
await test('the private page lays out by its own width, not the window', () => {
  // The dashboard pane can be ~400px on a wide window: a window-width
  // breakpoint would leave the phone layout off there.
  const priv = fs.readFileSync(PRIVATE_PAGE, 'utf8');
  ok(/#ex-root ?\{[^}]*container-type: ?inline-size/.test(priv), '#ex-root is a size container');
  eq((priv.match(/@media \((?:max|min)-width/g) || []).length, 0, 'width @media left in the private page');
  ok(/@container \(max-width: ?620px\)/.test(priv), 'the narrow layout is a container query');
  const pub = fs.readFileSync(PAGE, 'utf8');
  ok(/@media \(max-width: ?620px\)/.test(pub) && !/@container/.test(pub), 'the public page still uses the window width');
});
await test('both pages paint the whole window in the theme color, not only their column', () => {
  // Regression: the dark private page showed a white frame outside the column and below short pages.
  const pub = fs.readFileSync(PAGE, 'utf8'), priv = fs.readFileSync(PRIVATE_PAGE, 'utf8');
  ok(/html \{[^}]*background: var\(--page\)[^}]*min-height: 100%/.test(pub), 'public html background');
  ok(/body \{[^}]*background: var\(--page\)[^}]*min-height: 100vh/.test(pub), 'public body background');
  // The dashboard has its own palette, on :root so html and body see it, in the
  // host's theme once followTheme has marked the root, else the system's.
  ok(/html, ?body ?\{ ?background: ?var\(--page\);? ?\}/.test(priv), 'private background');
  ok(/:root ?\{[^}]*--page: ?#FFFFFF/.test(priv), 'private light page color');
  ok(/prefers-color-scheme:dark\)\{:root:not\(\[data-ex="light"\]\)\{[^}]*--page:#0B1411/.test(priv), 'private dark page color');
  ok(/:root\[data-ex="dark"\]\{[^}]*--page:#0B1411/.test(priv), 'a dark host wins over a light system');
  ok(/body ?\{ ?min-height: ?100vh; ?margin: ?0;? ?\}/.test(priv), 'private body fills the window, edge to edge');
});

// --- the artifact build -------------------------------------------------------------
// dist/artifact/index.html is published as a claude.ai artifact with latest.json
// beside it; the artifact's CSP is connect-src 'self' blob:, so it must read only
// that relative file.
const artifactJs = await bundle('artifact.js');
/* The page's EXPORTS, run in a Node sandbox as tool/test/run.js does. */
function exportsOf(js) {
  const sandbox = { module: { exports: {} }, URL, URLSearchParams, Intl, console, Date, Math, JSON };
  vm.runInNewContext(js, sandbox, { filename: 'bundle.js' });
  return sandbox.module.exports;
}
/* Every fetch-like call whose first argument is a string or template literal. */
function literalFetches(js) {
  const out = [];
  const ast = acorn.parse(js, { ecmaVersion: 'latest', sourceType: 'script' });
  (function walk(n) {
    if (!n || typeof n.type !== 'string') return;
    if (n.type === 'CallExpression') {
      const c = n.callee;
      const name = c.type === 'Identifier' ? c.name : (c.type === 'MemberExpression' && c.property.type === 'Identifier' ? c.property.name : '');
      const a = n.arguments[0];
      if (/^(fetch|fetchFn|sendBeacon|open)$/.test(name) && a && (a.type === 'Literal' || a.type === 'TemplateLiteral')) out.push(name);
    }
    for (const [k, v] of Object.entries(n)) {
      if (k === 'type') continue;
      if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === 'object') walk(v);
    }
  })(ast);
  return out;
}
await test('the artifact adapter exports what the web adapter exports, and reads latest.json only', async () => {
  eq(Object.keys(artifactAdapter).sort().join(','), Object.keys(webAdapter).filter((k) => k !== 'DATA_URL_PREFIX').sort().join(','));
  eq(artifactAdapter.DEFAULT_DATA_URL, 'latest.json');
  eq(artifactAdapter.allowedDataUrl(DEFAULT_DATA_URL), null, 'no override, not even the public file');
  eq(artifactAdapter.allowedDataUrl('http://localhost:8080/latest.json'), null);
  eq(JSON.stringify(artifactAdapter.dataUrlFromSearch('?data=' + encodeURIComponent(DEFAULT_DATA_URL))), '{"url":"latest.json"}');
  const asked = [];
  const fakeFetch = async (u) => { asked.push(u); return { ok: true, json: async () => doc() }; };
  const seen = await new Promise((resolve) => artifactAdapter.webSource(fakeFetch, '?data=https://example.com/x.json', 7)
    .start({ onDoc: (d, url) => resolve(['doc', url]), onFail: (r) => resolve(['fail', r.kind]) }));
  eq(seen.join(','), 'doc,latest.json');
  eq(asked.join(','), 'latest.json?v=7', 'one relative, cache-busted read; the ?data override is ignored');
});
// Whether a bundle's text names the raw GitHub content host anywhere. This scans
// built code for a string; it is not URL validation, so it counts occurrences
// rather than matching a URL.
const namesRawHost = (text) => text.split('raw.githubusercontent.com').length > 1;
await test('the artifact bundle names no raw.githubusercontent.com URL', () => {
  // The negative control: the public bundle does.
  ok(namesRawHost(publicJs), 'the public bundle names raw.githubusercontent.com');
  ok(!namesRawHost(artifactJs), 'the artifact bundle names raw.githubusercontent.com');
  ok(!ARTIFACT_INPUTS.has('src/adapters/web.js') && ARTIFACT_INPUTS.has('src/adapters/artifact.js'), 'web.js is replaced by artifact.js');
  ok(PUBLIC_INPUTS.has('src/adapters/web.js') && !PUBLIC_INPUTS.has('src/adapters/artifact.js'), 'the public bundle keeps web.js');
  const dataFiles = stringsIn(artifactJs).filter((x) => /\.json(\?|#|$)/.test(x));
  eq([...new Set(dataFiles)].join(','), 'latest.json', 'the one data file it names');
});
await test('the artifact bundle fetches no literal URL and reads the data through one relative path', () => {
  // The negative control: the check sees a literal absolute fetch.
  eq(literalFetches("fetch('https://example.com/x.json');").join(','), 'fetch');
  eq(literalFetches(artifactJs).join(','), '');
  const E = exportsOf(artifactJs);
  eq(E.DEFAULT_DATA_URL, 'latest.json');
  eq(JSON.stringify(E.dataUrlFromSearch('?data=http://localhost/x.json')), '{"url":"latest.json"}');
  eq(E.allowedDataUrl('https://raw.githubusercontent.com/' + DATA_REPO + '/main/x.json'), null);
});
await test('the artifact bundle holds no private code, dataset id or dash reference', () => {
  eq(privateLeaks(artifactJs).join('; '), '');
  for (const m of ['src/adapters/dashboard.js', 'src/entries/private.js', 'src/private/views.js', 'src/private/strings.js']) {
    ok(PRIVATE_INPUTS.has(m) && !ARTIFACT_INPUTS.has(m), 'the artifact bundle includes ' + m);
  }
  for (const t of ['Waiting on you', 'Half-built and broken features']) {
    ok(!stringsIn(artifactJs).some((x) => x.includes(t)), 'the artifact bundle holds ' + t);
  }
  ok(!stringsIn(artifactJs).includes(DATASET_ID), 'no explorer dataset id');
});
await test('the artifact entry boots exactly as the public one, with the artifact adapter', () => {
  // Parsed, not compared as text: positions and comments aside, the two entries
  // are the same program once the adapter import is read as web.js.
  const shape = (file, from, to) => JSON.stringify(acorn.parse(fs.readFileSync(path.join(EXPLORER, 'src', 'entries', file), 'utf8'),
    { ecmaVersion: 'latest', sourceType: 'module' }), (k, v) => (k === 'start' || k === 'end' || k === 'raw') ? undefined : (v === from ? to : v));
  const pub = shape('public.js'), art = shape('artifact.js', '../adapters/artifact.js', '../adapters/web.js');
  ok(pub !== shape('private.js'), 'the comparison can tell two entries apart');
  ok(art === pub, 'entries/artifact.js differs from entries/public.js beyond its adapter import');
});
await test('the artifact page exposes the public page\'s functions, and no dashboard runtime', () => {
  const pub = exportsOf(publicJs), art = exportsOf(artifactJs);
  eq(Object.keys(art).sort().join(','), Object.keys(pub).sort().join(','));
  ok(!Object.keys(art).includes('readDashboard') && !Object.keys(art).includes('privateSource'), 'no dashboard adapter');
});
await test('explorer/dist/artifact/index.html is a fresh, self-contained build', async () => {
  ok(fs.existsSync(ARTIFACT_PAGE), 'explorer/dist/artifact/index.html is missing: run `npm run build` in explorer/');
  const html = fs.readFileSync(ARTIFACT_PAGE, 'utf8');
  freshCheck('explorer/dist/artifact/index.html');
  ok(/^<!doctype html>/i.test(html), 'a whole document, like tool/index.html');
  ok(!/<script\b[^>]*\bsrc\s*=/i.test(html) && !/<link\b/i.test(html) && loadsOnlyFonts(html), 'nothing loaded from elsewhere but the font stylesheet');
  const scripts = inlineScripts(html);
  eq(scripts.length, 1, 'one inline script');
  eq(privateLeaks(scripts[0]).join('; '), '');
  ok(!namesRawHost(html), 'the page, noscript text included, names no raw URL');
  ok(html.includes('latest.json') && !html.includes('{{') && !html.includes('__BUNDLE__'), 'the noscript names latest.json; no template marker left');
});

await test('a subject page shows its discarded runs, their cost and top reasons, and nothing when unknown', () => {
  const skill = (d) => doc({ spend: SPEND_RATES, skills: [{ name: 'demo-skill', status: 'covered', verdict: 'keep', runs: [], discarded_runs: d }] });
  const page = (d) => textOf(renderRoute(skill(d), { name: 'skills', id: 'demo-skill' }, {}));
  const text = page({ total: 9, cost_usd: 1.23456, cost_unknown: 1, by_reason: {
    over_cap: { runs: 2, cost_usd: 0.2, cost_unknown: 0 }, fixture_changed: { runs: 5, cost_usd: 1, cost_unknown: 1 },
    unpaired: { runs: 1, cost_usd: 0.03456, cost_unknown: 0 }, duplicate: { runs: 1, cost_usd: 0, cost_unknown: 0 } } });
  ok(text.includes('Discarded: 9 eval runs not counted toward this verdict, ≈2.5 points (1 with no recorded cost)'), text);
  ok(text.includes('Most often: eval changed (5), past the eval run cap (2), duplicate copy (1)'), text);
  ok(!text.includes('no partner arm'), 'three reasons at most');
  for (const d of [null, { total: 0, cost_usd: 0, cost_unknown: 0, by_reason: {} }]) ok(!page(d).includes('not counted toward this verdict'), JSON.stringify(d));
});

// Run usefulness (the owner, 2026-11-07): rows of `run_utility`, summed over a period
// counted back from the document's generated_at, in UTC days.
const U = (date, cls, runs, cost, reason) => ({ date, model: 'model-a', class: cls, reason: reason || null, runs, cost_usd: cost, cost_unknown: 0 });
const UREF = Date.parse('2026-11-07T20:00:00Z');
const UROWS = [U('2026-11-07', 'decisive', 2, 0.5), U('2026-11-01', 'after_decision', 4, 1), U('2026-10-31', 'stranded', 6, 1.5, 'fixture_changed'),
  U('2026-10-09', 'building', 8, 2), U('2026-10-08', 'discarded', 10, 2.5, 'unpaired'), U(null, 'discarded', 1, 0.25, 'invalid_run'),
  U('2026-11-06', 'decisive_superseded', 3, 0.75, 'subject_changed')];
await test('a period counts back from the reference day, itself included', () => {
  eq(periodStart('7', UREF), '2026-11-01');
  eq(periodStart('30', UREF), '2026-10-09');
  eq(periodStart('all', UREF), null);
  // 2026-11-01 is the 7th day back and in; 2026-10-31 is the 8th and out.
  eq(inPeriod(UROWS, '7', UREF).map((r) => r.date).join(','), '2026-11-07,2026-11-01,2026-11-06');
  // 2026-10-09 is in the last 30 days, 2026-10-08 is not; a row with no day only in all time.
  eq(inPeriod(UROWS, '30', UREF).length, 5);
  eq(inPeriod(UROWS, 'all', UREF).length, 7);
});
await test('the totals split by class, no use is after the decision plus stranded plus discarded', () => {
  eq(NO_USE.join(','), 'after_decision,stranded,discarded');
  const all = utilityTotals(UROWS, 'all', UREF);
  eq(all.total.runs, 34);
  eq(all.noUse.runs, 4 + 6 + 10 + 1);
  eq(all.noUse.cost, 1 + 1.5 + 2.5 + 0.25);
  eq(all.classes.stranded.runs, 6);
  eq(all.classes.decisive_superseded.runs, 3);
  eq(Object.keys(all.reasons).sort().join(','), 'fixture_changed,invalid_run,subject_changed,unpaired');
  const week = utilityTotals(UROWS, '7', UREF);
  eq(week.noUse.runs, 4);
  eq(week.days.map((d) => d.date).join(','), '2026-11-01,2026-11-02,2026-11-03,2026-11-04,2026-11-05,2026-11-06,2026-11-07');
  eq(week.days[1].decisive, undefined, 'an empty day is a gap');
});
await test('a subject page shows run usefulness for the last 30 days, stranded on its own line, and decisions over time', () => {
  const d = doc({ generated_at: '2026-11-07T20:00:00Z', spend: SPEND_RATES, skills: [{ name: 'demo-skill', status: 'covered', verdict: 'keep', runs: [], run_utility: UROWS,
    decisions: [{ fixture: 'task-a', model: 'claude-sonnet-4-5', current: false, from: '2026-10-28', to: '2026-11-02', class: 'benefit', decided: '2026-11-02', pair: null },
      { fixture: 'task-a', model: 'claude-sonnet-4-5', current: true, from: '2026-11-05', to: '2026-11-07', class: 'insufficient', decided: null, pair: null },
      { fixture: 'task-b', model: 'claude-sonnet-4-5', current: false, from: '2026-10-20', to: '2026-10-21', class: 'insufficient', decided: null, pair: null }] }] });
  const node = renderRoute(d, { name: 'skills', id: 'demo-skill' }, {});
  const text = textOf(node);
  ok(text.includes('Eval run usefulness'), text);
  ok(text.includes('No use: 10 of 23 eval runs, ≈5.0 points of ≈11.5 points.'), text);
  ok(text.includes('Stranded') && text.includes('eval changed 6 (≈3.0 points)'), text);
  ok(text.includes('v1 kept (helps) on 2026-11-02, eval runs 2026-10-28 to 2026-11-02; v2 (current) building, eval runs 2026-11-05 to 2026-11-07'), text);
  ok(text.includes('on task-b: v1 never decided before it changed (stranded), eval runs 2026-10-20 to 2026-10-21'), text);
  const pressed = findAll(node, (n) => n.tag === 'button' && n.attrs['data-period'] && n.attrs['aria-pressed'] === 'true');
  eq(pressed.map((n) => n.attrs['data-period']).join(','), '30');
  ok(findAll(node, (n) => n.tag === 'rect' && n.attrs['data-class'] === 'stranded').length === 1, 'stranded has its own segment');
  const none = textOf(renderRoute(doc({ skills: [{ name: 'demo-skill', status: 'covered', verdict: 'keep', runs: [], run_utility: null }] }), { name: 'skills', id: 'demo-skill' }, {}));
  ok(!none.includes('Eval run usefulness'), 'nothing when unknown');
});
await test('Cost shows run usefulness for every target, skills and guidance', () => {
  const d = doc({ generated_at: '2026-11-07T20:00:00Z', spend: SPEND_RATES, skills: [{ name: 'a', run_utility: [U('2026-11-07', 'decisive', 2, 0.5)] }],
    guidance: { sections: [{ id: 's', run_utility: [U('2026-11-07', 'stranded', 4, 1, 'rest_changed')] }] } });
  const text = textOf(renderRoute(d, { name: 'spend' }, {}));
  ok(text.includes(STRINGS.utilityFleetHeading), text);
  ok(text.includes('No use: 4 of 6 eval runs, ≈2.0 points of ≈3.0 points.'), text);
  ok(text.includes('All targets') && text.includes('Skills') && text.includes('Guidance'), text);
  ok(!textOf(renderRoute(doc({}), { name: 'spend' }, {})).includes(STRINGS.utilityFleetHeading), 'nothing without a ledger');
});

// Building into decisive (2026-11-08): building runs against decisive ones.
const CDOC = () => doc({ generated_at: '2026-11-08T20:00:00Z', spend: SPEND_RATES,
  skills: [
    { name: 'a', status: 'covered', confidence: { helps: 0.7, no_help: 0.1 }, run_utility: [U('2026-11-05', 'decisive', 10, 1), U('2026-11-05', 'building', 20, 2), U('2026-11-08', 'building', 5, 0.5)],
      decisions: [{ decided: '2026-11-05' }, { decided: '2026-11-05' }, { decided: null }] },
    { name: 'b', status: 'covered', confidence: { helps: 0.4, no_help: 0.2 }, run_utility: [U('2026-11-06', 'decisive_superseded', 4, 0.4), U('2026-11-06', 'stranded', 6, 0.6),
      U('2026-11-08', 'building', 10, 1), U('2026-11-06', 'discarded', 99, 9), U('2026-11-07', 'after_decision', 2, 0.2)], decisions: [{ decided: '2026-11-07' }] },
    { name: 'c', status: 'covered', run_utility: [U('2026-11-07', 'building', 3, 0.3), U('2026-11-07', 'decisive', 1, 0.1)] }],
  guidance: { sections: [{ id: 'g', status: 'skipped', confidence: { helps: 0.9, no_help: 0 }, run_utility: [U('2026-11-07', 'building', 8, 0.8), U('2026-11-08', 'stranded', 2, 0.2)] }] } });
const near = (a, b) => Math.abs(a - b) < 1e-9;
await test('conversion totals sum decided, building and stranded, group building runs by distance, and ignore discarded rows', () => {
  const t = conversionTotals(CDOC());
  eq(t.decided.runs, 15); ok(near(t.decided.cost, 1.5), String(t.decided.cost));
  eq(t.building.runs, 46); ok(near(t.building.cost, 4.6), String(t.building.cost));
  eq(t.stranded.runs, 8); eq(t.after.runs, 2);
  eq(t.resolved.runs, 23);
  ok(near(t.conversion, 15 / 23) && near(t.strandedPerDecided, 8 / 15), 'ratios');
  eq(['near', 'partway', 'far', 'never'].map((g) => t.groups[g].runs).join(','), '25,10,3,8');
  eq(['near', 'partway', 'far', 'never'].map((g) => t.groups[g].subjects).join(','), '1,1,1,1');
  ok(near(t.groups.near.expected, 17.5) && near(t.groups.partway.expected, 3) && near(t.groups.far.expected, 0.3) && t.groups.never.expected === 0, 'expected');
  eq(t.groupsTotal.runs, 46); eq(t.groupsTotal.subjects, 4); ok(near(t.groupsTotal.expected, 20.8), String(t.groupsTotal.expected));
  eq(t.days.map((d) => d.date + ':' + d.decided + '/' + d.building + '/' + d.stranded + '/' + d.after).join(' '), '2026-11-05:10/20/0/0 2026-11-06:4/0/6/0 2026-11-07:1/11/0/2 2026-11-08:0/15/2/0');
  eq(JSON.stringify(t.decisionsByDay), JSON.stringify([{ date: '2026-11-05', cells: 2 }, { date: '2026-11-07', cells: 1 }]));
  eq(['near', 'partway', 'far', 'never', 'total'].map((g) => t.planner.before[g]).join(','), '30,12,4,8,54');
  eq(['near', 'partway', 'far', 'never', 'total'].map((g) => t.planner.since[g]).join(','), '5,10,0,2,17');
  const empty = conversionTotals(doc({ skills: [{ name: 'x', run_utility: [U('2026-11-05', 'building', 3, 1)] }] }));
  eq(empty.conversion, null); eq(empty.strandedPerDecided, null);
});
await test('Cost shows building into decisive with its lead, table, planner link and stranded segments', () => {
  const node = renderPrivate(CDOC(), { name: 'private' }, { ext: makeExt(fakeDash({})) });
  ok(!textOf(renderRoute(CDOC(), { name: 'spend' }, {})).includes('Do eval runs end in a verdict?'), 'public render has no panel');
  const text = textOf(node);
  ok(text.includes('Do eval runs end in a verdict?'), text);
  ok(text.includes('Of 23 eval runs whose use is settled, 15 helped decide keep or remove (65%) and 8 were stranded, because a change came before the verdict: 0.5 for every one that helped decide. 46 eval runs (≈9.2 points) still count toward a verdict not reached yet.'), text);
  for (const l of ['Near a verdict (confidence 65% or more)', 'Partway (30% to 65%)', 'Far (under 30%)', 'Never (target no longer evaluated)', 'Total']) ok(text.includes(l), l);
  ok(text.includes('~18') && text.includes('~21'), 'expected counts');
  ok(text.includes('Comparisons that reached a verdict, by day: Nov 5 2, Nov 7 1.'), text);
  ok(text.includes('Since the planner began to finish the targets nearest a verdict first (') && text.includes(', Nov 8): 17 eval runs, 29% near a verdict, 59% partway, 0% far, 12% never.') && text.includes('Before it: 54 eval runs, 56% near a verdict, 22% partway, 7% far, 15% never.'), text);
  const a = findAll(node, (n) => n.tag === 'a' && n.attrs.href === PLANNER_CHANGE.url);
  eq(a.length, 1);
  ok(findAll(node, (n) => n.tag === 'rect' && n.attrs['data-group'] === 'stranded').length === 2, 'stranded segments');
});
await test('building into decisive toggles between percent and run counts', () => {
  const node = renderPrivate(CDOC(), { name: 'private' }, { ext: makeExt(fakeDash({})) });
  const btns = findAll(node, (n) => n.tag === 'button' && n.attrs['data-mode']);
  eq(btns.map((b) => b.attrs['data-mode'] + ':' + b.attrs['aria-pressed']).join(','), 'share:true,count:false');
  const share = textOf(conversionBody(CDOC(), 'share'));
  ok(share.includes('17 eval runs, 29% near a verdict, 59% partway'), share);
  const count = textOf(conversionBody(CDOC(), 'count'));
  ok(count.includes(', Nov 8): 17 eval runs: 5 near a verdict, 10 partway, 0 far, 2 never.'), count);
  ok(count.includes('Before it: 54 eval runs: 30 near a verdict, 12 partway, 4 far, 8 never.'), count);
  ok(count.includes('Eval runs by the day they ran, and where they stand now.') && !count.includes('from building to decided'), count);
  // The busiest day (2026-11-05) has 30 runs, so the axis tops out there.
  const top = findAll(conversionBody(CDOC(), 'count'), (n) => n.tag === 'text' && n.children[0] === '30');
  eq(top.length, 1);
  ok(findAll(conversionBody(CDOC(), 'count'), (n) => n.attrs && typeof n.attrs['data-tip'] === 'string' && n.attrs['data-tip'].includes('decided 10, building 20')).length === 1, 'count tooltip');
  ok(findAll(conversionBody(CDOC(), 'share'), (n) => n.tag === 'text' && n.children[0] === '100%').length === 1, 'share axis');
});
await test('no building into decisive panel when no subject has run_utility', () => {
  ok(conversionView(doc({ skills: [{ name: 'a' }] })) === null, 'null view');
  ok(!textOf(renderPrivate(doc({ skills: [{ name: 'a' }] }), { name: 'private' }, { ext: makeExt(fakeDash({})) })).includes('Do eval runs end in a verdict?'), 'no heading');
});

await test('the judge cell says why a judge was skipped, with both check counts', () => {
  const run = (o) => ({ skill: 'example-skill', with_skill: 4, without_skill: 1, checks: 4, with_judge: null, without_judge: null, ...o });
  eq(judgeCell(run({})), 'skipped: the version with the skill passed more checks (4 of 4 vs 1 of 4)');
  eq(judgeCell(run({ skill: 'guidance/example-section', with_skill: 3, without_skill: 1 })), 'skipped: the full-guidance version passed more checks (3 of 4 vs 1 of 4)');
  eq(judgeCell(run({ with_skill: 7.333333333333333, without_skill: 5, checks: 12 })), 'skipped: the version with the skill passed more checks (7.3 of 12 vs 5 of 12)');
  eq(judgeCell(run({ checks: null })), 'skipped');
  // The row's judge field decides what may be claimed.
  eq(judgeCell(run({ judge: 'skipped: checks decided' })), 'skipped: the version with the skill passed more checks (4 of 4 vs 1 of 4)');
  eq(judgeCell(run({ judge: 'skipped: checks decided', skill: 'guidance/example-section' })), 'skipped: the full-guidance version passed more checks (4 of 4 vs 1 of 4)');
  eq(judgeCell(run({ judge: 'skipped: checks decided', with_skill: 2, without_skill: 2 })), 'skipped');
  eq(judgeCell(run({ judge: 'not run' })), 'not run');
  eq(judgeCell(run({ judge: 'not run', with_skill: 1, without_skill: 4 })), 'not run');
  eq(judgeCell(run({ judge: 'ran', with_judge: 7, without_judge: 8 })), '7.0 vs 8.0');
  eq(judgeCell(run({ with_skill: 4, without_skill: 4 })), 'not recorded');
  eq(judgeCell(run({ with_skill: 3, without_skill: 4 })), 'not recorded');
  eq(judgeCell(run({ with_judge: 7.25, without_judge: 9 })), '7.3 vs 9.0');
  eq(judgeCell(run({ with_judge: 6, without_judge: 6, with_skill: 4, without_skill: 4 })), '6.0 vs 6.0');
});


// --- review 2026-11-12, batch C: Needs you, changes, spend, data age, groups ---------------
const NOW_ET4PM = Date.parse('2026-11-12T21:00:00Z');
const SNAP_OK = () => okData([{ measure: 'eval_spend_since_reset', points: 10, room_points: 5, account_reading_at: '2026-11-12T12:00:00Z',
  week_resets_at: '2026-11-16T17:00:00Z', computed_at: '2026-11-12T20:00:00Z' }]);
const routine = (name, health) => ({ name, health, last_run: '2026-11-12T10:00:00Z', link: null });
const EXPLORER_AT = 'https://explorer.example.com/evals/';
const REFRESH = (url) => okData([{ refreshed_at: '2026-11-12T20:00:00Z', refresh_every_hours: 24, explorer_url: url }]);
const needsDash = (extra) => fakeDash(Object.assign({ eval_allowance: SNAP_OK(), budget: BUDGET, waiting: okData([{ id: 'none', item: 'Nothing waiting on you' }]),
  routines: okData([routine('R1', 'OK'), routine('R2', 'OK')]),
  half_built_summary: okData([{ checked_at: '2026-11-12T10:00:00Z', incomplete: false, status: 'clear' }]) }, extra || {}));
const needsPage = (dash, d) => renderPrivate(d || doc({ newest_run: '2026-11-12T15:00:00Z', generated_at: '2026-11-12T19:00:00Z' }), { name: 'needs', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) });

await test('a routine that has not run yet is left out of the on-time count, not counted as late', () => {
  const t = flat(needsPage(needsDash({ routines: okData([routine('R1', 'OK'), routine('R2', 'OK'), routine('R3', 'Not run yet')]) })));
  ok(t.includes('2 of 2 scheduled tasks healthy; 0 late, failing or to check; 1 not run yet, so on time does not apply.'), t);
  ok(!t.includes('2 of 3'), t);
  const late = flat(needsPage(needsDash({ routines: okData([routine('R1', 'OK'), routine('R2', 'Late'), routine('R3', 'Not run yet')]) })));
  ok(late.includes('1 of 2 scheduled tasks healthy; 1 late, failing or to check; 1 not run yet'), late);
  const none = flat(needsPage(needsDash({ routines: okData([routine('R1', 'Not run yet')]) })));
  ok(none.includes('0 of 0 scheduled tasks healthy; 0 late, failing or to check; 1 not run yet'), none);
});
await test('R3 recommendation 3: with nothing waiting and every routine on time, Today says so, in order, and lists no healthy routine', () => {
  const node = aboveFoot(needsPage(needsDash()));
  const t = flat(node);
  eq(flat(findAll(node, (n) => n.tag === 'h1')[0]).trim(), 'Nothing is waiting on you.');
  eq(findAll(node, (n) => n.tag === 'mark').length, 0, 'nothing is marked yellow');
  ok(t.includes('Data Refreshed Nov 12, 3:00 PM. Newest eval run Nov 12, 10:00 AM.'), t);
  ok(t.includes('2 of 2 scheduled tasks healthy') && !t.includes('R1'), 'healthy routines are a count; the Activity page lists them');
  ok(!t.includes(STRINGS.trendingHeading) && !t.includes('Half-built and broken features'), 'no trending table, and no half-built line at zero');
  const at = (x) => t.indexOf(x);
  const order = ['Nothing is waiting on you.', 'Needs attention', 'Scheduled tasks', 'Evals this week', 'Data Refreshed', P.todayLead.trim()];
  ok(order.every((x, i) => at(x) >= 0 && (!i || at(order[i - 1]) < at(x))), 'the order: ' + order.map(at).join(','));
  ok(!t.includes(STRINGS.frontFigures) && !t.includes(STRINGS.frontLately), 'the figures and the latest changes are on the Explorer');
});
await test('R3 recommendation 3: a late routine reads as a problem outside any fold, and a waiting item shows why', () => {
  const dash = needsDash({ routines: okData([routine('Good', 'OK'), routine('Bad', 'Late')]),
    waiting: okData([{ id: 'w', item: 'Review the thing', why: 'Ready for your review', where: 'Thread', link: 'https://claude.ai/code/x', since: '2026-11-12T12:00:00Z' }]),
    half_built_issues: okData([{ key: 'k1', state: 'open', kind: 'partial', severity: 'high', title: 'One', url: null }]) });
  const node = needsPage(dash);
  const t = flat(node);
  ok(t.includes('1 of 2 scheduled tasks healthy; 1 late, failing or to check') && t.includes('Late Bad') && !t.includes('Good'), t);
  ok(t.includes('Ready for your review (1)') && t.includes('Review the thing') && t.includes('Nov 12, 7:00 AM') && !t.includes('Nothing is waiting on you.'), t);
  eq(textOf(findAll(node, (n) => n.tag === 'mark')[0]).trim(), '1 thing', 'what waits on you is marked');
  ok(t.includes('Half-built and broken features: 1 open'), 'the half-built line shows when an issue is open');
  ok(findAll(node, (n) => n.tag === 'details').every((d) => !textOf(d).includes('Bad')), 'a problem is never inside a fold');
  const unknown = flat(needsPage(needsDash({ routines: { status: 'loading' } })));
  ok(!unknown.includes('scheduled tasks healthy'), 'no routine data is not a healthy loop');
});
await test('R3 recommendation 3: an empty address opens Needs you in the private build only', () => {
  const pub = ['summary', 'results', 'changes', 'spend', 'activity'];
  eq(parsePrivate('', '').name, 'needs');
  eq(parseRoute('', '', pub).name, 'summary');
  eq(JSON.stringify(parsePrivate('#/summary', '')), '{"name":"moved","id":"#/summary"}', 'the dashboard has no Summary: an old link says it moved');
  eq(parseRoute('#/summary', '', pub).name, 'summary');
  const src = fs.readFileSync(path.join(EXPLORER, 'src', 'entries', 'private.js'), 'utf8');
  ok(/home:\s*'#\/needs'/.test(src) && /parse:\s*parsePrivate/.test(src), 'the private entry boots on Today with its own routes');
});
const DRIFT = (n) => ({ kind: 'context-drift', subject: 'skill', name: 'skill-' + (n % 14), fixture: 'fx-' + n, repository: 'example-owner/r', drift_since: n === 0 ? '2026-11-02T10:00:00Z' : '2026-11-05T10:00:00Z' });
await test('R3 recommendation 4: 29 context-drift rows are one row that says who acts, with all 29 under a fold', () => {
  const alerts = Array.from({ length: 29 }, (_, i) => DRIFT(i));
  const dash = needsDash({ half_built_issues: okData([{ key: 'k1', state: 'open', kind: 'partial', severity: 'low', title: 'One', url: null }]) });
  const d = doc({ alerts, generated_at: '2026-11-12T19:00:00Z' });
  const flatRows = attentionRows(dash, d);
  eq(flatRows.length, 30, 'attentionRows stays the flat list the Summary count reads');
  const groups = attentionGroups(flatRows);
  ok(groups.length <= 5 && groups.length === 2, 'at most 5 rows: ' + groups.length);
  const g = groups.find((r) => r.children);
  eq(g.children.length, 29);
  eq(g.what, 'Re-pin 29 evals across 14 skills');
  ok(/task that writes evals re-pins them/.test(g.note) && g.note.includes('Nov 2'), g.note);
  const node = needsPage(dash, d);
  const fold = findAll(node, (n) => n.tag === 'details' && textOf(n).includes('Show all 29'))[0];
  ok(fold, 'a fold labeled with the count');
  eq(findAll(fold, (n) => n.tag === 'li').length, 29, 'expanding shows all 29');
  // Three or fewer rows of a kind stay separate rows.
  eq(attentionGroups(attentionRows(fakeDash({}), doc({ alerts: alerts.slice(0, 3) }))).length, 3);
  eq(attentionGroups(attentionRows(fakeDash({}), doc({ alerts: alerts.slice(0, 4) }))).length, 1);
});
await test('PR 984: the refresh clock, not the allowance row, decides the banner', () => {
  const ALLOW = okData([{ measure: 'eval_spend_since_reset', points: 1, computed_at: '2026-11-12T00:00:00Z' }]);
  const refresh = (iso, every) => okData([{ refreshed_at: iso, refresh_every_hours: every }]);
  const banner = (dash) => flat(renderPrivate(doc(), { name: 'needs', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) })).includes('last refreshed');
  // An unchanged allowance row for 20 hours (the Compare step skips unchanged datasets) is not a failed refresh.
  ok(!banner(fakeDash({ eval_allowance: ALLOW, refresh: refresh('2026-11-12T20:00:00Z', 12) })), 'fresh refresh clock, old allowance');
  eq(snapshotMs(fakeDash({ eval_allowance: ALLOW, refresh: refresh('2026-11-12T20:00:00Z', 12) })), Date.parse('2026-11-12T20:00:00Z'));
  ok(banner(fakeDash({ eval_allowance: ALLOW, refresh: refresh('2026-11-12T01:00:00Z', 12) })), 'old refresh clock warns');
  ok(!banner(fakeDash({ eval_allowance: ALLOW, refresh: refresh('2026-11-12T01:00:00Z', 24) })), 'a 24-hour interval allows 19 hours');
  ok(banner(fakeDash({ eval_allowance: ALLOW })), 'no refresh row falls back to the allowance time and 12 hours');
});
await test('R3 recommendation 9: a snapshot older than a refresh allows warns on every group; a fresh one does not', () => {
  const SNAP = (iso) => okData([{ measure: 'eval_spend_since_reset', points: 1, computed_at: iso }]);
  const old = fakeDash({ eval_allowance: SNAP('2026-11-12T01:16:00Z') });
  eq(snapshotMs(old), Date.parse('2026-11-12T01:16:00Z'));
  eq(staleHours(snapshotMs(old), NOW_ET4PM), 19);
  eq(staleHours(Date.parse('2026-11-12T20:00:00Z'), NOW_ET4PM), null, 'one hour old');
  eq(staleHours(NOW_ET4PM - 13 * 3600000, NOW_ET4PM), null, 'exactly at the limit is not past it');
  eq(staleHours(NOW_ET4PM - 13 * 3600000 - 1, NOW_ET4PM), 13);
  eq(staleHours(NaN, NOW_ET4PM), null, 'no snapshot is no claim');
  eq(staleHours(NOW_ET4PM - 20 * 3600000, NOW_ET4PM, 24), null, 'a 24-hour interval allows 20 hours');
  for (const name of ['needs', 'activity', 'private', 'setup', 'moved', 'skills']) {
    const t = flat(renderPrivate(doc(), { name, id: null }, { ext: makeExt(old, { now: () => NOW_ET4PM }) }));
    ok(t.includes('This page was last refreshed Nov 11, 2026, 8:16 PM ET, 19 hours ago. It refreshes every 12 hours, so a refresh did not land.'), name + ': ' + t.slice(0, 200));
  }
  const fresh = fakeDash({ eval_allowance: SNAP('2026-11-12T20:00:00Z') });
  for (const name of ['needs', 'activity', 'private', 'setup']) ok(!flat(renderPrivate(doc(), { name, id: null }, { ext: makeExt(fresh, { now: () => NOW_ET4PM }) })).includes('last refreshed'), name + ' fresh');
  ok(!flat(renderRoute(doc(), { name: 'summary', id: null }, {})).includes('last refreshed'), 'the public build has no banner');
});
await test('R12: a page dates the dashboard snapshot once, at its foot, and names no dataset id', () => {
  const dash = needsDash({ routines: okData([routine('R1', 'OK')]) });
  const node = renderPrivate(doc(), { name: 'activity', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) });
  for (const page of [node, renderPrivate(doc(), { name: 'private', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) })]) {
    const t = flat(page);
    ok(t.includes('dashboard snapshot Nov 12, 2026, 3:00 PM ET'), t.slice(-400));
    eq(t.split('dashboard snapshot').length - 1, 1, 'once');
    ok(!/\(routines\)|\bAs of\b/.test(t), 'no dataset id and no per-panel line');
  }
  const strings = fs.readFileSync(path.join(EXPLORER, 'src', 'private', 'strings.js'), 'utf8');
  ok(!/From the dashboard snapshot/.test(strings), 'no per-panel snapshot line left');
});

const CPULL = (n, title, head, merged, extra) => Object.assign({ repo: 'example-adopter/acsi-agentskills', number: n, title, head_ref: head, state: merged ? 'merged' : 'open',
  created_at: '2026-10-01T10:00:00Z', updated_at: merged || '2026-11-01T10:00:00Z', merged_at: merged || null, url: 'https://github.com/example-adopter/acsi-agentskills/pull/' + n }, extra || {});
const CHDOC = () => doc({ generated_at: '2026-11-12T17:00:00Z',
  activity: { fetched_at: '2026-11-12T17:00:00Z', since: '2026-10-29T17:00:00Z', repos: [], issues: [], runs: [], pulls: [
    CPULL(142, 'Proposed workflow-path-audit SKILL.md edit (improvement run 20261110T1)', 'eval-improve/workflow-path-audit', '2026-11-10T15:00:00Z'),
    CPULL(111, 'New skill: demo-new', 'draft-skill/demo-new', '2026-11-07T15:00:00Z'),
    CPULL(120, 'Remove acsi-coding-anywhere/old-skill: unused (removal policy)', 'retire-skill/old-skill', '2026-11-05T15:00:00Z'),
    CPULL(90, 'Proposed old-edit SKILL.md edit (improvement run r)', 'eval-improve/old-edit', '2026-10-01T15:00:00Z'),
    CPULL(150, 'Proposed open-edit SKILL.md edit (improvement run r)', 'eval-improve/open-edit', null),
    CPULL(7, 'Fix a typo', 'fix/typo', '2026-11-09T15:00:00Z')] },
  lessons: { date: '2026-11-10', items: [{ kind: 'new-skill', subject: 'demo-new', evidence_count: 7 }], left_out: null, issues: [] },
  removed_skills: [{ name: 'old-skill', plugin: 'acsi-coding-anywhere', date: '2026-11-05', reverse_url: 'https://github.com/example-adopter/acsi-agentskills/pulls?q=head%3Aretire-skill%2Fold-skill' },
    { name: 'ancient', plugin: 'p', date: '2026-09-28', reverse_url: 'https://github.com/example-adopter/acsi-agentskills/pulls?q=head%3Aretire-skill%2Fancient' }],
  guidance: { sections: [], removed: [{ id: 'old-section', date: '2026-11-01', reverse_url: 'https://github.com/example-adopter/_agent-guidance/pulls?q=head%3Aretire-guidance%2Fold-section' }] },
  agent_made: { rule_since: '2026-10-26T14:40:02Z', summary: {}, items: [
    { kind: 'check', id: 'demo-check', origin: 'agent', created: '2026-11-03T00:00:00Z', impact: { runs: 12, blocked: 3 } },
    { kind: 'skill', id: 'demo-new', origin: 'loop', created: '2026-11-07T00:00:00Z', impact: {} },
    { kind: 'section', id: 'person-made', origin: 'person', created: '2026-11-04T00:00:00Z', impact: {} }] } });
await test('R3 recommendation 5: the changes list is the last 30 days, newest first, every row with a reason, removals matched to their pull request', () => {
  const rows = changeRows(CHDOC());
  eq(rows.map((r) => r.kind + ':' + r.subject).join(','), 'editSkill:workflow-path-audit,newSkill:demo-new,removeSkill:old-skill,newCheck:demo-check,removeSection:old-section,removeSkill:ancient');
  ok(rows.every((r) => typeof r.why === 'string' && r.why.length > 10), 'every row has a reason');
  eq(rows.filter((r) => r.subject === 'old-skill').length, 1, 'the removal and its pull request are one row');
  eq(rows[2].pr.number, 120); eq(rows[2].undo.includes('retire-skill%2Fold-skill'), true);
  ok(rows[2].why.includes('not used'), 'the reason is read from the removal title: ' + rows[2].why);
  ok(rows[1].why.includes('7 lessons'), rows[1].why);
  ok(rows[3].why.includes('12 times') && rows[3].why.includes('blocked 3'), rows[3].why);
  eq(rows.filter((r) => r.subject === 'demo-new').length, 1, 'a new-skill pull request and the agent-made skill are one row');
  ok(!rows.some((r) => [90, 150, 7].includes(r.pr && r.pr.number)), 'an older, an open and a non-loop pull request are not listed');
  ok(!flat(renderRoute(CHDOC(), { name: 'changes', id: null }, {})).includes('ancient'), 'removed before the window: only in the removals-only view');
  eq(changeRows(doc({})).length, 0);
});
await test('2027-01-01: a moved or renamed item is never called new, and each skill and section says what its own entry says', () => {
  const made = (id, kind, origin, more) => Object.assign({ kind, id, origin, created: '2026-11-08T00:00:00Z', impact: {} }, more);
  const d = CHDOC(), url = 'https://github.com/o/r/issues/1';
  d.agent_made.items = [
    made('moved', 'skill', 'agent', { created: '2026-03-31T00:00:00Z', entry: { at: '2026-11-09T00:00:00Z', label: 'Moved into a skill', why: 'Moved here from the guidance.', url } }),
    made('long-ago', 'skill', 'agent', { entry: { at: '2026-09-24T00:00:00Z', label: 'Copied skill', why: 'x', url: null } }),
    made('bare', 'section', 'agent'), made('loop-check', 'check', 'loop')];
  const by = Object.fromEntries(changeRows(d).filter((r) => !r.pr).map((r) => [r.subject, r]));
  eq(by.moved.why, 'Moved here from the guidance.');
  ok(!('long-ago' in by), 'listed on the day it arrived, not the day it was made');
  eq(by.bare.why, 'Added by an agent.', 'a document with no entry claims nothing more');
  ok(by['loop-check'].why.startsWith('Added by the loop; no run'), by['loop-check'].why);
  const page = renderRoute(d, { name: 'changes', id: null }, {});
  for (const t of [flat(page), flat(renderRoute(d, { name: 'summary', id: null }, {}))]) ok(t.includes('Moved into a skill: moved') && !t.includes('New skill: moved'), t.slice(0, 400));
  eq(findAll(page, (n) => n.tag === 'a' && n.attrs.href === url).length, 1, 'the move links its history');
});
await test('R3 recommendation 5: the page shows the list by day with change, target, reason, pull request and undo, and removals only on #/changes/removed', () => {
  const t = flat(renderRoute(CHDOC(), { name: 'changes', id: null }, {}));
  for (const w of ['What the loop changed', 'Edited skill', 'New skill', 'Removed skill', 'New hard check', 'Removed guidance section', STRINGS.changeWhy.checkRan(12, 3).slice(0, 12), STRINGS.changeUndo, 'Nov 10', 'acsi-agentskills #142', 'Revert']) ok(t.includes(w), w);
  ok(t.indexOf('Nov 10') < t.indexOf('Nov 7') && t.indexOf('Nov 7') < t.indexOf('Nov 5'), 'newest first');
  const days = findAll(renderRoute(CHDOC(), { name: 'changes', id: null }, {}), (n) => n.tag === 'h3' && n.attrs.class === 'day').map((n) => textOf(n));
  eq(new Set(days).size, days.length, 'one heading a day');
  const only = flat(renderRoute(CHDOC(), parseRoute('#/removed', '', Object.keys(ROUTE_GROUPS)), {}));
  ok(only.includes('old-skill') && only.includes('old-section') && only.includes('ancient'), 'every removal, whenever');
  ok(!only.includes('Edited skill') && !only.includes('New hard check'), 'nothing else');
  const hrefs = findAll(renderRoute(CHDOC(), { name: 'changes', id: null }, {}), (n) => n.tag === 'a').map((n) => n.attrs.href);
  ok(hrefSet(hrefs).has('#/skills/workflow-path-audit'), 'the subject pages');
  // The All / Removals switch is two buttons that keep their own addresses.
  const seg = findAll(renderRoute(CHDOC(), { name: 'changes', id: null }, {}), (n) => n.tag === 'button' && 'aria-pressed' in n.attrs && [STRINGS.changesAll, STRINGS.changesRemovedOnly].includes(textOf(n).trim()));
  const went = seg.map((b) => { const location = {}; b.attrs.onclick({ currentTarget: { ownerDocument: { defaultView: { location } } } }); return b.attrs['aria-pressed'] + ':' + location.hash; });
  eq(went.join(' '), 'true:#/changes false:#/changes/removed');
});
await test('R3 recommendation 5: live merged pull requests show on Activity, and the changes list keeps each pull request once', () => {
  const pull = { repo: 'acsi-agentskills', number: 160, title: 'New skill: live-only', author: 'x', closed_at: '2026-11-11T15:00:00Z', url: 'https://github.com/' + 'example-adopter/acsi-agentskills/pull/160' };
  const ext = makeExt(fakeDash({ merged_prs: okData([pull]) }));
  ok(flat(renderPrivate(CHDOC(), { name: 'activity', id: null }, { ext })).includes('live-only'));
  const d = CHDOC();
  d.activity.pulls = d.activity.pulls.concat(d.activity.pulls);
  eq(changeRows(d).length, changeRows(CHDOC()).length, 'a pull request listed twice is not doubled');
});
await test('R2 and R7: the stages are told by a story, not listed; Changes holds the one trending table and Needs you none', () => {
  ok(!('loopStages' in STRINGS) && !('howEval' in STRINGS) && !('engineersHeading' in STRINGS), 'the How it works page\'s own text is gone');
  ok(!('loopPrsHeading' in STRINGS) && !('removedHeading' in STRINGS), 'the removed panels\' strings are gone');
});
await test('R4 and R5: Spend and use has no pull-request-by-week panel and no red CI panel, public or private', () => {
  const d = doc({ activity: { fetched_at: '2026-10-31T21:00:00Z', since: '2026-10-24T00:00:00Z', repos: ['example-adopter/skills-evals'], issues: [],
    pulls: [CPULL(1, 'x', null, '2026-10-30T10:00:00Z')], runs: [{ repo: 'example-adopter/skills-evals', run_id: 9, workflow: 'CI', title: 'CI', conclusion: 'failure', state: 'completed', created_at: '2026-10-30T10:00:00Z', url: 'https://github.com/Adam-S-Daniel/skills-evals/actions/runs/9' }] } });
  for (const ext of [null, makeExt(fakeDash({ usage_rows: okData([{ kind: 'repo', repo: 'r', week: '2026-10-26', prs_opened: 3 }]) }))]) {
    const t = flat(ext ? renderPrivate(d, { name: 'private', id: null }, { ext }) : renderRoute(d, { name: 'spend', id: null }, {}));
    ok(!/Pull requests by week|Red CI runs|Red in CI runs|Pull request outcomes/.test(t), t.slice(0, 300));
  }
  ok(!('impactPrs' in STRINGS) && !('impactRed' in STRINGS), 'their strings are gone');
});
await test('PR 984: an old route name with anything after it still opens its new home', () => {
  const all = Object.keys(ROUTE_GROUPS);
  const at = (hash) => JSON.stringify(parseRoute(hash, '', all));
  eq(at('#/loop/x'), '{"name":"changes","id":null}');
  eq(at('#/loop/'), '{"name":"changes","id":null}');
  eq(at('#/impact/anything/else'), '{"name":"spend","id":null}');
  eq(at('#/ops/'), '{"name":"activity","id":null}');
  eq(at('#/removed/'), '{"name":"changes","id":"removed"}');
  eq(at('#/removed/x'), '{"name":"changes","id":"removed"}');
  eq(at('#/hooks/'), '{"name":"hooks","id":null}', 'a current route with a bare slash is unchanged');
});
await test('PR 984: every folded kind on Needs you says who acts', () => {
  const alerts = (n) => Array.from({ length: n }, (_, i) => ({ name: 'skill-' + i, kind: 'retire', text: 'due for removal', url: 'https://github.com/example-owner/r/issues/' + i, subject: 'skill' }));
  const fx = (kind) => Array.from({ length: 4 }, (_, i) => ({ finding_id: kind + i, kind, severity: kind === 'idle' ? 'medium' : 'high', subject: kind + i, url: 'https://github.com/example-owner/r/issues/' + i }));
  const dash = fakeDash({ half_built_issues: okData(Array.from({ length: 4 }, (_, i) => ({ key: 'h' + i, state: 'open', kind: 'broken', severity: 'high', title: 'T' + i, url: 'https://github.com/example-owner/r/issues/' + i, repo: 'r', age_days: 1 }))) });
  const groups = attentionGroups(attentionRows(dash, doc({ alerts: alerts(4), fixture_queue: { findings: fx('idle').concat(fx('broken')) } })));
  eq(groups.length, 4, groups.map((g) => g.kind).join('; '));
  for (const g of groups) ok(g.children && typeof g.note === 'string' && g.note.length > 20, g.kind + ' names who acts');
  ok(groups.find((g) => /idle/.test(g.kind)).note.includes('nothing for you') || groups.find((g) => /idle/.test(g.kind)).note.includes('Nothing for you'), 'the idle fixture note');
  // No inner scroll box: the note and the fold are not cut off.
  const node = needsPage(dash, doc({ alerts: alerts(4) }));
  ok(findAll(node, (n) => n.tag === 'div' && String(n.attrs && n.attrs.class || '').split(' ').includes('tall')).length === 0, 'no tall scroller on the attention table');
});
// Owner report 2026-11-17: a folded row showed its worst severity as if all
// six rows had it, and a second section repeated the list with other counts.
await test('Needs attention: half-built counts come from the listed rows, a folded row counts each severity, and nothing repeats the list', () => {
  const issue = (i, kind, severity, extra) => Object.assign({ key: 'h' + i, state: 'open', kind, severity, title: 'T' + i, url: 'https://github.com/example-owner/r/issues/' + i, repo: 'example-owner/r', age_days: 1, needs_owner: '' }, extra || {});
  const hb = [issue(1, 'broken', 'low'), issue(2, 'broken', 'high'), issue(3, 'broken', 'high'), issue(4, 'broken', 'high'), issue(5, 'broken', 'low', { needs_owner: 'needs you' }), issue(6, 'broken', 'low'),
    issue(7, 'idle', 'medium'), issue(8, 'idle', 'medium'), issue(9, 'broken', 'high', { state: 'closed' }), issue(10, 'idle', 'low', { state: 'closed' })];
  const dash = needsDash({ half_built_issues: okData(hb) });
  const d = doc({ generated_at: '2026-11-12T19:00:00Z' });
  const groups = attentionGroups(attentionRows(dash, d));
  const g = groups.find((x) => x.children);
  eq(JSON.stringify(g.severities), JSON.stringify([{ severity: 'high', count: 3 }, { severity: 'low', count: 3 }]));
  eq(g.children.map((c) => c.severity).join(','), 'high,high,high,low,low,low', 'the fold lists worst first');
  const node = needsPage(dash, d);
  const t = flat(node);
  ok(t.includes('Half-built and broken features: 8 open, of which 3 high severity and 1 needs you; 2 fixed in the last 7 days. Last checked'), t);
  ok(t.includes('3 high') && t.includes('3 low'), 'the folded row counts each severity: ' + t);
  eq(t.split('Half-built and broken features').length - 1, 1, 'named once: no second section');
  eq(findAll(node, (n) => n.tag === 'section' && /banner/.test(n.attrs && n.attrs.class || '') && textOf(n).includes('Half-built')).length, 0, 'no banner section');
  // The line's open count is the number of half-built rows the table holds.
  eq(attentionRows(dash, d).filter((r) => r.family === 'half-built').length, 8);
  // One severity across a fold stays one plain pill.
  const same = attentionGroups(attentionRows(needsDash({ half_built_issues: okData([2, 3, 4, 9].map((i) => issue(i, 'broken', 'high'))) }), d)).find((x) => x.children);
  eq(same.severities.length, 1);
});
await test('PR 984: the changes list and the loop filter share one table of kinds; a branch decides when the document has one', () => {
  eq(LOOP_KINDS.map((k) => k.kind).join(','), 'editSkill,editGuidance,newSkill,removeSkill,removeSection');
  // Every kind's own branch and title are loop changes by both rules, and name that kind.
  const samples = { editSkill: ['eval-improve/x', 'Improve `x`: more'], editGuidance: ['eval-guidance-improve/x', 'Proposed x guidance edit'], newSkill: ['draft-skill/x', 'New skill: x'],
    removeSkill: ['retire-skill/x', 'Remove a/x: unused'], removeSection: ['retire-guidance/x', 'Retire guidance section x'] };
  for (const [kind, [ref, title]] of Object.entries(samples)) {
    ok(LOOP_BRANCH.test(ref) && LOOP_TITLE.test(title), kind + ' matches the shared patterns');
    eq(pullKind({ head_ref: ref, title: 'unrelated' }), kind, kind + ' by branch');
    eq(pullKind({ title }), kind, kind + ' by title');
    ok(isLoopPull({ head_ref: ref }) && isLoopPull({ title }), kind + ' is a loop pull');
  }
  // With a branch the title never decides: an ordinary branch titled like a loop change is no loop change.
  eq(pullKind({ head_ref: 'feature/x', title: 'New skill: x' }), null);
  ok(!isLoopPull({ head_ref: 'feature/x', title: 'New skill: x' }));
  eq(pullKind({ title: 'Fix a typo' }), null);
  ok(!STRINGS.changeWhy.checkRan(1, 1).includes('lesson') && !STRINGS.changeWhy.checkNew.includes('lesson'), 'no claim the data cannot back');
});
await test('a check CI ran never reads as not run: blocks or counted runs show it ran', () => {
  // workflow-rules (CI only, 10 blocks) and privacy (counted locally, CI uncounted) read "not run yet" on Dec 15.
  const notRun = STRINGS.changeWhy.checkNew;
  ok(checkWhy({ runs: null, runs_counted: 0, blocked: 10 }) !== notRun && checkWhy({ runs: null, runs_counted: 0, blocked: 10 }).includes('10'), 'CI blocks count as runs');
  ok(checkWhy({ runs: null, runs_counted: 5597, blocked: 10 }).includes('at least 5,597'), 'counted runs are a floor');
  ok(checkWhy({ runs: 12, runs_counted: 12, blocked: 3 }).includes('12 times'), 'a full count stays exact');
  eq(checkWhy({ runs: 0, runs_counted: 0, blocked: 0 }), notRun, 'nothing recorded');
  ok(!/has not run/.test(notRun), 'no claim the data cannot back: CI runs are not counted');
});
await test('PR 984: private Spend shows the weekly money once, the cost table folded, and explains approximate points once', () => {
  const weeks = [{ week: '2026-11-09', eval_runs: 3, plan_meter_points: 1, api_usd: 14.41, thread_spend_usd: 335.49, run_usd: 91.75 }];
  const dash = fakeDash({ cost_benefit_summary: okData([{ key: 'k', label: 'Summary measure', value: 1, target: null, status: null, note: '' }]),
    cost_benefit_weeks: okData([{ week: '2026-11-09', run_count: 1, run_points_est: 1, sched_points: 1, total_points: 2, api_usd: 1, dev_usd: 1, dev_points: 1, changes: 0, real_work_reach: 0, owner_messages: 0 }]) });
  const node = renderPrivate(doc({ generated_at: '2026-11-12T17:00:00Z', spend: { generated_at: '2026-11-12T01:00:00Z', weeks, rates: RATES } }), { name: 'private', id: null }, { ext: makeExt(dash) });
  const t = flat(node);
  eq(t.split('Points are approximate').length - 1, 1, 'approximate points explained once: ' + t.slice(0, 300));
  ok(t.includes('Summary measure'), 'the summary measures stay');
  const folds = findAll(node, (n) => n.tag === 'details').filter((d) => flat(d).includes('Cost by week'));
  eq(folds.length, 1, 'the weekly cost table sits under a fold');
  const panels = findAll(node, (n) => n.tag === 'section');
  ok(panels.some((p) => /^Development/.test(flat(p).trim())), 'development has its own panel');
});
await test('the routines table shows each scheduled task\'s cost in points, with the total and the loop split', () => {
  const R = (name, lane, inLoop, run, week, runs) => ({ name, what: 'w', schedule: 's', last_run: null, health: 'OK', note: '', id: name, link: null, lane, in_loop: inLoop, points_per_run: run, points_per_week: week, runs_per_week: runs });
  const rows = [R('Worker', 'meter', true, 0.3, 8.4, 28), R('Brief', 'meter', false, 0.2, 1.4, 7), R('Runner', 'eval_cap', true, 0.06, 0.4, 7), R('New', 'meter', true, null, null, 7),
    { name: 'Sweep', what: 'w', schedule: 's', last_run: null, health: 'OK', note: '', id: 'sweep.yml', link: null }];
  eq(flat(taskCostLine(rows)).trim(), 'Scheduled tasks: \u22489.8 points a week (\u22488.4 points in the loop, \u22481.4 points outside); eval runner \u22480.40 points, in eval runs; 1 unmeasured.');
  eq(taskCostLine([rows[4]]), null, 'no cost data, no line');
  const ext = makeExt(fakeDash({ routines: okData(rows) }));
  const t = ext.opsTop().map(flat).join(' ');
  ok(t.includes('Points a week') && t.includes('\u22488.4 points') && t.includes('\u22480.30 points'), t.slice(0, 400));
  ok(t.includes(STRINGS.noValue), 'an unmeasured task reads as no value, never a guess');
});
await test('the standing-yes panel lists the rows with links, or says why there are none', () => {
  const row = (id, date, thread, what, links) => ({ id, day: '2026-12-08', date, thread, what, links });
  const rows = [row('r5', 'Dec 8, 11:58 AM', 'Finish it', 'merged two bumps', [{ url: 'https://github.com/o/r/pull/1', label: 'r#1' }, { url: 'https://example.com/x', label: 'example.com' }])];
  const panel = (data) => flat(makeExt(fakeDash(data ? { standing_yes: okData(data) } : {})).standingYes());
  const t = panel(rows);
  ok(t.includes('What Claude did on its own, last 7 days') && t.includes('Steps threads took under your standing yes, without asking first.') && t.includes('Each step is one line in standing-yes/log.md.') && t.includes('Dec 8') && t.includes('Finish it') && t.includes('merged two bumps'), t);
  const links = [];
  (function walk(n) { if (n && n.tag === 'a') links.push(n.attrs.href); if (n && n.children) n.children.forEach(walk); })({ children: [makeExt(fakeDash({ standing_yes: okData(rows) })).standingYes()] });
  eq(links.length, 1, 'only the github link is an anchor; other hosts show as text');
  eq(new URL(links[0]).host, 'github.com');
  eq(new URL(links[0]).pathname, '/o/r/pull/1');
  ok(panel([{ id: 'empty', what: 'No uses in the last 7 days', links: [] }]).includes('No uses in the last 7 days'));
  ok(panel([{ id: 'missing', what: 'Log not found', links: [] }]).includes('Log not found'));
  ok(!panel(null).includes('What Claude did on its own'), 'without the dataset the panel hides');
  const d = fakeDash({ standing_yes: okData(rows) });
  const ext = makeExt(d);
  ok(flat(renderPrivate(doc(), { name: 'activity', id: null }, { ext })).includes('What Claude did on its own'), 'Activity shows the panel');
  ok(!flat(renderRoute(doc(), { name: 'changes', id: null }, {})).includes('What Claude did on its own'), 'the public Changes view never does');
});
await test('the standing-yes links draw when the Dashboard hands them over as JSON text (Dec 9 phone error)', () => {
  // The Dashboard runtime gives a file dataset's nested list to the page as JSON text, not an array.
  const rows = [{ id: 'r1', day: '2026-12-09', date: 'Dec 9, 2:00 PM', thread: 'T', what: 'w', links: JSON.stringify([{ url: 'https://github.com/o/r/pull/7', label: 'r#7' }]) }];
  const hrefs = [];
  (function walk(n) { if (n && n.tag === 'a') hrefs.push(n.attrs.href); if (n && n.children) n.children.forEach(walk); })({ children: [makeExt(fakeDash({ standing_yes: okData(rows) })).standingYes()] });
  eq(hrefs.length, 1, 'the link from JSON text is an anchor');
  eq(new URL(hrefs[0]).pathname, '/o/r/pull/7');
  const t = flat(makeExt(fakeDash({ standing_yes: okData([Object.assign({}, rows[0], { links: '{not json' })]) })).standingYes());
  ok(t.includes('What Claude did on its own') && !t.includes(STRINGS.panelFail('')), 'unreadable link text draws the row without links');
});
await test('a panel that throws shows its own heading once, never the view name', () => {
  const quiet = console.error; console.error = () => {};
  let node;
  try { node = renderPrivate(doc(), { name: 'activity', id: null }, { ext: Object.assign(makeExt(fakeDash({})), { standingYes: () => { throw new TypeError('boom'); } }) }); } finally { console.error = quiet; }
  ok(flat(node).includes(STRINGS.panelFail('TypeError: boom')), 'says why');
  const heads = findAll(node, (n) => (n.tag === 'h1' || n.tag === 'h2') && textOf(n).trim() === P.tabs.activity);
  ok(heads.length <= 1, 'the view name heads the view at most once, not the failure too: ' + heads.length);
});
await test('R11: no Decisions column, cleanup list or decisions panel is built, and no string for them is left', () => {
  const dash = fakeDash({ cost_benefit_summary: okData([{ key: 'k', label: 'L', value: 1, target: null, status: null, note: '' }]),
    cost_benefit_weeks: okData([{ week: '2026-11-02', run_count: 1, run_points_est: 1, api_usd: 1, dev_usd: 1, dev_points: 1, changes: 0, real_work_reach: 0, owner_messages: 0, decisions: 4 }]),
    cleanup: okData([{ id: 'C1', item: 'Cleanup item text', done_when: 'x', status: 'Done' }]), decisions: okData([{ date: '2026-11-01', decision: 'A decision text', link: null }]) });
  const ext = makeExt(dash);
  const cost = flat(renderPrivate(doc(), { name: 'private', id: null }, { ext }));
  ok(cost.includes('Cost and benefit') && !cost.includes('Decisions'), 'the weekly table has no Decisions column');
  const ops = flat(renderPrivate(doc(), { name: 'activity', id: null }, { ext }));
  ok(!/Cleanup list|Your decisions|Cleanup item text|A decision text/.test(ops), 'no cleanup or decisions panel');
  const priv = fs.readFileSync(path.join(EXPLORER, 'src', 'private', 'strings.js'), 'utf8');
  ok(!/cleanupHeading|decisionsHeading|colDecisions/.test(priv));
});
await test('R3 and R11 class guard: every dataset the private source reads is in datasets.json, and every dataset there is read', () => {
  const defined = Object.keys(JSON.parse(fs.readFileSync(DATASETS, 'utf8')));
  const read = new Set();
  const dir = path.join(EXPLORER, 'src');
  (function scan(d) {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) { scan(p); continue; }
      if (!p.endsWith('.js')) continue;
      (function walk(n) {
        if (!n || typeof n.type !== 'string') return;
        if (n.type === 'CallExpression' && n.callee.type === 'Identifier' && ['rowsOf', 'some', 'ok'].includes(n.callee.name)) {
          const a = n.arguments[n.callee.name === 'ok' ? 0 : 1];
          if (a && a.type === 'Literal' && typeof a.value === 'string') read.add(a.value);
        }
        if (n.type === 'CallExpression' && n.callee.type === 'MemberExpression' && n.callee.property.name === 'loader' && n.arguments[0] && n.arguments[0].type === 'Literal') read.add(n.arguments[0].value);
        for (const [k, v] of Object.entries(n)) { if (k === 'type') continue; if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === 'object') walk(v); }
      })(acorn.parse(fs.readFileSync(p, 'utf8'), { ecmaVersion: 'latest', sourceType: 'module' }));
    }
  })(dir);
  eq([...read].filter((id) => !defined.includes(id)).join(','), '', 'read but not defined');
  // Read by name elsewhere: the explorer documents by the adapter, budget and roster by makeExt's helpers.
  const apart = new Set([DATASET_ID, PRIVATE_DATASET_ID]);
  eq(defined.filter((id) => !read.has(id) && !apart.has(id)).join(','), '', 'defined but never read');
});
await test('R3: the dashboard runtime keeps no loop_* dataset, gate, cleanup or decisions id', () => {
  const defined = Object.keys(JSON.parse(fs.readFileSync(DATASETS, 'utf8')));
  for (const gone of ['cleanup', 'decisions', 'gate', 'loop_stages', 'loop_grid', 'loop_lanes', 'loop_gaps']) ok(!defined.includes(gone), gone);
});
await test('the account checks show one line for each ratio and one for the unlisted resets, and none without the data', () => {
  const weeks = [{ week: '2026-11-09', eval_runs: 3, plan_meter_points: 1, api_usd: 1, thread_spend_usd: 1, run_usd: 1, run_points: 2 }];
  const account = { generated_at: '2026-11-12T01:00:00Z', unlisted_resets: 1,
    account_ratio: { days: 7, low: 0.8123, high: 0.9} ,
    loop_ratio: { days: 28, points: 31.5, low: null, high: null } };
  const t = flat(renderRoute(doc({ spend: { generated_at: '2026-11-12T01:00:00Z', weeks }, account }), { name: 'spend', id: null }, {}));
  ok(t.includes('all hours, 7 days: 0.81 to 0.90.'), 'the whole account line: ' + t.slice(0, 900));
  ok(t.includes('only hours the loop ran, 28 days: too little, 32 points of rise.'), 'the loop line says too little rise and shows its points');
  ok(t.includes('Limit resets not yet on the loop\'s calendar, last 4 weeks: 1.'), 'the count');
  const none = flat(renderRoute(doc({ spend: { generated_at: '2026-11-12T01:00:00Z', weeks }, account: null }), { name: 'spend', id: null }, {}));
  ok(!none.includes('per point the loop logged') && !none.includes('Limit resets not yet on'), 'no account section, no lines');
  const old = flat(renderRoute(doc({ spend: { generated_at: '2026-11-12T01:00:00Z', weeks } }), { name: 'spend', id: null }, {}));
  ok(!old.includes('Limit resets not yet on'), 'a document from before the section shows none');
  const unknown = flat(renderRoute(doc({ spend: { generated_at: '2026-11-12T01:00:00Z', weeks }, account: { ...account, unlisted_resets: null } }), { name: 'spend', id: null }, {}));
  ok(unknown.includes('Limit resets not yet on the loop\'s calendar, last 4 weeks: unknown.'), 'an unknown count reads unknown, not zero');
});
await test('recommendation 6: spend answers for this week and last week in estimated points, with week starts in Eastern time and the share that bought nothing', () => {
  const weeks = [{ week: '2026-11-02', eval_runs: 5, plan_meter_points: 2, api_usd: 200, thread_spend_usd: 4000, run_usd: 900, run_points: 1800 },
    { week: '2026-11-09', eval_runs: 3, plan_meter_points: 1, api_usd: 14.41, thread_spend_usd: 340, run_usd: 90, scheduled_usd: 68, run_points: 180, scheduled_points: 34 },
    { week: '2026-10-26', eval_runs: 1, plan_meter_points: 1, api_usd: 1, thread_spend_usd: 1, run_usd: 1, run_points: 2 }];
  const two = spendWeeks(doc({ spend: { weeks } }));
  eq(two.map((w) => w.week).join(','), '2026-11-09,2026-11-02', 'the two newest, newest first');
  eq([two[0].evals, two[0].sched, two[0].api, two[0].dev].join(','), '180,34,14.41,340', 'allowance parts in estimated points, API credit and development in dollars');
  const utility = [U('2026-11-10', 'decisive', 10, 59), U('2026-11-10', 'discarded', 4, 25, 'fixture_changed'), U('2026-11-10', 'discarded', 3, 15, 'fixture_off_main'), U('2026-11-10', 'stranded', 1, 1, 'subject_changed')];
  const d = doc({ generated_at: '2026-11-12T17:00:00Z', skills: [{ name: 'a', run_utility: utility }], spend: { generated_at: '2026-11-12T01:00:00Z', weeks, rates: RATES } });
  const t = flat(renderRoute(d, { name: 'spend', id: null }, {}));
  ok(t.includes('this week from Nov 9, 2026, 12:00 PM ET, last week from Nov 2, 2026, 12:00 PM ET'), 'week starts in ET, in a note: ' + t.slice(0, 600));
  ok(t.includes('This week the loop has used \u2248214.0 points of the weekly allowance. Last week eval runs used \u22481800.0 points; scheduled tasks are not counted yet.'), t.slice(0, 600));
  eq(spendAnswer(d, Date.parse(d.generated_at)), 'This week the loop has used \u2248214.0 points of the weekly allowance. Last week eval runs used \u22481800.0 points; scheduled tasks are not counted yet.');
  // The week's own estimated points (180 eval, 34 scheduled), never its dollars at a rate; the API credit apart, in dollars.
  ok(t.includes('\u2248180.0 points') && t.includes('\u224834.0 points') && t.includes('\u2248214.0 points') && t.includes('$14.41'), 'this week\'s parts and allowance total');
  ok(t.includes('this week \u224834.0 points, last week \u2248400.0 points'), 'development ($340 and $4,000 at $10 a point) apart');
  ok(!t.includes('$90.00') && !t.includes('$340.00') && !t.includes('$444.41'), 'no allowance dollars and no total across the two kinds of money');
  ok(t.includes('No use: 8 of 18 eval runs, \u224882.0 points of \u2248200.0 points.'), t.slice(0, 2500));
  ok(t.includes('eval changed 4 (\u224850.0 points), eval no longer scheduled 3 (\u224830.0 points)'), 'the largest reasons first: ' + t);
  eq(t.split('hover for the rate').length - 1, 1, 'the approximation is explained once');
  const old = flat(renderRoute(doc({ spend: { generated_at: '2026-11-12T01:00:00Z', weeks: weeks.map((w) => ({ week: w.week, eval_runs: 1, plan_meter_points: 1, api_usd: 1, thread_spend_usd: 1 })) } }), { name: 'spend', id: null }, {}));
  ok(old.includes('Mon Nov 9') && !old.includes('No use:'), 'data without points or a ledger still renders, with no total or share');
  eq(spendWeeks(doc({ spend: { weeks: [{ week: '2026-11-09', api_usd: 1, thread_spend_usd: 1 }] } }))[0].evals, null, 'a missing part is no value');
  // The current week, before the daily refresh has reached it: the eval parts are the ingest's, the rest null.
  const current = flat(renderRoute(doc({ generated_at: '2026-11-12T17:00:00Z', spend: { generated_at: '2026-11-12T01:00:00Z', weeks: [{ week: '2026-11-09', eval_runs: 2, plan_meter_points: null, api_usd: 0, thread_spend_usd: null, run_usd: 5, scheduled_usd: null, run_points: 12, scheduled_points: null, plan: null }], rates: RATES } }), { name: 'spend', id: null }, {}));
  ok(current.includes('\u224812.0 points') && current.includes(STRINGS.noValue), 'a week with null scheduled and development parts renders: ' + current.slice(0, 600));
  ok(current.includes('counts whole in the week it started') && current.includes('a week it has not reached yet shows no value'), 'the note says where each figure comes from');
  // Old data does not call an old week this one: the label follows the data's own time.
  const stale = flat(renderRoute(doc({ generated_at: '2026-11-25T17:00:00Z', spend: { weeks } }), { name: 'spend', id: null }, {}));
  ok(!/this week (the|from)/i.test(stale) && !/last week/i.test(stale) && stale.includes('In the week of Mon Nov 9') && stale.includes('Mon Nov 9 from Nov 9, 2026, 12:00 PM ET'), stale.slice(0, 500));
  const prior = flat(renderRoute(doc({ generated_at: '2026-11-17T12:00:00Z', spend: { weeks } }), { name: 'spend', id: null }, {}));
  ok(prior.includes('last week from Nov 9, 2026, 12:00 PM ET') && !prior.includes('This week the loop'), 'the day before the new week starts: still last week');
});
await test('golden: every spend week from the first cost week on starts where the hard-coded 17:00 UTC put it', () => {
  for (let week = Date.parse('2026-10-19T00:00:00Z'); week <= Date.parse('2027-06-28T00:00:00Z'); week += 7 * 86400000) {
    const label = new Date(week).toISOString().slice(0, 10);
    eq(weekFrom(label, doc({})), Date.parse(label + 'T17:00:00Z'), label);
  }
  ok(Number.isNaN(weekFrom('2026-11-09', doc({ calendar: { anchor: 5 } }))), 'an anchor that is not a time names no boundary');
});
await test('spend week starts come from the data document\'s calendar, not a hard-coded hour', () => {
  const weeks = [{ week: '2026-11-09', eval_runs: 3, api_usd: 1, thread_spend_usd: 1, run_usd: 1, run_points: 1 }];
  const text = (d) => flat(renderRoute(d, { name: 'spend', id: null }, {})).replace(/\s+/g, ' ');
  const base = { generated_at: '2026-11-12T17:00:00Z', spend: { generated_at: '2026-11-12T01:00:00Z', weeks, rates: RATES } };
  ok(text(doc(base)).includes('this week from Nov 9, 2026, 12:00 PM ET'), 'the committed 17:00 UTC anchor is noon ET in November');
  const moved = doc(Object.assign({}, base, { calendar: Object.assign({}, CALENDAR, { anchor: '2026-10-26T20:30:00Z' }) }));
  ok(text(moved).includes('this week from Nov 9, 2026, 3:30 PM ET'), 'a calendar at 20:30 UTC moves the boundary: ' + text(moved).slice(0, 500));
  const without = Object.assign(doc(base), { calendar: undefined });
  ok(text(without).includes('from unknown'), 'a document with no calendar names no boundary');
  ok(!text(without).includes('this week from'), 'and does not call a week this one');
});
await test('recommendation 19: every route of the old six groups still opens a page, and each group leads with one question', () => {
  for (const hash of ['#/loop', '#/impact', '#/ops', '#/removed', '#loop', '#impact', '#overview', '#costbenefit', '#evals', '#cleanup', '#decisions', '#console', '#/hooks', '#/skills/x', '#/method']) {
    const r = parsePrivate(hash, '');
    ok(textOf(renderPrivate(doc(), r, { ext: makeExt(fakeDash({})) })).length > 0, hash + ' renders');
    const pub = parseRoute(hash, '');
    ok(textOf(renderRoute(doc(), pub, {})).length > 0, hash + ' renders on the public page');
  }
  eq(ROUTE_GROUPS.results.join(','), 'hooks,skills,guidance,models');
  ok(!Object.values(ROUTE_GROUPS).some((g) => g.includes('removed')), 'Removed is no route');
  eq(textOf(renderRoute(doc(), { name: 'hooks', id: null }, {})).includes('Removed'), false, 'no Removed sub-tab');
  const tabs = findAll(renderRoute(doc(), { name: 'hooks', id: null }, {}), (n) => n.tag === 'a' && /^sub-/.test(n.attrs.id || '')).map((n) => n.attrs.id);
  eq(tabs.join(','), 'sub-hooks,sub-skills,sub-guidance,sub-models');
});

await test('the routine line counts every row of the routine table: healthy, not run yet and needing a look add up', () => {
  const dash = fakeDash({ routines: okData([routine('A', 'OK'), routine('B', 'Not run yet'), routine('C', 'Late')]), eval_allowance: SNAP_OK(), budget: BUDGET });
  const node = needsPage(dash);
  ok(flat(node).includes('1 of 2 scheduled tasks healthy; 1 late, failing or to check; 1 not run yet, so on time does not apply.'), flat(node));
  const facts = findAll(node, (n) => n.tag === 'dd' && textOf(n).includes('scheduled tasks healthy'))[0];
  eq(findAll(facts, (n) => n.tag === 'p').map((n) => textOf(n).replace(/\s+/g, ' ').trim()).join('|'), 'Not run yet B|Late C', 'each one not healthy is listed under the count');
  ok(!flat(needsPage(needsDash())).includes('not run yet'), 'no clause when none');
});

// ---- Batch E: US Eastern everywhere, phone tables, keyboard (UX review recs 10, 11, 12, 20) ----

/* Every .js under src/, as [relative path, source]. */
function sourceFiles() {
  const out = [];
  (function scan(d) {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) scan(p); else if (p.endsWith('.js')) out.push([path.relative(path.join(EXPLORER, 'src'), p).split(path.sep).join('/'), fs.readFileSync(p, 'utf8')]);
    }
  })(path.join(EXPLORER, 'src'));
  return out;
}
const DATE_METHODS = new Set(['toISOString', 'toUTCString', 'toGMTString', 'toDateString', 'toTimeString', 'toLocaleDateString', 'toLocaleTimeString',
  'toJSON', 'getUTCFullYear', 'getUTCMonth', 'getUTCDate', 'getUTCDay', 'getUTCHours', 'getUTCMinutes', 'getFullYear', 'getMonth', 'getDate', 'getDay', 'getHours', 'getMinutes', 'getTimezoneOffset']);
const DAY_FIELDS = new Set(['date', 'week', 'day', 'since', 'created', 'from', 'to', 'when', 'at', 'decided', 'opened', 'first', 'last']);
const isDayField = (name) => DAY_FIELDS.has(name) || /_at$/.test(name);
const isNewDate = (n) => !!n && n.type === 'NewExpression' && n.callee.type === 'Identifier' && n.callee.name === 'Date';
/* What in a source file formats a date or time on its own. Parses the file;
   returns one "line: what" per finding. `utcKey` is the one property that may
   hold the word UTC (the footnote). */
function etViolations(source, utcKeys) {
  const found = [];
  const ast = acorn.parse(source, { ecmaVersion: 'latest', sourceType: 'module', locations: true });
  (function walk(n, key) {
    if (!n || typeof n.type !== 'string') return;
    const at = n.loc.start.line;
    if (n.type === 'MemberExpression' && !n.computed && DATE_METHODS.has(n.property.name)) found.push(at + ': .' + n.property.name);
    if ((n.type === 'NewExpression' || n.type === 'CallExpression') && n.callee.type === 'MemberExpression' && n.callee.property.name === 'DateTimeFormat') found.push(at + ': Intl.DateTimeFormat');
    // new Date(x).toLocaleString(...), r.created_at.toLocaleString(...)
    if (n.type === 'CallExpression' && n.callee.type === 'MemberExpression' && n.callee.property.name === 'toLocaleString'
      && (isNewDate(n.callee.object) || (n.callee.object.type === 'MemberExpression' && isDayField(n.callee.object.property.name)))) found.push(at + ': toLocaleString on a date');
    if (n.type === 'CallExpression' && n.callee.type === 'Identifier' && n.callee.name === 'String' && isNewDate(n.arguments[0])) found.push(at + ': String(new Date())');
    // d.date.slice(5), r.created.substring(0, 10): a date cut apart by hand
    if (n.type === 'CallExpression' && n.callee.type === 'MemberExpression' && ['slice', 'substring', 'substr'].includes(n.callee.property.name)
      && n.callee.object.type === 'MemberExpression' && isDayField(n.callee.object.property.name)) found.push(at + ': ' + n.callee.object.property.name + '.' + n.callee.property.name + '()');
    if (n.type === 'Literal' && typeof n.value === 'string' && /\bUTC\b/.test(n.value) && ![].concat(utcKeys || []).includes(key)) found.push(at + ': the word UTC in a string');
    if (n.type === 'TemplateElement' && /\bUTC\b/.test(n.value.cooked)) found.push(at + ': the word UTC in a template');
    for (const [k, v] of Object.entries(n)) {
      if (k === 'type' || k === 'loc') continue;
      const next = n.type === 'Property' && k === 'value' && n.key ? (n.key.name || n.key.value) : key;
      if (Array.isArray(v)) v.forEach((c) => walk(c, next)); else if (v && typeof v === 'object') walk(v, next);
    }
  })(ast, null);
  return found;
}

await test('E10: only core/format.js formats a date or time, and only one string says UTC', () => {
  const bad = [];
  for (const [file, src] of sourceFiles()) {
    if (file === 'core/format.js' || file === 'core/zone.js') continue;
    for (const f of etViolations(src, file === 'core/strings.js' ? ['utcNote', 'utcNoteSpend'] : null)) bad.push(file + ':' + f);
  }
  eq(bad.join('\n'), '', 'format dates with core/format.js (fmtDay, fmtDateTime, fmtDayKey, fmtWeekStart, fmtResetLabel)');
});
await test('E10 guard: it fails on the shapes the review found', () => {
  const flags = (code) => etViolations(code, null).length;
  eq(flags("const k = new Date(t).toISOString().slice(0, 10);"), 1);
  eq(flags("const s = new Date(t).toUTCString();"), 1);
  eq(flags("const s = new Intl.DateTimeFormat('en-US', { timeZone: 'UTC' }).format(d);"), 2);
  eq(flags("const s = d.date.slice(5);"), 1);
  eq(flags("const s = 'Runs per day (UTC)';"), 1);
  eq(flags("const s = `week of ${x} UTC`;"), 1);
  eq(flags("const o = { utcNote: 'Days are counted in UTC' };"), 1, 'with no allowed key');
  eq(etViolations("const o = { utcNote: 'Days are counted in UTC' };", 'utcNote').length, 0);
  eq(flags("const s = r.created_at.slice(0, 10);"), 1, 'a _at field cut by hand');
  eq(flags("const s = p.merged_at.substring(5);"), 1);
  eq(flags("const s = Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York' }).format(d);"), 1, 'called without new');
  eq(flags("const s = new Date(t).toLocaleString('en-US', { timeZone: 'America/New_York' });"), 1);
  eq(flags("const s = r.updated_at.toLocaleString();"), 1);
  eq(flags("const s = n.toLocaleString('en-US');"), 0, 'a number may use toLocaleString');
  eq(flags("const s = d.toJSON();"), 1);
  eq(flags("const s = String(new Date(t));"), 1);
  eq(flags("const s = fmtDay(parseTime(x), refMs) + fmtDayKey(w);"), 0, 'the shared formatters are fine');
});

const ET_DOC = () => Object.assign(CDOC(), {
  generated_at: '2026-11-12T16:00:00Z',
  hooks: { window: { from: '2026-09-21', to: '2026-11-12', weeks: 8 }, cloud_from: '2026-11-02',
    totals: { local: [{ week: '2026-11-09', invocations: 5, blocked: 1 }, { week: '2026-11-02', invocations: 9, blocked: 2 }], ci: [{ week: '2026-11-09', invocations: 7, blocked: 3 }], cloud: [{ week: '2026-11-09', invocations: 2, blocked: 0 }] },
    checks: [{ name: 'c1', where: 'fleet', window_totals: { invocations: 14, blocked: 3 }, verdict: 'earning', verdict_reason: 'it blocked',
      use: [{ week: '2026-11-09', surface: 'local', repo: 'o/r', invocations: 5, blocked: 1 }, { week: '2026-11-02', surface: 'local', repo: 'o/r', invocations: 9, blocked: 2 }] }] },
  spend: { generated_at: '2026-11-12T01:00:00Z', weeks: [{ week: '2026-11-09', eval_runs: 3, plan_meter_points: 1, api_usd: 1, thread_spend_usd: 2, run_usd: 3, cost_per_verdict: 1 }, { week: '2026-11-02', eval_runs: 5, plan_meter_points: 2, api_usd: 2, thread_spend_usd: 4, run_usd: 6, cost_per_verdict: null }],
    total: { since: '2026-10-19', usd: 18, run_usd: 9, thread_spend_usd: 6, api_usd: 3, verdicts: 2, cost_per_verdict: 9 } },
  removed_skills: [{ date: '2026-09-28', name: 'old-skill', reverse_url: 'https://github.com/o/r/pull/1' }],
  agent_made: amDoc().agent_made,
  activity: { fetched_at: '2026-11-12T15:00:00Z', since: '2026-11-05T15:00:00Z', repos: ['o/r'], pulls: [], issues: [], runs: manyRuns(80) } });
function manyRuns(n) {
  return Array.from({ length: n }, (_, i) => ({ repo: 'o/r', run_id: i + 1, workflow: i % 2 ? 'Nightly sweep' : 'CI', title: i % 2 ? 'scheduled — 47 8 * * *' : 'CI', event: i % 2 ? 'schedule' : 'push',
    state: 'completed', conclusion: i % 9 === 0 ? 'failure' : 'success', created_at: '2026-11-1' + (i % 2) + 'T1' + (i % 10) + ':00:00Z', updated_at: '2026-11-12T12:00:00Z', url: 'https://github.com/o/r/actions/runs/' + (i + 1) }));
}
const ET_ROUTES = [['summary', null], ['changes', null], ['hooks', null], ['hooks', 'c1'], ['skills', null], ['skills', 'a'], ['guidance', null], ['models', null], ['spend', null], ['activity', null]];
await test('hard check counts say how many runs of automated jobs they leave out', () => {
  const said = 'Jobs that push on a timer are left out: 1,234 runs.';
  const doc = ET_DOC();
  for (const id of [null, 'c1']) ok(!textOf(renderRoute(doc, { name: 'hooks', id }, {})).includes('left out'), 'nothing left out, nothing said');
  doc.hooks.left_out = said;
  for (const id of [null, 'c1']) ok(textOf(renderRoute(doc, { name: 'hooks', id }, {})).includes(said), String(id));
});
await test('C4 guard: no page prints a "from the results document" line with the single document time', () => {
  for (const [name, id] of ET_ROUTES) {
    const lines = findAll(renderRoute(ET_DOC(), { name, id }, {}), (n) => n.tag === 'p' && textOf(n).includes('From the results document'));
    eq(lines.length, 0, name + ': use timesLine(doc, keys)');
  }
});
await test('E10: no route shows an ISO date, and a route says UTC at most once, in the footnote', () => {
  for (const [name, id] of ET_ROUTES) {
    const t = textOf(renderRoute(ET_DOC(), { name, id }, {})).replace(/\s+/g, ' ');
    eq((t.match(/\b\d{4}-\d{2}-\d{2}\b/g) || []).join(','), '', name + ' shows an ISO date');
    const utc = (t.match(/\bUTC\b/g) || []).length;
    ok(utc <= 1, name + ' says UTC ' + utc + ' times');
    eq(utc, usesUtcDays({ name, id }) ? 1 : 0, name + ' footnote');
  }
  const spend = textOf(renderRoute(ET_DOC(), { name: 'spend', id: null }, {})).replace(/\s+/g, ' ');
  ok(spend.includes('Mon Nov 9') && spend.includes('Since Oct 19'), spend);
  ok(textOf(renderRoute(ET_DOC(), { name: 'changes', id: 'removed' }, {})).includes('Sep 28'), 'a removal date is a day, not ISO');
});
await test('E10: the private build shows no UTC and no cron expression either', () => {
  const dash = fakeDash({ routines: okData([{ name: 'R1', what: 'does', schedule: 'Daily 06:53 UTC, GitHub Actions (1:53 AM ET)', last_run: '2026-11-12T10:00:00Z', health: 'OK', link: null },
    { name: 'R2', what: 'does', schedule: 'Every 6 hours (UTC hours 0, 6, 12 and 18: 7 AM, 1 PM, 7 PM and 1 AM ET), fired by x', last_run: null, health: 'OK', link: null }]),
  run_stream: okData([{ key: 'k1', at: '2026-11-12T10:00:00Z', kind: 'workflow', source: 's', name: 'Nightly', title: 'scheduled — 47 8 * * *', state: 'Failed', duration_s: 5, link: 'https://github.com/o/r/actions/runs/1' }]),
  usage_rows: okData([{ kind: 'skill', name: 'a', repo: 'o/r', week: '2026-11-09', surface: 'local', invocations: 2, sessions: 1, blocked: 0, overridden: 0 }]),
  cost_benefit_weeks: okData([{ week: '2026-11-09', run_count: 1, run_points_est: 1, api_usd: 1, dev_usd: 1, dev_points: 1, changes: 1, real_work_reach: 1, owner_messages: 1 }]) });
  for (const name of ['activity', 'private', 'needs']) {
    const t = textOf(renderPrivate(ET_DOC(), { name, id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) })).replace(/\s+/g, ' ');
    eq((t.match(/\bUTC\b/g) || []).length, name === 'private' ? 1 : 0, name);
    ok(!/\d+ \d+ \* \* \*/.test(t), name + ' prints a cron expression');
    eq((t.match(/\b\d{4}-\d{2}-\d{2}\b/g) || []).join(','), '', name + ' shows an ISO date');
  }
  eq(etSchedule('Daily 06:53 UTC, GitHub Actions (1:53 AM ET)'), 'Daily 1:53 AM ET, GitHub Actions');
  eq(etSchedule('Full plan Tuesdays 07:00 UTC (2:00 AM ET), plus a re-plan'), 'Full plan Tuesdays 2:00 AM ET, plus a re-plan');
  eq(etSchedule('Every 6 hours (UTC hours 0, 6, 12 and 18: 7 AM, 1 PM, 7 PM and 1 AM ET), fired by x'), 'Every 6 hours (7 AM, 1 PM, 7 PM and 1 AM ET), fired by x');
  eq(etSchedule('Daily, 4:00 AM ET'), 'Daily, 4:00 AM ET');
});
await test('the private use tables count sessions for a skill, not one session\'s many calls (#1491)', () => {
  const row = (o) => ({ repo: 'o/r', week: '2026-11-09', surface: 'local', blocked: null, overridden: null, ...o });
  const dash = fakeDash({ usage_rows: okData([row({ kind: 'skill', name: 'fan-out', invocations: 777, sessions: 2 }),
    row({ kind: 'skill-surface', name: 'cli', invocations: 3, sessions: 888 })]) });
  const uses = ['private', 'activity', 'needs'].map((name) => textOf(renderPrivate(ET_DOC(), { name, id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) }))).join(' ');
  ok(uses.includes('fan-out') && !uses.includes('777'), 'a skill row shows its sessions');
  eq((uses.match(/888/g) || []).length, 1, 'a surface row\'s every session stays in the Sessions column only');
});
await test('E10: the shared formatters give Eastern days, week labels and reset times', () => {
  eq(fmtDayKey('2026-11-12', NaN), 'Nov 12');
  eq(fmtDayKey('2025-12-30', Date.parse('2026-11-12T00:00:00Z')), 'Dec 30, 2025');
  // In January the last weeks are in another year but need no year to be
  // told apart, and a year on each label made the charts' labels overlap.
  const newYear = Date.parse('2027-01-01T03:00:00Z');
  eq(fmtDayKey('2026-12-21', newYear), 'Dec 21');
  eq(fmtWeekStart('2026-11-09', newYear), 'Mon Nov 9');
  eq(fmtDayKey('2026-06-01', newYear), 'Jun 1, 2026', 'over half a year away');
  eq(fmtDayKey('2026-01-05', Date.parse('2026-11-12T00:00:00Z')), 'Jan 5', 'the same year needs none');
  eq(fmtDayKey('2027-01-03', Date.parse('2026-12-20T00:00:00Z')), 'Jan 3, 2027', 'a day ahead keeps its year');
  const jan = Object.assign(ET_DOC(), { generated_at: '2027-01-01T03:00:00Z' });
  const labels = ['hooks', 'spend', 'summary'].flatMap((name) => findAll(renderRoute(jan, { name, id: name === 'hooks' ? 'c1' : null }, {}), (n) => n.tag === 'text' || n.attrs.class === 'wd').map(textOf));
  ok(labels.some((t) => /^(Oct|Nov|Dec) \d+$/.test(t.trim())), 'the charts name their weeks: ' + labels.join('|'));
  eq(labels.filter((t) => t.includes(', 2026')).join('|'), '', 'a chart label with a year');
  eq(fmtWeekStart('2026-11-09'), 'Mon Nov 9');
  eq(fmtDayKey('nonsense'), 'unknown');
  eq(weekKeyOf(Date.parse('2026-11-12T16:00:00Z')), '2026-11-09');
  eq(weekKeyOf(Date.parse('2026-11-09T00:00:00Z')), '2026-11-09');
  eq(weekKeyOf(Date.parse('2026-11-08T23:59:00Z')), '2026-11-02');
  eq(dayKeysBetween('2026-11-05', '2026-11-08').join(','), '2026-11-05,2026-11-06,2026-11-07,2026-11-08');
  eq(fmtResetLabel(Date.parse('2026-11-09T17:00:00Z')), 'Monday noon ET');
  eq(fmtResetLabel(Date.parse('2026-07-06T17:00:00Z')), 'Monday 1:00 PM ET');
});

// Recommendation 11: Activity log, problems first, one Run column.
await test('E11: the Activity log opens on problems only, one Run column, no cron expression, capped at 12', () => {
  const node = renderRoute(ET_DOC(), { name: 'activity', id: null }, {});
  const sec = findAll(node, (n) => n.tag === 'section' && textOf(n).includes(STRINGS.opsRuns))[0];
  ok(sec.attrs.class.split(' ').includes('problems-only'), 'the panel starts in problems-only mode');
  const box = findAll(sec, (n) => n.tag === 'input' && n.attrs.type === 'checkbox')[0];
  ok(box.attrs.checked === true, 'the switch starts on');
  eq(headsOf(rowsOfTable(sec)).join(','), 'Workflow run,State,When');
  const text = textOf(sec);
  ok(!/\d+ \d+ \* \* \*/.test(text), 'no cron expression');
  ok(text.includes('Nightly sweep'), 'a scheduled run takes its workflow name');
  ok(textOf(findAll(rowsOfTable(sec), (n) => n.tag === 'td')[0]).includes('r'), 'the repo sits under the run name');
  const quiet = ET_DOC();
  quiet.activity.runs = manyRuns(3).map((r) => Object.assign(r, { conclusion: 'success' }));
  const calm = findAll(renderRoute(quiet, { name: 'activity', id: null }, {}), (n) => n.tag === 'section' && textOf(n).includes(STRINGS.opsRuns))[0];
  ok(textOf(calm).includes('No problems in 3 runs.') && findAll(calm, (n) => n.tag === 'input').length === 0, 'no problems: a line, no switch');
  ok(findAll(calm, (n) => n.tag === 'details' && textOf(n).includes('All runs (3)')).length === 1, 'every run is in a fold');
});
await test('E11: an expected cancellation says why and is no problem; an unexplained one stays one', () => {
  const d = ET_DOC();
  const why = ['replaced', 'refused', null];
  d.activity.runs = manyRuns(3).map((r, i) => Object.assign(r, { conclusion: 'cancelled', cancel_reason: why[i], created_at: '2026-11-11T1' + i + ':00:00Z' }));
  delete d.activity.runs[2].cancel_reason; // a document from before the field
  const sec = findAll(renderRoute(d, { name: 'activity', id: null }, {}), (n) => n.tag === 'section' && textOf(n).includes(STRINGS.opsRuns))[0];
  const trs = findAll(rowsOfTable(sec), (n) => n.tag === 'tr' && n.children[0].tag === 'td');
  eq(trs.map((r) => 'data-ok' in r.attrs).join(','), 'false,true,true', 'newest first');
  const pills = trs.map((r) => findAll(r, (n) => n.tag === 'span' && /^st /.test(n.attrs.class || ''))[0]);
  eq(pills.map((p) => p.attrs.class.trim() + '|' + textOf(p).trim()).join(';'), 'st bad|cancelled;st|' + STRINGS.cancelReasons.refused + ';st|' + STRINGS.cancelReasons.replaced);
});
await test('E11: a long runs table shows the first 12 counted rows and a Show all button', () => {
  const d = ET_DOC();
  d.activity.runs = manyRuns(300).map((r, i) => Object.assign(r, { conclusion: i % 2 ? 'failure' : 'success' }));
  const sec = findAll(renderRoute(d, { name: 'activity', id: null }, {}), (n) => n.tag === 'section' && textOf(n).includes(STRINGS.opsRuns))[0];
  const trs = findAll(rowsOfTable(sec), (n) => n.tag === 'tr' && n.children[0].tag === 'td');
  eq(trs.length, 300);
  eq(trs.filter((r) => r.attrs.hidden && !('data-ok' in r.attrs)).length, 138, 'of 150 problems, 12 show and 138 are behind the button');
  const btn = findAll(sec, (n) => n.tag === 'button' && /show-all/.test(n.attrs.class || ''))[0];
  eq(textOf(btn).trim(), 'Show all 150');
  const small = findAll(renderRoute(Object.assign(ET_DOC()), { name: 'activity', id: null }, {}), (n) => n.tag === 'button' && /show-all/.test(n.attrs.class || ''));
  eq(small.length, 1, 'the button is always drawn when rows exceed the cap');
  ok(small[0].attrs.hidden === true, '... and hidden while the problems fit');
});
/* A stand-in for a rendered .tablewrap: the rows and button of a rendered table, with the few DOM calls refreshCap makes. */
function stubWrap(sec, problemsOnly) {
  const rows = findAll(rowsOfTable(sec), (n) => n.tag === 'tr' && n.children[0].tag === 'td').map((r) => ({ hidden: !!r.attrs.hidden, hasAttribute: (k) => k in r.attrs }));
  const src = findAll(sec, (n) => n.attrs && /\btablewrap\b/.test(n.attrs.class || ''))[0];
  const attrs = { 'data-cap': String(src.attrs['data-cap']) };
  const btnNode = findAll(src, (n) => n.tag === 'button' && /show-all/.test(n.attrs.class || ''))[0];
  const btn = { hidden: !!btnNode.attrs.hidden, textContent: textOf(btnNode).trim() };
  let only = problemsOnly;
  const wrap = { scrollWidth: 0, clientWidth: 0, scrollHeight: 0, clientHeight: 0, rows, btn, set only(v) { only = v; },
    getAttribute: (k) => (k in attrs ? attrs[k] : null), setAttribute: (k, v) => { attrs[k] = v; }, removeAttribute: (k) => { delete attrs[k]; },
    closest: (sel) => (sel === '.problems-only' ? (only ? {} : null) : wrap),
    querySelector: (sel) => (sel === 'tbody' ? { children: rows } : sel === 'button.show-all' ? btn : null) };
  btn.closest = () => wrap;
  return { wrap, btnNode, rows, btn };
}
await test('E11: clearing "Problems only" shows the Show all button, and it reveals every row', () => {
  const d = ET_DOC();
  d.activity.runs = manyRuns(80).map((r, i) => Object.assign(r, { conclusion: i < 9 ? 'failure' : 'success' }));
  const sec = findAll(renderRoute(d, { name: 'activity', id: null }, {}), (n) => n.tag === 'section' && textOf(n).includes(STRINGS.opsRuns))[0];
  const { wrap, btnNode, rows, btn } = stubWrap(sec, true);
  eq(rows.filter((r) => r.hidden).length, 0, 'nine problems all show');
  ok(btn.hidden, 'no button while they fit');
  wrap.only = false;
  refreshCap(wrap);
  eq(rows.filter((r) => r.hidden).length, 68, 'the switch is off: 12 of 80 show');
  ok(!btn.hidden && btn.textContent === 'Show all 80', 'the button appears: ' + btn.textContent);
  btnNode.attrs.onclick({ currentTarget: btn });
  eq(rows.filter((r) => r.hidden).length, 0, 'Show all shows every row');
  eq(btn.textContent, 'Show first 12');
  wrap.only = true;
  refreshCap(wrap);
  ok(btn.hidden, 'back to problems only, nothing to reveal');
});
await test('E11: the dashboard run console draws Show all after the switch is cleared too', () => {
  const run = (i) => ({ key: 'k' + i, at: '2026-11-12T10:00:00Z', kind: 'workflow', source: 's', name: 'N', title: 'T' + i, state: i < 9 ? 'Failed' : 'Succeeded', duration_s: 5, link: null });
  const dash = fakeDash({ run_stream: okData(Array.from({ length: 80 }, (_, i) => run(i))) });
  const sec = findAll(renderPrivate(ET_DOC(), { name: 'activity', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) }), (n) => n.tag === 'section' && textOf(n).includes('Workflow and scheduled task runs'))[0];
  const { wrap, rows, btn } = stubWrap(sec, true);
  ok(btn.hidden, 'hidden while nine problems fit');
  wrap.only = false;
  refreshCap(wrap);
  eq(rows.filter((r) => r.hidden).length, 68);
  ok(!btn.hidden, 'visible after clearing the switch');
});
await test('E11: applyCap counts only the rows the switch leaves showing', () => {
  const rows = Array.from({ length: 10 }, (_, i) => ({ hidden: false, filtered: i % 2 === 0 }));
  eq(applyCap(rows, 3, false), 5);
  eq(rows.map((r) => (r.hidden ? 'h' : '.')).join(''), '.......h.h', 'the first three counted (odd) rows show, the next two hide');
  eq(applyCap(rows, 3, true), 5);
  ok(rows.every((r) => !r.hidden), 'open shows all');
});
await test('E11: runName never returns a cron expression', () => {
  eq(runName('scheduled — 47 8 * * *', 'Nightly sweep'), 'Nightly sweep');
  eq(runName('47 8 * * *', null), STRINGS.scheduledRun);
  eq(runName('Fix the thing', 'CI'), 'Fix the thing');
  eq(runName('', 'CI'), 'CI');
  ok(hasCron('scheduled — 47 8 * * *') && !hasCron('PR #4743 — tools: sync ACSI Explorer to e805c6e'), 'cron detection');
});
await test('E11: the dashboard runs table has one Run column, starts on problems and the threads list leads with the ones not done', () => {
  const dash = fakeDash({ run_stream: okData([{ key: 'k1', at: '2026-11-12T10:00:00Z', kind: 'workflow', source: 's', name: 'Nightly', title: 'scheduled — 47 8 * * *', state: 'Failed', duration_s: 5, link: 'https://github.com/o/r/actions/runs/1' }]),
    threads: okData([{ title: 'Doing', state: 'Working', last_active: '2026-11-12T10:00:00Z', link: null }, { title: 'Finished', state: 'Done', last_active: '2026-11-12T09:00:00Z', link: null }]) });
  const node = renderPrivate(ET_DOC(), { name: 'activity', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) });
  const runs = findAll(node, (n) => n.tag === 'section' && textOf(n).includes('Workflow and scheduled task runs'))[0];
  eq(headsOf(rowsOfTable(runs)).join(','), 'Run,State,When,Took');
  ok(runs.attrs.class.includes('problems-only'), 'problems first');
  eq(flat(findAll(rowsOfTable(runs), (n) => n.tag === 'td')[0]).trim(), 'Nightly s', 'the run name, with where it ran under it');
  const th = findAll(node, (n) => n.tag === 'section' && textOf(n).includes('Project threads'))[0];
  const first = rowsOfTable(th, 0);
  ok(textOf(first).includes('Doing') && !textOf(first).includes('Finished'), 'open threads first');
  const fold = findAll(th, (n) => n.tag === 'details')[0];
  ok(textOf(fold).includes('Done (1)') && textOf(fold).includes('Finished'), 'done threads folded');
});

// Recommendation 12: phone tables.
const allTables = (node) => findAll(node, (n) => n.tag === 'table');
function renderEverything() {
  const dash = fakeDash({ routines: okData([routine('A', 'OK'), routine('B', 'Late')]), run_stream: okData([{ key: 'k1', at: '2026-11-12T10:00:00Z', kind: 'workflow', source: 's', name: 'N', title: 'T', state: 'Failed', duration_s: 5, link: null }]),
    threads: okData([{ title: 'Doing', state: 'Working', last_active: '2026-11-12T10:00:00Z', link: null }]), eval_allowance: SNAP_OK(), budget: BUDGET,
    waiting: okData([{ id: 'w', item: 'Do it', why: 'because', where: 'here', since: '2026-11-11T10:00:00Z' }]),
    half_built_issues: okData([{ key: 'k', state: 'open', kind: 'broken', severity: 'low', title: 'T', url: null }]),
    open_prs: okData(manyPulls(2)), merged_prs: okData(manyPulls(2)), open_issues: okData(manyIssues(2)),
    eval_ingests: okData([{ run_id: 'r1', ingested_at: '2026-11-12T10:00:00Z', url: null }]),
    usage_rows: okData([{ kind: 'skill', name: 'a', repo: 'o/r', week: '2026-11-09', surface: 'local', invocations: 2, sessions: 1, blocked: 0, overridden: 0 }]),
    usage_sources: okData([{ file: 'f', surface: 's', scope: 'c', from: '2026-11-01T00:00:00Z', to: '2026-11-12T00:00:00Z', scanned: 1, generated_at: '2026-11-12T00:00:00Z' }]),
    cost_benefit_summary: okData([{ key: 'k', label: 'M', value: 1, target: null, status: null, note: '' }]) });
  const full = () => { const d = ET_DOC(); d.activity.pulls = manyPulls(2); d.activity.issues = manyIssues(2); return d; };
  const out = [];
  for (const [name, id] of ET_ROUTES) out.push(renderRoute(full(), { name, id }, {}));
  for (const name of ['needs', 'activity', 'private', 'setup']) out.push(renderPrivate(full(), { name, id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) }));
  return out;
}
await test('E12: every cell of every rendered table carries the data-label of its column heading', () => {
  let tables = 0, cells = 0;
  for (const node of renderEverything()) for (const t of allTables(node)) {
    const heads = headsOf(t);
    tables += 1;
    for (const tr of findAll(t, (n) => n.tag === 'tr' && n.children.length && n.children[0].tag === 'td')) {
      eq(tr.children.length, heads.length, 'cells per row');
      tr.children.forEach((td, i) => { cells += 1; eq(td.attrs['data-label'], heads[i], 'data-label of column ' + i + ' of ' + heads.join('|')); });
    }
  }
  ok(tables >= 20 && cells >= 100, 'the check saw real tables: ' + tables + ' tables, ' + cells + ' cells');
});
await test('E12: tables with more than three columns stack on a phone, and the run table has three, so it does not', () => {
  let stacked = 0;
  for (const node of renderEverything()) for (const t of allTables(node)) {
    const n = headsOf(t).length;
    const cls = (t.attrs.class || '').split(' ');
    if (n > 3) { ok(cls.includes('stack'), 'a ' + n + '-column table stacks: ' + headsOf(t).join('|')); stacked += 1; }
    // A short table stacks only when it asks to (a list, or the trending table).
    else if (cls.includes('stack')) ok(cls.includes('list') || cls.includes('trending-table'), 'a short table stacks unasked: ' + headsOf(t).join('|'));
  }
  ok(stacked >= 8, 'saw stacked tables: ' + stacked);
  const runs = runsTable([{ fired_at: '2026-11-10T10:00:00Z', fixture: 'f', model: 'claude-sonnet-4-5', with_share: 1, without_share: 0, judge: 'not run', cost_usd: 1 }], NaN);
  eq(headsOf(findAll(runs, (n) => n.tag === 'table')[0]).join('|'), [STRINGS.colFixture, STRINGS.colWithWithout, STRINGS.colJudge].join('|'), 'three columns, side by side on a phone');
  ok(!(findAll(runs, (n) => n.tag === 'table')[0].attrs.class || '').includes('stack'), 'run table does not stack');
});
await test('E12: under 620px the CSS stacks rows, prints the column label beside the value and drops the nested vertical scroll', () => {
  const css = fs.readFileSync(path.join(EXPLORER, 'template', 'base.css'), 'utf8');
  const start = css.indexOf('@media (max-width: 620px) {');
  ok(start >= 0, 'a phone block');
  const block = css.slice(start, css.indexOf('\n}\n', start));
  ok(/\.tablewrap\.tall \{ max-height: none; overflow-y: visible; \}/.test(block), 'no inner vertical scroll');
  ok(/table\.stack tr[^{]*\{[^}]*display: block/.test(block), 'rows are blocks');
  ok(/td\[data-label\][^{]*::before \{ content: attr\(data-label\)/.test(block), 'the label comes from data-label');
});

// Recommendation 20: keyboard and focus.
await test('E20: every sortable heading is a tab stop that sorts on Enter and Space, and ignores other keys', () => {
  const t = rowsOfTable(renderRoute(ET_DOC(), { name: 'spend', id: null }, {}), 0);
  const ths = findAll(t, (n) => n.tag === 'th');
  ok(ths.length >= 2, 'headings');
  for (const th of ths) {
    eq(th.attrs.tabindex, 0, 'tabindex');
    eq(typeof th.attrs.onkeydown, 'function'); eq(typeof th.attrs.onclick, 'function');
    ok(th.attrs['aria-sort'] === 'none', 'aria-sort');
  }
  for (const [key, sorts] of [['Enter', true], [' ', true], ['a', false], ['Tab', false]]) {
    const log = { prevented: 0, sorted: 0 };
    const tbody = { children: [], appendChild() {} };
    const tableEl = { querySelector: () => tbody, querySelectorAll: () => [th], closest: () => null };
    const th = { getAttribute: () => 'none', setAttribute: (k) => { if (k === 'aria-sort') log.sorted += 1; }, closest: () => tableEl };
    ths[0].attrs.onkeydown({ type: 'keydown', key, currentTarget: th, preventDefault() { log.prevented += 1; } });
    eq(log.sorted > 0, sorts, 'key ' + JSON.stringify(key));
    eq(log.prevented, sorts ? 1 : 0, 'preventDefault for ' + JSON.stringify(key));
  }
});
await test('E20: a scrolling table is a focusable, labeled region named by its panel, with a Skip table button when long', () => {
  for (const node of renderEverything()) for (const w of findAll(node, (n) => n.attrs && /\btablewrap\b/.test(n.attrs.class || ''))) {
    ok(w.attrs.role === undefined && w.attrs.tabindex === undefined, 'a wrapper is a region only once the page finds it scrolls');
    ok(typeof w.attrs['data-region'] === 'string' && w.attrs['data-region'].trim().length > 0, 'a region label');
    const trs = findAll(w, (n) => n.tag === 'tr' && n.children[0] && n.children[0].tag === 'td');
    const visible = trs.filter((r) => !r.attrs.hidden && !('data-ok' in r.attrs)).length;
    const skip = findAll(w, (n) => n.tag === 'button' && n.attrs.class === 'skip-table');
    eq(skip.length, visible > SKIP_OVER ? 1 : 0, 'skip button for ' + visible + ' visible rows');
    eq(findAll(w, (n) => n.attrs && n.attrs.class === 'table-end').length, visible > SKIP_OVER ? 1 : 0, 'skip target');
  }
  const sec = findAll(renderRoute(ET_DOC(), { name: 'activity', id: null }, {}), (n) => n.tag === 'section' && textOf(n).includes(STRINGS.opsRuns))[0];
  eq(findAll(sec, (n) => n.attrs && n.attrs['data-region'])[0].attrs['data-region'], STRINGS.opsRuns, 'the region is named for the heading above it');
});
await test('E20: a table wrapper becomes a labeled, focusable region only while it scrolls', () => {
  const log = {};
  const label = 'Pull requests';
  const wrap = { scrollWidth: 800, clientWidth: 400, scrollHeight: 100, clientHeight: 100, getAttribute: (k) => (k === 'data-region' ? label : null),
    setAttribute: (k, v) => { log[k] = v; }, removeAttribute: (k) => { delete log[k]; } };
  markScroller(wrap);
  eq(JSON.stringify(log), JSON.stringify({ role: 'region', tabindex: '0', 'aria-label': label }));
  wrap.scrollWidth = 400;
  markScroller(wrap);
  eq(JSON.stringify(log), '{}', 'a table that fits is no tab stop');
  wrap.scrollHeight = 600;
  markScroller(wrap);
  eq(log.role, 'region', 'a tall table that scrolls vertically is one too');
});
await test('E20: Skip table lands on Show all when it is showing, else on the next heading, else on the table end', () => {
  const heading = { tagName: 'H2', hasAttribute: () => false };
  const after = { tagName: 'SECTION', querySelector: () => heading, nextElementSibling: null };
  const section = { nextElementSibling: after, parentElement: null };
  const btn = { hidden: false };
  const end = { tagName: 'SPAN' };
  const wrap = { nextElementSibling: null, parentElement: section, querySelector: (s) => (s === 'button.show-all' ? btn : s === '.table-end' ? end : null) };
  eq(skipTarget(wrap), btn);
  btn.hidden = true;
  eq(skipTarget(wrap), heading);
  eq(skipTarget({ nextElementSibling: null, parentElement: null, querySelector: (s) => (s === '.table-end' ? end : null) }), end);
  // pressing the button focuses the heading and makes it focusable first
  const set = {}; let focused = null;
  const h2 = { tagName: 'H2', hasAttribute: () => false, setAttribute: (k, v) => { set[k] = v; }, focus() { focused = this; } };
  const big = ET_DOC();
  big.activity.runs = manyRuns(300).map((r) => Object.assign(r, { conclusion: 'failure' }));
  const skip = findAll(renderRoute(big, { name: 'activity', id: null }, {}), (n) => n.tag === 'button' && n.attrs.class === 'skip-table')[0];
  skip.attrs.onclick({ currentTarget: { closest: () => ({ querySelector: () => null, nextElementSibling: { tagName: 'H2', hasAttribute: () => false, setAttribute: h2.setAttribute, focus: h2.focus }, parentElement: null }) } });
  eq(set.tabindex, '-1');
  ok(focused !== null, 'focus moved');
});
await test('E20: Tab reaches the second panel of the Activity log in under 15 presses, public and private', () => {
  const focusable = (n) => (n.tag === 'a' && n.attrs.href) || ['button', 'input', 'select', 'textarea', 'summary'].includes(n.tag) || (typeof n.attrs.tabindex === 'number' && n.attrs.tabindex >= 0);
  // Tab presses from the top of the page (the top bar's brand, six group links and the search box come first)
  // to the first stop in or past the second panel (check-ins are plain lines, with none), pressing "Skip table" wherever it is offered.
  function presses(node) {
    let stops = 8, panels = 0, found = null;
    (function walk(n, skipping) {
      if (found !== null || typeof n === 'string' || skipping) return;
      if (n.attrs && n.attrs.hidden) return;
      if (n.tag === 'h2') panels += 1;
      if (panels >= 2 && found === null && focusable(n)) { found = stops + 1; return; }
      if (focusable(n)) stops += 1;
      const pressed = n.tag === 'button' && n.attrs.class === 'skip-table';
      let skip = false;
      for (const c of n.children) {
        if (skip && typeof c !== 'string' && c.attrs && c.attrs.class === 'table-end') skip = false;
        walk(c, skip);
        if (pressed) skip = true;
      }
    })(node, false);
    return found;
  }
  // the skip button lives inside the wrapper, so "pressing" it hides what follows up to the table's end
  function pressesInWrap(node) {
    const copy = JSON.parse(JSON.stringify(node, (k, v) => (typeof v === 'function' ? true : v)));
    (function cut(n) {
      if (typeof n === 'string') return;
      const i = n.children.findIndex((c) => typeof c !== 'string' && c.tag === 'button' && c.attrs.class === 'skip-table');
      if (i >= 0) { const end = n.children.findIndex((c) => typeof c !== 'string' && c.attrs.class === 'table-end'); n.children.splice(i + 1, end - i - 1); }
      n.children.forEach(cut);
    })(copy);
    return presses(copy);
  }
  const d = ET_DOC();
  d.activity.runs = manyRuns(300).map((r, i) => Object.assign(r, { conclusion: i % 2 ? 'failure' : 'success' }));
  d.activity.pulls = [{ repo: 'o/r', number: 3, title: 'T', head_ref: 'b', state: 'open', created_at: '2026-11-10T00:00:00Z', updated_at: '2026-11-10T00:00:00Z', merged_at: null, url: 'https://github.com/o/r/pull/3' }];
  const pub = pressesInWrap(renderRoute(d, { name: 'activity', id: null }, {}));
  ok(pub !== null && pub < 15, 'public: ' + pub);
  const dash = fakeDash({ routines: okData(Array.from({ length: 15 }, (_, i) => routine('R' + i, 'OK'))), checkins: okData([{ id: 'c', when: '2026-11-12T10:00:00Z', what: 'x' }]),
    run_stream: okData(Array.from({ length: 200 }, (_, i) => ({ key: 'k' + i, at: '2026-11-12T10:00:00Z', kind: 'workflow', source: 's', name: 'N', title: 'T' + i, state: 'Failed', duration_s: 5, link: 'https://github.com/o/r/actions/runs/' + i }))) });
  const priv = pressesInWrap(renderPrivate(ET_DOC(), { name: 'activity', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) }));
  ok(priv !== null && priv < 15, 'private: ' + priv);
  // Without the skip button the same page costs far more: the control is what makes it work.
  ok(presses(renderRoute(d, { name: 'activity', id: null }, {})) > 40, 'the baseline is long');
});
await test('E20: the CSS gives every keyboard stop a visible focus style, and nothing hides it', () => {
  const css = fs.readFileSync(path.join(EXPLORER, 'template', 'base.css'), 'utf8').replace(/\n/g, ' ');
  const rule = /\.ex :is\(([^)]*)\):focus-visible \{([^}]*)\}/.exec(css);
  ok(rule && /outline: 2px solid var\(--focus\)/.test(rule[2]), 'one outline rule for every stop');
  const covered = rule[1].split(',').map((x) => x.trim());
  for (const sel of ['a', 'button', 'input', 'select', 'summary', '.tablewrap', '.n', 'th', '[tabindex="0"]']) ok(covered.includes(sel), sel);
  ok(!/\.tablewrap[^{]*\{[^}]*outline: none/.test(css), 'no table rule removes the outline');
  ok(/\.skip-table \{[^}]*transform: translateY\(-200%\)/.test(css) && /\.skip-table:focus \{ transform: none; \}/.test(css), 'the skip button appears when focused');
  ok(!/\.ex th[^{,]*\{[^}]*outline: none/.test(css), 'headings keep their ring');
});

// ---- Review fixes: list caps, short headers, accurate notes, ET days, no duplicated helpers ----
const listCheck = (node, heading, rows, heads) => {
  const sec = findAll(node, (n) => n.tag === 'section' && textOf(n).includes(heading))[0];
  const t = rowsOfTable(sec, 0);
  eq(headsOf(t).join(','), heads, heading + ' headings');
  ok((t.attrs.class || '').includes('stack'), heading + ' stacks on a phone');
  const trs = findAll(t, (n) => n.tag === 'tr' && n.children[0].tag === 'td');
  eq(trs.length, rows);
  eq(trs.filter((r) => r.attrs.hidden).length, rows - LIST_CAP, heading + ': ' + LIST_CAP + ' show, the rest wait behind Show all');
  ok(findAll(sec, (n) => n.tag === 'button' && /show-all/.test(n.attrs.class || '') && !n.attrs.hidden).length === 1, heading + ' has Show all');
  ok(hrefSet(findAll(trs[0], (n) => n.tag === 'a').map((n) => n.attrs.href)).size >= 1 && textOf(trs[0]).includes('r #'), heading + ': the row names and links its repo and number');
};
await test('the Pull requests and Open issues tables put the title first, capped at LIST_CAP rows, public and private', () => {
  const d = ET_DOC();
  d.activity.pulls = manyPulls(40); d.activity.issues = manyIssues(40);
  const pub = renderRoute(d, { name: 'activity', id: null }, {});
  const two = STRINGS.colTitle + ',' + STRINGS.colUpdated;
  listCheck(pub, STRINGS.opsPrs, 40, two); listCheck(pub, STRINGS.opsIssues, 40, two);
  const dash = fakeDash({ open_prs: okData(manyPulls(40).map((p) => Object.assign(p, { author: 'a', checks: 'ok', labels: 'x' }))), merged_prs: okData(manyPulls(40).map((p) => Object.assign(p, { closed_at: '2026-11-11T00:00:00Z' }))),
    open_issues: okData(manyIssues(40).map((i) => Object.assign(i, { labels: 'x' }))) });
  const priv = renderPrivate(d, { name: 'activity', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) });
  const sec = findAll(priv, (n) => n.tag === 'section' && textOf(n).includes('Pull requests'))[0];
  const tables = findAll(sec, (n) => n.tag === 'table');
  eq(tables.map((t) => headsOf(t).join(',')).join(';'), 'Title,CI checks,Opened;Title,Merged', 'private PR table columns');
  for (const t of tables) eq(findAll(t, (n) => n.tag === 'tr' && n.children[0].tag === 'td' && n.attrs.hidden).length, 40 - LIST_CAP);
  listCheck(priv, 'Open issues', 40, two);
});
await test('no table heading is long enough to widen a phone table, and the Spend weeks are plain headings', () => {
  // A stacked table hides its head on a phone and wraps each label in a fixed
  // column (checked below), so only a table that keeps its head can be widened.
  for (const node of renderEverything()) for (const t of allTables(node)) {
    if (!(t.attrs.class || '').split(' ').includes('stack')) for (const head of headsOf(t)) ok(head.length <= 28, 'heading too long: ' + head);
  }
  const css = fs.readFileSync(path.join(EXPLORER, 'template', 'base.css'), 'utf8');
  ok(/table\.stack thead \{[^}]*clip-path: inset\(50%\)/.test(css) && /table\.stack td \{[^}]*white-space: normal/.test(css) && /::before \{ content: attr\(data-label\); float: left; width: 8\.2rem;/.test(css), 'stacked labels wrap');
  const spend = renderRoute(Object.assign(ET_DOC(), { generated_at: '2026-11-12T17:00:00Z' }), { name: 'spend', id: null }, {});
  const sec = findAll(spend, (n) => n.tag === 'section' && textOf(n).includes(STRINGS.impactSpend))[0];
  eq(headsOf(rowsOfTable(sec, 0)).join('|'), [STRINGS.colWeek, STRINGS.colRunPoints, STRINGS.colSchedPoints, STRINGS.colApi].join('|'));
  const t = flat(spend);
  ok(t.includes('this week from Nov 9, 2026, 12:00 PM ET'), 'the start time is in a note');
});
await test('Spend says its own weeks start Monday at noon ET; the UTC note speaks only for the UTC-counted days', () => {
  const spend = flat(renderRoute(ET_DOC(), { name: 'spend', id: null }, {}));
  ok(spend.includes('Spend weeks start Monday at noon ET (1 PM during daylight saving time)'), 'the panel note');
  ok(spend.includes(STRINGS.utcNoteSpend), 'the page note');
  ok(!spend.includes(STRINGS.utcNote), 'not the general note, which would put a spend week at 7 PM ET');
  ok(flat(renderRoute(ET_DOC(), { name: 'hooks', id: null }, {})).includes(STRINGS.utcNote), 'other pages keep the general note');
  eq((spend.match(/\bUTC\b/g) || []).length, 1);
});
await test('a calendar day shows as its US Eastern day, and a census window edge keeps its UTC day beside the UTC note', () => {
  const lessons = flat(renderRoute(doc({ generated_at: '2026-11-12T16:00:00Z', lessons: { date: '2026-11-10', items: [{ subject: 'skill:a', kind: 'new-skill', evidence_count: 3, first_seen: '2026-11-03', last_seen: '2026-11-09' }] } }), { name: 'changes', id: null }, {}));
  ok(lessons.includes('Nov 10') && lessons.includes('Nov 3') && !lessons.includes('Nov 2,'), lessons.slice(0, 400));
  eq(fmtCalendarDay('2026-11-10'), 'Nov 10');
  const skills = flat(renderRoute(doc({ generated_at: '2026-11-12T16:00:00Z', skills: [{ name: 'a', status: 'covered', usage: { invocations: 0 } }], usage: { from: '2026-09-21T00:00:00Z', to: '2026-11-10T17:37:15Z' } }), { name: 'skills', id: null }, {}));
  ok(skills.includes('Sep 21') && skills.includes(STRINGS.utcNote), 'the census window edges are UTC days, and the page says so: ' + skills.slice(0, 400));
});
await test('uses are calls plus reads: the table ranks by the sum and the skill page splits them', () => {
  // The owner, 2026-11-15: a session that read a skill's files used it.
  const usage = { from: '2026-09-21T00:00:00Z', to: '2026-11-14T17:37:16Z', sessions_scanned: 40, surface: 'local', cloud: null };
  const d = doc({ generated_at: '2026-11-15T16:00:00Z', usage, skills: [
    { name: 'calls-only', status: 'covered', usage: { invocations: 3, reads: 0 } },
    { name: 'read-mostly', status: 'covered', usage: { invocations: 2, reads: 3 } },
    { name: 'older-data', status: 'covered', usage: { invocations: 1 } }] });
  const list = flat(renderRoute(d, { name: 'skills', id: null }, {}));
  ok(list.indexOf('read-mostly') < list.indexOf('calls-only') && list.indexOf('calls-only') < list.indexOf('older-data'), 'ranked by calls plus reads: ' + list.slice(0, 600));
  ok(list.includes('read its files without calling it'), 'the note says what a use is');
  const page = flat(renderRoute(d, { name: 'skills', id: 'read-mostly' }, {}));
  ok(page.includes('Used 5 times') && page.includes('2 by calling it, 3 by reading its files.'), page.slice(0, 600));
  const plain = flat(renderRoute(d, { name: 'skills', id: 'calls-only' }, {}));
  ok(plain.includes('Used 3 times') && !plain.includes('by reading its files'), 'no split without a read: ' + plain.slice(0, 600));
  ok(flat(renderRoute(d, { name: 'skills', id: 'older-data' }, {})).includes('Used 1 time'), 'data without reads still counts its calls');
  // skills-evals#1491: one session's subagents called it 16 times.
  const many = flat(renderRoute(doc({ generated_at: '2026-11-15T16:00:00Z', usage, skills: [
    { name: 'fan-out', status: 'covered', usage: { invocations: 16, sessions: 1, reads: 2 } }] }), { name: 'skills', id: 'fan-out' }, {}));
  ok(many.includes('Used 3 times') && many.includes('1 by calling it, 2 by reading its files.'), 'sessions, not calls: ' + many.slice(0, 600));
});
await test('the use-by line says each state in plain words, from the policy numbers, and links the removal rule', () => {
  const ref = Date.parse('2026-11-16T12:00:00Z');
  const pol = { value_per_use_usd: 10, floor_weeks: 8 };
  const line = (ub, p) => flat(useByLine(ub, p === undefined ? pol : p, ref)).replace('( ', '(').replace(' ) ', ')');
  eq(line({ state: 'date', use_by: '2027-01-03' }), 'Use by Sun Jan 3, 2027 or it is removed as unused (removal rule)');
  eq(line({ state: 'date', use_by: '2026-11-10' }), 'Use it this week or it may be removed as unused (removal rule)');
  eq(line({ state: 'due' }), 'Due for removal as unused: no use in the last 8 weeks (removal rule)');
  eq(line({ state: 'not-at-pace' }), 'No use-by date: at today\'s session pace its description never costs the $10.00 a use is worth (removal rule)');
  eq(line({ state: 'exempt' }), 'Exempt: removed only by its eval verdict (removal rule)');
  eq(line({ state: 'local-only' }), 'Local-only: never removed for lack of use (removal rule)');
  eq(line({ state: 'unknown' }), 'Unknown: the usage count can\'t say yet (removal rule)');
  ok(!/\$10|8 weeks/.test(line({ state: 'due' }, null) + line({ state: 'not-at-pace' }, null)), 'a null policy names no number');
  eq(line({ state: 'not-at-pace' }, null), 'No use-by date: at today\'s session pace its description never costs what a use is worth (removal rule)');
  eq(useByLine(null, pol, ref), null);
  const a = findAll(useByLine({ state: 'exempt' }, pol, ref), (n) => n.tag === 'a');
  eq(a.length, 1);
  eq(a[0].attrs.href, STRINGS.removalRuleUrl);
  ok(a[0].attrs.href.endsWith('/docs/rules.md#removal'), a[0].attrs.href);
});
await test('the Use by column sorts dated skills by date (due first), then no date, unknown, local-only, exempt, none', () => {
  const ref = Date.parse('2026-11-16T12:00:00Z');
  const rows = [null, { state: 'exempt' }, { state: 'local-only' }, { state: 'unknown' }, { state: 'not-at-pace' },
    { state: 'date', use_by: '2027-01-03' }, { state: 'date', use_by: '2026-12-20' }, { state: 'due' }];
  const sorted = rows.slice().sort((x, y) => useBySort(x) - useBySort(y)).map((u) => useByCell(u, ref));
  eq(useByCell({ state: 'date', use_by: '2026-11-10' }, ref), 'use this week');
  eq(useByCell({ state: 'date', use_by: '2026-11-16' }, ref), 'Nov 16');
  eq(JSON.stringify(sorted), JSON.stringify(['due', 'Dec 20', 'Jan 3, 2027', 'no date', 'unknown', 'local-only', 'exempt', STRINGS.noValue]));
  const d = doc({ generated_at: '2026-11-16T16:00:00Z', skills: [
    { name: 'late', status: 'covered', use_by: { state: 'date', use_by: '2027-01-03' } },
    { name: 'soon', status: 'covered', use_by: { state: 'date', use_by: '2026-12-20' } }] });
  const list = flat(renderRoute(d, { name: 'skills', id: null }, {}));
  ok(list.includes(STRINGS.colUseBy) && list.includes('Dec 20'), list.slice(0, 600));
});
await test('the skills page says cloud sessions are counted, and from when, once the census counts them', () => {
  const page = (usage) => flat(renderRoute(doc({ generated_at: '2026-11-15T16:00:00Z', skills: [{ name: 'a', status: 'covered', usage: { invocations: 0 } }], usage }), { name: 'skills', id: null }, {}));
  const local = { from: '2026-09-21T00:00:00Z', to: '2026-11-14T17:37:16Z', sessions_scanned: 40, surface: 'local' };
  const without = page(Object.assign({}, local, { cloud: null }));
  ok(without.includes('not counted yet'), without.slice(0, 600));
  const withCloud = page(Object.assign({}, local, { cloud: { from: '2026-11-02T00:00:00Z', to: '2026-11-14T17:37:16Z', events_scanned: 5 } }));
  ok(!withCloud.includes('not counted yet') && withCloud.includes('cloud sessions have recorded since Nov 2') && withCloud.includes('cloud sessions counted from Nov 2'), withCloud.slice(0, 600));
});
await test('a bare HH:MM UTC in a routine schedule becomes Eastern time, by the offset of the day', () => {
  eq(etSchedule('Daily at 17:00 UTC', Date.parse('2026-11-12T00:00:00Z')), 'Daily at 12:00 PM ET');
  eq(etSchedule('Daily at 17:00 UTC', Date.parse('2026-07-01T00:00:00Z')), 'Daily at 1:00 PM ET');
  eq(etSchedule('Daily 06:53 UTC, GitHub Actions (1:53 AM ET)', Date.parse('2026-11-12T00:00:00Z')), 'Daily 1:53 AM ET, GitHub Actions');
});
await test('one helper per job: no source declares its own isDay, lessonDayMs, mondayOf or LESSON_DAY', () => {
  const banned = new Set(['isDay', 'lessonDayMs', 'mondayOf', 'LESSON_DAY', 'repoNum']);
  const found = [];
  for (const [file, src] of sourceFiles()) {
    (function walk(n) {
      if (!n || typeof n.type !== 'string') return;
      if ((n.type === 'VariableDeclarator' || n.type === 'FunctionDeclaration') && n.id && banned.has(n.id.name)) found.push(file + ':' + n.id.name);
      for (const [k, v] of Object.entries(n)) { if (k === 'type') continue; if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === 'object') walk(v); }
    })(acorn.parse(src, { ecmaVersion: 'latest', sourceType: 'module' }));
  }
  eq(found.join(','), '');
});

// ---- Second review: schedule weekdays, notes, who opened a PR, folds, nits ----
await test('a bare UTC clock time moves its weekday or date back a day when Eastern time is the evening before', () => {
  const winter = Date.parse('2026-11-12T00:00:00Z'), summer = Date.parse('2026-07-01T00:00:00Z');
  eq(etSchedule('Mondays 02:00 UTC', winter), 'Sundays 9:00 PM ET');
  eq(etSchedule('Mondays 02:00 UTC', summer), 'Sundays 10:00 PM ET');
  eq(etSchedule('Tuesdays 02:00 UTC', winter), 'Mondays 9:00 PM ET');
  eq(etSchedule('Sundays 02:00 UTC', winter), 'Saturdays 9:00 PM ET');
  eq(etSchedule('Mondays 17:00 UTC', winter), 'Mondays 12:00 PM ET', 'same day: the weekday stays');
  eq(etSchedule('Daily 02:00 UTC', winter), 'Daily 9:00 PM ET');
  eq(etSchedule('Mon-Fri 02:00 UTC', winter), 'Mon-Fri 02:00 UTC', 'a weekday shape it cannot parse is left alone');
  eq(etSchedule('Mondays and Thursdays 02:00 UTC', winter), 'Mondays and Thursdays 02:00 UTC');
});
await test('"Mon D at HH:MM UTC" in a routine note becomes Eastern, with the date moved when needed', () => {
  const ref = Date.parse('2026-11-12T00:00:00Z');
  eq(etSchedule('late on Nov 2 at 16:57 UTC and Nov 9 at 17:15 UTC', ref), 'late on Nov 2 at 11:57 AM ET and Nov 9 at 12:15 PM ET');
  eq(etSchedule('ran Nov 3 at 02:00 UTC', ref), 'ran Nov 2 at 9:00 PM ET');
  eq(etSchedule('ran Mar 1 at 02:00 UTC', ref), 'ran Feb 28 at 9:00 PM ET', '2026 is not a leap year');
  const dash = fakeDash({ routines: okData([{ name: 'R', what: 'w', schedule: 'Daily, 4:00 AM ET', note: 'Ran Nov 2 at 16:57 UTC', last_run: null, health: 'OK', link: null }]) });
  ok(!/UTC/.test(flat(renderPrivate(ET_DOC(), { name: 'activity', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) })).replace(STRINGS.utcNote, '')), 'no UTC in the routine table');
});
await test('an open pull request says who opened it, a bot or a person, beside the title and without a new column', () => {
  eq(byLine('dependabot[bot]'), 'by a bot'); eq(byLine('acsi'), 'by acsi'); eq(byLine(''), ''); eq(byLine(null), '');
  const dash = fakeDash({ open_prs: okData([Object.assign(manyPulls(2)[0], { author: 'renovate[bot]', checks: 'ok', labels: '' }), Object.assign(manyPulls(2)[1], { number: 2, author: 'acsi', checks: 'ok', labels: '' })]) });
  const sec = findAll(renderPrivate(ET_DOC(), { name: 'activity', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) }), (n) => n.tag === 'section' && textOf(n).includes('Pull requests'))[0];
  const t = flat(sec);
  ok(t.includes('by a bot') && t.includes('by acsi'), t);
  eq(headsOf(rowsOfTable(sec, 0)).length, 3, 'still three columns');
});
await test('the page re-checks which tables scroll when a fold opens (toggle, in the capture phase)', () => {
  const src = fs.readFileSync(path.join(EXPLORER, 'src', 'app.js'), 'utf8');
  let found = false;
  (function walk(n) {
    if (!n || typeof n.type !== 'string') return;
    if (n.type === 'CallExpression' && n.callee.type === 'MemberExpression' && n.callee.property.name === 'addEventListener'
      && n.arguments[0] && n.arguments[0].value === 'toggle' && n.arguments[2] && n.arguments[2].value === true) found = true;
    for (const [k, v] of Object.entries(n)) { if (k === 'type') continue; if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === 'object') walk(v); }
  })(acorn.parse(src, { ecmaVersion: 'latest', sourceType: 'module' }));
  ok(found, 'a capture-phase toggle listener');
});
await test('Spend says "noon ET" once: in the panel note, not again in the footnote', () => {
  const spend = flat(renderRoute(ET_DOC(), { name: 'spend', id: null }, {}));
  eq(spend.split('noon ET').length - 1, 1);
});

// ---- Third review: dated notes at their own moment, other date shapes, case, weekday before "(… ET)", bot type ----
await test('a dated note converts at its own moment: the offset then, not today\'s', () => {
  const nov = Date.parse('2026-11-12T00:00:00Z');
  eq(etSchedule('Oct 30 at 16:57 UTC', nov), 'Oct 30 at 12:57 PM ET', 'before daylight saving ended');
  eq(etSchedule('Nov 2 at 16:57 UTC', nov), 'Nov 2 at 11:57 AM ET', 'after it');
  eq(etSchedule('Jul 4 at 04:30 UTC', nov), 'Jul 4 at 12:30 AM ET');
  eq(etSchedule('Dec 2 at 16:00 UTC', nov), 'Dec 2 at 11:00 AM ET', 'a day still ahead of the reading is last year');
  eq(etSchedule('Nov 3 at 02:00 UTC', nov), 'Nov 2 at 9:00 PM ET', 'the date moves with the clock');
});
await test('a date shape it cannot move is left alone when Eastern time is the day before', () => {
  const nov = Date.parse('2026-11-12T00:00:00Z');
  for (const t of ['Nov 3, 02:00 UTC', 'Nov 3 02:00 UTC', '2026-11-03 02:00 UTC']) eq(etSchedule(t, nov), t);
  eq(etSchedule('Nov 3, 17:00 UTC', nov), 'Nov 3, 12:00 PM ET', 'no shift, so it converts');
});
await test('weekday words are matched as words, in any case', () => {
  const nov = Date.parse('2026-11-12T00:00:00Z');
  eq(etSchedule('mondays 02:00 UTC', nov), 'sundays 9:00 PM ET');
  eq(etSchedule('MONDAYS 02:00 UTC', nov), 'SUNDAYS 9:00 PM ET');
  eq(etSchedule('Monday 02:00 UTC', nov), 'Sunday 9:00 PM ET');
  eq(etSchedule('Monthly 02:00 UTC', nov), 'Monthly 9:00 PM ET', 'Monthly is not a weekday');
  eq(etSchedule('Friendly sunset 02:00 UTC', nov), 'Friendly sunset 9:00 PM ET');
});
await test('a weekday before a UTC time that already has its Eastern time moves with it', () => {
  const nov = Date.parse('2026-11-12T00:00:00Z');
  eq(etSchedule('Mondays 02:00 UTC (9:00 PM ET), GitHub Actions', nov), 'Sundays 9:00 PM ET, GitHub Actions');
  eq(etSchedule('Mondays 17:00 UTC (12:00 PM ET)', nov), 'Mondays 12:00 PM ET');
  eq(etSchedule('Mon-Fri 02:00 UTC (9:00 PM ET)', nov), 'Mon-Fri 02:00 UTC (9:00 PM ET)', 'unparseable weekday shape: unchanged');
});
await test('a pull request is by a bot when GitHub says its account is one, with [bot] as the fallback', () => {
  eq(byLine('claude', 'Bot'), 'by a bot');
  eq(byLine('renovate[bot]', ''), 'by a bot');
  eq(byLine('deploy-bot', 'User'), 'by deploy-bot', 'a person whose login ends in -bot');
  eq(byLine('acsi', 'User'), 'by acsi');
  const dash = fakeDash({ open_prs: okData([Object.assign(manyPulls(1)[0], { author: 'claude', author_type: 'Bot', checks: 'ok', labels: '' })]) });
  const sec = findAll(renderPrivate(ET_DOC(), { name: 'activity', id: null }, { ext: makeExt(dash, { now: () => NOW_ET4PM }) }), (n) => n.tag === 'section' && textOf(n).includes('Pull requests'))[0];
  ok(flat(sec).includes('by a bot'), 'the row carries the type');
  ok(fs.readFileSync(path.join(EXPLORER, 'src', 'private', 'loaders.js'), 'utf8').includes('author_type'), 'the loader keeps user.type');
});

// Owner report 2026-11-13: a folded row had nothing to click until it was
// opened, its "Show all" kept its label once open, and a retirement alert
// with no url had no link at all.
const hrefsIn = (node) => findAll(node, (n) => n.tag === 'a').map((a) => a.attrs.href);
await test('Needs you: every row links to its evidence, a folded row while still shut', () => {
  const retire = { kind: 'retire', name: 'demo-skill', subject: 'skill', text: 'demo-skill is due for retirement.', url: null };
  const fx = Array.from({ length: 5 }, (_, i) => ({ finding_id: 'skills-evals/fixture-queue-unused-fixture-x' + i, kind: 'broken', severity: 'high', subject: 'guidance/x' + i,
    url: 'https://github.com/example-owner/r/tree/main/evals/x' + i }));
  const hb = Array.from({ length: 4 }, (_, i) => ({ key: 'h' + i, state: 'open', kind: 'broken', severity: 'high', title: 'T' + i, url: 'https://github.com/example-owner/r/issues/' + i, repo: 'example-owner/r', age_days: 1 }));
  const dash = needsDash({ half_built_issues: okData(hb), refresh: REFRESH(EXPLORER_AT) });
  const d = doc({ alerts: [retire], fixture_queue: { findings: fx }, generated_at: '2026-11-12T19:00:00Z' });
  const rows = attentionRows(dash, d);
  eq(rows.find((r) => r.name === 'demo-skill').url, '#/skills/demo-skill', 'an alert with no url links to its subject page');
  const groups = attentionGroups(rows);
  const fixGroup = groups.find((g) => /New evals/.test(g.kind));
  eq(fixGroup.url, '#/changes', 'the fixture group points at the fixture requests on Changes');
  const hbGroup = groups.find((g) => /Half-built/.test(g.kind));
  ok(hbGroup.url.startsWith('https://github.com/search?') && decodeURIComponent(hbGroup.url).includes('label:half-built-or-broken') && decodeURIComponent(hbGroup.url).includes('user:example-owner') && decodeURIComponent(hbGroup.url).includes('"Kind: broken" in:body'), hbGroup.url);
  const node = needsPage(dash, d);
  const panelNode = findAll(node, (n) => n.tag === 'section' && textOf(n).includes('Needs attention'))[0] || node;
  // Outside every fold: the group titles and the single alert are links.
  const shut = (n) => n.tag === 'a' && !findAll(node, (x) => x.tag === 'details' && findAll(x, (y) => y === n).length).length;
  const shutHrefs = hrefSet(findAll(panelNode, shut).map((a) => a.attrs.href));
  ok(shutHrefs.has(EXPLORER_AT + '#/changes'), 'fixture group title is a link to the Explorer while shut');
  ok(shutHrefs.has(EXPLORER_AT + '#/skills/demo-skill'), 'the retirement alert links to its subject page on the Explorer');
  ok(shutHrefs.has(hbGroup.url), 'half-built group title is a link while shut');
  // The fold names both states.
  const fold = findAll(node, (n) => n.tag === 'details' && textOf(n).includes('Show all 5'))[0];
  ok(fold, 'fold labeled with the count');
  const summary = fold.children.find((c) => c.tag === 'summary');
  ok(findAll(summary, (n) => (n.attrs.class || '') === 'fold-open' && textOf(n).includes('Show fewer')).length === 1, 'an open fold says Show fewer');
  ok(findAll(summary, (n) => (n.attrs.class || '') === 'fold-shut' && textOf(n).includes('Show all 5')).length === 1, 'a shut fold says Show all 5');
});
await test('Folds swap their label on open in every build', async () => {
  const rules = ['details[open] > summary > .fold-open { display: inline; }', '.ex details > summary > .fold-open, .ex details[open] > summary > .fold-shut { display: none; }'];
  // Every page ships its stylesheet compacted, with the .ex prefix written once.
  const form = (r) => compactCss(r).replaceAll('.ex ', '& ');
  for (const html of [await buildPublicPage(), await buildPrivatePage(), await buildArtifactPage()]) {
    ok(rules.every((r) => html.includes(form(r))), 'the swap rules ship');
  }
});
await test('Public alerts: an alert with no url links to its subject page', () => {
  const retire = { kind: 'retire', name: 'demo-skill', subject: 'skill', text: 'demo-skill is due for retirement.', url: null };
  const sec = { kind: 'retire', name: 'demo-section', subject: 'guidance', text: 'demo-section is due for removal.', url: null };
  const node = renderRoute(doc({ alerts: [retire, sec], skills: [{ name: 'demo-skill', status: 'covered', runs: [] }] }), { name: 'skills', id: null }, {});
  ok(hrefSet(hrefsIn(node)).has('#/skills/demo-skill'), [...hrefsIn(node)].join(' '));
  const g = renderRoute(doc({ alerts: [retire, sec] }), { name: 'guidance', id: null }, {});
  ok(hrefSet(hrefsIn(g)).has('#/guidance/demo-section'), [...hrefsIn(g)].join(' '));
});

await test('the loop thresholds come from the data: an absent policy shows unknown, never a built-in number (docs/rules.md)', async () => {
  const { confidenceView } = await import('../src/views/range.js');
  const { hookNext } = await import('../src/core/hooks.js');
  const c = { helps: 0.5, no_help: 0.3, keep_pairs: 4, no_help_pairs: 4,
    cells: [{ model: 'm', fixture: 'f', gain: 0.1, low: -0.2, high: 0.4, votes: true }] };
  const none = textOf(confidenceView(c, null, 'skill')).replace(/\s+/g, ' ');
  ok(none.includes(STRINGS.unknown), 'unknown levels are shown as unknown');
  ok(!/\b80%|\b90%|\+15\b|two Claude Code/.test(none), 'no built-in level, margin or version count: ' + none);
  const given = textOf(confidenceView(c, { objective_margin: 0.2, benefit_confidence: 0.7,
    retire_confidence: 0.95, min_cli_versions: 3, max_runs_per_cell: 12 }, 'skill')).replace(/\s+/g, ' ');
  ok(given.includes('70%') && given.includes('95%') && given.includes('+20') && given.includes('three Claude Code'), given);
  eq(hookNext({ verdict: null, since: 0 }, null, 1).key, 'unknown', 'no window length, no due date');
});

await test('a check page shows the description the data carries, else the placeholder (no built-in list)', () => {
  const page = (description) => {
    const d = ET_DOC();
    if (description !== undefined) d.hooks.checks[0].description = description;
    return textOf(renderRoute(d, { name: 'hooks', id: 'c1' }, {})).replace(/\s+/g, ' ');
  };
  ok(page('Refuses a thing <b>never</b> allowed.').includes('Refuses a thing <b>never</b> allowed.'), 'the data description, as plain text');
  for (const v of [null, '', '   ', 7, undefined]) ok(page(v).includes(STRINGS.hookEnforcesMissing), 'placeholder for ' + String(v));
  ok(!page('Refuses a thing.').includes(STRINGS.hookEnforcesMissing), 'no placeholder beside a description');
});

await test('a check page says what its totals hold beyond the published rows (hidden private repos)', async () => {
  const { hiddenPrivate } = await import('../src/views/hooks.js');
  const w = { from: '2026-09-21', to: '2026-11-13', weeks: 8 };
  const use = [{ week: '2026-11-09', surface: 'local', repo: 'example-adopter/open-one', invocations: 8, blocked: 0, overridden: null },
    { week: '2026-09-14', surface: 'local', repo: 'example-adopter/open-one', invocations: 5, blocked: 2, overridden: null }];
  const it = (t) => ({ use, raw: { window_totals: t } });
  const held = hiddenPrivate(it({ invocations: 1111, invocations_counted: 1111, blocked: 1095 }), w);
  eq(JSON.stringify(held), JSON.stringify({ runs: 1103, blocked: 1095 }), 'the difference, with the week before the window left out');
  eq(hiddenPrivate(it({ invocations: 8, invocations_counted: 8, blocked: 0 }), w), null, 'nothing held back');
  eq(hiddenPrivate(it(null), w), null, 'no totals');
});

/* Banned wording (test/banned-phrases.json): reader-facing prose, meaning every
   string literal and template text with a space in it, in explorer/src and in
   dashboard/page/datasets.json's titles and descriptions, never holds a phrase
   the vocabulary retired. Matching is case-insensitive on word boundaries.
   `allow` lists exact { file, substring, reason } exemptions. */
await test('no reader-facing string uses a banned phrase', () => {
  const spec = JSON.parse(fs.readFileSync(path.join(HERE, 'banned-phrases.json'), 'utf8'));
  const banned = Array.isArray(spec) ? spec : spec.phrases;
  const allow = Array.isArray(spec) ? [] : spec.allow || [];
  ok(banned.length >= 20 && banned.every((b) => b.phrase && b.why && b.use), 'every banned phrase says why and what to use');
  const matchers = banned.map((b) => ({ phrase: b.phrase, re: new RegExp('(?<![A-Za-z0-9_])' + b.phrase.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?![A-Za-z0-9_])', 'i') }));
  const found = [];
  const scan = (file, line, text) => {
    if (!text.includes(' ')) return;
    for (const m of matchers) if (m.re.test(text) && !allow.some((a) => a.file === file && text.includes(a.substring))) found.push(file + ':' + line + ': "' + m.phrase + '" in ' + JSON.stringify(text.slice(0, 80)));
  };
  const files = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? files(path.join(dir, e.name)) : e.name.endsWith('.js') ? [path.join(dir, e.name)] : []));
  for (const f of files(path.join(EXPLORER, 'src'))) {
    const rel = path.relative(EXPLORER, f);
    (function walk(n) {
      if (!n || typeof n.type !== 'string') return;
      if (n.type === 'Literal' && typeof n.value === 'string') scan(rel, n.loc.start.line, n.value);
      if (n.type === 'TemplateElement' && typeof n.value.cooked === 'string') scan(rel, n.loc.start.line, n.value.cooked);
      for (const [k, v] of Object.entries(n)) {
        if (k === 'loc') continue;
        if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v.type === 'string') walk(v);
      }
    })(acorn.parse(fs.readFileSync(f, 'utf8'), { ecmaVersion: 'latest', sourceType: 'module', locations: true }));
  }
  const sets = JSON.parse(fs.readFileSync(DATASETS, 'utf8'));
  for (const [id, d] of Object.entries(sets)) for (const k of ['title', 'description']) if (typeof d[k] === 'string') scan('dashboard/page/datasets.json', id + '.' + k, d[k]);
  eq(found.join('\n'), '');
});

await test('the public home page draws what the site freshness check waits for', () => {
  // scripts/site_freshness.py waits for its DRAWN selector on the live page and
  // files "did not draw" when none matches. Its selector once named `p.src` /
  // `p.asof` only, while the Summary page draws `div.asof` and `ul.src`, so a
  // healthy page was reported broken for a week (skills-evals#1038).
  const py = fs.readFileSync(path.join(REPO, 'scripts', 'site_freshness.py'), 'utf8');
  const m = /^DRAWN = "([^"]+)"$/m.exec(py);
  ok(m, 'DRAWN not found in scripts/site_freshness.py');
  const parts = m[1].split(',').map((p) => {
    const sel = /^#app (?:([a-z]+))?\.([a-z-]+)$/.exec(p.trim());
    ok(sel, 'unsupported selector part: ' + p);
    return { tag: sel[1] || null, cls: sel[2] };
  });
  const route = parseRoute('', '', null, undefined);
  eq(route.name, 'summary', 'the public page opens on Summary');
  const page = renderRoute(doc({}), route, {});
  const hits = findAll(page, (n) => n.attrs && parts.some((p) => (!p.tag || n.tag === p.tag)
    && String(n.attrs.class || '').split(/\s+/).includes(p.cls)));
  ok(hits.length > 0, 'the Summary page draws nothing DRAWN (' + m[1] + ') matches');
});


// ---- Display settings: the time zone and the issue repos come from explorer/display.json, never from code ----
const DISPLAY_OK = { time_zone: 'Europe/Berlin', issue_repos: ['o/first', 'o/second'] };
const throwsWith = (fn, ...needles) => {
  let msg = null;
  try { fn(); } catch (e) { msg = String(e.message); }
  ok(msg !== null, 'it must throw');
  for (const n of needles) ok(msg.includes(n), JSON.stringify(n) + ' missing from: ' + msg);
};
await test('display.json: the committed file validates, and a good one yields the zone and the repos', () => {
  const d = loadDisplay();
  ok(typeof d.timeZone === 'string' && d.issueRepos.length > 0, 'the committed display.json is complete');
  eq(JSON.stringify(validateDisplay(DISPLAY_OK, 'f.json')), JSON.stringify({ timeZone: 'Europe/Berlin', issueRepos: ['o/first', 'o/second'] }));
});
await test('display.json: a missing or invalid time zone fails naming the file, the key and what to set', () => {
  throwsWith(() => validateDisplay({ issue_repos: ['o/r'] }, 'cfg/display.json'), 'cfg/display.json', '"time_zone"', 'missing', 'IANA');
  throwsWith(() => validateDisplay({ time_zone: '', issue_repos: ['o/r'] }, 'cfg/display.json'), '"time_zone"', 'missing');
  throwsWith(() => validateDisplay({ time_zone: 'Mars/Olympus', issue_repos: ['o/r'] }, 'cfg/display.json'), '"time_zone"', 'Mars/Olympus', 'not an IANA time zone');
  throwsWith(() => validateDisplay({ time_zone: 5, issue_repos: ['o/r'] }, 'cfg/display.json'), '"time_zone"');
});
await test('display.json: a missing, empty or malformed repo list fails naming the file, the key and what to set', () => {
  throwsWith(() => validateDisplay({ time_zone: 'Europe/Berlin' }, 'cfg/display.json'), 'cfg/display.json', '"issue_repos"', 'missing or empty', 'owner/repo');
  throwsWith(() => validateDisplay({ time_zone: 'Europe/Berlin', issue_repos: [] }, 'cfg/display.json'), '"issue_repos"', 'missing or empty');
  throwsWith(() => validateDisplay({ time_zone: 'Europe/Berlin', issue_repos: ['just-a-name'] }, 'cfg/display.json'), '"issue_repos"', '"just-a-name"', '"owner/repo"');
  throwsWith(() => validateDisplay({ time_zone: 'Europe/Berlin', issue_repos: ['a/b', 'a/b'] }, 'cfg/display.json'), '"issue_repos"', 'twice');
  throwsWith(() => validateDisplay([], 'cfg/display.json'), 'cfg/display.json', '"time_zone"', '"issue_repos"');
});
const TMP_DIRS = [];
process.on('exit', () => { for (const d of TMP_DIRS) fs.rmSync(d, { recursive: true, force: true }); });
const tmpDisplay = (obj) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'display-'));
  TMP_DIRS.push(dir);
  const file = path.join(dir, 'display.json');
  fs.writeFileSync(file, typeof obj === 'string' ? obj : JSON.stringify(obj));
  return file;
};
await test('the build fails with a descriptive message when the config is absent, unreadable as JSON, or missing a key', async () => {
  const MIN = { minifySyntax: true, minifyWhitespace: true, minifyIdentifiers: false };
  const fails = async (file, ...needles) => {
    let msg = null;
    try { await bundleResult('public.js', MIN, file); } catch (e) { msg = String(e.message); }
    ok(msg !== null, 'the bundle must not build');
    for (const n of needles) ok(msg.includes(n), JSON.stringify(n) + ' missing from: ' + msg);
  };
  await fails(path.join(os.tmpdir(), 'display-absent-' + process.pid, 'display.json'), 'is missing', '"time_zone"', '"issue_repos"');
  await fails(tmpDisplay('{ not json'), 'not valid JSON');
  await fails(tmpDisplay({ issue_repos: ['o/r'] }), '"time_zone"', 'IANA');
  await fails(tmpDisplay({ time_zone: 'Nowhere/City', issue_repos: ['o/r'] }), '"time_zone"', 'Nowhere/City');
  await fails(tmpDisplay({ time_zone: 'Europe/Berlin' }), '"issue_repos"', 'missing or empty');
  await fails(tmpDisplay({ time_zone: 'Europe/Berlin', issue_repos: [] }), '"issue_repos"');
});
await test('the build reads the zone from the config: a Tokyo build names Tokyo and no New York, and only the private page carries the repos', async () => {
  const file = tmpDisplay({ time_zone: 'Asia/Tokyo', issue_repos: ['zed/alpha', 'zed/beta'] });
  const MIN = { minifySyntax: true, minifyWhitespace: true, minifyIdentifiers: false };
  const pub = (await bundleResult('public.js', MIN, file)).outputFiles[0].text;
  const priv = (await bundleResult('private.js', MIN, file)).outputFiles[0].text;
  ok(pub.includes('Asia/Tokyo') && !pub.includes('America/New_York'), 'the public bundle has the configured zone only');
  ok(pub.includes('zed/alpha') && !pub.includes('zed/beta'), 'the public bundle names the data repo and no other');
  ok(priv.includes('zed/alpha') && priv.includes('zed/beta') && !priv.includes('tests-a'), 'the private bundle lists the configured repos and none of the test file\'s');
});
async function zoneModules(zone) {
  const file = tmpDisplay({ time_zone: zone, issue_repos: ['o/r'] });
  const load = async (rel, name) => vm.runInNewContext(await bundleModule(path.join(EXPLORER, 'src', rel), name, file) + ';' + name, {});
  return { format: await load('core/format.js', 'F'), zone: await load('core/zone.js', 'Z') };
}
await test('formatting in Europe/Berlin: day keys and labels follow the zone across both daylight saving changes', async () => {
  const { format: F, zone: Z } = await zoneModules('Europe/Berlin');
  const at = (iso) => Date.parse(iso);
  eq(Z.ZONE_ABBR, 'Germany Time');
  eq(F.etDayKey(at('2026-03-28T22:59:00Z')), '2026-03-28', 'one hour before midnight CET');
  eq(F.etDayKey(at('2026-03-28T23:00:00Z')), '2026-03-29', 'midnight CET, the day daylight saving starts');
  eq(F.etDayKey(at('2026-03-29T21:59:00Z')), '2026-03-29', 'the day is 23 hours long: 23:59 CEST');
  eq(F.etDayKey(at('2026-03-29T22:00:00Z')), '2026-03-30');
  eq(F.etDayKey(at('2026-10-24T21:59:00Z')), '2026-10-24', 'CEST, before the day it ends');
  eq(F.etDayKey(at('2026-10-24T22:00:00Z')), '2026-10-25');
  eq(F.etDayKey(at('2026-10-25T22:59:00Z')), '2026-10-25', 'the day is 25 hours long: 23:59 CET');
  eq(F.etDayKey(at('2026-10-25T23:00:00Z')), '2026-10-26');
  eq(F.fmtDateTime(at('2026-01-15T12:00:00Z')), 'Jan 15, 2026, 1:00 PM Germany Time', 'winter, +1');
  eq(F.fmtDateTime(at('2026-07-15T12:00:00Z')), 'Jul 15, 2026, 2:00 PM Germany Time', 'summer, +2');
  eq(F.fmtTime(at('2026-03-29T00:30:00Z')), '1:30 AM');
  eq(F.fmtTime(at('2026-03-29T01:30:00Z')), '3:30 AM', 'the hour from 02:00 to 03:00 does not exist');
  eq(F.fmtResetLabel(at('2026-11-09T17:00:00Z')), 'Monday 6:00 PM Germany Time');
  const day = F.utcClockToEt(23, 30, at('2026-01-15T00:00:00Z'));
  eq(day.text, '12:30 AM Germany Time');
  eq(day.shift, 1, 'the zone is already on the next date');
  eq(F.utcClockToEt(1, 0, at('2026-07-15T00:00:00Z')).shift, 0);
  const m = F.utcMomentToEt('Mar', 29, 0, 30, at('2026-06-01T00:00:00Z'));
  eq(m.clock, '1:30 AM Germany Time');
  eq(m.date, 'Mar 29');
  eq(Z.utcDayStartWords(), '1 AM Germany Time (2 AM during daylight saving time)');
  eq(Z.spendWeekStartWords({ calendar: CALENDAR }), 'Monday at 6 PM Germany Time (7 PM during daylight saving time)');
});
await test('formatting in Asia/Tokyo and America/Sao_Paulo: no daylight saving, an offset ahead of UTC, and a half-hour offset', async () => {
  const at = (iso) => Date.parse(iso);
  const { format: F, zone: Z } = await zoneModules('Asia/Tokyo');
  eq(F.etDayKey(at('2026-06-30T14:59:00Z')), '2026-06-30');
  eq(F.etDayKey(at('2026-06-30T15:00:00Z')), '2026-07-01');
  eq(F.fmtDateTime(at('2026-01-15T12:00:00Z')), 'Jan 15, 2026, 9:00 PM Japan Time');
  eq(F.fmtDateTime(at('2026-07-15T12:00:00Z')), 'Jul 15, 2026, 9:00 PM Japan Time', 'the same offset in summer');
  eq(Z.utcDayStartWords(), '9 AM Japan Time', 'no daylight saving sentence');
  eq(Z.spendWeekStartWords({ calendar: CALENDAR }), 'Tuesday at 2 AM Japan Time');
  const kolkata = await zoneModules('Asia/Kolkata');
  eq(kolkata.zone.utcDayStartWords(), '5:30 AM India Time');
  const ny = await zoneModules('America/New_York');
  eq(ny.zone.ZONE_ABBR, 'ET');
  eq(ny.zone.utcDayStartWords(), '7 PM ET the evening before (8 PM during daylight saving time)');
  eq(ny.zone.spendWeekStartWords({ calendar: CALENDAR }), 'Monday at noon ET (1 PM during daylight saving time)');
  eq(ny.zone.spendWeekStartWords({ calendar: { anchor: '2026-10-27T20:30:00Z' } }), 'Tuesday at 3:30 PM ET (4:30 PM during daylight saving time)', 'the words follow the calendar\'s time of day and weekday');
  eq(ny.zone.spendWeekStartWords({}, 'nope'), 'nope', 'no calendar names no start');
  eq(ny.zone.spendWeekStartWords({ calendar: { anchor: 5 } }, 'nope'), 'nope', 'an anchor that is not a time names no start');
  const sydney = await zoneModules('Australia/Sydney');
  eq(sydney.zone.utcDayStartWords(), '10 AM Sydney Time (11 AM during daylight saving time)', 'the southern summer is the daylight season');
});
await test('the in-text converter reads UTC times in the data and shows them in the configured zone', async () => {
  const file = tmpDisplay({ time_zone: 'Europe/Berlin', issue_repos: ['o/r'] });
  const code = await bundleModule(path.join(EXPLORER, 'src', 'private', 'views.js'), 'V', file);
  const V = vm.runInNewContext(code + ';V', { document: {}, window: {} });
  const winter = Date.parse('2026-01-15T00:00:00Z');
  eq(V.etSchedule('Daily 06:53 UTC, GitHub Actions (1:53 AM ET)', winter), 'Daily 7:53 AM Germany Time, GitHub Actions', 'the data\'s own "ET" is not trusted: the page computes the time');
  eq(V.etSchedule('Mondays 23:30 UTC', winter), 'Tuesdays 12:30 AM Germany Time', 'the weekday moves forward when the zone is ahead');
  eq(V.etSchedule('Mondays 17:00 UTC', Date.parse('2026-07-15T00:00:00Z')), 'Mondays 7:00 PM Germany Time');
});
await test('datasets.json: the queries and sentences that name repos are written from issue_repos', () => {
  const cur = JSON.parse(fs.readFileSync(DATASETS, 'utf8'));
  const out = applyIssueRepos(JSON.parse(JSON.stringify(cur)), ['zed/alpha', 'zed/beta', 'zed/gamma']);
  eq(out.merged_prs.source.args.query, 'is:merged repo:zed/alpha repo:zed/beta repo:zed/gamma');
  eq(out.open_prs.source.args.query, 'is:open repo:zed/alpha repo:zed/beta repo:zed/gamma');
  eq(out.budget.request.args.repo + out.eval_ingests.source.args.repo + out.eval_ingests.source.args.owner, 'alphaalphazed', 'the data repo is the first entry');
  eq(out.open_issues.source.args.owner, 'zed');
  eq(out.open_issues.source.args.repo, 'alpha');
  ok(out.open_issues.description.includes('in alpha, beta and gamma (title and label rule'), out.open_issues.description);
  ok(out.open_prs.description.includes('in alpha, beta and gamma (head branch rule'), out.open_prs.description);
  ok(out.merged_prs.description.includes('in the same three repos'), out.merged_prs.description);
  eq(buildDatasets(loadDisplay()), fs.readFileSync(DATASETS, 'utf8'), 'the committed file is what the build writes');
  const one = applyIssueRepos(JSON.parse(JSON.stringify(cur)), ['zed/alpha']);
  ok(one.open_issues.description.includes('in alpha (title and label rule'), one.open_issues.description);
  throwsWith(() => applyIssueRepos({}, ['zed/alpha']), 'has no dataset');
});
await test('a packed file dataset unpacks to the same document, a plain one passes through, and the page and the packer name the same datasets', async () => {
  const fns = {};
  registerLoaders({ loader: (id, def) => { fns[id] = def.fn; } });
  const py = fs.readFileSync(path.join(EXPLORER, '..', 'dashboard', 'refresh', 'pack_datasets.py'), 'utf8');
  eq([...py.match(/^PACKED = \((.*)\)$/m)[1].matchAll(/"(\w+)"/g)].map((m) => m[1]).join(), PACKED.join(), 'the two lists');
  const d = doc({ note: 'caf\u00e9 \u2014 \u{1F600}' });
  for (const id of PACKED) {
    const gz = zlib.gzipSync(JSON.stringify(d)).toString('base64');
    eq(JSON.stringify(await fns[id]({ answer: { gz } })), JSON.stringify(d), id);
    eq(await fns[id]({ answer: d }), d, id + ' plain');
  }
});
await test('the pull request loaders keep each row\'s repo, branch and checks', async () => {
  const fns = {};
  registerLoaders({ loader: (id, def) => { fns[id] = def.fn; } });
  const pull = { number: 7, title: 'T', repository_url: 'https://api.github.com/repos/o/r', user: { login: 'a', type: 'Bot' }, html_url: 'u', closed_at: 'c' };
  const asked = [];
  const call = async (tool, args) => {
    asked.push([tool, args.owner, args.repo, args.pullNumber, args.method].join(' '));
    return args.method === 'get' ? { head: { ref: 'eval-improve/x' } } : args.method === 'get_status' ? { total_count: 0 } : { check_runs: [{ status: 'completed', conclusion: 'success' }] };
  };
  const [merged] = await fns.merged_prs({ answer: { items: [pull] }, call });
  eq([merged.repo, merged.number, merged.author, merged.branch, merged.closed_at, merged.url].join(), 'r,7,a,eval-improve/x,c,u');
  const [open] = await fns.open_prs({ answer: { items: [pull] }, call });
  eq([open.repo, open.branch, open.author_type, open.checks, open.url].join(), 'r,eval-improve/x,Bot,Passed,u');
  eq(asked[0], 'pull_request_read o r 7 get');
});
await test('the open_issues loader reads each configured repo once and builds its links from the config', async () => {
  const d = loadDisplay(TEST_DISPLAY);
  let loader;
  registerLoaders({ loader: (id, def) => { if (id === 'open_issues') loader = def; } });
  const calls = [];
  const answerFor = (repo) => ({ issues: [{ number: 7, title: 'Eval: ' + repo, labels: [], created_at: 'c', updated_at: 'u' }, { number: 8, title: 'unrelated', labels: [] }] });
  const call = async (tool, args) => { calls.push(args.owner + '/' + args.repo); return JSON.stringify(answerFor(args.repo)); };
  const first = d.issueRepos[0].split('/');
  const rows = await loader.fn({ answer: JSON.stringify(answerFor(first[1])), call, args: { owner: first[0], repo: first[1], state: 'OPEN' } });
  eq(calls.join(','), d.issueRepos.slice(1).join(','), 'one call per other configured repo, none for the first');
  for (const r of rows) ok(r.url === 'https://github.com/' + d.issueRepos.find((x) => x.endsWith('/' + r.repo)) + '/issues/' + r.number, r.url);
  ok(new Set(rows.map((r) => r.repo)).size <= d.issueRepos.length);
});
await test('a local aside with noon or midnight instead of AM/PM is read as data and shown as the computed time, in both seasons', () => {
  const winter = Date.parse('2026-01-15T00:00:00Z'), summer = Date.parse('2026-07-15T00:00:00Z');
  eq(etSchedule('Mondays 17:00 UTC (noon ET)', winter), 'Mondays 12:00 PM ET');
  eq(etSchedule('Mondays 17:00 UTC (noon ET)', summer), 'Mondays 1:00 PM ET', 'the data\'s noon is winter time; the page computes July');
  eq(etSchedule('Daily 05:00 UTC (midnight ET), GitHub Actions', winter), 'Daily 12:00 AM ET, GitHub Actions');
  eq(etSchedule('Daily 04:00 UTC (midnight ET)', summer), 'Daily 12:00 AM ET');
});
await test('display.json: a zone must look like an IANA name, and a repo name cannot be dots', () => {
  for (const z of ['est', '+05:00', 'Europe', 'europe berlin']) throwsWith(() => validateDisplay({ time_zone: z, issue_repos: ['o/r'] }, 'f.json'), '"time_zone"', 'IANA');
  for (const z of ['UTC', 'Asia/Tokyo', 'America/Argentina/Buenos_Aires']) validateDisplay({ time_zone: z, issue_repos: ['o/r'] }, 'f.json');
  throwsWith(() => validateDisplay({ time_zone: 'UTC', issue_repos: ['o/..'] }, 'f.json'), '"issue_repos"', '"o/.."');
});
await test('the zone words for a zone whose offset crosses zero name the day for each season', async () => {
  const azo = (await zoneModules('Atlantic/Azores')).zone;
  eq(azo.utcDayStartWords(), '11 PM ' + azo.ZONE_ABBR + ' the evening before (12 AM during daylight saving time)');
});
await test('a browser without the shortGeneric zone label still loads: the label falls back to the short name', async () => {
  const file = tmpDisplay({ time_zone: 'America/New_York', issue_repos: ['o/r'] });
  const code = await bundleModule(path.join(EXPLORER, 'src', 'core', 'zone.js'), 'Z', file);
  const Real = Intl;
  function Limited(loc, o) {
    if (o && o.timeZoneName === 'shortGeneric') throw new RangeError('Value ' + o.timeZoneName + ' out of range for Intl.DateTimeFormat options property timeZoneName');
    return new Real.DateTimeFormat(loc, o);
  }
  const Z = vm.runInNewContext(code + ';Z', { Intl: { DateTimeFormat: Limited } });
  eq(Z.ZONE_ABBR, 'EST', 'the short name of the winter probe');
  eq(Z.utcDayStartWords(), '7 PM EST the evening before (8 PM during daylight saving time)');
});
/* The AST scan: src holds no zone and no repo of anyone's. */
function stringLiteralsOf(file) {
  const out = [];
  const ast = acorn.parse(fs.readFileSync(file, 'utf8'), { ecmaVersion: 'latest', sourceType: 'module' });
  (function walk(n) {
    if (!n || typeof n.type !== 'string') return;
    if (n.type === 'Literal' && typeof n.value === 'string') out.push([n.loc ? n.loc.start.line : 0, n.value]);
    if (n.type === 'TemplateElement') out.push([0, n.value.cooked]);
    for (const [k, v] of Object.entries(n)) {
      if (k === 'type') continue;
      if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === 'object') walk(v);
    }
  })(ast);
  return out;
}
function srcJsFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? srcJsFiles(path.join(dir, e.name)) : e.name.endsWith('.js') ? [path.join(dir, e.name)] : []));
}
const IANA_SHAPE = /^(Africa|America|Antarctica|Arctic|Asia|Atlantic|Australia|Europe|Indian|Pacific|Etc)\/[A-Za-z_+\-0-9\/]+$/;
await test('explorer/src names no IANA time zone and no repository from display.json (it is read from the config)', () => {
  const d = loadDisplay();
  const tcfg = loadDisplay(TEST_DISPLAY);
  const names = tcfg.issueRepos.map((r) => r.split('/')[1]);
  const bad = [];
  for (const file of srcJsFiles(path.join(EXPLORER, 'src'))) {
    const rel = path.relative(EXPLORER, file);
    for (const [line, text] of stringLiteralsOf(file)) {
      const t = text.trim();
      if (IANA_SHAPE.test(t)) bad.push(rel + ':' + line + ' time zone ' + JSON.stringify(t));
      {
        for (const r of d.issueRepos.concat(tcfg.issueRepos)) if (text.includes(r)) bad.push(rel + ':' + line + ' repo ' + r);
        for (const n of names) if (new RegExp('(^|[^A-Za-z0-9_.-])' + n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '($|[^A-Za-z0-9_.-])').test(text)) bad.push(rel + ':' + line + ' repo name ' + n);
      }
    }
  }
  eq(bad.join('\n'), '', 'read the zone and the repos from display.json (src/core/display.js)');
});
await test('the zone guard fails on the shapes it exists for', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guard-'));
  TMP_DIRS.push(dir);
  const f = path.join(dir, 'x.js');
  fs.writeFileSync(f, "const a = 'America/New_York'; const b = `Europe/Berlin`; const c = 'not a zone/at all'; const d = 'UTC';");
  const lits = stringLiteralsOf(f).map((x) => x[1]).filter((t) => IANA_SHAPE.test(t.trim()));
  eq(lits.join(','), 'America/New_York,Europe/Berlin');
});


// --- the redesigned pages' new pieces ------------------------------------------------------
const share = (wp, wt, op, ot) => ({ w: { p: wp, t: wt }, o: { p: op, t: ot } });
const classed = (node, c) => findAll(node, (n) => n.attrs && String(n.attrs.class || '').split(' ').includes(c));
await test('range bar: it takes the drop class only when fewer checks pass with it, and says both counts', () => {
  const up = rangeBar(share(9, 10, 5, 10)), down = rangeBar(share(4, 10, 8, 10)), level = rangeBar(share(5, 10, 5, 10), { thin: true });
  eq(up.attrs.class, 'rb'); eq(down.attrs.class, 'rb down'); eq(level.attrs.class, 'rb thin');
  eq(findAll(down, (n) => n.tag === 'i')[0].attrs.style, 'left:40%;width:40%', 'the line spans the two shares');
  eq(findAll(down, (n) => n.tag === 'u')[0].attrs.style, 'left:80%', 'hollow: without');
  eq(findAll(down, (n) => n.tag === 'b')[0].attrs.style, 'left:40%', 'solid: with');
  eq(down.attrs['aria-label'], STRINGS.gainLine('4', '10', '8', '10'));
});
await test('rows per model show N of M both ways, with thousands separators, or all models alone where each ran other tasks', () => {
  const acc = (m, n) => ({ model: m, n, nAbl: n, wp: 1200 * n, wt: 1500 * n, op: 900 * n, ot: 1500 * n, judgeWith: null, judgeWithout: null });
  const pooled = { all: acc('', 2), models: [acc('claude-one-2', 1), acc('claude-two-2', 1)] };
  const t = flat(answerRows(pooled, 'whole'));
  ok(t.includes('1,200 of 1,500 with') && t.includes('900 of 1,500 without') && t.includes('One 2') && t.includes('Two 2'), t);
  const only = flat(answerRows(pooled, 'whole', true));
  ok(only.includes(STRINGS.allModels) && only.includes('2,400 of 3,000') && !only.includes('One 2') && !only.includes('Two 2'), only);
});
await test('the gain picture links each column to its page, and is nothing with no evaluated item', () => {
  const item = (id, chip, s) => ({ id, name: id, chip, s, gain: (s.w.p / s.w.t - s.o.p / s.o.t) * 100, route: 'skills' });
  const node = gainField([{ name: 'Skills', href: '#/skills', rows: [item('a', 'helps', share(9, 10, 5, 10)), item('b', 'early', share(3, 10, 6, 10))] }]);
  const cols = classed(node, 'col');
  eq(cols.map((c) => c.attrs.href + '|' + c.attrs.class).join(';'), '#/skills/a|col on;#/skills/b|col down thin');
  eq(cols.map((c) => c.attrs.tabindex).join(','), '0,-1', 'one tab stop');
  ok(cols[1].attrs['aria-label'].startsWith('b. '), 'each column is named');
  eq(gainField([{ name: 'Skills', href: '#/skills', rows: [] }]), null);
});
await test('label filter: one button per label held, each with its count, and none with a single label', () => {
  const items = [{ chip: 'helps' }, { chip: 'helps' }, { chip: 'worse' }];
  const btns = findAll(labelFilter(items), (n) => n.tag === 'button');
  eq(btns.map((b) => b.attrs['data-k'] + ':' + flat(b).trim() + ':' + b.attrs['aria-pressed']).join(';'),
    ':' + STRINGS.filterAll(3) + ':true;helps:' + STRINGS.chips.helps + ' 2:false;worse:' + STRINGS.chips.worse + ' 1:false');
  eq(labelFilter([{ chip: 'helps' }]), null);
});
await test('sharesOf: with and without for a skill, all guidance and all but it for a section, null on a missing side', () => {
  const acc = { wp: 3, wt: 4, op: 1, ot: 4, fp: 7, ft: 8, ap: 5, at: 8 };
  eq(JSON.stringify(sharesOf(acc, 'skills')), JSON.stringify(share(3, 4, 1, 4)));
  eq(JSON.stringify(sharesOf(acc, 'guidance')), JSON.stringify(share(7, 8, 5, 8)));
  eq(sharesOf(Object.assign({}, acc, { ot: 0 }), 'skills'), null);
});
await test('the gate\'s reason reads in plain words when known, else capitalized with a stop', () => {
  const [start, plain] = STRINGS.verdictWhy[0];
  eq(verdictWhy(start + ' and more'), plain);
  eq(verdictWhy('something new happened'), 'Something new happened.');
  eq(verdictWhy('Already a sentence?'), 'Already a sentence?');
});
await test('a change sent to many repos on one day with one state is one row naming every repo', () => {
  const pull = (repo, number, extra) => Object.assign({ repo: 'o/' + repo, number, title: 'Bump x', state: 'merged', merged_at: '2026-11-11T10:00:00Z', url: 'https://github.com/o/' + repo + '/pull/' + number }, extra);
  const table1 = prTable([pull('one', 1), pull('two', 2), pull('three', 3, { state: 'open' }), pull('four', 4, { merged_at: '2026-11-10T10:00:00Z' })], NaN);
  const rows = findAll(table1, (n) => n.tag === 'tr' && n.children[0].tag === 'td');
  eq(rows.length, 3, 'another state or day stays its own row');
  ok(flat(rows[0]).includes('one #1') && flat(rows[0]).includes('two #2'), flat(rows[0]));
  eq(hrefsIn(rows[0]).join(' '), 'https://github.com/o/one/pull/1 https://github.com/o/two/pull/2', 'a link to each, none on the shared title');
});
await test('the private build counts what waits on the owner for its tab, and reads the host theme from its background', () => {
  eq(makeExt(fakeDash({ waiting: okData([{ id: 'a', item: 'x' }, { id: 'b', item: 'y' }]) })).due(), 2);
  eq(makeExt(fakeDash({ waiting: okData([{ id: 'none', item: 'Nothing waiting on you' }]) })).due(), 0);
  eq(makeExt(fakeDash({})).due(), 0);
  const { themeOf } = PRIVATE_EXPORTS;
  eq([themeOf('rgb(9, 10, 16)'), themeOf('rgba(232, 236, 241, 1)'), themeOf(''), themeOf('transparent')].join(','), 'dark,light,,');
});
await test('evals on their own weekly limit: the line and the bar use that limit, not the loop\'s cap', () => {
  const t = flat(needs(ALLOW({ eval_used_points: 3, eval_limit_points: 10 })));
  ok(t.includes('3.0 of 10 points used since the Monday noon ET reset.') && t.includes('An eval runs only when asked for.'), t);
});
await test('the standing-yes rows group by their day, one entry for each thread', () => {
  const row = (id, date, thread, what) => ({ id, day: '2026-12-08', date, thread, what, links: [] });
  const node = makeExt(fakeDash({ standing_yes: okData([row('r2', 'Dec 8, 11:58 AM', '[Finish it](https://claude.ai/x)', 'merged'), row('r1', 'Dec 8, 9:00 AM', '[Finish it](https://claude.ai/x)', 'rebased')]) })).standingYes();
  ok(flat(node).includes('Finish it') && !flat(node).includes('](') && flat(node).includes('rebased'), flat(node));
  eq(findAll(node, (n) => n.tag === 'h3').length, 1, 'two steps on one day get one day heading');
  eq(findAll(node, (n) => n.tag === 'li').length, 1, 'and one entry for the thread');
});
// --- the Evolution tab (the owner, 2026-12-30) ---------------------------------------
const STORY = () => ({
  weeks: [['2026-08-31', 0, 2, 8900, 0], ['2026-09-07', 0, 3, 3500, 4000], ['2026-09-14', 5, 3, 3600, null]].map(([week, checks, skills, words, evals]) => ({ week, words, sections: 4, skills, checks, evals })),
  eras: [{ from: '2026-09-02', title: 'Rules pile up', text: 'One page for the owner\'s agents.', events: [{ date: '2026-09-03', text: 'A page.', url: 'https://github.com/example-owner/r/pull/1' }] },
    { from: '2026-09-15', title: 'Cut back', text: 'Shorter.', events: [] }],
  dropped: [{ what: 'ZIP uploads', from: null, to: '2026-09-10', why: 'Slow.', url: 'https://github.com/example-owner/r/pull/2' }],
  decisions: [{ date: '2026-09-09', title: 'Keep one page', repo: 'example-owner/r', url: 'https://github.com/example-owner/r/blob/main/docs/decisions/0001-x.md' }]
});
const evolutionPage = (story) => renderRoute(doc({ evolution: story }), { name: 'evolution', id: null }, {});
await test('Evolution draws one bar per week and count, and marks the week each period begins in', () => {
  const node = evolutionPage(STORY());
  const rows = findAll(node, (n) => n.attrs && n.attrs.class === 'bars');
  eq(rows.map((r) => r.children.filter((n) => n.tag === 'i').length).join(','), '3,3,3,3', 'four rows of three weeks');
  eq(rows[2].children.map((b) => b.attrs.style).join('|'), 'height:100%|height:39.3%|height:40.4%', 'each row on its own scale');
  eq(rows[0].children[0].attrs.style, null, 'a week with none has no bar');
  const hit = findAll(node, (n) => n.attrs && n.attrs.class === 'hit')[0].children;
  eq(hit.map((c) => flat(c.children[0] || '').trim()).join('|'), '1||2', 'the period numbers');
  eq(hit[1].attrs['data-tip'], 'Week of Sep 7: hard checks 0, skills 3, words of guidance 3,500, eval runs 4,000');
  eq(hit[2].attrs['data-tip'], 'Week of Sep 14: hard checks 5, skills 3, words of guidance 3,600', 'a count nobody has is left out');
  eq(hit.map((c) => c.attrs.tabindex).join(','), '-1,-1,0', 'one tab stop');
});
await test('Evolution tells the periods in order, what was dropped and every record, each with its link', () => {
  const node = evolutionPage(STORY());
  const t = flat(node);
  ok(t.includes('Sep 2 to Sep 15') && t.includes('Since Sep 15') && t.includes('Until Sep 10'), t);
  ok(t.includes('from one 8,900-word page of rules to 5 hard checks, 3 skills and 3,600 words of guidance'), t);
  const hrefs = findAll(node, (n) => n.tag === 'a').map((n) => n.attrs.href);
  for (const end of ['pull/1', 'pull/2', '0001-x.md']) ok(hrefs.some((u) => u.endsWith(end)), end);
  ok(t.includes('the owner\'s agents'), 'the public voice');
  useVoice('you');
  try { ok(flat(evolutionPage(STORY())).includes('One page for your agents.'), 'the private voice'); } finally { useVoice('owner'); }
});
await test('Evolution without the written words shows the counts and the records; without the block it says so', () => {
  const t = flat(evolutionPage(Object.assign(STORY(), { eras: null, dropped: [] })));
  ok(t.includes(STRINGS.evo.chart) && !t.includes(STRINGS.evo.eras) && !t.includes(STRINGS.evo.dropped) && !t.includes(STRINGS.evo.chartNote), t);
  for (const none of [undefined, null, { weeks: [], eras: null, dropped: [], decisions: [] }]) ok(flat(evolutionPage(none)).includes(STRINGS.evo.none), String(none));
});
// --- the loop's share of a week, on the same tab (the owner, 2026-12-30) -------------
const SHARE = () => ({
  ratio: 'One Ultra week holds about as much use as 2 Max weeks or 10 Pro weeks.',
  plans: [{ name: 'Ultra', was: 'Max 20x', url: 'https://support.claude.com/en/articles/1', scale: 1 }, { name: 'Max', was: null, url: 'https://example.com/x', scale: 2 }, { name: 'Pro', was: null, url: null, scale: 10 }],
  weeks: [{ week: '2026-09-07', evals: 60.4, tasks: null, caps: [30, 55], lifted: 95, evals_cap: null, marks: [], note: 'Cap: 30%, then 55%.' },
    { week: '2026-09-14', evals: 1.25, tasks: 2, caps: [25], lifted: null, evals_cap: 5, marks: [['caps', 25], ['evals_cap', 5]], note: 'Cap: 25%.' }],
  words: { row: 'Share', missing: 'Not before', key: { caps: 'Cap', evals_cap: 'Evals cap' }, plans: 'On each plan', was: 'was', rows: ['Cap today', 'So far', 'Typical', 'Highest'],
    weeks: 'Every week', evals: 'Evals', tasks: 'Tasks', caps: 'Caps', source: 'limits', how: 'Leaves out the owner\'s sessions.', plans_how: 'Approximate.' }
});
await test('Evolution draws the loop\'s share of each week with the marks its data names, and a gap where nothing was recorded', () => {
  const node = evolutionPage(Object.assign(STORY(), { loop: SHARE() }));
  const share = classed(node, 'share')[0];
  const bars = classed(share, 'bars')[0].children.filter((n) => n.tag === 'i');
  eq(bars.length, 3, 'the same weeks as the rows above');
  eq(bars[0].children.length, 0, 'an unrecorded week is a gap, not a zero');
  const marks = (b) => b.children.filter((n) => n.tag === 'u').map((n) => n.attrs.class + ' ' + n.attrs.style).join('|');
  eq(marks(bars[1]), '', 'no mark in a week the loop had no cap of its own (the owner, 2026-12-31)');
  eq(marks(bars[2]), 'caps bottom:41.4%|evals_cap bottom:8.3%', 'the bar and its caps share one scale');
  eq(bars[1].children[0].attrs.style, 'height:100%');
  eq(flat(classed(share, 'ax')[0]).trim(), '60%', 'the axis says what the top of that scale is');
  eq(bars[2].children[0].attrs.class, 'on part', 'the week that is still running is hatched');
  const key = flat(classed(share, 'key')[0]);
  eq(key.replace(/\s+/g, ' ').trim(), 'Not before Sep 7 Cap Evals cap', 'names only');
  ok(flat(classed(share, 'k')[0]).includes('\u22483.3% this week so far') && flat(share).includes('Most: \u224860%, week of Sep 7'), flat(share));
  const tips = classed(node, 'hit')[0].children.map((c) => c.attrs['data-tip']);
  ok(tips[2].endsWith('. Share \u22483.3% Ultra, \u22486.5% Max, \u224833% Pro. Cap: 25%.'), tips[2]);
  ok(!tips[0].includes('Share'), tips[0]);
});
await test('Evolution keys only the marks it draws, and data from before the marks shows the bars alone', () => {
  const old = SHARE();
  old.weeks[0].marks = [];
  delete old.weeks[1].marks;
  const share = classed(evolutionPage(Object.assign(STORY(), { loop: old })), 'share')[0];
  eq(findAll(share, (n) => n.tag === 'u').length, 0);
  eq(flat(classed(share, 'ax')[0]).trim(), '60%', 'the highest week sets the scale');
});
await test('Evolution gives each row an axis with its highest value, and says where the hard checks and eval runs begin', () => {
  const rows = classed(evolutionPage(STORY()), 'er');
  eq(rows.map((r) => flat(classed(r, 'ax')[0]).trim()).join('|'), '5|3|8,900|4,000');
  eq(rows.map((r) => classed(r, 'key').map((n) => flat(n).trim() + ' ' + n.attrs.style).join()).join('|'),
    STRINGS.evo.before.checks + ' Sep 14 width:66.66666666666666%|||' + STRINGS.evo.before.evals + ' Sep 7 width:33.33333333333333%');
  const full = STORY();
  full.weeks[0].checks = 1;
  eq(classed(classed(evolutionPage(full), 'er')[0], 'key').length, 0, 'nothing to say when the first week has some');
});
await test('Evolution turns the loop\'s share into percents of each paid plan, and links only the plans\' own pages', () => {
  const node = evolutionPage(Object.assign(STORY(), { loop: SHARE() }));
  const table = classed(node, 'plans')[0];
  eq(findAll(table, (n) => n.tag === 'th').map((n) => flat(n).replace(STRINGS.sortHint, '').trim()).join('|'), '|Ultra (was Max 20x)|Max|Pro');
  const rows = findAll(table, (n) => n.tag === 'tr').slice(1).map((r) => findAll(r, (n) => n.tag === 'td').map((n) => flat(n).trim()).join('|'));
  eq(rows.join(' / '), 'Cap today|25%|\u224850%|\u2248250% / So far|\u22483.3%|\u22486.5%|\u224833% / Highest|\u224860%|\u2248121%|\u2248604%', 'no typical week: the only full one has no record of its tasks');
  eq(findAll(node, (n) => n.tag === 'a').map((n) => n.attrs.href).filter((u) => !u.startsWith('https://github.com/')).join(), 'https://support.claude.com/en/articles/1');
  const t = flat(node);
  ok(t.includes('One Ultra week holds') && t.includes('Leaves out the owner\'s sessions.') && t.includes('Cap: 30%, then 55%.'), t);
  const full = SHARE();
  full.weeks.unshift({ week: '2026-08-31', evals: 8, tasks: 4, caps: [], lifted: 95, evals_cap: null, marks: [], note: 'n' });
  ok(/Typical ?\u224812% ?\u224824%/.test(flat(classed(evolutionPage(Object.assign(STORY(), { loop: full })), 'plans')[0])), 'the middle of the full weeks');
});
await test('Evolution without the loop\'s share keeps its four rows', () => {
  for (const loop of [undefined, null, { plans: [], weeks: [], words: {}, ratio: '' }]) eq(classed(evolutionPage(Object.assign(STORY(), { loop })), 'bars').length, 4, String(loop));
});
// --- two models on the same tasks (the owner, 2026-12-30) ------------------------------
const PAIRS = () => {
  const arm = (ap, at, bp, bt, call) => ({ a: { passed: ap, checks: at, runs: 3 }, b: { passed: bp, checks: bt, runs: 4 }, call });
  const shares = (oa, ob, wa, wb) => ({ without: { a: oa, b: ob }, with: { a: wa, b: wb } });
  const pair = (a, b, kind, rows) => ({ a, b, kind, names: { a: a.toUpperCase(), b: b.toUpperCase() }, tasks: 3, skills: 1, sections: 1, changed: 2, share: shares(0.4, 0.6, 0.931, 0.934),
    calls: {}, overall: {}, said: { title: a + ' and ' + b, over: '3 tasks from ' + a + ' and ' + b + '.', left: '2 more tasks changed.', without: 'Without: 1 of 3.', with: 'With: 2 of 3.' }, rows });
  const rows = [{ kind: 'guidance', id: 'sec', name: 'A section', share: shares(0.2, 0.9, 0.9, 0.7), tasks: [
    { task: 'task-one', without: arm(2, 12, 1400, 1600, 'b'), with: arm(12, 12, 8, 16, 'a') }, { task: 'task-two', without: arm(3, 12, 15, 16, 'few'), with: arm(10, 12, 13, 16, 'close') }] },
  { kind: 'skills', id: 'sk', name: 'sk', share: shares(0.5, 0.5, 1, 1), tasks: [{ task: null, without: arm(6, 12, 8, 16, 'close'), with: arm(12, 12, 16, 16, 'close') }] }];
  return { finding: 'The two pass about the same.', pairs: [pair('m2', 'n2', 'current', rows), pair('m1', 'm2', 'version', rows.slice(1)), pair('m1', 'n1', 'previous', rows.slice(1))],
    words: { title: 'Same tasks', note: 'Average share.', more: 'Where', heading: 'How much?', without: 'without it', with: 'with it', strip: 'Tasks', few: 'Too few runs', close: 'No clear difference', better: 'better', table: 'Every task', task: 'Task', how: ['Only shared tasks.', 'One in 20.'] } };
};
const pairsPage = (name, block) => renderRoute(doc(block === undefined ? {} : { model_pairs: block }), { name, id: null }, {});
await test('the front page leads with the models finding and draws two bars a pair, on one scale, without the older versions', () => {
  const node = pairsPage('summary', PAIRS());
  const t = flat(node);
  ok(t.includes('The two pass about the same.') && t.includes('Same tasks') && t.includes('Average share.'), t);
  ok(findAll(node, (n) => n.tag === 'a' && n.attrs.href === '#/models' && flat(n).trim() === 'Where').length === 1, 'a link to the fuller view');
  const groups = classed(node, 'mp');
  eq(groups.map((g) => findAll(g, (n) => n.tag === 'b' && !n.attrs.style).map((n) => flat(n).trim()).join('+')).join(','), 'M2+N2,M1+M2');
  eq(groups.map((g) => flat(classed(g, 'note')[0]).trim()).join(' '), '3 tasks from m2 and n2. 3 tasks from m1 and m2.', 'how many tasks each pair rests on');
  const bars = classed(groups[0], 'pb');
  eq(bars.map((b) => [b.children[0], b.children[2]].map((x) => flat(x).trim()).join(' ')).join(','), '40% 93%,60% 93%', 'the share without at one end, with at the other');
  eq(bars[1].attrs['data-tip'], 'N2: 60% without it, 93% with it');
  eq(findAll(bars[1], (n) => n.attrs && n.attrs.role === 'img')[0].attrs['aria-label'], bars[1].attrs['data-tip'], 'said aloud too');
  ok(!t.includes(STRINGS.keyWorse), 'no key for a drop where no bar drops');
});
await test('Models lists every pair, each target with a mark a task that says which model passed more, and every figure in a table', () => {
  const node = pairsPage('models', PAIRS());
  const t = flat(node);
  ok(t.includes('How much?') && t.includes('The two pass about the same.') && t.includes('Only shared tasks.') && t.includes('One in 20.'), t);
  eq(classed(node, 'mp').length, 3, 'the older versions are here');
  ok(t.includes('Without: 1 of 3.') && t.includes('With: 2 of 3.') && t.includes('2 more tasks changed.'), t);
  const row = findAll(node, (n) => n.tag === 'tr' && flat(n).includes('A section') && classed(n, 'wl').length)[0];
  const strips = classed(row, 'wl');
  eq(strips.map((x) => x.children.map((i) => i.attrs.class).join('+')).join(','), 'b+few,a+close');
  eq(strips[0].attrs['aria-label'], 'task-one: N2 better. task-two: Too few runs', 'never by the drawing alone');
  eq(strips[0].children[0].attrs['data-tip'], 'task-one: N2 better without it. M2: 2 of 12 checks (17%), N2: 1,400 of 1,600 checks (88%)');
  eq(findAll(row, (n) => n.tag === 'a')[0].attrs.href, '#/guidance/sec', 'to the target\'s own page');
  const down = classed(row, 'down');
  eq(down.length, 1, 'red only where the share is lower with it');
  eq(down[0].attrs['aria-label'], 'N2: 90% without it, 70% with it');
  eq(strips.length, 2);
  const cells = findAll(node, (n) => n.tag === 'tr' && flat(n).includes('task-one') && !classed(n, 'wl').length).map((r) => findAll(r, (n) => n.tag === 'td').map((n) => flat(n).trim().replace(/\s+/g, ' ')).join('|'));
  eq(cells.join('/'), 'task-one A section|2 of 12 3 runs|1,400 of 1,600 4 runs|N2 better|12 of 12 3 runs|8 of 16 4 runs|M2 better', 'the table view');
  ok(classed(node, 'wl').some((x) => x.attrs['aria-label'] === 'sk: No clear difference'), 'a task with no name goes by its target');
});
await test('equal shares are never drawn as a drop: a bar draws the percents it prints', () => {
  const block = PAIRS();
  block.pairs[0].share.without.a = 0.934; block.pairs[0].share.with.a = 0.931;
  eq(classed(classed(pairsPage('summary', block), 'mp')[0], 'down').length, 0);
});
await test('a document without the models block, or with none to compare, keeps both pages and shows no chart', () => {
  for (const block of [undefined, null]) {
    const front = pairsPage('summary', block);
    eq(classed(front, 'mp').length + classed(front, 'chart-title').length, 0, String(block));
    ok(flat(front).includes(STRINGS.frontLead), 'the rest of the front page stands');
    ok(flat(pairsPage('models', block)).includes(STRINGS.noCards), 'Models says there is nothing yet');
  }
});
await test('only the public builds carry the front page and the public views: the private page opens on Today and has a size cap', () => {
  const front = 'src/views/front.js';
  eq([PUBLIC_INPUTS, ARTIFACT_INPUTS, PRIVATE_INPUTS].map((x) => x.has(front)).join(','), 'true,true,false');
  for (const x of [PUBLIC_INPUTS, ARTIFACT_INPUTS]) ok(x.has('src/views/pairs.js'), 'both public builds have the Models list');
});
await test('every page writes the shared prefix once and keeps every rule', () => {
  const css = '.ex a,.ex b>.ex-c{color:red}@media print{.ex i{margin:0}}.host{x:y}.ex.dark u{c:d}';
  const nested = nestScope(css, '.ex');
  ok(nested.split('.ex ').length - 1 === 0 && nested.length <= css.length + 8, nested);
  for (const part of ['a,', '{color:red}', 'i{margin:0}', '.host{x:y}', 'u{c:d}']) ok(nested.includes(part), part + ' in ' + nested);
});

// --- the front page's stories (views/story.js, doc.tour) ------------------------
const TOUR_WORDS = { head: 'Mistakes become fixes. Only good ones stay.', lead: 'Pick one.', steps: ['Mistake', 'Fix', 'Eval', 'Verdict'], check_step: 'Does it work?', about: 'What an eval is.',
  task: 'The task', without: 'Without the fix', with: 'With the fix', replied: 'What it replied', attempts: 'Each square is one trial.',
  across: 'One of {tasks} tasks: {with} of {total} with the fix, {without} of {total_without} without.',
  field: 'Every skill and section', kinds_head: 'Three kinds', kinds_note: 'In this order.', models_head: 'Newer models',
  kinds: { check: { name: 'Hard check', text: 'It refuses.' }, skill: { name: 'Skill', text: 'It is opened.' }, guidance: { name: 'Guidance', text: 'It is read.' } },
  kept: 'kept', removed: 'removed', follow: 'Follow its story', sure: 'How sure is it?', spend_basis: 'What the guard charged. Measured:', evolution_basis: 'The measured use. Charged:', pages: { results: 'Which fixes work?', changes: 'What changed?', evolution: 'How did it change?', spend: 'What does it cost?', activity: 'What ran?' } };
const storyDoc = (over) => {
  const base = { mistake: { date: '2026-08-29', text: 'It went wrong.', quote: 'Link to it please.', url: 'https://github.com/o/r/commit/a' },
    fix: { date: null, text: null, quote: 'Link it.', url: 'https://github.com/o/r/blob/main/x.md' }, eval: null, before: null, after: null, verdict: 'It stays.', removal_url: null };
  const stories = [
    { ...base, id: 'links', tab: 'No links', kind: 'skill', subject: 'demo-skill', outcome: 'kept', eval: { fixture: 'fx', prompt: 'Write `a` update.', attempts: 8, attempts_without: 7,
      checks: [{ id: 'small', label: 'Small gain', with: 6, without: 5 }, { id: 'big', label: 'Big gain', with: 8, without: 1, of_without: 6 }], tasks: 3,
      all: { with: 41, without: 12, total: 48, total_without: 45 }, replies: null } },
    { ...base, id: 'upload', tab: 'Empty upload', kind: 'check', subject: 'c1', outcome: 'kept', mistake: { ...base.mistake, quote: null },
      before: { section: 'demo-section', text: 'The note alone: {with} of {total}, and {without} of {total_without}.', with: 20, without: 19, total: 30, total_without: 31 },
      after: 'It ran on {runs} uploads and blocked {blocked}.' },
    { ...base, id: 'gone', tab: 'No help', kind: 'skill', subject: 'left-long-ago', outcome: 'removed', removal_url: 'https://github.com/o/r/pull/9',
      eval: { fixture: 'fy', prompt: 'Do it.', attempts: 4, attempts_without: 4, checks: [{ id: 'one', label: 'Only check', with: 4, without: 4 }], tasks: 1, all: { with: 4, without: 4, total: 4, total_without: 4 }, replies: null } }];
  return Object.assign(ET_DOC(), { skills: [{ name: 'demo-skill', status: 'covered', runs: [] }], tour: { words: TOUR_WORDS, stories } }, over);
};
const byClass = (node, c) => findAll(node, (n) => n.attrs && typeof n.attrs.class === 'string' && n.attrs.class.split(' ').includes(c));
const storyPage = (id, over, name = 'summary', o = {}) => renderRoute(storyDoc(over), { name, id }, o);
const squaresOf = (node) => byClass(node, 'sqs').map((s) => s.children.filter((i) => i.attrs.class === 'on').length + '/' + s.children.length);

await test('a story with an eval draws one square a trial, and every count it shows is the data\'s', () => {
  const node = storyPage('links'), t = flat(node);
  const arms = byClass(node, 'arm');
  eq(arms.map((a) => a.attrs['data-k'] + ':' + squaresOf(a).join(',')).join(' '), 'without:1/6,5/7 with:8/8,6/8', 'the biggest gain first, each side out of its own attempts');
  for (const a of arms) for (const li of findAll(a, (n) => n.tag === 'li')) {
    const sq = byClass(li, 'sqs')[0], said = sq.attrs['aria-label'];
    eq(said.split(' of ').join('/'), squaresOf(li)[0], 'the words match the squares: ' + said);
    ok(flat({ ...li, children: li.children.filter((c) => c !== sq) }).includes(said), 'and the count is written out beside them');
  }
  ok(t.includes('One of 3 tasks: 41 of 48 with the fix, 12 of 45 without.'), 'every task pooled: ' + t);
  ok(!/[{}]/.test(t), 'no placeholder left');
  ok(t.indexOf('Eval') < t.indexOf('What an eval is.') && t.indexOf('What an eval is.') < t.indexOf('The task'), 'what an eval is comes first in its step');
  ok(byClass(node, 'rb').some((b) => b.attrs['aria-label'] === STRINGS.gainLine('41', '48', '12', '45')), 'the same pair as the range bar the other pages use');
  const keys = (n) => byClass(n, 'rbkey').flatMap((k) => findAll(k, (i) => i.tag === 'i')).map((i) => (i.attrs || {}).class || 'with').join();
  eq(keys(node), 'o,with', 'the key wears the bar\'s own colors');
  const worse = storyDoc(); worse.tour.stories[0].eval.all.with = 2;
  eq(keys(renderRoute(worse, { name: 'summary', id: 'links' }, {})), 'o,x', 'red when fewer passed with it');
});
await test('the switch is a pair of buttons that say which side shows, and it changes only that', () => {
  const node = storyPage('links');
  const tog = byClass(node, 'tog')[0], btns = findAll(tog, (n) => n.tag === 'button');
  eq(tog.attrs.role + ' ' + tog.attrs['aria-label'], 'group Eval');
  eq(btns.map((b) => b.attrs.type + ':' + b.attrs['data-k'] + ':' + b.attrs['aria-pressed']).join(), 'button:without:true,button:with:false', 'it opens without the fix');
  eq(byClass(node, 'arm').map((a) => a.attrs.class).join(), 'arm without,arm with off', 'both sides are in the page');
  const el = (k) => { const at = { 'data-k': k }; return { at, off: null, getAttribute: (n) => at[n], setAttribute: (n, v) => { at[n] = v; }, classList: { toggle(c, on) { el[k] = c + on; } } }; };
  const live = [el('without'), el('with')], arms = [el('without'), el('with')];
  const box = { querySelectorAll: (q) => (/button/.test(q) ? live : arms) };
  live[1].closest = () => box;
  btns[1].attrs.onclick({ currentTarget: live[1] });
  eq(live.map((b) => b.at['aria-pressed']).join(), 'false,true', 'pressing "with" turns it on');
  eq(el.without + ' ' + el.with, 'offtrue offfalse', 'and shows its side');
});
await test('a hard check\'s story has no switch: the note it replaced, then each week and each refusal', () => {
  const node = storyPage('upload'), t = flat(node);
  eq(byClass(node, 'tog').length + byClass(node, 'arm').length, 0, 'no eval, no switch');
  ok(t.includes('The note alone: 20 of 30, and 19 of 31.') && t.includes('It ran on 14 uploads and blocked 3.'), t);
  eq(byClass(node, 'looks').map((w) => squaresOf(w).join()).join(), '2/2,1/1', 'one square for each refusal, oldest week first');
  eq(byClass(node, 'looks')[0].attrs['aria-label'], 'Nov 2: ' + STRINGS.blockedOf('2', '9') + ', Nov 9: ' + STRINGS.blockedOf('1', '5'));
  const more = storyDoc(); more.hooks.checks[0].window_totals = { invocations: 40, blocked: 7 };
  ok(flat(renderRoute(more, { name: 'summary', id: 'upload' }, {})).includes('It ran on 14 uploads and blocked 3.'), 'the sentence counts what the bars draw, not the unnamed repos in the window totals');
});
await test('weekly bars are drawn in proportion to their counts', () => {
  const px = (node) => byClass(node, 'wb').map((n) => Number(/height:(\d+)px/.exec(n.attrs.style)[1]));
  eq(px(byClass(storyPage('upload'), 'looks')[0]).join(), '58,33', '9 and 5 ran');
  const d = storyDoc(); d.hooks.totals = { local: [['2026-10-19', 58], ['2026-10-26', 26], ['2026-11-02', 19]].map(([week, blocked]) => ({ week, invocations: 99, blocked })), ci: [] };
  const tile = byClass(renderRoute(d, { name: 'summary', id: null }, {}), 'weekbars').find((n) => !/looks/.test(n.attrs.class));
  const bars = px(tile).filter((n) => n > 0);
  eq(bars.join(), '58,26,19', 'the front page tile too, where the three were once drawn the same height');
});
await test('squares stand in even lines of at most 32', () => {
  const lines = (n) => {
    const d = storyDoc(); Object.assign(d.tour.stories[2].eval, { attempts: n, attempts_without: n });
    return /--n:(\d+)/.exec(byClass(renderRoute(d, { name: 'summary', id: 'gone' }, {}), 'sqs')[0].attrs.style)[1];
  };
  eq([4, 32, 33, 124].map(lines).join(), '4,32,17,31', 'never one square alone on a second line');
});
await test('the front page links the kit, and says what ACSI is once', () => {
  for (const over of [{}, { tour: undefined }]) {
    const node = storyPage(null, over);
    eq(hrefsIn(node).filter((u) => u === 'https://github.com/Adam-S-Daniel/acsi-kit').length, 1);
    eq(flat(node).includes(ACSI.what), 'tour' in over, 'the tour\'s lead says it already');
  }
});
await test('a story whose target has left links to its removal, and one whose target is here to its page', () => {
  const gone = hrefSet(hrefsIn(storyPage('gone'))), here = hrefSet(hrefsIn(storyPage('links')));
  ok(gone.has('https://github.com/o/r/pull/9') && !gone.has('#/skills/left-long-ago'), 'no link to a page that is not there');
  ok(here.has('#/skills/demo-skill') && hrefSet(hrefsIn(storyPage('upload'))).has('#/hooks/c1'));
  ok(flat(storyPage('gone')).includes(STRINGS.gainLine('4', '4', '4', '4')), 'one task: the count is said plainly, not as one of 1 tasks');
});
await test('replies, when the data has them, sit over their marks; null draws the counts alone', () => {
  const d = storyDoc();
  eq(byClass(renderRoute(d, { name: 'summary', id: 'links' }, {}), 'tick').length, 0);
  d.tour.stories[0].eval.replies = { date: '2026-12-01', model: 'claude-opus-5-5', without: { text: 'Waiting on a review.', passed: ['small'] }, with: { text: 'See https://github.com/o/r/pull/44 first.', passed: ['small', 'big'] } };
  const arms = byClass(renderRoute(d, { name: 'summary', id: 'links' }, {}), 'arm');
  eq(arms.map((a) => byClass(a, 'tick').map((n) => n.attrs['aria-label']).join('+')).join(' '), 'Missed+Passed Passed+Passed', 'a mark for each check, said in words');
  ok(flat(arms[0]).includes('Waiting on a review.') && flat(arms[0]).includes('What it replied (Claude Opus 5.5)'), flat(arms[0]));
  eq(findAll(arms[1], (n) => n.tag === 'code').map((n) => flat(n).trim()).join(), 'https://github.com/o/r/pull/44', 'an address in it stands out');
});
await test('the address names the story: an unknown one opens the first, and the picker marks the one shown', () => {
  const now = (node) => findAll(node, (n) => n.tag === 'a' && n.attrs['aria-current'] === 'true').map((n) => n.attrs.id + ' ' + n.attrs.href).join();
  eq(now(storyPage('gone')), 'pick-gone #/summary/gone');
  for (const id of [null, 'no-such-story']) eq(now(storyPage(id)), 'pick-links #/summary/links', String(id));
  eq(byClass(storyPage('gone'), 'next').map((n) => hrefsIn(n).join()).join(), '#/summary/links', 'the last leads back to the first');
  const pub = ['summary', 'results', 'changes', 'evolution', 'spend', 'activity'];
  eq(JSON.stringify(parseRoute('#/summary/gone', '', pub)), '{"name":"summary","id":"gone"}');
  for (const hash of ['#/method', '#/method/gone']) eq(JSON.stringify(parseRoute(hash, '', pub)), '{"name":"summary","id":null}', hash + ' on the public page, which has no such tab');
  eq(JSON.stringify(parsePrivate('#/method/gone', '')), '{"name":"moved","id":"#/summary/gone"}', 'the dashboard sends its old story links to the Explorer');
});
await test('a document with no tour still draws a front page', () => {
  for (const over of [{ tour: undefined }, { tour: null }, { tour: { words: TOUR_WORDS, stories: [] } }]) {
    const node = storyPage(null, over), t = flat(node);
    eq(flat(findAll(node, (n) => n.tag === 'h1')[0]).replace(/ ([,.])/g, '$1').trim(), STRINGS.frontHeadNone);
    ok(t.includes(STRINGS.frontLead) && t.includes(STRINGS.fieldHeading) && t.includes(STRINGS.frontFigures), t);
    eq(byClass(node, 'picks').length + byClass(node, 'steps').length, 0, 'no empty picker');
  }
});
await test('each page opens with the question it answers and ends with the word list', () => {
  for (const [name, lead] of [['skills', 'results'], ['models', 'results'], ['changes', 'changes'], ['evolution', 'evolution'], ['spend', 'spend'], ['activity', 'activity']]) {
    ok(byClass(storyPage(null, {}, name), 'lead').map((n) => flat(n).trim()).includes(TOUR_WORDS.pages[lead]), name);
  }
  for (const [name, id] of ET_ROUTES.concat([['evolution', null]])) {
    const feet = byClass(storyPage(id, {}, name), 'foot');
    eq(feet.length, 1, name); ok(flat(feet[0]).includes(STRINGS.glossaryHeading), name + ' has the word list');
  }
});
await test('choosing a label says its rule under the filter', () => {
  const node = labelFilter([{ chip: 'helps' }, { chip: 'worse' }], undefined, undefined, undefined, STRINGS.chipRules);
  const line = byClass(node, 'rule')[0];
  eq(line.attrs['aria-live'] + '|' + flat(line), 'polite|', 'silent until one is chosen');
  const btn = findAll(node, (n) => n.tag === 'button')[1], said = {}, self = { getAttribute: () => 'helps', setAttribute() {} };
  self.parentNode = { querySelectorAll: () => [self] };
  self.closest = (q) => (q === '.seg' ? { nextElementSibling: said } : { querySelectorAll: () => [] });
  btn.attrs.onclick({ currentTarget: self });
  eq(said.textContent, STRINGS.chipRules.helps);
  const bare = labelFilter([{ chip: 'helps' }, { chip: 'worse' }]);
  eq(byClass(bare, 'rule').length, 0, 'a list with no rules leaves no empty line');
  self.closest = () => ({ querySelectorAll: () => [] });
  findAll(bare, (n) => n.tag === 'button')[1].attrs.onclick({ currentTarget: self });
});
await test('what base.css and strings.js mark @public stays out of the private page, which has no use for it', async () => {
  const priv = await buildPrivatePage(), pub = await buildPublicPage();
  for (const p of [STRINGS.frontHeadNone, STRINGS.fieldHeading, '.field a.col']) ok(pub.includes(p) && !priv.includes(p), p);
  ok(!/\.field(Line|Aria|Heading|Note)\b|\.front(HeadNone|Lead)\b|@(public|end)\b/.test(priv), 'and nothing there asks for it');
});
const pullWhy = (title) => changeRows(doc({ generated_at: '2026-11-12T00:00:00Z', removed_skills: [{ name: 'old-skill', date: '2026-11-05' }],
  activity: { pulls: title ? [PULL(1, title, 'retire-skill/old-skill')] : [] } })).find((r) => r.subject === 'old-skill').why;
await test('the upload story says blocked and ran, as the other pages do', () => {
  const t = flat(storyPage('upload'));
  eq(STRINGS.story.ran + ', ' + STRINGS.story.blocked, 'Ran, One blocked');
  ok(t.includes('Ran') && t.includes('One blocked') && !/looked at|refused [0-9]|One refused/i.test(t), t);
});
await test('cost and evolution each say which figure they show and link the other', () => {
  const spend = { generated_at: '2026-11-12T01:00:00Z', weeks: [{ week: '2026-11-09', run_points: 1, scheduled_points: 1 }], rates: RATES };
  for (const [page, other, over] of [['spend', 'evolution', { spend }], ['evolution', 'spend', { evolution: Object.assign(STORY(), { loop: SHARE() }) }]]) {
    const d = Object.assign(storyDoc(), over);
    const node = renderRoute(d, { name: page, id: null }, {});
    const line = byClass(node, 'note').find((n) => flat(n).includes(TOUR_WORDS[page + '_basis']));
    ok(line, page + ' says it');
    eq(hrefsIn(line).join(), '#/' + other);
    ok(flat(line).includes(STRINGS.groups[other]), 'and names the other page');
    ok(!findAll(node, (n) => n.tag === 'details').some((f) => flat(f).includes(TOUR_WORDS[page + '_basis'])), 'outside every fold');
  }
});
await test('the page of an item with a story links back to it', () => {
  const links = (node) => hrefsIn(node).filter((u) => /^#\/(summary|method)\//.test(u)).join();
  eq(links(storyPage('demo-skill', {}, 'skills')), '#/summary/links');
  eq(links(storyPage('c1', {}, 'hooks')), '#/summary/upload');
  eq(links(storyPage('left-long-ago', {}, 'skills')), '#/summary/gone', 'a removed item too, where Changes links');
  eq(links(storyPage('demo-skill', { tour: undefined }, 'skills')), '', 'no tour, no link');
  eq(links(storyPage('demo-section', {}, 'guidance')), '', 'no story about it, no link');
});
await test('an item with a verdict is not asked how close one is', () => {
  const head = (verdict) => flat(storyPage('demo-skill', { skills: [{ name: 'demo-skill', status: 'covered', runs: [], verdict, confidence: { helps: 0.99, cells: [{ model: 'model-a', pairs: 3, gain: 10, low: 2, high: 20 }] } }] }, 'skills'));
  for (const v of ['keep', 'retire']) ok(head(v).includes(TOUR_WORDS.sure) && !head(v).includes(STRINGS.confHeading), v);
  ok(head('insufficient').includes(STRINGS.confHeading) && !head('insufficient').includes(TOUR_WORDS.sure), 'none yet');
  ok(head('keep').includes('Likely range of the gain'), 'the chart says its bars are a likely range');
});
await test('a removal says which kind it was where the pull request title tells', () => {
  eq(pullWhy('Remove skill old-skill: its eval verdict is retire'), STRINGS.changeWhy.removeNoBenefit);
  eq(pullWhy('Remove a/old-skill: retire verdict (skills-evals#70)'), STRINGS.changeWhy.removeNoBenefit);
  eq(pullWhy('Remove a/old-skill: unused (removal policy)'), STRINGS.changeWhy.removeUnused);
  eq(pullWhy(null), STRINGS.changeWhy.removeSkill, 'no title to read: both are named');
});
await test('data built before these words draws no empty line or link', () => {
  const words = { ...TOUR_WORDS };
  for (const k of ['follow', 'sure', 'spend_basis', 'evolution_basis']) delete words[k];
  const tour = { words, stories: storyDoc().tour.stories };
  eq(hrefsIn(storyPage('demo-skill', { tour }, 'skills')).filter((u) => u.startsWith('#/summary')).join(), '');
  ok(flat(storyPage('demo-skill', { tour, skills: [{ name: 'demo-skill', status: 'covered', runs: [], verdict: 'keep' }] }, 'skills')).includes(STRINGS.confHeading), 'the old heading');
  const node = renderRoute(Object.assign(storyDoc({ tour }), { evolution: Object.assign(STORY(), { loop: SHARE() }) }), { name: 'evolution', id: null }, {});
  ok(!hrefsIn(node).includes('#/spend'), 'no bare link to Cost');
});
// --- the dashboard keeps only what the public explorer does not show -------------------------
const AT = EXPLORER_AT;
const NOW_SPLIT = Date.parse('2026-11-12T21:00:00Z');
const privDoc = (over) => mergePrivate(doc(Object.assign({ generated_at: '2026-11-12T19:00:00Z', newest_run: '2026-11-12T15:00:00Z',
  skills: [{ name: 'public-skill', status: 'covered', verdict: 'keep', runs: [] }], guidance: { sections: [{ id: 'public-section', verdict: 'keep', runs: [] }] } }, over || {})),
{ skills: [{ name: 'secret-skill', status: 'covered', description: 'Keeps a secret. More.', runs: [] }, { name: 'untested-skill', status: 'skipped', description: 'Not yet.' }], evals: { runs: [], bare_runs: [] } });
const page = (route, tables, d) => renderPrivate(d || privDoc(), typeof route === 'string' ? parsePrivate(route, '') : route,
  { ext: makeExt(fakeDash(Object.assign({ refresh: REFRESH(AT) }, tables || {})), { now: () => NOW_SPLIT }) });
const words = (node) => textOf(aboveFoot(node)).replace(/\s+/g, ' ').replace(/ ([.,])/g, '$1');
const links = (node) => findAll(aboveFoot(node), (n) => n.tag === 'a').map((n) => n.attrs.href);
const sectionOf = (node, heading) => findAll(node, (n) => (n.tag === 'section' || n.tag === 'details') && n.children.some((c) => c && (c.tag === 'h2' || c.tag === 'summary') && textOf(c).trim() === heading))[0];
const USE = [{ kind: 'skill', name: 'shared-skill', repo: 'o/alpha', week: '2026-11-02', surface: 'local', invocations: 5, sessions: 3, blocked: 0, overridden: 0 },
  { kind: 'skill', name: 'shared-skill', repo: 'o/beta', week: '2026-11-09', surface: 'local', invocations: 1, sessions: 1, blocked: 0, overridden: 0 }];
const ACTIVITY_TABLES = () => ({
  standing_yes: okData([{ id: 'r1', day: '2026-11-12', date: 'Nov 12', thread: 'T', what: 'merged a bump', links: [] }]),
  routines: okData([{ name: 'Task one', what: 'w', schedule: 'Daily', last_run: null, health: 'OK', link: null, lane: 'meter', in_loop: true, points_per_run: 0.5, points_per_week: 3.5, runs_per_week: 7 }]),
  checkins: okData([{ id: 'c', when: '2026-11-13T10:00:00Z', what: 'look again' }]),
  run_stream: okData([{ key: 'k1', at: '2026-11-12T10:00:00Z', kind: 'workflow', source: 's', name: 'Console run', title: 'Console run', state: 'Failed', duration_s: 5, link: null }]),
  open_prs: okData([{ repo: 'o/r', number: 1, title: 'Live open PR', url: 'https://github.com/o/r/pull/1', checks: 'ok', author: 'a', labels: '', created_at: '2026-11-11T00:00:00Z' }]),
  open_issues: okData([{ repo: 'o/r', number: 2, title: 'Live issue', url: 'https://github.com/o/r/issues/2', labels: '', updated_at: '2026-11-11T00:00:00Z' }]),
  eval_ingests: okData([{ run_id: 'saved-run-1', ingested_at: '2026-11-12T10:00:00Z', url: null }]),
  threads: okData([{ title: 'A live thread', state: 'Working', last_active: '2026-11-12T10:00:00Z', link: null }])
});

await test('split, Today: the waiting list, attention, task health, allowance, coming up, data times, due count and stale banner stay', () => {
  const tables = { waiting: okData([{ id: 'w', item: 'Waiting thing', why: 'why', where: 'here', since: '2026-11-11T10:00:00Z' }]),
    half_built_issues: okData([{ key: 'k', state: 'open', kind: 'broken', severity: 'low', title: 'Broken thing', url: 'https://github.com/o/r/issues/3', repo: 'o/r' }]),
    routines: ACTIVITY_TABLES().routines, checkins: ACTIVITY_TABLES().checkins, eval_allowance: SNAP_OK(), budget: BUDGET };
  const t = words(page('#/needs', tables));
  for (const w of ['Waiting thing', 'Needs attention', 'Broken thing', 'scheduled tasks healthy', 'Evals this week', 'Coming up', 'look again', 'Data Refreshed Nov 12', 'Newest eval run']) ok(t.includes(w), w + ': ' + t);
  eq(makeExt(fakeDash(tables)).due(), 1);
  ok(words(page('#/needs', Object.assign({ refresh: okData([{ refreshed_at: '2026-11-01T00:00:00Z', refresh_every_hours: 24, explorer_url: AT }]) }, tables))).includes('a refresh did not land'), 'the stale banner');
});
await test('split, Today: alerts and groups about a public check, skill, section or the changes page link to the Explorer; a private skill stays here', () => {
  const alert = (name, subject) => ({ kind: 'retire', name, subject, text: 'due for removal' });
  const d = privDoc({ alerts: [alert('public-skill', 'skill'), alert('public-section', 'guidance'), alert('secret-skill', 'skill')],
    fixture_queue: { findings: Array.from({ length: 4 }, (_, i) => ({ finding_id: 'f' + i, kind: 'broken', severity: 'high', subject: 's' + i, url: 'https://github.com/o/r/tree/main/x' })) } });
  const hrefs = hrefSet(links(page('#/needs', {}, d)));
  for (const h of [AT + '#/skills/public-skill', AT + '#/guidance/public-section', AT + '#/changes', '#/skills/secret-skill']) ok(hrefs.has(h), h + ' in ' + [...hrefs].join(' '));
  ok(!hrefs.has('#/skills/public-skill') && !hrefs.has('#/changes'), 'no local link to a page that moved');
  const many = (subject) => privDoc({ alerts: Array.from({ length: 4 }, (_, i) => alert('x' + i, subject)) });
  ok(hrefSet(links(page('#/needs', {}, many('skill')))).has(AT + '#/skills'), 'a folded skill group');
  ok(hrefSet(links(page('#/needs', {}, many('guidance')))).has(AT + '#/guidance'), 'a folded guidance group');
});
await test('split, Today: the latest changes and three figures are gone, and one line links the Explorer\'s Changes page', () => {
  const node = page('#/needs', {}, privDoc({ activity: { fetched_at: '2026-11-12T17:00:00Z', since: '2026-10-29T17:00:00Z', repos: [], issues: [], runs: [], pulls: [PULL(1, 'Remove skill gone: unused', 'retire-skill/gone')] } }));
  const t = words(node);
  ok(!t.includes(STRINGS.frontLately) && !t.includes(STRINGS.frontFigures) && !t.includes('Remove skill gone'), t);
  eq(t.split(P.todayLead).length - 1, 1, 'one line');
  ok(t.includes('The latest changes are on the Changes page of the ACSI Explorer.'), t);
  eq(links(node).filter((h) => h === AT + '#/changes').length, 1);
});
await test('split, Today: what Claude did on its own stays short, and its "All N" link goes to Activity', () => {
  const rows = Array.from({ length: 8 }, (_, i) => ({ id: 'r' + i, date: 'Nov 12', thread: 'T', what: 'step ' + i, links: [] }));
  const node = page('#/needs', { standing_yes: okData(rows) });
  const t = words(node);
  ok(t.includes('step 5') && !t.includes('step 6'), 'six rows');
  const all = findAll(node, (n) => n.tag === 'a' && textOf(n).trim() === P.syAll(8))[0];
  eq(all.attrs.href, '#/activity');
  const none = words(page('#/needs', { standing_yes: okData([{ id: 'missing', date: null, thread: null, what: 'Nothing logged yet', links: [] }]) }));
  ok(none.includes('Nothing logged yet') && !none.includes(P.syAll(1)), 'a row that says there is none is not counted');
});
await test('split, Activity: the standing-yes panel, tasks with their cost, check-ins, the run console, PRs and issues, saved eval runs and threads', () => {
  const t = words(page('#/activity', ACTIVITY_TABLES()));
  for (const w of [P.syH, 'merged a bump', 'Task one', '\u22483.5 points', 'look again', 'Console run', 'Live open PR', 'Live issue', 'saved-run-1', 'A live thread']) ok(t.includes(w), w + ': ' + t);
});
await test('split, Activity: a panel with no data hides, and the public document\'s runs, PRs and issues never stand in', () => {
  const d = privDoc({ activity: { fetched_at: '2026-11-12T17:00:00Z', since: '2026-10-29T17:00:00Z', repos: [],
    runs: [{ repo: 'o/r', workflow: 'Public run', title: 'Public run', conclusion: 'failure', created_at: '2026-11-10T00:00:00Z' }],
    pulls: [PULL(1, 'Public pull', 'x')], issues: [{ repo: 'o/r', number: 9, title: 'Public issue', updated_at: '2026-11-10T00:00:00Z' }] } });
  const t = words(page('#/activity', { checkins: okData([{ id: 'none' }]), run_stream: okData([{ key: 'none' }]), open_prs: okData([]), threads: { status: 'loading' } }, d));
  ok(!/Public run|Public pull|Public issue/.test(t), t);
  for (const h of [P.routinesTable, P.checkinsHeading, P.runsHeading, P.prsHeading, P.issuesHeading, P.ingestsHeading, P.threadsHeading]) ok(!t.includes(h), h + ' hides');
  ok(t.includes(P.activityEmpty), t);
});
await test('split, Private use and cost: cost and benefit, by week, development spend and building into decisive', () => {
  const week = { week: '2026-11-09', run_count: 1, run_points_est: 1, sched_points: 1, total_points: 2, api_usd: 1, changes: 0, real_work_reach: 0, owner_messages: 0 };
  const d = privDoc({ spend: { rates: RATES }, skills: [{ name: 'a', status: 'covered', run_utility: [{ class: 'decisive', date: '2026-11-09', runs: 3, cost_usd: 1 }] }] });
  const node = page('#/private', { cost_benefit_summary: okData([{ key: 'k', label: 'Loop measure', value: 1 }, { key: 'd', group: 'development', label: 'Development measure', value: 2 }]), cost_benefit_weeks: okData([week]) }, d);
  const t = words(node);
  for (const w of [P.costHeading, 'Loop measure', P.costByWeek, P.devHeading, 'Development measure', P.conversionHeading]) ok(t.includes(w), w + ': ' + t);
  ok(textOf(sectionOf(node, P.devHeading)).includes('Development measure') && !textOf(sectionOf(node, P.devHeading)).includes('Loop measure'), 'development apart');
  eq(findAll(node, (n) => n.tag === 'h1').map((n) => textOf(n).trim()).join(), 'Private use and cost');
});
await test('split, Private use and cost: use in every repo, by week and the sources', () => {
  const node = page('#/private', { usage_rows: okData(USE), usage_sources: okData([{ file: 'counts.json', surface: 'local', scope: 'laptop', from: '2026-11-01T00:00:00Z', to: '2026-11-12T00:00:00Z', scanned: 4, generated_at: '2026-11-12T00:00:00Z' }]) });
  ok(textOf(sectionOf(node, P.useHeading)).includes('shared-skill'), 'every repo');
  ok(textOf(sectionOf(node, P.byWeekHeading)).includes('local'), 'by week');
  ok(textOf(sectionOf(node, P.sourcesHeading)).includes('counts.json'), 'sources');
});
await test('split, use by repo: the Repos cell opens to each repo\'s uses and last week seen', () => {
  const node = page('#/private', { usage_rows: okData(USE) });
  const cell = findAll(sectionOf(node, P.useHeading), (n) => n.tag === 'td' && n.attrs['data-label'] === P.colRepos)[0];
  const open = findAll(cell, (n) => n.tag === 'details')[0];
  eq(textOf(open.children[0]).trim(), '2', 'the count opens it');
  const rows = findAll(open, (n) => n.tag === 'li').map((n) => textOf(n).replace(/\s+/g, ' ').trim());
  eq(rows.length, 2);
  ok(/^o\/alpha: 3 uses, last week of .*Nov 2/.test(rows[0]) && /^o\/beta: 1 use, last week of .*Nov 9/.test(rows[1]), rows.join(' | '));
});
await test('split, Models: a fold lists each model, its role and why from the roster dataset', () => {
  const node = page('#/private', { roster: okData([{ model: 'Model One', id: 'model-1', role: 'Tested', status: 'In use', why: 'Because it is new.', link: 'https://github.com/o/r/pull/5' },
    { model: 'Model Two', id: 'model-2', role: 'Judge', status: 'Dropped Nov 1', why: 'It was slow.', link: '' }]) });
  const fold = sectionOf(node, P.modelsHeading);
  eq(fold.tag, 'details');
  const t = textOf(fold).replace(/\s+/g, ' ');
  for (const w of ['Model One', 'Tested', 'Because it is new.', 'Model Two', 'Judge', 'Dropped Nov 1', 'It was slow.']) ok(t.includes(w), w + ': ' + t);
  eq(findAll(fold, (n) => n.tag === 'a').map((n) => n.attrs.href).join(), 'https://github.com/o/r/pull/5');
});
await test('split, private skills: a list on Private use and cost, and only a private skill opens a page here', () => {
  const list = sectionOf(page('#/private'), P.privateSkills);
  const t = textOf(list);
  ok(t.includes('secret-skill') && t.includes('untested-skill') && !t.includes('public-skill'), t);
  ok(hrefSet(findAll(list, (n) => n.tag === 'a').map((n) => n.attrs.href)).has('#/skills/secret-skill'), 'it links the page');
  const own = page('#/skills/secret-skill');
  eq(findAll(own, (n) => n.attrs.class === 'badge private').map((n) => textOf(n).trim()).join(), STRINGS.privateBadge);
  ok(words(own).includes('Keeps a secret.') && hrefSet(links(own)).has('#/private'), 'the page, with its way back');
  ok(words(page('#/skills/untested-skill')).includes(STRINGS.subjectUntested), 'an untested private skill has its page too');
  const pub = page('#/skills/public-skill');
  ok(words(pub).includes(P.movedText), words(pub));
  eq(links(pub).join(), AT + '#/skills/public-skill');
  const waiting = renderPrivate(doc(), parsePrivate('#/skills/secret-skill', ''), { ext: makeExt(fakeDash({ explorer_private: { status: 'loading' } })) });
  ok(words(waiting).includes(P.loadingPrivate) && !words(waiting).includes(P.movedText), 'while the private results load, nothing is claimed');
});
await test('split, search: pull requests, issues and private skills only, and the placeholder says so', () => {
  const d = privDoc({ activity: { pulls: [PULL(7, 'needle public pull', 'x')], issues: [] } });
  const dash = fakeDash({ refresh: REFRESH(AT), open_prs: ACTIVITY_TABLES().open_prs, merged_prs: ACTIVITY_TABLES().open_prs, open_issues: ACTIVITY_TABLES().open_issues });
  // The titles of the results, not the page: its heading repeats what was typed.
  const find = (text) => findAll(renderPrivate(d, { name: 'needs', id: null }, { ext: makeExt(dash), search: { text, registry: '', verdict: '', model: '', stakes: '' } }),
    (n) => n.tag === 'td' && n.attrs.class === 'name').map((n) => textOf(n).replace(/\s+/g, ' ').trim());
  eq(find('live open').length, 1, 'a pull request in two datasets shows once');
  ok(find('secret').some((x) => x.startsWith('secret-skill')), 'a private skill');
  ok(find('live issue').some((x) => x.startsWith('Live issue')), 'an issue');
  for (const q of ['public-skill', 'public-section', 'needle']) eq(find(q).join(), '', q + ' is not searched here');
  eq(P.searchPlaceholder, 'PRs, issues, private skills');
  eq(P.searchLabel, 'Search pull requests, issues and private skills');
  const src = fs.readFileSync(path.join(EXPLORER, 'src', 'entries', 'private.js'), 'utf8');
  ok(/searchPlaceholder: P\.searchPlaceholder/.test(src) && /searchLabel: P\.searchLabel/.test(src), 'the entry uses them');
});
await test('split, tabs: Today, Activity, Private use and cost, Setup', () => {
  eq(TABS.map((g) => P.tabs[g]).join(' | '), 'Today | Activity | Private use and cost | Setup');
  eq(['needs', 'activity', 'private', 'setup', 'skills', 'moved'].map(tabOf).join(), 'needs,activity,private,setup,private,');
});
const SETUP_ROWS = (json) => {
  const piece = (what, state, extra) => Object.assign({ what, state, optional: false, where: 'x in example-repo', detail: 'Found', at: null, url: null }, extra);
  const row = (id, state, pieces, extra) => Object.assign({ id, title: 'Part ' + id, what: 'Does ' + id + '.', group: 'Stage one', group_about: 'About it.', optional: false, state, needs: [], guide: null, pieces }, extra);
  const rows = [row('a', 'in', [piece('Repo', 'in', { url: 'https://github.com/example-owner/r' }), piece('Spare', 'missing', { optional: true })]),
    row('b', 'part', [piece('Key', 'missing', { url: 'javascript:alert(1)' }), piece('Flow', 'in'), piece('Gate', 'unknown')], { needs: ['a'], guide: 'x.md#y' }),
    row('c', 'none', [piece('Task', 'missing')], { optional: true, group: 'Stage two' })];
  return json ? rows.map((r) => Object.assign({}, r, { pieces: JSON.stringify(r.pieces), needs: JSON.stringify(r.needs) })) : rows;
};
await test('setup: every component, its pieces and states, read from nested cells or JSON text', () => {
  for (const json of [false, true]) {
    const node = page('#/setup', { setup: okData(SETUP_ROWS(json)) });
    const t = words(node);
    ok(t.includes('1 of 3 components are in place') && t.includes('The rest: 1 partly set up, 1 not set up.'), t.slice(0, 400));
    const byId = new Map(findAll(node, (n) => n.tag === 'details' && /^part-/.test(n.attrs.id || '')).map((n) => [n.attrs.id, n]));
    eq(Array.from(byId.keys()).join(), 'part-a,part-b,part-c', 'setup order');
    eq(['a', 'b', 'c'].map((k) => (byId.get('part-' + k).attrs.open ? 'open' : 'shut')).join(), 'shut,open,shut', 'only what needs work starts open');
    ok(words(byId.get('part-a')).includes('1 of 1 piece') && words(byId.get('part-a')).includes('Used by Part b'), 'an optional piece is not counted: ' + words(byId.get('part-a')));
    ok(words(byId.get('part-b')).includes("Gate: can't tell") && words(byId.get('part-b')).includes('Needs Part a'), words(byId.get('part-b')));
    const signs = (k) => findAll(byId.get('part-' + k), (n) => n.tag === 'i').map((n) => n.attrs.class).join();
    ok(!signs('a').includes('missing') && !signs('c').includes('missing'), 'an optional thing nobody set up is not drawn as a fault');
    ok(signs('b').includes('ps missing') && signs('b').includes('ps unknown'), signs('b'));
    eq(findAll(node, (n) => n.tag === 'a').map((n) => n.attrs.href).filter((u) => u.startsWith('javascript')).length, 0, 'only known hosts are linked');
    ok(links(byId.get('part-b')).some((u) => u.endsWith('/blob/main/docs/x.md#y')), 'the way to set it up');
  }
  ok(words(page('#/setup')).includes(P.setupEmpty), 'nothing is claimed before the list loads');
});
await test('split, old addresses: a moved page links the same address on the Explorer', () => {
  for (const [hash, to] of [['#/hooks/x', '#/hooks/x'], ['#/hooks', '#/hooks'], ['#/skills', '#/skills'], ['#/guidance', '#/guidance'], ['#/guidance/a%20b', '#/guidance/a%20b'], ['#/models', '#/models'],
    ['#/changes', '#/changes'], ['#/changes/removed', '#/changes/removed'], ['#/evolution', '#/evolution'], ['#/summary', '#/summary'], ['#/summary/s', '#/summary/s'],
    ['#/method', '#/summary'], ['#/method/s', '#/summary/s'], ['#/loop', '#/changes'], ['#loop', '#/changes'], ['#evals', '#/skills'], ['#/removed', '#/changes/removed']]) {
    const route = parsePrivate(hash, '');
    eq(route.name, 'moved', hash);
    const node = page(hash);
    ok(words(node).includes('This moved to the ACSI Explorer.'), hash);
    eq(links(node).join(), AT + to, hash);
  }
  eq(links(page(parsePrivate('', '?subject=guidance'))).join(), AT + '#/guidance');
  for (const hash of ['#/spend', '#spend', '#impact', '#/impact', '#costbenefit', '#/costbenefit', '#/private']) eq(parsePrivate(hash, '').name, 'private', hash);
  for (const hash of ['#overview', '#/needs', '', '#/nowhere', '#nowhere']) eq(parsePrivate(hash, '').name, 'needs', hash);
  for (const hash of ['#cleanup', '#work', '#routines', '#console', '#decisions', '#/ops', '#/activity']) eq(parsePrivate(hash, '').name, 'activity', hash);
});
await test('split, explorer_url: linked when https, plain words and one line when null, never another scheme', () => {
  const at = (url) => { const dash = fakeDash({ refresh: REFRESH(url) }); return { url: explorerUrl(dash), ext: makeExt(dash, { now: () => NOW_SPLIT }) }; };
  eq(at(AT).url, AT);
  const linked = barLink(at(AT).ext);
  eq(textOf(linked).trim(), 'Results are in the ACSI Explorer');
  eq(findAll(linked, (n) => n.tag === 'a')[0].attrs.href, AT);
  for (const name of ['needs', 'activity', 'private', 'setup']) ok(!words(page({ name, id: null })).includes(P.unlinked), name);
  for (const bad of [null, 'http://example.com/', 'javascript:alert(1)', 'https://a b/', '', undefined]) {
    const { url, ext } = at(bad);
    eq(url, null, String(bad));
    eq(textOf(barLink(ext)).trim(), 'Results are in the ACSI Explorer');
    eq(findAll(barLink(ext), (n) => n.tag === 'a').length, 0, 'plain text');
    for (const route of [parsePrivate('#/needs', ''), parsePrivate('#/activity', ''), parsePrivate('#/private', ''), parsePrivate('#/hooks/x', '')]) {
      const node = renderPrivate(privDoc({ alerts: [{ kind: 'retire', name: 'public-skill', subject: 'skill', text: 'due' }] }), route, { ext });
      eq(words(node).split(P.unlinked).length - 1, 1, route.name + ' says it once');
      ok(findAll(node, (n) => n.tag === 'a').every((n) => /^(#\/(needs|activity|private)$|#\/skills\/(secret|untested)-skill$|https:\/\/github\.com\/)/.test(n.attrs.href || '')), route.name + ' has no broken link: ' + findAll(node, (n) => n.tag === 'a').map((n) => n.attrs.href).join(' '));
    }
  }
  ok(/config\/site\.json/.test(P.unlinked) && /explorer_url/.test(P.unlinked), 'it says where to set it');
  const loading = fakeDash({});
  eq(explorerUrl(loading), undefined);
  ok(!words(renderPrivate(doc(), { name: 'needs', id: null }, { ext: makeExt(loading) })).includes(P.unlinked), 'before the refresh row loads, no claim');
});
await test('split: a link to an explorer on claude.ai uses a plain #name, which the explorer opens at the same page', () => {
  const all = Object.keys(ROUTE_GROUPS);
  const routes = [hashFor('changes'), hashFor('changes', 'removed'), hashFor('hooks'), hashFor('hooks', 'pr-tldr'), hashFor('skills', 'rename-pdfs'), hashFor('guidance', 'security'), hashFor('models'), hashFor('spend')];
  for (const hash of routes) {
    const plain = plainHash(hash);
    ok(/^#[A-Za-z0-9-]+$/.test(plain), plain);
    eq(JSON.stringify(parseRoute(plain, '', all)), JSON.stringify(parseRoute(hash, '', all)), plain);
  }
  eq(plainHash(''), '');
  eq(plainHash(hashFor('hooks', 'a_b.c')), '#hooks', 'an id with no plain form opens its list');
  eq(JSON.stringify(parseRoute('#nothing-here', '', all)), '{"name":"summary","id":null}');
  const href = (base) => outLink(base, '#/skills/rename-pdfs', 'x').attrs.href;
  eq(href('https://claude.ai/artifact/abc'), 'https://claude.ai/artifact/abc#skills-rename-pdfs');
  eq(href('https://example.com/evals/'), 'https://example.com/evals/#/skills/rename-pdfs', 'a website keeps its routes');
});
await test('split: the private bundle carries none of the public views', async () => {
  const out = Object.values((await bundleResult('private.js', { minifySyntax: true, minifyWhitespace: false, minifyIdentifiers: false })).metafile.outputs)[0].inputs;
  const carried = Object.keys(out).filter((k) => out[k].bytesInOutput > 0);
  for (const view of ['page', 'front', 'whole', 'coverage', 'hooks', 'evolution', 'impact', 'pairs', 'roster', 'summary', 'trending']) ok(!carried.includes('src/views/' + view + '.js'), view);
  ok(!carried.includes('src/entries/shared.js'), 'not the public export list');
});
await test('split: the public bundle carries none of the private page\'s words', () => {
  const held = stringsIn(publicJs);
  for (const t of [P.toExplorer, P.tabs.private, 'explorer_url', 'This moved to the ACSI Explorer.', P.unlinked, P.todayLead]) ok(!held.some((x) => x.includes(t)), t);
});
for (const f of failures) console.log('FAIL ' + f);
console.log(passed + ' passed, ' + failures.length + ' failed');
process.exit(failures.length ? 1 : 0);
