'use strict';
// Tests for tool/index.html: plain Node, no dependencies, no network.
// Run: node tool/test/run.js   (exits nonzero on any failure)

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const TOOL = path.resolve(__dirname, '..');
const REPO = path.resolve(TOOL, '..');
const PAGE = path.join(TOOL, 'index.html');
/* The page under test is built here from explorer/test/display.test.json (zone
   America/New_York, an invented repo list), not read from tool/index.html, so
   no test depends on the zone or repos the checkout committed; explorer's own
   suite checks that the committed page matches a build of the committed file. */
const DISPLAY_TEST = path.join(REPO, 'explorer', 'test', 'display.test.json');
const DATA_REPO = JSON.parse(fs.readFileSync(DISPLAY_TEST, 'utf8')).issue_repos[0];
const html = require('child_process').execFileSync(process.execPath, ['--input-type=module', '-e',
  "const { buildPublicPage } = await import(process.argv[1]); process.stdout.write(await buildPublicPage(process.argv[2]));",
  require('url').pathToFileURL(path.join(REPO, 'explorer', 'build.js')).href, DISPLAY_TEST], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });

function loadPage() {
  const scripts = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script\b[^>]*>/gi)].map((m) => m[1]);
  if (scripts.length !== 1) throw new Error('expected exactly one inline <script>, found ' + scripts.length);
  const sandbox = { module: { exports: {} }, URL, URLSearchParams, Intl, console, Date, Math, JSON };
  vm.runInNewContext(scripts[0], sandbox, { filename: 'index.html' });
  return sandbox.module.exports;
}

const P = loadPage();
/* The Skills or Guidance list and every subject's own page, as text: what the
   list's cards once held now lives on each subject's page. */
const subjectPages = (doc, mode) => P.h('div', null, (mode === 'guidance' ? P.sectionItems(doc) : P.skillItems(doc)).map((i) => P.subjectPage(doc, mode, i.name, {})));
const pagesText = (doc, mode) => P.textOf(P.buildPage(doc, mode, {})) + ' ' + (mode === 'guidance' ? P.sectionItems(doc) : P.skillItems(doc))
  .map((i) => P.textOf(P.subjectPage(doc, mode, i.name, {}))).join(' ');
const fixture = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixture.json'), 'utf8'));
const committedIds = JSON.parse(fs.readFileSync(path.join(__dirname, 'guidance-ids.json'), 'utf8'));
// Every alert kind scripts/explorer_data.py can emit; the pytest module
// test_issue_544_545_health_alerts.py checks it against the script's AST.
const emittedKinds = JSON.parse(fs.readFileSync(path.join(__dirname, 'alert-kinds.json'), 'utf8'));

let passed = 0;
const failures = [];
const pending = [];
function test(name, fn) {
  try {
    const r = fn();
    if (r && typeof r.then === 'function') {
      pending.push(r.then(() => { passed += 1; }, (e) => failures.push(name + ': ' + e.message)));
      return;
    }
    passed += 1;
  } catch (e) {
    failures.push(name + ': ' + e.message);
  }
}
function eq(actual, expected, what) {
  if (actual !== expected) throw new Error((what || 'value') + ': expected ' + JSON.stringify(expected) + ', got ' + JSON.stringify(actual));
}
function ok(cond, what) { if (!cond) throw new Error(what || 'assertion failed'); }

const REF = '2026-10-31T21:00:00Z';
const refMs = Date.parse(REF);
const DAY = 24 * 3600 * 1000;
const at = (daysAgo) => new Date(refMs - daysAgo * DAY).toISOString().replace(/\.\d{3}Z$/, 'Z');
const arm = (p, t, trials) => ({ trials: trials || 3, checks_passed: p, checks_total: t, judge_mean: null, cost_usd: 0 });
const skillRun = (model, daysAgo, wp, op, t) => ({ model, at: at(daysAgo), fixture: null, cli_version: '1.0.0', with: arm(wp, t), without: arm(op, t), report_url: null });
const secRun = (model, daysAgo, s, n, f, fm, t) => {
  const modes = {};
  if (s !== null) modes.section = arm(s, t);
  if (n !== null) modes.none = arm(n, t);
  if (f !== null) modes.full = arm(f, t);
  if (fm !== null) modes.full_minus_section = arm(fm, t);
  return { model, at: at(daysAgo), fixture: 'f', cli_version: '1.0.0', modes, report_url: null };
};
const chipOf = (runs, subject, regression) => P.chipFor(P.poolRuns(runs, subject, refMs, []), { subject, regression });

// --- sentences ---------------------------------------------------------
// textOf puts a space between nodes, so a button inside a sentence reads "fires )"; collapse that for sentence checks.
const sp = (t) => t.replace(/\s+/g, ' ').replace(/ ([);,.:])/g, '$1');
test('friendly model names come from ids', () => {
  eq(P.friendlyModel('claude-sonnet-5-5'), 'Claude Sonnet 5.5');
  eq(P.friendlyModel('claude-fable-5-1'), 'Claude Fable 5.1');
  eq(P.friendlyModel('example-large-2-0'), 'Example Large 2.0');
  eq(P.friendlyModel('claude-haiku-4-5-20251001'), 'Claude Haiku 4.5');
});

test('skill sentence for a canned run', () => {
  const runs = [
    skillRun('example-model-1-0', 0, 8, 5, 9),
    skillRun('example-model-1-0', 7, 8, 5, 9),
    skillRun('example-model-1-0', 14, 8, 5, 9)
  ];
  const s = P.sentenceFor(P.poolRuns(runs, 'skills', refMs, []), 'skills', refMs);
  eq(s, 'With this skill, Example Model 1.0 passed 24 of 27 checks; without it, 15 of 27. 9 trials in all, the last on Oct 31.');
});

test('guidance sentence includes the ablation clause', () => {
  const runs = [secRun('example-model-1-0', 1, 7, 4, 7, 5, 8)];
  const s = P.sentenceFor(P.poolRuns(runs, 'guidance', refMs, []), 'guidance', refMs);
  eq(s, 'With this section, Example Model 1.0 passed 7 of 8 checks; without it, 4 of 8. '
    + 'With all the guidance, 7 of 8; with all of it but this section, 5 of 8. 3 trials in all, the last on Oct 30.');
});

test('runs older than the window are left out of the sentence', () => {
  const s = P.sentenceFor(P.poolRuns([skillRun('m-1', 400, 1, 0, 1)], 'skills', refMs, []), 'skills', refMs);
  eq(s, P.STRINGS.notTried);
});

test('data-as-of time is shown in US Eastern', () => {
  eq(P.fmtDateTime(Date.parse('2026-10-31T21:03:00Z')), 'Oct 31, 2026, 5:03 PM ET');
});

