// JUNKYARD - GPL-3.0-or-later. The window: the wardrobe, the outfit's pieces, the swaps, the setup and the install.
import {shape} from './shapes.js';
import {createViewer} from './viewer.js';
import {createPacks} from './packs.js';
import {createLooks} from './looks.js';
import {pieceName, together, people} from './names.js';
import {say, moment} from './done.js';

const $ = (s, r = document) => r.querySelector(s);
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const icon = (n, more = '') => `<svg class="i ${more}" aria-hidden="true"><use href="#${n}"/></svg>`;
const plural = (n, one, many = one + 's') => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const Who = w => w === 'jason' ? 'Jason' : 'Lucia';
const PAGE = 120;
const WINDOW = Math.random().toString(36).slice(2, 12), PING = '/api/ping?page=' + WINDOW;     // so that a late ping isn't taken for a page that came back
const FITS = ['Top', 'Shirt', 'Jacket', 'Sweater or hoodie', 'Trousers, shorts or skirt', 'Leggings', 'Full body', 'Swimsuit', 'Bra or bikini top', 'Underwear', 'Shoes', 'Socks', 'Hair', 'Hat', 'Mask', 'Glasses', 'Necklace', 'Earrings', 'Watch', 'Bracelet', 'Bag'];
const SLIDERS = [['size', 'Size', 0.5, 1.6, 0.01, 1, '%'], ['width', 'Width', 0.6, 1.5, 0.01, 1, '%'], ['length', 'Length', 0.6, 1.5, 0.01, 1, '%'], ['depth', 'Depth', 0.6, 1.5, 0.01, 1, '%'],
  ['up', 'Up / down', -0.3, 0.3, 0.005, 0, 'cm'], ['forward', 'Forward / back', -0.2, 0.2, 0.005, 0, 'cm'], ['side', 'Left / right', -0.2, 0.2, 0.005, 0, 'cm'], ['turn', 'Turn', -45, 45, 1, 0, '°'],
  ['loosen', 'Looser / tighter', -0.01, 0.04, 0.001, 0, 'mm']];

const S = {show: 'all', lib: null, folds: new Set(), favs: new Set(), fitSeen: false, tab: 'wardrobe', sub: 'settings', editPiece: null, who: 'lucia', st: null, game: null, W: null, others: null, slot: 0, q: '', showOthers: false, shown: PAGE, garment: null,
  outfit: null, info: new Map(), piece: null, only: false, hidden: new Set(), draft: new Map(), pics: new Map(), faces: new Map(), fits: new Map(), hue: new Map(), photos: true,
  cast: null, castKind: 'cast', cq: '', castShown: 100, person: null, worn: 0, dressed: new Map(), stage: null};
let view = null;

// ---- talking to the app
async function gone() {                                                        // one lost question is nothing; an app that stays silent has stopped
  for (let i = 0; i < 3; i++) {
    try { await fetch('/api/ping'); return; } catch { await new Promise(r => setTimeout(r, 700)); }
  }
  const el = $('#gone');
  if (!el.matches(':popover-open')) el.showPopover();
}
async function api(path, body, raw) {
  const o = body === undefined ? {} : {method: 'POST', headers: {'X-JUNKYARD': '1'}, body: raw ? body : JSON.stringify(body)};
  let r;
  try { r = await fetch(path, o); } catch { await gone(); throw new Error('JUNKYARD didn\'t answer. Try that again.'); }
  if (path.includes('.glb') && r.ok) return r.arrayBuffer();
  const t = await r.text();
  let d = null;
  try { d = JSON.parse(t); } catch { /* a plain answer */ }
  if (!r.ok || d?.error && !('done' in d)) throw new Error(d?.error || t || `Error ${r.status}`);
  return d;
}
const toast = say;
const guard = f => async (...a) => { try { return await f(...a); } catch (e) { toast(e.message, 'bad'); } };
const undoLast = guard(async () => { const r = await api('/api/undo', {}); S.st = r.state; S.draft.clear(); S.garment = null; draw(); dress(); toast(r.done ? 'Taken back.' : 'There is nothing more to take back.', r.done ? 'good' : ''); });
const done = text => toast(text, 'good', S.st.undo ? ['Undo', undoLast] : null);              // a change that was made, with the way back

// ---- the wardrobe
const W = () => S.W;
const slotName = i => W().slots[i];
const slotIndex = n => W().slots.indexOf(n);
// The game's hair is strands, with no mesh to replace. Its full-head masks hide them, so an avatar's hair takes the place of one of those.
const holdsHair = g => /(^|_)masksnovelty_/.test(g.m || '') && !/\bgag\b|hood/i.test(g.n);
const furry = g => /cyborg|robot|demon|alien|skull/i.test(g.n) ? 0 : /zombie|monster/i.test(g.n) ? 1 : 2;        // a mask with hair or fur of its own may keep it
const inSlot = (g, i) => slotName(i) === 'Hair' ? holdsHair(g) : g.s === i;
const slotOf = s => slotIndex(s.fit === 'Hair' ? 'Hair' : s.slot);              // of a swap
const letter = () => S.who === 'jason' ? 'J' : 'L';
const GROUPS = {clothes: ['Top', 'Shirt', 'Jacket', 'Gilet', 'Sweater or hoodie', 'Trousers, shorts or skirt', 'Leggings', 'Full body', 'Shoes', 'Socks', 'Costume pieces'], head: ['Hair', 'Hat', 'Helmet', 'Headphones', 'Mask', 'Glasses'],
  extra: ['Watch', 'Bracelet', 'Rings', 'Necklace', 'Earrings', 'Neckwear', 'Gloves', 'Belts and straps', 'Bag', 'Body armour'], under: ['Bra or bikini top', 'Underwear', 'Swimsuit']};
function prep(list, other) {
  for (const g of list) {
    g.id = g.k || 'x:' + g.c[0];
    g.other = other;
    if (other) g.c = g.c.map(c => [c, '', '']);
    g.t = ` ${g.n} ${g.o || ''} ${W().slots[g.s]} ${g.m || ''} ${g.c.map(c => c[0] + ' ' + c[1]).join(' ')}`.toLowerCase();
  }
  return list;
}
const all = () => S.showOthers && S.others ? W().garments.concat(S.others) : W().garments;
const byId = id => W().byId.get(id) || W().othersById?.get(id);
async function loadOthers() {
  if (S.others) return;
  const rows = prep((await (await fetch('wardrobe-others.json')).json()).garments, true);
  W().othersById = new Map(rows.map(g => [g.id, g]));
  S.others = rows;
}
const swapsOf = who => (S.st?.swaps || []).filter(s => s.who === who);
const eff = id => S.st?.effective.find(e => e.id === id) || {shows: true, over: []};
const allOn = g => swapsOf(S.who).filter(s => s.garment === g.id || (g.m && s.gta_model === g.m));
const swapOn = g => { const l = allOn(g); return l.find(s => eff(s.id).shows) || l.find(s => s.outfit === S.outfit) || l[0]; };
const modOf = id => S.st?.outfits.find(o => o.id === id);
const setOf = id => modOf(id)?.set || {on: true, priority: 0, variant: '', shapes: {}, materials: {}, colours: {}};

