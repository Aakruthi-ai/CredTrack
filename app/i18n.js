/* CredTrack — language support (English, हिन्दी, ಕನ್ನಡ).
   The app writes English. This file translates what is on screen by looking each piece of text up in
   I18N_DICT (i18n_data.js). Sentences with numbers use {1}, {2} placeholders. The original English is kept on
   every text node, so switching language never needs a re-render and form answers are never lost.
   Text typed by the person (names, expense notes) is never in the dictionary, so it is left alone. */
const I18N = (() => {
  const LANGS = [['en', 'EN'], ['hi', 'हिं'], ['kn', 'ಕನ್ನಡ']];
  const LOCALES = { en: { date: 'en-US', time: 'en-GB' }, hi: { date: 'hi-IN', time: 'hi-IN' }, kn: { date: 'kn-IN', time: 'kn-IN' } };
  const ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];
  const SKIP = 'script,style,textarea,code,[data-noi18n]';
  let lang = 'en';
  try { const s = localStorage.getItem('lang'); if (LANGS.some(l => l[0] === s)) lang = s; } catch (e) { /* storage blocked */ }

  const exact = { hi: new Map(), kn: new Map() };
  const pats = { hi: [], kn: [] };
  const esc = s => s.replace(/[.*+?^$()|[\]\\]/g, '\\$&');
  function load() {
    (typeof I18N_DICT !== 'undefined' ? I18N_DICT : []).forEach(([en, hi, kn]) => {
      [['hi', hi], ['kn', kn]].forEach(([l, t]) => {
        if (!t) return;
        if (/\{N?\d\}/.test(en)) {
          const order = [];
          const src = esc(en).replace(/\{(N?)(\d)\}/g, (_, n, d) => { order.push(Number(d)); return n ? '([-+\u20b9\\d.,%]+)' : '(.+?)'; });
          pats[l].push({ re: new RegExp('^' + src + '$'), order, t, len: en.length });
        } else exact[l].set(en, t);
      });
    });
    ['hi', 'kn'].forEach(l => pats[l].sort((a, b) => b.len - a.len));
  }
  load();

  const missed = new Set();
  function tr1(s, l) {                                  // one piece of text, no surrounding spaces
    const hit = exact[l].get(s);
    if (hit !== undefined) return hit;
    for (const p of pats[l]) {
      const m = s.match(p.re);
      if (m) {
        const caps = m.slice(1).map(c => { const h = tr1(c.trim(), l); return h !== null ? h : c; });
        return p.t.replace(/\{N?(\d)\}/g, (_, d) => { const i = p.order.indexOf(Number(d)); return caps[i] !== undefined ? caps[i] : ''; });
      }
    }
    return null;
  }
  function tr(s, l = lang) {
    if (l === 'en' || !s) return s;
    const m = s.match(/^(\s*)([\s\S]*?)(\s*)$/);
    const core = m[2];
    if (!core || !/[A-Za-z]/.test(core)) return s;
    let out = tr1(core, l);
    if (out === null && core.includes('\n')) {          // a letter: one line at a time
      out = core.split('\n').map(line => {
        const lm = line.match(/^(\s*(?:\d+\.\s+|-\s+)?)([\s\S]*?)(\s*)$/);
        if (!lm[2] || !/[A-Za-z]/.test(lm[2])) return line;
        const t = tr1(lm[2], l);
        if (t === null) { missed.add(lm[2]); return line; }
        return lm[1] + t + lm[3];
      }).join('\n');
    } else if (out === null) { missed.add(core); out = core; }
    return m[1] + out + m[3];
  }

  /* ---- walking the page ---- */
  let busy = false;
  function xText(n) {
    if (n.__en === undefined || n.data !== n.__out) n.__en = n.data;        // the app wrote new text
    const out = lang === 'en' ? n.__en : tr(n.__en);
    n.__out = out;
    if (n.data !== out) n.data = out;
  }
  function xAttrs(el) {
    for (const a of ATTRS) {
      if (!el.hasAttribute || !el.hasAttribute(a)) continue;
      const store = el.__enA || (el.__enA = {});
      const cur = el.getAttribute(a);
      if (store[a] === undefined || cur !== store[a].out) store[a] = { en: cur, out: cur };
      const out = lang === 'en' ? store[a].en : tr(store[a].en);
      store[a].out = out;
      if (cur !== out) el.setAttribute(a, out);
    }
  }
  function walk(root) {
    if (!root) return;
    if (root.nodeType === 3) { if (!root.parentElement || !root.parentElement.closest(SKIP)) xText(root); return; }
    if (root.nodeType !== 1 || root.closest(SKIP)) return;
    xAttrs(root);
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    let n;
    while ((n = tw.nextNode())) {
      if (n.nodeType === 3) { if (!n.parentElement.closest(SKIP)) xText(n); }
      else if (!n.closest(SKIP)) xAttrs(n);
    }
  }

  const mo = new MutationObserver(recs => {
    if (busy) return;
    busy = true;
    try {
      for (const r of recs) {
        if (r.type === 'characterData') { if (r.target.data !== r.target.__out) walk(r.target); }
        else r.addedNodes.forEach(walk);
      }
    } finally { busy = false; mo.takeRecords(); }
  });
  function start() {
    document.documentElement.lang = lang;
    mo.observe(document.body, { childList: true, subtree: true, characterData: true });
    if (lang !== 'en') applyAll();
  }
  function applyAll() { busy = true; try { walk(document.body); } finally { busy = false; mo.takeRecords(); } }

  function set(l) {
    if (!LANGS.some(x => x[0] === l) || l === lang) return;
    lang = l;
    try { localStorage.setItem('lang', l); } catch (e) { /* ignore */ }
    document.documentElement.lang = l;
    applyAll();
    $$('.lsw button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.lang === l)));
    // pages that show dates re-render (their data is cheap to fetch); the credit page keeps what you typed
    if (typeof state !== 'undefined' && state.token && state.page !== 'credit' && typeof render === 'function') render();
  }
  document.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('.lsw button');
    if (b) set(b.dataset.lang);
  });

  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
  return { tr, set, get lang() { return lang; }, LANGS, missed,
           locale: kind => (LOCALES[lang] || LOCALES.en)[kind] };
})();

function langSwitch() {
  return `<span class="lsw" role="group" aria-label="Language" data-noi18n>${I18N.LANGS.map(([k, label]) =>
    `<button type="button" data-lang="${k}" aria-pressed="${k === I18N.lang}" title="${k === 'en' ? 'English' : k === 'hi' ? 'हिन्दी' : 'ಕನ್ನಡ'}">${label}</button>`).join('')}</span>`;
}
