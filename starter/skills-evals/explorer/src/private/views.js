/* The private build's overlays: the Today page and the panels each
   shared group adds from the dashboard's own datasets. Every panel hides
   itself when its datasets are empty, so a dashboard with only the explorer
   dataset shows the public views alone. */
import { STRINGS } from '../core/strings.js';
import { clean, parseTime, fmtDateTime, fmtDay, fmtTime, fmtCount, fmtUsd, fmtWeekStart, fmtResetLabel, utcClockToEt, utcMomentToEt } from '../core/format.js';
import { h } from '../core/h.js';
import { fmtPoints } from '../core/points.js';
import { hashFor } from '../core/route.js';
import { table, panel, fold, foldSummary, navLink, guard, how } from '../views/bits.js';
import { alertText, alertHref } from '../views/alerts.js';
import { runsBlock, PROBLEMS_PANEL, runName } from '../views/ops.js';
import { byKey } from '../views/changes.js';
import { rowsOf, some, listCell } from './datasets.js';
import { P } from './strings.js';
import { conversionView } from './conversion.js';
import { isTrending, isSettled, alertKindLabel } from '../core/stats.js';
import { LIST_CAP, repoNumber } from '../views/loop.js';
import { figures, latestChanges } from '../views/summary.js';

const at = (s) => (s ? fmtDateTime(parseTime(s)) : STRINGS.noValue);
const n = (v) => (v === null || v === undefined ? '' : fmtCount(v));
/* A sortable column that shows one field through `f`. */
const col = (label, k, f, num) => ({ label, num, sort: (r) => r[k], cell: (r) => f(r[k]) });
const usd = (v) => (typeof v === 'number' ? fmtUsd(v) : STRINGS.noValue);
const SAFE = /^https:\/\/(github\.com|claude\.ai)\//;
export function plink(url, text) {
  return typeof url === 'string' && SAFE.test(url) ? h('a', { href: url, rel: 'noopener', target: '_blank' }, text) : text;
}
/* plink, plus a '#/' route as a link to a page here. */
const ROUTE = /^#\/[a-z]/;
export function rowLink(url, text) {
  return typeof url === 'string' && ROUTE.test(url) ? navLink(url, text) : plink(url, text);
}
function pill(text, label) {
  const t = String(text || '');
  const kind = /^(Done|OK|Met|Succeeded|Passed|ok|clear)$/i.test(t) ? 'good'
    : /stalled|stopped|not started|failed|^(high|broken)$/i.test(t) ? 'bad'
      : /waiting|partly|needs|not yet|in progress|^(Running|Queued|medium)$/i.test(t) ? 'warn' : '';
  return h('span', { class: 'st ' + kind }, clean(label || t));
}

/* "Monday noon ET": the weekday and clock time of a reset, in the display zone,
   read from the reset itself rather than assumed. */
export function resetLabel(iso) {
  return fmtResetLabel(parseTime(iso));
}

/* Who opened a pull request, in a few words beside its title: "by a bot" or "by <login>".
   GitHub's own account type says so (`Bot`); a login ending in [bot] is the fallback. */
export function byLine(author, type) {
  const a = String(author || '').trim();
  if (!a) return '';
  return type === 'Bot' || /\[bot\]$/i.test(a) ? 'by a bot' : 'by ' + clean(a);
}

const WEEKDAY_STEMS = ['Mon', 'Tues', 'Wednes', 'Thurs', 'Fri', 'Satur', 'Sun'];
const WEEKDAY_WORD = /\b(?:Mon|Tues?|Wed(?:nes)?|Thu(?:rs?)?|Fri|Sat(?:ur)?|Sun)(?:days?|s)?\b/i;
const MONTH_WORD = /\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b|\b\d{4}-\d{2}-\d{2}\b/i;
/* "Mondays 02:00 UTC", "Nov 2 at 16:57 UTC", "at 07:00 UTC" or a bare "07:00 UTC". */
const BARE_UTC = /(?:\b((?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)days?)\s+|\b(?:(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)) (\d{1,2}) at\s+|\bat\s+)?\b(\d{1,2}):(\d{2}) UTC\b/gi;
/* A UTC clock time that already has a local time beside it, as the data words
   it: "06:53 UTC, GitHub Actions (1:53 AM ET)". The parenthesized time is data
   and is read only to find it; the page shows the time computed in its zone. */