function matches() {
  const words = S.q.toLowerCase().split(/\s+/).filter(Boolean), w = letter();
  return all().filter(g => g.w === w && words.every(x => g.t.includes(x)));
}
function ranked(rows) {
  if (slotName(S.slot) === 'Hair') return rows.map((g, i) => [furry(g), i, g]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(x => x[2]);
  const p = S.piece && pieceOf(S.piece);
  if (!p || !p.types?.length || slotName(S.slot) !== p.slot) return rows;
  const rank = g => { const t = (g.m || '').split('_')[0], i = p.types.findIndex(x => t.startsWith(x)); return i < 0 ? 99 : i; };
  return rows.map((g, i) => [rank(g), i, g]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(x => x[2]);
}
const dark = rgb => { const m = /^#(..)(..)(..)$/.exec(rgb || ''); return m && (parseInt(m[1], 16) * 3 + parseInt(m[2], 16) * 6 + parseInt(m[3], 16)) / 10 < 70; };
const black = rgb => { const m = /^#(..)(..)(..)$/.exec(rgb || ''); return m && Math.max(...m.slice(1).map(x => parseInt(x, 16))) < 85; };
function drawing(g, i = S.hue.get(g.id) || 0) {
  const rgb = g.c[i]?.[2];
  const pic = photo(g, i);
  return `<span data-draw="${esc(g.id)}" data-i="${i}" class="${dark(rgb) ? 'dark' : ''}${black(rgb) ? ' black' : ''}" style="display:contents${rgb ? `;--c:${rgb}` : ''}">${pic ? shot(pic) : shape(g.d)}</span>`;
}

// ---- pictures of the game's own clothes: the player's files first, else photographed from their own game
const shelf = new Map(), shots = new Map(), shot = src => `<img class="shot" alt="" src="${esc(src)}">`;        // garment -> its key ('' when it can't be had); key|colour -> picture
let ownList = null, ownNames = new Set(), taking = false, later = 0;
function photo(g, i) {
  if (S.st && S.st.own !== ownList) { ownList = S.st.own; ownNames = new Set(ownList); }
  const mine = [g.c[i]?.[0], g.m, ...(i ? [] : g.c.map(c => c[0]))].find(n => n && ownNames.has(n.toLowerCase()));
  if (mine) return '/api/own.png?n=' + encodeURIComponent(mine.toLowerCase());
  const seen = castOn() && S.stage?.pics?.get(g.c[i]?.[0]);                     // as this character really wears it
  if (seen) return seen;
  if (S.photos && real.have.has(g.c[i]?.[0])) return `/api/real.webp?c=${g.c[i][0]}`;   // its real colours and prints
  const k = S.photos && shelf.get(g.id);
  return k ? shots.get(`${k}|${g.c[i]?.[2] || ''}`) || '' : '';
}
function inSight() {                                                           // the garments drawn where they can be seen, or nearly
  const wrap = $('#grid-wrap').getBoundingClientRect(), out = new Map();
  for (const el of document.querySelectorAll('[data-draw]')) {
    const r = el.parentElement.getBoundingClientRect(), box = el.closest('#grid-wrap') ? wrap : {top: 0, bottom: innerHeight};
    if (r.width && r.bottom > box.top - 60 && r.top < box.bottom + 260) out.set(el.dataset.draw + '|' + el.dataset.i, {g: byId(el.dataset.draw), i: +el.dataset.i});
  }
  return [...out.values()].filter(x => x.g);
}
function wantPhotos(wait = 140) { clearTimeout(later); later = setTimeout(takePhotos, wait); }
async function takePhotos() {
  if (taking || !S.photos || !view || !S.game?.ready) return;
  taking = true;
  try {
    const tried = new Set();
    while (S.photos) {
      const todo = inSight().filter(({g, i}) => shelf.get(g.id) !== '' && !photo(g, i) && !tried.has(`${g.id}|${i}`)).slice(0, 8), ask = todo.filter(x => !shelf.has(x.g.id));
      if (!todo.length) break;
      if (ask.length) {
        $('#taking').hidden = false;
        const r = await api('/api/garments', {want: ask.map(({g}) => ({g: g.id, items: g.c.map(c => c[0]), m: g.m || ''}))});
        if (r.busy) { wantPhotos(4000); break; }
        for (const {g} of ask) shelf.set(g.id, r.made[g.id] || '');
      }
      for (const {g, i} of todo) {
        tried.add(`${g.id}|${i}`);
        const k = shelf.get(g.id), c = g.c[i]?.[2] || '';
        if (!k || !S.photos) continue;
        if (!shots.get(`${k}|${c}`)) shots.set(`${k}|${c}`, await view.photograph(await api('/api/garment.glb?' + new URLSearchParams({key: k, c}))));
        if (!shots.get(`${k}|${c}`)) shelf.set(g.id, '');
        for (const el of document.querySelectorAll(`[data-draw="${CSS.escape(g.id)}"][data-i="${i}"]`)) if (photo(g, i)) el.innerHTML = shot(photo(g, i));
      }
    }
  } catch (e) {
    S.photos = false;                                                          // for now: the drawings stay, and nothing is asked again and again
    $('#photos').checked = false;
    toast(`Pictures from your game: ${e.message}`, 'bad');
  } finally { taking = false; if (!real.busy) $('#taking').hidden = true; if (S.photos) takeReal(); }
}
// ---- the real picture of each item code, through SixNG: the colours, pattern and print the game gives that very item. Slow (some
// seconds each), so the plain one stands there first. Each is taken once and kept: first what is on the screen, then by itself all
// the others, for as long as the app is open. going: being made now. skip: went wrong twice, left for the next start
const real = {have: new Set(), none: new Set(), going: new Set(), skip: new Set(), tries: new Map(), on: false, all: true, lanes: 1, busy: 0, bad: 0, done: 0, wait: '', later: 0, pace: []};
async function loadReal() {
  const r = await api('/api/real');
  real.on = r.ready;
  real.lanes = r.lanes;
  real.have = new Set(r.have);
  real.none = new Set(r.none);
  real.skip.clear();
  real.tries.clear();
  real.bad = 0;
  if (real.on) setTimeout(takeReal, 1500);
}
const lacksReal = (g, i) => { const c = g?.c[i]?.[0]; return c && !real.have.has(c) && !real.none.has(c) && !real.going.has(c) && !real.skip.has(c) && !ownNames.has(c); };
function nextReal() {                                                          // on the screen; then this wardrobe's garments, the open slot first; then the other wardrobe's; then every other colour
  const now = inSight().find(({g, i}) => lacksReal(g, i));
  if (now || !real.all || !S.W) return now;
  const all = W().garments, mine = all.filter(g => g.w === letter());
  for (const rows of [S.tab === 'wardrobe' ? mine.filter(g => inSlot(g, S.slot)) : [], mine, all]) { const g = rows.find(x => lacksReal(x, 0)); if (g) return {g, i: 0, aside: true}; }
  for (const rows of [mine, all]) for (const g of rows) { const i = g.c.findIndex((c, n) => lacksReal(g, n)); if (i > 0) return {g, i, aside: true}; }
}
function takeReal() {
  clearTimeout(real.later);
  if (!real.on || !S.photos || !view || taking) return;
  if (performance.now() - (real.pace.at(-1) || 0) > 60000) real.pace = [];
  for (let n = (real.done ? real.lanes : 1) - real.busy; n > 0; n--) { real.busy++; lane(); }     // the first one alone: SixNG may still be making its list of clothes. Counted beforehand: a lane that finds nothing to do is over at once
}
async function lane() {
  let more = 0;
  try {
    for (;;) {
      const next = S.photos && real.on && real.bad < 6 && !taking && nextReal();
      if (!next) break;
      const {g, i} = next, code = g.c[i][0];
      real.going.add(code);
      real.wait = '';
      sayReal();
      try {
        const r = await api('/api/real/take', {code, aside: !!next.aside});
        if (r.busy) { more = r.playing ? 20000 : 4000; real.wait = r.playing ? 'Waiting while GTA VI is open.' : ''; break; }
        const pic = r.made ? await view.photograph(await api('/api/real.glb?c=' + code), true) : '';
        if (r.made) await api('/api/real/keep', {code, data: pic});
        (pic ? real.have : real.none).add(code);
        real.bad = 0;
        real.pace.push(performance.now());
        if (real.pace.length > 40) real.pace.shift();
        if (!real.done++ && real.lanes > 1) setTimeout(takeReal);
      } catch (e) {                                                            // one that won't come doesn't hold up the others
        const n = (real.tries.get(code) || 0) + 1;
        real.tries.set(code, n);
        if (n > 1) real.skip.add(code);
        if (real.lanes > 1) real.lanes = 1; else real.bad++;                   // two at once may be too much for this computer
        if (real.bad === 6) toast(`Real pictures of the clothes stopped: ${e.message}`, 'bad');
        if (real.busy > real.lanes) break;
        await new Promise(ok => setTimeout(ok, 500));
        continue;
      } finally { real.going.delete(code); }
      if (real.have.has(code)) for (const el of document.querySelectorAll(`[data-draw="${CSS.escape(g.id)}"][data-i="${i}"]`)) if (photo(g, i)) el.innerHTML = shot(photo(g, i));
      sayReal();
    }
  } finally {
    real.busy--;
    if (more) { clearTimeout(real.later); real.later = setTimeout(takeReal, more); }
    sayReal();
  }
}
function realLeft() {
  if (!real.all) return inSight().filter(({g, i}) => lacksReal(g, i)).length + real.going.size;
  let n = real.going.size;
  for (const g of W().garments) g.c.forEach((c, i) => { if (lacksReal(g, i)) n++; });
  return n;
}
function realTime() {                                                          // from how fast the last ones came
  const p = real.pace;
  if (p.length < 8 || !real.busy) return '';
  const m = realLeft() * (p.at(-1) - p[0]) / (p.length - 1) / 60000;
  return m < 2 ? 'Nearly done.' : m < 90 ? `About ${Math.round(m / 5) * 5 || 2} minutes to go.` : `About ${Math.round(m / 60)} hours to go.`;
}
function sayReal() {
  if (!S.W) return;
  const n = real.busy ? realLeft() : 0, el = $('#real-n');
  if (real.busy || !taking) $('#taking').hidden = !n;
  $('#taking-text').textContent = n ? `${n.toLocaleString()} left` : '';
  $('#taking').title = `Taking pictures from your game. ${realTime()}`.trim();
  if (el) el.textContent = `${realCount()} ${real.wait || realTime()}`.trim();
}
function realCount() {
  let all = 0, got = 0;
  for (const g of W().garments) for (const c of g.c) if (!real.none.has(c[0])) { all++; if (real.have.has(c[0])) got++; }
  return `${got.toLocaleString()} of ${all.toLocaleString()} taken.`;
}
function swatches(g) {
  const c = g.c.filter(x => x[2]).slice(0, 7);
  return `<span class="sw">${c.map(x => `<i style="--c:${x[2]}"></i>`).join('')}<small>${g.c.length > 1 ? g.c.length : ''}</small></span>`;
}
// a garment's hash (its item code), of the colour that is shown: a click copies it
const hash = (g, i = shownColour(g), more = true) => g?.c[i]?.[0] ? `<span class="hash"><code data-copy="${g.c[i][0].toUpperCase()}" title="Click to copy">${g.c[i][0].toUpperCase()}</code>${more && g.c.length > 1 ? `<small title="Click the garment to see them all">+${g.c.length - 1}</small>` : ''}</span>` : '';
function shownColour(g) {                                                     // the one picked, else the one searched for by its hash, else the first
  if (S.hue.has(g.id)) return S.hue.get(g.id);
  const words = S.tab === 'wardrobe' ? S.q.toLowerCase().split(/\s+/).filter(w => /^[0-9a-f]{4,8}$/.test(w)) : [];
  return Math.max(0, words.length ? g.c.findIndex(c => words.some(w => c[0].includes(w))) : 0);
}
function tile(g, i, badge = '', under) {
  const s = swapOn(g), pic = s && S.pics.get(fitKey(s)), small = t => `<span class="mute" style="font-size:.8125rem">${esc(t)}</span>`;
  const at = i ?? shownColour(g);
  const p = S.piece && pieceOf(S.piece), put_ = p && !p.body && !(s && s.outfit === p.outfit && s.mesh === p.mesh), fav = S.favs.has(g.id);
  return `<div class="g ${S.garment === g.id ? 'on' : ''}" role="listitem"><button type="button" class="face" data-g="${esc(g.id)}" ${i === undefined && !at ? '' : `data-hue="${at}"`} aria-pressed="${S.garment === g.id}"><span class="pic">${pic ? `<img alt="" src="${pic}">` : drawing(g, at)}`
    + (s && eff(s.id).over.length + (eff(s.id).by ? 1 : 0) ? '<span class="badge clash">Conflict</span>' : s ? `<span class="badge ${eff(s.id).shows ? '' : 'idle'}">${eff(s.id).shows ? 'Swapped' : 'Off'}</span>` : badge)
    + `</span><span class="cap"><span><b>${esc(s ? s.piece : g.n)}</b>${s ? small(`on ${g.n}`) : ''}${hash(g, at, !!(s || under || g.o))}</span>${s ? '' : under ? small(under) : g.o ? small(g.o) : swatches(g)}</span></button>${put_ ? `<button type="button" class="add" data-quick="${esc(g.id)}" title="Put ${esc(p.name)} in its place">${icon('plus')}Put it here</button>` : ''}<button type="button" class="fav" data-fav="${esc(g.id)}" aria-pressed="${fav}" aria-label="${fav ? 'Not a favourite any more' : 'Keep as a favourite'}">${icon('heart')}</button></div>`;
}
function drawWardrobe() {
  const found = matches(), n = new Map();
  for (const g of found) { n.set(g.s, (n.get(g.s) || 0) + 1); if (holdsHair(g)) n.set(slotIndex('Hair'), (n.get(slotIndex('Hair')) || 0) + 1); }
  const searching = !!S.q.trim(), taken = new Set(swapsOf(S.who).map(slotOf));
  if (searching && S.slot !== -1 && !n.has(S.slot)) S.slot = -1;
  if (!searching && S.slot === -1) S.slot = 0;
  const SHAPES = {Top: 'tee', Shirt: 'shirt', Jacket: 'jacket', Gilet: 'gilet', 'Sweater or hoodie': 'hoodie', 'Trousers, shorts or skirt': 'trousers', Leggings: 'leggings', 'Full body': 'bodysuit',
    Shoes: 'sneakers', Socks: 'socks', Hat: 'cap', Helmet: 'helmet', Headphones: 'headphones', Mask: 'mask', Glasses: 'sunglasses', Watch: 'watch', Bracelet: 'bracelet', Rings: 'ring', Necklace: 'necklace',
    Earrings: 'earrings', 'Bra or bikini top': 'bikini', Underwear: 'briefs', Swimsuit: 'swimsuit', 'Body armour': 'armour', Bag: 'bag', Gloves: 'gloves', Neckwear: 'tie', 'Belts and straps': 'belt', 'Costume pieces': 'costume', Hair: 'hair'};
  for (const [k, names] of Object.entries(GROUPS)) {
    const rows = names.map(s => [s, slotIndex(s)]).filter(([, i]) => n.has(i)), sum = rows.reduce((a, [, i]) => a + n.get(i), 0);
    $('#slots-' + k).innerHTML = (k === 'clothes' && searching ? `<button type="button" data-slot="-1" aria-current="${S.tab === 'wardrobe' && S.slot === -1}">${icon('search')}<span>All found</span><small>${found.length}</small></button>` : '')
      + rows.map(([s, i]) => `<button type="button" data-slot="${i}" aria-current="${S.tab === 'wardrobe' && S.slot === i}">${shape(SHAPES[s])}<span>${esc(s)}</span>${taken.has(i) ? '<i class="has" title="You have a swap here"></i>' : ''}<small>${n.get(i)}</small></button>`).join('');
    $('#n-' + k).textContent = sum || '';
    $(`[data-sec="${k}"]`).hidden = !rows.length;
  }
  const here = ranked(S.slot === -1 ? found : found.filter(g => inSlot(g, S.slot)));
  const hand = S.piece && pieceOf(S.piece), close = hand && hand.slot !== 'Hair' && slotName(S.slot) === hand.slot ? hand.types?.[0] : null;
  const FILTERS = [['all', 'All', () => true], ...(close ? [['match', 'Close match', g => (g.m || '').startsWith(close)]] : []), ['mine', 'With your swaps', g => !!swapOn(g)], ['free', 'Free', g => !swapOn(g)], ['fav', 'Favourites', g => S.favs.has(g.id)]];
  if (!FILTERS.some(f => f[0] === S.show)) S.show = 'all';
  $('#filters').innerHTML = FILTERS.map(([k, t, f]) => `<button type="button" class="chip" data-show="${k}" aria-pressed="${S.show === k}">${k === 'fav' ? icon('heart', 's') : ''}${t} <small>${here.filter(f).length}</small></button>`).join('');
  const rows = here.filter(FILTERS.find(f => f[0] === S.show)[2]);
  const total = found.reduce((a, g) => a + g.c.length, 0);
  title($('#w-name'), S.slot === -1 ? 'Found' : slotName(S.slot));
  $('#w-count').textContent = searching ? `${plural(found.length, 'garment')} found` : `${plural(here.length, 'garment')} of ${Who(S.who)}'s ${found.length.toLocaleString()}, ${plural(total, 'colour')} in all`;
  const p = S.piece && pieceOf(S.piece), best = p && p.slot !== 'Hair' && slotName(S.slot) === p.slot ? p.types?.[0] : null;
  $('#grid').innerHTML = rows.slice(0, S.shown).map((g, i) => tile(g, undefined, best && i < 6 && (g.m || '').startsWith(best) ? '<span class="badge best">Close match</span>' : '')).join('') || `<p class="none">${S.show === 'fav' ? 'No favourites here yet. Press the heart on a garment to keep it.' : S.show === 'mine' ? 'None of your pieces is in this slot yet.' : searching ? `Nothing found for "${esc(S.q)}".${S.showOthers ? '' : ' Turn on "Also what only other characters wear" to search those too.'}` : 'Nothing here.'}</p>`;
  $('#more').hidden = rows.length <= S.shown;
  $('#more').textContent = `Show ${Math.min(PAGE, rows.length - S.shown)} more of ${(rows.length - S.shown).toLocaleString()}`;
  drawHand();
  drawSheet();
  drawCast();
  wantPhotos();
}
function title(h, text) {   // a page's name, cut out letter by letter
  if (h.getAttribute('aria-label') === text) return;
  h.setAttribute('aria-label', text);
  h.innerHTML = window.WHATSNEW.letters(text);
}
function drawHand() {
  const p = S.piece && pieceOf(S.piece), s = p && swapFor(p), el = $('#hand');
  el.hidden = !p || !!s || S.tab !== 'wardrobe' && !castOn();
  if (el.hidden) return;
  const pic = S.pics.get(fitKey(p));
  el.innerHTML = (pic ? `<img alt="" src="${pic}">` : '') + `<p><b>${esc(p.name)}</b>: pick the garment it takes the place of.${p.slot === 'Hair' ? ' The game\'s own hair is loose strands that can\'t be replaced, but its full-head masks hide them. So hair goes on one of these masks, and the face still shows.' : p.slot ? '' : ' This kind of piece has no slot of its own in GTA VI, so choose one you would wear with it.'}</p>`
    + `<button type="button" class="round small" data-do="drop-hand" aria-label="Put it down">${icon('x')}</button>`;
}
function drawSheet() {
  const g = S.garment && byId(S.garment), el = $('#sheet');
  el.hidden = !g || g.w !== letter() || S.tab !== 'wardrobe' && !castOn();
  if (el.hidden) return;
  const here = allOn(g), p = S.piece && pieceOf(S.piece), i = shownColour(g);
  const s = here.find(x => p && x.outfit === p.outfit && x.mesh === p.mesh) || swapOn(g), mine = s && s.outfit === S.outfit, show = here.find(x => eff(x.id).shows);
  const same = g.m ? all().filter(x => x.w === g.w && x.m === g.m && x.id !== g.id) : [];
  const her = castOn(), missing = her && !isLook(her) && s && !(s.wearers || []).some(w => w[0] === her.m);
  const change = `${g.c.length > 1 ? `All ${g.c.length} colours of it change` : 'It changes'}${same.length ? `, and so ${same.length === 1 ? `does ${esc(same[0].n)}` : `do ${same.length} other styles`} (same model in the game)` : ''}. ${her && !isLook(her) ? `${esc(her.n)} shows it with the right colours; other people in the city who wear it get the new shape too, and can look odd` : 'People in the city who wear it get the new shape too, and can look odd'}.`;
  const pieces = pieceList().filter(x => !x.body);
  el.innerHTML = `<div class="big-pic">${drawing(g, i)}</div><header><div style="flex:1"><h3>${esc(g.n)}</h3><p class="sub">${esc(slotName(g.s))}${g.m ? ` · ${esc(g.m)}` : ''}${g.o ? ` · ${esc(g.o)}` : ''}</p></div>
    <button type="button" class="round small" data-do="close-sheet" aria-label="Close">${icon('x')}</button></header>
    <div class="cols">${g.c.map((c, n) => `<button type="button" data-code="${c[0]}" data-n="${n}" title="Copy the item code"><i ${c[2] ? `style="--c:${c[2]}"` : ''}></i>${esc(c[1] || 'Item')} <code>${c[0].toUpperCase()}</code></button>`).join('')}</div>
    <div class="act">${s ? `<p>${show ? `<b>${esc(show.piece)}</b>${show.outfit === S.outfit ? '' : ` of ${esc(modOf(show.outfit)?.name)}`} takes its place.` : `<b>${esc(s.piece)}</b> is on it, but switched off.`}${here.length > 1 ? ` ${here.length - 1 === 1 ? 'Another mod wants it' : `${here.length - 1} other mods want it`} too: see Conflicts in Mods.` : ''}</p>` : `<p>${change}</p>`}<div class="put">`
      + (missing ? `<button type="button" class="main" data-too="${s.id}">${icon('sparkles')}Show it on ${esc(her.n)} too</button>` : '')
      + (s ? `<button type="button" class="soft" data-edit="${s.id}">${icon('sliders-horizontal')}Adjust the fit</button><button type="button" class="soft danger" data-remove="${s.id}">${icon('trash-2')}Take ${esc(s.piece)} off</button>` : '')
      + (p && !(mine && s.mesh === p.mesh) ? `<button type="button" class="main" data-put="${esc(p.key)}">${icon('arrow-right-left')}Put ${esc(p.name)} here</button>` : '')
      + (pieces.length ? (s && mine ? '' : `<select data-put-pick aria-label="Choose a piece" style="inline-size:auto;max-inline-size:14rem"><option value="">${p ? 'Another piece' : 'Put a piece here'}</option>${pieces.map(x => `<option value="${esc(x.key)}">${esc(x.name)}${swapFor(x) ? ' (move it here)' : ''}</option>`).join('')}</select>`)
        : `<button type="button" class="soft" data-do="browse">${icon('upload')}Import an outfit first</button>`)
      + `<button type="button" class="soft" data-do="vt-garment" data-g-id="${esc(g.id)}" title="Take the game's own garment as a start">${icon('pencil-ruler')}Open it in ViceTools</button>` + '</div></div>';
}

// ---- the outfit
const outfitInfo = () => S.outfit && S.info.get(S.outfit);
function pieceList() {
  const o = outfitInfo();
  if (!o) return [];
  return o.pieces.map(p => ({...p, key: `${o.id}|${o.model}|${p.mesh}`, outfit: o.id, model: o.model, variant: p.variant || o.variant}));
}
const pieceOf = key => pieceList().find(p => p.key === key);
const swapFor = p => swapsOf(S.who).find(s => s.outfit === p.outfit && s.mesh === p.mesh && (s.model || '') === (p.model || ''));
const draftOf = p => { const k = S.who + p.key; if (!S.draft.has(k)) S.draft.set(k, {fit: p.slot, adjust: {}}); return S.draft.get(k); };
function setting(p) {                                                         // a swap, or a piece with its (not yet kept) fit
  if (p.id) return {outfit: p.outfit, model: p.model || '', mesh: p.mesh, who: p.who, fit: p.fit ?? null, adjust: p.adjust || {}};
  const s = swapFor(p), d = s || draftOf(p);
  return {outfit: p.outfit, model: p.model, mesh: p.mesh, who: S.who, fit: d.fit ?? null, adjust: d.adjust || {}};
}
const tidyAdjust = a => Object.fromEntries(Object.entries(a || {}).filter(([, v]) => v !== undefined).sort());
const picked = (o, g) => setOf(o.id).options?.[g.name] ?? g.start;                // the options chosen in a group of a mod
function chosen(id) {                                                           // a mod's settings over what its picked options bring
  const o = modOf(id), m = setOf(id), out = {...m, shapes: {}, materials: Object.fromEntries((o?.hidden || []).map(n => [n, {hide: true}]))};
  for (const g of o?.groups || []) for (const x of g.options) if (picked(o, g).includes(x.name)) { Object.assign(out.shapes, x.shapes); for (const [k, v] of Object.entries(x.materials)) { const e = out.materials[k] = {...out.materials[k], ...v}; if (e.show) { delete e.show; delete e.hide; } } }
  for (const [k, v] of Object.entries(m.materials)) out.materials[k] = {...out.materials[k], ...v};
  Object.assign(out.shapes, m.shapes);
  return out;
}
function lookOf(s) {                                                           // the mod's choices that change this piece
  const m = chosen(s.outfit), o = modOf(s.outfit), p = S.info.get(s.outfit)?.pieces.find(x => x.mesh === s.mesh);
  const only = (o, names) => Object.fromEntries(Object.entries(o || {}).filter(([k]) => !names || names.some(n => n.name === k)).sort());
  return [m.colours?.[s.mesh] || m.variant, only(m.shapes, p?.shapes), only(m.materials, p?.materials), ...(o?.vt ? [o.path] : [])];
}
const pose = () => who() ? '' : S.pose || '';                                 // a character stands as the game's file has it
const fitKey = p => { const s = setting(p); return JSON.stringify([s.outfit, s.model, s.mesh, s.who, s.fit, tidyAdjust(s.adjust), lookOf(s), pose(), under(p)]); };
// What is worn over what (fitting.OVER): a piece is fitted over those with a lower number that are on the stage with it.
const OVER = {'Bra or bikini top': 0, Underwear: 0, Swimsuit: 0, Socks: 0, Leggings: 1, Top: 2, 'Full body': 2, 'Trousers, shorts or skirt': 2, Shoes: 2, Shirt: 3, 'Sweater or hoodie': 4, Gilet: 5, Jacket: 6};
const row = p => { const s = setting(p); return {outfit: s.outfit, model: s.model || '', mesh: s.mesh, who: s.who, fit: s.fit || '', adjust: tidyAdjust(s.adjust)}; };
function visible() {                                                            // which of the pieces on the stage are on, whatever is looked at alone
  const not = aside(), loose = new Set(pieceList().filter(x => idle(x, not)).map(spot));
  return [...onStage()].filter(([k]) => !S.hidden.has(k) && !loose.has(k)).map(([, p]) => p);
}
const under = p => { const mine = OVER[setting(p).fit]; return mine ? visible().filter(x => OVER[setting(x).fit] < mine).map(x => ({...row(x), look: lookOf(setting(x))})) : []; };
const spot = p => { const s = setting(p); return JSON.stringify([s.outfit, s.model, s.mesh, s.who]); };    // where it is drawn, whatever its fit

function onStage() {
  const rows = new Map();
  if (castOn()) {                                                              // the pieces on what this character wears, and the one in hand
    const on = wornNow();
    for (const s of swapsOf(S.who)) if (eff(s.id).shows && on.some(x => x.g.id === s.garment || x.g.m && x.g.m === s.gta_model)) rows.set(spot(s), s);
    const p = S.piece && pieceOf(S.piece);
    if (p && !p.problem && !rows.has(spot(p))) rows.set(spot(p), p);
    return rows;
  }
  for (const s of swapsOf(S.who)) if (eff(s.id).shows) rows.set(spot(s), s);
  for (const p of pieceList()) if (!p.body && !p.problem && !rows.has(spot(p))) rows.set(spot(p), p);
  return rows;
}
let round = 0, fetching = '';                                                 // fetching: the character on the way
function busy(t) { const say = t || fetching; $('#stage-busy').hidden = !say; $('#busy-x').textContent = say; }
const drawn = new Map();                                                       // spot -> the fit it was drawn with
async function dress() {
  const my = ++round, rows = onStage();
  view?.keep(new Set([...rows.keys(), ...(S.stage?.on || []), ...looks.keys(), ...(S.batch && S.batch === S.person ? ['batch'] : [])]));
  for (const k of drawn.keys()) if (!rows.has(k)) drawn.delete(k);
  showPieces();
  const todo = [...rows].filter(([k, p]) => drawn.get(k) !== fitKey(p)).sort((a, b) => (b[1].key === S.piece) - (a[1].key === S.piece));
  busy(todo.length ? 'Fitting' : '');
  for (const [k, p] of todo) {
    const key = fitKey(p), s = setting(p);
    try {
      const q = new URLSearchParams({outfit: s.outfit, model: s.model, mesh: s.mesh, who: s.who, fit: s.fit || '', adjust: JSON.stringify(s.adjust), pose: pose(), worn: JSON.stringify(under(p))});
      const data = await api('/api/fit.glb?' + q);
      if (my !== round) return;
      if (view) { S.pics.set(key, await view.put(k, data)); if (!pose()) S.faces.set(s.outfit + s.mesh, S.pics.get(key)); }
      drawn.set(k, key);
      if (my !== round) return;
      showPieces();
      drawPieces();
      drawSwaps();
    } catch (e) {
      if (my !== round) return;
      drawn.set(k, key);
      toast(`${p.name || p.piece}: ${e.message}`, 'bad');
    }
  }
  busy('');
  skinUnder();
  drawWardrobe();
  drawPictures();
  drawEffective();
}
// A Sims package or a Cyberpunk mod can hold ten tops. One is worn at a time: the chosen piece, else the first. A dress takes the place of both halves.
const HALVES = {'Full body': 'TB', Swimsuit: 'TB', 'Trousers, shorts or skirt': 'B', Leggings: 'B', Underwear: 'B', Top: 'T', Shirt: 'T', Jacket: 'T', 'Sweater or hoodie': 'T', Gilet: 'T', 'Bra or bikini top': 'T'};
function aside() {
  const out = new Set(), taken = new Set(), o = outfitInfo();
  if (!o?.closet) return out;
  const rows = pieceList();
  for (const p of [...rows.filter(p => p.key === S.piece), ...rows.filter(p => p.key !== S.piece && !S.hidden.has(spot(p)))]) {
    const at = HALVES[p.slot] ? [...HALVES[p.slot]] : [p.slot || p.key];
    if (p.key !== S.piece && at.some(k => taken.has(k))) out.add(p.key); else at.forEach(k => taken.add(k));
  }
  return out;
}
const worn = x => swapsOf(S.who).some(s => s.outfit !== x.outfit && s.fit === x.slot && eff(s.id).shows);       // another mod's piece is there already
const idle = (x, not) => { const s = swapFor(x); return x.key !== S.piece && (not.has(x.key) || !setOf(x.outfit).on || (s ? !eff(s.id).shows : !x.slot || worn(x))); };
function showPieces() {
  const p = S.piece && pieceOf(S.piece), me = p && spot(p), not = aside();
  const loose = new Set(pieceList().filter(x => idle(x, not)).map(spot));
  const her = who(), st = her && S.stage, stands = !!st && (st.real || [...st.on].some(k => st.skin.has(k)));
  const seen = k => k.startsWith('look|') ? false : S.only && me ? k === me : !S.hidden.has(k) && !loose.has(k);
  S.covers = new Set([...onStage()].filter(([k]) => seen(k)).flatMap(([, x]) => { const t = x.id ? x.fit || x.slot : x.slot; return half(t) ? [...half(t)] : t ? [t] : []; }));
  const made = !!her && S.batch === her.i && !st?.real && !(S.only && me) && !wornNow().some(x => covered(x.g));   // whole, in one file: a piece of the player's can't take a part of it away
  view?.lead(!stands && !made);
  $('#stage').dataset.name = (her && !isLook(her) ? her.n : Who(S.who)).split(' ')[0];
  view?.show(k => k === 'batch' ? made : made && k.startsWith('npc|') ? false : k === 'real' || k === 'real-hair' ? !!st?.real && !(S.only && me) : k.startsWith('npc|') ? !!st && !(S.only && me) && npcShows(k) : seen(k));
  if (st?.real) view?.parts('real', realShows);
  if (st && !made) {
    const real = st.real && Object.values(st.real.parts), dressed = new Set(S.covers);
    for (const {g, code} of wornNow()) if (!covered(g) && (st.on.has('npc|' + code) || real?.some(p => p.c === code))) for (const h of half(slotName(g.s))) dressed.add(h);
    view?.mannequin(h => her.k !== 'monster' && !dressed.has(h) && (h === 'B' || her.w === 'L'));
  }
  $('#v-lead').hidden = !her && !S.game?.six_ready;
  $('#v-pose').hidden = !!her;
  $('#v-lead').textContent = her ? (isLook(her) ? 'Plain body' : `Back to ${Who(S.who)}`) : `Real ${Who(S.who)}`;
  $('#stand-in').hidden = !her || stands || made || !!S.game?.ready;
  if (her) $('#stand-in b').textContent = `Connect your game to see ${her.n}`;
  $('#v-only').hidden = !p;
  const l = looks.on();                                                        // something of the barber's or the tattoo parlour's
  $('#v-look').hidden = !l;
  if (l) {
    const hats = new Set([...onStage()].filter(([, x]) => HEADWEAR.has(x.id ? x.fit || x.slot : x.slot)).map(([k]) => k));
    view.lead(l.lead);
    view.show(k => k.startsWith('look|') ? l.keys.has(k) : l.lead && k[0] === '[' && seen(k) && !hats.has(k));
    $('#v-look').innerHTML = `${icon('x', 's')}${esc(l.n)}`;
    for (const n of ['#v-pose', '#v-lead', '#v-only', '#stand-in']) $(n).hidden = true;
  }
  $('#v-only').setAttribute('aria-pressed', S.only);
  clearTimeout(skinSoon);
  if (!busyNow()) skinSoon = setTimeout(skinUnder, 250);
}
let skinSoon = 0;
const HEADWEAR = new Set(['Hair', 'Hat', 'Helmet', 'Mask', 'Headphones']);
const busyNow = () => !$('#stage-busy').hidden;
const theirs = p => p.icon && (p.variants?.length > 1 ? p.variants.find(v => v.id === p.variant)?.icon && theirIcon(p.outfit, p.mesh, p.variant) : theirIcon(p.outfit, p.mesh));
const theirIcon = (o, mesh, colour = '') => '/api/icon.webp?' + new URLSearchParams({outfit: o, mesh, ...(colour ? {colour} : {})});   // the mod's own picture of it
function drawPieces() {
  const o = outfitInfo(), has = !!S.st.outfits.length;
  $('#empty').hidden = has || !!who() || S.tab === 'looks';
  $('#tray').hidden = !has || S.tab === 'looks';
  if (!o) { $('#pieces').innerHTML = ''; return; }
  const opt = (rows, sel) => rows.map(r => `<option value="${esc(r.id)}" ${r.id === sel ? 'selected' : ''}>${esc(r.name)}</option>`).join('');
  $('#outfit-pick').innerHTML = `<select id="o-sel" aria-label="Outfit">${opt(S.st.outfits, S.outfit)}</select>`
    + (o.models.length > 1 ? `<select id="o-model" aria-label="Made for">${opt(o.models, o.model)}</select>` : '')
    + (o.variants.length > 1 ? `<select id="o-var" aria-label="Colour">${opt(o.variants, o.variant)}</select>` : '')
    + '<span id="o-tint" class="tint"></span>'
    + `<button type="button" class="round" data-do="remove-outfit" aria-label="Remove this outfit" title="Remove this outfit">${icon('trash-2')}</button>`;
  const shown = castOn() && onStage();
  const list = pieceList().filter(p => !p.body), not = aside(), hue = list.find(p => p.key === S.piece) || (list.length === 1 ? list[0] : null);
  if (hue?.variants?.length > 1) $('#o-tint').innerHTML = `<select id="o-col" data-mesh="${esc(hue.mesh)}" aria-label="Colour of ${esc(hue.name)}">${opt(hue.variants, hue.variant)}</select>`;
  $('#pieces').innerHTML = list.map(p => {
    const s = swapFor(p), pic = theirs(p) || S.pics.get(fitKey(p)) || S.faces.get(p.outfit + p.mesh), off = S.hidden.has(spot(p)) || (shown ? !shown.has(spot(p)) : idle(p, not));
    return `<div class="piece ${S.piece === p.key ? 'on' : ''} ${off ? 'off' : ''}" role="listitem"><button type="button" class="face" data-piece="${esc(p.key)}" aria-pressed="${S.piece === p.key}"><span class="pic">${pic ? `<img alt="" src="${pic}">` : icon('shirt')}</span>`
      + `<span class="cap"><b>${esc(p.name)}</b>${s ? `<span class="${eff(s.id).shows ? 'to' : eff(s.id).by ? 'lost' : ''}" title="${esc(s.gta)}">${eff(s.id).by ? 'loses ' : s.on ? 'on ' : 'off: '}${esc(s.gta)}</span>` : p.slot ? `<span>${esc(p.slot)}</span>` : '<span class="todo">Choose a slot</span>'}</span></button>`
      + `<button type="button" class="see" data-see="${esc(p.key)}" aria-label="${off ? 'Show' : 'Hide'} ${esc(p.name)}">${icon(off ? 'eye-off' : 'eye')}</button></div>`;
  }).join('');
  $('#auto').disabled = !list.some(p => p.slot && !swapFor(p));
}
async function openOutfit(id, again) {
  S.outfit = id;
  try { localStorage.setItem('v2g-outfit', id); } catch { /* not kept */ }
  if (again || !S.info.has(id)) {
    try { S.info.set(id, await api('/api/outfit?' + new URLSearchParams({id}))); S.st = await api('/api/state'); } catch (e) { S.info.delete(id); toast(e.message, 'bad'); }
  }
  if (S.piece && !pieceOf(S.piece)) S.piece = null;
  if (!outfitInfo()?.pieces.some(p => p.mesh === S.editPiece)) S.editPiece = null;
  draw();
  dress();
}
// change a mod's settings in this collection; colour and model need its pieces read again
let modWait = 0, modDue = null;
const setMod = guard(async (id, settings, soon, again) => {
  const m = setOf(id);
  for (const [k, v] of Object.entries(settings)) if (k === 'shapes' || k === 'materials' || k === 'colours') { m[k] = {...m[k], ...v}; for (const n in m[k]) if (m[k][n] === null) delete m[k][n]; } else m[k] = v;
  const send = async () => { S.st = await api('/api/mod', {id, settings}); if (again || 'variant' in settings || 'model' in settings || 'colours' in settings) await openOutfit(id, true); else { draw(); dress(); } };
  if (!soon) { await send(); return; }
  drawDock();
  clearTimeout(modWait);
  const last = modDue, keep = guard(async () => { if (!modOf(id)) return; S.st = await api('/api/mod', {id, settings: {shapes: m.shapes, materials: m.materials}}); drawDock(); drawPictures(); dress(); });
  modDue = {id, keep};
  modWait = setTimeout(() => { modDue = null; keep(); }, 260);
  if (last && last.id !== id) last.keep();                                     // another mod's change was still waiting
});
function selectPiece(key, go = true) {
  S.piece = S.piece === key && go ? null : key;
  S.only = false;
  const p = S.piece && pieceOf(S.piece);
  if (p) {
    const s = swapFor(p), i = s ? slotOf(s) : slotIndex(p.slot);
    if (i >= 0) { S.slot = i; S.q = ''; $('#q').value = ''; S.shown = PAGE; }
    S.garment = s ? s.garment : null;
    S.hidden.delete(spot(p));
  }
  draw();
  if (p) {
    dress().then(() => { if (S.piece === key) view?.focus(spot(p)); });
    if (view?.has(spot(p))) view.focus(spot(p));
  } else view?.look();
  $('#grid-wrap').scrollTop = 0;
}
function drawFit() {
  const p = S.piece && pieceOf(S.piece), el = $('#fit');
  el.hidden = !p;
  if (!p) return;
  S.fitSeen ||= !!swapFor(p);
  const s = setting(p), a = s.adjust, words = (v, u) => u === '%' ? Math.round(v * 100) + '%' : u === 'cm' ? (v * 100).toFixed(1) + ' cm' : u === 'mm' ? (v * 1000).toFixed(0) + ' mm' : v + '°';
  el.innerHTML = `<header><h3>${esc(p.name)}</h3><button type="button" class="round small" data-do="drop-hand" aria-label="Done">${icon('check')}</button></header>
    <label class="field">Fit it like<select data-fit><option value="">Just place it</option>${FITS.map(f => `<option ${f === s.fit ? 'selected' : ''}>${esc(f)}</option>`).join('')}</select></label>
    <label class="field" title="Which bones move it. Automatic keeps the weights of a file that is on the game's own bones, such as one you weighted in Blender, and takes the body's for everything else.">Moves with<select data-weights>${[['', 'Automatic'], ['file', 'The weights in the file'], ['body', 'The body under it']].map(([v, n]) => `<option value="${v}" ${v === (a.weights === 'auto' ? '' : a.weights || '') ? 'selected' : ''}>${n}</option>`).join('')}</select></label>`
    + '<div class="rows2">' + SLIDERS.map(([k, n, lo, hi, st, d, u]) => `<label class="row"><span>${n}</span><output>${words(a[k] ?? d, u)}</output><input type="range" data-a="${k}" min="${lo}" max="${hi}" step="${st}" value="${a[k] ?? d}"></label>`).join('')
    + `</div><div class="foot"><label class="check"><input type="checkbox" data-a="follow_body" ${a.follow_body === false ? '' : 'checked'}><span>Keep it out of the skin</span></label><label class="check" title="As the game does under its own clothes: skin that isn't drawn can't poke through"><input type="checkbox" data-a="hide_skin" ${a.hide_skin === false ? '' : 'checked'}><span>Hide the skin under it</span></label>
    <label class="check"><input type="checkbox" data-a="inside" ${a.inside === 'yes' ? 'checked' : ''}><span>Always show the inside</span></label>
    <button type="button" class="soft" data-do="reset-fit">${icon('rotate-ccw')}Reset the fit</button><button type="button" class="soft" data-do="vt-piece" data-key="${esc(p.key)}">${icon('pencil-ruler')}Edit in ViceTools</button></div>`;
  el._words = words;
}
let wait = 0, fitDue = null;
function changeFit(change) {
  const p = S.piece && pieceOf(S.piece);
  if (!p) return;
  const s = swapFor(p), now = setting(p), next = change({fit: now.fit, adjust: {...now.adjust}});
  if (s) Object.assign(s, next); else S.draft.set(S.who + p.key, next);
  clearTimeout(wait);
  const last = fitDue, key = s?.id || S.who + p.key, keep = guard(async () => {
    if (s && S.st.swaps.some(x => x.id === s.id)) {
      try { S.st = (await api('/api/swap', {id: s.id, ...next})).state; }
      catch (e) { if (!/isn't there any more/.test(e.message)) throw e; S.st = await api('/api/state'); draw(); }   // taken back in the same moment
    }
    drawDock();
    dress();
  });
  fitDue = {key, keep};
  wait = setTimeout(() => { fitDue = null; keep(); }, 220);
  if (last && last.key !== key) last.keep();                                   // another piece's was still waiting
}

// ---- swaps
const codes = s => { const g = byId(s.garment) || {id: s.garment, c: (s.items || []).map(c => [c])}; return hash(g); };
const put = guard(async (key, garment, quiet) => {
  const p = pieceOf(key), g = byId(garment);
  if (!p || !g) return;
  const old = swapFor(p), d = setting(p), her = castOn(), on = new Map(old?.garment === g.id ? old.wearers || [] : []);
  if (her && !isLook(her)) on.set(her.m, her.n);
  const r = await api('/api/swap', {...(old ? {id: old.id} : {}), ...d, wearers: [...on], garment: g.id, items: g.c.map(c => c[0]), gta: g.n, gta_model: g.m || '', slot: slotName(g.s), piece: p.name});
  S.st = r.state;
  const e = eff(r.swap.id), other = S.st.swaps.find(x => x.id === (e.by || e.over[0]));
  if (!quiet) { (other && e.by ? toast : done)(!other ? `${p.name} takes the place of ${g.n}.` : e.by ? `${other.piece} of ${modOf(other.outfit)?.name} is on ${g.n} too and wins. Raise this mod's priority to change that.` : `${p.name} takes the place of ${g.n}, over ${other.piece} of ${modOf(other.outfit)?.name}.`); S.garment = g.id; draw(); dress(); }
});
// A garment with a hood, or with loose cloth: the game goes on moving that by itself, whatever model has its place, and the hair rests on it.
const movesItself = g => !!g && /hood|poncho|cape|robe|gown|coatturnout|scarf/.test(`${g.m || g.gta_model || ''} ${g.n || g.gta || ''}`.toLowerCase());
const restless = () => S.st.swaps.filter(s => eff(s.id).shows && !(s.wearers || []).length && movesItself(s));
const settle = guard(async () => {                                             // those pieces to a plain garment of the same slot
  const used = new Set(), names = [];
  for (const s of restless()) {
    const i = slotIndex(s.slot), w = s.who === 'jason' ? 'J' : 'L';
    const g = W().garments.filter(x => x.w === w && x.s === i && x.m && !used.has(x.m) && !movesItself(x) && !S.st.swaps.some(o => o.who === s.who && (o.garment === x.id || o.gta_model === x.m)))
      .sort((a, b) => (b.k.split(':').length > 2) - (a.k.split(':').length > 2) || a.c.length - b.c.length || a.n.localeCompare(b.n))[0];
    if (!g) continue;
    used.add(g.m);
    S.st = (await api('/api/swap', {id: s.id, garment: g.id, items: g.c.map(c => c[0]), gta: g.n, gta_model: g.m, slot: slotName(g.s)})).state;
    names.push(`${s.piece} is on ${g.n} now`);
  }
  S.garment = null;
  draw();
  dress();
  if (names.length) done(`${names.join('. ')}. Install again to get it in the game.`); else toast('There is no plain garment left in that slot. Pick one yourself in the wardrobe.', 'bad');
});
function suggestion(p, used) {
  const i = slotIndex(p.slot), w = letter();
  const rows = W().garments.filter(g => g.w === w && inSlot(g, i) && !used.has(g.m || g.id) && !swapOn(g));
  const rank = g => { const t = (g.m || '').split('_')[0], n = (p.types || []).findIndex(x => t.startsWith(x)); return (movesItself(g) ? 100 : 0) + (p.slot === 'Hair' ? 30 * furry(g) : 0) + (n < 0 ? 50 : n) + (g.k.split(':').length > 2 ? 0 : 20); };                      // one the game's shops name, first
  return rows.sort((a, b) => rank(a) - rank(b) || a.c.length - b.c.length || a.n.localeCompare(b.n))[0];
}
const autoPlace = guard(async () => {
  if (castOn()) { await placeOnCharacter(); return; }
  const used = new Set(); let n = 0;
  for (const p of pieceList()) {
    if (p.body || !p.slot || swapFor(p)) continue;
    const g = suggestion(p, used);
    if (!g) continue;
    used.add(g.m || g.id);
    await put(p.key, g.id, true);
    n++;
  }
  draw();
  dress();
  if (n) done(`${plural(n, 'piece')} placed on ${Who(S.who)}. Change any of them in the wardrobe.`); else toast(`There is no garment left to use in those slots for ${Who(S.who)}.`, 'bad');
});
function drawSwaps() {
  const el = $('#swaps-p');
  if (el.hidden) return;
  const rows = S.st.swaps, ch = S.st.changes || [], DID = {on: ['plus', ''], moved: ['arrow-right-left', ''], changed: ['sliders-horizontal', ''], off: ['x', 'off'], 'switched off': ['eye-off', 'off'], 'switched on': ['eye', ''], settings: ['settings', '']};
  const what = c => `<div class="what ${DID[c.do][1]}">${icon(DID[c.do][0])}<b>${esc(c.piece)}</b><span>${c.do === 'on' ? `takes the place of ${esc(c.to)}` : c.do === 'moved' ? `goes to ${esc(c.to)}` : c.do === 'changed' ? 'fits or looks different' : c.do === 'off' ? `comes off ${esc(c.to)}` : c.do === 'settings' ? 'has other settings' : c.do}</span></div>`;
  el.innerHTML = (ch.length ? `<h4>${S.st.installed ? 'New since you installed' : 'Ready to install'}</h4>${ch.map(what).join('')}` : '') + (ch.length && rows.length ? '<h4>All swaps</h4>' : '') + (rows.length ? rows.map(s => {
    const pic = S.pics.get(fitKey(s)), g = byId(s.garment);
    return `<div class="swap ${eff(s.id).shows ? '' : 'offed'}"><span class="pic">${pic ? `<img alt="" src="${pic}">` : g ? drawing(g) : icon('shirt')}</span><div style="min-inline-size:0"><b>${esc(s.piece)}</b><span>${Who(s.who)}, ${esc(s.slot)}: in place of ${esc(s.gta)}</span>${codes(s)}${eff(s.id).by ? `<span class="lost">${esc(modOf(S.st.swaps.find(x => x.id === eff(s.id).by)?.outfit)?.name)} wins here</span>` : !setOf(s.outfit).on ? '<span class="lost">Its mod is off</span>' : ''}</div>
      <label class="check" title="Use this swap"><input type="checkbox" data-on="${s.id}" ${s.on ? 'checked' : ''} aria-label="Use ${esc(s.piece)}"></label><button type="button" class="round small" data-remove="${s.id}" aria-label="Remove ${esc(s.piece)}">${icon('trash-2')}</button></div>`;
  }).join('') : '<p class="none">Your swaps show here. Pick a piece of your outfit, then the GTA garment it replaces.</p>');
}
// ---- the way from an outfit to the game, along the top
let railWas = '';
function drawRail() {
  const st = S.st, i = st.installed, on = st.swaps.length, list = pieceList().filter(p => !p.body && p.slot), left = list.filter(p => !swapFor(p)).length;
  const STEPS = [['setup', 'Connect', !!(S.game?.ready && S.game.loader)], ['outfit', 'Outfit', !!st.outfits.length], ['place', left && on ? `Place (${left} left)` : 'Place', on > 0 && !left], ['fit', 'Fit', on > 0 && (S.fitSeen || !!i)], ['install', 'Install', !!i?.current && !(st.changes || []).length], ['play', 'Play', i?.seen?.state === 'read']];
  const now = STEPS.findIndex(x => !x[2]), key = STEPS.map(x => +x[2]).join('');
  $('#rail').innerHTML = STEPS.map(([k, n, ok], j) => `<li class="${ok ? 'past' : j === now ? 'now' : ''} ${railWas && ok && railWas[j] === '0' ? 'fresh' : ''}"><button type="button" data-step="${k}" ${j === now ? 'aria-current="step"' : ''}><i>${ok ? icon('check') : j + 1}</i><span>${n}</span></button></li>`).join('');
  railWas = key;
}
function goStep(k) {
  const list = pieceList().filter(p => !p.body), first = f => list.find(f);
  if (k === 'setup') openSetup();
  else if (k === 'outfit') browse();
  else if (k === 'place') { const p = first(x => x.slot && !swapFor(x)) || list[0]; if (!p) { toast('Bring an outfit in first.'); return; } setTab('wardrobe'); selectPiece(p.key); }
  else if (k === 'fit') { const p = first(swapFor) || list[0]; if (!p) { toast('Bring an outfit in first.'); return; } setTab('wardrobe'); if (S.piece !== p.key) selectPiece(p.key, false); view?.focus(spot(p), false); }
  else if (k === 'install') { if (S.st.swaps.length) install(); else toast('Place a piece on a garment first.'); }
  else if (S.st.installed) why(); else toast('Install first, then start GTA VI the way you always do.');
}
// ---- did the game read it? From the logs that the launcher and vicerpf's loader leave in the mods folder
const clock = t => new Date(t * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
const SEEN = {
  waiting: [() => 'Installed. Start GTA VI to see it.', ''],
  read: [x => `Your game read it at ${clock(x.when)}.`, ''],
  part: [x => `Your game read it at ${clock(x.when)}, without the pictures.`, 'bad'],
  elsewhere: [x => `${x.name} ran at ${clock(x.when)} without it.`, 'bad'],
  ignored: [x => `Your game ran at ${clock(x.when)} without it.`, 'bad'],
  empty: [x => `Your game ran at ${clock(x.when)} without it.`, 'bad'],
  refused: [() => 'The game could not open it.', 'bad'],
  late: [x => `Your game ran at ${clock(x.when)} without it.`, 'bad'],
  stopped: [() => 'The game stopped before it read it.', 'bad']};
const WEAR = {worn: ', worn the last time', owned: ', in the wardrobe', 'not owned': ', <span class="lost">not in the wardrobe yet</span>'};
function why() {
  const x = S.st.installed?.seen, on = S.st.swaps.filter(s => eff(s.id).shows), d = $('#job');
  if (!x || polling) return;
  const p = t => `<p>${t}</p>`, code = t => `<code>${esc(t || '')}</code>`, again = '<button type="button" class="soft" data-job="fix">Install again</button>';
  const [title, text, button] = {
    elsewhere: ['Your swaps are in the wrong folder', p(`You play with <b>${esc(x.name)}</b>, which takes its mods from ${code(x.mods)}`) + p(`Your swaps are in ${code(x.in)}. Nothing was loaded from there.`) + p('Close the game first. "Fix it" gets the mod loader into the right folder if it isn\'t there, installs your swaps there and takes the old copy out.'), '<button type="button" class="main" data-job="fix">Fix it</button>'],
    part: ['The clothes are there, their pictures are not', p('Your game got the shapes of your swaps, but not the file with their colours. So they show the colours of something else.') + p('JUNKYARD\'s helper left that file out. This version of JUNKYARD has put a corrected one there. <b>Close the game and start it again.</b> You don\'t have to install again.') + p('Seeing this a second time? Send a help report: Setup, "Copy a help report".'), ''],
    ignored: ['The launcher left the mod loader out', p(`Your launcher used ${code(x.in)}, but it didn't load <b>vicerpf_mods.dll</b> from it.`) + '<ul><li>Installed while the game was open? Close it and start it once more.</li><li>larp and builds made from it start without mods after a crash (Safe Mode). Close the game the normal way, then start it again.</li><li>larp-more-better: "Clean Session" must be off.</li><li>Nerr: turn on "Load local DLL and ASI mods" on its Mods page. darner: Kerosene\'s installer turns its mods on.</li><li>Some launchers have a second mods folder that comes first, and leave out what is in both. If you keep your other mods in another folder than this one, choose that folder in Setup, under "What runs your game", and install again.</li><li>The first CNF larp and GIMZZY\'s build load no DLL mods, so swaps can\'t show there.</li></ul>', again],
    empty: ['The mod loader found nothing to load', p(`It ran, but there is no changed game archive in ${code(x.in)}. Close the game and install again.`), again],
    refused: ['The game could not open the changed clothes', p('The mod loader doesn\'t know this version of the game. Get the newest vicerpf, choose it in Setup, then get the mod loader and install again.'), '<button type="button" class="soft" data-do="open-setup">Setup</button>'],
    late: ['Your launcher starts mods too late', p('It starts the game first and its mods after, as larp-more-better does. <b>vicerpf_mods.dll</b> is too late then, and no swap can show.') + (x.helper ? p('JUNKYARD has now put its own helper next to it, which does the job there. Close the game and start it again. You don\'t have to install again.') + p('Seeing this a second time? Send a help report: Setup, "Copy a help report".') : p('Close the game and install again. That also puts in JUNKYARD\'s helper, which does the job there.')), x.helper ? '' : again],
    stopped: ['The game stopped early', p('The mod loader ran, but the game closed before it opened its clothes. Start it once more. If it stops again, press "Undo in game" and send a help report (Setup).'), ''],
    read: ['The game has your swaps', (S.game?.alert === 'on' && S.game.menu === 'yes' ? p('In the game, open Kerosene\'s menu, then <b>Addons</b>, <b>JUNKYARD</b>, and press <b>Wear</b>. That puts them on.') : S.game?.alert === 'on' && S.game.menu === 'old' ? p('Your Kerosene is too old to put them on from its menu. Update it to 0.14.5 or newer, then look under Addons, JUNKYARD.') : '') + p('A swap changes how one garment of the game looks. You only see it while that very garment is worn:') + `<ul class="done-list">${on.map(s => `<li>${icon('shirt', 's')} <span>${Who(s.who)}: <b>${esc(s.gta)}</b>${WEAR[x.wear?.[s.items?.[0]]] || ''} ${codes(s)}</span></li>`).join('')}</ul>` + p('Don\'t own it? Find it by its name in Kerosene\'s Wardrobe, or add it with Save Garage by its hash.') + p('Already wearing it, and it still looks like the old one? Send a help report: Setup, "Copy a help report".'), ''],
  }[x.state] || [];
  if (!title) return;
  d.innerHTML = `<div class="dlg why"><header><h2 id="job-t">${title}</h2><button type="button" class="round" data-close aria-label="Close">${icon('x')}</button></header>${text}<div class="foot">${button || ''}<button type="button" class="${button ? 'soft' : 'main'}" data-close>${button ? 'Later' : 'OK'}</button></div></div>`;
  if (!d.open) d.showModal();
}
async function look() {                                                       // the game was started or closed in the meantime
  if (document.hidden || !S.st?.installed || polling) return;
  try { const x = await api('/api/seen'); if (x && x.state !== S.st.installed.seen?.state) { S.st.installed.seen = x; drawDock(); } } catch { /* next time */ }
}
addEventListener('focus', look);
setInterval(look, 20000);
function drawDock() {
  const on = S.st.swaps.filter(s => eff(s.id).shows), who = ['lucia', 'jason'].map(w => [w, on.filter(s => s.who === w).length]).filter(x => x[1]);
  const ch = S.st.changes || [], fresh_ = ch.length && !(S.st.installed?.current && !ch.length);
  $('#swaps-n').textContent = fresh_ ? `${plural(ch.length, 'change')} ready` : on.length ? plural(on.length, 'swap') : 'No swaps yet';
  $('#dock-sub').textContent = on.length ? who.map(([w, n]) => `${Who(w)} ${n}`).join(', ') + (fresh_ ? ` · ${plural(on.length, 'swap')} in all` : S.st.installed?.current ? ' · all in the game' : '') : 'Pick a piece, then a garment';
  if (S.changesWere !== undefined && ch.length > S.changesWere) { const d = $('#dock'); d.classList.remove('bump'); void d.offsetWidth; d.classList.add('bump'); }
  S.changesWere = ch.length;
  $('#dock').classList.toggle('pending', !!fresh_);
  $('#step-back').hidden = !S.st.undo;
  $('#all-back').hidden = ch.length < 2;
  const i = S.st.installed, there = i || S.game?.installed;
  const say = i?.current && SEEN[i.seen?.state], note = $('#dock-note');
  note.className = `dock-note ${say?.[1] || ''}`;
  const hoods = say?.[1] ? [] : restless();
  if (hoods.length) note.innerHTML = `${icon('info')}<span>${esc(hoods.map(s => s.piece).join(', '))} ${hoods.length === 1 ? 'is' : 'are'} on a garment with a hood or loose cloth. The game may still move that, and the hair with it.</span><button type="button" class="soft" data-do="settle">Move ${hoods.length === 1 ? 'it' : 'them'}</button>`;
  else if (say) { note.innerHTML = `${icon(say[1] ? 'triangle-alert' : i.seen.state === 'read' ? 'circle-check' : 'info')}<span>${esc(say[0](i.seen))}</span>${i.seen.state === 'waiting' ? '' : `<button type="button" class="soft" data-do="why">${say[1] ? 'Fix it' : 'Don\'t see it?'}</button>`}`; }
  else note.textContent = i ? (i.current ? `Installed: ${i.swaps.length === 1 ? '1 piece' : i.swaps.length + ' pieces'}.` : i.collection && i.collection !== collName() ? `"${i.collection}" is in your game. Install to switch to "${collName()}".` : i.refit ? 'Clothes fit, move and look better now. Press "Install again" to get that in the game.' : 'You changed something since the last install.') : on.length ? 'Not in your game yet.' : '';
  $('#undo').hidden = !there;
  $('#install').disabled = !on.length;
  $('#install').lastChild.textContent = !i ? 'Install in GTA VI' : fresh_ ? 'Install the changes' : 'Install again';
  drawRail();
}
// ---- ViceTools, the workshop beside this window
const toViceTools = guard(async what => {
  const plain = !what.what;
  const r = await api('/api/vicetools', what);
  toast(r.started ? 'ViceTools is opening in its own window.' : plain ? 'ViceTools is open already, in its own window.' : 'It is in the ViceTools window now.', 'good');
});
let newsSeen = 0;
async function fresh(news) {                                                    // ViceTools sent something
  if (!news || news.n === newsSeen) return;
  newsSeen = news.n;
  try { sessionStorage.setItem('v2g-news', String(news.n)); } catch { /* not kept */ }
  for (const id of news.ids) S.info.delete(id);
  S.st = await api('/api/state');
  const id = news.ids.at(-1);
  if (!modOf(id)) return;
  await openOutfit(id, true);
  const n = modSwaps(id).length;
  toast(`"${modOf(id).name}" came in from ViceTools. ${n ? 'It is on its garment.' : 'Place it on a garment.'}`, 'good');
}
const ping = async () => { try { fresh((await (await fetch(PING)).json()).news).catch(e => toast(e.message, 'bad')); } catch { gone(); } };
const removeSwap = guard(async id => {
  const s = S.st.swaps.find(x => x.id === id);
  if (s) { const p = {outfit: s.outfit, model: s.model || '', mesh: s.mesh}; S.draft.set(s.who + `${p.outfit}|${p.model}|${p.mesh}`, {fit: s.fit, adjust: s.adjust || {}}); }
  S.st = await api('/api/swap/remove', {id});
  draw();
  dress();
  if (s) done(`${s.piece} is off ${s.gta}.`);
});

// ---- the game's characters: what each one wears, shown from the player's own game, and swaps that show on them
const LEAD = {L: 'lucia', J: 'jason'}, KINDS = [['cast', 'Story'], ['people', 'NPCs'], ['looks', 'Outfits']];
const isLook = p => p.i.startsWith('look/');
const who = () => S.person && S.cast?.by.get(S.person);
const castOn = () => S.tab === 'people' ? who() || null : null;               // the Characters tab is about them; on the stage they stay in every tab
async function loadCast() {
  const [c] = await Promise.all([fetch('characters.json').then(r => r.json()), loadOthers()]);
  W().code = new Map([...W().garments, ...S.others].flatMap(g => g.c.map((x, i) => [x[0], {g, i}])));
  await addMade([c.people, c.looks]);
}
async function addMade(own = S.cast.own) {                                     // and everyone else that the batch made: the app's list has no name for most of them
  const r = S.lib?.renders, made = `${r?.folder}|${r?.characters}`;
  if (S.cast?.made === made) return;
  const more = (await api('/api/lib/more').catch(() => ({people: []}))).people.filter(p => !p.m.startsWith('player_'));
  const all = [...together(own[0], more, c => W().code.get(c)?.g.n), ...own[1]];
  for (const p of all) p.t ??= ` ${p.n} ${p.m || ''} ${p.g || ''} `.toLowerCase();
  S.cast = {own, made, all, by: new Map(all.map(p => [p.i, p]))};
}
function garmentOf(code, model) {                                              // a worn piece as a garment of the wardrobe, made up when it isn't in it
  const have = W().code.get(code);
  if (have) return have;
  const type = (model || '').split('_')[0], said = pieceName(model), slot = slotIndex(said?.s || 'Costume pieces');
  const near = type && (W().garments.concat(S.others).find(g => (g.m || '').split('_')[0] === type) || W().garments.find(g => g.s === slot));
  const g = prep([{n: said?.n || 'Unnamed piece', o: model || '', s: near ? near.s : slot, d: near ? near.d : 'costume', c: [code], w: letter(), m: model || undefined}], true)[0];
  W().othersById.set(g.id, g);
  W().code.set(code, {g, i: 0});
  return W().code.get(code);
}
function wornNow() {                                                          // [{g, i, code}] of the character's outfit on show
  const p = who();
  if (!p) return [];
  const r = S.stage?.id === p.i ? S.stage.r : null, codes = r ? r.outfits[r.outfit] : p.c.split(' ').filter(Boolean).map(c => c.slice(0, 8));
  const o = (p.models || '').split(' '), c = p.c.split(' ').filter(Boolean);           // what a batch noted of them
  return codes.map(code => ({...garmentOf(code, r?.models[code] || o[c.findIndex(x => x.startsWith(code))]), code}));
}
const half = p => HALVES[p] || '', OUTER = new Set(['Jacket', 'Sweater or hoodie', 'Gilet']);
const swapped = g => allOn(g).some(s => eff(s.id).shows);
function covered(g) {                                                         // is a garment of theirs out of sight: a piece took its place, or is tried on over it
  if (castOn()) {
    const p = S.piece && pieceOf(S.piece);
    return swapped(g) || !!(p && !swapFor(p) && (p.slot === slotName(g.s) || [...half(p.slot)].some(h => half(slotName(g.s)).includes(h))));      // the piece in hand is seen in its place
  }
  const t = slotName(g.s);
  return S.covers.has(t) || [...half(t)].some(h => S.covers.has(h));
}
function realShows(part) {                                                    // a part of the real person
  const p = S.stage.real.parts[part];
  if (!p || p.skin) return true;
  if (!p.c) return S.stage.real.same;                                          // an extra of that outfit; of another outfit only the person is used
  return wornNow().some(x => x.code === p.c) && !covered(garmentOf(p.c).g);
}
function npcShows(k) {                                                        // a part as vicerpf gives it
  if (!S.stage) return false;
  const real = S.stage.real, c = k.slice(4);
  if (S.stage.skin.has(k)) {
    if (!real) return true;
    const x = S.stage.r.parts.find(y => y.c === c);                            // the real skin is cut away under their own clothes: where those are gone, this fills it
    return /(^|_)(hand|feet)_/.test(x?.m || '') && wornNow().some(y => covered(y.g) || !Object.values(real.parts).some(q => q.c === y.code));
  }
  if (real && Object.values(real.parts).some(p => p.c === c)) return false;
  return !covered(garmentOf(c).g);
}
function leaveCharacter() { S.person = null; S.stage = null; S.batch = null; S.garment = null; fetching = ''; asking++; }
let asking = 0;
const showCharacter = guard(async (id, outfit = 0) => {
  const p = S.cast.by.get(id), my = ++asking, same = S.person === id;
  if (!p) return;
  S.person = id;
  S.worn = outfit;
  S.garment = null;
  if (!same) S.stage = null;                                                   // another outfit: the last one stays until the new one is here
  if (LEAD[p.w] !== S.who) setWho(LEAD[p.w]);
  draw();
  if (!same) $('#cast-one').scrollTop = 0;
  const made = showMade(p, outfit, my);
  if (!S.game?.ready) { dress(); view?.look(); await made; return; }
  const key = `${id}|${outfit}`;
  fetching = `Taking ${p.n} from your game${S.dressed.size ? '' : ' (the first one takes longer)'}`;
  busy('');
  try {
    let r = S.dressed.get(key);
    if (!r) {
      r = await api('/api/person', {id, outfit});
      if (r.busy) throw new Error('Wait until the task that is running is done, then pick the character again.');
      S.dressed.set(key, r);
    }
    if (my !== asking) return;
    const last = S.stage, kept = new Set(r.parts.filter(x => last?.on.has('npc|' + x.c) && last.r.parts.some(y => y.c === x.c && y.key === x.key)).map(x => 'npc|' + x.c));
    S.sixSays = '';
    S.stage = {id, r, on: kept, skin: new Set(r.parts.filter(x => x.skin).map(x => 'npc|' + x.c))};
    draw();
    dress();
    if (!same) view?.look();
    for (const x of [...r.parts].sort((a, b) => b.skin - a.skin)) {
      const have = !x.skin && garmentOf(x.c, r.models[x.c]), k = 'npc|' + x.c;
      if (S.stage.on.has(k)) continue;
      const data = await api('/api/garment.glb?' + new URLSearchParams({key: x.key, c: x.tone || have && have.g.c[have.i]?.[2] || ''}));
      if (my !== asking) return;
      S.stage.on.add(k);
      if (view) await view.put(k, data, x.skin ? x.m : '');
      if (my !== asking) return;
      showPieces();
    }
    if (S.game.six_ready && view) await showReal(p, r, my);
  } finally { if (my === asking) { fetching = ''; busy(''); drawCast(); } }
});
async function showMade(p, outfit, my) {                                     // the 3D model that a batch made of them: there at once, and without the game too
  if (S.batch !== p.i || outfit) S.batch = null;
  if (!view || outfit || S.batch || !S.lib?.people[p.m]) return;
  const data = await api('/api/lib/model.glb?' + new URLSearchParams({kind: 'people', id: p.m})).catch(() => null);
  if (!data || my !== asking || S.stage?.real) return;
  await view.real('batch', data, () => false);
  if (my !== asking) return;
  S.batch = p.i;
  showPieces();
}
async function showReal(p, r, my) {                                           // then the person as they really look, through SixNG
  fetching = `Adding ${isLook(p) ? Who(S.who) : p.n}'s real face, skin and hair`;
  busy('');
  const mine = S.stage, key = `real ${p.i}|${r.outfit}`;
  try {
    let x = S.dressed.get(key);
    if (!x) {
      x = await api('/api/person/real', {id: p.i, codes: r.outfits[r.outfit], files: r.files});
      if (x.none || x.busy) return;
      S.dressed.set(key, x);
    }
    if (my !== asking) return;
    const [one, hair] = await Promise.all([api('/api/person.glb?key=' + x.key), x.hair ? api('/api/person.glb?hair=1&key=' + x.key) : null]);
    if (my !== asking) return;
    for (const k of ['real', 'real-hair']) mine.on.add(k);
    await view.real('real', one, n => !!x.parts[n]?.skin);
    if (hair) await view.real('real-hair', hair, () => false);
    if (my !== asking) return;
    mine.real = x;
    mine.pics = new Map(Object.entries(x.parts).filter(([, q]) => q.c && !q.skin).map(([n, q]) => [q.c, view.portrait('real', n)]).filter(q => q[1]));
    if (x.tone) for (const y of r.parts) if (y.skin && /(^|_)(hand|feet)_/.test(y.m)) await view.put('npc|' + y.c, await api('/api/garment.glb?' + new URLSearchParams({key: y.key, c: x.tone})), y.m);
    showPieces();
    drawWardrobe();
  } catch (e) {
    if (my !== asking) return;
    S.sixSays = e.message;                                                      // the plain one stays on the stage
    drawCast();
  }
}
const placeOnCharacter = async () => {
  const p = who(), on = wornNow().map(x => x.g), used = new Set();
  let n = 0, left = 0, taken = 0;
  const todo = [];
  for (const x of pieceList()) {
    if (x.body || !x.slot) continue;
    if (swapFor(x)) { if (!on.some(g => g.id === swapFor(x).garment)) taken++; } else todo.push(x);
  }
  // first the same kind, then a jacket for a hoodie and a top for a bra, then anything on that half of the body
  const kin = (x, g) => { const a = half(x.slot), b = half(slotName(g.s)); return !!a && a === b; };
  const nearer = [(x, g) => slotName(g.s) === x.slot, (x, g) => kin(x, g) && OUTER.has(x.slot) === OUTER.has(slotName(g.s)), kin, (x, g) => half(x.slot).length > 1 && !!half(slotName(g.s))];
  for (const near of nearer) for (const x of [...todo]) {
    const g = on.find(g => !used.has(g.id) && !swapOn(g) && near(x, g));
    if (!g) continue;
    used.add(g.id);
    todo.splice(todo.indexOf(x), 1);
    await put(x.key, g.id, true);
    n++;
  }
  left = todo.length;
  draw();
  dress();
  const rest = [left && `${plural(left, 'piece')} had nothing to take the place of`, taken && `${plural(taken, 'piece')} ${taken === 1 ? 'is' : 'are'} on another garment already: copy the mod to use ${taken === 1 ? 'it' : 'them'} here too`].filter(Boolean).join('. ');
  toast(`${n ? `${plural(n, 'piece')} placed on what ${p.n} wears.` : `Nothing new to place on ${p.n}.`}${rest ? ` ${rest}.` : ''}`, n ? 'good' : '');
};
function castFound() {
  const q = S.cq.trim().toLowerCase(), n = /^#?\d+$/.test(q) ? +q.replace('#', '') : null, w = letter();
  if (!q) return S.cast.all.filter(p => p.w === w && (S.castKind === 'looks' ? isLook(p) : !isLook(p) && (S.castKind === 'people') === (p.k === 'people')));
  const rows = people(S.cast.all, q);
  return n === null ? rows : [...new Set([...S.cast.all.filter(p => p.x?.includes(n)), ...rows])];
}
function drawCastList() {
  if (!S.cast) return;                                                         // still on its way
  const rows = castFound(), q = S.cq.trim(), num = /^#?\d+$/.test(q) ? +q.replace('#', '') : null;
  $('#cast-kinds').innerHTML = KINDS.map(([k, n]) => `<button type="button" class="chip" data-kind="${k}" aria-pressed="${!q && S.castKind === k}">${n}</button>`).join('');
  let group = '';
  const about = p => isLook(p) ? (q ? `Outfit for ${Who(LEAD[p.w])}, ${p.g}` : '') : num !== null && p.x?.includes(num) ? `${Who(LEAD[p.w])}'s look ${num}` : p.k === 'monster' ? 'Creature' : p.u ? p.b : q && p.on && !p.t.includes(q.toLowerCase()) && p.on.includes(q.toLowerCase()) ? p.on.split(', ').find(x => x.includes(q.toLowerCase())) || '' : q ? `On ${Who(LEAD[p.w])}'s body` : '';
  $('#cast-list').innerHTML = rows.slice(0, S.castShown).map(p => {
    const head = !q && isLook(p) && p.g !== group ? `<h4>${esc(group = p.g)}</h4>` : '';
    return `${head}<div class="m-row ${p.i === S.person ? 'on' : ''}"><button type="button" data-person="${esc(p.i)}" aria-current="${p.i === S.person}">${avatar(p)}<span><b>${esc(p.n)}</b>${about(p) ? `<span>${esc(about(p))}</span>` : ''}</span></button></div>`;
  }).join('') + (rows.length > S.castShown ? `<button type="button" class="soft" id="cast-more">Show more of ${rows.length.toLocaleString()}</button>` : '')
    || `<p class="none">Nobody found for "${esc(q)}".</p>`;
}
const avatar = p => `<span class="avatar">${p.m && S.lib?.people[p.m] ? `<img loading="lazy" alt="" src="/api/lib/picture?${new URLSearchParams({kind: 'people', id: p.m})}">` : esc(p.n.replace(/[^\p{L} ]/gu, '').split(' ').filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase() || '?')}</span>`;
const library = async () => { try { S.lib = await api('/api/lib'); looks.refresh(); if (S.cast) await addMade(); if (S.tab === 'people' && S.cast) drawCastList(); } catch { /* the initials do */ } };                       // the pictures that "Render characters" made
const renders = guard(async () => {
  await library();
  const r = S.lib?.renders || {}, bat = S.st.system === 'windows' ? '"Render characters.bat" and "Render hairstyles.bat"' : '"Render characters" and "Render hairstyles"';
  const n = v => (v || 0).toLocaleString(), a = await askFor({title: '3D pictures of everyone', text: `${n(r.characters)} characters and ${n(r.hairstyles)} hairstyles are done${r.folder && (r.characters || r.hairstyles) ? `, in ${r.folder}` : ''}. ${bat} in the JUNKYARD folder make the rest: each one a 3D model and a picture, out of your own game with SixNG. They begin with Mandy and a few tests, stop after 12 hours at most, and go on where they were. You can use your PC meanwhile. Were they made by another copy of JUNKYARD? Choose its Renders folder, and they show here and in ViceTools, also while more are being made.`, ok: 'OK',
    buttons: (r.can ? '<button class="soft" value="characters">Start the characters</button><button class="soft" value="hairstyles">Start the hairstyles</button>' : '') + '<button class="soft" value="choose">Choose a Renders folder</button>'});
  if (a.did === 'characters' || a.did === 'hairstyles') { await api('/api/lib/render', {what: a.did}); toast('It runs in a window of its own.', 'good'); }
  if (a.did !== 'choose') return;
  const got = await api('/api/pick', {what: 'renders'});
  if (!got.path) return;
  const now = await api('/api/lib/bring', {folder: got.path});
  await library();
  toast(`${n(now.characters)} characters and ${n(now.hairstyles)} hairstyles are in.`, 'good');
});
function drawCast() {
  if (S.tab !== 'people') return;
  if (!S.cast) { $('#cast-list').innerHTML = '<p class="none"><span class="spin"></span></p>'; return; }
  const p = who(), el = $('#cast-one');
  if ($('#cast-list').dataset.for !== `${S.who}|${S.person}|${S.castKind}|${S.cq}`) { $('#cast-list').dataset.for = `${S.who}|${S.person}|${S.castKind}|${S.cq}`; drawCastList(); }
  if (!p) {
    el.innerHTML = `<div class="none"><p>Pick a character to see what they wear and put your own pieces on them. "Outfits" has ready-made ones for ${Who(S.who)}: the story's, modded looks and costumes.</p></div>`;
    return;
  }
  const r = S.stage?.id === p.i ? S.stage.r : null, on = wornNow(), o = modOf(S.outfit), x = p.x || [], keep = el.scrollTop, more = r?.outfits.length || 1;
  const facts = [isLook(p) ? `Outfit for ${Who(S.who)}, ${p.g}` : `Fits ${Who(S.who)}'s body`, p.u ? 'known only by its number in the game' : '', x.length ? `look ${x.slice(0, 6).join(', ')}${x.length > 6 ? ` and ${x.length - 6} more` : ''}` : ''].filter(Boolean).join(', ');
  const plain = r && !isLook(p) && r.parts.some(y => y.skin);
  el.innerHTML = `<header><h3>${esc(p.n)}</h3><p class="hint" style="margin:0">${esc(facts)}</p></header><div class="m-body">`
    + (!S.game?.ready ? `<div class="note" style="margin-block:0 .75rem">${icon('info')}<p>${S.lib?.people[p.m] ? `Connect your game in Setup to see your pieces on ${isLook(p) ? 'it' : esc(p.n)}.` : `Connect your game in Setup to see ${isLook(p) ? 'it' : esc(p.n)} in 3D.`} You can already place your pieces.</p></div>` : '')
    + (more > 1 ? `<h4 style="margin-block-start:0">Outfits <small>${more}</small></h4><div class="chips worn">${r.outfits.map((_, i) => `<button type="button" class="chip" data-worn="${i}" aria-pressed="${i === r.outfit}">${i + 1}</button>`).join('')}</div>` : '')
    + `<h4 ${more > 1 ? '' : 'style="margin-block-start:0"'}>${isLook(p) ? 'The outfit' : 'Wears'} <small>${on.length ? 'pick one to put your piece on it' : 'no clothes of the wardrobe'}</small></h4>
    <div class="grid" role="list">${on.map(y => tile(y.g, y.i, '', slotName(y.g.s))).join('')}</div>`
    + (o && on.length ? `<div class="btns" style="margin-block-start:.75rem"><button type="button" class="soft" id="cast-place">${icon('sparkles')}Put ${esc(o.name)} on ${isLook(p) ? 'this outfit' : esc(p.n)}</button></div>` : '')
    + (r && S.sixSays ? `<div class="note">${icon('info')}<p>${esc(S.sixSays)} This is the plain version, without the real face and hair.</p></div>` : '')
    + (plain && !S.stage.real && !S.game?.six_ready ? `<div class="note">${icon('info')}<p>The game shapes each person while it runs, so this is a plain face without most hair. SixNG, a free tool, can show ${esc(p.n)}'s real face, skin and hair. <button type="button" class="link" data-do="setup">Add it in Setup</button></p></div>` : '')
    + (r && !isLook(p) && !r.own ? '<p class="hint" style="margin-block-start:.75rem">Your game has no outfit file under this name, so a new piece may show the old garment\'s colours on them.</p>' : '') + '</div>';
  el.scrollTop = keep;
}

// ---- collections, mods, effective changes
const keep = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* not kept */ } }, kept = k => { try { const v = JSON.parse(localStorage.getItem(k) || '[]'); return Array.isArray(v) ? v : []; } catch { return []; } };
const collName = () => S.st.collections.find(c => c.id === S.st.collection)?.name || '';
function drawTabs() {
  for (const b of document.querySelectorAll('#side [data-tab]')) b.setAttribute('aria-current', b.dataset.tab === S.tab);
  for (const b of document.querySelectorAll('[data-go]')) b.setAttribute('aria-current', S.tab === 'people' && !S.cq && S.castKind === b.dataset.go);
  for (const b of document.querySelectorAll('[data-fold]')) b.setAttribute('aria-expanded', !S.folds.has(b.dataset.fold));
  for (const el of document.querySelectorAll('[data-wardrobe]')) el.hidden = S.tab !== 'wardrobe';
  $('#mods').hidden = S.tab !== 'mods';
  $('#cast').hidden = S.tab !== 'people';
  $('#effective').hidden = S.tab !== 'effective';
  looks.draw();
  $('#n-mods').textContent = S.st.outfits.length || '';
  const n = S.st.effective.filter(e => e.shows).length;
  $('#n-eff').textContent = n || '';
}
function setTab(t) {
  const was = !!castOn();
  S.tab = t;
  draw();
  if (t === 'people' && !S.cast) guard(loadCast)().then(draw);
  if (t === 'looks' && S.lib) library();
  if (was !== !!castOn()) { S.garment = null; draw(); dress(); }               // the same person, now in their own clothes or trying on the outfit
}
const looks = createLooks({api, say: toast, S, esc, icon, plural, Who, view: () => view, busy: t => { fetching = t; busy(''); }, shows: () => showPieces(),
  plain: async () => { if (S.pose) { S.pose = $('#v-pose').value = ''; $('#v-pose').classList.remove('on'); await loadBody(true); } }});
function drawColl() {
  $('#coll').innerHTML = `<label title="A collection is a full look: its own swaps, colours and settings">${icon('layers')}<select id="coll-sel" aria-label="Collection">${S.st.collections.map(c => `<option value="${c.id}" ${c.id === S.st.collection ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></label>
    <button type="button" class="round" data-coll="menu" aria-label="Change collections" title="New, copy, rename, delete">${icon('plus')}</button>`;
}
function askFor({title, text = '', label = '', value = '', ok = 'OK', buttons = '', show = false}) {   // a small question; resolves to the button pressed ('' for none) and the text
  const d = $('#ask');
  d.innerHTML = `<form method="dialog" class="dlg"><header><h2 id="ask-t">${esc(title)}</h2><button type="button" class="round" data-close aria-label="Close">${icon('x')}</button></header>
    ${show ? `<textarea readonly rows="14">${esc(text)}</textarea>` : text ? `<p>${esc(text)}</p>` : ''}${label ? `<label class="field">${esc(label)}<input type="text" name="v" value="${esc(value)}" maxlength="60" autocomplete="off"></label>` : ''}
    <div class="foot">${buttons}${show ? '' : `<button class="main" value="ok">${esc(ok)}</button>`}</div></form>`;
  d.returnValue = '';
  d.showModal();
  $('input, textarea', d)?.select();
  return new Promise(r => { d.addEventListener('close', () => r({did: d.returnValue, text: $('input', d)?.value.trim() || ''}), {once: true}); });
}
const collection = guard(async body => {
  S.st = await api('/api/collection', body);
  S.draft.clear();
  S.garment = null;
  S.info.clear();                                                               // another collection can use other colours and models
  if (S.outfit) await openOutfit(S.outfit, true); else { draw(); dress(); }
});
async function collMenu() {
  const got = await askFor({title: 'Collections', text: `A collection is a full look: which mods are on, their colours and dyes, and what each piece replaces. "${collName()}" is in use.`, label: 'Name', value: collName(), ok: 'Rename',
    buttons: `<button type="button" class="soft" data-ask="pack">${icon('package')}Save as a pack</button><button type="button" class="soft" data-ask="new">${icon('plus')}New, empty</button><button type="button" class="soft" data-ask="copy">${icon('copy')}Copy of this one</button>${S.st.collections.length > 1 ? `<button type="button" class="soft danger" data-ask="delete">${icon('trash-2')}Delete</button>` : ''}`});
  const name = got.text === collName() ? '' : got.text;
  if (got.did === 'delete') { if (confirm(`Delete the collection "${collName()}"? The mods themselves stay.`)) collection({do: 'delete'}); }
  else if (got.did === 'pack') packs.make('collection');
  else if (got.did === 'new' || got.did === 'copy') collection({do: got.did, name});
  else if (got.did === 'ok' && name) collection({do: 'rename', name});
}

const SUBTABS = [['settings', 'Settings'], ['edit', 'Edit'], ['options', 'Options'], ['items', 'Changes'], ['conflicts', 'Conflicts'], ['about', 'About']];
const modSwaps = id => S.st.swaps.filter(s => s.outfit === id);
const clashes = id => modSwaps(id).filter(s => eff(s.id).by || eff(s.id).over.length);
function drawMods() {
  if (S.tab !== 'mods') return;
  const el = $('#mods'), list = S.st.outfits;
  if (!list.length) { el.innerHTML = `<div class="none"><p>Each outfit you import is a mod. Switch mods on and off, give them a priority, and change their options here.</p><button type="button" class="main" data-do="browse">${icon('upload')}Import an outfit or a pack</button></div>`; return; }
  const keep = $('.m-detail', el)?.scrollTop || 0, folders = new Map();
  for (const o of [...list].sort((a, b) => (a.folder || '').localeCompare(b.folder || '') || a.name.localeCompare(b.name))) { const f = o.folder || ''; if (!folders.has(f)) folders.set(f, []); folders.get(f).push(o); }
  const row = o => `<div class="m-row ${o.id === S.outfit ? 'on' : ''} ${o.set.on ? '' : 'offed'}"><label class="check"><input type="checkbox" data-mod-on="${o.id}" ${o.set.on ? 'checked' : ''} aria-label="Use ${esc(o.name)}"></label>
    <button type="button" data-mod="${o.id}" aria-current="${o.id === S.outfit}"><b>${esc(o.name)}</b><span>${o.missing ? '<em class="lost">File not found</em>' : plural(modSwaps(o.id).length, 'swap')}${o.set.priority ? `, priority ${o.set.priority}` : ''}${clashes(o.id).length ? ' <em class="clash">conflict</em>' : ''}</span></button></div>`;
  const o = modOf(S.outfit);
  el.innerHTML = `<div class="m-list">${[...folders].map(([f, l]) => (f ? `<h4>${icon('folder', 's')}${esc(f)}</h4>` : '') + l.map(row).join('')).join('')}<div class="btns"><button type="button" class="soft" data-do="browse">${icon('plus')}Import</button><button type="button" class="soft" data-pk="make" title="Put several mods, or this whole look, in one file">${icon('package')}Save a pack</button></div></div>
    <div class="m-detail">${o ? `<header><h3>${esc(o.name)}</h3></header><div class="subtabs" role="tablist">${SUBTABS.map(([k, n]) => `<button type="button" role="tab" data-sub="${k}" aria-selected="${S.sub === k}">${n}${k === 'items' ? ` <small>${modSwaps(o.id).length || ''}</small>` : k === 'conflicts' && clashes(o.id).length ? ` <small class="clash">${clashes(o.id).length}</small>` : ''}</button>`).join('')}</div><div class="m-body">${modBody(o)}</div>` : '<p class="none">Pick a mod.</p>'}</div>`;
  $('.m-detail', el).scrollTop = keep;
}
function modBody(o) {
  const i = S.info.get(o.id), m = o.set;
  if (S.sub === 'items') return itemRows(modSwaps(o.id), false) || '<p class="none">This mod changes nothing yet. Place its pieces in the wardrobe, or press "Place all for me".</p>';
  if (S.sub === 'conflicts') {
    const rows = clashes(o.id);
    return rows.length ? `<p class="hint">Two mods want the same garment. The higher priority shows; with the same priority, the one placed last.</p>` + rows.map(s => {
      const e = eff(s.id), others = (e.by ? [e.by] : e.over).map(id => S.st.swaps.find(x => x.id === id)).filter(Boolean);
      return `<div class="opt"><div style="flex:1;min-inline-size:0"><b>${esc(s.gta)}</b><p>${e.by ? `<em class="lost">${esc(others[0]?.piece)}</em> of ${esc(modOf(others[0]?.outfit)?.name)} wins over ${esc(s.piece)}` : `<em class="won">${esc(s.piece)}</em> wins over ${others.map(x => `${esc(x.piece)} of ${esc(modOf(x.outfit)?.name)}`).join(', ')}`}</p></div>
        <button type="button" class="soft" data-win="${s.id}">${icon(e.by ? 'arrow-up' : 'arrow-down')}${e.by ? 'Make this one win' : 'Let the other win'}</button></div>`;
    }).join('') : '<p class="none">No conflicts. No other mod changes the same garments.</p>';
  }
  if (S.sub === 'options') return packs.editor(o);
  if (S.sub === 'about') return `<div class="form"><label class="field">Name<input type="text" data-about="name" value="${esc(o.name)}" maxlength="120"></label><label class="field">Folder<input type="text" data-about="folder" value="${esc(o.folder)}" maxlength="60" placeholder="None" list="folders"><datalist id="folders">${[...new Set(S.st.outfits.map(x => x.folder).filter(Boolean))].map(f => `<option value="${esc(f)}">`).join('')}</datalist></label>
    <label class="field">Made by<input type="text" data-about="author" value="${esc(o.author)}" maxlength="80"></label><label class="field">Version<input type="text" data-about="modversion" value="${esc(o.modversion)}" maxlength="20"></label><label class="field wide">Notes<textarea data-about="note" rows="3" maxlength="2000">${esc(o.note)}</textarea></label></div>
    <p class="hint">File: ${esc(o.path)}</p>
    <h4>Mod pack</h4><p class="hint">A pack keeps this mod's swaps, fit, colours, sliders, dyes and options in one file, to back up or to share.</p>
    <div class="btns"><button type="button" class="soft" data-pk="make-mod">${icon('package')}Save it as a pack</button><button type="button" class="soft" data-mod-copy="${o.id}">${icon('copy')}Copy this mod</button><button type="button" class="soft danger" data-do="remove-outfit">${icon('trash-2')}Remove</button></div>`;
  if (!i) return o.missing ? `<div class="note bad">${icon('triangle-alert')}<p>The file isn't at ${esc(o.path)} any more. Put it back there, or import it again.</p></div>` : '<p class="none"><span class="spin"></span></p>';
  const pieces = pieceList().filter(p => !p.body);
  if (S.sub === 'edit') {
    const p = pieces.find(x => x.mesh === S.editPiece) || pieces[0];
    if (!p) return '<p class="none">No piece to edit.</p>';
    S.editPiece = p.mesh;
    const save = q => new URLSearchParams({outfit: o.id, ...q});
    return `<div class="chips">${pieces.map(x => `<button type="button" class="chip" data-edit-piece="${esc(x.mesh)}" aria-pressed="${x === p}">${esc(x.name)}</button>`).join('')}</div>`
      + p.materials.map(t => {
        const e = m.materials[t.name] || {}, q = {outfit: o.id, mesh: p.mesh, material: t.name};
        return `<div class="mat ${e.hide ? 'offed' : ''}" data-mat="${esc(t.name)}"><img alt="" loading="lazy" src="/api/material.png?${save({mesh: p.mesh, material: t.name, side: 160, edited: 1, v: JSON.stringify([p.variant, e])})}"><div class="mat-b"><header><b>${esc(t.name)}</b><span class="mute">${t.paints?.length > 1 ? `${t.paints.length} paints` : t.plain ? 'plain colour' : t.side ? t.side + ' px' : 'picture'}${t.clear ? ', see-through' : ''}</span></header>
          <div class="dye"><label class="check"><input type="checkbox" data-dye ${e.dye ? 'checked' : ''}><span>Dye</span></label><input type="color" data-dye-c value="${e.dye || t.colour}" ${e.dye ? '' : 'disabled'} aria-label="Dye colour"><input type="range" data-dye-a min="0" max="1" step="0.05" value="${e.amount ?? 1}" ${e.dye ? '' : 'disabled'} aria-label="Dye strength"></div>
          <div class="dye"><span>Brightness</span><input type="range" data-light min="-1" max="1" step="0.05" value="${e.light ?? 0}" aria-label="Brightness"></div>
          ${t.paints?.length ? `<div class="paints">${t.paints.map(x => `<label><input type="color" data-paint="${esc(x.id)}" value="${esc(e.paints?.[x.id] || x.colour)}" aria-label="Colour of the ${esc(x.name)}"><span>${esc(x.name[0].toUpperCase() + x.name.slice(1))} <small>${x.share < 0.01 ? 'under 1' : Math.round(x.share * 100)}%</small></span></label>`).join('')}</div>` : ''}
          <div class="btns"><label class="check"><input type="checkbox" data-hide ${e.hide ? 'checked' : ''}><span>Hide</span></label><button type="button" class="soft" data-pic="${esc(t.name)}">${icon('image')}${e.picture ? 'Another picture' : 'Replace picture'}</button><a class="soft" download href="/api/material.png?${save({mesh: p.mesh, material: t.name, save: 1})}">${icon('file-down')}Save picture</a>${Object.keys(e).length ? `<button type="button" class="soft" data-mat-reset="${esc(t.name)}">${icon('rotate-ccw')}Original</button>` : ''}</div></div></div>`;
      }).join('')
      + (p.says || []).map(x => `<p class="hint">${esc(x)}</p>`).join('')
      + `<h4>In ViceTools</h4><p class="hint">Shape it, cut it, paint on it, add options. What you change there comes back here by itself.</p><button type="button" class="soft" data-do="vt-piece" data-key="${esc(p.key)}">${icon('pencil-ruler')}Edit ${esc(p.name)} in ViceTools</button>
      <h4>In Blender</h4><p class="hint">Saves the original model with its bones, sliders and pictures. Change it in Blender, export it as .glb and import it here as a mod of its own.</p>
      <div class="btns"><a class="soft" download href="/api/model.glb?${save({mesh: p.mesh})}">${icon('file-down')}Save ${esc(p.name)}</a><a class="soft" download href="/api/model.glb?${save({})}">${icon('file-down')}Save every piece</a></div>
      <p class="hint">To set the weights yourself: this saves the piece as it fits now, on ${Who(S.who)}'s body and the game's own bones. Paint the weights in Blender, export it as .glb and import it here. Your weights stay.</p>
      <div class="btns"><button type="button" class="soft" data-do="on-bones" data-key="${esc(p.key)}">${icon('file-down')}Save ${esc(p.name)} on ${Who(S.who)}'s bones</button></div>`;
  }
  const shapes = new Map();
  for (const p of pieces) for (const h of p.shapes || []) { const x = shapes.get(h.name) || {start: h.start, on: []}; x.on.push(p.name); shapes.set(h.name, x); }
  const radio = (k, rows, sel) => `<div class="chips">${rows.map(r => `<button type="button" class="chip" role="radio" data-choose="${k}" data-v="${esc(r.id)}" aria-checked="${r.id === sel}" aria-pressed="${r.id === sel}">${esc(r.name)}</button>`).join('')}</div>`;
  return `<div class="opt"><label class="check"><input type="checkbox" data-mod-on="${o.id}" ${m.on ? 'checked' : ''}><span>Use this mod in "${esc(collName())}"</span></label><span class="grow"></span><label class="prio">Priority <input type="number" data-prio="${o.id}" value="${m.priority}" min="-999" max="999" step="1"></label></div>
    ${packs.groupTiles(o)}
    ${i.variants.length > 1 ? `<h4>Colour <small>one of ${i.variants.length}</small></h4>${radio('variant', i.variants, i.variant)}` : ''}
    ${i.models.length > 1 ? `<h4>Made for <small>${i.closet === 'sims' ? 'the Sims who wear it' : i.closet ? 'V, as a woman or a man' : `pick the avatar nearest to ${Who(S.who)}`}</small></h4>${radio('model', i.models, i.model)}` : ''}
    ${pieces.filter(p => p.variants?.length > 1).map(p => `<h4>${pieces.length > 1 ? esc(p.name) : 'Colour'} <small>${pieces.length > 1 ? 'colour, ' : ''}one of ${p.variants.length}</small></h4><div class="chips" role="radiogroup" aria-label="Colour of ${esc(p.name)}">${p.variants.map(v => `<button type="button" class="chip" role="radio" data-tint="${esc(v.id)}" data-mesh="${esc(p.mesh)}" aria-checked="${v.id === p.variant}" aria-pressed="${v.id === p.variant}">${v.icon ? `<img class="chip-pic" alt="" loading="lazy" src="${esc(theirIcon(i.id, p.mesh, v.id))}">` : v.colour ? `<i class="dot-c" style="background:${esc(v.colour)}"></i>` : ''}${esc(v.name)}</button>`).join('')}</div>`).join('')}
    <h4>Pieces <small>on ${Who(S.who)}</small></h4>${pieces.map(p => { const s = swapFor(p); return `<div class="opt"><label class="check"><input type="checkbox" ${s ? `data-on="${s.id}" ${s.on ? 'checked' : ''}` : 'disabled'} aria-label="Use ${esc(p.name)}"></label><div style="flex:1;min-inline-size:0"><b>${esc(p.name)}</b><p>${p.problem ? `<em class="lost">${esc(p.problem)}</em>` : s ? `${esc(s.slot)}: in place of ${esc(s.gta)}${eff(s.id).by ? ' <em class="lost">(another mod wins)</em>' : ''}` : p.slot ? `Goes to ${esc(p.slot)}, not placed yet` : 'Choose a garment for it'}</p></div><button type="button" class="soft" data-place="${esc(p.key)}">${s ? 'Move' : 'Place'}</button></div>`; }).join('')}${i.left_out ? `<p class="hint">${esc(i.left_out)}</p>` : ''}${i.closet === 'cyber' ? '<p class="hint">From a Cyberpunk 2077 mod. Its maker\'s permissions on Nexus Mods still count, and CD Projekt Red asks to be asked before anything goes into another game. Check both before you share what you make from it.</p>' : ''}
    ${shapes.size ? `<h4>Shape <small>sliders the outfit's maker built in</small></h4>${[...shapes].map(([n, x]) => { const v = m.shapes[n] ?? x.start; return `<label class="row"><span>${esc(n.replace(/[_.]+/g, ' '))} <small>${esc(x.on.join(', '))}</small></span><output>${Math.round(v * 100)}%</output><input type="range" data-shape="${esc(n)}" min="0" max="1" step="0.01" value="${v}"></label>`; }).join('')}` : ''}`;
}
function itemRows(rows, mods) {
  return rows.map(s => {
    const g = byId(s.garment), e = eff(s.id), pic = S.pics.get(fitKey(s));
    return `<div class="item ${e.shows ? '' : 'offed'}"><span class="pic">${g ? drawing(g) : icon('shirt')}</span>${icon('chevron-right', 's')}<span class="pic">${pic ? `<img alt="" src="${pic}">` : icon('package')}</span><div style="flex:1;min-inline-size:0"><b>${esc(s.gta)}</b>${codes(s)}<p>${Who(s.who)}, ${esc(s.slot)}: now ${esc(s.piece)}${mods ? ` <span class="mute">from ${esc(modOf(s.outfit)?.name)}</span>` : ''}${e.by ? ` <em class="lost">but ${esc(modOf(S.st.swaps.find(x => x.id === e.by)?.outfit)?.name)} wins</em>` : !e.shows ? ' <em class="lost">off</em>' : ''}</p></div><button type="button" class="soft" data-goto="${s.id}">Show</button></div>`;
  }).join('');
}
function drawEffective() {
  if (S.tab !== 'effective') return;
  const on = S.st.swaps.filter(s => eff(s.id).shows), lost = S.st.swaps.filter(s => !eff(s.id).shows);
  $('#effective').innerHTML = `<p class="hint">What your game gets when you install "${esc(collName())}": every garment that changes, and the mod that changes it.</p>${itemRows(on, true) || '<p class="none">Nothing changes yet.</p>'}${lost.length ? `<h4>Not in the game</h4>${itemRows(lost, true)}` : ''}`;
}
function drawPictures() {                                                      // new pictures without drawing the open controls again
  if (S.tab !== 'mods' || S.sub !== 'edit') return;
  const m = setOf(S.outfit), p = outfitInfo()?.pieces.find(x => x.mesh === S.editPiece);
  for (const el of document.querySelectorAll('.mat')) {
    const n = el.dataset.mat, src = '/api/material.png?' + new URLSearchParams({outfit: S.outfit, mesh: p?.mesh || '', material: n, side: 160, edited: 1, v: JSON.stringify([pieceList().find(x => x.mesh === p?.mesh)?.variant, m.materials[n] || {}])}), img = $('img', el);
    if (img.getAttribute('src') !== src) img.src = src;
  }
}
const editMat = (n, change, soon) => { const e = {...(setOf(S.outfit).materials[n] || {}), ...change}; for (const k in e) if (e[k] === undefined || e[k] === false || (k === 'light' && !e[k])) delete e[k]; if (!e.dye) delete e.amount; setMod(S.outfit, {materials: {[n]: Object.keys(e).length ? e : null}}, soon); };

function modClick(b, d) {
  if (packs.click(d)) { /* done there */ }
  else if (d.tab) setTab(d.tab);
  else if (d.sub) { S.sub = d.sub; drawMods(); $('.m-detail').scrollTop = 0; }
  else if (d.coll) collMenu();
  else if (d.ask) $('#ask').close(d.ask);
  else if (d.mod) { S.piece = null; S.editPiece = null; openOutfit(d.mod); }
  else if (d.option) { const o = modOf(S.outfit), g = o?.groups?.find(x => x.name === d.group); if (!g) return; const on = picked(o, g), now = g.type === 'many' ? (on.includes(d.option) ? on.filter(x => x !== d.option) : [...on, d.option]) : [d.option], x = g.options.find(y => y.name === d.option); setMod(S.outfit, {options: {...setOf(S.outfit).options, [g.name]: now}}, false, !!(x?.variant || x?.colours)); }
  else if (d.choose) setMod(S.outfit, d.choose === 'model' ? {model: d.v, variant: ''} : {variant: d.v});
  else if (d.tint) setMod(S.outfit, {colours: {[d.mesh]: d.tint}});
  else if (d.editPiece) { S.editPiece = d.editPiece; drawMods(); }
  else if (d.place) { setTab('wardrobe'); selectPiece(d.place, false); }
  else if (d.goto) { const s = S.st.swaps.find(x => x.id === d.goto); if (s) (async () => { if (s.who !== S.who) setWho(s.who); if (S.outfit !== s.outfit) await openOutfit(s.outfit); setTab('wardrobe'); selectPiece(`${s.outfit}|${s.model || ''}|${s.mesh}`, false); })(); }
  else if (d.win) { const s = S.st.swaps.find(x => x.id === d.win); if (!s) return; const e = eff(s.id), o = (e.by ? [e.by] : e.over).map(id => setOf(S.st.swaps.find(x => x.id === id)?.outfit).priority); setMod(s.outfit, {priority: e.by ? Math.max(...o) + 1 : Math.min(...o) - 1}); }
  else if (d.modCopy) guard(async () => { const r = await api('/api/mod/copy', {id: d.modCopy}); S.st = r.state; await openOutfit(r.id); toast('Copied. Give the copy another colour and other garments.', 'good'); })();
  else if (d.pic) choosePicture(d.pic);
  else if (d.matReset) setMod(S.outfit, {materials: {[d.matReset]: null}});
  else return false;
  return true;
}
function modChange(t) {
  const d = t.dataset, mat = t.closest('.mat')?.dataset.mat;
  if (t.id === 'coll-sel') collection({do: 'use', id: t.value});
  else if (d.modOn) setMod(d.modOn, {on: t.checked});
  else if (d.prio) setMod(d.prio, {priority: Math.round(+t.value) || 0});
  else if (d.about) guard(async () => { S.st = await api('/api/mod', {id: S.outfit, [d.about]: t.value}); draw(); })();
  else if (packs.change(t)) { /* done there */ }
  else if (mat && 'dye' in d) editMat(mat, {dye: t.checked ? $('[data-dye-c]', t.closest('.mat')).value : undefined, amount: t.checked ? 1 : undefined});
  else if (mat && 'hide' in d) editMat(mat, {hide: t.checked || undefined});
  else if (t.id === 'pic-file') { const f = t.files[0]; t.value = ''; if (f && S.picFor) sendPicture(f); }
  else return ['dyeC', 'dyeA', 'light', 'shape', 'paint'].some(k => k in d);                    // `input` had those already
  return true;
}
function modInput(t) {
  const d = t.dataset, mat = t.closest('.mat')?.dataset.mat;
  if (mat && d.paint) editMat(mat, {paints: {...(setOf(S.outfit).materials[mat]?.paints || {}), [d.paint]: t.value}}, true);
  else if (mat && 'dyeC' in d) editMat(mat, {dye: t.value}, true);
  else if (mat && 'dyeA' in d) editMat(mat, {amount: +t.value}, true);
  else if (mat && 'light' in d) editMat(mat, {light: Math.abs(+t.value) < 0.04 ? undefined : +t.value}, true);
  else if (d.shape) { t.previousElementSibling.textContent = Math.round(t.value * 100) + '%'; setMod(S.outfit, {shapes: {[d.shape]: +t.value}}, true); }
  else return d.prio || d.about || 'dye' in d || 'hide' in d || t.closest('#ask');
  return true;
}
const choosePicture = guard(async n => {
  S.picFor = n;
  const got = await api('/api/pick', {what: 'picture'}).catch(() => null);
  if (!got) { $('#pic-file').click(); return; }
  if (got.path) editMat(n, {picture: (await api('/api/picture', {path: got.path})).picture});
});
const newBatch = () => [...crypto.getRandomValues(new Uint8Array(6))].map(b => b.toString(16).padStart(2, '0')).join('');
const sendPicture = guard(async f => {
  const batch = newBatch();
  await api('/api/upload?' + new URLSearchParams({batch, name: f.name}), f, true);
  editMat(S.picFor, {picture: (await api('/api/picture', {batch})).picture});
});

// ---- the game: setup, install, undo
function drawPill() {
  const g = S.game, el = $('#game-pill'), dot = $('.dot', el), t = $('span', el);
  dot.className = 'dot ' + (!g ? '' : g.ready ? (g.loader ? 'ok' : 'wait') : 'wait');
  t.textContent = !g ? 'Checking your game' : g.ready ? (g.loader ? 'Game connected' : 'One step left') : 'Connect your game';
}
const loadStatus = guard(async fresh => {
  S.game = await api('/api/status' + (fresh ? '?fresh' : ''));
  await loadReal().catch(() => { real.on = false; });
  if (fresh) { shelf.clear(); S.dressed.clear(); }                             // another game, or another version of it
  if (S.game.ready && who() && !S.stage) showCharacter(S.person, S.worn);
  $('#photos').disabled = !S.game.ready;
  $('#photos').closest('label').title = S.game.ready ? '' : 'Connect your game first';
  wantPhotos();
  drawPill();
  drawDock();
  if ($('#setup').open) drawSetup();
});
const GITHUB = 'https://github.com/Yujisuru/JUNKYARD-----ViceTools';
const SYSTEMS = {
  windows: {name: 'Windows', pc: 'PC', get: '', six: 'sixng.exe', where: '', update: 'Update gets the newest JUNKYARD and ViceTools straight from GitHub, and asks before it changes anything. "Update JUNKYARD.bat" in the app\'s folder does the same.', exe: n => n + '.exe'},
  linux: {name: 'Linux', pc: 'PC', get: ' for Linux', six: 'sixng', where: 'It looks in the Wine and Proton prefixes of Steam, Lutris, Heroic, Bottles and umu. You can choose a whole prefix too. PengVIn can\'t load these mods. ', update: 'Update gets the newest JUNKYARD and ViceTools straight from GitHub, and asks before it changes anything. "Update JUNKYARD" in the app\'s folder does the same.', exe: n => n},
  mac: {name: 'macOS', pc: 'Mac', get: ' for macOS', six: 'SixNG.app', where: 'For WinMac, choose the folder with winmac.exe (inside its target folder), and start it with WINMAC_MODS=1. For CrossOver, you can choose the whole bottle. ', update: 'Download the new version and put its two apps in place of the old ones.', exe: n => n},
};
const sys = () => SYSTEMS[S.st?.system] || SYSTEMS.windows;
const updating = guard(async () => {
  if (S.st.system === 'windows') { await api('/api/update', {}); toast('The updater is open in its own window. It asks before it changes anything.', 'good'); return; }
  busy('Looking for a newer version');
  let r;
  try { r = await api('/api/update', {}); } finally { busy(''); }
  if (!r.found) { await askFor({title: 'No newer version found', text: r.said, show: true}); return; }
  const a = await askFor({title: `Update to ${r.found}?`, text: `You have ${S.st.version}. JUNKYARD and ViceTools close, and JUNKYARD opens again when it is done. Your mods, settings and pictures stay.`, ok: 'Update'});
  if (a.did !== 'ok') return;
  await api('/api/update', {go: true});
  $('#setup').close();
  $('#gone').innerHTML = `<div><h2>Updating to ${esc(r.found)}</h2><p>JUNKYARD opens again by itself in a moment. You can close this window.</p></div>`;
  if (!$('#gone').matches(':popover-open')) $('#gone').showPopover();
});
// every mods folder that was found: some launchers have two, and only one of them counts
const day = t => new Date(t * 1000).toDateString() === new Date().toDateString() ? `today at ${clock(t)}` : new Date(t * 1000).toLocaleDateString([], {day: 'numeric', month: 'short'});
function places(g) {
  const rows = [...(g.spots || [])];
  if (g.mods && !rows.some(x => x.used)) rows.unshift({name: g.launcher || 'Your mods folder', mods: g.mods, ran: 0, used: true});
  return rows.length ? `<ul class="places" aria-label="Mods folders found on this ${sys().pc}">${rows.map(x => `<li><div><b>${esc(x.name)}</b>${x.ran ? `<span>game last used it ${day(x.ran)}</span>` : ''}<code>${esc(x.mods)}</code></div>${x.used ? `<em>${icon('circle-check', 's')} Used</em>` : `<button type="button" class="soft small" data-spot="${esc(x.mods)}">Use this one</button>`}</li>`).join('')}</ul>` : '';
}
function drawSetup(problem) {
  const s = S.st.settings, g = S.game || {}, n = v => esc(v || '');
  const li = (ok, title, text, btn, path) => `<li class="${ok ? 'ok' : 'todo'}">${icon(ok ? 'circle-check' : 'info')}<b>${title}</b>${btn || '<span></span>'}${path || ''}<p>${text}</p></li>`;
  const path = (k, hint) => `<div class="path"><input type="text" data-set="${k}" value="${n(s[k])}" placeholder="${hint}" spellcheck="false" aria-label="${hint}"><button type="button" class="soft" data-pick="${k}">${icon('folder-open')}Browse</button></div>`;
  $('#setup').innerHTML = `<div class="dlg"><header><h2 id="setup-t">Connect your game</h2><button type="button" class="round" data-close aria-label="Close">${icon('x')}</button></header>
    <p>Needed once, to install and to show the game's real clothes. You can import outfits, choose garments and fit them before this.</p>
    ${problem || g.problem ? `<div class="note bad">${icon('triangle-alert')}<p>${esc(problem || g.problem)}</p></div>` : ''}
    <ol class="steps">${li(g.folder, 'Your GTA VI folder', 'The PC route: the folder that has packs.rpf in it. It is only read, never changed. A PS5 can\'t load mods.', '', path('game', 'Folder with packs.rpf'))}
    ${li(g.vicerpf, 'vicerpf', g.version ? esc(g.version) : `A free, open tool that puts mods into GTA VI. Download it${sys().get}, unpack it, then choose ${sys().exe('vicerpf')}.`, `<button type="button" class="soft" data-link="https://github.com/0x000NULL/vicerpf">${icon('external-link')}Get vicerpf</button>`, path('vicerpf', sys().exe('vicerpf')))}
    ${li(g.names, 'The names in your game', g.names ? 'Read.' : 'vicerpf reads them from your own game once, and downloads a public list of names. It can take a few minutes.', g.names ? '' : `<button type="button" class="soft" data-job="names" ${g.vicerpf ? '' : 'disabled'}>Read the game's names</button>`)}
    ${li(g.loader, 'The mod loader', g.loader ? `In ${esc(g.mods)}` : g.mods ? `It lets the game open the changed clothes. vicerpf downloads it from its GitHub page into ${esc(g.mods)}.` : 'Choose your mods folder below first.', g.loader ? '' : `<button type="button" class="soft" data-job="loader" ${g.vicerpf && g.mods ? '' : 'disabled'}>Get the mod loader</button>`)}
    ${li(g.six_ready, 'SixNG <small class="mute">optional</small>', g.six_ready ? 'Characters show with their real face, skin and hair, and each garment with its real colours and prints.' : g.six ? 'It reads your game once, so that it can show characters and clothes as they really look. This takes several minutes and up to 3 GB on the drive.' : `A free, open tool that shows the game's clothes with their real colours and prints, and its characters with their real face, skin and hair. Download the one for ${sys().name}, unpack it, then choose ${sys().six}.`, g.six ? `<button type="button" class="soft" data-job="six" ${g.folder ? '' : 'disabled'}>${g.six_ready ? 'Read again' : 'Read the game for SixNG'}</button>` : `<button type="button" class="soft" data-link="https://github.com/holdmysocks/SixNG/releases">${icon('external-link')}Get SixNG</button>`, path('six', sys().six))}
    <li class="${g.mods ? 'ok' : 'todo'}">${icon(g.mods ? 'circle-check' : 'info')}<b>What runs your game</b><select data-layer aria-label="What runs your game" style="inline-size:11rem">${['auto', 'victory', 'larp', 'darner', 'vodka'].map(l => `<option value="${l}" ${l === s.layer ? 'selected' : ''}>${{auto: 'Find it for me', victory: 'VIctory', larp: 'larp', darner: 'darner', vodka: 'VODKA'}[l]}</option>`).join('')}</select>
    <div class="path"><input type="text" data-set="mods" value="${n(s.mods)}" placeholder="${g.mods ? n(g.mods) : 'Mods folder'}" spellcheck="false" aria-label="Mods folder"><button type="button" class="soft" data-pick="mods">${icon('folder-open')}Browse</button></div>${places(g)}<p>${g.launcher || g.mods ? '' : 'Not found yet. Start your game once while this app is open: it then sees which launcher runs it. Or choose your launcher\'s own folder, the one you start the game from (for larp-more-better, the folder with larp-launcher.exe). ' + sys().where}${s.mods || s.layer !== 'auto' ? '"Find it for me" takes the folder that your game last took its mods from.' : 'Your launcher has another mods folder? Paste or choose it here. A path with %LOCALAPPDATA% in it works too.'}</p></li>
    <li class="${g.alert === 'on' ? 'ok' : ''}">${icon(g.alert === 'on' ? 'circle-check' : 'info')}<b>JUNKYARD in the game</b><span></span><label class="check"><input type="checkbox" id="alert" ${s.alert === 'on' ? 'checked' : ''}><span>Add it to Kerosene's menu</span></label>
      <p>${s.alert !== 'on' ? 'Off.' : {on: {yes: 'In the game, open Kerosene\'s menu, then Addons, JUNKYARD: wear a whole outfit or single pieces, and get your own clothes back. A message also says whether your swaps are on.', old: 'It is in your mods folder, but this Kerosene is too old to put clothes on from its menu. Update Kerosene to 0.14.5 or newer.'}[g.menu] || 'It is in your mods folder. A message in the game says whether your swaps are on. To put them on from a menu, install Kerosene there too.', hook: 'It needs Kerosene in the same mods folder as your swaps.', app: 'This copy of the app came without it.'}[g.alert] || 'It goes in with your next install.'}</p></li>
    <li>${icon('image')}<b>Pictures of the clothes</b><button type="button" class="soft" data-folder="own">${icon('folder-open')}Your own</button>${g.six_ready ? `<label class="check"><input type="checkbox" id="real-all" ${real.all ? 'checked' : ''}><span>Take them all by itself</span></label>` : ''}
      <p>Taken from your own game. ${g.six_ready ? `Real colours and prints: <span id="real-n">${realCount()} ${real.wait || realTime()}</span></p><p>What you look at comes first, the rest by itself while the app is open, also behind other windows. It waits while GTA VI is open. Each is taken once.` : 'For the real colours and prints, set up SixNG above.'}</p>
      <p>To use your own pictures instead, put them in that folder, each with the garment's hash in its name (like 98a3197b.png), and press "Check again".${S.st.own_files ? ` ${plural(S.st.own_files, 'picture')} there now.` : ''}</p></li>
    <li>${icon('download')}<b>Updates</b>${S.st.updater ? `<button type="button" class="soft" data-do="update">${icon('refresh-cw')}Update</button>` : `<button type="button" class="soft" data-link="${GITHUB}/releases">${icon('external-link')}Downloads</button>`}<p>You have JUNKYARD ${esc(S.st.version)}. ${sys().update} Your mods, settings and pictures stay.</p></li>${S.st.menu ? `
    <li>${icon('layers')}<b>In your app menu</b><button type="button" class="soft" data-do="menu">Add them</button><p>Puts JUNKYARD and ViceTools among your other programs. Do it again if you move their folder.</p></li>` : ''}</ol>
    ${g.ready && g.free < g.need ? `<div class="note">${icon('triangle-alert')}<p>Your mods drive has ${(g.free / 1e9).toFixed(1)} GB free. Installing needs about ${(g.need / 1e9).toFixed(1)} GB.</p></div>` : ''}
    <div class="foot"><button type="button" class="soft" data-do="report">${icon('copy')}Copy a help report</button><button type="button" class="soft" data-link="${GITHUB}/issues/new/choose">${icon('external-link')}Report a problem</button><span class="grow"></span><button type="button" class="soft" data-do="recheck">${icon('refresh-cw')}Check again</button><button type="button" class="main" data-close>Done</button></div></div>`;
}
function openSetup(problem) { drawSetup(problem); const d = $('#setup'); if (!d.open) d.showModal(); }
const saveSetting = guard(async (k, v) => {
  try {
    S.game = await api('/api/settings', {[k]: v});
    await loadReal();
    if (k === 'six' && S.game.six && S.game.folder && !S.game.six_ready) setTimeout(() => startJob('six'));             // nothing left to choose: read the game right away
    S.st = await api('/api/state');
    drawSetup();
    if (S.game.ready) loadBody();
  } catch (e) { drawSetup(e.message); }
  drawPill();
  drawDock();
});

const JOBS = {install: ['Installing your swaps', 'Installed'], fix: ['Installing your swaps where your game looks', 'Installed'], uninstall: ['Undoing', 'Your game has its own clothes again'], names: ['Reading the names in your game', 'Names read'],
  loader: ['Getting the mod loader', 'The mod loader is in place'], six: ['Getting SixNG ready', 'SixNG is ready'], build: ['Building the mod', 'The mod is built']};
let polling = false;
const startJob = guard(async what => {
  const back = $('#setup').open;
  try { await api('/api/job', {do: what}); } catch (e) { if (back) { drawSetup(e.message); return; } throw e; }
  if (back) $('#setup').close();
  follow(what, back);
});
async function follow(what, back) {
  if (polling) return;
  polling = true;
  const d = $('#job');
  d.innerHTML = `<div class="dlg"><header><h2 id="job-t">${JOBS[what][0]}</h2></header><div class="meter"><i></i></div><p id="job-x">Starting</p><div class="foot"><button type="button" class="soft" data-do="stop">Stop</button></div></div>`;
  if (!d.open) d.showModal();
  let j;
  for (;;) {
    try { j = await api('/api/job'); } catch (e) { j = {done: true, error: e.message}; }
    if (!j || j.done) break;
    $('.meter i', d).style.inlineSize = `${Math.max(2, j.part * 100)}%`;
    $('#job-x').textContent = j.text;
    await new Promise(r => setTimeout(r, 400));
  }
  polling = false;
  try { S.st = await api('/api/state'); } catch { /* said below */ }
  await loadStatus(true);
  if ((what === 'names' || what === 'loader' || what === 'six') && !j?.error) { d.close(); if (back) openSetup(); toast(JOBS[what][1] + '.' + (what === 'six' && real.all ? ' The real pictures now come by themselves.' : ''), 'good'); loadBody(); draw(); return; }
  if (!j?.error && (what === 'install' || what === 'fix' || what === 'uninstall')) {
    d.close();
    const n = (j?.result?.swaps || []).length;
    draw();
    await moment(what === 'uninstall' ? 'Taken out' : 'Installed', what === 'uninstall' ? 'Your game has its own clothes again.' : `${plural(n, 'swap')} in GTA VI. Start the game the way you always do.`);
  }
  const r = j?.result || {}, notes = [...(r.warnings || []), ...(r.swaps || []).flatMap(s => (s.notes || []).map(n => `${s.label}: ${n}.`))];
  d.innerHTML = `<div class="dlg"><header><h2 id="job-t">${j?.error ? (what === 'install' || what === 'fix' ? 'It was not installed' : 'That did not work') : JOBS[what][1]}</h2></header>
    ${j?.error ? `<div class="note bad">${icon('triangle-alert')}<p>${esc(j.error)}</p></div>` : what === 'install' || what === 'fix' ? `<p>${r.launcher ? `Installed for ${esc(r.launcher)}. ` : ''}Start GTA VI the way you always do. ${r.alert === 'on' && r.menu === 'yes' ? 'Then open Kerosene\'s menu, <b>Addons</b>, <b>JUNKYARD</b>, and press <b>Wear</b>.</p>' : `Then wear one of these.${r.alert === 'on' ? ' A few seconds after you are in the game, a message says whether they are on.' : ''}${r.menu === 'old' ? ' With Kerosene 0.14.5 or newer you can put them on from its menu.' : ''} If you don't own the garment, find it in Kerosene's Wardrobe, or copy its hash and add it with Save Garage.</p>`}<p class="mute" style="margin-block-start:.5rem;font-size:.875rem">Come back here afterwards: the bar below says whether your game read it. If something looks wrong, close the game and press "Undo in game": your own game files are never changed.</p>
      <ul class="done-list">${(r.swaps || []).map(s => `<li>${icon('check', 's')} ${esc(s.label)}</li>`).join('')}</ul>` : '<p>Start GTA VI again to see it.</p>'}
    ${notes.length ? `<div class="note">${icon('info')}<p>${notes.map(esc).join('<br>')}</p></div>` : ''}
    <div class="foot">${j?.error ? '<button type="button" class="soft" data-do="open-setup">Setup</button>' : ''}<button type="button" class="main" data-close>OK</button></div></div>`;
  if (!d.open) d.showModal();
  draw();
}
const install = guard(async () => {
  if (!S.game) await loadStatus();
  if (!S.game?.ready || !S.game.loader) { openSetup(); return; }
  startJob('install');
});

// ---- bringing outfits in
const browse = guard(async () => {
  let got;
  try { got = await api('/api/pick', {what: 'outfit'}); } catch { $('#file').click(); return; }
  if (got.path) await bring({path: got.path});
});
async function bring(what) {
  busy('Reading');
  try {
    let r = await api('/api/import', what);
    S.st = r.state;
    if (r.packs) {                                                              // look first: nothing of a pack is added before the player says so
      busy('');
      const got = {outfits: [], skipped: []};
      for (const p of r.packs) { const x = await packs.open(p); if (x) { S.st = x.state; got.outfits.push(...x.outfits); got.skipped.push(...x.skipped); } }
      if (!got.outfits.length) return;
      r = {...got, pack: true};
      S.draft.clear();
      S.info.clear();
      S.garment = null;
    }
    if (r.skipped.length) toast(r.skipped.join('; '), 'bad');
    S.piece = S.garment = null;
    await openOutfit(r.outfits[0].id, true);
    const n = pieceList().filter(p => p.slot && !p.body).length;
    toast(r.pack ? r.outfits.length > 1 ? `${r.outfits.length} mods are in "${collName()}" now.` : `${r.outfits[0].name}: the pack is in your mods.` : `${r.outfits[0].name}: ${plural(n, 'piece')} found and fitted on ${Who(S.who)}.`, 'good');
  } finally { busy(''); }
}
async function browseFile(what) {                                              // {path} from the system's own window, {batch} from the browser's; null when it is closed
  let got;
  try { got = await api('/api/pick', {what}); } catch { /* the browser's then */ }
  if (got) return got.path ? {path: got.path} : null;
  const f = Object.assign(document.createElement('input'), {type: 'file', multiple: what !== 'picture', accept: $(what === 'picture' ? '#pic-file' : '#file').accept});
  const files = await new Promise(ok => { f.addEventListener('change', () => ok([...f.files])); f.addEventListener('cancel', () => ok([])); f.click(); });
  if (!files.length) return null;
  const batch = newBatch();
  busy('Reading');
  try { for (const x of files) await api('/api/upload?' + new URLSearchParams({batch, name: x.name}), x, true); } finally { busy(''); }
  return {batch};
}
async function picFor(s) {                                                     // a swap's picture, taken now if its outfit wasn't on the stage yet
  const had = S.pics.get(fitKey(s)) || S.faces.get(s.outfit + s.mesh);
  if (had || !view) return had || '';
  const x = setting(s);
  const url = await view.photograph(await api('/api/fit.glb?' + new URLSearchParams({outfit: x.outfit, model: x.model, mesh: x.mesh, who: x.who, fit: x.fit || '', adjust: JSON.stringify(x.adjust)})));
  S.faces.set(s.outfit + s.mesh, url);
  return url;
}
const packs = createPacks({$, S, api, esc, icon, plural, Who, toast, guard, askFor, newBatch, browseFile, view: () => view, busyNow, picFor, modOf, setOf, picked, modSwaps, collName, openOutfit,
  after: async () => { S.st = await api('/api/state'); draw(); }});
const upload = guard(async files => {
  if (!files.length) return;
  const batch = newBatch();
  const big = files.reduce((a, f) => a + f.file.size, 0);
  busy('Reading');
  if (big > 150e6) toast('Copying a big outfit. This can take a moment.');
  try { for (const f of files) await api('/api/upload?' + new URLSearchParams({batch, name: f.path}), f.file, true); } finally { busy(''); }
  await bring({batch});
});
async function dropped(items) {
  const out = [];
  async function walk(e, at) {
    if (e.isFile) out.push({path: at + e.name, file: await new Promise((ok, no) => e.file(ok, no))});
    else if (e.isDirectory) { const r = e.createReader(); for (;;) { const some = await new Promise((ok, no) => r.readEntries(ok, no)); if (!some.length) break; for (const x of some) await walk(x, `${at}${e.name}/`); } }
  }
  for (const e of [...items].map(i => i.webkitGetAsEntry?.()).filter(Boolean)) await walk(e, '');
  return out;
}

// ---- everything
function draw() { drawTabs(); drawColl(); drawPieces(); drawFit(); drawWardrobe(); drawMods(); drawEffective(); drawDock(); drawSwaps(); drawPill(); showPieces(); }
// The game leaves out the skin that clothes cover. So does the lead here, a moment after the clothes are on.
let bare = '', bareAsk = '';
const wornKey = () => { if (!S.game?.ready || who()) return '[]'; const p = S.piece && pieceOf(S.piece); return JSON.stringify((S.only && p ? [p] : visible()).map(row)); };
async function skinUnder() {
  const key = wornKey(), as = [S.who, S.pose || ''], ask = as + key;
  if (!view || key === bare || ask === bareAsk) return;
  bareAsk = ask;
  try {
    const data = await api('/api/body.glb?' + new URLSearchParams({who: as[0], pose: as[1], worn: key}));
    if (as[0] !== S.who || as[1] !== (S.pose || '') || key !== wornKey()) return;
    await view.body(data, S.who);
    bare = key;
  } catch { /* the lead stays whole */ } finally { if (bareAsk === ask) bareAsk = ''; }
}
const loadBody = guard(async (still) => {                                      // still: keep looking from where we are
  if (!view) return;
  const as = [S.who, S.pose || ''], data = await api('/api/body.glb?who=' + as[0] + '&pose=' + as[1]);
  if (as[0] !== S.who || as[1] !== (S.pose || '')) return;                      // changed again on the way
  await view.body(data, S.who);
  bare = '[]';
  drawn.clear();
  if (!S.piece && !still) view.look(false, null, true);
  dress();
});
function slash(w) {   // from one of them to the other
  if (matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.classList.contains('simple')) return;
  const c = w === 'jason' ? ['#5cf0ff', '#1b6bff', '#051a66'] : ['#fff', '#f5124f', '#0b0407'];
  document.body.insertAdjacentHTML('beforeend', `<div class="slash" aria-hidden="true">${c.map((x, i) => `<b style="--c:${x};--d:${i * 45}ms"></b>`).join('')}<span>${Who(w)}</span></div>`);
  const el = document.body.lastElementChild;
  setTimeout(() => el.remove(), 800);
}
function setWho(w) {
  S.who = w;
  document.body.dataset.who = w;
  $('#stage').dataset.name = Who(w);
  for (const b of document.querySelectorAll('.who button')) b.setAttribute('aria-pressed', b.dataset.who === w);
  try { localStorage.setItem('v2g-who', w); } catch { /* not kept */ }
  S.garment = null;
  S.shown = PAGE;
  S.hidden.clear();
  if (who() && LEAD[who().w] !== w) leaveCharacter();
  looks.forget();
  view?.keep(new Set());
  if (S.stage) S.stage.on.clear();
  drawn.clear();
  draw();
  loadBody();
}
const copy = async t => { try { await navigator.clipboard.writeText(t); toast(`Copied ${t}`, 'good'); } catch { toast(`The code is ${t}`); } };

document.addEventListener('click', e => {
  const b = e.target.closest('button, a');
  const code = e.target.closest('[data-copy]');
  if (code) { copy(code.dataset.copy); return; }
  if (!e.target.closest('#swaps-p, #swaps-b') && !$('#swaps-p').hidden) { $('#swaps-p').hidden = true; $('#swaps-b').setAttribute('aria-expanded', false); }
  if (!b) return;
  const d = b.dataset;
  let look = null;
  if (b.tagName === 'A' && b.hasAttribute('download')) return;                  // the browser saves it
  if (b.tagName === 'A') { e.preventDefault(); guard(api)('/api/open', {link: b.getAttribute('href')}); }
  else if (d.who) { if (d.who !== S.who) slash(d.who); leaveCharacter(); setWho(d.who); }
  else if (modClick(b, d)) { /* done there */ }
  else if (look = looks.click(b, d)) { if (look === 'open') setTab('looks'); }
  else if (d.slot) { S.slot = +d.slot; S.show = 'all'; S.shown = PAGE; S.garment = null; if (S.tab !== 'wardrobe') setTab('wardrobe'); else { drawTabs(); drawWardrobe(); } $('#grid-wrap').scrollTop = 0; }
  else if (d.fold) { if (S.folds.has(d.fold)) S.folds.delete(d.fold); else S.folds.add(d.fold); keep('v2g-folds', [...S.folds]); drawTabs(); }
  else if (d.go) { S.castKind = d.go; S.cq = $('#cq').value = ''; S.castShown = 100; if (S.tab !== 'people') setTab('people'); else { drawTabs(); if (S.cast) drawCastList(); } $('#cast-list').scrollTop = 0; }
  else if (d.show) { S.show = d.show; S.shown = PAGE; drawWardrobe(); $('#grid-wrap').scrollTop = 0; }
  else if (d.fav) { if (S.favs.has(d.fav)) S.favs.delete(d.fav); else S.favs.add(d.fav); keep('v2g-favourites', [...S.favs]); drawWardrobe(); }
  else if (d.quick) put(S.piece, d.quick);
  else if (d.step) goStep(d.step);
  else if (d.cam) { for (const x of document.querySelectorAll('[data-cam]')) x.setAttribute('aria-pressed', x === b); view?.spot(d.cam); }
  else if (d.turn) view?.turn(+d.turn);
  else if (d.person) showCharacter(d.person);
  else if (d.worn) showCharacter(S.person, +d.worn);
  else if (d.kind) { S.castKind = d.kind; S.castShown = 100; drawTabs(); drawCastList(); $('#cast-list').scrollTop = 0; }
  else if (d.too) guard(async () => { const s = S.st.swaps.find(x => x.id === d.too), p = who(); S.st = (await api('/api/swap', {id: s.id, wearers: [...(s.wearers || []), [p.m, p.n]]})).state; draw(); done(`${s.piece} shows on ${p.n} too, after you install.`); })();
  else if (d.g) { S.garment = S.garment === d.g ? null : d.g; if (d.hue) S.hue.set(d.g, +d.hue); drawWardrobe(); $(`#grid [data-g="${CSS.escape(d.g)}"]`)?.scrollIntoView({block: 'nearest'}); }
  else if (d.code) { S.hue.set(S.garment, +d.n); drawWardrobe(); copy(d.code.toUpperCase()); }
  else if (d.piece) selectPiece(d.piece);
  else if (d.see) { const x = pieceOf(d.see); if (!x) return; const k = spot(x); if (b.closest('.piece').classList.contains('off') && !S.hidden.has(k)) return selectPiece(x.key, false); if (S.hidden.has(k)) S.hidden.delete(k); else S.hidden.add(k); drawPieces(); showPieces(); }
  else if (d.put) put(d.put, S.garment);
  else if (d.edit) { const s = S.st.swaps.find(x => x.id === d.edit); if (s) (async () => { if (S.outfit !== s.outfit) await openOutfit(s.outfit); if (!castOn()) setTab('wardrobe'); selectPiece(`${s.outfit}|${s.model || ''}|${s.mesh}`, false); })(); }
  else if (d.remove) { e.stopPropagation(); removeSwap(d.remove).then(() => drawSwaps()); }
  else if (d.link) guard(api)('/api/open', {link: d.link});
  else if (d.job) startJob(d.job);
  else if (d.pick) guard(async () => { const r = await api('/api/pick', {what: d.pick}); if (r.path) await saveSetting(d.pick, r.path); })().then(() => {});
  else if (d.spot) saveSetting('mods', d.spot);
  else if ('close' in d) b.closest('dialog').close();
  else if (d.do === 'browse') browse();
  else if (d.do === 'vicetools') toViceTools({});
  else if (d.do === 'render') renders();
  else if (d.do === 'on-bones') {
    const p = pieceOf(d.key), r = p && row(p);
    if (r) Object.assign(document.createElement('a'), {download: '', href: '/api/weights.glb?' + new URLSearchParams({...r, adjust: JSON.stringify(r.adjust)})}).click();
  }
  else if (d.do === 'vt-piece') { const p = pieceOf(d.key), s = p && setting(p); if (p) toViceTools({what: 'piece', ...s, name: p.name}); }
  else if (d.do === 'vt-garment') { const g = byId(d.gId); if (g) toViceTools({what: 'garment', g: g.k, code: g.c[shownColour(g)][0], who: S.who}); }
  else if (d.do === 'drop-hand') { S.piece = null; S.only = false; draw(); view?.look(); }
  else if (d.do === 'close-sheet') { S.garment = null; drawWardrobe(); }
  else if (d.do === 'reset-fit') { const p = pieceOf(S.piece); changeFit(() => ({fit: p.slot, adjust: {}})); drawFit(); }
  else if (d.folder) guard(api)('/api/open', {folder: d.folder});
  else if (d.do === 'setup') openSetup();
  else if (d.do === 'recheck') guard(async () => { S.st = await api('/api/state'); await loadStatus(true); drawWardrobe(); })();
  else if (d.do === 'why') why();
  else if (d.do === 'settle') settle();
  else if (d.do === 'update') updating();
  else if (d.do === 'menu') guard(async () => { await api('/api/menu', {}); toast('JUNKYARD and ViceTools are in your app menu.', 'good'); })();
  else if (d.do === 'report') guard(async () => { const r = await api('/api/report'); try { await navigator.clipboard.writeText(r.text); toast('Copied. Press "Report a problem" and paste it there.', 'good'); } catch { askFor({title: 'Help report', text: r.text, show: true}); } })();
  else if (d.do === 'open-setup') { b.closest('dialog').close(); openSetup(); }
  else if (d.do === 'stop') { b.disabled = true; guard(api)('/api/job/stop', {}); }
  else if (d.do === 'remove-outfit') {
    const o = S.st.outfits.find(x => x.id === S.outfit), n = S.st.swaps.filter(s => s.outfit === S.outfit).length;
    if (confirm(`Remove ${o.name}${n ? ` and its ${plural(n, 'swap')}` : ''} from this list? Your own file stays.`)) guard(async () => {
      S.st = await api('/api/outfit/remove', {id: S.outfit});
      S.info.delete(S.outfit);
      S.piece = null;
      S.outfit = null;
      if (S.st.outfits[0]) await openOutfit(S.st.outfits[0].id); else { draw(); dress(); view?.look(); }
    })();
  }
  else switch (b.id) {
    case 'setup-open': case 'game-pill': openSetup(); break;
    case 'auto': autoPlace(); break;
    case 'more': S.shown += PAGE; drawWardrobe(); break;
    case 'v-lead':
      if (who()) { leaveCharacter(); draw(); dress(); view?.look(); break; }
      guard(async () => { if (!S.cast) await loadCast(); await showCharacter(S.cast.all.find(p => p.w === letter() && isLook(p)).i); })();   // the lead as they really look, from the player's game
      break;
    case 'cast-more': S.castShown += 200; drawCastList(); break;
    case 'cast-place': autoPlace(); break;
    case 'v-only': S.only = !S.only; showPieces(); break;
    case 'install': install(); break;
    case 'undo': startJob('uninstall'); break;
    case 'step-back': undoLast(); break;
    case 'all-back': guard(async () => { const r = await api('/api/undo', {all: true}); S.st = r.state; S.draft.clear(); S.garment = null; draw(); dress(); done(S.st.installed ? 'Back to what is in your game.' : 'All swaps are off.'); })(); break;
    case 'swaps-b': { const p = $('#swaps-p'); p.hidden = !p.hidden; b.setAttribute('aria-expanded', !p.hidden); drawSwaps(); break; }
    case 'credits-open': $('#credits').innerHTML = CREDITS; $('#credits').showModal(); break;
  }
});
document.addEventListener('change', e => {
  const t = e.target;
  if (t.id === 'o-sel') guard(openOutfit)(t.value);
  else if (t.id === 'o-model') setMod(S.outfit, {model: t.value, variant: ''});
  else if (t.id === 'o-var') setMod(S.outfit, {variant: t.value});
  else if (t.id === 'o-col') setMod(S.outfit, {colours: {[t.dataset.mesh]: t.value}});
  else if (t.id === 'v-pose') { S.pose = t.value; t.classList.toggle('on', !!t.value); loadBody(true); }
  else if (t.id === 'alert') saveSetting('alert', t.checked ? 'on' : 'off');
  else if (t.id === 'real-all') { real.all = t.checked; try { localStorage.setItem('v2g-all-pictures', t.checked ? 'on' : 'off'); } catch { /* not kept */ } real.bad = 0; takeReal(); sayReal(); }
  else if (t.id === 'photos') { S.photos = t.checked; try { localStorage.setItem('v2g-photos', t.checked ? 'on' : 'off'); } catch { /* not kept */ } shelf.forEach((v, k) => { if (!v) shelf.delete(k); }); drawWardrobe(); }
  else if (t.id === 'others') guard(async () => {
    S.showOthers = t.checked;
    if (t.checked) await loadOthers();
    drawWardrobe();
  })();
  else if ('putPick' in t.dataset && t.value) put(t.value, S.garment);
  else if ('weights' in t.dataset) changeFit(d => { d.adjust.weights = t.value || undefined; return d; });
  else if ('fit' in t.dataset) changeFit(d => ({...d, fit: t.value || null}));
  else if (t.dataset.a && t.type === 'checkbox') changeFit(d => { if (t.dataset.a === 'inside') d.adjust.inside = t.checked ? 'yes' : undefined; else d.adjust[t.dataset.a] = t.checked ? undefined : false; return d; });
  else if (t.dataset.on) guard(async () => { const r = await api('/api/swap', {id: t.dataset.on, on: t.checked}); S.st = r.state; draw(); dress(); done(`${r.swap.piece} is ${t.checked ? 'on' : 'off'}.`); })();
  else if (t.dataset.set) saveSetting(t.dataset.set, t.value);
  else if ('layer' in t.dataset) saveSetting('layer', t.value);
  else if (modChange(t)) { /* done there */ }
  else if (t.id === 'file') { upload([...t.files].map(f => ({path: f.webkitRelativePath || f.name, file: f}))); t.value = ''; }
});
document.addEventListener('input', e => {
  const t = e.target;
  if (modInput(t) || looks.input(t)) return;
  if (t.id === 'cq') { S.cq = t.value; S.castShown = 100; drawCastList(); $('#cast-list').scrollTop = 0; }
  else if (t.id === 'q') { const was = S.q.trim(); S.q = t.value; if (!was && S.q.trim()) S.slot = -1; S.shown = PAGE; S.garment = null; drawWardrobe(); $('#grid-wrap').scrollTop = 0; }
  else if (t.dataset.a && t.type === 'range') {
    const row = SLIDERS.find(r => r[0] === t.dataset.a), v = +t.value;
    t.previousElementSibling.textContent = $('#fit')._words(v, row[6]);
    changeFit(d => { d.adjust[row[0]] = v === row[5] ? undefined : v; return d; });
  }
});
document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'z' && !e.target.matches('input:not([type=range], [type=checkbox]), textarea') && !document.querySelector('dialog[open]')) { e.preventDefault(); if (S.st?.undo) undoLast(); } });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !document.querySelector('dialog[open]')) { if (!$('#swaps-p').hidden) { $('#swaps-p').hidden = true; } else if (looks.escape()) { /* done there */ } else if (S.garment) { S.garment = null; drawWardrobe(); } else if (S.piece) { S.piece = null; S.only = false; draw(); view?.look(); } } });
$('#job').addEventListener('cancel', e => { if (polling) e.preventDefault(); });
let over = 0;
const files = e => [...(e.dataTransfer?.types || [])].includes('Files');
addEventListener('dragenter', e => { if (files(e)) { over++; $('#over').hidden = false; } });
addEventListener('dragleave', e => { if (files(e) && --over <= 0) { over = 0; $('#over').hidden = true; } });
addEventListener('dragover', e => { if (files(e)) e.preventDefault(); });
addEventListener('drop', guard(async e => { if (!files(e)) return; e.preventDefault(); over = 0; $('#over').hidden = true; await upload(await dropped(e.dataTransfer.items)); }));