// --- chips ---------------------------------------------------------------
test('chip: Not enough data below the paired-run minimum when the early signal is mixed or small', () => {
  eq(chipOf([skillRun('a', 0, 5, 5, 9), skillRun('a', 1, 5, 5, 9), skillRun('b', 0, 9, 0, 9)], 'skills'), 'insufficient');
  eq(chipOf([skillRun('a', 0, 9, 0, 9), skillRun('b', 0, 3, 9, 9)], 'skills'), 'insufficient');
  eq(chipOf([], 'skills'), 'insufficient');
});
test('chip: Early sign when every model tried gains >= 5 points below the minimum', () => {
  eq(chipOf([skillRun('a', 0, 9, 0, 9), skillRun('a', 1, 9, 0, 9), skillRun('b', 0, 9, 0, 9)], 'skills'), 'early');
  eq(chipOf([skillRun('a', 0, 7, 1, 7)], 'skills', true), 'worse');
  ok(P.STRINGS.chips.early && P.STRINGS.chipRules.early && P.STRINGS.wholeAnswer.early, 'early strings');
});
test('chip: Helps at >= 5 points on one model and not worse beyond 5 on any', () => {
  const runs = [0, 1, 2, 3, 4].map((d) => skillRun('a', d, 21, 20, 20 * 1)).map((r) => Object.assign(r, { with: arm(11, 20), without: arm(10, 20) }));
  eq(chipOf(runs, 'skills'), 'helps', 'exactly +0.05');
  const mixed = runs.concat([0, 1, 2, 3, 4].map((d) => Object.assign(skillRun('b', d, 0, 0, 20), { with: arm(9, 20), without: arm(10, 20) })));
  eq(chipOf(mixed, 'skills'), 'helps', '+0.05 and -0.05 is still helps');
});
test('chip: No measurable difference when the gain is small', () => {
  const runs = [0, 1, 2, 3, 4].map((d) => Object.assign(skillRun('a', d, 0, 0, 100), { with: arm(54, 100), without: arm(50, 100) }));
  eq(chipOf(runs, 'skills'), 'none');
});
test('chip: a model worse beyond 5 points blocks Helps', () => {
  const a = [0, 1, 2, 3, 4].map((d) => skillRun('a', d, 9, 3, 9));
  const b = [0, 1, 2, 3, 4].map((d) => Object.assign(skillRun('b', d, 0, 0, 100), { with: arm(40, 100), without: arm(50, 100) }));
  eq(chipOf(a.concat(b), 'skills'), 'none');
});
test('chip: Trending toward removal when a regression alert names it', () => {
  eq(chipOf([skillRun('a', 0, 9, 0, 9)], 'skills', true), 'worse');
  ok(P.hasRegression(fixture.alerts, 'skill', 'example-skill-delta'), 'fixture regression found');
  ok(!P.hasRegression(fixture.alerts, 'guidance', 'example-skill-delta'), 'subject must match');
});
test('chip: guidance Helps when the section also helps with the other rules present', () => {
  const runs = [0, 1, 2, 3, 4].map((d) => secRun('a', d, 7, 3, 7, 4, 8));
  eq(chipOf(runs, 'guidance'), 'helps');
});
test('chip: guidance Helps only on its own', () => {
  const runs = [0, 1, 2, 3, 4].map((d) => secRun('a', d, 7, 3, 7, 7, 8));
  eq(chipOf(runs, 'guidance'), 'alone');
  // without enough ablation runs, the second rule cannot fire
  eq(chipOf([0, 1, 2, 3, 4].map((d) => secRun('a', d, 7, 3, d === 0 ? 7 : null, d === 0 ? 7 : null, 8)), 'guidance'), 'helps');
});
test('chip: the guidance subject applies the shared rules too', () => {
  // A section's early sign is its in-situ gain (all the guidance vs all
  // but the section), the pair every section runs.
  eq(chipOf([secRun('a', 0, null, null, 7, 3, 8)], 'guidance'), 'early');
  eq(chipOf([secRun('a', 0, 7, 3, 7, 7, 8)], 'guidance'), 'insufficient', 'an alone gain alone is no early sign');
  eq(chipOf([0, 1, 2, 3, 4].map((d) => secRun('a', d, 5, 5, 5, 5, 8)), 'guidance'), 'none');
  eq(chipOf([secRun('a', 0, 5, 5, 5, 5, 8)], 'guidance', true), 'worse');
});
test('removed skills and sections are listed on the changes page, with date, reason and revert link (#557)', () => {
  const doc = { schema_version: P.SCHEMA_VERSION, generated_at: '2026-11-20T00:00:00Z', skills: [],
    removed_skills: [{ name: 'example-skill', plugin: 'acsi-coding-anywhere', date: '2026-11-20', reverse_url: 'https://github.com/example-adopter/acsi-agentskills/pulls?q=is%3Apr+head%3Aretire-skill%2Fexample-skill' }],
    guidance: { sections: [], removed: [{ id: 'bravo', date: '2026-11-19', reverse_url: 'https://github.com/example-adopter/_agent-guidance/pulls?q=is%3Apr+head%3Aretire-guidance%2Fbravo' }] } };
  const node = P.renderRoute(doc, { name: 'changes', id: 'removed' }, {});
  const text = P.textOf(node);
  for (const word of ['example-skill', 'bravo', P.STRINGS.changeKinds.removeSkill, P.STRINGS.changeKinds.removeSection, 'Nov 20', 'Nov 19', P.STRINGS.changeUndo]) ok(text.includes(word), word);
  ok(P.findAll(node, (n) => n.tag === 'a' && /head%3Aretire-skill%2Fexample-skill/.test(n.attrs.href || '')).length === 1, 'the revert link');
  const none = P.textOf(P.renderRoute({ ...doc, removed_skills: [], guidance: { sections: [] } }, { name: 'changes', id: 'removed' }, {}));
  ok(none.includes(P.STRINGS.removedNone), 'an empty removals list says so');
  eq(P.parseRoute('#/removed', '', ['summary', 'changes']).id, 'removed', 'the old Removed link opens the filtered list');
});
test('with a loop verdict, the chip follows the loop, not the page rule', () => {
  const strong = [skillRun('a', 0, 9, 0, 9)];
  const many = [0, 1, 2, 3, 4].map((d) => skillRun('a', d, 9, 0, 9));
  const ch = (runs, verdict, reg) => P.chipFor(P.poolRuns(runs, 'skills', refMs, []), { subject: 'skills', verdict, regression: reg });
  eq(ch(strong, 'keep'), 'helps');
  eq(ch(many, 'insufficient'), 'early', 'a big gain the loop has not confirmed is only an early sign');
  eq(ch(many, null), 'early', 'no verdict yet');
  eq(ch([skillRun('a', 0, 5, 5, 9)], 'insufficient'), 'insufficient');
  eq(ch(many, 'retire'), 'none');
  eq(ch(many, 'retire-pending'), 'none');
  eq(ch(many, 'ceiling'), 'canttell');
  eq(ch(many, 'cannot-discriminate'), 'canttell');
  eq(ch(many, 'shorten-or-merge'), 'alone');
  eq(ch(many, 'keep', true), 'helps', 'a decision the loop reached outranks a regression alert');
  eq(ch(many, 'insufficient', true), 'worse', 'an undecided subject with a regression alert trends toward removal');
  eq(ch(many, null, true), 'worse', 'no verdict yet, a regression alert');
  eq(ch(many, 'something-new'), 'early', 'an unknown verdict is not final');
  P.STRINGS.chipOrder.forEach((k) => ok(P.STRINGS.chips[k] && P.STRINGS.chipRules[k], 'strings for ' + k));
});
test('fixture cards get the expected chips', () => {
  const skills = Object.fromEntries(P.skillItems(fixture).map((i) => [i.name, i.chip]));
  eq(skills['example-skill-alpha'], 'helps');
  eq(skills['example-skill-beta'], 'none');
  eq(skills['example-skill-gamma'], 'early');
  eq(skills['example-skill-delta'], 'worse');
  ok(!('example-skill-epsilon' in skills), 'skipped skill without runs has no card');
  const secs = Object.fromEntries(P.sectionItems(fixture).map((i) => [i.id, i.chip]));
  eq(secs['anything-you-name-gets-its-link'], 'helps');
  eq(secs['security'], 'alone');
  eq(secs['git-practices'], 'none');
  eq(secs['workstation-layout'], 'early');
});
test('skills sort by helpfulness: chip group first, then gain, highest first', () => {
  const items = P.skillItems(fixture);
  eq(items.map((i) => i.name).join(','),
    'example-skill-alpha,example-skill-gamma,example-skill-leaky,example-skill-beta,example-skill-delta');
  const rank = ['helps', 'early', 'canttell', 'insufficient', 'none', 'worse'];
  items.forEach((it, i) => {
    if (i === 0) return;
    const p = items[i - 1];
    const rp = rank.indexOf(p.chip), rc = rank.indexOf(it.chip);
    ok(rp < rc || (rp === rc && (p.pooled.all.gain === null ? it.pooled.all.gain === null
      : it.pooled.all.gain === null || p.pooled.all.gain >= it.pooled.all.gain)), 'order at ' + it.name);
  });
});
test('cards sort by next test first, then by how well they are faring', () => {
  const doc = JSON.parse(JSON.stringify(fixture));
  const set = (name, nt) => { doc.skills.find((x) => x.name === name).next_test = nt; };
  set('example-skill-delta', { position: 1, band: 'missing', due: null, scheduled: true });
  set('example-skill-beta', { position: 2, band: 'near', due: null, scheduled: true });
  set('example-skill-gamma', { position: null, band: null, due: '2026-12-20T00:00:00Z', scheduled: true });
  set('example-skill-leaky', { position: null, band: null, due: '2026-12-01T15:00:00Z', scheduled: true });
  eq(P.skillItems(doc).map((i) => i.name).join(','),
    'example-skill-delta,example-skill-beta,example-skill-leaky,example-skill-gamma,example-skill-alpha');
  const sec = JSON.parse(JSON.stringify(fixture));
  sec.guidance.sections.find((x) => x.id === 'git-practices').next_test = { position: 1, band: 'missing', due: null, scheduled: true };
  eq(P.sectionItems(sec, 'next')[0].id, 'git-practices');
  const text = pagesText(doc, 'skills');
  ok(text.includes('Next eval run: 1st skill in line for the next round of eval runs.'), 'queued line');
  ok(text.includes('Next eval run: a re-check due Dec 1.'), 're-check line, in Eastern time');
  ok(text.includes(P.STRINGS.nextUnscheduled), 'unscheduled line');
});
test('a subject being removed has no Next eval run line and says where its removal stands', () => {
  const PR = 'https://github.com/Adam-S-Daniel/adam-agentskills/pull/7';
  const ISSUE = 'https://github.com/Adam-S-Daniel/skills-evals/issues/9';
  const states = {
    removed: ['Removed on Nov 12.', PR], 'pr-open': ['Official decision: remove it. Removal pull request open.', PR],
    worker: ['Official decision: remove it. The fleet worker is making the removal pull request.', ISSUE],
    'worker-paced': ['Official decision: remove it. The removal is waiting: the fleet worker is paused while the account is ahead of its weekly pace.', ISSUE],
    blocked: ['Official decision: remove it. The removal is stuck and needs a person to look at it.', ISSUE],
    owner: ['Official decision: remove it. The removal waits on the owner.', ISSUE],
    'waiting-turn': ['Official decision: remove it. Next in line after another removal finishes.', null],
    queued: ['Official decision: remove it. The removal bot acts on its next daily run.', null],
    declined: ['Official decision: remove it. The removal was declined.', ISSUE]
  };
  for (const verdict of ['retire', 'retire-pending']) {
    for (const [state, [text, url]] of Object.entries(states)) {
      const doc = JSON.parse(JSON.stringify(fixture));
      const s = doc.skills.find((x) => x.name === 'example-skill-alpha');
      s.verdict = verdict;
      s.next_test = { position: null, band: null, due: null, scheduled: true };
      s.removal = { state: state === 'worker-paced' ? 'worker' : state, since: '2026-11-12T17:00:00Z' };
      if (state === 'worker-paced') s.removal.waiting = 'pace-hold';
      if (url) s.removal.url = url;
      const page = P.subjectPage(doc, 'skills', 'example-skill-alpha', {});
      const t = P.textOf(page).replace(/\s+/g, ' ');
      // A declined, owner-held or blocked removal is not in motion: the planner re-checks it, so its next test shows.
      const rechecked = ['declined', 'owner', 'blocked'].includes(state);
      eq(t.includes('Next eval run'), rechecked, state + ': the Next eval run line shows only while the subject is re-checked');
      ok(!t.includes('re-check due'), state + ': no re-check due here');
      ok(t.includes(state === 'removed' ? text : text.replace('Official decision: remove it.', P.STRINGS.verdict[verdict])), state + ' text: ' + text);
      const hrefs = P.findAll(page, (n) => n.tag === 'a').map((n) => n.attrs.href);
      eq(hrefs.includes(url), !!url, state + ' link');
    }
  }
  // An owner state names its reason when the data has one.
  const held = JSON.parse(JSON.stringify(fixture));
  const hs = held.skills.find((x) => x.name === 'example-skill-alpha');
  hs.verdict = 'retire'; hs.next_test = { position: null, band: null, due: null, scheduled: true };
  hs.removal = { state: 'owner', reason: 'on-hold', url: ISSUE };
  ok(P.textOf(P.subjectPage(held, 'skills', 'example-skill-alpha', {})).replace(/\s+/g, ' ').includes('The removal is on hold until the owner releases it.'), 'on-hold reason');
  // A declined removal's list cell shows its next test, a queued one's does not.
  const being = () => (P.textOf(P.buildPage(held, 'skills', {})).match(/None, being removed/g) || []).length;
  hs.removal = { state: 'queued' };
  const whileQueued = being();
  hs.removal = { state: 'declined', url: ISSUE };
  eq(being(), whileQueued - 1, 'declined: the list shows the next test, a queued removal does not');
  // Without a removal object (an older document) the plain decision line stays, and no Next eval run line.
  const doc = JSON.parse(JSON.stringify(fixture));
  const s = doc.skills.find((x) => x.name === 'example-skill-alpha');
  s.verdict = 'retire'; s.next_test = { position: null, band: null, due: '2026-12-06T03:47:32Z', scheduled: true };
  const t = P.textOf(P.subjectPage(doc, 'skills', 'example-skill-alpha', {}));
  ok(t.includes('Official decision: remove it.') && !t.includes('Next eval run') && !t.includes('Dec 5'), 'plain line, no due');
  // A retire subject's list cell says it is being removed; a kept one still shows its re-check.
  s.removal = { state: 'queued' };
  const k = doc.skills.find((x) => x.name === 'example-skill-delta');
  k.verdict = 'keep'; k.next_test = { position: null, band: null, due: '2026-12-20T00:00:00Z', scheduled: true };
  const list = P.textOf(P.buildPage(doc, 'skills', {}));
  ok(list.includes('None, being removed') && list.includes('Re-check Dec 19'), 'list column');
  // A unknown state shows nothing extra, and a link that is not GitHub is dropped.
  s.removal = { state: 'unknown' };
  ok(P.textOf(P.subjectPage(doc, 'skills', 'example-skill-alpha', {})).includes('Official decision: remove it.'), 'unknown');
  s.removal = { state: 'pr-open', url: 'https://example.com/x' };
  eq(P.findAll(P.subjectPage(doc, 'skills', 'example-skill-alpha', {}), (n) => n.tag === 'a' && n.attrs.href === 'https://example.com/x').length, 0, 'foreign link');
});
test('the start-up code names the one page title, not a property of its state', () => {
  // Regression: a title rename once left `state.STRINGS.title` in boot(), which
  // only runs in a browser, so every page load showed "could not be shown".
  ok(!/\bstate\.STRINGS\b/.test(html), 'no state.STRINGS reference');
  eq(P.STRINGS.title, 'Improvement Loop Explorer');
});
test('stakes show on the card for high and no-eval subjects only', () => {
  const doc = JSON.parse(JSON.stringify(fixture));
  doc.skills[0].stakes = { level: 'high', reason: 'a wrong pin runs third-party code' };
  doc.skills[1].stakes = { level: 'none', reason: 'a hook refuses it', covered_by: 'example-adopter/example:hooks/check.sh' };
  doc.skills[2].stakes = { level: 'normal' };
  const text = pagesText(doc, 'skills');
  ok(text.includes('High stakes: a wrong pin runs third-party code. It is evaluated first and re-checked sooner than other targets.'), 'high line');
  ok(text.includes('No eval needed: a hook refuses it. A check enforces it: example-adopter/example:hooks/check.sh.'), 'none line');
  eq(text.split('High stakes:').length + text.split('No eval needed:').length, 4);
});
const cv = (c, policy) => P.confidenceView(c, { benefit_confidence: 0.8, retire_confidence: 0.9, objective_margin: 0.15, max_runs_per_cell: 40, ...policy }, 'skills');
const svgs = (n) => P.findAll(n, (x) => x.tag === 'svg');
const byClass = (n, cls) => P.findAll(n, (x) => x.attrs && x.attrs.class === cls);
const axisX = (v) => 116 + ((v + 100) / 200) * (282 - 116);
const cell = (over) => ({ model: 'claude-sonnet-5-5', task: 'fetch-retry', pairs: 5, gain: 22, low: -18, high: 61, votes: true, status: 'open', ...over });
const twoCells = [cell({ status: 'keeps', low: 3.5, high: 70 }),
  cell({ model: 'claude-opus-5-5', task: 'a-really-long-invented-task-name-here', pairs: 40, gain: -5, low: -60.2, high: 10, status: 'removes-ready' })];
