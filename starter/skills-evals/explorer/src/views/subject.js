/* A page per subject (a skill or a guidance section): everything measured
   about it in one place. */
import { STRINGS } from '../core/strings.js';
import { glossOf } from '../core/glosses.js';
import { clean, friendlyModel, parseTime, fmtDay, fmtDateTime, fmtCount, wordsFor } from '../core/format.js';
import { spendCell, spendText } from '../core/points.js';
import { h, link } from '../core/h.js';
import { chip } from '../core/charts.js';
import { skillItems, sectionItems, purposeOf, callersOf } from '../core/items.js';
import { fixtureQueue } from '../core/fixtures.js';
import { fixtureTerm, defn } from '../core/terms.js';
import { hashFor } from '../core/route.js';
import { table, timesLine, navLink, panel, badge, fold, how } from './bits.js';

/* When a subject's newest run started, or NaN with none. */
function newestOf(runs) {
  const times = (Array.isArray(runs) ? runs : []).map((r) => parseTime(r && r.at)).filter((m) => isFinite(m));
  return times.length ? Math.max.apply(null, times) : NaN;
}
import { verdictLine, verdictWhy, nextLine, stakesLine, usageLine, useByLine, copiesLine, discardedLine } from './cards.js';
import { answerRows, hasAlone } from './models.js';
import { rangeKey } from './gain.js';
import { weekPairsChart } from './wholecharts.js';
import { confidenceView } from './range.js';
import { utilityView, decisionsView, utilityTotals } from './utility.js';
import { lessonItem, lessonIssue, lessonTitle, lessonStatus, lessonIssueTitle } from './lessons.js';
import { has, isNum, skillList } from '../core/util.js';
import { isDecided } from '../core/stats.js';
import { followLine } from './story.js';

const hasData = (pooled) => pooled.models.some((m) => m.n > 0 || m.nAbl > 0);
const share = (x) => (isNum(x) ? Math.round(x * 100) + '%' : STRINGS.noValue);
const one = (x) => (isNum(x) ? fmtCount(x) : STRINGS.noValue);

/* Scored runs of one subject from the document's evals, newest first. A
   guidance section's runs carry skill "guidance/<id>". */
export function runsOf(doc, kind, name) {
  const key = kind === 'guidance' ? 'guidance/' + name : name;
  const e = doc.evals && typeof doc.evals === 'object' ? doc.evals : {};
  const pick = (list) => (Array.isArray(list) ? list : []).filter((r) => r && r.skill === key)
    .sort((a, b) => (a.fired_at < b.fired_at ? 1 : -1));
  return { runs: pick(e.runs), bare: pick(e.bare_runs) };
}

/* The Judge cell. The judge is decided per pair of arms: when the arm with
   the subject passes strictly more checks, it is skipped for both arms;
   a tie or a loss gets both arms judged. Guidance rows are always
   the in-context pair (full vs full minus the section), so they name the
   full-guidance version. with_skill and without_skill are the
   mean checks passed per trial and checks is the total per arm. The row's
   judge field says whether a skip happened: "not run" claims no reason. */
export function judgeCell(r) {
  const num = isNum;
  if (num(r.with_judge) && num(r.without_judge)) return STRINGS.judgeRan(r.with_judge.toFixed(1), r.without_judge.toFixed(1));
  const wins = num(r.with_skill) && num(r.without_skill) && r.with_skill > r.without_skill;
  const counted = wins && num(r.checks) && r.checks > 0;
  const skipped = counted ? () => STRINGS.judgeSkipped(
    typeof r.skill === 'string' && r.skill.startsWith('guidance/') ? STRINGS.judgeWithSection : STRINGS.judgeWithSkill,
    fmtCount(r.with_skill), fmtCount(r.without_skill), fmtCount(r.checks)) : () => STRINGS.judgeSkippedBare;
  // The row's own judge field decides whether a skip reason may be claimed.
  if (r.judge === 'not run') return STRINGS.judgeNotRun;
  if (typeof r.judge === 'string' && r.judge.startsWith('skipped')) return skipped();
  // Older documents carry no judge field: fall back to the counts.
  return wins ? skipped() : STRINGS.judgeNotRecorded;
}

