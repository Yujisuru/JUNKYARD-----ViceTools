// JUNKYARD - GPL-3.0-or-later. The pages to look at: the game's own hairstyles, hair colours, beards, brows, lashes, makeup and tattoos, with their
// pictures, hash keys and places. Nothing here can be replaced by a mod yet; the pages say so.
import {LISTS, WORN, lookList, wordsOf, blankOf, camOf, createTaker, followReading} from './lists.js';

const ABOUT = {
  hair: 'The game\'s hair is tens of thousands of single strands, and no tool can write those yet. The hair of an outfit goes on in place of a full-head mask: that is "Hair" under "Head and hair".',
  colours: 'A colour is a set of numbers for the strands. Its hash key is for a save editor.',
  beards: 'Strands, like hair. The hash key is for a save editor.',
  brows: 'Strands, like hair. The hash key is for a save editor.',
  makeup: 'Makeup is baked into the face while the game runs, so a mod can\'t replace it yet. The hash key is for a save editor.',
  tattoos: 'Putting a drawing of your own in its place hasn\'t been tried in the game, so JUNKYARD doesn\'t offer it yet. The hash key is for a save editor.'};
const PAGE = 90;

// view(): the 3D view. busy(text): said on the stage. shows(): what is on the stage changed. plain(): the lead as made, for hair that stands still.
export function createLooks({api, say, S, esc, icon, plural, Who, view, busy, shows, plain}) {
  let named = '';   // the name that is up there already
  const $ = (s, r = document) => r.querySelector(s);
  const L = {cat: 'hair', q: '', chip: '', shown: PAGE, at: null, d: null, lists: new Map(), places: new Map(), stamp: 0, stage: null, asked: 0, following: false};
  const guard = f => async (...a) => { try { return await f(...a); } catch (e) { busy(''); say(e.message, 'bad'); } };
  const letter = () => S.who === 'jason' ? 'J' : 'L', label = id => LISTS.find(c => c[0] === id)[1], here = () => S.tab === 'looks';
  const pic = (kind, id) => `/api/lib/picture?${new URLSearchParams({kind, id})}${L.stamp ? '&t=' + L.stamp : ''}`;
  const items = cat => { if (!L.lists.has(cat)) { const rows = lookList(cat, {d: L.d, st: S.lib, pic}); for (const x of rows) x.t = wordsOf(x); L.lists.set(cat, rows); } return L.lists.get(cat); };
  const mine = cat => items(cat).filter(x => !x.w || x.w.includes(letter()));
  const item = () => L.at && items(L.cat).find(x => x.id === L.at);
  const wearer = x => x.w === 'J' ? 'jason' : x.w === 'L' ? 'lucia' : S.who;
  const taker = createTaker({api, view, state: () => S.lib, wearer, changed(x, end) {
    if (x) fresh(x);
    if (!end) { note(); return; }
    guard(async () => { S.lib = await api('/api/lib'); L.lists.clear(); draw(); })();
    if (end.error) say(`It stopped: ${end.error}`, 'bad'); else say(taker.over(end), 'good');
  }});

  // ---- the side and the page
  function side() {
    $('#looks-nav').innerHTML = LISTS.map(([k, n, i]) => `<button type="button" class="nav" data-look="${k}" aria-current="${here() && L.cat === k}">${icon(i)}<span>${n}</span><small>${L.d && S.lib && (k !== 'makeup' || S.lib.scan) ? mine(k).length.toLocaleString() : ''}</small></button>`).join('');
  }
  const picture = x => x.pics[0] ? `<img loading="lazy" alt="" src="${x.pics[0]}">` : blankOf(x, icon);
  function notice() {                                                           // what would give this page its pictures, or its list
    const st = S.lib, j = st.job, r = st.renders, run = taker.run;
    if (run) return `<div class="note live"><span class="spin"></span><p>${esc(taker.words())}</p><button type="button" class="soft" data-look-do="halt">Stop</button><div class="meter"><i style="inline-size:${Math.max(2, run.n / run.total * 100)}%"></i></div></div>`;
    if (j && !j.done) return `<div class="note live"><span class="spin"></span><p>${esc(j.text)}</p><span></span><div class="meter"><i style="inline-size:${Math.max(3, j.part * 100)}%"></i></div></div>`;
    if (L.cat === 'colours') return '';
    if (!st.six) return `<div class="note">${icon('info')}<p>${L.cat === 'hair' && r.hairstyles ? `${r.hairstyles.toLocaleString()} have a picture and a 3D model from your batch. SixNG, a free tool, adds the others and puts them` : 'These have no pictures yet. SixNG, a free tool, takes them out of your own game and puts them'} on ${Who(S.who)}.</p><button type="button" class="soft" data-do="setup">Add it in Setup</button></div>`;
    if (!st.scan) return `<div class="note">${icon('info')}<p>${j?.error ? esc(j.error) + ' ' : ''}Read them out of your own game once: ${L.cat === 'tattoos' ? 'the drawings, the part of the body and the texture' : 'names, models and places'} of every one the shops sell.</p><button type="button" class="soft" data-look-do="read">Read them</button></div>`;
    if (L.cat === 'hair' && r.can) return r.hairstyles < 30 ? `<div class="note">${icon('camera')}<p>${r.hairstyles ? `${r.hairstyles.toLocaleString()} have a 3D model. ` : ''}"Render hairstyles${S.st.system === 'windows' ? '.bat' : ''}" in the JUNKYARD folder makes a 3D model and a picture of every one the game's people wear. It can take hours, and goes on where it was.</p><button type="button" class="soft" data-look-do="render">Start it</button></div>` : '';
    return taker.offer(mine(L.cat), {app: 'JUNKYARD', who: Who(S.who), icon, act: k => `data-look-do="${k}"`});
  }
  function note() { const n = $('#looks-note'); if (n && here()) n.innerHTML = notice(); }
  function grid(top = false) {
    const el = $('#looks'), q = L.q.toLowerCase().split(/\s+/).filter(Boolean), rows = mine(L.cat).filter(x => q.every(k => x.t.includes(k))), chips = new Map();
    for (const x of rows) chips.set(x.chip, (chips.get(x.chip) || 0) + 1);
    if (L.chip && !chips.has(L.chip)) L.chip = '';
    const list = L.chip ? rows.filter(x => x.chip === L.chip) : rows, was = $('.lib-scroll', el)?.scrollTop || 0, typing = document.activeElement?.id === 'looks-q', at = typing && $('#looks-q').selectionStart;
    el.innerHTML = `<header class="lib-head"><div><h2 aria-label="${label(L.cat)}">${window.WHATSNEW.letters(label(L.cat), named === L.cat)}</h2><p><span class="mark look">${icon('eye')}To look at</span> ${plural(list.length, 'item')} for ${Who(S.who)}</p></div>
        <label class="search">${icon('search')}<input id="looks-q" type="search" value="${esc(L.q)}" placeholder="Name, hash key or model" autocomplete="off" spellcheck="false" aria-label="Search ${label(L.cat).toLowerCase()}"></label>
        ${chips.size > 1 ? `<div class="chips">${[['', rows.length], ...[...chips].sort((a, b) => b[1] - a[1])].map(([c, n]) => `<button type="button" class="chip" data-look-chip="${esc(c)}" aria-pressed="${L.chip === c}">${esc(c || 'All')} <small>${n.toLocaleString()}</small></button>`).join('')}</div>` : ''}<div id="looks-note">${notice()}</div></header>
      <div class="lib-scroll"><div class="lib-grid ${L.cat}">${list.slice(0, L.shown).map((x, i) => `<article class="card2" aria-current="${L.at === x.id}" style="--i:${Math.min(i, 24)}"><button type="button" class="face" data-look-item="${esc(x.id)}"><span class="pic">${picture(x)}</span><b>${esc(x.n)}</b></button><button type="button" class="key" data-copy="${x.h.toUpperCase()}" title="Copy the hash key">${x.h.toUpperCase()}</button><small>${esc(x.style || x.chip)}</small></article>`).join('')}</div>
        ${list.length > L.shown ? `<button type="button" class="soft more" data-look-do="more">Show more of ${list.length.toLocaleString()}</button>` : list.length ? '' : `<p class="none">${L.cat === 'makeup' && !S.lib.scan ? 'Makeup has no list that comes with JUNKYARD: it is read out of your game.' : L.q.trim() ? `Nothing found for "${esc(L.q)}".` : `None of these are for ${Who(S.who)}. Press ${Who(S.who === 'jason' ? 'lucia' : 'jason')} at the top left.`}</p>`}</div>
      <div class="sheet look-sheet" id="look-sheet" hidden></div>`;
    named = L.cat;
    if (!top) $('.lib-scroll', el).scrollTop = was;
    if (typing) { $('#looks-q').focus(); $('#looks-q').setSelectionRange(at, at); }
    sheet();
  }
  const row = (k, v, more = '') => v ? `<div class="keyrow"><dt>${k}</dt><dd><button type="button" class="key" data-copy="${esc(v)}" title="Copy">${esc(v)}${icon('copy', 's')}</button>${more ? `<small>${more}</small>` : ''}</dd></div>` : '';
  function sheet() {
    const x = item(), el = $('#look-sheet'), flat = $('#look-flat');
    flat.hidden = !(here() && x?.kind === 'tattoos' && x.pics[0] && !L.stage);
    flat.innerHTML = flat.hidden ? '' : `<img alt="${esc(x.n)}" src="${x.pics[0]}">`;
    if (!el) return;
    el.hidden = !x;
    if (!x) return;
    const at = L.places.get(x.r?.head || x.m) || x.r?.where || x.p, sell = x.x?.p, worn = L.stage?.id === x.id;
    el.innerHTML = `<div class="big-pic">${picture(x)}</div><header><div style="flex:1"><h3>${esc(x.n)}</h3><p class="sub">${esc([x.chip, x.style].filter(Boolean).join(' · '))}</p></div><button type="button" class="round small" data-look-do="close" aria-label="Close">${icon('x')}</button></header>
      <dl>${row(x.kind === 'tattoos' ? 'Tattoo' : 'Hash key', x.h.toUpperCase(), 'the item in shops and saves')}${row('Model', x.m)}${row('Head', x.r?.head)}${row('Hair asset', x.r?.guid, 'the strands themselves')}${row('Texture', x.x?.t, 'its 64-bit hash')}
        ${row('Where it is', at || sell, sell ? 'texture store in the game\'s folder' : 'archive and place in it')}${at || sell ? '' : `<div class="keyrow"><dt>Where it is</dt><dd>${x.kind === 'tattoos' ? 'in a texture store (.ttpf) under data/ttdb' : 'in packs.rpf'}<small>${S.lib.six ? S.lib.scan ? 'the exact place isn\'t known for this one' : 'press "Read them" for the exact place' : 'SixNG tells the exact place'}</small></dd></div>`}
        ${x.r?.who ? `<div class="keyrow"><dt>Worn by</dt><dd>${esc(x.r.who)}${x.r.wearers > 1 ? `<small>and in ${plural(x.r.wearers - 1, 'more look')}</small>` : ''}</dd></div>` : ''}</dl>
      <div class="act"><p>${ABOUT[L.cat]}</p><div class="put">${worn ? `<button type="button" class="soft" data-look-do="off">${icon('x')}Take it off</button>` : WORN.includes(x.kind) && (S.lib.six || taker.solid(x, S.who)) ? `<button type="button" class="main" data-look-do="on">${icon('user-round')}See it on ${Who(S.who)}</button>` : ''}
        ${taker.solid(x, S.who) ? `<a class="soft" download="${esc((x.m || x.h).replace(/[^\w-]/g, '_'))}.glb" href="/api/lib/model.glb?${new URLSearchParams({kind: x.kind, id: x.h, who: S.who})}">${icon('file-down')}3D model</a>` : ''}${x.pics[0] ? `<a class="soft" download="${esc(x.h)}.webp" href="${x.pics[0]}">${icon('image')}Picture</a>` : ''}</div></div>`;
  }
  function fresh(x) {                                                          // it has a picture now
    for (const rows of L.lists.values()) for (const y of rows) if (y.id === x.id && y.kind === x.kind) { if (S.lib.shots.includes(`${x.kind}-${x.h}`) && !y.pics[0]) y.pics[0] = `${pic(x.kind, x.h)}&n=${Date.now()}`; y.mod = S.lib.models[`${x.kind}-${x.h}`] || ''; }
    const y = here() && items(L.cat).find(q => q.id === x.id && q.kind === x.kind), c = y && $(`#looks [data-look-item="${CSS.escape(x.id)}"] .pic`);
    if (c) c.innerHTML = picture(y);
    if (y && L.at === x.id) sheet();
    note();
  }
  function draw(top = false) {
    side();
    $('#looks').hidden = !here();
    if (!here()) { $('#look-flat').hidden = true; if (L.stage) off(); return; }
    if (!L.d || !S.lib) { $('#looks').innerHTML = '<p class="none"><span class="spin"></span></p>'; load(); return; }
    if (S.lib.job && !S.lib.job.done && !L.following) follow();
    grid(top);
  }
  let loading = null;
  const load = guard(() => loading ??= (async () => {
    try {
      [L.d, S.lib] = await Promise.all([fetch('library.json').then(r => r.json()), S.lib || api('/api/lib')]);
      L.lists.clear();
    } finally { loading = null; }
    draw();
  })());

  // ---- on the stage
  const spot = c => { for (const b of document.querySelectorAll('[data-cam]')) b.setAttribute('aria-pressed', b.dataset.cam === c); view()?.spot(c); };
  function off() { L.asked++; const was = L.stage; L.stage = null; busy(''); shows(); if (was) spot('full'); if (here()) sheet(); }
  const on = guard(async () => {
    const x = item(), my = ++L.asked, late = () => my !== L.asked, v = view();
    if (!x || !v) return;
    const who = S.who;
    try {
      if (x.r) {                                                                // the batch made its 3D model: it goes on the lead, over the outfit
        busy(`Putting it on ${Who(who)}`);
        await plain();
        await v.put('look|hair', await api('/api/lib/model.glb?' + new URLSearchParams({kind: 'hair', id: x.h})));
        if (late()) return;
        L.stage = {id: x.id, n: x.n, lead: true, keys: new Set(['look|hair'])};
      } else {
        const kept = taker.solid(x, who);                                       // made before: no need to ask the game again
        busy(`Putting it on ${Who(who)}${kept ? '' : ' (some seconds)'}`);
        if (kept) {
          await v.real('look|one', await api('/api/lib/model.glb?' + new URLSearchParams({kind: x.kind, id: x.h, who})), () => false);
          if (late()) return;
          L.stage = {id: x.id, n: x.n, lead: false, keys: new Set(['look|one'])};
        } else {
          const r = await api('/api/lib/on', {kind: x.kind, code: x.h, who});
          if (late()) return;
          const [one, hair] = await Promise.all([api('/api/person.glb?key=' + r.key), r.hair ? api('/api/person.glb?hair=1&key=' + r.key) : null]);
          if (late()) return;
          await v.real('look|one', one, () => false);
          if (hair) await v.real('look|hair', hair, () => false);
          if (late()) return;
          L.stage = {id: x.id, n: x.n, lead: false, keys: new Set(hair ? ['look|one', 'look|hair'] : ['look|one'])};
          shows();
          await taker.portrait(x, r, who, true);
          fresh(x);
        }
      }
      if (late()) return;
      shows();
      sheet();
      spot(camOf(x));
    } finally { if (!late()) busy(''); }
  });
  const places = guard(async x => {
    const n = [x.r?.head, x.m].filter(m => m && !L.places.has(m));
    if (!n.length) return;
    const r = await api('/api/lib/where', {names: n});
    for (const m of n) L.places.set(m, r[m] || '');
    if (L.at === x.id) sheet();
  });
  const follow = guard(async () => {
    L.following = true;
    try { S.lib = await followReading(api, st => { S.lib = st; note(); }); } finally { L.following = false; }
    L.lists.clear();
    L.stamp = Date.now();
    draw();
    if (S.lib.job?.error) say(S.lib.job.error, 'bad'); else say('Your game\'s hair, makeup and tattoos are listed.', 'good');
  });
  const DO = {
    more: () => { L.shown += 150; grid(); },
    close: () => { L.at = null; if (L.stage) off(); grid(); },
    off, on,
    read: guard(async () => { await api('/api/lib/read', {}); await follow(); }),
    render: guard(async () => { await api('/api/lib/render', {what: 'hairstyles'}); say('It runs in a window of its own.', 'good'); }),
    take: () => taker.start(label(L.cat), mine(L.cat)),
    solid: () => taker.start(label(L.cat), mine(L.cat), true),
    halt: () => { taker.stop(); }};
  let late = 0;
  return {
    draw, side, load,
    refresh() { L.lists.clear(); if (here()) draw(); },                         // S.lib is new
    on: () => here() && L.stage,                                                // what the stage shows of these pages: {keys, lead: whether the plain lead wears it}
    keys: () => L.stage ? [...L.stage.keys] : [],
    forget() { L.asked++; L.stage = null; L.at = null; L.shown = PAGE; },       // another lead stands on the stage
    click(b, d) {
      if (d.look) { L.cat = d.look; L.q = L.chip = ''; L.at = null; L.shown = PAGE; if (L.stage) off(); if (here()) draw(true); else return 'open'; return true; }
      if ('lookChip' in d) { L.chip = d.lookChip; L.shown = PAGE; grid(true); return true; }
      if (d.lookItem) { const same = L.at === d.lookItem; if (L.stage) off(); L.at = same ? null : d.lookItem; for (const a of document.querySelectorAll('#looks .card2')) a.setAttribute('aria-current', $('.face', a).dataset.lookItem === L.at); sheet(); const x = item(); if (x) { b.closest('.card2').scrollIntoView({block: 'nearest'}); places(x); if (taker.solid(x, S.who)) on(); } return true; }
      if (d.lookDo) { DO[d.lookDo](); return true; }
      return false;
    },
    input(t) { if (t.id !== 'looks-q') return false; clearTimeout(late); late = setTimeout(() => { L.q = $('#looks-q').value; L.shown = PAGE; grid(true); }, 140); return true; },
    escape() { if (!here() || !L.at) return false; DO.close(); return true; }};
}