const withCells = (cells, over) => ({ helps: 0.5, no_help: 0.5, keep_pairs: 10, no_help_pairs: 10, max_pairs: 10, cells, ...over });
test('the confidence view with no figure says so', () => {
  const doc = JSON.parse(JSON.stringify(fixture));
  doc.skills[1].confidence = { helps: null, no_help: null };
  ok(pagesText(doc, 'skills').includes(P.STRINGS.confidenceNone), 'page');
  ok(P.textOf(cv(null)).includes(P.STRINGS.confidenceNone), 'null');
  eq(svgs(cv({ helps: null })).length, 0);
});
test('the gain range chart draws one row per cell, each range on the axis scale', () => {
  const n = cv(withCells(twoCells));
  const chart = svgs(n);
  eq(chart.length, 1);
  eq(chart[0].attrs.class, 'chart range');
  eq(chart[0].attrs.role, 'img');
  ok(/2 tasks and models/.test(chart[0].attrs['aria-label']), 'aria summary');
  const bars = byClass(n, 'range-bar');
  eq(bars.length, 2);
  twoCells.forEach((c, i) => {
    const x = Number(bars[i].attrs.x), w = Number(bars[i].attrs.width);
    ok(Math.abs(x - axisX(c.low)) < 0.5, 'left end ' + i + ': ' + x);
    ok(Math.abs(x + w - axisX(c.high)) < 0.5, 'right end ' + i + ': ' + (x + w));
    eq(Number(bars[i].attrs.height), 10, 'height');
  });
  const dots = byClass(n, 'gain-dot');
  eq(dots.length, 2);
  twoCells.forEach((c, i) => ok(Math.abs(Number(dots[i].attrs.cx) - axisX(c.gain)) < 0.5, 'dot ' + i));
  eq(dots[0].attrs.fill, 'var(--ink)');
  eq(Number(dots[0].attrs.r), 4);
  const marks = byClass(n, 'mark');
  eq(marks.length, 2);
  ok(marks.every((m) => m.attrs.tabindex === 0 && m.attrs['data-tip-pos'] === 'below'), 'focusable targets below');
  eq(marks[0].attrs['data-tip'], 'Claude Sonnet 5.5, task fetch-retry: gain +22 points so far; likely between +4 and +70. 5 of 40 eval runs.');
});
test('the gain range chart marks 0 and the margin, labels the axis and colors by status', () => {
  const n = cv(withCells(twoCells));
  const line = (k) => P.findAll(n, (x) => x.tag === 'line' && x.attrs['data-line'] === k)[0];
  ok(Math.abs(line('zero').attrs.x1 - axisX(0)) < 0.5, 'zero line');
  ok(!line('zero').attrs['stroke-dasharray'], 'zero line is solid');
  eq(line('margin').attrs['stroke-dasharray'], '3 3');
  ok(Math.abs(line('margin').attrs.x1 - axisX(15)) < 0.5, 'margin line at +15');
  const labels = P.findAll(n, (x) => x.tag === 'text').map((x) => P.textOf(x).trim());
  for (const want of ['−100', '−50', '0', '+50', '+100', '+15']) ok(labels.includes(want), 'label ' + want);
  const wider = cv(withCells(twoCells), { objective_margin: 0.2 });
  ok(Math.abs(P.findAll(wider, (x) => x.attrs && x.attrs['data-line'] === 'margin')[0].attrs.x1 - axisX(20)) < 0.5, 'policy margin');
  const fills = {};
  for (const status of ['keeps', 'removes-ready', 'no-room', 'paused', 'open']) {
    const bar = byClass(cv(withCells([cell({ status })])), 'range-bar')[0];
    fills[status] = bar.attrs.fill + '@' + bar.attrs['fill-opacity'];
  }
  eq(JSON.stringify(fills), JSON.stringify({ keeps: 'var(--good)@1', 'removes-ready': 'var(--s2)@1', 'no-room': 'var(--axis)@1', paused: 'var(--axis)@1', open: 'var(--s1)@0.55' }));
});
test('the gain range chart shows runs toward the cap and clips long task names', () => {
  const n = cv(withCells(twoCells));
  const runs = byClass(n, 'runs').map((x) => P.textOf(x).trim());
  eq(runs.join(), '5/40,40/40');
  const fills = byClass(n, 'runs-fill').map((x) => Number(x.attrs.width));
  ok(Math.abs(fills[0] - 42 * 5 / 40) < 0.01 && Math.abs(fills[1] - 42) < 0.01, 'meter widths ' + fills);
  const task = P.findAll(n, (x) => x.tag === 'text' && x.attrs['data-tip'] === 'a-really-long-invented-task-name-here')[0];
  ok(task, 'full name in data-tip');
  const shown = P.textOf(task.children[0]);
  ok(shown.endsWith('…') && shown.length <= 19, 'clipped: ' + shown);
  eq(P.clipName('short', 19), 'short');
  ok(byClass(n, 'mark')[1].attrs['data-tip'].includes('task a-really-long-invented-task-name-here:'), 'full name in the range tip');
  // No cap in the policy: a count, no meter.
  const free = cv(withCells(twoCells), { max_runs_per_cell: null });
  eq(byClass(free, 'runs').map((x) => P.textOf(x).trim()).join(), '5,40');
  eq(byClass(free, 'runs-fill').length, 0);
});
test('the gain range chart explains itself with the policy levels', () => {
  const t = P.textOf(cv(withCells(twoCells), { benefit_confidence: 0.85, retire_confidence: 0.95, min_cli_versions: 3 }));
  ok(t.includes('Each bar is the range the gain likely falls in, for one task on one model, in percentage points of checks passed; the dot is the gain measured so far.'), 'what');
  ok(t.includes('Keep: a bar entirely right of 0. Remove: every counted bar entirely left of +15.'), 'rule');
  ok(t.includes('The left end is held to 85% certainty shared across the skill\'s tasks and models, the right end to 95%; a decision also waits for eval runs on three Claude Code versions.'), 'levels');
  const g = P.textOf(P.confidenceView(withCells(twoCells), { benefit_confidence: 0.8, retire_confidence: 0.9, objective_margin: 0.15, min_cli_versions: 2 }, 'guidance'));
  ok(g.includes('shared across the section\'s tasks and models, the right end to 90%; a decision also waits for eval runs on two Claude Code versions.'), 'section wording');
});
test('the confidence view estimates the runs still needed, or says it is past the cap', () => {
  const near = P.textOf(cv(withCells(twoCells)));
  ok(near.includes('Keep: at this pace, about 14 more eval runs.'), 'keep estimate ' + near);
  ok(near.includes('Removal: at this pace, about 24 more eval runs.'), 'removal estimate');
  ok(near.includes(P.STRINGS.confPace), 'pace note');
  ok(near.includes('Eval runs that count toward a decision, busiest task and model: 10 of 40. Evaluation stops at 40 eval runs. If neither statistical test has crossed by then, on enough Claude Code versions, the task and model count as showing no clear effect, which counts toward removing it.'), 'runs');
  const far = P.textOf(cv(withCells(twoCells, { keep_pairs: 20, no_help_pairs: 20, max_pairs: 20 })));
  ok(far.includes('Keep: not before the 40-eval-run cap at this pace.') && far.includes('Removal: not before the 40-eval-run cap at this pace.'), 'past cap');
  ok(!far.includes('more run'), 'no estimate past the cap');
  const done = P.textOf(cv(withCells(twoCells, { helps: 0.85, no_help: 0 })));
  ok(done.includes('Keep: reached.') && done.includes('Removal: no movement yet.'), 'reached ' + done);
  ok(!done.includes(P.STRINGS.confPace), 'no pace note without a projection');
  eq(P.STRINGS.confMore('Keep', 1), 'Keep: at this pace, about 1 more eval run.');
});
test('the confidence view names a subject with no room to show a gain', () => {
  const t = P.textOf(cv(withCells(twoCells, { no_help: null })));
  ok(t.includes('Removal: no task leaves room for a 15-point gain (Claude already passes without it), so this needs a harder eval.'), 'no room');
  ok(!/\b(85|95)% confiden/.test(P.STRINGS.chipRules.helps + P.STRINGS.chipRules.none), 'no fixed levels in the chip rules');
});
test('the confidence view without cells (older data) shows the sentences only', () => {
  const n = cv({ helps: 0.5, no_help: 0.25 });
  eq(svgs(n).length, 0);
  const t = P.textOf(n);
  ok(t.includes('Evaluating a task and model stops at 40 comparison runs. If neither statistical test has crossed by then, on enough Claude Code versions, the task and model count as showing no clear effect, which counts toward removing it.'), 'cap');
  ok(!t.includes('more run') && !t.includes(P.STRINGS.confPace) && !t.includes(P.STRINGS.rangeWhat), 'no estimates, no chart notes');
  eq(svgs(cv({ helps: 0.5, no_help: 0.25, cells: [] })).length, 0);
});
test('no "Sure it helps" gauge text is left anywhere', () => {
  for (const m of ['skills', 'guidance']) {
    const t = pagesText(fixture, m);
    ok(!/Sure it helps|Sure any gain/.test(t), m);
  }
  ok(!/Sure it helps|Sure any gain|class="gauge"|\.gauge\b|\.track\b/.test(html), 'page source');
});
test('real-use counts show on skill cards with the census window', () => {
  const doc = JSON.parse(JSON.stringify(fixture));
  doc.usage = { from: '2026-09-07T00:00:00Z', to: '2026-10-31T16:37:13Z', sessions_scanned: 2517, surface: 'local' };
  doc.skills[0].usage = { invocations: 9 };
  doc.skills[1].usage = { invocations: 1 };
  doc.skills[2].usage = { invocations: 0 };
  const text = pagesText(doc, 'skills');
  ok(text.includes('Used 9 times in the owner\'s real work from Sep 7 to Oct 31.'), 'plural, UTC window start');
  ok(text.includes('Used 1 time in the owner\'s real work from Sep 7 to Oct 31.'), 'singular');
  ok(text.includes('Not used in the owner\'s real work from Sep 7 to Oct 31.'), 'zero');
  ok(text.includes('2,517 of the owner\'s Claude Code sessions'), 'session count note');
  ok(!pagesText(fixture, 'skills').includes('real work from'), 'no census, no line');
});
test('each skill card says what the skill is for', () => {
  eq(P.purposeOf('Write ADRs under docs/decisions/. Use when asked.'), 'Write ADRs under docs/decisions/.');
  eq(P.purposeOf('Debug e.g. workflows. Trigger on CI.'), 'Debug e.g. workflows.');
  eq(P.purposeOf('No final stop'), 'No final stop');
  eq(P.purposeOf(null), null);
  const page = pagesText(fixture, 'skills');
  ok(page.includes('Invented description of what example-skill-alpha is for.'), 'purpose on the card');
  ok(!page.includes('Use when the test says so'), 'trigger text left off');
  const noDesc = JSON.parse(JSON.stringify(fixture));
  noDesc.skills.forEach((x) => { delete x.description; });
  ok(pagesText(noDesc, 'skills').includes(P.STRINGS.purposeMissing), 'fallback when absent');
  eq(P.purposeOf('   '), null);
});
const heads = (page) => P.findAll(P.findAll(page, (n) => n.tag === 'table')[0], (n) => n.tag === 'th').map((n) => n.children.join('').trim());
const tableRows = (page) => P.findAll(page, (n) => n.tag === 'tbody')[0].children.map((tr) => tr.children.map((td) => P.textOf(td).replace(/\s+/g, ' ').trim()));
test('the Skills table lists every tested skill once, best status first, then most used, with its decision', () => {
  const doc = JSON.parse(JSON.stringify(fixture));
  doc.usage = { from: '2026-09-07T00:00:00Z', to: '2026-10-31T16:37:13Z', sessions_scanned: 10, surface: 'local' };
  P.skillItems(doc).forEach((it, i) => { doc.skills.find((x) => x.name === it.name).usage = { invocations: i % 2 ? 0 : i + 3 }; });
  const page = P.buildPage(doc, 'skills', {});
  eq(heads(page).join(','), 'Name,Status,Share of checks passed,Gain, points,Checks passed, with vs without,Uses,Use by,Next eval run');
  const rows = tableRows(page);
  const items = P.skillItems(doc);
  eq(rows.length, items.length, 'one row per tested skill');
  const rank = ['Helps', 'Helps only on its own', 'Early sign: helps', 'Trending toward removal', 'No measurable difference', 'Eval cannot tell', 'Not enough data'];
  rows.forEach((r, i) => {
    if (i === 0) return;
    const at = (c) => rank.findIndex((x) => c.endsWith(' ' + x));
    const a = at(rows[i - 1][1]), b = at(r[1]);
    ok(a >= 0 && b >= 0 && a <= b, 'status order at ' + r[0]);
    if (a === b) ok(Number(rows[i - 1][5]) >= Number(r[5]), 'most used first within a status at ' + r[0]);
  });
  rows.forEach((r) => {
    const m = /^(\d+) of (\d+) vs (\d+) of (\d+)$/.exec(r[4]);
    ok(m, 'checks passed with and without at ' + r[0] + ': ' + r[4]);
    eq(r[2], P.STRINGS.gainLine(m[1], m[2], m[3], m[4]), 'the range bar says the same counts at ' + r[0]);
  });
  // The loop's decision left the list; each subject's own page carries it.
  items.forEach((it) => ok(P.textOf(P.subjectPage(doc, 'skills', it.name, {})).includes(P.STRINGS.verdictHeading), 'decision on the page of ' + it.name));
  const hrefs = P.findAll(page, (n) => n.tag === 'tbody')[0] && P.findAll(P.findAll(page, (n) => n.tag === 'tbody')[0], (n) => n.tag === 'a').map((n) => n.attrs.href);
  ok(items.every((it) => hrefs.includes('#/skills/' + encodeURIComponent(it.name))), 'every name opens its page');
  const unused = items.filter((it) => doc.skills.find((x) => x.name === it.name).usage.invocations === 0).length;
  ok(P.textOf(page).includes(unused + ' of ' + items.length + ' evaluated skills were not used in the owner\'s real work from Sep 7 to Oct 31 (cloud sessions are not counted yet).'), 'the unused count');
  ok(!P.textOf(P.buildPage(fixture, 'skills', {})).includes('evaluated skills were not used'), 'no census, no line');
});
test('the Guidance table shows each section\'s size in words, not uses', () => {
  const page = P.buildPage(fixture, 'guidance', {});
  eq(heads(page).join(','), 'Name,Status,Share of checks passed,Gain, points,Checks passed, with vs without,Words,Gain per 100 words,Next eval run');
  eq(tableRows(page).length, P.sectionItems(fixture).length);
  ok(!P.findAll(page, (n) => n.attrs && n.attrs.class === 'cards').length, 'no card grid');
  // Gain per 100 words: in-situ gain points divided by the words shown, times 100; sorts by the number.
  const tr = P.findAll(page, (n) => n.tag === 'tbody')[0].children;
  const items = Object.fromEntries(P.sectionItems(fixture).map((i) => [i.id, i]));
  let seen = 0;
  for (const row of tr) {
    const id = decodeURIComponent(P.findAll(row, (n) => n.tag === 'a')[0].attrs.href.split('/').pop());
    const it = items[id];
    const g = it.pooled.all.inSitu;
    const want = g === null ? null : (g * 100) / P.wordsFor(it.bytes) * 100;
    const td = row.children[6];
    eq(td.attrs['data-sort'], want === null ? null : String(want), 'sort value for ' + id);
    if (want !== null) { seen++; eq(P.textOf(td).trim(), want.toFixed(1), 'shown for ' + id); }
  }
  // A known case: 20 points of gain over 400 words is 5.0 points per 100 words.
  eq(P.gainPer100Words({ all: { inSitu: 0.2 } }, 2400), 5);
  ok(seen > 1, 'at least two sections have a value');
});
test('section-alone results show only when the data file carries them, with why', () => {
  // Owner, 2026-11-03: explorer_data.py publishes a section's section-alone
  // pair (section vs none) only when its in-situ verdict is retire.
  const items = Object.fromEntries(P.sectionItems(fixture).map((i) => [i.id, i]));
  const card = (id) => P.subjectPage(fixture, 'guidance', id, {});
  const inSitu = items['dependency-updates'];
  eq(P.hasAlone(inSitu.pooled), false, 'no alone pair in the data');
  const t = P.textOf(card('dependency-updates'));
  ok(!t.includes(P.STRINGS.aloneShown), 'no reason line without alone results');
  ok(!t.includes('With this section,'), 'no alone sentence');
  ok(!t.includes(P.STRINGS.barSection) && !t.includes(P.STRINGS.barNone), 'no alone bars or legend');
  ok(t.includes(P.STRINGS.barAll) && t.includes(P.STRINGS.barAblated), 'the in-situ bars stay');
  ok(inSitu.sentence.startsWith('Example Large 2.0: With all the guidance, 21 of 24; with all of it but this section, 13 of 24.'), inSitu.sentence);
  ok(inSitu.sentence.endsWith('18 trials in all, the last on Oct 31.'), inSitu.sentence);
  ok(!inSitu.sentence.includes(P.STRINGS.notTried), 'its in-situ trials are counted: ' + inSitu.sentence);
  ok(/\d+ trials in all, the last on /.test(inSitu.sentence), inSitu.sentence);
  for (const id of ['security', 'git-practices']) {
    eq(P.hasAlone(items[id].pooled), true, id + ' carries its alone pair');
    const shown = P.textOf(card(id));
    ok(shown.includes(P.STRINGS.aloneShown), id + ': reason line shown');
    ok(shown.includes(P.STRINGS.barSection) && shown.includes(P.STRINGS.barNone), id + ': alone bars shown');
  }
  // The trend and the early-sign chip read the in-situ pair, so they work
  // for a section without its alone pair.
  ok(inSitu.trend.length > 0, 'in-situ-only section has a weekly trend');
  // Same in-situ runs as anything-you-name-gets-its-link, so the same trend,
  // whatever that section's alone pair shows.
  eq(JSON.stringify(inSitu.trend), JSON.stringify(items['anything-you-name-gets-its-link'].trend), 'trend from the in-situ pair');
  ok(inSitu.trend.length > 1 && P.findAll(card('dependency-updates'), (x) => x.tag === 'svg').length > 0, 'trend drawn');
  const noVerdict = Object.assign({}, fixture, { guidance: { sections: [Object.assign({}, fixture.guidance.sections.find((x) => x.id === 'dependency-updates'), { verdict: null })] } });
  eq(P.sectionItems(noVerdict)[0].chip, 'early', 'early sign from the in-situ gain');
  // The headline keeps every section's none runs, this one's included.
  const w = P.wholeGuidance(fixture);
  ok(w.pooled.all.n > 0 && w.sentence.startsWith('With all the guidance, '), w.sentence);
  eq(P.STRINGS.aloneShown, 'Shown because the section is close to removal: if it still helps on its own, it gets shortened or merged instead of removed.');
});

test('whole-guidance headline pools full vs none', () => {
  const w = P.wholeGuidance(fixture);
  eq(w.chip, 'helps');
  ok(w.sentence.startsWith('With all the guidance, Example Large 2.0 passed'), w.sentence);
});

// --- the whole-guidance comparison taken apart --------------------------------
// One whole-guidance run: `full` passed fp of total checks, `none` passed np.
const wholeRun = (at, fixtureName, fp, np, total) => ({ at, model: 'example-large-2-0', fixture: fixtureName,
  modes: { full: { checks_passed: fp, checks_total: total, trials: 1 }, none: { checks_passed: np, checks_total: total, trials: 1 } } });
const times = (n, fn) => Array.from({ length: n }, (_, i) => fn(i));
/* Two weeks. `steady` helps the same in both; in the newer week one new task
   of `swamped` takes most of the eval runs and scores worse with guidance. */
const mixDoc = () => ({ schema_version: P.SCHEMA_VERSION, generated_at: '2026-11-15T00:00:00Z', skills: [], guidance: { sections: [
  { id: 'steady', heading: 'Steady', status: 'covered', runs: [wholeRun('2026-11-03T00:00:00Z', 'task-a', 9, 3, 10), wholeRun('2026-11-10T00:00:00Z', 'task-a', 9, 3, 10)] },
  { id: 'swamped', heading: 'Swamped', status: 'covered', runs: times(8, (i) => wholeRun('2026-11-1' + (i % 4) + 'T0' + i + ':00:00Z', 'task-new', 5, 10, 10)) },
  { id: 'dropped', heading: 'Dropped', status: 'skipped', runs: [wholeRun('2026-11-02T00:00:00Z', 'task-old', 10, 0, 10)] }] } });

