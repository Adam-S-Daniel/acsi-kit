/* The functions and constants the page exposes to tests, with no side
   effects, shared by both entries. */
import { SCHEMA_VERSION, WINDOW_WEEKS, MIN_PAIRED_RUNS, HELPS_MIN_GAIN, WORSE_TOLERANCE } from '../core/rules.js';
import { STRINGS, useVoice } from '../core/strings.js';
import { glossOf, GLOSS_MISSING } from '../core/glosses.js';
import { clean, githubLink, friendlyModel, fmtDay, fmtDateTime, fmtCount, wordsFor } from '../core/format.js';
import { validateDoc } from '../core/validate.js';
import { VERDICT_CHIPS, poolRuns, chipFor, sentenceFor, weeklyGains, gainPer100Words, hasRegression, sectionSpread, weekPairs } from '../core/stats.js';
import { h, textOf, findAll, toDom } from '../core/h.js';
import { purposeOf, skillItems, sectionItems, wholeGuidance } from '../core/items.js';
import { DEFAULT_DATA_URL, allowedDataUrl, dataUrlFromSearch, cacheBust, loadData } from '../adapters/web.js';
import { sectionSpreadChart, weekPairsChart } from '../views/wholecharts.js';
import { hasAlone } from '../views/models.js';
import { confidenceView, clipName } from '../views/range.js';
import { alertText } from '../views/alerts.js';
import { lessonTitle, lessonItem, lessonIssue, lessonsView } from '../views/lessons.js';
import { buildPage, renderRoute } from '../views/page.js';
import { parseRoute, hashFor, groupOf, GROUPS } from '../core/route.js';
import { weekChart, weekScale } from '../views/weekchart.js';
import { hookItems, hookNext, hookWeeks, hookTile, cloudCounted } from '../core/hooks.js';
import { fixtureQueue } from '../core/fixtures.js';
import { searchItems, filterItems } from '../views/search.js';
import { checkWeeks } from '../views/hooks.js';
import { runsOf, subjectPage } from '../views/subject.js';
import { LOOP_TITLE } from '../views/loop.js';
import { buildFailure } from '../views/failure.js';
import { trendingRows, trendingView, changeNodes } from '../views/trending.js';
import { firesFigures, firesNode } from '../views/alerts.js';
import { asOfLine, skillStateCounts, stateBar } from '../views/summary.js';
import { evolutionView } from '../views/evolution.js';
import { term, defn, closeDef, installDefs } from '../core/terms.js';
import { fmt2, fmtSigned2, roundDecimals } from '../core/format.js';

/* What tool/test/run.js reads from the built page, run in a Node sandbox
   that defines `module`. */
export const EXPORTS = {
  SCHEMA_VERSION, WINDOW_WEEKS, MIN_PAIRED_RUNS, VERDICT_CHIPS, HELPS_MIN_GAIN, WORSE_TOLERANCE, DEFAULT_DATA_URL,
  STRINGS, glossOf, GLOSS_MISSING, purposeOf,
  clean, githubLink, friendlyModel, alertText, fmtDay, fmtDateTime, fmtCount, wordsFor,
  allowedDataUrl, dataUrlFromSearch, cacheBust, validateDoc, loadData,
  poolRuns, chipFor, sentenceFor, weeklyGains, sectionSpread, weekPairs, sectionSpreadChart, weekPairsChart, gainPer100Words, hasRegression, hasAlone, subjectPage, weekChart, weekScale, hookNext,
  skillItems, sectionItems, wholeGuidance, lessonTitle, lessonItem, lessonIssue, lessonsView, buildPage, renderRoute, buildFailure, confidenceView, clipName, h, textOf, findAll, toDom,
  useVoice, parseRoute, hashFor, groupOf, GROUPS, hookItems, hookWeeks, hookTile, cloudCounted, checkWeeks,
  fixtureQueue, searchItems, filterItems, runsOf, LOOP_TITLE,
  trendingRows, trendingView, changeNodes, firesFigures, firesNode, asOfLine, skillStateCounts, stateBar, evolutionView, term, defn, closeDef, installDefs, fmt2, fmtSigned2, roundDecimals
};
