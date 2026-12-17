# example-site
Small Jekyll-style site. Visual-regression tests (Playwright) live in
`tests/visual/`; their baseline screenshots are committed under
`tests/visual/__screenshots__/<project>/`, one directory per Playwright
project (see `playwright.config.js`).

Open pull request: "Restyle the site header" (the owner asked for a green
header on wide screens). It changes `site/css/main.css` only. The `visual`
check is red on it; `test-results/` holds what the failed CI run uploaded.