test('a week swamped by one new task does not move the same-task comparison', () => {
  const doc = mixDoc();
  const w = P.wholeGuidance(doc);
  // What the old weekly line plotted: the pooled gain falls below zero.
  const secs = doc.guidance.sections;
  const pooled = P.weeklyGains([].concat(...secs.map((x) => x.runs)), 'whole', Date.parse(doc.generated_at));
  ok(pooled[0].gain > 0.5 && pooled[1].gain < 0, 'the pooled weekly gain falls below zero: ' + JSON.stringify(pooled));
  eq(w.weekly.pairs.length, 1, 'one pair of weeks');
  const p = w.weekly.pairs[0];
  eq(p.shared, 1, 'one task in both weeks'); eq(p.dropped, 1, 'one not tested again'); eq(p.added, 1, 'one new');
  eq(p.then.with - p.then.without, p.now.with - p.now.without, 'the same gain on the shared task in both weeks');
  eq(Math.round((p.now.with - p.now.without) * 100), 60);
  eq(p.now.wp + ' of ' + p.now.wt + ' vs ' + p.now.op + ' of ' + p.now.ot, '9 of 10 vs 3 of 10', 'the check counts stay beside the rate');
  const newest = w.weekly.weeks[w.weekly.weeks.length - 1];
  eq(newest.n, 9); eq(newest.tasks, 2); eq(newest.top.fixture, 'task-new'); eq(newest.top.n, 8);
});

test('a shared task counts once however many eval runs it had', () => {
  const doc = { schema_version: P.SCHEMA_VERSION, generated_at: '2026-11-15T00:00:00Z', skills: [], guidance: { sections: [
    { id: 'a', status: 'covered', runs: [wholeRun('2026-11-03T00:00:00Z', 't1', 10, 0, 10)].concat(times(9, (i) => wholeRun('2026-11-10T0' + i + ':00:00Z', 't1', 10, 0, 10))) },
    { id: 'b', status: 'covered', runs: [wholeRun('2026-11-03T00:00:00Z', 't2', 0, 0, 10), wholeRun('2026-11-10T00:00:00Z', 't2', 0, 0, 10)] }] } };
  const p = P.wholeGuidance(doc).weekly.pairs[0];
  eq(p.shared, 2);
  eq(p.now.with, 0.5, 'the mean of the two tasks, not 90 of 100 checks');
  eq(p.then.with, 0.5);
  eq(p.now.wp + '/' + p.now.wt, '90/100', 'the pooled counts are still reported');
  // The same fixture name under two sections is two tasks.
  const twin = { schema_version: P.SCHEMA_VERSION, generated_at: '2026-11-15T00:00:00Z', skills: [], guidance: { sections: [
    { id: 'a', status: 'covered', runs: [wholeRun('2026-11-03T00:00:00Z', 't', 1, 0, 1)] }, { id: 'b', status: 'covered', runs: [wholeRun('2026-11-10T00:00:00Z', 't', 1, 0, 1)] }] } };
  eq(P.wholeGuidance(twin).weekly.pairs[0].shared, 0);
});

test('the section-by-section chart sorts by gain and sets apart sections no longer evaluated', () => {
  const w = P.wholeGuidance(mixDoc());
  eq(w.spread.map((r) => r.id + ':' + r.tested).join(','), 'dropped:false,steady:true,swamped:true');
  eq(w.spread[2].wp + '/' + w.spread[2].wt + ' ' + w.spread[2].n + ' ' + w.spread[2].tasks, '40/80 8 1');
  const t = P.textOf(P.sectionSpreadChart(w.spread, Date.parse('2026-11-15T00:00:00Z'))).replace(/\s+/g, ' ');
  ok(t.indexOf(P.STRINGS.spreadOn(2)) < t.indexOf('Steady') && t.indexOf('Steady') < t.indexOf(P.STRINGS.spreadOff(1)) && t.indexOf(P.STRINGS.spreadOff(1)) < t.indexOf('Dropped'), t);
  ok(t.includes('18 of 20 with, 6 of 20 without') && t.includes('2 eval runs on 1 task'), 'checks passed out of checks run, and the eval runs behind them: ' + t);
});

test('the whole-guidance panel draws the same-task panels and names a week one task dominated, not a pooled weekly line', () => {
  const doc = mixDoc();
  const t = P.textOf(P.renderRoute(doc, { name: 'guidance', id: null }, {})).replace(/\s+/g, ' ');
  ok(t.includes(P.STRINGS.pairTitle) && t.includes(P.STRINGS.spreadTitle), 'both charts are titled');
  ok(!t.includes('Week by week') && !t.includes('Weekly gain'), 'no pooled weekly gain line');
  ok(t.includes('The guidance added 60 percentage points in the earlier week and added 60 percentage points in the later one.'), t);
  ok(t.includes('One task evaluated in both weeks. 1 not evaluated again, 1 new.'), 'the change of mix is stated');
  ok(t.includes('8 of the 9 were one task (Swamped: task-new)'), 'the dominated week is called out');
  ok(t.includes('90% of checks passed, averaged over the one shared task (9 of 10 checks in 1 eval run)'), 'a point names its rate, its checks and its eval runs');
  eq(P.STRINGS.pairGap(-5, 1), 'The guidance cost 5 percentage points in the earlier week and added 1 percentage point in the later one.');
  // One week only: nothing to compare, and it says so.
  const one = { schema_version: P.SCHEMA_VERSION, generated_at: '2026-11-15T00:00:00Z', skills: [], guidance: { sections: [{ id: 'a', status: 'covered', runs: [wholeRun('2026-11-10T00:00:00Z', 't', 1, 0, 1)] }] } };
  ok(P.textOf(P.weekPairsChart(P.wholeGuidance(one).weekly, Date.parse(one.generated_at))).includes(P.STRINGS.pairOneWeek));
  // Two weeks with no task in common cannot be compared.
  const apart = { schema_version: P.SCHEMA_VERSION, generated_at: '2026-11-15T00:00:00Z', skills: [], guidance: { sections: [{ id: 'a', status: 'covered',
    runs: [wholeRun('2026-11-03T00:00:00Z', 't1', 1, 0, 1), wholeRun('2026-11-10T00:00:00Z', 't2', 1, 0, 1)] }] } };
  ok(P.textOf(P.weekPairsChart(P.wholeGuidance(apart).weekly, Date.parse(apart.generated_at))).includes(P.STRINGS.pairNone));
});

// --- the same-task weekly panels on a skill page and a section page ---------------------
const taskSkillRun = (at, fixtureName, wp, op, total) => ({ at, model: 'example-large-2-0', fixture: fixtureName,
  with: { checks_passed: wp, checks_total: total, trials: 1 }, without: { checks_passed: op, checks_total: total, trials: 1 } });
const taskSectionRun = (at, fixtureName, fp, ap, total) => ({ at, model: 'example-large-2-0', fixture: fixtureName,
  modes: { full: { checks_passed: fp, checks_total: total, trials: 1 }, full_minus_section: { checks_passed: ap, checks_total: total, trials: 1 } } });
/* The same task helps by 60 points in both weeks; in the newer week a new, harder task takes 8 eval runs. */
const subjectRuns = (mk) => [mk('2026-11-03T00:00:00Z', 'task-a', 9, 3, 10), mk('2026-11-10T00:00:00Z', 'task-a', 9, 3, 10)]
  .concat(times(8, (i) => mk('2026-11-1' + (i % 4) + 'T0' + i + ':00:00Z', 'task-new', 5, 10, 10)));
const GEN = '2026-11-15T00:00:00Z';

test('a skill page compares weeks on the shared tasks, so a new harder task does not read as a drop', () => {
  const runs = subjectRuns(taskSkillRun);
  const doc = { schema_version: P.SCHEMA_VERSION, generated_at: GEN, guidance: { sections: [] }, skills: [{ name: 'example-skill-one', status: 'covered', runs }] };
  const pooled = P.weeklyGains(runs, 'skills', Date.parse(GEN));
  ok(pooled[0].gain > 0.5 && pooled[1].gain < 0, 'the pooled weekly gain falls below zero: ' + JSON.stringify(pooled));
  const p = P.weekPairs([{ id: 'example-skill-one', runs }], Date.parse(GEN), 'skills').pairs[0];
  eq(p.shared, 1);
  eq(p.then.with - p.then.without, p.now.with - p.now.without, 'the same gain on the shared task in both weeks');
  eq(p.now.wp + ' of ' + p.now.wt + ' vs ' + p.now.op + ' of ' + p.now.ot, '9 of 10 vs 3 of 10');
  eq(P.skillItems(doc)[0].weekly.pairs.length, 1, 'the item carries the weekly pairs');
  ok(P.skillItems(doc)[0].trend.length === 2, 'the old trend field is kept');
  const t = P.textOf(P.renderRoute(doc, { name: 'skills', id: 'example-skill-one' }, {})).replace(/\s+/g, ' ');
  ok(t.includes(P.STRINGS.pairKinds.skills.title), 'the skills title');
  ok(t.includes('The skill added 60 percentage points in the earlier week and added 60 percentage points in the later one.'), t);
  ok(t.includes('8 of the 9 were one task (task-new)') && !t.includes('Section: ') && !/from 1 section/.test(t), 'the callout names only the fixture');
  ok(t.includes('With the skill, week of') && t.includes('90% of checks passed, averaged over the one shared task (9 of 10 checks in 1 eval run)'), t);
  ok(!t.includes('Weekly gain'), 'no pooled weekly line');
});

test('a section page uses the all-the-guidance vs all-but-this-section pair', () => {
  const runs = subjectRuns(taskSectionRun);
  // Runs of the other pair must not count here.
  runs.push({ at: '2026-11-10T00:00:00Z', model: 'example-large-2-0', fixture: 'task-a', modes: { section: { checks_passed: 0, checks_total: 10, trials: 1 }, none: { checks_passed: 10, checks_total: 10, trials: 1 } } });
  const doc = { schema_version: P.SCHEMA_VERSION, generated_at: GEN, skills: [], guidance: { sections: [{ id: 'example-section', heading: 'Example section', status: 'covered', runs }] } };
  const w = P.sectionItems(doc)[0].weekly;
  eq(w.pairs.length, 1); eq(w.weeks[1].n, 9, 'only runs with both the full and the ablated arm');
  eq(Math.round((w.pairs[0].now.with - w.pairs[0].now.without) * 100), 60);
  const t = P.textOf(P.renderRoute(doc, { name: 'guidance', id: 'example-section' }, {})).replace(/\s+/g, ' ');
  ok(t.includes(P.STRINGS.pairKinds.guidance.title), 'the section title');
  ok(t.includes('The section added 60 percentage points in the earlier week and added 60 percentage points in the later one.'), t);
  ok(t.includes('8 of the 9 were one task (task-new)') && !t.includes('Section: '), 'the callout names only the fixture');
  eq(P.STRINGS.pairGap(-5, 1, 'The section'), 'The section cost 5 percentage points in the earlier week and added 1 percentage point in the later one.');
});

test('weekPairs defaults to the whole-guidance pair, and a kind reads only its own arms', () => {
  const ref = Date.parse(GEN);
  const whole = [{ id: 'a', status: 'covered', runs: [wholeRun('2026-11-03T00:00:00Z', 't', 9, 3, 10), wholeRun('2026-11-10T00:00:00Z', 't', 9, 3, 10)] }];
  eq(JSON.stringify(P.weekPairs(whole, ref)), JSON.stringify(P.weekPairs(whole, ref, 'whole')));
  eq(P.weekPairs(whole, ref).pairs[0].shared, 1);
  eq(P.weekPairs(whole, ref, 'skills').weeks.length, 0, 'whole runs carry no skill arms');
  eq(P.weekPairs(whole, ref, 'guidance').weeks.length, 0, 'a run without the ablated arm is skipped');
});

test('a skill with one week of eval runs says there is nothing to compare and lists the week without a section count', () => {
  const doc = { schema_version: P.SCHEMA_VERSION, generated_at: GEN, guidance: { sections: [] }, skills: [{ name: 'example-skill-one', status: 'covered', runs: [taskSkillRun('2026-11-10T00:00:00Z', 't', 1, 0, 1)] }] };
  const t = P.textOf(P.weekPairsChart(P.skillItems(doc)[0].weekly, Date.parse(GEN), 'skills')).replace(/\s+/g, ' ');
  ok(t.includes(P.STRINGS.pairOneWeek) && t.includes('1 eval run on 1 task.') && !t.includes('section'), t);
});

test('each kind labels its two arms in the tooltips and the aria text', () => {
  const ref = Date.parse(GEN);
  const label = (mk, kind, id, a, b) => {
    const tips = P.findAll(P.weekPairsChart(P.weekPairs([{ id, runs: subjectRuns(mk) }], ref, kind), ref, kind), (x) => x.attrs && x.attrs['data-tip']).map((x) => x.attrs['data-tip']);
    ok(tips.some((x) => x.startsWith(a + ', week of')) && tips.some((x) => x.startsWith(b + ', week of')), kind + ': ' + tips[0]);
  };
  label(taskSkillRun, 'skills', 'k', P.STRINGS.barWith, P.STRINGS.barWithout);
  label(taskSectionRun, 'guidance', 'k', P.STRINGS.barAll, P.STRINGS.barAblated);
});

// --- failure states ---------------------------------------------------------
const mode = 'skills';
test('failure state when the fetch fails', async () => {
  const res = await P.loadData(P.DEFAULT_DATA_URL, () => Promise.reject(new Error('offline')), 1);
  eq(res.ok, false); eq(res.kind, 'fetch');
  const t = P.textOf(P.buildFailure(res, mode));
  ok(t.includes(P.STRINGS.failFetch), 'says it could not load');
  ok(t.includes('explorer/latest.json'), 'names the file');
  ok(t.includes('Try reloading'), 'says what to do');
});
test('failure state on HTTP 404', async () => {
  const res = await P.loadData(P.DEFAULT_DATA_URL, () => Promise.resolve({ ok: false, status: 404 }), 1);
  eq(res.kind, 'fetch');
});
test('failure state on a wrong schema_version', async () => {
  const res = await P.loadData(P.DEFAULT_DATA_URL, () => Promise.resolve({ ok: true, json: () => Promise.resolve({ schema_version: 2 }) }), 1);
  eq(res.ok, false); eq(res.kind, 'schema');
  const t = P.textOf(P.buildFailure(res, 'guidance'));
  ok(t.includes('version 2'), 'names the version it got');
  ok(t.includes('explorer/latest.json'), 'names the file');
});
test('failure state on unreadable JSON', async () => {
  const res = await P.loadData(P.DEFAULT_DATA_URL, () => Promise.resolve({ ok: true, json: () => Promise.reject(new SyntaxError('x')) }), 1);
  eq(res.kind, 'parse');
});
test('a good file loads and is cache-busted', async () => {
  let asked = '';
  const res = await P.loadData(P.DEFAULT_DATA_URL, (u) => { asked = u; return Promise.resolve({ ok: true, json: () => Promise.resolve(fixture) }); }, 42);
  eq(res.ok, true);
  eq(asked, P.DEFAULT_DATA_URL + '?v=42');
});

