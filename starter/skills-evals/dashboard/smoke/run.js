// Open <work dir>/test.html (from mk.py), visit every view the page links to,
// and fail on a page error or any failure panel (a drawing error shows one
// instead of throwing, so page errors alone miss it).
// Usage: node dashboard/smoke/run.js <work dir>   (needs Playwright and Chromium)
const { chromium } = require('playwright');
const work = require('path').resolve(process.argv[2]);
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 390, height: 844 } });
  const errs = [];
  p.on('pageerror', (e) => errs.push(e.message));
  p.on('console', (m) => m.type() === 'error' && errs.push(m.text()));
  await p.goto('file://' + work + '/test.html');
  await p.waitForTimeout(500);
  const routes = await p.$$eval('a[href^="#/"]', (els) => [...new Set(els.map((e) => e.getAttribute('href')))]);
  if (!routes.length) errs.push('no view links found: the smoke test would check nothing');
  for (const r of routes) {
    await p.evaluate((h) => { location.hash = h; }, r);
    await p.waitForTimeout(200);
    for (const t of await p.$$eval('[role="alert"].failure, .failure[role="alert"]', (els) => els.map((e) => e.textContent.trim().slice(0, 200)))) errs.push(r + ': ' + t);
    await p.screenshot({ path: work + '/' + r.replace(/[^a-z0-9]+/gi, '_') + '.png', fullPage: true });
  }
  console.log('views', routes.length, 'errors', JSON.stringify(errs));
  await b.close();
  process.exit(errs.length ? 1 : 0);
})();