/* A run's date, linked to its report when it has one. */
const reportDay = (r, fmt) => link(r.report_url, fmt(parseTime(r.fired_at))) || fmt(parseTime(r.fired_at));

export function runsTable(runs, refMs) {
  if (!runs.length) return h('p', { class: 'note' }, STRINGS.runsNone);
  // Three columns, so a phone keeps them side by side.
  const cols = [
    // The start time links to the report, so the table needs no column for it.
    // Allowance spend is approximate points at the eval rate.
    { label: STRINGS.colFixture, cls: 'name', sort: (r) => r.fired_at, cell: (r) => [fixtureTerm(clean(r.fixture)),
      h('span', { class: 'desc' }, friendlyModel(r.model) + ', ', reportDay(r, fmtDateTime), ', ', spendCell(r.cost_usd, 'eval'))] },
    { label: STRINGS.colWithWithout, sort: (r) => r.with_share, cell: (r) => [STRINGS.runWith(one(r.with_skill), share(r.with_share)),
      h('span', { class: 'desc' }, STRINGS.runWithout(one(r.without_skill), share(r.without_share)))] },
    { label: STRINGS.colJudge, sort: (r) => r.judge, cell: judgeCell }
  ];
  return table(cols, runs, { cap: 12 });
}

export function bareTable(bare) {
  if (!bare.length) return null;
  return [how(h('p', null, STRINGS.bareNote)), table([
    { label: STRINGS.colFixture, cls: 'name', sort: (r) => r.fired_at, cell: (r) => [fixtureTerm(clean(r.fixture)),
      h('span', { class: 'desc' }, friendlyModel(r.model) + ', ', reportDay(r, fmtDay),
        r.paired_at ? ', ' + STRINGS.pairedOn(fmtDay(parseTime(r.paired_at))) : null)] },
    { label: STRINGS.colBare, num: true, sort: (r) => r.bare_share, cell: (r) => share(r.bare_share) },
    { label: STRINGS.colWithout, num: true, sort: (r) => r.without_share, cell: (r) => share(r.without_share) },
    { label: STRINGS.colWith, num: true, sort: (r) => r.with_share, cell: (r) => share(r.with_share) }
  ], bare, { cap: 12 })];
}

function copiesTable(c) {
  if (!c || !Array.isArray(c.loaded) || !c.loaded.length) return null;
  return table([
    { label: STRINGS.colCopy, cls: 'name', sort: (e) => e.digest, cell: (e) => [clean(String(e.digest).slice(0, 12)), h('span', { class: 'desc' }, clean(e.surface || STRINGS.unknown))] },
    { label: STRINGS.colVsMain, sort: (e) => e.vs_main, cell: (e) => STRINGS.vsMain[e.vs_main] || STRINGS.unknown },
    { label: STRINGS.colUses, num: true, sort: callersOf, cell: (e) => fmtCount(callersOf(e)) }
  ], c.loaded.filter((e) => e && typeof e.digest === 'string'));
}

function fixturesPanel(doc, runs, name, refMs) {
  const fq = fixtureQueue(doc, refMs);
  const listed = fq ? fq.fixtures.filter((f) => f.subject === name && typeof f.path === 'string') : [];
  const seen = new Set(listed.map((f) => String(f.path).split('/').pop()));
  const fromRuns = [];
  for (const r of runs) {
    const leaf = String(r.fixture || '').split('/').pop();
    if (leaf && !seen.has(leaf)) { seen.add(leaf); fromRuns.push({ path: r.fixture, origin_kind: null, runs: null }); }
  }
  const rows = listed.concat(fromRuns);
  if (!rows.length) return h('p', { class: 'note' }, STRINGS.fixturesNone);
  return table([
    { label: STRINGS.colFixturePath, cls: 'name', sort: (f) => f.path, cell: (f) => fixtureTerm(clean(f.path)) },
    rows.some((f) => f.origin_kind) ? { label: STRINGS.colOrigin, sort: (f) => f.origin_kind || '', cell: (f) => clean(f.origin_kind || STRINGS.unknown) } : null,
    rows.some((f) => f.runs) ? { label: STRINGS.colEvalRuns, num: true, sort: (f) => f.runs, cell: (f) => (f.runs === null || f.runs === undefined ? STRINGS.noValue : fmtCount(f.runs)) } : null
  ].filter(Boolean), rows, { cap: 12 });
}