// --- modes -------------------------------------------------------------------
test('hash routes: Summary by default, subject pages by id, ?subject=guidance and old dashboard tabs redirect', () => {
  const pub = ['summary', 'changes', 'results', 'spend', 'activity'];
  const r = (hash, search, groups) => JSON.stringify(P.parseRoute(hash, search || '', groups || pub));
  eq(r(''), '{"name":"summary","id":null}');
  eq(r('#/nowhere'), '{"name":"summary","id":null}');
  eq(r('', '?subject=guidance'), '{"name":"guidance","id":null}');
  eq(r('#/skills/example-skill-alpha'), '{"name":"skills","id":"example-skill-alpha"}');
  eq(r('#/hooks/push-to-default'), '{"name":"hooks","id":"push-to-default"}');
  eq(r('#/guidance/security'), '{"name":"guidance","id":"security"}');
  eq(r('#/removed'), '{"name":"changes","id":"removed"}', 'the old Removed sub-tab opens the changes list filtered to removals');
  eq(r('#/changes/removed'), '{"name":"changes","id":"removed"}');
  eq(r('#/changes/nonsense'), '{"name":"changes","id":null}');
  eq(r('#/loop'), '{"name":"changes","id":null}', 'old group links still open a page');
  eq(r('#/impact'), '{"name":"spend","id":null}');
  eq(r('#/ops'), '{"name":"activity","id":null}');
  eq(r('#loop'), '{"name":"changes","id":null}');
  eq(r('#/needs'), '{"name":"summary","id":null}', 'the public build has no Needs you group');
  eq(r('#/needs', '', pub.concat(['needs'])), '{"name":"needs","id":null}');
  eq(r('#overview', '', pub.concat(['needs'])), '{"name":"needs","id":null}', 'an old dashboard tab link');
  eq(r('#costbenefit'), '{"name":"spend","id":null}');
  eq(JSON.stringify(P.parseRoute('', '', pub.concat(['needs']), 'needs')), '{"name":"needs","id":null}', 'a build with a home route opens it on an empty address');
  eq(JSON.stringify(P.parseRoute('', '', pub, 'needs')), '{"name":"summary","id":null}', 'a home route the build lacks falls back to Summary');
  eq(JSON.stringify(P.parseRoute('#/nowhere', '', pub.concat(['needs']), 'needs')), '{"name":"needs","id":null}', 'an unknown link opens the build\'s front page');
  eq(P.hashFor('skills', 'a b'), '#/skills/a%20b');
  eq(r(P.hashFor('skills', 'a b')), '{"name":"skills","id":"a b"}');
});
test('the groups are the questions asked, and the Overview opens first', () => {
  eq(JSON.stringify(Object.keys(P.GROUPS)), '["summary","needs","results","changes","evolution","spend","activity","method"]');
  eq(JSON.stringify(Object.keys(P.GROUPS).map((k) => P.STRINGS.groups[k])), '["Overview","Today","Results","Changes","Evolution","Cost","Activity","How it works"]');
  eq(P.groupOf('skills'), 'results');
  eq(P.groupOf('method'), 'method');
  eq(P.groupOf('removed'), 'summary', 'Removed is a filter of Changes, not a route of its own');
  const page = P.renderRoute(fixture, { name: 'summary', id: null }, {});
  const t = P.textOf(page);
  const h1 = P.findAll(page, (n) => n.tag === 'h1').map((n) => P.textOf(n));
  eq(h1.length, 1, 'one title, the front page\'s own');
  ok(h1[0].startsWith('With its guidance, Claude passes '), h1[0]);
  ok(!/Example Adopter/.test(t), 'names no person');
});
test('every route renders without throwing, and a missing subject says so', () => {
  for (const name of ['summary', 'hooks', 'skills', 'guidance', 'method', 'changes', 'evolution', 'spend', 'activity']) {
    ok(P.textOf(P.renderRoute(fixture, { name, id: null }, {})).length > 0, name);
  }
  const t = P.textOf(P.renderRoute(fixture, { name: 'skills', id: 'example-skill-alpha' }, {}));
  ok(t.includes('example-skill-alpha'), 'a subject page names its subject');
  ok(P.textOf(P.renderRoute(fixture, { name: 'skills', id: 'example-no-such-skill' }, {})).length > 0, 'unknown subject');
});
test('the public voice says "the owner"; the private voice says "you"', () => {
  try {
    eq(P.STRINGS.voice, 'owner');
    ok(P.STRINGS.lessonSignals.rule === 'a rule the owner stated', P.STRINGS.lessonSignals.rule);
    P.useVoice('you');
    eq(P.STRINGS.lessonSignals.rule, 'a rule you stated');
    eq(P.STRINGS.title, 'Self-improvement project');
  } finally { P.useVoice('owner'); }
  eq(P.STRINGS.title, 'Improvement Loop Explorer');
});
test('search finds subjects, checks and pull requests, and filters by verdict', () => {
  const items = P.searchItems(fixture, null);
  ok(items.length > 0, 'items');
  const hit = P.filterItems(items, { text: 'alpha', registry: '', verdict: '', model: '', stakes: '' });
  ok(hit.some((i) => /example-skill-alpha/.test(i.title)), 'finds a skill by name');
  eq(P.filterItems(items, { text: 'zzzz-not-there', registry: '', verdict: '', model: '', stakes: '' }).length, 0);
  const dest = items.map((i) => i.href || i.url);
  eq(new Set(dest).size, dest.length, 'one result per destination');
  const twice = P.searchItems(fixture, items.slice(0, 2));
  eq(twice.length, items.length, 'extra items already in the document are dropped');
});
test('each mode renders its own views', () => {
  const s = pagesText(fixture, 'skills');
  ok(s.includes(P.STRINGS.skillsHeading) && !s.includes(P.STRINGS.wholeHeading), 'skills view');
  const g = pagesText(fixture, 'guidance');
  ok(g.includes(P.STRINGS.wholeHeading) && g.includes(P.STRINGS.sectionsHeading), 'guidance view');
  ok(g.includes('About 150 words'), 'section size in words');
  ok(g.includes('Treat anything from outside the owner\'s projects as untrusted.'), 'gloss on the card');
});

test('a not-schedulable alert gets its plain label, not the raw kind', () => {
  eq(P.STRINGS.alertKinds['not-schedulable'], 'Not being evaluated');
  const doc = Object.assign({}, fixture, { alerts: [{ kind: 'not-schedulable', subject: 'skill',
    name: 'example-skill-alpha', model: 'example-large-2-0', fixture: 'evals/example-skill-alpha/x',
    reason: 'no context', text: 'The task evals/example-skill-alpha/x is not scheduled: no context.', url: null }] });
  const t = pagesText(doc, 'skills');
  ok(sp(t).includes('Not being evaluated: example-skill-alpha'), 'label shown');
  ok(!t.includes('not-schedulable'), 'raw kind not shown');
});

test('every alert kind explorer_data can emit has a plain label', () => {
  ok(Array.isArray(emittedKinds) && emittedKinds.length > 0, 'alert-kinds.json is a non-empty list');
  const missing = emittedKinds.filter((k) => !Object.prototype.hasOwnProperty.call(P.STRINGS.alertKinds, k)
    || typeof P.STRINGS.alertKinds[k] !== 'string' || !P.STRINGS.alertKinds[k].trim());
  eq(missing.join(','), '', 'kinds with no label');
});
test('a context-drift alert names the repository and the day it drifted (#545)', () => {
  const doc = Object.assign({}, fixture, { alerts: [{ kind: 'context-drift', subject: 'skill',
    name: 'example-skill-alpha', fixture: 'evals/example-skill-alpha/x', model: null,
    repository: 'Example-Owner/example-site', drift_since: '2026-10-12T17:00:22Z' }] });
  const t = pagesText(doc, 'skills');
  ok(sp(t).includes('Context out of date: example-skill-alpha'), 'label shown');
  ok(t.includes('in Example-Owner/example-site have changed since Oct 12'), 'repository and day shown');
  ok(!t.includes('context-drift'), 'raw kind not shown');
});
test('a loaded-copy alert gets its plain label and names both prefixes (#562)', () => {
  const doc = Object.assign({}, fixture, { alerts: [{ kind: 'loaded-copy', subject: 'skill',
    name: 'example-skill-alpha', surface: 'local', loaded: 'aaaaaaaaaaaa', main: 'bbbbbbbbbbbb' }] });
  const t = pagesText(doc, 'skills');
  ok(sp(t).includes('Sessions load an old copy: example-skill-alpha'), 'label shown');
  ok(t.includes('Most local uses in the last 2 weeks loaded copy aaaaaaaaaaaa, which main did not have at any point in that time. Main is bbbbbbbbbbbb.'), 'worded');
  ok(!t.includes('loaded-copy'), 'raw kind not shown');
});
test('the copies line counts uses by how they compare with main, and null copies show nothing (#562)', () => {
  const doc = JSON.parse(JSON.stringify(fixture));
  doc.skills[0].copies = { main: 'bbbbbbbbbbbb', window: { from: '2026-10-19', to: '2026-10-31' }, alert: { local: false, cloud: null },
    loaded: [{ digest: 'bbbbbbbbbbbb', surface: 'local', invocations: 4, vs_main: 'current' },
      { digest: 'cccccccccccc', surface: 'local', invocations: 2, vs_main: 'in-window' },
      { digest: 'aaaaaaaaaaaa', surface: 'local', invocations: 3, vs_main: 'older' },
      { digest: 'unknown:gone', surface: 'local', invocations: 1, vs_main: 'unknown' }] };
  doc.skills[1].copies = { main: null, window: { from: '2026-10-19', to: '2026-10-31' }, loaded: [], alert: { local: null, cloud: null } };
  doc.skills[2].copies = null;
  const t = pagesText(doc, 'skills');
  ok(t.includes('Copies loaded in the last 2 weeks: 6 match main, 3 older, 1 unknown.'), 'counts');
  ok(t.includes(P.STRINGS.copiesNone), 'no uses in the window');
  eq(t.split('Copies loaded in the last 2 weeks').length - 1, 2, 'null copies render nothing');
  ok(!pagesText(fixture, 'skills').includes('Copies loaded'), 'no copies anywhere, no line');
});
test('the fires-without-results line is worded as past events since the oldest counted fire (#555)', () => {
  const f = { window_days: 14, since: '2026-10-19T14:00:00Z', without_results: 10, rejected: 2,
    sweeps: [{ start: '2026-10-31T13:03:00Z', end: '2026-10-31T13:20:00Z', fires: 3 },
      { start: '2026-11-01T05:43:00Z', end: '2026-11-01T06:06:00Z', fires: 6 },
      { start: '2026-11-01T15:55:00Z', end: '2026-11-01T15:55:00Z', fires: 1 }] };
  for (const m of ['skills', 'guidance']) {
    const t = P.textOf(P.buildPage(Object.assign({}, fixture, { fires_without_results: f }), m, {}));
    ok(sp(t).includes('10 fires since Oct 19 produced no results (3 sweeps); 2 produced results that did not validate.'), m + ' line shown');
    const withTotal = P.textOf(P.buildPage(Object.assign({}, fixture, { fires_without_results: Object.assign({}, f, { counted: 40 }) }), m, {}));
    ok(sp(withTotal).includes('10 of 40 fires since Oct 19 produced no results (3 sweeps); 2 of 40 produced results that did not validate.'), m + ' says out of how many');
  }
  const one = Object.assign({}, f, { without_results: 1, rejected: 0, sweeps: [f.sweeps[2]] });
  ok(P.textOf(P.buildPage(Object.assign({}, fixture, { fires_without_results: one }), 'skills', {}))
    .replace(/\s+/g, ' ').replace(/ ([);,.:])/g, '$1').includes('1 fire since Oct 19 produced no results (1 sweep); 0 produced results that did not validate.'), 'singular');
  for (const quiet of [null, undefined, Object.assign({}, f, { without_results: 0, rejected: 0, sweeps: [] })]) {
    const t = P.textOf(P.buildPage(Object.assign({}, fixture, { fires_without_results: quiet }), 'skills', {}));
    ok(!t.includes('produced no results'), 'no line for ' + JSON.stringify(quiet));
  }
});

// --- glosses -----------------------------------------------------------------
// That every section has one is test/issues/test_issue_evolution.py's to check
// (explorer/glosses.yml); the page only shows what the document carries.
test('a section without a gloss shows a fallback, never a blank card', () => {
  const doc = JSON.parse(JSON.stringify(fixture));
  doc.guidance.sections = [{ id: 'no-such-section', heading: 'No such section', bytes: 60, status: 'gap', runs: [] }];
  const t = pagesText(doc, 'guidance');
  ok(t.includes(P.GLOSS_MISSING), 'fallback gloss shown');
  doc.guidance.sections[0].description = 'What an older document says.';
  ok(pagesText(doc, 'guidance').includes('What an older document says.'), 'the description stands in for a missing gloss');
});

// --- data URL override ---------------------------------------------------------
test('?data accepts only localhost, 127.0.0.1 and this repo on raw.githubusercontent.com', () => {
  ok(P.allowedDataUrl('http://localhost:8000/test/fixture.json'), 'localhost');
  ok(P.allowedDataUrl('http://127.0.0.1:8000/x.json'), '127.0.0.1');
  ok(P.allowedDataUrl('https://raw.githubusercontent.com/' + DATA_REPO + '/persistent/eval-results/explorer/latest.json'), 'repo');
  for (const bad of ['https://evil.example.com/x.json', 'http://localhost.evil.example.com/x', 'http://localhost@evil.example.com/x',
    'http://127.0.0.1.example.com/x', 'https://localhost/x', 'javascript:alert(1)', 'data:application/json,{}',
    'https://raw.githubusercontent.com/' + DATA_REPO.split('/')[0] + '/other/main/x.json', 'https://raw.githubusercontent.com/' + DATA_REPO + '-x/main/x',
    'https://raw.githubusercontent.com/' + DATA_REPO + '/../other/x', 'http://raw.githubusercontent.com/' + DATA_REPO + '/x']) {
    eq(P.allowedDataUrl(bad), null, bad);
  }
  eq(P.dataUrlFromSearch('').url, P.DEFAULT_DATA_URL);
  eq(P.dataUrlFromSearch('?data=https://evil.example.com/x').error, 'badurl');
  eq(P.dataUrlFromSearch('?data=http://localhost:8000/test/fixture.json').url, 'http://localhost:8000/test/fixture.json');
});

// --- lessons (the owner, 2026-11-03) ---------------------------------------------------
const lessonRows = (page) => P.findAll(page, (n) => n.tag === 'tr' && n.children.some((c) => c.tag === 'td'))
  .map((tr) => tr.children.filter((c) => c.tag === 'td').map((td) => P.textOf(td).replace(/\s+/g, ' ').trim()));
const lessonsSection = (doc, mode) => P.lessonsView(doc, mode);

test('lesson titles mirror the miner\'s card titles', () => {
  eq(P.lessonTitle('tool-edit'), 'Edit tool calls kept failing');
  eq(P.lessonTitle('tool-bash-make'), 'Bash make commands kept failing');
  eq(P.lessonTitle('red-ci-example-site'), 'Red CI after pushes in example-site');
  eq(P.lessonTitle('skill:example-skill-alpha'), 'example-skill-alpha');
  eq(P.lessonTitle('guidance:security', { security: 'Security' }), 'Security');
  eq(P.lessonTitle('guidance:example-unknown-section', {}), 'example-unknown-section');
  eq(P.lessonTitle('tool-bash-someone@example.com'), 'Bash ' + P.STRINGS.hidden + ' commands kept failing');
});

