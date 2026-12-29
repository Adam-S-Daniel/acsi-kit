/* Every sentence the page shows, in one place. */
import { DATA_REPO } from '../config.js';
import { useGlossVoice } from './glosses.js';
import { SCHEMA_VERSION, WINDOW_WEEKS, MIN_PAIRED_RUNS, HELPS_MIN_GAIN, WORSE_TOLERANCE, pts, ordinal, countWord } from './rules.js';
import { fmtUsd } from './format.js';
import { ZONE_ABBR, utcDayStartWords, spendWeekStartWords } from './zone.js';
const BAR_NOTE = ' The bar is the share of checks passed in these eval runs.';

/* The footnote on UTC-counted days: when such a day starts in the display zone. */
const dayNote = (lead) => lead + utcDayStartWords() + '. Every clock time is ' + ZONE_ABBR + '.';
const ISSUES_URL = 'https://github.com/' + DATA_REPO + '/issues';
const REMOVAL_RULE_URL = 'https://github.com/' + DATA_REPO + '/blob/main/docs/rules.md#removal';
/* What one skill use is (the census's skill and skill-read rows). */
const STRINGS_USE_DEF = 'A use is a session that called the skill, or read its files without calling it; a session counts once a week.';

/* `you` is true in the private build (the dashboard speaks to its owner) and
   false in the public one, which says "the owner" and names no person. */
