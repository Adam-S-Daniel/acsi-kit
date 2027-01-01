/* Operations: workflow runs, pull requests and issues. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, fmtDay, fmtDateTime } from '../core/format.js';
import { h, link } from '../core/h.js';
import { table, panel, fold, timesLine, refreshCap, guard } from './bits.js';
import { prTable, repoNumber, LIST_CAP } from './loop.js';

export const PROBLEM = ['failure', 'timed_out', 'startup_failure', 'cancelled', 'action_required'];

/* A run that ended badly. A cancellation the loop expects (`cancel_reason`:
   replaced by a newer run, or refused by the eval limit or pause) is not one. */
const isProblem = (r) => PROBLEM.includes(r.conclusion) && !r.cancel_reason;

/* The attributes of a panel whose "Problems only" switch starts on. */
export const PROBLEMS_PANEL = { class: 'block problems-only' };

/* A "Problems only" switch, on when the page opens, that hides the rows marked
   data-ok and re-counts the rows each table shows, with no re-render. */
export function problemsToggle() {
  return h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: true, onchange: (e) => {
    const box = e.currentTarget.closest('section');
    if (!box) return;
    box.classList.toggle('problems-only', e.currentTarget.checked);
    box.querySelectorAll('.tablewrap').forEach(refreshCap);
  } }), ' ' + STRINGS.problemsOnly);
}

/* Five cron fields, as in "scheduled — 47 8 * * *". */
const CRON = /(?:^|\s)(?:[\d*/,-]+\s+){4}[\d*/,A-Za-z-]+(?=\s|$)/;
export const hasCron = (text) => typeof text === 'string' && CRON.test(text) && text.includes('*');

/* What a run is called: its title, but never a cron expression: a scheduled
   run takes its workflow's name, or "Scheduled run". */
export function runName(title, workflow) {
  const t = typeof title === 'string' && title.trim() ? title.trim() : '';
  if (t && !hasCron(t)) return t;
  const w = typeof workflow === 'string' && workflow.trim() && !hasCron(workflow) ? workflow.trim() : '';
  return w || STRINGS.scheduledRun;
}

/* A list of runs: the problems behind their switch, or, with none, one line
   saying so and every run in a fold. */
export function runsBlock(cols, rows, problem) {
  if (rows.some(problem)) {
    return [problemsToggle(), table(cols, rows, { cls: 'list stack', tall: true, cap: 12, counts: problem, rowAttrs: (r) => (problem(r) ? null : { 'data-ok': '' }) })];
  }
  return [h('p', null, STRINGS.noProblems(rows.length)), fold(STRINGS.allRuns(rows.length), table(cols, rows, { cls: 'list stack', tall: true, cap: 12 }))];
}

function runCell(r) {
  const name = clean(runName(r.title, r.workflow));
  const flow = clean(r.workflow || '');
  return [link(r.url, name) || name, h('span', { class: 'sub', style: 'display:block' }, [clean(String(r.repo).split('/').pop()), flow && flow !== name && !hasCron(flow) ? flow : null].filter(Boolean).join(' \u00b7 '))];
}

function runsView(doc) {
  const a = doc.activity;
  if (!a || !Array.isArray(a.runs) || !a.runs.length) return null;
  const rows = a.runs.filter(Boolean).slice().sort((x, y) => (x.created_at < y.created_at ? 1 : -1));
  const state = (r) => STRINGS.cancelReasons[r.cancel_reason] || r.conclusion || r.state || STRINGS.unknown;
  return [h('p', { class: 'note' }, STRINGS.opsRunsNote(fmtDateTime(parseTime(a.since)))), runsBlock([
    { label: STRINGS.colRun, cls: 'name', sort: (r) => runName(r.title, r.workflow), cell: (r) => runCell(r) },
    { label: STRINGS.colState, sort: state, cell: (r) => h('span', { class: 'st ' + (isProblem(r) ? 'bad' : r.conclusion === 'success' ? 'good' : '') }, clean(state(r))) },
    { label: STRINGS.colWhen, sort: (r) => r.created_at, cell: (r) => fmtDateTime(parseTime(r.created_at)) }], rows, isProblem)];
}

function prsView(doc, refMs) {
  const a = doc.activity;
  if (!a || !Array.isArray(a.pulls) || !a.pulls.length) return null;
  return [h('p', { class: 'note' }, STRINGS.opsPrsNote), prTable(a.pulls.filter(Boolean), refMs)];
}

function issuesView(doc, refMs) {
  const a = doc.activity;
  if (!a || !Array.isArray(a.issues) || !a.issues.length) return null;
  return table([
    { label: STRINGS.colTitle, cls: 'name', sort: (i) => i.title, cell: (i) => [link(i.url, clean(i.title)) || clean(i.title), h('span', { class: 'sub', style: 'display:block' }, repoNumber(i.repo, i.number, i.url))] },
    { label: STRINGS.colUpdated, sort: (i) => i.updated_at, cell: (i) => fmtDay(parseTime(i.updated_at), refMs) }
  ], a.issues.filter(Boolean).slice().sort((x, y) => String(y.updated_at).localeCompare(String(x.updated_at))), { cls: 'list stack', tall: true, cap: LIST_CAP });
}

export function opsView(doc, ctx) {
  const refMs = parseTime(doc.generated_at);
  const ext = ctx && ctx.ext;
  const covers = (k) => !!(ext && ext.covers && ext.covers(k));
  return h('div', null,
    ext && ext.opsTop ? guard(null, () => ext.opsTop(ctx)) : null,
    guard(STRINGS.opsRuns, () => (covers('runs') ? ext.runs(ctx) : panel(STRINGS.opsRuns, runsView(doc), PROBLEMS_PANEL))),
    guard(STRINGS.opsPrs, () => (covers('prs') ? ext.prs(ctx) : panel(STRINGS.opsPrs, prsView(doc, refMs)))),
    guard(STRINGS.opsIssues, () => (covers('issues') ? ext.issues(ctx) : panel(STRINGS.opsIssues, issuesView(doc, refMs)))),
    ext && ext.opsBottom ? guard(null, () => ext.opsBottom(ctx)) : null,
    timesLine(doc, ['activity'], ext && ext.times ? ext.times() : []));
}