const CREDITS = `<div class="dlg"><header><h2 id="credits-t">Credits</h2><button type="button" class="round" data-close aria-label="Close">${icon('x')}</button></header>
  <p><a href="https://github.com/NotHGM/save-garage">Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)</a></p>
  <p>JUNKYARD is a modified version, not the official Save Garage, and NotHGM doesn't make, check or support it. The wardrobe's garments, names, colours and item codes, and the look of the window, are Save Garage's work (GPL-3.0 with the terms in NOTICE-SaveGarage.txt). If you like it, <a href="https://savegarage.dev/support">support the original</a>.</p>
  <ul class="plain"><li>JUNKYARD + ViceTools Features and Development by 3ˣ‿ˣSTYLE.</li>
  <li><a href="https://github.com/Boyley1996">Base UI inspiration by Boyley1996's LeonidaLabsSE (https://github.com/Boyley1996)</a></li>
  <li><a href="https://github.com/0x000NULL/vicerpf">vicerpf</a> by 0x000NULL (MIT) reads your game and installs the swaps. You download it yourself.</li>
  <li><a href="https://github.com/FrosttysBots/VicePeds">VicePeds</a> by FrosttysBots (MIT) found how a new mesh and its picture go into GTA VI clothes.</li>
  <li>The mods list, collections, priorities, options, conflicts, changed items and packs follow the ideas of <a href="https://github.com/xivdev/Penumbra">Penumbra</a> and <a href="https://github.com/TexTools/FFXIV_TexTools_UI">TexTools</a> for Final Fantasy XIV, and so does the fitting: clothes carried from the body they were made for to the lead's, and skin hidden under them. None of their code is used.</li>
  <li><a href="https://github.com/holdmysocks/SixNG">SixNG</a> by holdmysocks (GPL-3.0) shows the clothes with their real colours and prints, and the characters with their real face, skin and hair, from your own game. It is optional and you download it yourself.</li>
  <li>The helper for launchers that start their mods late has the bytes of the game's archive check from <a href="https://github.com/0x000NULL/vicerpf-modloader">vicerpf-modloader</a> by 0x000NULL (MIT).</li>
  <li>"Update JUNKYARD.bat" works the way the update.bat of <a href="https://github.com/ACDevkit/Kerosene">Kerosene</a> does (MIT). Which mods folder each launcher uses comes from the guides of Kerosene and <a href="https://github.com/0x000NULL/vicehook">ViceHook</a>. JUNKYARD in the game runs on ViceHook, and its page is in Kerosene's menu, through Kerosene's addon header. How the game keeps a wardrobe and names its clothes was found by the Kerosene contributors.</li>
  <li>The characters and what they wear are Save Garage's tables. The numbered looks and the ready-made outfits come from <a href="https://github.com/jazzbuzz/astraxo-gta6-save-editor">Astra XO by JazzBuzz (https://github.com/jazzbuzz/astraxo-gta6-save-editor) - Discord: https://discord.gg/vmpcVMerAN</a>. JUNKYARD uses a changed version of these tables and is not an official Astra XO. The look numbers are those of XENO Custom Build by Xeno, used with his permission. 26 characters are from <a href="https://github.com/Loomirr/VIceStudio">VIce Studio</a> by Loomirr (GPL-3.0).</li>
  <li>Sims 4 packages are read the way <a href="https://github.com/CmarNYC-Tools/TS4SimRipper">TS4SimRipper</a> by CmarNYC and <a href="https://github.com/s4ptacle/Sims4Tools">s4pi</a> read them (both GPL-3.0). The adult Sim's joint places were measured from TS4SimRipper's rig.</li>
  <li>Cyberpunk 2077 mods are read after the source of <a href="https://github.com/WolvenKit/WolvenKit">WolvenKit</a> (GPL-3.0) and the community's <a href="https://wiki.redmodding.org">modding wiki</a>, and unpacked with <a href="https://github.com/lvlvllvlvllvlvl/oozextract">oozextract</a> (MIT), a port of ooz by Powzix. Nothing from Cyberpunk 2077 is included.</li>
  <li>three.js (MIT) draws the 3D view, meshoptimizer (MIT) makes the meshes lighter, Archivo and Onest are the fonts (SIL OFL 1.1), Lucide the icons (ISC).</li>
  <li>The clothes on the tiles are pictures the app takes from your own game, or drawings made for it until your game is connected. The characters in 3D come from your own game too. No picture or model from the game is included.</li></ul>
  <p>JUNKYARD is free software under the GPL, version 3 or later, with no warranty. It isn't made or approved by Rockstar Games, Take-Two, VRChat, Electronic Arts, Maxis or CD PROJEKT RED. An outfit stays its creator's: check its terms before you share a mod made from it.</p></div>`;