function buildStrings(you) {
  const W = you
    ? { who: 'you', Who: 'You', whose: 'your', Whose: 'Your', s: '', obj: 'you', own: 'your own', dont: 'don\'t' }
    : { who: 'the owner', Who: 'The owner', whose: 'the owner\'s', Whose: 'The owner\'s', s: 's', obj: 'the owner', own: 'their own', dont: 'doesn\'t' };
  return {
  title: you ? 'Self-improvement project' : 'Improvement Loop Explorer',
  voice: you ? 'you' : 'owner',
  loading: 'Loading the latest results…',
  hidden: '[hidden]',
  unknown: 'unknown',
  utcNote: dayNote('Days and weeks on this page are counted in UTC, so a day here starts at '),
  utcNoteSpend: dayNote('Check and eval-run days and weeks on this page are counted in UTC, so a day there starts at '),
  spendWeeksNote: (list, doc) => 'Spend weeks start ' + spendWeekStartWords(doc, 'at a time this page does not know') + ': ' + list + '.',
  showAll: (n) => 'Show all ' + n,
  showFewer: (n) => 'Show first ' + n,
  /* A fold's summary while it is open (foldSummary). */
  foldLess: 'Show fewer',
  skipTable: 'Skip table',
  scrollHint: 'Swipe the table sideways for the other columns.',
  tableLabel: (labels) => 'Table: ' + labels,
  scheduledRun: 'Scheduled run',

  introHeading: 'What you are looking at',
  introSkills: [
    'A skill is a page of instructions that Claude, the AI coding assistant ' + W.who + ' work' + W.s + ' with, reads before it starts a certain kind of task. ' + W.Who + ' ' + W.dont + ' write most of them. Claude drafts a skill when it spots a lesson worth keeping, and the improvement loop then evaluates and revises it. Writing one is easy — knowing it actually helps is not.',
    'So every skill gets an eval. Claude gets the same small task many times, sometimes with the skill and sometimes without it. Fixed checks score each attempt automatically, and a second AI model (the judge) also scores it from 0 to 10.',
    'Read each number as "N of M checks passed." A higher share with the skill than without it means the skill helped. "Trials" counts every attempt behind the numbers, and "comparison runs" counts how many eval runs had both sides scored together — the more of either, the more the result can be trusted.'
  ],
  introGuidance: [
    'The guidance is a page of instructions Claude reads at the start of every working session on ' + W.whose + ' projects.' + ' It is split into sections, one topic each. Claude writes most of it too: when something goes wrong, the session that hit it records the lesson in a section so it doesn\'t happen twice. This page shows whether each section earns its place.',
    'To evaluate a section, Claude gets an ordinary task with that section\'s trap hidden inside it and tries it with all the guidance and with all of it but that section. When a section is close to removal, it also runs with only that section and with no guidance at all. Fixed checks score each attempt.',
    'Two things matter here that don\'t for skills. Claude reads every section in every session, so each one has a cost — shown as roughly how many words it adds. And a section can look useful on its own but add nothing once the rest of the guidance is present; compare the "All the guidance" and "All but this section" bars to see that.'
  ],
  glossaryHeading: 'Words used on this page',
  glossary: [
    ['Eval', 'One fixed task (the fixture) plus the checks that score it.'],
    ['Fixture', 'The fixed task inside an eval: one small practice task, the same every time.'],
    ['Arm', 'One way of running the task, such as "with the skill" or "without it". Each eval run compares two or more arms.'],
    ['Trial', 'A single attempt at the task. An eval run is made of several trials.'],
    ['Eval run', 'One run of one eval on one target and one model. It attempts the task several times in each arm and saves the results together. A comparison run is an eval run in which both arms were scored together.'],
    ['Fire', 'One scheduled start of an eval run. Its results should come back to the results branch within 2 hours; a sweep is a group of fires with no results that started within an hour of each other, usually one outage.'],
    ['Target', 'What is being measured: a hard check, a skill or a guidance section.'],
    ['Judge', 'A separate AI model that reads each attempt and gives it a score from 0 to 10. It never takes part in the task itself.'],
    ['Check', 'A yes-or-no condition a computer scores without opinion, such as \'did it create this file\'. Results read \'N of M checks passed\'.'],
    ['Points', 'Percent of the weekly Max allowance; ≈ marks points converted from dollars.'],
    ['Roster', 'The list of AI models the evals run on, and the judge that scores them, with the reason each one was chosen.'],
    ['Improvement loop', 'The automated system that runs these evals on a schedule, proposes edits, keeps the changes that measurably help, and removes what doesn\'t. ' + W.Who + ' set' + W.s + ' its thresholds and budget; day to day, it runs without ' + W.obj + '.'],
    ['Trending toward removal', 'Recent eval runs score below the eval runs before them, or the target stopped beating the arm without it. This is expected: the loop detects it, and if the trend holds it removes the target automatically.']
  ],
  glossaryGuidance: [
    ['Section', 'One topic within the guidance, under its own heading.'],
    ['Ablation', 'Running with all the guidance except one section, to see whether that section still makes a difference when the rest is there.'],
    ['Cost per session', 'How much reading a section adds to every working session, given here in rough words. Shorter is cheaper, so a section should earn its length.']
  ],
  chipGlossaryIntro: 'The colored status label means:',

  chips: {
    helps: 'Helps',
    alone: 'Helps only on its own',
    none: 'No measurable difference',
    worse: 'Trending toward removal',
    early: 'Early sign: helps',
    canttell: 'Eval cannot tell',
    insufficient: 'Not enough data'
  },
  chipRules: {
    helps: 'The improvement loop decided to keep it. Its statistical test is confident that, on at least one model and task, Claude passes more checks with it than without it. The test compares eval runs with and without it side by side, stays valid no matter how often the loop checks, and keeps it once, on some task and model, the range its gain likely falls in sits entirely above 0, at the certainty shown on its page.',
    alone: 'It helps when it\'s the only section present, but the loop found it adds less than ' + pts(HELPS_MIN_GAIN) + ' percentage points once the rest of the guidance is there too.',
    none: 'On every model and task with room to show a gain, the range its gain likely falls in sits entirely below the margin shown on its page, at the certainty shown there, so the loop decided to remove it. When only one task and model had room, or the comparison ran out of eval runs without a clear answer, it proposes the removal for a person to make instead.',
    canttell: 'Claude already passes this eval without it, so the eval can\'t show whether it helps. It needs a harder eval.',
    worse: 'Recent results are worse than they used to be, or it stopped beating the arm without it. This is expected and needs no action from ' + W.obj + ': if the trend holds, the loop removes it automatically.',
    early: 'The loop hasn\'t decided yet, but every model tried so far passed at least ' + pts(HELPS_MIN_GAIN) + ' percentage points more checks with it than without it.',
    insufficient: 'The loop hasn\'t decided yet. The range its gain likely falls in is still too wide to say the skill helps or that it doesn\'t, and the early results don\'t clearly lean either way.'
  },
  chipOrder: ['helps', 'alone', 'early', 'none', 'canttell', 'worse', 'insufficient'],

  skillsHeading: 'Does each skill help?',
  purposeMissing: 'No description of what this skill is for was found.',
  skillsNote: 'One row per evaluated skill, best-faring first. Open a name for everything measured about it.',
  unusedLine: (n, t, from, to, cloudFrom) => n + ' of ' + t + ' evaluated skills were not used in ' + W.whose + ' real work from ' + from + ' to ' + to + (cloudFrom ? ' (cloud sessions counted from ' + cloudFrom + ').' : ' (cloud sessions are not counted yet).'),
  colGain: 'Gain, points', colNext: 'Next eval run', colDecision: 'Official decision',
  sectionsHeading: 'Does each section earn its place?',
  sectionsNote: 'One row per section, best-faring first. Open a name for everything measured about it.',
  colSize: 'Size', colPerKb: 'Gain per 100 words',
  noCards: 'Nothing has been evaluated yet.',
  summaryCounts: (parts) => 'Right now: ' + parts + '.',

  sentenceSkill: (m, a, b, c, d) => 'With this skill, ' + m + ' passed ' + a + ' of ' + b + ' checks; without it, ' + c + ' of ' + d + '.',
  sentenceSection: (m, a, b, c, d) => 'With this section, ' + m + ' passed ' + a + ' of ' + b + ' checks; without it, ' + c + ' of ' + d + '.',
  sentenceAblation: (e, f, g, h) => 'With all the guidance, ' + e + ' of ' + f + '; with all of it but this section, ' + g + ' of ' + h + '.',
  sentenceWhole: (m, a, b, c, d) => 'With all the guidance, ' + m + ' passed ' + a + ' of ' + b + ' checks; with no guidance, ' + c + ' of ' + d + '.',
  aloneShown: 'Shown because the section is close to removal: if it still helps on its own, it gets shortened or merged instead of removed.',
  tried: (n, when) => n + (n === 1 ? ' trial' : ' trials') + ' in all, the last on ' + when + '.',
  notTried: 'No trials in the last ' + WINDOW_WEEKS + ' weeks.',
  nextAsked: 'Next eval run: asked for, waiting for its eval.',
  nextQueued: (n, kind) => 'Next eval run: ' + ordinal(n) + ' ' + kind + ' in line for the next round of eval runs.',
  nextDue: (when) => 'Next eval run: a re-check due ' + when + '.',
  nextCell: { asked: 'Asked for', queued: (n) => ordinal(n) + ' in line', due: (d) => 'Re-check ' + d, none: 'None planned', unscheduled: 'Not scheduled', removing: 'None, being removed' },
  /* What happened to a subject whose official decision is to remove it, by
     `removal.state` (scripts/explorer_data.py `removal_of`); `link` is the
     words on the link to the pull request or issue. */
  removal: {
    removed: { text: (when) => 'Removed' + (when ? ' on ' + when : '') + '.', link: 'See the pull request' },
    'pr-open': { text: () => 'Removal pull request open.', link: 'See the pull request' },
    owner: { text: (when, reason) => (reason === 'on-hold' ? 'The removal is on hold until ' + W.obj + ' releases it.' : 'The removal waits on ' + W.obj + '.'), link: 'See the issue' },
    blocked: { text: () => 'The removal is stuck and needs a person to look at it.', link: 'See the issue' },
    worker: { text: (when, reason, waiting) => (waiting === 'pace-hold' ? 'The removal is waiting: the fleet worker is paused while the account is ahead of its weekly pace.' : 'The fleet worker is making the removal pull request.'), link: 'See the issue' },
    'waiting-turn': { text: () => 'Next in line after another removal finishes.', link: null },
    queued: { text: () => 'The removal bot acts on its next daily run.', link: null },
    declined: { text: () => 'The removal was declined.', link: 'See what was decided' }
  },
  verdictCell: { retain: 'Keep', keep: 'Keep', 'cannot-discriminate': 'Eval cannot tell', ceiling: 'Eval cannot tell', 'shorten-or-merge': 'Shorten or merge', retire: 'Remove',
    'retire-pending': 'Remove, pending', retired: 'Removed', insufficient: 'Needs more eval runs', 'helps-only-alone': 'Helps only alone' },
  nextNone: 'Next eval run: none planned right now.',
  nextUnscheduled: 'Next eval run: none. It has no task on the eval schedule yet.',
  stakesHigh: (reason) => 'High stakes: ' + reason + '. It is evaluated first and re-checked sooner than other targets.',
  stakesNone: (reason, check) => 'No eval needed: ' + reason + '. A check enforces it: ' + check + '.',
  confidenceCap: (n) => 'Evaluating a task and model stops at ' + n + ' comparison runs. If neither statistical test has crossed by then, on enough Claude Code versions, the task and model count as showing no clear effect, which counts toward removing it.',
  confHeading: 'How close is a decision?',
  confKeepWord: 'Keep',
  confRemoveWord: 'Removal',
  confReached: (which) => which + ': reached.',
  confNoMove: (which) => which + ': no movement yet.',
  confPastCap: (which, cap) => which + ': not before the ' + cap + '-eval-run cap at this pace.',
  confMore: (which, n) => which + ': at this pace, about ' + n + ' more eval run' + (n === 1 ? '' : 's') + '.',
  confNoRoom: (margin) => 'Removal: no task leaves room for a ' + (margin === null ? 'margin-sized (margin unknown)' : margin + '-point') + ' gain (Claude already passes without it), so this needs a harder eval.',
  confRuns: (n, cap) => 'Eval runs that count toward a decision, busiest task and model: ' + n + ' of ' + cap + '. Evaluation stops at ' + cap + ' eval runs. If neither statistical test has crossed by then, on enough Claude Code versions, the task and model count as showing no clear effect, which counts toward removing it.',
  confPace: 'The eval run estimates project how fast certainty has grown per eval run so far; they are rough.',
  rangeAria: (n, margin) => 'The range the gain likely falls in, for ' + n + (n === 1 ? ' task and model' : ' tasks and models') + ', from \u2212100 to +100 percentage points. Keep needs a bar entirely right of 0; removal needs every counted bar entirely left of ' + (margin === null ? 'the margin (unknown)' : '+' + margin) + '.',
  rangeAxis: 'Gain, points',
  rangeRuns: 'Eval runs',
  rangeTip: (model, task, gain, low, high, runs, counted) => model + (task ? ', task ' + task : '') + ': gain ' + gain + ' points so far; likely between ' + low + ' and ' + high + '. ' + runs + '.' + (counted ? '' : ' Not counted toward removal.'),
  rangeTipRuns: (n, cap) => cap ? n + ' of ' + cap + ' eval runs' : n + (n === 1 ? ' eval run' : ' eval runs'),
  rangeWhat: 'Each bar is the range the gain likely falls in, for one task on one model, in percentage points of checks passed; the dot is the gain measured so far.',
  rangeRule: (margin) => 'Keep: a bar entirely right of 0. Remove: every counted bar entirely left of ' + (margin === null ? 'the margin (unknown)' : '+' + margin) + '.',
  rangeLevels: (keepPct, removePct, subject, versions) => 'The left end is held to ' + keepPct + ' certainty shared across the ' + (subject === 'guidance' ? 'section\'s' : 'skill\'s') + ' tasks and models, the right end to ' + removePct + '; a decision also waits for eval runs on ' + (versions === null ? 'enough Claude Code versions (number unknown)' : countWord(versions) + ' Claude Code version' + (versions === 1 ? '' : 's')) + '.',
  confidenceNone: 'How sure the loop is: no figure yet. It needs a completed comparison first.',
  used: (n, from, to) => n === 0 ? 'Not used in ' + W.whose + ' real work from ' + from + ' to ' + to + '.'
    : 'Used ' + n + (n === 1 ? ' time' : ' times') + ' in ' + W.whose + ' real work from ' + from + ' to ' + to + '.',
  removalRuleUrl: REMOVAL_RULE_URL,
  useBy: {
    link: 'removal rule',
    date: (day) => 'Use by ' + day + ' or it is removed as unused',
    late: 'Use it this week or it may be removed as unused',
    due: (weeks) => 'Due for removal as unused: no use in the last ' + (weeks ? weeks + ' weeks' : 'weeks of the removal rule'),
    notAtPace: (usd) => 'No use-by date: at today\'s session pace its description never costs ' + (usd === null ? 'what' : 'the ' + fmtUsd(usd)) + ' a use is worth',
    exempt: 'Exempt: removed only by its eval verdict',
    localOnly: 'Local-only: never removed for lack of use',
    unknown: 'Unknown: usage census can\'t say yet'
  },
  colUseBy: 'Use by',
  useByCell: { late: 'use this week', due: 'due', notAtPace: 'no date', unknown: 'unknown', localOnly: 'local-only', exempt: 'exempt' },
  usedSplit: (callers, reads) => callers + ' by calling it, ' + reads + ' by reading its files.',
  copies: (match, older, unknown) => 'Copies loaded in the last 2 weeks: ' + match + ' match main, ' + older + ' older, ' + unknown + ' unknown.',
  copiesNone: 'Copies loaded in the last 2 weeks: no uses in the window.',
  usageNote: (sessions, cloudFrom) => 'Real-work counts come from ' + sessions + ' of ' + W.whose + ' Claude Code sessions on ' + W.own + ' computer' + (cloudFrom ? ', plus every skill use ' + W.whose + ' cloud sessions have recorded since ' + cloudFrom + '.' : '. Sessions in the cloud are not counted yet.') + ' ' + STRINGS_USE_DEF,
  size: (words) => 'About ' + words + ' words. It costs that much reading in every session.',

  barWith: 'With the skill',
  barWithout: 'Without it',
  barSection: 'Only this section',
  barNone: 'No guidance',
  barAblated: 'All but this section',
  barAll: 'All the guidance',
  barWholeFull: 'All the guidance',
  barWholeNone: 'No guidance',
  barTip: (label, a, b, rate) => label + ': ' + a + ' of ' + b + ' checks (' + rate + ')',
  chartLabel: (m) => 'Checks passed by ' + m,
  // One title above every chart: what it plots, and in what unit.
  barTitle: { skills: (m) => 'Checks passed on ' + m + ': with this skill vs without it',
    guidance: (m) => 'Checks passed on ' + m + ', by arm',
    whole: (m) => 'Checks passed on ' + m + ': all the guidance vs none' },
  barDefs: {
    with: 'The normal setup, including this skill.' + BAR_NOTE,
    without: 'The same setup with only this skill taken out.' + BAR_NOTE,
    section: 'Claude had this section and no other guidance.' + BAR_NOTE,
    none: 'Claude had no guidance at all.' + BAR_NOTE,
    all: 'The full guidance, every section.' + BAR_NOTE,
    ablated: 'The full guidance with only this section taken out.' + BAR_NOTE
  },
  // The whole-guidance comparison taken apart (views/wholecharts.js).
  spreadTitle: 'Checks passed section by section: all the guidance vs none',
  spreadCaption: 'The totals above add every section\'s tasks together, so a section with more eval runs counts for more. Each line here is one section on its own tasks: the open square is the share of checks passed with no guidance, the dot the share with all of it.',
  spreadOn: (n) => (n === 1 ? 'One section' : n + ' sections') + ' the loop still evaluates',
  spreadOff: (n) => (n === 1 ? 'One section' : n + ' sections') + ' no longer evaluated',
  spreadOffNote: 'Their earlier eval runs still count in the totals above, and stop appearing in newer weeks.',
  spreadNums: (wp, wt, op, ot) => wp + ' of ' + wt + ' with, ' + op + ' of ' + ot + ' without',
  spreadMeta: (n, tasks, when) => n + (n === 1 ? ' eval run' : ' eval runs') + ' on ' + tasks + (tasks === 1 ? ' task' : ' tasks') + ', the last on ' + when,
  spreadTip: (name, wp, wt, wr, op, ot, or) => name + ': all the guidance ' + wp + ' of ' + wt + ' checks (' + wr + '), no guidance ' + op + ' of ' + ot + ' checks (' + or + ')',
  spreadAria: (name) => 'Checks passed on the tasks of ' + name + ', with all the guidance and with none',
  pairTitle: 'Week to week on the same tasks: share of checks passed, all the guidance vs none',
  pairCaption: 'The loop evaluates a different mix of tasks each week: sections leave the schedule, harder tasks arrive, and one task can take most of a week\'s eval runs. So a week\'s overall total can fall with no change in how much the guidance helps. Each panel compares two weeks using only the tasks evaluated in both, and counts every task once however many eval runs it had. The space between the two lines is what the guidance adds.',
  pairOneWeek: 'Only one week has eval runs so far, so there is no earlier week to compare it with.',
  pairHead: (from, to) => 'Week of ' + from + ' to week of ' + to,
  pairNone: 'No task was evaluated in both weeks, so these two weeks cannot be compared.',
  pairMix: (shared, dropped, added) => (shared === 1 ? 'One task' : shared + ' tasks') + ' evaluated in both weeks. ' + dropped + ' not evaluated again, ' + added + ' new.',
  pairGap: (then, now, noun = 'The guidance') => { const f = (x) => (x < 0 ? 'cost ' + (-x) : 'added ' + x) + (Math.abs(x) === 1 ? ' percentage point' : ' percentage points');
    return noun + ' ' + f(then) + ' in the earlier week and ' + f(now) + ' in the later one.'; },
  pairTip: (arm, when, rate, tasks, p, t, n) => arm + ', week of ' + when + ': ' + rate + ' of checks passed, averaged over ' + (tasks === 1 ? 'the one shared task' : 'the ' + tasks + ' shared tasks') + ' (' + p + ' of ' + t + ' checks in ' + n + (n === 1 ? ' eval run' : ' eval runs') + ')',
  pairAria: (from, to, tw, to_, nw, no, a = 'with all the guidance', b = 'with none') => 'On the tasks evaluated in both weeks: week of ' + from + ', ' + tw + ' of checks passed ' + a + ' and ' + to_ + ' ' + b + '; week of ' + to + ', ' + nw + ' and ' + no,
  pairKinds: {
    skills: { title: 'Week to week on the same tasks: share of checks passed, with this skill vs without it', noun: 'The skill',
      caption: 'Each panel compares two weeks using only the tasks evaluated in both, each counted once, so a new or harder task does not read as a drop. The space between the lines is what the skill adds.',
      arms: ['with the skill', 'without it'] },
    guidance: { title: 'Week to week on the same tasks: share of checks passed, all the guidance vs all but this section', noun: 'The section',
      caption: 'Each panel compares two weeks using only the tasks evaluated in both, each counted once, so a new or harder task does not read as a drop. The space between the lines is what the section adds.',
      arms: ['with all the guidance', 'with all but this section'] }
  },
  weekMixOne: (when, n, tasks) => 'Week of ' + when + ': ' + n + (n === 1 ? ' eval run' : ' eval runs') + ' on ' + tasks + (tasks === 1 ? ' task' : ' tasks') + '.',
  weekTopOne: (k, n, task) => k + ' of the ' + n + ' were one task (' + task + '), so that task alone moves the week\'s total.',
  weekMixTitle: 'What each week evaluated',
  weekMix: (when, n, tasks, secs) => 'Week of ' + when + ': ' + n + (n === 1 ? ' eval run' : ' eval runs') + ' on ' + tasks + (tasks === 1 ? ' task' : ' tasks') + ' from ' + secs + (secs === 1 ? ' section' : ' sections') + '.',
  weekTop: (k, n, section, task) => k + ' of the ' + n + ' were one task (' + section + ': ' + task + '), so that task alone moves the week\'s total.',
  rangeTitle: 'Likely range of the gain per model and task, in percentage points of checks passed',
  weekCut: (week, n, name, top) => 'The bar for ' + week + ' is cut off so the other weeks stay readable: it had ' + n + ' ' + name.toLowerCase() + '. The tallest other week had ' + top + '.',
  hookCutCause: (x) => 'The checks on the Hard checks page account for ' + x + ' of them; the data does not say which check or repo the rest came from.',
  weekTitles: { hooks: 'Commits and pushes blocked per week, on local computers and in CI' },
  weekDefs: {
    local: 'Commits and pushes refused by checks in local git hooks in that week.',
    ci: 'Pull requests whose checks failed in CI in that week.'
  },
  dayTitle: 'Eval runs per day, by how they helped decide',
  utilityDefs: {
    decisive: 'An eval run that counted toward the point where its model-and-eval comparison reached a keep-or-remove decision.',
    decisive_superseded: 'The same, for a version of the text, eval or model that has since changed.',
    building: 'An eval run that counts toward a comparison which has not reached a decision yet.',
    after_decision: 'An eval run that took place after its comparison had already decided.',
    stranded: 'A usable eval run that a change dropped before its comparison reached a decision.',
    discarded: 'An eval run that could never count toward a decision, for a recorded reason.'
  },
  funnelTitle: 'Lessons by where they ended up, as a share of all lessons',
  trendNone: 'No weekly trend yet.',

  verdict: {
    retain: 'Official decision: keep it.',
    keep: 'Official decision: keep it.',
    'cannot-discriminate': 'Official decision: the eval cannot tell, because its checks do not separate the two sides.',
    'shorten-or-merge': 'Official decision: shorten it or merge it into another section.',
    retire: 'Official decision: remove it.',
    'retire-pending': 'Official decision: remove it, after another removal finishes.',
    retired: 'It has been removed.',
    ceiling: 'Official decision: the eval cannot tell, because Claude already passes without it.',
    insufficient: 'No official decision yet: it needs more eval runs.',
    'helps-only-alone': 'Official decision: it helps only on its own.'
  },
  verdictOther: (v) => 'Official decision: ' + v + '.',

  wholeHeading: 'Does the guidance help at all?',
  wholeNote: 'All the guidance compared with no guidance, pooled across every section\'s task. The improvement loop judges sections one at a time, not the guidance as a whole, so this label uses a simpler test: "Helps" once a model with at least ' + MIN_PAIRED_RUNS + ' comparison runs passed at least ' + pts(HELPS_MIN_GAIN) + ' percentage points more checks with the guidance, and no model with that many comparison runs did more than ' + pts(WORSE_TOLERANCE) + ' points worse.',
  wholeRule: 'The simple test in the note above — not a decision by the improvement loop.',
  wholeAnswer: {
    helps: 'Yes. With the guidance, Claude passed measurably more checks.',
    alone: 'Yes. With the guidance, Claude passed measurably more checks.',
    none: 'Not clearly. The difference so far is too small to count.',
    worse: 'Results are trending toward removal: recent eval runs score below earlier ones.',
    early: 'Early results say yes, but there are not enough eval runs yet for a final answer.',
    insufficient: 'Too early to say. There are not enough eval runs yet.'
  },

  rosterHeading: 'The roster: which models are measured, and why',
  rosterIntro: 'Each eval runs on these AI models. A separate judge model scores the work but never does the task itself. The reasons below are recorded automatically whenever the list changes.',
  rosterArm: 'Evaluated',
  rosterJudge: 'Judge',
  rosterEmpty: 'No models are listed yet.',

  coverageHeading: 'Coverage', coverageLists: 'Show the lists',
  coverageIntroSkills: 'Which skills have an eval, which are left out, and which need one.',
  coverageIntroGuidance: 'Which sections have an eval, which are left out, and which need one.',
  covered: 'Evaluated',
  skipped: 'Left out on purpose',
  gap: 'Not yet evaluated',
  census: (when, total, c, s, g) => 'The latest count, from ' + when + ', found ' + total + ' public skills: ' + c + ' evaluated, ' + s + ' left out on purpose, ' + g + ' not yet evaluated.',
  noneListed: 'None.',

  alertsHeading: 'Alerts', alertsShow: (n) => 'Show ' + n + (n === 1 ? ' alert' : ' alerts'),
  asOfLine: 'Data times',
  alertsNone: 'No open alerts.',
  alertsNoneOther: 'No other open alerts.',
  alertKinds: { regression: 'Trending toward removal', retire: 'Suggested for removal', retired: 'Removed',
    'not-schedulable': 'Not being evaluated', 'context-drift': 'Context out of date',
    'loaded-copy': 'Sessions load an old copy', 'guidance-version': 'Old guidance',
    'dead-check': 'Task check never passes' },
  // A regression alert on a target the loop has already decided: the scores
  // fell, but the decision is still the loop's verdict, not a trend to removal.
  alertRegressionDecided: 'Score fell, verdict stands',
  // #562: worded from the alert's fields; the prefixes are the first 12 characters of each copy's digest.
  alertCopy: (surface, loaded, main) => 'Most ' + (surface === 'cloud' ? 'cloud' : 'local') + ' uses in the last 2 weeks loaded copy ' + loaded + ', which main did not have at any point in that time. Main is ' + main + '.',
  // #545: this alert carries fields, not text, so the page words it.
  alertDrift: (task, repo, day) => 'The other skills deployed beside the task ' + task + ' in ' + repo + ' have changed since ' + day + ', so it no longer evaluates what is deployed there. It needs a new pin.',
  alertDetails: 'Details',
  defClose: 'Close',
  chipTap: 'Tap for what it means.',
  noDescription: 'No description recorded.',
  noDescriptionFixture: 'No description of this eval was recorded in the data.',
  fixtureOrigin: (k) => 'Origin: ' + k + '.',
  fixtureRuns: (n) => n + (n === 1 ? ' eval run' : ' eval runs') + ' recorded.',
  // "Trending toward removal": the system working as designed, not an alert that needs action.
  trendingHeading: 'Trending toward removal',
  trendingNote: 'Expected: the loop saw these targets score worse in recent eval runs and acts on it by itself. If the trend continues, it removes the target automatically; nothing is needed from ' + W.obj + '.',
  trendingCols: { subject: 'Target', models: 'Models', what: 'What changed', details: 'Details', recheck: 'Next re-check' },
  // A regression on a target the loop has already decided (isSettled): information, not an alert.
  settledNote: 'Already decided: a fall against a target\'s own earlier eval runs cannot reverse a verdict; its re-check retests it. Nothing is needed from ' + W.obj + '.',
  trendingKinds: { skill: 'skill', guidance: 'guidance section' },
  trendingIssue: (n) => n ? 'Issue #' + n : 'Details',
  // Numbers are rounded to 2 decimals by the caller, never here.
  trendOnFixture: 'On eval ',
  alertPair: { alone: 'Section alone. ', in_situ: 'With the rest of the guidance. ' },
  trendKindNoun: { skill: 'skill', guidance: 'section' },
  // Sentence pieces for a "Trending toward removal" row. The caller formats
  // every number and builds the sentence, so a term can be a button.
  trendJudgeNeeds: (thr, noise) => 'An alert needs a drop of at least ' + thr + ' on the 0 to 10 judge score scale that is also bigger than the usual variation from one eval run to the next (' + noise + ').',
  trendChecksNeeds: (thr, noise) => 'An alert needs a drop of at least ' + thr + ' percentage points that is also bigger than the usual variation from one eval run to the next (' + noise + ' points).',
  trendOf: (p, t) => p + ' of ' + t,
  trendModelSuffix: (m) => ' (' + m + ')',
  // #555: past events, worded from counts; `since` is the oldest counted fire.
  // `total` is every fire the window counted; null when an older document does not say.
  firesLine: (n, total, day, m, k) => {
    const of = total === null || total === undefined ? '' : ' of ' + total;
    return n + of + (total === null || total === undefined ? (n === 1 ? ' fire' : ' fires') : total === 1 ? ' fire' : ' fires') + ' since ' + day + ' produced no results ('
      + m + (m === 1 ? ' sweep' : ' sweeps') + '); ' + k + of + ' produced results that did not validate.';
  },
  firesParts: { fire: 'fire', fires: 'fires', sweep: 'sweep', sweeps: 'sweeps' },

  lessonsHeading: 'Lessons from ' + W.whose + ' sessions',
  lessonsLead: (day) => 'Every day a script reads the transcripts of ' + W.whose + ' local Claude Code sessions' + ' and turns repeated trouble into proposals: a new skill, a change to a skill or to the guidance, or an eval idea. These are the newest ones the script has published, from ' + day + ', followed by facts Claude\'s auto-memory turned up that belong in a repo and skills ' + W.who + ' proposed.',
  lessonsNone: 'No lesson proposals were available for this build.',
  lessonsEmptySkills: 'None of that day\'s proposals are about skills.',
  lessonsEmptyGuidance: 'None of that day\'s proposals are about the guidance.',
  colProposal: 'Proposal', colKind: 'Kind', colSource: 'Source', colSeen: 'Seen', colFirst: 'First seen', colLast: 'Last seen', colStatus: 'Status',
  lessonKinds: { 'new-skill': 'New skill idea', 'skill-edit': 'Change to a skill',
    'guidance-edit': 'Change to the guidance', 'fixture-candidate': 'Idea for an eval' },
  lessonToolCalls: (tool) => tool + ' tool calls kept failing',
  lessonToolCommand: (tool, word) => tool + ' ' + word + ' commands kept failing',
  lessonRedCi: (repo) => 'Red CI after pushes in ' + repo,
  lessonSeen: (n) => n + (n === 1 ? ' time' : ' times'),
  lessonDraft: (n) => 'Draft #' + n,
  lessonDraftStates: { open: 'open', merged: 'merged', closed: 'closed' },
  // Decisions no pull request records (explorer_data.DRAFT_DECISION_STATES).
  lessonDraftDecisions: { rejected: 'Draft rejected', 'family-closed': 'Related drafts rejected' },
  lessonNotDrafted: 'The daily drafter takes the eligible proposal with the most evidence; some are skipped for good (sent to a hard check, already covered, or rejected).',
  lessonWaiting: { 'skill-edit': 'Queued for the loop: raises this skill\'s priority for an eval run', 'guidance-edit': 'Waiting for ' + W.obj + ' to propose the edit',
    'fixture-candidate': 'Queued for the loop: it may become an eval' },
  lessonClosed: 'Closed proposals',
  lessonTranscripts: 'Session transcripts',
  lessonSurfaces: { wsl: 'WSL', windows: 'Windows', cloud: 'cloud', other: 'another computer' },
  lessonSignals: { rule: 'a rule ' + W.who + ' stated', correction: 'a correction ' + W.who + ' made', redirection: W.who + ' redirected Claude',
    interrupted: W.who + ' interrupted Claude', abandoned: 'an abandoned session',
    'repeated-tool-failure': 'a tool call kept failing', 'red-ci-after-push': 'CI went red after a push' },
  lessonSignalCount: (what, n) => what + ' \u00d7' + n,
  lessonLeftMemory: (n) => n + (n === 1 ? ' personal memory note' : ' personal memory notes'),
  lessonLeftChecks: (n) => n + (n === 1 ? ' proposed hard check' : ' proposed hard checks'),
  lessonLeftPrivate: (n) => n + ' about private skills or repos',
  lessonLeftOut: (parts) => 'Left out on purpose: ' + parts + '.',
  lessonNoText: 'No session text is published.',
  lessonMinerNone: 'No proposals from ' + W.whose + ' session transcripts were available for this build.',
  lessonIssueSources: { memory: 'Claude\'s auto-memory', proposal: W.Whose + ' proposal' },
  lessonIssueKinds: { memory: 'Fact to move into a repo', proposal: 'New skill idea' },
  lessonMemoryFacts: (n, target, repo) => (n === null ? 'Facts' : n + (n === 1 ? ' fact' : ' facts'))
    + (target ? ' for ' + target : '') + ' in ' + repo,
  lessonMemoryChecks: (n, repo) => (n === null ? 'Agent checks' : n + (n === 1 ? ' agent check' : ' agent checks')) + ' in ' + repo,
  lessonNewSkill: (name) => 'New skill: ' + name,
  lessonNoValue: '\u2014',
  lessonIssueStatus: (n) => '#' + n,

  engineersHeading: 'For engineers',
  engineersIntro: 'Every eval run behind the numbers above, with a link to its full report.',
  source: (repo, main, results) => 'Built from ' + repo + ' at ' + main + ', results at ' + results + '.',
  colName: 'Name', colFixture: 'Eval', colModel: 'Model', colWhen: 'When', colCli: 'Tool version',
  colWith: 'With', colWithout: 'Without', colSection: 'Section only', colNone: 'No guidance',
  colFull: 'All the guidance', colAblated: 'All but this section', colReport: 'Report', colVerdict: 'Decision and reason', colVerdictShort: 'Verdict',
  report: 'report',
  dataFile: (url) => 'Data file: ' + url,

  failHeading: 'The results could not be shown',
  failFetch: 'The results file couldn\'t be loaded.',
  failParse: 'The results file loaded, but it is not readable.',
  failSchema: (got) => 'The results file is in a format this page does not understand (version ' + got + '; this page reads version ' + SCHEMA_VERSION + ').',
  failBadUrl: 'The page was asked to read results from an address it does not trust, so it did not.',
  failRender: (m) => 'The results file is fine, but this view hit an error while being drawn: ' + m,
  failRenderWhat: 'The other views may still work. If this keeps happening, please open an issue at ' + ISSUES_URL + ' with the error above.',
  panelFail: (m) => 'This panel could not be drawn: ' + m,
  failFile: (url) => 'File: ' + url,
  failWhat: 'Sorry about that. Try reloading in a few minutes. If it keeps happening, the results file may have moved; please open an issue at ' + ISSUES_URL + ' with the file name above.'
,
  // --- the six groups (PR4) ---------------------------------------------------
  groups: { summary: 'Summary', needs: 'Needs you', changes: 'Changes', results: 'Results', spend: 'Spend and use', activity: 'Activity log' },
  subTabs: { hooks: 'Hard checks', skills: 'Skills', guidance: 'Guidance', method: 'How the evals work' },
  menu: 'Menu',
  navLabel: 'Sections',
  subNavLabel: 'Results',
  srcDoc: 'the results document',
  srcLine: (source, when) => 'From ' + source + (when ? ', as of ' + when : '') + '.',
  timesLine: (parts) => 'Data times: ' + parts + '.',
  timesUndated: (built) => 'The data on this page carries no time of its own; the results document was built ' + built + '.',
  timeLabels: { runs: 'newest eval run', coverage: 'skills census', usage: 'local skill use',
    hooksLocal: 'local check counts', hooksCi: 'CI check counts', hooksCloud: 'cloud check counts',
    activity: 'GitHub activity', queue: 'fixture queue', spend: 'spend', lessons: 'lessons' },
  subjectNewestRun: 'its newest eval run',
  timesFold: 'Data times',
  timesAtBuildList: 'removal PRs (opened by "remove" verdicts), lesson funnel, fixture checks',
  srcTip: (source, when) => 'Source: ' + source + '.' + (when ? ' As of ' + when + '.' : ''),
  noValue: '—',
  privateBadge: 'Private',
  back: (what) => '← ' + what,

  searchLabel: 'Search targets, pull requests and issues',
  searchPlaceholder: 'Search',
  searchHeading: (q) => 'Results for “' + q + '”',
  searchNone: 'Nothing matches.',
  searchClear: 'Clear search',
  filterRegistry: 'Registry', filterVerdict: 'Verdict', filterModel: 'Model', filterStakes: 'Stakes', filterAny: 'Any',
  stakesWords: { high: 'High stakes', none: 'No eval needed', normal: 'Normal' },
  kinds: { skill: 'Skill', section: 'Guidance section', check: 'Hard check', pr: 'Pull request', issue: 'Issue' },
  colWhat: 'What', colDetail: 'Detail',

  tileHooks: 'Hard checks',
  tileStoppedNone: 'No check counts in this build.',
  // Counts come in weekly totals only, so the headline is the last full week
  // and the week in progress is shown apart, never compared as if whole.
  hooksLastWeek: (day, local, ci, cloud) => 'commits and pushes blocked the week of ' + day + ': ' + local + ' on ' + W.whose + ' computers, ' + ci + ' in CI' + (cloud === null ? '' : ', ' + cloud + ' in cloud sessions') + '.',
  hooksNoFullWeek: 'No full week of check counts yet.',
  hooksSoFar: (n, days) => 'This week so far (' + days + (days === 1 ? ' day' : ' days') + '): ' + n + '.',
  hooksSoFarWord: 'so far',
  hooksCloudNot: 'Cloud sessions are not counted yet.',
  hooksBarsAria: (list) => 'Commits and pushes blocked by week: ' + list + '.',
  tileSkills: 'Skills',
  skillsHelpLine: (n) => 'help, of ' + n + ' evaluated.',
  skillsOf: (n) => n + ' skills in all.',
  skillsBarAria: (n) => 'States of all ' + n + ' skills.',
  skillStateExtra: { skipped: 'Left out on purpose', gap: 'Not yet evaluated' },
  skillStateDefs: {
    skipped: 'Deliberately not evaluated. Each has a recorded reason, such as a task a self-contained eval cannot exercise.',
    gap: 'Should be evaluated but has no eval yet.'
  },
  skillStatesAll: 'No other skills.',
  tileGuidance: 'Guidance',
  ptsUnit: ' percentage points',
  guidanceGainLine: (runs, models) => 'more checks passed with the guidance than without, over ' + runs + ' eval runs on ' + models + (models === 1 ? ' model.' : ' models.'),
  guidanceNoRuns: 'No comparison runs in the window yet.',
  sectionsOf: (n) => n + ' sections.',
  sectionsBarAria: (n) => 'States of ' + n + ' guidance sections.',
  tileAlerts: 'Alerts',
  tileAlertsNote: 'open, listed under Needs you.',
  summaryLead: 'Hard checks, skills and guidance: harvested from real work, measured, improved, then kept or cut.',

  hooksHeading: 'Does each hard check earn its place?',
  hooksNote: (weeks, from, to) => 'Each check runs before a commit or push on ' + W.whose + ' computers (git hooks) and again in CI. Counts cover the ' + weeks + ' weeks from ' + from + ' to ' + to + '. "Blocked" is a refused commit or push on a computer, or a red check in CI.',
  hooksNone: 'No check counts in this build.',
  hookVerdicts: { earning: 'Earning its place', 'never-blocked': 'Never blocked', 'never-ran': 'Never ran', 'never-fires': 'No block seen', 'overridden-often': 'Overridden often' },
  hookVerdictNone: 'No verdict yet',
  colSince: 'Since', colNextStep: 'What happens next',
  hookNext: { earning: () => '\u2014', overridden: () => 'Overridden often: its rule may need a fix',
    young: (d) => 'Too new to judge: a candidate for removal if it has blocked nothing by ' + d, due: (d, w) => 'Blocked nothing in its first ' + w + ' weeks (to ' + d + '): a candidate for removal',
    unknown: () => 'Not enough data yet' },
  hookWhere: { fleet: 'Fleet', repo: 'Repo-local' },
  hookWhereLine: (where, repo) => where === 'repo' ? 'Runs from ' + (repo || 'one repo') + '\'s own checks (repo-local).' : 'Runs in every fleet repo from the shared template.',
  colCheck: 'Check', colWhere: 'Where it runs', colRuns: 'Hook runs', colBlocked: 'Blocked', colOverrides: 'Overrides',
  colRunsWindow: (weeks) => (weeks === null ? 'Hook runs, not CI' : 'Hook runs, not CI, ' + weeks + ' weeks'),
  runsNotCounted: 'not counted',
  blockedOf: (blocked, runs) => blocked + ' of ' + runs + (runs === 1 ? ' hook run' : ' hook runs'),
  hookRunsNote: 'Hook runs outside CI are commits and pushes on ' + W.whose + ' computers (and cloud sessions, where recorded) that ran the check. CI records only which checks failed a red run, never how often each ran, so no check\'s CI hook runs are counted. For a check with no CI blocks, Blocked reads like "4 of 30 hook runs".',
  overridesNotCounted: 'not counted',
  hookOverridesNote: 'Overrides (work pushed past a refusal) are not counted for this check yet, so "overridden often" cannot be judged; the verdict rests on hook runs and blocks alone.',
  hookRule: (rate, weeks) => 'A check earns its place when it blocks something in ' + (weeks === null ? 'the window (length unknown)' : weeks + ' weeks') + '; it is overridden often when more than ' + rate + ' of its blocks are pushed past anyway.',
  hookEnforcesHeading: 'What it enforces',
  hookEnforcesMissing: 'A plain description of this check has not been written yet.',
  hookSourceLink: 'source',
  hookByWeek: 'Check runs and blocks by week',
  hookByRepo: 'By repo',
  colCloudRuns: 'Cloud runs', colCloudBlocked: 'Cloud blocks', colLocalCloudBlocked: 'Local and cloud blocks',
  hooksCloudNotLong: 'Cloud Claude Code sessions are not counted yet, so these counts cover ' + W.whose + ' computers and CI only.',
  hooksCloudFrom: (day) => 'Cloud Claude Code sessions are counted' + (day ? ' from the week of ' + day : '') + '.',
  colWeek: 'Week of', colLocalRuns: 'Local runs', colLocalBlocked: 'Local blocks', colCiRuns: 'CI runs', colCiBlocked: 'CI blocks', colRepo: 'Repo',
  hookUnlisted: (n) => n + ' more ' + (n === 1 ? 'check ran but is' : 'checks ran but are') + ' not listed.',
  hookPrivateFold: 'Checks in private repos are counted in one "private repos" row.',
  hookPrivateHidden: (runs, blocked) => 'The totals above include ' + (runs === null ? '' : runs + ' hook runs and ') + blocked + ' blocks in private repos. The tables below leave private repos out.',
  hookBack: 'All hard checks',
  hookNotFound: 'No hard check by that name is in this build.',

  subjectBack: { skills: 'All skills', guidance: 'All guidance sections' },
  subjectUntested: 'The loop does not evaluate this skill yet, so there are no results to show. The coverage list on the Skills page says why.',
  subjectNotFound: 'Nothing by that name is in this build.',
  runsHeading: 'Every scored eval run',
  runsNone: 'No scored eval runs in this build.',
  colStarted: 'Started', testCost: (points) => 'Its eval runs used ' + points + ' of the weekly allowance in the last 30 days.', colJudge: 'Judge score (0 to 10), with vs without', colCost: 'Allowance (≈points)',
  judgeRan: (a, b) => a + ' vs ' + b,
  judgeSkipped: (who, a, b, m) => 'skipped: ' + who + ' passed more checks (' + a + ' of ' + m + ' vs ' + b + ' of ' + m + ')',
  judgeSkippedBare: 'skipped',
  judgeWithSkill: 'the version with the skill', judgeWithSection: 'the full-guidance version',
  judgeNotRecorded: 'not recorded', judgeNotRun: 'not run',
  bareHeading: 'Model alone vs the full setup',
  bareNote: '"Model alone" is the model with no skills, guidance or memory. "Without" is the full setup minus this target; "With" is the full setup. Model-alone eval runs never count toward a keep or remove decision.',
  colBare: 'Model alone', colPaired: 'Paired eval run',
  useHeading: 'Real-work use',
  copiesHeading: 'Loaded copies',
  discarded: (n, cost, unknown, top) => 'Discarded: ' + n + (n === 1 ? ' eval run' : ' eval runs') + ' not counted toward this decision, ' + cost
    + (unknown ? ' (' + unknown + ' with no recorded cost)' : '') + (top ? '. Most often: ' + top : '') + '.',
  discardedReasons: {
    invalid_run: 'did not validate', after_as_of: 'after this build', duplicate: 'duplicate copy',
    bare_run: 'model-alone eval run, reported apart', verdict_raised: 'decision failed to compute',
    subject_removed: 'skill removed', fixture_off_main: 'eval no longer scheduled', model_off_roster: 'model off the roster',
    content_unknown: 'content on main unknown', fixture_changed: 'eval changed', subject_changed: 'text changed',
    context_unknown: 'no context recorded', hooked_run: 'eval run with fleet hooks', rest_changed: 'rest of the guidance changed',
    context_unmatched: 'different context', no_check_results: 'no check results', no_scored_trials: 'no scored trial',
    unpaired: 'no partner arm', over_cap: 'past the eval run cap', no_objective_score: 'no check results',
    cannot_discriminate: 'eval looks broken'
  },
  utilityHeading: 'Eval run usefulness',
  utilityFleetHeading: 'Eval run usefulness, every target',
  utilityPeriodLabel: 'Period',
  utilityPeriods: { 7: 'Last 7 days', 30: 'Last 30 days', all: 'All time' },
  utilityWhat: 'Each recorded eval run, by whether it helped decide keep or remove. Decisive: it counted up to the pair where its cell decided. Decided an earlier version: the same, for a version of the text, eval or model that has since changed. Building: it counts toward a cell that has not decided yet. After the decision: it ran once its cell had already decided. Stranded: it was usable, but a change dropped it before its cell decided. Discarded: it could never count. No use is the last three.',
  utilityClasses: { decisive: 'Decisive', decisive_superseded: 'Decided an earlier version', building: 'Building',
    after_decision: 'After the decision', stranded: 'Stranded', discarded: 'Discarded' },
  utilityNoUse: 'No use (after the decision, stranded, discarded)',
  utilityTotal: 'Every eval run',
  utilityColClass: 'Use',
  utilityThis: 'Eval runs · list-price cost',
  utilityAll: 'All targets', utilitySkills: 'Skills', utilityGuidance: 'Guidance',
  utilityNone: 'No recorded eval run in this period.',
  utilityUnknownCost: (n) => ' (+' + n + ' unpriced)',
  utilityLead: (n, cost, total, all) => 'No use: ' + n + ' of ' + total + ' eval runs, ' + cost + ' of ' + all + '.',
  utilityReasons: (list) => 'Why eval runs did not count: ' + list + '.',
  utilityChartAria: (n) => 'Eval runs per day by usefulness, ' + n + (n === 1 ? ' day' : ' days'),
  utilityVersionsLead: 'Decisions over time, per model and task (a new version starts when the text, the eval or the rest of the guidance changes):',
  utilityStrandedVersion: 'never decided before it changed (stranded)',
  utilityOn: (task) => ' on ' + task,
  utilityAlone: ' (section alone)',
  utilityDecision: (cls) => ({ benefit: 'kept (helps)', 'no-benefit': 'no benefit', ceiling: 'no room to help', 'ceiling-unconfirmed': 'stopped near the ceiling',
    'no-clear-effect': 'no clear effect', insufficient: 'building', paused: 'paused', 'cannot-discriminate': 'eval looks broken', missing: 'no eval run' })[cls] || cls,
  utilityVersion: (n, current, what, decided, from, to) => 'v' + n + (current ? ' (current)' : '') + ' ' + what
    + (decided ? ' on ' + decided : '') + (from ? ', eval runs ' + from + (to && to !== from ? ' to ' + to : '') : ''),
  colCopy: 'Copy', colSurface: 'Where', colVsMain: 'Against main', colUses: 'Uses',
  vsMain: { current: 'matches main now', 'in-window': 'matched main in the window', older: 'older than main', unknown: 'unknown' },
  fixturesHeading: 'Evals',
  fixturesNone: 'No evals are listed for it in this build.',
  colFixturePath: 'Eval', colOrigin: 'Origin',
  lessonsAbout: 'Lessons about it',
  lessonsAboutNone: 'No lesson proposal names it.',
  verdictHeading: 'Decision and reason',
  registryLine: (r) => 'Registry: ' + r + '.',
  gainHeading: 'Gain by task and model',

  loopHeading: 'How the loop works, stage by stage',
  loopStages: [
    ['Signal', 'Real work leaves traces: a session that went wrong, a correction, a red CI run, a skill that never loads.'],
    ['Proposal', 'A script turns repeated trouble into a proposal: a hard check, a new skill, an edit, or an eval idea.'],
    ['Eval', 'Each target is evaluated with and without it, on several models, by fixed checks and a judge.'],
    ['Decision', 'A statistical test decides keep, change or remove; nothing is kept on a hunch.'],
    ['Merge or remove', 'The change merges itself once its checks pass, and a target that stops helping is removed the same way.']
  ],
  loopStagesNote: 'Fixes are chosen in this order: a hard check first, then a skill, then guidance text, then a memory note.',
  fqHeading: 'Fixture requests',
  fqNote: 'When an eval finds a target too easy to measure, the loop asks for harder evals, ideally rebuilt from real work. Each request is followed to the evals that ran.',
  fqNone: 'This build does not report the fixture queue.',
  fqTotals: (o, c, m, rw, inv, runs) => o + ' open, ' + c + ' closed, ' + m + ' pull requests merged, ' + rw + ' evals from real work and ' + inv + ' invented, ' + runs + ' eval runs.',
  fqNoRequest: 'Evals with no request issue',
  fqUnlisted: 'Requests not listed (closed before the queue report began)',
  fqFindings: (kinds) => kinds + '. The loop files an issue for each one and closes it when the finding clears.',
  fqFindingKinds: { 'unused-fixture': (n) => n + (n === 1 ? ' eval was' : ' evals were') + ' added but never ran',
    'stuck-pr': (n) => n + (n === 1 ? ' pull request is' : ' pull requests are') + ' stuck: open 2 days with auto-merge off',
    'stale-request': (n) => n + (n === 1 ? ' request has' : ' requests have') + ' waited 7 days with no pull request', other: (n) => n + (n === 1 ? ' other finding' : ' other findings') },
  colSubject: 'Target', colState: 'State', colAge: 'Age', colPr: 'Pull request', colFixtures: 'Evals (real work)',
  ageDays: (n) => n + ' d',
  prState: (merged, n) => (merged ? 'merged' : 'open') + (n > 1 ? ' (' + n + ')' : ''),
  funnelHeading: 'Where lessons went',
  funnelHeadline: (pct, n) => pct + ' of the ' + n + ' lessons with an outcome became hard checks.',
  funnelKinds: { check: 'A hard check', skill: 'A skill', guidance: 'Guidance text', nothing: 'Nothing', open: 'Still open', unknown: 'Unknown' },
  funnelSources: { 'hook-proposal': 'Hook proposals', 'lesson-check': 'Lesson checks', memory: 'Memory promotions', 'draft-skill': 'Drafted skills', 'skill-proposal': 'Skill proposals' },
  funnelMissing: (list) => 'Not counted, because their records could not be read: ' + list + '.',
  changesHeading: 'What the loop changed',
  changesNote: (days) => 'Changes by the loop or an agent in the last ' + days + ' days, newest first.',
  changesRemovedNote: 'Every skill and section the loop removed. Revert opens the pull request that restores it.',
  changesNone: (days) => 'Nothing changed in the last ' + days + ' days.',
  changesAll: 'All changes', changesRemovedOnly: 'Removed only',
  changeKinds: { newCheck: 'New hard check', newSkill: 'New skill', editSkill: 'Edited skill', removeSkill: 'Removed skill', removeSection: 'Removed guidance section',
    editGuidance: 'Edited guidance', newSection: 'New guidance section' },
  changeWhy: {
    newSkill: 'Drafted from lessons in real sessions, then evaluated.',
    newSkillLessons: (n) => 'Drafted from ' + n + ' lessons in real sessions, then evaluated.',
    editSkill: 'The edit passed the improve check on an eval it had not seen.',
    editGuidance: 'The edit passed the guidance check.',
    removeNoBenefit: 'Its eval runs showed no benefit on any model.',
    removeRetireVerdict: 'Its eval verdict was retire on every model; the PR names each cell\'s class.',
    removeUnused: 'It was not used in real work.',
    removeSkill: 'Its eval runs showed no benefit, or it went unused.',
    removeSection: 'Its eval runs showed no benefit on any model.',
    checkRan: (runs, blocked) => 'Added by an agent; it has run ' + runs + ' times and blocked ' + blocked + '.',
    checkRanAtLeast: (runs, blocked) => 'Added by an agent; it has run at least ' + runs + ' times (CI runs are not counted) and blocked ' + blocked + '.',
    checkCiBlocked: (blocked) => 'Added by an agent; it runs in CI, where runs are not counted, and has blocked ' + blocked + '.',
    checkNew: 'Added by an agent; no run is recorded yet (CI runs are not counted).',
    newSection: 'Added by an agent; its eval runs have not decided it yet.'
  },
  colChange: 'Change', colWhy: 'Why', colUndo: 'Undo',
  changeUndo: 'Revert',

  impactUseWeeks: 'Check runs and blocks by week',
  agentMade: 'Made by agents',
  agentMadeNote: (since) => 'Targets by who made them: an agent, the loop or a person. "After the rule" counts agent-made ones from ' + since + ' on, when the guidance began asking agents for them.',
  agentMadeUnmatched: (parts) => 'Not counted: ' + parts + ' name nothing this page lists.',
  agentMadeKinds: { check: 'Hard checks', skill: 'Skills', section: 'Guidance sections' },
  agentMadeKind: { check: 'Check', skill: 'Skill', section: 'Section' },
  colEnforces: 'What it enforces',
  colTotal: 'Total', colAsked: 'Asked by you', colApproved: 'You approved', colUnasked: 'Agent unasked', colUnclassified: 'Not yet classified', colFromMemory: 'From memory', colCause: 'Cause',
  agentCause: { asked: 'Asked', approved: 'Approved', unasked: 'Unasked', session: 'session', memory: 'memory' },
  colByLoop: 'By the loop', colLoopEdits: 'Loop edits', colByPeople: 'By people', colAfterRule: 'After the rule', colAgentImpact: 'Impact of agent-made', colMade: 'Made', colImpact: 'Impact',
  /* `checks` is the summed line over every agent-made check: one hook run runs
     each check, so the sum counts check executions, not hook runs (2026-12-08:
     89,119 were labeled runs). */
  agentMadeImpact: { check: (runs, blocked) => runs + (runs === '1' ? ' run, ' : ' runs, ') + blocked + ' blocked',
    checkAtLeast: (runs, blocked) => 'at least ' + runs + ' runs (CI not counted), ' + blocked + ' blocked',
    checkCi: (blocked) => 'CI runs not counted, ' + blocked + ' blocked',
    checks: (n, blocked) => n + (n === '1' ? ' check execution, ' : ' check executions, ') + blocked + ' blocked', skill: (uses) => uses + (uses === '1' ? ' use' : ' uses'), section: () => '' },
  agentVerdicts: { retire: 'Decided: remove', 'retire-pending': 'Removal pending', retired: 'Removed' },
  colUnknown: 'Unknown', agentMadeOlder: (n) => 'Older targets (' + n + ')',
  agentMadeVerdicts: (list) => list ? 'verdicts: ' + list : 'no verdicts yet',
  impactUseSkills: 'Real-work use by skill',
  impactUseSkillsNote: (from, to) => 'Uses from ' + from + ' to ' + to + '. ' + STRINGS_USE_DEF + ' Guidance has no direct use signal; its effect shows only in eval results.',
  impactUseChecks: 'Real-work use by check',
  impactSpend: 'Spend',
  impactSpendTotal: (since, pts, evals, sched, schedFrom, api, verdicts, each, apiEach) => 'Since ' + since + ': ' + pts + ' (eval runs ' + evals + ', scheduled tasks ' + sched + (schedFrom ? ' from ' + schedFrom : '') + ') and ' + api + ' API credit for ' + verdicts + ' decided verdicts, ' + each + ' and ' + apiEach + ' each.',
  accountRatio: (w, r) => 'Rise per logged point, ' + w + ', ' + r.days + ' days: ' + (r.low === null ? 'too little' : r.low.toFixed(2) + ' to ' + r.high.toFixed(2)) + (r.points == null ? '' : ', ' + r.points.toFixed(0) + ' points of rise') + '.',
  accountResets: (n) => 'Unlisted pressed resets, 4 weeks: ' + (n === null ? 'unknown' : n) + '.',
  impactSpendNote: 'The system\'s own use. Allowance spend is in approximate points (≈; hover for the rate); API credit in dollars. Eval runs and API credit are counted at each ingest of results; scheduled tasks and development come from the daily refresh, so a week it has not reached yet reads no value for them. The scheduled-task figures are an estimate, a flat weekly rate (each task\'s runs a week times its median run cost), not a measurement of that week. An eval run is counted whole in the week it fired, so one that straddles a week start can sit about a point from the AI Usage dashboard\'s figure, which counts each hour in its own week.',
  spendTests: 'Eval runs', spendScheduled: 'Scheduled tasks (estimate)', spendApi: 'API credit', spendTotal: 'Allowance total',
  spendDev: (weeks, since) => 'Development (project threads building the system), apart from all of the above: ' + weeks + (since ? '; ' + since + ' in all' : '') + '.',
  spendWeekHead: (which, start) => (which === 'this' ? 'This week' : which === 'last' ? 'Last week' : start),
  pointsApprox: (p) => '\u2248' + p + ' points',
  pointsTip: {
    eval: (usd) => usd + ' of eval runs per estimated point, measured',
    scheduled: (usd) => usd + ' of scheduled tasks per estimated point, measured',
    thread: (usd) => usd + ' of threads per point, from the meter (upper bound)'
  },
  spendNoUse: (pct, noUse, total, causes) => 'In the last 30 days ' + pct + ' of eval run spend bought nothing (' + noUse + ' of ' + total + ')' + (causes ? ', mostly ' + causes : '') + '.',
  spendUsefulnessLink: 'Every eval run, by use',
  spendAllWeeks: 'Every week',
  colEvalRuns: 'Eval runs', colApi: 'API credit', colSchedPoints: 'Scheduled task points', colRunPoints: 'Eval run points',

  opsRuns: 'Workflow and routine runs',
  opsRunsNote: (since) => 'The loop\'s GitHub Actions runs in the public repos since ' + since + ', newest first. Only problems are shown until you clear the box.',
  problemsOnly: 'Problems only',
  cancelReasons: { replaced: 'replaced by a newer run', refused: 'held back (eval limit or pause)' },
  colRun: 'Workflow run', colRepoNumber: 'Repo and #', colNumber: '#', colTitle: 'Title', colUpdated: 'Updated',
  opsPrs: 'Pull requests',
  opsPrsNote: 'The loop\'s open and recently merged pull requests in the public repos.',
  opsIssues: 'Open issues',
  prStates: { open: 'open', merged: 'merged' },

  methodLead: 'How every number on this page is made.',
  removedNone: 'Nothing has been removed by the improvement loop.',
  sortHint: 'Select a column heading to sort.'
};
}

