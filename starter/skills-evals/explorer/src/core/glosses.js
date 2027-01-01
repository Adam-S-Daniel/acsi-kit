/* The plain line for a guidance section, and the page's one glossary. The
   lines are data (explorer/glosses.yml, carried by the document as each
   section's `gloss`), written for the public page: `yours` turns "the
   owner's" into "your" in the private one. */
let you = false;
export const GLOSS_MISSING = 'A plain-language description of this section has not been written yet.';
export const yours = (text) => (you ? text.replace(/the owner's/g, 'your').replace(/The owner's/g, 'Your') : text);
export const glossOf = (s) => (s && (s.gloss || s.description) ? yours(String(s.gloss || s.description)) : GLOSS_MISSING);
export const TERMS = {};

/* One definition per term the page uses, so each concept has one word and one
   meaning. `label` is the term as the page words it; `text` is what the
   definition box says. Keyed by the id `defn()` takes. */
function buildTerms(you, onDemand) {
  const whose = you ? 'your' : 'the owner\'s', sets = you ? 'You set' : 'The owner sets';
  return {
  skill: { label: 'Skill', text: 'A page of instructions Claude reads before a certain kind of task. The loop evaluates each skill and keeps, revises or removes it by the results.' },
  section: { label: 'Guidance section', text: 'One topic, under its own heading, in the guidance Claude reads at the start of every working session on ' + whose + ' projects.' },
  subject: { label: 'Target', text: 'What is being measured: a hard check, a skill or a guidance section.' },
  eval: { label: 'Eval', text: 'One fixed practice task plus the checks that score it. The code calls its files a fixture.' },
  fixture: { label: 'Fixture', text: 'One small practice task, the same every time.' },
  arm: { label: 'Arm', text: 'One way of running a task, such as with the skill or without it. Each eval run compares arms.' },
  run: { label: 'Eval run', text: 'One run of one eval on one target and one model. It attempts the task several times in each arm.' },
  comparisonRun: { label: 'Comparison run', text: 'An eval run in which both arms of a comparison, such as with and without the skill, were scored together. Only these count toward a verdict.' },
  trial: { label: 'Trial', text: 'A single attempt at a task by one model. An eval run is made of several trials.' },
  hardCheck: { label: 'Hard check', text: 'A rule a computer enforces by refusing a commit or push that breaks it, and again in CI. The checks that score an eval are separate.' },
  check: { label: 'Check', text: 'In an eval, a yes-or-no condition a computer scores without opinion, such as \'did it create this file\'. Results read \'N of M checks passed\'.' },
  judge: { label: 'Judge', text: 'A separate AI model that reads each attempt and scores it from 0 to 10. It never does the task.' },
  judgeScore: { label: 'Judge score', text: 'What the judge gives an attempt: 0 to 10, ten the best.' },
  percentagePoint: { label: 'Percentage point', text: 'One point on the 0 to 100 percent scale of checks passed. Going from 75% to 25% is a drop of 50 percentage points.' },
  verdict: { label: 'Verdict', text: 'The loop\'s decision about a target: keep it, remove it, or not decided yet. The colored status label shows it.' },
  fire: { label: 'Eval start', text: 'The loop launching one eval run. Its results should come back within 2 hours.' },
  sweep: { label: 'Sweep', text: 'A group of eval starts with no results that started within an hour of each other. It usually means one outage, not separate failures.' },
  decisive: { label: 'Decisive', text: 'An eval run that counted toward the point where its model-and-task comparison reached a keep-or-remove verdict.' },
  building: { label: 'Building', text: 'An eval run that counts toward a model-and-task comparison which has not reached a verdict yet.' },
  stranded: { label: 'Stranded', text: 'A usable eval run that a change to the text, eval or model dropped before its comparison reached a verdict.' },
  gain: { label: 'Gain', text: 'Checks passed with the target minus checks passed without it, as a share of all checks. Plus means it helped.' },
  advantage: { label: 'Advantage', text: 'The average score with the target minus the average score without it, on a scale from 0 to 1. Plus means it helped.' },
  trending: { label: 'Trending toward removal', text: 'Recent eval runs score below the eval runs before them, or the target stopped beating the arm without it. This is expected: if the trend holds, the loop removes the target.' },
  blockedHooks: { label: 'Blocked', text: 'A hard check refused a commit or push (in a local git hook on a computer), or failed a pull request check in CI.' },
  points: { label: 'Points', text: 'Percent of the Claude plan\'s weekly allowance; \u2248 marks points converted from dollars.' },
  models: { label: 'Roster', text: 'The models the evals run on, and the judge that scores them.' },
  acsi: { label: 'ACSI', text: 'Automatic continuous self-improvement: the whole system, from hard checks, skills and guidance to the evals, the loop and these pages.' },
  loop: { label: 'The loop', text: 'The part of ACSI that runs on its own. It finds lessons in real work, runs evals' + (onDemand ? ' when they are asked for' : ' on a schedule') + ', keeps the changes that measurably help and removes what doesn\'t. ' + sets + ' its thresholds and budget.' },
  ablation: { label: 'Ablation', text: 'Running with all the guidance except one section, to see whether it still makes a difference.' }
  };
}
/* The terms the method page lists, in reading order. */
export const GLOSSARY = ['acsi', 'loop', 'hardCheck', 'section', 'subject', 'eval', 'check', 'arm', 'trial', 'run', 'fire', 'sweep', 'judge', 'verdict', 'points', 'models', 'trending', 'ablation'];
/* The terms that differ while evals run only when asked for. */
const ON_DEMAND_TERMS = {
  skill: { label: 'Skill', text: 'A page of instructions Claude reads before a certain kind of task. An eval of it runs only when someone asks for one, and the loop keeps, revises or removes it by the results.' },
  trending: { label: 'Trending toward removal', text: 'Recent eval runs score below the eval runs before them, or the target stopped beating the arm without it. Evals run only when asked for, and an eval result removes a target only when its eval was asked for.' }
};
export function useGlossVoice(v, onDemand) {
  you = v === 'you';
  for (const k of Object.keys(TERMS)) delete TERMS[k];
  Object.assign(TERMS, buildTerms(you, onDemand), onDemand ? ON_DEMAND_TERMS : null);
}
useGlossVoice('owner');