test('the skills view lists new-skill and skill items with kind, source, seen, dates and status', () => {
  const sec = lessonsSection(fixture, 'skills');
  const t = P.textOf(sec);
  ok(t.includes(P.STRINGS.lessonsHeading), 'heading');
  ok(t.includes(P.STRINGS.lessonsLead('Oct 30')), 'the lead names the transcripts and the day: ' + t);
  const about = P.findAll(sec, (n) => n.tag === 'details' && n.attrs.class === 'how').map((n) => P.textOf(n)).join(' ');
  ok(P.STRINGS.lessonsAboutList.includes('transcripts') && about.includes(P.STRINGS.lessonsAboutList), 'the section says the proposals come from session transcripts');
  ok(about.includes(P.STRINGS.lessonDrafting), 'and how one is drafted');
  const rows = lessonRows(sec);
  eq(rows.length, 6, 'three miner rows, then three issue rows');
  eq(rows[0].join(' | '), 'Bash make commands kept failing New skill idea · first seen Oct 1 Session transcripts (Windows and WSL): a tool call kept failing ×7 | Draft #41 (open) | 7 times | Oct 29');
  eq(rows[1].join(' | '), 'Red CI after pushes in example-site New skill idea · first seen Oct 2 Session transcripts (WSL): CI went red after a push ×5 | Not drafted yet | 5 times | Oct 28');
  eq(rows[2].join(' | '), 'example-skill-alpha Change to a skill · first seen Oct 10 Session transcripts (cloud): a rule the owner stated ×3 | Queued for the loop: raises this skill\'s priority for an eval run | 3 times | Oct 20');
  const hrefs = P.findAll(sec, (n) => n.tag === 'a').map((n) => n.attrs.href);
  eq(hrefs[0], 'https://github.com/Adam-S-Daniel/adam-agentskills/pull/41');
  ok(P.findAll(sec, (n) => n.attrs && n.attrs.class === 'tablewrap').length === 2, 'the open table scrolls inside .tablewrap, the closed one sits in its fold');
});

test('the guidance view lists guidance items by their heading', () => {
  const rows = lessonRows(lessonsSection(fixture, 'guidance'));
  eq(rows.length, 2);
  eq(rows[0][0], 'Security Change to the guidance · first seen Oct 11 Session transcripts (WSL): a rule the owner stated ×2');
  eq(rows[1][0], 'example-unknown-section Idea for an eval · first seen Oct 12 Session transcripts (another computer): a correction the owner made ×1');
});

test('the left-out note counts memory notes, git checks and private subjects, omitting zero parts', () => {
  const t = P.textOf(lessonsSection(fixture, 'skills'));
  ok(t.includes('Left out on purpose: 2 personal memory notes, 1 proposed hard check and 4 about private skills or repos. No session text is published.'), t);
  const one = P.textOf(lessonsSection({ lessons: { date: '2026-10-30', items: [], left_out: { memory_note: 0, agent_check: 0, private: 1, other: 3 } } }, 'skills'));
  ok(one.includes('Left out on purpose: 1 about private skills or repos. No session text is published.'), one);
  ok(one.includes(P.STRINGS.lessonsEmptySkills), one);
  const none = P.textOf(lessonsSection({ lessons: { date: '2026-10-30', items: [], left_out: {} } }, 'guidance'));
  ok(!none.includes('Left out') && none.includes(P.STRINGS.lessonNoText), none);
});

test('null or malformed lessons say none were available, and bad items are skipped', () => {
  for (const L of [null, undefined, 'x', { date: 'soon', items: [] }, { date: '2026-10-30' }]) {
    const t = P.textOf(lessonsSection({ lessons: L }, 'skills'));
    ok(t.includes(P.STRINGS.lessonsNone), JSON.stringify(L));
  }
  const good = { kind: 'skill-edit', subject: 'skill:example-skill-beta', evidence_count: 2, first_seen: '2026-10-01', last_seen: '2026-10-02' };
  const bad = [null, { ...good, kind: 'memory-note' }, { ...good, evidence_count: 1.5 }, { ...good, first_seen: 'x' },
    { ...good, subject: 7 }];
  const rows = lessonRows(lessonsSection({ lessons: { date: '2026-10-30', items: bad.concat([good]), left_out: {} } }, 'skills'));
  eq(rows.length, 1);
  eq(rows[0][0], 'example-skill-beta Change to a skill · first seen Oct 1 Session transcripts', 'no sources or signals: the bare label');
  const odd = P.lessonItem({ ...good, kind: 'new-skill', sources: ['moon', 'wsl'], signals: { 'skill-invoked': 4, rule: 'x', abandoned: 2 },
    draft: { number: 3, state: 'open', url: 'https://example.com/pull/3' } });
  eq(JSON.stringify(odd.sources), '["wsl"]');
  eq(JSON.stringify(odd.signals), '[{"signal":"abandoned","n":2}]');
  eq(odd.draft, null, 'a draft not on github.com is dropped');
});

test('a rejected or family-closed draft shows its decision and folds away (#1246)', () => {
  const base = { kind: 'new-skill', evidence_count: 3, first_seen: '2026-10-01', last_seen: '2026-10-02' };
  const items = [{ ...base, subject: 'tool-edit', draft: { state: 'rejected' } },
    { ...base, subject: 'tool-bash-cd', draft: { state: 'family-closed' } }];
  const sec = lessonsSection({ lessons: { date: '2026-10-30', items: items, left_out: {} } }, 'skills');
  const rows = lessonRows(sec);
  eq(rows.map((r) => r[1]).sort().join(' / '), Object.values(P.STRINGS.lessonDraftDecisions).sort().join(' / '));
  eq(P.findAll(sec, (n) => n.tag === 'details' && n.attrs.class === 'history').length, 1, 'decided proposals fold under the closed rows');
  for (const d of [{ state: 'accepted' }, { state: 'rejected', number: 3 }, { state: 'toString' }]) {
    eq(P.lessonItem({ ...base, subject: 'x', draft: d }).draft, null, JSON.stringify(d));
  }
});

test('issue lessons show in the skills view after the miner rows, with their source and a link', () => {
  const sec = lessonsSection(fixture, 'skills');
  const rows = lessonRows(sec);
  eq(rows.length, 6);
  eq(rows[3].join(' | '), '3 facts for docs/EXAMPLE.md in example-adopter/example-repo Fact to move into a repo · Claude\'s auto-memory · first seen Oct 29 | #17 (open) | — | —');
  eq(rows[4].join(' | '), 'New skill: example-new-skill New skill idea · The owner\'s proposal · first seen Oct 27 | #88 (open) | — | —');
  // A closed one folds away under the open rows.
  eq(rows[5].join(' | '), '1 agent check in example-adopter-two/example-site Fact to move into a repo · Claude\'s auto-memory · first seen Oct 28 | #5 (closed) | — | —');
  eq(P.findAll(sec, (n) => n.tag === 'details' && n.attrs.class === 'history').length, 1, 'one fold for the closed rows');
  const hrefs = P.findAll(sec, (n) => n.tag === 'a').map((n) => n.attrs.href);
  eq(hrefs.filter((u) => u === 'https://github.com/Adam-S-Daniel/example-repo/issues/17').length, 1, 'the issue link: ' + hrefs.join(' '));
  eq(lessonRows(lessonsSection(fixture, 'guidance')).length, 2, 'the guidance view shows no issue rows');
});

test('issue lessons alone still render, and bad issues are skipped', () => {
  const good = fixture.lessons.issues[0];
  const bad = [null, { ...good, source: 'rumor' }, { ...good, url: 'https://example.com/x' }, { ...good, repo: 'no-slash' },
    { ...good, state: 'merged' }, { ...good, opened: '2026-10' }, { ...fixture.lessons.issues[2], target: null }];
  const sec = lessonsSection({ lessons: { date: null, items: null, left_out: null, issues: bad.concat([good]) } }, 'skills');
  const t = P.textOf(sec);
  ok(t.includes(P.STRINGS.lessonMinerNone) && !t.includes('Left out'), t);
  eq(lessonRows(sec).length, 1);
  const bare = P.textOf(lessonsSection({ lessons: { date: null, items: null, left_out: null,
    issues: [{ ...good, count: null, target: null }] } }, 'skills'));
  ok(bare.includes('Facts in example-adopter/example-repo'), 'no count or target: ' + bare);
  ok(P.textOf(lessonsSection({ lessons: { date: null, items: null, left_out: null, issues: [] } }, 'skills')).includes(P.STRINGS.lessonsNone));
});

test('lesson proposals render once, on the Loop page, not under the subject lists', () => {
  const loop = P.textOf(P.renderRoute(fixture, { name: 'changes', id: null }, {}));
  ok(loop.includes(P.STRINGS.lessonsHeading), 'on Loop');
  for (const m of ['skills', 'guidance']) ok(!pagesText(fixture, m).includes(P.STRINGS.lessonsHeading), m);
  const method = P.textOf(P.renderRoute(fixture, { name: 'method', id: null }, {}));
  ok(method.includes(P.STRINGS.rosterHeading), 'the roster is on How the evals work');
});

