// ViceTools - GPL-3.0-or-later. The library: everything of the game that a mod can be about, with its picture, its hash keys and where it lies,
// and the page that says what works. Names and hash keys are Save Garage's tables (NotHGM); every picture comes out of the player's own game.
import {createViewer} from './viewer.js';

const CATS = [
  ['Wear', [['clothes', 'Clothes', 'shirt'], ['shoes', 'Shoes and socks', 'footprints'], ['accessories', 'Accessories', 'gem'], ['under', 'Underwear and swim', 'waves']]],
  ['Head', [['hair', 'Hairstyles', 'scissors'], ['colours', 'Hair colours', 'palette'], ['beards', 'Beards', 'user'], ['brows', 'Brows and lashes', 'eye'], ['makeup', 'Makeup', 'drama']]],
  ['Skin', [['tattoos', 'Tattoos', 'pen-tool']]],
  ['People', [['story', 'Story characters', 'crown'], ['npc', 'NPCs and peds', 'users']]]];
const SLOTS = {shoes: ['Shoes', 'Socks'], under: ['Bra or bikini top', 'Underwear', 'Swimsuit'],
  accessories: ['Hat', 'Helmet', 'Headphones', 'Mask', 'Glasses', 'Watch', 'Bracelet', 'Rings', 'Necklace', 'Earrings', 'Neckwear', 'Gloves', 'Belts and straps', 'Bag', 'Body armour', 'Costume pieces']};
const yes = ['yes', 'Works', 'circle-check'], half = ['half', 'Partly', 'triangle-alert'], look = ['look', 'To look at', 'eye'];
const MARK = {
  clothes: [...yes, 'You can put your own model and picture in its place. Everyone in the game who wears it gets yours too.'],
  shoes: [...yes, 'Your own model takes its place. High heels: the foot keeps the pose of the shoe you replace, so pick one with a heel like yours.'],
  accessories: [...yes, 'Your own model takes its place. Watches, rings and glasses stay stiff; long chains and straps don\'t swing.'],
  under: [...yes, 'Works like other clothes. It is thin, so leave a few millimetres to the skin.'],
  hair: [...half, 'The game\'s hair is tens of thousands of single strands, and no tool can write those yet. A hair model of yours is worn in place of a full-head mask instead: it turns with the head, but doesn\'t swing.'],
  colours: [...look, 'A colour is a set of numbers for the strands. Use its hash key in a save editor; a new colour can\'t be made here yet.'],
  beards: [...look, 'Strands, like hair. Use the hash key in a save editor.'],
  brows: [...look, 'Strands, like hair. Use the hash key in a save editor.'],
  makeup: [...look, 'Makeup is baked into the face while the game runs. You can see it on Lucia or Jason and copy its hash key, but not replace it yet.'],
  tattoos: [...look, 'You can see the drawing, find its texture and copy its hash keys. Putting your own drawing in its place hasn\'t been tried in the game, so ViceTools doesn\'t offer it yet.'],
  story: [...half, 'What they wear can be replaced: dress them under Characters in JUNKYARD. Their face, body and voice stay the game\'s.'],
  npc: [...half, 'What they wear can be replaced, and then everyone in that garment changes. Their face and body stay the game\'s.']};
const joaat = s => { let h = 0; for (const c of new TextEncoder().encode(s.toLowerCase())) { h = (h + c) >>> 0; h = (h + (h << 10)) >>> 0; h = (h ^ (h >>> 6)) >>> 0; } h = (h + (h << 3)) >>> 0; h = (h ^ (h >>> 11)) >>> 0; return ((h + (h << 15)) >>> 0).toString(16).padStart(8, '0'); };
const modelHash = m => /^0x[0-9a-f]{8}$/.test(m) ? m.slice(2) : joaat(m);