function lessonsAbout(doc, kind, name, refMs) {
  const L = doc.lessons && typeof doc.lessons === 'object' ? doc.lessons : {};
  const items = (Array.isArray(L.items) ? L.items : []).map(lessonItem).filter((it) => it && (kind === 'guidance'
    ? it.subject === 'guidance:' + name : it.subject === 'skill:' + name || (it.kind === 'new-skill' && it.subject === name)));
  const issues = kind === 'guidance' ? [] : (Array.isArray(L.issues) ? L.issues : []).map(lessonIssue).filter((it) => it && it.target === name);
  if (!items.length && !issues.length) return h('p', { class: 'note' }, STRINGS.lessonsAboutNone);
  return h('ul', { class: 'plain' },
    items.map((it) => h('li', null, lessonTitle(it.subject), ' — ', STRINGS.lessonKinds[it.kind], ', ', STRINGS.lessonSeen(it.n), ' (', lessonStatus(it), ')')),
    issues.map((it) => h('li', null, lessonIssueTitle(it), ' — ', link(it.url, STRINGS.lessonIssueStatus(it.number)), ' (' + STRINGS.lessonDraftStates[it.state] + ')')));
}

/* What the target's eval runs used of the allowance over the last 30 days,
   from its eval run usefulness rows; nothing when it has none. */
function testCost(rows, refMs) {
  const t = Array.isArray(rows) && rows.length ? utilityTotals(rows, '30', refMs).total : null;
  return t && t.runs ? h('p', { class: 'meta' }, STRINGS.testCost(spendText(t.cost, 'eval'))) : null;
}

/* One entry of the facts list, or nothing without a value. */
const fact = (label, ...values) => (values.some(Boolean) ? h('div', null, h('dt', null, label), h('dd', null, values)) : null);

/* The trials behind the bars and the last of them. */
function triedLine(pooled, guidance, refMs) {
  const a = pooled.all;
  if (a.n > 0) return STRINGS.tried(Math.round(a.trials), fmtDay(a.last, refMs));
  if (guidance && a.nAbl > 0) return STRINGS.tried(Math.round(a.trialsAbl), fmtDay(a.lastAbl, refMs));
  return null;
}

/* The answer: the pairs of arms as range bars, and how to read them. */
function answer(it, guidance) {
  const main = answerRows(it.pooled, guidance ? 'guidance' : 'skills');
  const alone = guidance && hasAlone(it.pooled) ? answerRows(it.pooled, 'skills') : null;
  const D = STRINGS.barDefs;
  const keys = guidance ? [[STRINGS.barAll, D.all], [STRINGS.barAblated, D.ablated]] : [[STRINGS.barWith, D.with], [STRINGS.barWithout, D.without]];
  if (alone) keys.push([STRINGS.barSection, D.section], [STRINGS.barNone, D.none]);
  keys.push([STRINGS.subTabs.models, D.models]);
  return h('section', null, h('h2', null, guidance ? STRINGS.answerSection : STRINGS.answerSkill),
    main ? [rangeKey(keys[0][0], keys[1][0]), main] : h('p', null, STRINGS.notTried),
    alone ? [h('h3', null, STRINGS.aloneHeading), h('p', { class: 'note' }, STRINGS.aloneShown), rangeKey(STRINGS.barSection, STRINGS.barNone), alone] : null,
    main || alone ? how(keys.map(([name, text]) => h('p', null, h('strong', null, name), ': ' + text))) : null);
}