(async () => {
  // before anything slow: the app closes when its page says goodbye
  addEventListener('pagehide', () => { fetch('/api/bye', {method: 'POST', keepalive: true, headers: {'X-JUNKYARD': '1'}, body: JSON.stringify({page: WINDOW})}).catch(() => {}); });
  addEventListener('pageshow', e => { if (e.persisted) location.reload(); else fetch(PING).catch(() => {}); });
  try { newsSeen = +sessionStorage.getItem('v2g-news') || 0; } catch { /* not kept */ }
  setInterval(ping, 5000);
  addEventListener('focus', ping);
  $('#icons').innerHTML = await (await fetch('icons.svg')).text();
  const [w, st] = await Promise.all([fetch('wardrobe.json').then(r => r.json()), api('/api/state')]);
  S.W = w;
  w.slots.push('Hair');
  prep(w.garments, false);
  w.byId = new Map(w.garments.map(g => [g.id, g]));
  S.st = st;
  try { S.who = localStorage.getItem('v2g-who') === 'jason' ? 'jason' : 'lucia'; S.photos = localStorage.getItem('v2g-photos') !== 'off'; real.all = localStorage.getItem('v2g-all-pictures') !== 'off'; } catch { /* not kept */ }
  $('#photos').checked = S.photos;
  S.folds = new Set(kept('v2g-folds'));
  S.favs = new Set(kept('v2g-favourites'));
  library();
  $('#grid-wrap').addEventListener('scroll', () => wantPhotos(), {passive: true});
  view = createViewer($('#view'));
  looks.load();
  if (!view) $('#no3d').hidden = false;
  setWho(S.who);
  loadStatus().then(() => { if (S.game?.ready) loadBody(); });
  let first = null;
  try { first = localStorage.getItem('v2g-outfit'); } catch { /* not kept */ }
  const o = st.outfits.find(x => x.id === first) || st.outfits[0];
  if (o) await guard(openOutfit)(o.id);
  if (st.job && !st.job.done) follow(st.job.what);
  ping();
})().catch(e => toast(e.message, 'bad')).finally(() => window.WHATSNEW?.ready());
addEventListener('news-go', e => { if (e.detail === 'renders') openSetup(); else setTab(e.detail); });