const UTC_WITH_LOCAL = /(?:\b((?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)days?)\s+)?(\d{1,2}):(\d{2}) UTC([^()]*)\(([^()]*\b(?:[AP]M|noon|midnight) [A-Z]{2,5})\)/gi;
/* The text of the clause before a match: since the last ; . or ( . */
const clauseBefore = (whole, offset) => whole.slice(0, offset).split(/[;.(]/).pop();

/* The weekday one day earlier (-1) or later (1), keeping the word's shape: Mondays to Sundays, TUESDAY to MONDAY. */
function shiftWeekday(word, delta) {
  const m = /^(Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)(days?)$/i.exec(word);
  const i = WEEKDAY_STEMS.findIndex((x) => x.toLowerCase() === m[1].toLowerCase());
  const out = WEEKDAY_STEMS[(i + 7 + delta) % 7] + m[2].toLowerCase();
  return word === word.toLowerCase() ? out.toLowerCase() : word === word.toUpperCase() ? out.toUpperCase() : out;
}

/* A routine's schedule or note in the display zone only. The routine list words some
   schedules as "Daily 06:53 UTC, GitHub Actions (1:53 AM ET)": the zone's time,
   computed from the UTC one, replaces both, and a "UTC hours ..." aside keeps
   only its own local list (data text, shown as written). A bare UTC time is converted, and a weekday word before
   it moves a day when the zone's date differs. A dated one
   ("Oct 30 at 16:57 UTC") is converted at its own moment. Anything else that
   names a weekday or date it cannot move is left as the data wrote it. */
export function etSchedule(text, refMs) {
  return String(text === null || text === undefined ? '' : text)
    .replace(UTC_WITH_LOCAL, (m, wd, hh, mm, mid, local, offset, whole) => {
      const { text, shift } = utcClockToEt(hh, mm, refMs);
      const before = clauseBefore(whole, offset);
      if (shift !== 0 && WEEKDAY_WORD.test(before)) return m;
      const rest = mid.trim();
      return (wd ? (shift !== 0 ? shiftWeekday(wd, shift) : wd) + ' ' : '') + text + (rest ? (rest.startsWith(',') ? rest : ' ' + rest) : '');
    })
    .replace(/\(UTC hours [^:()]*: /g, '(')
    .replace(BARE_UTC, (m, wd, mon, day, hh, mm, offset, whole) => {
      const before = clauseBefore(whole, offset);
      if (mon) {
        const r = utcMomentToEt(mon, day, hh, mm, refMs);
        if (!r) return m;
        if (r.date !== r.named && WEEKDAY_WORD.test(before)) return m;
        return r.date + ' at ' + r.clock;
      }
      const { text, shift } = utcClockToEt(hh, mm, refMs);
      const at = /^at\s/i.test(m);
      if (shift === 0) return (wd ? wd + ' ' : at ? 'at ' : '') + text;
      if (WEEKDAY_WORD.test(before) || MONTH_WORD.test(before)) return m;
      return wd ? shiftWeekday(wd, shift) + ' ' + text : (at ? 'at ' : '') + text;
    });
}

/* Test use this week against the cap, from eval_allowance and budget. */
export function capUse(allowance, budget) {
  const a = (allowance && allowance[0]) || null;
  if (!a || !budget) return null;
  const b = {};
  budget.forEach((r) => { b[r.setting] = r.value; });
  const cap = (Number(b.weekly_cap) || 0) * 100;
  const left = Math.max(0, cap - (Number(a.points) || 0));
  return { spent: Number(a.points) || 0, cap, stop: (Number(b.stop_when_account_above) || 0) * 100, accountUsed: a.account_week_used,
    /* Points the guard added back for a meter fall the calendar lacks; 0 when none. */
    carried: Number(a.account_carried_points) || 0,
    /* The guard's own room when the row carries it, else re-derived. */
    room: typeof a.room_points === 'number' ? Math.max(0, a.room_points) : Math.max(left, Number(a.pace_room_points) || 0), reservation: ((Number(b.per_run_cap) || 0) + (Number(b.per_run_overrun) || 0)) * 100,
    readingAt: a.account_reading_at, resetsAt: a.week_resets_at,
    /* The weekly limit evals have of their own while they run only on request, and what counts against it. */
    evalLimit: Number.isFinite(a.eval_limit_points) ? a.eval_limit_points : null, evalUsed: Number.isFinite(a.eval_used_points) ? a.eval_used_points : null,
    /* The window's own start when the row has it (a manual reset can fall mid-week), else the week's reset. */
    resetLabel: resetLabel(a.window_start || a.week_resets_at),
    /* eval_spend_7d is a rolling window; anything naming the reset is counted since it. */
    basis: a.measure === 'eval_spend_7d' ? 'rolling' : /since_reset|reset/.test(String(a.measure || '')) ? 'reset' : 'plain' };
}

/* Every routine is counted once: healthy, not run yet, or needing a look, so
   the three add up to `active`, the rows the table lists (build.py leaves
   retired routines out of the dataset). On time applies only to `due`, the
   routines with a run on record or overdue: one that has never run and is not
   yet late (an on-demand routine nothing has fired) is neither on time nor
   late, so it is left out of that count and named on its own. */
export function routineHealth(routines) {
  if (!routines) return null;
  const ok = routines.filter((r) => r.health === 'OK').length;
  const fresh = routines.filter((r) => r.health === 'Not run yet').length;
  return { active: routines.length, ok, fresh, attention: routines.length - ok - fresh, due: routines.length - fresh };
}

function meter(value, max, mark, over) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  return h('div', { class: 'meter' }, h('div', { class: 'fill' + ((over === undefined ? value > max : over) ? ' over' : ''), style: 'width:' + pct.toFixed(1) + '%' }),
    mark !== undefined ? h('div', { class: 'meter-mark', style: 'left:' + Math.min(100, mark).toFixed(1) + '%' }) : null);
}

/* An alert's line: its text, led by its name unless the text already
   starts with it ("tool-powershell: tool-powershell regressed ..."). */
export function alertWhat(a) {
  const name = clean(a.name);
  const text = a.text ? clean(a.text) : alertText(a) || '';
  if (!text) return name;
  return text.startsWith(name + ' ') ? text : name + ': ' + text;
}

/* One list of what needs attention, with a kind column. */
export function attentionRows(dash, doc) {
  const rows = [];
  // A fixture-queue finding is also filed as a half-built issue with the
  // same Finding-ID: list it once, as the issue.
  const filed = new Set();
  for (const r of some(dash, 'half_built_issues') || []) {
    if (r.state !== 'open') continue;
    if (typeof r.finding_id === 'string' && r.finding_id) filed.add(r.finding_id);
    rows.push({ kind: P.kindHalfBuilt(r.kind), severity: r.severity, what: r.title, url: r.url, where: r.repo, age: r.age_days, acts: P.actsHalfBuilt, family: 'half-built', hbKind: r.kind, needsOwner: !!r.needs_owner });
  }
  for (const a of Array.isArray(doc.alerts) ? doc.alerts : []) {
    if (!a) continue;
    // A regression never needs attention: on an undecided subject it is
    // trending toward removal, on a decided one the verdict stands
    // (isSettled). Each is a table of its own on the alert lists.
    if (isTrending(doc, a) || isSettled(doc, a)) continue;
    // An alert scripts/copy_alert_issues.py has filed as a half-built issue
    // with its Finding-ID: list it once, as the issue.
    if (filed.has(a.finding_id)) continue;
    const k = alertKindLabel(doc, a);
    rows.push({ kind: P.kindAlert(k), severity: 'medium', what: alertWhat(a), url: alertHref(a), where: a.subject, age: null, name: a.name, alertKind: a.kind, since: a.drift_since, acts: P.actsAlert, family: 'alert', subject: a.subject });
  }
  const f = doc.fires_without_results;
  if (f && Number.isInteger(f.without_results) && (f.without_results || f.rejected) && typeof f.since === 'string') {
    rows.push({ kind: P.kindFires, severity: 'medium', what: STRINGS.firesLine(f.without_results, Number.isInteger(f.counted) ? f.counted : null, at(f.since), Array.isArray(f.sweeps) ? f.sweeps.length : 0, f.rejected || 0), url: hashFor('activity'), where: null, age: null });
  }
  const q = doc.fixture_queue;
  for (const x of q && Array.isArray(q.findings) ? q.findings : []) {
    if (x && !filed.has(x.finding_id)) rows.push({ kind: P.kindFixture(x.kind || ''), severity: x.severity || 'unknown', what: clean(x.subject || x.finding_id || ''), url: x.url, where: null, age: null, acts: P.actsFixture(x.kind || ''), family: 'fixture' });
  }
  const order = { high: 0, medium: 1, low: 2 };
  return rows.sort((a, b) => (order[a.severity] ?? 3) - (order[b.severity] ?? 3));
}

/* The refresh clock the dashboard uploads on every refresh (dashboard/build.py's
   `refresh` dataset): when the snapshot was built and how many hours a refresh
   is due every. The allowance row's own clock is the fallback for a dashboard
   without that dataset; 12 is the fallback interval. */
export const REFRESH_HOURS = 12;
const HOUR_MS = 3600000;
const refreshRow = (dash) => (rowsOf(dash, 'refresh') || [])[0] || null;

export function refreshHours(dash) {
  const r = refreshRow(dash);
  return r && Number.isFinite(r.refresh_every_hours) && r.refresh_every_hours > 0 ? r.refresh_every_hours : REFRESH_HOURS;
}

/* When the newest snapshot was built; NaN when no dataset says. */
export function snapshotMs(dash) {
  const r = refreshRow(dash);
  if (r && isFinite(parseTime(r.refreshed_at))) return parseTime(r.refreshed_at);
  const a = rowsOf(dash, 'eval_allowance');
  return a && a[0] ? parseTime(a[0].computed_at) : NaN;
}

/* Whole hours the snapshot is old when that is more than an hour past a
   refresh interval, else null. */
export function staleHours(snapMs, nowMs, every) {
  if (!isFinite(snapMs) || !isFinite(nowMs)) return null;
  const hours = (nowMs - snapMs) / HOUR_MS;
  return hours > (every || REFRESH_HOURS) + 1 ? Math.floor(hours) : null;
}

/* Rows of one kind fold into a single row once there are more than this. */
export const GROUP_OVER = 3;
const SEVERITY = { high: 0, medium: 1, low: 2 };

/* Where a folded row's title links, so the group is clickable while shut:
   fixture findings to the Changes page's fixture requests, half-built issues
   to an issue search on their label and Kind in the owners their rows name, alerts on
   one kind of subject to that subject's list here. */
const HALF_BUILT_LABEL = 'half-built-or-broken';
export function groupHref(list) {
  const fam = list[0].family;
  if (fam === 'fixture') return hashFor('changes');
  if (fam === 'half-built') {
    const owners = [...new Set(list.map((r) => String(r.where || '').split('/')[0]).filter((o) => /^[A-Za-z0-9-]+$/.test(o)))].sort();
    if (!owners.length) return null;
    // The group is one Kind (a header line in each issue body, not a label).
    const kind = /^[a-z-]+$/.test(String(list[0].hbKind || '')) ? ['"Kind: ' + list[0].hbKind + '"', 'in:body'] : [];
    const q = ['is:issue', 'is:open', 'label:' + HALF_BUILT_LABEL].concat(kind, owners.map((o) => 'user:' + o)).join(' ');
    return 'https://github.com/search?type=issues&q=' + encodeURIComponent(q);
  }
  if (fam === 'alert') {
    const subjects = new Set(list.map((r) => r.subject));
    const one = subjects.size === 1 ? [...subjects][0] : null;
    return one === 'skill' ? hashFor('skills') : one === 'guidance' ? hashFor('guidance') : null;
  }
  return null;
}

/* How many of a folded kind's rows sit at each severity, worst first, so the
   row never reads as if all of them were at the worst one. */
export function severityCounts(list) {
  const by = new Map();
  for (const r of list) by.set(r.severity, (by.get(r.severity) || 0) + 1);
  return [...by].map(([severity, count]) => ({ severity, count })).sort((a, b) => (SEVERITY[a.severity] ?? 3) - (SEVERITY[b.severity] ?? 3));
}

/* The half-built line's counts, from the same open issue rows the Needs
   attention table lists (attentionRows), so the two cannot disagree. Null
   when the issues dataset is not loaded. */
export function halfBuiltCounts(dash) {
  const rows = some(dash, 'half_built_issues');
  if (!rows) return null;
  const open = rows.filter((r) => r.state === 'open');
  return { open: open.length, high: open.filter((r) => r.severity === 'high').length, needsOwner: open.filter((r) => r.needs_owner).length,
    fixed: rows.filter((r) => r.state === 'closed').length };
}

/* The Needs you list with a kind that has many rows folded into one row (the
   individual rows stay in `children`), so 29 copies of one notice are one
   line. attentionRows stays the flat list, which the Summary's count reads. */
export function attentionGroups(rows) {
  const by = new Map();
  for (const r of rows) {
    if (!by.has(r.kind)) by.set(r.kind, []);
    by.get(r.kind).push(r);
  }
  const out = [];
  for (const list of by.values()) {
    if (list.length <= GROUP_OVER) { list.forEach((r) => out.push(r)); continue; }
    const drift = list[0].alertKind === 'context-drift';
    const names = new Set(list.map((r) => r.name).filter(Boolean));
    const since = list.map((r) => r.since).filter((x) => typeof x === 'string').sort()[0];
    const worst = list.reduce((a, r) => ((SEVERITY[r.severity] ?? 3) < (SEVERITY[a] ?? 3) ? r.severity : a), list[0].severity);
    list.sort((a, b) => (SEVERITY[a.severity] ?? 3) - (SEVERITY[b.severity] ?? 3));
    out.push({ kind: list[0].kind, severity: worst, severities: severityCounts(list), what: drift ? P.driftTitle(list.length, names.size) : P.groupTitle(list.length, list[0].kind),
      note: drift ? P.driftNote(since ? fmtDay(parseTime(since)) : STRINGS.unknown) : list[0].acts || null, url: groupHref(list),
      helpUrl: drift ? P.driftHelpUrl : null, where: null, age: null, children: list });
  }
  return out.sort((a, b) => (SEVERITY[a.severity] ?? 3) - (SEVERITY[b.severity] ?? 3));
}

/* A folded row's severity: one pill when its rows agree, else a count at each. */
function attentionSeverity(r) {
  if (!r.severities || r.severities.length < 2) return pill(r.severity);
  return r.severities.map((s, i) => [i ? ' ' : null, pill(s.severity, s.count + ' ' + s.severity)]);
}

/* A group row's cell: its title, the note on who acts, and every row under a fold. */
function attentionWhat(r) {
  if (!r.children) return rowLink(r.url, clean(r.what));
  return [h('strong', null, rowLink(r.url, clean(r.what))), r.note ? h('p', { class: 'note' }, r.note, r.helpUrl ? [' ', plink(r.helpUrl, P.driftHelpLink)] : null) : null,
    h('details', { class: 'history' }, foldSummary(P.showAll(r.children.length)),
      h('ul', { class: 'plain' }, r.children.map((c) => h('li', null, r.severities && r.severities.length > 1 ? [pill(c.severity), ' '] : null, rowLink(c.url, clean(c.what)), c.needsOwner ? [' ', pill(P.needsYou)] : null))))];
}

/* The use line, its bar and the room line must agree: when the guard still
   has room, a spend above the cap is the rolling window's, not a breach, so
   the bar is scaled to the larger of the two, marked at the cap, and red only
   when there is no room. */
export function allowanceView(cap, nowMs) {
  // While evals run only on request their own weekly limit binds, not the loop's cap.
  const own = cap.evalLimit !== null;
  const used = own ? cap.evalUsed ?? cap.spent : cap.spent, limit = own ? cap.evalLimit : cap.cap;
  const scale = Math.max(limit, used), over = used >= limit;
  return [P.allowanceUse(used.toFixed(1), limit.toFixed(0), cap.basis === 'rolling' ? null : cap.resetLabel),
    meter(used, scale, scale > 0 ? (limit / scale) * 100 : undefined, used > limit && !(cap.room > 0)),
    h('p', null, over && !(cap.room > 0) ? P.allowanceFull(at(cap.resetsAt)) : own ? P.allowanceAsked(cap.reservation.toFixed(1)) : P.allowanceRoom(cap.room.toFixed(1), cap.reservation.toFixed(1)), used > limit && cap.room > 0 ? ' ' + P.allowancePace : null),
    cap.accountUsed !== null && cap.accountUsed !== undefined ? [h('p', null, P.allowanceAccount(Math.round(cap.accountUsed), cap.stop.toFixed(0), Math.round(cap.carried))), meter(cap.accountUsed, 100, cap.stop)] : null];
}

const link = (hash, text) => h('a', { href: hash, class: 'nav-link' }, text);

const driftCount = (r) => (r.repo_drift ? (Number(r.repo_drift.missing) || 0) + (Number(r.repo_drift.extra) || 0) : 0);
const repoDriftText = (r) => (driftCount(r) ? P.repoDrift(Number(r.repo_drift.missing) || 0, Number(r.repo_drift.extra) || 0) : '');

/* A date and a clock time without the year, for a list of recent things. */
const short = (when, refMs) => { const ms = typeof when === 'number' ? when : parseTime(when); return isFinite(ms) ? fmtDay(ms, refMs) + ', ' + fmtTime(ms) : STRINGS.noValue; };

/* What waits on the owner, one row each, under the reason they share. */
function waitingFeed(rows, nowMs) {
  const by = new Map();
  for (const r of rows) { const k = clean(r.why || ''); if (!by.has(k)) by.set(k, []); by.get(k).push(r); }
  return Array.from(by, ([why, list]) => [why ? h('h3', null, why + ' (' + list.length + ')') : null,
    h('ul', { class: 'feed' }, list.map((r) => h('li', null, h('span', null, plink(r.link, clean(r.item)), r.where && r.where !== 'Thread' ? h('span', { class: 'sub' }, ' ' + clean(r.where)) : null),
      h('span', { class: 't' }, short(r.since, nowMs)))))]);
}

/* Today: what waits on the owner first, the loop's state beside it, then what
   happened lately and the three figures. */
function needsView(dash, ctx, nowMs) {
  const doc = ctx.doc;
  const waiting = rowsOf(dash, 'waiting');
  const hb = (rowsOf(dash, 'half_built_summary') || [])[0];
  const hbc = halfBuiltCounts(dash);
  const att = attentionGroups(attentionRows(dash, doc));
  const cap = capUse(rowsOf(dash, 'eval_allowance'), rowsOf(dash, 'budget'));
  const routines = some(dash, 'routines');
  const rh = routineHealth(routines);
  const snap = snapshotMs(dash);
  const problems = (routines || []).filter((r) => r.health !== 'OK');
  const own = some(dash, 'standing_yes') || [];
  const soon = (some(dash, 'checkins') || []).filter((r) => parseTime(r.when) > nowMs).sort((a, b) => parseTime(a.when) - parseTime(b.when)).slice(0, 4);
  const fact = (t, ...kids) => h('div', null, h('dt', null, t), h('dd', null, kids));
  const facts = [
    rh ? fact(P.routinesHeading, P.routinesLine(rh.ok, rh.due, rh.attention, rh.fresh), problems.map((r) => h('p', null, pill(r.health), ' ', plink(r.link, clean(r.name)), repoDriftText(r) ? ' ' + repoDriftText(r) : ''))) : null,
    cap ? fact(P.allowanceHeading, allowanceView(cap, nowMs)) : null,
    soon.length ? fact(P.nextHeading, h('ul', { class: 'plain' }, soon.map((r) => h('li', null, short(r.when, nowMs) + ': ' + clean(r.what))))) : null,
    fact(P.dataHeading, P.dataLine(short(snap, nowMs), short(doc.newest_run, nowMs)))].filter(Boolean);
  const w = waiting ? waiting.length : null;
  return h('div', null,
    h('h1', null, w ? [h('mark', null, P.headThings(w)), P.headWait(w)] : w === 0 ? P.waitingNone : STRINGS.groups.needs),
    h('div', { class: 'grid2' },
      h('div', null,
        w ? h('section', null, waitingFeed(waiting, nowMs)) : null,
        panel(P.attentionHeading, [att.length ? table([
          { label: P.colWhat, sort: (r) => r.what, cell: attentionWhat },
          { label: P.colSeverity, sort: (r) => r.severity, cell: attentionSeverity },
          { label: P.colKind, sort: (r) => r.kind, cell: (r) => [r.kind, r.where ? h('span', { class: 'desc' }, clean(r.where)) : null] },
          { label: P.colAge, num: true, sort: (r) => r.age, cell: (r) => (r.age === null || r.age === undefined ? '' : r.age + ' d') }], att)
          : h('p', null, P.attentionNone),
        how( h('p', null, P.attentionNote),
          hbc && hbc.open > 0 ? h('p', null, P.hbLine(n(hbc.open), n(hbc.high), n(hbc.needsOwner), n(hbc.fixed)), ' ',
            hb && hb.checked_at ? P.hbChecked(at(hb.checked_at)) + (hb.incomplete ? P.hbIncomplete : '') : P.hbNever) : null)])),
      h('section', null, h('dl', { class: 'facts' }, facts))),
    h('div', { class: 'grid2 lately' },
      guard(STRINGS.frontLately, () => panel(STRINGS.frontLately, latestChanges(doc, ctx.ext.changePulls(), 6))),
      guard(P.syH, () => panel(P.syShort, own.length ? [h('ul', { class: 'feed' }, own.slice(0, 6).map((r) => h('li', null, h('span', null, clean(r.what)), h('span', { class: 't' }, clean(r.date)),
        h('span', { class: 'w' }, listCell(r.links).map((l) => plink(l && l.url, clean(l && l.label))))))),
      h('p', { class: 'more' }, link(hashFor('changes'), P.syAll(own.length)))] : null))),
    guard(STRINGS.frontFigures, () => panel(STRINGS.frontFigures, figures(doc))));
}

/* One row's uses. A skill's are sessions, not calls: one session's subagents
   can call a skill many times (skills-evals#1491). A skill-surface row's
   `sessions` is every session, used or not, so only these kinds take it. */
const rowUses = (r) => Number((r.kind === 'skill' || r.kind === 'skill-read') && r.sessions) || Number(r.invocations) || 0;

function usageGroup(rows, keyOf) {
  const by = new Map();
  for (const r of rows) {
    const k = keyOf(r);
    if (!by.has(k)) by.set(k, { key: k, kind: r.kind, name: r.name, repo: r.repo, week: r.week, surface: r.surface, uses: 0, sessions: null, blocked: null, overridden: null, repos: new Set(), last: '' });
    const g = by.get(k);
    g.uses += rowUses(r);
    for (const f of ['sessions', 'blocked', 'overridden']) if (r[f] !== null && r[f] !== undefined) g[f] = (g[f] || 0) + r[f];
    g.repos.add(r.repo);
    if (r.week > g.last) g.last = r.week;
  }
  return Array.from(by.values());
}

/* A cost panel value: approximate points for allowance spend, dollars for the
   API credit and the rates (dollars per point), else as the data says. */
const POINT_KEYS = ['points_per_verdict', 'bar_build', 'dev_points', 'sched_points_per_week'];
const approxCell = (v) => (typeof v === 'number' ? fmtPoints(v) : STRINGS.noValue);
/* A routine's cost: blank on a row with no cost of its own (a workflow), else as approxCell. */
const taskPts = (v) => (v === undefined ? '' : approxCell(v));
function costValue(r) {
  if (r.value === null || r.value === undefined) return STRINGS.noValue;
  if (POINT_KEYS.includes(r.key)) return approxCell(r.value);
  if (r.key === 'api_usd_per_verdict') return usd(r.value);
  if (/usd_per_point$/.test(r.key)) return usd(r.value) + P.perPoint;
  return typeof r.value === 'number' ? fmtCount(r.value) : clean(r.value);
}

/* "Scheduled tasks use ≈X a week: ≈Y in the loop, ≈Z outside it…" from the
   routines rows' cost (dashboard/build.py task_costs); null when no row has
   one. The eval runner (lane eval_cap) is in eval runs, not this total. */
export function taskCostLine(rows) {
  const meter = rows.filter((r) => r.lane === 'meter'), cap = rows.filter((r) => r.lane === 'eval_cap');
  if (!meter.length && !cap.length) return null;
  const sum = (list) => list.reduce((t, r) => t + (r.points_per_week || 0), 0);
  return h('p', null, P.taskCost(fmtPoints(sum(meter)), fmtPoints(sum(meter.filter((r) => r.in_loop))), fmtPoints(sum(meter.filter((r) => !r.in_loop))),
    cap.length ? fmtPoints(sum(cap)) : '', meter.filter((r) => r.points_per_week === null).length));
}

/* The standing-yes log's last seven days, newest first: by day, then one
   entry per thread with its steps under it. The newest two days stay open.
   When there are no uses, build.py writes one row whose `what` says why. */
const OPEN_DAYS = 2;
/* Some log lines carry a thread as a Markdown link: show its words only. */
const threadName = (t) => clean(String(t).replace(/^\[(.*)\]\([^)]*\)$/, '$1'));
function standingYesPanel(dash) {
  const rows = some(dash, 'standing_yes');
  const stepLinks = (r) => listCell(r.links).map((l) => [' ', plink(l && l.url, clean(l && l.label))]);
  const feed = (list) => {
    const threads = new Map();
    for (const r of list) { if (!threads.has(r.thread)) threads.set(r.thread, []); threads.get(r.thread).push(r); }
    return h('ul', { class: 'feed' }, Array.from(threads, ([thread, steps]) => h('li', null,
      thread ? h('strong', null, threadName(thread)) : null, steps.map((r) => h('span', { class: 'w' }, clean(r.what), stepLinks(r))))));
  };
  return rows && guard(P.syH, () => {
    // A dated line can carry its time; the day alone groups it.
    const days = byKey(rows, (r) => (r.date || '').split(/, (?=\d{1,2}:)/)[0]);
    return panel(P.syH, [h('p', { class: 'note' }, P.syN),
      days.slice(0, OPEN_DAYS).map(([day, list]) => [day ? h('h3', { class: 'day' }, day) : null, feed(list)]),
      days.slice(OPEN_DAYS).map(([day, list]) => h('details', { class: 'history' }, h('summary', null, P.syDay(day, list.length)), feed(list))),
      how( h('p', null, P.syWhere))]);
  });
}