/* ctx.back: { href, label } when the way back is not the public list. */
export function subjectPage(doc, kind, name, ctx) {
  const refMs = parseTime(doc.generated_at);
  const guidance = kind === 'guidance';
  const items = guidance ? sectionItems(doc) : skillItems(doc);
  const it = items.find((x) => (guidance ? x.id : x.name) === name);
  const to = (ctx && ctx.back) || { href: hashFor(kind), label: STRINGS.subjectBack[kind] };
  const back = h('p', { class: 'back' }, navLink(to.href, STRINGS.back(to.label)));
  const story = followLine(doc, kind, name);
  if (!it) {
    // A skill the document lists but the loop does not test yet: what it is
    // for, and that it has no results.
    const known = guidance ? null : skillList(doc).find((s) => s && s.name === name);
    if (!known) return h('div', null, back, h('p', null, STRINGS.subjectNotFound), story);
    return h('div', null, back,
      h('div', { class: 'subject-head' }, h('h2', { class: 'title' }, clean(name)),
        known.private === true ? badge(STRINGS.privateBadge, 'private') : null),
      h('p', { class: 'lead' }, clean(purposeOf(known.description) || STRINGS.purposeMissing)),
      h('p', null, STRINGS.subjectUntested), story,
      known.registry ? h('dl', { class: 'facts' }, fact(STRINGS.filterRegistry, clean(known.registry))) : null,
      timesLine(doc, ['coverage', 'usage']));
  }
  const raw = it.raw;
  const subj = guidance ? 'guidance' : 'skills';
  const { runs, bare } = runsOf(doc, kind, name);
  const gloss = guidance ? clean(glossOf(raw)) : clean(purposeOf(raw.description) || STRINGS.purposeMissing);
  const tried = triedLine(it.pooled, guidance, refMs);
  // Without a figure there is no chart to head: it is one more fact.
  const sure = raw.confidence && isNum(raw.confidence.helps);
  const asks = (isDecided(raw.verdict) && doc.tour && doc.tour.words.sure) || STRINGS.confHeading;
  const facts = h('dl', { class: 'facts' },
    fact(defn('verdict', STRINGS.verdictHeading),
      verdictLine(raw.verdict, raw.removal, refMs) || h('p', { class: 'meta' }, STRINGS.verdict.insufficient),
      raw.verdict_reason ? h('p', { class: 'meta' }, verdictWhy(raw.verdict_reason)) : null,
      discardedLine(raw.discarded_runs)),
    sure ? null : fact(asks, confidenceView(raw.confidence, doc.policy, subj)),
    fact(STRINGS.factNext, nextLine(raw.next_test, refMs, guidance ? 'section' : 'skill', raw.verdict, raw.removal)),
    fact(defn('trial', STRINGS.factTrials), tried),
    guidance ? null : fact(STRINGS.factUse, usageLine(raw.usage, doc.usage, refMs)),
    guidance ? null : fact(STRINGS.factRemoval, useByLine(raw.use_by, doc.removal_policy, refMs)),
    fact(STRINGS.filterStakes, stakesLine(raw.stakes)),
    fact(STRINGS.factCost, testCost(raw.run_utility, refMs)),
    guidance ? fact(STRINGS.colSize, STRINGS.size(wordsFor(it.bytes)))
      : fact(STRINGS.filterRegistry, raw.registry ? clean(raw.registry) : null));
  return h('div', null, back,
    h('div', { class: 'subject-head' }, h('h2', { class: 'title' }, clean(guidance ? raw.heading || it.id : it.name)), chip(it.chip),
      raw.private === true ? badge(STRINGS.privateBadge, 'private') : null),
    h('p', { class: 'lead' }, gloss), story,
    h('div', { class: 'grid2' }, answer(it, guidance), h('section', null, facts)),
    sure ? h('section', null, confidenceView(raw.confidence, doc.policy, subj, asks)) : null,
    hasData(it.pooled) ? h('section', null, weekPairsChart(it.weekly, refMs, subj)) : null,
    h('section', null,
      fold(STRINGS.runsHeading, runsTable(runs, refMs)),
      fold(STRINGS.fixturesHeading, fixturesPanel(doc, runs, name, refMs)),
      Array.isArray(raw.run_utility) && raw.run_utility.length
        ? fold(STRINGS.utilityHeading, [utilityView([{ label: STRINGS.utilityThis, rows: raw.run_utility }], refMs),
          decisionsView(raw.decisions, friendlyModel)]) : null,
      fold(STRINGS.bareHeading, bareTable(bare)),
      guidance ? null : fold(STRINGS.copiesHeading, [copiesLine(raw.copies), copiesTable(raw.copies)])),
    panel(STRINGS.lessonsAbout, lessonsAbout(doc, kind, name, refMs)),
    timesLine(doc, guidance ? [] : ['usage'], [{ label: STRINGS.subjectNewestRun, ms: newestOf(raw.runs) }]));
}
