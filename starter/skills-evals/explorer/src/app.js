/* Browser start-up, shared by every entry: the top bar, the router, state,
   rendering and the tooltip. Where the document comes from is the adapter's
   business: `source.start` calls `onDoc(doc, url)` with a valid document (as
   often as it changes) or `onFail(result)` with a loadData-shaped failure. */
import { STRINGS } from './core/strings.js';
import { toDom, h } from './core/h.js';
import { parseRoute, hashFor, groupOf, GROUPS } from './core/route.js';
import { renderRoute } from './views/page.js';
import { buildFailure } from './views/failure.js';
import { DEFAULT_DATA_URL } from './adapters/web.js';
import { installDefs } from './core/terms.js';
import { markScrollers, errText } from './views/bits.js';

/* opts: { groups (the top-level groups this build has, in order), home (the
   route an empty address opens), ext (state -> the private overlays, or
   null), rootId, tipId, onRoute(hash) }. */
export function boot(source, opts) {
  const o = opts || {};
  const groups = o.groups || ['summary', 'results', 'changes', 'evolution', 'spend', 'activity', 'method'];
  const root = document.getElementById(o.rootId || 'app');
  const tip = document.getElementById(o.tipId || 'tip');
  const state = { route: parseRoute(location.hash, location.search, groups, o.home), doc: null, url: DEFAULT_DATA_URL,
    notice: null, search: { text: '', registry: '', verdict: '', model: '', stakes: '' } };

  // The top bar is built once, so the search box keeps its focus while the
  // content below it re-renders on every keystroke.
  const top = toDom(h('header', { class: 'topbar' },
    h('div', { class: 'bar' },
      h('a', { class: 'brand', href: hashFor(o.home || 'summary') }, STRINGS.title),
      h('nav', { class: 'groups', 'aria-label': STRINGS.navLabel }, groups.map((g) =>
        h('a', { id: 'tab-' + g, href: hashFor(GROUPS[g][0]), class: 'group' }, STRINGS.groups[g]))),
      h('input', { type: 'search', class: 'search', placeholder: STRINGS.searchPlaceholder, 'aria-label': STRINGS.searchLabel,
        oninput: (e) => { state.search.text = e.currentTarget.value; renderContent(); } }))), document);
  const content = document.createElement('div');
  content.className = 'content';
  while (root.firstChild) {
    // keep the template's loading line until the first render
    content.appendChild(root.firstChild);
  }
  root.appendChild(top);
  root.appendChild(content);
  const searchBox = top.querySelector('input.search');

  function markNav() {
    const g = groupOf(state.route.name);
    top.querySelectorAll('a.group').forEach((a) => {
      if (a.id !== 'tab-' + g) { a.removeAttribute('aria-current'); return; }
      a.setAttribute('aria-current', 'page');
      // On a phone the tabs scroll sideways: bring the current one into view.
      const nav = a.parentNode;
      if (nav.scrollWidth > nav.clientWidth) nav.scrollLeft = a.offsetLeft - nav.offsetLeft - 40;
    });
  }
  // True for the next render only: a new route or the first document, so a
  // view rises in once and never on a keystroke, a sort or a data refresh.
  let entering = true;
  function mount(node) {
    while (content.firstChild) content.removeChild(content.firstChild);
    content.appendChild(toDom(node, document));
    markScrollers(content);
    document.title = STRINGS.title;
  }
  function clearSearch() {
    state.search = { text: '', registry: '', verdict: '', model: '', stakes: '' };
    searchBox.value = '';
    renderContent();
  }
  function renderContent() {
    markNav();
    if (!state.doc) return;
    try {
      const enter = entering;
      const ext = o.ext ? o.ext(state) : null;
      // How many things wait on the owner, on the front page's tab.
      const due = ext && ext.due ? ext.due() : 0;
      const tab = top.querySelector('#tab-needs');
      if (tab) {
        tab.textContent = STRINGS.groups.needs;
        if (due) tab.appendChild(toDom(h('span', { class: 'due', 'aria-label': STRINGS.dueLabel(due) }, String(due)), document));
      }
      entering = false;
      content.classList.toggle('enter', enter);
      mount(renderRoute(state.doc, state.route, { url: state.url, notice: state.notice,
        ext, search: state.search,
        onFilter: (k, v) => { state.search[k] = v; renderContent(); }, onClear: clearSearch }));
    } catch (e) {
      // A drawing error, not a bad file: say so, with the error, and log it.
      try { console.error(e); } catch (x) { /* no console */ }
      mount(buildFailure({ kind: 'render', url: state.url, detail: errText(e) }));
    }
  }
  window.addEventListener('hashchange', () => {
    state.route = parseRoute(location.hash, location.search, groups, o.home);
    state.search = { text: '', registry: '', verdict: '', model: '', stakes: '' };
    searchBox.value = '';
    if (o.onRoute) { try { o.onRoute(location.hash); } catch (e) { /* host without deep links */ } }
    entering = true;
    renderContent();
    try { window.scrollTo(0, 0); } catch (e) { /* no window scroll */ }
  });

  function showTip(target) {
    const text = target && target.getAttribute && target.getAttribute('data-tip');
    if (!text) { tip.hidden = true; return; }
    tip.textContent = text;
    tip.hidden = false;
    const r = target.getBoundingClientRect();
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    const left = Math.min(window.innerWidth - tw - 8, Math.max(8, r.left + r.width / 2 - tw / 2));
    let topPx;
    if (target.getAttribute('data-tip-pos') === 'below') {
      topPx = r.bottom + 8;
      if (topPx + th > window.innerHeight - 8) topPx = r.top - th - 8;
    } else {
      topPx = r.top - th - 8;
      if (topPx < 8) topPx = r.bottom + 8;
    }
    tip.style.left = left + 'px';
    tip.style.top = topPx + 'px';
  }
  root.addEventListener('pointerover', (e) => showTip(e.target.closest ? e.target.closest('[data-tip]') : null));
  root.addEventListener('pointerout', () => { tip.hidden = true; });
  root.addEventListener('focusin', (e) => {
    let kb = true;
    try { kb = e.target.matches(':focus-visible'); } catch (err) { /* old browser */ }
    if (kb) showTip(e.target);
  });
  root.addEventListener('pointerdown', () => { tip.hidden = true; });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { tip.hidden = true; } });
  root.addEventListener('focusout', () => { tip.hidden = true; });
  window.addEventListener('resize', () => markScrollers(content), { passive: true });
  // A fold that opens changes what fits; toggle does not bubble, so listen in the capture phase.
  content.addEventListener('toggle', () => markScrollers(content), true);
  window.addEventListener('scroll', () => { tip.hidden = true; }, { passive: true });

  installDefs(document);
  markNav();
  source.start({
    onDoc(doc, url) {
      state.doc = doc;
      if (url) state.url = url;
      renderContent();
    },
    onFail(result) { mount(buildFailure(result)); }
  });
}

/* True in a browser page, false in Node or the test sandbox. */
export function inBrowser() {
  return typeof window !== 'undefined' && typeof document !== 'undefined' && typeof globalThis.module === 'undefined';
}