/* A second, quieter line under a cell's first. */
const second = (kids) => h('span', { class: 'sub', style: 'display:block' }, kids);

/* A schedule in a few words: what comes before the first aside. */
export const shortSchedule = (text) => text.replace(/\s*(?:\(|;|, (?:fired|each|GitHub)\b)[\s\S]*$/, '');

/* One task's name, what it does, and its long note behind a fold. */
function taskCell(r, nowMs) {
  const when = etSchedule(r.schedule, nowMs);
  const notes = [shortSchedule(when) === when ? null : when, etSchedule(r.note || '', nowMs)].filter(Boolean);
  return [plink(r.link, clean(r.name)), r.what ? h('span', { class: 'desc' }, clean(r.what)) : null,
    notes.length ? h('details', { class: 'history' }, h('summary', null, P.colNote), notes.map((t) => h('p', { class: 'sub' }, clean(t)))) : null];
}

export function makeExt(dash, opts) {
  const now = (opts && opts.now) || Date.now;
  const asOf = (id) => asOfLine(id, snapshotMs(dash));
  const ok = (id) => !!some(dash, id);
  const usage = () => (some(dash, 'usage_rows') || []);
  const ext = {
    covers(key) {
      if (key === 'prs') return ok('open_prs') || ok('merged_prs');
      if (key === 'use') return usage().some((r) => r.kind !== 'hook_all');
      if (key === 'cost') return ok('cost_benefit_summary');
      if (key === 'runs') return ok('run_stream');
      if (key === 'issues') return ok('open_issues');
      return false;
    },
    needs: (ctx) => needsView(dash, ctx, now()),
    /* One line above every group when the snapshot is older than a refresh allows. */
    banner() {
      const snap = snapshotMs(dash);
      const every = refreshHours(dash);
      const hours = staleHours(snap, now(), every);
      return hours === null ? null : h('p', { class: 'panel failure', role: 'status' }, P.staleBanner(fmtDateTime(snap), hours, every));
    },
    /* How many things wait on the owner, for the tab. */
    due: () => (rowsOf(dash, 'waiting') || []).length,
    costPanels(ctx, doc) {
      const v = conversionView(doc);
      return v ? fold(P.conversionHeading, v) : null;
    },
    rosterWhy(ctx, model) {
      const r = (some(dash, 'roster') || []).find((x) => x.id === model);
      return r && r.why ? r.why : null;
    },
    subjectUse(ctx, name) {
      const rows = usage().filter((r) => r.kind === 'skill' && r.name === name);
      if (!rows.length) return null;
      const byRepo = usageGroup(rows, (r) => r.repo).sort((a, b) => b.uses - a.uses);
      return [h('h3', null, P.byRepoHeading), table([
        col(P.colRepo, 'repo', clean),
        col(P.colUses, 'uses', n, true),
        { label: P.colLastWeek, sort: (g) => g.last, cell: (g) => fmtWeekStart(g.last) }], byRepo)];
    },
    /* The live merged pull requests, in the document's own shape, for the changes list. */
    changePulls() {
      return (some(dash, 'merged_prs') || []).map((p) => ({ repo: p.repo, number: p.number, title: p.title, state: 'merged', created_at: p.created_at,
        merged_at: p.closed_at, url: p.url }));
    },
    impactUse() {
      const rows = usage().filter((r) => r.kind !== 'hook_all');
      const sources = some(dash, 'usage_sources');
      const blocked = { label: P.colBlocked, num: true, sort: (g) => g.blocked, cell: (g) => [n(g.blocked), g.overridden ? second(P.redCi(n(g.overridden))) : null] };
      return [fold(P.useHeading, rows.length ? [table([
        { label: P.colName, cls: 'name', sort: (g) => g.name, cell: (g) => [clean(g.name), second(g.kind === 'hook' ? 'hard check' : clean(g.kind))] },
        { label: P.colUses, num: true, sort: (g) => g.uses, cell: (g) => [n(g.uses), g.sessions ? second(P.inSessions(n(g.sessions))) : null] },
        blocked,
        { label: P.colRepos, num: true, sort: (g) => g.repos.size, cell: (g) => n(g.repos.size) },
        { label: P.colLastWeek, sort: (g) => g.last, cell: (g) => fmtWeekStart(g.last) }], usageGroup(rows, (r) => r.kind + '|' + r.name).sort((a, b) => b.uses - a.uses), { tall: true, cap: 12 }),
      how( h('p', null, P.useNote))] : null),
      fold(P.byWeekHeading, rows.length ? table([
        { label: P.colWeek, cls: 'name', sort: (g) => g.week, cell: (g) => [fmtWeekStart(g.week), second(clean(g.surface))] },
        col(P.colUses, 'uses', n, true),
        blocked],
      usageGroup(rows.filter((r) => r.kind !== 'guidance-check'), (r) => r.week + '|' + r.surface).sort((a, b) => (a.week < b.week ? 1 : -1)), { tall: true, cap: 12 }) : null),
      fold(P.sourcesHeading, sources ? table([
        { label: P.colFile, cls: 'name', sort: (r) => r.scope, cell: (r) => [clean(r.scope), second(clean(r.file) + ' \u00b7 ' + clean(r.surface))] },
        { label: P.colFrom, sort: (r) => r.from, cell: (r) => [at(r.from), second(P.to(at(r.to)))] },
        { label: P.colRead, num: true, sort: (r) => r.scanned, cell: (r) => (r.scanned === null ? '' : fmtCount(r.scanned) + ' ' + clean(r.scanned_unit || '')) },
        col(P.colMade, 'generated_at', at)], sources) : null)];
    },
    cost(ctx, doc) {
      const weeks = some(dash, 'cost_benefit_weeks');
      const rows = some(dash, 'cost_benefit_summary') || [];
      const dev = (r) => r.group === 'development';
      const sumTable = (list) => table([
        { label: P.colMeasure, cls: 'name', cell: (r) => [clean(r.label), r.note ? second(clean(r.note)) : null] },
        { label: P.colValue, num: true, sort: (r) => r.value, cell: costValue },
        { label: P.colTarget, cell: (r) => [r.status ? pill(r.status) : null, r.target ? second(clean(r.target)) : null] }], list, { cls: 'list stack' });
      return [panel(P.costHeading, [sumTable(rows.filter((r) => !dev(r))),
        weeks ? h('details', { class: 'history' }, h('summary', null, P.costByWeek), table([
          { label: P.colWeek, sort: (r) => r.week, cell: (r) => fmtWeekStart(r.week) },
          { label: STRINGS.colRunPoints, num: true, sort: (r) => r.run_points_est, cell: (r) => [approxCell(r.run_points_est), second(STRINGS.ofRuns(n(r.run_count)))] },
          col(STRINGS.colSchedPoints, 'sched_points', approxCell, true),
          col(P.colAllowancePoints, 'total_points', approxCell, true),
          col(STRINGS.colApi, 'api_usd', usd, true),
          col(P.colChanges, 'changes', n, true),
          col(P.colReach, 'real_work_reach', n, true),
          col(P.colMessages, 'owner_messages', n, true)], weeks.slice().sort((a, b) => (a.week < b.week ? 1 : -1)), { cap: 12 })) : null,
        how( h('p', null, P.costNote(doc)))]),
      panel(P.devHeading, [h('p', { class: 'note' }, P.devNote), sumTable(rows.filter(dev))])];
    },
    /* The dashboard's own clock, for the data-times line under a page. */
    times: () => [{ label: P.snapshotTime, ms: snapshotMs(dash) }],
    opsTop() {
      const rows = some(dash, 'routines');
      const soon = some(dash, 'checkins');
      const item = (r) => h('li', null, h('span', null, clean(r.what)), h('span', { class: 't' }, short(r.when, now())));
      return [guard(P.routinesTable, () => panel(P.routinesTable, rows ? [taskCostLine(rows), table([
        { label: P.colRoutine, cls: 'name', sort: (r) => r.name, cell: (r) => taskCell(r, now()) },
        { label: P.colSchedule, cell: (r) => clean(shortSchedule(etSchedule(r.schedule, now()))) },
        { label: P.colLastRun, sort: (r) => r.last_run, cell: (r) => short(r.last_run, now()) },
        col(P.colHealth, 'health', pill),
        { label: P.colPtsWeek, num: true, sort: (r) => r.points_per_week, cell: (r) => [taskPts(r.points_per_week),
          typeof r.runs_per_week === 'number' ? second(P.perRun(n(r.runs_per_week), taskPts(r.points_per_run))) : null] }], rows, { cap: 10 })] : null)),
      guard(P.checkinsHeading, () => panel(P.checkinsHeading, soon ? [h('ul', { class: 'feed' }, soon.slice(0, 8).map(item)),
        fold(P.later(soon.length - 8), soon.length > 8 ? h('ul', { class: 'feed' }, soon.slice(8).map(item)) : null)] : null))];
    },
    changesBottom() { return standingYesPanel(dash); },
    runs() {
      const PROBLEM = ['Failed', 'Cancelled', 'Needs approval'];
      const took = (v, r) => (v === null || v === undefined ? (r.state === 'Queued' ? 'queued' : 'running')
        : v >= 3600 ? Math.floor(v / 3600) + 'h ' + String(Math.floor((v % 3600) / 60)).padStart(2, '0') + 'm'
          : Math.floor(v / 60) + 'm ' + String(v % 60).padStart(2, '0') + 's');
      return panel(P.runsHeading, [h('p', { class: 'note' }, P.runsNote(refreshHours(dash))), runsBlock([
        { label: P.colRun, cls: 'name', sort: (r) => runName(r.title, r.name), cell: (r) => [plink(r.link, clean(runName(r.title, r.name))), second(clean(r.source || ''))] },
        col(P.colState, 'state', pill),
        { label: P.colWhen, sort: (r) => r.at, cell: (r) => short(r.at, now()) },
        { label: P.colTook, num: true, sort: (r) => r.duration_s, cell: (r) => took(r.duration_s, r) }],
      some(dash, 'run_stream').slice().sort((a, b) => String(b.at).localeCompare(String(a.at))), (r) => PROBLEM.includes(r.state))], PROBLEMS_PANEL);
    },
    prs() {
      const open = some(dash, 'open_prs') || [];
      const merged = some(dash, 'merged_prs') || [];
      return panel(P.prsHeading, [open.length ? [h('h3', null, P.openPrs), table([
        { label: STRINGS.colTitle, cls: 'name', sort: (p) => p.title, cell: (p) => [plink(p.url, clean(p.title)),
          second([repoNumber(p.repo, p.number, p.url), [byLine(p.author, p.author_type), p.labels ? clean(p.labels) : ''].filter(Boolean).map((t) => ' \u00b7 ' + t).join('')])] },
        { label: P.colChecks, sort: (p) => p.checks, cell: (p) => plink(p.checks_url, pill(p.checks)) },
        col(P.colOpened, 'created_at', (v) => short(v, now()))], open, { cls: 'list', tall: true, cap: LIST_CAP })] : null,
      merged.length ? [h('h3', null, P.mergedPrs), prRows(merged, now())] : null]);
    },
    issues() {
      return panel(P.issuesHeading, [table([
        { label: STRINGS.colTitle, cls: 'name', sort: (i) => i.title, cell: (i) => [plink(i.url, clean(i.title)),
          second([repoNumber(i.repo, i.number, i.url), i.labels ? ' \u00b7 ' + clean(i.labels) : null])] },
        col(STRINGS.colUpdated, 'updated_at', (v) => short(v, now()))],
      some(dash, 'open_issues').slice().sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at))), { cls: 'list stack', tall: true, cap: LIST_CAP })]);
    },
    opsBottom() {
      return [
        panel(P.ingestsHeading, ok('eval_ingests') ? [h('p', { class: 'note' }, P.ingestsNote), table([
          { label: P.colEvalRun, cls: 'name', sort: (r) => r.run_id || r.message, cell: (r) => plink(r.url, clean(r.run_id || r.message)) },
          col(P.colSaved, 'ingested_at', at)], some(dash, 'eval_ingests'), { cls: 'list stack', tall: true, cap: 8 })] : null),
        panel(P.threadsHeading, ok('threads') ? threadTables(some(dash, 'threads'), now()) : null)];
    },
    searchExtra() {
      const out = [];
      for (const p of (some(dash, 'open_prs') || []).concat(some(dash, 'merged_prs') || [])) {
        out.push({ kind: 'pr', title: p.title, url: p.url, text: [p.title, p.repo, '#' + p.number, p.branch].join(' '), detail: p.repo + ' #' + p.number });
      }
      for (const i of some(dash, 'open_issues') || []) out.push({ kind: 'issue', title: i.title, url: i.url, text: [i.title, i.repo, '#' + i.number, i.labels].join(' '), detail: i.repo + ' #' + i.number });
      return out;
    }
  };
  return ext;
}

