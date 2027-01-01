/* For engineers: every run behind the numbers. */
import { STRINGS } from '../core/strings.js';
import { clean, friendlyModel, parseTime, fmtDay, fmtCount } from '../core/format.js';
import { normRun } from '../core/stats.js';
import { h, link } from '../core/h.js';
import { table, fold } from './bits.js';
import { guidanceSections, skillList } from '../core/util.js';

/* One fold per kind of target: its eval runs, then the decisions on them. */
function runsFold(doc, mode, title) {
  const guidance = mode === 'guidance';
  const subjects = guidance
    ? guidanceSections(doc).filter(Boolean).map((s) => ({ name: s.id, runs: s.runs, verdict: s.verdict, reason: s.verdict_reason, alone: s.alone_verdict }))
    : skillList(doc).filter(Boolean).map((s) => ({ name: s.name, runs: s.runs, verdict: s.verdict, reason: s.verdict_reason }));
  const refMs = parseTime(doc.generated_at);
  const ARMS = guidance ? [['with', STRINGS.colSection], ['without', STRINGS.colNone], ['full', STRINGS.colFull], ['ablated', STRINGS.colAblated]]
    : [['with', STRINGS.colWith], ['without', STRINGS.colWithout]];
  const rows = [];
  subjects.forEach((s) => (Array.isArray(s.runs) ? s.runs : []).forEach((raw) => {
    const r = normRun(raw, mode);
    if (r) rows.push({ name: clean(s.name), r });
  }));
  const verdicts = subjects.filter((s) => s.verdict || s.reason).map((s) => ({ name: clean(s.name),
    verdict: clean(s.verdict) + (s.alone ? ' / ' + clean(s.alone) : '') + (s.reason ? ': ' + clean(s.reason) : '') }));
  return fold(title, [rows.length ? table([
    { label: STRINGS.colName, cls: 'name', sort: (x) => x.name, cell: (x) => [x.name,
      h('span', { class: 'desc' }, [clean(x.r.fixture), friendlyModel(x.r.model), clean(x.r.cli)].filter(Boolean).join(', '))] },
    { label: STRINGS.colWhen, sort: (x) => x.r.at, cell: (x) => link(x.r.url, fmtDay(x.r.at, refMs)) || fmtDay(x.r.at, refMs) },
    { label: STRINGS.colWithWithout, cell: (x) => ARMS.filter(([k]) => x.r[k]).map(([k, label]) => h('span', { class: 'desc' }, label + ': ' + fmtCount(x.r[k].passed) + '/' + fmtCount(x.r[k].total))) }
  ], rows, { cap: 12 }) : null,
  verdicts.length ? table([{ label: STRINGS.colName, cls: 'name', cell: (v) => v.name }, { label: STRINGS.colVerdict, cell: (v) => v.verdict }], verdicts, { cap: 12 }) : null]);
}

export function engineersView(doc, url) {
  const src = doc.source || {};
  const short = (x) => (/^[0-9a-f]{7,40}$/.test(String(x || '')) ? String(x).slice(0, 12) : STRINGS.unknown);
  return h('section', null, h('h2', null, STRINGS.engineersHeading),
    h('p', { class: 'note' }, STRINGS.dataFile(url), src.repository ? ' ' + STRINGS.source(clean(src.repository), short(src.repository_commit), short(src.results_commit)) : null),
    runsFold(doc, 'skills', STRINGS.engineersSkills), runsFold(doc, 'guidance', STRINGS.engineersSections));
}