export function createLibrary({api, say, S, esc, icon, plural, shape, Who, everyone, work}) {
  const $ = (s, r = document) => r.querySelector(s), L = {cat: 'clothes', who: 'L', chip: '', q: '', shown: 90, at: null, d: null, st: null, sets: new Map(), hue: 0, view: null, asked: 0, places: new Map(), body: ''};
  const guard = f => async (...a) => { try { return await f(...a); } catch (e) { say(e.message, 'bad'); busy(''); } };
  const busy = t => { $('#lib-busy').hidden = !t; $('#lib-busy-x').textContent = t; };
  const pic = (kind, id, view = '') => `/api/lib/picture?${new URLSearchParams({kind, id, ...(view ? {view} : {})})}${L.stamp ? '&t=' + L.stamp : ''}`;
  const label = id => CATS.flatMap(c => c[1]).find(c => c[0] === id)[1];

  // ---- the lists
  function items(cat) {
    if (L.sets.has(cat)) return L.sets.get(cat);
    const st = L.st, d = L.d, shots = new Set(st.shots), scan = st.scan || {};
    let out = [];
    if (['clothes', 'shoes', 'accessories', 'under'].includes(cat)) {
      const other = Object.values(SLOTS).flat(), have = new Set(st.clothes);
      out = S.W.garments.filter(g => { const s = S.W.slots[g.s]; return cat === 'clothes' ? !other.includes(s) : SLOTS[cat].includes(s); })
        .map(g => ({id: g.k, n: g.n, w: g.w, g, kind: 'clothes', h: g.c[0][0], m: g.m, chip: S.W.slots[g.s], hs: g.c.map(c => c[0]), draw: shape(g.d), c: g.c[0][2], pics: g.c.map(c => have.has(c[0]) ? pic('clothes', c[0]) : '')}));
    } else if (cat === 'story' || cat === 'npc') {
      out = S.cast.filter(p => p.m && (p.k === 'people') === (cat === 'npc')).map(p => { const r = st.people[p.m]; return {id: p.i, n: p.n, w: p.w, p, kind: 'people', h: modelHash(p.m), m: p.m, chip: p.k === 'monster' ? 'Creatures' : cat === 'story' ? 'People' : p.w === 'L' ? 'Women' : 'Men', r, pics: [r ? pic('people', p.m) : '']}; });
    } else if (cat === 'tattoos') {
      const seen = new Map((scan.tattoos || []).map(t => [t.h, t])), Z = {Head: 'Head and neck', Upper: 'Upper body and arms', Lower: 'Legs'};
      out = d.tattoos.map(t => { const x = seen.get(t.h); seen.delete(t.h); return {...t, x, chip: x?.z ? Z[x.z] || x.z : t.z || 'Place not known', style: d.styles[t.y]}; }).concat([...seen.values()].map(x => ({h: x.h, n: x.n || 'Tattoo ' + x.h, w: x.w, x, chip: Z[x.z] || 'Place not known'})))
        .map(t => ({...t, g: null, id: t.h, kind: 'tattoos', pics: [shots.has('tattoos-' + t.h) ? pic('tattoos', t.h) : '']}));
    } else {
      const own = {hair: d.hair, colours: [...d.colours, ...d.beard_colours.map(c => ({...c, beard: true}))], beards: d.beards, brows: [...d.brows.map(r => ({...r, t: 'Brows'})), ...d.lashes.map(r => ({...r, t: 'Lashes'}))], makeup: []}[cat];
      const more = cat === 'brows' ? [...(scan.brows || []).map(r => ({...r, t: 'Brows'})), ...(scan.lashes || []).map(r => ({...r, t: 'Lashes'}))] : scan[cat] || [], by = new Map(own.map(r => [r.h, {...r}]));
      for (const x of more) by.set(x.h, {k: 'sold', ...x, ...(by.get(x.h) || {}), m: x.m || by.get(x.h)?.m, p: x.p});
      if (cat === 'hair') for (const [h, r] of Object.entries(st.hair)) by.set(h, {h, n: r.n, w: '', k: 'npc', ...(by.get(h) || {}), m: r.m || by.get(h)?.m, r});
      const K = {barber: 'At the barber', sold: 'At the barber', story: 'From the story', npc: 'Worn by NPCs', game: 'In the files'};
      out = [...by.values()].map(r => { const kind = cat === 'brows' ? r.t.toLowerCase() : cat; return {...r, id: r.h, kind, chip: r.t || (r.beard ? 'For beards' : K[r.k] || r.c && typeof r.c === 'string' && r.c || ''), pics: [cat === 'hair' && r.r || shots.has(`${kind}-${r.h}`) ? pic(kind, r.h) : ''], sw: cat === 'colours' ? r.c : null}; });
    }
    for (const x of out) x.t = ` ${x.n} ${x.h} ${x.m || ''} ${x.g ? x.hs.join(' ') + ' ' + x.g.c.map(c => c[1]).join(' ') : ''} ${x.o || ''} ${x.r?.who || ''} ${x.x?.t || ''} ${x.style || ''}`.toLowerCase();
    L.sets.set(cat, out);
    return out;
  }
  const found = () => { const q = L.q.toLowerCase().split(/\s+/).filter(Boolean); return items(L.cat).filter(x => (!L.who || !x.w || x.w.includes(L.who)) && q.every(k => x.t.includes(k))); };

  // ---- drawing
  function side() {
    $('#lib-side').innerHTML = CATS.map(([h, rows]) => `<section class="sec"><h2 class="sec-h"><span>${h}</span></h2><div class="sec-b">${rows.map(([k, n, i]) => `<button type="button" class="nav" data-cat="${k}" aria-current="${L.cat === k}">${icon(i)}<span>${n}</span><small>${k === 'makeup' && !L.st.scan ? '' : items(k).length.toLocaleString()}</small></button>`).join('')}</div></section>`).join('')
      + `<div class="side-foot"><button type="button" class="nav" data-mode="learn">${icon('graduation-cap')}<span>What works, step by step</span></button>${foot()}</div>`;
  }
  const foot = () => `<button type="button" class="nav discord" data-link="https://discord.gg/FtReAqN5Nh">${icon('messages-square')}<span>Join the Discord</span>${icon('external-link', 's')}</button><button type="button" class="nav" data-link="https://github.com/Yujisuru/JUNKYARD-----ViceTools/issues">${icon('github')}<span>Problems and help</span>${icon('external-link', 's')}</button>`;
  const initials = n => esc(n.replace(/[^\p{L} ]/gu, '').split(' ').filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase() || '?');
  const blank = x => x.sw ? `<i class="dab" style="--a:${x.sw[0] || '#6b687b'};--b:${x.sw[1] || x.sw[0] || '#6b687b'}"></i>` : x.draw ? `<span style="display:contents${x.c ? ';--c:' + x.c : ''}">${x.draw}</span>` : x.kind === 'people' ? `<span class="avatar big">${initials(x.n)}</span>` : icon({hair: 'scissors', beards: 'user', brows: 'eye', lashes: 'eye', makeup: 'drama', tattoos: 'pen-tool'}[x.kind], 'faint');
  const picture = (x, i = 0) => x.pics[i] ? `<img loading="lazy" alt="" src="${x.pics[i]}">` : blank(x);
  function grid(keep) {
    const rows = found(), chips = new Map();
    for (const x of rows) chips.set(x.chip, (chips.get(x.chip) || 0) + 1);
    if (L.chip && !chips.has(L.chip)) L.chip = '';
    const list = L.chip ? rows.filter(x => x.chip === L.chip) : rows, mark = MARK[L.cat], el = $('#lib-mid'), top = keep ? $('.lib-grid', el)?.parentElement.scrollTop || 0 : 0, focus = document.activeElement?.id === 'lq', at = focus && $('#lq').selectionStart;
    el.innerHTML = `<header class="lib-head"><div><h2>${label(L.cat)}</h2><p><span class="mark ${mark[0]}">${icon(mark[2])}${mark[1]}</span> ${plural(list.length, 'item')}${L.who ? ` for ${L.who === 'L' ? 'Lucia' : 'Jason'}${L.cat === 'npc' || L.cat === 'story' ? '\'s body' : ''}` : ''}</p></div>
        <label class="search">${icon('search')}<input id="lq" type="search" value="${esc(L.q)}" placeholder="Name, hash key or model" autocomplete="off" spellcheck="false" aria-label="Search ${label(L.cat).toLowerCase()}"></label>
        <div class="chips">${[['', 'Everyone'], ['L', 'Lucia'], ['J', 'Jason']].map(([k, n]) => `<button type="button" class="chip" data-for="${k}" aria-pressed="${L.who === k}">${n}</button>`).join('')}${chips.size > 1 ? '<i class="rule"></i>' + [['', rows.length], ...[...chips].sort((a, b) => b[1] - a[1])].map(([c, n]) => `<button type="button" class="chip" data-chip="${esc(c)}" aria-pressed="${L.chip === c}">${esc(c || 'All')} <small>${n.toLocaleString()}</small></button>`).join('') : ''}</div>${notice()}</header>
      <div class="lib-scroll"><div class="lib-grid ${L.cat}">${list.slice(0, L.shown).map((x, i) => `<article class="card2" aria-current="${L.at === x.id}" style="--i:${Math.min(i, 24)}"><button type="button" class="face" data-item="${esc(x.id)}"><span class="pic">${picture(x)}</span><b>${esc(x.n)}</b></button><button type="button" class="key" data-copy="${x.h}" title="Copy the hash key">${x.h.toUpperCase()}</button><small>${esc(x.g ? `${x.chip}${x.g.c.length > 1 ? `, ${x.g.c.length} colours` : ''}` : x.kind === 'people' ? x.m : x.style || x.chip)}</small></article>`).join('')}</div>
        ${list.length > L.shown ? `<button type="button" class="soft more" data-lib="more">Show more of ${list.length.toLocaleString()}</button>` : list.length ? '' : `<p class="none">${L.cat === 'makeup' && !L.st.scan ? 'Makeup has no list of its own here: ViceTools reads it out of your game.' : 'Nothing fits that.'}</p>`}</div>`;
    if (keep) $('.lib-scroll', el).scrollTop = top;
    if (focus) { $('#lq').focus(); $('#lq').setSelectionRange(at, at); }
  }
  function notice() {                                                           // what would give this list its pictures
    const st = L.st, r = st.renders, j = st.job;
    if (j && !j.done) return `<div class="note live"><span class="spin"></span><p>${esc(j.text)}</p><div class="meter"><i style="inline-size:${Math.max(3, j.part * 100)}%"></i></div></div>`;
    if (['hair', 'beards', 'brows', 'makeup', 'tattoos'].includes(L.cat) && !st.scan) return `<div class="note">${icon('info')}<p>${j?.error ? esc(j.error) + ' ' : ''}${st.six ? `Read them out of your own game: ${L.cat === 'tattoos' ? 'the drawings, the part of the body and the texture' : 'names, models and places'} of every one the shops sell.` : 'With SixNG set up in JUNKYARD, ViceTools reads these out of your own game, with pictures.'}</p>${st.six ? '<button type="button" class="soft" data-lib="read">Read them</button>' : ''}</div>`;
    const what = L.cat === 'hair' ? 'hairstyles' : L.cat === 'story' || L.cat === 'npc' ? 'characters' : '';
    if (what && r[what] < (what === 'hairstyles' ? 30 : 200)) return `<div class="note">${icon('camera')}<p>${r[what] ? `${r[what].toLocaleString()} have a picture. ` : ''}"Render ${what}${S.st.system === 'windows' ? '.bat' : ''}" in the JUNKYARD folder makes a 3D model and a picture of every ${what === 'hairstyles' ? 'hairstyle' : 'character'} out of your own game. It can take hours, and goes on where it was.</p>${r.can ? `<button type="button" class="soft" data-lib="render" data-what="${what}">Start it</button>` : ''}</div>`;
    return '';
  }
  const row = (k, v, note = '') => v ? `<div class="keyrow"><dt>${k}</dt><dd><button type="button" class="key" data-copy="${esc(v)}" title="Copy">${esc(v)}${icon('copy', 's')}</button>${note ? `<small>${note}</small>` : ''}</dd></div>` : '';
  function detail() {
    const x = items(L.cat).find(y => y.id === L.at), el = $('#lib-about'), mark = MARK[L.cat];
    $('#lib-flat').hidden = !(x?.kind === 'tattoos' && x.pics[0]);
    $('#lib-flat').innerHTML = x?.kind === 'tattoos' && x.pics[0] ? `<img alt="${esc(x.n)}" src="${x.pics[0]}">` : '';
    if (!x) { el.innerHTML = `<p class="none">Pick something to see it in 3D, with its hash keys and where it is in the game's files.</p>`; return; }
    const at = L.places.get(x.r?.head || x.m) || x.r?.where || x.p, h = x.g ? x.g.c[L.hue][0] : x.h, sell = x.x?.p;
    const worn = x.g ? S.cast.filter(p => p.m && p.c.includes(h)).slice(0, 6) : [];
    el.innerHTML = `<header><h2>${esc(x.n)}</h2><span class="mark ${mark[0]}">${icon(mark[2])}${mark[1]}</span></header>
      ${x.g && x.g.c.length > 1 ? `<div class="cols">${x.g.c.map((c, i) => `<button type="button" data-hue="${i}" aria-pressed="${i === L.hue}" title="${esc(c[1])}"><i style="--c:${c[2] || '#6b687b'}"></i>${esc(c[1] || 'Colour ' + (i + 1))}</button>`).join('')}</div>` : ''}
      <dl>${row(x.kind === 'people' ? 'Hash of the model' : x.kind === 'tattoos' ? 'Hash of the tattoo' : 'Hash key', (x.kind === 'people' ? '0x' : '') + h.toUpperCase(), {clothes: 'of this colour. It names the item in shops, saves and mods', people: 'the model\'s name through the game\'s hash (joaat)', tattoos: 'the item in the parlour and in saves'}[x.kind] || 'the item in shops and saves')}
        ${row('Model', x.m, x.g ? 'one model, whatever its colour: a swap changes all of them' : '')}${x.g && x.m ? row('Hash of the model\'s name', '0x' + joaat(x.m).toUpperCase()) : ''}${row('Head', x.r?.head)}${row('Hair asset', x.r?.guid, 'the strands themselves')}${row('Texture', x.x?.t, 'its 64-bit hash')}
        ${row('Where it is', at || sell, sell ? 'texture store in the game\'s folder' : at?.includes('@') ? 'archive and place in it' : at ? 'archive and file' : '')}${at || sell ? '' : `<div class="keyrow"><dt>Where it is</dt><dd>${x.kind === 'tattoos' ? 'in a texture store (.ttpf) under data/ttdb' : 'in packs.rpf'}<small>${L.st.six ? 'the exact place isn\'t known for this one' : 'connect your game in JUNKYARD, with SixNG, for the exact place'}</small></dd></div>`}
        ${x.o || x.r?.who ? `<div class="keyrow"><dt>Worn by</dt><dd>${esc(x.o || x.r.who)}${x.r?.wearers > 1 ? `<small>and in ${plural(x.r.wearers - 1, 'more look')}</small>` : ''}</dd></div>` : ''}${worn.length ? `<div class="keyrow"><dt>Worn by</dt><dd>${worn.map(p => esc(p.n)).join(', ')}</dd></div>` : ''}</dl>
      <p class="hint">${mark[3]}</p>
      <div class="btns">${x.g ? `<button type="button" class="main" data-lib="make">${icon('hammer')}Make a mod from it</button>` : ''}${x.kind === 'hair' ? `<button type="button" class="main" data-lib="bring">${icon('file-up')}Bring in a hair model</button>` : ''}${x.kind === 'people' ? `<button type="button" class="main" data-lib="stage">${icon('person-standing')}Try my piece on ${esc(x.n.split(' ')[0])}</button>` : ''}
        ${['hair', 'beards', 'brows', 'lashes', 'makeup', 'tattoos'].includes(x.kind) && L.st.six ? `<button type="button" class="soft" data-lib="on">${icon('user-round')}See it on ${wearer(x) === 'jason' ? 'Jason' : 'Lucia'}</button>` : ''}
        ${x.r ? `<a class="soft" download="${esc((x.m || x.h).replace(/[^\w-]/g, '_'))}.glb" href="/api/lib/model.glb?${new URLSearchParams({kind: x.kind, id: x.kind === 'people' ? x.m : x.h})}">${icon('file-down')}3D model</a>` : ''}${x.pics[x.g ? L.hue : 0] ? `<a class="soft" download="${esc(h)}.webp" href="${x.pics[x.g ? L.hue : 0]}">${icon('image')}Picture</a>` : ''}</div>`;
  }
  const wearer = x => x.w === 'J' || !x.w && L.who === 'J' ? 'jason' : 'lucia';

  // ---- in 3D
  async function body(who) {
    if (!L.view || L.body === who) return;
    await L.view.body(await api('/api/body.glb?' + new URLSearchParams({who})), who);
    L.body = who;
  }
  const clear = () => { L.view?.keep(new Set()); };
  const spot = n => { for (const b of document.querySelectorAll('#lib [data-cam]')) b.setAttribute('aria-pressed', b.dataset.cam === n); L.view?.spot(n); };
  const cam = x => ({hair: 'face', beards: 'face', brows: 'face', lashes: 'face', makeup: 'face'}[x.kind] || (x.kind === 'tattoos' ? {'Legs': 'legs', 'Head and neck': 'face', 'Left leg': 'legs', 'Right leg': 'legs'}[x.chip] || 'top' : 'full'));
  const show = guard(async (x, on = false) => {
    const my = ++L.asked, mine = () => my === L.asked;
    if (!L.view) return;
    clear();
    const st = L.st;
    try {
      if (x.kind === 'people') {
        L.view.lead(false);
        if (x.r) { const d = await api('/api/lib/model.glb?' + new URLSearchParams({kind: 'people', id: x.m})); if (!mine()) return; await L.view.real('one', d, () => false); }
        else if (st.six) {
          busy(`Taking ${x.n} from your game`);
          const r = await api('/api/person/real', {id: x.id, codes: [], files: {}});
          if (!mine() || r.none || r.busy) return;
          await person(r, mine);
        } else { L.view.lead(true); await body(wearer(x)); }
        if (mine()) spot('full');
        return;
      }
      if (x.g) {
        L.view.lead(true);
        await body(wearer(x));
        const c = x.g.c[L.hue], first = !x.pics[L.hue];
        let d = null;
        if (st.six) {
          busy('Taking it from your game');
          const r = await api('/api/real/take', {code: c[0]});
          if (!mine()) return;
          if (r.made) d = await api('/api/real.glb?c=' + c[0]);
        }
        if (!d && S.st.game.ready) {
          const r = await api('/api/garments', {want: [{g: x.g.k, items: x.g.c.map(y => y[0]), m: x.g.m || ''}]}), key = r.made?.[x.g.k];
          if (!mine()) return;
          if (key) d = await api('/api/garment.glb?' + new URLSearchParams({key, c: c[2] || ''}));
        }
        if (!d || !mine()) return;
        await L.view.put('one', d);
        L.view.focus('one', false);
        if (first && st.six) {
          const p = await L.view.photograph(d, true);
          if (p) { await api('/api/real/keep', {code: c[0], data: p}); L.st.clothes.push(c[0]); x.pics[L.hue] = pic('clothes', c[0]); fresh(x); }
        }
        return;
      }
      if (x.kind === 'hair' && x.r && !on) {
        L.view.lead(true);
        await body(wearer(x));
        const d = await api('/api/lib/model.glb?' + new URLSearchParams({kind: 'hair', id: x.h}));
        if (!mine()) return;
        await L.view.put('one', d);
        spot('face');
        return;
      }
      L.view.lead(true);
      await body(wearer(x));
      if (mine()) spot(cam(x));
      if (!on || !st.six || x.sw) return;
      busy(`Putting it on ${Who(wearer(x))} (some seconds)`);
      const r = await api('/api/lib/on', {kind: x.kind, code: x.h, who: wearer(x)});
      if (!mine()) return;
      L.view.lead(false);
      await person(r, mine);
      spot(cam(x));
      $('#lib-flat').hidden = true;
      if (!x.pics[0]) {
        await new Promise(ok => setTimeout(ok, 1100));
        if (!mine()) return;
        await api('/api/lib/keep', {kind: x.kind, id: x.h, picture: L.view.stage(384, 384)});
        L.st.shots.push(`${x.kind}-${x.h}`);
        x.pics[0] = pic(x.kind, x.h);
        fresh(x);
      }
    } finally { if (mine()) busy(''); }
  });
  async function person(r, mine) {
    const [one, hair] = await Promise.all([api('/api/person.glb?key=' + r.key), r.hair ? api('/api/person.glb?hair=1&key=' + r.key) : null]);
    if (!mine()) return;
    await L.view.real('one', one, () => false);
    if (hair) await L.view.real('hair', hair, () => false);
  }
  function fresh(x) { const c = document.querySelector(`#lib [data-item="${CSS.escape(x.id)}"] .pic`); if (c && !x.g) c.innerHTML = picture(x); else if (c && L.hue === 0) c.innerHTML = picture(x); if (L.at === x.id) detail(); }
  const places = guard(async x => {
    const n = [x.r?.head, x.m].filter(m => m && !L.places.has(m));
    if (!n.length) return;
    const r = await api('/api/lib/where', {names: n});
    for (const m of n) L.places.set(m, r[m] || '');
    if (L.at === x.id) detail();
  });
  function pick(id) {
    const x = items(L.cat).find(y => y.id === id);
    if (!x) return;
    L.at = id;
    L.hue = 0;
    for (const a of document.querySelectorAll('#lib .card2')) a.setAttribute('aria-current', $('.face', a).dataset.item === id);
    detail();
    places(x);
    show(x);
  }

  // ---- what works
  function learn() {
    const g = S.W.garments.find(x => x.m === 'tshirtcrewneck_fr1_001') || S.W.garments.find(x => x.w === 'L' && x.m), t = L.d.tattoos.find(y => y.n === 'Rose') || L.d.tattoos[0], b = L.d.hair.find(y => y.m && y.k === 'story') || L.d.hair[0], m = S.cast.find(p => p.m === 'cs_mandy');
    const ex = (kind, n, keys, at) => `<li><b>${kind}</b><span>${esc(n)}</span>${keys.map(([k, v]) => `<button type="button" class="key" data-copy="${esc(v)}" title="Copy">${esc(v)}</button><small>${k}</small>`).join('')}<em>${at}</em></li>`;
    $('#learn').innerHTML = `<div class="learn-in"><header><h2>What works, and what doesn't</h2><p>ViceTools makes mods that put your own model or picture in the place of something the game has. That decides what is possible.</p></header>
      <section class="works">${[['yes', 'Works', ['Tops, jackets, dresses, trousers, skirts, shoes, hats, masks, glasses, jewellery, bags', 'Your own model, picture, relief and colours, in layers', 'VRChat, Sims 4, Cyberpunk 2077 and Blender clothes, fitted to Lucia or Jason', 'Choices in one mod: colours, prints, parts to leave out', 'Clothes of a character: they, and everyone in the same garment, wear yours']],
        ['half', 'Works with a limit', ['Hair: worn in place of a full-head mask. It turns with the head, and doesn\'t swing', 'Skirts and coats: they go with the legs, but don\'t flutter', 'See-through cloth: small holes work, glass and lace come out solid', 'Heels: the foot keeps the pose of the shoe you replace', 'Shine: that of the garment you replace']],
        ['no', 'Doesn\'t work yet', ['New hair strands, beards, brows and lashes', 'Makeup and tattoos of your own', 'Faces, bodies, voices and animations of characters', 'Something new beside what the game has: a mod always takes the place of something', 'PS5 and Xbox: a console can\'t load mods']]]
        .map(([k, h, rows]) => `<div class="${k}"><h3>${icon({yes: 'circle-check', half: 'triangle-alert', no: 'circle-x'}[k])}${h}</h3><ul>${rows.map(r => `<li>${r}</li>`).join('')}</ul></div>`).join('')}</section>
      <section><h3>Your first mod, in six steps</h3><ol class="six">${[['Pick something', 'In the library, open a garment that is close to what you want, and press "Make a mod from it". Or press "Create" in the workshop, or drop a model in.', 'library'], ['Shape it', 'Pull, push, smooth and cut with the tools on the left of the stage. "Out of the skin" moves what lies in the body out of it.', 'hammer'], ['Paint it', 'Under Picture: a fabric, the brush, a stamp, or your own image. "Work in layers" keeps them apart, and "Find its colours" lets you change one colour of a print.', 'brush'], ['Say what it replaces', 'Under Wear: pick the garment of the game that gives its place. A close one in cut works best.', 'arrow-right-left'], ['See it move', 'Choose a pose above the stage. If a sleeve or a leg cuts in, press "Take it from the skin" under Model.', 'person-standing'], ['Send it', '"Check my mod" says what would go wrong, and fixes most of it. Then "Send to JUNKYARD", press Install there and start the game the way you always do.', 'send']].map(([h, p, i], n) => `<li style="--i:${n}"><i>${n + 1}</i><div><b>${icon(i)}${h}</b><p>${p}</p></div></li>`).join('')}</ol></section>
      <section><h3>Hash keys and places, with examples</h3><p>The game knows everything by a number, not by its name. That number is the hash key: eight characters such as 7ADE64B9. Mods, save editors and mod menus ask for it. A click copies it.</p><ul class="examples">
        ${ex('Clothes', `${g.n}, ${g.c[0][1] || 'first colour'}`, [['item', g.c[0][0].toUpperCase()], ['model', g.m]], 'packs.rpf')}${ex('Hair', b.n, [['item', b.h.toUpperCase()], ['model', b.m || '']].filter(k => k[1]), 'packs.rpf')}${ex('Tattoo', t.n, [['tattoo', t.h.toUpperCase()]], 'texture store under data/ttdb')}${m ? ex('Character', m.n, [['model', m.m], ['hash', '0x' + modelHash(m.m).toUpperCase()]], 'packs.rpf') : ''}</ul></section>
      <section><h3>When it goes wrong</h3><dl class="wrong">${[['The old garment still shows', 'Your launcher uses another mods folder, or the game was open while you installed. JUNKYARD\'s bar at the bottom says which, and "Fix it" puts it right.'], ['Skin pokes through', 'Under Wear, tick "Leave out the skin it covers". Then "Out of the skin" under Model.'], ['It is stretched at the shoulders', 'Under Model, press "Take it from the skin". For a model with its own bones, bring it in again and choose "Another one: fit it".'], ['Hair stands on end', 'The garment you replaced has a hood. Pick a plain one.'], ['It is too heavy', 'The game takes 32,000 triangles. "Lighter mesh" under Model halves them.'], ['Not sure what is wrong', '"Check my mod" at the top looks for all of this, and more.']].map(([q, a]) => `<div><dt>${q}</dt><dd>${a}</dd></div>`).join('')}</dl></section>
      <footer>${foot()}</footer></div>`;
  }

  // ---- what the buttons do
  let late = 0;
  async function follow() {                                                     // while SixNG lists the game's hair and tattoos
    for (;;) {
      const st = await api('/api/lib');
      L.st = st;
      if (!st.job || st.job.done) break;
      if (!$('#lib').hidden) { const n = $('#lib .note.live'); if (n) { $('p', n).textContent = st.job.text; $('.meter i', n).style.inlineSize = `${Math.max(3, st.job.part * 100)}%`; } else grid(true); }
      await new Promise(r => setTimeout(r, 700));
    }
    L.sets.clear();
    L.stamp = Date.now();
    side();
    grid(true);
    if (L.st.job?.error) say(L.st.job.error, 'bad'); else if (L.st.job) say('The library has your game\'s hair, makeup and tattoos now.', 'good');
  }
  const LIB = {
    more: () => { L.shown += 120; grid(true); },
    read: guard(async () => { await api('/api/lib/read', {}); await follow(); }),
    render: guard(async b => { await api('/api/lib/render', {what: b.dataset.what}); say('It runs in a window of its own. The pictures show up here as they are made.', 'good'); }),
    on: () => show(items(L.cat).find(y => y.id === L.at), true),
    make: () => { const x = items(L.cat).find(y => y.id === L.at); work.make(x.g, x.g.c[L.hue][0]); },
    bring: () => work.bring(),
    stage: () => work.wear(L.at)};
  const click = (b, d) => {
    if (d.cat) { L.cat = d.cat; L.chip = ''; L.q = ''; L.at = null; L.shown = 90; L.asked++; clear(); side(); grid(); detail(); L.view?.lead(true); spot('full'); return true; }
    if ('for' in d) { L.who = d.for; L.shown = 90; grid(); return true; }
    if ('chip' in d) { L.chip = d.chip; L.shown = 90; grid(); return true; }
    if (d.item) { pick(d.item); return true; }
    if (d.lib) { LIB[d.lib](b); return true; }
    if (d.hue && b.closest('#lib')) { L.hue = +d.hue; detail(); show(items(L.cat).find(y => y.id === L.at)); return true; }
    if (d.cam) { spot(d.cam); return true; }
    if (d.turn) { L.view?.turn(+d.turn); return true; }
    return false;
  };
  const input = t => { if (t.id !== 'lq') return false; clearTimeout(late); late = setTimeout(() => { L.q = $('#lq').value; L.shown = 90; grid(); }, 140); return true; };
  let ready = null;
  return {
    click, input,
    open: guard(async page => {
      ready ??= (async () => { const [d, st] = await Promise.all([fetch('library.json').then(r => r.json()), api('/api/lib'), everyone()]); L.d = d; L.st = st; })();
      try { await ready; } catch (e) { ready = null; throw e; }
      if (page === 'learn') { learn(); return; }
      if (!L.view) {
        L.view = createViewer($('#lib-view'));
        $('#lib-no3d').hidden = !!L.view;
        const once = L.st.job && !L.st.job.done;
        side(); grid(); detail();
        await body(L.who === 'J' ? 'jason' : 'lucia').catch(() => {});
        L.view?.look(false, null, true);
        if (once) follow();
      } else {
        L.st = await api('/api/lib');
        L.sets.clear();
        side(); grid(true); detail();
      }
    }),
  };
}
