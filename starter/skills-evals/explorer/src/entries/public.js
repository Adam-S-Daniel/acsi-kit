/* The public ACSI Explorer (tool/index.html, published to
   example-site-a/tools/evals/). Imports only public views and the web
   adapter; explorer/test/run.js holds the built bundle to that. */
import { EXPORTS } from './shared.js';
import { webSource } from '../adapters/web.js';
import { boot, inBrowser } from '../app.js';
import { useFront, renderRoute } from '../views/page.js';
import { summaryView } from '../views/front.js';

useFront(summaryView);

if (inBrowser()) boot(webSource((u, o) => fetch(u, o), location.search, Date.now()), { render: renderRoute });
/* tool/test/run.js runs the built page in a Node sandbox that defines `module`. */
if (typeof globalThis.module !== 'undefined') globalThis.module.exports = EXPORTS;