/* The strings that differ while evals run only when asked for (the document's
   `eval_mode`), over `base`, one voice's strings. */
function onDemandStrings(base, you) {
  const obj = you ? 'you' : 'the owner';
  const none = 'No eval planned: evals run only when asked for.';
  const asked = 'Evals run only when asked for';
  const swap = (rows, term, text) => rows.map((r) => (r[0] === term ? [term, text] : r));
  const intro = base.introSkills.slice();
  intro[0] = intro[0].replace('and the improvement loop then evaluates and revises it.', 'and an eval of it runs only when someone asks for one.');
  return {
    onDemand: true,
    introSkills: intro,
    glossary: swap(swap(base.glossary, 'Improvement loop', 'The automated system that runs these evals when they are asked for, keeps the changes that measurably help, and removes what doesn\'t. ' + (you ? 'You set' : 'The owner sets') + ' its thresholds and budget; day to day, it runs without ' + obj + '.'),
      'Trending toward removal', 'Recent eval runs score below the eval runs before them, or the target stopped beating the arm without it. ' + asked + ', and an eval result removes a target only when its eval was asked for.'),
    nextNone: none,
    nextUnscheduled: none,
    nextCell: Object.assign({}, base.nextCell, { unscheduled: base.nextCell.none }),
    stakesHigh: (reason) => 'High stakes: ' + reason + '. It is evaluated first after a new model, and otherwise when asked for.',
    spreadOn: (n) => (n === 1 ? 'One section' : n + ' sections') + ' still on the eval schedule',
    spreadOff: (n) => (n === 1 ? 'One section' : n + ' sections') + ' off the eval schedule',
    pairCaption: base.pairCaption.replace('The loop evaluates a different mix of tasks each week', 'Each week with eval runs covers a different mix of tasks'),
    trendingNote: 'Expected: these targets scored worse in recent eval runs. ' + asked + ', and an eval result removes a target only when its eval was asked for. Nothing is needed from ' + obj + '.',
    settledNote: 'Already decided: a fall against a target\'s own earlier eval runs cannot reverse a verdict. ' + asked + ', so no re-check is planned. Nothing is needed from ' + obj + '.',
    trendingCols: Object.assign({}, base.trendingCols, { recheck: 'Next eval' }),
    lessonWaiting: Object.assign({}, base.lessonWaiting, { 'skill-edit': 'Waiting: the loop revises a skill only when someone asks for a rewrite' }),
    loopStages: base.loopStages.map((s) => (s[0] === 'Eval' ? [s[0], s[1] + ' An eval runs only when asked for.'] : s)),
    fqNote: 'When an eval someone asked for finds a target too easy to measure, the loop asks for harder evals, ideally rebuilt from real work. Each request is followed to the evals that ran.'
  };
}

export const STRINGS = {};
let voice = 'owner';
let onDemand = false;
function build() {
  for (const k of Object.keys(STRINGS)) delete STRINGS[k];
  Object.assign(STRINGS, buildStrings(voice === 'you'));
  if (onDemand) Object.assign(STRINGS, onDemandStrings(STRINGS, voice === 'you'));
  useGlossVoice(voice, onDemand);
}
/* Switch every string to one voice: 'owner' (public, the default) or 'you'. */
export function useVoice(v) {
  voice = v;
  build();
}
/* Word the page for `doc`'s eval mode; a document without `eval_mode` reads
   as continuous. */
export function useEvalMode(doc) {
  const on = !!doc && doc.eval_mode === 'on-demand';
  if (on === onDemand) return;
  onDemand = on;
  build();
}
useVoice('owner');