/* Threads still going first; the finished ones fold away under their count. */
export function threadTables(threads, nowMs) {
  const cols = [
    { label: P.colThread, cls: 'name', sort: (r) => r.title, cell: (r) => plink(r.link, clean(r.title)) },
    col(P.colState, 'state', pill),
    { label: P.colActive, sort: (r) => r.last_active, cell: (r) => short(r.last_active, nowMs) }];
  const open = threads.filter((r) => r.state !== 'Done'), done = threads.filter((r) => r.state === 'Done');
  return [open.length ? table(cols, open, { cls: 'list stack', cap: 8 }) : h('p', null, P.threadsNoneOpen), fold(P.threadsDone(done.length), done.length ? table(cols, done, { cls: 'list stack', tall: true, cap: 12 }) : null)];
}

function prRows(rows, nowMs) {
  return table([
    { label: STRINGS.colTitle, cls: 'name', sort: (p) => p.title, cell: (p) => [plink(p.url, clean(p.title)), second(repoNumber(p.repo, p.number, p.url))] },
    { label: P.colMerged, sort: (p) => p.closed_at || p.created_at, cell: (p) => short(p.closed_at || p.created_at, nowMs) }],
  rows.slice().sort((a, b) => String(b.closed_at || b.created_at).localeCompare(String(a.closed_at || a.created_at))), { cls: 'list stack', tall: true, cap: LIST_CAP });
}