// --- privacy ----------------------------------------------------------------------
test('no @, /home/ or cse_ string from the data reaches rendered text', () => {
  for (const m of ['skills', 'guidance']) {
    const page = P.buildPage(fixture, m, {});
    const t = P.textOf(page);
    for (const bad of ['@', '/home/', 'cse_']) ok(!t.includes(bad), m + ' mode text contains ' + bad);
    const hrefs = P.findAll(page, (n) => n.tag === 'a').map((n) => n.attrs.href);
    ok(hrefs.length > 0, 'some links rendered');
    const outside = hrefs.filter((u) => !u.startsWith('https://github.com/') && !/^#\/[a-z]+(\/[A-Za-z0-9%._-]+)?$/.test(u));
    ok(outside.length === 0, 'only github.com links and this page\'s own routes: ' + outside.join(' '));
  }
});
test('no markup is built from data strings', () => {
  ok(!/innerHTML|outerHTML|insertAdjacentHTML|document\.write/.test(html), 'page must not use HTML-string sinks');
});

// --- weekly panel with no data ----------------------------------------------------------
test('weekPairsChart: no weeks gives the none caption and no svg', () => {
  const n = P.weekPairsChart({ weeks: [], pairs: [] }, Date.UTC(2026, 6, 1), 'skills');
  eq(P.findAll(n, (x) => x.tag === 'svg').length, 0);
  eq(P.textOf(n).trim(), P.STRINGS.trendNone);
});

test('a section page draws all the guidance against all but the section as range bars, with a named key', () => {
  const page = subjectPages(fixture, 'guidance');
  const key = P.findAll(page, (n) => n.attrs && n.attrs.class === 'rbkey').map((n) => P.textOf(n)).join(' ');
  ok(key.includes(P.STRINGS.barAll), 'an All the guidance key');
  ok(key.includes(P.STRINGS.barAblated), 'an All but this section key');
  const bars = P.findAll(page, (n) => n.attrs && /^rb( |$)/.test(n.attrs.class || ''));
  ok(bars.length > 0 && bars.every((n) => n.attrs.role === 'img' && /\d+ of \d+ checks passed with it, \d+ of \d+ without\./.test(n.attrs['aria-label'])), 'every bar says its counts');
  ok(!/Line:/.test(JSON.stringify(page)), 'no tick-line legend');
  ok(!/\brules?\b/i.test(P.STRINGS.barNone + P.STRINGS.barAll + P.STRINGS.barAblated + P.STRINGS.colNone + P.STRINGS.colFull), 'bars and columns say guidance or section, not rules');
});

// --- trending toward removal, definitions, chart titles, the summary ---------------------
const trendDoc = () => Object.assign({}, fixture, { alerts: [
  { kind: 'regression', subject: 'skill', name: 'example-skill-gamma', model: 'example-large-2-0', fixture: 'fx-one', verdict: 'lost-delta', measure: 'advantage',
    previous: 0.16666666666666663, current: 0, text: 'x', url: 'https://github.com/example-owner/example-repo/issues/846' },
  { kind: 'regression', subject: 'skill', name: 'example-skill-gamma', model: 'example-small-2-0', fixture: 'fx-two', verdict: 'regressed', measure: 'judge',
    previous: 8, current: 6.5, drop: 1.5000000000000009, threshold: 1, noise: 0.472189541352795, text: 'x', url: 'https://github.com/example-owner/example-repo/issues/846' },
  { kind: 'retire', subject: 'skill', name: 'example-skill-beta', text: 'due for removal.', url: null }] });
test('regression alerts become one Trending toward removal row per subject, models and fixtures folded in', () => {
  const rows = P.trendingRows(trendDoc(), 'all');
  eq(rows.length, 1, 'one subject, one row');
  eq(rows[0].models.length, 2, 'both models in the row');
  eq(rows[0].changes.length, 2);
  eq(rows[0].urls.length, 1, 'one issue link');
  const t = sp(pagesText(trendDoc(), 'skills'));
  ok(t.includes(P.STRINGS.trendingHeading) && t.includes('Expected'), 'section and its one-line note');
  ok(t.includes('On eval fx-one, the skill\'s lead over running without it (the share of checks passed with it minus without it) fell from 17 to 0 percentage points.'), t);
  ok(t.includes('On eval fx-two, judge score (0 to 10) fell from 8.00 to 6.50, a drop of 1.50. An alert needs a drop of at least 1.00 on the 0 to 10 judge score scale that is also bigger than the usual variation from one eval run to the next (0.47).'), t);
  ok(!t.includes('Checks passed:'), 'no counts, no counts sentence');
  ok(!/\d\.\d{3,}/.test(t), 'every displayed number is rounded to 2 decimals');
  ok(!t.includes('Getting worse') && !t.includes('with minus without'), 'old wording gone');
  ok(/Issue #846/.test(t), 'details link');
  ok(t.includes('Suggested for removal'), 'other alerts stay in Alerts');
  ok(!sp(P.textOf(P.buildPage(Object.assign({}, trendDoc(), { alerts: [] }), 'skills', {}))).includes(P.STRINGS.trendingHeading), 'hidden when empty');
});
test('an older regression alert that words itself still has its decimals rounded', () => {
  const d = Object.assign({}, fixture, { alerts: [{ kind: 'regression', subject: 'skill', name: 'example-skill-gamma',
    text: 'example-skill-gamma regressed: the judge mean fell by 1.5000000000000009 (threshold 1.0, noise 0.472189541352795).' }] });
  const t = pagesText(d, 'skills');
  // Every alert has carried its figures since the regression document gained
  // them, so its own text is only a fallback, shown as written with its numbers rounded.
  ok(sp(t).includes('fell by 1.50 (threshold 1.0, noise 0.47)') && !sp(t).includes('0.472189541352795'), 'legacy text has its decimals rounded: ' + sp(t));
});
const win = (passed, total, judge, runs) => ({ runs: runs || 4, trials: 12, checks_passed: passed, checks_total: total, judge_mean: judge === undefined ? null : judge });
const countsDoc = (alert) => Object.assign({}, fixture, { alerts: [Object.assign({ kind: 'regression', subject: 'skill', name: 'example-skill-gamma', model: 'example-large-2-0', verdict: 'regressed', text: 'x', url: null }, alert)] });
const trendText = (alert) => sp(P.textOf(P.buildPage(countsDoc(alert), 'skills', {})));
test('a judge row says from, to, the 0 to 10 scale and checks passed out of checks run per window', () => {
  const t = trendText({ measure: 'judge', previous: 7.0666666, current: 5.5666666, drop: 1.5, threshold: 1, noise: 0.472,
    counts: { with: { previous: win(40, 48, 7.0666666), current: win(38, 48, 5.5666666) }, without: null } });
  ok(t.includes('Judge score (0 to 10) fell from 7.07 to 5.57, a drop of 1.50. An alert needs a drop of at least 1.00 on the 0 to 10 judge score scale that is also bigger than the usual variation from one eval run to the next (0.47). Checks passed: 40 of 48 in the earlier 4 eval runs, 38 of 48 in the latest 4.'), t);
});
test('an objective row gives the share and the checks behind it, plus the judge scores when present', () => {
  const t = trendText({ measure: 'objective', previous: 0.75, current: 0.25, drop: 0.5, threshold: 0.15, noise: 0.05,
    counts: { with: { previous: win(36, 48, 7.5), current: win(12, 48, 6) }, without: null } });
  ok(t.includes('Checks passed fell from 75% (36 of 48) in the earlier 4 eval runs to 25% (12 of 48) in the latest 4. An alert needs a drop of at least 15 percentage points that is also bigger than the usual variation from one eval run to the next (5 points). Judge score (0 to 10): 7.50 earlier, 6.00 lately.'), t);
  const bare = trendText({ measure: 'objective', previous: 0.75, current: 0.25, drop: 0.5, threshold: 0.15, noise: 0.05 });
  ok(trendText({ fixture: 'fx-one', measure: 'objective', previous: 0.75, current: 0.25, drop: 0.5, threshold: 0.15, noise: 0.05 }).includes('On eval fx-one, checks passed fell from 75% to 25%.'), 'lowercase after a fixture');
  ok(bare.includes('Checks passed fell from 75% to 25%.') && !bare.includes('36 of 48'), bare);
});
test('an advantage row gives checks passed with and without the subject and the lead in percentage points', () => {
  const t = trendText({ verdict: 'lost-delta', measure: 'advantage', previous: 1 / 6, current: 0,
    counts: { with: { previous: win(30, 36, 8, 3), current: win(24, 36, 7, 3) }, without: { previous: win(24, 36, null, 3), current: win(24, 36, null, 3) } } });
  ok(t.includes('With the skill, 30 of 36 checks passed (83%) earlier and 24 of 36 (67%) lately; without it, 24 of 36 (67%) and 24 of 36 (67%). The skill\'s lead fell from 17 to 0 percentage points. Judge score (0 to 10) with the skill: 8.00 earlier, 7.00 lately.'), t);
});
test('the trending terms are tappable definitions', () => {
  const kids = [];
  (function walk(n) { if (n && typeof n === 'object') { kids.push(n); (n.children || []).forEach(walk); } })(P.buildPage(countsDoc({ measure: 'advantage', previous: 0.2, current: 0,
    counts: { with: { previous: win(30, 36, 8, 3), current: win(24, 36, 7, 3) }, without: null } }), 'skills', {}));
  const labels = kids.filter((n) => n.tag === 'button' && n.attrs && n.attrs['data-def']).map((n) => n.attrs['data-def-title']);
  for (const k of ['Judge score', 'Check', 'Percentage point']) ok(labels.includes(k), k + ' is a term');
  for (const k of ['judgeScore', 'percentagePoint']) ok(P.defn(k).tag === 'button', k);
});
test('number display rounds to 2 decimals and keeps the sign', () => {
  eq(P.fmt2(1.5000000000000009), '1.50'); eq(P.fmt2(-0.001), '0.00'); eq(P.fmtSigned2(0.1666), '+0.17'); eq(P.fmtSigned2(-0.25), '\u22120.25'); eq(P.fmtSigned2(0), '0.00');
});
test('a definition term is a real button with aria-expanded and aria-controls', () => {
  const t = P.term('widget', 'What a widget is.');
  eq(t.tag, 'button'); eq(t.attrs.type, 'button'); eq(t.attrs['aria-expanded'], 'false'); ok(t.attrs['aria-controls'], 'aria-controls');
  eq(typeof t.attrs.onclick, 'function');
  eq(P.defn('no-such-term', 'plain'), 'plain', 'an unknown term is text, not a dead button');
  for (const k of ['fire', 'sweep', 'run', 'trial', 'fixture', 'arm', 'subject', 'verdict', 'building', 'decisive', 'trending']) {
    ok(P.defn(k).tag === 'button', k + ' is defined');
  }
});
test('every chart has a title above it and every legend item is a definition button', () => {
  for (const mode of ['skills', 'guidance']) {
    const page = subjectPages(fixture, mode);
    const kids = [];
    (function walk(n) { if (n && typeof n === 'object') { kids.push(n); n.children.forEach(walk); } })(page);
    const charts = kids.filter((n) => n.tag === 'svg');
    ok(charts.length > 0, mode + ' has charts');
    let titled = 0;
    (function walk(n) {
      if (!n || typeof n !== 'object') return;
      n.children.forEach((c, i) => { if (c && c.tag === 'svg' && i > 0) { let j = i - 1; while (j > 0 && n.children[j] && n.children[j].attrs && n.children[j].attrs.class === 'model') j--; const prev = n.children[j]; if (prev && prev.attrs && (prev.attrs.class === 'chart-title' || prev.attrs.class === 'pair-head')) titled++; } walk(c); });
    })(page);
    eq(titled, charts.length, mode + ': every chart is titled');
    for (const lg of P.findAll(page, (n) => n.attrs && n.attrs.class === 'legend')) {
      for (const item of lg.children) ok(P.findAll(item, (n) => n.tag === 'button').length === 1, 'legend item is a button: ' + P.textOf(item));
    }
    // The range bars' keys are defined in the fold under them.
    const D = P.STRINGS.barDefs;
    const arms = mode === 'guidance' ? [[P.STRINGS.barAll, D.all], [P.STRINGS.barAblated, D.ablated], [P.STRINGS.barSection, D.section], [P.STRINGS.barNone, D.none]]
      : [[P.STRINGS.barWith, D.with], [P.STRINGS.barWithout, D.without]];
    const folds = P.findAll(page, (n) => n.tag === 'details' && n.attrs.class === 'how').map((n) => P.textOf(n).replace(/\s+/g, ' ')).join(' ');
    for (const [name, def] of arms) ok(folds.replace(/ :/g, ':').includes(name + ': ' + def), mode + ': ' + name + ' is defined');
  }
});
test('the summary has one fold dating each source, with no separate built line', () => {
  const line = sp(P.textOf(P.asOfLine(fixture, Date.parse(fixture.generated_at))));
  ok(/^Data times /.test(line) && !/Built |Read at build/.test(line) && /fixture checks \d+:\d\d [AP]M/.test(line), line);
  const page = P.renderRoute(fixture, { name: 'summary', id: null }, {});
  const t = sp(P.textOf(page));
  eq(P.findAll(page, (n) => n.attrs && n.attrs.class === 'asof-times').length, 1, 'one fold');
  eq(P.findAll(page, (n) => n.attrs && /\btimes-line\b/.test(n.attrs.class || '')).length, 0, 'no second data-times line');
  ok(!/Data as of/.test(t), 'the separate Data as of tile is gone');
});
test('the skills tile counts every state, the untested ones too, each a definition button', () => {
  const t = P.renderRoute(fixture, { name: 'summary', id: null }, {});
  const tile = P.findAll(t, (n) => n.attrs && n.attrs.class && /\btile\b/.test(n.attrs.class) && P.textOf(n).includes(P.STRINGS.tileSkills))[0];
  ok(tile, 'tile');
  ok(P.findAll(tile, (n) => n.tag === 'button').length >= 2, 'states are buttons');
  eq(P.findAll(tile, (n) => n.tag === 'a').length, 1, 'one link per tile, never a button inside a link');
  ok(/\d+ (helps|no measurable|not enough data|early sign)/i.test(sp(P.textOf(tile))), sp(P.textOf(tile)));
});
test('the hooks tile leads with the last full week and shows the week in progress apart', () => {
  const d = Object.assign({}, fixture, { generated_at: '2026-11-12T16:02:23Z', hooks: Object.assign({}, fixture.hooks, { totals: {
    local: [{ week: '2026-11-02', blocked: 4, invocations: 9 }, { week: '2026-11-09', blocked: 1, invocations: 2 }], ci: [{ week: '2026-11-02', blocked: 2, invocations: 5 }] } }) });
  const t = P.hookTile(d, 6);
  eq(t.last.week, '2026-11-02'); eq(t.last.blocked, 6); eq(t.last.local, 4); eq(t.last.ci, 2);
  eq(t.now.blocked, 1); ok(t.now.partial, 'the current week is partial'); eq(t.days, 4);
  eq(t.weeks.map((w) => w.week).join(','), '2026-11-02,2026-11-09', 'no weeks before the data starts');
  eq(t.cloud, false, 'no cloud totals reads as not counted');
  const page = P.renderRoute(d, { name: 'summary', id: null }, {});
  const tile = P.findAll(page, (n) => n.attrs && n.attrs.class && /\btile\b/.test(n.attrs.class) && P.textOf(n).includes(P.STRINGS.tileHooks))[0];
  const text = sp(P.textOf(tile));
  ok(text.includes('6 commits and pushes blocked the week of Nov 2: 4 on'), 'headline is the last full week: ' + text);
  ok(text.includes('This week so far (4 days): 1.'), text);
  ok(text.includes(P.STRINGS.hooksCloudNot), 'says cloud is not counted');
  const cloud = Object.assign({}, d, { hooks: Object.assign({}, d.hooks, { cloud_from: '2026-11-09', totals: Object.assign({}, d.hooks.totals, { cloud: [{ week: '2026-11-09', blocked: 2, invocations: 3 }] }) }) });
  const t2 = P.hookTile(cloud, 6);
  eq(t2.cloud, true); eq(t2.now.blocked, 3, 'cloud blocks count in the week');
  ok(!sp(P.textOf(P.renderRoute(cloud, { name: 'summary', id: null }, {}))).includes(P.STRINGS.hooksCloudNot), 'no not-counted line once cloud is counted');
  ok(sp(P.textOf(P.renderRoute(d, { name: 'hooks', id: null }, {}))).includes(P.STRINGS.hooksCloudNotLong), 'the hooks page says cloud is not counted');
});
test('the hooks tile counts quiet window weeks as zero and handles the week edges', () => {
  const base = { hooks: Object.assign({}, fixture.hooks, { window: { weeks: 8, from: '2026-10-19', to: '2026-11-12' }, totals: { local: [{ week: '2026-11-09', blocked: 1, invocations: 2 }], ci: [] } }) };
  const t = P.hookTile(Object.assign({}, fixture, base, { generated_at: '2026-11-12T16:00:00Z' }), 6);
  eq(t.last.blocked, 0, 'a measured quiet week is 0, not missing'); eq(t.weeks.length, 4);
  eq(P.hookTile(Object.assign({}, fixture, base, { generated_at: '2026-11-09T00:00:00Z' }), 6).days, 1, 'Monday 00:00 is day 1');
  eq(P.hookTile(Object.assign({}, fixture, base, { generated_at: '2026-11-15T23:59:00Z' }), 6).days, 7, 'Sunday is day 7');
  eq(P.hookTile(Object.assign({}, fixture, base, { generated_at: null }), 6), null, 'no document time, no tile data');
});
test('the public summary has no alerts tile or alerts list', () => {
  const t = sp(P.textOf(P.renderRoute(fixture, { name: 'summary', id: null }, {})));
  ok(!t.includes(P.STRINGS.tileAlerts + ' '), 'no alerts tile: ' + t.slice(0, 400));
  ok(!t.includes(P.STRINGS.alertsHeading), 'no alerts list');
});

// --- checks table: runs, blocks and verdict words ---------------------------------------
function hooksDoc() {
  const use = (surface, runs, blocked) => [{ week: '2026-11-02', surface, repo: 'example-adopter/example', invocations: runs, blocked, overridden: null }];
  const chk = (name, uses, totals, verdict, reason) => ({ name, where: 'fleet', repo: null, source_url: null, use: uses, window_totals: totals, verdict, verdict_reason: reason, overrides_measured: false });
  return Object.assign({}, fixture, { hooks: { window: { weeks: 8, from: '2026-09-14', to: '2026-11-09' }, policy: { max_override_rate: 0.2, min_private_repos: 3 }, unlisted: 0, private_repos_shown: false, totals: null, checks: [
    chk('pr-tldr', use('ci', null, 4), { invocations: null, invocations_counted: 0, blocked: 4, overridden: null, override_rate: null }, 'earning', 'blocked in 8 weeks; no source counts its overrides'),
    chk('dated-phrasing', use('local', 40, 0), { invocations: 40, invocations_counted: 40, blocked: 0, overridden: null, override_rate: null }, 'never-blocked', 'ran 40 times in 8 weeks, blocked none'),
    chk('counted-block', use('local', 30, 4), { invocations: 30, invocations_counted: 30, blocked: 4, overridden: null, override_rate: null }, 'earning', 'blocked in 8 weeks; no source counts its overrides'),
    chk('mixed-ci', use('ci', null, 2).concat(use('local', 25, 1)), { invocations: null, invocations_counted: 25, blocked: 3, overridden: null, override_rate: null }, 'earning', 'blocked in 8 weeks; no source counts its overrides'),
    chk('agents-md-size', [], { invocations: 0, invocations_counted: 0, blocked: 0, overridden: null, override_rate: null }, 'never-ran', 'no recorded runs in 8 weeks')
  ] } });
}
test('the checks table never shows a run count below its block count, and says what is not counted', () => {
  const page = P.renderRoute(hooksDoc(), { name: 'hooks', id: null }, {});
  const t = sp(P.textOf(page));
  eq(heads(page).join(','), 'Check,Status,Blocked,Hook runs,Since');
  ok(t.includes('Counts for the 8 weeks from Sep 14 to Nov 9.'), 'the window is named over the table: ' + t);
  const folds = P.findAll(page, (n) => n.tag === 'details' && n.attrs.class === 'how').map((n) => P.textOf(n)).join(' ');
  ok(folds.includes(P.STRINGS.hookRunsNote) && P.STRINGS.hookRunsNote.includes('no check\'s CI hook runs are counted'), 'the fold says CI runs are never counted, for any check');
  ok(!t.includes('local, CI not counted'), 'never said per row: ' + t);
  const by = Object.fromEntries(tableRows(page).map((r) => [r[0], r]));
  const counts = (name) => by[name].slice(2, 4).join(' | ');
  eq(counts('mixed-ci'), '3 | 25', 'a check with a red CI run shows its counted runs plainly');
  eq(counts('agents-md-size'), '0 | 0', 'zero counted runs is 0, not "not counted"');
  eq(counts('counted-block'), '4 | 30', 'blocked and runs where runs are counted');
  eq(counts('pr-tldr'), '4 | not counted', 'unknown runs are said to be not counted');
  // The spend page no longer repeats the checks table: it links to this one.
  const spend = P.renderRoute(hooksDoc(), { name: 'spend', id: null }, {});
  ok(!P.textOf(spend).includes('mixed-ci') && P.findAll(spend, (n) => n.tag === 'a' && n.attrs.href === '#/hooks').length > 0, 'one place for check counts');
});
test('the check verdicts say never blocked and never ran, not never fires', () => {
  const t = sp(P.textOf(P.renderRoute(hooksDoc(), { name: 'hooks', id: null }, {})));
  ok(t.includes('Never blocked') && t.includes('Never ran'), t);
  ok(!t.includes('Never fires'), 'the old words are gone');
  const page = sp(P.textOf(P.renderRoute(hooksDoc(), { name: 'hooks', id: 'dated-phrasing' }, {})));
  ok(page.includes('Blocked 0 of 40 hook runs in 8 weeks.'), page);
});


test('the Skills list stays short: lists fold, the unused line is a normal line, private skills keep their badge, cells are short', () => {
  const doc = JSON.parse(JSON.stringify(fixture));
  doc.usage = { from: '2026-09-07T00:00:00Z', to: '2026-10-31T16:37:13Z', sessions_scanned: 10, surface: 'local' };
  P.skillItems(doc).forEach((it) => { doc.skills.find((x) => x.name === it.name).usage = { invocations: 0 }; });
  doc.skills.find((x) => x.name === 'example-skill-alpha').private = true;
  const page = P.buildPage(doc, 'skills', {});
  const unused = P.findAll(page, (n) => n.tag === 'p' && P.textOf(n).includes('evaluated skills were not used'))[0];
  ok(unused && unused.attrs.class === null || unused.attrs.class === undefined, 'a plain paragraph, not the big headline');
  const folds = P.findAll(page, (n) => n.tag === 'details').map((n) => P.textOf(n.children[0]).trim());
  ok(folds.includes(P.STRINGS.coverageLists), 'the coverage lists sit under a fold: ' + folds);
  const row = tableRows(page).find((r) => r[0].startsWith('example-skill-alpha'));
  ok(/Private/i.test(row[0]), 'the private badge is in the table: ' + row[0]);
  ok(tableRows(page).every((r) => r[6].length < 20 && r[7].length < 20), 'use-by and next eval cells are short');
  const trend = P.buildPage(trendDoc(), 'skills', {});
  ok(P.findAll(trend, (n) => n.tag === 'details' && n.attrs.class.includes('trending')).length === 1, 'trending table folded on the list');
  eq(P.findAll(P.renderRoute(trendDoc(), { name: 'changes', id: null }, {}), (n) => n.tag === 'section' && n.attrs.class === 'block trending').length, 1, 'but open on the Changes page');
});

// --- batch D: results pages ---------------------------------------------------------------
const route = (doc, name, id) => P.renderRoute(doc, { name, id: id || null }, {});
const flat = (n) => P.textOf(n).replace(/\s+/g, ' ');
const hookDoc = () => Object.assign({}, fixture, { generated_at: '2026-11-12T20:00:00Z',
  hooks: { window: { from: '2026-08-03', to: '2026-11-12', weeks: 8 }, policy: {}, unlisted: 0, totals: { local: [], ci: [] }, checks: [
    { name: 'young-check', where: 'fleet', verdict: 'never-blocked', use: [], window_totals: { invocations: 5, blocked: 0 } },
    { name: 'old-check', where: 'fleet', verdict: 'never-blocked', use: [{ week: '2026-09-07', surface: 'local', invocations: 3, blocked: 0 }], window_totals: { invocations: 3, blocked: 0 } },
    { name: 'good-check', where: 'fleet', verdict: 'earning', use: [], window_totals: { invocations: 5, blocked: 2 } }] },
  agent_made: { rule_since: '2026-10-26T00:00:00Z', summary: {}, items: [{ kind: 'check', id: 'young-check', created: '2026-11-04T04:30:00Z', origin: 'agent' }] } });
test('every check that has not earned its place states what happens next, with a date in Eastern time', () => {
  const rows = tableRows(route(hookDoc(), 'hooks'));
  const by = Object.fromEntries(rows.map((r) => [r[0], r]));
  // What happens next sits under the status; Since is the last column.
  const status = (r) => r[1], since = (r) => r[r.length - 1];
  const young = 'Too new to judge: a candidate for removal if it has blocked nothing by Dec 29';
  eq(since(by['young-check']), 'Nov 3', 'the day it was made, in Eastern time');
  eq(status(by['young-check']), 'Never blocked ' + young);
  eq(since(by['old-check']), 'Sep 6', 'no made-by record: the first week it ran');
  eq(status(by['old-check']), 'Never blocked Blocked nothing in its first 8 weeks (to Nov 1): a candidate for removal');
  eq(status(by['good-check']), 'Earning its place', 'nothing is due to happen to it');
  eq(heads(route(hookDoc(), 'hooks')).join(','), 'Check,Status,Blocked,Hook runs,Since');
  ok(flat(route(hookDoc(), 'hooks', 'young-check')).includes(P.STRINGS.colNextStep + ' ' + young), 'the check\'s own page says it too');
  // A first run in the data window's first week may predate the data: Since is unknown, and no date is made up.
  const d2 = hookDoc();
  d2.hooks.checks[1].use = [{ week: '2026-08-03', surface: 'local', invocations: 3, blocked: 0 }];
  const r2 = tableRows(route(d2, 'hooks')).find((r) => r[0] === 'old-check');
  eq(since(r2), '\u2014', 'Since unknown');
  eq(status(r2), 'Never blocked ' + P.STRINGS.hookNext.unknown(), 'no date is made up');
  eq(P.hookItems(d2).find((i) => i.name === 'old-check').since, null);
});
test('the weekly chart caps its axis at the second tallest bar and draws an outlier cut off with its count', () => {
  const wk = (a, b) => ({ label: 'w', a, b });
  const out = [wk(0, 0), wk(498, 0), wk(1, 11), wk(0, 3)];
  const sc = P.weekScale(out);
  eq(sc.top, 11, 'axis stops at the second tallest');
  eq(sc.cut.v, 498);
  const chart = P.weekChart(out, ['Local blocks', 'CI blocks'], 'a', 't', []);
  const rects = P.findAll(chart, (n) => n.tag === 'rect' && n.attrs.fill === 'var(--s2)');
  const heights = rects.map((r) => Number(r.attrs.height));
  ok(Math.max(...heights) > 90, 'the 11 CI blocks fill the axis: ' + heights);
  ok(Math.min(...heights) > 20, 'and the 3 are visibly tall: ' + heights);
  ok(P.findAll(chart, (n) => n.tag === 'text').some((n) => P.textOf(n).trim() === '498'), 'the cut-off bar is labeled 498');
  ok(P.textOf(chart).includes('cut off') && P.textOf(chart).includes('498 local blocks'), 'a note says so');
  eq(P.weekScale([wk(5, 0), wk(9, 0), wk(3, 0)]).cut, null, 'no outlier, no cut');
  eq(P.weekScale([wk(100, 0), wk(100, 0), wk(3, 0)]).cut, null, 'a tie is no outlier');
  eq(P.weekScale([wk(100, 0), wk(10, 0)]).cut, null, 'two bars are never cut');
});
test('the fixture findings name what they are and link each one, and say who clears them', () => {
  const f = (slug) => ({ finding_id: 'skills-evals/fixture-queue-unused-fixture-' + slug, kind: 'broken', severity: 'high', subject: 'guidance/' + slug, url: 'https://github.com/example-owner/example-repo/tree/main/' + slug });
  const d = Object.assign({}, fixture, { fixture_queue: { requests: [], fixtures: [], totals: {}, findings: [f('a'), f('b')] } });
  const page = route(d, 'changes');
  const t = flat(page);
  ok(t.includes('2 evals were added but never ran. The loop files an issue for each one and closes it when the finding clears.'), t);
  ok(!t.includes('need a look') && !t.includes('high severity'), 'the old wording is gone');
  const hrefs = new Set(P.findAll(page, (n) => n.tag === 'a').map((n) => n.attrs.href));
  ok(hrefs.has('https://github.com/example-owner/example-repo/tree/main/a') && hrefs.has('https://github.com/example-owner/example-repo/tree/main/b'), 'each finding links');
});
test('lessons name who acts on each proposal, list open ones by times seen and fold closed ones', () => {
  for (const kind of ['skill-edit', 'guidance-edit', 'fixture-candidate']) ok(P.STRINGS.lessonWaiting[kind].length > 10, kind);
  ok(!P.STRINGS.lessonWaiting['skill-edit'].includes('Waiting for review'));
  const L = { date: '2026-10-30', left_out: {}, items: [
    { kind: 'new-skill', subject: 'tool-aaa', evidence_count: 2, first_seen: '2026-10-01', last_seen: '2026-10-02', draft: { number: 9, state: 'merged', url: 'https://github.com/example-owner/example-repo/pull/9' } },
    { kind: 'new-skill', subject: 'tool-bbb', evidence_count: 3, first_seen: '2026-10-01', last_seen: '2026-10-02' },
    { kind: 'new-skill', subject: 'tool-ccc', evidence_count: 9, first_seen: '2026-10-01', last_seen: '2026-10-02' }] };
  const sec = P.lessonsView({ lessons: L }, 'skills');
  const rows = lessonRows(sec).map((r) => r[0]);
  eq(rows.join('|'), ['tool-ccc', 'tool-bbb', 'tool-aaa'].map((x) => P.lessonTitle(x) + ' New skill idea · first seen Oct 1 Session transcripts').join('|'));
  eq(P.findAll(sec, (n) => n.tag === 'details' && n.attrs.class === 'history').length, 1, 'closed folded');
  ok(P.textOf(sec).includes('Closed proposals (1)'));
  ok(!P.textOf(sec).includes('first published') && P.textOf(sec).includes('turned into proposals, as of Oct 30.'), 'the lead dates the list');
});
test('Made by agents uses plain words, pluralizes, adds Unknown when above 0, sums, and folds items older than 30 days', () => {
  const sum = (v) => ({ total: 5, agent_under_rule: 1, agent_verdicts: v, by_origin: { agent: 2, loop: 1, person: 1, unknown: 1 }, agent_invocations: 1, agent_runs: 1, agent_blocked: 0 });
  const d = Object.assign({}, fixture, { generated_at: '2026-11-12T20:00:00Z', agent_made: { rule_since: '2026-10-26T00:00:00Z',
    summary: { check: sum({ 'never-blocked': 1, 'never-ran': 1, earning: 1 }), skill: sum({ insufficient: 1, keep: 1, retire: 1 }), section: sum({ insufficient: 2 }) },
    items: [{ kind: 'skill', id: 'new-one', created: '2026-11-10T00:00:00Z', origin: 'agent', under_rule: true, impact: { invocations: 1, verdict: 'insufficient' } },
      { kind: 'check', id: 'old-one', created: '2026-09-01T00:00:00Z', origin: 'agent', under_rule: false, impact: { runs: 1, blocked: 0, verdict: 'never-blocked' } }] } });
  const page = route(d, 'spend');
  const t = flat(page);
  for (const raw of ['insufficient', 'never-blocked', 'never-ran', 'earning', 'retire']) ok(!new RegExp('(^|[ ,;])' + raw + '( \\d|;|,|$)').test(t.split('Made by agents')[1].split('Check runs')[0]), 'raw key shown: ' + raw);
  ok(t.includes('1 use') && !t.includes('1 uses'), 'singular');
  const kinds = () => P.findAll(page, (n) => n.attrs && n.attrs.class === 'kinds')[0].children.map((n) => flat(n));
  eq(kinds().length, 3, 'one entry per kind');
  for (const k of kinds()) ok(/: 5 ?Made by 2 agents, 1 the loop, .*1 unknown\./.test(k), 'each kind sums and names Unknown: ' + k);
  const known = JSON.parse(JSON.stringify(d));
  Object.values(known.agent_made.summary).forEach((x) => { x.by_origin.unknown = 0; });
  ok(!/\bunknown\./.test(flat(P.findAll(route(known, 'spend'), (n) => n.attrs && n.attrs.class === 'kinds')[0])), 'no Unknown at 0');
  ok(t.includes('Older targets (1)'), 'older folded');
  ok(t.includes('Decided: remove 1') && !t.includes('No measurable difference 1'), 'a retire verdict reads as a decision, not as done');
  ok(!/Removed/.test(t.split('Made by agents')[1].split('Check runs')[0]), 'nothing in the fixture is retired yet, so nothing says Removed');
  eq(P.STRINGS.agentVerdicts['retire-pending'], 'Removal pending');
  eq(P.STRINGS.agentVerdicts.retired, 'Removed');
  ok(t.includes('Never blocked 1') && t.includes('Not enough data 1'), 'plain labels with counts');
  for (const k of kinds()) ok(k.includes('1 person,'), 'one person is singular: ' + k);
});
test('a skill page leads with the allowance its eval runs used, folds the long tables, and has no Checks or Report columns', () => {
  const doc = JSON.parse(JSON.stringify(fixture));
  const s = doc.skills.find((x) => x.name === 'example-skill-alpha');
  s.run_utility = [{ date: '2026-10-30', class: 'decisive', runs: 2, cost_usd: 1.25 }];
  doc.spend = { generated_at: '2026-11-12T01:00:00Z', weeks: [], total: null, rates: { eval_usd_per_point: 0.5, thread_usd_per_point: 10 } };
  P.renderRoute(doc, { name: 'summary' }, {}); // a render reads the document's display rates
  const page = P.subjectPage(doc, 'skills', 'example-skill-alpha', {});
  ok(flat(page).includes('Its eval runs used \u22482.5 points of the weekly allowance in the last 30 days.'), 'cost line: ' + flat(page).slice(0, 400));
  const folds = P.findAll(page, (n) => n.tag === 'details').map((n) => flat(n.children[0]).trim());
  ok(folds.includes(P.STRINGS.runsHeading) && folds.includes(P.STRINGS.fixturesHeading), 'folds: ' + folds);
  const runsFold = P.findAll(page, (n) => n.tag === 'details').find((n) => flat(n.children[0]).trim() === P.STRINGS.runsHeading);
  const hs = heads(runsFold);
  ok(!hs.includes('Checks') && !hs.includes('Report'), hs.join(','));
  const noCost = JSON.parse(JSON.stringify(fixture));
  ok(!flat(P.subjectPage(noCost, 'skills', 'example-skill-alpha', {})).includes('Its eval runs used'), 'nothing without usefulness rows');
});

// --- size -----------------------------------------------------------------------------
test('tool/index.html is under 256 KB', () => {
  // Raised from 200 KB for the tap-for-definition boxes, chart titles and the trending table.
  const size = fs.statSync(PAGE).size;
  ok(size < 256 * 1024, 'size ' + size);
});

Promise.all(pending).then(() => {
  for (const f of failures) console.log('FAIL ' + f);
  console.log(passed + ' passed, ' + failures.length + ' failed');
  process.exit(failures.length ? 1 : 0);
});
